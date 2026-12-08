from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from .migration_test_case import IsolatedMigrationTestCase


class DepartmentVisibilityMigrationTests(IsolatedMigrationTestCase):
    previous = ("task_management_api", "0044_department_tree_access")
    target = ("task_management_api", "0045_initialize_department_visibility")

    def test_reset_once_preserves_sorting_permissions_and_task_positions(self):
        executor = MigrationExecutor(connection)
        executor.migrate([self.previous])
        old = executor.loader.project_state([self.previous]).apps
        Department = old.get_model("task_management_api", "TaskDepartment")
        Member = old.get_model("task_management_api", "TaskDepartmentMember")
        Preference = old.get_model("task_management_api", "TaskDepartmentTreePreference")
        Permission = old.get_model("task_management_api", "TaskDepartmentTreePermission")
        Item = old.get_model("task_management_api", "TaskItem")
        Node = old.get_model("task_management_api", "TaskTreeNode")
        department = Department.objects.create(
            name="产品部", directory_source="dingtalk", auth_department_id=7,
            is_selectable=True, manager_user_id="old-manager",
        )
        inactive = Department.objects.create(name="历史部门", is_active=False)
        Member.objects.create(department=department, user_id="member", role="成员")
        Member.objects.create(department=department, user_id="supervisor", role="主管")
        # Both membership roles count; old manager metadata and delegated
        # management alone must not make a department visible by default.
        for index, user in enumerate(("member", "supervisor", "outsider", "old-manager")):
            Preference.objects.create(department=department, user_id=user, sort_order=index + 3, is_hidden=index < 2)
        historical = Preference.objects.create(department=inactive, user_id="member", is_hidden=False)
        Permission.objects.create(department=department, permission_level="manage", scope_type="employee", target_id="outsider")
        task = Item.objects.create(content="保持原样", origin_scope="person", origin_user_id="member")
        Node.objects.create(task=task, tree_scope="department", tree_department=department, sort_order=8)
        ordering = list(Preference.objects.order_by("id").values_list("id", "sort_order"))
        acl = list(Permission.objects.values())
        tasks = list(Item.objects.values())
        nodes = list(Node.objects.values())

        MigrationExecutor(connection).migrate([self.target])
        self.assertEqual(dict(Preference.objects.filter(department=department).values_list("user_id", "is_hidden")), {
            "member": False, "supervisor": False, "outsider": True, "old-manager": True,
        })
        historical.refresh_from_db()
        self.assertFalse(historical.is_hidden)
        self.assertEqual(list(Preference.objects.order_by("id").values_list("id", "sort_order")), ordering)
        self.assertEqual(list(Permission.objects.values()), acl)
        self.assertEqual(list(Item.objects.values()), tasks)
        self.assertEqual(list(Node.objects.values()), nodes)
        # Once recorded as applied, deployment checks must not reset choices.
        Preference.objects.filter(user_id="outsider").update(is_hidden=False)
        MigrationExecutor(connection).migrate([self.target])
        self.assertFalse(Preference.objects.get(department=department, user_id="outsider").is_hidden)
