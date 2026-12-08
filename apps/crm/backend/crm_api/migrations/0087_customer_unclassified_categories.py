import hashlib

from django.db import migrations


def forwards(apps, schema_editor):
    Category = apps.get_model("crm_api", "CrmCustomerCategory")
    Revision = apps.get_model("crm_api", "CrmConfigurationRevision")
    alias = schema_editor.connection.alias
    changed = False
    for parent in Category.objects.using(alias).filter(parent_id__isnull=True):
        if Category.objects.using(alias).filter(parent_id=parent.pk, name="未分类").exists():
            continue
        category_id = f"{parent.pk}-unclassified"
        if len(category_id) > 64:
            category_id = "cat-unclassified-" + hashlib.sha256(str(parent.pk).encode()).hexdigest()[:40]
        children = list(Category.objects.using(alias).filter(parent_id=parent.pk))
        Category.objects.using(alias).create(
            category_id=category_id, parent_id=parent.pk, name="未分类",
            sort_order=max((row.sort_order for row in children), default=-1) + 1,
            created_by="system", updated_by="system",
        )
        changed = True
    if changed:
        state, _ = Revision.objects.using(alias).get_or_create(key="customer-categories", defaults={"revision": 0})
        state.revision += 1
        state.save(using=alias, update_fields=["revision", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0086_attendance_roster_membership")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
