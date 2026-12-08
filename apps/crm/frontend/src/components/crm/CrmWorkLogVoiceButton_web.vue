<script setup>
import { Mic } from '@lucide/vue';
</script>

<template>
  <button type="button" class="worklog-voice-button" title="语音问答暂不可用" disabled>
    <Mic :size="16" aria-hidden="true" />语音录入
  </button>
</template>

<style scoped>
.worklog-voice-button {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-height: 28px;
  padding: 3px 7px;
  border: 1px solid var(--mj-border, #dbe4ee);
  border-radius: 4px;
  background: var(--mj-surface, #fff);
  color: var(--mj-primary, #2563eb);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  opacity: .45;
}
</style>
