"""Audit historical dimensions and current company ownership without changing data."""
from django.db import models
from django.db.models import F, Q
from .checks import balance_errors, relationship_errors as historical_errors
from .scope import company_path


def relationship_errors(apps, alias="default"):
    errors = historical_errors(apps, alias)
    for model in (m for m in apps.get_models() if m._meta.app_label.startswith("warehouse_") and m._meta.app_label != "warehouse_management_api"):
        path = company_path(model)
        if not path or model._meta.model_name == "warehousecompany":
            continue
        for field in model._meta.fields:
            if not isinstance(field, models.ForeignKey) or field.name == "company":
                continue
            target = company_path(field.related_model)
            if not target:
                continue
            kind = model._meta.model_name
            if kind == 'transferorder' and field.name == 'to_warehouse':
                continue  # The destination is the second explicit ownership boundary.
            expected = path
            if kind == 'transferorderline' and field.name in ('to_material', 'to_lot', 'to_location'):
                expected = 'transfer_order__to_warehouse__company_id'
            valid = Q(**{f"{field.name}__isnull": True}) | Q(**{f"{field.name}__{target}": F(expected)})
            if kind == 'inventoryledgerentry' and field.name == 'transfer_order_line':
                valid = Q(transfer_order_line__isnull=True) | (
                    Q(movement_type='transfer_out', transfer_order_line__transfer_order__company_id=F(path)) |
                    Q(movement_type='transfer_in', transfer_order_line__transfer_order__to_warehouse__company_id=F(path)))
            for ident in model.objects.using(alias).exclude(valid).values_list("pk", flat=True):
                errors.append(f"{model.__name__}#{ident}: {field.name} 公司归属不一致")
    return errors
