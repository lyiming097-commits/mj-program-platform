<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { apiGet } from "@/api";
import { FEEDBACK_WORKFLOW_STATES } from "@/lib/feedback";
import FeedbackStatisticsTable from "./FeedbackStatisticsTable.vue";

const props = defineProps({ search: { type: String, default: "" } });
const emit = defineEmits(["state-change"]);
const defaults = { creator: ["processing", "completed", "archived"], completer: ["completed", "archived"] };
const monthFormatter = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit" });
function currentMonth() {
  const parts = Object.fromEntries(monthFormatter.formatToParts(new Date()).map((part) => [part.type, part.value]));
  return `${parts.year}-${parts.month}`;
}
function validMonth(value) {
  return /^(?:[1-9]\d{3})-(?:0[1-9]|1[0-2])$/.test(value) && !value.startsWith("9999-");
}
function normalizeStates(value, fallback) {
  if (value === null) return [...fallback];
  const values = String(value).split(",");
  return FEEDBACK_WORKFLOW_STATES.map((state) => state.value).filter((state) => values.includes(state));
}
function normalizeCategories(value) {
  if (value === null || value === "all") return null;
  return [...new Set(String(value).split(",").filter((id) => /^[1-9]\d*$/.test(id)))];
}
function readSearch(search) {
  const params = new URLSearchParams(search);
  const month = params.get("month");
  const monthFor = (key) => {
    const value = params.get(key) ?? month;
    return validMonth(value || "") ? value : currentMonth();
  };
  return {
    creatorMonth: monthFor("creatorMonth"),
    completerMonth: monthFor("completerMonth"),
    creatorStates: normalizeStates(params.get("creatorStates"), defaults.creator),
    completerStates: normalizeStates(params.get("completerStates"), defaults.completer),
    creatorCategories: normalizeCategories(params.get("creatorCategories")),
    completerCategories: normalizeCategories(params.get("completerCategories")),
  };
}
const filters = ref(readSearch(props.search));
const categories = reactive({ items: [], loading: false, error: "" });
const categoryOptions = computed(() => categories.items.map((item) => ({ value: String(item.id), label: item.name })));
const categoryValues = (kind) => filters.value[`${kind}Categories`] ?? categoryOptions.value.map((option) => option.value);
let categoryRequestSequence = 0;
async function loadCategories() {
  const sequence = ++categoryRequestSequence;
  categories.loading = true;
  categories.error = "";
  try {
    const response = await apiGet("/api/feedback/categories");
    if (sequence === categoryRequestSequence) categories.items = response.items || [];
  } catch (reason) {
    if (sequence === categoryRequestSequence) categories.error = reason instanceof Error ? reason.message : "问题分类加载失败";
  } finally {
    if (sequence === categoryRequestSequence) categories.loading = false;
  }
}
const tables = reactive({
  creator: { rows: [], loading: false, error: "" },
  completer: { rows: [], loading: false, error: "" },
});
const requestSequence = { creator: 0, completer: 0 };
const monthLabel = (month) => month.replace("-", "年") + "月";

async function load(kind) {
  const sequence = ++requestSequence[kind];
  const table = tables[kind];
  table.loading = true;
  table.error = "";
  table.rows = [];
  try {
    const response = await apiGet("/api/feedback/statistics", {
      month: filters.value[`${kind}Month`],
      creatorStates: kind === "creator" ? filters.value.creatorStates.join(",") || "none" : "none",
      completerStates: kind === "completer" ? filters.value.completerStates.join(",") || "none" : "none",
      categoryIds: filters.value[`${kind}Categories`] === null ? undefined : filters.value[`${kind}Categories`].join(",") || "none",
    });
    if (sequence !== requestSequence[kind]) return;
    table.rows = response[kind === "creator" ? "creators" : "completers"];
  } catch (reason) {
    if (sequence !== requestSequence[kind]) return;
    table.error = reason instanceof Error ? reason.message : "统计加载失败";
  } finally {
    if (sequence === requestSequence[kind]) table.loading = false;
  }
}
function updateFilters(patch) {
  const next = { ...filters.value, ...patch };
  const params = new URLSearchParams({
    creatorMonth: next.creatorMonth,
    completerMonth: next.completerMonth,
    creatorStates: next.creatorStates.join(","),
    completerStates: next.completerStates.join(","),
    creatorCategories: next.creatorCategories?.join(",") ?? "all",
    completerCategories: next.completerCategories?.join(",") ?? "all",
  });
  emit("state-change", params.toString());
}
function updateCategories(kind, values) {
  const all = categoryOptions.value.length > 0 && categoryOptions.value.every((option) => values.includes(option.value));
  updateFilters({ [`${kind}Categories`]: all ? null : values });
}
function reset(kind) {
  updateFilters({ [`${kind}Month`]: currentMonth(), [`${kind}States`]: [...defaults[kind]], [`${kind}Categories`]: null });
}
watch(() => props.search, (search) => {
  filters.value = readSearch(search);
});
for (const kind of ["creator", "completer"]) {
  watch(() => [filters.value[`${kind}Month`], filters.value[`${kind}States`].join(","), filters.value[`${kind}Categories`]?.join(",") ?? "all"].join("|"), () => load(kind), { immediate: true });
}
onMounted(loadCategories);
onBeforeUnmount(() => {
  categoryRequestSequence += 1;
  requestSequence.creator += 1;
  requestSequence.completer += 1;
});
</script>

<template>
  <section class="flex min-h-0 min-w-0 flex-1 flex-col" aria-label="提议统计">
    <header class="shrink-0 border-b border-slate-200 bg-white px-4 py-3">
      <h1 class="text-base font-semibold text-slate-900">提议统计</h1>
    </header>
    <div class="grid min-h-0 flex-1 grid-cols-1 gap-4 overflow-y-auto p-4 md:grid-cols-2 md:grid-rows-[minmax(0,1fr)] md:overflow-hidden">
      <FeedbackStatisticsTable
        title="发起人统计" person-label="发起人" :description="`${monthLabel(filters.creatorMonth)}发起的提议，按数量从多到少排列`"
        :month="filters.creatorMonth" :states="filters.creatorStates" :rows="tables.creator.rows" :loading="tables.creator.loading" :error="tables.creator.error"
        :category-values="categoryValues('creator')" :all-categories="filters.creatorCategories === null" :category-options="categoryOptions" :categories-loading="categories.loading" :categories-error="categories.error"
        @categories-change="updateCategories('creator', $event)" @categories-retry="loadCategories"
        @month-change="updateFilters({ creatorMonth: $event })" @states-change="updateFilters({ creatorStates: $event })" @retry="load('creator')" @reset="reset('creator')"
      />
      <FeedbackStatisticsTable
        title="完成人统计" person-label="完成人" :description="`${monthLabel(filters.completerMonth)}提交完成的提议，按实际提交人统计；退回重做后以再次提交为准`"
        :month="filters.completerMonth" :states="filters.completerStates" :rows="tables.completer.rows" :loading="tables.completer.loading" :error="tables.completer.error"
        :category-values="categoryValues('completer')" :all-categories="filters.completerCategories === null" :category-options="categoryOptions" :categories-loading="categories.loading" :categories-error="categories.error"
        @categories-change="updateCategories('completer', $event)" @categories-retry="loadCategories"
        @month-change="updateFilters({ completerMonth: $event })" @states-change="updateFilters({ completerStates: $event })" @retry="load('completer')" @reset="reset('completer')"
      />
    </div>
  </section>
</template>
