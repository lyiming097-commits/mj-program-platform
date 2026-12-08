<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { AlertTriangle, X } from "lucide-vue-next";

defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, required: true },
  description: { type: String, default: "" },
  confirmLabel: { type: String, default: "确定" },
  cancelLabel: { type: String, default: "取消" },
  danger: { type: Boolean, default: false },
  mobile: { type: Boolean, default: false },
});

const emit = defineEmits(["cancel", "confirm"]);
</script>

<template>
  <Teleport to="body">
    <Transition name="dialog">
      <div v-if="open" class="dialog-layer" v-backdrop-dismiss="($event) => { emit('cancel') }">
        <section class="dialog-panel" :class="{ mobile }" role="dialog" aria-modal="true" :aria-label="title">
          <header class="dialog-header">
            <span class="dialog-icon"><AlertTriangle :size="18" /></span>
            <div class="dialog-copy">
              <h2>{{ title }}</h2>
              <p v-if="description">{{ description }}</p>
            </div>
            <button type="button" class="dialog-close" aria-label="关闭" @click="emit('cancel')"><X :size="18" /></button>
          </header>
          <footer class="dialog-actions">
            <button type="button" class="dialog-button" @click="emit('cancel')">{{ cancelLabel }}</button>
            <button type="button" class="dialog-button primary" :class="{ danger }" @click="emit('confirm')">{{ confirmLabel }}</button>
          </footer>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.dialog-layer { position: fixed; inset: 0; z-index: 5000; display: grid; place-items: center; background: rgba(15, 23, 42, .36); padding: 16px; }
.dialog-panel { width: min(420px, calc(100vw - 32px)); overflow: hidden; border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; box-shadow: 0 24px 64px rgba(15, 23, 42, .22); }
.dialog-header { display: flex; align-items: flex-start; gap: 11px; padding: 18px 18px 16px; }
.dialog-icon { display: grid; width: 34px; height: 34px; flex: 0 0 auto; place-items: center; border-radius: 6px; background: #fff7ed; color: #ea580c; }
.dialog-copy { min-width: 0; flex: 1; }
.dialog-copy h2 { margin: 1px 0 0; color: #0f172a; font-size: 15px; font-weight: 800; }
.dialog-copy p { margin: 7px 0 0; color: #64748b; font-size: 12px; line-height: 1.65; }
.dialog-close { display: grid; width: 30px; height: 30px; flex: 0 0 auto; place-items: center; border: 0; border-radius: 5px; background: transparent; color: #94a3b8; }
.dialog-close:hover { background: #f1f5f9; color: #475569; }
.dialog-actions { display: flex; justify-content: flex-end; gap: 8px; border-top: 1px solid #e2e8f0; background: #f8fafc; padding: 11px 16px; }
.dialog-button { min-width: 82px; height: 34px; border: 1px solid #d9e1ea; border-radius: 6px; background: #fff; color: #475569; font-size: 12px; font-weight: 700; }
.dialog-button.primary { border-color: #2563eb; background: #2563eb; color: #fff; }
.dialog-button.primary.danger { border-color: #dc2626; background: #dc2626; }
.dialog-enter-active, .dialog-leave-active { transition: opacity .16s ease; }
.dialog-enter-active .dialog-panel, .dialog-leave-active .dialog-panel { transition: transform .16s ease; }
.dialog-enter-from, .dialog-leave-to { opacity: 0; }
.dialog-enter-from .dialog-panel, .dialog-leave-to .dialog-panel { transform: translateY(8px) scale(.985); }
@media (max-width: 767px) {
  .dialog-layer { align-items: end; padding: 0; }
  .dialog-panel.mobile { width: 100%; border-width: 1px 0 0; border-radius: 8px 8px 0 0; padding-bottom: env(safe-area-inset-bottom); }
  .dialog-actions { display: grid; grid-template-columns: 1fr 1fr; }
  .dialog-button { height: 42px; }
}
</style>
