"""Exercise the two Apps through authenticated HTTP and isolated PostgreSQL only."""
import importlib.util,json,os,threading
from pathlib import Path
from uuid import uuid4
spec=importlib.util.spec_from_file_location('bridge_http',Path(__file__).with_name('test-production-bridge.py'))
h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
h.EVIDENCE=h.ROOT/'apps/production-scheduling/docs/evidence/task-sheet-handoff-20261124'
h.EVIDENCE.mkdir(parents=True,exist_ok=True)
os.environ['TASK_SHEET_HANDOFF_TEST']='1'
checks=[]

def run():
 auth=h.ThreadingHTTPServer(('127.0.0.1',0),h.Auth);threading.Thread(target=auth.serve_forever,daemon=True).start()
 p,s=h.port(),h.port();url=f'http://127.0.0.1:{auth.server_port}/api/internal/auth/service/validate'
 sched=h.start('production-scheduling',os.environ['BRIDGE_SCHEDULING_DB'],s,f'http://127.0.0.1:{p}/api/internal/procurement-management/production/v1',url)
 proc=h.start('procurement-management',os.environ['BRIDGE_PROCUREMENT_DB'],p,sched+'/api/internal/production-scheduling/v1',url)
 r=h.request;state=r(proc,'/__test__/state');task=state['taskId'];ledger=state['ledgerId']
 candidates=r(proc,'/api/procurement-management/workshops/production-sheet-candidates?taskId='+task+'&workshop=wood')['item']
 sheet=r(proc,'/api/procurement-management/workshops/production-sheets',{'operationId':str(uuid4()),'expectedVersion':candidates['taskVersion'],
  'ledgerId':ledger,'taskId':task,'workshop':'wood','documentDate':'2026-11-24','contractName':'隔离交接测试','orderNumber':candidates['orderNumber'],
  'leaderUserId':'production','compilerUserId':'manager','taskType':'standard','purposes':['发货生产'],'notes':'',
  'lines':[{'productionLineId':line['productionLineId'],'dueDate':'2026-12-01'} for line in candidates['lines']]})['item']
 path='/api/procurement-management/production-task-sheets/production/'+sheet['id']
 cmd={'operationId':str(uuid4()),'expectedVersion':sheet['version'],'lineIds':[]}
 outgoing=r(proc,path+'/dispatch',cmd)['item'];assert r(proc,path+'/dispatch',cmd)['item']==outgoing
 r(proc,'/__test__/tick',{});page=r(sched,'/api/production-scheduling/workshops/aps/production-sheets/query',{'page':1,'pageSize':20})
 assert page['total']==1 and page['items'][0]['pendingPreparationCount']==1,page
 checks.append('无工艺、无实领时接收即进入任务列表；下发幂等')
 # Safe withdrawal must release only after both durable phases, then reuse source.
 state=r(proc,path+'/dispatches')['item'];row=next(x for x in state['dispatches'] if x['status']=='received')
 r(proc,path+'/withdraw',{'operationId':str(uuid4()),'expectedVersion':row['version'],'dispatchId':row['id'],'reason':'撤回重发验证'})
 for _ in range(6):r(proc,'/__test__/tick',{})
 state=r(proc,path+'/dispatches')['item'];assert not state['dispatchLocked'],state
 assert r(sched,'/api/production-scheduling/workshops/aps/production-sheets/query',{'page':1,'pageSize':20})['total']==0
 r(proc,path+'/dispatch',{'operationId':str(uuid4()),'expectedVersion':state['version'],'lineIds':[]})
 r(proc,'/__test__/tick',{});page=r(sched,'/api/production-scheduling/workshops/aps/production-sheets/query',{'page':1,'pageSize':20})
 assert page['total']==1 and page['items'][0]['pendingPreparationCount']==1
 checks.append('无执行来单双阶段撤回后释放额度；重新下发复用来源单，无重复有效明细')
 receipt=page['items'][0];detail=r(sched,'/api/production-scheduling/workshops/aps/production-sheets/production/'+receipt['id'])['item'];line=detail['lines'][0]
 prep='/api/production-scheduling/received-task-sheets/lines/'+line['id']+'/prepare'
 context=r(sched,prep)['item']
 prepared=r(sched,prep,{'operationId':str(uuid4()),'expectedVersion':context['version'],
  'steps':[{'processCode':code} for code in ('sheet_cut','wood','sheet_weld')],
  'materials':[{'runLineId':m['runLineId'],'routePosition':0} for m in context['materials']]})['item']
 assert len(prepared['taskIds'])==3
 r(sched,'/__test__/tick',{});state=r(proc,'/__test__/tick',{})
 assert len(state['batches'])==1 and len(state['tasks'])==3,state
 assert all(t['completed']=='0.000000' for t in state['tasks'])
 checks.append('生产端配置跨车间路线和耗料工序；采购映射回执持久化，配置不增加完工')
 page=r(sched,'/api/production-scheduling/workshops/aps/production-sheets/query',{'page':1,'pageSize':20});assert page['total']==1,page
 checks.append('执行单据与来源任务单不重复展示')
 def get(t):return r(sched,'/api/production-scheduling/workshops/tasks/'+t)['item']
 def command(t,action,**values):
  current=get(t);return r(sched,f'/api/production-scheduling/workshops/tasks/{t}/{action}',{'operationId':str(uuid4()),'expectedVersion':current['version'],**values})['item']
 first=prepared['taskIds'][0];obj=get(first)
 r(sched,f'/api/production-scheduling/workshops/tasks/{first}/reports',{'operationId':str(uuid4()),'expectedVersion':obj['version'],'operationIndex':0,'quantity':'1','workerUserId':'production'},status=409)
 r(proc,'/__test__/facts-unavailable',{'value':True})
 r(sched,f'/api/production-scheduling/workshops/tasks/{first}/reports',{'operationId':str(uuid4()),'expectedVersion':obj['version'],'operationIndex':0,'quantity':'1','workerUserId':'production'},status=503)
 r(proc,'/__test__/facts-unavailable',{'value':False});r(proc,'/__test__/consume',{'consume':True})
 for t in prepared['taskIds']:
  command(t,'reports',operationIndex=0,quantity='10',workerUserId='production')
  command(t,'handoffs',decision='accept',recipientUserId='production')
 r(sched,'/__test__/tick',{});state=r(proc,'/__test__/tick',{})
 assert all(t['completed']=='10.000000' and t['handed']=='10.000000' for t in state['tasks']),state
 checks.append('无实领拒绝报工；实时事实失败拒绝办理；实领后报工交接回传且产出不重复累计')
 # Executed tasks must keep their claims when withdrawal is rejected.
 state=r(proc,path+'/dispatches')['item'];row=next(x for x in state['dispatches'] if x['status']=='received')
 r(proc,path+'/withdraw',{'operationId':str(uuid4()),'expectedVersion':row['version'],'dispatchId':row['id'],'reason':'执行保护测试'})
 r(proc,'/__test__/tick',{});r(proc,'/__test__/tick',{})
 state=r(proc,path+'/dispatches')['item'];assert state['dispatchLocked'] is True,state
 checks.append('已有实领或执行事实拒绝直接撤回，额度持续占用')
 # Assembly is compiled without a procurement-owned group or material route.
 target=r(proc,'/api/procurement-management/assembly/targets?taskId='+task)['items'][0]
 assembly=r(proc,'/api/procurement-management/assembly/sheets',{'operationId':str(uuid4()),'expectedVersion':target['taskVersion'],
  'taskId':task,'documentDate':'2026-11-24','taskType':'standard','purposes':['发货生产'],'contractName':'隔离装配',
  'orderNumber':candidates['orderNumber'],'leaderUserId':'production','compilerUserId':'manager',
  'lines':[{'taskProductId':target['id'],'splitKey':'','quantity':'10','dueDate':'2026-12-01'}]})['item']
 assembly_path='/api/procurement-management/production-task-sheets/assembly/'+assembly['id']
 r(proc,assembly_path+'/dispatch',{'operationId':str(uuid4()),'expectedVersion':assembly['version']})
 r(proc,'/__test__/tick',{})
 page=r(sched,'/api/production-scheduling/workshops/aps/production-sheets/query',{'page':1,'pageSize':20})
 receipt=next(row for row in page['items'] if row['kind']=='assembly')
 detail=r(sched,'/api/production-scheduling/workshops/aps/production-sheets/assembly/'+receipt['id'])['item'];line=detail['lines'][0]
 config=next(row for row in r(sched,'/api/production-scheduling/workshops/configurations')['items'] if row['code']=='assembly')
 groups=[{k:g[k] for k in ('id','name','staff','enabled')} for g in config['resources']]
 for group in groups:group.update(staff=1,enabled=True)
 r(sched,'/api/production-scheduling/workshops/configurations/'+config['id'],{k:config[k] for k in ('staff','dailyHours','continuationDays','shortProcessName','minPercent','maxPercent')}|{
   'operationId':str(uuid4()),'expectedVersion':config['version'],'resources':groups})
 prep='/api/production-scheduling/received-task-sheets/lines/'+line['id']+'/prepare';context=r(sched,prep)['item']
 result=r(sched,prep,{'operationId':str(uuid4()),'expectedVersion':context['version'],'steps':[{'processCode':'assembly'}],
   'groupId':groups[0]['id'],'materials':[{'runLineId':m['runLineId'],'routePosition':0} for m in context['materials']]})['item']
 r(sched,'/__test__/tick',{});r(proc,'/__test__/tick',{});assembly_task=result['taskIds'][0]
 command(assembly_task,'reports',operationIndex=0,quantity='10',workerUserId='production',wageMode='time',hours='1',rate='1')
 command(assembly_task,'handoffs',decision='accept',recipientUserId='production')
 command(assembly_task,'warehouse-requests');r(sched,'/__test__/tick',{});r(proc,'/__test__/tick',{});r(sched,'/__test__/tick',{})
 state=r(proc,'/__test__/state');mirror=next(t for t in state['tasks'] if t['id']==assembly_task)
 assert mirror['completed']=='10.000000' and mirror['handed']=='10.000000',mirror
 checks.append('装配来单无采购小组仍可接收；生产端选组配置、报工交接和入库转接回传')
 report={'ok':True,'checks':checks,'authCalls':len(h.auth_calls),'fixture':{'procurement':proc,'scheduling':sched,'sheet':sheet['id'],'received':receipt['id']}}
 (h.EVIDENCE/'http-integration.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False))
 auth.shutdown()

if __name__=='__main__':
 try:run()
 finally:
  for p in h.processes:p.terminate()
