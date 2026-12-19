"""SQLite-backed tools for the fictional Northwind Shop."""

import sqlite3


POLICY = {
    "source": "DEMO-RETURNS-01",
    "window_days": 14,
    "text": "Delivered orders can be returned within 14 days of delivery.",
}
TOOL_FIELDS = {
    "get_order": ("order_id",),
    "get_policy": (),
    "preview_refund": ("order_id",),
    "create_ticket": ("order_id",),
}
DESCRIPTIONS = {
    "get_order": "Look up a demo order by ID.",
    "get_policy": "Read the return policy and its source ID.",
    "preview_refund": "Check eligibility and prepare a refund request for user confirmation.",
    "create_ticket": "Create a refund ticket for the confirmed order.",
}
TOOLS = [
    {
        "type": "function", "name": name, "description": DESCRIPTIONS[name],
        "strict": True,
        "parameters": {
            "type": "object", "additionalProperties": False,
            "properties": {field: {"type": "string"} for field in fields},
            "required": list(fields),
        },
    }
    for name, fields in TOOL_FIELDS.items()
]


class RefundTools:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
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

    def call(self, tool, arguments):
        fields = TOOL_FIELDS.get(tool)
        if fields is None:
            return {"status": "unknown_tool"}
        if set(arguments) != set(fields) or any(
            not isinstance(value, str) or not value.strip() for value in arguments.values()
        ):
            return {"status": "invalid_arguments"}
        return getattr(self, tool)(**arguments)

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
