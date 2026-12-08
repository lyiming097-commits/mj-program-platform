import { invoiceDetailsRequired, invoiceReceiptRequired } from "./expenseCashSubject.js";
import { isMileageCategory, recognizedExpenseCategory } from "./expenseCategories.js";
import { findInvoiceDuplicate } from "./invoiceDuplicates.js";
import { normalizeTaxMeta, reconcileInvoiceTax } from "./railInvoiceTax.js";
import { AIR, withAirConfirmationDefaults } from "./otherInvoiceTax.js";

function hasValue(value) {
  return value !== undefined && value !== null && value !== "";
}

export const EXPENSE_RECOGNITION_STATES = [
  ["filled", "票据信息已填写", "bg-emerald-50 text-emerald-700"],
  ["recognized", "识别完成", "bg-blue-50 text-blue-700"],
  ["partial", "部分识别", "bg-amber-50 text-amber-700"],
  ["pending", "待补充", "bg-amber-50 text-amber-700"],
  ["queued", "等待识别", "bg-slate-100 text-slate-600"],
  ["recognizing", "识别中", "bg-sky-50 text-sky-700"],
  ["failed", "识别失败", "bg-rose-50 text-rose-700"],
  ["not_required", "无需发票", "bg-slate-100 text-slate-600"],
].map(([value, label, className]) => ({ value, label, className }));
const recognitionStates = new Map(EXPENSE_RECOGNITION_STATES.map((state) => [state.value, state]));

export function expenseRecognitionState(item) {
  const code = item.requiresInvoice === false && invoiceReceiptRequired(item)
    ? (item.receiptFiles?.some(file => file.available !== false) ? "filled" : "pending")
    : !invoiceDetailsRequired(item) ? "not_required"
    : ["queued", "recognizing", "recognized", "failed", "partial"].includes(item.recognitionStatus) ? item.recognitionStatus
      : String(item.invoiceNo || "").trim() && item.invoiceDate && item.invoiceType && Number(item.invoiceAmount ?? item.amount) > 0 ? "filled" : "pending";
  return recognitionStates.get(code);
}

export function expenseRecognitionFilterOptions(items) {
  const present = new Set(items.map((item) => expenseRecognitionState(item).value));
  return [{ value: "all", label: "全部识别状态" },
    ...EXPENSE_RECOGNITION_STATES.filter((state) => present.has(state.value)).map(({ value, label }) => ({ value, label }))];
}

export function mergeInvoiceManualEdit(item) {
  return { ...item, recognitionStatus: "manual", recognized: false };
}

// Receipt-derived data must be cleared as a unit when its source is removed.
// Include empty otherTax so the server does not treat this as a legacy client
// that omitted the field and restore the previous receipt's tax context.
export function clearInvoiceRecognition(item) {
  return {
    ...item,
    invoiceNo: "", invoiceDate: "", invoiceType: "", invoiceAmount: "",
    taxAmount: "", amountWithoutTax: "", invoiceTaxMeta: normalizeTaxMeta({ otherTax: {} }),
    buyerName: "", buyerNameFromCompany: false,
    recognized: false, recognitionStatus: "idle", recognitionConfidence: 0,
    recognitionMissingFields: [], recognitionMessage: "",
    approvalAmounts: {}, deductibleTax: 0, deductionStatus: "", deductionStatusCode: "", deductionReason: "",
  };
}

export function expenseImportNotice({ importedRows = 0, recognizedFiles = 0, partialFiles = 0, failedFiles = 0, skippedFiles = 0, skippedRows = 0, duplicateFiles = 0, duplicateRows = 0 }) {
  const added = importedRows + recognizedFiles + partialFiles + failedFiles;
  const manual = partialFiles + failedFiles;
  const messages = [];
  if (added) messages.push(`已导入 ${added} 条费用`);
  if (manual) messages.push(`${manual} 条需补充，详见表格`);
  if (duplicateFiles) messages.push(`已去重 ${duplicateFiles} 个票据文件，详见未导入原因`);
  if (duplicateRows) messages.push(`Excel 已跳过 ${duplicateRows} 行重复发票，详见未导入原因`);
  if (skippedFiles) messages.push(`${skippedFiles} 个文件未导入，请检查格式或模板`);
  if (skippedRows) messages.push(`Excel 有 ${skippedRows} 行未导入，请检查填写内容`);
  return { message: messages.join("。"), warning: Boolean(manual || skippedFiles || skippedRows || duplicateFiles || duplicateRows) };
}

export function mergeInvoiceBuyerDefault(item, company, { enabled = true } = {}) {
  if (!enabled) return item;
  if (item.requiresInvoice === false || (String(item.buyerName || "").trim() && item.buyerNameFromCompany !== true)) return item;
  return { ...item, buyerName: String(company || "").trim(), buyerNameFromCompany: true };
}

export function mergeExpenseDateDefault(item) {
  if (item.date || item.requiresInvoice === false || isMileageCategory(item.category)) return item;
  const date = normalizeTaxMeta(item.invoiceTaxMeta).travelDate;
  const parsed = new Date(`${date}T00:00:00Z`);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== date) return item;
  return { ...item, date };
}

export function mergeInvoiceRecognition(item, result, { allowedCategories = [], defaultExpenseDate = false, invoiceTaxRules = false } = {}) {
  const fields = result?.fields || {};
  const next = {
    ...item,
    recognitionStatus: result?.status || "failed",
    recognitionConfidence: Number(result?.confidence || 0),
    recognitionMissingFields: Array.isArray(result?.missingFields) ? result.missingFields : [],
    recognitionMessage: Array.isArray(result?.warnings) ? result.warnings.join("；") : "",
    recognized: result?.status === "recognized",
  };
  if (hasValue(fields.invoiceNo)) next.invoiceNo = String(fields.invoiceNo).trim();
  if (hasValue(fields.invoiceDate)) next.invoiceDate = String(fields.invoiceDate);
  if (hasValue(fields.invoiceAmount) && Number(fields.invoiceAmount) > 0) {
    next.invoiceAmount = Number(fields.invoiceAmount);
    if (!Number(next.amount || 0)) next.amount = Number(fields.invoiceAmount);
  }
  const existingMeta = normalizeTaxMeta(item.invoiceTaxMeta);
  for (const [field, source] of [["taxAmount", "taxSource"], ["amountWithoutTax", "netSource"]]) {
    if (!existingMeta[source] && item.recognitionStatus === "manual" && hasValue(item[field])) existingMeta[source] = "manual";
  }
  const recognizedMeta = normalizeTaxMeta({ otherTax: {}, ...fields.invoiceTaxMeta });
  if (invoiceTaxRules) next.invoiceTaxMeta = { ...recognizedMeta, travelDate: recognizedMeta.travelDate || existingMeta.travelDate, taxSource: existingMeta.taxSource, netSource: existingMeta.netSource };
  // A retry of the same receipt retains a rate explicitly checked by the user.
  // A different invoice must never inherit the old receipt's rate or confirmations.
  if (invoiceTaxRules && existingMeta.otherTax?.rateSource === "manual" && fields.invoiceNo && fields.invoiceNo === item.invoiceNo && fields.invoiceType === item.invoiceType) {
    next.invoiceTaxMeta.otherTax = { ...(recognizedMeta.otherTax || {}), invoiceType: item.invoiceType, rate: existingMeta.otherTax.rate, rateSource: "manual" };
  }
  if (invoiceTaxRules && fields.invoiceType === AIR) {
    const sameInvoice = fields.invoiceNo && fields.invoiceNo === item.invoiceNo && item.invoiceType === AIR;
    next.invoiceTaxMeta.otherTax = withAirConfirmationDefaults(
      { ...next.invoiceTaxMeta.otherTax, invoiceType: AIR }, sameInvoice ? existingMeta.otherTax : undefined,
    );
  }
  for (const [field, source] of [["amountWithoutTax", "netSource"], ["taxAmount", "taxSource"]]) {
    if (existingMeta[source] === "manual") continue;
    if (hasValue(fields[field]) && Number(fields[field]) >= 0) {
      next[field] = Number(fields[field]);
      if (invoiceTaxRules) next.invoiceTaxMeta[source] = recognizedMeta[source] || "printed";
    }
  }
  if (invoiceTaxRules && (result?.warnings || []).some(warning => /红字|负数|停止自动填写/.test(warning))) next.invoiceTaxMeta.formulaBlocked = true;
  if (hasValue(fields.invoiceType)) next.invoiceType = String(fields.invoiceType).trim();
  const buyerName = String(fields.buyerName || "").trim();
  if (buyerName) {
    next.buyerName = buyerName;
    next.buyerNameFromCompany = false;
  }
  if (hasValue(fields.itemSummary)) next.description = String(fields.itemSummary).trim();
  const recognizedCategory = recognizedExpenseCategory(fields, allowedCategories);
  if (recognizedCategory) next.category = recognizedCategory;
  if (!item.category && !item.calculationCategory && recognizedCategory) next.calculationCategory = recognizedCategory;
  const merged = invoiceTaxRules ? reconcileInvoiceTax(next) : next;
  // Date defaults are independent of tax-rule support; do not copy issue dates.
  return defaultExpenseDate ? { ...merged, date: mergeExpenseDateDefault({ ...merged, invoiceTaxMeta: next.invoiceTaxMeta || recognizedMeta }).date } : merged;
}

export function mergeReplacementInvoice(current, result, items, options) {
  if (result?.status === "failed" || (current.invoiceNo && !result?.fields?.invoiceNo)) {
    throw new Error("未能识别出完整票据信息，请使用更清晰的原始票据重新识别");
  }
  const previousNo = String(current.invoiceNo || "").trim();
  const recognizedNo = String(result?.fields?.invoiceNo || "").trim();
  const source = previousNo && recognizedNo && previousNo !== recognizedNo ? clearInvoiceRecognition(current) : current;
  const next = mergeInvoiceRecognition(source, result, options);
  next.category = current.category || next.category;
  next.description = current.description || next.description;
  const duplicate = findInvoiceDuplicate(items.map(row => row === current ? next : row), next);
  if (duplicate >= 0) throw new Error(`识别出的发票与第 ${duplicate + 1} 条费用重复，本次未替换票据信息`);
  return next;
}
