from __future__ import annotations

from datetime import date
import json

from django.db import connection, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_safe

from .models import (
    AppConfigurationRevision,
    AppExampleHistory,
    AppExampleRecord,
)
from .org_client import (
    AuthOrgClientError,
    build_auth_department_tree,
    get_auth_organization_snapshot,
    search_auth_employees,
)
from .permissions import (
    APP_PERMISSION_ADMIN,
    get_request_app_permission,
    list_app_permission_rules,
    replace_app_permission_rules,
)
from .task_permissions import get_or_create_workspace
from .request_json import read_object


APP_CONFIGURATION_PERMISSIONS = "permissions"
EXAMPLE_FIELD_LABELS = {
    "searchableChoice": "搜索单选框",
    "singleChoice": "单选框",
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
        return read_object(request)
    except ValueError:
        return None


def _positive_int(value, default: int, *, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return min(maximum, max(1, parsed))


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
    for value, part, maximum in ((date_year, "year", 9999), (date_month, "month", 12), (date_day, "day", 31)):
        if not value.isdigit():
            break
        if len(value) > 19 or not value.isascii() or not 1 <= int(value) <= maximum:
            return queryset.none()
        queryset = queryset.filter(**{f"date_field__{part}": int(value)})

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
    # ``0`` is a valid initial organization snapshot revision.  Checking the
    # value by truthiness would incorrectly treat that snapshot as missing and
    # prevent the first permission configuration from being saved.
    raw_expected = payload.get("orgRevision")
    expected = "" if raw_expected is None or raw_expected == "" else str(raw_expected).strip()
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


@require_safe
def health(_request):
    return JsonResponse({"ok": True})


@require_safe
def health_live(_request):
    return JsonResponse({"ok": True})


@require_safe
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


@require_GET
def employee_directory(request):
    try:
        employees, org_revision = search_auth_employees(request.GET.get("keyword", request.GET.get("q", "")))
        # Permission administration needs the full directory to recover scope.
        # Ordinary assignment/search candidates remain within app eligibility.
        from .department_usage import scope_state, eligible_employees
        state = scope_state(request)
        if state is not None and get_request_app_permission(request) != APP_PERMISSION_ADMIN:
            departments, _people, current_revision = get_auth_organization_snapshot()
            if current_revision != org_revision:
                raise AuthOrgClientError("组织架构已变化，请重新搜索", 503)
            employees = eligible_employees(departments, employees, state)
    except AuthOrgClientError as exc:
        return _org_error(exc)
    return JsonResponse({
        "items": employees,
        "count": len(employees),
        "orgRevision": org_revision,
        "directorySource": "auth",
    })


@require_safe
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
    # Resolve the workspace for compatibility with callers that open this
    # endpoint before the workspace view.  Workspace ownership is metadata;
    # it never injects an app-permission rule or grants administrator access.
    get_or_create_workspace(request)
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
        employees = list(employees or [])
    except AuthOrgClientError as exc:
        return _org_error(exc)
    conflict = _org_revision_conflict(payload, org_revision)
    if conflict is not None:
        return conflict

    with transaction.atomic():
        revision_state, conflict = _lock_configuration_revision(payload)
        if conflict is not None:
            return conflict
        # The organization snapshot above was read before the configuration
        # row lock. Refresh it at the commit boundary so an administrator
        # cannot persist rules against an employee/department that changed
        # while this request was waiting.
        try:
            fresh_departments, fresh_employees, fresh_org_revision = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            return _org_error(exc)
        # Revision ``0`` is a valid initial Auth snapshot.  Do not use
        # truthiness here: a change from the initial revision to a populated
        # revision must still reject the stale write.
        if str(org_revision) != str(fresh_org_revision):
            return _error(
                "组织架构已发生变化，请刷新权限页面后再保存",
                status=409,
                code="ORG_REVISION_CONFLICT",
                orgRevision=str(fresh_org_revision),
            )
        departments = fresh_departments
        employees = list(fresh_employees or [])
        try:
            saved_items = replace_app_permission_rules(
                items,
                departments=departments,
                employees=employees,
                # Keep the audit actor separate from the account being
                # impersonated.  Auth exposes ``auth_user_id`` as the
                # effective/target account and ``auth_actor_user_id`` as the
                # real operator; recording the former makes proxy changes
                # impossible to attribute reliably.
                actor_user_id=(
                    getattr(request, "auth_actor_user_id", "")
                    or getattr(request, "auth_user_id", "")
                ),
            )
        except ValueError as exc:
            return _error(str(exc), status=400, code="INVALID_PERMISSION_RULE")
        next_revision = _advance_configuration_revision(revision_state)

    return JsonResponse({
        "ok": True,
        "items": saved_items,
        "revision": next_revision,
        "orgRevision": fresh_org_revision,
    })


@require_GET
def permission_directory(request):
    # Keep direct visits to the directory endpoint consistent with the
    # permissions collection.  Reading this endpoint must not bootstrap a
    # persisted administrator rule.
    get_or_create_workspace(request)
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
