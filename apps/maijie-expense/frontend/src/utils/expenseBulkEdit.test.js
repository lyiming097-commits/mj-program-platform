import assert from 'node:assert/strict';
import { test } from 'node:test';
import { applyExpenseBulkEdit } from './expenseBulkEdit.js';

const source = () => ({ id: 'line', category: '住宿费', amount: 100, invoiceAmount: 100, deductibleTax: 6,
  expenseAttribution: 'department', accountingDepartment: { id: 'old', bearers: [{ id: 'person', name: '承担人' }] },
  receiptFiles: [{ file: new File(['original'], 'invoice.pdf') }], approvalAmounts: { deductibleTax: 5 } });

test('bulk grouping and ungrouping preserve the expense content and attachments', () => {
  const item = { ...source(), matterGroupId: 'old' };
  const grouped = applyExpenseBulkEdit(item, 'matterGroup', { matterGroupId: 'new' });
  assert.equal(grouped.matterGroupId, 'new');
  const ungrouped = applyExpenseBulkEdit(grouped, 'matterGroup', { matterGroupId: '' });
  assert.equal(ungrouped.matterGroupId, '');
  for (const key of ['amount', 'invoiceAmount', 'category', 'approvalAmounts', 'receiptFiles']) assert.equal(ungrouped[key], item[key]);
  assert.equal(item.matterGroupId, 'old');
});

test('bulk category and subject edits preserve invoice amounts, calculation context and File identity', () => {
  const item = source(), before = JSON.stringify(item);
  const category = applyExpenseBulkEdit(item, 'category', { category: '办公费' });
  assert.equal(category.category, '办公费');
  assert.equal(category.calculationCategory, '住宿费');
  const subject = applyExpenseBulkEdit(category, 'accountingSubject', { accountingSubject: '管理费用/办公费' });
  assert.equal(subject.accountingSubject, '管理费用/办公费');
  for (const key of ['amount', 'invoiceAmount', 'deductibleTax', 'approvalAmounts', 'receiptFiles']) assert.equal(subject[key], item[key]);
  assert.equal(JSON.stringify(item), before);
});

test('bulk ownership changes only the type and clears incompatible associations', () => {
  const item = source();
  const project = applyExpenseBulkEdit(item, 'accountingDepartment', { expenseAttribution: 'project' });
  assert.equal(project.expenseAttribution, 'project');
  assert.equal(project.projectId, '');
  assert.equal(project.accountingDepartment, null);
  assert.deepEqual(project.projectBearers, []);
  const department = applyExpenseBulkEdit({ ...project, projectId: 'p1', projectName: '工程项目', projectBearers: [{ id: 'one' }] },
    'accountingDepartment', { expenseAttribution: 'department' });
  assert.equal(department.expenseAttribution, 'department');
  assert.equal(department.projectId, '');
  assert.equal(department.accountingDepartment, null);
  for (const key of ['amount', 'invoiceAmount', 'deductibleTax', 'approvalAmounts', 'receiptFiles']) assert.equal(department[key], item[key]);
  assert.equal(item.expenseAttribution, 'department');
});

test('bulk same-type selection preserves independently selected bearers, allocations and projects per line', () => {
  for (const amount of [30, 70]) {
    const item = source();
    item.accountingDepartment.bearers[0].amount = amount;
    assert.deepEqual(applyExpenseBulkEdit(item, 'accountingDepartment', { expenseAttribution: 'department' }), item);
    const project = { ...item, expenseAttribution: 'project', accountingDepartment: null, projectId: 'project-' + amount,
      projectName: '工程项目', projectBearers: [{ id: 'one', name: '甲' }] };
    assert.deepEqual(applyExpenseBulkEdit(project, 'accountingDepartment', { expenseAttribution: 'project' }), project);
  }
});
