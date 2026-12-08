"""Distinct, searchable ledger candidates, independent of the visible page."""
from django.db.models import F, CharField
from django.db.models.functions import Cast, Concat
from ...application.errors import DomainError
from .balances import balance_queryset


def balance_options(params):
    from django.db.models import Value
    kind=params.get('options')
    from .balances import ALLOWED
    scope={key:value for key,value in params.items() if key in ALLOWED and key not in ('q','page','pageSize','sort')}
    scope.pop({'locations':'locationId','batches':'batch','products':'productId'}.get(kind,''),None)
    query=balance_queryset(scope)
    fields={'locations':('location_id','location__code'), 'batches':('lot__batch_no','lot__batch_no'),
        'products':('material_id','material__name')}
    if kind not in fields:raise DomainError('库存候选类型无效',code='INVALID_FILTER')
    ident,label=fields[kind]
    if kind=='products':
        from ...master_data.models import MaterialTreeRelation
        from ...companies.scope import scope_queryset
        query=scope_queryset(MaterialTreeRelation.objects.all(),params.get('companyId'))
        ident,label='parent_material_id','parent_material__name'
    query=query.order_by().annotate(value=Cast(F(ident),CharField()),label=F(label)).values('value','label').distinct()
    if params.get('q'):query=query.filter(label__icontains=params['q'])
    return query.order_by('label','value')
