"""Initialize capabilities from facts, then learn only newly confirmed orders."""
from collections import Counter, defaultdict
from datetime import datetime

from django.utils import timezone


def order_time(order):
    if order.ordered_at:
        return order.ordered_at
    header = order.header or {}
    snapshot = header.get("prototype") or {}
    contract = order.ordered_contract
    contract_header = contract.header_snapshot if contract else {}
    for value in [header.get("date"), header.get("orderDate"), snapshot.get("date"), contract_header.get("date"), contract_header.get("orderDate")]:
        if not isinstance(value, str):
            continue
        try:
            result = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return timezone.make_aware(result) if timezone.is_naive(result) else result
        except ValueError:
            continue
    return None


def backfill(apps):
    Supply = apps.get_model("procurement_management_api", "SupplierSupply")
    Item = apps.get_model("procurement_management_api", "Item")
    Line = apps.get_model("procurement_management_api", "PurchaseOrderLine")
    by_id = {row.pk: row for row in Item.objects.all()}
    by_code = {(row.code, row.unit): row for row in by_id.values()}
    existing_groups = set(Supply.objects.values_list("item_id", "kind"))
    dates, stats = defaultdict(dict), Counter()
    rows = Line.objects.filter(order__status="ordered", order__kind__in=["purchase", "outsource"], order__supplier_profile__isnull=False).select_related("order__supplier_profile", "order__ordered_contract")
    for line in rows.iterator():
        item = by_id.get(line.item_id) if line.item_id else by_code.get((line.item_code, line.unit))
        if not item:
            stats["unmatched"] += 1
            continue
        order = line.order
        supplier_id = order.supplier_profile.supplier_id
        defaults = {"enabled": item.enabled, "source": "history", "created_by_user_id": "supply-history"}
        if hasattr(Supply, "source_item_code"):
            # Do not duplicate imported pending identities when rerunning initialization.
            pending = Supply.objects.filter(supplier_id=supplier_id, source_item_code=item.code, source_unit=item.unit, kind=order.kind).first() if item.code else None
            if pending and pending.item_id != item.pk:
                stats["existing"] += 1
                continue
            defaults.update(source_item_code=item.code, source_item_name=item.name, source_model=item.model, source_unit=item.unit)
        _, created = Supply.objects.get_or_create(supplier_id=supplier_id, item_id=item.pk, kind=order.kind, defaults=defaults)
        stats["created" if created else "existing"] += 1
        date = order_time(order)
        if date:
            key = (item.pk, order.kind)
            dates[key][supplier_id] = max(date, dates[key].get(supplier_id, date))
        else:
            stats["missing_date"] += 1
    for (item_id, kind), suppliers in dates.items():
        if (item_id, kind) in existing_groups:
            continue
        latest = max(suppliers.values())
        winners = [pk for pk, value in suppliers.items() if value == latest]
        if len(winners) != 1 or Supply.objects.filter(item_id=item_id, kind=kind, is_preferred=True).exists():
            continue
        stats["preferred"] += Supply.objects.filter(item_id=item_id, kind=kind, supplier_id=winners[0], enabled=True, source="history").update(is_preferred=True)
    return {key: stats[key] for key in ["created", "existing", "unmatched", "missing_date", "preferred"]}


def learn_order(ctx, order):
    from ..audit.services import log
    from ..catalogs.models import Item
    from .supply_models import SupplierSupply
    from .supply_services import source_identity
    from ..shared.services import touch
    if order.status != "ordered" or order.kind not in {"purchase", "outsource"} or not order.supplier_profile_id:
        return
    lines = list(order.lines.all())
    # Resolve identities before acquiring locks, then use the same item ordering as maintenance.
    from django.db.models import Q
    items = list(Item.objects.filter(Q(pk__in=[line.item_id for line in lines if line.item_id]) | Q(code__in=[line.item_code for line in lines if not line.item_id])))
    by_id, by_code = {row.pk: row for row in items}, {(row.code, row.unit): row for row in items}
    matched = {item.pk for line in lines if (item := (by_id.get(line.item_id) if line.item_id else by_code.get((line.item_code, line.unit))))}
    list(Item.objects.select_for_update().filter(pk__in=matched).order_by("pk"))
    for item_id in sorted(matched):
        item = by_id[item_id]
        supplier_id = order.supplier_profile.supplier_id
        source = SupplierSupply.objects.select_for_update().filter(supplier_id=supplier_id, source_item_code=item.code, source_unit=item.unit, kind=order.kind).first() if item.code else None
        if source and source.item_id != item_id:
            if source.item_id is None:
                source.item = item
                touch(source, ctx)
                log(ctx, source, "supply.matched", {"orderId": str(order.pk), "itemId": str(item_id)}, object_type="supplier_supply")
            else:
                log(ctx, order, "supply.learning_skipped", {"reason": "原来源编码已关联其他物料，请核对供货关系"})
            continue
        row, created = SupplierSupply.objects.get_or_create(item_id=item_id, supplier_id=supplier_id, kind=order.kind,
            defaults={"source": "order", "created_by_user_id": ctx.user_id, **source_identity(item)})
        if created:
            log(ctx, row, "supply.learned", {"orderId": str(order.pk)}, object_type="supplier_supply")
    if any(not (by_id.get(line.item_id) if line.item_id else by_code.get((line.item_code, line.unit))) for line in lines):
        log(ctx, order, "supply.learning_skipped", {"reason": "部分采购明细无法精确匹配物料档案"})
