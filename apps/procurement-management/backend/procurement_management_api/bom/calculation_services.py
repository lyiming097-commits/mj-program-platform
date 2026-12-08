from decimal import Decimal, ROUND_HALF_UP, ROUND_DOWN, localcontext

from django.db import transaction

from ..access.permissions import require_task_writer
from ..access.reserve_scope import products
from ..audit.services import log
from ..material_sync.queries import resolve_materials
from ..material_sync.runner import ensure_materials
from ..inventory.queries import available
from ..inventory.models import WarehouseInventoryFact
from ..inventory.warehouse_plans import stock_record, planned_by_fact
from ..shared.errors import require
from ..shared.services import check_version, find, signature
from ..shared.serializers import record
from ..tasks.models import ProcurementTask, TaskProduct
from ..tasks.queries import task_signature
from .models import BomRun, BomRunLine
from .product_archive_client import ProductArchiveClient
from .material_metadata import material_metadata


SUPPLY_TYPE_MAP = {
    "buy": "buy",
    "purchase": "buy",
    "外购": "buy",
    "采购": "buy",
    "make": "make",
    "自制": "make",
    "内产": "make",
    "outsource": "outsource",
    "委外": "outsource",
    "委外加工": "outsource",
}


def _source_type(value):
    return SUPPLY_TYPE_MAP.get(str(value or "").strip(), "exception")


def _read_active_tree(rows, parent_id=None, path=()):
    """Exclude retired branches without renumbering surviving source paths."""
    tree, flattened = [], []
    for index, row in enumerate(rows or [], 1):
        if row.get("deleted") is True or str(row.get("materialStatus") or "").strip() == "废弃":
            continue
        source_id = str(row.get("id") or "")
        if not source_id:
            continue
        current_path = (*path, index)
        children, child_rows = _read_active_tree(row.get("children"), source_id, current_path)
        tree.append({
            **row,
            "children": children,
            "hasChildren": bool(children),
            "effectiveLeaf": not children,
        })
        flattened.append({
            "sourceNodeId": source_id,
            "parentSourceNodeId": str(parent_id) if parent_id else None,
            "levelPath": ".".join(str(value) for value in current_path),
            "materialId": row.get("materialId"),
            "materialCode": str(row.get("materialCode") or "").strip(),
            "materialName": str(row.get("materialName") or "").strip(),
            "materialSpec": str(row.get("materialSpec") or "").strip(),
            "unit": str(row.get("unit") or "").strip(),
            "materialCategory": str(row.get("materialCategory") or "").strip(),
            "supplyType": str(row.get("supplyType") or "").strip(),
            "nodeType": str(row.get("nodeType") or "").strip(),
            "quantity": str(row.get("quantity") or "0"),
            "extendedQuantity": str(row.get("extendedQuantity") or row.get("quantity") or "0"),
            "pathText": str(row.get("pathText") or "").strip(),
            **material_metadata(row),
        })
        flattened.extend(child_rows)
    return tree, flattened


def _flatten_tree(rows, parent_id=None, path=()):
    return _read_active_tree(rows, parent_id, path)[1]


def _find_product_bom(item, source_product_id=None):
    require(source_product_id or item.code, "缺少产品档案 ID 和有效编码，无法查询 BOM", code="PRODUCT_IDENTITY_REQUIRED")
    response = ProductArchiveClient().get_boms(**({"product_ids": [source_product_id]} if source_product_id else {"kingdee_codes": [item.code]}), fresh_only=True)
    entries = response.payload.get("items") if isinstance(response.payload, dict) else None
    entries = entries if isinstance(entries, list) else []
    entry = next(
        (
            value
            for value in entries
            if isinstance(value, dict)
            and (str(value.get("product", {}).get("id")) == str(source_product_id) if source_product_id else str(value.get("product", {}).get("kingdeeCode") or "").strip() == str(item.code).strip())
        ),
        None,
    )
    require(entry is not None, "产品档案中不存在匹配的产品", code="PRODUCT_ARCHIVE_PRODUCT_NOT_FOUND", status=404)
    product = entry.get("product") if isinstance(entry.get("product"), dict) else {}
    bom = entry.get("bom") if isinstance(entry.get("bom"), dict) else None
    tree_rows = bom.get("treeRows") if bom else []
    tree_rows, rows = _read_active_tree(tree_rows if isinstance(tree_rows, list) else [])
    source = {
        "productArchiveId": product.get("id"),
        "kingdeeCode": str(product.get("kingdeeCode") or "").strip(),
        "productName": product.get("name") or "",
        "productModel": product.get("model") or "",
        "revision": str(bom.get("revision") or "") if bom else "",
        "nodeCount": len(rows),
        "treeRows": tree_rows,
        "rows": rows,
        "cacheStatus": response.cache_status,
        "stale": response.stale,
    }
    return source


def _resolve_items(source, *, lock=True):
    rows = []
    items, issues, material_sync = resolve_materials(source["rows"], lock=lock)
    failure = source.get("materialSyncFailure")
    if failure and failure["status"] != "ready":
        issues.append({"code": failure["code"], "message": failure["message"]})
        material_sync = {**material_sync, **failure}
    source["materialSync"] = material_sync
    for source_row, item in zip(source["rows"], items):
        code = source_row["materialCode"]
        unit = source_row["unit"]
        rows.append({
            **source_row,
            "itemId": str(item.pk) if item else None,
            "itemCode": code,
            "itemName": source_row["materialName"],
            "model": source_row["materialSpec"],
            "brand": "",
            "sourceType": _source_type(source_row["supplyType"]),
            "itemCategory": source_row["materialCategory"] or "未分类",
        })
    return rows, issues


def _stock_row(task, source, row, product_quantity):
    with localcontext() as decimal_context:
        decimal_context.prec = 64
        raw_quantity = Decimal(product_quantity) * Decimal(row["extendedQuantity"])
        require(raw_quantity <= Decimal("9999999999999999.999999"), "拆料数量超过存储上限")
        quantity = raw_quantity.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    require(quantity > 0, "拆料数量低于最小精度，请核对产品档案 BOM")
    item_id = row["itemId"]
    snapshots = source['_stocksByItem'].get(str(item_id), [])
    plans = source['_plannedByFact']
    own = sum((max(Decimal(0), available(value)-plans.get(value.pk, Decimal(0))) for value in snapshots), Decimal(0))
    plannable = sum((max(Decimal(0), available(value)-plans.get(value.pk, Decimal(0))).quantize(Decimal('0.000001'), rounding=ROUND_DOWN) for value in snapshots), Decimal(0))
    is_leaf = row['sourceNodeId'] not in source.get('_parentIds', set())
    budget = source.setdefault('_stockBudgets', {})
    if is_leaf:
        own, plannable = budget.setdefault(item_id, (own, plannable))
    other = Decimal(0)
    # Preserve raw warehouse facts at six decimals; procurement dispositions still
    # use four decimals and may never round available stock up.
    planning_own = plannable
    planning_other = other.quantize(Decimal('0.000001'), rounding=ROUND_DOWN)
    if is_leaf:
        used = min(quantity, planning_own)
        budget[item_id] = (own-used, plannable-used)
    source_type = row["sourceType"]
    return {
        "lineNo": len(source["calculatedRows"]) + 1,
        "bomLineId": row["sourceNodeId"],
        "parentBomLineId": row["parentSourceNodeId"],
        "sourceNodeId": row["sourceNodeId"],
        "sourceLevelPath": row["levelPath"],
        "levelPath": row["levelPath"],
        "itemId": item_id,
        "itemCode": row["itemCode"],
        "itemName": row["itemName"],
        "model": row["model"],
        "brand": row["brand"],
        "unit": row["unit"],
        "quantity": str(quantity),
        "sourceType": source_type,
        "availableOwnQuantity": str(own),
        "availableOtherQuantity": str(other),
        "pendingInspectionQuantity": str(sum((value.pending_inspection_quantity for value in snapshots), Decimal(0))),
        "shortageQuantity": str(max(Decimal(0), quantity - planning_own)),
        "suggestedAction": (
            "reserve" if planning_own >= quantity else "transfer" if planning_other >= quantity - planning_own else {
                "buy": "purchase",
                "make": "production",
                "outsource": "outsource",
            }.get(source_type, "exception")
        ),
        "stockSnapshot": [stock_record(value, planned_quantity=plans.get(value.pk, Decimal(0))) for value in snapshots],
        "sourceSnapshot": {
            **material_metadata(row),
            "bomRevision": source.get('revision', ''),
            "sourceNodeId": row["sourceNodeId"],
            "levelPath": row["levelPath"],
            "itemCode": row["itemCode"],
            "itemName": row["itemName"],
            "model": row["model"],
            "unit": row["unit"],
            "quantity": row["extendedQuantity"],
            "sourceType": row["sourceType"],
        },
    }


def authorize_product(ctx, data):
    product = products(ctx, TaskProduct.objects.filter(pk=data["taskProductId"])).select_related("task").first()
    require(product is not None, "产品不存在或无权访问", code="NOT_FOUND", status=404)
    task = product.task
    require_task_writer(ctx, task)
    from ..tasks.execution_modes import require_product_flow
    require_product_flow(product)
    from ..tasks.receipts import require_product_received
    require_product_received(product)
    require(product.item_id is not None, "任务产品缺少物料身份，无法匹配产品档案", code="PRODUCT_IDENTITY_REQUIRED")

    return product, task


def prepare_source(ctx, data, *, authorized=None):
    product, task = authorized if authorized is not None else authorize_product(ctx, data)
    check_version(task, data["expectedVersion"])
    require(product.item_id is not None, "任务产品缺少物料身份，无法匹配产品档案", code="PRODUCT_IDENTITY_REQUIRED")
    item, quantity = _target(product, data)
    source = _find_product_bom(item, product.source_product_id if not data.get("splitKey") else None)
    source["splitKey"] = data.get("splitKey", "")
    source["productQuantity"] = quantity
    source["materialSyncFailure"] = ensure_materials(source["rows"])
    return source


def _target(product, data):
    split_key = data.get("splitKey", "")
    if not split_key:
        require(not product.assembly_targets.exclude(split_key="").exists(), "历史执行项请分别拆料", code="SPLIT_TARGET_REQUIRED", status=409)
        return product.item, product.quantity
    from ..catalogs.models import Item
    target = product.assembly_targets.filter(split_key=split_key).first()
    require(target, "拆单项不存在", status=404)
    require(target.item_code, "拆单项缺少有效编码，无法匹配仓储或物料身份", code="PRODUCT_IDENTITY_REQUIRED")
    item = Item.objects.filter(code=target.item_code, unit=target.unit, enabled=True).first()
    require(item, "拆单项尚未匹配有效物料档案", code="PRODUCT_IDENTITY_REQUIRED")
    return item, target.required_quantity


def prepare(ctx, data, source, *, resolved=None, locked_product=None):
    # A preparation command has already authorized and locked its ledger/task,
    # checked receipt and selected the exact product before confirming the BOM.
    product, task = (locked_product, locked_product.task) if locked_product is not None else authorize_product(ctx, data)
    require(product.item_id is not None, "任务产品缺少物料身份，无法匹配产品档案", code="PRODUCT_IDENTITY_REQUIRED")
    item, quantity = _target(product, data)
    require(
        (str(product.source_product_id) == str(source["productArchiveId"]) if product.source_product_id and not data.get("splitKey") else bool(item.code) and item.code.strip() == source["kingdeeCode"]),
        "任务产品身份已变化，请重新获取产品档案 BOM",
        code="BOM_PRODUCT_IDENTITY_CHANGED",
        status=409,
    )
    source["calculatedRows"] = []
    rows, issues = resolved if resolved is not None else _resolve_items(source)
    source['_stockBudgets'] = {}
    source['_parentIds'] = {row['parentSourceNodeId'] for row in rows if row['parentSourceNodeId']}
    source["blockingIssues"] = issues
    stocks = list(WarehouseInventoryFact.objects.filter(item_id__in={row['itemId'] for row in rows
        if row.get('itemId')}, is_current=True))
    source['_stocksByItem'] = {}
    for stock in stocks:
        source['_stocksByItem'].setdefault(str(stock.item_id), []).append(stock)
    source['_plannedByFact'] = planned_by_fact([stock.pk for stock in stocks])
    if not source["rows"]:
        source["blockingIssues"].append({
            "code": "MISSING_BOM",
            "message": "产品档案中没有有效 BOM，不能确认拆料",
        })
    if source["stale"]:
        source["blockingIssues"].append({
            "code": "STALE_PRODUCT_ARCHIVE_CACHE",
            "message": "当前使用的是过期产品档案缓存，只能预览，不能确认拆料",
        })
    for row in rows:
        source["calculatedRows"].append(_stock_row(task, source, row, quantity))
    result = source["calculatedRows"]
    digest = signature({
        "task": task_signature(task),
        "product": record(product),
            "splitKey": data.get("splitKey", ""),
            "quantity": str(quantity),
        "productArchive": {
            "id": source["productArchiveId"],
            "kingdeeCode": source["kingdeeCode"],
            "revision": source["revision"],
            "rows": source["rows"],
        },
        "stock": result,
    })
    return product, task, source, result, digest


def calculate(ctx, data, *, preview=False):
    source = prepare_source(ctx, data)
    rows, issues = _resolve_items(source, lock=False)
    parents = {row['parentSourceNodeId'] for row in rows if row['parentSourceNodeId']}
    if rows and not issues:
        from ..warehouse_sync.live_inventory import read_inventory, apply_inventory_read
        needed = [row['itemId'] for row in rows if row['sourceNodeId'] not in parents]
        apply_inventory_read(read_inventory(authorize_product(ctx, data)[1].ledger_id, needed))
    return _calculate(ctx, data, source, preview=preview)


@transaction.atomic
def _calculate(ctx, data, source, *, preview=False):
    product = find(TaskProduct, data["taskProductId"])
    task = ProcurementTask.objects.select_for_update(no_key=True).get(pk=product.task_id)
    from ..inventory.warehouse_plans import lock_items, require_resolved
    resolution = _resolve_items(source)
    resolved, _ = resolution
    require_resolved([row['itemId'] for row in resolved if row.get('itemId')])
    check_version(task, data["expectedVersion"])
    product, task, source, rows, digest = prepare(ctx, data, source, resolved=resolution)
    if preview:
        return {
            "taskId": str(task.pk),
            "sourceSignature": digest,
            "missingBom": not bool(source["rows"]),
            "blockingIssues": source["blockingIssues"],
            "materialSync": source["materialSync"],
            "canConfirm": not source["blockingIssues"],
            "source": {
                "productArchiveId": source["productArchiveId"],
                "kingdeeCode": source["kingdeeCode"],
                "revision": source["revision"],
                "cacheStatus": source["cacheStatus"],
                "stale": source["stale"],
            },
            "lines": rows,
        }
    if source["blockingIssues"]:
        issue = source["blockingIssues"][0]
        require(False, issue["message"], code=issue["code"], status=409)
    split_key = data.get("splitKey", "")
    latest = BomRun.objects.filter(task_product=product, split_key=split_key).order_by("-run_no").first()
    if latest and latest.source_signature == digest:
        from ..purchases.prepurchase_bom import reconcile_calculation
        reconcile_calculation(ctx, latest, source)
        return latest
    from ..task_handoff.guards import require_product_editable
    require_product_editable(product)
    run = BomRun.objects.create(
        ledger=task.ledger,
        task_product=product,
        split_key=split_key,
        run_no=(BomRun.objects.filter(task_product=product).order_by("-run_no").values_list("run_no", flat=True).first() or 0) + 1,
        source_signature=digest,
        product_quantity=source.get("productQuantity", product.quantity),
        missing_bom=False,
        source_product_archive_id=source["productArchiveId"],
        source_product_code=source["kingdeeCode"],
        source_bom_revision=source["revision"],
        bom_source_snapshot={
            "source": "product-archive",
            "productArchiveId": source["productArchiveId"],
            "kingdeeCode": source["kingdeeCode"],
            "revision": source["revision"],
            "treeRows": source["treeRows"],
        },
        source_cache_status=source["cacheStatus"],
        created_by_user_id=ctx.user_id,
    )
    by_source, created_lines = {}, []
    for row in rows:
        line = BomRunLine(
            ledger=task.ledger,
            run=run,
            line_no=row["lineNo"],
            source_node_id=row["sourceNodeId"],
            source_level_path=row["sourceLevelPath"],
            source_snapshot=row["sourceSnapshot"],
            item_id=row["itemId"],
            item_code=row["itemCode"],
            item_name=row["itemName"],
            model=row["model"],
            brand=row["brand"],
            unit=row["unit"],
            quantity=Decimal(row["quantity"]),
            source_type=row["sourceType"],
            available_own_quantity=Decimal(row["availableOwnQuantity"]),
            available_other_quantity=Decimal(row["availableOtherQuantity"]),
            pending_inspection_quantity=Decimal(row["pendingInspectionQuantity"]),
            shortage_quantity=Decimal(row["shortageQuantity"]),
            suggested_action=row["suggestedAction"],
            stock_snapshot=row["stockSnapshot"],
            created_by_user_id=ctx.user_id,
        )
        by_source[row["sourceNodeId"]] = (line, row["parentBomLineId"])
        created_lines.append(line)
    for line, parent_id in by_source.values():
        if parent_id and parent_id in by_source:
            line.parent_line_id = by_source[parent_id][0].pk
    BomRunLine.objects.bulk_create(created_lines, batch_size=1000)
    log(ctx, run, "calculate_bom")
    from ..purchases.prepurchase_bom import reconcile_calculation
    reconcile_calculation(ctx, run, source)
    return run
