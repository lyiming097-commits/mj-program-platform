"""Read-only projections for the BOM workspace backed by product archive data."""

from __future__ import annotations

from django.db.models import Q

from ..access.permissions import visible_tasks
from ..catalogs.models import Ledger
from ..material_sync.queries import resolve_materials
from ..shared.errors import require
from ..tasks.models import TaskProduct
from .queries import visible_runs
from .product_archive_client import ProductArchiveClient, ProductArchiveSnapshot


SOURCE_LABELS = {"buy": "采购", "make": "内产", "outsource": "委外", "exception": "待确认"}
KIND_LABELS = {"自制设备": "自制设备", "二级分类": "二级分类", "三级分类": "三级分类"}


def parse_ledger_id(value):
    if not value or value == "all":
        return None
    ledger = Ledger.objects.filter(pk=value, enabled=True).first()
    require(ledger is not None, "账套不存在或已停用", code="LEDGER_NOT_FOUND", status=400)
    return ledger.pk


def require_bom_reader(ctx):
    ctx.require_business()


def _visible_codes(ctx, ledger_id):
    if ctx.can_use_business:
        return None
    tasks = visible_tasks(ctx)
    if ledger_id:
        tasks = tasks.filter(ledger_id=ledger_id)
    return set(
        TaskProduct.objects.filter(task__in=tasks)
        .exclude(item__code="")
        .values_list("item__code", flat=True)
    )


def _category(product):
    return str(
        product.get("product_domain") or product.get("productDomain")
        or product.get("levelTwo")
        or product.get("category")
        or "未分类"
    )


def _bom_map(snapshot):
    return {
        str(item.get("product", {}).get("id")): item
        for item in (snapshot.payload.get("items") or [])
        if isinstance(item, dict) and isinstance(item.get("product"), dict)
    }


def _has_valid_bom(bom):
    if not isinstance(bom, dict) or not str(bom.get("revision") or "").strip():
        return False
    try:
        node_count = int(bom.get("nodeCount") or 0)
    except (TypeError, ValueError):
        node_count = 0
    return node_count > 0 or bool(bom.get("treeRows"))


def _product_summary(product, entry, history_count=0, cache_status="fresh"):
    bom = entry.get("bom") if isinstance(entry, dict) else None
    product_id = product.get("id")
    revision = str(bom.get("revision") or "") if isinstance(bom, dict) else ""
    maintained = _has_valid_bom(bom)
    return {
        "id": str(product_id),
        "archiveProductId": product_id,
        "productCode": str(product.get("kingdeeCode") or ""),
        "productName": product.get("name") or product.get("label") or product.get("shortName") or "",
        "model": product.get("model") or product.get("product_model") or "",
        "specification": product.get("shortName") or product.get("abbr") or "",
        "brand": product.get("brand") or product.get("product_brand") or "",
        "lifecycle": product.get("lifecycle") or "",
        "unit": product.get("unit") or product.get("quantity_unit") or "",
        "category": _category(product),
        "enabled": True,
        "maintenanceStatus": "maintained" if maintained else "pending",
        "maintenanceStatusLabel": "已接入产品档案 BOM" if maintained else "BOM待维护",
        "bomId": str(product_id) if maintained else None,
        "bomCode": str(product.get("kingdeeCode") or "") if maintained else None,
        "bomName": (product.get("name") or product.get("label")) if maintained else None,
        "currentBom": {
            "id": revision,
            "revision": revision,
            "lineCount": int(bom.get("nodeCount") or 0),
            "status": "产品档案只读",
    } if maintained else None,
        "source": "product-archive",
        "cacheStatus": cache_status,
        "historyCount": history_count,
    }


def list_products(ctx, ledger_id, params):
    client = ProductArchiveClient()
    archive_params = {
        "q": str(params.get("q") or "").strip(),
        "page": params.get("page") or 1,
        "pageSize": params.get("pageSize") or 30,
        "excludeEliminated": 0,
        "includeOptions": "true",
    }
    category = str(params.get("category") or "").strip()
    if category == "自制设备":
        archive_params["productDomain"] = "自制设备"
    elif category and category not in {"二级分类", "三级分类"}:
        archive_params["productDomain"] = category
    response = client.list_products(archive_params)
    products = [item for item in response.payload.get("items", []) if isinstance(item, dict)]
    visible_codes = _visible_codes(ctx, ledger_id)
    if visible_codes is not None:
        products = [item for item in products if str(item.get("kingdeeCode") or "") in visible_codes]
    ids = [int(item["id"]) for item in products if str(item.get("id") or "").isdigit()]
    bom_response = client.get_boms(product_ids=ids) if ids else None
    cache_status = (
        "stale"
        if response.stale or (bom_response is not None and bom_response.stale)
        else "fresh"
    )
    source = (
        ProductArchiveSnapshot(response.payload, cache_status)
        if cache_status != response.cache_status
        else response
    )
    bom_entries = _bom_map(bom_response) if bom_response else {}
    rows = []
    for product in products:
        product_id = str(product.get("id"))
        entry = bom_entries.get(product_id, {"product": product, "bom": None})
        history_count = visible_runs(ctx).filter(
            Q(source_product_archive_id=product.get("id")) | (Q(source_product_code=product["kingdeeCode"]) if product.get("kingdeeCode") else Q(pk__in=[])),
        ).count()
        rows.append(_product_summary(product, entry, history_count, cache_status))
    status = str(params.get("maintenanceStatus") or "").strip().lower()
    if status in {"maintained", "已维护"}:
        rows = [row for row in rows if row["maintenanceStatus"] == "maintained"]
    elif status in {"pending", "待维护", "bom待维护"}:
        rows = [row for row in rows if row["maintenanceStatus"] == "pending"]
    return rows, source, {
        "total": len(rows),
        "maintained": sum(row["maintenanceStatus"] == "maintained" for row in rows),
        "pending": sum(row["maintenanceStatus"] == "pending" for row in rows),
    }


def _flatten_tree(rows, parent_id=None, path=(), counter=None):
    from .material_metadata import material_metadata
    counter = counter if counter is not None else [0]
    result = []
    for index, row in enumerate(rows or [], 1):
        source_id = str(row.get("id") or "")
        current_path = (*path, index)
        counter[0] += 1
        result.append({
            "id": source_id,
            "sourceNodeId": source_id,
            "lineNo": counter[0],
            "levelPath": ".".join(str(value) for value in current_path),
            "depth": len(current_path) - 1,
            "parentLineId": str(parent_id) if parent_id else None,
            "parentSourceNodeId": str(parent_id) if parent_id else None,
            "itemId": None,
            "materialId": row.get("materialId"),
            "itemCode": str(row.get("materialCode") or ""),
            "itemName": str(row.get("materialName") or ""),
            "model": str(row.get("materialSpec") or ""),
            "specification": str(row.get("materialSpec") or ""),
            "itemCategory": str(row.get("materialCategory") or "未分类"),
            "sourceType": str(row.get("supplyType") or ""),
            "sourceTypeLabel": str(row.get("supplyType") or "未知"),
            "unit": str(row.get("unit") or ""),
            "basicQuantity": str(row.get("quantity") or "0"),
            "totalQuantity": str(row.get("extendedQuantity") or row.get("quantity") or "0"),
            "pathText": str(row.get("pathText") or ""),
            **material_metadata(row),
        })
        result.extend(_flatten_tree(row.get("children"), source_id, current_path, counter))
    return result


def _history(ctx, archive_product_id, product_code, ledger_id):
    query = visible_runs(ctx).filter(
        Q(source_product_archive_id=archive_product_id) | (Q(source_product_code=product_code) if product_code else Q(pk__in=[]))
    ).select_related("task_product", "task_product__task")
    if ledger_id:
        query = query.filter(ledger_id=ledger_id)
    return query.order_by("-created_at", "-run_no", "id")


def usage_projection(run):
    task_product = run.task_product
    task = task_product.task
    return {
        "id": str(run.pk),
        "runNo": run.run_no,
        "ledgerId": str(run.ledger_id),
        "taskId": str(task.pk),
        "taskNumber": task.number,
        "taskTitle": task.title,
        "taskProductId": str(task_product.pk),
        "productCode": run.source_product_code or task_product.item_code,
        "productName": task_product.item_name,
        "productQuantity": str(run.product_quantity),
        "sourceProductArchiveId": run.source_product_archive_id,
        "sourceBomRevision": run.source_bom_revision,
        "sourceSignature": run.source_signature,
        "sourceCacheStatus": run.source_cache_status,
        "createdAt": run.created_at.isoformat(),
        "confirmedAt": run.confirmed_at.isoformat() if run.confirmed_at else None,
        "missingBom": run.missing_bom,
        "status": "已确认" if run.confirmed_at else "待确认",
    }


def product_detail(ctx, archive_product_id, ledger_id=None):
    client = ProductArchiveClient()
    response = client.get_boms(product_ids=[int(archive_product_id)])
    entry = next(
        (
            item for item in response.payload.get("items", [])
            if str(item.get("product", {}).get("id")) == str(archive_product_id)
        ),
        None,
    )
    require(entry is not None, "产品不存在或无权访问", code="NOT_FOUND", status=404)
    product = entry["product"]
    bom = entry.get("bom") if isinstance(entry.get("bom"), dict) else None
    history = _history(ctx, archive_product_id, product.get("kingdeeCode", ""), ledger_id)
    summary = _product_summary(product, entry, history.count(), response.cache_status)
    lines = _flatten_tree(bom.get("treeRows") if bom else [])
    local_items, sync_issues, material_sync = resolve_materials(lines)
    for line, item in zip(lines, local_items):
        if item:
            line["itemId"] = str(item.pk)
    quality_issues = ([
        {
            "code": "MISSING_BOM",
            "message": "产品档案中没有有效 BOM",
        }
    ] if not _has_valid_bom(bom) else [])
    quality_issues.extend(sync_issues)
    return {
        "product": summary,
        "source": {
            "productArchiveId": product.get("id"),
            "kingdeeCode": product.get("kingdeeCode"),
            "revision": bom.get("revision") if bom else "",
            "cacheStatus": response.cache_status,
            "stale": response.stale,
        },
        "bom": bom,
        "lines": lines,
        "qualityIssues": quality_issues,
        "materialSync": material_sync,
        "history": [usage_projection(run) for run in history],
    }
