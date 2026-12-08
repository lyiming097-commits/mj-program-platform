"""The one-time review data must remain usable, scoped and idempotent."""
from copy import deepcopy
from unittest.mock import patch

from django.test import TestCase

from scripts import seed_view3_workflow_review_20261127 as seed
from scripts import remove_view3_extension_groups_20261201 as cleanup
from . import task_document as graph
from .models import TaskAssignee, TaskItem, TaskMindMapDocument, TaskProcessRecord, TaskUserView, TaskWorkspace


class WorkflowReviewFixtureTests(TestCase):
    def setUp(self):
        directory = ([], [{"userId": key, "name": name, "status": "active", "accountStatus": "enabled"}
            for key, name in seed.NAMES.items() if key], 1)
        org = patch("task_management_api.task_views._org_snapshot", return_value=directory)
        org.start()
        self.addCleanup(org.stop)
        self.workspace = TaskWorkspace.objects.create(key="default", document_storage_version=1)
        self.view = TaskUserView.objects.create(id=197, owner_user_id=seed.OWNER, name="视图3")
        self.map = TaskMindMapDocument.objects.create(id=seed.DOCUMENT_ID, key="view:197", scope="person",
            owner_user_id=seed.OWNER, view=self.view, document=graph.new_document())
        nodes = self.map.document["nodes"]
        for key, title in seed.GROUPS.values():
            nodes.append(dict(id=key, text=title, type="text", parentId="root", version=1))
        sender = seed.GROUPS["sender"][0]
        nodes.append(dict(id="n-8bf9462660ee46cf84a081dbb48e222d", type="text", text="待分配", parentId=sender))
        for task_id in sorted(seed.EXISTING):
            node_id = f"old-{task_id}"
            task = TaskItem.objects.create(pk=task_id, content="1", origin_scope="person",
                created_by_user_id=seed.OWNER, source_scope="person", source_user_id=seed.OWNER,
                source_view=self.view, original_document=self.map, original_document_node_id=node_id)
            TaskProcessRecord.objects.create(task=task, action="created", from_stage="", to_stage="unassigned", task_version=1)
            nodes.append(dict(id=node_id, type="task", taskId=str(task.pk), parentId=sender))
        nodes.append(dict(id="remark", type="text", text="保留的备注", parentId="old-2053"))
        self.map.task_ids = graph.task_ids(self.map.document)
        self.map.save()
        self.other = TaskMindMapDocument.objects.create(key="collection:other", scope="person", owner_user_id="other",
            kind="collection", task_ids=["2054"], document=graph.insert(graph.new_document(),
                [dict(id="ref", type="reference", taskId="2054", parentId="")], target_id="root"))

    def expected(self, row, admin):
        role, stage, key = row["role"], row["stage"], row["key"]
        terminal = stage in {"completed", "terminated"}
        if admin:
            if terminal:
                return set(), False
            actions = {"completed_directly", "aborted_by_creator"}
            if role != "self" and row["workflowState"] not in {"unassigned", "leader_intervention"}:
                actions.add("intervention_requested")
            if stage == "leader_intervention" and role in {"sender", "receiver"} and not key.endswith("other-requester"):
                actions.add("withdrawn")
            return actions, True
        if role == "leader":
            return ({"intervention_continued", "intervention_abandoned", "progress"} if key == "leader:pending"
                else {"withdrawn", "progress"}), False
        if role == "neither":
            return set(), False
        if terminal:
            return {"restarted", "task_archived", "progress"}, False
        actions = {"progress"}
        transfer = stage not in {"complete_pending", "terminate_pending"}
        if role in {"sender", "self"}:
            if stage == "complete_pending":
                actions.update(("returned", "archived", "aborted_by_creator"))
            elif stage == "terminate_pending":
                actions.update(("abort_rejected", "abort_approved", "completed_directly"))
            else:
                actions.update(("completed_directly", "aborted_by_creator"))
            if role == "sender" and stage not in {"unassigned", "leader_intervention"}:
                actions.add("intervention_requested")
            if key.endswith(":extension"):
                actions.update(("extension_approved", "extension_rejected"))
        elif role == "receiver":
            if stage in {"pending_acceptance", "not_started", "processing"}:
                actions.update(("accepted" if stage == "pending_acceptance" else "completed", "abort_requested",
                    "intervention_requested", "extension_withdrawn" if key.endswith(":extension") else "extension_requested"))
            elif stage in {"complete_pending", "terminate_pending"}:
                actions.add("withdrawn")
            if stage == "leader_intervention":
                transfer = False
        if role in {"sender", "receiver"} and stage == "leader_intervention" and not key.endswith("other-requester"):
            actions.add("withdrawn")
        return actions, transfer

    def test_plan_apply_all_role_buttons_preserve_neighbors_and_repeat(self):
        original_other = deepcopy(self.other.document)
        old_records = list(TaskProcessRecord.objects.order_by("pk").values())
        plan = seed.run()
        self.assertEqual(TaskItem.objects.count(), 9)
        output = seed.run(plan["digest"], include_projection=True)
        self.assertEqual(output["taskCount"], 38)
        for row in output["cases"]:
            for mode in (False, True):
                with self.subTest(case=row["key"], admin=mode):
                    actions, transfer = self.expected(row, mode)
                    self.assertEqual(set(row["admin" if mode else "normal"]), actions)
                    self.assertEqual(row["adminTransfer" if mode else "normalTransfer"], transfer)
        self.map.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual(self.other.document, original_other)
        self.assertEqual(graph.index(self.map.document)["remark"]["parentId"], "old-2053")
        self.assertEqual(list(TaskProcessRecord.objects.filter(pk__in=[r["id"] for r in old_records]).order_by("pk").values()), old_records)
        counts = TaskItem.objects.count(), TaskAssignee.objects.count(), TaskProcessRecord.objects.count(), self.map.revision
        again = seed.run(plan["digest"])
        self.assertEqual(again["cases"], output["cases"])
        self.map.refresh_from_db()
        self.assertEqual((TaskItem.objects.count(), TaskAssignee.objects.count(), TaskProcessRecord.objects.count(), self.map.revision), counts)

    def test_changed_view_rejects_without_partial_fixture_writes(self):
        plan = seed.run()
        self.map.revision += 1
        self.map.save(update_fields=["revision"])
        with self.assertRaisesRegex(RuntimeError, "changed after review"):
            seed.run(plan["digest"])
        self.assertEqual(TaskItem.objects.count(), 9)
        self.assertEqual(TaskProcessRecord.objects.count(), 9)

    def test_extension_group_cleanup_keeps_tasks_references_and_other_groups(self):
        seed.run(seed.run()["digest"])
        before_tasks = list(TaskItem.objects.order_by("pk").values())
        before_other = deepcopy(self.other.document)
        plan = cleanup.run()
        self.assertEqual(len(plan["removedNodeIds"]), 2)
        self.assertEqual(len(plan["promotedNodeIds"]), 2)
        self.map.refresh_from_db()
        self.assertEqual(self.map.document, plan["document"]["document"], "planning is read-only")
        output = cleanup.run(plan["digest"])
        self.assertEqual(output["changed"], 2)
        self.map.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual(self.other.document, before_other)
        self.assertEqual(list(TaskItem.objects.order_by("pk").values()), before_tasks)
        self.assertEqual(self.map.document, plan["after"])
        self.assertEqual(cleanup.run(plan["digest"])["changed"], 0, "retry does not repeat cleanup")

    def test_extension_cleanup_rejects_stale_document_and_keeps_all_nodes(self):
        seed.run(seed.run()["digest"])
        plan = cleanup.run()
        self.map.refresh_from_db()
        self.map.revision += 1
        self.map.save(update_fields=["revision"])
        with self.assertRaisesRegex(RuntimeError, "changed after review"):
            cleanup.run(plan["digest"])
        self.map.refresh_from_db()
        self.assertEqual(self.map.document, plan["document"]["document"])
