<script setup>
import { Fragment, Text, useSlots } from "vue";

import SearchableSelect from "@/shared/SearchableSelect.vue";

defineOptions({ inheritAttrs: false });
const props = defineProps({
  modelValue: { type: [String, Number], default: "" },
  disabled: { type: Boolean, default: false },
  ariaLabel: { type: String, default: "" },
});
const emit = defineEmits(["update:modelValue", "change"]);
const slots = useSlots();

function textContent(children) {
  if (typeof children === "string" || typeof children === "number") return String(children);
  if (Array.isArray(children)) return children.map((node) => textContent(node.children)).join("");
  return "";
}

function collectOptions(nodes, result = []) {
  for (const node of nodes || []) {
    if (node.type === Fragment) collectOptions(node.children, result);
    else if (node.type !== Text && node.type === "option") {
      const label = textContent(node.children).trim();
      result.push({ label, value: node.props?.value ?? label, disabled: Boolean(node.props?.disabled) });
    }
  }
  return result;
}

function options() {
  return collectOptions(slots.default?.());
}

function select(value) {
  emit("update:modelValue", value);
  emit("change", { target: { value } });
}
</script>

<template>
  <SearchableSelect
    v-bind="$attrs"
    :model-value="modelValue"
    :disabled="disabled"
    :options="options()"
    option-value="value"
    :aria-label="ariaLabel"
    :searchable="options().length > 8"
    @update:model-value="select"
  />
</template>
