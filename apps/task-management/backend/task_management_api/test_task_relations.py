import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest import skipUnless

from django.db import IntegrityError, connection, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from . import task_relations as relations
from .models import (ExternalTaskAccess, ExternalTaskBinding, TaskHistoryLog, TaskItem,
                     TaskRelation, TaskTreeNode, TaskUserView, TaskUserViewPermission)
from . import test_mixed_text_tree as fixtures


class RelationFixture:
    def setUp(self):
        super().setUp()
        self.fixture = fixtures.MixedTextTreeTests(); self.fixture.setUp()
        self.view = TaskUserView.objects.create(owner_user_id="owner-1", name="关联来源")
        self.first = self.task("第一个独立任务")
        self.second = self.task("第二个独立任务")

    def task(self, title, *, owner="owner-1", view=None, **fields):
        if view is None:
            view = self.view if owner == "owner-1" else TaskUserView.objects.create(owner_user_id=owner, name=title)
        task = TaskItem.objects.create(content=title, origin_scope="person", created_by_user_id=owner,
            source_scope="person", source_user_id=owner, source_view=view, start_date=None, **fields)
        TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id=owner, tree_view=view)
        return task

    def request(self, method="get", payload=None, *, user="owner-1", admin=False, actor=None, query=""):
        request = self.fixture.request(method, "/tasks/relations" + query, payload, user_id=user, system_admin=admin)
        request.auth_actor_user_id = actor or user
        return request

    def call(self, task=None, payload=None, **kwargs):
        response = relations.task_relations(self.request("post" if payload is not None else "get", payload, **kwargs),
                                           (task or self.first).pk)
        return response.status_code, self.fixture.payload(response)

    def link(self, first=None, second=None, version=0, **kwargs):
        return self.call(first, {"action": "link", "targetTaskId": (second or self.second).pk,
                                "relationVersion": version}, **kwargs)

    def unlink(self, first=None, second=None, version=1, **kwargs):
        return self.call(first, {"action": "unlink", "targetTaskId": (second or self.second).pk,
                                "relationVersion": version}, **kwargs)

    def candidates(self, **kwargs):
        response = relations.task_relation_candidates(self.request(**kwargs), self.first.pk)
        return response.status_code, self.fixture.payload(response)


class TaskRelationTests(RelationFixture, TestCase):
    def test_same_pair_is_bidirectional_and_retries_do_not_change_content_or_positions(self):
        before_tasks, before_nodes = list(TaskItem.objects.values()), list(TaskTreeNode.objects.values())
        status, data = self.link()
        self.assertEqual(status, 200, data); self.assertTrue(data["changed"])
        relation = TaskRelation.objects.get()
        self.assertLess(relation.left_task_id, relation.right_task_id)
        self.assertEqual(self.call()[1]["items"][0]["task"]["id"], str(self.second.pk))
        self.assertEqual(self.call(self.second)[1]["items"][0]["task"]["id"], str(self.first.pk))
        self.assertFalse(self.link(self.second, self.first)[1]["changed"])
        self.assertEqual(TaskRelation.objects.count(), 1)
        self.assertEqual(TaskHistoryLog.objects.count(), 2)
        self.assertEqual(list(TaskItem.objects.values()), before_tasks)
        self.assertEqual(list(TaskTreeNode.objects.values()), before_nodes)

    def test_unlink_is_shared_and_repeated_unlink_is_harmless(self):
        self.link()
        self.assertTrue(self.unlink(self.second, self.first)[1]["changed"])
        self.assertEqual(self.call()[1]["items"], [])
        self.assertEqual(self.call(self.second)[1]["items"], [])
        self.assertFalse(self.unlink()[1]["changed"])
        self.assertEqual(TaskItem.objects.filter(is_deleted=False).count(), 2)

    def test_old_unlink_cannot_remove_new_link_and_old_link_cannot_recreate_later_removed_link(self):
        self.link(); self.unlink()
        self.assertEqual(self.link()[0], 409)
        self.assertTrue(self.link(version=2)[1]["changed"])
        self.assertEqual(self.unlink(version=1)[0], 409)
        self.assertFalse(TaskRelation.objects.get().is_deleted)
        self.unlink(version=3)
        self.assertEqual(self.link(version=2)[0], 409)

    def test_database_rejects_self_reverse_and_duplicate_pairs(self):
        self.link()
        row = TaskRelation.objects.get()
        for left, right in [(self.first, self.first), (self.second, self.first), (self.first, self.second)]:
            with self.subTest(left=left.pk, right=right.pk), transaction.atomic():
                with self.assertRaises(IntegrityError), transaction.atomic():
                    TaskRelation.objects.create(left_task=left, right_task=right,
                        created_by_user_id="owner-1", created_actor_user_id="owner-1",
                        updated_by_user_id="owner-1", updated_actor_user_id="owner-1")
        self.assertEqual(TaskRelation.objects.get().pk, row.pk)

    def test_self_labels_deleted_and_unknown_are_rejected(self):
        self.assertEqual(self.link(self.first, self.first)[1]["code"], "TASK_RELATION_SELF")
        label = self.task("这是标签", is_task=False, workflow_stage="")
        self.assertEqual(self.link(second=label)[0], 404)
        TaskItem.objects.filter(pk=self.second.pk).update(is_deleted=True)
        self.assertEqual(self.link()[0], 404)
        self.assertEqual(self.call(payload={"action": "link", "targetTaskId": 99999, "relationVersion": 0})[0], 404)

    def test_hidden_target_never_leaks_title_count_or_candidates_and_does_not_gain_permission(self):
        private = self.task("绝密任务名称", owner="admin-1")
        self.link(second=private, user="admin-1", admin=True)
        status, data = self.call()
        self.assertEqual(status, 200)
        self.assertEqual(data["items"], [])
        self.assertNotIn("total", data)
        self.assertNotIn(private.content, json.dumps(data, ensure_ascii=False))
        self.assertEqual(self.link(second=private)[0], 404)
        candidate_ids = {item["task"]["id"] for item in self.candidates()[1]["items"]}
        self.assertNotIn(str(private.pk), candidate_ids)

    def test_both_read_only_tasks_cannot_link_but_one_managed_endpoint_can(self):
        grant = TaskUserViewPermission.objects.create(view=self.view, scope_type="employee",
            target_id="viewer-1", permission_level="view")
        self.assertEqual(self.link(user="viewer-1")[0], 403)
        own = self.task("查看者自己的任务", owner="viewer-1")
        status, data = self.link(second=own, user="viewer-1")
        self.assertEqual(status, 200, data)
        self.assertTrue(self.call(user="viewer-1")[1]["items"][0]["canRemove"])
        grant.delete()
        self.assertEqual(self.unlink(second=own, user="viewer-1")[0], 404)

    def test_removing_manage_permission_rejects_writes_after_list(self):
        grant = TaskUserViewPermission.objects.create(view=self.view, scope_type="employee",
            target_id="viewer-1", permission_level="manage")
        self.link(user="viewer-1")
        grant.permission_level = "view"; grant.save(update_fields=["permission_level"])
        self.assertFalse(self.call(user="viewer-1")[1]["items"][0]["canRemove"])
        self.assertEqual(self.unlink(user="viewer-1")[0], 403)

    def test_audit_records_real_actor_without_other_task_titles(self):
        self.link(actor="admin-1")
        row = TaskRelation.objects.get()
        self.assertEqual((row.created_by_user_id, row.created_actor_user_id), ("owner-1", "admin-1"))
        self.assertEqual({r.actor_user_id for r in TaskHistoryLog.objects.all()}, {"admin-1"})
        serialized = json.dumps(list(TaskHistoryLog.objects.values("target_name", "summary", "details")), ensure_ascii=False)
        self.assertNotIn(self.first.content, serialized); self.assertNotIn(self.second.content, serialized)

    def test_org_revision_mismatch_and_malformed_fields_do_not_write(self):
        for changes in [{"orgRevision": "16"}, {"orgRevision": None}, {"relationVersion": None},
                        {"relationVersion": True}, {"targetTaskId": []}, {"action": []}, {"targetTaskId": "9" * 1000}]:
            payload = {"action": "link", "targetTaskId": self.second.pk, "relationVersion": 0, **changes}
            status, _ = self.call(payload=payload)
            self.assertIn(status, (400, 409))
        self.assertFalse(TaskRelation.objects.exists())

    def test_candidate_search_excludes_linked_self_labels_and_returns_relink_version(self):
        self.task("标签", is_task=False, workflow_stage="")
        self.link()
        self.assertEqual(self.candidates()[1]["items"], [])
        self.unlink()
        for query in [f"?q={self.second.pk}", "?q=第二个"]:
            status, data = self.candidates(query=query)
            self.assertEqual(status, 200, data)
            self.assertEqual([item["task"]["id"] for item in data["items"]], [str(self.second.pk)])
            self.assertEqual(data["items"][0]["relationVersion"], 2)
        self.assertEqual(self.candidates(query="?q=没有匹配")[1]["items"], [])

    def test_candidate_pagination_does_not_repeat_tasks(self):
        for index in range(35):
            self.task(f"候选-{index}")
        status, first = self.candidates()
        self.assertEqual(status, 200); self.assertEqual(len(first["items"]), 30)
        status, second = self.candidates(query=f'?after={first["nextCursor"]}')
        self.assertEqual(status, 200); self.assertEqual(len(second["items"]), 6)
        self.assertFalse({item["task"]["id"] for item in first["items"]} & {item["task"]["id"] for item in second["items"]})

    def test_deleted_or_converted_target_hides_existing_relation(self):
        self.link()
        TaskItem.objects.filter(pk=self.second.pk).update(is_deleted=True)
        self.assertEqual(self.call()[1]["items"], [])
        TaskItem.objects.filter(pk=self.second.pk).update(is_deleted=False, is_task=False, workflow_stage="", start_date=None)
        self.assertEqual(self.call()[1]["items"], [])

    def test_supervised_view_uses_subject_permissions_and_is_read_only(self):
        self.link()
        status, data = self.call(user="admin-1", admin=True, query="?personalWorkUserId=owner-1")
        self.assertEqual(status, 200, data); self.assertTrue(data["readOnly"])
        self.assertFalse(data["canLink"]); self.assertFalse(data["items"][0]["canRemove"])
        self.assertEqual(self.link(user="admin-1", admin=True, query="?personalWorkUserId=owner-1")[0], 403)
        self.assertEqual(self.candidates(user="admin-1", admin=True, query="?personalWorkUserId=owner-1")[0], 403)

    def test_supervised_relation_does_not_expand_beyond_subject_personal_work_scope(self):
        target = self.task("主管不能借关系扩查的任务", owner="viewer-1")
        TaskUserViewPermission.objects.create(view=target.source_view, scope_type="employee",
            target_id="owner-1", permission_level="view")
        self.assertEqual(self.link(second=target)[0], 200)
        self.assertEqual(len(self.call()[1]["items"]), 1)
        status, data = self.call(user="admin-1", admin=True, query="?personalWorkUserId=owner-1")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["items"], [])

    @override_settings(TASK_EXTERNAL_PROVIDERS={"example": {"name": "来源", "baseUrl": "https://example.invalid/api"}})
    def test_external_task_requires_current_subject_and_actor_grant_even_for_admin(self):
        external = TaskItem.objects.create(content="外来受限任务", record_origin="external",
            origin_scope="person", source_scope="external", tree_scope="person", tree_user_id="external:example")
        binding = ExternalTaskBinding.objects.create(task=external, app_id="example", external_id="x", source_version=1,
                                                    source_status="processing")
        grant = ExternalTaskAccess.objects.create(binding=binding, user_id="owner-1", actor_id="owner-1",
            access_version=1, task_version=1, can_view=True, expires_at=timezone.now() + timedelta(minutes=2))
        self.assertEqual(self.link(second=external)[0], 200)
        self.assertEqual(self.call()[1]["items"][0]["task"]["content"], external.content)
        self.assertEqual(self.call(user="admin-1", admin=True)[1]["items"], [])
        self.assertEqual(self.call(actor="admin-1")[1]["items"], [])
        grant.expires_at = timezone.now() - timedelta(seconds=1); grant.save(update_fields=["expires_at"])
        self.assertEqual(self.call()[1]["items"], [])
        self.assertEqual(self.unlink(second=external)[0], 404)

    def test_no_identity_and_invalid_json_are_rejected(self):
        request = self.request(); request.auth_user_id = ""
        response = relations.task_relations(request, self.first.pk)
        self.assertEqual(response.status_code, 401)
        request = self.request("post"); request._body = b"[]"
        self.assertEqual(relations.task_relations(request, self.first.pk).status_code, 400)


@skipUnless(connection.vendor == "postgresql", "Row-lock concurrency requires isolated PostgreSQL")
class TaskRelationConcurrencyTests(RelationFixture, TransactionTestCase):
    def test_reverse_concurrent_links_keep_one_pair_and_one_audit_change(self):
        def link(reverse):
            try:
                return self.link(self.second, self.first) if reverse else self.link()
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(link, (False, True)))
        self.assertEqual([status for status, _ in results], [200, 200], results)
        self.assertEqual(sum(data["changed"] for _, data in results), 1)
        self.assertEqual(TaskRelation.objects.count(), 1)
        self.assertEqual(TaskHistoryLog.objects.count(), 2)
