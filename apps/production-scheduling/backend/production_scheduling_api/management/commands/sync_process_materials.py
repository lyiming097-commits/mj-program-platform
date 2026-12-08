import logging
import time
from pathlib import Path
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from ...process_materials.sync import tick


class Command(BaseCommand):
    help='同步产品档案自制物料；默认单轮，--watch 每十秒检查队列（自动同步间隔十分钟）'

    def add_arguments(self,parser):
        parser.add_argument('--watch',action='store_true')

    def handle(self,*args,**options):
        while True:
            close_old_connections()
            try:
                heartbeat=lambda:Path('/tmp/process-material-sync.heartbeat').touch()
                heartbeat()
                tick(heartbeat=heartbeat)
                heartbeat()
            except Exception:
                logging.getLogger(__name__).exception('物料目录同步轮次失败，保留上次成功结果')
            if not options['watch']:
                break
            time.sleep(10)
