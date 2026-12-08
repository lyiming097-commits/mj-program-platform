import json

from django.core.management.base import BaseCommand, CommandError

from ...task_document import DocumentError
from ...task_document_migration import apply_plan, build_plan


class Command(BaseCommand):
    help = "预检任务脑图文档迁移；--apply 必须匹配预检摘要，不覆盖已有文档。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--fingerprint", default="")
        parser.add_argument("--activate", action="store_true", help="与转换同事务切换权威结构并封锁旧写入口")
        parser.add_argument("--orphans", choices=["block", "restore", "delete", "text"], default="block",
            help="无本体历史任务：默认阻断；text 保留引用的标题和子树为独立文本，并退役旧任务")

    def handle(self, *args, **options):
        try:
            if options["apply"] and not options["fingerprint"]:
                raise CommandError("应用迁移必须提供 --fingerprint")
            if options["activate"] and not options["apply"]:
                raise CommandError("--activate 必须同时使用 --apply")
            plan = apply_plan(options["fingerprint"], activate=options["activate"], orphan_policy=options["orphans"]) \
                if options["apply"] else build_plan(orphan_policy=options["orphans"])
            self.stdout.write(json.dumps({"applied": options["apply"], "fingerprint": plan["fingerprint"],
                "documentCount": len(plan["documents"]), "originalTaskCount": len(plan["originals"]),
                "textNodeCount": sum(row["type"] == "text" for entry in plan["documents"] for row in entry["document"]["nodes"]),
                "referenceNodeCount": sum(row["type"] == "reference" for entry in plan["documents"] for row in entry["document"]["nodes"]),
                "orphanTaskIds": plan["orphanTaskIds"], "orphanPolicy": plan["orphanPolicy"],
                "retiredTaskIds": plan["retiredTaskIds"],
                "adjustments": plan["adjustments"], "problems": plan["problems"]}, ensure_ascii=False, indent=2))
        except DocumentError as exc:
            raise CommandError(str(exc)) from exc
