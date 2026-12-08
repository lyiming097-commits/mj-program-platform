from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0046_migrate_product_primary_key_relations"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="productarchiveproductbommaterial",
            name="uq_product_bom_material_binding",
        ),
        migrations.RemoveConstraint(
            model_name="productarchiveproductparameter",
            name="uq_product_parameter_source_product",
        ),
        migrations.RemoveConstraint(
            model_name="productarchivecertificateproduct",
            name="uq_certificate_product_binding",
        ),
        migrations.RemoveIndex(
            model_name="productarchiveproductbommaterial",
            name="idx_pa_product_bom_order",
        ),
        migrations.RemoveIndex(
            model_name="productarchiveproductbomcombination",
            name="idx_pa_bom_combo_product_order",
        ),
        migrations.RemoveIndex(
            model_name="productarchiveproductbomcombination",
            name="idx_pa_bom_combo_group_order",
        ),
        migrations.RemoveField(model_name="productarchivestandardbom", name="product"),
        migrations.RemoveField(model_name="productarchiveproductbommaterial", name="product"),
        migrations.RemoveField(model_name="productarchiveproductbomcombination", name="product"),
        migrations.RemoveField(model_name="productarchiveproductparameter", name="product"),
        migrations.RemoveField(model_name="productarchivecertificateproduct", name="product"),
        migrations.RemoveField(model_name="productarchivecertificate", name="owner_product_id"),
        migrations.RemoveField(model_name="productarchiveproduct", name="code"),
        migrations.RenameField(
            model_name="productarchivestandardbom",
            old_name="product_record",
            new_name="product",
        ),
        migrations.RenameField(
            model_name="productarchiveproductbommaterial",
            old_name="product_record",
            new_name="product",
        ),
        migrations.RenameField(
            model_name="productarchiveproductbomcombination",
            old_name="product_record",
            new_name="product",
        ),
        migrations.RenameField(
            model_name="productarchiveproductparameter",
            old_name="product_record",
            new_name="product",
        ),
        migrations.RenameField(
            model_name="productarchivecertificateproduct",
            old_name="product_record",
            new_name="product",
        ),
        migrations.RenameField(
            model_name="productarchivecertificate",
            old_name="owner_product_pk",
            new_name="owner_product_id",
        ),
        migrations.AlterField(
            model_name="productarchivestandardbom",
            name="product",
            field=models.OneToOneField(
                db_column="product_id",
                on_delete=django.db.models.deletion.CASCADE,
                related_name="standard_bom",
                to="product_archive.productarchiveproduct",
            ),
        ),
        migrations.AlterField(
            model_name="productarchiveproductbommaterial",
            name="product",
            field=models.ForeignKey(
                db_column="product_id",
                on_delete=django.db.models.deletion.CASCADE,
                related_name="bom_bindings",
                to="product_archive.productarchiveproduct",
            ),
        ),
        migrations.AlterField(
            model_name="productarchiveproductbomcombination",
            name="product",
            field=models.ForeignKey(
                db_column="product_id",
                on_delete=django.db.models.deletion.CASCADE,
                related_name="bom_combinations",
                to="product_archive.productarchiveproduct",
            ),
        ),
        migrations.AlterField(
            model_name="productarchiveproductparameter",
            name="product",
            field=models.ForeignKey(
                blank=True,
                db_column="product_id",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="archive_parameters",
                to="product_archive.productarchiveproduct",
            ),
        ),
        migrations.AlterField(
            model_name="productarchivecertificateproduct",
            name="product",
            field=models.ForeignKey(
                db_column="product_id",
                on_delete=django.db.models.deletion.CASCADE,
                related_name="certificate_bindings",
                to="product_archive.productarchiveproduct",
            ),
        ),
        migrations.AlterField(
            model_name="productarchivecertificate",
            name="owner_product_id",
            field=models.BigIntegerField(blank=True, db_index=True, null=True),
        ),
        migrations.AddConstraint(
            model_name="productarchiveproductbommaterial",
            constraint=models.UniqueConstraint(
                fields=("product", "material"),
                name="uq_product_bom_material_binding",
            ),
        ),
        migrations.AddConstraint(
            model_name="productarchiveproductparameter",
            constraint=models.UniqueConstraint(
                fields=("source_parameter", "product"),
                name="uq_product_parameter_source_product",
            ),
        ),
        migrations.AddConstraint(
            model_name="productarchivecertificateproduct",
            constraint=models.UniqueConstraint(
                fields=("certificate", "product"),
                name="uq_certificate_product_binding",
            ),
        ),
        migrations.AddIndex(
            model_name="productarchiveproductbommaterial",
            index=models.Index(
                fields=["product", "sort_order"],
                name="idx_pa_product_bom_order",
            ),
        ),
        migrations.AddIndex(
            model_name="productarchiveproductbomcombination",
            index=models.Index(
                fields=["product", "sort_order"],
                name="idx_pa_bom_combo_product_order",
            ),
        ),
        migrations.AddIndex(
            model_name="productarchiveproductbomcombination",
            index=models.Index(
                fields=["product", "bom_group", "sort_order"],
                name="idx_pa_bom_combo_group_order",
            ),
        ),
    ]
