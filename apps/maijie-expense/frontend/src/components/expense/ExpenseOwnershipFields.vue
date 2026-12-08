<script setup>
import { computed, ref } from "vue";
import ExpenseAccountingDepartmentField from "./ExpenseAccountingDepartmentField.vue";
import ExpenseItemBearersField from "./ExpenseItemBearersField.vue";
import { expenseDepartmentAllocations } from "@/utils/accountingDepartment";

const item = defineModel({ type: Object, required: true });
const props = defineProps({ departments: Array, employees: Array, defaultBearer: Object,
  disabled: Boolean, showRequiredErrors: Boolean });
const emit = defineEmits(["open-change"]);
const ownershipOpen = ref(false);
const groups = computed(() => expenseDepartmentAllocations(item.value, props.employees));
</script>

<template>
  <div class="expense-ownership-pair">
    <div class="expense-ownership-headings">
      <div class="expense-field"><span><i class="text-rose-500" aria-hidden="true">*</i> 费用归属</span></div>
      <div class="expense-field"><span><i class="text-rose-500" aria-hidden="true">*</i> 费用承担人</span></div>
    </div>
    <div class="expense-ownership-values">
      <div class="expense-ownership-controls">
        <div class="min-w-0">
        <ExpenseAccountingDepartmentField v-model="item" select-departments select-people hide-summary stacked-departments
          :departments="departments" :employees="employees" :default-bearer="defaultBearer" size="form" required
          :show-required-errors="showRequiredErrors" :disabled="disabled" @open-change="ownershipOpen = $event" />
        </div>
        <div class="min-w-0">
        <ExpenseItemBearersField v-model="item" select-department-first boxed hide-summary
          :default-bearer="defaultBearer" :departments="departments" :employees="employees" required
          :show-required-errors="showRequiredErrors" :disabled="disabled" @open-change="emit('open-change', $event)" />
        </div>
      </div>
      <div class="expense-ownership-rows">
        <div v-for="group in groups" :key="group.id" class="expense-ownership-row" :data-department-id="group.id">
          <div class="expense-ownership-department" :class="{ invisible: ownershipOpen }">{{ group.name }}</div>
          <div class="expense-ownership-people">
            <div v-for="(person, index) in group.bearers" :key="index">{{ person }}</div>
            <span v-if="!group.bearers.length" class="text-slate-500">未选择</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.expense-ownership-pair {
  --ownership-column-gap: 12px;
  --ownership-value-padding: 6px;
  grid-column: 1 / -1;
  min-width: 0;
}
.expense-ownership-headings, .expense-ownership-controls, .expense-ownership-row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: var(--ownership-column-gap);
}
.expense-ownership-headings { margin-bottom: var(--ownership-value-padding); }
.expense-ownership-values { position: relative; min-height: 40px; }
.expense-ownership-controls { position: absolute; inset: 0; }
.expense-ownership-controls :deep(.expense-accounting-department),
.expense-ownership-controls :deep(.expense-department-selection),
.expense-ownership-controls :deep(.platform-picker-control) { height: 100%; }
.expense-ownership-rows { position: relative; pointer-events: none; }
.expense-ownership-row > div {
  min-width: 0;
  padding: var(--ownership-value-padding) 34px var(--ownership-value-padding) 10px;
  font-size: 13px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}
.expense-ownership-row + .expense-ownership-row > div { border-top: 1px solid var(--color-slate-200); }
</style>
