const TIME_NODE_TYPES = new Set(["year", "month", "week", "day"]);

export function isTodoTimelineStructureNode(node) {
  return node?.timelineProjection === true && node.virtual === true && node.hidden !== true;
}

export function isTodoTimelineTimeNode(node) {
  return node?.timelineProjection === true && TIME_NODE_TYPES.has(node.timelineType);
}

// Reset only the calendar subtree, including hidden descendants, then reveal
// today's path, revealing only its direct children. Those children stay folded.
// Other workspace roots keep their state.
export function todoTimelineTodayCollapsedIds(timelineRoot, collapsedIds, dayId) {
  let todayPath = null;
  const findDay = (node, path = []) => {
    if (!node || node.quickCreate === true || todayPath) return;
    const nextPath = [...path, node];
    if (node.id === dayId) todayPath = nextPath;
    else (node.children || []).forEach((child) => findDay(child, nextPath));
  };
  findDay(timelineRoot);
  const next = new Set(collapsedIds);
  if (!todayPath) return next;
  const expanded = new Set(todayPath.map((node) => node.id));
  const visit = (node) => {
    if (!node || node.quickCreate === true) return;
    if (expanded.has(node.id) || node.dailyWorkGroup) next.delete(node.id);
    else if (node.children?.length) next.add(node.id);
    (node.children || []).forEach(visit);
  };
  visit(timelineRoot);
  return next;
}

// Keep one calendar path open without changing category/task folding. In week
// selection, the seven day roots fold independently under that week's path.
export function constrainTodoTimelineCollapsedIds(source, collapsedIds, previousCollapsedIds = null, { weekSelectionId = "" } = {}) {
  const next = new Set(collapsedIds);
  const timeNodes = [];
  const visit = (node, path = []) => {
    if (!node || node.quickCreate === true) return;
    const id = String(node.id || node.sourceId || "");
    if (node.timelineUnavailable) {
      next.add(id);
      return;
    }
    const timePath = isTodoTimelineTimeNode(node) ? [...path, id] : path;
    if (isTodoTimelineTimeNode(node) && id
      && !(node.timelineType === "day" && path.includes(weekSelectionId))) {
      timeNodes.push({ id, path: timePath });
    }
    (node.children || []).forEach((child) => visit(child, timePath));
  };
  visit(source);

  let newlyOpened = null;
  if (previousCollapsedIds) {
    timeNodes.forEach((node) => {
      if (
        previousCollapsedIds.has(node.id) && !next.has(node.id)
        && (!newlyOpened || node.path.length >= newlyOpened.path.length)
      ) newlyOpened = node;
    });
  }

  let chosen = newlyOpened;
  timeNodes.forEach((node) => {
    if (next.has(node.id) || (newlyOpened && !node.path.includes(newlyOpened.id))) return;
    if (!chosen || node.path.length > chosen.path.length) chosen = node;
  });
  const chosenPath = new Set(chosen?.path || []);
  timeNodes.forEach((node) => {
    if (!chosenPath.has(node.id)) next.add(node.id);
  });
  // Search and other indirect openings must reveal their calendar ancestors.
  newlyOpened?.path.forEach((id) => next.delete(id));
  return next;
}
