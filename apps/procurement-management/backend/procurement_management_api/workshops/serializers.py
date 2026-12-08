from ..shared.serializers import Price
from rest_framework import serializers as s
from ..shared.serializers import StrictSerializer, CommandSerializer, ExactDecimal, Quantity
from .feeding_inputs import FeedingSelection


class Command(CommandSerializer):
    operationId = s.UUIDField()


class RouteStepSelection(StrictSerializer):
    processCode = s.ChoiceField(choices=['sheet_cut', 'sheet_bend', 'sheet_hardware', 'sheet_weld', 'sheet_polish', 'sheet_coat', 'wood', 'assembly'])


class RouteSelection(StrictSerializer):
    lineId = s.UUIDField()
    steps = RouteStepSelection(many=True, allow_empty=False, max_length=64)


class ArrivalSelection(StrictSerializer):
    targetId = s.UUIDField()
    arrivalDate = s.DateField(allow_null=True)


class CoverageConfirmation(StrictSerializer):
    coverageSignature = s.CharField(max_length=64, required=False)
    arrivalDates = ArrivalSelection(many=True, required=False, max_length=1000)

    def validate_arrivalDates(self, rows):
        if len({row['targetId'] for row in rows}) != len(rows):
            raise s.ValidationError('同一生产行的到料日期不能重复')
        return rows




class FeedingCommand(Command, CoverageConfirmation):
    feedingPlan = FeedingSelection(many=True, required=False, default=list)




class Report(Command):
    operationIndex = s.IntegerField(min_value=0)
    quantity = Quantity(min_value='0.000001', required=False, allow_null=True)
    workerUserId = s.CharField(max_length=64)
    wageMode = s.ChoiceField(choices=["", "time", "piece"], default="")
    hours = ExactDecimal(min_value=0, default=0)
    rate = Price(min_value=0, default=0)
    note = s.CharField(max_length=2000, allow_blank=True, default="")
    occurredAt = s.DateTimeField(required=False)


class Handoff(Command):
    decision = s.ChoiceField(choices=["accept", "rework"])
    recipientUserId = s.CharField(max_length=64)
    reworkFrom = s.IntegerField(min_value=0, default=0)
    note = s.CharField(max_length=2000, allow_blank=True, default="")
    occurredAt = s.DateTimeField(required=False)










class Receipt(Command):
    receiptId = s.UUIDField()
