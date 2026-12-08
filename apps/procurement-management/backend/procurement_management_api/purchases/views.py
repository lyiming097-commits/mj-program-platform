from rest_framework.views import APIView
from ..shared.read_scopes import related_filters
from ..shared.views import ScopedReadView, validated, item_response
from ..shared.serializers import CommandSerializer, NoteCommand
from ..access.queries import context
from ..access.permissions import visible_purchases
from .queries import purchase_detail, return_detail
from .read_model import prepare_purchase_page
from .models import ReturnRequest
from .serializers import (
    PurchaseInput,
    PurchaseUpdate,
    AllocationsInput,
    ContractCommand,
    ContractReview,
    FollowupInput,
    ReturnInput,
    ReturnLogistics,
    ReturnResult,
)
from . import services, return_services


class PurchaseView(ScopedReadView):
    query = staticmethod(visible_purchases)
    serialize = staticmethod(purchase_detail)
    prepare_page = staticmethod(prepare_purchase_page)

    def get(self, request, pk=None):
        def query(ctx):
            filters=related_filters(request.query_params,{"taskId":"allocations__task_id","taskProductId":"allocations__task_product_id","lineId":"lines__id"})
            return visible_purchases(ctx).filter(**filters).distinct()
        self.query = query
        return super().get(request, pk)

    def post(self, request, pk=None):
        if pk is not None:
            return self.http_method_not_allowed(request)
        ctx = context(request)
        return item_response(
            purchase_detail(
                services.save_purchase(ctx, validated(PurchaseInput, request)), ctx
            ),
            status=201,
        )

    def put(self, request, pk=None):
        if pk is None:
            return self.http_method_not_allowed(request)
        ctx = context(request)
        return item_response(
            purchase_detail(
                services.save_purchase(ctx, validated(PurchaseUpdate, request), pk, document_part='contract'), ctx
            )
        )


class PurchaseAction(APIView):
    actions = {
        "allocations": (AllocationsInput, services.allocate),
        "generate-contract": (CommandSerializer, services.generate_contract),
        "submit": (ContractCommand, services.submit),
        "review": (ContractReview, services.review),
        "order": (ContractCommand, services.place_order),
        "followups": (FollowupInput, services.followup),
        "returns": (ReturnInput, return_services.request_return),
    }

    def post(self, request, pk, operation):
        cls, service = self.actions[operation]
        ctx = context(request)
        if operation == "review":
            ctx.require_approve()
        obj = service(ctx, pk, validated(cls, request))
        return item_response(
            (return_detail if operation == "returns" else purchase_detail)(obj, ctx)
        )


class PurchaseDocumentView(APIView):
    def get(self, request, pk):
        from django.shortcuts import get_object_or_404
        from .document_services import order_document
        return item_response(order_document(get_object_or_404(visible_purchases(context(request)), pk=pk)))

    def put(self, request, pk):
        from .document_services import save_order_document, order_document
        from .serializers import OrderDocumentUpdate
        ctx = context(request)
        return item_response(order_document(save_order_document(ctx, pk, validated(OrderDocumentUpdate, request))))


class PurchaseContractDraftView(APIView):
    def put(self, request, pk):
        from .document_services import save_contract_draft
        from .serializers import ContractDraftUpdate
        ctx = context(request)
        return item_response(purchase_detail(save_contract_draft(ctx, pk, validated(ContractDraftUpdate, request)), ctx))


class PurchaseContractPrefillView(APIView):
    def get(self, request, pk):
        from django.shortcuts import get_object_or_404
        from .contract_prefill import contract_prefill
        ctx = context(request)
        ctx.require_business()
        order = get_object_or_404(visible_purchases(ctx).select_related(
            'ledger', 'supplier_profile__supplier'), pk=pk)
        return item_response(contract_prefill(ctx, order))


class ReturnView(ScopedReadView):
    query = staticmethod(
        lambda ctx: ReturnRequest.objects.filter(order__in=visible_purchases(ctx))
    )
    serialize = staticmethod(return_detail)


class ReturnAction(APIView):
    actions = {
        "cancel": (NoteCommand, return_services.cancel_return),
        "logistics": (ReturnLogistics, return_services.logistics),
        "resolutions": (ReturnResult, return_services.resolve),
    }

    def post(self, request, pk, operation):
        cls, service = self.actions[operation]
        ctx = context(request)
        return item_response(
            return_detail(service(ctx, pk, validated(cls, request)), ctx)
        )
