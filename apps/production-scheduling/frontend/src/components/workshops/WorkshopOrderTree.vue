<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import {computed,ref,watch} from 'vue';
import WorkshopTaskTable from './WorkshopTaskTable.vue';
import WorkshopAssemblyCandidates from './WorkshopAssemblyCandidates.vue';
import {dateTime,currentOperationIndex} from '../../data/workshop-presentation.js';

const props=defineProps({orders:Array,scope:String,canExecute:Boolean,canCompileDocuments:Boolean,busy:Boolean,processAxis:Boolean,selectedOrderId:String,selectedTaskId:String,node:[String,Number]});
const emit=defineEmits(['action','reorder','plan','select']);
const dragging=ref(null),expanded=ref(new Set()),nodes=ref({});
const active=computed(()=>{
 if(!props.processAxis)return null;
 for(const order of props.orders){
  const task=props.selectedTaskId?order.tasks.find(x=>x.id===props.selectedTaskId):props.selectedOrderId===order.id&&props.node!==null&&Number(props.node)>=0?order.tasks[0]:null;
  if(!task)continue;
  const requested=props.node===null?NaN:Number(props.node);
  const node=Number.isInteger(requested)&&requested>=0&&requested<(task.operations?.length||0)?requested:currentOperationIndex(task);
  return {order,task,node};
 }
 return null;
});
watch(()=>active.value?.order.id||props.selectedOrderId,id=>{
 if(id)expanded.value=new Set([...expanded.value,id]);
},{immediate:true});
watch(()=>[active.value?.task.id,active.value?.node],([id,node])=>{
 if(id)nodes.value={...nodes.value,[id]:node};
},{immediate:true});
function toggle(order,event){
 const open=event.currentTarget.open;
 if(expanded.value.has(order.id)===open)return;
 const next=new Set(expanded.value);
 if(open)next.add(order.id);else next.delete(order.id);
 expanded.value=next;
 if(!open&&active.value?.order.id===order.id)emit('select',{axisOrder:null,axisTask:null,node:null});
}
function select(order,{task,node}){
 if(!props.busy)emit('select',{axisOrder:order.id,axisTask:task.id,node});
}
function toggleTask(order,task){
 if(props.busy)return;
 if(active.value?.task.id===task.id)emit('select',{axisOrder:order.id,axisTask:null,node:null});
 else select(order,{task,node:nodes.value[task.id]??currentOperationIndex(task)});
}
function drop(kind,id,orderId){
 if(dragging.value?.kind===kind&&(kind==='order'||dragging.value.orderId===orderId))emit('reorder',{...dragging.value,target:id});
 dragging.value=null;
}
</script>
<template>
 <div class="ws-order-tree">
  <p v-if="!orders.length" class="ws-empty">当前筛选条件下没有生产任务。</p>
  <details v-for="(order,orderIndex) in orders" :key="order.id" class="ws-order-group" :data-order-id="order.id" :open="expanded.has(order.id)" @toggle="toggle(order,$event)">
   <summary class="ws-order-has-documents" :draggable="canExecute&&order.tasks.some(task=>!task.readOnly)&&scope!=='handoff_done'&&!busy" @dragend="dragging=null" @dragstart="dragging={kind:'order',id:order.id}" @dragover.prevent @drop.prevent.stop="drop('order',order.id)">
    <span class="ws-order-number">{{orderIndex+1}}</span>
    <div class="ws-order-summary">
     <div class="ws-order-heading"><strong>{{order.number}} · {{order.customer||'未填写客户'}}</strong><span class="ws-badge">订单状态：{{order.status}}</span><span>{{order.name}}</span></div>
     <div class="ws-order-meta"><span>订单交付日：{{order.deliveryDate||'未填写'}}</span><span v-if="scope!=='handoff_done'&&order.daysRemaining!==null" :class="{'ws-danger':order.daysRemaining<0}">{{order.daysRemaining<0?'已逾期 '+(-order.daysRemaining)+' 天':'剩余 '+order.daysRemaining+' 天'}}</span><span v-else-if="scope==='handoff_done'">交接完成：{{dateTime(order.completedAt)}}</span><span>紧急程度：{{order.urgency}}</span><span>业务员：{{order.sales||'未填写'}}</span><span>商务：{{order.business||'未填写'}}</span></div>
    </div>
    <span v-if="order.tasks.length">{{order.taskCount}} 个生产任务</span><span v-else>{{order.pendingAssemblyProducts?.length||0}} 项装配明细</span>
    <span class="ws-order-documents" role="group" :aria-label="order.number+' 的生产任务单'" @click.stop @keydown.stop @dragstart.prevent.stop><ProcurementDisabledHint v-if="canCompileDocuments&&(order.workshopCode==='assembly'||order.tasks.some(task=>!task.readOnly))" :disabled="busy" reason="正在办理操作或读取数据，请稍候再试。"><button class="pm-button pm-small" type="button" :disabled="busy" @click="emit('action','production-sheet',{order})">编制生产任务单</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy" reason="正在办理操作或读取数据，请稍候再试。"><button class="pm-button pm-small" type="button" :disabled="busy" @click="emit('action','production-sheet-list',{order})">查看任务单</button></ProcurementDisabledHint></span>
   </summary>
   <WorkshopAssemblyCandidates v-if="expanded.has(order.id)&&!order.tasks.length" :products="order.pendingAssemblyProducts||[]"/>
   <WorkshopTaskTable v-else-if="expanded.has(order.id)" :order="order" :scope="scope" :process-axis="processAxis" :active-task-id="active?.order.id===order.id?active.task.id:null" :node="active?.node??-1" :can-execute="canExecute" :busy="busy"
    @toggle-task="toggleTask(order,$event)" @select-node="select(order,$event)" @action="(kind,context)=>emit('action',kind,context)" @plan="emit('plan',$event)"
    @drag="dragging={kind:'task',id:$event,orderId:order.id}" @drag-end="dragging=null" @drop="drop('task',$event,order.id)"/>
  </details>
 </div>
</template>
