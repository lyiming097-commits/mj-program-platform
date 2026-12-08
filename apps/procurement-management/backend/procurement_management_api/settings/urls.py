from django.urls import path

from .views import BusinessSettingsView, GlobalSettingsView, RemovedLedgerSettingsView, MaterialReassignmentPreview

urlpatterns = [
    path("material-purchasers/preview", MaterialReassignmentPreview.as_view()),
    path("global", GlobalSettingsView.as_view()),
    path("ledgers/<uuid:ledger_id>", RemovedLedgerSettingsView.as_view()),
    path("business", BusinessSettingsView.as_view()),
]
