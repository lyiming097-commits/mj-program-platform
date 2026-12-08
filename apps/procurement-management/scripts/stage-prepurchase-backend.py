"""Publish only the compatible backend/worker stage; never clean data or switch frontend."""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
P = Path(sys.argv[1]).resolve()
assert P.is_relative_to((ROOT/'backups/apps/procurement-management').resolve())
APPLY = '--apply' in sys.argv[2:]
os.umask(0o077)
LOG = (P/'evidence/backend-stage.log').open('a',buffering=1)
BACK = 'procurement-management-backend'
WORKERS = ['procurement-management-material-worker','procurement-management-warehouse-worker']
TARGETS = [BACK,*WORKERS]
FRONT = 'procurement-management-frontend'
SERVICES = [BACK,FRONT,*WORKERS]
FLAG = 'PROCUREMENT_PRE_PURCHASE_REQUIRE_REGISTRATION'
BASE = 'https://oa.hzmaijie.com:4433'
CONTAINER = 'mj_procurement_management_frontend'
DJANGO = "import os;os.environ.setdefault('DJANGO_SETTINGS_MODULE','mj_backend.settings');import django;django.setup();"
EXPECTED = ['0081_pre_purchase_document_making','0082_pre_purchase_integrity','0083_contract_identity']

def stage(message):
    line = datetime.now(timezone.utc).isoformat()+' '+message
    LOG.write(line+'\n');print(line,flush=True)

def run(args,capture=False,**kwargs):
    result = subprocess.run(args,cwd=ROOT,check=True,stdout=subprocess.PIPE if capture else LOG,stderr=LOG,**kwargs)
    return result.stdout if capture else None

def write(name,value):
    (P/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')

def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for part in iter(lambda:stream.read(8*1024*1024),b''):h.update(part)
    return h.hexdigest()

def compose(mode,*args):
    return ['docker','compose','-p','mj_program','--project-directory',str(ROOT),'-f',str(P/(mode+'.private.json')),*args]

def one(script):
    flags = []
    for name in ['RUN_MIGRATIONS','RUN_SYNCDB','COLLECT_STATIC','RUN_SYNC_INTERNAL_SERVICES','RUN_SYNC_APP_REGISTRY','PRUNE_AUTH_HISTORY']:
        flags += ['-e',name+'=0']
    return run(compose('deploy','run','--rm','--no-deps',*flags,BACK,'python','-c',DJANGO+script),True)

def mount_gate():
    item = json.loads(run(['findmnt','-J','-T',str(ROOT/'backups'),'-o','SOURCE,FSTYPE,UUID'],True))['filesystems'][0]
    assert item['source'].split('[')[0]=='/dev/sda' and item['fstype']=='xfs' and item['uuid']=='b6a8a116-d267-4755-b300-758729d7750b'
    write('evidence/mount-at-stage.json',item)

def preflight():
    mount_gate()
    run(['python3','scripts/frontend-release.py','check','--app','procurement-management','--env-file','server.env.docker'])
    run(compose('deploy','config','--quiet'))
    config = json.loads((P/'deploy.private.json').read_text())
    old = json.loads((P/'rollback.private.json').read_text())
    assert config['services'][FRONT] == old['services'][FRONT], 'Frontend must stay unchanged'
    assert len({config['services'][s]['image'] for s in TARGETS})==1
    assert all(str(config['services'][s]['environment'][FLAG])=='0' for s in TARGETS)
    fp = json.loads((P/'evidence/frozen-source.json').read_text())
    expected = {}
    for name,h in fp.items():
        assert digest(P/'source'/name)==h,('Frozen file changed',name)
        if name.startswith('apps/procurement-management/backend/'):
            assert digest(ROOT/name)==h,('Backend worktree changed',name)
            expected['/app/'+name.removeprefix('apps/procurement-management/backend/')]=h
    image = config['services'][BACK]['image']
    check = "import sys,json,hashlib;from pathlib import Path;fp=json.load(sys.stdin);bad=[p for p,h in fp.items() if not Path(p).is_file() or hashlib.sha256(Path(p).read_bytes()).hexdigest()!=h];assert not bad,bad;print(len(fp))"
    verified = run(['docker','run','--rm','-i','--network','none','--entrypoint','python',image,'-c',check],True,input=json.dumps(expected).encode())
    checks = one("from django.core.management import call_command;call_command('check');call_command('makemigrations',check=True,dry_run=True)")
    (P/'evidence/candidate-django-check.log').write_bytes(checks)
    pending = json.loads(one("""
from django.db import connection,transaction
from django.db.migrations.executor import MigrationExecutor
with transaction.atomic():
 with connection.cursor() as c:c.execute('SET TRANSACTION READ ONLY')
 e=MigrationExecutor(connection)
 print(__import__('json').dumps([m.name for m,backwards in e.migration_plan(e.loader.graph.leaf_nodes())]))
""").decode().strip().splitlines()[-1])
    assert pending==EXPECTED, pending
    images = {s:run(['docker','image','inspect',config['services'][s]['image'],'--format','{{.Id}}'],True).decode().strip() for s in SERVICES}
    write('evidence/preflight.json',{'passed':True,'pendingMigrations':pending,'backendFiles':int(verified),'images':images,'frontendUnchanged':True,'transitionCompatibility':True})
    stage('Candidate config, source hashes, Django checks and expected additive migration plan verified')
    return images

def health(services):
    until = time.monotonic()+240
    while time.monotonic()<until:
        rows = json.loads(run(['docker','inspect',*['mj_'+s.replace('-','_') for s in services]],True))
        if all(c['State']['Status']=='running' and c['State'].get('Health',{}).get('Status')=='healthy' for c in rows):return rows
        assert all(c['State']['Status'] not in ('dead','exited') for c in rows),'Service exited'
        time.sleep(2)
    raise RuntimeError('Application readiness timed out')

def refs(new):
    desired = json.loads((P/('deploy.private.json' if new else 'rollback.private.json')).read_text())
    for file,is_manifest in [(ROOT/'apps/procurement-management/app.manifest.yaml',True),(ROOT/'.runtime/compose.apps.yaml',False)]:
        doc = json.loads(file.read_text())
        services = doc['compose']['services'] if is_manifest else doc['services']
        for name in TARGETS:
            services[name]['image']=desired['services'][name]['image']
            if not is_manifest:
                env = services[name].setdefault('environment',{})
                previous = desired['services'][name].get('environment',{})
                if FLAG in previous:env[FLAG]=previous[FLAG]
                else:env.pop(FLAG,None)
        temp = file.with_suffix('.prepurchase-stage-tmp')
        temp.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n')
        os.chmod(temp,file.stat().st_mode&0o777);os.replace(temp,file)
    # Preserve all other environment settings, including concurrent unrelated work.
    file = ROOT/'server.env.docker'
    original = (P/'previous/server.env.docker').read_text().splitlines()
    previous = [line for line in original if line.startswith(FLAG+'=')]
    assert len(previous)<=1
    lines = [line for line in file.read_text().splitlines() if not line.startswith(FLAG+'=')]
    lines += [FLAG+'=0'] if new else previous
    temp = file.with_suffix('.prepurchase-stage-tmp')
    temp.write_text('\n'.join(lines)+'\n');os.chmod(temp,file.stat().st_mode&0o777);os.replace(temp,file)

def backup_gate():
    for part in ('databases','media','images'):
        data = json.loads((P/'evidence'/('backup-'+part+'.json')).read_text())
        for item in ([data] if part=='images' else data.values()):
            file = Path(item['path'])
            assert file.resolve().is_relative_to(P)
            assert item['verified'] and file.stat().st_size==item['bytes'] and digest(file)==item['sha256'],('Backup integrity failed',part)

def baseline_gate():
    previous = json.loads((P/'previous/containers.private.json').read_text())
    current = json.loads(run(['docker','inspect',*[c['Name'] for c in previous]],True))
    assert {c['Name']:c['Id'] for c in previous}=={c['Name']:c['Id'] for c in current},'Application runtime changed'
    old = json.loads((P/'previous/.runtime/compose.apps.yaml').read_text())
    current = json.loads((ROOT/'.runtime/compose.apps.yaml').read_text())
    assert all(old['services'][s]==current['services'][s] for s in SERVICES),'Application runtime config changed'
    original = json.loads((P/'previous/apps/procurement-management/app.manifest.yaml').read_text())
    current = json.loads((ROOT/'apps/procurement-management/app.manifest.yaml').read_text())
    assert original==current,'Application manifest changed since baseline'

def publish(images):
    backup_gate();baseline_gate()
    registry = digest(ROOT/'.runtime/apps-registry.json')
    gateway = digest(ROOT/'.runtime/nginx.conf')
    allc = json.loads(run(['docker','inspect',*run(['docker','ps','-q'],True).decode().split()],True))
    names = {'/mj_'+s.replace('-','_') for s in TARGETS}
    other = {c['Name']:{'id':c['Id'],'image':c['Image']} for c in allc if c['Name'] not in names and c['Config'].get('Labels',{}).get('com.docker.compose.project')=='mj_program'}
    started = False
    schema_ready = False
    try:
        started = True
        stage('Backups verified; pause procurement workers for additive migrations, retaining business records')
        run(compose('rollback','stop','--timeout','30',*WORKERS))
        migration = one("""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.core.management import call_command
e=MigrationExecutor(connection)
pending=[m.name for m,backwards in e.migration_plan(e.loader.graph.leaf_nodes())]
assert pending=="""+repr(EXPECTED)+""",pending
with connection.cursor() as c:
 c.execute("SET lock_timeout = '10s'")
 c.execute("SET statement_timeout = '120s'")
call_command('migrate',interactive=False)
""")
        (P/'evidence/production-migration.log').write_bytes(migration)
        schema_ready = True
        refs(True)
        stage('Switch compatible backend; production frontend remains on its existing image')
        run(compose('deploy','up','-d','--no-deps','--no-build',BACK));health([BACK])
        run(['docker','exec','mj_procurement_management_backend','python','manage.py','migrate','--check'])
        run(['docker','exec','mj_gateway','nginx','-t']);run(['docker','exec','mj_gateway','nginx','-s','reload'])
        exec((P/'public_checks.py').read_text(),globals())
        public = verify_public()
        for path in ['/api/procurement-management/purchases/pre-purchases?page=1&pageSize=20','/api/procurement-management/purchases/made?page=1&pageSize=20','/api/procurement-management/purchases/making/preview']:
            status,_,_ = fetch(path)
            assert status in (401,403),(path,status)
            public['anonymousApi'][path]=status
        stage('Backend and old frontend passed public checks; restart both workers on the same candidate')
        run(compose('deploy','up','-d','--no-deps','--no-build',*WORKERS))
        rows = health(SERVICES)
        assert all(c['Image']==images[c['Config']['Labels']['com.docker.compose.service']] for c in rows)
        state = run(['docker','exec','mj_procurement_management_backend','python','-c',DJANGO+"""
from django.conf import settings
from django.urls import resolve
from procurement_management_api.purchases.prepurchase_models import PrePurchase,PurchaseMakingCommand
assert not settings.PRE_PURCHASE_REQUIRE_REGISTRATION
for path in ['purchases/pre-purchases','purchases/made','purchases/making/preview','purchases/making/confirm']:
 resolve('/api/procurement-management/'+path)
print(__import__('json').dumps({'prePurchaseCount':PrePurchase.objects.count(),'makingCommands':PurchaseMakingCommand.objects.count(),'legacyClientCompatibility':True}))
"""],True)
        public['backend']=json.loads(state.decode().strip().splitlines()[-1])
        assert registry==digest(ROOT/'.runtime/apps-registry.json') and gateway==digest(ROOT/'.runtime/nginx.conf')
        now = json.loads(run(['docker','inspect',*other],True))
        assert all(c['Id']==other[c['Name']]['id'] and c['Image']==other[c['Name']]['image'] for c in now),'Unrelated production containers changed'
        write('evidence/public-verification.json',public)
        write('evidence/publication-status.json',{'published':True,'at':datetime.now(timezone.utc).isoformat(),'services':TARGETS,'images':images,'frontendPublished':False,'businessCleanup':False,'legacyClientCompatibility':True,'migrations':EXPECTED,'otherProductionContainersUnchanged':True,'portalRegistryUnchanged':True})
        stage('Compatible backend and both workers healthy; frontend and business data retained for preview review')
    except BaseException as error:
        stage('Stage failed; restore previous backend/workers and scoped config, retaining additive schema and data')
        retained = False
        if started:
            # Once a preview user has created new-format facts, an old backend
            # cannot safely interpret multi-source allocations. Prefer a repair
            # on the compatible version; never restore a whole database.
            if schema_ready:
                retained = int(one('from procurement_management_api.purchases.prepurchase_models import PrePurchase;print(PrePurchase.objects.count())').decode().strip().splitlines()[-1])>0
            if retained:
                refs(True)
                run(compose('deploy','up','-d','--no-deps','--no-build',*TARGETS));health(SERVICES)
                stage('New-format business facts exist; retained compatible backend for repair')
            else:
                run(compose('deploy','stop','--timeout','30',*TARGETS));refs(False)
                run(compose('rollback','up','-d','--no-deps','--no-build',*TARGETS));health(SERVICES)
            run(['docker','exec','mj_gateway','nginx','-s','reload'])
        write('evidence/publication-status.json',{'published':False,'rolledBack':started and not retained,'compatibleBackendRetained':retained,'error':str(error),'frontendPublished':False,'businessCleanup':False,'databaseRestored':False})
        raise

with (ROOT/'.runtime/platform-app-mutation.lock').open('a') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    images = preflight()
    if APPLY:publish(images)
