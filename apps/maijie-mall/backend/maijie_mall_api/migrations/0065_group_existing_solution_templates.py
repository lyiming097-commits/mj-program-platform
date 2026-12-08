from django.db import migrations


def group_existing_templates(apps, schema_editor):
    Template = apps.get_model("maijie_mall_api", "SolutionTemplate")
    Category = apps.get_model("maijie_mall_api", "SolutionTemplateCategory")
    database = schema_editor.connection.alias
    ungrouped = Template.objects.using(database).filter(category__isnull=True, is_deleted=False)
    for scope, owner_id in ungrouped.order_by().values_list("scope", "owner_id").distinct():
        category, _ = Category.objects.using(database).get_or_create(
            name="未分类", scope=scope, owner_id=owner_id, is_deleted=False,
        )
        ungrouped.filter(scope=scope, owner_id=owner_id).update(category_id=category.pk)


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0064_template_categories_and_preview")]
    operations = [migrations.RunPython(group_existing_templates, migrations.RunPython.noop)]
