"""原值用于断言，输出时统一处理字段及其在消息中的副本。"""
import hmac
import os
import re
import secrets

MASK = "[已隐藏]"
ORDER_FIELDS = {"orderid", "订单号"}
FIELDS = {
    "apikey", "accesskey", "authorization", "password", "secret", "token",
    "accesstoken", "refreshtoken", "phone", "mobile", "phonenumber", "手机号", "密钥",
}
PATTERNS = (
    re.compile(r"(?i)\b(?:sk-[a-z0-9_-]{6,}|bearer\s+[^\s,;'\"]+)"),
    re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d[- ]?\d{4}[- ]?\d{4}(?!\d)"),
    re.compile(r"(?i)(?:api[_ -]?key|password|token|secret|phone)['\"]?\s*[:=]\s*['\"]?[^,\s'\"]+"),
)
ORDER_TEXT = re.compile(
    r"(?i)(订单号?|order(?:[_ -]?id)?|confirm)(['\"]?\s*[:：=#]?\s*['\"]?)"
    r"([A-Z0-9_-]*\d[A-Z0-9_-]*)"
)


def normalize(key):
    return re.sub(r"[-_\s]", "", str(key)).casefold()


def redact(data, extra=(), *, order_id_mode="mask"):
    extra = {normalize(key) for key in extra}
    if extra & {"status", "trace", "results", "failures", "attempts", "turns", "durationms",
                "passed", "passrate", "regressions", "errors", "ties", "improvements",
                "baseline", "candidate", "repeat", "turn", "answers", "bookings", "sampling"}:
        raise ValueError("脱敏字段不能与评测结构字段重名")
    if order_id_mode not in ("mask", "alias"):
        raise ValueError("订单号模式必须是 mask 或 alias")
    use_alias = order_id_mode == "alias" and not extra.intersection(ORDER_FIELDS)
    key = os.environ.get("TOOLCHECK_ALIAS_KEY", "").encode() or secrets.token_bytes(32)
    fields = FIELDS | extra
    private = set()
    orders = set()

    def collect(item, target=None):
        if isinstance(item, dict):
            for name, value in item.items():
                field = normalize(name)
                if target is private or field in fields:
                    collect(value, private)
                elif field in ORDER_FIELDS:
                    collect(value, orders)
                else:
                    collect(value, target)
        elif isinstance(item, (tuple, list)):
            for value in item:
                collect(value, target)
        elif target is not None and type(item) in (str, int) and str(item):
            target.add(str(item))
        elif isinstance(item, str):
            orders.update(match[3] for match in ORDER_TEXT.finditer(item))

    collect(data)

    def order_label(value):
        value = str(value)
        if not use_alias or value in private or not value:
            return MASK
        digest = hmac.new(key, value.encode(), "sha256").hexdigest()
        return f"[订单#{digest[:12]}]"

    replacements = {value: order_label(value) for value in orders}
    replacements.update(dict.fromkeys(private, MASK))
    # 单次替换，避免短订单号再次改写已生成的别名。
    literals = sorted(replacements, key=len, reverse=True)
    matcher = re.compile("|".join(map(re.escape, literals))) if literals else None

    def clean(item):
        if isinstance(item, dict):
            result = {}
            for name, value in item.items():
                field = normalize(name)
                if field in fields:
                    result[name] = MASK
                elif field in ORDER_FIELDS:
                    result[name] = order_label(value) if type(value) in (str, int) else MASK
                elif name == "status" and isinstance(value, str) and value in {
                    "pass", "fail", "tie", "error", "recorded"
                }:
                    result[name] = value
                else:
                    result[name] = clean(value)
            return result
        if isinstance(item, (tuple, list)):
            return [clean(value) for value in item]
        if isinstance(item, str):
            for pattern in PATTERNS:
                item = pattern.sub(MASK, item)
            if matcher:
                item = matcher.sub(lambda match: replacements[match[0]], item)
        return item

    return clean(data)
