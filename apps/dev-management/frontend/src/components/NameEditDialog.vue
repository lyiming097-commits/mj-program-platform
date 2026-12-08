<script setup>
import { nextTick, ref, useId, watch } from "vue";
import DevManagementDetailDrawer from "./DevManagementDetailDrawer.vue";

const props = defineProps({
  open: Boolean,
  modelValue: { type: String, default: "" },
  title: { type: String, required: true },
  label: { type: String, default: "名称" },
  closeLabel: { type: String, default: "关闭名称编辑" },
  errorMessage: { type: String, default: "" },
  busy: Boolean,
  submitDisabled: Boolean,
  maxLength: { type: Number, default: 255 },
  restoreFocus: { type: Boolean, default: true },
});
const emit = defineEmits(["update:modelValue", "submit", "close"]);
const input = ref(null);
const id = useId();

// Drafts, business validation and API writes remain with the caller.
function focusName(select = false) {
  if (!props.open || props.busy) return;
  input.value?.focus({ preventScroll: true });
  if (select) input.value?.select();
}
function close() {
  if (!props.busy) emit("close");
}
function submit() {
  if (!props.busy && !props.submitDisabled) emit("submit");
}
watch(() => props.open, async (open) => {
  if (!open) return;
  await nextTick();
  focusName(true);
}, { immediate: true, flush: "post" });
defineExpose({ focusName });
</script>

<template>
  <DevManagementDetailDrawer
    :open="open"
    presentation="dialog"
    :z-index="170"
    :labelled-by="`${id}-title`"
    :close-on-backdrop="false"
    :restore-focus="restoreFocus"
    @close="close"
  >
    <form
      class="name-edit-form w-[520px] max-w-full max-h-full overflow-auto rounded-lg border border-slate-200 bg-white p-5 text-[13px] text-slate-700 shadow-xl"
      data-dev-management-layer-panel
      tabindex="-1"
      :aria-busy="busy"
      novalidate
      @submit.prevent="submit"
    >
      <header class="mb-4 flex items-center justify-between gap-4">
        <h2 :id="`${id}-title`" class="m-0 text-base font-semibold text-slate-900">{{ title }}</h2>
        <button type="button" class="name-edit-close text-[22px] leading-none text-slate-500" :aria-label="closeLabel" :disabled="busy" @click="close">×</button>
      </header>
      <label :for="`${id}-name`" class="flex flex-col gap-2">
        {{ label }}
        <input
          :id="`${id}-name`"
          ref="input"
          :value="modelValue"
          class="min-w-0 rounded border border-slate-300 bg-white p-2"
          type="text"
          autocomplete="off"
          required
          :maxlength="maxLength"
          :disabled="busy"
          :aria-invalid="Boolean(errorMessage)"
          :aria-describedby="errorMessage ? `${id}-error` : undefined"
          @input="emit('update:modelValue', $event.target.value)"
        />
      </label>
      <p v-if="errorMessage" :id="`${id}-error`" class="mt-3 rounded bg-red-50 p-3 text-red-700" role="alert">{{ errorMessage }}</p>
      <footer class="mt-5 flex flex-wrap justify-end gap-2">
        <button type="button" class="name-edit-button rounded-md border border-slate-300 bg-white px-3 py-1.5 text-slate-600 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-600" :disabled="busy" @click="close">取消</button>
        <button type="submit" class="name-edit-button rounded-md border border-blue-600 bg-blue-600 px-3 py-1.5 text-white hover:bg-blue-700" :disabled="busy || submitDisabled">{{ busy ? "保存中…" : "保存" }}</button>
      </footer>
    </form>
  </DevManagementDetailDrawer>
</template>

<style scoped>
.name-edit-form button:focus-visible,
.name-edit-form input:focus-visible { outline: 2px solid var(--color-blue-500); outline-offset: 2px; }
.name-edit-form button:disabled,
.name-edit-form input:disabled { cursor: not-allowed; opacity: .5; }
.name-edit-close { min-width: 30px; min-height: 30px; }
</style>
