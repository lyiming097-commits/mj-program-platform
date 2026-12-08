<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { Ellipsis, Trash2 } from '@lucide/vue';

const props = defineProps({ disabled: Boolean });
const emit = defineEmits(['delete']);
const menuId = `order-detail-actions-${useId()}`;
const trigger = ref(null), menu = ref(null), deleteButton = ref(null);
const open = ref(false), position = ref({});
function place() {
  if (!open.value || !trigger.value) return;
  const rect = trigger.value.getBoundingClientRect();
  const width = menu.value?.offsetWidth || 160;
  const height = menu.value?.offsetHeight || 44;
  position.value = {
    left: `${Math.max(8, Math.min(rect.right - width, window.innerWidth - width - 8))}px`,
    top: `${rect.bottom + height + 8 > window.innerHeight ? Math.max(8, rect.top - height - 4) : rect.bottom + 4}px`,
  };
}
function close(restore = false) {
  open.value = false;
  if (restore) trigger.value?.focus({ preventScroll: true });
}
async function show() {
  if (props.disabled) return;
  open.value = true;
  place();
  await nextTick();
  place();
  deleteButton.value?.focus({ preventScroll: true });
}
function triggerKey(event) {
  if (['ArrowDown', 'ArrowUp'].includes(event.key)) { event.preventDefault(); show(); }
}
function menuKey(event) {
  if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close(true); }
  else if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) { event.preventDefault(); deleteButton.value?.focus(); }
  else if (event.key === 'Tab') {
    event.preventDefault();
    event.stopPropagation();
    // The menu is teleported outside the modal. Keep both Tab directions in
    // the drawer, including Shift+Tab when the trigger is its first control.
    const drawer = trigger.value?.closest('[role="dialog"]');
    const controls = [...(drawer?.querySelectorAll('button:not([disabled]), input:not([disabled]):not([type="hidden"]), textarea:not([disabled]), a[href], [tabindex="0"]') || [])]
      .filter(element => element.getClientRects().length && !element.closest('[inert]'));
    const current = controls.indexOf(trigger.value);
    const target = controls[(current + (event.shiftKey ? -1 : 1) + controls.length) % controls.length] || trigger.value;
    close();
    nextTick(() => target?.focus({ preventScroll: true }));
  }
}
function outside(event) {
  if (!menu.value?.contains(event.target) && !trigger.value?.contains(event.target)) close();
}
async function remove() {
  close(true);
  await nextTick();
  emit('delete');
}
watch(() => props.disabled, value => { if (value) close(); });
onMounted(() => {
  document.addEventListener('pointerdown', outside, true);
  window.addEventListener('resize', place);
  document.addEventListener('scroll', place, true);
});
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', outside, true);
  window.removeEventListener('resize', place);
  document.removeEventListener('scroll', place, true);
});
</script>

<template>
  <button ref="trigger" type="button" class="secondary-button inline-flex items-center gap-1.5" data-ai-action="sales-order.actions.open" aria-haspopup="menu" :aria-expanded="open" :aria-controls="open ? menuId : undefined" :disabled="disabled" @click="open ? close() : show()" @keydown="triggerKey"><Ellipsis class="h-4 w-4" aria-hidden="true" />更多操作</button>
  <Teleport to="body">
    <div v-if="open" :id="menuId" ref="menu" class="order-detail-action-menu" :style="position" role="menu" aria-label="订单更多操作" @keydown="menuKey">
      <button ref="deleteButton" type="button" role="menuitem" data-ai-action="sales-order.delete.open" class="flex w-full items-center gap-2 rounded px-3 py-2 text-left text-sm text-red-600 hover:bg-red-50 focus:bg-red-50 focus:outline-none" @click="remove"><Trash2 class="h-4 w-4" aria-hidden="true" />删除</button>
    </div>
  </Teleport>
</template>

<style scoped>
.order-detail-action-menu { position: fixed; z-index: var(--layer-popover, 1500); min-width: 160px; border: 1px solid var(--color-border, #e2e8f0); border-radius: 6px; padding: 4px; background: white; box-shadow: 0 8px 24px rgb(15 23 42 / 14%); }
</style>
