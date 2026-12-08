<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  AlertTriangle,
  ArrowRight,
  Boxes,
  Check,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Download,
  FileSpreadsheet,
  GitBranch,
  Link2Off,
  LoaderCircle,
  Pencil,
  Plus,
  RefreshCw,
  Save,
  Search,
  Upload,
  X,
} from "@lucide/vue";

import { apiFetchRaw, apiGet, apiPatch, apiPost, apiUpload } from "@/api";
import ProductArchiveBomCurrentPath from "./ProductArchiveBomCurrentPath_web.vue";
import ProductArchiveTableFilterMenu from "./ProductArchiveTableFilterMenu_web.vue";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";
import { vFloatingLayer } from "./floatingLayerDirective";

const PRODUCTS_API = "/api/material-management/products/";
const MATERIALS_API = "/api/material-management/base-bom/";
const STANDARD_BOM_API = "/api/material-management/standard-bom/";
const STANDARD_BOM_EXPORT_API = "/api/material-management/standard-bom/export/";
const STANDARD_BOM_IMPORT_TEMPLATE_API = "/api/material-management/standard-bom/import-template/";
const STANDARD_BOM_IMPORT_API = "/api/material-management/standard-bom/import/";
const DEFAULT_PRODUCT_DOMAIN = "自制设备";
const MATERIAL_CATEGORY_OPTIONS = ["组件", "零件", "原材料"];
const WORKSHOP_PROCESS_OPTIONS = ["钣金下料", "钣金折弯", "钣金五金", "钣金焊接", "钣金喷塑", "木工", "装配"];
const LEGACY_WORKSHOP_PROCESS_ALIASES = { 钣金激光: "钣金下料", 喷塑: "钣金喷塑" };
const BOM_CONFIRMATION_FIELDS = [
  { prefix: "drawing", label: "图纸确认", confirmedKey: "drawingConfirmed" },
  { prefix: "workshopSample", label: "车间打样确认", confirmedKey: "workshopSampleConfirmed" },
];
const PRODUCT_PAGE_SIZE = 20;
const PRODUCT_LOAD_MORE_THRESHOLD = 180;
const TREE_SEQUENCE_COLUMN_WIDTH = 56;
const TREE_STRUCTURE_COLUMN_WIDTH = 360;
const TREE_MATERIAL_CODE_COLUMN_WIDTH = 180;
const TREE_TRAILING_COLUMNS_WIDTH = 2316;
const context = useProductArchiveWorkspaceContext();
const products = ref([]);
const productDirectory = ref([]);
const productsLoading = ref(false);
const productsError = ref("");
const productsPage = ref(0);
const productsTotal = ref(0);
const productsTotalPages = ref(1);
const productImageErrorModes = reactive({});
const productSearch = ref("");
const productListScroll = ref(null);
const productFilters = reactive({ productDomain: DEFAULT_PRODUCT_DOMAIN, levelTwo: "", category: "", levelFour: "" });
const selectedProductId = ref("");
const productRevision = ref("");
const bomLoading = ref(false);
const bomExporting = ref(false);
const bomError = ref("");
const currentBom = ref(null);
const editing = ref(false);
const draftNodes = ref([]);
const draftSnapshot = ref("");
const expandedNodeIds = ref(new Set());
const treeSearch = ref("");
const treeCodeSearch = ref("");
const treeMaterialCategoryFilter = ref("");
const treeSupplyTypeFilter = ref("");
const treeWorkshopProcessFilter = ref("");
const searchExpandedNodeIds = ref(new Set());
const focusedNodeId = ref("");
const pendingUnlinkNodeId = ref("");
const saveState = ref("idle");
const materialPicker = reactive({ open: false, parentClientId: "", keyword: "", loading: false, error: "", rows: [] });
const materialSearchInput = ref(null);
const importFileInput = ref(null);
const importScrollContainer = ref(null);
const importFileStage = ref(null);
const importPreviewStage = ref(null);
const importActiveStage = ref(1);
const treeScrollContainer = ref(null);
const bomCurrentPath = ref(null);
const importState = reactive({
  open: false,
  productId: "",
  file: null,
  dragging: false,
  preview: null,
  error: "",
  previewLoading: false,
  saving: false,
  productRevision: "",
  bomRevision: "",
});

let productRequestSequence = 0;
let productReloadTimer = 0;
let productFilterReloadEnabled = false;
let bomRequestSequence = 0;
let materialRequestSequence = 0;
let importPreviewRequestSequence = 0;
let materialSearchTimer = 0;
let temporaryNodeSequence = 0;
let savedStateTimer = 0;
let treePathFrame = 0;
let treePathScrollTop = -1;
let activeTreeNodeId = "";
let loadedBomProductId = "";

const canManage = computed(() => Boolean(context.canManageBaseBomManagement?.value));

function normalizeKeyword(value) {
  return String(value || "").trim().toLowerCase();
}

function displayMaterialValue(value) {
  return value === null || value === undefined || String(value) === "" ? "-" : String(value);
}

function normalizeConfirmationFlag(value) {
  if (value === true || value === 1) return true;
  return ["1", "true", "yes", "y", "on"].includes(String(value || "").trim().toLowerCase());
}

function formatConfirmationDate(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "-";
  const pad = number => String(number).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function confirmationStatus(row, prefix) {
  const confirmedKey = `${prefix}Confirmed`;
  const confirmedAt = row?.[`${prefix}ConfirmedAt`];
  const expiresAt = row?.[`${prefix}ConfirmationExpiresAt`];
  const expiresTime = expiresAt ? Date.parse(expiresAt) : NaN;
  if (row?.[`${prefix}ConfirmationExpired`] || (
    normalizeConfirmationFlag(row?.[confirmedKey])
    && confirmedAt
    && Number.isFinite(expiresTime)
    && expiresTime <= Date.now()
  )) return "已过期";
  return normalizeConfirmationFlag(row?.[confirmedKey])
    ? "已确认"
    : (row?.[`${prefix}ConfirmationStatus`] || "未确认");
}

function confirmationStatusClass(status) {
  if (status === "已确认") return "border-emerald-200 bg-emerald-50 text-emerald-700";
  if (status === "已过期") return "border-amber-200 bg-amber-50 text-amber-700";
  return "border-slate-200 bg-slate-50 text-slate-500";
}

function confirmationStatusTitle(row, prefix) {
  const status = confirmationStatus(row, prefix);
  const details = [status];
  const expiresAt = row?.[`${prefix}ConfirmationExpiresAt`];
  const confirmedBy = row?.[`${prefix}ConfirmedBy`];
  if (expiresAt) details.push(`${status === "已过期" ? "过期于" : "有效期至"} ${formatConfirmationDate(expiresAt)}`);
  if (confirmedBy) details.push(`确认人：${confirmedBy}`);
  return details.join(" · ");
}

function uniqueTextOptions(values = []) {
  return [...new Set(values.map(value => String(value || "").trim()).filter(value => value && value !== "未分类"))];
}

function normalizeWorkshopProcesses(value) {
  const rawValues = Array.isArray(value)
    ? value
    : String(value || "").replaceAll("->", "→").split("→");
  const result = [];
  rawValues.forEach(rawValue => {
    const normalized = LEGACY_WORKSHOP_PROCESS_ALIASES[String(rawValue || "").trim()] || String(rawValue || "").trim();
    if (WORKSHOP_PROCESS_OPTIONS.includes(normalized) && !result.includes(normalized)) result.push(normalized);
  });
  return result;
}

function workshopProcessText(value) {
  return normalizeWorkshopProcesses(value).join(" → ");
}

function normalizeProduct(item = {}) {
  const id = String(item.id || "").trim();
  const kingdeeCode = String(item.kingdeeCode || item.kingdee_code || "").trim();
  return {
    ...item,
    id,
    kingdeeCode,
    name: String(item.name || ""),
    shortName: String(item.shortName || ""),
    model: String(item.model || ""),
    productDomain: String(item.productDomain || ""),
    levelTwo: String(item.levelTwo || ""),
    category: String(item.category || ""),
    levelFour: String(item.levelFour || item.level_four || ""),
    imageData: String(item.imageData || ""),
    imageThumb: String(item.imageThumb || ""),
    imageTone: String(item.imageTone || "#f8fafc"),
    revision: String(item.revision || ""),
  };
}

function normalizeMaterial(item = {}) {
  const deleted = Boolean(item.deleted || item.deletedAt || item.materialStatus === "废弃");
  return {
    ...item,
    id: Number(item.id || item.materialId || 0),
    revision: String(item.revision || item.materialRevision || ""),
    materialCode: String(item.materialCode || ""),
    drawingNumber: String(item.drawingNumber || ""),
    materialName: String(item.materialName || ""),
    materialSpec: String(item.materialSpec || ""),
    unit: String(item.unit || ""),
    materialCategory: String(item.materialCategory || ""),
    supplyType: String(item.supplyType || ""),
    subjectLevelOne: String(item.subjectLevelOne || ""),
    subjectLevelTwo: String(item.subjectLevelTwo || ""),
    subjectLevelThree: String(item.subjectLevelThree || ""),
    materialStatus: deleted ? "废弃" : "启用",
    deleted,
    deletedAt: String(item.deletedAt || ""),
    workshopProcess: normalizeWorkshopProcesses(item.workshopProcess),
    newMaterialCode: String(item.newMaterialCode || ""),
    materialFullName: String(item.materialFullName || ""),
    materialShortName: String(item.materialShortName || ""),
    materialMaterial: String(item.materialMaterial || ""),
    netWeight: String(item.netWeight ?? ""),
    grossWeight: String(item.grossWeight ?? ""),
    timedWorkHours: String(item.timedWorkHours ?? ""),
    timedWorkPrice: String(item.timedWorkPrice ?? ""),
    pieceWorkHours: String(item.pieceWorkHours ?? ""),
    partCycleDays: String(item.partCycleDays ?? ""),
    processingTimeHours: String(item.processingTimeHours ?? ""),
    pieceWorkPrice: String(item.pieceWorkPrice ?? ""),
    drawingConfirmed: normalizeConfirmationFlag(item.drawingConfirmed),
    drawingConfirmedAt: String(item.drawingConfirmedAt || ""),
    drawingConfirmationExpiresAt: String(item.drawingConfirmationExpiresAt || ""),
    drawingConfirmationStatus: String(item.drawingConfirmationStatus || "未确认"),
    drawingConfirmedBy: String(item.drawingConfirmedBy || ""),
    drawingConfirmedById: String(item.drawingConfirmedById || ""),
    drawingConfirmationExpired: normalizeConfirmationFlag(item.drawingConfirmationExpired),
    workshopSampleConfirmed: normalizeConfirmationFlag(item.workshopSampleConfirmed),
    workshopSampleConfirmedAt: String(item.workshopSampleConfirmedAt || ""),
    workshopSampleConfirmationExpiresAt: String(item.workshopSampleConfirmationExpiresAt || ""),
    workshopSampleConfirmationStatus: String(item.workshopSampleConfirmationStatus || "未确认"),
    workshopSampleConfirmedBy: String(item.workshopSampleConfirmedBy || ""),
    workshopSampleConfirmedById: String(item.workshopSampleConfirmedById || ""),
    workshopSampleConfirmationExpired: normalizeConfirmationFlag(item.workshopSampleConfirmationExpired),
  };
}

function compareBomSiblings(left, right) {
  const deletedDelta = Number(Boolean(left?.deleted)) - Number(Boolean(right?.deleted));
  if (deletedDelta) return deletedDelta;
  const orderDelta = Number(left?.sortOrder || 0) - Number(right?.sortOrder || 0);
  if (orderDelta) return orderDelta;
  return String(left?.clientId || "").localeCompare(String(right?.clientId || ""));
}

const selectedProduct = computed(() => (
  products.value.find(product => product.id === selectedProductId.value)
  || productDirectory.value.find(product => product.id === selectedProductId.value)
  || null
));
const productOptionSource = computed(() => productDirectory.value.length ? productDirectory.value : products.value);
const productDomainOptions = computed(() => uniqueTextOptions(productOptionSource.value.map(product => product.productDomain)));
const productLevelTwoOptions = computed(() => uniqueTextOptions(
  productOptionSource.value
    .filter(product => !productFilters.productDomain || product.productDomain === productFilters.productDomain)
    .map(product => product.levelTwo),
));
const productCategoryOptions = computed(() => uniqueTextOptions(
  productOptionSource.value
    .filter(product => !productFilters.productDomain || product.productDomain === productFilters.productDomain)
    .filter(product => !productFilters.levelTwo || product.levelTwo === productFilters.levelTwo)
    .map(product => product.category),
));
const productFourthCategoryOptions = computed(() => uniqueTextOptions(
  productOptionSource.value
    .filter(product => !productFilters.productDomain || product.productDomain === productFilters.productDomain)
    .filter(product => !productFilters.levelTwo || product.levelTwo === productFilters.levelTwo)
    .filter(product => product.category === productFilters.category)
    .map(product => product.levelFour),
));
const filteredProducts = computed(() => products.value);
const productsHasMore = computed(() => productsPage.value < productsTotalPages.value);
const currentBomEditable = computed(() => Boolean(
  canManage.value && (currentBom.value === null || currentBom.value?.canEdit),
));
const draftDirty = computed(() => editing.value && serializeDraftNodes(draftNodes.value) !== draftSnapshot.value);
const importBusy = computed(() => importState.previewLoading || importState.saving);
const importDirty = computed(() => Boolean(importState.open && (importState.file || importState.preview)));
const hasPendingChanges = computed(() => draftDirty.value || importDirty.value);
const importPreviewEntries = computed(() => Array.isArray(importState.preview?.entries) ? importState.preview.entries : []);
const importPreviewSummary = computed(() => importState.preview?.summary || {});
const importCanConfirm = computed(() => Boolean(
  importState.file
  && importState.preview
  && !importState.preview?.hasErrors
  && !importBusy.value,
));
const draftNodeById = computed(() => new Map(draftNodes.value.map(node => [node.clientId, node])));
const draftChildrenByParent = computed(() => {
  const result = new Map();
  draftNodes.value.forEach(node => {
    const parentId = node.parentClientId || "";
    if (!result.has(parentId)) result.set(parentId, []);
    result.get(parentId).push(node);
  });
  result.forEach(rows => rows.sort(compareBomSiblings));
  return result;
});
const treeSearchKeyword = computed(() => normalizeKeyword(treeSearch.value));
const treeCodeSearchKeyword = computed(() => normalizeKeyword(treeCodeSearch.value));
const treeTextSearchActive = computed(() => Boolean(treeSearchKeyword.value));
const treeCodeSearchActive = computed(() => Boolean(treeCodeSearchKeyword.value));
const treeSearchActive = computed(() => treeTextSearchActive.value || treeCodeSearchActive.value);
const treeSupplyTypeOptions = computed(() => uniqueTextOptions(draftNodes.value.map(node => node.supplyType)));
const treeWorkshopProcessOptions = computed(() => uniqueTextOptions(draftNodes.value.flatMap(node => node.workshopProcess)));
const treeAttributeFilterActive = computed(() => Boolean(
  treeMaterialCategoryFilter.value
  || treeSupplyTypeFilter.value
  || treeWorkshopProcessFilter.value,
));
const treeFilterActive = computed(() => treeSearchActive.value || treeAttributeFilterActive.value);
function treeNodeMatchesAttributeFilters(node) {
  return (
    (!treeMaterialCategoryFilter.value || node.materialCategory === treeMaterialCategoryFilter.value)
    && (!treeSupplyTypeFilter.value || node.supplyType === treeSupplyTypeFilter.value)
    && (!treeWorkshopProcessFilter.value || node.workshopProcess.includes(treeWorkshopProcessFilter.value))
  );
}
const treeAttributeFilterIncludedNodeIds = computed(() => {
  if (!treeAttributeFilterActive.value) return null;
  const included = new Set();
  draftNodes.value.forEach(node => {
    if (!treeNodeMatchesAttributeFilters(node)) return;
    let currentId = node.clientId;
    const visited = new Set();
    while (currentId && !visited.has(currentId)) {
      visited.add(currentId);
      included.add(currentId);
      currentId = draftNodeById.value.get(currentId)?.parentClientId || "";
    }
  });
  return included;
});
const treeAttributeFilterExpandedNodeIds = computed(() => {
  if (!treeAttributeFilterActive.value) return expandedNodeIds.value;
  const next = new Set(expandedNodeIds.value);
  draftNodes.value.forEach(node => {
    if (!treeNodeMatchesAttributeFilters(node)) return;
    let parentId = node.parentClientId || "";
    const visited = new Set();
    while (parentId && !visited.has(parentId)) {
      visited.add(parentId);
      next.add(parentId);
      parentId = draftNodeById.value.get(parentId)?.parentClientId || "";
    }
  });
  return next;
});
const treeSearchMatches = computed(() => {
  const nameIds = new Set();
  const specIds = new Set();
  const codeIds = new Set();
  const allIds = new Set();
  const keyword = treeSearchKeyword.value;
  const codeKeyword = treeCodeSearchKeyword.value;
  if (!keyword && !codeKeyword) return { nameIds, specIds, codeIds, allIds };
  draftNodes.value.forEach(node => {
    const nameMatched = Boolean(keyword && normalizeKeyword(node.materialName).includes(keyword));
    const specMatched = Boolean(keyword && normalizeKeyword(node.materialSpec).includes(keyword));
    const codeMatched = Boolean(codeKeyword && normalizeKeyword(node.materialCode).includes(codeKeyword));
    if (nameMatched) nameIds.add(node.clientId);
    if (specMatched) specIds.add(node.clientId);
    if (codeMatched) codeIds.add(node.clientId);
    const textCriteriaMatched = !keyword || nameMatched || specMatched;
    const codeCriteriaMatched = !codeKeyword || codeMatched;
    if (textCriteriaMatched && codeCriteriaMatched) allIds.add(node.clientId);
  });
  return { nameIds, specIds, codeIds, allIds };
});
const treeSearchMatchedNodeIds = computed(() => treeSearchMatches.value.allIds);
const treeSearchMatchCount = computed(() => treeSearchMatchedNodeIds.value.size);
const treeSearchMatchSignature = computed(() => [...treeSearchMatchedNodeIds.value].join("|"));
const treeSearchIncludedNodeIds = computed(() => {
  if (!treeSearchActive.value) return null;
  const included = new Set();
  const descendantStack = [];

  treeSearchMatchedNodeIds.value.forEach(clientId => {
    let currentId = clientId;
    const pathVisited = new Set();
    while (currentId && !pathVisited.has(currentId)) {
      pathVisited.add(currentId);
      included.add(currentId);
      currentId = draftNodeById.value.get(currentId)?.parentClientId || "";
    }
    descendantStack.push(clientId);
  });

  const descendantVisited = new Set();
  while (descendantStack.length) {
    const clientId = descendantStack.pop();
    if (!clientId || descendantVisited.has(clientId)) continue;
    descendantVisited.add(clientId);
    included.add(clientId);
    (draftChildrenByParent.value.get(clientId) || []).forEach(child => descendantStack.push(child.clientId));
  }
  return included;
});
const effectiveExpandedNodeIds = computed(() => (
  treeSearchActive.value
    ? searchExpandedNodeIds.value
    : (treeAttributeFilterActive.value ? treeAttributeFilterExpandedNodeIds.value : expandedNodeIds.value)
));

function draftNodeDepth(node) {
  let depth = 0;
  let parentId = node?.parentClientId || "";
  const visited = new Set();
  while (parentId && !visited.has(parentId)) {
    visited.add(parentId);
    const parent = draftNodeById.value.get(parentId);
    if (!parent) break;
    depth += 1;
    parentId = parent.parentClientId || "";
  }
  return depth;
}

function draftNodeOutlineSegments(node) {
  const result = [];
  let current = node;
  const visited = new Set();
  while (current && !visited.has(current.clientId)) {
    visited.add(current.clientId);
    const parentId = current.parentClientId || "";
    const siblings = draftChildrenByParent.value.get(parentId) || [];
    const siblingIndex = siblings.findIndex(sibling => sibling.clientId === current.clientId);
    result.unshift(Math.max(1, siblingIndex + 1));
    current = parentId ? draftNodeById.value.get(parentId) : null;
  }
  return result;
}

const focusedNode = computed(() => draftNodeById.value.get(focusedNodeId.value) || null);
const visibleTreeRows = computed(() => {
  const result = [];
  const searchActive = treeSearchActive.value;
  const attributeFilterActive = treeAttributeFilterActive.value;
  const includedIds = treeSearchIncludedNodeIds.value;
  const attributeIncludedIds = treeAttributeFilterIncludedNodeIds.value;
  const nodeIncluded = node => (
    (!searchActive || includedIds.has(node.clientId))
    && (!attributeFilterActive || attributeIncludedIds.has(node.clientId))
  );
  const focusRoot = searchActive || attributeFilterActive ? null : focusedNode.value;
  const scopedView = Boolean(focusRoot || searchActive || attributeFilterActive);
  const roots = focusRoot
    ? (nodeIncluded(focusRoot) ? [focusRoot] : [])
    : (scopedView
      ? draftNodes.value
        .filter(node => {
          const parent = node.parentClientId ? draftNodeById.value.get(node.parentClientId) : null;
          return nodeIncluded(node) && (!parent || !nodeIncluded(parent));
        })
        .sort(compareBomSiblings)
      : (draftChildrenByParent.value.get("") || []));
  const stack = roots.map((node, index) => ({
    node,
    depth: scopedView ? draftNodeDepth(node) : 0,
    viewDepth: 0,
    outlineSegments: scopedView ? draftNodeOutlineSegments(node) : [index + 1],
    parentQuantity: scopedView ? quantityBeforeNode(node) : 1,
    isFirstSibling: index === 0,
    isLastSibling: index === roots.length - 1,
    ancestorContinuations: [],
  })).reverse();
  while (stack.length) {
    const {
      node,
      depth,
      viewDepth,
      outlineSegments,
      parentQuantity,
      isFirstSibling,
      isLastSibling,
      ancestorContinuations,
    } = stack.pop();
    const quantity = validQuantityNumber(node.quantity);
    const extendedQuantity = parentQuantity * quantity;
    const children = (draftChildrenByParent.value.get(node.clientId) || [])
      .filter(child => nodeIncluded(child));
    const hasChildren = Boolean(children.length);
    const searchMatched = searchActive && treeSearchMatchedNodeIds.value.has(node.clientId);
    const searchNameMatched = searchMatched && treeSearchMatches.value.nameIds.has(node.clientId);
    const searchSpecMatched = searchMatched && treeSearchMatches.value.specIds.has(node.clientId);
    const searchCodeMatched = searchMatched && treeSearchMatches.value.codeIds.has(node.clientId);
    result.push({
      ...node,
      depth,
      viewDepth,
      outlineNumber: outlineSegments.join("."),
      levelMarker: String(depth + 1),
      extendedQuantity,
      hasChildren,
      isFirstSibling,
      isLastSibling,
      ancestorContinuations,
      searchMatched,
      searchNameMatched,
      searchSpecMatched,
      searchCodeMatched,
    });
    if (hasChildren && effectiveExpandedNodeIds.value.has(node.clientId)) {
      for (let index = children.length - 1; index >= 0; index -= 1) {
        stack.push({
          node: children[index],
          depth: depth + 1,
          viewDepth: viewDepth + 1,
          outlineSegments: scopedView ? draftNodeOutlineSegments(children[index]) : [...outlineSegments, index + 1],
          parentQuantity: extendedQuantity,
          isFirstSibling: index === 0,
          isLastSibling: index === children.length - 1,
          ancestorContinuations: [...ancestorContinuations, !isLastSibling],
        });
      }
    }
  }
  return result;
});
const importPreviewTreeRows = computed(() => {
  const rows = importPreviewEntries.value;
  const rowById = new Map(rows.map(row => [String(row.rowNumber), row]));
  const childrenByParent = new Map();
  rows.forEach(row => {
    const parentKey = String(row.parentRowNumber ?? "");
    if (!childrenByParent.has(parentKey)) childrenByParent.set(parentKey, []);
    childrenByParent.get(parentKey).push(row);
  });

  const siblingPosition = row => {
    const siblings = childrenByParent.get(String(row.parentRowNumber ?? "")) || [];
    const rowNumber = String(row.rowNumber);
    return {
      isFirst: String(siblings[0]?.rowNumber ?? "") === rowNumber,
      isLast: String(siblings.at(-1)?.rowNumber ?? "") === rowNumber,
    };
  };

  return rows.map(row => {
    const ancestors = [];
    const visited = new Set();
    let parent = rowById.get(String(row.parentRowNumber ?? ""));
    while (parent && !visited.has(String(parent.rowNumber))) {
      visited.add(String(parent.rowNumber));
      ancestors.unshift(parent);
      parent = rowById.get(String(parent.parentRowNumber ?? ""));
    }
    const position = siblingPosition(row);
    return {
      ...row,
      treeDepth: ancestors.length,
      isFirstSibling: position.isFirst,
      isLastSibling: position.isLast,
      hasChildren: Boolean(childrenByParent.get(String(row.rowNumber))?.length),
      ancestorContinuations: ancestors.map(ancestor => !siblingPosition(ancestor).isLast),
    };
  });
});

function treeColumnWidthForDepth(maxDepth) {
  return Math.max(136, 64 + ((Math.max(0, Number(maxDepth) || 0) + 1) * 22));
}

function treeColumnWidthForRows(rows) {
  const maxDepth = rows.reduce(
    (current, row) => Math.max(current, Number(row.ancestorContinuations?.length || 0)),
    0,
  );
  return treeColumnWidthForDepth(maxDepth);
}

const treeTableMinWidth = computed(() => (
  TREE_SEQUENCE_COLUMN_WIDTH
  + TREE_STRUCTURE_COLUMN_WIDTH
  + TREE_MATERIAL_CODE_COLUMN_WIDTH
  + TREE_TRAILING_COLUMNS_WIDTH
  + (editing.value ? 150 : 0)
));
const importTreeColumnWidth = computed(() => treeColumnWidthForRows(importPreviewTreeRows.value));
const importPreviewTableMinWidth = computed(() => importTreeColumnWidth.value + 840);

watch([hasPendingChanges, () => saveState.value === "saving" || importState.saving], ([dirty, busy]) => context.reportState?.("structure", {dirty, busy}), { immediate: true, flush: "sync" });
watch(() => context.products?.value, rows => {
  productDirectory.value = (Array.isArray(rows) ? rows : []).map(normalizeProduct).filter(product => product.id);
}, { immediate: true });
watch(() => productFilters.productDomain, () => {
  productFilters.levelTwo = "";
  productFilters.category = "";
  productFilters.levelFour = "";
});
watch(() => productFilters.levelTwo, () => {
  productFilters.category = "";
  productFilters.levelFour = "";
});
watch(
  () => [productFilters.productDomain, productFilters.levelTwo, productFilters.category, productFilters.levelFour],
  () => scheduleProductReload(0),
);
watch(() => productFilters.category, () => { productFilters.levelFour = ""; });
watch(productFourthCategoryOptions, options => {
  if (productFilters.levelFour && !options.includes(productFilters.levelFour)) productFilters.levelFour = "";
});
watch(productSearch, () => scheduleProductReload(240));
watch([treeSearchKeyword, treeCodeSearchKeyword, treeSearchMatchSignature], initializeTreeSearchView, { flush: "post" });
watch([treeMaterialCategoryFilter, treeSupplyTypeFilter, treeWorkshopProcessFilter], () => {
  focusedNodeId.value = "";
  nextTick(() => {
    if (treeScrollContainer.value) treeScrollContainer.value.scrollTop = 0;
    treePathScrollTop = -1;
    syncActiveTreeNode();
  });
});
watch(visibleTreeRows, () => nextTick(syncActiveTreeNode), { flush: "post" });
watch(() => context.baseBomMaterialChange?.value, applyBaseBomMaterialChange, { flush: "sync" });
watch(() => draftNodes.value.map(node => node.clientId).join("|"), () => {
  if (focusedNodeId.value && !draftNodeById.value.has(focusedNodeId.value)) focusedNodeId.value = "";
  nextTick(syncActiveTreeNode);
});

function quantityBeforeNode(node) {
  let quantity = 1;
  let parentId = node?.parentClientId || "";
  const visited = new Set();
  while (parentId && !visited.has(parentId)) {
    visited.add(parentId);
    const parent = draftNodeById.value.get(parentId);
    if (!parent) break;
    quantity *= validQuantityNumber(parent.quantity);
    parentId = parent.parentClientId || "";
  }
  return quantity;
}

function isNodeWithin(nodeId, ancestorId) {
  if (!nodeId || !ancestorId) return false;
  let currentId = nodeId;
  const visited = new Set();
  while (currentId && !visited.has(currentId)) {
    if (currentId === ancestorId) return true;
    visited.add(currentId);
    currentId = draftNodeById.value.get(currentId)?.parentClientId || "";
  }
  return false;
}

function initializeTreeSearchView() {
  if (!treeSearchActive.value) {
    searchExpandedNodeIds.value = new Set();
  } else {
    focusedNodeId.value = "";
    const includedIds = treeSearchIncludedNodeIds.value;
    const next = new Set();
    treeSearchMatchedNodeIds.value.forEach(clientId => {
      let parentId = draftNodeById.value.get(clientId)?.parentClientId || "";
      const visited = new Set();
      while (parentId && !visited.has(parentId)) {
        visited.add(parentId);
        if (includedIds.has(parentId)) next.add(parentId);
        parentId = draftNodeById.value.get(parentId)?.parentClientId || "";
      }
    });
    const descendantStack = [...treeSearchMatchedNodeIds.value];
    const descendantVisited = new Set();
    while (descendantStack.length) {
      const clientId = descendantStack.pop();
      if (!clientId || descendantVisited.has(clientId)) continue;
      descendantVisited.add(clientId);
      const children = (draftChildrenByParent.value.get(clientId) || [])
        .filter(child => includedIds.has(child.clientId));
      if (children.length) next.add(clientId);
      children.forEach(child => descendantStack.push(child.clientId));
    }
    searchExpandedNodeIds.value = next;
  }
  nextTick(() => {
    if (treeScrollContainer.value) treeScrollContainer.value.scrollTop = 0;
    treePathScrollTop = -1;
    syncActiveTreeNode();
  });
}

function clearTreeSearch() {
  treeSearch.value = "";
  treeCodeSearch.value = "";
}

function clearTreeFilters() {
  treeSearch.value = "";
  treeCodeSearch.value = "";
  treeMaterialCategoryFilter.value = "";
  treeSupplyTypeFilter.value = "";
  treeWorkshopProcessFilter.value = "";
}

function clearTreeTextSearch() {
  treeSearch.value = "";
}

function clearTreeCodeSearch() {
  treeCodeSearch.value = "";
}

function setEffectiveExpandedNodeIds(next) {
  if (treeSearchActive.value) searchExpandedNodeIds.value = next;
  else expandedNodeIds.value = next;
}

function expandNodeAncestors(clientId) {
  const next = new Set(effectiveExpandedNodeIds.value);
  let currentId = clientId;
  const visited = new Set();
  while (currentId && !visited.has(currentId)) {
    visited.add(currentId);
    const node = draftNodeById.value.get(currentId);
    if (!node) break;
    if (draftChildrenByParent.value.get(currentId)?.length) next.add(currentId);
    currentId = node.parentClientId || "";
  }
  setEffectiveExpandedNodeIds(next);
}

function expandNodeSubtree(clientId) {
  const next = new Set(effectiveExpandedNodeIds.value);
  const stack = [clientId];
  const visited = new Set();
  while (stack.length) {
    const currentId = stack.pop();
    if (!currentId || visited.has(currentId)) continue;
    visited.add(currentId);
    const children = draftChildrenByParent.value.get(currentId) || [];
    if (children.length) next.add(currentId);
    children.forEach(child => stack.push(child.clientId));
  }
  setEffectiveExpandedNodeIds(next);
}

function publishActiveTreeNode(clientId) {
  const nextId = draftNodeById.value.has(clientId) ? clientId : "";
  if (nextId !== activeTreeNodeId) activeTreeNodeId = nextId;
  bomCurrentPath.value?.setActiveNode?.(nextId);
}

function updateActiveTreeNodeFromScroll(force = false) {
  treePathFrame = 0;
  const container = treeScrollContainer.value;
  const rows = visibleTreeRows.value;
  if (!container || !rows.length) {
    publishActiveTreeNode(rows[0]?.clientId || "");
    return;
  }
  const scrollTop = Math.max(0, Number(container.scrollTop || 0));
  if (!force && scrollTop === treePathScrollTop) return;
  treePathScrollTop = scrollTop;
  const rowElements = [...container.querySelectorAll("tbody > tr[data-tree-client-id]")];
  const containerRect = container.getBoundingClientRect();
  const headerBottom = container.querySelector("thead")?.getBoundingClientRect().bottom;
  const targetTop = Number.isFinite(headerBottom)
    ? Math.min(headerBottom, containerRect.bottom)
    : containerRect.top;
  const activeRow = rowElements.find(row => row.getBoundingClientRect().bottom > targetTop + 1)
    || rowElements[rowElements.length - 1];
  publishActiveTreeNode(activeRow?.dataset.treeClientId || rows[0]?.clientId || "");
}

function scheduleTreePathUpdate() {
  if (treePathFrame) return;
  treePathFrame = window.requestAnimationFrame(() => updateActiveTreeNodeFromScroll());
}

function syncActiveTreeNode() {
  treePathScrollTop = -1;
  updateActiveTreeNodeFromScroll(true);
}

async function locateTreeNode(clientId) {
  if (!draftNodeById.value.has(clientId)) return;
  if (focusedNodeId.value && !isNodeWithin(clientId, focusedNodeId.value)) focusedNodeId.value = "";
  expandNodeAncestors(clientId);
  await nextTick();
  const container = treeScrollContainer.value;
  const row = container?.querySelector(`tr[data-tree-client-id="${CSS.escape(clientId)}"]`);
  if (!container || !row) return;
  const containerRect = container.getBoundingClientRect();
  const rowRect = row.getBoundingClientRect();
  const headerHeight = container.querySelector("thead")?.getBoundingClientRect().height || 0;
  const top = Math.max(0, container.scrollTop + rowRect.top - containerRect.top - headerHeight);
  container.scrollTo({ top, left: container.scrollLeft, behavior: "auto" });
  treePathScrollTop = -1;
  publishActiveTreeNode(clientId);
}

async function focusTreeNode(clientId) {
  if (!draftNodeById.value.has(clientId)) return;
  if (treeSearchActive.value) clearTreeSearch();
  focusedNodeId.value = clientId;
  expandNodeSubtree(clientId);
  await nextTick();
  if (treeScrollContainer.value) treeScrollContainer.value.scrollTop = 0;
  treePathScrollTop = -1;
  publishActiveTreeNode(clientId);
}

async function exitTreeFocus() {
  const previousFocusId = focusedNodeId.value;
  focusedNodeId.value = "";
  await nextTick();
  if (previousFocusId && draftNodeById.value.has(previousFocusId)) await locateTreeNode(previousFocusId);
  else syncActiveTreeNode();
}

function serializeDraftNodes(nodes) {
  return JSON.stringify(nodes.map(node => ({
    clientId: node.clientId,
    parentClientId: node.parentClientId || "",
    materialId: Number(node.materialId),
    materialRevision: node.materialRevision,
    nodeType: node.nodeType,
    quantity: String(node.quantity || "1"),
    sortOrder: Number(node.sortOrder || 0),
    remark: String(node.remark || ""),
    sourceFields: node.sourceFields && typeof node.sourceFields === "object" ? node.sourceFields : {},
  })));
}

function sourceFieldsForNodeSave(node) {
  const sourceFields = node.sourceFields && typeof node.sourceFields === "object"
    ? { ...node.sourceFields }
    : {};
  if (Object.keys(sourceFields).length) {
    sourceFields["基本数量"] = String(node.quantity || sourceFields["基本数量"] || sourceFields["本级数量"] || "1");
    delete sourceFields["本级数量"];
    delete sourceFields["累计数量"];
    delete sourceFields["合计数量"];
  }
  return sourceFields;
}

function flattenBomTree(rows = []) {
  const result = [];
  const stack = (Array.isArray(rows) ? rows : [])
    .map((raw, index) => ({ raw, parentClientId: "", index }))
    .reverse();
  while (stack.length) {
    const { raw, parentClientId, index } = stack.pop();
    const clientId = `node-${raw.id}`;
    result.push({
      ...normalizeMaterial(raw),
      persistedId: Number(raw.id || 0),
      clientId,
      parentClientId,
      materialId: Number(raw.materialId || 0),
      materialRevision: String(raw.materialRevision || ""),
      nodeType: String(raw.nodeType || "part"),
      nodeTypeLabel: String(raw.nodeTypeLabel || ""),
      quantity: String(raw.quantity || "1"),
      sortOrder: Number(raw.sortOrder || index + 1),
      remark: String(raw.remark || ""),
      sourceFields: raw.sourceFields && typeof raw.sourceFields === "object" ? { ...raw.sourceFields } : {},
    });
    const children = Array.isArray(raw.children) ? raw.children : [];
    for (let childIndex = children.length - 1; childIndex >= 0; childIndex -= 1) {
      stack.push({ raw: children[childIndex], parentClientId: clientId, index: childIndex });
    }
  }
  return result;
}

function baseBomMaterialNodePatch(change) {
  const material = normalizeMaterial(change);
  return {
    materialRevision: material.revision,
    materialCode: material.materialCode,
    drawingNumber: material.drawingNumber,
    materialName: material.materialName,
    materialSpec: material.materialSpec,
    unit: material.unit,
    materialCategory: material.materialCategory,
    supplyType: material.supplyType,
    subjectLevelOne: material.subjectLevelOne,
    subjectLevelTwo: material.subjectLevelTwo,
    subjectLevelThree: material.subjectLevelThree,
    materialStatus: material.materialStatus,
    deleted: material.deleted,
    deletedAt: material.deletedAt,
    workshopProcess: material.workshopProcess,
    newMaterialCode: material.newMaterialCode,
    materialFullName: material.materialFullName,
    materialShortName: material.materialShortName,
    materialMaterial: material.materialMaterial,
    netWeight: material.netWeight,
    grossWeight: material.grossWeight,
    timedWorkHours: material.timedWorkHours,
    timedWorkPrice: material.timedWorkPrice,
    pieceWorkHours: material.pieceWorkHours,
    partCycleDays: material.partCycleDays,
    processingTimeHours: material.processingTimeHours,
    pieceWorkPrice: material.pieceWorkPrice,
    drawingConfirmed: material.drawingConfirmed,
    drawingConfirmedAt: material.drawingConfirmedAt,
    drawingConfirmationExpiresAt: material.drawingConfirmationExpiresAt,
    drawingConfirmationStatus: material.drawingConfirmationStatus,
    drawingConfirmedBy: material.drawingConfirmedBy,
    drawingConfirmedById: material.drawingConfirmedById,
    drawingConfirmationExpired: material.drawingConfirmationExpired,
    workshopSampleConfirmed: material.workshopSampleConfirmed,
    workshopSampleConfirmedAt: material.workshopSampleConfirmedAt,
    workshopSampleConfirmationExpiresAt: material.workshopSampleConfirmationExpiresAt,
    workshopSampleConfirmationStatus: material.workshopSampleConfirmationStatus,
    workshopSampleConfirmedBy: material.workshopSampleConfirmedBy,
    workshopSampleConfirmedById: material.workshopSampleConfirmedById,
    workshopSampleConfirmationExpired: material.workshopSampleConfirmationExpired,
  };
}

function updateBomMaterialTree(rows, materialId, patch) {
  const updated = (Array.isArray(rows) ? rows : []).map(row => {
    const children = updateBomMaterialTree(row.children, materialId, patch);
    return Number(row.materialId || 0) === materialId
      ? { ...row, ...patch, children }
      : { ...row, children };
  });
  return updated.sort(compareBomSiblings);
}

function applyBaseBomMaterialChange(change) {
  const materialId = Number(change?.id || change?.materialId || 0);
  if (!materialId || !draftNodes.value.some(node => node.materialId === materialId)) return;
  const wasDirty = draftDirty.value;
  const patch = baseBomMaterialNodePatch(change);
  draftNodes.value.forEach(node => {
    if (node.materialId === materialId) Object.assign(node, patch);
  });
  draftNodes.value = [...draftNodes.value];
  if (currentBom.value) {
    currentBom.value = {
      ...currentBom.value,
      treeRows: updateBomMaterialTree(currentBom.value.treeRows, materialId, patch),
      explodedRows: (Array.isArray(currentBom.value.explodedRows) ? currentBom.value.explodedRows : []).map(row => (
        Number(row.materialId || 0) === materialId ? { ...row, ...patch } : row
      )),
    };
  }
  if (!wasDirty) draftSnapshot.value = serializeDraftNodes(draftNodes.value);
}

function resetDraftFromBom() {
  draftNodes.value = flattenBomTree(currentBom.value?.treeRows || []);
  draftSnapshot.value = serializeDraftNodes(draftNodes.value);
  treeSearch.value = "";
  treeCodeSearch.value = "";
  treeMaterialCategoryFilter.value = "";
  treeSupplyTypeFilter.value = "";
  treeWorkshopProcessFilter.value = "";
  pendingUnlinkNodeId.value = "";
  searchExpandedNodeIds.value = new Set();
  const expanded = new Set();
  draftNodes.value.forEach(node => {
    if (draftNodes.value.some(child => child.parentClientId === node.clientId)) expanded.add(node.clientId);
  });
  expandedNodeIds.value = expanded;
  editing.value = false;
  saveState.value = "idle";
  context.reportState?.("structure", {dirty:false,busy:false});
}

function productTitle(product) {
  return product?.shortName || product?.name || product?.id || "-";
}

function productMeta(product) {
  return [product?.model, product?.levelTwo, product?.category, product?.levelFour].filter(Boolean).join(" / ") || "-";
}

function productListMeta(product) {
  const kingdeeCode = String(product?.kingdeeCode || "").trim();
  const model = String(product?.model || "").trim();
  return [kingdeeCode, model].filter(Boolean).join(" / ") || "-";
}

function standardBomFilenamePart(value) {
  const part = String(value || "").replace(/[\\/:*?"<>|]+/g, "_").trim();
  return part || "-";
}

function standardBomExportFilename(product) {
  const kingdeeCode = standardBomFilenamePart(product?.kingdeeCode || product?.id);
  const shortName = standardBomFilenamePart(product?.shortName || product?.name);
  const model = standardBomFilenamePart(product?.model);
  return `BOM_${kingdeeCode}_${shortName}_${model}.xlsx`;
}

function productImageKey(product) {
  return [product?.id, product?.imageThumb, product?.imageData].map(value => String(value || "").trim()).join("|");
}

function productImageSrc(product) {
  const key = productImageKey(product);
  const mode = productImageErrorModes[key];
  if (mode === "none") return "";
  return String(product?.imageThumb || "").trim();
}

function handleProductImageError(product) {
  const key = productImageKey(product);
  productImageErrorModes[key] = "none";
}

function formatQuantity(value) {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "-";
  return numeric.toLocaleString("zh-CN", { maximumFractionDigits: 4 });
}

function validQuantityNumber(value) {
  const numeric = Number(value);
  return Number.isFinite(numeric) && numeric > 0 ? numeric : 0;
}

function inferNodeType(material) {
  if (material.materialCategory === "组件") return "component";
  if (material.materialCategory === "原材料") return "material";
  if (material.supplyType === "外购") return "purchased";
  return "part";
}

function requestWithDiscard(action) {
  if (!draftDirty.value) {
    action();
    return;
  }
  context.askConfirm?.({
    title: "是否放弃修改",
    message: "当前标准BOM结构尚未保存。",
    cancelText: "继续编辑",
    cancelTone: "primary",
    confirmText: "确认放弃",
    tone: "danger",
    action: () => {
      resetDraftFromBom();
      action();
    },
  });
}

function resetProductPagingState() {
  const sequence = ++productRequestSequence;
  products.value = [];
  productsPage.value = 0;
  productsTotal.value = 0;
  productsTotalPages.value = 1;
  productsLoading.value = false;
  productsError.value = "";
  Object.keys(productImageErrorModes).forEach(key => delete productImageErrorModes[key]);
  nextTick(() => {
    if (productListScroll.value) productListScroll.value.scrollTop = 0;
  });
  return sequence;
}

function productPageRequestParams(page) {
  return {
    page,
    pageSize: PRODUCT_PAGE_SIZE,
    q: String(productSearch.value || "").trim(),
    productDomain: productFilters.productDomain,
    levelTwo: productFilters.levelTwo,
    category: productFilters.category,
    levelFour: productFilters.levelFour,
  };
}

async function loadProductPage(page, sequence = productRequestSequence) {
  if (sequence !== productRequestSequence || productsLoading.value) return;
  productsLoading.value = true;
  productsError.value = "";
  try {
    const data = await apiGet(PRODUCTS_API, productPageRequestParams(page));
    if (sequence !== productRequestSequence) return;
    const incoming = (Array.isArray(data?.items) ? data.items : []).map(normalizeProduct).filter(product => product.id);
    if (page <= 1) {
      products.value = incoming;
    } else {
      const merged = new Map(products.value.map(product => [product.id, product]));
      incoming.forEach(product => merged.set(product.id, product));
      products.value = [...merged.values()];
    }
    productsPage.value = Math.max(1, Number(data?.page || page));
    productsTotal.value = Math.max(0, Number(data?.total ?? products.value.length));
    productsTotalPages.value = Math.max(
      productsPage.value,
      Number(data?.totalPages || Math.ceil(productsTotal.value / PRODUCT_PAGE_SIZE) || 1),
    );
    const candidate = products.value[0];
    if (candidate && !selectedProductId.value) {
      selectedProductId.value = candidate.id;
      void loadBom(candidate.id);
    }
  } catch (error) {
    if (sequence !== productRequestSequence) return;
    productsError.value = error instanceof Error ? error.message : "产品列表加载失败";
  } finally {
    if (sequence === productRequestSequence) productsLoading.value = false;
  }
}

function reloadProducts() {
  window.clearTimeout(productReloadTimer);
  productReloadTimer = 0;
  const sequence = resetProductPagingState();
  return loadProductPage(1, sequence);
}

function loadNextProductPage() {
  if (productReloadTimer || productsLoading.value || !productsHasMore.value) return;
  return loadProductPage(productsPage.value + 1, productRequestSequence);
}

function scheduleProductReload(delay = 0) {
  if (!productFilterReloadEnabled) return;
  window.clearTimeout(productReloadTimer);
  const sequence = resetProductPagingState();
  productsLoading.value = true;
  productReloadTimer = window.setTimeout(() => {
    productReloadTimer = 0;
    productsLoading.value = false;
    loadProductPage(1, sequence);
  }, Math.max(0, Number(delay) || 0));
}

function handleProductListScroll(event) {
  const container = event.currentTarget;
  if (!container || productsLoading.value || !productsHasMore.value) return;
  const remaining = container.scrollHeight - container.scrollTop - container.clientHeight;
  if (remaining <= PRODUCT_LOAD_MORE_THRESHOLD) loadNextProductPage();
}

function loadProducts(force = false) {
  if (force || productsPage.value === 0) return reloadProducts();
  return loadNextProductPage();
}

function selectProduct(product) {
  if (!product?.id || product.id === selectedProductId.value) return;
  requestWithDiscard(async () => {
    selectedProductId.value = product.id;
    currentBom.value = null;
    await loadBom(product.id);
  });
}

async function loadBom(productId = selectedProductId.value) {
  if (!productId) return;
  const sequence = ++bomRequestSequence;
  bomLoading.value = true;
  bomError.value = "";
  try {
    const data = await apiGet(STANDARD_BOM_API, { productId });
    if (sequence !== bomRequestSequence) return;
    if (loadedBomProductId !== productId) {
      focusedNodeId.value = "";
      activeTreeNodeId = "";
      treePathScrollTop = -1;
      if (treeScrollContainer.value) treeScrollContainer.value.scrollTop = 0;
    }
    loadedBomProductId = productId;
    productRevision.value = String(data?.productRevision || data?.product?.revision || "");
    currentBom.value = data?.item || null;
    resetDraftFromBom();
  } catch (error) {
    if (sequence !== bomRequestSequence) return;
    bomError.value = error instanceof Error ? error.message : "标准BOM加载失败";
  } finally {
    if (sequence === bomRequestSequence) bomLoading.value = false;
  }
}

function startEditing() {
  if (!currentBomEditable.value || bomLoading.value) return;
  editing.value = true;
  draftSnapshot.value = serializeDraftNodes(draftNodes.value);
  saveState.value = "idle";
}

function cancelEditing() {
  if (!draftDirty.value) {
    resetDraftFromBom();
    return;
  }
  context.askConfirm?.({
    title: "是否放弃修改",
    message: "当前标准BOM结构尚未保存。",
    cancelText: "继续编辑",
    cancelTone: "primary",
    confirmText: "确认放弃",
    tone: "danger",
    action: resetDraftFromBom,
  });
}

function resetStandardBomImport() {
  importPreviewRequestSequence += 1;
  importActiveStage.value = 1;
  importState.open = false;
  importState.productId = "";
  importState.file = null;
  importState.dragging = false;
  importState.preview = null;
  importState.error = "";
  importState.previewLoading = false;
  importState.saving = false;
  importState.productRevision = "";
  importState.bomRevision = "";
  if (importFileInput.value) importFileInput.value.value = "";
}

function openStandardBomImport() {
  if (!canManage.value || !selectedProduct.value) return;
  requestWithDiscard(() => {
    resetStandardBomImport();
    importState.productId = selectedProduct.value.id;
    importState.open = true;
    nextTick(() => {
      if (importScrollContainer.value) importScrollContainer.value.scrollTop = 0;
    });
  });
}

function requestCloseStandardBomImport() {
  if (importBusy.value) return;
  if (!importDirty.value) {
    resetStandardBomImport();
    return;
  }
  context.askConfirm?.({
    title: "是否放弃修改",
    message: "当前已选择标准BOM导入文件，关闭后本次预览不会保留。",
    cancelText: "继续编辑",
    cancelTone: "primary",
    confirmText: "确认放弃",
    tone: "danger",
    action: resetStandardBomImport,
  });
}

function standardBomImportAccepts(file) {
  const name = String(file?.name || "").toLowerCase();
  return name.endsWith(".xls") || name.endsWith(".xlsx");
}

function setStandardBomImportFile(file) {
  if (!file) return;
  if (!standardBomImportAccepts(file)) {
    importState.error = "标准BOM结构导入仅支持XLS或XLSX文件";
    return;
  }
  if (Number(file.size || 0) > 5 * 1024 * 1024) {
    importState.error = "导入文件不能超过5MB";
    return;
  }
  importState.file = file;
  importState.preview = null;
  importState.error = "";
  importState.productRevision = "";
  importState.bomRevision = "";
  importActiveStage.value = 2;
  void previewStandardBomImport();
}

function handleStandardBomImportFileChange(event) {
  setStandardBomImportFile(event.target?.files?.[0]);
}

function handleStandardBomImportDrop(event) {
  importState.dragging = false;
  setStandardBomImportFile(event.dataTransfer?.files?.[0]);
}

function openStandardBomImportFilePicker() {
  if (importFileInput.value) importFileInput.value.value = "";
  importFileInput.value?.click?.();
}

function showStandardBomImportStage(stage, behavior = "smooth") {
  if (stage === 2 && !importState.file) return;
  importActiveStage.value = stage;
  nextTick(() => scrollStandardBomImportStage(stage, behavior));
}

function scrollStandardBomImportStage(stage, behavior = "smooth") {
  const container = importScrollContainer.value;
  const target = stage === 2 ? importPreviewStage.value : importFileStage.value;
  if (!container || !target) return;
  container.scrollTo({
    top: Math.max(0, Number(target.offsetTop || 0) - 8),
    behavior,
  });
}

function standardBomImportEntryClass(entry) {
  if (entry?.errors?.length) return "bg-red-50/80";
  if (entry?.materialAction === "create") return "bg-emerald-50/50";
  return "bg-white";
}

function standardBomImportActionClass(entry) {
  if (entry?.errors?.length) return "border-red-200 bg-red-100 text-red-700";
  if (entry?.materialAction === "create") return "border-emerald-200 bg-emerald-100 text-emerald-700";
  return "border-blue-200 bg-blue-50 text-blue-700";
}

async function previewStandardBomImport() {
  if (!importState.file || importBusy.value || !importState.productId) return;
  const requestSequence = ++importPreviewRequestSequence;
  const formData = new FormData();
  formData.append("productId", importState.productId);
  formData.append("file", importState.file);
  formData.append("action", "preview");
  importState.previewLoading = true;
  importState.error = "";
  await nextTick();
  showStandardBomImportStage(2);
  try {
    const response = await apiUpload(STANDARD_BOM_IMPORT_API, formData, { timeoutMs: 120000 });
    if (requestSequence !== importPreviewRequestSequence) return;
    importState.preview = response?.preview || null;
    importState.productRevision = String(response?.productRevision || "");
    importState.bomRevision = String(response?.bomRevision || "");
    if (importState.preview?.hasErrors) {
      context.notify?.(`导入预览发现 ${Number(importState.preview?.summary?.errorRows || 0)} 条错误`);
    }
  } catch (error) {
    if (requestSequence !== importPreviewRequestSequence) return;
    importState.preview = error?.preview || null;
    importState.error = error instanceof Error ? error.message : "标准BOM解析失败";
  } finally {
    if (requestSequence === importPreviewRequestSequence) importState.previewLoading = false;
  }
}

async function confirmStandardBomImport() {
  if (!importCanConfirm.value || !importState.productId) return;
  const formData = new FormData();
  formData.append("productId", importState.productId);
  formData.append("file", importState.file);
  formData.append("action", "confirm");
  formData.append("productRevision", importState.productRevision);
  formData.append("bomRevision", importState.bomRevision);
  formData.append("previewFingerprint", String(importState.preview?.fingerprint || ""));
  importState.saving = true;
  importState.error = "";
  try {
    const response = await apiUpload(STANDARD_BOM_IMPORT_API, formData, { timeoutMs: 120000 });
    currentBom.value = response?.item || null;
    productRevision.value = String(response?.productRevision || productRevision.value);
    resetDraftFromBom();
    await context.loadProductDetail?.(importState.productId, true);
    const summary = response?.summary || {};
    resetStandardBomImport();
    context.notify?.(`标准BOM覆盖完成：${Number(summary.nodeCount || 0)}个节点，${Number(summary.materialCount || 0)}种物料`);
  } catch (error) {
    if (error?.preview) importState.preview = error.preview;
    importState.error = error instanceof Error ? error.message : "标准BOM覆盖失败";
  } finally {
    importState.saving = false;
  }
}

async function downloadStandardBomImportTemplate() {
  if (importBusy.value) return;
  try {
    const response = await apiFetchRaw(
      STANDARD_BOM_IMPORT_TEMPLATE_API,
      {},
      null,
      { timeoutMs: 30000 },
    );
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "产品BOM导入模板.xlsx";
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  } catch (error) {
    context.notify?.(`导入模板下载失败：${error instanceof Error ? error.message : "请稍后重试"}`);
  }
}

function standardBomDownloadFilename(response) {
  const disposition = String(response?.headers?.get?.("Content-Disposition") || "");
  const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].trim());
    } catch {
      // Fall through to a local filename when the response header is malformed.
    }
  }
  return standardBomExportFilename(selectedProduct.value || {});
}

async function exportStandardBom() {
  if (!canManage.value || !selectedProductId.value || !currentBom.value || bomExporting.value) return;
  bomExporting.value = true;
  try {
    const response = await apiFetchRaw(
      STANDARD_BOM_EXPORT_API,
      {},
      { productId: selectedProductId.value },
      { timeoutMs: 120000 },
    );
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = standardBomDownloadFilename(response);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
    context.notify?.(`已导出 ${Number(response.headers.get("X-BOM-Node-Count") || currentBom.value?.nodeCount || 0)} 个BOM节点`);
  } catch (error) {
    context.notify?.(`标准BOM导出失败：${error instanceof Error ? error.message : "请稍后重试"}`);
  } finally {
    bomExporting.value = false;
  }
}

function toggleExpanded(clientId) {
  const next = new Set(effectiveExpandedNodeIds.value);
  if (next.has(clientId)) next.delete(clientId);
  else next.add(clientId);
  setEffectiveExpandedNodeIds(next);
}

function scheduleMaterialSearch() {
  window.clearTimeout(materialSearchTimer);
  materialSearchTimer = window.setTimeout(loadMaterialRows, 220);
}

async function loadMaterialRows() {
  const sequence = ++materialRequestSequence;
  materialPicker.loading = true;
  materialPicker.error = "";
  try {
    const data = await apiGet(MATERIALS_API, { page: 1, pageSize: 100, q: materialPicker.keyword });
    if (sequence !== materialRequestSequence) return;
    materialPicker.rows = (Array.isArray(data?.items) ? data.items : [])
      .map(normalizeMaterial)
      .filter(material => material.materialStatus !== "废弃");
  } catch (error) {
    if (sequence !== materialRequestSequence) return;
    materialPicker.error = error instanceof Error ? error.message : "物料加载失败";
  } finally {
    if (sequence === materialRequestSequence) materialPicker.loading = false;
  }
}

function openMaterialPicker(parentClientId = "") {
  if (!editing.value) return;
  materialPicker.parentClientId = parentClientId;
  materialPicker.keyword = "";
  materialPicker.rows = [];
  materialPicker.error = "";
  materialPicker.open = true;
  loadMaterialRows();
  nextTick(() => materialSearchInput.value?.focus?.());
}

function closeMaterialPicker() {
  materialPicker.open = false;
  materialPicker.parentClientId = "";
  materialPicker.keyword = "";
  materialPicker.rows = [];
  materialPicker.error = "";
}

function selectMaterial(material) {
  const parent = materialPicker.parentClientId ? draftNodeById.value.get(materialPicker.parentClientId) : null;
  const siblings = draftChildrenByParent.value.get(materialPicker.parentClientId || "") || [];
  const clientId = `tmp-${Date.now()}-${++temporaryNodeSequence}`;
  draftNodes.value.push({
    ...normalizeMaterial(material),
    persistedId: 0,
    clientId,
    parentClientId: materialPicker.parentClientId || "",
    materialId: Number(material.id),
    materialRevision: String(material.revision || ""),
    nodeType: inferNodeType(material),
    quantity: "1",
    sortOrder: siblings.length + 1,
    remark: "",
    sourceFields: {},
  });
  if (parent) {
    const next = new Set(effectiveExpandedNodeIds.value);
    next.add(parent.clientId);
    setEffectiveExpandedNodeIds(next);
  }
  closeMaterialPicker();
  saveState.value = "idle";
}

function normalizeSiblingOrder(parentClientId) {
  (draftChildrenByParent.value.get(parentClientId || "") || []).forEach((node, index) => {
    node.sortOrder = index + 1;
  });
}

function moveNode(node, direction) {
  const siblings = (draftChildrenByParent.value.get(node.parentClientId || "") || [])
    .filter(item => Boolean(item.deleted) === Boolean(node.deleted));
  const index = siblings.findIndex(item => item.clientId === node.clientId);
  const target = index + direction;
  if (index < 0 || target < 0 || target >= siblings.length) return;
  const currentOrder = siblings[index].sortOrder;
  siblings[index].sortOrder = siblings[target].sortOrder;
  siblings[target].sortOrder = currentOrder;
  draftNodes.value = [...draftNodes.value];
  normalizeSiblingOrder(node.parentClientId);
  saveState.value = "idle";
}

function unlinkNodeNow(node) {
  pendingUnlinkNodeId.value = "";
  const unlinkIds = new Set([node.clientId]);
  let changed = true;
  while (changed) {
    changed = false;
    draftNodes.value.forEach(item => {
      if (unlinkIds.has(item.parentClientId) && !unlinkIds.has(item.clientId)) {
        unlinkIds.add(item.clientId);
        changed = true;
      }
    });
  }
  if (focusedNodeId.value && unlinkIds.has(focusedNodeId.value)) focusedNodeId.value = "";
  if (activeTreeNodeId && unlinkIds.has(activeTreeNodeId)) activeTreeNodeId = "";
  draftNodes.value = draftNodes.value.filter(item => !unlinkIds.has(item.clientId));
  normalizeSiblingOrder(node.parentClientId);
  saveState.value = "idle";
}

function beginUnlinkNode(node) {
  pendingUnlinkNodeId.value = node?.clientId || "";
}

function cancelPendingUnlink() {
  pendingUnlinkNodeId.value = "";
}

function confirmUnlinkNode(node) {
  if (!node || pendingUnlinkNodeId.value !== node.clientId) return;
  unlinkNodeNow(node);
}

function handlePendingUnlinkPointerDown(event) {
  if (!pendingUnlinkNodeId.value) return;
  const target = event?.target;
  if (target instanceof Element && target.closest(".bom-unlink-confirm")) return;
  cancelPendingUnlink();
}

function handlePendingUnlinkFocusIn(event) {
  if (!pendingUnlinkNodeId.value) return;
  const target = event?.target;
  if (target instanceof Element && target.closest(".bom-unlink-confirm")) return;
  cancelPendingUnlink();
}

function setDraftNodeField(clientId, field, value) {
  const draft = draftNodes.value.find(row => row.clientId === clientId);
  if (draft) draft[field] = value;
}

function sanitizeQuantity(node) {
  node = draftNodes.value.find(row => row.clientId === node.clientId) || node;
  const value = String(node.quantity || "").trim();
  if (!/^\d+(?:\.\d{0,6})?$/.test(value) || Number(value) <= 0) {
    node.quantity = "1";
    context.notify?.("数量必须大于0，最多保留6位小数");
  }
  saveState.value = "idle";
}

async function saveStructure() {
  if (!selectedProduct.value || !editing.value || saveState.value === "saving") return;
  const invalid = draftNodes.value.find(node => !validQuantityNumber(node.quantity));
  if (invalid) {
    context.notify?.("BOM中存在无效数量");
    return;
  }
  saveState.value = "saving";
  try {
    const payload = {
      productId: selectedProduct.value.id,
      productRevision: productRevision.value,
      seedFromLegacy: false,
      nodes: draftNodes.value.map(node => ({
        clientId: node.clientId,
        parentClientId: node.parentClientId || "",
        materialId: node.materialId,
        materialRevision: node.materialRevision,
        nodeType: node.nodeType,
        quantity: node.quantity,
        sortOrder: node.sortOrder,
        remark: node.remark || "",
        sourceFields: sourceFieldsForNodeSave(node),
      })),
    };
    const response = currentBom.value
      ? await apiPatch(STANDARD_BOM_API, { ...payload, revision: currentBom.value.revision })
      : await apiPost(STANDARD_BOM_API, payload);
    currentBom.value = response?.item || currentBom.value;
    productRevision.value = String(response?.productRevision || productRevision.value);
    resetDraftFromBom();
    await context.loadProductDetail?.(selectedProduct.value.id, true);
    saveState.value = "saved";
    context.notify?.("标准BOM已保存");
    window.clearTimeout(savedStateTimer);
    savedStateTimer = window.setTimeout(() => { saveState.value = "idle"; }, 1800);
  } catch (error) {
    saveState.value = "idle";
    context.notify?.(error instanceof Error ? error.message : "标准BOM保存失败");
  }
}

function openMaterialDetail(row) {
  context.openProductBomMaterialDetail?.({
    id: row.materialId || row.id,
    materialCode: row.materialCode,
    materialName: row.materialName,
    materialSpec: row.materialSpec,
    materialCategory: row.materialCategory,
    supplyType: row.supplyType,
    materialStatus: row.materialStatus,
    revision: row.materialRevision || row.revision,
  });
}

function handleMaterialRowClick(row, event) {
  const target = event?.target;
  if (target instanceof Element && target.closest("button, input, select, textarea, a, [contenteditable='true']")) return;
  openMaterialDetail(row);
}

onMounted(async () => {
  document.addEventListener("pointerdown", handlePendingUnlinkPointerDown, true);
  document.addEventListener("focusin", handlePendingUnlinkFocusIn, true);
  const contextRows = Array.isArray(context.products?.value) ? context.products.value.map(normalizeProduct) : [];
  if (contextRows.length && !productDirectory.value.length) productDirectory.value = contextRows;
  if (productDomainOptions.value.length && !productDomainOptions.value.includes(productFilters.productDomain)) {
    productFilters.productDomain = productDomainOptions.value.includes(DEFAULT_PRODUCT_DOMAIN)
      ? DEFAULT_PRODUCT_DOMAIN
      : (productDomainOptions.value[0] || "");
  }
  await nextTick();
  productFilterReloadEnabled = true;
  reloadProducts();
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handlePendingUnlinkPointerDown, true);
  document.removeEventListener("focusin", handlePendingUnlinkFocusIn, true);
  productRequestSequence += 1;
  bomRequestSequence += 1;
  materialRequestSequence += 1;
  productFilterReloadEnabled = false;
  window.clearTimeout(productReloadTimer);
  window.clearTimeout(materialSearchTimer);
  window.clearTimeout(savedStateTimer);
  window.cancelAnimationFrame(treePathFrame);
  context.reportState?.("structure", {dirty:false,busy:false});
});
</script>

<template>
  <div class="standard-bom-workspace grid h-full min-h-0 min-w-0 grid-cols-[360px_minmax(0,1fr)] overflow-hidden bg-slate-50">
    <aside class="standard-bom-product-sidebar flex min-h-0 flex-col border-r border-slate-200 bg-white">
      <div class="shrink-0 space-y-2 border-b border-slate-100 p-3">
        <div class="bom-product-filter-grid grid grid-cols-2 gap-1.5">
          <ProductArchiveTableFilterMenu
            v-model="productFilters.productDomain"
            :options="productDomainOptions"
            placeholder="全部产品域"
            :searchable="false"
            :clearable="false"
            menu-width-class="w-[180px]"
            aria-label="产品域筛选"
          />
          <ProductArchiveTableFilterMenu
            v-model="productFilters.levelTwo"
            :options="productLevelTwoOptions"
            placeholder="二级分类"
            :searchable="false"
            menu-width-class="w-[180px]"
            aria-label="二级分类筛选"
          />
          <ProductArchiveTableFilterMenu
            v-model="productFilters.category"
            :options="productCategoryOptions"
            placeholder="三级分类"
            :searchable="false"
            menu-width-class="w-[180px]"
            :align-right="true"
            :disabled="!productFilters.levelTwo"
            aria-label="三级分类筛选"
          />
          <ProductArchiveTableFilterMenu
            v-model="productFilters.levelFour"
            :options="productFourthCategoryOptions"
            placeholder="四级分类"
            :searchable="false"
            menu-width-class="w-[180px]"
            :align-right="true"
            :disabled="!productFilters.category"
            aria-label="四级分类筛选"
          />
        </div>
        <label class="flex h-9 items-center gap-2 rounded-md border border-slate-200 bg-white px-3 focus-within:border-blue-300 focus-within:ring-2 focus-within:ring-blue-100">
          <Search class="h-4 w-4 shrink-0 text-slate-400" />
          <input v-model.trim="productSearch" type="search" class="min-w-0 flex-1 border-0 bg-transparent text-sm outline-none placeholder:text-slate-300" placeholder="搜索产品名称、型号或编号" />
        </label>
      </div>

      <div v-if="productsLoading && !products.length" class="flex min-h-0 flex-1 items-center justify-center gap-2 text-sm text-slate-400">
        <LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载产品
      </div>
      <div v-else-if="productsError && !products.length" class="flex min-h-0 flex-1 flex-col items-center justify-center gap-3 px-4 text-center text-sm text-red-600">
        <span>{{ productsError }}</span>
        <button type="button" class="h-8 rounded-md border border-red-200 bg-white px-3 text-xs font-semibold hover:bg-red-50" @click="loadProducts(true)">重试</button>
      </div>
      <div
        v-else
        ref="productListScroll"
        class="bom-product-list-scroll min-h-0 flex-1 overflow-auto p-2"
        style="scrollbar-width:thin"
        @scroll.passive="handleProductListScroll"
      >
        <button
          v-for="product in filteredProducts"
          :key="product.id"
          type="button"
          class="bom-product-row group mb-1 flex min-h-[58px] w-full items-center gap-2.5 rounded-md border px-2.5 py-1.5 text-left transition-colors"
          :class="selectedProductId === product.id ? 'is-selected' : 'border-transparent text-slate-700 hover:border-slate-200 hover:bg-slate-50'"
          :aria-current="selectedProductId === product.id ? 'true' : undefined"
          @click="selectProduct(product)"
        >
          <span
            class="bom-product-thumbnail flex h-11 w-11 shrink-0 items-center justify-center overflow-hidden rounded-md border border-slate-200 bg-slate-50 text-slate-300"
            :style="{ backgroundColor: product.imageTone }"
          >
            <img
              v-if="productImageSrc(product)"
              :src="productImageSrc(product)"
              alt=""
              loading="lazy"
              decoding="async"
              class="h-full w-full object-cover"
              @error="handleProductImageError(product)"
            />
            <Boxes v-else class="h-5 w-5" />
          </span>
          <span class="min-w-0 flex-1">
            <span class="block truncate text-[13px] font-semibold" :title="productTitle(product)">{{ productTitle(product) }}</span>
            <span class="bom-product-meta mt-0.5 block truncate text-[11px] text-slate-400" :title="productListMeta(product)">{{ productListMeta(product) }}</span>
          </span>
        </button>
        <div v-if="productsLoading && products.length" class="flex h-11 items-center justify-center gap-2 text-xs font-medium text-slate-400">
          <LoaderCircle class="h-3.5 w-3.5 animate-spin text-blue-600" />正在加载更多
        </div>
        <div v-else-if="productsError && products.length" class="flex h-11 items-center justify-center gap-2 text-xs text-red-600">
          <span>继续加载失败</span>
          <button type="button" class="font-semibold text-blue-600 hover:text-blue-700" @click="loadNextProductPage">重试</button>
        </div>
        <div v-if="!filteredProducts.length" class="py-12 text-center text-sm text-slate-400">暂无匹配产品</div>
      </div>
    </aside>

    <main class="flex min-h-0 min-w-0 flex-col overflow-hidden bg-slate-50/80">
      <div v-if="!selectedProduct" class="flex min-h-0 flex-1 items-center justify-center text-sm text-slate-400">请选择产品</div>
      <template v-else>
        <header class="shrink-0 border-b border-slate-100 bg-slate-50/90 px-4 py-3">
          <div class="flex flex-wrap items-start justify-between gap-3">
            <div class="min-w-0">
              <div class="flex min-w-0 items-center gap-2">
                <GitBranch class="h-5 w-5 shrink-0 text-blue-600" />
                <h2 class="truncate text-base font-bold text-slate-900">{{ productTitle(selectedProduct) }}</h2>
              </div>
              <div class="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-400">
                <span class="font-mono">{{ selectedProduct.kingdeeCode || '-' }}</span>
                <span>{{ productMeta(selectedProduct) }}</span>
              </div>
            </div>
            <div class="flex flex-wrap items-center justify-end gap-2">
              <button v-if="canManage && currentBom && !editing" type="button" class="bom-secondary-button" :disabled="bomLoading || bomExporting" @click="exportStandardBom">
                <LoaderCircle v-if="bomExporting" class="h-3.5 w-3.5 animate-spin" /><Upload v-else class="h-3.5 w-3.5" />{{ bomExporting ? '导出中' : '导出' }}
              </button>
              <button v-if="canManage && !editing" type="button" class="bom-warning-button" :disabled="bomLoading || bomExporting" @click="openStandardBomImport">
                <Download class="h-3.5 w-3.5" />导入
              </button>
              <button v-if="currentBomEditable && !editing && !bomLoading" type="button" class="bom-primary-button" @click="startEditing">
                <Pencil class="h-3.5 w-3.5" />编辑
              </button>
              <template v-if="editing">
                <button type="button" class="bom-secondary-button" :disabled="saveState === 'saving'" @click="cancelEditing"><X class="h-3.5 w-3.5" />取消</button>
                <button type="button" class="bom-primary-button min-w-[92px]" :disabled="saveState === 'saving' || !draftDirty" @click="saveStructure">
                  <LoaderCircle v-if="saveState === 'saving'" class="h-3.5 w-3.5 animate-spin" />
                  <Check v-else-if="saveState === 'saved'" class="h-3.5 w-3.5" />
                  <Save v-else class="h-3.5 w-3.5" />
                  {{ saveState === 'saving' ? '保存中' : (saveState === 'saved' ? '已保存' : '保存') }}
                </button>
              </template>
            </div>
          </div>
        </header>

        <div v-if="bomError" class="shrink-0 border-b border-red-100 bg-red-50 px-4 py-2 text-center text-xs font-semibold text-red-600">{{ bomError }}</div>

        <div v-if="bomLoading" class="flex min-h-0 flex-1 items-center justify-center gap-2 text-sm text-slate-400">
          <LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载标准BOM
        </div>
        <template v-else>
          <ProductArchiveBomCurrentPath
            ref="bomCurrentPath"
            :nodes="draftNodes"
            :focused-node-id="focusedNodeId"
            @locate="locateTreeNode"
            @exit-focus="exitTreeFocus"
          />

          <div ref="treeScrollContainer" class="standard-bom-tree-scroll standard-bom-tree-scrollbar product-table-drag-scroll min-h-0 flex-1 cursor-grab overflow-auto overscroll-contain active:cursor-grabbing [scrollbar-width:none]" @scroll.passive="scheduleTreePathUpdate" @pointerdown="context.startTableLongDrag" @click.capture="context.captureTableLongDragClick">
            <table class="standard-bom-grid-table standard-bom-tree-table w-full table-fixed border-separate border-spacing-0 text-sm" :style="{ minWidth: `${treeTableMinWidth}px` }">
              <colgroup>
                <col :style="{ width: `${TREE_SEQUENCE_COLUMN_WIDTH}px` }" /><col :style="{ width: `${TREE_STRUCTURE_COLUMN_WIDTH}px` }" /><col :style="{ width: `${TREE_MATERIAL_CODE_COLUMN_WIDTH}px` }" /><col class="w-[120px]" /><col class="w-[100px]" /><col class="w-[90px]" /><col class="w-[100px]" /><col class="w-[110px]" /><col class="w-[230px]" /><col class="w-[118px]" /><col class="w-[138px]" /><col class="w-[180px]" /><col class="w-[180px]" /><col class="w-[140px]" /><col class="w-[150px]" /><col class="w-[110px]" /><col class="w-[110px]" /><col class="w-[110px]" /><col class="w-[110px]" /><col class="w-[110px]" /><col class="w-[110px]" /><col v-if="editing" class="w-[150px]" />
              </colgroup>
              <thead class="sticky top-0 z-40 text-slate-700" :style="{ zIndex: 100 }">
                <tr>
                  <th class="bom-sequence-head border-b border-r border-slate-200 px-2 py-2 text-center">序号</th>
                  <th class="bom-structure-material-head border-b border-r border-slate-200 px-3 py-2 text-center">物料名称 / 规格</th>
                  <th class="bom-material-code-head border-b border-r border-slate-200 px-3 py-2 text-center">物料代码</th>
                  <th class="bom-material-category-head border-b border-r border-slate-200 px-3 py-2 text-center">物料分类</th>
                  <th class="bom-supply-type-head border-b border-r border-slate-200 px-3 py-2 text-center">来源类型</th>
                  <th class="border-b border-r border-slate-200 px-3 py-2 text-center">单位</th>
                  <th class="border-b border-r border-slate-200 px-3 py-2 text-center">基本数量</th>
                  <th class="border-b border-r border-slate-200 px-3 py-2 text-center">合计数量</th>
                  <th class="border-b border-r border-slate-200 px-3 py-2 text-center">车间工艺</th>
                  <th class="border-b border-r border-slate-200 px-2 py-2 text-center">图纸确认</th>
                  <th class="border-b border-r border-slate-200 px-2 py-2 text-center">车间打样确认</th>
                  <th class="border-b border-r border-slate-200 px-3 py-2 text-center">物料新代码（新BOM系统）</th>
                  <th class="border-b border-r border-slate-200 px-3 py-2 text-center">物料全称</th>
                  <th class="border-b border-r border-slate-200 px-3 py-2 text-center">物料简称</th>
                  <th class="border-b border-r border-slate-200 px-3 py-2 text-center">材料</th>
                  <th class="border-b border-r border-slate-200 px-3 py-2 text-center">净重</th>
                  <th class="border-b border-r border-slate-200 px-3 py-2 text-center">毛重</th>
                  <th class="border-b border-r border-slate-200 px-3 py-2 text-center">计时工时（时）</th>
                  <th class="border-b border-r border-slate-200 px-3 py-2 text-center">计时工价（元）</th>
                  <th class="border-b border-r border-slate-200 px-3 py-2 text-center">计件工时（时）</th>
                  <th class="border-b border-r border-slate-200 px-3 py-2 text-center">计件工价（元）</th>
                  <th v-if="editing" class="bom-operation-head border-b border-r border-slate-200 px-3 py-2 text-center">操作</th>
                </tr>
                <tr class="bom-tree-search-row">
                  <th class="bom-sequence-search-head border-b border-r border-slate-200"></th>
                  <th class="bom-structure-search-head border-b border-r border-slate-200 px-2 py-1">
                    <div class="bom-tree-search-control" :class="{ 'is-active': treeTextSearchActive }">
                      <Search class="h-3.5 w-3.5 shrink-0 text-slate-400" />
                      <input
                        v-model.trim="treeSearch"
                        type="search"
                        class="bom-tree-search-input min-w-0 flex-1 border-0 bg-transparent text-left text-xs font-medium text-slate-700 outline-none placeholder:text-slate-300"
                        placeholder="搜索物料名称或规格"
                        aria-label="搜索物料名称或规格"
                        @keydown.esc.stop="clearTreeTextSearch"
                      />
                      <span v-if="treeTextSearchActive" class="bom-tree-search-count" :class="treeSearchMatchCount ? 'text-blue-700' : 'text-red-600'">{{ treeSearchMatchCount }}项</span>
                      <button v-if="treeTextSearchActive" type="button" class="bom-tree-search-clear" title="清空名称或规格搜索" aria-label="清空名称或规格搜索" @click="clearTreeTextSearch">
                        <X class="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </th>
                  <th class="bom-material-code-search-head border-b border-r border-slate-200 px-2 py-1">
                    <div class="bom-tree-search-control" :class="{ 'is-active': treeCodeSearchActive }">
                      <Search class="h-3.5 w-3.5 shrink-0 text-slate-400" />
                      <input
                        v-model.trim="treeCodeSearch"
                        type="search"
                        class="bom-tree-search-input min-w-0 flex-1 border-0 bg-transparent text-left text-xs font-medium text-slate-700 outline-none placeholder:text-slate-300"
                        placeholder="搜索物料代码"
                        aria-label="搜索物料代码"
                        @keydown.esc.stop="clearTreeCodeSearch"
                      />
                      <span v-if="treeCodeSearchActive" class="bom-tree-search-count" :class="treeSearchMatchCount ? 'text-blue-700' : 'text-red-600'">{{ treeSearchMatchCount }}项</span>
                      <button v-if="treeCodeSearchActive" type="button" class="bom-tree-search-clear" title="清空物料代码搜索" aria-label="清空物料代码搜索" @click="clearTreeCodeSearch">
                        <X class="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </th>
                  <th class="bom-material-category-search-head border-b border-r border-slate-200 px-1 py-1">
                    <ProductArchiveTableFilterMenu
                      v-model="treeMaterialCategoryFilter"
                      :options="MATERIAL_CATEGORY_OPTIONS"
                      placeholder="筛选"
                      search-placeholder="搜索物料分类"
                      :searchable="true"
                      menu-width-class="w-[150px]"
                      aria-label="物料分类筛选"
                    />
                  </th>
                  <th class="bom-supply-type-search-head border-b border-r border-slate-200 px-1 py-1">
                    <ProductArchiveTableFilterMenu
                      v-model="treeSupplyTypeFilter"
                      :options="treeSupplyTypeOptions"
                      placeholder="筛选"
                      search-placeholder="搜索来源类型"
                      :searchable="true"
                      menu-width-class="w-[150px]"
                      aria-label="来源类型筛选"
                    />
                  </th>
                  <th class="border-b border-r border-slate-200 bg-white"></th>
                  <th class="border-b border-r border-slate-200 bg-white"></th>
                  <th class="border-b border-r border-slate-200 bg-white"></th>
                  <th class="bom-workshop-process-search-head border-b border-r border-slate-200 px-1 py-1">
                    <ProductArchiveTableFilterMenu
                      v-model="treeWorkshopProcessFilter"
                      :options="treeWorkshopProcessOptions"
                      placeholder="筛选"
                      search-placeholder="搜索车间工艺"
                      :searchable="true"
                      menu-width-class="w-[180px]"
                      aria-label="车间工艺筛选"
                    />
                  </th>
                  <th class="border-b border-r border-slate-200 bg-white"></th>
                  <th class="border-b border-r border-slate-200 bg-white"></th>
                  <th v-for="field in 10" :key="`extended-search-${field}`" class="border-b border-r border-slate-200 bg-white"></th>
                  <th v-if="editing" class="bom-operation-search-head border-b border-slate-200 bg-white px-2 py-1">
                    <button type="button" class="bom-operation-add-button" @click="openMaterialPicker('')">
                      <Plus class="h-3.5 w-3.5" />新增顶层
                    </button>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="(node, index) in visibleTreeRows"
                  :key="node.clientId"
                  class="standard-bom-tree-row"
                  :class="{ 'is-branch-row': node.hasChildren, 'is-search-match': node.searchMatched, 'is-search-context': treeSearchActive && !node.searchMatched, 'is-discarded': node.deleted, 'is-unlink-pending': pendingUnlinkNodeId === node.clientId }"
                  :data-tree-client-id="node.clientId"
                  :data-tree-depth="node.depth"
                  :data-tree-view-depth="node.viewDepth"
                  :data-tree-outline="node.outlineNumber"
                  :data-search-role="node.searchMatched ? 'match' : (treeSearchActive ? 'context' : '')"
                  @click="handleMaterialRowClick(node, $event)"
                >
                  <td class="bom-sequence-cell border-b border-r border-slate-100 px-2 py-1.5 text-center font-mono text-xs text-slate-400">{{ index + 1 }}</td>
                  <td class="bom-structure-material-cell border-b border-r border-slate-100">
                    <div
                      class="bom-outline-track"
                      :class="{ 'has-expanded-children': node.hasChildren && effectiveExpandedNodeIds.has(node.clientId) }"
                      :style="{ '--tree-child-axis': `${18 + ((node.viewDepth + 1) * 20)}px` }"
                    >
                      <span v-for="(continues, index) in node.ancestorContinuations" :key="index" class="bom-outline-guide" :class="{ 'is-continuing': continues }" aria-hidden="true"></span>
                      <span class="bom-outline-branch" :class="{ 'is-first': node.isFirstSibling, 'is-last': node.isLastSibling, 'is-root': node.viewDepth === 0 }">
                        <button v-if="node.hasChildren" type="button" class="bom-outline-toggle" :title="effectiveExpandedNodeIds.has(node.clientId) ? '收起' : '展开'" :aria-expanded="effectiveExpandedNodeIds.has(node.clientId)" @click.stop="toggleExpanded(node.clientId)">
                          <ChevronDown v-if="effectiveExpandedNodeIds.has(node.clientId)" class="h-3.5 w-3.5" />
                          <ChevronRight v-else class="h-3.5 w-3.5" />
                        </button>
                        <span v-else class="bom-outline-dot"></span>
                      </span>
                      <span class="bom-outline-number" :class="{ 'is-parent': node.hasChildren }" :title="`第 ${node.depth + 1} 级`">{{ node.levelMarker }}</span>
                      <div class="bom-material-copy min-w-0 flex-1 text-left">
                        <span class="bom-material-name text-[13px] font-medium text-slate-700" :title="node.materialName"><span :class="{ 'bom-search-hit': node.searchNameMatched }">{{ node.materialName || '-' }}</span></span>
                        <span class="bom-material-spec mt-0.5 text-[10px] text-slate-400" :title="node.materialSpec || ''"><span :class="{ 'bom-search-hit': node.searchSpecMatched }">{{ node.materialSpec || '-' }}</span></span>
                      </div>
                      <span v-if="node.searchMatched" class="bom-search-match-badge">匹配</span>
                    </div>
                  </td>
                  <td class="bom-material-code-cell border-b border-r border-slate-100 px-3 py-1.5 text-center"><div class="truncate font-mono text-xs text-slate-600" :title="node.materialCode"><span :class="{ 'bom-search-hit': node.searchCodeMatched }">{{ node.materialCode || '-' }}</span></div></td>
                  <td class="bom-material-category-cell border-b border-r border-slate-100 px-2 py-1.5 text-center text-xs font-semibold text-slate-600">{{ node.materialCategory || '-' }}</td>
                  <td class="bom-supply-type-cell border-b border-r border-slate-100 px-3 py-1.5 text-center text-xs font-semibold text-slate-500">{{ node.supplyType || '-' }}</td>
                  <td class="border-b border-r border-slate-100 px-3 py-1.5 text-center text-xs text-slate-500">{{ node.unit || '-' }}</td>
                  <td class="bom-local-quantity border-b border-r border-slate-100 px-2 py-1.5 text-center">
                    <input v-if="editing" :value="node.quantity" @input="setDraftNodeField(node.clientId, 'quantity', $event.target.value)" inputmode="decimal" class="h-8 w-full rounded-md border border-slate-200 bg-white px-2 text-center text-xs font-semibold text-slate-700 outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" @blur="sanitizeQuantity(node)" />
                    <span v-else class="font-mono text-xs font-semibold text-slate-700">{{ formatQuantity(node.quantity) }}</span>
                  </td>
                  <td class="bom-cumulative-quantity border-b border-r border-slate-100 px-3 py-1.5 text-center font-mono text-xs font-bold text-slate-700">{{ formatQuantity(node.extendedQuantity) }}</td>
                  <td class="border-b border-r border-slate-100 px-3 py-1.5">
                    <div v-if="node.workshopProcess.length" class="flex items-center justify-center overflow-hidden" :title="workshopProcessText(node.workshopProcess)">
                      <template v-for="(option, processIndex) in node.workshopProcess" :key="`${node.clientId}-workshop-process-${option}`">
                        <span v-if="processIndex" class="mx-1 shrink-0 text-xs font-bold text-slate-300" aria-hidden="true">→</span>
                        <span class="shrink-0 rounded-full border border-blue-100 bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-blue-700">{{ option }}</span>
                      </template>
                    </div>
                    <div v-else class="text-center text-xs font-semibold text-slate-400">-</div>
                  </td>
                  <td
                    v-for="field in BOM_CONFIRMATION_FIELDS"
                    :key="`${node.clientId}-${field.prefix}-confirmation`"
                    class="border-b border-r border-slate-100 px-2 py-1.5 text-center"
                  >
                    <span
                      class="inline-flex max-w-full items-center justify-center rounded border px-2 py-0.5 text-[11px] font-semibold"
                      :class="confirmationStatusClass(confirmationStatus(node, field.prefix))"
                      :title="confirmationStatusTitle(node, field.prefix)"
                    >
                      {{ confirmationStatus(node, field.prefix) }}
                    </span>
                  </td>
                  <td class="border-b border-r border-slate-100 px-3 py-1.5 text-center text-xs text-slate-600"><div class="truncate" :title="node.newMaterialCode">{{ displayMaterialValue(node.newMaterialCode) }}</div></td>
                  <td class="border-b border-r border-slate-100 px-3 py-1.5 text-center text-xs text-slate-600"><div class="truncate" :title="node.materialFullName">{{ displayMaterialValue(node.materialFullName) }}</div></td>
                  <td class="border-b border-r border-slate-100 px-3 py-1.5 text-center text-xs text-slate-600"><div class="truncate" :title="node.materialShortName">{{ displayMaterialValue(node.materialShortName) }}</div></td>
                  <td class="border-b border-r border-slate-100 px-3 py-1.5 text-center text-xs text-slate-600"><div class="truncate" :title="node.materialMaterial">{{ displayMaterialValue(node.materialMaterial) }}</div></td>
                  <td class="border-b border-r border-slate-100 px-3 py-1.5 text-center font-mono text-xs text-slate-600">{{ displayMaterialValue(node.netWeight) }}</td>
                  <td class="border-b border-r border-slate-100 px-3 py-1.5 text-center font-mono text-xs text-slate-600">{{ displayMaterialValue(node.grossWeight) }}</td>
                  <td class="border-b border-r border-slate-100 px-3 py-1.5 text-center font-mono text-xs text-slate-600">{{ displayMaterialValue(node.timedWorkHours) }}</td>
                  <td class="border-b border-r border-slate-100 px-3 py-1.5 text-center font-mono text-xs text-slate-600">{{ displayMaterialValue(node.timedWorkPrice) }}</td>
                  <td class="border-b border-r border-slate-100 px-3 py-1.5 text-center font-mono text-xs text-slate-600">{{ displayMaterialValue(node.pieceWorkHours) }}</td>
                  <td class="border-b border-r border-slate-100 px-3 py-1.5 text-center font-mono text-xs text-slate-600">{{ displayMaterialValue(node.pieceWorkPrice) }}</td>
                  <td v-if="editing" class="bom-operation-cell border-b border-slate-100 px-2 py-1.5">
                    <div v-if="pendingUnlinkNodeId === node.clientId" class="bom-unlink-confirm" @click.stop>
                      <button type="button" class="bom-inline-action bom-inline-action-danger" @click="confirmUnlinkNode(node)">解绑</button>
                      <button type="button" class="bom-inline-action bom-inline-action-muted" @click="cancelPendingUnlink">取消</button>
                    </div>
                    <div v-else class="flex items-center justify-center gap-1">
                      <button type="button" class="bom-icon-button text-blue-600" title="新增下级" @click.stop="openMaterialPicker(node.clientId)"><Plus class="h-3.5 w-3.5" /></button>
                      <div class="bom-reorder-control" role="group" aria-label="调整顺序">
                        <button type="button" class="bom-reorder-button" title="上移" aria-label="上移" @click.stop="moveNode(node, -1)"><ChevronUp class="h-3 w-3" /></button>
                        <button type="button" class="bom-reorder-button" title="下移" aria-label="下移" @click.stop="moveNode(node, 1)"><ChevronDown class="h-3 w-3" /></button>
                      </div>
                      <button type="button" class="bom-icon-button bom-unlink-button" title="解绑" aria-label="解绑" @click.stop="beginUnlinkNode(node)"><Link2Off class="h-3.5 w-3.5" /></button>
                    </div>
                  </td>
                </tr>
                <tr v-if="!visibleTreeRows.length">
                  <td :colspan="editing ? 22 : 21" class="h-64 border-b border-slate-100 text-center text-sm text-slate-400">
                    <div v-if="treeFilterActive" class="flex flex-col items-center justify-center gap-3">
                      <Search class="h-6 w-6 text-slate-300" />
                      <span>未找到匹配物料</span>
                      <button type="button" class="bom-secondary-button" @click="clearTreeFilters"><X class="h-3.5 w-3.5" />清空筛选</button>
                    </div>
                    <span v-else>当前BOM暂无节点</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

        </template>
      </template>
    </main>
  </div>

  <Teleport to="body">
    <div v-if="importState.open" v-floating-layer="context.floatingLayerBinding('standardBomImport')" class="bom-migrated fixed inset-0 flex items-center justify-center bg-slate-950/40 p-4" role="dialog" aria-modal="true" v-backdrop-dismiss="requestCloseStandardBomImport" @keydown.esc.stop.prevent="requestCloseStandardBomImport">
      <section class="flex h-[min(760px,88vh)] w-full max-w-[1040px] flex-col overflow-hidden rounded-[10px] bg-white shadow-2xl" @click.stop>
        <header class="flex shrink-0 items-center justify-between border-b border-slate-200 px-5 py-4">
          <div class="min-w-0">
            <h3 class="truncate text-base font-bold text-slate-950">导入覆盖标准BOM</h3>
            <p class="mt-1 truncate text-xs font-medium text-slate-400">{{ productTitle(selectedProduct) }} · {{ selectedProduct?.kingdeeCode || '-' }}</p>
          </div>
          <button type="button" class="bom-icon-button" title="关闭" :disabled="importBusy" @click="requestCloseStandardBomImport"><X class="h-5 w-5" /></button>
        </header>

        <nav class="flex shrink-0 items-start justify-center border-b border-slate-200 bg-white px-5 py-3" aria-label="BOM导入阶段">
          <button type="button" class="flex w-[112px] min-w-0 flex-col items-center text-center" @click="showStandardBomImportStage(1)">
            <span class="flex h-7 w-7 items-center justify-center rounded-full text-xs font-bold" :class="importActiveStage === 1 ? 'bg-blue-600 text-white' : 'bg-slate-200 text-slate-500'">1</span>
            <span class="mt-1.5 text-sm font-bold" :class="importActiveStage === 1 ? 'text-blue-700' : 'text-slate-500'">导入文件</span>
          </button>
          <div class="mx-2 mt-[13px] h-px w-24 bg-slate-200" aria-hidden="true"></div>
          <button type="button" class="flex w-[112px] min-w-0 flex-col items-center text-center disabled:cursor-default" :disabled="!importState.file" @click="showStandardBomImportStage(2)">
            <span class="flex h-7 w-7 items-center justify-center rounded-full text-xs font-bold" :class="importActiveStage === 2 ? 'bg-blue-600 text-white' : 'bg-slate-200 text-slate-500'">2</span>
            <span class="mt-1.5 text-sm font-bold" :class="importActiveStage === 2 ? 'text-blue-700' : 'text-slate-500'">导入预览</span>
          </button>
        </nav>

        <div ref="importScrollContainer" class="min-h-0 flex-1 overflow-auto bg-slate-50" style="scrollbar-width:thin">
          <section v-if="importActiveStage === 1" ref="importFileStage" class="scroll-mt-2 bg-white p-5">
            <div class="mb-4 flex items-center justify-between gap-4 border-b border-slate-100 pb-3">
              <div class="min-w-0">
                <div class="flex items-center gap-2 text-sm font-bold text-slate-800">
                  <span class="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-blue-50 text-blue-600">
                    <FileSpreadsheet class="h-4 w-4" />
                  </span>
                  <span class="truncate">产品BOM导入模板</span>
                </div>
                <p class="mt-1 pl-9 text-xs font-medium text-slate-400">当前产品BOM全部字段 · 含填写说明和选项</p>
              </div>
              <div class="flex shrink-0 items-center gap-2">
                <button type="button" class="bom-secondary-button" :disabled="!currentBom || bomExporting || importState.saving" :title="currentBom ? '下载当前产品BOM' : '当前产品暂无BOM'" @click="exportStandardBom">
                  <LoaderCircle v-if="bomExporting" class="h-3.5 w-3.5 animate-spin" /><Download v-else class="h-3.5 w-3.5" />
                  {{ bomExporting ? '下载中' : '下载当前BOM' }}
                </button>
                <button type="button" class="bom-template-button shrink-0" :disabled="importBusy" @click="downloadStandardBomImportTemplate">
                  <Download class="h-4 w-4" />
                  <span>下载导入模板</span>
                </button>
              </div>
            </div>
            <div v-if="importState.error && !importState.file" class="mb-4 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm font-semibold text-red-700">{{ importState.error }}</div>
            <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div class="flex items-center gap-2 text-sm font-bold text-slate-800"><FileSpreadsheet class="h-4 w-4 text-amber-600" />导入文件</div>
              <span class="text-xs font-semibold text-slate-400">XLS / XLSX · 最大 5MB · 23 个产品BOM字段</span>
            </div>
            <button
              type="button"
              class="flex min-h-[132px] w-full flex-col items-center justify-center rounded-md border-2 border-dashed px-5 py-5 text-center transition-colors"
              :class="importState.dragging ? 'border-amber-400 bg-amber-50' : 'border-slate-300 bg-slate-50 hover:border-amber-300 hover:bg-amber-50/60'"
              :disabled="importBusy"
              @click="openStandardBomImportFilePicker"
              @dragenter.prevent="importState.dragging = true"
              @dragover.prevent="importState.dragging = true"
              @dragleave.prevent="importState.dragging = false"
              @drop.prevent="handleStandardBomImportDrop"
            >
              <input ref="importFileInput" type="file" class="hidden" accept=".xls,.xlsx,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" @change="handleStandardBomImportFileChange" />
              <span class="mb-2 inline-flex h-10 w-10 items-center justify-center rounded-md bg-amber-100 text-amber-700"><Upload class="h-5 w-5" /></span>
              <span class="max-w-full truncate text-sm font-bold text-slate-800">{{ importState.file?.name || '拖入文件，或单击选择文件' }}</span>
            </button>
          </section>

          <section v-if="importActiveStage === 2 && importState.file" ref="importPreviewStage" class="scroll-mt-2 p-5">
            <div class="mb-3 flex flex-wrap items-center justify-between gap-3">
              <div class="flex items-center gap-2 text-sm font-bold text-slate-900"><GitBranch class="h-4 w-4 text-blue-600" />导入预览</div>
              <span v-if="Number(importPreviewSummary.errorRows || 0)" class="rounded-md border border-red-200 bg-red-50 px-2.5 py-1 text-xs font-bold text-red-700">{{ Number(importPreviewSummary.errorRows || 0) }} 条数据需处理</span>
            </div>

            <div v-if="importState.previewLoading" class="flex min-h-[220px] flex-col items-center justify-center rounded-md border border-slate-200 bg-white text-sm font-semibold text-slate-500">
              <LoaderCircle class="mb-3 h-7 w-7 animate-spin text-blue-600" />
              <span>正在解析 {{ importState.file?.name }}</span>
              <span class="mt-1 text-xs font-medium text-slate-400">正在校验层级、物料代码和数量</span>
            </div>

            <div v-else-if="importState.error && !importState.preview" class="flex min-h-[180px] flex-col items-center justify-center rounded-md border border-red-200 bg-red-50 px-6 text-center">
              <AlertTriangle class="mb-3 h-7 w-7 text-red-500" />
              <div class="text-sm font-bold text-red-700">文件解析失败</div>
              <div class="mt-1 text-xs leading-5 text-red-600">{{ importState.error }}</div>
              <button type="button" class="bom-secondary-button mt-4 border-red-200 text-red-700" @click="openStandardBomImportFilePicker">重新选择文件</button>
            </div>

            <template v-else-if="importState.preview">

            <div class="mb-3 grid overflow-hidden rounded-md border border-slate-200 bg-white lg:grid-cols-2">
              <section class="border-b border-slate-200 p-4 lg:border-b-0 lg:border-r">
                <div class="mb-3 text-xs font-bold text-slate-500">BOM结构覆盖</div>
                <div class="flex min-w-0 items-center gap-3">
                  <div class="min-w-[94px]">
                    <div class="text-xs font-semibold text-slate-400">当前结构</div>
                    <div class="mt-1 text-2xl font-bold text-slate-800">{{ Number(importPreviewSummary.currentNodeCount || 0) }}<span class="ml-1 text-xs font-semibold text-slate-400">个节点</span></div>
                  </div>
                  <ArrowRight class="h-5 w-5 shrink-0 text-slate-300" />
                  <div class="min-w-[94px]">
                    <div class="text-xs font-semibold text-blue-500">导入后</div>
                    <div class="mt-1 text-2xl font-bold text-blue-700">{{ Number(importPreviewSummary.nodeCount || 0) }}<span class="ml-1 text-xs font-semibold text-blue-400">个节点</span></div>
                  </div>
                  <span
                    v-if="Number(importPreviewSummary.nodeCountDelta || 0)"
                    class="ml-auto shrink-0 rounded-md px-2.5 py-1 text-xs font-bold"
                    :class="Number(importPreviewSummary.nodeCountDelta || 0) > 0 ? 'bg-emerald-50 text-emerald-700' : 'bg-red-50 text-red-700'"
                  >
                    净{{ Number(importPreviewSummary.nodeCountDelta || 0) > 0 ? '增加' : '减少' }} {{ Math.abs(Number(importPreviewSummary.nodeCountDelta || 0)) }}
                  </span>
                  <span v-else class="ml-auto shrink-0 rounded-md bg-slate-100 px-2.5 py-1 text-xs font-bold text-slate-600">数量不变</span>
                </div>
                <p class="mt-3 text-xs leading-5 text-slate-400">当前产品的BOM结构将完整替换为本次Excel中的层级结构。</p>
              </section>

              <section class="p-4">
                <div class="mb-3 text-xs font-bold text-slate-500">物料识别结果</div>
                <div class="flex items-end justify-between gap-4">
                  <div>
                    <div class="text-2xl font-bold text-slate-800">{{ Number(importPreviewSummary.materialCount || 0) }}<span class="ml-1 text-xs font-semibold text-slate-400">种不重复物料</span></div>
                    <p class="mt-1 text-xs text-slate-400">来自导入后的 {{ Number(importPreviewSummary.nodeCount || 0) }} 个BOM节点</p>
                  </div>
                  <div class="flex shrink-0 items-center gap-4 text-center">
                    <div><div class="text-lg font-bold text-blue-700">{{ Number(importPreviewSummary.reused || 0) }}</div><div class="text-[11px] font-semibold text-slate-400">引用现有</div></div>
                    <div class="h-8 w-px bg-slate-200"></div>
                    <div><div class="text-lg font-bold text-emerald-700">{{ Number(importPreviewSummary.created || 0) }}</div><div class="text-[11px] font-semibold text-slate-400">新增入库</div></div>
                  </div>
                </div>
                <p class="mt-3 text-xs leading-5 text-slate-400">相同物料代码只计为一种，所以物料种数可能少于BOM节点数。</p>
              </section>
            </div>

            <div v-if="Number(importPreviewSummary.unlinked || 0)" class="mb-3 flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2.5 text-xs leading-5 text-amber-900">
              <AlertTriangle class="mt-0.5 h-4 w-4 shrink-0" />
              <div>
                <div class="font-bold">{{ Number(importPreviewSummary.unlinked || 0) }} 个旧节点将不再保留</div>
                <div class="mt-0.5 text-amber-800">这些节点未出现在本次Excel中，只会解除它们与当前产品BOM的关系，不会删除物料档案。这是旧节点移除数，不是上面的净减少数。</div>
              </div>
            </div>

            <div class="mb-3 rounded-md bg-slate-100 px-3 py-2 text-xs leading-5 text-slate-600">
              <b class="text-slate-700">物料处理规则：</b>物料代码已存在时直接引用物料库资料，忽略Excel中的其他物料字段；代码不存在时，按Excel内容新增物料。
            </div>
            <div class="product-table-drag-scroll max-h-[350px] overflow-auto rounded-md border border-slate-200 bg-white [scrollbar-width:thin]" @pointerdown="context.startTableLongDrag" @click.capture="context.captureTableLongDragClick">
              <table class="standard-bom-import-tree-table w-full table-fixed border-separate border-spacing-0 text-xs" :style="{ minWidth: `${importPreviewTableMinWidth}px` }">
                <colgroup><col :style="{ width: `${importTreeColumnWidth}px` }" /><col class="w-[300px]" /><col class="w-[230px]" /><col class="w-[110px]" /><col class="w-[90px]" /><col class="w-[110px]" /></colgroup>
                <thead class="sticky top-0 z-10 bg-slate-100 text-slate-600">
                  <tr><th class="bom-tree-head border-b border-r border-slate-200 px-3 py-2 text-left">树结构</th><th class="border-b border-r border-slate-200 px-3 py-2 text-left">物料名称 / 物料代码</th><th class="border-b border-r border-slate-200 px-3 py-2 text-left">物料规格</th><th class="border-b border-r border-slate-200 px-3 py-2 text-center">来源类型</th><th class="border-b border-r border-slate-200 px-3 py-2 text-center">基本数量</th><th class="border-b border-slate-200 px-3 py-2 text-center">处理</th></tr>
                </thead>
                <tbody>
                  <tr v-for="entry in importPreviewTreeRows" :key="entry.rowNumber" class="hover:bg-blue-50/70" :class="standardBomImportEntryClass(entry)">
                    <td class="bom-import-tree-cell border-b border-r border-slate-100 px-2 py-2">
                      <div
                        class="bom-tree-track"
                        :class="{ 'has-children': entry.hasChildren, 'has-expanded-children': entry.hasChildren }"
                        :style="{ '--tree-child-axis': `${((entry.treeDepth + 1) * 22) + 11}px` }"
                        :title="`原表层次：${entry.level || '-'}；第 ${entry.treeDepth + 1} 层`"
                      >
                        <span v-for="(continues, index) in entry.ancestorContinuations" :key="index" class="bom-tree-guide-slot" :class="{ 'is-continuing': continues }" aria-hidden="true"></span>
                        <span class="bom-tree-branch" :class="{ 'is-first': entry.isFirstSibling, 'is-last': entry.isLastSibling, 'is-root': entry.treeDepth === 0 }" aria-hidden="true"></span>
                        <span class="bom-tree-node-dot" :class="{ 'has-children': entry.hasChildren }" aria-hidden="true"></span>
                      </div>
                    </td>
                    <td class="border-b border-r border-slate-100 px-2 py-2">
                      <div class="min-w-0">
                        <div class="truncate font-semibold text-slate-800" :title="entry.materialName">{{ entry.materialName || '-' }}</div>
                        <div class="mt-0.5 truncate font-mono text-[11px] text-slate-400">{{ entry.materialCode || '-' }}</div>
                        <div v-if="entry.errors?.length" class="mt-1 text-[11px] font-semibold text-red-600" :title="entry.errors.join('；')">{{ entry.errors.join('；') }}</div>
                      </div>
                    </td>
                    <td class="border-b border-r border-slate-100 px-3 py-2"><div class="truncate text-slate-600" :title="entry.materialSpec">{{ entry.materialSpec || '-' }}</div></td>
                    <td class="border-b border-r border-slate-100 px-3 py-2 text-center font-semibold text-slate-600">{{ entry.supplyType || '-' }}</td>
                    <td class="border-b border-r border-slate-100 px-3 py-2 text-center font-mono font-bold text-slate-700">{{ formatQuantity(entry.quantity) }} {{ entry.unit }}</td>
                    <td class="border-b border-slate-100 px-2 py-2 text-center"><span class="inline-flex rounded border px-2 py-0.5 text-[11px] font-bold" :class="standardBomImportActionClass(entry)">{{ entry.errors?.length ? '需处理' : entry.materialActionLabel }}</span></td>
                  </tr>
                </tbody>
              </table>
            </div>
            </template>
          </section>
        </div>

        <footer class="flex shrink-0 items-center justify-end gap-2 border-t border-slate-200 bg-white px-5 py-3">
          <button type="button" class="bom-secondary-button" :disabled="importBusy" @click="requestCloseStandardBomImport"><X class="h-3.5 w-3.5" />取消</button>
          <button v-if="importState.file" type="button" class="bom-secondary-button border-amber-300 text-amber-700" :disabled="importBusy" @click="previewStandardBomImport">
            <LoaderCircle v-if="importState.previewLoading" class="h-3.5 w-3.5 animate-spin" /><RefreshCw v-else class="h-3.5 w-3.5" />
            {{ importState.previewLoading ? '解析中' : '重新解析' }}
          </button>
          <button type="button" class="bom-warning-button min-w-[100px]" :disabled="!importCanConfirm" @click="confirmStandardBomImport">
            <LoaderCircle v-if="importState.saving" class="h-3.5 w-3.5 animate-spin" /><Check v-else class="h-3.5 w-3.5" />
            {{ importState.saving ? '覆盖中' : '确认覆盖' }}
          </button>
        </footer>
      </section>
    </div>
  </Teleport>

  <Teleport to="body">
    <div v-if="materialPicker.open" v-floating-layer="context.floatingLayerBinding('standardBomMaterialPicker')" class="bom-migrated fixed inset-0 flex items-center justify-center bg-slate-950/40 p-4" role="dialog" aria-modal="true" v-backdrop-dismiss="closeMaterialPicker" @keydown.esc.stop.prevent="closeMaterialPicker">
      <section class="flex h-[min(680px,84vh)] w-full max-w-[860px] flex-col overflow-hidden rounded-[10px] bg-white shadow-2xl" @click.stop>
        <header class="flex shrink-0 items-center justify-between border-b border-slate-200 px-5 py-4">
          <div><h3 class="text-base font-bold text-slate-900">选择BOM物料</h3><p class="mt-0.5 text-xs text-slate-400">{{ materialPicker.parentClientId ? '添加为当前节点的下级' : '添加为产品顶层节点' }}</p></div>
          <button type="button" class="bom-icon-button" title="关闭" @click="closeMaterialPicker"><X class="h-5 w-5" /></button>
        </header>
        <div class="shrink-0 border-b border-slate-100 p-4">
          <label class="flex h-10 items-center gap-2 rounded-md border border-slate-200 px-3 focus-within:border-blue-300 focus-within:ring-2 focus-within:ring-blue-100">
            <Search class="h-4 w-4 text-slate-400" />
            <input ref="materialSearchInput" v-model.trim="materialPicker.keyword" type="search" class="min-w-0 flex-1 border-0 bg-transparent text-sm outline-none placeholder:text-slate-300" placeholder="搜索物料代码、图号、名称或规格" @input="scheduleMaterialSearch" @keydown.enter.prevent="materialPicker.rows[0] && selectMaterial(materialPicker.rows[0])" />
          </label>
        </div>
        <div v-if="materialPicker.loading" class="flex min-h-0 flex-1 items-center justify-center gap-2 text-sm text-slate-400"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载物料</div>
        <div v-else-if="materialPicker.error" class="flex min-h-0 flex-1 flex-col items-center justify-center gap-3 text-sm text-red-600"><span>{{ materialPicker.error }}</span><button type="button" class="bom-secondary-button" @click="loadMaterialRows">重试</button></div>
        <div v-else class="min-h-0 flex-1 overflow-auto p-3" style="scrollbar-width:thin">
          <button v-for="material in materialPicker.rows" :key="material.id" type="button" class="grid w-full grid-cols-[170px_minmax(0,1fr)_130px_90px] items-center gap-3 border-b border-slate-100 px-3 py-2.5 text-left hover:bg-blue-50/60" @click="selectMaterial(material)">
            <span class="min-w-0"><span class="block truncate font-mono text-xs font-semibold text-blue-700">{{ material.drawingNumber || material.materialCode }}</span><span v-if="material.drawingNumber" class="mt-0.5 block truncate font-mono text-[11px] text-slate-400">{{ material.materialCode }}</span></span>
            <span class="min-w-0"><span class="block truncate text-[13px] font-semibold text-slate-800">{{ material.materialName }}</span><span class="mt-0.5 block truncate text-xs text-slate-400">{{ material.materialSpec || '-' }}</span></span>
            <span class="truncate text-xs text-slate-500">{{ material.materialCategory || '-' }}</span>
            <span class="text-center text-xs font-semibold" :class="material.supplyType === '外购' ? 'text-amber-600' : 'text-blue-600'">{{ material.supplyType || '-' }}</span>
          </button>
          <div v-if="!materialPicker.rows.length" class="py-16 text-center text-sm text-slate-400">暂无匹配物料</div>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.bom-product-row.is-selected {
  border-color: #93c5fd;
  background-color: #eff6ff;
  color: #1d4ed8;
  box-shadow: inset 4px 0 0 #2563eb;
}
.bom-product-filter-grid :deep(.product-archive-filter-trigger) {
  height: 36px;
  border-radius: 6px;
  padding-right: 8px;
  padding-left: 8px;
  font-size: 12px;
}
.bom-product-filter-grid :deep(.product-archive-filter-trigger.pr-7) { padding-right: 28px; }
.bom-product-filter-grid :deep(.product-archive-filter-menu) { margin-top: 1px; }
.bom-primary-button,
.bom-secondary-button,
.bom-warning-button,
.bom-danger-button {
  display: inline-flex;
  height: 32px;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border-radius: 6px;
  padding: 0 12px;
  font-size: 12px;
  font-weight: 700;
  transition: background-color 120ms ease, border-color 120ms ease, color 120ms ease;
}
.bom-primary-button { border: 1px solid #2563eb; background: #2563eb; color: #fff; }
.bom-primary-button:hover { background: #1d4ed8; }
.bom-secondary-button { border: 1px solid #cbd5e1; background: #fff; color: #475569; }
.bom-secondary-button:hover { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }
.bom-warning-button { border: 1px solid #f59e0b; background: #f59e0b; color: #fff; }
.bom-warning-button:hover { background: #d97706; }
.bom-danger-button { border: 1px solid #fecaca; background: #fff; color: #dc2626; }
.bom-danger-button:hover { background: #fef2f2; }
.bom-template-button {
  display: inline-flex;
  height: 36px;
  align-items: center;
  justify-content: center;
  gap: 7px;
  border: 1px solid #2563eb;
  border-radius: 6px;
  background: #2563eb;
  padding: 0 11px;
  color: #fff;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
  transition: background-color 120ms ease, border-color 120ms ease, color 120ms ease;
}
.bom-template-button:hover {
  border-color: #1d4ed8;
  background: #1d4ed8;
  color: #fff;
}
.bom-template-button:disabled { cursor: not-allowed; opacity: .55; }
.bom-primary-button:disabled,
.bom-secondary-button:disabled,
.bom-warning-button:disabled,
.bom-danger-button:disabled { cursor: not-allowed; opacity: .55; }
.bom-icon-button {
  display: inline-flex;
  height: 28px;
  width: 28px;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  color: #64748b;
}
.bom-icon-button:hover { background: #f1f5f9; color: #1d4ed8; }
.bom-icon-button:disabled { cursor: not-allowed; color: #cbd5e1; }
.bom-unlink-button { color: #dc2626; }
.bom-unlink-button:hover { background: #fef2f2; color: #b91c1c; }
.bom-unlink-confirm {
  display: flex;
  width: 100%;
  align-items: center;
  justify-content: center;
  gap: 6px;
}
.bom-inline-action {
  display: inline-flex;
  height: 26px;
  min-width: 48px;
  align-items: center;
  justify-content: center;
  border: 1px solid;
  border-radius: 5px;
  padding: 0 8px;
  font-size: 11px;
  font-weight: 700;
  transition: background-color 120ms ease, border-color 120ms ease, color 120ms ease;
}
.bom-inline-action-danger { border-color: #fca5a5; background: #fff; color: #dc2626; }
.bom-inline-action-danger:hover { border-color: #ef4444; background: #fef2f2; color: #b91c1c; }
.bom-inline-action-muted { border-color: #cbd5e1; background: #fff; color: #475569; }
.bom-inline-action-muted:hover { border-color: #94a3b8; background: #f8fafc; color: #1e293b; }
.bom-reorder-control {
  display: inline-flex;
  width: 28px;
  height: 28px;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #fff;
}
.bom-reorder-button {
  display: inline-flex;
  min-height: 0;
  flex: 1 1 50%;
  align-items: center;
  justify-content: center;
  color: #64748b;
}
.bom-reorder-button + .bom-reorder-button { border-top: 1px solid #e2e8f0; }
.bom-reorder-button:hover { background: #f1f5f9; color: #1d4ed8; }
.bom-reorder-button:disabled { cursor: not-allowed; color: #cbd5e1; }
.standard-bom-grid-table {
  border-top: 1px solid #e2e8f0;
  border-left: 1px solid #e2e8f0;
}
.standard-bom-grid-table th,
.standard-bom-grid-table td {
  border-right: 1px solid #e5edf6;
  border-bottom: 1px solid #e5edf6;
  vertical-align: middle;
}
.standard-bom-tree-table th,
.standard-bom-tree-table td { border-right-color: #edf2f7; }
.standard-bom-grid-table thead th {
  height: 36px;
  background: linear-gradient(180deg, #f8fafc 0%, #eef3f8 100%);
  color: #1f2937;
  font-size: 13px;
  font-weight: 800;
  line-height: 1.25;
  letter-spacing: 0;
}
.standard-bom-grid-table thead tr.bom-tree-search-row th {
  height: 40px;
  background: #f8fafc;
}
.standard-bom-grid-table thead th.bom-sequence-search-head {
  position: sticky;
  left: 0;
  z-index: 130;
  background: #f8fafc;
}
.standard-bom-grid-table thead th.bom-structure-search-head {
  position: sticky;
  left: 56px;
  z-index: 120;
  background: #f8fafc;
  box-shadow: 1px 0 0 #dbe4ef;
}
.standard-bom-grid-table thead th.bom-operation-search-head {
  position: sticky;
  right: 0;
  z-index: 140;
  background: #f8fafc;
  box-shadow: -5px 0 12px -9px rgba(15, 23, 42, 0.5);
}
.standard-bom-tree-scrollbar {
  scrollbar-width: thin !important;
  scrollbar-color: #cbd5e1 transparent;
  scrollbar-gutter: stable;
  padding-right: 2px;
}
.standard-bom-tree-scrollbar::-webkit-scrollbar {
  display: block;
  width: 10px;
  height: 10px;
}
.standard-bom-tree-scrollbar::-webkit-scrollbar-track {
  background: transparent;
}
.standard-bom-tree-scrollbar::-webkit-scrollbar-thumb {
  border: 2px solid transparent;
  border-radius: 999px;
  background-clip: content-box;
  background-color: #cbd5e1;
}
.standard-bom-tree-scrollbar::-webkit-scrollbar-thumb:hover {
  background-color: #94a3b8;
}
.bom-operation-add-button {
  display: inline-flex;
  width: 100%;
  height: 30px;
  align-items: center;
  justify-content: center;
  gap: 4px;
  border: 1px solid #2563eb;
  border-radius: 6px;
  background: #2563eb;
  color: #fff;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
  box-shadow: 0 1px 2px rgb(37 99 235 / 20%);
  transition: background-color 120ms ease, border-color 120ms ease, color 120ms ease;
}
.bom-operation-add-button:hover {
  border-color: #1d4ed8;
  background: #1d4ed8;
  color: #fff;
}
.bom-tree-search-control {
  display: flex;
  height: 30px;
  width: 100%;
  align-items: center;
  gap: 6px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #fff;
  padding: 0 7px;
  transition: border-color 120ms ease, box-shadow 120ms ease, background-color 120ms ease;
}
.bom-tree-search-control:focus-within {
  border-color: #93c5fd;
  box-shadow: 0 0 0 2px #dbeafe;
}
.bom-tree-search-control.is-active { border-color: #93c5fd; background: #f8fbff; }
.bom-tree-search-input::-webkit-search-cancel-button { display: none; }
.bom-tree-search-count {
  flex: 0 0 auto;
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
}
.bom-tree-search-clear {
  display: inline-flex;
  width: 22px;
  height: 22px;
  flex: 0 0 22px;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  color: #64748b;
}
.bom-tree-search-clear:hover { background: #e2e8f0; color: #1e293b; }
.standard-bom-tree-row { cursor: pointer; }
.standard-bom-tree-row td { height: auto; background: #fff; }
.standard-bom-tree-row:nth-child(even) td { background: #fbfdff; }
.standard-bom-tree-row.is-branch-row td { background: #f5f8fc; }
.standard-bom-tree-row.is-branch-row:nth-child(even) td { background: #f1f6fb; }
.standard-bom-tree-row:hover td { background: #eff6ff; }
.standard-bom-tree-row.is-discarded td {
  color: #94a3b8;
  text-decoration: line-through;
}
.standard-bom-tree-row.is-discarded td > * { opacity: 0.48; }
.standard-bom-tree-row.is-discarded td:last-child > * { opacity: 0.72; }
.standard-bom-tree-scroll { position: relative; }
.standard-bom-grid-table thead th.bom-sequence-head {
  position: sticky;
  left: 0;
  z-index: 130;
  background: linear-gradient(180deg, #edf3f9 0%, #e4ebf3 100%);
}
.standard-bom-grid-table thead th.bom-structure-material-head {
  position: sticky;
  left: 56px;
  z-index: 120;
  background: linear-gradient(180deg, #edf3f9 0%, #e4ebf3 100%);
  box-shadow: 1px 0 0 #cbd5e1;
}
.standard-bom-grid-table thead th.bom-operation-head {
  position: sticky;
  right: 0;
  z-index: 140;
  background: linear-gradient(180deg, #edf3f9 0%, #e4ebf3 100%);
  box-shadow: -5px 0 12px -9px rgba(15, 23, 42, 0.65);
}
.standard-bom-tree-row td.bom-sequence-cell {
  position: sticky;
  left: 0;
  z-index: 30;
  background: #fff;
}
.standard-bom-tree-row td.bom-structure-material-cell {
  position: sticky;
  left: 56px;
  z-index: 20;
  padding: 0;
  background: #fff;
  box-shadow: 1px 0 0 #dbe3ec;
}
.standard-bom-tree-row:hover td.bom-sequence-cell::before {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  width: 2px;
  background: #3b82f6;
  content: "";
}
.standard-bom-tree-row:nth-child(even) td.bom-sequence-cell { background: #fbfdff; }
.standard-bom-tree-row.is-branch-row td.bom-sequence-cell { background: #f5f8fc; }
.standard-bom-tree-row.is-branch-row:nth-child(even) td.bom-sequence-cell { background: #f1f6fb; }
.standard-bom-tree-row:hover td.bom-sequence-cell { background: #eff6ff; }
.standard-bom-tree-row:nth-child(even) td.bom-structure-material-cell { background: #fbfdff; }
.standard-bom-tree-row.is-branch-row td.bom-structure-material-cell { background: #f5f8fc; }
.standard-bom-tree-row.is-branch-row:nth-child(even) td.bom-structure-material-cell { background: #f1f6fb; }
.standard-bom-tree-row:hover td.bom-structure-material-cell { background: #eff6ff; }
.standard-bom-tree-row.is-search-match td,
.standard-bom-tree-row.is-search-match:nth-child(even) td,
.standard-bom-tree-row.is-search-match.is-branch-row td,
.standard-bom-tree-row.is-search-match.is-branch-row:nth-child(even) td,
.standard-bom-tree-row.is-search-match:hover td {
  border-bottom-color: #f8d68a;
  background: #fff8e8;
}
.standard-bom-tree-row.is-search-match td.bom-sequence-cell,
.standard-bom-tree-row.is-search-match:nth-child(even) td.bom-sequence-cell,
.standard-bom-tree-row.is-search-match.is-branch-row td.bom-sequence-cell,
.standard-bom-tree-row.is-search-match td.bom-structure-material-cell,
.standard-bom-tree-row.is-search-match:nth-child(even) td.bom-structure-material-cell,
.standard-bom-tree-row.is-search-match.is-branch-row td.bom-structure-material-cell {
  background: #fff3cf;
}
.standard-bom-tree-row.is-search-match td.bom-sequence-cell::before {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  width: 3px;
  background: #f59e0b;
  content: "";
}
.standard-bom-tree-row td.bom-operation-cell {
  position: sticky;
  right: 0;
  z-index: 35;
  background: #fff;
  box-shadow: -5px 0 12px -9px rgba(15, 23, 42, 0.65);
}
.standard-bom-tree-row:nth-child(even) td.bom-operation-cell { background: #fbfdff; }
.standard-bom-tree-row.is-branch-row td.bom-operation-cell { background: #f5f8fc; }
.standard-bom-tree-row.is-branch-row:nth-child(even) td.bom-operation-cell { background: #f1f6fb; }
.standard-bom-tree-row:hover td.bom-operation-cell { background: #eff6ff; }
.standard-bom-tree-row.is-search-match td.bom-operation-cell,
.standard-bom-tree-row.is-search-match:nth-child(even) td.bom-operation-cell,
.standard-bom-tree-row.is-search-match.is-branch-row td.bom-operation-cell,
.standard-bom-tree-row.is-search-match.is-branch-row:nth-child(even) td.bom-operation-cell,
.standard-bom-tree-row.is-search-match:hover td.bom-operation-cell { background: #fff8e8; }
.standard-bom-tree-row.is-unlink-pending td.bom-operation-cell { background: #fff7f7; }
.bom-search-hit {
  border-radius: 3px;
  background: #fde68a;
  box-shadow: 0 0 0 2px #fde68a;
  color: #92400e;
  font-weight: 700;
}
.bom-search-match-badge {
  display: inline-flex;
  height: 20px;
  flex: 0 0 auto;
  align-items: center;
  border: 1px solid #fbbf24;
  border-radius: 4px;
  background: #fef3c7;
  padding: 0 5px;
  color: #b45309;
  font-size: 10px;
  font-weight: 700;
  white-space: nowrap;
}
.bom-outline-track {
  --outline-slot-width: 20px;
  position: relative;
  display: flex;
  height: auto;
  min-height: 47px;
  min-width: 0;
  align-items: center;
  overflow: hidden;
  padding: 0 10px 0 8px;
}
.bom-material-copy { padding: 6px 0; }
.bom-material-name,
.bom-material-spec {
  display: -webkit-box;
  overflow: hidden;
  white-space: normal;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  text-overflow: ellipsis;
}
.bom-material-name {
  max-height: 36px;
  line-height: 18px;
  -webkit-line-clamp: 2;
}
.bom-material-spec {
  max-height: 28px;
  line-height: 14px;
  -webkit-line-clamp: 2;
}
.bom-outline-track.has-expanded-children::before {
  position: absolute;
  top: 50%;
  bottom: -1px;
  left: var(--tree-child-axis);
  width: 1px;
  background: #c2ccd8;
  content: "";
}
.bom-outline-track.has-expanded-children::after {
  position: absolute;
  top: 50%;
  left: calc(var(--tree-child-axis) - var(--outline-slot-width));
  width: var(--outline-slot-width);
  height: 1px;
  background: #c2ccd8;
  content: "";
}
.bom-outline-guide,
.bom-outline-branch {
  position: relative;
  display: inline-flex;
  width: var(--outline-slot-width);
  height: auto;
  flex: 0 0 var(--outline-slot-width);
  align-self: stretch;
  align-items: center;
  justify-content: center;
}
.bom-outline-guide.is-continuing::before {
  position: absolute;
  top: -1px;
  bottom: -1px;
  left: 50%;
  width: 1px;
  background: #cbd5e1;
  content: "";
}
.bom-outline-branch::before {
  position: absolute;
  top: -1px;
  bottom: -1px;
  left: 50%;
  width: 1px;
  background: #c2ccd8;
  content: "";
}
.bom-outline-branch::after {
  position: absolute;
  top: 50%;
  right: -4px;
  left: 50%;
  height: 1px;
  background: #c2ccd8;
  content: "";
}
.bom-outline-branch.is-last::before { bottom: 50%; }
.bom-outline-branch.is-root.is-first::before { top: 50%; }
.bom-outline-branch.is-root.is-first.is-last::before { display: none; }
.bom-outline-toggle {
  position: relative;
  z-index: 2;
  display: inline-flex;
  width: 18px;
  height: 18px;
  flex: 0 0 18px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 3px;
  background: transparent;
  color: #64748b;
}
.bom-outline-toggle:hover { background: #dbeafe; color: #1d4ed8; }
.bom-outline-dot {
  display: none;
}
.bom-outline-number {
  position: relative;
  z-index: 2;
  display: inline-flex;
  width: 28px;
  height: 18px;
  flex: 0 0 28px;
  align-items: center;
  justify-content: flex-start;
  margin: 0 8px 0 10px;
  overflow: hidden;
  border: 0;
  background: transparent;
  padding: 0;
  color: #64748b;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.bom-outline-number.is-parent { color: #2563eb; }
.standard-bom-grid-table thead th.bom-tree-head,
.standard-bom-import-tree-table thead th.bom-tree-head {
  background: #e9eff6;
  color: #334155;
}
.standard-bom-tree-row td.bom-tree-cell {
  position: relative;
  padding: 0 8px;
  background: #f6f8fb;
}
.standard-bom-tree-row:nth-child(even) td.bom-tree-cell { background: #f1f5f9; }
.standard-bom-tree-row:hover td.bom-tree-cell { background: #eaf3ff; }
.bom-tree-track {
  position: absolute;
  inset: 0 8px;
  display: flex;
  min-width: max-content;
  align-items: center;
  overflow: visible;
  color: #94a3b8;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
  font-size: 16px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
}
.bom-tree-track.has-expanded-children::before {
  position: absolute;
  top: 50%;
  bottom: -1px;
  left: var(--tree-child-axis);
  width: 1px;
  background: #94a3b8;
  content: "";
}
.bom-tree-guide-slot {
  position: relative;
  display: inline-flex;
  width: 22px;
  height: 100%;
  flex: 0 0 22px;
  align-items: center;
  justify-content: center;
}
.bom-tree-guide-slot.is-continuing::before {
  position: absolute;
  top: -1px;
  bottom: -1px;
  left: 50%;
  width: 1px;
  background: #b6c2d0;
  content: "";
}
.bom-tree-branch {
  position: relative;
  display: inline-flex;
  width: 22px;
  height: 100%;
  flex: 0 0 22px;
  align-items: center;
}
.bom-tree-branch::before {
  position: absolute;
  top: -1px;
  bottom: -1px;
  left: 50%;
  width: 1px;
  background: #94a3b8;
  content: "";
}
.bom-tree-branch::after {
  position: absolute;
  top: 50%;
  right: -5px;
  left: 50%;
  height: 1px;
  background: #94a3b8;
  content: "";
}
.bom-tree-track.has-children .bom-tree-branch::after { right: -11px; }
.bom-tree-branch.is-last::before { bottom: 50%; }
.bom-tree-branch.is-root.is-first:not(.is-last)::before { top: 50%; }
.bom-tree-branch.is-root.is-first.is-last::before { display: none; }
.bom-tree-toggle {
  display: inline-flex;
  width: 22px;
  height: 22px;
  flex: 0 0 22px;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  color: #64748b;
}
.bom-tree-toggle:hover { background: #dbeafe; color: #1d4ed8; }
.bom-tree-node-dot {
  display: inline-block;
  width: 6px;
  height: 6px;
  margin-left: 0;
  flex: 0 0 6px;
  border: 1px solid #94a3b8;
  border-radius: 1px;
  background: #fff;
}
.bom-tree-node-dot.has-children { border-color: #64748b; background: #94a3b8; }
.bom-import-tree-cell {
  position: relative;
  padding: 0 8px;
  background: rgba(241, 245, 249, .72);
}
tr:hover > .bom-import-tree-cell { background: #eaf3ff; }
</style>
