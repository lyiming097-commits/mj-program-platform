<script setup>
import { onMounted, onBeforeUnmount } from 'vue';
import { computed, nextTick, onBeforeUpdate, onUpdated, ref } from 'vue';
import { ChevronDown, ChevronUp, RotateCcw, X } from '@lucide/vue';
import { activeStatuses, attachmentTasks, phaseLabels } from '../ui/attachment-tasks.js';
import { attachmentTaskModal, attachmentTaskPaused, attachmentTaskTab } from '../ui/attachment-task-focus.js';

const collapsed = ref(false),
  paused = ref(false),
  captureActive = ref(false);
const panel = ref(null), tasks = attachmentTasks.tasks;
const pending = computed(() => tasks.filter(task => activeStatuses.has(task.status)).length);
const failed = computed(() => tasks.filter(task => task.status === 'failed').length);
const labels = { download: '下载', preview: '预览' };

let observer, focusedWithin = false, returnTarget = null, ownedModal = null;
function releaseModalOwner() {
  if (!ownedModal) return;
  const owners = (ownedModal.getAttribute('aria-owns') || '').split(/\s+/).filter(id => id && id !== 'attachment-task-panel');
  if (owners.length) ownedModal.setAttribute('aria-owns', owners.join(' '));
  else ownedModal.removeAttribute('aria-owns');
  ownedModal = null;
}
function restoreFocus() {
  const modal = attachmentTaskModal();
  const target = panel.value?.querySelector('header button') ||
    (returnTarget?.isConnected && !returnTarget.closest('[inert],[aria-hidden="true"]') && (!modal || modal.contains(returnTarget)) ? returnTarget : null) ||
    modal?.querySelector('button:not(:disabled),[tabindex="0"]');
  target?.focus({ preventScroll: true });
}
onBeforeUpdate(() => { focusedWithin = !!panel.value?.contains(document.activeElement); });
onUpdated(() => { if (focusedWithin && !paused.value && !captureActive.value && document.activeElement === document.body) restoreFocus(); });
function updateState() {
  captureActive.value = !!document.querySelector('[data-prototype-capture-active]');
  const modal = attachmentTaskModal();
  paused.value = attachmentTaskPaused(modal);
  const nextOwner = !paused.value && tasks.length ? modal : null;
  if (ownedModal !== nextOwner) {
    releaseModalOwner();
    if (nextOwner) {
      ownedModal = nextOwner;
      ownedModal.setAttribute('aria-owns', [...new Set([...(ownedModal.getAttribute('aria-owns') || '').split(/\s+/).filter(Boolean), 'attachment-task-panel'])].join(' '));
    }
  }
}

function percent(task) { return task.total > 0 && task.status === 'reading' ? Math.min(100, Math.floor(task.loaded / task.total * 100)) : undefined; }
function status(task) { return task.status === 'succeeded' ? task.kind === 'download' ? '已交给浏览器保存' : '预览已就绪' : phaseLabels[task.status]; }
async function act(task, action) {
  const hadFocus = panel.value?.contains(document.activeElement);
  try { await attachmentTasks.invoke(task.id, action); }
  finally { await nextTick(); if (hadFocus && document.activeElement === document.body) restoreFocus(); }
}
function rememberFocus(event) { if (event.relatedTarget && !panel.value?.contains(event.relatedTarget)) returnTarget = event.relatedTarget; }
function escape(event) {
  if (event.key === 'Escape') { event.preventDefault(); event.stopImmediatePropagation(); collapsed.value = true; panel.value?.querySelector('header button')?.focus(); }
}
function panelKeydown(event) {
  if (attachmentTaskTab(event)) return;
  if (!paused.value && panel.value?.contains(event.target)) escape(event);
}


onMounted(() => {
  window.addEventListener('keydown', panelKeydown, true);
  updateState();
  observer = new MutationObserver(updateState);
  observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['inert', 'aria-hidden', 'aria-modal', 'data-prototype-capture-active', 'data-attachment-confirming'] });
});
onBeforeUnmount(() => { releaseModalOwner(); window.removeEventListener('keydown', panelKeydown, true); observer?.disconnect(); });
</script>

<template>
  <Teleport to="body">
    <section v-if="tasks.length" v-show="!captureActive" id="attachment-task-panel" ref="panel" class="attachment-task-panel" :class="{ 'is-paused': paused }" :inert="paused || undefined" :aria-hidden="paused || undefined" role="region" aria-label="附件任务" data-testid="attachment-task-panel" @keydown="escape" @focusin="rememberFocus" @click.stop>
      <header><div><strong>附件任务</strong><span v-if="collapsed" role="status" aria-live="polite">{{ pending }} 个进行中<span v-if="failed"> · {{ failed }} 个失败</span></span></div><button type="button" :aria-label="collapsed ? '展开附件任务' : '收起附件任务'" :aria-expanded="!collapsed" aria-controls="attachment-task-list" @click="collapsed = !collapsed"><ChevronUp v-if="collapsed" :size="16"/><ChevronDown v-else :size="16"/></button></header>
      <div v-show="!collapsed" id="attachment-task-list" class="attachment-task-list">
        <article v-for="task in tasks" :key="task.id" :data-task-id="task.id" :aria-label="`${labels[task.kind]}：${task.name}`">
          <strong class="attachment-task-name" :title="task.name">{{ task.name }}</strong>
          <div class="attachment-task-status"><span role="status" aria-live="polite" :class="{ 'is-error': task.status === 'failed' }">{{ status(task) }}</span><span v-if="percent(task) != null">{{ percent(task) }}%</span><div class="attachment-task-actions"><button v-if="task.canCancel" type="button" :aria-label="`取消${labels[task.kind]} ${task.name}`" @click="act(task, 'cancel')">取消</button><button v-if="task.canRetry" type="button" :aria-label="`重试${labels[task.kind]} ${task.name}`" @click="act(task, 'retry')"><RotateCcw :size="12"/>重试</button><button v-if="!activeStatuses.has(task.status)" type="button" :aria-label="`清除任务 ${task.name}`" @click="attachmentTasks.dismiss(task.id)"><X :size="12"/>清除</button></div></div>
          <progress v-if="activeStatuses.has(task.status)" max="100" :value="percent(task)" :aria-label="`${task.name} ${status(task)}`"/>
          <p v-if="task.error" class="attachment-task-error" :title="task.error">{{ task.error }}</p>
        </article>
      </div>
    </section>
  </Teleport>
</template>

<style scoped>
.attachment-task-panel { display: none; }
.attachment-task-panel { --task-inset: 16px; --task-bottom: 80px; --task-width: 280px; box-sizing: border-box; position: fixed; right: var(--task-inset); bottom: var(--task-bottom); z-index: var(--mj-layer-feedback, 240); display: flex; width: var(--task-width); max-width: calc(var(--prototype-desktop-width) - 2 * var(--task-inset)); max-height: min(360px, calc(100dvh - var(--task-bottom) - var(--task-inset))); flex-direction: column; overflow: hidden; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-dialog-radius, 10px); background: var(--mj-surface, white); color: var(--mj-text, #0f172a); box-shadow: 0 8px 30px rgb(15 23 42 / 14%); font-family: inherit; font-size: 12px; line-height: 1.5; }
.attachment-task-panel.is-paused { opacity: .55; pointer-events: none; }
header { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 6px 12px; border-bottom: 1px solid var(--mj-border, #e2e8f0); }
header strong { font-size: 13px; }
header span { display: block; color: var(--mj-muted, #64748b); }
button { display: inline-flex; align-items: center; justify-content: center; gap: 4px; min-height: 28px; padding: 2px 4px; border: 0; border-radius: 4px; background: transparent; color: var(--mj-primary, #2563eb); font: inherit; cursor: pointer; }
button:hover { background: #eff6ff; }
button:focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: 2px; }
.attachment-task-list { overflow-y: auto; min-height: 0; }
article { padding: 8px 12px; border-bottom: 1px solid var(--mj-border, #e2e8f0); }
article:last-child { border-bottom: 0; }
.attachment-task-name { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; }
.attachment-task-status, .attachment-task-actions { display: flex; align-items: center; gap: 6px; }
.attachment-task-status { min-height: 28px; color: var(--mj-muted, #64748b); }
.attachment-task-actions { margin-left: auto; flex-shrink: 0; }
progress { display: block; width: 100%; height: 5px; margin-top: 3px; accent-color: var(--mj-primary, #2563eb); }
.attachment-task-error { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; margin: 4px 0 0; color: var(--mj-danger, #dc2626); overflow-wrap: anywhere; }
.is-error { color: var(--mj-danger, #dc2626); }
</style>
