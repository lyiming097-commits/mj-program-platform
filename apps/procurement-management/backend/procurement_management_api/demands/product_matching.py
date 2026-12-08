from decimal import Decimal, InvalidOperation
from django.utils import timezone
from ..product_sync.models import ProductSyncBinding
from ..product_sync.queries import product_metadata
from ..shared.errors import require
from ..shared.serializers import wire


def validate_product_match(line, item, *, ctx=None):
    binding = ProductSyncBinding.objects.select_for_update().filter(pk=line["sourceProductId"], item=item).first()
    require(binding and binding.status == "ready" and not binding.deleted,
            "来源产品已删除或同步异常，请重新选择具体产品", code="PRODUCT_UNAVAILABLE", status=409)
    require(line.get("sourceProductRevision") == binding.observed_revision,
            "产品档案已变化，请刷新并重新确认", code="PRODUCT_CHANGED", status=409)
    row = binding.source_snapshot
    final = {"itemCode": row["code"].strip(), "itemName": row["name"].strip(), "unit": row["unit"].strip(), "quantity": str(line["quantity"])}
    require(all(line[k] == final[k] for k in ("itemCode", "itemName", "unit")),
            "请采用产品档案的标准编码、名称和单位", code="PRODUCT_STANDARD_CHANGED", status=409)
    confirmation = line.get("matchConfirmation")
    require(isinstance(confirmation, dict) and isinstance(confirmation.get("original"), dict) and isinstance(confirmation.get("final"), dict),
            "请核对原单与档案信息并确认产品匹配", code="PRODUCT_CONFIRMATION_REQUIRED")
    require(confirmation.get("sourceProductRevision") == binding.observed_revision,
            "产品确认已失效，请重新确认", code="PRODUCT_CONFIRMATION_EXPIRED", status=409)
    actual = confirmation["final"]
    try:
        quantity_equal = Decimal(str(actual.get("quantity"))) == line["quantity"]
    except (ValueError, TypeError, InvalidOperation):
        quantity_equal = False
    require(quantity_equal and all(actual.get(k) == final[k] for k in ("itemCode", "itemName", "unit")),
            "产品或数量已修改，请重新核对确认", code="PRODUCT_CONFIRMATION_EXPIRED", status=409)
    original = confirmation["original"]
    require(len(str(original)) <= 12000 and all(isinstance(original.get(k, ""), str) for k in ("itemCode", "itemName", "unit")), "原单内容格式无效")
    differences = [k for k in ("itemCode", "itemName", "unit") if original.get(k, "").strip() and original[k].strip() != final[k]]
    require(not differences or confirmation.get("differencesConfirmed") is True,
            "原单与档案存在差异，请明确确认采用档案标准值", code="PRODUCT_DIFFERENCE_CONFIRMATION_REQUIRED")
    require("unit" not in differences or confirmation.get("quantityConfirmed") is True,
            "原单与档案单位不同，请明确核对数量；系统不换算数量", code="PRODUCT_QUANTITY_CONFIRMATION_REQUIRED")
    require(not binding.obsolete or confirmation.get("obsoleteConfirmed") is True,
            "所选产品已淘汰，请明确确认继续使用", code="OBSOLETE_PRODUCT_CONFIRMATION_REQUIRED")
    require(bool(final["itemCode"]) or confirmation.get("explicitSelection") is True,
            "无编码产品必须选择具体档案", code="PRODUCT_SELECTION_REQUIRED")
    snapshot = {"product": product_metadata(binding), "original": original, "final": final,
                "confirmation": confirmation, "differences": differences,
                "confirmedBy": ctx.user_id if ctx else "",
                "actorUserId": getattr(ctx, "actor_user_id", "") if ctx else "",
                "isProxy": bool(getattr(ctx, "is_proxy", False)), "confirmedAt": timezone.now().isoformat()}
    return wire(snapshot)
