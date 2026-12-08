<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';

import { useTableFilterDefinitions, useTableFilters } from "../../composables/useTableFilterDefinitions.js";
import { rangeDefinitions } from "../../domain/table-filter-definitions.js";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ClipboardList,X } from '@lucide/vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import DataTable from './DataTable.vue';
import StatusBadge from './StatusBadge.vue';
import TaskPreparationPanel from './TaskPreparationPanel.vue';
import ServerTaskExecutionFacts from './ServerTaskExecutionFacts.vue';
import TaskNodeChat from './TaskNodeChat.vue';
import ServerReminderActions from './ServerReminderActions.vue';
import TaskProductCards from './TaskProductCards.vue';
import TaskExecutionDetail from './TaskExecutionDetail.vue';
import TaskExecutionFlow from './TaskExecutionFlow.vue';
import TaskDetailActions from './TaskDetailActions.vue';
import { defaultTaskFlowNode, taskFlowNodeId, taskFlowNodes } from "../../domain/task-execution-flow.js";
import CommerceSourceStatus from './CommerceSourceStatus.vue';
import TaskSourceSheet from './TaskSourceSheet.vue';
import TaskReceiptProducts from './TaskReceiptProducts.vue';
import TaskRelatedRecords from './TaskRelatedRecords.vue';
import TaskNodePanel from './TaskNodePanel.vue';
import ExecutionAxis from './ExecutionAxis.vue';
import ProgressRecordDetail from './ProgressRecordDetail.vue';
import { executionNodes, productNodeRatio } from "../../domain/execution.js";
import { progressRows,reviewStatus,taskStatus } from '../../domain/selectors.js';
import { REVIEW_LABELS } from '../../domain/constants.js';
import { canDemand,canPurchase,canReview,canReceiveTask, canRequestSourceChange } from '../../domain/access.js';
import { filterRows,uniqueFilterOptions } from '../../domain/table-filters.js';
import { mergePreparationDetail } from '../../data/server/preparation-refresh.js';
import { formatDecimal } from '../../domain/stock-quantity.js';
const props=defineProps({task:Object,state:Object,node:String,suspended:Boolean,writable:Boolean,inline:Boolean,command:Function,requestLeave:Function,loadExecutionDetail:Function,refreshTask:Function});
const emit=defineEmits(['busy-change','close','node-change','action','bom','purchase','dirty-change','refresh']);

const panelRef=ref(null),chatRef=ref(null),cardsRef=ref(null),chatDirty=ref(false),cardsDirty=ref(false),productsCollapsed=ref(true),flowCollapsed=ref(true),axisCollapsed=ref(true),sourceOpen=ref(false);
const executionRef=ref(null),executionDirty=ref(false),covered=ref(false);
const executionDetail=ref(null),executionLoading=ref(false),executionError=ref('');
let executionController, retryScope, preparationOnly=false;
const legacyNodeMap={pending:'request',review:'request',purchase:'contract',quote:'bom',order:'contract',placed:'approval',arrival:'inspection',assembly:'bom',quality:'inspection',warehouse:'warehouse',shipping:'archive',expense:'expense',invoice:'invoice',payment:'payment',archive:'archive'};
const rawNodeId=computed(()=>props.node?.split(':')[0]||'summary');
const taskFlow=computed(()=>Boolean((props.state?.server)&&rawNodeId.value!=='record'));
const defaultNodeId=computed(()=>executionDetail.value?.task?.id===props.task?.id?defaultTaskFlowNode(nodes.value):'summary');
const nodeId=computed(()=>{
 if(taskFlow.value){
  const node=!props.node?defaultNodeId.value:taskFlowNodeId(rawNodeId.value);
  if(!['summary','source',...nodes.value.map(row=>row.id)].includes(node))return defaultNodeId.value;
  return node;
 }
 return props.state?.server?(rawNodeId.value==='summary'?'request':(legacyNodeMap[rawNodeId.value]||rawNodeId.value)):rawNodeId.value;
});
// A task reminder uses the legacy task-node catalog.  The execution-detail
// axis has its own ten procurement nodes, so passing those ids directly would
// make the task reminder API reject valid task nodes (for example `order` is
// a contract reminder node, but it is not a task reminder node).  Keep this
// compatibility mapping at the boundary and leave purchase-order reminders
// on their own catalog.
const reminderNodeId=computed(()=>taskFlow.value?nodeId.value:props.state?.server?({
 request:'pending',
 bom:'purchase',
 contract:'purchase',
 approval:'review',
 inspection:'quality',
 warehouse:'warehouse',
 payment:'payment',
 invoice:'invoice',
 expense:'expense',
 archive:'archive',
}[nodeId.value]||nodeId.value):nodeId.value);
const selectedProductId=computed(()=>props.node?.includes(':')?props.node.slice(props.node.indexOf(':')+1):'');
const recordId=computed(()=>props.node?.startsWith('record:')?props.node.slice(7):'');
const executionNodeIds=new Set(['request','bom','contract','approval','inspection','warehouse','payment','invoice','expense','archive']);
const executionNodeSelected=computed(()=>executionNodeIds.has(nodeId.value));
const serverExecution=computed(()=>Boolean(taskFlow.value||props.state?.server&&executionDetail.value&&executionNodeSelected.value));

const nodes=computed(()=>taskFlow.value?taskFlowNodes(props.state,props.task,executionDetail.value,{showKitLabel:true,productId:selectedProductId.value}):serverExecution.value?executionDetail.value.nodes.map(node=>({id:node.id,label:node.label,status:{completed:'已完成',processing:'处理中',pending:'待处理',not_reached:'未到节点'}[node.status]||node.status,state:node.status==='completed'?'done':node.status==='processing'?'current':'pending',percent:node.percent,date:'',axisStatusLabel:{completed:'已完成',processing:'处理中',pending:'待处理',not_reached:'未到节点'}[node.status]||node.status,axisTimingLabel:node.status==='not_reached'?'未到节点':'',records:node.relatedRecords||[]})):props.task?executionNodes(props.state,props.task):[]);
const displayNodes=computed(()=>nodes.value.filter(n=>n.id!=='review'||!props.task?.receivedAt||props.task?.procurementIntakeApproval||props.task?.review?.at||props.task?.reviewHistory?.length));
const detailTitle=computed(()=>nodeId.value==='record'?record.value?.product||props.task?.name:activeOperation.value?`节点-${({shipping:'发货'})[nodeId.value]||currentNode.value?.label||'节点'}操作`:props.task?.name);
const desktopDetailTitle=computed(()=>nodeId.value==='record'?detailTitle.value:taskFlow.value&&currentNode.value?`节点-${currentNode.value.label}操作`:props.task?.name);
const currentNode=computed(()=>nodes.value.find(n=>n.id===nodeId.value));
const intake=computed(()=>!props.task?.receivedAt||['pending','review'].includes(nodeId.value));
const activeOperation=computed(()=>serverExecution.value||['purchase','assembly','quality','warehouse','shipping','expense','invoice','payment','archive'].includes(nodeId.value));

const showAxis=computed(()=>true);
const showActivity=computed(()=>['summary','purchase','activity'].includes(nodeId.value));

const deliveredCount=computed(()=>props.task?.products.filter(p=>productNodeRatio(props.state,props.task,p,'shipping')>=1).length||0);
const metadata=computed(()=>props.task?[['任务来源',props.task.source?.title||props.task.sourceType],['来源单号',props.task.source?.number||props.task.id],['客户',props.task.customer],['业务员 / 需求人',props.task.source?.sales||props.task.requester||props.task.sales],['制单人',props.task.source?.maker||props.task.requester],['要求交期',props.task.due],['最早产品确认交期',props.task.confirmedDate||'未确认']]:[]);
const productColumns=[['code','产品代码',150],['name','产品名称',210],['model','规格型号',180],['category','物料属性',110],['quantity','数量',100],['due','纳期',125],['requirement','定制内容',300]].map(([key,label,width])=>({key,label,width}));
const productRows=computed(()=>props.task?.products.map(p=>{
 const quantity=formatDecimal(p.quantity,'');
 return {...p,id:p.id||p.code||`${p.name||'product'}-${p.model||''}`,code:p.code||'未注明',model:p.model||'未注明',requirement:p.requirement||'无',quantityValue:p.quantity,quantity:quantity?`${quantity} ${p.unit||''}`.trim():'—'};
})||[]);
const productFilters=useTableFilters({code:'',name:'',model:'',category:''},()=>props.node);
const filteredProductRows=computed(()=>filterRows(productRows.value,productFilters.value,productFilterDefinitions.value));
const productFilterDefinitions=useTableFilterDefinitions(()=>({code:{type:'text',placeholder:'产品代码'},name:{type:'text',placeholder:'产品名称'},model:{type:'text',placeholder:'规格型号'},category:{type:'select',options:uniqueFilterOptions(productRows.value,'category'),placeholder:'物料属性'}}), () => rangeDefinitions({dates:["due"],numbers:["quantity"]},{quantity:{getValue:row=>row.quantityValue}}));
function updateProductFilter(event){productFilters.value[event.key]=event.value;}
const rows=computed(()=>progressRows(props.state).filter(r=>r.taskId===props.task?.id));
const record=computed(()=>rows.value.find(r=>r.productId===recordId.value)||rows.value[0]);
const activity=computed(()=>[...(props.task?.activity||[])].sort((a,b)=>String(b.time||'').localeCompare(String(a.time||''))));
const wrapperProps=computed(()=>props.inline?{ref:panelRef,class:'pm-task-detail-panel',role:'region',tabindex:'-1','aria-labelledby':'pm-task-detail-title','aria-hidden':props.suspended||sourceOpen.value||covered.value?'true':undefined,inert:props.suspended||sourceOpen.value||covered.value?true:undefined}:{open:Boolean(props.task),suspended:props.suspended||sourceOpen.value||covered.value,labelledBy:'pm-task-detail-title'});
function escape(e){if(props.inline&&props.task&&!props.suspended&&!sourceOpen.value&&!covered.value&&e.key==='Escape'){e.preventDefault();emit('close');}}
function selectNode(id){emit('node-change',selectedProductId.value&&nodeId.value!=='record'?`${id}:${selectedProductId.value}`:id);}
async function refreshExecution(options){
 if(!props.refreshTask){emit('refresh');return;}
 try{await Promise.all([props.refreshTask(props.task.id,options),reloadExecution()]);}
 catch(error){executionError.value=`操作已保存；关联数据刷新失败：${error.message}`;}
}
async function refreshCloseout(options){
 const taskId=props.task?.id;
 await refreshExecution(options);
 if(props.task?.id===taskId&&executionError.value)throw new Error(executionError.value);
}
function discard(){chatRef.value?.discard();cardsRef.value?.discard();executionRef.value?.discard();}
watch(()=>chatDirty.value||cardsDirty.value||executionDirty.value,value=>emit('dirty-change',value),{flush:'sync'});
function toggleProducts(){const next=!productsCollapsed.value;if(props.requestLeave)props.requestLeave(()=>{productsCollapsed.value=next;});else productsCollapsed.value=next;}
defineExpose({discard});
watch(()=>props.node,()=>{if(!taskFlow.value)axisCollapsed.value=true;covered.value=false;});
onMounted(()=>window.addEventListener('keydown',escape));
onBeforeUnmount(()=>{
 window.removeEventListener('keydown',escape);
 executionController?.abort();
});
watch(()=>props.task?.id,async()=>{productsCollapsed.value=Boolean(props.task?.receivedAt);flowCollapsed.value=true;await nextTick();panelRef.value?.focus?.();},{immediate:true});
watch([()=>props.task?.id,()=>Boolean(props.state?.server),()=>props.state?.context?.account,
 ()=>props.state?.context?.userId,()=>props.state?.server?.dataRevision,()=>props.state?.server?.taskRevisions?.[props.task?.id]],(values,previous=[])=>{
 const [taskId,isServer]=values;
 const sameTask=values.slice(0,4).every((value,index)=>value===previous[index]);
 executionController?.abort();
 if(!sameTask)executionDetail.value=null;
 retryScope=null;preparationOnly=false;
 executionError.value='';executionLoading.value=false;
 if(!taskId||!isServer||!props.loadExecutionDetail)return;
 void reloadExecution();
},{immediate:true});
watch([taskFlow,()=>props.node,defaultNodeId],([enabled,node,defaultNode])=>{
 if(enabled&&!node&&defaultNode!=='summary')emit('node-change',defaultNode,true);
});
watch(nodeId,(node)=>{
 if(node!=='purchase'&&preparationOnly)void reloadExecution();
});
async function reloadExecution(scope){
 const taskId=props.task?.id;
 if(!taskId||!props.loadExecutionDetail)return;
 const projected=Boolean(scope?.productId&&executionDetail.value?.taskFlow);
 if(projected)preparationOnly=true;
 retryScope=projected?scope:null;
 executionController?.abort();
 const controller=new AbortController();
 executionController=controller;
 executionLoading.value=true;
 executionError.value='';
 try{
  const detail=await props.loadExecutionDetail(taskId,props.state?.context?.account,
   {scope:projected?scope:undefined,signal:controller.signal});
  if(controller.signal.aborted)return;
  executionDetail.value=projected?mergePreparationDetail(executionDetail.value,detail):detail;
  if(!projected)preparationOnly=false;
  retryScope=null;
 }catch(error){
  if(!controller.signal.aborted&&error.name!=='AbortError'){
   controller.abort();
   executionError.value=projected?`登记已保存，刷新失败。 ${error.message}`:error.message||'执行节点详情加载失败。';
  }
 }finally{
  if(executionController===controller)executionLoading.value=false;
 }
}
</script>
<template><component v-if="task" :is="inline?'section':PlatformDetailDrawer" v-bind="wrapperProps" @close="emit('close')">
 <header class="pm-drawer-header" :class="{'pm-task-detail-header':inline}">
  <span class="pm-drawer-icon"><ClipboardList :size="21"/></span>
  <div class="pm-task-detail-heading"><h2 id="pm-task-detail-title"><span class="pm-task-detail-title-desktop">{{desktopDetailTitle}}</span></h2><p>{{nodeId==='record'?`${record?.docNo||task.number||task.id} / 记录详情`:`${task.number||task.id} · ${taskStatus(task)}`}}</p></div>
  <div  class="pm-task-detail-header-actions">
   <ServerReminderActions v-if="!taskFlow&&state.server&&currentNode&&nodeId!=='source'" class="pm-task-header-reminder" compact :state="state" :task-id="task.id" :node-id="reminderNodeId" :writable="writable" @action="(kind,payload)=>emit('action',kind,payload)"/>
   <button type="button" class="pm-icon-button" aria-label="关闭任务详情" @click="emit('close')"><X :size="19"/></button>
  </div>
  
 </header>
 <div class="pm-drawer-body pm-task-drawer-body" :class="{'pm-task-detail-body':inline}">
  <CommerceSourceStatus v-if="task.server?.demand?.sourceApp==='production-order-new'" :task="task"/>
  
  <section v-if="executionError" class="pm-info-section"><p class="pm-inline-warning" role="alert">{{executionError}}</p><button type="button" class="pm-button" @click="reloadExecution(retryScope)">重新加载执行详情</button></section>
  <section v-if="!taskFlow&&nodeId!=='record'&&!activeOperation" class="pm-detail-hero" aria-label="订单身份"><StatusBadge :value="task.cancelled?'已撤销':taskStatus(task)"/><h3>{{task.number||task.id}} · {{task.name}}</h3><p>{{task.customer}} · {{task.products.length}} 个产品明细 · {{deliveredCount}}/{{task.products.length}} 已交付</p><button type="button" class="pm-link" @click="sourceOpen=true">查看{{task.sourceType||'销售任务单'}}</button></section>
  <ProgressRecordDetail v-if="nodeId==='record'" :row="record" :table="state.table" identity-only @source="sourceOpen=true"/>
  
  <section v-if="showAxis" class="pm-info-section pm-order-progress-summary" aria-label="订单整体进度"><div class="pm-section-heading"><h3>{{nodeId==='record'?'只读订单流程进度':'订单整体进度'}}</h3></div><ExecutionAxis :nodes="displayNodes" :active="nodeId" :readonly="nodeId==='record'" :timeline="true" @change="selectNode"/></section>
  
  <ProgressRecordDetail v-if="nodeId==='record'" :row="record" :table="state.table" fields-only @source="emit('node-change','source')"/>
  <template v-else>
   <TaskSourceSheet v-if="nodeId==='source'&&!serverExecution" :task="task"/>
   
   <section v-if="intake&&nodeId!=='source'&&!serverExecution" class="pm-info-section"><h3>来源任务单信息</h3><dl class="pm-fields-grid"><div v-for="[label,value] in metadata" :key="label"><dt>{{label}}</dt><dd>{{value||'未注明'}}</dd></div></dl><DataTable :rows="filteredProductRows" :columns="productColumns" label="任务产品明细" filterable :filters="productFilters" :filter-definitions="productFilterDefinitions" @filter="updateProductFilter"/>
    <dl v-if="task.receivedAt&&!state.server" class="pm-fields-grid"><div><dt>接收人</dt><dd>{{task.receivedBy||task.acceptedBy||'未记录'}}</dd></div><div><dt>接收时间</dt><dd>{{task.receivedAt||'未记录'}}</dd></div><div><dt>接收备注</dt><dd>{{task.receiveNote||'无'}}</dd></div></dl>
   </section>
   <TaskReceiptProducts v-if="!taskFlow&&state.server&&nodeId==='request'" :task="task" :state="state"/>
   <section v-if="(task.review?.status==='returned'||nodeId==='review')&&!serverExecution" class="pm-info-section"><h3>接单审批</h3><dl class="pm-fields-grid"><div><dt>审批状态</dt><dd>{{REVIEW_LABELS[reviewStatus(task)]}}</dd></div><div><dt>审批人 / 时间</dt><dd>{{task.review?.by||'待审批'}} {{task.review?.at||''}}</dd></div><div v-if="task.review?.note"><dt>{{task.review?.status==='returned'?'退回原因':'审批意见'}}</dt><dd>{{task.review.note}}</dd></div></dl><p v-if="task.review?.status==='approved'&&reviewStatus(task)==='pending'" class="pm-inline-warning">来源任务单已修改，原审批版本失效，请重新审批后接收。</p><ul v-if="task.review?.assignments?.length" class="pm-document-list"><li v-for="assignment in task.review.assignments" :key="assignment.productId">{{task.products.find(p=>p.id===assignment.productId)?.name}} · {{assignment.series}} → {{assignment.purchaser}}</li></ul></section>
   <section v-if="task.receivedAt&&nodeId==='summary'&&!serverExecution" class="pm-info-section" aria-label="订单明细产品"><div class="pm-section-heading"><div><h3>订单明细产品</h3><p class="pm-muted">产品可独立生产、独立发货</p></div><button type="button" class="pm-button pm-small" :aria-expanded="!productsCollapsed" @click="toggleProducts">{{productsCollapsed?'展开订单明细 ▼':'收起订单明细 ▲'}}</button></div><TaskProductCards v-if="!productsCollapsed" ref="cardsRef" :task="task" :writable="writable&&!state.server" :command="command" :request-leave="requestLeave" @dirty-change="cardsDirty=$event" @action="(kind,payload)=>emit('action',kind,payload)"/></section>
   <TaskExecutionFlow v-if="taskFlow" :key="`${task.id}:${nodeId}`" ref="executionRef" :task="task" :state="state" :detail="executionDetail" :node="currentNode" :node-id="nodeId" :product-id="selectedProductId" :refresh-closeout="refreshCloseout" @busy-change="emit('busy-change',$event)" :writable="writable&&!executionLoading&&!executionError" :command="command" :auto-save="(inline)" :suspended="suspended||sourceOpen" :request-leave="requestLeave" @dirty-change="executionDirty=$event" @covered-change="covered=$event" @reload="refreshExecution" @reload-execution="reloadExecution" @bom="emit('bom',$event)" @purchase="emit('purchase',$event)" @action="(kind,payload)=>emit('action',kind,payload)"/>
   <TaskExecutionDetail v-else-if="serverExecution" ref="executionRef" :task="task" :detail="executionDetail" :node-id="nodeId" :state="state" :writable="writable" :command="command" :auto-save="(inline)" :suspended="suspended||sourceOpen" :request-leave="requestLeave" @dirty-change="executionDirty=$event" @reload="reloadExecution" @node-change="emit('node-change',$event)"><template #node-actions></template></TaskExecutionDetail>
   <ServerTaskExecutionFacts v-if="state.server&&!serverExecution&&nodeId==='purchase'" :state="state" :task="task" :writable="writable" @bom="emit('bom',$event)" @purchase="emit('purchase',$event)"/><TaskPreparationPanel v-if="nodeId==='purchase'&&!state.server" :task="task" :state="state" :writable="writable" :product-id="selectedProductId" @action="(kind,payload)=>emit('action',kind,payload)" @bom="emit('bom',$event)" @purchase="emit('purchase',$event)"/>
   <TaskNodeChat v-if="nodeId==='purchase'&&!state.server" :key="task.id" ref="chatRef" :task="task" :state="state" :writable="writable&&!state.server" :command="command" @dirty-change="chatDirty=$event" @action="(kind,payload)=>emit('action',kind,payload)"/>
   <TaskNodePanel v-if="currentNode&&activeOperation&&nodeId!=='purchase'&&!serverExecution" :state="state" :task="task" :node="currentNode" :product-id="selectedProductId"/>
   <section v-if="task.targetInfo&&!activeOperation&&!serverExecution" class="pm-info-section"><h3>目标到货计算说明</h3><dl class="pm-fields-grid"><div><dt>{{task.targetInfo.baseLabel}}</dt><dd>{{task.targetInfo.baseDate}}</dd></div><div><dt>目标到货</dt><dd>{{task.targetInfo.targetDate}}</dd></div></dl><p>{{task.targetInfo.formula}}</p></section>
   <TaskRelatedRecords v-if="!activeOperation&&!serverExecution" :task="task" :state="state" @purchase="emit('purchase',$event)"/>
   <section v-if="showActivity&&!serverExecution" class="pm-info-section" aria-label="流程动态"><div class="pm-section-heading"><div><h3>流程动态</h3><p class="pm-muted">按时间记录订单推进、字段修改和节点登记。</p></div><button type="button" class="pm-button pm-small" :aria-expanded="!flowCollapsed" @click="flowCollapsed=!flowCollapsed">{{flowCollapsed?'展开 ▼':'收起 ▲'}}</button></div><p v-if="flowCollapsed" class="pm-muted">{{activity[0]?`${activity[0].by} · ${activity[0].time} · ${activity[0].text}`:'暂无流程动态。'}} · {{activity.length}} 条动态</p><ol v-else class="pm-activity"><li v-for="(item,index) in activity" :key="index"><strong>{{item.text}}</strong><small>{{item.time}} · {{item.by}}</small></li></ol></section>
   <section v-if="nodeId==='activity'&&!serverExecution" class="pm-info-section"><h3>操作记录</h3><ol class="pm-activity"><li v-for="(item,index) in activity" :key="index"><strong>{{item.text}}</strong><small>{{item.time}} · {{item.by}}</small></li></ol></section>
  </template>
 </div>
 <footer class="pm-drawer-footer" :class="{'pm-task-detail-footer':inline}">
  <TaskDetailActions v-if="taskFlow" :task="task" :state="state" :node-id="nodeId"
   :writable="writable&&!executionLoading&&!executionError" :suspended="suspended||sourceOpen||covered"
   @close="emit('close')" @source="sourceOpen=true" @action="(kind,payload)=>emit('action',kind,payload)"/>
  <template v-else>
  <ProcurementDisabledHint v-if="!taskFlow&&task.receivedAt&&nodeId!=='record'" :disabled="!writable||!canPurchase(state)" :reason="(!writable) ? (readOnlyReason(state)) : (!canPurchase(state)) ? ('当前账号没有采购办理权限，需要采购人或主管岗位。') : ''"><button type="button" class="pm-button" :disabled="!writable||!canPurchase(state)" @click="emit('bom',task.id)">BOM拆料</button></ProcurementDisabledHint>
  <button type="button" class="pm-button" @click="emit('close')">关闭</button>
  <button v-if="!taskFlow&&state.server&&(task.server.status!=='pending_review'||!canReview(state))" type="button" class="pm-button" @click="emit('action','review',{taskId:task.id})">查看审批记录</button>
  <ProcurementDisabledHint v-if="!taskFlow&&state.server&&canReceiveTask(state,task)" :disabled="!writable" :reason="readOnlyReason(state)"><button type="button" class="pm-button pm-primary" :disabled="!writable" @click="emit('action','receive',{taskId:task.id})">接收产品</button></ProcurementDisabledHint>
  <template v-if="!taskFlow&&!task.receivedAt&&!task.cancelled&&nodeId!=='record'">
   <ProcurementDisabledHint v-if="reviewStatus(task)==='returned'||nodeId==='source'" :disabled="!writable||!canDemand(state)" :reason="(!writable) ? (readOnlyReason(state)) : (!canDemand(state)) ? ('当前账号没有新增或修改采购需求的权限。') : ''"><button type="button" class="pm-button" :disabled="!writable||!canDemand(state)" @click="emit('action','demand',{taskId:task.id})">修改来源需求</button></ProcurementDisabledHint>
   <ProcurementDisabledHint v-if="reviewStatus(task)==='pending'&&canReview(state)" :disabled="!writable" :reason="readOnlyReason(state)"><button type="button" class="pm-button pm-primary" :disabled="!writable" @click="emit('action','review',{taskId:task.id})">接单审批</button></ProcurementDisabledHint>
   <ProcurementDisabledHint v-if="!state.server&&reviewStatus(task)==='approved'" :disabled="!writable||!canReceiveTask(state,task)" :reason="(!writable) ? (readOnlyReason(state)) : (!canReceiveTask(state,task)) ? ('当前没有待接收产品，或缺少任务接收权限。') : ''"><button type="button" class="pm-button pm-primary" :disabled="!writable||!canReceiveTask(state,task)" @click="emit('action','receive',{taskId:task.id})">接收任务</button></ProcurementDisabledHint>
   <ProcurementDisabledHint v-if="reviewStatus(task)==='approved'" :disabled="!writable||!canRequestSourceChange(state,task)" :reason="(!writable) ? (readOnlyReason(state)) : (!canRequestSourceChange(state,task)) ? ('仅待接收任务可由有权限的主管、采购人或经办人申请退回来源修改。') : ''"><button type="button" class="pm-button" :disabled="!writable||!canRequestSourceChange(state,task)" @click="emit('action','requestSourceChange',{taskId:task.id})">申请退回修改</button></ProcurementDisabledHint>
  </template>
  </template>
 </footer>
</component>
<PlatformDetailDrawer v-if="task" :open="sourceOpen" :suspended="suspended" labelled-by="pm-source-preview-title" @close="sourceOpen=false"><header class="pm-drawer-header"><h2 id="pm-source-preview-title">{{task.sourceType||'销售任务单'}}预览</h2><button type="button" class="pm-icon-button" aria-label="关闭来源任务单" @click="sourceOpen=false"><X :size="19"/></button></header><div class="pm-drawer-body pm-task-drawer-body"><TaskSourceSheet :task="task"/></div><footer class="pm-drawer-footer"><ProcurementDisabledHint v-if="!task.receivedAt&&reviewStatus(task)==='approved'" :disabled="!writable||!canRequestSourceChange(state,task)" :reason="(!writable) ? (readOnlyReason(state)) : (!canRequestSourceChange(state,task)) ? ('仅待接收任务可由有权限的主管、采购人或经办人申请退回来源修改。') : ''"><button type="button" class="pm-button" :disabled="!writable||!canRequestSourceChange(state,task)" @click="emit('action','requestSourceChange',{taskId:task.id})">退回申请修改</button></ProcurementDisabledHint><button type="button" class="pm-button" @click="sourceOpen=false">关闭任务单</button></footer></PlatformDetailDrawer>
</template>
