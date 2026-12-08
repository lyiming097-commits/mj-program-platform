from rest_framework import serializers
from ..shared.serializers import StrictSerializer
from .models import ROLES, SCOPES


class RuleSerializer(StrictSerializer):
    role = serializers.ChoiceField(choices=ROLES)
    scopeType = serializers.ChoiceField(choices=SCOPES)
    targetId = serializers.CharField(max_length=64)
    targetName = serializers.CharField(max_length=255, required=False, allow_blank=True)
    sortOrder = serializers.IntegerField(min_value=0, max_value=2147483647, default=0)


class RuleSetSerializer(StrictSerializer):
    revision = serializers.IntegerField(min_value=1)
    orgRevision = serializers.IntegerField(min_value=0)
    items = RuleSerializer(many=True, max_length=2000)
