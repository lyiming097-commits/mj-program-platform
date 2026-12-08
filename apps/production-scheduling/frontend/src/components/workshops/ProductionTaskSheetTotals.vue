<script setup>
import { computed } from 'vue';
import { sheetTotals } from '../../domain/production-sheet-groups.js';
import { quantity } from '../../data/workshop-presentation.js';
const props = defineProps({ lines: Array, selectedLines: Array });
const totals = computed(() => sheetTotals(props.lines, props.selectedLines));
</script>
<template>
  <div v-if="totals.length" class="ws-document-totals ws-document-desktop" aria-label="同部件数量合计">
    <h4>同部件数量合计</h4>
    <div class="ws-table-scroll" tabindex="0" role="region" aria-label="同部件数量合计表">
      <table class="ws-table"><thead><tr><th>部件 / 规格</th><th>工艺</th><th>纳期</th><th>候选数量</th><th>已选数量</th></tr></thead>
        <tbody><tr v-for="row in totals" :key="row.key"><td><strong>{{ row.itemName }}</strong><small>{{ row.itemCode }} / {{ row.model || '—' }}</small></td>
          <td>{{ row.processName }}</td><td>{{ row.dueDate || '—' }}</td><td>{{ quantity(row.candidateQuantity) }} {{ row.unit }}</td><td>{{ quantity(row.selectedQuantity) }} {{ row.unit }}</td></tr></tbody>
      </table>
    </div>
  </div>
</template>
