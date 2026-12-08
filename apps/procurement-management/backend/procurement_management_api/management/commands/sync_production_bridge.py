import time
import logging
from pathlib import Path
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from ...production_bridge.delivery import tick

class Command(BaseCommand):
    help='同步生产草稿、历史进度与材料事实，不自动下发任务；默认单轮，--watch 持续运行'
    def add_arguments(self,parser):
        parser.add_argument('--watch',action='store_true')
    def handle(self,*args,**options):
        while True:
            close_old_connections()
            try:
                from ...production_bridge.preparation import sync_pending_preparations
                from ...production_bridge.worker import reconcile
                sync_pending_preparations(limit=10)
                from ...master_tasks.services import tick as master_tasks
                master_tasks(limit=20)
                tick(limit=20)
                from ...task_handoff.withdrawal import tick as withdrawals
                withdrawals(limit=20)
                reconcile(limit=20)
                Path('/tmp/production-bridge.heartbeat').touch()
            except Exception:
                logging.getLogger(__name__).exception('生产对接轮次失败，保留全部待投递记录')
            try:
                from ...workshops.arrival_refresh import tick as refresh_arrivals
                refresh_arrivals(limit=10)
            except Exception:
                logging.getLogger(__name__).exception('自动到料日期轮次失败，保留待刷新任务')
            if not options['watch']:break
            time.sleep(5)
