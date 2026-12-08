import copy

import django.db.models.deletion
from django.db import migrations, models
from django.db.migrations.exceptions import IrreversibleError


def backfill_shipment_parties(apps, schema_editor):
    shipment_model = apps.get_model("production_order_new_api", "SalesShipmentRecord")
    queryset = shipment_model.objects.select_related("order").filter(order__isnull=False)
    for shipment in queryset.iterator():
        order = shipment.order
        customer_source = (
            copy.deepcopy(order.crm_customer_snapshot)
            if isinstance(order.crm_customer_snapshot, dict)
            else {}
        )
        customer_business = customer_source.get("businessInfo")
        if isinstance(customer_business, dict):
            customer_source = copy.deepcopy(customer_business)
        company_source = (
            copy.deepcopy(order.crm_company_entity_snapshot)
            if isinstance(order.crm_company_entity_snapshot, dict)
            else {}
        )
        customer_id = str(order.crm_customer_id or "").strip()[:128]
        customer_name = str(order.customer_name or "").strip()[:255]
        company_id = str(order.crm_company_entity_id or "").strip()[:128]
        company_name = str(order.seller_name or "").strip()[:255]
        owner_user_id = str(order.owner_user_id or shipment.created_by_id or "").strip()[:64]
        owner_name = str(order.owner_name or shipment.created_by_name or owner_user_id).strip()[:128]
        if customer_id:
            customer_source.setdefault("id", customer_id)
        if customer_name:
            customer_source.setdefault("shortName", customer_name)
        if company_id:
            company_source.setdefault("id", company_id)
        if company_name:
            company_source.setdefault("companyName", company_name)
        shipment_model.objects.filter(pk=shipment.pk).update(
            owner_user_id=owner_user_id,
            owner_name=owner_name,
            crm_customer_id=customer_id,
            crm_customer_snapshot=customer_source,
            customer_name=customer_name,
            crm_company_entity_id=company_id,
            crm_company_entity_snapshot=company_source,
            company_name=company_name,
        )


def guard_contractless_shipments_before_reverse(apps, schema_editor):
    shipment_model = apps.get_model("production_order_new_api", "SalesShipmentRecord")
    if shipment_model.objects.filter(order__isnull=True).exists():
        raise IrreversibleError(
            "Cannot reverse shipment party storage while contractless shipments exist. "
            "Export, remove, or bind those records before rolling back."
        )


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0040_remove_order_customer_name_snapshots"),
    ]

    operations = [
        migrations.AlterField(
            model_name="salesshipmentrecord",
            name="order",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="shipments",
                to="production_order_new_api.salesorderrecord",
            ),
        ),
        migrations.AddField(
            model_name="salesshipmentrecord",
            name="owner_user_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="salesshipmentrecord",
            name="owner_name",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="salesshipmentrecord",
            name="crm_customer_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="salesshipmentrecord",
            name="crm_customer_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="salesshipmentrecord",
            name="customer_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="salesshipmentrecord",
            name="crm_company_entity_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="salesshipmentrecord",
            name="crm_company_entity_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="salesshipmentrecord",
            name="company_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.RunPython(
            backfill_shipment_parties,
            reverse_code=guard_contractless_shipments_before_reverse,
        ),
        migrations.AddIndex(
            model_name="salesshipmentrecord",
            index=models.Index(
                fields=["crm_customer_id", "status"],
                name="idx_sales_ship_customer",
            ),
        ),
        migrations.AddIndex(
            model_name="salesshipmentrecord",
            index=models.Index(
                fields=["crm_company_entity_id"],
                name="idx_sales_ship_company",
            ),
        ),
    ]
