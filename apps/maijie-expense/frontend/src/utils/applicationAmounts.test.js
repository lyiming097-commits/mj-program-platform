import assert from "node:assert/strict";
import test from "node:test";
import { applicationAmountFor, changeApplicationAmount, applicationAmountsError, applicationAmountsCompatibilityError } from "./applicationAmounts.js";
import { clearInvoiceRecognition } from "./invoiceRecognition.js";

const item = () => ({ id: "1", category: "办公用品", requiresInvoice: true, amount: 106, invoiceAmount: 106,
  amountWithoutTax: 100, taxAmount: 6, invoiceType: "增值税专用发票", invoiceNo: "TEST", buyerName: "测试公司" });

test("applicant net edits persist independently of other accounting and receipt values", () => {
  const row = item();
  assert.equal(applicationAmountFor(row, "deductibleTax", "测试公司"), 6);
  changeApplicationAmount(row, "amountWithoutTax", "99.12");
  changeApplicationAmount(row, "deductibleTax", "0");
  changeApplicationAmount(row, "invoiceAmount", "110");
  assert.deepEqual(row.approvalAmounts, { deductibleTax: 0, invoiceAmount: 110 });
  assert.equal(row.amount, 110);
  assert.equal(row.invoiceAmount, 106);
  assert.equal(row.amountWithoutTax, 100);
  assert.equal(row.taxAmount, 6);
  assert.equal(applicationAmountFor(row, "deductibleTax", "测试公司"), 0);
  assert.equal(applicationAmountsError([row], "测试公司"), "");
  assert.equal(applicationAmountFor(JSON.parse(JSON.stringify(row)), "amountWithoutTax"), 99.12);
});

test("partial reimbursement edits preserve receipt and accounting amounts", () => {
  const row = { ...item(), approvalAmounts: { amountWithoutTax: 104, deductibleTax: 5, invoiceAmount: 110 } };
  changeApplicationAmount(row, "amount", "80");
  assert.equal(applicationAmountFor(row, "amount"), 80);
  assert.equal(row.invoiceAmount, 106);
  assert.deepEqual(row.approvalAmounts, { amountWithoutTax: 104, deductibleTax: 5, invoiceAmount: 110 });
  assert.equal(applicationAmountsError([row]), "");
  changeApplicationAmount(row, "amount", "111");
  assert.match(applicationAmountsError([row]), /报销金额不能超过价税合计/);
  changeApplicationAmount(row, "originalInvoiceAmount", "120");
  assert.equal(row.invoiceAmount, 120);
  assert.equal(row.amount, 111);
  assert.equal(applicationAmountFor(row, "originalInvoiceAmount"), 120);
  assert.deepEqual(row.approvalAmounts, { amountWithoutTax: 104, deductibleTax: 5 });
  changeApplicationAmount(row, "originalInvoiceAmount", "110");
  assert.deepEqual(row.approvalAmounts, { amountWithoutTax: 104, deductibleTax: 5 });
  const noInvoice = { ...row, requiresInvoice: false, invoiceAmount: 0, deductibleTax: 0 };
  changeApplicationAmount(noInvoice, "amount", "60");
  assert.equal(applicationAmountFor(noInvoice, "amountWithoutTax"), 60);
  assert.equal(applicationAmountFor(noInvoice, "invoiceAmount"), 60);
  assert.equal(applicationAmountFor(noInvoice, "deductibleTax"), 0);
});

test("invalid accounting amounts fail without overwriting entered values", () => {
  for (const value of [-1, Infinity, NaN, 10000000000]) {
    const row = item(); changeApplicationAmount(row, "deductibleTax", value);
    assert.match(applicationAmountsError([row], "测试公司"), /抵扣税额必须填写有效金额/);
  }
  assert.equal(applicationAmountsError([{ ...item(), approvalAmounts: { amountWithoutTax: 107 } }]), "");
  assert.match(applicationAmountsError([{ ...item(), approvalAmounts: { deductibleTax: 107 } }]), /抵扣税额不能超过报销金额/);
  assert.equal(applicationAmountsError([{ ...item(), invoiceAmount: 24, amount: 24, approvalAmounts: { amountWithoutTax: 22.02, deductibleTax: 1.98 } }]), "");
});

test("old backend guards changed overrides, including clearing a saved override", () => {
  const before = item(), changed = { ...before, approvalAmounts: { deductibleTax: 0 } };
  assert.match(applicationAmountsCompatibilityError([changed], [before], 0), /配套后端/);
  assert.equal(applicationAmountsCompatibilityError([changed], [before], 1), "");
  assert.equal(applicationAmountsCompatibilityError([changed], [structuredClone(changed)], 0), "");
  assert.match(applicationAmountsCompatibilityError([{ ...changed, approvalAmounts: {} }], [changed], 0), /配套后端/);
  const net = { ...before, accountingNetAmountOverride: 0 };
  assert.match(applicationAmountsCompatibilityError([net], [before], 1), /不含税价.*配套后端/);
  assert.equal(applicationAmountsCompatibilityError([net], [before], 2), "");
  assert.equal(applicationAmountsCompatibilityError([net], [net], 1), "");
  assert.match(applicationAmountsCompatibilityError([{ ...net, accountingNetAmountOverride: null }], [net], 1), /配套后端/);
});

test("invoice-free inputs accept edits and validate unsupported nonzero invoice/tax amounts", () => {
  const row = { ...item(), requiresInvoice: false, invoiceAmount: 0, deductibleTax: 0 };
  changeApplicationAmount(row, "amount", "24");
  changeApplicationAmount(row, "deductibleTax", "5");
  assert.equal(applicationAmountFor(row, "invoiceAmount"), 24);
  assert.equal(applicationAmountFor(row, "deductibleTax"), 5);
  assert.match(applicationAmountsError([row]), /抵扣税额应为 0/);
  changeApplicationAmount(row, "deductibleTax", "");
  changeApplicationAmount(row, "originalInvoiceAmount", "30");
  assert.equal(row.invoiceAmount, 30);
  assert.match(applicationAmountsError([row]), /发票金额应为 0/);
  changeApplicationAmount(row, "originalInvoiceAmount", "");
  assert.equal(applicationAmountsError([row]), "");
  const cleared = clearInvoiceRecognition({ ...item(), approvalAmounts: { invoiceAmount: 110, deductibleTax: 5 } });
  assert.deepEqual(cleared.approvalAmounts, {});
  assert.equal(cleared.invoiceAmount, "");
});

test("missing, blank and cleared application amounts consistently read as numeric zero", () => {
  for (const blank of [null, undefined, ""]) {
    const row = { amount: blank, invoiceAmount: blank, amountWithoutTax: blank, taxAmount: blank,
      deductibleTax: blank, approvalAmounts: { amountWithoutTax: blank } };
    for (const field of ["amount", "originalInvoiceAmount", "amountWithoutTax", "deductibleTax"]) {
      assert.equal(applicationAmountFor(row, field), 0);
      changeApplicationAmount(row, field, "");
      assert.equal(applicationAmountFor(row, field), 0);
    }
    assert.equal(row.amount, 0);
    assert.equal(row.invoiceAmount, 0);
    assert.equal(row.accountingNetAmountOverride, 0);
    assert.equal(row.approvalAmounts.amountWithoutTax, blank);
    assert.equal(row.approvalAmounts.deductibleTax, 0);
    delete row.approvalAmounts.amountWithoutTax;
    assert.equal(applicationAmountsError([row]), "");
  }
});

test("editing a receipt without accounting overrides writes its original amount only", () => {
  const row = item();
  changeApplicationAmount(row, "originalInvoiceAmount", "120.25");
  assert.equal(row.invoiceAmount, 120.25);
  assert.equal(row.amount, 106);
  assert.equal(row.amountWithoutTax, 100);
  assert.equal(row.taxAmount, 6);
  assert.equal(row.approvalAmounts, undefined);
  changeApplicationAmount(row, "originalInvoiceAmount", "-1");
  assert.match(applicationAmountsError([row]), /发票金额必须填写有效金额/);
});

test("receipt edits retain a changed request when the saved net/tax have no gross override", () => {
  const row = { ...item(), approvalAmounts: { amountWithoutTax: 99, deductibleTax: 5 } };
  changeApplicationAmount(row, "originalInvoiceAmount", "108");
  changeApplicationAmount(row, "originalInvoiceAmount", "112");
  assert.deepEqual(row.approvalAmounts, { amountWithoutTax: 99, deductibleTax: 5, invoiceAmount: 112 });
  assert.equal(row.amount, 106);
});
