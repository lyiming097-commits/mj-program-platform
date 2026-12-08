// Keep the existing stored bank code so historical claims remain readable.
export const CASH_SUBJECT_OPTIONS = [
  { value: "cash", label: "现金" },
  { value: "mj-cmb", label: "CMB" },
];

export function cashSubjectError(value) {
  return CASH_SUBJECT_OPTIONS.some(option => option.value === value)
    ? "" : "请选择现金科目（现金或CMB）。";
}

export function claimCashSubjectLabel(claim) {
  const values = claim?.cashSubject ? [claim.cashSubject] : (claim?.items || []).map(item => item.cashSubject || "");
  const labels = [...new Set(values)].map(value => CASH_SUBJECT_OPTIONS.find(option => option.value === value)?.label || "待补充");
  return labels.join("、") || "待补充";
}

// Receipt obligation is independent of the category's tax/accounting rules.
export function invoiceReceiptRequired(item = {}) {
  if (item.cashSubject === "cash") return true;
  if (item.cashSubject === "mj-cmb") return false;
  return item.requiresInvoice !== false;
}

export function hasInvoiceData(item = {}) {
  return Boolean(item.receiptFiles?.length || String(item.invoiceNo || "").trim()
    || [item.invoiceAmount, item.taxAmount, item.deductibleTax, item.approvalAmounts?.deductibleTax].some(value => Number(value) > 0));
}

export function invoiceDetailsRequired(item = {}) {
  return item.requiresInvoice !== false && (invoiceReceiptRequired(item) || hasInvoiceData(item));
}

export function cashInvoiceCompatibilityError(items, version) {
  return version >= 1 || !items.some(item => item.cashSubject === "mj-cmb" && item.requiresInvoice !== false && !item.receiptFiles?.some(file => file.available !== false))
    ? "" : "CMB 无票申报需发布配套后端后使用，当前填写内容已保留。";
}
