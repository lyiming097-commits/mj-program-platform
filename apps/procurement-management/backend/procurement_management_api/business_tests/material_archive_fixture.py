"""Explicit material-source identities for isolated supplier-maintenance tests."""

from django.db.models import Max
from django.utils import timezone

from ..catalogs.models import Item
from ..material_sync.models import MaterialSyncBinding


def bind_material(item):
    next_id = (MaterialSyncBinding.objects.aggregate(last=Max("source_material_id"))["last"] or 0) + 1
    now = timezone.now()
    return MaterialSyncBinding.objects.get_or_create(item=item, defaults={
        "source_material_id": next_id, "observed_revision": now, "applied_revision": now,
        "status": "ready", "source_snapshot": {"id": next_id, "materialCode": item.code,
            "materialName": item.name, "unit": item.unit},
    })[0]


class MaterialArchiveFixtureMixin:
    def setUp(self):
        super().setUp()
        bind_material(self.item)

    def archive_item(self, **values):
        item = Item.objects.create(**values)
        bind_material(item)
        return item
