"""Recover member settings misplaced by the legacy sales-organization editor."""

from copy import deepcopy
import json


UNASSIGNED_DEPARTMENT_ID = "crm-dept-unassigned"
MEMBER_FIELDS = ("memberLevels", "memberSalesGrades", "memberMentors", "memberBusinessUsers", "memberPlannedRegions")


def referenced_member_ids(department):
    result = set(department.get("excludedUserIds") or [])
    for field in MEMBER_FIELDS:
        result.update(department.get(field) or {})
    return result


def repair_unassigned_metadata(items, memberships, active_user_ids, archived_user_ids, *, prune_empty=True):
    """Move orphaned settings from former groups or 未分配部门 to one current group.

    Membership comes only from directory sources. Metadata never grants membership.
    Ambiguous destinations or conflicting old values remain untouched.
    """
    result = deepcopy(items)
    departments = [department for region in result for department in region.get("departments", [])]
    unassigned = next((d for d in departments if d["id"] == UNASSIGNED_DEPARTMENT_ID), None)
    report = {"restored": [], "archived": [], "unresolved": [], "keptCurrentValues": []}
    orphan_sources = {}
    for department in departments:
        for user_id in sorted(referenced_member_ids(department)):
            if department is unassigned or (
                user_id in active_user_ids
                and user_id not in memberships.get(department["id"], set())
            ):
                orphan_sources.setdefault(user_id, []).append(department)

    for user_id, sources in sorted(orphan_sources.items()):
        destinations = [
            department for department in departments
            if department["id"] != UNASSIGNED_DEPARTMENT_ID
            and user_id in memberships.get(department["id"], set())
        ]
        if user_id in active_user_ids and len(destinations) == 1:
            destination = destinations[0]
            conflicting_fields = [
                field for field in MEMBER_FIELDS
                if user_id not in (destination.get(field) or {})
                and len({repr(source[field][user_id]) for source in sources if user_id in (source.get(field) or {})}) > 1
            ]
            if conflicting_fields:
                report["unresolved"].append({"userId": user_id, "candidateDepartmentIds": [destination["id"]], "conflictingFields": conflicting_fields})
                continue
            for field in MEMBER_FIELDS:
                for source in sources:
                    source_values = source.get(field) or {}
                    if user_id not in source_values:
                        continue
                    target_values = destination.setdefault(field, {})
                    if user_id not in target_values:
                        target_values[user_id] = deepcopy(source_values[user_id])
                    elif target_values[user_id] != source_values[user_id]:
                        report["keptCurrentValues"].append({
                            "userId": user_id, "departmentId": destination["id"], "field": field,
                            "current": deepcopy(target_values[user_id]), "previous": deepcopy(source_values[user_id]),
                        })
            if any(user_id in source.get("excludedUserIds", []) for source in sources):
                excluded = destination.setdefault("excludedUserIds", [])
                if user_id not in excluded:
                    excluded.append(user_id)
            report["restored"].append({"userId": user_id, "departmentId": destination["id"], "departmentName": destination["name"], "sourceDepartmentIds": [source["id"] for source in sources]})
        elif user_id not in active_user_ids and user_id in archived_user_ids:
            report["archived"].append(user_id)
        else:
            report["unresolved"].append({"userId": user_id, "candidateDepartmentIds": [d["id"] for d in destinations]})
            continue

        for source in sources:
            for field in MEMBER_FIELDS:
                source.get(field, {}).pop(user_id, None)
            source["excludedUserIds"] = [uid for uid in source.get("excludedUserIds", []) if uid != user_id]

    if prune_empty and unassigned is not None and not referenced_member_ids(unassigned) and not unassigned.get("sources") and not unassigned.get("historicalMembers"):
        for region in result:
            region["departments"] = [d for d in region.get("departments", []) if d["id"] != UNASSIGNED_DEPARTMENT_ID]
        result = [region for region in result if region["id"] != "crm-region-unassigned" or region.get("departments")]
    return result, report


def sync_sales_member_metadata():
    """Persist uniquely resolved transfers within the organization-sync transaction."""
    from django.db import transaction
    from crm_api.models import CrmConfigurationRevision, CrmHistoryLog, CrmSalesOrgSetting, Employee
    from .permissions import crm_sales_org_source_memberships, invalidate_crm_sales_org_scope_cache

    if not CrmSalesOrgSetting.objects.filter(setting_key="default").exists():
        return {}
    with transaction.atomic():
        revision, _ = CrmConfigurationRevision.objects.select_for_update().get_or_create(key="sales-org")
        setting = CrmSalesOrgSetting.objects.select_for_update().filter(setting_key="default").first()
        if setting is None:
            return {}
        active = set(Employee.objects.filter(status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED).values_list("user_id", flat=True))
        repaired, report = repair_unassigned_metadata(
            setting.items, crm_sales_org_source_memberships(setting.items), active, set(), prune_empty=False,
        )
        if repaired == setting.items:
            return report
        before = deepcopy(setting.items)
        setting.items = repaired
        setting.updated_by = "sales-org-directory-sync"
        setting.save(update_fields=["items", "updated_by", "updated_at"])
        revision.revision += 1
        revision.save(update_fields=["revision", "updated_at"])
        CrmHistoryLog.objects.create(
            module="sales_org", target_id="default", target_name="销售组织管理",
            action="member_department_transfer", actor_name="系统组织同步",
            summary=json.dumps({"before": before, "after": repaired, "report": report}, ensure_ascii=False),
        )
        invalidate_crm_sales_org_scope_cache()
        from .views import _bump_crm_default_cache_versions
        transaction.on_commit(_bump_crm_default_cache_versions)
        return report
