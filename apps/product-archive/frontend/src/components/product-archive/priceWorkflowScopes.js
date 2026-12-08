export const emptyPriceScopes = () => ({ departments: [], employees: [], excludedEmployees: [] });
export const pricePeopleScopes = (people = []) => ({ ...emptyPriceScopes(), employees: JSON.parse(JSON.stringify(people)) });
export const priceScopeSignature = scopes => JSON.stringify(Object.fromEntries(Object.keys(emptyPriceScopes()).map(key => [key,
  (scopes?.[key] || []).map(row => ({ id: row.id, ...(key === "departments" ? { includeSubDepartments: Boolean(row.includeSubDepartments) } : {}) })).sort((a, b) => a.id.localeCompare(b.id)),
])));

export function priceDepartmentTree(departments = []) {
  const byId = new Map();
  function collect(rows, parentId = "") {
    for (const row of rows) {
      const id = String(row.deptId || row.id || "");
      if (!id || byId.has(id)) continue;
      byId.set(id, { ...row, id, name: row.name || id, parentId: String(row.parentDeptId || row.parentId || parentId || ""), children: [] });
      collect(row.children || [], id);
    }
  }
  collect(departments);
  const roots = [];
  for (const row of byId.values()) {
    const parent = byId.get(row.parentId);
    if (parent && parent !== row) parent.children.push(row);
    else roots.push(row);
  }
  const seen = new Set();
  function walk(row, depth = 0, path = []) {
    if (seen.has(row.id)) return null;
    seen.add(row.id);
    const children = row.children.map(child => walk(child, depth + 1, [...path, row.name])).filter(Boolean);
    return { ...row, depth, children, path: [...path, row.name].join(" / "), childIds: children.flatMap(child => [child.id, ...child.childIds]) };
  }
  return [...roots, ...byId.values()].map(row => walk(row)).filter(Boolean);
}

export const flattenPriceDepartments = tree => tree.flatMap(row => [row, ...flattenPriceDepartments(row.children)]);
export function inheritedPriceDepartmentIds(scopes, departments) {
  return new Set((scopes.departments || []).filter(row => row.includeSubDepartments).flatMap(row => departments.find(dept => dept.id === row.id)?.childIds || []));
}

export function resolvePriceScopeMembers(scopes, directory = {}) {
  const departments = flattenPriceDepartments(priceDepartmentTree(directory.departments));
  const explicit = new Map((scopes.employees || []).map(row => [row.id, row]));
  const excluded = new Set((scopes.excludedEmployees || []).map(row => row.id));
  const employees = new Map((directory.employees || []).map(row => [String(row.userId || row.id), row]));
  if (!scopes.departments?.length) for (const [id, row] of explicit) if (!employees.has(id)) employees.set(id, row);
  return [...employees].flatMap(([id, row]) => {
    if (excluded.has(id)) return [];
    const ids = new Set([...(row.departmentIds || []).map(String), ...(row.departments || []).map(dept => String(dept.deptId || dept.id))]);
    const matches = (scopes.departments || []).filter(dept => [dept.id, ...(dept.includeSubDepartments ? departments.find(item => item.id === dept.id)?.childIds || [] : [])].some(uid => ids.has(uid)));
    if (!explicit.has(id) && !matches.length) return [];
    return [{ id, name: row.name || row.userName || id, departments: (row.departments || []).map(dept => dept.name || dept.deptId || dept.id),
      sources: [...(explicit.has(id) ? ["指定人员"] : []), ...matches.map(dept => `${dept.name || dept.id}${dept.includeSubDepartments ? '（含子部门）' : ''}`)] }];
  });
}

export function canonicalPriceScopes(raw, directory) {
  const keys = Object.keys(emptyPriceScopes());
  if (!raw || Object.keys(raw).length !== keys.length || keys.some(key => !Array.isArray(raw[key]))) throw new Error("请设置部门、指定人员和剔除人员");
  const departments = flattenPriceDepartments(priceDepartmentTree(directory.departments));
  const people = new Map((directory.employees || []).map(row => [String(row.userId || row.id), row]));
  const departmentMap = new Map(departments.map(row => [row.id, row]));
  const result = emptyPriceScopes();
  for (const key of keys) {
    const seen = new Set();
    if (raw[key].length > 100) throw new Error("每类配置来源最多选择 100 项");
    for (const item of raw[key]) {
      const allowed = key === "departments" ? ["id", "name", "includeSubDepartments"] : ["id", "name"];
      if (!item || typeof item.id !== "string" || !item.id.trim() || seen.has(item.id) || Object.keys(item).some(value => !allowed.includes(value))) throw new Error("配置来源必须为不重复的有效部门或员工");
      seen.add(item.id);
      const source = (key === "departments" ? departmentMap : people).get(item.id);
      if (!source) throw new Error("配置来源包含已失效的部门或人员，请重新选择");
      if (key === "departments" && Object.hasOwn(item, "includeSubDepartments") && typeof item.includeSubDepartments !== "boolean") throw new Error("包含子部门必须为明确的勾选状态");
      result[key].push({ id: item.id, name: source.name || source.userName || item.id, ...(key === "departments" ? { includeSubDepartments: Boolean(item.includeSubDepartments) } : {}) });
    }
  }
  const inherited = inheritedPriceDepartmentIds(result, departments);
  result.departments = result.departments.filter(row => !inherited.has(row.id));
  return result;
}
