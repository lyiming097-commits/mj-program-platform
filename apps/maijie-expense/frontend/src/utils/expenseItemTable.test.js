import assert from "node:assert/strict";
import test from "node:test";
import { sortExpenseEntries, accountingInvoiceAmount, approvalAmountFor, expenseFinanceAmountLabel, expenseFinanceTotals } from "./expenseItemTable.js";

const groups = [{ id: 'a' }, { id: 'b' }];
const entries = [
  { matterGroupId: 'a', date: '2026-11-03' },
  { matterGroupId: 'b', date: '2026-11-01' },
  { matterGroupId: 'a', date: '2026-11-02' },
  { matterGroupId: '', date: '2026-10-01' },
  { matterGroupId: 'b', date: '' },
  { matterGroupId: 'a', date: '2026-11-02' },
].map((item, index) => ({ item, index }));
const indices = rows => rows.map(row => row.index);
test('same matters stay adjacent in creation order, with stable dates within each matter', () => {
  assert.deepEqual(indices(sortExpenseEntries(entries, 'none', groups)), [0, 2, 5, 1, 4, 3]);
  assert.deepEqual(indices(sortExpenseEntries(entries, 'ascending', groups)), [2, 5, 0, 1, 4, 3]);
  assert.deepEqual(indices(sortExpenseEntries(entries, 'descending', groups)), [0, 2, 5, 1, 4, 3]);
  assert.deepEqual(indices(entries), [0, 1, 2, 3, 4, 5]);
  assert.equal(sortExpenseEntries(entries, 'ascending', groups)[0], entries[2]);
});
test('filtering keeps group order; unknown groups stay together before unassigned rows', () => {
  const extra = [...entries, { item: { matterGroupId: 'legacy' }, index: 6 }, { item: { matterGroupId: 'legacy' }, index: 7 }];
  assert.deepEqual(indices(sortExpenseEntries(extra, 'none', groups)), [0, 2, 5, 1, 4, 6, 7, 3]);
  assert.deepEqual(indices(sortExpenseEntries(entries.filter(row => row.index > 0), 'none', groups)), [2, 5, 1, 4, 3]);
});
test('callers without grouping retain global date sorting and mobile original order', () => {
  assert.equal(sortExpenseEntries(entries, 'none'), entries);
  assert.deepEqual(indices(sortExpenseEntries(entries, 'ascending')), [3, 1, 2, 5, 0, 4]);
  assert.deepEqual(indices(sortExpenseEntries(entries.map(row => ({ ...row, item: { date: row.item.date } })), 'ascending', [])), [3, 1, 2, 5, 0, 4]);
});

test('invoice-free finance columns use the entered amount and zero deduction', () => {
  for (const category of ['里程补贴', '自驾油费补贴', '自定义补贴']) {
    const item = { category, requiresInvoice: false, amount: 123.45, distance: 100, mileageRate: 0.45,
      invoiceAmount: 999, approvalAmounts: { invoiceAmount: 888, deductibleTax: 88 } };
    assert.equal(approvalAmountFor(item, 'invoiceAmount'), 123.45);
    assert.equal(approvalAmountFor(item, 'amountWithoutTax'), 123.45);
    assert.equal(approvalAmountFor(item, 'deductibleTax'), 0);
    assert.match(accountingInvoiceAmount(item, 999), /123.45/);
  }
});

test('reimbursement, original invoice and accounting gross display their own amounts', () => {
  const item = { requiresInvoice: true, amount: 80, invoiceAmount: 106,
    amountWithoutTax: 100, approvalAmounts: { amountWithoutTax: 104, deductibleTax: 5, invoiceAmount: 110 } };
  for (const [key, value] of Object.entries({ amount: 80, originalInvoiceAmount: 106, net: 75, tax: 5, invoiceAmount: 110 })) {
    assert.equal(expenseFinanceAmountLabel(item, key), `¥${value.toFixed(2)}`);
  }
  assert.equal(expenseFinanceAmountLabel({ ...item, invoiceAmount: 0 }, 'originalInvoiceAmount'), '¥0.00');
  for (const invoiceAmount of [null, undefined, '']) {
    assert.equal(expenseFinanceAmountLabel({ ...item, invoiceAmount }, 'originalInvoiceAmount'), '未填写');
  }
  assert.equal(expenseFinanceAmountLabel({ ...item, requiresInvoice: false }, 'originalInvoiceAmount'), '—');
  assert.equal(expenseFinanceAmountLabel({ ...item, requiresInvoice: false }, 'invoiceAmount'), '¥80.00');
});

test('finance totals match displayed columns for audited, derived and invoice-free amounts', () => {
  const items = [
    { requiresInvoice: true, amount: 80, invoiceAmount: 106, amountWithoutTax: 100, deductibleTax: 6,
      approvalAmounts: { amountWithoutTax: 104, deductibleTax: 5, invoiceAmount: 110 } },
    { requiresInvoice: true, amount: 53, invoiceAmount: 53, taxAmount: 3, deductibleTax: 3 },
    { requiresInvoice: false, amount: 12.34, invoiceAmount: 999, amountWithoutTax: 999, deductibleTax: 99,
      approvalAmounts: { amountWithoutTax: 888, deductibleTax: 88, invoiceAmount: 888 } },
  ];
  const snapshot = structuredClone(items);
  assert.deepEqual(expenseFinanceTotals(items), { amount: 145.34, originalInvoiceAmount: 159, net: 137.34, tax: 8 });
  assert.deepEqual(expenseFinanceTotals(items.slice(0, 1)), { amount: 80, originalInvoiceAmount: 106, net: 75, tax: 5 });
  assert.deepEqual(items, snapshot);
});

test('finance totals sum cents across all supplied rows and preserve decimal amounts', () => {
  const items = Array.from({ length: 25 }, (_, index) => ({ requiresInvoice: true, amount: index % 2 ? '0.20' : '0.10',
    invoiceAmount: '0.30', amountWithoutTax: '0.20', deductibleTax: '0.10' }));
  assert.deepEqual(expenseFinanceTotals(items), { amount: 3.7, originalInvoiceAmount: 7.5, net: 1.2, tax: 2.5 });
});

test('empty and missing finance amounts produce zero totals', () => {
  const zero = { amount: 0, originalInvoiceAmount: 0, net: 0, tax: 0 };
  assert.deepEqual(expenseFinanceTotals([]), zero);
  assert.deepEqual(expenseFinanceTotals([{}, { amount: null, invoiceAmount: '', approvalAmounts: { amountWithoutTax: null } }]), zero);
});
