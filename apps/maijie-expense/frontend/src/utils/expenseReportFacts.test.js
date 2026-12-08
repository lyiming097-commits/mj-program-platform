import assert from "node:assert/strict";
import test from "node:test";
import { reportDate, invoiceTaxRate, paymentAmount } from "./expenseReportFacts.js";

test("partial reimbursement does not change the invoice tax rate", () => {
  assert.equal(invoiceTaxRate({ amount: 53, invoiceAmount: 106, amountWithoutTax: 100, taxAmount: 6 }), "6%");
  assert.equal(invoiceTaxRate({ amount: 53, taxAmount: 6 }), "待补充");
});
test("reports use the submitted month instead of the draft creation month", () => {
  assert.equal(reportDate({ date: "2026-09-01", submittedAt: "2026-10-09T08:00:00Z" }), "2026-10-09");
  assert.equal(reportDate({ date: "2026-09-01", submittedAt: "2026-09-30T18:00:00Z" }), "2026-10-01");
});
test("completed claims require actual payment facts before showing a payment amount", () => {
  assert.equal(paymentAmount({ status: "completed", amount: 106 }, { amount: 53 }), 0);
  assert.equal(paymentAmount({ amount: 106, payment: { amount: 106 } }, { amount: 53 }), 53);
});


test("unconfirmed invoice tax stays pending in reports while confirmed zero is a zero rate", () => {
  for (const taxAmount of [null, undefined, ""]) assert.equal(invoiceTaxRate({ invoiceAmount: 456, amountWithoutTax: 456, taxAmount }), "待补充");
  assert.equal(invoiceTaxRate({ invoiceAmount: 456, amountWithoutTax: "", taxAmount: 0 }), "0%");
});
