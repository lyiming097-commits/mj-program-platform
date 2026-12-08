import { expenseCalculationCategory } from "./expenseCategories.js";
import { formatCurrency } from "./formatters.js";
import { optionalInvoiceMoney } from "./invoiceTax.js";

const CLAIM_AMOUNT_WIDTH = 87;
const OWNERSHIP_COLUMN_WIDTH = 84;

export const EXPENSE_FINANCE_COLUMNS = [
  { key: "matterGroup", label: "事项分组", width: 145 },
  { key: "description", label: "费用说明", width: 183, grow: 4, required: true },
  { key: "date", label: "费用发生日期", width: 112, fixed: true, required: true },
  { key: "category", label: "费用类型", width: 136, fixed: true, required: true },
  { key: "accountingSubject", label: "财务核算科目", width: 175 },
  { key: "amount", label: "报销金额", width: CLAIM_AMOUNT_WIDTH, money: true, fixed: true, required: true },
  { key: "net", label: "不含税价", width: 87, money: true, fixed: true },
  { key: "tax", label: "抵扣税额", width: 87, money: true, fixed: true },
  { key: "originalInvoiceAmount", label: "发票金额", width: CLAIM_AMOUNT_WIDTH, money: true, fixed: true },
  { key: "accountingDepartment", label: "费用归属", width: OWNERSHIP_COLUMN_WIDTH, fixed: true, required: true },
  { key: "accountingBearers", label: "费用承担人", width: OWNERSHIP_COLUMN_WIDTH, fixed: true, required: true },
  { key: "project", label: "工程项目", width: 158 },
];

export const EXPENSE_DETAILS_COLUMN = { key: "actions", label: "详情", width: 60, fixed: true };

export const EXPENSE_FILE_COLUMNS = [
  { key: "receipts", label: "电子发票", width: 96, fixed: true },
  { key: "attachments", label: "附件", width: 64, fixed: true },
];

export const EXPENSE_APPROVAL_MONEY_FIELDS = { net: "amountWithoutTax", tax: "deductibleTax", invoiceAmount: "invoiceAmount" };

export function canEditExpenseFinanceAmount(item, key) {
  if (key === "net" || key === "amountWithoutTax") return false;
  return item.requiresInvoice !== false || !["originalInvoiceAmount", "tax"].includes(key);
}

// Untouched accounting net uses reimbursement and effective deduction.
// Invoice net and legacy approvalAmounts.amountWithoutTax remain separate.
export function expenseNetAmount(amount, deductibleTax = 0) {
  const cents = value => Math.round(Number(value || 0) * 100);
  return (cents(amount) - cents(deductibleTax)) / 100;
}

export function approvalAmountFor(item, field) {
  if (field === "amountWithoutTax") return item.accountingNetAmountOverride ?? expenseNetAmount(item.amount, approvalAmountFor(item, "deductibleTax"));
  if (item.requiresInvoice === false) return field === "deductibleTax" ? 0 : item.amount;
  const audited = item.approvalAmounts?.[field];
  return audited ?? item[field];
}

export function defaultExpenseAccountingSubject(category, defaults) {
  return Object.hasOwn(defaults, category) ? defaults[category] : "";
}

export function expenseAccountingSubject(item, defaults) {
  // Defaults are applied when a category is selected, never as a display-only value.
  return item.accountingSubject || "";
}

export function expenseAccountingDepartment(attribution, department) {
  if (attribution === "after_sales") return "售后部";
  return attribution === "department" && department ? `${department}（部门费用）` : "";
}

export function accountingInvoiceAmount(item, value) {
  if (item.requiresInvoice === false) value = item.amount;
  return value === null || value === undefined || value === "" ? "未填写" : formatCurrency(value);
}

// Original receipt values must stay distinct from the editable accounting gross.
function expenseFinanceAmount(item, key) {
  if (key === "originalInvoiceAmount" && item.requiresInvoice === false) return null;
  return key === "amount" ? item.amount : key === "originalInvoiceAmount" ? item.invoiceAmount
    : approvalAmountFor(item, EXPENSE_APPROVAL_MONEY_FIELDS[key]);
}

export function expenseFinanceAmountLabel(item, key) {
  if (key === "originalInvoiceAmount" && item.requiresInvoice === false) return "—";
  const amount = expenseFinanceAmount(item, key);
  if (key === "tax") return formatCurrency(amount);
  return amount === null || amount === undefined || amount === "" ? "未填写" : formatCurrency(amount);
}

export function expenseFinanceTotals(items) {
  return Object.fromEntries(EXPENSE_FINANCE_COLUMNS.filter(column => column.money).map(({ key }) => {
    const cents = items.reduce((total, item) => {
      const value = Number(expenseFinanceAmount(item, key));
      return total + (Number.isFinite(value) ? Math.round(value * 100) : 0);
    }, 0);
    return [key, cents / 100];
  }));
}

export function expenseInvoiceSurplusLabel(item) {
  if (item.requiresInvoice === false) return "";
  const invoice = optionalInvoiceMoney(item.invoiceAmount);
  const reimbursement = optionalInvoiceMoney(item.amount);
  if (invoice === null || reimbursement === null || invoice <= reimbursement) return "";
  return "(余:" + (invoice - reimbursement).toFixed(2) + ")";
}

// Shared business columns for the application and approval expense tables.
export const EXPENSE_ITEM_COLUMNS = [
  { key: "matterGroup", label: "事项分组", width: 116, grow: 1.5 },
  { key: "description", label: "费用说明", width: 140, grow: 4, required: true },
  { key: "attribution", label: "费用归属", width: 116, grow: 1.5 },
  { key: "category", label: "费用类型", width: 88, fixed: true, required: true },
  { key: "date", label: "费用发生日期", width: 112, fixed: true },
  { key: "amount", label: "报销金额", width: 72, money: true, fixed: true },
  { key: "invoiceAmount", label: "发票金额", width: 72, money: true, fixed: true },
  { key: "tax", label: "可抵扣税额", width: 96, money: true, fixed: true },
  { key: "invoice", label: "发票信息", width: 112 },
  { key: "attachments", label: "对应附件", width: 60 },
];

// Keep dates, amounts and actions compact; give long descriptions most of the
// extra space without increasing the table's minimum width.
export function expenseColumnStyle(column, columns, tableWidth = 0) {
  const baseWidth = columns.reduce((sum, entry) => sum + entry.width, 0);
  const growTotal = columns.filter(entry => !entry.fixed).reduce((sum, entry) => sum + (entry.grow || 1), 0);
  const surplus = Math.max(0, tableWidth - baseWidth);
  return { width: `${column.width + (column.fixed || !growTotal ? 0 : surplus * (column.grow || 1) / growTotal)}px` };
}

export function expenseAccountingSubjectFilterKey(subject) {
  return "subject:" + subject;
}

export function expenseAccountingSubjectOptionsFor(subjects) {
  return [...new Set(subjects)].map(subject => ({
    value: expenseAccountingSubjectFilterKey(subject),
    label: subject || "未填写",
  }));
}

export function expenseCategoryFilterKey(category) {
  return "category:" + String(category || "").trim();
}

export function expenseCategoryOptionsFor(items) {
  const names = new Set(items.map(item => String(item.category || "").trim()));
  return [...names].map(name => ({ value: expenseCategoryFilterKey(name), label: name || "未分类" }));
}

export function sortExpenseEntries(entries, order, matterGroups = null) {
  if (order === "none" && !matterGroups) return entries;
  const groupOrder = new Map((matterGroups || []).map((group, index) => [group.id, index]));
  // Keep even unknown legacy group IDs together, ahead of unassigned expenses.
  if (matterGroups) entries.forEach(({ item }) => {
    if (item.matterGroupId && !groupOrder.has(item.matterGroupId)) groupOrder.set(item.matterGroupId, groupOrder.size);
  });
  const groupRank = item => groupOrder.get(item.matterGroupId) ?? groupOrder.size;
  const direction = order === "ascending" ? 1 : -1;
  return [...entries].sort((left, right) => {
    const groupDifference = matterGroups ? groupRank(left.item) - groupRank(right.item) : 0;
    if (groupDifference) return groupDifference;
    if (order === "none") return left.index - right.index;
    const leftDate = Date.parse(left.item.date || ""), rightDate = Date.parse(right.item.date || "");
    const leftMissing = !Number.isFinite(leftDate), rightMissing = !Number.isFinite(rightDate);
    if (leftMissing !== rightMissing) return leftMissing ? 1 : -1;
    return (leftMissing ? 0 : (leftDate - rightDate) * direction) || left.index - right.index;
  });
}

// Use the complete displayed order, including filtered-out rows, so switching
// from date sorting to manual ordering preserves every expense and its fields.
export function moveExpenseEntry(entries, sourceId, targetId, placement = "before") {
  const source = entries.findIndex(({ item }) => item.id === sourceId);
  const target = entries.findIndex(({ item }) => item.id === targetId);
  if (source < 0 || target < 0 || source === target
    || (entries[source].item.matterGroupId || "") !== (entries[target].item.matterGroupId || "")) return null;
  const result = [...entries];
  const [entry] = result.splice(source, 1);
  const destination = result.findIndex(({ item }) => item.id === targetId);
  result.splice(destination + (placement === "after" ? 1 : 0), 0, entry);
  return result.every((row, index) => row === entries[index]) ? null : result;
}
