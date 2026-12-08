<script setup>
import { computed, ref } from 'vue';
import { sheetCandidates } from '../../domain/production-task-sheet.js';
import { quantity } from '../../data/workshop-presentation.js';
import { useHorizontalTablePan } from '../../composables/useHorizontalTablePan.js';
import { useFilterDesktop } from '../../composables/useTableFilterDefinitions.js';
import { sheetGroups, productionSheetStatus } from '../../domain/production-sheet-groups.js';
import ProductionSheetGroupHeading from './ProductionSheetGroupHeading.vue';
import ProductionTaskSheetTotals from './ProductionTaskSheetTotals.vue';

const props = defineProps({ draft: Object, context: Object });
const desktop = useFilterDesktop(), tablePan = useHorizontalTablePan(() => desktop.value);
const rows = computed(() => sheetCandidates(props.context, props.draft));
const groups = computed(() => desktop.value ? sheetGroups(rows.value) : [{ key: 'mobile', lines: rows.value }]);
const collapsed = ref(new Set());
function toggleGroup(key) { const next = new Set(collapsed.value); next.has(key) ? next.delete(key) : next.add(key); collapsed.value = next; }
const selected = line => props.draft.lines.find(row => row.productionLineId === line.productionLineId);
function toggle(line, checked) {
  if (checked) props.draft.lines.push({ ...line, arrivalDate: null, dueDate: line.dueDate || '', remark: '' });
  else props.draft.lines = props.draft.lines.filter(row => row.productionLineId !== line.productionLineId);
}
</script>

<template>
  <section v-validation-field="{ key: 'lines', value: draft.lines, label: '生产明细' }" class="pm-info-section ws-document-materials" aria-label="生产明细">
    <div class="ws-document-section-heading"><h3>生产明细<span class="ws-document-mobile-count"> · 已选 {{ draft.lines.length }} 项</span></h3><span class="ws-document-desktop">共 {{ rows.length }} 项 · 已选 {{ draft.lines.length }} 项</span></div>
    <div class="ws-table-scroll ws-document-line-scroll" tabindex="0" role="region" aria-label="选择生产任务单明细"
      @pointerdown="tablePan.start" @pointermove="tablePan.move" @pointerup="tablePan.finish"
      @pointercancel="tablePan.finish" @click.capture="tablePan.intercept" @keydown="tablePan.keydown">
      <table class="ws-table ws-document-lines" aria-label="生产任务单可选明细">
        <colgroup><col class="ws-document-select-column"/><col class="ws-document-material-column"/><col class="ws-document-level-column"/><col class="ws-document-quantity-column"/><col class="ws-document-date-column"/><col class="ws-document-source-column"/><col class="ws-document-date-column"/><col class="ws-document-remark-column"/></colgroup>
        <thead><tr><th scope="col">选择</th><th scope="col">货品编码 / 品名 / 型号</th><th scope="col">层次</th><th scope="col">订单数量</th><th scope="col">到料时间</th><th scope="col" class="ws-document-source-column">生产任务单号</th><th scope="col">纳期</th><th scope="col">备注</th></tr></thead>
        <tbody v-for="group in groups" :key="group.key">
          <tr v-if="desktop" class="ws-document-group"><td colspan="8"><ProductionSheetGroupHeading :group="group" :expanded="!collapsed.has(group.key)" :selected-count="group.lines.filter(line => selected(line)).length" @toggle="toggleGroup(group.key)"/></td></tr>
          <tr v-for="line in group.lines" v-show="!collapsed.has(group.key)" :key="line.productionLineId" :data-production-line="line.productionLineId" @pm-validation-reveal="collapsed.delete(group.key)" :class="{'ws-document-line-selected': Boolean(selected(line)), 'ws-document-current-line': context.focusLineIds?.includes(line.productionLineId)}">
            <td><input type="checkbox" :aria-label="'选择生产明细 '+line.itemCode+' '+line.productionNumber" :checked="Boolean(selected(line))" @change="toggle(line,$event.target.checked)"/></td>
            <td><strong>{{ line.itemName }}</strong><small>{{ line.itemCode }} / {{ line.model }}</small><small class="ws-document-production-ref"><span>生产单</span> {{ line.productionNumber }} · {{ productionSheetStatus(line) }}</small><small v-if="desktop && line.sourceProducts?.length > 1">{{ line.sourceProducts.map(product => product.name).join('、') }}</small><small v-if="desktop && context.focusLineIds?.includes(line.productionLineId)">当前部件</small></td>
            <template v-if="selected(line)">
              <td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(selected(line)),'levelPath'].join('.'), value: selected(line).levelPath, identity: selected(line) }" v-model="selected(line).levelPath" aria-label="BOM层次" maxlength="255"/></td>
              <td>{{ quantity(selected(line).quantity) }} {{ selected(line).unit }}</td>
              <td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(selected(line)),'arrivalDate'].join('.'), value: selected(line).arrivalDate, identity: selected(line) }" v-model="selected(line).arrivalDate" aria-label="到料时间" type="date"/></td>
              <td class="ws-document-source-column">{{ selected(line).productionNumber }}</td>
              <td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(selected(line)),'dueDate'].join('.'), value: selected(line).dueDate, identity: selected(line) }" v-model="selected(line).dueDate" aria-label="明细纳期" type="date" required/></td>
              <td><textarea v-validation-field="{ key: ['lines',draft.lines.indexOf(selected(line)),'remark'].join('.'), value: selected(line).remark, identity: selected(line) }" v-model="selected(line).remark" aria-label="明细备注" rows="2" maxlength="2000"/></td>
            </template>
            <template v-else><td>{{ line.levelPath || '—' }}</td><td>{{ quantity(line.quantity) }} {{ line.unit }}</td><td>—</td><td class="ws-document-source-column">{{ line.productionNumber }}</td><td>{{ line.dueDate || '—' }}</td><td>—</td></template>
          </tr>
        </tbody>
      </table>
    </div>
    <ProductionTaskSheetTotals v-if="desktop" :lines="rows" :selected-lines="draft.lines"/>
    <p v-if="!rows.length" class="pm-muted">本订单没有可编制的生产草稿或当前车间的有效生产明细。</p>
  </section>
</template>
