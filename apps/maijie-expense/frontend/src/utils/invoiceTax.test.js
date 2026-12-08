import assert from "node:assert/strict";
import test from "node:test";

import { evaluateInvoiceDeduction, invoiceDeductionState, invoiceTypeForCategory } from "./invoiceTax.js";

const company = "杭州迈杰教育科技有限公司";

test("rail refund fees retain their type and need no passenger-fare tax completion", () => {
  for (const category of ["高铁票", "火车", "其他"]) {
    const result = invoiceDeductionState({ category, invoiceType: "铁路电子客票（退票费）", invoiceNo: "REFUND-1", invoiceAmount: 37.5, taxAmount: 0 }, { company });
    assert.equal(result.invoiceType, "铁路电子客票（退票费）");
    assert.equal(result.statusCode, "non_deductible");
    assert.equal(result.deductibleTax, 0);
    assert.equal(result.submissionError, "");
    assert.equal(result.needsAttention, false);
    assert.match(result.reason, /退票费/);
    assert.doesNotMatch(result.reason, /需大于0/);
  }
});

test("refund fee invoices still need a number and a positive invoice total", () => {
  const result = invoiceDeductionState({ category: "高铁票", invoiceType: "铁路电子客票（退票费）", invoiceAmount: 0 });
  assert.equal(result.statusCode, "pending");
  assert.equal(result.reason, "请填写发票号码；发票价税合计需大于0");
});

test("pending invoice information lists only fields that are actually missing or invalid", () => {
  const result = evaluateInvoiceDeduction({ category: "其他", invoiceNo: "14998456", invoiceType: "增值税专用发票", invoiceAmount: 0, amount: 0, amountWithoutTax: 0, taxAmount: 0, buyerName: company }, { company });
  assert.equal(result.status, "待补充");
  assert.equal(result.reason, "发票价税合计需大于0");
  assert.doesNotMatch(result.reason, /发票号码|票种/);

  const missingNumber = evaluateInvoiceDeduction({ invoiceType: "增值税电子普通发票", invoiceAmount: 100 });
  assert.equal(missingNumber.reason, "请填写发票号码");
});

test("an explicit zero tax is non-deductible and does not block reimbursement", () => {
  const result = evaluateInvoiceDeduction({ category: "办公费", invoiceNo: "INV-1", invoiceType: "增值税专用发票", invoiceAmount: 100, amountWithoutTax: 100, taxAmount: 0, buyerName: company }, { company });
  assert.equal(result.reason, "已填写税额为0，可抵扣税额为0");
  assert.equal(result.statusCode, "non_deductible");
  assert.equal(result.submissionError, "");
});

test("special VAT invoices use the verified invoice tax as deductible tax", () => {
  const result = evaluateInvoiceDeduction({ category: "办公费", invoiceNo: "INV-1", invoiceType: "增值税专用发票", invoiceAmount: 1000, amountWithoutTax: 943.4, taxAmount: 56.6, buyerName: company }, { company });
  assert.equal(result.status, "可抵扣");
  assert.equal(result.deductibleTax, 56.6);
});

test("meal expenses stay non-deductible even when the invoice has tax", () => {
  const result = evaluateInvoiceDeduction({ category: "餐费", invoiceNo: "INV-2", invoiceType: "增值税专用发票", invoiceAmount: 1000, amountWithoutTax: 943.4, taxAmount: 56.6, buyerName: company }, { company });
  assert.equal(result.status, "不可抵扣");
  assert.equal(result.deductibleTax, 0);
});

test("missing tax fields on deductible ticket types remain pending", () => {
  const result = evaluateInvoiceDeduction({ category: "高铁票", invoiceNo: "RAIL-1", invoiceType: "铁路电子客票", invoiceAmount: 553, taxAmount: "" }, { company });
  assert.equal(result.status, "待补充");
  assert.equal(result.deductibleTax, 0);
  assert.equal(result.taxAmount, null);
  assert.equal(result.amountWithoutTax, null);
  assert.match(result.reason, /税额未确认/);
});

test("clearing a confirmed tax amount restores pending and a passenger ticket can still submit", () => {
  const item = { category: "高铁票", invoiceType: "铁路电子客票", invoiceNo: "RAIL-1", invoiceAmount: 456, amountWithoutTax: "" };
  for (const taxAmount of [null, undefined, "", "   "]) {
    const pending = invoiceDeductionState({ ...item, taxAmount }, { company });
    assert.equal(pending.statusCode, "pending");
    assert.equal(pending.needsAttention, true);
    assert.equal(pending.submissionError, "");
  }
  assert.equal(invoiceDeductionState({ ...item, taxAmount: 0 }, { company }).needsAttention, false);
  const verified = evaluateInvoiceDeduction({ ...item, taxAmount: 37.65 }, { company });
  assert.equal(verified.deductibleTax, 37.65);
  assert.equal(verified.amountWithoutTax, 418.35);
});

test("category defaults identify passenger ticket types", () => {
  assert.equal(invoiceTypeForCategory("飞机"), "航空运输电子客票");
  assert.equal(invoiceTypeForCategory("火车"), "铁路电子客票");
});

test("non-deductible use does not block reimbursement, but a wrong special-invoice buyer does", () => {
  const item = { category: "餐费", invoiceNo: "INV-2", invoiceType: "增值税专用发票", invoiceAmount: 106, amountWithoutTax: 100, taxAmount: 6, buyerName: company };
  const normal = invoiceDeductionState(item, { company });
  assert.equal(normal.statusCode, "non_deductible");
  assert.equal(normal.submissionError, "");
  assert.equal(normal.needsAttention, false);
  assert.match(normal.className, /slate/);

  for (const category of ["办公费", "餐费"]) {
    const mismatch = invoiceDeductionState({ ...item, category, buyerName: "其他公司" }, { company });
    assert.equal(mismatch.status, "不可抵扣");
    assert.equal(mismatch.deductibleTax, 0);
    assert.equal(mismatch.submissionError, "购买方名称与报销公司抬头不一致");
    assert.equal(mismatch.needsAttention, true);
    assert.match(mismatch.className, /amber/);
  }
});

test("special-invoice buyer validation applies even to expenses that cannot deduct tax", () => {
  const result = invoiceDeductionState({ category: "餐费", invoiceNo: "INV-3", invoiceType: "增值税专用发票", invoiceAmount: 100, amountWithoutTax: 100, buyerName: "" }, { company });
  assert.equal(result.statusCode, "pending");
  assert.equal(result.submissionError, "增值税专票需要补充购买方名称");
  assert.equal(result.needsAttention, true);
});
