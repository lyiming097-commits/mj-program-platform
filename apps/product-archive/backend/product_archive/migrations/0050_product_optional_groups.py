from decimal import Decimal, InvalidOperation

from django.db import migrations, models
import django.db.models.deletion


def _text(value):
    return str(value or "").strip()


def _legacy_product_id(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, dict):
        value = (
            value.get("productId")
            or value.get("optionProductId")
            or value.get("product_id")
            or value.get("id")
        )
    raw = _text(value)
    if not raw or not raw.isdigit() or int(raw) <= 0:
        return None
    return int(raw)


def _quantity(value):
    raw = _text(value) or "1"
    try:
        result = Decimal(raw)
    except (InvalidOperation, ValueError):
        return Decimal("1")
    if not result.is_finite() or result <= 0 or result > Decimal("99999999"):
        return Decimal("1")
    if result.as_tuple().exponent < -4:
        result = result.quantize(Decimal("0.0001"))
    return result.quantize(Decimal("0.0001"))


def migrate_legacy_optional_products(apps, schema_editor):
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    OptionalGroup = apps.get_model("product_archive", "ProductArchiveProductOptionalGroup")
    OptionalItem = apps.get_model("product_archive", "ProductArchiveProductOptionalItem")

    valid_product_ids = set(Product.objects.filter(deleted_at__isnull=True).values_list("pk", flat=True))
    for product in Product.objects.all().order_by("pk").iterator():
        payload = product.payload if isinstance(product.payload, dict) else {}
        if "optionalProductIds" not in payload and "optionalProducts" not in payload:
            continue
        if OptionalGroup.objects.filter(product_id=product.pk).exists():
            continue

        raw_options = payload.get("optionalProductIds")
        if not isinstance(raw_options, list):
            raw_options = payload.get("optionalProducts")
        if not isinstance(raw_options, list):
            continue

        option_ids = []
        option_quantities = {}
        legacy_rows = payload.get("optionalProducts")
        legacy_quantities = {}
        for raw_row in legacy_rows if isinstance(legacy_rows, list) else []:
            row_id = _legacy_product_id(raw_row)
            if row_id is None or row_id in legacy_quantities:
                continue
            legacy_quantities[row_id] = _quantity(
                raw_row.get("quantity") if isinstance(raw_row, dict) else None,
            )
        for raw_option in raw_options:
            option_id = _legacy_product_id(raw_option)
            if option_id is None or option_id == product.pk or option_id not in valid_product_ids:
                continue
            if option_id in option_ids:
                continue
            option_ids.append(option_id)
            if isinstance(raw_option, dict):
                option_quantities[option_id] = _quantity(raw_option.get("quantity"))
            else:
                option_quantities[option_id] = legacy_quantities.get(option_id, Decimal("1"))

        next_payload = dict(payload)
        next_payload["optionalProductIds"] = option_ids
        next_payload.pop("optionalProducts", None)
        if next_payload != payload:
            product.payload = next_payload
            product.save(update_fields=["payload", "updated_at"])

        if not option_ids:
            continue
        group = OptionalGroup.objects.create(
            product_id=product.pk,
            name="选配件",
            selection_type="multiple",
            required=False,
            sort_order=0,
        )
        OptionalItem.objects.bulk_create([
            OptionalItem(
                group_id=group.pk,
                option_product_id=option_id,
                quantity=option_quantities.get(option_id, Decimal("1")),
                sort_order=index,
            )
            for index, option_id in enumerate(option_ids)
        ])


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0049_bom_confirmation_fields"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductArchiveProductOptionalGroup",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(max_length=128)),
                (
                    "selection_type",
                    models.CharField(
                        choices=[("single", "单选"), ("multiple", "多选")],
                        default="multiple",
                        max_length=16,
                    ),
                ),
                ("required", models.BooleanField(default=False)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                (
                    "product",
                    models.ForeignKey(
                        db_column="product_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="optional_groups",
                        to="product_archive.productarchiveproduct",
                    ),
                ),
            ],
            options={
                "db_table": "product_archive_product_optional_group",
                "ordering": ["sort_order", "id"],
                "indexes": [
                    models.Index(
                        fields=["product", "sort_order"],
                        name="idx_pa_product_optional_groups",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="ProductArchiveProductOptionalItem",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "quantity",
                    models.DecimalField(decimal_places=4, default=1, max_digits=16),
                ),
                ("sort_order", models.PositiveIntegerField(default=0)),
                (
                    "group",
                    models.ForeignKey(
                        db_column="group_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="items",
                        to="product_archive.productarchiveproductoptionalgroup",
                    ),
                ),
                (
                    "option_product",
                    models.ForeignKey(
                        db_column="option_product_id",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="optional_group_items",
                        to="product_archive.productarchiveproduct",
                    ),
                ),
            ],
            options={
                "db_table": "product_archive_product_optional_item",
                "ordering": ["sort_order", "id"],
                "indexes": [
                    models.Index(
                        fields=["group", "sort_order"],
                        name="idx_pa_optional_group_items",
                    ),
                    models.Index(
                        fields=["option_product"],
                        name="idx_pa_optional_item_product",
                    ),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="productarchiveproductoptionalgroup",
            constraint=models.UniqueConstraint(
                fields=("product", "name"),
                name="uq_pa_product_optional_group_name",
            ),
        ),
        migrations.AddConstraint(
            model_name="productarchiveproductoptionalitem",
            constraint=models.UniqueConstraint(
                fields=("group", "option_product"),
                name="uq_pa_optional_group_product",
            ),
        ),
        migrations.AddConstraint(
            model_name="productarchiveproductoptionalitem",
            constraint=models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="ck_pa_optional_item_quantity_positive",
            ),
        ),
        migrations.RunPython(migrate_legacy_optional_products, migrations.RunPython.noop),
    ]
