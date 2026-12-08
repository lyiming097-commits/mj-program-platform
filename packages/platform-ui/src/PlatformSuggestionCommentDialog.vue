<script setup>
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { MessageSquareText, Send, X } from "@lucide/vue";
import PlatformRichTextEditor from "./PlatformRichTextEditor.vue";
import { backdropDismiss as vBackdropDismiss } from "./backdrop-dismiss.js";

const props = defineProps({
  open: { type: Boolean, default: false },
  modelValue: { type: String, default: "" },
  busy: { type: Boolean, default: false },
  suspended: { type: Boolean, default: false },
  error: { type: String, default: "" },
  fieldError: { type: String, default: "" },
});
const emit = defineEmits(["update:modelValue", "close", "submit"]);
const panel = ref(null);
const editor = ref(null);
const id = useId();
let previousFocus;
const focusableSelector = 'button:not([disabled]),a[href],input:not([disabled]),[contenteditable="true"],[tabindex]:not([tabindex="-1"])';

function close() {
  if (!props.busy && !props.suspended) emit("close");
}
function handleKeydown(event) {
  if (!props.open || props.suspended) return;
  // Rich text image previews own their keyboard handling above this dialog.
  const targetDialog = event.target.closest?.('[role="dialog"],[role="alertdialog"]');
  if (targetDialog && !panel.value?.contains(targetDialog)) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    close();
    return;
  }
  if (event.key !== "Tab") return;
  const controls = [...(panel.value?.querySelectorAll(focusableSelector) || [])]
    .filter(control => control.getClientRects().length > 0);
  const first = controls[0], last = controls.at(-1), active = document.activeElement;
  if (!first) { event.preventDefault(); panel.value?.focus(); }
  else if (event.shiftKey && (active === first || !panel.value.contains(active))) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && (active === last || !panel.value.contains(active))) { event.preventDefault(); first.focus(); }
}
watch(() => props.open, async value => {
  if (value) {
    previousFocus = document.activeElement;
    window.addEventListener("keydown", handleKeydown);
    await nextTick();
    // Let the editor restore its model before focus starts an editing session.
    await nextTick();
    if (props.open && !props.suspended) editor.value?.focus();
  } else {
    window.removeEventListener("keydown", handleKeydown);
    const target = previousFocus;
    previousFocus = null;
    await nextTick();
    if (target?.isConnected && !target.closest("[inert]")) target.focus({ preventScroll: true });
  }
}, { immediate: true });
onBeforeUnmount(() => window.removeEventListener("keydown", handleKeydown));
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="suggestion-comment-backdrop" v-backdrop-dismiss="close" :inert="suspended ? true : undefined" :aria-hidden="suspended ? 'true' : undefined">
      <form ref="panel" class="suggestion-comment-dialog" role="dialog" aria-modal="true" :aria-labelledby="`${id}-title`" :aria-busy="busy" tabindex="-1" novalidate @submit.prevent="!busy && emit('submit')" @click.stop>
        <header>
          <h2 :id="`${id}-title`"><MessageSquareText :size="18" aria-hidden="true" />发表意见</h2>
          <button type="button" class="suggestion-comment-close" aria-label="关闭发表意见" :disabled="busy" @click="close"><X :size="20" aria-hidden="true" /></button>
        </header>
        <div class="suggestion-comment-body">
          <label :for="`${id}-editor`">讨论意见 <span aria-hidden="true">*</span></label>
          <PlatformRichTextEditor ref="editor" :editor-id="`${id}-editor`" :model-value="modelValue" aria-label="讨论意见" placeholder="发表讨论意见，可粘贴图片" :disabled="busy" :invalid="!!fieldError" :aria-describedby="fieldError ? `${id}-field-error` : ''" @update:model-value="emit('update:modelValue', $event)" />
          <p v-if="fieldError" :id="`${id}-field-error`" class="suggestion-comment-error" role="alert">{{ fieldError }}</p>
        </div>
        <div v-if="error" class="suggestion-comment-submit-error" role="alert">{{ error }}</div>
        <footer>
          <button type="button" :disabled="busy" @click="close">取消</button>
          <button type="submit" class="primary" :disabled="busy"><Send :size="16" aria-hidden="true" />{{ busy ? '正在发表…' : '发表意见' }}</button>
        </footer>
      </form>
    </div>
  </Teleport>
</template>

<style scoped>
.suggestion-comment-backdrop { --suggestion-comment-width: 640px; --suggestion-comment-gap: 8px; position: fixed; inset: 0; z-index: var(--mj-layer-dialog); display: flex; align-items: center; justify-content: center; padding: var(--mj-space); background: rgb(15 23 42 / 40%); }
.suggestion-comment-dialog { display: flex; flex-direction: column; width: var(--suggestion-comment-width); max-width: 100%; max-height: 100%; overflow: hidden; border: 1px solid var(--mj-border); border-radius: var(--mj-dialog-radius); background: var(--mj-surface); box-shadow: 0 20px 40px rgb(15 23 42 / 16%); font: var(--mj-text-size)/1.7 var(--mj-font); color: var(--mj-body); outline: none; }
header, footer { display: flex; align-items: center; gap: var(--suggestion-comment-gap); padding: var(--mj-space); flex-shrink: 0; }
header { justify-content: space-between; border-bottom: 1px solid var(--mj-border); }
h2 { display: flex; align-items: center; gap: var(--suggestion-comment-gap); margin: 0; color: var(--mj-text); font-size: var(--mj-text-size); }
h2 svg { color: var(--mj-primary); }
.suggestion-comment-body { padding: var(--mj-space); min-height: 0; overflow-y: auto; background: var(--mj-surface-soft); }
label { display: block; margin-bottom: var(--suggestion-comment-gap); color: var(--mj-text); font-weight: 600; }
label span, .suggestion-comment-error, .suggestion-comment-submit-error { color: var(--mj-danger); }
.suggestion-comment-error { margin: var(--suggestion-comment-gap) 0 0; }
.suggestion-comment-submit-error { padding: var(--mj-space); border-top: 1px solid var(--mj-border); overflow-wrap: anywhere; }
footer { justify-content: flex-end; border-top: 1px solid var(--mj-border); }
button { display: inline-flex; align-items: center; justify-content: center; gap: var(--suggestion-comment-gap); height: var(--mj-control-height); padding: 0 var(--mj-space); border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); background: var(--mj-surface); color: var(--mj-body); font: inherit; font-weight: 600; cursor: pointer; }
button:hover:enabled { border-color: var(--mj-primary); color: var(--mj-primary); }
button.primary { border-color: var(--mj-primary); background: var(--mj-primary); color: var(--mj-surface); }
button.primary:hover:enabled { background: var(--mj-primary-hover); color: var(--mj-surface); }
button.suggestion-comment-close { width: var(--mj-control-height); padding: 0; border-radius: 50%; }
button:disabled { opacity: .5; cursor: not-allowed; }
</style>
