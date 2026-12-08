<script setup>
import { computed } from "vue";

const props = defineProps({ count: { type: [Number, String], default: 0 } });
const actualCount = computed(() => Math.max(0, Math.floor(Number(props.count) || 0)));
const label = computed(() => actualCount.value > 99 ? "99+" : String(actualCount.value));
const description = computed(() => `${actualCount.value} 条未读处理记录`);
</script>

<template>
  <span class="task-unread-badge" role="img" :aria-label="description">{{ label }}</span>
</template>

<style scoped>
.task-unread-badge {
  display: inline-flex;
  flex: none;
  box-sizing: border-box;
  width: var(--task-unread-badge-size);
  min-width: var(--task-unread-badge-size);
  max-width: var(--task-unread-badge-size);
  height: var(--task-unread-badge-size);
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: var(--task-danger);
  color: var(--task-surface);
  font-size: var(--task-unread-badge-font-size);
  font-weight: 600;
  line-height: 1;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  pointer-events: none;
}
</style>
