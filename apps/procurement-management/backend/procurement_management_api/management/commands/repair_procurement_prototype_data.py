import json

from django.core.management.base import BaseCommand

from ...development_data.current_repair import repair_current
from ...development_data.current_sources import DEFAULT_USERS


class Command(BaseCommand):
    help = "以现有 Auth 目录补齐旧原型采购数据；默认完整预演回滚，--apply 写开发库；产品档案只读"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        for role, user in DEFAULT_USERS.items():
            parser.add_argument(f"--{role}-user-id", default=user)

    def handle(self, *args, **options):
        result = repair_current(apply=options["apply"], users={
            role: options[f"{role}_user_id"] for role in DEFAULT_USERS})
        self.stdout.write(json.dumps(result, ensure_ascii=False))
