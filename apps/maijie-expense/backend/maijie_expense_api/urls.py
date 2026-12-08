from django.urls import path
from .department_settings import department_settings
from .project_settings import project_settings, project_options
from .information_catalogs import information_catalog
from .item_reviews import item_review, item_reviews_batch
from .item_amendments import item_amendment
from .item_deletions import item_deletion
from .claim_amendments import claim_basic_amendment

from .views import (
    claim_detail, payment_proof,
    approval_add_approver,
    approval_collection,
    approval_decision,
    cc_collection,
    cc_mark_read,
    attachment_download,
    claim_collection,
    claim_save,
    claim_delete,
    claim_withdraw,
    configuration_item,
    expense_item_invoice_supplement,
    health,
    health_live,
    health_ready,
    invoice_ocr_recognize,
    organization_directory,
    report_collection,
    role_collection,
    session,
)


urlpatterns = [
    path("health/", health, name="app-health"),
    path("health/live", health_live, name="app-health-live"),
    path("health/ready", health_ready, name="app-health-ready"),
    path("session/", session, name="session"),
    path("claims", claim_collection, name="claim-collection"),
    path("claims/save", claim_save, name="claim-save"),
    path("claims/<int:claim_id>", claim_detail, name="claim-detail"),
    path("claims/<int:claim_id>/payment-proof", payment_proof, name="payment-proof"),
    path("ocr/recognize", invoice_ocr_recognize, name="invoice-ocr-recognize"),
    path("claims/<int:claim_id>/withdraw", claim_withdraw, name="claim-withdraw"),
    path("claims/<int:claim_id>/delete", claim_delete, name="claim-delete"),
    path("approvals", approval_collection, name="approval-collection"),
    path("approvals/<int:claim_id>/decision", approval_decision, name="approval-decision"),
    path("approvals/<int:claim_id>/basic/amend", claim_basic_amendment, name="expense-basic-amendment"),
    path("approvals/<int:claim_id>/items/<int:item_id>/review", item_review, name="expense-item-review"),
    path("approvals/<int:claim_id>/items/<int:item_id>/amend", item_amendment, name="expense-item-amendment"),
    path("approvals/<int:claim_id>/items/<int:item_id>/delete", item_deletion, name="expense-item-deletion"),
    path("approvals/<int:claim_id>/items/review-batch", item_reviews_batch, name="expense-items-review-batch"),
    path("approvals/<int:claim_id>/approvers", approval_add_approver, name="approval-add-approver"),
    path("cc", cc_collection, name="cc-collection"),
    path("cc/<int:record_id>/read", cc_mark_read, name="cc-mark-read"),
    path("reports/claims", report_collection, name="report-claim-collection"),
    path("attachments/<int:attachment_id>/download", attachment_download, name="attachment-download"),
    path("items/<int:item_id>/invoice-supplement", expense_item_invoice_supplement, name="expense-item-invoice-supplement"),
    path("directory", organization_directory, name="organization-directory"),
    path("settings/departments", department_settings, name="department-settings"),
    path("settings/projects", project_settings, name="project-settings"),
    path("projects", project_options, name="expense-project-options"),
    path("settings/information-catalogs/<slug:kind>", information_catalog, name="information-catalog"),
    path("settings/roles", role_collection, name="role-collection"),
    path("settings/config/<slug:key>", configuration_item, name="configuration-item"),
]
