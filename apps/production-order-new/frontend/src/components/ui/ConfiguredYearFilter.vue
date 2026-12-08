<script setup>
import { computed, useAttrs } from "vue";

defineOptions({ inheritAttrs: false });

const attrs = useAttrs();

const props = defineProps({
  modelValue: { type: String, default: "" },
  years: { type: Array, default: () => [] },
});
const emit = defineEmits(["update:modelValue", "change"]);

const options = computed(() => [...new Set(props.years.map(Number).filter(Number.isInteger))].sort((a, b) => a - b));
const selectAttrs = computed(() => {
  const next = { ...attrs };
  delete next.class;
  delete next.style;
  return next;
});

function change(event) {
  const value = event.target.value;
  emit("update:modelValue", value);
  emit("change", value);
}
</script>

<template>
  <label class="date-filter configured-year-filter" :class="attrs.class" :style="attrs.style">
    <span>年份</span>
    <select v-bind="selectAttrs" :value="modelValue" @change="change">
      <option value="">自定义</option>
      <option v-for="year in options" :key="year" :value="String(year)">{{ year }}年</option>
    </select>
  </label>
</template>
