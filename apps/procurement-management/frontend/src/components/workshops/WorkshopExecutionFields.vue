<script setup>
import {computed} from 'vue';
import {PlatformSearchSelect} from '@platform-ui';
import {quantity,operationProgress} from '../../data/workshop-presentation.js';
const props=defineProps({kind:String,task:Object,draft:Object,options:Array,enforceMaterials:Boolean});
const available=computed(()=>operationProgress(props.task,props.draft.operationIndex).available);
const summary=computed(()=>`${props.task.orderNumber} · ${props.task.products.map(x=>x.name).join('、')}\n${props.task.itemName}（${props.task.itemCode||'—'}）\n数量：${quantity(props.task.quantity)} ${props.task.unit}\n当前状态：${props.task.status==='done'?'生产完成':'生产中'}`);
</script>
<template>
 <div v-if="kind==='handoff'" class="pm-form-grid">
  <label class="pm-field pm-field-wide">交接任务<textarea v-validation-field="{ key: 'summary', value: summary }" :value="summary" readonly/></label>
  <label class="pm-field">交接时间<input v-validation-field="{ key: 'occurredAt', value: draft.occurredAt }" v-model="draft.occurredAt" type="datetime-local" required/></label>
  <label class="pm-field">交接人员<PlatformSearchSelect v-validation-field="{ key: 'recipientUserId', value: draft.recipientUserId }" v-model="draft.recipientUserId" :options="options" aria-label="交接接收人" :menu-z-index="180" :required="true"/></label>
  <label class="pm-field">检验结果<select v-validation-field="{ key: 'decision', value: draft.decision }" v-model="draft.decision"><template v-if="task.workshopCode==='sheet'"><option value="accept">检验通过</option><option value="rework">检验不通过，返工处理</option></template><option v-else value="accept">原检验环节已处理</option></select></label>
  <label class="pm-field">交接数量<input v-validation-field="{ key: [].join('.'), value: quantity(task.completedQuantity)+' '+task.unit }" :value="quantity(task.completedQuantity)+' '+task.unit" readonly/></label>
  <label class="pm-field pm-field-wide">交接/检验说明<textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" :required="draft.decision==='rework'" maxlength="2000"/></label>
  <p class="pm-field-wide pm-muted">{{task.workshopCode==='sheet'?'钣金车间交接检验不通过，将退回齐料待生产状态，生产工序需要重新操作。':'木工车间和装配车间的不合格返工沿用原检验环节处理；这里仅登记生产交接。'}}</p>
 </div>
 <template v-else>
  <p>第 {{task.cycle}} 轮 · {{task.operations[draft.operationIndex]}}</p>
  <div class="pm-form-grid">
   <label class="pm-field pm-field-wide">生产任务<textarea v-validation-field="{ key: 'summary', value: summary }" :value="summary" readonly/></label>
   <label class="pm-field">完成时间<input v-validation-field="{ key: 'occurredAt', value: draft.occurredAt }" v-model="draft.occurredAt" type="datetime-local" required/></label>
   <label class="pm-field">本次完成数量<input v-validation-field="{ key: 'quantity', value: draft.quantity }" v-model="draft.quantity" type="number" :max="enforceMaterials?available:undefined" :min="task.schedulingMode==='operation'?'0.000001':'1'" :step="task.schedulingMode==='operation'?'0.000001':'1'" placeholder="留空使用当前可交付剩余量"/></label>
   <label class="pm-field">完成人<PlatformSearchSelect v-validation-field="{ key: 'workerUserId', value: draft.workerUserId }" v-model="draft.workerUserId" :options="options" aria-label="报工完成人" :menu-z-index="180" :required="true"/></label>
   <template v-if="task.workshopCode==='assembly'">
    <label class="pm-field">计价方式<select v-validation-field="{ key: 'wageMode', value: draft.wageMode }" v-model="draft.wageMode"><option value="time">计时</option><option value="piece">计件</option></select></label>
    <label v-if="draft.wageMode==='time'" class="pm-field">工时<input v-validation-field="{ key: 'hours', value: draft.hours }" v-model="draft.hours" type="number" min="0.0001" step="0.0001" required/></label>
    <label class="pm-field">{{draft.wageMode==='time'?'小时单价':'计件单价'}}<input inputmode="decimal" data-money="true" v-validation-field="{ key: 'rate', value: draft.rate }" v-model="draft.rate" type="text" min="0" step="0.000001" required/></label>
   </template>
   <label class="pm-field pm-field-wide">备注<textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" maxlength="2000"/></label>
  </div>
 </template>
</template>
