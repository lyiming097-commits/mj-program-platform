import json


def decode_json(value):
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def legacy_archive_parameters(value):
    parsed = decode_json(value)
    if isinstance(parsed, dict):
        return [
            {
                "id": str(index + 1),
                "scheme": f"{key}：{val}",
                "tender": "",
                "bid": "",
            }
            for index, (key, val) in enumerate(parsed.items())
            if str(key or "").strip() or str(val or "").strip()
        ]
    if isinstance(parsed, list):
        rows = []
        for index, item in enumerate(parsed):
            if isinstance(item, dict):
                key = str(item.get("key") or item.get("name") or "").strip()
                value_text = str(item.get("value") or item.get("text") or "").strip()
                scheme = str(item.get("scheme") or "").strip()
                if not scheme and key and value_text:
                    scheme = f"{key}：{value_text}"
                scheme = scheme or value_text or key
            else:
                scheme = str(item or "").strip()
            if scheme:
                rows.append({"id": str(index + 1), "scheme": scheme, "tender": "", "bid": ""})
        return rows
    text = str(value or "").strip()
    return [{"id": "1", "scheme": text, "tender": "", "bid": ""}] if text else []


def effective_archive_parameters(archive_parameters, specs=""):
    if isinstance(archive_parameters, list) and archive_parameters:
        rows = []
        for index, item in enumerate(archive_parameters):
            if isinstance(item, dict):
                scheme = str(item.get("scheme") or "").strip()
                tender = str(item.get("tender") or "").strip()
                bid = str(item.get("bid") or "").strip()
                if not scheme:
                    key = str(item.get("key") or item.get("name") or "").strip()
                    value_text = str(item.get("value") or item.get("text") or "").strip()
                    scheme = f"{key}：{value_text}" if key and value_text else value_text or key
                if scheme or tender or bid:
                    rows.append({
                        "id": str(item.get("id") or index + 1),
                        "scheme": scheme,
                        "tender": tender,
                        "bid": bid,
                    })
            else:
                text = str(item or "").strip()
                if text:
                    rows.append({"id": str(index + 1), "scheme": text, "tender": "", "bid": ""})
        return rows
    if isinstance(archive_parameters, dict) and archive_parameters:
        return legacy_archive_parameters(archive_parameters)
    return legacy_archive_parameters(specs)


def image_urls(value):
    parsed = decode_json(value)
    candidates = parsed if isinstance(parsed, list) else [parsed]
    return [str(item).strip()[:500] for item in candidates if str(item or "").strip()]
