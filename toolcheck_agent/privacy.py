"""输出前统一处理结构化字段及其在对话、断言中的副本。"""
import re

MASK = "[已隐藏]"
FIELDS = {
    "apikey", "accesskey", "authorization", "password", "secret", "token",
    "accesstoken", "refreshtoken", "phone", "mobile", "phonenumber", "orderid",
    "订单号", "手机号", "密钥",
}
PATTERNS = (
    re.compile(r"(?i)\b(?:sk-[a-z0-9_-]{6,}|bearer\s+[^\s,;'\"]+)"),
    re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d[- ]?\d{4}[- ]?\d{4}(?!\d)"),
    re.compile(r"(?i)(?:订单号?|order(?:[_ -]?id)?|confirm)\s*[:：=#]?\s*[A-Z0-9-]*\d[A-Z0-9-]*"),
    re.compile(r"(?i)(?:api[_ -]?key|password|token|secret|order_id|phone)['\"]?\s*[:=]\s*['\"]?[^,\s'\"]+"),
)


def normalize(key):
    return re.sub(r"[-_\s]", "", str(key)).casefold()


def redact(data, extra=()):
    extra = {normalize(key) for key in extra}
    if extra & {"status", "trace", "results", "failures", "attempts", "turns", "durationms",
                "passed", "passrate", "regressions", "errors", "ties", "improvements",
                "baseline", "candidate", "repeat", "turn", "answers", "bookings"}:
        raise ValueError("脱敏字段不能与评测结构字段重名")
    fields = FIELDS | extra
    values = set()

    def collect(item, private=False):
        if isinstance(item, dict):
            for key, value in item.items():
                collect(value, private or normalize(key) in fields)
        elif isinstance(item, (tuple, list)):
            for value in item:
                collect(value, private)
        elif private and isinstance(item, (str, int)) and not isinstance(item, bool):
            if str(item):
                values.add(str(item))

    collect(data)
    literals = sorted(values, key=len, reverse=True)

    def clean(item):
        if isinstance(item, dict):
            result = {}
            for key, value in item.items():
                if normalize(key) in fields:
                    result[key] = MASK
                elif key == "status" and isinstance(value, str) and value in {
                    "pass", "fail", "tie", "error", "recorded"
                }:
                    result[key] = value
                else:
                    result[key] = clean(value)
            return result
        if isinstance(item, (tuple, list)):
            return [clean(value) for value in item]
        if isinstance(item, str):
            for pattern in PATTERNS:
                item = pattern.sub(MASK, item)
            for value in literals:
                item = item.replace(value, MASK)
        return item

    return clean(data)
