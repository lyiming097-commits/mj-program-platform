<script setup>
import { MessageSquareText, SquarePen } from '@lucide/vue';
defineProps({ active: Boolean, disabled: Boolean });
defineEmits(['toggle']);
</script>
<template>
  <button type="button" class="project-edit-mode-button" data-preview-mode-toggle :disabled="disabled"
    :title="active ? '切换到提议模式' : '切换到编辑模式'" @click="$emit('toggle', !active, $event.currentTarget)">
    <MessageSquareText v-if="active" :size="15" aria-hidden="true"/><SquarePen v-else :size="15" aria-hidden="true"/>
    {{ active ? '提议模式' : '编辑模式' }}
  </button>
</template>
<style scoped>
.project-edit-mode-button{display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;gap:6px;height:32px;min-height:32px;padding:0 10px;border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--mj-control-radius,8px);background:var(--mj-surface,#fff);color:var(--mj-body,#475569);font:inherit;font-size:13px;cursor:pointer}
.project-edit-mode-button:hover{background:var(--mj-surface-soft,#f8fafc)}
.project-edit-mode-button:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:2px}
.project-edit-mode-button:disabled{opacity:.45;cursor:not-allowed}
</style>
