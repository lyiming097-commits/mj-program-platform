<script setup>
import WarehouseDisabledHint from "./WarehouseDisabledHint.vue";
import { computed } from "vue";
import { PlatformDatePicker } from "@platform-ui";
import { useAttrs } from 'vue';
import { useRequiredValue } from '@/composables/useRequiredFields.js';

defineOptions({ inheritAttrs: false });
const props = defineProps({
  modelValue: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
  disabledReason: { type: String, default: "" },
  placeholder: { type: String, default: "请选择日期" },
  ariaLabel: { type: String, default: "选择日期" },
  ariaDescribedby: { type: String, default: "" },
  controlHeight: { type: String, default: "36px" },
  size: { type: String, default: "" },
  menuWidth: { type: String, default: "304px" },
  alignRight: { type: Boolean, default: false },
  min: { type: String, default: "" },
  max: { type: String, default: "" },
  required: Boolean,
});

const emit = defineEmits(["change", "update:modelValue"]);
const attrs = useAttrs();
useRequiredValue(() => props.required || attrs['aria-required'] === 'true' || attrs['aria-required'] === true, () => props.modelValue, () => props.ariaLabel, () => props.disabled);
const sharedSize = computed(() => props.size || "");

// The shared picker owns formatChineseDate, 清空、今天、上个月、下个月,
// pointerdown and event.key === "Escape" handling for every warehouse date field.
</script>

<template>
  <WarehouseDisabledHint :disabled="disabled" :reason="disabledReason" :label="ariaLabel"><PlatformDatePicker
    v-bind="$attrs"
    class="warehouse-date-picker"
    :model-value="modelValue"
    :disabled="disabled"
    :placeholder="placeholder"
    :aria-label="ariaLabel"
    :aria-describedby="ariaDescribedby"
    :aria-required="required || $attrs['aria-required'] || undefined"
    :control-height="controlHeight"
    :size="sharedSize"
    :menu-width="menuWidth"
    :menu-z-index="180"
    :align-right="alignRight"
    :min="min"
    :max="max"
    @update:model-value="emit('update:modelValue', $event)"
    @change="emit('change', $event)"
  /></WarehouseDisabledHint>
</template>

<style scoped>
/* Legacy warehouse selectors remain available while rendering is owned by PlatformDatePicker. */
.warehouse-date-picker-control { height: var(--warehouse-date-control-height); }
</style>
