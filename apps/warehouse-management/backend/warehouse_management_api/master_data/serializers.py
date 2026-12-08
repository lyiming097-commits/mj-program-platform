"""Explicit HTTP representations; field names preserve the warehouse API contract."""
from rest_framework import serializers
from ..platform_api.serializers import RecordSerializer, StrictSerializer, StringIdField, DecimalStringField, IsoDateTimeField
from .models import Warehouse, WarehouseLocation, Material, MaterialCompanyProfile, MaterialTreeRelation, BarcodeRule, BarcodeLabel, BarcodeLabelWarehouseScope


class WarehouseSerializer(RecordSerializer):
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    code = serializers.CharField(read_only=True)
    name = serializers.CharField(read_only=True)
    warehouseType = serializers.CharField(read_only=True, source='warehouse_type')
    locationDescription = serializers.CharField(read_only=True, source='location_description')
    capacity = DecimalStringField(read_only=True, places=6)
    managerUserId = serializers.CharField(read_only=True, source='manager_user_id')
    managerName = serializers.CharField(read_only=True, source='manager_name')
    status = serializers.CharField(read_only=True)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = Warehouse
        fields = ('companyId', 'id', 'code', 'name', 'warehouseType', 'locationDescription', 'capacity', 'managerUserId', 'managerName', 'status', 'createdAt', 'updatedAt', 'version')


class WarehouseInputSerializer(StrictSerializer):
    version = serializers.CharField(required=False, allow_blank=True)
    companyId = StringIdField(required=False)
    code = serializers.CharField(required=False, allow_blank=True, max_length=64)
    name = serializers.CharField(required=False, allow_blank=True, max_length=255)
    warehouseType = serializers.CharField(required=False, allow_blank=True, max_length=64)
    locationDescription = serializers.CharField(required=False, allow_blank=True, max_length=255)
    capacity = DecimalStringField(required=False, places=6)
    managerUserId = serializers.CharField(required=False, allow_null=True, allow_blank=True, max_length=64)
    managerName = serializers.CharField(required=False, allow_blank=True, max_length=128)
    status = serializers.CharField(required=False, allow_blank=True, max_length=16)

class WarehouseLocationSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    warehouseId = StringIdField(read_only=True, source='warehouse_id')
    code = serializers.CharField(read_only=True)
    zone = serializers.CharField(read_only=True)
    category = serializers.CharField(read_only=True)
    carrier = serializers.CharField(read_only=True)
    allocationStrategy = serializers.CharField(read_only=True, source='allocation_strategy')
    smartFeatures = serializers.CharField(read_only=True, source='smart_features')
    pickingRoute = serializers.CharField(read_only=True, source='picking_route')
    capacity = DecimalStringField(read_only=True, places=6)
    occupied = DecimalStringField(read_only=True, places=6)
    status = serializers.CharField(read_only=True)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = WarehouseLocation
        fields = ('id', 'warehouseId', 'code', 'zone', 'category', 'carrier', 'allocationStrategy', 'smartFeatures', 'pickingRoute', 'capacity', 'occupied', 'status', 'createdAt', 'updatedAt', 'version')


class WarehouseLocationInputSerializer(StrictSerializer):
    version = serializers.CharField(required=False, allow_blank=True)
    warehouseId = StringIdField(required=False)
    code = serializers.CharField(required=False, allow_blank=True, max_length=64)
    zone = serializers.CharField(required=False, allow_blank=True, max_length=64)
    category = serializers.CharField(required=False, allow_blank=True, max_length=128)
    carrier = serializers.CharField(required=False, allow_blank=True, max_length=128)
    allocationStrategy = serializers.CharField(required=False, allow_blank=True, max_length=255)
    smartFeatures = serializers.CharField(required=False, allow_blank=True, max_length=255)
    pickingRoute = serializers.CharField(required=False, allow_blank=True, max_length=255)
    capacity = DecimalStringField(required=False, places=6)
    occupied = DecimalStringField(required=False, places=6)
    status = serializers.CharField(required=False, allow_blank=True, max_length=16)
    companyId = StringIdField(required=False)

class MaterialSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    code = serializers.CharField(read_only=True)
    name = serializers.CharField(read_only=True)
    category = serializers.SerializerMethodField()
    categoryId = StringIdField(source='category_node_id', read_only=True)

    def get_category(self, row):
        return row.category_node.name if row.category_node_id else row.category

    def to_representation(self, instance):
        from .categories.tree import catalog, metadata
        if 'categoryCatalog' not in self.context:
            self.context['categoryCatalog'] = catalog() if instance.category_node_id else None
        if instance.category_node_id and self.context['categoryCatalog'] is None:
            self.context['categoryCatalog'] = catalog()
        result = super().to_representation(instance)
        nodes = self.context['categoryCatalog'] or {}
        result.update(metadata(nodes.get(instance.category_node_id), nodes))
        from .catalog_sync.readiness import blocked_reason
        binding = getattr(instance,'catalog_binding',None)
        reason = blocked_reason(instance)
        result.update(sourceMaterialId=str(binding.pk) if binding else None,
                      businessUsable=not reason, blockedReason=reason,
                      materialCategory=binding.source_snapshot.get('materialCategory','') if binding else '')
        return result
    specification = serializers.CharField(read_only=True)
    unit = serializers.CharField(read_only=True)
    commonUnit = serializers.CharField(read_only=True, source='common_unit')
    safetyStock = serializers.SerializerMethodField()
    def get_safetyStock(self, row): return '0.000000'
    minimumStock = serializers.SerializerMethodField()
    def get_minimumStock(self, row): return '0.000000'
    maximumStock = serializers.SerializerMethodField()
    def get_maximumStock(self, row): return '0.000000'
    status = serializers.CharField(read_only=True)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = Material
        fields = ('id', 'code', 'name', 'category', 'categoryId', 'specification', 'unit', 'commonUnit', 'safetyStock', 'minimumStock', 'maximumStock', 'status', 'createdAt', 'updatedAt', 'version')


class MaterialCompanyProfileSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    companyId = StringIdField(read_only=True, source='company_id')
    materialId = StringIdField(read_only=True, source='material_id')
    defaultWarehouseId = StringIdField(read_only=True, source='default_warehouse_id')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = MaterialCompanyProfile
        fields = ('id', 'companyId', 'materialId', 'defaultWarehouseId', 'createdAt', 'updatedAt', 'version')


class MaterialCompanyProfileInputSerializer(StrictSerializer):
    version = serializers.CharField(required=False, allow_blank=True)
    companyId = StringIdField(required=False)
    materialId = StringIdField(required=False)
    defaultWarehouseId = StringIdField(required=False, allow_null=True)

class MaterialTreeRelationSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    parentMaterialId = StringIdField(read_only=True, source='parent_material_id')
    componentMaterialId = StringIdField(read_only=True, source='component_material_id')
    sortOrder = serializers.IntegerField(read_only=True, source='sort_order')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')

    class Meta:
        model = MaterialTreeRelation
        fields = ('id', 'parentMaterialId', 'componentMaterialId', 'sortOrder', 'createdAt')


class BarcodeRuleSerializer(RecordSerializer):
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    barcodeType = serializers.CharField(read_only=True, source='barcode_type')
    prefix = serializers.CharField(read_only=True)
    formatPattern = serializers.CharField(read_only=True, source='format_pattern')
    scene = serializers.CharField(read_only=True)
    template = serializers.CharField(read_only=True)
    bindingRule = serializers.CharField(read_only=True, source='binding_rule')
    status = serializers.CharField(read_only=True)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = BarcodeRule
        fields = ('companyId', 'id', 'barcodeType', 'prefix', 'formatPattern', 'scene', 'template', 'bindingRule', 'status', 'createdAt', 'updatedAt', 'version')


class BarcodeRuleInputSerializer(StrictSerializer):
    version = serializers.CharField(required=False, allow_blank=True)
    companyId = StringIdField(required=False)
    barcodeType = serializers.CharField(required=False, allow_blank=True, max_length=32)
    prefix = serializers.CharField(required=False, allow_blank=True, max_length=32)
    formatPattern = serializers.CharField(required=False, allow_blank=True, max_length=255)
    scene = serializers.CharField(required=False, allow_blank=True, max_length=255)
    template = serializers.CharField(required=False, allow_blank=True, max_length=128)
    bindingRule = serializers.CharField(required=False, allow_blank=True, max_length=128)
    status = serializers.CharField(required=False, allow_blank=True, max_length=16)

class BarcodeLabelSerializer(RecordSerializer):
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    code = serializers.CharField(read_only=True)
    barcodeType = serializers.CharField(read_only=True, source='barcode_type')
    targetType = serializers.CharField(read_only=True, source='target_type')
    targetId = serializers.CharField(read_only=True, source='target_id')
    targetSnapshot = serializers.CharField(read_only=True, source='target_snapshot')
    scene = serializers.CharField(read_only=True)
    printedAt = IsoDateTimeField(read_only=True, source='printed_at')
    status = serializers.CharField(read_only=True)
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = BarcodeLabel
        fields = ('companyId', 'id', 'code', 'barcodeType', 'targetType', 'targetId', 'targetSnapshot', 'scene', 'printedAt', 'status', 'createdAt', 'updatedAt', 'version')


class BarcodeLabelInputSerializer(StrictSerializer):
    version = serializers.CharField(required=False, allow_blank=True)
    companyId = StringIdField(required=False)
    code = serializers.CharField(required=False, allow_blank=True, max_length=512)
    barcodeType = serializers.CharField(required=False, allow_blank=True, max_length=32)
    targetType = serializers.CharField(required=False, allow_blank=True, max_length=32)
    targetId = serializers.CharField(required=False, allow_blank=True, max_length=128)
    targetSnapshot = serializers.CharField(required=False, allow_blank=True, max_length=500)
    scene = serializers.CharField(required=False, allow_blank=True, max_length=128)
    printedAt = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    status = serializers.CharField(required=False, allow_blank=True, max_length=16)

class BarcodeLabelWarehouseScopeSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    barcodeLabelId = StringIdField(read_only=True, source='barcode_label_id')
    warehouseId = StringIdField(read_only=True, source='warehouse_id')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')

    class Meta:
        model = BarcodeLabelWarehouseScope
        fields = ('id', 'barcodeLabelId', 'warehouseId', 'createdAt')


class BarcodeLabelWarehouseScopeInputSerializer(StrictSerializer):
    version = serializers.CharField(required=False, allow_blank=True)
    barcodeLabelId = StringIdField(required=False)
    warehouseId = StringIdField(required=False)
    companyId = StringIdField(required=False)
