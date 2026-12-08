# Generated from the existing employee-advance worktree changes, separate from payment forms.
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('procurement_management_api', '0115_payment_form_materials')]
    operations = [
        migrations.RemoveConstraint(
            model_name='employeeadvance',
            name='advance_voucher_unique',
        ),
        migrations.AddField(
            model_name='employeeadvance',
            name='bank_account',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AddField(
            model_name='employeeadvance',
            name='bank_name',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AlterField(
            model_name='employeeadvance',
            name='voucher',
            field=models.CharField(blank=True, default='', max_length=160),
        ),
        migrations.AddConstraint(
            model_name='employeeadvance',
            constraint=models.UniqueConstraint(condition=models.Q(('voucher', ''), _negated=True), fields=('ledger', 'voucher'), name='advance_voucher_unique'),
        ),
    ]
