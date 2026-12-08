from rest_framework import serializers as s
from rest_framework.views import APIView
from ..access.queries import context
from ..shared.serializers import StrictSerializer
from ..shared.views import item_response, validated
from ..workshops.aps.services import execute
from . import preparation


class Step(StrictSerializer):
    processCode = s.CharField(max_length=32)


class Material(StrictSerializer):
    runLineId = s.UUIDField()
    routePosition = s.IntegerField(min_value=0, max_value=99)


class PrepareInput(StrictSerializer):
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)
    deferConfiguration = s.BooleanField(required=False)
    routeSignature = s.CharField(max_length=64, required=False)
    steps = Step(many=True, allow_empty=True,max_length=64)
    materials = Material(many=True, allow_empty=True,max_length=1000)
    groupId = s.UUIDField(required=False, allow_null=True)

    def validate(self, data):
        if data.get('deferConfiguration'):
            if data['steps'] or data['materials']:
                raise s.ValidationError('暂不配置时请勿提交工序或耗料归属')
        elif not data['steps']:
            raise s.ValidationError('请选择实际工序，或选择暂不配置')
        return data


class Preparation(APIView):
    def get(self, request, pk):
        return item_response(preparation.context(context(request), pk))

    def post(self, request, pk):
        ctx, data = context(request), validated(PrepareInput, request)
        from ..catalogs.models import Ledger
        from ..workspace import workspace_id
        def apply():
            Ledger.objects.select_for_update().get(pk=workspace_id())
            return preparation.prepare(ctx, pk, data)
        return item_response(execute(ctx, 'prepare-received-line:'+str(pk), data, apply))
