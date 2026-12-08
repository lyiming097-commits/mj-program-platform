<script setup>
import { Boxes, TriangleAlert, Wallet } from "@lucide/vue";

import { formatCurrency, formatNumber, formatQuantityGroups } from "@/utils/formatters.js";

defineProps({
  metrics: { type: Object, required: true },
  warningEnabled: { type: Boolean, default: true },
  warningActive: { type: Boolean, default: false },
});

const emit = defineEmits(["toggle-warning"]);
</script>

<template>
  <section class="wm-inventory-metrics" aria-label="库存指标">
    <article class="wm-inventory-metric">
      <span class="wm-inventory-metric-icon"><Wallet class="h-5 w-5" /></span>
      <div><span>库存金额</span><strong>{{ formatCurrency(metrics.value) }}</strong><small>当前筛选结果</small></div>
    </article>
    <article class="wm-inventory-metric">
      <span class="wm-inventory-metric-icon blue"><Boxes class="h-5 w-5" /></span>
      <div><span>物料种数</span><strong>{{ metrics.materialCount }}<small> 种</small></strong><small>可用 {{ formatQuantityGroups(metrics.availableByUnit) }}</small></div>
    </article>
    <article class="wm-inventory-metric" :class="{ clickable: warningEnabled }">
      <span class="wm-inventory-metric-icon amber"><TriangleAlert class="h-5 w-5" /></span>
      <button v-if="warningEnabled" type="button" class="wm-link-button" @click="emit('toggle-warning')">{{ warningActive ? '取消预警筛选' : '查看预警 →' }}</button>
    </article>
  </section>
</template>
