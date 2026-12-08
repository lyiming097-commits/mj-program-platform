"""Customer-file portrait, deliberately separate from work-log registrations."""

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from django.core.files.storage import default_storage
from django.db import transaction
from django.http import FileResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..models import CrmCustomer, CrmCustomerPortrait, CrmCustomerPortraitAttachment
from .customer_aliases import resolve_customer_id


PORTRAIT_LISTS = {
    "currentYearProjects": 200,
    "historicalRelatedProjects": 200,
    "dealerUserRelations": 500,
    "cooperationProducts": 100,
    "customDimensions": 100,
}
PORTRAIT_SCALARS = ("salesRating", "nextReviewDate", "ratingReason")
MAX_FILE_SIZE = 20 * 1024 * 1024
RATING_TIME_ZONE = ZoneInfo("Asia/Shanghai")


def _rating_values(portrait):
    scores = portrait.get("ratingScores") if isinstance(portrait.get("ratingScores"), dict) else {}
    dimensions = portrait.get("customDimensions") if isinstance(portrait.get("customDimensions"), list) else []
    custom = sorted(
        (str(row.get("id") or f"custom-{index}"), str(row.get("rating") or ""))
        for index, row in enumerate(dimensions) if isinstance(row, dict) and row.get("rating")
    )
    return (
        str(portrait.get("salesRating") or ""),
        sorted((key, str(value)) for key, value in scores.items() if key not in ("reasons", "ratedAt") and value),
        custom,
    )


def _customer(request, customer_id, *, for_update=False):
    from . import views

    query = views._filter_customer_management_queryset_for_crm(
        request, CrmCustomer.objects.filter(pk=resolve_customer_id(customer_id), deleted_at__isnull=True)
    )
    if for_update:
        query = CrmCustomer.objects.select_for_update().filter(pk__in=query.values("pk"))
    return query.first()


def _normalize_portrait(value):
    if not isinstance(value, dict):
        raise ValueError("客户画像格式错误")
    if len(json.dumps(value, ensure_ascii=False).encode("utf-8")) > 250_000:
        raise ValueError("客户画像内容过大")
    result = {}
    for key, limit in PORTRAIT_LISTS.items():
        rows = value.get(key, [])
        if not isinstance(rows, list) or len(rows) > limit or any(not isinstance(row, dict) for row in rows):
            raise ValueError(f"{key}格式错误或条数过多")
        result[key] = rows
    for key in PORTRAIT_SCALARS:
        field = value.get(key, "")
        if field is not None and not isinstance(field, str):
            raise ValueError(f"{key}格式错误")
        result[key] = str(field or "")[:20_000]
    scores = value.get("ratingScores", {})
    if not isinstance(scores, dict):
        raise ValueError("评级明细格式错误")
    result["ratingScores"] = scores
    product_keys = [row.get("slotKey") for row in result["cooperationProducts"]]
    if (any(not isinstance(key, str) or not key.strip() or len(key) > 128 for key in product_keys)
            or len(set(product_keys)) != len(product_keys)):
        raise ValueError("合作产品标识不能为空或重复")
    return result


def _serialize(row):
    return {
        "portrait": row.data if row and isinstance(row.data, dict) else {},
        "revision": str(row.revision) if row else "0",
        "attachments": [
            {"id": str(attachment.attachment_id), "productKey": attachment.product_key,
             "name": attachment.name, "size": attachment.size}
            for attachment in row.attachments.all()
        ] if row else [],
    }


@csrf_exempt
@require_http_methods(["GET", "POST"])
def customer_portrait(request, customer_id):
    from . import views

    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    customer = _customer(request, customer_id)
    if customer is None:
        return JsonResponse({"error": "客户不存在或无权查看"}, status=404)
    if request.method == "GET":
        row = CrmCustomerPortrait.objects.filter(customer=customer).prefetch_related("attachments").first()
        return JsonResponse({**_serialize(row), "canEdit": views._can_edit_customer(request, customer)})
    denied = views._ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    try:
        payload = json.loads(request.body or b"{}")
        if not isinstance(payload, dict):
            raise ValueError("请求格式错误")
        portrait = _normalize_portrait(payload.get("portrait"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
        return JsonResponse({"error": str(error)}, status=400)
    with transaction.atomic():
        customer = _customer(request, customer_id, for_update=True)
        if customer is None or not views._can_edit_customer(request, customer):
            return JsonResponse({"error": "无权修改此客户画像"}, status=403)
        row = CrmCustomerPortrait.objects.select_for_update().filter(customer=customer).first()
        revision = str(row.revision) if row else "0"
        if str(payload.get("revision", "")) != revision:
            return JsonResponse({"error": "客户画像已被更新，请刷新后重试", "revision": revision}, status=409)
        previous = row.data if row and isinstance(row.data, dict) else {}
        previous_scores = previous.get("ratingScores") if isinstance(previous.get("ratingScores"), dict) else {}
        portrait["ratingScores"]["ratedAt"] = (
            datetime.now(RATING_TIME_ZONE).isoformat(timespec="seconds")
            if _rating_values(portrait) != _rating_values(previous)
            else str(previous_scores.get("ratedAt") or "")
        )
        if row:
            attached_keys = set(row.attachments.values_list("product_key", flat=True))
            current_keys = {product["slotKey"] for product in portrait["cooperationProducts"]}
            if attached_keys - current_keys:
                return JsonResponse({"error": "有附件的合作产品不能从画像中移除"}, status=400)
        if row is None:
            row = CrmCustomerPortrait.objects.create(customer=customer, data=portrait, updated_by=views._actor(request))
        else:
            row.data = portrait
            row.revision += 1
            row.updated_by = views._actor(request)
            row.save(update_fields=["data", "revision", "updated_by", "updated_at"])
        views._record_crm_history(
            request, views.CrmHistoryLog.MODULE_CUSTOMER, customer.customer_id, customer.name,
            "update", f"编辑客户「{customer.name}」画像",
        )
        return JsonResponse({**_serialize(row), "canEdit": True})


@csrf_exempt
@require_http_methods(["POST", "GET", "DELETE"])
def customer_portrait_attachment(request, customer_id, attachment_id=None):
    from . import views

    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    customer = _customer(request, customer_id)
    if customer is None:
        return JsonResponse({"error": "客户不存在或无权查看"}, status=404)
    row = CrmCustomerPortrait.objects.filter(customer=customer).first()
    if request.method == "GET":
        attachment = CrmCustomerPortraitAttachment.objects.filter(portrait=row, attachment_id=attachment_id).first()
        if attachment is None:
            return JsonResponse({"error": "附件不存在"}, status=404)
        response = FileResponse(attachment.file.open("rb"), as_attachment=True, filename=attachment.name)
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
    denied = views._ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    if request.method == "DELETE":
        try:
            payload = json.loads(request.body or b"{}")
            if not isinstance(payload, dict):
                raise ValueError("请求格式错误")
            expected_revision = str(payload.get("revision", ""))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
            return JsonResponse({"error": str(error)}, status=400)
        file = None
        product_key = ""
    else:
        expected_revision = str(request.POST.get("revision", ""))
        file = request.FILES.get("file")
        product_key = str(request.POST.get("productKey") or "").strip()
        if not product_key or len(product_key) > 128:
            return JsonResponse({"error": "请先选择合作产品"}, status=400)
        if file is None or file.size > MAX_FILE_SIZE:
            return JsonResponse({"error": "请选择不超过20MB的附件"}, status=400)
    written_path = ""
    try:
        with transaction.atomic():
            customer = _customer(request, customer_id, for_update=True)
            if customer is None or not views._can_edit_customer(request, customer):
                return JsonResponse({"error": "无权修改此客户画像"}, status=403)
            row = CrmCustomerPortrait.objects.select_for_update().filter(customer=customer).first()
            if row is None:
                return JsonResponse({"error": "请先保存客户画像"}, status=400)
            if expected_revision != str(row.revision):
                return JsonResponse({"error": "客户画像已被更新，请刷新后重试", "revision": str(row.revision)}, status=409)
            if request.method == "DELETE":
                attachment = CrmCustomerPortraitAttachment.objects.filter(portrait=row, attachment_id=attachment_id).first()
                if attachment is None:
                    return JsonResponse({"error": "附件不存在"}, status=404)
                path, name = attachment.file.name, attachment.name
                attachment.delete()
                transaction.on_commit(lambda: default_storage.delete(path))
                summary = f"删除客户「{customer.name}」画像附件「{name}」"
                result = {"ok": True}
            else:
                if not any(str(product.get("slotKey") or "") == product_key for product in row.data.get("cooperationProducts", []) if isinstance(product, dict)):
                    return JsonResponse({"error": "合作产品已变化，请刷新后重试"}, status=409)
                name = Path(file.name).name[:255] or "附件"
                attachment = CrmCustomerPortraitAttachment(
                    portrait=row, product_key=product_key, name=name, size=file.size,
                    content_type=str(file.content_type or "")[:128], uploaded_by=views._actor(request),
                )
                attachment.file.save(name, file, save=False)
                written_path = attachment.file.name
                attachment.save()
                summary = f"上传客户「{customer.name}」画像附件「{name}」"
                result = {"item": {"id": str(attachment.attachment_id), "productKey": product_key, "name": name, "size": file.size}}
            row.revision += 1
            row.updated_by = views._actor(request)
            row.save(update_fields=["revision", "updated_by", "updated_at"])
            views._record_crm_history(request, views.CrmHistoryLog.MODULE_CUSTOMER, customer.customer_id, customer.name, "update", summary)
            result["revision"] = str(row.revision)
    except Exception:
        if written_path:
            default_storage.delete(written_path)
        raise
    return JsonResponse(result, status=200 if request.method == "DELETE" else 201)
