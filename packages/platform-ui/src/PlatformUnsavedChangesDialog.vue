<script setup>
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { backdropDismiss as vBackdropDismiss } from "./backdrop-dismiss.js";
const props = defineProps({ open: Boolean });
const emit = defineEmits(["cancel", "confirm"]);
const panel = ref(null);
const cancelButton = ref(null);
const id = useId();
let previousFocus;
function handleKeydown(event) {
  if (!props.open) return;
  if (event.key === "Escape") { event.preventDefault(); event.stopImmediatePropagation(); emit("cancel"); return; }
  if (event.key !== "Tab") return;
  const buttons = [...(panel.value?.querySelectorAll("button") || [])];
  const first = buttons[0], last = buttons.at(-1), active = document.activeElement;
  if (event.shiftKey && (active === first || !panel.value?.contains(active))) { event.preventDefault(); last?.focus(); }
  else if (!event.shiftKey && (active === last || !panel.value?.contains(active))) { event.preventDefault(); first?.focus(); }
}
watch(() => props.open, async value => {
  if (value) {
    previousFocus = document.activeElement;
    window.addEventListener("keydown", handleKeydown, true);
    await nextTick();
    if (props.open) cancelButton.value?.focus();
  } else {
    window.removeEventListener("keydown", handleKeydown, true);
    const target = previousFocus;
    previousFocus = null;
    await nextTick();
    if (target?.isConnected && !target.closest("[inert]")) target.focus({ preventScroll: true });
  }
}, { immediate: true });
onBeforeUnmount(() => window.removeEventListener("keydown", handleKeydown, true));
</script>
<template>
  <Teleport to="body">
    <div v-if="open" class="platform-unsaved-backdrop" v-backdrop-dismiss="() => emit('cancel')">
      <section ref="panel" class="platform-unsaved-dialog" role="alertdialog" aria-modal="true" :aria-labelledby="`${id}-title`" :aria-describedby="`${id}-message`" @click.stop>
        <div class="platform-unsaved-content"><h2 :id="`${id}-title`">是否放弃修改</h2><p :id="`${id}-message`">当前页面的修改尚未保存，离开后本次修改不会保留。</p></div>
        <footer><button ref="cancelButton" type="button" class="primary" @click="emit('cancel')">继续编辑</button><button type="button" class="danger" @click="emit('confirm')">确认放弃</button></footer>
      </section>
    </div>
  </Teleport>
</template>
<style scoped>
.platform-unsaved-backdrop { position: fixed; inset: 0; z-index: var(--mj-layer-confirm, 220); display: grid; place-items: center; padding: var(--mj-space, 12px); background: rgb(15 23 42 / 40%); }
.platform-unsaved-dialog { width: 360px; max-width: 100%; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-dialog-radius, 12px); background: var(--mj-surface, #fff); font: var(--mj-text-size, 14px)/1.7 var(--mj-font, sans-serif); box-shadow: 0 20px 40px rgb(15 23 42 / 16%); }
.platform-unsaved-content { padding: var(--mj-space, 12px); border-bottom: 1px solid var(--mj-border, #e2e8f0); }
h2 { margin: 0; font-size: var(--mj-text-size, 14px); color: var(--mj-text, #0f172a); }
p { margin: 8px 0 0; color: var(--mj-muted, #64748b); }
footer { display: flex; justify-content: flex-end; gap: 8px; padding: var(--mj-space, 12px); }
button { height: var(--mj-control-height, 36px); border: 1px solid; border-radius: var(--mj-control-radius, 8px); padding: 0 var(--mj-space, 12px); font: inherit; font-weight: 600; cursor: pointer; color: var(--mj-surface, #fff); }
button.primary { background: var(--mj-primary, #2563eb); border-color: var(--mj-primary, #2563eb); }
button.danger { background: var(--mj-danger, #dc2626); border-color: var(--mj-danger, #dc2626); }
</style>
