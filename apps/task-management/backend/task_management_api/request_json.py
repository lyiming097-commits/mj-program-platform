"""Bounded JSON parsing shared by task API entry points."""
import json
import math
import re

from django.core.exceptions import RequestDataTooBig


MAX_JSON_DEPTH = 128
INVALID_TEXT = re.compile(r"[\x00\ud800-\udfff]")


def read_object(request, *, allow_empty=True):
    try:
        raw = request.body.decode("utf-8")
        value = json.loads(raw or "{}" if allow_empty else raw)
    except (ValueError, UnicodeError, RecursionError, RequestDataTooBig) as exc:
        raise ValueError("请求内容不是有效的 JSON 对象") from exc
    if not isinstance(value, dict):
        raise ValueError("请求内容必须为 JSON 对象")
    pending = [(value, 0)]
    while pending:
        item, depth = pending.pop()
        if depth > MAX_JSON_DEPTH:
            raise ValueError("请求内容嵌套过深")
        if isinstance(item, str):
            if INVALID_TEXT.search(item):
                raise ValueError("文字含有无法保存的字符")
        elif isinstance(item, float) and not math.isfinite(item):
            raise ValueError("请求内容包含无效数字")
        elif isinstance(item, dict):
            pending.extend((key, depth + 1) for key in item)
            pending.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in item)
    return value
