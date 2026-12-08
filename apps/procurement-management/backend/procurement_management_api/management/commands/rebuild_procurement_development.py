import json
import sys
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from ...development_data.rebuild import reset, catalog, cases, exports, verification
from ...development_data.rebuild.common import require_development, DATASET
from ...attachments.models import Attachment
from ...attachments.storage import cleanup_files


class Command(BaseCommand):
    help = "产品档案基准的本地采购重建；由专用协调器调用，不写其他 App"

    def add_arguments(self, parser):
        parser.add_argument(
            "stage",
            choices=[
                "preflight",
                "preview",
                "retained",
                "reset",
                "remove-files",
                "records",
                "catalog",
                "cases",
                "production",
                "assembly",
                "finance",
                "export",
                "verify",
                "cleanup",
            ],
        )
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        require_development()
        stage = options["stage"]
        readers = {
            "preflight": catalog.preflight,
            "preview": reset.preview,
            "retained": reset.retained,
            "records": reset.records,
            "export": exports.export,
            "verify": verification.verify,
        }
        if stage in readers:
            result = readers[stage]()
        else:
            if not options["apply"]:
                raise CommandError("写入阶段必须指定 --apply")
            data = json.load(sys.stdin)
            if data.get("dataset") != DATASET:
                raise CommandError("数据集标识无效")
            if stage == "remove-files":
                root = Path(settings.MEDIA_ROOT).resolve()
                paths = []
                for key in data.get("keys", []):
                    path = (root / key).resolve()
                    if not path.is_relative_to(root) or path == root:
                        raise CommandError("附件路径越界")
                    if not Attachment.objects.filter(storage_key=key).exists():
                        paths.append(path)
                cleanup_files(paths)
                result = {"removed": len(paths)}
            elif stage in ("reset", "cleanup"):
                ids = (
                    None
                    if stage == "reset"
                    else data.get("owned", {}).get("attachments", [])
                )
                paths = [
                    Path(settings.MEDIA_ROOT) / k
                    for k in Attachment.objects.filter(
                        **({"pk__in": ids} if ids is not None else {})
                    ).values_list("storage_key", flat=True)
                ]
                result = (
                    reset.reset(data.get("planHash"))
                    if stage == "reset"
                    else reset.cleanup(data["owned"])
                )
                cleanup_files(paths)
            elif stage == "catalog":
                result = catalog.prepare()
            else:
                result = cases.prepare(stage)
        self.stdout.write(json.dumps(result, ensure_ascii=False, default=str))
