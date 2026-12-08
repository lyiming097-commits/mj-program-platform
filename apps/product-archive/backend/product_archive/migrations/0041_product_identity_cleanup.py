from django.db import migrations


IDENTITY_KEYS = (
    "id",
    "internalId",
    "code",
    "kingdeeCode",
    "kingdee_code",
    "sourceKingdee",
    "sourceProductId",
    "source_product_id",
    "legacyKingdeeCode",
    "kingdeeCodeConflict",
    "kingdeeCodeConflictReason",
    "kingdeeCodeConflictOwner",
)
PLACEHOLDERS = {"", "-", "--", "n/a", "na", "none", "null", "无"}


def text(value):
    return str(value or "").strip()


def meaningful(value):
    value = text(value)
    lowered = value.casefold()
    return value and lowered not in PLACEHOLDERS and not lowered.startswith("暂无")


def legacy_kingdee_candidate(product):
    payload = product.payload if isinstance(product.payload, dict) else {}
    # ``kingdeeCode``/``kingdee_code`` and the old payload ``code`` were the
    # product business-code fields in successive payload formats.  The source
    # field is only a last-resort fallback; it must not overwrite a formal
    # business code just because both happen to be present.
    for key in ("kingdeeCode", "kingdee_code", "code", "sourceKingdee"):
        value = text(payload.get(key))
        if not meaningful(value):
            continue
        # After the earlier identity migration, identity aliases can contain
        # the internal relation key. Do not promote that key back to Kingdee.
        if key in {"kingdeeCode", "kingdee_code", "code"} and value == text(product.code):
            continue
        return value
    return ""


def clean_product_payload(payload):
    result = dict(payload or {})
    for key in IDENTITY_KEYS:
        result.pop(key, None)
    return result


def forwards(apps, schema_editor):
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    rows = list(Product.objects.all().order_by("id"))
    used = {
        text(row.kingdee_code).casefold(): row
        for row in rows
        if meaningful(row.kingdee_code)
    }
    planned = {}
    conflicts = []

    for row in rows:
        current = text(row.kingdee_code)
        candidate = current if meaningful(current) else legacy_kingdee_candidate(row)
        if candidate and candidate.casefold() in planned:
            conflicts.append((row.code, candidate, planned[candidate.casefold()].code))
            continue
        owner = used.get(candidate.casefold()) if candidate else None
        if owner is not None and owner.pk != row.pk:
            conflicts.append((row.code, candidate, owner.code))
            continue
        if candidate:
            planned[candidate.casefold()] = row

    if conflicts:
        details = "; ".join(
            f"{product_code} 与 {owner_code} 的金蝶代码 {kingdee_code} 冲突"
            for product_code, kingdee_code, owner_code in conflicts[:10]
        )
        raise RuntimeError(f"产品身份清理发现重复金蝶代码，请先处理：{details}")

    for row in rows:
        current = text(row.kingdee_code)
        candidate = current if meaningful(current) else legacy_kingdee_candidate(row)
        payload = clean_product_payload(row.payload)
        Product.objects.filter(pk=row.pk).update(
            kingdee_code=candidate or None,
            payload=payload,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0040_base_bom_gross_weight_defaults"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
