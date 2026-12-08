from django.db import migrations, models


COMPANY_ENTITIES = (
    {
        "category": "迈杰",
        "company_name": "杭州迈杰教育科技有限公司",
        "tax_number": "91330110685829101A",
        "bank_name": "招商银行股份有限公司杭州余杭支行",
        "bank_account": "5719 0586 6410 606",
        "address": "浙江省杭州市余杭区仓前街道龙潭路7号1幢C113室",
        "phone": "0571-57898509",
    },
    {
        "category": "德昌",
        "company_name": "杭州德昌视讯科技有限公司",
        "tax_number": "9133011068909048XK",
        "bank_name": "招商银行股份有限公司杭州余杭支行",
        "bank_account": "5719 0593 9710 907",
        "address": "浙江省杭州市余杭区仓前街道龙潭路7号杭州未来研创园1幢C114室",
        "phone": "0571-57889226",
    },
    {
        "category": "宝诺",
        "company_name": "杭州宝诺智能科技有限公司",
        "tax_number": "91330110MA27X5FG7A",
        "bank_name": "招商银行股份有限公司杭州余杭支行",
        "bank_account": "5719 0935 6510 302",
        "address": "浙江省杭州市余杭区仓前街道龙潭路7号1幢C117室",
        "phone": "0571-57889225",
    },
    {
        "category": "智学未来",
        "company_name": "杭州智学未来科技有限公司",
        "tax_number": "91330110MABNJFH86U",
        "bank_name": "招商银行杭州余杭支行",
        "bank_account": "5719 1795 3210 908",
        "address": "浙江省杭州市余杭区仓前街道龙潭路7号1幢C115室101",
        "phone": "0571-57898509",
    },
    {
        "category": "优学",
        "company_name": "浙江优学时代教育装备有限公司",
        "tax_number": "91330185MACAQLTH04",
        "bank_name": "招商银行股份有限公司杭州余杭支行",
        "bank_account": "5719 1905 6410 110",
        "address": "杭州市临安区青山湖街道鹤亭街899号16幢1楼",
        "phone": "0571-57898509",
    },
    {
        "category": "德峰",
        "company_name": "杭州德峰智能科技有限公司",
        "tax_number": "91330113MAC3EATW1H",
        "bank_name": "招商银行股份有限公司杭州余杭支行",
        "bank_account": "5719 1861 8210 101",
        "address": "浙江省杭州市临平区东湖街道顺风路535号40幢701室、801室",
        "phone": "0571-57898509",
    },
)


def seed_company_entities(apps, schema_editor):
    company_entity = apps.get_model("crm_api", "CrmCompanyEntity")
    for item in COMPANY_ENTITIES:
        company_entity.objects.update_or_create(
            tax_number=item["tax_number"],
            defaults=item,
        )


def remove_seeded_company_entities(apps, schema_editor):
    company_entity = apps.get_model("crm_api", "CrmCompanyEntity")
    company_entity.objects.filter(
        tax_number__in=[item["tax_number"] for item in COMPANY_ENTITIES],
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0023_rename_opportunity_snapshot_stages"),
    ]

    operations = [
        migrations.CreateModel(
            name="CrmCompanyEntity",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("category", models.CharField(max_length=64)),
                ("company_name", models.CharField(max_length=255)),
                ("tax_number", models.CharField(max_length=64, unique=True)),
                ("bank_name", models.CharField(max_length=255)),
                ("bank_account", models.CharField(max_length=64)),
                ("address", models.CharField(max_length=512)),
                ("phone", models.CharField(max_length=64)),
                ("created_by", models.CharField(blank=True, default="", max_length=64)),
                ("updated_by", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "crm_company_entities",
                "ordering": ["id"],
            },
        ),
        migrations.RunPython(seed_company_entities, remove_seeded_company_entities),
    ]
