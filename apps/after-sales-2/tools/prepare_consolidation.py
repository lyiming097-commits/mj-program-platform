#!/usr/bin/env python3
"""Prepare reviewable, scoped deployment artifacts without changing production."""
import argparse
import copy
import hashlib
import json
import secrets
import shutil
import subprocess
from pathlib import Path
from release_support import maintenance, scoped_gateway, scoped_registry

ROOT=Path(__file__).resolve().parents[3]


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n');path.chmod(0o600)


def image_id(image):
    return subprocess.check_output(['docker','image','inspect','--format','{{.Id}}',image],text=True).strip()


def prepare(directory, current, generated, runtime, seed_baseline, overrides=None):
    overrides=overrides or {}
    directory=Path(directory).resolve();directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    directory.chmod(0o700)
    current=copy.deepcopy(current);generated=copy.deepcopy(generated)
    state={'project':current['name'],'rehearsal':bool(overrides.get('rehearsal')),
           'runtime':{k:str(Path(v).resolve()) for k,v in runtime.items()},
           'platform_lock':overrides.get('platform_lock',str(ROOT/'.runtime/platform-app-mutation.lock')),
           'gateway':overrides.get('gateway','mj_gateway'),
           'migration_container':overrides.get('migration_container','mj_service_consolidation_offline'),
           'freeze_token':secrets.token_hex(24), 'databases':overrides.get('databases',{
               'after-sales':{'container':'mj_after_sales_postgres','name':'after_sales_db','user':'after_sales_user'},
               'after-sales-2':{'container':'mj_after_sales_2_postgres','name':'after_sales_2_db','user':'after_sales_2_user'}})}
    state['mounted_runtime']={'nginx.conf':{'container':state['gateway'],'path':'/etc/nginx/nginx.conf'}}
    state['runtime_helper_image']=subprocess.check_output(['docker','inspect','--format','{{.Image}}',state['gateway']],text=True).strip()
    if not state['rehearsal']:
        state['mounted_runtime']['apps-registry.json']={'container':'mj_portal_backend','path':'/run/platform/apps-registry.json'}
    state['runtime_sha256']={}
    for name,path in runtime.items():
        content=Path(path).read_bytes();(directory/('before-'+name)).write_bytes(content)
        state['runtime_sha256'][name]=hashlib.sha256(content).hexdigest()
        mounted=state['mounted_runtime'].get(name)
        if mounted:
            actual=subprocess.check_output(['docker','exec',mounted['container'],'cat',mounted['path']])
            if actual!=content:raise RuntimeError('Active mounted runtime differs from disk; reconcile before preparation: '+name)
    shutil.copyfile(seed_baseline,directory/'seed-baseline.json')
    old_gateway=Path(runtime['nginx.conf']).read_text()
    new_gateway=overrides.get('candidate_gateway') or scoped_gateway(old_gateway,(directory.parent/'generated/nginx.conf').read_text())
    for name,text in [('maintenance-before.conf',maintenance(old_gateway)),('after-nginx.conf',new_gateway),('maintenance-after.conf',maintenance(new_gateway))]:
        (directory/name).write_text(text)
    registry=scoped_registry(json.loads(Path(runtime['apps-registry.json']).read_text()),overrides.get('candidate_registry') or json.loads((directory.parent/'generated/apps-registry.json').read_text()))
    write(directory/'after-apps-registry.json',registry)
    # Pin rollback to actual running image IDs; no mutable :server resolution.
    services=['after-sales-backend','after-sales-frontend','after-sales-manual-renderer','after-sales-2-backend','after-sales-2-frontend','portal-frontend']
    state['rollback_services']=services
    state['containers']={n:s['container_name'] for n,s in current['services'].items() if n.startswith(('after-sales','portal-frontend'))}
    if not state['rehearsal']:
        for n in services:
            current['services'][n]['image']=subprocess.check_output(['docker','inspect','--format','{{.Image}}',current['services'][n]['container_name']],text=True).strip()
    for n in services:current['services'][n].pop('build',None)
    write(directory/'rollback.private.json',current)
    candidate=copy.deepcopy(current)
    for n in ['after-sales-2-backend','after-sales-2-frontend','portal-frontend']:
        candidate['services'][n]['image']=image_id('mj_program/'+n+':consolidation-candidate')
    for n in ['after-sales-legacy-backend','after-sales-legacy-guide']:
        candidate['services'][n]=copy.deepcopy(generated['services'][n]);candidate['services'][n].pop('build',None)
        candidate['services'][n]['image']=image_id('mj_program/after-sales-legacy:consolidation-candidate')
    state['candidate_services']=['after-sales-2-backend','after-sales-2-frontend','portal-frontend','after-sales-legacy-backend','after-sales-legacy-guide']
    state['candidate_images']=list({candidate['services'][n]['image'] for n in state['candidate_services']})
    state['candidate_containers']={n:candidate['services'][n]['container_name'] for n in state['candidate_services']}
    write(directory/'candidate.private.json',candidate)
    runners=copy.deepcopy(current);runners['services']={}
    def offline(service):
        result=copy.deepcopy(service)
        for key in ['build','container_name','depends_on','ports','restart']:
            result.pop(key,None)
        result['healthcheck']={'disable':True}
        result['networks']={n:v for n,v in result['networks'].items() if 'db' in n or state['rehearsal']}
        return result
    for app in ['after-sales','after-sales-2']:
        runner=offline(current['services'][app+'-backend'])
        for volume in runner.get('volumes',[]):volume['read_only']=True
        runner['volumes'].append({'type':'bind','source':str(ROOT/'apps/after-sales-2/tools/consolidation_snapshot.py'),'target':'/snapshot.py','read_only':True})
        runner['entrypoint']=['python','/snapshot.py'];runner['command']=[]
        runners['services'][app+'-export']=runner
        files=copy.deepcopy(runner);files['entrypoint']=['tar'];files['command']=['cz','-C','/app/uploads','.']
        runners['services'][app+'-files']=files
    migration=offline(candidate['services']['after-sales-2-backend'])
    migration['entrypoint']=['python'];migration['command']=['manage.py','check']
    migration['environment']['CONSOLIDATION_FREEZE_TOKEN']=state['freeze_token']
    if state['rehearsal']:migration['environment']['CONSOLIDATION_ALLOW_FAILURE_INJECTION']='1'
    migration['volumes'].append({'type':'bind','source':str(directory),'target':'/release'})
    source_volume=next(v for v in current['services']['after-sales-backend']['volumes'] if v['target']=='/app/uploads')
    migration['volumes'].append({**source_volume,'target':'/legacy-media','read_only':True})
    runners['services']['migration']=migration
    write(directory/'runners.private.json',runners)
    # Compose runtime comes from generated manifests, scoped to both requested apps.
    raw=json.loads(Path(runtime['compose.apps.yaml']).read_text())
    candidate_raw=overrides.get('candidate_raw') or json.loads((directory.parent/'generated/compose.apps.yaml').read_text())
    owned=lambda n:n.startswith(('after-sales-','after-sales-2-'))
    raw['services']={n:s for n,s in raw['services'].items() if not owned(n)}
    raw['services'].update({n:s for n,s in candidate_raw['services'].items() if owned(n)})
    for n in ['after-sales-2-backend','after-sales-2-frontend','portal-frontend','after-sales-legacy-backend','after-sales-legacy-guide']:
        if n in raw['services']:raw['services'][n]['image']=candidate['services'][n]['image']
    write(directory/'after-compose.apps.yaml',raw)
    write(directory/'release-state.private.json',state)
    for config in ['candidate.private.json','rollback.private.json','runners.private.json']:
        subprocess.run(['docker','compose','-p',state['project'],'-f',str(directory/config),'config','--quiet'],check=True,stdout=subprocess.DEVNULL)
    print('Prepared:',directory)
    return state


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--work-directory',required=True)
    args=parser.parse_args();work=Path(args.work_directory).resolve()
    prepare(work/'production',json.loads((work/'current-compose.private.json').read_text()),json.loads((work/'generated-compose.private.json').read_text()),
            {n:ROOT/'.runtime'/n for n in ['nginx.conf','apps-registry.json','compose.apps.yaml']},work/'seed-baseline.json')

if __name__=='__main__':main()
