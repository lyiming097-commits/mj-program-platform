<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { X } from "@lucide/vue";

import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import ProductFilterSelect from "@/components/product-development/ProductFilterSelect.vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  entityLabel: { type: String, required: true },
  currentStage: { type: String, default: "" },
  targetStage: { type: String, default: "" },
  stageOptions: { type: Array, default: () => [] },
  busy: { type: Boolean, default: false },
  errorMessage: { type: String, default: "" },
  actionPrefix: { type: String, required: true },
});

const emit = defineEmits(["update:targetStage", "cancel", "confirm"]);
const dialogRef = ref(null);
const titleId = `${useId()}-title`;
const descriptionId = `${titleId}-description`;
const errorId = `${titleId}-error`;
let previousFocus = null;

function requestCancel() {
  if (!props.busy) emit("cancel");
}

function requestConfirm() {
  if (!props.busy && props.targetStage && props.targetStage !== props.currentStage) {
    emit("confirm");
  }
}

function focusableElements() {
  return [...(dialogRef.value?.querySelectorAll(
    'button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])',
  ) || [])].filter((element) => !element.closest('[aria-hidden="true"]'));
}

function handleKeydown(event) {
  if (!props.open) return;
  if (event.key === "Escape") {
    if (
      event.target?.getAttribute?.("role") === "combobox"
      && event.target?.getAttribute?.("aria-expanded") === "true"
    ) return;
    event.preventDefault();
    event.stopPropagation();
    requestCancel();
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = focusableElements();
  const first = focusable[0] || dialogRef.value;
  const last = focusable.at(-1) || dialogRef.value;
  const activeElement = document.activeElement;
  if (event.shiftKey && (activeElement === first || !dialogRef.value?.contains(activeElement))) {
    event.preventDefault();
    last?.focus?.();
  } else if (!event.shiftKey && (activeElement === last || !dialogRef.value?.contains(activeElement))) {
    event.preventDefault();
    first?.focus?.();
  }
}

watch(
  () => props.open,
  async (open) => {
    if (open) {
      previousFocus = document.activeElement;
      await nextTick();
      (dialogRef.value?.querySelector('[role="combobox"]') || dialogRef.value)?.focus?.();
      return;
    }
    const focusTarget = previousFocus;
    previousFocus = null;
    await nextTick();
    if (focusTarget?.isConnected && !focusTarget.closest?.("[inert]")) {
      focusTarget.focus?.({ preventScroll: true });
    }
  },
);

onBeforeUnmount(() => {
  previousFocus = null;
});
</script>

<template>
  <Teleport to="body">
    <DevManagementLayerTransition kind="dialog">
      <div
        v-if="open"
        class="pd-direct-process-layer"
        v-backdrop-dismiss="requestCancel"
      >
        <section
          ref="dialogRef"
          class="pd-direct-process-dialog"
          role="dialog"
          aria-modal="true"
          :aria-labelledby="titleId"
          :aria-describedby="errorMessage ? `${descriptionId} ${errorId}` : descriptionId"
          :aria-busy="busy"
          tabindex="-1"
          data-dev-management-layer-panel
          @keydown="handleKeydown"
        >
          <header class="pd-direct-process-head">
            <div>
              <h2 :id="titleId">直接处理{{ entityLabel }}</h2>
              <p :id="descriptionId">直接选择目标阶段，确认后立即更新{{ entityLabel }}所在分栏及相关统计。</p>
            </div>
            <button
              type="button"
              class="pd-direct-process-close"
              :disabled="busy"
              :aria-label="`关闭直接处理${entityLabel}弹窗`"
              @click="requestCancel"
            >
              <X :size="18" aria-hidden="true" />
            </button>
          </header>

          <div class="pd-direct-process-body">
            <dl class="pd-direct-process-current">
              <dt>当前阶段</dt>
              <dd>{{ currentStage || "未指定" }}</dd>
            </dl>
            <label class="pd-direct-process-field">
              <span>目标阶段 <em>*</em></span>
              <ProductFilterSelect
                :model-value="targetStage"
                :options="stageOptions"
                :searchable="false"
                :clearable="false"
                :disabled="busy"
                placeholder="请选择目标阶段"
                :aria-label="`选择${entityLabel}目标阶段`"
                control-height="36px"
                @change="emit('update:targetStage', $event)"
              />
            </label>
            <p v-if="errorMessage" :id="errorId" class="pd-direct-process-error" role="alert">
              {{ errorMessage }}
            </p>
          </div>

          <footer class="pd-direct-process-foot">
            <button
              type="button"
              class="pd-direct-process-button pd-direct-process-button--quiet"
              :disabled="busy"
              @click="requestCancel"
            >取消</button>
            <button
              type="button"
              class="pd-direct-process-button pd-direct-process-button--primary"
              :disabled="busy || !targetStage || targetStage === currentStage"
              :aria-busy="busy"
              :data-ai-action="`${actionPrefix}.confirm`"
              @click="requestConfirm"
            >{{ busy ? "处理中" : "确认处理" }}</button>
          </footer>
        </section>
      </div>
    </DevManagementLayerTransition>
  </Teleport>
</template>

<style scoped>
.pd-direct-process-layer {
  position: fixed;
  inset: 0;
  z-index: 1700;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow-y: auto;
  background: rgb(15 23 42 / 28%);
  padding: 16px;
}

.pd-direct-process-dialog {
  width: min(420px, calc(var(--platform-layout-width, 100vw) - 32px));
  border: 1px solid #dbe5ef;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 22px 60px rgb(15 23 42 / 22%);
  color: #334155;
}

.pd-direct-process-dialog:focus { outline: 0; }

.pd-direct-process-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid #e2e8f0;
  padding: 18px 20px 16px;
}

.pd-direct-process-head h2 {
  margin: 0;
  color: #0f172a;
  font-size: 16px;
  font-weight: 800;
  line-height: 24px;
}

.pd-direct-process-head p {
  margin: 4px 0 0;
  color: #64748b;
  font-size: 12px;
  line-height: 20px;
}

.pd-direct-process-close {
  display: inline-flex;
  flex: 0 0 34px;
  width: 34px;
  height: 34px;
  align-items: center;
  justify-content: center;
  border: 1px solid transparent;
  border-radius: 7px;
  background: transparent;
  color: #64748b;
  cursor: pointer;
}

.pd-direct-process-close:hover:not(:disabled) { background: #f1f5f9; color: #334155; }
.pd-direct-process-close:focus-visible,
.pd-direct-process-button:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }

.pd-direct-process-body { display: grid; gap: 16px; padding: 18px 20px; }

.pd-direct-process-current {
  display: grid;
  grid-template-columns: minmax(72px, auto) minmax(0, 1fr);
  gap: 12px;
  margin: 0;
  font-size: 13px;
  line-height: 20px;
}

.pd-direct-process-current dt { color: #64748b; }
.pd-direct-process-current dd { margin: 0; color: #0f172a; font-weight: 700; overflow-wrap: anywhere; }

.pd-direct-process-field { display: grid; gap: 7px; min-width: 0; }
.pd-direct-process-field > span { color: #475569; font-size: 12px; font-weight: 700; }
.pd-direct-process-field em { color: #dc2626; font-style: normal; }
.pd-direct-process-error { margin: 0; color: #b42318; font-size: 12px; line-height: 20px; }

.pd-direct-process-foot {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  border-top: 1px solid #e2e8f0;
  background: #fbfdff;
  padding: 12px 20px;
}

.pd-direct-process-button {
  min-height: 36px;
  border: 1px solid transparent;
  border-radius: 7px;
  padding: 0 14px;
  cursor: pointer;
  font-size: 13px;
  font-weight: 750;
}

.pd-direct-process-button--quiet { border-color: #dbe5ef; background: #fff; color: #475569; }
.pd-direct-process-button--quiet:hover:not(:disabled) { border-color: #93c5fd; color: #1d4ed8; }
.pd-direct-process-button--primary { background: #2563eb; color: #fff; }
.pd-direct-process-button--primary:hover:not(:disabled) { background: #1d4ed8; }
.pd-direct-process-button:disabled,
.pd-direct-process-close:disabled { cursor: not-allowed; opacity: .55; }
</style>
