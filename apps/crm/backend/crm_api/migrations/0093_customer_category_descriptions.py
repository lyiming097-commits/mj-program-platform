from django.db import migrations, models


SCHOOL_CATEGORY_LABELS = (
    ("cat-school-vocational-college", "高职（高等职业院校 / 大专）", "高职", "高等职业院校 / 大专"),
    ("cat-school-open-university", "开放大学（原电大）", "开放大学", "原电大"),
    ("cat-school-party-school", "党校（行政学院）", "党校", "行政学院"),
    ("cat-school-technical-school", "技工学校（技校）", "技工学校", "技校"),
    ("cat-school-secondary-vocational", "中职学校（中专、职业中专、职高）", "中职学校", "中专、职业中专、职高"),
    ("cat-school-special-education", "特殊教育学校（盲校、聋校、培智学校）", "特殊教育学校", "盲校、聋校、培智学校"),
    ("cat-school-specialized", "专门学校（原工读学校）", "专门学校", "原工读学校"),
    ("cat-school-youth-palace", "少年宫（青少年活动中心）", "少年宫", "青少年活动中心"),
    ("cat-school-senior-high", "普通高中（普高）", "普通高中", "普高"),
    ("cat-school-junior-high", "初级中学（初中）", "初级中学", "初中"),
    ("cat-school-preschool", "幼儿园（学前教育）", "幼儿园", "学前教育"),
)


def move_qualifiers_to_descriptions(apps, schema_editor):
    Category = apps.get_model("crm_api", "CrmCustomerCategory")
    Customer = apps.get_model("crm_api", "CrmCustomer")
    Revision = apps.get_model("crm_api", "CrmConfigurationRevision")
    database = schema_editor.connection.alias
    changed = False
    for category_id, old_name, new_name, description in SCHOOL_CATEGORY_LABELS:
        updated = Category.objects.using(database).filter(
            category_id=category_id, parent_id="cat-school", name__in=(old_name, new_name),
        ).exclude(name=new_name, description=description).update(name=new_name, description=description)
        if not updated:
            continue
        changed = True
        Customer.objects.using(database).filter(
            category_level1_id="cat-school",
            category_level2_id=category_id,
        ).update(category_level2=new_name)
    if changed:
        state, _ = Revision.objects.using(database).select_for_update().get_or_create(
            key="customer-categories", defaults={"revision": 1},
        )
        state.revision = max(1, int(state.revision or 1)) + 1
        state.save(using=database, update_fields=["revision", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0092_customer_portrait")]

    operations = [
        migrations.AddField(
            model_name="crmcustomercategory",
            name="description",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.RunPython(move_qualifiers_to_descriptions, migrations.RunPython.noop),
    ]
