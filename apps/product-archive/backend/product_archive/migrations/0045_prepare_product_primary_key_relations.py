from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0044_require_all_commodity_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="productarchivestandardbom",
            name="product_record",
            field=models.OneToOneField(
                blank=True,
                db_column="product_record_id",
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="product_archive.productarchiveproduct",
            ),
        ),
        migrations.AddField(
            model_name="productarchiveproductbommaterial",
            name="product_record",
            field=models.ForeignKey(
                blank=True,
                db_column="product_record_id",
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="product_archive.productarchiveproduct",
            ),
        ),
        migrations.AddField(
            model_name="productarchiveproductbomcombination",
            name="product_record",
            field=models.ForeignKey(
                blank=True,
                db_column="product_record_id",
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="product_archive.productarchiveproduct",
            ),
        ),
        migrations.AddField(
            model_name="productarchiveproductparameter",
            name="product_record",
            field=models.ForeignKey(
                blank=True,
                db_column="product_record_id",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="product_archive.productarchiveproduct",
            ),
        ),
        migrations.AddField(
            model_name="productarchivecertificateproduct",
            name="product_record",
            field=models.ForeignKey(
                blank=True,
                db_column="product_record_id",
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="product_archive.productarchiveproduct",
            ),
        ),
        migrations.AddField(
            model_name="productarchivecertificate",
            name="owner_product_pk",
            field=models.BigIntegerField(blank=True, null=True),
        ),
    ]
