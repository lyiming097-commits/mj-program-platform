<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import { Search, X } from '@lucide/vue';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
import { vFloatingLayer } from './floatingLayerDirective.js';

const props = defineProps({ modal: Boolean, kind: String, disabled: Boolean, suspended: Boolean, layerBinding: Object, returnFocus: Object });
const emit = defineEmits(['close']);
const panel = ref(null);
const title = () => props.kind === 'departments' ? '添加部门' : '添加人员';
let disposed = false;
function close() { if (!props.disabled && !props.suspended) emit('close'); }
function ownsFocus() {
  if (!props.modal || props.suspended || !panel.value) return false;
  const layer = element => {
    let value = 0;
    for (let node = element; node; node = node.parentElement) value = Math.max(value, parseInt(getComputedStyle(node).zIndex, 10) || 0);
    return value;
  };
  return ![...document.querySelectorAll('[aria-modal="true"]')].some(dialog => dialog !== panel.value
    && dialog.getClientRects().length && !dialog.closest('[inert]') && layer(dialog) > layer(panel.value));
}
function handleKeydown(event) {
  if (!ownsFocus()) return;
  if (event.key === 'Escape') { event.preventDefault(); event.stopImmediatePropagation(); close(); return; }
  if (event.key === 'Tab') {
    const items = [...panel.value.querySelectorAll('button:not(:disabled), input:not(:disabled), [tabindex="0"]')]
      .filter(element => element.tabIndex >= 0 && element.getClientRects().length);
    const first = items[0] || panel.value, last = items.at(-1) || panel.value;
    if (!panel.value.contains(document.activeElement) || document.activeElement === panel.value || (event.shiftKey ? document.activeElement === first : document.activeElement === last)) {
      event.preventDefault(); (event.shiftKey ? last : first).focus();
    }
    return;
  }
  const target = event.target;
  if (props.disabled || !panel.value.contains(target) || !target.matches('input[type="search"], [data-people-option]')) return;
  const options = [...panel.value.querySelectorAll('[data-people-option]:not(:disabled)')];
  if (!options.length) return;
  if (event.key === 'Enter') { event.preventDefault(); (target.matches('[data-people-option]') ? target : options[0]).click(); return; }
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  const index = options.indexOf(target);
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? options.length - 1
    : index < 0 ? (event.key === 'ArrowDown' ? 0 : options.length - 1)
      : (index + (event.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length;
  options[next].focus({ preventScroll: true }); options[next].scrollIntoView({ block: 'nearest' });
}
onMounted(async () => {
  if (!props.modal) return;
  window.addEventListener('keydown', handleKeydown, true);
  await nextTick();
  if (!disposed && !props.suspended) (panel.value?.querySelector('input[type="search"]') || panel.value)?.focus();
});
onBeforeUnmount(() => {
  disposed = true;
  window.removeEventListener('keydown', handleKeydown, true);
  const target = props.returnFocus;
  if (props.modal) nextTick(() => { if (target?.isConnected && !target.closest('[inert]')) target.focus({ preventScroll: true }); });
});
</script>

<template>
  <div v-if="!modal" class="border-t border-slate-100 p-2"><slot name="search" /><slot /></div>
  <Teleport v-else to="body">
    <div class="people-picker-backdrop" v-floating-layer="layerBinding" v-backdrop-dismiss="close" :inert="suspended ? true : undefined" :aria-hidden="suspended ? 'true' : undefined">
      <section ref="panel" class="people-picker-dialog" :class="{ 'people-picker-departments': kind === 'departments' }" role="dialog" aria-modal="true" :aria-label="title()" tabindex="-1" @click.stop>
        <header class="people-picker-header"><h2>{{ title() }}</h2><button type="button" class="people-picker-close" :aria-label="`关闭${title()}`" :disabled="disabled" @click="close"><X :size="20" /></button></header>
        <div class="people-picker-search"><Search :size="16" aria-hidden="true" /><slot name="search" /></div>
        <div class="people-picker-body"><slot /></div>
        <footer class="people-picker-footer"><button type="button" :disabled="disabled" @click="close">完成</button></footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.people-picker-backdrop {
  --people-picker-width: 560px; --people-picker-height: 560px; --people-picker-dept-width: 760px; --people-picker-dept-height: 640px;
  --people-picker-inset: 16px; --people-picker-gap: 12px; --people-picker-control: 36px;
  --people-picker-surface: var(--mj-surface, #fff); --people-picker-line: var(--mj-border, #e2e8f0);
  --people-picker-text: var(--mj-text, #0f172a); --people-picker-muted: var(--mj-text-muted, #64748b); --people-picker-primary: var(--mj-primary, #2563eb);
  position: fixed; inset: 0; display: flex; align-items: center; justify-content: center; padding: var(--people-picker-inset); background: rgb(15 23 42 / 40%);
  font-size: 14px; line-height: 1.5; color: var(--people-picker-text);
}
.people-picker-dialog { display: flex; flex-direction: column; width: var(--people-picker-width); height: var(--people-picker-height); max-width: 100%; max-height: calc(100dvh - var(--people-picker-inset) * 2); min-width: 0; overflow: hidden; border-radius: 8px; background: var(--people-picker-surface); box-shadow: 0 20px 25px rgb(15 23 42 / 15%); outline: none; }
.people-picker-departments { width: var(--people-picker-dept-width); height: var(--people-picker-dept-height); }
.people-picker-header { display: flex; align-items: center; justify-content: space-between; gap: var(--people-picker-gap); border-bottom: 1px solid var(--people-picker-line); padding: var(--people-picker-gap) var(--people-picker-inset); }
.people-picker-header h2 { margin: 0; font-size: 16px; font-weight: 600; }
.people-picker-close { display: grid; place-items: center; width: var(--people-picker-control); height: var(--people-picker-control); border-radius: 8px; color: var(--people-picker-muted); }
.people-picker-close:hover { background: #f1f5f9; }
.people-picker-search { display: flex; align-items: center; gap: 8px; flex-shrink: 0; margin: var(--people-picker-gap) var(--people-picker-inset); border: 1px solid var(--people-picker-line); border-radius: 8px; padding: 0 var(--people-picker-gap); color: var(--people-picker-muted); }
.people-picker-search:focus-within { border-color: var(--people-picker-primary); box-shadow: 0 0 0 2px #dbeafe; }
.people-picker-search :slotted(input) { border: 0; padding: 0; height: var(--people-picker-control); box-shadow: none; }
.people-picker-body { flex: 1; min-height: 0; overflow: auto; padding: 0 var(--people-picker-gap) var(--people-picker-gap); }
.people-picker-footer { display: flex; justify-content: flex-end; flex-shrink: 0; border-top: 1px solid var(--people-picker-line); padding: var(--people-picker-gap) var(--people-picker-inset); }
.people-picker-footer button { min-height: var(--people-picker-control); border-radius: 8px; padding: 0 var(--people-picker-inset); background: var(--people-picker-primary); color: white; font-size: 13px; font-weight: 500; }
.people-picker-dialog button:disabled { opacity: .5; cursor: not-allowed; }
.people-picker-dialog :focus-visible { outline: 2px solid var(--people-picker-primary); outline-offset: 2px; }
.people-picker-search :slotted(input:focus-visible) { outline: none; }
</style>
