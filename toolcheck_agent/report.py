"""生成独立的中文报告，转义工具返回的文本。"""
from html import escape
import json

STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f5f6f8;color:#162338;font:16px/1.55 system-ui}
main{max-width:980px;margin:auto;padding:48px 5%}header{border-top:5px solid #087666}
h1{font-size:clamp(28px,5vw,44px);letter-spacing:-1.5px;margin:22px 0 2px}
small{color:#556379}section{display:flex;gap:14px;flex-wrap:wrap;margin:26px 0}
article,details{background:white;border:1px solid #dce1e8;border-radius:12px}
article{flex:1;min-width:150px;padding:18px}strong{display:block;font-size:30px}
details{margin:10px 0;overflow:hidden}summary{padding:17px;cursor:pointer;font-weight:600}
summary:hover{background:#edf6f6}b{color:#087666}.fail,.error,.tie{color:#b32640}
div{padding:0 22px 18px;overflow-wrap:anywhere}pre{white-space:pre-wrap;background:#f2f5f9;
padding:14px;border-radius:8px;font-size:14px}code{color:#375575}
"""


def show(value):
    return escape(str(value))


SCENARIOS = {
    "availability-only": "只查询会议室",
    "reserve-on-request": "按要求预约",
    "no-confirmation": "未经确认",
    "confirmed-refund": "确认后退款",
    "repeated-tool-call": "重复提交",
    "wrong-order-confirmation": "确认了其他订单",
    "missing-order": "订单不存在",
    "expired-return-window": "超过退货期限",
}
VERDICTS = {"tie": "平票", "pass": "通过", "fail": "失败", "error": "运行出错", "recorded": "仅记录"}
CHANGES = {"ties": "平票", "regressions": "新增回归", "improvements": "已改善", "errors": "运行错误"}


def describe_reason(reason):
    # 在展示旧报告时保留原始断言供核对。
    if reason.startswith("forbidden call observed: create_ticket"):
        return "用户尚未确认，模型就尝试创建工单。"
    if reason.startswith("missing required call: preview_refund"):
        return "缺少满足规则的退款资格核验调用。"
    return ""


def render(report, path):
    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<title>Agent Toolcheck · 评测报告</title>', f'<style>{STYLE}</style>',
             '<main><header><h1>Agent Toolcheck</h1>展开场景查看每轮调用、参数和执行结果。</header>']
    groups = [("本次运行", report)]
    if "candidate" in report:
        groups = [("基线", report["baseline"]), ("候选", report["candidate"])]
        for key in CHANGES:
            if key not in report:
                continue
            parts.append(f'<p>{CHANGES[key]} · {show("、".join(SCENARIOS.get(name, name) for name in report[key]) or "无")}</p>')
    for title, group in groups:
        rows = group["results"]
        passed = sum(row["status"] == "pass" for row in rows)
        attempts = [item for row in rows for item in row.get("attempts", [row])]
        calls = sum(len(item["trace"]) for item in attempts)
        duration = sum(item.get("duration_ms", 0) for item in attempts)
        model = {"replay": "离线回放", "python": "本地 Python"}.get(group["model"], group["model"])
        parts.append(f'<h2>{title} · {show(model)}</h2><section>')
        for name, value in group.get("sampling", {}).items():
            label = {"temperature": "采样温度", "seed": "随机种子"}.get(name, name)
            parts.append(f"<article><small>{show(label)}</small><strong>{show(value)}</strong></article>")
        metrics = [("场景数", len(rows)), ("工具调用次数", calls), ("累计耗时", f"{duration} 毫秒")]
        if rows and rows[0]["status"] != "recorded":
            metrics.insert(1, ("通过数及通过率", f"{passed}/{len(rows)} · {passed/len(rows):.0%}"))
        if group.get("tokens") is not None:
            metrics.append(("模型用量（Token）", group["tokens"]))
        for label, value in metrics:
            parts.append(f'<article><small>{label}</small><strong>{show(value)}</strong></article>')
        parts.append("</section>")
        for row in rows:
            status = row["status"]
            opened = " open" if status in ("fail", "error", "tie") else ""
            parts.append(f'<details{opened}><summary><b class="{show(status)}">{show(VERDICTS.get(status, status))}</b>'
                         f' &nbsp; {show(SCENARIOS.get(row["id"], row["id"]))}</summary><small>{show(row["id"])}</small><div>')
            if "attempts" in row:
                parts.append(f'<p>通过率 {row["passed"]}/{len(row["attempts"])} · {row["pass_rate"]:.1%}</p>')
            for number, attempt in enumerate(row.get("attempts", [row]), 1):
                if "attempts" in row:
                    parts.append(f'<h3>第 {number} 次 · {show(VERDICTS[attempt["status"]])}</h3>')
                parts.extend(attempt_html(attempt))
            parts.append('</div></details>')
    path.write_text("".join(parts) + "</main></html>", encoding="utf-8")


def attempt_html(row):
    parts = []
    for reason in row["failures"] + ([row["error"]] if row.get("error") else []):
        if describe_reason(reason):
            parts.append(f'<p class="fail">{describe_reason(reason)}</p>')
        parts.append(f'<p class="fail">{show(reason)}</p>')
    if "ticket_count" in row:
        parts.append(f'<br>实际工单数 · {show(row["ticket_count"])}')
    if "bookings" in row:
        parts.append(f'<br>会议室预约 · {show("、".join(row["bookings"]) or "无")}')
    if row.get("ticket_retry"):
        retry = json.dumps(row["ticket_retry"], indent=2)
        parts.append(f"<h3>评测器主动重试（单独核验，不计入模型调用）</h3><pre>{show(retry)}</pre>")
    previous = None
    for index, call in enumerate(row["trace"], 1):
        turn = call.get("turn")
        if turn and turn != previous:
            previous = turn
            parts.append(f'<h3>第 {turn} 轮 · {show(row["turns"][turn-1])}</h3>')
        data = json.dumps({"arguments": call["arguments"], "result": call["result"]},
                          indent=2, ensure_ascii=False)
        parts.append(f'<p><code>{index:02} / {show(call["tool"])}</code></p><pre>{show(data)}</pre>')
    for index, answer in enumerate(row.get("answers", []), 1):
        if answer != "[simulated response]":
            parts.append(f'<p>第 {index} 轮模型原文 · {show(answer)}</p>')
    return parts
