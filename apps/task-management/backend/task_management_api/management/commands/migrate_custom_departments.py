import hashlib
import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import F, Q

from task_management_api import custom_departments as custom
from task_management_api.department_usage import coverage
from task_management_api.models import (
    TaskCategory, TaskCompanyTreePermission, TaskDepartment, TaskDepartmentCollaborationEntry,
    TaskDepartmentDirectoryState, TaskDepartmentMember, TaskDepartmentTreePermission, TaskDepartmentUsageAudit,
    TaskDepartmentUsageScope, TaskItem, TaskRecipient, TaskTagPermission, TaskTreeNode, TaskUserViewPermission, TaskWorkspace,
)
from task_management_api.org_client import get_auth_organization_revision, get_auth_organization_snapshot


STAGED = "staged-custom-departments"
TASK_FIELDS = ("tree_department", "origin_department", "source_department", "assignee_department")


def plan(departments, people, revision):
    previous = TaskDepartmentUsageScope.objects.filter(key="default").first()
    groups = custom.initial_groups(departments, previous)
    enabled = [s for g in groups for s in g["sources"]]
    owners = coverage(departments, enabled)
    local = {str(d.auth_department_id): d.pk for d in TaskDepartment.objects.filter(directory_source="dingtalk")}
    mapped = {local[k]: local[v] for k, v in owners.items() if k in local and v in local and k != v}
    for group in groups:
        group["legacyIds"] = sorted(old for old, target in mapped.items() if str(target) == group["id"])
    members = custom.resolve(groups, departments, people)
    ids = [int(g["id"]) for g in groups] + list(mapped)
    condition = Q()
    for field in TASK_FIELDS:
        condition |= Q(**{field+"_id__in": ids})
    rows = list(TaskItem.objects.filter(condition).order_by("pk").values_list("pk", *TASK_FIELDS))
    node_ids = list(TaskTreeNode.objects.filter(tree_department_id__in=ids).order_by("pk").values_list("pk", flat=True))
    data = {"groups": groups, "memberIds": {k: sorted(v) for k, v in members.items()},
            "routing": sorted(mapped.items()), "orgRevision": revision, "scopeRevision": previous.revision if previous else 0,
            "tasks": rows, "nodes": node_ids}
    digest = hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return data, digest


def transfer_acl(mapping):
    # A small-group grant on its own destination is covered by the new
    # department's live member rules. Do not freeze people into lasting grants.
    targets = [str(key) for key in mapping]
    for model in (TaskCompanyTreePermission, TaskTagPermission, TaskUserViewPermission):
        if model.objects.filter(scope_type__in=["department", "departmentSub"], target_id__in=targets).exists():
            raise CommandError("外部对象仍向被吸收的小组单独授权，需核对该授权的目标")
    for rule in TaskDepartmentTreePermission.objects.filter(
            scope_type__in=["department", "departmentSub", "excludedDept"], target_id__in=targets):
        if rule.scope_type == "department" and mapping[int(rule.target_id)] == rule.department_id:
            rule.delete()
        else:
            raise CommandError("存在无法等价合并的小组授权")


def activate(data, people, departments):
    groups, mapping = data["groups"], dict(data["routing"])
    keys = {g["id"] for g in groups}
    transfer_acl(mapping)
    # Move identities, not copies. Node IDs and every parent edge survive.
    for old, target in mapping.items():
        name = next(g["name"] for g in groups if g["id"] == str(target))
        for field in TASK_FIELDS:
            extra = {"assignee_department_name": name} if field == "assignee_department" else {}
            TaskItem.objects.filter(**{field+"_id": old}).update(**{field+"_id": target}, **extra)
        TaskCategory.objects.filter(tree_department_id=old).update(tree_department_id=target)
        TaskTreeNode.objects.filter(tree_department_id=old).update(tree_department_id=target)
        for r in TaskRecipient.objects.filter(department_id=old, recipient_type="department"):
            other = TaskRecipient.objects.filter(task_id=r.task_id, recipient_type="department", target_id=str(target)).exclude(pk=r.pk).first()
            if other:
                if r.read_at and not other.read_at:
                    TaskRecipient.objects.filter(pk=other.pk).update(read_at=r.read_at)
                r.delete()
            else:
                TaskRecipient.objects.filter(pk=r.pk).update(department_id=target, target_id=str(target), target_name=name)
        for row in TaskDepartmentCollaborationEntry.objects.filter(department_id=old):
            if TaskDepartmentCollaborationEntry.objects.filter(department_id=target, business_date=row.business_date,
                    task_id=row.task_id, relationship=row.relationship).exists():
                row.delete()
            else:
                TaskDepartmentCollaborationEntry.objects.filter(pk=row.pk).update(department_id=target)
        # Never merge different ACLs automatically onto a larger tree.
        if TaskDepartmentTreePermission.objects.filter(department_id=old).exists():
            raise CommandError(f"旧部门 {old} 有独立权限，需先核对后迁移")
    TaskDepartment.objects.filter(pk__in=keys).update(directory_source="custom", auth_department_id=None,
                                                     parent_id=None, updated_by="custom-departments")
    custom.materialize(groups, departments, people)
    TaskDepartmentUsageScope.objects.create(key=custom.KEY, revision=1, rules=groups, updated_by=custom.KEY)
    TaskDepartmentUsageAudit.objects.create(before_rules=None, after_rules=groups, revision=1,
        org_revision=data["orgRevision"], user_id=custom.KEY, actor_user_id=custom.KEY)
    TaskDepartmentDirectoryState.objects.update_or_create(pk=1, defaults={"org_revision": data["orgRevision"]})
    TaskWorkspace.objects.filter(key="default").update(revision=F("revision")+1)


def inherited_manager_plan(state, org_revision):
    baseline = TaskDepartmentUsageAudit.objects.filter(
        revision=1, before_rules__isnull=True, user_id=custom.KEY, actor_user_id=custom.KEY,
    ).order_by("pk").first()
    inherited = {g["id"]: g["managerUserId"] for g in baseline.after_rules if g["managerUserId"]} if baseline else {}
    if inherited:
        changes = TaskDepartmentUsageAudit.objects.filter(pk__gt=baseline.pk, revision__lte=state.revision)
        for audit in changes.order_by("pk"):
            # The legacy usage scope shares the audit table but has no group IDs.
            after = {g["id"]: g["managerUserId"] for g in audit.after_rules if "id" in g}
            before = {g["id"]: g["managerUserId"] for g in (audit.before_rules or []) if "id" in g}
            for key in inherited.keys() & before.keys():
                if before[key] != after.get(key):
                    del inherited[key]
    changed = [g["id"] for g in state.rules if g["managerUserId"] and inherited.get(g["id"]) == g["managerUserId"]]
    reset = set(changed)
    groups = [{**g, "managerUserId": ""} if g["id"] in reset else g for g in state.rules]
    digest = hashlib.sha256(json.dumps([state.revision, org_revision, groups], sort_keys=True).encode()).hexdigest()
    return groups, changed, digest


class Command(BaseCommand):
    help = "Plan, stage or activate task-owned departments based on the saved usage scope."

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--stage", action="store_true")
        mode.add_argument("--apply", action="store_true")
        parser.add_argument("--expected-plan")
        parser.add_argument("--reset-inherited-managers", action="store_true")

    def reset_managers(self, options):
        if options["stage"]:
            raise CommandError("主管初始化修正仅支持预览或应用")
        departments, people, org_revision = get_auth_organization_snapshot()
        with transaction.atomic():
            if options["apply"]:
                TaskWorkspace.objects.select_for_update().get(key="default")
            state = TaskDepartmentUsageScope.objects.filter(key=custom.KEY).first()
            if not state:
                raise CommandError("自定义部门尚未初始化")
            groups, changed, digest = inherited_manager_plan(state, org_revision)
            if options["apply"]:
                if digest != options["expected_plan"] or get_auth_organization_revision() != org_revision:
                    raise CommandError("部门设置或组织目录已变化，请重新核对主管初始化计划")
                if changed:
                    custom.materialize(groups, departments, people)
                    actor = "reset-inherited-managers"
                    TaskDepartmentUsageAudit.objects.create(before_rules=state.rules, after_rules=groups,
                        revision=state.revision + 1, org_revision=org_revision, user_id=actor, actor_user_id=actor)
                    state.rules, state.revision, state.updated_by = groups, state.revision + 1, actor
                    state.save()
                    TaskDepartmentDirectoryState.objects.update_or_create(pk=1, defaults={"org_revision": org_revision})
                    TaskWorkspace.objects.filter(key="default").update(revision=F("revision") + 1)
        self.stdout.write(json.dumps({"digest": digest, "departments": len(changed), "apply": options["apply"]}))

    def handle(self, *args, **options):
        if options["reset_inherited_managers"]:
            return self.reset_managers(options)
        if TaskDepartmentUsageScope.objects.filter(key=custom.KEY).exists():
            self.stdout.write("already active")
            return
        departments, people, revision = get_auth_organization_snapshot()
        with transaction.atomic():
            if options["apply"] or options["stage"]:
                TaskWorkspace.objects.select_for_update().get(key="default")
                if TaskDepartmentUsageScope.objects.filter(key=custom.KEY).exists():
                    self.stdout.write("already active")
                    return
            data, digest = plan(departments, people, revision)
            if options["apply"] or options["stage"]:
                if digest != options["expected_plan"] or get_auth_organization_revision() != revision:
                    raise CommandError("部门、人员或任务归属已变化，请重新核对迁移计划")
                if options["apply"]:
                    activate(data, people, departments)
                else:
                    TaskDepartmentUsageScope.objects.update_or_create(key=STAGED, defaults={
                        "rules": {"digest": digest, **data}, "updated_by": custom.KEY})
            self.stdout.write(json.dumps({"digest": digest, "departments": len(data["groups"]),
                "people": len(set().union(*map(set, data["memberIds"].values()))),
                "taskRecordsIncludingLabelsAndHistory": len(data["tasks"]), "treePositionsIncludingHistory": len(data["nodes"]),
                "stage": options["stage"], "apply": options["apply"]}))
