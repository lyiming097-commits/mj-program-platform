<script setup>
import { reactive, nextTick } from 'vue';
import { serverFieldErrors } from '../../domain/form-validation.js';
import { validateForm } from '../../validation/form-controller.js';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import WorkshopProcessAxis from './WorkshopProcessAxis.vue';
import {quantity,dateTime,stateText,scheduleText,runText,currentOperationIndex} from '../../data/workshop-presentation.js';

const props=defineProps({order:Object,scope:String,canExecute:Boolean,busy:Boolean,processAxis:Boolean,activeTaskId:String,node:Number});
const emit=defineEmits(['action','plan','toggle-task','select-node','drag','drag-end','drop']);
function scroll(event){
 if(event.target!==event.currentTarget||!['ArrowLeft','ArrowRight'].includes(event.key))return;
 event.preventDefault();event.currentTarget.scrollLeft+=event.key==='ArrowRight'?120:-120;
}
function dateConflict(index){
 const task=props.order.tasks[index],next=props.order.tasks[index+1];
 return Boolean(next&&task.plannedDate&&next.plannedDate&&task.plannedDate>next.plannedDate);
}
const planEdits = reactive({}), planErrors = reactive({});
function planValue(task,key) { return planEdits[task.id]?.[key] ?? (key==='plannedStart'?task.plannedDate:task.plannedEndDate) ?? ''; }
async function changeDate(task,key,event) {
 const value=event.target.value, scope=event.target.closest('[data-pm-validation]');
 planEdits[task.id]={...planEdits[task.id],[key]:value};
 await nextTick();
 if(!validateForm(scope))return;
 planErrors[task.id]={};
 emit('plan',{task,key,value,done(cause){
  if(cause)planErrors[task.id]=serverFieldErrors(cause);
  else {delete planEdits[task.id];delete planErrors[task.id];}
 }});
}
function completedPercent(task){
 const required=Number(task.quantity);
 return required>0?Math.max(0,Math.min(100,Math.round(Number(task.completedQuantity)/required*100))):0;
}
function run(task){
 if(props.processAxis)emit('toggle-task',task);
 else emit('action','run',{task});
}
let interactivePointer=false;
function pointerDown(event){interactivePointer=Boolean(event.target.closest('button,input,a,select,textarea,[contenteditable="true"]'));}
function startDrag(task,event){
 if(interactivePointer){event.preventDefault();return;}
 emit('drag',task.id);
}
</script>
<template>
 <div class="ws-table-scroll" :class="{'ws-task-table-scroll':processAxis}" tabindex="0" aria-label="订单生产任务" @keydown="scroll">
  <table class="ws-table">
   <thead><tr>
    <th>产品</th><th>生产任务</th><th>标准属性</th><th>数量</th><th v-if="order.workshopCode==='assembly'">装配进度</th><th v-if="processAxis">当前工序／状态</th><th>生产时间测算</th>
    <th v-if="order.workshopCode==='assembly'">预计完成天数</th>
    <th>生产顺序编号</th><th>计划生产开始日期</th><th>计划生产结束日期</th><th>预计完成时间</th>
    <th v-if="!processAxis">当前状态</th><th>操作</th>
   </tr></thead>
   <tbody>
    <template v-for="(task,index) in order.tasks" :key="task.id">
     <tr v-form-validation="{ errors: planErrors[task.id], identity: task.id, summary: false }" :data-task-id="task.id" :class="{'ws-selected':activeTaskId===task.id}" :draggable="canExecute&&!task.readOnly&&scope!=='handoff_done'&&!busy"
      @pointerdown="pointerDown" @dragstart.stop="startDrag(task,$event)" @dragend="emit('drag-end')" @dragover.prevent @drop.prevent.stop="emit('drop',task.id)">
      <td><strong>{{task.products.map(p=>p.name).join('、')}}</strong></td>
      <td><ProcurementDisabledHint v-if="processAxis" :disabled="busy" reason="正在办理或读取数据，请稍候再操作。"><button  type="button" class="pm-link ws-task-toggle" :disabled="busy" :aria-expanded="activeTaskId===task.id" :aria-controls="`workshop-process-${task.id}`" @click="run(task)">{{task.itemName}}</button></ProcurementDisabledHint><strong v-else>{{task.itemName}}</strong><small>{{task.itemCode||'无编码'}}</small></td>
      <td><button type="button" class="pm-link" @click="emit('action','drawings',{task})">{{task.isCustom?'定制':'标准'}}</button></td>
      <td>{{quantity(task.quantity)}} {{task.unit}}</td>
      <td v-if="order.workshopCode==='assembly'"><template v-if="task.completedQuantity!==null&&task.completedQuantity!==undefined"><strong>{{completedPercent(task)}}%</strong><small>已完成 {{quantity(task.completedQuantity)}} / {{quantity(task.quantity)}} {{task.unit}}</small></template><span v-else>未记录</span></td>
      <td v-if="processAxis">
       <template v-if="task.operations?.length"><strong>{{task.operations[currentOperationIndex(task)]}}</strong><small>已完成 {{quantity(task.operationTotals?.[currentOperationIndex(task)]||0)}} / {{quantity(task.quantity)}} {{task.unit}}</small></template>
       <span>{{stateText(task)}}</span>
      </td>
      <td><ProcurementDisabledHint  :disabled="busy||task.readOnly" reason="请核对车间执行权限、任务状态和处理中状态后再修改。"><button class="pm-link ws-badge" type="button" :disabled="busy||task.readOnly" @click="emit('action','schedule',{task})">{{scheduleText(task)}}</button></ProcurementDisabledHint><small v-if="task.statistics?.processingDays">理论 {{quantity(Number(task.statistics.processingDays).toFixed(2))}} 天</small></td>
      <td v-if="order.workshopCode==='assembly'">{{quantity(Number(task.statistics?.processingDays||0).toFixed(2))}} 天</td>
      <td>{{index+1}}</td>
      <td>
       <ProcurementDisabledHint  :disabled="!canExecute||task.readOnly||busy||['done','handed_off'].includes(task.status)" reason="请核对车间执行权限、任务状态和处理中状态后再修改。"><input v-validation-field="{ key: 'plannedStart', value: planValue(task,'plannedStart'), identity: task.id }" type="date" aria-label="计划生产开始日期" :value="planValue(task,'plannedStart')" :class="{'ws-manual-date':task.manualStart,'ws-date-warning':dateConflict(index)}" :disabled="!canExecute||task.readOnly||busy||['done','handed_off'].includes(task.status)" @change="changeDate(task,'plannedStart',$event)"/></ProcurementDisabledHint>
       <small v-if="dateConflict(index)" class="ws-danger">日期矛盾</small>
      </td>
      <td><ProcurementDisabledHint  :disabled="!canExecute||task.readOnly||busy||['done','handed_off'].includes(task.status)" reason="请核对车间执行权限、任务状态和处理中状态后再修改。"><input v-validation-field="{ key: 'plannedEnd', value: planValue(task,'plannedEnd'), identity: task.id }" type="date" aria-label="计划生产结束日期" :min="planValue(task,'plannedStart') || undefined" :value="planValue(task,'plannedEnd')" :class="{'ws-manual-date':task.manualEnd}" :disabled="!canExecute||task.readOnly||busy||['done','handed_off'].includes(task.status)" @change="changeDate(task,'plannedEnd',$event)"/></ProcurementDisabledHint></td>
      <td>{{task.orderEstimatedFinish?dateTime(task.orderEstimatedFinish):'整单排完后计算'}}</td>
      <td v-if="!processAxis">{{stateText(task)}}</td>
      <td><div class="ws-row-actions">
       <ProcurementDisabledHint v-if="processAxis" :disabled="busy" reason="正在办理或读取数据，请稍候再操作。"><button  type="button" class="pm-button pm-small" :class="{'pm-primary':activeTaskId!==task.id}" :disabled="busy" :aria-expanded="activeTaskId===task.id" :aria-controls="`workshop-process-${task.id}`" @click="run(task)">{{activeTaskId===task.id?'收起工序':!canExecute||task.readOnly?'查看工序':runText(task,scope)}}</button></ProcurementDisabledHint>
       <ProcurementDisabledHint v-else :disabled="!canExecute||busy||task.readOnly||task.status==='handed_off'" :reason="task.readOnly?'原型历史记录仅可查看':!canExecute?'当前岗位没有生产办理权限':'该任务已完成交接'">
        <button type="button" class="pm-button pm-primary pm-small" :disabled="!canExecute||busy||task.readOnly||task.status==='handed_off'" @click="run(task)">{{runText(task,scope)}}</button>
       </ProcurementDisabledHint>
       <ProcurementDisabledHint :disabled="!canExecute||busy||task.readOnly||!task.isFinalWorkshop" :reason="!task.isFinalWorkshop?'中间车间请交接至后车间，由末车间办理入库':task.readOnly?'历史记录仅可查看':'当前岗位没有下推权限'">
        <button class="pm-button pm-small" type="button" :disabled="!canExecute||busy||task.readOnly||!task.isFinalWorkshop" @click="emit('action','warehouse',{task})">{{task.warehouseRequests?.length?'查看仓库回执':'下推到仓库'}}</button>
       </ProcurementDisabledHint>
       <button class="pm-button pm-small" type="button" @click="emit('action','order',{task})">订单详情</button>
      </div></td>
     </tr>
     <tr v-if="processAxis&&activeTaskId===task.id" :id="`workshop-process-${task.id}`" class="ws-task-detail-row">
      <td class="ws-task-detail-cell" :colspan="order.workshopCode==='assembly'?13:11">
       <WorkshopProcessAxis :task="task" :node="node" :can-execute="canExecute" :busy="busy" @select="emit('select-node',{task,node:$event})" @action="(kind,context)=>emit('action',kind,context)"/>
      </td>
     </tr>
    </template>
   </tbody>
  </table>
 </div>
</template>
