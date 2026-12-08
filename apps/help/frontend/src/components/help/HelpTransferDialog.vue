<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { LoaderCircle, Save, X } from "@lucide/vue";
import { PlatformEmployeePicker } from "@platform-ui";

import { apiGet } from "@/api";
import { normalizeEmployee } from "@/lib/help";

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
const dialogRef = ref(null);
const employees = ref([]);
const selectedEmployeeFallback = ref(null);
const helperUserId = ref("");
const orgRevision = ref("");
const employeeLoading = ref(false);
const directoryError = ref("");
const submitErrorDismissed = ref(false);
let directorySequence = 0;
let directorySearchTimer = null;
let triggerElement = null;
let restoreFocusTimer = null;
let disposed = false;

const currentHelperUserId = computed(() => String(props.item?.helperUserId || "").trim());
const currentHelperName = computed(() => (
  String(props.item?.helperName || "").trim() || currentHelperUserId.value || "-"
));
const selectedEmployee = computed(() => (
  employees.value.find((employee) => employee.userId === helperUserId.value)
  || (selectedEmployeeFallback.value?.userId === helperUserId.value
    ? selectedEmployeeFallback.value
    : null)
));
const dirty = computed(() => Boolean(
  helperUserId.value && helperUserId.value !== currentHelperUserId.value,
));
const canSubmit = computed(() => Boolean(
  dirty.value
  && orgRevision.value
  && !employeeLoading.value
  && !directoryError.value
  && !props.busy,
));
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

function focusHelperPicker() {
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
  helperUserId.value = "";
  orgRevision.value = "";
  employeeLoading.value = false;
  directoryError.value = "";
  submitErrorDismissed.value = false;
}

function applyDirectory(data) {
  employees.value = (Array.isArray(data?.items) ? data.items : [])
    .map(normalizeEmployee)
    .filter((employee) => (
      employee.userId && employee.userId !== currentHelperUserId.value
    ));
  orgRevision.value = String(data?.orgRevision ?? "").trim();
  if (!orgRevision.value) {
    directoryError.value = "人员目录版本不可用，请重新加载后再保存";
  }
}

async function requestEmployeeDirectory(keyword, sequence) {
  try {
    const data = await apiGet("/api/help/directory/employees", {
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
  if (props.busy) return;
  queueEmployeeDirectorySearch("", { immediate: true });
  focusHelperPicker();
}

function updateHelper(value) {
  const nextUserId = String(value || "").trim();
  helperUserId.value = nextUserId === currentHelperUserId.value ? "" : nextUserId;
  selectedEmployeeFallback.value = employees.value.find(
    (employee) => employee.userId === helperUserId.value,
  ) || null;
  submitErrorDismissed.value = true;
}

function requestClose() {
  if (!props.busy) emit("cancel");
}

function submit() {
  if (!canSubmit.value) return;
  submitErrorDismissed.value = false;
  emit("submit", {
    helperUserId: helperUserId.value,
    orgRevision: orgRevision.value,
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

watch(dirty, (value) => emit("dirty-change", value), { immediate: true });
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
    focusHelperPicker();
  } else if (!open && wasOpen) {
    window.removeEventListener("keydown", handleKeydown);
    resetState();
    restoreTriggerFocus();
  }
}, { immediate: true });

onBeforeUnmount(() => {
  disposed = true;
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
      data-help-transfer-dialog
      v-backdrop-dismiss="requestClose"
    >
      <section
        ref="dialogRef"
        class="flex h-[430px] max-h-[calc(100dvh-1.5rem)] w-full max-w-[440px] flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-2xl sm:max-h-[calc(100dvh-2rem)]"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        :aria-describedby="describedBy"
        :aria-busy="busy ? 'true' : undefined"
        tabindex="-1"
        @click.stop
      >
        <header class="flex shrink-0 items-start gap-3 border-b border-slate-100 px-4 py-4 sm:px-5">
          <div class="min-w-0 flex-1">
            <h2 :id="titleId" class="truncate text-base font-semibold text-slate-900">转交求助</h2>
            <p :id="descriptionId" class="mt-1 truncate text-xs text-slate-500" :title="currentHelperName">
              当前帮助负责人：{{ currentHelperName }}
            </p>
          </div>
          <button
            type="button"
            class="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
            data-ai-action="help.transfer.close"
            aria-label="关闭转交窗口"
            title="关闭"
            :disabled="busy"
            @click="requestClose"
          >
            <X class="h-4 w-4" aria-hidden="true" />
          </button>
        </header>

        <form class="flex min-h-0 flex-1 flex-col" data-help-transfer-form @submit.prevent="submit">
          <div class="min-h-0 flex-1 overflow-y-auto px-4 py-4 [scrollbar-width:none] sm:px-5">
            <label for="help-transfer-helper" class="mb-2 block text-sm font-semibold text-slate-800">
              新帮助负责人 <span class="text-red-500" aria-hidden="true">*</span>
            </label>
            <PlatformEmployeePicker
              input-id="help-transfer-helper"
              :model-value="helperUserId"
              :employees="employees"
              :selected-employee="selectedEmployee"
              :loading="employeeLoading"
              :disabled="busy"
              :invalid="Boolean(directoryError || visibleSubmitError)"
              @update:model-value="updateHelper"
              @search="queueEmployeeDirectorySearch"
            />

            <div v-if="directoryError" :id="directoryErrorId" class="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 text-sm text-red-600" role="alert">
              <span class="min-w-0 flex-1 break-words">{{ directoryError }}</span>
              <button
                type="button"
                class="inline-flex h-8 shrink-0 items-center rounded-md border border-red-200 bg-white px-3 text-xs font-semibold text-red-700 transition-colors hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-50"
                data-ai-action="help.transfer.directory.retry"
                :disabled="busy || employeeLoading"
                @click="retryDirectory"
              >
                重新加载
              </button>
            </div>
            <p v-if="visibleSubmitError" :id="submitErrorId" class="mt-3 break-words rounded-md border border-red-100 bg-red-50 px-3 py-2 text-sm leading-5 text-red-700" role="alert">
              {{ visibleSubmitError }}
            </p>
          </div>

          <footer class="flex shrink-0 flex-wrap items-center justify-end gap-2 border-t border-slate-100 bg-slate-50 px-4 py-3.5 sm:px-5">
            <button
              type="button"
              class="inline-flex h-10 items-center justify-center rounded-md border border-slate-200 bg-white px-4 text-sm font-medium text-slate-600 transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              data-ai-action="help.transfer.cancel"
              :disabled="busy"
              @click="requestClose"
            >
              取消
            </button>
            <button
              type="submit"
              class="inline-flex h-10 min-w-[104px] items-center justify-center gap-1.5 rounded-md border border-blue-600 bg-blue-600 px-4 text-sm font-semibold text-white transition-colors hover:border-blue-700 hover:bg-blue-700 disabled:cursor-not-allowed disabled:border-blue-300 disabled:bg-blue-300"
              data-ai-action="help.transfer.submit"
              :disabled="!canSubmit"
            >
              <LoaderCircle v-if="busy" class="h-4 w-4 animate-spin" aria-hidden="true" />
              <Save v-else class="h-4 w-4" aria-hidden="true" />
              {{ busy ? "保存中..." : "保存" }}
            </button>
          </footer>
        </form>
      </section>
    </div>
  </Teleport>
</template>
