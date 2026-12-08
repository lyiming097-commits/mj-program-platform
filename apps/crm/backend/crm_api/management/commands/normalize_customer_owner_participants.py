"""Backfill owner-first participants without changing ownership or business data."""
import hashlib
import json
import os
import uuid
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from crm_api.models import CrmCustomer, CrmHistoryLog, Employee
from crm_api.crm.customer_personnel import ensure_customer_owner_participant


class Command(BaseCommand):
    help = "业务员加入参与人员并置顶；默认预览，备份后携指纹 --apply 写入"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expected-fingerprint", default="")
        parser.add_argument("--backup-dir", default="/app/files/admin-repairs")

    def handle(self, *args, **options):
        batch = "customer-participants-" + uuid.uuid4().hex
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL lock_timeout='10s'")
                    cursor.execute("SET LOCAL statement_timeout='120s'")
            employees = {e.pk: e for e in Employee.objects.filter(status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED)}
            query = CrmCustomer.objects.filter(deleted_at__isnull=True, merge_alias__isnull=True, owner_user_id__in=employees).order_by("customer_id")
            if options["apply"]:
                query = query.select_for_update(of=("self",))
            changed, records = [], []
            for item in query:
                before = {"participants": list(item.participants), "participantUserIds": list(item.participant_user_ids)}
                if not ensure_customer_owner_participant(item, employees=employees):
                    continue
                changed.append(item)
                records.append({"id": item.pk, "name": item.name, "ownerUserId": item.owner_user_id,
                    "updatedAt": item.updated_at.isoformat(), "before": before,
                    "after": {"participants": item.participants, "participantUserIds": item.participant_user_ids}})
            fingerprint = hashlib.sha256(json.dumps(records, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            result = {"batchId": batch, "changedCount": len(changed), "fingerprint": fingerprint, "applied": False}
            if options["apply"] and changed:
                if options["expected_fingerprint"] != fingerprint:
                    raise CommandError("客户数据变化或缺少预览指纹，请重新预览")
                directory = Path(options["backup_dir"])
                directory.mkdir(parents=True, exist_ok=True)
                path = directory / (batch + ".json")
                with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
                    json.dump({**result, "records": records}, handle, ensure_ascii=False, indent=2)
                    handle.flush(); os.fsync(handle.fileno())
                CrmCustomer.objects.bulk_update(changed, ["participants", "participant_user_ids"], batch_size=200)
                CrmHistoryLog.objects.bulk_create([CrmHistoryLog(module="customer", target_id=item.pk,
                    target_name=item.name, action="update", actor_user_id="system:" + batch,
                    actor_name="系统（参与人员规则更新）", summary=f"业务员{item.owner}加入参与人员并置于第一位，其他参与人保留。\n批次：{batch}") for item in changed], batch_size=200)
                from crm_api.crm.views import _bump_crm_default_cache_versions
                transaction.on_commit(_bump_crm_default_cache_versions)
                result.update(applied=True, auditPath=str(path))
        self.stdout.write(json.dumps(result, ensure_ascii=False))
