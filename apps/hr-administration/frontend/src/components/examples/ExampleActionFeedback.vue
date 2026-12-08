<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { LogOut, MessageSquareText, Save } from "@lucide/vue";
import { PlatformActionToast } from "@platform-ui";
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
let previousFocus = null;

function showToast(message) {
  toastMessage.value = message;
  toastKey.value += 1;
}

function closeToast() {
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

  <PlatformActionToast :message="toastMessage" :sequence="toastKey" @close="closeToast" />

  <Teleport to="body">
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
