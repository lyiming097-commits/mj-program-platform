<script setup>
import { computed } from "vue";

const props = defineProps({
  id: { type: String, required: true },
  modelValue: { type: String, default: "" },
  name: { type: String, required: true },
  disabled: { type: Boolean, default: false },
  required: { type: Boolean, default: false },
  min: { type: String, default: "" },
  invalid: { type: Boolean, default: false },
  ariaDescribedby: { type: String, default: "" },
  type: {
    type: String,
    required: true,
    validator: (value) => ["date", "month", "datetime-local"].includes(value),
  },
});

const emit = defineEmits(["change", "update:modelValue"]);

const displayValue = computed(() => {
  const value = String(props.modelValue || "");
  if (!value || props.type !== "datetime-local") return value;
  const [date, time] = value.split("T");
  return date && time ? `${date} ${time.slice(0, 5)}` : value;
});

function openPicker(event) {
  const input = event.currentTarget;
  if (typeof input?.showPicker !== "function") return;
  try {
    input.showPicker();
  } catch {
    // The native input remains keyboard-operable if a browser blocks showPicker().
  }
}

function updateValue(event) {
  emit("update:modelValue", event.currentTarget.value);
}
</script>

<template>
  <div class="relative h-8 w-full max-w-[14rem] rounded-md border border-gray-200 bg-white transition-colors focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100">
    <span aria-hidden="true" class="pointer-events-none flex h-full items-center px-2 text-sm font-semibold text-gray-800">
      {{ displayValue }}
    </span>
    <input
      :id="id"
      :value="modelValue"
      :name="name"
      :type="type"
      :disabled="disabled"
      :required="required"
      :min="min || undefined"
      :aria-invalid="invalid ? 'true' : undefined"
      :aria-describedby="ariaDescribedby || undefined"
      class="absolute inset-0 h-full w-full cursor-pointer opacity-0"
      @click="openPicker"
      @input="updateValue"
      @change="emit('change')"
    />
  </div>
</template>
