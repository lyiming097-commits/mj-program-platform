from rest_framework import serializers

from ..shared.serializers import StrictSerializer


class MaterialReassignmentInput(StrictSerializer):
    previewToken = serializers.CharField(max_length=4000, allow_blank=True, default="")
    receivers = serializers.DictField(child=serializers.CharField(max_length=64), default=dict)


class GlobalSettingsInput(StrictSerializer):
    expectedVersion = serializers.IntegerField(min_value=0)
    data = serializers.JSONField()
    materialReassignment = MaterialReassignmentInput(required=False, default=dict)
