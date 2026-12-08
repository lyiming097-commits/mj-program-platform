"""Exact canonical and legacy barcode matching before list pagination."""
from django.db.models import Q, F, Value
from django.db.models.functions import Concat


def barcode_query(query, code):
    model=query.model._meta.model_name
    if model=='material':
        parts=['code'];prefix='MAT-';plain=Q(code__iexact=code)
    elif model=='warehouselocation':
        company='warehouse__company__code';parts=['warehouse__code','code'];prefix='LOC-';plain=Q(pk__in=[])
    elif model=='inventorybalance':
        company='warehouse__company__code';parts=['material__code','lot__batch_no'];prefix='LOT-'
        plain=Q(lot__barcode__iexact=code)|Q(lot__batch_no__iexact=code)
    elif model=='barcodelabel':return query.filter(code__iexact=code)
    elif model in ('inboundorder','outboundorder','transferorder','inventorycount'):
        company='company__code';parts=['document_no'];prefix='DOC-';plain=Q(pk__in=[])
    else:return query.none()
    def pattern(with_company):
        chunks=[Value(prefix)]
        for index,path in enumerate(([company] if with_company else [])+parts):
            if index:chunks.append(Value('-'))
            chunks.append(F(path))
        return Concat(*chunks)
    if model == 'material':
        from ..companies.models import WarehouseCompany
        legacy = Q(pk__isnull=True)
        for company_code in WarehouseCompany.objects.values_list('code', flat=True):
            prefix = f'MAT-{company_code}-'
            if code.casefold().startswith(prefix.casefold()):
                legacy |= Q(code__iexact=code[len(prefix):])
        return query.annotate(_barcode=Concat(Value('MAT-'), F('code'))).filter(plain | Q(_barcode__iexact=code) | legacy)
    query=query.annotate(_barcode=pattern(True),_legacy_barcode=pattern(False))
    return query.filter(plain|Q(_barcode__iexact=code)|Q(_legacy_barcode__iexact=code))
