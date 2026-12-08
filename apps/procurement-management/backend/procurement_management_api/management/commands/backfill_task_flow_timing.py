from types import SimpleNamespace

from django.core.management.base import BaseCommand

from ...tasks.flow_timing_backfill import backfill
from ...tasks.models import ProcurementTask


class Command(BaseCommand):
    help = "依据已保存的审批、接收、装配、仓储和结算事件补齐任务节点计划；默认只预览。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--task", help="仅修复指定任务 UUID")

    def handle(self, *args, **options):
        tasks = ProcurementTask.objects.exclude(status="cancelled").order_by("pk")
        if options["task"]:
            tasks = tasks.filter(pk=options["task"])
        ctx = SimpleNamespace(user_id="service:task-flow-timing-repair")
        count = 0
        for task in tasks.iterator():
            keys = backfill(ctx, task, apply=options["apply"])
            if keys:
                count += len(keys)
                self.stdout.write(f"{task.number}: {', '.join(keys)}")
        self.stdout.write(f"{'已补齐' if options['apply'] else '待补齐'} {count} 个节点计划；已有计划保持不变。")
