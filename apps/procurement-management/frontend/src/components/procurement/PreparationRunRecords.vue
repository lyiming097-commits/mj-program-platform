<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
defineProps({ records: { type: Array, default: () => [] } });
</script>
<template>
 <section v-if="records.length" class="pm-preparation-records" aria-label="历史执行登记">
  <h4>历史执行登记</h4>
  <ol class="pm-activity"><li v-for="(record,index) in [...records].reverse()" :key="index"><strong>{{record.by}} · {{record.time}}</strong><span><template v-if="record.conclusion">检验结论：{{record.conclusion}}；</template>本次数量：{{ formatDecimal(record.quantity || 0) }}<template v-if="record.note">；{{record.note}}</template></span><small v-if="record.files?.length">附件：{{record.files.map(file=>typeof file==='string'?file:file.name).join('、')}}</small></li></ol>
 </section>
</template>
