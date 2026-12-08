// Shared placement geometry for real nodes and personally arranged departments.
// Authorization and the department organization boundary are additional policies.
export const NODE_DRAG_THRESHOLD = 6;

export function supportsRelativeTreeDrop(node) {
  return Boolean(node && !node.relativeDropDisabled && (node.departmentGroup
    || (!node.fixedRoot && node.kind !== "map" && !node.timelineUncategorized)));
}

export function resolveTreeDrop(source, target, parentById, resolveNode, requestedPlacement = "inside") {
  const placement = ["before", "after"].includes(requestedPlacement) ? requestedPlacement : "inside";
  const containerId = placement === "inside" ? target?.id : parentById.get(target?.id);
  const container = placement === "inside" ? target : resolveNode(containerId);
  const result = { placement, containerId: containerId || "", container };
  const invalid = (reason, message) => ({ ...result, state: "invalid", reason, message });
  if (!source || !target) return invalid("no-target", "找不到移动目标");
  if (source.id === target.id) return invalid("same-node", "不能移动到自身");
  if (placement !== "inside" && !supportsRelativeTreeDrop(target)) {
    return invalid("root-relative", "固定根不能参与同级排序");
  }
  if (!container || (container.virtual && !container.fixedRoot)) {
    return invalid("no-container", "找不到目标节点所在层级");
  }
  const visited = new Set([source.id]);
  let ancestorId = containerId;
  while (ancestorId) {
    if (visited.has(ancestorId)) return invalid("target-is-descendant", "不能移动到自己的下级节点");
    visited.add(ancestorId);
    ancestorId = parentById.get(ancestorId);
  }
  return { ...result, state: "valid", reason: "valid", message: "" };
}

// Plan one block insertion in the displayed sibling list. Persist ordinary
// node order in the shared tree and department indexes in the reader's layout.
export function planTreeDropOrder(sources, target, container, parentOf, placement, mode = "move") {
  const sourceIds = new Set(sources.map((node) => node.id));
  const orderedChildren = (parent) => (parent.children || []).filter(node => !node.dailyWorkGroup);
  const keep = (node) => !node.dailyWorkGroup && (mode === "copy" || !sourceIds.has(node.id));
  const siblings = (container.children || []).filter(keep);
  const targetIndex = siblings.findIndex((node) => node.id === target.id);
  const index = placement === "inside" ? siblings.length : targetIndex + (placement === "after" ? 1 : 0);
  siblings.splice(index, 0, ...sources);
  const lists = new Map([[container.id, { parent: container, children: siblings }]]);
  if (mode === "move") {
    for (const source of sources) {
      const parent = parentOf(source.id);
      if (parent && !lists.has(parent.id)) lists.set(parent.id, { parent, children: (parent.children || []).filter(keep) });
    }
  }
  const departmentPositions = [];
  for (const { parent, children } of lists.values()) {
    children.forEach((child, layoutIndex) => {
      const oldIndex = orderedChildren(parent).findIndex((node) => node.id === child.id);
      if (child.departmentGroup && !sourceIds.has(child.id)
          && (Number.isInteger(child.layoutIndex) || oldIndex !== layoutIndex)) {
        departmentPositions.push({ id: child.treeDepartmentId, layoutIndex, layoutVersion: child.layoutVersion });
      }
    });
  }
  // Departments have no canonical TaskTreeNode ID. Find an ordinary neighbor
  // when inserting alongside them, keeping real task/label ordering intact.
  const realPeer = (node) => !node.departmentGroup && (mode === "copy" || !sourceIds.has(node.id));
  const next = siblings.slice(index + sources.length).find(realPeer);
  const previous = siblings.slice(0, index).reverse().find(realPeer);
  const anchor = placement === "inside" ? null : next || previous || null;
  return { index, siblings, departmentPositions, anchor,
    placement: anchor ? (next ? "before" : "after") : "inside" };
}
