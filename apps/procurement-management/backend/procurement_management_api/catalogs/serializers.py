from rest_framework import serializers

from ..shared.serializers import StrictSerializer


class LedgerCreateInput(StrictSerializer):
    code = serializers.CharField(max_length=64, min_length=1, trim_whitespace=True)
    subjectId = serializers.CharField(max_length=128, min_length=1, trim_whitespace=True)
    enabled = serializers.BooleanField(required=False, default=True)


class LedgerUpdateInput(StrictSerializer):
    expectedVersion = serializers.IntegerField(min_value=1)
    code = serializers.CharField(max_length=64, min_length=1, required=False, trim_whitespace=True)
    subjectId = serializers.CharField(max_length=128, min_length=1, required=False, trim_whitespace=True)
    enabled = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not any(key in attrs for key in ("code", "subjectId", "enabled")):
            raise serializers.ValidationError("至少提交一项账套字段")
        return attrs
