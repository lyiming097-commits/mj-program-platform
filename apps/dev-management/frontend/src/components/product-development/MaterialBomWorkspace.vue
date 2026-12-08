<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, useId, watch } from "vue";
import { ChevronDown, ChevronRight, ChevronUp, Link2Off, LoaderCircle, Pencil, Plus, Save, Search, X } from "@lucide/vue";
import { loginSessionIdentityKey, PlatformPickerFrame, PlatformTableFilterMenu } from "@platform-ui";
import { apiGet, apiPatch, apiPost } from "@/api";
import { LOGIN_SESSION_CHANGE_EVENT, loadLoginSession } from "@/session";
import DevManagementLoadingState from "@/components/DevManagementLoadingState.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import MaterialBomPicker from "./MaterialBomPicker.vue";
import {
  STANDARD_BOM_API, STANDARD_BOM_MAX_NODES, bomDraftSnapshot, bomDraftTotals, bomQuantityError, bomTotalText, copyBomTree,
  indexBomTree, isRetiredBomMaterial, newBomNode, serializeBomNodes,
} from "./material-bom-draft.js";

const materialColumns = [
  { key: "materialCode", label: "物料代码", width: 180, search: "搜索物料代码", kind: "code" },
  { key: "materialCategory", label: "物料分类", width: 120, filter: true },
  { key: "supplyType", label: "来源类型", width: 100, filter: true },
  { key: "unit", label: "单位", width: 90 },
  { key: "quantity", label: "基本数量", width: 100, kind: "quantity" },
  { key: "extendedQuantity", label: "合计数量", width: 110, kind: "quantity" },
  { key: "workshopProcess", label: "车间工艺", width: 230, filter: true, kind: "process" },
  { key: "drawingConfirmationStatus", label: "图纸确认", width: 118, confirmation: "drawing" },
  { key: "workshopSampleConfirmationStatus", label: "车间打样确认", width: 138, confirmation: "workshopSample" },
  { key: "newMaterialCode", label: "物料新代码（新BOM系统）", width: 180 },
  { key: "materialFullName", label: "物料全称", width: 180 },
  { key: "materialShortName", label: "物料简称", width: 140 },
  { key: "materialMaterial", label: "材料", width: 150 },
  { key: "netWeight", label: "净重", width: 110, kind: "code" },
  { key: "grossWeight", label: "毛重", width: 110, kind: "code" },
  { key: "timedWorkHours", label: "计时工时（时）", width: 110, kind: "code" },
  { key: "timedWorkPrice", label: "计时工价（元）", width: 110, kind: "code" },
  { key: "pieceWorkHours", label: "计件工时（时）", width: 110, kind: "code" },
  { key: "pieceWorkPrice", label: "计件工价（元）", width: 110, kind: "code" },
];
const fixedColumns = [
  { key: "sequence", label: "序号", width: "var(--bom-sequence-width)", sticky: "bom-sequence" },
  { key: "name", label: "物料名称 / 规格", width: "var(--bom-name-width)", sticky: "bom-name-cell", search: "搜索物料名称或规格" },
];
const actionsColumn = { key: "actions", label: "操作", width: "var(--bom-actions-width)", sticky: "bom-row-actions" };
const filterColumns = materialColumns.filter(column => column.filter);
const emptyFilters = { name: "", materialCode: "", materialCategory: "", supplyType: "", workshopProcess: "" };
const visibleGuideLimit = 4;
const tableControls = "button, a, input, textarea, select, label, [contenteditable], [role=button], [role=combobox]";

const props = defineProps({
  active: Boolean,
  readOnly: Boolean,
  productArchiveId: { type: Number, default: null },
  sessionIdentity: { type: String, required: true },
});
const emit = defineEmits(["notify"]);

const bom = shallowRef(null);
const productRevision = ref("");
const canCreate = ref(false);
const capabilityError = ref("");
const loading = ref(false);
const failure = ref(null);
const summary = ref(false);
const draft = ref(null);
const baseline = ref("");
const saveRequest = shallowRef(null);
const saveError = ref("");
const needsReload = ref(false);
const pickerParent = ref(null);
const pendingUnlinkId = ref(null);
const leaveAction = shallowRef(null);
const filters = reactive({ ...emptyFilters });
const expandedIds = shallowRef(new Set());
const currentId = ref(null);
const scrollRegion = ref(null);
const tableHead = ref(null);
const tableBody = ref(null);
const pathNav = ref(null);
const editButton = ref(null);
const addRootButton = ref(null);
const quantityErrorId = useId();
const unlinkDescriptionId = useId();
const draggingTable = ref(false);
const editing = computed(() => draft.value !== null);
const saving = computed(() => Boolean(saveRequest.value));
const canWrite = computed(() => props.active && !props.readOnly && !loading.value && !failure.value && Boolean(productRevision.value)
  && (bom.value ? bom.value.canEdit === true && Boolean(bom.value.revision) : canCreate.value));
const canChangeDraft = computed(() => editing.value && canWrite.value && !saving.value && !needsReload.value);
const tableLabel = computed(() => summary.value ? "用料汇总" : "标准 BOM 结构");
const visibleColumns = computed(() => summary.value
  ? materialColumns.filter(column => column.key !== "extendedQuantity")
  : materialColumns);
const dataColumns = computed(() => [...fixedColumns, ...visibleColumns.value]);
const tableColumns = computed(() => editing.value ? [...dataColumns.value, actionsColumn] : dataColumns.value);
const tableWidth = computed(() =>
  `calc(var(--bom-sequence-width) + var(--bom-name-width) + ${visibleColumns.value.reduce((width, column) => width + column.width, 0)}px${editing.value ? " + var(--bom-actions-width)" : ""})`);
const nameKeyword = computed(() => normalizeSearch(filters.name.trim()));
const codeKeyword = computed(() => normalizeSearch(filters.materialCode.trim()));
const searching = computed(() => Boolean(nameKeyword.value || codeKeyword.value));
const filtering = computed(() => searching.value || filterColumns.some(column => filters[column.key]));
let controller = null;
let scrollFrame = 0;
let previousScrollTop = 0;
let nextDraftId = 0;
let tableDrag = null;
let suppressTableClick = false;
let loginIdentity = loginSessionIdentityKey(loadLoginSession());

function normalizeSearch(value) {
  return String(value ?? "").toLowerCase();
}

function fieldValues(node, key) {
  const value = node[key];
  return (Array.isArray(value) ? value : [value]).filter(Boolean);
}

function matchesText(node) {
  return (normalizeSearch(node.materialName).includes(nameKeyword.value)
      || normalizeSearch(node.materialSpec).includes(nameKeyword.value))
    && normalizeSearch(node.materialCode).includes(codeKeyword.value);
}

function matchesAttributes(node) {
  return filterColumns.every(({ key }) => !filters[key] || fieldValues(node, key).includes(filters[key]));
}

const tree = computed(() => draft.value ?? bom.value?.treeRows ?? []);
const structureById = computed(() => indexBomTree(tree.value));
const dirty = computed(() => editing.value && bomDraftSnapshot(structureById.value) !== baseline.value);
const quantityErrors = computed(() => {
  const errors = new Map();
  if (editing.value) {
    for (const [id, { node }] of structureById.value) {
      const error = bomQuantityError(node.quantity);
      if (error) errors.set(id, error);
    }
  }
  return errors;
});
const draftTotals = computed(() => bomDraftTotals(structureById.value, quantityErrors.value));
const canAdd = computed(() => canChangeDraft.value && structureById.value.size < STANDARD_BOM_MAX_NODES);
const unlinkCount = computed(() => indexBomTree(structureById.value.get(pendingUnlinkId.value)?.node.children || []).size);

const filterOptions = computed(() => {
  const materials = summary.value ? bom.value?.explodedRows || [] : [...structureById.value.values()].map(entry => entry.node);
  return Object.fromEntries(filterColumns.map(({ key }) => [
    key, [...new Set(materials.flatMap(node => fieldValues(node, key)))],
  ]));
});

function filterTree(nodes, parentMatchesSearch = false) {
  return nodes.flatMap(node => {
    const matched = matchesText(node);
    const inSearch = matched || parentMatchesSearch;
    const children = filterTree(node.children || [], editing.value && inSearch);
    return (inSearch && matchesAttributes(node)) || children.length ? [{ ...node, children, matched }] : [];
  });
}

const rows = computed(() => {
  if (summary.value) {
    return (bom.value?.explodedRows || []).filter(node => matchesText(node) && matchesAttributes(node))
      .map(node => ({ node, matched: searching.value }));
  }
  const visible = [];
  const filtered = filtering.value;
  function visit(nodes, depth = 0, guides = []) {
    nodes.forEach((node, index) => {
      const hasChildren = Boolean(node.children?.length);
      const expanded = hasChildren && (filtered || expandedIds.value.has(String(node.id)));
      const last = index === nodes.length - 1;
      visible.push({ node, depth, guides, hasChildren, expanded, first: index === 0, last, matched: searching.value && node.matched });
      if (expanded) visit(node.children, depth + 1, [...guides, !last].slice(-visibleGuideLimit));
    });
  }
  visit(filtered ? filterTree(tree.value) : tree.value);
  return visible;
});

const currentPath = computed(() => {
  if (summary.value) return [];
  const path = [];
  const active = rows.value.some(row => String(row.node.id) === currentId.value) ? currentId.value : rows.value[0]?.node.id;
  let entry = structureById.value.get(String(active));
  while (entry) {
    path.push(entry.node);
    entry = structureById.value.get(entry.parent);
  }
  return path.reverse();
});

function materialName(node) {
  return node.materialName || node.materialCode || "-";
}

function materialValue(node, column) {
  if (editing.value && column.key === "extendedQuantity") {
    return bomTotalText(draftTotals.value.get(String(node.id)));
  }
  const value = node[column.key];
  if (column.confirmation && !value) {
    const prefix = column.confirmation;
    if (node[`${prefix}ConfirmationExpired`]) return "已过期";
    return node[`${prefix}Confirmed`] ? "已确认" : "未确认";
  }
  return value == null || value === "" ? "-" : String(value);
}

function toggleNode(id) {
  const key = String(id);
  currentId.value = key;
  const ids = new Set(expandedIds.value);
  if (ids.has(key)) ids.delete(key);
  else ids.add(key);
  expandedIds.value = ids;
}

function syncCurrentRow() {
  scrollFrame = 0;
  if (!tableHead.value || !tableBody.value) return;
  const cutoff = tableHead.value.getBoundingClientRect().bottom + 1;
  const row = [...tableBody.value.rows].find(entry =>
    entry.dataset.bomRowId && entry.getBoundingClientRect().bottom > cutoff);
  if (row) currentId.value = row.dataset.bomRowId;
}

function updateCurrentRow() {
  const scroller = scrollRegion.value;
  if (!scroller || summary.value || scroller.scrollTop === previousScrollTop) return;
  previousScrollTop = scroller.scrollTop;
  if (!scrollFrame) scrollFrame = requestAnimationFrame(syncCurrentRow);
}

function rowElement(id) {
  if (id == null) return null;
  return tableBody.value?.querySelector(`[data-bom-row-id="${CSS.escape(String(id))}"]`);
}

function locateRow(id) {
  const scroller = scrollRegion.value;
  const row = rowElement(id);
  if (!scroller || !row || !tableHead.value) return;
  scroller.scrollTop += row.getBoundingClientRect().top - tableHead.value.getBoundingClientRect().bottom;
  previousScrollTop = scroller.scrollTop;
  currentId.value = String(id);
}

function startTableDrag(event) {
  suppressTableClick = false;
  if (event.pointerType !== "mouse" || event.button !== 0 || event.target.closest(tableControls)) return;
  const table = event.currentTarget;
  if (!event.target.closest("table") || table.scrollWidth <= table.clientWidth) return;
  tableDrag = { pointerId: event.pointerId, x: event.clientX, scrollLeft: table.scrollLeft };
}

function moveTableDrag(event) {
  if (event.pointerId !== tableDrag?.pointerId) return;
  const delta = event.clientX - tableDrag.x;
  const table = event.currentTarget;
  if (!draggingTable.value) {
    if (Math.abs(delta) < 6) return;
    draggingTable.value = true;
    suppressTableClick = true;
    table.setPointerCapture(event.pointerId);
    window.getSelection()?.removeAllRanges();
  }
  event.preventDefault();
  table.scrollLeft = tableDrag.scrollLeft - delta;
}

function endTableDrag(event) {
  if (event && event.pointerId !== tableDrag?.pointerId) return;
  tableDrag = null;
  draggingTable.value = false;
}

function captureTableClick(event) {
  if (!suppressTableClick || event.detail === 0) return;
  suppressTableClick = false;
  event.preventDefault();
  event.stopPropagation();
}

function scrollTableWithKeyboard(event) {
  if (event.target !== event.currentTarget || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault();
  event.currentTarget.scrollLeft += event.key === "ArrowRight" ? 120 : -120;
}

function clearSearch(key, event) {
  filters[key] = "";
  event.currentTarget.parentElement.querySelector("input")?.focus({ preventScroll: true });
}

watch(currentPath, async () => {
  await nextTick();
  if (pathNav.value) pathNav.value.scrollLeft = pathNav.value.scrollWidth;
});
watch(() => [summary.value, ...Object.values(filters)], () => {
  if (scrollRegion.value) scrollRegion.value.scrollTop = 0;
  currentId.value = null;
}, { flush: "post" });

function validBom(data, productId) {
  return data?.ok === true && (data.item === null || (
    Number(data.item?.productId) === productId && Array.isArray(data.item?.treeRows) && Array.isArray(data.item?.explodedRows)
  ));
}

async function loadBom(productId, signal) {
  const data = await apiGet(STANDARD_BOM_API, { productId }, { signal, overallTimeoutMs: 20000 });
  if (!validBom(data, productId)) throw new Error("物料管理返回的 BOM 数据不可用");
  return data;
}

function applyBom(data) {
  bom.value = data.item;
  productRevision.value = String(data.productRevision || "");
}

function readFailure(error) {
  const message = {
    401: "登录已失效，请重新登录后查看 BOM",
    403: "当前账号没有该产品的 BOM 查看权限",
    404: "物料管理中找不到该产品",
  }[error?.status];
  return { message: message || "物料管理暂时无法提供 BOM，请稍后重试", retryable: !message };
}

async function refresh() {
  const { productArchiveId: productId, sessionIdentity } = props;
  if (!props.active || !productId || controller || editing.value) return;

  const request = new AbortController();
  const current = () => controller === request && props.active
    && props.productArchiveId === productId && props.sessionIdentity === sessionIdentity;
  controller = request;
  bom.value = null;
  productRevision.value = "";
  canCreate.value = false;
  capabilityError.value = "";
  currentId.value = null;
  previousScrollTop = 0;
  failure.value = null;
  loading.value = true;
  try {
    const data = await loadBom(productId, request.signal);
    if (!current()) return;
    applyBom(data);
    if (data.item === null && Number(data.product?.id) === productId && productRevision.value) {
      try {
        const capabilities = await apiGet("/api/material-management/bom-module/capabilities/", null, {
          signal: request.signal, overallTimeoutMs: 20000,
        });
        if (!current()) return;
        if (capabilities?.ok !== true) throw new Error("BOM 权限数据不可用");
        canCreate.value = capabilities.canMaintain === true;
      } catch {
        if (current()) capabilityError.value = "暂时无法确认 BOM 维护权限，请重试";
      }
    }
  } catch (error) {
    if (current()) failure.value = readFailure(error);
  } finally {
    if (controller === request) {
      controller = null;
      loading.value = false;
    }
  }
}

function startEditing() {
  if (!canWrite.value || editing.value || saving.value) return;
  draft.value = copyBomTree(bom.value?.treeRows || []);
  baseline.value = bomDraftSnapshot(structureById.value);
  summary.value = false;
  nextTick(() => addRootButton.value?.focus({ preventScroll: true }));
}

function finishEditing() {
  draft.value = null;
  baseline.value = "";
  saveError.value = "";
  needsReload.value = false;
  pendingUnlinkId.value = null;
  pickerParent.value = null;
}

function hasPendingChanges() {
  return dirty.value || saving.value || Boolean(leaveAction.value);
}

function requestLeave(action) {
  if (saving.value) {
    emit("notify", "BOM 正在保存，请等待完成后再离开");
    return true;
  }
  if (leaveAction.value) return true;
  if (!dirty.value) {
    if (editing.value) finishEditing();
    return false;
  }
  pendingUnlinkId.value = null;
  leaveAction.value = action;
  pickerParent.value = null;
  return true;
}

function runAfterLeaving(action) {
  if (!requestLeave(action)) action();
}

function confirmLeave() {
  const action = leaveAction.value;
  leaveAction.value = null;
  finishEditing();
  action?.();
}

function cancelEditing() {
  runAfterLeaving(() => nextTick(() => editButton.value?.focus({ preventScroll: true })));
}

function requestRefresh() {
  runAfterLeaving(() => void refresh());
}

function openMaterialPicker(parent = "") {
  if (canAdd.value) pickerParent.value = String(parent);
}

function addMaterial(material) {
  const parentId = pickerParent.value;
  if (!canAdd.value || parentId === null) return;
  const parent = structureById.value.get(parentId)?.node;
  if (parentId && !parent) return;
  const node = newBomNode(material, `new-${++nextDraftId}`);
  const siblings = parent ? parent.children : draft.value;
  const firstRetired = siblings.findIndex(isRetiredBomMaterial);
  siblings.splice(firstRetired < 0 ? siblings.length : firstRetired, 0, node);
  if (parent) expandedIds.value = new Set([...expandedIds.value, parentId]);
  pickerParent.value = null;
}

function siblingDestination(entry, direction) {
  const neighbor = entry.siblings[entry.position + direction];
  return neighbor && isRetiredBomMaterial(neighbor) === isRetiredBomMaterial(entry.node) ? entry.position + direction : -1;
}

function canMoveNode(id, direction) {
  const entry = structureById.value.get(String(id));
  return canChangeDraft.value && entry && siblingDestination(entry, direction) >= 0;
}

function moveNode(id, direction) {
  if (!canMoveNode(id, direction)) return;
  const entry = structureById.value.get(String(id));
  const destination = siblingDestination(entry, direction);
  entry.siblings.splice(entry.position, 1);
  entry.siblings.splice(destination, 0, entry.node);
  currentId.value = String(id);
}

function beginUnlink(id) {
  if (!canChangeDraft.value) return;
  const key = String(id);
  pendingUnlinkId.value = key;
  nextTick(() => {
    if (pendingUnlinkId.value === key) rowElement(key)?.querySelector(".bom-unlink-cancel")?.focus({ preventScroll: true });
  });
}

function cancelUnlink(restoreFocus = false) {
  const id = pendingUnlinkId.value;
  pendingUnlinkId.value = null;
  if (restoreFocus) nextTick(() => rowElement(id)?.querySelector(".bom-unlink")?.focus({ preventScroll: true }));
}

function dismissUnlinkOutside(event) {
  if (pendingUnlinkId.value === null || event.target.closest?.(".bom-unlink-confirm")) return;
  cancelUnlink();
}

function confirmUnlink(id) {
  if (pendingUnlinkId.value !== String(id)) return;
  const entry = structureById.value.get(pendingUnlinkId.value);
  cancelUnlink();
  if (!canChangeDraft.value || !entry) return;
  const focusId = entry.parent ?? entry.siblings[entry.position + 1]?.id ?? entry.siblings[entry.position - 1]?.id;
  entry.siblings.splice(entry.position, 1);
  currentId.value = focusId == null ? null : String(focusId);
  nextTick(() => {
    const focusTarget = rowElement(focusId)?.querySelector(".bom-material-copy") ?? addRootButton.value;
    focusTarget?.focus({ preventScroll: true });
  });
}

function updateQuantity(id, value) {
  const entry = structureById.value.get(String(id));
  if (canChangeDraft.value && entry) {
    entry.node.quantity = value;
    saveError.value = "";
  }
}

async function focusInvalidQuantity(id) {
  if (!rows.value.some(row => String(row.node.id) === id)) {
    Object.assign(filters, emptyFilters);
    const expanded = new Set(expandedIds.value);
    for (let parent = structureById.value.get(id)?.parent; parent; parent = structureById.value.get(parent)?.parent) {
      expanded.add(parent);
    }
    expandedIds.value = expanded;
  }
  await nextTick();
  const input = rowElement(id)?.querySelector(".bom-quantity-input");
  input?.scrollIntoView({ block: "nearest", inline: "center" });
  input?.focus({ preventScroll: true });
}

async function save() {
  if (!canChangeDraft.value || !dirty.value) return;
  cancelUnlink();
  saveError.value = "";
  const invalidId = quantityErrors.value.keys().next().value;
  if (invalidId) {
    saveError.value = "请修正表格中标出的基本数量";
    void focusInvalidQuantity(invalidId);
    return;
  }

  const { productArchiveId: productId, sessionIdentity } = props;
  const request = new AbortController();
  const current = () => saveRequest.value === request && props.active
    && props.productArchiveId === productId && props.sessionIdentity === sessionIdentity;
  const previous = [...structureById.value];
  const revision = bom.value?.revision;
  const payload = { productId, productRevision: productRevision.value, nodes: serializeBomNodes(structureById.value) };
  const options = { signal: request.signal, overallTimeoutMs: 60000 };
  let savedSuccessfully = false;
  saveRequest.value = request;
  try {
    const data = revision
      ? await apiPatch(STANDARD_BOM_API, { ...payload, revision }, options)
      : await apiPost(STANDARD_BOM_API, payload, options);
    if (!current()) return;
    if (!validBom(data, productId) || !data.item?.revision || !data.productRevision) {
      needsReload.value = true;
      saveError.value = "无法确认保存结果，请刷新核对物料管理中的 BOM";
      return;
    }
    const saved = [...indexBomTree(data.item.treeRows)];
    expandedIds.value = new Set(saved.filter(([, { node }], index) => {
      const before = previous[index];
      return before?.[1].node.materialId === node.materialId && expandedIds.value.has(before[0]);
    }).map(([id]) => id));
    const focusIndex = previous.findIndex(([id]) => id === currentId.value);
    currentId.value = saved[focusIndex]?.[0] ?? null;
    applyBom(data);
    finishEditing();
    savedSuccessfully = true;
  } catch (error) {
    if (!current()) return;
    if (error.status === 409) {
      needsReload.value = true;
      saveError.value = error.message || "BOM、产品或物料已更新，请刷新核对后重新编辑";
    } else if ([401, 403, 404].includes(error.status)) {
      needsReload.value = true;
      saveError.value = "当前无法维护该产品的 BOM，请刷新核对权限";
      canCreate.value = false;
      if (bom.value) bom.value = { ...bom.value, canEdit: false };
      try {
        await loadBom(productId, request.signal);
      } catch (readError) {
        if (!current()) return;
        if ([401, 403, 404].includes(readError.status)) {
          bom.value = null;
          productRevision.value = "";
          canCreate.value = false;
          finishEditing();
          failure.value = readFailure(readError);
        }
      }
    } else if (!error.status) {
      needsReload.value = true;
      saveError.value = "无法确认本次保存结果，请刷新核对物料管理中的 BOM";
    } else {
      saveError.value = error.message || "BOM 保存失败，请重试";
    }
  } finally {
    if (saveRequest.value === request) {
      saveRequest.value = null;
      if (savedSuccessfully) nextTick(() => editButton.value?.focus({ preventScroll: true }));
    }
  }
}

function resetContext() {
  endTableDrag();
  controller?.abort();
  controller = null;
  saveRequest.value?.abort();
  saveRequest.value = null;
  finishEditing();
  leaveAction.value = null;
  bom.value = null;
  productRevision.value = "";
  canCreate.value = false;
  capabilityError.value = "";
  failure.value = null;
  loading.value = false;
}

watch([() => props.active, () => props.productArchiveId, () => props.sessionIdentity], () => {
  resetContext();
  expandedIds.value = new Set();
  Object.assign(filters, emptyFilters);
  currentId.value = null;
  summary.value = false;
  void refresh();
}, { immediate: true });

function handleLoginIdentityChange() {
  const nextIdentity = loginSessionIdentityKey(loadLoginSession());
  if (nextIdentity === loginIdentity) return;
  loginIdentity = nextIdentity;
  resetContext();
}

onMounted(() => {
  // Clear the old editor before the app handles a session that has already changed.
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleLoginIdentityChange, true);
  document.addEventListener("pointerdown", dismissUnlinkOutside, true);
  document.addEventListener("focusin", dismissUnlinkOutside, true);
});
onBeforeUnmount(() => {
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleLoginIdentityChange, true);
  document.removeEventListener("pointerdown", dismissUnlinkOutside, true);
  document.removeEventListener("focusin", dismissUnlinkOutside, true);
  cancelAnimationFrame(scrollFrame);
  resetContext();
});
defineExpose({ refresh, hasPendingChanges, requestLeave });
</script>

<template>
  <div class="bom-workspace" :class="{ 'bom-editing': editing }" :aria-busy="loading || saving">
    <div v-if="productArchiveId && (bom || editing || canWrite)" class="bom-toolbar">
      <div v-if="bom" class="bom-view-options" role="group" aria-label="BOM 查看方式">
        <button type="button" :aria-pressed="!summary" @click="summary = false">BOM结构</button>
        <button type="button" :aria-pressed="summary" :disabled="editing" @click="summary = true">用料汇总</button>
      </div>
      <div v-if="editing || canWrite" class="bom-toolbar-actions">
        <template v-if="editing">
          <button type="button" class="bom-secondary" :disabled="saving" @click="cancelEditing">
            <X :size="14" aria-hidden="true" />取消
          </button>
          <button type="button" class="bom-primary bom-save" :disabled="!canChangeDraft || !dirty" @click="save">
            <LoaderCircle v-if="saving" :size="14" class="animate-spin" aria-hidden="true" />
            <Save v-else :size="14" aria-hidden="true" />{{ saving ? "保存中…" : "保存" }}
          </button>
        </template>
        <button v-else ref="editButton" type="button" class="bom-primary" :disabled="saving" @click="startEditing">
          <Pencil v-if="bom" :size="14" aria-hidden="true" /><Plus v-else :size="14" aria-hidden="true" />{{ bom ? "编辑" : "新建 BOM" }}
        </button>
      </div>
    </div>
    <div v-if="saveError || capabilityError" class="bom-edit-error" role="alert">
      <span>{{ saveError || capabilityError }}</span>
      <button v-if="needsReload || capabilityError" type="button" class="bom-retry" :disabled="saving" @click="requestRefresh">
        {{ needsReload ? "刷新 BOM" : "重试" }}
      </button>
    </div>
    <div v-else-if="editing && structureById.size >= STANDARD_BOM_MAX_NODES" class="bom-edit-notice" role="status">
      单个标准 BOM 最多 {{ STANDARD_BOM_MAX_NODES }} 个节点
    </div>
    <div v-if="!productArchiveId" class="bom-empty" role="status">请从产品档案选择产品查看 BOM</div>
    <DevManagementLoadingState v-else-if="loading" active label="正在从物料管理读取 BOM…" />
    <div v-else-if="failure" class="bom-empty" role="alert">
      <span>{{ failure.message }}</span>
      <button v-if="failure.retryable" type="button" class="bom-retry" @click="requestRefresh">重试</button>
    </div>
    <div v-else-if="!bom && !editing" class="bom-empty" role="status">当前产品暂无标准 BOM</div>
    <template v-else>
      <div v-if="!summary" class="bom-current">
        <span>当前</span>
        <nav ref="pathNav" class="bom-path" aria-label="当前 BOM 路径">
          <template v-for="(node, index) in currentPath" :key="node.id">
            <ChevronRight v-if="index" :size="14" aria-hidden="true" />
            <button type="button" :aria-current="index === currentPath.length - 1 ? 'location' : undefined"
              :title="materialName(node)" @click="locateRow(node.id)">
              {{ materialName(node) }}
            </button>
          </template>
          <span v-if="!currentPath.length">暂无节点</span>
        </nav>
      </div>
      <div ref="scrollRegion" class="bom-table-scroll" :class="{ 'bom-table-dragging': draggingTable }" tabindex="0" role="region"
        :aria-label="`${tableLabel}表格`" @scroll.passive="updateCurrentRow" @keydown="scrollTableWithKeyboard"
        @pointerdown="startTableDrag" @pointermove="moveTableDrag" @pointerup="endTableDrag" @pointerleave="endTableDrag"
        @pointercancel="endTableDrag" @lostpointercapture="endTableDrag" @click.capture="captureTableClick">
        <table class="bom-table" :aria-label="tableLabel" :style="{ width: tableWidth }">
          <colgroup>
            <col v-for="column in tableColumns" :key="column.key"
              :style="{ width: typeof column.width === 'number' ? `${column.width}px` : column.width }" />
          </colgroup>
          <thead ref="tableHead">
            <tr>
              <th v-for="column in tableColumns" :key="column.key" scope="col" :class="column.sticky">
                {{ summary && column.key === "quantity" ? "汇总数量" : column.label }}
              </th>
            </tr>
            <tr class="bom-filter-row">
              <td v-for="column in dataColumns" :key="column.key" :class="column.sticky">
                <PlatformPickerFrame v-if="column.search" class="bom-search" size="compact" :selected="Boolean(filters[column.key])">
                  <Search :size="14" aria-hidden="true" />
                  <input v-model="filters[column.key]" type="search" :aria-label="column.search" :placeholder="column.search"
                    @keydown.esc.stop="filters[column.key] = ''" />
                  <button v-if="filters[column.key]" type="button" class="bom-search-clear" :aria-label="`清空${column.search}`"
                    @click="clearSearch(column.key, $event)">
                    <X :size="14" aria-hidden="true" />
                  </button>
                </PlatformPickerFrame>
                <PlatformTableFilterMenu v-else-if="column.filter" v-model="filters[column.key]"
                  class="bom-filter" :options="filterOptions[column.key]" size="compact" placeholder="筛选"
                  :search-placeholder="`搜索${column.label}`" :aria-label="`${column.label}筛选`"
                  searchable commit-on-select menu-width="176" />
              </td>
              <td v-if="editing" class="bom-row-actions">
                <button ref="addRootButton" type="button" class="bom-primary bom-add-root" :disabled="!canAdd" @click="openMaterialPicker()">
                  <Plus :size="14" aria-hidden="true" />新增顶层
                </button>
              </td>
            </tr>
          </thead>
          <tbody ref="tableBody">
            <tr v-for="(row, index) in rows" :key="summary ? row.node.materialId : row.node.id"
              :class="{ 'bom-assembly': row.hasChildren, 'bom-match': row.matched, 'bom-unlink-pending': pendingUnlinkId === String(row.node.id) }"
              :data-bom-row-id="summary ? undefined : row.node.id"
              @click="!summary && (currentId = String(row.node.id))">
              <td class="bom-sequence">{{ index + 1 }}</td>
              <th scope="row" class="bom-name-cell" :aria-label="materialName(row.node)">
                <div class="bom-outline">
                  <template v-if="!summary">
                    <span v-for="(continued, guideIndex) in row.guides" :key="guideIndex" class="bom-guide"
                      :class="{ 'bom-guide-continued': continued }" aria-hidden="true"></span>
                    <span class="bom-branch" :class="{ 'bom-branch-first': row.first && !row.depth, 'bom-branch-last': row.last }">
                      <button v-if="row.hasChildren && !filtering" type="button" class="bom-node-toggle"
                        :aria-expanded="row.expanded" :aria-label="`${row.expanded ? '折叠' : '展开'} ${materialName(row.node)}`"
                        @click.stop="toggleNode(row.node.id)">
                        <ChevronDown v-if="row.expanded" :size="14" aria-hidden="true" />
                        <ChevronRight v-else :size="14" aria-hidden="true" />
                      </button>
                      <ChevronDown v-else-if="row.expanded" :size="14" class="bom-expanded-icon" aria-hidden="true" />
                    </span>
                    <span class="bom-level" :title="`第 ${row.depth + 1} 级`">{{ row.depth + 1 }}</span>
                  </template>
                  <button v-if="!summary" type="button" class="bom-material-copy" :title="row.node.pathText || materialName(row.node)"
                    :aria-label="`选中 ${materialName(row.node)}`" @click.stop="currentId = String(row.node.id)">
                    <span class="bom-material-name">{{ materialName(row.node) }}</span>
                    <span class="bom-material-spec">{{ row.node.materialSpec || "-" }}<span v-if="isRetiredBomMaterial(row.node)" class="bom-retired">废弃</span></span>
                  </button>
                  <div v-else class="bom-material-copy">
                    <span class="bom-material-name" :title="materialName(row.node)">{{ materialName(row.node) }}</span>
                    <span class="bom-material-spec" :title="row.node.materialSpec">{{ row.node.materialSpec || "-" }}</span>
                  </div>
                </div>
              </th>
              <td v-for="column in visibleColumns" :key="column.key"
                :class="[column.kind === 'quantity' ? 'bom-quantity' : '', column.kind === 'code' ? 'bom-code' : '',
                  editing && column.key === 'quantity' ? 'bom-quantity-cell' : '']">
                <template v-if="editing && column.key === 'quantity'">
                  <input class="bom-quantity-input" type="text" inputmode="decimal" :value="row.node.quantity" :disabled="!canChangeDraft"
                    :aria-label="`${materialName(row.node)}的基本数量`" :aria-invalid="quantityErrors.has(String(row.node.id)) || undefined"
                    :aria-describedby="quantityErrors.has(String(row.node.id)) ? `${quantityErrorId}-${row.node.id}` : undefined"
                    @input="updateQuantity(row.node.id, $event.target.value)" />
                  <small v-if="quantityErrors.has(String(row.node.id))" :id="`${quantityErrorId}-${row.node.id}`" class="bom-quantity-error">
                    {{ quantityErrors.get(String(row.node.id)) }}
                  </small>
                </template>
                <div v-else-if="column.kind === 'process' && fieldValues(row.node, column.key).length"
                  class="bom-processes" :title="fieldValues(row.node, column.key).join(' → ')">
                  <template v-for="(process, processIndex) in fieldValues(row.node, column.key)" :key="processIndex">
                    <span v-if="processIndex" class="bom-process-separator" aria-hidden="true">→</span>
                    <span class="bom-process">{{ process }}</span>
                  </template>
                </div>
                <span v-else-if="column.confirmation" class="bom-confirmation" :data-status="materialValue(row.node, column)"
                  :title="row.node[`${column.confirmation}ConfirmedBy`] || undefined">
                  {{ materialValue(row.node, column) }}
                </span>
                <span v-else class="bom-cell-text" :title="materialValue(row.node, column)">{{ materialValue(row.node, column) }}</span>
              </td>
              <td v-if="editing" class="bom-row-actions">
                <div v-if="pendingUnlinkId === String(row.node.id)" class="bom-unlink-confirm"
                  @click.stop @keydown.esc.stop.prevent="cancelUnlink(true)">
                  <div>
                    <button type="button" class="bom-inline-unlink" :aria-label="`确认解绑 ${materialName(row.node)}`"
                      :aria-describedby="unlinkCount ? unlinkDescriptionId : undefined" :disabled="!canChangeDraft"
                      @click="confirmUnlink(row.node.id)">解绑</button>
                    <button type="button" class="bom-unlink-cancel" :aria-describedby="unlinkCount ? unlinkDescriptionId : undefined"
                      @click="cancelUnlink(true)">取消</button>
                  </div>
                  <small v-if="unlinkCount" :id="unlinkDescriptionId">含 {{ unlinkCount }} 个下级节点</small>
                </div>
                <div v-else class="bom-row-controls">
                  <button type="button" :aria-label="`为 ${materialName(row.node)} 新增下级`" title="新增下级"
                    :disabled="!canAdd" @click.stop="openMaterialPicker(row.node.id)"><Plus :size="14" aria-hidden="true" /></button>
                  <div class="bom-reorder-control" role="group" aria-label="调整顺序">
                    <button type="button" :aria-label="`上移 ${materialName(row.node)}`" title="上移"
                      :disabled="!canMoveNode(row.node.id, -1)" @click.stop="moveNode(row.node.id, -1)"><ChevronUp :size="12" aria-hidden="true" /></button>
                    <button type="button" :aria-label="`下移 ${materialName(row.node)}`" title="下移"
                      :disabled="!canMoveNode(row.node.id, 1)" @click.stop="moveNode(row.node.id, 1)"><ChevronDown :size="12" aria-hidden="true" /></button>
                  </div>
                  <button type="button" class="bom-unlink" :aria-label="`解绑 ${materialName(row.node)}`" title="解绑"
                    :disabled="!canChangeDraft" @click.stop="beginUnlink(row.node.id)"><Link2Off :size="14" aria-hidden="true" /></button>
                </div>
              </td>
            </tr>
            <tr v-if="!rows.length">
              <td :colspan="tableColumns.length" class="bom-empty-row">
                <div class="bom-empty-results">
                  <span role="status">{{ filtering ? "没有匹配的物料" : "当前 BOM 暂无用料" }}</span>
                  <button v-if="filtering" type="button" class="bom-retry" @click="Object.assign(filters, emptyFilters)">清空筛选</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </div>
  <MaterialBomPicker :open="pickerParent !== null" :child="Boolean(pickerParent)" :restore-focus="!leaveAction"
    @close="pickerParent = null" @select="addMaterial" />
  <UnsavedChangesDialog :open="Boolean(leaveAction)" message="当前 BOM 结构尚未保存，放弃后本次修改不会保留。"
    fallback-focus-selector=".bom-add-root" appearance="dev-management" @cancel="leaveAction = null" @confirm="confirmLeave" />
</template>

<style scoped src="./material-bom-workspace.css"></style>
