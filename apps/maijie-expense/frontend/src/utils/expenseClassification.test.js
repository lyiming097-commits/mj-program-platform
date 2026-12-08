import test from 'node:test';
import assert from 'node:assert/strict';
import { expenseClassificationTree, classificationSaveField } from './expenseClassification.js';
import { selectExpenseCategory } from './expenseCategories.js';
import { applyExpenseBulkEdit } from './expenseBulkEdit.js';
const subjects = [{ value: '跨区交通', label: '跨区交通', category: '差旅费' }, { value: '无费用科目', label: '无费用科目', category: '其他' }, { value: '停用', label: '停用', disabled: true }];
const categories = ['火车', '飞机', '跨区交通', '未关联', '关联已停用'];
const defaults = { 火车: '跨区交通', 飞机: '跨区交通', 跨区交通: '跨区交通', 关联已停用: '停用' };
test('shared hierarchy retains same-name headings and only selects expense types, including unlinked types', () => {
  const tree = expenseClassificationTree(categories, subjects, defaults);
  assert.deepEqual(tree.groups.map(row => row.label), ['差旅费', '未关联科目']);
  assert.deepEqual(tree.groups[0].subgroups.map(row => row.label), ['跨区交通']);
  assert.deepEqual(tree.options.filter(row => row.subject).map(row => row.category), ['火车', '飞机', '跨区交通']);
  assert.equal(tree.options.length, 5);
  assert.ok(tree.options.every(row => row.kind === 'category'));
  assert.equal(tree.options[0].searchText, '差旅费 跨区交通 火车');
  assert.deepEqual(tree.options.filter(row => !row.subject).map(row => row.category), ['未关联', '关联已停用']);
});
test('leaf selection and bulk edits preserve amounts, invoice data and calculation category', () => {
  const item = { category: '火车', accountingSubject: '手动科目', amount: 10, deductibleTax: 2, invoiceTaxMeta: { preserved: true } };
  const old = structuredClone(item);
  selectExpenseCategory(item, '火车', defaults, true);
  assert.equal(item.accountingSubject, '跨区交通');
  assert.equal(classificationSaveField('category', item, old), 'accountingSubject');
  const next = applyExpenseBulkEdit(item, 'accountingSubject', { category: '飞机', accountingSubject: '跨区交通' }, null, defaults);
  assert.equal(next.category, '飞机'); assert.equal(next.calculationCategory, '火车');
  assert.equal(next.accountingSubject, '跨区交通');
  assert.equal(next.amount, 10); assert.equal(next.deductibleTax, 2); assert.equal(next.invoiceTaxMeta, item.invoiceTaxMeta);
  assert.equal(classificationSaveField('accountingSubject', next, item), 'category');
  assert.equal(classificationSaveField('accountingSubject', item, item), 'accountingSubject');
});

test('server-provided phone leaf appears in both entry trees and selects the corresponding subject', () => {
  const tree = expenseClassificationTree(['电话费', '飞机'], [
    { value: '差旅费-电话费', label: '差旅费-电话费', category: '差旅费' },
    { value: '差旅费-跨区交通费', label: '差旅费-跨区交通费', category: '差旅费' },
  ], { 电话费: '差旅费-电话费', 飞机: '差旅费-跨区交通费' });
  const option = tree.options.find(row => row.category === '电话费');
  assert.equal(option.subject, '差旅费-电话费');
  const item = { category: '飞机', accountingSubject: '手工科目', amount: 35, deductibleTax: 2 };
  selectExpenseCategory(item, option.category, { 电话费: option.subject }, true);
  assert.deepEqual(item, { category: '电话费', calculationCategory: '飞机', accountingSubject: '差旅费-电话费', amount: 35, deductibleTax: 2 });
});
