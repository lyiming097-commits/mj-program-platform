import time
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from ...integrations.procurement.models import ProcurementConnection
from ...integrations.procurement.sync import sync_connection, deliver_one
from ...integrations.procurement.production.sync import sync_production


class Command(BaseCommand):
    help = '同步采购发布来源和仓储事实；默认执行一次，--watch 持续运行'

    def add_arguments(self, parser):
        parser.add_argument('--watch', action='store_true')
        parser.add_argument('--company-id')

    def handle(self, *args, **options):
        while True:
            close_old_connections()
            query = ProcurementConnection.objects.filter(enabled=True)
            if options['company_id']:
                query = query.filter(company_id=options['company_id'])
            for ident in query.order_by('pk').values_list('pk', flat=True):
                sync_connection(ident)
                sync_production(ident)
                sync_production(ident, purpose='feeding')
            from ...inventory.reservations.production import reconcile_all
            from ...integrations.procurement.importer import SERVICE_ACTOR
            reconcile_all(SERVICE_ACTOR, company_id=options['company_id'])
            for _ in range(200):
                if not deliver_one():
                    break
            Path('/tmp/warehouse-procurement.heartbeat').touch()
            if not options['watch']:
                self.stdout.write('来源窗口与待发回执处理完成；逐单问题见采购对接状态')
                return
            time.sleep(5)
