"""Freeze this App and back up its current runtime before the backend preview stage."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[3]
os.umask(0o077)
def run(args):return subprocess.check_output(args,cwd=ROOT)
mount=json.loads(run(['findmnt','-J','-T',str(ROOT/'backups'),'-o','SOURCE,FSTYPE,UUID']))['filesystems'][0]
assert mount['source'].split('[')[0]=='/dev/sda' and mount['fstype']=='xfs' and mount['uuid']=='b6a8a116-d267-4755-b300-758729d7750b'
tag='prepurchase-preview-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
release=ROOT/'backups/apps/procurement-management'/tag
for directory in ['source/apps','previous','evidence']: (release/directory).mkdir(parents=True,exist_ok=True)
(release/'evidence/mount.json').write_text(json.dumps(mount))
services=['procurement-management-'+name for name in ('backend','frontend','material-worker','warehouse-worker')]
containers=json.loads(run(['docker','inspect',*['mj_'+name.replace('-','_') for name in services]]))
(release/'previous/containers.private.json').write_text(json.dumps(containers))
current=json.loads((ROOT/'.runtime/compose.apps.yaml').read_text())
for name in services:
    assert current['services'][name]['image']==next(c['Config']['Image'] for c in containers if c['Config']['Labels']['com.docker.compose.service']==name)
old=json.loads((ROOT/'backups/apps/procurement-management/all-pending-20261117-022404/deploy.private.json').read_text())
for name in services: assert old['services'][name]['image']==current['services'][name]['image']
(release/'rollback.private.json').write_text(json.dumps(old))
new=json.loads(json.dumps(old))
image='mj_program/procurement-management-backend:'+tag
for name in [services[0],*services[2:]]:
    new['services'][name]['image']=image
    new['services'][name].setdefault('environment',{})['PROCUREMENT_PRE_PURCHASE_REQUIRE_REGISTRATION']='0'
(release/'deploy.private.json').write_text(json.dumps(new))
for filename in ['server.env.docker','.runtime/compose.apps.yaml','.runtime/apps-registry.json','.runtime/nginx.conf','apps/procurement-management/app.manifest.yaml']:
    target=release/'previous'/filename;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/filename,target)
for container in containers:
    for binding in container['Mounts']:
        if binding['Type']=='bind' and binding['Destination'].startswith('/run/secrets/'):
            source=Path(binding['Source']);target=release/'previous/secrets'/source.name;target.parent.mkdir(exist_ok=True)
            if source.is_file():shutil.copy2(source,target)
ignore=shutil.ignore_patterns('node_modules','dist','__pycache__','*.pyc','*.pyo','*.sqlite3','*.db','.env*','media','staticfiles','.runtime','.local','.venv','.git')
shutil.copytree(ROOT/'apps/procurement-management',release/'source/apps/procurement-management',ignore=ignore)
baseline=ROOT/'backups/apps/procurement-management/all-pending-20261117-022404/source'
for name in ('packages','docker','scripts'):shutil.copytree(baseline/name,release/'source'/name,ignore=ignore)
front=release/'source/apps/procurement-management/frontend'
(front/'node_modules').symlink_to(ROOT/'apps/procurement-management/frontend/node_modules',target_is_directory=True)
(release/'Dockerfile.backend').write_text('FROM '+containers[0]['Config']['Image']+'\nCOPY apps/procurement-management/backend /app\n')
checks={str(p.relative_to(release/'source')):hashlib.sha256(p.read_bytes()).hexdigest() for p in (release/'source/apps/procurement-management').rglob('*') if p.is_file() and 'node_modules' not in p.parts}
(release/'evidence/frozen-source.json').write_text(json.dumps(checks,indent=2))
(release/'release.json').write_text(json.dumps({'tag':tag,'image':image,'frontendPublished':False,'businessCleanup':False,'backendTransition':True},indent=2))
(ROOT/'.runtime/procurement-prepurchase-release.path').write_text(str(release)+'\n')
print(release)
