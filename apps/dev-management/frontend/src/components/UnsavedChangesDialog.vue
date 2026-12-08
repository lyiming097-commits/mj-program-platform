<script setup>
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import DevManagementLayerTransition from "./DevManagementLayerTransition.vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: "是否放弃修改" },
  message: {
    type: String,
    default: "当前页面的修改尚未保存，离开后本次修改不会保留。",
  },
  errorMessage: { type: String, default: "" },
  cancelText: { type: String, default: "继续编辑" },
  showCancel: { type: Boolean, default: true },
  discardText: { type: String, default: "" },
  confirmText: { type: String, default: "确认放弃" },
  confirmAction: { type: String, default: "" },
  confirmTone: { type: String, default: "danger" },
  confirmDisabled: { type: Boolean, default: false },
  busy: { type: Boolean, default: false },
  appearance: { type: String, default: "default" },
  zIndex: { type: [Number, String], default: 2300 },
  fallbackFocusSelector: { type: String, default: "" },
  restoreFocus: { type: Boolean, default: true },
});
const emit = defineEmits(["cancel", "discard", "confirm", "after-leave"]);

const cancelButtonRef = ref(null);
const confirmButtonRef = ref(null);
const dialogRef = ref(null);
const dialogId = useId();
const titleId = `${dialogId}-title`;
const descriptionId = `${dialogId}-description`;
const errorId = `${dialogId}-error`;
let previousFocus = null;

function cancel() {
  if (props.busy) return;
  emit("cancel");
}

function confirm() {
  if (props.busy || props.confirmDisabled) return;
  emit("confirm");
}

function discard() {
  if (props.busy) return;
  emit("discard");
}

function handleKeydown(event) {
  if (!props.open) {
    return;
  }
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    if (!props.busy) cancel();
    return;
  }
  if (event.key !== "Tab") {
    return;
  }

  const focusable = [...(dialogRef.value?.querySelectorAll("button:not([disabled])") || [])];
  const first = focusable[0] || dialogRef.value;
  const last = focusable.at(-1) || dialogRef.value;
  const activeElement = document.activeElement;
  const focusInsideDialog = dialogRef.value?.contains(activeElement);
  if (event.shiftKey && (activeElement === first || !focusInsideDialog)) {
    event.preventDefault();
    last?.focus?.();
  } else if (!event.shiftKey && (activeElement === last || !focusInsideDialog)) {
    event.preventDefault();
    first?.focus?.();
  }
}

function fallbackFocusTarget() {
  if (!props.fallbackFocusSelector) {
    return null;
  }
  try {
    return document.querySelector(props.fallbackFocusSelector);
  } catch {
    return null;
  }
}

watch(
  () => props.open,
  async (open) => {
    if (open) {
      previousFocus = document.activeElement;
      window.addEventListener("keydown", handleKeydown, true);
      await nextTick();
      const firstAction = dialogRef.value?.querySelector("button:not([disabled])");
      (firstAction || dialogRef.value)?.focus?.();
      return;
    }

    window.removeEventListener("keydown", handleKeydown, true);
  },
);

async function handleAfterLeave() {
  const focusTarget = previousFocus;
  previousFocus = null;
  await nextTick();
  if (props.restoreFocus) {
    const nextFocusTarget = focusTarget?.isConnected ? focusTarget : fallbackFocusTarget();
    nextFocusTarget?.focus?.();
  }
  emit("after-leave");
}

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown, true);
});
</script>

<template>
  <Teleport to="body">
    <DevManagementLayerTransition kind="dialog" @after-leave="handleAfterLeave">
      <div
        v-if="open"
        class="dev-management-modal-layer fixed inset-0 z-[2300] flex items-center justify-center bg-slate-950/40 p-4"
        :class="{ 'unsaved-changes-layer--dev-management': appearance === 'dev-management' }"
        :style="{ zIndex }"
      >
        <div
          ref="dialogRef"
          class="w-[360px] max-w-[calc(var(--platform-layout-width)-32px)] rounded-md border border-slate-200 bg-white shadow-xl"
          :class="{ 'unsaved-changes-dialog--dev-management': appearance === 'dev-management' }"
          role="alertdialog"
          aria-modal="true"
          :aria-busy="busy"
          :aria-labelledby="titleId"
          :aria-describedby="errorMessage ? `${descriptionId} ${errorId}` : descriptionId"
          tabindex="-1"
          data-dev-management-layer-panel
        >
          <div class="unsaved-changes-head border-b border-slate-100 px-4 py-4">
            <h2 :id="titleId" class="text-base font-semibold text-slate-900">{{ title }}</h2>
            <p :id="descriptionId" class="mt-1 text-sm leading-6 text-slate-500">{{ message }}</p>
            <p v-if="errorMessage" :id="errorId" class="unsaved-changes-error mt-2 text-sm text-red-700" role="alert">{{ errorMessage }}</p>
          </div>
          <div class="unsaved-changes-actions flex flex-wrap justify-end gap-2 px-4 py-3">
            <button
              v-if="showCancel"
              ref="cancelButtonRef"
              type="button"
              class="inline-flex  items-center rounded-md px-3 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50 h-8"
              :class="[
                discardText
                  ? 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                  : 'bg-blue-600 text-white hover:bg-blue-700',
                appearance === 'dev-management' ? 'unsaved-changes-button unsaved-changes-button--quiet' : '',
              ]"
              :disabled="busy"
              @click="cancel"
            >
              {{ cancelText }}
            </button>
            <button
              v-if="discardText"
              type="button"
              class="inline-flex  items-center rounded-md border border-red-200 bg-red-50 px-3 text-sm font-medium text-red-700 hover:bg-red-100 disabled:cursor-not-allowed disabled:opacity-50 h-8"
              :class="appearance === 'dev-management' ? 'unsaved-changes-button unsaved-changes-button--danger-secondary' : ''"
              :disabled="busy"
              @click="discard"
            >
              {{ discardText }}
            </button>
            <button
              ref="confirmButtonRef"
              type="button"
              class="inline-flex  items-center rounded-md px-3 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50 h-8"
              :class="[
                confirmTone === 'primary' ? 'bg-blue-600 hover:bg-blue-700' : 'bg-red-600 hover:bg-red-700',
                appearance === 'dev-management' ? `unsaved-changes-button unsaved-changes-button--${confirmTone === 'primary' ? 'primary' : 'danger'}` : '',
              ]"
              :disabled="busy || confirmDisabled"
              :data-ai-action="confirmAction || undefined"
              @click="confirm"
            >
              {{ confirmText }}
            </button>
          </div>
        </div>
      </div>
    </DevManagementLayerTransition>
  </Teleport>
</template>

<style>
.unsaved-changes-layer--dev-management {
  background: rgb(15 23 42 / 28%);
}

.unsaved-changes-dialog--dev-management {
  width: min(400px, calc(var(--platform-layout-width, 100vw) - 32px));
  overflow: hidden;
  border-color: #dbe5ef;
  border-radius: 8px;
  box-shadow: 0 22px 60px rgb(15 23 42 / 22%);
}

.unsaved-changes-dialog--dev-management .unsaved-changes-head {
  border-color: #e2e8f0;
  padding: 18px 20px 16px;
}

.unsaved-changes-dialog--dev-management .unsaved-changes-head h2 {
  color: #0f172a;
  font-size: 16px;
  font-weight: 800;
  letter-spacing: 0;
  line-height: 24px;
}

.unsaved-changes-dialog--dev-management .unsaved-changes-head p {
  color: #64748b;
  font-size: 12px;
  line-height: 20px;
}

.unsaved-changes-dialog--dev-management .unsaved-changes-head .unsaved-changes-error {
  color: #b42318;
}

.unsaved-changes-dialog--dev-management .unsaved-changes-actions {
  border-top: 0;
  background: #fbfdff;
  padding: 12px 20px;
}

.unsaved-changes-dialog--dev-management .unsaved-changes-button {
  min-height: 34px;
  border: 1px solid transparent;
  border-radius: 6px;
  padding: 0 12px;
  font-size: 12px;
  font-weight: 750;
  transition: border-color .15s ease, background .15s ease, color .15s ease, box-shadow .15s ease;
}

.unsaved-changes-dialog--dev-management .unsaved-changes-button:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

.unsaved-changes-dialog--dev-management .unsaved-changes-button--quiet {
  border-color: #dbe5ef;
  background: #f8fafc;
  color: #475569;
}

.unsaved-changes-dialog--dev-management .unsaved-changes-button--quiet:hover:not(:disabled) {
  border-color: #93c5fd;
  background: #f8fbff;
  color: #1d4ed8;
}

.unsaved-changes-dialog--dev-management .unsaved-changes-button--primary {
  border-color: #2563eb;
  background: #2563eb;
  color: #fff;
  box-shadow: 0 3px 8px rgb(37 99 235 / 18%);
}

.unsaved-changes-dialog--dev-management .unsaved-changes-button--primary:hover:not(:disabled) {
  border-color: #1d4ed8;
  background: #1d4ed8;
}

.unsaved-changes-dialog--dev-management .unsaved-changes-button--danger,
.unsaved-changes-dialog--dev-management .unsaved-changes-button--danger-secondary {
  border-color: #fecaca;
  background: #fef2f2;
  color: #b91c1c;
}

.unsaved-changes-dialog--dev-management .unsaved-changes-button--danger {
  border-color: #dc2626;
  background: #dc2626;
  color: #fff;
}

.unsaved-changes-dialog--dev-management .unsaved-changes-button--danger:hover:not(:disabled) {
  border-color: #b91c1c;
  background: #b91c1c;
}

.unsaved-changes-dialog--dev-management .unsaved-changes-button--danger-secondary:hover:not(:disabled) {
  border-color: #fca5a5;
  background: #fee2e2;
  color: #991b1b;
}
</style>
