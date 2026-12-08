from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0007_crmotherbusinessyear"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmotherbusinessyear",
            name="business_type",
            field=models.CharField(
                choices=[("other", "其他业务"), ("non_funnel", "非漏斗业务")],
                default="other",
                max_length=32,
            ),
        ),
        migrations.AlterField(
            model_name="crmotherbusinessyear",
            name="year",
            field=models.PositiveSmallIntegerField(),
        ),
        migrations.AlterModelOptions(
            name="crmotherbusinessyear",
            options={"ordering": ["business_type", "-year"]},
        ),
        migrations.AddConstraint(
            model_name="crmotherbusinessyear",
            constraint=models.UniqueConstraint(
                fields=("business_type", "year"),
                name="uniq_crm_other_business_type_year",
            ),
        ),
    ]
