<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  preparing: { type: Boolean, default: false },
  task: { type: Object, default: null },
  canRemoveNode: { type: Boolean, default: false },
  hasLinkedNodes: { type: Boolean, default: false },
  canDeleteTask: { type: Boolean, default: false },
  nodeChildCount: { type: Number, default: 0 },
  locationCount: { type: Number, default: 0 },
  fallbackFocusSelector: { type: String, default: "" },
});
const emit = defineEmits(["cancel", "confirm"]);

const dialogRef = ref(null);
const cancelButtonRef = ref(null);
const confirmButtonRef = ref(null);
const selectedMode = ref("");
const dialogId = useId();
const titleId = `${dialogId}-title`;
const descriptionId = `${dialogId}-description`;
let previousFocus = null;

const canDeleteNode = computed(() => props.canRemoveNode && props.task?.isReference === true);
const options = computed(() => {
  const timeline = props.task?.timelineProjection === true;
  const childHint = props.nodeChildCount > 0
    ? `当前节点下的 ${props.nodeChildCount} 个直接下级会提升到当前父级。`
    : "";
  const entries = [];
  if (canDeleteNode.value) {
    entries.push({
      id: "node",
      title: "移除引用",
      description: timeline
        ? `仅移除这个引用位置，任务本体及其他引用保留。${childHint}${props.task.nodeRemovalScope || ""}`
        : `仅移除这个引用位置，任务本体及其他引用保留。${childHint}`,
    });
  }
  if (props.canDeleteTask && props.task?.isReference !== true) {
    const count = Math.max(0, Number(props.locationCount) || 0);
    entries.push({
      id: "task",
      title: "删除任务",
      description: timeline
        ? `涉及 ${count} 个位置（含各日期记录）。删除本体，全部引用原位转为独立文本，保留标题和下级；本体下级提升到原父级。`
        : `涉及 ${count} 个位置。删除本体，全部引用原位转为独立文本，保留标题和下级；本体下级提升到原父级。`,
    });
  }
  return entries;
});
const selectedOption = computed(() => options.value.find((option) => option.id === selectedMode.value) || null);
const confirmText = computed(() => selectedOption.value?.title || "确认删除");

function cancel() {
  emit("cancel");
}

function confirm() {
  if (!props.preparing && selectedOption.value) emit("confirm", selectedOption.value.id);
}

function fallbackFocusTarget() {
  if (!props.fallbackFocusSelector) return null;
  try {
    return document.querySelector(props.fallbackFocusSelector);
  } catch {
    return null;
  }
}

function selectableButtons() {
  return [...(dialogRef.value?.querySelectorAll("button:not(:disabled)") || [])];
}

function handleKeydown(event) {
  if (!props.open) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    cancel();
    return;
  }
  if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)
    && document.activeElement?.dataset?.deleteMode) {
    const current = options.value.findIndex((option) => option.id === selectedMode.value);
    const direction = ["ArrowDown", "ArrowRight"].includes(event.key) ? 1 : -1;
    const next = options.value[(current + direction + options.value.length) % options.value.length];
    event.preventDefault();
    selectedMode.value = next?.id || selectedMode.value;
    document.querySelector(`[data-delete-mode="${selectedMode.value}"]`)?.focus();
    return;
  }
  if (event.key !== "Tab") return;
  const buttons = selectableButtons();
  if (!buttons.length) return;
  const activeIndex = buttons.indexOf(document.activeElement);
  const nextIndex = event.shiftKey
    ? (activeIndex <= 0 ? buttons.length - 1 : activeIndex - 1)
    : (activeIndex < 0 || activeIndex === buttons.length - 1 ? 0 : activeIndex + 1);
  event.preventDefault();
  buttons[nextIndex]?.focus();
}

watch(
  () => props.open,
  async (open) => {
    if (open) {
      previousFocus = document.activeElement;
      selectedMode.value = options.value[0]?.id || "";
      window.addEventListener("keydown", handleKeydown, true);
      await nextTick();
      document.querySelector(`[data-delete-mode="${selectedMode.value}"]`)?.focus();
      return;
    }
    window.removeEventListener("keydown", handleKeydown, true);
    const focusTarget = previousFocus;
    previousFocus = null;
    await nextTick();
    (focusTarget?.isConnected ? focusTarget : fallbackFocusTarget())?.focus?.();
  },
  { immediate: true },
);

onBeforeUnmount(() => window.removeEventListener("keydown", handleKeydown, true));
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 z-[220] flex items-center justify-center bg-slate-950/40 p-4"
      v-backdrop-dismiss="cancel"
    >
      <section
        ref="dialogRef"
        class="w-[440px] max-w-[calc(100vw-32px)] rounded-md border border-slate-200 bg-white shadow-xl"
        role="alertdialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        :aria-describedby="descriptionId"
        data-testid="task-delete-dialog"
      >
        <div class="border-b border-slate-100 px-4 py-4">
          <h2 :id="titleId" class="break-words text-base font-semibold text-slate-900">{{ fallbackName ? `移回${fallbackName}` : task?.isReference ? '移除引用' : '删除任务' }}</h2>
          <p :id="descriptionId" class="mt-1 break-words text-sm leading-6 text-slate-500">
            {{ task?.content || '未命名任务' }}
          </p>
        </div>
        <div class="space-y-2 px-4 py-3" role="radiogroup" aria-label="删除方式">
          <button
            v-for="option in options"
            :key="option.id"
            type="button"
            :data-delete-mode="option.id"
            class="block w-full rounded-md border p-3 text-left transition-colors focus:outline-none focus:ring-2 focus:ring-blue-500"
            :class="selectedMode === option.id ? 'border-red-300 bg-red-50' : 'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50'"
            role="radio"
            :aria-checked="selectedMode === option.id"
            @click="selectedMode = option.id"
          >
            <span class="block text-sm font-medium text-slate-900">{{ option.title }}</span>
            <span class="mt-1 block text-xs leading-5 text-slate-500">{{ option.description }}</span>
          </button>
        </div>
        <div class="flex justify-end gap-2 border-t border-slate-100 px-4 py-3">
          <button ref="cancelButtonRef" type="button" class="inline-flex h-9 items-center rounded-md bg-blue-600 px-3 text-sm font-medium text-white hover:bg-blue-700 md:h-8" @click="cancel">取消</button>
          <button ref="confirmButtonRef" type="button" class="inline-flex h-9 items-center rounded-md bg-red-600 px-3 text-sm font-medium text-white hover:bg-red-700 disabled:cursor-not-allowed disabled:bg-slate-300 md:h-8" :disabled="preparing || !selectedOption" @click="confirm">{{ preparing ? '正在核对…' : confirmText }}</button>
        </div>
      </section>
    </div>
  </Teleport>
</template>
