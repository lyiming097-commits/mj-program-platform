export const EXPENSE_PRINT_OPTIONS = Object.freeze([
  { value: "document", label: "打印单据", description: "仅报销单" },
  { value: "invoices", label: "打印单据附加发票", description: "报销单和电子发票" },
  { value: "all", label: "打印单据附加发票及附件", description: "报销单、电子发票和上传的附件证明" },
]);

export function expensePrintFiles(item = {}, scope = "all") {
  if (scope === "document") return [];
  if (scope === "invoices") return [...(item.receiptFiles || [])];
  if (scope === "all") return [...(item.receiptFiles || []), ...(item.supplementFiles || []), ...(item.routeFiles || [])];
  throw new RangeError("未知打印范围");
}

// Approval metadata supplies the signature/date fields; the printout has no history table.
export function printableApprovalHistory(comments = []) {
  return [...comments].filter(record => !["edit_item", "edit_basic"].includes(record.action)
    && !["修改费用", "修改基本信息", "修改报销基本信息", "修改报销"].includes(record.type))
    .sort((first, second) => (Date.parse(first.time) || 0) - (Date.parse(second.time) || 0));
}

class PrintAllocationError extends Error {
  constructor(message) {
    super(message);
    this.code = "EXPENSE_PRINT_ALLOCATION_INVALID";
  }
}

export function printExpenseAllocations(claim = {}) {
  const groups = new Map();
  let unassigned = 0;
  const add = (key, person, departmentName, cents) => {
    if (!groups.has(key)) groups.set(key, { key, name: person.name || "姓名未填写", departments: new Set(), cents: 0 });
    const row = groups.get(key);
    if (departmentName) row.departments.add(departmentName);
    row.cents += cents;
  };
  for (const [index, item] of (claim?.items || []).entries()) {
    const total = Math.round((Number(item.amount) || 0) * 100);
    const department = item.accountingDepartment;
    const project = item.expenseAttribution === "project";
    const selected = project ? item.projectBearers : department?.bearers;
    const roster = Array.isArray(selected) ? selected : [];
    const people = new Map();
    for (const person of roster) {
      const id = String(person?.id ?? "").trim(), name = String(person?.name ?? "").trim();
      if (id || name) {
        const departmentName = person.departmentName || (!project && department?.name) || "";
        const key = JSON.stringify(id ? ["id", id] : ["name", departmentName, name]);
        if (!people.has(key)) people.set(key, { person, departmentName });
      }
    }
    // One bearer carries the actual reimbursement, including historical snapshots
    // whose optional bearer amount was not updated when the reimbursement changed.
    if (people.size === 1) {
      const [key, { person, departmentName }] = [...people][0];
      add(key, person, departmentName, total);
      continue;
    }
    if (!people.size) { unassigned += total; continue; }
    const shares = [...people].sort(([a], [b]) => a.localeCompare(b)).map(([key, entry]) => ({ key, ...entry,
      cents: entry.person.amount == null || entry.person.amount === "" ? null : Math.round(Number(entry.person.amount) * 100) }));
    if (shares.some(row => row.cents !== null && (!Number.isSafeInteger(row.cents) || row.cents < 0))) {
      throw new PrintAllocationError(`第 ${index + 1} 条费用的承担金额无效，请核对后再打印。`);
    }
    const entered = shares.reduce((sum, row) => sum + (row.cents ?? 0), 0);
    if (entered > total) throw new PrintAllocationError(`第 ${index + 1} 条费用的承担金额合计超过报销金额，请核对后再打印。`);
    const missing = shares.filter(row => row.cents === null);
    const remaining = total - entered;
    missing.forEach((row, i) => { row.cents = Math.floor(remaining / missing.length) + (i < remaining % missing.length ? 1 : 0); });
    if (!missing.length) unassigned += remaining;
    for (const { key, person, departmentName, cents } of shares) add(key, person, departmentName, cents);
  }
  const rows = [...groups.values()].map(({ key, name, departments, cents }) => ({ key,
    label: [...departments, "承担人：" + name].join(" · "), amount: cents / 100 }));
  if (unassigned) rows.push({ key: "unassigned", label: "未分配金额", amount: unassigned / 100 });
  return rows;
}

export function groupExpensePrintItems(items = []) {
  const groups = new Map();
  for (const [index, item] of items.entries()) {
    const category = item.category || "未填写费用类型";
    if (!groups.has(category)) groups.set(category, { category, entries: [] });
    groups.get(category).entries.push({ item, index });
  }
  return [...groups.values()];
}

export function printExpenseTypeTotals(items = []) {
  return groupExpensePrintItems(items).map(({ category, entries }) => ({
    category,
    count: entries.length,
    amount: entries.reduce((total, { item }) => total + Math.round((Number(item.amount) || 0) * 100), 0) / 100,
    deductibleTax: entries.reduce((total, { item }) => total + Math.round((Number(item.deductibleTax) || 0) * 100), 0) / 100,
  }));
}

export function expenseTaxPrintFiles(item = {}, scope = "all") {
  return scope !== "document" && Number(item.deductibleTax) > 0 ? expensePrintFiles(item, "invoices") : [];
}
