import { orderApplicationDepartmentItems } from "./taskDepartmentOrder.js";

// The popup follows application settings; toggling visibility still submits
// the untouched personal canvas order supplied by its caller.
export function departmentSettingsRows(items, departments, matchedIds = null) {
  return orderApplicationDepartmentItems(items, departments)
    .filter(item => !matchedIds || matchedIds.has(String(item.id)));
}
