from django.urls import path, re_path
from .views import PurchaseView, PurchaseAction, PurchaseDocumentView, PurchaseContractDraftView, PurchaseContractPrefillView
from ..warehouse.collaboration_views import DispatchView
from .approval_views import PurchaseApprovals

from .prepurchase_views import PrePurchases, MakingPreview, MakePurchase, MadePurchases, CancelMadePurchase, PrePurchaseExport, MadePurchaseExport, TransferBalance

from .prepurchase_options import DocumentFilterOptions, MadeFilterOptions

urlpatterns = [
    path('pre-purchases/filter-options', DocumentFilterOptions.as_view()),
    path('made/filter-options', MadeFilterOptions.as_view()),
    path('approvals', PurchaseApprovals.as_view()),
    path("pre-purchases", PrePurchases.as_view()),
    path("pre-purchases/export", PrePurchaseExport.as_view()),
    path("pre-purchases/<uuid:pk>/transfer", TransferBalance.as_view()),
    path("pre-purchases/<uuid:pk>", PrePurchases.as_view()),
    path("making/preview", MakingPreview.as_view()),
    path("making/confirm", MakePurchase.as_view()),
    path("made/export", MadePurchaseExport.as_view()),
    path("made", MadePurchases.as_view()),
    path("<uuid:pk>/cancel-made", CancelMadePurchase.as_view()),
    path("<uuid:pk>/document", PurchaseDocumentView.as_view()),
    path("<uuid:pk>/contract-draft", PurchaseContractDraftView.as_view()),
    path("<uuid:pk>/contract-prefill", PurchaseContractPrefillView.as_view()),
    path('warehouse-dispatches', DispatchView.as_view()),
    path("", PurchaseView.as_view()),
    path("<uuid:pk>", PurchaseView.as_view()),
    re_path(
        r"^(?P<pk>[0-9a-f-]{36})/(?P<operation>allocations|generate-contract|submit|review|order|followups|returns)$",
        PurchaseAction.as_view(),
    ),
]
