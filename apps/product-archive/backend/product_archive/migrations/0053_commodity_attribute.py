from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0052_product_other_information_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="productarchivecommodity",
            name="commodity_attribute",
            field=models.CharField(
                choices=[
                    ("普通产品", "普通产品"),
                    ("推荐产品", "推荐产品"),
                    ("流量产品", "流量产品"),
                    ("明星产品", "明星产品"),
                ],
                db_index=True,
                default="普通产品",
                max_length=16,
            ),
        ),
    ]
