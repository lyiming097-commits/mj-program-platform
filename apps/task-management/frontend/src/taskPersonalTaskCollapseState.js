// Full-tree views use today's date in their visual IDs. Keep the occurrence
// identity, but let its saved folding survive a change of day or month.
function stableNodeId(id, mergeHorizons = false) {
  const stable = String(id || "").replace(
    /(todo-timeline(?::category|:day)?):\d{4}-\d{2}:\d{4}-\d{2}-\d{2}(?=:|$)/,
    "$1:current",
  );
  return mergeHorizons ? stable.replace(/:horizon-(?:short|long)$/, "").replace(/:tasks-(?:active|archived)$/, "") : stable;
}

function groupNodes(source) {
  const nodes = [];
  const visit = (node, insideGroup = false) => {
    if (!node || node.quickCreate === true) return;
    const grouped = insideGroup || node.timelineTaskGroupRoot === true || node.timelinePersonalTaskRoot === true;
    const children = (node.children || []).filter((child) => child?.quickCreate !== true);
    if (grouped && children.length && node.hidden !== true) nodes.push(node);
    children.forEach((child) => visit(child, grouped));
  };
  visit(source);
  return nodes;
}

export function capturePersonalTaskCollapseState(source, collapsedIds) {
  const state = { expandedNodeIds: [], collapsedNodeIds: [] };
  const nodes = groupNodes(source);
  const shared = nodes.some((node) => node.timelinePersonalTaskRoot);
  for (const node of nodes) {
    state[collapsedIds.has(node.id) ? "collapsedNodeIds" : "expandedNodeIds"].push(stableNodeId(node.id, shared));
  }
  return state;
}

export function restorePersonalTaskCollapsedIds(source, collapsedIds, state) {
  const result = new Set(collapsedIds);
  const nodes = groupNodes(source);
  const shared = nodes.some((node) => node.timelinePersonalTaskRoot);
  const expanded = new Set((state?.expandedNodeIds || []).map((id) => stableNodeId(id, shared)));
  const collapsed = new Set((state?.collapsedNodeIds || []).map((id) => stableNodeId(id, shared)));
  for (const node of nodes) {
    const id = stableNodeId(node.id, shared);
    // The shared personal root opens one level. Legacy incoming/outgoing
    // groups retain their active-open and archived-folded defaults.
    const defaultCollapsed = !node.timelinePersonalTaskRoot && !node.timelineTaskHorizonGroup
      && (!node.timelineTaskGroupRoot || node.timelineTaskGroup !== "active");
    const shouldCollapse = shared && expanded.has(id) ? false
      : collapsed.has(id) || (!expanded.has(id) && defaultCollapsed);
    if (shouldCollapse) result.add(node.id);
    else result.delete(node.id);
  }
  return result;
}
