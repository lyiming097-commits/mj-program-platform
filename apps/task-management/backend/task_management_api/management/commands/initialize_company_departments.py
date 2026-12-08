"""Preview/apply the approved one-time replacement of company task owners."""
import hashlib
import json

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from task_management_api.models import AppConfigurationRevision, TaskAssignee, TaskHistoryLog, TaskItem, TaskWorkspace
from task_management_api.org_client import get_auth_organization_snapshot, get_auth_organization_revision
from task_management_api.task_assignment import assignment_scope, smallest_departments
from task_management_api.task_permissions import bump_workspace_revision, selectable_task_departments


INITIALIZATION_KEY = "company-department-assignment-20261117"


def build_plan(departments, employees, *, overrides=None, clear_users=(), keep_users=(), lock=False):
    overrides = overrides or {}
    people = {str(row.get("userId")): row for row in employees}
    local = {str(row.auth_department_id): row for row in selectable_task_departments()}
    query = TaskItem.objects.filter(is_task=True, is_deleted=False, record_origin="local").order_by("pk")
    if lock:
        query = query.select_for_update()
    changes, unresolved, kept = [], [], []
    for task in query.prefetch_related("assignees"):
        if assignment_scope(task) != "company":
            continue
        assignees = list(task.assignees.all())
        ids = [row.user_id for row in assignees] or ([task.assignee_user_id] if task.assignee_user_id else [])
        if not ids:
            continue
        if len(ids) != 1:
            unresolved.append({"taskId": task.pk, "reason": "multiple-assignees", "userIds": ids})
            continue
        user_id = ids[0]
        person = people.get(user_id, {})
        candidates = smallest_departments(person, departments)
        candidate_ids = [str(row.get("deptId") or row.get("id")) for row in candidates]
        target_auth_id = str(overrides.get(user_id) or "")
        if user_id in keep_users:
            kept.append({"taskId": task.pk, "userId": user_id})
            continue
        if not target_auth_id and user_id not in clear_users and len(candidate_ids) == 1:
            target_auth_id = candidate_ids[0]
        if user_id not in clear_users and not target_auth_id:
            unresolved.append({"taskId": task.pk, "userId": user_id, "name": person.get("name") or task.assignee_user_name,
                "reason": "ambiguous-departments" if candidates else "missing-department",
                "departments": [{"id": str(row.get("deptId") or row.get("id")), "name": row.get("name")} for row in candidates]})
            continue
        if target_auth_id and target_auth_id not in local:
            raise CommandError("Target department is not currently selectable in the task directory")
        target = local.get(target_auth_id)
        changes.append({"taskId": task.pk, "version": task.version, "userId": user_id,
            "userName": person.get("name") or task.assignee_user_name,
            "departmentId": target.pk if target else None, "departmentName": target.name if target else "",
            "previousDepartmentId": task.assignee_department_id,
            "previousDepartmentName": task.assignee_department_name})
    plan = {"changes": changes, "unresolved": unresolved, "kept": kept}
    plan["planDigest"] = hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return plan


class Command(BaseCommand):
    help = "Replace company task assignees with their lowest actual department, once; default is read-only."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expected-plan", default="")
        parser.add_argument("--department-for", action="append", default=[], metavar="USER_ID=AUTH_DEPARTMENT_ID")
        parser.add_argument("--clear-user", action="append", default=[])
        parser.add_argument("--keep-user", action="append", default=[])

    def handle(self, *args, **options):
        overrides = {}
        for value in options["department_for"]:
            user, separator, department = value.partition("=")
            if not separator or not user or not department:
                raise CommandError("Use --department-for USER_ID=AUTH_DEPARTMENT_ID")
            overrides[user] = department
        if set(options["clear_user"]) & (set(overrides) | set(options["keep_user"])) or set(overrides) & set(options["keep_user"]):
            raise CommandError("One user cannot have conflicting resolution choices")
        departments, employees, revision = get_auth_organization_snapshot()
        apply = options["apply"]
        with transaction.atomic():
            if not apply and connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION READ ONLY")
            workspace = (TaskWorkspace.objects.select_for_update() if apply else TaskWorkspace.objects).first()
            if workspace is None:
                raise CommandError("No task workspace exists")
            if AppConfigurationRevision.objects.filter(key=INITIALIZATION_KEY).exists():
                self.stdout.write(json.dumps({"alreadyApplied": True, "changed": 0}))
                return
            plan = build_plan(departments, employees, overrides=overrides, clear_users=options["clear_user"],
                keep_users=options["keep_user"], lock=apply)
            if apply:
                if plan["unresolved"]:
                    raise CommandError("Unresolved department choices remain; specify each choice before applying")
                if options["expected_plan"] != plan["planDigest"] or get_auth_organization_revision() != revision:
                    raise CommandError("Tasks or organization changed; obtain a new read-only plan")
                for change in plan["changes"]:
                    TaskAssignee.objects.filter(task_id=change["taskId"]).delete()
                    # Avoid save() normalizing dates or touching workflow history.
                    TaskItem.objects.filter(pk=change["taskId"]).update(assignee_user_id="", assignee_user_name="",
                        assignee_department_id=change["departmentId"], assignee_department_name=change["departmentName"],
                        version=change["version"] + 1, actor_user_id=INITIALIZATION_KEY, updated_at=timezone.now())
                    TaskHistoryLog.objects.create(target_type="task", target_id=str(change["taskId"]),
                        action="company_department_initialized", action_label="公司任务改为部门分配",
                        actor_user_id=INITIALIZATION_KEY, actor_name="用户授权的数据整理",
                        summary=f"分配对象：{change['userName']} → {change['departmentName'] or '待分配'}",
                        details={**change, "orgRevision": revision, "planDigest": plan["planDigest"]})
                AppConfigurationRevision.objects.create(key=INITIALIZATION_KEY, revision=1)
                if plan["changes"]:
                    bump_workspace_revision(workspace, actor_id=INITIALIZATION_KEY)
            self.stdout.write(json.dumps({"apply": apply, "orgRevision": revision, "taskCount": len(plan["changes"]), **plan}, ensure_ascii=False))
