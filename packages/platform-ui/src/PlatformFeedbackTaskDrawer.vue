<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { FileText, RefreshCw, X } from "@lucide/vue";
import PlatformDetailDrawer from "./PlatformDetailDrawer.vue";
import {
  FEEDBACK_TASK_CHANGED_MESSAGE,
  FEEDBACK_TASK_CLOSE_MESSAGE,
  FEEDBACK_TASK_CLOSED_MESSAGE,
  FEEDBACK_TASK_STATE_MESSAGE,
} from "./feedback-task-embed.js";

const props = defineProps({
  itemId: { type: Number, default: 0 },
  suspended: { type: Boolean, default: false },
  returnFocusElement: { type: Object, default: null },
});
const emit = defineEmits(["close", "changed", "dirty-change", "busy-change"]);
const hostRef = ref(null);
const frameRef = ref(null);
const ready = ref(false);
const showLoading = ref(false);
const error = ref("");
const generation = ref(0);
const source = computed(() => `/feedback/items/${props.itemId}/?presentation=drawer`);
let trigger = null;
let timeout;
let loadingTimer;
let frameFocusTimer;
let restoreFocusTimer;

function requestClose() {
  if (props.suspended) return;
  if (ready.value) frameRef.value?.contentWindow?.postMessage({
    type: FEEDBACK_TASK_CLOSE_MESSAGE, itemId: props.itemId,
  }, window.location.origin);
  else emit("close");
}

function handleMessage(event) {
  if (!props.itemId || event.origin !== window.location.origin
    || event.source !== frameRef.value?.contentWindow || event.data?.itemId !== props.itemId) return;
  const data = event.data;
  if (data.type === FEEDBACK_TASK_STATE_MESSAGE) {
    const wasReady = ready.value;
    ready.value = data.ready === true;
    error.value = typeof data.error === "string" ? data.error : "";
    if (wasReady && !ready.value && !error.value) startLoading();
    if (ready.value || error.value) {
      window.clearTimeout(timeout);
      window.clearTimeout(loadingTimer);
      showLoading.value = !ready.value;
    }
    emit("dirty-change", data.dirty === true);
    emit("busy-change", data.busy === true);
    if (!wasReady && ready.value) nextTick(() => {
      // Run after the loading drawer restores its focus during cleanup.
      window.clearTimeout(frameFocusTimer);
      frameFocusTimer = window.setTimeout(() => {
        if (props.itemId && ready.value && !props.suspended) frameRef.value?.focus();
      }, 0);
    });
  } else if (data.type === FEEDBACK_TASK_CLOSED_MESSAGE) {
    emit("close");
  } else if (data.type === FEEDBACK_TASK_CHANGED_MESSAGE) {
    emit("changed", props.itemId);
  }
}

function startLoading() {
  ready.value = false;
  showLoading.value = false;
  error.value = "";
  window.clearTimeout(timeout);
  window.clearTimeout(loadingTimer);
  window.clearTimeout(frameFocusTimer);
  loadingTimer = window.setTimeout(() => {
    if (props.itemId && !ready.value) showLoading.value = true;
  }, 200);
  timeout = window.setTimeout(() => {
    if (props.itemId && !ready.value) {
      error.value = "任务详情加载超时，请重试。";
      showLoading.value = true;
    }
  }, 15000);
}
async function retry() {
  generation.value += 1;
  startLoading();
  await nextTick();
  hostRef.value?.focus();
}

function handlePendingKeydown(event) {
  if (!props.itemId || ready.value || showLoading.value || props.suspended) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    requestClose();
  } else if (event.key === "Tab") {
    event.preventDefault();
    event.stopImmediatePropagation();
    hostRef.value?.focus();
  }
}

watch(() => props.itemId, async (id, previous) => {
  emit("dirty-change", false);
  emit("busy-change", false);
  if (id) {
    window.clearTimeout(restoreFocusTimer);
    trigger = props.returnFocusElement || document.activeElement;
    startLoading();
    await nextTick();
    hostRef.value?.focus();
  } else {
    window.clearTimeout(timeout);
    window.clearTimeout(loadingTimer);
    window.clearTimeout(frameFocusTimer);
    ready.value = false;
    showLoading.value = false;
    await nextTick();
    const target = props.returnFocusElement || trigger;
    window.clearTimeout(restoreFocusTimer);
    restoreFocusTimer = window.setTimeout(() => {
      if (!props.itemId && previous && target?.isConnected) target.focus();
    }, 0);
    trigger = null;
  }
}, { immediate: true });
onMounted(() => {
  window.addEventListener("message", handleMessage);
  window.addEventListener("keydown", handlePendingKeydown, true);
});
onBeforeUnmount(() => {
  window.removeEventListener("message", handleMessage);
  window.removeEventListener("keydown", handlePendingKeydown, true);
  window.clearTimeout(timeout);
  window.clearTimeout(loadingTimer);
  window.clearTimeout(frameFocusTimer);
  window.clearTimeout(restoreFocusTimer);
});
</script>

<template>
  <Teleport to="body">
    <div v-if="itemId" ref="hostRef" class="platform-feedback-task-host" tabindex="-1" :aria-busy="!ready" :inert="suspended ? true : undefined" :aria-hidden="suspended ? 'true' : undefined">
      <iframe :key="generation" ref="frameRef" :src="source" title="任务详情" data-platform-feedback-task
        :class="{ 'is-ready': ready }" />
      <PlatformDetailDrawer :open="!ready && showLoading" labelled-by="feedback-task-loading-title" :suspended="suspended" @close="requestClose">
        <header class="platform-feedback-task-header"><FileText :size="20" aria-hidden="true" /><h2 id="feedback-task-loading-title">任务详情</h2><button type="button" aria-label="关闭任务详情" @click="requestClose"><X :size="20" aria-hidden="true" /></button></header>
        <div class="platform-feedback-task-loading">
          <template v-if="error"><p role="alert">{{ error }}</p><button type="button" @click="retry"><RefreshCw :size="16" aria-hidden="true" />重试</button></template>
          <p v-else role="status">正在加载任务详情…</p>
        </div>
      </PlatformDetailDrawer>
    </div>
  </Teleport>
</template>

<style scoped>
.platform-feedback-task-host { position: fixed; inset: 0; z-index: var(--mj-layer-nested-drawer, 80); pointer-events: none; outline: none; }
.platform-feedback-task-host iframe { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; visibility: hidden; }
.platform-feedback-task-host iframe.is-ready { visibility: visible; pointer-events: auto; }
/* This placeholder swaps with an already rendered drawer in the iframe. */
:global(.platform-detail-drawer-panel:has(> .platform-feedback-task-header)) { animation: none; }
.platform-feedback-task-header { display: flex; align-items: center; gap: var(--mj-space, 12px); padding: 16px 20px; border-bottom: 1px solid var(--mj-border, #e2e8f0); background: var(--mj-surface, #fff); }
.platform-feedback-task-header h2 { flex: 1; margin: 0; font-size: 18px; color: var(--mj-text, #0f172a); }
.platform-feedback-task-header button { display: grid; place-items: center; width: 36px; height: 36px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: 50%; color: var(--mj-muted, #64748b); background: var(--mj-surface, #fff); cursor: pointer; }
.platform-feedback-task-loading { flex: 1; padding: 20px; color: var(--mj-muted, #64748b); font-size: var(--mj-text-size, 14px); }
.platform-feedback-task-loading button { display: inline-flex; align-items: center; gap: 8px; min-height: var(--mj-control-height, 36px); padding: 0 12px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-control-radius, 8px); background: var(--mj-surface, #fff); cursor: pointer; }
html[data-platform-layout="desktop"] .platform-feedback-task-host {
  overflow-x: auto;
  pointer-events: auto;
}
html[data-platform-layout="desktop"] .platform-feedback-task-host iframe {
  min-width: var(--platform-layout-min-width, 1024px);
}
</style>
