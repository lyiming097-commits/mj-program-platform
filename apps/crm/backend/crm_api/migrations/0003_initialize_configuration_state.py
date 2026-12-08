from django.db import migrations


CRM_CUSTOM_DEPARTMENT_ID_BASE = 900_000_000_000


def initialize_configuration_state(apps, schema_editor):
    ConfigurationRevision = apps.get_model("crm_api", "CrmConfigurationRevision")
    SalesDepartmentIdentity = apps.get_model("crm_api", "CrmSalesDepartmentIdentity")
    SalesOrgSetting = apps.get_model("crm_api", "CrmSalesOrgSetting")

    for key in (
        "permissions",
        "sales-org",
        "attendance-groups",
        "regions",
        "customer-categories",
    ):
        ConfigurationRevision.objects.get_or_create(key=key, defaults={"revision": 1})

    setting = SalesOrgSetting.objects.filter(setting_key="default").first()
    items = setting.items if setting is not None and isinstance(setting.items, list) else []
    department_index = 0
    for region in items:
        if not isinstance(region, dict):
            continue
        departments = region.get("departments") if isinstance(region.get("departments"), list) else []
        for department in departments:
            if not isinstance(department, dict):
                continue
            department_key = str(department.get("id") or "").strip()
            if department_key:
                SalesDepartmentIdentity.objects.get_or_create(
                    department_key=department_key,
                    defaults={"department_id": CRM_CUSTOM_DEPARTMENT_ID_BASE + department_index},
                )
            department_index += 1


class Migration(migrations.Migration):

    dependencies = [
        ("crm_api", "0002_crmconfigurationrevision_crmsalesdepartmentidentity"),
    ]

    operations = [
        migrations.RunPython(initialize_configuration_state, migrations.RunPython.noop),
    ]
