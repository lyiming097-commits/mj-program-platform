"""Additive, idempotent outsourcing fixtures; preview rolls back DB and files."""
from django.apps import apps
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.utils import timezone

from ...attachments.storage import cleanup_files
from ...catalogs.models import Item
from ...models import AppConfigurationRevision
from ...shared.serializers import wire
from ...shared.services import signature
from ...shared.snapshot_models import ImportedSnapshot
from ..full_cycle.common import DEFAULT_PRODUCT
from ..rebuild.catalog import configured_series, contexts, source
from ..rebuild.common import require_development
from ..scenarios.runner import describe
from . import catalog, contracts, expenses, invoices, payments
from .common import DATASET, OutsourcingScenarios


def record_ids():
    # Ownership reporting is read-only and must remain independent of the old
    # reset command's explicitly destructive table admission policy.
    return {model._meta.db_table: list(map(str, model.objects.order_by("pk").values_list("pk", flat=True)))
        for model in apps.get_app_config("procurement_management_api").get_models()}


def manifest():
    return ImportedSnapshot.objects.filter(kind="developmentDataset", source_key=DATASET).first()


def verify():
    require_development()
    previous = manifest()
    if not previous:
        raise CommandError("尚未生成委外开发场景")
    result = describe(previous.payload)
    if result["missing"]:
        raise CommandError("委外场景记录已被移除：" + "、".join(result["missing"]))
    return result


def prepare(*, apply=False, progress=None):
    require_development()
    if manifest():
        return {**verify(), "applied": apply, "replayed": True}
    progress = progress or (lambda message: None)
    src = source()
    ctxs, series = contexts(src), configured_series(src)
    if not {"manager", "purchaser", "handler", "finance"} <= set(ctxs):
        raise CommandError("现有审批、采购、经办或财务岗位不完整")
    product = Item.objects.get(code=DEFAULT_PRODUCT, unit=src["product"]["unit"], enabled=True)
    suite = OutsourcingScenarios(src, ctxs, series, product)
    succeeded, nested = False, connection.in_atomic_block
    try:
        with transaction.atomic():
            if connection.vendor == "postgresql" and not nested:
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            mutex, _ = AppConfigurationRevision.objects.get_or_create(key=DATASET)
            AppConfigurationRevision.objects.select_for_update().get(pk=mutex.pk)
            if manifest():
                return {**verify(), "applied": apply, "replayed": True}
            before = record_ids()
            for title, action in [
                ("真实委外物料与模拟供应商", catalog.prepare),
                ("合同、审批、修订及催交", contracts.prepare),
                ("预付款、应付款、流水及退款", payments.prepare),
                ("发票核验及原件异常", invoices.prepare),
                ("加工运输辅助费用", expenses.prepare),
            ]:
                progress(title)
                action(suite)
            after = record_ids()
            owned = {table: sorted(set(ids) - set(before.get(table, []))) for table, ids in after.items()}
            payload = wire({"dataset": DATASET, "createdAt": timezone.now(), "ledgerId": suite.ledger.pk,
                "productCode": product.code, "bomRevision": src["bom"]["revision"],
                "supplierIds": [profile.supplier_id for profile in suite.profiles],
                "materialCodes": [item.code for item in suite.materials],
                "scenarios": suite.rows, "owned": {table: ids for table, ids in owned.items() if ids},
                "boundaries": [
                    "增量追加，不删除或重写现有开发记录；重复执行不覆盖人工办理结果。",
                    "物料及BOM取产品档案真实接口，员工与审批权限沿用现有Auth目录和采购设置。",
                    "已下单委外按正式业务服务发布至仓储，等待真实收货、质检及入库，不伪造仓储事实。",
                    "供应商反馈完工仅为沟通记录，不代表实际入库或生产完成。",
                    "结算分别使用明确的合同到期或30%预付款条款，不冒充合格入库到期。",
                    "发票PDF、付款凭证及银行账号均明确为模拟，未发送消息或执行真实银行付款。",
                ]})
            ImportedSnapshot.objects.create(kind="developmentDataset", source_key=DATASET,
                source_revision=1, payload=payload, content_signature=signature(payload), created_by_user_id=DATASET)
            result = {**describe(payload), "applied": apply, "replayed": False}
            if not apply:
                transaction.set_rollback(True)
        succeeded = apply
        return result
    finally:
        if not succeeded:
            cleanup_files(suite.paths)
