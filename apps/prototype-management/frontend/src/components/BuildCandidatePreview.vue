<script setup>
import { computed, defineAsyncComponent, onBeforeUnmount, ref, watch } from 'vue';
import PreviewLoadingIndicator from './PreviewLoadingIndicator.vue';
import { fileMeta } from '../school/api.js';

const FolderPreviewFrame = defineAsyncComponent(() => import('./FolderPreviewFrame.vue'));
const AttachmentPreview = defineAsyncComponent(() => import('./PrototypePreviewDialog.vue'));
const props = defineProps({
  artifact: { type: Object, default: null }, sourceAttachment: { type: Object, default: null }, active: Boolean, suspended: Boolean,
  annotationEnabled: Boolean, selection: Object, hideHeader: Boolean,
  trackViewport: Boolean, initialViewport: Object,
});
const emit = defineEmits(['close', 'focus', 'escape', 'selected', 'selection-edit', 'preview-error']);
const frame = ref(null), loading = ref(true), error = ref('');
const singleFile = computed(() => !!props.sourceAttachment
  && (props.sourceAttachment.storageType || props.sourceAttachment.storage_type) !== 'folder');
const file = computed(previous => {
  if (props.sourceAttachment) {
    const source = props.sourceAttachment;
    const digest = source.sourceSignature || source.source_signature || source.snapshotCommit || source.snapshot_commit || '';
    if (previous?.id === source.id && previous.digest === digest) return previous;
    return { ...fileMeta(source), id: source.id, digest, buildArtifact: false,
      storageType: source.storageType || source.storage_type };
  }
  const { id, digest, name } = props.artifact;
  if (previous?.id === id && previous.digest === digest) return previous;
  return { id, digest, buildArtifact: true, name, storageType: 'folder' };
});
const markers = computed(() => props.selection?.markers.value || []);
const frameReady = computed(() => singleFile.value ? frame.value?.ready() === true && !error.value : !loading.value && !error.value);
const selectionReady = computed(() => props.active && !props.suspended && props.annotationEnabled && frameReady.value);
function dismiss() { return props.selection?.dismiss({ focus: false }); }
async function toggleSelection() {
  if (!selectionReady.value) return;
  if (props.selection?.selected.value && !await dismiss()) return;
  if (selectionReady.value) props.selection?.toggle();
}
function escape() {
  if (!props.selection?.escape()) emit('escape');
}
let picking = false;
function selectionMode(enabled, locked, currentMarkers) {
  if (singleFile.value) return frame.value?.selectionMode(enabled, locked, currentMarkers);
  if (enabled && !picking && props.active && !props.suspended) frame.value?.focus();
  picking = enabled;
}
function startLoading() { loading.value = true; error.value = ''; }
function ready() { loading.value = false; error.value = ''; }
function reload() { startLoading(); frame.value?.reload(); }
function sourceFailed(message) { loading.value = false; error.value = message; }
function failed(reason) {
  loading.value = false;
  error.value = reason.message;
  if (props.artifact) emit('preview-error', props.artifact, reason);
}
const lifetime = new AbortController();
onBeforeUnmount(() => lifetime.abort());
async function waitForLoad({ signal: callerSignal, timeout = 45000 } = {}) {
  const signal = callerSignal ? AbortSignal.any([callerSignal, lifetime.signal]) : lifetime.signal;
  signal.throwIfAborted();
  if (loading.value && props.active && !props.suspended) {
    await new Promise((resolve, reject) => {
      const finish = () => { stop(); clearTimeout(timer); signal.removeEventListener('abort', abort); };
      const abort = () => { finish(); reject(signal.reason); };
      const timer = setTimeout(() => { finish(); reject(new Error('候选预览加载超时，请稍后重试。')); }, timeout);
      const stop = watch([loading, () => props.active, () => props.suspended], () => { finish(); resolve(); });
      signal.addEventListener('abort', abort, { once: true });
    });
  }
  signal.throwIfAborted();
  return frameReady.value && !!frame.value && props.active && !props.suspended;
}
async function locate(anchor, options = {}) {
  const signal = options.signal ? AbortSignal.any([options.signal, lifetime.signal]) : lifetime.signal;
  if (!await waitForLoad({ signal, timeout: 12000 })) throw new Error('候选预览尚未就绪，请稍后重试定位。');
  return frame.value.locate(anchor, { ...options, signal });
}
defineExpose({
  selectionReady, toggleSelection, waitForLoad,
  sourceSignature: () => frame.value?.sourceSignature?.() || file.value?.digest || '',
  viewport: () => frameReady.value ? frame.value?.viewport?.() : null,
  selectionMode, wouldNavigate: anchor => frame.value?.wouldNavigate(anchor),
  selectionFocus: id => singleFile.value ? frame.value?.selectionFocus(id) : frame.value?.focus(id),
  clearLocation: () => frame.value?.clearLocation(),
  locate,
});
</script>

<template>
  <section v-show="active" class="build-candidate" :aria-label="sourceAttachment ? '编辑来源预览' : hideHeader ? '构建结果预览' : '候选预览'" :inert="!active || undefined">
    <header v-if="!hideHeader">
      <strong>候选预览</strong>
      <button type="button" :disabled="suspended" @click="emit('close')">返回原型基准</button>
    </header>
    <div class="build-candidate-content" :aria-busy="loading">
      <AttachmentPreview v-if="singleFile" ref="frame" embedded :file="file" :selection="selection"
        :preview-active="active" :suspended="suspended || !active" :escape-handler="escape"
        @selected="emit('selected', $event)" @selection-edit="emit('selection-edit', $event)"
        @selection-dismiss="dismiss" @selection-escape="escape" @ready="ready" @load-start="startLoading" @load-error="sourceFailed"/>
      <FolderPreviewFrame v-else ref="frame" :file="file" :suspended="suspended || !active"
        :track-viewport="trackViewport" :initial-viewport="initialViewport"
        :selection-enabled="annotationEnabled && selection?.picking.value" :selection-locked="selection?.locked.value"
        :selection-markers="markers" @selected="emit('selected', $event)" @selection-edit="emit('selection-edit', $event)"
        @selection-dismiss="dismiss" @selection-escape="escape" @ready="ready"
        @progress="event => { if (event.phase === 'parsing') startLoading(); }"
        @error="failed" @focus="emit('focus', $event)" @escape="escape"/>
      <PreviewLoadingIndicator v-if="loading && !singleFile"/>
      <div v-if="error && !singleFile" class="build-candidate-error" role="alert"><p>{{ error }}</p><button type="button" :disabled="suspended" @click="reload">重试预览</button></div>
    </div>
  </section>
</template>

<style scoped>
.build-candidate{display:flex;flex:1;flex-direction:column;min-height:0;min-width:0;background:var(--mj-surface,#fff)}
.build-candidate header{display:flex;align-items:center;gap:8px;justify-content:space-between;padding:8px 12px;border-bottom:1px solid var(--mj-border,#e2e8f0);font-size:13px}
.build-candidate button{display:inline-flex;align-items:center;gap:5px;padding:4px 8px;border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--mj-control-radius,6px);background:var(--mj-surface,#fff);color:var(--mj-primary,#2563eb);font:inherit;cursor:pointer}
.build-candidate-content{position:relative;display:flex;flex:1;min-height:0}
.build-candidate-error{position:absolute;inset:0;display:grid;place-content:center;justify-items:center;background:var(--mj-surface,#fff);padding:16px}
</style>
