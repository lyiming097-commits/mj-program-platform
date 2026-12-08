from ..purchases.material_policy import policy_transaction
from decimal import Decimal
from django.db import transaction
from django.conf import settings
from django.utils import timezone
from ..tasks.models import ProcurementTask
from ..access.permissions import require_task_writer
from ..shared.errors import require
from ..shared.services import check_version, find, signature, touch
from ..audit.services import log
from ..inventory.warehouse_plans import find_stock, lock_items, require_resolved
from ..purchases.models import PurchaseOrder
from .models import BomRun, MaterialDisposition
from .queries import visible_runs
from .calculation_services import prepare, prepare_source

from .execution_services import update_execution


def disposition_source(line):
    path = getattr(line, "source_level_path", "") or "direct"
    split_key = getattr(line.run, "split_key", "")
    return signature(
        {
            "product": str(line.run.task_product_id),
            **({"splitKey": split_key} if split_key else {}),
            "path": path,
            "item": str(line.item_id),
            "code": line.item_code,
            "unit": line.unit,
        }
    )


def confirm(ctx, pk, data, *, inventory_read=None, purchase_groups=None, pre_purchase=None,
            registered=None, locked_run=None, locked_lines=None, validated_basis=None):
    require(not settings.PRE_PURCHASE_REQUIRE_REGISTRATION or pre_purchase is not None or not any(row['action'] == 'purchase' for row in data['items']),
        '零部件采购请先登记预采购，再到单据制作生成采购单', code='PRE_PURCHASE_REQUIRED', status=409)
    require(pre_purchase is not None or not any(row["action"] == "outsource" for row in data["items"]),
        "委外请先登记，再到单据制作生成委外单", code="PRE_OUTSOURCE_REQUIRED", status=409)
    visible = locked_run or visible_runs(ctx).filter(pk=pk).select_related("task_product__task").defer('bom_source_snapshot').first()
    require(visible, "拆料快照不存在或无权访问", status=404)
    from ..warehouse_sync.reservations.guards import current_command, prepared_source
    if not current_command():
        from ..warehouse_sync.reservations.entrypoints import confirm_bom
        return confirm_bom(ctx, visible, data)
    if locked_run is None:
        require_task_writer(ctx, visible.task_product.task)
    check_version(visible, data["expectedVersion"])
    source = prepared_source() or prepare_source(ctx, {"taskProductId": str(visible.task_product_id), "splitKey": visible.split_key, "expectedVersion": visible.task_product.task.row_version})
    if inventory_read is None and any(row['action'] in ('reserve', 'transfer') for row in data['items']):
        from ..warehouse_sync.live_inventory import read_inventory, apply_inventory_read
        selected = [row['runLineId'] for row in data['items'] if row['action'] in ('reserve', 'transfer')]
        apply_inventory_read(read_inventory(visible.ledger_id, list(visible.lines.filter(pk__in=selected).values_list('item_id', flat=True))))
    for row in data['items']:
        if row.get('stockAllocations'):
            row['_stockAllocations'] = row.pop('stockAllocations')
    return _confirm(ctx, pk, data, source, purchase_groups=purchase_groups, pre_purchase=pre_purchase,
                    registered=registered, locked_run=locked_run, locked_lines=locked_lines,
                    validated_basis=validated_basis)


@policy_transaction
def _confirm(ctx, pk, data, source, *, purchase_groups=None, pre_purchase=None, registered=None,
             locked_run=None, locked_lines=None, validated_basis=None):
    require(pre_purchase is not None or not any(row["action"] == "outsource" for row in data["items"]), "委外必须先登记", code="PRE_OUTSOURCE_REQUIRED", status=409)
    if locked_run is None:
        visible = visible_runs(ctx).filter(pk=pk).select_related('task_product').defer('bom_source_snapshot').first()
        require(visible, "拆料快照不存在或无权访问", status=404)
        from ..catalogs.models import Ledger
        ledger_ids = {visible.ledger_id} | {row['sourceLedgerId'] for row in data['items'] if row['action'] == 'transfer' and row.get('sourceLedgerId')}
        ledgers = list(Ledger.objects.select_for_update(no_key=True).filter(pk__in=ledger_ids).order_by('pk'))
        require(len(ledgers) == len(ledger_ids) and all(row.enabled for row in ledgers), '调拨账套不存在或已停用')
        task = ProcurementTask.objects.select_for_update(no_key=True).get(pk=visible.task_product.task_id)
        task.ledger = next(ledger for ledger in ledgers if ledger.pk == task.ledger_id)
        require_task_writer(ctx, task)
        run = BomRun.objects.select_for_update(no_key=True).defer('bom_source_snapshot').filter(pk=pk).first()
        require(run is not None, '拆料快照不存在或无权访问', status=404)
        run.task_product = visible.task_product
        run.task_product.task = task
    else:
        run = locked_run
        task = run.task_product.task
        require(task.ledger.enabled and run.ledger_id == task.ledger_id, '账套不存在或已停用')
    from ..task_handoff.guards import require_run_editable
    require_run_editable(run)
    check_version(run, data["expectedVersion"])
    lines = locked_lines if locked_lines is not None else {str(line.pk): line for line in run.lines.all()}
    for line in lines.values():
        line.run = run
    if locked_run is None:
        lock_items([line.item_id for line in lines.values() if line.item_id])
    _, _, source, _, current_signature = prepare(
        ctx,
        {
            "taskProductId": str(run.task_product_id),
            "splitKey": run.split_key,
            "expectedVersion": task.row_version,
        },
        source, locked_product=run.task_product if locked_run is not None else None,
    )
    require(
        source["cacheStatus"] == "fresh",
        "当前产品档案 BOM 来自过期缓存，不能确认拆料，请刷新后重试",
        code="STALE_PRODUCT_ARCHIVE_CACHE",
        status=409,
    )
    if source["blockingIssues"]:
        issue = source["blockingIssues"][0]
        require(False, issue["message"], code=issue["code"], status=409)
    require(
        current_signature == run.source_signature,
        "产品档案 BOM 或库存事实已变化，请重新预览拆料",
        code="BOM_SOURCE_CHANGED",
        status=409,
    )
    require(
        BomRun.objects.filter(task_product_id=run.task_product_id, split_key=run.split_key)
        .order_by("-run_no").values_list('pk', flat=True).first()
        == run.pk,
        "只能确认当前拆料快照",
        code="BOM_RUN_STALE",
        status=409,
    )
    # Reuse the locked task and ledger associations for every line in this run.
    run.task_product.task = task
    require_resolved([lines[str(row['runLineId'])].item_id for row in data['items'] if row['action'] in ('reserve', 'transfer') and str(row['runLineId']) in lines])
    from .material_requirements import planned_quantities
    from .supply_rules import outsourcing_state, supply_dispositions, validate_effective_demand
    basis = validated_basis or {}
    previous_dispositions = basis["dispositions"] if "dispositions" in basis else supply_dispositions(run)
    effective = basis["effective"] if "effective" in basis else outsourcing_state(run, dispositions=previous_dispositions)[0]
    stock_quantities = {line.pk: effective.get(disposition_source(line), {}).get('reserved', Decimal(0)) for line in lines.values()}
    extra_quantities = {}
    for row in data['items']:
        line = lines.get(str(row['runLineId']))
        if line:
            if row['action'] == 'reserve':
                stock_quantities[line.pk] = row['quantity']
            extra_quantities[line.pk] = row['extraStockQuantity']
    demand_limits = planned_quantities(run, stock_quantities=stock_quantities, extra_quantities=extra_quantities,
                                      lines=list(lines.values()), state=effective, production=basis.get("production"))
    chosen, totals, seen, actions = set(), {}, set(), {}
    for row in data["items"]:
        line = lines.get(str(row["runLineId"]))
        require(line, "分流行不属于本次拆料")
        key = (str(line.pk), row["action"])
        require(key not in seen, "同源处理方式重复")
        seen.add(key)
        totals[str(line.pk)] = totals.get(str(line.pk), Decimal(0)) + row["quantity"]
        require(totals[str(line.pk)] <= demand_limits[line.pk], "分流任务数量超过本行需求")
        require(row["quantity"] + row["extraStockQuantity"] > 0, "分流数量必须大于零")
        require(
            row["action"] in ["purchase", "production", "outsource"]
            or row["extraStockQuantity"] == 0,
            "此处理方式不支持额外备库",
        )
        if row["action"] not in ["hold", "exception"]:
            chosen.add(str(line.pk))
            actions.setdefault(str(line.pk), set()).add(row['action'])
    incoming_sources = {
        disposition_source(lines[str(row["runLineId"])]) for row in data["items"]
    }
    current_sources = {disposition_source(line): key for key, line in lines.items()}
    for previous in previous_dispositions:
        if previous.action in ['hold', 'exception']:
            continue
        previous_source = disposition_source(previous.bom_run_line)
        if (
            effective.get(previous_source, {}).get('actions', {}).get(previous.action, previous.quantity) + previous.extra_stock_quantity > 0
            and previous_source not in incoming_sources
            and previous_source in current_sources
        ):
            chosen.add(current_sources[previous_source])
            actions.setdefault(current_sources[previous_source], set()).add(previous.action)
    for key in chosen:
        parent = lines[key].parent_line_id
        while parent:
            require(
                str(parent) not in chosen or actions.get(str(parent)) == {'production'}
                or lines[str(parent)].source_type == 'outsource' and actions.get(str(parent), set()) <= {'outsource', 'reserve', 'production'},
                "整件采购或整件库存使用不能同时执行 BOM 子项，以免重复计算"
            )
            parent = lines[str(parent)].parent_line_id
    incoming = {
        (disposition_source(lines[str(row["runLineId"])]), row["action"])
        for row in data["items"]
    }
    touched = {key for key, _ in incoming}
    # Legacy storage keys need not match the current stable BOM identity. Keep
    # them unchanged while their actual BOM position still exists.
    obsolete = {previous.source_key for previous in previous_dispositions
        if disposition_source(previous.bom_run_line) not in current_sources}
    touched.update(obsolete)
    changed = False
    # An arrival reservation fulfils the original purchase. It must not cancel or
    # rewrite an approved/ordered contract, even when attached to a newer BOM run.
    preserve_purchases = {disposition_source(lines[str(row['runLineId'])])
        for row in data['items'] if row.get('_preservePurchase')}
    preserve_outsources = {disposition_source(lines[str(row['runLineId'])])
        for row in data['items'] if row.get('_preserveOutsource')}
    preserve_reserves = {disposition_source(lines[str(row['runLineId'])])
        for row in data['items'] if row.get('_preserveReserve')}
    validate_effective_demand(run, lines, data['items'], demand_limits,
        preserve={(key, 'outsource') for key in preserve_outsources} | {(key, 'reserve') for key in preserve_reserves}
            | {(key, 'purchase') for key in preserve_purchases}, states=effective)
    from ..purchases.prepurchase_registration import RegistrationBatch, guard_disposition, register
    touched_dispositions = [row for row in previous_dispositions if row.source_key in touched]
    existing = {(row.source_key, row.action): row for row in touched_dispositions}
    batch = RegistrationBatch(ctx, touched_dispositions, registering=bool(pre_purchase))
    def save_registration(disposition, line):
        saved = register(ctx, disposition, line, pre_purchase[str(line.pk)], batch=batch,
            effective_demand=demand_limits[line.pk])
        if registered is not None:
            registered.append(saved)

    for previous in touched_dispositions:
        if previous.source_key in preserve_purchases and previous.action == 'purchase':
            continue
        if previous.source_key in preserve_outsources and previous.action == 'outsource':
            continue
        if previous.source_key in preserve_reserves and previous.action == 'reserve':
            continue
        if (
            previous.source_key,
            previous.action,
        ) not in incoming and previous.quantity + previous.extra_stock_quantity > 0:
            guard_disposition(previous, replacing=True, batch=batch)
            changed = True
            for execution in PurchaseOrder.objects.select_for_update(
                no_key=True
            ).filter(lines__disposition=previous):
                require(not execution.merge_sources.exists() and execution.lines.count() == 1,
                        "该物料属于多行或合并采购单，不能重新分流或删除，请在采购单中核对", code="MERGED_EXECUTION_LOCKED", status=409)
                require(
                    execution.status in ["draft", "returned", "cancelled"]
                    and not execution.ordered_at,
                    "已提交执行单不能改用其他分流",
                    code="EXECUTION_LOCKED",
                    status=409,
                )
                execution.status = "cancelled"
                touch(execution, ctx)
            for execution in previous.production_drafts.all():
                require(
                    execution.status in ["draft", "cancelled"]
                    and not execution.external_revision
                    and execution.progress_authority != "local",
                    "已执行生产单不能重新分流",
                    code="EXECUTION_LOCKED",
                    status=409,
                )
                execution.status = "cancelled"
                touch(execution, ctx)
            previous.reservations.update(status="released")
            previous.transfers.update(status="cancelled")
            previous.quantity, previous.extra_stock_quantity = Decimal(0), Decimal(0)
            touch(previous, ctx)
    for row in data['items']:
        if row.get('_stockAllocations'):
            previous = existing.get((disposition_source(lines[str(row['runLineId'])]), 'reserve'))
            if previous:
                previous.reservations.filter(status='planned').update(status='released')
    for row in data["items"]:
        line = lines[str(row["runLineId"])]
        origin = disposition_source(line)
        old = existing.get((origin, row["action"]))
        snapshot = (
            find_stock(row["sourceSnapshotId"])
            if row.get("sourceSnapshotId")
            else None
        )
        target_ledger_id = (
            row.get('sourceLedgerId') if row["action"] == "transfer" else None
        )
        if row['action'] == 'transfer':
            require(target_ledger_id and target_ledger_id != line.ledger_id, '调拨计划须明确不同于需求账套的来源账套')
        unchanged = (
            old
            and old.bom_run_line_id == line.pk
            and old.quantity == row["quantity"]
            and old.extra_stock_quantity == row["extraStockQuantity"]
            and old.note == row["note"]
            and old.target_ledger_id == target_ledger_id
        )
        if unchanged and row["action"] in ["reserve", "transfer"]:
            plan = (
                old.reservations.filter(status="planned").first()
                if row["action"] == "reserve"
                else old.transfers.filter(status="planned").first()
            )
            planned_snapshot_id = (
                getattr(plan, "warehouse_fact_id", None) or getattr(plan, "inventory_snapshot_id", None)
                if row["action"] == "reserve"
                else getattr(plan, "warehouse_fact_id", None) or getattr(plan, "source_snapshot_id", None)
            )
            unchanged = bool(plan and snapshot and planned_snapshot_id == snapshot.pk)
        if unchanged:
            if pre_purchase is not None and row['action'] in {'purchase', 'outsource'}:
                save_registration(old, line)
            continue
        if old and old.action == 'purchase':
            guard_disposition(old, batch=batch)
        changed = True
        disposition = old or MaterialDisposition(
            ledger_id=line.ledger_id,
            source_key=origin,
            action=row["action"],
            created_by_user_id=ctx.user_id,
        )
        (
            disposition.bom_run_line,
            disposition.quantity,
            disposition.extra_stock_quantity,
            disposition.target_ledger_id,
            disposition.note,
            disposition.confirmed_at,
        ) = (
            line,
            row["quantity"],
            row["extraStockQuantity"],
            target_ledger_id,
            row["note"],
            timezone.now(),
        )
        if old:
            touch(disposition, ctx)
        else:
            disposition.save()
        existing[origin, row["action"]] = disposition
        if pre_purchase is not None and row['action'] in {'purchase', 'outsource'}:
            save_registration(disposition, line)
            continue
        execution = update_execution(ctx, disposition, line, row.get('_stockAllocations', snapshot),
            purchase_groups=purchase_groups)
        if execution is not None:
            row['_purchaseLineId'] = str(execution.pk)
    if changed or not run.confirmed_at or data["note"] != run.confirmation_note:
        run.confirmed_at, run.confirmation_note = timezone.now(), data["note"]
        run.row_version += 1
        run.updated_by_user_id = ctx.user_id
        run.save(update_fields=['confirmed_at', 'confirmation_note', 'row_version', 'updated_by_user_id', 'updated_at'])
        log(ctx, run, "confirm_dispositions")
    return run
