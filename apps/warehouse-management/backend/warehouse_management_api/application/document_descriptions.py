"""Validate descriptive manual fields without making audit/cost fields writable."""
from django.core.exceptions import ValidationError
from django.db import models
from .contracts import parse_decimal
from .errors import DomainError
from ..source_documents.field_snapshots import BusinessLineSnapshot

HEADER_FIELDS = ('document_category', 'summary', 'purpose', 'department_name', 'acceptor_name', 'issuer_name',
                 'salesperson_name', 'custodian_name', 'receiver_name', 'source_document_type_name', 'source_display')
LINE_FIELDS = tuple(field.name for field in BusinessLineSnapshot._meta.fields) + ('project_name',)


def description_values(payload, model, *, line=False):
    result = {}
    fields = {field.name: field for field in model._meta.fields}
    for name in LINE_FIELDS if line else HEADER_FIELDS:
        if name not in fields:
            continue
        camel = name.split('_')[0] + ''.join(word.title() for word in name.split('_')[1:])
        if name not in payload and camel not in payload:
            continue
        value = payload.get(camel, payload.get(name))
        field = fields[name]
        if isinstance(field, models.DecimalField) and value is not None:
            value = parse_decimal(value, places=field.decimal_places)
        try:
            value = field.to_python(value)
            field.validate(value, model())
            field.run_validators(value)
        except (ValidationError, TypeError, ValueError):
            raise DomainError('业务描述字段无效：' + camel, code='VALIDATION_ERROR') from None
        result[name] = value
    return result


def save_descriptions(document, payload):
    values = description_values(payload, type(document))
    if values:
        for name, value in values.items():
            setattr(document, name, value)
        document.save(update_fields=[*values, 'updated_at'])
