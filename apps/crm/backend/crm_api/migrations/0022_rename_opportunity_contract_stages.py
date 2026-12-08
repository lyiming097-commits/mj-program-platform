from datetime import date
from decimal import Decimal

from django.db import migrations
from django.db.models import Count, Q, Sum


OLD_PENDING_STAGE = "合同待审"
OLD_SIGNED_STAGE = "合同签订"
NEW_PENDING_STAGE = "项目待审"
NEW_SIGNED_STAGE = "项目签订"
FAILED_STATUS = "失败/放弃"


def recompute_customer_opportunity_metrics(apps):
    customer_model = apps.get_model("crm_api", "CrmCustomer")
    opportunity_model = apps.get_model("crm_api", "CrmOpportunity")
    current_year = str(date.today().year)
    active_filter = ~Q(stage__in=["采购预公告池", "采购结果池", NEW_SIGNED_STAGE, FAILED_STATUS])
    signed_filter = Q(stage=NEW_SIGNED_STAGE) & ~Q(status=FAILED_STATUS)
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
    updates = []
    for customer in customer_model.objects.all().iterator(chunk_size=500):
        metrics = metrics_by_customer.get(str(customer.customer_id), {})
        customer.opportunity_count = metrics.get("opportunity_count") or 0
        customer.current_revenue = metrics.get("current_revenue") or Decimal("0")
        customer.historical_revenue = metrics.get("historical_revenue") or Decimal("0")
        customer.this_year_revenue = metrics.get("this_year_revenue") or Decimal("0")
        updates.append(customer)
        if len(updates) >= 500:
            customer_model.objects.bulk_update(
                updates,
                ["opportunity_count", "current_revenue", "historical_revenue", "this_year_revenue"],
            )
            updates = []
    if updates:
        customer_model.objects.bulk_update(
            updates,
            ["opportunity_count", "current_revenue", "historical_revenue", "this_year_revenue"],
        )


def rename_stages(apps, schema_editor):
    opportunity_model = apps.get_model("crm_api", "CrmOpportunity")
    opportunity_model.objects.filter(stage=OLD_PENDING_STAGE).update(stage=NEW_PENDING_STAGE)
    opportunity_model.objects.filter(stage=OLD_SIGNED_STAGE).update(stage=NEW_SIGNED_STAGE)
    recompute_customer_opportunity_metrics(apps)


def restore_stages(apps, schema_editor):
    opportunity_model = apps.get_model("crm_api", "CrmOpportunity")
    opportunity_model.objects.filter(stage=NEW_PENDING_STAGE).update(stage=OLD_PENDING_STAGE)
    opportunity_model.objects.filter(stage=NEW_SIGNED_STAGE).update(stage=OLD_SIGNED_STAGE)
    recompute_customer_opportunity_metrics(apps)


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0021_dealer_customer_fields"),
    ]

    operations = [
        migrations.RunPython(rename_stages, restore_stages),
    ]
