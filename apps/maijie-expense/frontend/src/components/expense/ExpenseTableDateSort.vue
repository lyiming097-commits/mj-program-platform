<script setup>
import { computed } from "vue";
import { ArrowDown, ArrowUp, ArrowUpDown } from "@lucide/vue";

defineProps({ required: Boolean, label: { type: String, default: "费用发生日期" } });
const order = defineModel({ type: String, default: "none" });
const next = {
  none: { value: "ascending", label: "按升序排列", icon: ArrowUpDown },
  ascending: { value: "descending", label: "按降序排列", icon: ArrowUp },
  descending: { value: "none", label: "恢复原始顺序", icon: ArrowDown },
};
const action = computed(() => next[order.value]);
</script>

<template>
  <button type="button" class="inline-flex items-center gap-1 whitespace-normal rounded-sm text-left leading-tight focus-visible:outline-2 focus-visible:outline-blue-600"
    :class="{ 'text-blue-600': order !== 'none' }" :aria-label="label + '：' + action.label" :title="action.label" @click="order = action.value">
    <span class="text-balance"><span v-if="required" class="text-rose-500" aria-hidden="true">* </span>{{ label }}</span>
    <component :is="action.icon" class="size-3.5 shrink-0" aria-hidden="true" />
  </button>
</template>
