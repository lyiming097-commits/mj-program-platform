<script setup>
import {LockKeyhole,TriangleAlert,ArrowRight} from '@lucide/vue';
import {hours,execution,schedule} from './aps-domain.js';
defineProps({task:Object,busy:Boolean,readOnly:Boolean});
const emit=defineEmits(['action']);
</script>
<template>
 <div v-if="task" class="aps-gantt-properties">
  <section class="aps-inspector-block"><h3>{{task.name}}</h3><p class="aps-caption">{{task.code||'无货品编码'}} · {{task.workshopName}}</p>
   <dl class="aps-properties">
    <div v-for="link in task.sheetRefs||[]" :key="link.lineId"><dt>{{link.kind==='assembly'?'装配任务单':'生产任务单'}}</dt><dd>{{link.number}}<small>{{link.productionNumber}}</small></dd></div>
    <div v-if="!task.sheetRefs?.length"><dt>历史执行任务</dt><dd>{{task.taskNumber||task.id}}</dd></div>
    <div><dt>订单</dt><dd>{{task.orderNumber||'—'}}</dd></div>
    <div><dt>生产数量</dt><dd>{{task.quantity}} {{task.unit}}</dd></div>
    <div><dt>产品交期</dt><dd>{{task.due||'未设置'}}</dd></div>
    <div><dt>预计齐料日</dt><dd>{{task.materialReadyDate||'未明确'}}</dd></div>
    <div><dt>材料状态</dt><dd>{{task.materialState||'待核对'}}</dd></div>
    <div><dt>剩余人时</dt><dd>{{hours(task.remainingHours)}}{{task.remainingHours==null?'':' 人时'}}</dd></div>
   </dl>
  </section>
  <section class="aps-inspector-block"><h3>计划安排</h3><div class="aps-actions"><span class="aps-tag aps-tag-blue">{{schedule[task.scheduleState]}}</span><span class="aps-tag aps-tag-gray">{{execution[task.executionState]}}</span><span class="aps-tag" :class="task.priority===2?'aps-tag-amber':'aps-tag-gray'">{{['普通','优先','紧急'][task.priority]}}</span><LockKeyhole v-if="task.locked" :size="14" aria-label="已锁定"/></div>
   <dl class="aps-properties"><div><dt>计划开始</dt><dd>{{task.start||'待排程'}}</dd></div><div><dt>计划结束</dt><dd>{{task.end||'待排程'}}</dd></div></dl>
   <p v-if="task.draftChanged" class="aps-caption">生效日期 {{task.effectivePlan?.start||'未排'}} 至 {{task.effectivePlan?.end||'未排'}}</p>
   <p v-if="readOnly||task.scheduleBlockedReason" class="aps-caption">{{readOnly?'已发布方案只读，请选择或新建草案。':task.scheduleBlockedReason}}</p>
   <button class="pm-button pm-primary aps-full-button" type="button" :disabled="busy||readOnly||!task.canSchedule" @click="emit('action','schedule',task)">{{task.inDraft?'调整草案':'加入草案'}}</button>
  </section>
  <section class="aps-inspector-block"><h3>任务风险</h3><p v-for="risk in task.risks" :key="risk" class="aps-risk"><TriangleAlert :size="14"/> {{risk}}</p><p v-if="!task.risks?.length" class="aps-caption">当前未发现风险。</p></section>
  <section v-if="task.dependencies?.length" class="aps-inspector-block"><h3>前后道关联</h3><button v-for="item in task.dependencies" :key="item.id" class="pm-link aps-dependency" type="button" @click="emit('action','locate',item)">{{item.relation==='predecessor'?'前道':'后道'}} · {{item.workshopName}} · {{item.start||'未排程'}}<ArrowRight :size="13"/></button></section>
  <div class="aps-inspector-block"><button class="pm-button aps-full-button" type="button" :disabled="busy" @click="emit('action','detail',task)">查看任务详情</button></div>
 </div>
</template>
