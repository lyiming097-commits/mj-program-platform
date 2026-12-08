"""Explicit personal exceptions to the presales task self-review restriction.

Approved on 2026-11-19 for 陈子耀. Match the stable Auth userId, never a
display name, request payload permission flag, or the proxy operator's ID.
This does not grant application access, CRM scope, or another user's reviews.
"""

SELF_REVIEW_USER_IDS = frozenset({"0557471237729016"})


def allows_self_review(user_id):
    return isinstance(user_id, str) and user_id in SELF_REVIEW_USER_IDS


def is_personal_self_review(task):
    return (task.assignee_user_id == task.reviewer_user_id
            and allows_self_review(task.reviewer_user_id))
