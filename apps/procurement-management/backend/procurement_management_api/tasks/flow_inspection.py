"""Assembly batch inspection is a local fact, distinct from warehouse posting."""
from django.utils import timezone

from ..shared.errors import require
from ..shared.services import check_version, touch
from ..workshops.models import ProductionReport, WorkshopTask
from .models import TaskNodeRecord
from ..shared.reading import read_rows


def product_inspections(product):
    rows = TaskNodeRecord.objects.filter(task=product.task, node_id="assembly",
        kind="assembly-inspection", result_object__productId=str(product.pk)).order_by("created_at")
    return [{**row.result_object, "id": str(row.pk)} for row in read_rows(product, "inspections", rows)]
