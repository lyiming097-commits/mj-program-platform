<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import { PlatformDetailDrawer } from '@platform-ui';
import { X } from '@lucide/vue';

const props = defineProps({ path: { type: String, required: true } });
const framePath = computed(() => {
  const url = new URL(props.path, window.location.origin);
  // Fetch the matching bridge client even if a WebView cached the old entry.
  url.searchParams.set('portalBridge', 'same-origin-v1');
  return url.pathname + url.search;
});
const starting = computed(() => new URL(props.path, window.location.origin).searchParams.get('portalAction') === 'start');
const title = computed(() => starting.value ? '发起审批' : '申请详情');
const emit = defineEmits(['close', 'changed']);
const frame = ref(null);
const opening = ref(null);
const ready = ref(false);
const failed = ref(false);
const attempt = ref(0);
let timer;
let animationTimer;
let previousFocus;
let disposed = false;
let revealingAttempt = -1;
function send(action) {
  // Dispatch in the current child window so a reloaded frame cannot retain
  // request listeners from its previous document on the parent's DOM node.
  try {
    const request = new CustomEvent('mj.portal.approval.record.request', {
      detail: { action, source: window }, cancelable: true,
    });
    if (frame.value?.contentWindow && !frame.value.contentWindow.dispatchEvent(request)) return;
  } catch { /* A legacy/non-same-origin document can only use postMessage. */ }
  frame.value?.contentWindow?.postMessage({ type: 'mj.portal.approval.record.request', action }, window.location.origin);
}
function requestClose() {
  if (ready.value) send('close');
  else emit('close');
}
function startTimer() {
  window.clearTimeout(timer);
  timer = window.setTimeout(() => { if (!ready.value) failed.value = true; }, 30000);
}
function retry() {
  failed.value = false;
  attempt.value++;
  startTimer();
}
function receive(event) {
  if (event.origin !== window.location.origin || event.source !== frame.value?.contentWindow
    || event.data?.type !== 'mj.portal.approval.record') return;
  void handleAction(event.data.action);
}
function receiveFrameEvent(event) {
  if (event.target !== frame.value || !['ready', 'closed', 'changed'].includes(event.detail?.action)) return;
  // Acknowledging the event prevents duplicate handling through postMessage.
  event.preventDefault();
  void handleAction(event.detail.action);
}
async function handleAction(action) {
  if (action === 'ready') {
    if (ready.value || revealingAttempt === attempt.value) return;
    const currentAttempt = attempt.value;
    revealingAttempt = currentAttempt;
    // Keep the first slide-in in place until it finishes, then replace only
    // its contents with the fully prepared, non-animated application drawer.
    const panel = opening.value?.closest('.platform-detail-drawer-panel');
    // Animation APIs are optional, and paused animations may never finish.
    // Keep the loading timeout active until the frame is actually revealed.
    const animationDeadline = new Promise(resolve => { animationTimer = window.setTimeout(resolve, 300); });
    const animations = panel?.getAnimations?.();
    await (animations ? Promise.race([
      Promise.allSettled(animations.map(animation => animation.finished)), animationDeadline,
    ]) : animationDeadline);
    if (disposed || currentAttempt !== attempt.value) return;
    window.clearTimeout(animationTimer);
    window.clearTimeout(timer);
    ready.value = true;
    failed.value = false;
    await nextTick();
    frame.value?.focus();
    send('focus');
  } else if (action === 'closed') emit('close');
  else if (action === 'changed') emit('changed');
}
function beforeUnload(event) {
  if (!ready.value || !frame.value?.contentWindow) return;
  try {
    const leave = new frame.value.contentWindow.Event('beforeunload', { cancelable: true });
    frame.value.contentWindow.dispatchEvent(leave);
    if (!leave.defaultPrevented) return;
  } catch { return; }
  event.preventDefault();
  event.returnValue = '';
}
onMounted(() => {
  previousFocus = document.activeElement;
  document.body.classList.add('portal-approval-record-open');
  window.addEventListener('message', receive);
  document.addEventListener('mj.portal.approval.record', receiveFrameEvent);
  window.addEventListener('beforeunload', beforeUnload);
  startTimer();
});
onBeforeUnmount(() => {
  disposed = true;
  window.clearTimeout(timer);
  window.clearTimeout(animationTimer);
  document.body.classList.remove('portal-approval-record-open');
  window.removeEventListener('message', receive);
  document.removeEventListener('mj.portal.approval.record', receiveFrameEvent);
  window.removeEventListener('beforeunload', beforeUnload);
  nextTick(() => {
    const target = previousFocus?.isConnected ? previousFocus : document.querySelector('.pa-tabs [aria-selected="true"]');
    target?.focus();
  });
});
defineExpose({ requestClose });
</script>

<template>
  <Teleport to="body">
    <iframe :key="attempt" ref="frame" :src="framePath" :title="starting ? '首页发起审批' : '首页申请详情'" class="portal-approval-record-frame"
      data-portal-embed="true" data-portal-approval-record="true" :style="{ visibility: ready ? 'visible' : 'hidden' }" />
  </Teleport>
  <PlatformDetailDrawer :open="!ready" labelled-by="portal-approval-record-title" @close="requestClose">
    <section ref="opening" class="portal-approval-record-opening">
      <header><h2 id="portal-approval-record-title">{{ title }}</h2><button type="button" :aria-label="`关闭${title}`" @click="requestClose"><X :size="18" /></button></header>
      <p :role="failed ? 'alert' : 'status'">{{ failed ? `${title}暂时无法打开，请重试` : starting ? '正在打开申请表单…' : '正在打开申请…' }}</p>
      <footer><button v-if="failed" type="button" @click="retry">重试</button><button type="button" @click="requestClose">关闭</button></footer>
    </section>
  </PlatformDetailDrawer>
</template>

<style>
body.portal-approval-record-open { overflow: hidden; }
.portal-approval-record-frame { position: fixed; inset: 0; z-index: 70; width: 100%; height: 100%; border: 0; background: transparent; }
@media (min-width: 768px) {
  /* Match the approval drawer before its content is ready. */
  [aria-labelledby="portal-approval-record-title"] > .platform-detail-drawer-panel { width: calc(100vw / 3); }
}
.portal-approval-record-opening { display: flex; flex: 1; flex-direction: column; min-height: 0; color: #475569; font-size: 14px; }
.portal-approval-record-opening header { display: flex; align-items: center; justify-content: space-between; padding: 16px; border-bottom: 1px solid #e2e8f0; background: #fff; }
.portal-approval-record-opening h2 { margin: 0; font-size: 16px; color: #0f172a; }
.portal-approval-record-opening p { flex: 1; padding: 16px; }
.portal-approval-record-opening footer { display: flex; justify-content: center; gap: 8px; padding: 12px; border-top: 1px solid #e2e8f0; background: #fff; }
.portal-approval-record-opening button { display: inline-flex; align-items: center; justify-content: center; min-height: 36px; padding: 0 12px; border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; color: #475569; cursor: pointer; }
</style>
