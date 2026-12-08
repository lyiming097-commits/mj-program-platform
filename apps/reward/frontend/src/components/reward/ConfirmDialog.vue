<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { AlertTriangle, LoaderCircle, X } from "@lucide/vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: "确认操作" },
  message: { type: String, default: "" },
  error: { type: String, default: "" },
  confirmText: { type: String, default: "确认" },
  cancelText: { type: String, default: "取消" },
  busy: { type: Boolean, default: false },
});

const emit = defineEmits(["cancel", "confirm"]);
const instanceId = useId();
const titleId = `${instanceId}-title`;
const descriptionId = `${instanceId}-description`;
const closeButtonRef = ref(null);
const cancelButtonRef = ref(null);
const confirmButtonRef = ref(null);
const dialogRef = ref(null);
let triggerElement = null;
let restoreFocusTimer = null;

function cancel() {
  if (!props.busy) emit("cancel");
}

function handleKeydown(event) {
  if (!props.open) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    cancel();
    return;
  }
  if (event.key !== "Tab") return;
  const first = closeButtonRef.value;
  const last = confirmButtonRef.value;
  const active = document.activeElement;
  if (event.shiftKey && (active === first || !dialogRef.value?.contains(active))) {
    event.preventDefault();
    last?.focus?.();
  } else if (!event.shiftKey && (active === last || !dialogRef.value?.contains(active))) {
    event.preventDefault();
    first?.focus?.();
  }
}

function restoreTriggerFocus() {
  window.clearTimeout(restoreFocusTimer);
  const focusTarget = triggerElement;
  triggerElement = null;
  if (!focusTarget) return;
  restoreFocusTimer = window.setTimeout(() => {
    restoreFocusTimer = null;
    if (focusTarget.isConnected) focusTarget.focus?.();
  }, 0);
}

watch(() => props.open, async (open) => {
  if (open) {
    window.clearTimeout(restoreFocusTimer);
    restoreFocusTimer = null;
    triggerElement = document.activeElement;
    window.addEventListener("keydown", handleKeydown, true);
    await nextTick();
    if (props.open) cancelButtonRef.value?.focus?.();
  } else {
    window.removeEventListener("keydown", handleKeydown, true);
    restoreTriggerFocus();
  }
}, { immediate: true });

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown, true);
  if (props.open) restoreTriggerFocus();
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 z-[230] flex items-center justify-center bg-slate-950/40 p-4"
      v-backdrop-dismiss="cancel"
    >
      <section
        ref="dialogRef"
        class="w-full max-w-[400px] overflow-hidden rounded-lg border border-slate-200 bg-white shadow-2xl"
        role="alertdialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        :aria-describedby="message || error ? descriptionId : undefined"
      >
        <div class="flex items-start gap-3 border-b border-slate-100 px-5 py-4">
          <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-red-50 text-red-600">
            <AlertTriangle class="h-4.5 w-4.5" />
          </span>
          <div class="min-w-0 flex-1">
            <h2 :id="titleId" class="text-base font-semibold text-slate-900">{{ title }}</h2>
            <div v-if="message || error" :id="descriptionId">
              <p v-if="message" class="mt-1 text-sm leading-6 text-slate-500">{{ message }}</p>
              <p v-if="error" class="mt-3 break-words rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm leading-5 text-red-700" role="alert">{{ error }}</p>
            </div>
          </div>
          <button ref="closeButtonRef" type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="关闭" :disabled="busy" @click="cancel">
            <X class="h-4 w-4" />
          </button>
        </div>
        <div class="flex justify-end gap-2 px-5 py-3.5">
          <button ref="cancelButtonRef" type="button" class="inline-flex h-9 items-center rounded-md border border-slate-200 bg-white px-4 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-50" :disabled="busy" @click="cancel">
            {{ cancelText }}
          </button>
          <button ref="confirmButtonRef" type="button" class="inline-flex h-9 min-w-[88px] items-center justify-center gap-2 rounded-md bg-red-600 px-4 text-sm font-semibold text-white hover:bg-red-700 disabled:cursor-not-allowed disabled:bg-red-300" :disabled="busy" @click="emit('confirm')">
            <LoaderCircle v-if="busy" class="h-4 w-4 animate-spin" />
            {{ busy ? "处理中..." : confirmText }}
          </button>
        </div>
      </section>
    </div>
  </Teleport>
</template>
