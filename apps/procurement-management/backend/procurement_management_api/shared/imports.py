from django.db import transaction
from ..models import AppConfigurationRevision
from ..audit.services import log
from .snapshot_models import ImportedSnapshot
from .import_serializers import Envelope, PAYLOADS
from .services import signature
from .errors import require


def source_key(kind, data):
    if kind == "inventory":
        return "inventory:" + signature(
            {
                key: str(data[key])
                for key in ["ledgerId", "itemId", "sourceApp", "warehouseExternalId"]
            }
        )
    if kind == "warehouse":
        return (
            str(data["orderLineId"])
            if data.get("orderLineId")
            else "production:" + str(data["productionLineId"])
            if data.get("productionLineId")
            else "task:" + str(data["taskId"])
        )
    return str(data["id"])


def apply_payload(ctx, kind, data, revision):
    from ..catalogs.import_services import MODELS, import_catalog
    from ..inventory.import_services import import_inventory
    from ..production.import_services import import_production
    from ..warehouse.import_services import import_warehouse

    if kind in MODELS:
        return import_catalog(ctx, kind, data, revision)
    return {
        "inventory": import_inventory,
        "production": import_production,
        "warehouse": import_warehouse,
    }[kind](ctx, data, revision)


@transaction.atomic
def import_snapshots(ctx, envelopes, *, apply=False):
    ctx.require_business()
    require(
        isinstance(envelopes, list) and 0 < len(envelopes) <= 5000,
        "快照必须是 1 至 5000 条记录的数组",
    )
    require(not any(isinstance(row, dict) and row.get("kind") == "sales" for row in envelopes),
            "销售来源须通过商务 App 正式流转接入，不支持销售快照导入",
            code="COMMERCE_RELEASE_REQUIRED", status=409)
    # A migration seeds this mutex. Preview executes the same validators, then rolls back.
    AppConfigurationRevision.objects.select_for_update(no_key=True).get(
        key="snapshot-imports"
    )
    report = []
    for raw in envelopes:
        serializer = Envelope(data=raw)
        serializer.is_valid(raise_exception=True)
        envelope = serializer.validated_data
        kind, key, revision = envelope["kind"], envelope["key"], envelope["revision"]
        parser = PAYLOADS[kind](data=envelope["payload"])
        parser.is_valid(raise_exception=True)
        data = parser.validated_data
        require(key == source_key(kind, data), "快照 key 不符合该种类的稳定身份规则")
        digest = signature(envelope["payload"])
        existing = ImportedSnapshot.objects.filter(
            kind=kind, source_key=key, source_revision=revision
        ).first()
        if existing:
            require(
                existing.content_signature == digest,
                "同版本快照内容冲突",
                code="SNAPSHOT_CONFLICT",
                status=409,
            )
            report.append(
                {"kind": kind, "key": key, "revision": revision, "result": "replayed"}
            )
            continue
        latest = (
            ImportedSnapshot.objects.filter(kind=kind, source_key=key)
            .order_by("-source_revision")
            .first()
        )
        if latest and latest.source_revision > revision:
            report.append(
                {
                    "kind": kind,
                    "key": key,
                    "revision": revision,
                    "result": "ignoredOlder",
                }
            )
            continue
        obj = apply_payload(ctx, kind, data, revision)
        ImportedSnapshot.objects.create(
            kind=kind,
            source_key=key,
            source_revision=revision,
            content_signature=digest,
            payload=envelope["payload"],
            created_by_user_id=ctx.user_id,
        )
        log(
            ctx,
            obj,
            "import_snapshot",
            {"kind": kind, "key": key, "revision": revision},
        )
        report.append(
            {
                "kind": kind,
                "key": key,
                "revision": revision,
                "result": "applied" if apply else "wouldApply",
                "objectId": str(obj.pk),
            }
        )
    if not apply:
        transaction.set_rollback(True)
    return report
