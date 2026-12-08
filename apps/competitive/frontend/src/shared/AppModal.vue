<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { X } from "lucide-vue-next";

defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, required: true },
  subtitle: { type: String, default: "" },
  width: { type: String, default: "900px" },
});

const emit = defineEmits(["close"]);
</script>

<template>
  <Teleport to="body">
    <Transition name="modal">
      <div v-if="open" class="modal-layer" v-backdrop-dismiss="($event) => { emit('close') }">
        <section class="modal-panel" :style="{ '--modal-width': width }" role="dialog" aria-modal="true" :aria-label="title">
          <header>
            <div class="modal-heading"><h2>{{ title }}</h2><p v-if="subtitle">{{ subtitle }}</p></div>
            <button type="button" title="关闭" aria-label="关闭" @click="emit('close')"><X :size="18" /></button>
          </header>
          <div class="modal-body"><slot /></div>
          <footer v-if="$slots.footer"><slot name="footer" /></footer>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.modal-layer { position: fixed; inset: 0; z-index: 85; display: grid; place-items: center; background: rgba(15, 23, 42, .30); padding: 16px; }
.modal-panel { display: flex; width: min(var(--modal-width), calc(100vw - 32px)); max-height: min(88vh, 820px); flex-direction: column; overflow: hidden; border-radius: 8px; background: #fff; box-shadow: 0 24px 64px rgba(15, 23, 42, .24); }
.modal-panel > header { display: flex; min-height: 56px; flex: 0 0 auto; align-items: center; justify-content: space-between; border-bottom: 1px solid #e2e8f0; padding: 0 20px; }
.modal-panel h2 { margin: 0; color: #0f172a; font-size: 15px; font-weight: 700; }
.modal-heading { min-width: 0; }.modal-heading h2, .modal-heading p { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.modal-heading p { margin: 3px 0 0; color: #71839d; font-size: 10.5px; }
.modal-panel header button { display: grid; width: 32px; height: 32px; place-items: center; border: 0; border-radius: 6px; background: transparent; color: #64748b; }
.modal-panel header button:hover { background: #f1f5f9; color: #0f172a; }
.modal-body { min-height: 0; flex: 1; overflow-y: auto; padding: 20px; }
.modal-panel > footer { display: flex; min-height: 56px; flex: 0 0 auto; align-items: center; justify-content: flex-end; gap: 8px; border-top: 1px solid #e2e8f0; background: #f8fafc; padding: 10px 20px; }
.modal-enter-active, .modal-leave-active { transition: opacity .18s ease; }
.modal-enter-active .modal-panel, .modal-leave-active .modal-panel { transition: transform .18s ease; }
.modal-enter-from, .modal-leave-to { opacity: 0; }
.modal-enter-from .modal-panel, .modal-leave-to .modal-panel { transform: translateY(8px) scale(.99); }
</style>
