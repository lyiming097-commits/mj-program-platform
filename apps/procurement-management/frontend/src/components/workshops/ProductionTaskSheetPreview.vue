<script setup>
import ProductionArrivalValue from './ProductionArrivalValue.vue';
import { computed, ref } from 'vue';
import { quantity } from '../../data/workshop-presentation.js';
import { sheetGroups, productionSheetStatus } from '../../domain/production-sheet-groups.js';

import ProductionSheetGroupHeading from './ProductionSheetGroupHeading.vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import { pendingProductionLines } from '../../domain/production-sheet-issue.js';
const props = defineProps({ lines: Array, focusLineIds: Array, canIssue: Boolean, busy: Boolean });
defineEmits(['issue']);
const collapsed = ref(new Set());
const groups = computed(() => (sheetGroups(props.lines)));
function toggle(key) { const next = new Set(collapsed.value); next.has(key) ? next.delete(key) : next.add(key); collapsed.value = next; }
</script>
<template>
  <section class="pm-info-section ws-document-preview-region"><div class="ws-document-section-heading"><h3>生产明细</h3><span>共 {{lines.length}} 项</span></div>
    <div class="ws-table-scroll" tabindex="0" aria-label="生产任务单明细"><table class="ws-table ws-document-preview" aria-label="生产任务单明细表"><thead><tr><th scope="col">序</th><th scope="col">物料 / 编码 / 型号</th><th scope="col">层次</th><th scope="col">数量</th><th scope="col">到料日期</th><th scope="col">纳期</th><th scope="col">备注</th></tr></thead>
      <tbody v-for="group in groups" :key="group.key">
        <tr  class="ws-document-group"><td colspan="7"><div class="ws-document-group-heading"><ProductionSheetGroupHeading :group="group" :expanded="!collapsed.has(group.key)" @toggle="toggle(group.key)"/>
          <ProcurementDisabledHint v-if="canIssue && pendingProductionLines(group.lines).length" :disabled="busy" reason="正在办理生产任务，请稍候。"><button type="button" class="pm-button pm-small" :aria-label="`一键下达 ${group.name}`" :disabled="busy" @click="$emit('issue', { name: group.name, lines: pendingProductionLines(group.lines) })">下发本组</button></ProcurementDisabledHint>
        </div></td></tr>
        <tr v-for="line in group.lines" v-show="!collapsed.has(group.key)" :key="line.id || line.productionLineId" :data-production-line="line.productionLineId" :class="{'ws-document-current-line': focusLineIds?.includes(line.productionLineId)}">
          <td>{{ line.lineNo }}</td>
          <td><strong>{{ line.itemName }}</strong><small>{{ line.itemCode }}<template v-if="line.model"> · {{line.model}}</template></small><small>生产单 {{line.productionNumber}} · {{ productionSheetStatus(line) }}</small><small v-if="(focusLineIds?.includes(line.productionLineId))">当前部件</small><small v-if="(line.sourceProducts?.length > 1)">{{ line.sourceProducts.map(product => product.name).join('、') }}</small></td>
          <td>{{ line.levelPath || '—' }}</td><td>{{ quantity(line.quantity) }} {{line.unit}}</td><td><ProductionArrivalValue :line="line"/></td><td>{{ line.dueDate }}</td><td>{{ line.remark || '—' }}</td>
        </tr>
      </tbody>
    </table></div>
  </section>
</template>
