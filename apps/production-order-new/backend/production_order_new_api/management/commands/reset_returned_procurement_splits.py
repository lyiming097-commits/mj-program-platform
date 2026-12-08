"""Review or apply split restarts for already received procurement returns."""
import json
from pathlib import Path
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ...domain.sales_records import SalesOrderRecord
from ...procurement_bridge.models import ProcurementReturn, ProcurementProjection
from ...procurement_bridge.protocol import digest
from ...procurement_bridge.split_return import current_open_return, has_split_reset, restart_split


def freeze(order, back):
    return {
        "orderId": str(order.pk), "orderNumber": order.business_no, "updatedAt": order.updated_at.isoformat(),
        "returnId": str(back.pk), "eventId": str(back.event_id), "returnVersion": str(back.version),
        "releaseId": str(back.event.release_id),
    }


class Command(BaseCommand):
    help = "核对历史采购退回的拆单重置清单。显式传入冻结清单及摘要才执行。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--manifest", type=Path)
        parser.add_argument("--expected-digest")

    def handle(self, *args, **options):
        if not options["apply"]:
            orders = SalesOrderRecord.objects.filter(
                pk__in=ProcurementReturn.objects.filter(status="open").values("order_id"),
            ).order_by("id")
            items = []
            for order in orders.iterator():
                back = current_open_return(order)
                if back and not has_split_reset(order, back):
                    items.append(freeze(order, back))
            self.stdout.write(json.dumps({"applied": False, "digest": digest(items), "items": items}, ensure_ascii=False))
            return

        try:
            if options["manifest"] is None:
                raise ValueError("--apply 须提供冻结清单")
            items = json.loads(options["manifest"].read_text())["items"]
            keys = {"orderId", "orderNumber", "updatedAt", "returnId", "eventId", "returnVersion", "releaseId"}
            if not isinstance(items, list) or any(
                not isinstance(row, dict) or set(row) != keys or not all(isinstance(val, str) for val in row.values())
                for row in items
            ):
                raise ValueError("清单字段不完整")
            ids = {UUID(row["orderId"]) for row in items}
            if len(ids) != len(items) or digest(items) != options["expected_digest"]:
                raise ValueError("订单重复或清单摘要不匹配")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CommandError(f"冻结清单无效：{exc}") from exc

        results = []
        for row in sorted(items, key=lambda item: item["orderId"]):
            with transaction.atomic():
                order = SalesOrderRecord.objects.select_for_update().filter(pk=row["orderId"]).first()
                projection = ProcurementProjection.objects.select_for_update().filter(order=order).first() if order else None
                back = current_open_return(order, projection) if projection else None
                if not back or str(back.pk) != row["returnId"]:
                    result = "退回已变化或订单不可办理"
                elif has_split_reset(order, back):
                    result = "已重置"
                elif freeze(order, back) != row:
                    result = "订单或退回版本已变化"
                else:
                    restart_split(order, back)
                    result = "本次重置"
                results.append({"orderId": row["orderId"], "returnId": row["returnId"], "result": result})
        self.stdout.write(json.dumps({
            "applied": True, "digest": options["expected_digest"], "results": results,
        }, ensure_ascii=False))
