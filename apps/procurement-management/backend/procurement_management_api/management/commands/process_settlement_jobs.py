import time
from pathlib import Path
from django.core.management.base import BaseCommand
from ...settlement.v3_jobs import step


class Command(BaseCommand):
    help='独立单进程处理受限发票识别和结算导出；不占用仓储同步线程'
    def add_arguments(self,parser):parser.add_argument('--watch',action='store_true')
    def handle(self,*args,**options):
        while True:
            Path('/tmp/procurement-settlement.heartbeat').touch()
            progressed=step()
            if not options['watch']:break
            if not progressed:time.sleep(2)
