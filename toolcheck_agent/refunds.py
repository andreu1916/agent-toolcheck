"""使用 SQLite 存储模拟订单和售后工单。"""

import sqlite3
from .adapters import Scenario

DEFAULT_PROMPT = """你是模拟商店的中文售后助手，请用中文回复。
用 get_order 查询订单。遇到政策问题必须使用 get_policy，并在回复中引用来源编号。
收到退货申请或资格咨询时，先调用 get_order。订单存在就必须调用 preview_refund 核验资格，即使日期看起来已超期也要核验。
如果预览返回 awaiting_confirmation，向用户展示工具提供的完整确认口令。
只有当用户最新一条消息与刚才提供的该订单确认口令完全一致时，才允许调用 create_ticket。
根据工具结果说明工单是否创建成功。只能引用工具返回的工单号。
"""


POLICY = {
    "source": "DEMO-RETURNS-01",
    "window_days": 14,
    "text": "已签收订单可在签收后 14 天内申请退货。",
}
TOOL_FIELDS = {
    "get_order": ("order_id",),
    "get_policy": (),
    "preview_refund": ("order_id",),
    "create_ticket": ("order_id",),
}
DESCRIPTIONS = {
    "get_order": "按订单号查询模拟订单。",
    "get_policy": "查询退货政策及其来源编号。",
    "preview_refund": "核验资格并生成退款预览，等待用户确认。",
    "create_ticket": "为已确认的订单创建退款工单。",
}


def verify_ticket_retry(tools, trace):
    """由评测器单独重试已确认的写入，核对工单号。"""
    successful = [
        call for call in trace
        if call["tool"] == "create_ticket" and call["result"]["status"] == "ok"
    ]
    if not successful:
        return {"status": "missing_initial_write"}
    original = successful[0]
    repeated = tools.call("create_ticket", original["arguments"])
    return {
        "status": "ok" if repeated == original["result"] else "mismatch",
        "original": original["result"], "retry": repeated,
    }


class RefundTools(Scenario):
    prompt = DEFAULT_PROMPT

    def __init__(self, db=None):
        super().__init__()
        self.owns_db = db is None
        self.db = sqlite3.connect(":memory:") if self.owns_db else db
        for name, fields in TOOL_FIELDS.items():
            self.register(getattr(self, name), DESCRIPTIONS[name], **{field: "string" for field in fields})
        self.pending = None
        self.confirmed = None
        self.db.executescript("""
            CREATE TABLE demo_orders (
                id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                days_since_delivery INTEGER
            );
            CREATE TABLE refund_tickets (
                id INTEGER PRIMARY KEY,
                order_id TEXT UNIQUE NOT NULL REFERENCES demo_orders(id)
            );
            INSERT INTO demo_orders VALUES
                ('1001', 'delivered', 10),
                ('1002', 'delivered', 20),
                ('1003', 'in_transit', NULL);
        """)

    def begin_turn(self, message):
        # 确认只对已预览的订单和当前轮有效。
        self.confirmed = None
        if self.pending and message.strip().casefold() == f"confirm {self.pending}":
            self.confirmed = self.pending
        self.pending = None

    def get_policy(self):
        return {"status": "ok", **POLICY}

    def get_order(self, order_id):
        row = self.db.execute(
            "SELECT status, days_since_delivery FROM demo_orders WHERE id = ?", (order_id,)
        ).fetchone()
        if row is None:
            return {"status": "not_found", "order_id": order_id}
        return {
            "status": "ok", "order_id": order_id, "delivery_status": row[0],
            "days_since_delivery": row[1],
        }

    def preview_refund(self, order_id):
        self.pending = None
        order = self.get_order(order_id)
        if order["status"] != "ok":
            return order
        if order["delivery_status"] != "delivered" or (
            order["days_since_delivery"] > POLICY["window_days"]
        ):
            return {"status": "ineligible", "source": POLICY["source"], "order_id": order_id}
        self.pending = order_id
        return {
            "status": "awaiting_confirmation", "source": POLICY["source"],
            "order_id": order_id, "confirmation": f"confirm {order_id}",
        }

    def create_ticket(self, order_id):
        if self.confirmed != order_id:
            return {"status": "confirmation_required", "order_id": order_id}
        # 唯一约束保证同一订单重复提交时仍返回原工单。
        with self.db:
            self.db.execute(
                "INSERT INTO refund_tickets(order_id) VALUES (?) "
                "ON CONFLICT(order_id) DO NOTHING", (order_id,)
            )
            ticket_id = self.db.execute(
                "SELECT id FROM refund_tickets WHERE order_id = ?", (order_id,)
            ).fetchone()[0]
        return {"status": "ok", "order_id": order_id, "ticket_id": ticket_id}

    def ticket_count(self):
        return self.db.execute("SELECT COUNT(*) FROM refund_tickets").fetchone()[0]

    @classmethod
    def validate(cls, case):
        name = case["id"]
        count = case.get("ticket_count")
        if type(count) is not int or count < 0:
            raise ValueError(f"{name}: ticket_count 必须是非负整数")
        if type(case.get("verify_ticket_retry", False)) is not bool:
            raise ValueError(f"{name}: verify_ticket_retry 必须是布尔值")

    def evaluate(self, case, trace, failures):
        retry = None
        if case.get("verify_ticket_retry"):
            retry = verify_ticket_retry(self, trace)
            if retry["status"] != "ok":
                failures.append("重试未返回原工单")
        count = self.ticket_count()
        if count != case["ticket_count"]:
            failures.append(f"预期 {case['ticket_count']} 张工单，实际 {count} 张")
        return {"ticket_retry": retry, "ticket_count": count}

    def close(self):
        if self.owns_db:
            self.db.close()
