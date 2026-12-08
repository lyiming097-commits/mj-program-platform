import { isExternalPersonId } from "../../data/business-person.js";

export const EXTERNAL_DEPARTMENT = { value: "virtual:external", label: "外部人员", order: Number.MAX_SAFE_INTEGER - 1 };
export const UNASSIGNED_DEPARTMENT = { value: "virtual:unassigned", label: "未指定部门", order: Number.MAX_SAFE_INTEGER };
export const VIRTUAL_DEPARTMENTS = [EXTERNAL_DEPARTMENT, UNASSIGNED_DEPARTMENT];

function assignDepartmentLabels(rows, byValue) {
  const nameCounts = new Map();
  rows.forEach((row) => nameCounts.set(row.name, (nameCounts.get(row.name) || 0) + 1));
  const contextDepth = new Map();
  const idFallback = new Set();
  rows.forEach((row) => { row.label = row.name; });

  for (let pass = 0; pass < rows.length; pass += 1) {
    const labelCounts = new Map();
    rows.forEach((row) => labelCounts.set(row.label, (labelCounts.get(row.label) || 0) + 1));
    const collisions = rows.filter((row) => labelCounts.get(row.label) > 1);
    if (!collisions.length) break;

    let changed = false;
    collisions.forEach((row) => {
      if (nameCounts.get(row.name) < 2 || idFallback.has(row.value)) return;
      const depth = contextDepth.get(row.value) || 0;
      if (depth < row.ancestors.length) {
        const nextDepth = depth + 1;
        const context = row.ancestors.slice(-nextDepth)
          .map((value) => byValue.get(value)?.name).filter(Boolean).join(" / ");
        contextDepth.set(row.value, nextDepth);
        row.label = `${row.name}（${context}）`;
      } else {
        const context = byValue.get(row.ancestors.at(-1))?.name || "";
        row.label = `${row.name}（${context ? `${context} · ` : ""}${row.id}）`;
        idFallback.add(row.value);
      }
      changed = true;
    });
    if (!changed) break;
  }
}

export function buildTaskDepartmentIndex(tree = []) {
  const rows = [];
  const byValue = new Map();
  function visit(items, ancestors = []) {
    for (const item of items) {
      const id = String(item.deptId ?? "").trim();
      const value = `dept:${id}`;
      if (!id || byValue.has(value)) continue;
      const name = String(item.name || id);
      const row = { ...item, id, value, name, ancestors, depth: ancestors.length, order: rows.length,
        path: [...ancestors.map((key) => byValue.get(key).name), name].join(" / "), children: [] };
      byValue.set(value, row);
      rows.push(row);
      visit(item.children || [], [...ancestors, value]);
      row.children = (item.children || []).map((child) => `dept:${String(child.deptId ?? "").trim()}`)
        .filter((key) => byValue.get(key)?.ancestors.at(-1) === value);
    }
  }
  visit(tree);
  assignDepartmentLabels(rows, byValue);
  return { rows, byValue };
}

export function normalizedDepartmentSelection(values, index) {
  const selected = [...new Set(values.map(String))];
  return selected.filter((value) => !index.byValue.get(value)?.ancestors.some((parent) => selected.includes(parent)));
}

export function inheritedDepartmentSelection(value, values, index) {
  return index.byValue.get(value)?.ancestors.some((parent) => values.includes(parent)) || false;
}

export function toggleDepartmentSelection(value, values, index) {
  if (inheritedDepartmentSelection(value, values, index)) return values;
  return normalizedDepartmentSelection(values.includes(value) ? values.filter((key) => key !== value) : [...values, value], index);
}

export function resolveTaskDepartment(task, employeesById, index, selected = []) {
  const userId = String(task.assigneeUserId || "").trim();
  const employee = employeesById.get(userId);
  const allows = (value) => !selected.length || selected.includes(value)
    || index.byValue.get(value)?.ancestors.some((parent) => selected.includes(parent));
  if (isExternalPersonId(userId) || employee?.isExternal) return allows(EXTERNAL_DEPARTMENT.value) ? EXTERNAL_DEPARTMENT : null;
  // No name-based inference: legacy/departed owners belong to the virtual group.
  const memberships = (employee?.departments || []).map((row) => index.byValue.get(`dept:${String(row.deptId ?? row.id ?? "").trim()}`)).filter(Boolean);
  if (!memberships.length) return allows(UNASSIGNED_DEPARTMENT.value) ? UNASSIGNED_DEPARTMENT : null;
  return memberships.find((row) => allows(row.value)) || null;
}
