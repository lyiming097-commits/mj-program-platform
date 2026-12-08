"""Per-initiator price changes: draft -> first approval -> second approval -> publish."""
from copy import deepcopy
from functools import wraps
import hashlib
import json

from django.db import transaction
from django.db.models import Exists, OuterRef, Q, prefetch_related_objects
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from . import views
from .models import (ProductArchivePriceChangeSettings as Settings, ProductArchivePriceChangeFlow as Flow,
                     ProductArchivePriceChangeApproval as Approval, ProductArchiveProduct as Product,
                     ProductArchivePriceRelease as Release)
from .price_modifications import PRICE_KEYS, _number, _same, price_revision
from .price_compatibility import canonical_legacy_prices, canonical_price_snapshot
from .price_workflow_scopes import ScopeError, canonical_scopes, organization_snapshot, person_scopes, resolve_members
from .price_releases import _snapshot, _visible_product

FIELDS = (*PRICE_KEYS, "bomLink", "costDescription")
EDITABLE = {"draft", "rejected", "withdrawn"}
STAGES = ("first", "second")
CONFIG_STAGES = ("initiation", *STAGES)
STAGE_LABELS = {"initiation": "价格申请", "first": "价格审核", "second": "价格发布"}


def available_entry_stages(request, config=None):
    config = config if config is not None else Settings.objects.filter(pk=1).first()
    if config is None:
        return []
    user = views.request_user_id(request)
    return [stage for stage in CONFIG_STAGES
            if user in {row["id"] for row in resolve_members(request, config.scopes.get(stage, person_scopes()))}]


def can_initiate(request, config=None):
    return bool(available_entry_stages(request, config))


def selected_entry_stage(request, data, config, previous=""):
    stage = data.get("entryStage", previous)
    if "entryStage" in data and (not isinstance(stage, str) or stage not in CONFIG_STAGES):
        raise FlowError("请选择有效的发起身份：价格申请、价格审核或价格发布")
    if config is None:
        raise FlowError("尚未配置流程人员，不能发起价格变更", 403)
    available = available_entry_stages(request, config)
    if not available:
        raise FlowError("没有发起价格变更的权限", 403)
    if stage and stage not in available:
        raise FlowError("所选发起身份已无权限，请重新加载配置并选择", 403)
    # Empty storage is reserved for old clients that never selected a role.
    return stage


class FlowError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def endpoint(fn):
    @csrf_exempt
    @wraps(fn)
    def wrapped(request, *args, **kwargs):
        try:
            if not views.request_user_id(request):
                raise FlowError("请先登录", 401)
            return fn(request, *args, **kwargs)
        except (FlowError, ScopeError) as exc:
            return JsonResponse({"ok": False, "error": str(exc)}, status=exc.status)
    return wrapped


def body(request):
    data = views.parse_body(request)
    if not isinstance(data, dict):
        raise FlowError("请求内容须为对象")
    return data


def text(value, label, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or "\x00" in value:
        raise FlowError(f"{label}须为不超过{limit}字的文本")
    value = value.strip()
    if required and not value:
        raise FlowError(f"请填写{label}")
    return value


def check_revision(data, row):
    if type(data.get("revision")) is not int or data["revision"] != row.revision:
        raise FlowError("流程已更新，请重新加载并核对，当前修改仍保留", 409)


def domain_access(request, domain):
    return views.require_product_managed_domain_access(request, payload={"productDomain": domain}) is None


def can_edit(request, product, keys):
    permissions = views.effective_product_field_permissions(request, product.product_domain)
    return all(views.field_permission_is_editable(permissions, f"priceInfo.{key}") for key in keys)


def source_revision(product):
    prices = (product.payload or {}).get("priceInfo") or {}
    raw = [price_revision(product), prices.get("bomLink", ""), prices.get("costDescription", "")]
    return hashlib.sha256(json.dumps(raw, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def event(request, flow, action, comment="", entry_stage=""):
    who = {"userId": views.request_user_id(request), "name": str(getattr(request, "auth_user_name", "") or views.request_user_id(request))}
    flow.events = [*flow.events, {**who, "action": action, "comment": comment, "round": flow.round, "at": timezone.now().isoformat(),
                                **({"entryStage": entry_stage} if entry_stage else {})}]
    label = flow.title or f"价格变更 PC{flow.pk:06d}"
    views.record_archive_history(request, "priceChangeFlow", str(flow.pk), action,
                                 summary=f"{label}；{len(flow.products)}个产品" + (f"；{comment}" if comment else ""), target_name=label)


def configuration(request, row=None):
    row = row if row is not None else Settings.objects.filter(pk=1).first()
    scopes = {stage: deepcopy((row.scopes if row else {}).get(stage, person_scopes())) for stage in CONFIG_STAGES}
    available = available_entry_stages(request, row)
    return {"ok": True, "revision": row.revision if row else 0, "scopes": scopes,
            "members": {stage: resolve_members(request, scopes[stage]) for stage in CONFIG_STAGES},
            "canConfigure": views.request_is_product_archive_admin(request), "canCreate": bool(available),
            "availableEntryStages": available, "defaultEntryStage": available[-1] if available else "",
            "approvalMode": "single"}


@endpoint
def settings(request):
    if request.method == "GET":
        return JsonResponse(configuration(request))
    if request.method != "PUT":
        raise FlowError("请求方法不支持", 405)
    if not views.request_is_product_archive_admin(request):
        raise FlowError("只有系统管理员可以配置流程人员", 403)
    data = body(request)
    if set(data) != {"revision", "orgRevision", "scopes"} or not isinstance(data["scopes"], dict) or set(data["scopes"]) != set(CONFIG_STAGES):
        raise FlowError("请配置价格申请人员、价格审核人和价格发布人")
    departments, employees, revision = organization_snapshot(request)
    if type(data["orgRevision"]) is not int or data["orgRevision"] != revision:
        raise FlowError("组织架构已更新，请重新加载并核对", 409)
    scopes = {stage: canonical_scopes(data["scopes"][stage], departments, employees) for stage in CONFIG_STAGES}
    for stage in STAGES:
        scope = scopes[stage]
        if scope["departments"] or scope["excludedEmployees"] or len(scope["employees"]) != 1:
            raise FlowError("价格审核和价格发布各只能指定一位人员，不支持部门或多人审批")
    with transaction.atomic():
        row, created = Settings.objects.get_or_create(pk=1)
        row = Settings.objects.select_for_update().get(pk=1)
        if type(data["revision"]) is not int or data["revision"] != (0 if created else row.revision):
            raise FlowError("流程人员配置已更新，请重新加载并核对", 409)
        row.scopes, row.updated_by = scopes, views.request_user_id(request)
        if not created:
            row.revision += 1
        row.save()
        views.record_archive_history(request, "priceChangeFlow", "settings", "配置价格申请、价格审核和价格发布人员",
                                     summary=json.dumps(scopes, ensure_ascii=False), target_name="价格变更流程设置")
    return JsonResponse(configuration(request, row))


def products_for(flow, lock=False):
    query = Product.objects.filter(pk__in=[item["productId"] for item in flow.products]).order_by("pk")
    if lock:
        query = query.select_for_update()
    return {product.pk: product for product in query}


def allowed(request, flow):
    user = views.request_user_id(request)
    participant = flow.initiator_id == user or flow.approvals.filter(user_id=user).exists() or all(views.request_is_product_domain_admin(request, item["productDomain"]) for item in flow.products)
    return participant and all(domain_access(request, item["productDomain"]) for item in flow.products)


def get_flow(request, pk, lock=False):
    query = Flow.objects.select_for_update() if lock else Flow.objects
    flow = query.filter(pk=pk).first()
    if flow is None or not allowed(request, flow):
        raise FlowError("流程不存在或无权访问", 404)
    return flow


def visible_product_names(request, products):
    names = []
    for item in products:
        permissions = views.effective_product_field_permissions(request, item["productDomain"])
        name = next((str(item[key]).strip() for key in ("shortName", "name", "model")
                     if item.get(key) and views.field_permission_is_visible(permissions, key)), "")
        names.append(name or f"产品 #{item['productId']}")
    return names


def product_summary(request, products):
    summary = "、".join(name[:45] for name in visible_product_names(request, products[:2]))
    return f"{summary} 等 {len(products)} 个产品" if len(products) > 2 else summary


def visible_flow_product(request, domain, snapshot):
    # Internal stage baselines contain unfiltered prices. Only the product
    # queue's explicit, permission-filtered stageInput may expose them.
    return _visible_product(request, domain, {key: value for key, value in snapshot.items() if key != "_stageInput"})


def visible_flow_events(request, flow):
    events = deepcopy(flow.events)
    domains = {item["productId"]: item["productDomain"] for item in flow.products}
    permissions = {}
    for entry in events:
        for change in entry.get("productChanges", []):
            domain = change.get("productDomain") or domains.get(change["productId"])
            if domain and domain not in permissions:
                permissions[domain] = views.effective_product_field_permissions(request, domain) if domain_access(request, domain) else None
            change["priceInfo"] = {key: value for key, value in change.get("priceInfo", {}).items()
                                   if permissions.get(domain) is not None and key in FIELDS
                                   and views.field_permission_is_visible(permissions[domain], f"priceInfo.{key}")}
    return events


def serialize(request, flow, detail=False, may_initiate=None):
    user = views.request_user_id(request)
    approvals = sorted((row for row in flow.approvals.all() if row.round == flow.round), key=lambda row: row.pk)
    own = flow.initiator_id == user
    entry_stage = flow.entry_stage or next((entry["entryStage"] for entry in reversed(flow.events)
                                           if entry.get("round") == flow.round and entry.get("entryStage") in CONFIG_STAGES), "")
    if not entry_stage and flow.round:
        entry_stage = "second" if any(row.stage == "first" and row.skipped for row in approvals) else (
            "first" if any(row.stage == "first" and row.user_id == flow.initiator_id for row in approvals) else "initiation")
    can_review = flow.status in STAGES and any(row.stage == flow.status and row.user_id == user and not row.approved_at and not row.skipped for row in approvals)
    result = {"id": flow.pk, "number": f"PC{flow.pk:06d}", "title": flow.title, "reason": flow.reason,
              "productSummary": product_summary(request, flow.products),
              "revision": flow.revision, "status": flow.status, "round": flow.round,
              "entryStage": entry_stage, "entryStageExplicit": bool(flow.entry_stage),
              "initiatorId": flow.initiator_id, "initiatorName": flow.initiator_name,
              "productCount": len(flow.products), "createdAt": flow.created_at.isoformat(),
              "updatedAt": flow.updated_at.isoformat(), "submittedAt": flow.submitted_at.isoformat() if flow.submitted_at else "",
              "publishedAt": flow.published_at.isoformat() if flow.published_at else "",
              "approvals": [{"stage": row.stage, "userId": row.user_id, "name": row.name,
                             "approvedAt": row.approved_at.isoformat() if row.approved_at else "", "comment": row.comment, "skipped": row.skipped} for row in approvals],
              "canEdit": own and flow.status in EDITABLE and (can_initiate(request) if may_initiate is None else may_initiate),
              "canWithdraw": own and flow.status in STAGES, "canApprove": can_review, "canReject": can_review,
              "canEditApproval": False}
    if detail:
        from . import price_change_products as queue
        queue_rows = {row.product_id: row for row in flow.product_proposals.filter(active=True)}
        current = products_for(flow)
        items = []
        for saved in flow.products:
            product = current.get(saved["productId"])
            item = visible_flow_product(request, saved["productDomain"], saved)
            item["remark"] = saved.get("remark", "")
            item["a0Remark"] = saved.get("a0Remark", "")
            item.pop("imageThumb", None)
            item.pop("imageTone", None)
            permissions = views.effective_product_field_permissions(request, saved["productDomain"])
            if views.field_permission_is_visible(permissions, "imageData"):
                available = product and not product.deleted_at and product.product_domain == saved["productDomain"]
                item["imageThumb"] = views.product_image_variant_url(product, "cover", "thumbnail") if available else ""
                item["imageTone"] = (product.payload or {}).get("imageTone", "") if available else ""
            saved_row = queue_rows.get(saved["productId"])
            epoch_changed = saved_row is not None and queue.publication_epoch(saved["productId"]) != saved_row.base_publication
            item["sourceChanged"] = flow.status not in {"published", "ignored"} and (product is None or product.deleted_at is not None or source_revision(product) != saved["sourceRevision"] or epoch_changed)
            item["productRevision"] = views.item_revision(product) if product else ""
            item["editableKeys"] = [key for key in FIELDS if product and can_edit(request, product, [key])]
            item["current"] = visible_flow_product(request, saved["productDomain"], _snapshot(product, {}))["before"] if product and product.product_domain == saved["productDomain"] else {}
            if not product or product.deleted_at or not can_edit(request, product, saved["changedKeys"]):
                result["canApprove"] = False
            items.append(item)
        result.update(products=items, approvers=flow.approvers, events=visible_flow_events(request, flow),
                      canEditApproval=result["canApprove"] and any(item["editableKeys"] for item in items))
    proposal_rows = list(flow.product_proposals.filter(active=True))
    if any(event.get("queueItemId") for event in flow.events) or any(row.status != flow.status or row.round != flow.round or row.merged_into_id or row.superseded_by_id for row in proposal_rows):
        result.update(canEdit=False, canWithdraw=False, canApprove=False, canReject=False, canEditApproval=False)
    result["productQueueItems"] = [{"productId": row.product_id, "id": row.pk, "stage": row.stage, "status": row.status} for row in proposal_rows]
    return result


def normalize_items(request, entries, previous=(), *, available_stages, require_editable=True):
    if not isinstance(entries, list) or not 1 <= len(entries) <= 200:
        raise FlowError("每条流程请选择1至200个产品")
    ids = [item.get("productId") for item in entries if isinstance(item, dict)]
    if len(ids) != len(entries) or any(type(pk) is not int for pk in ids) or len(set(ids)) != len(ids):
        raise FlowError("产品编号无效或重复")
    current = {p.pk: p for p in Product.objects.select_for_update().filter(pk__in=ids, deleted_at__isnull=True).order_by("pk")}
    old = {item["productId"]: item for item in previous}
    result = []
    for entry in entries:
        if set(entry) - {"productId", "productRevision", "priceInfo", "confirmSourceChange", "remark", "a0Remark"}:
            raise FlowError("产品内容包含不支持的字段")
        product = current.get(entry["productId"])
        if product is None:
            raise FlowError("产品不存在或已移入回收站", 409)
        if not domain_access(request, product.product_domain):
            raise FlowError("没有产品域的访问权限", 403)
        if entry.get("productRevision") != views.item_revision(product):
            raise FlowError(f"{product.name}已更新，请重新读取产品并核对", 409)
        prices = entry.get("priceInfo")
        if not isinstance(prices, dict) or set(prices) - set(FIELDS):
            raise FlowError("只能修改价格、系数、BOM链接和成本说明")
        if not can_edit(request, product, prices) or (require_editable and not any(can_edit(request, product, [key]) for key in FIELDS)):
            raise FlowError("没有全部修改字段的编辑权限", 403)
        prior = old.get(product.pk)
        if prior and not can_edit(request, product, prior["changedKeys"]):
            raise FlowError("没有该产品全部变动字段的编辑权限，可移除该产品后重新提交", 403)
        if prior and source_revision(product) != prior["sourceRevision"] and entry.get("confirmSourceChange") is not True:
            raise FlowError(f"{product.name}正式价格或说明已变化，请逐项核对后保存", 409)
        values = {}
        for key, value in prices.items():
            try:
                normalized = text(value, "BOM链接" if key == "bomLink" else "成本说明", 4000) if key in {"bomLink", "costDescription"} else _number(value)
            except ValueError as exc:
                raise FlowError(str(exc)) from exc
            original = ((product.payload or {}).get("priceInfo") or {}).get(key, "")
            if not (normalized == original if key in {"bomLink", "costDescription"} else _same(normalized, original)):
                values[key] = normalized
        snapshot = _snapshot(product, values)
        snapshot.pop("imageThumb", None)
        snapshot.pop("imageTone", None)
        for key, stage, label in (("remark", "initiation", "价格申请备注"), ("a0Remark", "first", "A0备注")):
            previous_note = (prior or {}).get(key, "")
            value = text(entry[key], label, 2000) if key in entry else previous_note
            if value != previous_note and stage not in available_stages:
                raise FlowError(f"只有具备{STAGE_LABELS[stage]}身份时可以修改{label}", 403)
            snapshot[key] = value
        result.append({**snapshot, "sourceRevision": source_revision(product)})
    return result


@endpoint
def flows(request):
    if request.method == "GET":
        user = views.request_user_id(request)
        query = Flow.objects.all()
        if not views.request_has_unrestricted_product_access(request):
            from .domains import DOMAIN_MODULES
            from .domains.context import installed
            administrator_domains = [name for _slug, name, _schema in DOMAIN_MODULES
                                     if views.request_is_product_domain_admin(request, name)] if installed() else []
            query = query.filter(Q(initiator_id=user) | Q(approvals__user_id=user)
                                 | Q(products__0__productDomain__in=administrator_domains)).distinct()
        scope = request.GET.get("scope", "all")
        if scope == "mine":
            query = query.filter(initiator_id=user)
        elif scope == "pending":
            query = query.filter(status__in=STAGES).filter(Exists(Approval.objects.filter(
                flow_id=OuterRef("pk"), round=OuterRef("round"), stage=OuterRef("status"),
                user_id=user, approved_at__isnull=True, skipped=False)))
        elif scope != "all":
            raise FlowError("流程筛选无效")
        status = request.GET.get("status", "")
        if status:
            if status not in EDITABLE | set(STAGES) | {"published", "ignored"}:
                raise FlowError("流程状态无效")
            query = query.filter(status=status)
        keyword = request.GET.get("search", "").strip()[:120]
        rows, domains = [], {}
        for flow in query:
            for domain in {item["productDomain"] for item in flow.products}:
                if domain not in domains:
                    domains[domain] = domain_access(request, domain)
            if all(domains[item["productDomain"]] for item in flow.products):
                search_text = f"PC{flow.pk:06d} {flow.title} {flow.initiator_name} {' '.join(visible_product_names(request, flow.products))}"
                if not keyword or keyword.casefold() in search_text.casefold():
                    rows.append(flow)
        try:
            page = max(1, int(request.GET.get("page", "1")))
        except ValueError:
            raise FlowError("页码无效") from None
        total_pages = max(1, (len(rows) + 19) // 20)
        page = min(page, total_pages)
        selected = rows[(page - 1) * 20:page * 20]
        prefetch_related_objects(selected, "approvals")
        may_initiate = can_initiate(request)
        return JsonResponse({"ok": True, "items": [serialize(request, flow, may_initiate=may_initiate) for flow in selected],
                             "total": len(rows), "page": page, "totalPages": total_pages})
    if request.method != "POST":
        raise FlowError("请求方法不支持", 405)
    data = body(request)
    if "products" not in data or set(data) - {"title", "reason", "products", "entryStage"}:
        raise FlowError("请选择产品并提交价格变更内容")
    with transaction.atomic():
        config = Settings.objects.select_for_update().filter(pk=1).first()
        entry_stage = selected_entry_stage(request, data, config)
        flow = Flow.objects.create(title=text(data.get("title", ""), "流程标题", 120), reason=text(data.get("reason", ""), "变更说明", 2000),
                                   initiator_id=views.request_user_id(request), initiator_name=str(getattr(request, "auth_user_name", "") or "")[:128],
                                   entry_stage=entry_stage, products=normalize_items(request, data["products"],
                                       available_stages=available_entry_stages(request, config)))
        event(request, flow, "发起价格变更")
        flow.save()
        from . import price_change_products as queue
        queue.sync_legacy(flow, rebase=True)
    return JsonResponse({"ok": True, "flow": serialize(request, flow, True)}, status=201)


@endpoint
def detail(request, pk):
    if request.method == "GET":
        return JsonResponse({"ok": True, "flow": serialize(request, get_flow(request, pk), True)})
    if request.method != "PATCH":
        raise FlowError("请求方法不支持", 405)
    data = body(request)
    if not {"revision", "products"}.issubset(data) or set(data) - {"revision", "title", "reason", "products", "entryStage"}:
        raise FlowError("流程保存内容无效")
    with transaction.atomic():
        from . import price_change_products as queue
        queue.workflow_lock()
        initial = get_flow(request, pk)
        incoming_ids = [entry["productId"] for entry in data["products"] if isinstance(entry, dict) and type(entry.get("productId")) is int] if isinstance(data["products"], list) else []
        queue.lock_products([item["productId"] for item in initial.products] + incoming_ids)
        flow = get_flow(request, pk, True)
        check_revision(data, flow)
        queue.uniform_batch(flow, verify_latest=False)
        if flow.initiator_id != views.request_user_id(request) or flow.status not in EDITABLE:
            raise FlowError("只有发起人可以修改未提交的流程", 403)
        config = Settings.objects.select_for_update().filter(pk=1).first()
        flow.entry_stage = selected_entry_stage(request, data, config, flow.entry_stage)
        confirmations = {entry.get("productId"): entry.get("confirmSourceChange") is True
                         for entry in data["products"] if isinstance(entry, dict) and type(entry.get("productId")) is int} if isinstance(data["products"], list) else {}
        for proposal in flow.product_proposals.filter(active=True):
            if (proposal.product_id in confirmations and queue.publication_epoch(proposal.product_id) != proposal.base_publication
                    and not confirmations[proposal.product_id]):
                raise FlowError("产品发布版本已变化，请核对最新正式价并明确确认后再保存", 409)
        flow.products = normalize_items(request, data["products"], flow.products,
                                       available_stages=available_entry_stages(request, config))
        if "title" in data:
            flow.title = text(data["title"], "流程标题", 120)
        if "reason" in data:
            flow.reason = text(data["reason"], "变更说明", 2000)
        flow.revision += 1
        event(request, flow, "保存价格变更")
        flow.save()
        queue.sync_legacy(flow, rebase=True)
    return JsonResponse({"ok": True, "flow": serialize(request, flow, True)})


def verify_products(request, flow, current):
    for item in flow.products:
        product = current.get(item["productId"])
        if not product or product.deleted_at or source_revision(product) != item["sourceRevision"]:
            raise FlowError(f"{item['name']}正式价格或说明已变化，请退回发起人重新核对", 409)
        if not domain_access(request, product.product_domain) or not can_edit(request, product, item["changedKeys"]):
            raise FlowError("没有全部产品变动字段的操作权限", 403)


def publish(request, flow, current):
    grouped = {}
    for item in flow.products:
        if item["changedKeys"]:
            snapshot = canonical_price_snapshot(item, product_domain=item["productDomain"])
            grouped.setdefault(item["productDomain"], []).append({k: v for k, v in snapshot.items() if k not in {"sourceRevision", "remark", "a0Remark", "_stageInput"}})
    for domain, items in grouped.items():
        Release.objects.create(product_domain=domain, published_by=views.request_user_id(request),
                               published_by_name=str(getattr(request, "auth_user_name", "") or "")[:128], products=items)
    for item in flow.products:
        if not item["changedKeys"]:
            continue
        product = current[item["productId"]]
        before = views.unfiltered_product_payload(product)
        payload = deepcopy(product.payload or {})
        prices = canonical_legacy_prices(payload.get("priceInfo"), product_domain=product.product_domain, strict=True)
        payload["priceInfo"] = prices
        prices.update({key: item["after"][key] for key in item["changedKeys"]})
        for field in views.PRODUCT_AUTO_PRICE_FIELD_KEYS:
            prices.pop(field.split(".")[-1], None)
        product.payload = payload
        product.save(update_fields=["payload", "updated_at"])
        after = views.unfiltered_product_payload(product)
        views.record_product_bom_price_change(request, product, before, after, change_note=f"价格变更 PC{flow.pk:06d} 价格发布完成")
        views.record_archive_mutation(request, "product", product, "价格变更流程发布", before=before, after=after)
    flow.status, flow.published_at = "published", timezone.now()


def update_a0_remarks(request, flow, entries):
    if not isinstance(entries, list) or len(entries) > 200:
        raise FlowError("A0备注须为最多200个产品的备注列表")
    products = {item["productId"]: item for item in flow.products}
    changes, seen = [], set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"productId", "remark"}:
            raise FlowError("A0备注只能包含产品编号和备注文本")
        product_id = entry["productId"]
        if type(product_id) is not int or product_id in seen or product_id not in products:
            raise FlowError("A0备注的产品编号无效、重复或不属于本流程")
        seen.add(product_id)
        value = text(entry["remark"], "A0备注", 2000)
        before = products[product_id].get("a0Remark", "")
        if value != before:
            changes.append({"productId": product_id, "before": before, "after": value})
    if changes:
        for change in changes:
            products[change["productId"]]["a0Remark"] = change["after"]
        event(request, flow, "更新A0备注")
        flow.events[-1]["a0Remarks"] = changes


def update_approval_products(request, flow, entries):
    """Apply price patches to the saved proposal without rebasing its source."""
    previous = {item["productId"]: item for item in flow.products}
    if not isinstance(entries, list) or len(entries) != len(previous):
        raise FlowError("审批时只能修改本流程已有产品，不能新增或移除产品")
    ids = [item.get("productId") for item in entries if isinstance(item, dict)]
    if len(ids) != len(entries) or any(type(pk) is not int for pk in ids) or len(set(ids)) != len(ids) or set(ids) != set(previous):
        raise FlowError("审批产品编号无效、重复或不属于本流程")
    merged = []
    for entry in entries:
        if entry.get("confirmSourceChange") is True:
            raise FlowError("审批中不能重新核定正式价格，请退回发起人重新核对", 409)
        prices = entry.get("priceInfo")
        if not isinstance(prices, dict) or set(prices) - set(FIELDS):
            raise FlowError("只能修改价格、系数、BOM链接和成本说明")
        prior = previous[entry["productId"]]
        # Approval payloads contain changes since the last saved proposal.
        # An explicit baseline value resets a change; omitted keys retain it.
        merged.append({**entry, "priceInfo": {**{key: prior["after"][key] for key in prior["changedKeys"]}, **prices}})
    normalized = {item["productId"]: item for item in normalize_items(
        request, merged, flow.products, available_stages={"first"} if flow.status == "first" else set(), require_editable=False)}
    products, changes = [], []
    for prior in flow.products:
        saved = normalized[prior["productId"]]
        price_changes = {key: {"before": prior["after"].get(key, ""), "after": saved["after"].get(key, "")}
                         for key in FIELDS
                         if not (prior["after"].get(key, "") == saved["after"].get(key, "") if key in {"bomLink", "costDescription"}
                                 else _same(prior["after"].get(key, ""), saved["after"].get(key, "")))}
        note_changes = {key: {"before": prior.get(key, ""), "after": saved[key]}
                        for key in ("remark", "a0Remark") if prior.get(key, "") != saved[key]}
        if price_changes or note_changes:
            changes.append({"productId": prior["productId"], "productDomain": prior["productDomain"],
                            "priceInfo": price_changes, **note_changes})
        products.append({**prior, "after": {**prior["before"], **{key: saved["after"][key] for key in saved["changedKeys"]}},
                         "changedKeys": saved["changedKeys"], "remark": saved["remark"], "a0Remark": saved["a0Remark"]})
    flow.products = products
    if changes:
        event(request, flow, f"{STAGE_LABELS[flow.status]}调整产品内容")
        flow.events[-1]["productChanges"] = changes


@endpoint
def action(request, pk):
    if request.method != "POST":
        raise FlowError("请求方法不支持", 405)
    data = body(request)
    if set(data) - {"revision", "action", "comment", "settingsRevision", "entryStage", "a0Remarks", "products"}:
        raise FlowError("流程操作数据无效")
    operation = data.get("action")
    if not isinstance(operation, str) or operation not in {"submit", "approve", "reject", "withdraw"}:
        raise FlowError("流程操作无效")
    if operation != "submit" and "entryStage" in data:
        raise FlowError("只有保存或提交流程时可以选择发起身份")
    if "a0Remarks" in data and operation not in {"approve", "reject"}:
        raise FlowError("只有价格审核通过或退回时可以保存A0备注")
    if "products" in data and operation != "approve":
        raise FlowError("只有通过本级审批时可以同时保存产品修改")
    if "products" in data and "a0Remarks" in data:
        raise FlowError("请在产品修改中统一提交A0备注")
    comment = text(data.get("comment", ""), "审批意见", 2000, operation == "reject")
    with transaction.atomic():
        from . import price_change_products as queue
        queue.workflow_lock()
        initial = get_flow(request, pk)
        queue.lock_products([item["productId"] for item in initial.products])
        flow = get_flow(request, pk, True)
        check_revision(data, flow)
        queue.uniform_batch(flow, verify_latest=operation in {"submit", "approve"})
        user = views.request_user_id(request)
        if operation == "submit":
            if flow.initiator_id != user or flow.status not in EDITABLE:
                raise FlowError("只有发起人可以提交未完成的流程", 403)
            if not flow.products:
                raise FlowError("请至少选择一个产品后提交")
            config = Settings.objects.select_for_update().filter(pk=1).first()
            if config is None or type(data.get("settingsRevision")) is not int or data["settingsRevision"] != config.revision:
                raise FlowError("流程人员配置已变化或尚未设置，请重新加载并核对", 409)
            flow.entry_stage = selected_entry_stage(request, data, config, flow.entry_stage)
            _, employees, _ = organization_snapshot(request)
            valid_ids = {str(row.get("userId") or row.get("id")) for row in employees}
            members = {stage: resolve_members(request, config.scopes.get(stage, person_scopes())) for stage in STAGES}
            if any(len(people) != 1 or any(row["id"] not in valid_ids for row in people) for people in members.values()):
                raise FlowError("价格审核和价格发布各须设置一位有效人员，请先更新流程配置", 409)
            verify_products(request, flow, products_for(flow, True))
            flow.round += 1
            entry_stage = flow.entry_stage or available_entry_stages(request, config)[-1]
            start_stage = "first" if entry_stage == "initiation" else "second"
            submitted_at = timezone.now()
            flow.approvers = {stage: [{"id": row["id"], "name": row["name"]} for row in people] for stage, people in members.items()}
            # Selecting the review identity confirms this stage on submission;
            # publication identity bypasses it without claiming approval.
            Approval.objects.bulk_create([Approval(flow=flow, round=flow.round, stage=stage, user_id=row["id"], name=row["name"],
                                                   approved_at=submitted_at if stage == entry_stage == "first" else None,
                                                   comment=comment if stage == entry_stage == "first" else "",
                                                   skipped=stage == "first" and entry_stage == "second")
                                          for stage, people in members.items() for row in people])
            flow.status, flow.submitted_at = start_stage, submitted_at
            action_label = {"initiation": "以价格申请身份发起，提交价格审核",
                            "first": "以价格审核身份发起，完成价格审核，进入价格发布",
                            "second": "以价格发布身份发起，跳过价格审核"}[entry_stage]
            event(request, flow, action_label, comment, entry_stage)
        elif operation == "withdraw":
            if flow.initiator_id != user or flow.status not in STAGES:
                raise FlowError("只有发起人可以撤回审批中的流程", 403)
            flow.status = "withdrawn"
            event(request, flow, "撤回流程", comment)
        else:
            approval = flow.approvals.filter(round=flow.round, stage=flow.status, user_id=user, approved_at__isnull=True, skipped=False).first()
            if flow.status not in STAGES or approval is None:
                raise FlowError("当前没有需要您处理的审批，或您已完成本级审批", 403)
            if "a0Remarks" in data:
                if flow.status != "first":
                    raise FlowError("只有当前价格审核人可以修改A0备注", 403)
                update_a0_remarks(request, flow, data["a0Remarks"])
            if operation == "reject":
                flow.status = "rejected"
                event(request, flow, "退回发起人", comment)
            else:
                current = products_for(flow, True)
                verify_products(request, flow, current)
                if "products" in data:
                    update_approval_products(request, flow, data["products"])
                    verify_products(request, flow, current)
                approval.approved_at, approval.comment = timezone.now(), comment
                approval.save()
                event(request, flow, "价格审核通过" if flow.status == "first" else "价格发布通过", comment)
                if not flow.approvals.filter(round=flow.round, stage=flow.status, approved_at__isnull=True, skipped=False).exists():
                    if flow.status == "first":
                        flow.status = "second"
                        event(request, flow, "价格审核通过，进入价格发布")
                    else:
                        publish(request, flow, current)
                        event(request, flow, "价格发布通过，整批发布")
        flow.revision += 1
        flow.save()
        queue.sync_legacy(flow)
        if flow.status == "published":
            queue.legacy_published(flow)
    return JsonResponse({"ok": True, "flow": serialize(request, flow, True)})
