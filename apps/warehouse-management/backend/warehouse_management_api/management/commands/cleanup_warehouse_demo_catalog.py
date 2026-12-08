import json

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from ...acceptance.catalog_cleanup import cleanup_demo_catalog
from ...application.errors import DomainError


class Command(BaseCommand):
    help = "本地预览非原型公司及关联数据删除；备份后使用 --apply --expected-plan 执行整批清理。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expected-plan")

    def handle(self, *args, **options):
        try:
            result = cleanup_demo_catalog(apply=options["apply"], expected_plan=options["expected_plan"])
        except (DomainError, DatabaseError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False, default=str))
