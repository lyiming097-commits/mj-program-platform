export function normalizeDepartmentId(item) {
  return String(item?.deptId ?? item?.id ?? '').trim();
}

export function normalizeDepartmentName(item) {
  return String(item?.name ?? item?.deptName ?? item?.label ?? item ?? '').trim();
}

export function createDepartmentOrderMap(departments = []) {
  const map = new Map();
  (Array.isArray(departments) ? departments : []).forEach((department, index) => {
    const order = Number.isFinite(Number(department?.sortOrder)) ? Number(department.sortOrder) : index;
    const id = normalizeDepartmentId(department);
    const name = normalizeDepartmentName(department);
    if (id && !map.has(`id:${id}`)) map.set(`id:${id}`, order);
    if (name && !map.has(`name:${name}`)) map.set(`name:${name}`, order);
  });
  return map;
}

export function departmentOrderValue(department, orderMap) {
  const id = normalizeDepartmentId(department);
  const name = normalizeDepartmentName(department);
  if (id && orderMap?.has?.(`id:${id}`)) return orderMap.get(`id:${id}`);
  if (name && orderMap?.has?.(`name:${name}`)) return orderMap.get(`name:${name}`);
  return 10_000_000;
}

export function sortDepartmentsByOrder(departments = [], orderMap) {
  return [...(Array.isArray(departments) ? departments : [])].sort((left, right) => {
    const orderDiff = departmentOrderValue(left, orderMap) - departmentOrderValue(right, orderMap);
    if (orderDiff !== 0) return orderDiff;
    return normalizeDepartmentName(left).localeCompare(normalizeDepartmentName(right), 'zh-Hans-CN');
  });
}

export function sortDepartmentNamesByOrder(names = [], orderMap) {
  return [...(Array.isArray(names) ? names : [])].sort((left, right) => {
    const orderDiff = departmentOrderValue({ name: left }, orderMap) - departmentOrderValue({ name: right }, orderMap);
    if (orderDiff !== 0) return orderDiff;
    return String(left || '').localeCompare(String(right || ''), 'zh-Hans-CN');
  });
}
