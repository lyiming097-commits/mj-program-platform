import json
import logging
import time
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections
from ...master_data.catalog_sync.runner import run_sync

logger = logging.getLogger(__name__)
HEARTBEAT = Path('/tmp/warehouse-material-sync.heartbeat')


class Command(BaseCommand):
    help = '切换后同步产品档案物料；默认单次，--watch 每分钟增量，自动每日全量'

    def add_arguments(self,parser):
        parser.add_argument('--watch',action='store_true')
        parser.add_argument('--full',action='store_true')
        parser.add_argument('--interval',type=int,default=60)

    def handle(self,*args,**options):
        if options['interval'] < 1:
            raise CommandError('interval 必须为正数')
        while True:
            close_old_connections()
            try:
                result = run_sync(full=options['full'],heartbeat=HEARTBEAT.touch if options['watch'] else lambda:None)
                self.stdout.write(json.dumps(result,ensure_ascii=False))
            except Exception as exc:
                if not options['watch']:
                    raise CommandError(str(exc)) from exc
                logger.exception('物料同步失败，已有主档保留，下周期续传')
            if not options['watch']:
                return
            for _ in range(options['interval']):
                HEARTBEAT.touch()
                time.sleep(1)
