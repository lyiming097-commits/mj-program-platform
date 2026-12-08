<script setup>
import { computed, inject, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import UnsavedChangesDialog from "./UnsavedChangesDialog.vue";
import TaskProcessLayout from "./TaskProcessLayout.vue";
import { reminderRequiresProgress, reminderTriggerDays } from "@/taskReminderProgress";
import { useTaskProcessAnchor } from "@/useTaskProcessAnchor";
import { taskProcessDraftScopeKey } from "@/taskProcessEditor";

const props = defineProps({
  open: Boolean, item: Object, response: String, busy: Boolean, blocked: Boolean,
  error: { type: String, default: "" }, returnFocus: Object, fallbackFocus: Object, anchor: Object,
});
const emit = defineEmits(["cancel", "submit", "dirty-change"]);
const id = useId(), dialog = ref(null), content = ref("");
const discardOpen = ref(false), attempted = ref(false);
const draftScope = inject(taskProcessDraftScopeKey, null);
const { placement, reveal } = useTaskProcessAnchor(() => props.open, () => props.anchor, dialog,
  () => requestClose(null, { outside: true }));
const summaryFallback = computed(() => placement.value?.side === "summary");
let afterDiscard = null;
let skipRestore = false;
let savedDraft = null;
const contentRequired = computed(() => reminderRequiresProgress(props.item));
const contentHint = computed(() => {
  const days = reminderTriggerDays(props.item);
  const trigger = days !== null && days > 0 ? `本次提醒在剩余 ${days} 天时触发。` : "";
  return trigger + (contentRequired.value ? "请填写进展内容，调整要求完成日期不改变本次要求。"
    : days !== null && days <= 0 ? "直接提交表示确认当前进展。" : "直接提交表示确认可按时完成。");
});
const dirty = computed(() => props.open && Boolean(content.value));
const contentError = computed(() => attempted.value && contentRequired.value && !content.value.trim()
  ? "请填写当前进展和预计按时完成的依据" : "");
watch(dirty, value => emit("dirty-change", value && !savedDraft), { immediate: true });

function requestClose(resume, { outside = false } = {}) {
  if (props.busy || discardOpen.value) return false;
  if (savedDraft) {
    const { fields, key } = savedDraft;
    if (content.value) fields.set(key, content.value);
    else fields.delete(key);
  }
  if (dirty.value && !savedDraft) {
    reveal();
    afterDiscard = typeof resume === "function" ? resume : null;
    discardOpen.value = true;
    return false;
  }
  skipRestore = outside || typeof resume === "function";
  emit("cancel");
  return true;
}
function cancelDiscard() { discardOpen.value = false; afterDiscard = null; }
function confirmDiscard() {
  const resume = afterDiscard;
  skipRestore = Boolean(resume);
  if (discard()) resume?.();
}
function discard() {
  if (props.busy) return false;
  clearDraft();
  content.value = "";
  cancelDiscard();
  emit("cancel");
  return true;
}
function clearDraft() {
  if (savedDraft) savedDraft.fields.delete(savedDraft.key);
}
function submit() {
  if (props.busy || props.blocked) return;
  attempted.value = true;
  if (contentError.value) { dialog.value?.querySelector("textarea")?.focus(); return; }
  emit("submit", { response: "progress", content: content.value.trim() });
}
function keydown(event) {
  if (!props.open || discardOpen.value || event.defaultPrevented) return;
  if (event.isComposing || event.keyCode === 229) return;
  const owner = event.target instanceof Element ? event.target.closest('[role="dialog"][aria-modal="true"]') : null;
  if (owner && owner !== dialog.value) return;
  if ([...document.querySelectorAll('[role="alertdialog"]')].some(element => element.getClientRects().length)) return;
  if (event.key === "Escape") {
    event.preventDefault(); event.stopPropagation(); requestClose();
  } else if (event.key === "Tab" && !props.anchor) {
    const controls = [...dialog.value.querySelectorAll("button:not(:disabled), textarea:not(:disabled)")]
      .filter(element => element.getClientRects().length);
    if (!controls.length) { event.preventDefault(); dialog.value?.focus(); return; }
    if (event.shiftKey && (document.activeElement === controls[0] || !controls.includes(document.activeElement))) {
      event.preventDefault(); controls.at(-1)?.focus();
    } else if (!event.shiftKey && (document.activeElement === controls.at(-1) || !controls.includes(document.activeElement))) {
      event.preventDefault(); controls[0]?.focus();
    }
  }
}
watch(() => props.open, async (open, wasOpen) => {
  cancelDiscard();
  if (open) {
    skipRestore = false;
    window.addEventListener("keydown", keydown, true);
    savedDraft = draftScope && props.anchor && props.item?.id
      ? { fields: draftScope.forCurrentView(), key: JSON.stringify(["reminder", props.item.id]) } : null;
    content.value = savedDraft?.fields.get(savedDraft.key) ?? "";
    attempted.value = false;
    await nextTick();
    if (props.anchor) await nextTick();
    dialog.value?.querySelector("textarea")?.focus();
  } else if (wasOpen) {
    savedDraft = null;
    window.removeEventListener("keydown", keydown, true);
    if (skipRestore) return;
    await nextTick();
    const target = props.returnFocus?.isConnected ? props.returnFocus : props.fallbackFocus;
    if (target?.isConnected) target.focus?.({ preventScroll: true });
  }
}, { immediate: true });
onBeforeUnmount(() => { window.removeEventListener("keydown", keydown, true); emit("dirty-change", false); });
defineExpose({ requestClose, discard, clearDraft });
</script>

<template>
  <Teleport to="body">
    <div v-if="open" :class="anchor ? 'contents' : 'fixed inset-0 z-[170] flex items-center justify-center bg-slate-950/40 p-4'"
      v-backdrop-dismiss="requestClose" data-ai-surface="task.reminder.response">
      <section ref="dialog" role="dialog" :aria-modal="anchor ? undefined : 'true'" :aria-labelledby="`${id}-title`"
        :aria-describedby="`${id}-description`" :aria-busy="busy" tabindex="-1"
        class="task-reminder-response-dialog flex max-h-[calc(100dvh-32px)] max-w-full flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-xl"
        :class="{ 'task-process-anchored': anchor }" :style="placement?.style" :data-task-process-side="placement?.side">
        <header class="border-b border-slate-100 px-4 py-3">
          <h2 :id="`${id}-title`" class="text-base font-semibold text-slate-900">确认进度</h2>
          <p :id="`${id}-description`" class="mt-1 text-xs leading-5 text-slate-500">回应会写入任务处理记录，任务保持当前状态。</p>
        </header>
        <form class="flex min-h-0 flex-col" :inert="discardOpen || undefined" @submit.prevent="submit">
          <div class="overflow-y-auto px-4 py-4">
            <TaskProcessLayout :task="(!anchor || summaryFallback) && item?.task ? { ...item.task, source: item.source || item.task.source } : null" :stacked="summaryFallback">
            <div class="space-y-3">
            <label :for="`${id}-content`" class="block text-sm text-slate-600">{{ contentRequired ? '进度说明' : '补充说明' }}<span v-if="contentRequired" class="task-reminder-required" aria-hidden="true">*</span></label>
            <p :id="`${id}-content-hint`" class="text-xs leading-5 text-slate-500">{{ contentHint }}</p>
            <textarea :id="`${id}-content`" v-model="content" :disabled="busy" rows="5" maxlength="10000"
              :aria-label="contentRequired ? '进度说明' : '补充说明'"
              :aria-required="contentRequired" :aria-invalid="Boolean(contentError)" :aria-describedby="`${id}-content-hint${contentError ? ` ${id}-content-error` : ''}`"
              :placeholder="contentRequired ? '说明已完成的工作、当前进展和按时完成的依据' : '可补充当前安排或进展'"
              class="w-full resize-y rounded-md border border-slate-200 px-3 py-2 text-sm text-slate-900 focus:border-blue-400 focus:outline-none focus:ring-2 focus:ring-blue-100" />
            <p v-if="contentError" :id="`${id}-content-error`" class="text-sm text-red-600" role="alert">{{ contentError }}</p>
            <p v-if="error" class="text-sm text-red-600" role="alert">{{ error }}</p>
            </div>
            </TaskProcessLayout>
          </div>
          <footer class="task-reminder-response-footer flex justify-end gap-2 border-t border-slate-100 px-4 py-3">
            <button type="button" :disabled="busy" @click="requestClose"
              class="inline-flex h-8 items-center rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-600 hover:bg-slate-50 focus-visible:outline-blue-500 disabled:opacity-50">取消</button>
            <button type="submit" :disabled="busy || blocked"
              class="inline-flex h-8 items-center rounded-md bg-blue-600 px-3 text-sm text-white hover:bg-blue-700 focus-visible:outline-blue-500 disabled:bg-slate-300">{{ busy ? '保存中' : '提交回应' }}</button>
          </footer>
        </form>
        <UnsavedChangesDialog :open="discardOpen" inline
          message="进度说明尚未提交，放弃后本次填写的内容不会保留。"
          @cancel="cancelDiscard" @confirm="confirmDiscard" />
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.task-reminder-response-dialog { width: min(1000px, calc(100vw - 32px)); }
.task-reminder-response-dialog:not(.task-process-anchored) { position: relative; }
.task-process-anchored .task-reminder-response-footer { justify-content: center; padding-block: 6px; }
.task-reminder-required { margin-left: 4px; color: var(--task-danger); }
</style>

<style src="./task-process-anchored.css"></style>
