<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, useId } from "vue";
import { X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import ExpenseConfirmDialog from "./ExpenseConfirmDialog.vue";

const props = defineProps({ title: String, dirty: Boolean, busy: Boolean, saveDisabled: Boolean,
  error: String, notice: String, suspended: Boolean, heading: String, saveLabel: String, cancelLabel: String, hideDirtyPrompt: Boolean, initialFocusSelector: String });
const emit = defineEmits(["save", "cancel"]);
const panel = ref(null), discardOpen = ref(false), id = useId();
let previousFocus;
function close() {
  if (props.busy || props.suspended) return;
  if (props.dirty) discardOpen.value = true;
  else emit("cancel");
}
function keydown(event) {
  if (props.suspended || discardOpen.value) return;
  // Teleported selectors and nested people pickers own their keyboard events.
  if (!panel.value?.contains(event.target)) return;
  if (event.key === "Escape") { event.preventDefault(); event.stopImmediatePropagation(); close(); }
  if (event.key !== "Tab") return;
  const controls = [...panel.value.querySelectorAll('button:not([disabled]), input:not([disabled]), textarea:not([disabled]), [tabindex="0"]')].filter(el => el.getClientRects().length);
  const first = controls[0], last = controls.at(-1);
  if (event.shiftKey && event.target === first) { event.preventDefault(); last?.focus(); }
  else if (!event.shiftKey && event.target === last) { event.preventDefault(); first?.focus(); }
}
onMounted(async () => {
  previousFocus = document.activeElement;
  await nextTick();
  (panel.value?.querySelector(props.initialFocusSelector || 'input:not([readonly]), textarea, [aria-haspopup]') || panel.value)?.focus();
});
onBeforeUnmount(() => nextTick(() => {
  if (previousFocus?.isConnected && !previousFocus.closest('[inert]')) previousFocus.focus({ preventScroll: true });
}));
</script>

<template>
  <Teleport to="body">
    <div class="expense-field-dialog-mask" v-backdrop-dismiss="close" :inert="suspended || discardOpen || undefined" :aria-hidden="suspended || discardOpen || undefined">
      <form ref="panel" class="expense-field-dialog expense-panel" role="dialog" aria-modal="true" :aria-labelledby="`${id}-title`" :aria-busy="busy" tabindex="-1" @submit.prevent="!busy && dirty && !saveDisabled && emit('save')" @keydown="keydown" @click.stop>
        <header class="flex items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
          <h2 :id="`${id}-title`" class="text-sm font-bold">{{ heading || `修改${title}` }}</h2>
          <button type="button" class="expense-icon-button" :aria-label="`关闭${title}编辑`" :disabled="busy" @click="close"><X class="size-4" /></button>
        </header>
        <div class="p-4"><slot />
          <p v-if="error" role="alert" class="mt-3 text-xs text-rose-600">{{ error }}</p>
          <p v-else-if="notice" role="status" class="mt-3 text-xs text-amber-700">{{ notice }}</p>
          <p v-if="dirty && !hideDirtyPrompt" role="status" class="mt-3 text-sm text-slate-700">是否保存对“{{ title }}”的修改？</p>
        </div>
        <footer class="flex justify-end gap-2 border-t border-slate-200 px-4 py-3">
          <button type="button" class="expense-button-secondary" :disabled="busy" @click="emit('cancel')">{{ cancelLabel || (dirty ? '不保存' : '取消') }}</button>
          <button type="submit" class="expense-button-primary" :disabled="busy || !dirty || saveDisabled">{{ busy ? '保存中…' : saveLabel || '保存此项' }}</button>
        </footer>
      </form>
    </div>
  </Teleport>
  <ExpenseConfirmDialog :open="discardOpen" @cancel="discardOpen = false" @confirm="emit('cancel')" />
</template>

<style scoped>
.expense-field-dialog-mask { position: fixed; inset: 0; z-index: 200; display: flex; align-items: center; justify-content: center; padding: 16px; background: rgb(15 23 42 / 30%); }
.expense-field-dialog { width: min(460px, 100%); max-height: calc(100dvh - 32px); overflow-y: auto; background: white; outline: none; }
</style>
