import json
import os
from pathlib import Path

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import migrations, models


def unify_customer_names(apps, schema_editor):
    alias = schema_editor.connection.alias
    Customer = apps.get_model('crm_api', 'CrmCustomer')
    Profile = apps.get_model('crm_api', 'CrmCustomerRegistryProfile')
    Detail = apps.get_model('crm_api', 'CrmWorkLogVisitDetail')
    customers = list(Customer.objects.using(alias).order_by('pk').values('customer_id', 'name', 'short_name', 'full_name'))
    profiles = list(Profile.objects.using(alias).order_by('pk').values('customer_id', 'company_name'))
    details = list(Detail.objects.using(alias).order_by('pk').values('detail_id', 'customer_id', 'customer_name', 'customer_full_name'))
    profile_names = {p['customer_id']: p['company_name'] for p in profiles}
    names = {c['customer_id']: (c['name'] or profile_names.get(c['customer_id']) or '').strip() for c in customers}
    # A real deployment retains every removed value outside the live schema.
    # Tests use SQLite; production migration is also rehearsed on PostgreSQL.
    if customers and schema_editor.connection.vendor == 'postgresql':
        folder = Path(settings.BASE_DIR) / 'files' / 'admin-repairs'
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / 'single-customer-name-0071.json'
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            existing = json.loads(path.read_text())
            if existing != {'customers': customers, 'profiles': profiles, 'worklogDetails': details}:
                raise RuntimeError('客户名称迁移备份已存在且数据不同，请核对后另存旧备份再重试')
        else:
            with os.fdopen(fd, 'w') as output:
                json.dump({'customers': customers, 'profiles': profiles, 'worklogDetails': details}, output, ensure_ascii=False, cls=DjangoJSONEncoder)
                output.flush()
                os.fsync(output.fileno())
    for customer in customers:
        name = names[customer['customer_id']]
        if name != customer['name']:
            Customer.objects.using(alias).filter(pk=customer['customer_id']).update(name=name)
    for model_name, reference, field in (
        ('CrmVisit', 'customer_id', 'customer_name'),
        ('CrmOpportunity', 'customer_id', 'customer_name'),
        ('CrmOpportunity', 'signing_customer_id', 'signing_customer_name'),
        ('CrmOpportunity', 'dealer_customer_id', 'dealer_customer_name'),
    ):
        Model = apps.get_model('crm_api', model_name)
        source = Customer.objects.using(alias).filter(pk=models.OuterRef(reference)).values('name')[:1]
        Model.objects.using(alias).filter(**{reference + '__in': names}).update(**{field: models.Subquery(source)})
    for detail in details:
        name = names.get(detail['customer_id']) or detail['customer_name'] or detail['customer_full_name']
        Detail.objects.using(alias).filter(pk=detail['detail_id']).update(customer_name=name)

    # Rename business-name keys inside editable document snapshots. Historical
    # operation logs, merge audits and daily snapshots are intentionally immutable.
    def info(value):
        if not isinstance(value, dict):
            return value
        result = dict(value)
        if 'fullName' in result or 'shortName' in result:
            result['name'] = result.get('name') or result.get('fullName') or result.get('shortName') or ''
            result.pop('fullName', None)
            result.pop('shortName', None)
        return result

    for model_name, fields in (
        ('CrmContract', ('customer_business_info', 'details')),
        ('CrmOpportunity', ('contract_details',)),
        ('CrmInvoiceApplication', ('customer_business_info',)),
        ('CrmPaymentRecord', ('customer_business_info',)),
    ):
        Model = apps.get_model('crm_api', model_name)
        for row in Model.objects.using(alias).only('pk', *fields).iterator():
            updates = {}
            for field in fields:
                original = getattr(row, field)
                value = info(original) if field == 'customer_business_info' else dict(original or {})
                if field != 'customer_business_info':
                    for key in ('buyerBusinessInfo', 'sellerBusinessInfo'):
                        if key in value:
                            value[key] = info(value[key])
                if value != original:
                    updates[field] = value
            if updates:
                Model.objects.using(alias).filter(pk=row.pk).update(**updates)


class Migration(migrations.Migration):
    dependencies = [('crm_api', '0070_customer_registry_profile')]
    operations = [
        migrations.RunPython(unify_customer_names),
        migrations.RemoveField(model_name='crmcustomer', name='short_name'),
        migrations.RemoveField(model_name='crmcustomer', name='full_name'),
        migrations.RemoveField(model_name='crmcustomerregistryprofile', name='company_name'),
        migrations.RemoveField(model_name='crmworklogvisitdetail', name='customer_full_name'),
    ]
