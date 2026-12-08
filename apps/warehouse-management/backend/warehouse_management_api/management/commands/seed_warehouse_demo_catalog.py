import json

from django.core.management.base import BaseCommand, CommandError

from ...acceptance.demo_catalog import initialize_demo_catalog
from ...application.errors import DomainError


class Command(BaseCommand):
    help = "预览原型六家公司及仓库资料；--apply 才追加，不覆盖配置、库存或已有资料。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        try:
            result = initialize_demo_catalog(apply=options["apply"])
        except DomainError as exc:
            raise CommandError(f"{exc.code}: {exc.message}") from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False))
