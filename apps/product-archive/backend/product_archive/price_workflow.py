"""Owners and the persisted validation -> approval price queue."""
from copy import deepcopy
from .price_remarks import update_remarks
import re
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from .models import ProductArchivePriceWorkflowSettings, ProductArchivePriceSubmission, ProductArchiveProduct
from .price_notifications import enqueue_stage_notification
from .price_handoffs import handoff_conflict
from .price_workflow_scopes import ScopeError, canonical_scopes, configured_scopes, organization_snapshot, person_scopes, resolve_members, scope_summary
from .price_modifications import PRICE_KEYS, _can_edit_keys, _error, _number, _permissions, _same, price_revision, price_source_changed

STAGES = {"modification": "价格修改", "validation": "价格校验", "approval": "价格审核"}


def workflow_settings(request=None):
    if request is not None and hasattr(request, "_price_workflow_settings"):
        return request._price_workflow_settings
    record = ProductArchivePriceWorkflowSettings.objects.filter(pk=1).first()
    if request is not None:
        request._price_workflow_settings = record
    return record


def can_operate(request, stage, settings=None):
    from . import views
    if views.request_is_product_archive_admin(request):
        return True
    settings = settings if settings is not None else workflow_settings(request)
    scopes = configured_scopes(settings, stage)
    if any(scopes.values()):
        return views.request_user_id(request) in {row["id"] for row in resolve_members(request, scopes)}
    return stage == "modification"


def settings_payload(request, settings=None):
    from . import views
    settings = settings if settings is not None else workflow_settings(request)
    scopes = {key: configured_scopes(settings, key) for key in (*STAGES, "release")}
    members = {key: resolve_members(request, scope) for key, scope in scopes.items()}
    people = lambda key: [{"id": row["id"], "name": row["name"]} for row in members[key]]
    return {"ok": True, "revision": views.item_revision(settings) if settings else "",
            "owners": {key: people(key) for key in STAGES}, "releaseRecipients": people("release"),
            "ownerScopes": {key: scopes[key] for key in STAGES}, "releaseRecipientScopes": scopes["release"],
            "members": members,
            "canConfigure": views.request_is_product_archive_admin(request),
            "canOperate": {key: can_operate(request, key, settings) for key in STAGES}}


@csrf_exempt
def price_workflow_settings(request):
    from . import views
    if request.method == "GET":
        return JsonResponse(settings_payload(request))
    if request.method != "PUT":
        return _error("请求方法不支持", 405)
    if not views.request_is_product_archive_admin(request):
        return _error("只有系统管理员可以设置阶段负责人或发版通知人", 403)
    payload = views.parse_body(request)
    shapes = ({"revision", "orgRevision", "owners"}, {"revision", "orgRevision", "releaseRecipients"}, {"revision", "orgRevision", "stage", "scopes"})
    if not isinstance(payload, dict) or set(payload) not in shapes:
        return _error("人员配置数据无效")
    scoped = "scopes" in payload
    if scoped:
        stage = payload["stage"]
        if not isinstance(stage, str) or stage not in (*STAGES, "release"):
            return _error("人员配置阶段无效")
        pending = {stage: payload["scopes"]}
    else:
        people = {"release": payload["releaseRecipients"]} if "releaseRecipients" in payload else payload["owners"]
        if not isinstance(people, dict) or ("owners" in payload and set(people) != set(STAGES)):
            return _error("请设置三个阶段的负责人")
        pending = {}
        for stage, ids in people.items():
            if not isinstance(ids, list) or len(ids) > 100 or any(not isinstance(uid, str) or not uid for uid in ids) or len(set(ids)) != len(ids):
                return _error("人员必须为不重复的有效员工")
            pending[stage] = person_scopes([{"id": uid} for uid in ids])
    if type(payload["orgRevision"]) is not int:
        return _error("缺少有效的组织架构版本，请重新加载人员配置")
    departments, employees, org_revision = organization_snapshot(request)
    if org_revision != payload["orgRevision"]:
        return _error("组织架构已更新，请重新加载并核对人员配置", 409)
    try:
        normalized = {key: canonical_scopes(scope, departments, employees) for key, scope in pending.items()}
    except ScopeError as exc:
        return _error(str(exc), exc.status)
    with transaction.atomic():
        record, created = ProductArchivePriceWorkflowSettings.objects.get_or_create(pk=1)
        record = ProductArchivePriceWorkflowSettings.objects.select_for_update().get(pk=1)
        if payload["revision"] != ("" if created else views.item_revision(record)):
            if created:
                transaction.set_rollback(True)
            return _error("人员配置已更新，请重新加载并核对", 409)
        before = {key: configured_scopes(record, key) for key in normalized}
        if not scoped and any(scope["departments"] or scope["excludedEmployees"] for scope in before.values()):
            return _error("人员配置已包含部门或剔除规则，请刷新页面后重新配置", 409)
        for key, scope in normalized.items():
            snapshot = [{"id": row["id"], "name": row["name"]} for row in resolve_members(request, scope)]
            if key == "release":
                record.release_recipient_scopes, record.release_recipients = scope, snapshot
            else:
                record.owner_scopes[key], record.owners[key] = scope, snapshot
        record.updated_by = views.request_user_id(request)
        record.save()
        is_release = set(normalized) == {"release"}
        target = "发版通知人" if is_release else "价格流程负责人"
        labels = {**STAGES, "release": "发版通知人"}
        action = f"设置{target}"
        views.record_archive_history(request, "priceWorkflow", "releaseRecipients" if is_release else "owners", action,
                                     summary=views.archive_history_summary(action, [f"{labels[key]}：{scope_summary(before[key])} → {scope_summary(scope)}" for key, scope in normalized.items()]),
                                     target_name=target)
    return JsonResponse(settings_payload(request, record))


def accessible_products(request, products):
    from .price_releases import _domain_access
    access = {}
    for product in products:
        if product.product_domain not in access:
            access[product.product_domain] = _domain_access(request, product.product_domain) is None
    return [product for product in products if access[product.product_domain]]


def queue_items(request, stage, product_ids=None, source=None):
    from . import views
    from .price_releases import _snapshot, _visible_product
    query = ProductArchiveProduct.objects.filter(deleted_at__isnull=True)
    if product_ids is None:
        query = query.filter(price_submissions__stage=stage, price_submissions__review_ready=True)
    else:
        query = query.filter(pk__in=product_ids)
    if source:
        query = query.filter(pk__in=ProductArchivePriceSubmission.objects.filter(stage=stage, source=source).values("product_id"))
    products = accessible_products(request, list(query.order_by("pk")))
    submissions = {row.product_id: row for row in ProductArchivePriceSubmission.objects.filter(product__in=products, stage=stage)}
    result = []
    operate = can_operate(request, stage)
    for product in products:
        row = submissions.get(product.pk)
        changes = row.price_info if row else {}
        permissions = _permissions(request, product)
        result.append({**_visible_product(request, product.product_domain, _snapshot(product, changes, row.remarks if row else {})),
                       "revision": views.item_revision(row) if row else "", "productRevision": views.item_revision(product),
                       "sourceChanged": bool(row and price_source_changed(product, row.base_revision)), "stage": stage,
                       "pending": row is not None, "source": row.source if row else "",
                       "reviewReady": bool(row and row.review_ready),
                       "canEdit": operate and _can_edit_keys(permissions, changes) and any(_can_edit_keys(permissions, [key]) for key in PRICE_KEYS),
                       "submittedBy": row.submitted_by if row else "", "submittedByName": row.submitted_by_name if row else "",
                       "submittedAt": row.created_at.isoformat() if row else ""})
    return result


def queue_response(request, stage):
    return JsonResponse({"ok": True, "stage": stage, "items": queue_items(request, stage)})


def price_workflow_queue(request):
    if request.method != "GET":
        return _error("请求方法不支持", 405)
    stage = request.GET.get("stage")
    if stage not in {"validation", "approval"}:
        return _error("请选择价格校验或价格审核阶段")
    source = request.GET.get("source")
    if source is not None and source != "upstream":
        return _error("价格来源筛选无效")
    if "productIds" in request.GET:
        raw_ids = request.GET["productIds"].split(",")
        if len(raw_ids) > 100 or any(re.fullmatch(r"[0-9]{1,18}", value) is None for value in raw_ids):
            return _error("请选择不超过100个有效产品")
        ids = [int(value) for value in raw_ids]
        return JsonResponse({"ok": True, "stage": stage, "items": queue_items(request, stage, ids, source)})
    return JsonResponse({"ok": True, "stage": stage, "items": queue_items(request, stage, source=source)})


@csrf_exempt
def price_workflow_queue_detail(request, pk):
    from . import views
    from .price_releases import _domain_access
    if request.method != "PATCH":
        return _error("请求方法不支持", 405)
    payload = views.parse_body(request)
    if not isinstance(payload, dict) or not {"stage", "revision", "productRevision"}.issubset(payload) or set(payload) - {"stage", "revision", "productRevision", "priceInfo", "confirmSourceChange", "remark"}:
        return _error("价格阶段编辑数据无效")
    stage = payload["stage"]
    if stage not in {"validation", "approval"}:
        return _error("价格阶段无效")
    if not can_operate(request, stage):
        return _error(f"没有{STAGES[stage]}的操作权限", 403)
    with transaction.atomic():
        product = ProductArchiveProduct.objects.select_for_update().filter(pk=pk, deleted_at__isnull=True).first()
        if product is None:
            return _error("产品不存在或已移入回收站", 404)
        denied = _domain_access(request, product.product_domain)
        if denied is not None:
            return denied
        row = ProductArchivePriceSubmission.objects.select_for_update().filter(product=product, stage=stage).first()
        if payload["revision"] != (views.item_revision(row) if row else "") or payload["productRevision"] != views.item_revision(product):
            return _error("价格或阶段内容已变化，请重新加载核对", 409)
        prices = payload.get("priceInfo", {})
        if not isinstance(prices, dict) or (not prices and "remark" not in payload) or set(prices) - set(PRICE_KEYS):
            return _error("只能编辑价格及系数字段")
        if not _can_edit_keys(_permissions(request, product), set(prices) | set(row.price_info if row else {})) or not any(_can_edit_keys(_permissions(request, product), [key]) for key in PRICE_KEYS):
            return _error("没有全部变动价格字段的编辑权限", 403)
        if "confirmSourceChange" in payload and type(payload["confirmSourceChange"]) is not bool:
            return _error("请明确确认是否已核对最新正式价格")
        if prices and row and price_source_changed(product, row.base_revision) and (payload.get("confirmSourceChange") is not True or not set(row.price_info).issubset(prices)):
            return _error("请对照最新正式价格，编辑并确认核对后保存", 409)
        try:
            remarks = update_remarks(request, row.remarks if row else {}, stage, payload)
            merged = {**(row.price_info if row else {}), **{key: _number(value) for key, value in prices.items()}}
        except ValueError as exc:
            return _error(str(exc))
        current = (product.payload or {}).get("priceInfo") or {}
        before = deepcopy(row.price_info) if row else {}
        before_remarks = deepcopy(row.remarks) if row else {}
        changes = {key: value for key, value in merged.items() if not _same(value, current.get(key))} if prices else before
        # Saving an unchanged catalog product must not create a pending item.
        if row is None and not changes and not remarks:
            return JsonResponse({"ok": True})
        if row is None:
            row = ProductArchivePriceSubmission(product=product, stage=stage, source="direct", draft_revision="", draft_price_info={},
                submitted_by=views.request_user_id(request), submitted_by_name=str(getattr(request, "auth_user_name", "") or "")[:128])
        row.locally_edited = row.locally_edited or changes != before or remarks != before_remarks
        row.remarks = remarks
        row.price_info = changes
        row.base_revision = row.base_revision if row.pk and not prices else price_revision(product)
        row.save()
        views.record_archive_mutation(request, "product", product, f"保存{STAGES[stage]}", before={"priceInfo": before, "remarks": before_remarks}, after={"priceInfo": row.price_info, "remarks": remarks})
    return JsonResponse({"ok": True})


@csrf_exempt
def price_workflow_advance(request):
    from . import views
    if request.method != "POST":
        return _error("请求方法不支持", 405)
    if not can_operate(request, "validation"):
        return _error("没有价格校验的操作权限", 403)
    payload = views.parse_body(request)
    if not isinstance(payload, dict) or set(payload) != {"items"} or not isinstance(payload["items"], list) or not 0 < len(payload["items"]) <= 10000:
        return _error("请先核对待提交审核的内容")
    expected = {}
    for entry in payload["items"]:
        if not isinstance(entry, dict) or set(entry) != {"productId", "revision", "productRevision"} or type(entry["productId"]) is not int or entry["productId"] in expected:
            return _error("提交审核数据无效")
        expected[entry["productId"]] = entry
    with transaction.atomic():
        products = accessible_products(request, list(ProductArchiveProduct.objects.select_for_update().filter(deleted_at__isnull=True).order_by("pk")))
        rows = {row.product_id: row for row in ProductArchivePriceSubmission.objects.select_for_update().filter(product__in=products, stage="validation", review_ready=True).order_by("product_id")}
        targets = {row.product_id: row for row in ProductArchivePriceSubmission.objects.select_for_update().filter(product__in=products, stage="approval").order_by("product_id")}
        if set(expected) != set(rows):
            return _error("待校验内容已变化，请重新加载核对", 409)
        for product in products:
            if product.pk not in rows:
                continue
            row, entry = rows[product.pk], expected[product.pk]
            if entry["revision"] != views.item_revision(row) or entry["productRevision"] != views.item_revision(product) or price_source_changed(product, row.base_revision):
                return _error("价格或校验内容已变化，请重新加载核对", 409)
            permissions = _permissions(request, product)
            if not _can_edit_keys(permissions, row.price_info) or not any(_can_edit_keys(permissions, [key]) for key in PRICE_KEYS):
                return _error("没有全部变动价格字段的编辑权限", 403)
            conflict = handoff_conflict(product, targets.get(product.pk), row.price_info, row.remarks)
            if conflict is not None:
                return conflict
        for product in products:
            if product.pk in rows:
                row = rows[product.pk]
                ProductArchivePriceSubmission.objects.update_or_create(product=product, stage="approval", defaults={
                    "source": "upstream", "locally_edited": False, "review_ready": True,
                    "price_info": deepcopy(row.price_info), "base_revision": row.base_revision,
                    "draft_price_info": deepcopy(row.draft_price_info), "draft_revision": row.draft_revision,
                    "remarks": deepcopy(row.remarks), "draft_remarks": deepcopy(row.draft_remarks),
                    "submitted_by": views.request_user_id(request),
                    "submitted_by_name": str(getattr(request, "auth_user_name", "") or "")[:128],
                })
                row.delete()
                views.record_archive_mutation(request, "product", product, "价格校验提交审核", before={"stage": "validation"}, after={"stage": "approval", "priceInfo": row.price_info, "remarks": row.remarks})
        enqueue_stage_notification(request, "approval", len(rows))
    return JsonResponse({"ok": True, "submittedCount": len(rows)})
