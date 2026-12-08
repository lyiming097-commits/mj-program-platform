<script setup>
import { applicationAmountFor, changeApplicationAmount } from "@/utils/applicationAmounts";

const item = defineModel({ type: Object, required: true });
const props = defineProps({ field: String, label: String, company: String, compact: Boolean, disabled: Boolean });

function updateAmount(event) {
  const value = event.target.value;
  changeApplicationAmount(item.value, props.field, value);
  // Clearing an already-zero field does not trigger a reactive update.
  if (value === "") event.target.value = "0";
}
</script>

<template>
  <input :class="compact ? 'expense-cell-input text-right' : 'expense-input'" type="number" inputmode="decimal"
    min="0" max="9999999999.99" step="0.01" placeholder="0" :aria-label="label" :disabled="disabled"
    :value="applicationAmountFor(item, field, company)"
    @input="updateAmount" />
</template>
