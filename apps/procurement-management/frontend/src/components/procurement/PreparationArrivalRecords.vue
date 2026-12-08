<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { computed } from 'vue';
const props = defineProps({ records: { type: Array, default: () => [] }, total: Number, unit: String, finished: Boolean });
const arrivals = computed(() => {
 let cumulative = 0;
 const rows = props.records.filter(record => props.finished || Number(record.quantity) > 0).map((record, index) => {
  cumulative += Number(record.quantity || 0);
  return { ...record, sequence: index + 1, completed: record.completedQty ?? cumulative, remaining: record.remainingQty ?? Math.max(0, Number(props.total || 0) - cumulative) };
 });
 return props.finished ? rows.reverse() : rows;
});
</script>
<template>
 <section class="pm-preparation-records" aria-label="到货记录">
  <h4>到货记录</h4>
  <ol v-if="arrivals.length" class="pm-activity">
   <li v-for="record in arrivals" :key="record.warehouseDocumentId || record.sequence">
    <strong>第{{record.sequence}}次 · {{record.actualArrivalAt || record.time || '未填写时间'}}</strong>
    <span>本次到货 {{ formatDecimal(record.quantity || 0) }} {{record.quantityUnit || unit}}；累计 {{ formatDecimal(record.completed) }} {{record.quantityUnit || unit}}；剩余 {{ formatDecimal(record.remaining) }} {{record.quantityUnit || unit}}</span>
    <small>{{record.by}} · {{record.savedAt || record.time}}<template v-if="record.warehouseNo"> · {{record.warehouseNo}}</template></small>
   </li>
  </ol>
  <p v-else class="pm-muted">暂无到货记录。</p>
 </section>
</template>
