"""DRF adapter for the domain's batched workflow read facts."""
from rest_framework import serializers
from .read_models import prefetch_workflow_rows


class WorkflowListSerializer(serializers.ListSerializer):
    def to_representation(self, data):
        return super().to_representation(prefetch_workflow_rows(data))
