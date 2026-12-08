"""Read-only comparison with a restored, explicitly named local backup."""
import json
import re

import psycopg
from psycopg import sql
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = '只读核对本轮迁移前备份；新增记录、字段不计作历史变更'

    def add_arguments(self, parser):
        parser.add_argument('--baseline-database', required=True)

    def handle(self, *args, **options):
        name=options['baseline_database']
        if not re.fullmatch(r'procurement_collaboration_audit_[a-z0-9_]+',name):
            raise CommandError('只允许明确标识的采购隔离审计库')
        params=connection.get_connection_params()
        params.pop('cursor_factory',None);params.pop('context',None)
        params['dbname']=name
        tables_checked=rows_checked=0
        errors=[]
        with psycopg.connect(**params) as baseline:
            baseline.execute('SET TRANSACTION READ ONLY')
            tables=baseline.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name<>'django_migrations' ORDER BY table_name").fetchall()
            with connection.cursor() as current:
                for (table,) in tables:
                    definitions=baseline.execute("SELECT column_name,data_type FROM information_schema.columns WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position",(table,)).fetchall()
                    columns=[row[0] for row in definitions]
                    json_columns={i for i,row in enumerate(definitions) if row[1] in ('json','jsonb')}
                    def normalized(row):
                        return tuple(json.loads(value) if i in json_columns and isinstance(value,str) else value for i,value in enumerate(row))
                    primary=[row[0] for row in baseline.execute(
                        "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=ANY(i.indkey) WHERE i.indrelid=%s::regclass AND i.indisprimary ORDER BY a.attnum",(table,)).fetchall()]
                    if not primary:
                        raise CommandError(f'{table} 缺少主键')
                    indexes=[columns.index(field) for field in primary]
                    identity=lambda row:tuple(row[index] for index in indexes)
                    query=sql.SQL('SELECT {} FROM {} ORDER BY {}').format(sql.SQL(',').join(map(sql.Identifier,columns)),sql.Identifier(table),sql.SQL(',').join(map(sql.Identifier,primary)))
                    original=baseline.execute(query).fetchall()
                    current.execute(query.as_string(baseline))
                    records={identity(row):normalized(row) for row in current.fetchall()}
                    for row in original:
                        if records.get(identity(row))!=row:
                            errors.append(f'{table}:{identity(row)}')
                    tables_checked+=1;rows_checked+=len(original)
        if errors:
            raise CommandError('历史记录变化：'+', '.join(errors[:100]))
        self.stdout.write(json.dumps({'historyDifferences':0,'tables':tables_checked,'historicalRows':rows_checked}))
