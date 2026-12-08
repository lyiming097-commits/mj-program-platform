"""Initialize warehouse-owned materials from the explicit procurement/API manifest."""

from django.core.management.base import CommandError
from django.db import transaction
from ...integrations.procurement.importer import _material
from ...integrations.procurement.client import ProcurementClient
from ...master_data.models import MaterialCompanyProfile
from .common import scope


def preflight(data):
    company, warehouse, location, connection, actor = scope(data)
    ledgers = ProcurementClient().ledgers()
    if not any(row["id"] == data["ledgerId"] and row["enabled"] for row in ledgers):
        raise CommandError("采购账套不在正式目录")
    return {
        "companyId": str(company.pk),
        "warehouseId": str(warehouse.pk),
        "locationId": str(location.pk),
        "connectionId": str(connection.pk),
        "actorId": actor.user_id,
    }


@transaction.atomic
def prepare(data):
    company, warehouse, location, connection, actor = scope(data)
    from django.conf import settings
    from ...application.errors import DomainError
    if not settings.DEBUG:
        raise DomainError("开发资料仅支持 DEBUG 环境", code="LOCAL_ONLY")
    from ...master_data.models import Material
    from ...acceptance.catalog_fixture import bind_fixture
    result = []
    for item in data["items"]:
        fixture, _ = Material.objects.get_or_create(code=item["code"], defaults={
            "name":item["name"], "unit":item["unit"], "specification":item["specification"]})
        bind_fixture(fixture)
        material = _material(
            connection,
            {
                "itemId": item["id"],
                "code": item["code"],
                "unit": item["unit"],
                "name": item["name"],
                "specification": item["specification"],
            },
        )
        MaterialCompanyProfile.objects.get_or_create(
            company=company,
            material=material,
            defaults={"default_warehouse": warehouse},
        )
        result.append(
            {
                "materialId": str(material.pk),
                "itemId": item["id"],
                "code": material.code,
                "unit": material.unit,
            }
        )
    return {"materials": result}
