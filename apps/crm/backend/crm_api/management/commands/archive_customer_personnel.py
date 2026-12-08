"""Idempotently retain legacy customer personnel without reassigning records."""
import json
import os
import uuid
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import connection, transaction

from crm_api.models import CrmCustomer, CrmCustomerMergeAlias, CrmSalesDepartureHandoverPlan
from crm_api.crm.customer_personnel import _employee_map, personnel_snapshot, retain_customer_personnel


class Command(BaseCommand):
    help = "保留客户历史人员；默认只预览，--apply 才写入，不改变当前归属和拜访人"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--backup-dir", default="/app/files/admin-repairs")

    def handle(self, *args, **options):
        report = {"batchId": "customer-personnel-" + uuid.uuid4().hex, "applied": False, "customers": []}
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL lock_timeout = '10s'")
                    cursor.execute("SET LOCAL statement_timeout = '120s'")
            rows = list(CrmCustomer.objects.select_for_update(of=("self",)).filter(merge_alias__isnull=True).order_by("pk"))
            snapshots = {c.pk: [personnel_snapshot(c)] for c in rows}
            for alias in CrmCustomerMergeAlias.objects.all():
                source = next((s for s in alias.audit.get("sourcesBefore", []) if s.get("customer_id") == alias.source_id), None)
                if source and alias.target_id in snapshots:
                    snapshots[alias.target_id].append(source)
            employees = _employee_map([s for group in snapshots.values() for s in group])
            plans = {p.employee_user_id: p for p in CrmSalesDepartureHandoverPlan.objects.all()}
            changed = []
            for item in rows:
                before = item.historical_personnel
                for previous in snapshots[item.pk]:
                    retain_customer_personnel(item, previous=previous, reason="历史人员整理", employees=employees, plans=plans)
                if before != item.historical_personnel:
                    changed.append(item)
                    report["customers"].append({"id": item.pk, "name": item.name, "personnel": snapshots[item.pk][0], "before": before, "after": item.historical_personnel})
            report["changedCount"] = len(changed)
            if options["apply"] and changed:
                directory = Path(options["backup_dir"])
                directory.mkdir(parents=True, exist_ok=True)
                audit_path = directory / (report["batchId"] + ".json")
                with os.fdopen(os.open(audit_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as handle:
                    json.dump(report, handle, ensure_ascii=False, indent=2)
                    handle.flush()
                    os.fsync(handle.fileno())
                # Do not touch ownership, participant IDs, business fields,
                # timestamps, original visitors or historical snapshots.
                CrmCustomer.objects.bulk_update(changed, ["historical_personnel"], batch_size=200)
                report["applied"] = True
                report["auditPath"] = str(audit_path)
            elif not options["apply"]:
                transaction.set_rollback(True)
        self.stdout.write(json.dumps({k: v for k, v in report.items() if k != "customers"}, ensure_ascii=False))
