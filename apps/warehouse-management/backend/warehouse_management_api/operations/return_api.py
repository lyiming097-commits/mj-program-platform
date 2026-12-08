from rest_framework import serializers
from rest_framework.decorators import action
from ..platform_api.serializers import RecordSerializer, StringIdField, DecimalStringField, IsoDateTimeField, StrictSerializer
from ..platform_api.actor import actor_from_request
from .base_views import OperationViewSet
from .workflow_contract import WorkflowRecordSerializer
from .commands import DocumentInput
from .models import PurchaseReturn, PurchaseReturnLine, PurchaseReturnEvent
from ..application.purchase_returns import create_purchase_return, handoff_purchase_return, confirm_purchase_return
from .printing import DocumentPrintActions
from .list_serialization import WorkflowListSerializer


class ReturnLineInput(StrictSerializer):
    inboundLineId=StringIdField()
    balanceId=StringIdField(required=False)
    quantity=DecimalStringField()


class ReturnInput(DocumentInput):
    inboundId=StringIdField()
    returnType=serializers.ChoiceField(choices=['未入库不合格','入库后退货'])
    lines=ReturnLineInput(many=True)


class ReturnLineSerializer(RecordSerializer):
    id=StringIdField()
    inboundLineId=StringIdField(source='original_inbound_line_id')
    balanceId=StringIdField(source='balance_id')
    materialCode=serializers.CharField(source='original_inbound_line.material_code')
    materialName=serializers.CharField(source='original_inbound_line.material_name')
    quantity=DecimalStringField()
    materialId=StringIdField(source='original_inbound_line.material_id')
    specification=serializers.CharField(source='original_inbound_line.specification')
    unit=serializers.CharField(source='original_inbound_line.unit')

    def to_representation(self, instance):
        result=super().to_representation(instance)
        original=instance.original_inbound_line
        location=instance.balance.location if instance.balance_id else original.location
        warehouse=instance.balance.warehouse if instance.balance_id else original.inbound_order.warehouse
        result.update(warehouseId=str(warehouse.pk), warehouseName=warehouse.name,
            locationId=str(location.pk) if location else None, locationCode=location.code if location else '',
            batchNo=instance.balance.lot.batch_no if instance.balance_id else original.batch_no)
        return result
    class Meta:
        model=PurchaseReturnLine
        fields=('id','inboundLineId','balanceId','materialId','materialCode','materialName','specification','unit','quantity')


class ReturnEventSerializer(RecordSerializer):
    id=StringIdField()
    occurredAt=IsoDateTimeField(source='occurred_at')
    actorName=serializers.CharField(source='actor_name')
    effectiveUserName=serializers.CharField(source='effective_user_name')
    class Meta:
        model=PurchaseReturnEvent
        fields=('id','occurredAt','actorName','effectiveUserName','text')


class PurchaseReturnSerializer(WorkflowRecordSerializer):
    id=StringIdField()
    documentNo=serializers.CharField(source='document_no')
    inboundId=StringIdField(source='original_inbound_id')
    purchaseOrderId=StringIdField(source='purchase_order_id')
    outboundId=StringIdField(source='outbound_order_id')
    returnType=serializers.CharField(source='return_type')
    documentDate=serializers.DateField(source='document_date')
    ownerName=serializers.CharField(source='owner_name')
    totalQuantity=DecimalStringField(source='total_quantity')
    version=IsoDateTimeField(source='updated_at')
    lines=ReturnLineSerializer(many=True)
    events=ReturnEventSerializer(many=True)
    purchaseOrderNo=serializers.CharField(source='purchase_order.document_no')
    inboundNo=serializers.CharField(source='original_inbound.document_no')
    outboundNo=serializers.CharField(source='outbound_order.document_no',default='')
    supplierName=serializers.CharField(source='purchase_order.supplier_name')
    class Meta:
        model=PurchaseReturn
        list_serializer_class=WorkflowListSerializer
        fields=('id','documentNo','inboundId','purchaseOrderId','outboundId','purchaseOrderNo','inboundNo','outboundNo','supplierName','returnType','documentDate','ownerName','totalQuantity','status','note','version','lines','events')


class PurchaseReturnViewSet(DocumentPrintActions, OperationViewSet):
    queryset=PurchaseReturn.objects.all()
    serializer_class=PurchaseReturnSerializer
    input_serializer_class=ReturnInput
    create_command=staticmethod(create_purchase_return)
    # Return evidence remains immutable once created, including pending handoff.
    http_method_names=['get','post','head','options']

    @action(detail=True,methods=['post'])
    def handoff(self,request,pk=None):
        return self.command_response(handoff_purchase_return(pk,self.command_data(),actor=actor_from_request(request)))

    @action(detail=True,methods=['post'],url_path='confirm-return')
    def confirm_return(self,request,pk=None):
        return self.command_response(confirm_purchase_return(pk,self.command_data(),actor=actor_from_request(request)))
