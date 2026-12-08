"""Operator-only task. No browser endpoint, scheduled calls or implicit paid work."""
import json
from contextlib import nullcontext

from django.core.management.base import BaseCommand, CommandError

from crm_api import models as m
from crm_api.crm.customer_registry_batch import (
    apply_run, create_run, maintenance_lock, query_run, run_report,
)


class Command(BaseCommand):
    help = "冻结、查询、核验并规范化有效客户；查询按编号幂等，默认不付费、不修改客户"

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["prepare", "cache", "query", "report", "apply", "limit"])
        parser.add_argument("--run", required=True)
        parser.add_argument("--paid-limit", type=int, default=50)
        parser.add_argument("--max-new", type=int, default=0)
        parser.add_argument("--workers", type=int, choices=[1, 2, 3], default=1)
        parser.add_argument("--backup-dir", default="/app/files/admin-repairs")
        parser.add_argument("--show-details", action="store_true")

    def handle(self, *args, **options):
        if not 0 <= options["paid_limit"] <= 10000 or not 0 <= options["max_new"] <= 10000:
            raise CommandError("查询上限须为 0–10000")
        try:
            with (nullcontext() if options["action"] == "report" else maintenance_lock()):
                action = options["action"]
                if action == "prepare":
                    run = create_run(options["run"], options["paid_limit"])
                else:
                    run = m.CrmCustomerRegistryRun.objects.get(pk=options["run"])
                if action == "cache":
                    from crm_api.crm.customer_registry_batch import populate_cache, match_run
                    populate_cache(run)
                    match_run(run)
                elif action == "query":
                    count = [0]
                    def progress(row):
                        count[0] += 1
                        if count[0] % 10 == 0:
                            self.stdout.write(json.dumps({"processedThisPass": count[0], "latestStatus": row.status}), ending="\n")
                            self.stdout.flush()
                    query_run(run, options["max_new"], progress=progress, workers=options["workers"])
                elif action == "apply":
                    pending = m.CrmCustomerRegistryRunItem.objects.filter(run=run, status="pending").exists()
                    if pending:
                        raise ValueError("仍有未完成查询；先完成查询再统一按主体分组，避免分批处理改变主记录")
                    apply_run(run, options["backup_dir"])
                elif action == "limit":
                    used = m.CrmCustomerRegistryLookup.objects.filter(run=run, attempted_at__isnull=False).count()
                    if options["paid_limit"] < used:
                        raise ValueError("上限不可小于已保留的查询次数")
                    run.paid_limit = options["paid_limit"]
                    run.save(update_fields=["paid_limit"])
                report = run_report(run)
                if options["show_details"]:
                    report["items"] = list(m.CrmCustomerRegistryRunItem.objects.filter(run=run)
                        .values("customer_id", "original", "status", "match", "outcome"))
                self.stdout.write(json.dumps(report, ensure_ascii=False))
        except (ValueError, RuntimeError, m.CrmCustomerRegistryRun.DoesNotExist) as error:
            raise CommandError(str(error)) from None
