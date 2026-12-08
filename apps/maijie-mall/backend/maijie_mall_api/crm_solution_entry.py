"""User-triggered, idempotent solution entry from a CRM opportunity."""

from urllib.parse import quote

from django.core.cache import cache
from django.db import connection, transaction
from django.db.models import Q

from .api_utils import ApiError, api_view, audit, clean_text, method, ok, require_permission
from .crm_source import (
    CrmPermissionDenied, CrmSourceError, _bulk_sync_crm_opportunities,
    _CRM_SYNC_LOCAL_LOCK, _CRM_SYNC_LOCK_ID, _crm_sync_cache_key,
    _crm_sync_interval, _request_payload,
)
from .models import Opportunity, Solution
from .views_internal import _crm_primary_opportunity, _crm_project_detail_url
from .views_sales import _crm_solution_opportunity, _opportunity_snapshot


def _remember_verified_opportunity(request, opportunity_id):
    # A single-object authorization must not mark a complete list as fresh.
    key = _crm_sync_cache_key(request)
    interval = _crm_sync_interval()
    if key and interval > 0:
        ids = cache.get(key)
        ids = ids if isinstance(ids, list) else []
        cache.set(key, list(dict.fromkeys([*ids, opportunity_id])), timeout=max(interval * 2, interval + 60))


@api_view
def crm_open_solution(request, source_opportunity_id):
    method(request, "POST")
    user = require_permission(request, "solution.edit")
    source_id = clean_text(source_opportunity_id, 64)
    if not source_id:
        raise ApiError("CRM 商机编号不能为空", 422, "VALIDATION_ERROR")
    # Use the caller's effective identity, including proxy identity, to check
    # this exact CRM object. Never trust source fields supplied by the browser.
    try:
        payload = _request_payload(request, f"opportunities/{quote(source_id, safe='')}")
    except CrmPermissionDenied as exc:
        raise ApiError(str(exc), 403, "FORBIDDEN") from exc
    except CrmSourceError as exc:
        raise ApiError(str(exc), 502, "CRM_SOURCE_UNAVAILABLE") from exc
    row = payload.get("item")
    if not isinstance(row, dict) or str(row.get("id") or "").strip() != source_id:
        raise ApiError("CRM 商机详情数据不正确", 502, "CRM_SOURCE_UNAVAILABLE")

    # Share the normal CRM sync lock, including its cross-worker PostgreSQL
    # advisory lock, so sync and concurrent clicks cannot create duplicates.
    with _CRM_SYNC_LOCAL_LOCK, transaction.atomic():
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [_CRM_SYNC_LOCK_ID])
        candidates = list(Opportunity.objects.filter(
            Q(source_opportunity_id=source_id) | Q(linked_crm_opportunity_id=source_id),
            is_deleted=False,
        ))
        opportunity = _crm_primary_opportunity(source_id, candidates) or _crm_solution_opportunity(source_id)
        if opportunity is None:
            synced_ids = _bulk_sync_crm_opportunities([row], user)
            opportunity = Opportunity.objects.filter(pk__in=synced_ids, is_deleted=False).first()
        if opportunity is None:
            raise ApiError("商城项目创建失败，请重试", 409, "PROJECT_CREATE_FAILED")
        opportunity = Opportunity.objects.select_for_update().get(pk=opportunity.pk)
        solutions = Solution.objects.filter(opportunity=opportunity, is_deleted=False)
        solution = solutions.filter(review_status="approved").order_by("-is_current", "-version_no", "-id").first()
        created = False
        if solution is None:
            if opportunity.is_history or row.get("status") in {"失败/放弃", "failed"}:
                raise ApiError("历史商机不支持新建方案", 409, "HISTORY_OPPORTUNITY")
            saved_repositories = Solution.objects.filter(is_deleted=False, version_no__gt=0).values("repository_id")
            solution = solutions.filter(created_by=user, version_no=0).exclude(
                repository_id__in=saved_repositories,
            ).order_by("-updated_at", "-id").first()
            if solution is None:
                solution = Solution.objects.create(
                    opportunity=opportunity, name="新方案", created_by=user,
                    version_no=0, review_status="draft",
                    opportunity_snapshot=_opportunity_snapshot(opportunity),
                )
                created = True
                audit(request, object_type="solution", object_id=solution.id, action="create",
                      after={"id": solution.id, "opportunity_id": opportunity.id, "source_opportunity_id": source_id},
                      summary="从 CRM 创建方案")
        transaction.on_commit(lambda: _remember_verified_opportunity(request, opportunity.id))
        result = {"projectDetailUrl": _crm_project_detail_url(opportunity.id, solution),
                  "opportunityId": opportunity.id, "solutionId": solution.id, "created": created}
    return ok(result, "方案已创建" if created else "打开已有方案", 201 if created else 200)
