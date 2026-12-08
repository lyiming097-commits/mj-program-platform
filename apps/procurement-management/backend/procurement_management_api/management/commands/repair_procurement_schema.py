"""Recover old development databases that cannot reach migration 0003."""

from importlib import import_module

from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.recorder import MigrationRecorder


APP = "procurement_management_api"
BASE = "0002_attachment_bomdefinition_catalogproduct_ledger_and_more"
INTEGRITY = "0003_postgresql_integrity"


class Command(BaseCommand):
    help = "修复旧采购开发库的已知结构差异；默认只预览，--apply 才写入，不修改迁移记录。"

    def add_arguments(self, parser):
        parser.add_argument("--database", default="default")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        connection = connections[options["database"]]
        if connection.vendor != "postgresql":
            raise CommandError("此修复命令仅适用于 PostgreSQL。")
        applied = MigrationRecorder(connection).applied_migrations()
        if (APP, BASE) not in applied:
            raise CommandError("尚未应用 0002，请先正常执行 migrate。")
        if (APP, INTEGRITY) in applied:
            raise CommandError("0003 已应用，请正常执行 migrate 以应用 0004 修复。")
        apps = MigrationExecutor(connection).loader.project_state([(APP, BASE)]).apps
        repair = import_module(f"{APP}.migrations.0004_repair_legacy_schema")
        for change in repair.repair_plan(apps, connection):
            self.stdout.write(change)
        if not options["apply"]:
            self.stdout.write("仅预览；使用 --apply 执行事务修复，然后正常执行 migrate。")
            return
        try:
            with connection.schema_editor(atomic=True) as schema_editor:
                repair.repair_schema(apps, schema_editor)
        except Exception as exc:
            raise CommandError(f"修复失败，事务已回滚：{exc}") from exc
        self.stdout.write(self.style.SUCCESS("结构已修复，迁移记录未改动；请正常执行 migrate。"))
