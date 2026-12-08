import json
import time
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections
from ...catalogs.models import Ledger
from ...warehouse_sync.models import WarehouseSyncRun
from ...warehouse_sync.runner import request_sync, retry_sync, execute, schedule
from ...warehouse_sync.history_cleanup import cleanup_history, INTERVAL_SECONDS
from ...shared.errors import DomainError

HEARTBEAT = Path('/tmp/procurement-warehouse-sync.heartbeat')
logger = logging.getLogger(__name__)


def run_job(ident):
    close_old_connections()
    try:
        return execute(ident, heartbeat=HEARTBEAT.touch)
    finally:
        close_old_connections()


def run_reservations():
    from ...warehouse_sync.reservations.worker import tick
    close_old_connections()
    try:
        tick(heartbeat=HEARTBEAT.touch)
    finally:
        close_old_connections()


def run_finished_inbounds():
    from ...warehouse.finished_inbounds.worker import tick
    close_old_connections()
    try:
        tick(heartbeat=HEARTBEAT.touch)
    finally:
        close_old_connections()


def run_global_stock():
    from ...inventory.stock_refresh import tick
    close_old_connections()
    try:
        tick(heartbeat=HEARTBEAT.touch)
    finally:
        close_old_connections()


def run_history_cleanup():
    close_old_connections()
    try:
        return cleanup_history()
    finally:
        close_old_connections()


class Command(BaseCommand):
    help = '仓储事实同步；默认单次，--watch 每秒处理主动请求、每60秒发起定时同步'

    def add_arguments(self, parser):
        parser.add_argument('--ledger-id')
        parser.add_argument('--global-stock', action='store_true', help='仅刷新全公司展示库存，不依赖账套')
        parser.add_argument('--retry', help='重试失败任务；分页已进入清理时新建任务完整重读')
        parser.add_argument('--watch', action='store_true')

    def handle(self, *args, **options):
        if options['global_stock']:
            from ...inventory.stock_refresh import request_refresh, execute as execute_stock
            result = execute_stock(request_refresh().pk)
            self.stdout.write(json.dumps({'id': str(result.pk), 'status': result.status, 'error': result.error}, ensure_ascii=False))
            if result.status != 'completed':
                raise CommandError('全公司库存刷新未完成')
            return
        if options['watch']:
            if options['ledger_id'] or options['retry']:
                raise CommandError('watch 不与 ledger-id/retry 合用')
            due, reservation_due, cleanup_due, jobs = 0, 0, 0, {}
            # A slow ledger must not prevent the worker checking new requests each second.
            with ThreadPoolExecutor(max_workers=4) as pool, ThreadPoolExecutor(max_workers=1) as stock_pool, ThreadPoolExecutor(max_workers=1) as cleanup_pool:
                while True:
                    close_old_connections()
                    HEARTBEAT.touch()
                    try:
                        now = time.monotonic()
                        if now >= cleanup_due and 'history-cleanup' not in jobs:
                            jobs['history-cleanup'] = cleanup_pool.submit(run_history_cleanup)
                            cleanup_due = now + INTERVAL_SECONDS
                        if 'global-stock' not in jobs:
                            jobs['global-stock'] = stock_pool.submit(run_global_stock)
                        if 'finished-inbounds' not in jobs:
                            jobs['finished-inbounds'] = pool.submit(run_finished_inbounds)
                        if now >= due:
                            schedule()
                            due = now+60
                        for ident, future in list(jobs.items()):
                            if future.done():
                                del jobs[ident]
                                future.result()
                        if now >= reservation_due and 'reservations' not in jobs:
                            jobs['reservations'] = pool.submit(run_reservations)
                            reservation_due = now+30
                        for ident in WarehouseSyncRun.objects.filter(status__in=['queued', 'running', 'retry_wait']).values_list('pk', flat=True):
                            if ident not in jobs:
                                jobs[ident] = pool.submit(run_job, ident)
                    except Exception:
                        logger.exception('仓储同步调度失败，将在下一秒重试')
                    time.sleep(1)
        if options['retry']:
            try:
                run = retry_sync(options['retry'])
            except (DomainError, ValueError) as exc:
                raise CommandError(str(exc)) from exc
            runs = [run]
        else:
            ledgers = Ledger.objects.filter(enabled=True)
            if options['ledger_id']:
                ledgers = ledgers.filter(pk=options['ledger_id'])
            if not ledgers.exists():
                raise CommandError('未找到有效账套')
            runs = [request_sync(x.pk, trigger='command') for x in ledgers]
        run_reservations()
        run_finished_inbounds()
        for run in runs:
            result = execute(run.pk)
            self.stdout.write(json.dumps({'id': str(result.pk), 'status': result.status,
                'success': result.success_count, 'failure': result.failure_count,
                **({'sourceRunId': str(options['retry'])} if options['retry'] else {})}, ensure_ascii=False))
