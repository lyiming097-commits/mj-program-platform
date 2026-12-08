<script setup>
import ProcurementDisabledHint from '../../procurement/ProcurementDisabledHint.vue';
import BusinessDialog from '../../procurement/BusinessDialog.vue';
import {computed,ref,watch,onBeforeUnmount} from 'vue';
import {PlatformDetailDrawer} from '@platform-ui';
import {Factory,X,Layers,Send,CalendarDays} from '@lucide/vue';
import {apiGet,apiPost,apiFetchRaw} from '../../../api.js';
import {downloadAPSTaskSheet} from '../../../data/production-task-sheet-output.js';
import ProcurementFilterControl from '../../procurement/ProcurementFilterControl.vue';
import ProcurementLoadingState from '../../common/ProcurementLoadingState.vue';
import WorkshopTaskDrawer from '../WorkshopTaskDrawer.vue';
import {useProcurementToast} from '../../../composables/useProcurementToast.js';
import APSTaskList from './APSTaskList.vue';
import APSMasterTaskList from './APSMasterTaskList.vue';
import APSMasterTaskDrawer from './APSMasterTaskDrawer.vue';
import APSSheetDrawer from './APSSheetDrawer.vue';
import ReceivedSheetPreparation from './ReceivedSheetPreparation.vue';
const preparation=ref(null),preparationDirty=ref(false),preparationBusy=ref(false);
import APSWorkspaceActions from './APSWorkspaceActions.vue';
import APSGantt from './APSGantt.vue';
import {calendarState,calendarPatch,shiftCalendar} from './calendar-domain.js';
import {useGanttPanels} from './useGanttPanels.js';
import SchedulingIntegrationState from '../../common/SchedulingIntegrationState.vue';
import APSResources from './APSResources.vue';
import APSAllocation from './APSAllocation.vue';
import APSCapacity from './APSCapacity.vue';
import APSPlans from './APSPlans.vue';
import APSExceptions from './APSExceptions.vue';
import {names,descriptions,shops,weekdays,priorities,today,addDays} from './aps-domain.js';
import './aps.css';
import './gantt.css';
const props=defineProps({view:String,search:String,suspended:Boolean,requestLeave:Function});
const emit=defineEmits(['navigate','dirty-change','busy-change']);
const root='/api/production-scheduling/workshops/aps',toast=useProcurementToast();
const params=computed(()=>new URLSearchParams(props.search));
const taskMode=computed(()=>params.value.get('apsTaskMode')==='master'?'master':'sheet');
const master=ref(null),masterLoading=ref(false),masterError=ref('');
const masterRoute=computed(()=>props.view==='tasks'?params.value.get('apsMaster')||'':'');
let masterGeneration=0;
const scopeKey=()=>props.view+':'+(filters.value.planId||'')+(props.view==='tasks'?':'+taskMode.value:'');
const context=ref({resources:[],ledgers:[],legacyConfigurations:[]}),contextError=ref('');
const automaticEnabled=computed(()=>context.value.scheduling?.automaticEnabled===true);
const automaticDisabledReason=computed(()=>context.value.scheduling?.automaticDisabledReason||'自动排程暂时停用，请手动安排日期并保存草案。');
const result=ref({items:[]}),plan=ref(null),loading=ref(false),busy=ref(false),error=ref(''),success=ref('');
const planLoading=ref(false),planError=ref(''),loadedQuery=ref('');
const moveSaving=ref(false),moveError=ref('');
const loadedScope=ref('');
const transferPreview=ref(null),previewBusy=ref(false);
const modal=ref(null),formError=ref(''),formBase=ref(''),detail=ref(null),pendingTask=ref(null);
const sheet=ref(null),sheetError=ref(''),sheetActionError=ref(''),sheetLoading=ref(false);
const sheetExporting=ref(false);
let sheetExportGeneration=0;
const sheetRoute=computed(()=>{
 const id=params.value.get('apsSheet'),kind=params.value.get('apsSheetKind');
 return props.view==='tasks'&&id&&['production','assembly'].includes(kind)?kind+'/'+id:'';
});
const dirty=computed(()=>preparationDirty.value||!!modal.value&&JSON.stringify(modal.value.draft)!==formBase.value);
watch(dirty,v=>emit('dirty-change',v),{flush:'sync'});
watch(()=>busy.value||preparationBusy.value,v=>emit('busy-change',v),{flush:'sync'});
const calendar=computed(()=>calendarState(params.value));
const filters=computed(()=>{const p=params.value,taskParam=key=>['tasks','gantt','capacity'].includes(props.view)?p.get(key)||'':'';const value={workshop:p.get('apsWorkshop')||'',state:p.get('apsState')||'',q:p.get('apsQ')||'',page:Number(p.get('apsPage')||1),riskPage:Number(p.get('apsRiskPage')||1),pageSize:Number(p.get('apsSize')||20),start:p.get('apsStart')||today(),end:p.get('apsEnd')||addDays(p.get('apsStart')||today(),13),planId:p.get('apsPlan')||null,
 scheduleState:taskParam('apsSchedule'),executionState:taskParam('apsExecution'),priority:taskParam('apsPriority'),locked:taskParam('apsLocked'),risk:taskParam('apsRisk'),metric:taskParam('apsMetric'),sort:taskParam('apsSort')||'sequence',group:taskParam('apsGroup')};
 if(['gantt','capacity'].includes(props.view)&&p.get('apsMasterScope'))value.masterTaskId=p.get('apsMasterScope');
 for(const [key,param] of [['dueStart','apsDueStart'],['dueEnd','apsDueEnd'],['focusTaskId','apsFocus']])if(p.get(param)&&(key==='focusTaskId'?props.view==='gantt':props.view==='tasks'))value[key]=p.get(param);
 if(props.view==='gantt')Object.assign(value,{workshop:p.get('apsWorkshop')||'sheet',start:calendar.value.start,end:calendar.value.end});
 return value;});
const taskQueryKey=computed(()=>JSON.stringify([filters.value,props.view==='tasks'?taskMode.value:'']));
const hasResult=computed(()=>loadedScope.value===scopeKey());
const ganttPlanError=computed(()=>{
 if(props.view!=='gantt')return '';
 if(planError.value)return planError.value;
 if(!loading.value&&!planLoading.value&&plan.value&&Object.hasOwn(result.value,'planVersion')&&result.value.planVersion!==plan.value.version)return '方案版本已变化，请刷新甘特排程；当前草案已保留。';
 return '';
});
const searchText=ref(filters.value.q);watch(()=>filters.value.q,v=>searchText.value=v);
const ganttPanels=useGanttPanels({filters,active:computed(()=>props.view==='gantt'),plan,sort:computed(()=>params.value.get('apsPoolSort')||'priority_due')});
const views=computed(()=>({tasks:taskMode.value==='master'?APSMasterTaskList:APSTaskList,gantt:APSGantt,resources:APSResources,allocation:APSAllocation,capacity:APSCapacity,plans:APSPlans,exceptions:APSExceptions}));
let disposed=false;
let generation=0,contextGeneration=0,recordGeneration=0,sheetGeneration=0,searchTimer,pendingCommand;
function route(patch,guard=true){const p=new URLSearchParams(props.search);for(const [key,value] of Object.entries(patch)){if(value===null||value==='')p.delete(key);else p.set(key,String(value));}const go=()=>emit('navigate','/production-scheduling/workshop-scheduling/?'+p);guard&&props.requestLeave?props.requestLeave(go):go();}
function filter(key,value){route({[key]:value,apsFocus:null,apsPage:null,apsRiskPage:null});}
function taskFilter(patch){clearTimeout(searchTimer);route({apsQ:searchText.value,...patch,apsState:null,apsFocus:null,apsPage:null,apsRiskPage:null});}
function page(value){route({apsPage:value.page||1,...(value.pageSize?{apsSize:value.pageSize}:{})});}
function search(value){searchText.value=value;clearTimeout(searchTimer);searchTimer=setTimeout(()=>filter('apsQ',value),300);}
function message(e){return e?.status===404||e?.code==='HTTP_404'?'APS 后端待发布，现有排单仍可使用；请在配套后端更新后重试。':e?.message||'读取失败，请重试。';}
async function loadContext(){const current=++contextGeneration;contextError.value='';try{const next=(await apiGet(root+'/context')).item;if(current===contextGeneration)context.value=next;}catch(e){if(current===contextGeneration)contextError.value=message(e);}}
async function reload({refreshPlan=false}={}){const current=++generation;const view=props.view,query={...filters.value},scope=scopeKey();loading.value=true;error.value='';
 if(loadedScope.value!==scope){result.value={items:[]};if(plan.value?.id!==query.planId)plan.value=null;}
 if(view==='gantt'&&loadedQuery.value!==taskQueryKey.value)result.value={items:[]};
 const read=()=>view==='tasks'?apiPost(root+(taskMode.value==='master'?'/master-tasks/query':'/production-sheets/query'),query):['gantt','capacity','exceptions'].includes(view)?apiPost(root+'/'+(view==='gantt'?'gantt/calendar':view)+'/query',query):view==='resources'?apiGet(root+'/calendars',{start:query.start,end:query.end}):apiGet(root+'/'+(view==='allocation'?'transfers':'plans'),{page:query.page,pageSize:query.pageSize});
 let planRead;
 if(view==='gantt'){
  planLoading.value=!!query.planId;planError.value='';
  planRead=(query.planId?(plan.value?.id===query.planId&&!refreshPlan?Promise.resolve(plan.value):apiGet(root+'/plans/'+query.planId).then(x=>x.item)):Promise.resolve(null)).then(active=>{if(current===generation)plan.value=active;}).catch(e=>{if(current===generation){plan.value=null;planError.value=message(e);}}).finally(()=>{if(current===generation)planLoading.value=false;});
 }
 try{
  const next=view==='gantt'?await read():await Promise.all([query.planId?apiGet(root+'/plans/'+query.planId).then(x=>x.item):null,read()]).then(([active,next])=>{if(current===generation)plan.value=active;return next;});
  if(current!==generation)return;result.value=next;loadedScope.value=scope;loadedQuery.value=taskQueryKey.value;
 }catch(e){if(current===generation){error.value=message(e);if([401,403].includes(e?.status)){result.value={items:[],accessDenied:true};if(view==='gantt')ganttPanels.clear(message(e));loadedScope.value='';plan.value=null;detail.value=null;masterGeneration++;master.value=null;masterLoading.value=false;masterError.value=error.value;sheetGeneration++;sheet.value=null;sheetLoading.value=false;sheetError.value=error.value;}}}finally{if(current===generation)loading.value=false;}
 await planRead;
}
function refreshWorkspace(){ganttPanels.refresh();void loadContext();void reload({refreshPlan:true});}
watch(()=>[props.view,taskQueryKey.value],()=>{recordGeneration++;detail.value=null;moveError.value='';void reload();},{immediate:true});void loadContext();
async function send(path,data,failure=modal.value?formError:error){if(busy.value)return null;busy.value=true;failure.value='';try{const key=JSON.stringify([path,data]);if(pendingCommand?.key!==key)pendingCommand={key,id:crypto.randomUUID()};const saved=(await apiPost(root+'/'+path,{operationId:pendingCommand.id,...data})).item;pendingCommand=null;return saved;}catch(e){const extra=e?.detail||e?.data?.detail;failure.value=message(e)+(extra?.errors?.length?'：'+extra.errors.join('；'):'');throw e;}finally{busy.value=false;}}
function close(){if(busy.value)return;const go=()=>{modal.value=null;formError.value='';pendingTask.value=null;};props.requestLeave?props.requestLeave(go):go();}
async function loadMaster(){
 const serial=++masterGeneration,key=masterRoute.value;
 if(!key){master.value=null;masterLoading.value=false;masterError.value='';return;}
 masterLoading.value=true;masterError.value='';
 try{const item=(await apiGet(root+'/master-tasks/'+key,{planId:filters.value.planId||'',page:params.value.get('apsMasterPage')||1,pageSize:params.value.get('apsMasterSize')||20})).item;if(serial===masterGeneration)master.value=item;}
 catch(e){if(serial===masterGeneration){master.value=null;masterError.value=message(e);}}
 finally{if(serial===masterGeneration)masterLoading.value=false;}
}
const masterQueryKey=computed(()=>JSON.stringify([masterRoute.value,params.value.get('apsMasterPage'),params.value.get('apsMasterSize'),filters.value.planId]));
watch(masterQueryKey,()=>{if(master.value?.id!==masterRoute.value)master.value=null;void loadMaster();},{immediate:true});
watch(result,()=>{if(masterRoute.value)void loadMaster();});
function masterPage(value){route({apsMasterPage:value.page||1,apsMasterSize:value.pageSize||params.value.get('apsMasterSize')||20});}
async function loadSheet(){
 const serial=++sheetGeneration, key=sheetRoute.value;
 sheetError.value='';
 if(!key){sheet.value=null;sheetLoading.value=false;return;}
 sheetLoading.value=true;
 try{
  const next=(await apiGet(root+'/production-sheets/'+key,{planId:filters.value.planId||''})).item;
  if(serial===sheetGeneration)sheet.value=next;
 }catch(e){
  if(serial!==sheetGeneration)return;
  sheet.value=null;
  sheetError.value=e?.status===404&&hasResult.value?'任务单不存在或已无法查看。':message(e);
 }finally{if(serial===sheetGeneration)sheetLoading.value=false;}
}
watch(sheetRoute,()=>{
 sheetExportGeneration++;
 sheet.value=null;
 sheetActionError.value='';
 void loadSheet();
},{immediate:true});
watch(result,()=>{if(sheetRoute.value&&hasResult.value)void loadSheet();});
function closeSheet(){
 if(!busy.value)route({apsSheet:null,apsSheetKind:null});
}
function open(kind,title,draft,row){transferPreview.value=null;modal.value={kind,title,draft,row,view:props.view,planId:plan.value?.id||null};formBase.value=JSON.stringify(draft);formError.value='';}
function discard(){modal.value=null;formError.value='';detail.value=null;pendingTask.value=null;preparation.value=null;preparationDirty.value=false;}defineExpose({discard});
watch(()=>props.view,view=>{if(view!=='gantt')pendingTask.value=null;});
function newPlan(task=null){
 const {start,end}=filters.value;
 open('plan','新建排程方案',{name:'排程方案 '+today(),start:task?.start<start?task.start:start,end:task?.end>end?task.end:end},task);
}
function taskEditError(task){
 if(planLoading.value||ganttPlanError.value||plan.value&&plan.value.status!=='draft')return ganttPlanError.value||'请先选择或新建可编辑草案。';
 return task.canSchedule?'':task.scheduleBlockedReason||'此任务暂不能调整排程。';
}
function taskDraft(task,dates={}){
 const old=plan.value?.items.find(x=>x.taskId===task.id);
 return {start:old?.start||task.start||filters.value.start,end:old?.end||task.end||filters.value.start,priority:old?.priority??task.priority??0,locked:old?.locked??task.locked??false,...dates};
}
function saveTaskDraft(task,draft,failure){
 const {id,version,name,start,end,items}=plan.value;
 const entries=items.filter(x=>x.taskId!==task.id).map(({taskId,start,end,priority,locked})=>({taskId,start,end,priority,locked}));
 entries.push({taskId:task.id,...draft});
 return send('plans/'+id,{expectedVersion:version,name,start,end,items:entries},failure);
}
function taskForm(task,justCreated=false){
 if(props.view!=='gantt')return;
 const blocked=justCreated?'':taskEditError(task);
 if(blocked){moveError.value=blocked;return;}
 if(!plan.value||plan.value.status!=='draft'){pendingTask.value=task;newPlan();return;}
 const old=plan.value.items.find(x=>x.taskId===task.id);
 open('schedule',old?'调整排程草案':'加入排程草案',taskDraft(task),task);
}
async function moveTask(task){
 if(props.view!=='gantt'||props.suspended||modal.value||!hasResult.value||loading.value||error.value)return;
 moveError.value=taskEditError(task);
 if(moveError.value)return;
 if(!plan.value){newPlan(task);return;}

 const sourceScope=scopeKey();
 moveSaving.value=true;
 try{
  const saved=await saveTaskDraft(task,taskDraft(task,{start:task.start,end:task.end}),moveError);
  if(saved&&!disposed&&sourceScope===scopeKey()){
   plan.value=saved;
   await reload();
  }
 }catch(e){
  if(disposed||sourceScope!==scopeKey())return;
  if(e.status===409)moveError.value+='。请刷新甘特排程后重试。';
  if([401,403].includes(e.status))await reload({refreshPlan:true});
 }finally{moveSaving.value=false;}
}
async function action(kind,row){if(busy.value)return;try{
 if(['auto','reschedule'].includes(kind)&&!automaticEnabled.value){error.value=automaticDisabledReason.value;return;}
 if(props.view==='gantt'&&['auto','publish'].includes(kind)&&(planLoading.value||ganttPlanError.value)){error.value=ganttPlanError.value||'正在读取方案，请稍候。';return;}
 if(kind==='refresh'){moveError.value='';refreshWorkspace();return;}
 if(kind==='retry-timeline')return reload({refreshPlan:true});
 if(kind==='retry-pool')return ganttPanels.loadPool(ganttPanels.pool.value.page>0);
 if(kind==='more-pool')return ganttPanels.loadPool(true);
 if(kind==='retry-capacity')return ganttPanels.loadCapacity();
 if(kind==='pool-sort')return route({apsPoolSort:row});
 if(kind==='gantt-filter')return taskFilter(row);
 if(kind==='window')return route(calendarPatch('custom',row.start,row));
 if(kind==='calendar-view')return route(calendarPatch(row,calendar.value.anchor));
 if(kind==='shift-window'||kind==='today')return route(shiftCalendar(calendar.value,kind==='today'?0:row));
 if(kind==='task-filter')return Object.keys(row).every(k=>k==='apsColumns')?route(row):taskFilter(row);
 if(kind==='task-search')return search(row);
 if(kind==='prepare-received') {preparation.value={...row,kind:sheet.value.kind};return;}
 if(kind==='task-mode')return route({apsTaskMode:row,apsPage:null,apsMaster:null,apsMasterPage:null,apsSheet:null,apsSheetKind:null,...(filters.value.risk==='source'?{apsRisk:null}:{})});
 if(kind==='master-gantt')return route({apsView:'gantt',apsMaster:null,apsMasterScope:row.id,apsQ:null,apsPage:null,...(filters.value.risk==='source'?{apsRisk:null}:{})});
 if(kind==='master-detail')return route({apsMaster:row.id,apsMasterPage:null});
 if(kind==='sheet-detail')return route({apsSheet:row.id,apsSheetKind:row.kind});
 if(kind==='sheet-export'){
  if(!sheet.value||sheetLoading.value||sheetError.value)return;
  const exported=sheet.value,key=sheetRoute.value,serial=sheetExportGeneration;
  const isCurrent=()=>serial===sheetExportGeneration&&key===sheetRoute.value&&sheet.value?.id===exported.id&&!sheetError.value;
  sheetActionError.value='';sheetExporting.value=true;busy.value=true;
  try{await downloadAPSTaskSheet(exported,{isCurrent});}
  catch(e){if(isCurrent())sheetActionError.value=[404,405].includes(e?.status)||e?.code==='HTTP_404'?'导出接口尚未就绪或任务单已无法查看，请在配套后端更新后重试。':e.message||'导出失败，请重试。';}
  finally{sheetExporting.value=false;busy.value=false;}
  return;
 }
 if(kind==='navigate-view')return route({apsView:row,apsPage:null,apsRiskPage:null});
 if(kind==='risk-page')return route({apsRiskPage:row.page});
 if(kind==='new-plan')return newPlan();
 if(kind==='detail'||kind==='risk-detail'){const id=kind==='detail'?row.id:row.taskId;const serial=++recordGeneration;const task=(await apiGet('/api/production-scheduling/workshops/tasks/'+id)).item;if(serial===recordGeneration)detail.value=task;return;}
 if(kind==='locate')return route({apsView:'gantt',apsMaster:null,apsSheet:null,apsSheetKind:null,...calendarPatch('week',row.start||calendar.value.anchor),apsWorkshop:row.workshop,apsQ:null,apsFocus:row.id,apsState:null,apsSchedule:null,apsExecution:null,apsPriority:null,apsLocked:null,apsRisk:null,apsMetric:null,apsDueStart:null,apsDueEnd:null,apsPage:null});
 if(kind==='capacity-locate')return route({apsView:'gantt',...calendarPatch('week',row.date),apsWorkshop:row.workshop,apsPage:null});
 if(kind==='schedule')return taskForm(row);
 if(kind==='move')return moveTask(row);
 if(kind==='resource')return open(kind,'共享车间基础产能',{staff:row.staff,dailyHours:row.dailyHours,weekdays:[...row.weekdays],confirmed:row.confirmed},row);
 if(kind==='calendar')return open(kind,'调整指定日期产能',{date:filters.value.start,staff:row.staff,dailyHours:row.dailyHours,reason:'',remove:false},row);
 if(kind==='transfer')return open(kind,row?'修改／撤销借调':'新增借调',{sourceId:row?.sourceId||context.value.resources[0]?.id,targetId:row?.targetId||context.value.resources[1]?.id,start:row?.start||filters.value.start,end:row?.end||filters.value.start,staff:row?.staff||1,dailyHours:row?.dailyHours||'4',reason:row?.reason||'',cancelled:row?.cancelled||false},row);
 if(kind==='exception')return open(kind,row?'处理生产异常':'登记生产异常',{title:row?.title||'',kind:row?.kind||'production',ownerUserId:row?.ownerUserId||'',taskId:row?.taskId||null,resourceId:row?.resourceId||null,status:row?.status||'open',note:''},row);
 if(kind==='select-plan')return route({apsPlan:row.id});
 if(kind==='auto'){if(!plan.value||plan.value.status!=='draft')return newPlan();const updated=await send('plans/'+plan.value.id+'/'+kind,{expectedVersion:plan.value.version});if(updated){plan.value=updated;await reload();success.value='自动排程已保存至草案；跳过 '+(updated.skipped?.length||0)+' 条任务。';}return;}
 if(kind==='publish'){if(!plan.value||plan.value.status!=='draft')return newPlan();return open('publish','确认发布排程方案',{reason:''},plan.value);}
 if(kind==='reschedule'){if(!plan.value||plan.value.status!=='draft'){error.value='请先选择或新建草案。';return;}return open('reschedule','确认重新排程',{confirm:false},row);}
}catch(e){if(sheetRoute.value)sheetActionError.value=message(e);else error.value=message(e);}}
async function submit(){if(!modal.value||busy.value)return;const {kind,draft:d,row}=modal.value;const sourceScope=scopeKey();
 if(kind==='schedule'&&(props.view!=='gantt'||modal.value.view!=='gantt'||plan.value?.status!=='draft'||modal.value.planId!==plan.value?.id)){formError.value='请在甘特排程中加入或调整任务。';return;}
 if(kind==='reschedule'&&!automaticEnabled.value){formError.value=automaticDisabledReason.value;return;}
 try{let saved;
 if(kind==='plan')saved=await send('plans',{...d,items:row?[{taskId:row.id,...taskDraft(row,{start:row.start,end:row.end})}]:[]});
 if(kind==='resource')saved=await send('resources/'+row.id,{...d,expectedVersion:row.version});
 if(kind==='calendar')saved=await send('calendars',{...d,resourceId:row.id,expectedVersion:row.version});
 if(kind==='transfer')saved=await send('transfers'+(row?'/'+row.id:''),{...d,...(row?{expectedVersion:row.version}:{})});
 if(kind==='exception')saved=await send('exceptions'+(row?'/'+row.id:''),{...d,...(row?{expectedVersion:row.version}:{})});
 if(kind==='schedule')saved=await saveTaskDraft(row,d);
 if(kind==='publish')saved=await send('plans/'+row.id+'/publish',{expectedVersion:row.version,reason:d.reason});
 if(kind==='reschedule')saved=await send('plans/'+plan.value.id+'/auto',{expectedVersion:plan.value.version,taskIds:[row.id],replace:true});
 if(!saved||disposed||sourceScope!==scopeKey())return;modal.value=null;formError.value='';toast.success(kind==='publish'?'排程方案已发布':'已保存');
 if(['plan','schedule','reschedule'].includes(kind)){plan.value=saved;if(filters.value.planId!==saved.id)route({apsPlan:saved.id},false);else await reload();}
 else {if(kind==='publish'&&props.view==='gantt')plan.value=saved;await Promise.all([loadContext(),reload()]);}
 if(kind==='plan'&&pendingTask.value){const next=pendingTask.value;pendingTask.value=null;taskForm(next,true);}
}catch{/* The draft and visible error are retained. */}}
async function previewTransfer(){if(!modal.value||previewBusy.value)return;previewBusy.value=true;formError.value='';try{transferPreview.value=(await apiPost(root+'/transfers/preview',{...modal.value.draft,transferId:modal.value.row?.id||null})).item;}catch(e){formError.value=message(e);}finally{previewBusy.value=false;}}
watch(()=>JSON.stringify(modal.value?.draft),()=>transferPreview.value=null);
async function peopleOptions({query=''}={}){const r=await apiGet('/api/production-scheduling/access/people');return (r.employees||[]).filter(x=>(x.name||'').includes(query)||String(x.userId).includes(query)).map(x=>({value:String(x.userId),label:x.name||String(x.userId)}));}
async function detailAction(kind,file){if(kind!=='attachment')return;try{const r=await apiFetchRaw('/api/production-scheduling/attachments/'+file.id);const url=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=url;a.download=file.filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),10000);}catch(e){toast.error(message(e));}}
function legacy(){if(!detail.value)return;route({apsView:null,apsSheet:null,apsSheetKind:null,workshop:detail.value.workshopCode,record:detail.value.id});}
onBeforeUnmount(()=>{disposed=true;pendingTask.value=null;generation++;contextGeneration++;recordGeneration++;sheetGeneration++;sheetExportGeneration++;masterGeneration++;clearTimeout(searchTimer);emit('dirty-change',false);emit('busy-change',false);});
</script>
<template>
 <section class="aps-workspace" :class="{'aps-task-workspace':view==='tasks'}" :aria-label="names[view]">
  <h1 class="pm-sr-only">{{names[view]}}</h1>
  <p class="pm-sr-only">{{descriptions[view]}}</p>

  <form v-if="['resources','capacity','exceptions'].includes(view)" class="aps-filters aps-panel" aria-label="APS视图筛选" @submit.prevent="filter('apsQ',searchText)">
   <label v-if="['tasks','gantt','capacity','exceptions'].includes(view)">车间<ProcurementFilterControl :model-value="filters.workshop" :options="Object.entries(shops).map(([value,label])=>({value,label}))" aria-label="APS车间" placeholder="全部车间" @update:model-value="filter('apsWorkshop',$event)"/></label>
   <label v-if="['tasks','gantt','capacity','exceptions'].includes(view)">生产状态<ProcurementFilterControl :model-value="filters.state" :options="[{value:'unscheduled',label:'未完整排程'},{value:'scheduled',label:'已排程'},{value:'running',label:'生产中'},{value:'done',label:'已完成'}]" aria-label="APS生产状态" placeholder="全部状态" @update:model-value="filter('apsState',$event)"/></label>
   <label v-if="['tasks','gantt','exceptions'].includes(view)" class="aps-search-filter">搜索<ProcurementFilterControl inline type="search" :model-value="searchText" aria-label="APS任务搜索" placeholder="任务、订单、编码" @update:model-value="search"/></label>
   <label v-if="['gantt','resources','capacity','exceptions'].includes(view)">开始<ProcurementFilterControl type="date" :model-value="filters.start" :clearable="false" aria-label="APS开始日期" @update:model-value="filter('apsStart',$event)"/></label>
   <label v-if="['gantt','resources','capacity','exceptions'].includes(view)">结束<ProcurementFilterControl type="date" :model-value="filters.end" :clearable="false" aria-label="APS结束日期" @update:model-value="filter('apsEnd',$event)"/></label>
   <APSWorkspaceActions :view="view" :loading="loading" :busy="busy" @refresh="reload();loadContext()" @new-plan="newPlan"/>
  </form>
  <APSWorkspaceActions v-if="['plans','allocation'].includes(view)&&(!hasResult||error)" :view="view" :loading="loading" :busy="busy" @refresh="reload();loadContext()" @new-plan="newPlan"/>
  <p v-if="['gantt','capacity'].includes(view)&&filters.masterTaskId" class="aps-caption">当前查看总任务的关联执行任务；共享总产能占用包含全部任务。 <button class="pm-link" type="button" @click="route({apsMasterScope:null,apsPage:null})">清除总任务范围</button></p>
  <p v-if="contextError" class="pm-inline-warning" role="alert">{{contextError}} <button class="pm-link" @click="loadContext">重试基础配置</button></p>
  <div v-if="plan&&view!=='gantt'" class="aps-plan-bar"><Layers :size="18"/><div class="aps-plan-identity"><strong>{{plan.name}}</strong><small v-if="success" role="status">{{success}}</small><small v-else>{{plan.items.length}} 条任务 · 调整先保存草案，发布后生效</small></div><span class="aps-tag" :class="plan.status==='draft'?'aps-tag-amber':'aps-tag-green'">{{plan.status==='draft'?'草案':'已发布'}}</span><div class="aps-actions"><template v-if="plan.status==='draft'"><ProcurementDisabledHint v-if="automaticEnabled" :disabled="busy" reason="正在读取或提交数据，请稍候再操作。"><button class="pm-button pm-small" :disabled="busy" @click="action('auto')"><CalendarDays :size="14"/>自动补排</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy" reason="正在读取或提交数据，请稍候再操作。"><button class="pm-button pm-small pm-primary" :disabled="busy" @click="action('publish')"><Send :size="14"/>发布方案</button></ProcurementDisabledHint></template><button class="pm-link" @click="route({apsPlan:null})">查看生效计划</button></div></div>
  <p v-if="success&&!plan" role="status" class="aps-caption">{{success}}</p>
  <p v-if="ganttPlanError" role="alert" class="pm-inline-warning">{{ganttPlanError}} <button class="pm-link" @click="reload({refreshPlan:true})">重试方案</button></p>
  <p v-if="error&&view!=='gantt'" role="alert" class="pm-inline-warning">{{error}} <button class="pm-link" @click="reload">重试</button></p>
  <ProcurementLoadingState v-if="loading&&!hasResult&&view!=='gantt'" class="aps-loading" :label="'正在加载'+names[view]+'…'" :request-key="taskQueryKey"/>
  <component v-else-if="['gantt','tasks'].includes(view)||hasResult&&!error" :is="views[view]" :context="context" :result="result" :plan="plan" :loading="loading" :stale="!!error" :busy="busy" :filters="filters" :search-text="searchText" :columns="params.get('apsColumns')" :query-key="taskQueryKey" :calendar="calendar" :error="error" :plan-loading="planLoading" :edit-blocked="ganttPlanError" v-bind="view==='gantt'?{moveSaving,moveError}:{}" :pool="ganttPanels.pool.value" :pool-loading="ganttPanels.poolLoading.value" :pool-error="ganttPanels.poolError.value" :pool-sort="params.get('apsPoolSort')||'priority_due'" :capacity="ganttPanels.capacity.value" :capacity-loading="ganttPanels.capacityLoading.value" :capacity-error="ganttPanels.capacityError.value" :suspended="suspended||!!modal||!!detail" @page="page" @action="action">
   <template #context><SchedulingIntegrationState/></template>
   <template #task-mode><div v-if="view==='tasks'" class="aps-task-modes" role="group" aria-label="任务查看方式"><button type="button" :aria-pressed="taskMode==='sheet'" :disabled="busy" @click="action('task-mode','sheet')">任务单</button><button type="button" :aria-pressed="taskMode==='master'" :disabled="busy" @click="action('task-mode','master')">总任务</button></div></template>
   <template v-if="view!=='tasks'" #actions><APSWorkspaceActions :view="view" :loading="loading" :busy="busy" @refresh="reload();loadContext()" @new-plan="newPlan"/></template>
  </component>
  <ReceivedSheetPreparation v-if="preparation" :line="preparation" :suspended="suspended" :request-leave="requestLeave" @close="preparation=null;preparationDirty=false" @saved="preparation=null;preparationDirty=false;loadSheet();reload()" @dirty-change="preparationDirty=$event" @busy-change="preparationBusy=$event"/>
  <APSMasterTaskDrawer :open="!!masterRoute" :item="master" :loading="masterLoading" :error="masterError" :busy="busy" :suspended="suspended||!!sheetRoute||!!modal||!!detail||!!preparation" @close="!busy&&route({apsMaster:null,apsMasterPage:null})" @retry="loadMaster" @action="action" @page="masterPage"/>
  <APSSheetDrawer :open="!!sheetRoute" :sheet="sheet" :loading="sheetLoading" :error="sheetError" :action-error="sheetActionError" :busy="busy" :exporting="sheetExporting" :suspended="suspended||!!modal||!!detail||!!preparation" @close="closeSheet" @retry="loadSheet" @action="action"/>
  <BusinessDialog :open="modal?.kind==='plan'" title="新建排程方案" panel-class="aps-plan-dialog" :busy="busy" :suspended="suspended" @close="close">
   <form v-if="modal?.kind==='plan'" id="aps-record-form" class="pm-dialog-form" :aria-describedby="formError?'aps-form-error':undefined" @submit.prevent="submit">
    <div class="pm-dialog-body aps-form-body"><fieldset :disabled="busy"><legend class="pm-sr-only">草案信息</legend>
     <label class="aps-form-wide"><span>方案名称</span><input v-model="modal.draft.name" required maxlength="200"/></label>
     <label><span>方案开始</span><input v-model="modal.draft.start" type="date" required/></label><label><span>方案结束</span><input v-model="modal.draft.end" type="date" :min="modal.draft.start" required/></label>
     <p v-if="modal.row" class="aps-form-wide aps-plan-hint">保存方案时将安排 {{modal.row.name}}，计划日期 {{modal.row.start}} 至 {{modal.row.end}}。</p>
     <p v-else class="aps-form-wide aps-plan-hint">方案统一管理生产任务，请在甘特排程逐任务加入并安排日期。</p>
    </fieldset></div>
    <p v-if="formError" id="aps-form-error" class="aps-form-error" role="alert">{{formError}}</p>
    <footer class="pm-dialog-footer"><button class="pm-button" type="button" :disabled="busy" @click="close">取消</button><button class="pm-button pm-primary" type="submit" :disabled="busy">{{busy?'正在提交…':'保存'}}</button></footer>
   </form>
  </BusinessDialog>
  <PlatformDetailDrawer :open="!!modal&&modal.kind!=='plan'" labelled-by="aps-form-title" :suspended="suspended||busy" @close="close">
   <template v-if="modal&&modal.kind!=='plan'"><header class="pm-drawer-header"><span class="pm-drawer-icon"><Factory :size="21"/></span><div><h2 id="aps-form-title">{{modal.title}}</h2><p>{{modal.row?.name||modal.row?.title||'车间联合排程'}}</p></div><ProcurementDisabledHint :disabled="busy" reason="正在读取或提交数据，请稍候再操作。"><button class="pm-icon-button" type="button" aria-label="关闭APS表单" :disabled="busy" @click="close"><X :size="19"/></button></ProcurementDisabledHint></header>
   <form id="aps-record-form" class="pm-drawer-body aps-form-body" :aria-describedby="formError?'aps-form-error':undefined" @submit.prevent="submit"><ProcurementDisabledHint :disabled="busy" region reason="正在提交，请稍候再编辑。"><fieldset :disabled="busy"><legend>填写信息</legend>
    <template v-if="modal.kind==='resource'">
     <label>基础人数<input v-model="modal.draft.staff" type="number" min="0" max="100000" required/></label>
     <label>每日工时<input v-model="modal.draft.dailyHours" type="number" min="0" max="24" step="0.000001" required/></label>
     <div class="aps-form-wide"><span>工作日</span><div class="aps-actions"><label v-for="(day,i) in weekdays" :key="i"><input type="checkbox" :value="i" v-model="modal.draft.weekdays"/>{{day}}</label></div></div>
     <label class="aps-form-wide"><input type="checkbox" v-model="modal.draft.confirmed"/>已核对实际人数、每日工时和工作日历</label>
    </template>
    <template v-if="modal.kind==='calendar'">
     <label>调整日期<input v-model="modal.draft.date" type="date" required/></label>
     <label>当日人数<input v-model="modal.draft.staff" type="number" min="0" required/></label>
     <label>当日工时<input v-model="modal.draft.dailyHours" type="number" min="0" max="24" step="0.000001" required/></label>
     <label><input type="checkbox" v-model="modal.draft.remove"/>移除当日覆盖，恢复基础日历</label>
     <label class="aps-form-wide">调整原因<textarea v-model="modal.draft.reason" required maxlength="2000"/></label>
    </template>
    <template v-if="modal.kind==='transfer'">
     <label>调出车间<ProcurementFilterControl type="search-select" v-model="modal.draft.sourceId" :options="context.resources.map(r=>({value:r.id,label:r.name}))" :clearable="false" aria-label="调出车间"/></label>
     <label>调入车间<ProcurementFilterControl type="search-select" v-model="modal.draft.targetId" :options="context.resources.map(r=>({value:r.id,label:r.name}))" :clearable="false" aria-label="调入车间"/></label>
     <label>借调开始<input v-model="modal.draft.start" type="date" required/></label><label>借调结束<input v-model="modal.draft.end" type="date" :min="modal.draft.start" required/></label>
     <label>借调人数<input v-model="modal.draft.staff" type="number" min="1" required/></label><label>每日借调工时<input v-model="modal.draft.dailyHours" type="number" min="0.000001" max="24" step="0.000001" required/></label>
     <p class="aps-form-wide">影响预览：每天从调出车间减少 {{Number(modal.draft.staff)*Number(modal.draft.dailyHours)}} 人时，调入车间增加相同人时。</p>
     <div class="aps-form-wide"><ProcurementDisabledHint :disabled="previewBusy" reason="正在读取或提交数据，请稍候再操作。"><button type="button" class="pm-button" :disabled="previewBusy" @click="previewTransfer">{{previewBusy?'正在计算…':'预览产能影响'}}</button></ProcurementDisabledHint><section v-if="transferPreview" aria-label="借调影响预览"><p v-if="transferPreview.error" role="alert">{{transferPreview.error}}</p><p v-else>人数及工时校验通过；保存时将再次核对。</p><table class="aps-table"><thead><tr><th>日期／车间</th><th>借调前可用</th><th>借调后可用</th><th>任务占用</th></tr></thead><tbody><tr v-for="day in transferPreview.items" :key="day.date+day.workshop" :class="{'aps-overload':day.overloaded}"><td>{{day.date}} {{shops[day.workshop]}}</td><td>{{day.before}}</td><td>{{day.after}}</td><td>{{day.used}}{{day.overloaded?' · 超载':''}}</td></tr></tbody></table></section></div>
     <label class="aps-form-wide">借调／撤销原因<textarea v-model="modal.draft.reason" required maxlength="2000"/></label>
     <label v-if="modal.row" class="aps-form-wide"><input type="checkbox" v-model="modal.draft.cancelled"/>撤销此借调</label>
    </template>
    <template v-if="modal.kind==='schedule'">
     <p class="aps-form-wide">保存到草案：{{plan?.name}}。起止日期须在方案范围内。</p>
     <p class="aps-form-wide">原日期：{{modal.row.start||'未排'}} 至 {{modal.row.end||'未排'}}<br/>新日期：{{modal.draft.start||'未排'}} 至 {{modal.draft.end||'未排'}}</p>
     <label>计划开始<input v-model="modal.draft.start" type="date" :min="plan?.start" :max="plan?.end" required/></label>
     <label>计划结束<input v-model="modal.draft.end" type="date" :min="modal.draft.start" :max="plan?.end" required/></label>
     <label>优先级<ProcurementFilterControl v-model="modal.draft.priority" :options="priorities" :clearable="false" aria-label="排程优先级"/></label>
     <label><input type="checkbox" v-model="modal.draft.locked"/>发布后锁定此任务</label>
    </template>
    <template v-if="modal.kind==='publish'">
     <p class="aps-form-wide">发布将一次性更新方案中的任务日期，并保留发布记录。系统会核对任务和数据版本。</p>
     <label class="aps-form-wide">发布说明（选填）<textarea v-model="modal.draft.reason" maxlength="2000" placeholder="可填写本次排程调整说明"/></label>
    </template>
    <template v-if="modal.kind==='reschedule'">
     <p class="aps-form-wide">仅重新安排当前任务，其他任务继续占用原产能。新结果保存到草案，发布前可比较。</p>
     <label class="aps-form-wide"><input type="checkbox" v-model="modal.draft.confirm" required/>确认重新安排此任务</label>
    </template>
    <template v-if="modal.kind==='exception'">
     <label class="aps-form-wide">异常标题<input v-model="modal.draft.title" maxlength="200" required/></label>
     <label>异常类型<ProcurementFilterControl v-model="modal.draft.kind" :options="[{value:'production',label:'生产反馈'},{value:'material',label:'材料'},{value:'delivery',label:'交期'},{value:'capacity',label:'产能'},{value:'quality',label:'质量'},{value:'staff',label:'人员'}]" aria-label="异常类型" :clearable="false"/></label>
     <label>负责人<ProcurementFilterControl type="search-select" v-model="modal.draft.ownerUserId" :fetch-options="peopleOptions" :selected-label="modal.row?.ownerName||''" aria-label="异常负责人"/></label>
     <label>处理状态<ProcurementFilterControl v-model="modal.draft.status" :options="[{value:'open',label:'待处理'},{value:'processing',label:'处理中'},{value:'closed',label:'已关闭'}]" aria-label="异常状态" :clearable="false"/></label>
     <label>关联车间<ProcurementFilterControl v-model="modal.draft.resourceId" :options="context.resources.map(x=>({value:x.id,label:x.name}))" aria-label="异常车间"/></label>
     <label class="aps-form-wide">处理说明／关闭原因<textarea v-model="modal.draft.note" required maxlength="2000"/></label>
     <ul class="aps-form-wide"><li v-for="(note,i) in modal.row?.notes||[]" :key="i">{{note.at}} · {{note.userId}}：{{note.note}}</li></ul>
    </template>
   </fieldset></ProcurementDisabledHint></form>
   <p v-if="formError" id="aps-form-error" class="aps-form-error" role="alert">{{formError}}</p>
   <footer class="pm-drawer-footer"><ProcurementDisabledHint :disabled="busy" reason="正在读取或提交数据，请稍候再操作。"><button class="pm-button" :disabled="busy" @click="close">取消</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy" reason="正在读取或提交数据，请稍候再操作。"><button class="pm-button pm-primary" type="submit" form="aps-record-form" :disabled="busy">{{busy?'正在提交…':modal.kind==='publish'?'确认发布':'保存'}}</button></ProcurementDisabledHint></footer>
   </template>
  </PlatformDetailDrawer>
  <WorkshopTaskDrawer v-if="detail" :task="detail" :can-execute="false" :busy="busy" :suspended="suspended" @close="detail=null" @action="detailAction"><template #feedback><button class="pm-button aps-detail-link" @click="legacy">前往车间排单办理</button></template></WorkshopTaskDrawer>
 </section>
</template>
