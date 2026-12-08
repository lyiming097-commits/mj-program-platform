from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class ProjectSectionsArchiveMigrationTests(TransactionTestCase):
    migrate_from = [("production_order_new_api", "0048_project_sections")]
    migrate_to = [("production_order_new_api", "0049_remove_local_projects")]
    project_archive = "production_project_register_archive_202610"
    opportunity_archive = "production_project_opportunity_archive_202610"

    def setUp(self):
        super().setUp()
        MigrationExecutor(connection).migrate(self.migrate_from)
        old_apps = MigrationExecutor(connection).loader.project_state(self.migrate_from).apps
        Project = old_apps.get_model("production_order_new_api", "ProjectRegister")
        Opportunity = old_apps.get_model("production_order_new_api", "ProjectOpportunity")
        project = Project.objects.create(
            project_no="ARCHIVE-MIGRATION-001",
            name="迁移归档验证项目",
            owner_user_id="archive-test-owner",
            owner_name="归档测试",
            notes="验证旧项目数据保留",
        )
        Opportunity.objects.create(crm_opportunity_id="ARCHIVE-MIGRATION-CRM-001", project=project)
        MigrationExecutor(connection).migrate(self.migrate_to)

    def tearDown(self):
        MigrationExecutor(connection).migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())
        with connection.cursor() as cursor:
            tables = set(connection.introspection.table_names())
            if self.opportunity_archive in tables:
                cursor.execute(f"DELETE FROM {self.opportunity_archive}")
            if self.project_archive in tables:
                cursor.execute(f"DELETE FROM {self.project_archive}")
        super().tearDown()

    def test_removed_project_models_keep_their_existing_rows_in_archive_tables(self):
        tables = set(connection.introspection.table_names())
        self.assertIn(self.project_archive, tables)
        self.assertIn(self.opportunity_archive, tables)

        with connection.cursor() as cursor:
            cursor.execute(f"SELECT project_no, name, notes FROM {self.project_archive}")
            self.assertEqual(
                cursor.fetchall(),
                [("ARCHIVE-MIGRATION-001", "迁移归档验证项目", "验证旧项目数据保留")],
            )
            cursor.execute(f"SELECT crm_opportunity_id FROM {self.opportunity_archive}")
            self.assertEqual(cursor.fetchall(), [("ARCHIVE-MIGRATION-CRM-001",)])

        current_apps = MigrationExecutor(connection).loader.project_state(self.migrate_to).apps
        with self.assertRaises(LookupError):
            current_apps.get_model("production_order_new_api", "ProjectRegister")
