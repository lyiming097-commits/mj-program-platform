"""Audited maintenance import of shared capabilities, never purchase execution facts."""
import json
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from uuid import NAMESPACE_URL, UUID, uuid5

from django.db.models import Q

from ..audit.services import log
from ..catalogs.models import Item, Supplier
from ..purchases.models import PurchaseOrderLine
from ..shared.errors import require
from ..shared.services import signature, touch
from .supply_models import SupplierSupply, SupplierSupplyCommand
from .supply_services import execute


def normalized(value):
    return unicodedata.normalize("NFKC", str(value or "")).strip().casefold()


def require_admin(ctx):
    ctx.require_business()
    require(ctx.can_manage_settings, "供应商物料批次维护需要应用管理员权限", code="ADMIN_REQUIRED", status=403)


def batch_id(manifest):
    return uuid5(NAMESPACE_URL, "procurement:supplier-materials:v1:" + manifest["fileDigest"])


def validate_manifest(manifest):
    require(manifest.get("formatVersion") == 1 and manifest.get("currency") == "CNY", "不支持的供应商物料整理格式或币种")
    digest = manifest.get("fileDigest", "")
    require(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "源文件摘要无效")
    require(manifest.get("fileName") and manifest.get("sheet") and manifest.get("historySheet"), "缺少来源文件或工作表信息")
    rows = manifest.get("relations", [])
    require(isinstance(rows, list) and 0 < len(rows) <= 10000, "供应商物料条数无效")
    keys, source_lines = set(), set()
    for row in rows:
        for key, length in [("supplier", 255), ("code", 128), ("name", 255), ("model", 500), ("unit", 32)]:
            value = row.get(key)
            require(isinstance(value, str) and len(value) <= length and (bool(value.strip()) or key == "model"), "供应商物料字段无效：" + key)
        require(row.get("kind") == "purchase", "此导入仅支持普通供货")
        key = (normalized(row["supplier"]), row["code"], row["unit"], row["kind"])
        require(key not in keys, "整理数据存在重复供货关系"); keys.add(key)
        evidence = row.get("priceEvidence", [])
        require(bool(evidence) and bool(row.get("sourceRows")), "缺少原表行及采购价格依据")
        dated = []
        try:
            for entry in evidence:
                require(normalized(entry["供应商"]) == key[0] and entry["物料长代码"] == row["code"] and entry["单位"] == row["unit"] and entry["币别"] == "人民币", "采购依据与供应商物料不一致")
                day = datetime.strptime(entry["日期"], "%Y/%m/%d").date()
                price = Decimal(entry["实际含税单价"])
                require(price.is_finite() and price >= 0 and price == price.quantize(Decimal("0.000001")), "采购依据单价无效")
                dated.append((day, price))
            newest = max(day for day, _ in dated)
            prices = {price for day, price in dated if day == newest}
            expected = next(iter(prices)) if len(prices) == 1 else None
            actual = Decimal(row["referencePrice"]) if row["referencePrice"] is not None else None
            require(actual == expected and row["referencePriceConflict"] == (len(prices) > 1), "参考价不符合最新采购日期规则")
            require(row["referencePriceDate"] == (newest.isoformat() if expected is not None else None), "参考价格日期不一致")
            for origin in row["sourceRows"]:
                require(origin["sourceLine"] not in source_lines, "重复的供应商物料原表行")
                source_lines.add(origin["sourceLine"])
                require(normalized(origin["supplier"]) == key[0] and origin["code"] == row["code"], "原表行与供货关系不一致")
                require(any(normalized(entry["物料名称"]) == normalized(origin["name"]) and normalized(entry["规格型号"]) == normalized(origin["model"]) and Decimal(entry["实际含税单价"]) == Decimal(origin["price"]) for entry in evidence), "原表价格缺少对应的采购依据")
        except (ValueError, KeyError, TypeError, InvalidOperation):
            require(False, "供应商物料来源或价格格式无效")
    statistics = {"sourceRows": len(source_lines), "relations": len(rows), "suppliers": len({key[0] for key in keys}),
                  "referencePriceReady": sum(row["referencePrice"] is not None for row in rows),
                  "referencePriceConflict": sum(row["referencePriceConflict"] for row in rows),
                  "zeroReferencePrice": sum(row["referencePrice"] is not None and Decimal(row["referencePrice"]) == 0 for row in rows)}
    require(manifest.get("statistics") == statistics, "整理统计与逐行数据不一致")
    return statistics


def projection(ctx, manifest, *, lock=False):
    require_admin(ctx)
    statistics = validate_manifest(manifest)
    supplier_query = Supplier.objects.order_by("pk")
    codes = {row["code"] for row in manifest["relations"]}
    item_query = Item.objects.filter(code__in=codes).order_by("pk")
    if lock:
        supplier_query, item_query = supplier_query.select_for_update(), item_query.select_for_update()
    suppliers, items = defaultdict(list), defaultdict(list)
    for supplier in supplier_query:
        suppliers[normalized(supplier.name)].append(supplier)
    for item in item_query:
        items[(item.code, item.unit)].append(item)
    existing = list(SupplierSupply.objects.values("id", "supplier_id", "item_id", "source_item_code", "source_unit", "kind"))
    existing_ids = {str(row["id"]) for row in existing}
    existing_items = {(row["supplier_id"], row["item_id"], row["kind"]) for row in existing if row["item_id"]}
    existing_sources = {(row["supplier_id"], row["source_item_code"], row["source_unit"], row["kind"]) for row in existing if row["source_item_code"]}
    batch, mappings, counts = batch_id(manifest), [], Counter()
    for row in manifest["relations"]:
        found = suppliers[normalized(row["supplier"])]
        require(len(found) == 1, "供应商缺失或同名多档：" + row["supplier"], code="SUPPLY_IMPORT_CONFLICT", status=409)
        supplier = found[0]
        matches = items[(row["code"], row["unit"])]
        require(len(matches) <= 1, "物料编码和单位不唯一", code="SUPPLY_IMPORT_CONFLICT", status=409)
        item = matches[0] if matches else None
        identity = json.dumps([normalized(row["supplier"]), row["code"], row["unit"], row["kind"]], ensure_ascii=False, separators=(",", ":"))
        pk = str(uuid5(batch, identity))
        require(pk not in existing_ids and (supplier.pk, row["code"], row["unit"], row["kind"]) not in existing_sources
                and (not item or (supplier.pk, item.pk, row["kind"]) not in existing_items),
                "已有供货关系冲突，整批停止：" + row["supplier"] + " / " + row["code"], code="SUPPLY_IMPORT_CONFLICT", status=409)
        counts["linked" if item else "pending"] += 1
        mappings.append({"id": pk, "supplierId": str(supplier.pk), "supplierCode": supplier.code,
                         "supplierName": supplier.name, "supplierVersion": supplier.row_version,
                         "itemId": str(item.pk) if item else None, "itemVersion": item.row_version if item else None,
                         "itemEnabled": item.enabled if item else None, "code": row["code"], "unit": row["unit"], "kind": row["kind"],
                         "referencePrice": row["referencePrice"], "referencePriceDate": row["referencePriceDate"],
                         "sourceLines": [origin["sourceLine"] for origin in row["sourceRows"]]})
    result = {"batchId": str(batch), "manifestDigest": signature(manifest), "statistics": {**statistics, "linked": counts["linked"], "pending": counts["pending"]}, "mappings": mappings}
    result["projectionDigest"] = signature(result)
    return result


def apply_import(ctx, manifest, expected_projection):
    require_admin(ctx)
    validate_manifest(manifest)
    batch = batch_id(manifest)
    data = {"operationId": batch, "action": "supplier_material_import", "manifestDigest": signature(manifest)}

    def save():
        plan = projection(ctx, manifest, lock=True)
        require(expected_projection and plan["projectionDigest"] == expected_projection, "生产数据基线已变化，请重新预检和核对映射", code="IMPORT_BASELINE_CHANGED", status=409)
        for mapping, origin in zip(plan["mappings"], manifest["relations"]):
            row = SupplierSupply.objects.create(
                id=mapping["id"], supplier_id=mapping["supplierId"], item_id=mapping["itemId"], kind=origin["kind"],
                source_item_code=origin["code"], source_item_name=origin["name"], source_model=origin["model"], source_unit=origin["unit"],
                reference_price=origin["referencePrice"], reference_price_date=origin["referencePriceDate"],
                reference_price_source="import" if origin["referencePrice"] is not None else "", reference_price_conflict=origin["referencePriceConflict"],
                source="import", enabled=mapping["itemEnabled"] is not False, is_preferred=False, import_batch_id=batch,
                source_snapshot={"fileName": manifest["fileName"], "fileDigest": manifest["fileDigest"], "sheet": manifest["sheet"],
                                 "historySheet": manifest["historySheet"], "batchNote": manifest["batchNote"], "currency": "CNY",
                                 "sourceRows": origin["sourceRows"], "priceEvidence": origin["priceEvidence"]},
                created_by_user_id=ctx.user_id)
            log(ctx, row, "supply.imported", {"batchId": str(batch), "sourceLines": mapping["sourceLines"], "batchNote": manifest["batchNote"]}, object_type="supplier_supply")
        persisted = SupplierSupply.objects.filter(import_batch_id=batch)
        require(persisted.count() == plan["statistics"]["relations"] and persisted.filter(item__isnull=True).count() == plan["statistics"]["pending"], "批次写入校验失败")
        expected_by_id = {mapping["id"]: mapping for mapping in plan["mappings"]}
        for row in persisted:
            expected = expected_by_id[str(row.pk)]
            require(row.reference_price == (None if expected["referencePrice"] is None else Decimal(expected["referencePrice"])), "批次价格校验失败")
        return plan

    result = execute(ctx, data, save)
    require(not result.get("undo"), "该批次已经撤销，不允许重跑恢复已删除资料", code="BATCH_UNDONE", status=409)
    return result


def undo_import(ctx, batch):
    require_admin(ctx)
    batch = UUID(str(batch))

    def save():
        command = SupplierSupplyCommand.objects.select_for_update().filter(operation_id=batch).first()
        require(command is not None and command.result.get("batchId") == str(batch), "供应商物料导入批次不存在", code="NOT_FOUND", status=404)
        if command.result.get("undo"):
            return command.result["undo"]
        expected = {mapping["id"] for mapping in command.result["mappings"]}
        item_ids = list(SupplierSupply.objects.filter(pk__in=expected).exclude(item__isnull=True).values_list("item_id", flat=True))
        list(Item.objects.select_for_update().filter(pk__in=item_ids).order_by("pk"))
        rows = list(SupplierSupply.objects.select_for_update().filter(pk__in=expected).order_by("pk"))
        removed, preserved = [], []
        for row in rows:
            reason = ""
            if row.import_batch_id != batch or row.row_version != 1 or row.updated_by_user_id:
                reason = "资料已被后续维护"
            else:
                identities = Q(pk__in=[])
                if row.item_id:
                    identities |= Q(item_id=row.item_id) | Q(item__isnull=True, item_code=row.item.code, unit=row.item.unit)
                if row.source_item_code:
                    identities |= Q(item__isnull=True, item_code=row.source_item_code, unit=row.source_unit)
                # Drafts may predate the import and acquire lines or be ordered
                # afterwards. Preserve any matching real document, regardless
                # of its header creation date.
                if PurchaseOrderLine.objects.filter(identities, order__supplier_profile__supplier_id=row.supplier_id,
                                                     order__kind=row.kind).exists():
                    reason = "已有采购单引用"
            if reason:
                preserved.append({"id": str(row.pk), "reason": reason})
            else:
                removed.append(str(row.pk))
                log(ctx, row, "supply.import_undone", {"batchId": str(batch)}, object_type="supplier_supply")
                row.delete()
        result = {"batchId": str(batch), "removedIds": removed, "preserved": preserved,
                  "missingIds": sorted(expected - set(removed) - {row["id"] for row in preserved})}
        command.result = {**command.result, "undo": result}
        touch(command, ctx)
        return result

    return execute(ctx, {"operationId": uuid5(batch, "undo"), "action": "undo_supplier_material_import", "batchId": str(batch)}, save)
