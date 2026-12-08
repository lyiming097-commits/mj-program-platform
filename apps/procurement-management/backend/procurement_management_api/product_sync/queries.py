"""Product presentation is separate from the BOM material's canonical fields."""
from .models import ProductSyncBinding


def product_metadata(binding):
    row = binding.source_snapshot
    return {"sourceProductId": binding.pk, "sourceProductRevision": binding.observed_revision,
            "code": row.get("code", "").strip(), "name": row.get("name", "").strip(), "model": row.get("model", "").strip(),
            "brand": row.get("brand", "").strip(), "unit": row.get("unit", "").strip(),
            "shortName": row.get("shortName", "").strip(), "status": row.get("status", ""),
            "lifecycle": row.get("lifecycle", ""), "obsolete": binding.obsolete,
            "deleted": binding.deleted, "syncStatus": binding.status, "categoryPath": row.get("categoryPath", []),
            "errorCode": binding.error_code, "errorMessage": binding.error_message}


def binding_for(item):
    try:
        return item.product_binding
    except ProductSyncBinding.DoesNotExist:
        return None


def sync_summary():
    from django.db.models import Count
    from .models import ProductSyncState
    state = ProductSyncState.objects.filter(pk="product-archive").first()
    return {"lastSuccessAt": state.last_success_at.isoformat() if state and state.last_success_at else None,
            "lastError": state.last_error if state else "", "inProgress": bool(state and state.mode),
            "counts": {row["status"]: row["count"] for row in ProductSyncBinding.objects.values("status").annotate(count=Count("pk"))},
            "issues": [{"sourceProductId": row.pk, "name": row.source_snapshot.get("name", ""), "code": row.error_code, "message": row.error_message}
                       for row in ProductSyncBinding.objects.filter(status="blocked").order_by("pk")[:100]]}
