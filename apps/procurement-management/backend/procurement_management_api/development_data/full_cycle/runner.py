from decimal import Decimal

from django.core.management.base import CommandError
from django.db import transaction

from ...attachments.storage import cleanup_files
from ...catalogs.models import Ledger
from ...purchases.models import PurchaseOrderLine
from ...settings.resolver import settings_read_scope, invalidate_read_cache
from ...shared.services import signature
from ...shared.snapshot_models import ImportedSnapshot
from .assembly import assemble
from .catalog import prepare_catalog, make_task
from .common import DATASET, LEDGER_CODE, DEFAULT_PRODUCT, DEFAULT_PEOPLE, require_development
from .execution import prepare_bom, prepare_resources, order_purchases, produce, receipt
from .lifecycle import lock, manifest
from .sources import read_sources, prepare_contexts, sync_materials
from .finance import settle
from .verification import describe, validate_created


def prepare(*, apply=False, product_code=DEFAULT_PRODUCT, people=None, subject_id="1", progress=None):
    require_development()
    progress = progress or (lambda message: None)
    people = dict(people or DEFAULT_PEOPLE)
    progress("读取 Auth 人员、公司主体与产品档案 BOM（只读）")
    source = read_sources(product_code, people, subject_id)
    paths = []
    succeeded = False
    try:
        with transaction.atomic(), settings_read_scope():
            lock()
            previous = manifest()
            if previous:
                if (previous.payload["productCode"], previous.payload["people"], previous.payload["subjectId"]) != (product_code, people, str(subject_id)):
                    raise CommandError("联调数据已存在且参数不同；请先显式清理，未覆盖现有数据")
                return {**describe(), "applied": apply, "replayed": True}
            if Ledger.objects.filter(code=LEDGER_CODE).exists():
                raise CommandError("联调账套编码已被其他数据使用，未覆盖")
            ctxs = prepare_contexts(source)
            progress("同步采购物料，准备独立联调账套和来源单")
            sync_materials(source)
            catalog = prepare_catalog(source, ctxs)
            make_task("intake", catalog, ctxs)
            make_task("bom", catalog, ctxs, approve=True)
            prepare_resources(catalog["ledger"], ctxs["manager"])
            for case in ("execution", "closeout"):
                progress(f"{case}：拆料及采购合同审批下单")
                task = make_task(case, catalog, ctxs, approve=True)
                prepare_bom(task, catalog, ctxs)
                order_purchases(task, ctxs, progress=progress)
                lines = list(PurchaseOrderLine.objects.filter(order__allocations__task=task).distinct())
                if case == "execution":
                    line = max(lines, key=lambda row: row.quantity)
                    receipt(ctxs["manager"], line=line, quantity=(line.quantity / 2).quantize(Decimal(".0001")))
                    produce(task, ctxs, finish=False)
                else:
                    progress("closeout：模拟到货、生产报工、装配及检验")
                    for line in lines:
                        receipt(ctxs["manager"], line=line)
                    produce(task, ctxs, finish=True)
                    assemble(task, catalog, ctxs)
                    progress("closeout：辅费、发票原件及分摊、财务付款")
                    settle(task, catalog, ctxs, paths, progress=progress)
            progress("验证所有节点及真实归档命令")
            checks = validate_created(ctxs)
            metadata = {"productCode": product_code, "bomRevision": source["bom"]["revision"],
                        "people": people, "subjectId": str(subject_id)}
            ImportedSnapshot.objects.create(kind="developmentDataset", source_key=DATASET,
                source_revision=1, content_signature=signature(metadata), payload=metadata, created_by_user_id=DATASET)
            report = {**describe(), **checks, **metadata, "applied": apply, "replayed": False}
            if not apply:
                transaction.set_rollback(True)
        succeeded = apply
        return report
    finally:
        invalidate_read_cache()
        # File writes are not transactional. Failed and preview runs leave no files.
        if not succeeded:
            cleanup_files(paths)
