from django.db import transaction
from rest_framework import serializers as s
from rest_framework.views import APIView
from ..access.queries import context
from ..catalogs.models import Item
from ..shared.errors import require
from ..shared.serializers import StrictSerializer
from ..shared.views import page_response, item_response, validated
from ..audit.services import log
from . import queries
from .sync import enqueue, _state


class Materials(APIView):
    def get(self,request):
        context(request)
        return page_response(request,queries.listing(request.query_params),queries.serialize)


class Material(APIView):
    def get(self,request,key):
        context(request)
        return item_response(queries.detail(key))


class UnitInput(StrictSerializer):
    expectedVersion=s.IntegerField(min_value=1)
    unit=s.CharField(max_length=32)


class Unit(APIView):
    @transaction.atomic
    def put(self,request,key):
        ctx=context(request);data=validated(UnitInput,request)
        _state()  # Same lock as publication of the source directory.
        row=queries.source_record(key,lock=True)
        require(row.active,'此来源物料已退出自制范围，不能维护新工艺',status=409)
        require(row.row_version==data['expectedVersion'],'物料资料已变化，请重新读取核对',code='VERSION_CONFLICT',status=409)
        require(not row.source_unit or row.source_unit==data['unit'],
                '来源已填写单位，请按来源单位重新关联；不支持自动单位换算',code='PROCESS_UNIT_MISMATCH',status=409)
        before={'itemId':str(row.item_id) if row.item_id else None,'unit':row.local_unit}
        obj,_=Item.objects.get_or_create(code=row.code,unit=data['unit'],defaults={
            'name':row.name,'model':row.specification,'kind':'material','default_supply':'make','origin':'product-archive',
            'external_item_id':str(row.source_id),'created_by_user_id':ctx.user_id})
        require(obj.enabled,'对应单位的工艺物料已停用，请先核对现有配置',status=409)
        row.item=obj;row.local_unit=obj.unit;row.needs_review=False;row.review_reason=''
        row.row_version+=1;row.updated_by_user_id=ctx.user_id;row.save()
        log(ctx,row,'confirm_process_material_unit',{'before':before,'itemId':str(obj.pk),'unit':obj.unit})
        return item_response(queries.detail(key))


class SyncInput(StrictSerializer):
    operationId=s.UUIDField()
    mode=s.ChoiceField(choices=['incremental','full'],default='incremental')


class Sync(APIView):
    def get(self,request):
        context(request)
        return item_response(queries.sync_status())

    def post(self,request):
        ctx=context(request);data=validated(SyncInput,request)
        run=enqueue(ctx.user_id,data['operationId'],data['mode'])
        log(ctx,run,'request_process_material_sync',{'mode':data['mode']})
        return item_response(queries.run_payload(run),status=202)
