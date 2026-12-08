from django.db.models import Exists, OuterRef
from rest_framework.views import APIView

from ..access.queries import context
from ..shared.errors import require
from ..shared.views import item_response, validated
from . import serializers as inputs
from .models import SupplierAgreement, SupplierSettlementDefault
from .queries import agreement_row, order_date, order_queryset, order_row, overview, records, supplier_for, supplier_profiles
from .import_queries import require_supplier
from .services import close_agreement, create_agreement, execute, patch_agreement, request_agreement, save_settlement_default


class SupplierOverviewView(APIView):
    def get(self, request, supplier_id):
        ctx = context(request); ctx.require_business()
        serializer = inputs.RelationQuery(data=request.query_params); serializer.is_valid(raise_exception=True)
        require_supplier(ctx, supplier_id, serializer.validated_data.get("ledgerId"))
        return item_response(overview(ctx, supplier_id, serializer.validated_data))


class SupplierOrdersView(APIView):
    def get(self, request, supplier_id):
        ctx = context(request); ctx.require_business()
        serializer = inputs.RelationQuery(data=request.query_params); serializer.is_valid(raise_exception=True); data = serializer.validated_data
        require_supplier(ctx, supplier_id, data.get("ledgerId"))
        query = order_queryset(ctx, data.get("ledgerId"), supplier_id)
        if data.get("status"):
            query = query.filter(status=data["status"])
        start, end = data.get("startDate"), data.get("endDate")
        rows = []
        for row in query:
            day = order_date(row)
            if start and day < start:
                continue
            if end and day > end:
                continue
            rows.append(order_row(row, include_lines=True))
        return item_response({"items": rows, "total": len(rows)})


class SupplierRecordsView(APIView):
    def get(self, request, supplier_id):
        ctx = context(request); ctx.require_business()
        serializer = inputs.RelationQuery(data=request.query_params); serializer.is_valid(raise_exception=True); require_supplier(ctx, supplier_id, serializer.validated_data.get("ledgerId"))
        return item_response(records(ctx, supplier_id, serializer.validated_data))


class SettlementDefaultView(APIView):
    def get(self, request, supplier_id):
        ctx = context(request); ctx.require_business()
        serializer = inputs.RelationQuery(data=request.query_params); serializer.is_valid(raise_exception=True); profile = supplier_for(ctx, supplier_id, serializer.validated_data.get("ledgerId")).first()
        require(profile is not None, "供应商不存在或无权访问", code="NOT_FOUND", status=404)
        row = SupplierSettlementDefault.objects.filter(supplier_id=supplier_id).first()
        return item_response({"custom": {"id": str(row.pk), "ledgerId": "", "supplierId": str(row.supplier_id), "settlementMethod": row.settlement_method, "settlementTerms": row.settlement_terms, "paymentMethod": row.payment_method, "note": row.note, "version": str(row.row_version)} if row else None, "sources": overview(ctx, supplier_id, serializer.validated_data)["settlementDefault"]["sources"]})

    def put(self, request, supplier_id):
        ctx = context(request); data = validated(inputs.SettlementDefaultInput, request)
        return item_response(save_settlement_default(ctx, supplier_id, data))


class AgreementCollection(APIView):
    def get(self, request):
        ctx = context(request); ctx.require_business(); serializer = inputs.RelationQuery(data=request.query_params); serializer.is_valid(raise_exception=True); data = serializer.validated_data
        allowed = supplier_profiles(ctx).filter(supplier_id=OuterRef("supplier_id"))
        query = SupplierAgreement.objects.filter(Exists(allowed), **({"supplier_id": data["supplierId"]} if data.get("supplierId") else {})).prefetch_related("receipts")
        if data.get("status"): query = query.filter(status=data["status"])
        from .return_queries import rows_for
        from django.utils import timezone
        agreements = list(query)
        new_rows = {x['id']: x for x in rows_for([x for x in agreements if x.return_category], timezone.now())}
        return item_response({"items": [new_rows[str(row.pk)] if row.return_category else agreement_row(row) for row in agreements], "total": len(agreements)})

    def post(self, request):
        ctx = context(request); data = validated(inputs.AgreementInput, request)
        return item_response(create_agreement(ctx, data), status=201)


class AgreementDetailView(APIView):
    def patch(self, request, pk):
        ctx = context(request); data = validated(inputs.AgreementPatchInput, request); agreement = SupplierAgreement.objects.filter(pk=pk).first(); require(agreement is not None and supplier_for(ctx, agreement.supplier_id, agreement.ledger_id).exists(), "合作约定不存在或无权访问", code="NOT_FOUND", status=404)
        return item_response(execute(ctx, None, data["operationId"], {"kind": "agreement-patch", "id": str(agreement.pk), **data}, lambda: patch_agreement(ctx, SupplierAgreement.objects.select_for_update().get(pk=agreement.pk), data)))


class AgreementActionView(APIView):
    action = None
    serializer = None
    def post(self, request, pk):
        ctx = context(request); data = validated(self.serializer, request); agreement = SupplierAgreement.objects.filter(pk=pk).first(); require(agreement is not None and supplier_for(ctx, agreement.supplier_id, agreement.ledger_id).exists(), "合作约定不存在或无权访问", code="NOT_FOUND", status=404)
        callback = {"request": request_agreement, "close": close_agreement}[self.action]
        return item_response(execute(ctx, None, data["operationId"], {"kind": self.action, "id": str(agreement.pk), **data}, lambda: callback(ctx, SupplierAgreement.objects.select_for_update().get(pk=agreement.pk), data)))


class AgreementRequestView(AgreementActionView):
    action = "request"; serializer = inputs.AgreementRequestInput


class AgreementCloseView(AgreementActionView):
    action = "close"; serializer = inputs.AgreementCloseInput
