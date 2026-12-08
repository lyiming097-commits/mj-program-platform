import json

from django.core.management.base import BaseCommand, CommandError

from ...development_data.full_cycle.common import DEFAULT_PEOPLE, DEFAULT_PRODUCT, require_development
from ...development_data.full_cycle.lifecycle import cleanup, manifest
from ...development_data.full_cycle.runner import prepare
from ...development_data.full_cycle.sources import read_sources
from ...development_data.full_cycle.verification import verify


class Command(BaseCommand):
    help = "采购闭环联调数据：默认完整校验后回滚，--apply 显式写入；不修改产品档案或仓储"

    def add_arguments(self, parser):
        parser.add_argument("--stage", choices=["prepare", "verify", "cleanup"], default="prepare")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--product-code", default=DEFAULT_PRODUCT)
        parser.add_argument("--subject-id", default="1")
        for role, user in DEFAULT_PEOPLE.items():
            parser.add_argument(f"--{role}-user-id", default=user)

    def handle(self, *args, **options):
        require_development()
        if options["stage"] == "cleanup":
            result = cleanup(apply=options["apply"])
        else:
            people = {role: options[f"{role}_user_id"] for role in DEFAULT_PEOPLE}
            if options["stage"] == "verify":
                state = manifest()
                if not state:
                    raise CommandError("闭环联调数据尚未导入")
                source = read_sources(state.payload["productCode"], state.payload["people"], state.payload["subjectId"])
                result = verify(source)
            else:
                result = prepare(apply=options["apply"], product_code=options["product_code"],
                                 people=people, subject_id=options["subject_id"], progress=self.stderr.write)
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
