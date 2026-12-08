"""CRM approvals and accepted quotations based on read-only Mall solutions."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
import json

from django.db import transaction
from django.db.models import F, Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..models import CrmHistoryLog, CrmOpportunity, CrmSalesOrgSetting, CrmSpecialPriceRequest, Employee
from . import views
from .mall_source import (
    MallOpportunityAmountError, MallSolutionProductsError,
    fetch_mall_opportunity_amounts, fetch_mall_solution_product,
)
from .permissions import (
    CRM_PERMISSION_ADMIN, CRM_PERMISSION_USER, build_crm_sales_org_scope, get_crm_permission_user_ids,
    get_user_crm_permission,
)
from .solution_products import normalize_solution_product


SETTINGS_KEY = "special-price-reviewers"
STAGES = {"方案渗透", "标前准备"}
ROLES = {CRM_PERMISSION_ADMIN, CRM_PERMISSION_USER}
MAX_CENTS = 10**14 - 1
CATEGORY_AMOUNTS = {"自有": "ownProductAmount", "合作": "cooperativeProductAmount"}


class SpecialPriceError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _employee_queryset():
    return Employee.objects.filter(status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED)


def _actor(request):
    context = views._crm_request_context(request)
    if context["permission"] not in ROLES or not context["can_access_crm"]:
        raise SpecialPriceError("当前账号无特价申请权限", 403)
    employee = _employee_queryset().filter(pk=context["user_id"]).only("name").first()
    if employee is None:
        raise SpecialPriceError("当前账号不可用", 403)
    return employee


def _response(payload):
    response = JsonResponse(payload)
    response["Cache-Control"] = "private, no-store"
    return response


def _settings_payload(setting):
    return {"reviewerIds": setting.items, "revision": setting.updated_at.isoformat()} if setting else {
        "reviewerIds": [], "revision": "",
    }


def _reviewer_directory():
    scope = build_crm_sales_org_scope()
    ids = get_crm_permission_user_ids(CRM_PERMISSION_ADMIN)
    if scope["configured"]:
        ids |= scope["user_ids"]
        for key in ("supervised", "leader", "deputy", "mentor", "business_owner"):
            ids.update(user for user, owners in scope[f"{key}_user_ids_by_user"].items() if owners)
    else:
        ids |= get_crm_permission_user_ids(CRM_PERMISSION_USER)
    return list(_employee_queryset().filter(pk__in=ids).order_by("name", "pk").values(
        "name", "pinyin", "pinyin_initials", id=F("pk"),
    ))


def _workflow(ids, actor_id):
    people = _employee_queryset().filter(pk__in=ids).only("name").in_bulk()
    return [{"id": user_id, "name": people[user_id].name if user_id in people else "账号不可用",
             "active": user_id in people and get_user_crm_permission(user_id) in ROLES}
            for user_id in ids if user_id != actor_id]


@csrf_exempt
@require_http_methods(["GET", "PUT"])
def special_price_settings(request):
    try:
        actor = _actor(request)
        if not views._crm_request_context(request)["is_admin"]:
            raise SpecialPriceError("仅 CRM 管理员可设置特价审批", 403)
        if request.method == "GET":
            setting = CrmSalesOrgSetting.objects.filter(setting_key=SETTINGS_KEY).first()
            return _response({**_settings_payload(setting), "people": _reviewer_directory()})
        data = views._body(request)
        ids = data.get("reviewerIds")
        if not isinstance(ids, list) or any(not isinstance(uid, str) or not uid or len(uid) > 64 for uid in ids):
            raise SpecialPriceError("请选择有效的 CRM 销售或管理员账号")
        if len(set(ids)) != len(ids) or any(not item["active"] for item in _workflow(ids, None)):
            raise SpecialPriceError("请选择不同的有效 CRM 销售或管理员账号")
        with transaction.atomic():
            setting, created = CrmSalesOrgSetting.objects.select_for_update().get_or_create(
                setting_key=SETTINGS_KEY, defaults={"created_by": actor.pk},
            )
            if data.get("revision") != _settings_payload(None if created else setting)["revision"]:
                raise SpecialPriceError("审批设置已变化，请刷新后重试", 409)
            setting.items = ids
            setting.updated_by = actor.pk
            setting.save(update_fields=["items", "updated_by", "updated_at"])
        return _response(_settings_payload(setting))
    except SpecialPriceError as exc:
        return JsonResponse({"error": str(exc)}, status=exc.status)


def _cents(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or abs(amount) > Decimal(MAX_CENTS) / 100:
            return None
        return int((amount * 100).to_integral_value(rounding=ROUND_HALF_UP))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _input_cents(value, label, *, allow_zero=False):
    cents = _cents(value)
    if cents is None or cents < (0 if allow_zero else 1) or Decimal(str(value)) * 100 != cents:
        raise SpecialPriceError(f"{label}请填写有效的金额，最多保留两位小数")
    return cents


def _source_key(solution):
    return [str(solution.get(key) or "") for key in ("id", "version_no", "updated_at")]


def _read_mall(opportunity_id):
    amounts = fetch_mall_opportunity_amounts([opportunity_id])
    return fetch_mall_solution_product(opportunity_id), amounts[0] if amounts else {}


def active_quote(quote, current_amount):
    return quote if quote and _cents(current_amount) == quote["summary"]["total"] else {}


def project_amounts(quote, metrics):
    if not quote:
        return metrics
    return {**metrics, **quote["metrics"], "specialPricing": quote["summary"]}


def project_products(quote, solution, products):
    if not quote or not solution:
        return solution, products, None
    matches_source = _source_key(solution) == quote["source"]
    summary = {**quote["summary"], "sourceChanged": not matches_source}
    if not matches_source:
        return solution, products, summary
    updated = []
    for line in products:
        special = quote["products"].get(str(line["solutionItemId"]))
        if special is None or not line["quantity"]:
            updated.append(line)
            continue
        amount = special["approved"] / 100
        updated.append({**line, "lineAmount": amount, "salespersonPrice": amount / line["quantity"],
                        "remark": " · ".join(filter(None, (line["remark"], "特价申请"))), "specialPrice": special})
    return {**solution, "total_amount": summary["total"] / 100, "specialPricing": summary}, updated, summary


def _plan(opportunity, record, source_metrics):
    solution = record.get("solution") or {}
    source = _source_key(solution)
    quote = active_quote(opportunity.special_price_quote, opportunity.our_amount)
    products = [normalize_solution_product(row, opportunity_id=opportunity.pk, solution=solution)
                for row in record.get("products") or [] if str(row.get("solution_id") or source[0]) == source[0]]
    matches_source = bool(quote and source == quote["source"])
    _, products, summary = project_products(quote, solution, products)
    metrics = project_amounts(quote, source_metrics) if matches_source else source_metrics
    lines = [{"id": str(line["solutionItemId"]), "name": line["productName"], "model": line["productModel"],
              "quantity": line["quantity"], "price": _cents(line["lineAmount"]),
              "ownership": line["productOwnership"], "remark": line["remark"]}
             for line in products if not line["isEliminated"] and line["solutionItemId"] is not None]
    total = _cents(metrics.get("expectedOrderTotal"))
    if total is None:
        total = _cents(metrics.get("salespersonQuoteTotal"))
    a1 = None if "A1_MISSING" in (source_metrics.get("pricingAnomalyCodes") or []) else _cents(source_metrics.get("a1Total"))
    fees = 0 if source_metrics.get("auxiliaryFeeApplicable") is False else _cents(source_metrics.get("auxiliaryFeeTotal"))
    costs = None if a1 is None or fees is None else a1 + fees
    project_total = _cents(opportunity.total_amount)
    comparison_keys = ("expectedOrderTotal", "salespersonQuoteTotal", *CATEGORY_AMOUNTS.values())
    revision_values = [source, [source_metrics.get(key) for key in comparison_keys], lines, total, costs,
                       project_total, _cents(opportunity.our_amount),
                       opportunity.stage, opportunity.owner_user_id, summary]
    revision = sha256(json.dumps(revision_values, sort_keys=True, default=str).encode()).hexdigest()
    return {"hasSolution": bool(source[0]), "name": solution.get("name") or "", "products": lines, "total": total,
            "totalCost": costs, "projectTotal": project_total, "revision": revision, "specialPricing": summary}, metrics, source


def _in_stage(opportunity):
    return (not opportunity.deleted_at and opportunity.status != views.OPPORTUNITY_STATUS_FAILED
            and views._normalize_opportunity_stage(opportunity.stage) in STAGES)


def _requests_for_actor(actor_id):
    rows = CrmSpecialPriceRequest.objects.all()
    reviewed = views._json_list_intersects_query(rows, "reviewed_by", {actor_id})
    return rows.filter(Q(applicant_id=actor_id) | Q(next_reviewer_id=actor_id, status="pending") | reviewed)


def approval_requests(actor_id):
    if not _employee_queryset().filter(pk=actor_id).exists():
        return CrmSpecialPriceRequest.objects.none()
    return _requests_for_actor(actor_id)


def _related_ids(records, actor_id):
    return {item.pk for item in records if item.applicant_id == actor_id or any(
        row["id"] == actor_id for row in item.reviewers
    )}


def _request_payload(item, actor, admin_editor):
    pending = item.status == "pending"
    return {"id": str(item.pk), "opportunityId": item.opportunity_id, "opportunityName": item.opportunity_name,
            "solutionName": item.solution_name, "applicantId": item.applicant_id, "applicantName": item.applicant_name,
            "createdAt": item.created_at.isoformat(), "finishedAt": item.finished_at.isoformat() if item.finished_at else "",
            "mode": item.mode, "status": item.status, "items": item.items, "note": item.note,
            "reviewers": item.reviewers, "decisions": item.decisions, "withdrawnBy": item.withdrawn_by,
            "canReview": pending and item.next_reviewer_id == actor.pk,
            "canWithdraw": pending and (item.applicant_id == actor.pk or admin_editor)}


def _application_items(data, plan):
    mode = data.get("mode")
    inputs = data.get("items")
    if mode not in ("total", "products") or not isinstance(inputs, list) or not inputs or any(
        not isinstance(row, dict) for row in inputs
    ):
        raise SpecialPriceError("请选择需要申请特价的产品，或填写整单特价")
    if mode == "total":
        if len(inputs) != 1:
            raise SpecialPriceError("请填写一项整单特价")
        lines = [{"id": None, "name": "方案总价", "model": "", "quantity": None, "price": plan["total"]}]
    else:
        products = {line["id"]: line for line in plan["products"] if line["quantity"] > 0 and line["price"] is not None}
        ids = [row.get("id") for row in inputs]
        if any(not isinstance(key, str) or key not in products for key in ids) or len(set(ids)) != len(ids):
            raise SpecialPriceError("所选产品需有有效的数量及报价，且每行只可申请一次")
        lines = [products[key] for key in ids]
    return [{"id": line["id"], "name": line["name"], "model": line["model"], "quantity": line["quantity"],
             "previous": line["price"], "budget": _input_cents(row.get("budget"), f'{line["name"]}预算报价', allow_zero=True),
             "requested": _input_cents(row.get("price"), f'{line["name"]}拟申请特价', allow_zero=mode == "products")}
            for row, line in zip(inputs, lines)]


def _note(value):
    if value is None:
        return ""
    if not isinstance(value, str) or len(value.strip()) > 2000:
        raise SpecialPriceError("说明最多可填写 2000 字")
    return value.strip()


def _new_quote(opportunity, application, prices, plan, metrics, source, now):
    previous = active_quote(opportunity.special_price_quote, opportunity.our_amount)
    previous = previous if previous and previous["source"] == source else {}
    products = dict(previous.get("products", {}))
    summary = previous.get("summary", {})
    total = plan["total"]
    total_adjustment = summary.get("totalAdjustment", 0)
    total_request_id = summary.get("totalRequestId")
    categories = {key: 0 for key in CATEGORY_AMOUNTS.values()}
    if application.mode == "total":
        total = prices[0]
        total_adjustment += total - plan["total"]
        total_request_id = str(application.pk)
    else:
        lines = {line["id"]: line for line in plan["products"]}
        for item, price in zip(application.items, prices):
            key = item["id"]
            delta = price - item["previous"]
            total += delta
            category = CATEGORY_AMOUNTS.get(lines[key]["ownership"])
            if category:
                categories[category] += delta
            products[key] = {"requestId": str(application.pk), "previous": item["previous"], "approved": price,
                             "effectiveAt": now.isoformat()}
    if total <= 0 or total > MAX_CENTS:
        raise SpecialPriceError("调整后方案总价超出有效金额范围")
    if (plan["projectTotal"] or 0) > 0 and total > plan["projectTotal"]:
        raise SpecialPriceError("审批后报价超过项目总金额，请先核对商机的项目预算")
    cost = plan["totalCost"]
    salesquote = _cents(metrics.get("salespersonQuoteTotal"))
    amounts = {"expectedOrderTotal": total / 100,
               "salespersonQuoteTotal": total / 100 if application.mode == "total" or salesquote is None else
                   (salesquote + total - plan["total"]) / 100,
               "grossProfit": None if cost is None else (total - cost) / 100,
               "grossMarginRate": None if cost is None else (total - cost) / total * 100}
    for key, delta in categories.items():
        value = _cents(metrics.get(key))
        amounts[key] = None if value is None else (value + delta) / 100
    return {"source": source, "products": products, "metrics": amounts, "summary": {
        "requestId": str(application.pk), "mode": application.mode, "effectiveAt": now.isoformat(),
        "previousTotal": plan["total"], "total": total, "totalAdjustment": total_adjustment,
        "totalRequestId": total_request_id, "totalCost": cost, "commissionStatus": "pending-rules",
    }}


def _publish(request, opportunity, quote):
    amount = Decimal(quote["summary"]["total"]) / 100
    opportunity.our_amount = amount
    opportunity.special_price_quote = quote
    opportunity.save(update_fields=["our_amount", "special_price_quote", "updated_at"])
    views._sync_customer_derived_metrics({opportunity.customer_id})
    views._record_crm_history(request, CrmHistoryLog.MODULE_OPPORTUNITY, opportunity.pk, opportunity.name,
                              "special-price", f"特价申请已生效：¥{amount:.2f}")
    transaction.on_commit(views._bump_opportunity_list_cache_version)
    transaction.on_commit(views._bump_customer_list_cache_version)


def _submit(opportunity, actor, data, before, can_request):
    if not can_request:
        raise SpecialPriceError("仅可在有编辑权限的方案渗透、标前准备商机中申请特价", 403)
    if before is not None:
        raise SpecialPriceError("该方案已有待审批的特价申请", 409)
    plan, _, _ = _plan(opportunity, *_read_mall(opportunity.pk))
    setting = _settings_payload(CrmSalesOrgSetting.objects.select_for_update().filter(setting_key=SETTINGS_KEY).first())
    if data.get("revision") != plan["revision"] or data.get("flowRevision") != setting["revision"]:
        raise SpecialPriceError("方案或审批流程已变化，请重新打开后提交", 409)
    if not plan["hasSolution"] or plan["total"] is None:
        raise SpecialPriceError("请先完成方案登记和总报价")
    workflow = _workflow(setting["reviewerIds"], actor.pk)
    if not workflow or any(not row["active"] for row in workflow):
        raise SpecialPriceError("请由管理员配置有效的特价审批顺序")
    return CrmSpecialPriceRequest.objects.create(
        opportunity=opportunity, opportunity_name=opportunity.name, applicant_id=actor.pk,
        applicant_name=actor.name, next_reviewer_id=workflow[0]["id"], reviewers=workflow,
        items=_application_items(data, plan), mode=data["mode"], plan_revision=plan["revision"],
        solution_name=plan["name"], note=_note(data.get("note")),
    )


def _decision(request, operation, opportunity, actor, data, pending, admin_editor):
    if pending is None or data.get("requestId") != str(pending.pk) or type(data.get("step")) is not int or data["step"] != len(pending.decisions):
        raise SpecialPriceError("申请状态已变化，请重新打开后操作", 409)
    now = timezone.now()
    if operation == "withdraw":
        if actor.pk != pending.applicant_id and not admin_editor:
            raise SpecialPriceError("当前账号无权撤回申请", 403)
        pending.status = "withdrawn"
        pending.withdrawn_by = actor.name
    else:
        if pending.next_reviewer_id != actor.pk:
            raise SpecialPriceError("当前审批步骤未指派给此账号", 403)
        outcome = data.get("decision")
        note = _note(data.get("note"))
        if outcome not in ("approve", "reject"):
            raise SpecialPriceError("请选择审批结果")
        decision = {"actor": actor.pk, "name": actor.name, "decision": outcome, "note": note, "time": now.isoformat()}
        if outcome == "reject":
            if not note:
                raise SpecialPriceError("请填写驳回原因")
            pending.status = "rejected"
        else:
            if not _in_stage(opportunity):
                raise SpecialPriceError("商机阶段已变化，请驳回或撤回后重新申请", 409)
            plan, metrics, source = _plan(opportunity, *_read_mall(opportunity.pk))
            if plan["revision"] != pending.plan_revision:
                raise SpecialPriceError("方案报价已变化，请驳回或撤回后重新申请", 409)
            raw_prices = data.get("prices")
            if not isinstance(raw_prices, list) or len(raw_prices) != len(pending.items):
                raise SpecialPriceError("请为全部申请项填写核准价")
            prices = [_input_cents(value, f'{item["name"]}核准价', allow_zero=pending.mode == "products")
                      for value, item in zip(raw_prices, pending.items)]
            quote = _new_quote(opportunity, pending, prices, plan, metrics, source, now)
            decision["prices"] = prices
            if len(pending.decisions) + 1 == len(pending.reviewers):
                _publish(request, opportunity, quote)
                pending.status = "approved"
        pending.decisions.append(decision)
        pending.reviewed_by.append(actor.pk)
    pending.next_reviewer_id = pending.reviewers[len(pending.decisions)]["id"] if pending.status == "pending" else ""
    pending.finished_at = None if pending.status == "pending" else now
    pending.save(update_fields=["status", "next_reviewer_id", "decisions", "reviewed_by", "finished_at", "withdrawn_by"])
    return pending


@csrf_exempt
@require_http_methods(["GET", "POST"])
def special_price_opportunity(request, opportunity_id, operation=""):
    try:
        actor = _actor(request)
        if (request.method == "GET") != (not operation):
            raise SpecialPriceError("无效的特价申请操作", 405)
        if request.method == "POST" and operation not in {"submit", "review", "withdraw"}:
            raise SpecialPriceError("特价申请入口不存在", 404)
        with transaction.atomic():
            rows = CrmOpportunity.objects.filter(pk=opportunity_id)
            opportunity = (rows.select_for_update() if operation else rows).first()
            if opportunity is None:
                raise SpecialPriceError("商机不存在", 404)
            editable = views._can_edit_opportunity(request, opportunity)
            visible = editable or views._filter_opportunity_queryset_for_crm(request, rows).exists()
            context = views._crm_request_context(request)
            can_request = editable and _in_stage(opportunity)
            admin_editor = context["is_admin"] and editable
            history = opportunity.special_price_requests.all()
            pending = history.filter(status="pending").first()
            if not operation:
                history = list(history)
                related = _related_ids(history, actor.pk)
                if not visible and not related:
                    raise SpecialPriceError("商机不存在或无权访问", 404)
                plan = None
                plan_error = ""
                if visible:
                    try:
                        plan = _plan(opportunity, *_read_mall(opportunity_id))[0]
                    except (MallOpportunityAmountError, MallSolutionProductsError):
                        plan_error = "商城方案报价暂不可读取，请稍后重试"
                setting = _settings_payload(CrmSalesOrgSetting.objects.filter(setting_key=SETTINGS_KEY).first() if can_request else None)
                return _response({"actorId": actor.pk, "opportunity": {"id": opportunity.pk, "name": opportunity.name,
                                      "stage": opportunity.stage}, "plan": plan, "planError": plan_error, "canRequest": can_request,
                                  "flowRevision": setting["revision"], "workflow": _workflow(setting["reviewerIds"], actor.pk),
                                  "requests": [_request_payload(item, actor, admin_editor) for item in history
                                               if editable or item.pk in related]})
            data = views._body(request)
            if operation == "submit":
                item = _submit(opportunity, actor, data, pending, can_request)
            else:
                if not visible and (pending is None or not _related_ids([pending], actor.pk)):
                    raise SpecialPriceError("商机不存在或无权访问", 404)
                item = _decision(request, operation, opportunity, actor, data, pending, admin_editor)
            return _response({"actorId": actor.pk, "request": _request_payload(item, actor, admin_editor),
                              "item": views.serialize_opportunity(opportunity, request)
                              if item.status == "approved" and visible else None})
    except SpecialPriceError as exc:
        return JsonResponse({"error": str(exc)}, status=exc.status)
    except (MallOpportunityAmountError, MallSolutionProductsError):
        return JsonResponse({"error": "商城方案报价暂不可读取，请稍后重试"}, status=502)
