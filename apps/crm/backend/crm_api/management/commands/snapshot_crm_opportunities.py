from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Iterable

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from crm_api.crm.permissions import (
    crm_sales_org_is_configured,
    get_crm_enabled_department_ids,
    get_crm_enabled_department_order,
    get_crm_sales_org_department_rows_for_user_ids,
    get_crm_sales_org_setting_items,
)
from crm_api.models import (
    CrmOpportunity,
    CrmOpportunityDailySnapshot,
    DepartmentEmployee,
    Employee,
)


OPPORTUNITY_STAGE_ALIASES = {
    "线索池": "采购预公告池",
    "商机线索池": "采购预公告池",
    "中标项目池": "采购结果池",
    "中标确认": "中标待签",
    "项目待审": "待审合同",
    "项目签订": "已签合同",
}
OPPORTUNITY_STATUS_ACTIVE = "进行中"
OPPORTUNITY_STATUS_FAILED = "失败/放弃"
OPPORTUNITY_STATUS_CHOICES = {OPPORTUNITY_STATUS_ACTIVE, OPPORTUNITY_STATUS_FAILED}
OPPORTUNITY_ORDER_TYPE_DEFAULT = "产品销售"
OPPORTUNITY_ORDER_TYPE_CHOICES = {"产品销售", "项目销售"}
OPPORTUNITY_ORDER_TYPE_ALIASES = {
    "产品业务": "产品销售",
    "集成业务": "项目销售",
    "产品订单": "产品销售",
    "集成订单": "项目销售",
}
OPPORTUNITY_INTEGRATION_WORK_TYPE_CHOICES = ["工程", "布线", "设备", "家具"]
OPPORTUNITY_INTEGRATION_WORK_TYPE_SET = set(OPPORTUNITY_INTEGRATION_WORK_TYPE_CHOICES)
OPPORTUNITY_PROJECT_SITUATION_CHOICES = {"主动项目", "被动项目"}


def _clean(value) -> str:
    return str(value or "").strip()


def _parse_snapshot_date(raw_value: str | None) -> date:
    if not raw_value:
        return timezone.localdate()
    try:
        return date.fromisoformat(str(raw_value).strip())
    except ValueError as exc:
        raise CommandError("date 必须是 YYYY-MM-DD 格式") from exc


def _normalize_stage(value: str) -> str:
    normalized = _clean(value)
    if not normalized:
        return "在跟线索"
    normalized = OPPORTUNITY_STAGE_ALIASES.get(normalized, normalized)
    if normalized == OPPORTUNITY_STATUS_FAILED:
        return "在跟线索"
    return normalized


def _normalize_status(value: str) -> str:
    normalized = _clean(value)
    if not normalized:
        return OPPORTUNITY_STATUS_ACTIVE
    return normalized if normalized in OPPORTUNITY_STATUS_CHOICES else OPPORTUNITY_STATUS_ACTIVE


def _normalize_order_type(value: str) -> str:
    normalized = _clean(value)
    if not normalized:
        return OPPORTUNITY_ORDER_TYPE_DEFAULT
    normalized = OPPORTUNITY_ORDER_TYPE_ALIASES.get(normalized, normalized)
    return normalized if normalized in OPPORTUNITY_ORDER_TYPE_CHOICES else OPPORTUNITY_ORDER_TYPE_DEFAULT


def _normalize_project_situation(value: str) -> str:
    normalized = _clean(value)
    return normalized if normalized in OPPORTUNITY_PROJECT_SITUATION_CHOICES else normalized


def _normalize_integration_work_types(value) -> list[str]:
    if not isinstance(value, list):
        return []
    selected = {
        _clean(item)
        for item in value
        if _clean(item) in OPPORTUNITY_INTEGRATION_WORK_TYPE_SET
    }
    return [item for item in OPPORTUNITY_INTEGRATION_WORK_TYPE_CHOICES if item in selected]


def _department_rows_for_user_ids(user_ids: Iterable[str]) -> dict[str, list[dict]]:
    normalized_user_ids = {
        _clean(user_id)
        for user_id in user_ids
        if _clean(user_id)
    }
    if not normalized_user_ids:
        return {}

    enabled_department_ids = get_crm_enabled_department_ids()
    if not enabled_department_ids:
        return {user_id: [] for user_id in normalized_user_ids}

    if crm_sales_org_is_configured():
        return get_crm_sales_org_department_rows_for_user_ids(
            normalized_user_ids,
            department_ids=enabled_department_ids,
        )

    order_map = get_crm_enabled_department_order()
    rows_by_user: dict[str, list[dict]] = {user_id: [] for user_id in normalized_user_ids}
    relations = (
        DepartmentEmployee.objects
        .select_related("department")
        .filter(employee_id__in=normalized_user_ids, department_id__in=enabled_department_ids)
        .order_by("department_id", "employee_id")
    )
    seen: dict[str, set[int]] = {}
    for relation in relations:
        department = relation.department
        if department is None:
            continue
        user_id = _clean(relation.employee_id)
        department_id = int(department.dept_id)
        if department_id in seen.setdefault(user_id, set()):
            continue
        seen[user_id].add(department_id)
        rows_by_user.setdefault(user_id, []).append({
            "deptId": str(department_id),
            "id": str(department_id),
            "name": department.name,
            "parentDeptId": department.parent_dept_id,
            "sortOrder": order_map.get(department_id, 10_000_000),
        })
    for rows in rows_by_user.values():
        rows.sort(key=lambda row: (
            int(row.get("sortOrder") or 10_000_000),
            _clean(row.get("name")),
            int(row.get("deptId") or 0),
        ))
    return rows_by_user


def _business_mapping_rows() -> dict[str, list[tuple[str, str]]]:
    rows_by_owner: dict[str, list[tuple[str, str]]] = {}
    for region in get_crm_sales_org_setting_items():
        if not isinstance(region, dict):
            continue
        for department in region.get("departments") if isinstance(region.get("departments"), list) else []:
            if not isinstance(department, dict):
                continue
            department_name = _clean(department.get("name"))
            business_users = department.get("memberBusinessUsers")
            if not isinstance(business_users, dict):
                continue
            for owner_user_id, business_user_id in business_users.items():
                owner_user_id = _clean(owner_user_id)
                business_user_id = _clean(business_user_id)
                if owner_user_id and business_user_id and owner_user_id != business_user_id:
                    rows_by_owner.setdefault(owner_user_id, []).append((department_name, business_user_id))
    return rows_by_owner


def _business_user_id_for_owner(
    owner_user_id: str,
    department_rows: list[dict],
    business_rows_by_owner: dict[str, list[tuple[str, str]]],
) -> str:
    owner_user_id = _clean(owner_user_id)
    if not owner_user_id:
        return ""
    business_rows = business_rows_by_owner.get(owner_user_id, [])
    if not business_rows:
        return ""
    department_names = {
        _clean(row.get("name"))
        for row in department_rows
        if _clean(row.get("name"))
    }
    fallback_business_user_id = ""
    for department_name, business_user_id in business_rows:
        if not fallback_business_user_id:
            fallback_business_user_id = business_user_id
        if not department_names or department_name in department_names:
            return business_user_id
    return fallback_business_user_id


class Command(BaseCommand):
    help = "Snapshot CRM opportunities for daily stage amount analysis."

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            dest="snapshot_date",
            default="",
            help="快照日期，格式 YYYY-MM-DD；默认使用 CRM 本地日期。",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="只统计将要写入的数据，不写库。",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=500,
            help="批量写入大小。",
        )

    def handle(self, *args, **options):
        snapshot_date = _parse_snapshot_date(options.get("snapshot_date"))
        dry_run = bool(options.get("dry_run"))
        batch_size = max(1, int(options.get("batch_size") or 500))
        captured_at = timezone.now()

        opportunities = list(
            CrmOpportunity.objects
            .select_related("customer")
            .order_by("opportunity_id")
        )
        owner_user_ids = [_clean(item.owner_user_id) for item in opportunities]
        department_rows_by_user = _department_rows_for_user_ids(owner_user_ids)
        business_rows_by_owner = _business_mapping_rows()
        business_user_ids = {
            business_user_id
            for rows in business_rows_by_owner.values()
            for _, business_user_id in rows
            if business_user_id
        }
        employee_names = {
            employee.user_id: employee.name or employee.user_id
            for employee in Employee.objects.filter(user_id__in=set(owner_user_ids) | business_user_ids)
        }

        snapshots = []
        active_count = 0
        deleted_count = 0
        failed_count = 0
        active_our_amount = Decimal("0")
        active_total_amount = Decimal("0")

        for item in opportunities:
            owner_user_id = _clean(item.owner_user_id)
            department_rows = department_rows_by_user.get(owner_user_id, [])
            primary_department = department_rows[0] if department_rows else {}
            business_user_id = _business_user_id_for_owner(owner_user_id, department_rows, business_rows_by_owner)
            status = _normalize_status(item.status)
            is_deleted = item.deleted_at is not None
            our_amount = Decimal(item.our_amount or 0)
            total_amount = Decimal(item.total_amount or 0)

            if is_deleted:
                deleted_count += 1
            if status == OPPORTUNITY_STATUS_FAILED:
                failed_count += 1
            if not is_deleted and status != OPPORTUNITY_STATUS_FAILED:
                active_count += 1
                active_our_amount += our_amount
                active_total_amount += total_amount

            snapshots.append(CrmOpportunityDailySnapshot(
                snapshot_date=snapshot_date,
                captured_at=captured_at,
                opportunity_id=_clean(item.opportunity_id),
                opportunity_name=_clean(item.name),
                customer_id=_clean(item.customer_id),
                customer_name=_clean(item.customer_name or getattr(item.customer, "name", "")),
                stage=_normalize_stage(item.stage),
                status=status,
                is_deleted=is_deleted,
                deleted_at=item.deleted_at,
                owner_user_id=owner_user_id,
                owner_name=_clean(employee_names.get(owner_user_id) or item.owner),
                department_id=_clean(primary_department.get("deptId") or primary_department.get("id")),
                department_name=_clean(primary_department.get("name")),
                business_user_id=business_user_id,
                business_user_name=_clean(employee_names.get(business_user_id)),
                order_type=_normalize_order_type(item.order_type),
                project_situation=_normalize_project_situation(item.project_situation),
                integration_work_types=_normalize_integration_work_types(item.integration_work_types),
                lead_source=_clean(item.lead_source),
                project_time=_clean(item.project_time),
                expected_close_date=_clean(item.expected_close_date),
                our_amount=our_amount,
                total_amount=total_amount,
            ))

        existing_count = 0
        if snapshots:
            existing_count = CrmOpportunityDailySnapshot.objects.filter(
                snapshot_date=snapshot_date,
                opportunity_id__in=[item.opportunity_id for item in snapshots],
            ).count()

        self.stdout.write(
            "prepared snapshot_date={date} captured_at={captured} total={total} active={active} "
            "deleted={deleted} failed={failed} active_our_amount={our_amount} active_total_amount={total_amount}".format(
                date=snapshot_date.isoformat(),
                captured=timezone.localtime(captured_at).strftime("%Y-%m-%d %H:%M:%S %Z"),
                total=len(snapshots),
                active=active_count,
                deleted=deleted_count,
                failed=failed_count,
                our_amount=active_our_amount,
                total_amount=active_total_amount,
            )
        )
        if dry_run:
            self.stdout.write("dry-run: no database rows written")
            return

        update_fields = [
            "captured_at",
            "opportunity_name",
            "customer_id",
            "customer_name",
            "stage",
            "status",
            "is_deleted",
            "deleted_at",
            "owner_user_id",
            "owner_name",
            "department_id",
            "department_name",
            "business_user_id",
            "business_user_name",
            "order_type",
            "project_situation",
            "integration_work_types",
            "lead_source",
            "project_time",
            "expected_close_date",
            "our_amount",
            "total_amount",
            "updated_at",
        ]
        with transaction.atomic():
            CrmOpportunityDailySnapshot.objects.bulk_create(
                snapshots,
                batch_size=batch_size,
                update_conflicts=True,
                update_fields=update_fields,
                unique_fields=["snapshot_date", "opportunity_id"],
            )

        created_count = max(0, len(snapshots) - existing_count)
        updated_count = existing_count
        self.stdout.write(
            self.style.SUCCESS(
                f"snapshot saved: created={created_count} updated={updated_count} total={len(snapshots)}"
            )
        )
