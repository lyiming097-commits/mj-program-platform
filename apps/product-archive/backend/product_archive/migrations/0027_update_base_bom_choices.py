from django.db import migrations


OLD_MATERIAL_CATEGORIES = ("标准件", "通用件", "专用件")
NEW_MATERIAL_CATEGORIES = ("组件", "零件", "原材料")
OLD_OUTSOURCED = "委外加工"
NEW_OUTSOURCED = "委外"


def update_standard_bom_source_values(Node, old_value, new_value):
    for node in Node.objects.all().iterator():
        source_payload = node.source_payload if isinstance(node.source_payload, dict) else {}
        updated_payload = None
        if source_payload.get("物料属性") == old_value:
            updated_payload = {**source_payload, "物料属性": new_value}

        updates = {}
        if node.material_property == old_value:
            updates["material_property"] = new_value
        if updated_payload is not None:
            updates["source_payload"] = updated_payload
        if updates:
            Node.objects.filter(pk=node.pk).update(**updates)


def forwards(apps, schema_editor):
    Material = apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
    Node = apps.get_model("product_archive", "ProductArchiveStandardBomNode")

    Material.objects.filter(material_category__in=OLD_MATERIAL_CATEGORIES).update(material_category="零件")
    Material.objects.filter(supply_type=OLD_OUTSOURCED).update(supply_type=NEW_OUTSOURCED)
    update_standard_bom_source_values(Node, OLD_OUTSOURCED, NEW_OUTSOURCED)


def backwards(apps, schema_editor):
    Material = apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
    Node = apps.get_model("product_archive", "ProductArchiveStandardBomNode")

    Material.objects.filter(material_category__in=NEW_MATERIAL_CATEGORIES).update(material_category="通用件")
    Material.objects.filter(supply_type=NEW_OUTSOURCED).update(supply_type=OLD_OUTSOURCED)
    update_standard_bom_source_values(Node, NEW_OUTSOURCED, OLD_OUTSOURCED)


class Migration(migrations.Migration):

    dependencies = [
        ("product_archive", "0026_standard_bom_import_fields"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
