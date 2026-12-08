"""Limit hydrated task rows while retaining every required ancestor."""
from django.db.models import Q

from .models import TaskItem, TaskTreeNode, TaskUserView, TaskTodoTimelineVersion
from .task_permissions import (request_user_id, is_company_admin, company_tree_permission_level,
                               department_tree_permission_levels, user_department_ids, user_department_scope_ids)


def workspace_candidate_ids(request, workspace, *, personal=False):
    user_id = request_user_id(request)
    if not user_id:
        return set()
    if not personal and is_company_admin(request, workspace):
        return None
    active = TaskItem.objects.filter(is_deleted=False)
    assigned = Q(assignee_user_id=user_id) | Q(assignees__user_id=user_id)
    nodes = TaskTreeNode.objects.filter(is_deleted=False, task__is_deleted=False)
    if personal:
        own_nodes = nodes.filter(tree_scope="person", tree_user_id=user_id).values("task_id")
        targeted = (assigned | Q(origin_scope="person", origin_user_id=user_id)
                    | Q(recipients__recipient_type="employee", recipients__target_id=user_id))
        personal_positions = nodes.filter(tree_scope="person", task_id__in=active.filter(targeted).values("pk"))
        stored_ids = set()
        for categories, placements in TaskTodoTimelineVersion.objects.filter(
                owner_user_id=user_id, is_archived=False).values_list("categories", "task_placements"):
            stored_ids.update(int(pk) for pk in placements if str(pk).isdigit())
            for row in [*categories, *placements.values()]:
                stored_ids.update(int(row[key]) for key in ("contentTaskId", "parentTaskId")
                                  if str(row.get(key, "")).isdigit())
        predicate = (assigned | Q(created_by_user_id=user_id) | Q(personal_work_owner_id=user_id) | Q(pk__in=own_nodes)
                     | Q(pk__in=personal_positions.values("task_id")) | Q(pk__in=stored_ids))
    else:
        department_ids = list(department_tree_permission_levels(request, workspace))
        member_ids = [str(pk) for pk in user_department_ids(user_id)]
        shared = Q(key="", is_deleted=False) & (Q(permissions__scope_type="employee", permissions__target_id=user_id)
            | Q(permissions__scope_type="department", permissions__target_id__in=member_ids)
            | Q(permissions__scope_type="departmentSub", permissions__target_id__in=user_department_scope_ids(request)))
        view_ids = TaskUserView.objects.filter(Q(owner_user_id=user_id) | shared).values("pk")
        containing = (Q(tree_scope="person", tree_user_id=user_id)
                      | Q(tree_scope="person", tree_view_id__in=view_ids)
                      | Q(tree_scope="department", tree_department_id__in=department_ids))
        source = (Q(source_scope="person", source_user_id=user_id, source_view__isnull=True)
                  | Q(source_scope="person", source_view_id__in=view_ids)
                  | Q(source_scope="department", source_department_id__in=department_ids))
        legacy = (Q(origin_scope="person", origin_user_id=user_id)
                  | Q(origin_scope="department", origin_department_id__in=department_ids))
        if company_tree_permission_level(request, workspace):
            containing |= Q(tree_scope="company")
            source |= Q(source_scope="company")
            legacy |= Q(origin_scope="company")
        predicate = (assigned | source | Q(source_scope="", personal_work_owner_id=user_id)
                     | (Q(source_scope="", personal_work_owner_id="") & legacy)
                     | Q(is_task=False, pk__in=nodes.filter(containing).values("task_id")))
    candidates = set(active.filter(predicate).values_list("pk", flat=True))
    # Only IDs/parent links are read here. Actual contents/relations are loaded
    # for candidates and their paths, then checked by the existing ACL code.
    links = {pk: (task_id, parent) for pk, task_id, parent in nodes.values_list("pk", "task_id", "parent_node_id")}
    task_parents = {}
    for task_id, parent in links.values():
        if parent:
            task_parents.setdefault(task_id, set()).add(parent)
    frontier = [parent for task_id in candidates for parent in task_parents.get(task_id, ())]
    seen = set()
    while frontier:
        pk = frontier.pop()
        if pk in seen or pk not in links:
            continue
        seen.add(pk)
        task_id, parent = links[pk]
        if task_id not in candidates:
            candidates.add(task_id)
            frontier.extend(task_parents.get(task_id, ()))
        if parent:
            frontier.append(parent)
    # Legacy category parents are rare but may connect two task paths. Keep
    # their namespace conservative until all imported positions are unified.
    if nodes.filter(category__isnull=False).exists():
        return None
    return candidates
