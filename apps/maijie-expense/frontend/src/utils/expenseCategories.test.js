import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import { CATALOG_CATEGORY_DEFINITIONS, effectiveExpenseCategories, categoryGroupsFor, recognizedExpenseCategory, expenseCategoryCompatibilityError, expenseAmountCompatibilityError, expenseCategoryEditCompatibilityError, selectExpenseCategory } from './expenseCategories.js';
import { mergeInvoiceRecognition } from './invoiceRecognition.js';
import { evaluateInvoiceDeduction } from './invoiceTax.js';

test('accounting groups are shared with backend: 18 groups and 82 distinct types', async () => {
  const frontend = JSON.parse(await readFile(new URL('../data/expenseCategoryCatalog.json', import.meta.url)));
  const backend = JSON.parse(await readFile(new URL('../../../backend/maijie_expense_api/expense_category_catalog.json', import.meta.url)));
  assert.deepEqual(frontend, backend);
  const subjects = JSON.parse(await readFile(new URL('../data/expenseAccountingSubjects.json', import.meta.url)));
  assert.deepEqual(frontend.groups.map(row => row.name), Object.keys(subjects.groups));
  assert.equal(CATALOG_CATEGORY_DEFINITIONS.length, 82);
  assert.equal(new Set(CATALOG_CATEGORY_DEFINITIONS.map(row => row.name)).size, 82);
  assert.equal(categoryGroupsFor(CATALOG_CATEGORY_DEFINITIONS.map(row => row.name)).length, 17);
});

test('old settings supply new choices while retaining historical data and explicit disables', () => {
  const old = [{ id: 'old', name: '住宿费', requiresInvoice: true, enabled: false }, { id: 'mileage', name: '自驾油费补贴', requiresInvoice: false }];
  const snapshot = structuredClone(old), result = effectiveExpenseCategories(old);
  assert.deepEqual(old, snapshot);
  assert.equal(result.filter(row => !row.legacyOnly).length, 82);
  assert.equal(result.find(row => row.name === '住宿').enabled, false);
  assert.equal(result.find(row => row.name === '住宿费').legacyOnly, true);
  assert.equal(result.find(row => row.name === '里程补贴').requiresInvoice, false);
  assert.deepEqual(effectiveExpenseCategories([]), []);
  assert.deepEqual(effectiveExpenseCategories(result.slice(0, 1)), result.slice(0, 1));
  assert.match(expenseCategoryCompatibilityError([{ category: '里程补贴' }], old), /配套后端/);
  assert.equal(expenseCategoryCompatibilityError([{ category: '办公费' }], CATALOG_CATEGORY_DEFINITIONS, 1), '');
});

test('OCR merges rail and hotel into current choices; unknown usage remains unselected', () => {
  const allowed = CATALOG_CATEGORY_DEFINITIONS.map(row => row.name);
  const base = { category: '', date: '', requiresInvoice: true };
  const merged = mergeInvoiceRecognition(base, { fields: { category: '高铁票', invoiceType: '铁路电子客票', invoiceNo: 'RAIL-1' } }, { allowedCategories: allowed });
  assert.equal(merged.category, '火车'); assert.equal(merged.invoiceType, '铁路电子客票');
  assert.equal(recognizedExpenseCategory({ category: '住宿费' }, allowed), '住宿');
  assert.equal(recognizedExpenseCategory({ category: '交通费', itemSummary: '地铁服务' }, allowed), '地铁/公交');
  assert.equal(recognizedExpenseCategory({ category: '交通费', itemSummary: '出租车行程' }, allowed), '打车');
  assert.equal(recognizedExpenseCategory({ category: '其他' }, allowed), '');
});

test('integrated meal and hospitality categories retain non-deductible usage rules', () => {
  for (const category of ['集成项目-其他费用-餐费', '集成项目-其他费用-商务招待费']) {
    const result = evaluateInvoiceDeduction({ category, date: '2026-11-20', requiresInvoice: true, invoiceNo: 'VAT-TEST',
      invoiceType: '增值税专用发票', invoiceAmount: 106, taxAmount: 6, buyerName: '测试公司' }, { company: '测试公司' });
    assert.equal(result.deductibleTax, 0);
  }
});

test('preview guards mileage saves until the server preserves entered amounts', () => {
  for (const category of ['里程补贴', '自驾油费补贴']) {
    assert.match(expenseAmountCompatibilityError([{ category, amount: 123.45 }]), /待更新/);
    assert.equal(expenseAmountCompatibilityError([{ category, amount: 123.45 }], 1), '');
  }
  assert.equal(expenseAmountCompatibilityError([{ category: '住宿' }]), '');
});

test('category-only preview saves require the matching server capability for every category', () => {
  for (const category of CATALOG_CATEGORY_DEFINITIONS.map(item => item.name)) {
    const row = { category, calculationCategory: '旧分类' };
    assert.match(expenseCategoryEditCompatibilityError([row]), /费用类型独立保存/);
    assert.equal(expenseCategoryEditCompatibilityError([row], 1), '');
  }
});

test('category-only request contains no attachment or money fields', async () => {
  const { createExpenseClaimFormData } = await import('./expenseClaimPayload.js');
  const payload = { editField: 'category', items: [{ category: '里程补贴' }], revision: 1 };
  const form = createExpenseClaimFormData(payload);
  assert.deepEqual(JSON.parse(form.get('payload')), payload);
  assert.deepEqual(JSON.parse(form.get('attachments')), []);
});

test('first selection initializes tax context and later selections preserve it', () => {
  const item = { category: '', calculationCategory: '', amount: 106, invoiceAmount: 106,
    taxAmount: 6, amountWithoutTax: 100, invoiceType: '增值税专用发票', invoiceNo: 'KEEP',
    buyerName: '测试公司', date: '2026-11-23', requiresInvoice: true };
  selectExpenseCategory(item, '餐费');
  const before = structuredClone(item);
  assert.equal(evaluateInvoiceDeduction(item, { company: '测试公司' }).deductibleTax, 0);
  selectExpenseCategory(item, '办公用品');
  assert.deepEqual({ ...item, category: before.category }, before);
  assert.equal(evaluateInvoiceDeduction(item, { company: '测试公司' }).deductibleTax, 0);
});


test('linked subjects follow category changes while standalone subject edits stay independent', async () => {
  const { applyExpenseBulkEdit } = await import('./expenseBulkEdit.js');
  const { expenseAccountingSubject } = await import('./expenseItemTable.js');
  const defaults = { 飞机: '跨区交通', 住宿: '住宿科目' };
  const original = { category: '餐费', calculationCategory: '餐费', amount: 100, invoiceAmount: 106, taxAmount: 6, accountingSubject: '' };
  const item = { ...original };
  selectExpenseCategory(item, '飞机', defaults);
  assert.deepEqual(item, { ...original, category: '飞机', accountingSubject: '跨区交通' });
  selectExpenseCategory(item, '住宿', defaults);
  assert.equal(item.accountingSubject, '住宿科目');
  item.accountingSubject = '人工科目'; selectExpenseCategory(item, '飞机', defaults);
  assert.equal(item.accountingSubject, '跨区交通');
  assert.deepEqual(applyExpenseBulkEdit(original, 'category', { category: '飞机' }, null, defaults), { ...original, category: '飞机', accountingSubject: '跨区交通' });
  assert.equal(original.accountingSubject, '');
  item.accountingSubject = '人工科目'; selectExpenseCategory(item, '无关联类型', defaults);
  assert.equal(item.accountingSubject, '人工科目');
  const subjectOnly = applyExpenseBulkEdit(item, 'accountingSubject', { accountingSubject: '单独选择科目' }, null, defaults);
  assert.equal(subjectOnly.accountingSubject, '单独选择科目');
  assert.equal(subjectOnly.category, '无关联类型');
  assert.equal(expenseAccountingSubject({ category: '飞机', accountingSubject: '' }, defaults), '');
});
