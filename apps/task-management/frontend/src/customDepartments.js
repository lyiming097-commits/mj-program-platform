export function projectCustomMembership(groups, directory, people) {
  const parents = new Map(directory.map(row => [String(row.deptId), String(row.parentDeptId ?? "")]));
  const departments = new Map();
  const sourcesByGroup = new Map(groups.map(group => [group.id, new Map()]));
  const activePeople = people.filter(p => ["active", "在职"].includes(p.status) && ["enabled", "启用"].includes(p.accountStatus));
  const activeIds = new Set(activePeople.map(person => String(person.userId)));
  function addSource(groupId, userId, key, source) {
    const byPerson = sourcesByGroup.get(groupId);
    if (!byPerson.has(userId)) byPerson.set(userId, new Map());
    byPerson.get(userId).set(key, source);
  }
  for (const group of groups.filter(group => group.enabled !== false)) for (const source of group.sources) {
    const id = String(source.departmentId);
    if (!departments.has(id)) departments.set(id, []);
    departments.get(id).push({ groupId: group.id, ...source });
  }
  for (const person of activePeople) for (const department of person.departments || []) {
    const id = String(department.deptId ?? department.id);
    let current = id;
    const seen = new Set();
    while (parents.has(current) && !seen.has(current)) {
      seen.add(current);
      const hits = (departments.get(current) || []).filter(source => source.includeDescendants || current === id);
      if (hits.length) {
        for (const { groupId, ...rule } of hits) {
          addSource(groupId, String(person.userId), `department:${current}`, { type: "department", ...rule });
        }
        break;
      }
      current = parents.get(current);
    }
  }
  const memberships = new Map();
  for (const group of groups) {
    for (const userId of group.memberIds) addSource(group.id, userId, "person", { type: "person" });
    const byPerson = sourcesByGroup.get(group.id);
    const ids = new Set(byPerson.keys());
    for (const userId of group.excludedIds) ids.delete(userId);
    if (group.managerUserId) {
      ids.add(group.managerUserId);
      if (!byPerson.has(group.managerUserId)) {
        addSource(group.id, group.managerUserId, "manager", { type: "manager" });
      }
    }
    memberships.set(group.id, new Set(group.enabled === false ? [] : [...ids].filter(id => activeIds.has(id))));
  }
  return { memberships, sourcesByGroup };
}

export function previewFromUsage(payload) {
  if (payload.scopeVersion !== 1 || payload.consolidationVersion !== 1) throw new Error("当前服务无法读取已启用应用部门");
  const directory = [], items = [];
  const rules = new Map(payload.items.map(r => [String(r.departmentId), r]));
  function visit(rows, parentDeptId = null) {
    for (const row of rows) {
      const deptId = String(row.authDepartmentId);
      directory.push({ ...row, deptId, parentDeptId });
      if (rules.has(deptId)) items.push({ id: String(row.id), name: row.name, managerUserId: "",
        sources: [rules.get(deptId)], memberIds: [], excludedIds: [] });
      visit(row.children || [], deptId);
    }
  }
  visit(payload.tree || []);
  return { items, employees: payload.employees, directory, writable: false, orgRevision: payload.orgRevision, revision: "0" };
}
