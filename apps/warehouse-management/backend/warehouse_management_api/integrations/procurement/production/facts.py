from ....operations.models import InboundOrderLine
from ..outbox import enqueue
from ..read_api.projections import receipt_payload
from .importer import common
from .models import ProcurementProductionBinding


def queue_for_receipt(doc):
    if not doc.production_task_id:
        return
    binding = ProcurementProductionBinding.objects.select_related('connection').filter(production_task_id=doc.production_task_id).first()
    if binding:
        queue(binding)


def queue(binding, *, for_delivery=True):
    rows = list(InboundOrderLine.objects.filter(production_output_line__production_task_id=binding.production_task_id).select_related('inbound_order'))
    return enqueue(binding.connection, 'production_fact', str(binding.task_id),
        {**common(binding), **receipt_payload(rows, inspection=False)}, for_delivery=for_delivery)
