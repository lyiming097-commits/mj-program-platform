import json
import logging
import time
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from ...material_sync.runner import run_sync
from ...product_sync.runner import run_sync as run_products_sync

logger = logging.getLogger(__name__)
HEARTBEAT = Path("/tmp/procurement-material-sync.heartbeat")


class Command(BaseCommand):
    help = "独立同步产品档案成品和 BOM 物料；默认单次，--watch 持续运行，--dry-run 仅读取来源"

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true")
        parser.add_argument("--full", action="store_true")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--interval", type=int, default=300)

    def handle(self, *args, **options):
        if options["interval"] < 1 or (options["watch"] and options["dry_run"]):
            raise CommandError("interval 必须为正数；dry-run 不能与 watch 合用")
        while True:
            close_old_connections()
            failures = []
            for source, runner in (("materials", run_sync), ("products", run_products_sync)):
                try:
                    result = runner(full=options["full"], dry_run=options["dry_run"], heartbeat=HEARTBEAT.touch if options["watch"] else lambda: None)
                    self.stdout.write(json.dumps({"source": source, **result}, ensure_ascii=False))
                except Exception as exc:
                    failures.append(str(exc))
                    logger.exception("采购 %s 自动同步失败，下个周期独立续传", source)
            if failures and not options["watch"]:
                raise CommandError("；".join(failures))
            if not options["watch"]:
                return
            # Heartbeat represents liveness; source failures are recorded in sync state.
            for _ in range(options["interval"]):
                HEARTBEAT.touch()
                time.sleep(1)
