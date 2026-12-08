from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('procurement_management_api', '0052_productionfeedingplan_productionfeedingpublication_and_more')]
    operations = [
        migrations.RemoveConstraint(model_name='productionfeedingtaskline', name='feeding_task_line_positive'),
        migrations.AddConstraint(model_name='productionfeedingtaskline',
            constraint=models.CheckConstraint(condition=models.Q(quantity__gte=0), name='feeding_task_line_positive')),
    ]
