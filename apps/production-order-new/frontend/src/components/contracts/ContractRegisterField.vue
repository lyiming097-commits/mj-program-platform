<script setup>
import { PlatformDateField, PlatformSearchSelect } from "@platform-ui";
import { money } from "./contractRegisterFields";

defineProps({
  field: { type: Object, required: true },
  value: { type: [String, Number], default: "" },
  editing: Boolean,
  busy: Boolean,
  suspended: Boolean,
  error: { type: String, default: "" },
});
const emit = defineEmits(["update"]);
function display(field, value) {
  if (["amount", "adjustmentAmount"].includes(field.key)) return money(value);
  return field.options?.find(option => option.value === value)?.label || value || "—";
}
</script>

<template>
  <div class="contract-field min-w-0 border-b py-2" :class="error ? 'border-red-200' : 'border-slate-100'" :data-contract-field="field.key">
    <label :for="editing && !field.readonly ? `contract-${field.key}` : undefined" class="mb-1.5 flex items-center gap-1.5 text-xs" :class="error ? 'text-red-600' : 'text-slate-500'">
      <component :is="field.icon" class="h-3.5 w-3.5" aria-hidden="true" />
      {{ field.label }}<span v-if="editing && field.required" class="text-red-600" aria-hidden="true">*</span>
    </label>
    <template v-if="editing && !field.readonly">
      <PlatformSearchSelect v-if="field.type === 'select'" :input-id="`contract-${field.key}`" :model-value="value" :options="field.options" :aria-label="field.label" :disabled="busy || suspended" :required="field.required" :invalid="Boolean(error)" :aria-describedby="error ? `contract-error-${field.key}` : ''" @change="emit('update', $event)" />
      <PlatformDateField v-else-if="field.type === 'date'" :id="`contract-${field.key}`" :model-value="String(value)" :name="field.key" type="date" :disabled="busy || suspended" :required="field.required" :invalid="Boolean(error)" :described-by="error ? `contract-error-${field.key}` : ''" @update:model-value="emit('update', $event)" />
      <textarea v-else-if="field.type === 'textarea'" :id="`contract-${field.key}`" :value="value" class="contract-control contract-textarea" rows="3" :maxlength="field.max" :disabled="busy" :aria-invalid="Boolean(error)" :aria-describedby="error ? `contract-error-${field.key}` : undefined" @input="emit('update', $event.target.value)" />
      <input v-else :id="`contract-${field.key}`" :value="value" :type="field.type || 'text'" class="contract-control" :class="{ 'font-mono tabular-nums': ['contractNo', 'amount'].includes(field.key) }" :maxlength="field.max" :min="field.type === 'number' ? (field.key === 'adjustmentAmount' ? '-99999999999999.99' : 0) : undefined" :max="field.type === 'number' ? '99999999999999.99' : undefined" :step="field.type === 'number' ? '0.01' : undefined" :required="field.required" :disabled="busy" :aria-invalid="Boolean(error)" :aria-describedby="error ? `contract-error-${field.key}` : undefined" @input="emit('update', $event.target.value)" />
      <p v-if="error" :id="`contract-error-${field.key}`" class="mt-1 text-xs text-red-600">{{ error }}</p>
    </template>
    <p v-else class="min-h-6 whitespace-pre-wrap break-words text-[15px] font-semibold text-slate-800" :class="{ 'font-mono tabular-nums': ['contractNo', 'amount'].includes(field.key) }">{{ display(field, value) }}</p>
  </div>
</template>

<style scoped>
@reference "../../styles.css";
.contract-control { @apply block h-9 w-full min-w-0 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900; }
.contract-control:focus-visible { @apply border-blue-400 outline-none ring-2 ring-blue-100; }
.contract-control[aria-invalid="true"] { @apply border-red-400 ring-2 ring-red-100; }
.contract-control:disabled { @apply cursor-not-allowed bg-slate-50 text-slate-500; }
.contract-textarea { @apply h-auto py-2; resize: vertical; }
</style>
