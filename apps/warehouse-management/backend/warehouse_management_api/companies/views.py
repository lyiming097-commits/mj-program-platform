from .models import WarehouseCompany
from .serializers import WarehouseCompanySerializer, WarehouseCompanyInputSerializer
from ..master_data.base_views import MasterDataViewSet


class WarehouseCompanyViewSet(MasterDataViewSet):
    queryset = WarehouseCompany.objects.all()
    serializer_class = WarehouseCompanySerializer
    input_serializer_class = WarehouseCompanyInputSerializer
