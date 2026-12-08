<script setup>
import { computed, useId } from "vue";
import ExpenseDepartmentBearerRows from "./ExpenseDepartmentBearerRows.vue";
import PlatformTableFilterMenu from "@platform-ui/PlatformTableFilterMenu.vue";
import { defaultSingleExpenseBearer, expenseBearerAllocationError, expenseBearerSelectionError, expenseAmountCents, expenseBearerLabel, isDepartmentExpense, selectedAccountingDepartments } from "@/utils/accountingDepartment";
import { formatCurrency, sumBy } from "@/utils/formatters";

const item = defineModel({ type: Object, required: true });
const props = defineProps({
  departments: { type: Array, default: () => [] },
  employees: { type: Array, default: () => [] },
  disabled: Boolean,
  required: Boolean,
  selectDepartmentFirst: Boolean,
  showRequiredErrors: Boolean,
  hideAmounts: Boolean,
  loading: Boolean,
  error: { type: String, default: "" },
});
const emit = defineEmits(["retry"]);
const people = computed(() => item.value.accountingDepartment?.bearers || []);
const employeeById = computed(() => new Map(props.employees.map(person => [person.id, person])));
const unavailableDepartments = computed(() => new Set(props.departments.filter(department => department.expenseEnabled === false).map(department => department.id)));
const errorId = useId();
const ids = computed(() => people.value.map(person => person.id));
const allocationError = computed(() => (props.hideAmounts ? expenseBearerSelectionError : expenseBearerAllocationError)(item.value));
const selectedDepartments = computed(() => selectedAccountingDepartments(item.value, props.employees));
const limitedToSelection = computed(() => props.selectDepartmentFirst || Array.isArray(item.value.accountingDepartment?.departments));
const pickerDepartments = computed(() => {
  if (!limitedToSelection.value) return props.departments;
  const selected = new Set(selectedDepartments.value.map(row => row.id));
  return props.departments.filter(row => selected.has(row.id) && row.expenseEnabled !== false);
});
const pickerDisabled = computed(() => props.disabled || props.loading || Boolean(props.error)
  || !props.selectDepartmentFirst && limitedToSelection.value && !pickerDepartments.value.length);
const options = computed(() => [
  ...props.employees.map(person => {
    const unavailable = !person.departmentId || !person.department || unavailableDepartments.value.has(person.departmentId)
      || limitedToSelection.value && !pickerDepartments.value.some(row => row.id === person.departmentId);
    return { value: person.id, label: expenseBearerLabel(person, { department: person.department || "未分配部门" }),
      description: unavailable ? "所属部门不可用于报销" : person.id, disabled: unavailable && !ids.value.includes(person.id),
      pinyin: person.pinyin, pinyinInitials: person.pinyinInitials, searchText: person.department };
  }),
  ...people.value.filter(person => !employeeById.value.has(person.id))
    .map(person => ({ value: person.id, label: expenseBearerLabel(person), description: "当前目录中已无此人员" })),
]);
const total = computed(() => sumBy(people.value, person => expenseAmountCents(person.amount) || 0) / 100);

function select(ids) {
  if (!isDepartmentExpense(item.value) || pickerDisabled.value) return;
  const existingIds = new Set(people.value.map(person => person.id));
  const retained = people.value.filter(person => ids.includes(person.id));
  const added = ids.filter(id => !existingIds.has(id)).map(id => employeeById.value.get(id)).filter(Boolean)
    .map(employee => ({ id: employee.id, name: employee.name, departmentId: employee.departmentId,
      departmentName: employee.department, amount: null }));
  updateRoster([...retained, ...added]);
}

function updateRoster(bearers) {
  const previousIds = people.value.map(person => person.id);
  item.value.expenseAttribution = "department";
  const accounting = item.value.accountingDepartment;
  item.value.accountingDepartment = accounting?.id || Array.isArray(accounting?.departments) || bearers.length
    ? { ...accounting, bearers } : null;
  defaultSingleExpenseBearer(item.value, previousIds);
}
</script>

<template>
  <div v-if="isDepartmentExpense(item)" class="space-y-3">
    <p v-if="!hideAmounts" class="hidden items-center justify-between gap-3 rounded-lg bg-slate-50 px-3 py-2 text-sm md:flex" aria-label="本条报销金额">
      <span class="text-slate-600">报销金额</span><strong class="tabular-nums text-slate-900">{{ formatCurrency(item.amount || 0) }}</strong>
    </p>
    <PlatformTableFilterMenu v-if="!selectDepartmentFirst" :model-value="ids" :options="options" aria-label="选择费用承担人"
      :required="required" :invalid="showRequiredErrors && !people.length"
      multiple searchable commit-on-select size="filter" menu-width="320" :menu-z-index="205"
      :disabled="pickerDisabled" placeholder="跨部门选择承担人" search-placeholder="搜索姓名、部门、ID 或拼音"
      empty-text="当前部门暂无可选人员" clear-button-label="清除费用承担人" @update:model-value="select" />
    <p v-if="loading" role="status" class="text-xs text-slate-500">人员目录加载中…</p>
    <p v-else-if="error" role="alert" class="text-xs text-rose-600">{{ error }} <button type="button" class="underline" @click="emit('retry')">重试</button></p>
    <ExpenseDepartmentBearerRows v-if="selectDepartmentFirst" v-model="item" :departments="departments" :employees="employees"
      :hide-amounts="hideAmounts" :disabled="disabled" :picker-disabled="pickerDisabled" :invalid="Boolean(allocationError)" :error-id="errorId" />
    <template v-if="!hideAmounts">
      <div v-if="!selectDepartmentFirst && people.length" class="grid gap-2">
        <div class="grid grid-cols-2 gap-2 text-xs font-medium text-slate-600"><span>费用承担人</span><span>承担金额（元）</span></div>
        <div v-for="person in people" :key="person.id" class="grid grid-cols-2 items-center gap-2">
          <span class="wrap-anywhere text-sm">{{ expenseBearerLabel(person, employeeById.get(person.id)) }}</span>
          <input v-model.number="person.amount" class="expense-input" type="number" inputmode="decimal" min="0" max="9999999999.99" step="0.01"
            :aria-label="person.name + '的承担金额'" :disabled="disabled" placeholder="承担金额（元）"
            :aria-invalid="Boolean(allocationError) || undefined" :aria-describedby="allocationError ? errorId : undefined" />
        </div>
      </div>
      <p v-if="people.length" class="text-right text-xs text-slate-600">承担金额合计 {{ formatCurrency(total) }}</p>
    </template>
    <p v-if="allocationError" :id="errorId" role="alert" class="text-xs text-rose-600">{{ allocationError }}</p>
  </div>
  <p v-else class="text-sm text-slate-500">请先将费用归属设为部门费用。</p>
</template>
