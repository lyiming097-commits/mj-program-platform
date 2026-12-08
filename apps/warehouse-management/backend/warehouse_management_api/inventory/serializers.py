"""Explicit HTTP representations; field names preserve the warehouse API contract."""
from rest_framework import serializers
from ..platform_api.serializers import RecordSerializer, StrictSerializer, StringIdField, DecimalStringField, IsoDateTimeField
from .models import InventoryLot, InventoryBalance, InventoryAdjustment, InventoryAdjustmentLine, InitialStockImport, InitialStockImportRow, InventoryLedgerEntry


class InventoryLotSerializer(RecordSerializer):
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    materialId = StringIdField(read_only=True, source='material_id')
    batchNo = serializers.CharField(read_only=True, source='batch_no')
    barcode = serializers.CharField(read_only=True)
    receivedDate = serializers.DateField(read_only=True, source='received_date')
    unitCost = DecimalStringField(read_only=True, source='unit_cost', places=6)
    status = serializers.CharField(read_only=True)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = InventoryLot
        fields = ('companyId', 'id', 'materialId', 'batchNo', 'barcode', 'receivedDate', 'unitCost', 'status', 'createdAt', 'updatedAt', 'version')

class InventoryBalanceSerializer(RecordSerializer):
    def to_representation(self, instance):
        result = super().to_representation(instance)
        result['safetyQuantity'] = "0.000000"
        from .status import normalize_status
        result['status'] = normalize_status(instance.status)
        return result

    id = StringIdField(read_only=True)
    materialId = StringIdField(read_only=True, source='material_id')
    lotId = StringIdField(read_only=True, source='lot_id')
    warehouseId = StringIdField(read_only=True, source='warehouse_id')
    locationId = StringIdField(read_only=True, source='location_id')
    onHandQuantity = DecimalStringField(read_only=True, source='on_hand_quantity', places=6)
    lockedQuantity = DecimalStringField(read_only=True, source='locked_quantity', places=6)
    businessReservedQuantity = DecimalStringField(read_only=True, source='business_reserved_quantity', places=6)
    safetyQuantity = DecimalStringField(read_only=True, source='safety_quantity', places=6)
    status = serializers.CharField(read_only=True)
    lastMovementAt = IsoDateTimeField(read_only=True, source='last_movement_at')
    recentTrend = DecimalStringField(read_only=True, source='recent_trend', places=6)
    movementCount30D = serializers.IntegerField(read_only=True, source='movement_count_30d')
    rowVersion = StringIdField(read_only=True, source='row_version')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = InventoryBalance
        fields = ('id', 'materialId', 'lotId', 'warehouseId', 'locationId', 'onHandQuantity', 'lockedQuantity', 'businessReservedQuantity', 'safetyQuantity', 'status', 'lastMovementAt', 'recentTrend', 'movementCount30D', 'rowVersion', 'createdAt', 'updatedAt', 'version')

class InventoryBalanceDetailSerializer(InventoryBalanceSerializer):
    warehouseCode = serializers.CharField(source='warehouse.code', read_only=True)
    planningTrackingNos = serializers.SerializerMethodField()
    materialStatus = serializers.CharField(source='material.status',read_only=True)
    locationStatus = serializers.CharField(source='location.status',read_only=True)
    materialCode = serializers.CharField(source='material.code', read_only=True)
    materialName = serializers.CharField(source='material.name', read_only=True)
    specification = serializers.CharField(source='material.specification', read_only=True)
    category = serializers.SerializerMethodField()

    def get_category(self, instance):
        return instance.material.category_node.name if instance.material.category_node_id else instance.material.category

    def to_representation(self, instance):
        from ..master_data.categories.tree import catalog, metadata
        if 'categoryCatalog' not in self.context:
            self.context['categoryCatalog'] = catalog() if instance.material.category_node_id else None
        if instance.material.category_node_id and self.context['categoryCatalog'] is None:
            self.context['categoryCatalog'] = catalog()
        result = super().to_representation(instance)
        nodes = self.context['categoryCatalog'] or {}
        result.update(metadata(nodes.get(instance.material.category_node_id), nodes))
        from ..master_data.catalog_sync.readiness import blocked_reason
        reason = blocked_reason(instance.material)
        result.update(businessUsable=not bool(reason), blockedReason=reason)
        return result
    unit = serializers.CharField(source='material.unit', read_only=True)
    warehouseName = serializers.CharField(source='warehouse.name', read_only=True)
    locationCode = serializers.CharField(source='location.code', read_only=True)
    batchNo = serializers.CharField(source='lot.batch_no', read_only=True)
    availableQuantity = serializers.SerializerMethodField()
    unitCost = DecimalStringField(source='lot.unit_cost', places=6, read_only=True)
    inventoryValue = serializers.SerializerMethodField()
    receivedDate = serializers.DateField(source='lot.received_date', read_only=True)
    materialBarcode = serializers.SerializerMethodField()
    batchBarcode = serializers.SerializerMethodField()

    class Meta(InventoryBalanceSerializer.Meta):
        fields = InventoryBalanceSerializer.Meta.fields + (
            'materialStatus','locationStatus',
            'materialCode', 'materialName', 'specification', 'category', 'unit',
            'warehouseCode', 'planningTrackingNos', 'warehouseName', 'locationCode', 'batchNo', 'availableQuantity',
            'unitCost', 'inventoryValue', 'receivedDate', 'materialBarcode', 'batchBarcode')

    def get_availableQuantity(self, instance):
        from .availability import available_quantity
        return format(available_quantity(instance), '.6f')

    def get_planningTrackingNos(self, instance):
        entries=getattr(instance,'_finance_tracking_entries',None)
        if entries is None:
            entries=instance.inventory_ledger_entries_balance_id.exclude(quantity_delta=0).filter(planning_tracking_no__isnull=False).only('balance_id','planning_tracking_no')
        return sorted({entry.planning_tracking_no for entry in entries if entry.planning_tracking_no})

    def get_inventoryValue(self, instance):
        from decimal import localcontext
        with localcontext() as context:
            context.prec = 50
            return format(instance.on_hand_quantity * instance.lot.unit_cost, '.6f')

    def get_materialBarcode(self, instance):
        return f'MAT-{instance.material.code}'

    def get_batchBarcode(self, instance):
        return instance.lot.barcode or f'LOT-{instance.lot.company.code}-{instance.material.code}-{instance.lot.batch_no}'


class InventoryAdjustmentSerializer(RecordSerializer):
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    documentNo = serializers.CharField(read_only=True, source='document_no')
    sourceType = serializers.CharField(read_only=True, source='source_type')
    sourceCountId = StringIdField(read_only=True, source='source_count_id')
    adjustmentDate = serializers.DateField(read_only=True, source='adjustment_date')
    status = serializers.CharField(read_only=True)
    reason = serializers.CharField(read_only=True)
    ownerUserId = serializers.CharField(read_only=True, source='owner_user_id')
    ownerName = serializers.CharField(read_only=True, source='owner_name')
    postedAt = IsoDateTimeField(read_only=True, source='posted_at')
    createdById = serializers.CharField(read_only=True, source='created_by_id')
    createdByName = serializers.CharField(read_only=True, source='created_by_name')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)
    lines = serializers.SerializerMethodField()

    class Meta:
        model = InventoryAdjustment
        fields = ('companyId', 'id', 'documentNo', 'sourceType', 'sourceCountId', 'adjustmentDate', 'status', 'reason', 'ownerUserId', 'ownerName', 'postedAt', 'createdById', 'createdByName', 'createdAt', 'updatedAt', 'version', 'lines')

    def get_lines(self, instance):
        return InventoryAdjustmentLineSerializer(instance.lines.select_related('material','warehouse','location','lot').order_by('line_no', 'pk'), many=True).data

class InventoryAdjustmentLineSerializer(RecordSerializer):
    materialCode = serializers.CharField(source='material.code',read_only=True)
    materialName = serializers.CharField(source='material.name',read_only=True)
    specification = serializers.CharField(source='material.specification',read_only=True)
    unit = serializers.CharField(source='material.unit',read_only=True)
    warehouseName = serializers.CharField(source='warehouse.name',read_only=True)
    locationCode = serializers.CharField(source='location.code',read_only=True)
    batchNo = serializers.CharField(source='lot.batch_no',read_only=True)
    id = StringIdField(read_only=True)
    adjustmentId = StringIdField(read_only=True, source='adjustment_id')
    lineNo = serializers.IntegerField(read_only=True, source='line_no')
    balanceId = StringIdField(read_only=True, source='balance_id')
    materialId = StringIdField(read_only=True, source='material_id')
    lotId = StringIdField(read_only=True, source='lot_id')
    warehouseId = StringIdField(read_only=True, source='warehouse_id')
    locationId = StringIdField(read_only=True, source='location_id')
    quantityDelta = DecimalStringField(read_only=True, source='quantity_delta', places=6)
    quantityBefore = DecimalStringField(read_only=True, source='quantity_before', places=6)
    quantityAfter = DecimalStringField(read_only=True, source='quantity_after', places=6)
    lockedBefore = DecimalStringField(read_only=True, source='locked_before', places=6)
    lockedAfter = DecimalStringField(read_only=True, source='locked_after', places=6)
    unitCost = DecimalStringField(read_only=True, source='unit_cost', places=6)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')

    class Meta:
        model = InventoryAdjustmentLine
        fields = ('id', 'adjustmentId', 'lineNo', 'balanceId', 'materialId', 'lotId', 'warehouseId', 'locationId', 'quantityDelta', 'quantityBefore', 'quantityAfter', 'lockedBefore', 'lockedAfter', 'unitCost', 'createdAt', 'materialCode','materialName','specification','unit','warehouseName','locationCode','batchNo')

class InitialStockImportSerializer(RecordSerializer):
    warehouseName = serializers.CharField(source='warehouse.name',read_only=True)
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    warehouseId = StringIdField(read_only=True, source='warehouse_id')
    balanceAsOfDate = serializers.DateField(read_only=True, source='balance_as_of_date')
    fiscalYear = serializers.IntegerField(read_only=True, source='fiscal_year')
    fiscalPeriod = serializers.IntegerField(read_only=True, source='fiscal_period')
    fileName = serializers.CharField(read_only=True, source='file_name')
    status = serializers.CharField(read_only=True)
    totalRows = serializers.IntegerField(read_only=True, source='total_rows')
    validRows = serializers.IntegerField(read_only=True, source='valid_rows')
    importedRows = serializers.IntegerField(read_only=True, source='imported_rows')
    errorRows = serializers.IntegerField(read_only=True, source='error_rows')
    importedById = serializers.CharField(read_only=True, source='imported_by_id')
    importedByName = serializers.CharField(read_only=True, source='imported_by_name')
    importedAt = IsoDateTimeField(read_only=True, source='imported_at')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)
    rows = serializers.SerializerMethodField()

    class Meta:
        model = InitialStockImport
        fields = ('companyId', 'id', 'warehouseId', 'balanceAsOfDate', 'fiscalYear', 'fiscalPeriod', 'fileName', 'status', 'totalRows', 'validRows', 'importedRows', 'importedById', 'importedByName', 'importedAt', 'createdAt', 'updatedAt', 'version', 'rows', 'errorRows', 'warehouseName')

    def get_rows(self, instance):
        return InitialStockImportRowSerializer(InitialStockImportRow.objects.filter(import_job=instance).order_by('row_number'), many=True).data


class InitialStockImportListSerializer(InitialStockImportSerializer):
    class Meta(InitialStockImportSerializer.Meta):
        fields = tuple(field for field in InitialStockImportSerializer.Meta.fields if field != 'rows')

class InitialStockImportRowSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    importJobId = StringIdField(read_only=True, source='import_job_id')
    rowNumber = serializers.IntegerField(read_only=True, source='row_number')
    materialId = StringIdField(read_only=True, source='material_id')
    materialCode = serializers.CharField(read_only=True, source='material_code')
    materialName = serializers.CharField(read_only=True, source='material_name')
    materialCategory = serializers.CharField(read_only=True, source='material_category')
    specification = serializers.CharField(read_only=True)
    unit = serializers.CharField(read_only=True)
    locationId = StringIdField(read_only=True, source='location_id')
    locationCode = serializers.CharField(read_only=True, source='location_code')
    lotId = StringIdField(read_only=True, source='lot_id')
    batchNo = serializers.CharField(read_only=True, source='batch_no')
    onHandQuantity = DecimalStringField(read_only=True, source='on_hand_quantity', places=6)
    lockedQuantity = DecimalStringField(read_only=True, source='locked_quantity', places=6)
    safetyQuantity = DecimalStringField(read_only=True, source='safety_quantity', places=6)
    unitCost = DecimalStringField(read_only=True, source='unit_cost', places=6)
    rowStatus = serializers.CharField(read_only=True, source='row_status')
    errorMessage = serializers.CharField(read_only=True, source='error_message')
    appliedBalanceId = StringIdField(read_only=True, source='applied_balance_id')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')

    class Meta:
        model = InitialStockImportRow
        fields = ('id', 'importJobId', 'rowNumber', 'materialId', 'materialCode', 'materialName', 'materialCategory', 'specification', 'unit', 'locationId', 'locationCode', 'lotId', 'batchNo', 'onHandQuantity', 'lockedQuantity', 'safetyQuantity', 'unitCost', 'rowStatus', 'errorMessage', 'appliedBalanceId', 'createdAt')

class InventoryLedgerEntrySerializer(RecordSerializer):
    zeroCostConfirmed = serializers.BooleanField(source="zero_cost_confirmed", read_only=True)
    id = StringIdField(read_only=True)
    balanceId = StringIdField(read_only=True, source='balance_id')
    materialId = StringIdField(read_only=True, source='material_id')
    lotId = StringIdField(read_only=True, source='lot_id')
    warehouseId = StringIdField(read_only=True, source='warehouse_id')
    locationId = StringIdField(read_only=True, source='location_id')
    movementType = serializers.CharField(read_only=True, source='movement_type')
    quantityDelta = DecimalStringField(read_only=True, source='quantity_delta', places=6)
    lockedQuantityDelta = DecimalStringField(read_only=True, source='locked_quantity_delta', places=6)
    onHandAfter = DecimalStringField(read_only=True, source='on_hand_after', places=6)
    lockedAfter = DecimalStringField(read_only=True, source='locked_after', places=6)
    unitCost = DecimalStringField(read_only=True, source='unit_cost', places=6)
    fiscalYear = serializers.IntegerField(read_only=True, source='fiscal_year')
    fiscalPeriod = serializers.IntegerField(read_only=True, source='fiscal_period')
    sourceTransactionType = serializers.CharField(read_only=True, source='source_transaction_type')
    planningTrackingNo = serializers.CharField(read_only=True, source='planning_tracking_no')
    sourceDocumentType = serializers.CharField(read_only=True, source='source_document_type')
    sourceDocumentNo = serializers.CharField(read_only=True, source='source_document_no')
    inboundOrderLineId = StringIdField(read_only=True, source='inbound_order_line_id')
    outboundOrderLineId = StringIdField(read_only=True, source='outbound_order_line_id')
    transferOrderLineId = StringIdField(read_only=True, source='transfer_order_line_id')
    adjustmentLineId = StringIdField(read_only=True, source='adjustment_line_id')
    countLineId = StringIdField(read_only=True, source='count_line_id')
    initialImportRowId = StringIdField(read_only=True, source='initial_import_row_id')
    occurredAt = IsoDateTimeField(read_only=True, source='occurred_at')
    actorUserId = serializers.CharField(read_only=True, source='actor_user_id')
    actorName = serializers.CharField(read_only=True, source='actor_name')
    reason = serializers.CharField(read_only=True)
    idempotencyKey = serializers.CharField(read_only=True, source='idempotency_key')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    effectiveUserId = serializers.CharField(read_only=True, source='effective_user_id')
    effectiveUserName = serializers.CharField(read_only=True, source='effective_user_name')

    class Meta:
        model = InventoryLedgerEntry
        fields = ('zeroCostConfirmed', 'id', 'balanceId', 'materialId', 'lotId', 'warehouseId', 'locationId', 'movementType', 'quantityDelta', 'lockedQuantityDelta', 'onHandAfter', 'lockedAfter', 'unitCost', 'fiscalYear', 'fiscalPeriod', 'sourceTransactionType', 'planningTrackingNo', 'sourceDocumentType', 'sourceDocumentNo', 'inboundOrderLineId', 'outboundOrderLineId', 'transferOrderLineId', 'adjustmentLineId', 'countLineId', 'initialImportRowId', 'occurredAt', 'actorUserId', 'actorName', 'reason', 'idempotencyKey', 'createdAt', 'effectiveUserId', 'effectiveUserName')
