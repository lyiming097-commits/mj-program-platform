from django.db import migrations
from django.utils import timezone


def forwards(apps, schema_editor):
    Material = apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
    now = timezone.now()
    Material.objects.filter(
        material_status="废弃",
        deleted_at__isnull=True,
    ).update(deleted_at=now)
    Material.objects.filter(deleted_at__isnull=True).exclude(
        material_status="启用",
    ).update(material_status="启用")
    Material.objects.filter(deleted_at__isnull=False).exclude(
        material_status="废弃",
    ).update(material_status="废弃")


class Migration(migrations.Migration):

    dependencies = [
        ("product_archive", "0029_merge_base_bom_workshop_process"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
