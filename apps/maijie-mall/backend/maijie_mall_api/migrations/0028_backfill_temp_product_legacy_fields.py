import json

from django.db import migrations


def decode(value):
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def legacy_rows(value):
    parsed = decode(value)
    if isinstance(parsed, dict):
        return [
            {"id": str(index + 1), "scheme": f"{key}：{val}", "tender": "", "bid": ""}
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


def backfill(apps, schema_editor):
    TempProduct = apps.get_model("maijie_mall_api", "TempProduct")
    for item in TempProduct.objects.all().iterator():
        if item.archive_parameters:
            continue
        rows = legacy_rows(item.specs)
        if rows:
            item.archive_parameters = rows
            item.save(update_fields=["archive_parameters"])


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0027_tempproduct_archive_parameters_and_more")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
