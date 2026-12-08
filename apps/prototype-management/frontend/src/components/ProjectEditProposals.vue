<script setup>
import { computed, ref } from 'vue';
import PreviewProposalList from './PreviewProposalList.vue';

const props = defineProps({
  active: Boolean, disabled: Boolean, context: { type: Object, required: true },
  identityKey: String, read: { type: Function, required: true }, availability: String,
  process: { type: Function, required: true }, processDisabled: Boolean, processingId: String,
});
const emit = defineEmits(['open']);
const opened = ref(false), visited = ref(false), list = ref(null);
const visible = computed(() => props.active && opened.value);
const emptyMessage = computed(() => {
  if (props.availability === 'ready') return '当前编辑来源暂无关联提议。';
  if (props.availability === 'unavailable') return '暂无法确认当前编辑来源。';
  return '正在确认编辑来源…';
});

function toggle(event) {
  opened.value = event.currentTarget.open;
  if (opened.value) visited.value = true;
}

defineExpose({ refresh: () => list.value?.refresh(), focusRow: (id, action) => list.value?.focusRow(id, action) });
</script>

<template>
  <details class="project-edit-proposals" :inert="disabled || undefined" @toggle="toggle">
    <summary>提议列表</summary>
    <div v-if="visited && context.versionId" class="project-edit-proposals-list">
      <PreviewProposalList ref="list" :active="visible" :visible="visible" :disabled="disabled"
        :context="context" :identity-key="identityKey" :read="read" :process="process"
        :process-disabled="processDisabled" :processing-id="processingId" @open="(id, trigger) => emit('open', id, trigger)" />
    </div>
    <p v-else-if="opened" class="project-edit-proposals-empty" role="status">{{ emptyMessage }}</p>
  </details>
</template>

<style scoped>
.project-edit-proposals {
  flex-shrink: 0;
  border-bottom: 1px solid var(--mj-border, #e2e8f0);
}
.project-edit-proposals summary {
  padding: 8px 16px;
  color: var(--mj-text, #0f172a);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.project-edit-proposals summary:hover {
  background: var(--mj-surface-soft, #f8fafc);
}
.project-edit-proposals summary:focus-visible {
  outline: 2px solid var(--mj-primary, #2563eb);
  outline-offset: -2px;
}
.project-edit-proposals-list {
  height: min(18rem, 34vh);
}
.project-edit-proposals-empty {
  margin: 0;
  padding: 8px 16px 12px;
  color: var(--mj-muted, #64748b);
  font-size: 13px;
}
</style>
