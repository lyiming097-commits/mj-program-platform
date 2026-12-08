import assert from 'node:assert/strict';
import { test } from 'node:test';
import { invoiceBuyerCheck } from './invoiceBuyer.js';
import { mergeInvoiceBuyerDefault, mergeInvoiceRecognition } from './invoiceRecognition.js';

const company = '杭州迈杰教育科技有限公司';
test('all printed buyers must match, independently of invoice type and deduction usage', () => {
  for (const invoiceType of ['增值税电子普通发票', '增值税专用发票', '铁路电子客票', '航空运输电子客票', '其他票据']) {
    assert.equal(invoiceBuyerCheck({ invoiceType, buyerName: '杭州宝诺智能科技有限公司', category: '餐费' }, company).code, 'mismatch');
    assert.equal(invoiceBuyerCheck({ invoiceType, buyerName: '杭州迈杰 教育科技有限公司' }, company).code, 'matched');
  }
  assert.equal(invoiceBuyerCheck({ buyerName: '杭州迈杰教育科技有限责任公司' }, company).code, 'mismatch');
});
test('company defaults and absent VAT buyers cannot pass verification', () => {
  const item = { invoiceType: '增值税电子普通发票', buyerName: company, buyerNameFromCompany: true };
  assert.equal(invoiceBuyerCheck(item, company).code, 'missing');
  const source = mergeInvoiceBuyerDefault({ invoiceType: item.invoiceType, buyerName: '' }, company, { enabled: false });
  assert.equal(source.buyerName, '');
  assert.equal(invoiceBuyerCheck(mergeInvoiceRecognition(source, { status: 'recognized', fields: { buyerName: '其他公司' } }), company).code, 'mismatch');
  assert.equal(invoiceBuyerCheck(mergeInvoiceRecognition(source, { status: 'partial', fields: {} }), company).code, 'missing');
});
test('personal tickets without buyer fields and invoice-free expenses are supported', () => {
  for (const invoiceType of ['铁路纸质客票', '公路、水路实名客票', '航空运输电子客票']) {
    assert.equal(invoiceBuyerCheck({ invoiceType, buyerName: '' }, company).error, false);
  }
  assert.equal(invoiceBuyerCheck({ requiresInvoice: false, buyerName: '其他公司' }, company).error, false);
});
