from rest_framework import serializers as s

from ...shared.serializers import StrictSerializer, CommandSerializer
from ..serializers import Command, RouteSelection
from ..feeding_inputs import FeedingSelection
from ..production_sheets.serializers import ProductionLineIds


class Scope(StrictSerializer):
    productionLineIds = ProductionLineIds()


class Source(CommandSerializer):
    sourceId = s.UUIDField()
    routeSignature = s.CharField(max_length=64)
    routes = RouteSelection(many=True, allow_empty=False, max_length=1000)
    feedingPlan = FeedingSelection(many=True, required=False, default=list)


class Issue(Command):
    productionLineIds = ProductionLineIds()
    sources = Source(many=True, allow_empty=False, max_length=1000)
