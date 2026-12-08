import { invoiceDetailsRequired } from "./expenseCashSubject.js";
import { NEW_TYPES, ROAD_WATER, BRIDGE_TOLL, otherFormula, normalizeOtherTax } from "./otherInvoiceTax.js";
import { RAIL_PAPER, normalizeTaxMeta, paperFormulaEligible } from "./railInvoiceTax.js";
export const INVOICE_TYPE_OPTIONS = [
  "增值税电子普通发票",
  "增值税专用发票",
  "铁路电子客票",
  RAIL_PAPER,
  "铁路电子客票（退票费）",
  "航空运输电子客票",
  "通行费电子普通发票",
  ...NEW_TYPES,
  "其他票据",
];

const DEDUCTIBLE_TYPES = new Set([...NEW_TYPES, RAIL_PAPER, "增值税专用发票", "铁路电子客票", "航空运输电子客票", "通行费电子普通发票"]);
import { NON_DEDUCTIBLE_CATEGORIES, expenseCalculationCategory } from "./expenseCategories.js";

function money(value) {
  const parsed = Number(value || 0);
  return Number.isFinite(parsed) ? Math.max(0, Math.round(parsed * 100) / 100) : 0;
}

export function optionalInvoiceMoney(value) {
  return value === null || value === undefined || String(value).trim() === "" ? null : money(value);
}

export function invoiceNetAmount(item) {
  const net = optionalInvoiceMoney(item.amountWithoutTax);
  const tax = optionalInvoiceMoney(item.taxAmount);
  const gross = optionalInvoiceMoney(item.invoiceAmount);
  return net ?? (normalizeTaxMeta(item.invoiceTaxMeta).netSource === "manual" || tax === null || gross === null ? null : money(gross - tax));
}

function companyKey(value) {
  return String(value || "")
    .replaceAll("有限责任公司", "有限公司")
    .replace(/[（）()\s]/g, "")
    .toUpperCase();
}

export function invoiceTypeForCategory(category, current = "") {
  if ([RAIL_PAPER, "铁路电子客票（退票费）"].includes(current)) return current;
  if (category === "飞机") return "航空运输电子客票";
  if (["火车", "高铁票"].includes(category)) return "铁路电子客票";
  if (["航空运输电子客票", "铁路电子客票"].includes(current)) return "增值税电子普通发票";
  if (INVOICE_TYPE_OPTIONS.includes(current)) return current;
  return "增值税电子普通发票";
}

export function evaluateInvoiceDeduction(item = {}, { company = "" } = {}) {
  const invoiceType = INVOICE_TYPE_OPTIONS.includes(item.invoiceType) ? item.invoiceType : invoiceTypeForCategory(expenseCalculationCategory(item));
  const invoiceAmount = money(item.invoiceAmount ?? item.amount);
  const taxAmount = optionalInvoiceMoney(item.taxAmount);
  const amountWithoutTax = invoiceNetAmount({ ...item, invoiceAmount });
  const base = { invoiceType, invoiceAmount, amountWithoutTax, taxAmount, deductibleTax: 0, statusCode: "non_deductible", status: "不可抵扣", reason: "该票据不属于当前自动抵扣范围", submissionError: "" };

  if (!invoiceDetailsRequired(item)) return { ...base, invoiceType: "", statusCode: "not_applicable", status: "不涉及抵扣", reason: "该费用无需发票" };
  const missingInvoice = [];
  if (!String(item.invoiceNo || "").trim()) missingInvoice.push("请填写发票号码");
  if (!invoiceType) missingInvoice.push("请选择票种");
  if (invoiceAmount <= 0) missingInvoice.push("发票价税合计需大于0");
  if (missingInvoice.length) {
    const reason = missingInvoice.join("；");
    return { ...base, statusCode: "pending", status: "待补充", reason, submissionError: invoiceType === "增值税专用发票" ? reason : "" };
  }
  // Validate the invoice buyer before usage rules so changing the category cannot hide a wrong title.
  if (invoiceType === "增值税专用发票") {
    if (!String(item.buyerName || "").trim()) {
      const reason = "增值税专票需要补充购买方名称";
      return { ...base, statusCode: "pending", status: "待补充", reason, submissionError: reason };
    }
    if (companyKey(item.buyerName) !== companyKey(company)) {
      const reason = "购买方名称与报销公司抬头不一致";
      return { ...base, reason, submissionError: reason };
    }
  }
  if (invoiceType === "铁路电子客票（退票费）") return { ...base, reason: "铁路退票费不按客票票价自动抵扣，可抵扣税额为0；如有其他抵扣凭证，请由财务核对" };
  if (!DEDUCTIBLE_TYPES.has(invoiceType)) return base;
  if (NON_DEDUCTIBLE_CATEGORIES.has(expenseCalculationCategory(item))) return { ...base, reason: "餐饮、招待、福利或娱乐等直接消费项目不抵扣" };
  const other = normalizeOtherTax(item.invoiceTaxMeta?.otherTax);
  if (item.invoiceTaxMeta?.otherTax && ["exempt", "non_taxable"].includes(other.rate)) return { ...base, reason: "免税或不征税票据不抵扣" };
  if (invoiceType === "通行费电子普通发票" && item.invoiceTaxMeta?.taxSource === "vat_rate_formula") return { ...base, statusCode: "pending", status: "待补充", reason: "通行费按票面列明税额抵扣，请核对并填写票面税额" };
  if (invoiceType === "航空运输电子客票" && item.invoiceTaxMeta?.otherTax) {
    const reason = item.invoiceTaxMeta.formulaBlocked
      ? "票面识别校验未通过，已暂停自动抵扣；请核对原始航空票据后重新识别"
      : !other.airElectronicConfirmed ? "请在税额计算依据中确认是否为数电航空电子行程单"
        : !other.domesticBusinessConfirmed ? "请在税额计算依据中确认本单位员工或劳务派遣员工的国内公务出行条件" : "";
    if (reason) return { ...base, statusCode: "pending", status: "待补充", reason };
  }
  const calculated = otherFormula(item, normalizeTaxMeta(item.invoiceTaxMeta));
  if (NEW_TYPES.includes(invoiceType) && !calculated) return { ...base, statusCode: "pending", status: "待补充", reason: invoiceType === ROAD_WATER ? "请核对实名信息、实际出行日期和国内公务出行条件" : "请核对为桥、闸通行费发票，财政票据不适用" };
  if (taxAmount === null) {
    const reason = invoiceType === RAIL_PAPER ? "税额未确认，请补充实名纸质客票及乘车日期信息，或按票面／查验结果填写" : invoiceType === "铁路电子客票" ? "税额未确认，请核对票种及票价，或按票面／查验结果填写" : "税额未确认，请按票面或查验结果填写";
    return { ...base, statusCode: "pending", status: "待补充", reason, submissionError: invoiceType === "增值税专用发票" ? reason : "" };
  }
  if (taxAmount === 0) return { ...base, reason: "已填写税额为0，可抵扣税额为0" };
  if (invoiceType === RAIL_PAPER && !paperFormulaEligible(item)) return { ...base, statusCode: "pending", status: "待补充", reason: "纸质客票的实名信息或乘车日期不满足自动抵扣条件，请由财务核对" };
  const missingTax = [];
  if (amountWithoutTax === null || amountWithoutTax <= 0) missingTax.push("发票不含税金额需大于0");
  if (missingTax.length) {
    const reason = missingTax.join("；");
    return { ...base, statusCode: "pending", status: "待补充", reason, submissionError: invoiceType === "增值税专用发票" ? reason : "" };
  }
  return { ...base, deductibleTax: Math.min(taxAmount, invoiceAmount, NEW_TYPES.includes(invoiceType) ? calculated.tax : invoiceAmount), statusCode: "deductible", status: "可抵扣", reason: "票种和税务字段满足自动抵扣规则，最终以财务审核为准" };
}

export function invoiceDeductionState(item, options) {
  const deduction = evaluateInvoiceDeduction(item, options);
  const needsAttention = deduction.statusCode === "pending" || Boolean(deduction.submissionError);
  const className = needsAttention ? "border-amber-200 bg-amber-50 text-amber-700"
    : deduction.statusCode === "deductible" ? "border-emerald-200 bg-emerald-50 text-emerald-700"
      : "border-slate-200 bg-slate-50 text-slate-600";
  return { ...deduction, needsAttention, className };
}
