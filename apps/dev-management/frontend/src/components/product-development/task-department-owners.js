import { businessPersonName } from "../../data/business-person.js";
import { normalizedDepartmentSelection, resolveTaskDepartment } from "./task-departments.js";

const userIdOf = (value) => String(value ?? "").trim();

// Use the same membership resolver as task grouping, including the two virtual
// departments. Candidates deliberately do not depend on the other task filters.
export function buildTaskDepartmentOwnerOptions(employees, tasks, index, departments = []) {
  const byId = new Map();
  employees.forEach((employee) => {
    const userId = userIdOf(employee.userId);
    if (userId && !byId.has(userId)) byId.set(userId, { ...employee, userId });
  });
  const candidates = new Map(byId);
  tasks.forEach((task) => {
    const userId = userIdOf(task.assigneeUserId);
    if (userId && !candidates.has(userId)) candidates.set(userId, {
      userId, name: task.owner || task.assignee || userId, historical: true,
    });
  });
  const nameCounts = new Map();
  candidates.forEach((person) => {
    const name = businessPersonName(person.userId, person.name);
    nameCounts.set(name, (nameCounts.get(name) || 0) + 1);
  });
  return [...candidates.values()].flatMap((person) => {
    const department = resolveTaskDepartment({ assigneeUserId: person.userId }, byId, index, departments);
    if (!department) return [];
    const name = businessPersonName(person.userId, person.name);
    const membershipRows = (person.departments || []).map((row) => (
      index.byValue.get(`dept:${userIdOf(row.deptId ?? row.id)}`)
    )).filter(Boolean);
    const departmentLabels = membershipRows.map((row) => row.label);
    const departmentPaths = membershipRows.map((row) => row.path);
    const departmentText = departmentLabels.join("、") || department.label;
    const label = `${name}${nameCounts.get(name) > 1 ? `（${departmentText} · ${person.userId}）` : ""}${person.historical ? "（历史负责人）" : ""}`;
    return [{
      value: person.userId, label,
      departmentValues: department.value.startsWith("virtual:") ? [department.value]
        : [...new Set((person.departments || []).map((row) => `dept:${userIdOf(row.deptId ?? row.id)}`).filter((value) => index.byValue.has(value)))],
      directorySearch: {
        names: [name, departmentText, ...departmentPaths], ids: [person.userId],
        pinyin: [person.pinyin], pinyinInitials: [person.pinyinInitials],
      },
    }];
  }).sort((left, right) => left.label.localeCompare(right.label, "zh-CN") || left.value.localeCompare(right.value));
}

export function taskMatchesDepartmentOwners(task, selected = []) {
  return !selected.length || selected.includes(userIdOf(task.assigneeUserId));
}

export function departmentCoversOwner(owner, selected, index) {
  return (owner.departmentValues || []).some((value) => selected.includes(value)
    || index.byValue.get(value)?.ancestors.some((ancestor) => selected.includes(ancestor)));
}

export function normalizeDepartmentPeopleSelection(departments, owners, index, options) {
  const normalized = normalizedDepartmentSelection(departments, index);
  const byId = new Map(options.map((row) => [row.value, row]));
  return { departments: normalized, owners: [...new Set(owners)].filter((value) => (
    !departmentCoversOwner(byId.get(value) || {}, normalized, index)
  )) };
}

// Department and individual rows are alternative scopes in one organization
// picker, not intersecting filters. Resolve each matching task only once.
export function resolveTaskDepartmentPeople(task, employees, index, departments = [], owners = []) {
  if (!departments.length && !owners.length) return resolveTaskDepartment(task, employees, index);
  if (departments.length) {
    const match = resolveTaskDepartment(task, employees, index, departments);
    if (match) return match;
  }
  return owners.length && taskMatchesDepartmentOwners(task, owners)
    ? resolveTaskDepartment(task, employees, index) : null;
}

// Keep stale selections removable. Dropping them on a directory refresh would
// silently broaden an empty result back to all owners.
export function preserveSelectedDepartmentOwners(options, selected, knownLabels = new Map()) {
  const available = new Set(options.map((option) => option.value));
  return [...options, ...[...new Set(selected)].filter((id) => !available.has(id)).map((id) => ({
    value: id,
    label: `${knownLabels.get(id) || id}（已失效，可移除）`,
    directorySearch: { names: [knownLabels.get(id) || id], ids: [id] },
  }))];
}
