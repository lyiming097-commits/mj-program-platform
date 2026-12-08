<script setup>
import { X } from '@lucide/vue';

defineOptions({ inheritAttrs: false });

defineProps({
  modelValue: { type: String, default: '' },
  label: { type: String, required: true },
  placeholder: { type: String, default: '' },
  inputMode: { type: String, default: 'search' },
});

const emit = defineEmits(['update:modelValue', 'input', 'submit', 'clear']);

function updateValue(event) {
  const value = String(event?.target?.value || '');
  emit('update:modelValue', value);
  emit('input', value);
}

function clearValue() {
  emit('update:modelValue', '');
  emit('clear');
}
</script>

<template>
  <div v-bind="$attrs" class="order-list-filter-field relative" @click.stop @pointerdown.stop>
    <input
      type="search"
      class="order-list-filter-input h-7 w-full rounded-md border border-slate-200 bg-white text-xs font-medium text-slate-700 outline-none placeholder:text-slate-300 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
      :class="{ 'is-active': modelValue }"
      :value="modelValue"
      :placeholder="placeholder"
      :aria-label="label"
      :inputmode="inputMode"
      autocomplete="off"
      spellcheck="false"
      @input="updateValue"
      @keydown.enter.stop.prevent="emit('submit')"
    />
    <button
      v-if="modelValue"
      type="button"
      class="absolute right-1 top-1/2 inline-flex h-5 w-5 -translate-y-1/2 items-center justify-center rounded text-slate-300 hover:bg-slate-100 hover:text-slate-600"
      :aria-label="`清除${label}`"
      :title="`清除${label}`"
      @click="clearValue"
    >
      <X class="h-3 w-3" aria-hidden="true" />
    </button>
  </div>
</template>

<style scoped>
.order-list-filter-input {
  padding: 0 24px 0 8px;
}

.order-list-filter-input::-webkit-search-cancel-button,
.order-list-filter-input::-webkit-search-decoration {
  appearance: none;
}
</style>
