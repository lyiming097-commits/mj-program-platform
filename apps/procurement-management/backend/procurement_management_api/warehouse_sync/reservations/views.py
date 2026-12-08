from rest_framework.views import APIView
from rest_framework import serializers
from ...shared.serializers import CommandSerializer, StrictSerializer
from ...shared.views import validated, item_response
from ...access.queries import context
from ...access.permissions import visible_tasks
from ...shared.errors import require
from .preview import preview_stock


class StockPreviewInput(CommandSerializer):
    productId = serializers.UUIDField()
    splitKey = serializers.CharField(max_length=128, allow_blank=True, default='')
    warehouseIds = serializers.ListField(child=serializers.CharField(max_length=64), max_length=200, default=list)


class StockPreview(APIView):
    def post(self, request, pk):
        ctx = context(request)
        task = visible_tasks(ctx).filter(pk=pk).first()
        require(task, '对象不存在或无权访问', status=404)
        result, *_ = preview_stock(ctx, task, validated(StockPreviewInput, request))
        return item_response(result)


class CancelOwnerInput(StrictSerializer):
    ownerKey = serializers.CharField(max_length=160)
    version = serializers.IntegerField(min_value=1)


class CancelInput(CommandSerializer):
    operationId = serializers.UUIDField()
    ledgerId = serializers.UUIDField()
    companyId = serializers.CharField(max_length=64)
    owners = serializers.ListField(child=CancelOwnerInput(), min_length=1, max_length=200)
    reason = serializers.CharField(max_length=2000)


class CancelReservations(APIView):
    def post(self, request, pk):
        ctx = context(request)
        task = visible_tasks(ctx).filter(pk=pk).first()
        require(task, '对象不存在或无权访问', status=404)
        from .cancellation import cancel
        return item_response(cancel(ctx, task, validated(CancelInput, request)))
