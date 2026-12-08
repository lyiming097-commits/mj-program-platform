<script setup>
import { computed, ref, useId } from 'vue';

const props = defineProps({
  field: { type: Object, required: true },
  name: String,
  value: [String, Number],
  before: String,
  after: String,
  editable: Boolean,
  busy: Boolean,
  changed: Boolean,
  hideUnchanged: Boolean,
  invalid: Boolean,
  sourceChanged: Boolean,
  showLabel: Boolean,
  showBefore: { type: Boolean, default: true },
});
const emit = defineEmits(['change']);
const inputId = useId();
const errorId = `${inputId}-error`;
const focused = ref(false);
const typedValue = ref(''), hasTypedValue = ref(false);
const hideValue = computed(() => props.hideUnchanged && !props.changed && !props.invalid);
const inputValue = computed(() => props.hideUnchanged && focused.value && hasTypedValue.value ? typedValue.value
  : hideValue.value ? '' : props.value ?? '');
function focusInput() {
  if (!props.hideUnchanged) return;
  focused.value = true; hasTypedValue.value = false;
}
function input(event) {
  if (!props.editable || props.busy) return;
  if (props.hideUnchanged) { typedValue.value = event.target.value; hasTypedValue.value = true; }
  emit('change', { key: props.field.key, value: event.target.value, invalid: !event.target.validity.valid });
}
</script>

<template>
  <div class="price-value-field" :class="{ 'is-changed': changed, 'is-text': field.type === 'text' }">
    <label v-if="showLabel" class="price-value-label" :for="editable ? inputId : undefined">{{ field.label }}</label>
    <textarea v-if="editable && field.key === 'costDescription'" :id="inputId" :value="value ?? ''" :aria-label="`${name}修改后${field.label}`" :disabled="busy" rows="2" maxlength="4000" @input="input" />
    <input v-else-if="editable" :id="inputId" :value="inputValue" :aria-label="`${name}修改后${field.label}`" :type="field.type" :inputmode="field.type === 'number' ? 'decimal' : undefined" :step="field.type === 'number' ? '0.01' : undefined" :maxlength="field.type === 'text' ? 4000 : undefined" :aria-invalid="invalid || undefined" :aria-describedby="invalid ? errorId : undefined" :disabled="busy" @input="input" @focus="focusInput" @blur="focused = false" />
    <span v-else class="price-value-display" :class="{ 'is-calculated': field.readOnly }" :aria-label="`${name}修改后${field.label}`">{{ hideValue ? '' : after }}</span>
    <span v-if="showBefore && (changed || sourceChanged)" class="price-value-before" :aria-label="`${name}${sourceChanged ? '最新正式' : '原'}${field.label}`"><span>{{ sourceChanged ? '最新' : '原' }}</span> {{ before }}</span>
    <span v-if="invalid" :id="errorId" class="price-value-error">请输入有效数字，最多两位小数</span>
  </div>
</template>

<style scoped>
.price-value-field { display: flex; flex-direction: column; gap: 4px; min-width: 0; font-variant-numeric: tabular-nums; }
.price-value-label { color: var(--card-muted); font-size: 12px; line-height: 1.5; }
.price-value-field input, .price-value-field textarea { box-sizing: border-box; width: 100%; min-width: 0; min-height: var(--card-control-height); padding: 6px var(--card-control-inline-pad, 10px); border: 1px solid var(--card-line); border-radius: 6px; background: var(--card-surface); color: var(--card-text); font: inherit; text-align: right; outline: none; }
.price-value-field input:focus, .price-value-field textarea:focus { border-color: var(--card-primary); box-shadow: 0 0 0 2px var(--card-primary-soft); }
.price-value-field input[type=number] { appearance: textfield; -moz-appearance: textfield; }
.price-value-field input::-webkit-inner-spin-button, .price-value-field input::-webkit-outer-spin-button { -webkit-appearance: none; margin: 0; }
.price-value-display { display: flex; justify-content: flex-end; align-items: center; min-height: var(--card-control-height); padding: 6px 0; text-align: right; overflow-wrap: anywhere; }
.price-value-display.is-calculated { font-weight: 600; }
.price-value-before { color: var(--card-muted); font-size: 12px; line-height: 1.4; text-align: right; overflow-wrap: anywhere; }
.price-value-before > span { margin-right: 3px; }
.is-changed input, .is-changed textarea { background: var(--card-primary-soft); border-color: var(--card-primary-line); color: var(--card-primary); }
.is-changed .price-value-display { color: var(--card-primary); }
.is-text input, .is-text textarea, .is-text .price-value-before { text-align: left; }
.is-text .price-value-display { display: block; text-align: left; white-space: pre-wrap; }
.price-value-field textarea { resize: vertical; }
.price-value-field input[aria-invalid=true] { border-color: var(--card-danger); }
.price-value-error { color: var(--card-danger); font-size: 12px; }
.price-value-field input:disabled, .price-value-field textarea:disabled { cursor: not-allowed; opacity: .6; }
</style>
