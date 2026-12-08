"""Large export acceptance; guarded disposable database, temporary artifacts only."""
import json,time,tempfile,csv
from pathlib import Path
from unittest.mock import patch
from django.conf import settings
from django.test import override_settings
from django.db import connection
from procurement_management_api.access.queries import AccessContext
from procurement_management_api.catalogs.models import Ledger
from procurement_management_api.settlement.models import SettlementJob
from procurement_management_api.settlement.v3_jobs import export, output_path
config=settings.DATABASES['default']
assert config['NAME']=='settlement_v3_verify' and str(config['PORT'])=='55467' and config['HOST']=='127.0.0.1'
ledger=Ledger.objects.get(code='SETTLEMENT-V3-PERF')
ctx=AccessContext('verify','verify',False,False,frozenset({'finance'}),[],[],1)
results={}
with tempfile.TemporaryDirectory(prefix='procurement-v3-export-perf-') as directory,override_settings(MEDIA_ROOT=directory),patch('procurement_management_api.settlement.v3_jobs.export_context',return_value=ctx):
    for view in ('sources','requests','expenses','invoices'):
        job=SettlementJob.objects.create(ledger=ledger,kind='export',requester_user_id='verify',payload={'view':view,'filters':{'ledgerId':str(ledger.pk)}},created_by_user_id='verify')
        started=time.monotonic();result=export(job);elapsed=time.monotonic()-started
        path=output_path(result['storageKey'])
        with path.open(encoding='utf-8-sig',newline='') as stream:rows=sum(1 for _ in csv.reader(stream))-1
        assert rows==result['count']==(20000 if view=='sources' else 10000)
        assert not connection.in_atomic_block
        with connection.cursor() as cursor:
            cursor.execute('SHOW transaction_read_only');assert cursor.fetchone()[0]=='off'
        results[view]={'rows':rows,'seconds':elapsed,'bytes':path.stat().st_size,'sha256':result['sha256'],'transactionReleased':True}
        print(view,json.dumps(results[view]),flush=True)
Path('apps/procurement-management/docs/settlement-v3-export-performance.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
