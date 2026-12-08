// Application department settings own this order. Personal canvas positions,
// selection state and search results must never replace the directory order.
export function flattenApplicationDepartments(departments = []) {
  const rows = [], seen = new Set();
  const visit = items => items.forEach(department => {
    const id = String(department.id);
    if (seen.has(id)) return;
    seen.add(id);
    rows.push({ ...department, parentId: "", depth: 0, children: [] });
    visit(department.children || []);
  });
  visit(departments);
  return rows.sort((a, b) => Number(a.sortOrder ?? a.sort_order ?? 0) - Number(b.sortOrder ?? b.sort_order ?? 0));
}

export function applicationDepartmentOrder(departments = []) {
  return new Map(flattenApplicationDepartments(departments).map((department, index) => [String(department.id), index]));
}

export function orderApplicationDepartmentItems(items, departments) {
  const order = applicationDepartmentOrder(departments);
  return [...items].sort((a, b) => (order.get(String(a.id)) ?? Infinity) - (order.get(String(b.id)) ?? Infinity));
}
