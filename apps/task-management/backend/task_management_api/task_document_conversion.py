"""Local ACL audience checks before automatically making task titles plain text."""
from collections import defaultdict
from copy import deepcopy

from . import task_document as graph
from .models import (AppPermissionRule, TaskCompanyTreePermission,
    TaskDepartmentTreePermission, TaskUserView)
from .permissions import APP_PERMISSION_ADMIN, _employee_is_active
from .task_permissions import (_active_department_directory, _related_rows,
    department_tree_effective_rules, identity, request_user_id, task_source_namespace)


def detach_task_positions(data, tasks, title_for, *, remove_originals=False):
    """Retire shared identities without removing independent reference branches."""
    changed = deepcopy(data)
    originals = []
    detached = set()
    for row in changed["nodes"]:
        task = tasks.get(row.get("taskId"))
        if task is None:
            continue
        if remove_originals and row["type"] == "task":
            originals.append(row["id"])
            continue
        title = title_for(row, task)
        row.pop("taskId")
        row.update(type="text", text=title, version=row.get("version", 1) + 1)
        detached.add(row["id"])
    graph.preserve_detached_text_capacity(changed, detached)
    return graph.remove(changed, originals) if originals else changed


class AutomaticTextTitles:
    """Compare audiences in batches; no per-user queries or Auth requests.

    All local-task administrators already read local tasks, so they cannot be
    newly exposed by detachment. Personal-work supervision uses the owner's
    projection, hence the owner is the relevant personal document audience.
    Company partial readers do not see plain text and are deliberately absent.
    """

    def __init__(self, request, documents, tasks):
        self.request = request
        self.directory = _active_department_directory(request)
        self.members = {key: {person["userId"] for person in row["members"]}
            for key, row in self.directory.items()}
        fields = ("scope_type", "target_id", "target_name", "permission_level")
        self.company_rules = list(TaskCompanyTreePermission.objects.values(*fields))
        self.department_rules = defaultdict(list)
        for rule in TaskDepartmentTreePermission.objects.filter(department_id__in=self.directory).values("department_id", *fields):
            self.department_rules[rule["department_id"]].append(rule)
        namespaces = [document.namespace for document in documents]
        namespaces.extend(task_source_namespace(task) for task in tasks)
        view_ids = {namespace[3] for namespace in namespaces if namespace[3] is not None}
        self.views = {view.pk: view for view in TaskUserView.objects.filter(pk__in=view_ids).prefetch_related("permissions")}
        self.audiences = {}
        self.task_readers = {}
        self.administrators = None

    def _administrator_readers(self):
        if self.administrators is not None:
            return self.administrators
        rules = list(AppPermissionRule.objects.filter(permission=APP_PERMISSION_ADMIN)
            .values_list("scope_type", "target_id"))
        administrators = {identity(target) for scope, target in rules if scope == "employee"}
        excluded = {identity(target) for scope, target in rules if scope == "excludedEmployee"}
        direct = {identity(target) for scope, target in rules if scope == "department"}
        subtree = {identity(target) for scope, target in rules if scope == "departmentSub"}
        current_user = request_user_id(self.request)
        if getattr(self.request, "auth_can_use_system_admin", None) is True:
            administrators.add(current_user)

        # These are Auth's original system departments, before custom app
        # departments replace employee memberships. Never fetch inside the lock.
        snapshot = getattr(self.request, "_task_raw_auth_org_snapshot", None)
        prepared = getattr(self.request, "_task_prepared_org_snapshot", None)
        if (isinstance(snapshot, (tuple, list)) and len(snapshot) == 3
                and (prepared is None or snapshot[2] == prepared[2])):
            departments, employees, _ = snapshot
            parents = {identity(row.get("deptId")): identity(row.get("parentDeptId"))
                for row in departments if isinstance(row, dict) and identity(row.get("deptId"))}
            ancestors = {}
            for department_id in parents:
                path, current = set(), department_id
                while current in parents and current not in path:
                    path.add(current)
                    current = parents[current]
                ancestors[department_id] = path
            for employee in employees:
                if not isinstance(employee, dict) or not _employee_is_active(employee):
                    continue
                user_id = identity(employee.get("userId"))
                if not user_id:
                    continue
                # The directory's whitelist flag describes other readers. It
                # never overrides this request's effective-user introspection.
                if user_id != current_user and employee.get("isSystemAdmin") is True:
                    administrators.add(user_id)
                if user_id in excluded:
                    continue
                memberships = {identity(row.get("deptId"))
                    for row in employee.get("departments", []) if isinstance(row, dict)} & parents.keys()
                if memberships & direct or any(ancestors[key] & subtree for key in memberships):
                    administrators.add(user_id)
        administrators.discard("")
        self.administrators = administrators
        return administrators

    def _rules_readers(self, rules):
        excluded = {identity(rule["targetId"]) for rule in rules if rule["scopeType"] == "excludedEmployee"}
        readers = set()
        for rule in rules:
            scope, target = rule["scopeType"], identity(rule["targetId"])
            if not target or rule["permissionLevel"] not in {"view", "manage"}:
                continue
            if scope == "employee":
                readers.add(target)
            elif scope in {"department", "departmentSub"} and target.isascii() and target.isdigit():
                readers.update(self.members.get(int(target), set()) - excluded)
        return readers

    @staticmethod
    def _rules(rows):
        return [{"scopeType": row["scope_type"], "targetId": row["target_id"],
            "permissionLevel": row["permission_level"]} for row in rows]

    def audience(self, namespace, *, archived_owner=False):
        key = (namespace, archived_owner)
        if key in self.audiences:
            return self.audiences[key]
        scope, department_id, owner, view_id = namespace
        readers = set()
        if scope == "company":
            readers = self._rules_readers(self._rules(self.company_rules))
        elif scope == "department" and department_id in self.directory:
            readers = self._rules_readers(department_tree_effective_rules(
                self.request, department_id, self.department_rules[department_id]))
        elif scope == "person":
            if view_id is None:
                if owner:
                    readers.add(owner)
            else:
                view = self.views.get(view_id)
                if view and view.key in {"", "personal", "memo"} and (archived_owner or not view.is_deleted):
                    readers.add(view.owner_user_id)
                    if not view.is_deleted and view.key == "":
                        readers.update(self._rules_readers([{"scopeType": rule.scope_type,
                            "targetId": rule.target_id, "permissionLevel": rule.permission_level}
                            for rule in view.permissions.all()]))
        self.audiences[key] = readers
        return readers

    def title(self, document, task):
        # External source grants are actor-scoped and cannot be inferred from
        # local ACLs or either kind of local-task administrator.
        if task.record_origin != "local":
            return ""
        if task.pk not in self.task_readers:
            namespace = task_source_namespace(task)
            readers = set(self.audience(namespace, archived_owner=True))
            assignees = _related_rows(task, "assignees")
            readers.update(identity(row.user_id) for row in assignees)
            if not assignees and task.assignee_user_id:
                readers.add(identity(task.assignee_user_id))
            # Receiving department readers can see a task regardless of its
            # source scope; title detachment must follow the same ACL.
            if task.assignee_department_id:
                readers.update(self.audience(("department", task.assignee_department_id, "", None)))
            self.task_readers[task.pk] = readers
        audience = self.audience(document.namespace)
        readers = self.task_readers[task.pk]
        if audience <= readers or audience <= readers | self._administrator_readers():
            return task.content
        return ""
