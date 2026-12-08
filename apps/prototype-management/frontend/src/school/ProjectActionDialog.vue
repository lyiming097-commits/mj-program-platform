<script setup>
import { nextTick, onBeforeUnmount, ref, useId, watch } from 'vue';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
const props = defineProps({ open: Boolean, title: String, message: String, confirmText: String, confirmTone: { type: String, default: 'danger' }, verificationText: { type: String, default: '' }, busy: Boolean, error: String, suspended: Boolean, confirmDisabled: Boolean, initialFocus: Function, dialogRole: { type: String, default: 'alertdialog' } });
const emit = defineEmits(['cancel', 'confirm']);
const id = useId(), panel = ref(null), cancelButton = ref(null), value = ref('');
let previousFocus;
function cancel() { if (!props.busy && !props.suspended) emit('cancel'); }
function confirm() { if (!props.busy && !props.suspended && !props.confirmDisabled && (!props.verificationText || value.value === props.verificationText)) emit('confirm', value.value); }
function keydown(event) {
  if (!props.open || props.suspended) return;
  if (event.key === 'Escape') { event.preventDefault(); event.stopImmediatePropagation(); cancel(); }
  if (event.key !== 'Tab') return;
  const fields = [...panel.value.querySelectorAll('button:not(:disabled), input:not(:disabled)')];
  const first = fields[0], last = fields.at(-1), active = document.activeElement;
  if (!first) { event.preventDefault(); panel.value.focus(); }
  else if (event.shiftKey && (active === first || !panel.value.contains(active))) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && (active === last || !panel.value.contains(active))) { event.preventDefault(); first.focus(); }
}
watch(() => props.open, async open => {
  if (open) { value.value = ''; previousFocus = document.activeElement; window.addEventListener('keydown', keydown, true); await nextTick(); (props.initialFocus?.() || cancelButton.value)?.focus(); }
  else { window.removeEventListener('keydown', keydown, true); await nextTick(); if (previousFocus?.isConnected && !previousFocus.closest('[inert]')) previousFocus.focus(); }
}, { immediate: true });
onBeforeUnmount(() => window.removeEventListener('keydown', keydown, true));
</script>
<template><Teleport to="body"><div v-if="open" class="project-action-backdrop" v-backdrop-dismiss="cancel" :inert="suspended || undefined"><section ref="panel" class="project-action-dialog" :role="dialogRole" aria-modal="true" :aria-labelledby="id + '-title'" :aria-describedby="id + '-description'" :aria-busy="busy" tabindex="-1">
  <h2 :id="id + '-title'">{{ title }}</h2><p :id="id + '-description'">{{ message }}</p>
  <div v-if="verificationText" class="project-action-field"><label :for="id + '-name'">输入完整项目名称以确认</label><input :id="id + '-name'" v-model="value" :disabled="busy" autocomplete="off" :placeholder="verificationText" @keydown.enter.prevent="confirm" /></div>
  <p v-if="error" class="project-action-error" role="alert">{{ error }}</p>
  <slot />
  <footer><button ref="cancelButton" type="button" :disabled="busy" @click="cancel">取消</button><button type="button" :class="confirmTone === 'primary' ? 'primary' : 'danger'" :disabled="busy || confirmDisabled || !!verificationText && value !== verificationText" @click="confirm">{{ busy ? '正在提交…' : confirmText }}</button></footer>
</section></div></Teleport></template>
<style scoped>
.project-action-backdrop{position:fixed;inset:0;z-index:var(--mj-layer-confirm,1400);display:flex;align-items:center;justify-content:center;padding:16px;background:rgb(15 23 42 / 40%)}
.project-action-dialog{width:420px;max-width:100%;max-height:calc(100dvh - 64px);overflow:auto;border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--mj-control-radius,6px);background:var(--mj-surface,#fff);padding:16px;font:14px/1.7 var(--mj-font,sans-serif);color:var(--mj-body,#334155);box-shadow:0 20px 40px rgb(15 23 42 / 16%)}
h2{margin:0;font-size:14px;color:var(--mj-text,#0f172a)}p{margin:8px 0;color:var(--mj-muted,#64748b);overflow-wrap:anywhere}.project-action-field{display:grid;gap:6px;margin-top:16px}input{width:100%;box-sizing:border-box;border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--mj-control-radius,6px);padding:6px 10px;font:inherit}footer{display:flex;justify-content:flex-end;gap:8px;margin-top:16px}button{min-height:32px;padding:0 12px;border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--mj-control-radius,6px);background:#fff;font:inherit;cursor:pointer}.primary{border-color:var(--mj-primary,#2563eb);background:var(--mj-primary,#2563eb);color:var(--mj-surface,#fff)}.primary:hover{background:var(--mj-primary-hover,#1d4ed8)}.danger,.project-action-error{color:var(--mj-danger,#dc2626)}button:disabled{opacity:.5;cursor:default}button:focus-visible,input:focus-visible{outline:2px solid #2563eb;outline-offset:2px}
</style>
