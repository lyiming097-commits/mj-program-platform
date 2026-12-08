"""Read-only inventory dimension and ledger integrity checks."""
from django.db.models import F, Q, Sum


def outbound_line_dimensions():
    """Sales pushes acquire stock dimensions at preparation, per line."""
    pushed_sale = Q(
        outbound_order__workflow_version__gte=2,
        outbound_order__outbound_type="销售出库",
        outbound_order__sales_delivery_push__isnull=False,
    )
    pending_stock = pushed_sale & Q(
        outbound_order__prepared=False,
        outbound_order__stock_posted=False,
        outbound_order__status__in=("待审核", "待出库"),
        balance__isnull=True, lot__isnull=True, location__isnull=True,
    )
    assigned_stock = (
        Q(balance__isnull=False, lot__isnull=False, location__isnull=False)
        & Q(material_id=F("balance__material_id"))
        & Q(lot_id=F("balance__lot_id"))
        & Q(location_id=F("balance__location_id"))
        & (pushed_sale | Q(outbound_order__warehouse_id=F("balance__warehouse_id")))
    )
    source = Q(sales_request_line__isnull=True) | (
        Q(sales_request_line__sales_request_id=F("outbound_order__sales_request_id"))
        & Q(sales_request_line__material_id=F("material_id"))
    )
    push_line = Q(outbound_order__sales_delivery_push__isnull=True) | (
        Q(sales_delivery_push_line__isnull=False)
        & Q(sales_delivery_push_line__delivery_push_id=F("outbound_order__sales_delivery_push_id"))
        & Q(sales_delivery_push_line__sales_request_line_id=F("sales_request_line_id"))
    )
    return (pending_stock | assigned_stock) & source & push_line


def relationship_errors(apps, alias="default"):
    checks = {
        "InventoryBalance": Q(lot__material_id=F("material_id")) & Q(location__warehouse_id=F("warehouse_id")),
        "InventoryLedgerEntry": Q(material_id=F("balance__material_id")) & Q(lot_id=F("balance__lot_id")) & Q(warehouse_id=F("balance__warehouse_id")) & Q(location_id=F("balance__location_id")),
        "InboundOrder": Q(default_location__isnull=True) | Q(default_location__warehouse_id=F("warehouse_id")),
        "InboundOrderLine": Q(material_id=F("lot__material_id")) & (Q(location__isnull=True) | Q(location__warehouse_id=F("inbound_order__warehouse_id"))) & (Q(purchase_order_line__isnull=True) | (Q(purchase_order_line__purchase_order_id=F("inbound_order__purchase_order_id")) & Q(purchase_order_line__material_id=F("material_id")))) & (Q(production_output_line__isnull=True) | (Q(production_output_line__production_task_id=F("inbound_order__production_task_id")) & Q(production_output_line__material_id=F("material_id")))),
        "OutboundOrder": Q(sales_approval__isnull=True) | Q(sales_approval__sales_request_id=F("sales_request_id")),
        "OutboundOrderLine": outbound_line_dimensions(),
        "ProductionRequisitionLine": Q(feeding_line__production_task_id=F("requisition__production_task_id")) & (Q(balance__isnull=True) | (Q(balance__warehouse_id=F("requisition__warehouse_id")) & Q(balance__material_id=F("feeding_line__material_id")))),
        "TransferOrderLine": Q(material_id=F("source_balance__material_id")) & Q(lot_id=F("source_balance__lot_id")) & Q(from_location_id=F("source_balance__location_id")) & Q(transfer_order__from_warehouse_id=F("source_balance__warehouse_id")) & Q(to_location__warehouse_id=F("transfer_order__to_warehouse_id")),
        "InventoryCountLine": Q(material_id=F("balance__material_id")) & Q(lot_id=F("balance__lot_id")) & Q(location_id=F("balance__location_id")) & Q(inventory_count__warehouse_id=F("balance__warehouse_id")),
        "InventoryAdjustmentLine": Q(material_id=F("balance__material_id")) & Q(lot_id=F("balance__lot_id")) & Q(warehouse_id=F("balance__warehouse_id")) & Q(location_id=F("balance__location_id")),
        "InitialStockImportRow": (Q(location__isnull=True) | Q(location__warehouse_id=F("import_job__warehouse_id"))) & (Q(lot__isnull=True) | Q(lot__material_id=F("material_id"))) & (Q(applied_balance__isnull=True) | (Q(applied_balance__warehouse_id=F("import_job__warehouse_id")) & Q(applied_balance__material_id=F("material_id")) & Q(applied_balance__lot_id=F("lot_id")) & Q(applied_balance__location_id=F("location_id")))),
    }
    errors = []
    for name, condition in checks.items():
        model = next(m for m in apps.get_models() if m._meta.app_label.startswith("warehouse_") and m.__name__ == name)
        # Older migrations call this check against their historical model registry.
        if name == 'TransferOrderLine' and any(field.name == 'to_material' for field in model._meta.fields):
            material = apps.get_model('warehouse_master_data', 'Material')
            if any(field.name == 'company' for field in material._meta.fields):
                condition &= Q(to_material__company_id=F('transfer_order__to_warehouse__company_id'))
                condition &= Q(to_material__unit=F('material__unit'))
            else:
                condition &= Q(to_material_id=F('material_id'))
            condition &= Q(to_lot__isnull=True) | Q(to_lot__material_id=F('to_material_id'))
            condition &= ~Q(transfer_order__company_id=F('transfer_order__to_warehouse__company_id')) | (Q(to_material_id=F('material_id')) & Q(to_lot_id=F('lot_id')))
        for ident in model.objects.using(alias).exclude(condition).values_list("pk", flat=True):
            errors.append(f"{name}#{ident}: 库存维度或来源关联不一致")
    return errors


def balance_errors(apps, alias="default"):
    model = apps.get_model("warehouse_inventory", "InventoryBalance")
    errors = []
    for row in model.objects.using(alias).annotate(q=Sum("inventory_ledger_entries_balance_id__quantity_delta"), locked=Sum("inventory_ledger_entries_balance_id__locked_quantity_delta")):
        if row.on_hand_quantity != (row.q or 0) or row.locked_quantity != (row.locked or 0):
            errors.append(f"InventoryBalance#{row.pk}: 余额与流水不一致")
    return errors
