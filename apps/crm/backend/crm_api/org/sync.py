from __future__ import annotations

import logging
from datetime import datetime

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from ..auth.org_client import (
    AuthOrgClientError,
    fetch_departure_history,
    get_auth_organization_revision,
    get_auth_organization_snapshot,
)
from ..crm.permissions import build_crm_sales_org_scope, invalidate_crm_sales_org_scope_cache
from ..crm.sales_org_repair import sync_sales_member_metadata
from ..models import (
    CrmContract,
    CrmCustomer,
    CrmExpenseAllocation,
    CrmOpportunity,
    CrmOrganizationSyncState,
    CrmSalesDepartureHandoverPlan,
    Department,
    DepartmentEmployee,
    Employee,
)
from .handover import (
    cleanup_inactive_current_references,
    handover_departed_sales_business,
    release_departed_customer_owners,
    sales_department_leader_map,
    sales_group_leader_handover_map,
)


CRM_CUSTOM_DEPARTMENT_ID_BASE = 900_000_000_000


AUTH_ORG_SYNC_TTL_SECONDS = 300
AUTH_ORG_SYNC_STATE_KEY = CrmOrganizationSyncState.AUTH_STATE_KEY
logger = logging.getLogger(__name__)


def _text(value) -> str:
    return str(value or "").strip()


def _department_id(row: dict) -> int | None:
    try:
        return int(row.get("deptId") or row.get("dept_id") or row.get("id"))
    except (TypeError, ValueError):
        return None


def _parent_department_id(row: dict) -> int | None:
    value = row.get("parentDeptId", row.get("parent_dept_id"))
    if value in {None, ""}:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _employee_datetime(value) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = parse_datetime(_text(value))
    if parsed is not None and timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


def sync_auth_organization_snapshot(
    department_rows: list[dict],
    employee_rows: list[dict],
    *,
    apply_departure_handover: bool = False,
    missing_employee_statuses: dict[str, str] | None = None,
) -> dict:
    departments = {
        department_id: row
        for row in department_rows
        if isinstance(row, dict) and (department_id := _department_id(row)) is not None
    }
    employees = {
        user_id: row
        for row in employee_rows
        if isinstance(row, dict) and (user_id := _text(row.get("userId") or row.get("user_id") or row.get("id")))
    }
    relation_keys: set[tuple[int, str]] = set()
    opportunity_handovers: list[dict] = []
    opportunity_handover_skipped: list[dict] = []
    inactive_cleanup: dict = {}
    customer_public_pool: dict = {}
    member_metadata_transfers: dict = {}

    with transaction.atomic():
        existing_employees = {
            employee.user_id: employee
            for employee in Employee.objects.select_for_update().all().order_by("user_id")
        }
        # Search is an enabled-department directory, not an employment roster.
        # Only explicit Auth status checks may turn an absent employee inactive.
        verified_missing_statuses = {
            user_id: status
            for user_id, status in (missing_employee_statuses or {}).items()
            if user_id in existing_employees and user_id not in employees
            and status in {Employee.STATUS_ACTIVE, Employee.STATUS_INACTIVE}
        }
        if apply_departure_handover:
            invalidate_crm_sales_org_scope_cache()
            sales_scope_before_sync = build_crm_sales_org_scope()
        else:
            sales_scope_before_sync = {}
        sales_user_ids_before_sync = set(sales_scope_before_sync.get("user_ids") or set())
        leader_handover_map = sales_group_leader_handover_map(sales_scope_before_sync)
        incoming_status_by_user_id = {}
        for user_id, row in employees.items():
            existing_employee = existing_employees.get(user_id)
            status = _text(row.get("status"))
            account_status = _text(row.get("accountStatus") or row.get("account_status"))
            incoming_status_by_user_id[user_id] = (
                status
                if status in {Employee.STATUS_ACTIVE, Employee.STATUS_INACTIVE}
                else getattr(existing_employee, "status", Employee.STATUS_INACTIVE),
                account_status
                if account_status in {Employee.ACCOUNT_ENABLED, Employee.ACCOUNT_DISABLED}
                else getattr(existing_employee, "account_status", Employee.ACCOUNT_DISABLED),
            )
        for user_id, status in verified_missing_statuses.items():
            incoming_status_by_user_id[user_id] = (
                status,
                Employee.ACCOUNT_DISABLED if status == Employee.STATUS_INACTIVE
                else existing_employees[user_id].account_status,
            )
        departing_user_ids = {
            user_id
            for user_id, employee in existing_employees.items()
            if employee.status == Employee.STATUS_ACTIVE
            and incoming_status_by_user_id.get(
                user_id,
                (employee.status, employee.account_status),
            )[0] == Employee.STATUS_INACTIVE
        }
        handover_plan_time = timezone.now()
        department_name_by_id = sales_scope_before_sync.get("department_name_by_id") or {}
        employee_department_ids = sales_scope_before_sync.get("employee_department_ids") or {}
        for source_user_id in sorted(sales_user_ids_before_sync):
            source = existing_employees.get(source_user_id)
            target_user_id = leader_handover_map.get(source_user_id, "")
            target = existing_employees.get(target_user_id)
            department_ids = sorted(int(value) for value in employee_department_ids.get(source_user_id, set()))
            is_departing = source_user_id in departing_user_ids
            if target_user_id:
                state = (
                    CrmSalesDepartureHandoverPlan.STATE_PENDING
                    if is_departing
                    else CrmSalesDepartureHandoverPlan.STATE_READY
                )
                reason = ""
            else:
                state = CrmSalesDepartureHandoverPlan.STATE_ATTENTION
                reason = "离职前所在销售组没有唯一组长" if is_departing else "当前销售组没有唯一组长"
            CrmSalesDepartureHandoverPlan.objects.update_or_create(
                employee_user_id=source_user_id,
                defaults={
                    "employee_name": _text(getattr(source, "name", "")),
                    "leader_user_id": target_user_id,
                    "leader_name": _text(getattr(target, "name", "")),
                    "department_ids": department_ids,
                    "department_names": [
                        _text(department_name_by_id.get(department_id))
                        for department_id in department_ids
                        if _text(department_name_by_id.get(department_id))
                    ],
                    "state": state,
                    "reason": reason,
                    "departure_detected_at": handover_plan_time if is_departing else None,
                    "completed_at": None,
                },
            )

        for department_id, row in departments.items():
            Department.objects.update_or_create(
                dept_id=department_id,
                defaults={
                    "name": _text(row.get("name")) or str(department_id),
                    "manager_user_id": _text(row.get("managerUserId") or row.get("manager_user_id")),
                    "parent_dept_id": _parent_department_id(row),
                },
            )

        for user_id, row in employees.items():
            status, account_status = incoming_status_by_user_id[user_id]
            incoming_handover_user_id = _text(row.get("handoverUserId") or row.get("handover_user_id"))
            existing_employee = existing_employees.get(user_id)
            handover_user_id = incoming_handover_user_id
            if (
                existing_employee is not None
                and existing_employee.status == Employee.STATUS_INACTIVE
                and status == Employee.STATUS_INACTIVE
                and _text(existing_employee.handover_user_id)
            ):
                handover_user_id = _text(existing_employee.handover_user_id)
            Employee.objects.update_or_create(
                user_id=user_id,
                defaults={
                    "name": _text(row.get("rawName") or row.get("name")) or user_id,
                    "pinyin": _text(row.get("pinyin")),
                    "pinyin_initials": _text(row.get("pinyinInitials")),
                    "avatar_url": _text(row.get("avatarUrl") or row.get("avatar_url")),
                    "status": status,
                    "account_status": account_status,
                    "handover_user_id": handover_user_id,
                    "create_time": _employee_datetime(row.get("createTime") or row.get("create_time")),
                },
            )
            for department in row.get("departments") if isinstance(row.get("departments"), list) else []:
                if not isinstance(department, dict):
                    continue
                department_id = _department_id(department)
                if department_id in departments:
                    relation_keys.add((int(department_id), user_id))

        # Replace only Auth memberships. Missing people retain their local
        # identity/history, but must not inherit access through stale departments.
        DepartmentEmployee.objects.filter(
            department_id__lt=CRM_CUSTOM_DEPARTMENT_ID_BASE,
        ).delete()
        DepartmentEmployee.objects.bulk_create([
            DepartmentEmployee(department_id=department_id, employee_id=user_id)
            for department_id, user_id in sorted(relation_keys)
        ])
        confirmed_departures = {
            user_id for user_id, status in verified_missing_statuses.items()
            if status == Employee.STATUS_INACTIVE
        }
        Employee.objects.filter(user_id__in=confirmed_departures).update(
            status=Employee.STATUS_INACTIVE,
            account_status=Employee.ACCOUNT_DISABLED,
        )
        member_metadata_transfers = sync_sales_member_metadata()

        owned_source_user_ids: set[str] = set()
        if apply_departure_handover:
            for model, field_name in (
                (CrmCustomer, "owner_user_id"),
                (CrmOpportunity, "owner_user_id"),
                (CrmContract, "owner_user_id"),
                (CrmExpenseAllocation, "salesperson_user_id"),
            ):
                owned_source_user_ids.update(
                    _text(value)
                    for value in model.objects.exclude(**{field_name: ""})
                    .values_list(field_name, flat=True)
                    .distinct()
                    if _text(value)
                )

        if apply_departure_handover:
            # A member may leave the enabled directory before actually leaving
            # employment. Keep using the previously recorded group/leader plan
            # once Auth later confirms departure, even if no longer in scope.
            CrmSalesDepartureHandoverPlan.objects.filter(
                employee_user_id__in=departing_user_ids,
                state=CrmSalesDepartureHandoverPlan.STATE_READY,
            ).update(
                state=CrmSalesDepartureHandoverPlan.STATE_PENDING,
                departure_detected_at=handover_plan_time,
                updated_at=handover_plan_time,
            )
            invalidate_crm_sales_org_scope_cache()
            current_sales_scope = build_crm_sales_org_scope()
            # Do not retain a scope assembled from uncommitted organization rows.
            invalidate_crm_sales_org_scope_cache()
            current_department_leaders = sales_department_leader_map(current_sales_scope)
            current_employees = {
                employee.user_id: employee
                for employee in Employee.objects.all()
            }
            inactive_source_user_ids = {
                employee.user_id
                for employee in current_employees.values()
                if employee.status == Employee.STATUS_INACTIVE
            }
            plans_to_revalidate = list(
                CrmSalesDepartureHandoverPlan.objects.select_for_update()
                .filter(employee_user_id__in=inactive_source_user_ids)
                .filter(
                    Q(state__in=[
                        CrmSalesDepartureHandoverPlan.STATE_PENDING,
                        CrmSalesDepartureHandoverPlan.STATE_ATTENTION,
                    ])
                    | Q(
                        state=CrmSalesDepartureHandoverPlan.STATE_COMPLETED,
                        employee_user_id__in=owned_source_user_ids,
                    )
                )
            )
            for plan in plans_to_revalidate:
                raw_department_ids = plan.department_ids if isinstance(plan.department_ids, list) else []
                department_ids = {
                    int(value)
                    for value in raw_department_ids
                    if str(value or "").strip().isdigit()
                }
                current_leaders = {
                    current_department_leaders[department_id]
                    for department_id in department_ids
                    if department_id in current_department_leaders
                }
                all_departments_resolved = bool(department_ids) and all(
                    department_id in current_department_leaders
                    for department_id in department_ids
                )
                leader_user_id = next(iter(current_leaders)) if len(current_leaders) == 1 else ""
                leader = current_employees.get(leader_user_id)
                leader_is_available = bool(
                    leader
                    and leader_user_id != plan.employee_user_id
                    and leader.status == Employee.STATUS_ACTIVE
                    and leader.account_status == Employee.ACCOUNT_ENABLED
                )
                if all_departments_resolved and leader_is_available:
                    plan.leader_user_id = leader_user_id
                    plan.leader_name = leader.name
                    plan.state = CrmSalesDepartureHandoverPlan.STATE_PENDING
                    plan.reason = ""
                else:
                    plan.leader_user_id = ""
                    plan.leader_name = ""
                    plan.state = CrmSalesDepartureHandoverPlan.STATE_ATTENTION
                    plan.reason = "当前销售组没有唯一且在职启用的组长"
                    Employee.objects.filter(user_id=plan.employee_user_id).update(
                        handover_user_id="",
                    )
                    if plan.employee_user_id in owned_source_user_ids:
                        skipped = {
                            "sourceUserId": plan.employee_user_id,
                            "sourceName": plan.employee_name,
                            "reason": plan.reason,
                        }
                        opportunity_handover_skipped.append(skipped)
                        logger.warning(
                            "CRM departure opportunity handover skipped: source_user_id=%s source_name=%s reason=%s",
                            skipped["sourceUserId"],
                            skipped["sourceName"],
                            skipped["reason"],
                        )
                plan.save(update_fields=[
                    "leader_user_id",
                    "leader_name",
                    "state",
                    "reason",
                    "updated_at",
                ])

        pending_plans = (
            list(
                CrmSalesDepartureHandoverPlan.objects.select_for_update()
                .filter(state=CrmSalesDepartureHandoverPlan.STATE_PENDING)
                .exclude(leader_user_id="")
            )
            if apply_departure_handover
            else []
        )
        pending_target_user_ids = {
            _text(plan.leader_user_id)
            for plan in pending_plans
            if _text(plan.leader_user_id)
        }
        active_targets = {
            employee.user_id: employee
            for employee in Employee.objects.filter(
                user_id__in=pending_target_user_ids,
                status=Employee.STATUS_ACTIVE,
                account_status=Employee.ACCOUNT_ENABLED,
            ).only("user_id")
        }
        inactive_source_user_ids = set(
            Employee.objects.filter(
                user_id__in=[plan.employee_user_id for plan in pending_plans],
                status=Employee.STATUS_INACTIVE,
            ).values_list("user_id", flat=True)
        )
        for plan in sorted(pending_plans, key=lambda item: item.employee_user_id):
            source_user_id = plan.employee_user_id
            target_user_id = _text(plan.leader_user_id)
            if source_user_id not in inactive_source_user_ids:
                continue
            if target_user_id not in active_targets:
                continue
            result = handover_departed_sales_business(
                source_user_id,
                target_user_id,
            )
            opportunity_handovers.append(result)
            plan.state = CrmSalesDepartureHandoverPlan.STATE_COMPLETED
            plan.reason = ""
            plan.opportunity_count = int(plan.opportunity_count or 0) + int(result["opportunityCount"])
            plan.active_opportunity_count = int(plan.active_opportunity_count or 0) + int(
                result["activeOpportunityCount"]
            )
            plan.deleted_opportunity_count = int(plan.deleted_opportunity_count or 0) + int(
                result["deletedOpportunityCount"]
            )
            accumulated_counts = dict(plan.handover_counts or {})
            for key, value in result.items():
                if key.endswith("Count") and isinstance(value, int) and not isinstance(value, bool):
                    accumulated_counts[key] = int(accumulated_counts.get(key) or 0) + value
            plan.handover_counts = accumulated_counts
            plan.completed_at = timezone.now()
            plan.save(update_fields=[
                "state",
                "reason",
                "opportunity_count",
                "active_opportunity_count",
                "deleted_opportunity_count",
                "handover_counts",
                "completed_at",
                "updated_at",
            ])

        if apply_departure_handover:
            # Valid group-leader handovers have completed above. Customers
            # must not wait under a departed owner when no recipient exists.
            customer_public_pool = release_departed_customer_owners()
            all_inactive_user_ids = set(
                Employee.objects.filter(status=Employee.STATUS_INACTIVE)
                .values_list("user_id", flat=True)
            )
            active_user_ids = set(
                Employee.objects.filter(
                    status=Employee.STATUS_ACTIVE,
                    account_status=Employee.ACCOUNT_ENABLED,
                ).values_list("user_id", flat=True)
            )
            completed_plans = CrmSalesDepartureHandoverPlan.objects.filter(
                employee_user_id__in=all_inactive_user_ids,
                state=CrmSalesDepartureHandoverPlan.STATE_COMPLETED,
            ).exclude(leader_user_id="")
            inactive_replacements = {
                plan.employee_user_id: plan.leader_user_id
                for plan in completed_plans
                if plan.leader_user_id in active_user_ids
            }
            inactive_cleanup = cleanup_inactive_current_references(
                all_inactive_user_ids,
                replacements=inactive_replacements,
                sanitize_sales_org=False,
            )

        transaction.on_commit(invalidate_crm_sales_org_scope_cache)
        from ..crm.attendance_management import sync_attendance_roster
        transaction.on_commit(sync_attendance_roster)

    return {
        "departmentCount": len(departments),
        "employeeCount": len(employees),
        "relationCount": len(relation_keys),
        "opportunityHandoverCount": sum(
            int(item.get("opportunityCount") or 0)
            for item in opportunity_handovers
        ),
        "opportunityHandovers": opportunity_handovers,
        "opportunityHandoverSkipped": opportunity_handover_skipped,
        "inactiveCleanup": inactive_cleanup,
        "customerPublicPool": customer_public_pool,
        "memberMetadataTransfers": member_metadata_transfers,
        "directoryAbsentActiveUserIds": sorted(
            user_id for user_id, status in verified_missing_statuses.items()
            if status == Employee.STATUS_ACTIVE
        ),
    }


def refresh_auth_organization_snapshot(*, force: bool = False, check_revision: bool = False) -> dict:
    requested_at = timezone.now()
    states = CrmOrganizationSyncState.objects.filter(state_key=AUTH_ORG_SYNC_STATE_KEY)
    observed_revision = None
    if not force:
        current = states.values_list("org_revision", "synced_at").first()
        revision, synced_at = current or (None, None)
        if synced_at and (requested_at - synced_at).total_seconds() < AUTH_ORG_SYNC_TTL_SECONDS:
            if check_revision:
                observed_revision = get_auth_organization_revision()
            if not check_revision or observed_revision == revision:
                return {"refreshed": False, "orgRevision": revision}

    with transaction.atomic():
        state, _created = CrmOrganizationSyncState.objects.select_for_update().get_or_create(
            state_key=AUTH_ORG_SYNC_STATE_KEY,
        )
        if state.synced_at:
            elapsed = (requested_at - state.synced_at).total_seconds()
            max_age = 0 if force else AUTH_ORG_SYNC_TTL_SECONDS
            same_revision = observed_revision is None or state.org_revision == observed_revision
            if (elapsed <= 0 or elapsed < max_age) and same_revision:
                return {"refreshed": False, "orgRevision": state.org_revision}
        department_rows, employee_rows, org_revision = get_auth_organization_snapshot()
        # Reconcile employment separately from directory visibility. Known
        # active people outside the enabled scope must neither block the whole
        # snapshot nor trigger a departure handover.
        incoming_ids = {
            _text(row.get("userId") or row.get("user_id") or row.get("id"))
            for row in employee_rows if isinstance(row, dict)
        }
        missing_active_ids = list(
            Employee.objects.filter(status=Employee.STATUS_ACTIVE)
            .exclude(user_id__in=incoming_ids).order_by("user_id").values_list("user_id", flat=True)
        )
        missing_statuses = {}
        if missing_active_ids:
            histories = fetch_departure_history(missing_active_ids, expected_revision=org_revision)
            missing_statuses = {
                row["userId"]: row["status"] for row in histories
                if row.get("found") is True
                and row.get("status") in {Employee.STATUS_ACTIVE, Employee.STATUS_INACTIVE}
            }
            if set(missing_statuses) != set(missing_active_ids):
                raise AuthOrgClientError("组织目录存在身份待核实的人员，已暂停自动交接并保留原组织快照")
        result = sync_auth_organization_snapshot(
            department_rows,
            employee_rows,
            apply_departure_handover=True,
            missing_employee_statuses=missing_statuses,
        )
        state.org_revision = max(0, int(org_revision or 0))
        state.synced_at = timezone.now()
        state.save(update_fields=["org_revision", "synced_at", "updated_at"])
        return {
            "refreshed": True,
            "departments": department_rows,
            "employees": employee_rows,
            "orgRevision": org_revision,
            **result,
        }
