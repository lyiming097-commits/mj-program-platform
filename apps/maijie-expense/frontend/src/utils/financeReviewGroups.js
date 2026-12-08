import { EXPENSE_FINANCE_COLUMNS, expenseCategoryFilterKey, expenseFinanceTotals } from "./expenseItemTable.js";
import { expenseAmountCents, isDepartmentExpense, selectedAccountingDepartments } from "./accountingDepartment.js";
import { invoiceDetailsRequired, invoiceReceiptRequired } from "./expenseCashSubject.js";
import { invoiceBuyerCheck } from "./invoiceBuyer.js";

export const FINANCE_REVIEW_SUMMARY_COLUMNS = [
  { key: "category", label: "费用类型", width: 148, grow: 1 },
  { key: "accountingSubject", label: "财务核算科目", width: 152, grow: 2 },
  { key: "date", label: "消费时间", width: 152, fixed: true },
  ...EXPENSE_FINANCE_COLUMNS.filter(column => column.money).map(column => ({
    ...column, width: 88, fixed: true,
  })),
  { key: "accountingBearers", label: "费用承担人", width: 200, fixed: true },
  { key: "receipts", label: "电子发票", width: 72, fixed: true },
  { key: "attachments", label: "附件", width: 56, fixed: true },
  { key: "remark", label: "备注", width: 128, grow: 2 },
  { key: "review", label: "已阅", width: 88, fixed: true },
];

// Reuse the application/approval field requirements for every finance view.
// Conditional invoice headings describe the currently displayed expenses.
export function financeReviewColumns(columns, entries, cashSubject = "") {
  const items = entries.map(({ item }) => ({ ...item, cashSubject: item.cashSubject || cashSubject }));
  return columns.map(column => ({ ...column, required: Boolean(column.required
    || EXPENSE_FINANCE_COLUMNS.find(field => field.key === column.key)?.required
    || items.some(item => {
      if (column.key === "receipts") return invoiceReceiptRequired(item);
      if (["invoice", "invoiceAmount", "originalInvoiceAmount"].includes(column.key)) return invoiceDetailsRequired(item);
      if (column.key === "buyerName") return invoiceBuyerCheck(item).required;
      if (column.key === "project") return item.expenseAttribution === "project";
      return false;
    })) }));
}

export function financeReviewEditColumn(item, column) {
  return column.key === "accountingBearers" && !isDepartmentExpense(item)
    ? { key: "project", label: "工程项目", required: true } : column;
}

export function financeReviewDateRange(entries) {
  const dates = entries.map(({ item }) => String(item.date || "").trim()).filter(Boolean).sort();
  return {
    label: !dates.length ? "未填写" : dates[0] === dates.at(-1) ? dates[0] : `${dates[0]} ～ ${dates.at(-1)}`,
    missing: entries.length - dates.length,
  };
}

export function isFinanceSummaryNode(nodeId) {
  return ["finance", "finance-review", "payment"].includes(nodeId);
}

export function isFinanceSummary(claim) {
  return isFinanceSummaryNode(claim?.currentNodeId)
    && claim.status === (claim.currentNodeId === "payment" ? "payment" : "finance");
}

// Aggregate within an expense type by the saved department/project and person,
// retaining separate rows for the same person under different cost owners.
export function financeReviewBearerTotals(entries, employees = []) {
  const employeeById = new Map(employees.map(person => [String(person.id ?? person.userId), person]));
  const totals = new Map();
  const text = value => String(value ?? "").trim();
  const identity = (id, name) => id ? ["id", text(id)] : ["name", text(name)];
  for (const { item } of entries) {
    const department = isDepartmentExpense(item), accounting = item.accountingDepartment || {};
    const teams = department ? selectedAccountingDepartments(item, employees) : [];
    const roster = (department ? accounting.bearers : item.projectBearers) || [];
    const people = new Map();
    for (const person of roster) {
      if (!person || (!text(person.id) && !text(person.name))) continue;
      const employee = employeeById.get(text(person.id));
      const personName = text(person.name || employee?.name) || "姓名未填写";
      const savedTeam = teams.find(team => text(team.id) === text(person.departmentId))
        || (!person.departmentId && teams.length === 1 ? teams[0] : null);
      const ownerId = department ? person.departmentId || savedTeam?.id || employee?.departmentId : item.projectId;
      const ownerName = department ? person.departmentName || savedTeam?.name || employee?.department : item.projectName;
      const key = JSON.stringify([department ? "department" : "project", identity(ownerId, ownerName), identity(person.id, personName)]);
      if (!people.has(key)) people.set(key, { key, owner: text(ownerName) || (department ? "未选择部门" : "未选择项目"),
        name: personName, cents: expenseAmountCents(person.amount), missing: person.amount == null || person.amount === "" });
    }
    const shares = [...people.values()];
    const total = expenseAmountCents(item.amount);
    // A sole bearer carries the reimbursement; multi-person department amounts
    // come from saved allocations. Project gaps follow the established equal split.
    if (shares.length === 1 && total !== null) shares[0].cents = total;
    else if (!department && total !== null && shares.every(row => row.missing || row.cents !== null)) {
      const entered = shares.reduce((sum, row) => sum + (row.cents ?? 0), 0);
      const missing = shares.filter(row => row.missing).sort((a, b) => a.key.localeCompare(b.key));
      if (entered <= total) missing.forEach((row, index) => {
        const remainder = total - entered;
        row.cents = Math.floor(remainder / missing.length) + (index < remainder % missing.length ? 1 : 0);
      });
    }
    if (!shares.length) {
      const owners = department ? teams.length ? teams : [{ name: accounting.name }] : [{ id: item.projectId, name: item.projectName }];
      for (const owner of owners) shares.push({
        key: JSON.stringify([department ? "department" : "project", identity(owner.id, owner.name), "unassigned"]),
        owner: text(owner.name) || (department ? "未选择部门" : "未选择项目"), name: "未选择承担人", cents: null,
      });
    }
    for (const share of shares) {
      if (!totals.has(share.key)) totals.set(share.key, { key: share.key, owner: share.owner, name: share.name,
        cents: 0, hasAmount: false, incomplete: false });
      const row = totals.get(share.key);
      if (share.cents === null) row.incomplete = true;
      else { row.cents += share.cents; row.hasAmount = true; }
    }
  }
  return [...totals.values()].map(({ cents, hasAmount, ...row }) => ({ ...row, amount: hasAmount ? cents / 100 : null }));
}

// Group the complete filtered list before pagination. Keep the original item
// identities and indices for edits, attachments, review marks and returns.
export function financeReviewGroups(entries, employees = []) {
  const groups = new Map();
  for (const entry of entries) {
    const key = expenseCategoryFilterKey(entry.item.category);
    if (!groups.has(key)) groups.set(key, { key, category: String(entry.item.category || "").trim() || "未分类", entries: [] });
    groups.get(key).entries.push(entry);
  }
  return [...groups.values()].map(group => ({
    ...group,
    totals: expenseFinanceTotals(group.entries.map(entry => entry.item)),
    bearers: financeReviewBearerTotals(group.entries, employees),
    dateRange: financeReviewDateRange(group.entries),
    receipts: group.entries.flatMap(({ item }) => item.receiptFiles || []),
    attachments: group.entries.flatMap(({ item }) => [...(item.routeFiles || []), ...(item.supplementFiles || [])]),
  }));
}

// Invoice face values remain distinct from accounting net and deductible tax.
// These fields match the existing invoice section in ExpenseLineItem.
export const FINANCE_REVIEW_INVOICE_COLUMNS = [
  { key: "sequence", label: "序号", width: 56 },
  { key: "invoice", label: "发票信息", width: 224 },
  { key: "invoiceDate", label: "开票日期", width: 112 },
  { key: "amount", label: "报销金额", width: 108, money: true, editKey: "amount" },
  { key: "invoiceAmount", label: "发票金额", width: 108, money: true, editKey: "originalInvoiceAmount" },
  { key: "amountWithoutTax", label: "发票不含税金额", width: 126, money: true },
  { key: "taxAmount", label: "发票税额", width: 100, money: true },
  { key: "deductibleTax", label: "抵扣税额", width: 108, money: true, editKey: "tax" },
  { key: "buyerName", label: "购买方名称", width: 200 },
  { key: "receipts", label: "电子发票", width: 100 },
  { key: "attachments", label: "附件", width: 80 },
  { key: "remark", label: "备注", width: 180, editKey: "remark" },
];
