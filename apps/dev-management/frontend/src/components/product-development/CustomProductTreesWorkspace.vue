<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, useId, watch } from "vue";
import {
  CircleSlash2,
  Folder,
  ImagePlus,
  Package,
  Pencil,
  RefreshCw,
  RotateCcw,
  Trash2,
} from "@lucide/vue";

import {
  createCustomProductNode,
  deleteCustomProductCover,
  deleteCustomProductNode,
  deleteCustomProductTree,
  getCustomProductTree,
  moveCustomProductNode,
  reorderCustomProductNodes,
  replaceCustomProductCover,
  setCustomProductNodeActive,
  setCustomProductTreeActive,
  toErrorMessage,
  updateCustomProductNode,
  updateCustomProductTree,
} from "@/api/dev-management";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { dialogDraftSnapshot } from "@/data/dialog-draft-state";
import { requirementMindMapCustomScopeAncestorIds } from "@/data/requirement-mind-map-expansion";
import { catalogMaintenanceRunner } from "./custom-catalog-maintenance.js";
import CustomProductFormDialog from "./CustomProductFormDialog.vue";
import CustomProductTreeDialog from "./CustomProductTreeDialog.vue";
import CustomProductNodeMoveDialog from "./CustomProductNodeMoveDialog.vue";
import ProductCatalogCardSummary from "./ProductCatalogCardSummary.vue";
import { buildCustomRequirementSourceTree } from "./custom-product-tree";
import { reorderCustomNodes } from "./custom-product-node-order";
import { canMoveCustomProductNodeTo } from "./custom-product-node-move.js";
import {
  CUSTOM_PRODUCT_COVER_ACCEPT,
  customProductKindLabel,
  customProductPreview,
  formatCustomProductFileSize,
  validateCustomProductCover,
} from "./custom-product-form";
import { resolveCustomProductContextTarget } from "./requirement-mind-map-context";
import RequirementMindMapCanvas from "./RequirementMindMapCanvas.vue";

const props = defineProps({
  active: { type: Boolean, default: false },
  maintenanceOnly: { type: Boolean, default: false },
  draftIdentity: { type: String, default: "" },
  requirements: { type: Array, default: () => [] },
  canManage: { type: Boolean, default: false },
  canCreateRequirements: { type: Boolean, default: false },
  searchQuery: { type: String, default: "" },
  filterSignature: { type: String, default: "" },
  pruneEmpty: { type: Boolean, default: false },
  preserveCatalog: { type: Boolean, default: false },
  initialLayoutReady: { type: Boolean, default: true },
  pruneAfterFilter: { type: Boolean, default: false },
  expandAfterFilter: { type: Boolean, default: false },
  filterState: { type: Object, default: () => ({}) },
  contentMode: { type: String, default: "" },
  pendingReviewStage: { type: String, default: "待审核" },
  scopeNodeId: { type: [String, Number], default: null },
  uiState: { type: Object, required: true },
  treeId: { type: [String, Number], default: null },
  batchMode: { type: Boolean, default: false },
  selectedRequirementIds: { type: Array, default: () => [] },
  disabledRequirementIds: { type: Array, default: () => [] },
});
const emit = defineEmits([
  "select-scope",
  "open-requirement",
  "toggle-requirement-selection",
  "notify",
  "catalog-changed",
  "tree-updated",
  "tree-detail-updated",
  "tree-detail-invalidated",
  "tree-deleted",
  "tree-unavailable",
  "create-requirement",
]);

const loading = ref(false);
const saving = ref(false);
const orderSaving = ref(false);
const movePreparing = ref(false);
const moveRefreshRequired = ref(false);
const pendingMove = ref(null);
const moveError = ref("");
const orderError = ref("");
const orderAnnouncement = ref("");

const error = ref("");
const selectedTree = ref(null);
const selectedTreeId = ref(null);
const formOpen = ref(false);
const formMode = ref("node-create");
const formTarget = ref(null);
const formError = ref("");
const treeFormOpen = ref(false);
const treeFormCreate = ref(false);
const treeFormError = ref("");
const coverFile = ref(null);
const coverFileInput = ref(null);
const coverIntent = ref("keep");
const coverObjectUrl = ref("");
const coverError = ref("");
const formSnapshot = ref("");
const formExitConfirmOpen = ref(false);
const pendingDelete = ref(null);
const pendingDeleteError = ref("");
const treeFormRef = ref(null);
const formKindLocked = ref(false);
const formAttempted = ref(false);
const formNameTouched = ref(false);
const maintenanceExpanded = ref(false);
const workspaceRef = ref(null);
const canvasRef = ref(null);
const maintenanceTriggerRef = ref(null);
const maintenanceId = useId();
const maintenanceActionsId = `${maintenanceId}-actions`;
let formTrigger = null;
let orderFocusNodeId = null;
let createRevealNodeId = "";
let pendingFormLeaveAction = null;
let disposed = false;
function maintenanceResponseCurrent(identity) {
  return !props.maintenanceOnly || (!disposed && props.active && props.canManage
    && identity === String(props.draftIdentity || ""));
}
let treeLoadRequestId = 0;
let movePrepareRequestId = 0;
const form = reactive({
  name: "",
  sortOrder: 0,
  kind: "domain",
  parentId: null,
  levelLabel: "",
  abbreviation: "",
  model: "",
  internalCode: "",
  brand: "",
  lifecycle: "",
});
const formIsCreate = computed(() => formMode.value === "node-create");
const formKindLabel = computed(() => customProductKindLabel(form.kind));
const formParentNode = computed(() => {
  const parentId = Number(form.parentId);
  if (!parentId) return null;
  return selectedTree.value?.nodes?.find((node) => Number(node.id) === parentId) || null;
});
const canChooseFormKind = computed(() => (
  formIsCreate.value && Boolean(form.parentId) && !formKindLocked.value
));
const formDialogTitle = computed(() => {
  const label = customProductKindLabel(formTarget.value?.kind || form.kind);
  if (formIsCreate.value) return `新增${label}`;
  return `编辑${label}`;
});
const formDialogContextLabel = computed(() => (
  formIsCreate.value ? "创建位置" : "当前路径"
));
const formDialogContext = computed(() => {
  const treeName = String(selectedTree.value?.name || "").trim();
  const path = formIsCreate.value
    ? String(formParentNode.value?.pathText || "").trim()
    : String(formTarget.value?.pathText || "").trim();
  return [treeName, path].filter(Boolean).join(" / ");
});
const formNameError = computed(() => (
  (formNameTouched.value || formAttempted.value) && !form.name.trim()
    ? `请填写${form.kind === "product" ? "产品全称" : "节点名称"}`
    : ""
));
const formValid = computed(() => Boolean(form.name.trim()) && !coverError.value);
const deleteConfirmTitle = computed(() => (
  pendingDelete.value?.kind === "tree"
    ? "删除产品目录树？"
    : "删除节点？"
));
const deleteConfirmMessage = computed(() => {
  const targetName = pendingDelete.value?.target?.name || "当前对象";
  if (pendingDelete.value?.kind === "tree") {
    return `确认删除“${targetName}”及其中所有节点？未删除的需求、项目、版本线或开发资料仍有引用时不能删除；仅有历史引用时保留历史归属，否则永久删除。删除后不能恢复。`;
  }
  return `确认删除“${targetName}”及其子节点？未删除的需求、项目、版本线或开发资料仍有引用时不能删除；仅有历史引用时保留历史归属，否则永久删除。删除后不能恢复。`;
});
function formSnapshotValue({ intent = coverIntent.value, file = coverFile.value } = {}) {
  return dialogDraftSnapshot({
    mode: formMode.value,
    fields: form,
    cover: {
      intent,
      file: file ? {
        name: file.name,
        size: file.size,
        lastModified: file.lastModified,
      } : null,
    },
  });
}

function currentFormSnapshot() {
  return formSnapshotValue();
}

const formDirty = computed(() => formOpen.value
  && Boolean(formSnapshot.value)
  && currentFormSnapshot() !== formSnapshot.value);

const sourceTree = computed(() => buildCustomRequirementSourceTree(
  selectedTree.value,
  props.requirements,
  {
    searchQuery: props.searchQuery,
    pruneEmpty: props.pruneEmpty,
    preserveCatalog: props.preserveCatalog,
    preserveApiOrder: true,
    scopeNodeId: props.scopeNodeId,
  },
));
const manualExpanded = computed(() => new Set(
  props.uiState.expanded?.[selectedTreeId.value] || [],
));
const customScopeAncestorExpandedIds = computed(() => (
  requirementMindMapCustomScopeAncestorIds(selectedTree.value?.nodes, props.scopeNodeId)
));
const expandedIds = computed(() => [...manualExpanded.value]);
const selectedNodeId = computed(() => props.uiState.selected?.[selectedTreeId.value] || "");
const selectedNode = computed(() => {
  const rawId = Number(String(selectedNodeId.value).replace(/^custom:/, ""));
  return selectedTree.value?.nodes?.find((node) => Number(node.id) === rawId) || null;
});
const maintenanceReferenceCounts = computed(() => {
  const target = selectedNode.value || selectedTree.value;
  if (!target) return { requirements: 0, softwareDefects: 0 };
  return selectedNode.value
    ? {
        requirements: Number(target.subtreeRequirementCount || 0),
        softwareDefects: Number(target.subtreeSoftwareDefectCount || 0),
      }
    : {
        requirements: Number(target.requirementCount || 0),
        softwareDefects: Number(target.softwareDefectCount || 0),
      };
});
const coverUrl = computed(() => {
  if (coverIntent.value === "remove") return "";
  if (coverObjectUrl.value) return coverObjectUrl.value;
  return formTarget.value?.hasCover ? String(formTarget.value.coverThumbnailUrl || "") : "";
});
const productPreview = computed(() => customProductPreview(form, formTarget.value, coverUrl.value));
const coverSummary = computed(() => {
  if (coverIntent.value === "replace" && coverFile.value) {
    return `${coverFile.value.name} · ${formatCustomProductFileSize(coverFile.value.size)}`;
  }
  if (coverIntent.value === "remove") return "保存后移除现有封面";
  return formTarget.value?.hasCover ? "当前封面" : "尚未设置封面";
});
const canReorderCatalog = computed(() => (
  props.active && props.canManage
  // Requirement filters retain the full desktop catalog; directory scope still prunes siblings.
  && (props.preserveCatalog || !props.filterSignature) && !props.scopeNodeId
  && !loading.value && !saving.value && !orderSaving.value && !movePreparing.value && !moveRefreshRequired.value
  && !formOpen.value && !treeFormOpen.value && Boolean(selectedTree.value)
));

const catalogMutationsBlocked = computed(() => Boolean(
  saving.value || orderSaving.value || movePreparing.value || moveRefreshRequired.value,
));
const maintenanceBusy = computed(() => Boolean(loading.value || saving.value || orderSaving.value || movePreparing.value));

function moveFocusTarget(sourceId, explicitTarget = null) {
  if (explicitTarget?.isConnected) return explicitTarget;
  const card = workspaceRef.value?.querySelector(`[data-requirement-map-node-id="custom:${Number(sourceId)}"]`);
  return workspaceRef.value?.querySelector(`[data-node-order-id="${Number(sourceId)}"]`)
    || card?.querySelector(".requirement-map-directory-action, .requirement-map-product-main")
    || card
    || null;
}

async function prepareNodeMove({ sourceId, targetId = null, returnFocus = null } = {}) {
  if (!canReorderCatalog.value || movePreparing.value) return;
  const treeId = Number(selectedTree.value?.id);
  const draftIdentity = String(props.draftIdentity || "");
  if (!treeId || treeId !== Number(props.treeId)) return;
  const requestId = ++movePrepareRequestId;
  const isCurrent = () => requestId === movePrepareRequestId
    && props.active
    && treeId === Number(props.treeId)
    && draftIdentity === String(props.draftIdentity || "");
  movePreparing.value = true;
  moveError.value = "";
  orderAnnouncement.value = "正在刷新目录以确认移动路径";
  try {
    const latestTree = await getCustomProductTree(treeId);
    if (!isCurrent()) return;
    const source = latestTree.nodes?.find((node) => Number(node.id) === Number(sourceId));
    const target = targetId == null
      ? null : latestTree.nodes?.find((node) => Number(node.id) === Number(targetId));
    if (!source || !["directory", "product"].includes(source.kind)
        || (targetId != null && !canMoveCustomProductNodeTo(latestTree, source, target))) {
      await loadTree(treeId, { isCurrent });
      orderError.value = "移动源或目标已变化，目录已刷新，请重新操作";
      return;
    }
    if (!/^[a-f0-9]{64}$/i.test(String(latestTree.revision || ""))) {
      orderError.value = "目录缺少有效修订信息，请刷新目录后重试";
      return;
    }
    selectedTree.value = latestTree;
    selectedTreeId.value = treeId;
    emit("tree-detail-updated", latestTree);
    pendingMove.value = {
      tree: latestTree,
      treeId,
      sourceId: Number(sourceId),
      initialTargetId: target ? Number(target.id) : null,
      draftIdentity,
      returnFocus: moveFocusTarget(sourceId, returnFocus),
    };
    orderError.value = "";
  } catch (requestError) {
    if (requestId === movePrepareRequestId && treeId === Number(props.treeId)
        && draftIdentity === String(props.draftIdentity || "")) {
      orderError.value = toErrorMessage(requestError, "读取最新目录失败，尚未移动");
      emit("notify", orderError.value);
    }
  } finally {
    if (requestId === movePrepareRequestId) movePreparing.value = false;
  }
}

function closePendingMove() {
  if (orderSaving.value) return;
  pendingMove.value = null;
  moveError.value = "";
}

function expandMovedTarget(tree, targetId) {
  const target = tree.nodes?.find((node) => Number(node.id) === Number(targetId));
  if (!target) return;
  const ancestors = (target.path || []).filter((node) => node.kind !== "product");
  const expanded = new Set(manualExpanded.value);
  ancestors.forEach((node) => expanded.add(`custom:${Number(node.id)}`));
  expanded.add(`custom:${Number(target.id)}`);
  setExpanded(expanded);
}

async function confirmNodeMove({ targetId } = {}) {
  const context = pendingMove.value;
  if (!context || orderSaving.value || !targetId) return;
  if (context.treeId !== Number(props.treeId) || context.draftIdentity !== String(props.draftIdentity || "")
      || !props.active) {
    pendingMove.value = null;
    return;
  }
  const source = context.tree.nodes?.find((node) => Number(node.id) === context.sourceId);
  const target = context.tree.nodes?.find((node) => Number(node.id) === Number(targetId));
  if (!canMoveCustomProductNodeTo(context.tree, source, target)) {
    moveError.value = "目标目录不可用，请重新选择";
    return;
  }
  orderSaving.value = true;
  moveError.value = "";
  orderError.value = "";
  orderAnnouncement.value = `正在移动“${source.name}”`;
  const isCurrent = () => context.treeId === Number(props.treeId)
    && context.draftIdentity === String(props.draftIdentity || "") && props.active;
  try {
    await moveCustomProductNode(source.id, {
      parentId: target.id,
      placement: "last",
      expectedTreeRevision: context.tree.revision,
    });
    emit("catalog-changed", { treeId: context.treeId });
    if (!isCurrent()) {
      // The write may have committed after this view was left. Invalidate the
      // parent cache without allowing an old response to repaint the view.
      emit("tree-detail-invalidated", context.treeId);
      return;
    }
    pendingMove.value = null;
    moveRefreshRequired.value = true;
    const refreshed = await loadTree(context.treeId, { isCurrent });
    if (!isCurrent()) return;
    if (!refreshed) {
      orderError.value = "移动已成功，目录刷新失败";
      orderAnnouncement.value = orderError.value;
      emit("notify", orderError.value);
      return;
    }
    moveRefreshRequired.value = false;
    expandMovedTarget(selectedTree.value, target.id);
    orderFocusNodeId = Number(source.id);
    orderError.value = "";
    orderAnnouncement.value = `已将“${source.name}”移动到${target.name}`;
    emit("notify", "节点已移动到目标目录");
    await nextTick();
    if (isCurrent()) moveFocusTarget(source.id)?.focus?.({ preventScroll: true });
  } catch (requestError) {
    if (!isCurrent()) return;
    if (Number(requestError?.status) === 409 && requestError?.code === "CUSTOM_PRODUCT_MOVE_STALE") {
      pendingMove.value = null;
      moveRefreshRequired.value = true;
      emit("tree-detail-invalidated", context.treeId);
      const refreshed = await loadTree(context.treeId, { isCurrent });
      if (isCurrent()) {
        moveRefreshRequired.value = !refreshed;
        orderError.value = refreshed
          ? "目录已变化，已刷新，请重新移动"
          : "目录已变化，目录刷新失败，请刷新后重新移动";
        emit("notify", orderError.value);
      }
      return;
    }
    if (!requestError?.status) {
      pendingMove.value = null;
      moveRefreshRequired.value = true;
      emit("tree-detail-invalidated", context.treeId);
      const refreshed = await loadTree(context.treeId, { isCurrent });
      if (isCurrent() && refreshed) {
        const latestSource = selectedTree.value?.nodes?.find((node) => Number(node.id) === source.id);
        moveRefreshRequired.value = false;
        orderError.value = latestSource?.parentId === target.id
          ? "移动已成功，目录已刷新"
          : "移动未完成，目录已刷新，请确认位置后重试";
        emit("notify", orderError.value);
      } else if (isCurrent()) {
        orderError.value = "移动结果暂时无法确认，目录刷新失败；请刷新目录核实后再操作";
        emit("notify", orderError.value);
      }
      return;
    }
    moveError.value = toErrorMessage(requestError, "移动失败，请重试");
  } finally {
    orderSaving.value = false;
  }
}

async function reorderNode({ sourceId, targetId, placement, restoreFocus = false }) {
  if (!canReorderCatalog.value) return;
  const previousTree = selectedTree.value;
  const change = reorderCustomNodes(previousTree, sourceId, targetId, placement);
  if (!change) return;
  orderFocusNodeId = Number(sourceId);
  const optimisticTree = reactive(change.tree);
  orderError.value = "";
  orderAnnouncement.value = `正在保存“${previousTree.nodes.find((node) => Number(node.id) === Number(sourceId))?.name}”的顺序`;
  orderSaving.value = true;
  selectedTree.value = optimisticTree;
  try {
    const items = await reorderCustomProductNodes(previousTree.id, {
      parentId: change.parentId,
      movedNodeId: change.movedNodeId,
      nodeIds: change.nodeIds,
      expectedNodeIds: change.expectedNodeIds,
    });
    emit("catalog-changed", { treeId: previousTree.id });
    if (selectedTree.value === optimisticTree && Number(props.treeId) === Number(previousTree.id)) {
      const orders = new Map(items.map((item) => [Number(item.id), Number(item.sortOrder)]));
      selectedTree.value = {
        ...optimisticTree,
        nodes: optimisticTree.nodes.map((node) => orders.has(Number(node.id))
          ? { ...node, sortOrder: orders.get(Number(node.id)) } : node),
      };
      emit("tree-detail-updated", selectedTree.value);
      orderAnnouncement.value = `已将节点移动到第 ${change.index + 1} 项`;
      emit("notify", "节点顺序已保存");
    }
  } catch (requestError) {
    if (selectedTree.value === optimisticTree && Number(props.treeId) === Number(previousTree.id)) {
      selectedTree.value = previousTree;
      orderError.value = toErrorMessage(requestError, "节点排序失败，已恢复原顺序");
      orderAnnouncement.value = "节点排序失败，已恢复原顺序";
      if (Number(requestError?.status) === 409) {
        orderAnnouncement.value = "节点顺序已变化，正在刷新目录";
        const refreshed = await loadTree(previousTree.id);
        if (props.maintenanceOnly) orderError.value = refreshed
          ? "目录顺序已变化，已刷新，请重新排序"
          : "目录顺序已变化，重新读取失败，请刷新后重试";
      }
    }
  } finally {
    orderSaving.value = false;
  }
  if (restoreFocus && props.active && Number(props.treeId) === Number(previousTree.id)) {
    await nextTick();
    workspaceRef.value?.querySelector(`[data-node-order-id="${Number(sourceId)}"]`)?.focus?.({ preventScroll: true });
  }
}

async function loadTree(treeId, { isCurrent = () => true } = {}) {
  const normalizedId = Number(treeId);
  if (!normalizedId) return;
  const requestId = ++treeLoadRequestId;
  const refreshingSelectedTree = Number(selectedTree.value?.id) === normalizedId;
  loading.value = true;
  error.value = "";
  try {
    const tree = await getCustomProductTree(normalizedId);
    if (requestId !== treeLoadRequestId || Number(props.treeId) !== normalizedId || !isCurrent()) return false;
    selectedTree.value = tree;
    selectedTreeId.value = normalizedId;
    if (props.maintenanceOnly) moveRefreshRequired.value = false;
    emit("tree-detail-updated", tree);
    if (orderError.value) {
      orderError.value = "";
      orderAnnouncement.value = "目录已刷新，请重新拖动";
      emit("notify", orderAnnouncement.value);
    }
    return true;
  } catch (requestError) {
    if (requestId !== treeLoadRequestId || Number(props.treeId) !== normalizedId || !isCurrent()) return false;
    error.value = toErrorMessage(requestError, "自定义产品树详情加载失败");
    if (!refreshingSelectedTree) {
      selectedTree.value = null;
      selectedTreeId.value = normalizedId;
      emit("tree-unavailable", normalizedId);
    }
    return false;
  } finally {
    if (requestId === treeLoadRequestId) loading.value = false;
  }
}

async function refreshNodeOrder() {
  const treeId = Number(selectedTreeId.value);
  if (!await loadTree(treeId) || !props.active || Number(props.treeId) !== treeId) return;
  if (moveRefreshRequired.value) {
    moveRefreshRequired.value = false;
    orderError.value = "目录已刷新，请重新确认节点位置后操作";
    orderAnnouncement.value = orderError.value;
    emit("notify", orderError.value);
  }
  await nextTick();
  await new Promise((resolve) => window.requestAnimationFrame(resolve));
  if (!props.active || Number(props.treeId) !== treeId) return;
  const selected = orderFocusNodeId || selectedNode.value?.id;
  const target = (selected && workspaceRef.value?.querySelector(`[data-node-order-id="${Number(selected)}"]`))
    || workspaceRef.value?.querySelector("[data-node-order-id]")
    || workspaceRef.value?.querySelector(".requirement-mind-map-canvas");
  target?.focus?.({ preventScroll: true });
  if (document.activeElement !== target) {
    workspaceRef.value?.querySelector(".requirement-mind-map-canvas")?.focus?.({ preventScroll: true });
  }
}

function setExpanded(values) {
  props.uiState.expanded ||= {};
  props.uiState.expanded[selectedTreeId.value] = [...values];
}

function toggleNode(nodeId) {
  const next = new Set(manualExpanded.value);
  if (next.has(nodeId)) next.delete(nodeId);
  else next.add(nodeId);
  setExpanded(next);
}

function selectScope(scope, event) {
  props.uiState.selected ||= {};
  props.uiState.selected[selectedTreeId.value] = scope?.id || "";
  emit("select-scope", scope, event);
}

function rememberViewport(viewport) {
  props.uiState.viewports ||= {};
  props.uiState.viewports[selectedTreeId.value] = viewport;
}

async function revealRequirement(requirementId) {
  for (let attempt = 0; attempt < 20; attempt += 1) {
    await nextTick();
    if (!loading.value && canvasRef.value) {
      return canvasRef.value.revealRequirement?.(requirementId) ?? false;
    }
    await new Promise((resolve) => window.setTimeout(resolve, 25));
  }
  return false;
}

function focusRequirement(requirementId) {
  return canvasRef.value?.focusRequirement?.(requirementId) ?? false;
}

function restoreCustomScopeExpansion() {
  if (!selectedTreeId.value) return;
  setExpanded(customScopeAncestorExpandedIds.value);
}

function resetOverview() {
  restoreCustomScopeExpansion();
}

function sourceTreeContainsNode(source, nodeId) {
  if (!source || !nodeId) return false;
  if (source.id === nodeId) return true;
  return (source.catalogChildren || []).some((child) => sourceTreeContainsNode(child, nodeId));
}

function revokeCoverObjectUrl() {
  if (!coverObjectUrl.value) return;
  URL.revokeObjectURL(coverObjectUrl.value);
  coverObjectUrl.value = "";
}

function resetCoverDraft() {
  revokeCoverObjectUrl();
  coverFile.value = null;
  coverIntent.value = "keep";
  coverError.value = "";
  if (coverFileInput.value) coverFileInput.value.value = "";
}

function resetForm() {
  resetCoverDraft();
  Object.assign(form, {
    name: "", sortOrder: 0, kind: "domain", parentId: null,
    levelLabel: "", abbreviation: "", model: "", internalCode: "", brand: "", lifecycle: "",
  });
  formTarget.value = null;
  formError.value = "";
  formKindLocked.value = false;
  formAttempted.value = false;
  formNameTouched.value = false;
  createRevealNodeId = "";
}

function openTreeForm(trigger = null, create = false) {
  treeFormCreate.value = create;
  if (trigger?.isConnected) trigger.focus?.();
  treeFormError.value = "";
  treeFormOpen.value = true;
}

function closeMaintenanceTools({ restoreFocus = false } = {}) {
  maintenanceExpanded.value = false;
  if (restoreFocus) {
    void nextTick(() => maintenanceTriggerRef.value?.focus?.());
  }
}

function toggleMaintenanceTools() {
  if (catalogMutationsBlocked.value) return;
  maintenanceExpanded.value = !maintenanceExpanded.value;
}

function handleMaintenancePointerDown(event) {
  if (!maintenanceExpanded.value || workspaceRef.value?.contains(event.target)) return;
  closeMaintenanceTools();
}

function handleMaintenanceKeydown(event) {
  if (!maintenanceExpanded.value || event.key !== "Escape") return;
  event.preventDefault();
  event.stopPropagation();
  closeMaintenanceTools({ restoreFocus: true });
}

function editTreeFromMaintenance() {
  const trigger = maintenanceTriggerRef.value;
  closeMaintenanceTools();
  openTreeForm(trigger);
}

function editNodeFromMaintenance() {
  const node = selectedNode.value;
  if (!node) return;
  const trigger = maintenanceTriggerRef.value;
  closeMaintenanceTools();
  openNodeForm("node-edit", node, null, { trigger });
}

function closeTreeForm() {
  if (saving.value) return;
  treeFormOpen.value = false;
  treeFormError.value = "";
}

async function submitTreeForm(values) {
  if ((!selectedTree.value && !treeFormCreate.value) || saving.value) return;
  saving.value = true;
  treeFormError.value = "";
  try {
    const updatedTree = treeFormCreate.value
      ? await (await import("@/api/dev-management")).createCustomProductTree(values)
      : await updateCustomProductTree(selectedTree.value.id, values);
    selectedTree.value = updatedTree;
    treeFormOpen.value = false;
    emit("tree-updated", updatedTree);
    emit("catalog-changed", { treeId: updatedTree.id });
    emit("notify", "产品目录树信息已更新");
  } catch (requestError) {
    treeFormError.value = toErrorMessage(requestError, "产品目录树保存失败");
  } finally {
    saving.value = false;
  }
}

function openNodeForm(mode, node = null, parent = null, options = {}) {
  resetForm();
  formMode.value = mode;
  formTarget.value = node;
  formKindLocked.value = mode !== "node-create" || Boolean(options.kind) || !parent;
  if (mode === "node-create") {
    form.parentId = parent?.id || null;
    form.kind = options.kind || (parent ? "directory" : "domain");
    createRevealNodeId = options.expandNodeId || (parent ? `custom:${parent.id}` : "");
  } else if (mode === "node-edit" && node) {
    Object.assign(form, {
      name: node.name,
      sortOrder: node.sortOrder,
      kind: node.kind,
      parentId: node.parentId,
      levelLabel: node.levelLabel,
      abbreviation: node.abbreviation,
      model: node.model,
      internalCode: node.internalCode,
      brand: node.brand,
      lifecycle: node.lifecycle,
    });
  }
  formSnapshot.value = currentFormSnapshot();
  formTrigger = options.trigger || document.activeElement;
  formOpen.value = true;
}

function selectContextNode({ node, scope, trigger } = {}) {
  if (!node?.id || node.kind === "root") return;
  props.uiState.selected ||= {};
  props.uiState.selected[selectedTreeId.value] = node.id;
  if (!scope) emit("select-scope", null, trigger ? { currentTarget: trigger } : undefined);
}

function handleContextAction(payload = {}) {
  if (payload.actionId === "edit-tree") {
    openTreeForm(payload.trigger);
    return;
  }
  if (payload.actionId === "edit-node") {
    const nodeId = Number(payload.node?.sourceNode?.id || payload.node?.customScopeNodeId);
    const node = selectedTree.value?.nodes?.find((item) => Number(item.id) === nodeId);
    if (node) openNodeForm("node-edit", node, null, { trigger: payload.trigger });
    return;
  }
  if (payload.actionId === "delete-node") {
    const nodeId = Number(payload.node?.sourceNode?.id || payload.node?.customScopeNodeId);
    const node = selectedTree.value?.nodes?.find((item) => Number(item.id) === nodeId);
    if (!node) return;
    payload.trigger?.focus?.({ preventScroll: true });
    requestRemoveNode(node);
    return;
  }
  if (payload.actionId === "move-node") {
    const nodeId = Number(payload.node?.sourceNode?.id || payload.node?.customScopeNodeId);
    if (nodeId) void prepareNodeMove({ sourceId: nodeId, returnFocus: payload.trigger });
    return;
  }
  if (payload.actionId === "create-requirement") {
    if (!payload.scope) return;
    emit("create-requirement", {
      productScope: payload.scope,
      product: { key: payload.scope.id },
      event: { currentTarget: payload.trigger || null },
    });
    return;
  }
  const target = resolveCustomProductContextTarget(payload.actionId, payload.node);
  if (!target || !selectedTree.value) return;
  const parent = target.parentId == null
    ? null
    : selectedTree.value.nodes?.find((node) => Number(node.id) === Number(target.parentId));
  if (target.parentId != null && !parent) return;
  openNodeForm("node-create", null, parent, {
    kind: target.kind,
    expandNodeId: target.expandNodeId,
    trigger: payload.trigger,
  });
}

function chooseCover() {
  if (!saving.value) coverFileInput.value?.click();
}

function selectCoverFile(event) {
  const file = event.target.files?.[0] || null;
  if (!file) {
    event.target.value = "";
    return;
  }
  const validationError = validateCustomProductCover(file);
  if (validationError) {
    coverError.value = validationError;
    event.target.value = "";
    return;
  }
  revokeCoverObjectUrl();
  coverFile.value = file;
  coverIntent.value = "replace";
  coverError.value = "";
  coverObjectUrl.value = URL.createObjectURL(file);
  event.target.value = "";
}

function markCoverForRemoval() {
  if (saving.value || !formTarget.value?.hasCover) return;
  revokeCoverObjectUrl();
  coverFile.value = null;
  coverIntent.value = "remove";
  coverError.value = "";
  if (coverFileInput.value) coverFileInput.value.value = "";
}

function undoCoverChange() {
  resetCoverDraft();
}

function finishCloseForm() {
  const trigger = formTrigger;
  const leaveAction = pendingFormLeaveAction;
  formOpen.value = false;
  formExitConfirmOpen.value = false;
  formSnapshot.value = "";
  formTrigger = null;
  pendingFormLeaveAction = null;
  resetForm();
  if (typeof leaveAction !== "function" && trigger?.isConnected) nextTick(() => trigger.focus?.());
  if (typeof leaveAction === "function") leaveAction();
}

function requestCloseForm() {
  if (saving.value || formExitConfirmOpen.value) return;
  if (formDirty.value) formExitConfirmOpen.value = true;
  else finishCloseForm();
}

async function saveFormFromExit() {
  formExitConfirmOpen.value = false;
  await submitForm();
}

function continueFormEditing() {
  formExitConfirmOpen.value = false;
  pendingFormLeaveAction = null;
}

function requestLeave(action) {
  if (props.maintenanceOnly) {
    if (maintenanceBusy.value || formExitConfirmOpen.value) return true;
    if (treeFormOpen.value) return treeFormRef.value?.requestLeave?.(action) ?? true;
    if (formOpen.value && !formDirty.value) {
      pendingFormLeaveAction = action;
      finishCloseForm();
      return true;
    }
    if (pendingMove.value) closePendingMove();
    pendingDelete.value = null;
  }
  if (treeFormRef.value?.hasPendingChanges?.()) {
    return treeFormRef.value.requestLeave?.(action) ?? false;
  }
  if (!formDirty.value || saving.value || formExitConfirmOpen.value) return false;
  pendingFormLeaveAction = action;
  requestCloseForm();
  return true;
}

async function submitForm() {
  formAttempted.value = true;
  if (!formValid.value || saving.value) return;
  saving.value = true;
  formError.value = "";
  const wasCreate = formMode.value === "node-create";
  const identity = String(props.draftIdentity || "");
  try {
    const payload = {
      name: form.name,
      sortOrder: Number(form.sortOrder || 0),
      levelLabel: form.levelLabel,
      abbreviation: form.abbreviation,
      model: form.model,
      internalCode: form.internalCode,
      brand: form.brand,
      lifecycle: form.lifecycle,
    };
    let saved;
    if (formMode.value === "node-create") {
      saved = await createCustomProductNode(selectedTreeId.value, {
        ...payload,
        kind: form.kind,
        parentId: form.parentId ? Number(form.parentId) : null,
      });
      if (createRevealNodeId) {
        const next = new Set(manualExpanded.value);
        next.add(createRevealNodeId);
        setExpanded(next);
      }
    } else {
      saved = await updateCustomProductNode(formTarget.value.id, payload);
    }
    if (!maintenanceResponseCurrent(identity)) return;
    emit("catalog-changed", { treeId: selectedTreeId.value });
    if (saved.kind === "product" && coverIntent.value !== "keep") {
      try {
        if (coverIntent.value === "replace" && coverFile.value) {
          await replaceCustomProductCover(saved.id, coverFile.value);
        } else if (coverIntent.value === "remove" && formTarget.value?.hasCover) {
          await deleteCustomProductCover(saved.id);
        }
      } catch (coverRequestError) {
        if (!maintenanceResponseCurrent(identity)) return;
        await loadTree(selectedTreeId.value);
        if (!maintenanceResponseCurrent(identity)) return;
        formMode.value = "node-edit";
        formKindLocked.value = true;
        formTarget.value = selectedTree.value?.nodes?.find(
          (node) => Number(node.id) === Number(saved.id),
        ) || saved;
        formSnapshot.value = formSnapshotValue({ intent: "keep", file: null });
        formError.value = `${wasCreate ? "产品已创建" : "产品资料已保存"}，但封面${coverIntent.value === "remove" ? "移除" : "上传"}失败：${toErrorMessage(coverRequestError, "请重试")}`;
        return;
      }
    }
    if (!maintenanceResponseCurrent(identity)) return;
    await loadTree(selectedTreeId.value);
    if (!maintenanceResponseCurrent(identity)) return;
    emit("catalog-changed", { treeId: selectedTreeId.value });
    finishCloseForm();
    emit("notify", "自定义产品树已更新");
  } catch (requestError) {
    formError.value = toErrorMessage(requestError, "保存失败");
  } finally {
    saving.value = false;
  }
}

async function toggleTreeActive(tree) {
  if (saving.value) return;
  saving.value = true;
  try {
    const updatedTree = await setCustomProductTreeActive(tree.id, !tree.active);
    selectedTree.value = updatedTree;
    emit("tree-updated", updatedTree);
    emit("catalog-changed", { treeId: updatedTree.id });
    emit("notify", updatedTree.active ? "产品目录树已恢复" : "产品目录树已停用");
  } catch (requestError) {
    emit("notify", toErrorMessage(requestError, "状态更新失败"));
  } finally {
    saving.value = false;
  }
}

async function toggleTreeActiveFromMaintenance() {
  const tree = selectedTree.value;
  if (!tree) return;
  closeMaintenanceTools();
  await toggleTreeActive(tree);
  await nextTick();
  maintenanceTriggerRef.value?.focus?.();
}

function requestRemoveTree(tree) {
  if (!tree?.id || saving.value) return;
  pendingDeleteError.value = "";
  pendingDelete.value = {
    kind: "tree",
    treeId: Number(tree.id),
    target: { id: Number(tree.id), name: String(tree.name || "") },
  };
}

function removeTreeFromMaintenance() {
  const tree = selectedTree.value;
  if (!tree) return;
  const trigger = maintenanceTriggerRef.value;
  closeMaintenanceTools();
  trigger?.focus?.();
  requestRemoveTree(tree);
}

function requestRemoveNode(node) {
  if (!node?.id || saving.value) return;
  pendingDeleteError.value = "";
  pendingDelete.value = {
    kind: "node",
    treeId: Number(selectedTreeId.value),
    target: { id: Number(node.id), name: String(node.name || "") },
  };
}

function removeNodeFromMaintenance() {
  const node = selectedNode.value;
  if (!node) return;
  const trigger = maintenanceTriggerRef.value;
  closeMaintenanceTools();
  trigger?.focus?.();
  requestRemoveNode(node);
}

function cancelPendingDelete() {
  if (saving.value) return;
  pendingDelete.value = null;
  pendingDeleteError.value = "";
}

async function confirmPendingDelete() {
  if (!pendingDelete.value || saving.value) return;
  const action = pendingDelete.value;
  pendingDeleteError.value = "";
  saving.value = true;
  try {
    if (action.kind === "tree") {
      await deleteCustomProductTree(action.target.id);
      emit("catalog-changed", { treeId: action.target.id, deleted: true });
      treeLoadRequestId += 1;
      selectedTree.value = null;
      selectedTreeId.value = null;
      emit("select-scope", null);
      emit("tree-deleted", action.target.id);
      emit("notify", "产品目录树已删除");
    } else {
      await deleteCustomProductNode(action.target.id);
      emit("catalog-changed", { treeId: action.treeId });
      props.uiState.selected ||= {};
      props.uiState.selected[action.treeId] = "";
      emit("select-scope", null);
      await loadTree(action.treeId);
      emit("notify", "节点已删除");
    }
    pendingDelete.value = null;
    pendingDeleteError.value = "";
  } catch (requestError) {
    pendingDeleteError.value = toErrorMessage(
      requestError,
      action.kind === "tree" ? "产品树删除失败" : "节点删除失败",
    );
    emit("notify", pendingDeleteError.value);
  } finally {
    saving.value = false;
  }
}

async function toggleNodeActive(node) {
  if (saving.value) return;
  saving.value = true;
  try {
    await setCustomProductNodeActive(node.id, !node.active);
    emit("catalog-changed", { treeId: selectedTreeId.value });
    await loadTree(selectedTreeId.value);
  } catch (requestError) {
    emit("notify", toErrorMessage(requestError, "状态更新失败"));
  } finally {
    saving.value = false;
  }
}

async function toggleNodeActiveFromMaintenance() {
  const node = selectedNode.value;
  if (!node) return;
  closeMaintenanceTools();
  await toggleNodeActive(node);
  await nextTick();
  maintenanceTriggerRef.value?.focus?.();
}

watch(() => Number(props.treeId) || null, (treeId) => {
  closeMaintenanceTools();
  pendingDelete.value = null;
  pendingDeleteError.value = "";
  orderError.value = "";
  orderAnnouncement.value = "";
  movePrepareRequestId += 1;
  movePreparing.value = false;
  pendingMove.value = null;
  moveError.value = "";
  moveRefreshRequired.value = false;
  orderFocusNodeId = null;
  if (!treeId) {
    treeLoadRequestId += 1;
    selectedTree.value = null;
    selectedTreeId.value = null;
    error.value = "";
    loading.value = false;
    emit("select-scope", null);
    return;
  }
  if (!props.maintenanceOnly && (treeId !== selectedTreeId.value || !selectedTree.value)) void loadTree(treeId);
});

watch(() => [props.active, props.draftIdentity], ([active, identity]) => {
  const context = pendingMove.value;
  if (!context) return;
  if (!active || context.draftIdentity !== String(identity || "")) {
    movePrepareRequestId += 1;
    movePreparing.value = false;
    pendingMove.value = null;
    moveError.value = "";
  }
}, { flush: "sync" });

watch(
  () => [props.active, props.canManage, loading.value, error.value],
  ([active, canManage, isLoading, currentError]) => {
    if (!active || !canManage || isLoading || currentError) closeMaintenanceTools();
  },
);

watch(
  () => [props.preserveCatalog ? props.scopeNodeId : props.filterSignature, selectedTreeId.value],
  ([, treeId], previous) => {
    const saved = props.uiState.expanded?.[treeId];
    if (props.preserveCatalog && treeId !== previous?.[1] && saved) {
      setExpanded(new Set([...saved, ...customScopeAncestorExpandedIds.value]));
    } else restoreCustomScopeExpansion();
  },
  { immediate: true },
);

watch(
  () => [props.filterSignature, selectedNodeId.value, sourceTree.value],
  ([filterSignature, nodeId, currentSourceTree]) => {
    if (!filterSignature || !nodeId || !currentSourceTree) return;
    if (sourceTreeContainsNode(currentSourceTree, nodeId)) return;
    props.uiState.selected ||= {};
    props.uiState.selected[selectedTreeId.value] = "";
    emit("select-scope", null);
  },
  { flush: "post" },
);

watch(() => form.kind, (kind) => {
  if (kind !== "product" && coverIntent.value !== "keep") resetCoverDraft();
});

onBeforeUnmount(revokeCoverObjectUrl);

const runMaintenanceAction = catalogMaintenanceRunner({
  props, tree: selectedTree, loadTree, openTreeForm, handleContextAction,
  requestRemoveTree, toggleTreeActive, toggleNodeActive, reorderNode, prepareNodeMove,
  orderError: () => orderError.value,
});

defineExpose({
  runMaintenanceAction,
  isBusy: () => props.maintenanceOnly ? maintenanceBusy.value : Boolean(loading.value || catalogMutationsBlocked.value),
  hasPendingChanges: () => Boolean(formDirty.value || treeFormRef.value?.hasPendingChanges?.() || (props.maintenanceOnly && maintenanceBusy.value)),
  reload: () => selectedTreeId.value ? loadTree(selectedTreeId.value) : Promise.resolve(),
  requestLeave,
  revealRequirement,
  focusRequirement,
});
onMounted(async () => {

  document.addEventListener("pointerdown", handleMaintenancePointerDown, true);
  window.addEventListener("keydown", handleMaintenanceKeydown, true);
  const treeId = Number(props.treeId) || null;
  if (treeId && !props.maintenanceOnly) await loadTree(treeId);
});

onBeforeUnmount(() => {
  disposed = true;
  treeLoadRequestId += 1;
  movePrepareRequestId += 1;
  pendingMove.value = null;

  document.removeEventListener("pointerdown", handleMaintenancePointerDown, true);
  window.removeEventListener("keydown", handleMaintenanceKeydown, true);
  closeMaintenanceTools();
  pendingDelete.value = null;
  pendingDeleteError.value = "";
});
</script>

<template>
  <section ref="workspaceRef" class="custom-tree-workspace" :class="{ 'is-maintenance-only': maintenanceOnly }" :aria-busy="loading || saving || orderSaving || movePreparing">
    <template v-if="!maintenanceOnly">
    <div v-if="error && (!selectedTree)" class="custom-state is-error" role="alert">
      <span>{{ error }}</span>
      <button type="button" :disabled="loading" @click="loadTree(selectedTreeId)"><RefreshCw :size="14" />重试</button>
    </div>
    <div v-else-if="!selectedTree" class="custom-state" role="status">正在加载自定义产品目录树...</div>
    <RequirementMindMapCanvas
      :show-requirement-owner="false"
      v-else
      ref="canvasRef"
      :key="selectedTree.id"
      :active="active"
      :draft-identity="draftIdentity"
      :source-tree="sourceTree"
      :source-label="selectedTree.name"
      :expanded-ids="expandedIds"
      :selected-node-id="selectedNodeId"
      :initial-viewport="uiState.viewports?.[selectedTree.id]"
      :initial-layout-ready="initialLayoutReady"
      :can-create-requirements="canCreateRequirements && selectedTree.active"
      :can-manage-catalog="canManage && !catalogMutationsBlocked"
      :can-reorder-catalog="canReorderCatalog"
      :tree-active="selectedTree.active"
      :loading="loading"
      :error="error"
      :search-query="searchQuery"
      :filter-signature="filterSignature"
      :preserve-catalog="preserveCatalog"
      :prune-after-filter="pruneAfterFilter"
      :expand-after-filter="expandAfterFilter"
      :filter-state="filterState"
      :content-mode="contentMode"
      :pending-review-stage="pendingReviewStage"
      :navigation-signature="String(scopeNodeId || '')"
      :batch-mode="batchMode"
      :selected-requirement-ids="selectedRequirementIds"
      :disabled-requirement-ids="disabledRequirementIds"
      @toggle="toggleNode"
      @expand-nodes="(ids) => setExpanded(new Set([...manualExpanded, ...ids]))"
      @select-scope="selectScope"
      @select-node="selectContextNode"
      @context-select="selectContextNode"
      @context-action="handleContextAction"
      @reorder-node="reorderNode"
      @move-node="prepareNodeMove"
      @open-requirement="(...args) => emit('open-requirement', ...args)"
      @toggle-requirement-selection="(...args) => emit('toggle-requirement-selection', ...args)"
      @retry="loadTree(selectedTreeId)"
      @reset-overview="resetOverview"
      @viewport-change="rememberViewport"
    />

    <div v-if="orderError" class="custom-order-error nodrag nopan nowheel" role="alert">
      <span>{{ orderError }}</span>
      <button type="button" :disabled="loading || orderSaving || movePreparing" @click="refreshNodeOrder">刷新目录</button>
    </div>
    <span class="custom-order-announcement" role="status" aria-live="polite">{{ orderAnnouncement }}</span>

    <div
      v-if="selectedTree && canManage"
      class="custom-board-tools nodrag nopan nowheel"
      :class="{ 'is-expanded': maintenanceExpanded }"
      data-custom-tree-maintenance
    >
      <button
        ref="maintenanceTriggerRef"
        type="button"
        class="custom-board-tools-toggle"
        :title="maintenanceExpanded ? '收起目录维护' : '展开目录维护'"
        :aria-label="maintenanceExpanded ? `收起${selectedTree.name}目录维护操作` : `展开${selectedTree.name}目录维护操作`"
        :aria-expanded="maintenanceExpanded"
        :aria-controls="maintenanceActionsId"
      :disabled="catalogMutationsBlocked"
        data-ai-action="custom-product-tree.maintenance.toggle"
        @click="toggleMaintenanceTools"
      >
        <Pencil :size="16" aria-hidden="true" />
      </button>
      <div
        v-show="maintenanceExpanded"
        :id="maintenanceActionsId"
        class="custom-board-tools-actions"
        role="group"
        :aria-label="`${selectedTree.name}产品目录树维护操作`"
      >
        <span class="custom-reference-counts" role="status" :aria-label="`当前范围有 ${maintenanceReferenceCounts.requirements} 条硬件需求，${maintenanceReferenceCounts.softwareDefects} 条软件需求`">
          <span>硬件需求 {{ maintenanceReferenceCounts.requirements }}</span>
          <span>软件需求 {{ maintenanceReferenceCounts.softwareDefects }}</span>
        </span>
        <button type="button" class="custom-text-button" :disabled="catalogMutationsBlocked" @click="editTreeFromMaintenance">
          <Pencil :size="15" aria-hidden="true" />
          <span>修改目录树</span>
        </button>
        <button type="button" class="custom-text-button" :disabled="catalogMutationsBlocked" @click="toggleTreeActiveFromMaintenance">
          <CircleSlash2 v-if="selectedTree.active" :size="15" aria-hidden="true" />
          <RotateCcw v-else :size="15" aria-hidden="true" />
          <span>{{ selectedTree.active ? "停用目录树" : "恢复目录树" }}</span>
        </button>
        <button type="button" class="custom-text-button is-danger" title="删除产品目录树" aria-label="删除产品目录树" :disabled="catalogMutationsBlocked" @click="removeTreeFromMaintenance">
          <Trash2 :size="15" aria-hidden="true" />
          <span>删除目录树</span>
        </button>
        <i v-if="selectedNode" role="separator" aria-orientation="vertical"></i>
        <button v-if="selectedNode" type="button" class="custom-text-button" :disabled="catalogMutationsBlocked" @click="editNodeFromMaintenance">
          <Pencil :size="15" aria-hidden="true" />
          <span>修改当前{{ customProductKindLabel(selectedNode.kind) }}</span>
        </button>
        <button v-if="selectedNode" type="button" class="custom-text-button" :disabled="catalogMutationsBlocked" @click="toggleNodeActiveFromMaintenance">
          <CircleSlash2 v-if="selectedNode.active" :size="15" aria-hidden="true" />
          <RotateCcw v-else :size="15" aria-hidden="true" />
          <span>{{ selectedNode.active ? "停用节点" : "恢复节点" }}</span>
        </button>
        <button v-if="selectedNode" type="button" class="custom-text-button is-danger" title="删除选中节点" aria-label="删除选中节点" :disabled="catalogMutationsBlocked" @click="removeNodeFromMaintenance">
          <Trash2 :size="15" aria-hidden="true" />
          <span>删除节点</span>
        </button>
      </div>
    </div>

    </template>

    <CustomProductFormDialog
      :open="formOpen"
      :title="formDialogTitle"
      :context-label="formDialogContextLabel"
      :context="formDialogContext"
      :status="formTarget?.active === false ? '已停用' : ''"
      status-tone="inactive"
      :saving="saving"
      :suspended="formExitConfirmOpen"
      :error="formError"
      :submit-label="formIsCreate ? '创建' : '保存'"
      :busy-label="formIsCreate ? '创建中' : '保存中'"
      :submit-disabled="!formValid"
      :action="formIsCreate ? 'create' : 'save'"
      :action-id="`custom-product-node.${formIsCreate ? 'create' : 'update'}`"
      initial-focus-selector="[name='customProductNodeName']"
      :width="form.kind === 'product' ? '760px' : '680px'"
      :body-scroll-only="form.kind === 'product'"
      @close="requestCloseForm"
      @submit="submitForm"
    >
      <div data-custom-product-form>
        <section class="custom-product-form-section">
            <header class="custom-product-form-section-head"><h3>基础信息</h3></header>
            <div class="custom-product-form-grid">
              <fieldset v-if="canChooseFormKind" class="custom-product-kind-fieldset custom-product-form-field--wide">
                <legend>节点类型</legend>
                <div class="custom-product-kind-options">
                  <label :class="{ 'is-selected': form.kind === 'directory' }">
                    <input v-model="form.kind" type="radio" value="directory" name="customProductNodeKind" />
                    <Folder :size="16" aria-hidden="true" />
                    <span>目录</span>
                  </label>
                  <label :class="{ 'is-selected': form.kind === 'product' }">
                    <input v-model="form.kind" type="radio" value="product" name="customProductNodeKind" />
                    <Package :size="16" aria-hidden="true" />
                    <span>产品</span>
                  </label>
                </div>
              </fieldset>
              <div v-else-if="formIsCreate" class="custom-product-form-field custom-product-form-field--wide">
                <span>节点类型</span>
                <div class="custom-product-form-readonly">{{ formKindLabel }}</div>
              </div>
              <label class="custom-product-form-field custom-product-form-field--wide">
                <span>{{ form.kind === "product" ? "产品全称" : "节点名称" }} <em>*</em></span>
                <input
                  v-model="form.name"
                  name="customProductNodeName"
                  maxlength="255"
                  required
                  autocomplete="off"
                  :aria-invalid="Boolean(formNameError)"
                  :aria-describedby="formNameError ? 'custom-product-node-name-error' : undefined"
                  @blur="formNameTouched = true"
                />
                <small v-if="formNameError" id="custom-product-node-name-error" class="custom-product-form-field-error">{{ formNameError }}</small>
              </label>
              <label v-if="form.kind !== 'product'" class="custom-product-form-field">
                <span>层级名称</span>
                <input v-model="form.levelLabel" name="customProductNodeLevelLabel" maxlength="64" placeholder="例如：产品系列" />
              </label>
              <label v-else class="custom-product-form-field">
                <span>简称</span>
                <input v-model="form.abbreviation" name="customProductNodeAbbreviation" maxlength="128" />
              </label>
              <label class="custom-product-form-field">
                <span>排序值</span>
                <input v-model.number="form.sortOrder" name="customProductNodeSortOrder" type="number" />
              </label>
            </div>
          </section>

          <section v-if="form.kind === 'product'" class="custom-product-form-section">
            <header class="custom-product-form-section-head"><h3>产品标识</h3></header>
            <div class="custom-product-form-grid">
              <label class="custom-product-form-field">
                <span>型号</span>
                <input v-model="form.model" name="customProductNodeModel" maxlength="128" />
              </label>
              <label class="custom-product-form-field">
                <span>内部编码</span>
                <input v-model="form.internalCode" name="customProductNodeInternalCode" maxlength="128" />
              </label>
              <label class="custom-product-form-field">
                <span>品牌</span>
                <input v-model="form.brand" name="customProductNodeBrand" maxlength="128" />
              </label>
              <label class="custom-product-form-field">
                <span>生命周期</span>
                <input v-model="form.lifecycle" name="customProductNodeLifecycle" maxlength="64" />
              </label>
            </div>
          </section>

          <section v-if="form.kind === 'product'" class="custom-product-form-section">
            <header class="custom-product-form-section-head"><h3>封面与预览</h3></header>
            <div class="custom-product-cover-layout">
              <div class="custom-product-preview" aria-label="产品摘要预览">
                <span>摘要预览</span>
                <div class="custom-product-preview-card">
                  <ProductCatalogCardSummary :product="productPreview" show-status />
                </div>
              </div>
              <div class="custom-product-cover-field" :class="{ 'has-error': coverError }">
                <span>产品封面</span>
                <input
                  ref="coverFileInput"
                  class="custom-product-cover-input"
                  type="file"
                  tabindex="-1"
                  :accept="CUSTOM_PRODUCT_COVER_ACCEPT"
                  aria-label="选择产品封面图片"
                  @change="selectCoverFile"
                />
                <div class="custom-product-cover-actions">
                  <button type="button" class="custom-product-cover-button" :disabled="saving" @click="chooseCover">
                    <ImagePlus :size="15" aria-hidden="true" />
                    {{ formTarget?.hasCover || coverIntent === 'replace' ? "更换封面" : "选择封面" }}
                  </button>
                  <button v-if="coverIntent !== 'keep' || coverError" type="button" class="custom-product-cover-button" :disabled="saving" @click="undoCoverChange">
                    <RotateCcw :size="14" aria-hidden="true" />撤销修改
                  </button>
                  <button v-if="formTarget?.hasCover && coverIntent !== 'remove'" type="button" class="custom-product-cover-button is-danger" :disabled="saving" @click="markCoverForRemoval">
                    <Trash2 :size="14" aria-hidden="true" />移除封面
                  </button>
                </div>
                <strong class="custom-product-cover-summary">{{ coverSummary }}</strong>
                <small>JPEG、PNG、WEBP 或 GIF，最大 30MB</small>
                <p v-if="coverError" class="custom-product-form-field-error" role="alert">{{ coverError }}</p>
              </div>
            </div>
        </section>
      </div>
    </CustomProductFormDialog>

    <CustomProductTreeDialog
      ref="treeFormRef"
      :open="treeFormOpen"
      :tree="treeFormCreate ? null : selectedTree"
      :allow-product-type-edit="maintenanceOnly"
      :saving="saving"
      :error="treeFormError"
      @close="closeTreeForm"
      @submit="submitTreeForm"
    />

    <UnsavedChangesDialog
      :open="formExitConfirmOpen"
      :title="formIsCreate ? `创建${formKindLabel}？` : `保存${formKindLabel}修改？`"
      :message="formIsCreate ? '表单中有未提交的内容。可以创建、放弃草稿或继续填写。' : '当前表单有未保存的修改。保存后关闭，或不保存并关闭。'"
      :cancel-text="formIsCreate ? '继续填写' : '继续编辑'"
      :discard-text="formIsCreate ? '放弃创建' : '不保存'"
      :confirm-text="formIsCreate ? '创建' : '保存'"
      confirm-tone="primary"
      :confirm-disabled="!formValid"
      :busy="saving"
      :z-index="2300"
      @cancel="continueFormEditing"
      @discard="finishCloseForm"
      @confirm="saveFormFromExit"
    />

    <UnsavedChangesDialog
      :open="Boolean(pendingDelete)"
      :title="deleteConfirmTitle"
      :message="deleteConfirmMessage"
      :error-message="pendingDeleteError"
      cancel-text="取消"
      confirm-text="删除"
      confirm-tone="danger"
      :busy="saving"
      fallback-focus-selector=".custom-board-tools-toggle:not([disabled]), .product-directory-filter-root input"
      :z-index="2300"
      @cancel="cancelPendingDelete"
      @confirm="confirmPendingDelete"
    />

    <CustomProductNodeMoveDialog
      :open="Boolean(pendingMove)"
      :tree="pendingMove?.tree"
      :source-node-id="pendingMove?.sourceId"
      :initial-target-id="pendingMove?.initialTargetId"
      :return-focus="pendingMove?.returnFocus"
      :busy="orderSaving"
      :error-message="moveError"
      @cancel="closePendingMove"
      @confirm="confirmNodeMove"
    />
  </section>
</template>

<style scoped>
.custom-tree-workspace.is-maintenance-only { display: contents; }
.custom-tree-workspace { position: relative; display: flex; min-height: 0; flex: 1; flex-direction: column; background-color: var(--pd-canvas-surface-color); background-image: var(--pd-canvas-grid-image); background-size: 20px 20px; }
.custom-text-button { display: inline-flex; min-height: 34px; align-items: center; justify-content: center; gap: 6px; border: 1px solid #ccd3de; border-radius: 4px; background: #fff; padding: 0 11px; color: #344156; font: inherit; font-size: 11px; font-weight: 750; white-space: nowrap; cursor: pointer; transition: border-color .15s ease, background-color .15s ease, color .15s ease; }
.custom-text-button:hover:not(:disabled) { border-color: #93c5fd; background: #f8fbff; color: #246bfe; }
.custom-text-button svg { flex: 0 0 auto; }
.custom-text-button.is-danger { border-color: #fecaca; color: #a23543; }
.custom-text-button.is-danger:hover:not(:disabled) { border-color: #fca5a5; background: #fef2f2; color: #991b1b; }
.custom-board-tools { position: absolute; z-index: 11; top: 12px; left: 12px; display: flex; width: fit-content; max-width: calc(100% - 260px); min-height: 38px; align-items: center; gap: 3px; overflow: hidden; border: 1px solid #cfd4dc; border-radius: 4px; background: #fff; padding: 3px; box-shadow: 0 5px 16px rgb(24 34 50 / 9%); }
.custom-board-tools-toggle { appearance: none; display: inline-flex; width: 34px; height: 34px; flex: 0 0 34px; align-items: center; justify-content: center; border: 1px solid transparent; border-radius: 4px; background: transparent; color: #344156; cursor: pointer; transition: border-color .15s ease, background-color .15s ease, color .15s ease; }
.custom-board-tools-toggle:hover:not(:disabled), .custom-board-tools-toggle[aria-expanded="true"] { border-color: #93c5fd; background: #f8fbff; color: #246bfe; }
.custom-board-tools-toggle:focus-visible { outline: 2px solid #60a5fa; outline-offset: 1px; }
.custom-board-tools-actions { display: flex; min-width: 0; align-items: center; gap: 3px; overflow-x: auto; }
.custom-reference-counts { display: inline-flex; flex: 0 0 auto; align-items: center; gap: 4px; padding: 0 4px; color: #64748b; font-size: 10px; font-variant-numeric: tabular-nums; font-weight: 700; white-space: nowrap; }
.custom-reference-counts span { border: 1px solid #dbe5ef; border-radius: 4px; background: #f8fafc; padding: 4px 6px; }
.custom-board-tools-actions > i { width: 1px; height: 22px; flex: 0 0 auto; background: #dfe3e9; }
.custom-state { display: flex; min-height: 180px; flex: 1; align-items: center; justify-content: center; gap: 8px; padding: 24px; color: var(--pd-canvas-muted-text-color); font-size: 11px; }
.custom-state.is-error { color: var(--pd-canvas-error-text-color); }
.custom-order-error { position: absolute; z-index: 10; right: 12px; bottom: 12px; display: flex; align-items: center; gap: 8px; max-width: min(440px, calc(100% - 24px)); border: 1px solid #fecaca; border-radius: 6px; background: #fff; padding: 8px 10px; color: #b91c1c; font-size: 11px; box-shadow: 0 4px 12px rgb(15 23 42 / 12%); }
.custom-order-error button { flex: 0 0 auto; border: 1px solid currentColor; border-radius: 4px; background: #fff; padding: 4px 7px; color: inherit; cursor: pointer; }
.custom-order-announcement { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.custom-state button { display: inline-flex; align-items: center; gap: 5px; border: 1px solid currentColor; border-radius: 4px; background: #fff; padding: 6px 9px; color: inherit; }

.custom-product-kind-fieldset { min-width: 0; margin: 0; border: 0; padding: 0; }
.custom-product-kind-fieldset > legend { margin: 0 0 6px; padding: 0; color: #475569; font-size: 11px; font-weight: 750; line-height: 16px; }
.custom-product-kind-options { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.custom-product-kind-options label { display: flex; min-height: 42px; align-items: center; gap: 8px; border: 1px solid #dbe5ef; border-radius: 6px; background: #fff; padding: 0 11px; color: #64748b; cursor: pointer; font-size: 12px; font-weight: 700; transition: border-color .15s ease, background-color .15s ease, color .15s ease, box-shadow .15s ease; }
.custom-product-kind-options label:hover { border-color: var(--custom-product-form-selected-border); background: var(--custom-product-form-hover-surface); color: var(--custom-product-form-selected-text); }
.custom-product-kind-options label.is-selected { border-color: var(--custom-product-form-selected-border); background: var(--custom-product-form-selected-surface); color: var(--custom-product-form-selected-text); box-shadow: inset 3px 0 0 var(--custom-product-form-focus-border); }
.custom-product-kind-options input { width: 15px; height: 15px; flex: 0 0 15px; margin: 0; accent-color: var(--custom-product-form-focus-border); }

.custom-product-cover-layout { display: grid; grid-template-columns: minmax(0, 1fr) minmax(250px, .9fr); gap: 16px; align-items: start; }
.custom-product-preview, .custom-product-cover-field { display: flex; min-width: 0; flex-direction: column; gap: 7px; }
.custom-product-preview > span, .custom-product-cover-field > span { color: #475569; font-size: 11px; font-weight: 750; line-height: 16px; }
.custom-product-preview-card { display: flex; min-height: 72px; align-items: center; overflow: hidden; border: 1px solid #dbe5ef; border-radius: 6px; background: #f8fafc; padding: 10px 11px; }
.custom-product-preview-card :deep(.product-catalog-card-summary) { min-width: 0; }
.custom-product-cover-input { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); clip-path: inset(50%); white-space: nowrap; }
.custom-product-cover-actions { display: flex; min-width: 0; flex-wrap: wrap; gap: 7px; }
.custom-product-cover-button { appearance: none; display: inline-flex; min-height: 34px; align-items: center; justify-content: center; gap: 6px; border: 1px solid #dbe5ef; border-radius: 6px; background: #fff; padding: 0 10px; color: #475569; cursor: pointer; font-size: 12px; font-weight: 750; transition: border-color .15s ease, background .15s ease, color .15s ease, box-shadow .15s ease; }
.custom-product-cover-button:hover:not(:disabled) { border-color: #93c5fd; background: #f8fbff; color: #1d4ed8; }
.custom-product-cover-button.is-danger { border-color: #fecaca; background: #fef2f2; color: #b91c1c !important; }
.custom-product-cover-summary { min-width: 0; overflow: hidden; color: #475569; font-size: 11px; font-weight: 700; line-height: 17px; text-overflow: ellipsis; white-space: nowrap; }
.custom-product-cover-field > small { color: #94a3b8; font-size: 10px; font-weight: 600; line-height: 16px; }
.custom-product-cover-field > p { margin: 0; }

button:disabled { cursor: not-allowed; opacity: .55; }
</style>
