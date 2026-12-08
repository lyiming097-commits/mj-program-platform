<script setup>
import { computed } from "vue";
import { CalendarDays } from "@lucide/vue";
const props = defineProps({
  id: { type: String, required: true },
  modelValue: { type: String, default: "" },
  name: { type: String, required: true },
  type: { type: String, required: true, validator: value => ["date", "month", "datetime-local"].includes(value) },
  disabled: { type: Boolean, default: false },
  invalid: { type: Boolean, default: false },
  required: { type: Boolean, default: false },
  ariaLabel: { type: String, default: "" },
  describedBy: { type: String, default: "" },
  placeholder: { type: String, default: "" },
});
const emit = defineEmits(["change", "update:modelValue"]);
const displayValue = computed(() => {
  const value = String(props.modelValue || "");
  return props.type === "datetime-local" ? value.replace("T", " ").slice(0,16) : value;
});
function openPicker(event) {
  if (props.disabled) return;
  try { event.currentTarget.showPicker?.(); } catch { /* Native keyboard entry stays available. */ }
}
</script>
<template>
  <div class="platform-date-field" :class="{ 'is-invalid': invalid, 'is-disabled': disabled }">
    <span aria-hidden="true" :class="{ 'is-placeholder': !displayValue }">{{ displayValue || placeholder }}</span>
    <CalendarDays :size="14" aria-hidden="true" />
    <input :id="id" :value="modelValue" :name="name" :type="type" :disabled="disabled" :required="required" :aria-label="ariaLabel || undefined" :aria-invalid="invalid" :aria-describedby="describedBy || undefined" @click="openPicker" @input="emit('update:modelValue', $event.currentTarget.value)" @change="emit('change')" />
  </div>
</template>
<style scoped>
.platform-date-field{position:relative;display:flex;height:32px;width:100%;max-width:14rem;align-items:center;justify-content:space-between;gap:8px;box-sizing:border-box;border:1px solid #e5e7eb;border-radius:6px;background:#fff;transition:border-color 160ms,box-shadow 160ms}
.platform-date-field>span{min-width:0;padding-left:8px;color:#1f2937;font-size:14px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.platform-date-field>svg{flex-shrink:0;margin-right:8px;color:#94a3b8;pointer-events:none}
.platform-date-field>input{position:absolute;inset:0;height:100%;width:100%;opacity:0;cursor:pointer}
.platform-date-field:focus-within{border-color:#60a5fa;box-shadow:0 0 0 2px #dbeafe}
.platform-date-field.is-invalid{border-color:#f87171;box-shadow:0 0 0 2px rgb(248 113 113 / 14%)}
.platform-date-field.is-disabled{opacity:.55}.platform-date-field.is-disabled input{cursor:not-allowed}
.platform-date-field>span.is-placeholder{color:#94a3b8;font-size:12px;font-weight:400}
</style>
