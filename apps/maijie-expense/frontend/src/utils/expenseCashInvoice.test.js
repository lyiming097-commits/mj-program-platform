import test from 'node:test';
import assert from 'node:assert/strict';
import { invoiceReceiptRequired, invoiceDetailsRequired, cashInvoiceCompatibilityError } from './expenseCashSubject.js';
import { evaluateInvoiceDeduction } from './invoiceTax.js';
import { invoiceBuyerCheck } from './invoiceBuyer.js';
import { applicationAmountFor, applicationAmountsError } from './applicationAmounts.js';
import { expenseRecognitionState } from './invoiceRecognition.js';

const noInvoice = { cashSubject: 'mj-cmb', requiresInvoice: true, category: '办公用品', amount: 100,
  invoiceAmount: 0, taxAmount: null, amountWithoutTax: null, deductibleTax: 0, invoiceNo: '', receiptFiles: [] };

test('CMB without an invoice has no invoice/buyer errors, no deduction, and preserves reimbursement', () => {
  assert.equal(invoiceReceiptRequired(noInvoice), false);
  assert.equal(invoiceDetailsRequired(noInvoice), false);
  assert.equal(invoiceBuyerCheck({ ...noInvoice, invoiceType: '增值税专用发票' }, '公司').error, false);
  assert.equal(evaluateInvoiceDeduction(noInvoice).submissionError, '');
  assert.equal(applicationAmountsError([noInvoice]), '');
  assert.equal(applicationAmountFor(noInvoice, 'amount'), 100);
  assert.equal(applicationAmountFor(noInvoice, 'amountWithoutTax'), 100);
  assert.equal(applicationAmountFor(noInvoice, 'deductibleTax'), 0);
});

test('cash requires a receipt even for a category without invoice accounting', () => {
  assert.equal(invoiceReceiptRequired({ ...noInvoice, cashSubject: 'cash' }), true);
  assert.equal(invoiceReceiptRequired({ ...noInvoice, cashSubject: 'cash', requiresInvoice: false }), true);
  assert.equal(expenseRecognitionState({ ...noInvoice, cashSubject: 'cash', requiresInvoice: false }).value, 'pending');
});

test('CMB with an invoice retains tax and buyer verification', () => {
  const invoiced = { ...noInvoice, amount: 106, invoiceAmount: 106, taxAmount: 6, amountWithoutTax: 100,
    invoiceNo: 'TEST-INVOICE', invoiceType: '增值税专用发票', buyerName: '公司' };
  assert.equal(invoiceDetailsRequired(invoiced), true);
  assert.equal(evaluateInvoiceDeduction(invoiced, { company: '公司' }).deductibleTax, 6);
  assert.equal(invoiceBuyerCheck(invoiced, '另一公司').error, true);
  assert.equal(invoiceDetailsRequired({ ...noInvoice, receiptFiles: [{ name: '未识别票据.pdf' }] }), true);
});

test('unsupported backend prevents newly permitted no-receipt submissions, but allows supported data', () => {
  assert.match(cashInvoiceCompatibilityError([noInvoice], 0), /配套后端/);
  assert.equal(cashInvoiceCompatibilityError([noInvoice], 1), '');
  assert.equal(cashInvoiceCompatibilityError([{ ...noInvoice, receiptFiles: [{ name: '发票.pdf' }] }], 0), '');
});
