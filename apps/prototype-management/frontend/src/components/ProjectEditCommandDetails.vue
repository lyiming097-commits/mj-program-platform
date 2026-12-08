<script setup>
import { DialogClose, DialogContent, DialogDescription, DialogOverlay, DialogPortal, DialogRoot, DialogTitle } from 'reka-ui';

defineProps({ open: Boolean, status: Array });
const emit = defineEmits(['close', 'close-auto-focus']);
</script>

<template>
  <DialogRoot :open="open" @update:open="value => { if (!value) emit('close'); }">
    <DialogPortal>
      <DialogOverlay class="fixed inset-0 z-[var(--mj-layer-confirm,220)] bg-black/40" />
      <DialogContent aria-modal="true" class="assistant-ui-surface command-details"
        @close-auto-focus="emit('close-auto-focus', $event)" @pointer-down-outside.prevent>
        <DialogTitle>编辑会话状态</DialogTitle>
        <DialogDescription class="sr-only">当前编辑来源与在线构建进度</DialogDescription>
        <div class="command-details-body">
          <dl>
            <div v-for="item in status" :key="item.label">
              <dt>{{ item.label }}</dt><dd>{{ item.value }}</dd>
            </div>
          </dl>
        </div>
        <footer><DialogClose class="command-details-button">关闭</DialogClose></footer>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>

<style scoped>
.command-details {
  position: fixed;
  inset: 50% auto auto 50%;
  transform: translate(-50%, -50%);
  z-index: calc(var(--mj-layer-confirm, 220) + 1);
  width: min(560px, calc(100vw - 32px));
  max-height: min(660px, calc(100dvh - 48px));
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 16px;
  border: 1px solid var(--mj-border);
  border-radius: var(--mj-radius, 10px);
  background: var(--mj-surface, white);
  color: var(--mj-text);
  box-shadow: var(--mj-shadow-popover, 0 8px 24px rgb(15 23 42 / 14%));
  overflow-wrap: anywhere;
}
.command-details :is(h2, h3) { font-weight: 600; }
.command-details-body { min-height: 0; overflow: auto; overscroll-behavior: contain; }
.command-details-body > * + * { margin-top: 8px; }
.command-details dl > div { padding: 8px 0; border-bottom: 1px solid var(--mj-border); }
.command-details dl > div:last-child { border-bottom: 0; }
.command-details dl > div { display: grid; grid-template-columns: 6em minmax(0, 1fr); gap: 8px; }
.command-details dt { color: var(--mj-muted); }
.command-details footer { display: flex; justify-content: flex-end; }
.command-details-button { min-height: 32px; padding: 4px 12px; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius, 6px); }
.command-details-button:hover { background: var(--mj-surface-soft, #f8fafc); }
</style>
