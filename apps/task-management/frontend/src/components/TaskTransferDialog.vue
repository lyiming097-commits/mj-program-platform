<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { ShieldCheck, X } from "@lucide/vue";

import ExampleDetailEditPicker from "@/components/examples/ExampleDetailEditPicker.vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  task: { type: Object, required: true },
  options: { type: Array, default: () => [] },
  modelValue: { type: String, default: "" },
  busy: { type: Boolean, default: false },
  error: { type: String, default: "" },
});

const emit = defineEmits(["cancel", "update:modelValue", "submit"]);

const dialogRef = ref(null);
const validationError = ref("");
const instanceId = useId().replace(/:/g, "");
const titleId = `task-transfer-${instanceId}-title`;
const descriptionId = `task-transfer-${instanceId}-description`;
const fieldId = `task-transfer-${instanceId}-assignee`;
const errorId = `task-transfer-${instanceId}-error`;
let triggerElement = null;
let restoreFocusTimer = null;

const selection = computed({
  get: () => String(props.modelValue || "").trim(),
  set: (value) => {
    validationError.value = "";
    emit("update:modelValue", String(value || "").trim());
  },
});

function text(value) {
  return String(value ?? "").trim();
}

function assignmentValue(type, id) {
  const normalizedType = ["employee", "department"].includes(type) ? type : "";
  const normalizedId = text(id);
  return normalizedType && normalizedId ? `${normalizedType}:${normalizedId}` : "";
}

const currentAssignment = computed(() => {
  if (props.task?.assigneeDepartmentId) return {
    value: assignmentValue("department", props.task.assigneeDepartmentId),
    label: text(props.task.assigneeDepartmentName) || text(props.task.assigneeDepartmentId),
  };
  const assignees = Array.isArray(props.task?.assignees) ? props.task.assignees : [];
  const assigneeIds = Array.isArray(props.task?.assigneeUserIds)
    ? props.task.assigneeUserIds.map(text).filter(Boolean)
    : [];
  const assigneeNames = Array.isArray(props.task?.assigneeUserNames)
    ? props.task.assigneeUserNames.map(text).filter(Boolean)
    : [];
  const firstAssignee = assignees.find((item) => text(
    item?.userId ?? item?.user_id ?? item?.id,
  ));
  const employeeId = text(
    firstAssignee?.userId
      ?? firstAssignee?.user_id
      ?? firstAssignee?.id
      ?? assigneeIds[0]
      ?? props.task?.assigneeUserId
      ?? props.task?.assignee_user_id,
  );
  if (employeeId) {
    return {
      value: assignmentValue("employee", employeeId),
      label: text(
        firstAssignee?.userName
          ?? firstAssignee?.user_name
          ?? firstAssignee?.name
          ?? assigneeNames[0]
          ?? props.task?.assigneeUserName
          ?? props.task?.assignee_user_name,
      ) || employeeId,
    };
  }

  return { value: "", label: "待分配" };
});

const assignmentOptions = computed(() => props.options.filter((option) => (
  /^(employee|department):.+/.test(String(option?.value || ""))
)));

const visibleError = computed(() => validationError.value || text(props.error));
const canSubmit = computed(() => Boolean(
  assignmentOptions.value.some(option => option.value === selection.value)
  && selection.value !== currentAssignment.value.value
  && !props.busy,
));
const describedBy = computed(() => [
  descriptionId,
  visibleError.value ? errorId : "",
].filter(Boolean).join(" "));

const FOCUSABLE_SELECTOR = [
  'button:not([disabled]):not([tabindex="-1"])',
  'a[href]:not([tabindex="-1"])',
  'input:not([disabled]):not([tabindex="-1"])',
  'select:not([disabled]):not([tabindex="-1"])',
  'textarea:not([disabled]):not([tabindex="-1"])',
  '[contenteditable="true"]:not([tabindex="-1"])',
  '[tabindex]:not([tabindex="-1"])',
].join(",");

function focusableElements() {
  if (!dialogRef.value) return [];
  return [...dialogRef.value.querySelectorAll(FOCUSABLE_SELECTOR)]
    .filter((element) => element.getClientRects().length > 0);
}

function focusPicker() {
  if (!props.open) return;
  nextTick(() => {
    if (!props.open) return;
    const input = dialogRef.value?.querySelector('[role="combobox"]:not([disabled])');
    (input || focusableElements()[0] || dialogRef.value)?.focus?.();
  });
}

function requestClose() {
  if (!props.busy) emit("cancel");
}


function submit() {
  if (props.busy) return;
  if (!assignmentOptions.value.some(option => option.value === selection.value)) {
    validationError.value = "请选择新负责人";
    focusPicker();
    return;
  }
  if (selection.value === currentAssignment.value.value) {
    validationError.value = "新负责人不能与当前负责人相同";
    focusPicker();
    return;
  }
  validationError.value = "";
  emit("submit", { assignmentValue: selection.value });
}

function restoreTriggerFocus() {
  window.clearTimeout(restoreFocusTimer);
  const target = triggerElement;
  triggerElement = null;
  restoreFocusTimer = window.setTimeout(() => {
    restoreFocusTimer = null;
    if (target?.isConnected) target.focus?.({ preventScroll: true });
  }, 0);
}

function handleKeydown(event) {
  if (!props.open || !dialogRef.value) return;
  const eventTarget = typeof Element !== "undefined" && event.target instanceof Element
    ? event.target
    : null;
  const nestedDialog = eventTarget?.closest?.('[role="dialog"][aria-modal="true"]');
  if (nestedDialog && nestedDialog !== dialogRef.value) return;

  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    requestClose();
    return;
  }
  if (event.key !== "Tab") return;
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
    validationError.value = "";
    window.addEventListener("keydown", handleKeydown);
    await nextTick();
    focusPicker();
  } else if (!open && wasOpen) {
    window.removeEventListener("keydown", handleKeydown);
    validationError.value = "";
    restoreTriggerFocus();
  }
}, { immediate: true });

watch(() => props.task?.id, () => {
  validationError.value = "";
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown);
  window.clearTimeout(restoreFocusTimer);
  if (props.open) restoreTriggerFocus();
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="task-transfer-dialog-backdrop"
      data-task-transfer-dialog
      data-ai-surface="task.transfer.dialog"
      v-backdrop-dismiss="requestClose"
    >
      <section
        ref="dialogRef"
        class="task-transfer-dialog"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        :aria-describedby="describedBy"
        :aria-busy="busy ? 'true' : undefined"
        tabindex="-1"
        @click.stop
      >
        <header class="task-transfer-dialog-header">
          <div>
            <h2 :id="titleId">转交任务</h2>
            <p :id="descriptionId" :title="currentAssignment.label">
              当前负责人：{{ currentAssignment.label }}
            </p>
          </div>
          <button
            type="button"
            class="task-transfer-dialog-close"
            aria-label="关闭转交窗口"
            title="关闭"
            :disabled="busy"
            data-ai-action="task.transfer.close"
            @click="requestClose"
          >
            <X :size="17" aria-hidden="true" />
          </button>
        </header>

        <form class="task-transfer-dialog-form" data-ai-surface="task.transfer.form" @submit.prevent="submit">
          <div class="task-transfer-dialog-body">
            <fieldset :aria-describedby="visibleError ? errorId : undefined">
              <legend>新负责人 <span aria-hidden="true">*</span></legend>
              <ExampleDetailEditPicker
                v-model="selection"
                :input-id="fieldId"
                :options="assignmentOptions"
                :disabled="busy"
                aria-label="新负责人（必选）"
                placeholder="请选择分配对象"
                search-placeholder="搜索名称、ID或拼音"
                empty-text="暂无可转交的对象"
                menu-width-class="w-full"
                data-ai-field="task.transfer.assignee"
              />
              <p v-if="visibleError" :id="errorId" class="task-transfer-dialog-error" role="alert">
                {{ visibleError }}
              </p>
            </fieldset>
          </div>

          <footer class="task-transfer-dialog-footer">
            <button
              type="button"
              class="task-transfer-dialog-button"
              :disabled="busy"
              data-ai-action="task.transfer.cancel"
              @click="requestClose"
            >取消</button>
            <button
              type="submit"
              class="task-transfer-dialog-button is-primary"
              :disabled="!canSubmit"
              :aria-busy="busy ? 'true' : undefined"
              data-ai-action="task.transfer.submit"
            ><ShieldCheck v-if="task.taskAdministratorMode === true" :size="12" aria-label="管理员操作" />{{ busy ? "保存中" : "保存" }}</button>
          </footer>
        </form>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.task-transfer-dialog-backdrop {
  position: fixed;
  inset: 0;
  z-index: 110;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgb(15 23 42 / 42%);
  padding: 20px;
}

.task-transfer-dialog {
  display: flex;
  width: min(440px, calc(100vw - 40px));
  height: 430px;
  max-height: calc(100dvh - 40px);
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--task-border);
  border-radius: var(--task-radius);
  background: var(--task-surface);
  box-shadow: 0 20px 48px rgb(15 23 42 / 22%);
}

.task-transfer-dialog-header {
  display: flex;
  flex: 0 0 auto;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid var(--task-border);
  padding: 16px 20px;
}

.task-transfer-dialog-header > div {
  min-width: 0;
  flex: 1;
}

.task-transfer-dialog-header h2,
.task-transfer-dialog-header p {
  margin: 0;
}

.task-transfer-dialog-header h2 {
  color: var(--task-text);
  font-size: 16px;
  font-weight: 700;
  line-height: 24px;
}

.task-transfer-dialog-header p {
  overflow: hidden;
  margin-top: 2px;
  color: var(--task-muted);
  font-size: 12px;
  line-height: 18px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-transfer-dialog-close {
  display: inline-flex;
  width: 32px;
  height: 32px;
  flex: 0 0 32px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--task-muted);
}

.task-transfer-dialog-close:hover:not(:disabled) {
  background: var(--task-surface-soft);
  color: var(--task-text);
}

.task-transfer-dialog-form {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
}

.task-transfer-dialog-body {
  min-height: 0;
  flex: 1;
  overflow-y: auto;
  padding: 18px 20px 20px;
}

.task-transfer-dialog-body fieldset {
  min-width: 0;
  margin: 0;
  border: 0;
  padding: 0;
}

.task-transfer-dialog-body legend {
  display: block;
  width: 100%;
  margin-bottom: 8px;
  padding: 0;
  color: var(--task-body);
  font-size: 13px;
  font-weight: 650;
  line-height: 20px;
}

.task-transfer-dialog-body legend span {
  color: var(--task-danger);
}

.task-transfer-dialog-error {
  margin: 8px 0 0;
  color: var(--task-danger);
  font-size: 12px;
  line-height: 18px;
  overflow-wrap: anywhere;
}

.task-transfer-dialog-footer {
  display: flex;
  flex: 0 0 auto;
  justify-content: flex-end;
  gap: 8px;
  border-top: 1px solid var(--task-border);
  background: var(--task-surface-soft);
  padding: 12px 20px;
}

.task-transfer-dialog-button {
  gap: 4px;
  display: inline-flex;
  height: 32px;
  min-width: 76px;
  align-items: center;
  justify-content: center;
  border: 1px solid #dbe3ee;
  border-radius: 6px;
  background: #ffffff;
  padding: 0 12px;
  color: #475569;
  font-size: 12px;
  font-weight: 650;
  line-height: 18px;
  transition: border-color 150ms ease, background-color 150ms ease, color 150ms ease;
  white-space: nowrap;
}

.task-transfer-dialog-button:hover:not(:disabled) {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
}

.task-transfer-dialog-button.is-primary {
  border-color: #2563eb;
  background: #2563eb;
  color: #ffffff;
}

.task-transfer-dialog-button.is-primary:hover:not(:disabled) {
  border-color: #1d4ed8;
  background: #1d4ed8;
  color: #ffffff;
}

.task-transfer-dialog-close:focus-visible,
.task-transfer-dialog-button:focus-visible {
  outline: 2px solid #93c5fd;
  outline-offset: 2px;
}

.task-transfer-dialog-close:disabled,
.task-transfer-dialog-button:disabled {
  cursor: not-allowed;
  opacity: .48;
}
</style>
