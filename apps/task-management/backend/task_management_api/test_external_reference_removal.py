from datetime import timedelta
import json

from django.db import transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from . import task_permissions as permissions, task_views as api
from .models import ExternalTaskAccess, ExternalTaskBinding, TaskHistoryLog, TaskItem, TaskTreeNode, TaskTodoCategory
from .node_removal_guard import removal_preview
from . import test_mixed_text_tree as fixtures


@override_settings(TASK_EXTERNAL_PROVIDERS={"source": {"baseUrl": "https://source.invalid"}})
class ExternalReferenceRemovalTests(TestCase):
    def setUp(self):
        self.fixture = fixtures.MixedTextTreeTests()
        self.fixture.setUp()
        self.workspace = self.fixture.workspace
        self.task = TaskItem.objects.create(record_origin="external", content="不可泄露的来源标题",
            source_scope="external", origin_scope="person", tree_scope="person", tree_user_id="external:source",
            created_by_user_id="owner-1", assignee_user_id="owner-1")
        self.binding = ExternalTaskBinding.objects.create(task=self.task, app_id="source", external_id="remote-1",
            source_version=1, source_status="processing")
        self.grant = ExternalTaskAccess.objects.create(binding=self.binding, user_id="owner-1", actor_id="owner-1",
            access_version=1, task_version=1, can_view=True, capabilities={},
            expires_at=timezone.now() - timedelta(seconds=1))
        self.node = self.position()

    def position(self, *, owner="owner-1", parent=None, task=None):
        return TaskTreeNode.objects.create(task=task or self.task, tree_scope="person", tree_user_id=owner,
            parent_node=parent, created_by=owner, updated_by=owner)

    def request(self, method="get", payload=None, *, user="owner-1"):
        return self.fixture.request(method, "/external-reference-audit", payload, user_id=user, system_admin=False)

    def body(self, response):
        return self.fixture.payload(response)

    def sources(self, nodes):
        return [{"kind": "task", "id": str(node.pk), "nodeVersion": node.version,
                 "taskId": str(node.task_id), "taskVersion": 0,
                 "sourceTreeKey": f"person:{node.tree_user_id}"} for node in nodes]

    def prepare(self, nodes):
        payload = {"sources": self.sources(nodes)}
        response = removal_preview(self.request("post", payload))
        self.assertEqual(response.status_code, 200, self.body(response))
        self.assertNotIn(self.task.content, response.content.decode())
        return {**payload, **self.body(response)}

    def test_expired_reference_only_grants_local_removal(self):
        request = self.request()
        self.assertTrue(permissions.can_remove_task_node(request, self.node, self.workspace))
        self.assertFalse(permissions.can_view_task(request, self.task, self.workspace))
        self.assertFalse(permissions.can_view_task_node(request, self.node, self.workspace))
        self.assertFalse(permissions.can_move_task_node(request, self.node, self.workspace))
        self.assertFalse(permissions.can_edit_task(request, self.task, self.workspace))
        self.assertFalse(permissions.can_delete_task(request, self.task, self.workspace))
        self.assertFalse(permissions.can_create_task_node(request,
            namespace=permissions.task_node_tree_namespace(self.node), parent_node=self.node, workspace=self.workspace))
        data = api._serialize_task_node(self.node, request, self.workspace,
            direct_view_scopes=set(), ancestor_view_scopes={"personal"})
        self.assertTrue(data["canRemoveNode"])
        self.assertFalse(data["canMoveNode"])
        self.assertFalse(data["canEditTask"])
        readonly = api._serialize_task_node(self.node, request, self.workspace,
            ancestor_view_scopes={"personal"}, structural_read_only=True)
        self.assertFalse(readonly["canRemoveNode"])

    def test_single_removal_keeps_source_and_other_position_and_promotes_child(self):
        other = self.position(owner="viewer-1")
        child = self.position(parent=self.node, task=self.fixture.make_task("本地下级"))
        version = self.task.version
        response = api.task_node_item(self.request("delete", {"nodeVersion": self.node.version}), self.node.pk)
        self.assertEqual(response.status_code, 200, self.body(response))
        self.assertNotIn(self.task.content, response.content.decode())
        self.assertEqual(self.body(response)["task"]["version"], 0)
        self.node.refresh_from_db(); other.refresh_from_db(); child.refresh_from_db(); self.task.refresh_from_db()
        self.assertTrue(self.node.is_deleted)
        self.assertFalse(other.is_deleted)
        self.assertIsNone(child.parent_node_id)
        self.assertFalse(self.task.is_deleted)
        self.assertEqual(self.task.version, version)
        self.assertTrue(ExternalTaskBinding.objects.filter(pk=self.binding.pk, source_version=1).exists())
        history = TaskHistoryLog.objects.get(action="node_removed")
        self.assertNotIn(self.task.content, history.target_name + history.summary)

    def test_no_local_structure_authority_and_local_content_are_not_relaxed(self):
        response = api.task_node_item(self.request("delete", {"nodeVersion": self.node.version}, user="viewer-1"), self.node.pk)
        self.assertEqual(response.status_code, 404)
        native = self.fixture.make_task("其他人的本地任务", owner_id="viewer-1")
        native.source_scope, native.source_user_id = "person", "viewer-1"
        native.save(update_fields=["source_scope", "source_user_id"])
        node = self.position(task=native)
        self.assertFalse(permissions.can_remove_task_node(self.request(), node, self.workspace))
        self.assertEqual(api.task_node_item(self.request("delete", {"nodeVersion": node.version}), node.pk).status_code, 404)

    def test_content_read_copy_edit_and_global_delete_remain_rejected(self):
        for method, payload in [("get", None), ("patch", {"version": self.task.version, "content": "越权改名"}),
                                ("delete", {"version": self.task.version})]:
            with self.subTest(method=method):
                response = api.task_item(self.request(method, payload), self.task.pk)
                self.assertIn(response.status_code, {403, 404}, self.body(response))
        response = api.task_nodes_collection(self.request("post", {"taskId": str(self.task.pk),
            "sourceNodeId": str(self.node.pk), "treeScope": "person", "treeUserId": "owner-1"}))
        self.assertIn(response.status_code, {403, 404}, self.body(response))
        self.task.refresh_from_db()
        self.assertEqual(self.task.content, "不可泄露的来源标题")
        self.assertFalse(self.task.is_deleted)

    def test_revocation_tombstone_and_disabled_source_keep_position_removable(self):
        self.grant.can_view = False
        self.grant.save(update_fields=["can_view"])
        self.assertTrue(permissions.can_remove_task_node(self.request(), self.node, self.workspace))
        self.binding.deleted = True
        self.binding.save(update_fields=["deleted"])
        self.assertTrue(permissions.can_remove_task_node(self.request(), self.node, self.workspace))
        with override_settings(TASK_EXTERNAL_PROVIDERS={}):
            response = api.task_node_item(self.request("delete", {"nodeVersion": self.node.version}), self.node.pk)
        self.assertEqual(response.status_code, 200, self.body(response))

    def test_preview_and_batch_remove_keep_node_guard_and_content_conflicts(self):
        second = self.position()
        payload = self.prepare([self.node, second])
        TaskItem.objects.filter(pk=self.task.pk).update(version=self.task.version + 1)
        response = api.task_nodes_batch_remove(self.request("post", payload))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.body(response)["code"], "NODE_REMOVAL_CONFLICT")
        self.assertFalse(TaskTreeNode.objects.filter(pk__in=[self.node.pk, second.pk], is_deleted=True).exists())
        payload = self.prepare([self.node, second])
        api.bump_workspace_revision(self.workspace, actor_id="viewer-1")
        response = api.task_nodes_batch_remove(self.request("post", payload))
        self.assertEqual(response.status_code, 200, self.body(response))
        self.assertEqual(TaskTreeNode.objects.filter(pk__in=[self.node.pk, second.pk], is_deleted=True).count(), 2)
        self.assertFalse(TaskItem.objects.get(pk=self.task.pk).is_deleted)

    def test_preview_and_batch_reject_foreign_positions_and_changed_node_versions(self):
        foreign = self.position(owner="viewer-1")
        response = removal_preview(self.request("post", {"sources": self.sources([self.node, foreign])}))
        self.assertEqual(response.status_code, 404)
        response = api.task_nodes_batch_remove(self.request("post", {"sources": self.sources([self.node, foreign])}))
        self.assertEqual(response.status_code, 404)
        self.assertFalse(TaskTreeNode.objects.filter(is_deleted=True).exists())
        payload = self.prepare([self.node])
        TaskTreeNode.objects.filter(pk=self.node.pk).update(version=self.node.version + 1)
        response = api.task_nodes_batch_remove(self.request("post", payload))
        self.assertEqual(response.status_code, 409)
        self.assertFalse(TaskTreeNode.objects.get(pk=self.node.pk).is_deleted)

    def test_original_and_legacy_revision_are_not_bypassed(self):
        old_revision = str(self.workspace.revision)
        api.bump_workspace_revision(self.workspace, actor_id="viewer-1")
        response = api.task_node_item(self.request("delete", {"nodeVersion": self.node.version,
            "revision": old_revision}), self.node.pk)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.body(response)["code"], "REVISION_CONFLICT")
        self.task.original_node = self.node
        self.task.save(update_fields=["original_node"])
        self.node.refresh_from_db()
        self.assertFalse(permissions.can_remove_task_node(self.request(), self.node, self.workspace))

    def private_position(self, *, daily, kind="category", owner="owner-1", task=None):
        from . import todo_timeline
        task = task or self.task
        day = timezone.localdate()
        with transaction.atomic():
            api._lock_todo_category_template(owner, enable_daily=daily)
            rows, state = todo_timeline.state_for_date(owner, day, daily=daily)
            if kind == "category":
                row = TaskTodoCategory.objects.create(owner_user_id=owner, name=task.content)
                row.content_task_id, row.display_type, row.is_original = task.pk, "task", False
                rows.append(row)
                ref = {"kind": "category", "id": str(row.pk)}
            else:
                state.placements[task.pk] = {"sortOrder": 10, "inDay": True, "isOriginal": False}
                ref = {"kind": "task", "id": str(task.pk)}
            child = TaskTodoCategory.objects.create(owner_user_id=owner, name="保留的私人下级")
            if kind == "category":
                child.parent_id = row.pk
            else:
                child.parent_task_id = task.pk
            rows.append(child)
            todo_timeline.save_state(owner, day, rows, state, owner)
        return ref, child.pk

    def private_action(self, sources, *, daily, action="remove", user="owner-1", **extra):
        from . import todo_timeline
        from .todo_node_actions import todo_node_actions
        day = timezone.localdate()
        _, state = todo_timeline.state_for_date(user, day, daily=daily)
        payload = {"action": action, "effectiveDate": day.isoformat(), "dailyArrangement": daily,
                   "fullTree": True, "sources": sources, **state.revision, **extra}
        return todo_node_actions(self.request("post", payload, user=user))

    def test_workspace_redacts_saved_external_titles_in_collection_and_dates(self):
        from . import todo_timeline
        local = self.fixture.make_task("仍可读取的本地下级")
        self.position(parent=self.node, task=local)
        positions = {daily: self.private_position(daily=daily) for daily in (False, True)}
        self.assertFalse(permissions.can_view_task(self.request(), self.task, self.workspace))
        for view in ("all", "personal_work"):
            for daily in (False, True):
                with self.subTest(view=view, daily=daily):
                    request = self.fixture.request("get",
                        f"/api/task-management/workspace?view={view}&dailyArrangements={int(daily)}",
                        user_id="owner-1", system_admin=False)
                    response = api.workspace(request)
                    self.assertEqual(response.status_code, 200, self.body(response))
                    data = self.body(response)
                    self.assertTrue(any(item["id"] == str(local.pk) for item in data["tasks"]))
                    self.assertFalse(self.task.content in json.dumps(data, ensure_ascii=False),
                        "不可读来源的旧标题不得通过布局快照返回")
                    ref, child_id = positions[daily]
                    child = next(row for row in data["todoCategories"] if row["id"] == str(child_id))
                    self.assertEqual(child["parentId"], "")
                    rows, _ = todo_timeline.state_for_date("owner-1", timezone.localdate(), daily=daily)
                    saved = {str(row.pk): row for row in rows}
                    self.assertEqual(saved[ref["id"]].name, self.task.content)
                    self.assertEqual(saved[str(child_id)].parent_id, int(ref["id"]))

    def test_supervisor_workspace_does_not_inherit_saved_external_title(self):
        from . import todo_timeline
        local = self.fixture.make_task("仍可读取的本地下级")
        self.position(parent=self.node, task=local)
        positions = {daily: self.private_position(daily=daily) for daily in (False, True)}
        for owner_can_view in (False, True):
            with self.subTest(owner_can_view=owner_can_view):
                self.grant.expires_at = timezone.now() + timedelta(seconds=300 if owner_can_view else -1)
                self.grant.save(update_fields=["expires_at"])
                self.assertEqual(permissions.can_view_task(self.request(), self.task, self.workspace), owner_can_view)
                request = self.fixture.request("get",
                    "/api/task-management/workspace?view=personal_work&userId=owner-1&dailyArrangements=1",
                    user_id="admin-1", system_admin=True)
                response = api.workspace(request)
                self.assertEqual(response.status_code, 200, self.body(response))
                data = self.body(response)
                self.assertTrue(data["personalWorkReadOnly"])
                self.assertTrue(any(item["id"] == str(local.pk) for item in data["tasks"]))
                self.assertFalse(self.task.content in json.dumps(data, ensure_ascii=False),
                    "主管不得通过布局快照继承被查看人的来源权限")
                for daily, (ref, child_id) in positions.items():
                    rows, _ = todo_timeline.state_for_date("owner-1", timezone.localdate(), daily=daily)
                    saved = {str(row.pk): row for row in rows}
                    self.assertEqual(saved[ref["id"]].name, self.task.content)
                    self.assertEqual(saved[str(child_id)].parent_id, int(ref["id"]))

    def test_private_date_and_collection_remove_expired_reference_promotes_children(self):
        from . import todo_timeline
        for daily in (False, True):
            with self.subTest(daily=daily):
                ref, child_id = self.private_position(daily=daily)
                other_ref, _ = self.private_position(daily=daily)
                response = self.private_action([ref], daily=daily)
                self.assertEqual(response.status_code, 200, self.body(response))
                self.assertNotIn(self.task.content, response.content.decode())
                rows, state = todo_timeline.state_for_date("owner-1", timezone.localdate(), daily=daily)
                by_id = {str(row.pk): row for row in rows}
                self.assertNotIn(ref["id"], by_id)
                self.assertIn(other_ref["id"], by_id)
                self.assertIsNone(by_id[str(child_id)].parent_id)
                self.assertIsNone(by_id[str(child_id)].parent_task_id)
        self.task.refresh_from_db()
        self.assertFalse(self.task.is_deleted)
        self.assertEqual(self.task.version, 1)
        for history in TaskHistoryLog.objects.filter(action="timeline_remove"):
            self.assertNotIn(self.task.content, json.dumps([history.target_name, history.summary, history.details], ensure_ascii=False))

    def test_private_legacy_task_position_remove_does_not_recreate_or_delete_content(self):
        from . import todo_timeline
        for daily in (False, True):
            with self.subTest(daily=daily):
                ref, child_id = self.private_position(daily=daily, kind="task")
                response = self.private_action([ref], daily=daily)
                self.assertEqual(response.status_code, 200, self.body(response))
                rows, state = todo_timeline.state_for_date("owner-1", timezone.localdate(), daily=daily)
                self.assertTrue(state.placements[self.task.pk]["hidden"])
                child = next(row for row in rows if row.pk == child_id)
                self.assertIsNone(child.parent_task_id)
                self.assertNotIn(self.task.content, response.content.decode())
        self.assertFalse(TaskItem.objects.get(pk=self.task.pk).is_deleted)
        self.assertFalse(TaskTreeNode.objects.get(pk=self.node.pk).is_deleted)

    def test_private_remove_rejects_other_owner_missing_position_and_stale_revision(self):
        from . import todo_timeline
        ref, _ = self.private_position(daily=True)
        with transaction.atomic():
            api._lock_todo_category_template("viewer-1", enable_daily=True)
        response = self.private_action([ref], daily=True, user="viewer-1", personalWorkUserId="owner-1")
        self.assertEqual(response.status_code, 404)
        response = self.private_action([{"kind": "task", "id": str(self.task.pk)}], daily=True,
            dayTaskIds=[str(self.task.pk)])
        self.assertEqual(response.status_code, 404)
        response = self.private_action([ref], daily=True, baseVersion=-1)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.body(response)["code"], "TODO_TIMELINE_CONFLICT")
        rows, _ = todo_timeline.state_for_date("owner-1", timezone.localdate(), daily=True)
        self.assertIn(ref["id"], {str(row.pk) for row in rows})

    def test_private_expired_reference_still_rejects_copy_reference_and_conversion(self):
        ref, _ = self.private_position(daily=True)
        for action in ("copy", "reference", "convert", "delete-selection"):
            with self.subTest(action=action):
                response = self.private_action([ref], daily=True, action=action,
                    target={"kind": "day"}, displayType="label")
                self.assertIn(response.status_code, {403, 404, 409}, self.body(response))
        self.assertFalse(TaskItem.objects.get(pk=self.task.pk).is_deleted)

    def test_private_remove_does_not_relax_native_task_visibility(self):
        native = self.fixture.make_task("其他人的原生内容", owner_id="viewer-1")
        native.source_scope, native.source_user_id = "person", "viewer-1"
        native.save(update_fields=["source_scope", "source_user_id"])
        ref, _ = self.private_position(daily=True, task=native)
        response = self.private_action([ref], daily=True)
        self.assertEqual(response.status_code, 404)
