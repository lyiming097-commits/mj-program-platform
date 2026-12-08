"""Register a durable refresh in the same transaction as each local fact write."""
from django.db.models.signals import post_save, post_delete
from ..purchases.models import PurchaseOrder, PurchaseOrderLine, PurchaseAllocation, ArrivalFollowup, ReturnRequest
from ..warehouse.models import WarehouseFeedback
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..production.models import ProductionOrder, ProductionLine
from ..bom.models import BomRun, BomRunLine, MaterialDisposition
from ..catalogs.models import Item
from ..tasks.models import ProcurementTask
from .arrival_refresh import enqueue


def changed(sender, instance, raw=False, **kwargs):
    if raw:
        return
    tasks=set()
    if sender is Item:
        tasks.update(ProcurementTask.objects.filter(production_orders__lines__item=instance).values_list('pk',flat=True))
        tasks.update(BomRunLine.objects.filter(item=instance).values_list('run__task_product__task_id',flat=True))
    elif sender is WarehouseReservationOwner:
        tasks.add(instance.task_id)
    elif sender is ProductionOrder:
        tasks.add(instance.task_id)
    elif sender is ProductionLine:
        tasks.add(instance.order.task_id)
    elif sender is PurchaseAllocation:
        tasks.add(instance.task_id)
    elif sender in (BomRun,BomRunLine,MaterialDisposition):
        run=instance if sender is BomRun else (instance.run if sender is BomRunLine else instance.bom_run_line.run)
        tasks.add(run.task_product.task_id)
    else:
        if sender is PurchaseOrder:
            order=instance
        elif sender is PurchaseOrderLine:
            order=instance.order
        elif sender is WarehouseFeedback:
            if instance.production_line_id:tasks.add(instance.production_line.order.task_id)
            if instance.task_id:tasks.add(instance.task_id)
            if instance.task_product_id:tasks.add(instance.task_product.task_id)
            order=instance.order_line.order if instance.order_line_id else None
        else:
            order=instance.order_line.order
        if order:
            tasks.update(order.allocations.values_list('task_id',flat=True))
    for task_id in tasks:
        if task_id:enqueue(task_id)


def connect():
    for model in (PurchaseOrder,PurchaseOrderLine,PurchaseAllocation,ArrivalFollowup,ReturnRequest,
                  WarehouseFeedback,WarehouseReservationOwner,ProductionOrder,ProductionLine,BomRun,BomRunLine,MaterialDisposition,Item):
        post_save.connect(changed,sender=model,dispatch_uid='production-arrival-save-'+model.__name__)
        post_delete.connect(changed,sender=model,dispatch_uid='production-arrival-delete-'+model.__name__)
