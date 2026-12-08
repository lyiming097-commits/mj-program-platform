import json
from uuid import UUID
from django.core.management.base import BaseCommand, CommandError
from ...shared.serializers import wire
from ...warehouse_sync.reservations.history.audit import audit
from ...shared.errors import DomainError


class Command(BaseCommand):
    help = '只读核对历史库存调用、BOM 预留和调拨计划；不占用、不建单、不切换'

    def add_arguments(self, parser):
        parser.add_argument('--ledger-id', action='append', help='具体采购账套 UUID，可重复；默认所有启用账套')

    def handle(self, *args, **options):
        try:
            ids = [UUID(value) for value in options['ledger_id']] if options['ledger_id'] else None
        except (ValueError, TypeError):
            raise CommandError('ledger-id 须为真实具体账套 UUID') from None
        try:
            result = audit(ids)
        except DomainError as error:
            raise CommandError(str(error)) from error
        self.stdout.write(json.dumps(wire(result), ensure_ascii=False, indent=2))
