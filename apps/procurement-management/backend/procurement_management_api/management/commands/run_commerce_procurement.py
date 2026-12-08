"""Run the App's own commerce/procurement queue, independently of stock sync."""
import time
import logging
from pathlib import Path
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from ...commerce_bridge.worker import tick

class Command(BaseCommand):
    def add_arguments(self,parser):
        parser.add_argument('--once',action='store_true')
    def handle(self,*args,**options):
        while True:
            close_old_connections()
            try:tick()
            except Exception as exc:
                logging.getLogger(__name__).warning('商务采购同步本轮未完成：%s',type(exc).__name__)
                if options['once']:raise
            Path('/tmp/commerce-procurement.heartbeat').touch()
            if options['once']:return
            time.sleep(5)
