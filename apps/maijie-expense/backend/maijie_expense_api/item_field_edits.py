"""Independent descriptive edits, inside the amendment lock/version checks."""
from .information_catalogs import accounting_directory
from .matter_groups import normalize_matter_groups
from .models import ExpenseApprovalAction
from .services import ExpenseValidationError, date_value, request_user_id, request_user_name, text_value


INDEPENDENT_FIELDS = {
    "accountingSubject": ("accountingSubject", "accounting_subject"),
    "matterGroup": ("matterGroupId", "matter_group_id"),
    "description": ("description", "description"),
    "remark": ("remark", "remark"),
    "date": ("date", "expense_date"),
    "origin": ("origin", "origin"),
    "destination": ("destination", "destination"),
}


def save_independent_field(request, claim, item, payload, uploads, metadata, node_id, key, digest):
    from .item_amendments import AUDIT_FIELDS, audit_display, audit_snapshot

    field = payload["editField"]
    data_key, model_field = INDEPENDENT_FIELDS[field]
    raw = payload["items"][0]
    adding_group = "newMatterGroup" in payload
    if set(raw) != {data_key} or uploads or metadata or (adding_group and field != "matterGroup"):
        raise ExpenseValidationError("单项修改不能同时修改其他内容")
    label = AUDIT_FIELDS[data_key]
    if not isinstance(raw[data_key], str):
        raise ExpenseValidationError(f"{label}格式错误")
    value = text_value(raw, data_key, label, {"matterGroup": 80, "remark": 500}.get(field, 255),
                       required=field in {"description", "date"})
    groups = claim.matter_groups or []
    if field == "accountingSubject":
        if value and value != item.accounting_subject and value not in accounting_directory()["expenseAccountingSubjects"]:
            raise ExpenseValidationError("财务核算科目未启用或不存在")
        # Empty explicitly removes the override; the UI displays the category default.
    elif field == "date":
        value = date_value(value, label)
    elif field == "matterGroup":
        if adding_group:
            group = payload["newMatterGroup"]
            if not isinstance(group, dict) or not value or value != group.get("id"):
                raise ExpenseValidationError("新事项分组必须关联本次修改的费用")
            try:
                groups = normalize_matter_groups([*groups, group])
            except ValueError as exc:
                raise ExpenseValidationError(str(exc)) from exc
        if value and value not in {group["id"] for group in groups}:
            raise ExpenseValidationError("事项分组不存在")

    before = audit_snapshot(item, claim)
    # No full-row normalization: preserve financials, attachments, ownership
    # snapshots and any pending ownership guard even on incomplete legacy rows.
    setattr(item, model_field, value)
    item.save(update_fields=[model_field, "updated_at"])
    claim.revision += 1
    claim_fields = ["revision", "updated_at"]
    if adding_group:
        claim.matter_groups = groups
        claim_fields.append("matter_groups")
    claim.save(update_fields=claim_fields)
    after = audit_snapshot(item, claim)
    ExpenseApprovalAction.objects.create(
        claim=claim, node=claim.current_node, node_id=node_id, submission_round=claim.submission_round,
        operation_key=key, request_digest=digest, action="edit_item", actor_id=request_user_id(request),
        actor_name=request_user_name(request), note=f"修改第 {item.sort_order + 1} 条费用的{label}，已恢复未阅",
        changes={"itemId": str(item.pk), "stableId": str(item.stable_id), "revision": claim.revision,
                 "actorId": str(getattr(request, "auth_actor_user_id", "") or request_user_id(request)),
                 "actorName": str(getattr(request, "auth_actor_name", "") or request_user_name(request)),
                 "before": before, "after": after,
                 "fields": [{"field": data_key, "label": label, "before": audit_display(data_key, before[data_key], claim),
                             "after": audit_display(data_key, after[data_key], claim)}]},
    )
    return claim
