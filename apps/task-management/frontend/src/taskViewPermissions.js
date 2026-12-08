export const isDepartmentRule = (row) => ["department", "departmentSub"].includes(row.scopeType);
export const permissionChoiceKey = (row) => `${isDepartmentRule(row) ? "department" : row.scopeType}:${row.targetId}`;

export function compactDepartmentPermissions(rules) {
  // Legacy recursive grants now mean the same single application department.
  // Keep both permission levels: department member defaults revoke separately.
  const seen = new Set();
  return rules.map(row => isDepartmentRule(row) ? { ...row, scopeType: "department" } : row)
    .filter(row => {
      const key = `${permissionChoiceKey(row)}:${row.permissionLevel}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
}

export function permissionPickerOptions(options) {
  return options.map((option) => {
    if (option.type !== "department") return option;
    return { ...option, choiceLabel: option.label,
      parentId: "", parentValue: "", depth: 0,
      inherited: false, suffixLabel: "", toggleLabel: "", toggleChecked: false,
    };
  });
}

export function permissionDepartmentMembers(rule, options) {
  return options.find(option => option.type === "department"
    && option.value === permissionChoiceKey(rule))?.members || [];
}
