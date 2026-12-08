<script setup>
import { computed, ref } from 'vue';
import { quantity } from '../../data/workshop-presentation.js';
import { sheetGroups, productionSheetStatus } from '../../domain/production-sheet-groups.js';
import { useFilterDesktop } from '../../composables/useTableFilterDefinitions.js';
import ProductionSheetGroupHeading from './ProductionSheetGroupHeading.vue';
import ProductionTaskSheetTotals from './ProductionTaskSheetTotals.vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import { pendingProductionLines } from '../../domain/production-sheet-issue.js';
const props = defineProps({ lines: Array, focusLineIds: Array, canIssue: Boolean, busy: Boolean });
defineEmits(['issue']);
const desktop = useFilterDesktop(), collapsed = ref(new Set());
const groups = computed(() => desktop.value ? sheetGroups(props.lines) : [{ key: 'mobile', lines: props.lines }]);
function toggle(key) { const next = new Set(collapsed.value); next.has(key) ? next.delete(key) : next.add(key); collapsed.value = next; }
</script>
<template>
  <section class="pm-info-section ws-document-preview-region"><h3>生产内容</h3>
    <div class="ws-table-scroll" tabindex="0" aria-label="生产任务单明细"><table class="ws-table ws-document-preview"><thead><tr><th>序</th><th>层次</th><th>货品编码</th><th>品名</th><th>型号</th><th>单位</th><th>订单数量</th><th>到料时间</th><th>生产任务单号</th><th>纳期</th><th>备注</th></tr></thead>
      <tbody v-for="group in groups" :key="group.key">
        <tr v-if="desktop" class="ws-document-group"><td colspan="11"><div class="ws-document-group-heading"><ProductionSheetGroupHeading :group="group" :expanded="!collapsed.has(group.key)" @toggle="toggle(group.key)"/>
          <ProcurementDisabledHint v-if="canIssue && pendingProductionLines(group.lines).length" :disabled="busy" reason="正在办理生产任务，请稍候。"><button type="button" class="pm-button pm-small" :aria-label="`一键下达 ${group.name}`" :disabled="busy" @click="$emit('issue', { name: group.name, lines: pendingProductionLines(group.lines) })">一键下达</button></ProcurementDisabledHint>
        </div></td></tr>
        <tr v-for="line in group.lines" v-show="!collapsed.has(group.key)" :key="line.id || line.productionLineId" :data-production-line="line.productionLineId" :class="{'ws-document-current-line': focusLineIds?.includes(line.productionLineId)}">
          <td>{{ line.lineNo }}</td><td>{{ line.levelPath || '—' }}</td><td>{{ line.itemCode }}</td>
          <td>{{ line.itemName }}<small v-if="desktop">{{ productionSheetStatus(line) }}</small><small v-if="desktop && focusLineIds?.includes(line.productionLineId)">当前部件</small><small v-if="desktop && line.sourceProducts?.length > 1">{{ line.sourceProducts.map(product => product.name).join('、') }}</small></td>
          <td>{{ line.model || '—' }}</td><td>{{ line.unit }}</td><td>{{ quantity(line.quantity) }}</td><td>{{ line.arrivalDate || '—' }}</td><td>{{ line.productionNumber }}</td><td>{{ line.dueDate }}</td><td>{{ line.remark || '—' }}</td>
        </tr>
      </tbody>
    </table></div>
    <ProductionTaskSheetTotals v-if="desktop" :lines="lines" :selected-lines="lines"/>
  </section>
</template>
