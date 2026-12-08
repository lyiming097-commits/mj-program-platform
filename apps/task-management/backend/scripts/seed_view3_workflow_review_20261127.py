"""One-time user-authorized workflow fixtures in Jiang's existing view 197.

Read-only by default. Apply requires the exact reviewed digest and a prior DB
backup. Never run at startup. Simulated process actors are explicitly labelled;
no identity, permission, notification or other document is created or changed.
"""
from copy import deepcopy
from datetime import timedelta
import hashlib
import json
import uuid

from django.db import connection, transaction
from django.test import RequestFactory
from django.utils import timezone

from task_management_api import task_document as graph, task_views as api
from task_management_api import task_workflow_withdrawal as withdrawal
from task_management_api.models import (TaskAssignee, TaskDeadlineExtension, TaskHistoryLog,
    TaskItem, TaskLeaderIntervention, TaskMindMapDocument, TaskMindMapOperation,
    TaskProcessRecord, TaskUserView, TaskWorkspace)
from task_management_api.task_document_service import _write
from task_management_api.task_document_views import projection
from task_management_api.task_permissions import bump_workspace_revision
from task_management_api.task_workflow_policy import can_transfer

OWNER = "01333608525827896521"
CHEN = "020922031237661893"
SIM_RECEIVER = "view3-fixture-receiver"
SIM_LEADER = "view3-fixture-leader"
NAMES = {OWNER: "江颂扬", CHEN: "陈吉学", SIM_RECEIVER: "模拟负责人", SIM_LEADER: "模拟领导", "": "未分配"}
ACTOR = "view3-fixtures-20261127"
ACTOR_NAME = "用户授权的测试数据配置"
OPERATION = uuid.UUID("a1c6c0e6-128a-464b-9cc7-4f9345bdf155")
DOCUMENT_ID = "55c9741d-80d7-571c-9993-a37ec3e13c74"
EXISTING = {2051, 2052, 2053, 2054, 2055, 2056, 2057, 2059, 2060}
GROUPS = {
    "sender": ("d68c3cdd-95d0-4812-8ae1-da38c1c174c3", "我发起的，负责人不是我"),
    "receiver": ("0678cc7d-e6fb-4436-91cd-9b2f31a8c5e3", "负责人是我，不是我发起的"),
    "self": ("0ef6f025-86a3-4a06-a84b-dbd215d64dde", "我发起的，负责人是我"),
    "neither": ("1fa82599-3d44-446c-8efa-e47d414d340a", "不是我发起的，负责人也不是我"),
}
STAGES = ["unassigned", "pending_acceptance", "not_started", "processing", "complete_pending",
    "terminate_pending", "leader_intervention", "completed", "terminated"]
LABELS = dict(zip(STAGES, ["未分配", "待接收", "待开始", "进行中", "完成待确认", "终止待确认", "领导介入", "已完成", "已终止"]))
REUSE = {("sender", "unassigned"): 2053, ("sender", "pending_acceptance"): 2052,
    ("sender", "complete_pending"): 2054, ("sender", "terminate_pending"): 2059,
    ("sender", "leader_intervention"): 2060, ("sender", "terminated"): 2057,
    ("self", "not_started"): 2051, ("self", "processing"): 2055, ("self", "completed"): 2056}


def scenarios():
    rows = []
    for role in GROUPS:
        for stage in STAGES:
            if role == "receiver" and stage == "unassigned":
                continue
            if role == "self" and stage not in {"not_started", "processing", "completed", "terminated"}:
                continue
            rows.append({"key": f"{role}:{stage}", "role": role, "stage": stage, "variant": "",
                "existingId": REUSE.get((role, stage))})
            if role == "receiver" and stage == "processing":
                rows.append({"key": f"{role}:{stage}:no-approval", "role": role, "stage": stage,
                    "variant": "非审批任务：完成直接结束"})
            if role in {"sender", "receiver"} and stage == "processing":
                rows.append({"key": f"{role}:{stage}:extension", "role": role, "stage": stage,
                    "variant": "延期申请待处理"})
            if role in {"sender", "receiver"} and stage == "leader_intervention":
                rows.append({"key": f"{role}:{stage}:other-requester", "role": role, "stage": stage,
                    "variant": "他人申请介入：我不能撤回"})
    for state, label in [("pending", "待我处理"), ("continued", "已支持继续：可撤回意见"),
            ("abandoned", "已支持终止：可撤回意见")]:
        rows.append({"key": f"leader:{state}", "role": "leader", "stage": "leader_intervention",
            "variant": label})
    return rows


def identity(row):
    creator = OWNER if row["role"] in {"sender", "self"} else CHEN
    receiver = {"sender": CHEN, "receiver": OWNER, "self": OWNER,
        "neither": SIM_RECEIVER, "leader": SIM_RECEIVER}[row["role"]]
    return creator, "" if row["stage"] == "unassigned" else receiver


def snapshot(item):
    return {field.attname: getattr(item, field.attname) for field in item._meta.concrete_fields}


def build_plan(lock=False):
    view = TaskUserView.objects.get(pk=197, owner_user_id=OWNER, name="视图3", is_deleted=False)
    document = (TaskMindMapDocument.objects.select_for_update() if lock else TaskMindMapDocument.objects).get(
        pk=DOCUMENT_ID, view=view, owner_user_id=OWNER, deleted_at=None)
    graph.validate(document.document)
    task_query = TaskItem.objects.filter(pk__in=EXISTING).order_by("pk")
    if lock:
        task_query = task_query.select_for_update()
    tasks = list(task_query)
    originals = {int(n["taskId"]): n["id"] for n in document.document["nodes"] if n["type"] == "task"}
    if set(originals) != EXISTING or len(tasks) != len(EXISTING):
        raise RuntimeError("View task set changed; review the current data before applying")
    for task in tasks:
        assert task.is_task and not task.is_deleted and task.record_origin == "local"
        assert str(task.original_document_id) == DOCUMENT_ID and task.original_document_node_id == originals[task.pk]
        assert not task.detail_text and not task.detail_html and not task.task_labels and not task.attachments.exists()
        assert task.created_by_user_id == OWNER and task.source_view_id == view.pk
    plan = {"view": snapshot(view), "document": snapshot(document),
        "tasks": [snapshot(t) for t in tasks],
        "assignees": list(TaskAssignee.objects.filter(task_id__in=EXISTING).order_by("pk").values()),
        "extensions": list(TaskDeadlineExtension.objects.filter(task_id__in=EXISTING).order_by("pk").values()),
        "interventions": list(TaskLeaderIntervention.objects.filter(task_id__in=EXISTING).order_by("pk").values()),
        "scenarios": scenarios(), "date": timezone.localdate().isoformat()}
    plan["digest"] = hashlib.sha256(json.dumps(plan, sort_keys=True, default=str).encode()).hexdigest()
    return plan, document, tasks


def process_record(task, action, user, before, after, text):
    return TaskProcessRecord.objects.create(task=task, action=action, from_stage=before, to_stage=after,
        content_html=f"<p>【模拟测试】{text}</p>", content_text=f"【模拟测试】{text}",
        user_id=user, user_name=NAMES[user], actor_user_id=ACTOR, actor_name=ACTOR_NAME,
        task_version=task.version)


def configure_task(task, row, document, node_id, now):
    today = timezone.localdate(now)
    creator, receiver = identity(row)
    prior_version = task.version if task else 0
    detail = (f"【人工模拟测试数据】{GROUPS.get(row['role'], ('', '我作为介入领导'))[1]} / "
        f"{LABELS[row['stage']]} / {row['variant'] or '标准场景'}。\n"
        f"发起人：{NAMES[creator]}；负责人：{NAMES[receiver]}。\n"
        "用于视图3逐项核对按钮及流转，不代表真实交办。其他人的提交均为用户授权模拟，历史操作者已明确标注。")
    values = dict(content="测试任务", detail_text=detail, detail_html="".join(f"<p>{line}</p>" for line in detail.splitlines()),
        is_task=True, record_origin="local", origin_scope="person", origin_user_id=creator,
        origin_user_name=NAMES[creator], created_by_user_id=creator, created_by_name=NAMES[creator],
        source_scope="person", source_user_id=OWNER, source_view_id=197, source_department_id=None,
        tree_scope="person", tree_user_id=OWNER, tree_department_id=None, origin_department_id=None,
        assignee_user_id=receiver, assignee_user_name=NAMES[receiver] if receiver else "",
        assignee_department_id=None, assignee_department_name="", planning_horizon="short",
        completion_confirmation_required=row["role"] != "self" and not row["key"].endswith("no-approval"),
        start_date=today + timedelta(days=7) if row["stage"] == "not_started" else today - timedelta(days=2),
        estimated_completion_date=today + timedelta(days=14), promised_completion_date=None,
        estimated_completion_set_at=now, workflow_stage="processing", pending_action="",
        pending_abandon_record_id=None, pending_deadline_extension_id=None, pending_leader_intervention_id=None,
        workflow_withdrawal={}, ended_at=None, acceptance_state="pending_acceptance", accepted_at=None,
        accepted_by_user_id="", accepted_by_name="", original_document_id=document.pk,
        original_document_node_id=node_id, actor_user_id=ACTOR, version=prior_version + 1)
    accepted = row["stage"] not in {"unassigned", "pending_acceptance"}
    if accepted:
        values.update(acceptance_state="accepted", accepted_at=now - timedelta(hours=1),
            accepted_by_user_id=receiver, accepted_by_name=NAMES[receiver],
            promised_completion_date=values["estimated_completion_date"])
    if task is None:
        # Bulk fixture insert deliberately avoids assignment normalization: the
        # fixture includes already-accepted historical workflow checkpoints.
        task = TaskItem(**values)
        TaskItem.objects.bulk_create([task])
    else:
        TaskDeadlineExtension.objects.filter(task=task, status="pending").update(status="cancelled", decided_at=now)
        TaskLeaderIntervention.objects.filter(task=task, status="pending").update(status="cancelled", decided_at=now)
        TaskItem.objects.filter(pk=task.pk, version=prior_version).update(**values, updated_at=now)
        task.refresh_from_db()
    TaskAssignee.objects.filter(task=task).delete()
    if receiver:
        TaskAssignee.objects.create(task=task, user_id=receiver, user_name=NAMES[receiver])
    process_record(task, "created", creator, "", api._task_workflow_state(task), "配置测试场景；本条为人工模拟记录")
    if accepted:
        process_record(task, "accepted", receiver, "pending_acceptance", api._task_workflow_state(task), "模拟负责人已接收")
    before = withdrawal.snapshot(task)
    if row["stage"] in {"complete_pending", "terminate_pending"}:
        action = "completed" if row["stage"] == "complete_pending" else "abort_requested"
        task.workflow_stage, task.pending_action = "pending_confirmation", "complete" if action == "completed" else "terminate"
        record = process_record(task, action, receiver, "processing", "pending_confirmation", "模拟负责人提交，等待发起人确认")
        if action == "abort_requested":
            task.pending_abandon_record = record
        withdrawal.capture(task, record, before)
    elif row["stage"] in {"completed", "terminated"}:
        task.workflow_stage, task.ended_at = row["stage"], now
        process_record(task, "completed_directly" if row["stage"] == "completed" else "aborted_by_creator",
            creator, "processing", row["stage"], "模拟任务已经结束")
    elif row["stage"] == "leader_intervention":
        requester = OWNER if row["role"] in {"sender", "receiver"} else creator
        if row["key"].endswith("other-requester"):
            requester = CHEN
        leader = OWNER if row["role"] == "leader" else SIM_LEADER
        intervention = TaskLeaderIntervention.objects.create(task=task, intervention_user_id=leader,
            intervention_name=NAMES[leader], requested_by_user_id=requester, requested_by_name=NAMES[requester],
            reason="【模拟测试】请领导协调；非真实申请", from_stage="processing")
        task.pending_leader_intervention = intervention
        record = process_record(task, "intervention_requested", requester, "processing", "leader_intervention", "模拟申请领导介入")
        withdrawal.capture(task, record, before)
        if row["role"] == "leader" and row["key"] != "leader:pending":
            leader_before = withdrawal.snapshot(task)
            continued = row["key"] == "leader:continued"
            intervention.status = "continued" if continued else "abandoned"
            intervention.decision_reason = "【模拟测试】支持继续" if continued else "【模拟测试】支持终止"
            intervention.decided_at = now
            intervention.save(update_fields=["status", "decision_reason", "decided_at"])
            task.pending_leader_intervention = None
            task.workflow_stage = "processing" if continued else "pending_confirmation"
            task.pending_action = "" if continued else "terminate"
            record = process_record(task, "intervention_continued" if continued else "intervention_abandoned",
                OWNER, "leader_intervention", task.workflow_stage, "模拟领导已提交意见，尚未进行下一步")
            if not continued:
                task.pending_abandon_record = record
            withdrawal.capture(task, record, leader_before)
    if row["key"].endswith(":extension"):
        task.promised_completion_date = task.estimated_completion_date + timedelta(days=5)
        task.pending_deadline_extension = TaskDeadlineExtension.objects.create(task=task,
            requested_date=task.promised_completion_date, original_date=task.estimated_completion_date,
            requested_by_user_id=receiver, requested_by_name=NAMES[receiver], reason="【模拟测试】需要延期五天")
        process_record(task, "extension_requested", receiver, "processing", "processing", "模拟延期申请待发起人处理")
    # Do not run real completion/notification/archive handlers while seeding.
    final_fields = ("workflow_stage", "pending_action", "pending_abandon_record_id", "pending_leader_intervention_id",
        "pending_deadline_extension_id", "promised_completion_date", "workflow_withdrawal", "ended_at")
    TaskItem.objects.filter(pk=task.pk).update(**{name: getattr(task, name) for name in final_fields})
    task.refresh_from_db()
    return task


def request(mode=False):
    req = RequestFactory().get("/api/task-management/task-maps/" + DOCUMENT_ID)
    req.auth_user_id = req.auth_actor_user_id = OWNER
    req.auth_user_name = req.auth_actor_name = NAMES[OWNER]
    req._task_company_admin = bool(mode)
    req._task_acceptance_placement_supported = True
    if mode:
        req.META["HTTP_X_TASK_ADMINISTRATOR_MODE"] = "1"
    return req


def verify(rows, document, workspace, *, include_projection=False):
    result = []
    for row in rows:
        task = api._task_queryset().get(pk=row["taskId"])
        state = api._task_workflow_state(task)
        expected = "pending_confirmation" if row["stage"] in {"complete_pending", "terminate_pending"} else row["stage"]
        if row["key"] == "leader:continued":
            expected = "processing"
        elif row["key"] == "leader:abandoned":
            expected = "pending_confirmation"
        assert state == expected, (row["key"], state, expected)
        assert task.content == "测试任务"
        assert (task.created_by_user_id, task.assignee_user_id) == identity(row)
        assert task.original_document_id == document.pk
        if row["stage"] in {"complete_pending", "terminate_pending", "leader_intervention"}:
            assert withdrawal.current(task), (row["key"], "missing withdrawal checkpoint")
        normal, admin = request(), request(True)
        result.append({**row, "workflowState": state, "pendingAction": task.pending_action,
            "normal": api._available_task_process_actions(task, normal), "normalTransfer": can_transfer(task, normal),
            "admin": api._available_task_process_actions(task, admin), "adminTransfer": can_transfer(task, admin)})
    output = {"taskCount": len(rows), "cases": result, "documentId": str(document.pk), "revision": document.revision}
    if include_projection:
        for mode, key in [(False, "ordinaryProjection"), (True, "administratorProjection")]:
            req = request(mode)
            req._task_prepared_org_snapshot = api._org_snapshot(req, required=True, sync_departments=False)
            output[key] = projection(req, document, workspace)
        for key in ("ordinaryProjection", "administratorProjection"):
            assert len(output[key]["tasks"]) == len(rows)
    return output


def run(expected_digest="", verify_only=False, include_projection=False):
    with transaction.atomic():
        if (not expected_digest or verify_only) and connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
        receipt = TaskMindMapOperation.objects.filter(operation_id=OPERATION, user_id=OWNER, actor_id=ACTOR).first()
        if receipt:
            doc = TaskMindMapDocument.objects.get(pk=DOCUMENT_ID)
            return verify(receipt.result["cases"], doc, TaskWorkspace.objects.get(key="default"),
                include_projection=include_projection)
        if verify_only:
            raise RuntimeError("No fixture receipt exists")
        workspace = (TaskWorkspace.objects.select_for_update() if expected_digest else TaskWorkspace.objects).get(key="default")
        plan, document, previous_tasks = build_plan(lock=bool(expected_digest))
        if not expected_digest:
            return plan
        if plan["digest"] != expected_digest:
            raise RuntimeError("View or task data changed after review; nothing applied")
        old_document = deepcopy(document.document)
        old_rows = graph.index(old_document)
        now = timezone.now()
        task_by_id = {task.pk: task for task in previous_tasks}
        nodes = [deepcopy(old_rows[old_document["rootId"]])]
        handled = {nodes[0]["id"]}
        for group_id, _label in GROUPS.values():
            nodes.append(deepcopy(old_rows[group_id]))
            handled.add(group_id)
        leader_group = "fixture-leader-20261127"
        nodes.append({"id": leader_group, "parentId": old_document["rootId"], "type": "text",
            "text": "我作为介入领导", "version": 1})
        stage_nodes, results = {}, []
        for row in plan["scenarios"]:
            group_id = GROUPS[row["role"]][0] if row["role"] != "leader" else leader_group
            stage_key = (row["role"], row["stage"])
            if stage_key not in stage_nodes:
                stage_id = f"fixture-stage-{row['role']}-{row['stage']}"
                label = LABELS[row["stage"]]
                if stage_key == ("sender", "unassigned"):
                    stage_id = "n-8bf9462660ee46cf84a081dbb48e222d"
                    handled.add(stage_id)
                nodes.append({"id": stage_id, "parentId": group_id, "type": "text", "text": label,
                    "version": old_rows.get(stage_id, {}).get("version", 0) + 1})
                stage_nodes[stage_key] = stage_id
            parent = stage_nodes[stage_key]
            if row["variant"] or row["stage"] == "leader_intervention" or (row["role"] == "receiver" and row["stage"] == "processing"):
                parent_id = "fixture-case-" + row["key"].replace(":", "-")
                label = row["variant"] or ("我申请介入：可以撤回" if row["role"] in {"sender", "receiver"}
                    and row["stage"] == "leader_intervention" else "审批任务：提交后等待确认")
                if row["role"] == "neither":
                    label = "普通模式无操作；管理员模式可处理"
                nodes.append({"id": parent_id, "parentId": parent, "type": "text", "text": label, "version": 1})
                parent = parent_id
            old_task = task_by_id.get(row.get("existingId"))
            node_id = old_task.original_document_node_id if old_task else "fixture-task-" + row["key"].replace(":", "-")
            task = configure_task(old_task, row, document, node_id, now)
            nodes.append({"id": node_id, "parentId": parent, "type": "task", "taskId": str(task.pk),
                "version": old_rows.get(node_id, {}).get("version", 0) + 1})
            handled.add(node_id)
            result = {**row, "taskId": task.pk, "nodeId": node_id}
            results.append(result)
            TaskHistoryLog.objects.create(target_type="task", target_id=str(task.pk), target_name="测试任务",
                node_id=f"map:{document.pk}:{node_id}", action="workflow_fixture_configured", action_label="配置模拟测试任务",
                summary=f"【模拟测试】{row['key']}；非真实交办，按用户要求用于逐项核对按钮",
                actor_user_id=ACTOR, actor_name=ACTOR_NAME,
                details={"scenario": row["key"], "planDigest": plan["digest"], "reused": old_task is not None})
        # Preserve existing remarks/subnodes; never clear the view wholesale.
        nodes.extend(deepcopy(row) for row in old_document["nodes"] if row["id"] not in handled)
        data = {**old_document, "nodes": nodes}
        _write(document, data, ACTOR)
        bump_workspace_revision(workspace, actor_id=ACTOR)
        checked = verify(results, document, workspace, include_projection=include_projection)
        TaskMindMapOperation.objects.create(operation_id=OPERATION, user_id=OWNER, actor_id=ACTOR,
            fingerprint=plan["digest"], result={"cases": results, "taskCount": len(results), "revision": document.revision})
        return checked
