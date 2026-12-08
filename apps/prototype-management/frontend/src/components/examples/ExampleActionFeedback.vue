<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { CheckCircle2, LogOut, MessageSquareText, Save, X } from "@lucide/vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";

const confirmOpen = ref(false);
const exitConfirmOpen = ref(false);
const toastMessage = ref("");
const toastKey = ref(0);
const dialogRef = ref(null);
const cancelButtonRef = ref(null);
const confirmButtonRef = ref(null);
const dialogId = useId();
const titleId = `${dialogId}-title`;
const descriptionId = `${dialogId}-description`;
let toastTimer = null;
let previousFocus = null;
const toastDurationMs = 3000;

function showToast(message) {
  window.clearTimeout(toastTimer);
  toastMessage.value = message;
  toastKey.value += 1;
  toastTimer = window.setTimeout(() => {
    toastMessage.value = "";
  }, toastDurationMs);
}

function closeToast() {
  window.clearTimeout(toastTimer);
  toastMessage.value = "";
}

function showFetchTip() {
  showToast("获取成功，数据已更新");
}

function requestSave() {
  confirmOpen.value = true;
}

function cancelSave() {
  confirmOpen.value = false;
}

function confirmSave() {
  confirmOpen.value = false;
  showToast("保存成功");
}

function requestExit() {
  exitConfirmOpen.value = true;
}

function cancelExit() {
  exitConfirmOpen.value = false;
}

function confirmExit() {
  exitConfirmOpen.value = false;
  showToast("已放弃修改并退出");
}

function handleDialogKeydown(event) {
  if (!confirmOpen.value) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    cancelSave();
    return;
  }
  if (event.key !== "Tab") return;

  const first = cancelButtonRef.value;
  const last = confirmButtonRef.value;
  const activeElement = document.activeElement;
  const focusInsideDialog = dialogRef.value?.contains(activeElement);
  if (event.shiftKey && (activeElement === first || !focusInsideDialog)) {
    event.preventDefault();
    last?.focus();
  } else if (!event.shiftKey && (activeElement === last || !focusInsideDialog)) {
    event.preventDefault();
    first?.focus();
  }
}

watch(confirmOpen, async (open) => {
  if (open) {
    previousFocus = document.activeElement;
    window.addEventListener("keydown", handleDialogKeydown, true);
    await nextTick();
    cancelButtonRef.value?.focus();
    return;
  }

  window.removeEventListener("keydown", handleDialogKeydown, true);
  const focusTarget = previousFocus;
  previousFocus = null;
  await nextTick();
  if (focusTarget?.isConnected) focusTarget.focus();
});

onBeforeUnmount(() => {
  window.clearTimeout(toastTimer);
  window.removeEventListener("keydown", handleDialogKeydown, true);
});
</script>

<template>
  <div class="flex flex-wrap items-center gap-2">
    <button
      type="button"
      class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 text-xs font-semibold text-slate-600 transition-colors hover:border-slate-400 hover:bg-slate-50"
      data-ai-action="example-feedback.fetch"
      @click="showFetchTip"
    >
      <MessageSquareText class="h-3.5 w-3.5" />
      获取提示
    </button>
    <button
      type="button"
      class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700"
      data-ai-action="example-feedback.save.request"
      @click="requestSave"
    >
      <Save class="h-3.5 w-3.5" />
      保存二级确认
    </button>
    <button
      type="button"
      class="inline-flex h-8 items-center gap-1.5 rounded-md border border-red-200 bg-white px-3 text-xs font-semibold text-red-600 transition-colors hover:border-red-300 hover:bg-red-50"
      data-ai-action="example-feedback.exit.request"
      @click="requestExit"
    >
      <LogOut class="h-3.5 w-3.5" />
      退出二级确认
    </button>
  </div>

  <Teleport to="body">
    <div class="pointer-events-none fixed inset-x-0 top-4 flex justify-center px-4" :style="{ zIndex: 'var(--mj-layer-feedback)' }">
      <Transition name="example-toast">
        <div
          v-if="toastMessage"
          class="example-toast-panel pointer-events-auto relative flex w-[420px] max-w-full items-start gap-2 overflow-hidden rounded-md border border-orange-300 bg-white px-3 py-3"
          role="status"
          aria-live="polite"
          :style="{ '--toast-duration': `${toastDurationMs}ms` }"
        >
          <CheckCircle2 class="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
          <span class="min-w-0 flex-1 text-sm font-medium text-slate-700">{{ toastMessage }}</span>
          <button
            type="button"
            class="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700"
            aria-label="关闭提示"
            title="关闭提示"
            @click="closeToast"
          >
            <X class="h-3.5 w-3.5" />
          </button>
          <span :key="toastKey" class="example-toast-progress" aria-hidden="true" />
        </div>
      </Transition>
    </div>

    <div
      v-if="confirmOpen"
      class="fixed inset-0 flex items-center justify-center bg-slate-950/40 p-4"
      :style="{ zIndex: 'var(--mj-layer-confirm)' }"
      v-backdrop-dismiss="cancelSave"
    >
      <div
        ref="dialogRef"
        class="w-[360px] max-w-[calc(100vw-32px)] rounded-md border border-slate-200 bg-white shadow-xl"
        role="alertdialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        :aria-describedby="descriptionId"
        @click.stop
      >
        <div class="border-b border-slate-100 px-4 py-4">
          <h2 :id="titleId" class="text-base font-semibold text-slate-900">确认保存</h2>
          <p :id="descriptionId" class="mt-1 text-sm leading-6 text-slate-500">确认保存当前填写的内容吗？</p>
        </div>
        <div class="flex justify-end gap-2 px-4 py-3">
          <button
            ref="cancelButtonRef"
            type="button"
            class="inline-flex h-8 items-center rounded-md border border-slate-300 bg-white px-3 text-sm font-medium text-slate-600 hover:bg-slate-50"
            @click="cancelSave"
          >
            取消
          </button>
          <button
            ref="confirmButtonRef"
            type="button"
            class="inline-flex h-8 items-center rounded-md bg-blue-600 px-3 text-sm font-medium text-white hover:bg-blue-700"
            data-ai-action="example-feedback.save.confirm"
            @click="confirmSave"
          >
            确认保存
          </button>
        </div>
      </div>
    </div>
  </Teleport>

  <UnsavedChangesDialog
    :open="exitConfirmOpen"
    title="是否放弃修改"
    message="当前示例记录的修改尚未保存，退出后本次修改不会保留。"
    cancel-text="继续编辑"
    confirm-text="确认放弃"
    @cancel="cancelExit"
    @confirm="confirmExit"
  />
</template>

<style scoped>
.example-toast-enter-active,
.example-toast-leave-active {
  transition:
    opacity 180ms ease,
    transform 180ms ease;
}

.example-toast-enter-from,
.example-toast-leave-to {
  opacity: 0;
  transform: translateY(-24px);
}

.example-toast-panel {
  box-shadow:
    0 10px 28px rgb(249 115 22 / 18%),
    0 0 14px rgb(251 146 60 / 20%);
}

.example-toast-progress {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  height: 3px;
  background: rgb(249 115 22);
  transform: scaleX(0);
  transform-origin: left;
  animation: example-toast-progress var(--toast-duration) linear forwards;
}

@keyframes example-toast-progress {
  to {
    transform: scaleX(1);
  }
}
</style>
