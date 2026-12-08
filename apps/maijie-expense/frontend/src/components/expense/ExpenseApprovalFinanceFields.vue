<script setup>
import { selectExpenseCategory } from "@/utils/expenseCategories";
import ExpenseAccountingSubjectField from "./ExpenseAccountingSubjectField.vue";
import ExpenseAccountingDepartmentField from "./ExpenseAccountingDepartmentField.vue";
import ExpenseItemBearersField from "./ExpenseItemBearersField.vue";
import ExpenseBearersSummary from "./ExpenseBearersSummary.vue";
import { isDepartmentExpense } from "@/utils/accountingDepartment";
import ExpenseApplicationAmountInput from "./ExpenseApplicationAmountInput.vue";
import { EXPENSE_FINANCE_COLUMNS, EXPENSE_APPROVAL_MONEY_FIELDS, approvalAmountFor,
  canEditExpenseFinanceAmount, expenseAccountingSubject, expenseFinanceAmountLabel } from "@/utils/expenseItemTable";

const item = defineModel({ type: Object, required: true });
const props = defineProps({ departments: Array, employees: Array, directoryLoading: Boolean, directoryError: String, subjectOptions: Array, subjectDefaults: Object, readonly: Boolean, editable: Boolean });
const emit = defineEmits(["retry", "edit-field"]);
const moneyColumns = EXPENSE_FINANCE_COLUMNS.filter(column => column.money);
function canEditAmount(column) {
  return !column.readonly && canEditExpenseFinanceAmount(item.value, column.key);
}
function amountField(column) {
  return item.value.requiresInvoice === false ? { ...column, key: "amount" } : column;
}
function amountValue(column) {
  return column.key === "amount" ? item.value.amount : approvalAmountFor(item.value, EXPENSE_APPROVAL_MONEY_FIELDS[column.key]);
}
function changeAmount(column, event) {
  if (props.readonly || !canEditAmount(column)) return;
  const amount = event.target.value === "" ? "" : event.target.valueAsNumber;
  if (column.key === "amount" || item.value.requiresInvoice === false) {
    item.value.amount = amount;
    return;
  }
  item.value.approvalAmounts ||= {};
  item.value.approvalAmounts[EXPENSE_APPROVAL_MONEY_FIELDS[column.key]] = amount;
}
</script>

<template>
  <template v-if="readonly && editable">
    <div class="expense-field"><span>财务核算科目</span><button type="button" class="expense-editable-value" aria-label="修改财务核算科目" aria-haspopup="dialog" @click="emit('edit-field', { key: 'accountingSubject', label: '财务核算科目' })">{{ expenseAccountingSubject(item, subjectDefaults) || '未填写' }}</button></div>
    <div v-for="column in moneyColumns" :key="column.key" class="expense-field"><span><i v-if="column.required" class="text-rose-500" aria-hidden="true">*</i> {{ column.label }}（元）</span>
      <button v-if="canEditAmount(column)" type="button" class="expense-editable-value" :aria-label="`修改${column.label}`" aria-haspopup="dialog" @click="emit('edit-field', amountField(column))">{{ expenseFinanceAmountLabel(item, column.key) }}</button>
      <output v-else :aria-label="column.label">{{ expenseFinanceAmountLabel(item, column.key) }}</output>
    </div>
    <div class="expense-field"><span><i class="text-rose-500" aria-hidden="true">*</i> 费用归属</span><button type="button" class="expense-editable-value" aria-label="修改费用归属" aria-haspopup="dialog" @click="emit('edit-field', { key: 'accountingDepartment', label: '费用归属' })"><ExpenseAccountingDepartmentField :model-value="item" readonly /></button></div>
    <div class="expense-field"><span><i class="text-rose-500" aria-hidden="true">*</i> 费用承担人</span>
      <button v-if="isDepartmentExpense(item)" type="button" class="expense-editable-value" aria-label="修改费用承担人" aria-haspopup="dialog"
        @click="emit('edit-field', { key: 'accountingBearers', label: '费用承担人' })"><ExpenseBearersSummary :item="item" :employees="employees" /></button>
      <ExpenseBearersSummary v-else :item="item" :employees="employees" />
    </div>

  </template>
  <template v-else>
  <div class="expense-field"><span>财务核算科目</span>
    <input v-if="readonly" class="expense-input" :value="expenseAccountingSubject(item, subjectDefaults)" readonly />
    <ExpenseAccountingSubjectField v-else :model-value="expenseAccountingSubject(item, subjectDefaults)" :category="item.category" :options="subjectOptions"
      label="财务核算科目" :clearable="Boolean(item.accountingSubject)" @select-category="selectExpenseCategory(item, $event, subjectDefaults, true)" @update:model-value="item.accountingSubject = $event" />
  </div>
  <div v-for="column in moneyColumns" :key="column.key" class="expense-field"><span><i v-if="column.required" class="text-rose-500" aria-hidden="true">*</i> {{ column.label }}（元）</span>
    <output v-if="readonly || !canEditAmount(column)" class="expense-input" :aria-label="column.label">{{ expenseFinanceAmountLabel(item, column.key) }}</output>
    <ExpenseApplicationAmountInput v-else-if="column.key === 'originalInvoiceAmount'" v-model="item" :field="column.key" :label="column.label" />
    <input v-else class="expense-input" type="number" inputmode="decimal" min="0" step="0.01" :aria-label="column.label"
      :value="amountValue(column)" @input="changeAmount(column, $event)" />
  </div>
  <div class="expense-field"><span><i class="text-rose-500" aria-hidden="true">*</i> 费用归属</span>
    <ExpenseAccountingDepartmentField v-model="item" :readonly="readonly" required />
  </div>

  <div class="expense-field"><span><i class="text-rose-500" aria-hidden="true">*</i> 费用承担人</span>
    <ExpenseItemBearersField v-model="item" :departments="departments" :employees="employees" :readonly="readonly" required :loading="directoryLoading" :error="directoryError" @retry="emit('retry')" />
  </div>
  </template>
</template>
