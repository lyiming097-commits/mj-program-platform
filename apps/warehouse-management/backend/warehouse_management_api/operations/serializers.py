"""Explicit HTTP representations; field names preserve the warehouse API contract."""
from rest_framework import serializers
from ..platform_api.serializers import RecordSerializer, StrictSerializer, StringIdField, DecimalStringField, IsoDateTimeField
from .workflow_contract import WorkflowRecordSerializer
from .models import InboundOrder, InboundOrderLine, InboundPutawayAssignment, InboundOrderEvent, OutboundOrder, OutboundOrderLine, OutboundOrderEvent, ProductionRequisition, ProductionRequisitionLine, ProductionRequisitionEvent, TransferOrder, TransferOrderLine, TransferOrderEvent, InventoryCount, InventoryCountLine, InventoryCountEvent
from .list_serialization import WorkflowListSerializer
from .read_models import line_rows, event_rows


class InboundOrderSerializer(WorkflowRecordSerializer):
    def to_representation(self, instance):
        from .receiving_summary import posted_at, purchase_handling
        result = super().to_representation(instance)
        result.update(postedAt=posted_at(instance), purchaseHandling=purchase_handling(instance))
        return result
    consumptionOrderIds = serializers.SerializerMethodField()
    def get_consumptionOrderIds(self, instance):
        if 'consumption_orders' in getattr(instance, '_prefetched_objects_cache', {}):
            return [str(row.pk) for row in sorted(instance.consumption_orders.all(), key=lambda row: row.pk)]
        return [str(pk) for pk in instance.consumption_orders.order_by('pk').values_list('pk',flat=True)]
    workflowVersion = serializers.IntegerField(read_only=True, source='workflow_version')
    outsourcedOrderId = StringIdField(read_only=True, source='outsourced_order_id')
    qualityChecked = serializers.BooleanField(read_only=True, source='quality_checked')
    qualityCheckedBy = serializers.CharField(read_only=True, source='quality_checked_by')
    qualityCheckedAt = IsoDateTimeField(read_only=True, source='quality_checked_at')
    qualityNote = serializers.CharField(read_only=True, source='quality_note')
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    documentNo = serializers.CharField(read_only=True, source='document_no')
    inboundType = serializers.CharField(read_only=True, source='inbound_type')
    sourceDisplay = serializers.CharField(read_only=True, source='source_display')
    sourceDocumentId = serializers.CharField(read_only=True, source='source_document_id')
    sourceValid = serializers.BooleanField(read_only=True, source='source_valid')
    purchaseOrderId = StringIdField(read_only=True, source='purchase_order_id')
    productionTaskId = StringIdField(read_only=True, source='production_task_id')
    taskNo = serializers.CharField(read_only=True, source='task_no')
    partyExternalId = serializers.CharField(read_only=True, source='party_external_id')
    partyName = serializers.CharField(read_only=True, source='party_name')
    warehouseId = StringIdField(read_only=True, source='warehouse_id')
    defaultLocationId = StringIdField(read_only=True, source='default_location_id')
    totalQuantity = DecimalStringField(read_only=True, source='total_quantity', places=6)
    itemCount = serializers.IntegerField(read_only=True, source='item_count')
    status = serializers.CharField(read_only=True)
    documentDate = serializers.DateField(read_only=True, source='document_date')
    ownerUserId = serializers.CharField(read_only=True, source='owner_user_id')
    ownerName = serializers.CharField(read_only=True, source='owner_name')
    priority = serializers.CharField(read_only=True)
    note = serializers.CharField(read_only=True)
    arrivalVerified = serializers.BooleanField(read_only=True, source='arrival_verified')
    arrivalNote = serializers.CharField(read_only=True, source='arrival_note')
    stockPosted = serializers.BooleanField(read_only=True, source='stock_posted')
    purchasePosted = serializers.BooleanField(read_only=True, source='purchase_posted')
    manualReceipt = serializers.BooleanField(read_only=True, source='manual_receipt')
    sourceApprovalFlag = serializers.BooleanField(read_only=True, source='source_approval_flag')
    sourceApprovedById = serializers.CharField(read_only=True, source='source_approved_by_id')
    sourceApprovedByName = serializers.CharField(read_only=True, source='source_approved_by_name')
    sourceApprovedAt = IsoDateTimeField(read_only=True, source='source_approved_at')
    custodianUserId = serializers.CharField(read_only=True, source='custodian_user_id')
    custodianName = serializers.CharField(read_only=True, source='custodian_name')
    receiptToken = serializers.CharField(read_only=True, source='receipt_token')
    businessDomain = serializers.CharField(read_only=True, source='business_domain')
    departmentId = serializers.CharField(read_only=True, source='department_id')
    createdById = serializers.CharField(read_only=True, source='created_by_id')
    createdByName = serializers.CharField(read_only=True, source='created_by_name')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)
    lines = serializers.SerializerMethodField()
    events = serializers.SerializerMethodField()
    putawayAssignment = serializers.SerializerMethodField()

    class Meta:
        model = InboundOrder
        list_serializer_class = WorkflowListSerializer
        fields = ('consumptionOrderIds', 'workflowVersion', 'outsourcedOrderId', 'qualityChecked', 'qualityCheckedBy', 'qualityCheckedAt', 'qualityNote', 'companyId', 'id', 'documentNo', 'inboundType', 'sourceDisplay', 'sourceDocumentId', 'sourceValid', 'purchaseOrderId', 'productionTaskId', 'taskNo', 'partyExternalId', 'partyName', 'warehouseId', 'defaultLocationId', 'totalQuantity', 'itemCount', 'status', 'documentDate', 'ownerUserId', 'ownerName', 'priority', 'note', 'arrivalVerified', 'arrivalNote', 'stockPosted', 'purchasePosted', 'manualReceipt', 'sourceApprovalFlag', 'sourceApprovedById', 'sourceApprovedByName', 'sourceApprovedAt', 'custodianUserId', 'custodianName', 'receiptToken', 'businessDomain', 'departmentId', 'createdById', 'createdByName', 'createdAt', 'updatedAt', 'version', 'lines', 'events', 'putawayAssignment')

    def get_lines(self, instance):
        return InboundOrderLineSerializer(line_rows(instance), many=True).data

    def get_events(self, instance):
        return InboundOrderEventSerializer(event_rows(instance)[:100], many=True).data

    def get_putawayAssignment(self, instance):
        row = getattr(instance, 'putaway_assignments', None)
        return InboundPutawayAssignmentSerializer(row).data if row else None

class InboundOrderLineSerializer(RecordSerializer):
    unitCost = DecimalStringField(source="lot.unit_cost", places=6, read_only=True)
    acceptedQuantity = DecimalStringField(read_only=True, source='accepted_quantity')
    rejectedQuantity = DecimalStringField(read_only=True, source='rejected_quantity')
    qualityNote = serializers.CharField(read_only=True, source='quality_note')
    outsourcedOrderLineId = StringIdField(read_only=True, source='outsourced_order_line_id')
    originalIssueLineId = StringIdField(read_only=True, source='original_issue_line_id')
    id = StringIdField(read_only=True)
    inboundOrderId = StringIdField(read_only=True, source='inbound_order_id')
    lineNo = serializers.IntegerField(read_only=True, source='line_no')
    materialId = StringIdField(read_only=True, source='material_id')
    materialCode = serializers.CharField(read_only=True, source='material_code')
    materialName = serializers.CharField(read_only=True, source='material_name')
    specification = serializers.CharField(read_only=True)
    unit = serializers.CharField(read_only=True)
    lotId = StringIdField(read_only=True, source='lot_id')
    batchNo = serializers.CharField(read_only=True, source='batch_no')
    barcode = serializers.CharField(read_only=True)
    locationId = StringIdField(read_only=True, source='location_id')
    registeredQuantity = DecimalStringField(read_only=True, source='registered_quantity', places=6)
    actualQuantity = DecimalStringField(read_only=True, source='actual_quantity', places=6)
    sourceLineId = serializers.CharField(read_only=True, source='source_line_id')
    sourceUnitPrice = DecimalStringField(read_only=True, source='source_unit_price', places=6)
    sourceAmount = DecimalStringField(read_only=True, source='source_amount', places=6)
    purchaseOrderLineId = StringIdField(read_only=True, source='purchase_order_line_id')
    productionOutputLineId = StringIdField(read_only=True, source='production_output_line_id')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = InboundOrderLine
        fields = ('unitCost', 'acceptedQuantity', 'rejectedQuantity', 'qualityNote', 'outsourcedOrderLineId', 'originalIssueLineId', 'id', 'inboundOrderId', 'lineNo', 'materialId', 'materialCode', 'materialName', 'specification', 'unit', 'lotId', 'batchNo', 'barcode', 'locationId', 'registeredQuantity', 'actualQuantity', 'sourceLineId', 'sourceUnitPrice', 'sourceAmount', 'purchaseOrderLineId', 'productionOutputLineId', 'createdAt', 'updatedAt', 'version')

class InboundPutawayAssignmentSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    inboundOrderId = StringIdField(read_only=True, source='inbound_order_id')
    assigneeUserId = serializers.CharField(read_only=True, source='assignee_user_id')
    assigneeName = serializers.CharField(read_only=True, source='assignee_name')
    sourceSignature = serializers.CharField(read_only=True, source='source_signature')
    assignedById = serializers.CharField(read_only=True, source='assigned_by_id')
    assignedByName = serializers.CharField(read_only=True, source='assigned_by_name')
    assignedAt = IsoDateTimeField(read_only=True, source='assigned_at')
    completedAt = IsoDateTimeField(read_only=True, source='completed_at')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = InboundPutawayAssignment
        fields = ('id', 'inboundOrderId', 'assigneeUserId', 'assigneeName', 'sourceSignature', 'assignedById', 'assignedByName', 'assignedAt', 'completedAt', 'createdAt', 'updatedAt', 'version')

class InboundOrderEventSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    inboundOrderId = StringIdField(read_only=True, source='inbound_order_id')
    eventType = serializers.CharField(read_only=True, source='event_type')
    fromStatus = serializers.CharField(read_only=True, source='from_status')
    toStatus = serializers.CharField(read_only=True, source='to_status')
    occurredAt = IsoDateTimeField(read_only=True, source='occurred_at')
    actorUserId = serializers.CharField(read_only=True, source='actor_user_id')
    actorName = serializers.CharField(read_only=True, source='actor_name')
    text = serializers.CharField(read_only=True)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    effectiveUserId = serializers.CharField(read_only=True, source='effective_user_id')
    effectiveUserName = serializers.CharField(read_only=True, source='effective_user_name')

    class Meta:
        model = InboundOrderEvent
        fields = ('id', 'inboundOrderId', 'eventType', 'fromStatus', 'toStatus', 'occurredAt', 'actorUserId', 'actorName', 'text', 'createdAt', 'effectiveUserId', 'effectiveUserName')

class OutboundOrderSerializer(WorkflowRecordSerializer):
    def to_representation(self,instance):
        result=super().to_representation(instance)
        if instance.sales_delivery_push_id:
            result['salesDeliveryPushNo']=instance.sales_delivery_push.push_no
        if instance.sales_approval_id:
            approval=instance.sales_approval
            result['salesApproval']={'id':str(approval.pk),'status':approval.status,'by':approval.approver_name,
                'date':approval.decided_at.isoformat() if approval.decided_at else None,'opinion':approval.opinion,'revision':str(approval.revision)}
        return result
    outsourcedReceiptId = StringIdField(source='outsourced_receipt_id',read_only=True)
    salesDeliveryPushId=StringIdField(source='sales_delivery_push_id',read_only=True)
    workflowVersion=serializers.IntegerField(source='workflow_version',read_only=True)
    prepared=serializers.BooleanField(read_only=True)
    preparedBy=serializers.CharField(source='prepared_by',read_only=True)
    preparedAt=IsoDateTimeField(source='prepared_at',read_only=True)
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    documentNo = serializers.CharField(read_only=True, source='document_no')
    outboundType = serializers.CharField(read_only=True, source='outbound_type')
    sourceDisplay = serializers.CharField(read_only=True, source='source_display')
    sourceDocumentId = serializers.CharField(read_only=True, source='source_document_id')
    sourceValid = serializers.BooleanField(read_only=True, source='source_valid')
    productionRequisitionId = StringIdField(read_only=True, source='production_requisition_id')
    productionTaskId = StringIdField(read_only=True, source='production_task_id')
    salesRequestId = StringIdField(read_only=True, source='sales_request_id')
    salesApprovalId = StringIdField(read_only=True, source='sales_approval_id')
    transferOrderId = StringIdField(read_only=True, source='transfer_order_id')
    taskNo = serializers.CharField(read_only=True, source='task_no')
    salesOrderNo = serializers.CharField(read_only=True, source='sales_order_no')
    targetExternalId = serializers.CharField(read_only=True, source='target_external_id')
    targetName = serializers.CharField(read_only=True, source='target_name')
    receiverUserId = serializers.CharField(read_only=True, source='receiver_user_id')
    receiverName = serializers.CharField(read_only=True, source='receiver_name')
    warehouseId = StringIdField(read_only=True, source='warehouse_id')
    locationSummary = serializers.CharField(read_only=True, source='location_summary')
    totalQuantity = DecimalStringField(read_only=True, source='total_quantity', places=6)
    itemCount = serializers.IntegerField(read_only=True, source='item_count')
    status = serializers.CharField(read_only=True)
    documentDate = serializers.DateField(read_only=True, source='document_date')
    ownerUserId = serializers.CharField(read_only=True, source='owner_user_id')
    ownerName = serializers.CharField(read_only=True, source='owner_name')
    priority = serializers.CharField(read_only=True)
    note = serializers.CharField(read_only=True)
    stockPosted = serializers.BooleanField(read_only=True, source='stock_posted')
    receiptToken = serializers.CharField(read_only=True, source='receipt_token')
    sourceApprovalFlag = serializers.BooleanField(read_only=True, source='source_approval_flag')
    sourceApprovedById = serializers.CharField(read_only=True, source='source_approved_by_id')
    sourceApprovedByName = serializers.CharField(read_only=True, source='source_approved_by_name')
    sourceApprovedAt = IsoDateTimeField(read_only=True, source='source_approved_at')
    sourcePrintCount = serializers.IntegerField(read_only=True, source='source_print_count')
    salesMethod = serializers.CharField(read_only=True, source='sales_method')
    departmentName = serializers.CharField(read_only=True, source='department_name')
    businessDomain = serializers.CharField(read_only=True, source='business_domain')
    departmentId = serializers.CharField(read_only=True, source='department_id')
    createdById = serializers.CharField(read_only=True, source='created_by_id')
    createdByName = serializers.CharField(read_only=True, source='created_by_name')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)
    lines = serializers.SerializerMethodField()
    events = serializers.SerializerMethodField()

    class Meta:
        model = OutboundOrder
        list_serializer_class = WorkflowListSerializer
        fields = ('outsourcedReceiptId', 'salesDeliveryPushId', 'workflowVersion', 'prepared', 'preparedBy', 'preparedAt', 'companyId', 'id', 'documentNo', 'outboundType', 'sourceDisplay', 'sourceDocumentId', 'sourceValid', 'productionRequisitionId', 'productionTaskId', 'salesRequestId', 'salesApprovalId', 'transferOrderId', 'taskNo', 'salesOrderNo', 'targetExternalId', 'targetName', 'receiverUserId', 'receiverName', 'warehouseId', 'locationSummary', 'totalQuantity', 'itemCount', 'status', 'documentDate', 'ownerUserId', 'ownerName', 'priority', 'note', 'stockPosted', 'receiptToken', 'sourceApprovalFlag', 'sourceApprovedById', 'sourceApprovedByName', 'sourceApprovedAt', 'sourcePrintCount', 'salesMethod', 'departmentName', 'businessDomain', 'departmentId', 'createdById', 'createdByName', 'createdAt', 'updatedAt', 'version', 'lines', 'events')

    def get_lines(self, instance):
        return OutboundOrderLineSerializer(line_rows(instance), many=True).data

    def get_events(self, instance):
        return OutboundOrderEventSerializer(event_rows(instance)[:100], many=True).data

class OutboundOrderLineSerializer(RecordSerializer):
    unitCost = DecimalStringField(source="lot.unit_cost", places=6, read_only=True)
    availableReturnQuantity = serializers.SerializerMethodField()

    def get_availableReturnQuantity(self, instance):
        from decimal import Decimal
        used = sum((line.registered_quantity for line in instance.return_lines.all()), Decimal('0'))
        return format(max(Decimal('0'), instance.quantity-used), '.6f')
    salesDeliveryPushLineId = StringIdField(read_only=True, source='sales_delivery_push_line_id')
    warehouseId = StringIdField(read_only=True, source='balance.warehouse_id')
    id = StringIdField(read_only=True)
    outboundOrderId = StringIdField(read_only=True, source='outbound_order_id')
    lineNo = serializers.IntegerField(read_only=True, source='line_no')
    materialId = StringIdField(read_only=True, source='material_id')
    materialCode = serializers.CharField(read_only=True, source='material_code')
    materialName = serializers.CharField(read_only=True, source='material_name')
    specification = serializers.CharField(read_only=True)
    unit = serializers.CharField(read_only=True)
    balanceId = StringIdField(read_only=True, source='balance_id')
    lotId = StringIdField(read_only=True, source='lot_id')
    batchNo = serializers.CharField(read_only=True, source='batch_no')
    locationId = StringIdField(read_only=True, source='location_id')
    barcode = serializers.CharField(read_only=True)
    quantity = DecimalStringField(read_only=True, places=6)
    sourceLineId = serializers.CharField(read_only=True, source='source_line_id')
    sourceUnitPrice = DecimalStringField(read_only=True, source='source_unit_price', places=6)
    sourceAmount = DecimalStringField(read_only=True, source='source_amount', places=6)
    projectExternalId = serializers.CharField(read_only=True, source='project_external_id')
    projectName = serializers.CharField(read_only=True, source='project_name')
    productionFeedingLineId = StringIdField(read_only=True, source='production_feeding_line_id')
    productionRequisitionLineId = StringIdField(read_only=True, source='production_requisition_line_id')
    salesRequestLineId = StringIdField(read_only=True, source='sales_request_line_id')
    transferOrderLineId = StringIdField(read_only=True, source='transfer_order_line_id')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = OutboundOrderLine
        fields = ('unitCost', 'availableReturnQuantity', 'salesDeliveryPushLineId', 'warehouseId', 'id', 'outboundOrderId', 'lineNo', 'materialId', 'materialCode', 'materialName', 'specification', 'unit', 'balanceId', 'lotId', 'batchNo', 'locationId', 'barcode', 'quantity', 'sourceLineId', 'sourceUnitPrice', 'sourceAmount', 'projectExternalId', 'projectName', 'productionFeedingLineId', 'productionRequisitionLineId', 'salesRequestLineId', 'transferOrderLineId', 'createdAt', 'updatedAt', 'version')

class OutboundOrderEventSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    outboundOrderId = StringIdField(read_only=True, source='outbound_order_id')
    eventType = serializers.CharField(read_only=True, source='event_type')
    fromStatus = serializers.CharField(read_only=True, source='from_status')
    toStatus = serializers.CharField(read_only=True, source='to_status')
    occurredAt = IsoDateTimeField(read_only=True, source='occurred_at')
    actorUserId = serializers.CharField(read_only=True, source='actor_user_id')
    actorName = serializers.CharField(read_only=True, source='actor_name')
    text = serializers.CharField(read_only=True)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    effectiveUserId = serializers.CharField(read_only=True, source='effective_user_id')
    effectiveUserName = serializers.CharField(read_only=True, source='effective_user_name')

    class Meta:
        model = OutboundOrderEvent
        fields = ('id', 'outboundOrderId', 'eventType', 'fromStatus', 'toStatus', 'occurredAt', 'actorUserId', 'actorName', 'text', 'createdAt', 'effectiveUserId', 'effectiveUserName')

class ProductionRequisitionSerializer(WorkflowRecordSerializer):
    procurementGenerated = serializers.BooleanField(read_only=True, source="procurement_generated")
    workflowVersion = serializers.IntegerField(read_only=True, source='workflow_version')
    sourceRevision = serializers.IntegerField(read_only=True, source='source_revision')
    preparedAt = IsoDateTimeField(read_only=True, source='prepared_at')
    preparedBy = serializers.CharField(read_only=True, source='prepared_by')
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    requisitionNo = serializers.CharField(read_only=True, source='requisition_no')
    productionTaskId = StringIdField(read_only=True, source='production_task_id')
    status = serializers.CharField(read_only=True)
    revision = StringIdField(read_only=True)
    warehouseId = StringIdField(read_only=True, source='warehouse_id')
    requisitionDate = serializers.DateField(read_only=True, source='requisition_date')
    departmentId = serializers.CharField(read_only=True, source='department_id')
    departmentName = serializers.CharField(read_only=True, source='department_name')
    receiverUserId = serializers.CharField(read_only=True, source='receiver_user_id')
    receiverName = serializers.CharField(read_only=True, source='receiver_name')
    ownerUserId = serializers.CharField(read_only=True, source='owner_user_id')
    ownerName = serializers.CharField(read_only=True, source='owner_name')
    note = serializers.CharField(read_only=True)
    sourceApprovalFlag = serializers.BooleanField(read_only=True, source='source_approval_flag')
    sourceApprovedById = serializers.CharField(read_only=True, source='source_approved_by_id')
    sourceApprovedByName = serializers.CharField(read_only=True, source='source_approved_by_name')
    sourceApprovedAt = IsoDateTimeField(read_only=True, source='source_approved_at')
    outboundOrderId = StringIdField(read_only=True, source='outbound_order_id')
    createdById = serializers.CharField(read_only=True, source='created_by_id')
    createdByName = serializers.CharField(read_only=True, source='created_by_name')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)
    lines = serializers.SerializerMethodField()
    events = serializers.SerializerMethodField()

    class Meta:
        model = ProductionRequisition
        list_serializer_class = WorkflowListSerializer
        fields = ('procurementGenerated', 'workflowVersion', 'sourceRevision', 'preparedAt', 'preparedBy', 'companyId', 'id', 'requisitionNo', 'productionTaskId', 'status', 'revision', 'warehouseId', 'requisitionDate', 'departmentId', 'departmentName', 'receiverUserId', 'receiverName', 'ownerUserId', 'ownerName', 'note', 'sourceApprovalFlag', 'sourceApprovedById', 'sourceApprovedByName', 'sourceApprovedAt', 'outboundOrderId', 'createdById', 'createdByName', 'createdAt', 'updatedAt', 'version', 'lines', 'events')

    def get_lines(self, instance):
        return ProductionRequisitionLineSerializer(line_rows(instance), many=True).data

    def get_events(self, instance):
        return ProductionRequisitionEventSerializer(event_rows(instance)[:100], many=True).data

class ProductionRequisitionLineSerializer(RecordSerializer):
    reservationQuantity = serializers.SerializerMethodField()
    reservationBatchNo = serializers.CharField(read_only=True, source='balance.lot.batch_no', default='')
    reservationLocationCode = serializers.CharField(read_only=True, source='balance.location.code', default='')

    def get_reservationQuantity(self, instance):
        from decimal import Decimal
        quantity = sum((min(link.remaining, link.allocation.held_quantity)
            for link in instance.reservation_bindings.select_related('allocation')), Decimal(0))
        return format(quantity, '.6f')

    preparedQuantity = DecimalStringField(read_only=True, source='prepared_quantity', places=6)
    actualIssuedQuantity = DecimalStringField(read_only=True, source='actual_issued_quantity', places=6)
    unissuedReason = serializers.CharField(read_only=True, source='unissued_reason')
    id = StringIdField(read_only=True)
    requisitionId = StringIdField(read_only=True, source='requisition_id')
    lineNo = serializers.IntegerField(read_only=True, source='line_no')
    feedingLineId = StringIdField(read_only=True, source='feeding_line_id')
    sourceLineId = serializers.CharField(read_only=True, source='source_line_id')
    balanceId = StringIdField(read_only=True, source='balance_id')
    requestedQuantity = DecimalStringField(read_only=True, source='requested_quantity', places=6)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = ProductionRequisitionLine
        fields = ('reservationQuantity', 'reservationBatchNo', 'reservationLocationCode', 'preparedQuantity', 'actualIssuedQuantity', 'unissuedReason', 'id', 'requisitionId', 'lineNo', 'feedingLineId', 'sourceLineId', 'balanceId', 'requestedQuantity', 'createdAt', 'updatedAt', 'version')

class ProductionRequisitionEventSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    requisitionId = StringIdField(read_only=True, source='requisition_id')
    eventType = serializers.CharField(read_only=True, source='event_type')
    fromStatus = serializers.CharField(read_only=True, source='from_status')
    toStatus = serializers.CharField(read_only=True, source='to_status')
    occurredAt = IsoDateTimeField(read_only=True, source='occurred_at')
    actorUserId = serializers.CharField(read_only=True, source='actor_user_id')
    actorName = serializers.CharField(read_only=True, source='actor_name')
    text = serializers.CharField(read_only=True)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    effectiveUserId = serializers.CharField(read_only=True, source='effective_user_id')
    effectiveUserName = serializers.CharField(read_only=True, source='effective_user_name')

    class Meta:
        model = ProductionRequisitionEvent
        fields = ('id', 'requisitionId', 'eventType', 'fromStatus', 'toStatus', 'occurredAt', 'actorUserId', 'actorName', 'text', 'createdAt', 'effectiveUserId', 'effectiveUserName')

class TransferOrderSerializer(WorkflowRecordSerializer):
    def to_representation(self, instance):
        result = super().to_representation(instance)
        source, target = instance.company, instance.to_warehouse.company
        result.update(fromCompanyId=str(source.pk), fromCompanyName=source.name, fromCompanyCode=source.code,
            toCompanyId=str(target.pk), toCompanyName=target.name, toCompanyCode=target.code,
            crossCompany=source.pk != target.pk,
            fromWarehouseName=instance.from_warehouse.name, toWarehouseName=instance.to_warehouse.name)
        return result

    workflowVersion = serializers.IntegerField(read_only=True, source='workflow_version')
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    documentNo = serializers.CharField(read_only=True, source='document_no')
    transferType = serializers.CharField(read_only=True, source='transfer_type')
    fromWarehouseId = StringIdField(read_only=True, source='from_warehouse_id')
    toWarehouseId = StringIdField(read_only=True, source='to_warehouse_id')
    totalQuantity = DecimalStringField(read_only=True, source='total_quantity', places=6)
    itemCount = serializers.IntegerField(read_only=True, source='item_count')
    status = serializers.CharField(read_only=True)
    plannedDate = serializers.DateField(read_only=True, source='planned_date')
    ownerUserId = serializers.CharField(read_only=True, source='owner_user_id')
    ownerName = serializers.CharField(read_only=True, source='owner_name')
    note = serializers.CharField(read_only=True)
    isBatchTransfer = serializers.BooleanField(read_only=True, source='is_batch_transfer')
    dispatched = serializers.BooleanField(read_only=True)
    received = serializers.BooleanField(read_only=True)
    sourceApprovalFlag = serializers.BooleanField(read_only=True, source='source_approval_flag')
    sourceApprovedById = serializers.CharField(read_only=True, source='source_approved_by_id')
    sourceApprovedByName = serializers.CharField(read_only=True, source='source_approved_by_name')
    sourceApprovedAt = IsoDateTimeField(read_only=True, source='source_approved_at')
    sourcePrintCount = serializers.IntegerField(read_only=True, source='source_print_count')
    custodianUserId = serializers.CharField(read_only=True, source='custodian_user_id')
    custodianName = serializers.CharField(read_only=True, source='custodian_name')
    businessDomain = serializers.CharField(read_only=True, source='business_domain')
    departmentId = serializers.CharField(read_only=True, source='department_id')
    createdById = serializers.CharField(read_only=True, source='created_by_id')
    createdByName = serializers.CharField(read_only=True, source='created_by_name')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)
    lines = serializers.SerializerMethodField()
    events = serializers.SerializerMethodField()

    class Meta:
        model = TransferOrder
        list_serializer_class = WorkflowListSerializer
        fields = ('workflowVersion', 'companyId', 'id', 'documentNo', 'transferType', 'fromWarehouseId', 'toWarehouseId', 'totalQuantity', 'itemCount', 'status', 'plannedDate', 'ownerUserId', 'ownerName', 'note', 'isBatchTransfer', 'dispatched', 'received', 'sourceApprovalFlag', 'sourceApprovedById', 'sourceApprovedByName', 'sourceApprovedAt', 'sourcePrintCount', 'custodianUserId', 'custodianName', 'businessDomain', 'departmentId', 'createdById', 'createdByName', 'createdAt', 'updatedAt', 'version', 'lines', 'events')

    def get_lines(self, instance):
        return TransferOrderLineSerializer(line_rows(instance), many=True).data

    def get_events(self, instance):
        return TransferOrderEventSerializer(event_rows(instance)[:100], many=True).data

class TransferOrderLineSerializer(RecordSerializer):
    def to_representation(self, instance):
        result = super().to_representation(instance)
        result.update(toMaterialId=str(instance.to_material_id), toMaterialCode=instance.to_material_code,
            toMaterialName=instance.to_material_name, toSpecification=instance.to_specification,
            toUnit=instance.to_unit, toLotId=str(instance.to_lot_id) if instance.to_lot_id else None,
            toBatchNo=instance.to_lot.batch_no if instance.to_lot_id else '',
            fromLocationCode=instance.from_location.code, toLocationCode=instance.to_location.code)
        return result

    id = StringIdField(read_only=True)
    transferOrderId = StringIdField(read_only=True, source='transfer_order_id')
    lineNo = serializers.IntegerField(read_only=True, source='line_no')
    sourceBalanceId = StringIdField(read_only=True, source='source_balance_id')
    materialId = StringIdField(read_only=True, source='material_id')
    materialCode = serializers.CharField(read_only=True, source='material_code')
    materialName = serializers.CharField(read_only=True, source='material_name')
    specification = serializers.CharField(read_only=True)
    category = serializers.CharField(read_only=True)
    unit = serializers.CharField(read_only=True)
    lotId = StringIdField(read_only=True, source='lot_id')
    batchNo = serializers.CharField(read_only=True, source='batch_no')
    fromLocationId = StringIdField(read_only=True, source='from_location_id')
    toLocationId = StringIdField(read_only=True, source='to_location_id')
    quantity = DecimalStringField(read_only=True, places=6)
    sourceLineId = serializers.CharField(read_only=True, source='source_line_id')
    sourceUnitCost = DecimalStringField(read_only=True, source='source_unit_cost', places=6)
    sourceCostAmount = DecimalStringField(read_only=True, source='source_cost_amount', places=6)
    sourceAuxiliaryOutboundLinkedQuantity = DecimalStringField(read_only=True, source='source_auxiliary_outbound_linked_quantity', places=6)
    sourceBaseOutboundLinkedQuantity = DecimalStringField(read_only=True, source='source_base_outbound_linked_quantity', places=6)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = TransferOrderLine
        fields = ('id', 'transferOrderId', 'lineNo', 'sourceBalanceId', 'materialId', 'materialCode', 'materialName', 'specification', 'category', 'unit', 'lotId', 'batchNo', 'fromLocationId', 'toLocationId', 'quantity', 'sourceLineId', 'sourceUnitCost', 'sourceCostAmount', 'sourceAuxiliaryOutboundLinkedQuantity', 'sourceBaseOutboundLinkedQuantity', 'createdAt', 'updatedAt', 'version')

class TransferOrderEventSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    transferOrderId = StringIdField(read_only=True, source='transfer_order_id')
    eventType = serializers.CharField(read_only=True, source='event_type')
    fromStatus = serializers.CharField(read_only=True, source='from_status')
    toStatus = serializers.CharField(read_only=True, source='to_status')
    occurredAt = IsoDateTimeField(read_only=True, source='occurred_at')
    actorUserId = serializers.CharField(read_only=True, source='actor_user_id')
    actorName = serializers.CharField(read_only=True, source='actor_name')
    text = serializers.CharField(read_only=True)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    effectiveUserId = serializers.CharField(read_only=True, source='effective_user_id')
    effectiveUserName = serializers.CharField(read_only=True, source='effective_user_name')

    class Meta:
        model = TransferOrderEvent
        fields = ('id', 'transferOrderId', 'eventType', 'fromStatus', 'toStatus', 'occurredAt', 'actorUserId', 'actorName', 'text', 'createdAt', 'effectiveUserId', 'effectiveUserName')

class InventoryCountSerializer(WorkflowRecordSerializer):
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    documentNo = serializers.CharField(read_only=True, source='document_no')
    warehouseId = StringIdField(read_only=True, source='warehouse_id')
    scopeDescription = serializers.CharField(read_only=True, source='scope_description')
    plannedDate = serializers.DateField(read_only=True, source='planned_date')
    status = serializers.CharField(read_only=True)
    ownerUserId = serializers.CharField(read_only=True, source='owner_user_id')
    ownerName = serializers.CharField(read_only=True, source='owner_name')
    differenceQuantity = DecimalStringField(read_only=True, source='difference_quantity', places=6)
    note = serializers.CharField(read_only=True)
    businessDomain = serializers.CharField(read_only=True, source='business_domain')
    departmentId = serializers.CharField(read_only=True, source='department_id')
    createdById = serializers.CharField(read_only=True, source='created_by_id')
    createdByName = serializers.CharField(read_only=True, source='created_by_name')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)
    lines = serializers.SerializerMethodField()
    events = serializers.SerializerMethodField()

    class Meta:
        model = InventoryCount
        list_serializer_class = WorkflowListSerializer
        fields = ('companyId', 'id', 'documentNo', 'warehouseId', 'scopeDescription', 'plannedDate', 'status', 'ownerUserId', 'ownerName', 'differenceQuantity', 'note', 'businessDomain', 'departmentId', 'createdById', 'createdByName', 'createdAt', 'updatedAt', 'version', 'lines', 'events')

    def get_lines(self, instance):
        return InventoryCountLineSerializer(line_rows(instance), many=True).data

    def get_events(self, instance):
        return InventoryCountEventSerializer(event_rows(instance)[:100], many=True).data

class InventoryCountLineSerializer(RecordSerializer):
    unitCost = DecimalStringField(source="lot.unit_cost", places=6, read_only=True)
    id = StringIdField(read_only=True)
    inventoryCountId = StringIdField(read_only=True, source='inventory_count_id')
    lineNo = serializers.IntegerField(read_only=True, source='line_no')
    balanceId = StringIdField(read_only=True, source='balance_id')
    materialId = StringIdField(read_only=True, source='material_id')
    lotId = StringIdField(read_only=True, source='lot_id')
    locationId = StringIdField(read_only=True, source='location_id')
    bookQuantity = DecimalStringField(read_only=True, source='book_quantity', places=6)
    countedQuantity = DecimalStringField(read_only=True, source='counted_quantity', places=6)
    differenceQuantity = DecimalStringField(read_only=True, source='difference_quantity', places=6)
    lineStatus = serializers.CharField(read_only=True, source='line_status')
    countedById = serializers.CharField(read_only=True, source='counted_by_id')
    countedByName = serializers.CharField(read_only=True, source='counted_by_name')
    countedAt = IsoDateTimeField(read_only=True, source='counted_at')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = InventoryCountLine
        fields = ('unitCost', 'id', 'inventoryCountId', 'lineNo', 'balanceId', 'materialId', 'lotId', 'locationId', 'bookQuantity', 'countedQuantity', 'differenceQuantity', 'lineStatus', 'countedById', 'countedByName', 'countedAt', 'createdAt', 'updatedAt', 'version')

class InventoryCountEventSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    inventoryCountId = StringIdField(read_only=True, source='inventory_count_id')
    eventType = serializers.CharField(read_only=True, source='event_type')
    fromStatus = serializers.CharField(read_only=True, source='from_status')
    toStatus = serializers.CharField(read_only=True, source='to_status')
    occurredAt = IsoDateTimeField(read_only=True, source='occurred_at')
    actorUserId = serializers.CharField(read_only=True, source='actor_user_id')
    actorName = serializers.CharField(read_only=True, source='actor_name')
    text = serializers.CharField(read_only=True)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    effectiveUserId = serializers.CharField(read_only=True, source='effective_user_id')
    effectiveUserName = serializers.CharField(read_only=True, source='effective_user_name')

    class Meta:
        model = InventoryCountEvent
        fields = ('id', 'inventoryCountId', 'eventType', 'fromStatus', 'toStatus', 'occurredAt', 'actorUserId', 'actorName', 'text', 'createdAt', 'effectiveUserId', 'effectiveUserName')
