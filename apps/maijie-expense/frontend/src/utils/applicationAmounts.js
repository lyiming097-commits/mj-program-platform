import { syncFullExpenseBearer } from "./accountingDepartment.js";
import { approvalAmountFor, expenseNetAmount } from "./expenseItemTable.js";
import { evaluateInvoiceDeduction } from "./invoiceTax.js";

const fields = { amountWithoutTax: "不含税价", deductibleTax: "抵扣税额", invoiceAmount: "价税合计" };
const receiptGrossWasEntered = new WeakMap();

export function applicationAmountFor(item, field, company = "") {
  const zeroIfEmpty = value => value == null || value === "" ? 0 : value;
  if (field === "amountWithoutTax") return item.accountingNetAmountOverride ?? expenseNetAmount(item.amount,
    item.requiresInvoice === false ? 0 : applicationAmountFor(item, "deductibleTax", company));
  if (field === "amount") return zeroIfEmpty(item.amount);
  if (field === "originalInvoiceAmount") return zeroIfEmpty(item.invoiceAmount);
  if (field === "deductibleTax" && item.requiresInvoice === false) return zeroIfEmpty(item.deductibleTax);
  if (field === "deductibleTax" && item.requiresInvoice !== false && item.approvalAmounts?.[field] == null) {
    return zeroIfEmpty(evaluateInvoiceDeduction(item, { company }).deductibleTax);
  }
  return zeroIfEmpty(approvalAmountFor(item, field));
}

export function changeApplicationAmount(item, field, value) {
  if (field !== "amount" && field !== "originalInvoiceAmount" && !Object.hasOwn(fields, field)) return;
  const amount = value == null || value === "" ? 0 : Number(value);
  if (field === "amountWithoutTax") {
    item.accountingNetAmountOverride = amount;
    return;
  }
  if (field === "originalInvoiceAmount") {
    item.invoiceAmount = amount;
    if (item.requiresInvoice !== false && Object.keys(item.approvalAmounts || {}).length) {
      if (!receiptGrossWasEntered.has(item)) receiptGrossWasEntered.set(item, Object.hasOwn(item.approvalAmounts, "invoiceAmount"));
      const entered = { ...item.approvalAmounts };
      delete entered.invoiceAmount;
      // Keep entered net/tax values when the API reconciles a changed receipt.
      // Change the redundant gross key's presence relative to the saved request;
      // the server strips it when equal to the receipt. Remember across keystrokes.
      item.approvalAmounts = amount > 0 && !receiptGrossWasEntered.get(item) ? { ...entered, invoiceAmount: amount } : entered;
    }
    return;
  }
  if (field === "amount") {
    const previousAmount = item.amount;
    item.amount = amount;
    syncFullExpenseBearer(item, previousAmount);
    return;
  }
  if (item.requiresInvoice === false) {
    if (field === "deductibleTax") item.deductibleTax = amount;
    else item.amount = amount;
    return;
  }
  item.approvalAmounts = { ...item.approvalAmounts, [field]: amount };
  // The application table's gross amount is the entered reimbursement amount.
  if (field === "invoiceAmount") item.amount = amount;
}

export function applicationAmountsError(items, company = "") {
  for (const [index, item] of items.entries()) {
    const prefix = `第 ${index + 1} 条费用：`;
    if (item.accountingNetAmountOverride != null) {
      const value = item.accountingNetAmountOverride, amount = Number(value);
      if (value === "" || typeof value === "boolean" || !Number.isFinite(amount) || amount < 0 || amount > 9999999999.99) {
        return `${prefix}不含税价必须填写有效金额。`;
      }
    }
    for (const [field, label] of [["amount", "报销金额"], ["originalInvoiceAmount", "发票金额"], ["deductibleTax", "抵扣税额"]]) {
      const value = applicationAmountFor(item, field, company), amount = Number(value);
      if (typeof value === "boolean" || !Number.isFinite(amount) || amount < 0 || amount > 9999999999.99) {
        return `${prefix}${label}必须填写有效金额。`;
      }
    }
    if (item.requiresInvoice === false) {
      if (Number(applicationAmountFor(item, "originalInvoiceAmount")) !== 0) return `${prefix}无需发票的费用，发票金额应为 0。`;
      if (Number(applicationAmountFor(item, "deductibleTax")) !== 0) return `${prefix}无需发票的费用，抵扣税额应为 0。`;
      continue;
    }
    const cents = field => Math.round(Number(applicationAmountFor(item, field, company)) * 100);
    if (cents("deductibleTax") > cents("amount")) return `${prefix}抵扣税额不能超过报销金额。`;
    if (!Object.keys(item.approvalAmounts || {}).length) continue;
    for (const [field, value] of Object.entries(item.approvalAmounts)) {
      const amount = Number(value);
      if (!Object.hasOwn(fields, field) || value == null || value === "" || typeof value === "boolean"
        || !Number.isFinite(amount) || amount < 0 || amount > 9999999999.99 || field === "invoiceAmount" && amount === 0) {
        return `${prefix}${fields[field] || "核算金额"}必须填写有效金额。`;
      }
    }
    const gross = cents("invoiceAmount");
    if (Math.round(Number(item.amount) * 100) > gross) return `${prefix}报销金额不能超过价税合计。`;
  }
  return "";
}

export function applicationAmountsCompatibilityError(items, originals = [], version = 0) {
  const byId = new Map(originals.map(item => [String(item.stableId || item.id), item]));
  if (version < 2 && items.some(item => (item.accountingNetAmountOverride ?? null)
    !== (byId.get(String(item.stableId || item.id))?.accountingNetAmountOverride ?? null))) {
    return "不含税价的编辑已更新预览，配套后端发布后可保存；请保留当前页面。";
  }
  if (version >= 1) return "";
  const snapshot = item => JSON.stringify(Object.entries(item?.approvalAmounts || {}).sort());
  return items.some(item => snapshot(item) !== snapshot(byId.get(String(item.stableId || item.id))))
    ? "申报核算金额的编辑已更新预览，配套后端发布后可保存；请保留当前页面。" : "";
}
