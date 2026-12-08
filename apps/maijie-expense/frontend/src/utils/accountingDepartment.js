import { expenseDepartmentId, expenseDepartmentManager } from "./expenseAttribution.js";
import { formatCurrency } from "./formatters.js";

export function departmentSnapshot(department, departments, employees) {
  const manager = expenseDepartmentManager(departments, employees, department.id);
  return { id: department.id, name: department.name, path: department.path || department.name,
    managerId: manager?.id || "", managerName: manager?.name || "" };
}

export function isDepartmentExpense(item) {
  return ["department", "after_sales"].includes(item?.expenseAttribution);
}

export function hasExpenseOwnership(item) {
  return Boolean(expenseOwnershipValue(item));
}

export function hasExpenseBearers(item) {
  const people = item.expenseAttribution === "project" ? item.projectBearers : item.accountingDepartment?.bearers;
  return Boolean(people?.some(person => person.id));
}

// Compare integer cents so allocations such as 0.10 + 0.20 remain exact.
export function expenseAmountCents(value) {
  if (typeof value === "boolean" || value === null || value === undefined) return null;
  const match = String(value).trim().match(/^(\d{1,10})(?:\.(\d{1,2}))?$/);
  return match ? Number(match[1]) * 100 + Number((match[2] || "").padEnd(2, "0")) : null;
}

export function expenseBearerSelectionError(item) {
  if (!isDepartmentExpense(item)) return "";
  const accounting = item.accountingDepartment || {};
  const people = accounting.bearers || [];
  if (accounting.departments?.length === 0) return "请先选择归属部门。";
  if (!people.length) return "请选择费用承担人。";
  for (const department of accounting.departments || []) {
    if (!people.some(person => person.departmentId === department.id)) return `请为${department.name || department.id}选择费用承担人。`;
  }
  const chosen = new Set((accounting.departments || []).map(row => row.id));
  if (chosen.size && people.some(person => !chosen.has(person.departmentId))) return "费用承担人必须属于所选归属部门。";
  return "";
}

export function expenseBearerAllocationError(item) {
  if (!isDepartmentExpense(item)) return "";
  const selectionError = expenseBearerSelectionError(item);
  if (selectionError) return selectionError;
  const people = item.accountingDepartment?.bearers || [];
  const amounts = people.map(person => expenseAmountCents(person.amount));
  const invalid = amounts.indexOf(null);
  if (invalid !== -1) return `请填写${people[invalid].name || "费用承担人"}的有效承担金额（不小于 0，最多两位小数）。`;
  const expected = expenseAmountCents(item.amount);
  if (expected === null) return "请先填写有效的报销金额。";
  const actual = amounts.reduce((sum, value) => sum + value, 0);
  if (actual === expected) return "";
  return `承担金额合计 ${formatCurrency(actual / 100)}，必须等于报销金额 ${formatCurrency(expected / 100)}（${actual < expected ? "还差" : "超出"} ${formatCurrency(Math.abs(expected - actual) / 100)}）。`;
}

export function expenseOwnershipError(item, line) {
  if (!hasExpenseOwnership(item)) return `请选择第 ${line} 条费用的费用归属。`;
  if (item.expenseAttribution === "project" && !item.projectId) return `请选择第 ${line} 条费用的工程项目。`;
  if (isDepartmentExpense(item) && item.accountingDepartment?.departments?.length === 0) {
    return `请为第 ${line} 条费用选择归属部门。`;
  }
  if (hasExpenseBearers(item)) {
    const error = expenseBearerAllocationError(item);
    return error ? `第 ${line} 条费用：${error}` : "";
  }
  return item.expenseAttribution === "project" ? `第 ${line} 条费用的工程项目未配置费用承担人，请联系报销管理员。`
    : `请为第 ${line} 条费用选择至少一位费用承担人。`;
}

export function expenseOwnershipValue(item) {
  if (item?.expenseAttribution === "project") return "project";
  if (item?.expenseAttribution === "department" || item?.expenseAttribution === "after_sales" && item.accountingDepartment?.id) return "department";
  return "";
}

export function selectedAccountingDepartments(item, employees = []) {
  if (!isDepartmentExpense(item)) return [];
  const stored = item.accountingDepartment;
  if (Array.isArray(stored?.departments)) return stored.departments;
  const selected = new Map();
  if (stored?.id) selected.set(stored.id, { id: stored.id, name: stored.name });
  for (const person of stored?.bearers || []) {
    const employee = employees.find(employee => employee.id === person.id);
    const id = person.departmentId || employee?.departmentId;
    if (id && !selected.has(id)) selected.set(id, { id, name: person.departmentName || employee?.department });
  }
  return [...selected.values()];
}

export function expenseOwnershipLabel(item, employees = []) {
  const value = expenseOwnershipValue(item);
  if (value === "project") return "项目费用";
  if (value !== "department") return "";
  return selectedAccountingDepartments(item, employees).map(department => department.name).filter(Boolean).join("\n");
}

export function expenseOwnershipColumnWidth(items, employees, minimumWidth) {
  const maximumWidth = 112; // Long department names wrap within the compact column.
  return Math.min(maximumWidth, items.reduce((width, item) => {
    const names = expenseOwnershipLabel(item, employees).split("\n");
    return Math.max(width, ...names.map(name => name.length * 14 + 18));
  }, minimumWidth));
}

export function selectAccountingDepartments(item, departments, defaultBearer = null, employees = []) {
  const previousIds = (item.accountingDepartment?.bearers || []).map(person => person.id);
  const ids = new Set(departments.map(department => department.id));
  const bearers = (item.accountingDepartment?.bearers || []).filter(person => {
    const employee = employees.find(employee => employee.id === person.id);
    return ids.has(employee?.departmentId || person.departmentId || item.accountingDepartment?.id);
  }).map(person => {
    const employee = employees.find(employee => employee.id === person.id);
    const id = employee?.departmentId || person.departmentId || item.accountingDepartment?.id;
    return { ...person, departmentId: id,
      departmentName: departments.find(department => department.id === id)?.name || person.departmentName };
  });
  if (!bearers.length && ids.has(defaultBearer?.departmentId)) {
    bearers.push({ ...defaultBearer, amount: Number(item.amount) || 0 });
  }
  item.accountingDepartment = { departments: departments.map(({ id, name }) => ({ id, name })), bearers };
  defaultSingleExpenseBearer(item, previousIds);
}

// A department's picker changes only its own roster. Other departments (even
// those still awaiting people) and their allocations remain in the draft.
export function selectDepartmentBearers(item, departmentId, ids, departments, employees) {
  if (!isDepartmentExpense(item)) return;
  const teams = selectedAccountingDepartments(item, employees);
  if (!teams.some(team => team.id === departmentId)) return;
  const team = departments.find(team => team.id === departmentId && team.expenseEnabled !== false);
  const directory = new Map(employees.map(person => [person.id, person]));
  const previous = item.accountingDepartment?.bearers || [];
  const belongs = person => (directory.get(person.id)?.departmentId || person.departmentId || item.accountingDepartment?.id) === departmentId;
  const current = new Map(previous.filter(belongs).map(person => [person.id, person]));
  if (ids.some(id => !current.has(id) && (!team || directory.get(id)?.departmentId !== departmentId))) return;
  const selected = [...new Set(ids)].map(id => {
    const old = current.get(id), employee = directory.get(id);
    return old ? { ...old, departmentId, departmentName: team?.name || old.departmentName }
      : { id, name: employee.name, departmentId, departmentName: team.name, amount: null };
  });
  item.expenseAttribution = "department";
  const replacements = new Map(selected.map(person => [person.id, person]));
  const bearers = previous.flatMap(person => {
    if (!belongs(person)) return [person];
    const next = replacements.get(person.id);
    replacements.delete(person.id);
    return next ? [next] : [];
  });
  item.accountingDepartment = { departments: teams.map(team => ({ ...team })),
    bearers: [...bearers, ...replacements.values()] };
  selectAccountingDepartments(item, teams, null, employees);
  defaultSingleExpenseBearer(item, previous.map(person => person.id));
}

export function selectExpenseOwnershipPeople(item, ids, departments, employees) {
  if (!isDepartmentExpense(item)) return;
  const available = new Map(departments.filter(row => row.expenseEnabled !== false).map(row => [row.id, row]));
  const directory = new Map(employees.filter(person => available.has(person.departmentId)).map(person => [person.id, person]));
  const previous = new Map((item.accountingDepartment?.bearers || []).map(person => [person.id, person]));
  // Historical selections may be retained or removed; new choices must come
  // from the current authorized directory and an enabled department.
  if (ids.some(id => !directory.has(id) && !previous.has(id))) return;
  const bearers = [...new Set(ids)].map(id => {
    const employee = directory.get(id), old = previous.get(id);
    if (!employee) return { ...old };
    const team = available.get(employee.departmentId);
    return { id, name: employee.name, departmentId: team.id, departmentName: team.name, amount: old?.amount ?? null };
  });
  const historicalTeams = selectedAccountingDepartments(item, employees);
  const teams = new Map();
  for (const person of bearers) {
    const id = person.departmentId || item.accountingDepartment?.id;
    const name = person.departmentName || historicalTeams.find(team => team.id === id)?.name;
    if (id && !teams.has(id)) teams.set(id, { id, name: name || id });
  }
  item.expenseAttribution = "department";
  item.accountingDepartment = { departments: [...teams.values()], bearers };
  defaultSingleExpenseBearer(item, [...previous.keys()]);
}

// Fill a newly selected sole bearer, including when a multi-person roster is
// reduced to one. Remove that full default when expanding to multiple people;
// keep partial/manual allocations and unchanged rosters.
export function defaultSingleExpenseBearer(item, previousIds = []) {
  const bearers = item.accountingDepartment?.bearers || [];
  const cents = expenseAmountCents(item.amount);
  if (!isDepartmentExpense(item) || cents === null) return;
  if (bearers.length > 1 && previousIds.length === 1) {
    const previous = bearers.find(person => person.id === previousIds[0]);
    if (previous && expenseAmountCents(previous.amount) === cents) previous.amount = null;
  }
  if (bearers.length !== 1) return;
  const person = bearers[0];
  if (previousIds.length !== 1 || previousIds[0] !== person.id || person.amount == null || person.amount === "") {
    person.amount = cents / 100;
  }
}

export function defaultExpenseBearer(departments, employees, applicantDepartmentId) {
  const available = new Map(departments.filter(row => row.expenseEnabled !== false).map(row => [row.id, row]));
  const eligible = employees.filter(person => available.has(person.departmentId));
  const manager = expenseDepartmentManager(departments, eligible, applicantDepartmentId);
  if (!manager) return null;
  const department = available.get(manager.departmentId);
  return { id: manager.id, name: manager.name, departmentId: department.id, departmentName: department.name };
}

export function selectExpenseOwnership(item, value, defaultBearer = null) {
  if (!["department", "project"].includes(value)) return;
  if (item.expenseAttribution !== value) {
    const department = value === "department" && expenseOwnershipValue(item) === "department" ? item.accountingDepartment : null;
    Object.assign(item, { expenseAttribution: value, accountingDepartment: department,
      projectId: "", projectName: "", projectBearers: [] });
  }
  if (value === "department" && defaultBearer && !item.accountingDepartment?.bearers?.length) {
    const accounting = item.accountingDepartment;
    if (Array.isArray(accounting?.departments)) {
      selectAccountingDepartments(item, accounting.departments, defaultBearer);
    } else {
      item.accountingDepartment = { ...accounting, bearers: [{ ...defaultBearer, amount: Number(item.amount) || 0 }] };
    }
  }
}

export function syncFullExpenseBearer(item, previousAmount) {
  const previous = Number(previousAmount) || 0;
  const cents = expenseAmountCents(item.amount);
  if (cents === null) return;
  const next = cents / 100;
  const bearers = item.accountingDepartment?.bearers;
  const amount = bearers?.[0]?.amount;
  if (previous !== next && isDepartmentExpense(item) && bearers?.length === 1
      && (amount == null || amount === "" || Number(amount) === previous)) {
    bearers[0].amount = next;
  }
}

export function expenseBearerLabel(person, employee) {
  const department = person.departmentName || employee?.department || employee?.departmentName
    || employee?.departments?.find(row => row && typeof row === "object")?.name;
  return [department, person.name].filter(Boolean).join(" · ");
}

function bearerAllocationLabel(person, label = person.name, hideAmounts = false) {
  return hideAmounts || person.amount == null || person.amount === "" ? label : label + " " + formatCurrency(person.amount);
}

export function expenseDepartmentAllocations(item, employees = []) {
  if (expenseOwnershipValue(item) !== "department") return [];
  const teams = selectedAccountingDepartments(item, employees);
  if (!teams.length) return [];
  const groups = new Map(teams.map(team => [team.id, { id: team.id, name: team.name || "未填写", bearers: [] }]));
  const unassigned = { id: "", name: "未匹配部门", bearers: [] };
  const accounting = item.accountingDepartment;
  const legacyDepartment = Array.isArray(accounting?.departments) ? "" : accounting?.id;
  for (const person of accounting?.bearers || []) {
    const employee = employees.find(row => row.id === person.id);
    const departmentId = person.departmentId || employee?.departmentId || legacyDepartment;
    (groups.get(departmentId) || unassigned).bearers.push(bearerAllocationLabel(person));
  }
  return unassigned.bearers.length ? [...groups.values(), unassigned] : [...groups.values()];
}

export function accountingBearerLabels(item, employees = [], showDepartment = false, hideAmounts = false) {
  const labelFor = person => showDepartment
    ? expenseBearerLabel(person, employees.find(employee => String(employee.id ?? employee.userId) === String(person.id)))
    : person.name;
  let labels = [];
  if (item?.expenseAttribution === "project") labels = (item.projectBearers || []).map(labelFor);
  else if (isDepartmentExpense(item)) labels = (item.accountingDepartment?.bearers || []).map(person =>
    bearerAllocationLabel(person, labelFor(person), hideAmounts));
  return labels.join("、") ? labels : [isDepartmentExpense(item) ? "未选择" : "—"];
}

export function accountingBearersLabel(item, employees = []) {
  return accountingBearerLabels(item, employees).join("、");
}

export function accountingDepartmentFor(item, departments, employees, fallbackName = "", fallbackId = "") {
  if (!isDepartmentExpense(item)) return null;
  const stored = item.accountingDepartment;
  // Legacy after-sales attribution alone never identifies an actual department.
  if (item.expenseAttribution === "after_sales" && !stored?.id) return null;
  const id = stored?.id || expenseDepartmentId(departments, fallbackName, fallbackId);
  const department = departments.find(row => row.id === id);
  return department ? departmentSnapshot(department, departments, employees) : stored?.id ? stored
    : { id: "", name: fallbackName, managerName: "" };
}

export function accountingDepartmentLabel(department, attribution = "") {
  if (attribution === "after_sales") return department?.id ? "售后费用" : "";
  if (attribution === "project") return "项目费用";
  return department?.name ? [department.name, "承担人：" + (department.managerName || "未设置")].join(" · ") : "";
}

export function accountingDepartmentCompatibilityError(items, originals, version) {
  const rows = [...items, ...(originals || [])];
  if (Number(version) >= 4) return "";
  if (rows.some(item => Array.isArray(item.accountingDepartment?.departments))) {
    return "多选归属部门需发布配套后端后保存，当前选择已保留。";
  }
  if (Number(version) >= 3) return "";
  if (rows.some(item => item.accountingDepartment?.bearers?.length && !item.accountingDepartment.id)) {
    return "按承担人确认部门需要配套后端发布后才能保存，当前选择已保留。";
  }
  if (Number(version) >= 2) return "";
  if (rows.some(item => item.accountingDepartment?.bearers?.length)) {
    return "费用承担人多选需更新后端后才能保存，当前选择已保留。";
  }
  if (Number(version) >= 1) return "";
  const stored = new Map((originals || []).map(item => [String(item.id), item.accountingDepartment || null]));
  return items.some(item => JSON.stringify(item.accountingDepartment || null) !== JSON.stringify(stored.get(String(item.id)) || null))
    ? "核算部门与承担人的保存需要配套后端发布，当前选择已保留，请勿关闭页面。" : "";
}
