"""Two independent PostgreSQL databases, real HTTP and internal service validation."""
import os, sys, json, threading, subprocess, time, uuid
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError
ROOT=Path(__file__).resolve().parents[3]
EVIDENCE=ROOT/'apps/production-scheduling/docs/evidence/master-tasks-20261124/http'
EVIDENCE.mkdir(parents=True,exist_ok=True)
processes=[];streams=[];checks=[];auth_calls=[]
PG=os.getenv('MASTER_TEST_POSTGRES','mj_master_tasks_verify_20261124')
PORT=os.getenv('MASTER_TEST_DB_PORT','1207')
class Auth(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        self.rfile.read(int(self.headers.get('Content-Length',0)))
        name=self.headers.get('X-Internal-Service','')
        app={'procurement-management-backend':'procurement-management','production-scheduling-backend':'production-scheduling'}.get(name)
        ok=bool(app) and self.headers.get('X-Internal-Auth-Secret')=='master-isolated-only'
        auth_calls.append({'service':name,'allowed':ok})
        self.send_response(200 if ok else 403);self.send_header('Content-Type','application/json');self.end_headers()
        self.wfile.write(json.dumps({'ok':ok,'appId':app,'serviceName':name}).encode())
auth=ThreadingHTTPServer(('127.0.0.1',0),Auth);threading.Thread(target=auth.serve_forever,daemon=True).start()

def start(app,template):
    db='master_http_'+app.split('-')[0]+'_'+uuid.uuid4().hex[:8]
    subprocess.run(['docker','exec',PG,'createdb','-U','master_verify','--template='+template,db],check=True)
    backend=ROOT/'apps'/app/'backend'
    env={**os.environ,'DB_ENGINE':'postgres','DB_HOST':'127.0.0.1','DB_PORT':PORT,'DB_NAME':db,'DB_USER':'master_verify','DB_PASSWORD':'isolated-master-tests',
        'PYTHONPATH':str(backend)+':'+str(ROOT/'packages/platform-backend'),'DJANGO_SETTINGS_MODULE':'mj_backend.settings',
        'AUTH_SERVICE_NAME':app+'-backend','AUTH_SERVICE_INTROSPECTION_SECRET':'master-isolated-only',
        'AUTH_SERVICE_VALIDATION_URL':f'http://127.0.0.1:{auth.server_port}/api/internal/auth/service/validate'}
    env.pop('AUTH_SERVICE_INTROSPECTION_SECRET_FILE',None)
    module=app.replace('-','_')+'_api.business_tests.master_tasks_fixture'
    log=(EVIDENCE/(app+'.log')).open('w');streams.append(log)
    process=subprocess.Popen([str(ROOT/'.local/venvs'/app/'bin/python'),'-u','-c',f'import django;django.setup();from {module} import main;main()'],
        cwd=ROOT,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,text=True)
    processes.append(process)
    return process,receive(process)

def receive(process):
    line=process.stdout.readline()
    if not line: raise RuntimeError('Fixture stopped: '+str(process.poll()))
    return json.loads(line)
def command(process,action,**kw):
    process.stdin.write(json.dumps({'action':action,**kw})+'\n');process.stdin.flush();return receive(process)
def request(base,path,body=None,status=200,service=None):
    headers={'Content-Type':'application/json'}
    if service: headers.update({'X-Internal-Service':service,'X-Internal-Auth-Secret':'master-isolated-only'})
    req=Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
    try:
        with urlopen(req,timeout=30) as response: result=json.load(response);code=response.status
    except HTTPError as exc: code=exc.code;result=json.load(exc)
    assert code==status,(path,code,result)
    return result
try:
    proc,proc_meta=start('procurement-management','master_procurement')
    prod,prod_meta=start('production-scheduling','master_production')
    command(proc,'peer',url=prod_meta['origin']+'/api/internal/production-scheduling/v1')
    command(prod,'peer',url=proc_meta['origin']+'/api/internal/procurement-management/production/v1')
    # Network failure leaves the original durable event for a later retry.
    command(proc,'peer',url='http://127.0.0.1:1/api/internal/production-scheduling/v1')
    assert command(proc,'deliver')==[None]
    command(proc,'peer',url=prod_meta['origin']+'/api/internal/production-scheduling/v1')
    command(proc,'deliver')
    query='/api/production-scheduling/workshops/aps/master-tasks/query'
    row=request(prod_meta['origin'],query,{'page':1,'pageSize':20})['items'][0]
    assert row['issueState']=='none' and row['requiredQuantity']=='10.000000',row
    assert row['storedQuantity'] is None and row['producedQuantity']=='0.000000'
    checks.append('备料需求先于任务单可见；网络失败可重试；未知入库不显示为零')
    original=command(proc,'payload')
    again=request(prod_meta['origin'],'/api/internal/production-scheduling/v1/master-tasks',original,service='procurement-management-backend')['item']
    assert again['id']==row['id']
    request(prod_meta['origin'],'/api/internal/production-scheduling/v1/master-tasks',original,status=403,service='production-scheduling-backend')
    checks.append('真实服务校验、限定调用方、重复投递返回原总任务')
    command(proc,'issue');command(proc,'deliver')
    after=request(prod_meta['origin'],query,{'page':1,'pageSize':20})['items'][0]
    assert after['issueState']=='full' and after['taskCount']==0,after
    command(prod,'prepare');command(prod,'deliver')
    command(prod,'progress');command(prod,'deliver');command(proc,'refresh')
    projection=command(proc,'projection')
    assert projection['progress']['issueState']=='full'
    assert projection['progress']['producedQuantity']=='0.000000'
    assert projection['progress']['storedQuantity'] is None
    checks.append('显式下发、来单配置执行和版本化总任务进度通过 HTTP 回传；无重复任务')
    after=request(prod_meta['origin'],query,{'page':1,'pageSize':20})['items'][0]
    assert after['taskCount']==1 and after['requiredQuantity']=='10.000000'
    # Re-running both workers leaves the same versioned projection.
    version=projection['progressRevision']
    command(prod,'progress');command(prod,'deliver')
    assert command(proc,'projection')['progressRevision']==version
    checks.append('两端 worker 重跑不增加执行任务或进度版本')
    (EVIDENCE/'result.json').write_text(json.dumps({'ok':True,'checks':checks,'authCalls':auth_calls,'master':after,'projection':projection},ensure_ascii=False,indent=2))
    print(json.dumps({'ok':True,'checks':checks},ensure_ascii=False))
finally:
    for process in processes:process.terminate()
    for process in processes:
        try:process.wait(timeout=10)
        except subprocess.TimeoutExpired:process.kill()
    for stream in streams:stream.close()
    auth.shutdown()
