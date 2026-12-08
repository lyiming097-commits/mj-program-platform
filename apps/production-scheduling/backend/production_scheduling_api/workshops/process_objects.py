"""Identify items that need process maintenance without narrowing the shared catalog."""
from django.db.models import Exists, OuterRef, Q

from ..assembly.models import AssemblyTarget
from ..bom.models import BomRunLine
from ..catalogs.models import Item
from ..production.models import ProductionLine
from ..tasks.models import SourceProduct
from .process_models import MaterialProcessRoute


def process_catalog_items():
    """Keep bought items only when an explicit route or manufacturing need exists.

    Item kind alone does not imply processing: bought finished products may be
    received directly. Existing routes, including disabled ones, stay reachable
    for maintenance; assembly identities must match both code and base unit.
    """
    needs_process = (
        Q(default_supply__in=('make', 'outsource'))
        | Exists(MaterialProcessRoute.objects.filter(item_id=OuterRef('pk')))
        | Exists(ProductionLine.objects.filter(item_id=OuterRef('pk')))
        | Exists(SourceProduct.objects.filter(item_id=OuterRef('pk'), supply__in=('make', 'outsource')))
        | Exists(BomRunLine.objects.filter(item_id=OuterRef('pk'), source_type__in=('make', 'outsource')))
        | Exists(AssemblyTarget.objects.filter(item_code=OuterRef('code'), unit=OuterRef('unit')).exclude(item_code=''))
    )
    return Item.objects.filter(enabled=True).annotate(process_eligible=needs_process)
