import { selectExpenseCategory } from './expenseCategories.js';
import { selectAccountingDepartments, selectExpenseOwnership } from './accountingDepartment.js';

export const EXPENSE_BULK_FIELDS = [
  { key: 'matterGroup', label: '事项分组' },
  { key: 'category', label: '费用类型' },
  { key: 'accountingSubject', label: '财务核算科目' },
  { key: 'accountingDepartment', label: '费用归属' },
];
export const EXPENSE_SELECTION_COLUMN = { key: 'selection', label: '选择', width: 44, fixed: true };
export const expenseSelectionKey = item => String(item.stableId || item.id);

// Reuse individual field rules, preserving every receipt, amount and local File.
export function applyExpenseBulkEdit(item, field, value, defaultBearer = null, subjectDefaults = {}) {
  const next = { ...item };
  if (field === 'matterGroup') next.matterGroupId = value.matterGroupId;
  else if (field === 'category') selectExpenseCategory(next, value.category, subjectDefaults, true);
  else if (field === 'accountingSubject') {
    if (value.category) selectExpenseCategory(next, value.category, subjectDefaults, true);
    else next.accountingSubject = value.accountingSubject;
  } else if (field === 'accountingDepartment') {
    selectExpenseOwnership(next, value.expenseAttribution, defaultBearer);
    if (value.expenseAttribution === 'department' && Array.isArray(value.accountingDepartment?.departments)) {
      selectAccountingDepartments(next, value.accountingDepartment.departments, defaultBearer);
    }
  } else throw new Error('不支持的批量操作');
  return next;
}
