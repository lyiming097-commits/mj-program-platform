"""Explicit HTTP representations; field names preserve the warehouse API contract."""
from rest_framework import serializers
from ..platform_api.serializers import RecordSerializer, StrictSerializer, StringIdField, DecimalStringField, IsoDateTimeField
from .models import WarehouseCompany


class WarehouseCompanySerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    code = serializers.CharField(read_only=True)
    name = serializers.CharField(read_only=True)
    shortName = serializers.CharField(read_only=True, source='short_name')
    status = serializers.CharField(read_only=True)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = WarehouseCompany
        fields = ('id', 'code', 'name', 'shortName', 'status', 'createdAt', 'updatedAt', 'version')


class WarehouseCompanyInputSerializer(StrictSerializer):
    version = serializers.CharField(required=False, allow_blank=True)
    code = serializers.CharField(required=False, max_length=64)
    name = serializers.CharField(required=False, max_length=255)
    shortName = serializers.CharField(required=False, allow_blank=True, max_length=128)
    status = serializers.CharField(required=False, max_length=16)
