"""进程内串行写入报告，同名旧报告保留在历史目录。"""
from datetime import datetime
import json
from pathlib import Path
from shutil import copyfileobj
from threading import Lock
from uuid import uuid4

from .report import render

_lock = Lock()


def save_reports(output, html, report, *, trace_only=False):
    paths = [Path(path) for path in (output, html) if path]
    if len({p.resolve() for p in paths}) != len(paths):
        raise ValueError("JSON 与 HTML 路径不能相同")
    with _lock:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "-" + uuid4().hex[:8]
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.is_file():
                archive = path.parent / ".toolcheck-history"
                archive.mkdir(exist_ok=True)
                backup = archive / f"{path.stem}-{stamp}{path.suffix}"
                with path.open("rb") as source, backup.open("xb") as target:
                    copyfileobj(source, target)
        if output:
            data = report["results"][0]["trace"] if trace_only else report
            Path(output).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if html:
            render(report, Path(html))
