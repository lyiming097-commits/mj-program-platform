<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue';
import CaptureCanvasDialog from './CaptureCanvasDialog.vue';
import { registerCaptureSurface } from '../ui/capture-canvas.js';
import { Camera, Video, Square, X, LoaderCircle } from '@lucide/vue';
import { captureClock, createScreenCapture } from '../ui/screen-capture.js';

const props = defineProps({ ready: Boolean, disabled: Boolean, menuOnly: Boolean, buttonClass: { type: String, default: 'button' } });
const emit = defineEmits(['state-change', 'captured']);
const state = ref({ phase: 'idle', mode: '', elapsedMs: 0, bytes: 0, error: '', reason: '', sharing: false });
const screenshot = ref(null), recording = ref(null);
const busy = computed(() => state.value.phase !== 'idle');
let captureGeneration = 0;
let disposed = false, registration = null, previewContent = null, captureTrigger = null, annotationDirty = false, annotationSaving = false;
const dialogRequest = shallowRef(null);
function publish(value) { if (value.phase !== 'annotating') annotationDirty = annotationSaving = false; state.value = value; emit('state-change', { ...value, annotationDirty, annotationSaving, overlayOpen: ['selecting', 'annotating'].includes(value.phase) }); }
function showDialog(request) {
  return new Promise(resolve => {
    let settled = false;
    const finish = value => {
      if (settled) return;
      settled = true; request.signal.removeEventListener('abort', aborted);
      if (dialogRequest.value?.finish === finish) dialogRequest.value = null;
      resolve(value);
    };
    const aborted = () => finish(null);
    if (request.signal.aborted) { finish(null); return; }
    request.signal.addEventListener('abort', aborted, { once: true });
    dialogRequest.value = { ...request, finish };
  });
}
const capture = createScreenCapture({
  onChange: publish,
  selectRegion: request => showDialog({ ...request, kind: 'select', defaultRegion: registration?.region({ getCaptureHandle: () => request.captureHandle }, request.canvas, previewContent) }),
  annotateScreenshot: request => showDialog({ ...request, kind: 'annotate' }),
  afterSelection: async () => { await nextTick(); await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))); },
});
async function start(mode, source, options={}) {
  if (!props.ready || props.disabled || busy.value) return;
  const generation = ++captureGeneration;
  captureTrigger = source || (mode === 'recording' ? recording.value : screenshot.value);
  previewContent = captureTrigger?.closest('.prototype-preview-dialog')?.querySelector('.prototype-preview-content');
  previewContent = previewContent?.querySelector('[data-preview-capture-surface]') || previewContent;
  const file = await capture.start(mode);
  if (disposed || generation !== captureGeneration) return;
  if (file && options.emitResult!==false) emit('captured', file, mode);
  else if (!file && !disposed && !props.disabled && state.value.phase === 'idle') await focus(mode);
  return file;
}
async function focus(mode) { await nextTick(); const target = captureTrigger?.isConnected ? captureTrigger : (mode === 'recording' ? recording.value : screenshot.value); target?.focus({ preventScroll: true }); }
async function cancel() { const mode = state.value.mode; capture.cancel(); await focus(mode); }
// Parent cancellation means leaving this preview or losing its identity/rights.
// The local Cancel button only discards the current capture and keeps sharing.
async function endSharing(source) {
  const idle = !busy.value;
  const header = source?.closest('.prototype-preview-header');
  capture.endSharing();
  if (!idle) return;
  await nextTick();
  if (disposed) return;
  const target = header?.querySelector('[role="tab"][aria-selected="true"]:not(:disabled)') || header?.closest('.prototype-preview-dialog');
  if (target) target.focus({ preventScroll: true });
  else await focus();
}
function shutdown() { captureGeneration++; capture.dispose(); }
defineExpose({ cancel: shutdown, endSharing, focus, start });
onMounted(() => {
  registration = registerCaptureSurface(); publish(state.value);
  window.addEventListener('beforeunload', shutdown);
  window.addEventListener('pagehide', shutdown);
});
onBeforeUnmount(() => {
  disposed = true; shutdown(); registration?.release();
  window.removeEventListener('beforeunload', shutdown);
  window.removeEventListener('pagehide', shutdown);
});
</script>

<template>
  <span v-if="busy" data-prototype-capture-active hidden aria-hidden="true"></span>
  <button v-if="!menuOnly && state.phase === 'idle'" ref="screenshot" type="button" :class="buttonClass" :disabled="disabled || !ready" @click="start('screenshot', $event.currentTarget)"><Camera :size="16" aria-hidden="true"/>区域截屏</button>
  <button v-if="!menuOnly && state.phase === 'idle'" ref="recording" type="button" :class="buttonClass" :disabled="disabled || !ready" @click="start('recording', $event.currentTarget)"><Video :size="16" aria-hidden="true"/>区域录屏</button>
  <template v-if="state.phase !== 'idle'">
    <span v-if="state.phase === 'recording'" class="preview-capture-timer" role="timer" aria-label="录屏时长"><span aria-hidden="true">●</span> {{ captureClock(state.elapsedMs) }}</span>
    <button v-if="state.phase === 'recording'" type="button" :class="[buttonClass, 'danger']" :disabled="disabled" @click="capture.stop()"><Square :size="16" aria-hidden="true"/>结束录屏</button>
    <span v-else class="preview-capture-wait" role="status"><LoaderCircle :size="16" class="animate-spin" aria-hidden="true"/>{{ state.phase === 'choosing' ? '请选择共享画面' : state.phase === 'finalizing' ? '正在生成录像…' : state.phase === 'selecting' ? '请选择采集区域' : state.phase === 'annotating' ? '正在编辑截图' : '正在准备画面…' }}</span>
    <button type="button" :class="buttonClass" :disabled="disabled" :aria-label="state.mode === 'recording' ? '取消录屏' : '取消截屏'" @click="cancel"><X :size="16" aria-hidden="true"/>取消</button>
  </template>
  <CaptureCanvasDialog v-if="dialogRequest" :key="dialogRequest.kind" :request="dialogRequest" @complete="dialogRequest?.finish($event)" @dirty-change="annotationDirty = $event; publish(state)" @saving-change="annotationSaving = $event; publish(state)"/>
</template>

<style scoped>
.preview-capture-timer { display: inline-flex; align-items: center; gap: 4px; color: var(--mj-danger, #dc2626); font-size: var(--mj-caption-size, 12px); font-variant-numeric: tabular-nums; white-space: nowrap; }
.preview-capture-wait { display: inline-flex; align-items: center; gap: 6px; color: var(--mj-muted, #64748b); font-size: var(--mj-caption-size, 12px); white-space: nowrap; }
</style>
