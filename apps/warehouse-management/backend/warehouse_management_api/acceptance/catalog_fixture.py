"""Synthetic source identities for existing DEBUG-only acceptance commands."""
from django.conf import settings
from django.utils import timezone
from ..application.errors import DomainError
from ..master_data.catalog_sync.models import CatalogMaterialBinding


def bind_fixture(material):
    if not settings.DEBUG:
        raise DomainError('验收物料仅允许 DEBUG 环境',code='LOCAL_ONLY')
    CatalogMaterialBinding.objects.get_or_create(material=material,defaults={
        'source_material_id':9_000_000_000_000_000_000+material.pk,
        'observed_revision':timezone.now(),'applied_revision':timezone.now(),
        'status':'ready' if material.status=='启用' else 'disabled','source_snapshot':{'fixture':True}})
