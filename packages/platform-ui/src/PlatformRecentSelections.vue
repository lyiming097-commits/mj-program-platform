<script setup>
defineProps({
  label: { type: String, required: true },
  items: { type: Array, default: () => [] },
  modelValue: { type: [String, Number], default: "" },
  disabled: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
});
defineEmits(["select", "retry"]);
</script>

<template>
  <div class="platform-recent-selections" role="group" :aria-label="`最近填写的${label}`">
    <span class="platform-recent-selections-label">最近填写</span>
    <span v-if="loading" role="status">加载中…</span>
    <template v-else-if="error">
      <span role="status">记录加载失败</span>
      <button type="button" :disabled="disabled" :aria-label="`重新加载最近填写的${label}`" @click="$emit('retry')">重试</button>
    </template>
    <template v-else>
      <button
        v-for="item in items.slice(0, 3)"
        :key="item.value"
        type="button"
        :disabled="disabled"
        :title="item.label"
        :aria-label="`填入${label}：${item.label}`"
        :aria-pressed="String(modelValue) === String(item.value)"
        @click="$emit('select', item)"
      >{{ item.label }}</button>
      <span v-if="!items.length">暂无记录</span>
    </template>
  </div>
</template>

<style scoped>
.platform-recent-selections {
  display: none;
  --recent-gap: var(--mj-choice-gap, 6px);
  --recent-height: var(--mj-choice-height, 26px);
  gap: var(--recent-gap);
  margin-top: var(--recent-gap);
  min-width: 0;
  color: var(--mj-muted, #64748b);
  font-size: var(--mj-caption-size, 12px);
  line-height: 1.5;
}
@media (min-width: 768px) {
  .platform-recent-selections { display: flex; flex-wrap: wrap; align-items: center; }
}
.platform-recent-selections-label { flex-shrink: 0; }
.platform-recent-selections button {
  min-width: 0;
  max-width: 100%;
  min-height: var(--recent-height);
  padding: 0 var(--mj-choice-padding, 10px);
  border: 1px solid var(--mj-border, #e2e8f0);
  border-radius: var(--mj-choice-radius, 6px);
  background: var(--mj-surface, #fff);
  color: var(--mj-body, #475569);
  font: inherit;
  overflow-wrap: anywhere;
  cursor: pointer;
}
.platform-recent-selections button:hover:not(:disabled),
.platform-recent-selections button[aria-pressed="true"] {
  color: var(--mj-primary, #2563eb);
  border-color: var(--mj-primary, #2563eb);
  background: var(--mj-primary-soft, #eff6ff);
}
.platform-recent-selections button:focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: 2px; }
.platform-recent-selections button:disabled { cursor: not-allowed; opacity: .55; }
</style>
