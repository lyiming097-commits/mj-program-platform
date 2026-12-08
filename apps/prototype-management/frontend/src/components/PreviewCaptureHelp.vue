<script setup>
import { computed, nextTick, onBeforeUnmount, ref } from 'vue';
import { capturePageAddress } from '../ui/screen-capture.js';

const props = defineProps({ state: { type: Object, required: true }, disabled: Boolean, buttonClass: { type: String, default: 'text-button' } });
// Compatibility guidance belongs to a failed user attempt, never preview startup.
const message = computed(() => props.state.error || '');
const showCopy = computed(() => /Chrome／Edge/.test(message.value));
const address = ref(''), field = ref(null), copyButton = ref(null), copying = ref(false), feedback = ref('');
let disposed = false;
async function copyAddress() {
  if (props.disabled || copying.value) return;
  const value = capturePageAddress();
  if (!value) { feedback.value = '无法获取页面地址，请从浏览器地址栏复制。'; return; }
  copying.value = true; feedback.value = '';
  let copied = false;
  try { await navigator.clipboard.writeText(value); copied = true; } catch { /* Some embedded clients also restrict clipboard access. */ }
  if (disposed) return;
  if (!copied) {
    address.value = value; await nextTick();
    if (disposed) return;
    if (props.disabled) { copying.value = false; return; }
    field.value?.focus({ preventScroll: true }); field.value?.select();
    try { copied = document.execCommand('copy'); } catch { /* Keep a selected address for manual copy. */ }
  }
  copying.value = false;
  if (copied) {
    address.value = ''; feedback.value = '页面地址已复制，请粘贴到独立的桌面 Chrome／Edge 中打开。';
    await nextTick(); if (!disposed && !props.disabled) copyButton.value?.focus({ preventScroll: true });
  } else feedback.value = '无法自动复制，地址已选中，请手动复制后在独立的桌面 Chrome／Edge 中打开。';
}
onBeforeUnmount(() => { disposed = true; });
</script>

<template>
  <div v-if="message" class="preview-capture-help preview-capture-status">
    <p :role="state.error ? 'alert' : 'status'">{{ message }} <button v-if="showCopy" ref="copyButton" type="button" :class="buttonClass" :disabled="disabled || copying" @click="copyAddress">复制页面地址</button></p>
    <input v-if="address" ref="field" :value="address" class="preview-capture-address" type="text" readonly aria-label="页面地址，请手动复制到独立浏览器" :disabled="disabled" @focus="$event.target.select()"/>
    <p v-if="feedback" role="status">{{ feedback }}</p>
  </div>
</template>

<style scoped>
.preview-capture-help { flex-shrink: 0; margin: 0; padding: 8px 16px; border-bottom: 1px solid var(--mj-border); color: var(--mj-muted); font-size: var(--mj-caption-size, 12px); }
.preview-capture-help p { margin: 0; overflow-wrap: anywhere; }
.preview-capture-help p + p { margin-top: 4px; }
.preview-capture-help button { margin-left: 12px; }
.preview-capture-address { display: block; width: 100%; min-width: 0; margin-top: 4px; }
</style>
