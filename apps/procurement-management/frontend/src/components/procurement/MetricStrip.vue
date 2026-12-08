<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

defineProps({ items: { type: Array, default: () => [] } });
const emit = defineEmits(["select"]);
</script>
<template>
  <div class="pm-metrics">
    <ProcurementDisabledHint v-for="item in items" :key="item.id || item.label" :disabled="!item.clickable" reason="该统计项仅用于展示，不支持点击筛选。"><button type="button" class="pm-metric" :class="{ 'is-clickable': item.clickable, active: item.active }" :disabled="!item.clickable" :aria-pressed="item.clickable ? Boolean(item.active) : undefined" @click="emit('select', item.id)">
      <span :class="{ 'pm-metric-label': item.icon }"><component :is="item.icon" v-if="item.icon" :size="16" aria-hidden="true" />{{ item.label }}</span>
      <strong :class="item.tone ? `pm-text-${item.tone}` : ''">{{ item.value }}<span v-if="item.unit" class="pm-metric-unit">{{ item.unit }}</span></strong>
      <small v-if="item.note">{{ item.note }}</small>
    </button></ProcurementDisabledHint>
  </div>
</template>

<style scoped>
.pm-metric-label { display: inline-flex; align-items: center; gap: 6px; }
.pm-metric-label > svg { flex: 0 0 auto; }
.pm-metric-unit { margin-left: 5px; color: var(--mj-muted); font-size: 12px; font-weight: 400; }
</style>
