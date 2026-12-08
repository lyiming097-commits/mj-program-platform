<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { ref, watch } from 'vue';
import '../../styles/execution-axis.css';
import { shortAxisDate } from '../../domain/execution-schedule.js';
const props=defineProps({nodes:Array,active:String,readonly:Boolean,timeline:Boolean});const emit=defineEmits(['change']);
const timelineRef = ref(null);
const timelineNodeWidth = 100;
const timelineNodeGap = 6;
const progress = node => node.skipped ? 100 : Math.min(100, Math.max(0, Number(node.percent) || 0));
const scheduleTone = node => node.timingClass || (node.deltaDays > 0 ? 'urgent' : 'ok');
function revealSelectedNode() {
 const container = timelineRef.value;
 const selected = container?.querySelector('.pm-timeline-node.active');
 if (!selected || !container.clientWidth) return;
 const viewport = container.getBoundingClientRect();
 const node = selected.getBoundingClientRect();
 if (node.left < viewport.left || node.right > viewport.left + container.clientWidth) {
  container.scrollLeft += node.left - viewport.left - (container.clientWidth - node.width) / 2;
 }
}
watch([timelineRef, () => props.active, () => props.nodes?.map(node => node.id).join('|')], revealSelectedNode, { flush: 'post' });
</script>
<template>
 <div v-if="timeline" ref="timelineRef" class="pm-execution-timeline" role="region" aria-label="采购执行流程轴" tabindex="0" :style="{'--pm-axis-count':nodes.length,'--pm-axis-node-width':`${timelineNodeWidth}px`,'--pm-axis-node-gap':`${timelineNodeGap}px`,'--pm-axis-min-width':`${nodes.length*timelineNodeWidth+Math.max(0,nodes.length-1)*timelineNodeGap}px`}">
  <div class="pm-axis-schedule-row" aria-label="节点计划时间">
   <span v-for="node in nodes" :key="node.id" :class="scheduleTone(node)" :title="`${node.label}：开始 ${node.plannedStart||'未定'}，截止 ${node.deadline||'未定'}`">
    <small>{{node.axisScheduleText||`${shortAxisDate(node.plannedStart)}-${shortAxisDate(node.deadline)}`}}</small>
    <strong>{{node.axisScheduleDelta??(node.deltaDays==null?'--':node.deltaDays>0?`+${node.deltaDays}`:node.deltaDays)}}</strong>
   </span>
  </div>
  <div class="pm-timeline-nodes">
   <ProcurementDisabledHint v-for="(node,index) in nodes" :key="node.id" :disabled="readonly" reason="当前为只读订单流程进度，请返回任务执行详情切换节点。"><button type="button" class="pm-timeline-node" :class="{'has-next':index<nodes.length-1,active:active===node.id,passed:node.skipped||node.percent===100||node.state==='done',processing:node.percent!==100&&node.state==='current',reviewing:node.id==='intake_approval'&&progress(node)<100&&node.state!=='done',waiting:!node.skipped&&node.percent!==100&&node.state!=='current'&&node.state!=='done'}" :style="{'--pm-node-progress':`${progress(node)}%`}" :aria-current="active===node.id?'step':undefined" :aria-label="`${node.label} ${node.skipped?'无需装配':node.informational?'来源信息':`${node.percent}%`}`" :aria-disabled="readonly||undefined" :disabled="readonly" @click="!readonly&&emit('change',node.id)">
    <span class="pm-timeline-status" :title="node.axisStatusNote||node.axisStatusLabel||node.status">{{node.axisStatusLabel||node.status}}</span>
    <span class="pm-timeline-dot" aria-hidden="true"></span>
    <span class="pm-timeline-label">{{node.label}}</span>
    <span class="pm-timeline-timing" :class="node.axisTimingClass" :title="node.axisTimingNote">{{node.axisTimingLabel||node.timingLabel}}</span>
   </button></ProcurementDisabledHint>
  </div>
 </div>
 <div v-else class="pm-flow-axis" aria-label="采购执行流程轴">
 <div class="pm-axis-schedule-row" aria-label="节点计划时间"><span v-for="node in nodes" :key="node.id" :class="node.timingClass" :title="`${node.label}：开始 ${node.plannedStart||'未定'}，截止 ${node.deadline||'未定'}`"><small>{{node.axisScheduleText||`${shortAxisDate(node.plannedStart)}-${shortAxisDate(node.deadline)}`}}</small><strong>{{node.axisScheduleDelta??(node.deltaDays==null?'--':node.deltaDays>0?`+${node.deltaDays}`:node.deltaDays)}}</strong></span></div>
 <ProcurementDisabledHint v-for="node in nodes" :key="node.id" :disabled="readonly" reason="当前为只读订单流程进度，请返回任务执行详情切换节点。"><button type="button" :class="{active:active===node.id,passed:node.skipped||node.percent===100||node.state==='done',processing:node.percent!==100&&node.state==='current',waiting:!node.skipped&&node.percent!==100&&node.state!=='current'&&node.state!=='done'}" :aria-current="active===node.id?'step':undefined" :aria-label="`${node.label} ${node.skipped?'无需装配':node.informational?'来源信息':`${node.percent}%`}`" :aria-disabled="readonly||undefined" :disabled="readonly" @click="!readonly&&emit('change',node.id)"><span>{{node.skipped?'—':node.informational?'—':node.percent===100?'✓':`${node.percent}%`}}</span><div class="pm-flow-node-label">{{node.label}}<small>{{node.axisStatusLabel||node.status}}</small><small :class="node.axisTimingClass" :title="node.axisTimingNote">{{node.axisTimingLabel||node.timingLabel}}</small><small v-if="node.date">{{node.date}}</small></div></button></ProcurementDisabledHint>
 </div>
</template>
