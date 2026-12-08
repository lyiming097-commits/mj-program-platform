import assert from "node:assert/strict";
import test from "node:test";
import { RAIL_PAPER, normalizeTaxMeta, reconcileInvoiceTax, markInvoiceTaxManual } from "./railInvoiceTax.js";
import { mergeInvoiceRecognition } from "./invoiceRecognition.js";
import { evaluateInvoiceDeduction } from "./invoiceTax.js";

const paper = (extra = {}) => ({ category: "高铁票", invoiceType: RAIL_PAPER, invoiceNo: "ISOLATED-RAIL", invoiceAmount: 19, amount: 10,
  taxAmount: "", amountWithoutTax: "", invoiceTaxMeta: normalizeTaxMeta({ travelDate: "2025-09-30", railPaperConfirmed: true }), ...extra });

test("eligible paper fares use invoice total and rounded cents, independently of reimbursement", () => {
  for (const [total, tax, net] of [[19, 1.57, 17.43], [109, 9, 100], [456, 37.65, 418.35], [0.01, 0, 0.01]]) {
    const result = reconcileInvoiceTax(paper({ invoiceAmount: total }));
    assert.deepEqual([result.taxAmount, result.amountWithoutTax, result.amount], [tax, net, 10]);
    assert.equal(result.invoiceTaxMeta.taxSource, "rail_formula");
    assert.equal(reconcileInvoiceTax(result), result, "reconciliation must be idempotent");
    assert.equal(evaluateInvoiceDeduction(result).deductibleTax, tax);
  }
});

test("category, incomplete evidence, invalid dates and exceptional receipts do not enable the fare formula", () => {
  for (const overrides of [
    ...["铁路电子客票（退票费）", "航空运输电子客票", "增值税专用发票", "其他票据"].map(invoiceType => ({ invoiceType })),
    ...[0, -19, "", "not-money", Infinity].map(invoiceAmount => ({ invoiceAmount })),
    { requiresInvoice: false }, { category: "福利费" }, { category: "住宿" }, { description: "铁路退票费" },
    ...["", "2025-09-31", "2025-10-01", "2019-03-31"].map(travelDate => ({ invoiceTaxMeta: { travelDate, railPaperConfirmed: true } })),
    { invoiceTaxMeta: { travelDate: "2025-09-30", railPaperConfirmed: false } },
    { invoiceTaxMeta: { travelDate: "2025-09-30", railPaperConfirmed: true, formulaBlocked: true } },
  ]) {
    const result = reconcileInvoiceTax(paper(overrides));
    assert.equal(result.taxAmount, "", JSON.stringify(overrides));
    assert.equal(result.amountWithoutTax, "", JSON.stringify(overrides));
  }
});

test("only calculated values follow fare changes and disappear when eligibility is lost", () => {
  const initial = reconcileInvoiceTax(paper());
  const updated = reconcileInvoiceTax({ ...initial, invoiceAmount: 109 });
  assert.deepEqual([updated.taxAmount, updated.amountWithoutTax], [9, 100]);
  for (const overrides of [{ invoiceType: "铁路电子客票（退票费）" }, { invoiceType: "增值税电子普通发票" }, { requiresInvoice: false }, { category: "福利费" },
    { invoiceTaxMeta: { ...initial.invoiceTaxMeta, travelDate: "2026-01-01" } }]) {
    const result = reconcileInvoiceTax({ ...initial, ...overrides });
    assert.deepEqual([result.taxAmount, result.amountWithoutTax], ["", ""]);
  }
});

test("electronic rail tickets calculate missing amounts, track fare edits and preserve printed/manual values", () => {
  const item = paper({ invoiceType: "铁路电子客票", invoiceAmount: 24, invoiceTaxMeta: normalizeTaxMeta({ travelDate: "2026-10-28" }) });
  const initial = reconcileInvoiceTax(item);
  assert.deepEqual([initial.taxAmount, initial.amountWithoutTax], [1.98, 22.02]);
  assert.equal(initial.invoiceTaxMeta.taxSource, "rail_electronic_formula");
  assert.equal(reconcileInvoiceTax(initial), initial);
  assert.equal(evaluateInvoiceDeduction(initial).deductibleTax, 1.98);
  assert.equal(reconcileInvoiceTax({ ...initial, invoiceAmount: 109 }).taxAmount, 9);
  for (const change of [{ requiresInvoice: false }, { category: "福利费" }, { invoiceType: "铁路电子客票（退票费）" }, { description: "免税" },
    { invoiceTaxMeta: { ...initial.invoiceTaxMeta, formulaBlocked: true } }]) {
    const result = reconcileInvoiceTax({ ...initial, ...change });
    assert.deepEqual([result.taxAmount, result.amountWithoutTax], ["", ""]);
  }
  for (const source of ["printed", "manual"]) {
    const result = reconcileInvoiceTax({ ...initial, taxAmount: 0, invoiceTaxMeta: { ...initial.invoiceTaxMeta, taxSource: source } });
    assert.deepEqual([result.taxAmount, result.amountWithoutTax], [0, 24]);
  }
  assert.deepEqual([markInvoiceTaxManual({ ...initial, taxAmount: "" }, "taxAmount").taxAmount,
    markInvoiceTaxManual({ ...initial, taxAmount: "" }, "taxAmount").amountWithoutTax], ["", ""]);
  const printed = mergeInvoiceRecognition(initial, { fields: { invoiceType: "铁路电子客票", taxAmount: 2, amountWithoutTax: 22,
    invoiceTaxMeta: { taxSource: "printed", netSource: "printed" } } }, { invoiceTaxRules: true });
  assert.deepEqual([printed.taxAmount, printed.amountWithoutTax], [2, 22]);
});

test("printed values, manual zero and intentional clears survive recognition and fare changes", () => {
  const recognized = { status: "recognized", fields: { invoiceType: RAIL_PAPER, invoiceAmount: 109, taxAmount: 9, amountWithoutTax: 100,
    invoiceTaxMeta: { taxSource: "printed", netSource: "printed", travelDate: "2025-09-30", railPaperConfirmed: true } } };
  const initial = reconcileInvoiceTax(paper());
  const printed = mergeInvoiceRecognition(initial, recognized, { invoiceTaxRules: true });
  assert.equal(printed.invoiceTaxMeta.taxSource, "printed");
  assert.deepEqual([printed.taxAmount, printed.amountWithoutTax], [9, 100]);
  for (const value of [0, 1.2, ""]) {
    const manual = markInvoiceTaxManual({ ...initial, taxAmount: value }, "taxAmount");
    assert.equal(manual.invoiceTaxMeta.taxSource, "manual");
    assert.equal(mergeInvoiceRecognition(manual, recognized, { invoiceTaxRules: true }).taxAmount, value);
    assert.equal(reconcileInvoiceTax({ ...manual, invoiceAmount: 109 }).taxAmount, value);
  }
  const clearedNet = markInvoiceTaxManual({ ...initial, amountWithoutTax: "" }, "amountWithoutTax");
  assert.deepEqual([clearedNet.amountWithoutTax, clearedNet.taxAmount], ["", ""]);
  assert.equal(evaluateInvoiceDeduction(clearedNet).amountWithoutTax, null);
});

test("known untracked values are retained and manual correction derives only the owned counterpart", () => {
  const known = reconcileInvoiceTax(paper({ taxAmount: 0, amountWithoutTax: 19 }));
  assert.deepEqual([known.taxAmount, known.amountWithoutTax], [0, 19]);
  const initial = reconcileInvoiceTax(paper());
  const manual = markInvoiceTaxManual({ ...initial, taxAmount: 1 }, "taxAmount");
  assert.deepEqual([manual.taxAmount, manual.amountWithoutTax], [1, 18]);
  const net = markInvoiceTaxManual({ ...initial, amountWithoutTax: 18 }, "amountWithoutTax");
  assert.deepEqual([net.taxAmount, net.amountWithoutTax], [1, 18]);
});

test("OCR formula is enabled explicitly and tax columns or negative/conflicting warnings prevent it", () => {
  const initial = paper();
  const result = { status: "recognized", fields: { ...initial, taxAmount: null, amountWithoutTax: null } };
  assert.equal(mergeInvoiceRecognition(initial, result).taxAmount, "");
  assert.equal(mergeInvoiceRecognition(initial, result, { invoiceTaxRules: true }).taxAmount, 1.57);
  for (const warning of ["识别到红字或负数发票", "票面金额冲突，已停止自动填写金额"]) {
    assert.equal(mergeInvoiceRecognition(initial, { ...result, warnings: [warning] }, { invoiceTaxRules: true }).taxAmount, "");
  }
});

test("a selected VAT type is not silently replaced by the train expense category", () => {
  const result = evaluateInvoiceDeduction(paper({ invoiceType: "增值税电子普通发票", taxAmount: 1.57, amountWithoutTax: 17.43 }));
  assert.equal(result.invoiceType, "增值税电子普通发票");
  assert.equal(result.deductibleTax, 0);
});


test("known OCR net/tax differences remain stable for VAT and air tickets", () => {
  const vat = paper({ invoiceType: "增值税专用发票", invoiceAmount: 106, taxAmount: 6, amountWithoutTax: 100,
    invoiceTaxMeta: { taxSource: "derived", netSource: "printed" } });
  const result = reconcileInvoiceTax(vat);
  assert.deepEqual([result.taxAmount, result.amountWithoutTax], [6, 100]);
  const air = reconcileInvoiceTax(paper({ invoiceType: "航空运输电子客票", invoiceAmount: 1200, taxAmount: 82.57, amountWithoutTax: 1117.43,
    invoiceTaxMeta: { taxSource: "printed", netSource: "derived" } }));
  assert.deepEqual([air.taxAmount, air.amountWithoutTax], [82.57, 1117.43]);
});
