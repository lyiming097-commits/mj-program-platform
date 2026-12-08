<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { ArrowRightLeft, LoaderCircle, Star, X } from "@lucide/vue";
import { PlatformEmployeePicker } from "@platform-ui";

import { apiGet } from "@/api";
import RichTextEditor from "@/components/feedback/RichTextEditor.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { normalizeEmployee, richTextToPlainText, sanitizeRichHtml } from "@/lib/feedback";

const props = defineProps({
  open: { type: Boolean, default: false },
  item: { type: Object, required: true },
  busy: { type: Boolean, default: false },
  error: { type: String, default: "" },
});

const emit = defineEmits(["cancel", "dirty-change", "submit"]);

const EMPLOYEE_SEARCH_LIMIT = 20;
const EMPLOYEE_SEARCH_DELAY_MS = 180;
const FOCUSABLE_SELECTOR = [
  'button:not([disabled]):not([tabindex="-1"])',
  'a[href]:not([tabindex="-1"])',
  'input:not([disabled]):not([tabindex="-1"])',
  'select:not([disabled]):not([tabindex="-1"])',
  'textarea:not([disabled]):not([tabindex="-1"])',
  '[contenteditable="true"]:not([tabindex="-1"])',
  '[tabindex]:not([tabindex="-1"])',
].join(",");

const instanceId = useId();
const titleId = `${instanceId}-title`;
const descriptionId = `${instanceId}-description`;
const directoryErrorId = `${instanceId}-directory-error`;
const submitErrorId = `${instanceId}-submit-error`;
const editorId = `${instanceId}-transfer-note`;
const dialogRef = ref(null);
const employees = ref([]);
const selectedEmployeeFallback = ref(null);
const assigneeUserId = ref("");
const orgRevision = ref("");
const employeeLoading = ref(false);
const directoryError = ref("");
const submitErrorDismissed = ref(false);
const submitIntent = ref("");
const contentHtml = ref("");
const discardOpen = ref(false);
const desktopViewport = window.matchMedia("(min-width: 768px)");
const isDesktopViewport = ref(desktopViewport.matches);
let directorySequence = 0;
let directorySearchTimer = null;
let triggerElement = null;
let restoreFocusTimer = null;
let disposed = false;

const currentAssigneeUserId = computed(() => String(props.item?.assigneeUserId || "").trim());
const currentAssigneeName = computed(() => (
  String(props.item?.assigneeName || "").trim() || currentAssigneeUserId.value || "-"
));
const selectedEmployee = computed(() => (
  employees.value.find((employee) => employee.userId === assigneeUserId.value)
  || (selectedEmployeeFallback.value?.userId === assigneeUserId.value
    ? selectedEmployeeFallback.value
    : null)
));
const assigneeChanged = computed(() => Boolean(
  assigneeUserId.value && assigneeUserId.value !== currentAssigneeUserId.value,
));
const hasNote = computed(() => Boolean(richTextToPlainText(contentHtml.value)));
const dirty = computed(() => assigneeChanged.value || hasNote.value);
const isSubmitting = computed(() => props.busy || Boolean(submitIntent.value));
const canSubmit = computed(() => Boolean(
  assigneeChanged.value
  && orgRevision.value
  && !employeeLoading.value
  && !directoryError.value
  && !isSubmitting.value,
));
const transferSubmitting = computed(() => submitIntent.value === "transfer");
const transferAndFollowSubmitting = computed(() => submitIntent.value === "transfer-and-follow");
const visibleSubmitError = computed(() => (
  submitErrorDismissed.value ? "" : String(props.error || "").trim()
));
const describedBy = computed(() => [
  descriptionId,
  directoryError.value ? directoryErrorId : "",
  visibleSubmitError.value ? submitErrorId : "",
].filter(Boolean).join(" "));

function focusableElements() {
  if (!dialogRef.value) return [];
  return [...dialogRef.value.querySelectorAll(FOCUSABLE_SELECTOR)]
    .filter((element) => element.getClientRects().length > 0);
}

function focusAssigneePicker() {
  if (!props.open) return;
  nextTick(() => {
    if (!props.open) return;
    const input = dialogRef.value?.querySelector('[role="combobox"]:not([disabled])');
    (input || focusableElements()[0] || dialogRef.value)?.focus?.();
  });
}

function resetState() {
  window.clearTimeout(directorySearchTimer);
  directorySearchTimer = null;
  directorySequence += 1;
  employees.value = [];
  selectedEmployeeFallback.value = null;
  assigneeUserId.value = "";
  orgRevision.value = "";
  employeeLoading.value = false;
  directoryError.value = "";
  submitErrorDismissed.value = false;
  submitIntent.value = "";
  contentHtml.value = "";
  discardOpen.value = false;
}

function applyDirectory(data) {
  employees.value = (Array.isArray(data?.items) ? data.items : [])
    .map(normalizeEmployee)
    .filter((employee) => (
      employee.userId && employee.userId !== currentAssigneeUserId.value
    ));
  orgRevision.value = String(data?.orgRevision ?? "").trim();
  if (!orgRevision.value) {
    directoryError.value = "人员目录版本不可用，请重新加载后再保存";
  }
}

async function requestEmployeeDirectory(keyword, sequence) {
  try {
    const data = await apiGet("/api/feedback/directory/employees", {
      keyword,
      limit: EMPLOYEE_SEARCH_LIMIT,
      offset: 0,
    });
    if (disposed || !props.open || sequence !== directorySequence) return;
    applyDirectory(data);
  } catch (error) {
    if (disposed || !props.open || sequence !== directorySequence) return;
    employees.value = [];
    orgRevision.value = "";
    directoryError.value = error instanceof Error ? error.message : "人员目录加载失败";
  } finally {
    if (!disposed && props.open && sequence === directorySequence) {
      employeeLoading.value = false;
    }
  }
}

function beginEmployeeDirectoryRequest() {
  const sequence = ++directorySequence;
  employeeLoading.value = true;
  directoryError.value = "";
  return sequence;
}

function queueEmployeeDirectorySearch(keyword = "", options = {}) {
  if (!props.open) return;
  window.clearTimeout(directorySearchTimer);
  directorySearchTimer = null;
  const normalizedKeyword = String(keyword || "").trim();
  const sequence = beginEmployeeDirectoryRequest();
  if (options?.immediate) {
    requestEmployeeDirectory(normalizedKeyword, sequence);
    return;
  }
  directorySearchTimer = window.setTimeout(() => {
    directorySearchTimer = null;
    requestEmployeeDirectory(normalizedKeyword, sequence);
  }, EMPLOYEE_SEARCH_DELAY_MS);
}

function retryDirectory() {
  if (isSubmitting.value) return;
  queueEmployeeDirectorySearch("", { immediate: true });
  focusAssigneePicker();
}

function updateAssignee(value) {
  const nextUserId = String(value || "").trim();
  assigneeUserId.value = nextUserId === currentAssigneeUserId.value ? "" : nextUserId;
  selectedEmployeeFallback.value = employees.value.find(
    (employee) => employee.userId === assigneeUserId.value,
  ) || null;
  submitErrorDismissed.value = true;
}

function requestClose() {
  if (isSubmitting.value) return;
  if (hasNote.value) discardOpen.value = true;
  else emit("cancel");
}

function discardAndClose() {
  if (isSubmitting.value) return;
  discardOpen.value = false;
  emit("cancel");
}

function submit(followAfterTransfer = false) {
  if (!canSubmit.value) return;
  submitIntent.value = followAfterTransfer ? "transfer-and-follow" : "transfer";
  submitErrorDismissed.value = false;
  emit("submit", {
    assigneeUserId: assigneeUserId.value,
    orgRevision: orgRevision.value,
    followAfterTransfer,
    contentHtml: hasNote.value ? sanitizeRichHtml(contentHtml.value) : "",
  });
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
  if (!props.open || !dialogRef.value || event.defaultPrevented) return;
  const nestedDialog = event.target?.closest?.('[role="dialog"][aria-modal="true"], [role="alertdialog"][aria-modal="true"]');
  if (nestedDialog && nestedDialog !== dialogRef.value) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    requestClose();
    return;
  }
  if (event.key !== "Tab") return;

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

function updateViewport(event) {
  isDesktopViewport.value = event.matches;
}
desktopViewport.addEventListener("change", updateViewport);

watch(dirty, (value) => emit("dirty-change", value), { immediate: true });
watch(() => props.busy, (busy, wasBusy) => {
  if (!busy && wasBusy) submitIntent.value = "";
});
watch(() => props.error, (error, previousError) => {
  submitErrorDismissed.value = false;
  const message = String(error || "").trim();
  if (
    props.open
    && message
    && message !== String(previousError || "").trim()
    && /组织架构.*(?:变化|更新)|公司人员目录.*更新|组织架构版本/.test(message)
  ) {
    queueEmployeeDirectorySearch("", { immediate: true });
  }
});
watch(() => props.open, async (open, wasOpen) => {
  if (open && !wasOpen) {
    window.clearTimeout(restoreFocusTimer);
    restoreFocusTimer = null;
    triggerElement = document.activeElement;
    resetState();
    window.addEventListener("keydown", handleKeydown);
    await nextTick();
    focusAssigneePicker();
  } else if (!open && wasOpen) {
    window.removeEventListener("keydown", handleKeydown);
    resetState();
    restoreTriggerFocus();
  }
}, { immediate: true });

onBeforeUnmount(() => {
  disposed = true;
  desktopViewport.removeEventListener("change", updateViewport);
  window.removeEventListener("keydown", handleKeydown);
  window.clearTimeout(directorySearchTimer);
  window.clearTimeout(restoreFocusTimer);
  directorySequence += 1;
  if (props.open) restoreTriggerFocus();
  emit("dirty-change", false);
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 z-[290] flex items-center justify-center bg-slate-950/40 p-3 sm:p-4"
      data-feedback-transfer-dialog
      v-backdrop-dismiss="requestClose"
    >
      <section
        ref="dialogRef"
        class="flex h-[430px] max-h-[calc(100dvh-1.5rem)] w-full max-w-[440px] flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-2xl sm:max-h-[calc(100dvh-2rem)] md:h-auto md:max-w-[560px]"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        :aria-describedby="describedBy"
        :aria-busy="isSubmitting ? 'true' : undefined"
        tabindex="-1"
        @click.stop
      >
        <header class="flex shrink-0 items-start gap-3 border-b border-slate-100 px-4 py-4 sm:px-5">
          <div class="min-w-0 flex-1">
            <h2 :id="titleId" class="truncate text-base font-semibold text-slate-900">转交任务</h2>
            <p :id="descriptionId" class="mt-1 truncate text-xs text-slate-500" :title="currentAssigneeName">
              当前负责人：{{ currentAssigneeName }}
            </p>
          </div>
          <button
            type="button"
            class="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
            data-ai-action="feedback.transfer.close"
            aria-label="关闭转交窗口"
            title="关闭"
            :disabled="isSubmitting"
            @click="requestClose"
          >
            <X class="h-4 w-4" aria-hidden="true" />
          </button>
        </header>

        <form class="flex min-h-0 flex-1 flex-col" data-feedback-transfer-form @submit.prevent="submit(false)">
          <div class="min-h-0 flex-1 overflow-y-auto px-4 py-4 [scrollbar-width:none] sm:px-5">
            <label for="feedback-transfer-assignee" class="mb-2 block text-sm font-semibold text-slate-800">
              新负责人 <span class="text-red-500" aria-hidden="true">*</span>
            </label>
            <PlatformEmployeePicker
              input-id="feedback-transfer-assignee"
              :model-value="assigneeUserId"
              :employees="employees"
              :selected-employee="selectedEmployee"
              :loading="employeeLoading"
              :disabled="isSubmitting"
              :invalid="Boolean(directoryError || visibleSubmitError)"
              @update:model-value="updateAssignee"
              @search="queueEmployeeDirectorySearch"
            />

            <div v-if="directoryError" :id="directoryErrorId" class="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 text-sm text-red-600" role="alert">
              <span class="min-w-0 flex-1 break-words">{{ directoryError }}</span>
              <button
                type="button"
                class="inline-flex h-8 shrink-0 items-center rounded-md border border-red-200 bg-white px-3 text-xs font-semibold text-red-700 transition-colors hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-50"
                data-ai-action="feedback.transfer.directory.retry"
                :disabled="isSubmitting || employeeLoading"
                @click="retryDirectory"
              >
                重新加载
              </button>
            </div>
            <div v-if="isDesktopViewport" class="mt-4">
              <label :for="editorId" class="mb-2 block text-sm font-semibold text-slate-800">
                转交说明 <span class="text-xs font-normal text-slate-400">（选填）</span>
              </label>
              <RichTextEditor
                v-model="contentHtml"
                :editor-id="editorId"
                aria-label="转交说明"
                :disabled="isSubmitting"
                :compact="true"
                :show-toolbar="true"
                :show-paste-button="true"
                placeholder="请输入转交说明，可粘贴图片"
              />
            </div>
            <p v-if="visibleSubmitError" :id="submitErrorId" class="mt-3 break-words rounded-md border border-red-100 bg-red-50 px-3 py-2 text-sm leading-5 text-red-700" role="alert">
              {{ visibleSubmitError }}
            </p>
          </div>

          <footer class="flex shrink-0 flex-wrap items-center justify-end gap-2 border-t border-slate-100 bg-slate-50 px-4 py-3.5 sm:px-5">
            <button
              type="button"
              class="inline-flex h-10 items-center justify-center rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-600 transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              data-ai-action="feedback.transfer.cancel"
              :disabled="isSubmitting"
              @click="requestClose"
            >
              取消
            </button>
            <button
              type="submit"
              class="inline-flex h-10 items-center justify-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-sm font-semibold text-slate-700 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
              data-ai-action="feedback.transfer.submit"
              :disabled="!canSubmit"
            >
              <LoaderCircle v-if="transferSubmitting" class="hidden h-4 w-4 animate-spin sm:block" aria-hidden="true" />
              <ArrowRightLeft v-else class="hidden h-4 w-4 sm:block" aria-hidden="true" />
              {{ transferSubmitting ? "转交中..." : "转交" }}
            </button>
            <button
              type="button"
              class="inline-flex h-10 items-center justify-center gap-1.5 rounded-md border border-blue-600 bg-blue-600 px-3 text-sm font-semibold text-white transition-colors hover:border-blue-700 hover:bg-blue-700 disabled:cursor-not-allowed disabled:border-blue-300 disabled:bg-blue-300"
              data-ai-action="feedback.transfer.submit-and-follow"
              :disabled="!canSubmit"
              @click="submit(true)"
            >
              <LoaderCircle v-if="transferAndFollowSubmitting" class="hidden h-4 w-4 animate-spin sm:block" aria-hidden="true" />
              <Star v-else class="hidden h-4 w-4 sm:block" aria-hidden="true" />
              <template v-if="transferAndFollowSubmitting">
                <span class="sm:hidden">转交中...</span>
                <span class="hidden sm:inline">转交并关注中...</span>
              </template>
              <template v-else>转交并关注</template>
            </button>
          </footer>
        </form>
      </section>
    </div>
  </Teleport>
  <UnsavedChangesDialog
    :open="discardOpen"
    :layer="320"
    message="转交说明尚未提交，放弃后本次填写不会保留。"
    @cancel="discardOpen = false"
    @confirm="discardAndClose"
  />
</template>
