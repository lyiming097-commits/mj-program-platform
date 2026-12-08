<script setup>
import { createValidationGate } from '../../validation/validation-gate.js';
import { serverFieldErrors } from '../../domain/form-validation.js';
import {computed,onBeforeUnmount,ref,watch} from 'vue';
import BusinessDialog from '../procurement/BusinessDialog.vue';
import FormField from '../procurement/FormField.vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import WorkshopRoutingConversion from './WorkshopRoutingConversion.vue';
import WorkshopTimeStatistics from './WorkshopTimeStatistics.vue';
import {apiGet,apiPost} from '../../api.js';
import {commandId} from '../../data/workshop-gateway.js';
import {quantity,dateTime,scheduleText} from '../../data/workshop-presentation.js';
import '../../styles/workshop-plan.css';
const validation = createValidationGate(), fieldErrors = ref({});
const props=defineProps({taskId:String,busy:Boolean,suspended:Boolean,canManage:Boolean,canExecute:Boolean,refresh:Number});
const emit=defineEmits(['close','saved','dirty-change','busy-change','select','action']);
const context=ref(null),task=ref(null),start=ref(''),end=ref('');
const loading=ref(true),sending=ref(false),error=ref(''),baseline=ref('');
const conversionDirty=ref(false),conversionBusy=ref(false);
const signature=computed(()=>JSON.stringify([start.value,end.value]));
const dirty=computed(()=>Boolean(baseline.value&&signature.value!==baseline.value));
const readonlyReason=computed(()=>!props.canExecute?'当前岗位无权修改排单计划':'已完成任务不能修改计划');
const readonly=computed(()=>!props.canExecute||Boolean(task.value&&['done','handed_off'].includes(task.value.status)));
const stepHours=step=>step.unitHours||(step.estimateCycle===task.value?.cycle?step.estimateHours:null);
let live=true,generation=0,pending=null;
watch([dirty,conversionDirty],([a,b])=>emit('dirty-change',a||b),{flush:'sync'});
watch([sending,conversionBusy],([a,b])=>emit('busy-change',a||b),{flush:'sync'});
watch(signature,()=>{pending=null;},{flush:'sync'});
async function load(){
 const current=++generation;
 loading.value=true;error.value='';
 try{
  const [a,b]=await Promise.all([
   apiGet(`/api/production-scheduling/workshops/tasks/${props.taskId}/schedule-context`),
   apiGet(`/api/production-scheduling/workshops/tasks/${props.taskId}`),
  ]);
  if(!live||current!==generation)return;
  context.value=a.item;task.value=b.item;
  start.value=a.item.plan.plannedStart||'';end.value=a.item.plan.plannedEnd||'';
  baseline.value=signature.value;
 }catch(cause){if(live&&current===generation)error.value=cause.message;}
 finally{if(live&&current===generation)loading.value=false;}
}
watch(()=>props.taskId,load,{immediate:true});
watch(()=>props.refresh,()=>{if(!dirty.value&&!sending.value)void load();});
onBeforeUnmount(()=>{live=false;generation++;emit('dirty-change',false);emit('busy-change',false);});
async function save(){
 if (!validation.validate()) return;
 if(sending.value||readonly.value)return;
 sending.value=true;error.value='';
 try{
  pending||={operationId:commandId(),expectedVersion:task.value.version,
   plannedStart:start.value||null,plannedEnd:end.value||null};
  await apiPost(`/api/production-scheduling/workshops/tasks/${props.taskId}/plan`,pending);
  if(!live)return;
  baseline.value=signature.value;pending=null;
  await load();emit('saved');
 }catch(cause){if(live){fieldErrors.value=serverFieldErrors(cause);error.value=cause.message;}}
 finally{if(live)sending.value=false;}
}
</script>
<template>
 <BusinessDialog :validation="{ gate: validation, errors: fieldErrors }" open title="排单计划" :subtitle="task?`${task.orderNumber} · ${task.itemName}`:''" wide panel-class="ws-plan-dialog" :busy="sending||conversionBusy" :suspended="suspended" @close="emit('close')">
  <div class="ws-plan-body" :aria-busy="loading">
   <p v-if="loading">正在读取排单计划…</p>
   <template v-if="context&&task">
    <WorkshopRoutingConversion v-if="canExecute&&context.canConvert" :context="context" :task="task" :suspended="suspended" @dirty-change="conversionDirty=$event" @busy-change="conversionBusy=$event" @converted="id=>{emit('select',id);emit('saved');}"/>
    <details open class="ws-plan-section ws-plan-content">
     <summary class="ws-plan-heading"><strong>需生产内容</strong><span class="ws-plan-section-meta">{{context.tasks.length}} 项</span></summary>
     <div class="ws-plan-table-scroll" tabindex="0" role="region" aria-label="需生产内容明细">
      <table class="ws-plan-table ws-plan-content-table">
       <colgroup><col class="ws-plan-select-column"/><col/><col class="ws-plan-quantity-column"/><col class="ws-plan-status-column"/><col class="ws-plan-hours-column"/><col class="ws-plan-total-column"/><col class="ws-plan-finish-column"/></colgroup>
       <thead><tr><th scope="col">选择</th><th scope="col">产品／部件</th><th scope="col">数量</th><th scope="col">计划状态</th><th scope="col">单位工时</th><th scope="col">总工时</th><th scope="col">预计完成</th></tr></thead><tbody>
      <tr v-for="item in context.tasks" :key="item.id" :class="{'ws-selected':item.id===taskId}" :aria-selected="item.id===taskId">
       <td><ProcurementDisabledHint :disabled="sending||conversionBusy" reason="正在处理操作，请稍候"><input type="radio" name="production-content" :checked="item.id===taskId" :disabled="sending||conversionBusy" aria-label="选择需生产内容" @change="emit('select',item.id)"/></ProcurementDisabledHint></td>
       <td><strong>{{item.products.map(x=>x.name).join('、')}}</strong><small>{{item.itemName}} · {{item.itemCode}}</small></td>
       <td class="ws-plan-numeric">{{quantity(item.quantity)}} {{item.unit}}</td><td><span class="ws-plan-status">{{scheduleText(item)}}</span></td>
       <td>{{item.statistics.unitHours?quantity(item.statistics.unitHours)+' 小时/'+item.unit:'未维护'}}<small v-if="item.statistics.hoursSource==='estimate'">估算值</small></td>
       <td>{{item.statistics.totalHours?quantity(item.statistics.totalHours)+' 小时':'—'}}</td><td>{{item.estimatedFinish?dateTime(item.estimatedFinish):'尚未填写'}}</td>
      </tr>
     </tbody></table></div>
    </details>
    <div class="ws-plan-edit-grid">
     <section class="ws-plan-section" aria-labelledby="ws-plan-dates-title">
      <div class="ws-plan-heading"><h3 id="ws-plan-dates-title">计划生产日期</h3></div>
      <div class="pm-form-grid ws-plan-dates">
       <FormField label="计划生产开始日期"><ProcurementDisabledHint :disabled="sending||readonly" :reason="sending?'正在保存':readonlyReason"><input v-validation-field="{ key: 'start', value: start }" v-model="start" type="date" :disabled="sending||readonly"/></ProcurementDisabledHint></FormField>
       <FormField label="计划生产结束日期"><ProcurementDisabledHint :disabled="sending||readonly" :reason="sending?'正在保存':readonlyReason"><input v-validation-field="{ key: 'end', value: end }" v-model="end" type="date" :min="start||undefined" :disabled="sending||readonly"/></ProcurementDisabledHint></FormField>
      </div>
     </section>
     <section v-if="task.executionSteps?.length" class="ws-plan-section" aria-labelledby="ws-plan-processes-title">
      <div class="ws-plan-heading"><h3 id="ws-plan-processes-title">工艺与工时</h3><span class="ws-plan-section-meta">{{task.executionSteps.length}} 道工序</span></div>
      <div class="ws-plan-table-scroll" tabindex="0" role="region" aria-label="工艺与工时明细">
       <table class="ws-plan-table ws-plan-process-table">
        <thead><tr><th scope="col">顺序</th><th scope="col">工序</th><th scope="col">单位工时</th></tr></thead>
        <tbody><tr v-for="(step,index) in task.executionSteps" :key="step.id"><td>{{index+1}}</td><td>{{step.name}}</td><td>{{stepHours(step)?quantity(stepHours(step))+' 小时/'+task.unit:'工时未维护'}}<small v-if="!step.unitHours&&stepHours(step)">估算值</small></td></tr></tbody>
       </table>
      </div>
     </section>
    </div>
    <details open class="ws-plan-section ws-plan-statistics">
     <summary class="ws-plan-heading"><strong>生产时间统计</strong><ProcurementDisabledHint v-if="canManage" class="ws-plan-heading-action" :disabled="sending" reason="正在保存"><button type="button" class="pm-button pm-small" :disabled="sending" @click.prevent="emit('action','configuration',{configuration:context.configuration})">车间配置</button></ProcurementDisabledHint></summary>
     <WorkshopTimeStatistics :statistics="context.statistics"/>
    </details>
   </template>
  </div>
  <p v-if="error" class="ws-form-error" role="alert">{{error}}</p>
  <footer class="pm-dialog-footer">
   <ProcurementDisabledHint :disabled="sending||conversionBusy" reason="正在处理操作，请稍候"><button class="pm-button" :disabled="sending||conversionBusy" @click="emit('close')">关闭</button></ProcurementDisabledHint>
   <ProcurementDisabledHint :disabled="sending||loading||readonly||!dirty" :reason="readonly?readonlyReason:loading?'正在读取排单计划':sending?'正在保存':'尚未修改计划'">
    <button data-validation-submit class="pm-button pm-primary" :disabled="sending||loading||readonly||!dirty" @click="save">{{sending?'正在保存…':'保存排单计划'}}</button>
   </ProcurementDisabledHint>
  </footer>
 </BusinessDialog>
</template>
