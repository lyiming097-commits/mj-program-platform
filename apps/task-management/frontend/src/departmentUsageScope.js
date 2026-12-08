// Presentation only; the server independently enforces and previews this scope.
export function updateDepartmentUsageRule(departments, rules, department, field, checked) {
  const key = department.authDepartmentId;
  const existing = rules.find(row => row.departmentId === key);
  const removed = new Set([key]);
  // “含下级” consolidates this branch in one action. A later explicit enable
  // can split a child back out; unchecking never guesses the old selections.
  if (field === "includeDescendants" && checked && existing) {
    const byId = new Map(departments.map(row => [row.id, row]));
    for (const row of departments) {
      let current = row;
      const seen = new Set();
      while (current && !seen.has(current.id)) {
        if (current.id === department.id) { removed.add(row.authDepartmentId); break; }
        seen.add(current.id);
        current = byId.get(current.parentId);
      }
    }
  }
  const next = rules.filter(row => !removed.has(row.departmentId));
  if (field === "enabled" ? checked : existing) {
    next.push({ departmentId: key, includeDescendants: field === "includeDescendants" ? checked : Boolean(existing?.includeDescendants) });
  }
  return next.sort((a, b) => Number(a.departmentId) - Number(b.departmentId));
}

export function departmentUsagePreview(departments, employees, rules) {
  const byId = new Map(departments.map((row) => [row.id, row]));
  const enabled = new Map(rules.map((row) => [String(row.departmentId), row.includeDescendants]));
  const covered = new Map();
  for (const department of departments) {
    let current = department;
    const seen = new Set();
    while (current && !seen.has(current.id)) {
      seen.add(current.id);
      if (enabled.has(current.authDepartmentId) && (current.id === department.id || enabled.get(current.authDepartmentId))) {
        covered.set(department.authDepartmentId, current);
        break;
      }
      current = byId.get(current.parentId);
    }
  }
  const people = new Map();
  for (const employee of employees) {
    const sources = new Map((employee.departmentIds || []).filter((id) => covered.has(id))
      .map((id) => [covered.get(id).id, covered.get(id)]));
    if (sources.size) people.set(employee.id, { ...employee, coverageSources: [...sources.values()] });
  }
  return { people: [...people.values()], covered };
}
