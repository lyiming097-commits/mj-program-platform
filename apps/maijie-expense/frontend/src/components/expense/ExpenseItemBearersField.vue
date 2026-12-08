<script setup>
import { computed, onBeforeUnmount, ref, useId, watch } from "vue";
import PlatformPickerFrame from "@platform-ui/PlatformPickerFrame.vue";
import ExpenseApprovalFieldDialog from "./ExpenseApprovalFieldDialog.vue";
import ExpenseItemBearersEditor from "./ExpenseItemBearersEditor.vue";
import ExpenseBearersSummary from "./ExpenseBearersSummary.vue";
import { accountingBearerLabels, defaultSingleExpenseBearer, expenseBearerAllocationError, expenseBearerSelectionError, hasExpenseBearers, hasExpenseOwnership, isDepartmentExpense, selectedAccountingDepartments } from "@/utils/accountingDepartment";

const item = defineModel({ type: Object, required: true });
const props = defineProps({
  departments: { type: Array, default: () => [] },
  employees: { type: Array, default: () => [] },
  label: { type: String, default: "费用承担人" },
  disabled: Boolean,
  readonly: Boolean,
  boxed: Boolean,
  selectDepartmentFirst: Boolean,
  hideAmounts: Boolean,
  hideSummary: Boolean,
  defaultBearer: Object,
  required: Boolean,
  showRequiredErrors: Boolean,
  loading: Boolean,
  error: { type: String, default: "" },
});
const emit = defineEmits(["retry", "open-change"]);
const editable = computed(() => !props.readonly && isDepartmentExpense(item.value));
const display = computed(() => accountingBearerLabels(item.value, props.employees, !props.selectDepartmentFirst, props.hideAmounts).join("、"));
const hintId = useId();
const missing = computed(() => props.showRequiredErrors && !props.readonly && hasExpenseOwnership(item.value)
  && (item.value.expenseAttribution !== "project" || item.value.projectId) && !hasExpenseBearers(item.value));
const draft = ref(null);
const allocationError = computed(() => draft.value ? (props.hideAmounts ? expenseBearerSelectionError : expenseBearerAllocationError)(draft.value) : "");
const rosterSignature = people => JSON.stringify(props.hideAmounts ? people.map(person => person.id) : people);
const selectionSignature = row => JSON.stringify({
  departments: selectedAccountingDepartments(row, props.employees).map(team => team.id),
  people: rosterSignature(row.accountingDepartment?.bearers || []),
});
const initial = computed(() => selectionSignature(item.value));
const dirty = computed(() => Boolean(draft.value) && selectionSignature(draft.value) !== initial.value);
watch(() => Boolean(draft.value), value => emit("open-change", value), { flush: "sync" });
onBeforeUnmount(() => { if (draft.value) emit("open-change", false); });

function open() {
  if (!editable.value || props.disabled) return;
  draft.value = { ...item.value, accountingDepartment: {
    ...item.value.accountingDepartment, departments: item.value.accountingDepartment?.departments?.map(team => ({ ...team })), bearers: (item.value.accountingDepartment?.bearers || []).map(person => ({ ...person })),
  } };
  if (props.hideAmounts) {
    draft.value.accountingDepartment = { departments: selectedAccountingDepartments(item.value, props.employees).map(row => ({ ...row })),
      bearers: draft.value.accountingDepartment.bearers.map(person => {
        const employee = props.employees.find(row => row.id === person.id);
        return { ...person, departmentId: employee?.departmentId || person.departmentId || item.value.accountingDepartment?.id,
          departmentName: employee?.department || person.departmentName || item.value.accountingDepartment?.name };
      }) };
  }
}
function close() {
  draft.value = null;
}
function save() {
  if (!draft.value || props.disabled || allocationError.value || !isDepartmentExpense(item.value)) return;
  if (props.hideAmounts) {
    const amounts = new Map((item.value.accountingDepartment?.bearers || []).map(person => [person.id, person.amount]));
    draft.value.accountingDepartment.bearers = draft.value.accountingDepartment.bearers.map(person => ({ ...person, amount: amounts.get(person.id) ?? null }));
    defaultSingleExpenseBearer(draft.value, [...amounts.keys()]);
  }
  item.value.expenseAttribution = draft.value.expenseAttribution;
  item.value.accountingDepartment = draft.value.accountingDepartment;
  close();
}
</script>

<template>
  <PlatformPickerFrame v-if="boxed" :as="editable ? 'button' : 'div'" :type="editable ? 'button' : undefined"
    size="form" class="expense-bearer-field-box" :chevron="editable" :disabled="disabled" :invalid="missing"
    :aria-label="editable ? label : undefined" :aria-haspopup="editable ? 'dialog' : undefined"
    :aria-invalid="missing || undefined" :aria-describedby="missing ? hintId : undefined" :title="display" @click="open">
    <ExpenseBearersSummary v-if="!hideSummary" :item="item" :employees="employees" :hide-amounts="hideAmounts" />
  </PlatformPickerFrame>
  <ExpenseBearersSummary v-else-if="!editable" :item="item" :employees="employees" :hide-amounts="hideAmounts" class="block wrap-anywhere" />
  <button v-else class="expense-editable-value" type="button" aria-haspopup="dialog" :aria-label="label"
    :aria-invalid="missing || undefined" :aria-describedby="missing ? hintId : undefined"
    :disabled="disabled" :title="display" @click="open"><ExpenseBearersSummary v-if="!hideSummary" :item="item" :employees="employees" :hide-amounts="hideAmounts" /></button>
  <small v-if="missing" :id="hintId" class="block text-xs text-rose-600" role="alert">{{ item.expenseAttribution === 'project' ? '所选工程项目未配置费用承担人' : '请选择费用承担人' }}</small>

  <ExpenseApprovalFieldDialog v-if="draft" title="费用承担人" :heading="hideAmounts ? '选择费用承担人' : undefined" :save-label="hideAmounts ? '确认选择' : undefined"
    :initial-focus-selector="hideAmounts ? '[role=dialog]' : selectDepartmentFirst ? '[data-bearer-amount]:not([disabled])' : undefined"
    :dirty="dirty" :save-disabled="disabled || Boolean(allocationError)" @cancel="close" @save="save">
    <ExpenseItemBearersEditor v-model="draft" :departments="departments" :employees="employees" :select-department-first="selectDepartmentFirst" :required="required" :hide-amounts="hideAmounts"
      :disabled="disabled" :loading="loading" :error="error" @retry="emit('retry')" />
  </ExpenseApprovalFieldDialog>
</template>

<style scoped>
.expense-bearer-field-box {
  height: auto;
  padding-block: 6px;
  padding-inline-start: 9px;
  text-align: left;
}
.expense-bearer-field-box :deep(.expense-bearers-summary) {
  white-space: normal;
  overflow-wrap: anywhere;
}
</style>
