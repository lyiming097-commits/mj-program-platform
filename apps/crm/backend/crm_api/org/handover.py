from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
import logging

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from ..crm.customer_personnel import personnel_snapshot, retain_customer_personnel, ensure_customer_owner_participant

from ..models import (
    CrmAttendanceGroupSetting,
    CrmConfigurationRevision,
    CrmContract,
    CrmCustomer,
    CrmExpenseAllocation,
    CrmHistoryLog,
    CrmOpportunity,
    CrmOpportunityStar,
    CrmPermissionRule,
    CrmProcurementAnnouncement,
    CrmProcurementAnnouncementRecipient,
    CrmProcurementUserRule,
    CrmSalesDepartureHandoverPlan,
    CrmSalesOrgSetting,
    CrmSalespersonPlannedRegion,
    Employee,
)


SYSTEM_ACTOR_NAME = "系统"
SALES_GROUP_LEADER_LEVEL = "组长"
logger = logging.getLogger(__name__)


def _text(value) -> str:
    return str(value or "").strip()


def sales_department_leader_map(scope: dict) -> dict[int, str]:
    """Return CRM sales departments that currently have exactly one leader."""
    department_user_ids = scope.get("department_user_ids") or {}
    employee_department_members = scope.get("employee_department_members") or {}
    result: dict[int, str] = {}

    for raw_department_id, raw_user_ids in department_user_ids.items():
        department_id = int(raw_department_id)
        user_ids = {_text(user_id) for user_id in raw_user_ids if _text(user_id)}
        leader_user_ids = {
            user_id
            for user_id in user_ids
            if _text(
                (employee_department_members.get(user_id) or {})
                .get(department_id, {})
                .get("memberLevel")
            ) == SALES_GROUP_LEADER_LEVEL
        }
        if len(leader_user_ids) == 1:
            result[department_id] = next(iter(leader_user_ids))
    return result


def sales_group_leader_handover_map(scope: dict) -> dict[str, str]:
    """Return members whose CRM sales groups resolve to one unique leader."""
    department_user_ids = scope.get("department_user_ids") or {}
    department_leaders = sales_department_leader_map(scope)
    candidates_by_user: dict[str, set[str]] = defaultdict(set)
    unresolved_user_ids: set[str] = set()

    for raw_department_id, raw_user_ids in department_user_ids.items():
        department_id = int(raw_department_id)
        user_ids = {_text(user_id) for user_id in raw_user_ids if _text(user_id)}
        leader_user_id = department_leaders.get(department_id)
        if not leader_user_id:
            unresolved_user_ids.update(user_ids)
            continue
        for user_id in user_ids - {leader_user_id}:
            candidates_by_user[user_id].add(leader_user_id)

    return {
        user_id: next(iter(candidate_ids))
        for user_id, candidate_ids in candidates_by_user.items()
        if user_id not in unresolved_user_ids and len(candidate_ids) == 1
    }


def _invalidate_crm_handover_caches() -> None:
    # Imported lazily because crm.views imports the organization sync module.
    try:
        from ..crm.views import _bump_crm_default_cache_versions

        _bump_crm_default_cache_versions()
    except Exception:
        logger.exception("CRM cache invalidation failed after departure handover")


def _unique_strings(values) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values if isinstance(values, (list, tuple)) else []:
        normalized = _text(value)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


def release_departed_customer_owners() -> dict[str, int]:
    """After valid handovers, release remaining departed owners to the pool.

    An absent employee ID already means public pool. Archive any legacy name
    there as well, without guessing an employee from that name. Disabled but
    still employed accounts are not departures. Include deleted customers so
    restoring one cannot restore a departed owner.
    """
    counts = {
        "releasedCustomerCount": 0,
        "releasedActiveCustomerCount": 0,
        "releasedDeletedCustomerCount": 0,
        "archivedPublicOwnerNameCount": 0,
    }
    with transaction.atomic():
        departed_ids = Employee.objects.filter(
            status=Employee.STATUS_INACTIVE,
        ).values_list("user_id", flat=True)
        customers = list(
            CrmCustomer.objects.select_for_update()
            .filter(Q(owner_user_id__in=departed_ids) | (Q(owner_user_id="") & ~Q(owner="")))
            .order_by("customer_id")
        )
        person_ids = {
            user_id for customer in customers
            for user_id in [customer.owner_user_id, *(customer.participant_user_ids or [])]
            if user_id
        }
        employees = {
            employee.user_id: employee
            for employee in Employee.objects.filter(user_id__in=person_ids)
        }
        plans = {
            plan.employee_user_id: plan
            for plan in CrmSalesDepartureHandoverPlan.objects.filter(employee_user_id__in=person_ids)
        }
        now = timezone.now()
        histories = []
        for customer in customers:
            previous = personnel_snapshot(customer)
            if customer.owner_user_id:
                reason = "离职业务员无有效接收人，客户转入公海"
                counts["releasedCustomerCount"] += 1
                counts["releasedActiveCustomerCount" if customer.deleted_at is None else "releasedDeletedCustomerCount"] += 1
            else:
                reason = "公海客户原业务员姓名归档"
                counts["archivedPublicOwnerNameCount"] += 1
            customer.owner_user_id = ""
            customer.owner = ""
            retain_customer_personnel(
                customer, previous=previous, reason=reason, employees=employees, plans=plans,
            )
            customer.updated_at = now
            histories.append(CrmHistoryLog(
                module=CrmHistoryLog.MODULE_CUSTOMER,
                target_id=customer.customer_id,
                target_name=customer.name,
                action="transfer",
                summary=(
                    f"{reason}「{customer.name}」\n"
                    f"【业务员】{previous['owner'] or previous['owner_user_id']} > 公海（未分配）"
                ),
                actor_name=SYSTEM_ACTOR_NAME,
            ))
        if customers:
            CrmCustomer.objects.bulk_update(
                customers, ["owner_user_id", "owner", "historical_personnel", "updated_at"],
                batch_size=200,
            )
            CrmHistoryLog.objects.bulk_create(histories, batch_size=200)
            transaction.on_commit(_invalidate_crm_handover_caches)
    return counts


def _replace_participant_references(
    model,
    inactive_user_ids: set[str],
    replacements: dict[str, str],
    employee_names: dict[str, str],
) -> int:
    if not inactive_user_ids:
        return 0
    changed = []
    now = timezone.now()
    rows = model.objects.select_for_update().exclude(participant_user_ids=[]).order_by(model._meta.pk.name)
    for item in rows:
        current_ids = _unique_strings(item.participant_user_ids)
        if not (set(current_ids) & inactive_user_ids):
            continue
        before_personnel = personnel_snapshot(item) if model == CrmCustomer else None
        user_ids, names = _replace_user_pairs(
            item.participant_user_ids,
            item.participants,
            inactive_user_ids,
            replacements,
            employee_names,
        )
        item.participants = names
        item.participant_user_ids = user_ids
        if model == CrmCustomer:
            ensure_customer_owner_participant(item)
            retain_customer_personnel(item, previous=before_personnel, reason="离职参与人员交接")
        item.updated_at = now
        changed.append(item)
    if changed:
        model.objects.bulk_update(
            changed,
            ["participants", "participant_user_ids", "updated_at"] + (["historical_personnel"] if model == CrmCustomer else []),
            batch_size=200,
        )
    return len(changed)


def _user_pairs(ids, names) -> list[tuple[str, str]]:
    raw_ids = ids if isinstance(ids, list) else []
    raw_names = names if isinstance(names, list) else []
    result: list[tuple[str, str]] = []
    seen: set[str] = set()
    for index, raw_user_id in enumerate(raw_ids):
        user_id = _text(raw_user_id)
        if not user_id or user_id in seen:
            continue
        seen.add(user_id)
        name = _text(raw_names[index] if index < len(raw_names) else "") or user_id
        result.append((user_id, name))
    return result


def _replace_user_pairs(
    ids,
    names,
    inactive_user_ids: set[str],
    replacements: dict[str, str],
    employee_names: dict[str, str],
) -> tuple[list[str], list[str]]:
    result: list[tuple[str, str]] = []
    seen: set[str] = set()
    for user_id, name in _user_pairs(ids, names):
        if user_id in inactive_user_ids:
            user_id = _text(replacements.get(user_id))
            if not user_id:
                continue
            name = employee_names.get(user_id, user_id)
        if user_id in seen:
            continue
        seen.add(user_id)
        result.append((user_id, name))
    return [user_id for user_id, _name in result], [name for _user_id, name in result]


def _transfer_procurement_recipients(
    inactive_user_ids: set[str],
    replacements: dict[str, str],
    employee_names: dict[str, str],
) -> dict[str, int]:
    transferred = 0
    removed = 0
    affected_announcement_ids: set[str] = set()
    suppressed_pending_pairs: set[tuple[str, str]] = set()
    pending_rows = list(
        CrmProcurementAnnouncementRecipient.objects.select_for_update()
        .filter(
            user_id__in=inactive_user_ids,
            status=CrmProcurementAnnouncementRecipient.STATUS_PENDING,
        )
        .order_by("announcement_id", "user_id", "pk")
    )
    for row in pending_rows:
        source_user_id = _text(row.user_id)
        target_user_id = _text(replacements.get(source_user_id))
        affected_announcement_ids.add(str(row.announcement_id))
        if not target_user_id:
            row.delete()
            removed += 1
            continue
        existing = (
            CrmProcurementAnnouncementRecipient.objects.select_for_update()
            .filter(announcement_id=row.announcement_id, user_id=target_user_id)
            .exclude(pk=row.pk)
            .first()
        )
        if existing is not None:
            if existing.status != CrmProcurementAnnouncementRecipient.STATUS_PENDING:
                suppressed_pending_pairs.add((str(row.announcement_id), target_user_id))
            row.delete()
        else:
            row.user_id = target_user_id
            row.user_name = employee_names.get(target_user_id, target_user_id)
            row.save(update_fields=["user_id", "user_name", "updated_at"])
        transferred += 1

    pool_rows = list(CrmProcurementAnnouncement.objects.select_for_update().all().order_by("announcement_id"))
    changed_pool_rows = []
    for item in pool_rows:
        current_related_ids = _unique_strings(item.related_user_ids)
        current_pending_ids = _unique_strings(item.pending_user_ids)
        if not (set(current_related_ids + current_pending_ids) & inactive_user_ids):
            continue
        related_ids, related_names = _replace_user_pairs(
            item.related_user_ids,
            item.related_user_names,
            inactive_user_ids,
            replacements,
            employee_names,
        )
        pending_ids, pending_names = _replace_user_pairs(
            item.pending_user_ids,
            item.pending_user_names,
            inactive_user_ids,
            replacements,
            employee_names,
        )
        filtered_pending_pairs = [
            (user_id, name)
            for user_id, name in zip(pending_ids, pending_names)
            if (str(item.announcement_id), user_id) not in suppressed_pending_pairs
        ]
        pending_ids = [user_id for user_id, _name in filtered_pending_pairs]
        pending_names = [name for _user_id, name in filtered_pending_pairs]
        item.related_user_ids = related_ids
        item.related_user_names = related_names
        item.pending_user_ids = pending_ids
        item.pending_user_names = pending_names
        if not pending_ids and item.process_status == CrmProcurementAnnouncement.PROCESS_PENDING:
            item.process_status = CrmProcurementAnnouncement.PROCESS_INVALID
        changed_pool_rows.append(item)
        affected_announcement_ids.add(str(item.announcement_id))
    if changed_pool_rows:
        CrmProcurementAnnouncement.objects.bulk_update(
            changed_pool_rows,
            [
                "related_user_ids",
                "related_user_names",
                "pending_user_ids",
                "pending_user_names",
                "process_status",
            ],
            batch_size=200,
        )
    return {
        "procurementRecipientCount": transferred,
        "removedProcurementRecipientCount": removed,
        "procurementAnnouncementCount": len(affected_announcement_ids),
    }


def sanitize_sales_org_items(items, inactive_user_ids: set[str]) -> list[dict]:
    """Remove inactive people from every current sales-organization reference."""
    sanitized = deepcopy(items if isinstance(items, list) else [])
    for region in sanitized:
        if not isinstance(region, dict):
            continue
        supervisor_user_id = _text(region.get("supervisorUserId") or region.get("supervisor_user_id"))
        if supervisor_user_id in inactive_user_ids:
            region["supervisorUserId"] = ""
            region.pop("supervisor_user_id", None)
        departments = region.get("departments") if isinstance(region.get("departments"), list) else []
        for department in departments:
            if not isinstance(department, dict):
                continue
            sources = department.get("sources") if isinstance(department.get("sources"), list) else []
            department["sources"] = [
                source
                for source in sources
                if not (
                    isinstance(source, dict)
                    and _text(source.get("type")) == "employee"
                    and _text(source.get("targetId") or source.get("target_id")) in inactive_user_ids
                )
            ]
            excluded = department.get("excludedUserIds") if isinstance(department.get("excludedUserIds"), list) else []
            department["excludedUserIds"] = [
                user_id for user_id in _unique_strings(excluded) if user_id not in inactive_user_ids
            ]
            for mapping_key in ("memberLevels", "memberSalesGrades", "memberPlannedRegions"):
                mapping = department.get(mapping_key) if isinstance(department.get(mapping_key), dict) else {}
                department[mapping_key] = {
                    _text(user_id): value
                    for user_id, value in mapping.items()
                    if _text(user_id) and _text(user_id) not in inactive_user_ids
                }
            for mapping_key in ("memberMentors", "memberBusinessUsers"):
                mapping = department.get(mapping_key) if isinstance(department.get(mapping_key), dict) else {}
                department[mapping_key] = {
                    _text(user_id): _text(target_user_id)
                    for user_id, target_user_id in mapping.items()
                    if _text(user_id)
                    and _text(target_user_id)
                    and _text(user_id) not in inactive_user_ids
                    and _text(target_user_id) not in inactive_user_ids
                }
    return sanitized


def _advance_configuration_revision(key: str) -> None:
    state, _created = CrmConfigurationRevision.objects.select_for_update().get_or_create(key=key)
    state.revision = max(1, int(state.revision or 1)) + 1
    state.save(update_fields=["revision", "updated_at"])


def cleanup_inactive_current_references(
    inactive_user_ids,
    *,
    replacements: dict[str, str] | None = None,
    sanitize_sales_org: bool = True,
) -> dict:
    """Remove inactive people from current assignments while retaining audit rows."""
    normalized_inactive_user_ids = {_text(value) for value in inactive_user_ids if _text(value)}
    if not normalized_inactive_user_ids:
        return {}
    raw_replacements = replacements if isinstance(replacements, dict) else {}
    normalized_replacements = {
        _text(source_user_id): _text(target_user_id)
        for source_user_id, target_user_id in raw_replacements.items()
        if _text(source_user_id) in normalized_inactive_user_ids and _text(target_user_id)
    }
    target_user_ids = set(normalized_replacements.values())
    employee_names = {
        employee.user_id: employee.name or employee.user_id
        for employee in Employee.objects.filter(
            user_id__in=target_user_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        )
    }
    normalized_replacements = {
        source_user_id: target_user_id
        for source_user_id, target_user_id in normalized_replacements.items()
        if target_user_id in employee_names
    }

    with transaction.atomic():
        customer_participant_count = _replace_participant_references(
            CrmCustomer,
            normalized_inactive_user_ids,
            normalized_replacements,
            employee_names,
        )
        opportunity_participant_count = _replace_participant_references(
            CrmOpportunity,
            normalized_inactive_user_ids,
            normalized_replacements,
            employee_names,
        )
        cleared_solution_owner_count = CrmOpportunity.objects.filter(
            solution_owner_user_id__in=normalized_inactive_user_ids,
        ).update(solution_owner_user_id="", solution_owner_name="", updated_at=timezone.now())
        cleared_business_user_count = CrmContract.objects.filter(
            business_user_id__in=normalized_inactive_user_ids,
        ).update(business_user_id="", business_user_name="", updated_at=timezone.now())
        removed_star_count, _star_details = CrmOpportunityStar.objects.filter(
            user_id__in=normalized_inactive_user_ids,
        ).delete()
        removed_user_rule_count, _rule_details = CrmProcurementUserRule.objects.filter(
            user_id__in=normalized_inactive_user_ids,
        ).delete()
        removed_planned_region_count, _region_details = CrmSalespersonPlannedRegion.objects.filter(
            employee_id__in=normalized_inactive_user_ids,
        ).delete()
        removed_attendance_setting_count, _attendance_setting_details = (
            CrmAttendanceGroupSetting.objects.filter(
                employee_id__in=normalized_inactive_user_ids,
            ).delete()
        )
        removed_permission_rule_count, _permission_details = CrmPermissionRule.objects.filter(
            scope_type__in=[
                CrmPermissionRule.SCOPE_EMPLOYEE,
                CrmPermissionRule.SCOPE_EXCLUDED_EMPLOYEE,
            ],
            target_id__in=normalized_inactive_user_ids,
        ).delete()
        if removed_permission_rule_count:
            _advance_configuration_revision("permissions")

        procurement_counts = _transfer_procurement_recipients(
            normalized_inactive_user_ids,
            normalized_replacements,
            employee_names,
        )

        sales_org_changed = False
        if sanitize_sales_org:
            setting = CrmSalesOrgSetting.objects.select_for_update().filter(setting_key="default").first()
            if setting is not None:
                sanitized_items = sanitize_sales_org_items(setting.items, normalized_inactive_user_ids)
                if sanitized_items != setting.items:
                    from ..crm.permissions import replace_crm_sales_org_settings
                    from ..crm.sales_territories import project_legacy_settings

                    # Stored organization settings omit the independent territory
                    # projection. Supply it just as the organization editor does;
                    # personnel cleanup must not look like clearing active users'
                    # territories, or block the entire organization sync.
                    replace_crm_sales_org_settings(project_legacy_settings(sanitized_items))
                    _advance_configuration_revision("sales-org")
                    sales_org_changed = True

        transaction.on_commit(_invalidate_crm_handover_caches)

    return {
        "customerParticipantCount": customer_participant_count,
        "opportunityParticipantCount": opportunity_participant_count,
        "clearedSolutionOwnerCount": cleared_solution_owner_count,
        "clearedBusinessUserCount": cleared_business_user_count,
        "removedStarCount": removed_star_count,
        "removedProcurementUserRuleCount": removed_user_rule_count,
        "removedPlannedRegionCount": removed_planned_region_count,
        "removedAttendanceSettingCount": removed_attendance_setting_count,
        "removedPermissionRuleCount": removed_permission_rule_count,
        "salesOrgChanged": sales_org_changed,
        **procurement_counts,
    }


def handover_departed_sales_business(
    source_user_id: str,
    target_user_id: str,
    *,
    actor_user_id: str = "",
    actor_name: str = SYSTEM_ACTOR_NAME,
    expected_count: int | None = None,
    expected_counts: dict[str, int] | None = None,
) -> dict:
    """Move current sales ownership to an active group leader in one transaction."""
    normalized_source_user_id = _text(source_user_id)
    normalized_target_user_id = _text(target_user_id)
    if not normalized_source_user_id or not normalized_target_user_id:
        raise ValueError("交接人员不能为空")
    if normalized_source_user_id == normalized_target_user_id:
        raise ValueError("离职人员不能交接给自己")

    with transaction.atomic():
        locked_employees = {
            employee.user_id: employee
            for employee in Employee.objects.select_for_update()
            .filter(user_id__in=[normalized_source_user_id, normalized_target_user_id])
            .order_by("user_id")
        }
        source = locked_employees.get(normalized_source_user_id)
        target = locked_employees.get(normalized_target_user_id)
        if source is None or target is None:
            raise ValueError("交接人员不存在")
        if source.status != Employee.STATUS_INACTIVE:
            raise ValueError("只有离职销售的商机可以自动交接")
        if target.status != Employee.STATUS_ACTIVE or target.account_status != Employee.ACCOUNT_ENABLED:
            raise ValueError("接收组长必须在职且账号已启用")

        customers = list(
            CrmCustomer.objects.select_for_update()
            .filter(owner_user_id=normalized_source_user_id)
            .order_by("customer_id")
        )
        opportunities = list(
            CrmOpportunity.objects.select_for_update()
            .filter(owner_user_id=normalized_source_user_id)
            .order_by("opportunity_id")
        )
        contracts = list(
            CrmContract.objects.select_for_update()
            .filter(owner_user_id=normalized_source_user_id)
            .order_by("contract_id")
        )
        expense_allocations = list(
            CrmExpenseAllocation.objects.select_for_update()
            .filter(salesperson_user_id=normalized_source_user_id)
            .order_by("allocation_id")
        )
        if expected_count is not None and len(opportunities) != expected_count:
            raise ValueError(
                f"待交接商机数量已变化：预期{expected_count}条，实际{len(opportunities)}条"
            )
        actual_counts = {
            "customerCount": len(customers),
            "opportunityCount": len(opportunities),
            "contractCount": len(contracts),
            "expenseAllocationCount": len(expense_allocations),
        }
        for key, expected_value in (expected_counts or {}).items():
            if key in actual_counts and actual_counts[key] != int(expected_value):
                raise ValueError(
                    f"待交接{key}数量已变化：预期{int(expected_value)}条，实际{actual_counts[key]}条"
                )

        now = timezone.now()
        active_customer_count = 0
        deleted_customer_count = 0
        active_count = 0
        deleted_count = 0
        history_rows = []
        for customer in customers:
            if customer.deleted_at is None:
                active_customer_count += 1
            else:
                deleted_customer_count += 1
            before_personnel = personnel_snapshot(customer)
            customer.owner_user_id = target.user_id
            customer.owner = target.name
            ensure_customer_owner_participant(customer, employees={target.user_id: target})
            retain_customer_personnel(customer, previous=before_personnel, reason="离职业务员交接")
            customer.updated_at = now
            history_rows.append(CrmHistoryLog(
                module=CrmHistoryLog.MODULE_CUSTOMER,
                target_id=customer.customer_id,
                target_name=customer.name,
                action="transfer",
                summary=(
                    f"离职自动交接客户「{customer.name}」\n"
                    f"【业务员】{source.name} > {target.name}"
                ),
                actor_user_id=_text(actor_user_id),
                actor_name=_text(actor_name) or SYSTEM_ACTOR_NAME,
            ))
        for opportunity in opportunities:
            if opportunity.deleted_at is None:
                active_count += 1
            else:
                deleted_count += 1
            opportunity.owner_user_id = target.user_id
            opportunity.owner = target.name
            opportunity.updated_at = now
            history_rows.append(CrmHistoryLog(
                module=CrmHistoryLog.MODULE_OPPORTUNITY,
                target_id=opportunity.opportunity_id,
                target_name=opportunity.name,
                action="transfer",
                summary=(
                    f"离职自动交接商机「{opportunity.name}」\n"
                    f"【业务员】{source.name} > {target.name}"
                ),
                actor_user_id=_text(actor_user_id),
                actor_name=_text(actor_name) or SYSTEM_ACTOR_NAME,
            ))

        if customers:
            CrmCustomer.objects.bulk_update(
                customers,
                ["owner_user_id", "owner", "participants", "participant_user_ids", "historical_personnel", "updated_at"],
                batch_size=200,
            )
        if opportunities:
            CrmOpportunity.objects.bulk_update(
                opportunities,
                ["owner_user_id", "owner", "updated_at"],
                batch_size=200,
            )
        for contract in contracts:
            contract.owner_user_id = target.user_id
            contract.owner = target.name
            contract.updated_at = now
        if contracts:
            CrmContract.objects.bulk_update(
                contracts,
                ["owner_user_id", "owner", "updated_at"],
                batch_size=200,
            )
        for allocation in expense_allocations:
            allocation.salesperson_user_id = target.user_id
            allocation.salesperson_name = target.name
            allocation.updated_at = now
        if expense_allocations:
            CrmExpenseAllocation.objects.bulk_update(
                expense_allocations,
                ["salesperson_user_id", "salesperson_name", "updated_at"],
                batch_size=200,
            )
        if history_rows:
            CrmHistoryLog.objects.bulk_create(history_rows, batch_size=200)

        cleanup_counts = cleanup_inactive_current_references(
            {source.user_id},
            replacements={source.user_id: target.user_id},
        )

        if source.handover_user_id != target.user_id:
            source.handover_user_id = target.user_id
            source.save(update_fields=["handover_user_id", "updated_at"])

    return {
        "sourceUserId": source.user_id,
        "sourceName": source.name,
        "targetUserId": target.user_id,
        "targetName": target.name,
        "customerCount": len(customers),
        "activeCustomerCount": active_customer_count,
        "deletedCustomerCount": deleted_customer_count,
        "opportunityCount": len(opportunities),
        "activeOpportunityCount": active_count,
        "deletedOpportunityCount": deleted_count,
        "contractCount": len(contracts),
        "expenseAllocationCount": len(expense_allocations),
        **cleanup_counts,
    }


def handover_departed_sales_opportunities(
    source_user_id: str,
    target_user_id: str,
    *,
    actor_user_id: str = "",
    actor_name: str = SYSTEM_ACTOR_NAME,
    expected_count: int | None = None,
) -> dict:
    """Backward-compatible entry point for the now comprehensive handover."""
    return handover_departed_sales_business(
        source_user_id,
        target_user_id,
        actor_user_id=actor_user_id,
        actor_name=actor_name,
        expected_count=expected_count,
    )
