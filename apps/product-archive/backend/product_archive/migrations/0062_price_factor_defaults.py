from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0061_bom_price_change_note"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductArchivePriceFactorDefault",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("key", models.CharField(default="default", max_length=64, unique=True)),
                ("a0_factor", models.DecimalField(decimal_places=2, default=Decimal("0.60"), max_digits=8)),
                ("a1_factor", models.DecimalField(decimal_places=2, default=Decimal("0.90"), max_digits=8)),
                ("salesperson_factor", models.DecimalField(decimal_places=2, default=Decimal("1.00"), max_digits=8)),
                ("dealer_factor", models.DecimalField(decimal_places=2, default=Decimal("0.70"), max_digits=8)),
                ("budget_factor", models.DecimalField(decimal_places=2, default=Decimal("1.00"), max_digits=8)),
                ("market_factor", models.DecimalField(decimal_places=2, default=Decimal("0.70"), max_digits=8)),
                ("updated_by", models.CharField(blank=True, max_length=128)),
            ],
            options={
                "db_table": "product_archive_price_factor_default",
                "constraints": [
                    models.CheckConstraint(
                        condition=(
                            models.Q(a0_factor__gt=0, a0_factor__lte=100)
                            & models.Q(a1_factor__gt=0, a1_factor__lte=100)
                            & models.Q(salesperson_factor__gt=0, salesperson_factor__lte=100)
                            & models.Q(dealer_factor__gt=0, dealer_factor__lte=100)
                            & models.Q(budget_factor__gt=0, budget_factor__lte=100)
                            & models.Q(market_factor__gt=0, market_factor__lte=100)
                        ),
                        name="ck_pa_price_factor_defaults_range",
                    ),
                ],
            },
        ),
    ]
