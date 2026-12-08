<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, useId } from 'vue';
import { X } from '@lucide/vue';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
const props = defineProps({ title: String, subtitle: String, small: Boolean, busy: Boolean, suspended: Boolean, returnFocus: Object });
const emit = defineEmits(['close']);
const panel = ref(null), position = ref({});
const titleId = useId();
let drag = null;
function close() { if (!props.busy && !props.suspended) emit('close'); }
function keydown(event) {
  if (props.suspended || event.defaultPrevented || !panel.value?.contains(event.target)) return;
  if (event.key === 'Escape') { event.preventDefault(); event.stopImmediatePropagation(); close(); }
  if (event.key !== 'Tab') return;
  const controls = [...panel.value.querySelectorAll('button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),a[href],[contenteditable="true"],[tabindex]:not([tabindex="-1"])')].filter(node => node.getClientRects().length && !node.closest('[inert]'));
  const first = controls[0], last = controls.at(-1), active = document.activeElement;
  if (!first) { event.preventDefault(); panel.value.focus(); }
  else if (event.shiftKey && (active === first || active === panel.value)) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && (active === last || active === panel.value)) { event.preventDefault(); first.focus(); }
}
function startDrag(event) {
  if (event.button !== 0 || event.target.closest('button') || props.suspended) return;
  const rect = panel.value.getBoundingClientRect();
  drag = { id: event.pointerId, x: event.clientX, y: event.clientY, left: rect.left, top: rect.top };
  event.currentTarget.setPointerCapture(event.pointerId); event.preventDefault();
}
function moveDrag(event) {
  if (!drag || event.pointerId !== drag.id) return;
  position.value = { transform: 'none', left: `${Math.max(8, Math.min(innerWidth - panel.value.offsetWidth - 8, drag.left + event.clientX - drag.x))}px`, top: `${Math.max(8, Math.min(innerHeight - panel.value.offsetHeight - 8, drag.top + event.clientY - drag.y))}px` };
}
function stopDrag(event) { if (drag) event.currentTarget.releasePointerCapture?.(drag.id); drag = null; }
onMounted(async () => {
  window.addEventListener('keydown', keydown);
  await nextTick();
  if (!props.suspended) (panel.value?.querySelector('[data-autofocus], [contenteditable="true"]') || panel.value)?.focus();
});
onBeforeUnmount(() => {
  window.removeEventListener('keydown', keydown);
  const target = props.returnFocus;
  nextTick(() => {
    if (target?.isConnected && !target.closest('[inert]') && !target.matches(':disabled')) target.focus({ preventScroll: true });
    else document.querySelector('.mj-qa-overlay:not([inert]) [role="dialog"]')?.focus({ preventScroll: true });
  });
});
</script>

<template>
  <Teleport to="body">
    <div class="mj-qa-overlay fixed inset-0 z-[170]" data-crm-overlay-root :inert="suspended ? true : undefined" :aria-hidden="suspended ? 'true' : undefined">
      <div class="absolute inset-0 bg-slate-950/40" data-crm-overlay-backdrop v-backdrop-dismiss="close" />
      <section ref="panel" class="mj-qa-modal" :class="{ 'is-small': small }" :style="position" role="dialog" aria-modal="true" :aria-labelledby="titleId" :aria-busy="busy" tabindex="-1" @click.stop>
        <header class="mj-qa-modal-head" @pointerdown="startDrag" @pointermove="moveDrag" @pointerup="stopDrag" @pointercancel="stopDrag">
          <div><h2 :id="titleId" class="mj-qa-dialog-title">{{ title }}</h2><span v-if="subtitle">{{ subtitle }}</span></div>
          <button class="mj-qa-modal-close" type="button" :aria-label="`关闭${title}`" :disabled="busy" @click="close"><X class="h-4 w-4" /></button>
        </header>
        <div class="mj-qa-modal-body"><slot /></div>
        <footer class="mj-qa-modal-foot"><slot name="footer" /></footer>
      </section>
    </div>
  </Teleport>
</template>
