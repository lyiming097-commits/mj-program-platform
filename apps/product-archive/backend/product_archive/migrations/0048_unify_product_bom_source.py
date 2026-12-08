from django.db import migrations, models
import django.db.models.deletion


def move_legacy_bindings_to_standard_bom(apps, schema_editor):
    Binding = apps.get_model("product_archive", "ProductArchiveProductBomMaterial")
    CombinationItem = apps.get_model(
        "product_archive",
        "ProductArchiveProductBomCombinationItem",
    )
    StandardBom = apps.get_model("product_archive", "ProductArchiveStandardBom")
    StandardBomNode = apps.get_model("product_archive", "ProductArchiveStandardBomNode")

    existing_material_ids_by_bom = {}
    next_sort_order_by_bom = {}

    for binding in Binding.objects.select_related("material").order_by("product_id", "sort_order", "id").iterator():
        bom, _created = StandardBom.objects.get_or_create(
            product_id=binding.product_id,
            defaults={
                "created_by": "migration",
                "created_by_name": "历史BOM迁移",
                "updated_by": "migration",
                "updated_by_name": "历史BOM迁移",
            },
        )
        if bom.pk not in existing_material_ids_by_bom:
            existing_nodes = StandardBomNode.objects.filter(bom_id=bom.pk)
            existing_material_ids_by_bom[bom.pk] = set(
                existing_nodes.values_list("material_id", flat=True)
            )
            next_sort_order_by_bom[bom.pk] = (
                existing_nodes.filter(parent_id__isnull=True)
                .order_by("-sort_order")
                .values_list("sort_order", flat=True)
                .first()
                or 0
            )
        if binding.material_id in existing_material_ids_by_bom[bom.pk]:
            continue

        material = binding.material
        if material.material_category == "组件":
            node_type = "component"
        elif material.material_category == "原材料":
            node_type = "material"
        elif material.supply_type == "外购":
            node_type = "purchased"
        else:
            node_type = "part"
        next_sort_order_by_bom[bom.pk] += 1
        StandardBomNode.objects.create(
            bom_id=bom.pk,
            material_id=binding.material_id,
            node_type=node_type,
            quantity=binding.quantity,
            sort_order=next_sort_order_by_bom[bom.pk],
        )
        existing_material_ids_by_bom[bom.pk].add(binding.material_id)

    pending_items = []
    for item in CombinationItem.objects.select_related("binding").iterator():
        item.material_id = item.binding.material_id
        pending_items.append(item)
    if pending_items:
        CombinationItem.objects.bulk_update(pending_items, ["material"])


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0047_remove_product_internal_code"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="productarchiveproductbomcombinationitem",
            name="uq_product_bom_combo_binding",
        ),
        migrations.RemoveIndex(
            model_name="productarchiveproductbomcombinationitem",
            name="idx_pa_bom_combo_item_binding",
        ),
        migrations.AddField(
            model_name="productarchiveproductbomcombinationitem",
            name="material",
            field=models.ForeignKey(
                blank=True,
                db_column="material_id",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="bom_combination_items",
                to="product_archive.productarchivebasebommaterial",
            ),
        ),
        migrations.RunPython(
            move_legacy_bindings_to_standard_bom,
            migrations.RunPython.noop,
        ),
        migrations.RemoveField(
            model_name="productarchiveproductbomcombinationitem",
            name="binding",
        ),
        migrations.AlterField(
            model_name="productarchiveproductbomcombinationitem",
            name="material",
            field=models.ForeignKey(
                db_column="material_id",
                on_delete=django.db.models.deletion.PROTECT,
                related_name="bom_combination_items",
                to="product_archive.productarchivebasebommaterial",
            ),
        ),
        migrations.AddConstraint(
            model_name="productarchiveproductbomcombinationitem",
            constraint=models.UniqueConstraint(
                fields=("combination", "material"),
                name="uq_pa_bom_combo_material",
            ),
        ),
        migrations.AddIndex(
            model_name="productarchiveproductbomcombinationitem",
            index=models.Index(
                fields=["material"],
                name="idx_pa_bom_combo_item_material",
            ),
        ),
        migrations.DeleteModel(
            name="ProductArchiveProductBomMaterial",
        ),
    ]
