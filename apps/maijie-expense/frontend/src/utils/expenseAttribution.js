export const EXPENSE_ATTRIBUTION_OPTIONS = [
  { value: "department", label: "部门费用" },
  { value: "after_sales", label: "售后费用" },
  { value: "project", label: "项目费用" },
];

export function expenseAttributionLabel(item) {
  const label = EXPENSE_ATTRIBUTION_OPTIONS.find(option => option.value === item.expenseAttribution)?.label || "";
  return label && item.expenseAttribution === "project" && item.projectName ? `${label} · ${item.projectName}` : label;
}

export function expenseAttributionCompatibilityError(items, savedItems, version) {
  return !(Number(version) >= 1) && [...items, ...(savedItems || [])].some(item => item.expenseAttribution || item.projectId)
    ? "费用归属目前仅供预览，正式启用后才能保存这些选择。请保留当前页面。" : "";
}

export function departmentExpenseLabel(department, manager) {
  return ["部门费用", department || "未分配部门", department ? manager || "未设置负责人" : ""].filter(Boolean).join(" · ");
}

export function flattenExpenseDepartments(rows, ancestors = [], parentId = "") {
  return rows.flatMap((row) => {
    const id = String(row.deptId || row.id);
    const path = [...ancestors, row.name];
    return [{
      id, name: row.name, path: path.join(" / "), parentId: String(row.parentDeptId ?? parentId),
      pinyin: String(row.pinyin || ""), pinyinInitials: String(row.pinyinInitials || ""),
      expenseEnabled: row.expenseEnabled !== false,
      managerIds: [...new Set((Array.isArray(row.managerUserIds) ? row.managerUserIds : [row.managerUserId])
        .map((value) => String(value ?? "").trim()).filter(Boolean))],
    }, ...flattenExpenseDepartments(row.children || [], path, id)];
  });
}

export function expenseDepartmentManager(departments, employees, departmentId) {
  const visited = new Set();
  while (departmentId && !visited.has(departmentId)) {
    visited.add(departmentId);
    const department = departments.find((item) => item.id === departmentId);
    if (!department) break;
    if (department.managerIds.length) {
      return department.managerIds.map((id) => employees.find((item) => item.id === id)).find(Boolean) || null;
    }
    departmentId = department.parentId;
  }
  return null;
}

export function expenseDepartmentId(departments, name, ...preferredIds) {
  const matches = departments.filter((item) => item.name === name);
  return preferredIds.map((id) => matches.find((item) => item.id === id)).find(Boolean)?.id
    || (matches.length === 1 ? matches[0].id : "");
}
