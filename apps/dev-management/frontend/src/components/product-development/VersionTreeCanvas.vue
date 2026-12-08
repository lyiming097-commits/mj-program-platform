<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  Archive,
  ArrowLeft,
  CalendarDays,
  CircleSlash2,
  GitBranch,
  GitFork,
  ListChecks,
  LocateFixed,
  Maximize2,
  Pencil,
  Plus,
  RotateCcw,
  Trash2,
  UserRound,
  X,
  ZoomIn,
  ZoomOut,
} from "@lucide/vue";
import { Handle, Position, VueFlow } from "@vue-flow/core";
import "@vue-flow/core/dist/style.css";
import "@vue-flow/core/dist/theme-default.css";

import DevManagementDetailDrawer from "@/components/DevManagementDetailDrawer.vue";
import ProductAttachmentLink from "@/components/product-development/ProductAttachmentLink.vue";
import VersionVerificationCard from "./VersionVerificationCard.vue";
import { canvasWheelViewport, canvasWheelZoomDelta } from "@/data/canvas-viewport";
import {
  BRANCH_ENTRY_HEIGHT,
  buildVersionTree,
  VERSION_NODE_HEIGHT,
  VERSION_NODE_WIDTH,
} from "./version-tree-layout";
import { shouldRevealVersionTreeAddition } from "./version-state";

const props = defineProps({
  active: { type: Boolean, default: true },
  productId: { type: [Number, String], default: null },
  productName: { type: String, default: "" },
  mainBranch: { type: Object, default: null },
  currentBranch: { type: Object, default: null },
  viewMode: {
    type: String,
    default: "main",
    validator: (value) => ["main", "branch"].includes(value),
  },
  branches: { type: Array, default: () => [] },
  versions: { type: Array, default: () => [] },
  attachmentLockedVersionIds: { type: Array, default: () => [] },
  readOnly: { type: Boolean, default: false },
  branchDeletionEnabled: { type: Boolean, default: false },
  branchDeletionBusy: { type: Boolean, default: false },
  attachmentLockedBranchIds: { type: Array, default: () => [] },
  workflow: { type: Object, default: () => ({}) },
  verificationBusy: { type: Boolean, default: false },
  verificationSuspended: { type: Boolean, default: false },
  verificationError: { type: Object, default: () => ({}) },
});

const emit = defineEmits([
  "add-version",
  "edit-version",
  "delete-version",
  "create-branch",
  "enter-branch",
  "return-main",
  "rename-branch",
  "deactivate-branch",
  "delete-branch",
  "reactivate-branch",
  "open-requirement",
  "verify-version",
  "detail-open",
]);

const VIEWPORT_STORAGE_KEY = "mj-dev-management.version-tree-viewports.v5";
const NODE_POSITION_STORAGE_KEY = "mj-dev-management.version-tree-node-positions.v5";
const MIN_ZOOM = 0.35;
const MAX_ZOOM = 1.5;
const shell = ref(null);
const flowApi = ref(null);
const currentZoom = ref(1);
const currentViewport = ref({ x: 0, y: 0, zoom: 1 });
const nodePositions = ref({});
const selectedData = ref(null);
const detailOpen = ref(false);
const viewportReady = ref(false);
let viewportFallbackTimer = null;
let initializedViewportKey = "";
let canvasInitialized = false;
let renderedNodeIds = new Set();
let renderedWorkspaceKey = "";
let viewportRevision = 0;

const tree = computed(() => buildVersionTree({
  mainBranch: props.mainBranch,
  currentBranch: props.currentBranch,
  viewMode: props.viewMode,
  branches: props.branches,
  versions: props.versions,
  nodePositions: nodePositions.value,
}));
const isBranchView = computed(() => props.viewMode === "branch" && Boolean(props.currentBranch));
const canvasBranch = computed(() => isBranchView.value ? props.currentBranch : props.mainBranch);
const canvasTitle = computed(() => canvasBranch.value?.name || "尚未创建主干");
const canvasSummary = computed(() => {
  const versionCount = tree.value.nodes.filter((node) => node.data.kind === "version").length;
  return isBranchView.value
    ? `${versionCount} 个分支迭代版本`
    : `${versionCount} 个主干版本 · ${tree.value.branchCount} 条分支`;
});
const selectedBranch = computed(() => [props.mainBranch, props.currentBranch, ...props.branches]
  .find((branch) => Number(branch?.id) === Number(selectedData.value?.branch?.id)) || selectedData.value?.branch || null);
const frozenSelection = computed(() => selectedData.value?.kind === "frozen-branch");
const selectedVersion = computed(() => {
  const record = selectedData.value?.version || (frozenSelection.value ? selectedData.value?.sourceVersion : null);
  return props.versions.find((version) => Number(version.id) === Number(record?.id)) || record || null;
});
const selectedVersionAttachmentLocked = computed(() => props.attachmentLockedVersionIds.some((id) => (
  Number(id) === Number(selectedVersion.value?.id)
)));
const selectedBranchInactive = computed(() => selectedBranch.value?.status === props.workflow.inactiveBranchStatus);
const canDeleteCanvasBranch = computed(() => props.branchDeletionEnabled && !props.readOnly && Boolean(canvasBranch.value) && !canvasBranch.value.isDefaultMain);
const canDeleteSelectedBranch = computed(() => props.branchDeletionEnabled && !props.readOnly && Boolean(selectedBranch.value) && !selectedBranch.value.isDefaultMain);
function branchActionName(branch) {
  return branch?.branchType === props.workflow.mainBranchType ? "主干" : "分支";
}
function branchActionId(branch, action) {
  return `version.${branch?.branchType === props.workflow.mainBranchType ? "main" : "branch"}.${action}`;
}
function branchAttachmentLocked(branch) {
  return props.attachmentLockedBranchIds.some(id => Number(id) === Number(branch?.id));
}
function branchDeletionTitle(branch) {
  return branchAttachmentLocked(branch) ? `附件上传完成后可删除${branchActionName(branch)}` : `删除当前${branchActionName(branch)}及全部内容`;
}
const linkedRequirements = computed(() => selectedVersion.value?.requirements || []);
const selectedActiveAttachments = computed(() => selectedVersion.value?.attachments || []);
const selectedExpiredAttachments = computed(() => selectedVersion.value?.expiredAttachments || []);
const selectedAttachmentSummary = computed(() => {
  const activeCount = selectedActiveAttachments.value.length;
  const expiredCount = selectedExpiredAttachments.value.length;
  const total = activeCount + expiredCount;
  return expiredCount ? `${total} 个 · ${expiredCount} 个已过期` : `${total} 个`;
});
const canManageSelectedBranch = computed(() => !props.readOnly && !selectedBranchInactive.value);
const canAddVersion = computed(() => (
  canManageSelectedBranch.value
  && selectedBranch.value?.branchType !== props.workflow.frozenBranchType
));
const gridStyle = computed(() => {
  const size = Math.max(8, 20 * currentViewport.value.zoom);
  return {
    "--pd-canvas-grid-size": `${size}px`,
    "--pd-canvas-grid-x": `${currentViewport.value.x % size}px`,
    "--pd-canvas-grid-y": `${currentViewport.value.y % size}px`,
  };
});
const storageKey = computed(() => [
  props.productId || "",
  props.mainBranch?.id || "",
  isBranchView.value ? "branch" : "main",
  isBranchView.value ? props.currentBranch?.id || "" : props.mainBranch?.id || "",
].join(":"));
const layoutSignature = computed(() => JSON.stringify({
  mainBranchId: Number(props.mainBranch?.id) || null,
  currentBranchId: Number(props.currentBranch?.id) || null,
  viewMode: props.viewMode,
  branches: [...props.branches].map((branch) => [
    Number(branch.id),
    Number(branch.parentBranchId) || null,
    Number(branch.baseVersionId) || null,
    branch.branchType || "",
    branch.createdAt || "",
  ]).sort((left, right) => left[0] - right[0]),
  versions: [...props.versions].map((version) => [
    Number(version.id),
    Number(version.branchId) || null,
    version.date || "",
    version.createdAt || "",
  ]).sort((left, right) => left[0] - right[0]),
}));

function displayDate(value) {
  return value ? String(value).slice(0, 10) : "未填写日期";
}

function loadStored(collectionKey, itemKey = storageKey.value) {
  if (typeof window === "undefined" || !itemKey) return null;
  try {
    const all = JSON.parse(window.localStorage.getItem(collectionKey) || "{}");
    return all[itemKey] || null;
  } catch {
    return null;
  }
}

function saveStored(collectionKey, value) {
  if (typeof window === "undefined" || !storageKey.value) return;
  try {
    const all = JSON.parse(window.localStorage.getItem(collectionKey) || "{}");
    all[storageKey.value] = value;
    window.localStorage.setItem(collectionKey, JSON.stringify(all));
  } catch {
    // Browser storage is optional; the version tree remains usable without it.
  }
}

function clearStored(collectionKey) {
  if (typeof window === "undefined" || !storageKey.value) return;
  try {
    const all = JSON.parse(window.localStorage.getItem(collectionKey) || "{}");
    delete all[storageKey.value];
    window.localStorage.setItem(collectionKey, JSON.stringify(all));
  } catch {
    // Browser storage is optional; the version tree remains usable without it.
  }
}

function loadNodePositions() {
  const saved = loadStored(NODE_POSITION_STORAGE_KEY);
  if (saved?.layoutSignature !== layoutSignature.value || !saved?.positions) return {};
  return Object.fromEntries(Object.entries(saved.positions).filter(([, position]) => (
    Number.isFinite(position?.x) && Number.isFinite(position?.y)
  )));
}

async function initializeViewport(itemKey = storageKey.value) {
  if (!flowApi.value || !itemKey) return;
  const revision = ++viewportRevision;
  const saved = loadStored(VIEWPORT_STORAGE_KEY, itemKey);
  try {
    if ([saved?.x, saved?.y, saved?.zoom].every(Number.isFinite)) {
      await flowApi.value.setViewport(saved, { duration: 0 });
    } else if (tree.value.nodes.length) {
      await flowApi.value.fitView({ padding: 0.16, minZoom: 0.35, maxZoom: 1, duration: 0 });
    } else {
      await flowApi.value.setViewport({ x: 0, y: 0, zoom: 1 }, { duration: 0 });
    }
  } catch {
    // A rapid workspace switch can dispose the current Vue Flow viewport mid-update.
  } finally {
    if (revision === viewportRevision && itemKey === storageKey.value) viewportReady.value = true;
  }
}

function initializeCurrentViewport() {
  if (!flowApi.value || initializedViewportKey === storageKey.value) return;
  initializedViewportKey = storageKey.value;
  void initializeViewport(initializedViewportKey);
}

function handleInit(instance) {
  flowApi.value = instance;
  canvasInitialized = true;
  renderedWorkspaceKey = storageKey.value;
  renderedNodeIds = new Set(tree.value.nodes.map((node) => node.id));
  flowApi.value.setNodes(tree.value.nodes);
  flowApi.value.setEdges(tree.value.edges);
  window.clearTimeout(viewportFallbackTimer);
  viewportFallbackTimer = window.setTimeout(initializeCurrentViewport, 180);
}

function handleNodeDragStop({ nodes = [], node = null } = {}) {
  const moved = nodes.length ? nodes : node ? [node] : [];
  if (!moved.length) return;
  const next = { ...nodePositions.value };
  moved.forEach((item) => {
    if (item?.id && Number.isFinite(item.position?.x) && Number.isFinite(item.position?.y)) {
      next[item.id] = { x: item.position.x, y: item.position.y };
    }
  });
  nodePositions.value = next;
  saveStored(NODE_POSITION_STORAGE_KEY, {
    layoutSignature: layoutSignature.value,
    positions: next,
  });
}

function handleViewportChange(viewport) {
  currentViewport.value = viewport;
  currentZoom.value = viewport.zoom;
}

function handleViewportChangeEnd(viewport) {
  handleViewportChange(viewport);
  saveStored(VIEWPORT_STORAGE_KEY, { x: viewport.x, y: viewport.y, zoom: viewport.zoom });
}

function handleGlobalCtrlWheel(event) {
  if (!props.active || !event.ctrlKey || !flowApi.value || !shell.value) return;
  const bounds = shell.value.getBoundingClientRect();
  if (!bounds.width || !bounds.height) return;
  const targetInsideCanvas = event.composedPath().includes(shell.value);
  const anchor = targetInsideCanvas
    ? { x: event.clientX - bounds.left, y: event.clientY - bounds.top }
    : { x: bounds.width / 2, y: bounds.height / 2 };
  const nextViewport = canvasWheelViewport(
    currentViewport.value,
    canvasWheelZoomDelta(event),
    anchor,
    { minZoom: MIN_ZOOM, maxZoom: MAX_ZOOM },
  );
  if (!nextViewport) return;

  event.preventDefault();
  event.stopPropagation();
  handleViewportChange(nextViewport);
  saveStored(VIEWPORT_STORAGE_KEY, nextViewport);
  void flowApi.value.setViewport(nextViewport, { duration: 0 });
}

function openNode(data) {
  if (props.verificationBusy || props.verificationSuspended) return;
  selectedData.value = data;
  detailOpen.value = true;
  const record = data.version || data.sourceVersion;
  if (record?.id) emit("detail-open", record.id);
}

function handleNodeClick({ node }) {
  if (node.data?.kind === "branch-entry") {
    enterBranch(node.data.branch);
    return;
  }
  openNode(node.data);
}

function enterBranch(branch) {
  if (
    !isBranchView.value
    && branch?.branchType === (props.workflow.iteratingBranchType || "iterating")
  ) emit("enter-branch", branch);
}

function closeDetails() {
  if (props.verificationBusy || props.verificationSuspended) return;
  detailOpen.value = false;
}

function finishCloseDetails() {
  if (!detailOpen.value) selectedData.value = null;
}

async function fitTree() {
  if (tree.value.nodes.length) {
    await flowApi.value?.fitView({ padding: 0.16, minZoom: 0.35, maxZoom: 1, duration: 220 });
  }
}

async function revealNode(node) {
  if (!node || !flowApi.value) return;
  const height = node.data?.kind === "version" ? VERSION_NODE_HEIGHT : BRANCH_ENTRY_HEIGHT;
  await flowApi.value.setCenter(
    node.position.x + VERSION_NODE_WIDTH / 2,
    node.position.y + height / 2,
    { zoom: Math.max(0.82, Math.min(currentZoom.value, 1)), duration: 180 },
  );
}

async function synchronizeTree(nextTree) {
  const nextWorkspaceKey = storageKey.value;
  const previousWorkspaceKey = renderedWorkspaceKey;
  const previousIds = renderedNodeIds;
  const addedNodes = nextTree.nodes.filter((node) => !previousIds.has(node.id));
  renderedWorkspaceKey = nextWorkspaceKey;
  renderedNodeIds = new Set(nextTree.nodes.map((node) => node.id));
  if (!flowApi.value) return;
  flowApi.value.setNodes(nextTree.nodes);
  flowApi.value.setEdges(nextTree.edges);
  await nextTick();
  if (canvasInitialized && shouldRevealVersionTreeAddition({
    addedNodeCount: addedNodes.length,
    initializedWorkspaceKey: initializedViewportKey,
    previousWorkspaceKey,
    viewportReady: viewportReady.value,
    workspaceKey: nextWorkspaceKey,
  })) await revealNode(addedNodes.at(-1));
}

async function locateLatest() {
  const latest = tree.value.nodes.find((node) => node.id === tree.value.latestNodeId);
  if (!latest) return;
  const height = latest.data?.kind === "version" ? VERSION_NODE_HEIGHT : BRANCH_ENTRY_HEIGHT;
  await flowApi.value?.setCenter(
    latest.position.x + VERSION_NODE_WIDTH / 2,
    latest.position.y + height / 2,
    { zoom: Math.max(currentZoom.value, 0.9), duration: 220 },
  );
}

async function resetLayout() {
  nodePositions.value = {};
  clearStored(NODE_POSITION_STORAGE_KEY);
  await nextTick();
  flowApi.value?.setNodes(tree.value.nodes);
  flowApi.value?.setEdges(tree.value.edges);
  await fitTree();
}

function branchLabel(branch) {
  if (branch?.branchType === props.workflow.mainBranchType) return `主干 ${branch.name}`;
  if (branch?.branchType === props.workflow.frozenBranchType) return `客户定制 ${branch.name}`;
  return `分支 ${branch?.name || ""}`;
}

watch(storageKey, async () => {
  closeDetails();
  nodePositions.value = loadNodePositions();
  viewportReady.value = false;
  viewportRevision += 1;
  initializedViewportKey = "";
  await nextTick();
  window.clearTimeout(viewportFallbackTimer);
  viewportFallbackTimer = window.setTimeout(initializeCurrentViewport, 180);
}, { immediate: true });

watch(layoutSignature, (current, previous) => {
  if (!previous || current === previous) return;
  nodePositions.value = loadNodePositions();
  if (!Object.keys(nodePositions.value).length) clearStored(NODE_POSITION_STORAGE_KEY);
}, { flush: "sync" });

watch(() => tree.value, (nextTree) => {
  if (selectedData.value) {
    const stillExists = nextTree.nodes.some((node) => node.id === selectedData.value.id
      || (node.data.kind === selectedData.value.kind
        && node.data.branch?.id === selectedData.value.branch?.id
        && node.data.version?.id === selectedData.value.version?.id));
    if (!stillExists) closeDetails();
  }
  void synchronizeTree(nextTree);
}, { deep: true, flush: "post" });

onMounted(() => {
  window.addEventListener("wheel", handleGlobalCtrlWheel, { capture: true, passive: false });
});
onBeforeUnmount(() => {
  window.removeEventListener("wheel", handleGlobalCtrlWheel, true);
  canvasInitialized = false;
  viewportRevision += 1;
  window.clearTimeout(viewportFallbackTimer);
});

defineExpose({ closeDetails });
</script>

<template>
  <div ref="shell" class="pd-version-canvas-shell" :style="gridStyle">
    <div class="pd-canvas-view-header nodrag nopan nowheel">
      <button
        v-if="isBranchView"
        type="button"
        class="pd-canvas-back"
        data-testid="return-main-canvas"
        title="返回主干版本"
        aria-label="返回主干版本画板"
        @click="emit('return-main')"
      ><ArrowLeft :size="15" /><span>返回主干</span></button>
      <GitBranch v-else :size="15" aria-hidden="true" />
      <div>
        <strong>{{ canvasTitle }}</strong>
        <span>{{ canvasSummary }}</span>
      </div>
      <button
        v-if="canvasBranch && !canvasBranch.isDefaultMain && !readOnly && canvasBranch.status !== workflow.inactiveBranchStatus"
        type="button"
        class="pd-canvas-branch-rename"
        :data-ai-action="branchActionId(canvasBranch, 'rename')"
        :aria-label="`重命名${branchActionName(canvasBranch)}`"
        :title="`重命名${branchActionName(canvasBranch)}`"
        @click="emit('rename-branch', canvasBranch)"
      ><Pencil :size="14" aria-hidden="true" /></button>
    </div>

    <VueFlow
      id="pd-version-tree"
      class="pd-version-flow"
      :class="{ 'is-viewport-ready': viewportReady }"
      :aria-busy="!viewportReady && Boolean(tree.nodes.length)"
      :nodes="tree.nodes"
      :edges="tree.edges"
      :min-zoom="MIN_ZOOM"
      :max-zoom="MAX_ZOOM"
      :nodes-draggable="true"
      :nodes-connectable="false"
      :edges-updatable="false"
      :elements-selectable="true"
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
      @nodes-initialized="initializeCurrentViewport"
      @viewport-change="handleViewportChange"
      @viewport-change-end="handleViewportChangeEnd"
      @node-click="handleNodeClick"
      @node-drag-stop="handleNodeDragStop"
    >
      <template #node-version="{ data, selected }">
        <article
          class="pd-flow-version-node"
          :class="{ selected, main: data.branchType === workflow.mainBranchType, inactive: data.branchStatus === workflow.inactiveBranchStatus }"
          :style="{ '--pd-branch-color': data.branchColor }"
          role="button"
          tabindex="0"
          :aria-label="`查看${branchLabel(data.branch)}的版本 ${data.version.version}`"
          @keydown.enter.prevent="openNode(data)"
          @keydown.space.prevent="openNode(data)"
        >
          <Handle id="bottom-source" type="source" :position="Position.Bottom" :connectable="false" />
          <Handle id="top-target" type="target" :position="Position.Top" :connectable="false" />
          <Handle id="branch-source-left" type="source" :position="Position.Left" :connectable="false" />
          <Handle id="branch-source-right" type="source" :position="Position.Right" :connectable="false" />
          <header><strong>{{ data.version.version || "未填写版本号" }}</strong></header>
          <p>{{ data.version.title || "未填写版本标题" }}</p>
          <footer><span><GitBranch v-if="data.branchType === workflow.mainBranchType" :size="12" /><GitFork v-else :size="12" />{{ data.branchName }}</span><time><CalendarDays :size="12" />{{ displayDate(data.version.date) }}</time></footer>
        </article>
      </template>

      <template #node-branch-entry="{ data, selected }">
        <button
          type="button"
          class="pd-flow-branch-entry"
          :class="{ selected, inactive: data.branchStatus === workflow.inactiveBranchStatus }"
          :style="{ '--pd-branch-color': data.branchColor }"
          :data-branch-id="data.branch.id"
          :aria-label="`进入分支 ${data.branchName} 的版本画板`"
          @click.stop="enterBranch(data.branch)"
        >
          <Handle id="entry-left-target" type="target" :position="Position.Left" :connectable="false" />
          <Handle id="entry-right-target" type="target" :position="Position.Right" :connectable="false" />
          <Handle id="bottom-source" type="source" :position="Position.Bottom" :connectable="false" />
          <span class="pd-flow-branch-icon"><GitFork :size="16" /></span>
          <span><strong>{{ data.branchName }}</strong><small>分支 · {{ data.versionCount }} 个版本</small><small>来源 {{ data.sourceVersion?.version || "未知版本" }}</small></span>
        </button>
      </template>

      <template #node-frozen-branch="{ data, selected }">
        <button
          type="button"
          class="pd-flow-branch-entry frozen"
          :class="{ selected, inactive: data.branchStatus === workflow.inactiveBranchStatus }"
          :style="{ '--pd-branch-color': data.branchColor }"
          :aria-label="`查看客户定制 ${data.branchName}`"
          @click.stop="openNode(data)"
        >
          <Handle id="entry-left-target" type="target" :position="Position.Left" :connectable="false" />
          <Handle id="entry-right-target" type="target" :position="Position.Right" :connectable="false" />
          <span class="pd-flow-branch-icon"><UserRound :size="16" /></span>
          <span><strong>{{ data.branchName }}</strong><small>客户定制 · 不再迭代</small><small>引用 {{ data.sourceVersion?.version || "未知版本" }}</small></span>
        </button>
      </template>
    </VueFlow>

    <span v-if="!viewportReady && tree.nodes.length" class="sr-only" role="status">正在定位版本画板</span>

    <div class="pd-canvas-controls nodrag nopan nowheel" aria-label="版本树画布控制">
      <button type="button" title="缩小" aria-label="缩小版本树" @click="flowApi?.zoomOut({ duration: 120 })"><ZoomOut :size="16" /></button>
      <span>{{ Math.round(currentZoom * 100) }}%</span>
      <button type="button" title="放大" aria-label="放大版本树" @click="flowApi?.zoomIn({ duration: 120 })"><ZoomIn :size="16" /></button>
      <i aria-hidden="true"></i>
      <button type="button" title="适应全部版本" aria-label="适应全部版本" @click="fitTree"><Maximize2 :size="16" /></button>
      <button type="button" title="定位最新版本" aria-label="定位最新版本" :disabled="!tree.latestNodeId" @click="locateLatest"><LocateFixed :size="16" /></button>
      <button type="button" title="复原卡片布局" aria-label="复原卡片布局" @click="resetLayout"><RotateCcw :size="16" /></button>
    </div>

    <div v-if="!tree.nodes.length" class="pd-canvas-empty">
      <Archive :size="28" />
      <span role="status">{{ isBranchView ? `分支 ${currentBranch?.name} 暂无迭代版本` : (mainBranch ? "当前主干暂无版本" : "当前产品尚未创建主干") }}</span>
      <div v-if="canvasBranch && !readOnly" class="pd-canvas-empty-actions">
        <button v-if="canvasBranch.status === workflow.inactiveBranchStatus" type="button" @click="emit('reactivate-branch', canvasBranch)"><RotateCcw :size="14" />恢复{{ isBranchView ? "分支" : "主干" }}</button>
        <button v-if="!canvasBranch.isDefaultMain && canvasBranch.status !== workflow.inactiveBranchStatus" type="button" class="danger" :data-ai-action="branchActionId(canvasBranch, 'deactivate')" :disabled="branchDeletionBusy" @click="emit('deactivate-branch', canvasBranch)"><CircleSlash2 class="pd-deactivate-icon-desktop" :size="14" aria-hidden="true" />停用{{ isBranchView ? "分支" : "主干" }}</button>
        <button v-if="canDeleteCanvasBranch" type="button" class="danger" :data-ai-action="branchActionId(canvasBranch, 'delete')" :disabled="branchDeletionBusy || branchAttachmentLocked(canvasBranch)" :title="branchDeletionTitle(canvasBranch)" @click="emit('delete-branch', canvasBranch)"><Trash2 :size="14" />删除{{ branchActionName(canvasBranch) }}</button>
        <button v-if="canvasBranch.status !== workflow.inactiveBranchStatus" type="button" @click="emit('add-version', canvasBranch)"><Plus :size="14" />新增{{ isBranchView ? "分支" : "主干" }}版本</button>
      </div>
    </div>

    <DevManagementDetailDrawer
      :open="detailOpen"
      :aria-label="`${branchLabel(selectedBranch)}详情`"
      :z-index="90"
      :suspended="verificationSuspended"
      :close-on-backdrop="!verificationBusy"
      :close-on-escape="!verificationBusy"
      @close="closeDetails"
      @after-leave="finishCloseDetails"
    >
          <aside v-if="selectedData" class="pd-version-detail-panel nodrag nopan nowheel" tabindex="-1" data-dev-management-layer-panel @click.stop>
            <header class="pd-version-detail-head">
              <div><span>{{ branchLabel(selectedBranch) }}</span><h3>{{ frozenSelection ? selectedBranch?.name : selectedVersion?.version || selectedBranch?.name }}</h3></div>
              <button type="button" title="关闭详情" aria-label="关闭版本详情" :disabled="verificationBusy" @click="closeDetails"><X :size="18" /></button>
            </header>

            <div class="pd-version-detail-body">
              <section v-if="frozenSelection" class="pd-version-detail-card frozen-summary">
                <div class="pd-version-detail-card-head"><h4>客户定制</h4><span>不产生后续版本</span></div>
                <strong>{{ selectedBranch?.name }}</strong>
                <p>来源版本：{{ selectedVersion?.version || "未知版本" }} · {{ displayDate(selectedVersion?.date) }}</p>
              </section>

              <template v-if="selectedVersion">
                <section class="pd-version-detail-card">
                  <div class="pd-version-detail-card-head"><h4>版本概览</h4><span v-if="selectedBranchInactive">已停用</span></div>
                  <dl class="pd-version-detail-info-grid">
                    <div><dt>版本线</dt><dd>{{ selectedBranch?.name }}</dd></div>
                    <div><dt>发布日期</dt><dd>{{ displayDate(selectedVersion.date) }}</dd></div>
                    <div><dt><UserRound :size="13" />记录人</dt><dd>{{ selectedVersion.author || "未填写" }}</dd></div>
                    <div><dt><ListChecks :size="13" />关联硬件需求</dt><dd>{{ linkedRequirements.length }} 条</dd></div>
                  </dl>
                </section>
                <section class="pd-version-detail-card">
                  <div class="pd-version-detail-card-head"><h4>版本内容</h4></div>
                  <div class="pd-version-detail-field"><span>版本标题</span><strong>{{ selectedVersion.title || "未填写" }}</strong></div>
                  <div class="pd-version-detail-field"><span>更新内容</span><p>{{ selectedVersion.content || "未填写" }}</p></div>
                </section>

                  <section class="pd-version-detail-card">
                    <div class="pd-version-detail-card-head"><h4>版本附件</h4><span>{{ selectedAttachmentSummary }}</span></div>
                    <div v-if="selectedActiveAttachments.length || selectedExpiredAttachments.length" class="pd-version-attachment-list">
                      <ProductAttachmentLink v-for="attachment in selectedActiveAttachments" :key="attachment.id" :attachment="attachment" show-uploader />
                      <ProductAttachmentLink
                        v-for="attachment in selectedExpiredAttachments"
                        :key="`expired-${attachment.linkId}`"
                        :attachment="attachment"
                        show-uploader
                        expired
                      />
                    </div>
                    <div v-else class="pd-version-detail-empty">暂无版本附件</div>
                  </section>
                  <section class="pd-version-detail-card">
                    <div class="pd-version-detail-card-head"><h4>关联硬件需求</h4><span>{{ linkedRequirements.length }} 条</span></div>
                    <div v-if="linkedRequirements.length" class="pd-version-linked-list">
                      <button v-for="requirement in linkedRequirements" :key="`${requirement.kind || 'hardware'}:${requirement.id}`" type="button" class="pd-version-linked-item" :disabled="verificationBusy" @click="emit('open-requirement', requirement)">
                        <span><strong>{{ requirement.requirementNo || `硬件需求 ${requirement.id}` }}</strong><b>{{ requirement.title || "未命名硬件需求" }}</b></span>
                      </button>
                    </div>
                    <div v-else class="pd-version-detail-empty">暂无关联硬件需求</div>
                  </section>

                <VersionVerificationCard
                  :version="selectedVersion"
                  :read-only="!canManageSelectedBranch || frozenSelection || selectedBranch?.branchType === workflow.frozenBranchType || selectedVersionAttachmentLocked"
                  :busy="verificationBusy"
                  :error="Number(verificationError.versionId) === Number(selectedVersion.id) ? verificationError.message : ''"
                  @change="emit('verify-version', $event)"
                />
              </template>

              <section v-else class="pd-version-detail-card">
                <div class="pd-version-detail-card-head"><h4>版本线</h4></div>
                <strong>{{ selectedBranch?.name }}</strong>
                <p>来源 {{ selectedData.sourceVersion?.version || "未知版本" }}，当前尚无迭代版本。</p>
              </section>
            </div>

            <footer class="pd-version-detail-actions" :inert="verificationBusy || undefined">
              <button v-if="selectedBranchInactive && !readOnly" type="button" class="secondary" @click="emit('reactivate-branch', selectedBranch)">恢复版本线</button>
              <template v-else-if="canManageSelectedBranch">
                <button v-if="selectedVersion && !frozenSelection" type="button" class="danger" :disabled="selectedVersionAttachmentLocked" :title="selectedVersionAttachmentLocked ? '附件上传完成后可删除版本' : '删除版本'" @click="emit('delete-version', selectedVersion)"><Trash2 :size="14" />删除版本</button>
                <button v-if="selectedVersion && !frozenSelection" type="button" class="secondary" @click="emit('edit-version', selectedVersion)"><Pencil :size="14" />编辑</button>
                <button v-if="selectedVersion && !frozenSelection && selectedBranch?.branchType === workflow.mainBranchType" type="button" class="secondary" data-testid="create-version-branch" @click="emit('create-branch', selectedVersion)"><GitFork :size="14" />创建分支</button>
                <button v-if="canAddVersion && !frozenSelection" type="button" class="primary" @click="emit('add-version', selectedBranch)"><Plus :size="14" />新增版本</button>
                <button v-if="!selectedBranch.isDefaultMain" type="button" class="danger" :data-ai-action="branchActionId(selectedBranch, 'deactivate')" :disabled="branchDeletionBusy" @click="emit('deactivate-branch', selectedBranch)"><CircleSlash2 class="pd-deactivate-icon-desktop" :size="14" aria-hidden="true" />停用版本线</button>
              </template>
              <button v-if="canDeleteSelectedBranch" type="button" class="danger" :data-ai-action="branchActionId(selectedBranch, 'delete')" :disabled="branchDeletionBusy || branchAttachmentLocked(selectedBranch)" :title="branchDeletionTitle(selectedBranch)" @click="emit('delete-branch', selectedBranch)"><Trash2 :size="14" />删除{{ branchActionName(selectedBranch) }}</button>
            </footer>
          </aside>
    </DevManagementDetailDrawer>
  </div>
</template>

<style scoped>
.pd-version-canvas-shell { position: relative; width: 100%; height: 100%; min-height: 0; overflow: hidden; background-color: var(--pd-canvas-surface-color); background-image: var(--pd-canvas-grid-image); background-position: var(--pd-canvas-grid-x) var(--pd-canvas-grid-y); background-size: var(--pd-canvas-grid-size) var(--pd-canvas-grid-size); }
.pd-version-flow { width: 100%; height: 100%; background: transparent; }
.pd-version-flow :deep(.vue-flow__transformationpane) { transition: opacity 100ms ease-out; }
.pd-version-flow:not(.is-viewport-ready) :deep(.vue-flow__transformationpane) { visibility: hidden; opacity: 0; }
.pd-version-flow :deep(.vue-flow__pane) { cursor: grab; }
.pd-version-flow :deep(.vue-flow__pane.dragging), .pd-version-flow :deep(.vue-flow__node.dragging) { cursor: grabbing; }
.pd-version-flow :deep(.vue-flow__node) { border: 0; background: transparent; padding: 0; box-shadow: none; }
.pd-version-flow :deep(.vue-flow__handle) { width: 7px; height: 7px; border: 0; opacity: 0; pointer-events: none; }
.pd-canvas-view-header { position: absolute; z-index: 20; top: 12px; left: 12px; display: flex; max-width: calc(100% - 230px); min-height: 38px; align-items: center; gap: 9px; border: 1px solid #d8e0e9; border-radius: 6px; background: rgb(255 255 255 / 94%); padding: 5px 9px; box-shadow: 0 4px 14px rgb(31 45 61 / 10%); }
.pd-canvas-back { display: inline-flex; min-height: 30px; flex: 0 0 auto; align-items: center; gap: 5px; border: 0; border-right: 1px solid #e0e6ed; background: transparent; padding: 0 9px 0 3px; color: #245da6; cursor: pointer; font: inherit; }.pd-canvas-back span { color: inherit; font-size: 10px; font-weight: 700; }
.pd-canvas-view-header > div { display: grid; min-width: 0; gap: 2px; }
.pd-canvas-view-header strong, .pd-canvas-view-header > div > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pd-canvas-view-header strong { color: #29394e; font-size: 11px; }
.pd-canvas-view-header span { color: #7b8796; font-size: 9px; }
.pd-canvas-view-header .pd-canvas-back span { color: #245da6; font-size: 10px; }
.pd-canvas-branch-rename { display: inline-flex; width: 30px; height: 30px; flex: 0 0 auto; align-items: center; justify-content: center; border: 1px solid #d8e0e9; border-radius: 5px; background: #fff; color: #4b6078; cursor: pointer; }
.pd-canvas-branch-rename:hover { border-color: #a8c5f2; background: #eff6ff; color: #245da6; }
.pd-canvas-branch-rename:focus-visible { outline: 2px solid #5b8fe8; outline-offset: 2px; }
.pd-flow-version-node { width: 248px; height: 104px; border: 1px solid #d5dee8; border-top: 3px solid var(--pd-branch-color); border-radius: 6px; background: #fff; box-shadow: 0 5px 15px rgb(35 50 70 / 9%); color: #29384b; cursor: grab; }
.pd-flow-version-node.selected, .pd-flow-branch-entry.selected { border-color: var(--pd-branch-color); box-shadow: 0 0 0 3px color-mix(in srgb, var(--pd-branch-color) 16%, transparent); }
.pd-flow-version-node.inactive, .pd-flow-branch-entry.inactive { opacity: .64; }
.pd-flow-version-node > header { display: flex; height: 34px; align-items: center; justify-content: space-between; gap: 8px; border-bottom: 1px solid #edf1f5; padding: 5px 10px; }
.pd-flow-version-node > header strong { min-width: 0; overflow: hidden; color: #18263a; font-size: 15px; text-overflow: ellipsis; white-space: nowrap; }
.pd-flow-version-node > p { display: -webkit-box; height: 41px; overflow: hidden; margin: 0; padding: 7px 10px 5px; color: #526176; font-size: 11px; line-height: 1.45; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.pd-flow-version-node > footer { display: flex; height: 26px; align-items: center; justify-content: space-between; gap: 6px; border-top: 1px solid #edf1f5; padding: 0 9px; color: #7d8998; font-size: 9px; }
.pd-flow-version-node > footer span, .pd-flow-version-node > footer time { display: inline-flex; min-width: 0; align-items: center; gap: 4px; white-space: nowrap; }
.pd-flow-version-node > footer span { overflow: hidden; color: var(--pd-branch-color); font-weight: 700; text-overflow: ellipsis; }
.pd-flow-branch-entry { display: grid; width: 248px; height: 82px; appearance: none; grid-template-columns: 34px minmax(0, 1fr); align-items: center; gap: 9px; border: 1px solid color-mix(in srgb, var(--pd-branch-color) 45%, #d5dee8); border-left: 4px solid var(--pd-branch-color); border-radius: 7px; background: #fff; padding: 9px 10px; color: #35465b; cursor: pointer; font: inherit; text-align: left; box-shadow: 0 4px 12px rgb(35 50 70 / 7%); }
.pd-flow-branch-entry.frozen { border-style: dashed; background: #faf9f6; }
.pd-flow-branch-icon { display: inline-flex; width: 32px; height: 32px; align-items: center; justify-content: center; border-radius: 5px; background: color-mix(in srgb, var(--pd-branch-color) 12%, #fff); color: var(--pd-branch-color); }
.pd-flow-branch-entry > span:last-child { display: grid; min-width: 0; gap: 3px; }
.pd-flow-branch-entry strong, .pd-flow-branch-entry small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pd-flow-branch-entry strong { color: #2e4055; font-size: 12px; }.pd-flow-branch-entry small { color: #7c8998; font-size: 9px; }
.pd-canvas-controls { position: absolute; z-index: 20; top: 12px; right: 12px; display: flex; height: 36px; align-items: center; gap: 2px; border: 1px solid #d8e0e9; border-radius: 6px; background: rgb(255 255 255 / 94%); padding: 3px; box-shadow: 0 4px 14px rgb(31 45 61 / 10%); }
.pd-canvas-controls button { display: inline-flex; width: 28px; height: 28px; align-items: center; justify-content: center; border: 0; border-radius: 4px; background: transparent; color: #516174; cursor: pointer; }.pd-canvas-controls button:hover { background: #edf3fa; color: #245da6; }.pd-canvas-controls button:disabled { cursor: not-allowed; opacity: .45; }.pd-canvas-controls span { min-width: 42px; color: #637185; font-size: 10px; font-weight: 700; text-align: center; }.pd-canvas-controls i { width: 1px; height: 20px; margin: 0 2px; background: #e0e6ed; }
.pd-canvas-empty { position: absolute; z-index: 5; inset: 0; display: flex; align-items: center; justify-content: center; flex-direction: column; gap: 10px; color: var(--pd-canvas-muted-text-color); font-size: 12px; pointer-events: none; }.pd-canvas-empty-actions { display: flex; flex-wrap: wrap; justify-content: center; gap: 7px; pointer-events: auto; }.pd-canvas-empty button { display: inline-flex; min-height: 34px; align-items: center; gap: 6px; border: 1px solid #246bdb; border-radius: 6px; background: #246bdb; padding: 0 12px; color: #fff; cursor: pointer; pointer-events: auto; }.pd-canvas-empty button.danger { border-color: #e3b9b9; background: #fff7f7; color: #a63232; }
.pd-version-detail-panel { display: flex; width: min(620px, var(--platform-layout-width, 100vw)); height: 100dvh; min-height: 0; flex-direction: column; overflow: hidden; background: #fff; box-shadow: -14px 0 40px rgb(15 23 42 / 16%); }
.pd-version-detail-head { display: flex; min-height: 68px; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid #e2e8f0; padding: 14px 20px; }.pd-version-detail-head > div { display: grid; min-width: 0; gap: 3px; }.pd-version-detail-head span { color: #718096; font-size: 10px; }.pd-version-detail-head h3 { overflow: hidden; margin: 0; color: #1d2b3e; font-size: 16px; text-overflow: ellipsis; white-space: nowrap; }.pd-version-detail-head button { display: inline-flex; width: 32px; height: 32px; align-items: center; justify-content: center; border: 1px solid #d9e1e9; border-radius: 5px; background: #fff; color: #596779; cursor: pointer; }
.pd-version-detail-body { display: grid; min-height: 0; flex: 1; align-content: start; gap: 12px; overflow: auto; padding: 18px 20px 22px; background: #f7f9fc; }.pd-version-detail-card { display: grid; gap: 12px; border: 1px solid #e0e7ef; border-radius: 7px; background: #fff; padding: 14px; }.pd-version-detail-card-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }.pd-version-detail-card-head h4 { margin: 0; color: #29394e; font-size: 12px; }.pd-version-detail-card-head span { color: #718096; font-size: 10px; }.frozen-summary { border-left: 3px solid #8b6b32; }
.pd-version-detail-info-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin: 0; }.pd-version-detail-info-grid div { display: grid; gap: 4px; }.pd-version-detail-info-grid dt { display: flex; align-items: center; gap: 4px; color: #7b8796; font-size: 10px; }.pd-version-detail-info-grid dd { margin: 0; color: #334155; font-size: 12px; font-weight: 650; }.pd-version-detail-field { display: grid; gap: 5px; }.pd-version-detail-field > span { color: #7b8796; font-size: 10px; }.pd-version-detail-field p { margin: 0; color: #475569; font-size: 12px; line-height: 1.6; white-space: pre-wrap; }
.pd-version-linked-list, .pd-version-attachment-list { display: grid; gap: 7px; }.pd-version-linked-item { display: flex; min-height: 44px; align-items: center; border: 1px solid #dfe6ee; border-radius: 6px; background: #fff; padding: 8px 10px; color: #334155; cursor: pointer; text-align: left; }.pd-version-linked-item span { display: grid; gap: 2px; }.pd-version-linked-item strong { font-size: 10px; }.pd-version-linked-item b { font-size: 12px; }.pd-version-detail-empty { padding: 12px; color: #94a3b8; font-size: 11px; text-align: center; }
.pd-version-detail-actions { display: flex; min-height: 62px; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 8px; border-top: 1px solid #e2e8f0; padding: 10px 20px; }.pd-version-detail-actions button { display: inline-flex; min-height: 36px; align-items: center; gap: 5px; border-radius: 5px; padding: 0 11px; cursor: pointer; }.pd-version-detail-actions button:disabled, .pd-canvas-empty button:disabled { cursor: not-allowed; opacity: .48; }.pd-version-detail-actions .primary { border: 1px solid #246bdb; background: #246bdb; color: #fff; }.pd-version-detail-actions .secondary { border: 1px solid #cfd8e3; background: #fff; color: #475569; }.pd-version-detail-actions .danger { border: 1px solid #e3b9b9; background: #fff7f7; color: #a63232; }
.pd-deactivate-icon-desktop { display: inline-block; }
@media (prefers-reduced-motion: reduce) { .pd-version-flow :deep(.vue-flow__transformationpane) { transition: none; } }
</style>
