"""Model write validation for internal commands, independent of the HTTP layer."""
from django.core.exceptions import ValidationError
from django.db import models

from ..companies.scope import company_path, validate_ownership, validate_payload_company
from ..application.contracts import parse_decimal
from ..application.errors import DomainError


def camel(value):
    parts = value.split('_')
    return parts[0] + ''.join(part.title() for part in parts[1:])


class ValidatedWrite:
    def __init__(self, model, values, instance):
        self.model, self.validated_data, self.instance = model, values, instance

    def save(self, **extra):
        values = {**self.validated_data, **extra}
        if self.instance is None:
            self.instance = self.model.objects.create(**values)
        else:
            for key, value in values.items():
                setattr(self.instance, key, value)
            self.instance.save()
        return self.instance


def validate_resource(model, payload, *, instance=None):
    if not isinstance(payload, dict):
        raise DomainError('请求必须是 JSON 对象', code='INVALID_JSON')
    fields = {key: field for field in model._meta.fields for key in
              (field.name, field.attname, camel(field.name), camel(field.attname))}
    values = {}
    for key, value in payload.items():
        if key == 'version' or (key in ('companyId', 'company_id') and 'company' not in fields):
            continue
        field = fields.get(key)
        if field is None or field.primary_key or not field.editable or field.name in ('created_by_id', 'created_by_name'):
            raise DomainError('请求包含不可写字段：' + key, code='INVALID_FIELD')
        if isinstance(field, models.DecimalField) and value is not None:
            value = parse_decimal(value, places=field.decimal_places, max_digits=field.max_digits)
        try:
            # DRF historically permits blank values for blank=True model fields.
            if field.is_relation:
                value = field.related_model.objects.get(pk=value) if value is not None else None
            elif value is not None:
                value = field.to_python(value)
            field.validate(value.pk if field.is_relation and value is not None else value, instance or model())
            field.run_validators(value.pk if field.is_relation and value is not None else value)
        except (ValidationError, ValueError, TypeError, field.related_model.DoesNotExist if field.is_relation else ValidationError):
            raise DomainError('请求参数校验失败：' + key, code='VALIDATION_ERROR') from None
        values[field.name] = value
    candidate = model()
    if instance:
        for field in model._meta.concrete_fields:
            setattr(candidate, field.attname, getattr(instance, field.attname))
        candidate._state.adding = False
    for key, value in values.items():
        setattr(candidate, key, value)
    if instance is None:
        for field in model._meta.fields:
            if field.primary_key or not field.editable or field.has_default() or field.blank or field.null or field.is_relation and field.name == 'company':
                continue
            if field.name not in values:
                raise DomainError('缺少必填字段：' + camel(field.attname), code='VALIDATION_ERROR')
    if model._meta.model_name != 'warehousecompany':
        validate_ownership(candidate)
        if company_path(model):
            validate_payload_company(payload, candidate, required=instance is None)
    return ValidatedWrite(model, values, instance)
