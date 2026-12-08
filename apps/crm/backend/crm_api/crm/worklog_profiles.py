"""Customer evaluations and consultation links created from work logs."""
import json
import uuid

from django.db import transaction
from django.db.models import Max
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..models import CrmCustomer, CrmHistoryLog, CrmQuestionAnswer, CrmWorkLog, CrmWorkLogCompanyRating, CrmWorkLogConsultation
from . import worklogs as logs

ORG_QUESTIONS = {
    "businessCapability": "业务能力情况", "leadingSalesperson": "谁的业务做得最好？",
    "productDecisionMaker": "项目选用哪家公司的产品，谁说了算？",
    "purchaseDecisionMaker": "采购谁说了算？", "bossInfluence": "老板是否强势？",
}

COMPANY_STAR_CLASSIFICATIONS = {
    0: "", 1: "初步合作", 2: "稳定合作", 3: "重点客户", 4: "核心客户", 5: "战略客户",
}
LEGACY_STAR_CLASSIFICATIONS = {1: {"偶尔合作"}, 2: {"行业活跃"}, 3: {"核心客户", "重要客户"}}


def normalize_profile(value, *, require_completeness=True):
    if not isinstance(value, dict) or len(json.dumps(value).encode()) > 200000:
        raise ValueError("公司评级内容格式错误或过大")

    def fields(source, keys):
        if not isinstance(source, dict):
            raise ValueError("公司评级字段格式错误")
        return {key: logs._text(source.get(key), key, 10000) for key in keys}

    level = value.get("level", 0)
    if type(level) is not int or level not in COMPANY_STAR_CLASSIFICATIONS:
        raise ValueError("请选择有效的公司星级")
    result = {"level": level, "summary": logs._text(value.get("summary"), "综合评价", 20000)}
    classification = logs._text(value.get("classification"), "客户定位", 100)
    canonical = COMPANY_STAR_CLASSIFICATIONS[level]
    # Existing logs/mobile clients may still submit the original three-star labels.
    # Preserve those values on save without rewriting historical ratings in bulk.
    if classification and classification not in {canonical, *LEGACY_STAR_CLASSIFICATIONS.get(level, set())}:
        raise ValueError("公司星级与客户定位不匹配")
    result["classification"] = classification or canonical
    result["strength"] = fields(value.get("strength", {}), ["headcount", "orgCompleteness", "officeEnvironment", "buildingQuality", "registeredCapital", "atmosphere", *ORG_QUESTIONS, "orgNotes", "strengthNotes"])
    if require_completeness:
        for key, label in ORG_QUESTIONS.items():
            if not result["strength"][key]:
                raise ValueError(f"请填写{label}")
    for key in ("headcount", "registeredCapital"):
        raw = result["strength"][key]
        if raw:
            from decimal import Decimal, InvalidOperation
            try:
                number = Decimal(raw)
                if not number.is_finite() or number < 0 or (key == "headcount" and number != int(number)):
                    raise ValueError("人员数量、注册资金须填写有效的非负数")
            except InvalidOperation as exc:
                raise ValueError("人员数量、注册资金格式错误") from exc
    result["association"] = fields(value.get("association", {}), ["level", "notes"])
    result["scope"] = fields(value.get("scope", {}), ["coverage", "areas", "focus"])
    for key, keys in {
        "projects": ["year", "projectName", "endUser", "equipment", "amount", "relevance"],
        "customers": ["userName", "department", "contact", "role", "strength", "note"],
        "products": ["name", "status", "reason", "localCompetitor", "competitorDetails"],
    }.items():
        rows = value.get(key, [])
        if not isinstance(rows, list) or len(rows) > 100:
            raise ValueError("每项最多100条记录")
        result[key] = [fields(row, keys) for row in rows]
    for product in result["products"]:
        if product["status"] not in {"unknown", "can", "cannot"}:
            raise ValueError("合作意愿无效")
        if require_completeness and product["status"] == "cannot" and not all(product[k] for k in ("reason", "localCompetitor", "competitorDetails")):
            raise ValueError(f"{product['name']}不能合作时，请填写原因、竞品品牌及竞品信息数据")
    return result


def rating_data(row):
    return {"profile": row.profile if row else {}, "revision": str(row.revision) if row else "0",
            "updatedAt": logs._iso_datetime(row.updated_at) if row else ""}


@csrf_exempt
@require_http_methods(["GET", "POST"])
def customer_company_rating(request, customer_id):
    from . import views
    from .customer_portraits import _customer

    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    customer = _customer(request, customer_id)
    if customer is None:
        return JsonResponse({"error": "客户不存在或无权查看"}, status=404)
    if request.method == "GET":
        row = CrmWorkLogCompanyRating.objects.filter(customer=customer).first()
        return JsonResponse({**rating_data(row), "canEdit": views._can_edit_customer(request, customer)})
    denied = views._ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    try:
        payload = json.loads(request.body or b"{}")
        if not isinstance(payload, dict):
            raise ValueError("请求格式错误")
        profile = normalize_profile(payload.get("profile"), require_completeness=False)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, logs.WorkLogPayloadError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    with transaction.atomic():
        customer = _customer(request, customer_id, for_update=True)
        if customer is None or not views._can_edit_customer(request, customer):
            return JsonResponse({"error": "无权修改此客户的公司评级"}, status=403)
        row = CrmWorkLogCompanyRating.objects.select_for_update().filter(customer=customer).first()
        revision = str(row.revision) if row else "0"
        if str(payload.get("revision", "")) != revision:
            return JsonResponse({"error": "该客户评价已更新，请刷新后编辑", "revision": revision}, status=409)
        previous = row.profile if row else {}
        if row is None:
            row = CrmWorkLogCompanyRating.objects.create(
                customer=customer, profile=profile, revision=1, updated_by=logs._request_actor_user_id(request),
            )
        else:
            row.profile = profile
            row.revision += 1
            row.updated_by = logs._request_actor_user_id(request)
            row.save(update_fields=["profile", "revision", "updated_by", "updated_at"])
        views._record_crm_history(
            request, CrmHistoryLog.MODULE_CUSTOMER, customer.pk, customer.name,
            "客户公司评级", json.dumps({"before": previous, "after": profile}, ensure_ascii=False),
        )
    return JsonResponse({**rating_data(row), "canEdit": True})


@csrf_exempt
@require_http_methods(["GET", "POST"])
def company_rating(request, employee_user_id, work_date):
    from .views import _can_edit_customer, _record_crm_history, _filter_customer_management_queryset_for_crm
    try:
        day = logs._parse_work_date(work_date)
        data = json.loads(request.body) if request.method == "POST" else request.GET
        if not isinstance(data, (dict, type(request.GET))):
            raise ValueError("请求格式错误")
        customer_id = str(data.get("customerId") or "").strip()
    except (ValueError, TypeError) as exc:
        return logs._json_response_error(str(exc))
    log = CrmWorkLog.objects.filter(employee_user_id=employee_user_id, work_date=day).first()
    if not (logs._can_view_work_log(request, log) if log else logs._can_view_employee_work_logs(request, employee_user_id)):
        return logs._json_response_error("无权查看此日志", 403)
    # A global visit reference grants no access to the customer's private rating.
    customer = _filter_customer_management_queryset_for_crm(
        request, CrmCustomer.objects.filter(pk=customer_id, deleted_at__isnull=True),
    ).first()
    if customer is None:
        return logs._json_response_error("客户不存在或无权查看", 404)
    can_edit = logs._owner_can_write(request, employee_user_id) and _can_edit_customer(request, customer)
    if request.method == "GET":
        return JsonResponse({**rating_data(CrmWorkLogCompanyRating.objects.filter(customer=customer).first()), "canEdit": can_edit})
    if not can_edit:
        return logs._json_response_error("无权修改此客户的公司评级", 403)
    try:
        profile = normalize_profile(data.get("profile"))
    except (ValueError, logs.WorkLogPayloadError) as exc:
        return logs._json_response_error(str(exc))
    with transaction.atomic():
        customer = CrmCustomer.objects.select_for_update().get(pk=customer.pk)
        if not _can_edit_customer(request, customer):
            return logs._json_response_error("客户权限已变化，请刷新", 403)
        row = CrmWorkLogCompanyRating.objects.filter(customer=customer).first()
        if str(data.get("revision", "")) != (str(row.revision) if row else "0"):
            return logs._json_response_error("该客户评价已更新，请重新打开后编辑", 409, "REVISION_CONFLICT")
        before = row.profile if row else {}
        row, _ = CrmWorkLogCompanyRating.objects.update_or_create(customer=customer, defaults={
            "profile": profile, "revision": row.revision + 1 if row else 1, "updated_by": logs._request_actor_user_id(request),
        })
        _record_crm_history(request, CrmHistoryLog.MODULE_CUSTOMER, customer.pk, customer.name, "日志公司评级",
                            json.dumps({"before": before, "after": profile}, ensure_ascii=False))
    return JsonResponse({**rating_data(row), "canEdit": True})


@csrf_exempt
@require_http_methods(["GET", "POST"])
def consultations(request, employee_user_id, work_date):
    try:
        day = logs._parse_work_date(work_date)
    except logs.WorkLogPayloadError as exc:
        return logs._json_response_error(str(exc))
    log = CrmWorkLog.objects.filter(employee_user_id=employee_user_id, work_date=day).first()
    if not log:
        if request.method == "GET" and logs._can_view_employee_work_logs(request, employee_user_id):
            return JsonResponse({"items": []})
        return logs._json_response_error("请先保存日志", 404)
    if not logs._can_view_work_log(request, log):
        return logs._json_response_error("无权查看日志咨询", 403)
    if request.method == "POST":
        if not logs._owner_can_write(request, employee_user_id):
            return logs._json_response_error("无权编辑日志咨询", 403)
        try:
            data = json.loads(request.body)
            consultation_id = uuid.UUID(str(data.get("id")))
            content = logs._text(data.get("text"), "咨询问题", 10000)
            if not content:
                raise ValueError("请填写咨询问题")
        except (ValueError, TypeError, AttributeError, logs.WorkLogPayloadError) as exc:
            return logs._json_response_error(str(exc))
        with transaction.atomic():
            CrmWorkLog.objects.select_for_update().get(pk=log.pk)
            existing = CrmWorkLogConsultation.objects.filter(pk=consultation_id).first()
            if existing and (existing.work_log_id != log.pk or existing.text != content):
                return logs._json_response_error("咨询记录已变化，请刷新后重试", 409)
            if not existing and log.consultations.count() >= 100:
                return logs._json_response_error("一天最多100条咨询")
            row = existing or CrmWorkLogConsultation.objects.create(id=consultation_id, work_log=log, text=content,
                                                                    created_by=logs._request_actor_user_id(request))
            if data.get("publish") is True and not row.question_id:
                from .views import _actor_profile, _record_crm_history
                actor_id, actor_name = _actor_profile(request)
                question = CrmQuestionAnswer.objects.create(question=content[:500], description=content,
                    created_by=actor_id, updated_by=actor_id, created_by_name=actor_name, updated_by_name=actor_name,
                    sort_order=(CrmQuestionAnswer.objects.aggregate(value=Max("sort_order"))["value"] or 0) + 1)
                row.question = question
                row.save(update_fields=["question"])
                _record_crm_history(request, "question_answer", str(question.pk), question.question[:255], "新增", "从工作日志提交咨询")
    items = []
    for row in log.consultations.select_related("question"):
        question = row.question
        status = "已保存，待咨询"
        if question:
            status = "问题已删除" if question.is_deleted else "已接受 · 已归档" if question.satisfaction == "satisfied" else "新答复 · 待确认" if question.answered_at else "等待回答"
        items.append({"id": str(row.pk), "text": row.text, "questionId": str(row.question_id or ""), "status": status,
                      "createdAt": logs._iso_datetime(row.created_at)})
    return JsonResponse({"items": items})
