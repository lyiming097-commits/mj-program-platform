from rest_framework import serializers
from ..platform_api.serializers import RecordSerializer, StringIdField, DecimalStringField, IsoDateTimeField
from ..platform_api.viewsets import WarehouseReadOnlyViewSet
from .models import OutsourcedOrder, OutsourcedOrderLine, OutsourcedFeedingLine
from .selectors.progress import line_progress
from .selectors.read_optimization import SourceReadQueryMixin
from .eligibility_serializers import WarehouseSourceSerializer, SourceListSerializer


class OutsourcedLineSerializer(RecordSerializer):
    id=StringIdField(read_only=True)
    materialId=StringIdField(source='material_id',read_only=True)
    materialCode=serializers.CharField(source='material_code',read_only=True)
    materialName=serializers.CharField(source='material_name',read_only=True)
    orderedQuantity=DecimalStringField(source='ordered_quantity',read_only=True)
    unitPrice=DecimalStringField(source='unit_price',places=6,read_only=True)
    progress=serializers.SerializerMethodField()
    class Meta:
        model=OutsourcedOrderLine
        fields=('id','materialId','materialCode','materialName','specification','unit','orderedQuantity','unitPrice','progress')
    def get_progress(self,instance):return line_progress('outsourced',instance)


class OutsourcedFeedingSerializer(RecordSerializer):
    id=StringIdField(read_only=True)
    materialId=StringIdField(source='material_id',read_only=True)
    materialCode=serializers.CharField(source='material.code',read_only=True)
    materialName=serializers.CharField(source='material.name',read_only=True)
    class Meta:
        model=OutsourcedFeedingLine
        fields=('id','materialId','materialCode','materialName','unit','note')


class OutsourcedOrderSerializer(WarehouseSourceSerializer):
    feedingLines=OutsourcedFeedingSerializer(source='feeding_lines',many=True,read_only=True)
    id=StringIdField(read_only=True)
    documentNo=serializers.CharField(source='document_no',read_only=True)
    supplierName=serializers.CharField(source='supplier_name',read_only=True)
    orderDate=serializers.DateField(source='order_date',read_only=True)
    dueDate=serializers.DateField(source='due_date',read_only=True)
    sourceValid=serializers.BooleanField(source='source_valid',read_only=True)
    sourceApprovalFlag=serializers.BooleanField(source='source_approval_flag',read_only=True)
    sourceClosedFlag=serializers.BooleanField(source='source_closed_flag',read_only=True)
    ownerName=serializers.CharField(source='owner_name',read_only=True)
    version=IsoDateTimeField(source='updated_at',read_only=True)
    lines=OutsourcedLineSerializer(many=True,read_only=True)
    class Meta:
        model=OutsourcedOrder
        list_serializer_class=SourceListSerializer
        fields=('feedingLines','id','documentNo','supplierName','orderDate','dueDate','sourceValid','sourceApprovalFlag','sourceClosedFlag','ownerName','note','revision','version','lines')


class OutsourcedOrderViewSet(SourceReadQueryMixin, WarehouseReadOnlyViewSet):
    queryset=OutsourcedOrder.objects.all()
    serializer_class=OutsourcedOrderSerializer
