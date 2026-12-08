from rest_framework import serializers
from ..platform_api.serializers import RecordSerializer,StringIdField,DecimalStringField,IsoDateTimeField
from .models import SalesDeliveryPush,SalesDeliveryPushLine


class SalesDeliveryLineSerializer(RecordSerializer):
    id=StringIdField(read_only=True)
    salesRequestLineId=StringIdField(source='sales_request_line_id',read_only=True)
    quantity=DecimalStringField(places=6,read_only=True)

    class Meta:
        model=SalesDeliveryPushLine
        fields=('id','salesRequestLineId','quantity')


class SalesDeliverySerializer(RecordSerializer):
    id=StringIdField(read_only=True)
    companyId=StringIdField(source='company_id',read_only=True)
    pushNo=serializers.CharField(source='push_no',read_only=True)
    sourceRevision=StringIdField(source='source_revision',read_only=True)
    sourceValid=serializers.BooleanField(source='source_valid',read_only=True)
    pushedAt=IsoDateTimeField(source='pushed_at',read_only=True)
    lines=SalesDeliveryLineSerializer(many=True,read_only=True)
    outboundId=serializers.SerializerMethodField()
    status=serializers.SerializerMethodField()

    class Meta:
        model=SalesDeliveryPush
        fields=('companyId','id','pushNo','sourceRevision','sourceValid','pushedAt','note','lines','outboundId','status')

    def get_outboundId(self,row):
        doc=getattr(row,'outbound_order',None)
        return str(doc.pk) if doc else None

    def get_status(self,row):
        doc=getattr(row,'outbound_order',None)
        return doc.status if doc else '待仓库审核'
