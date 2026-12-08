<script setup>
import { computed } from 'vue';
import CrmWorkLogVisitDateFilter from './CrmWorkLogVisitDateFilter_web.vue';

const props = defineProps({ modelValue: { type: String, default: '' }, periods: { type: Array, default: () => [] } });
const emit = defineEmits(['update:modelValue']);
const year = computed(() => props.modelValue.slice(0, 4));
const month = computed(() => props.modelValue.slice(5, 7).replace(/^0/, ''));
const yearOptions = computed(() => [...new Set(props.periods.map(period => String(period.year)))].sort().reverse().map(value => ({ value, label: value })));
const monthOptions = computed(() => props.periods.filter(period => String(period.year) === year.value)
  .sort((a, b) => a.month - b.month).map(period => ({ value: String(period.month), label: String(period.month) })));
function selectMonth(value) { emit('update:modelValue', value ? `${year.value}-${value.padStart(2, '0')}` : year.value); }
</script>

<template>
  <div class="work-log-date-columns" role="group" aria-label="日志日期筛选">
    <CrmWorkLogVisitDateFilter :model-value="year" :options="yearOptions" label="日志年份" placeholder="年" @update:model-value="emit('update:modelValue', $event)" />
    <CrmWorkLogVisitDateFilter :model-value="month" :options="monthOptions" label="日志月份" placeholder="月" :disabled="!year" @update:model-value="selectMonth" />
  </div>
</template>

<style scoped>
.work-log-date-columns { display:grid; grid-template-columns:76px 56px; justify-content:center; align-items:center; gap:4px; }
</style>
