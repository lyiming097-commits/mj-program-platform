import hashlib
import json

from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from ...companies.integrity import relationship_errors, balance_errors


class Command(BaseCommand):
    help = "只读检查公司迁移前后的历史关联、库存流水及原始记录摘要"

    def add_arguments(self, parser):
        parser.add_argument('--applied-schema', action='store_true', help='使用数据库已应用迁移的模型检查，支持新增字段迁移前审计')

    def handle(self, *args, **options):
        registry = apps
        if options.get('applied_schema'):
            from django.db.migrations.loader import MigrationLoader
            loader = MigrationLoader(connection)
            registry = loader.project_state(list(loader.applied_migrations)).apps
        errors = relationship_errors(registry) + balance_errors(registry)
        if errors:
            raise CommandError("\n".join(errors))
        snapshot = {}
        for model in (m for m in registry.get_models() if m._meta.app_label.startswith("warehouse_") and m._meta.app_label != "warehouse_management_api"):
            if model._meta.model_name == "warehousecompany":
                continue
            fields = [f.attname for f in model._meta.fields if f.name != "company"]
            rows = list(model.objects.order_by("pk").values(*fields))
            if model._meta.model_name == "appconfigurationrevision":
                for row in rows:
                    if row["key"].startswith("configuration:"):
                        row["key"] = "configuration:" + row["key"].split(":")[-1]
            snapshot[model._meta.db_table] = {"count": len(rows), "sha256": hashlib.sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest()}
        self.stdout.write(json.dumps({"relationshipErrors": 0, "balanceErrors": 0, "tables": snapshot}, ensure_ascii=False, indent=2))
