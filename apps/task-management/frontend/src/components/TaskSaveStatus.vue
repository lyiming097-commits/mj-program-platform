<script setup>
defineProps({ state: { type: Object, required: true }, showPending: { type: Boolean, default: true } });
defineEmits(["retry", "discard"]);
</script>

<template>
  <div v-if="state.error || (showPending && state.pendingCount)" class="task-save-status" data-ai-status="task.save">
    <span role="status" aria-live="polite" aria-atomic="true">{{ state.error ? `保存失败（${state.pendingCount}）` : state.retryAttempt ? `正在重试（${state.retryAttempt}/3）` : state.quietSaving ? '正在同步…' : `保存中（${state.pendingCount}）` }}</span>
    <template v-if="state.error">
      <button type="button" class="mvp-text-button" data-ai-action="task.save.retry" @click="$emit('retry')">重试</button>
      <button type="button" class="mvp-text-button" data-ai-action="task.save.discard" @click="$emit('discard')">{{ state.structurePendingCount ? '撤去预览并刷新' : '放弃修改' }}</button>
      <span class="task-save-error" role="alert">{{ state.error }}</span>
    </template>
  </div>
</template>

<style scoped>
.task-save-status { position: relative; display: flex; align-items: center; gap: 8px; margin-left: auto; padding: 0 12px; color: var(--mvp-muted, #64748b); font-size: 12px; font-weight: 400; }
.task-save-error { position: absolute; top: 100%; right: 0; z-index: 40; width: max-content; max-width: min(380px, 80vw); border: 1px solid var(--mvp-line, #dbe3ee); border-radius: 6px; background: var(--mvp-surface, #fff); padding: 8px 12px; box-shadow: 0 4px 12px #0f172a1a; color: var(--mvp-ink, #0f172a); }
</style>
