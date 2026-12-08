import json
import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from crm_api.crm.permissions import (
    crm_sales_org_source_memberships,
    get_crm_sales_org_setting_items,
    replace_crm_sales_org_settings,
)
from crm_api.crm.sales_org_repair import repair_unassigned_metadata
from crm_api.models import (
    CrmConfigurationRevision, CrmOrganizationSyncState, CrmSalesDepartmentIdentity,
    CrmSalesOrgSetting, Department, Employee,
)


class Command(BaseCommand):
    help = "Preview or repair member metadata left in former groups or 未分配部门; never transfer business records."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expected-revision", type=int)
        parser.add_argument("--expected-org-revision", type=int)
        parser.add_argument("--backup-dir", default="/app/files/admin-repairs")

    def handle(self, *args, **options):
        with transaction.atomic():
            # Same organization snapshot for the plan and commit; do not run departure sync.
            org_state = CrmOrganizationSyncState.objects.select_for_update().get(state_key="auth-organization")
            revision = CrmConfigurationRevision.objects.select_for_update().get(key="sales-org")
            setting = CrmSalesOrgSetting.objects.select_for_update().get(setting_key="default")
            if options["apply"] and (
                options["expected_revision"] != revision.revision
                or options["expected_org_revision"] != org_state.org_revision
            ):
                raise CommandError("组织或配置版本不一致，请重新预览后按当前版本执行")
            items = get_crm_sales_org_setting_items()
            employees = {e.user_id: e for e in Employee.objects.all()}
            active = {uid for uid, e in employees.items() if e.status == Employee.STATUS_ACTIVE and e.account_status == Employee.ACCOUNT_ENABLED}
            archived = {
                member.get("userId") for region in items for department in region.get("departments", [])
                for member in department.get("historicalMembers", [])
                if member.get("userId") in employees and employees[member["userId"]].status == Employee.STATUS_INACTIVE
            }
            repaired, report = repair_unassigned_metadata(items, crm_sales_org_source_memberships(items), active, archived)
            report.update(revision=revision.revision, orgRevision=org_state.org_revision, applied=False)
            report["names"] = {
                uid: employees[uid].name for uid in (
                    {row["userId"] for row in report["restored"]} | set(report["archived"])
                ) if uid in employees
            }
            if options["apply"] and repaired != items:
                if report["unresolved"]:
                    raise CommandError("仍有无法唯一归属的人员，未修改数据：" + json.dumps(report, ensure_ascii=False))
                old_keys = {d["id"] for r in items for d in r.get("departments", [])}
                new_keys = {d["id"] for r in repaired for d in r.get("departments", [])}
                removed_ids = list(CrmSalesDepartmentIdentity.objects.filter(
                    department_key__in=old_keys - new_keys,
                ).values_list("department_id", flat=True))
                for relation in Department._meta.related_objects:
                    if relation.related_model.objects.filter(**{f"{relation.field.attname}__in": removed_ids}).exists():
                        raise CommandError(f"待清理部门仍被 {relation.related_model.__name__} 引用，未修改任何数据")
                backup_dir = Path(options["backup_dir"])
                backup_dir.mkdir(parents=True, exist_ok=True)
                backup_path = backup_dir / f"sales-org-{timezone.now():%Y%m%dT%H%M%S%fZ}.json"
                # Exclusive creation and restrictive permissions; the backup survives container replacement.
                with os.fdopen(os.open(backup_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as backup:
                    json.dump({"items": setting.items, "updatedBy": setting.updated_by, "updatedAt": str(setting.updated_at), "report": report}, backup, ensure_ascii=False, indent=2)
                replace_crm_sales_org_settings(repaired, actor_user_id="sales-org-repair")
                revision.revision += 1
                revision.save(update_fields=["revision", "updated_at"])
                from crm_api.crm.views import _bump_crm_default_cache_versions
                transaction.on_commit(_bump_crm_default_cache_versions)
                report.update(applied=True, revision=revision.revision, backup=str(backup_path))
            self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2))
