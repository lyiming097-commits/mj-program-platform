from __future__ import annotations

from datetime import date
import json
import secrets

from django.db import connection, models, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from .models import (
    AppConfigurationRevision,
    AppExampleHistory,
    AppExampleRecord,
    ProcurementAnnouncement,
    ProcurementSourceGroup,
)
from .org_client import (
    AuthOrgClientError,
    build_auth_department_tree,
    get_auth_organization_snapshot,
)
from .permissions import (
    APP_PERMISSION_ADMIN,
    get_request_app_permission,
    list_app_permission_rules,
    replace_app_permission_rules,
)


APP_CONFIGURATION_PERMISSIONS = "permissions"
SOURCE_GROUP_KEY_PREFIX = "pi_"
EXAMPLE_FIELD_LABELS = {
    "searchableChoice": "搜索单选框",
    "singleChoice": "单择框",
    "searchText": "搜索框",
    "dateField": "日期字段",
    "multiChoices": "多选框",
}


def _error(message: str, *, status: int, code: str, **extra) -> JsonResponse:
    payload = {
        "ok": False,
        "error": message,
        "code": code,
    }
    payload.update(extra)
    return JsonResponse(payload, status=status)


def _body(request) -> dict | None:
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _positive_int(value, default: int, *, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return min(maximum, max(1, parsed))


def _datetime_text(value) -> str:
    if not value:
        return ""
    return timezone.localtime(value).isoformat()


def _amount_text(value) -> str:
    if value is None:
        return ""
    return format(value, "f")


def _serialize_procurement_announcement(item: ProcurementAnnouncement, *, include_content: bool = False) -> dict:
    payload = {
        "announcementId": item.announcement_id,
        "source": item.source,
        "subscriptionName": item.subscription_name,
        "title": item.title,
        "projectCode": item.project_code,
        "projectName": item.project_name,
        "purchaserOrgName": item.purchaser_org_name,
        "bidSupplierOrgName": item.bid_supplier_org_name,
        "purchaseWayName": item.purchase_way_name,
        "firstAnnTypeName": item.first_ann_type_name,
        "secondAnnTypeName": item.second_ann_type_name,
        "provinceName": item.province_name,
        "cityName": item.city_name,
        "announcementUrl": item.announcement_url,
        "releasedTime": _datetime_text(item.released_time),
        "applyExpireTime": _datetime_text(item.apply_expire_time),
        "tenderExpireTime": _datetime_text(item.tender_expire_time),
        "budgetAmount": _amount_text(item.budget_amount),
        "bidAmount": _amount_text(item.bid_amount),
        "contentIsFull": item.content_is_full,
        "contentFetchedAt": _datetime_text(item.content_fetched_at),
        "sourceImportedAt": _datetime_text(item.source_imported_at),
        "updatedAt": _datetime_text(item.updated_at),
    }
    if include_content:
        payload["content"] = item.content
    return payload


def _external_api_key(request) -> str:
    authorization = str(request.headers.get("Authorization") or "").strip()
    bearer_key = ""
    if authorization:
        scheme, separator, credential = authorization.partition(" ")
        if separator and scheme.lower() == "bearer":
            bearer_key = credential.strip()
    header_key = str(request.headers.get("X-API-Key") or "").strip()
    if bearer_key and header_key and not secrets.compare_digest(bearer_key, header_key):
        return ""
    return bearer_key or header_key


def _serialize_external_announcement(item: ProcurementAnnouncement) -> dict:
    payload = _serialize_procurement_announcement(item, include_content=True)
    payload["createdAt"] = _datetime_text(item.created_at)
    return payload


def _new_source_group_key() -> str:
    return f"{SOURCE_GROUP_KEY_PREFIX}{secrets.token_urlsafe(32)}"


def _source_group_rows() -> list[dict]:
    aggregates = list(
        ProcurementAnnouncement.objects.exclude(subscription_name="")
        .values("subscription_name")
        .annotate(
            announcement_count=models.Count("announcement_id"),
            latest_import_at=models.Max("source_imported_at"),
        )
        .order_by("subscription_name")
    )
    for row in aggregates:
        ProcurementSourceGroup.objects.get_or_create(
            subscription_name=row["subscription_name"],
            defaults={"api_key": _new_source_group_key()},
        )
    keys = ProcurementSourceGroup.objects.in_bulk(
        [row["subscription_name"] for row in aggregates],
        field_name="subscription_name",
    )
    return [
        {
            "subscriptionName": row["subscription_name"],
            "announcementCount": row["announcement_count"],
            "latestImportAt": _datetime_text(row["latest_import_at"]),
            "apiKey": keys[row["subscription_name"]].api_key,
            "keyRotatedAt": _datetime_text(keys[row["subscription_name"]].key_rotated_at),
            "keyRotatedBy": keys[row["subscription_name"]].key_rotated_by,
        }
        for row in aggregates
    ]


def _procurement_search_query(search: str) -> Q:
    normalized = str(search or "").strip()
    if not normalized:
        return Q()
    query = Q()
    for field_name in (
        "announcement_id",
        "title",
        "project_code",
        "project_name",
        "purchaser_org_name",
        "bid_supplier_org_name",
        "purchase_way_name",
        "first_ann_type_name",
        "second_ann_type_name",
        "province_name",
        "city_name",
        "subscription_name",
    ):
        query |= Q(**{f"{field_name}__icontains": normalized})
    return query | (
        Q(content_is_full=True) & Q(content__icontains=normalized)
    )


@require_GET
def procurement_announcements_collection(request):
    page = _positive_int(request.GET.get("page"), 1, maximum=100_000)
    page_size = _positive_int(request.GET.get("pageSize"), 20, maximum=100)
    first_ann_type = str(request.GET.get("firstAnnType") or "").strip()
    second_ann_type = str(request.GET.get("secondAnnType") or "").strip()
    title = str(request.GET.get("title") or "").strip()
    province = str(request.GET.get("province") or "").strip()
    subscription_name = str(request.GET.get("subscriptionName") or "").strip()
    released_year = str(request.GET.get("releasedYear") or "").strip()
    released_month = str(request.GET.get("releasedMonth") or "").strip()
    released_day = str(request.GET.get("releasedDay") or "").strip()

    rows = ProcurementAnnouncement.objects.all()
    search_query = _procurement_search_query(request.GET.get("search"))
    if search_query:
        rows = rows.filter(search_query)
    if first_ann_type:
        rows = rows.filter(first_ann_type_name=first_ann_type)
    if second_ann_type:
        rows = rows.filter(second_ann_type_name=second_ann_type)
    if title:
        rows = rows.filter(title__icontains=title)
    if province:
        rows = rows.filter(province_name=province)
    if subscription_name:
        rows = rows.filter(subscription_name=subscription_name)
    try:
        if released_year:
            rows = rows.filter(released_time__year=int(released_year))
        if released_month:
            rows = rows.filter(released_time__month=int(released_month))
        if released_day:
            rows = rows.filter(released_time__day=int(released_day))
    except ValueError:
        pass

    total = rows.count()
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, total_pages)
    offset = (page - 1) * page_size
    items = rows.order_by("-released_time", "announcement_id")[offset:offset + page_size]

    all_rows = ProcurementAnnouncement.objects.all()
    type_counts = {
        row["first_ann_type_name"]: row["count"]
        for row in all_rows.values("first_ann_type_name").annotate(count=models.Count("announcement_id"))
        if row["first_ann_type_name"]
    }
    latest_import = all_rows.aggregate(value=models.Max("source_imported_at"))["value"]
    options_scope = ProcurementAnnouncement.objects.all()
    if first_ann_type:
        options_scope = options_scope.filter(first_ann_type_name=first_ann_type)

    return JsonResponse({
        "items": [_serialize_procurement_announcement(item) for item in items],
        "page": page,
        "pageSize": page_size,
        "total": total,
        "totalPages": total_pages,
        "summary": {
            "total": all_rows.count(),
            "forecast": type_counts.get(ProcurementAnnouncement.FIRST_TYPE_FORECAST, 0),
            "notice": type_counts.get(ProcurementAnnouncement.FIRST_TYPE_NOTICE, 0),
            "result": type_counts.get(ProcurementAnnouncement.FIRST_TYPE_RESULT, 0),
            "latestImportAt": _datetime_text(latest_import),
        },
        "filterOptions": {
            "firstAnnTypes": list(all_rows.order_by().exclude(first_ann_type_name="").values_list(
                "first_ann_type_name", flat=True,
            ).distinct().order_by("first_ann_type_name")),
            "secondAnnTypes": list(options_scope.order_by().exclude(second_ann_type_name="").values_list(
                "second_ann_type_name", flat=True,
            ).distinct().order_by("second_ann_type_name")),
            "provinces": list(all_rows.order_by().exclude(province_name="").values_list(
                "province_name", flat=True,
            ).distinct().order_by("province_name")),
            "subscriptionNames": list(all_rows.order_by().exclude(subscription_name="").values_list(
                "subscription_name", flat=True,
            ).distinct().order_by("subscription_name")),
            "releasedYears": [
                value.year
                for value in all_rows.order_by().dates("released_time", "year", order="DESC")
            ],
        },
    })


@require_GET
def procurement_announcement_item(request, announcement_id: str):
    normalized_id = str(announcement_id or "").strip()
    item = ProcurementAnnouncement.objects.filter(announcement_id=normalized_id).first()
    if item is None:
        return _error("招采公告不存在", status=404, code="ANNOUNCEMENT_NOT_FOUND")
    return JsonResponse({"item": _serialize_procurement_announcement(item, include_content=True)})


@require_GET
def public_procurement_announcements(request):
    api_key = _external_api_key(request)
    if not api_key:
        return _error("缺少接口密钥", status=401, code="API_KEY_REQUIRED")
    if len(api_key) > ProcurementSourceGroup._meta.get_field("api_key").max_length:
        return _error("接口密钥无效", status=401, code="INVALID_API_KEY")

    subscription_names = list(
        ProcurementSourceGroup.objects.filter(api_key=api_key)
        .order_by("subscription_name")
        .values_list("subscription_name", flat=True)
    )
    if not subscription_names:
        return _error("接口密钥无效", status=401, code="INVALID_API_KEY")

    requested_date_text = str(request.GET.get("date") or "").strip()
    try:
        requested_date = date.fromisoformat(requested_date_text)
    except ValueError:
        requested_date = None
    if requested_date is None or requested_date.isoformat() != requested_date_text:
        return _error(
            "日期格式错误，请使用 YYYY-MM-DD",
            status=400,
            code="INVALID_DATE",
        )

    rows = list(
        ProcurementAnnouncement.objects.filter(
            subscription_name__in=subscription_names,
            released_time__date=requested_date,
        ).order_by("-released_time", "announcement_id")
    )
    response = JsonResponse({
        "ok": True,
        "date": requested_date.isoformat(),
        "generatedAt": _datetime_text(timezone.now()),
        "sourceGroups": subscription_names,
        "count": len(rows),
        "items": [_serialize_external_announcement(item) for item in rows],
    })
    response["Cache-Control"] = "private, no-store"
    response["Vary"] = "Authorization, X-API-Key"
    return response


@csrf_exempt
@require_http_methods(["GET", "POST", "PATCH"])
def procurement_source_groups(request):
    denied = _ensure_app_admin(request)
    if denied is not None:
        return denied

    if request.method == "GET":
        return JsonResponse({"items": _source_group_rows()})

    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    subscription_name = str(payload.get("subscriptionName") or "").strip()
    if not subscription_name:
        return _error("缺少来源分组", status=400, code="SOURCE_GROUP_REQUIRED")
    if not ProcurementAnnouncement.objects.filter(subscription_name=subscription_name).exists():
        return _error("来源分组不存在", status=404, code="SOURCE_GROUP_NOT_FOUND")
    api_key = ""
    if request.method == "PATCH":
        api_key = str(payload.get("apiKey") or "").strip()
        if not api_key:
            return _error("密钥不能为空", status=400, code="API_KEY_REQUIRED")
        if len(api_key) > ProcurementSourceGroup._meta.get_field("api_key").max_length:
            return _error("密钥不能超过 128 个字符", status=400, code="API_KEY_TOO_LONG")

    with transaction.atomic():
        group, _created = ProcurementSourceGroup.objects.get_or_create(
            subscription_name=subscription_name,
            defaults={"api_key": _new_source_group_key()},
        )
        group = ProcurementSourceGroup.objects.select_for_update().get(
            subscription_name=group.subscription_name,
        )
        next_api_key = api_key if request.method == "PATCH" else _new_source_group_key()
        if group.api_key != next_api_key:
            group.api_key = next_api_key
            group.key_rotated_at = timezone.now()
            group.key_rotated_by = str(getattr(request, "auth_user_id", "") or "")[:64]
            group.save(update_fields=[
                "api_key",
                "key_rotated_at",
                "key_rotated_by",
                "updated_at",
            ])

    item = next(
        row for row in _source_group_rows()
        if row["subscriptionName"] == subscription_name
    )
    return JsonResponse({"ok": True, "item": item})


def _normalized_multi_choices(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(
        text
        for item in value
        if (text := str(item or "").strip())
    ))


def _example_record_values(item: AppExampleRecord) -> dict:
    return {
        "searchableChoice": item.searchable_choice,
        "singleChoice": item.single_choice,
        "searchText": item.search_text,
        "dateField": item.date_field.isoformat() if item.date_field else "",
        "multiChoices": _normalized_multi_choices(item.multi_choices),
        "deletedAt": item.deleted_at.isoformat() if item.deleted_at else "",
    }


def _serialize_example_record(item: AppExampleRecord) -> dict:
    return {
        "id": item.pk,
        "searchableChoice": item.searchable_choice,
        "singleChoice": item.single_choice,
        "searchText": item.search_text,
        "dateField": item.date_field.isoformat() if item.date_field else "",
        "multiChoices": _normalized_multi_choices(item.multi_choices),
        "deleted": bool(item.deleted_at),
        "deletedBy": item.deleted_by,
        "deletedAt": item.deleted_at.isoformat() if item.deleted_at else "",
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
    }


def _example_filter_options(rows) -> dict:
    multi_choices = sorted({
        choice
        for values in rows.values_list("multi_choices", flat=True)
        for choice in _normalized_multi_choices(values)
    })
    date_years = sorted({
        str(value.year)
        for value in rows.values_list("date_field", flat=True)
        if value
    })
    return {
        "searchableChoices": list(rows.order_by().values_list(
            "searchable_choice", flat=True,
        ).exclude(searchable_choice="").distinct().order_by("searchable_choice")),
        "singleChoices": list(rows.order_by().values_list(
            "single_choice", flat=True,
        ).exclude(single_choice="").distinct().order_by("single_choice")),
        "multiChoices": multi_choices,
        "dateYears": date_years,
    }


def _example_actor(request) -> str:
    return (
        str(getattr(request, "auth_user_name", "") or "").strip()
        or str(getattr(request, "auth_user_id", "") or "").strip()
        or "当前用户"
    )


def _example_record_display(item: AppExampleRecord) -> str:
    return item.search_text or item.searchable_choice or f"记录 #{item.pk}"


def _format_history_value(value) -> str:
    if isinstance(value, list):
        return "、".join(str(item) for item in value) or "-"
    return str(value or "-")


def _history_changes(before: dict, after: dict) -> list[dict]:
    changes = []
    for key, label in EXAMPLE_FIELD_LABELS.items():
        if before.get(key) == after.get(key):
            continue
        changes.append({
            "field": key,
            "label": label,
            "before": _format_history_value(before.get(key)),
            "after": _format_history_value(after.get(key)),
        })
    return changes


def _serialize_example_history(item: AppExampleHistory) -> dict:
    before = item.before_values if isinstance(item.before_values, dict) else {}
    after = item.after_values if isinstance(item.after_values, dict) else {}
    return {
        "id": item.pk,
        "recordId": item.record_id,
        "recordDisplay": item.record_display,
        "action": item.action,
        "actor": item.actor,
        "changes": _history_changes(before, after),
        "createdAt": item.created_at.isoformat() if item.created_at else "",
    }


def _create_example_history(
    item: AppExampleRecord,
    action: str,
    request,
    *,
    before: dict,
    after: dict,
) -> None:
    AppExampleHistory.objects.create(
        record=item,
        record_display=_example_record_display(item),
        action=action,
        actor=_example_actor(request),
        before_values=before,
        after_values=after,
    )


def _normalize_example_record_payload(payload: dict) -> dict:
    fields = {}
    for key, max_length in (
        ("searchableChoice", 64),
        ("singleChoice", 64),
        ("searchText", 255),
    ):
        if key not in payload:
            continue
        value = str(payload.get(key) or "").strip()
        if not value:
            raise ValueError(f"{EXAMPLE_FIELD_LABELS[key]}不能为空")
        if len(value) > max_length:
            raise ValueError(f"{EXAMPLE_FIELD_LABELS[key]}不能超过 {max_length} 个字符")
        fields[key] = value
    if "multiChoices" in payload:
        if not isinstance(payload.get("multiChoices"), list):
            raise ValueError("多选框必须是数组")
        choices = _normalized_multi_choices(payload.get("multiChoices"))
        if any(len(choice) > 64 for choice in choices):
            raise ValueError("多选框单个选项不能超过 64 个字符")
        fields["multiChoices"] = choices
    if "dateField" in payload:
        value = str(payload.get("dateField") or "").strip()
        if not value:
            fields["dateField"] = None
        else:
            try:
                fields["dateField"] = date.fromisoformat(value)
            except ValueError:
                raise ValueError("日期字段格式应为 YYYY-MM-DD") from None
    return fields


def _apply_example_filters(queryset, request):
    searchable_choice = str(request.GET.get("searchableChoice") or "").strip()
    single_choice = str(request.GET.get("singleChoice") or "").strip()
    search_text = str(request.GET.get("searchText") or "").strip()
    date_year = str(request.GET.get("dateYear") or "").strip()
    date_month = str(request.GET.get("dateMonth") or "").strip()
    date_day = str(request.GET.get("dateDay") or "").strip()
    selected_multi_choices = list(dict.fromkeys(
        choice.strip()
        for choice in str(request.GET.get("multiChoices") or "").split(",")
        if choice.strip()
    ))

    if searchable_choice:
        queryset = queryset.filter(searchable_choice=searchable_choice)
    if single_choice:
        queryset = queryset.filter(single_choice=single_choice)
    if search_text:
        queryset = queryset.filter(search_text__icontains=search_text)
    if date_year.isdigit():
        queryset = queryset.filter(date_field__year=int(date_year))
        if date_month.isdigit():
            queryset = queryset.filter(date_field__month=int(date_month))
            if date_day.isdigit():
                queryset = queryset.filter(date_field__day=int(date_day))

    if selected_multi_choices:
        selected = set(selected_multi_choices)
        if connection.vendor == "postgresql":
            predicate = Q()
            for choice in selected_multi_choices:
                predicate |= Q(multi_choices__contains=[choice])
            queryset = queryset.filter(predicate)
        else:
            matching_ids = [
                record_id
                for record_id, values in queryset.values_list("pk", "multi_choices").iterator()
                if selected.intersection(_normalized_multi_choices(values))
            ]
            queryset = queryset.filter(pk__in=matching_ids)

    return queryset


def _permission_configuration_snapshot() -> tuple[list[dict], str]:
    with transaction.atomic():
        state, _created = AppConfigurationRevision.objects.select_for_update().get_or_create(
            key=APP_CONFIGURATION_PERMISSIONS,
            defaults={"revision": 1},
        )
        items = list_app_permission_rules()
        revision = str(max(1, int(state.revision or 1)))
    return items, revision


def _lock_configuration_revision(payload: dict):
    expected = str(payload.get("revision") or "").strip()
    state, _created = AppConfigurationRevision.objects.select_for_update().get_or_create(
        key=APP_CONFIGURATION_PERMISSIONS,
        defaults={"revision": 1},
    )
    current = str(max(1, int(state.revision or 1)))
    if not expected:
        return None, _error(
            "缺少权限配置版本，请刷新后重新编辑",
            status=400,
            code="REVISION_REQUIRED",
            revision=current,
        )
    if expected != current:
        return None, _error(
            "权限配置已被其他人修改，请刷新后重新编辑",
            status=409,
            code="REVISION_CONFLICT",
            revision=current,
        )
    return state, None


def _advance_configuration_revision(state: AppConfigurationRevision) -> str:
    state.revision = max(1, int(state.revision or 1)) + 1
    state.save(update_fields=["revision", "updated_at"])
    return str(state.revision)


def _org_revision_conflict(payload: dict, current_revision: int) -> JsonResponse | None:
    expected = str(payload.get("orgRevision") or "").strip()
    current = str(current_revision)
    if not expected:
        return _error(
            "缺少组织架构版本，请刷新权限页面后再保存",
            status=400,
            code="ORG_REVISION_REQUIRED",
            orgRevision=current,
        )
    if expected != current:
        return _error(
            "组织架构已发生变化，请刷新权限页面后再保存",
            status=409,
            code="ORG_REVISION_CONFLICT",
            orgRevision=current,
        )
    return None


def _org_error(exc: AuthOrgClientError) -> JsonResponse:
    return _error(
        str(exc),
        status=exc.status_code,
        code="AUTH_ORG_UNAVAILABLE",
    )


def _ensure_app_admin(request) -> JsonResponse | None:
    try:
        permission = get_request_app_permission(request)
    except AuthOrgClientError as exc:
        return _org_error(exc)
    if permission == APP_PERMISSION_ADMIN:
        return None
    return _error(
        "只有本应用管理员可以配置权限",
        status=403,
        code="APP_ADMIN_REQUIRED",
    )


def health(_request):
    return JsonResponse({"ok": True})


def health_live(_request):
    return JsonResponse({"ok": True})


def health_ready(_request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return JsonResponse({
            "ok": False,
            "code": "DATABASE_UNAVAILABLE",
            "database": "unavailable",
        }, status=503)
    return JsonResponse({"ok": True, "database": "ok"})


def session(request):
    try:
        app_permission = get_request_app_permission(request)
    except AuthOrgClientError:
        # Identity remains valid when the organization directory is temporarily unavailable.
        # Permission checks fail closed until the directory can be read again.
        app_permission = ""
    return JsonResponse({
        "ok": True,
        "userId": request.auth_user_id,
        "name": request.auth_user_name,
        "actorUserId": request.auth_actor_user_id,
        "actorName": request.auth_actor_name,
        "isProxying": request.auth_is_proxy,
        "canUseSystemAdmin": request.auth_can_use_system_admin,
        "appPermission": app_permission,
        "canManageApp": app_permission == APP_PERMISSION_ADMIN,
    })


@csrf_exempt
@require_http_methods(["GET", "POST"])
def example_table(request):
    if request.method == "POST":
        payload = _body(request)
        if payload is None:
            return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
        try:
            fields = _normalize_example_record_payload(payload)
        except ValueError as exc:
            return _error(str(exc), status=400, code="INVALID_EXAMPLE_RECORD")

        missing = [
            EXAMPLE_FIELD_LABELS[key]
            for key in ("searchableChoice", "singleChoice", "searchText")
            if key not in fields
        ]
        if missing:
            return _error(
                f"{'、'.join(missing)}不能为空",
                status=400,
                code="INVALID_EXAMPLE_RECORD",
            )

        item = AppExampleRecord.objects.create(
            searchable_choice=fields["searchableChoice"],
            single_choice=fields["singleChoice"],
            search_text=fields["searchText"],
            date_field=fields.get("dateField", timezone.localdate()),
            multi_choices=fields.get("multiChoices", []),
            created_by=_example_actor(request),
        )
        return JsonResponse({
            "ok": True,
            "created": True,
            "item": _serialize_example_record(item),
        }, status=201)

    page = _positive_int(request.GET.get("page"), 1, maximum=100_000)
    page_size = _positive_int(request.GET.get("pageSize"), 20, maximum=100)
    deleted = str(request.GET.get("deleted") or "").strip().lower() in {"1", "true", "yes"}
    base_queryset = AppExampleRecord.objects.filter(
        deleted_at__isnull=not deleted,
    )
    queryset = _apply_example_filters(base_queryset, request)

    total = queryset.count()
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, total_pages)
    start = (page - 1) * page_size
    items = queryset[start:start + page_size]
    return JsonResponse({
        "items": [_serialize_example_record(item) for item in items],
        "page": page,
        "pageSize": page_size,
        "total": total,
        "totalPages": total_pages,
        "deleted": deleted,
        "filterOptions": _example_filter_options(base_queryset),
    })


@csrf_exempt
@require_http_methods(["PATCH", "DELETE"])
def example_table_item(request, record_id: int):
    try:
        with transaction.atomic():
            item = AppExampleRecord.objects.select_for_update().get(pk=record_id)
            before = _example_record_values(item)

            if request.method == "DELETE":
                if item.deleted_at:
                    return JsonResponse({"ok": True, "item": _serialize_example_record(item)})
                item.deleted_at = timezone.now()
                item.deleted_by = _example_actor(request)
                item.save(update_fields=["deleted_at", "deleted_by", "updated_at"])
                after = _example_record_values(item)
                _create_example_history(
                    item,
                    AppExampleHistory.ACTION_DELETE,
                    request,
                    before=before,
                    after=after,
                )
                return JsonResponse({"ok": True, "item": _serialize_example_record(item)})

            if item.deleted_at:
                return _error("回收站记录需要恢复后才能编辑", status=409, code="RECORD_DELETED")

            payload = _body(request)
            if payload is None:
                return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
            try:
                fields = _normalize_example_record_payload(payload)
            except ValueError as exc:
                return _error(str(exc), status=400, code="INVALID_EXAMPLE_RECORD")

            if "searchableChoice" in fields:
                item.searchable_choice = fields["searchableChoice"]
            if "singleChoice" in fields:
                item.single_choice = fields["singleChoice"]
            if "searchText" in fields:
                item.search_text = fields["searchText"]
            if "dateField" in fields:
                item.date_field = fields["dateField"]
            if "multiChoices" in fields:
                item.multi_choices = fields["multiChoices"]
            after_preview = _example_record_values(item)
            if before == after_preview:
                return JsonResponse({
                    "ok": True,
                    "changed": False,
                    "item": _serialize_example_record(item),
                })
            item.save(update_fields=[
                "searchable_choice",
                "single_choice",
                "search_text",
                "date_field",
                "multi_choices",
                "updated_at",
            ])
            after = _example_record_values(item)
            _create_example_history(
                item,
                AppExampleHistory.ACTION_UPDATE,
                request,
                before=before,
                after=after,
            )
            return JsonResponse({
                "ok": True,
                "changed": True,
                "item": _serialize_example_record(item),
            })
    except AppExampleRecord.DoesNotExist:
        return _error("示例记录不存在", status=404, code="RECORD_NOT_FOUND")


@csrf_exempt
@require_http_methods(["POST"])
def example_table_restore(request, record_id: int):
    try:
        with transaction.atomic():
            item = AppExampleRecord.objects.select_for_update().get(pk=record_id)
            before = _example_record_values(item)
            if not item.deleted_at:
                return JsonResponse({"ok": True, "item": _serialize_example_record(item)})
            item.deleted_at = None
            item.deleted_by = ""
            item.save(update_fields=["deleted_at", "deleted_by", "updated_at"])
            after = _example_record_values(item)
            _create_example_history(
                item,
                AppExampleHistory.ACTION_RESTORE,
                request,
                before=before,
                after=after,
            )
            return JsonResponse({"ok": True, "item": _serialize_example_record(item)})
    except AppExampleRecord.DoesNotExist:
        return _error("示例记录不存在", status=404, code="RECORD_NOT_FOUND")


@require_GET
def example_table_history(request):
    page_size = _positive_int(request.GET.get("pageSize"), 50, maximum=100)
    queryset = AppExampleHistory.objects.select_related("record")
    record_id = str(request.GET.get("recordId") or "").strip()
    if record_id:
        queryset = queryset.filter(record_id=record_id)
    items = queryset[:page_size]
    return JsonResponse({
        "items": [_serialize_example_history(item) for item in items],
        "pageSize": page_size,
    })


@csrf_exempt
@require_http_methods(["GET", "POST"])
def permissions_collection(request):
    denied = _ensure_app_admin(request)
    if denied is not None:
        return denied

    if request.method == "GET":
        items, revision = _permission_configuration_snapshot()
        return JsonResponse({
            "items": items,
            "revision": revision,
        })

    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    items = payload.get("items")
    if not isinstance(items, list):
        return _error("权限数据格式错误", status=400, code="INVALID_PERMISSION_ITEMS")

    try:
        departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _org_error(exc)
    conflict = _org_revision_conflict(payload, org_revision)
    if conflict is not None:
        return conflict

    with transaction.atomic():
        revision_state, conflict = _lock_configuration_revision(payload)
        if conflict is not None:
            return conflict
        try:
            saved_items = replace_app_permission_rules(
                items,
                departments=departments,
                employees=employees,
                actor_user_id=getattr(request, "auth_user_id", ""),
            )
        except ValueError as exc:
            return _error(str(exc), status=400, code="INVALID_PERMISSION_RULE")
        next_revision = _advance_configuration_revision(revision_state)

    return JsonResponse({
        "ok": True,
        "items": saved_items,
        "revision": next_revision,
        "orgRevision": org_revision,
    })


@require_GET
def permission_directory(request):
    denied = _ensure_app_admin(request)
    if denied is not None:
        return denied
    try:
        departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _org_error(exc)
    return JsonResponse({
        "departments": build_auth_department_tree(departments),
        "roles": [],
        "employees": employees,
        "directorySource": "auth",
        "orgRevision": org_revision,
    })
