<script setup>
import { computed } from "vue";
import FeedbackTableFilterMenu from "./FeedbackTableFilterMenu.vue";

const props = defineProps({
  year: { type: String, default: "" },
  month: { type: String, default: "" },
  day: { type: String, default: "" },
  yearOptions: { type: Array, required: true },
  labelPrefix: { type: String, default: "" },
});
const emit = defineEmits(["change"]);
const monthOptions = Array.from({ length: 12 }, (_, index) => String(index + 1));
const dayOptions = computed(() => {
  const count = props.year && props.month
    ? new Date(Number(props.year), Number(props.month), 0).getDate()
    : 31;
  return Array.from({ length: count }, (_, index) => String(index + 1));
});

function setPart(part, value) {
  emit("change", {
    year: part === "year" ? value : props.year,
    month: part === "year" ? "" : part === "month" ? value : props.month,
    day: part === "day" ? value : "",
  });
}
</script>

<template>
  <div class="flex items-center justify-center gap-1 md:grid md:grid-cols-[1.4fr_1fr_1fr]">
    <FeedbackTableFilterMenu :model-value="year" :options="yearOptions" searchable commit-on-select placeholder="年" search-placeholder="搜索年份" menu-width-class="w-[82px]" :aria-label="`${labelPrefix}年份筛选`" @change="setPart('year', $event)" />
    <FeedbackTableFilterMenu :model-value="month" :options="monthOptions" searchable commit-on-select placeholder="月" search-placeholder="搜索月份" menu-width-class="w-[62px]" :disabled="!year" :aria-label="`${labelPrefix}月份筛选`" @change="setPart('month', $event)" />
    <FeedbackTableFilterMenu :model-value="day" :options="dayOptions" searchable commit-on-select placeholder="日" search-placeholder="搜索日期" menu-width-class="w-[62px]" :disabled="!year || !month" align-right :aria-label="`${labelPrefix}日期筛选`" @change="setPart('day', $event)" />
  </div>
</template>
