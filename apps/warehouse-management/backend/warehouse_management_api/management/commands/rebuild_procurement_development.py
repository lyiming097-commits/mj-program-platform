import json
import sys
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from ...development_data.procurement_rebuild import (
    reset,
    catalog,
    receiving,
    shipping,
    verification,
)
from ...development_data.procurement_rebuild.common import DATASET
from ...integrations.procurement.models import ProcurementConnection, ProcurementOutbox
from ...integrations.procurement.sync import deliver_one


class Command(BaseCommand):
    help = "本地采购仓储重建；只操作仓储库"

    def add_arguments(self, parser):
        parser.add_argument(
            "stage",
            choices=[
                "preflight",
                "preview",
                "retained",
                "reset",
                "records",
                "catalog",
                "purchases",
                "production",
                "finished",
                "shipping",
                "deliver",
                "verify",
                "cleanup",
            ],
        )
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("仅允许 DEBUG 开发环境")
        stage = options["stage"]
        if stage in ("preview", "retained", "records"):
            result = getattr(reset, stage)()
        else:
            data = json.load(sys.stdin)
            if data.get("dataset") != DATASET:
                raise CommandError("数据集标识无效")
            if stage not in ("preflight", "verify") and not options["apply"]:
                raise CommandError("写入阶段必须指定 --apply")
            if stage == "preflight":
                result = catalog.preflight(data)
            elif stage == "verify":
                result = verification.verify(data)
            elif stage == "reset":
                result = reset.reset(data.get("planHash"))
                ProcurementConnection.objects.update(
                    checkpoint=None,
                    window_since=None,
                    window_until=None,
                    cursor="",
                    last_full_at=None,
                    last_success_at=None,
                    last_error="",
                    lease_owner="",
                    lease_until=None,
                    retry_requested=True,
                )
            elif stage == "cleanup":
                result = reset.cleanup(data["owned"])
            elif stage == "catalog":
                result = catalog.prepare(data)
            elif stage == "purchases":
                result = receiving.purchases(data)
            elif stage == "production":
                result = receiving.production(data)
            elif stage == "finished":
                result = receiving.production(data, finished=True)
            elif stage == "shipping":
                result = shipping.prepare(data)
            elif stage == "deliver":
                for _ in range(2000):
                    if not deliver_one():
                        break
                failed = list(
                    ProcurementOutbox.objects.exclude(
                        status__in=["sent", "exported"]
                    ).values("kind", "last_error")[:3]
                )
                if failed:
                    raise CommandError("回执未全部成功：" + str(failed))
                result = {"delivered": True}
        self.stdout.write(json.dumps(result, ensure_ascii=False, default=str))
