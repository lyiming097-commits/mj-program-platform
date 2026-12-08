"""CRM legal identities, backed by Auth's documented business-registry API."""
import json
import os
import uuid

import requests
from django.core import signing
from django.db import IntegrityError
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ..auth.http import extract_request_auth_token
from ..models import CrmCustomer, CrmCustomerRegistryProfile

SALT = "crm.customer-registry.selection.v1"
CODE_ALPHABET = "0123456789ABCDEFGHJKLMNPQRTUWXY"
CODE_WEIGHTS = (1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28)


class RegistryError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def valid_credit_no(value):
    return (len(value) == 18 and all(c in CODE_ALPHABET for c in value)
            and CODE_ALPHABET[(31 - sum(CODE_ALPHABET.index(c) * w for c, w in zip(value[:17], CODE_WEIGHTS)) % 31) % 31] == value[-1])


def _identity(request):
    return {"userId": str(getattr(request, "auth_user_id", "") or ""),
            "actorUserId": str(getattr(request, "auth_actor_user_id", "") or getattr(request, "auth_user_id", "") or "")}


def registry_post(request, operation, payload):
    secret = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()
    token = extract_request_auth_token(request)
    if not token:
        raise RegistryError("登录已失效，请重新登录", 401)
    if not secret:
        raise RegistryError("工商查询服务未配置", 503)
    base = os.getenv("AUTH_BUSINESS_REGISTRY_INTERNAL_URL", "http://auth-backend:8000/api/internal/business-registry").rstrip("/")
    try:
        response = requests.post(base + "/" + operation, json={**payload, "token": token}, headers={
            "X-Internal-Service": os.getenv("SERVICE_NAME", "crm-backend"),
            "X-Internal-Auth-Secret": secret, "X-Request-Id": uuid.uuid4().hex,
        }, timeout=(5, 40), allow_redirects=False)
        data = response.json()
    except (requests.RequestException, ValueError):
        raise RegistryError("工商查询暂未返回，请使用“查看查询结果”检查原查询", 503) from None
    if not isinstance(data, dict) or response.status_code not in (200, 202) or not data.get("ok"):
        status = response.status_code if response.status_code in (400, 401, 403, 404, 409) else 503
        messages = {401:"登录已失效，请重新登录", 403:"当前身份或服务无工商查询权限", 404:"未找到本次查询，请使用原条件重试", 409:"查询编号与条件不一致，请重新查询"}
        raise RegistryError(messages.get(status, "工商查询服务暂不可用"), status)
    if data.get("status") not in ("succeeded", "empty", "running", "failed"):
        raise RegistryError("工商查询返回格式不正确", 503)
    return data


@csrf_exempt
@require_POST
def customer_registry_query(request, operation):
    from . import views
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = views._ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    context = views._crm_request_context(request)
    if context["permission"] == views.CRM_PERMISSION_ATTENDANCE and not context["is_admin"]:
        return JsonResponse({"error": "当前角色无客户维护权限"}, status=403)
    try:
        data = json.loads(request.body or b"{}")
        if not isinstance(data, dict):
            raise RegistryError("请求格式不正确")
        customer_id = str(data.get("customerId") or "").strip()
        if customer_id:
            customer = views._filter_customer_management_queryset_for_crm(request, CrmCustomer.objects.filter(pk=customer_id, deleted_at__isnull=True)).first()
            if customer is None or not views._can_edit_customer(request, customer):
                raise RegistryError("无权为该客户查询工商信息", 403)
            if operation == "search" and customer.business_info_locked:
                from .customer_business_lock import BusinessInfoLockedError
                raise BusinessInfoLockedError()
        query_id = str(uuid.UUID(str(data.get("queryRequestId") or "")))
        payload = {"queryRequestId": query_id}
        if operation == "search":
            keyword = str(data.get("keyword") or "").strip()
            page = data.get("pageNum", 1)
            if not keyword or len(keyword) > 200 or type(page) is not int or not 1 <= page <= 100:
                raise RegistryError("请输入有效查询词和页码")
            payload.update(keyword=keyword, pageNum=page, pageSize=20)
        result = registry_post(request, "search" if operation == "search" else "queries/get", payload)
        companies = []
        if result["status"] == "succeeded":
            for row in result.get("companies", []):
                name, code = str(row.get("companyName") or "").strip(), str(row.get("creditNo") or "").strip().upper()
                if not name or len(name) > 255:
                    continue
                # Masked/absent/invalid codes are not reliable identities.
                code = code if valid_credit_no(code) else ""
                company = {"name": name, "creditNo": code, "verificationStatus": "verified" if code else "unverified"}
                company["selectionToken"] = signing.dumps({**_identity(request), "name":name, "creditNo":code, "queryRequestId":query_id}, salt=SALT, compress=True)
                companies.append(company)
        return JsonResponse({"status":result["status"], "queryRequestId":query_id, "keyword":result.get("keyword", ""),
                             "pageNum":result.get("pageNum", 1), "companies":companies,
                             "hasMore":bool(result.get("hasMore")), "nextPageNum":result.get("nextPageNum"),
                             "message": "工商查询失败，请重新查询" if result["status"] == "failed" else ""}, status=202 if result["status"] == "running" else 200)
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        return JsonResponse({"error":str(exc) if isinstance(exc, RegistryError) else "请求格式或查询编号不正确"}, status=getattr(exc, "status", 400))


def serialize_profile(customer):
    profile = CrmCustomerRegistryProfile.objects.filter(customer=customer).first()
    if profile is None:
        return None
    return {"source":profile.source, "creditNo":profile.credit_no,
            "verificationStatus":profile.verification_status, "revision":profile.revision,
            "verifiedAt":profile.verified_at.isoformat() if profile.verified_at else ""}


def save_profile(customer, data, request, *, previous_name=None):
    """Validate the canonical name and identity in the customer transaction."""
    if customer.business_info_locked:
        from .customer_business_lock import assert_business_info_unchanged
        assert_business_info_unchanged(customer, data, previous_name=previous_name)
        return
    required = data.get("registryProfileRequired") is True
    raw = data.get("registryProfile")
    existing = CrmCustomerRegistryProfile.objects.select_for_update().filter(customer=customer).first()
    if raw is None:
        if required:
            raise RegistryError("请填写客户类型和客户名称")
        if previous_name is None or previous_name == customer.name or existing is None:
            return
        # Alternative editors may rename manual customers, but cannot bypass
        # registry selection by leaving identity metadata out of the request.
        raw = {"source": existing.source, "creditNo": existing.credit_no, "revision": existing.revision}
    if not isinstance(raw, dict):
        raise RegistryError("客户规范信息格式不正确")
    revision = existing.revision if existing else 0
    if raw.get("revision", 0) != revision:
        raise RegistryError("客户规范信息已更新，请刷新后再编辑", 409)
    source = raw.get("source") if required else raw.get("source", "registry")
    name = str(customer.name or "").strip()
    code = str(raw.get("creditNo") or "").strip().upper()
    if source not in ("registry", "manual"):
        raise RegistryError("请选择客户类型")
    if required and not name:
        raise RegistryError("请填写客户名称")
    if len(name) > 255:
        raise RegistryError("客户名称不能超过255个字")
    # Saving a manual customer's draft is independent of credit-code checking.
    # Keep the existing field capacity, but allow short/malformed/checksum-invalid
    # codes to be stored as unverified. Registry selections still require proof.
    if len(code) > CrmCustomerRegistryProfile._meta.get_field("credit_no").max_length:
        raise RegistryError("统一社会信用代码最多支持18个字符")
    if raw.get("manualVerified") is True:
        raise RegistryError("不支持人工核验客户")
    if existing and (source, name, code) == (existing.source, previous_name, existing.credit_no):
        return
    query_id, status = "", "unverified"
    if source == "registry" and (name or code):
        try:
            choice = signing.loads(str(raw.get("selectionToken") or ""), salt=SALT, max_age=24 * 3600)
        except signing.BadSignature:
            raise RegistryError("请查询并选择工商客户，选择已过期时需重新查询") from None
        if any(choice.get(k) != v for k, v in {**_identity(request), "name":name, "creditNo":code}.items()):
            raise RegistryError("所选企业信息已变化，请重新选择工商客户")
        query_id = choice["queryRequestId"]
        status = "verified" if valid_credit_no(code) else "unverified"
    if code and CrmCustomerRegistryProfile.objects.filter(credit_no=code, customer__deleted_at__isnull=True).exclude(customer=customer).exists():
        raise RegistryError("该统一社会信用代码已有客户，请联系负责人使用已有客户", 409)
    profile = existing or CrmCustomerRegistryProfile(customer=customer)
    profile.source, profile.credit_no = source, code
    profile.verification_status, profile.query_request_id = status, query_id
    profile.verified_at = timezone.now() if status == "verified" else None
    profile.updated_by = _identity(request)["userId"]
    profile.revision = revision + 1
    try:
        profile.save()
    except IntegrityError:
        raise RegistryError("该统一社会信用代码已有记录，请联系管理员核实", 409) from None
    from . import views
    views._record_crm_history(request, "customer", customer.pk, customer.name, "update",
                              f"更新客户规范信息\n【客户类型】{'工商客户' if source == 'registry' else '自拟客户'}\n【客户名称】{name or '未填写'}\n【统一社会信用代码】{code or '未填写'}\n【核验状态】{'已核验客户' if status == 'verified' else '未核验客户'}")
