"""Permission boundaries and optimistic writes must survive loading optimizations."""
from unittest.mock import patch
from unittest import skipUnless
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connection, connections, close_old_connections
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext

from . import task_permissions as permissions, task_views as api, tests as helpers
from .models import TaskTreeNode, TaskUserView, TaskUserViewPermission


class LoadingOptimizationTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        api._org_snapshot(self.request(), required=True)

    def request(self, method="get", path="/", payload=None, user="member-1", **kwargs):
        return self.fixture.request(method, path, payload, user_id=user, **kwargs)

    def task(self, name="任务", user="member-1", view=None):
        task = self.fixture.make_task(name, origin_scope="person", origin_user_id=user, assignee_user_id="")
        node = TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id=user, tree_view=view)
        task.refresh_from_db()
        return task, node

    def grant(self, view, user="other-1"):
        return TaskUserViewPermission.objects.create(view=view, scope_type="employee", target_id=user, permission_level="manage")

    def test_deleted_source_retains_owner_but_not_shared_or_destination_authority(self):
        source = TaskUserView.objects.create(owner_user_id="member-1", name="来源")
        destination = TaskUserView.objects.create(owner_user_id="other-1", name="引用")
        grant = self.grant(source)
        task, original = self.task(view=source)
        reference = TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id="other-1", tree_view=destination)
        self.assertTrue(permissions.can_edit_task(self.request(user="other-1"), task))
        # Historical deleted sources may predate atomic view teardown. Keep
        # verifying their ACL fallback without invoking the new cascade API.
        source.is_deleted = True
        source.save(update_fields=["is_deleted"])
        original.is_deleted = True
        original.save(update_fields=["is_deleted"])
        task.refresh_from_db(); original.refresh_from_db(); reference.refresh_from_db()
        self.assertFalse(task.is_deleted)
        self.assertTrue(original.is_deleted)
        self.assertFalse(reference.is_deleted)
        owner_request = self.request()
        self.assertTrue(permissions.can_edit_task(owner_request, task))
        self.assertTrue(permissions.can_delete_task(owner_request, task))
        self.assertFalse(permissions.can_manage_task_tree_namespace(owner_request, ("person", None, "member-1", source.pk)))
        self.assertFalse(permissions.can_view_task(self.request(user="other-1"), task))
        self.assertTrue(permissions.can_view_task(self.request(user="admin-1"), task))
        self.assertTrue(TaskUserViewPermission.objects.filter(pk=grant.pk).exists(), "historical ACL is preserved, not applied")

    def test_personal_sharing_is_rejected_and_old_grants_are_ignored(self):
        personal = TaskUserView.objects.create(owner_user_id="member-1", key="personal", name="个人工作")
        task, _node = self.task()
        self.grant(personal)
        response = api.user_view_item(self.request("patch", f"/views/{personal.pk}", {"permissions": []}), personal.pk)
        self.assertEqual(response.status_code, 403, response.content)
        other = self.request(user="other-1")
        self.assertFalse(permissions.personal_view_permission_level(other, "member-1"))
        self.assertFalse(permissions.user_view_permission_level(other, personal.pk))
        self.assertFalse(permissions.can_view_task(other, task))
        self.assertNotIn(personal.pk, [row.pk for row in api._user_views(other)])
        self.assertFalse(api._serialize_user_view(personal, user_id="member-1")["canEditView"])
        self.assertTrue(permissions.can_edit_task(self.request(), task))
        self.assertFalse(permissions.can_edit_task(self.request(user="admin-1"), task))
        custom = TaskUserView.objects.create(owner_user_id="member-1", name="可共享的自建图")
        self.grant(custom)
        self.assertEqual(permissions.user_view_permission_level(self.request(user="other-1"), custom.pk), "manage")

    def test_independent_content_saves_succeed_but_same_task_conflicts(self):
        first, _ = self.task("A")
        second, _ = self.task("B", user="other-1")
        one = self.request("patch", f"/tasks/{first.pk}", {"content": "A 修改"})
        same = self.request("patch", f"/tasks/{first.pk}", {"content": "旧草稿"})
        two = self.request("patch", f"/tasks/{second.pk}", {"content": "B 修改"}, user="other-1")
        self.assertEqual(api.task_item(one, first.pk).status_code, 200)
        response = api.task_item(two, second.pk)
        self.assertEqual(response.status_code, 200, response.content)
        response = api.task_item(same, first.pk)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.fixture.payload(response)["code"], "TASK_VERSION_CONFLICT")
        first.refresh_from_db(); second.refresh_from_db()
        self.assertEqual(first.content, "A 修改")
        self.assertEqual(second.content, "B 修改")

    def test_delete_checks_task_version_and_legacy_structure_checks_workspace_revision(self):
        task, _ = self.task()
        deletion = self.request("delete", f"/tasks/{task.pk}")
        structure = self.request("patch", f"/tasks/{task.pk}", {"parentId": None})
        response = api.task_item(self.request("patch", f"/tasks/{task.pk}", {"content": "新版本"}), task.pk)
        self.assertEqual(response.status_code, 200)
        for request, code in ((deletion, "TASK_VERSION_CONFLICT"), (structure, "REVISION_CONFLICT")):
            response = api.task_item(request, task.pk)
            self.assertEqual(response.status_code, 409)
            self.assertEqual(self.fixture.payload(response)["code"], code)

    def test_content_write_rechecks_revoked_source_permission_after_lock(self):
        view = TaskUserView.objects.create(owner_user_id="member-1", name="共享来源")
        task, _ = self.task(view=view)
        grant = self.grant(view)
        request = self.request("patch", f"/tasks/{task.pk}", {"content": "不应写入"}, user="other-1")
        self.assertTrue(permissions.can_edit_task(request, task))
        original_refresh = api._refresh_org_snapshot

        def revoke(*args, **kwargs):
            grant.delete()
            return original_refresh(*args, **kwargs)

        with patch.object(api, "_refresh_org_snapshot", side_effect=revoke):
            response = api.task_item(request, task.pk)
        self.assertEqual(response.status_code, 403, response.content)
        task.refresh_from_db()
        self.assertEqual(task.content, "任务")

    def test_namespace_cache_has_no_per_node_queries_and_expires_at_commit(self):
        custom = TaskUserView.objects.create(owner_user_id="member-1", name="自建")
        for namespace in (("person", None, "member-1", None), ("person", None, "member-1", custom.pk),
                          ("department", self.fixture.department.pk, "", None)):
            with self.subTest(namespace=namespace):
                request = self.request(user="member-1" if namespace[0] == "person" else "manager-1")
                expected = permissions.can_manage_task_tree_namespace(request, namespace)
                self.assertTrue(expected)
                with self.assertNumQueries(0):
                    for _ in range(100):
                        self.assertTrue(permissions.can_manage_task_tree_namespace(request, namespace))
        delegated = self.grant(custom)
        request = self.request(user="other-1")
        namespace = ("person", None, "member-1", custom.pk)
        self.assertTrue(permissions.can_manage_task_tree_namespace(request, namespace))
        delegated.delete()
        api._refresh_directory_mutation(request, {"orgRevision": "17"}, 17)
        self.assertFalse(permissions.can_manage_task_tree_namespace(request, namespace))
        self.assertFalse(permissions.can_manage_task_tree_namespace(self.request(user="other-1"), namespace))

    def test_workspace_query_growth_is_bounded_for_person_department_and_custom(self):
        custom = TaskUserView.objects.create(owner_user_id="member-1", name="自建")
        cases = [
            ("person", "member-1", {"tree_scope": "person", "tree_user_id": "member-1"}),
            (f"person&userId=member-1&treeViewId={custom.pk}", "member-1", {"tree_scope": "person", "tree_user_id": "member-1", "tree_view": custom}),
            ("department", "manager-1", {"tree_scope": "department", "tree_department": self.fixture.department}),
        ]
        for view, user, namespace in cases:
            with self.subTest(view=view):
                def create(index):
                    task = self.fixture.make_task(f"节点 {index}", origin_scope="person", origin_user_id=user)
                    TaskTreeNode.objects.create(task=task, **namespace)

                def load():
                    request = self.request(path=f"/workspace?view={view}", user=user)
                    with CaptureQueriesContext(connection) as queries:
                        response = api.workspace(request)
                    self.assertEqual(response.status_code, 200, response.content)
                    return len(queries), self.fixture.payload(response)

                create(0)
                before_count, before = load()
                for index in range(20):
                    create(index + 1)
                after_count, after = load()
                self.assertEqual(len(after["nodes"]), len(before["nodes"]) + 20)
                self.assertLessEqual(after_count, before_count + 2)

    def test_initialized_workspace_lookup_does_not_start_a_write_transaction(self):
        request = self.request()
        with CaptureQueriesContext(connection) as queries:
            workspace = permissions.get_or_create_workspace(request)
        self.assertEqual(workspace.pk, self.fixture.workspace.pk)
        self.assertEqual(len(queries), 1)
        self.assertTrue(queries[0]["sql"].startswith("SELECT"))

    def test_scoped_load_matches_full_projection_with_external_references(self):
        custom = TaskUserView.objects.create(owner_user_id="member-1", name="混合引用")
        shared, original = self.task("共享内容", view=custom)
        parent, parent_node = self.task("祖先")
        TaskTreeNode.objects.create(task=shared, tree_scope="person", tree_user_id="member-1", parent_node=parent_node)
        TaskTreeNode.objects.create(task=shared, tree_scope="company")
        TaskTreeNode.objects.create(task=shared, tree_scope="department", tree_department=self.fixture.department)
        self.task("不属于目标图", user="other-1")
        for view, args in (("company", {}), ("department", {}),
                           ("department", {"department_id": self.fixture.department.pk}),
                           ("person", {}), ("person", {"tree_view_id": custom.pk})):
            with self.subTest(view=view, args=args):
                scoped = api._workspace_payload(self.request(), view=view, **args)
                full = api._workspace_payload(self.request(), view=view, source_data={}, **args)
                self.assertEqual(scoped, full)


@skipUnless(connection.vendor == "postgresql", "requires PostgreSQL row locks")
class ContentWriteConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        api._org_snapshot(self.fixture.request("get", "/"), required=True)

    def simultaneous_saves(self, same_task=False):
        first = self.fixture.make_task("A", origin_scope="person", origin_user_id="member-1")
        second = first if same_task else self.fixture.make_task("B", origin_scope="person", origin_user_id="member-1")
        for task in {first, second}:
            TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id="member-1")
        requests = [self.fixture.request("patch", f"/tasks/{task.pk}", {"content": f"修改 {index}"}, user_id="member-1")
                    for index, task in enumerate((first, second))]
        barrier = Barrier(2)

        def save(pair):
            request, task = pair
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                response = api.task_item(request, task.pk)
                return response.status_code, self.fixture.payload(response).get("code")
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            return sorted(pool.map(save, zip(requests, (first, second))))

    def test_independent_task_writes_both_commit(self):
        self.assertEqual(self.simultaneous_saves(), [(200, None), (200, None)])

    def test_same_task_writes_only_one_commits(self):
        self.assertEqual(self.simultaneous_saves(same_task=True), [(200, None), (409, "TASK_VERSION_CONFLICT")])
