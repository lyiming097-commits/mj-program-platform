<script setup>
import { computed, inject, ref, watch } from 'vue';
import ExpenseApprovalFieldDialog from './ExpenseApprovalFieldDialog.vue';
import ExpenseCategoryPicker from './ExpenseCategoryPicker.vue';
import ExpenseAccountingSubjectField from './ExpenseAccountingSubjectField.vue';
import ExpenseAccountingDepartmentField from './ExpenseAccountingDepartmentField.vue';
import ExpenseMatterGroupSelect from './ExpenseMatterGroupSelect.vue';
import ExpenseMatterGroupDialog from './ExpenseMatterGroupDialog.vue';
import { createExpenseMatterGroup } from '@/utils/expenseMatterGroups';
import { hasExpenseOwnership } from '@/utils/accountingDepartment';
import { EXPENSE_BULK_FIELDS } from '@/utils/expenseBulkEdit';

const props = defineProps({ field: String, count: Number, categories: Array, subjects: Array, departments: Array, employees: Array,
  approval: Boolean, busy: Boolean, locked: Boolean, saveDisabled: Boolean, error: String, progress: Object,
  directoryLoading: Boolean, directoryError: String, groups: { type: Array, default: () => [] }, allowGroupCreate: { type: Boolean, default: true } });
const emit = defineEmits(['apply', 'cancel', 'dirty-change', 'retry-directory']);
const draft = ref({ matterGroupId: null, newMatterGroup: null, category: '', accountingSubject: '', expenseAttribution: '', accountingDepartment: null, projectId: '', projectName: '', projectBearers: [] });
const subjectDefaults = inject('expense-classification-defaults', ref({}));
const creatingGroup = ref(false);
const groups = computed(() => [...props.groups, ...(draft.value.newMatterGroup ? [draft.value.newMatterGroup] : [])]);
function createGroup(name) {
  const group = createExpenseMatterGroup(name, groups.value);
  if (!group) return;
  draft.value.newMatterGroup = group; draft.value.matterGroupId = group.id; creatingGroup.value = false;
}
const label = computed(() => EXPENSE_BULK_FIELDS.find(field => field.key === props.field)?.label || '');
const dirty = computed(() => Boolean(creatingGroup.value || draft.value.matterGroupId !== null || draft.value.category || draft.value.accountingSubject || draft.value.expenseAttribution));
const valid = computed(() => props.count > 0 && (props.field === 'matterGroup'
  ? draft.value.matterGroupId === '' || groups.value.some(group => group.id === draft.value.matterGroupId)
  : props.field === 'category' ? props.categories?.includes(draft.value.category)
  : props.field === 'accountingSubject' ? props.categories?.includes(draft.value.category) || props.subjects?.some(option => option.value === draft.value.accountingSubject)
    : hasExpenseOwnership(draft.value)));
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
</script>
<template>
  <ExpenseApprovalFieldDialog :title="label" :heading="`批量设置${label}`" :dirty="dirty || locked" :busy="busy" :suspended="creatingGroup"
    :save-disabled="!valid || saveDisabled" :error="error" hide-dirty-prompt
    :save-label="approval ? '确认并保存' : '应用到所选费用'" :cancel-label="locked ? '放弃未保存部分' : ''" @cancel="emit('cancel')" @save="emit('apply', draft)">
    <p class="mb-4 text-sm text-slate-600">将统一设置勾选的 <strong class="text-blue-700">{{ count }}</strong> 条费用（含跨页勾选）。</p>
    <div class="expense-field"><span>{{ label }} <i v-if="field !== 'matterGroup'">*</i></span>
      <ExpenseMatterGroupSelect v-if="field === 'matterGroup'" v-model="draft.matterGroupId" :groups="groups" aria-label="批量事项分组" :allow-create="allowGroupCreate && !draft.newMatterGroup" :disabled="busy || locked" @create="creatingGroup = true" />
      <ExpenseCategoryPicker v-else-if="field === 'category'" v-model="draft.category" :options="categories" aria-label="批量费用类型" :disabled="busy || locked" wrap-label />
      <ExpenseAccountingSubjectField v-else-if="field === 'accountingSubject'" :model-value="draft.accountingSubject" :category="draft.category" @update:model-value="draft.accountingSubject = $event; draft.category = ''" @select-category="draft.category = $event; draft.accountingSubject = subjectDefaults[$event] || ''" :options="subjects || []" label="批量财务核算科目" :disabled="busy || locked" :clearable="false" wrap-label />
      <template v-else>
        <ExpenseAccountingDepartmentField v-model="draft" select-departments :departments="departments" :employees="employees" label="批量费用归属" required :disabled="busy || locked" />
      </template>
    </div>
    <p v-if="progress" class="mt-3 text-xs text-blue-700" role="status">正在保存 {{ progress.done }} / {{ progress.total }} 条费用…</p>
    <p v-if="approval" class="mt-3 text-xs text-slate-500">确认后逐条保存，修改的费用需重新核对。保存中断时可重试；放弃仅影响尚未保存的部分。</p>
    <p v-else class="mt-3 text-xs text-slate-500">应用后请保存草稿或提交申报。</p>
  </ExpenseApprovalFieldDialog>
  <ExpenseMatterGroupDialog v-if="creatingGroup" :groups="groups" create-hint="创建后选定该分组，确认批量设置时仅应用到勾选的费用。"
    @close="creatingGroup = false" @confirm="createGroup" />
</template>
