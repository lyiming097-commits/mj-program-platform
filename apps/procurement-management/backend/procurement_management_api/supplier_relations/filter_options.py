from rest_framework.views import APIView
from ..access.queries import context
from ..shared.filter_options import filter_options
from . import supply_serializers as inputs, supply_queries, material_directory


class SupplyFilterOptions(APIView):
    materials = False

    def get(self, request):
        serializer = (inputs.MaterialFilterOptions if self.materials else inputs.SupplyFilterOptions)(data=request.query_params.dict())
        serializer.is_valid(raise_exception=True)
        params = dict(serializer.validated_data)
        params.pop('unit', None)
        params.pop('unitExact', None)
        ctx = context(request)
        if self.materials:
            rows, _ = material_directory.query(ctx, params)
            # Drop the list projection, retain the catalog restrictions and annotations.
            rows = rows.values('material_unit')
            field = 'material_unit'
        else:
            rows = supply_queries.relations(ctx, params).filter(item__material_binding__isnull=False)
            field = 'display_unit'
        return filter_options(request, rows, value_field=field)


class MaterialFilterOptions(SupplyFilterOptions):
    materials = True
