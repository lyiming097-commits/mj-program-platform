"""Explicit, one-time initialization of legacy customers' new identity fields."""
import hashlib
import json
import os
import uuid
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from crm_api.models import CrmCustomer, CrmCustomerRegistryProfile, CrmHistoryLog


class Command(BaseCommand):
    help = "将有效客户的原名称复制为自拟客户规范名称；默认预览，已维护的规范信息不覆盖"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expected-fingerprint", default="")
        parser.add_argument("--backup-dir", default="/app/files/admin-repairs")

    def handle(self, *args, **options):
        apply = options.get("apply", False)
        if apply and not options.get("expected_fingerprint"):
            raise CommandError("请先预览，再传入 --expected-fingerprint；执行前另备份 CRM 数据库")
        report = {"batchId": "customer-manual-profile-" + uuid.uuid4().hex, "applied": False}
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL lock_timeout = '10s'")
                    cursor.execute("SET LOCAL statement_timeout = '120s'")
            customers = CrmCustomer.objects.filter(deleted_at__isnull=True, merge_alias__isnull=True).order_by("pk")
            if apply:
                customers = customers.select_for_update(of=("self",))
            customers = list(customers)
            existing = set(CrmCustomerRegistryProfile.objects.values_list("customer_id", flat=True))
            pending = [customer for customer in customers if customer.pk not in existing]
            if any(not customer.name.strip() for customer in pending):
                raise CommandError("存在空白原客户名称，请先核实；未迁移任何客户")
            snapshots = [{"customerId": customer.pk, "name": customer.name,
                          "updatedAt": customer.updated_at.isoformat(), "profileBefore": None,
                          "profileAfter": {"source": "manual",
                                           "creditNo": "", "verificationStatus": "unverified", "revision": 1}}
                         for customer in pending]
            fingerprint = hashlib.sha256(json.dumps(snapshots, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            report.update(eligibleCount=len(customers), existingCount=len(customers) - len(pending),
                          createCount=len(pending), fingerprint=fingerprint)
            if apply and options["expected_fingerprint"] != fingerprint:
                raise CommandError("客户数据已变化，请重新预览；未迁移任何客户")
            if apply and pending:
                directory = Path(options.get("backup_dir", "/app/files/admin-repairs"))
                directory.mkdir(parents=True, exist_ok=True)
                audit_path = directory / (report["batchId"] + ".json")
                # Persist the original names and exact intended writes before touching business data.
                audit = {**report, "status": "prepared", "preparedAt": timezone.now().isoformat(), "customers": snapshots}
                with os.fdopen(os.open(audit_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as handle:
                    json.dump(audit, handle, ensure_ascii=False, indent=2)
                    handle.flush()
                    os.fsync(handle.fileno())
                CrmCustomerRegistryProfile.objects.bulk_create([
                    CrmCustomerRegistryProfile(customer=customer, source="manual",
                                               verification_status="unverified", updated_by="system:manual-profile-backfill")
                    for customer in pending
                ], batch_size=500)
                CrmHistoryLog.objects.bulk_create([
                    CrmHistoryLog(module="customer", target_id=customer.pk, target_name=customer.name, action="update",
                                  actor_name="系统迁移", actor_user_id="system:manual-profile-backfill",
                                  summary=f"初始化客户规范信息\n【客户类型】自拟客户\n【客户名称】{customer.name}\n【核验状态】未核验客户\n【迁移批次】{report['batchId']}")
                    for customer in pending
                ], batch_size=500)
                from crm_api.crm.views import _bump_customer_list_cache_version
                transaction.on_commit(_bump_customer_list_cache_version)
                report.update(applied=True, auditPath=str(audit_path))
        self.stdout.write(json.dumps(report, ensure_ascii=False))
