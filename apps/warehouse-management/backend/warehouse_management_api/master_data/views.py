from rest_framework.permissions import IsAuthenticated
from .models import Warehouse, WarehouseLocation, Material, MaterialCompanyProfile, MaterialTreeRelation, BarcodeRule, BarcodeLabel, BarcodeLabelWarehouseScope
from .serializers import WarehouseSerializer, WarehouseInputSerializer, WarehouseLocationSerializer, WarehouseLocationInputSerializer, MaterialSerializer, MaterialCompanyProfileSerializer, MaterialCompanyProfileInputSerializer, MaterialTreeRelationSerializer, BarcodeRuleSerializer, BarcodeRuleInputSerializer, BarcodeLabelSerializer, BarcodeLabelInputSerializer, BarcodeLabelWarehouseScopeSerializer, BarcodeLabelWarehouseScopeInputSerializer
from ..master_data.base_views import MasterDataViewSet


class WarehouseViewSet(MasterDataViewSet):
    queryset = Warehouse.objects.all()
    serializer_class = WarehouseSerializer
    input_serializer_class = WarehouseInputSerializer

class WarehouseLocationViewSet(MasterDataViewSet):
    queryset = WarehouseLocation.objects.all()
    serializer_class = WarehouseLocationSerializer
    input_serializer_class = WarehouseLocationInputSerializer

class MaterialViewSet(MasterDataViewSet):
    permission_classes = [IsAuthenticated]
    queryset = Material.objects.all()
    serializer_class = MaterialSerializer

    http_method_names = ['get', 'head', 'options']
    invalid_method_errors = {}

    def list(self, request, *args, **kwargs):
        from .catalog_sync.models import CatalogSyncState
        response = super().list(request, *args, **kwargs)
        state = CatalogSyncState.objects.filter(source='product-archive').first()
        response.data['catalogSource'] = {'source':'product-archive','active':bool(state and state.activated_at),
            'lastSyncedAt':state.last_success_at.isoformat() if state and state.last_success_at else None,
            'error':state.last_error if state else ''}
        return response

class MaterialCompanyProfileViewSet(MasterDataViewSet):
    queryset = MaterialCompanyProfile.objects.all()
    serializer_class = MaterialCompanyProfileSerializer
    input_serializer_class = MaterialCompanyProfileInputSerializer

class MaterialTreeRelationViewSet(MasterDataViewSet):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]
    invalid_method_errors = {}
    queryset = MaterialTreeRelation.objects.all()
    serializer_class = MaterialTreeRelationSerializer

class BarcodeRuleViewSet(MasterDataViewSet):
    queryset = BarcodeRule.objects.all()
    serializer_class = BarcodeRuleSerializer
    input_serializer_class = BarcodeRuleInputSerializer

class BarcodeLabelViewSet(MasterDataViewSet):
    queryset = BarcodeLabel.objects.all()
    serializer_class = BarcodeLabelSerializer
    input_serializer_class = BarcodeLabelInputSerializer

class BarcodeLabelWarehouseScopeViewSet(MasterDataViewSet):
    queryset = BarcodeLabelWarehouseScope.objects.all()
    serializer_class = BarcodeLabelWarehouseScopeSerializer
    input_serializer_class = BarcodeLabelWarehouseScopeInputSerializer
