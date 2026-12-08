"""Bind a procurement return to the commercial split restart and confirmation."""
from types import SimpleNamespace

from .models import ProcurementProjection, ProcurementReturn
from .protocol import obj, require, text
from ..services.order_execution import execution_history
from ..services.order_stage_restart import confirmed_stage, stage_events, stage_restart_details


def current_open_return(order, projection=None):
    if order.deleted_at or order.archived_at or order.lifecycle in ("cancelled", "completed"):
        return None
    if projection is None:
        projection = ProcurementProjection.objects.filter(order=order).first()
    if not projection or projection.intake.get("eventType") != "intake_returned":
        return None
    event = projection.intake
    latest = order.procurement_releases.order_by("-revision").first()
    if not latest or latest.action != "upsert" or str(latest.pk) != event["releaseId"]:
        return None
    progress = projection.progress
    if int(progress.get("intakeResultVersion") or 0) > int(event["resultVersion"]):
        return None
    return ProcurementReturn.objects.select_related("event__release").filter(
        order=order, status="open", event_id=event["eventId"], event__applied=True,
    ).first()


def has_split_reset(order, back):
    return any(
        event.get("action") == "restart_stage"
        and (event.get("after") or {}).get("procurementReturnId") == str(back.pk)
        for event in order.execution_history or [] if isinstance(event, dict)
    )


def restart_split(order, back):
    """Caller holds the order lock and has checked that this return is current."""
    if has_split_reset(order, back):
        return False
    operator = back.original["operator"]
    service = SimpleNamespace(auth_actor_user_id="service:procurement-return", auth_actor_name="采购退回同步")
    before = {"confirmed": confirmed_stage(order, "split", stage_events(order)[0].get("split", {}))}
    after = {
        **stage_restart_details("split"),
        "procurementReturnId": str(back.pk),
        "procurementReturnEventId": str(back.event_id),
        "procurementOperator": operator,
        "procurementReturnedAt": back.original["occurredAt"],
    }
    execution_history(order, service, "restart_stage", before, after)
    # The order save invalidates active publication leases through observe_order.
    order.save(update_fields=["execution_history", "updated_at", "updated_by_id", "updated_by_name"])
    return True


def split_return_summary(order):
    if not any(isinstance(event, dict) and (event.get("after") or {}).get("procurementReturnId")
               for event in order.execution_history or []):
        return None
    back = current_open_return(order)
    if not back or not has_split_reset(order, back):
        return None
    original = back.original
    line_names = {line["sourceLineId"]: line["itemName"]
                  for line in back.event.release.snapshot["payload"]["lines"]}
    return {
        "returnId": str(back.pk), "returnVersion": str(back.version),
        "reason": original["return"]["reason"],
        "issues": [{**issue, "itemName": line_names.get(issue["sourceLineId"])}
                   for issue in original["return"]["issues"]],
        "operatorName": original["operator"].get("name") or original["operator"]["userId"],
        "occurredAt": original["occurredAt"],
        "needsConfirmation": not confirmed_stage(order, "split", stage_events(order)[0].get("split", {})),
    }


def visible_split_return_summary(order, request):
    summary = split_return_summary(order)
    if not summary:
        return None
    from ..api.sales_records import _can_edit_order
    from ..services.order_stage_access import stage_access
    _, roles = stage_access(request)
    if roles and (_can_edit_order(request, order) or "manager" in roles):
        return summary
    return None


def confirm_return(order, request, data):
    from ..services.order_stage_access import can_enter_order
    summary = split_return_summary(order)
    resolution = data.get("returnResolution")
    if not summary:
        require(resolution is None, "采购退回已变化，请刷新订单后核对", "RETURN_VERSION_CONFLICT", 409)
        return None
    require(str(data.get("updatedAt") or "").strip(), "缺少订单版本，请刷新后重试", "SALES_RECORD_REVISION_REQUIRED", 409)
    require(can_enter_order(request, order), "当前账号无权重提本订单的采购需求", "ORDER_FORBIDDEN", 403)
    require(resolution is not None, "请在拆单确认窗口填写采购退回处理说明", "RETURN_RESOLUTION_REQUIRED", 409)
    obj(resolution, ["returnId", "expectedReturnVersion", "resolutionNote"])
    require(resolution["returnId"] == summary["returnId"]
            and resolution["expectedReturnVersion"] == summary["returnVersion"],
            "采购退回已变化，请刷新订单后核对", "RETURN_VERSION_CONFLICT", 409)
    return {**resolution, "resolutionNote": text(resolution["resolutionNote"], "处理说明", 2000).strip()}


def confirmed_resolution(order, back):
    event = stage_events(order)[0].get("split", {})
    resolution = (event.get("after") or {}).get("procurementReturnResolution") or {}
    if (confirmed_stage(order, "split", event)
            and resolution.get("returnId") == str(back.pk)
            and resolution.get("expectedReturnVersion") == str(back.version)
            and has_split_reset(order, back)):
        return resolution
    return None
