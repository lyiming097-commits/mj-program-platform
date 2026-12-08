"""Retire the import-only A0 source after moving its exact value into BOM.

Only current product payloads change. Immutable audit/publication snapshots keep
their original evidence; API readers normalize historical snapshots separately.
"""
from copy import deepcopy
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP

from django.db import migrations, transaction
from django.utils import timezone


MIGRATION_CODE = "COOP-BOM-UNIFY-20261127"
OPERATOR = "maintenance:user-authorized:cooperative-bom-unification"
DOMAIN = "合作设备"
RULES = (
    ("a0Auto", "bomPrice", "a0Factor"),
    ("a1Auto", "a0Auto", "a1Factor"),
    ("salespersonAuto", "a1Approved", "salespersonFactor"),
    ("dealerAuto", "salespersonAuto", "dealerFactor"),
    ("budgetAuto", "dealerAuto", "budgetFactor"),
    ("marketAuto", "budgetAuto", "marketFactor"),
)


def decimal(value):
    if value is None or isinstance(value, bool) or not str(value).strip():
        return None
    try:
        result = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None


def automatic_prices(prices, *, legacy):
    """Frozen before/after rules; never import the changing runtime calculator."""
    result = {key: None for key, _, _ in RULES}
    for key, source, factor_key in RULES:
        base = decimal(prices.get("a0Base")) if key == "a0Auto" and legacy else None
        if base is not None:
            result[key] = base
            continue
        amount = result[source] if source in result else decimal(prices.get(source))
        factor = decimal(prices.get(factor_key))
        if amount is None or factor is None or factor == 0:
            continue
        if key == "a0Auto" and not legacy and factor == 1:
            result[key] = amount
            continue
        value = amount / factor
        if value < 10:
            result[key] = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        else:
            step = Decimal(1000 if value >= 10000 else 100 if value >= 1000 else 10 if value >= 100 else 1)
            result[key] = (value / step).to_integral_value(rounding=ROUND_CEILING) * step
    return result


def migrated_prices(prices, domain):
    after = deepcopy(prices)
    raw_base = after.pop("a0Base")
    base = decimal(raw_base)
    if base is None:
        if raw_base not in (None, ""):
            raise RuntimeError("Invalid legacy A0 source; review before migrating")
        return after
    if domain != DOMAIN:
        raise RuntimeError("Legacy A0 outside cooperative equipment; review before migrating")
    if base < 0 or base >= Decimal("1e18") or base.quantize(Decimal("0.01")) != base:
        raise RuntimeError("Legacy A0 is outside supported BOM precision/range")
    bom = decimal(after.get("bomPrice"))
    if bom is not None and bom != base:
        raise RuntimeError("BOM differs from the imported A0; do not overwrite a maintained BOM")
    if bom is None and after.get("bomPrice") not in (None, ""):
        raise RuntimeError("Invalid current BOM; review before migrating")
    after.update(bomPrice=deepcopy(raw_base), a0Factor=1)
    if automatic_prices(prices, legacy=True) != automatic_prices(after, legacy=False):
        raise RuntimeError("Price chain would change during BOM unification")
    return after


def check_pending(apps, alias, ids):
    Modification = apps.get_model("product_archive", "ProductArchivePriceModification")
    Submission = apps.get_model("product_archive", "ProductArchivePriceSubmission")
    Flow = apps.get_model("product_archive", "ProductArchivePriceChangeFlow")
    if Modification.objects.using(alias).filter(product_id__in=ids).exclude(status="published").exists():
        raise RuntimeError("Affected product has an unfinished price modification")
    if Submission.objects.using(alias).filter(product_id__in=ids).exists():
        raise RuntimeError("Affected product has an unfinished price submission")
    for flow in Flow.objects.using(alias).exclude(status="published").only("products").iterator():
        if any(str(item.get("productId")) in ids for item in flow.products if isinstance(item, dict)):
            raise RuntimeError("Affected product has an unfinished price change flow")


def record_change(apps, alias, product, before, after, action, code):
    History = apps.get_model("product_archive", "ProductArchiveHistory")
    Change = apps.get_model("product_archive", "ProductArchiveBomPriceChange")
    Note = apps.get_model("product_archive", "ProductArchiveBomPriceChangeNote")
    previous = decimal(before.get("bomPrice")) or Decimal(0)
    current = decimal(after.get("bomPrice")) or Decimal(0)
    change_id = None
    if previous != current:
        change = Change.objects.using(alias).create(
            product_id=product.pk, previous_price=previous, current_price=current,
            delta_amount=current - previous, changed_by=OPERATOR,
            changed_by_name="用户指令 / 价格字段统一迁移",
        )
        change_id = change.pk
        Note.objects.using(alias).create(
            change_id=change.pk, content=action,
            created_by=OPERATOR, created_by_name="用户指令 / 价格字段统一迁移",
        )
    History.objects.using(alias).create(
        code=code, target_type="product", target_id=str(product.pk), action=action,
        operator=OPERATOR, time_text=timezone.now().isoformat(),
        payload={"migration": MIGRATION_CODE, "before": before, "after": after,
                 "bom_price_change_id": change_id},
    )


def move_a0_to_bom(apps, schema_editor):
    alias = schema_editor.connection.alias
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    with transaction.atomic(using=alias):
        planned = []
        candidates = Product.objects.using(alias).filter(payload__priceInfo__has_key="a0Base")
        for product in candidates.select_for_update().order_by("pk").iterator():
            payload = product.payload if isinstance(product.payload, dict) else {}
            prices = payload.get("priceInfo")
            if not isinstance(prices, dict) or "a0Base" not in prices:
                continue
            planned.append((product, deepcopy(payload), migrated_prices(prices, product.product_domain)))
        check_pending(apps, alias, {str(product.pk) for product, _, _ in planned})
        for product, payload, after in planned:
            before = deepcopy(payload["priceInfo"])
            payload["priceInfo"] = after
            product.payload = payload
            product.save(using=alias, update_fields=["payload", "updated_at"])
            record_change(apps, alias, product, before, after,
                          "合作设备价格字段统一：导入A0迁入BOM，系数1，移除独立A0字段",
                          f"{MIGRATION_CODE}:{product.pk}")


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0091_price_change_entry_stage")]
    # Restoration is a separately reviewed operation using the per-product
    # before/after audit and release backup, never an unconditional overwrite.
    operations = [migrations.RunPython(move_a0_to_bom)]
