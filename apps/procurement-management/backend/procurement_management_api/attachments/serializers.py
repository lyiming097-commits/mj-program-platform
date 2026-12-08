from rest_framework import serializers
from ..shared.serializers import CommandSerializer


class UploadInput(CommandSerializer):
    operationId = serializers.UUIDField(required=False)
    objectType = serializers.ChoiceField(
        choices=[
            "supplier-agreement",
            "demand",
            "task",
            "purchase",
            "contract",
            "return",
            "production",
            "bomRun",
            "invoice",
            "expense",
            "payment",
            "payment-draft",
            "adjustment",
            "refund",
            "task-node-record",
            "task-archive",
        ]
    )
    objectId = serializers.UUIDField()
    file = serializers.FileField(max_length=255)
