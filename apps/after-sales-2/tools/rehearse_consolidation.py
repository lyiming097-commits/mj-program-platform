#!/usr/bin/env python3
"""Exercise the same cutover/recovery runner on restored databases, no host DB ports."""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from prepare_consolidation import prepare, write


def run(args,**kwargs):return subprocess.run(args,check=True,**kwargs)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work-directory',required=True)
    parser.add_argument('--inject-failure',action='store_true')
    parser.add_argument('--watchdog-test',action='store_true')
    parser.add_argument('--stale-mount-test',action='store_true',help='Exercise an orphaned read-only file bind mount without restarting the gateway')
    args=parser.parse_args();work=Path(args.work_directory).resolve()
    backup=Path((work/'backup-path').read_text());pg='mj_consolidation_rehearsal_pg';network='mj_consolidation_rehearsal'
    # Explicit guards prevent accidental use of the production PostgreSQL containers.
    networks=json.loads(subprocess.check_output(['docker','inspect',pg]))[0]['NetworkSettings']['Networks']
    if set(networks)!={network}:raise RuntimeError('Rehearsal database network is not isolated')
    attempt=work/('full-rehearsal-watchdog' if args.watchdog_test else 'full-rehearsal-failure' if args.inject_failure else 'full-rehearsal-success')
    if (attempt/'release/maintenance-started').exists():
        attempt=attempt.with_name(attempt.name+'-'+time.strftime('%H%M%S',time.gmtime()))
    attempt.mkdir(exist_ok=True,mode=0o700)
    runtime=attempt/'runtime';runtime.mkdir(exist_ok=True)
    current={'name':'mj-consolidation-drill','services':{},'networks':{'consolidation_db':{'external':True,'name':network}}}
    old=json.loads((work/'current-compose.private.json').read_text())
    for app,db,user in [('after-sales','after_sales_db','after_sales_user'),('after-sales-2','after_sales_2_db','after_sales_2_user')]:
        run(['docker','exec',pg,'dropdb','-U','postgres','--force',db])
        run(['docker','exec',pg,'createdb','-U','postgres','-O',user,db])
        with (backup/(app+'.dump')).open('rb') as f:run(['docker','exec','-i',pg,'pg_restore','-U',user,'-d',db,'--no-owner'],stdin=f)
        n=app+'-backend'
        current['services'][n]={'image':old['services'][n]['image'],'container_name':'mj_consolidation_'+app.replace('-','_')+'_backend',
            'environment':{'DB_ENGINE':'postgres','DB_HOST':pg,'DB_NAME':db,'DB_USER':user,'MEDIA_ROOT':'/app/uploads','RUN_MIGRATIONS':'0','RUN_SYNCDB':'0','COLLECT_STATIC':'0'},
            'networks':{'consolidation_db':{'aliases':[n]}},'volumes':[{'type':'bind','source':str(work/(app+'-media')),'target':'/app/uploads'}],
            'healthcheck':{'test':['CMD','python','-c',"import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/health/ready')"],'interval':'2s','timeout':'2s','retries':10}}
        n=app+'-frontend';current['services'][n]={'image':old['services'][n]['image'],'container_name':'mj_consolidation_'+app.replace('-','_')+'_frontend','networks':{'consolidation_db':{'aliases':[n]}},'healthcheck':{'test':['CMD','wget','-q','-O','/dev/null','http://127.0.0.1/'+app+'/'],'interval':'2s','timeout':'2s','retries':10}}
    for n in ['after-sales-manual-renderer','portal-frontend']:
        current['services'][n]={'image':old['services'][n]['image'],'container_name':'mj_consolidation_'+n.replace('-','_'),'networks':{'consolidation_db':{'aliases':[n]}}}
    variables=[];locations=[]
    for app in ['after-sales','after-sales-2']:
        prefix=app.replace('-','_')
        for kind,port in [('backend',8000),('frontend',80)]:variables.append('        set $app_%s_%s_%s_url http://%s-%s:%s;'%(prefix,kind,port,app,kind,port))
        for path,kind,port in [('/api/'+app+'/','backend',8000),('= /'+app,'frontend',80),('/'+app+'/','frontend',80)]:
            locations.append('        location %s {\n            proxy_pass $app_%s_%s_%s_url;\n        }'%(path,prefix,kind,port))
    nginx='events {}\nhttp {\n    resolver 127.0.0.11 valid=1s;\n    server { listen 80;\n'+ '\n'.join(variables+locations)+'\n    }\n}\n'
    (runtime/'nginx.conf').write_text(nginx)
    production_registry=json.loads((Path(__file__).resolve().parents[3]/'.runtime/apps-registry.json').read_text())
    write(runtime/'apps-registry.json',production_registry);write(runtime/'compose.apps.yaml',current)
    current['services']['drill-gateway']={'image':'docker.m.daocloud.io/library/nginx:1.27-alpine','container_name':'mj_consolidation_gateway','networks':{'consolidation_db':{}},'volumes':[{'type':'bind','source':str(runtime/'nginx.conf'),'target':'/etc/nginx/nginx.conf','read_only':True}],'ports':['127.0.0.1::80']}
    write(attempt/'baseline.private.json',current)
    run(['docker','compose','-p',current['name'],'-f',str(attempt/'baseline.private.json'),'up','-d','--no-deps'],stdout=subprocess.DEVNULL)
    if args.stale_mount_test:
        replacement=runtime/'replacement-nginx.conf';replacement.write_text(nginx);replacement.replace(runtime/'nginx.conf')
    generated=json.loads(json.dumps(current))
    for kind in ['backend','frontend']:
        n='after-sales-legacy-'+('guide' if kind=='frontend' else kind)
        generated['services'][n]={'image':'mj_program/after-sales-legacy:consolidation-candidate','container_name':'mj_consolidation_legacy_'+kind,'networks':{'consolidation_db':{'aliases':[n]}},'healthcheck':{'test':['CMD','wget','-q','-O','/dev/null','http://127.0.0.1/healthz'],'interval':'2s','timeout':'2s','retries':10}}
    new_nginx=nginx.replace('app_after_sales_backend_8000_url http://after-sales-backend:8000','app_after_sales_backend_8000_url http://after-sales-legacy-backend:80').replace('app_after_sales_frontend_80_url http://after-sales-frontend:80','app_after_sales_frontend_80_url http://after-sales-legacy-guide:80')
    new_registry=json.loads(json.dumps(production_registry))
    for app in new_registry['apps']:
        if app['id']=='after-sales':app['portal']['visible']=False
        if app['id']=='after-sales-2':app['name']='迈杰服务'
    overrides={'rehearsal':True,'gateway':'mj_consolidation_gateway','platform_lock':str(attempt/'platform.lock'),'migration_container':'mj_consolidation_drill_offline',
               'databases':{app:{'container':pg,'name':db,'user':user} for app,db,user in [('after-sales','after_sales_db','after_sales_user'),('after-sales-2','after_sales_2_db','after_sales_2_user')]},
               'candidate_gateway':new_nginx,'candidate_registry':new_registry,'candidate_raw':generated}
    prepare(attempt/'release',current,generated,{n:runtime/n for n in ['nginx.conf','apps-registry.json','compose.apps.yaml']},work/'seed-baseline.json',overrides)
    if args.watchdog_test:
        state_file=attempt/'release/release-state.private.json';state=json.loads(state_file.read_text());state['abort_seconds']=55;write(state_file,state)
    # All baseline backends must be healthy before starting the maintenance timer.
    from consolidation_release import Release
    release=Release(attempt/'release')
    for n in ['after-sales-backend','after-sales-2-backend']:release.wait_healthy(current['services'][n]['container_name'])
    start=time.monotonic()
    command=[sys.executable,str(Path(__file__).with_name('consolidation_release.py')),'--directory',str(attempt/'release'),'--execute']
    if args.inject_failure:command+=['--inject-failure']
    if args.watchdog_test:
        process=subprocess.Popen(command,stdout=(attempt/'execution.log').open('w'),stderr=subprocess.STDOUT)
        end=time.monotonic()+65
        while time.monotonic()<end and not (attempt/'release/database-mutation-started').exists():
            if process.poll() is not None:raise RuntimeError('Controller exited before watchdog test')
            time.sleep(0.25)
        process.kill();process.wait(timeout=5)
        end=time.monotonic()+140
        while time.monotonic()<end and not (attempt/'release/recovered').exists():time.sleep(0.5)
        result=process
    else:
        result=subprocess.run(command,stdout=(attempt/'execution.log').open('w'),stderr=subprocess.STDOUT)
    elapsed=time.monotonic()-start
    expected_marker='recovered' if args.inject_failure or args.watchdog_test else 'complete'
    if not (attempt/'release'/expected_marker).exists() or elapsed>=600:
        raise RuntimeError('Drill failed; see '+str(attempt/'execution.log'))
    write(attempt/'result.json',{'passed':True,'seconds':elapsed,'stale_mount_test':args.stale_mount_test,'mode':'watchdog-controller-killed' if args.watchdog_test else 'failure-recovery' if args.inject_failure else 'success','exit_code':result.returncode})
    print('Rehearsal passed:',elapsed,'seconds')

if __name__=='__main__':main()
