from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from crm_api.crm.permissions import (
    build_crm_sales_org_scope,
    invalidate_crm_sales_org_scope_cache,
)
from crm_api.models import (
    CrmAttendanceGroupSetting,
    CrmContract,
    CrmCustomer,
    CrmExpenseAllocation,
    CrmOpportunity,
    CrmSalesDepartureHandoverPlan,
    CrmSalesOrgSetting,
    Employee,
)
from crm_api.org.handover import (
    cleanup_inactive_current_references,
    handover_departed_sales_business,
    sales_department_leader_map,
)


OWNER_FIELDS = (
    ("customerCount", CrmCustomer, "owner_user_id", "客户"),
    ("opportunityCount", CrmOpportunity, "owner_user_id", "商机"),
    ("contractCount", CrmContract, "owner_user_id", "合同"),
    ("expenseAllocationCount", CrmExpenseAllocation, "salesperson_user_id", "费用分摊"),
)


def _text(value) -> str:
    return str(value or "").strip()


@dataclass(frozen=True)
class HandoverPreview:
    source_user_id: str
    source_name: str
    target_user_id: str
    target_name: str
    department_ids: tuple[int, ...]
    department_names: tuple[str, ...]
    counts: dict[str, int]
    error: str = ""

    @property
    def total_count(self) -> int:
        return sum(int(value or 0) for value in self.counts.values())


def _current_owner_counts(*, lock: bool = False) -> dict[str, dict[str, int]]:
    counts_by_user: dict[str, dict[str, int]] = defaultdict(dict)
    for count_key, model, field_name, _label in OWNER_FIELDS:
        queryset = model.objects.exclude(**{field_name: ""}).order_by(model._meta.pk.name)
        if lock:
            queryset = queryset.select_for_update()
        for user_id in queryset.values_list(field_name, flat=True):
            normalized_user_id = _text(user_id)
            if not normalized_user_id:
                continue
            counts = counts_by_user[normalized_user_id]
            counts[count_key] = int(counts.get(count_key) or 0) + 1
    return counts_by_user


def _sales_department_names(scope: dict) -> tuple[dict[int, str], dict[str, set[int]]]:
    names_by_id: dict[int, str] = {}
    ids_by_name: dict[str, set[int]] = defaultdict(set)
    for row in scope.get("departments") or []:
        if not isinstance(row, dict):
            continue
        try:
            department_id = int(row.get("deptId") or row.get("id"))
        except (TypeError, ValueError):
            continue
        department_name = _text(row.get("name"))
        names_by_id[department_id] = department_name
        if department_name:
            ids_by_name[department_name].add(department_id)
    return names_by_id, ids_by_name


def _resolve_attendance_department_id(
    setting: CrmAttendanceGroupSetting,
    *,
    current_department_ids: set[int],
    department_ids_by_name: dict[str, set[int]],
) -> tuple[int | None, str]:
    department_id = int(setting.department_id)
    if department_id in current_department_ids:
        return department_id, ""

    names = {
        _text(setting.department_name),
        _text(getattr(setting.department, "name", "")),
    } - {""}
    matched_ids: set[int] = set()
    for name in names:
        matched_ids.update(department_ids_by_name.get(name, set()))
    if len(matched_ids) == 1:
        return next(iter(matched_ids)), ""
    if len(matched_ids) > 1:
        return None, f"考勤历史部门名称无法唯一匹配当前销售组：{'、'.join(sorted(names))}"
    return None, f"考勤历史部门已不在当前销售组织：{'、'.join(sorted(names)) or department_id}"


def _parse_explicit_mappings(raw_values) -> dict[str, str]:
    mappings: dict[str, str] = {}
    for raw_value in raw_values or []:
        source_user_id, separator, target_user_id = _text(raw_value).partition(":")
        source_user_id = _text(source_user_id)
        target_user_id = _text(target_user_id)
        if not separator or not source_user_id or not target_user_id:
            raise CommandError("--mapping 必须使用 离职人员ID:接收组长ID 格式")
        existing_target = mappings.get(source_user_id)
        if existing_target and existing_target != target_user_id:
            raise CommandError(f"离职人员 {source_user_id} 存在冲突的显式交接映射")
        mappings[source_user_id] = target_user_id
    return mappings


def _validate_explicit_mappings(
    explicit_mappings: dict[str, str],
    employees: dict[str, Employee],
) -> None:
    errors = []
    for source_user_id, target_user_id in sorted(explicit_mappings.items()):
        source = employees.get(source_user_id)
        target = employees.get(target_user_id)
        if source is None:
            errors.append(f"离职人员不存在：{source_user_id}")
        elif source.status != Employee.STATUS_INACTIVE:
            errors.append(f"显式映射来源不是离职状态：{source.name} ({source_user_id})")
        if target is None:
            errors.append(f"接收组长不存在：{target_user_id}")
        elif target.status != Employee.STATUS_ACTIVE or target.account_status != Employee.ACCOUNT_ENABLED:
            errors.append(f"接收组长不是在职且账号启用：{target.name} ({target_user_id})")
        if source_user_id == target_user_id:
            errors.append(f"离职人员不能交接给自己：{source_user_id}")
    if errors:
        raise CommandError("显式交接映射无效，未修改任何数据：\n- " + "\n- ".join(errors))


def build_handover_previews(
    *,
    lock: bool = False,
    explicit_mappings: dict[str, str] | None = None,
) -> list[HandoverPreview]:
    explicit_mappings = explicit_mappings or {}
    owner_counts = _current_owner_counts()
    if not owner_counts and not lock and not explicit_mappings:
        return []

    employees = {
        employee.user_id: employee
        for employee in (
            Employee.objects.select_for_update().all().order_by("user_id")
            if lock
            else Employee.objects.all().order_by("user_id")
        )
    }
    if lock:
        # Use the same employee -> business-record lock order as the handover
        # service, then refresh counts while those records are locked.
        owner_counts = _current_owner_counts(lock=True)
    _validate_explicit_mappings(explicit_mappings, employees)
    if not owner_counts:
        return []
    inactive_owner_ids = {
        user_id
        for user_id in owner_counts
        if user_id in employees and employees[user_id].status == Employee.STATUS_INACTIVE
    }
    if not inactive_owner_ids:
        return []

    if lock:
        # Sales-organization writers lock the same row before replacing it.
        CrmSalesOrgSetting.objects.select_for_update().filter(setting_key="default").first()
    invalidate_crm_sales_org_scope_cache()
    scope = build_crm_sales_org_scope()
    invalidate_crm_sales_org_scope_cache()
    current_department_names, department_ids_by_name = _sales_department_names(scope)
    current_department_ids = set(current_department_names)
    leaders_by_department = sales_department_leader_map(scope)

    setting_queryset = (
        CrmAttendanceGroupSetting.objects.select_related("department")
        .filter(employee_id__in=inactive_owner_ids)
        .order_by("employee_id", "department_id")
    )
    if lock:
        setting_queryset = setting_queryset.select_for_update()
    settings_by_user: dict[str, list[CrmAttendanceGroupSetting]] = defaultdict(list)
    for setting in setting_queryset:
        settings_by_user[_text(setting.employee_id)].append(setting)
    completed_plan_queryset = (
        CrmSalesDepartureHandoverPlan.objects
        .filter(
            employee_user_id__in=inactive_owner_ids,
            state=CrmSalesDepartureHandoverPlan.STATE_COMPLETED,
        )
        .exclude(leader_user_id="")
        .order_by("employee_user_id")
    )
    if lock:
        completed_plan_queryset = completed_plan_queryset.select_for_update()
    completed_plans = {
        plan.employee_user_id: plan
        for plan in completed_plan_queryset
    }

    previews: list[HandoverPreview] = []
    for source_user_id in sorted(inactive_owner_ids):
        source = employees[source_user_id]
        explicit_target_user_id = _text(explicit_mappings.get(source_user_id))
        if explicit_target_user_id:
            target = employees[explicit_target_user_id]
            previews.append(HandoverPreview(
                source_user_id=source_user_id,
                source_name=_text(source.name) or source_user_id,
                target_user_id=target.user_id,
                target_name=_text(target.name) or target.user_id,
                department_ids=(),
                department_names=(),
                counts={
                    count_key: int(owner_counts[source_user_id].get(count_key) or 0)
                    for count_key, _model, _field_name, _label in OWNER_FIELDS
                },
            ))
            continue
        completed_plan = completed_plans.get(source_user_id)
        completed_target_user_id = _text(getattr(completed_plan, "leader_user_id", ""))
        completed_target = employees.get(completed_target_user_id)
        if (
            completed_target is not None
            and completed_target_user_id != source_user_id
            and completed_target.status == Employee.STATUS_ACTIVE
            and completed_target.account_status == Employee.ACCOUNT_ENABLED
        ):
            raw_department_ids = (
                completed_plan.department_ids
                if isinstance(completed_plan.department_ids, list)
                else []
            )
            department_ids = tuple(sorted({
                int(value)
                for value in raw_department_ids
                if _text(value).isdigit()
            }))
            department_names = tuple(
                value
                for value in (
                    _text(item)
                    for item in (
                        completed_plan.department_names
                        if isinstance(completed_plan.department_names, list)
                        else []
                    )
                )
                if value
            )
            previews.append(HandoverPreview(
                source_user_id=source_user_id,
                source_name=_text(source.name) or source_user_id,
                target_user_id=completed_target.user_id,
                target_name=_text(completed_target.name) or completed_target.user_id,
                department_ids=department_ids,
                department_names=department_names,
                counts={
                    count_key: int(owner_counts[source_user_id].get(count_key) or 0)
                    for count_key, _model, _field_name, _label in OWNER_FIELDS
                },
            ))
            continue
        settings = settings_by_user.get(source_user_id, [])
        resolved_department_ids: set[int] = set()
        errors: list[str] = []
        if not settings:
            errors.append("没有可用于还原原销售组的考勤设置")
        for setting in settings:
            department_id, error = _resolve_attendance_department_id(
                setting,
                current_department_ids=current_department_ids,
                department_ids_by_name=department_ids_by_name,
            )
            if error:
                errors.append(error)
            elif department_id is not None:
                resolved_department_ids.add(department_id)

        leader_user_ids = {
            leaders_by_department[department_id]
            for department_id in resolved_department_ids
            if department_id in leaders_by_department
        }
        unresolved_department_ids = resolved_department_ids - set(leaders_by_department)
        if unresolved_department_ids:
            unresolved_names = [
                current_department_names.get(department_id) or str(department_id)
                for department_id in sorted(unresolved_department_ids)
            ]
            errors.append(f"销售组没有唯一组长：{'、'.join(unresolved_names)}")
        if len(leader_user_ids) > 1:
            errors.append("考勤历史横跨多个且组长不同的销售组")

        target_user_id = next(iter(leader_user_ids)) if len(leader_user_ids) == 1 else ""
        target = employees.get(target_user_id)
        if target_user_id == source_user_id:
            errors.append("离职人员不能交接给自己")
        elif target_user_id and (
            target is None
            or target.status != Employee.STATUS_ACTIVE
            or target.account_status != Employee.ACCOUNT_ENABLED
        ):
            errors.append("接收组长不是在职且账号启用状态")
        elif not errors and not target_user_id:
            errors.append("无法从考勤设置解析唯一在职组长")

        department_ids = tuple(sorted(resolved_department_ids))
        previews.append(HandoverPreview(
            source_user_id=source_user_id,
            source_name=_text(source.name) or source_user_id,
            target_user_id=target_user_id if not errors else "",
            target_name=_text(getattr(target, "name", "")) if not errors else "",
            department_ids=department_ids,
            department_names=tuple(
                current_department_names.get(department_id) or str(department_id)
                for department_id in department_ids
            ),
            counts={
                count_key: int(owner_counts[source_user_id].get(count_key) or 0)
                for count_key, _model, _field_name, _label in OWNER_FIELDS
            },
            error="；".join(dict.fromkeys(errors)),
        ))
    return previews


def _accumulated_handover_counts(plan, result: dict) -> dict[str, int]:
    accumulated = dict(plan.handover_counts or {})
    for key, value in result.items():
        if key.endswith("Count") and isinstance(value, int) and not isinstance(value, bool):
            accumulated[key] = int(accumulated.get(key) or 0) + value
    return accumulated


def _save_completed_plan(preview: HandoverPreview, result: dict) -> None:
    plan, _created = CrmSalesDepartureHandoverPlan.objects.select_for_update().get_or_create(
        employee_user_id=preview.source_user_id,
        defaults={"employee_name": preview.source_name},
    )
    now = timezone.now()
    plan.employee_name = preview.source_name
    plan.leader_user_id = preview.target_user_id
    plan.leader_name = preview.target_name
    plan.department_ids = list(preview.department_ids)
    plan.department_names = list(preview.department_names)
    plan.state = CrmSalesDepartureHandoverPlan.STATE_COMPLETED
    plan.reason = ""
    plan.opportunity_count = int(plan.opportunity_count or 0) + int(result.get("opportunityCount") or 0)
    plan.active_opportunity_count = int(plan.active_opportunity_count or 0) + int(
        result.get("activeOpportunityCount") or 0
    )
    plan.deleted_opportunity_count = int(plan.deleted_opportunity_count or 0) + int(
        result.get("deletedOpportunityCount") or 0
    )
    plan.handover_counts = _accumulated_handover_counts(plan, result)
    plan.departure_detected_at = plan.departure_detected_at or now
    plan.completed_at = now
    plan.save()


def _format_counts(counts: dict[str, int]) -> str:
    parts = []
    for count_key, _model, _field_name, label in OWNER_FIELDS:
        parts.append(f"{label}{int(counts.get(count_key) or 0)}")
    return "、".join(parts)


def _raise_for_unresolved(previews: list[HandoverPreview]) -> None:
    unresolved = [preview for preview in previews if preview.error]
    if not unresolved:
        return
    details = "\n".join(
        f"- {preview.source_name} ({preview.source_user_id})：{preview.error}"
        for preview in unresolved
    )
    raise CommandError(f"交接预检失败，未修改任何数据：\n{details}")


def _completed_handover_replacements(
    previews: list[HandoverPreview],
    inactive_user_ids: set[str],
    explicit_mappings: dict[str, str],
) -> dict[str, str]:
    active_user_ids = set(
        Employee.objects.filter(
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).values_list("user_id", flat=True)
    )
    replacements = {
        _text(plan.employee_user_id): _text(plan.leader_user_id)
        for plan in CrmSalesDepartureHandoverPlan.objects.select_for_update()
        .filter(
            employee_user_id__in=inactive_user_ids,
            state=CrmSalesDepartureHandoverPlan.STATE_COMPLETED,
        )
        .exclude(leader_user_id="")
        if _text(plan.leader_user_id) in active_user_ids
    }
    replacements.update({
        preview.source_user_id: preview.target_user_id
        for preview in previews
        if preview.target_user_id in active_user_ids
    })
    replacements.update({
        source_user_id: target_user_id
        for source_user_id, target_user_id in explicit_mappings.items()
        if source_user_id in inactive_user_ids and target_user_id in active_user_ids
    })
    return replacements


def _save_cleanup_only_mapping(source_user_id: str, target_user_id: str) -> None:
    employees = Employee.objects.in_bulk(
        [source_user_id, target_user_id],
        field_name="user_id",
    )
    source = employees[source_user_id]
    target = employees[target_user_id]
    preview = HandoverPreview(
        source_user_id=source.user_id,
        source_name=_text(source.name) or source.user_id,
        target_user_id=target.user_id,
        target_name=_text(target.name) or target.user_id,
        department_ids=(),
        department_names=(),
        counts={count_key: 0 for count_key, *_rest in OWNER_FIELDS},
    )
    _save_completed_plan(preview, {})
    if source.handover_user_id != target.user_id:
        source.handover_user_id = target.user_id
        source.save(update_fields=["handover_user_id", "updated_at"])


class Command(BaseCommand):
    help = "Preview or transfer all CRM records owned by inactive salespeople to their unique active group leaders."

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Apply the handover. Without this option the command is read-only.",
        )
        parser.add_argument(
            "--mapping",
            action="append",
            default=[],
            metavar="SOURCE:TARGET",
            help=(
                "Explicitly map a verified inactive person to an active leader. "
                "Can be passed multiple times and also supports cleanup-only references."
            ),
        )

    def handle(self, *args, **options):
        explicit_mappings = _parse_explicit_mappings(options.get("mapping"))
        if not options.get("apply"):
            previews = build_handover_previews(explicit_mappings=explicit_mappings)
            _raise_for_unresolved(previews)
            inactive_count = Employee.objects.filter(status=Employee.STATUS_INACTIVE).count()
            if not previews and not explicit_mappings:
                self.stdout.write(
                    f"未发现仍持有当前业务数据的离职销售；"
                    f"全局离职当前引用清理范围{inactive_count}人；未修改数据。"
                )
                return
            self.stdout.write(f"CRM离职销售交接预览：{len(previews)}人")
            for preview in previews:
                departments = "、".join(preview.department_names) or "显式映射"
                self.stdout.write(
                    f"- {preview.source_name} ({preview.source_user_id}) -> "
                    f"{preview.target_name} ({preview.target_user_id})；"
                    f"销售组：{departments}；{_format_counts(preview.counts)}"
                )
            preview_source_ids = {preview.source_user_id for preview in previews}
            employee_names = dict(Employee.objects.filter(
                user_id__in=set(explicit_mappings) | set(explicit_mappings.values()),
            ).values_list("user_id", "name"))
            for source_user_id, target_user_id in sorted(explicit_mappings.items()):
                if source_user_id in preview_source_ids:
                    continue
                self.stdout.write(
                    f"- 仅清理映射：{employee_names.get(source_user_id) or source_user_id} "
                    f"({source_user_id}) -> {employee_names.get(target_user_id) or target_user_id} "
                    f"({target_user_id})"
                )
            self.stdout.write(
                f"全局离职当前引用清理范围：{inactive_count}人。"
                "预览完成，未修改数据。确认后使用 --apply 执行。"
            )
            return

        with transaction.atomic():
            previews = build_handover_previews(
                lock=True,
                explicit_mappings=explicit_mappings,
            )
            _raise_for_unresolved(previews)
            inactive_user_ids = set(
                Employee.objects.select_for_update()
                .filter(status=Employee.STATUS_INACTIVE)
                .values_list("user_id", flat=True)
            )
            replacements = _completed_handover_replacements(
                previews,
                inactive_user_ids,
                explicit_mappings,
            )
            # Clean all inactive references in one pass. Cleaning one source at
            # a time can make sales-org validation fail on the next inactive
            # source that has not been removed yet.
            cleanup_result = cleanup_inactive_current_references(
                inactive_user_ids,
                replacements=replacements,
            )
            results = []
            for preview in previews:
                result = handover_departed_sales_business(
                    preview.source_user_id,
                    preview.target_user_id,
                    actor_user_id="handover_inactive_crm_sales",
                    expected_counts=preview.counts,
                )
                _save_completed_plan(preview, result)
                results.append(result)
            preview_source_ids = {preview.source_user_id for preview in previews}
            for source_user_id, target_user_id in explicit_mappings.items():
                if source_user_id not in preview_source_ids:
                    _save_cleanup_only_mapping(source_user_id, target_user_id)

        if not previews:
            self.stdout.write(self.style.SUCCESS(
                f"未发现仍持有当前业务数据的离职销售；"
                f"已清理{len(inactive_user_ids)}名离职人员的当前引用。"
            ))
            return
        total_count = sum(
            sum(int(result.get(count_key) or 0) for count_key, *_rest in OWNER_FIELDS)
            for result in results
        )
        self.stdout.write(self.style.SUCCESS(
            f"CRM离职销售交接完成：{len(previews)}人，当前业务记录{total_count}条，"
            f"全局离职当前引用清理{len(inactive_user_ids)}人，"
            f"影响项{sum(value for value in cleanup_result.values() if isinstance(value, int) and not isinstance(value, bool))}条。"
        ))
