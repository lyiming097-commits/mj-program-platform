<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: "是否放弃修改" },
  message: {
    type: String,
    default: "当前页面的修改尚未保存，离开后本次修改不会保留。",
  },
  cancelText: { type: String, default: "继续编辑" },
  confirmText: { type: String, default: "确认放弃" },
  fallbackFocusSelector: { type: String, default: "" },
  wide: { type: Boolean, default: false },
  split: { type: Boolean, default: false },
  busy: { type: Boolean, default: false },
  layer: { type: Number, default: 220 },
  confirmDisabled: { type: Boolean, default: false },
  inline: { type: Boolean, default: false },
});
const emit = defineEmits(["cancel", "confirm"]);

const cancelButtonRef = ref(null);
const confirmButtonRef = ref(null);
const dialogRef = ref(null);
const dialogId = useId();
const titleId = `${dialogId}-title`;
const descriptionId = `${dialogId}-description`;
let previousFocus = null;

function cancel() {
  if (!props.busy) emit("cancel");
}


function confirm() {
  if (!props.busy && !props.confirmDisabled) emit("confirm");
}

function handleKeydown(event) {
  if (!props.open) {
    return;
  }
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    cancel();
    return;
  }
  if (event.key !== "Tab") {
    return;
  }

  const controls = [...(dialogRef.value?.querySelectorAll('button:not(:disabled), [tabindex="0"]') || [])];
  if (!controls.length) {
    event.preventDefault();
    dialogRef.value?.focus?.();
    return;
  }
  const first = controls[0] || dialogRef.value;
  const last = controls.at(-1) || dialogRef.value;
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
      cancelButtonRef.value?.focus?.();
      return;
    }

    window.removeEventListener("keydown", handleKeydown, true);
    const focusTarget = previousFocus;
    previousFocus = null;
    await nextTick();
    const nextFocusTarget = focusTarget?.isConnected ? focusTarget : fallbackFocusTarget();
    nextFocusTarget?.focus?.();
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown, true);
  if (props.open) {
    const target = previousFocus?.isConnected ? previousFocus : fallbackFocusTarget();
    nextTick(() => target?.focus?.());
  }
});
</script>

<template>
  <Teleport to="body" :disabled="inline">
    <div
      v-if="open"
      class="inset-0 flex items-center justify-center bg-slate-950/40 p-4"
      :class="inline ? 'absolute z-10' : 'fixed'"
      :style="inline ? undefined : { zIndex: layer }"
      v-backdrop-dismiss="cancel"
    >
      <div
        ref="dialogRef"
        class="flex max-h-[calc(100vh-32px)] w-[360px] max-w-[calc(100vw-32px)] flex-col rounded-md border border-slate-200 bg-white shadow-xl"
        :class="{ 'md:w-[720px]': wide && !split, 'md:w-[880px]': split }"
        role="alertdialog"
        tabindex="-1"
        :aria-modal="inline ? undefined : 'true'"
        :aria-busy="busy"
        :aria-labelledby="titleId"
        :aria-describedby="descriptionId"
      >
        <div class="shrink-0 border-b border-slate-100 px-4 py-4">
          <h2 :id="titleId" class="break-words text-base font-semibold text-slate-900">{{ title }}</h2>
          <p v-if="!split" :id="descriptionId" class="mt-1 break-words text-sm leading-6 text-slate-500">{{ message }}</p>
        </div>
        <div
          v-if="$slots.default"
          class="min-h-0 overflow-auto"
          :class="split ? 'md:grid md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] md:overflow-hidden' : 'px-4 py-3'"
        >
          <div v-if="split" class="space-y-4 border-b border-slate-100 px-4 py-4 md:min-h-0 md:overflow-y-auto md:border-b-0 md:border-r md:px-5">
            <p :id="descriptionId" class="break-words text-sm leading-6 text-slate-500 [overflow-wrap:anywhere]">{{ message }}</p>
            <slot name="description" />
          </div>
          <div
            :class="split ? 'min-h-0 px-4 py-4 md:overflow-y-auto md:px-5' : ''"
            :role="split ? 'region' : undefined"
            :aria-label="split ? '内容清单' : undefined"
            :tabindex="split ? 0 : undefined"
          >
            <slot />
          </div>
        </div>
        <div class="flex shrink-0 justify-end gap-2 px-4 py-3" :class="{ 'border-t border-slate-100': split }">
          <button
            ref="cancelButtonRef"
            type="button"
            :disabled="busy"
            class="inline-flex h-9 items-center rounded-md bg-blue-600 px-3 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50 md:h-8"
            @click="cancel"
          >
            {{ cancelText }}
          </button>
          <button
            ref="confirmButtonRef"
            type="button"
            :disabled="busy || confirmDisabled"
            class="inline-flex h-9 items-center rounded-md bg-red-600 px-3 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50 md:h-8"
            @click="confirm"
          >
            {{ confirmText }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
