"""Record explicitly instrumented sync and async Python tools."""
import inspect
import json
from contextvars import ContextVar
from functools import wraps
from pathlib import Path
from time import perf_counter

from .report import render

_active = ContextVar("toolcheck_trace", default=None)


def _record(fn, args, kwargs):
    bound = inspect.signature(fn).bind(*args, **kwargs)
    arguments = {key: value for key, value in bound.arguments.items() if key not in ("self", "cls")}
    call = {"tool": fn.__name__, "arguments": arguments, "result": {"status": "error"}}
    _active.get().append(call)
    return call


def _wrap(fn, invoke):
    if inspect.iscoroutinefunction(fn):
        @wraps(fn)
        async def wrapper(*args, **kwargs):
            with invoke(args, kwargs) as finish:
                return finish(await fn(*args, **kwargs))
    else:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            with invoke(args, kwargs) as finish:
                return finish(fn(*args, **kwargs))
    return wrapper


def tool(fn):
    """Capture a tool call inside the nearest monitor."""
    from contextlib import contextmanager

    @contextmanager
    def invoke(args, kwargs):
        if _active.get() is None:
            yield lambda value: value
            return
        call = _record(fn, args, kwargs)

        def complete(value):
            call["result"] = value if isinstance(value, dict) and "status" in value else {
                "status": "ok", "value": value,
            }
            return value

        yield complete

    return _wrap(fn, invoke)


def monitor(fn=None, *, output="trace.json", rules=None, html="report.html"):
    """Record a single invocation. Use separate paths for concurrent runs."""
    from contextlib import contextmanager

    if fn is None:
        return lambda target: monitor(target, output=output, rules=rules, html=html)

    @contextmanager
    def invoke(args, kwargs):
        from agent_toolcheck import check

        trace = []
        token = _active.set(trace)
        start = perf_counter()
        try:
            yield lambda value: value
        finally:
            _active.reset(token)
        Path(output).write_text(json.dumps(trace, ensure_ascii=False, indent=2), encoding="utf-8")
        failures = check(trace, rules or [])
        if html:
            render({"model": "python", "results": [{
                "id": fn.__name__, "status": ("fail" if failures else "pass") if rules else "recorded",
                "failures": failures, "trace": trace, "duration_ms": round((perf_counter()-start)*1000),
            }]}, Path(html))
        if failures:
            raise AssertionError("\n".join(failures))

    return _wrap(fn, invoke)
