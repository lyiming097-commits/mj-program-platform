import json
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction

from ..models import AppConfigurationRevision
from ..shared.snapshot_models import ImportedSnapshot
from ..shared.services import signature
from .catalogs import seed_catalogs
from .common import Seed, ACTOR, SOURCE
from .purchases import seed_purchases
from .stock_bom import seed_stock
from .tasks import seed_tasks

DEFAULT_FIXTURE = Path(__file__).parent / "data/v2_3.json"
PROTOTYPE_SHA256 = "1212900319ef56e541bc7c35f71a1182c9b414543030744845238f36413882ad"


def load_fixture(path=DEFAULT_FIXTURE):
    fixture = json.loads(Path(path).read_text(encoding="utf-8"))
    if fixture.get("schemaVersion") != 1 or fixture.get("source", {}).get("sha256") != PROTOTYPE_SHA256:
        raise CommandError("不是已核对的 V2.3 原型数据文件。")
    return fixture


def seed_prototype(*, apply=False, fixture=None):
    if not settings.DEBUG:
        raise CommandError("原型样例只允许导入 DEBUG 开发环境。")
    fixture = load_fixture() if fixture is None else fixture
    digest = signature(fixture)
    try:
        with transaction.atomic():
            AppConfigurationRevision.objects.get_or_create(key="prototype-seed")
            AppConfigurationRevision.objects.select_for_update().get(key="prototype-seed")
            marker = ImportedSnapshot.objects.filter(kind="prototype-seed", source_key=SOURCE, source_revision=1).first()
            if marker:
                if marker.content_signature != digest:
                    raise CommandError("原型样例版本内容冲突；未覆盖现有数据。")
                for name, ids in marker.payload["recordIds"].items():
                    model = apps.get_model("procurement_management_api", name)
                    if model.objects.filter(pk__in=ids).count() != len(ids):
                        raise CommandError(f"原型样例记录已缺失：{name}；未自动补建或覆盖。")
                return {"applied": False, "replayed": True, "counts": marker.payload["counts"], "signature": digest}
            seed = Seed(fixture)
            seed_catalogs(seed)
            seed_tasks(seed)
            seed_stock(seed)
            seed_purchases(seed)
            if connection.vendor == "postgresql":
                # A rollback-only preview must still validate deferred composite FKs.
                with connection.cursor() as cursor:
                    cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            ImportedSnapshot.objects.create(kind="prototype-seed", source_key=SOURCE,
                source_revision=1, content_signature=digest, created_by_user_id=ACTOR,
                payload={"source": fixture["source"], "counts": dict(seed.counts),
                    "recordIds": dict(seed.ids), "prototype": fixture["prototype"]})
            result = {"applied": apply, "replayed": False, "counts": dict(seed.counts), "signature": digest}
            if not apply:
                transaction.set_rollback(True)
            return result
    except (IntegrityError, ValidationError) as error:
        raise CommandError(f"样例与现有数据或模型约束冲突，整批已回滚：{error}") from error
