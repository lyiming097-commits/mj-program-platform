<script setup>
import { computed, useId } from "vue";
const props = defineProps({
  count: { type: Number, default: null },
  descriptionId: { type: String, default: "" },
  unit: { type: String, default: "个任务" },
  description: { type: String, default: "" },
  loading: Boolean,
  error: Boolean,
});
const generatedId = useId();
const valid = computed(() => Number.isSafeInteger(props.count) && props.count >= 0);
const text = computed(() => props.loading ? "数量更新中" : props.error ? "数量加载失败，请重试"
  : props.description || (valid.value ? `${props.count} ${props.unit}` : "数量加载中"));
</script>

<template>
  <span class="pd-filter-count-badge" aria-hidden="true" :title="text" :aria-busy="loading || undefined" :data-count="!loading && !error && valid ? count : undefined">
    <span aria-hidden="true">{{ loading || !valid && !error ? '…' : error ? '—' : count }}</span><span :id="descriptionId || generatedId" class="pd-filter-count-description">{{ text }}</span>
  </span>
</template>

<style scoped>
.pd-filter-count-badge {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  min-width: 22px;
  height: 18px;
  margin-inline-start: auto;
  border-radius: 999px;
  background: #e2e8f0;
  padding: 0 5px;
  color: #475569;
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  line-height: 1;
  white-space: nowrap;
}
.pd-filter-count-description { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
</style>
