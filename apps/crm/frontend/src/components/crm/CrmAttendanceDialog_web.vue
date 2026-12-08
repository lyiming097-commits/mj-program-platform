<script setup>
import { nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';

const props = defineProps({ open: Boolean, suspended: Boolean, closeOnBackdrop: Boolean, closeOnEscape: Boolean, labelledBy: String, width: { type: String, default: '520px' } });
const emit = defineEmits(['close']);
const panel = ref(null);
let previousFocus;
function restoreFocus(target) {
  if (!target?.isConnected || target.closest('[inert]')) return;
  const focusTarget = target.matches(':disabled') ? target.closest('header')?.querySelector('button:not([disabled])') : target;
  focusTarget?.focus({ preventScroll: true });
}
const close = () => { if (!props.suspended && props.closeOnBackdrop) emit('close'); };
function keydown(event) {
  if (!props.open || props.suspended || event.defaultPrevented) return;
  if (event.key === 'Escape' && props.closeOnEscape) {
    event.preventDefault(); event.stopImmediatePropagation(); emit('close'); return;
  }
  if (event.key !== 'Tab') return;
  const controls = [...(panel.value?.querySelectorAll('button:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])') || [])].filter(el => el.getClientRects().length);
  const first = controls[0], last = controls.at(-1), active = document.activeElement;
  if (!first) { event.preventDefault(); panel.value?.focus(); }
  else if (event.shiftKey && (active === first || !panel.value.contains(active))) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && (active === last || !panel.value.contains(active))) { event.preventDefault(); first.focus(); }
}
watch(() => props.open, async open => {
  if (open) {
    previousFocus = document.activeElement;
    window.addEventListener('keydown', keydown);
    await nextTick();
    panel.value?.focus();
  } else {
    window.removeEventListener('keydown', keydown);
    const target = previousFocus;
    await nextTick();
    restoreFocus(target);
  }
}, { immediate: true });
onBeforeUnmount(() => {
  window.removeEventListener('keydown', keydown);
  const target = previousFocus;
  nextTick(() => restoreFocus(target));
});
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="attendance-dialog-overlay" data-crm-overlay-root :inert="suspended ? true : undefined" :aria-hidden="suspended ? 'true' : undefined">
      <div class="attendance-dialog-backdrop" data-crm-overlay-backdrop aria-hidden="true" v-backdrop-dismiss="close" />
      <section ref="panel" class="attendance-dialog-panel" data-crm-overlay-content :style="{ width }" role="dialog" aria-modal="true" :aria-labelledby="labelledBy" tabindex="-1" @click.stop><slot /></section>
    </div>
  </Teleport>
</template>

<style scoped>
.attendance-dialog-overlay{position:fixed;inset:0;z-index:170;display:flex;align-items:center;justify-content:center;padding:16px}
.attendance-dialog-backdrop{position:absolute;inset:0;background:rgb(15 23 42 / 40%)}
.attendance-dialog-panel{position:relative;display:flex;flex-direction:column;width:520px;max-width:100%;max-height:calc(100dvh - 32px);overflow:hidden;background:#fff;border:1px solid var(--mj-border,#e2e8f0);border-radius:12px;box-shadow:0 20px 40px rgb(15 23 42 / 16%);outline:none}
.attendance-dialog-panel :deep(.attendance-editor){height:auto;min-height:0;max-height:calc(100dvh - 32px)}
</style>
