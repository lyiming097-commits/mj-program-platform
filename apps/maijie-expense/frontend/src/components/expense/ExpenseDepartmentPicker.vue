<script setup>
import { computed, nextTick, ref, useTemplateRef, watch } from "vue";
import { ArrowLeft, ChevronRight } from "@lucide/vue";
import PlatformTableFilterMenu from "@platform-ui/PlatformTableFilterMenu.vue";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";
import { accountingDepartmentLabel, departmentSnapshot } from "@/utils/accountingDepartment";

const props = defineProps({
  modelValue: { type: String, default: "" },
  selectedDepartment: { type: Object, default: null },
  departments: { type: Array, default: () => [] }, employees: { type: Array, default: () => [] },
  label: { type: String, default: "部门" }, disabled: Boolean, loading: Boolean,
  placeholder: { type: String, default: "" }, wrapLabel: Boolean,
  required: Boolean, invalid: Boolean, describedBy: String,
  size: { type: String, default: "filter" },
  categorized: Boolean, departmentProjectOnly: Boolean,
  accountingAttribution: { type: String, default: "" },
  selectedLabel: { type: String, default: "" },
  error: { type: String, default: "" }, menuZIndex: { type: Number, default: 205 },
  clearable: { type: Boolean, default: true }, showManager: { type: Boolean, default: true },
});
const emit = defineEmits(["update:modelValue", "select-after-sales", "select-project-expense", "retry"]);
const picker = useTemplateRef("picker");
const departmentLevel = ref(false);
const departmentChoice = "category:department";
const afterSalesChoice = "category:after-sales";
const projectChoice = "category:project";
const categoryChoices = { department: departmentChoice, after_sales: afterSalesChoice, project: projectChoice };
const departmentUnavailable = computed(() => props.loading || Boolean(props.error));
let switchingLevel = false;
const selected = computed(() => {
  const department = props.departments.find(row => row.id === props.modelValue);
  return department ? departmentSnapshot(department, props.departments, props.employees) : props.selectedDepartment;
});
const departmentOptions = computed(() => props.departments.filter(department => department.expenseEnabled !== false).map(department => {
  const snapshot = departmentSnapshot(department, props.departments, props.employees);
  return { value: department.id, label: props.departmentProjectOnly || !props.showManager ? snapshot.name : accountingDepartmentLabel(snapshot), description: department.path,
    searchText: [department.id, department.path, department.pinyin, department.pinyinInitials, snapshot.managerName].filter(Boolean).join(" "), department };
}));
const afterSales = computed(() => {
  const matches = departmentOptions.value.filter(option => option.department.name === "售后部");
  return matches.length === 1 ? matches[0] : null;
});
const options = computed(() => {
  if (!props.categorized) {
    const clear = props.clearable ? [{ value: "", label: "不选择部门" }] : [];
    return [...clear, ...departmentOptions.value];
  }
  if (departmentLevel.value) return departmentOptions.value.filter(option => props.departmentProjectOnly || option.department.name !== "售后部");
  return [
    { value: departmentChoice, label: "部门费用", disabled: departmentUnavailable.value },
    ...(!props.departmentProjectOnly && afterSales.value ? [{ value: afterSalesChoice, label: "售后费用", disabled: departmentUnavailable.value }] : []),
    { value: projectChoice, label: "项目费用" },
  ];
});
const selectionValue = computed(() => props.categorized && !departmentLevel.value
  ? categoryChoices[props.departmentProjectOnly && props.accountingAttribution === "after_sales" ? "department" : props.accountingAttribution] || "" : props.modelValue);
const selectionLabel = computed(() => props.selectedLabel
  || (props.showManager ? accountingDepartmentLabel(selected.value) : selected.value?.name || ""));

const placeholderLabel = computed(() => props.placeholder || (props.categorized
  ? props.departmentProjectOnly ? "请选择费用归属" : "请选择核算部门"
  : props.loading ? "部门加载中…" : "请选择部门"));

async function showDepartments(show) {
  switchingLevel = true;
  try {
    await nextTick();
    await picker.value?.closeMenu({ restoreFocus: true });
    departmentLevel.value = show;
    await picker.value?.openMenu();
  } finally {
    switchingLevel = false;
  }
}
watch(() => picker.value?.open, open => {
  if (!open && !switchingLevel) departmentLevel.value = false;
});
function search({ q }) {
  return { items: options.value.filter(option => matchesDirectorySearchKeyword(q, {
    names: [option.department?.name, option.department?.path, option.label], ids: [option.value],
    pinyin: [option.department?.pinyin], pinyinInitials: [option.department?.pinyinInitials],
  })), hasMore: false };
}
function select(id) {
  if (props.disabled) return;
  if (props.categorized && id === projectChoice) {
    emit("select-project-expense");
    return;
  }
  if (departmentUnavailable.value) return;
  if (props.categorized && id === departmentChoice) {
    void showDepartments(true);
    return;
  }
  if (props.categorized && !props.departmentProjectOnly && id === afterSalesChoice) {
    if (afterSales.value) emit("select-after-sales", afterSales.value.value);
    return;
  }
  if (id && !departmentOptions.value.some(row => row.value === id)) return;
  emit("update:modelValue", id);
}
</script>

<template>
  <div class="expense-department-picker min-w-0">
    <PlatformTableFilterMenu ref="picker" :model-value="selectionValue" :selected-label="selectionLabel"
      :options="options" :fetch-options="search" :fetch-key="departmentLevel ? 'departments' : ''" :aria-label="label" :disabled="disabled || ((!categorized || departmentLevel) && departmentUnavailable)"
      :placeholder="placeholderLabel" :required="required" :invalid="invalid" :aria-describedby="describedBy" :data-expense-picker-label="wrapLabel ? selectionLabel || placeholderLabel : undefined"
      :search-placeholder="categorized && !departmentLevel ? (departmentProjectOnly || !afterSales ? '选择部门费用或项目费用' : '选择部门费用、售后费用或项目费用') : '搜索部门、ID、拼音或承担人'"
      mode="search" :size="size" searchable commit-on-select :clearable="false" menu-width="360" :menu-z-index="menuZIndex"
      @update:model-value="select">
      <template v-if="categorized" #option="{ option }">
        <span class="wrap-anywhere">{{ option.label }}<small v-if="option.description" class="block">{{ option.description }}</small></span>
        <ChevronRight v-if="option.value === departmentChoice" class="size-4 text-slate-400" aria-hidden="true" />
      </template>
      <template v-if="departmentLevel" #footer>
        <button type="button" class="inline-flex items-center gap-1 rounded px-2 py-1 text-blue-700 hover:bg-blue-50" @click.stop="showDepartments(false)">
          <ArrowLeft class="size-3.5" aria-hidden="true" />返回分类
        </button>
      </template>
    </PlatformTableFilterMenu>
    <p v-if="error" role="alert" class="mt-1 text-xs text-rose-600">{{ error }} <button type="button" class="underline" :disabled="disabled" @click="emit('retry')">重试</button></p>
  </div>
</template>

<style scoped>
.expense-department-picker :deep(.platform-picker-trigger) { padding-block: 5px; }
</style>
