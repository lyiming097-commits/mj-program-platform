"""External-task contracts against isolated persistence and mocked providers."""
import copy
import json
import socket
import uuid
from datetime import timedelta
from http.client import IncompleteRead
from unittest.mock import MagicMock, patch

from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from . import external_task_contract as contract, external_task_provider as transport
from . import external_task_views as views, external_tasks as service
from . import task_permissions as permissions, task_pool, task_views
from . import test_mixed_text_tree as fixtures
from .models import (ExternalTaskAccess, ExternalTaskBinding, ExternalTaskOperation,
                     ExternalTaskSyncState, TaskItem, TaskPoolState, TaskProcessRecord,
                     TaskTreeNode)
from .task_permissions import TaskDomainError


PROVIDERS = {"source-app": {"name": "来源业务系统", "baseUrl": "https://provider.invalid/tasks"}}


def source_item(external_id="source-1", version=1, *, access_version=None, **changes):
    value = {"id": external_id, "version": version, "kind": "upsert", "title": "来源任务",
             "status": "processing", "statusLabel": "处理中", "pendingAction": "",
             "creator": {"userId": "admin-1", "name": "系统管理员"},
             "assignee": {"userId": "owner-1", "name": "任务负责人"},
             "startDate": "2026-11-16", "dueDate": "2026-11-20", "endedAt": None,
             "createdAt": "2026-11-16T08:00:00+08:00", "updatedAt": "2026-11-16T09:00:00+08:00",
             "access": {"version": access_version or version, "ttlSeconds": 300, "canView": True,
                        "editableFields": ["title", "assignee", "startDate", "dueDate"],
                        "actions": ["complete", "reopen", "terminate"], "canLocate": True}}
    value.update(changes)
    return value


@override_settings(TASK_EXTERNAL_PROVIDERS=PROVIDERS)
class ExternalTaskTests(TestCase):
    def setUp(self):
        self.fixture = fixtures.MixedTextTreeTests()
        self.fixture.setUp()
        self.workspace = self.fixture.workspace
        self.provider = patch.object(transport, "call")
        self.source = self.provider.start()
        self.addCleanup(self.provider.stop)

    def request(self, method="get", payload=None, *, user="owner-1", actor=None, admin=False,
                path="/external-tasks"):
        request = self.fixture.request(method, path, payload, user_id=user, system_admin=admin)
        request.auth_actor_user_id = actor or user
        request.auth_is_proxy = bool(actor and actor != user)
        return request

    def sync(self, *items, request=None, cursor="cursor-1", reset=False):
        self.source.return_value = {"items": list(items), "nextCursor": cursor, "hasMore": False}
        result = service.sync(request or self.request(), "source-app", reset=reset)
        return result

    def seed(self, value=None, request=None):
        value = value or source_item()
        self.sync(value, request=request)
        return ExternalTaskBinding.objects.select_related("task").get(external_id=value["id"])

    def assert_error(self, code, callback):
        with self.assertRaises(TaskDomainError) as raised:
            callback()
        self.assertEqual(raised.exception.code, code)
        return raised.exception

    def snapshot(self):
        self.workspace.refresh_from_db()
        return (list(TaskItem.objects.values()), list(ExternalTaskBinding.objects.values()),
                list(ExternalTaskAccess.objects.values()), list(ExternalTaskSyncState.objects.values()),
                self.workspace.revision)

    def command_source(self, binding, operation_id, *, state="succeeded", result_item=None, code=""):
        lookup_item = source_item(binding.external_id, binding.source_version)
        def respond(request, app, endpoint, payload):
            if endpoint == "lookup":
                return {"items": [copy.deepcopy(lookup_item)]}
            if endpoint in {"commands", "operations"}:
                return {"operationId": str(operation_id), "id": binding.external_id, "state": state,
                        "code": code, "item": copy.deepcopy(result_item)}
            self.fail(f"Unexpected provider endpoint: {endpoint}")
        self.source.side_effect = respond

    def test_expired_source_authority_can_be_renewed_only_for_its_exact_identity(self):
        binding = self.seed()
        ExternalTaskAccess.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertIsNone(service.access_for(self.request(), binding.task))
        self.source.reset_mock()
        self.source.return_value = {"items": [source_item()]}
        request = self.request("post")
        request._body = b'{"after":"0"}'
        response = views.renew(request, "source-app")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIsNotNone(service.access_for(self.request(), binding.task))
        self.assertEqual(self.source.call_args.args[2:], ("lookup", {"ids": [binding.external_id]}))
        self.source.reset_mock()
        proxy = self.request("post", actor="admin-1")
        proxy._body = b'{}'
        self.assertEqual(views.renew(proxy, "source-app").status_code, 200)
        self.source.assert_not_called()
        for after in (None, True, -1, "-1", "9" * 500, str(2**63)):
            request = self.request("post")
            request._body = json.dumps({"after": after}).encode()
            self.assertEqual(views.renew(request, "source-app").status_code, 400)

    def test_unknown_legacy_completion_does_not_use_cache_timestamp_as_end_date(self):
        from .task_timeline_periods import terminal_date
        binding = self.seed(source_item(status="completed", endedAtUnknown=True))
        self.assertIsNone(binding.task.ended_at)
        self.assertEqual(terminal_date(binding.task), "")
        result = task_views._serialize_task(binding.task, self.request(), include_legacy_structure=False)
        self.assertEqual(result["timelineEndDate"], "")

    def test_refresh_receipt_distinguishes_content_permissions_and_plain_renewal(self):
        value = source_item()
        self.assertTrue(self.sync(value)["refreshRequired"])
        unchanged = self.sync(value)
        self.assertFalse(unchanged["refreshRequired"])
        self.assertTrue(unchanged["accessExpiresAt"])
        value["version"] = 2
        value["title"] = "更新标题"
        self.assertTrue(self.sync(value)["refreshRequired"])
        self.assertFalse(self.sync(value)["refreshRequired"])
        value["access"]["version"] = 2
        value["access"]["actions"] = []
        self.assertTrue(self.sync(value)["refreshRequired"])
        self.assertFalse(self.sync(value)["refreshRequired"])
        ExternalTaskAccess.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertTrue(self.sync(value)["refreshRequired"], "expired authority restoration must refresh")

    def test_renewal_reports_revocation_even_when_task_content_is_unchanged(self):
        binding = self.seed()
        value = source_item()
        self.source.return_value = {"items": [value]}
        request = self.request("post")
        request._body = b'{}'
        response = views.renew(request, "source-app")
        self.assertEqual(response.status_code, 200, response.content)
        data = json.loads(response.content)
        self.assertFalse(data["refreshRequired"])
        self.assertTrue(data["accessExpiresAt"])
        self.source.return_value = {"items": [{"id": binding.external_id, "kind": "revoked",
            "access": {"version": 2, "ttlSeconds": 300, "canView": False}}]}
        request = self.request("post")
        request._body = b'{}'
        response = views.renew(request, "source-app")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(json.loads(response.content)["refreshRequired"])
        self.assertIsNone(service.access_for(self.request(), binding.task))

    def test_only_source_confirmed_commands_count_as_handled_by_the_actual_actor(self):
        from .task_dashboard_inbox import handling_times
        binding = self.seed()
        operation = ExternalTaskOperation.objects.create(id=uuid.uuid4(), binding=binding, user_id="owner-1",
            actor_id="admin-1", fingerprint="test", expected_version=1, command={"action": "complete"})
        self.assertNotIn(binding.task_id, handling_times("admin-1"))
        operation.state = "rejected"
        operation.save()
        self.assertNotIn(binding.task_id, handling_times("admin-1"))
        operation.state = "succeeded"
        operation.save()
        self.assertIn(binding.task_id, handling_times("admin-1"))
        self.assertNotIn(binding.task_id, handling_times("owner-1"))

    def test_pending_receipts_survive_reload_but_are_not_shared_with_another_actor(self):
        binding, operation_id = self.seed(), uuid.uuid4()
        self.command_source(binding, operation_id, state="pending")
        service.execute(self.request(), binding.task_id, operation_id, 1, {"action": "complete"})
        own = json.loads(views.pending_operations(self.request(), binding.task_id).content)["items"]
        self.assertEqual([row["operationId"] for row in own], [str(operation_id)])
        self.assertEqual(json.loads(views.pending_operations(self.request(actor="admin-1"), binding.task_id).content)["items"], [])
        ExternalTaskAccess.objects.update(can_view=False)
        self.assertEqual(len(json.loads(views.pending_operations(self.request(), binding.task_id).content)["items"]), 1)

    def test_repeated_sync_and_cross_user_sync_reuse_one_binding_and_task(self):
        binding = self.seed()
        version = binding.task.version
        self.workspace.refresh_from_db()
        revision = self.workspace.revision
        self.sync(source_item())
        self.sync(source_item(), request=self.request(user="viewer-1"))
        self.assertEqual(ExternalTaskBinding.objects.count(), 1)
        self.assertEqual(TaskItem.objects.count(), 1)
        self.assertEqual(ExternalTaskAccess.objects.count(), 2)
        binding.task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(binding.task.version, version)
        self.assertEqual(self.workspace.revision, revision)

    def test_same_external_id_in_different_sources_is_a_different_task(self):
        first = self.seed()
        with override_settings(TASK_EXTERNAL_PROVIDERS={**PROVIDERS, "second-source": PROVIDERS["source-app"]}):
            self.source.return_value = {"items": [source_item(title="另一来源同编号")], "nextCursor": "next", "hasMore": False}
            service.sync(self.request(), "second-source")
        second = ExternalTaskBinding.objects.get(app_id="second-source", external_id=first.external_id)
        self.assertNotEqual(first.task_id, second.task_id)
        self.assertEqual(ExternalTaskBinding.objects.count(), 2)

    def test_older_source_version_cannot_replace_summary_or_current_access(self):
        binding = self.seed(source_item(version=2, title="最新标题"))
        self.sync(source_item(version=1, title="旧标题"), cursor="older-page")
        binding.refresh_from_db()
        binding.task.refresh_from_db()
        self.assertEqual(binding.source_version, 2)
        self.assertEqual(binding.task.content, "最新标题")
        self.assertEqual(binding.access_grants.get().access_version, 2)
        self.assertEqual(ExternalTaskSyncState.objects.get().cursor, "older-page")

    def test_reused_source_version_rolls_back_every_item_and_cursor(self):
        self.seed()
        before = self.snapshot()
        self.assert_error("EXTERNAL_VERSION_REUSED", lambda: self.sync(
            source_item("new-task"), source_item(title="相同版本换标题"), cursor="bad-page"))
        self.assertEqual(self.snapshot(), before)

    def test_reused_access_version_rolls_back_summary_and_other_items(self):
        self.seed()
        before = self.snapshot()
        changed = source_item(version=2, access_version=1, title="不可部分保存")
        changed["access"]["editableFields"] = ["title"]
        self.assert_error("EXTERNAL_ACCESS_VERSION_REUSED", lambda: self.sync(
            source_item("new-task"), changed, cursor="bad-page"))
        self.assertEqual(self.snapshot(), before)

    def test_same_access_version_accepts_new_summary_without_losing_capabilities(self):
        binding = self.seed()
        self.sync(source_item(version=2, access_version=1, title="内容独立升级"))
        binding.refresh_from_db()
        grant = binding.access_grants.get()
        self.assertEqual((binding.source_version, grant.access_version, grant.task_version), (2, 1, 2))
        self.assertIn("complete", service.metadata(self.request(), binding.task)["capabilities"]["actions"])
        self.sync(source_item(version=1, access_version=1))
        grant.refresh_from_db()
        self.assertEqual(grant.task_version, 2)
        binding.task.refresh_from_db()
        self.assertEqual(binding.task.content, "内容独立升级")

    def test_duplicate_ids_and_malformed_last_item_are_rejected_before_writes(self):
        for values in ([source_item(), source_item()], [source_item(), source_item("bad", title=None)]):
            with self.subTest(values=values):
                before = self.snapshot()
                self.assert_error("EXTERNAL_CONTRACT_INVALID", lambda: self.sync(*values))
                self.assertEqual(self.snapshot(), before)

    def test_empty_page_and_reset_have_no_delete_semantics(self):
        binding = self.seed()
        self.sync(cursor="empty-page", reset=True)
        self.assertEqual(self.source.call_args.args[3]["cursor"], "")
        binding.refresh_from_db()
        self.assertFalse(binding.deleted)
        self.assertTrue(permissions.can_view_task(self.request(), binding.task))

    def test_incomplete_lookup_does_not_renew_or_remove_existing_grant(self):
        binding = self.seed()
        before = self.snapshot()
        self.source.return_value = {"items": []}
        self.assert_error("EXTERNAL_CONTRACT_INVALID", lambda: service.lookup(
            self.request(), "source-app", [binding.external_id]))
        self.assertEqual(self.snapshot(), before)

    def test_sync_cursor_concurrent_change_rejects_whole_page(self):
        self.seed()
        def response(*args):
            ExternalTaskSyncState.objects.update(version=2, cursor="other-sync")
            return {"items": [source_item("not-written")], "nextCursor": "mine", "hasMore": False}
        self.source.side_effect = response
        self.assert_error("EXTERNAL_SYNC_CONFLICT", lambda: service.sync(self.request(), "source-app"))
        self.assertEqual(ExternalTaskBinding.objects.count(), 1)
        self.assertEqual(ExternalTaskSyncState.objects.get().cursor, "other-sync")

    def test_authority_is_bound_to_effective_user_and_actor_not_admin_or_assignee(self):
        binding = self.seed()
        for request in (self.request(user="admin-1", admin=True), self.request(actor="admin-1"),
                        self.request(user="viewer-1", admin=True)):
            with self.subTest(user=request.auth_user_id, actor=request.auth_actor_user_id):
                self.assertFalse(permissions.can_view_task(request, binding.task))
                response = task_views.task_item(request, binding.task_id)
                self.assertEqual(response.status_code, 404, response.content)
        self.assertTrue(permissions.can_view_task(self.request(), binding.task))

    def test_revocation_is_scoped_and_older_grant_cannot_reauthorize(self):
        binding = self.seed()
        self.sync(source_item(), request=self.request(user="viewer-1"))
        revoked = {"id": binding.external_id, "kind": "revoked", "access": {
            "version": 2, "ttlSeconds": 300, "canView": False}}
        self.sync(revoked)
        self.assertFalse(permissions.can_view_task(self.request(), binding.task))
        self.assertTrue(permissions.can_view_task(self.request(user="viewer-1"), binding.task))
        self.sync(source_item())
        self.assertFalse(permissions.can_view_task(self.request(), binding.task))
        binding.refresh_from_db()
        self.assertFalse(binding.deleted)

    def test_expiry_also_invalidates_grant_already_cached_on_request(self):
        binding = self.seed()
        request = self.request()
        self.assertTrue(permissions.can_view_task(request, binding.task))
        with patch.object(service.timezone, "now", return_value=timezone.now() + timedelta(minutes=6)):
            self.assertFalse(permissions.can_view_task(request, binding.task))
            self.assertIsNone(service.metadata(request, binding.task))

    def test_source_denial_expires_only_this_caller_and_actor(self):
        binding = self.seed()
        self.sync(source_item(), request=self.request(user="viewer-1"))
        request = self.request()
        self.assertTrue(permissions.can_view_task(request, binding.task))
        self.source.side_effect = TaskDomainError("拒绝", code="EXTERNAL_ACCESS_DENIED", status=403)
        self.assert_error("EXTERNAL_ACCESS_DENIED", lambda: service.lookup(request, "source-app", [binding.external_id]))
        self.assertFalse(permissions.can_view_task(request, binding.task))
        self.assertTrue(permissions.can_view_task(self.request(user="viewer-1"), binding.task))

    def test_slow_lookup_cannot_restore_authority_after_newer_source_denial(self):
        with override_settings(TASK_EXTERNAL_PROVIDERS={**PROVIDERS, "second-source": PROVIDERS["source-app"]}):
            binding = self.seed()
            self.sync(source_item("same-source-other-task"))
            self.sync(source_item(), request=self.request(user="viewer-1"))
            self.sync(source_item(), request=self.request(actor="admin-1"))
            self.source.return_value = {"items": [source_item()], "nextCursor": "other-source", "hasMore": False}
            service.sync(self.request(), "second-source")
            unrelated = ExternalTaskAccess.objects.exclude(binding__app_id="source-app", user_id="owner-1", actor_id="owner-1")
            unrelated_before = list(unrelated.order_by("pk").values())
            tasks_before = list(TaskItem.objects.order_by("pk").values())
            bindings_before = list(ExternalTaskBinding.objects.order_by("pk").values())
            states_before = list(ExternalTaskSyncState.objects.exclude(app_id="source-app", user_id="owner-1", actor_id="owner-1")
                                 .order_by("pk").values())
            state = ExternalTaskSyncState.objects.get(app_id="source-app", user_id="owner-1", actor_id="owner-1")
            original_generation, original_cursor = state.version, state.cursor
            slow_request, denial_request = self.request(), self.request()
            def overlapping_response(request, app_id, endpoint, payload):
                self.assertEqual((app_id, endpoint), ("source-app", "lookup"))
                if request is denial_request:
                    raise TaskDomainError("来源已撤权", code="EXTERNAL_ACCESS_DENIED", status=403)
                self.assertIs(request, slow_request)
                self.assert_error("EXTERNAL_ACCESS_DENIED", lambda: service.lookup(
                    denial_request, "source-app", [binding.external_id]))
                return {"items": [source_item(version=2, title="撤权前发出但延迟返回的成功响应")]}
            self.source.side_effect = overlapping_response
            self.assert_error("EXTERNAL_SYNC_CONFLICT", lambda: service.lookup(
                slow_request, "source-app", [binding.external_id]))
            state.refresh_from_db()
            self.assertEqual((state.version, state.cursor), (original_generation + 1, original_cursor))
            affected = ExternalTaskAccess.objects.filter(binding__app_id="source-app", user_id="owner-1", actor_id="owner-1")
            self.assertEqual(affected.count(), 2)
            self.assertFalse(affected.filter(expires_at__gt=timezone.now()).exists())
            self.assertFalse(permissions.can_view_task(self.request(), binding.task))
            self.assertTrue(permissions.can_view_task(self.request(user="viewer-1"), binding.task))
            self.assertTrue(permissions.can_view_task(self.request(actor="admin-1"), binding.task))
            self.assertEqual(list(TaskItem.objects.order_by("pk").values()), tasks_before)
            self.assertEqual(list(ExternalTaskBinding.objects.order_by("pk").values()), bindings_before)
            self.assertEqual(list(unrelated.order_by("pk").values()), unrelated_before)
            self.assertEqual(list(ExternalTaskSyncState.objects.exclude(app_id="source-app", user_id="owner-1", actor_id="owner-1")
                                  .order_by("pk").values()), states_before)

    def test_subject_projection_and_disabled_source_never_reuse_grants(self):
        binding = self.seed()
        request = self.request()
        request._external_subject_projection = True
        self.assertFalse(permissions.can_view_task(request, binding.task))
        with override_settings(TASK_EXTERNAL_PROVIDERS={"source-app": {**PROVIDERS["source-app"], "enabled": False}}):
            self.assertFalse(permissions.can_view_task(self.request(), binding.task))

    def test_sync_preserves_local_structure_tags_period_and_original_identity(self):
        binding = self.seed()
        parent = self.fixture.make_node("我的本地父任务")
        node = TaskTreeNode.objects.create(task=binding.task, parent_node=parent,
            tree_scope="person", tree_user_id="owner-1", sort_order=7)
        TaskItem.objects.filter(pk=binding.task_id).update(task_labels=["我的标签"], planning_horizon="long",
                                                          original_node=node)
        original = TaskTreeNode.objects.values().get(pk=node.pk)
        self.sync(source_item(version=2, title="来源新标题", parentId="attacker", originalNodeId="attacker",
                              taskLabels=["来源注入"], planningHorizon="short", recordOrigin="local"))
        binding.task.refresh_from_db()
        self.assertEqual(binding.task.content, "来源新标题")
        self.assertEqual(binding.task.task_labels, ["我的标签"])
        self.assertEqual(binding.task.planning_horizon, "long")
        self.assertEqual(binding.task.original_node_id, node.pk)
        self.assertEqual(binding.task.record_origin, "external")
        self.assertEqual(TaskTreeNode.objects.values().get(pk=node.pk), original)

    def test_delete_tombstone_hides_all_grants_but_keeps_saved_positions(self):
        binding = self.seed()
        node = TaskTreeNode.objects.create(task=binding.task, tree_scope="person", tree_user_id="owner-1")
        self.sync(source_item(), request=self.request(user="viewer-1"))
        self.sync({"id": binding.external_id, "kind": "deleted", "version": 2})
        for user in ("owner-1", "viewer-1"):
            self.assertFalse(permissions.can_view_task(self.request(user=user), binding.task))
        self.assertTrue(TaskTreeNode.objects.filter(pk=node.pk).exists())
        self.assertTrue(TaskItem.objects.filter(pk=binding.task_id, is_deleted=False).exists())

    def test_local_child_history_does_not_copy_external_parent_title(self):
        secret = "仅来源系统授权可见的父任务标题"
        binding = self.seed(source_item(title=secret))
        parent = TaskTreeNode.objects.create(task=binding.task, tree_scope="company")
        child = self.fixture.make_node("本地可读子任务", parent_node=parent)
        category = self.fixture.make_text("本地可读文本", parent_node=parent)
        child.task.parent = binding.task
        child.task.save(update_fields=["parent"])
        ExternalTaskAccess.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        request = self.request()
        self.assertTrue(permissions.can_view_task(request, child.task))
        self.assertFalse(permissions.can_view_task(request, binding.task))
        snapshots = [task_views._task_node_history_snapshot(child.pk),
                     task_views._category_history_snapshot(category.pk),
                     task_views._legacy_task_history_snapshot(child.task)]
        self.assertEqual([row["parentTask"] for row in snapshots], ["外来任务", "外来任务", ""])
        self.assertNotIn(secret, json.dumps(snapshots, ensure_ascii=False))
        # Native parent history retains its existing descriptive content.
        local_parent = self.fixture.make_node("本地父任务标题")
        child.parent_node, category.parent_node = local_parent, local_parent
        child.save(update_fields=["parent_node"])
        category.save(update_fields=["parent_node"])
        child.task.parent = local_parent.task
        child.task.save(update_fields=["parent"])
        native_snapshots = [task_views._task_node_history_snapshot(child.pk),
                            task_views._category_history_snapshot(category.pk),
                            task_views._legacy_task_history_snapshot(child.task)]
        self.assertEqual([row["parentTask"] for row in native_snapshots], ["本地父任务标题"] * 3)

    def test_pool_groups_external_source_and_does_not_expose_revoked_title(self):
        binding = self.seed(source_item(status="not_started"))
        pool = TaskPoolState.objects.create(owner_user_id="owner-1")
        result = task_pool.payload_for(task_views, self.request(), self.workspace, pool)
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["source"], {"key": "external:source-app", "name": "来源业务系统"})
        self.assertEqual(result["items"][0]["task"]["external"]["status"], "not_started")
        ExternalTaskAccess.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        result = task_pool.payload_for(task_views, self.request(), self.workspace, pool)
        self.assertEqual(result["items"], [])
        serialized = task_views._serialize_task(binding.task, self.request(), self.workspace)
        self.assertNotIn("来源任务", json.dumps(serialized, ensure_ascii=False))
        self.assertIsNone(serialized["external"])

    def test_native_update_delete_and_process_cannot_mutate_external_record(self):
        binding = self.seed(request=self.request(user="admin-1", admin=True))
        before = TaskItem.objects.values().get(pk=binding.task_id)
        for method, payload in (("patch", {"content": "绕过来源改标题", "version": binding.task.version}),
                                ("delete", {"version": binding.task.version})):
            with self.subTest(method=method):
                response = task_views.task_item(self.request(method, payload, user="admin-1", admin=True), binding.task_id)
                self.assertIn(response.status_code, (403, 409), response.content)
        response = task_views.task_process_records(self.request("post", {
            "action": "completed", "version": binding.task.version, "contentHtml": "绕过来源完成",
            "expectedWorkflowStage": "processing"},
            user="admin-1", admin=True), binding.task_id)
        self.assertIn(response.status_code, (403, 409), response.content)
        self.assertEqual(TaskItem.objects.values().get(pk=binding.task_id), before)
        self.assertEqual(TaskProcessRecord.objects.filter(task_id=binding.task_id).count(), 0)

    def test_successful_command_persists_source_result_and_duplicate_never_resubmits(self):
        binding, op = self.seed(), uuid.uuid4()
        result = source_item(version=2, title="来源确认的新标题")
        self.command_source(binding, op, result_item=result)
        command = {"action": "update", "fields": {"title": "请求新标题"}}
        response = service.execute(self.request(), binding.task_id, op, 1, command)
        self.assertEqual(response["state"], "succeeded")
        binding.task.refresh_from_db()
        self.assertEqual(binding.task.content, "来源确认的新标题")
        self.command_source(binding, op, result_item=result)
        repeated = service.execute(self.request(), binding.task_id, op, 1, command)
        self.assertEqual(repeated, response)
        self.assertEqual(sum(call.args[2] == "commands" for call in self.source.call_args_list), 1)
        self.assertEqual(ExternalTaskOperation.objects.count(), 1)

    def test_terminal_receipt_keeps_result_version_after_revocation_and_later_updates(self):
        binding, op = self.seed(), uuid.uuid4()
        command = {"action": "update", "fields": {"title": "确认过的标题"}}
        self.command_source(binding, op, result_item=source_item(version=2, title="确认过的标题"))
        receipt = service.execute(self.request(), binding.task_id, op, 1, command)
        self.assertEqual(receipt["sourceVersion"], 2)
        self.assertEqual(ExternalTaskOperation.objects.get(pk=op).result_version, 2)
        self.source.side_effect = None
        self.sync({"id": binding.external_id, "kind": "revoked", "access": {
            "version": 3, "ttlSeconds": 300, "canView": False}})
        self.sync(source_item(version=9, title="撤权后不得通过收据观察的变化"), request=self.request(user="viewer-1"))
        binding.refresh_from_db()
        self.assertEqual(binding.source_version, 9)
        self.assertFalse(permissions.can_view_task(self.request(), binding.task))
        calls = self.source.call_count
        self.assertEqual(service.operation_result(self.request(), op), receipt)
        self.assertEqual(service.execute(self.request(), binding.task_id, op, 1, command), receipt)
        self.assertEqual(self.source.call_count, calls)

    def test_pending_and_rejected_commands_do_not_optimistically_change_summary(self):
        for state in ("pending", "rejected"):
            with self.subTest(state=state):
                binding = self.seed(source_item(f"task-{state}"))
                before = TaskItem.objects.values().get(pk=binding.task_id)
                op = uuid.uuid4()
                self.command_source(binding, op, state=state, code="REVIEW" if state == "pending" else "DENIED")
                result = service.execute(self.request(), binding.task_id, op, 1,
                                         {"action": "update", "fields": {"title": "未确认标题"}})
                self.assertEqual(result["state"], state)
                self.assertEqual(TaskItem.objects.values().get(pk=binding.task_id), before)
                self.source.side_effect = None

    def test_transport_timeout_retains_operation_and_retries_same_uuid(self):
        binding, op = self.seed(), uuid.uuid4()
        command = {"action": "update", "fields": {"title": "请求新标题"}}
        def timeout(request, app, endpoint, payload):
            if endpoint == "lookup":
                return {"items": [source_item()]}
            raise TaskDomainError("未知结果", code="EXTERNAL_RESULT_UNKNOWN", status=503)
        self.source.side_effect = timeout
        self.assert_error("EXTERNAL_RESULT_UNKNOWN", lambda: service.execute(self.request(), binding.task_id, op, 1, command))
        self.assertEqual(ExternalTaskOperation.objects.get(pk=op).state, "pending")
        binding.task.refresh_from_db()
        self.assertEqual(binding.task.content, "来源任务")
        self.command_source(binding, op, result_item=source_item(version=2, title="确认新标题"))
        self.assertEqual(service.execute(self.request(), binding.task_id, op, 1, command)["state"], "succeeded")
        calls = [call.args[3] for call in self.source.call_args_list if call.args[2] == "commands"]
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])
        self.assertEqual(ExternalTaskOperation.objects.count(), 1)

    def test_pending_result_poll_is_identity_scoped_and_does_not_repeat_command(self):
        binding, op = self.seed(), uuid.uuid4()
        self.command_source(binding, op, state="pending")
        service.execute(self.request(), binding.task_id, op, 1, {"action": "complete"})
        self.assert_error("OPERATION_NOT_FOUND", lambda: service.operation_result(self.request(actor="admin-1"), op))
        self.command_source(binding, op, result_item=source_item(version=2, status="pending_confirmation", pendingAction="complete"))
        result = service.operation_result(self.request(), op)
        self.assertEqual(result["state"], "succeeded")
        binding.task.refresh_from_db()
        self.assertEqual(binding.task.workflow_stage, "pending_confirmation")
        self.assertEqual(sum(call.args[2] == "commands" for call in self.source.call_args_list), 1)
        self.assertEqual(sum(call.args[2] == "operations" for call in self.source.call_args_list), 1)

    def test_missing_source_receipt_recovers_after_reload_with_original_command(self):
        binding, op = self.seed(), uuid.uuid4()
        command = {"action": "update", "fields": {"title": "已恢复的修改"}}
        self.command_source(binding, op, state="pending")
        service.execute(self.request(), binding.task_id, op, 1, command)
        original = next(call.args[3] for call in self.source.call_args_list if call.args[2] == "commands")
        self.source.reset_mock()
        def recover(request, app, endpoint, payload):
            if endpoint == "operations":
                return {"operationId": str(op), "id": binding.external_id,
                        "state": "pending", "code": "OPERATION_NOT_FOUND"}
            self.assertEqual(endpoint, "commands")
            self.assertEqual(payload, original)
            return {"operationId": str(op), "id": binding.external_id, "state": "succeeded",
                    "item": source_item(version=2, title="已恢复的修改")}
        self.source.side_effect = recover
        result = service.operation_result(self.request(), op)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual([call.args[2] for call in self.source.call_args_list], ["operations", "commands"])
        self.assertEqual(ExternalTaskOperation.objects.count(), 1)
        binding.task.refresh_from_db()
        self.assertEqual(binding.task.content, "已恢复的修改")
        self.source.reset_mock()
        self.assertEqual(service.operation_result(self.request(), op), result)
        self.source.assert_not_called()

    def test_missing_receipt_with_wrong_identity_does_not_resend(self):
        binding, op = self.seed(), uuid.uuid4()
        self.command_source(binding, op, state="pending")
        service.execute(self.request(), binding.task_id, op, 1, {"action": "complete"})
        self.source.reset_mock()
        self.source.side_effect = None
        self.source.return_value = {"operationId": str(uuid.uuid4()), "id": binding.external_id,
                                    "state": "pending", "code": "OPERATION_NOT_FOUND"}
        self.assert_error("EXTERNAL_CONTRACT_INVALID", lambda: service.operation_result(self.request(), op))
        self.assertEqual([call.args[2] for call in self.source.call_args_list], ["operations"])

    def test_reassignment_receipt_remains_queryable_after_source_access_is_lost(self):
        binding, op = self.seed(), uuid.uuid4()
        command = {"action": "update", "fields": {"assignee": {"userId": "viewer-1", "name": "另一负责人"}}}
        self.command_source(binding, op, state="pending")
        self.assertEqual(service.execute(self.request(), binding.task_id, op, 1, command)["state"], "pending")
        # The source completed reassignment and revoked the initiator before
        # its result was polled. Receipts are still owned by this user/actor.
        ExternalTaskAccess.objects.update(can_view=False, expires_at=timezone.now() - timedelta(seconds=1))
        revoked = {"id": binding.external_id, "kind": "revoked", "access": {
            "version": 2, "ttlSeconds": 300, "canView": False}}
        def completed(request, app, endpoint, payload):
            self.assertEqual(endpoint, "operations")
            return {"operationId": str(op), "id": binding.external_id, "state": "succeeded", "item": revoked}
        self.source.side_effect = completed
        result = service.operation_result(self.request(), op)
        self.assertEqual(result["state"], "succeeded")
        self.assertIsNone(result["sourceVersion"])
        self.assertIsNone(ExternalTaskOperation.objects.get(pk=op).result_version)
        self.assertFalse(permissions.can_view_task(self.request(), binding.task))
        calls = self.source.call_count
        self.assertEqual(service.execute(self.request(), binding.task_id, op, 1, command), result)
        self.assertEqual(service.operation_result(self.request(), op), result)
        self.assertEqual(self.source.call_count, calls)
        self.assert_error("OPERATION_NOT_FOUND", lambda: service.operation_result(self.request(actor="admin-1"), op))

    def test_pending_retry_after_revocation_resends_only_the_original_source_command(self):
        binding, op = self.seed(), uuid.uuid4()
        command = {"action": "update", "fields": {"assignee": {"userId": "viewer-1", "name": "另一负责人"}}}
        self.command_source(binding, op, state="pending")
        service.execute(self.request(), binding.task_id, op, 1, command)
        first_payload = next(call.args[3] for call in self.source.call_args_list if call.args[2] == "commands")
        ExternalTaskAccess.objects.update(can_view=False, expires_at=timezone.now() - timedelta(seconds=1))
        def retry(request, app, endpoint, payload):
            self.assertEqual(endpoint, "commands")
            self.assertEqual(payload, first_payload)
            return {"operationId": str(op), "id": binding.external_id, "state": "rejected", "code": "REVOKED"}
        self.source.side_effect = retry
        result = service.execute(self.request(), binding.task_id, op, 1, command)
        self.assertEqual((result["state"], result["code"]), ("rejected", "REVOKED"))
        self.assertEqual(ExternalTaskOperation.objects.count(), 1)

    def test_operation_uuid_cannot_be_reused_for_other_payload_or_identity(self):
        binding, op = self.seed(), uuid.uuid4()
        self.command_source(binding, op, state="pending")
        service.execute(self.request(), binding.task_id, op, 1, {"action": "complete"})
        count = self.source.call_count
        for request, command in ((self.request(), {"action": "terminate"}),
                                 (self.request(user="viewer-1"), {"action": "complete"})):
            self.assert_error("EXTERNAL_OPERATION_REUSED", lambda: service.execute(request, binding.task_id, op, 1, command))
        self.assertEqual(self.source.call_count, count)

    def test_fresh_source_revocation_blocks_command_despite_cached_permission(self):
        binding, op = self.seed(), uuid.uuid4()
        self.source.return_value = {"items": [{"id": binding.external_id, "kind": "revoked", "access": {
            "version": 2, "ttlSeconds": 300, "canView": False}}]}
        self.assert_error("TASK_NOT_FOUND", lambda: service.execute(self.request(), binding.task_id, op, 1, {"action": "complete"}))
        self.assertFalse(ExternalTaskOperation.objects.exists())
        self.assertEqual(self.source.call_args.args[2], "lookup")

    def test_fresh_version_or_capability_conflict_prevents_command_send(self):
        binding = self.seed()
        self.source.return_value = {"items": [source_item(version=2)]}
        self.assert_error("EXTERNAL_VERSION_CONFLICT", lambda: service.execute(
            self.request(), binding.task_id, uuid.uuid4(), 1, {"action": "complete"}))
        limited = source_item(version=2, access_version=3)
        limited["access"]["editableFields"] = ["title"]
        self.source.return_value = {"items": [limited]}
        self.assert_error("EXTERNAL_ACTION_FORBIDDEN", lambda: service.execute(self.request(), binding.task_id, uuid.uuid4(), 2,
            {"action": "update", "fields": {"title": "允许", "dueDate": "2026-12-01"}}))
        self.assertFalse(ExternalTaskOperation.objects.exists())
        self.assertFalse(any(call.args[2] == "commands" for call in self.source.call_args_list))

    def test_mismatched_command_receipt_leaves_pending_and_original_task(self):
        binding, op = self.seed(), uuid.uuid4()
        self.command_source(binding, uuid.uuid4(), result_item=source_item(version=2))
        self.assert_error("EXTERNAL_CONTRACT_INVALID", lambda: service.execute(self.request(), binding.task_id, op, 1, {"action": "complete"}))
        self.assertEqual(ExternalTaskOperation.objects.get(pk=op).state, "pending")
        binding.refresh_from_db()
        self.assertEqual(binding.source_version, 1)

    def test_malformed_command_receipt_is_domain_error_and_leaves_pending(self):
        binding, op = self.seed(), uuid.uuid4()
        self.command_source(binding, op, state=["succeeded"])
        self.assert_error("EXTERNAL_CONTRACT_INVALID", lambda: service.execute(
            self.request(), binding.task_id, op, 1, {"action": "complete"}))
        self.assertEqual(ExternalTaskOperation.objects.get(pk=op).state, "pending")
        binding.refresh_from_db()
        self.assertEqual(binding.source_version, 1)

    def test_locate_rechecks_source_and_returns_only_opaque_destination(self):
        binding = self.seed()
        self.source.side_effect = [{"items": [source_item()]}, {"id": binding.external_id,
            "locateId": "record:19", "url": "javascript:alert(1)", "html": "<script>evil()</script>"}]
        result = service.locate(self.request(), binding.task_id)
        self.assertEqual(result, {"appId": "source-app", "locateId": "record:19"})
        self.assertEqual([call.args[2] for call in self.source.call_args_list[-2:]], ["lookup", "locate"])

    def test_locate_denial_never_calls_destination_endpoint(self):
        binding = self.seed()
        value = source_item(access_version=2)
        value["access"]["canLocate"] = False
        self.source.return_value = {"items": [value]}
        self.assert_error("EXTERNAL_LOCATE_FORBIDDEN", lambda: service.locate(self.request(), binding.task_id))
        self.assertFalse(any(call.args[2] == "locate" for call in self.source.call_args_list))

    def test_external_http_facade_rejects_client_identity_and_destination_fields(self):
        request = self.request("post")
        request._body = json.dumps({"reset": False, "userId": "admin-1", "baseUrl": "https://evil.invalid"}).encode()
        response = views.sync(request, "source-app")
        self.assertEqual(response.status_code, 400, response.content)
        self.source.assert_not_called()

    def test_cached_api_lists_only_current_caller_grants_and_respects_cursor(self):
        self.sync(source_item("first"), source_item("second"))
        bindings = list(ExternalTaskBinding.objects.order_by("task_id"))
        self.fixture.make_task("不能混进外来任务列表的本地任务")
        self.source.reset_mock()
        response = views.cached_tasks(self.request(), "source-app")
        self.assertEqual(response.status_code, 200, response.content)
        data = self.fixture.payload(response)
        self.assertEqual([row["id"] for row in data["items"]], [str(row.task_id) for row in bindings])
        self.assertFalse(data["hasMore"])
        self.assertIsNone(data["nextAfter"])
        self.assertTrue(all(row["recordOrigin"] == "external" for row in data["items"]))
        response = views.cached_tasks(self.request(path=f"/external-tasks?after={bindings[0].task_id}"), "source-app")
        self.assertEqual([row["id"] for row in self.fixture.payload(response)["items"]], [str(bindings[1].task_id)])
        response = views.cached_tasks(self.request(actor="admin-1", admin=True), "source-app")
        self.assertEqual(self.fixture.payload(response)["items"], [])
        ExternalTaskAccess.objects.filter(binding=bindings[0]).update(expires_at=timezone.now() - timedelta(seconds=1))
        response = views.cached_tasks(self.request(), "source-app")
        self.assertEqual([row["id"] for row in self.fixture.payload(response)["items"]], [str(bindings[1].task_id)])
        self.source.assert_not_called()

    def test_cached_api_rejects_invalid_cursor_and_missing_identity(self):
        for after in ("-1", "not-a-number", str(2**63)):
            with self.subTest(after=after):
                response = views.cached_tasks(self.request(path=f"/external-tasks?after={after}"), "source-app")
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(self.fixture.payload(response)["code"], "INVALID_REQUEST")
        request = self.request()
        request.auth_user_id = ""
        response = views.cached_tasks(request, "source-app")
        self.assertEqual(response.status_code, 401, response.content)
        self.source.assert_not_called()


class ExternalTaskContractTests(SimpleTestCase):
    def test_explicit_unknown_terminal_date_is_allowed_without_weakening_other_statuses(self):
        value = contract.item(source_item(status="completed", endedAtUnknown=True))
        self.assertIsNone(value["endedAt"])
        self.assertTrue(value["endedAtUnknown"])
        for changes in ({"endedAtUnknown": True}, {"status": "completed", "endedAtUnknown": "true"},
                        {"status": "completed", "endedAtUnknown": True, "endedAt": "2026-11-16T12:00:00Z"}):
            with self.subTest(changes=changes), self.assertRaises(TaskDomainError):
                contract.item(source_item(**changes))

    def test_malicious_or_malformed_source_fields_raise_contract_error(self):
        changes = [ {"version": True}, {"version": 2**63}, {"title": "bad\x00title"},
                    {"title": "bad\ud800title"}, {"status": ["processing"]},
                    {"assignee": {"userId": "owner-1", "name": "姓名", "admin": True}},
                    {"startDate": "2026-02-30"}, {"dueDate": "2026-11-01"},
                    {"endedAt": "2026-11-16T12:00:00"}, {"status": "completed"},
                    {"pendingAction": "complete"} ]
        for change in changes:
            with self.subTest(change=repr(change)), self.assertRaises(TaskDomainError) as raised:
                contract.item(source_item(**change))
            self.assertEqual(raised.exception.code, "EXTERNAL_CONTRACT_INVALID")

    def test_capability_limits_do_not_accept_truthy_values_or_native_actions(self):
        for change in ({"canView": 1}, {"canLocate": "true"}, {"ttlSeconds": 301},
                       {"editableFields": ["recordOrigin"]}, {"actions": ["delete"]},
                       {"version": True}, {"canView": False}):
            value = source_item()
            value["access"].update(change)
            with self.subTest(change=change), self.assertRaises(TaskDomainError):
                contract.item(value)

    def test_client_command_cannot_write_structure_identity_or_auth_fields(self):
        for value in ({"action": "delete"}, {"action": "complete", "fields": {}},
                      {"action": "update", "fields": {"recordOrigin": "local"}},
                      {"action": "update", "fields": {"parentId": "1"}},
                      {"action": "update", "fields": {"title": "ok"}, "userId": "admin-1"},
                      {"action": "update", "fields": {"assignee": {"userId": "x", "name": "x", "canUseSystemAdmin": True}}}):
            with self.subTest(value=value), self.assertRaises(TaskDomainError):
                contract.command(value)

    def test_envelope_must_match_both_effective_identity_and_actor(self):
        identity = {"userId": "owner-1", "actorId": "admin-1"}
        valid = {"protocolVersion": 1, "appId": "source-app", **identity}
        self.assertEqual(transport.validate_envelope(valid, "source-app", identity), valid)
        for changes in ({"actorId": "owner-1"}, {"userId": "admin-1"}, {"appId": "other-app"}, {"protocolVersion": True}):
            with self.subTest(changes=changes), self.assertRaises(TaskDomainError):
                transport.validate_envelope({**valid, **changes}, "source-app", identity)


@override_settings(TASK_EXTERNAL_PROVIDERS=PROVIDERS)
class ExternalTaskTransportTests(SimpleTestCase):
    def request(self):
        request = RequestFactory().post("/external-tasks", HTTP_AUTHORIZATION="Bearer fixture-token")
        request.auth_user_id, request.auth_actor_user_id = "owner-1", "admin-1"
        return request

    def test_transport_forwards_verified_context_to_fixed_provider_without_redirects(self):
        request = self.request()
        reply = {"protocolVersion": 1, "appId": "source-app", "userId": "owner-1", "actorId": "admin-1", "items": []}
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value.read.return_value = json.dumps(reply).encode()
        with patch.object(transport, "build_opener", return_value=opener) as builder:
            self.assertEqual(transport.call(request, "source-app", "lookup", {"ids": ["source-1"]}), reply)
        outbound = opener.open.call_args.args[0]
        self.assertEqual(outbound.full_url, "https://provider.invalid/tasks/lookup")
        self.assertEqual(outbound.get_header("Authorization"), "Bearer fixture-token")
        self.assertEqual(json.loads(outbound.data), {**{key: reply[key] for key in
            ("protocolVersion", "appId", "userId", "actorId")}, "ids": ["source-1"]})
        self.assertEqual(builder.call_args.args[0].proxies, {})
        self.assertIsInstance(builder.call_args.args[1], transport.NoRedirect)
        self.assertIsNone(builder.call_args.args[1].redirect_request(None, None, 302, "", {}, "https://evil.invalid"))

    def test_timeout_invalid_json_oversize_and_identity_mismatch_fail_closed(self):
        mismatch = json.dumps({"protocolVersion": 1, "appId": "source-app", "userId": "admin-1", "actorId": "admin-1"}).encode()
        for response, code in ((socket.timeout(), "EXTERNAL_RESULT_UNKNOWN"),
                               (b"not json", "EXTERNAL_CONTRACT_INVALID"),
                               (b" " * (transport.MAX_RESPONSE_BYTES + 1), "EXTERNAL_CONTRACT_INVALID"),
                               (mismatch, "EXTERNAL_CONTRACT_INVALID")):
            opener = MagicMock()
            if isinstance(response, Exception):
                opener.open.side_effect = response
            else:
                opener.open.return_value.__enter__.return_value.read.return_value = response
            with self.subTest(code=code, kind=type(response).__name__), patch.object(
                    transport, "build_opener", return_value=opener), self.assertRaises(TaskDomainError) as raised:
                transport.call(self.request(), "source-app", "sync", {"cursor": "", "limit": 200})
            self.assertEqual(raised.exception.code, code)

    def test_incomplete_response_read_reports_unknown_result(self):
        opener = MagicMock()
        response = opener.open.return_value.__enter__.return_value
        response.read.side_effect = IncompleteRead(b'{"protocolVersion":1,', 128)
        with patch.object(transport, "build_opener", return_value=opener), self.assertRaises(TaskDomainError) as raised:
            transport.call(self.request(), "source-app", "commands", {"operationId": str(uuid.uuid4())})
        self.assertEqual(raised.exception.code, "EXTERNAL_RESULT_UNKNOWN")
        self.assertEqual(raised.exception.status, 503)
        response.read.assert_called_once_with(transport.MAX_RESPONSE_BYTES + 1)
