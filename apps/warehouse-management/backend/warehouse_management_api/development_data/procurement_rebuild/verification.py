from django.apps import apps
from django.core.management.base import CommandError
from ...companies.integrity import balance_errors, relationship_errors
from ...master_data.models import Material
from ...integrations.procurement.models import (
    ProcurementMaterialBinding,
    ProcurementSourceBinding,
    ProcurementOutbox,
)
from .common import scope
from .quantities import reconcile


def verify(data):
    company, warehouse, location, connection, actor = scope(data)
    errors = relationship_errors(apps) + balance_errors(apps)
    bound = set(
        ProcurementMaterialBinding.objects.filter(connection=connection).values_list(
            "material_id", flat=True
        )
    )
    if set(Material.objects.values_list("pk", flat=True)) - bound:
        errors.append("仓储物料存在未关联采购物料")
    if (
        ProcurementSourceBinding.objects.filter(connection=connection)
        .exclude(status="ready")
        .exists()
    ):
        errors.append("采购来源被阻断")
    if (
        ProcurementOutbox.objects.filter(connection=connection)
        .exclude(status__in=["sent", "exported"])
        .exists()
    ):
        errors.append("仓储回执尚未成功发送")
    quantity_errors, rows = reconcile(data)
    errors.extend(quantity_errors)
    if errors:
        raise CommandError("；".join(errors))
    return {
        "materials": len(bound),
        "balanceErrors": 0,
        "relationshipErrors": 0,
        "quantities": rows,
    }
