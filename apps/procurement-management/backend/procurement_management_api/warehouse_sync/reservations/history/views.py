from rest_framework import serializers
from rest_framework.views import APIView
from ....access.queries import context, require_admin
from ....shared.serializers import StrictSerializer
from ....shared.views import validated, item_response
from ....shared.errors import require
from ..models import WarehouseReservationCommand
from ..state import representation
from .audit import audit
from .cutover import start, resume


class ScopeInput(StrictSerializer):
    ledgerIds = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=100)


class CutoverInput(ScopeInput):
    operationId = serializers.UUIDField()
    auditSignature = serializers.CharField(min_length=64, max_length=64)


class HistoricalAudit(APIView):
    def post(self, request):
        # Explicit read-only POST supports a concrete multi-ledger query body.
        require_admin(request)
        context(request).require_business()
        return item_response(audit(validated(ScopeInput, request)['ledgerIds']))


class HistoricalCutover(APIView):
    def post(self, request):
        require_admin(request)
        ctx, data = context(request), validated(CutoverInput, request)
        return item_response(start(ctx, str(data['operationId']), data['ledgerIds'], data['auditSignature']))


class HistoricalCommand(APIView):
    def get(self, request, pk):
        require_admin(request)
        context(request).require_business()
        row = WarehouseReservationCommand.objects.filter(pk=pk, operation='historical-cutover').first()
        require(row, '历史切换命令不存在', status=404)
        return item_response(representation(row))

    def post(self, request, pk):
        require_admin(request)
        context(request).require_business()
        require(WarehouseReservationCommand.objects.filter(pk=pk, operation='historical-cutover').exists(), '历史切换命令不存在', status=404)
        return item_response(resume(pk))
