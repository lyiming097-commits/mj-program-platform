<script setup>
import { computed } from 'vue';
import { quantity } from '../../data/workshop-presentation.js';
import { useHorizontalTablePan } from '../../composables/useHorizontalTablePan.js';
import { pendingAssemblyLines } from '../../domain/task-sheet-presentation.js';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
const props = defineProps({ sheet:Object,canIssue:Boolean,busy:Boolean });
const emit=defineEmits(['dispatch']);
const pan=useHorizontalTablePan(()=>true);
const groups=computed(()=>{
  const rows=new Map(),pending=new Set(pendingAssemblyLines(props.sheet).map(line=>line.id));
  for(const line of props.sheet.lines){
    const key=line.taskProductId||line.id;
    if(!rows.has(key))rows.set(key,{key,name:line.specificationSnapshot.name,lines:[],pending:[]});
    rows.get(key).lines.push(line);
    if(pending.has(line.id))rows.get(key).pending.push(line.id);
  }
  return [...rows.values()];
});
</script>
<template>
 <section class="pm-info-section ws-document-information"><h3>任务信息</h3>
  <dl class="ws-document-information-grid ws-task-sheet-readonly"><div v-for="[key,label,value] in [['order','订单编号',sheet.orderNumber],['contract','合同名称',sheet.contractName],['date','制单日期',sheet.documentDate],['leader','组长',sheet.leaderName],['compiler','任务单编制',sheet.compilerName]]" :key="key" :class="'ws-document-'+key"><dt>{{label}}</dt><dd>{{value||'未填写'}}</dd></div></dl>
  <dl class="ws-task-sheet-choices"><div><dt>任务类型</dt><dd>{{({standard:'标准',custom:'定制',sample:'样品'})[sheet.taskType]}}</dd></div><div><dt>生产用途</dt><dd>{{sheet.purposes.join('、')}}</dd></div><div v-if="sheet.groupName"><dt>历史装配小组</dt><dd>{{sheet.groupName}}</dd></div></dl>
 </section>
 <section class="pm-info-section ws-document-preview-region"><div class="ws-document-section-heading"><h3>产品明细</h3><span>共 {{sheet.lines.length}} 项</span></div>
  <div class="ws-table-scroll" tabindex="0" role="region" aria-label="装配任务单明细" @pointerdown="pan.start" @pointermove="pan.move" @pointerup="pan.finish" @pointercancel="pan.finish" @click.capture="pan.intercept" @keydown="pan.keydown">
   <table class="ws-table ws-document-preview" aria-label="装配任务单明细表"><thead><tr><th scope="col">序</th><th scope="col">产品 / 编码 / 型号</th><th scope="col">层次</th><th scope="col">数量</th><th scope="col">到料日期</th><th scope="col">纳期</th><th scope="col">备注</th></tr></thead>
    <tbody v-for="group in groups" :key="group.key">
     <tr v-if="canIssue&&group.pending.length" class="ws-document-group"><td colspan="7"><div class="ws-document-group-heading"><strong>{{group.name}}</strong><ProcurementDisabledHint :disabled="busy" reason="正在办理装配任务，请稍候。"><button type="button" class="pm-button pm-small" :aria-label="`下发装配分组 ${group.name}`" :disabled="busy" @click="emit('dispatch',group.pending)">下发本组</button></ProcurementDisabledHint></div></td></tr>
     <tr v-for="line in group.lines" :key="line.id"><td>{{sheet.lines.indexOf(line)+1}}</td><td><strong>{{line.specificationSnapshot.name}}</strong><small>{{line.specificationSnapshot.code}}<template v-if="line.specificationSnapshot.model"> · {{line.specificationSnapshot.model}}</template></small><small v-if="line.productionNumber">生产单 {{line.productionNumber}}</small></td><td>{{line.levelPath||'—'}}</td><td>{{quantity(line.quantity)}} {{line.specificationSnapshot.unit}}</td><td>{{line.arrivalState==='ready'?'已齐备':line.arrivalDate||'—'}}</td><td>{{line.dueDate||'—'}}</td><td>{{line.remark||'—'}}</td></tr>
    </tbody>
   </table>
  </div>
 </section>
 <section class="pm-info-section ws-document-note"><h3>其他说明</h3><p class="ws-document-notes">{{sheet.notes||'未填写'}}</p></section>
</template>
