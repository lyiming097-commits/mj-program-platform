<script setup>
import {computed} from 'vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import {quantity,dateTime,operationProgress,currentOperationIndex,reportProblem} from '../../data/workshop-presentation.js';
import '../../styles/workshop-process-axis.css';

const props=defineProps({task:{type:Object,required:true},node:Number,canExecute:Boolean,busy:Boolean});
const emit=defineEmits(['select','action']);
const steps=computed(()=>props.task.operations||[]);
const progress=computed(()=>operationProgress(props.task,props.node));
function nodeStatus(index){
 const progress=operationProgress(props.task,index);
 if(progress.done)return {label:'已完成',className:'done'};
 if(progress.materialBlocked)return {label:'待领料',className:'pending'};
 if(progress.completed>0||index===currentOperationIndex(props.task))return {label:'进行中',className:'running'};
 return {label:'待推进',className:'pending'};
}
const handoff=computed(()=>props.node===steps.value.length-1&&props.task.status==='done');
const reason=computed(()=>{
 if(props.busy)return '正在处理，请稍候';
 if(!props.canExecute)return '当前岗位没有生产办理权限';
 if(props.task.readOnly)return '历史记录仅可查看';
 if(props.task.status==='handed_off')return '该任务已完成交接';
 if(handoff.value)return '';
 if(progress.value.done)return '本工序已完成';
 return reportProblem(props.task,props.node);
});
const actionText=computed(()=>props.task.status==='handed_off'?'已移交':handoff.value?'完成移交':progress.value.done?'已完成':props.node<steps.value.length-1?'完成并流转到'+steps.value[props.node+1]:'登记生产完成');
const period=computed(()=>props.task.plannedDate&&props.task.plannedEndDate?props.task.plannedDate+' 至 '+props.task.plannedEndDate:'计划日期未填写完整');
function scroll(event){
 if(event.target!==event.currentTarget||!['ArrowLeft','ArrowRight'].includes(event.key))return;
 event.preventDefault();event.currentTarget.scrollLeft+=event.key==='ArrowRight'?120:-120;
}
</script>
<template>
 <section class="ws-task-process" :aria-label="`${task.itemName} 工序详情`" :data-task-id="task.id">
  <header class="ws-task-process-heading"><strong>{{task.itemName}}</strong><span>{{task.itemCode||'无编码'}} · {{quantity(task.quantity)}} {{task.unit}}</span></header>
  <p v-if="!steps.length" class="ws-empty">该任务未记录工序。</p>
  <template v-else>
   <div class="ws-process-axis-scroll" tabindex="0" aria-label="任务工序" @keydown="scroll">
    <ol class="ws-process-axis" :style="{'--ws-process-count':steps.length}">
     <li v-for="(step,i) in steps" :key="`${i}:${step}`">
      <ProcurementDisabledHint  :disabled="busy" reason="正在办理或读取数据，请稍候再操作。"><button type="button" class="ws-process-node" :class="{'ws-active':node===i}" :aria-pressed="node===i" :disabled="busy" :style="{'--ws-node-progress':`${operationProgress(task,i).percent}%`}" :title="`${step}：${quantity(task.operationTotals?.[i]||0)} / ${quantity(task.quantity)} ${task.unit} · ${nodeStatus(i).label}`" @click="emit('select',i)">
       <span class="ws-axis-progress">{{operationProgress(task,i).percent}}%</span>
       <strong class="ws-axis-name">{{step}}</strong>
       <small class="ws-axis-status" :class="nodeStatus(i).className">{{nodeStatus(i).label}}</small>
      </button></ProcurementDisabledHint>
     </li>
    </ol>
   </div>
   <div class="ws-operation-detail" :aria-label="`${steps[node]}办理内容`">
    <dl>
     <div><dt>排单时间</dt><dd>{{period}}</dd></div>
     <div><dt>{{steps[node]}}状态</dt><dd>{{progress.status}}</dd></div>
     <div><dt>完成数量</dt><dd>{{quantity(task.operationTotals?.[node]||0)}} / {{quantity(task.quantity)}} {{task.unit}}</dd></div>
     <div v-if="task.materialReadiness?.required"><dt>本工序可报工</dt><dd>{{quantity(progress.available)}} {{task.unit}}</dd></div>
    </dl>
    <p v-if="progress.materialBlocked" class="pm-inline-warning" role="status">{{reason}}</p>
    <ProcurementDisabledHint :disabled="Boolean(reason)" :reason="reason">
     <button type="button" class="pm-button pm-primary pm-small" :disabled="Boolean(reason)" @click="emit('action',handoff?'handoff':'report',{task,index:node})">{{actionText}}</button>
    </ProcurementDisabledHint>
   </div>
  </template>
 </section>
</template>
