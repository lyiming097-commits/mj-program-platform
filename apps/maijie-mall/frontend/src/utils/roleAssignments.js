const DEPARTMENT_SCOPES = new Set(["department", "departmentSub"]);
const EMPLOYEE_SCOPES = new Set(["employee", "excludedEmployee"]);

function text(value) {
  return String(value ?? "").trim();
}

function idSet(values) {
  return new Set(Array.from(values || [], text).filter(Boolean));
}

export function filterAvailableAssignmentRules(
  items,
  { departmentIds = [], employeeIds = [] } = {},
) {
  const availableDepartmentIds = idSet(departmentIds);
  const availableEmployeeIds = idSet(employeeIds);
  return (Array.isArray(items) ? items : []).filter((rule) => {
    const scopeType = text(rule?.scopeType ?? rule?.scope_type);
    const targetId = text(rule?.targetId ?? rule?.target_id);
    if (DEPARTMENT_SCOPES.has(scopeType)) return availableDepartmentIds.has(targetId);
    if (EMPLOYEE_SCOPES.has(scopeType)) return availableEmployeeIds.has(targetId);
    return false;
  });
}

export function apiErrorMessage(error, fallback = "请求失败") {
  const detail = error?.response?.data?.detail ?? error?.response?.data?.message;
  if (Array.isArray(detail)) {
    const message = detail.map((item) => text(item?.msg ?? item)).filter(Boolean).join("；");
    if (message) return message;
  }
  return text(detail) || text(error?.message) || fallback;
}
