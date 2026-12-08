<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { Plus } from '@lucide/vue';

const props = defineProps({
  label: { type: String, required: true },
  disabled: Boolean,
  boundary: Object,
});
const anchor = ref(null), trigger = ref(null), popup = ref(null);
const open = ref(false);
const menuId = `${useId()}-actions`;
const items = () => [...(popup.value?.querySelectorAll('[role="menuitem"]:not(:disabled), [role="menuitemradio"]:not(:disabled)') || [])];

function close(restoreFocus = false) {
  if (!open.value) return;
  open.value = false;
  if (restoreFocus) void nextTick(() => trigger.value?.focus({ preventScroll: true }));
}
function dismissPopup() {
  if (!open.value) return false;
  close(true);
  return true;
}
async function toggle() {
  if (props.disabled) return;
  if (open.value) { close(); return; }
  open.value = true;
  await nextTick();
  items()[0]?.focus();
}
function menuKeys(event) {
  if (event.key === 'Tab') {
    trigger.value?.focus({ preventScroll: true });
    close();
    return;
  }
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    dismissPopup();
    return;
  }
  const enabled = items(), index = enabled.indexOf(document.activeElement);
  if (!enabled.length) return;
  let next;
  if (event.key === 'ArrowDown') next = (index + 1) % enabled.length;
  else if (event.key === 'ArrowUp') next = (index - 1 + enabled.length) % enabled.length;
  else if (event.key === 'Home') next = 0;
  else if (event.key === 'End') next = enabled.length - 1;
  if (next !== undefined) {
    event.preventDefault();
    enabled[next]?.focus();
  }
}
function outside(event) {
  if (open.value && !(props.boundary || anchor.value)?.contains(event.target)) close();
}
watch(() => props.disabled, disabled => { if (disabled) close(); });
onMounted(() => document.addEventListener('pointerdown', outside, true));
onBeforeUnmount(() => document.removeEventListener('pointerdown', outside, true));
defineExpose({ close, dismissPopup });
</script>

<template>
  <div ref="anchor" class="composer-menu-anchor" @keydown.esc="open && menuKeys($event)">
    <button ref="trigger" type="button" class="composer-plus" :aria-label="label" :title="label"
      aria-haspopup="menu" :aria-expanded="open" :aria-controls="open ? menuId : undefined"
      :disabled="disabled" @click="toggle"><Plus :size="22" aria-hidden="true"/></button>
    <div v-if="open" :id="menuId" ref="popup" role="menu" :aria-label="label"
      class="proposal-composer-menu" data-composer-popup @keydown="menuKeys">
      <slot :close="close"/>
    </div>
  </div>
</template>

<style scoped>
.composer-menu-anchor { position: relative; flex: none; }
.composer-plus {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--composer-control, 32px);
  height: var(--composer-control, 32px);
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: var(--mj-muted, #64748b);
  cursor: pointer;
}
.composer-plus:hover, .composer-plus[aria-expanded="true"] { background: var(--mj-primary-soft, #eff6ff); color: var(--mj-primary, #2563eb); }
.composer-plus:disabled { opacity: .45; cursor: not-allowed; }
.composer-plus:focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: 2px; }
.proposal-composer-menu {
  position: absolute;
  z-index: 10;
  bottom: calc(100% + 8px);
  left: 0;
  width: 190px;
  max-height: 45vh;
  overflow: auto;
  border: 1px solid var(--mj-border, #e2e8f0);
  border-radius: 12px;
  background: var(--mj-surface, #fff);
  padding: 5px;
  box-shadow: 0 8px 30px #0f172a20;
}
.proposal-composer-menu :deep(button) {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  padding: 9px 10px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: inherit;
  text-align: left;
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}
.proposal-composer-menu :deep(button:hover), .proposal-composer-menu :deep(button:focus-visible) { background: var(--mj-primary-soft, #eff6ff); outline: none; }
.proposal-composer-menu :deep(button:disabled) { opacity: .45; cursor: not-allowed; }
</style>
