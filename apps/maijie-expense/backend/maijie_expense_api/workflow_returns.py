"""Previous-node returns and the approval attempts they invalidate."""


def previous_return_target(claim):
    workflow = claim.workflow_snapshot or []
    for index in range(min(claim.workflow_index, len(workflow)) - 1, -1, -1):
        node = workflow[index]
        if node.get("type") in {"approval", "start"}:
            return {"nodeId": str(node.get("id") or ""), "name": node.get("name") or "报销申请",
                    "type": node["type"], "workflowIndex": index}
    return {"nodeId": "", "name": "报销申请", "type": "start", "workflowIndex": 0}


def return_target_index(claim, target):
    # IDs survive an inserted approver; a stored numeric position may not.
    return next((index for index, node in enumerate(claim.workflow_snapshot or [])
                 if str(node.get("id") or "") == target.get("nodeId")), 0)


def node_return_boundary(claim, node, actions=None):
    actions = list(claim.approval_actions.all()) if actions is None else actions
    index = next((index for index, entry in enumerate(claim.workflow_snapshot or [])
                  if str(entry.get("id") or "") == str(node.get("id") or "")), 0)
    for action in reversed(actions):
        if (action.action in {"return", "withdraw"} and action.submission_round == claim.submission_round
                and return_target_index(claim, action.return_target or {}) <= index):
            return action
    return None


def active_node_actions(claim, node, actions=None):
    actions = list(claim.approval_actions.all()) if actions is None else actions
    boundary = node_return_boundary(claim, node, actions)
    return [action for action in actions if action.submission_round == claim.submission_round
            and action.node_id == str(node.get("id") or "")
            and (boundary is None or action.pk > boundary.pk)]


def pending_return(claim, actions):
    latest = next((action for action in reversed(actions)
                   if action.action in {"return", "withdraw"} and action.submission_round == claim.submission_round), None)
    if latest and latest.action == "return" and (claim.status == "returned" or (
            claim.status in {"approving", "finance", "payment"} and latest.return_target
            and claim.workflow_index == return_target_index(claim, latest.return_target))):
        return latest
    return None


def current_review_events(claim, node):
    query = claim.item_reviews.filter(submission_round=claim.submission_round, node_id=str(node.get("id") or ""))
    boundary = node_return_boundary(claim, node)
    if boundary:
        # Every return increments claim revision; reviews from earlier visits are audit only.
        revision = (boundary.return_target or {}).get("revision")
        query = query.filter(claim_revision__gte=revision) if revision is not None else query.filter(created_at__gt=boundary.created_at)
    return query
