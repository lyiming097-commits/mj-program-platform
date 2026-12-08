<script setup>
import { computed, onBeforeUnmount, ref, useId, watch } from "vue";
import { expenseOwnershipLabel, expenseOwnershipValue, selectedAccountingDepartments } from "@/utils/accountingDepartment";
import ExpenseAccountingDepartmentField from "./ExpenseAccountingDepartmentField.vue";
import ExpenseApprovalFieldDialog from "./ExpenseApprovalFieldDialog.vue";
import ExpenseItemBearersField from "./ExpenseItemBearersField.vue";

const item = defineModel({ type: Object, required: true });
const props = defineProps({
  label: { type: String, default: "费用归属" }, disabled: Boolean, required: Boolean, showRequiredErrors: Boolean, hideSummary: Boolean,
  departments: { type: Array, default: () => [] }, employees: { type: Array, default: () => [] }, defaultBearer: Object,
});
const emit = defineEmits(["dirty-change"]);
const draft = ref(null);
const bearerDialogOpen = ref(false);
const hintId = useId();
const display = computed(() => expenseOwnershipLabel(item.value, props.employees) || "未填写");
const missing = computed(() => {
  if (!props.showRequiredErrors || !props.required) return "";
  const value = expenseOwnershipValue(item.value);
  if (!value) return "请选择费用归属";
  if (value === "department" && !selectedAccountingDepartments(item.value, props.employees).length) return "请选择归属部门";
  return "";
});

function ownershipFields({ expenseAttribution, accountingDepartment, projectId, projectName, projectBearers }) {
  return { expenseAttribution, accountingDepartment, projectId, projectName, projectBearers };
}

const dirty = computed(() => draft.value !== null
  && JSON.stringify(ownershipFields(draft.value)) !== JSON.stringify(ownershipFields(item.value)));
watch(dirty, value => emit("dirty-change", value), { flush: "sync" });
onBeforeUnmount(() => {
  if (dirty.value) emit("dirty-change", false);
});

function open() {
  draft.value = { ...JSON.parse(JSON.stringify(ownershipFields(item.value))), amount: item.value.amount };
}

function save() {
  if (!draft.value || props.disabled) return;
  Object.assign(item.value, ownershipFields(draft.value));
  draft.value = null;
}
</script>

<template>
  <button class="expense-editable-value" type="button" aria-haspopup="dialog" :aria-label="label"
    :title="display" :disabled="disabled" :aria-invalid="Boolean(missing) || undefined"
    :aria-describedby="missing ? hintId : undefined" @click="open"><template v-if="!hideSummary">{{ display }}</template></button>
  <small v-if="missing" :id="hintId" class="block text-xs text-rose-600" role="alert">{{ missing }}</small>

  <ExpenseApprovalFieldDialog v-if="draft" title="费用归属" :dirty="dirty" :save-disabled="disabled" :suspended="bearerDialogOpen"
    @cancel="draft = null" @save="save">
    <div class="expense-field">
      <span><i v-if="required" class="text-rose-500" aria-hidden="true">*</i> 费用归属</span>
      <ExpenseAccountingDepartmentField v-model="draft" select-departments select-people :departments="departments"
        :employees="employees" :required="required"
        :show-required-errors="showRequiredErrors" :disabled="disabled" />
    </div>
    <div v-if="expenseOwnershipValue(draft) === 'department'" class="expense-field mt-4">
      <span><i v-if="required" class="text-rose-500" aria-hidden="true">*</i> 费用承担人</span>
      <ExpenseItemBearersField v-model="draft" boxed hide-amounts select-department-first :departments="departments" :employees="employees"
        :disabled="disabled || !selectedAccountingDepartments(draft, employees).length" :required="required" :show-required-errors="showRequiredErrors"
        @open-change="bearerDialogOpen = $event" />
    </div>
  </ExpenseApprovalFieldDialog>
</template>
