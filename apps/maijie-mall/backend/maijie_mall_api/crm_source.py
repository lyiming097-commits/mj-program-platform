from __future__ import annotations

import json
from hashlib import sha1
import socket
import urllib.error
import urllib.parse
import urllib.request
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import logging
from threading import Lock, Thread
from types import SimpleNamespace

from django.conf import settings
from django.core.cache import cache
from django.db import close_old_connections, connection, transaction
from django.utils import timezone

from .api_utils import date_or_none
from .models import AppUser, Opportunity
from .opportunity_matching import suppressible_legacy_crm_source_ids


class CrmSourceError(RuntimeError):
    pass


class CrmPermissionDenied(CrmSourceError):
    pass


_EMPTY_SOURCE_VALUES = {"", "-", "--", "无", "暂无", "未知", "未填写", "未设置", "null", "none"}
_CRM_SYNC_LOCK_ID = 7193048211
_CRM_SYNC_LOCAL_LOCK = Lock()
_CRM_SYNC_CACHE_PREFIX = "maijie-mall:crm-opportunities:"
_CRM_SYNC_FRESH_PREFIX = "maijie-mall:crm-opportunities-fresh:"
_CRM_SYNC_BACKGROUND_PREFIX = "maijie-mall:crm-opportunities-refresh:"
_CRM_SYNC_DENIED_PREFIX = "maijie-mall:crm-opportunities-denied:"
_CRM_SYNC_DENIED_SECONDS = 6 * 60 * 60
_logger = logging.getLogger(__name__)


def _source_text(value):
    return str(value or "").strip()


def _source_int_or_none(value):
    """Treat CRM display placeholders as missing optional numbers."""
    if value is None or isinstance(value, bool):
        return None
    text = _source_text(value).replace(",", "")
    if text.casefold() in _EMPTY_SOURCE_VALUES:
        return None
    if text.endswith("%"):
        text = text[:-1].strip()
    try:
        return int(Decimal(text))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _source_decimal_or_none(value):
    if value is None or isinstance(value, bool):
        return None
    text = _source_text(value).replace(",", "")
    if text.casefold() in _EMPTY_SOURCE_VALUES:
        return None
    try:
        return Decimal(text)
    except (InvalidOperation, TypeError, ValueError):
        return None


def _source_date_or_none(value):
    if value is None:
        return None
    text = _source_text(value)
    if text.casefold() in _EMPTY_SOURCE_VALUES:
        return None
    try:
        return date_or_none(text)
    except (TypeError, ValueError, OverflowError):
        return None


def _source_url(path):
    base = str(settings.CRM_PROJECT_SOURCE.get("BASE_URL") or "").strip().rstrip("/") + "/"
    if not base.strip("/"):
        raise CrmSourceError("CRM 项目数据源尚未配置")
    return urllib.parse.urljoin(base, str(path or "").lstrip("/"))


def _request_headers(request):
    headers = {"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"}
    cookie_name = str(getattr(settings, "AUTH_COOKIE_NAME", "mj_auth_token") or "mj_auth_token").strip()
    cookie_value = str(request.COOKIES.get(cookie_name) or "").strip()
    authorization = str(request.META.get("HTTP_AUTHORIZATION") or "").strip()
    if cookie_value:
        headers["Cookie"] = f"{cookie_name}={cookie_value}"
    if authorization:
        headers["Authorization"] = authorization
    return headers


def _request_payload(request, path):
    source_request = urllib.request.Request(_source_url(path), headers=_request_headers(request), method="GET")
    timeout = max(float(settings.CRM_PROJECT_SOURCE.get("TIMEOUT_SECONDS", 8)), 0.5)
    try:
        with urllib.request.urlopen(source_request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        if exc.code in {401, 403}:
            raise CrmPermissionDenied("当前账号无权读取 CRM 客户和商机") from exc
        raise CrmSourceError(f"CRM 项目数据读取失败（{exc.code}）") from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        raise CrmSourceError("CRM 服务暂时不可用") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CrmSourceError("CRM 返回了无效的项目数据") from exc
    if not isinstance(payload, dict):
        raise CrmSourceError("CRM 项目数据格式不正确")
    return payload


def _request_json(request, path):
    payload = _request_payload(request, path)
    if not isinstance(payload.get("items"), list):
        raise CrmSourceError("CRM 项目数据格式不正确")
    return payload["items"]


def fetch_crm_customers(request):
    _raise_if_crm_access_denied(request)
    rows = _request_json(request, "customers?includeMeta=false")
    return [{
        "id": str(row.get("id") or row.get("customerId") or "").strip(),
        "name": str(row.get("name") or row.get("customerName") or "").strip(),
        "owner_name": str(row.get("owner") or "").strip(),
        "latest": str(row.get("updatedAt") or row.get("createdAt") or "").strip(),
    } for row in rows if str(row.get("name") or row.get("customerName") or "").strip()]


def _source_owner(row, owner_map=None):
    owner_user_id = str(row.get("ownerUserId") or "").strip()
    if not owner_user_id:
        return None
    if owner_map is not None:
        return owner_map.get(owner_user_id)
    owner, _ = AppUser.objects.get_or_create(
        auth_user_id=owner_user_id,
        defaults={"name": str(row.get("owner") or owner_user_id).strip(), "status": "active"},
    )
    owner_name = str(row.get("owner") or "").strip()
    if owner_name and owner.name != owner_name:
        owner.name = owner_name
        owner.save(update_fields=["name", "updated_at"])
    return owner


def _opportunity_defaults(row, owner_map=None):
    owner = _source_owner(row, owner_map)
    probability = _source_int_or_none(row.get("probability"))
    classroom_count = _source_int_or_none(row.get("classroomCount"))
    stage = str(row.get("stage") or "new").strip()[:30]
    crm_status = str(row.get("status") or "").strip()[:32]
    if not crm_status:
        crm_status = Opportunity.CRM_STATUS_FAILED if stage in {"失败/放弃", "lost"} else Opportunity.CRM_STATUS_ACTIVE
    participants = row.get("participants") if isinstance(row.get("participants"), list) else []
    departments = row.get("departments") if isinstance(row.get("departments"), list) else []
    source_department = {
        "departmentId": str(row.get("departmentId") or row.get("deptId") or "").strip(),
        "department": str(row.get("department") or row.get("dept") or "").strip(),
        "departments": deepcopy(departments),
    }
    contract_attachments = row.get("contractAttachment")
    if not isinstance(contract_attachments, list):
        contract_attachments = []
    integration_work_types = row.get("integrationWorkTypes")
    if not isinstance(integration_work_types, list):
        integration_work_types = []
    return {
        "source_customer_id": str(row.get("customerId") or "").strip()[:64],
        "name": str(row.get("name") or "未命名商机").strip()[:200],
        "customer_name": str(row.get("customerName") or "未命名客户").strip()[:200],
        "stage": stage,
        "crm_status": crm_status,
        "owner": owner,
        "crm_owner_name": str(row.get("owner") or "").strip()[:200],
        "participants": [str(value) for value in (row.get("participantUserIds") or []) if str(value).strip()],
        "participant_names": [str(value).strip() for value in participants if str(value).strip()],
        "source_department": source_department,
        "crm_raw_snapshot": deepcopy(row),
        "crm_synced_at": timezone.now(),
        "customer_province": str(row.get("customerProvince") or "").strip()[:128],
        "customer_city": str(row.get("customerCity") or "").strip()[:128],
        "lead_source": str(row.get("leadSource") or "").strip()[:64],
        "opportunity_source": str(row.get("source") or "").strip()[:128],
        "lecai_announcement_id": str(row.get("lecaiAnnouncementId") or "").strip()[:128],
        "order_type": str(row.get("orderType") or "").strip()[:50],
        "project_time": str(row.get("projectTime") or "").strip()[:64],
        "project_start_date": _source_date_or_none(row.get("expectedCompletionStartDate")),
        "expected_completion_start_date": _source_date_or_none(row.get("expectedCompletionStartDate")),
        "project_end_date": _source_date_or_none(row.get("expectedCompletionEndDate")),
        "expected_close_date": _source_date_or_none(row.get("expectedCloseDate")),
        "deadline_must_finish": bool(row.get("deadlineMustFinish")),
        "expected_amount": _source_decimal_or_none(row.get("amount")),
        "our_amount": _source_decimal_or_none(row.get("ourAmount")),
        "crm_total_amount": _source_decimal_or_none(row.get("totalAmount")),
        "success_rate": max(0, min(probability, 100)) if probability is not None else None,
        "key_contact": str(row.get("keyPerson") or "").strip()[:200],
        "project_overview": str(row.get("overview") or "").strip(),
        "requirement_description": str(row.get("purchaseNeed") or "").strip(),
        "classroom_count": max(classroom_count, 0) if classroom_count is not None else None,
        "current_stage_description": str(row.get("stageDesc") or "").strip(),
        "our_products": str(row.get("canParticipate") or "").strip(),
        "cannot_participate_reason": str(row.get("cannotParticipate") or "").strip(),
        "competitor_info": str(row.get("competitor") or "").strip(),
        "bid_time": str(row.get("bidTime") or "").strip()[:64],
        "bid_remark": str(row.get("bidRemark") or "").strip(),
        "win_record": str(row.get("winRecord") or "").strip(),
        "contract_attachments": deepcopy(contract_attachments),
        "contract_info": str(row.get("contractInfo") or "").strip(),
        "failure_reason": str(row.get("failureReason") or "").strip(),
        "project_situation": str(row.get("projectSituation") or "").strip()[:64],
        "bid_control_level": str(row.get("bidControlLevel") or "").strip()[:64],
        "bid_score_level": str(row.get("bidScoreLevel") or "").strip()[:64],
        "bid_strategy": str(row.get("bidStrategy") or "").strip(),
        "integration_work_types": deepcopy(integration_work_types),
        "integration_engineering_area": str(row.get("integrationEngineeringArea") or "").strip()[:64],
        "integration_wiring_classrooms": str(row.get("integrationWiringClassrooms") or "").strip()[:64],
        "integration_equipment_classrooms": str(row.get("integrationEquipmentClassrooms") or "").strip()[:64],
        "integration_furniture_classrooms": str(row.get("integrationFurnitureClassrooms") or "").strip()[:64],
        "cable_included": str(row.get("cableIncluded") or "").strip()[:16],
        "cable_participatable": str(row.get("cableParticipatable") or "").strip()[:16],
        "cable_not_participate_reason": str(row.get("cableNotParticipateReason") or "").strip(),
        "is_favorite": bool(row.get("starred")),
        "is_deleted": False,
    }


def _crm_sync_interval():
    try:
        return max(int(settings.CRM_PROJECT_SOURCE.get("SYNC_INTERVAL_SECONDS", 0)), 0)
    except (TypeError, ValueError):
        return 0


def _crm_sync_cache_key(request):
    identity = "|".join([
        str(getattr(request, "auth_user_id", "") or "").strip(),
        str(getattr(request, "auth_actor_user_id", "") or "").strip(),
        "1" if getattr(request, "auth_can_use_system_admin", False) else "0",
    ])
    if not identity.strip("|"):
        return None
    digest = sha1(identity.encode("utf-8")).hexdigest()
    return f"{_CRM_SYNC_CACHE_PREFIX}{digest}"


def _crm_sync_scoped_key(request, prefix):
    cache_key = _crm_sync_cache_key(request)
    if not cache_key:
        return None
    return f"{prefix}{cache_key.rsplit(':', 1)[-1]}"


def _crm_sync_background_key(request):
    return _crm_sync_scoped_key(request, _CRM_SYNC_BACKGROUND_PREFIX)


def _crm_sync_fresh_key(request):
    return _crm_sync_scoped_key(request, _CRM_SYNC_FRESH_PREFIX)


def _crm_sync_denied_key(request):
    return _crm_sync_scoped_key(request, _CRM_SYNC_DENIED_PREFIX)


def crm_sync_access_denied(request):
    key = _crm_sync_denied_key(request)
    return bool(key and cache.get(key))


def crm_sync_refreshing(request):
    key = _crm_sync_background_key(request)
    return bool(key and cache.get(key))


def _remember_crm_access_denied(request):
    key = _crm_sync_denied_key(request)
    if key:
        cache.set(key, "1", timeout=_CRM_SYNC_DENIED_SECONDS)


def _clear_crm_access_denied(request):
    key = _crm_sync_denied_key(request)
    if key:
        cache.delete(key)


def _raise_if_crm_access_denied(request):
    if crm_sync_access_denied(request):
        raise CrmPermissionDenied("当前账号无权读取 CRM 客户和商机")


def _cached_crm_sync_ids(request):
    if _crm_sync_interval() <= 0:
        return None
    key = _crm_sync_cache_key(request)
    if not key:
        return None
    value = cache.get(key)
    if not isinstance(value, list):
        return None
    return [int(item) for item in value if str(item).isdigit()]


def _crm_sync_snapshot_is_fresh(request):
    key = _crm_sync_fresh_key(request)
    return bool(key and cache.get(key))


def _remember_crm_sync_snapshot(request, opportunity_ids):
    interval = _crm_sync_interval()
    cache_key = _crm_sync_cache_key(request)
    fresh_key = _crm_sync_fresh_key(request)
    if interval <= 0 or not cache_key or not fresh_key:
        return
    # Keep the last successful visibility set through one refresh window. A
    # refresh can then happen in the background without blocking page opens.
    cache.set(cache_key, opportunity_ids, timeout=max(interval * 2, interval + 60))
    cache.set(fresh_key, "1", timeout=interval)


def _prefetch_source_owners(rows):
    owner_ids = {
        str(row.get("ownerUserId") or "").strip()
        for row in rows
        if str(row.get("ownerUserId") or "").strip()
    }
    owners = {
        item.auth_user_id: item
        for item in AppUser.objects.filter(auth_user_id__in=owner_ids)
    }
    missing_ids = owner_ids - owners.keys()
    if missing_ids:
        AppUser.objects.bulk_create([
            AppUser(
                auth_user_id=owner_id,
                name=next(
                    (str(row.get("owner") or owner_id).strip() for row in rows
                     if str(row.get("ownerUserId") or "").strip() == owner_id),
                    owner_id,
                )[:80],
                status="active",
            )
            for owner_id in sorted(missing_ids)
        ], batch_size=200, ignore_conflicts=True)
        owners.update({
            item.auth_user_id: item
            for item in AppUser.objects.filter(auth_user_id__in=owner_ids)
        })
    now = timezone.now()
    changed = []
    for row in rows:
        owner_id = str(row.get("ownerUserId") or "").strip()
        owner_name = str(row.get("owner") or "").strip()
        owner = owners.get(owner_id)
        if owner and owner_name and owner.name != owner_name:
            owner.name = owner_name[:80]
            owner.updated_at = now
            changed.append(owner)
    if changed:
        AppUser.objects.bulk_update(changed, ["name", "updated_at"], batch_size=200)
    return owners


def _bulk_sync_crm_opportunities(rows, fallback_user):
    normalized_rows = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        source_id = str(row.get("id") or "").strip()[:64]
        if source_id:
            normalized_rows[source_id] = row
    if not normalized_rows:
        return []

    # Mall-created projects keep their editable local row and store the CRM
    # identity in linked_crm_opportunity_id. When that CRM row comes back in a
    # list response, reuse the local row instead of projecting a duplicate
    # read-only opportunity beside it.
    mall_managed_source_ids = {
        source_id for source_id in normalized_rows if source_id.startswith("mall-")
    }
    linked_by_source = {
        str(item.linked_crm_opportunity_id): item
        for item in Opportunity.objects.filter(
            linked_crm_opportunity_id__in=mall_managed_source_ids,
            is_deleted=False,
        )
    } if mall_managed_source_ids else {}
    linked_ids = [item.id for item in linked_by_source.values()]
    if linked_by_source:
        linked_source_ids = set(linked_by_source)
        Opportunity.objects.filter(
            source_opportunity_id__in=linked_source_ids,
        ).exclude(id__in=linked_ids).update(is_deleted=True, updated_at=timezone.now())
        normalized_rows = {
            source_id: row
            for source_id, row in normalized_rows.items()
            if source_id not in linked_source_ids
        }
    if not normalized_rows:
        return linked_ids

    # A prefixed row can be suppressed only when the same current CRM response
    # also contains its unique canonical counterpart. A stale local row is not
    # evidence that the prefixed CRM project is still a duplicate.
    suppressed_source_ids = suppressible_legacy_crm_source_ids(normalized_rows)
    if suppressed_source_ids:
        normalized_rows = {
            source_id: row
            for source_id, row in normalized_rows.items()
            if source_id not in suppressed_source_ids
        }
        Opportunity.objects.filter(
            source_opportunity_id__in=suppressed_source_ids,
        ).update(is_deleted=True, updated_at=timezone.now())
    if not normalized_rows:
        return linked_ids

    source_ids = list(normalized_rows)
    source_rows = list(normalized_rows.values())
    owner_map = _prefetch_source_owners(source_rows)
    defaults_by_source = {
        source_id: _opportunity_defaults(row, owner_map)
        for source_id, row in normalized_rows.items()
    }
    existing_by_source = {
        item.source_opportunity_id: item
        for item in Opportunity.objects.filter(source_opportunity_id__in=source_ids)
    }
    legacy_names = {defaults["name"] for defaults in defaults_by_source.values()}
    legacy_customers = {defaults["customer_name"] for defaults in defaults_by_source.values()}
    legacy_by_pair = {}
    if legacy_names and legacy_customers:
        for item in Opportunity.objects.filter(
            source_opportunity_id__isnull=True,
            linked_crm_opportunity_id="",
            is_deleted=False,
            name__in=legacy_names,
            customer_name__in=legacy_customers,
        ).order_by("-updated_at", "-id"):
            legacy_by_pair.setdefault((item.name, item.customer_name), item)

    now = timezone.now()
    creates = []
    updates = []
    synced_ids = []
    update_fields = [
        *defaults_by_source[source_ids[0]].keys(),
        "source_opportunity_id", "crm_owner_override", "is_deleted", "updated_at",
    ]
    for source_id in source_ids:
        defaults = defaults_by_source[source_id]
        item = existing_by_source.get(source_id)
        if item is None:
            item = legacy_by_pair.pop((defaults["name"], defaults["customer_name"]), None)
        if item is None:
            item = Opportunity(source_opportunity_id=source_id, created_by=fallback_user)
            creates.append(item)
        else:
            item.source_opportunity_id = source_id
            updates.append(item)
        item.is_deleted = False
        source_owner_id = str(normalized_rows[source_id].get("ownerUserId") or "").strip()
        source_owner_name = str(normalized_rows[source_id].get("owner") or "").strip()
        if source_owner_id or (item.crm_owner_override_id and str((item.crm_raw_snapshot or {}).get("owner") or "").strip() != source_owner_name):
            item.crm_owner_override_id = None
        for field, value in defaults.items():
            setattr(item, field, value)
        if not source_owner_id and item.crm_owner_override_id:
            item.owner_id = item.crm_owner_override_id
        item.updated_at = now
        synced_ids.append(item.id)
    if creates:
        Opportunity.objects.bulk_create(creates, batch_size=200)
    if updates:
        Opportunity.objects.bulk_update(updates, update_fields, batch_size=200)
    return [*linked_ids, *[item.id for item in [*creates, *updates] if item.id]]


def _background_request(request):
    return SimpleNamespace(
        COOKIES=dict(getattr(request, "COOKIES", {}) or {}),
        META=dict(getattr(request, "META", {}) or {}),
        auth_user_id=getattr(request, "auth_user_id", ""),
        auth_actor_user_id=getattr(request, "auth_actor_user_id", ""),
        auth_can_use_system_admin=getattr(request, "auth_can_use_system_admin", False),
    )


def _start_background_crm_sync(request, fallback_user):
    if crm_sync_access_denied(request):
        return False
    # Django's in-memory SQLite test database cannot safely be used from the
    # worker thread. Keep request behavior non-blocking without starting work
    # that can lock or outlive the isolated test transaction.
    if (
        connection.vendor == "sqlite"
        and connection.creation.is_in_memory_db(connection.settings_dict["NAME"])
    ):
        return False
    lock_key = _crm_sync_background_key(request)
    if not lock_key:
        return False
    interval = max(_crm_sync_interval(), 60)
    if not cache.add(lock_key, "1", timeout=interval):
        return False

    request_snapshot = _background_request(request)
    fallback_user_id = fallback_user.pk

    def refresh():
        close_old_connections()
        try:
            user = AppUser.objects.get(pk=fallback_user_id)
            sync_crm_opportunities(request_snapshot, user, force=True)
        except CrmPermissionDenied:
            _logger.info(
                "Skipped CRM opportunity refresh for a user without CRM access: %s",
                getattr(request_snapshot, "auth_user_id", ""),
            )
        except Exception:
            _logger.exception("Unable to refresh CRM opportunities in background")
        finally:
            cache.delete(lock_key)
            close_old_connections()

    Thread(target=refresh, name="mall-crm-opportunity-sync", daemon=True).start()
    return True


def sync_crm_opportunities(request, fallback_user, *, background=False, force=False):
    if crm_sync_access_denied(request):
        if background:
            return None, False
        raise CrmPermissionDenied("当前账号无权读取 CRM 客户和商机")

    if background:
        cached_ids = _cached_crm_sync_ids(request)
        if cached_ids is not None and _crm_sync_snapshot_is_fresh(request):
            return cached_ids, False
        # Serve the last successful visibility set while a refresh runs. The
        # very first request falls back to local ownership until it completes.
        started = _start_background_crm_sync(request, fallback_user)
        return cached_ids, started or crm_sync_refreshing(request)

    cached_ids = None if force else _cached_crm_sync_ids(request)
    if cached_ids is not None:
        return cached_ids

    with _CRM_SYNC_LOCAL_LOCK:
        _raise_if_crm_access_denied(request)
        cached_ids = None if force else _cached_crm_sync_ids(request)
        if cached_ids is not None:
            return cached_ids
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_xact_lock(%s)", [_CRM_SYNC_LOCK_ID])
            cached_ids = None if force else _cached_crm_sync_ids(request)
            if cached_ids is not None:
                return cached_ids
            try:
                source_rows = _request_json(request, "opportunities")
            except CrmPermissionDenied:
                _remember_crm_access_denied(request)
                raise
            synced_ids = _bulk_sync_crm_opportunities(source_rows, fallback_user)
            _clear_crm_access_denied(request)
            transaction.on_commit(lambda: _remember_crm_sync_snapshot(request, synced_ids))
            return synced_ids


def fetch_crm_opportunity_detail(request, source_opportunity_id):
    _raise_if_crm_access_denied(request)
    source_id = urllib.parse.quote(str(source_opportunity_id or "").strip(), safe="")
    if not source_id:
        raise CrmSourceError("CRM 商机编号不能为空")

    payload = _request_payload(request, f"opportunities/{source_id}")
    item = payload.get("item")
    integrators = payload.get("integrators")
    competitors = payload.get("competitors")
    if not isinstance(item, dict) or not isinstance(integrators, list) or not isinstance(competitors, list):
        raise CrmSourceError("CRM 商机详情数据格式不正确")

    contacts = []
    customer_id = urllib.parse.quote(str(item.get("customerId") or "").strip(), safe="")
    if customer_id:
        try:
            contact_payload = _request_payload(request, f"customers/{customer_id}/contacts")
            if not isinstance(contact_payload.get("items"), list):
                raise CrmSourceError("CRM 客户联系人数据格式不正确")
            contacts = contact_payload["items"]
        except CrmSourceError:
            # Contact permissions are narrower than opportunity permissions in CRM. Keep the
            # opportunity detail usable when the current user cannot read customer contacts.
            contacts = []

    return {
        "item": item,
        "integrators": integrators,
        "competitors": competitors,
        "contacts": contacts,
        "source": "crm",
    }
