<script setup>
import { computed, getCurrentInstance, nextTick, onBeforeUnmount, onMounted, provide, ref, shallowRef, watch } from "vue";

import MindMapNode from "@/components/MindMapNode.vue";
import MindMapScene from "@/components/MindMapScene.vue";
import { MIND_MAP_VIEWPORT, VIEWPORT_NODE_THRESHOLD, mindMapRenderWindow, visibleMindMapLayout } from "@/mindMapViewport";
import MindMapDragPointer from "@/components/MindMapDragPointer.vue";
import { canContainKind } from "@/taskData";
import { clampMindMapPan, shouldShowMindMapMinimap } from "@/taskMindMapMinimap";
import { createMindMapWheelGesture } from "@/mindMapWheelGesture";
import { isTaskWorkflowColorEnabled } from "@/taskTreeWorkflowFilter";
import { visualNodeKind } from "@/taskNodePresentation";
import { calendarDate } from "@/taskCalendar";
import { departmentLayoutDrop } from "@/taskDepartmentHierarchy";
import { NODE_DRAG_THRESHOLD, resolveTreeDrop, supportsRelativeTreeDrop } from "@/taskTreeDrop";
import { isTodoTimelineStructureNode } from "@/taskTodoTimelineFocus";
import { isPersonalTaskGroup, personalTaskGroupMoveError } from "@/taskPersonalTaskGroups";
import { archiveDrop } from "@/taskManualArchive";
import { TASK_WORKFLOW_DISPLAY_STATES as TASK_WORKFLOW_STATES, taskWorkflowTodayDateOnly } from "@/taskWorkflow";
import { TREE_LAYOUT, createTreeLayout, dailyWorkBoardWidth, viewTaskBoardWidth, edgePath, unfinishedDescendantTaskCounts } from "@/treeLayout";
import { registerTaskProcessCanvas } from "@/useTaskProcessAnchor";

const MIN_ZOOM = 0.3;
const MAX_ZOOM = 2;
const WHEEL_ZOOM_SENSITIVITY = 0.001;
const MAX_WHEEL_ZOOM_STEP = 0.1;
const PINCH_ZOOM_SENSITIVITY = 0.002;
const MAX_PINCH_ZOOM_STEP = 0.2;
const INITIAL_VIEW_PADDING = 24;
const VIEW_BOARD_FILTER_INSET = 36;
const PAN_VISIBLE_MARGIN = 50;
const KEYBOARD_PAN_STEP = 36;
const FOCUS_REVEAL_PADDING = 24;
const DETAIL_FOCUS_SELECTOR = '[data-platform-detail-presentation="drawer"][aria-labelledby="task-node-detail-title"]:not([aria-hidden="true"]) .platform-detail-drawer-panel';
const DETAIL_FOCUS_FRAME_COUNT = 2;
const NODE_FOCUS_ANIMATION_MS = 320;
const DROP_EDGE_MAX_PX = 18;
const DROP_EDGE_MIN_PX = 6;
const DROP_GUIDE_OVERHANG = 10;
const DROP_GUIDE_CARD_OFFSET = 6;
const MINIMAP_WIDTH = 204;
const MINIMAP_HEIGHT = 140;
const MINIMAP_PADDING = 0;
const MINIMAP_SCREEN_INSET = 20;
const MINIMAP_MIN_HIT_SIZE = 18;
const INACTIVE_NODE_EDITOR = Object.freeze({});

const props = defineProps({
  node: { type: Object, required: true },
  workflowFilterStates: { type: Array, default: () => TASK_WORKFLOW_STATES.map((state) => state.value) },
  workflowFilterToday: { type: String, default: () => taskWorkflowTodayDateOnly() },
  selectedId: { type: String, default: "" },
  selectedIds: { type: Array, default: () => [] },
  collapsedIds: { type: Array, default: () => [] },
  zoom: { type: Number, default: 1 },
  initialViewport: { type: Object, default: null },
  label: { type: String, default: "任务结构树状图" },
  dragEnabled: { type: Boolean, default: false },
  externalDropEnabled: { type: Boolean, default: false },
  cutNodeId: { type: String, default: "" },
  cutNodeIds: { type: Array, default: () => [] },
  clipboardSourceId: { type: String, default: "" },
  clipboardSourceTreeKey: { type: String, default: "" },
  clipboardMode: { type: String, default: "" },
  clipboardKind: { type: String, default: "" },
  clipboardBusy: { type: Boolean, default: false },
  supportsTaskNodes: { type: Boolean, default: true },
  virtualize: { type: Boolean, default: false },
  typeToEdit: { type: Boolean, default: false },
  detailOpen: { type: Boolean, default: false },
  detailFocusId: { type: String, default: "" },
  showGlobalMinimap: { type: Boolean, default: false },
  minimapBottomInset: { type: Number, default: MINIMAP_SCREEN_INSET },
  showTaskWorkflowState: { type: Boolean, default: true },
  showTaskPlanningHorizon: { type: Boolean, default: true },
  showTaskSource: { type: Boolean, default: true },
  showTaskAssignee: { type: Boolean, default: true },
  showTaskEstimatedCompletionDate: { type: Boolean, default: true },
  searchActive: { type: Boolean, default: false },
  searchMatchIds: { type: Array, default: () => [] },
  searchCurrentId: { type: String, default: "" },
  branchContextMenuEnabled: { type: Boolean, default: true },
  nodeRename: { type: Object, default: () => ({}) },
  shortcutCreateKind: { type: String, default: "category" },
  inlineMetaEditor: { type: Object, default: () => ({}) },
  assigneeOptions: { type: Array, default: () => [] },
  renameMetaOpen: { type: Boolean, default: false },
  renameMetaSaving: { type: Boolean, default: false },
  workflowSavingTaskId: { type: String, default: "" },
  viewModeBusy: { type: Boolean, default: false },
});

const emit = defineEmits([
  "select",
  "selection-change",
  "toggle",
  "view-mode-change",
  "zoom-change",
  "node-cancel-cut",
  "move",
  "move-rejected",
  "node-copy",
  "node-cut",
  "node-paste",
  "external-drag",
  "external-drag-end",
  "external-drop",
  "list-reference-drag",
  "context-menu",
  "dismiss-context-menu",
  "node-rename-start",
  "node-rename-input",
  "node-rename-save",
  "node-rename-cancel",
  "node-assignee-mention-select",
  "node-meta-edit",
  "task-complete",
  "task-accept",
  "reminder-action",
  "timeline-month-change",
  "timeline-week-change",
  "timeline-day-change",
  "timeline-calendar-browse",
  "timeline-person-change",
  "timeline-task-drag-start",
  "timeline-task-reschedule",
  "timeline-memo",
  "timeline-all",
  "personal-task-group-change",
  "personal-task-filter-change",
  "daily-work-direction-change",
  "timeline-incoming",
  "timeline-archived",
  "timeline-today",
  "node-quick-create",
]);

const container = ref(null);
const minimap = ref(null);
const pan = ref({ x: 0, y: 0 });
const canvasSize = ref({ width: 0, height: 0 });
const minimapScreenPosition = ref({ left: 0, top: 0 });
const panning = ref(false);
const minimapDragging = ref(false);
const pointerFocused = ref(false);
const draggingId = ref("");
const draggingIds = ref([]);
const calendarDrop = ref(null);
const suppressCalendarSelect = ref(false);
const calendarDragActive = computed(() => externalDropKind.value === "calendar-reference" || Boolean(draggingId.value
  && treeIndex.value.byId.get(draggingId.value)?.timelineProjection));
const dropTargetId = ref("");
const dropState = ref("");
const dropPlacement = ref("");
const dropSide = ref("");
const dropOperation = ref("");
const dropGuide = ref(null);
const dropMessage = ref("");
const externalDropKind = ref("");
const suppressSelectId = ref("");
const suppressRenameId = ref("");
const selectionBox = ref(null);
const selectionPreviewIds = ref([]);
const dragSourceTitle = ref("");
const dragPointerIndicator = ref(null);
const viewAnimating = ref(false);
const nodeMetrics = shallowRef(new Map());
const pendingNodeMetrics = new Map();
let nodeMetricsFrame = null;
let pendingColumnViewportPreservation = false;
let preservingColumnViewport = false;
const searchMatches = computed(() => new Set(props.searchMatchIds));
const committedSelectionIds = computed(() => {
  const ids = new Set((props.selectedIds || []).map((id) => String(id || "")).filter(Boolean));
  if (props.selectedId) ids.add(String(props.selectedId));
  return ids;
});
const renderedSelectionIds = computed(() => (
  selectionBox.value ? new Set(selectionPreviewIds.value) : committedSelectionIds.value
));
const selectionBoxStyle = computed(() => {
  const box = selectionBox.value;
  if (!box) return undefined;
  return {
    left: `${box.left}px`,
    top: `${box.top}px`,
    width: `${box.width}px`,
    height: `${box.height}px`,
  };
});
const sourceNodeIds = computed(() => {
  const ids = new Set();
  const visit = (node) => {
    if (!node) return;
    ids.add(node.id);
    (node.children || []).forEach(visit);
  };
  visit(props.node);
  return ids;
});
const compactTaskCards = computed(() => !(
  props.showTaskWorkflowState
  || props.showTaskPlanningHorizon
  || props.showTaskAssignee
  || props.showTaskEstimatedCompletionDate
));
const unfinishedTaskCounts = computed(() => props.node.textDocumentNode ? new Map() : unfinishedDescendantTaskCounts(props.node));
const layout = computed(() => createTreeLayout(
  props.node,
  props.collapsedIds,
  nodeMetrics.value,
  { compactTasks: compactTaskCards.value, unfinishedTaskCounts: unfinishedTaskCounts.value },
));
const layoutNodeById = computed(() => new Map(
  layout.value.nodes.map((layoutNode) => [layoutNodeKey(layoutNode), layoutNode]),
));
const viewBoardTopInset = computed(() => layout.value.nodes.some(node => node.source.viewTaskBoard) ? VIEW_BOARD_FILTER_INSET : 0);
const transformStyle = computed(() => ({
  transform: `translate(${pan.value.x}px, ${pan.value.y}px) scale(${props.zoom})`,
}));
provide(MIND_MAP_VIEWPORT, computed(() => `${pan.value.x}:${pan.value.y}:${props.zoom}`));
const minimapClipId = `task-mindmap-minimap-clip-${getCurrentInstance()?.uid ?? "default"}`;
const minimapViewportMaskId = `task-mindmap-minimap-viewport-mask-${getCurrentInstance()?.uid ?? "default"}`;
const minimapStyle = computed(() => ({
  left: `${minimapScreenPosition.value.left}px`,
  top: `${minimapScreenPosition.value.top}px`,
}));
const canvasViewport = computed(() => {
  const zoom = Number.isFinite(Number(props.zoom)) && Number(props.zoom) > 0
    ? Number(props.zoom)
    : 1;
  return {
    x: -pan.value.x / zoom,
    y: -pan.value.y / zoom,
    width: canvasSize.value.width / zoom,
    height: canvasSize.value.height / zoom,
  };
});
const renderWindow = shallowRef(null);
const focusedNodeId = ref("");
const processAnchorNodeId = ref("");
watch([canvasViewport, () => props.zoom], ([viewport, zoom]) => {
  renderWindow.value = mindMapRenderWindow(viewport, zoom, renderWindow.value);
}, { immediate: true });
const renderedLayout = computed(() => {
  const full = layout.value;
  if (!props.virtualize || full.nodes.length < VIEWPORT_NODE_THRESHOLD) return full;
  const pinned = new Set([...renderedSelectionIds.value, ...draggingIds.value,
    focusedNodeId.value, props.nodeRename?.nodeId, props.inlineMetaEditor?.nodeId,
    props.detailFocusId, props.searchCurrentId, dropTargetId.value, processAnchorNodeId.value]);
  // Offscreen cards use estimated dimensions until they enter the render window.
  return visibleMindMapLayout(full, renderWindow.value, node => {
    const source = node.source;
    return pinned.has(layoutNodeKey(node))
      || source.fixedRoot || source.quickCreate || source.timelineCalendar
      || source.timelineTaskGroupSwitch || source.taskPoolBoard || source.outgoingBoard
      || source.dailyWorkBoard;
  });
});
// Forwarded workspace slots are marked dynamic by Vue. Their wrapper must not
// force the scene to update for zoom alone. The slot still tracks its own
// business dependencies (including calendar/board state and nested editors).
const scenePropKeys = Object.keys(props).filter(key => ![
  "zoom", "initialViewport", "showGlobalMinimap", "minimapBottomInset", "detailOpen",
].includes(key));
const sceneInputs = computed(() => [
  ...scenePropKeys.map(key => props[key]), renderedLayout.value, renderedSelectionIds.value,
  dropGuide.value, dropPlacement.value, dropState.value, dropTargetId.value, dropSide.value,
  draggingKind.value, draggingIds.value, externalDropKind.value, calendarDragActive.value,
  calendarDrop.value, suppressCalendarSelect.value, suppressSelectId.value, suppressRenameId.value,
]);
const minimapGeometry = computed(() => {
  if (!layout.value.nodes.length) return null;
  const { minX, minY, maxX, maxY } = layout.value.bounds;
  const worldWidth = Math.max(1, maxX - minX);
  const worldHeight = Math.max(1, maxY - minY);
  const innerWidth = MINIMAP_WIDTH - MINIMAP_PADDING * 2;
  const innerHeight = MINIMAP_HEIGHT - MINIMAP_PADDING * 2;
  const scale = Math.min(innerWidth / worldWidth, innerHeight / worldHeight);
  const plotWidth = worldWidth * scale;
  const plotHeight = worldHeight * scale;
  const offsetX = MINIMAP_WIDTH - MINIMAP_PADDING - plotWidth;
  const offsetY = MINIMAP_HEIGHT - MINIMAP_PADDING - plotHeight;
  const viewport = canvasViewport.value;
  const viewportRect = {
    x: offsetX + (viewport.x - minX) * scale,
    y: offsetY + (viewport.y - minY) * scale,
    width: viewport.width * scale,
    height: viewport.height * scale,
  };
  const hitWidth = Math.max(MINIMAP_MIN_HIT_SIZE, viewportRect.width);
  const hitHeight = Math.max(MINIMAP_MIN_HIT_SIZE, viewportRect.height);
  const viewportHitRect = {
    x: viewportRect.x + (viewportRect.width - hitWidth) / 2,
    y: viewportRect.y + (viewportRect.height - hitHeight) / 2,
    width: hitWidth,
    height: hitHeight,
  };

  return {
    minX,
    minY,
    maxX,
    maxY,
    worldWidth,
    worldHeight,
    scale,
    offsetX,
    offsetY,
    plotWidth,
    plotHeight,
    viewport,
    viewportRect,
    viewportHitRect,
    transform: `translate(${offsetX} ${offsetY}) scale(${scale}) translate(${-minX} ${-minY})`,
  };
});
const minimapVisible = computed(() => {
  if (!props.showGlobalMinimap) return false;
  const geometry = minimapGeometry.value;
  if (!geometry || canvasSize.value.width <= 0 || canvasSize.value.height <= 0) return false;
  return shouldShowMindMapMinimap(geometry.viewport, geometry);
});
const minimapTreeTransform = computed(() => minimapGeometry.value?.transform);
const minimapTreeScale = computed(() => minimapGeometry.value?.scale || 1);
const treeIndex = computed(() => {
  const byId = new Map();
  const parentById = new Map();

  function visit(node, parent = null) {
    if (!node) return;
    byId.set(node.id, node);
    if (parent) parentById.set(node.id, parent.id);
    (node.children || []).forEach((child) => visit(child, node));
  }

  visit(props.node);
  return { byId, parentById };
});
const timelineEntityKey = (node) => node?.timelineProjection
  ? `${node.timelineDate}:${node.kind}:${node.kind === "task"
    ? node.timelineDailyIncoming ? `reminder:${node.taskId}`
      : node.timelineNodeId ? `position:${node.timelineNodeId}` : node.taskId || node.entityId
    : node.timelineCategoryId}` : "";
const timelineCanonicalNodes = computed(() => new Map([...treeIndex.value.byId.values()]
  .filter((node) => node.timelineProjection && !node.dailyWorkTask && !node.timelineOtherProjectionRootId && ["task", "category"].includes(node.kind))
  .map((node) => [timelineEntityKey(node), node])));
const draggingKind = computed(() => (
  draggingIds.value.length > 1
    ? "mixed"
    : treeIndex.value.byId.get(draggingId.value)?.kind || ""
));
const dragHint = computed(() => {
  const target = treeIndex.value.byId.get(dropTargetId.value);
  const sourceCount = Math.max(1, dragSession?.sourceIds?.length || 0);
  const subject = sourceCount > 1 ? `${sourceCount} 个节点` : "当前节点";
  const placementLabel = dropPlacement.value === "before"
    ? "之前"
    : dropPlacement.value === "after" ? "之后" : "下面";
  if (dropState.value === "valid" && target) {
    if (dropSide.value) return `将${subject}放到根节点${dropSide.value === "left" ? "左" : "右"}侧，整条分支向${dropSide.value === "left" ? "左" : "右"}展开`;
    return dropOperation.value === "copy"
      ? `将复制${subject}到${target.title}${placementLabel}，原节点保留`
      : `将${subject}放到${target.title}${placementLabel}`;
  }
  if (dropState.value === "invalid" && target) return `不能放到${target.title}${placementLabel}`;
  return sourceCount > 1 ? `正在移动 ${sourceCount} 个节点` : "正在移动";
});

watch(
  () => props.node?.id,
  (nextId, previousId) => {
    if (previousId && nextId !== previousId) {
      pendingNodeMetrics.clear();
      pendingColumnViewportPreservation = false;
      preservingColumnViewport = false;
      if (nodeMetrics.value.size) nodeMetrics.value = new Map();
    }
  },
  { flush: "sync" },
);

watch(sourceNodeIds, (ids) => {
  if ([...nodeMetrics.value.keys()].every((id) => ids.has(id))) return;
  nodeMetrics.value = new Map([...nodeMetrics.value].filter(([id]) => ids.has(id)));
}, { flush: "post" });

let activePointerId = null;
let activePanButton = -1;
let panStart = { pointerX: 0, pointerY: 0, panX: 0, panY: 0 };
let rightPanMoved = false;
let rightPanWithNodeDrag = false;
let rightContextMenuSeen = false;
let pendingRightContextMenu = null;
let suppressNextMouseContextMenu = false;
let contextMenuSuppressTimer = null;
let dragSession = null;
let dragSuppressTimer = null;
let renameSuppressTimer = null;
let resizeObserver = null;
let initialized = false;
let pendingZoom = null;
let wheelZoomRemainder = 0;
const wheelGesture = createMindMapWheelGesture();
let viewAdjustedByUser = false;
let previousSize = { width: 0, height: 0 };
let detailFocusFrame = null;
let detailFocusTimer = null;
let detailFocusRequest = 0;
let viewAnimationFrame = null;
let viewAnimationRequest = 0;
let viewAnimationTarget = null;
let pointerFixedRootId = "";
let searchLocationRequest = 0;
let minimapDragSession = null;
let selectionSession = null;

function markViewAdjustedByUser() {
  viewAdjustedByUser = true;
  cancelViewAnimation();
  if (props.detailOpen) cancelDetailFocus();
}

function requestAnimationFrameSafe(callback) {
  if (typeof window.requestAnimationFrame === "function") {
    return { id: window.requestAnimationFrame(callback), raf: true };
  }
  return { id: window.setTimeout(callback, 0), raf: false };
}

function cancelAnimationFrameSafe(handle) {
  if (!handle) return;
  if (handle.raf && typeof window.cancelAnimationFrame === "function") {
    window.cancelAnimationFrame(handle.id);
  } else {
    window.clearTimeout(handle.id);
  }
}

function cancelViewAnimation() {
  viewAnimationRequest += 1;
  cancelAnimationFrameSafe(viewAnimationFrame);
  viewAnimationFrame = null;
  viewAnimationTarget = null;
  viewAnimating.value = false;
}

function constrainedPan(candidate, zoom = props.zoom) {
  if (!Number.isFinite(candidate?.x) || !Number.isFinite(candidate?.y)) return null;
  const width = canvasSize.value.width || container.value?.clientWidth || 0;
  const height = canvasSize.value.height || container.value?.clientHeight || 0;
  return clampMindMapPan(
    candidate,
    layout.value.bounds,
    { width, height },
    zoom,
    PAN_VISIBLE_MARGIN,
  ) || { x: candidate.x, y: candidate.y };
}

function setPan(candidate, { zoom = props.zoom } = {}) {
  const next = constrainedPan(candidate, zoom);
  if (!next) return false;
  if (next.x === pan.value.x && next.y === pan.value.y) return false;
  pan.value = next;
  return true;
}

function animatePanTo(target) {
  const constrainedTarget = constrainedPan(target);
  if (!constrainedTarget) return;
  if (
    viewAnimating.value
    && viewAnimationTarget
    && Math.abs(viewAnimationTarget.x - constrainedTarget.x) < 0.5
    && Math.abs(viewAnimationTarget.y - constrainedTarget.y) < 0.5
  ) return;

  const start = constrainedPan(pan.value) || { ...pan.value };
  setPan(start);
  const delta = { x: constrainedTarget.x - start.x, y: constrainedTarget.y - start.y };
  cancelViewAnimation();
  if (
    (Math.abs(delta.x) < 0.5 && Math.abs(delta.y) < 0.5)
    || window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches
  ) {
    setPan(constrainedTarget);
    return;
  }

  const request = viewAnimationRequest;
  const startedAt = window.performance?.now?.() ?? Date.now();
  viewAnimationTarget = { ...constrainedTarget };
  viewAnimating.value = true;

  const step = (timestamp) => {
    if (request !== viewAnimationRequest) return;
    const now = Number.isFinite(timestamp)
      ? timestamp
      : window.performance?.now?.() ?? Date.now();
    const progress = Math.min(1, Math.max(0, (now - startedAt) / NODE_FOCUS_ANIMATION_MS));
    const eased = progress * progress * (3 - 2 * progress);
    setPan({
      x: start.x + delta.x * eased,
      y: start.y + delta.y * eased,
    });
    if (progress < 1) {
      viewAnimationFrame = requestAnimationFrameSafe(step);
      return;
    }
    viewAnimationFrame = null;
    viewAnimationTarget = null;
    viewAnimating.value = false;
  };

  viewAnimationFrame = requestAnimationFrameSafe(step);
}

function cancelDetailFocus() {
  detailFocusRequest += 1;
  cancelAnimationFrameSafe(detailFocusFrame);
  detailFocusFrame = null;
  window.clearTimeout(detailFocusTimer);
  detailFocusTimer = null;
}

function detailFocusNodeKey(layoutNode) {
  return layoutNode?.source?.sourceId || layoutNode?.source?.id || "";
}

function detailDrawerFinalLeft() {
  const panels = [...document.querySelectorAll(DETAIL_FOCUS_SELECTOR)]
    .filter((panel) => {
      const rect = panel.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0;
    });
  const panel = panels[panels.length - 1];
  if (!panel) return null;

  // The drawer animates with translateX while remaining right-aligned. Use
  // its rendered width and the fixed root's right edge so the target is the
  // final resting position even during the opening transition.
  const panelRect = panel.getBoundingClientRect();
  const rootRect = panel.parentElement?.getBoundingClientRect?.();
  const rightEdge = Number.isFinite(rootRect?.right) && rootRect.width > 0
    ? rootRect.right
    : window.innerWidth;
  return rightEdge - panelRect.width;
}

function refreshCanvasViewportSize() {
  if (!container.value) return;
  const canvasRect = container.value.getBoundingClientRect();
  let width = canvasRect.width || container.value.clientWidth || 0;
  if (props.detailOpen) {
    const drawerLeft = detailDrawerFinalLeft();
    if (Number.isFinite(drawerLeft)) {
      width = Math.max(0, Math.min(canvasRect.right, drawerLeft) - canvasRect.left);
    }
  }
  canvasSize.value = {
    width,
    height: canvasRect.height || container.value.clientHeight || 0,
  };
  minimapScreenPosition.value = {
    left: canvasRect.left + Math.max(0, width - MINIMAP_WIDTH - MINIMAP_SCREEN_INSET),
    top: canvasRect.bottom - MINIMAP_HEIGHT - props.minimapBottomInset,
  };
}

function nodeFocusTarget(focusId, { detail = false } = {}) {
  if (!focusId || !container.value) return null;
  let layoutNode = layout.value.nodes.find(
    (item) => detailFocusNodeKey(item) === focusId,
  );
  if (!layoutNode) {
    const card = [...(container.value.querySelectorAll('.task-outgoing-board [data-node-id]') || [])]
      .find(element => element.dataset.nodeId === focusId)
      || (focusId === props.searchCurrentId && container.value.querySelector('.task-outgoing-board [data-search-current="true"]'));
    if (card) {
      const rect = card.getBoundingClientRect(), canvas = container.value.getBoundingClientRect();
      layoutNode = { x: (rect.left - canvas.left - pan.value.x) / props.zoom,
        y: (rect.top - canvas.top - pan.value.y) / props.zoom, width: rect.width / props.zoom, height: rect.height / props.zoom };
    }
  }
  if (!layoutNode) return null;

  const canvasRect = container.value.getBoundingClientRect();
  if (canvasRect.width <= 0 || canvasRect.height <= 0) return null;

  let visibleRight = canvasRect.right;
  if (detail) {
    const drawerLeft = detailDrawerFinalLeft();
    // Do not fall back to the full canvas while Teleport is still mounting the
    // drawer. The scheduled retry will run once the panel is measurable.
    if (!Number.isFinite(drawerLeft)) return null;
    visibleRight = Math.min(canvasRect.right, drawerLeft);
  }
  const visibleWidth = visibleRight - canvasRect.left;
  // A full-width drawer (for example a narrow viewport) leaves no usable
  // brain-map area. Keep the existing view in that case rather than moving
  // the node behind the drawer.
  if (visibleWidth <= 1) return null;

  const zoom = Number.isFinite(Number(props.zoom)) && Number(props.zoom) > 0
    ? Number(props.zoom)
    : 1;
  return {
    x: visibleWidth / 2 - (layoutNode.x + layoutNode.width / 2) * zoom,
    y: canvasRect.height / 2 - (layoutNode.y + layoutNode.height / 2) * zoom,
  };
}

function focusNode(focusId, options) {
  const target = nodeFocusTarget(focusId, options);
  if (!target) return;
  viewAdjustedByUser = true;
  animatePanTo(target);
}

function focusDetailNode() {
  if (!props.detailOpen || !props.detailFocusId) return;
  // List cards open their drawer in place. Explicit search/source navigation
  // still calls focusNode directly and can locate the requested task.
  const inViewList = layout.value.nodes.some(({ source }) => source?.viewTaskBoard
    && source.viewTasks?.some(task => task.id === props.detailFocusId
      || task.sourceId === props.detailFocusId || task.viewOccurrenceIds?.includes(props.detailFocusId)));
  if (inViewList) return;
  focusNode(props.detailFocusId, { detail: true });
}

function scheduleDetailFocus() {
  cancelDetailFocus();
  cancelViewAnimation();
  if (!props.detailOpen || !props.detailFocusId) return;

  const request = detailFocusRequest;
  let framesRemaining = DETAIL_FOCUS_FRAME_COUNT;
  const run = () => {
    if (request !== detailFocusRequest) return;
    if (framesRemaining > 0) {
      framesRemaining -= 1;
      detailFocusFrame = requestAnimationFrameSafe(run);
      return;
    }
    detailFocusFrame = null;
    refreshCanvasViewportSize();
    focusDetailNode();
  };
  detailFocusFrame = requestAnimationFrameSafe(run);
  // A delayed pass covers data/layout updates that land while the drawer's
  // entrance transition is still running. The final-left calculation makes
  // this idempotent, so a second pass never compounds the translation.
  detailFocusTimer = window.setTimeout(() => {
    detailFocusTimer = null;
    if (request === detailFocusRequest) {
      refreshCanvasViewportSize();
      focusDetailNode();
    }
  }, 260);
}

function positionDragPointer(clientX, clientY) {
  dragPointerIndicator.value?.setPosition(clientX, clientY);
}

function clampZoom(value) {
  return Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Number(value.toFixed(2))));
}

function fitZoom(maxZoom = 1) {
  if (!container.value || !layout.value.root) return null;
  const { minX, minY, maxX, maxY } = layout.value.bounds;
  const treeWidth = maxX - minX;
  const treeHeight = maxY - minY;
  const availableWidth = container.value.clientWidth - INITIAL_VIEW_PADDING * 2;
  const availableHeight = container.value.clientHeight - INITIAL_VIEW_PADDING * 2 - viewBoardTopInset.value;
  if (treeWidth <= 0 || treeHeight <= 0 || availableWidth <= 0 || availableHeight <= 0) return null;

  const exactZoom = Math.min(maxZoom, availableWidth / treeWidth, availableHeight / treeHeight);
  // Rounding a fit ratio up can leave the far edge clipped by a few pixels.
  return Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.floor(exactZoom * 100) / 100));
}

function centerTree(zoom = props.zoom) {
  if (!container.value || !layout.value.root) return;
  const { minX, minY, maxX, maxY } = layout.value.bounds;
  const treeWidth = (maxX - minX) * zoom;
  const treeHeight = (maxY - minY) * zoom;
  const availableWidth = container.value.clientWidth;
  const availableHeight = container.value.clientHeight - viewBoardTopInset.value;
  const fitsHorizontally = treeWidth <= availableWidth - INITIAL_VIEW_PADDING * 2;
  const fitsVertically = treeHeight <= availableHeight - INITIAL_VIEW_PADDING * 2;
  setPan({
    x: fitsHorizontally
      ? (availableWidth - treeWidth) / 2 - minX * zoom
      : INITIAL_VIEW_PADDING - minX * zoom,
    y: viewBoardTopInset.value + (fitsVertically
      ? (availableHeight - treeHeight) / 2 - minY * zoom
      : INITIAL_VIEW_PADDING - minY * zoom),
  }, { zoom });
  initialized = true;
}

function fitTree({ resetUserView = false } = {}) {
  if (!container.value || !layout.value.root) return;

  const nextZoom = fitZoom(viewAdjustedByUser && !resetUserView ? props.zoom : 1);
  if (nextZoom === null) return;
  centerTree(nextZoom);
  if (resetUserView) viewAdjustedByUser = false;
  if (nextZoom === props.zoom) return;

  pendingZoom = nextZoom;
  emit("zoom-change", nextZoom);
}

function zoomAt(nextZoom, clientX, clientY) {
  const currentZoom = pendingZoom ?? props.zoom;
  const normalizedZoom = clampZoom(nextZoom);
  if (!container.value || normalizedZoom === currentZoom) return;

  const rect = container.value.getBoundingClientRect();
  const anchorX = Number.isFinite(clientX) ? clientX - rect.left : rect.width / 2;
  const anchorY = Number.isFinite(clientY) ? clientY - rect.top : rect.height / 2;
  const ratio = normalizedZoom / currentZoom;
  setPan({
    x: anchorX - (anchorX - pan.value.x) * ratio,
    y: anchorY - (anchorY - pan.value.y) * ratio,
  }, { zoom: normalizedZoom });
  markViewAdjustedByUser();
  pendingZoom = normalizedZoom;
  emit("zoom-change", normalizedZoom);
}

function minimapPointerWorld(event, { requirePlotHit = false } = {}) {
  const geometry = minimapGeometry.value;
  const matrix = minimap.value?.getScreenCTM?.();
  if (!geometry || !matrix) return null;
  const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
  if (
    requirePlotHit
    && (
      point.x < geometry.offsetX
      || point.x > geometry.offsetX + geometry.plotWidth
      || point.y < geometry.offsetY
      || point.y > geometry.offsetY + geometry.plotHeight
    )
  ) return null;
  return {
    x: geometry.minX + (point.x - geometry.offsetX) / geometry.scale,
    y: geometry.minY + (point.y - geometry.offsetY) / geometry.scale,
  };
}

function moveViewportFromMinimap(pointer) {
  const geometry = minimapGeometry.value;
  if (!geometry || !minimapDragSession || !pointer) return;
  const viewport = geometry.viewport;
  const worldX = pointer.x - viewport.width / 2;
  const worldY = pointer.y - viewport.height / 2;
  const zoom = Number.isFinite(Number(props.zoom)) && Number(props.zoom) > 0
    ? Number(props.zoom)
    : 1;
  markViewAdjustedByUser();
  setPan({ x: -worldX * zoom, y: -worldY * zoom }, { zoom });
}

function handleMinimapPointerDown(event) {
  if (event.button !== 0 || minimapDragSession) return;
  const geometry = minimapGeometry.value;
  const pointer = minimapPointerWorld(event, { requirePlotHit: true });
  if (!geometry || !pointer) return;
  minimapDragSession = { pointerId: event.pointerId };
  minimapDragging.value = true;
  minimap.value?.setPointerCapture?.(event.pointerId);
  moveViewportFromMinimap(pointer);
}

function handleMinimapPointerMove(event) {
  if (!minimapDragSession || event.pointerId !== minimapDragSession.pointerId) return;
  if (event.pointerType === "mouse" && event.buttons === 0) {
    finishMinimapDrag(event);
    return;
  }
  if (event.cancelable) event.preventDefault();
  moveViewportFromMinimap(minimapPointerWorld(event));
}

function finishMinimapDrag(event) {
  if (!minimapDragSession) return;
  if (event?.pointerId !== undefined && event.pointerId !== minimapDragSession.pointerId) return;
  const pointerId = minimapDragSession.pointerId;
  if (minimap.value?.hasPointerCapture?.(pointerId)) {
    minimap.value.releasePointerCapture(pointerId);
  }
  minimapDragSession = null;
  minimapDragging.value = false;
}

function minimapNodeClasses(layoutNode) {
  const source = layoutNode.source || {};
  const status = source.workflowState || source.status || "";
  return [
    `kind-${visualNodeKind(source)}`,
    source.fixedRoot ? "is-fixed-root" : "",
    status ? `status-${status}` : "",
    isTaskWorkflowColorEnabled(source, props.workflowFilterStates, props.workflowFilterToday) ? "" : "is-workflow-color-muted",
    renderedSelectionIds.value.has(layoutNodeKey(layoutNode)) ? "is-selected" : "",
  ].filter(Boolean);
}

function pointerPositionInCanvas(event) {
  const rect = container.value?.getBoundingClientRect?.();
  if (!rect || rect.width <= 0 || rect.height <= 0) return null;
  return {
    x: Math.min(rect.width, Math.max(0, event.clientX - rect.left)),
    y: Math.min(rect.height, Math.max(0, event.clientY - rect.top)),
  };
}

function selectableLayoutNodeId(layoutNode) {
  const source = layoutNode?.source || {};
  if (source.quickCreate === true || source.timelineUnavailable === true || source.timelineCalendar === true) return "";
  if (source.fixedRoot === true || isTodoTimelineStructureNode(source)) return String(source.id || layoutNode?.id || "");
  if (source.virtual || source.kind === "map") return "";
  return String(source.sourceId || source.id || layoutNode?.id || "");
}

function marqueeHitIds(box) {
  const zoom = Number.isFinite(Number(props.zoom)) && Number(props.zoom) > 0
    ? Number(props.zoom)
    : 1;
  const right = box.left + box.width;
  const bottom = box.top + box.height;
  return layout.value.nodes.flatMap((layoutNode) => {
    const id = selectableLayoutNodeId(layoutNode);
    if (!id) return [];
    const nodeLeft = pan.value.x + layoutNode.x * zoom;
    const nodeTop = pan.value.y + layoutNode.y * zoom;
    const nodeRight = nodeLeft + layoutNode.width * zoom;
    const nodeBottom = nodeTop + layoutNode.height * zoom;
    return nodeRight >= box.left
      && nodeLeft <= right
      && nodeBottom >= box.top
      && nodeTop <= bottom
      ? [id]
      : [];
  });
}

function marqueeResultIds(hitIds, session = selectionSession) {
  if (!session?.additive) return hitIds;
  const hitSet = new Set(hitIds);
  const baselineSet = new Set(session.baselineIds);
  return [
    ...session.baselineIds.filter((id) => !hitSet.has(id)),
    ...hitIds.filter((id) => !baselineSet.has(id)),
  ];
}

function updateSelectionMarquee(event) {
  if (!selectionSession) return false;
  const point = pointerPositionInCanvas(event);
  if (!point) return false;
  const deltaX = point.x - selectionSession.startX;
  const deltaY = point.y - selectionSession.startY;
  if (!selectionSession.dragging && Math.hypot(deltaX, deltaY) < NODE_DRAG_THRESHOLD) return false;
  selectionSession.dragging = true;
  pointerFixedRootId = "";
  const box = {
    left: Math.min(selectionSession.startX, point.x),
    top: Math.min(selectionSession.startY, point.y),
    width: Math.abs(deltaX),
    height: Math.abs(deltaY),
  };
  const hitIds = marqueeHitIds(box);
  selectionBox.value = box;
  selectionPreviewIds.value = marqueeResultIds(hitIds);
  window.getSelection()?.removeAllRanges();
  return true;
}

function resetSelectionMarquee() {
  selectionSession = null;
  selectionBox.value = null;
  selectionPreviewIds.value = [];
}

function handlePointerDownCapture(event) {
  // Embedded boards and controls stop bubbling pointer events. Right-button
  // panning belongs to the whole canvas, before those local handlers run.
  if (event.button === 2) handlePointerDown(event);
}

function handlePointerDown(event) {
  if (event.button !== 0 && event.button !== 1 && event.button !== 2) return;
  if (activePointerId !== null) return;
  cancelViewAnimation();
  if (props.detailOpen) cancelDetailFocus();
  clearMouseContextMenuSuppression();
  emit("dismiss-context-menu");
  pointerFixedRootId = event.target
    ?.closest?.('[data-fixed-root="true"][data-node-id]')
    ?.dataset?.nodeId || "";
  const isRightButton = event.button === 2;
  if (!isRightButton && event.cancelable) event.preventDefault();
  pointerFocused.value = true;
  if (!isRightButton) container.value?.focus({ preventScroll: true });
  activePointerId = event.pointerId;
  activePanButton = event.button;
  rightPanMoved = false;
  rightPanWithNodeDrag = false;
  rightContextMenuSeen = false;
  pendingRightContextMenu = null;
  panning.value = event.button === 1;
  panStart = {
    pointerX: event.clientX,
    pointerY: event.clientY,
    panX: pan.value.x,
    panY: pan.value.y,
  };
  if (event.button === 0) {
    const point = pointerPositionInCanvas(event);
    if (!point) {
      activePointerId = null;
      activePanButton = -1;
      return;
    }
    selectionSession = {
      pointerId: event.pointerId,
      startX: point.x,
      startY: point.y,
      additive: Boolean(event.ctrlKey || event.metaKey),
      baselineIds: [...committedSelectionIds.value],
      dragging: false,
    };
  }
  if (isRightButton) {
    addRightPanListeners();
  } else {
    container.value?.setPointerCapture(event.pointerId);
  }
}

function handlePointerMove(event) {
  if (event.pointerId !== activePointerId) return;
  const deltaX = event.clientX - panStart.pointerX;
  const deltaY = event.clientY - panStart.pointerY;
  if (pointerFixedRootId && Math.hypot(deltaX, deltaY) >= NODE_DRAG_THRESHOLD) {
    pointerFixedRootId = "";
  }

  if (activePanButton === 0) {
    if (event.pointerType === "mouse" && !(event.buttons & 1)) {
      cancelPanning(event);
      return;
    }
    if (event.cancelable) event.preventDefault();
    updateSelectionMarquee(event);
    return;
  }

  if (activePanButton === 2) {
    if (!(event.buttons & 2)) {
      cancelPanning(event);
      return;
    }
    if (!rightPanMoved) {
      if (Math.hypot(deltaX, deltaY) < NODE_DRAG_THRESHOLD) return;
      rightPanMoved = true;
      pendingRightContextMenu = null;
      panning.value = true;
      emit("dismiss-context-menu");
      container.value?.setPointerCapture(event.pointerId);
    }
    if (event.cancelable) event.preventDefault();
  } else if (!panning.value) {
    return;
  }

  if (event.clientX !== panStart.pointerX || event.clientY !== panStart.pointerY) {
    markViewAdjustedByUser();
  }
  const candidate = {
    x: panStart.panX + deltaX,
    y: panStart.panY + deltaY,
  };
  setPan(candidate);
  if (rightPanWithNodeDrag && dragSession?.dragging) {
    nextTick(() => {
      if (rightPanWithNodeDrag && dragSession?.dragging) {
        if (dragSession.listTask) emit("list-reference-drag", { phase: "move", task: dragSession.listTask,
          clientX: dragSession.currentX, clientY: dragSession.currentY });
        else updateDropTarget(dragSession.currentX, dragSession.currentY);
      }
    });
  }
  if (pan.value.x !== candidate.x || pan.value.y !== candidate.y) {
    panStart = {
      pointerX: event.clientX,
      pointerY: event.clientY,
      panX: pan.value.x,
      panY: pan.value.y,
    };
  }
}

function handleCanvasPointerMove(event) {
  // Right-button candidates are observed on window until they cross the drag
  // threshold. This leaves the node as the contextmenu target in Chromium.
  if (activePanButton === 2) return;
  handlePointerMove(event);
}

function addRightPanListeners() {
  window.addEventListener("pointermove", handlePointerMove, { passive: false, capture: true });
  window.addEventListener("pointerup", stopPanning, true);
  window.addEventListener("pointercancel", cancelPanning, true);
  window.addEventListener("mouseup", stopRightPanOnMouseUp, true);
  window.addEventListener("keydown", cancelRightPanOnEscape, true);
  window.addEventListener("blur", cancelPanning);
}

function removeRightPanListeners() {
  window.removeEventListener("pointermove", handlePointerMove, true);
  window.removeEventListener("pointerup", stopPanning, true);
  window.removeEventListener("pointercancel", cancelPanning, true);
  window.removeEventListener("mouseup", stopRightPanOnMouseUp, true);
  window.removeEventListener("keydown", cancelRightPanOnEscape, true);
  window.removeEventListener("blur", cancelPanning);
}

function stopRightPanOnMouseUp(event) {
  if (event.button === 2 && activePanButton === 2) stopPanning(event);
}

function cancelRightPanOnEscape(event) {
  if (event.key !== "Escape" || activePanButton !== 2) return;
  event.preventDefault();
  event.stopPropagation();
  cancelPanning();
}

function startRightPanDuringNodeDrag(event) {
  if (
    !dragSession || dragSession.pointerType !== "mouse"
    || event.button !== 2 || !(event.buttons & 1) || activePointerId !== null
  ) return;
  if (event.cancelable) event.preventDefault();
  activePointerId = dragSession.pointerId;
  activePanButton = 2;
  rightPanWithNodeDrag = true;
  rightPanMoved = false;
  rightContextMenuSeen = false;
  pendingRightContextMenu = null;
  panStart = {
    pointerX: event.clientX,
    pointerY: event.clientY,
    panX: pan.value.x,
    panY: pan.value.y,
  };
  addRightPanListeners();
}

function clearMouseContextMenuSuppression() {
  window.clearTimeout(contextMenuSuppressTimer);
  contextMenuSuppressTimer = null;
  suppressNextMouseContextMenu = false;
}

function suppressDelayedMouseContextMenu() {
  clearMouseContextMenuSuppression();
  suppressNextMouseContextMenu = true;
  contextMenuSuppressTimer = window.setTimeout(clearMouseContextMenuSuppression, 500);
}

function handleNodeContextMenu(payload) {
  if (payload?.keyboardRequest) {
    clearMouseContextMenuSuppression();
    emit("context-menu", payload);
    return;
  }
  if (dragSession || rightPanWithNodeDrag) return;
  if (activePointerId !== null && activePanButton === 2) {
    rightContextMenuSeen = true;
    if (!rightPanMoved) pendingRightContextMenu = payload;
    return;
  }
  if (suppressNextMouseContextMenu) {
    clearMouseContextMenuSuppression();
    return;
  }
  emit("context-menu", payload);
}

function handleCanvasContextMenu() {
  if (dragSession || rightPanWithNodeDrag) return;
  if (activePointerId !== null && activePanButton === 2) {
    rightContextMenuSeen = true;
    return;
  }
  if (suppressNextMouseContextMenu) {
    clearMouseContextMenuSuppression();
    return;
  }
  emit("dismiss-context-menu");
}

function handleContextMenuCapture(event) {
  const keyboardRequest = event.detail === 0 && event.clientX === 0 && event.clientY === 0;
  if (keyboardRequest || !(rightPanMoved || rightPanWithNodeDrag || suppressNextMouseContextMenu)) return;
  // A late contextmenu must not reach embedded cards that emit directly to the
  // workspace, nor native controls after the pointer has moved the canvas.
  event.preventDefault();
  event.stopPropagation();
  handleCanvasContextMenu();
}

function layoutNodeKey(layoutNode) {
  return layoutNode?.source?.sourceId || layoutNode?.source?.id || layoutNode?.id || "";
}

function handleNodeResize({
  id,
  width,
  defaultWidth = TREE_LAYOUT.nodeWidth,
  minimumWidth = TREE_LAYOUT.nodeWidth,
  height,
  minimumHeight = TREE_LAYOUT.nodeHeight,
  afterHeight = 0,
  renaming = false,
  preserveViewport = false,
} = {}) {
  if (id === undefined || id === null) return;
  const source = treeIndex.value.byId.get(id);
  const normalizedMinimumWidth = Math.max(1, Math.ceil(Number(minimumWidth) || TREE_LAYOUT.nodeWidth));
  const normalizedDefaultWidth = Math.max(
    normalizedMinimumWidth,
    Math.ceil(Number(defaultWidth) || TREE_LAYOUT.nodeWidth),
  );
  const normalizedWidth = Math.min(
    source?.viewTaskBoard ? viewTaskBoardWidth(TASK_WORKFLOW_STATES.length)
      : source?.dailyWorkBoard ? dailyWorkBoardWidth(5) : TREE_LAYOUT.maxNodeWidth,
    Math.max(normalizedMinimumWidth, Math.ceil(Number(width) || 0)),
  );
  const normalizedMinimumHeight = Math.max(1, Math.ceil(Number(minimumHeight) || TREE_LAYOUT.nodeHeight));
  const normalizedHeight = Math.max(normalizedMinimumHeight, Math.ceil(Number(height) || 0));
  const normalizedAfterHeight = Math.max(0, Math.ceil(Number(afterHeight) || 0));
  const previous = pendingNodeMetrics.has(id) ? pendingNodeMetrics.get(id) : nodeMetrics.value.get(id);
  const previousWidth = Number(previous?.width) || normalizedDefaultWidth;
  const previousHeight = Number(previous?.height ?? previous) || normalizedMinimumHeight;
  const previousAfterHeight = Number(previous?.afterHeight) || 0;
  if (
    normalizedWidth === previousWidth
    && normalizedHeight === previousHeight
    && normalizedAfterHeight === previousAfterHeight
  ) return;

  if (renaming && initialized) viewAdjustedByUser = true;
  if (preserveViewport && source?.viewTaskBoard && initialized) {
    markViewAdjustedByUser();
    pendingColumnViewportPreservation = true;
  }
  if (
    normalizedWidth === normalizedDefaultWidth
    && normalizedHeight === normalizedMinimumHeight
    && normalizedAfterHeight === 0
  ) pendingNodeMetrics.set(id, null);
  else pendingNodeMetrics.set(id, {
    width: normalizedWidth,
    height: normalizedHeight,
    afterHeight: normalizedAfterHeight,
  });
  // ResizeObserver and text probes can report many cards in one frame. Apply
  // them together so measuring N cards does not copy the metrics map N times.
  if (!nodeMetricsFrame) nodeMetricsFrame = requestAnimationFrameSafe(() => {
    nodeMetricsFrame = null;
    if (!pendingNodeMetrics.size) return;
    const nextMetrics = new Map(nodeMetrics.value);
    for (const [nodeId, metrics] of pendingNodeMetrics) {
      if (metrics && sourceNodeIds.value.has(nodeId)) nextMetrics.set(nodeId, metrics);
      else nextMetrics.delete(nodeId);
    }
    pendingNodeMetrics.clear();
    const keepViewport = pendingColumnViewportPreservation;
    pendingColumnViewportPreservation = false;
    preservingColumnViewport = keepViewport;
    nodeMetrics.value = nextMetrics;
    nextTick(() => { preservingColumnViewport = false; });
    if (!keepViewport && props.detailOpen && props.detailFocusId) nextTick(scheduleDetailFocus);
  });
}

function normalizeDropPlacement(value) {
  return ["before", "after"].includes(value) ? value : "inside";
}

function evaluateTimelineDrop(source, target, placement) {
  if (!source?.timelineProjection && !target?.timelineProjection) return null;
  const invalid = (message, reason = "timeline-isolation") => ({ state: "invalid", reason, message, placement });
  if (target?.dailyWorkTask || target?.dailyWorkGroup) return invalid("请整理到我的工作计划，交办事项是自动汇总");
  const archive = archiveDrop([source], target, placement, id => treeIndex.value.byId.get(treeIndex.value.parentById.get(id)));
  if (archive) return archive.error ? invalid(archive.error, "archive-move")
    : { state: "valid", reason: "archive-move", operation: "archive-move", placement, message: "整理归档引用" };
  const groupError = personalTaskGroupMoveError([source], target);
  if (groupError) return invalid(groupError, "timeline-task-group");
  if (!source?.timelineMoveEnabled || !target?.timelineProjection) {
    return invalid("时序节点只能在时序视图内整理");
  }
  if (target.timelineIncomingGroup || target.timelineIncomingEntry) {
    return invalid("提醒为动态分组，请整理到日期的标签或任务下");
  }
  if (!source.timelineDate || (source.timelineDate !== target.timelineDate && !source.timelineDailyArrangements)) {
    return invalid("只能整理同一天的时序节点", "timeline-date");
  }
  if (source.timelineDate !== target.timelineDate && placement !== "inside") {
    return invalid("跨日期请放入目标日期或节点下级", "timeline-date");
  }
  if (!(target.kind === "task" || target.timelineType === "category" || target.timelineType === "day"
    || target.timelineType === "task-horizon-group" || isPersonalTaskGroup(target))) {
    return invalid("请选择当天的标签或任务");
  }
  if (placement !== "inside" && !supportsRelativeTreeDrop(target)) {
    return invalid("固定节点不能参与排序");
  }
  if (source.timelineDailyIncoming) {
    // A fresh reference has its own node identity and leaves the reminder intact.
    return { state: "valid", reason: "timeline-incoming-reference", operation: "timeline-incoming-reference",
      message: "引用到日期，待办提醒保留", placement };
  }
  const canonicalSource = timelineCanonicalNodes.value.get(timelineEntityKey(source)) || source;
  const canonicalTarget = timelineCanonicalNodes.value.get(timelineEntityKey(target)) || target;
  const sourceId = String(canonicalSource.sourceId || canonicalSource.id);
  const targetId = String(canonicalTarget.sourceId || canonicalTarget.id);
  const containerId = placement === "inside" ? targetId
    : treeIndex.value.parentById.get(target.timelineOtherReference ? target.id : targetId);
  let currentId = containerId;
  while (currentId) {
    if (currentId === sourceId) return invalid("不能移动到自己或自己的下级", "same-node");
    currentId = treeIndex.value.parentById.get(currentId);
  }
  if (sourceId === targetId) return invalid("不能移动到自身", "same-node");
  return { state: "valid", reason: "timeline-move", operation: "timeline-move",
    message: "", placement, containerId };
}

function sharesTreeNamespace(left, right) {
  if (!left || !right) return false;
  if (
    left.projectionRootId
    && right.projectionRootId
    && left.projectionRootId !== right.projectionRootId
  ) return false;
  if (
    left.treeNamespaceKey
    && right.treeNamespaceKey
    && left.treeNamespaceKey !== right.treeNamespaceKey
  ) return false;
  return true;
}

function evaluateSingleDrop(sourceId, targetId, requestedPlacement = "inside") {
  const placement = normalizeDropPlacement(requestedPlacement);
  const source = treeIndex.value.byId.get(sourceId);
  const target = treeIndex.value.byId.get(targetId);
  if (!source || !target) {
    return { state: "", reason: "no-target", placement };
  }
  if (source.canMoveDepartment === true) return departmentLayoutDrop(
    source, target, treeIndex.value.parentById, placement, (id) => treeIndex.value.byId.get(id),
  );
  const timelineEvaluation = evaluateTimelineDrop(source, target, placement);
  if (timelineEvaluation) return timelineEvaluation;
  if (target.virtual && !target.fixedRoot) {
    return { state: "", reason: "no-target", placement };
  }
  if (source.fixedRoot === true) {
    return { state: "invalid", reason: "root-readonly", message: "根节点不允许移动", placement };
  }
  if (source.canMoveNode === false) {
    return { state: "invalid", reason: "source-readonly", message: "当前节点不允许移动", placement };
  }
  const geometry = resolveTreeDrop(source, target, treeIndex.value.parentById,
    (id) => treeIndex.value.byId.get(id), placement);
  if (geometry.state !== "valid") return geometry;
  const { containerId, container: dropContainer } = geometry;
  const changesContainer = placement === "inside"
    || treeIndex.value.parentById.get(sourceId) !== containerId;
  if (!dropContainer || (dropContainer.virtual && !dropContainer.fixedRoot)) {
    return { state: "invalid", reason: "no-container", message: "找不到目标节点所在层级", placement };
  }
  const crossTree = !sharesTreeNamespace(source, dropContainer);
  if (crossTree) {
    const sourceCanCopy = source.kind === "category"
      ? source.canManage === true
      : props.supportsTaskNodes && !source.legacyNode && source.canViewDetails !== false;
    if (!sourceCanCopy) {
      return {
        state: "invalid",
        reason: "source-copy-readonly",
        message: `当前${source.kind === "category" ? "标签" : "任务"}不允许跨固定根复制`,
        placement,
      };
    }
  }
  if (!canContainKind(dropContainer.kind, source.kind)) {
    return {
      state: "invalid",
      reason: "invalid-kind",
      message: "目标层级不能接收当前节点",
      placement,
    };
  }

  if (changesContainer && dropContainer.fixedRoot) {
    if (dropContainer.canAcceptDrop !== true) {
      return { state: "invalid", reason: "root-readonly", message: "当前固定根不允许接收节点", placement };
    }
    if (source.kind === "category" && dropContainer.canCreateCategory !== true) {
      return { state: "invalid", reason: "root-readonly", message: "当前固定根不允许接收标签", placement };
    }
    if (source.kind === "task" && dropContainer.canCreateTask !== true) {
      return { state: "invalid", reason: "root-readonly", message: "当前固定根不允许接收任务", placement };
    }
  }
  if (
    changesContainer
    && !crossTree
    && source.kind === "category"
    && dropContainer.kind === "map"
    && source.canMoveToRoot !== true
  ) {
    return { state: "invalid", reason: "root-forbidden", message: "没有移动到根节点的权限", placement };
  }
  if (changesContainer && dropContainer.kind === "category" && dropContainer.canManage !== true) {
    return { state: "invalid", reason: "target-readonly", message: "当前视图不允许移动到目标标签", placement };
  }
  if (changesContainer && dropContainer.isProjectionContext) {
    return { state: "invalid", reason: "target-context", message: "路径节点不能作为移动目标", placement };
  }
  if (changesContainer && dropContainer.kind === "task" && dropContainer.canCreateNode !== true) {
    return { state: "invalid", reason: "target-readonly", message: "没有在目标任务下新增节点的权限", placement };
  }
  if (
    placement === "inside"
    && treeIndex.value.parentById.get(sourceId) === targetId
    && source.treeScope !== "department"
    && !(source.textDocumentNode && target.textDocumentNode && target.textRoot)
  ) {
    return { state: "invalid", reason: "same-parent", message: "已经位于该节点下面", placement };
  }
  return {
    state: "valid",
    reason: crossTree ? "cross-tree-copy" : "valid",
    message: crossTree ? "跨固定根拖动将自动复制当前节点及全部下级，原节点保留" : "",
    placement,
    containerId,
    operation: crossTree ? "copy" : "move",
  };
}

function sourceCanCopy(source) {
  if (!source) return false;
  return source.kind === "category"
    ? source.canManage === true
    : props.supportsTaskNodes && !source.legacyNode && source.canViewDetails !== false;
}

function evaluateDrop(sourceId, targetId, requestedPlacement = "inside") {
  const sourceIds = dragSession?.sourceIds?.length ? dragSession.sourceIds : [sourceId];
  if (sourceIds.length <= 1) return evaluateSingleDrop(sourceId, targetId, requestedPlacement);

  const evaluations = [];
  for (const selectedSourceId of sourceIds) {
    const evaluation = evaluateSingleDrop(selectedSourceId, targetId, requestedPlacement);
    if (evaluation.state === "invalid" && evaluation.reason !== "same-parent") {
      return {
        ...evaluation,
        message: evaluation.message || "选中的节点不能整体放到该位置",
      };
    }
    evaluations.push(
      evaluation.reason === "same-parent"
        ? { ...evaluation, state: "valid", reason: "valid", operation: "move" }
        : evaluation,
    );
  }

  const reminderCount = evaluations.filter((evaluation) => evaluation.operation === "timeline-incoming-reference").length;
  if (reminderCount && reminderCount !== evaluations.length) return { state: "invalid", reason: "mixed-reminder-move",
    message: "请将待办提醒与日期节点分开拖动", placement: normalizeDropPlacement(requestedPlacement) };
  const operation = reminderCount ? "timeline-incoming-reference"
    : evaluations.every((evaluation) => evaluation.operation === "archive-move") ? "archive-move"
    : evaluations.every((evaluation) => evaluation.operation === "timeline-move")
    ? "timeline-move" : evaluations.some((evaluation) => evaluation.operation === "copy")
    ? "copy"
    : "move";
  if (operation === "copy") {
    const blockedSource = sourceIds
      .map((id) => treeIndex.value.byId.get(id))
      .find((source) => !sourceCanCopy(source));
    if (blockedSource) {
      return {
        state: "invalid",
        reason: "source-copy-readonly",
        message: `选中的${blockedSource.kind === "category" ? "标签" : "任务"}不允许复制`,
        placement: normalizeDropPlacement(requestedPlacement),
      };
    }
  }

  const first = evaluations[0] || {};
  return {
    ...first,
    state: "valid",
    reason: operation === "copy" ? "cross-tree-copy" : "valid",
    message: operation === "copy"
      ? `跨固定根拖动将复制选中的 ${sourceIds.length} 个节点及各自全部下级，原节点保留`
      : "",
    operation,
  };
}

function selectedDragSourceIds(sourceId) {
  if (!committedSelectionIds.value.has(sourceId) || committedSelectionIds.value.size <= 1) {
    return [sourceId];
  }

  const selectedIds = committedSelectionIds.value;
  const roots = [];
  const visit = (node, selectedAncestor = false) => {
    if (!node) return;
    const nodeId = String(node.sourceId || node.id || "");
    const selectable = Boolean(nodeId)
      && node.fixedRoot !== true
      && (!node.virtual || node.timelineMoveEnabled === true)
      && node.kind !== "map";
    const selected = selectable && selectedIds.has(nodeId);
    if (selected && !selectedAncestor) roots.push(nodeId);
    (node.children || []).forEach((child) => visit(child, selectedAncestor || selected));
  };
  visit(props.node);
  return roots.length ? roots : [sourceId];
}

function dragSourcePayload(sourceIds) {
  return sourceIds.map((id) => {
    const source = treeIndex.value.byId.get(id);
    return {
      id,
      kind: source?.kind || "",
      title: source?.title || "未命名节点",
    };
  });
}

function guideForTarget(targetId, placement) {
  if (placement === "inside") return null;
  const layoutNode = layoutNodeById.value.get(targetId);
  if (!layoutNode) return null;
  return {
    x1: layoutNode.x - DROP_GUIDE_OVERHANG,
    x2: layoutNode.x + layoutNode.width + DROP_GUIDE_OVERHANG,
    y: placement === "before"
      ? layoutNode.y - DROP_GUIDE_CARD_OFFSET
      : layoutNode.y + layoutNode.height + DROP_GUIDE_CARD_OFFSET,
  };
}

function nodeDropAtPoint(clientX, clientY) {
  const element = document.elementFromPoint(clientX, clientY);
  const nodeElement = element?.closest?.("[data-node-id]")
    || element?.closest?.(".mind-node-position")?.querySelector?.("[data-node-id]");
  if (!nodeElement || !container.value?.contains(nodeElement)) return null;

  const targetId = nodeElement.dataset.nodeId || "";
  const target = treeIndex.value.byId.get(targetId);
  if (!targetId || !target) return null;
  let placement = "inside";
  if (supportsRelativeTreeDrop(target)) {
    const rect = nodeElement.getBoundingClientRect();
    const edgeSize = Math.min(
      DROP_EDGE_MAX_PX,
      Math.max(DROP_EDGE_MIN_PX, rect.height * 0.25),
      rect.height / 3,
    );
    if (clientY <= rect.top + edgeSize) placement = "before";
    else if (clientY >= rect.bottom - edgeSize) placement = "after";
  }
  return {
    targetId,
    placement,
    side: target.textDocumentNode && target.textRoot
      ? (clientX < nodeElement.getBoundingClientRect().left + nodeElement.getBoundingClientRect().width / 2 ? "left" : "right") : "",
    guide: guideForTarget(targetId, placement),
  };
}

function updateDropTarget(clientX, clientY) {
  const poolTarget = document.elementFromPoint(clientX, clientY)?.closest?.('[data-work-pool-return], [data-work-pool-target="personal"]');
  if (props.externalDropEnabled && poolTarget && container.value?.contains(poolTarget)
    && !treeIndex.value.byId.get(dragSession?.sourceId)?.canMoveDepartment) {
    // The pool now lives inside the canvas. Leave it to the workspace's
    // pool return handler, just as when it was an external drawer.
    calendarDrop.value = null; dropTargetId.value = ""; dropPlacement.value = "";
    dropSide.value = ""; dropOperation.value = ""; dropGuide.value = null;
    dropState.value = ""; dropMessage.value = "";
    return { state: "", message: "" };
  }
  const dateCell = document.elementFromPoint(clientX, clientY)?.closest?.("[data-timeline-date]");
  const calendar = dateCell?.closest?.(".task-calendar-grid");
  if (calendar && container.value?.contains(calendar)) {
    const source = treeIndex.value.byId.get(dragSession?.sourceId);
    const date = dateCell.dataset.timelineDate;
    const singleTask = dragSession?.sourceIds.length === 1
      && dragSession.sourceIds[0] === dragSession.sourceId && committedSelectionIds.value.size <= 1;
    const visible = !dateCell.closest('[inert], [aria-hidden="true"]');
    const independent = source?.timelineDailyArrangements === true;
    const editable = independent && source?.timelineMoveEnabled === true;
    const allowed = Boolean(props.dragEnabled && visible && calendarDate(date)
      && source?.timelineProjection && editable && singleTask);
    const message = !independent ? "当前视图不支持日期安排，请刷新后重试"
      : !singleTask ? "请单独拖动一个分支安排日期"
      : editable ? "将此分支安排到这一天，不修改任务日期" : "此位置不能移动";
    calendarDrop.value = { date, state: allowed ? "valid" : "invalid" };
    dropTargetId.value = "";
    dropPlacement.value = "";
    dropSide.value = "";
    dropOperation.value = "";
    dropGuide.value = null;
    dropState.value = calendarDrop.value.state;
    dropMessage.value = message;
    return { state: dropState.value, message };
  }
  calendarDrop.value = null;
  const resolved = nodeDropAtPoint(clientX, clientY);
  const targetId = resolved?.targetId || "";
  const placement = resolved?.placement || "";
  const evaluation = targetId && dragSession
    ? evaluateDrop(dragSession.sourceId, targetId, placement)
    : { state: "", reason: "no-target", message: "", placement };

  dropTargetId.value = targetId;
  dropPlacement.value = placement;
  dropSide.value = resolved?.side || "";
  dropOperation.value = evaluation.operation || "";
  dropGuide.value = resolved?.guide || null;
  dropState.value = evaluation.state;
  dropMessage.value = evaluation.message || "";
  return evaluation;
}

function clearExternalCopyDrop() {
  if (!externalDropKind.value) return;
  calendarDrop.value = null;
  dropSide.value = "";
  externalDropKind.value = "";
  dropTargetId.value = "";
  dropPlacement.value = "";
  dropOperation.value = "";
  dropGuide.value = null;
  dropState.value = "";
  dropMessage.value = "";
}

function previewExternalCopyDrop({ sourceKind, clientX, clientY, copyBehavior = "reference", referenceTaskId } = {}) {
  if ((dragSession && !dragSession.listTask) || !props.dragEnabled || props.clipboardBusy) {
    clearExternalCopyDrop();
    return null;
  }
  const element = document.elementFromPoint(clientX, clientY);
  if (element?.closest(".task-outgoing-board")) {
    clearExternalCopyDrop();
    return null;
  }
  if (referenceTaskId) {
    const dateCell = element?.closest("[data-timeline-date]");
    if (dateCell && container.value?.contains(dateCell)) {
      const date = dateCell.dataset.timelineDate;
      const allowed = Boolean(calendarDate(date) && !dateCell.closest('[inert], [aria-hidden="true"]'));
      externalDropKind.value = "calendar-reference";
      calendarDrop.value = { date, state: allowed ? "valid" : "invalid" };
      dropTargetId.value = ""; dropPlacement.value = ""; dropGuide.value = null;
      dropState.value = allowed ? "valid" : "invalid";
      dropMessage.value = allowed ? "引用到这一天" : "当前日期不可放置引用";
      return allowed ? { calendarDate: date } : null;
    }
  }
  calendarDrop.value = null;
  const resolved = nodeDropAtPoint(clientX, clientY);
  if (!resolved) {
    clearExternalCopyDrop();
    return null;
  }
  const target = treeIndex.value.byId.get(resolved.targetId);
  const containerId = resolved.placement === "inside"
    ? resolved.targetId
    : treeIndex.value.parentById.get(resolved.targetId);
  const dropContainer = treeIndex.value.byId.get(containerId);
  let ancestor = dropContainer, repeatedAncestor = false;
  while (referenceTaskId && ancestor) {
    if (ancestor.kind === "task" && ancestor.isTask !== false
      && String(ancestor.taskId || ancestor.entityId || "") === String(referenceTaskId)) repeatedAncestor = true;
    ancestor = treeIndex.value.byId.get(treeIndex.value.parentById.get(ancestor.id));
  }
  const allowed = Boolean(
    target && !target.isProjectionContext && !target.manualArchive
    && dropContainer && !dropContainer.isProjectionContext && !dropContainer.manualArchive
    && !target.optimisticPending && !dropContainer.optimisticPending
    && !repeatedAncestor
    && !target.outgoingBoard && !dropContainer.outgoingBoard
    && (resolved.placement === "inside" || supportsRelativeTreeDrop(target))
    && (dropContainer.timelineProjection
      ? !dropContainer.timelineIncomingEntry && !dropContainer.timelineIncomingGroup
        && (dropContainer.timelineMoveEnabled || dropContainer.timelineType === "day"
          || isPersonalTaskGroup(dropContainer) || dropContainer.timelineMemoRoot)
      : (dropContainer.kind !== "map" || dropContainer.canAcceptDrop === true)
        && canPasteClipboardIntoTarget(dropContainer, sourceKind))
  );
  externalDropKind.value = sourceKind;
  dropTargetId.value = resolved.targetId;
  dropPlacement.value = resolved.placement;
  dropOperation.value = allowed ? "copy" : "";
  dropGuide.value = resolved.guide;
  dropState.value = allowed ? "valid" : "invalid";
  const action = copyBehavior === "reference" ? "引用" : "复制";
  dropMessage.value = allowed ? `${action}到${target.title || "目标节点"}`
    : "当前节点不能接收引用";
  return allowed ? {
    targetId: resolved.targetId,
    targetKind: target.kind,
    targetTitle: target.title || "目标节点",
    placement: resolved.placement,
  } : null;
}

function addDragListeners() {
  // Mouse button chords share one pointerId; secondary button presses do not
  // produce a second pointerdown, and pointerup waits for the last button.
  window.addEventListener("mousedown", startRightPanDuringNodeDrag, true);
  window.addEventListener("mouseup", finishNodeDragOnMouseUp);
  window.addEventListener("pointermove", handleDragPointerMove, { passive: false });
  window.addEventListener("pointerup", finishNodeDrag);
  window.addEventListener("pointercancel", cancelNodeDrag);
  window.addEventListener("blur", cancelNodeDrag);
  window.addEventListener("keydown", handleDragKeydown, true);
}

function removeDragListeners() {
  window.removeEventListener("mousedown", startRightPanDuringNodeDrag, true);
  window.removeEventListener("mouseup", finishNodeDragOnMouseUp);
  window.removeEventListener("pointermove", handleDragPointerMove);
  window.removeEventListener("pointerup", finishNodeDrag);
  window.removeEventListener("pointercancel", cancelNodeDrag);
  window.removeEventListener("blur", cancelNodeDrag);
  window.removeEventListener("keydown", handleDragKeydown, true);
}

function handleDragKeydown(event) {
  if (event.key !== "Escape" || !dragSession) return;
  event.preventDefault();
  event.stopPropagation();
  cleanUpNodeDrag(dragSession.dragging);
}

function finishNodeDragOnMouseUp(event) {
  if (event.button === 0 && dragSession?.pointerType === "mouse") finishNodeDrag(event);
}

function handleNodeDragStart(event, layoutNode, { listReference = false } = {}) {
  const source = layoutNode?.source;
  const sourceId = source?.sourceId || source?.id;
  if (
    !props.dragEnabled
    || !sourceId
    || (!listReference && source?.canMoveDepartment !== true && (
      source?.fixedRoot === true
      || (source?.virtual && source?.timelineMoveEnabled !== true)
      || source?.kind === "map"
    ))
    || dragSession
    || (event.pointerType === "mouse" && Number.isFinite(event.button) && event.button !== 0)
  ) return;

  cancelViewAnimation();
  if (props.detailOpen) cancelDetailFocus();
  emit("dismiss-context-menu");
  const sourceIds = listReference || source.canMoveDepartment === true ? [sourceId] : selectedDragSourceIds(sourceId);
  dragSession = {
    pointerId: event.pointerId,
    pointerType: event.pointerType,
    sourceId,
    sourceIds,
    listTask: listReference ? source : null,
    title: source.title || "未命名节点",
    startX: event.clientX,
    startY: event.clientY,
    currentX: event.clientX,
    currentY: event.clientY,
    additive: Boolean(event.ctrlKey || event.metaKey),
    dragging: false,
  };
  dragSourceTitle.value = dragSession.title;
  positionDragPointer(event.clientX, event.clientY);
  addDragListeners();
}

function handleListReferenceDragStart(event, layoutNode) {
  handleNodeDragStart(event, layoutNode, { listReference: true });
}

function handleDragPointerMove(event) {
  if (!dragSession || event.pointerId !== dragSession.pointerId) return;
  if (event.pointerType === "mouse" && !(event.buttons & 1)) {
    cancelNodeDrag(event);
    return;
  }

  dragSession.currentX = event.clientX;
  dragSession.currentY = event.clientY;
  positionDragPointer(event.clientX, event.clientY);
  if (!dragSession.dragging) {
    const distance = Math.hypot(
      event.clientX - dragSession.startX,
      event.clientY - dragSession.startY,
    );
    if (distance < NODE_DRAG_THRESHOLD) return;
    dragSession.dragging = true;
    draggingId.value = dragSession.sourceId;
    draggingIds.value = [...dragSession.sourceIds];
    const source = dragSession.listTask || treeIndex.value.byId.get(dragSession.sourceId);
    if (source?.timelineProjection) emit("timeline-task-drag-start", { date: source.timelineDate });
    document.body.classList.add("task-node-dragging");
    window.getSelection()?.removeAllRanges();
    // The pointer indicator is teleported into <body> and is mounted by the
    // reactive update above. Position it after that update so the first drag
    // frame never flashes at the off-screen fallback coordinates.
    nextTick(() => positionDragPointer(event.clientX, event.clientY));
  }

  if (event.cancelable) event.preventDefault();
  if (dragSession.listTask) {
    emit("list-reference-drag", { phase: "move", task: dragSession.listTask, clientX: event.clientX, clientY: event.clientY });
    return;
  }
  updateDropTarget(event.clientX, event.clientY);
  if (props.externalDropEnabled && !treeIndex.value.byId.get(dragSession.sourceId)?.canMoveDepartment) {
    emit("external-drag", {
      sourceKind: treeIndex.value.byId.get(dragSession.sourceId)?.kind || "",
      sourceKinds: dragSession.sourceIds.map((id) => treeIndex.value.byId.get(id)?.kind || ""),
      sourceIds: [...dragSession.sourceIds],
      clientX: event.clientX,
      clientY: event.clientY,
    });
  }
}

function cleanUpNodeDrag(suppressClick = false) {
  dropSide.value = "";
  const sourceId = dragSession?.sourceId || draggingId.value;
  const wasDragging = Boolean(dragSession?.dragging || draggingId.value);
  removeDragListeners();
  if (wasDragging && dragSession?.listTask) emit("list-reference-drag", { phase: "cancel" });
  else if (wasDragging && props.externalDropEnabled) emit("external-drag-end");
  document.body.classList.remove("task-node-dragging");
  dragSession = null;
  draggingId.value = "";
  draggingIds.value = [];
  calendarDrop.value = null;
  dragSourceTitle.value = "";
  dropTargetId.value = "";
  dropState.value = "";
  dropPlacement.value = "";
  dropOperation.value = "";
  dropGuide.value = null;
  dropMessage.value = "";

  window.clearTimeout(dragSuppressTimer);
  suppressCalendarSelect.value = suppressClick && wasDragging;
  if (suppressClick && sourceId) {
    suppressSelectId.value = sourceId;
    dragSuppressTimer = window.setTimeout(() => {
      suppressSelectId.value = "";
      suppressCalendarSelect.value = false;
      dragSuppressTimer = null;
    }, 300);
  } else {
    suppressSelectId.value = "";
  }

  if (wasDragging && sourceId) {
    window.clearTimeout(renameSuppressTimer);
    suppressRenameId.value = sourceId;
    renameSuppressTimer = window.setTimeout(() => {
      suppressRenameId.value = "";
      renameSuppressTimer = null;
    }, 300);
  }
}

function finishNodeDrag(event) {
  if (!dragSession || (event.pointerId !== undefined && event.pointerId !== dragSession.pointerId)) return;
  const wasDragging = dragSession.dragging;
  const sourceId = dragSession.sourceId;
  const listTask = dragSession.listTask;
  if (listTask) {
    if (wasDragging && event.cancelable) event.preventDefault();
    cleanUpNodeDrag(wasDragging);
    if (wasDragging) emit("list-reference-drag", { phase: "drop", task: listTask, clientX: event.clientX, clientY: event.clientY });
    return;
  }
  const sourceIds = [...dragSession.sourceIds];
  const sources = dragSourcePayload(sourceIds);
  const additive = dragSession.additive;
  // A pointer can be released on a new node without a final pointermove
  // (notably on touch devices). Resolve the drop from the release position
  // so the move is based on the actual pointerup location.
  if (wasDragging && Number.isFinite(event.clientX) && Number.isFinite(event.clientY)) {
    updateDropTarget(event.clientX, event.clientY);
  }
  const targetId = dropTargetId.value;
  const calendarTarget = calendarDrop.value;
  const placement = dropPlacement.value || "inside";
  const side = dropSide.value;
  const source = treeIndex.value.byId.get(sourceId);
  const target = treeIndex.value.byId.get(targetId);
  const evaluation = targetId
    ? evaluateDrop(sourceId, targetId, placement)
    : { state: "", reason: "no-target", message: "", placement };

  if (wasDragging && event.cancelable) event.preventDefault();
  cleanUpNodeDrag(true);

  if (!wasDragging) {
    emit("select", sourceId, source, { additive });
    return;
  }
  if (calendarTarget) {
    if (calendarTarget.state === "valid") emit("timeline-task-reschedule", { sourceId, date: calendarTarget.date });
    return;
  }
  if (!targetId) {
    if (props.externalDropEnabled && !source?.canMoveDepartment) {
      emit("external-drop", {
        sourceId,
        sourceIds,
        sources,
        sourceCount: sourceIds.length,
        sourceKind: source?.kind || "",
        sourceTitle: source?.title || "未命名节点",
        clientX: event.clientX,
        clientY: event.clientY,
      });
    }
    return;
  }
  if (evaluation.state === "valid") {
    emit("move", {
      sourceId,
      sourceIds,
      sources,
      sourceCount: sourceIds.length,
      targetId,
      sourceKind: source?.kind || "",
      targetKind: target?.kind || "",
      placement,
      ...(side ? { side } : {}),
      operation: evaluation.operation || "move",
    });
    return;
  }
  emit("move-rejected", {
    sourceId,
    targetId,
    reason: evaluation.reason,
    message: evaluation.message,
    placement,
    sourceTitle: source?.title || "当前节点",
    targetTitle: target?.title || "目标节点",
  });
}

function cancelNodeDrag(event) {
  if (!dragSession) return;
  if (event?.pointerId !== undefined && event.pointerId !== dragSession.pointerId) return;
  cleanUpNodeDrag(dragSession.dragging);
}

function finishPanning(event, { cancelled = false } = {}) {
  if (activePointerId === null) return;
  if (event?.pointerId !== undefined && event.pointerId !== activePointerId) return;

  const pointerId = activePointerId;
  if (!cancelled && activePanButton === 0 && selectionSession?.dragging) {
    updateSelectionMarquee(event);
  }
  const completedSelection = activePanButton === 0 && selectionSession?.dragging
    ? {
      ids: [...selectionPreviewIds.value],
      additive: selectionSession.additive,
      primaryId: selectionPreviewIds.value.includes(props.selectedId)
        ? props.selectedId
        : selectionPreviewIds.value[0] || "",
    }
    : null;
  const primaryClickAdditive = Boolean(selectionSession?.additive);
  const clickedRoot = !cancelled && activePanButton === 0 && pointerFixedRootId
    ? treeIndex.value.byId.get(pointerFixedRootId)
    : null;
  const wasRightButton = activePanButton === 2;
  const wasMiddleButton = activePanButton === 1;
  const wasRightDrag = wasRightButton && rightPanMoved;
  const wasNodeDragPan = rightPanWithNodeDrag;
  const pendingMenu = !cancelled && wasRightButton && !rightPanMoved && !wasNodeDragPan
    ? pendingRightContextMenu
    : null;
  const shouldSuppressDelayedMenu = wasNodeDragPan || (wasRightButton && cancelled) || (wasRightDrag && !rightContextMenuSeen);

  if (container.value?.hasPointerCapture(pointerId)) {
    container.value.releasePointerCapture(pointerId);
  }
  if (wasRightButton) removeRightPanListeners();
  activePointerId = null;
  activePanButton = -1;
  panning.value = false;
  rightPanMoved = false;
  rightPanWithNodeDrag = false;
  rightContextMenuSeen = false;
  pendingRightContextMenu = null;
  resetSelectionMarquee();

  if (shouldSuppressDelayedMenu) suppressDelayedMouseContextMenu();
  if (pendingMenu) emit("context-menu", pendingMenu);
  if (cancelled) return;
  if (completedSelection) {
    emit("selection-change", { ...completedSelection, source: "marquee" });
  } else if (clickedRoot?.fixedRoot) {
    emit("select", clickedRoot.id, clickedRoot, { additive: primaryClickAdditive });
  } else if (!wasMiddleButton && !primaryClickAdditive && !wasRightButton) {
    emit("selection-change", { ids: [], primaryId: "", additive: false, source: "canvas" });
  }
}

function stopPanning(event) {
  finishPanning(event);
}

function cancelPanning(event) {
  finishPanning(event, { cancelled: true });
}

function handleWheel(event) {
  // Calendars, pools and company/department lists own ordinary scrolling.
  // Let the event reach the panel; Ctrl/pinch still zooms the map.
  if (!event.ctrlKey && event.target?.closest?.('.task-calendar, .task-pool-panel, [data-ai-surface="task.view.board"]')) return;
  event.stopPropagation();
  // The rest of the map shares one gesture surface, including embedded controls.
  // Mouse ticks zoom; continuous touchpad motion pans; Ctrl+wheel also zooms.
  if (event.defaultPrevented) return;
  event.preventDefault();
  emit("dismiss-context-menu");

  const linePixels = 16;
  const deltaX = event.deltaX * (event.deltaMode === 1 ? linePixels
    : event.deltaMode === 2 ? container.value?.clientWidth || 1 : 1);
  const deltaY = event.deltaY * (event.deltaMode === 1 ? linePixels
    : event.deltaMode === 2 ? container.value?.clientHeight || 1 : 1);
  if (wheelGesture(event) === "pan") {
    wheelZoomRemainder = 0;
    if (!deltaX && !deltaY) return;
    markViewAdjustedByUser();
    const horizontalOnly = event.shiftKey && !deltaX;
    setPan({
      x: pan.value.x - (horizontalOnly ? deltaY : deltaX),
      y: pan.value.y - (horizontalOnly ? 0 : deltaY),
    });
    return;
  }

  if (!deltaY) return;
  const sensitivity = event.ctrlKey ? PINCH_ZOOM_SENSITIVITY : WHEEL_ZOOM_SENSITIVITY;
  const maxZoomStep = event.ctrlKey ? MAX_PINCH_ZOOM_STEP : MAX_WHEEL_ZOOM_STEP;
  wheelZoomRemainder -= deltaY * sensitivity;
  const quantizedDelta = Math.trunc(wheelZoomRemainder * 100) / 100;
  const zoomDelta = Math.max(
    -maxZoomStep,
    Math.min(maxZoomStep, quantizedDelta),
  );
  if (!zoomDelta) return;

  wheelZoomRemainder = Math.abs(quantizedDelta) > maxZoomStep
    ? 0
    : wheelZoomRemainder - zoomDelta;
  zoomAt((pendingZoom ?? props.zoom) + zoomDelta, event.clientX, event.clientY);
}

function keyboardQuickCreateTarget(event) {
  if (
    event.defaultPrevented
    || event.repeat
    || event.isComposing
    || event.keyCode === 229
    || event.altKey
    || event.ctrlKey
    || event.metaKey
    || event.shiftKey
    || !["Tab", "Enter"].includes(event.key)
    || props.nodeRename?.nodeId
    || dragSession
    || !props.selectedId
  ) return null;

  if (event.target !== container.value) {
    const focusedNode = event.target?.closest?.(".mind-node[data-node-id]");
    if (
      !focusedNode
      || (event.target !== focusedNode && !event.target?.closest?.('.mind-timeline-day-option[aria-checked="true"]'))
      || focusedNode.dataset.nodeId !== props.selectedId
    ) return null;
  }

  const selectedNode = treeIndex.value.byId.get(props.selectedId);
  if (selectedNode?.timelineIncomingGroup || selectedNode?.timelineIncomingEntry) return null;
  if (selectedNode?.timelineUnavailable) return null;
  if (selectedNode?.timelineUncategorized === true) {
    return event.key === "Tab" ? selectedNode : null;
  }
  if (selectedNode?.timelineProjection === true && selectedNode.timelineType === "day") {
    return event.key === "Tab" ? selectedNode : null;
  }
  if (selectedNode?.fixedRoot) return event.key === "Tab" ? selectedNode : null;
  if (!selectedNode || !["category", "task"].includes(selectedNode.kind)) return null;
  return selectedNode;
}

function isEditableKeyboardTarget(target) {
  return Boolean(target?.closest?.(
    'input, textarea, select, [contenteditable=""], [contenteditable="true"], [contenteditable="plaintext-only"]',
  ));
}

function focusedTreeNode(event, { allowFixedRoot = false } = {}) {
  if (event.target === container.value) {
    if (allowFixedRoot && pointerFixedRootId) {
      const fixedRoot = treeIndex.value.byId.get(pointerFixedRootId);
      if (fixedRoot?.fixedRoot) return fixedRoot;
    }
    // Clicking a fixed root deliberately transfers focus to the canvas. Do not
    // let Ctrl+X fall back to the previously selected task in that state.
    if (pointerFixedRootId) return null;
    return treeIndex.value.byId.get(props.selectedId) || null;
  }

  const directNode = event.target?.closest?.("[data-node-id]");
  const nodeElement = directNode
    || event.target?.closest?.(".mind-node-position")?.querySelector?.("[data-node-id]");
  if (!nodeElement || !container.value?.contains(nodeElement)) return null;
  const focusedNode = treeIndex.value.byId.get(nodeElement.dataset.nodeId || "") || null;
  if (allowFixedRoot && focusedNode?.fixedRoot) return focusedNode;
  const focusedId = focusedNode?.sourceId || focusedNode?.id || "";
  return focusedId && focusedId === props.selectedId ? focusedNode : null;
}

function canPasteClipboardIntoTarget(target, sourceKind) {
  if (
    !target
    || target.isProjectionContext
    || !["category", "task"].includes(sourceKind)
    || !canContainKind(target.kind, sourceKind)
  ) return false;
  if (target.kind === "map") {
    return sourceKind === "category"
      ? target.canCreateCategory === true
      : target.canCreateTask === true;
  }
  if (target.kind === "category") {
    return sourceKind === "category"
      ? target.canManage === true
      : target.canManage === true || target.canCreateNode === true;
  }
  return target.kind === "task" && target.canCreateNode === true;
}

function handleClipboardShortcut(event) {
  if (
    event.defaultPrevented
    || event.repeat
    || event.isComposing
    || event.keyCode === 229
    || event.altKey
    || event.shiftKey
    || !(event.ctrlKey || event.metaKey)
    || isEditableKeyboardTarget(event.target)
    || props.nodeRename?.nodeId
    || dragSession
  ) return false;

  const key = String(event.key || "").toLowerCase();
  const isCopy = key === "c" || event.code === "KeyC";
  const isCut = key === "x" || event.code === "KeyX";
  const isPaste = key === "v" || event.code === "KeyV";
  if (!isCopy && !isCut && !isPaste) return false;

  event.preventDefault();
  event.stopPropagation();

  if (props.clipboardBusy) {
    emit("move-rejected", { message: "节点正在移动，请稍候" });
    return true;
  }

  if (isCopy || isCut) {
    const source = focusedTreeNode(event);
    const sourceId = source?.sourceId || source?.id || "";
    if (!source || !["category", "task"].includes(source.kind)) {
      emit("move-rejected", { message: "请先选中任务或标签" });
      return true;
    }
    if (source.timelineProjection) {
      emit(isCopy ? "node-copy" : "node-cut", { sourceId, sourceKind: source.kind,
        sourceTitle: source.title, copyScope: "current", includeDescendants: false });
      return true;
    }
    if (isCopy && source.kind === "task" && !props.supportsTaskNodes) {
      emit("move-rejected", { message: "服务端尚未启用多位置任务节点" });
      return true;
    }
    const sourceCanCopy = source.kind === "category"
      ? source.canManage === true
      : !source.legacyNode && source.canViewDetails !== false;
    const sourceCanCut = source.kind === "category"
      ? source.canManage === true
      : source.canMoveNode !== false;
    if (
      !sourceId
      || source.virtual
      || source.isProjectionContext
      || (isCopy && !sourceCanCopy)
      || (isCut && !sourceCanCut)
    ) {
      emit("move-rejected", {
        message: `当前${source.kind === "category" ? "标签" : "任务"}不允许${isCopy ? "复制" : "移动"}`,
      });
      return true;
    }
    emit(isCopy ? "node-copy" : "node-cut", {
      sourceId,
      sourceKind: source.kind,
      sourceTitle: source.title || (source.kind === "category" ? "未命名标签" : "未命名任务"),
      ...(isCopy ? { copyScope: "current", includeDescendants: false } : {}),
    });
    return true;
  }

  const clipboardSourceId = props.clipboardSourceId || props.cutNodeId;
  if (!clipboardSourceId || !props.clipboardMode) {
    emit("move-rejected", { message: "当前没有待粘贴的任务或标签" });
    return true;
  }
  if (
    props.clipboardMode === "copy"
    && props.clipboardKind === "task"
    && !props.supportsTaskNodes
  ) {
    emit("move-rejected", { message: "服务端尚未启用多位置任务节点" });
    return true;
  }

  const target = focusedTreeNode(event, { allowFixedRoot: true });
  const targetId = target?.sourceId || target?.id || "";
  if (!target || !targetId) {
    emit("move-rejected", { message: "请先选中要粘贴到的目标节点" });
    return true;
  }
  if (target.timelineProjection || /^(task:)?todo-timeline:/.test(clipboardSourceId)) {
    emit("node-paste", { targetId, targetKind: target.kind, placement: "inside" });
    return true;
  }
  if (!canPasteClipboardIntoTarget(target, props.clipboardKind)) {
    emit("move-rejected", {
      message: `当前节点不能接收该${props.clipboardKind === "category" ? "标签" : "任务"}`,
    });
    return true;
  }
  const sourceIsInCurrentTree = treeIndex.value.byId.has(clipboardSourceId);
  const targetTreeKey = String(target.treeNamespaceKey || "");
  if (
    props.clipboardMode === "cut"
    && props.clipboardKind === "category"
    && (
      !props.clipboardSourceTreeKey
      || !targetTreeKey
      || props.clipboardSourceTreeKey !== targetTreeKey
    )
  ) {
    emit("move-rejected", { message: "标签只能在当前树内剪切移动" });
    return true;
  }
  const crossTreeCut = props.clipboardMode === "cut"
    && props.clipboardKind === "task"
    && Boolean(props.clipboardSourceTreeKey)
    && Boolean(targetTreeKey)
    && props.clipboardSourceTreeKey !== targetTreeKey;
  // A source may still be rendered as a read-only projection in the target
  // view. Cross-tree moves must reach the server, which validates both source
  // and destination permissions against the authoritative namespaces.
  const evaluation = props.clipboardMode === "copy" || !sourceIsInCurrentTree || crossTreeCut
    ? { state: "valid" }
    : evaluateDrop(clipboardSourceId, targetId, "inside");
  if (evaluation.state !== "valid") {
    emit("move-rejected", {
      sourceId: clipboardSourceId,
      targetId,
      reason: evaluation.reason,
      message: evaluation.message || "当前节点不能移动到该节点",
      placement: "inside",
      targetTitle: target.title || "目标节点",
    });
    return true;
  }
  const source = treeIndex.value.byId.get(clipboardSourceId);
  emit("node-paste", {
    sourceId: clipboardSourceId,
    targetId,
    sourceKind: source?.kind || props.clipboardKind || "",
    targetKind: target.kind || "",
    placement: "inside",
    sourceTitle: source?.title || (props.clipboardKind === "category" ? "未命名标签" : "未命名任务"),
    targetTitle: target.title || "目标节点",
  });
  return true;
}

function handleTypeToEdit(event) {
  if (!props.typeToEdit || event.defaultPrevented || event.repeat
    || event.ctrlKey || event.metaKey || event.altKey || isEditableKeyboardTarget(event.target)
    || props.nodeRename?.nodeId || props.inlineMetaEditor?.open || dragSession
    || !props.selectedId || props.selectedIds.length > 1) return;
  const composing = event.isComposing || event.keyCode === 229 || event.key === "Process";
  if (!composing && event.key !== "F2" && event.key?.length !== 1) return;
  const element = event.target?.closest?.(".mind-node[data-node-id]");
  if (event.target !== container.value && (event.target !== element || element?.dataset.nodeId !== props.selectedId)) return;
  const node = treeIndex.value.byId.get(props.selectedId);
  if (!node || node.isProjectionContext || node.optimisticPending || node.quickCreatePending
    || node.timelineUnavailable || (node.virtual && !node.canInlineRename)) return;
  const root = node.fixedRoot && node.canRenameRoot && node.renameViewId;
  if (!root && (node.fixedRoot || !["task", "category"].includes(node.kind)
    || (node.kind === "category" ? node.canManage !== true : node.canEdit === false))) return;
  // Focus the native editor before the next input/IME event. Printable keys
  // are inserted there once, preserving the browser's text undo history.
  if (!composing) event.preventDefault();
  event.stopPropagation();
  emit("node-rename-start", {
    kind: root ? "view-root" : node.kind,
    entityId: root ? node.renameViewId : node.entityId,
    nodeId: props.selectedId, node,
    ...(event.key?.length === 1 && !composing ? { initialInput: event.key } : {}),
  });
}

function handleKeydown(event) {
  pointerFocused.value = false;
  if (event.key === "Escape" && selectionSession) {
    event.preventDefault();
    cancelPanning();
    return;
  }
  if (event.key === "Escape" && dragSession) {
    event.preventDefault();
    cleanUpNodeDrag(dragSession.dragging);
    return;
  }
  if (event.key === "Escape" && props.clipboardMode === "cut" && !props.clipboardBusy
    && !isEditableKeyboardTarget(event.target) && !props.nodeRename?.nodeId) {
    event.preventDefault();
    event.stopPropagation();
    emit("node-cancel-cut");
    return;
  }
  if (handleClipboardShortcut(event)) return;
  const shortcutNode = keyboardQuickCreateTarget(event);
  if (shortcutNode) {
    event.preventDefault();
    event.stopPropagation();
    emit("node-quick-create", {
      id: props.selectedId,
      node: shortcutNode,
      createKind: props.shortcutCreateKind === "task" ? "task" : "category",
      relation: event.key === "Tab" ? "child" : "sibling",
      trigger: event.target,
    });
    return;
  }
  const movements = {
    ArrowLeft: [KEYBOARD_PAN_STEP, 0],
    ArrowRight: [-KEYBOARD_PAN_STEP, 0],
    ArrowUp: [0, KEYBOARD_PAN_STEP],
    ArrowDown: [0, -KEYBOARD_PAN_STEP],
  };
  if (movements[event.key]) {
    event.preventDefault();
    const [x, y] = movements[event.key];
    markViewAdjustedByUser();
    setPan({ x: pan.value.x + x, y: pan.value.y + y });
    return;
  }
  if (event.key === "+" || event.key === "=") {
    event.preventDefault();
    zoomAt(props.zoom + 0.1);
  }
  if (event.key === "-") {
    event.preventDefault();
    zoomAt(props.zoom - 0.1);
  }
}

function handleFocusIn(event) {
  focusedNodeId.value = event.target.closest?.("[data-node-id]")?.dataset.nodeId || "";
  if (!container.value || event.target === container.value) return;
  if (event.target.closest?.("[data-inline-assignee-editor]")) return;
  pointerFixedRootId = "";
  // Date controls are the navigation anchor, including when the user has
  // intentionally panned part of the calendar outside the viewport.
  if (event.target.closest?.(".mind-timeline-calendar")) return;
  const nodeElement = event.target.closest?.(".mind-node-position");
  if (!nodeElement) return;

  const canvasRect = container.value.getBoundingClientRect();
  const nodeRect = nodeElement.getBoundingClientRect();
  const focusRect = event.target.getBoundingClientRect();
  const visibleLeft = canvasRect.left + FOCUS_REVEAL_PADDING;
  const visibleRight = canvasRect.right - FOCUS_REVEAL_PADDING;
  const visibleTop = canvasRect.top + FOCUS_REVEAL_PADDING;
  const visibleBottom = canvasRect.bottom - FOCUS_REVEAL_PADDING;
  const bounds = {
    left: Math.min(nodeRect.left, focusRect.left),
    right: Math.max(nodeRect.right, focusRect.right),
    top: Math.min(nodeRect.top, focusRect.top),
    bottom: Math.max(nodeRect.bottom, focusRect.bottom),
  };
  let offsetX = 0;
  let offsetY = 0;

  if (bounds.left < visibleLeft) offsetX = visibleLeft - bounds.left;
  else if (bounds.right > visibleRight) offsetX = visibleRight - bounds.right;
  if (bounds.top < visibleTop) offsetY = visibleTop - bounds.top;
  else if (bounds.bottom > visibleBottom) offsetY = visibleBottom - bounds.bottom;

  if (offsetX || offsetY) {
    viewAdjustedByUser = true;
    animatePanTo({ x: pan.value.x + offsetX, y: pan.value.y + offsetY });
  }
}

function handleCanvasBlur() {
  pointerFocused.value = false;
  pointerFixedRootId = "";
}

watch(
  () => props.zoom,
  (nextZoom, previousZoom) => {
    if (!container.value || !previousZoom || nextZoom === previousZoom) return;
    if (pendingZoom === nextZoom) {
      pendingZoom = null;
      return;
    }
    markViewAdjustedByUser();
    const anchorX = container.value.clientWidth / 2;
    const anchorY = container.value.clientHeight / 2;
    const ratio = nextZoom / previousZoom;
    setPan({
      x: anchorX - (anchorX - pan.value.x) * ratio,
      y: anchorY - (anchorY - pan.value.y) * ratio,
    }, { zoom: nextZoom });
  },
);

watch(
  () => props.dragEnabled,
  (enabled) => {
    if (!enabled && dragSession) cleanUpNodeDrag(dragSession.dragging);
  },
);

watch(
  () => [props.detailOpen, props.detailFocusId],
  ([open, focusId], [previousOpen, previousFocusId] = []) => {
    if (!open || !focusId) {
      cancelDetailFocus();
      cancelViewAnimation();
      nextTick(refreshCanvasViewportSize);
      return;
    }
    if (open !== previousOpen || focusId !== previousFocusId) scheduleDetailFocus();
  },
  { flush: "post", immediate: true },
);

function handleDetailFocusViewportChange() {
  if (props.detailOpen && props.detailFocusId) scheduleDetailFocus();
}

watch(
  () => {
    const root = layout.value.root;
    if (!root) return null;
    const bounds = layout.value.bounds;
    const calendar = layout.value.nodes.find((node) => node.source.timelineCalendar);
    return {
      id: root.id,
      x: root.x + root.width / 2,
      y: root.y + root.height / 2,
      calendar: calendar ? { id: calendar.source.timelineSelectionId, x: calendar.x, y: calendar.y } : null,
      minX: bounds.minX,
      minY: bounds.minY,
      maxX: bounds.maxX,
      maxY: bounds.maxY,
    };
  },
  (nextRoot, previousRoot) => {
    if (!nextRoot || !container.value) return;
    // Folding a board column owns its viewport, including near pan boundaries.
    if (preservingColumnViewport && initialized && previousRoot?.id === nextRoot.id) return;
    if (initialized && previousRoot?.calendar && nextRoot.calendar) {
      // The calendar remains the visual anchor while its content root changes.
      // Preserve its screen position and zoom across dates,
      // memo selection and subsequent measurements of the new task branch.
      if (previousRoot.calendar.id !== nextRoot.calendar.id) cancelViewAnimation();
      setPan({
        x: pan.value.x + (previousRoot.calendar.x - nextRoot.calendar.x) * props.zoom,
        y: pan.value.y + (previousRoot.calendar.y - nextRoot.calendar.y) * props.zoom,
      });
      return;
    }
    if (
      previousRoot
      && nextRoot.id === previousRoot.id
      && nextRoot.x === previousRoot.x
      && nextRoot.y === previousRoot.y
      && nextRoot.minX === previousRoot.minX
      && nextRoot.minY === previousRoot.minY
      && nextRoot.maxX === previousRoot.maxX
      && nextRoot.maxY === previousRoot.maxY
    ) return;
    if (initialized && previousRoot?.id === nextRoot.id) {
      // Inline editing owns its viewport. Tree growth is revealed by focus as
      // needed, but must not trigger an automatic fit while the user types.
      if (props.nodeRename?.nodeId || props.inlineMetaEditor?.open) {
        setPan(pan.value);
        return;
      }
      if (!viewAdjustedByUser) {
        nextTick(() => {
          if (!viewAdjustedByUser && !props.nodeRename?.nodeId && !props.inlineMetaEditor?.open) fitTree();
        });
        return;
      }
      setPan({
        x: pan.value.x + (previousRoot.x - nextRoot.x) * props.zoom,
        y: pan.value.y + (previousRoot.y - nextRoot.y) * props.zoom,
      });
      return;
    }
    nextTick(() => fitTree({ resetUserView: true }));
  },
  { flush: "post" },
);

onMounted(() => {
  previousSize = {
    width: container.value?.clientWidth || 0,
    height: container.value?.clientHeight || 0,
  };
  refreshCanvasViewportSize();
  window.addEventListener("resize", handleDetailFocusViewportChange);
  nextTick(() => {
    if (Number.isFinite(props.initialViewport?.centerX) && Number.isFinite(props.initialViewport?.centerY)) {
      // A remembered view already has its own zoom. Fitting first would emit
      // another zoom and overwrite it after the pan has been restored.
      initialized = true;
      restoreViewport(props.initialViewport);
      void restoreViewportAfterLayout(props.initialViewport, props.selectedId || layout.value.nodes[0]?.id);
    } else {
      fitTree({ resetUserView: true });
    }
  });
  resizeObserver = new ResizeObserver(([entry]) => {
    const nextSize = {
      width: entry.contentRect.width,
      height: entry.contentRect.height,
    };
    if (nextSize.width <= 0 || nextSize.height <= 0) return;
    refreshCanvasViewportSize();

    if (props.detailOpen && props.detailFocusId) {
      previousSize = nextSize;
      scheduleDetailFocus();
      return;
    }

    if (viewAnimating.value) {
      previousSize = nextSize;
      cancelViewAnimation();
      setPan(pan.value);
      return;
    }

    if (initialized && viewAdjustedByUser && previousSize.width && previousSize.height) {
      setPan({
        x: pan.value.x + (nextSize.width - previousSize.width) / 2,
        y: pan.value.y + (nextSize.height - previousSize.height) / 2,
      });
    } else {
      nextTick(() => {
        if (!viewAdjustedByUser && !props.nodeRename?.nodeId && !props.inlineMetaEditor?.open) fitTree();
      });
    }
    previousSize = nextSize;
  });
  resizeObserver.observe(container.value);
});

onBeforeUnmount(() => {
  cancelAnimationFrameSafe(nodeMetricsFrame);
  pendingNodeMetrics.clear();
  searchLocationRequest += 1;
  finishMinimapDrag();
  resizeObserver?.disconnect();
  window.removeEventListener("resize", handleDetailFocusViewportChange);
  cancelDetailFocus();
  cancelViewAnimation();
  cancelPanning();
  cleanUpNodeDrag(false);
  window.clearTimeout(dragSuppressTimer);
  window.clearTimeout(renameSuppressTimer);
  renameSuppressTimer = null;
  suppressRenameId.value = "";
  clearMouseContextMenuSuppression();
});

function focusNodeControl(nodeId) {
  focusedNodeId.value = nodeId;
  return nextTick(() => {
    const target = [...(container.value?.querySelectorAll?.("[data-node-id]") || [])]
      .find((element) => element.dataset.nodeId === nodeId);
    const control = target?.querySelector?.('button.mind-personal-task-title, .mind-timeline-day-option[aria-checked="true"], .task-calendar-week-label[aria-checked="true"]') || target;
    control?.focus?.({ preventScroll: true });
    return Boolean(target);
  });
}

function focusDetailNodeControl(nodeId) {
  focusNode(nodeId, { detail: true });
  return focusNodeControl(nodeId);
}

async function locateSearchResult(nodeId, ancestorIds = [], requireSearchMatch = true) {
  const request = ++searchLocationRequest;
  markViewAdjustedByUser();
  focusedNodeId.value = nodeId;
  const collapsed = new Set(props.collapsedIds);
  for (const ancestorId of ancestorIds) {
    if (collapsed.has(ancestorId)) emit("toggle", ancestorId, { source: "search" });
  }
  await nextTick();
  if (layoutNodeById.value.has(nodeId)) await waitForNodeLayout(nodeId, request);
  if (
    request !== searchLocationRequest
    || (requireSearchMatch && (!props.searchActive || props.searchCurrentId !== nodeId))
  ) return;
  focusNode(nodeId, { detail: props.detailOpen });
}

async function waitForNodeLayout(nodeId, request) {
  // Newly opened panes first render with estimated node sizes. Let the resize
  // observer and its batched layout finish before computing the final center.
  let previous = "", stableFrames = 0;
  for (let frame = 0; frame < 16 && stableFrames < 2; frame++) {
    await new Promise(resolve => requestAnimationFrameSafe(resolve));
    await nextTick();
    if (request !== searchLocationRequest || !container.value) return false;
    const node = layout.value.nodes.find(item => detailFocusNodeKey(item) === nodeId);
    const element = [...container.value.querySelectorAll('[data-node-id]')].find(item => item.dataset.nodeId === nodeId);
    const measured = element?.getBoundingClientRect();
    const measuredLayout = node && measured && Math.abs(measured.width / props.zoom - node.width) <= 1
      && Math.abs(measured.height / props.zoom - node.height) <= 1;
    // A target can already have its final size while an ancestor's measured
    // width is still queued. Centering against that estimated path shifts the
    // target again when the batch commits (for example after clearing search).
    const signature = measuredLayout && !pendingNodeMetrics.size && !nodeMetricsFrame
      ? `${node.x}:${node.y}:${node.width}:${node.height}:${props.zoom}:${container.value.clientWidth}:${container.value.clientHeight}` : "";
    stableFrames = signature && signature === previous ? stableFrames + 1 : 0;
    previous = signature;
  }
  return Boolean(previous);
}

async function locateSourceNode(nodeId, { focus = true } = {}) {
  const request = ++searchLocationRequest;
  markViewAdjustedByUser();
  focusedNodeId.value = nodeId;
  if (!await waitForNodeLayout(nodeId, request)) return false;
  // Keyboard focus reveals an offscreen control at the nearest edge. Give
  // explicit location the final pan so that reveal cannot cancel centering.
  const focused = !focus || await focusNodeControl(nodeId);
  if (!focused || request !== searchLocationRequest) return false;
  focusNode(nodeId, { detail: false });
  return true;
}

async function restoreViewportAfterLayout(viewport, nodeId) {
  const request = ++searchLocationRequest;
  markViewAdjustedByUser();
  const previousFocus = focusedNodeId.value;
  const anchor = viewport?.anchor;
  if (anchor?.nodeId) focusedNodeId.value = anchor.nodeId;
  await waitForNodeLayout(viewport?.anchor?.nodeId || nodeId, request);
  if (request !== searchLocationRequest || !container.value) return;
  const node = anchor && layout.value.nodes.find(item => detailFocusNodeKey(item) === anchor.nodeId);
  restoreViewport(node ? { ...viewport,
    centerX: node.x + node.width / 2 + anchor.offsetX,
    centerY: node.y + node.height / 2 + anchor.offsetY,
  } : viewport);
  if (anchor?.nodeId && focusedNodeId.value === anchor.nodeId) focusedNodeId.value = previousFocus;
}

function searchStateForNode(layoutNode) {
  if (!props.searchActive || layoutNode.source.quickCreate === true) return "";
  return searchMatches.value.has(layoutNodeKey(layoutNode)) ? "match" : "muted";
}

function captureViewport(anchorNodeId = "") {
  const viewport = canvasViewport.value;
  const result = {
    centerX: viewport.x + viewport.width / 2,
    centerY: viewport.y + viewport.height / 2,
  };
  const node = anchorNodeId && layout.value.nodes.find(item => detailFocusNodeKey(item) === anchorNodeId);
  if (node) result.anchor = { nodeId: anchorNodeId,
    offsetX: result.centerX - node.x - node.width / 2,
    offsetY: result.centerY - node.y - node.height / 2 };
  return result;
}

function restoreViewport(viewport) {
  if (!Number.isFinite(viewport?.centerX) || !Number.isFinite(viewport?.centerY)) return;
  markViewAdjustedByUser();
  setPan({
    x: (container.value?.clientWidth || 0) / 2 - viewport.centerX * props.zoom,
    y: (container.value?.clientHeight || 0) / 2 - viewport.centerY * props.zoom,
  });
}

watch(container, pane => registerTaskProcessCanvas(pane, {
  moving: () => panning.value || viewAnimating.value,
  pin: nodeId => { processAnchorNodeId.value = nodeId; },
  panBy: (x, y, reveal) => {
    if (reveal) cancelViewAnimation();
    setPan({ x: pan.value.x + x, y: pan.value.y + y });
  },
}), { flush: "post" });

defineExpose({
  resetView: () => nextTick(() => fitTree({ resetUserView: true })),
  focusNodeControl,
  focusDetailNodeControl,
  locateSearchResult,
  locateSourceNode,
  locateNode: (nodeId, ancestorIds) => locateSearchResult(nodeId, ancestorIds, false),
  captureViewport,
  restoreViewport,
  restoreViewportAfterLayout,
  previewExternalCopyDrop,
  clearExternalCopyDrop,
});
</script>

<template>
  <div
    ref="container"
    class="mind-canvas"
    :class="{
      'is-panning': panning,
      'is-selecting': Boolean(selectionBox),
      'is-node-dragging': Boolean(draggingId) || externalDropKind === 'calendar-reference',
      'pointer-focused': pointerFocused,
    }"
    role="region"
    tabindex="0"
    :aria-label="label"
    aria-keyshortcuts="Control+C Control+X Control+V Meta+C Meta+X Meta+V"
    :aria-busy="clipboardBusy ? 'true' : undefined"
    :data-cut-node-id="cutNodeId || undefined"
    :data-clipboard-mode="clipboardMode || undefined"
    :data-view-animating="viewAnimating ? 'true' : 'false'"
    :data-drop-placement="dropPlacement || undefined"
    :data-drop-state="dropState || undefined"
    :data-drop-operation="dropOperation || undefined"
    :data-drop-side="dropSide || undefined"
    :data-selected-count="renderedSelectionIds.size"
    data-ai-surface="task.tree"
    @pointerdown.capture="handlePointerDownCapture"
    @pointerdown="handlePointerDown"
    @pointermove="handleCanvasPointerMove"
    @pointerup="stopPanning"
    @pointercancel="cancelPanning"
    @wheel.capture="handleWheel"
    @keydown.capture="handleTypeToEdit"
    @keydown="handleKeydown"
    @focusin="handleFocusIn"
    @blur="handleCanvasBlur"
    @contextmenu.capture="handleContextMenuCapture"
    @contextmenu.prevent="handleCanvasContextMenu"
  >
    <div class="mind-canvas-transform" :style="transformStyle">
      <MindMapScene v-memo="[sceneInputs]">
      <svg class="mind-edges" width="1" height="1" aria-hidden="true">
        <path
          v-for="edge in renderedLayout.edges"
          :key="edge.id"
          class="mind-edge"
          :class="`status-${edge.status}`"
          :d="edgePath(edge)"
          :data-parent-id="edge.parentId"
          :data-child-id="edge.childId"
          fill="none"
        />
        <rect
          v-if="dropGuide && dropPlacement !== 'inside'"
          class="mind-drop-guide mind-drop-insertion-indicator"
          :class="{
            'is-category': draggingKind === 'category' || externalDropKind === 'category',
            'is-invalid': dropState === 'invalid',
          }"
          :x="dropGuide.x1"
          :y="dropGuide.y - 0.25"
          :width="dropGuide.x2 - dropGuide.x1"
          height="0.5"
          rx="0.25"
          fill="none"
          vector-effect="non-scaling-stroke"
          :data-drop-target-id="dropTargetId"
          :data-reference-node-id="dropTargetId"
          :data-drop-placement="dropPlacement"
          :data-drop-state="dropState"
        />
      </svg>

      <!-- Calendar selection changes its logical node ID, but it is one
           persistent navigator. Keep its grid, focus and scroll state mounted. -->
      <template v-for="layoutNode in renderedLayout.nodes"
        :key="layoutNode.source.taskPoolBoard ? 'personal-task-pool'
          : layoutNode.source.timelineCalendar ? 'todo-timeline:calendar'
          : layoutNode.source.timelineTaskGroupSwitch ? 'todo-timeline:collection'
          : layoutNode.id">
      <slot v-if="layoutNode.source.taskPoolBoard" name="task-pool" :layout-node="layoutNode" />
      <slot v-else-if="layoutNode.source.outgoingBoard" name="outgoing-board" :layout-node="layoutNode"
        :resize="handleNodeResize" :context-menu="handleNodeContextMenu"
        :start-reference-drag="handleListReferenceDragStart" :drag-enabled="dragEnabled"
        :dragging-id="draggingId" :suppress-select-id="suppressSelectId" />
      <MindMapNode v-else
        :layout-node="layoutNode"
        :view-mode-busy="viewModeBusy"
        :context-menu-enabled="!layoutNode.source.dailyWorkTask"
        :selected-id="selectedId === layoutNodeKey(layoutNode) ? selectedId : ''"
        :multi-selected="renderedSelectionIds.has(layoutNodeKey(layoutNode))"
        :detail-focus-id="detailFocusId === layoutNodeKey(layoutNode) ? detailFocusId : ''"
        :search-state="searchStateForNode(layoutNode)"
        :search-current="searchCurrentId === layoutNodeKey(layoutNode)"
        :workflow-color-muted="!isTaskWorkflowColorEnabled(layoutNode.source, workflowFilterStates, workflowFilterToday)"
        :today="workflowFilterToday"
        :show-task-workflow-state="showTaskWorkflowState"
        :show-task-planning-horizon="showTaskPlanningHorizon"
        :show-task-source="showTaskSource"
        :show-task-assignee="showTaskAssignee"
        :show-task-estimated-completion-date="showTaskEstimatedCompletionDate"
        :branch-context-menu-enabled="branchContextMenuEnabled"
        :node-rename="nodeRename.nodeId === layoutNodeKey(layoutNode) ? nodeRename : INACTIVE_NODE_EDITOR"
        :inline-meta-editor="inlineMetaEditor.nodeId === layoutNodeKey(layoutNode) ? inlineMetaEditor : INACTIVE_NODE_EDITOR"
        :assignee-options="assigneeOptions"
        :rename-meta-open="renameMetaOpen"
        :native-date-editor-open="inlineMetaEditor.open && ['startDate', 'estimatedCompletionDate'].includes(inlineMetaEditor.field)"
        :rename-meta-saving="renameMetaSaving"
        :workflow-saving="Boolean(workflowSavingTaskId) && workflowSavingTaskId === String(layoutNode.source.taskId || layoutNode.source.entityId || '')"
        :drag-enabled="dragEnabled"
        :external-reference-enabled="externalDropEnabled"
        :calendar-drag-active="calendarDragActive"
        :calendar-drop="calendarDrop"
        :cut-pending="cutNodeId === (layoutNode.source.sourceId || layoutNode.source.id) || cutNodeIds.includes(layoutNode.source.sourceId || layoutNode.source.id)"
        :dragging="draggingIds.includes(layoutNode.source.sourceId || layoutNode.source.id)"
        :drop-state="dropPlacement === 'inside' && dropTargetId === (layoutNode.source.sourceId || layoutNode.source.id) ? dropState : ''"
        :drop-side="dropTargetId === layoutNode.id ? dropSide : ''"
        :suppress-select="layoutNode.source.timelineCalendar ? calendarDragActive || suppressCalendarSelect : suppressSelectId === (layoutNode.source.sourceId || layoutNode.source.id)"
        :suppress-rename="suppressRenameId === (layoutNode.source.sourceId || layoutNode.source.id)"
        @select="(id, selectedNode, options) => emit('select', id, selectedNode, options)"
        @toggle="(id) => emit('toggle', id, { source: 'branch-control' })"
        @view-mode-change="emit('view-mode-change', $event)"
        @drag-start="handleNodeDragStart"
        @context-menu="handleNodeContextMenu"
        @node-resize="handleNodeResize"
        @node-rename-start="emit('node-rename-start', $event)"
        @node-rename-input="emit('node-rename-input', $event)"
        @node-rename-save="emit('node-rename-save', $event)"
        @node-rename-cancel="emit('node-rename-cancel', $event)"
        @node-assignee-mention-select="emit('node-assignee-mention-select', $event)"
        @node-meta-edit="emit('node-meta-edit', $event)"
        @task-complete="emit('task-complete', $event)"
        @task-accept="emit('task-accept', $event)"
        @reminder-action="(action, target) => emit('reminder-action', action, target)"
        @timeline-month-change="emit('timeline-month-change', $event)"
        @timeline-week-change="emit('timeline-week-change', $event)"
        @timeline-day-change="emit('timeline-day-change', $event)"
        @timeline-calendar-browse="emit('timeline-calendar-browse', $event)"
        @timeline-person-change="emit('timeline-person-change', $event)"
        @timeline-memo="emit('timeline-memo', $event)"
        @timeline-all="emit('timeline-all', $event)"
        @personal-task-group-change="emit('personal-task-group-change', $event)"
        @personal-task-filter-change="emit('personal-task-filter-change', $event)"
        @daily-work-direction-change="(value, node) => emit('daily-work-direction-change', value, node)"
        @timeline-incoming="emit('timeline-incoming', $event)"
        @timeline-archived="emit('timeline-archived', $event)"
        @timeline-today="emit('timeline-today')"
      />
      </template>
      </MindMapScene>
    </div>

    <div
      v-if="selectionBox"
      class="mind-selection-marquee"
      :style="selectionBoxStyle"
      data-ai-surface="task.tree.selection-marquee"
      aria-hidden="true"
    ></div>

    <svg
      v-if="!detailOpen && minimapVisible && minimapGeometry && canvasSize.width > 0 && canvasSize.height > 0"
      ref="minimap"
      class="mind-minimap"
      :class="{ 'is-dragging': minimapDragging }"
      :style="minimapStyle"
      :viewBox="`0 0 ${MINIMAP_WIDTH} ${MINIMAP_HEIGHT}`"
      role="group"
      aria-label="脑图缩略图，拖动亮色区域可移动当前视图，鼠标位置对应主画面中心"
      data-ai-surface="task.tree.minimap"
      :data-minimap-scale="minimapGeometry.scale"
      :data-world-min-x="minimapGeometry.minX"
      :data-world-min-y="minimapGeometry.minY"
      :data-world-max-x="minimapGeometry.maxX"
      :data-world-max-y="minimapGeometry.maxY"
      @pointerdown.stop.prevent="handleMinimapPointerDown"
      @pointermove.stop.prevent="handleMinimapPointerMove"
      @pointerup.stop.prevent="finishMinimapDrag"
      @pointercancel.stop.prevent="finishMinimapDrag"
      @lostpointercapture.stop="finishMinimapDrag"
      @wheel.stop.prevent
      @contextmenu.stop.prevent
    >
      <title>脑图缩略图，拖动亮色区域可移动当前视图，鼠标位置对应主画面中心</title>
      <defs>
        <clipPath :id="minimapClipId">
          <rect
            :x="minimapGeometry.offsetX"
            :y="minimapGeometry.offsetY"
            :width="minimapGeometry.plotWidth"
            :height="minimapGeometry.plotHeight"
            rx="4"
          />
        </clipPath>
        <mask :id="minimapViewportMaskId" maskUnits="userSpaceOnUse">
          <rect
            :x="minimapGeometry.offsetX"
            :y="minimapGeometry.offsetY"
            :width="minimapGeometry.plotWidth"
            :height="minimapGeometry.plotHeight"
            fill="white"
          />
          <rect
            v-if="minimapGeometry.viewportRect"
            :x="minimapGeometry.viewportRect.x"
            :y="minimapGeometry.viewportRect.y"
            :width="minimapGeometry.viewportRect.width"
            :height="minimapGeometry.viewportRect.height"
            fill="black"
          />
        </mask>
      </defs>
      <rect
        class="mind-minimap-plot"
        :x="minimapGeometry.offsetX"
        :y="minimapGeometry.offsetY"
        :width="minimapGeometry.plotWidth"
        :height="minimapGeometry.plotHeight"
        rx="4"
      />
      <g :clip-path="`url(#${minimapClipId})`">
        <MindMapScene>
        <g :transform="minimapTreeTransform">
          <path
            v-for="edge in layout.edges"
            :key="`minimap-edge-${edge.id}`"
            class="mind-minimap-edge"
            :d="edgePath(edge)"
            :data-minimap-edge-id="edge.id"
            vector-effect="non-scaling-stroke"
            fill="none"
          />
          <rect
            v-for="layoutNode in layout.nodes"
            :key="`minimap-node-${layoutNode.id}`"
            class="mind-minimap-node"
            :class="minimapNodeClasses(layoutNode)"
            :x="layoutNode.x"
            :y="layoutNode.y"
            :width="layoutNode.width"
            :height="layoutNode.height"
            :rx="Math.min(6 / minimapTreeScale, layoutNode.height / 5)"
            :data-minimap-node-id="layoutNodeKey(layoutNode)"
            vector-effect="non-scaling-stroke"
          />
        </g>
        </MindMapScene>
      </g>
      <rect
        v-if="minimapGeometry.viewportRect"
        class="mind-minimap-outside-shade"
        :x="minimapGeometry.offsetX"
        :y="minimapGeometry.offsetY"
        :width="minimapGeometry.plotWidth"
        :height="minimapGeometry.plotHeight"
        :mask="`url(#${minimapViewportMaskId})`"
        rx="4"
        pointer-events="none"
      />
      <rect
        v-if="minimapGeometry.viewportRect"
        class="mind-minimap-viewport"
        :x="minimapGeometry.viewportRect.x"
        :y="minimapGeometry.viewportRect.y"
        :width="minimapGeometry.viewportRect.width"
        :height="minimapGeometry.viewportRect.height"
        :data-world-x="minimapGeometry.viewport.x"
        :data-world-y="minimapGeometry.viewport.y"
        :data-world-width="minimapGeometry.viewport.width"
        :data-world-height="minimapGeometry.viewport.height"
        data-minimap-viewport
        pointer-events="none"
        :clip-path="`url(#${minimapClipId})`"
      />
      <rect
        v-if="minimapGeometry.viewportHitRect"
        class="mind-minimap-viewport-hit"
        :x="minimapGeometry.viewportHitRect.x"
        :y="minimapGeometry.viewportHitRect.y"
        :width="minimapGeometry.viewportHitRect.width"
        :height="minimapGeometry.viewportHitRect.height"
        data-minimap-viewport-hit
        :clip-path="`url(#${minimapClipId})`"
      />
      <rect
        class="mind-minimap-interaction-surface"
        :x="minimapGeometry.offsetX"
        :y="minimapGeometry.offsetY"
        :width="minimapGeometry.plotWidth"
        :height="minimapGeometry.plotHeight"
        rx="4"
        data-minimap-interaction-surface
      />
    </svg>

    <p class="sr-only" aria-live="polite">{{ draggingId ? `${dragSourceTitle}，${dropMessage || dragHint}` : "" }}</p>

    <MindMapDragPointer ref="dragPointerIndicator" :active="Boolean(draggingId)" :kind="draggingKind" />
  </div>
</template>
