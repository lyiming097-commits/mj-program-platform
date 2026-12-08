<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { LoaderCircle, Send, X } from "@lucide/vue";

import RichTextEditor from "@/components/feedback/RichTextEditor.vue";
import { estimatedCompletionDelayDays, richTextToPlainText, sanitizeRichHtml } from "@/lib/feedback";

const props = defineProps({
  open: { type: Boolean, default: false },
  accepting: { type: Boolean, default: false },
  estimatedDate: { type: String, default: "" },
  dateSubmitLabel: { type: String, default: "确认接收任务" },
  dateBusyLabel: { type: String, default: "接收中..." },
  dateIntroduction: { type: String, default: "填写预计完成时间后接收任务" },
  expectedDate: { type: String, default: "" },
  suspended: { type: Boolean, default: false },
  title: { type: String, default: "处理任务" },
  fieldLabel: { type: String, default: "处理说明" },
  submitLabel: { type: String, default: "提交" },
  tone: { type: String, default: "primary" },
  modelValue: { type: String, default: "" },
  busy: { type: Boolean, default: false },
  error: { type: String, default: "" },
  quickInputs: { type: Array, default: () => [] },
  showToolbar: { type: Boolean, default: false },
});

const emit = defineEmits(["cancel", "submit", "update:modelValue", "update:estimatedDate"]);

const instanceId = useId();
const titleId = `${instanceId}-title`;
const errorId = `${instanceId}-error`;
const editorId = `${instanceId}-editor`;
const dialogRef = ref(null);
const editorRef = ref(null);
const dateRef = ref(null);
const delayDays = computed(() => estimatedCompletionDelayDays(props.estimatedDate, props.expectedDate));
let triggerElement = null;
let restoreFocusTimer = null;

const content = computed({
  get: () => props.modelValue,
  set: (value) => emit("update:modelValue", value),
});
const normalizedQuickInputs = computed(() => (
  [...new Set(props.quickInputs.map((value) => String(value || "").trim()).filter(Boolean))]
));

const submitButtonClass = computed(() => {
  if (props.tone === "danger") {
    return "border-red-600 bg-red-600 text-white hover:border-red-700 hover:bg-red-700 disabled:bg-red-300";
  }
  if (props.tone === "secondary") {
    return "border-slate-600 bg-slate-600 text-white hover:border-slate-700 hover:bg-slate-700 disabled:bg-slate-300";
  }
  return "border-blue-600 bg-blue-600 text-white hover:border-blue-700 hover:bg-blue-700 disabled:bg-blue-300";
});

const FOCUSABLE_SELECTOR = [
  "button:not([disabled])",
  "a[href]",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  '[contenteditable="true"]',
  '[tabindex]:not([tabindex="-1"])',
].join(",");

function focusableElements() {
  if (!dialogRef.value) return [];
  return [...dialogRef.value.querySelectorAll(FOCUSABLE_SELECTOR)]
    .filter((element) => element.getClientRects().length > 0);
}

function focusEditor() {
  if (!props.open) return;
  nextTick(() => {
    if (props.open) (props.accepting ? dateRef.value : editorRef.value)?.focus?.();
  });
}

function requestClose() {
  if (!props.busy && !props.suspended) emit("cancel");
}

function submit() {
  if (!props.busy && !props.suspended) emit("submit");
}

function applyQuickInput(value) {
  if (props.busy) return;
  const quickText = String(value || "").trim();
  if (!quickText) return;

  const currentHtml = sanitizeRichHtml(props.modelValue);
  const container = document.createElement("div");
  container.innerHTML = currentHtml;
  const meaningfulNodes = [...container.childNodes].filter((node) => {
    if (node.nodeType === Node.TEXT_NODE) return Boolean(String(node.textContent || "").trim());
    if (node.nodeType !== Node.ELEMENT_NODE) return false;
    return node.matches("img") || Boolean(node.querySelector("img")) || Boolean(richTextToPlainText(node.outerHTML));
  });
  const lastNode = meaningfulNodes.at(-1);
  const lastNodeHasImage = lastNode?.nodeType === Node.ELEMENT_NODE
    && (lastNode.matches("img") || Boolean(lastNode.querySelector("img")));
  const lastNodeText = lastNode?.nodeType === Node.TEXT_NODE
    ? String(lastNode.textContent || "").trim().replace(/\s+/g, " ")
    : lastNode ? richTextToPlainText(lastNode.outerHTML) : "";
  const alreadyEndsWithQuickText = Boolean(lastNode && !lastNodeHasImage && lastNodeText === quickText);

  if (!alreadyEndsWithQuickText) {
    if (!meaningfulNodes.length) container.replaceChildren();
    const paragraph = document.createElement("p");
    paragraph.textContent = quickText;
    container.append(paragraph);
    emit("update:modelValue", container.innerHTML);
  }
  focusEditor();
}

function restoreTriggerFocus() {
  window.clearTimeout(restoreFocusTimer);
  const target = triggerElement;
  triggerElement = null;
  if (!target) return;
  restoreFocusTimer = window.setTimeout(() => {
    restoreFocusTimer = null;
    if (target.isConnected) target.focus?.({ preventScroll: true });
  }, 0);
}

function handleKeydown(event) {
  if (!props.open || !dialogRef.value || props.suspended) return;

  // A nested image/link dialog owns keyboard handling while it is open.
  const eventTarget = typeof Element !== "undefined" && event.target instanceof Element
    ? event.target
    : null;
  const nestedDialog = eventTarget?.closest?.('[role="dialog"][aria-modal="true"], [role="alertdialog"][aria-modal="true"]');
  if (nestedDialog && nestedDialog !== dialogRef.value) return;

  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    requestClose();
    return;
  }
  if (event.key !== "Tab") return;

  // Do not pull focus back when a nested teleported dialog is active.
  if (!dialogRef.value.contains(eventTarget) && !dialogRef.value.contains(document.activeElement)) return;
  const focusable = focusableElements();
  if (!focusable.length) {
    event.preventDefault();
    dialogRef.value.focus?.();
    return;
  }
  const first = focusable[0];
  const last = focusable.at(-1);
  const active = document.activeElement;
  if (event.shiftKey && (active === first || !dialogRef.value.contains(active))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (active === last || !dialogRef.value.contains(active))) {
    event.preventDefault();
    first.focus();
  }
}

watch(() => props.open, async (open, wasOpen) => {
  if (open && !wasOpen) {
    window.clearTimeout(restoreFocusTimer);
    restoreFocusTimer = null;
    triggerElement = document.activeElement;
    window.addEventListener("keydown", handleKeydown, true);
    await nextTick();
    if (props.open) (props.accepting ? dateRef.value : editorRef.value)?.focus?.();
  } else if (!open && wasOpen) {
    window.removeEventListener("keydown", handleKeydown, true);
    restoreTriggerFocus();
  }
}, { immediate: true });

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown, true);
  window.clearTimeout(restoreFocusTimer);
  if (props.open) restoreTriggerFocus();
});

defineExpose({ focus: focusEditor });
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 z-[280] flex items-center justify-center bg-slate-950/40 p-4"
      data-feedback-process-action-dialog
      v-backdrop-dismiss="requestClose"
    >
      <section
        ref="dialogRef"
        class="flex max-h-[calc(100dvh-2rem)] w-full max-w-[560px] flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-2xl"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        :aria-describedby="error ? errorId : undefined"
        :aria-busy="busy ? 'true' : undefined"
        :inert="suspended || undefined"
        tabindex="-1"
        @click.stop
      >
        <header class="flex shrink-0 items-start gap-3 border-b border-slate-100 px-5 py-4">
          <div class="min-w-0 flex-1">
            <h2 :id="titleId" class="truncate text-base font-semibold text-slate-900">{{ title }}</h2>
            <p class="mt-1 text-xs text-slate-500">{{ accepting ? dateIntroduction : `填写${fieldLabel}` }}</p>
          </div>
          <button
            type="button"
            class="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
            data-ai-action="feedback.process.close"
            aria-label="关闭处理窗口"
            title="关闭"
            :disabled="busy"
            @click="requestClose"
          >
            <X class="h-4 w-4" aria-hidden="true" />
          </button>
        </header>

        <form class="flex min-h-0 flex-1 flex-col" :novalidate="accepting" @submit.prevent="submit">
          <div class="min-h-0 flex-1 overflow-y-auto px-5 py-4">
            <template v-if="accepting">
              <dl class="mb-5 flex items-center justify-between gap-4 rounded-md bg-slate-50 px-3 py-3 text-sm">
                <dt class="text-slate-500">期望完成时间</dt>
                <dd class="font-mono font-medium text-slate-800">{{ expectedDate || '未设置' }}</dd>
              </dl>
              <label :for="editorId" class="mb-2 block text-sm font-semibold text-slate-800">预计完成时间 <span class="text-red-500" aria-hidden="true">*</span></label>
              <input
                :id="editorId" ref="dateRef" type="date" required :value="estimatedDate" :disabled="busy"
                aria-required="true" :aria-invalid="error ? 'true' : undefined" :aria-describedby="error ? errorId : undefined"
                data-ai-field="feedback.accept.estimated-date"
                class="h-11 w-full rounded-md border border-slate-300 bg-white px-3 text-sm text-slate-900 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:opacity-50"
                @input="emit('update:estimatedDate', $event.target.value)"
              />
              <p class="mt-3 text-sm" :class="delayDays > 0 ? 'text-amber-700' : 'text-slate-500'" aria-live="polite" data-feedback-accept-delay>
                {{ !expectedDate ? '未设置期望完成时间，无法计算延期天数' : delayDays === null ? '填写日期后显示延期天数' : `预计延期 ${delayDays} 天` }}
              </p>
            </template>
            <template v-else>
            <slot name="before-content" />
            <label :for="editorId" class="mb-2 block text-sm font-semibold text-slate-800">
              {{ fieldLabel }} <span class="text-red-500" aria-hidden="true">*</span>
            </label>
            <RichTextEditor
              :id="`${editorId}-wrapper`"
              ref="editorRef"
              v-model="content"
              :editor-id="editorId"
              :aria-label="fieldLabel"
              :aria-describedby="error ? errorId : undefined"
              :invalid="Boolean(error)"
              :disabled="busy"
              :compact="true"
              :show-toolbar="showToolbar"
              :show-paste-button="true"
              placeholder="请输入内容，可粘贴图片"
            />
            </template>
            <p v-if="error" :id="errorId" class="mt-2 break-words text-sm leading-5 text-red-600" role="alert">{{ error }}</p>
          </div>

          <footer class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-slate-100 bg-slate-50 px-5 py-3.5">
            <div v-if="normalizedQuickInputs.length" class="flex min-w-0 items-center gap-2" role="group" aria-label="快捷输入">
              <span class="shrink-0 text-xs font-medium text-slate-400">快捷输入</span>
              <button
                v-for="value in normalizedQuickInputs"
                :key="value"
                type="button"
                class="inline-flex h-9 shrink-0 items-center justify-center rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-900 shadow-sm transition-colors hover:border-slate-300 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                :aria-label="`快速输入${value}`"
                data-ai-action="feedback.process.quick-fill"
                :data-quick-input="value"
                :disabled="busy"
                @click="applyQuickInput(value)"
              >
                {{ value }}
              </button>
            </div>
            <div v-if="accepting" class="flex w-full items-center justify-between gap-3">
              <button type="submit" class="inline-flex h-10 items-center justify-center gap-1.5 rounded-md border border-blue-600 bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50" data-ai-action="feedback.accept.confirm" :disabled="busy">
                <LoaderCircle v-if="busy" class="h-4 w-4 animate-spin" aria-hidden="true" />{{ busy ? dateBusyLabel : dateSubmitLabel }}
              </button>
              <button type="button" class="inline-flex h-10 items-center justify-center rounded-md border border-slate-200 bg-white px-4 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50" data-ai-action="feedback.accept.cancel" :disabled="busy" @click="requestClose">取消</button>
            </div>
            <div v-else class="ml-auto flex shrink-0 items-center gap-2">
              <button
                type="button"
                class="inline-flex h-10 items-center justify-center rounded-md border border-slate-200 bg-white px-4 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                data-ai-action="feedback.process.cancel"
                :disabled="busy"
                @click="requestClose"
              >
                取消
              </button>
              <button
                type="submit"
                class="inline-flex h-10 min-w-[112px] items-center justify-center gap-1.5 rounded-md border px-4 text-sm font-semibold disabled:cursor-not-allowed"
                :class="submitButtonClass"
                data-ai-action="feedback.process.submit"
                :disabled="busy"
              >
                <LoaderCircle v-if="busy" class="h-4 w-4 animate-spin" aria-hidden="true" />
                <Send v-else class="h-4 w-4" aria-hidden="true" />
                {{ busy ? "提交中..." : submitLabel }}
              </button>
            </div>
          </footer>
        </form>
      </section>
    </div>
  </Teleport>
</template>
