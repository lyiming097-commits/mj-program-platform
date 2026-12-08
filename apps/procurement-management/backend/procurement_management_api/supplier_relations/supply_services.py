from django.db import transaction
from django.utils import timezone

from ..audit.services import log
from ..catalogs.models import Item, Supplier
from ..shared.errors import require
from ..shared.services import check_version, signature, touch
from ..shared.serializers import record
from .supply_models import SupplierSupply, SupplierSupplyCommand
from .material_scope import archive_items


def execute(ctx, data, callback):
    """Claim a global command before locking items; replays still require access."""
    ctx.require_business()
    digest = signature({"user": ctx.user_id, "actor": ctx.actor_user_id, "data": data})
    with transaction.atomic():
        command, created = SupplierSupplyCommand.objects.get_or_create(
            operation_id=data["operationId"],
            defaults={"signature": digest, "created_by_user_id": ctx.user_id},
        )
        require(command.signature == digest, "操作 ID 已被其他内容使用", code="IDEMPOTENCY_CONFLICT", status=409)
        if not created:
            return command.result
        result = callback()
        command.result = result
        command.save(update_fields=["result"])
        return result


def source_identity(item):
    return {"source_item_code": item.code, "source_item_name": item.name,
            "source_model": item.model, "source_unit": item.unit}


def set_price(row, data):
    if "referencePrice" not in data and "referencePriceDate" not in data:
        return
    value = data.get("referencePrice", row.reference_price)
    require(value is None or value >= 0, "参考价不能为负数")
    date = data.get("referencePriceDate", timezone.localdate()) if value is not None else None
    require(value is not None or data.get("referencePriceDate") is None, "没有参考价时不能填写价格日期")
    row.reference_price = value
    row.reference_price_date = date
    row.reference_price_source = "manual" if value is not None else ""
    row.reference_price_conflict = False


def clear_preferred(ctx, item_id, kind, exclude=None):
    for row in SupplierSupply.objects.filter(item_id=item_id, kind=kind, is_preferred=True).exclude(pk=exclude):
        row.is_preferred = False
        touch(row, ctx)
        log(ctx, row, "supply.preference_cleared", object_type="supplier_supply")


def create(ctx, data):
    def save():
        require(Supplier.objects.filter(pk=data["supplierId"]).exists(), "供应商不存在", code="NOT_FOUND", status=404)
        ids = set(data["itemIds"])
        items = list(archive_items().select_for_update(of=("self",)).filter(pk__in=ids).order_by("pk"))
        require(len(items) == len(ids) and all(row.enabled for row in items), "请选择物料档案中有效且启用的物料")
        require(not SupplierSupply.objects.filter(supplier_id=data["supplierId"], item_id__in=ids, kind=data["kind"]).exists(), "所选物料已有该类型的供货关系，请在列表中维护", code="SUPPLY_EXISTS", status=409)
        for item in items:
            if item.code:
                require(not SupplierSupply.objects.filter(supplier_id=data["supplierId"], source_item_code=item.code, source_unit=item.unit, kind=data["kind"]).exists(),
                        "所选物料已有来源记录，请在原供货关系中关联或维护", code="SUPPLY_EXISTS", status=409)
        require(not data["isPreferred"] or data["enabled"], "停用关系不能设为首选")
        result = []
        for item in items:
            if data["isPreferred"]:
                clear_preferred(ctx, item.pk, data["kind"])
            row = SupplierSupply(supplier_id=data["supplierId"], item=item, kind=data["kind"], enabled=data["enabled"],
                                 is_preferred=data["isPreferred"], note=data["note"], created_by_user_id=ctx.user_id, **source_identity(item))
            set_price(row, data)
            row.save()
            log(ctx, row, "supply.created", {"kind": row.kind, "itemId": item.pk, "supplierId": row.supplier_id}, object_type="supplier_supply")
            result.append({"id": str(row.pk), "version": str(row.row_version)})
        return {"items": result}
    return execute(ctx, data, save)


def patch(ctx, pk, data):
    def save():
        existing = SupplierSupply.objects.filter(pk=pk).first()
        require(existing is not None, "供货关系不存在", code="NOT_FOUND", status=404)
        target_id = data.get("itemId") or existing.item_id
        # Use the same item-before-relation lock order as creation and order learning.
        items = list(Item.objects.select_for_update().filter(pk__in={value for value in [existing.item_id, target_id] if value}).order_by("pk"))
        by_id = {str(item.pk): item for item in items}
        row = SupplierSupply.objects.select_for_update().filter(pk=pk).first()
        require(row is not None, "供货关系已删除，请刷新列表", code="NOT_FOUND", status=404)
        check_version(row, data["expectedVersion"])
        if "itemId" in data:
            require(row.item_id is None or str(row.item_id) == str(data["itemId"]), "已关联的物料不可替换，请新增对应供货关系")
            item = by_id.get(str(data["itemId"]))
            require(item is not None and item.enabled, "物料不存在或已停用")
            require(archive_items().filter(pk=item.pk).exists(), "只能关联物料档案中的正式物料")
            require(not row.source_unit or row.source_unit == item.unit, "来源单位与正式物料单位不一致，不能自动换算")
            require(not SupplierSupply.objects.filter(supplier_id=row.supplier_id, item=item, kind=row.kind).exclude(pk=row.pk).exists(),
                    "该物料已有同类型供货关系，请先核对原记录", code="SUPPLY_EXISTS", status=409)
            row.item = item
        enabled = data.get("enabled", row.enabled)
        preferred = data.get("isPreferred", row.is_preferred) if enabled else False
        require(not data.get("isPreferred") or enabled, "停用关系不能设为首选")
        require(not preferred or row.item_id is not None, "待关联物料不能设为首选")
        if row.item_id:
            require(not enabled or by_id[str(row.item_id)].enabled, "物料已停用，不能启用供货关系")
        if preferred:
            clear_preferred(ctx, row.item_id, row.kind, row.pk)
        row.enabled, row.is_preferred = enabled, preferred
        row.note = data.get("note", row.note)
        set_price(row, data)
        touch(row, ctx)
        log(ctx, row, "supply.updated", {key: value for key, value in data.items() if key not in {"operationId", "expectedVersion"}}, object_type="supplier_supply")
        return {"id": str(row.pk), "version": str(row.row_version)}
    return execute(ctx, {**data, "id": str(pk)}, save)


def delete(ctx, pk, data):
    def save():
        # Match creation, editing and order learning: item before relationship.
        list(Item.objects.select_for_update().filter(pk=data["itemId"]))
        row = SupplierSupply.objects.select_for_update().filter(pk=pk).first()
        require(row is not None, "供货关系已删除，请刷新列表", code="NOT_FOUND", status=404)
        check_version(row, data["expectedVersion"])
        require(row.item_id == data["itemId"], "物料关联已变化，请刷新列表", code="SUPPLY_ITEM_CONFLICT", status=409)
        require(archive_items().filter(pk=row.item_id).exists(), "只能管理物料档案中的供货关系")
        snapshot = record(row)
        snapshot["supplierName"] = row.supplier.name
        result = {"id": str(row.pk), "itemId": str(row.item_id), "supplierId": str(row.supplier_id)}
        log(ctx, row, "supply.deleted", {"snapshot": snapshot}, object_type="supplier_supply")
        row.delete()
        return result
    return execute(ctx, {**data, "id": str(pk), "action": "delete"}, save)
