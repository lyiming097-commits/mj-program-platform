<script setup>
import { computed } from 'vue';
import { supplyStockDependencies } from '../../domain/outsourcing-stock.js';
import { formatStockQuantity as format } from '../../domain/stock-quantity.js';
const props = defineProps({ ui: Object });
const dependencies = computed(() => supplyStockDependencies(props.ui.run, props.ui.draft.parts || []));
</script>

<template>
  <div v-if="dependencies.length" class="pm-inline-warning" role="status" aria-label="上级委外库存抵扣">
    所选分支依赖的上级库存将一并保存：
    <span v-for="(line, index) in dependencies" :key="line.id">{{ index ? '；' : '' }}{{ line.itemName }}（{{ line.itemCode }}）{{ format(line.stock) }} {{ line.unit }}</span>。下级供料按剩余加工量计算。
  </div>
</template>
