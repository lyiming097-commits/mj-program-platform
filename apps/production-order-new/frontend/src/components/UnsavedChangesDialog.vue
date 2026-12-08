<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { ref, toRef, useId } from "vue";

import { useDialogFocus } from "@/composables/useDialogFocus";

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: "是否放弃修改" },
  message: {
    type: String,
    default: "当前页面的修改尚未保存，离开后本次修改不会保留。",
  },
  cancelText: { type: String, default: "继续编辑" },
  confirmText: { type: String, default: "确认放弃" },
  confirmDisabled: { type: Boolean, default: false },
  confirmDisabledText: { type: String, default: "提交中，请稍候" },
  fallbackFocusSelector: { type: String, default: "" },
});
const emit = defineEmits(["cancel", "confirm"]);

const cancelButtonRef = ref(null);
const confirmButtonRef = ref(null);
const dialogRef = ref(null);
const dialogId = useId();
const titleId = `${dialogId}-title`;
const descriptionId = `${dialogId}-description`;

function cancel() {
  emit("cancel");
}

function confirm() {
  if (props.confirmDisabled) return;
  emit("confirm");
}

const { handleKeydown } = useDialogFocus(dialogRef, {
  open: toRef(props, "open"),
  initialSelector: "[data-dialog-initial]",
  fallbackFocusSelector: () => props.fallbackFocusSelector,
  onEscape: cancel,
  lockScroll: true,
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="unsaved-changes-dialog-backdrop fixed inset-0 flex items-center justify-center bg-slate-950/40 p-4"
      v-backdrop-dismiss="cancel"
    >
      <div
        ref="dialogRef"
        class="w-[360px] max-w-[calc(100vw-32px)] rounded-md border border-slate-200 bg-white shadow-xl"
        role="alertdialog"
        aria-modal="true"
        :aria-busy="confirmDisabled || undefined"
        :aria-labelledby="titleId"
        :aria-describedby="descriptionId"
        tabindex="-1"
        @keydown="handleKeydown"
      >
        <div class="border-b border-slate-100 px-4 py-4">
          <h2 :id="titleId" class="text-base font-semibold text-slate-900">{{ title }}</h2>
          <p :id="descriptionId" class="mt-1 text-sm leading-6 text-slate-500">{{ message }}</p>
        </div>
        <div class="flex justify-end gap-2 px-4 py-3">
          <button
            ref="cancelButtonRef"
            data-dialog-initial
            type="button"
            class="inline-flex h-9 items-center rounded-md bg-blue-600 px-3 text-sm font-medium text-white hover:bg-blue-700 md:h-8"
            @click="cancel"
          >
            {{ cancelText }}
          </button>
          <button
            ref="confirmButtonRef"
            type="button"
            class="inline-flex h-9 items-center rounded-md bg-red-600 px-3 text-sm font-medium text-white hover:bg-red-700 disabled:cursor-not-allowed disabled:bg-slate-300 md:h-8"
            :disabled="confirmDisabled"
            @click="confirm"
          >
            {{ confirmDisabled ? confirmDisabledText : confirmText }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.unsaved-changes-dialog-backdrop {
  z-index: var(--layer-confirm, 1600);
}
</style>
