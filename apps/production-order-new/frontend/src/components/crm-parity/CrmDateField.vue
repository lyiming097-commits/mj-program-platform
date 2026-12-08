<script setup>
import { computed } from 'vue';

const props = defineProps({
  modelValue: { type: String, default: '' },
  readonly: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  ariaLabel: { type: String, default: '日期' },
  dataAiField: { type: String, default: '' },
});

const emit = defineEmits(['change', 'update:modelValue']);
const displayValue = computed(() => String(props.modelValue || '') || 'YYYY-MM-DD');

function openPicker(event) {
  if (props.readonly || props.disabled || typeof event.currentTarget?.showPicker !== 'function') return;
  try {
    event.currentTarget.showPicker();
  } catch {
    // The native date input remains keyboard-operable when showPicker is unavailable.
  }
}

function updateValue(event) {
  emit('update:modelValue', event.currentTarget.value);
}
</script>

<template>
  <span
    class="crm-date-field"
    :class="{
      'is-readonly': readonly,
      'is-disabled': disabled,
      'is-empty': !modelValue,
    }"
  >
    <span class="crm-date-field__value" aria-hidden="true">{{ displayValue }}</span>
    <input
      :value="modelValue"
      type="date"
      class="crm-date-field__input"
      :readonly="readonly"
      :disabled="disabled"
      :aria-label="ariaLabel"
      :data-ai-field="dataAiField || undefined"
      @click="openPicker"
      @input="updateValue"
      @change="emit('change', $event.currentTarget.value)"
    />
  </span>
</template>

<style scoped>
.crm-date-field {
  position: relative;
  display: block;
  width: 100%;
  height: 36px;
  overflow: hidden;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  background: #fff;
  color: #1e293b;
  transition: border-color 140ms ease, box-shadow 140ms ease, background-color 140ms ease;
}

.crm-date-field:not(.is-readonly, .is-disabled):hover {
  border-color: #bfdbfe;
}

.crm-date-field:focus-within {
  border-color: #60a5fa;
  box-shadow: 0 0 0 2px rgb(96 165 250 / 16%);
}

.crm-date-field.is-readonly,
.crm-date-field.is-disabled {
  border-color: #e2e8f0;
  background: #f1f5f9;
  color: #64748b;
}

.crm-date-field.is-empty {
  color: #94a3b8;
}

.crm-date-field__value {
  pointer-events: none;
  display: flex;
  height: 100%;
  align-items: center;
  padding: 0 10px;
  font-size: 14px;
  font-variant-numeric: tabular-nums;
  font-weight: 500;
  letter-spacing: 0;
}

.crm-date-field__input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100% !important;
  cursor: pointer;
  border: 0 !important;
  border-radius: inherit;
  background: transparent !important;
  padding: 0 !important;
  box-shadow: none !important;
  opacity: 0;
}

.crm-date-field__input:focus-visible {
  outline: 0;
}

.crm-date-field__input:disabled,
.crm-date-field__input[readonly] {
  cursor: default;
}
</style>
