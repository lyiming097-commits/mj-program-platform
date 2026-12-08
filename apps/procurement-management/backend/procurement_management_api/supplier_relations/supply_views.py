from django.db.models import Q
from rest_framework.views import APIView

from ..access.queries import context
from ..shared.errors import require
from ..shared.views import item_response, page_response, validated
from . import supply_queries as queries, supply_serializers as inputs, supply_services as services
from . import supply_directory
from . import material_directory
from .material_scope import archive_items


class Materials(APIView):
    def get(self, request):
        serializer = inputs.MaterialQuery(data=dict(request.query_params.items()))
        serializer.is_valid(raise_exception=True)
        groups, supplies = material_directory.query(context(request), serializer.validated_data)
        return page_response(request, groups, material_directory.material_row,
                             prepare=lambda rows: material_directory.prepare_page(rows, supplies))


class SupplySuppliers(APIView):
    def get(self, request):
        serializer = inputs.SupplySupplierQuery(data=dict(request.query_params.items()))
        serializer.is_valid(raise_exception=True)
        rows, metadata = supply_directory.query(context(request), serializer.validated_data)
        response = page_response(request, rows, queries.supplier_row)
        response.data.update(metadata)
        return response


class Supplies(APIView):
    def get(self, request):
        serializer = inputs.SupplyQuery(data=dict(request.query_params.items()))
        serializer.is_valid(raise_exception=True)
        rows = queries.relations(context(request), serializer.validated_data).filter(item__material_binding__isnull=False)
        response = page_response(request, rows, queries.relation_row)
        response.data["capabilities"] = {"sharedSupplyReferencePrices": 1}
        return response

    def post(self, request):
        return item_response(services.create(context(request), validated(inputs.SupplyCreate, request)), status=201)


class SupplyDetail(APIView):
    def get(self, request, pk):
        row = queries.relations(context(request), {}).filter(pk=pk).first()
        require(row is not None, "供货关系不存在", code="NOT_FOUND", status=404)
        return item_response(queries.relation_row(row, include_source=True))

    def patch(self, request, pk):
        return item_response(services.patch(context(request), pk, validated(inputs.SupplyPatch, request)))

    def delete(self, request, pk):
        return item_response(services.delete(context(request), pk, validated(inputs.SupplyDelete, request)))


class SupplyResolve(APIView):
    def post(self, request):
        return item_response(queries.resolve(context(request), validated(inputs.SupplyResolve, request)))


class SupplyItems(APIView):
    """Search material identities without changing the existing catalog contract."""
    def get(self, request):
        context(request).require_business()
        query = archive_items().filter(enabled=True).order_by("code", "unit", "pk")
        if request.query_params.get("unit"):
            query = query.filter(unit=request.query_params["unit"])
        term = request.query_params.get("q", "").strip()
        if term:
            query = query.filter(Q(code__icontains=term) | Q(name__icontains=term) | Q(model__icontains=term))
        return page_response(request, query, lambda row: {"id": str(row.pk), "code": row.code, "name": row.name, "model": row.model, "unit": row.unit})
