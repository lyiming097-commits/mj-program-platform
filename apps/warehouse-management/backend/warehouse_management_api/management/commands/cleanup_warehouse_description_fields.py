import json

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from ...acceptance.description_cleanup import cleanup_description_fields
from ...application.errors import DomainError


class Command(BaseCommand):
    help = '预览手工其他入库、其他出库和调拨的旧扩展字段清理；本地备份后使用 --apply --expected-plan 应用。'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--expected-plan')

    def handle(self, *args, **options):
        try:
            result = cleanup_description_fields(apply=options['apply'], expected_plan=options['expected_plan'])
        except (DomainError, DatabaseError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False, default=str))
