"""Compare a restored, isolated backup with current records without writing either database."""
import hashlib
import json
import re
import psycopg
from psycopg import sql
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help='只读比较隔离备份库中的全部历史字段；新增字段与新增记录不计作历史变更。'

    def add_arguments(self,parser):
        parser.add_argument('--baseline-database',required=True)
        parser.add_argument('--ignore-connection-heartbeats',action='store_true',help='仅单独报告采购连接的后台轮询时间、检查点和更新时间；业务字段仍严格比较')

    def handle(self,*args,**options):
        name=options['baseline_database']
        if not re.fullmatch(r'warehouse_prototype_audit_[a-z0-9_]+',name):
            raise CommandError('只允许明确标识的仓储隔离审计库')
        params=connection.get_connection_params()
        params.pop('cursor_factory',None);params.pop('context',None)
        params['dbname']=name
        checked=[];errors=[];operational=[]
        with psycopg.connect(**params) as baseline:
            baseline.execute('SET TRANSACTION READ ONLY')
            tables=baseline.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name<>'django_migrations' ORDER BY table_name").fetchall()
            with connection.cursor() as current:
                for (table,) in tables:
                    metadata=baseline.execute("SELECT column_name,udt_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position",(table,)).fetchall()
                    columns=[row[0] for row in metadata]
                    json_positions=[index for index,(_,kind) in enumerate(metadata) if kind in ('json','jsonb')]
                    if 'id' not in columns:raise CommandError(f'{table} 缺少主键，无法比较')
                    query=sql.SQL('SELECT {} FROM {} ORDER BY id').format(sql.SQL(',').join(map(sql.Identifier,columns)),sql.Identifier(table))
                    original=baseline.execute(query).fetchall()
                    current.execute(query.as_string(baseline))
                    def normalize(row):
                        values=list(row)
                        for index in json_positions:
                            if isinstance(values[index],str):values[index]=json.loads(values[index])
                        return tuple(values)
                    original=[normalize(row) for row in original]
                    now={row[columns.index('id')]:normalize(row) for row in current.fetchall()}
                    for row in original:
                        ident=row[columns.index('id')]
                        if now.get(ident)!=row:
                            changed=[columns[index] for index,value in enumerate(row) if now.get(ident) is None or now[ident][index]!=value]
                            heartbeat={'checkpoint','last_success_at','updated_at'} if table=='procurement_connections' and options['ignore_connection_heartbeats'] else set()
                            if set(changed)<=heartbeat:
                                operational.append({'table':table,'id':ident,'fields':changed})
                            else:errors.append(f'{table}:{ident} ({", ".join(changed)})')
                    checked.append({'table':table,'historicalRows':len(original),'sha256':hashlib.sha256(json.dumps(original,default=str).encode()).hexdigest()})
        if errors:raise CommandError('历史记录发生变化：'+', '.join(errors[:100]))
        self.stdout.write(json.dumps({'historyDifferences':0,'ignoredOperationalDifferences':operational,'tables':checked},ensure_ascii=False))
