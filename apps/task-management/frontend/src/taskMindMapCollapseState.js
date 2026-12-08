const STORAGE_PREFIX = "mj-program-platform:page-state:v1:task-management:mind-map-collapse";

function storageKey(owner, projectionKey) {
  const userId = String(owner || "").trim();
  const viewId = String(projectionKey || "").trim();
  return userId && viewId
    ? `${STORAGE_PREFIX}:${encodeURIComponent(userId)}:${encodeURIComponent(viewId)}`
    : "";
}

function collapsibleNodeIds(source) {
  const ids = new Set();
  const visit = (node) => {
    if (!node || node.quickCreate === true) return;
    const children = (node.children || []).filter((child) => child?.quickCreate !== true);
    const nodeId = String(node.id || node.sourceId || "").trim();
    if (nodeId && children.length && node.hidden !== true) ids.add(nodeId);
    children.forEach(visit);
  };
  visit(source);
  return ids;
}

export function captureTaskMindMapCollapseState(source, collapsedIds) {
  const collapsed = new Set(collapsedIds);
  const state = { expandedNodeIds: [], collapsedNodeIds: [] };
  collapsibleNodeIds(source).forEach((nodeId) => {
    state[collapsed.has(nodeId) ? "collapsedNodeIds" : "expandedNodeIds"].push(nodeId);
  });
  return state;
}

export function restoreTaskMindMapCollapsedIds(source, initialCollapsedIds, state) {
  const collapsed = new Set(initialCollapsedIds);
  if (!state) return collapsed;
  const currentIds = collapsibleNodeIds(source);
  const legacyIds = new Map();
  const visitAliases = (node) => {
    if (node?.legacyCategoryId) legacyIds.set(`category:${node.legacyCategoryId}`, node.id);
    (node?.children || []).forEach(visitAliases);
  };
  visitAliases(source);
  state.expandedNodeIds.forEach((nodeId) => {
    nodeId = legacyIds.get(nodeId) || nodeId;
    if (currentIds.has(nodeId)) collapsed.delete(nodeId);
  });
  state.collapsedNodeIds.forEach((nodeId) => {
    nodeId = legacyIds.get(nodeId) || nodeId;
    if (currentIds.has(nodeId)) collapsed.add(nodeId);
  });
  return collapsed;
}

export function loadTaskMindMapCollapseState(owner, projectionKey) {
  const key = storageKey(owner, projectionKey);
  if (!key || typeof window === "undefined") return null;
  try {
    const value = JSON.parse(window.localStorage.getItem(key) || "null");
    if (value?.schemaVersion !== 1 || ["expandedNodeIds", "collapsedNodeIds"].some(
      (field) => !Array.isArray(value[field])
        || value[field].some((nodeId) => typeof nodeId !== "string" || !nodeId.trim()),
    )) return null;
    return {
      expandedNodeIds: [...new Set(value.expandedNodeIds)],
      collapsedNodeIds: [...new Set(value.collapsedNodeIds)],
      ...(value.memoSelected === true ? { memoSelected: true } : {}),
      ...(["master", "memo", "all", "incoming", "outgoing", "archived", "long"].includes(value.personalTaskMode)
        ? { personalTaskMode: value.personalTaskMode } : {}),
      ...(/^\d{4}-\d{2}-\d{2}$/.test(value.calendarStart || "")
        ? { calendarStart: value.calendarStart } : {}),
      ...(/^\d{4}-(0[1-9]|1[0-2])$/.test(value.timelineMonth || "")
        ? { timelineMonth: value.timelineMonth } : {}),
      ...(/^\d{4}-W(0[1-9]|[1-4]\d|5[0-3])$/.test(value.timelineWeek || "")
        ? { timelineWeek: value.timelineWeek } : {}),
      ...(/^\d{4}-\d{2}-\d{2}$/.test(value.timelineDay || "")
        ? { timelineDay: value.timelineDay } : {}),
    };
  } catch {
    return null;
  }
}

export function saveTaskMindMapCollapseState(owner, projectionKey, state) {
  const key = storageKey(owner, projectionKey);
  if (!key || typeof window === "undefined") return false;
  try {
    window.localStorage.setItem(key, JSON.stringify({ schemaVersion: 1, ...state }));
    return true;
  } catch {
    // Storage can be unavailable or full; folding still works in the canvas.
    return false;
  }
}

export function loadPersonalWorkCollapseState(owner, projectionKey) {
  const personal = loadTaskMindMapCollapseState(owner, projectionKey);
  // The calendar root is always collapsible and marks a saved combined view.
  if ([...(personal?.expandedNodeIds || []), ...(personal?.collapsedNodeIds || [])]
    .includes("todo-timeline:root")) return personal;
  const others = loadTaskMindMapCollapseState(owner, "others");
  const timeline = loadTaskMindMapCollapseState(owner, "todo_timeline");
  if (!personal && !others && !timeline) return null;
  const state = { expandedNodeIds: [], collapsedNodeIds: [] };
  for (const field of Object.keys(state)) {
    state[field] = [...new Set([
      ...(personal?.[field] || []),
      ...(others?.[field] || []).map((id) => id === "scope-root:personal" ? "scope-root:others" : id),
      ...(timeline?.[field] || []),
    ])];
  }
  if (timeline?.timelineMonth) state.timelineMonth = timeline.timelineMonth;
  if (timeline?.timelineWeek) state.timelineWeek = timeline.timelineWeek;
  if (timeline?.timelineDay) state.timelineDay = timeline.timelineDay;
  return state;
}
