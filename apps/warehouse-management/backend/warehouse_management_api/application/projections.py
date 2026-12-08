"""Flat domain snapshots used by business queries and configuration commands."""
import re
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from django.db import models


def camel(value):
    parts = value.split("_")
    return parts[0] + "".join(part.title() for part in parts[1:])


def json_value(value, places=None):
    if isinstance(value, Decimal):
        return format(value, f".{places}f") if places is not None else str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    return value


def record_values(instance):
    from ..companies.scope import company_of
    result = {}
    for field in instance._meta.concrete_fields:
        value = getattr(instance, field.attname)
        key = camel(field.attname)
        if field.primary_key or field.is_relation or field.name in ("revision", "row_version"):
            result[key] = str(value) if value is not None else None
        else:
            result[key] = json_value(value, getattr(field, "decimal_places", None))
    if hasattr(instance, "updated_at"):
        result["version"] = instance.updated_at.isoformat()
    company = company_of(instance)
    if company:
        result.update(companyId=str(company.pk), companyName=company.name, companyCode=company.code)
    return result
