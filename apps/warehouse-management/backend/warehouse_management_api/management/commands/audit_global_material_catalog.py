import json

from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.migrations.loader import MigrationLoader

from ...master_data.migrations._global_materials import plan_merge, fact_snapshot


class Command(BaseCommand):
    help = '按已应用数据库结构，只读预检全局物料迁移的编码、单位、默认仓库及关联记录。'

    def handle(self, *args, **options):
        loader = MigrationLoader(connection)
        registry = loader.project_state(list(loader.applied_migrations)).apps
        report = plan_merge(registry)
        report['inventoryFacts'] = {key: value for key, value in fact_snapshot(registry, 'default').items()
                                    if key in ('warehouse_inventory.InventoryBalance', 'warehouse_inventory.InventoryLedgerEntry')}
        self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2, default=str))
        if report['blockingIssues']:
            raise CommandError(f'发现 {len(report["blockingIssues"])} 项阻断问题，未修改业务数据。')
