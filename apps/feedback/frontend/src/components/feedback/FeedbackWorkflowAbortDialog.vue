<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { Ban, LoaderCircle, X } from "@lucide/vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  currentStage: { type: String, default: "" },
  busy: { type: Boolean, default: false },
  error: { type: String, default: "" },
});
const emit = defineEmits(["cancel", "confirm"]);

const instanceId = useId();
const titleId = `${instanceId}-title`;
const descriptionId = `${instanceId}-description`;
const errorId = `${instanceId}-error`;
const dialogRef = ref(null);
const reasonInputRef = ref(null);
const reason = ref("");
let triggerElement = null;

function cancel() {
  if (!props.busy) emit("cancel");
}

function confirm() {
  const normalized = reason.value.trim();
  if (!props.busy && normalized) emit("confirm", normalized);
}

function focusableElements() {
  if (!dialogRef.value) return [];
  return [...dialogRef.value.querySelectorAll("button:not([disabled]), textarea:not([disabled])")]
    .filter((element) => element.getClientRects().length > 0);
}

function handleKeydown(event) {
  if (!props.open) return;
  if (event.key === "Escape") {
    event.preventDefault();
    cancel();
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = focusableElements();
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

function restoreFocus() {
  const target = triggerElement;
  triggerElement = null;
  window.setTimeout(() => {
    if (target?.isConnected) target.focus?.();
  }, 0);
}

watch(() => props.open, async (open) => {
  if (open) {
    triggerElement = document.activeElement;
    reason.value = "";
    window.addEventListener("keydown", handleKeydown, true);
    await nextTick();
    reasonInputRef.value?.focus?.();
  } else {
    window.removeEventListener("keydown", handleKeydown, true);
    restoreFocus();
  }
}, { immediate: true });

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown, true);
  if (props.open) restoreFocus();
});
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-[260] flex items-center justify-center bg-slate-950/40 p-4" v-backdrop-dismiss="cancel">
      <section
        ref="dialogRef"
        class="w-full max-w-[440px] overflow-hidden rounded-lg border border-slate-200 bg-white shadow-2xl"
        role="alertdialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        :aria-describedby="error ? `${descriptionId} ${errorId}` : descriptionId"
      >
        <header class="flex items-start gap-3 border-b border-slate-100 px-5 py-4">
          <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-red-50 text-red-600"><Ban class="h-4.5 w-4.5" /></span>
          <div class="min-w-0 flex-1">
            <h2 :id="titleId" class="text-base font-semibold text-slate-900">终止放弃任务</h2>
            <p :id="descriptionId" class="mt-1 text-sm leading-6 text-slate-500">当前阶段：{{ currentStage || "-" }}。终止后记录进入“终止放弃”阶段。</p>
          </div>
          <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="关闭终止放弃窗口" :disabled="busy" @click="cancel"><X class="h-4 w-4" /></button>
        </header>

        <div class="px-5 py-4">
          <label for="feedback-workflow-abort-reason" class="mb-2 block text-sm font-semibold text-slate-800">终止原因 <span class="text-red-500">*</span></label>
          <textarea
            id="feedback-workflow-abort-reason"
            ref="reasonInputRef"
            v-model="reason"
            rows="5"
            maxlength="500"
            class="w-full resize-none rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm leading-6 text-slate-800 outline-none placeholder:text-slate-400 focus:border-red-400 focus:ring-2 focus:ring-red-100"
            placeholder="请填写终止或放弃的具体原因"
            :disabled="busy"
            :aria-invalid="Boolean(error)"
            :aria-describedby="error ? errorId : undefined"
          />
          <div class="mt-1 flex items-start justify-between gap-3">
            <p v-if="error" :id="errorId" class="text-sm leading-5 text-red-700" role="alert">{{ error }}</p>
            <span class="ml-auto shrink-0 text-xs text-slate-400">{{ reason.length }}/500</span>
          </div>
        </div>

        <footer class="flex justify-end gap-2 border-t border-slate-100 bg-slate-50 px-5 py-3.5">
          <button type="button" class="inline-flex h-9 items-center rounded-md border border-slate-200 bg-white px-4 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-50" :disabled="busy" @click="cancel">取消</button>
          <button type="button" data-ai-action="feedback.workflow.abort.confirm" class="inline-flex h-9 min-w-[104px] items-center justify-center gap-2 rounded-md bg-red-600 px-4 text-sm font-semibold text-white hover:bg-red-700 disabled:cursor-not-allowed disabled:bg-red-300" :disabled="busy || !reason.trim()" @click="confirm">
            <LoaderCircle v-if="busy" class="h-4 w-4 animate-spin" />
            {{ busy ? "提交中..." : "确认终止" }}
          </button>
        </footer>
      </section>
    </div>
  </Teleport>
</template>
