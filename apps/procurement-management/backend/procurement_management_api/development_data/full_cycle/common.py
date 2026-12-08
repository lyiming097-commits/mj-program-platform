from uuid import NAMESPACE_URL, uuid5

from django.conf import settings
from django.core.management.base import CommandError

DATASET = "procurement-full-cycle-v1"
LEDGER_CODE = "DEV-PROC-CYCLE"
NOTE = "【开发模拟】采购闭环联调，不作为真实业务或仓储库存凭据"
DEFAULT_PRODUCT = "9.1.12.0258"
DEFAULT_PEOPLE = {
    "purchaser": "local_test",
    "manager": "demo-user-chief",
    "handler": "demo-user-zhou",
    "finance": "demo-user-li",
    "production": "demo-user-liusiyuan",
}
CASE_LABELS = {
    "intake": "01 待接单审批",
    "bom": "02 待拆料与备料",
    "execution": "03 采购与生产执行中",
    "closeout": "04 完整闭环（待归档）",
}


def require_development():
    if not settings.DEBUG:
        raise CommandError("闭环模拟数据命令仅允许 DEBUG 开发环境")


def identity(key):
    return uuid5(NAMESPACE_URL, f"{DATASET}:{key}")


def validated(parser, payload):
    value = parser(data=payload)
    value.is_valid(raise_exception=True)
    return value.validated_data


def flow(ctx, task, command, parser, **payload):
    from ...tasks.flow_services import execute
    task.refresh_from_db()
    return execute(ctx, task.pk, command, validated(parser, {
        "operationId": str(identity(f"{task.pk}:{command}:{payload}")),
        "expectedVersion": task.row_version, **payload,
    }))
