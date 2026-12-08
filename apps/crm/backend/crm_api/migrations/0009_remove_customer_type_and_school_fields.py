from django.db import migrations, models


def populate_level1_from_legacy_type(apps, schema_editor):
    customer_model = apps.get_model("crm_api", "CrmCustomer")
    category_model = apps.get_model("crm_api", "CrmCustomerCategory")
    mappings = {
        "经销商": "经销商",
        "终端用户": "学校",
        "教育局": "管理部门",
        "友商": "友商",
    }
    for legacy_type, category_name in mappings.items():
        category = category_model.objects.filter(
            name=category_name,
            parent_id__isnull=True,
        ).order_by("sort_order", "created_at", "category_id").first()
        updates = {"category_level1": category_name}
        if category is not None:
            updates["category_level1_id"] = category.category_id
        customer_model.objects.filter(
            category_level1="",
            type=legacy_type,
        ).update(**updates)


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0008_other_business_types"),
    ]

    operations = [
        migrations.RemoveIndex(
            model_name="crmcustomer",
            name="idx_crm_customer_del_kind",
        ),
        migrations.RunPython(populate_level1_from_legacy_type, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="crmcustomer",
            name="type",
        ),
        migrations.RemoveField(
            model_name="crmcustomer",
            name="school_type",
        ),
        migrations.RemoveField(
            model_name="crmcustomer",
            name="school_level",
        ),
        migrations.AddIndex(
            model_name="crmcustomer",
            index=models.Index(fields=["deleted_at", "level"], name="idx_crm_customer_del_level"),
        ),
    ]
