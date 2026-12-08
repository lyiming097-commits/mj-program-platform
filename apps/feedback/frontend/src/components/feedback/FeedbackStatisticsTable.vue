<script setup>
import { computed, ref, useId, watch } from "vue";
import { LoaderCircle, RotateCcw } from "@lucide/vue";
import FeedbackTableFilterMenu from "./FeedbackTableFilterMenu.vue";
import { FEEDBACK_WORKFLOW_STATES } from "@/lib/feedback";

const props = defineProps({
  title: { type: String, required: true },
  personLabel: { type: String, required: true },
  description: { type: String, required: true },
  month: { type: String, required: true },
  states: { type: Array, required: true },
  categoryValues: { type: Array, required: true },
  categoryOptions: { type: Array, required: true },
  allCategories: { type: Boolean, default: true },
  categoriesLoading: { type: Boolean, default: false },
  categoriesError: { type: String, default: "" },
  rows: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
});
const emit = defineEmits(["month-change", "states-change", "categories-change", "categories-retry", "retry", "reset"]);
const monthInput = ref(props.month);
const monthError = ref("");
const monthErrorId = useId();
watch(() => props.month, (month) => {
  monthInput.value = month;
  monthError.value = "";
});
function applyMonth(event) {
  const value = event.target.value;
  monthInput.value = value;
  if (!/^(?:[1-9]\d{3})-(?:0[1-9]|1[0-2])$/.test(value) || value.startsWith("9999-")) {
    monthError.value = "请选择有效的统计月份";
    return;
  }
  monthError.value = "";
  emit("month-change", value);
}
function reset() {
  monthInput.value = props.month;
  monthError.value = "";
  emit("reset");
}
const columns = computed(() => FEEDBACK_WORKFLOW_STATES.filter((state) => props.states.includes(state.value)));
const total = computed(() => props.rows.reduce((sum, row) => sum + row.total, 0));
const stateTotal = (state) => props.rows.reduce((sum, row) => sum + (row.counts[state] || 0), 0);
</script>

<template>
  <section class="flex min-h-0 min-w-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm" :aria-label="title" :aria-busy="loading">
    <header class="feedback-list-toolbar shrink-0 space-y-3 border-b border-slate-200 px-4 py-3">
      <div>
        <h2 class="text-base font-semibold text-slate-900">{{ title }}</h2>
        <p class="mt-1 min-h-8 text-xs leading-4 text-slate-500">{{ description }}</p>
      </div>
      <div class="flex flex-wrap items-center gap-3">
        <label class="flex items-center gap-2 whitespace-nowrap text-xs text-slate-500">统计月份
          <input :value="monthInput" :aria-label="`${title}月份`" type="month" min="1000-01" max="9998-12" class="h-9 min-w-0 rounded-lg border border-slate-200 bg-white px-2 text-sm text-slate-900 focus:border-blue-300 focus:outline-none focus:ring-2 focus:ring-blue-100" :aria-invalid="Boolean(monthError)" :aria-describedby="monthError ? monthErrorId : undefined" @change="applyMonth" />
        </label>
        <div class="flex items-center gap-2">
          <span class="text-xs text-slate-500">状态</span>
          <FeedbackTableFilterMenu
            class="w-28"
            :model-value="states"
            :options="FEEDBACK_WORKFLOW_STATES"
            multiple
            placeholder="请选择状态"
            :aria-label="`${personLabel}统计状态筛选`"
            @change="$emit('states-change', $event)"
          />
        </div>
        <div class="flex items-center gap-2">
          <span class="whitespace-nowrap text-xs text-slate-500">问题分类</span>
          <FeedbackTableFilterMenu
            class="w-28"
            :model-value="categoryValues"
            :options="categoryOptions"
            :loading="categoriesLoading"
            :error-text="categoriesError"
            multiple searchable
            placeholder="请选择分类"
            search-placeholder="搜索问题分类"
            :aria-label="`${personLabel}统计问题分类筛选`"
            @change="$emit('categories-change', $event)"
          />
        </div>
        <button type="button" class="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-600 hover:bg-slate-50" :aria-label="`重置${title}`" @click="reset"><RotateCcw class="h-4 w-4" aria-hidden="true" />重置</button>
      </div>
      <p v-if="monthError" :id="monthErrorId" class="text-sm text-red-600" role="alert">{{ monthError }}</p>
      <p v-if="categoriesError" class="flex items-center gap-2 text-sm text-red-600" role="alert">
        <span>{{ categoriesError }}</span>
        <button type="button" class="underline hover:no-underline" :aria-label="`重试${title}问题分类`" @click="$emit('categories-retry')">重试</button>
      </p>
    </header>
    <div v-if="loading" class="flex min-h-32 items-center justify-center gap-2 text-sm text-slate-500" role="status"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" aria-hidden="true" />正在统计...</div>
    <div v-else-if="error" class="flex min-h-32 items-center justify-center gap-3 px-4 text-sm text-red-700" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="inline-flex h-9 shrink-0 items-center gap-1 rounded-lg border border-red-200 px-3 hover:bg-red-50" :aria-label="`重试${title}`" @click="$emit('retry')"><RotateCcw class="h-4 w-4" aria-hidden="true" />重试</button>
    </div>
    <div v-else class="min-h-0 flex-1 overflow-auto" tabindex="0" role="region" :aria-label="`${title}表格`">
      <table class="feedback-list-table w-full border-separate border-spacing-0 text-sm tabular-nums">
        <caption class="sr-only">{{ title }}，按提议数量从多到少排列</caption>
        <thead class="sticky top-0 z-10">
          <tr>
            <th scope="col" class="w-16 whitespace-nowrap px-4 py-3 text-center">序号</th>
            <th scope="col" class="whitespace-nowrap px-4 py-3 text-left">{{ personLabel }}</th>
            <th v-for="state in columns" :key="state.value" scope="col" class="whitespace-nowrap px-4 py-3 text-right">{{ state.label }}</th>
            <th scope="col" class="whitespace-nowrap px-4 py-3 text-right" aria-sort="descending">提议数量</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="!rows.length"><td :colspan="columns.length + 3" class="h-28 px-4 text-center text-slate-500">{{ !states.length ? '请选择至少一个状态' : !allCategories && !categoryValues.length ? '请选择至少一个问题分类' : '该月份暂无符合筛选的提议' }}</td></tr>
          <tr v-for="(row, index) in rows" :key="row.userId" class="feedback-list-row text-slate-600">
            <td class="px-4 py-2 text-center text-slate-400">{{ index + 1 }}</td>
            <th scope="row" class="whitespace-nowrap px-4 py-2 text-left font-medium text-slate-900">{{ row.name }}</th>
            <td v-for="state in columns" :key="state.value" class="px-4 py-2 text-right">{{ row.counts[state.value] || 0 }}</td>
            <td class="px-4 py-2 text-right font-semibold text-slate-900">{{ row.total }}</td>
          </tr>
        </tbody>
        <tfoot v-if="rows.length" class="sticky bottom-0 bg-slate-50 font-semibold text-slate-700">
          <tr>
            <th colspan="2" scope="row" class="whitespace-nowrap px-4 py-3 text-left">合计（{{ rows.length }} 人）</th>
            <td v-for="state in columns" :key="state.value" class="px-4 py-3 text-right">{{ stateTotal(state.value) }}</td>
            <td class="px-4 py-3 text-right">{{ total }}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  </section>
</template>

<style scoped>
.feedback-list-row th {
  border-right: 1px solid #e5edf6;
  border-bottom: 1px solid #e5edf6;
  vertical-align: middle;
  background-color: #ffffff;
}
.feedback-list-row:nth-child(even) th { background-color: #fbfdff; }
.feedback-list-row:hover th { background-color: #eff6ff; }
</style>
