"""Build real procurement/production records using the normal domain commands."""
from datetime import timedelta
from decimal import Decimal, ROUND_UP

from django.utils import timezone

from ...bom.services import calculate
from ...purchases import services as purchases
from ...purchases.models import PurchaseOrder
from ...purchases.serializers import PurchaseUpdate
from ...production.models import ProductionOrder
from ...shared.imports import import_snapshots
from ...tasks.flow_inputs import PreparationInput, TechnicalInput
from ...warehouse.models import WarehouseFeedback
from ...tasks.flow_timing_events import sync_warehouse
from ...workshops import execution as workshop_execution
from ...workshops.models import WorkshopResource, WorkshopTask
from ..process_execution import issue
from .common import DATASET, NOTE, flow, validated


def prepare_bom(task, catalog, ctxs):
    buyer = ctxs["purchaser"]
    product = task.products.get()
    task.refresh_from_db()
    run = calculate(buyer, {"taskProductId": product.pk, "expectedVersion": task.row_version})
    lines = list(run.lines.all())
    parent_ids = {line.parent_line_id for line in lines}
    leaves = [line for line in lines if line.pk not in parent_ids]
    for action, types in [("parts", {"buy"}), ("production", {"make"})]:
        inventory = {}
        if action == 'parts':
            from ...tasks.parts_planning import preview
            task.refresh_from_db()
            latest = preview(buyer, {'taskProductId': product.pk, 'expectedVersion': task.row_version,
                'splitKey': '', 'planningQuantity': product.quantity})
            from ...bom.models import BomRun
            run = BomRun.objects.get(pk=latest['id'])
            leaves = [line for line in run.lines.all() if not run.lines.filter(parent_line=line).exists()]
            inventory = {'inventorySignature': latest['inventory']['signature']}
        rows = []
        for line in leaves:
            if line.source_type not in types:
                continue
            # Keep every contract payable even for fractional sheet consumption.
            price = max(Decimal("1"), (Decimal("10") / line.quantity).quantize(Decimal(".0001"), rounding=ROUND_UP))
            rows.append({"runLineId": str(line.pk), "action": "purchase" if action == "parts" else "production",
                "quantity": str(line.quantity), "note": NOTE, "supplierProfileId": str(catalog["profile"].pk),
                "unitPrice": str(price), "requiredDate": catalog["due"].isoformat()})
        if rows:
            run.refresh_from_db()
            flow(buyer, task, "preparation", PreparationInput, productId=str(product.pk), action=action,
                quantity=str(product.quantity), registeredDate=timezone.localdate().isoformat(),
                handlerUserId=buyer.user_id, note=NOTE, runId=str(run.pk), runVersion=run.row_version,
                requiredDate=catalog["due"].isoformat(), items=rows, **inventory)
    for field in ("drawing", "bom"):
        flow(buyer, task, "technical", TechnicalInput, productId=str(product.pk), field=field, value=True)
    return run


def order_purchases(task, ctxs, *, progress=None):
    buyer, manager = ctxs["purchaser"], ctxs["manager"]
    orders = list(PurchaseOrder.objects.filter(allocations__task=task).distinct())
    for index, order in enumerate(orders, 1):
        line = order.lines.get()
        order = purchases.save_purchase(buyer, validated(PurchaseUpdate, {
            "expectedVersion": order.row_version, "ledgerId": str(order.ledger_id), "kind": order.kind,
            "purpose": order.purpose, "supplierProfileId": str(order.supplier_profile_id),
            "buyerUserId": buyer.user_id, "approverUserId": manager.user_id,
            "requiredDate": order.required_date.isoformat(), "note": NOTE,
            "lines": [{"id": str(line.pk), "itemId": str(line.item_id), "itemName": line.item_name,
                       "unit": line.unit, "quantity": str(line.quantity), "unitPrice": str(line.unit_price)}],
        }), order.pk)
        order = purchases.generate_contract(buyer, order.pk, {"expectedVersion": order.row_version})
        order = purchases.submit(buyer, order.pk, {"expectedVersion": order.row_version, "contractId": order.generated_contract_id})
        order = purchases.review(manager, order.pk, {"expectedVersion": order.row_version,
            "contractId": order.generated_contract_id, "decision": "approve", "note": NOTE})
        purchases.place_order(buyer, order.pk, {"expectedVersion": order.row_version, "contractId": order.generated_contract_id})
        if progress and (index % 10 == 0 or index == len(orders)):
            progress(f"采购合同已审批下单：{index}/{len(orders)}")
        # Do not publish simulated orders into a warehouse's real source pool.


def receipt(ctx, *, line=None, product=None, kind="purchase_receipt", revision=1, quantity=None):
    """Developer facts have their own source; never impersonate warehouse-management."""
    target = line or product
    qty = quantity if quantity is not None else target.quantity
    payload = {"ledgerId": str(target.ledger_id), "kind": kind, "sourceApp": DATASET,
        "externalId": f"DEV-{kind}-{target.pk}", "receivedQuantity": str(qty),
        "inspectedQuantity": str(qty), "qualifiedQuantity": str(qty), "abnormalQuantity": "0",
        "status": "completed" if qty >= target.quantity else "partial", "asOf": timezone.now().isoformat()}
    if product and kind == "finished_issue":
        payload["taskId"] = str(product.task_id)
        import_snapshots(ctx, [{"kind": "warehouse", "key": "task:" + str(product.task_id),
                               "revision": revision, "payload": payload}], apply=True)
    elif line:
        payload["orderLineId"] = str(line.pk)
        import_snapshots(ctx, [{"kind": "warehouse", "key": str(line.pk), "revision": revision, "payload": payload}], apply=True)
    else:
        # The legacy importer has no finished_receipt per-product envelope. This
        # fixture-only writer uses the same model constraints and timing event.
        fact = WarehouseFeedback.objects.create(ledger_id=product.ledger_id, task_product=product,
            kind=kind, source_app=DATASET, external_id=payload["externalId"], source_revision=revision,
            received_quantity=qty, inspected_quantity=qty, qualified_quantity=qty, abnormal_quantity=0,
            status=payload["status"], as_of=timezone.now(),
            source_snapshot={**payload, "simulated": True, "developmentDataset": DATASET,
                "documentNumber": payload["externalId"], "postedQuantity": str(qty), "note": NOTE},
            created_by_user_id=DATASET)
        sync_warehouse(ctx, fact)


def prepare_resources(ledger, ctx):
    from django.core.management.base import CommandError
    raise CommandError("采购已停止初始化生产资源；请使用生产排程及任务单下发链路")




def produce(task, ctxs, *, finish):
    buyer, worker = ctxs["purchaser"], ctxs["production"]
    for order in ProductionOrder.objects.filter(task=task):
        issue(buyer, order, {"expectedVersion": order.row_version, "workshops": ["wood"]})
        workshop = WorkshopTask.objects.get(production_line__order=order)
        if finish:
            workshop_execution.report(worker, workshop, {"expectedVersion": workshop.row_version,
                "operationIndex": 0, "quantity": workshop.quantity, "workerUserId": worker.user_id,
                "wageMode": "", "hours": Decimal(0), "rate": Decimal(0), "note": NOTE})
            workshop.refresh_from_db()
            workshop_execution.handoff(worker, workshop, {"expectedVersion": workshop.row_version,
                "decision": "accept", "recipientUserId": buyer.user_id, "reworkFrom": 0, "note": NOTE})
