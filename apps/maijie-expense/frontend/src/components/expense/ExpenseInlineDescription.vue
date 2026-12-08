<script setup>
import { useId } from "vue";

const props = defineProps({ label: { type: String, required: true }, readonly: Boolean, disabled: Boolean, invalid: Boolean, describedBy: String });
const model = defineModel({ type: String, default: "" });
const emit = defineEmits(["input"]);
const editorId = `expense-description-${useId().replaceAll(":", "")}`;

// Keep the full text visible in embedded browsers without field-sizing.
const sizes = new WeakMap();
const vDescriptionSize = {
  mounted(el) {
    if (CSS.supports("field-sizing", "content")) return;
    let width = 0, frame = 0;
    const resize = () => {
      el.style.height = "auto";
      const style = getComputedStyle(el);
      el.style.height = `${Math.ceil(el.scrollHeight + parseFloat(style.borderTopWidth) + parseFloat(style.borderBottomWidth))}px`;
    };
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width === width) return;
      width = entry.contentRect.width;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(resize);
    });
    observer.observe(el);
    el.addEventListener("input", resize);
    sizes.set(el, { resize, cleanup() {
      observer.disconnect();
      cancelAnimationFrame(frame);
      el.removeEventListener("input", resize);
    } });
    resize();
  },
  updated(el) { sizes.get(el)?.resize(); },
  unmounted(el) { sizes.get(el)?.cleanup(); sizes.delete(el); },
};
</script>

<template>
  <div class="expense-description-field" @click.stop @keydown.stop>
    <div v-if="readonly" :id="editorId" class="expense-description-full" tabindex="0" :aria-label="label">{{ model || '未填写' }}</div>
    <textarea v-else :id="editorId" v-model="model" v-description-size class="expense-inline-textarea" rows="1" :aria-label="label" :title="model || '填写费用说明'" placeholder="填写费用说明" maxlength="255" required :disabled="disabled" :aria-invalid="invalid || undefined" :aria-describedby="describedBy" @input="emit('input')" />
  </div>
</template>

<style scoped>
.expense-description-field { min-width: 0; width: 100%; }
.expense-inline-textarea { box-sizing: border-box; width: 100%; min-width: 0; border: 1px solid var(--color-slate-200); border-radius: 6px; color: var(--color-slate-700); background: white; font: inherit; font-size: 12px; text-align: left; display: block; height: auto; min-height: 30px; field-sizing: content; resize: none; padding: 5px; line-height: 18px; white-space: pre-wrap; overflow-wrap: anywhere; overflow: hidden; }
.expense-inline-textarea:hover:not(:disabled), .expense-inline-textarea:focus { border-color: var(--color-blue-400); }
.expense-inline-textarea:focus { outline: 2px solid var(--color-blue-100); }
[aria-invalid="true"] { border-color: var(--color-rose-500); }
textarea:disabled { opacity: .6; cursor: not-allowed; }
.expense-description-full { min-height: 30px; padding: 5px 0; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.5; }
.expense-description-full:focus-visible { outline: 2px solid var(--color-blue-100); border-radius: 4px; }
</style>
