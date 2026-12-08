<script setup>
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { backdropDismiss as vBackdropDismiss } from "./backdrop-dismiss.js";

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, required: true },
  message: { type: String, required: true },
  confirmText: { type: String, default: "确认删除" },
  busy: { type: Boolean, default: false },
  error: { type: String, default: "" },
  suspended: { type: Boolean, default: false },
});
const emit = defineEmits(["cancel", "confirm"]);
const panel = ref(null);
const cancelButton = ref(null);
const id = useId();
let previousFocus;
function cancel() { if (!props.busy && !props.suspended) emit("cancel"); }
function handleKeydown(event) {
  if (!props.open || props.suspended) return;
  if (event.key === "Escape") {
    event.preventDefault(); event.stopImmediatePropagation(); cancel(); return;
  }
  if (event.key !== "Tab") return;
  const buttons = [...panel.value.querySelectorAll("button:not([disabled])")];
  const first = buttons[0], last = buttons.at(-1), active = document.activeElement;
  if (!first) { event.preventDefault(); panel.value.focus(); }
  else if (event.shiftKey && (active === first || !panel.value.contains(active))) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && (active === last || !panel.value.contains(active))) { event.preventDefault(); first.focus(); }
}
watch(() => props.open, async (value) => {
  if (value) {
    previousFocus = document.activeElement;
    window.addEventListener("keydown", handleKeydown, true);
    await nextTick();
    cancelButton.value?.focus();
  } else {
    window.removeEventListener("keydown", handleKeydown, true);
    const target = previousFocus;
    previousFocus = null;
    await nextTick();
    if (target?.isConnected && !target.closest("[inert]")) target.focus();
  }
}, { immediate: true });
onBeforeUnmount(() => window.removeEventListener("keydown", handleKeydown, true));
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="platform-confirm-backdrop" v-backdrop-dismiss="cancel" :inert="suspended ? true : undefined" :aria-hidden="suspended ? 'true' : undefined">
      <section ref="panel" class="platform-confirm-dialog" role="alertdialog" aria-modal="true" :aria-labelledby="`${id}-title`" :aria-describedby="`${id}-message`" :aria-busy="busy" tabindex="-1" @click.stop>
        <div class="platform-confirm-content">
          <h2 :id="`${id}-title`">{{ title }}</h2>
          <p :id="`${id}-message`">{{ message }}</p>
          <p v-if="error" class="platform-confirm-error" role="alert">{{ error }}</p>
        </div>
        <footer>
          <button ref="cancelButton" type="button" :disabled="busy" @click="cancel">取消</button>
          <button type="button" class="danger" :disabled="busy" @click="emit('confirm')">{{ busy ? '正在删除…' : confirmText }}</button>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.platform-confirm-backdrop { position: fixed; inset: 0; z-index: var(--mj-layer-confirm, 1400); display: flex; align-items: center; justify-content: center; padding: var(--mj-space, 16px); background: rgb(15 23 42 / 40%); }
.platform-confirm-dialog { width: 360px; max-width: 100%; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); background: var(--mj-surface); box-shadow: 0 20px 40px rgb(15 23 42 / 16%); font: var(--mj-text-size)/1.7 var(--mj-font); color: var(--mj-body); outline: none; }
.platform-confirm-content { padding: var(--mj-space); border-bottom: 1px solid var(--mj-border); }
h2 { margin: 0; font-size: var(--mj-text-size); color: var(--mj-text); }
p { margin: 8px 0 0; color: var(--mj-muted); overflow-wrap: anywhere; }
.platform-confirm-error { color: var(--mj-danger); }
footer { display: flex; justify-content: flex-end; gap: 8px; padding: var(--mj-space); }
button { height: var(--mj-control-height); padding: 0 var(--mj-space); border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); background: var(--mj-surface); color: var(--mj-body); font: inherit; font-weight: 600; cursor: pointer; }
button:hover:enabled { border-color: var(--mj-primary); color: var(--mj-primary); }
button.danger { border-color: var(--mj-danger); background: var(--mj-danger); color: var(--mj-surface); }
button:disabled { opacity: .5; cursor: not-allowed; }
</style>
