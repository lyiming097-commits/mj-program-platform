"""Publish the approved pre-purchase cutover from a frozen, backed-up candidate.

Effective deployment files are created from the current running configuration.
Only procurement services and their persistent image/registration settings change.
"""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[3]
P = Path(sys.argv[1]).resolve()
assert P.is_relative_to((ROOT/'backups/apps/procurement-management').resolve())
os.umask(0o077)
LOG = (P/'evidence/final-publication.log').open('a', buffering=1)
BACK = 'procurement-management-backend'
FRONT = 'procurement-management-frontend'
WORKERS = ['procurement-management-material-worker', 'procurement-management-warehouse-worker']
WRITERS = [BACK, *WORKERS]
SERVICES = [BACK, FRONT, *WORKERS]
FLAG = 'PROCUREMENT_PRE_PURCHASE_REQUIRE_REGISTRATION'
BASE = 'https://oa.hzmaijie.com:4433'
CONTAINER = 'mj_procurement_management_frontend'
DJANGO = "import os;os.environ.setdefault('DJANGO_SETTINGS_MODULE','mj_backend.settings');import django;django.setup();"
MAINTENANCE_ACTOR = 'service:prepurchase-cutover'


def stage(message):
    line = datetime.now(timezone.utc).isoformat()+' '+message
    LOG.write(line+'\n')
    print(line, flush=True)


def run(args, capture=False, **kwargs):
    result = subprocess.run(args, cwd=ROOT, check=True,
        stdout=subprocess.PIPE if capture else LOG, stderr=LOG, **kwargs)
    return result.stdout if capture else None


def write(name, value):
    (P/name).write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n')


def digest(path):
    checksum = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(8*1024*1024), b''):
            checksum.update(block)
    return checksum.hexdigest()


def compose(mode, *args):
    return ['docker', 'compose', '-p', 'mj_program', '--project-directory', str(ROOT),
        '-f', str(P/(mode+'.private.json')), *args]


def one(script):
    return run(compose('maintenance', 'run', '--rm', '--no-deps', BACK,
        'python', '-c', DJANGO+script), True)


def mount_gate():
    item = json.loads(run(['findmnt', '-J', '-T', str(ROOT/'backups'),
        '-o', 'SOURCE,FSTYPE,UUID'], True))['filesystems'][0]
    assert item['source'].split('[')[0] == '/dev/sda'
    assert item['fstype'] == 'xfs' and item['uuid'] == 'b6a8a116-d267-4755-b300-758729d7750b'
    write('evidence/mount-at-release.json', item)


def health(services):
    until = time.monotonic()+240
    while time.monotonic() < until:
        rows = json.loads(run(['docker', 'inspect', *['mj_'+s.replace('-', '_') for s in services]], True))
        if all(c['State']['Status'] == 'running' and c['State'].get('Health', {}).get('Status') == 'healthy' for c in rows):
            return rows
        assert all(c['State']['Status'] not in ('dead', 'exited') for c in rows), 'Service exited'
        time.sleep(2)
    raise RuntimeError('Application readiness timed out')


def baseline_gate():
    previous = json.loads((P/'previous/containers.private.json').read_text())
    current = json.loads(run(['docker', 'inspect', *[c['Name'] for c in previous]], True))
    assert {c['Name']: (c['Id'], c['Image']) for c in previous} == {c['Name']: (c['Id'], c['Image']) for c in current}, 'Application runtime changed'
    old = json.loads((P/'previous/.runtime/compose.apps.yaml').read_text())
    current = json.loads((ROOT/'.runtime/compose.apps.yaml').read_text())
    assert all(old['services'][s] == current['services'][s] for s in SERVICES), 'Application runtime config changed'
    assert digest(P/'previous/apps/procurement-management/app.manifest.yaml') == digest(ROOT/'apps/procurement-management/app.manifest.yaml')
    for c in previous:
        assert run(['docker', 'image', 'inspect', c['Config']['Image'], '--format', '{{.Id}}'], True).decode().strip() == c['Image'], 'Baseline image tag changed'


def preflight():
    mount_gate()
    baseline_gate()
    run(['python3', 'scripts/frontend-release.py', 'check', '--app',
        'procurement-management', '--env-file', 'server.env.docker'])
    for mode in ('deploy', 'rollback', 'maintenance'):
        run(compose(mode, 'config', '--quiet'))
    new = json.loads((P/'deploy.private.json').read_text())
    old = json.loads((P/'rollback.private.json').read_text())
    assert len({new['services'][s]['image'] for s in WRITERS}) == 1
    assert all(str(new['services'][s]['environment'][FLAG]) == '1' for s in WRITERS)
    for service in SERVICES:
        left, right = new['services'][service].copy(), old['services'][service].copy()
        left.pop('image'); right.pop('image')
        if service in WRITERS:
            left['environment'] = {k: v for k, v in left['environment'].items() if k != FLAG}
            right['environment'] = {k: v for k, v in right['environment'].items() if k != FLAG}
        assert left == right, ('Unexpected deployment change', service)
    fp = json.loads((P/'evidence/frozen-source.json').read_text())
    expected = {}
    for path, checksum in fp.items():
        assert digest(P/'source'/path) == checksum, ('Frozen source drift', path)
        if path.startswith('apps/procurement-management/'):
            assert digest(ROOT/path) == checksum, ('App worktree drift', path)
        if path.startswith('apps/procurement-management/backend/'):
            expected['/app/'+path.removeprefix('apps/procurement-management/backend/')] = checksum
    check = "import sys,json,hashlib;from pathlib import Path;fp=json.load(sys.stdin);bad=[p for p,h in fp.items() if not Path(p).is_file() or hashlib.sha256(Path(p).read_bytes()).hexdigest()!=h];assert not bad,bad;print(len(fp))"
    files = run(['docker', 'run', '--rm', '-i', '--network', 'none', '--entrypoint',
        'python', new['services'][BACK]['image'], '-c', check], True, input=json.dumps(expected).encode())
    checks = one("""
from django.core.management import call_command
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor
from procurement_management_api.maintenance.prepurchase_cutover import model_map,selected,blockers,validate_destination
from pathlib import Path
import json
validate_destination(Path('/usr/local/mj_program_platform/backups'))
call_command('check')
call_command('makemigrations',check=True,dry_run=True)
with transaction.atomic():
 with connection.cursor() as c:c.execute('SET TRANSACTION READ ONLY')
 e=MigrationExecutor(connection)
 assert not e.migration_plan(e.loader.graph.leaf_nodes()),'Unexpected pending migrations'
 models=model_map()
 blocked=blockers(models)
 assert not blocked,blocked
 counts={k:q.count() for k,q in selected(models).items()}
 print(json.dumps({'deleteCounts':counts,'blockers':blocked,'migrationsPending':0}))
""")
    (P/'evidence/candidate-django-check.log').write_bytes(checks)
    images = {s: run(['docker', 'image', 'inspect', new['services'][s]['image'], '--format', '{{.Id}}'], True).decode().strip() for s in SERVICES}
    write('evidence/preflight.json', {'passed': True, 'backendFiles': int(files), 'images': images,
        'candidate': json.loads(checks.decode().strip().splitlines()[-1]),
        'maintenanceActor': MAINTENANCE_ACTOR, 'authorization': 'user explicitly requested publication of all pending procurement changes'})
    stage('Candidate source, images, registration policy, migrations, cleanup scope and reference protections verified')
    return images


def refs(new):
    desired = json.loads((P/('deploy.private.json' if new else 'rollback.private.json')).read_text())
    for file, is_manifest in [(ROOT/'apps/procurement-management/app.manifest.yaml', True),
            (ROOT/'.runtime/compose.apps.yaml', False)]:
        doc = json.loads(file.read_text())
        services = doc['compose']['services'] if is_manifest else doc['services']
        for name in SERVICES:
            services[name]['image'] = desired['services'][name]['image']
            if not is_manifest and name in WRITERS:
                services[name].setdefault('environment', {})[FLAG] = desired['services'][name]['environment'][FLAG]
        temp = file.with_suffix('.prepurchase-final-tmp')
        temp.write_text(json.dumps(doc, ensure_ascii=False, indent=2)+'\n')
        os.chmod(temp, file.stat().st_mode & 0o777)
        os.replace(temp, file)
    file = ROOT/'server.env.docker'
    original = (P/'previous/server.env.docker').read_text().splitlines()
    previous = [line for line in original if line.startswith(FLAG+'=')]
    assert len(previous) <= 1
    lines = [line for line in file.read_text().splitlines() if not line.startswith(FLAG+'=')]
    lines += [FLAG+'=1'] if new else previous
    temp = file.with_suffix('.prepurchase-final-tmp')
    temp.write_text('\n'.join(lines)+'\n')
    os.chmod(temp, file.stat().st_mode & 0o777)
    os.replace(temp, file)


def backups():
    mount_gate()
    def part(name):
        with (P/'evidence'/('backup-'+name+'.log')).open('wb') as stream:
            subprocess.run(['python3', str(P/'backup.py'), name], cwd=ROOT, stdout=stream,
                stderr=subprocess.STDOUT, check=True)
        stage('Final '+name+' backup readable and verified')
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [pool.submit(part, name) for name in ('databases', 'media', 'images')]
        for job in jobs:
            job.result()
    for name in ('databases', 'media', 'images'):
        data = json.loads((P/'evidence'/('backup-'+name+'.json')).read_text())
        for item in ([data] if name == 'images' else data.values()):
            path = Path(item['path'])
            assert path.resolve().is_relative_to(P)
            assert item['verified'] and path.stat().st_size == item['bytes'] and digest(path) == item['sha256']


def cleanup():
    directory = str(P/'cleanup-final')
    stage('Create final per-record cleanup manifest and archive dedicated business attachments')
    output = one("from django.core.management import call_command;call_command('prepare_pre_purchase_cutover',output="+repr(directory)+")")
    (P/'evidence/cleanup-prepare.log').write_bytes(output)
    manifest = json.loads((Path(directory)/'manifest.json').read_text())
    assert not manifest['blockers'], manifest['blockers']
    planned = json.loads((P/'evidence/preflight.json').read_text())['candidate']['deleteCounts']
    actual = {name: len(value['records']) for name, value in manifest['tables'].items()}
    assert actual == planned, ('Business rows changed after preflight; abort and review the new manifest', actual, planned)
    write('evidence/cleanup-review.json', {'manifestSha256': manifest['sha256'], 'deleteCounts': actual,
        'retained': manifest['retained'], 'blockers': [], 'operator': MAINTENANCE_ACTOR,
        'note': 'Automation maintenance identity; no human login impersonated; approved business-test cleanup scope'})
    stage('Final cleanup scope matches reviewed counts; apply exact manifest in one protected transaction')
    output = one("from django.core.management import call_command;call_command('prepare_pre_purchase_cutover',output="+
        repr(directory)+",apply_digest="+repr(manifest['sha256'])+",operator="+repr(MAINTENANCE_ACTOR)+
        ",writes_paused=True,database_backup_evidence="+repr(str(P/'evidence/backup-databases.json'))+")")
    (P/'evidence/cleanup-apply.log').write_bytes(output)
    result = json.loads((Path(directory)/'result.json').read_text())
    assert result['counts'] == actual
    stage('Scoped business-test cleanup committed; master data, inventory facts and existing audits verified unchanged')
    return result


def publish(images):
    baseline_gate()
    registry, gateway = digest(ROOT/'.runtime/apps-registry.json'), digest(ROOT/'.runtime/nginx.conf')
    containers = json.loads(run(['docker', 'inspect', *run(['docker', 'ps', '-q'], True).decode().split()], True))
    own = {'/mj_'+s.replace('-', '_') for s in SERVICES}
    other = {c['Name']: {'id': c['Id'], 'image': c['Image']} for c in containers
        if c['Name'] not in own and c['Config'].get('Labels', {}).get('com.docker.compose.project') == 'mj_program'}
    write('previous/other-production-containers.json', other)
    paused, cleaned = False, None
    try:
        paused = True
        stage('Pause procurement API and both workers for the final consistent backup and cutover')
        run(compose('rollback', 'stop', '--timeout', '30', *WRITERS))
        states = json.loads(run(['docker', 'inspect', *['mj_'+s.replace('-', '_') for s in WRITERS]], True))
        assert all(not c['State']['Running'] for c in states)
        backups()
        cleaned = cleanup()
        refs(True)
        stage('Switch procurement frontend, backend and both workers to the complete release')
        run(compose('deploy', 'up', '-d', '--no-deps', '--no-build', *SERVICES))
        rows = health(SERVICES)
        assert all(c['Image'] == images[c['Config']['Labels']['com.docker.compose.service']] for c in rows)
        assert all(next(v for v in c['Config']['Env'] if v.startswith(FLAG+'=')) == FLAG+'=1'
            for c in rows if c['Config']['Labels']['com.docker.compose.service'] in WRITERS)
        run(['docker', 'exec', 'mj_gateway', 'nginx', '-t'])
        run(['docker', 'exec', 'mj_gateway', 'nginx', '-s', 'reload'])
        exec((P/'public_checks.py').read_text(), globals())
        public = verify_public()
        for path in ['/api/procurement-management/purchases/pre-purchases?page=1&pageSize=20',
                '/api/procurement-management/purchases/made?page=1&pageSize=20',
                '/api/procurement-management/purchases/making/preview']:
            status, _, _ = fetch(path)
            assert status in (401, 403), (path, status)
            public['anonymousApi'][path] = status
        original = json.loads((P/'cleanup-final/manifest.json').read_text())
        record_ids = {name: [row['id'] for row in value['records']] for name, value in original['tables'].items()}
        checks = run(['docker', 'exec', '-i', 'mj_procurement_management_backend', 'python', '-c', DJANGO+"""
from django.conf import settings
from django.core.management import call_command
from django.urls import resolve
from procurement_management_api.maintenance.prepurchase_cutover import model_map,selected
import json,sys
assert settings.PRE_PURCHASE_REQUIRE_REGISTRATION
call_command('check')
call_command('migrate',check=True)
for path in ['purchases/pre-purchases','purchases/made','purchases/making/preview','purchases/making/confirm']:
 resolve('/api/procurement-management/'+path)
models=model_map()
counts={k:q.count() for k,q in selected(models).items()}
original=json.load(sys.stdin)
remaining={name:models[name].objects.filter(pk__in=ids).count() for name,ids in original.items()}
assert not any(remaining.values()),remaining
print(json.dumps({'registrationRequired':True,'businessCounts':counts,'originalCleanupRecordsRemaining':remaining}))
"""], True, input=json.dumps(record_ids).encode())
        (P/'evidence/production-django-check.log').write_bytes(checks)
        public['backend'] = json.loads(checks.decode().strip().splitlines()[-1])
        assert registry == digest(ROOT/'.runtime/apps-registry.json') and gateway == digest(ROOT/'.runtime/nginx.conf')
        now = json.loads(run(['docker', 'inspect', *other], True))
        assert all(c['Id'] == other[c['Name']]['id'] and c['Image'] == other[c['Name']]['image'] for c in now), 'Unrelated production containers changed'
        write('evidence/public-verification.json', public)
        write('evidence/publication-status.json', {'published': True, 'at': datetime.now(timezone.utc).isoformat(),
            'services': SERVICES, 'images': images, 'frontendPublished': True, 'businessCleanup': cleaned,
            'registrationRequired': True, 'otherProductionContainersUnchanged': True,
            'portalRegistryUnchanged': True, 'realLoginBrowser': 'User confirmed preview; no production login impersonated'})
        stage('All four services healthy; public pages/assets, API protection, strict registration and reviewed business cleanup verified')
    except BaseException as error:
        stage('Release failed; restore paired procurement images and scoped configuration, preserving current database')
        if paused:
            run(compose('deploy', 'stop', '--timeout', '30', *SERVICES))
            refs(False)
            run(compose('rollback', 'up', '-d', '--no-deps', '--no-build', *SERVICES))
            health(SERVICES)
            run(['docker', 'exec', 'mj_gateway', 'nginx', '-s', 'reload'])
        # A committed cleanup remains explicit even if later verification fails.
        if cleaned is None and (P/'cleanup-final/result.json').exists():
            cleaned = json.loads((P/'cleanup-final/result.json').read_text())
        write('evidence/publication-status.json', {'published': False, 'rolledBack': paused,
            'businessCleanup': cleaned, 'databaseRestored': False, 'error': str(error)})
        raise


if __name__ == '__main__':
    with (ROOT/'.runtime/platform-app-mutation.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        images = preflight()
        if '--apply' in sys.argv[2:]:
            publish(images)
