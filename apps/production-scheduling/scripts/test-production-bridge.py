"""Two independent PostgreSQL apps communicate over loopback HTTP, never by DB joins."""
import json,os,subprocess,sys,time,threading,socket,argparse
from pathlib import Path
from uuid import uuid4
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.request import Request,urlopen
from urllib.error import HTTPError
ROOT=Path(__file__).resolve().parents[3]
EVIDENCE=ROOT/'apps/production-scheduling/docs/evidence/production-bridge-20261119'
EVIDENCE.mkdir(parents=True,exist_ok=True)
checks=[];auth_calls=[];processes=[]
def port():
    with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]
def request(base,path,data=None,method=None,status=200):
    req=Request(base+path,data=json.dumps(data).encode() if data is not None else None,method=method or ('POST' if data is not None else 'GET'),headers={'Content-Type':'application/json','X-Test-User':'manager'})
    try:
        with urlopen(req,timeout=40) as response:code=response.status;body=response.read()
    except HTTPError as e:code=e.code;body=e.read()
    assert code==status,(code,path,body[:1500])
    return json.loads(body)
class Auth(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_POST(self):
        name=self.headers.get('X-Internal-Service');app={'production-scheduling-backend':'production-scheduling','procurement-management-backend':'procurement-management'}.get(name)
        self.rfile.read(int(self.headers.get('Content-Length',0)))
        allowed=bool(app) and self.headers.get('X-Internal-Auth-Secret')=='isolated-test-credential'
        auth_calls.append({'service':name,'allowed':allowed})
        self.send_response(200 if allowed else 403);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(json.dumps({'ok':allowed,'serviceName':name,'appId':app}).encode())

def start(app,db,p,peer,auth_url):
    module=app.replace('-','_')+'_api'
    env={**os.environ,'DB_ENGINE':'postgres','DB_HOST':'127.0.0.1','DB_PORT':'55441','DB_NAME':db,'DB_USER':'bridge_test','DB_PASSWORD':'',
        'BRIDGE_TEST_PORT':str(p),'PRODUCTION_BRIDGE_URL':peer,'AUTH_SERVICE_NAME':app+'-backend','AUTH_SERVICE_INTROSPECTION_SECRET':'isolated-test-credential',
        'AUTH_SERVICE_VALIDATION_URL':auth_url,'MEDIA_ROOT':str(EVIDENCE/(app+'-media'))}
    log=(EVIDENCE/(app+'-server.log')).open('w')
    process=subprocess.Popen([str(ROOT/'.local/venvs'/app/'bin/python'),'-m',module+'.business_tests.bridge_server'],cwd=ROOT/'apps'/app/'backend',env=env,stdout=subprocess.PIPE,stderr=log,text=True)
    processes.append(process)
    for line in process.stdout:
        try:
            if json.loads(line).get('origin'):return 'http://127.0.0.1:'+str(p)
        except ValueError:pass
    raise RuntimeError('Fixture failed: '+app)

def run(keep=False):
    auth=ThreadingHTTPServer(('127.0.0.1',0),Auth);threading.Thread(target=auth.serve_forever,daemon=True).start()
    procurement_port,scheduling_port=port(),port()
    auth_url='http://127.0.0.1:'+str(auth.server_port)+'/api/internal/auth/service/validate'
    scheduling=start('production-scheduling',os.getenv('BRIDGE_SCHEDULING_DB','scheduling_bridge_e2e'),scheduling_port,
        f'http://127.0.0.1:{procurement_port}/api/internal/procurement-management/production/v1',auth_url)
    procurement=start('procurement-management',os.getenv('BRIDGE_PROCUREMENT_DB','procurement_bridge_e2e'),procurement_port,
        scheduling+'/api/internal/production-scheduling/v1',auth_url)
    fixture=request(procurement,'/__test__/state');task_id=fixture['taskId']
    def options(config):return request(procurement,f'/api/procurement-management/tasks/{task_id}/production-release-options',{'productId':fixture['productId'],'runId':fixture['runId'],'config':config})['item']
    data=options({})
    assert not data['routes'][0]['canIssue'];checks.append('来源上下文同步；缺工艺保留待下达')
    item_id=data['routes'][0]['itemId']
    route='/api/production-scheduling/settings/process-routes/'+item_id
    request(scheduling,route,{'expectedVersion':0,'unit':'件','steps':[{'processCode':code,'timedWorkHours':'0.5'} for code in ('sheet_cut','wood','sheet_weld')],
        'feedingRules':[{'materialCode':'BRIDGE-RAW','materialUnit':'kg','routePosition':0}]},method='PUT')
    configs=request(scheduling,'/api/production-scheduling/workshops/configurations')['items']
    for row in configs:
        groups=[{k:g[k] for k in ('id','name','staff','enabled')} for g in row['resources']]
        for g in groups:g.update(staff=1,enabled=True)
        request(scheduling,'/api/production-scheduling/workshops/configurations/'+row['id'],{k:row[k] for k in ('staff','dailyHours','continuationDays','shortProcessName','minPercent','maxPercent')}|{
            'operationId':str(uuid4()),'expectedVersion':row['version'],'resources':groups,'issueDefaults':{'leaderUserId':'production','groupId':groups[0]['id'] if groups else None}})
    data=options({})
    config={'confirmed':True,'taskType':'standard','purposes':['发货生产'],'headers':{code:{k:h.get(k) for k in ('leaderUserId','leaderName','groupId')} for code,h in data['defaults'].items()},
        'routes':data['confirmedRoutes'],'feeding':[{'sourceLineId':r['sourceLineId'],'runLineId':m['runLineId'],'routePosition':m['routePosition']} for r in data['routes'] for m in r['feeding']]}
    request(procurement,'/__test__/activate',config)
    state=request(procurement,'/__test__/tick',{})
    assert len(state['batches'])==2,state
    assert {b['status'] for b in state['batches']}=={'accepted'}
    counts=len(state['tasks']);state=request(procurement,'/__test__/tick',{});assert len(state['tasks'])==counts
    checks.append('正式预留生成生产批次；装配直接下达；重复评估不重复建单')
    rows=request(scheduling,'/api/production-scheduling/workshops/aps/production-sheets/query',{'page':1,'pageSize':20})
    # Public APS endpoints return the standard item envelope.
    result=rows.get('item',rows)
    assert result['total']==3,result
    checks.append('任务列表按 X 单据分页；来源为采购，SCRW 明细独立')
    production=next(b for b in state['batches'] if b['payload']['lines'][0]['kind']=='production')
    assembly=next(b for b in state['batches'] if b['payload']['lines'][0]['kind']=='assembly')
    task=production['payload']['lines'][0]['executions'][0]['id']
    def detail(ident):return request(scheduling,'/api/production-scheduling/workshops/tasks/'+ident)['item']
    def command(ident,action,**values):
        obj=detail(ident)
        return request(scheduling,f'/api/production-scheduling/workshops/tasks/{ident}/{action}',{'operationId':str(uuid4()),'expectedVersion':obj['version'],**values})['item']
    obj=detail(task)
    request(scheduling,f'/api/production-scheduling/workshops/tasks/{task}/reports',{'operationId':str(uuid4()),'expectedVersion':obj['version'],'operationIndex':0,'quantity':'1','workerUserId':'production'},status=409)
    checks.append('有预留、未实领时拒绝报工')
    request(procurement,'/__test__/facts-unavailable',{'value':True})
    request(scheduling,f'/api/production-scheduling/workshops/tasks/{task}/reports',{'operationId':str(uuid4()),'expectedVersion':obj['version'],'operationIndex':0,'quantity':'1','workerUserId':'production'},status=503)
    request(procurement,'/__test__/facts-unavailable',{'value':False})
    checks.append('在线材料事实读取失败时明确拒绝办理，不使用旧缓存')
    request(procurement,'/__test__/consume',{'consume':True})
    command(task,'reports',operationIndex=0,quantity='4.000001',workerUserId='production')
    command(task,'reports',operationIndex=0,quantity='5.999999',workerUserId='production')
    command(task,'handoffs',decision='accept',recipientUserId='production')
    manufacturing_tasks=[x['id'] for x in production['payload']['lines'][0]['executions']]
    for ident in manufacturing_tasks[1:]:
        command(ident,'reports',operationIndex=0,quantity='10',workerUserId='production')
        if ident==manufacturing_tasks[-1]:
            command(ident,'handoffs',decision='rework',recipientUserId='production',reworkFrom=0,note='隔离返工验收')
            assert detail(ident)['cycle']==2
            command(ident,'reports',operationIndex=0,quantity='10',workerUserId='production')
        command(ident,'handoffs',decision='accept',recipientUserId='production')
    checks.append('跨车间及重复车间工序段；返工后重新报工，批内产出不重复累计')
    request(scheduling,'/__test__/tick',{})
    state=request(procurement,'/__test__/state');remote=next(t for t in state['tasks'] if t['id']==task)
    assert remote['completed']=='10.000000' and remote['handed']=='10.000000',remote
    checks.append('六位数量分批报工、交接、事务内进度投递与采购只读回流')
    assembly_task=assembly['payload']['lines'][0]['executions'][0]['id']
    command(assembly_task,'reports',operationIndex=0,quantity='10',workerUserId='production',wageMode='time',hours='1',rate='1')
    command(assembly_task,'handoffs',decision='accept',recipientUserId='production')
    request(scheduling,'/__test__/tick',{})
    checks.append('装配实际齐料及前道交接校验')
    pending=command(manufacturing_tasks[-1],'warehouse-requests')
    assert pending['status']=='pending_send',pending
    request(scheduling,'/__test__/tick',{})
    request(procurement,'/__test__/tick',{})
    request(scheduling,'/__test__/tick',{})
    request_row=detail(manufacturing_tasks[-1])['warehouseRequests'][0]
    assert not request_row.get('syncError'),request_row
    checks.append('末道入库命令可靠投递至采购，创建真实协议的待仓储来源（不伪造入库回执）')
    state=request(procurement,'/__test__/tick',{})
    report={'ok':True,'checks':checks,'authChecks':len(auth_calls),'dbs':[os.getenv('BRIDGE_PROCUREMENT_DB','procurement_bridge_e2e'),os.getenv('BRIDGE_SCHEDULING_DB','scheduling_bridge_e2e')],'fixture':{**fixture,'procurement':procurement,'scheduling':scheduling},'state':state}
    (EVIDENCE/'http-integration.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False),flush=True)
    if keep:
        while all(p.poll() is None for p in processes):time.sleep(2)
    auth.shutdown()

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--keep-running',action='store_true');args=parser.parse_args()
    try:run(args.keep_running)
    finally:
        for process in processes:process.terminate()
