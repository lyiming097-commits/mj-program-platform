import assert from "node:assert/strict";
import test from "node:test";

import { clearInvoiceRecognition, expenseImportNotice, expenseRecognitionFilterOptions, expenseRecognitionState, mergeExpenseDateDefault, mergeInvoiceBuyerDefault, mergeInvoiceManualEdit, mergeInvoiceRecognition } from "./invoiceRecognition.js";

const company = "杭州迈杰教育科技有限公司";
const anotherCompany = "杭州智学未来科技有限公司";

test("first OCR establishes the original classification for later category-only edits", () => {
  const result = { status: "recognized", fields: { category: "餐费", invoiceType: "增值税专用发票", invoiceNo: "MEAL", invoiceAmount: 106, taxAmount: 6, amountWithoutTax: 100 } };
  const first = mergeInvoiceRecognition({ category: "", calculationCategory: "" }, result, { allowedCategories: ["餐费"] });
  assert.equal(first.calculationCategory, "餐费");
  const retry = mergeInvoiceRecognition({ ...first, category: "办公用品" }, result, { allowedCategories: ["餐费"] });
  assert.equal(retry.calculationCategory, "餐费");
});

test("a recognized rail refund fee fills reimbursement and invoice total without inventing tax", () => {
  const item = { category: "其他", amount: "", invoiceAmount: "", amountWithoutTax: "", taxAmount: "", description: "filename" };
  const result = { status: "recognized", warnings: [], missingFields: [], fields: {
    category: "高铁票", invoiceType: "铁路电子客票（退票费）", invoiceAmount: 37.5,
    invoiceDate: "2026-02-03", invoiceNo: "REFUND-1", itemSummary: "铁路退票费", amountWithoutTax: null, taxAmount: null,
  } };
  const merged = mergeInvoiceRecognition(item, result, { allowedCategories: ["高铁票"] });
  assert.equal(merged.amount, 37.5);
  assert.equal(merged.invoiceAmount, 37.5);
  assert.equal(merged.invoiceType, "铁路电子客票（退票费）");
  assert.equal(merged.description, "铁路退票费");
  assert.equal(merged.taxAmount, "");
  assert.equal(merged.amountWithoutTax, "");
  assert.equal(merged.recognitionStatus, "recognized");
  assert.equal(merged.recognitionMessage, "");
});

test("recognition filters contain only existing statuses and match the table labels", () => {
  const items = [{ recognitionStatus: "recognized" }, { recognitionStatus: "partial", invoiceNo: "12345678" }];
  assert.deepEqual(expenseRecognitionFilterOptions(items), [
    { value: "all", label: "全部识别状态" },
    { value: "recognized", label: "识别完成" },
    { value: "partial", label: "部分识别" },
  ]);
  for (const item of items) {
    const state = expenseRecognitionState(item);
    assert.ok(expenseRecognitionFilterOptions(items).some((option) => option.value === state.value && option.label === state.label));
  }
  assert.deepEqual(expenseRecognitionFilterOptions([]), [{ value: "all", label: "全部识别状态" }]);
});

test("manual information is incomplete until core fields exist and invoice-free expenses remain separate", () => {
  assert.equal(expenseRecognitionState({ invoiceNo: "12345678" }).value, "pending");
  assert.equal(expenseRecognitionState({ invoiceNo: "12345678", invoiceDate: "2026-10-09", invoiceType: "增值税电子普通发票", amount: 100 }).value, "filled");
  assert.equal(expenseRecognitionState({ requiresInvoice: false, recognitionStatus: "failed" }).value, "not_required");
  assert.equal(expenseRecognitionState({ recognitionStatus: "queued" }).value, "queued");
  assert.equal(expenseRecognitionState({ recognitionStatus: "recognizing" }).value, "recognizing");
  assert.equal(expenseRecognitionState({ recognitionStatus: "failed", invoiceNo: "12345678" }).value, "failed");
});

test("batch upload notice summarizes imported and incomplete expenses without per-file warnings", () => {
  assert.deepEqual(expenseImportNotice({ recognizedFiles: 11, partialFiles: 7 }), {
    message: "已导入 18 条费用。7 条需补充，详见表格", warning: true,
  });
  assert.deepEqual(expenseImportNotice({ recognizedFiles: 6 }), { message: "已导入 6 条费用", warning: false });
  const notice = expenseImportNotice({ importedRows: 2, recognizedFiles: 3, partialFiles: 1, failedFiles: 1, skippedFiles: 1, skippedRows: 2 });
  assert.match(notice.message, /已导入 7 条费用/);
  assert.match(notice.message, /2 条需补充/);
  assert.match(notice.message, /1 个文件未导入/);
  assert.match(notice.message, /Excel 有 2 行未导入/);
  assert.equal(notice.warning, true);
});

test("duplicate receipts and Excel rows are reported separately without inflating imported/incomplete counts", () => {
  assert.deepEqual(expenseImportNotice({ recognizedFiles: 2, duplicateFiles: 3, duplicateRows: 1 }), {
    message: "已导入 2 条费用。已去重 3 个票据文件，详见未导入原因。Excel 已跳过 1 行重复发票，详见未导入原因", warning: true,
  });
  const onlyDuplicates = expenseImportNotice({ duplicateFiles: 110 });
  assert.match(onlyDuplicates.message, /已去重 110 个票据文件/);
  assert.doesNotMatch(onlyDuplicates.message, /已导入|需补充|检查格式/);
});

test("blank invoice buyers default to the selected company and follow company changes", () => {
  const item = { buyerName: "", amount: 100, requiresInvoice: true };
  const initial = mergeInvoiceBuyerDefault(item, company);
  assert.equal(initial.buyerName, company);
  assert.equal(initial.buyerNameFromCompany, true);
  assert.equal(initial.amount, 100);
  assert.equal(item.buyerName, "", "defaulting should not mutate its input");
  assert.equal(mergeInvoiceBuyerDefault(initial, anotherCompany).buyerName, anotherCompany);
});

test("manual, imported, and saved invoice buyers are preserved when changing company", () => {
  for (const buyerName of [company, "原发票购买方"]) {
    const item = { buyerName, buyerNameFromCompany: false, requiresInvoice: true };
    assert.equal(mergeInvoiceBuyerDefault(item, anotherCompany).buyerName, buyerName);
    assert.equal(mergeInvoiceBuyerDefault({ buyerName }, anotherCompany).buyerName, buyerName);
  }
  assert.equal(mergeInvoiceBuyerDefault({ buyerName: "", requiresInvoice: false }, company).buyerName, "");
});

test("an OCR buyer replaces the default and stays pinned to the invoice even if it matched the previous company", () => {
  for (const buyerName of [company, "其他票面购买方"]) {
    const initial = mergeInvoiceBuyerDefault({ buyerName: "", requiresInvoice: true }, company);
    const recognized = mergeInvoiceRecognition(initial, { status: "recognized", fields: { buyerName } });
    assert.equal(recognized.buyerName, buyerName);
    assert.equal(recognized.buyerNameFromCompany, false);
    assert.equal(mergeInvoiceBuyerDefault(recognized, anotherCompany).buyerName, buyerName);
  }
});

test("missing or whitespace OCR buyers retain the company default", () => {
  const initial = mergeInvoiceBuyerDefault({ buyerName: "", requiresInvoice: true }, company);
  for (const fields of [{}, { buyerName: "   " }]) {
    const recognized = mergeInvoiceRecognition(initial, { status: "partial", fields });
    assert.equal(recognized.buyerName, company);
    assert.equal(mergeInvoiceBuyerDefault(recognized, anotherCompany).buyerName, anotherCompany);
  }
});

test("recognized invoice fields populate an expense line", () => {
  const item = { category: "其他", date: "2026-09-20", amount: "", invoiceAmount: 0, amountWithoutTax: 0, taxAmount: 0, invoiceType: "", invoiceNo: "", buyerName: "" };
  const merged = mergeInvoiceRecognition(item, {
    status: "recognized",
    confidence: 100,
    fields: {
      category: "餐费",
      invoiceDate: "2026-09-24",
      invoiceAmount: 1000,
      amountWithoutTax: 943.4,
      taxAmount: 56.6,
      invoiceType: "增值税专用发票",
      invoiceNo: "12345678901234567890",
      buyerName: "杭州迈杰教育科技有限公司",
      itemSummary: "餐饮服务",
    },
  }, { allowedCategories: ["其他", "餐费"] });

  assert.equal(merged.category, "餐费");
  assert.equal(merged.date, "2026-09-20", "OCR must preserve the manual occurrence date");
  assert.equal(merged.invoiceDate, "2026-09-24");
  assert.equal(merged.amount, 1000);
  assert.equal(merged.invoiceAmount, 1000);
  assert.equal(merged.amountWithoutTax, 943.4);
  assert.equal(merged.taxAmount, 56.6);
  assert.equal(merged.invoiceType, "增值税专用发票");
  assert.equal(merged.invoiceNo, "12345678901234567890");
  assert.equal(merged.buyerName, "杭州迈杰教育科技有限公司");
  assert.equal(merged.description, "餐饮服务");
  assert.equal(merged.recognitionStatus, "recognized");
});

test("empty recognition fields do not erase values already entered by the user", () => {
  const item = { category: "办公费", date: "2026-09-20", amount: 120, taxAmount: 6, invoiceNo: "MANUAL-1", buyerName: "现有抬头", description: "办公用品" };
  const merged = mergeInvoiceRecognition(item, { status: "partial", fields: {} }, { allowedCategories: ["办公费"] });

  assert.equal(merged.category, "办公费");
  assert.equal(merged.amount, 120);
  assert.equal(merged.invoiceNo, "MANUAL-1");
  assert.equal(merged.buyerName, "现有抬头");
  assert.equal(merged.recognitionStatus, "partial");
});

test("a recovered special title replaces the old ordinary type and its automatic tax evidence", () => {
  const merged = mergeInvoiceRecognition({
    invoiceNo: "26330000000000000001", invoiceType: "增值税电子普通发票", amount: 92.91,
    invoiceTaxMeta: { taxSource: "vat_rate_formula", netSource: "derived", otherTax: { invoiceType: "增值税电子普通发票", rate: "6", rateSource: "printed" } },
  }, {
    status: "recognized", warnings: [], missingFields: [], fields: {
      invoiceNo: "26330000000000000001", invoiceType: "增值税专用发票",
      invoiceAmount: 92.91, amountWithoutTax: 87.65, taxAmount: 5.26,
      invoiceTaxMeta: { taxSource: "printed", netSource: "printed", otherTax: { invoiceType: "增值税专用发票", rate: "6", rateSource: "printed" } },
    },
  }, { invoiceTaxRules: true });
  assert.equal(merged.invoiceType, "增值税专用发票");
  assert.equal(merged.invoiceTaxMeta.otherTax.invoiceType, "增值税专用发票");
  assert.equal(merged.invoiceTaxMeta.taxSource, "printed");
  assert.equal(merged.taxAmount, 5.26);
  assert.equal(merged.amount, 92.91);
});

test("an unresolved electronic title remains partial with the ticket-type warning", () => {
  const warning = "未能确认票种，请对照原始票据选择正确票种";
  const merged = mergeInvoiceRecognition({ invoiceType: "增值税电子普通发票" }, {
    status: "partial", warnings: [warning], fields: { invoiceType: "其他票据", invoiceAmount: 92.91 },
  }, { invoiceTaxRules: true });
  assert.equal(merged.invoiceType, "其他票据");
  assert.equal(merged.recognitionStatus, "partial");
  assert.equal(merged.recognized, false);
  assert.equal(merged.recognitionMessage, warning);
});

test("manual correction moves incomplete OCR entries to pending and completed entries to filled", () => {
  for (const recognitionStatus of ["partial", "failed", "recognized"]) {
    const source = { recognitionStatus, recognized: recognitionStatus === "recognized", invoiceNo: "", invoiceDate: "2026-10-09", invoiceType: "增值税电子普通发票", invoiceAmount: 100 };
    const incomplete = mergeInvoiceManualEdit(source);
    assert.equal(expenseRecognitionState(incomplete).value, "pending");
    assert.equal(source.recognitionStatus, recognitionStatus, "editing should not mutate its input");
    const completed = mergeInvoiceManualEdit({ ...incomplete, invoiceNo: "12345678" });
    assert.equal(expenseRecognitionState(completed).value, "filled");
    assert.equal(completed.recognized, false);
    assert.equal(expenseRecognitionState({ ...completed, invoiceNo: "" }).value, "pending");
    assert.deepEqual(expenseRecognitionFilterOptions([completed, incomplete]).map(({ value }) => value), ["all", "filled", "pending"]);
  }
});


test("OCR distinguishes a missing passenger tax from a printed zero and preserves an existing manual tax", () => {
  const item = { amount: "", invoiceAmount: "", amountWithoutTax: "", taxAmount: "" };
  const result = { status: "recognized", fields: { invoiceType: "铁路电子客票", invoiceAmount: 456, taxAmount: null, amountWithoutTax: null } };
  const missing = mergeInvoiceRecognition(item, result);
  assert.equal(missing.taxAmount, "");
  assert.equal(missing.amountWithoutTax, "");
  assert.equal(mergeInvoiceRecognition(item, { ...result, fields: { ...result.fields, taxAmount: 0 } }).taxAmount, 0);
  assert.equal(mergeInvoiceRecognition({ ...item, taxAmount: 37.65 }, result).taxAmount, 37.65);
});


test("OCR leaves occurrence dates unchanged unless desktop defaulting is enabled", () => {
  const initial = { date: "", invoiceDate: "" };
  const first = mergeInvoiceRecognition(initial, { status: "recognized", fields: { invoiceDate: "2026-09-24" } });
  assert.equal(first.date, "");
  assert.equal(first.invoiceDate, "2026-09-24");
  const edited = { ...first, date: "2026-09-20" };
  const repeated = mergeInvoiceRecognition(edited, { status: "recognized", fields: { invoiceDate: "2026-09-25" } });
  assert.equal(repeated.date, "2026-09-20");
  assert.equal(repeated.invoiceDate, "2026-09-25");
});

test("desktop OCR defaults to travel date, keeps issue dates separate and preserves manual dates", () => {
  const fields = { invoiceDate: "2026-10-30", invoiceTaxMeta: { travelDate: "2026-10-08" } };
  const first = mergeInvoiceRecognition({ date: "", invoiceDate: "" }, { status: "partial", fields }, { defaultExpenseDate: true });
  assert.equal(first.date, "2026-10-08");
  assert.equal(first.invoiceDate, "2026-10-30");
  assert.equal(mergeInvoiceRecognition({ date: "" }, { fields }).date, "", "mobile does not default dates");
  assert.equal(mergeInvoiceRecognition({ date: "" }, { fields: { invoiceDate: "2026-10-30" } }, { defaultExpenseDate: true }).date, "");
  const repeated = mergeInvoiceRecognition({ ...first, date: "2026-10-08" }, { status: "recognized", fields: { invoiceDate: "2026-10-11", invoiceTaxMeta: { travelDate: "2026-10-09" } } }, { defaultExpenseDate: true });
  assert.equal(repeated.date, "2026-10-08");
  assert.equal(repeated.invoiceDate, "2026-10-11");
});

test("expense date default accepts only valid travel dates and keeps existing and no-invoice values", () => {
  const blank = { date: "", invoiceDate: "2026-10-10", invoiceTaxMeta: { travelDate: "2026-10-08" }, requiresInvoice: true };
  assert.equal(mergeExpenseDateDefault(blank).date, "2026-10-08");
  assert.equal(blank.date, "", "the source is not mutated");
  for (const item of [
    { ...blank, date: "2026-10-08" }, { ...blank, requiresInvoice: false },
    { ...blank, category: "自驾油费补贴" },
    ...["", "unreadable", "2026-02-30", "2026-13-01"].map(travelDate => ({ ...blank, invoiceTaxMeta: { travelDate } })),
  ]) assert.equal(mergeExpenseDateDefault(item), item);
});


test("removing a receipt clears all invoice and tax context but preserves expense input", () => {
  const original = {
    id: 'kept', matterGroupId: 'trip', expenseAttribution: 'project', projectId: 'project',
    category: '火车', description: '手填说明', amount: 80, date: '2026-10-25', requiresInvoice: true,
    receiptFiles: [], supplementFiles: [{ name: '补充说明.pdf' }], routeFiles: [],
    invoiceNo: 'OLD', invoiceDate: '2026-11-01', invoiceType: '增值税专用发票', invoiceAmount: 106,
    taxAmount: 6, amountWithoutTax: 100, buyerName: '旧购买方', buyerNameFromCompany: true,
    invoiceTaxMeta: { travelDate: '2026-11-01', taxSource: 'manual', netSource: 'manual', railPaperConfirmed: true,
      formulaBlocked: true, otherTax: { invoiceType: '增值税专用发票', rate: '6', rateSource: 'manual', airTaxableNet: '100', domesticBusinessConfirmed: true } },
    recognized: true, recognitionStatus: 'recognized', recognitionConfidence: 99, recognitionMissingFields: ['old'], recognitionMessage: '旧提示',
    deductibleTax: 6, deductionStatus: '可抵扣', deductionStatusCode: 'deductible', deductionReason: '旧依据',
  };
  const cleared = clearInvoiceRecognition(original);
  for (const field of ['invoiceNo', 'invoiceDate', 'invoiceType', 'invoiceAmount', 'taxAmount', 'amountWithoutTax', 'buyerName', 'recognitionMessage', 'deductionStatus', 'deductionStatusCode', 'deductionReason']) assert.equal(cleared[field], '', field);
  assert.equal(cleared.recognized, false);
  assert.equal(cleared.recognitionConfidence, 0);
  assert.deepEqual(cleared.recognitionMissingFields, []);
  assert.equal(cleared.deductibleTax, 0);
  assert.equal(cleared.buyerNameFromCompany, false);
  assert.equal(cleared.invoiceTaxMeta.travelDate, '');
  assert.equal(cleared.invoiceTaxMeta.taxSource, '');
  assert.equal(cleared.invoiceTaxMeta.netSource, '');
  assert.equal(cleared.invoiceTaxMeta.formulaBlocked, false);
  assert.equal(cleared.invoiceTaxMeta.railPaperConfirmed, false);
  assert.equal(cleared.invoiceTaxMeta.otherTax.rate, '');
  assert.equal(cleared.invoiceTaxMeta.otherTax.domesticBusinessConfirmed, false);
  for (const field of ['id', 'matterGroupId', 'expenseAttribution', 'projectId', 'category', 'description', 'amount', 'date', 'requiresInvoice', 'receiptFiles', 'supplementFiles', 'routeFiles']) assert.equal(cleared[field], original[field], field);
  assert.equal(original.invoiceNo, 'OLD');
  const partial = mergeInvoiceRecognition(cleared, { status: 'partial', fields: { invoiceNo: 'NEW' } }, { invoiceTaxRules: true });
  assert.equal(partial.buyerName, ''); assert.equal(partial.invoiceDate, ''); assert.equal(partial.taxAmount, '');
  const next = mergeInvoiceRecognition(cleared, { status: 'recognized', fields: { invoiceNo: 'NEW', invoiceType: '铁路电子客票', invoiceAmount: 24 } }, { invoiceTaxRules: true });
  assert.equal(next.taxAmount, 1.98); assert.equal(next.amountWithoutTax, 22.02);
  assert.equal(next.invoiceTaxMeta.otherTax.rate, '', 'saving must explicitly replace old otherTax context');
});
