import assert from 'node:assert/strict';
import test from 'node:test';
import { approvalAmountFor, canEditExpenseFinanceAmount, expenseNetAmount, expenseFinanceTotals } from './expenseItemTable.js';
import { applicationAmountFor, changeApplicationAmount, applicationAmountsError } from './applicationAmounts.js';

const row = { amount: 100, invoiceAmount: 106, amountWithoutTax: 100, taxAmount: 6, deductibleTax: 6,
  requiresInvoice: true, invoiceType: '增值税专用发票', invoiceNo: 'NET-TEST', buyerName: '测试公司' };

test('ordinary invoices use reimbursement; all deductible ticket types subtract effective tax', () => {
  for (const invoiceType of ['增值税普通发票', '铁路电子客票', '航空运输电子客票行程单', '增值税专用发票', '通行费电子发票']) {
    const item = { ...row, invoiceType, amountWithoutTax: 888, approvalAmounts: { amountWithoutTax: 777, deductibleTax: 9 } };
    assert.equal(applicationAmountFor(item, 'amountWithoutTax', '测试公司'), 91);
    assert.equal(approvalAmountFor(item, 'amountWithoutTax'), 91);
    item.approvalAmounts.deductibleTax = 0;
    assert.equal(applicationAmountFor(item, 'amountWithoutTax'), 100);
    assert.equal(approvalAmountFor(item, 'amountWithoutTax'), 100);
    assert.equal(canEditExpenseFinanceAmount(item, 'net'), false);
  }
});

test('application net calculates until edited, then preserves manual input through other edits and serialization', () => {
  const item = { ...row };
  assert.equal(applicationAmountFor(item, 'amountWithoutTax', '测试公司'), 94);
  assert.equal(applicationAmountFor(item, 'amountWithoutTax', '其他公司'), 100);
  changeApplicationAmount(item, 'amount', 80);
  assert.equal(applicationAmountFor(item, 'amountWithoutTax', '测试公司'), 74);
  changeApplicationAmount(item, 'deductibleTax', 5.13);
  assert.equal(applicationAmountFor(item, 'amountWithoutTax', '测试公司'), 74.87);
  changeApplicationAmount(item, 'amountWithoutTax', 70.25);
  assert.equal(item.approvalAmounts.amountWithoutTax, undefined);
  assert.equal(item.accountingNetAmountOverride, 70.25);
  assert.deepEqual([item.invoiceAmount, item.amountWithoutTax, item.taxAmount], [106, 100, 6]);
  assert.equal(applicationAmountFor(JSON.parse(JSON.stringify(item)), 'amountWithoutTax', '测试公司'), 70.25);
  changeApplicationAmount(item, 'amount', 90);
  changeApplicationAmount(item, 'deductibleTax', 8);
  changeApplicationAmount(item, 'originalInvoiceAmount', 110);
  assert.equal(applicationAmountFor(item, 'amountWithoutTax', '测试公司'), 70.25);
  assert.equal(approvalAmountFor(item, 'amountWithoutTax'), 70.25);
  assert.equal(expenseFinanceTotals([item]).net, 70.25);
  changeApplicationAmount(item, 'amountWithoutTax', '');
  assert.equal(approvalAmountFor(item, 'amountWithoutTax'), 0);
  assert.equal(applicationAmountFor(item, 'amountWithoutTax'), 0);
});

test('manual net validates separately and also works for invoice-free expenses', () => {
  const item = { ...row, requiresInvoice: false, invoiceAmount: 0, deductibleTax: 0 };
  changeApplicationAmount(item, 'amountWithoutTax', 80);
  assert.equal(applicationAmountFor(item, 'amountWithoutTax'), 80);
  assert.equal(item.amount, 100);
  assert.equal(applicationAmountsError([item]), '');
  for (const value of [-1, NaN, Infinity, 10000000000, true, '']) {
    assert.match(applicationAmountsError([{ ...item, accountingNetAmountOverride: value }]), /不含税价必须填写有效金额/);
  }
});

test('invalid negative net stays visible and cannot be submitted; missing and no-invoice amounts are handled', () => {
  const item = { ...row, amount: 5 };
  assert.equal(applicationAmountFor(item, 'amountWithoutTax', '测试公司'), -1);
  assert.match(applicationAmountsError([item], '测试公司'), /抵扣税额不能超过报销金额/);
  assert.equal(expenseNetAmount(.3, .1), .2);
  assert.equal(expenseNetAmount('', null), 0);
  assert.equal(approvalAmountFor({ ...row, requiresInvoice: false }, 'amountWithoutTax'), 100);
  assert.equal(applicationAmountFor({ ...row, requiresInvoice: false }, 'amountWithoutTax'), 100);
});

test('filtered and paginated totals add derived cents and ignore legacy net values', () => {
  const items = Array.from({ length: 25 }, (_, i) => ({ ...row, amount: 10.01, amountWithoutTax: 999,
    approvalAmounts: { amountWithoutTax: 888, deductibleTax: i < 21 ? .09 : 0 } }));
  assert.deepEqual(expenseFinanceTotals(items), { amount: 250.25, originalInvoiceAmount: 2650, net: 248.36, tax: 1.89 });
  assert.deepEqual(expenseFinanceTotals(items.slice(21)), { amount: 40.04, originalInvoiceAmount: 424, net: 40.04, tax: 0 });
});
