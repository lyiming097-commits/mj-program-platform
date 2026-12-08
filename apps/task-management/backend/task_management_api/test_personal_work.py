from unittest.mock import patch

from django.test import TestCase

from . import task_views, tests as domain_helpers
from .models import TaskItem, TaskRecipient, TaskTodoCategory, TaskTreeNode, TaskWorkspace, TaskUserView, TaskUserViewPermission, TaskCompanyTreePermission, TaskTodoTimelineVersion


class PersonalWorkTests(TestCase):
    def setUp(self):
        self.fixture = domain_helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def workspace(self, view="personal_work", extra=""):
        response = task_views.workspace(self.fixture.request(
            "get", f"/api/task-management/workspace?view={view}{extra}", user_id="member-1",
        ))
        self.assertEqual(response.status_code, 200, response.content)
        return self.fixture.payload(response)

    def test_merges_authorized_sections_without_changing_occurrences_or_loading_rows_three_times(self):
        own = self.fixture.make_task(
            "我的目录", origin_scope="person", origin_user_id="member-1",
            tree_scope="person", tree_user_id="member-1",
            personal_work_owner_id="member-1",
        )
        other = self.fixture.make_task(
            "他人交办", origin_scope="person", origin_user_id="other-1",
            tree_scope="person", tree_user_id="other-1",
            assignee_user_id="member-1",
        )
        secret = self.fixture.make_task(
            "未共享树的私有任务", origin_scope="person", origin_user_id="manager-1",
            tree_scope="person", tree_user_id="manager-1", recipient_id="admin-1",
        )
        company = self.fixture.make_task("公司给我的待办", assignee_user_id="member-1")
        self.fixture.place_task_fixtures(own, other, secret, company)
        # Content assignment alone does not expose another person's tree.
        # An explicitly shared tree contributes its ordinary occurrences.
        view = TaskUserView.objects.create(owner_user_id="other-1", name="共享自建图")
        TaskTreeNode.objects.filter(task=other).update(tree_view=view)
        TaskUserViewPermission.objects.create(view=view, permission_level="view", scope_type="employee",
                                             target_id="member-1", target_name="部门成员")
        category = TaskTodoCategory.objects.create(owner_user_id="member-1", name="我的时间标签")
        TaskTodoCategory.objects.create(owner_user_id="other-1", name="他人的时间标签")
        positions = list(TaskTreeNode.objects.values_list("pk", "task_id", "parent_node_id", "tree_user_id"))
        personal, others, timeline = (self.workspace(view) for view in ("person", "others", "all"))
        with patch.object(task_views, "_task_queryset", wraps=task_views._task_queryset) as tasks_scan, \
             patch.object(task_views, "_task_node_queryset", wraps=task_views._task_node_queryset) as nodes_scan, \
             patch.object(task_views, "_org_snapshot", wraps=task_views._org_snapshot) as org_scan, \
             patch.object(task_views, "_serialize_task_node", wraps=task_views._serialize_task_node) as serialize_node:
            combined = self.workspace()
        tasks_scan.assert_called_once()
        nodes_scan.assert_called_once()
        org_scan.assert_called_once()
        self.assertEqual(serialize_node.call_count, len(personal["nodes"]) + len(others["nodes"]))
        expected_tasks = {item["id"]: item for part in (personal, others, timeline) for item in part["tasks"]}
        self.assertEqual(combined["tasks"], list(expected_tasks.values()))
        for key in ("departments", "departmentItems", "tags", "tagItems", "employees", "authDepartments", "capabilities"):
            self.assertEqual(combined[key], personal[key], key)
        self.assertTrue(combined["personalWork"])
        self.assertEqual(combined["treeUserId"], "member-1")
        self.assertEqual({row["id"] for row in combined["nodes"]}, {
            row["id"] for part in (personal, others) for row in part["nodes"]
        })
        self.assertEqual(set(combined["todoTaskIds"]), {row["id"] for row in timeline["tasks"] if row["isTask"]})
        self.assertNotIn(str(secret.pk), {row["id"] for row in combined["tasks"]})
        self.assertEqual({row["id"] for row in combined["projectionRoots"]}, {"scope-root:personal", "scope-root:others", "scope-root:memo"})
        other_node = next(row for row in combined["nodes"] if row["taskId"] == str(other.pk))
        self.assertEqual(other_node["projectionRootId"], "scope-root:others")
        self.assertEqual(other_node["treeUserId"], "other-1")
        self.assertFalse(other_node["canMoveNode"])
        self.assertFalse(other_node["canRemoveNode"])
        self.assertIn(str(category.pk), [row["id"] for row in combined["todoCategories"]])
        self.assertEqual(sum(row.get("defaultRole") == "incoming" for row in combined["todoCategories"]), 1)
        self.assertEqual(list(TaskTreeNode.objects.values_list("pk", "task_id", "parent_node_id", "tree_user_id")), positions)
        self.assertEqual(TaskItem.objects.count(), 4)

    def test_combined_view_rejects_unauthorized_user_and_unrelated_scope_parameters(self):
        for extra, status in (("&userId=other-1", 403), ("&departmentId=1", 400), ("&treeViewId=1", 400)):
            response = task_views.workspace(self.fixture.request(
                "get", f"/api/task-management/workspace?view=personal_work{extra}", user_id="member-1",
            ))
            self.assertEqual(response.status_code, status, response.content)

    def test_timeline_only_contains_local_creation_and_current_assignees(self):
        own = self.fixture.make_task(
            "个人树任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="member-1",
            recipient_id="other-1",
            personal_work_owner_id="member-1",
        )
        employee_assignment = self.fixture.make_task(
            "公司直接交办",
            recipient_id="member-1",
            assignee_user_id="member-1",
        )
        department_assignment = self.fixture.make_task(
            "公司交办部门",
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            recipient_id=str(self.fixture.department.pk),
        )
        created_for_other = self.fixture.make_task(
            "本人发起但交给别人",
            origin_user_id="member-1",
            recipient_id="other-1",
        )
        self.fixture.place_task_fixtures(
            own,
            employee_assignment,
            department_assignment,
            created_for_other,
        )

        combined = self.workspace()
        timeline_ids = set(combined["todoTaskIds"])
        self.assertIn(str(own.pk), timeline_ids)
        self.assertIn(str(employee_assignment.pk), timeline_ids)
        self.assertNotIn(str(department_assignment.pk), timeline_ids)
        self.assertNotIn(str(created_for_other.pk), timeline_ids)
        self.assertNotIn(str(created_for_other.pk), {item["id"] for item in combined["tasks"]})

    def test_empty_combined_view_keeps_both_structural_roots(self):
        combined = self.workspace()
        self.assertEqual(combined["tasks"], [])
        self.assertEqual(combined["nodes"], [])
        self.assertEqual(combined["todoTaskIds"], [])
        self.assertEqual({row["id"] for row in combined["projectionRoots"]}, {"scope-root:personal", "scope-root:others", "scope-root:memo"})

    def test_creator_owned_external_tasks_share_structure_without_changing_business_dates(self):
        grant = TaskCompanyTreePermission.objects.create(
            scope_type="employee", target_id="member-1", permission_level="view")
        unassigned = self.fixture.make_task("公司未分配", origin_user_id="member-1")
        assigned = self.fixture.make_task("公司交给别人", origin_user_id="member-1", assignee_user_id="other-1")
        own = self.fixture.make_task("自己负责", origin_user_id="member-1", assignee_user_id="member-1")
        incoming = self.fixture.make_task("他人创建", assignee_user_id="member-1")
        for task in (unassigned, assigned, own, incoming):
            task.source_scope = "company"
            task.save(update_fields=["source_scope"])
        self.fixture.place_task_fixtures(unassigned, assigned, own, incoming)
        TaskTodoTimelineVersion.objects.create(owner_user_id="member-1", effective_date="0001-01-01",
            categories=[], assignments={}, task_placements={str(unassigned.pk): {"inDay": True},
                str(own.pk): {"parentTaskId": str(unassigned.pk)}})
        combined = self.workspace()
        self.assertTrue({str(task.pk) for task in (unassigned, assigned, own, incoming)}
                        <= {row["id"] for row in combined["tasks"]})
        self.assertEqual(set(combined["outgoingTaskIds"]), {str(unassigned.pk), str(assigned.pk)})
        self.assertEqual(set(combined["todoTaskIds"]), {str(task.pk) for task in (unassigned, assigned, own, incoming)})
        collection = combined["personalCollectionVersions"][0]["taskPlacements"]
        self.assertIn(str(unassigned.pk), {row["taskId"] for row in collection})
        dated = combined["todoTimelineVersions"][0]["taskPlacements"]
        self.assertEqual(dated, collection)
        self.assertEqual(next(row for row in dated if row["taskId"] == str(own.pk))["parentTaskId"], str(unassigned.pk))
        response_version = task_views._todo_response_version(
            self.fixture.request("get", "/workspace", user_id="member-1"),
            combined["personalCollectionVersions"][0])
        self.assertIn(str(unassigned.pk), {row["taskId"] for row in response_version["taskPlacements"]})
        self.assertIn(str(unassigned.pk), {row["taskId"] for row in response_version["personalCollectionVersion"]["taskPlacements"]},
                      "label mutations must preserve collection-only positions")
        grant.delete()
        hidden = self.workspace()
        self.assertNotIn(str(unassigned.pk), {row["id"] for row in hidden["tasks"]}, "creation alone cannot bypass source permission")
        self.assertNotIn(str(unassigned.pk), {row["taskId"] for row in hidden["personalCollectionVersions"][0]["taskPlacements"]})

    def test_concurrent_revision_change_still_rejects_combined_response(self):
        original = task_views._workspace_payload

        def changed_workspace(*args, **kwargs):
            result = original(*args, **kwargs)
            if kwargs.get("view") == "all":
                from django.db.models import F
                TaskWorkspace.objects.update(revision=F("revision") + 1)
            return result

        with patch.object(task_views, "_workspace_payload", side_effect=changed_workspace):
            response = task_views.workspace(self.fixture.request(
                "get", "/workspace?view=personal_work", user_id="member-1",
            ))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.fixture.payload(response)["code"], "REVISION_CONFLICT")
