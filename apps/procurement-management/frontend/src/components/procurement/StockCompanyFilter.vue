<script setup>
import { computed } from 'vue';
import ProcurementFilterControl from './ProcurementFilterControl.vue';
import { warehouseCompanyOptions } from '../../domain/stock-company-scope.js';
const props = defineProps({ modelValue: String, companies: Array });
const emit = defineEmits(['update:modelValue']);
const options = computed(() => warehouseCompanyOptions(props.companies));
</script>

<template>
  <label class="pm-stock-company-filter">
    <span>仓储公司</span>
    <ProcurementFilterControl type="search-select" :model-value="modelValue" :options="options" aria-label="仓储公司"
      :clearable="false" size="filter" @update:model-value="emit('update:modelValue', $event)" />
  </label>
</template>

<style scoped>
.pm-stock-company-filter { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; min-width: 0; max-width: 100%; margin: 0; }
.pm-stock-company-filter > span { white-space: nowrap; color: var(--mj-muted); font-size: 12px; }
.pm-stock-company-filter > .pm-filter-control { width: 230px; max-width: 100%; }
.pm-stock-company-filter { flex-wrap: nowrap; }
</style>
