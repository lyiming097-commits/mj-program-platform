<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { X } from "lucide-vue-next";
import { ref, watch } from "vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, required: true },
  subtitle: { type: String, default: "" },
  width: { type: String, default: "760px" },
  mobile: { type: Boolean, default: false },
  workspace: { type: Boolean, default: false },
  nested: { type: Boolean, default: false },
});
const emit = defineEmits(["close"]);
const rendered = ref(false);
const visible = ref(false);
let closeTimer;

watch(
  () => props.open,
  (open) => {
    window.clearTimeout(closeTimer);
    if (open) {
      rendered.value = true;
      visible.value = false;
      window.setTimeout(() => { visible.value = true; }, 16);
      return;
    }
    visible.value = false;
    closeTimer = window.setTimeout(() => { rendered.value = false; }, 220);
  },
  { immediate: true },
);
</script>

<template>
  <Teleport to="body">
      <div v-if="rendered" class="drawer-layer" :class="{ 'is-visible': visible, 'is-nested': nested }" v-backdrop-dismiss="($event) => { emit('close') }">
        <section class="drawer-panel" :class="{ 'is-mobile': mobile, 'is-workspace': workspace }" :style="{ '--drawer-width': width }" role="dialog" aria-modal="true" :aria-label="title">
          <header class="drawer-header">
            <slot name="header">
              <div class="drawer-heading"><h2 class="drawer-title">{{ title }}</h2><p v-if="subtitle">{{ subtitle }}</p></div>
              <div class="drawer-header-actions">
                <slot name="actions" />
                <button type="button" class="icon-button" title="关闭" aria-label="关闭" @click="emit('close')">
                  <X :size="19" />
                </button>
              </div>
            </slot>
          </header>
          <div class="drawer-body"><slot /></div>
          <footer v-if="$slots.footer" class="drawer-footer"><slot name="footer" /></footer>
        </section>
      </div>
  </Teleport>
</template>

<style scoped>
.drawer-layer { position: fixed; inset: 0; z-index: 80; display: flex; justify-content: flex-end; background: rgba(15, 23, 42, .32); opacity: 0; transition: opacity .2s ease; }
.drawer-layer.is-visible { opacity: 1; }
.drawer-layer.is-nested { z-index: 110; }
.drawer-panel { display: flex; width: min(var(--drawer-width), calc(100vw - 32px)); height: 100%; flex-direction: column; background: #fff; box-shadow: -18px 0 45px rgba(15, 23, 42, .18); transform: translateX(100%); transition: transform .22s ease; }
.drawer-layer.is-visible .drawer-panel { transform: translateX(0); }
.drawer-header { display: flex; min-height: 58px; align-items: center; justify-content: space-between; border-bottom: 1px solid #e2e8f0; padding: 0 20px; }
.drawer-title { margin: 0; font-size: 16px; font-weight: 800; color: #0f172a; }
.drawer-heading { min-width: 0; }
.drawer-heading h2, .drawer-heading p { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.drawer-heading p { margin: 3px 0 0; color: #64748b; font-size: 10.5px; }
.drawer-header-actions { display: flex; flex: 0 0 auto; align-items: center; gap: 8px; }
.icon-button { display: grid; width: 34px; height: 34px; place-items: center; border: 0; border-radius: 6px; background: transparent; color: #64748b; cursor: pointer; }
.icon-button:hover { background: #f1f5f9; color: #0f172a; }
.drawer-body { min-height: 0; flex: 1; overflow-y: auto; padding: 20px; }
.drawer-panel.is-workspace { background: #eef3f8; }
.drawer-panel.is-workspace .drawer-header { min-height: 64px; background: #fff; }
.drawer-panel.is-workspace .drawer-body { overflow: hidden; padding: 16px; }
.drawer-footer { display: flex; min-height: 62px; align-items: center; justify-content: flex-end; gap: 8px; border-top: 1px solid #e2e8f0; background: #f8fafc; padding: 10px 20px; }
@media (max-width: 767px) {
  .drawer-panel.is-mobile { width: 100vw; max-width: none; }
  .drawer-header { min-height: 52px; padding: 0 14px; }
  .drawer-body { padding: 14px; }
  .drawer-footer { padding: 10px 14px max(10px, env(safe-area-inset-bottom)); }
}
</style>
