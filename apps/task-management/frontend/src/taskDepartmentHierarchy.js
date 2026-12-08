// Departments are independent system roots in the personal canvas. Organization
// ancestry and legacy private anchors must not reparent them or grant access.
export function buildDepartmentHierarchy(groups) {
  const clone = node => ({ ...node, children: (node.children || []).map(clone) });
  return groups.filter(group => !group.hidden).map(group => ({
    ...clone(group), organizationParentId: "", layoutParentNodeId: "",
    layoutParentCategoryId: "", layoutParentDepartmentId: "", layoutIndex: null,
  }));
}

export function departmentLayoutDrop(source, target, parentById, placement = "inside", resolveNode = () => null) {
  const containerId = parentById.get(target?.id) || "";
  const result = { operation: "department-layout", placement, containerId, container: resolveNode(containerId) };
  const invalid = message => ({ ...result, state: "invalid", reason: "department-root-only", message });
  if (!source?.departmentGroup || source.canMoveDepartment !== true) return invalid("当前部门不允许调整位置");
  if (source.id === target?.id) return invalid("不能移动到自身");
  if (!["before", "after"].includes(placement) || !target?.departmentGroup
    || target.treeScope !== "department" || source.treeScope !== "department"
    || target.canViewDetails === false || target.isProjectionContext
    || parentById.get(source.id) !== parentById.get(target.id)) {
    return invalid("部门是固定根节点，请拖到其他部门上方或下方调整顺序");
  }
  return { ...result, state: "valid", reason: "valid", message: "" };
}

// Save the same personal order used by settings. Hidden roots retain their
// slots; dragging visible roots never hides or reveals another department.
export function departmentRootOrder(items, visibleIds, sourceId, targetId, placement) {
  const ordered = [...items].sort((a, b) => Number(a.sortOrder || 0) - Number(b.sortOrder || 0));
  const visible = new Set(visibleIds.map(String));
  const peers = ordered.filter(item => visible.has(String(item.id)));
  const source = peers.find(item => String(item.id) === String(sourceId));
  if (!source || sourceId === targetId || !["before", "after"].includes(placement)) return null;
  const remaining = peers.filter(item => item !== source);
  const targetIndex = remaining.findIndex(item => String(item.id) === String(targetId));
  if (targetIndex < 0) return null;
  remaining.splice(targetIndex + Number(placement === "after"), 0, source);
  let index = 0;
  return ordered.map(item => visible.has(String(item.id)) ? remaining[index++] : item);
}
