<script setup>
import { publishRequirementProductChange, subscribeRequirementProductChange, withCustomProductLocation } from "@/data/requirement-change-events.js";
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { Check, Folder, FolderPlus, GitBranch, GitFork, Lock, Plus, RefreshCw, UserRound, X } from "@lucide/vue";

import { APP_CAPABILITIES, hasAppCapability } from "@/access";
import { API_BASE_URL } from "@/config";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import {
  createBranch,
  createVersion,
  deleteBranch as deactivateBranchApi,
  deleteMainBranch,
  deleteVersionBranch,
  deleteVersion as deleteVersionApi,
  getCustomProductTree,
  getVersion,
  listCustomProductTrees,
  listRequirements,
  listVersions,
  listVersionProductSummaries,
  reactivateBranch as reactivateBranchApi,
  renameBranch as renameBranchApi,
  toErrorMessage,
  unlinkAttachment as unlinkAttachmentApi,
  updateVersion,
  verifyVersion,
} from "@/api/dev-management";
import DevManagementLoadingState from "@/components/DevManagementLoadingState.vue";
import { MATERIAL_TABS, materialTabFromSearch } from "./material-navigation";
import { readMaterialSelection, materialSelectionUrl } from "./material-collection-navigation";
import MaterialBomWorkspace from "./MaterialBomWorkspace.vue";
import MaterialCollectionsController from "./MaterialCollectionsController.vue";
import MaterialUploadRecords from "./MaterialUploadRecords.vue";
import DevelopmentMaterialsWorkspace from "@/components/product-development/DevelopmentMaterialsWorkspace.vue";
import { acceptedAttachmentFiles } from "@/components/product-development/attachment-upload";
import { appendAttachment } from "@/components/product-development/attachment-upload-queue";
import ProductAttachmentLink from "@/components/product-development/ProductAttachmentLink.vue";
import ProductAttachmentPicker from "@/components/product-development/ProductAttachmentPicker.vue";
import ProductDatePicker from "@/components/product-development/ProductDatePicker.vue";
import { useAttachmentUploadQueue } from "@/components/product-development/useAttachmentUploadQueue";
import CustomProductCatalogMaintenance from "./CustomProductCatalogMaintenance.vue";
import CustomVersionProductCatalogTree from "@/components/product-development/CustomVersionProductCatalogTree.vue";
import VersionProductCatalogTree from "@/components/product-development/VersionProductCatalogTree.vue";
import {
  buildCustomVersionProductCatalogTree,
  buildVersionProductCatalogTree,
  filterMaterialProductCatalogTree,
  isHiddenMaterialProductDomain,
} from "@/components/product-development/version-product-catalog";
import {
  getVersionWorkspaceStorage,
  loadVersionWorkspaceSelection,
  loadVersionCatalogExpansion,
  resolveVersionWorkspaceSelection,
  saveVersionWorkspaceSelection,
} from "@/components/product-development/version-workspace-state";
import {
  adjustBranchVersionCount,
  reuseEqualVersionCollection,
  upsertVersionEntity,
} from "@/components/product-development/version-state";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { VERSION_VERIFICATION_LABELS } from "./version-verification";
import { versionLabelBody } from "./version-label";
import { createVersionProductCache, versionProductIdentity } from "./version-product-loading";
import { useActivePageRefresh } from "@/data/useActivePageRefresh";
import { useDevManagementNotifications } from "@/data/useDevManagementNotifications";
import { useDevManagementReferenceData } from "@/data/useDevManagementReferenceData";
import { dialogDraftSnapshot } from "@/data/dialog-draft-state";
import { requirementCoversProduct } from "@/data/product-catalog-selection";
import { useSharedProductCatalog } from "@/data/useSharedProductCatalog";
import { apiGet } from "@/api";

const VersionTreeCanvas = defineAsyncComponent(() => import("@/components/product-development/VersionTreeCanvas.vue"));

const props = defineProps({
  active: { type: Boolean, default: true },
  session: { type: Object, default: null },
});
const emit = defineEmits(["open-requirement", "main-access-change"]);

const { notify } = useDevManagementNotifications();
const attachmentUploadQueue = useAttachmentUploadQueue();
const { loadMetadata, workflows, metadata } = useDevManagementReferenceData();
const browserStorage = getVersionWorkspaceStorage(typeof window === "undefined" ? null : window);
const initialMaterialSelection = typeof window === "undefined" ? null : readMaterialSelection(window.location.href);
const savedWorkspaceSelection = loadVersionWorkspaceSelection(browserStorage);
const storedWorkspaceSelection = initialMaterialSelection
  ? (initialMaterialSelection.source === "archive"
      ? (Number(savedWorkspaceSelection?.productArchiveId) === Number(initialMaterialSelection.productId)
          ? savedWorkspaceSelection
          : { productArchiveId: initialMaterialSelection.productId })
      : null)
  : savedWorkspaceSelection;

const branches = ref([]);
const versionLogs = ref([]);
const requirements = ref([]);
const productCatalog = useSharedProductCatalog();
const {
  items: catalogProducts,
  taxonomy: productTaxonomy,
  meta: productCatalogMeta,
  loading: productLoading,
  error: productError,
  refreshError: productRefreshError,
  loaded: productCatalogLoaded} = productCatalog;
const customProductTrees = ref([]);
const customCatalogMaintenanceRef = ref(null);
const canMaintainCustomCatalog = computed(() => hasAppCapability(props.session, APP_CAPABILITIES.REQUIREMENT_EDIT));
const canManageCustomCatalog = computed(() => canMaintainCustomCatalog.value);
const customCatalogIdentity = computed(() => `${props.session?.userId || ""}:${Boolean(props.session?.isProxying)}`);
function maintainCustomCatalog(payload) {
  const apply = () => void customCatalogMaintenanceRef.value?.run(payload);
  if (!requestLeave(apply)) apply();
}
function acceptCustomCatalogSummary(record) {
  const ranks = new Map(customProductTrees.value.map((tree, index) => [Number(tree.id), index]));
  const previous = customProductTrees.value.find(tree => Number(tree.id) === Number(record.id));
  const updated = { ...previous, ...record };
  customProductTrees.value = [...customProductTrees.value.filter(tree => Number(tree.id) !== Number(record.id)), updated]
    .sort((a, b) => a.sortOrder - b.sortOrder || (ranks.get(Number(a.id)) ?? Infinity) - (ranks.get(Number(b.id)) ?? Infinity) || a.id - b.id);
}
function acceptCustomCatalogList(records) {
  const previous = new Map(customProductTrees.value.map(tree => [Number(tree.id), tree]));
  customProductTrees.value = records.map(({ nodes, ...record }) => ({ ...previous.get(Number(record.id)), ...record }));
}
function acceptCustomCatalogDetail(record) {
  const key = Number(record.id);
  if (customTreeStates[key]) {
    customTreeStates[key].revision++;
    customTreeStates[key].stale = false;
    customTreeStates[key].loading = false;
  }
  customTreeRequests.delete(key);
  acceptCustomCatalogSummary(record);
  if (selectedProductSource.value === "custom" && Number(selectedCustomTreeId.value) === key) {
    const product = record.nodes?.find(node => Number(node.id) === Number(selectedProductId.value));
    if (product) {
      selectedProductPath.value = product.path || [];
      for (const item of [...branches.value, ...versionLogs.value]) Object.assign(item, withCustomProductLocation(item, product));
    } else if (selectedProductId.value) {
      selectedProductId.value = null;
      selectedMainBranchId.value = null;
      selectedProductPath.value = null;
    }
  }
}
async function customCatalogChanged({ treeId, deleted = false }) {
  const key = Number(treeId);
  const identity = customCatalogIdentity.value;
  if (deleted) {
    customProductTrees.value = customProductTrees.value.filter(tree => Number(tree.id) !== key);
    if (selectedProductSource.value === "custom" && Number(selectedCustomTreeId.value) === key) {
      selectedProductId.value = null;
      selectedCustomTreeId.value = null;
      selectedProductPath.value = null;
    }
  } else {
    await loadCustomTree(key, { force: true });
    if (identity !== customCatalogIdentity.value || !props.active || disposed) return;
    const record = customProductTrees.value.find(tree => Number(tree.id) === key);
    if (record?.nodes) acceptCustomCatalogDetail(record);
  }
  if (identity !== customCatalogIdentity.value || !props.active || disposed) return;
  productDataCache.invalidateAll();
  void loadSummaries("custom", { force: true });
  publishRequirementProductChange({ catalogTreeChanged: key, sourceTreeId: key, targetTreeId: key, deleted });
}
const customCatalogError = ref("");
const customTreesLoaded = ref(false);
const customTreesLoading = ref(false);
const customTreeStates = reactive({});
const summaryStates = reactive({
  archive: { items: [], loaded: false, stale: true, loading: false, error: "" },
  custom: { items: [], loaded: false, stale: true, loading: false, error: "" },
});
const productDataLoading = ref(false);
const productDataLoaded = ref(false);
const productDataError = ref("");
const requirementsLoading = ref(false);
const requirementsError = ref("");
let requirementsLoaded = false;
let requirementsRequest = null;
let customTreesRequest = null;
let customTreesStale = true;
const customTreeRequests = new Map();
const summaryRequests = new Map();
const summaryWrites = { archive: new Map(), custom: new Map() };
let summaryWriteRevision = 0;
let pageReadRevision = 0;
let cancelActiveRefresh = null;
const productDataCache = createVersionProductCache(listVersions);
let productRequestSequence = 0;
let initialSelectionPending = storedWorkspaceSelection;
const loading = ref(true);
const initialLoadComplete = ref(false);
const refreshing = ref(false);
const loadError = ref("");
const saving = ref(false);
const includeInactive = ref(storedWorkspaceSelection?.includeInactive === true);
const visibleIncludeInactive = computed(() => includeInactive.value);
const selectedProductSource = ref(initialMaterialSelection?.source || "archive");
const selectedProductId = ref(initialMaterialSelection?.productId ?? storedWorkspaceSelection?.productArchiveId ?? null);
const selectedCustomTreeId = ref(initialMaterialSelection?.treeId ?? null);
const materialTabs = API_BASE_URL === "https://offline.invalid"
  ? MATERIAL_TABS.filter(tab => tab.id !== "bom")
  : MATERIAL_TABS;
const materialTab = ref(readMaterialTab());
const isBomTab = computed(() => materialTab.value === "bom");
const bomWorkspaceRef = ref(null);
const unifiedMaterialsSupported = computed(() => metadata.value?.versions?.materialAreas?.version >= 1);
const materialAreaParams = computed(() => unifiedMaterialsSupported.value && !isBomTab.value ? { materialArea: materialTab.value } : {});
let pendingAreaRestore = null;
let activeAreaStorageKey = "";
const selectedCollectionId = ref(initialMaterialSelection?.collectionId ?? null);
const materialCollectionsRef = ref(null);
const productionMaterialsRef = ref(null);
const materialCollections = computed(() => materialCollectionsRef.value?.items || []);
const retainedCollection = ref(null);
const selectedCollection = computed(() => materialCollections.value.find(row => Number(row.id) === Number(selectedCollectionId.value))
  || (retainedCollection.value?.id === selectedCollectionId.value ? retainedCollection.value : null));
watch(selectedCollection, row => { if (row) retainedCollection.value = row; });
watch([selectedProductId, selectedProductSource, materialTab], () => { retainedCollection.value = null; }, { flush: "sync" });
watch(() => [materialCollectionsRef.value?.loading, materialCollectionsRef.value?.supported, materialCollections.value], () => {
  if (!selectedCollectionId.value || materialCollectionsRef.value?.loading || !materialCollectionsRef.value?.supported
    || materialCollections.value.some(row => row.id === selectedCollectionId.value)) return;
  const id = selectedCollectionId.value;
  const apply = () => {
    if (selectedCollectionId.value !== id) return;
    notify("资料夹不存在或已删除，原地址已失效");
    collectionDeleted(id);
  };
  if (!requestLeave(apply)) apply();
}, { flush: "post" });
const canViewMaterialCollections = computed(() => canViewOrdinaryVersions.value || Object.values(props.session?.versionMainAccess || {}).some(item => item.read));
// Wait for area compatibility metadata before querying/invalidating restored folders.
const materialCollectionScope = computed(() => isBomTab.value || !metadata.value || !selectedProduct.value ? null : selectedProductSource.value === "custom"
  ? { productSource: "custom", customProductId: selectedProductId.value, ...materialAreaParams.value, includeInactive: includeInactive.value }
  : { productSource: "archive", productArchiveId: selectedProductId.value, ...materialAreaParams.value, includeInactive: includeInactive.value });
function writeMaterialSelection({ replace = false } = {}) {
  const url = materialSelectionUrl(window.location.href, { source: selectedProductSource.value, productId: selectedProductId.value,
    treeId: selectedCustomTreeId.value, tab: materialTab.value, collectionId: selectedCollectionId.value });
  if (url.href === window.location.href) return;
  const key = "__dev_managementHistoryIndex";
  const index = Number(window.history.state?.[key] || 0) + (replace ? 0 : 1);
  window.history[replace ? "replaceState" : "pushState"]({ ...window.history.state, [key]: index }, "", url);
  if (!replace) window.dispatchEvent(new CustomEvent("dev-management:history-push", { detail: { index } }));
}
function focusMaterialTab(id) {
  const element = document.getElementById(id);
  element?.focus({ preventScroll: true });
  element?.scrollIntoView({ block: "nearest", inline: "nearest" });
}
watch(() => selectedCollection.value?.id, async id => {
  if (!id) return;
  await nextTick();
  if (Number(id) === Number(selectedCollectionId.value)) document.getElementById(`material-collection-tab-${id}`)?.scrollIntoView({ block: "nearest", inline: "nearest" });
});
function selectCollection(row) {
  if (Number(row.id) === Number(selectedCollectionId.value)) return;
  const apply = () => { selectedCollectionId.value = row.id; activeCanvasBranchId.value = null; writeMaterialSelection();
    nextTick(() => focusMaterialTab(`material-collection-tab-${row.id}`)); };
  if (!requestLeave(apply)) apply();
}
function collectionCreated(row) { selectedCollectionId.value = row.id; writeMaterialSelection(); nextTick(() => focusMaterialTab(`material-collection-tab-${row.id}`)); }
function collectionDeleted(id) {
  if (Number(id) !== Number(selectedCollectionId.value)) return;
  selectedCollectionId.value = selectedMainBranch.value ? null : materialCollections.value[0]?.id ?? null;
  writeMaterialSelection({ replace: true });
}
async function collectionUnavailable() {
  const apply = () => { const id = selectedCollectionId.value; void materialCollectionsRef.value?.refresh().then(() => {
    if (Number(selectedCollectionId.value) === Number(id) && !selectedCollection.value) collectionDeleted(id);
  }); };
  if (!requestLeave(apply)) apply();
}
const developmentMaterialsRef = ref(null);
const uploadRecordsRef = ref(null);
const materialUploadScope = computed(() => ({
  productSource: selectedProductSource.value,
  [selectedProductSource.value === "custom" ? "customProductId" : "productArchiveId"]: selectedProductId.value,
  materialArea: materialTab.value,
}));
const activeMaterialWorkspace = computed(() => selectedCollectionId.value ? productionMaterialsRef.value : developmentMaterialsRef.value);
const materialUploadTasks = computed(() => [
  ...(activeMaterialWorkspace.value?.temporaryUploads || []),
  ...attachmentUploadQueue.tasks.value.filter(task => {
    const scope = task.materialScope;
    return scope && scope.sessionIdentity === workspaceSessionIdentity.value
      && scope.productSource === selectedProductSource.value && scope.materialArea === materialTab.value
      && Number(scope.productArchiveId || scope.customProductId) === Number(selectedProductId.value);
  }).map(task => ({ ...task, canRetry: !productReadOnly.value && versionCanWrite(versionLogs.value.find(row => Number(row.id) === Number(task.entityId))) })),
]);
function cancelMaterialUpload(task) {
  if (task.entityType === "version") attachmentUploadQueue.cancel(task.id);
  else activeMaterialWorkspace.value?.cancelUpload(task);
}
function retryMaterialUpload(task) {
  if (task.entityType === "version") {
    const version = versionLogs.value.find(row => Number(row.id) === Number(task.entityId));
    if (version && versionCanWrite(version) && !productReadOnly.value) attachmentUploadQueue.retry(task.id);
  } else activeMaterialWorkspace.value?.retryTask(task);
}
function clearMaterialUploads() {
  for (const task of materialUploadTasks.value) if (task.entityType === "version") attachmentUploadQueue.dismiss(task.id);
  activeMaterialWorkspace.value?.clearUploads();
}
const selectedMainBranchId = ref(storedWorkspaceSelection?.mainBranchId ?? null);
const activeCanvasBranchId = ref(storedWorkspaceSelection?.activeCanvasBranchId ?? null);
const selectedProductPath = ref(storedWorkspaceSelection?.productPath ?? null);
const versionModalOpen = ref(false);
const versionEditConfirmOpen = ref(false);
const editingVersion = ref(null);
const editingVersionBranch = ref(null);
const versionPendingFiles = ref([]);
const versionAttachmentMutationBusy = ref(false);
const branchCreateOpen = ref(false);
const branchCreateMode = ref("main");
const branchSourceVersion = ref(null);
const branchNameDraft = ref("");
const branchRenameOpen = ref(false);
const editingBranch = ref(null);
const branchDraftSnapshot = ref("");
const branchExitConfirmOpen = ref(false);
const branchExitMode = ref("");
const pendingAction = ref(null);
const pendingActionError = ref("");
let mainDeleteFocusPending = false;
const versionCanvasRef = ref(null);
const verificationBusy = ref(false);
const pendingVerificationRevoke = ref(null);
const mainDeletionBusy = computed(() => saving.value || verificationBusy.value
  || Boolean(pendingVerificationRevoke.value) || versionAttachmentMutationBusy.value);
const verificationError = ref({});
const latestVersionRequests = new Map();
let disposed = false;
let versionStateRevision = 0;
let branchStateRevision = 0;
let workspaceViewRevision = 0;
let workspacePersistenceReady = false;
let pendingVersionLeaveAction = null;
let versionDialogTrigger = null;
let branchDialogTrigger = null;
let pendingVersionDialogFocus = null;
let pendingBranchDialogFocus = null;

function readMaterialTab() {
  if (typeof window === "undefined") return "production";
  const tab = materialTabFromSearch(window.location.search);
  return materialTabs.some(item => item.id === tab) ? tab : "production";
}
function setMaterialTab(tab) {
  if (tab === materialTab.value) return;
  const apply = () => {
    persistWorkspaceSelection();
    materialTab.value = tab;
    if (!unifiedMaterialsSupported.value) selectedCollectionId.value = null;
    writeMaterialSelection();
    nextTick(() => document.getElementById(`material-tab-${tab}`)?.focus());
  };
  if (!requestLeave(apply)) apply();
}
function handleMaterialTabKeydown(event) {
  const index = materialTabs.findIndex(tab => tab.id === materialTab.value);
  const length = materialTabs.length;
  let nextIndex;
  if (event.key === "Home") nextIndex = 0;
  else if (event.key === "End") nextIndex = length - 1;
  else if (event.key === "ArrowLeft") nextIndex = (index - 1 + length) % length;
  else if (event.key === "ArrowRight") nextIndex = (index + 1) % length;
  else return;
  event.preventDefault();
  setMaterialTab(materialTabs[nextIndex].id);
}
watch(() => props.active, active => { if (active) handleMaterialHistory(); });
async function handleMaterialHistory(event) {
  if (!props.active || hasPendingChanges()) return;
  const route = readMaterialSelection(window.location.href);
  const tab = readMaterialTab();
  if (tab === "bom" && !isBomTab.value) persistWorkspaceSelection();
  materialTab.value = tab;
  selectedCollectionId.value = route?.collectionId ?? null;
  if (!route) {
    if (event?.type === "popstate" && isBomTab.value) {
      initialSelectionPending = null;
      clearWorkspaceSelection({ source: selectedProductSource.value });
    }
    return;
  }
  if (route.source !== selectedProductSource.value || route.productId !== Number(selectedProductId.value)) {
    initialSelectionPending = null;
    selectedProductSource.value = route.source; selectedProductId.value = route.productId;
    selectedCustomTreeId.value = route.treeId; selectedProductPath.value = null;
    selectedMainBranchId.value = null; activeCanvasBranchId.value = null;
  }
  if (route.source === "custom") {
    const identity = workspaceSessionIdentity.value;
    await loadCustomProductTrees();
    if (identity !== workspaceSessionIdentity.value || !props.active || route.productId !== Number(selectedProductId.value)) return;
    if (route.treeId) await loadCustomTree(route.treeId);
    else for (const tree of customProductTrees.value) {
      await loadCustomTree(tree.id);
      if (selectedProduct.value || identity !== workspaceSessionIdentity.value || !props.active) break;
    }
    if (selectedProduct.value) selectedCustomTreeId.value = selectedProduct.value.customTreeId;
  }
}

const versionWorkflow = workflows.version;
const activeStatus = computed(() => versionWorkflow.activeBranchStatus || "active");
const inactiveStatus = computed(() => versionWorkflow.inactiveBranchStatus || "inactive");
const mainType = computed(() => versionWorkflow.mainBranchType || "main");
const iteratingType = computed(() => versionWorkflow.iteratingBranchType || "iterating");
const frozenType = computed(() => versionWorkflow.frozenBranchType || "frozen");
const pendingVersionAttachmentIds = computed(() => attachmentUploadQueue.pendingTargetIds("version"));
const ownMainAccess = ref(props.session?.versionMainAccess || {});
let mainAccessRequestSequence = 0;
const canManageOrdinaryMains = computed(() => hasAppCapability(props.session, APP_CAPABILITIES.VERSION_MANAGE));
const canCreateProductMaterials = computed(() => selectedProductSource.value === "custom" && canManageOrdinaryMains.value && Boolean(selectedProduct.value) && !productReadOnly.value);
const canViewOrdinaryVersions = computed(() => hasAppCapability(props.session, APP_CAPABILITIES.VERSION_VIEW));
function branchCanWrite(branch) {
  if (!branch) return false;
  const kind = branch.access?.mainKind;
  if (kind || branch.isDefaultMain) return Boolean(kind && branch.access?.write && ownMainAccess.value[kind]?.write);
  return branch.access ? branch.access.write === true : canManageOrdinaryMains.value;
}
function versionCanWrite(version) {
  const branch = branches.value.find(item => Number(item.id) === Number(version?.branchId));
  return branchCanWrite(branch) && version?.access?.write !== false;
}
const canManageVersions = computed(() => {
  const branch = editingVersionBranch.value || selectedMainBranch.value;
  return branch ? branchCanWrite(branch) : canManageOrdinaryMains.value;
});
const canCreateBranch = computed(() => branchCreateMode.value === mainType.value
  ? canCreateProductMaterials.value : versionCanWrite(branchSourceVersion.value));
const initialLoading = computed(() => !initialLoadComplete.value);
const selectedSummaryState = computed(() => summaryStates[selectedProductSource.value]);

function text(value) {
  return String(value || "").trim();
}

function versionAttachmentBusy(version) {
  return attachmentUploadQueue.hasPendingForTarget("version", version?.id);
}

function branchTreeIds(branch) {
  const ids = new Set([Number(branch.id)]);
  let changed = true;
  while (changed) {
    changed = false;
    for (const item of branches.value) {
      if (ids.has(Number(item.parentBranchId)) && !ids.has(Number(item.id))) {
        ids.add(Number(item.id));
        changed = true;
      }
    }
  }
  return ids;
}

function branchAttachmentBusy(branch) {
  if (!branch) return false;
  const ids = branchTreeIds(branch);
  return versionLogs.value.some(version => ids.has(Number(version.branchId)) && versionAttachmentBusy(version));
}
const attachmentLockedBranchIds = computed(() => {
  const byId = new Map(branches.value.map(branch => [Number(branch.id), branch]));
  const uploading = new Set(pendingVersionAttachmentIds.value.map(Number));
  const locked = new Set();
  for (const version of versionLogs.value) {
    if (!uploading.has(Number(version.id))) continue;
    let id = Number(version.branchId);
    while (byId.has(id) && !locked.has(id)) {
      locked.add(id);
      id = Number(byId.get(id).parentBranchId);
    }
  }
  return [...locked];
});
const stopAttachmentUploadSync = attachmentUploadQueue.subscribe((event) => {
  if (event.entityType === "version") {
    versionStateRevision += 1;
    mergeVersionAttachment(event.entityId, event.attachment);
    void refreshVersion(event.entityId);
  }
});
onBeforeUnmount(stopAttachmentUploadSync);

function flattenProducts(tree) {
  return tree.flatMap((domain) => domain.categoriesA.flatMap(
    (categoryA) => categoryA.categoriesB.flatMap((categoryB) => categoryB.products),
  ));
}

const archiveCatalogTree = computed(() => buildVersionProductCatalogTree(
  branches.value.filter((branch) => branch.productSource !== "custom"),
  catalogProducts.value,
  productTaxonomy.value,
  summaryStates.archive,
));
const catalogTree = computed(() => filterMaterialProductCatalogTree(archiveCatalogTree.value));
const archiveSelectedProduct = computed(() => flattenProducts(archiveCatalogTree.value).find(
  (product) => Number(product.productArchiveId) === Number(selectedProductId.value),
) || null);
const hiddenArchiveSelection = computed(() => selectedProductSource.value === "archive" && Boolean(selectedProductId.value)
  && isHiddenMaterialProductDomain(archiveSelectedProduct.value?.productDomain ?? selectedProductPath.value?.productDomain));
// Keep an active workspace mounted until its existing draft/upload guard permits leaving.
const retainedArchiveProduct = ref(null);
const customProducts = computed(() => {
  const products = new Map();
  customProductTrees.value.forEach((tree) => {
    (tree.nodes || []).filter((node) => node.kind === "product").forEach((node) => {
      products.set(Number(node.id), {
        ...node,
        productSource: "custom",
        customTreeId: Number(tree.id),
        customTreeName: tree.name,
        customProductId: Number(node.id),
        name: node.name,
        abbr: node.abbreviation,
        kingdeeCode: node.internalCode,
        isActive: node.effectiveActive !== false,
        isHistorical: false,
        hasCoverImage: node.hasCover === true,
        productPath: node.path || [],
      });
    });
  });
  [...summaryStates.custom.items, ...branches.value.filter((branch) => branch.productSource === "custom")].forEach((branch) => {
    const id = Number(branch.customProductId);
    if (!id || products.has(id)) return;
    const summary = branch.customProduct || {};
    products.set(id, {
      ...summary,
      productSource: "custom",
      customTreeId: Number(branch.customTreeId) || null,
      customTreeName: branch.customTreeName || customProductTrees.value.find(
        (tree) => Number(tree.id) === Number(branch.customTreeId),
      )?.name || "历史自定义产品树",
      customProductId: id,
      name: summary.name || branch.product || "历史自定义产品",
      abbr: summary.abbr || summary.abbreviation || "",
      kingdeeCode: summary.kingdeeCode || summary.internalCode || branch.productKingdeeCode || "",
      isActive: branch.productIsActive === true,
      isHistorical: branch.productIsActive !== true,
      hasCoverImage: summary.hasCoverImage === true || summary.hasCover === true,
      productPath: branch.productPath || [],
    });
  });
  return [...products.values()].map((product) => {
    const productBranches = branches.value.filter((branch) => (
      branch.productSource === "custom"
      && Number(branch.customProductId) === Number(product.customProductId)
    ));
    return {
      ...product,
      branches: productBranches,
      mainBranchCount: summaryStates.custom.items.find((row) => Number(row.customProductId) === Number(product.customProductId))?.mainBranchCount
        ?? productBranches.filter((branch) => branch.branchType === mainType.value).length,
      versionCount: summaryStates.custom.items.find((row) => Number(row.customProductId) === Number(product.customProductId))?.versionCount
        ?? (summaryStates.custom.loaded || productBranches.length
          ? productBranches.reduce((total, branch) => total + Number(branch.versionCount || 0), 0) : null),
    };
  }).sort((left, right) => (
    String(left.customTreeName).localeCompare(String(right.customTreeName), "zh-CN")
    || String(left.name).localeCompare(String(right.name), "zh-CN")
  ));
});
const customCatalogTree = computed(() => buildCustomVersionProductCatalogTree(
  customProductTrees.value,
  customProducts.value,
  { preserveApiOrder: true },
).map((tree) => ({ ...tree, canLoad: tree.canLoad || customTreeStates[tree.treeId]?.stale === true })));
const visibleCatalogProductCount = computed(() => (
  selectedProductSource.value === "custom"
    ? customCatalogTree.value.reduce((total, tree) => total + tree.productCount, 0)
    : catalogTree.value.reduce((total, domain) => total + Number(domain.productCount || 0), 0)
));
const productCatalogError = computed(() => productError.value || productRefreshError.value);
const selectedProduct = computed(() => (
  selectedProductSource.value === "custom"
    ? customProducts.value.find((product) => Number(product.customProductId) === Number(selectedProductId.value))
    : hiddenArchiveSelection.value
      ? (Number(retainedArchiveProduct.value?.productArchiveId) === Number(selectedProductId.value)
          ? retainedArchiveProduct.value : null)
      : archiveSelectedProduct.value
) || null);
const liveSelectedProduct = computed(() => catalogProducts.value.find(
  (product) => Number(product.productArchiveId) === Number(selectedProductId.value),
) || null);
const selectedProductLabel = computed(() => selectedProduct.value
  ? (selectedProductSource.value === "custom"
      ? [selectedProduct.value.customTreeName, ...(selectedProduct.value.productPath || []).map((item) => item.name)].filter(Boolean).join(" / ")
      : [selectedProduct.value.productDomain, selectedProduct.value.categoryA, selectedProduct.value.categoryB, selectedProduct.value.name].filter(Boolean).join(" / "))
  : "请选择产品");
const productReadOnly = computed(() => (
  !productDataLoaded.value || Boolean(productDataError.value)
  || (selectedProductSource.value === "custom"
    ? !selectedProduct.value || selectedProduct.value.isActive !== true
    : Boolean(productError.value) || !liveSelectedProduct.value || liveSelectedProduct.value.isActive !== true)
));
const selectedProductBranches = computed(() => branches.value.filter(
  (branch) => selectedProductSource.value === "custom"
    ? branch.productSource === "custom" && Number(branch.customProductId) === Number(selectedProductId.value)
    : branch.productSource !== "custom" && Number(branch.productArchiveId) === Number(selectedProductId.value),
));
const visibleProductBranches = computed(() => selectedProductBranches.value.filter(
  (branch) => (!unifiedMaterialsSupported.value || branch.materialArea === materialTab.value)
    && (visibleIncludeInactive.value || branch.status === activeStatus.value),
));
const mainBranches = computed(() => visibleProductBranches.value.filter(
  (branch) => branch.branchType === mainType.value,
));
const materialNavigation = computed(() => {
  const items = [...mainBranches.value.map(row => ({row, collection:false})), ...materialCollections.value.map(row => ({row, collection:true}))];
  const managed = item => Boolean(item.collection ? item.row.definitionId : item.row.isDefaultMain);
  const order = item => Number(item.collection ? item.row.sortOrder : item.row.access?.sortOrder) || 0;
  return items.sort((a,b) => Number(managed(b))-Number(managed(a)) || (managed(a) && managed(b) ? order(a)-order(b) : 0));
});
const selectedMainBranch = computed(() => mainBranches.value.find(
  (branch) => Number(branch.id) === Number(selectedMainBranchId.value),
) || null);

const treeBranches = computed(() => {
  if (!selectedMainBranch.value) return [];
  return visibleProductBranches.value.filter(
    (branch) => Number(branch.parentBranchId) === Number(selectedMainBranch.value.id),
  );
});
const activeCanvasBranch = computed(() => treeBranches.value.find(
  (branch) => (
    Number(branch.id) === Number(activeCanvasBranchId.value)
    && branch.branchType === iteratingType.value
  ),
) || null);
const canvasViewMode = computed(() => activeCanvasBranch.value ? "branch" : "main");
const treeBranchIds = computed(() => new Set((activeCanvasBranch.value
  ? [activeCanvasBranch.value.id]
  : [selectedMainBranch.value?.id, ...treeBranches.value.map((branch) => branch.id)]
).filter(Boolean).map(Number)));
const treeVersions = computed(() => versionLogs.value.filter(
  (version) => treeBranchIds.value.has(Number(version.branchId)),
));

function productPath(product) {
  const path = {
    productDomain: text(product?.productDomain),
    categoryA: text(product?.categoryA ?? product?.productCategoryA),
    categoryB: text(product?.categoryB ?? product?.productCategoryB),
  };
  return Object.values(path).every(Boolean) ? path : null;
}

function currentWorkspaceSelection() {
  if (!selectedProductId.value || selectedProductSource.value !== "archive") return null;
  return {
    productArchiveId: selectedProductId.value,
    productPath: productPath(selectedProduct.value) || selectedProductPath.value,
    mainBranchId: selectedMainBranchId.value,
    activeCanvasBranchId: activeCanvasBranchId.value,
    includeInactive: includeInactive.value,
  };
}

function persistWorkspaceSelection() {
  if (isBomTab.value) return;
  if (unifiedMaterialsSupported.value && activeAreaStorageKey && !pendingAreaRestore && productDataLoaded.value) {
    try { browserStorage?.setItem(activeAreaStorageKey, JSON.stringify({ mainBranchId: selectedMainBranchId.value, activeCanvasBranchId: activeCanvasBranchId.value, collectionId: selectedCollectionId.value, includeInactive: includeInactive.value })); } catch {}
  }
  if (!workspacePersistenceReady) return;
  if (selectedProductId.value && !productDataLoaded.value) return;
  const currentPath = productPath(selectedProduct.value);
  if (currentPath) selectedProductPath.value = currentPath;
  saveVersionWorkspaceSelection(browserStorage, currentWorkspaceSelection());
}

function clearWorkspaceSelection({ source = "archive" } = {}) {
  selectedCollectionId.value = null;
  activeCanvasBranchId.value = null;
  selectedMainBranchId.value = null;
  selectedProductId.value = null;
  selectedCustomTreeId.value = null;
  selectedProductSource.value = source;
  selectedProductPath.value = null;
}

function changeCatalogSource(source) {
  if (source === "custom" && !canViewOrdinaryVersions.value) return;
  if (verificationBusy.value || pendingVerificationRevoke.value || saving.value) return;
  if (source === selectedProductSource.value) return;
  const apply = () => {
    clearWorkspaceSelection({ source });
    writeMaterialSelection();
    if (source === "custom") void loadCustomProductTrees();
    void loadSummaries(source);
  };
  if (!requestLeave(apply)) apply();
}

async function reconcileWorkspaceSelection(value = currentWorkspaceSelection()) {
  const resolved = resolveVersionWorkspaceSelection(value, branches.value, {
    activeStatus: activeStatus.value,
    iteratingType: iteratingType.value,
    mainType: mainType.value,
  });
  if (!resolved) {
    clearWorkspaceSelection();
    return;
  }
  const viewRevision = workspaceViewRevision;
  includeInactive.value = resolved.includeInactive;
  selectedProductSource.value = "archive";
  selectedProductId.value = resolved.productArchiveId;
  selectedProductPath.value = resolved.productPath;
  selectedMainBranchId.value = resolved.mainBranchId;
  await nextTick();
  if (disposed || !props.active || hiddenArchiveSelection.value || viewRevision !== workspaceViewRevision
    || selectedProductSource.value !== "archive" || selectedProductId.value !== resolved.productArchiveId) return;
  activeCanvasBranchId.value = resolved.activeCanvasBranchId;
}

watch([mainBranches, selectedProductId, selectedProductSource, productDataLoaded, productDataLoading], async () => {
  if (isBomTab.value || (unifiedMaterialsSupported.value && (!productDataLoaded.value || productDataLoading.value))) return;
  const restore = pendingAreaRestore;
  if (restore && mainBranches.value.some(branch => Number(branch.id) === Number(restore.mainBranchId))) selectedMainBranchId.value = restore.mainBranchId;
  if (!mainBranches.value.some((branch) => Number(branch.id) === Number(selectedMainBranchId.value))) {
    selectedMainBranchId.value = mainBranches.value.find((branch) => branch.status === activeStatus.value)?.id
      ?? mainBranches.value[0]?.id
      ?? null;
  }
  if (restore) {
    pendingAreaRestore = null;
    await nextTick();
    if (treeBranches.value.some(branch => Number(branch.id) === Number(restore.activeCanvasBranchId))) activeCanvasBranchId.value = restore.activeCanvasBranchId;
    persistWorkspaceSelection();
  }
});

watch([selectedProductId, selectedProductSource, selectedMainBranchId], () => {
  activeCanvasBranchId.value = null;
});

watch(treeBranches, () => {
  if (activeCanvasBranchId.value && !activeCanvasBranch.value) activeCanvasBranchId.value = null;
});

function applyProductSelection(product) {
  if (verificationBusy.value || pendingVerificationRevoke.value || saving.value) return;
  if (product.productSource !== "custom") {
    const current = flattenProducts(archiveCatalogTree.value).find(
      (item) => Number(item.productArchiveId) === Number(product.productArchiveId),
    );
    if (isHiddenMaterialProductDomain((current || product).productDomain)) return;
  }
  persistWorkspaceSelection();
  initialSelectionPending = null;
  selectedCollectionId.value = null;
  activeCanvasBranchId.value = null;
  selectedProductSource.value = product.productSource === "custom" ? "custom" : "archive";
  selectedProductPath.value = selectedProductSource.value === "custom"
    ? product.productPath || []
    : productPath(product);
  selectedProductId.value = selectedProductSource.value === "custom"
    ? product.customProductId
    : product.productArchiveId;
  selectedCustomTreeId.value = Number(product.customTreeId) || null;
  writeMaterialSelection();
}

function selectProduct(product) {
  if (!requestLeave(() => applyProductSelection(product))) applyProductSelection(product);
}

async function loadCustomProductTrees({ force = false } = {}) {
  if (customTreesRequest) return customTreesRequest;
  if (customTreesLoaded.value && !customTreesStale && !force) return true;
  customCatalogError.value = "";
  customTreesLoading.value = true;
  const request = listCustomProductTrees({ includeInactive: "true" }).then((rows) => {
    if (disposed || !props.active || customTreesRequest !== request) return false;
    customProductTrees.value = rows.map(({ nodes: _placeholderNodes, ...tree }) => ({
      ...customProductTrees.value.find((item) => Number(item.id) === Number(tree.id)), ...tree,
    }));
    customTreesLoaded.value = true;
    customTreesStale = false;
    if (force) {
      const expanded = loadVersionCatalogExpansion(browserStorage);
      customProductTrees.value.filter((tree) => expanded[`custom:tree:${tree.id}`])
        .forEach((tree) => { void loadCustomTree(tree.id, { force: true }); });
    }
    return true;
  }).catch((error) => {
    if (!disposed && props.active && customTreesRequest === request) customCatalogError.value = toErrorMessage(error, "自定义产品树加载失败");
    return false;
  }).finally(() => {
    if (customTreesRequest === request) { customTreesRequest = null; customTreesLoading.value = false; }
  });
  customTreesRequest = request;
  return customTreesRequest;
}

async function loadCustomTree(id, { force = false } = {}) {
  const key = Number(id);
  const tree = customProductTrees.value.find((item) => Number(item.id) === key);
  if (!tree || !props.active) return;
  if (!customTreeStates[key]) customTreeStates[key] = { loading: false, error: "", revision: 0, stale: true };
  const state = customTreeStates[key];
  if (Array.isArray(tree.nodes) && !state.stale && !force) return;
  if (customTreeRequests.has(key)) return customTreeRequests.get(key);
  const revision = ++state.revision;
  state.loading = true;
  state.error = "";
  const request = getCustomProductTree(key).then((record) => {
    if (!disposed && props.active && state.revision === revision) {
      customProductTrees.value = customProductTrees.value.map((item) => Number(item.id) === key ? record : item);
      state.stale = false;
    }
  }).catch((error) => {
    if (!disposed && props.active && state.revision === revision) state.error = toErrorMessage(error, "产品树详情加载失败");
  }).finally(() => {
    if (state.revision === revision) state.loading = false;
    if (customTreeRequests.get(key) === request) customTreeRequests.delete(key);
  });
  customTreeRequests.set(key, request);
  return request;
}

function currentProductTarget() {
  const area = materialAreaParams.value;
  return selectedProductSource.value === "custom"
    ? { productSource: "custom", customProductId: selectedProductId.value, customTreeId: selectedCustomTreeId.value, ...area }
    : { productSource: "archive", productArchiveId: selectedProductId.value, ...area };
}

async function loadSelectedProduct({ force = false, restore = null } = {}) {
  if (!props.active || disposed || hiddenArchiveSelection.value) return false;
  if (isBomTab.value) return true;
  const target = currentProductTarget();
  const key = versionProductIdentity(target);
  const sequence = ++productRequestSequence;
  const writeRevision = [branchStateRevision, versionStateRevision].join(":");
  const viewRevision = workspaceViewRevision;
  if (force && !restore) restore = currentWorkspaceSelection();
  productDataError.value = "";
  const cached = key && productDataCache.peek(target);
  if (!(force && productDataLoaded.value && hasPendingChanges())) {
    branches.value = cached?.branches || [];
    versionLogs.value = cached?.versions || [];
    productDataLoaded.value = Boolean(cached);
  }
  productDataLoading.value = Boolean(key);
  if (!key) return true;
  try {
    let data = await productDataCache.read(target, { force });
    if (disposed || !props.active || hiddenArchiveSelection.value || sequence !== productRequestSequence || key !== versionProductIdentity(currentProductTarget())) return false;
    if (writeRevision !== [branchStateRevision, versionStateRevision].join(":")) data = productDataCache.peek(target);
    if (!data) return false;
    branches.value = reuseEqualVersionCollection(branches.value, data.branches);
    versionLogs.value = reuseEqualVersionCollection(versionLogs.value, data.versions);
    productDataLoaded.value = true;
    await nextTick();
    if (disposed || !props.active || hiddenArchiveSelection.value || sequence !== productRequestSequence || key !== versionProductIdentity(currentProductTarget())) return false;
    if (restore && writeRevision === [branchStateRevision, versionStateRevision].join(":")
      && viewRevision === workspaceViewRevision && restore.includeInactive === includeInactive.value) {
      await reconcileWorkspaceSelection(restore);
    }
    workspacePersistenceReady = true;
    persistWorkspaceSelection();
    return true;
  } catch (error) {
    await refreshAccessAfterDenial(error);
    if (!disposed && props.active && sequence === productRequestSequence) productDataError.value = toErrorMessage(error, "当前产品资料加载失败");
    return false;
  } finally {
    if (!disposed && sequence === productRequestSequence) productDataLoading.value = false;
  }
}

watch([selectedProductSource, selectedProductId, isBomTab], () => {
  if (!initialSelectionPending) void loadSelectedProduct();
});

function restoreInitialSelection() {
  if (!initialSelectionPending || disposed || !props.active) return;
  if (hiddenArchiveSelection.value) {
    clearHiddenArchiveSelection();
    return;
  }
  if (selectedProduct.value) {
    const restore = initialSelectionPending;
    initialSelectionPending = null;
    if (isBomTab.value) writeMaterialSelection({ replace: true });
    else void loadSelectedProduct({ restore });
  } else if (productCatalogLoaded.value && summaryStates.archive.loaded) {
    initialSelectionPending = null;
    workspacePersistenceReady = true;
    clearWorkspaceSelection();
  }
}

async function loadSummaries(source = selectedProductSource.value, { force = false } = {}) {
  const state = summaryStates[source];
  if (!force && summaryRequests.has(source)) return summaryRequests.get(source);
  if (!force && state.loaded && !state.stale) return true;
  state.loading = true;
  state.error = "";
  const writeRevision = summaryWriteRevision;
  const request = listVersionProductSummaries({ productSource: source, includeInactive: "true" }).then((rows) => {
    if (disposed || !props.active || summaryRequests.get(source) !== request) return false;
    const byKey = new Map(rows.map((row) => [versionProductIdentity(row), row]));
    summaryWrites[source].forEach(({ revision, row }, key) => {
      if (revision > writeRevision) byKey.set(key, row);
    });
    state.items = [...byKey.values()];
    state.loaded = true;
    state.stale = false;
    restoreInitialSelection();
    return true;
  }).catch((error) => {
    if (!disposed && props.active && summaryRequests.get(source) === request) state.error = toErrorMessage(error, "产品资料统计加载失败");
    return false;
  }).finally(() => {
    if (summaryRequests.get(source) === request) {
      state.loading = false;
      summaryRequests.delete(source);
    }
  });
  summaryRequests.set(source, request);
  return request;
}

async function loadRequirementCandidates({ force = false } = {}) {
  if (!hasAppCapability(props.session, APP_CAPABILITIES.BUSINESS_ACCESS)) return true;
  if (requirementsRequest) return requirementsRequest;
  if (requirementsLoaded && !force) return true;
  requirementsLoading.value = true;
  requirementsError.value = "";
  const request = listRequirements().then((rows) => {
    if (!disposed && props.active && requirementsRequest === request) {
      requirements.value = rows;
      requirementsLoaded = true;
    }
    return true;
  }).catch((error) => {
    if (!disposed && props.active && requirementsRequest === request) requirementsError.value = toErrorMessage(error, "可关联硬件需求加载失败");
    return false;
  }).finally(() => { if (requirementsRequest === request) { requirementsLoading.value = false; requirementsRequest = null; } });
  requirementsRequest = request;
  return requirementsRequest;
}

function invalidatePageCaches() {
  productDataCache.invalidateAll();
  requirementsLoaded = false;
  customTreesStale = true;
  customTreesRequest = null;
  customTreesLoading.value = false;
  customTreeRequests.clear();
  Object.values(summaryStates).forEach((state) => { state.stale = true; });
  Object.values(customTreeStates).forEach((state) => {
    state.stale = true;
    state.revision += 1;
    state.loading = false;
    state.error = "";
  });
}

onBeforeUnmount(subscribeRequirementProductChange((event) => {
  if (event.catalogTreeChanged) return;
  pageReadRevision += 1;
  productRequestSequence += 1;
  versionStateRevision += 1;
  requirementsRequest = null;
  requirementsLoading.value = false;
  if (event.catalogProduct) {
    for (const item of [...branches.value, ...versionLogs.value]) Object.assign(item, withCustomProductLocation(item, event.catalogProduct));
    invalidatePageCaches();
    return;
  }
  requirements.value = requirements.value.filter((item) => event.sourceKind !== "hardware" || String(item.id) !== String(event.sourceId));
  for (const version of versionLogs.value) {
    version.requirements = (version.requirements || []).map((item) => (
      (item.kind || "hardware") === event.sourceKind && String(item.id) === String(event.sourceId)
        ? { ...item, ...event.item, kind: event.kind, requirementNo: event.item.requirementNo || event.item.defectNo }
        : item
    ));
    version.requirementIds = version.requirements.filter((item) => item.kind !== "software").map((item) => item.id);
    version.softwareDefectIds = version.requirements.filter((item) => item.kind === "software").map((item) => item.id);
  }
  invalidatePageCaches();
}));

function persistProductData() {
  const target = currentProductTarget();
  if (versionProductIdentity(target) && productDataLoaded.value) {
    productDataCache.write(target, { branches: [...branches.value], versions: [...versionLogs.value] });
  }
}

function refreshProductSummary() {
  persistProductData();
  if (unifiedMaterialsSupported.value) { void loadSummaries(selectedProductSource.value, { force: true }); return; }
  const source = selectedProductSource.value;
  const target = currentProductTarget();
  const key = versionProductIdentity(target);
  if (!key) return;
  const state = summaryStates[source];
  const row = {
    ...(state.items.find((item) => versionProductIdentity(item) === key) || selectedProductBranches.value[0]),
    ...target,
    mainBranchCount: selectedProductBranches.value.filter((branch) => branch.branchType === mainType.value).length,
    versionCount: selectedProductBranches.value.reduce((total, branch) => total + Number(branch.versionCount || 0), 0),
  };
  summaryWrites[source].set(key, { revision: ++summaryWriteRevision, row });
  state.items = [...state.items.filter((item) => versionProductIdentity(item) !== key), row];
}

function selectMainBranch(branch) {
  if (verificationBusy.value || pendingVerificationRevoke.value || saving.value) return;
  const apply = () => {
    workspaceViewRevision += 1; selectedCollectionId.value = null;
    activeCanvasBranchId.value = null; selectedMainBranchId.value = branch.id; writeMaterialSelection();
  };
  if (!requestLeave(apply)) apply();
}

function enterBranchCanvas(branch) {
  if (verificationBusy.value || pendingVerificationRevoke.value) return;
  const directBranch = treeBranches.value.find(
    (item) => Number(item.id) === Number(branch?.id),
  );
  if (!directBranch || directBranch.branchType !== iteratingType.value) return;
  workspaceViewRevision += 1;
  activeCanvasBranchId.value = directBranch.id;
}

function returnToMainCanvas() {
  if (verificationBusy.value || pendingVerificationRevoke.value) return;
  workspaceViewRevision += 1;
  activeCanvasBranchId.value = null;
}

async function handleMainTabKeydown(event, index) {
  const tabs = materialNavigation.value;
  if (!tabs.length) return;
  let nextIndex = index;
  if (event.key === "ArrowLeft") nextIndex = (index - 1 + tabs.length) % tabs.length;
  else if (event.key === "ArrowRight") nextIndex = (index + 1) % tabs.length;
  else if (event.key === "Home") nextIndex = 0;
  else if (event.key === "End") nextIndex = tabs.length - 1;
  else return;
  event.preventDefault();
  const target = tabs[nextIndex];
  if (target.collection) selectCollection(target.row); else selectMainBranch(target.row);
  await nextTick();
  if (!hasPendingChanges()) focusMaterialTab(`${target.collection ? "material-collection" : "main-branch"}-tab-${target.row.id}`);
}

async function loadData({ initial = false, forceCatalog = false, includeCatalog = true } = {}) {
  if (verificationBusy.value) return false;
  const revision = pageReadRevision;
  if (initial) loading.value = true;
  loadError.value = "";
  const accessSequence = ++mainAccessRequestSequence;
  try {
    const data = await apiGet("/api/dev-management/versions/main-access");
    if (disposed || !props.active || revision !== pageReadRevision) return false;
    if (accessSequence !== mainAccessRequestSequence) return false;
    updateOwnMainAccess(data.access);
  } catch (error) {
    if (disposed || revision !== pageReadRevision || accessSequence !== mainAccessRequestSequence) return false;
    clearVersionContent();
    loadError.value = toErrorMessage(error, "主干权限校验失败，请重试");
    loading.value = false;
    initialLoadComplete.value = true;
    return false;
  }
  void loadMetadata().catch((error) => {
    if (!disposed && props.active && revision === pageReadRevision) loadError.value = toErrorMessage(error, "工作流元数据加载失败");
  });
  const source = selectedProductSource.value;
  const catalogRequest = includeCatalog && source === "archive"
    ? (forceCatalog ? productCatalog.reload() : productCatalog.load())
    : Promise.resolve(null);
  catalogRequest.catch(() => {}).finally(() => {
    if (disposed || !props.active || revision !== pageReadRevision) return;
    loading.value = false;
    initialLoadComplete.value = true;
    restoreInitialSelection();
  });
  const results = await Promise.allSettled([
    catalogRequest,
    loadSummaries(source, { force: !initial }),
    source === "custom" ? loadCustomProductTrees({ force: !initial }) : Promise.resolve(true),
    initial ? Promise.resolve(true) : loadSelectedProduct({ force: true }),
  ]);
  if (disposed || !props.active || revision !== pageReadRevision) return false;
  if (source === "custom" && selectedCustomTreeId.value) await loadCustomTree(selectedCustomTreeId.value);
  if (source === "custom" && selectedProductId.value && !productDataLoaded.value) await loadSelectedProduct();
  if (!initial) await materialCollectionsRef.value?.refresh();
  if (!initialSelectionPending) workspacePersistenceReady = true;
  return results.every((result) => result.status === "fulfilled" && result.value !== false);
}

watch(
  [includeInactive, selectedProductSource, selectedProductId, selectedMainBranchId, selectedCollectionId, activeCanvasBranchId, selectedProduct],
  persistWorkspaceSelection,
  { flush: "post" },
);

async function refreshData({ notifySuccess = true, forceCatalog = false, includeCatalog = true } = {}) {
  if (refreshing.value || loading.value || saving.value || verificationBusy.value || versionAttachmentMutationBusy.value
    || bomWorkspaceRef.value?.hasPendingChanges()) return;
  refreshing.value = true;
  const revision = pageReadRevision;
  invalidatePageCaches();
  try {
    const [succeeded] = await Promise.all([
      loadData({ forceCatalog, includeCatalog }),
      bomWorkspaceRef.value?.refresh(),
    ]);
    if (succeeded && notifySuccess && !isBomTab.value) notify("版本和产品档案已刷新");
  } finally {
    if (revision === pageReadRevision) refreshing.value = false;
  }
}

function requestRefreshData(options = {}) {
  const apply = () => void refreshData(options);
  if (!bomWorkspaceRef.value?.requestLeave(apply)) apply();
}

function todayDateString() {
  const now = new Date();
  const pad = (value) => String(value).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

function emptyVersionDraft() {
  return {
    version: "",
    date: todayDateString(),
    author: props.session?.name || "",
    customer: "",
    title: "",
    content: "",
    requirementIds: [],
    softwareDefectIds: [],
  };
}

const versionDraft = reactive(emptyVersionDraft());
const versionEditSnapshot = ref("");

function fileKey(file) {
  return [file?.name || "", Number(file?.size || 0), Number(file?.lastModified || 0)].join(":");
}

function serializeVersionDraft(values = {}) {
  return JSON.stringify({
    version: text(values.version),
    date: text(values.date),
    author: text(values.author),
    customer: text(values.customer),
    title: text(values.title),
    content: text(values.content),
    requirementIds: [...new Set((values.requirementIds || []).map(String))].sort(),
    softwareDefectIds: [...new Set((values.softwareDefectIds || []).map(String))].sort(),
    pendingFiles: versionPendingFiles.value.map(fileKey).sort(),
  });
}

const versionEditDirty = computed(() => versionModalOpen.value
  && serializeVersionDraft(versionDraft) !== versionEditSnapshot.value);
const versionDraftValid = computed(() => {
  const versionPart = text(versionDraft.version);
  const keepsExistingBarePrefix = editingVersion.value?.version === "V" && !versionPart;
  return Boolean((versionPart || keepsExistingBarePrefix) && text(versionDraft.title));
});
const branchCreateDirty = computed(() => branchCreateOpen.value && dialogDraftSnapshot({
  mode: branchCreateMode.value,
  name: branchNameDraft.value,
}) !== branchDraftSnapshot.value);
const branchRenameDirty = computed(() => branchRenameOpen.value
  && dialogDraftSnapshot({ name: branchNameDraft.value }) !== branchDraftSnapshot.value);
const branchDraftValid = computed(() => Boolean(text(branchNameDraft.value)));

function versionRequirementIds(version) {
  if (Array.isArray(version?.requirements)) {
    return version.requirements.filter((requirement) => requirement.kind !== "software").map((requirement) => requirement.id);
  }
  return [...(version?.requirementIds || [])];
}

const availableRequirements = computed(() => {
  const rows = requirements.value.filter(
    (requirement) => requirementCoversProduct(requirement, selectedProduct.value),
  );
  const byId = new Map(rows.map((requirement) => [Number(requirement.id), requirement]));
  (editingVersion.value?.requirements || []).forEach((requirement) => {
    if (requirement.kind === "software") return;
    const requirementId = Number(requirement.id);
    const inCurrentScope = byId.get(requirementId);
    byId.set(requirementId, {
      ...inCurrentScope,
      ...requirement,
      historical: !inCurrentScope,
    });
  });
  return [...byId.values()];
});

function openNewVersion(branch) {
  if (productReadOnly.value || !branchCanWrite(branch) || branch.status !== activeStatus.value || branch.branchType === frozenType.value) return;
  versionDialogTrigger = document.activeElement;
  pendingVersionDialogFocus = null;
  versionCanvasRef.value?.closeDetails?.();
  editingVersion.value = null;
  editingVersionBranch.value = branch;
  versionPendingFiles.value = [];
  Object.assign(versionDraft, emptyVersionDraft());
  versionEditSnapshot.value = serializeVersionDraft(versionDraft);
  versionModalOpen.value = true;
  void loadRequirementCandidates();
}

function editVersion(version) {
  if (productReadOnly.value || !versionCanWrite(version)) return;
  const branch = branches.value.find((item) => Number(item.id) === Number(version.branchId));
  if (!branch || branch.status !== activeStatus.value || branch.branchType === frozenType.value) return;
  versionDialogTrigger = document.activeElement;
  pendingVersionDialogFocus = null;
  versionCanvasRef.value?.closeDetails?.();
  editingVersion.value = version;
  editingVersionBranch.value = branch;
  versionPendingFiles.value = [];
  const existingVersionLabel = text(version.version);
  Object.assign(versionDraft, emptyVersionDraft(), {
    version: versionLabelBody(existingVersionLabel),
    date: version.date,
    author: version.author,
    customer: version.customer,
    title: version.title,
    content: version.content,
    requirementIds: versionRequirementIds(version),
    softwareDefectIds: (version.requirements || []).filter((requirement) => requirement.kind === "software").map((requirement) => requirement.id),
  });
  versionEditSnapshot.value = serializeVersionDraft(versionDraft);
  versionModalOpen.value = true;
  void loadRequirementCandidates();
}

function closeVersionModal() {
  const trigger = versionDialogTrigger;
  const leaving = typeof pendingVersionLeaveAction === "function";
  versionModalOpen.value = false;
  versionEditConfirmOpen.value = false;
  editingVersion.value = null;
  editingVersionBranch.value = null;
  versionPendingFiles.value = [];
  versionEditSnapshot.value = "";
  versionDialogTrigger = null;
  pendingVersionDialogFocus = leaving ? null : trigger;
  completeVersionLeave();
}

function handleVersionDialogAfterLeave() {
  if (versionModalOpen.value) return;
  const trigger = pendingVersionDialogFocus;
  pendingVersionDialogFocus = null;
  restoreVersionDialogFocus(trigger);
}

function requestCloseVersionModal() {
  if (saving.value || versionAttachmentMutationBusy.value) return;
  if (versionEditDirty.value) versionEditConfirmOpen.value = true;
  else closeVersionModal();
}

async function saveVersionFromExit() {
  versionEditConfirmOpen.value = false;
  await saveVersion();
}

function continueVersionEditing() {
  versionEditConfirmOpen.value = false;
  pendingVersionLeaveAction = null;
}

function replaceVersionAttachments(versionId, attachments) {
  const index = versionLogs.value.findIndex((item) => Number(item.id) === Number(versionId));
  if (index >= 0) versionLogs.value[index] = { ...versionLogs.value[index], attachments: [...attachments] };
  if (Number(editingVersion.value?.id) === Number(versionId)) {
    editingVersion.value = index >= 0 ? versionLogs.value[index] : { ...editingVersion.value, attachments };
  }
  persistProductData();
}

function invalidateVersionRead(id) {
  const key = Number(id);
  const token = (latestVersionRequests.get(key) || 0) + 1;
  latestVersionRequests.set(key, token);
  return token;
}

function versionAreaContext(record = {}) {
  if (unifiedMaterialsSupported.value && record.materialArea) return { materialArea: record.materialArea };
  return materialAreaParams.value;
}

function versionOperationIdentity() {
  return JSON.stringify([workspaceSessionIdentity.value, pageReadRevision, props.active, materialTab.value, currentProductTarget()]);
}

function applyLatestVersion(record) {
  if (disposed || !record?.id) return;
  if (record.access?.mainKind && !ownMainAccess.value[record.access.mainKind]?.read) return;
  invalidateVersionRead(record.id);
  versionStateRevision += 1;
  const key = versionProductIdentity(record);
  if (key === versionProductIdentity(currentProductTarget())
    && (!unifiedMaterialsSupported.value || record.materialArea === materialTab.value)) {
    versionLogs.value = upsertVersionEntity(versionLogs.value, record);
    persistProductData();
  } else {
    const cached = productDataCache.peek(record);
    if (cached) productDataCache.write(record, { ...cached, versions: upsertVersionEntity(cached.versions, record) });
  }
  if (Number(editingVersion.value?.id) === Number(record.id)) editingVersion.value = record;
}

async function refreshVersion(id) {
  if (isBomTab.value) return;
  const token = invalidateVersionRead(id);
  const identity = versionOperationIdentity();
  try {
    const record = await getVersion(id, branches.value, versionAreaContext());
    const current = versionLogs.value.find((item) => Number(item.id) === Number(id));
    if (!disposed && identity === versionOperationIdentity() && latestVersionRequests.get(Number(id)) === token
      && Number(record.verificationRevision) >= Number(current?.verificationRevision || 0)) applyLatestVersion(record);
  } catch (error) {
    if (disposed || identity !== versionOperationIdentity()) return;
    await refreshAccessAfterDenial(error);
    if (!disposed && identity === versionOperationIdentity() && latestVersionRequests.get(Number(id)) === token) notify(toErrorMessage(error, "最新版本详情加载失败，请刷新后重试"));
  }
}

function requestVerification(payload) {
  if (!versionCanWrite(payload?.version) || verificationBusy.value || pendingVerificationRevoke.value || productReadOnly.value) return;
  verificationError.value = {};
  if (!payload.verified) pendingVerificationRevoke.value = payload;
  else void saveVerification(payload);
}

async function saveVerification(payload = pendingVerificationRevoke.value) {
  if (!payload || !versionCanWrite(payload.version) || verificationBusy.value || productReadOnly.value) return;
  const current = versionLogs.value.find((record) => Number(record.id) === Number(payload.version.id));
  if (!current || versionAttachmentBusy(current)) return;
  const identity = versionOperationIdentity();
  verificationBusy.value = true;
  invalidateVersionRead(current.id);
  versionStateRevision += 1;
  persistProductData();
  verificationError.value = {};
  try {
    const saved = await verifyVersion(current.id, {
      kind: payload.kind, verified: payload.verified, expectedRevision: payload.version.verificationRevision,
      ...versionAreaContext(current),
    }, branches.value);
    if (disposed || identity !== versionOperationIdentity()) return;
    applyLatestVersion(saved);
    pendingVerificationRevoke.value = null;
    notify(`${VERSION_VERIFICATION_LABELS[payload.kind]}${payload.verified ? '已完成' : '已撤销'}`);
  } catch (error) {
    if (disposed || identity !== versionOperationIdentity()) return;
    await refreshAccessAfterDenial(error);
    let message = error.code === "VERSION_VERIFICATION_CONFLICT"
      ? "版本核验或内容已发生变化，请刷新当前版本后重试"
      : toErrorMessage(error, "版本核验保存失败，请重试");
    if (error.code === "VERSION_VERIFICATION_CONFLICT") {
      try {
        const latest = await getVersion(current.id, branches.value, versionAreaContext(current));
        if (disposed || identity !== versionOperationIdentity()) return;
        applyLatestVersion(latest);
        if (pendingVerificationRevoke.value) pendingVerificationRevoke.value = { ...payload, version: latest };
        message = "版本核验或内容已发生变化，已刷新当前版本，请重试";
      } catch (refreshError) { notify(toErrorMessage(refreshError, "最新版本加载失败，请刷新后重试")); }
    }
    verificationError.value = { versionId: current.id, message };
    notify(message);
  } finally {
    versionStateRevision += 1;
    verificationBusy.value = false;
  }
}

function mergeVersionAttachment(versionId, attachment) {
  const version = versionLogs.value.find((item) => Number(item.id) === Number(versionId));
  if (version) replaceVersionAttachments(versionId, appendAttachment(version.attachments, attachment));
  else if (Number(editingVersion.value?.id) === Number(versionId)) {
    editingVersion.value.attachments = appendAttachment(editingVersion.value.attachments, attachment);
  }
}

function selectedAttachmentFiles(event) {
  const files = Array.from(event?.target?.files || []);
  if (event?.target) event.target.value = "";
  return acceptedAttachmentFiles(files, notify);
}

function uploadVersionFiles(version, files) {
  if (!version?.id || !files.length) return [];
  const versionId = version.id;
  return attachmentUploadQueue.enqueueMany(files, () => ({
    entityType: "version",
    entityId: versionId,
    targetLabel: version.version || version.title || String(versionId),
    materialScope: { ...materialUploadScope.value, sessionIdentity: workspaceSessionIdentity.value },
    uploadedBy: props.session?.userId || "",
    uploadedByName: props.session?.name || "",
    uploadOptions: { formFields: { operationId: crypto.randomUUID() } },
  }));
}

function selectVersionAttachments(event) {
  if (!branchCanWrite(editingVersionBranch.value) || productReadOnly.value) return;
  const files = selectedAttachmentFiles(event);
  if (!files.length || versionAttachmentMutationBusy.value) return;
  if (!editingVersion.value?.id) {
    const pending = new Map(versionPendingFiles.value.map((file) => [fileKey(file), file]));
    files.forEach((file) => pending.set(fileKey(file), file));
    versionPendingFiles.value = [...pending.values()];
    return;
  }
  if (versionAttachmentBusy(editingVersion.value)) return;
  uploadVersionFiles(editingVersion.value, files);
  notify(files.length > 1 ? `${files.length} 个版本附件已加入上传队列` : "版本附件已加入上传队列");
}

async function unlinkVersionAttachment(version, attachment) {
  if (!versionCanWrite(version) || versionAttachmentMutationBusy.value || versionAttachmentBusy(version) || productReadOnly.value) return;
  const identity = versionOperationIdentity();
  versionAttachmentMutationBusy.value = true;
  invalidateVersionRead(version.id);
  versionStateRevision += 1;
  persistProductData();
  try {
    await unlinkAttachmentApi(attachment.id, "version", version.id);
    if (disposed || identity !== versionOperationIdentity()) return;
    replaceVersionAttachments(version.id, (version.attachments || []).filter((item) => Number(item.id) !== Number(attachment.id)));
    await refreshVersion(version.id);
    notify("版本附件关联已解除");
  } catch (error) {
    if (disposed || identity !== versionOperationIdentity()) return;
    await refreshAccessAfterDenial(error);
    notify(toErrorMessage(error, "版本附件移除失败"));
  } finally {
    versionAttachmentMutationBusy.value = false;
  }
}

async function saveVersion() {
  if (!branchCanWrite(editingVersionBranch.value) || productReadOnly.value || saving.value || versionAttachmentMutationBusy.value) return;
  if (!versionDraftValid.value) {
    notify("请填写版本号和版本标题");
    return;
  }
  const identity = versionOperationIdentity();
  saving.value = true;
  if (editingVersion.value?.id) invalidateVersionRead(editingVersion.value.id);
  branchStateRevision += 1;
  versionStateRevision += 1;
  persistProductData();
  const wasEditing = Boolean(editingVersion.value);
  try {
    const values = {
      ...versionDraft,
      version: `V${text(versionDraft.version)}`,
      branchId: editingVersionBranch.value.id,
      ...materialAreaParams.value,
    };
    const saved = wasEditing
      ? await updateVersion(editingVersion.value.id, values, branches.value)
      : await createVersion(values, branches.value);
    if (disposed || identity !== versionOperationIdentity() || (saved.access?.mainKind && !ownMainAccess.value[saved.access.mainKind]?.read)) return;
    versionStateRevision += 1;
    versionLogs.value = upsertVersionEntity(versionLogs.value, saved);
    if (!wasEditing) {
      branches.value = adjustBranchVersionCount(branches.value, saved.branchId, 1);
    }
    refreshProductSummary();
    const queuedAttachmentCount = !wasEditing
      ? uploadVersionFiles(saved, [...versionPendingFiles.value]).length
      : 0;
    closeVersionModal();
    notify(wasEditing
      ? "版本已更新"
      : queuedAttachmentCount
        ? `版本已创建，${queuedAttachmentCount} 个附件已加入上传队列`
        : "版本已创建");
  } catch (error) {
    if (disposed || identity !== versionOperationIdentity()) return;
    await refreshAccessAfterDenial(error);
    notify(toErrorMessage(error, "版本保存失败"));
  } finally {
    saving.value = false;
  }
}

function openCreateMain() {
  if (!canCreateProductMaterials.value) return;
  branchDialogTrigger = document.activeElement;
  pendingBranchDialogFocus = null;
  versionCanvasRef.value?.closeDetails?.();
  branchCreateMode.value = mainType.value;
  branchSourceVersion.value = null;
  branchNameDraft.value = "";
  branchDraftSnapshot.value = dialogDraftSnapshot({ mode: branchCreateMode.value, name: branchNameDraft.value });
  branchCreateOpen.value = true;
}

function openCreateBranch(version) {
  const sourceBranch = branches.value.find(
    (branch) => Number(branch.id) === Number(version?.branchId),
  );
  if (
    productReadOnly.value
    || !branchCanWrite(sourceBranch)
    || activeCanvasBranch.value
    || !version
    || sourceBranch?.branchType !== mainType.value
    || Number(sourceBranch.id) !== Number(selectedMainBranch.value?.id)
  ) return;
  branchDialogTrigger = document.activeElement;
  pendingBranchDialogFocus = null;
  versionCanvasRef.value?.closeDetails?.();
  branchCreateMode.value = iteratingType.value;
  branchSourceVersion.value = version;
  branchNameDraft.value = "";
  branchDraftSnapshot.value = dialogDraftSnapshot({ mode: branchCreateMode.value, name: branchNameDraft.value });
  branchCreateOpen.value = true;
}

function closeBranchCreate() {
  const trigger = branchDialogTrigger;
  const leaving = typeof pendingVersionLeaveAction === "function";
  branchCreateOpen.value = false;
  branchExitConfirmOpen.value = false;
  branchExitMode.value = "";
  branchDraftSnapshot.value = "";
  branchSourceVersion.value = null;
  branchNameDraft.value = "";
  branchDialogTrigger = null;
  pendingBranchDialogFocus = leaving ? null : trigger;
  completeVersionLeave();
}

function requestCloseBranchCreate() {
  if (saving.value || branchExitConfirmOpen.value) return;
  if (branchCreateDirty.value) {
    branchExitMode.value = "create";
    branchExitConfirmOpen.value = true;
  } else closeBranchCreate();
}

async function saveBranch() {
  const name = text(branchNameDraft.value);
  if (!name || saving.value || productReadOnly.value) {
    if (!name) notify("请输入版本线名称");
    return;
  }
  if (!canCreateBranch.value) return;
  const identity = versionOperationIdentity();
  saving.value = true;
  branchStateRevision += 1;
  versionStateRevision += 1;
  persistProductData();
  try {
    const payload = branchCreateMode.value === mainType.value
      ? { name, branchType: mainType.value, productSource: "custom", customProductId: selectedProductId.value }
      : { name, branchType: branchCreateMode.value, baseVersionId: branchSourceVersion.value.id };
    Object.assign(payload, materialAreaParams.value);
    const saved = await createBranch(payload);
    if (disposed || identity !== versionOperationIdentity() || (saved.access?.mainKind && !ownMainAccess.value[saved.access.mainKind]?.read)) return;
    versionStateRevision += 1;
    branches.value = upsertVersionEntity(branches.value, saved);
    refreshProductSummary();
    closeBranchCreate();
    activeCanvasBranchId.value = null;
    if (saved.branchType === mainType.value) selectedMainBranchId.value = saved.id;
    notify(saved.branchType === mainType.value ? "主干已创建" : "分支已创建");
  } catch (error) {
    if (disposed || identity !== versionOperationIdentity()) return;
    await refreshAccessAfterDenial(error);
    notify(toErrorMessage(error, "版本线创建失败"));
  } finally {
    saving.value = false;
  }
}

function openRenameBranch(branch) {
  if (branch?.isDefaultMain) { notify("受管主干请到版本主干读写权限的管理主干中维护"); return; }
  if (productReadOnly.value || !branch || branch.status !== activeStatus.value) return;
  branchDialogTrigger = document.activeElement;
  pendingBranchDialogFocus = null;
  versionCanvasRef.value?.closeDetails?.();
  editingBranch.value = branch;
  branchNameDraft.value = branch.name;
  branchDraftSnapshot.value = dialogDraftSnapshot({ name: branchNameDraft.value });
  branchRenameOpen.value = true;
}

function closeBranchRename() {
  const trigger = branchDialogTrigger;
  const leaving = typeof pendingVersionLeaveAction === "function";
  branchRenameOpen.value = false;
  branchExitConfirmOpen.value = false;
  branchExitMode.value = "";
  branchDraftSnapshot.value = "";
  editingBranch.value = null;
  branchNameDraft.value = "";
  branchDialogTrigger = null;
  pendingBranchDialogFocus = leaving ? null : trigger;
  completeVersionLeave();
}

function handleBranchDialogAfterLeave() {
  if (branchCreateOpen.value || branchRenameOpen.value) return;
  const trigger = pendingBranchDialogFocus;
  pendingBranchDialogFocus = null;
  restoreVersionDialogFocus(trigger);
}

function requestCloseBranchRename() {
  if (saving.value || branchExitConfirmOpen.value) return;
  if (branchRenameDirty.value) {
    branchExitMode.value = "rename";
    branchExitConfirmOpen.value = true;
  } else closeBranchRename();
}

function discardBranchDraft() {
  if (branchExitMode.value === "create") closeBranchCreate();
  else closeBranchRename();
}

function continueBranchEditing() {
  branchExitConfirmOpen.value = false;
  pendingVersionLeaveAction = null;
}

function completeVersionLeave() {
  const leaveAction = pendingVersionLeaveAction;
  pendingVersionLeaveAction = null;
  if (typeof leaveAction === "function") leaveAction();
}

function restoreVersionDialogFocus(trigger) {
  nextTick(() => {
    const fallback = document.querySelector(".pd-version-canvas-shell button:not([disabled])");
    (trigger?.isConnected ? trigger : fallback)?.focus?.();
  });
}

function requestLeave(action) {
  if (bomWorkspaceRef.value?.requestLeave(action)) return true;
  if (materialCollectionsRef.value?.requestLeave?.(action)) return true;
  if (productionMaterialsRef.value?.requestLeave?.(action)) return true;
  if (customCatalogMaintenanceRef.value?.requestLeave?.(action)) return true;
  if (developmentMaterialsRef.value?.requestLeave?.(action)) return true;
  if (verificationBusy.value || pendingVerificationRevoke.value || saving.value || versionAttachmentMutationBusy.value || versionEditConfirmOpen.value || branchExitConfirmOpen.value) return true;
  if (branchRenameDirty.value) {
    pendingVersionLeaveAction = action;
    requestCloseBranchRename();
    return true;
  }
  if (branchCreateDirty.value) {
    pendingVersionLeaveAction = action;
    requestCloseBranchCreate();
    return true;
  }
  if (versionEditDirty.value) {
    pendingVersionLeaveAction = action;
    requestCloseVersionModal();
    return true;
  }
  return false;
}

async function saveBranchFromExit() {
  const mode = branchExitMode.value;
  branchExitConfirmOpen.value = false;
  if (mode === "create") await saveBranch();
  else await saveBranchName();
}

async function saveBranchName() {
  const name = text(branchNameDraft.value);
  if (!name || saving.value || !branchCanWrite(editingBranch.value)) return;
  const identity = versionOperationIdentity();
  saving.value = true;
  branchStateRevision += 1;
  versionStateRevision += 1;
  persistProductData();
  try {
    const saved = await renameBranchApi(editingBranch.value.id, name, versionAreaContext(editingBranch.value));
    if (disposed || identity !== versionOperationIdentity()) return;
    branches.value = upsertVersionEntity(branches.value, saved);
    refreshProductSummary();
    closeBranchRename();
    notify("版本线已重命名");
  } catch (error) {
    if (disposed || identity !== versionOperationIdentity()) return;
    await refreshAccessAfterDenial(error);
    notify(toErrorMessage(error, "版本线重命名失败"));
  } finally {
    saving.value = false;
  }
}

function requestDeactivateBranch(branch) {
  if (branch?.isDefaultMain) { notify("受管主干请到版本主干读写权限的管理主干中维护"); return; }
  if (productReadOnly.value || !branchCanWrite(branch) || mainDeletionBusy.value) return;
  const open = () => {
    if (productReadOnly.value || !branchCanWrite(branch) || mainDeletionBusy.value) return;
    pendingActionError.value = "";
    pendingAction.value = { type: "deactivate", item: branch };
  };
  if (!requestLeave(open)) open();
}

function requestDeleteBranch(branch) {
  if (branch?.isDefaultMain) { notify("受管主干请到版本主干读写权限的管理主干中维护"); return; }
  if (!branchCanWrite(branch) || productReadOnly.value
    || saving.value || verificationBusy.value || pendingVerificationRevoke.value || versionAttachmentMutationBusy.value) return;
  if (branchAttachmentBusy(branch)) {
    notify("该版本线仍有附件正在上传，请先取消或等待上传完成");
    return;
  }
  const open = () => {
    if (!branchCanWrite(branch) || productReadOnly.value || mainDeletionBusy.value) return;
    pendingActionError.value = "";
    pendingAction.value = { type: branch.branchType === mainType.value ? "main" : "branch", item: branch };
  };
  if (!requestLeave(open)) open();
}

function handleActionDialogAfterLeave() {
  if (!mainDeleteFocusPending) return;
  mainDeleteFocusPending = false;
  nextTick(() => {
    if (disposed || !props.active) return;
    const target = document.querySelector('.pd-main-tabs [aria-selected="true"]')
      || document.querySelector(".pd-version-head h2");
    target?.focus?.();
  });
}

function requestDeleteVersion(version) {
  if (productReadOnly.value || !versionCanWrite(version)) return;
  if (versionAttachmentBusy(version)) {
    notify("该版本仍有附件正在上传，请先取消或等待上传完成");
    return;
  }
  pendingAction.value = { type: "version", item: version };
  pendingActionError.value = "";
}

async function reactivateBranch(branch) {
  if (!branchCanWrite(branch) || productReadOnly.value || saving.value) return;
  const identity = versionOperationIdentity();
  saving.value = true;
  branchStateRevision += 1;
  versionStateRevision += 1;
  persistProductData();
  try {
    const saved = await reactivateBranchApi(branch.id, versionAreaContext(branch));
    if (disposed || identity !== versionOperationIdentity()) return;
    branches.value = upsertVersionEntity(branches.value, saved);
    refreshProductSummary();
    notify("版本线已恢复");
  } catch (error) {
    if (disposed || identity !== versionOperationIdentity()) return;
    await refreshAccessAfterDenial(error);
    notify(toErrorMessage(error, "版本线恢复失败"));
  } finally {
    saving.value = false;
  }
}

function isBranchDeletion(action) {
  return action?.type === "main" || action?.type === "branch";
}

const actionDialogTitle = computed(() => pendingAction.value?.type === "main" ? "确认删除主干"
  : pendingAction.value?.type === "branch" ? "确认删除分支"
  : pendingAction.value?.type === "deactivate" ? "确认停用版本线" : "确认删除版本");
const actionDialogMessage = computed(() => {
  const action = pendingAction.value;
  if (action?.type === "main") return `确认删除主干“${action.item.name}”及全部子分支和版本吗？包括活动及已停用内容，删除后无法在页面恢复。`
    + (action.item.isDefaultMain ? "此默认主干将在下一次成功目录刷新时重新补齐，旧内容不会恢复。" : "");
  if (action?.type === "branch") return `确认删除分支“${action.item.name}”及全部子分支和版本吗？包括活动及已停用内容，删除后无法在页面恢复。父级版本线及来源版本保留。`;
  return action?.type === "deactivate"
    ? `停用“${action.item.name || ""}”后，其版本只能在“包含已停用”模式中查看。存在活动子分支时无法停用。`
    : `确认删除版本“${action?.item?.version || ""}”吗？作为任何分支来源的版本不能删除。`;
});

async function confirmPendingAction() {
  if (!pendingAction.value || saving.value) return;
  const action = pendingAction.value;
  const identity = versionOperationIdentity();
  if (isBranchDeletion(action) && false) return;
  if (productReadOnly.value) return;
  if (action.type === "version" ? !versionCanWrite(action.item) : !branchCanWrite(action.item)) return;
  if (action.type === "version" && versionAttachmentBusy(action.item)) {
    notify("该版本仍有附件正在上传，请先取消或等待上传完成");
    return;
  }
  if (isBranchDeletion(action) && branchAttachmentBusy(action.item)) {
    pendingActionError.value = "该版本线仍有附件正在上传，请先取消或等待上传完成";
    return;
  }
  pendingActionError.value = "";
  saving.value = true;
  branchStateRevision += 1;
  versionStateRevision += 1;
  if (action.type === "version") invalidateVersionRead(action.item.id);
  persistProductData();
  try {
    if (isBranchDeletion(action)) {
      const removedBranches = branchTreeIds(action.item);
      await (action.type === "main" ? deleteMainBranch : deleteVersionBranch)(action.item.id, versionAreaContext(action.item));
      if (disposed || identity !== versionOperationIdentity()) return;
      versionCanvasRef.value?.closeDetails();
      versionLogs.value.filter(item => removedBranches.has(Number(item.branchId))).forEach(item => invalidateVersionRead(item.id));
      branches.value = branches.value.filter(item => !removedBranches.has(Number(item.id)));
      versionLogs.value = versionLogs.value.filter(item => !removedBranches.has(Number(item.branchId)));
      if (removedBranches.has(Number(activeCanvasBranchId.value))) activeCanvasBranchId.value = null;
      if (removedBranches.has(Number(selectedMainBranchId.value))) selectedMainBranchId.value = mainBranches.value[0]?.id ?? null;
      workspaceViewRevision += 1;
      refreshProductSummary();
      mainDeleteFocusPending = true;
      pendingAction.value = null;
      notify(`${action.type === "main" ? "主干" : "分支"}及全部子分支和版本已删除`);
      // Write the cleaned cache before refreshing so failed/obsolete reads cannot restore the tree.
      await loadSelectedProduct({ force: true });
      return;
    }
    if (action.type === "deactivate") await deactivateBranchApi(action.item.id, versionAreaContext(action.item));
    else await deleteVersionApi(action.item.id, versionAreaContext(action.item));
    if (disposed || identity !== versionOperationIdentity()) return;
    if (action.type === "deactivate") {
      branches.value = branches.value.map((branch) => Number(branch.id) === Number(action.item.id)
        ? { ...branch, status: inactiveStatus.value } : branch);
      if (!includeInactive.value) mainDeleteFocusPending = true;
    } else {
      versionLogs.value = versionLogs.value.filter((version) => Number(version.id) !== Number(action.item.id));
      branches.value = adjustBranchVersionCount(branches.value, action.item.branchId, -1);
    }
    refreshProductSummary();
    pendingAction.value = null;
    notify(action.type === "deactivate" ? "版本线已停用" : "版本已删除");
  } catch (error) {
    if (disposed || identity !== versionOperationIdentity()) return;
    await refreshAccessAfterDenial(error);
    pendingActionError.value = toErrorMessage(error, action.type === "main" ? "主干删除失败"
      : action.type === "branch" ? "分支删除失败"
      : action.type === "deactivate" ? "版本线停用失败" : "版本删除失败");
    notify(pendingActionError.value);
  } finally {
    saving.value = false;
  }
}

function handleKeydown(event) {
  if (event.key !== "Escape" || event.defaultPrevented || versionEditConfirmOpen.value || branchExitConfirmOpen.value) return;
  if (branchRenameOpen.value) requestCloseBranchRename();
  else if (branchCreateOpen.value) requestCloseBranchCreate();
  else if (versionModalOpen.value) requestCloseVersionModal();
  else return;
  event.preventDefault();
  event.stopImmediatePropagation();
}

onMounted(() => window.addEventListener("keydown", handleKeydown));
onBeforeUnmount(() => {
  disposed = true;
  productRequestSequence += 1;
  versionStateRevision += 1;
  window.removeEventListener("keydown", handleKeydown);
});

watch(() => props.active, (active) => {
  if (active) return;
  pageReadRevision += 1;
  productRequestSequence += 1;
  invalidatePageCaches();
  summaryRequests.clear();
  summaryWrites.archive.clear();
  summaryWrites.custom.clear();
  Object.values(summaryStates).forEach((state) => { state.loading = false; });
  requirementsRequest = null;
  requirementsLoading.value = false;
  latestVersionRequests.forEach((token, id) => latestVersionRequests.set(id, token + 1));
  productDataLoading.value = false;
  loading.value = false;
  refreshing.value = false;
  cancelActiveRefresh?.();
});

function clearVersionContent() {
  productRequestSequence++;
  branchStateRevision++;
  versionStateRevision++;
  invalidatePageCaches();
  summaryRequests.clear();
  summaryWrites.archive.clear();
  summaryWrites.custom.clear();
  latestVersionRequests.forEach((token, id) => latestVersionRequests.set(id, token + 1));
  branches.value = [];
  versionLogs.value = [];
  versionCanvasRef.value?.closeDetails?.();
  editingVersion.value = null;
  editingVersionBranch.value = null;
  versionModalOpen.value = false;
  branchCreateOpen.value = false;
  branchRenameOpen.value = false;
  editingBranch.value = null;
  branchSourceVersion.value = null;
  branchNameDraft.value = "";
  versionPendingFiles.value = [];
  Object.assign(versionDraft, emptyVersionDraft());
  versionEditConfirmOpen.value = false;
  branchExitConfirmOpen.value = false;
  branchExitMode.value = "";
  pendingVersionLeaveAction = null;
  versionDialogTrigger = null;
  branchDialogTrigger = null;
  pendingVersionDialogFocus = null;
  pendingBranchDialogFocus = null;
  verificationError.value = {};
  versionEditSnapshot.value = "";
  branchDraftSnapshot.value = "";
  pendingAction.value = null;
  mainDeleteFocusPending = false;
  pendingVerificationRevoke.value = null;
  for (const state of Object.values(summaryStates)) { state.items = []; state.loaded = false; }
}
async function refreshAccessAfterDenial(error) {
  if (![403, 404].includes(Number(error?.status)) || disposed) return;
  const sequence = ++mainAccessRequestSequence;
  try {
    const data = await apiGet("/api/dev-management/versions/main-access");
    if (!disposed && sequence === mainAccessRequestSequence) updateOwnMainAccess(data.access);
  } catch {
    if (!disposed && sequence === mainAccessRequestSequence) clearVersionContent();
  }
}
function updateOwnMainAccess(access) {
  const next = access || {};
  const changed = JSON.stringify(next) !== JSON.stringify(ownMainAccess.value);
  if (changed) clearVersionContent();
  ownMainAccess.value = next;
  if (changed) emit("main-access-change", next);
}
watch(() => props.session?.versionMainAccess, value => {
  if (JSON.stringify(value || {}) === JSON.stringify(ownMainAccess.value)) return;
  mainAccessRequestSequence++;
  updateOwnMainAccess(value);
});

function hasPendingChanges() {
  return Boolean(bomWorkspaceRef.value?.hasPendingChanges() || materialCollectionsRef.value?.hasPendingChanges?.() || productionMaterialsRef.value?.hasPendingChanges?.() || customCatalogMaintenanceRef.value?.hasPendingChanges?.() || developmentMaterialsRef.value?.hasPendingChanges?.() || saving.value || versionAttachmentMutationBusy.value || verificationBusy.value || pendingVerificationRevoke.value || versionEditDirty.value || branchCreateDirty.value || branchRenameDirty.value);
}

function clearHiddenArchiveSelection() {
  productRequestSequence += 1;
  workspaceViewRevision += 1;
  initialSelectionPending = null;
  workspacePersistenceReady = true;
  clearWorkspaceSelection();
  writeMaterialSelection({ replace: true });
  retainedArchiveProduct.value = null;
  persistWorkspaceSelection();
}

watch([archiveSelectedProduct, selectedProductSource, hiddenArchiveSelection], () => {
  if (selectedProductSource.value === "archive" && !hiddenArchiveSelection.value
    && !isHiddenMaterialProductDomain(archiveSelectedProduct.value?.productDomain)) {
    retainedArchiveProduct.value = archiveSelectedProduct.value;
  }
}, { immediate: true, flush: "sync" });

const workspaceSessionIdentity = computed(() => JSON.stringify([
  props.session?.userId, props.session?.actorUserId, props.session?.sessionId, props.session?.isProxying,
]));
watch(workspaceSessionIdentity, () => { retainedCollection.value = null; });
watch(() => JSON.stringify([workspaceSessionIdentity.value, selectedProductSource.value, selectedProductId.value, materialTab.value, unifiedMaterialsSupported.value]), () => {
  if (isBomTab.value) {
    activeAreaStorageKey = "";
    pendingAreaRestore = null;
    selectedCollectionId.value = null;
    productRequestSequence++;
    productDataLoading.value = false;
    productDataLoaded.value = false;
    productDataError.value = "";
    return;
  }
  if (!unifiedMaterialsSupported.value) return;
  activeAreaStorageKey = `mj-dev-management.material-area.v1:${JSON.stringify([props.session?.userId, props.session?.actorUserId, props.session?.isProxying, selectedProductSource.value, selectedProductId.value, materialTab.value])}`;
  let saved = {};
  try { saved = JSON.parse(browserStorage?.getItem(activeAreaStorageKey) || "{}"); } catch {}
  const route = readMaterialSelection(window.location.href);
  const sameRoute = route?.tab === materialTab.value && route?.source === selectedProductSource.value && route?.productId === Number(selectedProductId.value);
  pendingAreaRestore = saved || {};
  selectedCollectionId.value = sameRoute ? route.collectionId : saved?.collectionId || null;
  selectedMainBranchId.value = saved?.mainBranchId || null;
  activeCanvasBranchId.value = null;
  includeInactive.value = saved?.includeInactive === true;
  retainedCollection.value = null;
  productRequestSequence++;
  productDataLoaded.value = false;
  if (selectedProductId.value && props.active) void loadSelectedProduct();
}, { flush: "sync", immediate: true });
watch(() => materialCollections.value, rows => {
  if (!unifiedMaterialsSupported.value || materialTab.value !== "development" || selectedCollectionId.value) return;
  const url = new URL(window.location.href);
  if (url.searchParams.has("materialCollection") || !["materialFolder", "materialSearch", "materialSort"].some(key => url.searchParams.has(key))) return;
  const legacy = rows.find(row => row.legacyDefault);
  if (!legacy) {
    if (materialCollectionsRef.value?.loading || !materialCollectionsRef.value?.supported) return;
    for (const key of ["materialFolder", "materialSearch", "materialSort"]) url.searchParams.delete(key);
    window.history.replaceState(window.history.state, "", url);
    notify("原开发资料资料夹已删除，旧目录地址已失效");
    return;
  }
  selectedCollectionId.value = legacy.id;
  url.searchParams.set("materialCollection", legacy.id);
  window.history.replaceState(window.history.state, "", url);
});
watch([hiddenArchiveSelection, hasPendingChanges, () => props.active, workspaceSessionIdentity], () => {
  if (!hiddenArchiveSelection.value || disposed || !props.active) return;
  const id = selectedProductId.value;
  const identity = workspaceSessionIdentity.value;
  const clear = () => {
    if (!disposed && props.active && hiddenArchiveSelection.value
      && id === selectedProductId.value && identity === workspaceSessionIdentity.value) clearHiddenArchiveSelection();
  };
  if (initialSelectionPending || !requestLeave(clear)) clear();
}, { flush: "post" });

defineExpose({
  hasPendingChanges,
  requestLeave,
});

useActivePageRefresh(
  () => props.active,
  ({ initial }) => {
    let cancel;
    const cancelled = new Promise((resolve) => { cancel = () => resolve(false); });
    cancelActiveRefresh = cancel;
    const request = initial ? loadData({ initial: true }) : refreshData({ notifySuccess: false });
    return Promise.race([request, cancelled]).finally(() => {
      if (cancelActiveRefresh === cancel) cancelActiveRefresh = null;
    });
  },
);
onMounted(() => {
  window.addEventListener("popstate", handleMaterialHistory);

  void handleMaterialHistory();
});

onBeforeUnmount(() => {

  window.removeEventListener("popstate", handleMaterialHistory);
});
</script>

<template>
  <div class="pd-versions-board" :aria-busy="loading || refreshing">
    <span v-if="refreshing" class="sr-only" role="status" aria-live="polite">资料数据更新中</span>
    <div v-if="loadError && !loading" class="pd-api-state offline" role="alert"><span>{{ loadError }}</span><button type="button" class="pd-text-button" @click="requestRefreshData({ notifySuccess: false })">重试</button></div>
    <div class="pd-version-layout">
      <section class="pd-panel pd-catalog-panel">
        <header class="pd-panel-head pd-catalog-head"><div><h2>资料管理</h2><p>按具体产品维护生产资料与开发资料</p></div><span v-if="!initialLoading" class="pd-panel-count">{{ visibleCatalogProductCount }} 个产品</span></header>
        <DevManagementLoadingState :active="initialLoading" compact label="正在加载产品目录..." />
        <template v-if="!initialLoading">
          <div class="pd-catalog-source">
            <div class="pd-product-source-tabs" role="tablist" aria-label="资料产品来源">
              <button type="button" role="tab" :aria-selected="selectedProductSource === 'archive'" :class="{ active: selectedProductSource === 'archive' }" @click="changeCatalogSource('archive')">产品档案</button>
              <button v-if="canViewOrdinaryVersions" type="button" role="tab" :aria-selected="selectedProductSource === 'custom'" :class="{ active: selectedProductSource === 'custom' }" @click="changeCatalogSource('custom')">自定义产品树</button>
            </div>
            <div class="pd-catalog-actions">
              <button type="button" class="pd-icon-button" :disabled="refreshing" :title="isBomTab ? '刷新 BOM 和产品目录' : '刷新版本和产品目录'" :aria-label="isBomTab ? '刷新 BOM 和产品目录' : '刷新版本和产品目录'" @click="requestRefreshData({ forceCatalog: selectedProductSource === 'archive' })"><RefreshCw :size="14" /></button>
            </div>
          </div>
          <div v-if="selectedProductSource === 'archive' && productCatalogError" class="pd-api-state offline pd-catalog-error" role="alert"><span>产品档案加载失败：{{ productCatalogError }}。{{ productTaxonomy.length ? "已保留现有目录。" : "当前仅展示历史版本快照，所有写操作已禁用。" }}</span><button type="button" class="pd-text-button" :disabled="productLoading || refreshing" @click="requestRefreshData({ notifySuccess: false, forceCatalog: true })">重试</button></div>
          <div v-if="selectedProductSource === 'custom' && customCatalogError" class="pd-api-state offline pd-catalog-error" role="alert"><span>{{ customCatalogError }}</span><button type="button" class="pd-text-button" :disabled="refreshing" @click="requestRefreshData({ notifySuccess: false, includeCatalog: false })">重试</button></div>
          <div v-if="selectedSummaryState.error" class="pd-api-state offline pd-catalog-error" role="alert"><span>{{ selectedSummaryState.error }}，目录仍可使用。</span><button type="button" class="pd-text-button" data-ai-action="version.catalog.retry-summary" :disabled="selectedSummaryState.loading" @click="loadSummaries(selectedProductSource, { force: true })">重试统计</button></div>
          <div class="pd-catalog-body">
            <VersionProductCatalogTree
              v-if="selectedProductSource === 'archive'"
              :tree="catalogTree"
              :selected-product-id="selectedProductId"
              @select-product="selectProduct"
            />
            <template v-else>
              <DevManagementLoadingState :active="customTreesLoading && !customCatalogTree.length" compact label="正在加载自定义产品树清单..." />
              <CustomVersionProductCatalogTree
                v-if="!customTreesLoading || customCatalogTree.length"
                :tree="customCatalogTree"
                :records="customProductTrees"
                :can-manage="canManageCustomCatalog"
                :active="active"
                :busy="Boolean(customCatalogMaintenanceRef?.isBusy?.())"
                @maintain="maintainCustomCatalog"
                :selected-product-id="selectedProductId"
                :tree-states="customTreeStates"
                @load-tree="loadCustomTree"
                @select-product="selectProduct"
              />

            </template>
          </div>
        </template>
      </section>

      <section class="pd-panel pd-version-panel" :aria-busy="!isBomTab && productDataLoading">
        <header class="pd-panel-head pd-version-head" :class="{ 'bg-slate-50': isBomTab }">
          <div :class="{ 'pd-material-title': true }">
            <h2 tabindex="-1" :title="selectedProduct?.name">{{ selectedProduct?.name || ("资料管理") }}</h2>
            <div v-if="selectedProduct" class="pd-material-tabs" role="tablist" aria-label="资料类型">
              <button
                v-for="tab in materialTabs" :id="`material-tab-${tab.id}`" :key="tab.id"
                type="button" role="tab" :aria-controls="materialTab === tab.id ? `material-panel-${tab.id}` : undefined"
                :aria-selected="materialTab === tab.id" :tabindex="materialTab === tab.id ? 0 : -1"
                :class="{ active: materialTab === tab.id }" @click="setMaterialTab(tab.id)" @keydown="handleMaterialTabKeydown"
              >{{ tab.label }}</button>
            </div>

          </div>
          <button v-if="selectedProduct && !isBomTab" type="button" class="pd-quiet-button" data-material-upload-records-trigger @click="uploadRecordsRef?.show()">上传记录<span v-if="uploadRecordsRef?.pendingCount">（{{ uploadRecordsRef.pendingCount }}）</span></button>
        </header>

        <div v-if="isBomTab" id="material-panel-bom" class="pd-material-area" :role="selectedProduct ? 'tabpanel' : undefined"
          :aria-labelledby="selectedProduct ? 'material-tab-bom' : undefined">
          <MaterialBomWorkspace v-if="selectedProduct && (!hiddenArchiveSelection || bomWorkspaceRef?.hasPendingChanges())" ref="bomWorkspaceRef"
            :active="active" :session-identity="workspaceSessionIdentity"
            :read-only="hiddenArchiveSelection || !liveSelectedProduct"
            :product-archive-id="selectedProductSource === 'archive' ? Number(selectedProductId) : null" @notify="notify" />
          <div v-else class="pd-version-empty" role="status">选择产品后查看 BOM</div>
        </div>
        <template v-else>
        <div v-if="productDataError" class="pd-api-state offline" role="alert"><span>{{ productDataError }}</span><button type="button" class="pd-text-button" data-ai-action="version.product.retry" :disabled="productDataLoading" @click="loadSelectedProduct({ force: true })">重试当前产品</button></div>
        <DevManagementLoadingState :active="Boolean(selectedProductId && !productDataLoaded && !productDataError)" label="正在加载当前产品版本..." />
        <div v-show="unifiedMaterialsSupported || materialTab === 'production'" :id="unifiedMaterialsSupported || materialTab === 'production' ? `material-panel-${materialTab}` : undefined" class="pd-material-area pd-material-production" :role="selectedProduct ? 'tabpanel' : undefined" :aria-labelledby="selectedProduct ? `material-tab-${materialTab}` : undefined">
          <template v-if="!selectedProductId || productDataLoaded">
          <div v-if="selectedProduct" class="pd-main-toolbar">
            <div class="pd-main-tabs" role="tablist" aria-label="产品主干与资料夹">
              <button v-for="(item, index) in materialNavigation" :id="`${item.collection ? 'material-collection' : 'main-branch'}-tab-${item.row.id}`" :key="`${item.collection ? 'collection' : 'main'}:${item.row.id}`"
                type="button" role="tab"
                :aria-selected="item.collection ? Number(item.row.id) === Number(selectedCollectionId) : !selectedCollectionId && Number(item.row.id) === Number(selectedMainBranchId)"
                :tabindex="(item.collection ? Number(item.row.id) === Number(selectedCollectionId) : !selectedCollectionId && Number(item.row.id) === Number(selectedMainBranchId)) ? 0 : -1"
                :class="{ active: item.collection ? Number(item.row.id) === Number(selectedCollectionId) : !selectedCollectionId && Number(item.row.id) === Number(selectedMainBranchId), inactive: item.row.definitionActive === false || item.row.access?.isActive === false || item.row.status === inactiveStatus }"
                :aria-controls="item.collection ? 'material-collection-panel' : undefined"
                :title="item.row.definitionId || item.row.isDefaultMain ? '统一管理的默认项' : item.row.name"
                @click="item.collection ? selectCollection(item.row) : selectMainBranch(item.row)"
                @contextmenu="item.collection && materialCollectionsRef?.openMenu($event, item.row)"
                @keydown="event => { if (item.collection && (event.key === 'ContextMenu' || (event.shiftKey && event.key === 'F10'))) materialCollectionsRef?.openMenu(event, item.row); else handleMainTabKeydown(event, index); }"
              ><Folder v-if="item.collection" :size="13" aria-hidden="true" /><Lock v-else-if="item.row.isDefaultMain" :size="13" aria-hidden="true" />{{ item.row.name }}<small v-if="item.row.definitionActive === false || item.row.access?.isActive === false || item.row.status === inactiveStatus">已停用</small></button>
              <span v-if="!mainBranches.length && !materialCollections.length">当前产品暂无{{ visibleIncludeInactive ? "" : "活动" }}主干</span>
            </div>
            <div class="pd-main-filter">
              <button v-if="canCreateProductMaterials" type="button" class="pd-primary-button" data-testid="create-main-branch" @click="openCreateMain"><GitBranch :size="15" />新建主干</button>
              <button v-if="canCreateProductMaterials" type="button" class="pd-primary-button" data-testid="create-material-collection"
                :disabled="!materialCollectionsRef?.writable || materialCollectionsRef?.busy || materialCollectionsRef?.loading"
                :title="materialCollectionsRef?.error || undefined" @click="materialCollectionsRef?.openCreate()"><FolderPlus :size="15" />新建资料夹</button>
              <label class="pd-inactive-toggle"><input v-model="includeInactive" type="checkbox" data-ai-action="version.filter.include-inactive" /><span>包含已停用</span></label>
            </div>
          </div>

          <div v-if="selectedProduct && materialCollectionsRef?.error" class="pd-api-state offline" role="status"><span>{{ materialCollectionsRef.error }}</span><button type="button" class="pd-text-button" :disabled="materialCollectionsRef.loading" @click="materialCollectionsRef.refresh()">重试资料夹</button></div>
          <DevelopmentMaterialsWorkspace v-if="selectedCollection" :key="`${selectedProductSource}:${selectedProductId}:${materialTab}:${selectedCollection.id}`"
            external-upload-records :session="session"
            id="material-collection-panel" ref="productionMaterialsRef" role="tabpanel" :aria-labelledby="`material-collection-tab-${selectedCollection.id}`"
            :product="selectedProduct" :product-source="selectedProductSource" :collection-id="selectedCollection.id" :workspace-name="selectedCollection.name" :material-area="unifiedMaterialsSupported ? materialTab : null"
            :session-identity="workspaceSessionIdentity" :can-view="selectedCollection.access?.read ?? canViewOrdinaryVersions" :read-only="productReadOnly || selectedCollection.definitionActive === false" :active="props.active"
            @notify="notify" @changed="materialCollectionsRef?.refresh()" @unavailable="collectionUnavailable" />
          <div v-else-if="selectedCollectionId" class="pd-version-empty" role="status"><Folder :size="30" /><span>{{ materialCollectionsRef?.loading ? '正在加载资料夹…' : '资料夹不可用，请刷新核对或选择主干' }}</span></div>
          <div v-else-if="!selectedProduct" class="pd-version-empty"><GitBranch :size="30" /><span>选择产品后显示版本树</span></div>
          <div v-else-if="!selectedMainBranch" class="pd-version-empty"><GitBranch :size="30" /><span>当前产品没有可查看的主干</span><button v-if="canCreateProductMaterials" type="button" class="pd-primary-button" @click="openCreateMain"><Plus :size="14" />新建主干</button></div>
          <div v-else class="pd-version-content">
            <VersionTreeCanvas
              ref="versionCanvasRef"
              :active="props.active"
              :product-id="`${selectedProductSource}:${selectedProductId}`"
              :product-name="selectedProduct.name"
              :main-branch="selectedMainBranch"
              :current-branch="activeCanvasBranch"
              :view-mode="canvasViewMode"
              :branches="treeBranches"
              :versions="treeVersions"
              :read-only="productReadOnly || !canManageVersions"
              :branch-deletion-enabled="true"
              :branch-deletion-busy="mainDeletionBusy"
              :attachment-locked-branch-ids="attachmentLockedBranchIds"
              :attachment-locked-version-ids="pendingVersionAttachmentIds"
              :workflow="versionWorkflow"
              :verification-busy="verificationBusy"
              :verification-suspended="Boolean(pendingVerificationRevoke)"
              :verification-error="verificationError"
              @verify-version="requestVerification"
              @detail-open="refreshVersion"
              @add-version="openNewVersion"
              @edit-version="editVersion"
              @delete-version="requestDeleteVersion"
              @create-branch="openCreateBranch"
              @enter-branch="enterBranchCanvas"
              @return-main="returnToMainCanvas"
              @rename-branch="openRenameBranch"
              @deactivate-branch="requestDeactivateBranch"
              @delete-branch="requestDeleteBranch"
              @reactivate-branch="reactivateBranch"
              @open-requirement="emit('open-requirement', $event)"
            />
          </div>
          </template>
          </div>
          <DevelopmentMaterialsWorkspace :session-identity="JSON.stringify([session?.userId, session?.actorUserId, session?.sessionId, session?.isProxying])"
            external-upload-records :session="session"
            v-if="!unifiedMaterialsSupported && materialTab === 'development'"

            id="material-panel-development"
            ref="developmentMaterialsRef"
            role="tabpanel"
            aria-labelledby="material-tab-development"
            :product="selectedProduct"
            :product-source="selectedProductSource"
            :can-view="canViewOrdinaryVersions"
            :read-only="productReadOnly"
            :active="props.active"
            @notify="notify"
          />
          <div v-if="!unifiedMaterialsSupported && materialTab === 'development'" class="pd-api-state" role="status">当前后端尚未支持开发资料的主干与资料夹，现有文件管理仍可使用。</div>
          <MaterialUploadRecords v-if="selectedProduct" ref="uploadRecordsRef" :scope="materialUploadScope" :session-identity="workspaceSessionIdentity" :active="props.active" :tasks="materialUploadTasks" @cancel="cancelMaterialUpload" @retry="retryMaterialUpload" @clear="clearMaterialUploads" />
        </template>
      </section>
    </div>

    <MaterialCollectionsController ref="materialCollectionsRef" :scope="materialCollectionScope" :active="props.active"
      :can-view="canViewMaterialCollections" :can-manage="canManageOrdinaryMains" :can-create="canCreateProductMaterials" :read-only="productReadOnly" :session-identity="workspaceSessionIdentity" :guard="requestLeave"
      @created="collectionCreated" @renamed="selectedCollectionId === $event.id && productionMaterialsRef?.refresh()" @deleted="collectionDeleted" @notify="notify" />
    <Teleport to="body">
      <UnsavedChangesDialog
        :open="Boolean(pendingVerificationRevoke)"
        appearance="dev-management"
        title="撤销版本核验"
        :message="`确认撤销${VERSION_VERIFICATION_LABELS[pendingVerificationRevoke?.kind] || '版本核验'}？`"
        cancel-text="取消" confirm-text="确认撤销"
        confirm-action="version.detail.verification.confirm-revoke"
        :busy="verificationBusy"
        :error-message="verificationError.message || ''"
        @cancel="pendingVerificationRevoke = null"
        @confirm="saveVerification()"
      />
      <DevManagementLayerTransition kind="dialog" @after-leave="handleVersionDialogAfterLeave">
        <div v-if="versionModalOpen && canManageVersions" class="pd-modal-layer pd-version-modal-layer">
        <section class="pd-modal pd-version-edit-modal" role="dialog" aria-modal="true" aria-label="版本编辑" data-dev-management-layer-panel>
          <header class="pd-modal-head"><div><h2>{{ editingVersion ? "编辑版本" : "新增版本" }}</h2><p>{{ selectedProductLabel }} · {{ editingVersionBranch?.name }}</p></div><button type="button" class="pd-icon-button" title="关闭" aria-label="关闭版本编辑" @click="requestCloseVersionModal"><X :size="18" /></button></header>
          <div class="pd-modal-body pd-version-modal-body">
            <section class="pd-version-form-card" aria-labelledby="version-scope-heading">
              <header class="pd-version-form-card-head"><h3 id="version-scope-heading">归属信息</h3></header>
              <div class="pd-form-grid">
                <label class="pd-form-field"><span>产品</span><input :value="selectedProduct?.name" type="text" disabled /></label>
                <label class="pd-form-field"><span>版本线</span><input :value="editingVersionBranch?.name" type="text" disabled /></label>
              </div>
            </section>

            <section class="pd-version-form-card" aria-labelledby="version-release-heading">
              <header class="pd-version-form-card-head"><h3 id="version-release-heading">发布信息</h3></header>
              <div class="pd-form-grid">
                <label class="pd-form-field"><span>版本号 <em>*</em></span><span class="pd-version-number-control">
                  <span class="pd-version-number-prefix" aria-hidden="true" data-ai-action="version.form.fixed-prefix">V</span>
                  <input
                    v-model="versionDraft.version"
                    aria-label="版本号内容，V 前缀固定"
                    placeholder="例如：1.2.0"
                    autocomplete="off"
                    data-ai-action="version.form.number"
                    type="text"
                  />
                </span></label>
                <div class="pd-form-field"><span>日期</span><ProductDatePicker v-model="versionDraft.date" :disabled="saving" aria-label="选择版本日期" control-height="36px" /></div>
                <label class="pd-form-field"><span>记录人</span><input v-model="versionDraft.author" type="text" /></label>
                <label class="pd-form-field pd-form-row"><span>客户信息</span><input v-model="versionDraft.customer" type="text" /></label>
              </div>
            </section>

            <section class="pd-version-form-card" aria-labelledby="version-content-heading">
              <header class="pd-version-form-card-head"><h3 id="version-content-heading">版本内容</h3></header>
              <div class="pd-form-grid">
                <label class="pd-form-field pd-form-row"><span>版本标题 <em>*</em></span><input v-model="versionDraft.title" type="text" placeholder="描述本次版本主题" /></label>
                <label class="pd-form-field pd-form-row"><span>变更内容</span><textarea v-model="versionDraft.content" rows="5" placeholder="记录功能、修复和交付说明" /></label>
              </div>
            </section>

              <section class="pd-version-form-card pd-version-attachment-editor" aria-labelledby="version-attachments-heading">
                <header class="pd-version-form-card-head"><h3 id="version-attachments-heading">版本附件</h3><span>{{ editingVersion ? `${editingVersion.attachments?.length || 0} 个已上传` : `${versionPendingFiles.length} 个待上传` }}</span></header>
                <div v-if="editingVersion?.attachments?.length" class="pd-version-attachment-list"><div v-for="attachment in editingVersion.attachments" :key="attachment.id" class="pd-version-attachment-row"><ProductAttachmentLink :attachment="attachment" show-size show-uploader /><button type="button" :aria-label="`解除附件关联：${attachment.name}`" :disabled="versionAttachmentMutationBusy || versionAttachmentBusy(editingVersion)" @click="unlinkVersionAttachment(editingVersion, attachment)"><X :size="14" /></button></div></div>
                <div v-if="!editingVersion && versionPendingFiles.length" class="pd-version-attachment-list"><div v-for="file in versionPendingFiles" :key="fileKey(file)" class="pd-version-attachment-row"><ProductAttachmentLink :attachment="{ file, name: file.name, contentType: file.type, size: file.size }" show-size /><button type="button" :aria-label="`移除待上传附件：${file.name}`" @click="versionPendingFiles = versionPendingFiles.filter((item) => fileKey(item) !== fileKey(file))"><X :size="14" /></button></div></div>
                <ProductAttachmentPicker id="version-edit-attachments" accept="image/*,video/*,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.zip" multiple dropzone :disabled="versionAttachmentMutationBusy || Boolean(editingVersion && versionAttachmentBusy(editingVersion))" @change="selectVersionAttachments" />
              </section>
              <section class="pd-version-form-card pd-version-relations" aria-labelledby="version-relations-heading">
                <header class="pd-version-form-card-head"><h3 id="version-relations-heading">关联硬件需求</h3></header>
                <DevManagementLoadingState :active="requirementsLoading" compact label="正在加载可关联硬件需求..." />
                <div v-if="requirementsError" class="pd-api-state offline" role="alert"><span>{{ requirementsError }}</span><button type="button" class="pd-text-button" data-ai-action="version.requirements.retry" @click="loadRequirementCandidates({ force: true })">重试</button></div>
                <div class="pd-relation-list"><label v-for="requirement in availableRequirements" :key="requirement.id"><input v-model="versionDraft.requirementIds" type="checkbox" :disabled="requirementsLoading || Boolean(requirementsError) || saving" :value="requirement.id" :aria-label="`选择关联硬件需求：${requirement.title || requirement.requirementNo}`" /><span>{{ requirement.requirementNo }} · {{ requirement.title }}<em v-if="requirement.historical">历史关联，可取消</em><em v-else-if="versionDraft.requirementIds.some((id) => Number(id) === Number(requirement.id))">已关联</em></span></label><label v-for="requirement in (editingVersion?.requirements || []).filter((item) => item.kind === 'software')" :key="`software:${requirement.id}`"><input v-model="versionDraft.softwareDefectIds" type="checkbox" :disabled="saving" :value="requirement.id" :aria-label="`保留关联软件需求：${requirement.title || requirement.requirementNo}`" /><span>{{ requirement.requirementNo }} · {{ requirement.title }}<em>软件需求，保留原有关联</em></span></label><small v-if="!requirementsLoading && !requirementsError && !availableRequirements.length">当前产品范围内暂无可关联硬件需求</small></div>
              </section>

          </div>
          <footer class="pd-modal-foot"><button type="button" class="pd-quiet-button" @click="requestCloseVersionModal">取消</button><button type="button" class="pd-primary-button" :disabled="saving || versionAttachmentMutationBusy || !versionDraftValid" @click="saveVersion"><Check :size="15" />保存版本</button></footer>
        </section>
        </div>
      </DevManagementLayerTransition>

      <DevManagementLayerTransition kind="dialog" @after-leave="handleBranchDialogAfterLeave">
        <div v-if="branchCreateOpen && canCreateBranch" class="pd-modal-layer">
        <section class="pd-modal pd-small-modal" role="dialog" aria-modal="true" :aria-label="branchCreateMode === mainType ? '创建产品主干' : '创建版本分支'" data-dev-management-layer-panel>
          <header class="pd-modal-head"><div><h2>{{ branchCreateMode === mainType ? "创建主干" : "创建分支" }}</h2><p>{{ selectedProduct?.name }}</p></div><button type="button" class="pd-icon-button" title="关闭" aria-label="关闭版本线创建" @click="requestCloseBranchCreate"><X :size="18" /></button></header>
          <div class="pd-modal-body">
            <div v-if="branchSourceVersion" class="pd-source-summary"><span>来源版本</span><strong>{{ branchSourceVersion.version }}</strong><time>{{ branchSourceVersion.date || "日期待定" }}</time></div>
            <fieldset v-if="branchCreateMode !== mainType" class="pd-branch-type"><legend>分支类型</legend><button type="button" :aria-pressed="branchCreateMode === iteratingType" :class="{ active: branchCreateMode === iteratingType }" @click="branchCreateMode = iteratingType"><GitFork :size="14" />分支</button><button type="button" :aria-pressed="branchCreateMode === frozenType" :class="{ active: branchCreateMode === frozenType }" @click="branchCreateMode = frozenType"><UserRound :size="14" />客户定制</button></fieldset>
            <label class="pd-form-field pd-form-row"><span>{{ branchCreateMode === mainType ? "主干名称" : "分支名称" }} <em>*</em></span><input v-model="branchNameDraft" type="text" placeholder="输入可识别的版本线名称" /></label>
          </div>
          <footer class="pd-modal-foot"><button type="button" class="pd-quiet-button" @click="requestCloseBranchCreate">取消</button><button type="button" class="pd-primary-button" :disabled="saving || !branchDraftValid" @click="saveBranch"><GitBranch v-if="branchCreateMode === mainType" :size="15" /><UserRound v-else-if="branchCreateMode === frozenType" :size="15" /><GitFork v-else :size="15" />确认创建</button></footer>
        </section>
        </div>
      </DevManagementLayerTransition>

      <DevManagementLayerTransition kind="dialog" @after-leave="handleBranchDialogAfterLeave">
        <div v-if="branchRenameOpen && branchCanWrite(editingBranch)" class="pd-modal-layer">
        <section class="pd-modal pd-small-modal" role="dialog" aria-modal="true" aria-label="重命名版本线" data-dev-management-layer-panel><header class="pd-modal-head"><div><h2>重命名版本线</h2><p>{{ editingBranch?.name }}</p></div><button type="button" class="pd-icon-button" title="关闭" aria-label="关闭重命名" @click="requestCloseBranchRename"><X :size="18" /></button></header><div class="pd-modal-body"><label class="pd-form-field"><span>名称</span><input v-model="branchNameDraft" type="text" /></label></div><footer class="pd-modal-foot"><button type="button" class="pd-quiet-button" @click="requestCloseBranchRename">取消</button><button type="button" class="pd-primary-button" :disabled="saving || !branchDraftValid" @click="saveBranchName"><Check :size="15" />保存</button></footer></section>
        </div>
      </DevManagementLayerTransition>
    </Teleport>

    <CustomProductCatalogMaintenance v-if="canMaintainCustomCatalog" ref="customCatalogMaintenanceRef"
      :active="active" :can-manage="canMaintainCustomCatalog" :identity="customCatalogIdentity" :trees="customProductTrees"
      @detail="acceptCustomCatalogDetail" @summary="acceptCustomCatalogSummary" @refreshed="acceptCustomCatalogList" @changed="customCatalogChanged" @notify="notify" />

    <UnsavedChangesDialog :open="canManageVersions && versionEditConfirmOpen" :title="editingVersion ? '保存版本修改？' : '创建版本？'" :message="editingVersion ? '当前版本有未保存的修改。保存后关闭，或不保存并关闭。' : '新增版本表单中有未提交的内容。可以创建版本、放弃草稿或继续填写。'" :cancel-text="editingVersion ? '继续编辑' : '继续填写'" :discard-text="editingVersion ? '不保存' : '放弃创建'" :confirm-text="editingVersion ? '保存' : '创建版本'" confirm-tone="primary" :confirm-disabled="!versionDraftValid" :busy="saving || versionAttachmentMutationBusy" :z-index="2300" @cancel="continueVersionEditing" @discard="closeVersionModal" @confirm="saveVersionFromExit" />
    <UnsavedChangesDialog :open="branchExitConfirmOpen" :title="branchExitMode === 'create' ? '创建版本线？' : '保存版本线名称？'" :message="branchExitMode === 'create' ? '版本线表单中有未提交的内容。可以创建版本线、放弃草稿或继续填写。' : '版本线名称有未保存的修改。保存后关闭，或不保存并关闭。'" :cancel-text="branchExitMode === 'create' ? '继续填写' : '继续编辑'" :discard-text="branchExitMode === 'create' ? '放弃创建' : '不保存'" :confirm-text="branchExitMode === 'create' ? '创建版本线' : '保存'" confirm-tone="primary" :confirm-disabled="!branchDraftValid" :busy="saving" :z-index="2300" @cancel="continueBranchEditing" @discard="discardBranchDraft" @confirm="saveBranchFromExit" />
    <UnsavedChangesDialog :open="Boolean(pendingAction) && (pendingAction.type === 'version' ? versionCanWrite(pendingAction.item) : branchCanWrite(pendingAction.item))" :title="actionDialogTitle" :message="actionDialogMessage" :error-message="pendingActionError" :busy="saving" :confirm-disabled="isBranchDeletion(pendingAction) && branchAttachmentBusy(pendingAction.item)" cancel-text="暂不操作" :confirm-text="pendingAction?.type === 'deactivate' ? '确认停用' : '确认删除'" confirm-tone="danger" :z-index="2300" @cancel="pendingAction = null" @confirm="confirmPendingAction" @after-leave="handleActionDialogAfterLeave" />
  </div>
</template>

<style scoped>
.pd-versions-board { display: flex; width: 100%; height: 100%; min-width: 0; min-height: 0; flex-direction: column; overflow: hidden; padding: 16px 18px 18px; color: #1f2937; }
.pd-panel-head, .pd-modal-head, .pd-modal-foot, .pd-catalog-source, .pd-version-form-card-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.pd-panel-head h2, .pd-modal-head h2 { margin: 0; letter-spacing: 0; }.pd-panel-head p, .pd-modal-head p { margin: 3px 0 0; color: #718096; font-size: 11px; }
.pd-material-title { display:flex; flex:1 1 auto; align-items:center; gap:12px; }.pd-material-title h2 { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.pd-material-title-actions { display:flex; align-items:center; gap:10px; flex:0 0 auto; }.pd-material-tabs { display:inline-flex; flex:0 0 auto; gap:2px; border:1px solid #d6dde6; border-radius:6px; background:#f8fafc; padding:2px; white-space:nowrap; }.pd-material-tabs button { min-height:30px; border:0; border-radius:4px; background:transparent; padding:0 12px; color:#64748b; cursor:pointer; font-size:11px; font-weight:700; }.pd-material-tabs button.active { background:#fff; color:#1d4ed8; box-shadow:0 1px 3px rgb(15 23 42 / 12%); }.pd-material-tabs button:focus-visible { outline:2px solid #2563eb; outline-offset:1px; }
.pd-version-layout { display: grid; width: 100%; min-height: 0; flex: 1 1 auto; grid-template-columns: minmax(320px, 360px) minmax(0, 1fr); gap: 14px; }.pd-panel { min-width: 0; min-height: 0; border: 1px solid #dce3ea; border-radius: 8px; background: #fff; box-shadow: 0 10px 28px rgb(35 45 63 / 8%); }.pd-catalog-panel, .pd-version-panel { display: flex; flex-direction: column; overflow: hidden; }.pd-panel-head { min-height: 62px; flex: 0 0 auto; border-bottom: 1px solid #dce3ea; padding: 14px 14px 10px; }.pd-panel-head > div { min-width: 0; }.pd-panel-head h2 { color: #26364a; font-size: 14px; }.pd-panel-head p { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.pd-catalog-head h2 { color: var(--pd-page-title-color); font-family: var(--pd-title-font-family); font-size: var(--pd-page-title-size); font-weight: var(--pd-page-title-weight); line-height: var(--pd-page-title-line-height); }.pd-catalog-head p { color: #687386; font-size: 12px; }.pd-panel-count { color: #718096; font-size: 10px; white-space: nowrap; }
.pd-catalog-source { min-height: 42px; border-bottom: 1px solid #edf1f5; padding: 4px 10px 4px 12px; color: #64748b; font-size: 10px; }.pd-catalog-actions { display: flex; min-width: 0; align-items: center; gap: 6px; }.pd-inactive-toggle { display: inline-flex; min-height: 32px; align-items: center; gap: 6px; color: #526176; font-size: 11px; cursor: pointer; white-space: nowrap; }.pd-inactive-toggle input { width: 15px; height: 15px; margin: 0; }.pd-catalog-body { min-height: 0; flex: 1; overflow: auto; padding: 8px; }.pd-catalog-error { margin: 8px; }.pd-version-panel { position: relative; }.pd-version-head { min-height: 68px; }.pd-version-content { min-height: 0; flex: 1; overflow: hidden; }.pd-version-empty { display: flex; min-height: 0; flex: 1; align-items: center; justify-content: center; flex-direction: column; gap: 10px; color: #8390a0; font-size: 12px; }
.pd-product-source-tabs { display: inline-flex; align-items: center; gap: 2px; border: 1px solid #d6dde6; border-radius: 5px; background: #f6f7f9; padding: 2px; }
.pd-product-source-tabs button { min-height: 27px; border: 0; border-radius: 3px; background: transparent; padding: 0 8px; color: #657286; font-size: 10px; font-weight: 700; cursor: pointer; }
.pd-product-source-tabs button.active { background: #fff; color: #002fa7; box-shadow: 0 1px 2px rgb(15 23 42 / 10%); }
.pd-product-source-tabs button:focus-visible { outline: 2px solid #002fa7; outline-offset: 1px; }
.pd-custom-version-empty { padding: 44px 16px; color: #94a3b8; font-size: 12px; text-align: center; }
.pd-material-production > .materials-workspace { flex: 1 1 auto; min-height: 0; }
.pd-main-toolbar { display: flex; min-width: 0; min-height: 46px; flex: 0 0 auto; align-items: stretch; border-bottom: 1px solid #e5eaf0; }.pd-main-tabs { display: flex; min-width: 0; flex: 1 1 auto; align-items: center; gap: 6px; overflow-x: auto; padding: 6px 10px; }.pd-main-tabs > button { display: inline-flex; min-height: 32px; flex: 0 0 auto; align-items: center; gap: 5px; border: 1px solid #d8e0e9; border-radius: 5px; background: #fff; padding: 0 10px; color: #59697c; cursor: pointer; font-size: 11px; }.pd-main-tabs > button.active { border-color: #7da5eb; background: #edf4ff; color: #174ed9; }.pd-main-tabs > button.inactive { opacity: .62; }.pd-main-tabs small { font-size: 9px; }.pd-main-tabs > span { color: #94a3b8; font-size: 11px; white-space: nowrap; }.pd-main-filter { display: flex; flex: 0 0 auto; align-items: center; gap: 10px; border-left: 1px solid #edf1f5; background: #fff; padding: 6px 10px; }
.pd-primary-button, .pd-quiet-button, .pd-text-button, .pd-icon-button { cursor: pointer; }.pd-primary-button { display: inline-flex; min-height: 34px; align-items: center; justify-content: center; gap: 6px; border: 1px solid #246bdb; border-radius: 5px; background: #246bdb; padding: 0 11px; color: #fff; font-size: 11px; font-weight: 700; }.pd-quiet-button { min-height: 34px; border: 1px solid #d3dce6; border-radius: 5px; background: #fff; padding: 0 12px; color: #526176; }.pd-text-button { border: 0; background: transparent; color: #245da6; text-decoration: underline; }.pd-icon-button { display: inline-flex; width: 32px; height: 32px; align-items: center; justify-content: center; border: 1px solid #d8e0e9; border-radius: 5px; background: #fff; color: #59697c; }.pd-primary-button:disabled, .pd-icon-button:disabled { cursor: not-allowed; opacity: .5; }
.pd-api-state { display: flex; align-items: center; justify-content: space-between; gap: 10px; border: 1px solid #efd1a7; background: #fff9ee; padding: 8px 10px; color: #8a5a17; font-size: 11px; }
.pd-modal-layer { position: fixed; inset: 0; z-index: 100; display: flex; align-items: center; justify-content: center; background: rgb(15 23 42 / 36%); padding: 18px; }.pd-modal { display: flex; width: min(780px, calc(var(--platform-layout-width, 100vw) - 32px)); max-height: calc(100dvh - 36px); min-height: 0; flex-direction: column; overflow: hidden; border-radius: 7px; background: #fff; box-shadow: 0 22px 60px rgb(15 23 42 / 22%); }.pd-small-modal { width: min(470px, calc(var(--platform-layout-width, 100vw) - 32px)); }.pd-modal-head { min-height: 68px; flex: 0 0 auto; border-bottom: 1px solid #e2e8f0; padding: 13px 18px; }.pd-modal-head h2 { font-size: 16px; }.pd-modal-body { display: grid; min-height: 0; gap: 14px; overflow: auto; padding: 16px 18px; }.pd-version-modal-body { background: #f7f7f8; }.pd-modal-foot { min-height: 58px; flex: 0 0 auto; justify-content: flex-end; border-top: 1px solid #e2e8f0; padding: 10px 18px; }
.pd-version-form-card { display: grid; min-width: 0; gap: 13px; border: 1px solid #dbe5ef; border-radius: 7px; background: #fff; padding: 14px; }.pd-version-form-card-head { min-width: 0; min-height: 24px; border-bottom: 1px solid #edf1f5; padding-bottom: 8px; }.pd-version-form-card-head h3 { margin: 0; color: #334155; font-size: 13px; font-weight: 800; line-height: 20px; letter-spacing: 0; }.pd-version-form-card-head span { color: #718096; font-size: 10px; }
.pd-form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }.pd-form-field { display: grid; min-width: 0; gap: 6px; color: #526176; font-size: 11px; }.pd-form-field > span em { color: #c23c3c; font-style: normal; }.pd-form-field input, .pd-form-field textarea { width: 100%; min-width: 0; border: 1px solid #ccd6e1; border-radius: 5px; background: #fff; padding: 8px 10px; color: #26364a; font: inherit; }.pd-form-field input { height: 36px; }.pd-form-field input:disabled { background: #f1f4f7; color: #718096; cursor: not-allowed; }.pd-form-field textarea { resize: vertical; line-height: 1.5; }.pd-form-row { grid-column: 1 / -1; }
.pd-version-number-control { display: flex; min-width: 0; height: 36px; align-items: stretch; overflow: hidden; border: 1px solid #ccd6e1; border-radius: 5px; background: #fff; }.pd-version-number-control:focus-within { border-color: #246bfe; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }.pd-version-number-prefix { display: inline-flex; min-width: 38px; flex: 0 0 auto; align-items: center; justify-content: center; border-right: 1px solid #dbe3eb; background: #f1f5f9; color: #526176; font-size: 12px; font-weight: 750; }.pd-form-field .pd-version-number-control input { height: 34px; min-width: 0; border: 0; border-radius: 0; background: transparent; padding: 7px 10px; outline: 0; box-shadow: none; }.pd-form-field .pd-version-number-control input:focus { border: 0; outline: 0; box-shadow: none; }
.pd-relation-list { display: grid; max-height: 150px; gap: 4px; overflow: auto; border: 1px solid #e0e6ed; border-radius: 5px; padding: 6px; }.pd-relation-list label { display: flex; min-height: 32px; align-items: center; gap: 7px; padding: 4px 6px; color: #475569; font-size: 11px; }.pd-relation-list label > span { display: flex; min-width: 0; flex-wrap: wrap; align-items: center; gap: 4px; }.pd-relation-list label em { border: 1px solid #d7e0ea; border-radius: 4px; background: #f8fafc; padding: 1px 5px; color: #64748b; font-size: 9px; font-style: normal; font-weight: 700; }.pd-relation-list small { padding: 10px; color: #94a3b8; text-align: center; }
.pd-version-attachment-list { display: grid; max-height: 190px; gap: 6px; overflow: auto; padding-right: 2px; }.pd-version-attachment-row { display: flex; min-width: 0; align-items: center; justify-content: space-between; gap: 8px; border: 1px solid #e0e6ed; border-radius: 5px; padding: 6px 8px; }.pd-version-attachment-row > button { display: inline-flex; width: 28px; height: 28px; flex: 0 0 28px; align-items: center; justify-content: center; border: 1px solid #e2e8f0; border-radius: 4px; background: #fff; color: #a63232; cursor: pointer; }.pd-source-summary { display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 8px; border: 1px solid #dce4ed; border-radius: 6px; background: #f7f9fc; padding: 10px; font-size: 11px; }.pd-source-summary span, .pd-source-summary time { color: #718096; }.pd-branch-type { display: flex; gap: 6px; border: 0; margin: 0; padding: 0; }.pd-branch-type legend { width: 100%; margin-bottom: 6px; color: #526176; font-size: 11px; }.pd-branch-type button { display: inline-flex; min-height: 36px; flex: 1; align-items: center; justify-content: center; gap: 6px; border: 1px solid #d3dce6; border-radius: 5px; background: #fff; color: #526176; cursor: pointer; }.pd-branch-type button.active { border-color: #7da5eb; background: #edf4ff; color: #174ed9; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; }
</style>

<style scoped>
.pd-material-area { display:flex; flex:1; min-height:0; min-width:0; flex-direction:column; }
</style>
