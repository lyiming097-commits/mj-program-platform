from types import SimpleNamespace

from django.core.management.base import BaseCommand
from django.db import transaction

from ...audit.services import log
from ...tasks.flow_schedule import schedule_delivery
from ...tasks.flow_timing_backfill import backfill
from ...tasks.models import ProcurementTask


class Command(BaseCommand):
    help = "以要求交期为归档截止日，从归档向接单审批倒排全部任务节点，保留真实执行时间与已冻结工期；默认只预览。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--task", help="仅处理指定任务 UUID")

    def handle(self, *args, **options):
        tasks = ProcurementTask.objects.exclude(status="cancelled").order_by("pk")
        if options["task"]:
            tasks = tasks.filter(pk=options["task"])
        ctx = SimpleNamespace(user_id="service:task-delivery-replan", actor_user_id="service:task-delivery-replan", is_proxy=False)
        count = 0
        for task in tasks.iterator():
            with transaction.atomic():
                _, keys = schedule_delivery(ctx, task, apply=options["apply"])
                if keys:
                    count += len(keys)
                    self.stdout.write(f"{task.number}: {', '.join(keys)}")
                    if options["apply"]:
                        backfill(ctx, task, apply=True)
                        log(ctx, task, "replan_delivery_schedule", {"nodes": keys, "direction": "backward", "scheduleEnd": "archive"})
        self.stdout.write(f"{'已倒排' if options['apply'] else '待倒排'} {count} 个节点计划；实际执行时间保持不变。")
