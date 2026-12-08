from django.core.management.base import BaseCommand
from django.db import transaction

from crm_api.auth.org_client import fetch_departure_history, get_auth_organization_snapshot
from crm_api.models import Employee


class Command(BaseCommand):
    help = "Refresh authoritative employee pinyin only; never change membership or business ownership."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        _, rows, revision = get_auth_organization_snapshot()
        by_id = {str(row.get("userId") or ""): row for row in rows}
        historical_ids = set(Employee.objects.values_list("user_id", flat=True)) - set(by_id)
        if historical_ids:
            history = fetch_departure_history(sorted(historical_ids), expected_revision=revision)
            by_id.update({str(row["userId"]): row for row in history if row.get("found")})
        changed, missing, renamed = [], 0, 0
        with transaction.atomic():
            for employee in Employee.objects.select_for_update().all():
                row = by_id.get(employee.user_id)
                if row is None:
                    missing += 1
                    continue
                if str(row.get("rawName") or row.get("name") or "").strip() != employee.name:
                    renamed += 1
                    continue
                pinyin = str(row.get("pinyin") or "").strip()
                initials = str(row.get("pinyinInitials") or "").strip()
                if (employee.pinyin, employee.pinyin_initials) != (pinyin, initials):
                    employee.pinyin, employee.pinyin_initials = pinyin, initials
                    changed.append(employee)
            if options["apply"]:
                Employee.objects.bulk_update(changed, ["pinyin", "pinyin_initials"])
                from crm_api.crm.views import _bump_crm_default_cache_versions
                transaction.on_commit(_bump_crm_default_cache_versions)
        self.stdout.write(f"orgRevision={revision} changed={len(changed)} missing={missing} renamed={renamed} applied={options['apply']}")
