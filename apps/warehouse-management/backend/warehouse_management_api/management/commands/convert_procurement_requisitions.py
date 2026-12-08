from django.core.management.base import BaseCommand
from ...inventory.reservations.legacy_production import preview, convert
from ...inventory.reservations.production import reconcile_all
from ...integrations.procurement.importer import SERVICE_ACTOR


class Command(BaseCommand):
    help = '预检采购 BOM 备料旧单；--apply 转换未出库单，保留原库存预留'

    def add_arguments(self, parser):
        parser.add_argument('--company-id', required=True, type=int)
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        for row in preview(options['company_id']):
            result = convert(row['id'], SERVICE_ACTOR) if options['apply'] and row['eligible'] else row['reason']
            self.stdout.write(f"{row['number']}: {result}")
        if options['apply']:
            reconcile_all(SERVICE_ACTOR, company_id=options['company_id'])
