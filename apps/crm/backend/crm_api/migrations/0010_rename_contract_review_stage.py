from datetime import date
from decimal import Decimal

from django.db import migrations
from django.db.models import Count, Q, Sum


def _recompute_customer_opportunity_metrics(apps):
    customer_model = apps.get_model("crm_api", "CrmCustomer")
    opportunity_model = apps.get_model("crm_api", "CrmOpportunity")
    current_year = str(date.today().year)
    excluded_active_stages = ["采购预公告池", "采购结果池", "合同签订", "失败/放弃"]

    active_filter = ~Q(stage__in=excluded_active_stages)
    signed_filter = Q(stage="合同签订")
    signed_this_year_filter = signed_filter & (
        Q(project_time__startswith=current_year)
        | (Q(project_time="") & Q(expected_close_date__startswith=current_year))
    )
    metrics_by_customer = {
        str(row["customer_id"]): row
        for row in (
            opportunity_model.objects
            .filter(deleted_at__isnull=True)
            .values("customer_id")
            .annotate(
                opportunity_count=Count("opportunity_id", filter=active_filter),
                current_revenue=Sum("our_amount", filter=active_filter),
                historical_revenue=Sum("our_amount", filter=signed_filter),
                this_year_revenue=Sum("our_amount", filter=signed_this_year_filter),
            )
        )
    }

    pending_updates = []
    for customer in customer_model.objects.all().iterator(chunk_size=500):
        metrics = metrics_by_customer.get(str(customer.customer_id), {})
        customer.opportunity_count = metrics.get("opportunity_count") or 0
        customer.current_revenue = metrics.get("current_revenue") or Decimal("0")
        customer.historical_revenue = metrics.get("historical_revenue") or Decimal("0")
        customer.this_year_revenue = metrics.get("this_year_revenue") or Decimal("0")
        pending_updates.append(customer)
        if len(pending_updates) >= 500:
            customer_model.objects.bulk_update(
                pending_updates,
                ["opportunity_count", "current_revenue", "historical_revenue", "this_year_revenue"],
            )
            pending_updates = []

    if pending_updates:
        customer_model.objects.bulk_update(
            pending_updates,
            ["opportunity_count", "current_revenue", "historical_revenue", "this_year_revenue"],
        )


def rename_existing_contract_stage(apps, schema_editor):
    opportunity_model = apps.get_model("crm_api", "CrmOpportunity")
    opportunity_model.objects.filter(stage="合同签订").update(stage="合同待审")
    _recompute_customer_opportunity_metrics(apps)


def restore_existing_contract_stage(apps, schema_editor):
    opportunity_model = apps.get_model("crm_api", "CrmOpportunity")
    opportunity_model.objects.filter(stage="合同待审").update(stage="合同签订")
    _recompute_customer_opportunity_metrics(apps)


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0009_remove_customer_type_and_school_fields"),
    ]

    operations = [
        migrations.RunPython(rename_existing_contract_stage, restore_existing_contract_stage),
    ]
