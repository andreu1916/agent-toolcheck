"""记录使用装饰器接入的同步与异步工具。"""
from contextlib import contextmanager
import inspect
from contextvars import ContextVar
from functools import wraps
from time import perf_counter

from .privacy import redact
from .storage import save_reports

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
    """把工具调用写入当前监控上下文。"""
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


def monitor(fn=None, *, output="trace.json", rules=None, html="report.html",
            redact_fields=(), mask=True, order_id_mode="mask"):
    """检查原始调用，写出脱敏后的轨迹和报告，并保留上一次结果。"""
    if fn is None:
        return lambda target: monitor(target, output=output, rules=rules, html=html,
                                      redact_fields=redact_fields, mask=mask, order_id_mode=order_id_mode)

    @contextmanager
    def invoke(args, kwargs):
        from agent_toolcheck import check

        trace = []
        token = _active.set(trace)
        start = perf_counter()
        error = None
        try:
            yield lambda value: value
        except BaseException as exc:
            error = type(exc).__name__
            raise
        finally:
            _active.reset(token)
            failures = check(trace, rules or [])
            status = "pass" if rules else "recorded"
            if failures:
                status = "fail"
            report = {"model": "python", "results": [{
                "id": fn.__name__, "status": "error" if error else status, "error": error,
                "failures": failures, "trace": trace, "duration_ms": round((perf_counter()-start)*1000),
            }]}
            if mask:
                report = redact([rules, report], redact_fields, order_id_mode=order_id_mode)[1]
            save_reports(output, html, report, trace_only=True)
        if failures:
            raise AssertionError("\n".join(report["results"][0]["failures"]))

    return _wrap(fn, invoke)
