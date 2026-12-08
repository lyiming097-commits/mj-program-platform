<script setup>
import { computed, onBeforeUnmount, ref, useId, watch } from "vue";
import { Check, Search, X } from "@lucide/vue";
import { matchesDirectorySearchKeyword, PlatformDetailDrawer } from "@platform-ui";
import ExpensePagination from "@/components/expense/ExpensePagination.vue";

const props = defineProps({
  modelValue: { type: [String, Array], default: "" },
  multiple: { type: Boolean, default: false },
  selectedEmployees: { type: Array, default: () => [] },
  employees: { type: Array, default: () => [] },
  selectedLabel: { type: String, default: "" },
  wrapLabel: { type: Boolean, default: false },
  label: { type: String, default: "费用承担人" },
  description: { type: String, default: "按姓名、人员 ID、拼音或部门搜索，选择后自动填写承担部门。" },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
});
const emit = defineEmits(["update:modelValue", "open-change", "retry"]);
const open = ref(false);
const query = ref("");
const page = ref(1);
const searchInput = ref(null);
const resultsList = ref(null);
const titleId = `expense-employee-picker-${useId()}`;
const PAGE_SIZE = 20;
const selectionDisabled = computed(() => props.disabled || props.loading || Boolean(props.error));
const selectedIds = computed(() => new Set(props.multiple ? (Array.isArray(props.modelValue) ? props.modelValue : []) : [props.modelValue]));
const selectedPeople = computed(() => [...selectedIds.value].map(id => props.employees.find(item => item.id === id)
  || props.selectedEmployees.find(item => item.id === id) || { id, name: "历史收款人" }));
const displayLabel = computed(() => {
  if (props.selectedLabel) return props.selectedLabel;
  const employee = props.employees.find((item) => item.id === props.modelValue);
  return employee ? [employee.name, employee.department].filter(Boolean).join(" · ") : "";
});
const duplicateNames = computed(() => {
  const counts = new Map();
  for (const employee of props.employees) {
    const key = JSON.stringify([employee.name, employee.department]);
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  return counts;
});
function needsIdentity(employee) {
  return duplicateNames.value.get(JSON.stringify([employee.name, employee.department])) > 1;
}
const filteredEmployees = computed(() => props.employees.filter((employee) => matchesDirectorySearchKeyword(query.value, {
  names: [employee.name, employee.department],
  ids: employee.id,
  pinyin: employee.pinyin,
  pinyinInitials: employee.pinyinInitials,
})));
const pages = computed(() => Math.max(1, Math.ceil(filteredEmployees.value.length / PAGE_SIZE)));
const visibleEmployees = computed(() => filteredEmployees.value.slice((page.value - 1) * PAGE_SIZE, page.value * PAGE_SIZE));

function openPicker() {
  if (props.disabled) return;
  query.value = "";
  page.value = 1;
  open.value = true;
}
function selectEmployee(employee) {
  if (selectionDisabled.value) return;
  if (props.multiple) {
    emit("update:modelValue", selectedIds.value.has(employee.id)
      ? [...selectedIds.value].filter(id => id !== employee.id) : [...selectedIds.value, employee.id]);
    return;
  }
  emit("update:modelValue", employee.id);
  open.value = false;
}
function selectOnlyResult() {
  if (filteredEmployees.value.length === 1) selectEmployee(filteredEmployees.value[0]);
}
function focusResult(index) {
  const buttons = resultsList.value?.querySelectorAll("button:not([disabled])");
  if (!buttons?.length) return;
  const button = buttons[index < 0 ? buttons.length - 1 : Math.min(index, buttons.length - 1)];
  button.focus();
  button.scrollIntoView({ block: "nearest" });
}
function navigateResults(event) {
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
  const buttons = [...(resultsList.value?.querySelectorAll("button:not([disabled])") || [])];
  const index = buttons.indexOf(event.target.closest("button"));
  if (index < 0) return;
  event.preventDefault();
  if (event.key === "ArrowUp" && index === 0) searchInput.value?.focus();
  else focusResult(event.key === "Home" ? 0 : event.key === "End" ? -1 : Math.max(0, index + (event.key === "ArrowDown" ? 1 : -1)));
}
watch(query, () => { page.value = 1; });
watch(() => props.employees, () => { page.value = Math.min(page.value, pages.value); });
watch(() => props.disabled, (disabled) => { if (disabled) open.value = false; });
watch(open, (value) => emit("open-change", value), { flush: "sync" });
onBeforeUnmount(() => emit("open-change", false));
</script>

<template>
  <button type="button" class="expense-input flex items-center justify-between gap-2 text-left font-medium" :class="{ 'expense-employee-picker-wrap': wrapLabel }" :aria-label="label" aria-haspopup="dialog" :aria-expanded="open" :disabled="disabled" @click="openPicker">
    <span class="min-w-0" :class="[wrapLabel ? 'whitespace-normal wrap-anywhere' : 'truncate', { 'text-slate-400': !displayLabel }]" :title="displayLabel">{{ displayLabel || "搜索选择人员" }}</span>
    <span v-if="multiple && selectedPeople.length > 1" class="shrink-0 text-xs text-blue-700">{{ selectedPeople.length }} 人</span>
    <Search :size="16" class="shrink-0 text-slate-500" aria-hidden="true" />
  </button>

  <PlatformDetailDrawer v-model:open="open" :labelled-by="titleId">
    <header class="relative shrink-0 border-b border-slate-200 bg-white p-4">
      <h2 :id="titleId" class="mr-11 text-base font-bold">选择{{ label }}</h2>
      <p class="mr-11 mt-2 mb-3 text-xs text-slate-500">{{ description }}</p>
      <label class="expense-employee-picker-search relative block">
        <Search :size="16" class="absolute top-3 left-3 text-slate-500" aria-hidden="true" />
        <input ref="searchInput" v-model="query" type="search" class="expense-input" :aria-label="`搜索${label}`" placeholder="姓名、人员 ID、拼音或部门" autocomplete="off" @keydown.enter.prevent="selectOnlyResult" @keydown.down.prevent="focusResult(0)" @keydown.up.prevent="focusResult(-1)" />
      </label>
      <div v-if="multiple && selectedPeople.length" class="mt-3 flex flex-wrap gap-2" aria-label="已选收款人">
        <button v-for="employee in selectedPeople" :key="employee.id" type="button" class="expense-button-secondary" :aria-label="`移除收款人${employee.name}`" :disabled="selectionDisabled" @click="selectEmployee(employee)">{{ employee.name }}<X :size="12" aria-hidden="true" /></button>
      </div>
      <button type="button" class="expense-icon-button absolute top-3 right-3" aria-label="关闭人员选择" @click="open = false"><X :size="18" aria-hidden="true" /></button>
    </header>
    <section class="min-h-0 flex-1 overflow-y-auto p-3" aria-label="人员搜索结果">
      <p v-if="loading" class="px-3 py-9 text-center text-sm text-slate-500" role="status">正在加载人员...</p>
      <div v-else-if="error" class="px-3 py-9 text-center"><p class="text-sm text-rose-600" role="alert">{{ error }}</p><button type="button" class="expense-button-secondary mt-3" :disabled="disabled" @click="emit('retry')">重新加载人员</button></div>
      <template v-else>
      <p class="mb-2.5 text-xs text-slate-500" role="status">共 {{ filteredEmployees.length }} 位人员</p>
      <ul v-if="visibleEmployees.length" ref="resultsList" class="expense-panel divide-y divide-slate-200 overflow-hidden" @keydown="navigateResults">
        <li v-for="employee in visibleEmployees" :key="employee.id">
          <button type="button" class="flex min-h-11 w-full items-center gap-3 px-3 py-2.5 text-left text-slate-700 hover:bg-blue-50 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-blue-400" :class="{ 'bg-blue-50 text-blue-700': selectedIds.has(employee.id) }" :aria-label="`选择${employee.name}（${employee.department || '未分配部门'}）${needsIdentity(employee) ? ` · ${employee.id}` : ''}`" :aria-pressed="selectedIds.has(employee.id)" :disabled="selectionDisabled" @click="selectEmployee(employee)">
            <span class="flex-1 text-sm font-semibold wrap-anywhere">{{ employee.name }}<small v-if="needsIdentity(employee)" class="mt-1 block text-xs font-normal text-slate-500">{{ employee.id }}</small></span>
            <span class="flex-1 text-right text-xs text-slate-500 wrap-anywhere">{{ employee.department || "未分配部门" }}</span>
            <Check v-if="selectedIds.has(employee.id)" :size="16" class="shrink-0" aria-hidden="true" />
          </button>
        </li>
      </ul>
      <p v-else class="px-3 py-9 text-center text-sm text-slate-500">{{ query ? "未找到匹配人员，请调整搜索条件。" : "暂无可选人员。" }}</p>
      </template>
    </section>
    <ExpensePagination v-if="!loading && !error" :page="page" :pages="pages" :total="filteredEmployees.length" aria-label="人员分页" @change="page = $event" />
    <footer v-if="multiple" class="flex items-center justify-between border-t border-slate-200 p-3"><span class="text-xs text-slate-500">已选 {{ selectedPeople.length }} 人</span><button type="button" class="expense-button-primary" @click="open = false">完成</button></footer>
  </PlatformDetailDrawer>
</template>

<style scoped>
.expense-employee-picker-wrap { height: auto; min-height: 40px; padding-block: 8px; }
.expense-employee-picker-search { --expense-employee-search-inset: 36px; }
.expense-employee-picker-search input { padding-left: var(--expense-employee-search-inset); }
/* Personnel selection also opens above an approval drawer or workflow editor. */
:global(.platform-detail-drawer-root[aria-labelledby^="expense-employee-picker-"]) {
  z-index: var(--expense-layer-person-picker);
}
</style>
