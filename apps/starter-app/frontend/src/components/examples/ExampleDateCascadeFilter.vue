<script setup>
import { computed } from "vue";

import TableFilterMenu from "@/components/examples/TableFilterMenu.vue";

const props = defineProps({
  modelValue: {
    type: Object,
    default: () => ({ year: "", month: "", day: "" }),
  },
  years: { type: Array, default: () => [] },
  defaultYear: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
});

const emit = defineEmits(["change"]);

const selectedYear = computed(() => String(props.modelValue?.year || "").trim());
const selectedMonth = computed(() => String(props.modelValue?.month || "").trim());
const selectedDay = computed(() => String(props.modelValue?.day || "").trim());

const yearOptions = computed(() => uniqueStrings([
  props.defaultYear,
  selectedYear.value,
  ...props.years,
])
  .sort((left, right) => Number(left) - Number(right))
  .map((year) => ({ value: year, label: year })));

const monthOptions = computed(() => Array.from({ length: 12 }, (_, index) => {
  const value = String(index + 1);
  return { value, label: value };
}));

const daysInMonth = computed(() => {
  const year = Number(selectedYear.value);
  const month = Number(selectedMonth.value);
  if (!year || !month) return 31;
  return new Date(year, month, 0).getDate();
});

const dayOptions = computed(() => Array.from({ length: daysInMonth.value }, (_, index) => {
  const value = String(index + 1);
  return { value, label: value };
}));

function uniqueStrings(values) {
  return [...new Set(values
    .map((value) => String(value || "").trim())
    .filter(Boolean))];
}

function normalizePart(value) {
  return String(value || "").trim();
}

function normalizeNext(part, value) {
  const next = {
    year: selectedYear.value,
    month: selectedMonth.value,
    day: selectedDay.value,
  };
  next[part] = normalizePart(value);

  if (part === "year") {
    if (!next.year) {
      next.month = "";
      next.day = "";
    }
  }

  if (part === "month") {
    if (!next.year || !next.month) {
      next.day = "";
    }
  }

  if (part === "day" && (!next.year || !next.month)) {
    next.day = "";
  }

  const maxDay = next.year && next.month
    ? new Date(Number(next.year), Number(next.month), 0).getDate()
    : 31;
  if (Number(next.day) > maxDay) next.day = "";

  return next;
}

function changePart(part, value) {
  emit("change", normalizeNext(part, value));
}
</script>

<template>
  <div class="example-date-filter flex items-center justify-center gap-1">
    <TableFilterMenu
      :model-value="selectedYear"
      :options="yearOptions"
      class="w-[76px]"
      searchable
      commit-on-select
      aria-label="日期年份筛选"
      placeholder="年"
      search-placeholder="搜索年份"
      menu-width-class="w-[88px]"
      :disabled="disabled"
      @change="changePart('year', $event)"
    />
    <TableFilterMenu
      :model-value="selectedMonth"
      :options="monthOptions"
      class="w-[46px]"
      searchable
      commit-on-select
      aria-label="日期月份筛选"
      placeholder="月"
      search-placeholder="搜索月份"
      menu-width-class="w-[60px]"
      :disabled="disabled || !selectedYear"
      @change="changePart('month', $event)"
    />
    <TableFilterMenu
      :model-value="selectedDay"
      :options="dayOptions"
      class="w-[46px]"
      searchable
      commit-on-select
      aria-label="日期日筛选"
      placeholder="日"
      search-placeholder="搜索日期"
      menu-width-class="w-[60px]"
      align-right
      :disabled="disabled || !selectedYear || !selectedMonth"
      @change="changePart('day', $event)"
    />
  </div>
</template>
