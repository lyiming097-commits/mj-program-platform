"""Read-only settlement wording shared by SQL pages, details and payment sources.

These expressions never infer or apply monetary policy. Supplier history and
other orders' contracts are deliberately excluded.
"""
from django.db import models
from django.db.models import Case, F, OuterRef, Subquery, Value, When
from django.db.models.fields.json import KeyTextTransform, KeyTransform
from django.db.models.functions import Coalesce, NullIf

from ..purchases.models import PurchaseOrder
from ..supplier_relations.import_models import SupplierImportProfile
from ..supplier_relations.models import SupplierSettlementDefault
from .models import SettlementPolicy


TEXT = models.TextField()
WHITESPACE = ' \t\n\r\v\f\u00a0\u3000'


class Strip(models.Func):
    function = 'TRIM'
    output_field = TEXT

    def __init__(self, expression):
        super().__init__(expression, Value(WHITESPACE))

    def as_postgresql(self, compiler, connection, **extra_context):
        return super().as_sql(compiler, connection, function='BTRIM', **extra_context)


def nonempty(expression):
    return NullIf(Strip(expression), Value(''), output_field=TEXT)


def json_text(field, *keys):
    # JSON null must remain absent on SQLite too (its key transform returns
    # the string 'null' for JSON null).
    expression = F(field)
    for key in keys[:-1]:
        expression = KeyTransform(key, expression)
    expression = KeyTextTransform(keys[-1], expression)
    return Case(When(**{'__'.join((field, *keys)): None}, then=Value(None, output_field=TEXT)),
                default=expression, output_field=TEXT)


class JoinedTerms(models.Func):
    """Small scalar aggregation: compile each of the three source fields once."""
    output_field = TEXT

    def as_sql(self, compiler, connection, **extra_context):
        parts, params = [], []
        for index, expression in enumerate(self.source_expressions):
            sql, values = compiler.compile(expression)
            parts.append(f'SELECT {sql} AS _st_value, {index} AS _st_position')
            params.extend(values)
        aggregate = "STRING_AGG(_st_value, '；' ORDER BY _st_position)" if connection.vendor == 'postgresql' else "GROUP_CONCAT(_st_value, '；')"
        return (f'(SELECT {aggregate} FROM (SELECT _st_value, MIN(_st_position) AS _st_position '
                f'FROM ({" UNION ALL ".join(parts)}) _st_parts WHERE _st_value IS NOT NULL '
                'GROUP BY _st_value ORDER BY MIN(_st_position)) _st_distinct)', params)


def joined(*expressions):
    return JoinedTerms(*(nonempty(expression) for expression in expressions))


def annotate_terms(query, *, manual_text=None):
    defaults = SupplierSettlementDefault.objects.filter(supplier_id=OuterRef('supplier_profile__supplier_id'))
    imported = SupplierImportProfile.objects.filter(supplier_id=OuterRef('supplier_profile__supplier_id'),
                                                    ledger_id=OuterRef('ledger_id'), active=True)
    defaults = defaults.annotate(_terms=joined(F('payment_method'), F('settlement_method'), F('settlement_terms')))
    imported = imported.annotate(_terms=joined(F('payment_method'), F('settlement'), F('account_period')))
    policy = SettlementPolicy.objects.filter(purchase_order_id=OuterRef('pk'), ledger_id=OuterRef('ledger_id'))
    contract = Case(When(ordered_contract_id__isnull=False,
                         then=json_text('ordered_contract__header_snapshot', 'header', 'settlement')),
                    default=json_text('generated_contract__header_snapshot', 'header', 'settlement'), output_field=TEXT)
    cooperation = joined(*(json_text('supplier_profile__settlement_snapshot', key)
                           for key in ('paymentMethod', 'settlementMethod', 'settlementTerms')))
    query = query.annotate(
        _terms_contract=nonempty(contract),
        _terms_supplier=Coalesce(nonempty(Subquery(defaults.values('_terms')[:1], output_field=TEXT)),
                                nonempty(Subquery(imported.values('_terms')[:1], output_field=TEXT)),
                                nonempty(cooperation), output_field=TEXT),
        _terms_manual=nonempty(Value(manual_text, output_field=TEXT) if manual_text is not None else
                               Subquery(policy.values('settlement_text')[:1], output_field=TEXT)))
    return query.annotate(
        _effective_settlement_text=Coalesce(F('_terms_contract'), F('_terms_supplier'), F('_terms_manual'), Value(''), output_field=TEXT),
        _settlement_source=Case(When(_terms_contract__isnull=False, then=Value('contract')),
                                When(_terms_supplier__isnull=False, then=Value('supplier')),
                                When(_terms_manual__isnull=False, then=Value('manual')),
                                default=Value('none'), output_field=TEXT))


def effective_terms(order, *, manual_text=None):
    if hasattr(order, '_effective_settlement_text') and (manual_text is None or
            (manual_text.strip() or None) == order._terms_manual):
        return {'effectiveSettlementText': order._effective_settlement_text,
                'settlementSource': order._settlement_source}
    row = annotate_terms(PurchaseOrder.objects.filter(pk=order.pk), manual_text=manual_text).values(
        '_effective_settlement_text', '_settlement_source').get()
    return {'effectiveSettlementText': row['_effective_settlement_text'], 'settlementSource': row['_settlement_source']}
