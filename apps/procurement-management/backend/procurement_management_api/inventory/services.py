from django.db import transaction
from ..shared.services import find, get_locked, touch, signature
from ..shared.errors import require
from ..catalogs.models import Ledger, Item
from ..audit.services import log
from .models import InventoryPolicy, StockConfirmation
from .queries import policy_projection
from .warehouse_thresholds import refresh_threshold


@transaction.atomic
def save_policy(ctx, data, pk=None):
    ctx.require_business()
    ledger, item = find(Ledger, data["ledgerId"]), find(Item, data["itemId"])
    Ledger.objects.select_for_update(no_key=True).get(pk=ledger.pk)
    threshold = refresh_threshold(item, ledger.pk)
    require(threshold is not None, '仓储安全库存未读取成功，请刷新后重试', code='WAREHOUSE_SAFETY_UNAVAILABLE', status=409)
    require(data['targetQuantity'] is None or data['targetQuantity'] >= threshold.safety_quantity,
            f'目标库存不能低于仓储安全库存 {threshold.safety_quantity}')
    if pk:
        policy = get_locked(InventoryPolicy.objects.all(), pk, data["expectedVersion"])
        require(
            policy.ledger_id == ledger.pk and policy.item_id == item.pk,
            "库存参数不能更换账套或物料",
        )
    else:
        require(
            not InventoryPolicy.objects.filter(ledger=ledger, item=item).exists(),
            "该账套物料已有库存参数",
            status=409,
        )
        policy = InventoryPolicy(
            ledger=ledger, item=item, created_by_user_id=ctx.user_id
        )
    for key, field in {
        "targetQuantity": "target_quantity",
        "replenishmentDays": "replenishment_days",
        "dailyConsumption": "daily_consumption",
        "defaultSupply": "default_supply",
    }.items():
        setattr(policy, field, data[key])
    if pk:
        touch(policy, ctx)
    else:
        policy.save()
    log(ctx, policy, "save_inventory_policy")
    return policy


@transaction.atomic
def confirm_stock(ctx, pk, data):
    ctx.require_business()
    # Use ledger -> policy order, matching demand creation and policy editing.
    original = find(InventoryPolicy, pk)
    Ledger.objects.select_for_update(no_key=True).get(pk=original.ledger_id)
    policy = get_locked(InventoryPolicy.objects.all(), pk, data["expectedVersion"])
    require(refresh_threshold(policy.item, policy.ledger_id) is not None,
            '仓储安全库存未读取成功，请刷新后重试', code='WAREHOUSE_SAFETY_UNAVAILABLE', status=409)
    projection = policy_projection(policy)
    digest = signature(
        {
            "projection": {key: value for key, value in projection.items() if key != 'safetyAsOf'},
            "quantity": data["quantity"],
            "due": data["requestedDueDate"],
        }
    )
    existing = StockConfirmation.objects.filter(
        policy=policy, source_signature=digest
    ).first()
    if existing:
        return existing.document
    from ..demands.serializers import DemandInput
    from ..demands.services import save_demand

    payload = {
        "ledgerId": str(policy.ledger_id),
        "kind": "stock",
        "title": f"{policy.item.name}备库需求",
        "requesterUserId": ctx.user_id,
        "requestedDueDate": data["requestedDueDate"],
        "note": data["note"],
        "duplicateStockConfirmed": data["duplicateStockConfirmed"],
        "lines": [
            {
                "itemId": str(policy.item_id),
                "itemName": policy.item.name,
                "itemCode": policy.item.code,
                "unit": policy.item.unit,
                "quantity": str(data["quantity"]),
                "supply": policy.default_supply,
                "itemCategory": policy.item.kind,
            }
        ],
    }
    serializer = DemandInput(data=payload)
    serializer.is_valid(raise_exception=True)
    doc = save_demand(ctx, serializer.validated_data, stock_origin="inventory")
    StockConfirmation.objects.create(
        ledger=policy.ledger,
        policy=policy,
        source_signature=digest,
        document=doc,
        created_by_user_id=ctx.user_id,
    )
    log(ctx, policy, "confirm_stock", {"documentId": str(doc.pk)})
    return doc
