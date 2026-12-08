import { isLabelNode } from "./taskNodePresentation.js";
import { TASK_WORKFLOW_DISPLAY_STATES, taskWorkflowStateMeta } from "./taskWorkflow.js";

const STANDARD_NODE_WIDTH = 220;
const TASK_CARD_MIN_WIDTH = 300;
const ROOT_NODE_HEIGHT = 56;
const PERSONAL_TASK_FILTERS_HEIGHT = 44;
const OUTGOING_BOARD_CONTENT_WIDTH = 1080;
const OUTGOING_BOARD_PEOPLE_WIDTH = 176;

export const TREE_LAYOUT = Object.freeze({
  nodeWidth: STANDARD_NODE_WIDTH,
  taskWidth: TASK_CARD_MIN_WIDTH,
  textNodeMinWidth: 80,
  taskMinWidth: TASK_CARD_MIN_WIDTH,
  maxNodeWidth: STANDARD_NODE_WIDTH * 2,
  nodeHeight: 72,
  categoryHeight: 40,
  maxTaskHeight: 72 * 5,
  maxCategoryHeight: 40 * 5,
  rootWidth: 180,
  switchableRootWidth: 220,
  rootHeight: ROOT_NODE_HEIGHT,
  personalTaskFilterWidth: 360,
  personalTaskFilterHeight: ROOT_NODE_HEIGHT + PERSONAL_TASK_FILTERS_HEIGHT,
  personalTaskGroupWidth: 256,
  personalTaskGroupHeight: 80,
  personalPlanRootWidth: 208,
  personalPlanRootHeight: 64,
  dailyWorkSelectorWidth: 208,
  dailyWorkSelectorHeight: 112,
  workHubOptionHeight: 32,
  taskPoolBoardWidth: 340,
  personalTaskHorizonGroupWidth: 160,
  horizontalGap: 80,
  verticalGap: 16,
  forestGap: 32,
  startX: 40,
  startY: 0,
  timelineNavigationWidth: 248,
  timelineDayPickerWidth: 224,
  timelineDayHeaderHeight: 96,
  timelineDayRowHeight: 36,
  timelineDayRowGap: 2,
  timelineDayPadding: 6,
  timelineDayBorder: 1,
  timelineSelectorGap: 24,
  timelineCalendarWidth: 392,
  timelineCalendarHeaderHeight: 74,
  timelineCalendarWeekdaysHeight: 28,
  timelineCalendarRowHeight: 46,
  timelineCalendarMemoHeight: 38,
  timelineCalendarFiltersHeight: PERSONAL_TASK_FILTERS_HEIGHT,
  timelineCalendarPadding: 10,
  outgoingBoardWidth: OUTGOING_BOARD_CONTENT_WIDTH + OUTGOING_BOARD_PEOPLE_WIDTH,
  outgoingBoardPeopleWidth: OUTGOING_BOARD_PEOPLE_WIDTH,
  outgoingBoardHeight: 540,
  viewBoardHeight: 702,
  dailyBoardColumnWidth: 240,
  viewBoardColumnWidth: 285,
  dailyBoardColumnGap: 8,
  dailyBoardPadding: 12,
  dailyBoardBorder: 1,
});

export function dailyWorkBoardWidth(columnCount = 2) {
  const count = Math.max(2, Math.min(TASK_WORKFLOW_DISPLAY_STATES.length, Number(columnCount) || 2));
  return taskBoardWidth(count);
}

export function viewTaskBoardWidth(columnCount = TASK_WORKFLOW_DISPLAY_STATES.length - 1) {
  // Keep a single-column footprint for the heading and empty-state controls.
  const count = Math.max(1,
    Math.min(TASK_WORKFLOW_DISPLAY_STATES.length, Number(columnCount) || 0));
  return taskBoardWidth(count, TREE_LAYOUT.viewBoardColumnWidth);
}

function taskBoardWidth(count, columnWidth = TREE_LAYOUT.dailyBoardColumnWidth) {
  return TREE_LAYOUT.outgoingBoardPeopleWidth + count * columnWidth
    + (count - 1) * TREE_LAYOUT.dailyBoardColumnGap + 2 * TREE_LAYOUT.dailyBoardPadding
    + 2 * TREE_LAYOUT.dailyBoardBorder;
}

export function timelineDayPickerHeight(node) {
  if (node.timelineCalendar) return TREE_LAYOUT.timelineCalendarHeaderHeight
    + TREE_LAYOUT.timelineCalendarWeekdaysHeight + 6 * TREE_LAYOUT.timelineCalendarRowHeight
    + (node.timelineMemoOption ? TREE_LAYOUT.timelineCalendarMemoHeight : 0)
    + (node.timelineAllOption ? TREE_LAYOUT.timelineCalendarMemoHeight : 0)
    + (node.timelineMasterOption ? TREE_LAYOUT.timelineCalendarMemoHeight : 0)
    + (node.timelineIncomingOption ? TREE_LAYOUT.timelineCalendarMemoHeight : 0)
    + (node.timelineArchiveOption ? TREE_LAYOUT.timelineCalendarMemoHeight : 0)
    + 2 * (TREE_LAYOUT.timelineCalendarPadding + TREE_LAYOUT.timelineDayBorder);
  const count = node.timelineDayOptions.length + Number(Boolean(node.timelineMemoOption));
  return count * TREE_LAYOUT.timelineDayRowHeight
    + Math.max(0, count - 1) * TREE_LAYOUT.timelineDayRowGap
    + 2 * (TREE_LAYOUT.timelineDayPadding + TREE_LAYOUT.timelineDayBorder);
}

export function timelineDayPickerOutlet(node) {
  // Browsing weeks must not shift the selected day's branches up and down.
  if (node.timelineCalendar) return timelineDayPickerHeight(node) / 2;
  const index = node.timelineMemoSelected ? node.timelineDayOptions.length
    : Math.max(0, node.timelineDayOptions.findIndex((day) => day.date === node.timelineDate));
  return TREE_LAYOUT.timelineDayPadding + TREE_LAYOUT.timelineDayBorder
    + index * (TREE_LAYOUT.timelineDayRowHeight + TREE_LAYOUT.timelineDayRowGap)
    + TREE_LAYOUT.timelineDayRowHeight / 2;
}

function isTextRoot(node) {
  return node?.textRoot === true || node?.canRenameRoot === true;
}

function timelineNavigationHeight() {
  return TREE_LAYOUT.timelineDayHeaderHeight
    + 2 * (TREE_LAYOUT.timelineDayPadding + TREE_LAYOUT.timelineDayBorder);
}

export function treeNodeMinHeight(node, isRoot = false, { compactTasks = false } = {}) {
  if (node?.dailyWorkSelector) return TREE_LAYOUT.dailyWorkSelectorHeight
    + Math.max(0, (node.dailyWorkDirections?.length || 2) - 2) * TREE_LAYOUT.workHubOptionHeight;
  if (node?.viewTaskBoard) return TREE_LAYOUT.viewBoardHeight;
  if (node?.taskPoolBoard) return TREE_LAYOUT.outgoingBoardHeight;
  if (node?.outgoingBoard) return TREE_LAYOUT.outgoingBoardHeight;
  if (node?.timelineSelectionRoot && node.timelinePlanHorizon) return node.taskViewMode === "list" ? TREE_LAYOUT.rootHeight : TREE_LAYOUT.personalPlanRootHeight;
  if (node?.personalTaskFilters) return TREE_LAYOUT.personalTaskFilterHeight;
  if (node?.timelineTaskGroupSwitch) return TREE_LAYOUT.personalTaskGroupHeight;
  if (node?.timelineDayOptions) return timelineDayPickerHeight(node);
  if (node?.timelineNavigationTitle) return timelineNavigationHeight();
  if (isRoot) return isTextRoot(node) ? TREE_LAYOUT.categoryHeight : TREE_LAYOUT.rootHeight;
  if (compactTasks && node?.kind === "task") return TREE_LAYOUT.categoryHeight;
  return isLabelNode(node) ? TREE_LAYOUT.categoryHeight : TREE_LAYOUT.nodeHeight;
}

export function treeNodeMaxHeight(node, isRoot = false) {
  if (node?.dailyWorkSelector) return treeNodeMinHeight(node, isRoot);
  if (node?.viewTaskBoard) return TREE_LAYOUT.viewBoardHeight;
  if (node?.taskPoolBoard) return TREE_LAYOUT.outgoingBoardHeight;
  if (node?.outgoingBoard) return TREE_LAYOUT.outgoingBoardHeight;
  if (node?.timelineSelectionRoot && node.timelinePlanHorizon) return node.taskViewMode === "list" ? TREE_LAYOUT.rootHeight : TREE_LAYOUT.personalPlanRootHeight;
  if (node?.personalTaskFilters) return TREE_LAYOUT.personalTaskFilterHeight;
  if (node?.timelineTaskGroupSwitch) return TREE_LAYOUT.personalTaskGroupHeight;
  if (node?.timelineDayOptions) return timelineDayPickerHeight(node);
  if (node?.timelineNavigationTitle) return timelineNavigationHeight();
  if (isRoot && !isTextRoot(node)) return TREE_LAYOUT.rootHeight;
  return isLabelNode(node) || isTextRoot(node)
    ? TREE_LAYOUT.maxCategoryHeight
    : TREE_LAYOUT.maxTaskHeight;
}

export function treeNodeMinWidth(node, isRoot = false, { compactTasks = false } = {}) {
  if (node?.taskViewMode) return TREE_LAYOUT.switchableRootWidth;
  if (node?.taskPoolBoard) return TREE_LAYOUT.taskPoolBoardWidth;
  if (node?.viewTaskBoard) return viewTaskBoardWidth(0);
  if (node?.dailyWorkBoard) return dailyWorkBoardWidth();
  if (node?.dailyWorkSelector) return TREE_LAYOUT.dailyWorkSelectorWidth;
  if (node?.timelineSelectionRoot && node.timelinePlanHorizon) return TREE_LAYOUT.personalPlanRootWidth;
  if (node?.timelineTaskHorizonGroup) return TREE_LAYOUT.personalTaskHorizonGroupWidth;
  if (node?.outgoingBoard) return TREE_LAYOUT.outgoingBoardWidth;
  if (node?.personalTaskFilters) return TREE_LAYOUT.personalTaskFilterWidth;
  if (node?.timelineTaskGroupSwitch) return TREE_LAYOUT.personalTaskGroupWidth;
  if (node?.timelineCalendar) return TREE_LAYOUT.timelineCalendarWidth;
  if (node?.timelineDayOptions) return TREE_LAYOUT.timelineDayPickerWidth;
  if (node?.timelineNavigationTitle) return TREE_LAYOUT.timelineNavigationWidth;
  if (isRoot) return isTextRoot(node) ? TREE_LAYOUT.nodeWidth : TREE_LAYOUT.rootWidth;
  if (isLabelNode(node)) return TREE_LAYOUT.textNodeMinWidth;
  if (compactTasks && node?.kind === "task") return TREE_LAYOUT.textNodeMinWidth;
  if (node?.kind === "task") return TREE_LAYOUT.taskMinWidth;
  if (node?.kind === "category") return TREE_LAYOUT.textNodeMinWidth;
  return TREE_LAYOUT.nodeWidth;
}

export function initialCollapsedTreeNodeIds(source) {
  const collapsed = new Set();

  const visit = (node) => {
    if (!node || node.quickCreate === true) return;
    const children = Array.isArray(node.children) ? node.children : [];
    if (node.fixedRoot !== true && children.length) {
      const id = String(node.id || node.sourceId || "").trim();
      if (id) collapsed.add(id);
    }
    children.forEach(visit);
  };

  const roots = source?.hidden === true
    ? (Array.isArray(source.children) ? source.children : [])
    : source ? [source] : [];
  roots.forEach(visit);
  return [...collapsed];
}

export function focusModeCollapsedTreeNodeIds(source, focusedNodeId) {
  const normalizedFocusedNodeId = String(focusedNodeId || "").trim();
  if (!source || !normalizedFocusedNodeId) return null;

  const roots = source.hidden === true
    ? (Array.isArray(source.children) ? source.children : [])
    : [source];
  let focusedPath = null;

  const findFocusedPath = (node, ancestors = []) => {
    if (!node) return false;
    const nodeId = String(node.id || node.sourceId || "").trim();
    const path = nodeId ? [...ancestors, nodeId] : ancestors;
    if (nodeId === normalizedFocusedNodeId) {
      focusedPath = new Set(path);
      return true;
    }
    return (node.children || []).some((child) => findFocusedPath(child, path));
  };

  roots.some((root) => findFocusedPath(root));
  if (!focusedPath) return null;

  const collapsed = [];
  const collectCollapsed = (node) => {
    if (!node || node.quickCreate === true) return;
    const children = Array.isArray(node.children) ? node.children : [];
    const nodeId = String(node.id || node.sourceId || "").trim();
    if (children.length && nodeId && !focusedPath.has(nodeId)) collapsed.push(nodeId);
    children.forEach(collectCollapsed);
  };
  roots.forEach(collectCollapsed);
  return collapsed;
}

function measuredNodeMetrics(node, isRoot, nodeMetrics, defaultWidth, minimumWidth, layoutOptions) {
  const minimumHeight = treeNodeMinHeight(node, isRoot, layoutOptions);
  if (isRoot && !isTextRoot(node) && !node.dailyWorkBoard && !node.viewTaskBoard) {
    return { width: defaultWidth, height: minimumHeight, afterHeight: 0 };
  }
  const measurement = nodeMetrics?.get?.(node.id);
  const measuredWidth = Number(
    measurement && typeof measurement === "object" ? measurement.width : 0,
  );
  const measuredHeight = Number(
    measurement && typeof measurement === "object" ? measurement.height : measurement,
  );
  const measuredAfterHeight = Number(
    measurement && typeof measurement === "object" ? measurement.afterHeight : 0,
  );
  return {
    width: Number.isFinite(measuredWidth) && measuredWidth > 0
      ? Math.min(node.viewTaskBoard ? viewTaskBoardWidth(TASK_WORKFLOW_DISPLAY_STATES.length)
        : node.dailyWorkBoard ? dailyWorkBoardWidth(TASK_WORKFLOW_DISPLAY_STATES.length) : TREE_LAYOUT.maxNodeWidth,
        Math.max(minimumWidth, Math.ceil(measuredWidth)))
      : defaultWidth,
    height: Number.isFinite(measuredHeight)
      ? Math.min(
        treeNodeMaxHeight(node, isRoot),
        Math.max(minimumHeight, Math.ceil(measuredHeight)),
      )
      : minimumHeight,
    afterHeight: Number.isFinite(measuredAfterHeight)
      ? Math.max(0, Math.ceil(measuredAfterHeight))
      : 0,
  };
}

export function unfinishedDescendantTaskCounts(source) {
  const counts = new Map();
  const visit = (node) => {
    if (!node || node.quickCreate) return new Set();
    const branches = (node.children || []).map(visit);
    // Merge smaller sets into the largest: repeated task references count
    // once, and deep trees do not copy every ancestor's entire task set.
    let tasks = new Set();
    for (let branch of branches) {
      if (branch.size > tasks.size) [tasks, branch] = [branch, tasks];
      for (const id of branch) tasks.add(id);
    }
    counts.set(node.id, tasks.size);
    const state = taskWorkflowStateMeta(node.workflowState ?? node.workflowStage ?? node.status).value;
    if (node.kind === "task" && !isLabelNode(node) && node.isTask !== false
      && !node.isProjectionContext && node.canViewDetails !== false
      && state !== "completed" && state !== "terminated") {
      tasks.add(String(node.taskId || node.entityId || node.id));
    }
    return tasks;
  };
  visit(source);
  return counts;
}

function buildLayoutNode(node, depth, collapsedIds, nodeMetrics, layoutOptions) {
  const sourceChildren = !node.outgoingBoard && !node.taskPoolBoard && Array.isArray(node.children) ? node.children : [];
  const isRoot = depth === 0 || node.fixedRoot === true;
  const expanded = sourceChildren.length > 0
    && (node.collapsible === false || !collapsedIds.has(node.id));
  const defaultWidth = node?.viewTaskBoard ? viewTaskBoardWidth()
    : node?.taskPoolBoard || node?.dailyWorkSelector || node?.timelineTaskHorizonGroup || node?.outgoingBoard || node?.timelineWeekOptions || node?.timelineDayOptions || node?.timelineTaskGroupSwitch || node?.personalTaskFilters || (node?.timelineSelectionRoot && node?.timelinePlanHorizon)
    ? treeNodeMinWidth(node, isRoot, layoutOptions)
    : node?.taskViewMode ? TREE_LAYOUT.switchableRootWidth
    : isRoot
    ? isTextRoot(node) ? TREE_LAYOUT.nodeWidth : TREE_LAYOUT.rootWidth
    : node?.kind === "task" && !isLabelNode(node) && !layoutOptions.compactTasks
      ? TREE_LAYOUT.taskWidth
      : TREE_LAYOUT.nodeWidth;
  const minimumWidth = treeNodeMinWidth(node, isRoot, layoutOptions);
  const { width, height, afterHeight } = measuredNodeMetrics(
    node,
    isRoot,
    nodeMetrics,
    defaultWidth,
    minimumWidth,
    layoutOptions,
  );
  const ownFootprintHeight = height + afterHeight;
  const children = expanded
    ? sourceChildren.map((child) => buildLayoutNode(child, depth + 1, collapsedIds, nodeMetrics, layoutOptions))
    : [];
  const childrenHeight = children.reduce(
    (total, child, index) => total + child.subtreeHeight + (index ? TREE_LAYOUT.verticalGap : 0),
    0,
  );

  return {
    id: node.id,
    source: node,
    depth,
    isRoot,
    expanded,
    childCount: sourceChildren.length,
    unfinishedTaskCount: layoutOptions.unfinishedTaskCounts.get(node.id) || 0,
    x: 0,
    y: 0,
    width,
    defaultWidth,
    minimumWidth,
    height,
    afterHeight,
    ownFootprintHeight,
    subtreeHeight: Math.max(ownFootprintHeight, childrenHeight),
    children,
  };
}

function positionSubtree(node, startX, startY, side = "right") {
  const subtreeHeight = node.subtreeHeight;
  if (node.isRoot && node.source.timelineCalendar) {
    // Keep the navigator's world position fixed as the selected branch grows.
    // Moving it and counter-translating the whole canvas has the same final
    // screen coordinates, but forces the calendar to be repainted on switches.
    startY -= (subtreeHeight - node.ownFootprintHeight) / 2;
  }
  node.x = startX;
  node.y = startY + (subtreeHeight - node.ownFootprintHeight) / 2;
  node.side = side;

  if (!node.children.length) return;

  const childrenHeight = node.children.reduce(
    (total, child, index) => total + child.subtreeHeight + (index ? TREE_LAYOUT.verticalGap : 0),
    0,
  );
  const childX = node.x + node.width + (node.source.timelineNavigationTitle && !node.source.timelineCalendar
    ? TREE_LAYOUT.timelineSelectorGap : TREE_LAYOUT.horizontalGap);
  let childY = startY + (subtreeHeight - childrenHeight) / 2;
  if (node.isRoot && node.source.timelineCalendar) {
    const planIndex = node.children.findIndex(child => child.source.timelineSelectionRoot && child.source.timelinePlanHorizon);
    if (planIndex >= 0) {
      const plan = node.children[planIndex];
      const above = node.children.slice(0, planIndex)
        .reduce((height, sibling) => height + sibling.subtreeHeight + TREE_LAYOUT.verticalGap, 0);
      childY = node.y + timelineDayPickerOutlet(node.source) - above
        - (plan.subtreeHeight - plan.ownFootprintHeight + plan.height) / 2;
    }
  }

  for (const child of node.children) {
    positionSubtree(child, side === "left" ? node.x - TREE_LAYOUT.horizontalGap - child.width : childX, childY, side);
    childY += child.subtreeHeight + TREE_LAYOUT.verticalGap;
  }
}

function positionTextRoot(root) {
  // Each side is stacked independently, with both stacks centred on the root.
  // Only first-level direction is authoritative; descendants follow the branch.
  const groups = ["left", "right"].map((side) => ({ side,
    children: root.children.filter((child) => (child.source.side === "left" ? "left" : "right") === side) }));
  for (const group of groups) group.height = group.children.reduce((total, child, index) =>
    total + child.subtreeHeight + (index ? TREE_LAYOUT.verticalGap : 0), 0);
  root.subtreeHeight = Math.max(root.ownFootprintHeight, ...groups.map((group) => group.height));
  root.x = TREE_LAYOUT.startX;
  root.y = TREE_LAYOUT.startY + (root.subtreeHeight - root.ownFootprintHeight) / 2;
  for (const group of groups) {
    let y = TREE_LAYOUT.startY + (root.subtreeHeight - group.height) / 2;
    for (const child of group.children) {
      const x = group.side === "left" ? root.x - TREE_LAYOUT.horizontalGap - child.width
        : root.x + root.width + TREE_LAYOUT.horizontalGap;
      positionSubtree(child, x, y, group.side);
      y += child.subtreeHeight + TREE_LAYOUT.verticalGap;
    }
  }
}

function collectTree(node, nodes, edges) {
  nodes.push(node);
  for (const child of node.children) {
    edges.push({
      id: JSON.stringify([node.id, child.id]),
      parentId: node.id,
      childId: child.id,
      x1: child.side === "left" ? node.x : node.x + node.width,
      y1: node.y + (node.source.timelineDayOptions
        ? timelineDayPickerOutlet(node.source) : node.height / 2),
      x2: child.side === "left" ? child.x + child.width : child.x,
      y2: child.y + child.height / 2,
      status: child.source.status || "doing",
    });
    collectTree(child, nodes, edges);
  }
}

function getBounds(nodes) {
  if (!nodes.length) return { minX: 0, minY: 0, maxX: 0, maxY: 0 };
  return nodes.reduce((bounds, node) => ({
    minX: Math.min(bounds.minX, node.x),
    minY: Math.min(bounds.minY, node.y),
    maxX: Math.max(bounds.maxX, node.x + node.width),
    maxY: Math.max(bounds.maxY, node.y + node.height + node.afterHeight),
  }), {
    minX: Number.POSITIVE_INFINITY,
    minY: Number.POSITIVE_INFINITY,
    maxX: Number.NEGATIVE_INFINITY,
    maxY: Number.NEGATIVE_INFINITY,
  });
}

export function createTreeLayout(source, collapsedIds = [], nodeMetrics = new Map(), layoutOptions = {}) {
  if (!source) {
    return { root: null, roots: [], nodes: [], edges: [], bounds: getBounds([]) };
  }
  layoutOptions = { ...layoutOptions,
    unfinishedTaskCounts: layoutOptions.unfinishedTaskCounts || unfinishedDescendantTaskCounts(source) };

  const collapsed = new Set(collapsedIds);
  const nodes = [];
  const edges = [];
  if (source.hidden === true) {
    const roots = (Array.isArray(source.children) ? source.children : [])
      .map((child) => buildLayoutNode(child, 0, collapsed, nodeMetrics, layoutOptions));
    let nextY = TREE_LAYOUT.startY;
    roots.forEach((root) => {
      positionSubtree(root, TREE_LAYOUT.startX, nextY);
      collectTree(root, nodes, edges);
      nextY += root.subtreeHeight + TREE_LAYOUT.forestGap;
    });
    const bounds = getBounds(nodes);
    const anchor = roots.length
      ? {
        id: source.id,
        source,
        hidden: true,
        x: bounds.minX,
        y: (bounds.minY + bounds.maxY) / 2,
        width: 0,
        height: 0,
      }
      : null;
    return { root: anchor, roots, nodes, edges, bounds };
  }

  const root = buildLayoutNode(source, 0, collapsed, nodeMetrics, layoutOptions);
  if (source.textDocumentNode && source.textRoot) positionTextRoot(root);
  else positionSubtree(root, TREE_LAYOUT.startX, TREE_LAYOUT.startY);
  collectTree(root, nodes, edges);

  return {
    root,
    roots: [root],
    nodes,
    edges,
    bounds: getBounds(nodes),
  };
}

export function edgePath(edge) {
  const middleX = (edge.x1 + edge.x2) / 2;
  return `M ${edge.x1} ${edge.y1} H ${middleX} V ${edge.y2} H ${edge.x2}`;
}
