import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from rest_framework import serializers


def camel(key):
    return re.sub(r"_([a-z])", lambda m: m[1].upper(), key)


def wire(value):
    if isinstance(value, (uuid.UUID, Decimal)):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {camel(k): wire(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [wire(v) for v in value]
    return value


def record(obj, *, exclude=()):
    """Read-only projection; input always goes through explicit command serializers."""
    result = {
        f.attname: getattr(obj, f.attname)
        for f in obj._meta.concrete_fields
        if f.attname not in exclude
    }
    for field in obj._meta.concrete_fields:
        value = result.get(field.attname)
        if isinstance(value, Decimal) and hasattr(field, 'decimal_places'):
            result[field.attname] = format(value, f'.{field.decimal_places}f')
    if "row_version" in result:
        result["version"] = str(result.pop("row_version"))
    return wire(result)


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict):
            raise serializers.ValidationError("必须提交 JSON 对象")
        unknown = set(data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError(
                {key: "不允许写入此字段" for key in sorted(unknown)}
            )
        return super().to_internal_value(data)


class CommandSerializer(StrictSerializer):
    expectedVersion = serializers.IntegerField(min_value=1)


class NoteCommand(CommandSerializer):
    note = serializers.CharField(max_length=2000)


class ExactDecimal(serializers.DecimalField):
    precision, digits = 4, 20
    def __init__(self, **kwargs):
        for bound in ("min_value", "max_value", "default"):
            if bound in kwargs and kwargs[bound] is not None:
                kwargs[bound] = Decimal(str(kwargs[bound]))
        super().__init__(max_digits=self.digits, decimal_places=self.precision, **kwargs)

    def to_internal_value(self, value):
        if not isinstance(value, str):
            raise serializers.ValidationError("精确数量及金额必须用字符串传输")
        return super().to_internal_value(value)


class Quantity(ExactDecimal):
    precision, digits = 6, 22


class Money(ExactDecimal):
    precision, digits = 6, 24

    def to_internal_value(self, value):
        if not isinstance(value, str):
            raise serializers.ValidationError("精确数量及金额必须用字符串传输")
        if not re.fullmatch(r'-?\d+(?:\.\d+)?', value.strip()):
            raise serializers.ValidationError("金额必须为普通十进制数字，最多六位小数")
        # Permit lossless old/source values such as 313.9200000000.
        if re.fullmatch(r'-?\d+(?:\.\d+)?', value.strip()):
            value = value.strip().rstrip('0').rstrip('.') if '.' in value else value.strip()
        return super().to_internal_value(value)

    def __init__(self, **kwargs):
        for bound in ("min_value", "max_value", "default"):
            if bound in kwargs and kwargs[bound] is not None:
                kwargs[bound] = Decimal(str(kwargs[bound]))
        serializers.DecimalField.__init__(
            self, max_digits=self.digits, decimal_places=self.precision, **kwargs
        )


class Price(Money):
    digits = 22
