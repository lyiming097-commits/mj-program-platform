"""Stable identities and local checkpoints for the API-backed development dataset."""

from uuid import NAMESPACE_URL, uuid5
from django.conf import settings
from django.core.management.base import CommandError
from ...shared.snapshot_models import ImportedSnapshot
from ...shared.services import signature

DATASET = "procurement-warehouse-development-v2"
NOTE = "【开发模拟】采购仓储联调；非真实订单、成本或付款"
CASES = ("intake", "bom", "execution", "closeout")


def identity(key):
    return uuid5(NAMESPACE_URL, DATASET + ":" + key)


def require_development():
    if not settings.DEBUG:
        raise CommandError("仅允许 DEBUG 开发环境")


def state(stage):
    return ImportedSnapshot.objects.filter(
        kind="developmentDataset", source_key=DATASET + ":" + stage
    ).first()


def checkpoint(stage, payload):
    ImportedSnapshot.objects.create(
        kind="developmentDataset",
        source_key=DATASET + ":" + stage,
        source_revision=1,
        payload=payload,
        content_signature=signature(payload),
        created_by_user_id=DATASET,
    )


def validated(parser, payload):
    value = parser(data=payload)
    value.is_valid(raise_exception=True)
    return value.validated_data


def flow(ctx, task, command, parser, **payload):
    from ...tasks.flow_services import execute

    task.refresh_from_db()
    return execute(
        ctx,
        task.pk,
        command,
        validated(
            parser,
            {
                "operationId": str(identity(f"{task.pk}:{command}:{payload}")),
                "expectedVersion": task.row_version,
                **payload,
            },
        ),
    )
