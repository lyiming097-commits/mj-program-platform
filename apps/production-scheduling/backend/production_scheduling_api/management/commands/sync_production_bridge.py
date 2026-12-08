import time
import logging
from pathlib import Path
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from ...production_bridge.delivery import tick

class Command(BaseCommand):
    help='可靠投递生产任务、进度与材料事实；默认单轮，--watch 持续运行'
    def add_arguments(self,parser):
        parser.add_argument('--watch',action='store_true')
    def handle(self,*args,**options):
        while True:
            close_old_connections()
            try:
                from ...master_tasks.worker import tick as master_progress
                master_progress(limit=20)
                tick(limit=20)
                from ...production_bridge.worker import reconcile_requests
                reconcile_requests()
                Path('/tmp/production-bridge.heartbeat').touch()
            except Exception:
                logging.getLogger(__name__).exception('生产对接轮次失败，保留全部待投递记录')
            if not options['watch']:break
            time.sleep(5)
