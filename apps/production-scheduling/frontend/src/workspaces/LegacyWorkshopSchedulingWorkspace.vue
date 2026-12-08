<script setup>
import SchedulingIntegrationState from '../components/common/SchedulingIntegrationState.vue';
import { requireOperationLedger, singleLedger } from '../domain/operation-ledger.js';
import ProcurementFilterControl from '../components/procurement/ProcurementFilterControl.vue';
import { createValidationGate } from '../validation/validation-gate.js';
const validation = createValidationGate();
import { serverFieldErrors } from '../domain/form-validation.js';
import ProcurementDisabledHint from '../components/procurement/ProcurementDisabledHint.vue';
import {computed,onBeforeUnmount,ref,watch} from 'vue';
import {useProcurementBusiness} from '../composables/procurement-business.js';
import {useWorkshopBoard} from '../composables/useWorkshopBoard.js';
import {useProcurementToast} from '../composables/useProcurementToast.js';
import {commandId,workshopLabels} from '../data/workshop-gateway.js';
import {workshopForm,workshopInput} from '../data/workshop-forms.js';
import {printAssembly,exportAssembly} from '../data/assembly-task-sheet-output.js';
import {scopeOrder,scopeText,timeRange} from '../data/workshop-presentation.js';
import {apiFetchRaw} from '../api.js';
import WorkshopOrderTree from '../components/workshops/WorkshopOrderTree.vue';
import WorkshopPlanDialog from '../components/workshops/WorkshopPlanDialog.vue';
import WorkshopTaskDrawer from '../components/workshops/WorkshopTaskDrawer.vue';
import WorkshopCommandDialog from '../components/workshops/WorkshopCommandDialog.vue';
import AssemblySheets from '../components/workshops/AssemblySheets.vue';
import ProductionTaskSheets from '../components/workshops/ProductionTaskSheets.vue';
import ProcurementLoadingState from '../components/common/ProcurementLoadingState.vue';

import '../styles/workshops.css';
import '../styles/workshop-board.css';
import '../styles/production-task-sheets.css';
const props=defineProps({page:String,search:String,suspended:Boolean,requestLeave:Function});
const emit=defineEmits(['navigate','dirty-change','busy-change']);
const business=useProcurementBusiness(),{state}=business,feedback=useProcurementToast();
const params=computed(()=>new URLSearchParams(props.search));
const ledger=computed(()=>state.value.context.account);
const {gateway,board,configuration,configurations,workshop,detail,people,loading,busy,reload,send,error}=useWorkshopBoard(ledger,params);
const roles=computed(()=>state.value.server.access.roles);
const canManage=computed(()=>roles.value.some(x=>['admin','supervisor','purchaser'].includes(x)));
const canExecute=computed(()=>roles.value.some(x=>['admin','supervisor','purchaser'].includes(x)));
const canIssue=computed(()=>roles.value.some(x=>['admin','supervisor','purchaser'].includes(x)));
const canAssembly=computed(()=>roles.value.some(x=>['admin','supervisor','purchaser'].includes(x)));
const groups=computed(()=>configurations.value.find(x=>x.code==='assembly'&&x.ledgerId===form.value?.ledgerId)?.resources||[]);
const operationTargets=computed(()=>targets.value.filter(row=>row.ledgerId===form.value?.ledgerId));
function configFor(ledgerId,code=workshop.value){return configurations.value.find(row=>row.code===code&&row.ledgerId===ledgerId);}
const scope=computed(()=>workshop.value==='sheet'&&params.value.get('scope')==='current_done'?'current_running':params.value.get('scope')||'current_pending');
const orders=computed(()=>board.value.items||[]);
const sheetOrder=computed(()=>params.value.get('axisOrder')||(params.value.has('node')?orders.value[0]?.id:undefined));
const counts=computed(()=>board.value.counts?.[workshop.value]);
const planRefresh=ref(0);
const form=ref(null),formError=ref(''),formFields=ref({}),formDirty=ref(false),planDirty=ref(false),planBusy=ref(false),sheets=ref([]),targets=ref([]),extrasLoading=ref(false),assemblyOutputBusy=ref(false);
const selectedSheet=computed(()=>sheets.value.find(x=>x.id===params.value.get('sheet'))||null);
const assemblyOrder=computed(()=>{
 const id=params.value.get('assemblyOrder');if(!id)return null;
 const row=orders.value.find(x=>x.id===id),product=targets.value.find(x=>x.taskId===id),sheet=sheets.value.find(x=>x.taskId===id);
 return row||{id,ledgerId:product?.ledgerId||sheet?.ledgerId,number:product?.orderNumber||sheet?.orderNumber||'装配订单',name:product?.orderName||sheet?.contractName||''};
});
const assemblyOrderSheets=computed(()=>sheets.value.filter(x=>x.taskId===assemblyOrder.value?.id));
const productionSheets=ref(null),productionDirty=ref(false),productionBusy=ref(false),attachmentBusy=ref(false);
const searchText=ref(params.value.get('q')||''),personText=ref(params.value.get('person')||''),rangeMode=ref(params.value.get('rangeMode')||'year'),rangeValue=ref(params.value.get('rangeValue')||'');
const boardWorkshopLabels=computed(()=>desktop.value?workshopLabels:Object.fromEntries(Object.entries(workshopLabels).filter(([id])=>id!=='electronics')));
const media=window.matchMedia('(min-width:768px)'),desktop=ref(media.matches),resize=()=>desktop.value=media.matches;
media.addEventListener('change',resize);
onBeforeUnmount(()=>{media.removeEventListener('change',resize);emit('dirty-change',false);emit('busy-change',false);});
watch([formDirty,planDirty,productionDirty],([a,b,c])=>emit('dirty-change',a||b||c),{flush:'sync'});
watch([busy,planBusy,productionBusy,attachmentBusy],([a,b,c,d])=>emit('busy-change',a||b||c||d),{flush:'sync'});
watch(()=>params.value.get('q'),v=>searchText.value=v||'');
watch(()=>params.value.get('person'),v=>personText.value=v||'');
function route(patch,guard=true,replace=false){const p=new URLSearchParams(props.search);for(const [k,v] of Object.entries(patch)){if(v===null||v==='')p.delete(k);else p.set(k,String(v));}const next=()=>emit('navigate',`/production-scheduling/workshop-scheduling/${p.size?'?'+p:''}`,replace);if(guard&&props.requestLeave)props.requestLeave(next);else next();}
let generation=0;
async function extras(){const current=++generation;if(!ledger.value){sheets.value=[];targets.value=[];extrasLoading.value=false;return;}extrasLoading.value=true;try{const [a,b]=await Promise.all([gateway.all('assembly/sheets'),gateway.all('assembly/targets')]);if(current===generation){sheets.value=a;targets.value=b;}}catch(e){if(current===generation)feedback.error(e.message);}finally{if(current===generation)extrasLoading.value=false;}}
watch(ledger,(next,prev)=>{discard();sheets.value=[];targets.value=[];if(prev&&next!==prev)route({record:null,plan:null,sheet:null,assemblyOrder:null,productionOrder:null,productionSheet:null,axisOrder:null,axisTask:null,node:null},false,true);void extras();},{immediate:true});
watch(()=>props.search,()=>{if(params.value.has('section')||params.value.has('view'))route({section:null,view:null},false,true);},{immediate:true});
function clearForm(){form.value=null;formDirty.value=false;formError.value='';formFields.value={};}
function discard(){clearForm();planDirty.value=false;productionSheets.value?.discard();}
defineExpose({discard});
function closeForm(){if(busy.value)return;if(props.requestLeave)props.requestLeave(clearForm);else clearForm();}
async function action(kind,context={}){
 if(assemblyOutputBusy.value)return;
 try{
  if(kind==='production-sheet'||kind==='production-sheet-list'){
   if(workshop.value!=='assembly'){route({productionOrder:context.order.id,productionSheet:kind==='production-sheet'?'new':null});return;}
   route({assemblyOrder:context.order.id,sheet:null});
   if(kind==='production-sheet-list')return;
   kind='assembly';
  }
  if(kind==='assembly'&&context.order&&!context.sheet&&!targets.value.some(x=>x.taskId===context.order.id))throw new Error('当前订单没有可编制的装配产品，请刷新后核对。');
  if(kind==='export-assembly'||kind==='print'){
   assemblyOutputBusy.value=true;
   try{await (kind==='print'?printAssembly(context.sheet):exportAssembly(context.sheet));}
   finally{assemblyOutputBusy.value=false;}
   return;
  }
  if(kind==='order'){route({record:context.task.id});return;}
  if(kind==='source-context'){const p=new URLSearchParams({task:context.task.procurementTaskId,view:'workflow'});const go=()=>emit('navigate',`/production-scheduling/?${p}`);props.requestLeave?props.requestLeave(go):go();return;}
  if(kind==='schedule'||kind==='run'&&scope.value==='current_pending'&&!['done','handed_off'].includes(context.task.status)){route({plan:context.task.id});return;}
  if(kind==='drawings'){route({record:context.task.id,drawings:'1'});return;}
  if(kind==='attachment'){const response=await apiFetchRaw(`/api/production-scheduling/attachments/${context.id}`);const url=URL.createObjectURL(await response.blob());const link=document.createElement('a');link.href=url;link.download=context.filename;link.click();setTimeout(()=>URL.revokeObjectURL(url),10000);return;}
  if(context.task){context={...context,task:(await gateway.read(`workshops/tasks/${context.task.id}`)).item};}
  if(kind==='warehouse'&&context.task.warehouseRequests.some(x=>x.companyId&&Object.keys(x.sourceSnapshot||{}).length)){route({record:context.task.id});return;}
  if(kind==='run'){kind=context.task.status==='done'?'handoff':'report';context.index=context.task.operationTotals.findIndex((x,i)=>Number(x)<Number(i===0?context.task.quantity:context.task.operationTotals[i-1]));if(context.index<0)context.index=0;}
  const owner=context.task?.ledgerId||context.source?.ledgerId||context.sheet?.ledgerId||context.configuration?.ledgerId||context.order?.ledgerId;
  requireOperationLedger(state.value,owner);
  const config=configFor(owner,kind==='assembly'||kind==='dispatch'?'assembly':workshop.value);
  if(!config)throw new Error('基础车间尚未就绪，请完成生产排程数据库升级。');
  formError.value='';formFields.value={};form.value={...workshopForm(kind,context,{configuration:config,people:people.value,userId:state.value.context.userId,targets:targets.value.filter(row=>row.ledgerId===owner),prototypeLayout:true}),ledgerId:owner,ledgerName:state.value.server.ledgers.find(row=>row.id===owner)?.name};
 }catch(e){feedback.error(e.message||'车间操作失败');}
}
async function submit(draft){if(busy.value || !validation.validate())return;formError.value='';formFields.value={};try{const kind=form.value.kind;const result=await send(form.value.path,workshopInput(form.value,draft,operationTargets.value));clearForm();planRefresh.value++;await extras();if(kind==='assembly'||kind==='dispatch')route({assemblyOrder:result.taskId,sheet:result.id},false);}catch(e){formFields.value=serverFieldErrors(e);formError.value=e.message;}}
async function reorder(move){if(busy.value)return;let payload;
 const order=orders.value.find(row=>row.id===(move.orderId||move.id));
 const target=move.kind==='order'?orders.value.find(row=>row.id===move.target):order;
 let owner;try{owner=singleLedger([order,target]);requireOperationLedger(state.value,owner);}catch(cause){feedback.error(cause.message);return;}
 const config=configFor(owner);if(!config){feedback.error('车间配置不存在，请刷新');return;}
 if(move.kind==='order'){const ids=orders.value.filter(x=>x.ledgerId===owner&&x.tasks.some(task=>!task.readOnly)).map(x=>x.id);const from=ids.indexOf(move.id),to=ids.indexOf(move.target);if(from<0||to<0||from===to)return;ids.splice(from,1);ids.splice(to,0,move.id);payload={orderIds:ids};}
 else {const order=orders.value.find(x=>x.id===move.orderId);const ids=order.tasks.filter(x=>!x.readOnly).map(x=>x.id);const from=ids.indexOf(move.id),to=ids.indexOf(move.target);if(from<0||to<0||from===to)return;ids.splice(from,1);ids.splice(to,0,move.id);payload={taskIds:ids};}
 try{await send(`workshops/configurations/${config.id}/reorder`,{operationId:commandId(),expectedVersion:config.version,...payload});}catch{}}
async function planDate({task,key,value,done}){try{await send(`workshops/tasks/${task.id}/plan`,{operationId:commandId(),expectedVersion:task.version,[key]:value||null});done?.();}catch(cause){done?.(cause);}}
function changeRange(){route({rangeMode:rangeMode.value,rangeValue:rangeValue.value,...timeRange(rangeMode.value,rangeValue.value),page:null});}
async function exportRows(){try{const p=new URLSearchParams({workshop:workshop.value,scope:scope.value,q:params.value.get('q')||'',person:params.value.get('person')||'',completedFrom:params.value.get('completedFrom')||'',completedTo:params.value.get('completedTo')||''});const response=await apiFetchRaw(`/api/production-scheduling/workshops/export?${p}`);const url=URL.createObjectURL(await response.blob());const link=document.createElement('a');link.href=url;link.download=`迈杰车间排单-${workshopLabels[workshop.value]}.csv`;link.click();setTimeout(()=>URL.revokeObjectURL(url),10000);}catch(e){feedback.error(e.message);}}
</script>
<template>
 <section class="ws-workbench ps-workspace-card" aria-label="车间排单工作台">
  <header class="ws-header"><h1 class="ps-workspace-title">车间排单</h1><SchedulingIntegrationState class="ps-desktop-only"/><form v-form-validation class="ws-search" @submit.prevent="route({q:searchText,page:null})"><ProcurementFilterControl inline v-validation-field="{ key: 'searchText', value: searchText }" v-model="searchText" type="search" aria-label="搜索车间任务" placeholder="搜索订单、客户、产品、生产任务、业务员、商务"/><button class="pm-button" type="submit">搜索</button></form><ProcurementDisabledHint :disabled="busy||loading||!ledger" reason="正在办理操作或读取数据，请稍候再试。"><button class="pm-button" :disabled="busy||loading||!ledger" @click="exportRows" title="导出当前排单列表为 CSV；标准生产任务单请从订单的任务单入口编制并导出。">导出排单列表 CSV</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy||loading" reason="正在办理操作或读取数据，请稍候再试。"><button class="pm-button" :disabled="busy||loading" @click="reload();extras()">刷新</button></ProcurementDisabledHint></header>
  <p v-if="error&&!form" class="pm-inline-warning" role="alert">{{error}} <button class="pm-link" @click="reload">重试</button></p>
  <p v-if="!ledger" class="pm-inline-info">生产工作区尚未就绪，请重试。</p>
  <template v-else>
   <nav class="ws-tabs" aria-label="车间"><button v-for="(name,id) in boardWorkshopLabels" :key="id" class="pm-button" :class="{'ws-active':workshop===id}" @click="route({workshop:id,scope:null,record:null,plan:null,sheet:null,assemblyOrder:null,productionOrder:null,productionSheet:null,axisOrder:null,axisTask:null,node:null,page:null})">{{name}} {{board.counts?.[id]?.total??'—'}}</button></nav>
   <div v-if="!configuration&&!loading&&!error" class="ws-empty" role="status">基础车间尚未就绪，请完成生产排程数据库升级后重试。<button class="pm-link" @click="reload">重新读取</button></div>
   <template v-else-if="configuration">
    <nav class="ws-tabs" aria-label="任务分类"><button v-for="id in scopeOrder.filter(x=>x!=='current_done'||workshop!=='sheet')" :key="id" class="pm-button pm-small" :class="{'ws-active':scope===id}" @click="route({scope:id,page:null,record:null,plan:null,axisOrder:null,axisTask:null,node:null})">{{scopeText[id]}} {{counts?.scopes[id]?.orders??'—'}}个订单{{counts?.scopes[id]?.tasks??'—'}}个产品任务</button></nav>
    <form v-form-validation v-if="scope==='handoff_done'" class="ws-completed-filters" @submit.prevent="route({person:$event.target.elements.person.value,page:null})"><label>时间范围<ProcurementFilterControl type="select" :model-value="rangeMode" :clearable="false" :options="[{value:'year',label:'年'},{value:'month',label:'月'},{value:'week',label:'周'},{value:'day',label:'日'}]" aria-label="交接完毕查询时间范围" @update:model-value="rangeMode=$event;rangeValue='';changeRange()" /><ProcurementFilterControl inline :type="rangeMode==='year'?'year':rangeMode==='month'?'month':'date'" :model-value="rangeValue" aria-label="交接查询日期" @update:model-value="rangeValue=$event;changeRange()" /></label><label>人员查询<ProcurementFilterControl inline v-validation-field="{ key: 'person', value: personText }" name="person" type="search" v-model="personText" aria-label="交接查询人员" placeholder="输入生产人员/负责人"/></label><button class="pm-button" type="submit">查询</button></form>
    <ProcurementLoadingState v-if="loading" variant="inline" label="正在读取真实车间任务…" :request-key="`${ledger}:${params}`"/>
    <div class="ws-board-scroll" :aria-busy="loading"><WorkshopOrderTree :key="`${ledger}:${workshop}:${scope}`" :orders="orders" :scope="scope" :can-compile-documents="workshop==='assembly'?canAssembly:canExecute" :process-axis="workshop==='sheet'&&scope==='current_running'" :selected-order-id="sheetOrder" :selected-task-id="params.get('axisTask')" :node="params.get('node')" :can-execute="canExecute" :busy="busy||loading||productionBusy||(workshop==='assembly'&&extrasLoading)" @select="route($event)" @action="action" @reorder="reorder" @plan="planDate"/></div>
    <footer class="ws-pagination"><ProcurementDisabledHint :disabled="board.page<=1||loading" reason="正在办理操作或读取数据，请稍候再试。"><button class="pm-button pm-small" :disabled="board.page<=1||loading" @click="route({page:board.page-1,axisOrder:null,axisTask:null,node:null})">上一页</button></ProcurementDisabledHint><span>{{board.page}} / {{board.totalPages}} · {{board.total}} 个订单</span><ProcurementDisabledHint :disabled="board.page>=board.totalPages||loading" reason="正在办理操作或读取数据，请稍候再试。"><button class="pm-button pm-small" :disabled="board.page>=board.totalPages||loading" @click="route({page:board.page+1,axisOrder:null,axisTask:null,node:null})">下一页</button></ProcurementDisabledHint></footer>
   </template>
  </template>
  <AssemblySheets prototype-layout :order="assemblyOrder" :sheets="assemblyOrderSheets" :selected="selectedSheet" :can-edit="canAssembly" :busy="busy||extrasLoading||assemblyOutputBusy" :suspended="Boolean(form)||suspended" @open="route({sheet:$event})" @back="route({sheet:null})" @close="route({sheet:null,assemblyOrder:null})" @action="action"/>
  <ProductionTaskSheets v-if="workshop!=='assembly'" ref="productionSheets" :ledger="ledger" :workshop="workshop" :search="search" :people="people" :can-edit="canExecute" :can-issue="canIssue" :suspended="Boolean(form)||Boolean(params.get('plan'))||suspended" :request-leave="requestLeave" @select="route($event,false)" @dirty-change="productionDirty=$event" @busy-change="productionBusy=$event" @issued="reload"/>
  <WorkshopTaskDrawer :task="detail" @busy-change="attachmentBusy=$event" :drawings-only="params.get('drawings')==='1'" :can-execute="canExecute" :busy="busy" :suspended="Boolean(form)||Boolean(params.get('plan'))||suspended" @close="route({record:null,drawings:null})" @action="action"/>
  <WorkshopPlanDialog v-if="params.get('plan')" :key="`${ledger}:${params.get('plan')}`" :task-id="params.get('plan')" :refresh="planRefresh" :can-manage="canManage" :can-execute="canExecute" :suspended="Boolean(form)||suspended" @close="route({plan:null})" @select="route({plan:$event})" @dirty-change="planDirty=$event" @busy-change="planBusy=$event" @saved="reload" @action="action"/>
  <WorkshopCommandDialog :validation-gate="validation" prototype-layout v-if="form" :key="form.draft.operationId" :form="form" :people="people" :targets="operationTargets" :groups="groups" :busy="busy" :suspended="suspended" :error="formError" :field-errors="formFields" @dirty-change="formDirty=$event" @close="closeForm" @submit="submit"/>
 </section>
</template>
