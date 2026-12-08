<script setup>
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
import ProductionArrivalValue from './ProductionArrivalValue.vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import { computed, ref } from 'vue';
import { sheetCandidates } from '../../domain/production-task-sheet.js';
import { quantity } from '../../data/workshop-presentation.js';
import { useHorizontalTablePan } from '../../composables/useHorizontalTablePan.js';

import { sheetGroups, productionSheetStatus } from '../../domain/production-sheet-groups.js';
import ProductionSheetGroupHeading from './ProductionSheetGroupHeading.vue';
import ProductionTaskSheetTotals from './ProductionTaskSheetTotals.vue';

const props = defineProps({ draft: Object, context: Object });
const tablePan = useHorizontalTablePan(() => true);
const rows = computed(() => sheetCandidates(props.context, props.draft));
const groups = computed(() => (sheetGroups(rows.value)));
const collapsed = ref(new Set());
const batchDueDate = ref(''), dateMessage = ref('');
function applyDueDate() {
  if (!batchDueDate.value || !props.draft.lines.length) return;
  props.draft.lines.forEach(line => { line.dueDate = batchDueDate.value; });
  dateMessage.value = `已为 ${props.draft.lines.length} 条明细填写交期，仍可逐行调整。`;
}
function toggleGroup(key) { const next = new Set(collapsed.value); next.has(key) ? next.delete(key) : next.add(key); collapsed.value = next; }
const selected = line => props.draft.lines.find(row => row.productionLineId === line.productionLineId);
function toggle(line, checked) {
  if (checked) props.draft.lines.push({ ...line, arrivalDate: line.arrivalDate || null, dueDate: line.dueDate || '', remark: '' });
  else props.draft.lines = props.draft.lines.filter(row => row.productionLineId !== line.productionLineId);
}
const selection = useListRangeSelection(() => groups.value.filter(group => !collapsed.value.has(group.key)).flatMap(group => group.lines), {
  key: line => line.productionLineId,
  selected: line => Boolean(selected(line)),
  update: toggle,
  scope: () => [props.draft, props.draft.taskId],
});
</script>

<template>
  <section v-validation-field="{ key: 'lines', value: draft.lines, label: '生产明细' }" class="pm-info-section ws-document-materials" aria-label="生产明细">
    <div class="ws-document-section-heading"><h3>生产明细<span class="pm-required" aria-hidden="true"> *</span></h3><span class="ws-document-desktop">共 {{ rows.length }} 项 · 已选 {{ draft.lines.length }} 项</span></div>
    <div v-if="context.batchSelection" class="ws-document-batch-date">
      <label class="pm-field">批量交期<input v-model="batchDueDate" type="date" aria-label="批量明细交期"/></label>
      <ProcurementDisabledHint :disabled="!batchDueDate||!draft.lines.length" :reason="!batchDueDate?'请先填写批量交期。':'请先选择生产明细。'"><button class="pm-button pm-small" type="button" :disabled="!batchDueDate||!draft.lines.length" @click="applyDueDate">应用到已选明细</button></ProcurementDisabledHint>
      <span v-if="dateMessage" class="pm-muted" role="status">{{dateMessage}}</span>
    </div>
    <div class="ws-table-scroll ws-document-line-scroll" tabindex="0" role="region" aria-label="选择生产任务单明细"
      @pointerdown="tablePan.start" @pointermove="tablePan.move" @pointerup="tablePan.finish"
      @pointercancel="tablePan.finish" @click.capture="tablePan.intercept" @keydown="tablePan.keydown">
      <table class="ws-table ws-document-lines" aria-label="生产任务单可选明细">
        <colgroup><col class="ws-document-select-column"/><col class="ws-document-material-column"/><col class="ws-document-level-column"/><col class="ws-document-quantity-column"/><col class="ws-document-date-column"/><col class="ws-document-date-column"/><col class="ws-document-remark-column"/></colgroup>
        <thead><tr><th scope="col">选择</th><th scope="col">货品编码 / 品名 / 型号</th><th scope="col">层次</th><th scope="col">订单数量</th><th scope="col">到料日期</th><th scope="col">纳期<span class="pm-required" aria-hidden="true"> *</span></th><th scope="col">备注</th></tr></thead>
        <tbody v-for="group in groups" :key="group.key">
          <tr  class="ws-document-group"><td colspan="7"><ProductionSheetGroupHeading :group="group" :expanded="!collapsed.has(group.key)" :selected-count="group.lines.filter(line => selected(line)).length" @toggle="toggleGroup(group.key)"/></td></tr>
          <tr v-for="line in group.lines" v-show="!collapsed.has(group.key)" :key="line.productionLineId" :data-production-line="line.productionLineId" @pm-validation-reveal="collapsed.delete(group.key)" :class="{'ws-document-line-selected': Boolean(selected(line)), 'ws-document-current-line': context.focusLineIds?.includes(line.productionLineId)}">
            <td><input type="checkbox" :aria-label="'选择生产明细 '+line.itemCode+' '+line.productionNumber" :checked="Boolean(selected(line))" v-bind="selection.bind(line)"/></td>
            <td><strong>{{ line.itemName }}</strong><small>{{ line.itemCode }} / {{ line.model }}</small><small class="ws-document-production-ref"><span>生产单</span> {{ line.productionNumber }} · {{ productionSheetStatus(line) }}</small><small v-if="(line.sourceProducts?.length > 1)">{{ line.sourceProducts.map(product => product.name).join('、') }}</small><small v-if="(context.focusLineIds?.includes(line.productionLineId))">当前部件</small></td>
            <template v-if="selected(line)">
              <td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(selected(line)),'levelPath'].join('.'), value: selected(line).levelPath, identity: selected(line) }" v-model="selected(line).levelPath" aria-label="BOM层次" maxlength="255"/></td>
              <td>{{ quantity(selected(line).quantity) }} {{ selected(line).unit }}</td>
              <td><ProductionArrivalValue :line="line"/></td>

              <td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(selected(line)),'dueDate'].join('.'), value: selected(line).dueDate, identity: selected(line) }" v-model="selected(line).dueDate" aria-label="明细纳期" type="date" required/></td>
              <td><textarea v-validation-field="{ key: ['lines',draft.lines.indexOf(selected(line)),'remark'].join('.'), value: selected(line).remark, identity: selected(line) }" v-model="selected(line).remark" aria-label="明细备注" rows="1" maxlength="2000"/></td>
            </template>
            <template v-else><td>{{ line.levelPath || '—' }}</td><td>{{ quantity(line.quantity) }} {{ line.unit }}</td><td><ProductionArrivalValue :line="line"/></td><td>{{ line.dueDate || '—' }}</td><td>—</td></template>
          </tr>
        </tbody>
      </table>
    </div>
    <ProductionTaskSheetTotals  :lines="rows" :selected-lines="draft.lines"/>
    <p v-if="!rows.length" class="pm-muted">本订单没有可编制的生产草稿或当前车间的有效生产明细。</p>
  </section>
</template>

<style scoped>
.ws-document-batch-date { display:flex; align-items:center; flex-wrap:wrap; gap:8px 12px; margin:8px 0; }
.ws-document-batch-date .pm-field { display:flex; align-items:center; gap:8px; }
.ws-document-batch-date input { max-width:160px; }
.ws-document-batch-date .pm-muted { font-size:12px; }
</style>
