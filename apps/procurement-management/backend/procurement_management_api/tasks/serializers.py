from rest_framework import serializers
from ..shared.serializers import StrictSerializer, CommandSerializer
from .flow_nodes import NODE_IDS


class AssignmentInput(StrictSerializer):
    supply = serializers.ChoiceField(choices=["buy", "make", "outsource"], required=False)
    productId = serializers.UUIDField()
    purchaserUserId = serializers.CharField(max_length=64)


class ReviewInput(CommandSerializer):
    issues = serializers.ListField(child=serializers.JSONField(), max_length=100, required=False, default=list)
    operationId = serializers.UUIDField(required=False)
    decision = serializers.ChoiceField(choices=["approve", "return"])
    sourceSignature = serializers.CharField(max_length=128)
    ownerUserId = serializers.CharField(read_only=True)  # Ignored legacy input.
    assignments = AssignmentInput(many=True, max_length=500, default=list)
    note = serializers.CharField(max_length=2000, allow_blank=True, default="")

class ReceiptAssignmentInput(StrictSerializer):
    productId = serializers.UUIDField()
    purchaserUserId = serializers.CharField(max_length=64)


class ReceiveInput(CommandSerializer):
    operationId = serializers.UUIDField(required=False)
    ownerUserId = serializers.CharField(read_only=True)  # Ignored legacy input.
    productIds = serializers.ListField(child=serializers.UUIDField(), max_length=500, required=False)
    assignments = ReceiptAssignmentInput(many=True, min_length=1, max_length=500, required=False)
    reassignments = ReceiptAssignmentInput(many=True, min_length=1, max_length=500, required=False)
    note = serializers.CharField(max_length=2000, allow_blank=True, default="")
    sourceSignature = serializers.CharField(max_length=128)
    confirmedDeliveryDate = serializers.DateField(required=False)


class SourceChangeInput(CommandSerializer):
    issues = serializers.ListField(child=serializers.JSONField(), max_length=100, required=False, default=list)
    operationId = serializers.UUIDField(required=False)
    sourceSignature = serializers.CharField(max_length=128)
    note = serializers.CharField(max_length=2000)


class AssignmentsInput(CommandSerializer):
    ownerUserId = serializers.CharField(read_only=True)  # Ignored legacy input.
    assignments = AssignmentInput(many=True, max_length=500)


class ExecutionOperationInput(CommandSerializer):
    ownerUserId = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    resultObject = serializers.JSONField(required=False, allow_null=True, default=None)
    status = serializers.ChoiceField(choices=["pending", "processing", "completed", "blocked"])
    note = serializers.CharField(max_length=4000, required=False, allow_blank=True, default="")


class NodeRecordInput(CommandSerializer):
    operationId = serializers.UUIDField(required=False)
    nodeId = serializers.ChoiceField(choices=[*NODE_IDS, "request", "bom", "contract", "approval", "inspection"])
    kind = serializers.CharField(max_length=32, default="note")
    note = serializers.CharField(max_length=4000, required=False, allow_blank=True, default="")
    resultObject = serializers.JSONField(required=False, default=dict)
    attachmentIds = serializers.ListField(child=serializers.UUIDField(), max_length=100, required=False, default=list)


class ArchiveInput(CommandSerializer):
    operationId = serializers.UUIDField(required=False)
    archiveVersion = serializers.IntegerField(min_value=1, required=False, allow_null=True, default=None)
    checklist = serializers.ListField(child=serializers.JSONField(), max_length=100, required=False, default=list)
    conclusion = serializers.CharField(max_length=4000, required=False, allow_blank=True, default="")
    status = serializers.ChoiceField(choices=["pending", "processing", "completed"])
    attachmentIds = serializers.ListField(child=serializers.UUIDField(), max_length=100, required=False, default=list)
