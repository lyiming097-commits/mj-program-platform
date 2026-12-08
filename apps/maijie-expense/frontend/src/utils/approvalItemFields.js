import { selectedAccountingDepartments } from "./accountingDepartment.js";

export function bearerDepartmentsChanged(item, original = {}) {
  if (original.expenseAttribution === "after_sales" && item.expenseAttribution === "department") return true;
  const ids = row => selectedAccountingDepartments(row).map(team => team.id).sort();
  return JSON.stringify(ids(item)) !== JSON.stringify(ids(original));
}

const independentFields = Object.freeze({
  accountingSubject: "accountingSubject", matterGroup: "matterGroupId",
  description: "description", remark: "remark", date: "date", origin: "origin", destination: "destination",
});
const scopedFields = Object.freeze({ amount: "amount", originalInvoiceAmount: "invoiceAmount",
  amountWithoutTax: "amountWithoutTax", deductibleTax: "deductibleTax", net: "amountWithoutTax", tax: "deductibleTax",
  accountingBearers: "accountingDepartment", project: "projectId", distance: "distance", files: "files" });
export const receiptEditFields = ["invoiceType", "invoiceAmount", "invoiceNo", "invoiceDate", "buyerName", "buyerNameFromCompany",
  "taxAmount", "amountWithoutTax", "invoiceTaxMeta", "recognitionStatus", "recognitionConfidence", "recognitionMissingFields", "recognitionMessage"];

export function isIndependentApprovalField(field) { return Object.hasOwn(independentFields, field); }
export function isNewScopedApprovalField(field) { return Object.hasOwn(scopedFields, field); }
export function isScopedApprovalField(field) {
  return isIndependentApprovalField(field) || isNewScopedApprovalField(field) || field === "category" || field === "accountingDepartment";
}
export function approvalFieldPayload(item, field, original = {}) {
  if (field === "files") {
    const result = {};
    for (const key of ["receiptFiles", "supplementFiles", "routeFiles"]) {
      if (JSON.stringify(item[key] || []) !== JSON.stringify(original[key] || [])) result[key] = item[key] || [];
    }
    const receiptData = Object.fromEntries(receiptEditFields.filter(key => JSON.stringify(item[key]) !== JSON.stringify(original[key]))
      .map(key => [key, item[key] ?? null]));
    if (Object.keys(receiptData).length) { result.receiptData = receiptData; result.receiptFiles = item.receiptFiles || []; }
    return result;
  }
  if (["amountWithoutTax", "deductibleTax", "net", "tax"].includes(field)) {
    const key = scopedFields[field];
    return { [key]: item.approvalAmounts?.[key] ?? item[key] ?? 0 };
  }
  if (field === "accountingDepartment" && item.expenseAttribution === "department"
      && Array.isArray(item.accountingDepartment?.departments)) {
    return { expenseAttribution: "department", departments: item.accountingDepartment.departments.map(({ id }) => ({ id })),
      bearerIds: (item.accountingDepartment.bearers || []).map(person => person.id) };
  }
  if (field === "accountingBearers" && Array.isArray(item.accountingDepartment?.departments)) {
    return { accountingDepartment: {
      ...(bearerDepartmentsChanged(item, original) ? { departments: item.accountingDepartment.departments.map(({ id }) => ({ id })) } : {}),
      bearers: item.accountingDepartment.bearers || [],
    } };
  }
  const key = field === "accountingDepartment" ? "expenseAttribution"
    : field === "category" ? "category" : independentFields[field] || scopedFields[field];
  return key ? { [key]: item[key] ?? (field === "accountingBearers" ? null : "") } : item;
}
export function independentApprovalFieldError(item, field, line) {
  if (field === "description" && !item.description?.trim()) return `请填写第 ${line} 条费用的费用说明。`;
  if (field === "remark" && (typeof item.remark !== "string" || Array.from(item.remark.trim()).length > 500)) return `第 ${line} 条费用的备注须为不超过 500 字的文本。`;
  if (field === "date" && !item.date) return `请填写第 ${line} 条费用的费用发生日期。`;
  return "";
}
