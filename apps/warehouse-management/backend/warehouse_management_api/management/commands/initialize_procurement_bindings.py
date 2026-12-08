import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ...companies.models import WarehouseCompany
from ...master_data.models import Warehouse
from ...integrations.procurement.client import ProcurementClient
from ...integrations.procurement.configuration import configure
from ...integrations.procurement.models import ProcurementConnection

PAIRS = [('mj','MJ-001'), ('baonuo','BN-001'), ('zhixue','ZX-001'),
         ('youxue','YX-001'), ('dechang','DC-001'), ('defeng','DF-001')]


class Command(BaseCommand):
    help = '按已核对编码预览六组公司绑定；--apply 显式追加，不覆盖已有配置'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        ledgers = ProcurementClient().ledgers()
        rows = []
        for company_code, ledger_code in PAIRS:
            company = WarehouseCompany.objects.filter(code=company_code).first()
            ledger = next((row for row in ledgers if row['code']==ledger_code and row['enabled']), None)
            if not company or company.status != '启用' or not ledger:
                raise CommandError(f'{company_code} / {ledger_code} 不存在或停用，未写入任何配置')
            query = Warehouse.objects.filter(company=company, status='在用')
            if company_code == 'mj':
                query = query.filter(code__in=['WH-01','WH-02','WH-03','WH-04','WH-05','WH-06'])
            warehouses = list(query.order_by('pk').values('id','name'))
            existing = ProcurementConnection.objects.filter(company=company).first()
            if existing and str(existing.ledger_id) != ledger['id']:
                raise CommandError(f'{company_code} 已有不同绑定，禁止覆盖')
            rows.append({'companyId':str(company.pk), 'companyCode':company.code, 'companyName':company.name,
                'ledgerId':ledger['id'], 'ledgerName':ledger['name'], 'warehouseIds':[str(x['id']) for x in warehouses],
                'warehouses':warehouses, 'enabled':bool(warehouses),
                'reason':'' if warehouses else '当前公司没有有效收货仓库，绑定保持停用；配置仓库后再启用',
                'action':'保留已有配置' if existing else '新增'})
        self.stdout.write(json.dumps({'apply':options['apply'], 'items':rows}, ensure_ascii=False, indent=2))
        if options['apply']:
            with transaction.atomic():
                for row in rows:
                    if row['action']=='新增':
                        configure({**row,'expectedVersion':'0'}, ledgers)
            self.stdout.write(self.style.SUCCESS('缺失绑定已追加；已有绑定与用户配置保持'))
