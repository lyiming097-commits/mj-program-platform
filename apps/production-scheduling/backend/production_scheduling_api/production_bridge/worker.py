"""Expose durable warehouse delivery failures while awaiting authoritative facts."""
from .models import ProductionBridgeDelivery
from ..workshops.models import WarehouseCollaboration


def reconcile_requests():
    deliveries=ProductionBridgeDelivery.objects.filter(action='warehouse-command').order_by('-created_at')[:100]
    for delivery in deliveries:
        rows=WarehouseCollaboration.objects.filter(task_id=delivery.payload['taskId'])
        if delivery.status!='sent':rows.update(sync_error=delivery.error)
        else:
            for row in rows:
                if not row.warehouse_snapshot.get('facts'):
                    row.status=delivery.result.get('status','pending_send')
                    row.sync_error=delivery.error
                    row.warehouse_snapshot={**row.warehouse_snapshot,'commandResult':delivery.result}
                    row.save()
