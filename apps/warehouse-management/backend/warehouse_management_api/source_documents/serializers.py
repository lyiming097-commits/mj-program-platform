"""Explicit HTTP representations; field names preserve the warehouse API contract."""
from rest_framework import serializers
from ..platform_api.serializers import RecordSerializer, StrictSerializer, StringIdField, DecimalStringField, IsoDateTimeField
from .models import PurchaseOrder, PurchaseOrderLine, PurchaseOrderWarehouseScope, ProductionTask, ProductionOutputLine, ProductionFeedingLine, SalesRequest, SalesRequestLine, SalesRequestApproval

from .selectors.progress import line_progress
from .selectors.read_optimization import ordered_related
from .eligibility_serializers import WarehouseSourceSerializer, SourceListSerializer


class PurchaseOrderSerializer(WarehouseSourceSerializer):
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    documentNo = serializers.CharField(read_only=True, source='document_no')
    taskNo = serializers.CharField(read_only=True, source='task_no')
    supplierExternalId = serializers.CharField(read_only=True, source='supplier_external_id')
    supplierName = serializers.CharField(read_only=True, source='supplier_name')
    orderDate = serializers.DateField(read_only=True, source='order_date')
    dueDate = serializers.DateField(read_only=True, source='due_date')
    buyerUserId = serializers.CharField(read_only=True, source='buyer_user_id')
    buyerName = serializers.CharField(read_only=True, source='buyer_name')
    sourceApprovalFlag = serializers.BooleanField(read_only=True, source='source_approval_flag')
    sourceClosedFlag = serializers.BooleanField(read_only=True, source='source_closed_flag')
    note = serializers.CharField(read_only=True)
    sourceDocumentId = serializers.CharField(read_only=True, source='source_document_id')
    sourceValid = serializers.BooleanField(read_only=True, source='source_valid')
    businessDomain = serializers.CharField(read_only=True, source='business_domain')
    departmentId = serializers.CharField(read_only=True, source='department_id')
    ownerUserId = serializers.CharField(read_only=True, source='owner_user_id')
    createdById = serializers.CharField(read_only=True, source='created_by_id')
    createdByName = serializers.CharField(read_only=True, source='created_by_name')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)
    lines = serializers.SerializerMethodField()
    warehouseIds = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseOrder
        list_serializer_class = SourceListSerializer
        fields = ('companyId', 'id', 'documentNo', 'taskNo', 'supplierExternalId', 'supplierName', 'orderDate', 'dueDate', 'buyerUserId', 'buyerName', 'sourceApprovalFlag', 'sourceClosedFlag', 'note', 'sourceDocumentId', 'sourceValid', 'businessDomain', 'departmentId', 'ownerUserId', 'createdById', 'createdByName', 'createdAt', 'updatedAt', 'version', 'lines', 'warehouseIds')

    def get_lines(self, instance):
        return PurchaseOrderLineSerializer(ordered_related(instance, 'lines', 'line_no', 'pk'), many=True).data

    def get_warehouseIds(self, instance):
        return [str(row.warehouse_id) for row in instance.warehouse_scopes.all()]

class PurchaseOrderLineSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    purchaseOrderId = StringIdField(read_only=True, source='purchase_order_id')
    lineNo = serializers.IntegerField(read_only=True, source='line_no')
    sourceLineId = serializers.CharField(read_only=True, source='source_line_id')
    materialId = StringIdField(read_only=True, source='material_id')
    materialCode = serializers.CharField(read_only=True, source='material_code')
    materialName = serializers.CharField(read_only=True, source='material_name')
    specification = serializers.CharField(read_only=True)
    unit = serializers.CharField(read_only=True)
    orderedQuantity = DecimalStringField(read_only=True, source='ordered_quantity', places=6)
    historicalReceivedQuantity = DecimalStringField(read_only=True, source='historical_received_quantity', places=6)
    sourceUnreceivedQuantity = DecimalStringField(read_only=True, source='source_unreceived_quantity', places=6)
    unitPrice = DecimalStringField(read_only=True, source='unit_price', places=6)
    taxInclusiveUnitPrice = DecimalStringField(read_only=True, source='tax_inclusive_unit_price', places=6)
    priceTaxTotal = DecimalStringField(read_only=True, source='price_tax_total', places=6)
    projectExternalId = serializers.CharField(read_only=True, source='project_external_id')
    projectName = serializers.CharField(read_only=True, source='project_name')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)
    progress = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseOrderLine
        fields = ('id', 'purchaseOrderId', 'lineNo', 'sourceLineId', 'materialId', 'materialCode', 'materialName', 'specification', 'unit', 'orderedQuantity', 'historicalReceivedQuantity', 'sourceUnreceivedQuantity', 'unitPrice', 'taxInclusiveUnitPrice', 'priceTaxTotal', 'projectExternalId', 'projectName', 'createdAt', 'updatedAt', 'version', 'progress')

    def get_progress(self, instance):
        return line_progress('purchase', instance)

class PurchaseOrderWarehouseScopeSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    purchaseOrderId = StringIdField(read_only=True, source='purchase_order_id')
    warehouseId = StringIdField(read_only=True, source='warehouse_id')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')

    class Meta:
        model = PurchaseOrderWarehouseScope
        fields = ('id', 'purchaseOrderId', 'warehouseId', 'createdAt')

class ProductionTaskSerializer(WarehouseSourceSerializer):
    feedingSourceValid = serializers.BooleanField(read_only=True, source='feeding_source_valid')
    receiptSourceValid = serializers.BooleanField(read_only=True, source='receipt_source_valid')
    feedingManaged = serializers.SerializerMethodField()

    def get_feedingManaged(self, instance):
        return any(line.reservation_basis for line in instance.feeding_lines.all())

    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    taskNo = serializers.CharField(read_only=True, source='task_no')
    workshopExternalId = serializers.CharField(read_only=True, source='workshop_external_id')
    workshopName = serializers.CharField(read_only=True, source='workshop_name')
    taskDate = serializers.DateField(read_only=True, source='task_date')
    dueDate = serializers.DateField(read_only=True, source='due_date')
    ownerUserId = serializers.CharField(read_only=True, source='owner_user_id')
    ownerName = serializers.CharField(read_only=True, source='owner_name')
    sourceDocumentStatus = serializers.CharField(read_only=True, source='source_document_status')
    sourceExecutionStatus = serializers.CharField(read_only=True, source='source_execution_status')
    sourceRequisitionStatus = serializers.CharField(read_only=True, source='source_requisition_status')
    releasedDate = serializers.DateField(read_only=True, source='released_date')
    releasedByUserId = serializers.CharField(read_only=True, source='released_by_user_id')
    releasedByName = serializers.CharField(read_only=True, source='released_by_name')
    closedDate = serializers.DateField(read_only=True, source='closed_date')
    closedByUserId = serializers.CharField(read_only=True, source='closed_by_user_id')
    closedByName = serializers.CharField(read_only=True, source='closed_by_name')
    planCategory = serializers.CharField(read_only=True, source='plan_category')
    sourceType = serializers.CharField(read_only=True, source='source_type')
    bomCategory = serializers.CharField(read_only=True, source='bom_category')
    note = serializers.CharField(read_only=True)
    sourceDocumentId = serializers.CharField(read_only=True, source='source_document_id')
    sourceValid = serializers.BooleanField(read_only=True, source='source_valid')
    businessDomain = serializers.CharField(read_only=True, source='business_domain')
    departmentId = serializers.CharField(read_only=True, source='department_id')
    createdById = serializers.CharField(read_only=True, source='created_by_id')
    createdByName = serializers.CharField(read_only=True, source='created_by_name')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)
    lines = serializers.SerializerMethodField()
    feedingLines = serializers.SerializerMethodField()

    class Meta:
        model = ProductionTask
        fields = ('feedingManaged', 'feedingSourceValid', 'receiptSourceValid', 'companyId', 'id', 'taskNo', 'workshopExternalId', 'workshopName', 'taskDate', 'dueDate', 'ownerUserId', 'ownerName', 'sourceDocumentStatus', 'sourceExecutionStatus', 'sourceRequisitionStatus', 'releasedDate', 'releasedByUserId', 'releasedByName', 'closedDate', 'closedByUserId', 'closedByName', 'planCategory', 'sourceType', 'bomCategory', 'note', 'sourceDocumentId', 'sourceValid', 'businessDomain', 'departmentId', 'createdById', 'createdByName', 'createdAt', 'updatedAt', 'version', 'lines', 'feedingLines')

    def get_lines(self, instance):
        return ProductionOutputLineSerializer(ordered_related(instance, 'output_lines', 'line_no', 'pk'), many=True).data

    def get_feedingLines(self, instance):
        return ProductionFeedingLineSerializer(ordered_related(instance, 'feeding_lines', 'line_no', 'pk'), many=True).data

class ProductionOutputLineSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    productionTaskId = StringIdField(read_only=True, source='production_task_id')
    lineNo = serializers.IntegerField(read_only=True, source='line_no')
    sourceLineId = serializers.CharField(read_only=True, source='source_line_id')
    materialId = StringIdField(read_only=True, source='material_id')
    materialCode = serializers.CharField(read_only=True, source='material_code')
    materialName = serializers.CharField(read_only=True, source='material_name')
    specification = serializers.CharField(read_only=True)
    unit = serializers.CharField(read_only=True)
    plannedQuantity = DecimalStringField(read_only=True, source='planned_quantity', places=6)
    historicalQualifiedReceivedQuantity = DecimalStringField(read_only=True, source='historical_qualified_received_quantity', places=6)
    sourceUnreceivedQuantity = DecimalStringField(read_only=True, source='source_unreceived_quantity', places=6)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)
    progress = serializers.SerializerMethodField()

    class Meta:
        model = ProductionOutputLine
        fields = ('id', 'productionTaskId', 'lineNo', 'sourceLineId', 'materialId', 'materialCode', 'materialName', 'specification', 'unit', 'plannedQuantity', 'historicalQualifiedReceivedQuantity', 'sourceUnreceivedQuantity', 'createdAt', 'updatedAt', 'version', 'progress')

    def get_progress(self, instance):
        return line_progress('production_output', instance)

class ProductionFeedingLineSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    productionTaskId = StringIdField(read_only=True, source='production_task_id')
    lineNo = serializers.IntegerField(read_only=True, source='line_no')
    sourceLineId = serializers.CharField(read_only=True, source='source_line_id')
    materialId = StringIdField(read_only=True, source='material_id')
    materialCode = serializers.CharField(read_only=True, source='material_code')
    materialName = serializers.CharField(read_only=True, source='material_name')
    specification = serializers.CharField(read_only=True)
    unit = serializers.CharField(read_only=True)
    plannedQuantity = DecimalStringField(read_only=True, source='planned_quantity', places=6)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)
    progress = serializers.SerializerMethodField()

    class Meta:
        model = ProductionFeedingLine
        fields = ('id', 'productionTaskId', 'lineNo', 'sourceLineId', 'materialId', 'materialCode', 'materialName', 'specification', 'unit', 'plannedQuantity', 'createdAt', 'updatedAt', 'version', 'progress')

    def get_progress(self, instance):
        return line_progress('production_feeding', instance)

class SalesRequestSerializer(WarehouseSourceSerializer):
    deliveryPushes = serializers.SerializerMethodField()

    def get_deliveryPushes(self,instance):
        from .delivery_serializers import SalesDeliverySerializer
        return SalesDeliverySerializer(ordered_related(instance, 'delivery_pushes', 'pushed_at', 'pk'),many=True).data
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    requestNo = serializers.CharField(read_only=True, source='request_no')
    salesOrderNo = serializers.CharField(read_only=True, source='sales_order_no')
    customerExternalId = serializers.CharField(read_only=True, source='customer_external_id')
    customerName = serializers.CharField(read_only=True, source='customer_name')
    applicantUserId = serializers.CharField(read_only=True, source='applicant_user_id')
    applicantName = serializers.CharField(read_only=True, source='applicant_name')
    requestDate = serializers.DateField(read_only=True, source='request_date')
    currentApprovalStatus = serializers.CharField(read_only=True, source='current_approval_status')
    sourceDocumentId = serializers.CharField(read_only=True, source='source_document_id')
    sourceValid = serializers.BooleanField(read_only=True, source='source_valid')
    revision = StringIdField(read_only=True)
    businessDomain = serializers.CharField(read_only=True, source='business_domain')
    departmentId = serializers.CharField(read_only=True, source='department_id')
    ownerUserId = serializers.CharField(read_only=True, source='owner_user_id')
    createdById = serializers.CharField(read_only=True, source='created_by_id')
    createdByName = serializers.CharField(read_only=True, source='created_by_name')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)
    lines = serializers.SerializerMethodField()
    currentApproval = serializers.SerializerMethodField()

    class Meta:
        model = SalesRequest
        fields = ('deliveryPushes', 'companyId', 'id', 'requestNo', 'salesOrderNo', 'customerExternalId', 'customerName', 'applicantUserId', 'applicantName', 'requestDate', 'currentApprovalStatus', 'sourceDocumentId', 'sourceValid', 'revision', 'businessDomain', 'departmentId', 'ownerUserId', 'createdById', 'createdByName', 'createdAt', 'updatedAt', 'version', 'lines', 'currentApproval')

    def get_lines(self, instance):
        return SalesRequestLineSerializer(ordered_related(instance, 'lines', 'line_no', 'pk'), many=True).data

    def get_currentApproval(self, instance):
        row = next((row for row in instance.approvals.all() if row.revision == instance.revision), None)
        return SalesRequestApprovalSerializer(row).data if row else None

class SalesRequestLineSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    salesRequestId = StringIdField(read_only=True, source='sales_request_id')
    lineNo = serializers.IntegerField(read_only=True, source='line_no')
    sourceLineId = serializers.CharField(read_only=True, source='source_line_id')
    materialId = StringIdField(read_only=True, source='material_id')
    materialCode = serializers.CharField(read_only=True, source='material_code')
    materialName = serializers.CharField(read_only=True, source='material_name')
    specification = serializers.CharField(read_only=True)
    unit = serializers.CharField(read_only=True)
    requestedQuantity = DecimalStringField(read_only=True, source='requested_quantity', places=6)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)
    progress = serializers.SerializerMethodField()

    class Meta:
        model = SalesRequestLine
        fields = ('id', 'salesRequestId', 'lineNo', 'sourceLineId', 'materialId', 'materialCode', 'materialName', 'specification', 'unit', 'requestedQuantity', 'createdAt', 'updatedAt', 'version', 'progress')

    def get_progress(self, instance):
        return line_progress('sales', instance)

class SalesRequestApprovalSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    salesRequestId = StringIdField(read_only=True, source='sales_request_id')
    revision = StringIdField(read_only=True)
    status = serializers.CharField(read_only=True)
    approverUserId = serializers.CharField(read_only=True, source='approver_user_id')
    approverName = serializers.CharField(read_only=True, source='approver_name')
    decidedAt = IsoDateTimeField(read_only=True, source='decided_at')
    opinion = serializers.CharField(read_only=True)
    recordedAt = IsoDateTimeField(read_only=True, source='recorded_at')

    class Meta:
        model = SalesRequestApproval
        fields = ('id', 'salesRequestId', 'revision', 'status', 'approverUserId', 'approverName', 'decidedAt', 'opinion', 'recordedAt')
