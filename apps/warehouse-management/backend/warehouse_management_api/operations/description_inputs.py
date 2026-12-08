from rest_framework import serializers
from ..platform_api.serializers import StrictSerializer, DecimalStringField


class HeaderDescriptionInput(StrictSerializer):
    sourceDocumentTypeName = serializers.CharField(required=False, allow_blank=True, max_length=64)
    sourceDisplay = serializers.CharField(required=False, allow_blank=True, max_length=255)
    documentCategory = serializers.CharField(required=False, allow_blank=True, max_length=64)
    summary = serializers.CharField(required=False, allow_blank=True)
    purpose = serializers.CharField(required=False, allow_blank=True, max_length=500)
    departmentName = serializers.CharField(required=False, allow_blank=True, max_length=255)
    acceptorName = serializers.CharField(required=False, allow_blank=True, max_length=128)
    issuerName = serializers.CharField(required=False, allow_blank=True, max_length=128)
    receiverName = serializers.CharField(required=False, allow_blank=True, max_length=128)
    salespersonName = serializers.CharField(required=False, allow_blank=True, max_length=128)
    custodianName = serializers.CharField(required=False, allow_blank=True, max_length=128)


class LineDescriptionInput(StrictSerializer):
    projectName = serializers.CharField(required=False, allow_blank=True, max_length=255)
    auxiliaryUnit = serializers.CharField(required=False, allow_blank=True, max_length=32)
    conversionRate = DecimalStringField(required=False, allow_null=True)
    auxiliaryQuantity = DecimalStringField(required=False, allow_null=True)
    plannedUnitPrice = DecimalStringField(required=False, allow_null=True, places=6, max_digits=22)
    plannedAmount = DecimalStringField(required=False, allow_null=True, places=6, max_digits=24)
    auxiliaryAttribute = serializers.CharField(required=False, allow_blank=True, max_length=255)
    planningTrackingNo = serializers.CharField(required=False, allow_blank=True, max_length=64)
    costObjectCode = serializers.CharField(required=False, allow_blank=True, max_length=64)
    costObjectName = serializers.CharField(required=False, allow_blank=True, max_length=255)
    productCode = serializers.CharField(required=False, allow_blank=True, max_length=64)
    productName = serializers.CharField(required=False, allow_blank=True, max_length=255)
    productSpecification = serializers.CharField(required=False, allow_blank=True, max_length=255)
    planningMode = serializers.CharField(required=False, allow_blank=True, max_length=64)
    lineNote = serializers.CharField(required=False, allow_blank=True)
