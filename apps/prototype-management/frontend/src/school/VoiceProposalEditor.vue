<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { Mic, Square, X } from '@lucide/vue';
import { LOGIN_SESSION_CHANGE_EVENT, loadLoginSession, previewCacheIdentity } from '@/session';
import PlatformRichTextEditor from '@/ui/ProposalRichTextEditor.vue';
import { transcribeAudio } from './speech';
import { captureMicrophone, MAX_RECORDING_SECONDS, MAX_SAMPLES, SAMPLE_RATE, wavBlob } from './speech-audio';

defineOptions({ inheritAttrs: false });
const props = defineProps({ projectId: String, modelValue: { type: String, default: '' }, disabled: Boolean, controlsTarget: Object, plain: Boolean, autoResize: Boolean, compact: Boolean });
const emit = defineEmits(['update:modelValue', 'busy-change', 'preview-open-change']);
const richEditor = ref(null), plainInput = ref(null);
const root = ref(null),
  toolbar = ref(null);
const phase = ref('idle'), seconds = ref(0), error = ref(''), notice = ref('');
const retryAvailable = ref(false);
const active = computed(() => phase.value !== 'idle');
// Size the composer's plain input; rich editors keep their layout.
let resizeFrame = 0, resizeObserver, observedWidth = -1, resizeDisposed = false;
function resizePlainInput() {
  const input = plainInput.value;
  if (!input || !props.plain || !props.autoResize || !input.clientWidth) return;
  const previousTop = input.scrollTop;
  const followingEnd = input.scrollHeight - input.clientHeight - previousTop < 2;
  const style = getComputedStyle(input);
  const borders = (parseFloat(style.borderTopWidth) || 0) + (parseFloat(style.borderBottomWidth) || 0);
  // Reset before measuring so deleting content can shrink the field as well.
  input.style.height = '0px';
  input.style.height = `${input.scrollHeight + borders}px`;
  input.style.overflowY = input.scrollHeight > input.clientHeight ? 'auto' : 'hidden';
  input.scrollTop = followingEnd ? input.scrollHeight : previousTop;
}
function schedulePlainResize() {
  if (resizeDisposed || !props.plain || !props.autoResize) return;
  cancelAnimationFrame(resizeFrame);
  resizeFrame = requestAnimationFrame(() => { resizeFrame = 0; resizePlainInput(); });
}
watch([() => props.modelValue, plainInput, () => props.autoResize], schedulePlainResize, { flush: 'post' });
onMounted(() => {
  schedulePlainResize();
  if (!props.plain || !props.autoResize || typeof ResizeObserver === 'undefined') return;
  resizeObserver = new ResizeObserver(entries => {
    const width = entries[0]?.contentRect.width;
    if (width !== observedWidth) { observedWidth = width; schedulePlainResize(); }
  });
  if (root.value) resizeObserver.observe(root.value);
});
onBeforeUnmount(() => { resizeDisposed = true; cancelAnimationFrame(resizeFrame); resizeObserver?.disconnect(); });
const editorLocked = computed(() => active.value || retryAvailable.value);
const status = computed(() => {
  if (phase.value === 'requesting') return '正在请求话筒权限…';
  if (phase.value === 'recording') return `录音中 ${seconds.value} / ${MAX_RECORDING_SECONDS} 秒`;
  return '正在转写录音…';
});
let stream,
  capture,
  timer,
  permissionTimeout,
  controller,
  savedRange,
  generation = 0;
let chunks = [], sampleCount = 0;
const editor = () => props.plain ? plainInput.value : root.value?.querySelector('[role="textbox"][contenteditable]');
watch(editorLocked, value => emit('busy-change', value), { flush: 'sync' });
function handleEditorUpdate(value) {
  if (!editorLocked.value) emit('update:modelValue', value);
}
function handlePlainInput(event) {
  if (!editorLocked.value) emit('update:modelValue', event.target.value);
}
function guardRecordingInput(event) {
  if (editorLocked.value) { event.preventDefault(); event.stopPropagation(); }
}
function guardRecordingBlur(event) {
  if (editorLocked.value) event.stopPropagation();
}

function releaseMicrophone() {
  window.clearInterval(timer); timer = undefined;
  capture?.abort(); capture = undefined;
  stream?.getTracks().forEach(track => track.stop()); stream = undefined;
}
function captureRange() {
  const target = editor(), selection = window.getSelection();
  if (!target) return null;
  if (props.plain) return { start: target.selectionStart ?? target.value.length, end: target.selectionEnd ?? target.value.length };
  const range = selection?.rangeCount && target.contains(selection.anchorNode) && target.contains(selection.focusNode)
    ? selection.getRangeAt(0).cloneRange() : document.createRange();
  if (!range.startContainer.isConnected || !target.contains(range.startContainer)) range.selectNodeContents(target);
  range.collapse(false);
  return range;
}
function clearAudio() {
  chunks = [];
  sampleCount = 0;
  retryAvailable.value = false;
  savedRange = undefined;
}
function cancel(restoreFocus = true) {
  generation++; controller?.abort(); controller = undefined;
  releaseMicrophone(); window.clearTimeout(permissionTimeout);
  clearAudio(); phase.value = 'idle'; error.value = ''; notice.value = '';
  if (restoreFocus) nextTick(() => editor()?.focus({ preventScroll: true }));
}
function microphoneError(reason) {
  if (reason?.name === 'NotAllowedError' || reason?.name === 'SecurityError') return '无法使用话筒，请在浏览器网站设置中允许话筒权限。';
  if (reason?.name === 'NotFoundError') return '未找到话筒，请连接话筒后重试。';
  if (reason?.name === 'NotReadableError') return '话筒可能被其他程序占用，请关闭占用程序后重试。';
  return reason?.message || '无法开始录音，请检查话筒或更换支持录音的浏览器。';
}
async function start() {
  if (props.disabled || active.value) return;
  cancel(false);
  if (!window.isSecureContext) { error.value = '语音输入需要 HTTPS 安全连接，请使用 HTTPS 地址访问。'; return; }
  const policy = document.permissionsPolicy || document.featurePolicy;
  if (policy?.allowsFeature && !policy.allowsFeature('microphone')) { error.value = '当前页面的安全策略未开放话筒，请联系管理员配置。'; return; }
  if (!navigator.mediaDevices?.getUserMedia || !(window.AudioContext || window.webkitAudioContext) || typeof AudioWorkletNode === 'undefined') { error.value = '当前浏览器不支持录音，请使用新版 Chrome、Edge 或 Safari。'; return; }
  savedRange = captureRange();
  const ticket = ++generation; phase.value = 'requesting'; seconds.value = 0;
  permissionTimeout = window.setTimeout(() => {
    if (ticket === generation && phase.value === 'requesting') { cancel(); error.value = '未获得话筒权限，请检查浏览器权限后重试。'; }
  }, 30000);
  try {
    const input = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true }, video: false });
    if (ticket !== generation || props.disabled) { input.getTracks().forEach(track => track.stop()); return; }
    stream = input;
    const nextCapture = await captureMicrophone(input, samples => {
      if (ticket !== generation || !['requesting', 'recording', 'finishing'].includes(phase.value)) return;
      const accepted = samples.subarray(0, MAX_SAMPLES - sampleCount);
      if (accepted.length) { chunks.push(accepted); sampleCount += accepted.length; }
      if (sampleCount >= MAX_SAMPLES && phase.value === 'recording') void stop();
    }, reason => {
      if (ticket !== generation) return;
      generation++; releaseMicrophone(); controller?.abort();
      window.clearTimeout(permissionTimeout);
      error.value = microphoneError(reason);
      retryAvailable.value = sampleCount >= SAMPLE_RATE / 3;
      if (!retryAvailable.value) clearAudio();
      phase.value = 'idle';
    });
    if (ticket !== generation || props.disabled) { nextCapture.abort(); return; }
    capture = nextCapture; window.clearTimeout(permissionTimeout); phase.value = 'recording';
    const started = Date.now();
    timer = window.setInterval(() => {
      seconds.value = Math.min(MAX_RECORDING_SECONDS, Math.floor((Date.now() - started) / 1000));
      if (seconds.value >= MAX_RECORDING_SECONDS) void stop();
    }, 200);
  } catch (reason) {
    if (ticket !== generation) return;
    cancel(); error.value = microphoneError(reason);
  }
}
async function insertText(text, ticket = generation) {
  retryAvailable.value = false; phase.value = 'idle'; await nextTick();
  if (ticket !== generation || props.disabled) return;
  const target = editor(); if (!target || !text.trim()) return;
  if (props.plain) {
    const range = savedRange && typeof savedRange.start === 'number' ? savedRange : captureRange();
    const value = props.modelValue || '';
    const start = Math.max(0, Math.min(range?.start ?? value.length, value.length));
    const end = Math.max(start, Math.min(range?.end ?? start, value.length));
    const next = `${value.slice(0, start)}${text}${value.slice(end)}`;
    if(!props.compact)target.focus({ preventScroll: true });
    emit('update:modelValue', next);
    await nextTick();
    if (ticket !== generation || props.disabled) return;
    target.setSelectionRange(start + text.length, start + text.length);
    clearAudio(); notice.value = '已插入识别文字，请核对后提交。'; error.value = '';
    return;
  }
  const range = savedRange && target.contains(savedRange.startContainer) && target.contains(savedRange.endContainer) ? savedRange : captureRange();
  target.focus({ preventScroll: true });
  const selection = window.getSelection(); selection.removeAllRanges(); selection.addRange(range);
  const inserted = document.execCommand('insertText', false, text);
  if (!inserted) {
    const node = document.createTextNode(text); range.insertNode(node); range.setStartAfter(node); range.collapse(true);
    selection.removeAllRanges(); selection.addRange(range);
  }
  target.dispatchEvent(new Event('input', { bubbles: true }));
  clearAudio(); notice.value = '已插入识别文字，请核对后提交。'; error.value = '';
}
async function finalize(ticket = generation) {
  if (!sampleCount || props.disabled) return;
  phase.value = 'finishing'; error.value = '';
  const current = new AbortController();
  controller = current;
  const timeout = window.setTimeout(() => current.abort(), 100000);
  try {
    const form = new FormData();
    form.append('audio', wavBlob(chunks), 'voice.wav');
    const data = await transcribeAudio(form, current.signal, props.projectId);
    if (ticket !== generation || props.disabled) return;
    if (typeof data?.text !== 'string' || !data.text.trim()) throw new Error('未识别到清晰语音，请重试。');
    await insertText(data.text, ticket);
  } catch (reason) {
    if (ticket === generation) {
      if ([401, 403].includes(Number(reason.status) || Number(reason.code))) { cancel(); error.value = '当前账号无法继续语音输入，请重新登录或核对权限。'; return; }
      retryAvailable.value = true; phase.value = 'idle';
      error.value = reason?.name === 'AbortError' ? '识别超时，可以重试本次录音。' : reason.message || '语音识别失败，请重试。';
    }
  } finally {
    window.clearTimeout(timeout);
    if (controller === current) controller = undefined;
  }
}
async function stop() {
  if (phase.value !== 'recording') return;
  const ticket = generation; phase.value = 'finishing'; window.clearInterval(timer);
  await capture?.stop();
  if (ticket !== generation) return;
  releaseMicrophone();
  if (sampleCount < SAMPLE_RATE / 3) { cancel(); error.value = '录音太短，请说话后再停止。'; return; }
  await finalize(ticket);
}
function retry() { if (!active.value && retryAvailable.value && !props.disabled) void finalize(++generation); }
function handleEscape(event) {
  if(props.compact)return;
  if (event.key === 'Escape' && editorLocked.value) { event.preventDefault(); event.stopImmediatePropagation(); cancel(); }
}

watch(() => props.disabled, disabled => { if (disabled) cancel(false); });
watch(() => props.projectId, () => cancel(false), { flush: 'sync' });
watch(() => props.modelValue, () => { if (editorLocked.value) cancel(false); });

let sessionIdentity;
function sessionChanged() {
  const identity = previewCacheIdentity(loadLoginSession());
  if (sessionIdentity !== identity) cancel(false);
  sessionIdentity = identity;
}

async function finishInput(){
  if(props.disabled)return false;
  if(phase.value==='requesting'){cancel(false);return true;}
  if(!active.value)return !retryAvailable.value;
  const ticket=generation;
  if(phase.value==='recording')await stop();
  else if(phase.value==='finishing')await new Promise(resolve=>{
    const unwatch=watch(phase,value=>{if(value==='idle'){unwatch();nextTick(resolve);}},{flush:'sync'});
  });
  await nextTick();
  return ticket===generation&&!retryAvailable.value&&!error.value;
}
defineExpose({
  focus: () => editor()?.focus(),
  insertText: text => { if (!editorLocked.value && !props.disabled) return insertText(text); },
  hasPendingInput: () => editorLocked.value,
  finishInput,
});
onMounted(async () => {
  sessionIdentity = previewCacheIdentity(loadLoginSession());
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, sessionChanged);
  await nextTick(); toolbar.value = root.value?.querySelector('[role="toolbar"]');
  if (root.value) window.addEventListener('keydown', handleEscape, true);
});
onBeforeUnmount(() => {
  cancel(false);
  window.removeEventListener('keydown', handleEscape, true);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, sessionChanged);
});
</script>

<template>
  <div ref="root" class="voice-proposal-editor" :data-voice-active="editorLocked ? '' : undefined" @focusout.capture="guardRecordingBlur" @beforeinput.capture="guardRecordingInput" @paste.capture="guardRecordingInput" @drop.capture="guardRecordingInput">
    <textarea v-if="plain" ref="plainInput" v-bind="$attrs" :value="modelValue" :disabled="disabled || editorLocked" :rows="autoResize ? 1 : 4" :class="{ 'is-autosizing': autoResize }" @input="handlePlainInput"/>
    <PlatformRichTextEditor v-else ref="richEditor" v-bind="$attrs" :model-value="modelValue" :disabled="disabled || editorLocked" @update:model-value="handleEditorUpdate" @preview-open-change="emit('preview-open-change', $event)"/>
    <Teleport v-if="controlsTarget || toolbar" :to="controlsTarget || toolbar">
      <button type="button" class="voice-editor-button" :class="{ 'is-recording': phase === 'recording' }" :aria-label="phase === 'recording' ? '停止录音并完成转写' : '语音输入'" :title="phase === 'recording' ? '停止录音并完成转写' : `语音输入（中文，最长 ${MAX_RECORDING_SECONDS} 秒）`" :aria-pressed="phase === 'recording'" :disabled="disabled || retryAvailable || active && phase !== 'recording'" @mousedown.prevent @click="phase === 'recording' ? stop() : start()"><Square v-if="phase === 'recording'" :size="16" aria-hidden="true"/><Mic v-else :size="16" aria-hidden="true"/></button>
      <span v-if="active && !compact" class="voice-editor-status" role="status">{{ status }}</span>
      <button v-if="active && !compact" type="button" class="voice-editor-button" title="取消语音输入" aria-label="取消语音输入" @mousedown.prevent @click="cancel()"><X :size="16" aria-hidden="true"/></button>
    </Teleport>
    <p v-if="active && compact" class="voice-editor-feedback" role="status">{{ status }}</p>
    <div v-if="error" class="voice-editor-feedback is-error" role="alert">
      <span>{{ error }}</span>
      <template v-if="retryAvailable && !active">
        <button type="button" :disabled="disabled" @click="retry">重试识别</button>
        <button type="button" @click="cancel()">丢弃录音</button>
      </template>
    </div>
    <p v-else-if="notice && !compact" class="voice-editor-feedback" role="status">{{ notice }}</p>
  </div>
</template>

<style scoped>
.voice-proposal-editor{min-width:0}
.voice-editor-button{display:inline-flex;align-items:center;justify-content:center;width:32px;height:32px;flex-shrink:0;border:0;border-radius:6px;color:var(--mj-muted,#64748b);background:transparent;cursor:pointer}
.voice-editor-button:hover,.voice-editor-button:focus-visible{color:var(--mj-primary,#2563eb);background:var(--mj-surface,#fff)}
.voice-editor-button:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:1px}
.voice-editor-button:disabled{opacity:.45;cursor:not-allowed}
.voice-editor-button.is-recording,.voice-editor-feedback.is-error{color:var(--mj-danger,#dc2626)}
.voice-editor-status,.voice-editor-feedback{font-size:12px;color:var(--mj-muted,#64748b);line-height:1.6}
.voice-editor-feedback{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:6px 0 0}
.voice-editor-feedback button{background:none;border:0;color:var(--mj-primary,#2563eb);cursor:pointer;padding:2px 4px;text-decoration:underline}
.voice-proposal-editor>textarea{display:block;width:100%;min-height:90px;max-height:24vh;resize:vertical;border:0;outline:none;background:transparent;padding:4px 0;color:inherit;font:inherit;line-height:1.7}
.voice-proposal-editor>textarea.is-autosizing{box-sizing:border-box;min-height:var(--voice-input-min-height,48px);max-height:var(--voice-input-max-height,240px);resize:none;overflow-x:hidden;overflow-y:hidden}
</style>
