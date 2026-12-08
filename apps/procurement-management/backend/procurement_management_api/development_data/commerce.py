"""Commerce V1 fixtures for explicitly invoked development tools, never an API.

Products must already have a real, ready Product Archive binding. This module
does not create product identities or bypass the normal commerce intake rules.
"""
from copy import deepcopy
from uuid import UUID, uuid4, uuid5

from django.utils import timezone

from ..catalogs.models import Ledger
from ..commerce_bridge.intake import apply_release
from ..commerce_bridge.models import CommerceSource
from ..commerce_bridge.protocol import signature
from ..product_sync.models import ProductSyncBinding
from ..shared.errors import require


def release_fixture(ctx, data, *, revision=1):
    ledger = Ledger.objects.get(pk=data["ledgerId"])
    order_id = str(data.get("id") or uuid4())
    previous = CommerceSource.objects.filter(source_order_id=order_id).first()
    now = timezone.now().isoformat()
    timestamp = (previous.snapshot["publishedAt"]
                 if previous and previous.applied_revision == revision else now)
    rows = []
    for index, line in enumerate(data["lines"], 1):
        binding = ProductSyncBinding.objects.select_related("item").filter(item_id=line["itemId"]).first()
        require(binding is not None and binding.item_id and binding.status == "ready" and not binding.deleted,
                "开发销售来源需先同步正式产品档案，不允许猜测产品身份",
                code="PRODUCT_MAPPING_REQUIRED", status=409)
        standard = binding.source_snapshot
        final = {"itemCode": line.get("itemCode", standard["code"]),
                 "itemName": line.get("itemName", standard["name"]),
                 "unit": line.get("unit", standard["unit"]), "quantity": str(line["quantity"])}
        confirmation = {
            "original": deepcopy(final), "final": deepcopy(final),
            "sourceProductRevision": binding.observed_revision, "explicitSelection": True,
            "differencesConfirmed": False, "quantityConfirmed": False, "obsoleteConfirmed": False,
            "confirmedByUserId": ctx.user_id, "actorUserId": ctx.actor_user_id,
            "isProxy": ctx.is_proxy, "confirmedAt": timestamp,
            **line.get("matchConfirmation", {}),
        }
        rows.append({
            "sourceLineId": f"line-{index}", "sourceContractLineId": f"contract-line-{index}",
            "lineNo": index, "productArchiveId": str(binding.pk),
            "productArchiveRevision": line.get("sourceProductRevision", binding.observed_revision),
            **final, "model": line.get("model", binding.item.model),
            "brand": line.get("brand", binding.item.brand), "perUnitQuantity": None,
            "requestedDueDate": line.get("requestedDueDate") or data["requestedDueDate"],
            "isCustom": line.get("isCustom", False),
            **{key: line.get(key, "") for key in (
                "customizationContent", "materialAttribute", "salesType", "shippingMethod", "labelContent", "note")},
            "productMatch": confirmation,
        })
    header = {key: data.get(key, "") for key in (
        "contractNumber", "packagingMethod", "orderType", "warrantyPeriod", "note")}
    payload = {
        **header, "companySubjectId": ledger.subject_id, "companyName": ledger.name,
        "documentDate": data["documentDate"], "title": data.get("title") or data["projectName"],
        "customerId": "development-customer", "customerName": data["customerName"],
        "projectName": data.get("projectName") or data["title"],
        "requesterUserId": data["requesterUserId"], "salesUserId": data["salesUserId"],
        "businessUserId": data.get("handlerUserId") or ctx.user_id, "deliveryTerms": "",
        "requestedDueDate": min(row["requestedDueDate"] for row in rows),
        "lines": rows, "attachments": [],
    }
    release = {
        "contractVersion": "commerce-procurement-v1", "sourceApp": "production-order-new",
        "releaseId": str(uuid5(UUID(order_id), f"development-release:{revision}")),
        "sourceOrderId": order_id, "sourceOrderNumber": data.get("number") or f"DD-TEST-{order_id}",
        "sourceRevision": str(revision), "sourceUpdatedAt": timestamp, "publishedAt": timestamp,
        "publishedBy": {"userId": ctx.user_id, "actorUserId": ctx.actor_user_id, "isProxy": ctx.is_proxy},
        "action": "upsert", "payload": payload,
    }
    release["contentSignature"] = signature(release)
    return release


def seed_commerce_order(ctx, data):
    from .rebuild.common import require_development
    require_development()
    ctx.require_business()
    release = release_fixture(ctx, data)
    apply_release(release)
    return CommerceSource.objects.get(source_order_id=release["sourceOrderId"]).document


def development_document(order_id):
    """Read new commerce fixtures or pre-existing local development records."""
    source = CommerceSource.objects.filter(source_order_id=order_id).select_related("document").first()
    if source:
        return source.document
    from ..demands.models import DemandDocument
    return DemandDocument.objects.get(pk=order_id)
