from django.db import migrations, models


DEFAULT_TEMPLATE_KEY = "default"
DEFAULT_TEMPLATE_NAME = "默认模板"


def migrate_existing_templates(apps, schema_editor):
    template_model = apps.get_model("crm_api", "CrmAttendanceGroupTemplate")
    templates = list(template_model.objects.order_by("id"))
    if not templates:
        return

    default_template = next(
        (item for item in templates if item.template_key == DEFAULT_TEMPLATE_KEY),
        templates[0],
    )
    used_names = set()
    ordered_templates = [default_template, *(
        item for item in templates if item.pk != default_template.pk
    )]
    for index, template in enumerate(ordered_templates, start=1):
        if template.pk == default_template.pk:
            base_name = DEFAULT_TEMPLATE_NAME
        else:
            base_name = str(template.template_key or "").strip() or f"基础模板 {index}"
        candidate = base_name[:64]
        suffix = 2
        while candidate in used_names:
            suffix_text = f" {suffix}"
            candidate = f"{base_name[:64 - len(suffix_text)]}{suffix_text}"
            suffix += 1
        used_names.add(candidate)
        template_model.objects.filter(pk=template.pk).update(
            name=candidate,
            is_default=template.pk == default_template.pk,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("crm_api", "0046_procurement_announcement_archive"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmattendancegrouptemplate",
            name="name",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="crmattendancegrouptemplate",
            name="is_default",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(migrate_existing_templates, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="crmattendancegrouptemplate",
            name="name",
            field=models.CharField(max_length=64, unique=True),
        ),
        migrations.AlterModelOptions(
            name="crmattendancegrouptemplate",
            options={"ordering": ["-is_default", "created_at", "id"]},
        ),
        migrations.AddConstraint(
            model_name="crmattendancegrouptemplate",
            constraint=models.UniqueConstraint(
                condition=models.Q(("is_default", True)),
                fields=("is_default",),
                name="uniq_crm_attn_default_tpl",
            ),
        ),
    ]
