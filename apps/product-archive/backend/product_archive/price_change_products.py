"""Product-level stage queues over the original, auditable initiation batches.

All workflow writers take the settings lock before product/line/batch locks. A
publication advances a persistent epoch even if the approved price is unchanged.
"""
from copy import copy, deepcopy

from django.db import transaction
from django.db.models import Max
from django.http import JsonResponse
from django.utils import timezone

from . import price_change_flows as flows, views
from .models import (ProductArchivePriceChangeProduct as Proposal,
                     ProductArchivePriceChangePublication as Publication)

ACTIVE = {"draft", "first", "second", "rejected", "withdrawn"}
TERMINAL = {"published", "superseded", "ignored"}


def stage_input_prices(row):
    """Prices on entering this stage, including reconstruction of older rows."""
    saved = row.snapshot.get("_stageInput", {})
    if saved.get("stage") == row.stage and saved.get("round") == row.round and isinstance(saved.get("prices"), dict):
        return deepcopy(saved["prices"])
    prices = deepcopy(row.snapshot["after"])
    # Older proposals did not persist an entry snapshot. Their same-round
    # adjustment audit is reversible; first-stage changes remain in the input
    # to second, and neither the formal before value nor an earlier round is
    # a valid reset target.
    actions = {f"{flows.STAGE_LABELS[row.stage]}调整产品内容"}
    if row.stage == "first":
        actions.add("A0确定调整产品内容")
    for event in reversed(row.events):
        if event.get("round") != row.round or event.get("action") not in actions:
            continue
        for change in reversed(event.get("productChanges", [])):
            if change.get("productId") != row.product_id:
                continue
            for key, values in change.get("priceInfo", {}).items():
                if key in flows.FIELDS and isinstance(values, dict) and "before" in values:
                    prices[key] = deepcopy(values["before"])
    return prices


def freeze_stage_input(row, prices=None):
    row.snapshot["_stageInput"] = {"stage": row.stage, "round": row.round,
                                   "prices": deepcopy(row.snapshot["after"] if prices is None else prices)}


def entry_stage_for(flow):
    if flow.entry_stage:
        return flow.entry_stage
    explicit = next((event["entryStage"] for event in reversed(flow.events)
                     if event.get("round") == flow.round and event.get("entryStage") in flows.CONFIG_STAGES), "")
    if explicit:
        return explicit
    approvals = list(flow.approvals.filter(round=flow.round))
    if any(a.stage == "first" and a.skipped for a in approvals):
        return "second"
    if any(a.stage == "first" and a.user_id == flow.initiator_id for a in approvals):
        return "first"
    if not flow.round:
        config = flows.Settings.objects.filter(pk=1).first()
        if config:
            for stage in reversed(flows.STAGES):
                if flow.initiator_id in {str(person.get("id")) for person in config.scopes.get(stage, {}).get("employees", [])}:
                    return stage
    return "initiation"


def stage_for(flow):
    return flow.status if flow.status in flows.STAGES else "second" if flow.status in {"published", "ignored"} else entry_stage_for(flow)


def workflow_lock():
    # This row exists before any workflow can be created. All batch and product
    # writers use the same short mutex, then acquire row locks in PK order.
    return flows.Settings.objects.select_for_update().filter(pk=1).first()


def lock_products(product_ids):
    ids = sorted(set(product_ids))
    products = {p.pk: p for p in flows.Product.objects.select_for_update().filter(pk__in=ids).order_by("pk")}
    siblings = list(Proposal.objects.select_for_update().filter(product_id__in=ids).order_by("pk"))
    list(flows.Flow.objects.select_for_update().filter(pk__in={p.flow_id for p in siblings}).order_by("pk"))
    return products


def publication_epoch(product_id):
    return Publication.objects.filter(product_id=product_id).aggregate(value=Max("id"))["value"] or 0


def rank(row):
    return (row.submitted_at or row.created_at, row.pk)


def actor_allowed(request, row):
    user = views.request_user_id(request)
    participants = {person.get("id") for people in row.approvers.values() for person in people}
    return (row.flow.initiator_id == user or user in participants or views.request_is_product_domain_admin(request, row.snapshot["productDomain"])) and flows.domain_access(request, row.snapshot["productDomain"])


def current_candidate(row):
    if not row.active or row.merged_into_id or row.superseded_by_id or row.status in {"superseded", "ignored"}:
        return False
    if row.status in TERMINAL:
        latest = Publication.objects.filter(product_id=row.product_id).first()
        return bool(latest and latest.proposal_id == row.pk)
    if row.status in flows.EDITABLE:
        # An unsubmitted draft is not an application. It may be submitted later
        # than a newer-created draft and then receives a new submission time.
        return True
    # Deliberately choose the canonical row before applying the viewer's ACL.
    others = Proposal.objects.filter(product_id=row.product_id, stage=row.stage, active=True,
                                    status__in=flows.STAGES, merged_into__isnull=True, superseded_by__isnull=True)
    return not any(rank(other) > rank(row) for other in others)


def require_current(row):
    if not current_candidate(row):
        raise flows.FlowError("该产品已有更新申请，当前版本已归并或被替代，请处理最新版本", 409)


def verify_source(request, row, product):
    if (not product or product.deleted_at or product.product_domain != row.snapshot["productDomain"]
            or flows.source_revision(product) != row.snapshot["sourceRevision"]
            or publication_epoch(row.product_id) != row.base_publication):
        raise flows.FlowError("产品正式价格或发布版本已变化，请退回发起人重新核对", 409)
    if not flows.domain_access(request, product.product_domain) or not flows.can_edit(request, product, row.snapshot["changedKeys"]):
        raise flows.FlowError("没有产品全部变动字段的操作权限", 403)


def _event(request, row, action, comment="", **extra):
    entry = {"userId": views.request_user_id(request), "name": str(getattr(request, "auth_user_name", "") or views.request_user_id(request)),
             "action": action, "comment": comment, "round": row.round, "at": timezone.now().isoformat(),
             "productId": row.product_id, "queueItemId": row.pk, **extra}
    row.events = [*row.events, entry]
    views.record_archive_history(request, "priceChangeFlow", str(row.flow_id), action,
                                 summary=f"PC{row.flow_id:06d}；产品 #{row.product_id}" + (f"；{comment}" if comment else ""),
                                 target_name=f"价格变更 PC{row.flow_id:06d}")


def consolidate(row):
    if row.status not in flows.STAGES or not row.active or row.merged_into_id:
        return
    siblings = list(Proposal.objects.filter(product_id=row.product_id, stage=row.stage, active=True, status__in=flows.STAGES,
                                           merged_into__isnull=True, superseded_by__isnull=True))
    latest = max(siblings, key=rank)
    for older in siblings:
        if older.pk != latest.pk:
            older.merged_into = latest
            older.revision += 1
            older.save(update_fields=["merged_into", "revision", "updated_at"])


def sync_legacy(flow, *, rebase=False):
    """Mirror a uniform legacy batch write; callers already hold workflow locks."""
    existing = {row.product_id: row for row in flow.product_proposals.all()}
    approvals = [{"stage": a.stage, "userId": a.user_id, "name": a.name,
                  "approvedAt": a.approved_at.isoformat() if a.approved_at else "", "comment": a.comment, "skipped": a.skipped}
                 for a in flow.approvals.filter(round=flow.round).order_by("pk")]
    included = set()
    for item in flow.products:
        included.add(item["productId"])
        row = existing.get(item["productId"])
        created = row is None
        if created:
            row = Proposal(flow=flow, product_id=item["productId"], base_publication=publication_epoch(item["productId"]))
        previous_stage, previous_round, previous_status = row.stage, row.round, row.status
        previous_input = stage_input_prices(row) if not created and previous_status in flows.STAGES else None
        row.snapshot, row.stage, row.status = deepcopy(item), stage_for(flow), flow.status
        row.round, row.approvers, row.approvals = flow.round, deepcopy(flow.approvers), deepcopy(approvals)
        row.events, row.submitted_at, row.published_at, row.active = deepcopy(flow.events), flow.submitted_at, flow.published_at, True
        if row.status in flows.STAGES:
            same_stage = not created and previous_stage == row.stage and previous_round == row.round and previous_status in flows.STAGES
            freeze_stage_input(row, previous_input if same_stage else None)
        elif row.status in flows.EDITABLE:
            row.snapshot.pop("_stageInput", None)
        if rebase:
            row.base_publication = publication_epoch(row.product_id)
        if not created:
            row.revision += 1
        row.save()
        if created or previous_stage != row.stage or rebase:
            consolidate(row)
    for product_id, row in existing.items():
        if product_id not in included and row.active:
            row.active, row.status = False, "withdrawn"
            row.revision += 1
            row.save(update_fields=["active", "status", "revision", "updated_at"])


def uniform_batch(flow, *, verify_latest=True):
    rows = list(flow.product_proposals.filter(active=True))
    if (any(event.get("queueItemId") for event in flow.events) or len(rows) != len(flow.products)
            or any(row.status != flow.status or row.round != flow.round or row.merged_into_id or row.superseded_by_id for row in rows)):
        raise flows.FlowError("本批次产品已分别流转、归并或被替代，请在对应阶段逐个处理产品", 409)
    if verify_latest and flow.status not in TERMINAL:
        for row in rows:
            require_current(row)
            if publication_epoch(row.product_id) != row.base_publication:
                raise flows.FlowError("产品发布版本已变化，请在对应阶段重新核对", 409)
    return rows


def _sync_batch(flow):
    rows = list(flow.product_proposals.filter(active=True))
    by_product = {row.product_id: row for row in rows}
    flow.products = [deepcopy(by_product[item["productId"]].snapshot) if item["productId"] in by_product else item for item in flow.products]
    states = {row.status for row in rows}
    if len(states) == 1:
        state = next(iter(states))
        flow.status = "withdrawn" if state == "superseded" else state
    elif "first" in states:
        flow.status = "first"
    elif "second" in states:
        flow.status = "second"
    elif states & flows.EDITABLE:
        flow.status = "draft"
    else:
        flow.status = "published" if "published" in states else "withdrawn"
    if rows and all(row.status == "published" for row in rows):
        flow.published_at = max(row.published_at for row in rows)
    flow.revision += 1
    flow.save()


def register_publication(row):
    """Advance the epoch and retire older siblings under the product lock."""
    Publication.objects.create(product_id=row.product_id, proposal=row, published_at=row.published_at or timezone.now())
    affected = set()
    for sibling in Proposal.objects.filter(product_id=row.product_id, active=True, status__in=ACTIVE).exclude(pk=row.pk):
        if rank(sibling) < rank(row):
            sibling.status, sibling.superseded_by = "superseded", row
            sibling.revision += 1
            sibling.save(update_fields=["status", "superseded_by", "revision", "updated_at"])
            affected.add(sibling.flow_id)
    for flow in flows.Flow.objects.filter(pk__in=affected).order_by("pk"):
        _sync_batch(flow)


def legacy_published(flow):
    for row in flow.product_proposals.filter(active=True).order_by("product_id"):
        register_publication(row)


def _visible_events(request, row):
    proxy = copy(row.flow)
    proxy.products = [row.snapshot]
    proxy.events = []
    for original in row.events:
        entry = deepcopy(original)
        if entry.get("productId") not in (None, row.product_id):
            continue
        for key in ("productChanges", "a0Remarks"):
            if key in entry:
                entry[key] = [change for change in entry[key] if change.get("productId") == row.product_id]
        proxy.events.append(entry)
    return flows.visible_flow_events(request, proxy)


def _source_summary(row, current_id):
    return {"id": row.pk, "queueItemId": row.pk, "revision": row.revision, "flowId": row.flow_id,
            "number": f"PC{row.flow_id:06d}", "status": row.status, "stage": row.stage,
            "initiatorId": row.flow.initiator_id, "initiatorName": row.flow.initiator_name,
            "submittedAt": row.submitted_at.isoformat() if row.submitted_at else "",
            "createdAt": row.created_at.isoformat(), "publishedAt": row.published_at.isoformat() if row.published_at else "",
            "mergedIntoId": row.merged_into_id, "supersededById": row.superseded_by_id, "isCurrent": row.pk == current_id, "canView": True}


def serialize(request, row, *, include_sources=True):
    product = flows.Product.objects.filter(pk=row.product_id).first()
    saved = row.snapshot
    item = flows.visible_flow_product(request, saved["productDomain"], saved)
    item.update(remark=saved.get("remark", ""), a0Remark=saved.get("a0Remark", ""))
    item.pop("imageThumb", None)
    item.pop("imageTone", None)
    permissions = views.effective_product_field_permissions(request, saved["productDomain"])
    available_product = product and not product.deleted_at and product.product_domain == saved["productDomain"]
    if views.field_permission_is_visible(permissions, "imageData"):
        item["imageThumb"] = views.product_image_variant_url(product, "cover", "thumbnail") if available_product else ""
        item["imageTone"] = (product.payload or {}).get("imageTone", "") if available_product else ""
    epoch = publication_epoch(row.product_id)
    item["sourceChanged"] = row.status not in TERMINAL and (not available_product or flows.source_revision(product) != saved["sourceRevision"] or epoch != row.base_publication)
    item["productRevision"] = views.item_revision(product) if product else ""
    item["editableKeys"] = [key for key in flows.FIELDS if available_product and flows.can_edit(request, product, [key])]
    item["current"] = flows.visible_flow_product(request, saved["productDomain"], flows._snapshot(product, {}))["before"] if available_product else {}
    if row.stage in flows.STAGES and row.status not in flows.EDITABLE:
        baseline = stage_input_prices(row)
        item["stageInput"] = flows.visible_flow_product(request, saved["productDomain"],
            {**saved, "before": baseline, "after": baseline, "changedKeys": []})["after"]
    user = views.request_user_id(request)
    own = row.flow.initiator_id == user
    is_current = current_candidate(row)
    review = is_current and row.status in flows.STAGES and any(a["stage"] == row.status and a["userId"] == user and not a.get("approvedAt") and not a.get("skipped") for a in row.approvals)
    can_approve = bool(review and available_product and flows.can_edit(request, product, saved["changedKeys"]))
    can_edit = is_current and own and row.status in flows.EDITABLE and row.stage in flows.available_entry_stages(request)
    result = {"id": row.pk, "queueItemId": row.pk, "flowId": row.flow_id, "number": f"PC{row.flow_id:06d}",
              "title": "", "reason": "", "productSummary": flows.product_summary(request, [saved]),
              "revision": row.revision, "flowRevision": row.flow.revision, "status": row.status, "queueStage": row.stage, "stage": row.stage,
              "queueStatus": "merged" if row.merged_into_id and row.status != "superseded" else row.status,
              "round": row.round, "entryStage": row.stage if row.status in flows.EDITABLE else entry_stage_for(row.flow), "entryStageExplicit": True,
              "initiatorId": row.flow.initiator_id, "initiatorName": row.flow.initiator_name, "productCount": 1,
              "createdAt": row.created_at.isoformat(), "updatedAt": row.updated_at.isoformat(),
              "submittedAt": row.submitted_at.isoformat() if row.submitted_at else "", "publishedAt": row.published_at.isoformat() if row.published_at else "",
              "approvals": deepcopy(row.approvals), "approvers": deepcopy(row.approvers), "events": _visible_events(request, row),
              "products": [item], "isCurrent": is_current,
              "canEdit": can_edit, "canSubmit": can_edit, "canWithdraw": is_current and own and row.status in flows.STAGES,
              "canApprove": can_approve, "canReject": bool(review), "canIgnore": bool(review and row.status == "second"),
              "canEditApproval": can_approve and bool(item["editableKeys"])}
    if include_sources:
        sources = [source for source in Proposal.objects.filter(product_id=row.product_id).select_related("flow") if actor_allowed(request, source)]
        sources.sort(key=rank, reverse=True)
        result["sources"] = [_source_summary(source, row.pk) for source in sources]
        visible_ids = {source.pk for source in sources}
        for source in result["sources"]:
            for key in ("mergedIntoId", "supersededById"):
                if source[key] not in visible_ids:
                    source[key] = None
        result["versionCount"] = len(sources)
    return result


@flows.endpoint
def products(request):
    if request.method != "GET":
        raise flows.FlowError("请求方法不支持", 405)
    stage = request.GET.get("stage", "initiation")
    if stage not in flows.CONFIG_STAGES:
        raise flows.FlowError("审批阶段无效")
    status = request.GET.get("status", "")
    if status and status not in ACTIVE | TERMINAL | {"merged"}:
        raise flows.FlowError("产品状态无效")
    # Canonical candidates are selected across all participants. ACL, search and
    # pagination are applied only afterwards so a hidden latest proposal cannot
    # cause a viewer's obsolete version to become actionable.
    candidates = list(Proposal.objects.filter(active=True, stage=stage).select_related("flow"))
    if status in TERMINAL or status == "merged":
        candidates = [r for r in candidates if r.status == status] if status != "merged" else [r for r in candidates if r.merged_into_id and r.status != "superseded"]
        latest = {}
        for row in candidates:
            if row.product_id not in latest or rank(row) > rank(latest[row.product_id]):
                latest[row.product_id] = row
        candidates = list(latest.values())
    else:
        latest = {}
        for row in candidates:
            if row.status not in ACTIVE or row.merged_into_id or row.superseded_by_id:
                continue
            previous = latest.get(row.product_id)
            if previous is None or ((row.status in flows.STAGES), rank(row)) > ((previous.status in flows.STAGES), rank(previous)):
                latest[row.product_id] = row
        candidates = list(latest.values())
        if status:
            candidates = [r for r in candidates if r.status == status]
    keyword = request.GET.get("search", "").strip()[:120].casefold()
    selected = []
    for row in candidates:
        if not actor_allowed(request, row):
            continue
        visible = flows.visible_flow_product(request, row.snapshot["productDomain"], row.snapshot)
        words = " ".join(str(visible.get(key, "")) for key in ("name", "shortName", "model", "kingdeeCode"))
        if not keyword or keyword in f"PC{row.flow_id:06d} {row.flow.initiator_name} {words}".casefold():
            selected.append(row)
    selected.sort(key=rank, reverse=True)
    try:
        page = max(1, int(request.GET.get("page", "1")))
    except ValueError:
        raise flows.FlowError("页码无效") from None
    total_pages = max(1, (len(selected) + 19) // 20)
    page = min(page, total_pages)
    return JsonResponse({"ok": True, "items": [serialize(request, row) for row in selected[(page-1)*20:page*20]],
                         "total": len(selected), "page": page, "totalPages": total_pages})


def get_product(request, pk):
    row = Proposal.objects.select_related("flow").filter(pk=pk).first()
    if row is None or not actor_allowed(request, row):
        raise flows.FlowError("产品申请不存在或无权访问", 404)
    return row


@flows.endpoint
def detail(request, pk):
    if request.method != "GET":
        raise flows.FlowError("请求方法不支持", 405)
    item = serialize(request, get_product(request, pk))
    return JsonResponse({"ok": True, "item": item, "flow": item})


def _patch(request, row, entry, *, draft=False):
    if not isinstance(entry, dict) or entry.get("productId") != row.product_id or type(entry.get("productId")) is not int:
        raise flows.FlowError("只能修改当前产品")
    if not draft and entry.get("confirmSourceChange") is True:
        raise flows.FlowError("审批中不能重新核定正式价格，请退回发起人重新核对", 409)
    prices = entry.get("priceInfo")
    if not isinstance(prices, dict) or set(prices) - set(flows.FIELDS):
        raise flows.FlowError("只能修改价格、系数、BOM链接和成本说明")
    if not draft:
        freeze_stage_input(row, stage_input_prices(row))
    prior = row.snapshot
    merged = {**entry, "priceInfo": {**{key: prior["after"][key] for key in prior["changedKeys"]}, **prices}}
    stages = {row.stage} if row.stage in {"initiation", "first"} else set()
    saved = flows.normalize_items(request, [merged], [prior], available_stages=stages, require_editable=draft)[0]
    price_changes = {key: {"before": prior["after"].get(key, ""), "after": saved["after"].get(key, "")}
                     for key in flows.FIELDS
                     if not (prior["after"].get(key, "") == saved["after"].get(key, "") if key in {"bomLink", "costDescription"}
                             else flows._same(prior["after"].get(key, ""), saved["after"].get(key, "")))}
    notes = {key: {"before": prior.get(key, ""), "after": saved.get(key, "")} for key in ("remark", "a0Remark") if prior.get(key, "") != saved.get(key, "")}
    if draft:
        row.snapshot = saved
        row.base_publication = publication_epoch(row.product_id)
    else:
        row.snapshot = {**prior, "after": {**prior["before"], **{key: saved["after"][key] for key in saved["changedKeys"]}},
                        "changedKeys": saved["changedKeys"], "remark": saved["remark"], "a0Remark": saved["a0Remark"]}
    if price_changes or notes:
        _event(request, row, f"{flows.STAGE_LABELS[row.stage]}调整产品内容", productChanges=[{
            "productId": row.product_id, "productDomain": prior["productDomain"], "priceInfo": price_changes, **notes}])


def _submit(request, row, data, config, product):
    if not config or type(data.get("settingsRevision")) is not int or data["settingsRevision"] != config.revision:
        raise flows.FlowError("流程人员配置已变化或尚未设置，请重新加载并核对", 409)
    if row.stage not in flows.available_entry_stages(request, config):
        raise flows.FlowError("没有当前阶段的发起权限", 403)
    _, employees, _ = flows.organization_snapshot(request)
    valid_ids = {str(p.get("userId") or p.get("id")) for p in employees}
    members = {stage: flows.resolve_members(request, config.scopes.get(stage, flows.person_scopes())) for stage in flows.STAGES}
    if any(len(people) != 1 or any(p["id"] not in valid_ids for p in people) for people in members.values()):
        raise flows.FlowError("价格审核和价格发布各须设置一位有效人员", 409)
    verify_source(request, row, product)
    entry_stage = row.stage
    row.round += 1
    submitted_at = timezone.now()
    comment = flows.text(data.get("comment", ""), "审批意见", 2000)
    row.approvers = {stage: [{"id": p["id"], "name": p["name"]} for p in people] for stage, people in members.items()}
    row.approvals = [{"stage": stage, "userId": p["id"], "name": p["name"],
                      "approvedAt": submitted_at.isoformat() if stage == entry_stage == "first" else "",
                      "comment": comment if stage == entry_stage == "first" else "",
                      "skipped": stage == "first" and entry_stage == "second"} for stage, people in members.items() for p in people]
    row.stage = row.status = "first" if entry_stage == "initiation" else "second"
    row.submitted_at, row.published_at = submitted_at, None
    freeze_stage_input(row)
    action_label = f"以{flows.STAGE_LABELS[entry_stage]}身份提交产品"
    if entry_stage == "first":
        action_label += "，完成价格审核，进入价格发布"
    _event(request, row, action_label, comment, entryStage=entry_stage)


@flows.endpoint
def action(request, pk):
    if request.method != "POST":
        raise flows.FlowError("请求方法不支持", 405)
    data = flows.body(request)
    if set(data) - {"revision", "action", "comment", "product", "products", "settingsRevision"} or ("product" in data and "products" in data):
        raise flows.FlowError("产品操作数据无效")
    operation = data.get("action")
    if not isinstance(operation, str) or operation not in {"save", "submit", "approve", "reject", "withdraw", "ignore"}:
        raise flows.FlowError("产品操作无效")
    if operation == "ignore" and ("product" in data or "products" in data):
        raise flows.FlowError("忽略修改不能同时提交产品内容")
    comment = flows.text(data.get("comment", ""), "审批意见", 2000, operation == "reject")
    entry = data.get("product")
    if "products" in data:
        if not isinstance(data["products"], list) or len(data["products"]) != 1:
            raise flows.FlowError("每次只能处理当前一个产品")
        entry = data["products"][0]
    with transaction.atomic():
        config = workflow_lock()
        row = get_product(request, pk)
        current = lock_products([row.product_id])
        row = get_product(request, pk)
        flows.check_revision(data, row)
        require_current(row)
        product = current.get(row.product_id)
        user = views.request_user_id(request)
        own_editable = row.flow.initiator_id == user and row.status in flows.EDITABLE and row.stage in flows.available_entry_stages(request, config)
        approval = next((a for a in row.approvals if a["stage"] == row.status and a["userId"] == user and not a.get("approvedAt") and not a.get("skipped")), None)
        reviewer = row.status in flows.STAGES and approval is not None
        if operation in {"save", "submit"}:
            if operation == "submit" and not own_editable or operation == "save" and not (own_editable or reviewer):
                raise flows.FlowError("没有当前产品的编辑或提交权限", 403)
            if not own_editable:
                verify_source(request, row, product)
            elif publication_epoch(row.product_id) != row.base_publication and (not isinstance(entry, dict) or entry.get("confirmSourceChange") is not True):
                raise flows.FlowError("产品发布版本已变化，请核对最新正式价后再保存", 409)
            if entry is not None:
                _patch(request, row, entry, draft=own_editable)
            elif operation == "save":
                raise flows.FlowError("请提交当前产品修改内容")
            if operation == "submit":
                _submit(request, row, data, config, product)
            else:
                _event(request, row, "保存产品价格变更")
        elif operation == "withdraw":
            if entry is not None:
                raise flows.FlowError("撤回不能同时修改产品内容")
            if row.flow.initiator_id != user or row.status not in flows.STAGES:
                raise flows.FlowError("只有发起人可以撤回待审批产品", 403)
            row.status, row.stage = "withdrawn", entry_stage_for(row.flow)
            _event(request, row, "撤回产品申请", comment)
        else:
            if not reviewer:
                raise flows.FlowError("当前没有需要您处理的产品审批", 403)
            if operation == "ignore":
                if row.status != "second":
                    raise flows.FlowError("只有价格发布阶段可以忽略修改", 403)
                # Dismiss the proposal even when its formal source changed;
                # no product write, publication epoch or sibling revival.
                freeze_stage_input(row, stage_input_prices(row))
                row.status = "ignored"
                approval.update(decision="ignored", decidedAt=timezone.now().isoformat(), comment=comment)
                _event(request, row, "忽略价格修改", comment)
            elif operation == "reject":
                if entry is not None:
                    if not isinstance(entry, dict) or entry.get("priceInfo") != {}:
                        raise flows.FlowError("退回时只能保存本阶段备注，不能修改价格")
                    if row.stage != "first" and entry.get("a0Remark", row.snapshot.get("a0Remark", "")) != row.snapshot.get("a0Remark", ""):
                        raise flows.FlowError("价格发布不能修改前序备注", 403)
                    # Reject must remain possible even when source prices changed.
                    if set(entry) - {"productId", "productRevision", "priceInfo", "remark", "a0Remark"} or type(entry.get("productId")) is not int or entry["productId"] != row.product_id:
                        raise flows.FlowError("备注产品内容无效")
                    if entry.get("remark", row.snapshot.get("remark", "")) != row.snapshot.get("remark", ""):
                        raise flows.FlowError("不能修改前序价格申请备注", 403)
                    if "a0Remark" in entry:
                        before = row.snapshot.get("a0Remark", "")
                        after = flows.text(entry["a0Remark"], "A0备注", 2000)
                        row.snapshot["a0Remark"] = after
                        if before != after:
                            _event(request, row, "更新A0备注", a0Remarks=[{"productId": row.product_id, "before": before, "after": after}])
                row.status, row.stage = "rejected", entry_stage_for(row.flow)
                _event(request, row, "退回产品发起人", comment)
            else:
                verify_source(request, row, product)
                if entry is not None:
                    _patch(request, row, entry)
                verify_source(request, row, product)
                approval["approvedAt"], approval["comment"] = timezone.now().isoformat(), comment
                _event(request, row, f"{flows.STAGE_LABELS[row.stage]}通过", comment)
                if row.stage == "first":
                    row.stage = row.status = "second"
                    freeze_stage_input(row)
                else:
                    proxy = copy(row.flow)
                    proxy.products = [row.snapshot]
                    flows.publish(request, proxy, current)
                    row.status, row.published_at = "published", proxy.published_at
                    _event(request, row, "产品价格发布完成")
        row.revision += 1
        row.save()
        if row.status == "published":
            register_publication(row)
        else:
            consolidate(row)
            row.refresh_from_db()
        flow = flows.Flow.objects.get(pk=row.flow_id)
        flow.events = [*flow.events, *[event for event in row.events if event.get("queueItemId") == row.pk and event not in flow.events]]
        _sync_batch(flow)
        row.flow = flow
        item = serialize(request, row)
    return JsonResponse({"ok": True, "item": item, "flow": item})
