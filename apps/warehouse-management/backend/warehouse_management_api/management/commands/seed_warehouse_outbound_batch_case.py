import json

from django.core.management.base import BaseCommand, CommandError

from warehouse_management_api.acceptance.outbound_batch_case import initialize_outbound_batch_case
from warehouse_management_api.application.actor import Actor
from warehouse_management_api.application.errors import DomainError
from warehouse_management_api.companies.commands import command_company


class Command(BaseCommand):
    help = '预览批量出库验收案例；--apply 显式追加带 UUID 标识的数据，不覆盖或重置已有记录'

    def add_arguments(self, parser):
        parser.add_argument('--case-id', required=True)
        parser.add_argument('--company', default='mj')
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        actor = Actor('warehouse-local-acceptance', '本地验收', 'warehouse-local-acceptance', '本地验收')
        try:
            result = initialize_outbound_batch_case(command_company(options['company']), actor,
                                                    options['case_id'], apply=options['apply'])
        except DomainError as error:
            raise CommandError(f'{error.code}: {error.message}') from error
        self.stdout.write(json.dumps(result, ensure_ascii=False))
