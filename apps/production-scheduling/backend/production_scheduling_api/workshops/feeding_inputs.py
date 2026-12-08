from rest_framework import serializers as s
from ..shared.serializers import StrictSerializer, Quantity


class FeedingSelection(StrictSerializer):
    ownerId = s.UUIDField()
    runLineId = s.UUIDField()
    sourceSignature = s.CharField(max_length=128)
    workshopCode = s.ChoiceField(choices=['sheet', 'wood', 'assembly', 'electronics'])
    targetId = s.UUIDField(required=False)
    routeSegment = s.IntegerField(min_value=0, required=False)
    totalQuantity = Quantity(min_value='0.000001')
