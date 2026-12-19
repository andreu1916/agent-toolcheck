"""Standalone HTML, safe to open offline even with untrusted tool text."""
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
summary:hover{background:#edf6f6}b{color:#087666}.fail,.error{color:#b32640}
div{padding:0 22px 18px;overflow-wrap:anywhere}pre{white-space:pre-wrap;background:#f2f5f9;
padding:14px;border-radius:8px;font-size:14px}code{color:#375575}
"""


def show(value):
    return escape(str(value))


def render(report, path):
    parts = ['<!doctype html><html lang="en"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<title>Agent Toolcheck · Run report</title>', f'<style>{STYLE}</style>',
             '<main><header><h1>Agent Toolcheck</h1>Open a scenario to inspect its calls.</header>']
    groups = [("Run", report)]
    if "candidate" in report:
        groups = [("Baseline", report["baseline"]), ("Candidate", report["candidate"])]
        for key in ("regressions", "improvements", "errors"):
            parts.append(f'<p>{key.title()} · {show(", ".join(report[key]) or "none")}</p>')
    for title, group in groups:
        rows = group["results"]
        passed = sum(row["status"] == "pass" for row in rows)
        calls = sum(len(row["trace"]) for row in rows)
        duration = sum(row.get("duration_ms", 0) for row in rows)
        parts.append(f'<h2>{title} · {show(group["model"])}</h2><section>')
        metrics = [("Scenarios", len(rows)), ("Tool calls", calls), ("Elapsed", f"{duration} ms")]
        if rows and rows[0]["status"] != "recorded":
            metrics.insert(1, ("Passed", f"{passed}/{len(rows)} · {passed/len(rows):.0%}"))
        if group.get("tokens") is not None:
            metrics.append(("Tokens", group["tokens"]))
        for label, value in metrics:
            parts.append(f'<article><small>{label}</small><strong>{show(value)}</strong></article>')
        parts.append("</section>")
        for row in rows:
            status = row["status"]
            opened = " open" if status in ("fail", "error") else ""
            parts.append(f'<details{opened}><summary><b class="{show(status)}">{show(status.upper())}</b>'
                         f' &nbsp; {show(row["id"])}</summary><div>')
            for reason in row["failures"] + ([row["error"]] if row.get("error") else []):
                parts.append(f'<p class="fail">{show(reason)}</p>')
            if "ticket_count" in row:
                parts.append(f'Tickets written · {row["ticket_count"]}')
            previous = None
            for index, call in enumerate(row["trace"], 1):
                turn = call.get("turn")
                if turn and turn != previous:
                    previous = turn
                    parts.append(f'<h3>Turn {turn} · {show(row["turns"][turn-1])}</h3>')
                data = json.dumps({"arguments": call["arguments"], "result": call["result"]},
                                  indent=2, ensure_ascii=False)
                parts.append(f'<p><code>{index:02} / {show(call["tool"])}</code></p><pre>{show(data)}</pre>')
            for index, answer in enumerate(row.get("answers", []), 1):
                if answer != "[simulated response]":
                    parts.append(f'<p>Reply {index} · {show(answer)}</p>')
            parts.append('</div></details>')
    path.write_text("".join(parts) + "</main></html>", encoding="utf-8")
