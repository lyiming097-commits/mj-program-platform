<script setup>
import { computed, ref, useId } from "vue";
import { AlertTriangle, Info } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { useModalFocus } from "@/composables/useModalFocus.js";
import WarehouseDisabledHint from "./WarehouseDisabledHint.vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: "确认操作" },
  message: { type: String, default: "确认执行当前操作吗？" },
  tone: { type: String, default: "primary", validator: (value) => ["primary", "danger"].includes(value) },
  confirmText: { type: String, default: "确认" },
  cancelText: { type: String, default: "取消" },
  summary: { type: Array, default: () => [] },
  busy: { type: Boolean, default: false },
  error: { type: String, default: "" },
  fallbackFocusSelector: { type: String, default: "" },
});
const emit = defineEmits(["confirm", "cancel"]);
const panel = ref(null);
const titleId = `warehouse-confirm-${useId().replace(/:/g, "")}-title`;
const descriptionId = `${titleId}-description`;
const icon = computed(() => props.tone === "danger" ? AlertTriangle : Info);

function cancel() {
  if (!props.busy) emit("cancel");
}

function confirm() {
  if (!props.busy) emit("confirm");
}

function fallbackFocus() {
  if (!props.fallbackFocusSelector) return null;
  try { return document.querySelector(props.fallbackFocusSelector); } catch { return null; }
}

useModalFocus(computed(() => props.open), panel, { onEscape: cancel, fallbackFocus });
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="wm-confirm-backdrop"
      :style="{ zIndex: 'var(--mj-layer-confirm)' }"
      v-backdrop-dismiss="cancel"
    >
      <section
        ref="panel"
        class="wm-confirm-dialog"
        role="alertdialog"
        aria-modal="true"
        tabindex="-1"
        :aria-labelledby="titleId"
        :aria-describedby="descriptionId"
        :data-tone="tone"
        @click.stop
      >
        <header class="wm-confirm-header">
          <span class="wm-confirm-icon" aria-hidden="true"><component :is="icon" class="h-5 w-5" /></span>
          <div>
            <h2 :id="titleId">{{ title }}</h2>
            <p :id="descriptionId">{{ message }}</p>
          </div>
        </header>
        <dl v-if="summary.length" class="wm-confirm-summary">
          <template v-for="item in summary" :key="`${item.label}-${item.value}`">
            <dt>{{ item.label }}</dt>
            <dd>{{ item.value }}</dd>
          </template>
        </dl>
        <p v-if="error" class="wm-confirm-error" role="alert">{{ error }}</p>
        <footer class="wm-confirm-actions">
          <WarehouseDisabledHint :disabled="busy" reason="正在处理确认，请稍候">
            <button type="button" class="wm-secondary-button" :disabled="busy" @click="cancel">{{ cancelText }}</button>
          </WarehouseDisabledHint>
          <WarehouseDisabledHint :disabled="busy" reason="正在处理确认，请稍候">
            <button type="button" :class="tone === 'danger' ? 'wm-danger-button' : 'wm-primary-button'" :disabled="busy" :aria-busy="busy" @click="confirm">{{ confirmText }}</button>
          </WarehouseDisabledHint>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.wm-confirm-backdrop { position: fixed; inset: 0; display: flex; align-items: center; justify-content: center; padding: 16px; background: rgb(15 23 42 / 42%); }
.wm-confirm-dialog { width: min(480px, calc(100vw - 32px)); max-height: min(720px, calc(100vh - 32px)); overflow: auto; border: 1px solid #dbe3ec; border-radius: 7px; background: #fff; box-shadow: 0 24px 64px rgb(15 23 42 / 24%); color: var(--mj-text); }
.wm-confirm-header { display: flex; gap: 10px; padding: 18px 18px 14px; border-bottom: 1px solid #edf1f5; }
.wm-confirm-icon { display: inline-flex; flex: 0 0 auto; width: 32px; height: 32px; align-items: center; justify-content: center; border-radius: 50%; background: #eff6ff; color: var(--mj-primary); }
.wm-confirm-dialog[data-tone="danger"] .wm-confirm-icon { background: #fff1f2; color: var(--mj-danger); }
.wm-confirm-header h2 { margin: 0; font-size: 16px; font-weight: 750; }
.wm-confirm-header p { margin: 5px 0 0; color: var(--mj-muted); font-size: 13px; line-height: 1.55; }
.wm-confirm-summary { display: grid; grid-template-columns: 112px minmax(0, 1fr); gap: 7px 12px; margin: 0; padding: 14px 18px; background: #f8fafc; font-size: 13px; }
.wm-confirm-summary dt { color: var(--mj-muted); }
.wm-confirm-summary dd { margin: 0; overflow-wrap: anywhere; color: var(--mj-text); font-weight: 650; }
.wm-confirm-error { margin: 12px 18px 0; color: var(--mj-danger); font-size: 13px; }
.wm-confirm-actions { display: flex; justify-content: flex-end; gap: 7px; padding: 14px 18px 16px; }
</style>
