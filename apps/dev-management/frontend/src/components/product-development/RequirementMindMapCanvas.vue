<script setup>
import { inject, computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  ChevronRight,
  FilePlus2,
  FolderPlus,
  Maximize2,
  MessageCircle,
  MessageSquarePlus,
  Package,
  PackagePlus,
  Pencil,
  RotateCcw,
  Trash2,
  ZoomIn,
  ZoomOut,
} from "@lucide/vue";
import { Handle, Position, VueFlow } from "@vue-flow/core";
import "@vue-flow/core/dist/style.css";
import "@vue-flow/core/dist/theme-default.css";
import "./product-catalog-context-menu.css";

import ProductCatalogCardSummary from "./ProductCatalogCardSummary.vue";
import ProductCommentPopover from "./ProductCommentPopover.vue";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import RequirementMindMapRequirementCard from "./RequirementMindMapRequirementCard.vue";
import RequirementMindMapStats from "./RequirementMindMapStats.vue";
import { requirementMindMapContextActions } from "./requirement-mind-map-context";
import { formatDevelopmentPeriod } from "./requirement-development-period";
import { displayedHardwareRequirementCount } from "./requirement-mind-map-display.js";
import { REQUIREMENT_FILTER_COMMENTS } from "./requirement-filter-counts.js";
import { useProductCommentCounts } from "./useProductCommentCounts";
import { useRequirementTreeDisplay, useRequirementTreeFlowSync } from "./useRequirementTreeDisplay.js";
import { projectRequirementMindMapContent } from "./requirement-mind-map-content";
import {
  REQUIREMENT_MIND_MAP_METRICS,
  buildRequirementMindMapLayoutFromSource,
  buildRequirementMindMapSourceTree,
  normalizeRequirementMindMapRequirementNodeSize,
  requirementMindMapNodeId,
} from "./requirement-mind-map-layout";
import { canvasWheelZoomDelta } from "@/data/canvas-viewport";
import {
  productCommentBadgeText,
  productCommentTargetForNode,
  productCommentTotalForTree,
} from "@/data/product-comments";
import {
  normalizeRequirementMindMapZoom,
  REQUIREMENT_MIND_MAP_MAX_ZOOM,
  REQUIREMENT_MIND_MAP_MIN_ZOOM,
  requirementMindMapWheelViewport,
} from "@/data/requirement-mind-map-zoom";

const MIN_ZOOM = REQUIREMENT_MIND_MAP_MIN_ZOOM;
const MAX_ZOOM = REQUIREMENT_MIND_MAP_MAX_ZOOM;
const KEYBOARD_PAN_STEP = 44;
const PRODUCT_NODE_VERTICAL_CHROME = 12;
const CONTEXT_MENU_MARGIN = 8;
const REQUIREMENT_REVEAL_VIEWPORT_TIMEOUT_MS = 1_000;
const AUTOMATIC_VIEWPORT_TIMEOUT = Symbol("automatic-viewport-timeout");

const props = defineProps({
  active: { type: Boolean, default: true },
  tree: { type: Array, default: () => [] },
  readOnlySoftwareRequirements: { type: Array, default: () => [] },
  softwareRequirementCountLoading: { type: Boolean, default: false },
  softwareRequirementCountError: { type: Boolean, default: false },
  sourceTree: { type: Object, default: null },
  sourceLabel: { type: String, default: "产品档案" },
  catalogUpdatedAt: { type: String, default: "" },
  catalogRefreshError: { type: String, default: "" },
  initialViewport: { type: Object, default: null },
  initialLayoutReady: { type: Boolean, default: true },
  expandedIds: { type: Array, default: () => [] },
  selectedNodeId: { type: String, default: "" },
  canCreateRequirements: { type: Boolean, default: false },
  canManageCatalog: { type: Boolean, default: false },
  canReorderCatalog: { type: Boolean, default: false },
  treeActive: { type: Boolean, default: true },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
  searchQuery: { type: String, default: "" },
  filterSignature: { type: String, default: "" },
  preserveCatalog: { type: Boolean, default: false },
  pruneAfterFilter: { type: Boolean, default: false },
  expandAfterFilter: { type: Boolean, default: false },
  filterState: { type: Object, default: () => ({}) },
  contentMode: { type: String, default: "" },
  pendingReviewStage: { type: String, default: "待审核" },
  showRequirementOwner: { type: Boolean, default: true },
  navigationSignature: { type: String, default: "" },
  draftIdentity: { type: String, default: "" },
  batchMode: { type: Boolean, default: false },
  selectedRequirementIds: { type: Array, default: () => [] },
  disabledRequirementIds: { type: Array, default: () => [] },
});

const emit = defineEmits([
  "expand-nodes",
  "toggle",
  "select-scope",
  "select-node",
  "open-requirement",
  "toggle-requirement-selection",
  "retry",
  "reset-overview",
  "viewport-change",
  "context-select",
  "context-action",
  "reorder-node",
]);

const shell = ref(null);
const flowApi = ref(null);
const currentViewport = ref({ x: 0, y: 0, zoom: 1 });
const preferredZoom = ref(null);
const viewportReady = ref(false);
const productNodeHeights = ref({});
const requirementNodeSizes = ref({});
const contextMenuRef = ref(null);
const contextMenu = ref({ open: false, x: 0, y: 0, node: null, actions: [] });
const commentPopover = ref({ open: false, target: null, anchor: null, card: null, returnFocus: null, focusComposer: false });
const draggedNodeId = ref(null);
const selectedRequirementIdSet = computed(() => new Set(
  props.selectedRequirementIds.map((id) => Number(id)).filter(Boolean),
));
const disabledRequirementIdSet = computed(() => new Set(
  props.disabledRequirementIds.map((id) => Number(id)).filter(Boolean),
));
const nodeDropTarget = ref(null);
let suppressNodeClickUntil = 0;
const showProposals = computed(() => !props.contentMode || ["all", "proposal"].includes(props.contentMode));
const showRequirements = computed(() => !props.contentMode || ["all", "requirement"].includes(props.contentMode));
const showComments = computed(() => !props.contentMode || ["all", "comment"].includes(props.contentMode));
const commentSearch = computed(() => props.contentMode && showComments.value ? props.searchQuery.trim() : "");
const inheritedFilterComments = inject(REQUIREMENT_FILTER_COMMENTS, null);
const commentCounts = inheritedFilterComments || useProductCommentCounts(
  computed(() => props.active && showComments.value), commentSearch, computed(() => props.draftIdentity),
);
let contextMenuTrigger = null;
let pendingAnchor = null;
let fitTimer = null;
let productHeightFrame = null;
let requirementSizeFrame = null;
let fitMeasurementWaits = 0;
const pendingProductHeights = new Map();
const pendingRequirementSizes = new Map();
let initialized = false;
let automaticViewportChangeDepth = 0;
let viewportChangeStartZoom = null;
let preservedViewport = null;
let viewportRevision = 0;

const projectedSource = computed(() => {
  const source = props.sourceTree || buildRequirementMindMapSourceTree(props.tree, {
    readOnlySoftwareRequirements: props.readOnlySoftwareRequirements,
  });
  return props.contentMode ? projectRequirementMindMapContent(source, props.contentMode, props.pendingReviewStage) : source;
});
const { displayedSource: requirementMindMapSource, catalogPruned } = useRequirementTreeDisplay({
  props, source: projectedSource, comments: commentCounts, showComments, shell, emit,
});
const canReorderDisplayedCatalog = computed(() => props.canReorderCatalog && !catalogPruned.value);
const layout = computed(() => buildRequirementMindMapLayoutFromSource(
  requirementMindMapSource.value,
  {
    expandedIds: props.expandedIds,
    selectedNodeId: props.selectedNodeId,
    productNodeHeights: productNodeHeights.value,
    requirementNodeSizes: requirementNodeSizes.value,
    virtualize: true,
  },
));
const commentCountsLoading = computed(() => (
  commentCounts.status.value === "idle" || commentCounts.status.value === "loading"
));
useRequirementTreeFlowSync(props, layout, flowApi);
const commentCountsError = computed(() => commentCounts.status.value === "error");
const visibleProductNodeIds = computed(() => layout.value.nodes
  .filter((node) => node.data.kind === "product")
  .map((node) => node.id));
const visibleRequirementNodeIds = computed(() => layout.value.nodes
  .filter((node) => node.data.kind === "requirement")
  .map((node) => node.id));
const hasDirectory = computed(() => (
  Boolean(requirementMindMapSource.value?.children?.length)
));
const hasCanvasContent = computed(() => (
  hasDirectory.value
  || (
    props.sourceTree?.productSource === "custom"
    && props.canManageCatalog
    && !props.filterSignature
  )
));
const gridStyle = computed(() => {
  const size = Math.max(8, 20 * currentViewport.value.zoom);
  return {
    "--requirement-grid-size": `${size}px`,
    "--requirement-grid-x": `${currentViewport.value.x % size}px`,
    "--requirement-grid-y": `${currentViewport.value.y % size}px`,
  };
});
const emptyMessage = computed(() => {
  if (props.loading) return `正在读取${props.sourceLabel}...`;
  if (props.error) return `${props.sourceLabel}暂时无法读取。`;
  if (props.filterSignature) return "没有匹配的硬件需求";
  return `${props.sourceLabel}暂无可显示内容。`;
});

function nodeKindLabel(kind) {
  return {
    domain: "产品域",
    directory: "目录",
    "category-a": "二级分类",
    "category-b": "三级分类",
    "level-four": "四级分类",
    product: "产品",
  }[kind] || "目录";
}

function nodeSiblings(data) {
  const parentId = data?.sourceNode?.parentId == null
    ? `custom-tree:${data?.customTreeId}` : `custom:${data.sourceNode.parentId}`;
  return (layout.value.sourceById.get(parentId)?.catalogChildren || [])
    .filter((node) => ["domain", "directory", "product"].includes(node.kind));
}

function canReorderNode(data) {
  if (!canReorderDisplayedCatalog.value || data?.productSource !== "custom") return false;
  return ["domain", "directory", "product"].includes(data.kind)
    && nodeSiblings(data).length > 1;
}

function canMoveSource(data) {
  return Boolean(canReorderDisplayedCatalog.value && data?.productSource === "custom"
    && ["directory", "product"].includes(data.kind));
}

function canDragNode(data) {
  return canReorderNode(data) || canMoveSource(data);
}

function canDropInto(data) {
  if (draggedNodeId.value === null || Number(data.rawNodeId) === draggedNodeId.value) return false;
  const source = layout.value.sourceById.get(`custom:${draggedNodeId.value}`);
  if (!source || !canMoveSource(source) || data?.productSource !== "custom"
      || !["domain", "directory"].includes(data.kind) || data.effectiveActive === false) return false;
  if (Number(source.sourceNode?.parentId) === Number(data.rawNodeId)) return false;
  return !(data.sourceNode?.path || []).some((entry) => Number(entry.id) === draggedNodeId.value);
}

function canDropForReorder(data) {
  if (draggedNodeId.value === null || Number(data.rawNodeId) === draggedNodeId.value) return false;
  const source = layout.value.sourceById.get(`custom:${draggedNodeId.value}`);
  if (!source || !canReorderNode(source) || !canReorderNode(data)) return false;
  return source.sourceNode?.parentId === data.sourceNode?.parentId;
}

function clearNodeDrag() {
  draggedNodeId.value = null;
  nodeDropTarget.value = null;
}

function startNodeDrag(data, event) {
  if (!canDragNode(data)) {
    event.preventDefault();
    return;
  }
  closeNodeContextMenu();
  draggedNodeId.value = Number(data.rawNodeId);
  nodeDropTarget.value = null;
  suppressNodeClickUntil = Date.now() + 1000;
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", String(data.rawNodeId));
  }
}

function dragNodeOver(data, event) {
  if (draggedNodeId.value === null) return;
  event.preventDefault();
  const bounds = event.currentTarget.getBoundingClientRect();
  const relativeY = bounds.height ? (event.clientY - bounds.top) / bounds.height : 0.5;
  if (data.kind !== "product" && relativeY >= 0.25 && relativeY <= 0.75) {
    if (!canDropInto(data)) {
      nodeDropTarget.value = null;
      if (event.dataTransfer) event.dataTransfer.dropEffect = "none";
      return;
    }
    if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
    nodeDropTarget.value = { id: Number(data.rawNodeId), placement: "inside" };
    return;
  }
  if (!canDropForReorder(data)) {
    nodeDropTarget.value = null;
    if (event.dataTransfer) event.dataTransfer.dropEffect = "none";
    return;
  }
  if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
  nodeDropTarget.value = {
    id: Number(data.rawNodeId),
    placement: event.clientY < bounds.top + bounds.height / 2 ? "before" : "after",
  };
}

function leaveNode(data, event) {
  if (event.currentTarget.contains(event.relatedTarget)) return;
  if (nodeDropTarget.value?.id === Number(data.rawNodeId)) nodeDropTarget.value = null;
}

function dropNode(data, event) {
  if (draggedNodeId.value === null) return;
  event.preventDefault();
  const sourceId = draggedNodeId.value;
  const target = nodeDropTarget.value;
  const valid = target?.id === Number(data.rawNodeId)
    && (target.placement === "inside" ? canDropInto(data) : canDropForReorder(data));
  clearNodeDrag();
  suppressNodeClickUntil = Date.now() + 250;
  if (!valid) return;
  if (target.placement === "inside") emit("move-node", { sourceId, targetId: target.id });
  else emit("reorder-node", { sourceId, targetId: target.id, placement: target.placement });
}

function endNodeDrag() {
  clearNodeDrag();
  suppressNodeClickUntil = Date.now() + 250;
}

function suppressClickAfterNodeDrag(event) {
  if (Date.now() >= suppressNodeClickUntil) return;
  event.preventDefault();
  event.stopPropagation();
}

function handleNodeOrderKeydown(data, event) {
  if (!["ArrowUp", "ArrowDown"].includes(event.key) || !canReorderNode(data)) return;
  event.preventDefault();
  event.stopPropagation();
  const siblings = nodeSiblings(data);
  const index = siblings.findIndex((node) => Number(node.rawNodeId) === Number(data.rawNodeId));
  const target = siblings[index + (event.key === "ArrowUp" ? -1 : 1)];
  if (!target) return;
  emit("reorder-node", {
    sourceId: data.rawNodeId,
    targetId: target.rawNodeId,
    placement: event.key === "ArrowUp" ? "before" : "after",
    restoreFocus: true,
  });
}

function requirementStage(item) {
  return item?.stage || "未指定阶段";
}

function requirementType(item) {
  return item?.requirementType || "未指定类型";
}

function requirementCreator(item) {
  return item?.createdBy || item?.createdByUserId || "未知创建人";
}

function requirementOwner(item) {
  return item?.owner || "未指定负责人";
}

function requirementCardAriaLabel(item) {
  const targetMonth = formatDevelopmentPeriod(item?.targetMonth) || "未设置月份";
  const isReadOnlyAssociation = item?.isReadOnlySoftwareRequirement || item?.recordKind === "software";
  const label = isReadOnlyAssociation ? "软件需求" : "硬件需求";
  const ownerLabel = props.showRequirementOwner ? `，负责人 ${requirementOwner(item)}` : "";
  return `查看${label}：${item?.requirementNo || item?.defectNo || item?.id} ${item?.title || `未命名${label}`}，${label}类型 ${requirementType(item)}，${label}阶段 ${requirementStage(item)}，执行月份 ${targetMonth}，创建人 ${requirementCreator(item)}${ownerLabel}${isReadOnlyAssociation ? "；保留原产品档案归属，打开软件需求详情" : ""}`;
}

function productStatus(product) {
  if (product?.isHistorical) return "历史";
  return product?.lifecycle || (product?.isActive === false ? "已失效" : "有效");
}

function productCommentTarget(data) {
  const target = productCommentTargetForNode(data);
  if (!target) return null;
  return {
    nodeId: data.id,
    productSource: target.productSource,
    productId: target.productId,
    productName: data.product?.name || data.title || "未命名产品",
  };
}

function catalogCommentCount(data) {
  return productCommentTotalForTree(data, commentCounts.matchedCounts.value);
}

function catalogCommentSummary(data) {
  if (commentCountsLoading.value) return "留言数量加载中";
  if (commentCountsError.value) return `留言数量加载失败，上次已知 ${catalogCommentCount(data)} 条`;
  return `${catalogCommentCount(data)} 条留言`;
}

function productCommentCount(data) {
  const target = productCommentTarget(data);
  return target ? commentCounts.matchedCountFor(target.productSource, target.productId) : 0;
}

function productCommentCountError(data) {
  const target = productCommentTarget(data);
  return target
    ? commentCounts.hasCountError(target.productSource, target.productId)
    : commentCounts.status.value === "error";
}

function productCommentBadgeLabel(data) {
  const count = productCommentCount(data);
  const productName = data.product?.name || "当前产品";
  if (productCommentCountError(data)) {
    return `${productName}的留言数量加载失败，打开留言并重试；上次已知 ${count} 条`;
  }
  return `${productName}有 ${count} 条留言，打开留言`;
}

function productCommentBadge(data) {
  return [...(shell.value?.querySelectorAll?.("[data-product-comment-node-id]") || [])]
    .find((element) => element.dataset.productCommentNodeId === data.id) || null;
}

function productCommentCard(nodeId) {
  return [...(shell.value?.querySelectorAll?.(".requirement-map-product[data-requirement-map-node-id]") || [])]
    .find((element) => element.dataset.requirementMapNodeId === nodeId) || null;
}

function closeProductComments({ restoreFocus = true } = {}) {
  if (!commentPopover.value.open) return;
  const returnFocus = commentPopover.value.returnFocus;
  const fallbackFocus = canvasNodeAction(commentPopover.value.target?.nodeId);
  commentPopover.value = { open: false, target: null, anchor: null, card: null, returnFocus: null, focusComposer: false };
  const focusTarget = returnFocus?.isConnected ? returnFocus : fallbackFocus;
  if (restoreFocus && focusTarget?.isConnected) nextTick(() => focusTarget.focus?.({ preventScroll: true }));
}

function openProductComments(data, { trigger = null, focusComposer = false } = {}) {
  const target = productCommentTarget(data);
  if (!target) return;
  closeNodeContextMenu();
  const anchor = productCommentBadge(data) || trigger || canvasNodeAction(data.id);
  commentPopover.value = {
    open: true,
    target,
    anchor,
    card: productCommentCard(data.id),
    returnFocus: trigger || anchor,
    focusComposer,
  };
  void commentCounts.refreshCounts();
}

function handleProductCommentStateChange(state) {
  const target = commentPopover.value.target;
  if (!target) return;
  commentCounts.setTargetState(target.productSource, target.productId, state);
  nextTick(() => {
    if (!commentPopover.value.open) return;
    const anchor = commentPopover.value.anchor?.isConnected
      ? commentPopover.value.anchor : canvasNodeAction(target.nodeId);
    const card = commentPopover.value.card?.isConnected
      ? commentPopover.value.card : productCommentCard(target.nodeId);
    if (anchor === commentPopover.value.anchor && card === commentPopover.value.card) return;
    commentPopover.value = {
      ...commentPopover.value,
      anchor,
      card,
    };
  });
}

function canSelectScope(data) {
  if (!props.canCreateRequirements || props.loading || props.error) return false;
  if (!data || data.kind === "root" || data.isHistorical) return false;
  if (data.productSource === "custom") return data.effectiveActive !== false;
  if (data.kind !== "product") return true;
  return data.product?.isActive !== false
    && Number.isInteger(Number(data.product?.productArchiveId))
    && Number(data.product?.productArchiveId) > 0;
}

function canSelectMaintenanceNode(data) {
  return props.canManageCatalog
    && !props.loading
    && !props.error
    && data?.productSource === "custom"
    && ["domain", "directory", "product"].includes(data.kind);
}

function canSelectNode(data) {
  return canSelectScope(data) || canSelectMaintenanceNode(data);
}

function productRequirementSummary(data) {
  return [
    showProposals.value ? `${data.proposalCount || 0} 条提议` : "",
    showRequirements.value ? `${displayedHardwareRequirementCount(data.requirementCount, data.softwareRequirementCount)} 条${data.requirementLabel || "硬件需求"}` : "",
    props.contentMode === "comment" ? catalogCommentSummary(data) : "",
  ].filter(Boolean).join("，");
}

function productNodeSummaryLabel(data) {
  const name = data.product?.abbr || data.product?.name || data.title;
  return `${name}，${productRequirementSummary(data)}`;
}

function productRequirementCountIsCompact(data) {
  return Math.max(
    Number(data.proposalCount) || 0,
    displayedHardwareRequirementCount(data.requirementCount, data.softwareRequirementCount),
  ) >= 100;
}

function directoryContentSummary(data) {
  return [
    `${data.productCount} 个产品`,
    showProposals.value ? `${data.proposalCount || 0} 条提议` : "",
    showRequirements.value ? `${displayedHardwareRequirementCount(data.requirementCount, data.softwareRequirementCount)} 条${data.requirementLabel || "硬件需求"}` : "",
    showComments.value ? catalogCommentSummary(data) : "",
  ].filter(Boolean).join("，");
}

function directoryToggleLabel(data) {
  const contents = [
    showProposals.value ? `本级提议 ${data.directProposalCount} 条` : "",
    showRequirements.value ? `${data.requirementLabel || "硬件需求"} ${displayedHardwareRequirementCount(data.directRequirementCount, data.directSoftwareRequirementCount)} 条` : "",
    `下级节点 ${data.catalogChildCount} 个`,
  ].filter(Boolean).join("、");
  return `${data.expanded ? '收起' : '展开'}${data.title}的${contents}`;
}

function nodeSelectionAriaLabel(data) {
  const requirementLabel = data.requirementLabel || "硬件需求";
  if (canSelectScope(data)) {
    if (data.kind === "product") {
      return `选择${requirementLabel}归属产品：${data.product?.abbr || data.product?.name}${data.product?.model ? `，型号 ${data.product.model}` : ""}，状态 ${productStatus(data.product)}，${productRequirementSummary(data)}`;
    }
    return `选择${requirementLabel}归属${data.levelLabel || nodeKindLabel(data.kind)}：${data.title}，${directoryContentSummary(data)}`;
  }
  const name = data.kind === "product"
    ? data.product?.abbr || data.product?.name || data.title
    : data.title;
  const inactiveState = data.effectiveActive === false
    ? data.sourceNode?.active === false ? "，已停用" : "，当前路径已停用"
    : "";
  const catalogSummary = data.kind === "product"
    ? `，${productRequirementSummary(data)}`
    : `，${directoryContentSummary(data)}`;
  return `选择维护${data.levelLabel || nodeKindLabel(data.kind)}：${name}${inactiveState}${catalogSummary}`;
}

function productToggleTitle(data) {
  const contents = [
    showRequirements.value ? data.requirementLabel || "硬件需求" : "",
    showProposals.value ? "提议" : "",
  ].filter(Boolean);
  if (!contents.length) contents.push("内容");
  return data.expandable
    ? `${data.expanded ? "收起" : "展开"}${contents.join("及")}`
    : `暂无${contents.join("或")}`;
}

function contextActionsForNode(data) {
  return requirementMindMapContextActions(data, {
    canManageCatalog: props.canManageCatalog && !props.loading && !props.error,
    canMoveNode: canReorderDisplayedCatalog.value && props.treeActive && !props.loading && !props.error,
    canCreateRequirements: props.canCreateRequirements && !props.loading && !props.error,
    canAssignRequirement: canSelectScope(data),
    canComment: showComments.value && Boolean(productCommentTarget(data)),
    treeActive: props.treeActive,
  });
}

function contextActionIcon(action) {
  if (action.kind === "edit") return Pencil;
  if (action.kind === "delete") return Trash2;
  if (action.kind === "move") return FolderPlus;
  if (action.kind === "directory" || action.kind === "domain") return FolderPlus;
  if (action.kind === "product") return PackagePlus;
  if (action.kind === "comment") return MessageSquarePlus;
  return FilePlus2;
}

function normalizedInitialViewport() {
  if (!props.initialViewport || !Number.isFinite(Number(props.initialViewport.zoom))) return null;
  return {
    x: Number(props.initialViewport.x) || 0,
    y: Number(props.initialViewport.y) || 0,
    zoom: normalizeRequirementMindMapZoom(props.initialViewport.zoom) || 1,
  };
}

function canvasIsMeasurable() {
  if (!props.active || !shell.value) return false;
  const bounds = shell.value.getBoundingClientRect();
  return bounds.width > 0 && bounds.height > 0;
}

function cancelScheduledFit() {
  viewportRevision += 1;
  window.clearTimeout(fitTimer);
  fitTimer = null;
  fitMeasurementWaits = 0;
}

async function restoreActiveViewport() {
  cancelScheduledFit();
  const revision = viewportRevision;
  viewportReady.value = false;
  await nextTick();
  if (revision !== viewportRevision || !props.active || !flowApi.value) return;
  if (!initialized && !props.initialLayoutReady) return;
  if (!canvasIsMeasurable()) {
    fitTimer = window.setTimeout(() => {
      if (revision === viewportRevision && props.active) void restoreActiveViewport();
    }, 24);
    return;
  }

  const initialViewport = normalizedInitialViewport();
  const viewport = preservedViewport || (initialized ? currentViewport.value : initialViewport);
  if (!viewport && layout.value.nodes.length) {
    scheduleFit({ duration: 0, revealViewport: true });
    return;
  }

  if (!viewport) {
    viewportReady.value = true;
    return;
  }

  await runAutomaticViewportChange(() => flowApi.value.setViewport(viewport, { duration: 0 }));
  if (revision !== viewportRevision || !props.active) return;
  handleViewportChange(viewport);
  if (!initialized && initialViewport) preferredZoom.value = initialViewport.zoom;
  initialized = true;
  preservedViewport = null;
  viewportReady.value = true;
}

function handleInit(instance) {
  flowApi.value = instance;
  void restoreActiveViewport();
}

function handleNodesInitialized() {
  if (!initialized && props.active && !normalizedInitialViewport()) {
    scheduleFit({ duration: 0, revealViewport: true });
  }
}

function handleViewportChange(viewport) {
  if (contextMenu.value.open) closeNodeContextMenu();
  currentViewport.value = {
    x: Number(viewport?.x) || 0,
    y: Number(viewport?.y) || 0,
    zoom: Number(viewport?.zoom) || 1,
  };
}

function handleViewportChangeStart(viewport) {
  closeNodeContextMenu();
  viewportChangeStartZoom = normalizeRequirementMindMapZoom(viewport?.zoom);
}

function handleViewportChangeEnd(viewport) {
  handleViewportChange(viewport);
  const nextZoom = normalizeRequirementMindMapZoom(viewport?.zoom);
  const zoomChanged = nextZoom !== null
    && viewportChangeStartZoom !== null
    && Math.abs(nextZoom - viewportChangeStartZoom) > 0.0001;
  viewportChangeStartZoom = null;
  if (automaticViewportChangeDepth === 0 && zoomChanged) preferredZoom.value = nextZoom;
  if (automaticViewportChangeDepth === 0) emit("viewport-change", { ...currentViewport.value });
}

async function zoomCanvas(factor) {
  if (!flowApi.value) return;
  closeNodeContextMenu();
  const nextZoom = normalizeRequirementMindMapZoom(currentViewport.value.zoom * factor);
  if (nextZoom === null) return;
  await flowApi.value.zoomTo(nextZoom, { duration: 120 });
  preferredZoom.value = nextZoom;
}

async function panCanvas(deltaX, deltaY) {
  if (!flowApi.value) return;
  closeNodeContextMenu();
  const nextViewport = {
    ...currentViewport.value,
    x: currentViewport.value.x + deltaX,
    y: currentViewport.value.y + deltaY,
  };
  await flowApi.value.setViewport(nextViewport, { duration: 0 });
}

function handleGlobalCtrlWheel(event) {
  if (!props.active || !event.ctrlKey || !flowApi.value || !shell.value) return;
  if (event.composedPath().some((node) => node?.dataset?.productCommentPopover !== undefined)) return;
  const bounds = shell.value.getBoundingClientRect();
  if (!bounds.width || !bounds.height) return;
  const targetInsideCanvas = event.composedPath().includes(shell.value);
  const anchor = targetInsideCanvas
    ? { x: event.clientX - bounds.left, y: event.clientY - bounds.top }
    : { x: bounds.width / 2, y: bounds.height / 2 };
  const nextViewport = requirementMindMapWheelViewport(
    currentViewport.value,
    canvasWheelZoomDelta(event),
    anchor,
  );
  if (!nextViewport) return;

  closeNodeContextMenu();
  event.preventDefault();
  event.stopPropagation();
  handleViewportChange(nextViewport);
  preferredZoom.value = nextViewport.zoom;
  void flowApi.value.setViewport(nextViewport, { duration: 0 });
}

async function runAutomaticViewportChange(action, { timeoutMs = 0 } = {}) {
  automaticViewportChangeDepth += 1;
  let timeoutId = null;
  try {
    const actionPromise = Promise.resolve().then(action);
    if (!(timeoutMs > 0)) return await actionPromise;
    return await Promise.race([
      actionPromise,
      new Promise((resolve) => {
        timeoutId = window.setTimeout(() => resolve(AUTOMATIC_VIEWPORT_TIMEOUT), timeoutMs);
      }),
    ]);
  } finally {
    if (timeoutId !== null) window.clearTimeout(timeoutId);
    automaticViewportChangeDepth = Math.max(0, automaticViewportChangeDepth - 1);
  }
}

function scheduleFit({ duration = initialized ? 220 : 0, revealViewport = !initialized } = {}) {
  window.clearTimeout(fitTimer);
  const revision = ++viewportRevision;
  if (!props.active) return;
  if (!initialized && !props.initialLayoutReady) return;
  if (revealViewport) viewportReady.value = false;
  const attemptFit = () => {
    fitTimer = window.setTimeout(async () => {
      fitTimer = null;
      if (revision !== viewportRevision || !canvasIsMeasurable() || !flowApi.value || !layout.value.nodes.length) return;
      // Offscreen cards use the layout's estimated size until first displayed.
      // Waiting for them here would delay every fit without mounting them.
      const renderedIds = layout.value.virtualized
        ? new Set(flowApi.value.getNodes.map((node) => node.id)) : null;
      const awaitingProductMeasurement = visibleProductNodeIds.value.some(
        (nodeId) => (!renderedIds || renderedIds.has(nodeId)) && productNodeHeights.value[nodeId] == null,
      );
      const awaitingRequirementMeasurement = visibleRequirementNodeIds.value.some(
        (nodeId) => (!renderedIds || renderedIds.has(nodeId)) && requirementNodeSizes.value[nodeId] == null,
      );
      if ((awaitingProductMeasurement || awaitingRequirementMeasurement) && fitMeasurementWaits < 8) {
        fitMeasurementWaits += 1;
        attemptFit();
        return;
      }
      fitMeasurementWaits = 0;
      const fitted = await applyFitView({ restorePreferredZoom: true, duration, revision });
      if (!fitted || revision !== viewportRevision || !props.active) return;
      initialized = true;
      preservedViewport = null;
      if (revealViewport) viewportReady.value = true;
    }, fitMeasurementWaits ? 24 : 0);
  };
  attemptFit();
}

async function applyFitView({ restorePreferredZoom = false, duration = 220, revision = null } = {}) {
  if (!flowApi.value || !layout.value.nodes.length || !canvasIsMeasurable()) return false;
  let completed = false;
  await runAutomaticViewportChange(async () => {
    await nextTick();
    if ((revision !== null && revision !== viewportRevision) || !canvasIsMeasurable()) return;
    if (layout.value.virtualized) {
      // VueFlow can pause prop synchronization during its first measurements.
      // Fit the complete latest projection, including unmounted nodes.
      flowApi.value.setNodes(layout.value.nodes);
      flowApi.value.setEdges(layout.value.edges);
      await nextTick();
      if ((revision !== null && revision !== viewportRevision) || !props.active) return;
    }
    await flowApi.value.fitView({
      padding: 0.16,
      minZoom: MIN_ZOOM,
      maxZoom: 1.08,
      duration,
    });
    if ((revision !== null && revision !== viewportRevision) || !props.active) return;
    if (restorePreferredZoom && preferredZoom.value !== null) {
      await flowApi.value.zoomTo(preferredZoom.value, { duration: 0 });
    }
    completed = true;
  });
  return completed;
}

async function fitView({ restorePreferredZoom = false } = {}) {
  return applyFitView({ restorePreferredZoom });
}

async function resetView() {
  preferredZoom.value = null;
  emit("reset-overview");
  await nextTick();
  scheduleFit();
}

function rememberAnchor(nodeId) {
  const node = layout.value.nodes.find((candidate) => candidate.id === nodeId);
  if (!node) return;
  const viewport = currentViewport.value;
  pendingAnchor = {
    nodeId,
    screenX: node.position.x * viewport.zoom + viewport.x,
    screenY: node.position.y * viewport.zoom + viewport.y,
    zoom: viewport.zoom,
  };
}

function nearestLayoutAnchor() {
  if (!layout.value.nodes.length) return "";
  const nodes = layout.value.nodes;
  const bounds = shell.value?.getBoundingClientRect?.();
  const viewport = currentViewport.value;
  const centerX = bounds?.width ? bounds.width / 2 : 0;
  const centerY = bounds?.height ? bounds.height / 2 : 0;
  return nodes.reduce((nearest, node) => {
    const width = Number.parseFloat(node.style.width) || 0;
    const height = Number.parseFloat(node.style.height) || 0;
    const screenX = (node.position.x + width / 2) * viewport.zoom + viewport.x;
    const screenY = (node.position.y + height / 2) * viewport.zoom + viewport.y;
    const distance = (screenX - centerX) ** 2 + (screenY - centerY) ** 2;
    return distance < nearest.distance ? { id: node.id, distance } : nearest;
  }, { id: "", distance: Number.POSITIVE_INFINITY }).id;
}

function flushProductNodeHeights() {
  productHeightFrame = null;
  const changedIds = [];
  const nextHeights = { ...productNodeHeights.value };
  pendingProductHeights.forEach((height, nodeId) => {
    if (nextHeights[nodeId] === height) return;
    nextHeights[nodeId] = height;
    changedIds.push(nodeId);
  });
  pendingProductHeights.clear();
  if (!changedIds.length) return;

  if (!props.preserveCatalog && !pendingAnchor && initialized) {
    const anchorId = nearestLayoutAnchor();
    if (anchorId) rememberAnchor(anchorId);
  }
  productNodeHeights.value = nextHeights;
  if (!initialized) scheduleFit();
}

function handleProductContentSizeChange(nodeId, contentHeight) {
  const height = Math.max(
    REQUIREMENT_MIND_MAP_METRICS.productHeight,
    Math.ceil((Number(contentHeight) || 0) + PRODUCT_NODE_VERTICAL_CHROME),
  );
  pendingProductHeights.set(nodeId, height);
  if (productHeightFrame !== null) return;
  productHeightFrame = window.requestAnimationFrame(flushProductNodeHeights);
}

function flushRequirementNodeSizes() {
  requirementSizeFrame = null;
  const changedIds = [];
  const nextSizes = { ...requirementNodeSizes.value };
  pendingRequirementSizes.forEach((size, nodeId) => {
    const current = nextSizes[nodeId];
    if (current?.width === size.width && current?.height === size.height) return;
    nextSizes[nodeId] = size;
    changedIds.push(nodeId);
  });
  pendingRequirementSizes.clear();
  if (!changedIds.length) return;

  if (!props.preserveCatalog && !pendingAnchor && initialized) {
    const anchorId = nearestLayoutAnchor();
    if (anchorId) rememberAnchor(anchorId);
  }
  requirementNodeSizes.value = nextSizes;
  if (!initialized) scheduleFit();
}

function handleRequirementContentSizeChange(nodeId, size) {
  pendingRequirementSizes.set(nodeId, normalizeRequirementMindMapRequirementNodeSize(size));
  if (requirementSizeFrame !== null) return;
  requirementSizeFrame = window.requestAnimationFrame(flushRequirementNodeSizes);
}

function toggleNode(nodeId) {
  rememberAnchor(nodeId);
  emit("toggle", nodeId);
}

async function restorePendingAnchor() {
  const anchor = pendingAnchor;
  if (!anchor || !flowApi.value || !canvasIsMeasurable()) return;
  await nextTick();
  if (pendingAnchor !== anchor) return;
  const node = layout.value.nodes.find((candidate) => candidate.id === anchor.nodeId);
  if (!node) return;
  const nextViewport = {
    x: anchor.screenX - node.position.x * anchor.zoom,
    y: anchor.screenY - node.position.y * anchor.zoom,
    zoom: anchor.zoom,
  };
  await flowApi.value.setViewport(nextViewport, { duration: 0 });
  pendingAnchor = null;
}

function canvasNodeAction(nodeId) {
  const container = [...(shell.value?.querySelectorAll?.("[data-requirement-map-node-id]") || [])]
    .find((element) => element.dataset.requirementMapNodeId === nodeId);
  if (!container) return null;
  return container.matches("button") ? container : container.querySelector("button");
}

function nextFrame() {
  return new Promise((resolve) => window.requestAnimationFrame(resolve));
}

async function revealRequirement(requirementId, { horizontalRatio = 0.38 } = {}) {
  const nodeId = requirementMindMapNodeId({ id: requirementId });
  for (let attempt = 0; attempt < 12; attempt += 1) {
    await nextTick();
    await nextFrame();
    const node = layout.value.nodes.find((candidate) => candidate.id === nodeId);
    if (!node || !flowApi.value || !shell.value) continue;
    const bounds = shell.value.getBoundingClientRect();
    const zoom = normalizeRequirementMindMapZoom(currentViewport.value.zoom);
    const width = Number.parseFloat(node.style.width) || REQUIREMENT_MIND_MAP_METRICS.requirementWidth;
    const height = Number.parseFloat(node.style.height) || REQUIREMENT_MIND_MAP_METRICS.requirementHeight;
    const viewportResult = await runAutomaticViewportChange(() => flowApi.value.setViewport({
      x: bounds.width * horizontalRatio - (node.position.x + width / 2) * zoom,
      y: bounds.height / 2 - (node.position.y + height / 2) * zoom,
      zoom,
    }, { duration: 220 }), { timeoutMs: REQUIREMENT_REVEAL_VIEWPORT_TIMEOUT_MS });
    if (viewportResult === AUTOMATIC_VIEWPORT_TIMEOUT || viewportResult === false) return "timeout";
    return true;
  }
  return false;
}

function focusRequirement(requirementId) {
  const action = canvasNodeAction(requirementMindMapNodeId({ id: requirementId }));
  if (!action?.isConnected) return false;
  action.focus({ preventScroll: true });
  return true;
}

function requirementScopeFromNode(data) {
  const product = data.product || {};
  if (data.productSource === "custom") {
    return {
      id: data.id,
      kind: data.kind,
      productSource: "custom",
      customTreeId: Number(data.customTreeId),
      customScopeNodeId: Number(data.customScopeNodeId),
      productScopeLevel: data.productScopeLevel,
      productArchiveId: null,
      productDomain: "",
      productCategoryA: "",
      productCategoryB: "",
      product: data.kind === "product" ? product.name || "" : "",
      productKingdeeCode: data.kind === "product" ? product.kingdeeCode || "" : "",
      productSnapshot: data.kind === "product" ? { ...product } : null,
      productPath: data.productPath || [],
      path: (data.productPath || []).map((item) => item.name),
    };
  }
  return {
    id: data.id,
    kind: data.kind,
    productScopeLevel: data.productScopeLevel,
    productSource: "archive",
    productArchiveId: data.kind === "product" ? Number(product.productArchiveId) : null,
    productDomain: data.productDomain || "",
    productCategoryA: data.categoryA || "",
    productCategoryB: data.categoryB || "",
    levelFour: data.levelFour || "",
    product: data.kind === "product" ? product.name || "" : "",
    productKingdeeCode: data.kind === "product" ? product.kingdeeCode || "" : "",
    productSnapshot: data.kind === "product" ? { ...product } : null,
    path: [data.productDomain, data.categoryA, data.categoryB, data.levelFour, data.kind === "product" ? product.name : ""].filter(Boolean),
  };
}

function selectScope(data, event) {
  if (!canSelectScope(data)) return null;
  const focusTarget = canvasNodeAction(data.id) || event?.currentTarget || null;
  const scope = requirementScopeFromNode(data);
  emit("select-scope", scope, { currentTarget: focusTarget });
  return scope;
}

function selectNode(data, event) {
  if (canSelectScope(data)) return selectScope(data, event);
  if (!canSelectMaintenanceNode(data)) return null;
  const focusTarget = event?.currentTarget || canvasNodeAction(data.id) || null;
  emit("select-node", { node: data, trigger: focusTarget });
  return null;
}

function closeNodeContextMenu({ restoreFocus = false } = {}) {
  const trigger = contextMenuTrigger;
  contextMenuTrigger = null;
  contextMenu.value = { open: false, x: 0, y: 0, node: null, actions: [] };
  if (restoreFocus && trigger?.isConnected) nextTick(() => trigger.focus?.());
}

async function positionNodeContextMenu() {
  await nextTick();
  const menu = contextMenuRef.value;
  if (!menu || !contextMenu.value.open) return;
  const rect = menu.getBoundingClientRect();
  const maxX = Math.max(CONTEXT_MENU_MARGIN, window.innerWidth - rect.width - CONTEXT_MENU_MARGIN);
  const maxY = Math.max(CONTEXT_MENU_MARGIN, window.innerHeight - rect.height - CONTEXT_MENU_MARGIN);
  const x = Math.min(maxX, Math.max(CONTEXT_MENU_MARGIN, contextMenu.value.x));
  const y = Math.min(maxY, Math.max(CONTEXT_MENU_MARGIN, contextMenu.value.y));
  if (x !== contextMenu.value.x || y !== contextMenu.value.y) {
    contextMenu.value = { ...contextMenu.value, x, y };
    await nextTick();
  }
  contextMenuRef.value?.querySelector?.('[role="menuitem"]')?.focus?.();
}

function openNodeContextMenu(data, event) {
  const contextActions = contextActionsForNode(data);
  if (!contextActions.length) return;
  event.preventDefault();
  event.stopPropagation();

  const card = event.currentTarget;
  const closestTrigger = event.target?.closest?.("button, [tabindex]");
  const trigger = closestTrigger && card.contains(closestTrigger)
    ? closestTrigger
    : canvasNodeAction(data.id) || card;
  const rect = trigger?.getBoundingClientRect?.();
  const keyboardRequest = !Number.isFinite(event.clientX)
    || !Number.isFinite(event.clientY)
    || (event.detail === 0 && event.clientX === 0 && event.clientY === 0);
  const x = keyboardRequest && rect ? rect.left + Math.min(rect.width, 28) : event.clientX;
  const y = keyboardRequest && rect ? rect.top + Math.min(rect.height, 28) : event.clientY;

  closeNodeContextMenu();
  contextMenuTrigger = trigger;
  const scope = canSelectScope(data) ? requirementScopeFromNode(data) : null;
  emit("context-select", { node: data, scope, trigger });
  if (scope) selectScope(data, { currentTarget: trigger });
  contextMenu.value = {
    open: true,
    x: Number.isFinite(x) ? x : CONTEXT_MENU_MARGIN,
    y: Number.isFinite(y) ? y : CONTEXT_MENU_MARGIN,
    node: data,
    actions: contextActions,
  };
  void positionNodeContextMenu();
}

function handleNodeContextMenuShortcut(data, event) {
  if (event.key !== "ContextMenu" && !(event.shiftKey && event.key === "F10")) return;
  openNodeContextMenu(data, event);
}

function runNodeContextAction(action) {
  const node = contextMenu.value.node;
  const trigger = contextMenuTrigger;
  const scope = node && canSelectScope(node) ? requirementScopeFromNode(node) : null;
  closeNodeContextMenu();
  if (action.id === "add-product-comment" && node) {
    openProductComments(node, { trigger, focusComposer: true });
    return;
  }
  emit("context-action", { actionId: action.id, action, node, scope, trigger });
}

function handleProductNodeKeydown(data, event) {
  handleNodeOrderKeydown(data, event);
  if (event.defaultPrevented) return;
  handleNodeContextMenuShortcut(data, event);
  if (
    event.key !== "Tab"
    || event.shiftKey
    || data.selected !== true
    || event.target?.closest?.("[data-product-comment-node-id]")
  ) return;
  event.preventDefault();
  event.stopPropagation();
  openProductComments(data, { trigger: event.target, focusComposer: true });
}

function handleNodeContextMenuKeydown(event) {
  if (!contextMenu.value.open) return;
  if (event.key === "Escape") {
    event.preventDefault();
    closeNodeContextMenu({ restoreFocus: true });
    return;
  }
  if (event.key === "Tab") {
    closeNodeContextMenu();
    return;
  }
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
  const items = [...event.currentTarget.querySelectorAll('[role="menuitem"]')];
  if (!items.length) return;
  event.preventDefault();
  const currentIndex = items.indexOf(document.activeElement);
  let nextIndex = currentIndex;
  if (event.key === "Home") nextIndex = 0;
  else if (event.key === "End") nextIndex = items.length - 1;
  else if (event.key === "ArrowDown") nextIndex = currentIndex < 0 ? 0 : (currentIndex + 1) % items.length;
  else nextIndex = currentIndex < 0 ? items.length - 1 : (currentIndex - 1 + items.length) % items.length;
  items[nextIndex]?.focus?.();
}

function handleOutsideNodeContextMenu(event) {
  if (!contextMenu.value.open || contextMenuRef.value?.contains(event.target)) return;
  closeNodeContextMenu();
}

function openRequirement(item, event) {
  const nodeId = requirementMindMapNodeId(item);
  const focusTarget = canvasNodeAction(nodeId) || event?.currentTarget || null;
  emit("open-requirement", item, { currentTarget: focusTarget });
}

function handleKeydown(event) {
  if (event.target !== shell.value) return;
  const keyActions = {
    ArrowLeft: () => panCanvas(KEYBOARD_PAN_STEP, 0),
    ArrowRight: () => panCanvas(-KEYBOARD_PAN_STEP, 0),
    ArrowUp: () => panCanvas(0, KEYBOARD_PAN_STEP),
    ArrowDown: () => panCanvas(0, -KEYBOARD_PAN_STEP),
    "+": () => zoomCanvas(1.2),
    "=": () => zoomCanvas(1.2),
    "-": () => zoomCanvas(1 / 1.2),
    "0": () => fitView(),
  };
  const action = keyActions[event.key];
  if (!action) return;
  event.preventDefault();
  action();
}

watch(
  () => layout.value.nodes.map(
    (node) => `${node.id}:${node.position.x}:${node.position.y}:${node.style.width}:${node.style.height}`,
  ).join("|"),
  () => restorePendingAnchor(),
  { flush: "post" },
);

watch(() => props.filterSignature, () => {
  closeNodeContextMenu();
  if (props.preserveCatalog) pendingAnchor = null;
  if (!props.preserveCatalog) scheduleFit();
});
watch(() => props.navigationSignature, () => {
  if (props.preserveCatalog) {
    closeNodeContextMenu();
    scheduleFit();
  }
});
watch(
  () => props.sourceTree
    ? `${props.sourceTree.id}:${props.sourceTree.children?.map((node) => node.id).sort().join("|")}`
    : props.tree.map((domain) => domain.key).join("|"),
  () => {
    closeNodeContextMenu();
    scheduleFit();
  },
);
watch(visibleProductNodeIds, (ids) => {
  if (commentPopover.value.open && !ids.includes(commentPopover.value.target?.nodeId)) {
    closeProductComments({ restoreFocus: false });
  }
}, { flush: "post" });
watch(showComments, (visible) => {
  if (!visible) closeProductComments({ restoreFocus: false });
});
watch(() => props.draftIdentity, (identity, previousIdentity) => {
  if (identity !== previousIdentity) closeProductComments({ restoreFocus: false });
});
watch(() => props.active, (active) => {
  if (!active) {
    preservedViewport = initialized ? { ...currentViewport.value } : null;
    pendingAnchor = null;
    viewportReady.value = false;
    cancelScheduledFit();
    if (flowApi.value && preservedViewport) {
      void runAutomaticViewportChange(() => flowApi.value.setViewport(preservedViewport, { duration: 0 }));
    }
    clearNodeDrag();
    closeNodeContextMenu();
    closeProductComments({ restoreFocus: false });
    return;
  }
  void restoreActiveViewport();
});
watch(() => props.initialLayoutReady, (ready) => {
  if (ready && !initialized && props.active) void restoreActiveViewport();
});
watch(canReorderDisplayedCatalog, (enabled) => {
  if (!enabled) clearNodeDrag();
});
watch(
  () => [props.loading, props.error, props.canCreateRequirements, props.canManageCatalog, props.treeActive],
  () => closeNodeContextMenu(),
);

onMounted(() => {
  window.addEventListener("wheel", handleGlobalCtrlWheel, { capture: true, passive: false });
  window.addEventListener("pointerdown", handleOutsideNodeContextMenu, true);
  window.addEventListener("scroll", closeNodeContextMenu, true);
  window.addEventListener("resize", closeNodeContextMenu);
  window.addEventListener("blur", closeNodeContextMenu);
  nextTick(() => shell.value?.focus({ preventScroll: true }));
});
onBeforeUnmount(() => {
  if (initialized) emit("viewport-change", { ...currentViewport.value });
  clearNodeDrag();
  closeProductComments({ restoreFocus: false });
  window.removeEventListener("wheel", handleGlobalCtrlWheel, true);
  window.removeEventListener("pointerdown", handleOutsideNodeContextMenu, true);
  window.removeEventListener("scroll", closeNodeContextMenu, true);
  window.removeEventListener("resize", closeNodeContextMenu);
  window.removeEventListener("blur", closeNodeContextMenu);
  cancelScheduledFit();
  if (productHeightFrame !== null) window.cancelAnimationFrame(productHeightFrame);
  if (requirementSizeFrame !== null) window.cancelAnimationFrame(requirementSizeFrame);
});

defineExpose({ fitView, resetView, revealRequirement, focusRequirement });
</script>

<template>
  <section
    ref="shell"
    class="requirement-mind-map-canvas"
    :style="gridStyle"
    tabindex="0"
    aria-label="硬件需求产品思维导图画板。拖动空白区域可平移画板，滚轮上下平移，Shift 加滚轮左右平移，Control 加滚轮缩放；也可使用方向键平移、加减号缩放、数字 0 适应全部。"
    @keydown="handleKeydown"
  >
    <VueFlow
      id="requirement-product-mind-map"
      class="requirement-mind-map-flow"
      :class="{ 'is-viewport-ready': viewportReady }"
      :aria-busy="!viewportReady && Boolean(layout.nodes.length)"
      :nodes="layout.nodes"
      :edges="layout.edges"
      :only-render-visible-elements="layout.virtualized"
      :min-zoom="MIN_ZOOM"
      :max-zoom="MAX_ZOOM"
      :nodes-draggable="false"
      :nodes-connectable="false"
      :edges-updatable="false"
      :elements-selectable="false"
      :select-nodes-on-drag="false"
      :pan-on-drag="true"
      :pan-on-scroll="true"
      pan-on-scroll-mode="free"
      :zoom-on-scroll="false"
      zoom-activation-key-code="Control"
      :zoom-on-pinch="true"
      :zoom-on-double-click="false"
      :prevent-scrolling="true"
      @init="handleInit"
      @nodes-initialized="handleNodesInitialized"
      @viewport-change-start="handleViewportChangeStart"
      @viewport-change="handleViewportChange"
      @viewport-change-end="handleViewportChangeEnd"
    >
      <template #node-catalog-root="{ data }">
        <article
          class="requirement-map-node requirement-map-root"
          :data-requirement-map-node-id="data.id"
          :tabindex="contextActionsForNode(data).length ? 0 : undefined"
          @contextmenu="openNodeContextMenu(data, $event)"
          @keydown="handleNodeContextMenuShortcut(data, $event)"
        >
          <Handle id="right" type="source" :position="Position.Right" :connectable="false" />
          <strong>{{ data.title }}</strong>
          <span class="requirement-map-root-product-count">{{ data.productCount }} 个产品</span>
          <div
            v-if="catalogUpdatedAt || catalogRefreshError"
            class="requirement-map-root-catalog-status nodrag nopan nowheel"
            :class="{ 'is-error': catalogRefreshError }"
            :role="catalogRefreshError ? 'alert' : 'status'"
          >
            <p v-if="catalogUpdatedAt">产品目录更新于 {{ catalogUpdatedAt }}</p>
            <p v-if="catalogRefreshError" class="requirement-map-root-catalog-error">最近一次目录刷新失败：{{ catalogRefreshError }}。当前继续使用上次成功快照。</p>
          </div>
        </article>
      </template>

      <template #node-catalog-directory="{ data }">
        <article
          class="requirement-map-node requirement-map-directory"
          :class="{ 'is-path': data.onActivePath, 'is-selected': data.selected, 'is-historical': data.isHistorical, 'is-sortable': canDragNode(data), 'is-dragging': draggedNodeId === Number(data.rawNodeId), 'is-drop-before': nodeDropTarget?.id === Number(data.rawNodeId) && nodeDropTarget.placement === 'before', 'is-drop-after': nodeDropTarget?.id === Number(data.rawNodeId) && nodeDropTarget.placement === 'after', 'is-drop-inside': nodeDropTarget?.id === Number(data.rawNodeId) && nodeDropTarget.placement === 'inside', nopan: canDragNode(data) }"
          :data-requirement-map-node-id="data.id"
          :draggable="canDragNode(data)"
          :tabindex="!canSelectNode(data) && contextActionsForNode(data).length ? 0 : undefined"
          @contextmenu="openNodeContextMenu(data, $event)"
          @keydown="handleNodeContextMenuShortcut(data, $event)"
          @dragstart.stop="startNodeDrag(data, $event)"
          @dragover="dragNodeOver(data, $event)"
          @dragleave="leaveNode(data, $event)"
          @drop.stop="dropNode(data, $event)"
          @dragend="endNodeDrag"
          @click.capture="suppressClickAfterNodeDrag"
        >
          <Handle id="left" type="target" :position="Position.Left" :connectable="false" />
          <Handle id="right" type="source" :position="Position.Right" :connectable="false" />
          <button
            v-if="canSelectNode(data)"
            type="button"
            class="requirement-map-directory-action nodrag nopan"
            :data-node-order-id="canReorderNode(data) ? Number(data.rawNodeId) : undefined"
            :aria-keyshortcuts="canReorderNode(data) ? 'ArrowUp ArrowDown' : undefined"
            :aria-pressed="data.selected"
            :aria-label="nodeSelectionAriaLabel(data)"
            @click="selectNode(data, $event)"
            @keydown="handleNodeOrderKeydown(data, $event)"
          >
            <span class="requirement-map-directory-head"><span class="requirement-map-directory-level">{{ data.levelLabel || nodeKindLabel(data.kind) }}</span><span class="requirement-map-directory-product-count">{{ data.productCount }} 个产品</span></span>
            <strong>{{ data.title }}</strong>
            <RequirementMindMapStats
              :proposal-count="data.proposalCount"
              :requirement-count="data.requirementCount"
              :software-requirement-count="data.softwareRequirementCount"
              :requirement-count-loading="softwareRequirementCountLoading"
              :requirement-count-error="softwareRequirementCountError"
              :requirement-label="data.requirementLabel"
              :comment-count="catalogCommentCount(data)"
              :comment-loading="commentCountsLoading"
              :comment-error="commentCountsError"
              :show-proposals="showProposals"
              :show-requirements="showRequirements"
              :show-comments="showComments"
            />
          </button>
          <div v-else class="requirement-map-directory-action requirement-map-directory-action--static">
            <span class="requirement-map-directory-head"><span class="requirement-map-directory-level">{{ data.levelLabel || nodeKindLabel(data.kind) }}</span><span class="requirement-map-directory-product-count">{{ data.productCount }} 个产品</span></span>
            <strong>{{ data.title }}</strong>
            <RequirementMindMapStats
              :proposal-count="data.proposalCount"
              :requirement-count="data.requirementCount"
              :software-requirement-count="data.softwareRequirementCount"
              :requirement-count-loading="softwareRequirementCountLoading"
              :requirement-count-error="softwareRequirementCountError"
              :requirement-label="data.requirementLabel"
              :comment-count="catalogCommentCount(data)"
              :comment-loading="commentCountsLoading"
              :comment-error="commentCountsError"
              :show-proposals="showProposals"
              :show-requirements="showRequirements"
              :show-comments="showComments"
            />
          </div>
          <button
            type="button"
            class="requirement-map-node-toggle requirement-map-directory-toggle nodrag nopan"
            :class="{ active: data.expanded }"
            :disabled="!data.expandable"
            :aria-expanded="data.expandable ? data.expanded : false"
            :aria-label="directoryToggleLabel(data)"
            @click="toggleNode(data.id)"
          >
            <ChevronRight :size="14" class="requirement-map-toggle-icon" :class="{ 'is-expanded': data.expanded }" aria-hidden="true" />
          </button>
        </article>
      </template>

      <template #node-catalog-product="{ data }">
        <article
          class="requirement-map-node requirement-map-product"
          :class="{ 'is-path': data.onActivePath, 'is-selected': data.selected, 'is-historical': data.product.isHistorical, 'is-sortable': canDragNode(data), 'is-dragging': draggedNodeId === Number(data.rawNodeId), 'is-drop-before': nodeDropTarget?.id === Number(data.rawNodeId) && nodeDropTarget.placement === 'before', 'is-drop-after': nodeDropTarget?.id === Number(data.rawNodeId) && nodeDropTarget.placement === 'after', 'is-drop-inside': nodeDropTarget?.id === Number(data.rawNodeId) && nodeDropTarget.placement === 'inside', nopan: canDragNode(data) }"
          :data-requirement-map-node-id="data.id"
          :tabindex="!canSelectNode(data) && contextActionsForNode(data).length ? 0 : undefined"
          @contextmenu="openNodeContextMenu(data, $event)"
          @keydown="handleProductNodeKeydown(data, $event)"
          @dragover="dragNodeOver(data, $event)"
          @dragleave="leaveNode(data, $event)"
          @drop.stop="dropNode(data, $event)"
          @click.capture="suppressClickAfterNodeDrag"
        >
          <Handle id="left" type="target" :position="Position.Left" :connectable="false" />
          <Handle id="right" type="source" :position="Position.Right" :connectable="false" />
          <button
            v-if="showComments && (productCommentCount(data) > 0 || productCommentCountError(data))"
            type="button"
            class="requirement-map-comment-badge nodrag nopan nowheel"
            :class="{ 'is-error': productCommentCountError(data) }"
            :data-product-comment-node-id="data.id"
            :aria-label="productCommentBadgeLabel(data)"
            :title="productCommentCountError(data) ? '留言数量读取失败，点击重试' : `${productCommentCount(data)} 条留言`"
            @click.stop="openProductComments(data, { trigger: $event.currentTarget })"
          >
            <MessageCircle :size="11" aria-hidden="true" />
            <span>{{ productCommentCountError(data) ? "!" : productCommentBadgeText(productCommentCount(data)) }}</span>
          </button>
          <button
            v-if="canSelectNode(data)"
            type="button"
            class="requirement-map-product-main nodrag nopan"
            :draggable="canDragNode(data)"
            :data-node-order-id="canReorderNode(data) ? Number(data.rawNodeId) : undefined"
            :aria-keyshortcuts="canReorderNode(data) ? 'ArrowUp ArrowDown' : undefined"
            :aria-pressed="data.selected"
            :aria-label="nodeSelectionAriaLabel(data)"
            :title="canSelectScope(data) ? `选择${data.product.name}` : `选择维护${data.product.name}`"
            @click="selectNode(data, $event)"
            @dragstart.stop="startNodeDrag(data, $event)"
            @dragend="endNodeDrag"
          >
            <ProductCatalogCardSummary
              :product="data.product"
              show-status
              @content-size-change="handleProductContentSizeChange(data.id, $event)"
            />
          </button>
          <div
            v-else
            class="requirement-map-product-main requirement-map-product-main--static"
            role="group"
            :aria-label="productNodeSummaryLabel(data)"
            :title="productNodeSummaryLabel(data)"
          >
            <ProductCatalogCardSummary
              :product="data.product"
              show-status
              @content-size-change="handleProductContentSizeChange(data.id, $event)"
            />
          </div>
          <span
            v-if="showProposals || showRequirements"
            class="requirement-map-product-state"
            :class="{ 'is-compact-count': productRequirementCountIsCompact(data) }"
            role="group"
            :aria-label="productRequirementSummary(data)"
            :title="productRequirementSummary(data)"
          >
            <b v-if="showProposals" class="requirement-map-count requirement-map-count--proposal" :class="{ 'is-zero': Number(data.proposalCount || 0) === 0 }"><span class="requirement-map-count-value">{{ data.proposalCount || 0 }}</span></b>
            <i v-if="showProposals && showRequirements" class="requirement-map-count-separator" aria-hidden="true">-</i>
            <b v-if="showRequirements" class="requirement-map-count requirement-map-count--requirement" :class="{ 'is-zero': displayedHardwareRequirementCount(data.requirementCount, data.softwareRequirementCount) === 0 }"><span class="requirement-map-count-value">{{ displayedHardwareRequirementCount(data.requirementCount, data.softwareRequirementCount) }}</span></b>
          </span>
          <button
            type="button"
            class="requirement-map-node-toggle requirement-map-product-toggle nodrag nopan"
            :class="{ active: data.expanded }"
            :disabled="!data.expandable"
            :aria-expanded="data.expandable ? data.expanded : false"
            :aria-label="`${data.expanded ? '收起' : '展开'}${data.product.name}的${productRequirementSummary(data)}`"
            :title="productToggleTitle(data)"
            @click="toggleNode(data.id)"
          >
            <ChevronRight :size="14" class="requirement-map-toggle-icon" :class="{ 'is-expanded': data.expanded }" aria-hidden="true" />
          </button>
        </article>
      </template>

      <template #node-catalog-requirement="{ data }">
        <article
          class="requirement-map-node requirement-map-requirement"
          :class="[
            `priority-${String(data.item.priority || '').toLowerCase()}`,
            {
              'is-path': data.onActivePath,
              'is-batch-selected': selectedRequirementIdSet.has(Number(data.item.id)),
            },
          ]"
          :data-requirement-map-node-id="data.id"
        >
          <Handle id="left" type="target" :position="Position.Left" :connectable="false" />
          <RequirementMindMapRequirementCard
            :record-kind="data.item.recordKind || 'hardware'"
            :requirement-type="requirementType(data.item)"
            :priority="data.item.priority || '未定级'"
            :title="data.item.title || '未命名硬件需求'"
            :stage="requirementStage(data.item)"
            :target-month="formatDevelopmentPeriod(data.item.targetMonth)"
            :creator="requirementCreator(data.item)"
            :owner="requirementOwner(data.item)"
            :aria-label="requirementCardAriaLabel(data.item)"
            :batch-mode="batchMode && !data.item.isReadOnlySoftwareRequirement"
            :selected="selectedRequirementIdSet.has(Number(data.item.id))"
            :selection-disabled="disabledRequirementIdSet.has(Number(data.item.id))"
            @open="openRequirement(data.item, $event)"
            @toggle-select="emit('toggle-requirement-selection', data.item, $event)"
            @content-size-change="handleRequirementContentSizeChange(data.id, $event)"
          />
        </article>
      </template>
    </VueFlow>

    <span v-if="!viewportReady && layout.nodes.length" class="sr-only" role="status">正在定位硬件需求思维导图</span>

    <div class="requirement-map-controls nodrag nopan nowheel" aria-label="硬件需求思维导图画板控制">
      <button type="button" title="缩小" aria-label="缩小硬件需求画板" @click="zoomCanvas(1 / 1.2)"><ZoomOut :size="16" /></button>
      <output :value="Math.round(currentViewport.zoom * 100)" aria-label="当前缩放比例">{{ Math.round(currentViewport.zoom * 100) }}%</output>
      <button type="button" title="放大" aria-label="放大硬件需求画板" @click="zoomCanvas(1.2)"><ZoomIn :size="16" /></button>
      <i aria-hidden="true"></i>
      <button type="button" title="适应全部" aria-label="适应全部硬件需求节点" @click="fitView"><Maximize2 :size="16" /></button>
      <button type="button" title="恢复产品域总览" aria-label="恢复产品域总览" @click="resetView"><RotateCcw :size="16" /></button>
    </div>

    <div v-if="error && hasCanvasContent" class="requirement-map-api-state nodrag nopan nowheel" role="alert">
      <span>{{ sourceLabel }}加载失败：{{ error }}</span>
      <button type="button" :disabled="loading" @click="emit('retry')">{{ loading ? "重试中" : "重试" }}</button>
    </div>
    <div v-else-if="loading && hasCanvasContent" class="requirement-map-loading-badge nodrag nopan nowheel" role="status">正在更新{{ sourceLabel }}...</div>

    <div v-if="!hasCanvasContent" class="requirement-map-empty nodrag nopan nowheel" :class="{ 'is-error': error }">
      <Package :size="26" aria-hidden="true" />
      <strong>{{ emptyMessage }}</strong>
      <button v-if="error" type="button" :disabled="loading" @click="emit('retry')">{{ loading ? "重试中" : "重试" }}</button>
    </div>

    <Teleport to="body">
      <DevManagementLayerTransition kind="popover">
        <div
          v-if="contextMenu.open && contextMenu.actions.length"
          ref="contextMenuRef"
          class="requirement-map-context-menu product-catalog-context-menu"
          role="menu"
          :aria-label="`${contextMenu.node?.title || contextMenu.node?.product?.name || '产品节点'}快捷操作`"
          :style="{ left: `${contextMenu.x}px`, top: `${contextMenu.y}px` }"
          data-requirement-map-context-menu
          @pointerdown.stop
          @contextmenu.prevent
          @keydown="handleNodeContextMenuKeydown"
        >
          <button
            v-for="action in contextMenu.actions"
            :key="action.id"
            type="button"
            role="menuitem"
            tabindex="-1"
            :class="{
              'is-section-start': action.id === 'create-requirement' && contextMenu.actions.length > 1,
              'is-danger-action': action.id === 'delete-node',
            }"
            :data-requirement-map-context-action="action.id"
            @click="runNodeContextAction(action)"
          >
            <component :is="contextActionIcon(action)" :size="15" aria-hidden="true" />
            <span>{{ action.label }}</span>
          </button>
        </div>
      </DevManagementLayerTransition>
    </Teleport>

    <ProductCommentPopover
      :open="commentPopover.open"
      :target="commentPopover.target"
      :anchor-element="commentPopover.anchor"
      :card-element="commentPopover.card"
      :focus-composer="commentPopover.focusComposer"
      :comment-count="commentPopover.target ? commentCounts.countFor(commentPopover.target.productSource, commentPopover.target.productId) : 0"
      :comment-revision="commentPopover.target ? commentCounts.revisionFor(commentPopover.target.productSource, commentPopover.target.productId) : ''"
      :draft-identity="draftIdentity"
      :search-query="commentSearch"
      :content-filter-enabled="Boolean(contentMode)"
      @close="closeProductComments"
      @state-change="handleProductCommentStateChange"
    />

  </section>
</template>

<style scoped>
.requirement-mind-map-canvas {
  position: relative;
  width: 100%;
  min-width: 0;
  min-height: 320px;
  flex: 1 1 auto;
  overflow: hidden;
  outline: 0;
  background-color: var(--pd-canvas-surface-color);
  background-image: var(--pd-canvas-grid-image);
  background-position: var(--requirement-grid-x) var(--requirement-grid-y);
  background-size: var(--requirement-grid-size) var(--requirement-grid-size);
  color: #1f2937;
  font-family: "Helvetica Neue", Arial, sans-serif;
}
.requirement-mind-map-flow { width: 100%; height: 100%; background: transparent; }
.requirement-mind-map-flow:not(.is-viewport-ready) { opacity: 0; pointer-events: none; }
.requirement-mind-map-flow :deep(.vue-flow__pane) { cursor: grab; }
.requirement-mind-map-flow :deep(.vue-flow__pane.dragging) { cursor: grabbing; }
.requirement-mind-map-flow :deep(.vue-flow__node) { border: 0; background: transparent; padding: 0; box-shadow: none; }
.requirement-mind-map-flow :deep(.vue-flow__handle) { width: 6px; height: 6px; border: 0; opacity: 0; pointer-events: none; }
.requirement-mind-map-flow :deep(.vue-flow__edge-path) { transition: stroke .12s ease; }
.requirement-map-node { width: 100%; height: 100%; box-sizing: border-box; border: 1px solid #cfd4dc; border-radius: 4px; background: #fff; color: #253044; font: inherit; text-align: left; transition: border-color .12s ease, box-shadow .12s ease; }
.requirement-map-node.is-path { border-color: #8297c5; }
.requirement-map-node.is-selected { border-color: #002fa7; box-shadow: 0 0 0 2px rgb(0 47 167 / 16%); }
.requirement-map-node[tabindex]:focus-visible { outline: 2px solid #002fa7; outline-offset: 2px; }
.requirement-map-root { position: relative; display: flex; overflow: visible; flex-direction: column; justify-content: center; border-color: #002fa7; background: #002fa7; padding: 7px 14px; color: #fff; }
.requirement-map-root > strong { font-size: 15px; font-weight: 800; line-height: 19px; }
.requirement-map-root-product-count { margin-top: 3px; color: rgb(255 255 255 / 78%); font-size: 10px; font-variant-numeric: tabular-nums; font-weight: 600; line-height: 14px; }
.requirement-map-root-catalog-status { position: absolute; top: calc(100% + 6px); left: 0; display: flex; width: 100%; flex-direction: column; gap: 2px; color: #718096; font-size: 9px; line-height: 13px; pointer-events: none; }
.requirement-map-root-catalog-status p { margin: 0; overflow-wrap: anywhere; }
.requirement-map-root-catalog-error { color: #8f2632; font-weight: 700; }
.requirement-map-count { color: #c7255d; font-weight: 800; }
.requirement-map-count--proposal { color: #15803d; }
.requirement-map-count.is-zero { color: #202938; }
.requirement-map-count > .requirement-map-count-value { color: inherit; font-size: 1em; font-variant-numeric: tabular-nums; line-height: 1; }
.requirement-map-count-separator { color: #718096; font-size: .9em; font-style: normal; font-weight: 700; line-height: 1; }
.requirement-map-directory { position: relative; display: grid; grid-template-columns: minmax(0, 1fr) 42px; overflow: hidden; }
.requirement-map-directory.is-historical { border-style: dashed; }
.requirement-map-directory:hover { border-color: #8498c9; }
.requirement-map-directory.is-sortable, .requirement-map-directory.is-sortable .requirement-map-directory-action, .requirement-map-directory.is-sortable .requirement-map-directory-toggle,
.requirement-map-product.is-sortable .requirement-map-product-main { cursor: grab; }
.requirement-map-directory.is-dragging, .requirement-map-product.is-dragging { opacity: .55; cursor: grabbing; }
.requirement-map-directory.is-drop-before::after, .requirement-map-directory.is-drop-after::after,
.requirement-map-product.is-drop-before::after, .requirement-map-product.is-drop-after::after { position: absolute; z-index: 4; inset: 0; content: ""; pointer-events: none; }
.requirement-map-directory.is-drop-before::after, .requirement-map-product.is-drop-before::after { border-top: 3px solid #246bfe; }
.requirement-map-directory.is-drop-after::after, .requirement-map-product.is-drop-after::after { border-bottom: 3px solid #246bfe; }
.requirement-map-directory.is-drop-inside::after { content: "移入此目录"; display: flex; align-items: center; justify-content: center; border: 2px dashed #2563eb; background: rgb(239 246 255 / 92%); color: #1d4ed8; font-size: 12px; font-weight: 800; }
.requirement-map-directory-action { position: relative; display: flex; width: 100%; height: 100%; min-width: 0; grid-column: 1; flex-direction: column; justify-content: center; border: 0; background: #fff; padding: 6px 10px 6px 12px; color: inherit; text-align: left; cursor: pointer; }
.requirement-map-directory-action:hover { background: #f7f9ff; }
.requirement-map-directory-action--static { cursor: default; opacity: .72; }
.requirement-map-directory-action--static:hover { background: #fff; }
.requirement-map-directory-action:focus-visible, .requirement-map-product button:focus-visible, .requirement-map-requirement-action:focus-visible { outline: 2px solid #002fa7; outline-offset: -2px; }
.requirement-map-directory-head { display: flex; min-width: 0; align-items: baseline; justify-content: space-between; gap: 4px; }
.requirement-map-directory-level { color: #697587; font-size: 9px; font-weight: 700; line-height: 12px; }
.requirement-map-directory-product-count { flex: 0 0 auto; color: #718096; font-size: 9px; font-weight: 600; font-variant-numeric: tabular-nums; line-height: 12px; white-space: nowrap; }
.requirement-map-directory strong { overflow: hidden; margin-top: 2px; color: #202b3b; font-size: 13px; font-weight: 780; line-height: 17px; text-overflow: ellipsis; white-space: nowrap; }
.requirement-map-product { position: relative; display: grid; grid-template-columns: minmax(0, 1fr) 42px; grid-template-rows: 18px minmax(42px, 1fr); overflow: visible; }
.requirement-map-product.is-historical { border-style: dashed; }
.requirement-map-product-main { display: flex; min-width: 0; grid-column: 1; grid-row: 1 / -1; flex-direction: column; align-items: stretch; justify-content: center; border: 0; background: transparent; padding: 6px 7px 6px 9px; color: inherit; text-align: left; cursor: pointer; }
.requirement-map-product-main:hover { background: #f7f9ff; }
.requirement-map-product-main:focus-visible { position: relative; z-index: 1; outline: 2px solid #002fa7; outline-offset: -2px; }
.requirement-map-product-main--static { cursor: default; }
.requirement-map-product-main--static:hover { background: transparent; }
.requirement-map-comment-badge { position: absolute; z-index: 5; top: -9px; left: -9px; display: inline-flex; min-width: 25px; height: 22px; align-items: center; justify-content: center; gap: 2px; border: 1px solid transparent; border-radius: 8px; background: var(--pd-comment-accent-surface-color); padding: 0 5px; color: var(--pd-comment-accent-color); font-size: 9px; font-variant-numeric: tabular-nums; font-weight: 800; line-height: 1; box-shadow: 0 2px 6px rgb(15 23 42 / 12%); cursor: pointer; }
.requirement-map-comment-badge:hover, .requirement-map-comment-badge:focus-visible { border-color: transparent; background: var(--pd-comment-accent-surface-color); color: var(--pd-comment-accent-color); outline: 2px solid color-mix(in srgb, var(--pd-comment-accent-color) 30%, transparent); outline-offset: 1px; }
.requirement-map-comment-badge.is-error { border-color: #a22937; background: #a22937; color: #fff; }
.requirement-map-comment-badge.is-error:hover, .requirement-map-comment-badge.is-error:focus-visible { border-color: #7f1d1d; background: #8f2431; color: #fff; outline-color: rgb(162 41 55 / 22%); }
.requirement-map-product-state { display: flex; min-width: 0; grid-column: 2; grid-row: 1; align-items: center; justify-content: center; gap: 1px; overflow: hidden; border-bottom: 1px solid #e3e6eb; border-left: 1px solid #e3e6eb; background: #fff; color: #718096; font-size: 10px; font-variant-numeric: tabular-nums; line-height: 14px; text-align: center; white-space: nowrap; }
.requirement-map-product-state.is-compact-count { gap: 0; }
.requirement-map-node-toggle { display: grid; width: 42px; min-width: 42px; height: 100%; grid-column: 2; place-items: center; border: 0; border-left: 1px solid #e3e6eb; background: #fff; color: #667386; cursor: pointer; }
.requirement-map-product-toggle { grid-row: 2; }
.requirement-map-node-toggle:hover:not(:disabled), .requirement-map-node-toggle.active { background: #eef2ff; color: #002fa7; }
.requirement-map-node-toggle:disabled { color: #aab2be; cursor: not-allowed; }
.requirement-map-node-toggle:focus-visible { position: relative; z-index: 3; outline: 2px solid #002fa7; outline-offset: -2px; }
.requirement-map-toggle-icon { transition: transform .12s ease; }
.requirement-map-toggle-icon.is-expanded { transform: rotate(90deg); }
.requirement-map-requirement { overflow: hidden; border-left: 4px solid #687386; }
.requirement-map-requirement:hover { border-color: #002fa7; }
.requirement-map-requirement.is-batch-selected { border-color: #2563eb; }
.requirement-map-requirement-action { display: flex; width: 100%; height: 100%; flex-direction: column; justify-content: flex-start; border: 0; background: #fff; padding: 7px 11px; color: inherit; text-align: left; cursor: pointer; }
.requirement-map-requirement-action:hover { background: #f7f9ff; }
.requirement-map-requirement.priority-p0 { border-left-color: #c7255d; }
.requirement-map-requirement.priority-p1 { border-left-color: #a95f0c; }
.requirement-map-requirement.priority-p2 { border-left-color: #002fa7; }
.requirement-map-requirement.priority-p3 { border-left-color: #687386; }
.requirement-map-controls { position: absolute; z-index: 8; top: 12px; right: 12px; display: flex; min-height: 38px; align-items: center; overflow: hidden; border: 1px solid #cfd4dc; border-radius: 4px; background: #fff; box-shadow: 0 5px 16px rgb(24 34 50 / 9%); }
.requirement-map-controls button { display: grid; width: 38px; height: 38px; place-items: center; border: 0; background: #fff; color: #465469; cursor: pointer; }
.requirement-map-controls button:hover { background: #f1f3f6; color: #002fa7; }
.requirement-map-controls button:focus-visible { position: relative; z-index: 1; outline: 2px solid #002fa7; outline-offset: -2px; }
.requirement-map-controls output { min-width: 45px; color: #455367; font-size: 10px; font-variant-numeric: tabular-nums; font-weight: 750; text-align: center; }
.requirement-map-controls > i { width: 1px; height: 22px; background: #dfe3e9; }
.requirement-map-api-state { position: absolute; z-index: 7; top: 62px; right: 12px; display: flex; max-width: min(520px, calc(100% - 24px)); align-items: center; gap: 9px; border: 1px solid #e9b8be; border-radius: 4px; background: #fff7f7; padding: 8px 9px 8px 11px; color: #8f2632; font-size: 10px; }
.requirement-map-api-state span { min-width: 0; overflow-wrap: anywhere; }
.requirement-map-api-state button, .requirement-map-empty button { min-height: 30px; border: 1px solid #b84956; border-radius: 4px; background: #fff; padding: 0 10px; color: #8f2632; cursor: pointer; }
.requirement-map-loading-badge { position: absolute; z-index: 7; top: 62px; right: 12px; border: 1px solid #d7dce4; border-radius: 4px; background: #fff; padding: 7px 10px; color: #667386; font-size: 10px; }
.requirement-map-empty { position: absolute; z-index: 6; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; background: color-mix(in srgb, var(--pd-canvas-surface-color) 88%, transparent); padding: 24px; color: var(--pd-canvas-muted-text-color); text-align: center; }
.requirement-map-empty strong { max-width: 460px; color: var(--pd-canvas-strong-text-color); font-size: 12px; line-height: 18px; }
.requirement-map-empty.is-error svg { color: var(--pd-canvas-error-text-color); }
.requirement-map-context-menu { z-index: 2400; }
.requirement-map-product-state:not(.is-compact-count) .requirement-map-count-value { font-size: 1.1em; }
</style>
