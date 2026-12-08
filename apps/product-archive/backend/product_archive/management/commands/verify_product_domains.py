"""Read-only verification, including an exact cutover-copy comparison on request."""
import json
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from product_archive.domains.context import installed
from product_archive.domains.storage_v1 import DOMAIN_MODULES, OWNED, CONFIG, relation


class Command(BaseCommand):
    help = '核对八个独立产品域的物理表、身份索引及迁移数据（只读）'

    def add_arguments(self, parser):
        parser.add_argument('--check-copy', action='store_true', help='切换后首次写入前，逐字段比较迁移前后的全部记录')

    def handle(self, *args, **options):
        if not installed():
            raise CommandError('独立产品域尚未安装')
        report = {'ok': True, 'domains': [], 'tables': [], 'configCopiesChecked': 0, 'errors': []}
        schemas = [row[2] for row in DOMAIN_MODULES] + ['pa_shared']
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            for slug, name, schema in DOMAIN_MODULES:
                for table in (*OWNED, *CONFIG):
                    cursor.execute('SELECT relkind FROM pg_class WHERE oid=%s::regclass', [relation(schema, table)])
                    if cursor.fetchone()[0] != 'r':
                        report['errors'].append(f'{schema}.{table} is not a physical table')
                if options['check_copy']:
                    for table in CONFIG:
                        if table == 'category_tree':
                            cursor.execute(f'SELECT count(*) FROM {relation(schema, table)}')
                        else:
                            original = f'SELECT to_jsonb(t) FROM {relation("public", table)} t'
                            copied = f'SELECT to_jsonb(t) FROM {relation(schema, table)} t'
                            cursor.execute(f'SELECT count(*) FROM (({original} EXCEPT ALL {copied}) UNION ALL ({copied} EXCEPT ALL {original})) diff')
                        if cursor.fetchone()[0]:
                            report['errors'].append(f'{schema}.{table}: initial configuration differs')
                        report['configCopiesChecked'] += 1
                cursor.execute(f'SELECT count(*),count(*) FILTER (WHERE deleted_at IS NULL) FROM {relation(schema, "product")}')
                total, active = cursor.fetchone()
                cursor.execute(f'SELECT name FROM {relation(schema, "category")} WHERE parent_id IS NULL')
                if cursor.fetchall() != [(name,)]:
                    report['errors'].append(f'{slug}: invalid domain root')
                report['domains'].append({'id': slug, 'name': name, 'total': total, 'active': active})
            for table in OWNED:
                union = ' UNION ALL '.join(f'SELECT to_jsonb(t) AS data FROM {relation(schema, table)} t' for schema in schemas)
                cursor.execute(f'SELECT count(*) FROM ({union}) live')
                live_count = cursor.fetchone()[0]
                cursor.execute(f'SELECT count(*) FROM {relation("pa_identity", table)}')
                identity_count = cursor.fetchone()[0]
                cursor.execute(f'SELECT count(*) FROM {relation("public", table)}')
                public_count = cursor.fetchone()[0]
                if live_count != identity_count or live_count != public_count:
                    report['errors'].append(f'{table}: identity or compatibility mismatch')
                row = {'table': table, 'live': live_count, 'identities': identity_count, 'public': public_count}
                if options['check_copy']:
                    source = f'SELECT to_jsonb(t) AS data FROM {relation("pa_legacy", table)} t JOIN {relation("pa_identity", table)} i ON t.id=i.id'
                    cursor.execute(f'SELECT count(*) FROM (({source} EXCEPT ALL ({union})) UNION ALL (({union}) EXCEPT ALL {source})) diff')
                    row['changedRows'] = cursor.fetchone()[0]
                    if row['changedRows']:
                        report['errors'].append(f'{table}: source copy differs')
                    cursor.execute('SELECT source_count,live_count,retired_count FROM pa_identity.migration_counts WHERE table_name=%s', ['product_archive_'+table])
                    row['migrationSource'], expected, row['retired'] = cursor.fetchone()
                    if live_count != expected:
                        report['errors'].append(f'{table}: migration count differs')
                report['tables'].append(row)
            cursor.execute("SELECT count(*) FROM pg_constraint WHERE connamespace IN (SELECT oid FROM pg_namespace WHERE nspname LIKE 'pa_%' AND nspname<>'pa_legacy') AND contype='f' AND NOT convalidated")
            if cursor.fetchone()[0]:
                report['errors'].append('unvalidated foreign keys')
        report['ok'] = not report['errors']
        self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2))
        if not report['ok']:
            raise CommandError('产品域校验失败')
