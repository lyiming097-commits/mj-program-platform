from datetime import date
from decimal import Decimal
import re

from django.db import migrations, models
from django.db.models import Count, Q, Sum


ACTIVE_STATUS = "进行中"
FAILED_STATUS = "失败/放弃"
VALID_STAGES = {
    "采购预公告池",
    "采购结果池",
    "在跟线索",
    "确认商机",
    "方案渗透",
    "标前准备",
    "挂网投标",
    "中标确认",
    "合同待审",
    "合同签订",
}
DEFAULT_STAGE = "在跟线索"
STAGE_CHANGE_RE = re.compile(r"【商机阶段】\s*(?P<before>.*?)\s*>\s*失败/放弃")


def _previous_stage_from_history(history_model, opportunity_id: str) -> str:
    histories = (
        history_model.objects
        .filter(module="opportunity", target_id=opportunity_id, summary__contains=FAILED_STATUS)
        .order_by("-created_at", "-id")
    )
    for history in histories.iterator(chunk_size=200):
        for line in str(history.summary or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            match = STAGE_CHANGE_RE.search(line)
            if not match:
                continue
            previous_stage = str(match.group("before") or "").strip()
            if previous_stage in VALID_STAGES:
                return previous_stage
    return DEFAULT_STAGE


def _recompute_customer_opportunity_metrics(apps, *, use_status: bool) -> None:
    customer_model = apps.get_model("crm_api", "CrmCustomer")
    opportunity_model = apps.get_model("crm_api", "CrmOpportunity")
    current_year = str(date.today().year)

    if use_status:
        active_filter = (
            ~Q(stage__in=["采购预公告池", "采购结果池", "合同签订"])
            & ~Q(status=FAILED_STATUS)
        )
        signed_filter = Q(stage="合同签订") & ~Q(status=FAILED_STATUS)
    else:
        active_filter = ~Q(stage__in=["采购预公告池", "采购结果池", "合同签订", FAILED_STATUS])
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


def split_failed_stage_to_status(apps, schema_editor):
    opportunity_model = apps.get_model("crm_api", "CrmOpportunity")
    history_model = apps.get_model("crm_api", "CrmHistoryLog")

    pending_updates = []
    for opportunity in opportunity_model.objects.filter(stage=FAILED_STATUS).iterator(chunk_size=500):
        opportunity.status = FAILED_STATUS
        opportunity.stage = _previous_stage_from_history(history_model, opportunity.opportunity_id)
        pending_updates.append(opportunity)
        if len(pending_updates) >= 500:
            opportunity_model.objects.bulk_update(pending_updates, ["stage", "status"])
            pending_updates = []

    if pending_updates:
        opportunity_model.objects.bulk_update(pending_updates, ["stage", "status"])

    opportunity_model.objects.filter(status="").update(status=ACTIVE_STATUS)
    _recompute_customer_opportunity_metrics(apps, use_status=True)


def merge_failed_status_back_to_stage(apps, schema_editor):
    opportunity_model = apps.get_model("crm_api", "CrmOpportunity")
    opportunity_model.objects.filter(status=FAILED_STATUS).update(stage=FAILED_STATUS)
    _recompute_customer_opportunity_metrics(apps, use_status=False)


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0010_rename_contract_review_stage"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmopportunity",
            name="status",
            field=models.CharField(blank=True, db_index=True, default=ACTIVE_STATUS, max_length=32),
        ),
        migrations.RunPython(split_failed_stage_to_status, merge_failed_status_back_to_stage),
    ]
