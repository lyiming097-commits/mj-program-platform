from decimal import Decimal

from django.db import migrations
from django.db.models import F, Value


def normalize_amounts_to_yuan(apps, schema_editor):
    announcement = apps.get_model("procurement_intelligence_api", "ProcurementAnnouncement")
    divisor = Value(Decimal("100"))
    announcement.objects.filter(budget_amount__isnull=False).update(
        budget_amount=F("budget_amount") / divisor,
    )
    announcement.objects.filter(bid_amount__isnull=False).update(
        bid_amount=F("bid_amount") / divisor,
    )


def restore_amounts_to_cents(apps, schema_editor):
    announcement = apps.get_model("procurement_intelligence_api", "ProcurementAnnouncement")
    multiplier = Value(Decimal("100"))
    announcement.objects.filter(budget_amount__isnull=False).update(
        budget_amount=F("budget_amount") * multiplier,
    )
    announcement.objects.filter(bid_amount__isnull=False).update(
        bid_amount=F("bid_amount") * multiplier,
    )


class Migration(migrations.Migration):
    dependencies = [
        ("procurement_intelligence_api", "0005_procurementannouncement"),
    ]

    operations = [
        migrations.RunPython(normalize_amounts_to_yuan, restore_amounts_to_cents),
    ]
