<script setup>
import RequirementProjectLink from "./RequirementProjectLink.vue";
import RequirementCreateFields from "./RequirementCreateFields.vue";
import { requirementCreateErrors } from "./requirement-create.js";
import { resolveArchiveRequirementProducts } from "./archive-product-ownership.js";

import { loginSessionIdentityKey, sanitizeRichHtml } from "@platform-ui";
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  ArrowRight,
  ArrowRightLeft,
  Check,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  Clock3,
  ListChecks,
  Lock,
  MessageSquareReply,
  Pencil,
  Plus,
  Search,
  Trash2,
  X,
} from "@lucide/vue";

import {
  bulkUpdateRequirements,
  changeRequirementProduct,
  convertRequirement,
  createRequirement,
  deleteRequirement,
  directProcessRequirement,
  getRequirement,
  getCustomProductTree,
  listRequirements,
  listSoftwareDefects,
  listCustomProductTrees,
  listProjects,
  reviewMallRequirement,
  transitionRequirement,
  toErrorMessage,
  updateRequirement,
  updateRequirementMonth,
  updateRequirementPriority,
  updateRequirementType,
  updateOwnRequirement,
  unlinkAttachment as unlinkAttachmentApi,
  unlinkProjectRequirement,
} from "@/api/dev-management";
import { APP_CAPABILITIES, hasAppCapability } from "@/access";
import DevManagementDetailDrawer from "@/components/DevManagementDetailDrawer.vue";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import {
  acceptedAttachmentFiles,
  clipboardAttachmentFiles,
  isTextEditingTarget,
} from "@/components/product-development/attachment-upload";
import { appendAttachment } from "@/components/product-development/attachment-upload-queue";
import ProductAttachmentLink from "@/components/product-development/ProductAttachmentLink.vue";
import ProductAttachmentPicker from "@/components/product-development/ProductAttachmentPicker.vue";
import RequirementRichTextContent from "@/components/product-development/RequirementRichTextContent.vue";
import RequirementRichTextEditor from "@/components/product-development/RequirementRichTextEditor.vue";
import { sanitizeRequirementRichText } from "@/components/product-development/requirement-rich-text.js";
import { useAttachmentUploadQueue } from "@/components/product-development/useAttachmentUploadQueue";
import ProductCatalogCardSummary from "@/components/product-development/ProductCatalogCardSummary.vue";
import ProjectCreateDialog from "@/components/product-development/ProjectCreateDialog.vue";
import ProjectConversionCandidateCard from "@/components/product-development/ProjectConversionCandidateCard.vue";
import { productTransferSelection, requiresProductTransferStageReset, withRequirementProductScope } from "./requirement-product-transfer.js";
import { publishRequirementProductChange, requirementDataRevision, subscribeRequirementProductChange } from "@/data/requirement-change-events.js";
import { projectProductSearchValues } from "./project-products.js";
import { customProductNodeOptionLabel } from "@/components/product-development/custom-product-level";
import {
  CUSTOM_PRODUCT_TREE_TYPE_HARDWARE,
  customProductTreeMatchesType,
} from "@/data/custom-product-tree-type";
import { provide } from "vue";
import { useProductCommentCounts } from "./useProductCommentCounts.js";
import {
  REQUIREMENT_FILTER_COMMENTS,
  commentFilterRows,
  countRequirementFilters,
  maxRequirementResultCount,
} from "./requirement-filter-counts.js";
import { requirementMatches as archiveRequirementSearch } from "./requirement-mind-map-layout.js";
import { requirementSearchValues as customRequirementSearchValues } from "./custom-product-tree.js";
import FilterCountBadge from "./FilterCountBadge.vue";
import { optionsWithCounts } from "./filter-counts.js";
import ProductFilterSelect from "@/components/product-development/ProductFilterSelect.vue";
import { matchesRequirementDimensions, useRequirementDimensionFilters } from "./requirement-dimension-filters.js";
import RequirementTreeSettings from "./RequirementTreeSettings.vue";
import { useRequirementTreeSettings } from "./useRequirementTreeDisplay.js";
import RequirementProductDirectoryFilter from "@/components/product-development/RequirementProductDirectoryFilter.vue";
import RequirementProductOwnershipPicker from "@/components/product-development/RequirementProductOwnershipPicker.vue";
import RequirementProductCardPicker from "@/components/product-development/RequirementProductCardPicker.vue";
import RequirementDirectProcessDialog from "@/components/product-development/RequirementDirectProcessDialog.vue";
import RequirementMonthLayout from "@/components/product-development/RequirementMonthLayout.vue";
import RequirementMindMapCanvas from "@/components/product-development/RequirementMindMapCanvas.vue";
import {
  REQUIREMENT_MIND_MAP_CONTENT_OPTIONS,
  matchesRequirementMindMapContent,
  normalizeRequirementMindMapContent,
  readRequirementMindMapContent,
} from "./requirement-mind-map-content";
import { displayedHardwareRequirementCount } from "./requirement-mind-map-display.js";
import RequirementMindMapLoadingPlaceholder from "@/components/product-development/RequirementMindMapLoadingPlaceholder.vue";
import {
  buildRequirementBatchConfirmation,
  pruneRequirementBatchSelection,
  requirementBatchSelectionAfterSuccess,
  requirementBatchSuccessMessage,
  requirementBatchTargetsAfterSuccess,
  toggleRequirementBatchSelection,
} from "@/components/product-development/requirement-bulk-update";
import {
  canDragRequirementForView,
  canDropRequirementInLane,
  groupRequirementsByStage,
  groupRequirementsByType,
  horizontalEdgeScrollDelta,
  orderRequirementStageLanes,
  REQUIREMENT_FINE_POINTER_QUERY,
  REQUIREMENT_OTHER_TYPE_LANE,
  requirementLaneMutation,
} from "@/components/product-development/requirement-lane-drag";
import { useRequirementLaneGrouping } from "./useRequirementLaneGrouping.js";
import {
  missingRequirementPlanningFields,
  missingRequirementPlanningFieldsFromError,
  pendingRequirementFieldsMessage,
  REQUIREMENT_PENDING_FIELDS_ERROR_CODE,
} from "@/components/product-development/requirement-pending-transition";
import {
  requirementCardDescription,
  requirementCardProduct,
} from "@/components/product-development/requirement-card-content";
import {
  buildRequirementDevelopmentPeriodOptions as buildDevelopmentPeriodOptions,
  buildRequirementMonthGroups,
  currentDevelopmentPeriod,
  formatDevelopmentPeriod,
  isSelectableRequirementDevelopmentPeriod as isSelectableDevelopmentPeriod,
  isUnplannedDevelopmentPeriod,
  UNPLANNED_DEVELOPMENT_PERIOD,
} from "@/components/product-development/requirement-development-period";
import { requirementStageToneClass } from "@/components/product-development/requirement-stage";
import CustomProductTreesWorkspace from "@/components/product-development/CustomProductTreesWorkspace.vue";
import {
  buildRequirementDirectorySearch,
  parseRequirementDirectoryNavigation,
  REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE,
  REQUIREMENT_MIND_MAP_CUSTOM_SOURCE,
} from "@/components/product-development/requirement-mind-map-navigation";
import { collectRequirementMindMapItems, filterRequirementMindMapTree, separateRequirementMindMapProposals } from "@/components/product-development/requirement-mind-map-layout";
import {
  buildRequirementProductPreview,
  requirementProductPreviewStatus,
} from "@/components/product-development/requirement-product-preview";
import { resolveRequirementCreatorDisplay } from "@/components/product-development/requirement-creator-display";
import {
  buildRequirementProductTree,
  filterRequirementMindMapCatalog,
} from "@/components/product-development/requirement-product-tree";
import { isSoftwareArchiveScope } from "./archive-requirement-classification.js";
import { buildCustomRequirementSourceTree } from "@/components/product-development/custom-product-tree";
import { groupSelfMadeRequirements, SELF_MADE_DOMAIN } from "@/components/product-development/requirement-self-made-lanes";
import {
  buildProductDirectoryPickerItems,
  createProductDirectoryScope,
  normalizeArchiveDirectoryScope,
  normalizeCustomDirectoryNodeId,
  productDirectoryScopeKey,
  requirementMatchesProductDirectory,
  restrictArchiveRequirementTree,
} from "@/components/product-development/requirement-product-directory-filter";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { useDevManagementDirectories } from "@/data/useDevManagementDirectories";
import { useSharedProductCatalog } from "@/data/useSharedProductCatalog";
import {
  buildProductCategoryAOptions,
  buildProductCategoryBOptions,
  buildProductDomainOptions,
  nextProductScope,
  productCategoryAPathValue,
  productCategoryBPathValue,
} from "@/data/product-catalog-selection";
import { useDevManagementNotifications } from "@/data/useDevManagementNotifications";
import { useDevManagementReferenceData } from "@/data/useDevManagementReferenceData";
import { dialogDraftSnapshot } from "@/data/dialog-draft-state";
import {
  requirementMindMapArchiveScopeAncestorIds,
  requirementMindMapBranchKey,
} from "@/data/requirement-mind-map-expansion";
import { useRequirementPagePolling } from "@/data/useRequirementPagePolling";

const props = defineProps({
  active: { type: Boolean, default: true },
  detailOnly: { type: Boolean, default: false },
  detailRequirementId: { type: [String, Number], default: "" },
  sharedState: { type: Object, default: null },
  sharedNotify: { type: Function, default: null },
  session: { type: Object, default: null },
  createdCustomTree: { type: Object, default: null },
});
const emit = defineEmits(["close-detail", "project-saved", "product-changed", "open-project"]);
const SoftwareArchiveDetail = defineAsyncComponent(() => import("./SoftwareDefectsBoard.vue"));
const softwareDetailId = ref("");
const softwareDetailRef = ref(null);
const softwareDetailState = ref({ softwareDefects: [], projects: [] });
let softwareDetailTrigger = null;
async function closeSoftwareArchiveDetail() {
  softwareDetailId.value = "";
  await Promise.allSettled([refreshReadOnlySoftwareRequirements(), refreshRequirementsOnly()]);
  await nextTick();
  if (props.active && softwareDetailTrigger?.isConnected) softwareDetailTrigger.focus({ preventScroll: true });
  softwareDetailTrigger = null;
}

function handleProductChanged(event) {
  publishRequirementProductChange(event);
  if (event.converted) {
    closeDetail({ restoreFocus: false, emitClose: false });
    emit("product-changed", event);
  } else {
    replaceRequirementInState(event.id, event.item);
    notify("产品归属已更新");
  }
}
onBeforeUnmount(subscribeRequirementProductChange((event) => {
  if (event.catalogTreeChanged) {
    const treeId = Number(event.catalogTreeChanged);
    customTreeReadRevision += 1;
    customTreeNavigationRequestId += 1;
    customTreeResolutionRequestId += 1;
    customTreeDetailRequests.clear();
    customTreeDetailCache.delete(treeId);
    customTreeDetailLoadingIds.delete(treeId);
    void loadCustomTreeNavigation({ reconcile: false });
    if (props.active && !customTreeWorkspace.value?.hasPendingChanges?.()) void customTreeWorkspace.value?.reload?.();
    if (props.active) void refreshRequirementsOnly();
    return;
  }

  if (event.projectRequirementsChanged) {
    if (event.kind === 'hardware' && event.item) {
      requirements.value = [event.item, ...requirements.value.filter((item) => String(item.id) !== String(event.item.id))];
    }
    if (!detailOnly) {
      void refreshRequirementsOnly();
      if (shouldLoadReadOnlySoftwareRequirements.value) void refreshReadOnlySoftwareRequirements();
    }
    return;
  }
  if (event.classificationChanged) {
    if (props.active && !detailOnly) void Promise.allSettled([refreshRequirementsOnly(), refreshReadOnlySoftwareRequirements()]);
    return;
  }
  if (event.catalogProduct) {
    if (props.active) void refreshRequirementsOnly();
    return;
  }
  if (event.sourceKind === "hardware" && event.converted) {
    requirements.value = requirements.value.filter((item) => String(item.id) !== String(event.sourceId));
    reviewedRequirementOverrides.delete(String(event.sourceId));
    if (!saving.value && String(selectedRequirement.value?.id) === String(event.sourceId)) closeDetail({ restoreFocus: false });
  }
  if (event.kind === "hardware") {
    requirements.value = [event.item, ...requirements.value.filter((item) => String(item.id) !== String(event.id))];
  }
  if (props.active && !detailOnly && shouldLoadReadOnlySoftwareRequirements.value) void refreshReadOnlySoftwareRequirements();
}));
const commentDraftIdentity = computed(() => props.session ? loginSessionIdentityKey(props.session) : "");

const { notify: localNotify } = useDevManagementNotifications();
const attachmentUploadQueue = useAttachmentUploadQueue();
const state = props.sharedState?.value
  ? props.sharedState
  : ref(props.sharedState || { requirements: [], projects: [] });
const notify = props.sharedNotify || localNotify;
const { defaults, loadMetadata, options, workflows } = useDevManagementReferenceData();
const priorityOptions = options.priorityOptions;
const requirementStageOptions = options.requirementStageOptions;
const visibleRequirementStageOptions = computed(() => requirementStageOptions.filter(
  (stage) => stage !== (requirementWorkflow.rejectedStage || "已驳回"),
));
const requirementViews = options.requirementViews;
const requirementTypeOptions = options.requirementTypeOptions;
const requirementWorkflow = workflows.requirement;
const approvedSelfMadeStages = computed(() => requirementStageOptions.slice(1).filter((stage) => (
  stage !== (requirementWorkflow.rejectedStage || "已驳回")
)));
const currentRequirementPeriod = ref(currentDevelopmentPeriod());
const {
  employeeById,
  employeeOptionsFor,
  employeeSelectValue,
  employeeSelection,
  loadEmployees} = useDevManagementDirectories();
const requirementCatalog = useSharedProductCatalog();
const {
  allItems: catalogProducts,
  items: catalogActiveProducts,
  allTaxonomy: productTaxonomy,
  error: productError,
  loaded: productInitialLoaded,
  loading: productLoading,
  meta: productCatalogMeta,
  refreshError: productRefreshError,
  refreshing: productRefreshing} = requirementCatalog;
const detailOnly = Boolean(props.detailOnly);
const loading = ref(true);
const initialLoadComplete = ref(detailOnly);
const initialLoading = computed(() => !detailOnly && !initialLoadComplete.value);
const refreshing = ref(false);
const requirementRefreshError = ref("");
const offlineMode = ref(false);
const saving = ref(false);
const requirementBatchMode = ref(false);
const requirementBatchSaving = ref(false);
const requirementBatchPriorityValue = ref("");
const requirementBatchStageValue = ref("");
const selectedRequirementBatchIds = ref(new Set());
const requirementBatchError = ref("");
const requirementBatchMessage = ref("");
const requirementBatchConfirmation = ref(null);
const dimensionBoard = ref(null);
const requirementMonthLayout = ref(null);
const finePointerDragEnabled = ref(false);
const draggedRequirementId = ref("");
const draggedRequirementOriginLane = ref("");
const activeRequirementDropLane = ref("");
const pendingRequirementLaneIds = ref(new Set());
let draggedRequirementSnapshot = null;
let draggedRequirementTrigger = null;
let suppressRequirementClickId = "";
let suppressRequirementClickTimer = null;
let finePointerMediaQuery = null;

let monthAutoScrollFrame = null;
let monthAutoScrollDelta = 0;
const requirements = computed({
  get: () => resolveArchiveRequirementProducts(state.value.requirements, catalogProducts.value),
  set: (value) => { state.value.requirements = value; },
});
const initialRequirementNavigation = typeof window === "undefined"
  ? parseRequirementDirectoryNavigation()
  : parseRequirementDirectoryNavigation(window.location.search);
const activeView = ref(initialRequirementNavigation.view);
const mindMapProductSource = ref(initialRequirementNavigation.source);
const mindMapContent = ref(readRequirementMindMapContent(typeof window === "undefined" ? "" : window.location.search));
const mindMapContentEnabled = computed(() => activeView.value === "product");
const readOnlySoftwareRequirementsRaw = ref([]);
const readOnlySoftwareRequirements = computed({
  get: () => resolveArchiveRequirementProducts(readOnlySoftwareRequirementsRaw.value, catalogProducts.value),
  set: (value) => { readOnlySoftwareRequirementsRaw.value = value; },
});
const readOnlySoftwareRequirementsLoading = ref(false);
const readOnlySoftwareRequirementsError = ref("");
let readOnlySoftwareRequirementsEpoch = 0;
const shouldLoadReadOnlySoftwareRequirements = computed(() => (
  !detailOnly
  && props.active
  && activeView.value === "product"
  && mindMapProductSource.value === REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE
));
const customTreeId = ref(initialRequirementNavigation.treeId);
const archiveDirectoryScope = reactive({
  domain: initialRequirementNavigation.domain,
  categoryA: initialRequirementNavigation.categoryA,
  categoryB: initialRequirementNavigation.categoryB,
  levelFour: initialRequirementNavigation.levelFour || "",
  productId: initialRequirementNavigation.productId,
});
const customDirectoryNodeId = ref(initialRequirementNavigation.nodeId);
const customTreeWorkspace = ref(null);
const conversionProjectDialogRef = ref(null);
const customTreeUiState = reactive({ expanded: {}, selected: {}, viewports: {} });
const treeFilterState = reactive({});
const customTreeOptions = ref([]);
const directCustomTree = ref(null);
const customTreeNavigationLoaded = ref(false);
const customTreeNavigationLoading = ref(false);
const customTreeNavigationError = ref("");
const customTreeChoice = ref(null);
const customTreeChoiceLoading = ref(false);
const customTreeChoiceError = ref("");
const detailCustomTreeChoice = ref(null);
const detailCustomTreeOptions = ref([]);
const detailProductStageResetConfirmed = ref(false);
const detailCustomTreeChoiceLoading = ref(false);
const detailCustomTreeChoiceError = ref("");
const customTreeDetailCache = reactive(new Map());
const customTreeDetailRequests = new Map();
const customTreeDetailLoadingIds = reactive(new Set());
const customTreeDetailErrors = reactive(new Map());
let customTreeReadRevision = 0;
let customTreeNavigationRequestId = 0;
let customTreeResolutionRequestId = 0;
const showingCustomMindMap = computed(() => (
  activeView.value === "product"
  && mindMapProductSource.value === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
));
const mindMapCatalogLoading = computed(() => (
  activeView.value === "product"
  && mindMapProductSource.value === REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE
  && productLoading.value
  && !productInitialLoaded.value
));
const selfMadeCatalogLoading = computed(() => (
  activeView.value === "self-made" && productLoading.value && !productInitialLoaded.value
));
async function refreshReadOnlySoftwareRequirements() {
  const epoch = ++readOnlySoftwareRequirementsEpoch;
  readOnlySoftwareRequirementsLoading.value = true;
  readOnlySoftwareRequirementsError.value = "";
  try {
    const dataRevision = requirementDataRevision();
    const items = await listSoftwareDefects({ productSource: "archive" });
    if (epoch !== readOnlySoftwareRequirementsEpoch || dataRevision !== requirementDataRevision()) return;
    readOnlySoftwareRequirements.value = items
      .filter((item) => item.productSource === "archive")
      .map((item) => ({ ...item, recordKind: "software", isReadOnlySoftwareRequirement: true }));
  } catch (error) {
    if (epoch === readOnlySoftwareRequirementsEpoch) {
      readOnlySoftwareRequirementsError.value = toErrorMessage(error, "软件需求只读关联加载失败");
    }
  } finally {
    if (epoch === readOnlySoftwareRequirementsEpoch) readOnlySoftwareRequirementsLoading.value = false;
  }
}
watch(shouldLoadReadOnlySoftwareRequirements, (enabled) => {
  readOnlySoftwareRequirementsEpoch += 1;
  if (!enabled) {
    readOnlySoftwareRequirementsLoading.value = false;
    return;
  }
  void refreshReadOnlySoftwareRequirements();
}, { immediate: true });
const selectedRequirement = ref(null);
const detailDrawerOpen = ref(false);
const selectedRequirementAttachmentBusy = computed(() => (
  attachmentUploadQueue.hasPendingForTarget("requirement", selectedRequirement.value?.id)
));
const stopAttachmentUploadSync = attachmentUploadQueue.subscribe((event) => {
  if (event.entityType === "requirement") mergeRequirementAttachment(event.entityId, event.attachment);
});
onBeforeUnmount(stopAttachmentUploadSync);
const selectedRequirementScope = ref(null);
const requirementDetailTrigger = ref(null);
const requirementDetailReturnRequirementId = ref("");
const mindMapCanvas = ref(null);
const archiveMindMapViewport = ref(null);
const manualExpandedProductNodeIds = ref(new Set());
const drawerEditing = ref(false);
const deleteConfirmOpen = ref(false);
const directProcessOpen = ref(false);
const directProcessTargetStage = ref("");
const directProcessSaving = ref(false);
const directProcessError = ref("");
const rejectDialogOpen = ref(false);
const duplicateRequirementRejectionReason = "该硬件需求已有登记，故驳回不再重复登记，感谢提议。";
const rejectReason = ref("");
const rejectError = ref("");
const rejectReasonInput = ref(null);
const detailTitleInput = ref(null);
const detailMonthSelect = ref(null);
const detailScheduleSection = ref(null);
let cancelDetailMonthReveal = null;
const scheduleRequirementButton = ref(null);
let rejectTrigger = null;
let detailLoadEpoch = 0;
let detailCloseFocusTarget = null;
let detailCloseReturnRequirementId = "";
let detailCloseRestoreFocus = true;
let detailCloseEmit = false;
let detailCustomTreeLoadEpoch = 0;
let pendingDetailProductTransfer = null;
const reviewedRequirementOverrides = new Map();
const newRequirementOpen = ref(false);
const newRequirementNameInput = ref(null);
const newRequirementTrigger = ref(null);
const newRequirementProductLocked = ref(false);
const newRequirementLockedProductSnapshot = ref(null);
const newRequirementLockedScopeId = ref("");
const newRequirementProductPathIds = ref([]);
const newRequirementSnapshot = ref("");
const newRequirementExitConfirmOpen = ref(false);
const convertProjectOpen = ref(false);
const convertProjectLoading = ref(false);
const convertProjectItems = ref([]);
const convertProjectSearch = ref("");
const pinnedConvertProjectId = ref("");
const selectedConvertProjectId = ref("");
const convertProjectSnapshot = ref("");
const convertProjectExitConfirmOpen = ref(false);
const createProjectOpen = ref(false);
const pendingProjectUnlinkIds = ref([]);
const detailEditSnapshot = ref("");
const editExitDialogOpen = ref(false);
const editExitDialogTitle = ref("是否保存硬件需求修改？");
const editExitDialogMessage = ref("");
const pendingPlanningDialogOpen = ref(false);
const pendingPlanningTransition = ref(null);
const detailFormError = ref("");
const mallApprovalValidationRequested = ref(false);
let pendingEditExit = null;
let pendingNewRequirementLeaveAction = null;
let pendingConvertProjectLeaveAction = null;
let requirementMindMapNavigationEpoch = 0;

const REQUIREMENT_MIND_MAP_NAVIGATION_TIMEOUT_MS = 6_000;

const selectedRequirementProjects = computed(() => requirementProjects(selectedRequirement.value));
const selectedRequirementProductPreview = computed(() => buildRequirementProductPreview(
  selectedRequirement.value,
  catalogProducts.value,
));
const selectedRequirementProductStatus = computed(() => (
  requirementProductPreviewStatus(selectedRequirementProductPreview.value)
));
const detailProductScopeChanged = computed(() => (
  requirementScopeSignature(detailDraft) !== requirementScopeSignature(selectedRequirement.value)
));
const newRequirementLockedProductPreview = computed(() => {
  if (
    !newRequirementProductLocked.value
    || !["product", "customProduct"].includes(newDraft.productScopeLevel)
  ) return null;
  const snapshot = newRequirementLockedProductSnapshot.value;
  return buildRequirementProductPreview({
    ...newDraft,
    productIsActive: snapshot?.isActive,
    customProduct: newDraft.productSource === "custom" ? snapshot : null,
  }, snapshot ? [snapshot, ...catalogProducts.value] : catalogProducts.value);
});
const newRequirementLockedProductStatus = computed(() => (
  requirementProductPreviewStatus(newRequirementLockedProductPreview.value)
));
const canManageRequirements = computed(() => hasAppCapability(props.session, APP_CAPABILITIES.REQUIREMENT_EDIT));
const canUseRequirementBatchOperations = computed(() => (
  canManageRequirements.value
  || hasAppCapability(props.session, APP_CAPABILITIES.REQUIREMENT_EDIT_SCOPED)
));
const canManageSelectedRequirement = computed(() => canManageRequirement(selectedRequirement.value));
const canCreateRequirements = computed(() => hasAppCapability(props.session, APP_CAPABILITIES.REQUIREMENT_CREATE));
const canReviewRequirements = computed(() => hasAppCapability(props.session, APP_CAPABILITIES.REQUIREMENT_REVIEW));
const canUseRequirementBatchStage = computed(() => (
  canManageRequirements.value && canReviewRequirements.value
));
const requirementBatchPriorityOptions = computed(() => [
  { value: "", label: "请选择硬件需求优先级" },
  ...priorityOptions.slice(1).map((value) => ({ value, label: String(value) })),
]);
const requirementBatchStageOptions = computed(() => [
  { value: "", label: "请选择硬件需求阶段" },
  ...(requirementWorkflow.manuallyTransitionableStages || [])
    .map((value) => ({ value, label: String(value) })),
]);
const selectedMallPending = computed(() => (
  selectedRequirement.value?.originApp === "maijie-mall"
  && selectedRequirement.value?.stage === requirementWorkflow.pendingReviewStage
));
const canEditSelectedMall = computed(() => (
  selectedMallPending.value && canEditRequirement(selectedRequirement.value)
));
const previousRejectionReason = computed(() => (
  selectedMallPending.value ? String(selectedRequirement.value?.rejectionReason || "").trim() : ""
));
const canReviewSelectedMall = computed(() => (
  selectedMallPending.value && canReviewRequirements.value && canManageSelectedRequirement.value
));
const canConvertRequirements = computed(() => hasAppCapability(props.session, APP_CAPABILITIES.REQUIREMENT_CONVERT));
const canCreateProjects = computed(() => hasAppCapability(props.session, APP_CAPABILITIES.PROJECT_EDIT));
const customTreeNavigationItems = computed(() => {
  const rows = [...customTreeOptions.value];
  const currentTree = directCustomTree.value
    || customTreeDetailCache.get(Number(customTreeId.value));
  if (
    mindMapProductSource.value === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
    && currentTree
    && customProductTreeMatchesType(currentTree, CUSTOM_PRODUCT_TREE_TYPE_HARDWARE)
    && !rows.some((tree) => Number(tree.id) === Number(currentTree.id))
  ) rows.push(currentTree);
  return rows.sort((left, right) => (
    Number(left.sortOrder || 0) - Number(right.sortOrder || 0)
    || String(left.name || "").localeCompare(String(right.name || ""), "zh-CN")
    || Number(left.id) - Number(right.id)
  ));
});
const productDirectoryScope = computed(() => createProductDirectoryScope({
  source: mindMapProductSource.value,
  treeId: customTreeId.value,
  nodeId: customDirectoryNodeId.value,
  ...archiveDirectoryScope,
}));
const productDirectorySelectedKey = computed(() => productDirectoryScopeKey(
  productDirectoryScope.value,
));
const selectedCustomDirectoryTree = computed(() => {
  const tree = customTreeDetailCache.get(Number(customTreeId.value)) || null;
  return customProductTreeMatchesType(tree, CUSTOM_PRODUCT_TREE_TYPE_HARDWARE) ? tree : null;
});
const selectedCustomDirectoryRequirementSignature = computed(() => requirements.value
  .filter((item) => (
    item.productSource === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
    && Number(item.customTreeId) === Number(customTreeId.value)
  ))
  .map((item) => [
    item.id,
    item.customScopeNodeId,
    ...(item.productPath || []).map((entry) => entry?.id),
  ].join(":"))
  .sort()
  .join("|"));
const productCatalogStatusError = computed(() => (
  productRefreshError.value || productCatalogMeta.refreshStatus?.lastError || ""
));
const selectedRequirementIsConverted = computed(() => (
  Boolean(selectedRequirement.value?.projectId)
  || selectedRequirementProjects.value.some((project) => project.isConversion)
));
const canScheduleSelectedRequirement = computed(() => (
  (canReviewRequirements.value || canManageSelectedRequirement.value)
  && !selectedRequirementIsConverted.value
  && !selectedRequirement.value?.stageControlled
  && [requirementWorkflow.unscheduledStage, requirementWorkflow.discussionStage]
    .filter(Boolean).includes(selectedRequirement.value?.stage)
));
const canDiscussSelectedRequirement = computed(() => (
  canReviewRequirements.value
  && Boolean(selectedRequirement.value?.access?.canManage ?? canManageSelectedRequirement.value)
  && Boolean(requirementWorkflow.discussionStage)
  && !selectedRequirementIsConverted.value
  && !selectedRequirement.value?.stageControlled
  && [requirementWorkflow.unscheduledStage, requirementWorkflow.scheduledStage]
    .filter(Boolean).includes(selectedRequirement.value?.stage)
));
const canDirectProcessSelectedRequirement = computed(() => (
  canEditRequirement(selectedRequirement.value)
  && !selectedRequirement.value?.stageControlled
  && !selectedRequirementIsConverted.value
));
const directProcessStageOptions = computed(() => requirementStageOptions
  .filter((stage) => (
    stage
    && stage !== "全部阶段"
    && stage !== selectedRequirement.value?.stage
  ))
  .map((stage) => ({ value: stage, label: stage })));
const canConvertSelectedRequirement = computed(() => (
  canConvertRequirements.value
  && Boolean(requirementWorkflow.scheduledStage)
  && selectedRequirement.value?.stage === requirementWorkflow.scheduledStage
  && !selectedRequirementIsConverted.value
));
const conversionInitialProduct = computed(() => {
  const requirement = selectedRequirement.value;
  if (!requirement) return null;
  if (requirement.productSource === "custom" && requirement.productScopeLevel === "customProduct") {
    return {
      productSource: "custom",
      customTreeId: requirement.customTreeId,
      customProductId: requirement.customScopeNodeId,
      customProduct: requirement.customProduct,
      productPath: requirement.productPath,
      product: requirement.product,
      productKingdeeCode: requirement.productKingdeeCode,
    };
  }
  if (requirement.productSource !== "custom" && requirement.productScopeLevel === "product") {
    return {
      productSource: "archive",
      productArchiveId: requirement.productArchiveId,
      productPath: requirement.productPath,
      productDomain: requirement.productDomain,
      productCategoryA: requirement.productCategoryA,
      productCategoryB: requirement.productCategoryB,
      levelFour: requirement.levelFour || "",
      product: requirement.product,
      productKingdeeCode: requirement.productKingdeeCode,
    };
  }
  return null;
});
const filteredConvertProjectItems = computed(() => {
  const keyword = convertProjectSearch.value.trim().toLowerCase();
  return convertProjectItems.value
    .filter((project) => !keyword || [
      project.id,
      project.projectNo,
      project.name,
      project.type || project.projectType,
      project.status,
      project.owner,
      project.customer,
      ...projectProductSearchValues(project),
    ].some((value) => String(value || "").toLowerCase().includes(keyword)))
    .sort((left, right) => (
      Number(String(right.id) === pinnedConvertProjectId.value)
      - Number(String(left.id) === pinnedConvertProjectId.value)
    ));
});

function canEditRequirement(item) {
  return canManageRequirement(item) || Boolean(item?.access?.canEditContent ?? item?.access?.canEdit);
}

function canManageRequirement(item) {
  return canManageRequirements.value || Boolean(item?.access?.canManage);
}

function canUnlinkRequirementProject(project) {
  return canManageRequirements.value && Boolean(project?.isManual);
}

function canMaintainRequirementAttachments(item) {
  return canManageRequirement(item) || Boolean(item?.access?.canEditContent ?? item?.access?.canEdit);
}

function requirementScopePath(scope) {
  if (scope?.productSource === "custom") {
    const path = Array.isArray(scope.productPath) ? scope.productPath : [];
    return path.map((item) => item?.name || item).filter(Boolean).join(" / ");
  }
  return [scope?.productDomain, scope?.productCategoryA, scope?.productCategoryB, scope?.levelFour, scope?.product]
    .filter(Boolean)
    .join(" / ");
}

function requirementScopeSignature(scope = {}) {
  if (scope?.productSource === "custom") {
    return JSON.stringify([
      "custom",
      scope.productScopeLevel || "",
      Number(scope.customTreeId) || null,
      Number(scope.customScopeNodeId) || null,
    ]);
  }
  return JSON.stringify([
    "archive",
    scope?.productScopeLevel || "product",
    Number(scope?.productArchiveId) || null,
    String(scope?.productDomain || ""),
    String(scope?.productCategoryA || ""),
    String(scope?.productCategoryB || ""),
    String(scope?.levelFour || ""),
  ]);
}

function requirementScopeLabel(level) {
  return {
    productDomain: "产品域",
    categoryA: "二级分类",
    categoryB: "三级分类",
    levelFour: "四级分类",
    product: "具体产品",
    customDomain: "自定义产品域",
    customDirectory: "自定义目录",
    customProduct: "自定义产品",
  }[level] || "产品归属";
}

function requirementRelationLabels(relation) {
  return [relation?.isConversion ? "正式承接" : "人工关联"];
}

const filters = reactive({
  search: "",
});
const defaultHardwareStagesEnabled = ref(null);
const {
  typeValue: requirementTypeFilterValue,
  stageValue: requirementStageFilterValue,
  selections: requirementDimensionSelections,
  active: mindMapDimensionFiltersActive,
  reset: resetRequirementDimensionFilters,
  resetStage: resetRequirementStageFilter} = useRequirementDimensionFilters({
  typeOptions: () => requirementTypeOptions,
  stageOptions: () => visibleRequirementStageOptions.value,
  defaultStagesEnabled: defaultHardwareStagesEnabled,
});
const treePreference = useRequirementTreeSettings("hardware", () => props.session, () => props.active, !detailOnly);
const treeSettings = treePreference.settings;
watch([() => treePreference.state.loaded, () => treeSettings.value.selectDefaultStages], ([loaded, enabled]) => {
  defaultHardwareStagesEnabled.value = loaded ? enabled : null;
}, { immediate: true, flush: "sync" });

const initialProductSeriesReturnScope = typeof window === "undefined"
  ? null
  : window.history.state?.devManagementRequirementSharedDirectoryScope;
// Only desktop product series temporarily replaces the shared directory.
// Keep the whole scope so archive products and custom nodes can be restored.
let productSeriesReturnScope = !detailOnly
  && activeView.value === "self-made"
  ? createProductDirectoryScope(initialProductSeriesReturnScope)
  : null;

const detailDraft = reactive(createDraft());
const newDraft = reactive(createDraft({
  id: "",
  title: "",
  customer: "",
  productArchiveId: null,
  productSource: "archive",
  customTreeId: null,
  customScopeNodeId: null,
  productPath: [],
  productDomain: "",
  productCategoryA: "",
  productCategoryB: "",
  levelFour: "",
  product: "",
  productKingdeeCode: "",
  requirementType: "",
  owner: "",
  priority: "",
  stage: "",
  submitDate: todayDateString(),
  targetMonth: UNPLANNED_DEVELOPMENT_PERIOD,
  description: "",
  expectedOutcome: "",
}));
const detailEditDirty = computed(() => (
  drawerEditing.value
  && (
    serializeDetailDraft(detailDraft) !== detailEditSnapshot.value
    || pendingProjectUnlinkIds.value.length > 0
  )
));
const planningStageValues = computed(() => [
  requirementWorkflow.unscheduledStage,
  requirementWorkflow.scheduledStage,
].filter(Boolean));
const detailPlanningTransitionRequired = computed(() => (
  (selectedRequirement.value?.stage === requirementWorkflow.pendingReviewStage
    && (selectedMallPending.value || planningStageValues.value.includes(detailDraft.stage)))
  || (selectedRequirement.value?.originApp === "maijie-mall"
    && detailDraft.stage === requirementWorkflow.scheduledStage)
));
const detailMonthRequired = computed(() => (
  selectedRequirement.value?.stage !== requirementWorkflow.pendingReviewStage
  || detailPlanningTransitionRequired.value
));
const detailMissingPlanningFields = computed(() => (
  detailPlanningTransitionRequired.value
    ? missingRequirementPlanningFields(detailDraft, {
      requirementTypes: requirementTypeOptions,
      priorities: priorityOptions.slice(1),
    })
    : []
));
const detailPlanningError = computed(() => {
  if (
    detailMissingPlanningFields.value.length
    && (!selectedMallPending.value || mallApprovalValidationRequested.value)
  ) {
    return pendingRequirementFieldsMessage(
      selectedMallPending.value ? requirementWorkflow.unscheduledStage : detailDraft.stage,
      detailMissingPlanningFields.value,
    );
  }
  return detailFormError.value.includes("请补充以下必填信息") ? "" : detailFormError.value;
});
const pendingPlanningDialogMessage = computed(() => pendingRequirementFieldsMessage(
  pendingPlanningTransition.value?.targetStage || "下一阶段",
  pendingPlanningTransition.value?.missingFields || [],
));
const newRequirementDirty = computed(() => newRequirementOpen.value
  && Boolean(newRequirementSnapshot.value)
  && dialogDraftSnapshot(newDraft) !== newRequirementSnapshot.value);
const newRequirementValid = computed(() => Boolean(
  newDraft.title.trim()
  && requirementTypeOptions.includes(newDraft.requirementType)
  && isSelectableDevelopmentPeriod(newDraft.targetMonth, currentRequirementPeriod.value)
  && isRequirementScopeComplete(newDraft)
  && (newRequirementProductLocked.value || newDraft.productSource === "custom" || (!productLoading.value && !productError.value))
  && (newDraft.productSource !== "custom" || !customTreeChoiceLoading.value)
));
const newRequirementCreatesSoftware = computed(() => isSoftwareArchiveScope({
  productSource: newDraft.productSource,
  productScopeLevel: newDraft.productScopeLevel,
  productDomain: newDraft.productDomain,
  productCategoryA: newDraft.productCategoryA,
  productCategoryB: newDraft.productCategoryB,
  levelFour: newDraft.levelFour || "",
  productArchiveId: newDraft.productArchiveId,
}, productCatalogMeta.softwareRequirementScopes));
const convertProjectDirty = computed(() => convertProjectOpen.value
  && dialogDraftSnapshot({ projectId: selectedConvertProjectId.value }) !== convertProjectSnapshot.value);

const stageOptions = computed(() => {
  const values = (requirementWorkflow.manuallyTransitionableStages || []).filter((stage) => (
    selectedRequirement.value?.stage !== requirementWorkflow.pendingReviewStage
    || stage !== requirementWorkflow.discussionStage
  ));
  if (
    selectedRequirement.value?.stage === requirementWorkflow.pendingReviewStage
    && requirementWorkflow.pendingReviewStage
    && !values.includes(requirementWorkflow.pendingReviewStage)
  ) values.unshift(requirementWorkflow.pendingReviewStage);
  if (detailDraft.stage && !values.includes(detailDraft.stage)) values.unshift(detailDraft.stage);
  return values.map((stage) => ({ value: stage, label: stage }));
});
const detailStageControlled = computed(() => (
  selectedMallPending.value
  || selectedRequirementIsConverted.value
  || !canReviewRequirements.value
  || ![
    requirementWorkflow.pendingReviewStage,
    ...(requirementWorkflow.manuallyTransitionableStages || []),
  ].includes(selectedRequirement.value?.stage)
));
const selectableDevelopmentPeriodOptions = computed(() => (
  buildDevelopmentPeriodOptions(currentRequirementPeriod.value)
));
const editableDevelopmentPeriodOptions = computed(() => {
  const options = [...selectableDevelopmentPeriodOptions.value];
  const originalPeriod = selectedRequirement.value?.targetMonth || "";
  if (originalPeriod && !options.some((option) => option.value === originalPeriod)) {
    options.splice(1, 0, {
      value: originalPeriod,
      label: `${formatDevelopmentPeriod(originalPeriod)}（原排期）`,
      selectedLabel: formatDevelopmentPeriod(originalPeriod),
    });
  }
  return options;
});
const displayRequirementViews = computed(() => requirementViews.filter((view) => view.id !== "custom"));
const customTreeSelectOptions = computed(() => customTreeOptions.value
  .filter((tree) => tree.active !== false)
  .map((tree) => ({
    value: String(tree.id),
    label: tree.name,
  })));
const customNodeSelectOptions = computed(() => (customTreeChoice.value?.nodes || [])
  .filter((node) => node.effectiveActive)
  .map((node) => ({
    value: String(node.id),
    label: `${"　".repeat(Math.max(0, node.depth))}${customProductNodeOptionLabel(node)}`,
  })));
const productDomainOptions = computed(() => buildProductDomainOptions(
  catalogActiveProducts.value,
));

const requirementTypeFilterOptions = computed(() => [
  { value: "", label: "全部硬件需求类型" },
  ...requirementTypeOptions.map((value) => ({ value, label: value })),
]);
function productCategoryAOptionsFor(productDomain, snapshot = null) {
  return buildProductCategoryAOptions(catalogActiveProducts.value, { productDomain, snapshot });
}
function productCategoryBOptionsFor(productDomain, productCategoryA, snapshot = null) {
  return buildProductCategoryBOptions(catalogActiveProducts.value, {
    productDomain,
    productCategoryA,
    snapshot,
  });
}
function fourthOptions(draft) {
  const rows = productTaxonomy.value.filter((row) => row.productDomain === draft.productDomain
    && row.categoryA === draft.productCategoryA && row.categoryB === draft.productCategoryB);
  const names = [...new Set([...rows.flatMap((row) => row.levelFourOptions || []), draft.levelFour].filter(Boolean))];
  return [{ value: "", label: "整个三级分类" }, ...names.map((name) => ({ value: name, label: name }))];
}
function resolveProductScopeChange(scope, level, value) {
  return nextProductScope(scope, level, value, catalogActiveProducts.value);
}
const newProductCategoryAOptions = computed(() => (
  productCategoryAOptionsFor(newDraft.productDomain, newDraft)
));
const newProductCategoryBOptions = computed(() => (
  productCategoryBOptionsFor(newDraft.productDomain, newDraft.productCategoryA, newDraft)
));
const newProductChoices = computed(() => catalogActiveProducts.value.filter((product) => (
  String(product.productDomain || "") === String(newDraft.productDomain || "")
  && String(product.categoryA || "") === String(newDraft.productCategoryA || "")
  && String(product.categoryB || "") === String(newDraft.productCategoryB || "")
  && (!newDraft.levelFour || product.levelFour === newDraft.levelFour)
)));
const newProductCategoryPath = computed(() => [
  newDraft.productDomain,
  newDraft.productCategoryA,
  newDraft.productCategoryB,
  newDraft.levelFour,
].filter(Boolean).join(" / "));




const detailSelectedProduct = computed(() => {
  const preview = selectedRequirementProductPreview.value;
  if (
    detailDraft.productSource === "custom"
    || selectedRequirement.value?.productSource === "custom"
    || Number(detailDraft.productArchiveId) !== Number(selectedRequirement.value?.productArchiveId)
    || !preview
  ) return null;
  return {
    ...preview,
    disabled: preview.isActive === false || preview.isHistorical === true,
  };
});


const canChooseDetailCrossTypeProduct = computed(() => (
  canManageSelectedRequirement.value
));
function detailDirectoryScope(values) {
  return createProductDirectoryScope({
    source: values?.productSource,
    treeId: values?.customTreeId,
    nodeId: values?.customScopeNodeId,
    domain: values?.productDomain,
    categoryA: values?.productCategoryA,
    categoryB: values?.productCategoryB,
    levelFour: values?.levelFour,
    productId: values?.productArchiveId,
  });
}
const detailTargetsSoftware = computed(() => (
  detailDraft.productSource === "custom"
    ? detailCustomTreeChoice.value?.productType === "software"
    : isSoftwareArchiveScope({
      productSource: detailDraft.productSource,
      productScopeLevel: detailDraft.productScopeLevel,
      productDomain: detailDraft.productDomain,
      productCategoryA: detailDraft.productCategoryA,
      productCategoryB: detailDraft.productCategoryB,
      levelFour: detailDraft.levelFour || "",
      productArchiveId: detailDraft.productArchiveId,
    }, productCatalogMeta.softwareRequirementScopes)
));
const detailProductTransfer = computed(() => detailTargetsSoftware.value
  ? productTransferSelection(
    detailDirectoryScope(detailDraft),
    new Map([[Number(detailCustomTreeChoice.value?.id), detailCustomTreeChoice.value]]),
    productCatalogMeta.softwareRequirementScopes,
  ) : null);
const detailProductStageResetRequired = computed(() => detailTargetsSoftware.value
  && requiresProductTransferStageReset("hardware", "software", selectedRequirement.value?.stage));
const detailMallSoftwareReviewRequired = computed(() => (
  detailProductStageResetRequired.value && selectedRequirement.value?.originApp === "maijie-mall"
));
watch(() => [detailDraft.customTreeId, detailDraft.customScopeNodeId], () => {
  detailProductStageResetConfirmed.value = false;
});


function compareRequirementPriority(left, right) {
  const priorities = priorityOptions.slice(1);
  const leftIndex = priorities.indexOf(left?.priority);
  const rightIndex = priorities.indexOf(right?.priority);
  return (leftIndex < 0 ? priorities.length : leftIndex)
    - (rightIndex < 0 ? priorities.length : rightIndex);
}

function requirementMatchesMindMapDimensions(item) {
  return matchesRequirementDimensions(item.requirementType, requirementStage(item), requirementDimensionSelections.value)
    && (!mindMapContentEnabled.value || matchesRequirementMindMapContent(item, mindMapContent.value, requirementWorkflow.pendingReviewStage));
}

const normalizedMindMapSearch = computed(() => filters.search.trim().toLocaleLowerCase("zh-CN"));
const mindMapFilterSignature = computed(() => {
  const directoryScope = productDirectoryScope.value;
  const directorySelection = directoryScope.source === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
    ? (directoryScope.nodeId ? [directoryScope.source, directoryScope.treeId, directoryScope.nodeId] : [])
    : (directoryScope.domain ? [
      directoryScope.source,
      directoryScope.domain,
      directoryScope.categoryA,
      directoryScope.categoryB,
      directoryScope.levelFour,
      directoryScope.productId,
    ] : []);
  if (
    !directorySelection.length
    && !mindMapDimensionFiltersActive.value
    && !normalizedMindMapSearch.value
    && (!mindMapContentEnabled.value || mindMapContent.value === "all")
  ) return "";
  return JSON.stringify([
    ...directorySelection,
    requirementDimensionSelections.value.types,
    requirementDimensionSelections.value.stages,
    normalizedMindMapSearch.value,
    mindMapContentEnabled.value ? mindMapContent.value : "all",
  ]);
});
const mindMapDimensionRequirements = computed(() => requirements.value
  .filter(requirementMatchesMindMapDimensions)
  .sort(compareRequirementPriority));

const productScopeRequirements = computed(() => {
  return requirements.value.filter((item) => {
    return requirementMatchesProductDirectory(item, productDirectoryScope.value)
      && requirementMatchesMindMapDimensions(item);
  }).sort(compareRequirementPriority);
});

function requirementMatchesListSearch(item) {
  const keyword = filters.search.trim().toLowerCase();
  return !keyword || [
      item.id,
      item.requirementNo,
      item.title,
      item.requirementType,
      requirementCreator(item),
      item.createdBy,
      item.createdByUserId,
      item.owner,
      item.productDomain,
      item.productCategoryA,
      item.productCategoryB,
      item.levelFour,
      item.product,
      item.productKingdeeCode,
      item.productSource === "custom" ? "自定义产品树" : "产品档案",
      ...(item.productPath || []).map((entry) => entry?.name),
      item.customer,
    ].some((value) => String(value || "").toLowerCase().includes(keyword));
}
const filteredRequirements = computed(() => productScopeRequirements.value.filter(requirementMatchesListSearch).sort(compareRequirementPriority));
const readOnlySoftwareRequirementsForMindMap = computed(() => readOnlySoftwareRequirements.value
  .filter((item) => requirementMatchesProductDirectory(item, productDirectoryScope.value))
  .filter((item) => !normalizedMindMapSearch.value || archiveRequirementSearch(item, normalizedMindMapSearch.value))
  .filter((item) => !mindMapContentEnabled.value || mindMapContent.value !== "proposal"));

const filterComments = useProductCommentCounts(
  computed(() => props.active && !detailOnly && activeView.value === "product"),
  computed(() => mindMapContentEnabled.value ? filters.search : ""),
  commentDraftIdentity,
);
provide(REQUIREMENT_FILTER_COMMENTS, filterComments);
const filterCommentRows = computed(() => mindMapContentEnabled.value ? commentFilterRows(productDirectoryPickerItems.value, filterComments.matchedCounts.value) : []);
const requirementFilterRows = computed(() => {
  if (activeView.value === "self-made") return groupSelfMadeRequirements(archiveDirectoryTree.value, requirements.value, approvedSelfMadeStages.value, { allDomains: true }).flatMap(group => group.items);
  if (activeView.value === "stage") return groupRequirementsByStage(requirements.value, visibleRequirementStageOptions.value.slice(1)).flatMap(group => group.items);
  if (activeView.value === "priority") return requirements.value.filter(item => priorityOptions.slice(1).includes(item.priority));
  return requirements.value;
});
const filterNeedsComments = computed(() => mindMapContentEnabled.value && ["all", "comment"].includes(mindMapContent.value));

function matchesRequirementFilterCountSearch(item) {
  if (!["product", "partition"].includes(activeView.value)) return requirementMatchesListSearch(item);
  const keyword = filters.search.trim().toLocaleLowerCase("zh-CN");
  if (!keyword) return true;
  const copy = { ...item, createdBy: requirementCreator(item) };
  if (item.productSource !== "custom") return archiveRequirementSearch(copy, keyword);
  return customRequirementSearchValues(copy).some(value => String(value || "").trim().toLocaleLowerCase("zh-CN").includes(keyword));
}

const requirementFilterCounts = computed(() => countRequirementFilters({
  items: requirementFilterRows.value, selections: requirementDimensionSelections.value,
  directoryKey: productDirectorySelectedKey.value,
  comments: filterCommentRows.value, content: mindMapContentEnabled.value ? mindMapContent.value : "all",
  pendingStage: requirementWorkflow.pendingReviewStage, stageFor: requirementStage,
  types: requirementTypeOptions, stages: visibleRequirementStageOptions.value.slice(1),
  matchesSearch: matchesRequirementFilterCountSearch,
}));
const requirementCountsReady = computed(() => !initialLoading.value && (activeView.value !== "self-made" || productInitialLoaded.value) && (!filterNeedsComments.value || filterComments.readyForPruning.value && (productDirectoryScope.value.source !== "custom" || Boolean(selectedCustomDirectoryTree.value))));
const requirementDemandCountReady = computed(() => !initialLoading.value && (activeView.value !== "self-made" || productInitialLoaded.value));
const requirementDirectoryCountValues = computed(() => {
  if (!requirementCountsReady.value) return null;
  const counts = { ...requirementFilterCounts.value.directory.values };
  function visit(node) {
    if (filterNeedsComments.value && node.loaded === false) counts[node.key] = null;
    (node.children || []).forEach(visit);
  }
  productDirectoryPickerItems.value.forEach(visit);
  return counts;
});
const countedRequirementTypeOptions = computed(() => optionsWithCounts(requirementTypeFilterOptions.value, requirementCountsReady.value ? requirementFilterCounts.value.types : null, ""));
const countedRequirementStageOptions = computed(() => optionsWithCounts(visibleRequirementStageOptions.value, requirementCountsReady.value ? requirementFilterCounts.value.stages : null, visibleRequirementStageOptions.value[0]));
const countedContentOptions = computed(() => REQUIREMENT_MIND_MAP_CONTENT_OPTIONS.map(option => {
  const counts = requirementFilterCounts.value.content;
  const known = !["all", "comment"].includes(option.value) || filterComments.readyForPruning.value;
  const count = known ? option.value === "all"
    ? maxRequirementResultCount(counts.total, requirementBadgeCount.value)
    : counts.values[option.value] || 0 : null;
  const countDescription = known && option.value === "all"
    ? `${counts.values.proposal || 0} 条建议、${counts.values.requirement || 0} 条需求、${counts.values.comment || 0} 条留言${count > counts.total ? `；思维导图统计 ${count} 条` : ""}`
    : "";
  return { ...option, count, countDescription };
}));

const customMindMapRequirements = computed(() => mindMapDimensionRequirements.value.map((item) => ({
  ...item,
  createdBy: requirementCreator(item),
})));

const groupedRequirements = computed(() => {
  if (activeView.value === "self-made") {
    return groupSelfMadeRequirements(
      archiveDirectoryTree.value,
      filteredRequirements.value,
      approvedSelfMadeStages.value,
      { allDomains: true, hideEmpty: true },
    );
  }
  if (activeView.value === "priority") {
    return priorityOptions.slice(1)
      .map((priority) => ({
        key: priority,
        label: priority,
        items: filteredRequirements.value.filter((item) => item.priority === priority),
      }));
  }
  if (activeView.value === "month") {
    return buildRequirementMonthGroups(filteredRequirements.value, {
      currentPeriod: currentRequirementPeriod.value,
      isTerminal: isRequirementTerminal,
    });
  }
  if (activeView.value === "stage") {
    const stages = visibleRequirementStageOptions.value.slice(1);
    return groupRequirementsByStage(filteredRequirements.value, orderRequirementStageLanes(stages, requirementWorkflow));
  }
  if (activeView.value === "type") {
    return groupRequirementsByType(filteredRequirements.value, requirementTypeOptions);
  }
  return [{ key: "product", label: "按产品思维导图", items: filteredRequirements.value }];
});

const laneGroupingContext = computed(() => ({
  types: requirementTypeOptions,
  priorities: priorityOptions.slice(1),
  stages: orderRequirementStageLanes(visibleRequirementStageOptions.value.slice(1), requirementWorkflow),
  taxonomy: productTaxonomy.value,
  products: catalogProducts.value,
  customTrees: customTreeOptions.value.map((tree) => customTreeDetailCache.get(Number(tree.id)) || tree),
}));
const {
  showLaneGrouping, groupingOptions, groupingStrategy, groupingActive,
  renderedGroups: renderedRequirementGroups,
  sectionExpanded: requirementLaneSectionExpanded,
  sectionPanelId: requirementLaneSectionPanelId,
  toggleSection: toggleRequirementLaneSection,
  expandItemSection: expandRequirementLaneItemSection,
} = useRequirementLaneGrouping("hardware", activeView, groupedRequirements, laneGroupingContext);

const laneGridStyle = computed(() => {
  if (activeView.value === "stage") return { "--stage-lane-count": String(groupedRequirements.value.length || 1) };
  if (activeView.value === "self-made") return { "--self-made-lane-count": String(groupedRequirements.value.length || 1) };
  return undefined;
});

const hasOtherRequirementTypeLane = computed(() => (
  activeView.value === "type"
  && groupedRequirements.value.some((group) => group.key === REQUIREMENT_OTHER_TYPE_LANE)
));

const requirementLaneDimensionLabel = computed(() => ({
  priority: "优先级",
  month: "执行月份",
  stage: "硬件需求阶段",
  type: "硬件需求类型",
  "self-made": "产品系列",
}[activeView.value] || ""));

const archiveDirectoryTree = computed(() => buildRequirementProductTree(
  requirements.value
    .filter((item) => item.productSource !== REQUIREMENT_MIND_MAP_CUSTOM_SOURCE)
    .map((item) => ({ ...item, createdBy: requirementCreator(item) })),
  catalogProducts.value,
  productTaxonomy.value,
));
const hardwareMindMapCatalog = computed(() => filterRequirementMindMapCatalog(
  catalogProducts.value,
  requirements.value,
  requirementWorkflow.rejectedStage || "已驳回",
));
const hardwareArchiveMindMapRequirements = computed(() => hardwareMindMapCatalog.value.requirements
  .filter((item) => item.productSource !== REQUIREMENT_MIND_MAP_CUSTOM_SOURCE)
  .map((item) => ({ ...item, createdBy: requirementCreator(item) })));

const hardwareArchiveMindMapTree = computed(() => buildRequirementProductTree(
  hardwareArchiveMindMapRequirements.value,
  hardwareMindMapCatalog.value.products,
  productTaxonomy.value,
));
const productDirectoryPickerItems = computed(() => buildProductDirectoryPickerItems({
  archiveTree: archiveDirectoryTree.value,
  customTrees: customTreeNavigationItems.value,
  customTreeDetails: customTreeDetailCache,
  requirements: requirements.value,
  loadingTreeIds: customTreeDetailLoadingIds,
  treeErrors: customTreeDetailErrors,
}));

const productTree = computed(() => filterRequirementMindMapTree(hardwareArchiveMindMapTree.value, "", {
    preserveCatalog: true, requirementPredicate: requirementMatchesMindMapDimensions,
  }));
const directoryRestrictedProductTree = computed(() => restrictArchiveRequirementTree(
  productTree.value,
  productDirectoryScope.value,
));
const classifiedProductTree = computed(() => separateRequirementMindMapProposals(
  directoryRestrictedProductTree.value,
  requirementWorkflow.pendingReviewStage,
));
const searchedProductTree = computed(() => filterRequirementMindMapTree(
  classifiedProductTree.value,
  filters.search,
  { preserveCatalog: true },
));
const customMindMapSourceTree = computed(() => buildCustomRequirementSourceTree(
  selectedCustomDirectoryTree.value,
  customMindMapRequirements.value,
  {
    searchQuery: filters.search,
    pruneEmpty: mindMapDimensionFiltersActive.value,
    preserveCatalog: true,
    scopeNodeId: customDirectoryNodeId.value,
  },
));
const displayedRequirementCount = computed(() => {
  if (activeView.value === "product") {
    if (mindMapProductSource.value === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE) {
      return customMindMapSourceTree.value?.requirementCount ?? null;
    }
    if (!productInitialLoaded.value) return null;
    const includesLinkedSoftware = !mindMapContentEnabled.value || ["all", "requirement"].includes(mindMapContent.value);
    if (includesLinkedSoftware && readOnlySoftwareRequirementsLoading.value && !readOnlySoftwareRequirements.value.length) return null;
    if (includesLinkedSoftware && readOnlySoftwareRequirementsError.value && !readOnlySoftwareRequirements.value.length) return null;
    const proposalCount = searchedProductTree.value.reduce((count, domain) => count + domain.proposalCount, 0);
    const hardwareRequirementCount = searchedProductTree.value.reduce((count, domain) => count + domain.count, 0);
    return proposalCount + displayedHardwareRequirementCount(
      hardwareRequirementCount,
      includesLinkedSoftware ? readOnlySoftwareRequirementsForMindMap.value.length : 0,
    );
  }
  if (activeView.value === "self-made" && !productInitialLoaded.value) return null;
  return groupedRequirements.value.reduce((count, group) => count + group.items.length, 0);
});
const linkedSoftwareCountRequired = computed(() => activeView.value === "product"
  && mindMapProductSource.value === REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE
  && (!mindMapContentEnabled.value || ["all", "requirement"].includes(mindMapContent.value)));
const linkedSoftwareCountPending = computed(() => linkedSoftwareCountRequired.value
  && readOnlySoftwareRequirementsLoading.value
  && !readOnlySoftwareRequirements.value.length);
const linkedSoftwareCountUnavailable = computed(() => linkedSoftwareCountRequired.value
  && Boolean(readOnlySoftwareRequirementsError.value)
  && !readOnlySoftwareRequirements.value.length);
const requirementBadgeFilterCounts = computed(() => countRequirementFilters({
  items: [
    ...requirementFilterRows.value,
    ...(linkedSoftwareCountRequired.value ? readOnlySoftwareRequirementsForMindMap.value : []),
  ],
  selections: requirementDimensionSelections.value,
  directoryKey: productDirectorySelectedKey.value,
  comments: filterCommentRows.value,
  content: mindMapContentEnabled.value ? mindMapContent.value : "all",
  pendingStage: requirementWorkflow.pendingReviewStage,
  stageFor: requirementStage,
  matchesSearch: matchesRequirementFilterCountSearch,
}));
const requirementBadgeCount = computed(() => {
  if (linkedSoftwareCountPending.value || linkedSoftwareCountUnavailable.value) return null;
  if (activeView.value === "product"
    && mindMapProductSource.value === REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE) {
    if (requirementDemandCountReady.value) return requirementBadgeFilterCounts.value.demandResult;
    return mindMapDimensionFiltersActive.value ? null : displayedRequirementCount.value;
  }
  return displayedRequirementCount.value;
});
const requirementFilterCountProps = computed(() => {
  const resultCount = activeView.value === "product"
    && mindMapProductSource.value === REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE
    ? requirementBadgeCount.value
    : requirementCountsReady.value ? requirementFilterCounts.value.result : null;
  const breakdown = requirementFilterCounts.value.breakdown;
  const resultDescription = mindMapContentEnabled.value && requirementCountsReady.value
    ? `${breakdown.proposal} 条建议、${breakdown.requirement} 条需求、${breakdown.comment} 条留言${resultCount > requirementFilterCounts.value.result ? `；思维导图统计 ${resultCount} 条` : ""}`
    : "";
  return {
    showCounts: true,
    countUnit: mindMapContentEnabled.value ? "条信息" : "条需求",
    resultCount,
    resultDescription,
    countsLoading: loading.value || refreshing.value
      || linkedSoftwareCountPending.value
      || filterNeedsComments.value && !filterComments.readyForPruning.value && filterComments.status.value !== "error",
    countsError: Boolean(requirementRefreshError.value
      || linkedSoftwareCountUnavailable.value
      || filterNeedsComments.value && filterComments.status.value === "error"),
  };
});
const requirementBatchVisibleItems = computed(() => {
  const items = activeView.value === "product"
    ? collectRequirementMindMapItems(mindMapProductSource.value === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
        ? customMindMapSourceTree.value : searchedProductTree.value)
    : groupedRequirements.value.flatMap((group) => group.items);
  const unique = new Map();
  items.forEach((item) => unique.set(Number(item.id), item));
  return [...unique.values()];
});
const requirementBatchSelectableItems = computed(() => (
  requirementBatchVisibleItems.value.filter(canSelectRequirementForBatch)
));
const selectedRequirementBatchItems = computed(() => (
  requirementBatchVisibleItems.value.filter(
    (item) => selectedRequirementBatchIds.value.has(Number(item.id)),
  )
));
const selectedRequirementBatchStageItems = computed(() => (
  selectedRequirementBatchItems.value.filter(canBatchSetRequirementStage)
));
const skippedRequirementBatchStageItems = computed(() => (
  selectedRequirementBatchItems.value.filter((item) => !canBatchSetRequirementStage(item))
));
const selectedRequirementBatchIdValues = computed(() => [...selectedRequirementBatchIds.value]);
const disabledRequirementBatchIdValues = computed(() => (
  requirementBatchVisibleItems.value
    .filter((item) => !canSelectRequirementForBatch(item))
    .map((item) => Number(item.id))
));
const allVisibleRequirementsSelected = computed(() => (
  requirementBatchSelectableItems.value.length > 0
  && requirementBatchSelectableItems.value.every(
    (item) => selectedRequirementBatchIds.value.has(Number(item.id)),
  )
));
const requirementBatchApplyDisabled = computed(() => {
  const hasPriority = Boolean(requirementBatchPriorityValue.value);
  const hasApplicableStage = Boolean(
    canUseRequirementBatchStage.value
    && requirementBatchStageValue.value
    && selectedRequirementBatchStageItems.value.length,
  );
  return (
    requirementBatchSaving.value
    || Boolean(requirementBatchConfirmation.value)
    || !selectedRequirementBatchItems.value.length
    || (!hasPriority && !hasApplicableStage)
  );
});
const requirementBatchStageSelectionMessage = computed(() => {
  if (!selectedRequirementBatchIds.value.size) return "";
  const eligibleCount = selectedRequirementBatchStageItems.value.length;
  const skippedCount = skippedRequirementBatchStageItems.value.length;
  if (!eligibleCount) return "当前选择中没有可设置阶段的硬件需求";
  if (skippedCount) return `可设置 ${eligibleCount} 条，另有 ${skippedCount} 条不符合阶段流转条件`;
  return "";
});
const requirementBatchConfirmationFocusSelector = "[data-ai-action='requirement.bulk-update.apply']";

watch(
  () => requirementBatchVisibleItems.value.map((item) => Number(item.id)).join(","),
  () => {
    if (!requirementBatchMode.value) return;
    selectedRequirementBatchIds.value = pruneRequirementBatchSelection(
      selectedRequirementBatchIds.value,
      requirementBatchVisibleItems.value.map((item) => item.id),
    );
  },
);
const archiveScopeAncestorExpandedIds = computed(() => (
  requirementMindMapArchiveScopeAncestorIds(productDirectoryScope.value)
));
const expandedProductNodeIds = computed(() => [...manualExpandedProductNodeIds.value]);

function restoreArchiveScopeExpansion() {
  manualExpandedProductNodeIds.value = new Set(archiveScopeAncestorExpandedIds.value);
}

watch(
  () => [productDirectorySelectedKey.value, mindMapProductSource.value],
  restoreArchiveScopeExpansion,
  { immediate: true },
);

function collectArchiveScopeNodeIds(tree) {
  const ids = new Set();
  tree.forEach((domain) => {
    ids.add(domain.key);
    (domain.categoriesA || []).forEach((categoryA) => {
      ids.add(categoryA.key);
      (categoryA.categoriesB || []).forEach((categoryB) => {
        ids.add(categoryB.key);
        for (const leaf of new Set([...(categoryB.levelFourOptions || []),
          ...(categoryB.items || []).map((item) => item.levelFour),
          ...(categoryB.products || []).map((item) => item.levelFour)].filter(Boolean))) {
          ids.add(requirementMindMapBranchKey("level-four", [domain.name, categoryA.name, categoryB.name, leaf]));
        }
        (categoryB.products || []).forEach((product) => ids.add(product.key));
      });
    });
  });
  return ids;
}

const visibleArchiveScopeNodeIds = computed(() => collectArchiveScopeNodeIds(searchedProductTree.value));
watch(
  () => [
    mindMapProductSource.value,
    mindMapFilterSignature.value,
    selectedRequirementScope.value?.id || "",
    visibleArchiveScopeNodeIds.value,
  ],
  ([source, filterSignature, selectedScopeId, visibleIds]) => {
    if (
      source === REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE
      && filterSignature
      && selectedScopeId
      && !visibleIds.has(selectedScopeId)
    ) selectRequirementScope(null);
  },
  { flush: "post" },
);

function createDraft(values = {}) {
  const draftValues = { ...values };
  delete draftValues.score;
  return {
    id: "",
    title: "",
    customer: "",
    productScopeLevel: "product",
    productSource: "archive",
    productArchiveId: null,
    customTreeId: null,
    customScopeNodeId: null,
    productPath: [],
    productDomain: "",
    productCategoryA: "",
    productCategoryB: "",
    levelFour: "",
    product: "",
    productKingdeeCode: "",
    requirementType: "",
    ownerUserId: "",
    owner: "",
    priority: defaults.requirement.priority || "",
    stage: defaults.requirement.stage || "",
    submitDate: todayDateString(),
    targetMonth: UNPLANNED_DEVELOPMENT_PERIOD,
    description: "",
    expectedOutcome: "",
    ...draftValues,
  };
}

function serializeDetailDraft(values = {}) {
  const fields = [
    "title",
    "productSource",
    "productScopeLevel",
    "productArchiveId",
    "customTreeId",
    "customScopeNodeId",
    "productDomain",
    "productCategoryA",
    "productCategoryB",
    "levelFour",
    "requirementType",
    "priority",
    "stage",
    "targetMonth",
    "ownerUserId",
    "owner",
    "description",
    "expectedOutcome",
  ];
  return JSON.stringify(fields.map((field) => [field, String(values[field] ?? "")]));
}

function todayDateString() {
  const date = new Date();
  const pad = (value) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function resetFilters(updateHistory = true) {
  requirementMindMapNavigationEpoch += 1;
  if (mindMapContentEnabled.value) mindMapContent.value = "all";
  if (!detailOnly && activeView.value === "self-made") {
    applyProductSeriesDirectoryDefault();
  } else {
    Object.assign(archiveDirectoryScope, { domain: "", categoryA: "", categoryB: "", levelFour: "", productId: null });
    customDirectoryNodeId.value = null;
  }
  resetRequirementDimensionFilters();
  filters.search = "";
  if (updateHistory !== false) updateRequirementViewUrl(activeView.value);
  nextTick(() => mindMapCanvas.value?.fitView?.());
}

function rememberArchiveMindMapViewport(viewport) {
  const zoom = Number(viewport?.zoom);
  if (!Number.isFinite(zoom) || zoom <= 0) return;
  archiveMindMapViewport.value = {
    x: Number(viewport?.x) || 0,
    y: Number(viewport?.y) || 0,
    zoom,
  };
}

function changeProductScope(draft, level, value) {
  if (level === "levelFour") {
    Object.assign(draft, { levelFour: value || "", productScopeLevel: value ? "levelFour" : "categoryB",
      productArchiveId: null, product: "", productKingdeeCode: "", productPath: [] });
    return;
  }
  const next = resolveProductScopeChange(draft, level, value);
  let scopeLevel = {
    domain: "productDomain",
    categoryA: "categoryA",
    categoryB: "categoryB",
    product: "product",
  }[level];
  if (level === "domain") Object.assign(next, {
    productArchiveId: null,
    productCategoryA: "",
    productCategoryB: "",
    levelFour: "",
    product: "",
    productKingdeeCode: "",
  });
  if (level === "categoryA") Object.assign(next, {
    productArchiveId: null,
    productCategoryB: "",
    levelFour: "",
    product: "",
    productKingdeeCode: "",
  });
  if (level === "categoryB") Object.assign(next, {
    productArchiveId: null,
    product: "",
    productKingdeeCode: "",
  });
  if (level === "categoryA" && !next.productCategoryA) scopeLevel = "productDomain";
  if (level === "categoryB" && !next.productCategoryB) {
    scopeLevel = next.productCategoryA ? "categoryA" : "productDomain";
  }
  Object.assign(draft, next, { levelFour: level === "product" ? next.levelFour || "" : "", productScopeLevel: scopeLevel, productPath: [] });
}

function changeNewRequirementProductScope(level, value) {
  changeProductScope(newDraft, level, value);
}

function changeNewRequirementProduct(value) {
  if (String(value || "")) {
    changeProductScope(newDraft, "product", value);
    return;
  }
  Object.assign(newDraft, {
    productScopeLevel: newDraft.levelFour ? "levelFour" : "categoryB",
    productArchiveId: null,
    product: "",
    productKingdeeCode: "",
  });
}

function isRequirementScopeComplete(draft) {
  const level = draft?.productScopeLevel || "product";
  if (draft?.productSource === "custom") {
    return ["customDomain", "customDirectory", "customProduct"].includes(level)
      && Number(draft?.customTreeId)
      && Number(draft?.customScopeNodeId);
  }
  return Boolean(draft?.productDomain)
    && (level === "productDomain" || Boolean(draft?.productCategoryA))
    && (level !== "levelFour" || Boolean(draft?.levelFour))
    && (!["categoryB", "levelFour", "product"].includes(level) || Boolean(draft?.productCategoryB))
    && (level !== "product" || Number(draft?.productArchiveId));
}

const selectedRequirementScopeReady = computed(() => (
  isRequirementScopeComplete(selectedRequirementScope.value)
));

function productSelectionReady(draft) {
  if (draft?.productSource !== "custom" && productError.value) {
    notify(`产品档案不可用：${productError.value}`);
    return false;
  }
  if (!isRequirementScopeComplete(draft)) {
    notify("请选择完整且有效的硬件需求归属");
    return false;
  }
  return true;
}

function upsertCustomTree(tree) {
  if (!tree?.id) return;
  const index = customTreeOptions.value.findIndex((item) => Number(item.id) === Number(tree.id));
  if (index >= 0) customTreeOptions.value.splice(index, 1, tree);
  else customTreeOptions.value.push(tree);
}

function archiveScopeChanged(next) {
  return ["domain", "categoryA", "categoryB", "levelFour", "productId"]
    .some((key) => String(archiveDirectoryScope[key] ?? "") !== String(next[key] ?? ""));
}

function reconcileProductDirectoryScope({ replace = false } = {}) {
  let changed = false;
  if (mindMapProductSource.value === REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE) {
    // A delayed or failed catalog request must not discard a restored scope.
    if (!productInitialLoaded.value) return false;
    const normalized = normalizeArchiveDirectoryScope(
      productDirectoryScope.value,
      archiveDirectoryTree.value,
    );
    if (archiveScopeChanged(normalized)) {
      Object.assign(archiveDirectoryScope, {
        domain: normalized.domain,
        categoryA: normalized.categoryA,
        categoryB: normalized.categoryB,
        levelFour: normalized.levelFour || "",
        productId: normalized.productId,
      });
      changed = true;
    }
  } else {
    const tree = selectedCustomDirectoryTree.value;
    if (!tree) return false;
    const normalizedNodeId = normalizeCustomDirectoryNodeId(
      tree,
      requirements.value,
      customDirectoryNodeId.value,
    );
    if (Number(customDirectoryNodeId.value) !== Number(normalizedNodeId)) {
      customDirectoryNodeId.value = normalizedNodeId;
      changed = true;
    }
  }
  if (changed || replace) updateRequirementViewUrl(activeView.value || "product", { replace: true });
  return changed;
}

async function loadCustomTreeDetail(treeId, { force = false } = {}) {
  const normalizedId = Number(treeId) || null;
  if (!normalizedId) return null;
  if (customTreeDetailRequests.has(normalizedId)) {
    return customTreeDetailRequests.get(normalizedId);
  }
  if (!force && customTreeDetailCache.has(normalizedId)) {
    customTreeDetailErrors.delete(normalizedId);
    return customTreeDetailCache.get(normalizedId);
  }
  customTreeDetailLoadingIds.add(normalizedId);
  customTreeDetailErrors.delete(normalizedId);
  const readRevision = customTreeReadRevision;
  const request = (async () => {
    try {
      const tree = await getCustomProductTree(normalizedId);
      if (readRevision !== customTreeReadRevision) return null;
      customTreeDetailCache.set(normalizedId, tree);
      customTreeDetailErrors.delete(normalizedId);
      if (
        mindMapProductSource.value === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
        && Number(customTreeId.value) === normalizedId
      ) {
        reconcileProductDirectoryScope({ replace: true });
      }
      return tree;
    } catch (requestError) {
      if (readRevision !== customTreeReadRevision) return null;
      customTreeDetailErrors.set(
        normalizedId,
        toErrorMessage(requestError, "产品目录详情加载失败"),
      );
      if (
        Number(requestError?.status) === 404
        && mindMapProductSource.value === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
        && Number(customTreeId.value) === normalizedId
      ) {
        customTreeDetailCache.delete(normalizedId);
        directCustomTree.value = null;
        changeMindMapProductSource(REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE, { updateHistory: false });
        updateRequirementViewUrl(activeView.value || "product", { replace: true });
      }
      return null;
    }
  })();
  customTreeDetailRequests.set(normalizedId, request);
  try {
    return await request;
  } finally {
    if (customTreeDetailRequests.get(normalizedId) === request) {
      customTreeDetailRequests.delete(normalizedId);
      customTreeDetailLoadingIds.delete(normalizedId);
    }
  }
}

async function ensureSelectedCustomTreeDetail({ force = false } = {}) {
  if (mindMapProductSource.value !== REQUIREMENT_MIND_MAP_CUSTOM_SOURCE) return null;
  return loadCustomTreeDetail(customTreeId.value, { force });
}

function retryProductDirectoryTree(treeId) {
  return loadCustomTreeDetail(treeId, { force: true });
}

async function reconcileCustomTreeNavigation({ replace = true } = {}) {
  if (
    mindMapProductSource.value !== REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
    || !customTreeNavigationLoaded.value
  ) return;
  const navigationEpoch = requirementMindMapNavigationEpoch;
  const requestedTreeId = Number(customTreeId.value) || null;
  const stillCurrent = () => navigationEpoch === requirementMindMapNavigationEpoch
    && mindMapProductSource.value === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
    && Number(customTreeId.value) === requestedTreeId;
  if (!requestedTreeId) {
    const firstTree = customTreeOptions.value[0] || null;
    if (firstTree) {
      changeMindMapProductSource(REQUIREMENT_MIND_MAP_CUSTOM_SOURCE, {
        updateHistory: false,
        treeId: firstTree.id,
      });
    } else {
      changeMindMapProductSource(REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE, { updateHistory: false });
    }
    updateRequirementViewUrl(activeView.value || "product", { replace });
    return;
  }

  const listedTree = customTreeOptions.value.find((tree) => Number(tree.id) === requestedTreeId);
  if (listedTree) {
    directCustomTree.value = null;
    await ensureSelectedCustomTreeDetail();
    if (!stillCurrent()) return;
    reconcileProductDirectoryScope({ replace });
    return;
  }
  if (
    Number(directCustomTree.value?.id) === requestedTreeId
    && customProductTreeMatchesType(directCustomTree.value, CUSTOM_PRODUCT_TREE_TYPE_HARDWARE)
  ) {
    await ensureSelectedCustomTreeDetail();
    if (!stillCurrent()) return;
    reconcileProductDirectoryScope({ replace });
    return;
  }

  const requestId = ++customTreeResolutionRequestId;
  const historicalTree = await loadCustomTreeDetail(requestedTreeId);
  if (requestId !== customTreeResolutionRequestId || !stillCurrent()) return;
  if (customProductTreeMatchesType(historicalTree, CUSTOM_PRODUCT_TREE_TYPE_HARDWARE)) {
    directCustomTree.value = historicalTree;
    reconcileProductDirectoryScope({ replace });
    return;
  }
  customTreeDetailCache.delete(requestedTreeId);
  directCustomTree.value = null;
  customDirectoryNodeId.value = null;
  const firstTree = customTreeOptions.value[0] || null;
  if (firstTree) {
    changeMindMapProductSource(REQUIREMENT_MIND_MAP_CUSTOM_SOURCE, {
      updateHistory: false,
      treeId: firstTree.id,
    });
  } else {
    changeMindMapProductSource(REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE, { updateHistory: false });
  }
  updateRequirementViewUrl(activeView.value || "product", { replace });
}

async function loadCustomTreeNavigation({ reconcile = true } = {}) {
  const requestId = ++customTreeNavigationRequestId;
  customTreeNavigationLoading.value = true;
  customTreeNavigationError.value = "";
  try {
    const trees = await listCustomProductTrees({
      includeInactive: canManageRequirements.value ? "true" : "false",
      productType: CUSTOM_PRODUCT_TREE_TYPE_HARDWARE,
    });
    if (requestId !== customTreeNavigationRequestId) return false;
    customTreeOptions.value = trees;
    customTreeNavigationLoaded.value = true;
    if (reconcile) await reconcileCustomTreeNavigation({ replace: true });
    return true;
  } catch (requestError) {
    if (requestId !== customTreeNavigationRequestId) return false;
    customTreeNavigationError.value = toErrorMessage(requestError, "产品目录树导航加载失败");
    return false;
  } finally {
    if (requestId === customTreeNavigationRequestId) customTreeNavigationLoading.value = false;
  }
}

async function loadCustomTreeChoices() {
  if (customTreeChoiceLoading.value) return;
  customTreeChoiceLoading.value = true;
  customTreeChoiceError.value = "";
  try {
    const loaded = await loadCustomTreeNavigation();
    if (!loaded) customTreeChoiceError.value = customTreeNavigationError.value;
  } finally {
    customTreeChoiceLoading.value = false;
  }
}

async function loadDetailCustomTree(treeId = detailDraft.customTreeId) {
  const loadEpoch = ++detailCustomTreeLoadEpoch;
  const normalizedTreeId = Number(treeId) || null;
  detailCustomTreeChoiceLoading.value = true;
  detailCustomTreeChoiceError.value = "";
  try {
    const trees = await listCustomProductTrees({
      includeInactive: canManageRequirements.value ? "true" : "false",
      ...(canChooseDetailCrossTypeProduct.value ? {} : { productType: CUSTOM_PRODUCT_TREE_TYPE_HARDWARE }),
    });
    if (loadEpoch !== detailCustomTreeLoadEpoch) return false;
    detailCustomTreeOptions.value = trees;
    const tree = normalizedTreeId
      ? await loadCustomTreeDetail(normalizedTreeId)
      : null;
    if (loadEpoch !== detailCustomTreeLoadEpoch) return false;
    detailCustomTreeChoice.value = tree;
    if (normalizedTreeId && !tree) {
      throw new Error(customTreeDetailErrors.get(normalizedTreeId) || "自定义产品树节点加载失败");
    }
    return true;
  } catch (error) {
    detailCustomTreeChoiceError.value = toErrorMessage(error, "自定义产品树节点加载失败");
    return false;
  } finally {
    if (loadEpoch === detailCustomTreeLoadEpoch) detailCustomTreeChoiceLoading.value = false;
  }
}

function resetDetailProductEditor() {
  detailCustomTreeLoadEpoch += 1;
  detailCustomTreeChoice.value = null;
  detailCustomTreeChoiceLoading.value = false;
  detailCustomTreeChoiceError.value = "";
  detailCustomTreeOptions.value = [];
  detailProductStageResetConfirmed.value = false;
  pendingDetailProductTransfer = null;
}

function initializeDetailProductEditor() {
  resetDetailProductEditor();
  if (detailDraft.productSource === "custom") void loadDetailCustomTree(detailDraft.customTreeId);
}

function changeDetailProductOwnership(selection) {
  if (saving.value || !selection.transfer) return;
  // Invalidate the previous tree loader before applying the tree selected here.
  detailCustomTreeLoadEpoch += 1;
  detailCustomTreeChoiceLoading.value = false;
  detailCustomTreeChoiceError.value = "";
  detailCustomTreeChoice.value = selection.tree;
  if (!selection.changed) {
    Object.assign(detailDraft, withRequirementProductScope(detailDraft, createDraft(selectedRequirement.value)));
  } else {
    const { scope, transfer, tree, product } = selection;
    const node = tree?.nodes?.find((item) => Number(item.id) === Number(scope.nodeId));
    Object.assign(detailDraft, {
      productArchiveId: null,
      customTreeId: null,
      customScopeNodeId: null,
      productDomain: "",
      productCategoryA: "",
      productCategoryB: "",
      levelFour: "",
      productPath: [],
      product: "",
      productKingdeeCode: "",
      ...transfer.payload,
      ...(tree ? {
        customTreeId: Number(tree.id),
        productPath: node.path,
        product: node.kind === "product" ? node.name : "",
        productKingdeeCode: node.kind === "product" ? node.internalCode : "",
      } : {
        product: product?.name || "",
        productKingdeeCode: product?.kingdeeCode || "",
      }),
    });
  }
  detailFormError.value = "";
}











async function changeNewRequirementProductSource(source) {
  if (newRequirementProductLocked.value || saving.value) return;
  Object.assign(newDraft, createDraft({
    ...newDraft,
    productSource: source,
    productScopeLevel: source === "custom" ? "customDomain" : "product",
    productArchiveId: null,
    customTreeId: null,
    customScopeNodeId: null,
    productDomain: "",
    productCategoryA: "",
    productCategoryB: "",
    levelFour: "",
    product: "",
    productKingdeeCode: "",
    productPath: [],
  }));
  customTreeChoice.value = null;
  if (source === "custom") await loadCustomTreeChoices();
}

async function changeNewRequirementCustomTree(value) {
  const treeId = Number(value);
  Object.assign(newDraft, {
    customTreeId: treeId || null,
    customScopeNodeId: null,
    productPath: [],
    product: "",
    productKingdeeCode: "",
  });
  customTreeChoice.value = null;
  if (!treeId) return;
  customTreeChoiceLoading.value = true;
  customTreeChoiceError.value = "";
  try {
    const tree = await getCustomProductTree(treeId);
    if (!customProductTreeMatchesType(tree, CUSTOM_PRODUCT_TREE_TYPE_HARDWARE)) {
      Object.assign(newDraft, { customTreeId: null, customScopeNodeId: null });
      throw new Error("该产品目录树已不再用于硬件需求，请重新选择");
    }
    customTreeChoice.value = tree;
  } catch (error) {
    customTreeChoiceError.value = toErrorMessage(error, "自定义产品树节点加载失败");
  } finally {
    customTreeChoiceLoading.value = false;
  }
}

function changeNewRequirementCustomNode(value) {
  const node = customTreeChoice.value?.nodes?.find((item) => Number(item.id) === Number(value));
  if (!node) {
    Object.assign(newDraft, { customScopeNodeId: null, productPath: [], product: "", productKingdeeCode: "" });
    return;
  }
  Object.assign(newDraft, {
    productSource: "custom",
    customTreeId: Number(customTreeChoice.value.id),
    customScopeNodeId: Number(node.id),
    productScopeLevel: node.kind === "domain" ? "customDomain" : node.kind === "product" ? "customProduct" : "customDirectory",
    productPath: node.path,
    product: node.kind === "product" ? node.name : "",
    productKingdeeCode: node.kind === "product" ? node.internalCode : "",
  });
}

function selectRequirementScope(scope, event = null) {
  const previousScopeId = selectedRequirementScope.value?.id || "";
  selectedRequirementScope.value = scope;
  if (
    !scope
    && previousScopeId
    && newRequirementProductLocked.value
    && newRequirementLockedScopeId.value === previousScopeId
  ) {
    newRequirementProductLocked.value = false;
    newRequirementLockedProductSnapshot.value = null;
    newRequirementLockedScopeId.value = "";
    newRequirementProductPathIds.value = [];
    Object.assign(newDraft, {
      productScopeLevel: "product",
      productSource: "archive",
      productArchiveId: null,
      customTreeId: null,
      customScopeNodeId: null,
      productPath: [],
      productDomain: "",
      productCategoryA: "",
      productCategoryB: "",
      levelFour: "",
      product: "",
      productKingdeeCode: "",
    });
  }
  if (event?.currentTarget) newRequirementTrigger.value = event.currentTarget;
}

function updateRequirementViewUrl(view, { replace = false } = {}) {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  url.search = buildRequirementDirectorySearch(url.search, {
    view,
    ...productDirectoryScope.value,
  });
  if (view === "product" && mindMapContent.value !== "all") {
    url.searchParams.set("mindMapContent", mindMapContent.value);
  } else {
    url.searchParams.delete("mindMapContent");
  }
  const historyState = {
    ...(window.history.state || {}),
    devManagementRequirementView: view,
  };
  if (productSeriesReturnScope) {
    historyState.devManagementRequirementSharedDirectoryScope = { ...productSeriesReturnScope };
  } else {
    delete historyState.devManagementRequirementSharedDirectoryScope;
  }
  window.history[replace ? "replaceState" : "pushState"](historyState, "", url);
}

function changeMindMapContent(value) {
  mindMapContent.value = normalizeRequirementMindMapContent(value);
  updateRequirementViewUrl(activeView.value);
}

function defaultRequirementView() {
  return displayRequirementViews.value[0]?.id || "product";
}

function isStandardRequirementView(view) {
  return displayRequirementViews.value.some((item) => item.id === view);
}

function clearCustomRequirementSelection() {
  selectedRequirementScope.value = null;
  Object.keys(customTreeUiState.selected || {}).forEach((treeId) => {
    customTreeUiState.selected[treeId] = "";
  });
}

function applyProductSeriesDirectoryDefault() {
  clearCustomRequirementSelection();
  mindMapProductSource.value = REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE;
  customTreeId.value = null;
  customDirectoryNodeId.value = null;
  const requested = createProductDirectoryScope({ domain: SELF_MADE_DOMAIN });
  const scope = productInitialLoaded.value
    ? normalizeArchiveDirectoryScope(requested, archiveDirectoryTree.value)
    : requested;
  Object.assign(archiveDirectoryScope, {
    domain: scope.domain,
    categoryA: scope.categoryA,
    categoryB: scope.categoryB,
    levelFour: scope.levelFour || "",
    productId: scope.productId,
  });
}

function changeRequirementView(view, { updateHistory = true } = {}) {
  if (!isStandardRequirementView(view)) return;
  const resetSeriesDirectory = !detailOnly && view === "self-made";
  if (activeView.value === view && !resetSeriesDirectory) return;
  requirementMindMapNavigationEpoch += 1;
  if (activeView.value === "product" && showingCustomMindMap.value) clearCustomRequirementSelection();
  if (resetSeriesDirectory && !productSeriesReturnScope) {
    productSeriesReturnScope = activeView.value === "self-made"
      ? createProductDirectoryScope()
      : { ...productDirectoryScope.value };
  }
  const restoreSeriesDirectory = activeView.value === "self-made"
    && view !== "self-made"
    && Boolean(productSeriesReturnScope);
  if (restoreSeriesDirectory) {
    const scope = productSeriesReturnScope;
    productSeriesReturnScope = null;
    mindMapProductSource.value = scope.source;
    customTreeId.value = scope.treeId;
    customDirectoryNodeId.value = scope.nodeId;
    Object.assign(archiveDirectoryScope, {
      domain: scope.domain,
      categoryA: scope.categoryA,
      categoryB: scope.categoryB,
      levelFour: scope.levelFour || "",
      productId: scope.productId,
    });
  }
  activeView.value = view;
  selectedRequirementScope.value = null;
  if (resetSeriesDirectory) applyProductSeriesDirectoryDefault();
  if (updateHistory) updateRequirementViewUrl(view);
  if (restoreSeriesDirectory) {
    if (mindMapProductSource.value === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE) {
      void reconcileCustomTreeNavigation();
    } else {
      reconcileProductDirectoryScope();
    }
  }
}

function changeMindMapProductSource(source, { updateHistory = true, treeId } = {}) {
  const normalizedSource = source === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
    ? REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
    : REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE;
  const sourceChanged = mindMapProductSource.value !== normalizedSource;
  const hasTreeOverride = treeId !== undefined;
  const nextTreeId = hasTreeOverride ? Number(treeId) || null : customTreeId.value;
  const treeChanged = normalizedSource === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
    && hasTreeOverride
    && nextTreeId !== customTreeId.value;
  if (!sourceChanged && !treeChanged) return;

  requirementMindMapNavigationEpoch += 1;
  clearCustomRequirementSelection();
  mindMapProductSource.value = normalizedSource;
  Object.assign(archiveDirectoryScope, { domain: "", categoryA: "", categoryB: "", levelFour: "", productId: null });
  customDirectoryNodeId.value = null;
  if (normalizedSource === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE) {
    customTreeId.value = hasTreeOverride
      ? nextTreeId
      : sourceChanged ? null : customTreeId.value;
  }
  if (updateHistory) updateRequirementViewUrl(activeView.value || "product");
  if (normalizedSource === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE) {
    void ensureSelectedCustomTreeDetail();
  }
}

function openCustomProductTree(treeId) {
  const id = Number(treeId);
  if (detailOnly || !canManageRequirements.value || !Number.isInteger(id) || id < 1) return;
  changeRequirementView("product", { updateHistory: false });
  changeMindMapProductSource(REQUIREMENT_MIND_MAP_CUSTOM_SOURCE, { updateHistory: false, treeId: id });
  customDirectoryNodeId.value = null;
  updateRequirementViewUrl("product", { replace: true });
  void loadCustomTreeNavigation();
  void ensureSelectedCustomTreeDetail({ force: true });
}

function openProductCatalog() {
  if (detailOnly || !canManageRequirements.value) return;
  changeRequirementView("product", { updateHistory: false });
  changeMindMapProductSource(REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE, { updateHistory: false });
  Object.assign(archiveDirectoryScope, { domain: "", categoryA: "", categoryB: "", levelFour: "", productId: null });
  selectedRequirementScope.value = null;
  updateRequirementViewUrl("product", { replace: true });
}

function selectProductDirectoryFilter(scope) {
  const next = createProductDirectoryScope(scope);
  if (next.source === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE && !next.treeId) return;
  requirementMindMapNavigationEpoch += 1;
  const sourceChanged = mindMapProductSource.value !== next.source;
  const treeChanged = next.source === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
    && Number(customTreeId.value) !== Number(next.treeId);
  if (sourceChanged || treeChanged) clearCustomRequirementSelection();
  mindMapProductSource.value = next.source;
  customTreeId.value = next.source === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE ? next.treeId : null;
  customDirectoryNodeId.value = next.source === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
    ? next.nodeId
    : null;
  Object.assign(archiveDirectoryScope, {
    domain: next.domain,
    categoryA: next.categoryA,
    categoryB: next.categoryB,
    levelFour: next.levelFour || "",
    productId: next.productId,
  });
  updateRequirementViewUrl(activeView.value || "product");
  if (next.source === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE) {
    void ensureSelectedCustomTreeDetail();
  }
}

function handleCustomTreeUpdated(tree) {
  if (!tree?.id) return;
  if (!customProductTreeMatchesType(tree, CUSTOM_PRODUCT_TREE_TYPE_HARDWARE)) {
    customTreeOptions.value = customTreeOptions.value
      .filter((item) => Number(item.id) !== Number(tree.id));
    customTreeDetailCache.delete(Number(tree.id));
    if (Number(customTreeId.value) === Number(tree.id)) void reconcileCustomTreeNavigation();
    return;
  }
  upsertCustomTree(tree);
  if (Array.isArray(tree?.nodes)) {
    customTreeDetailCache.set(Number(tree.id), tree);
    customTreeDetailErrors.delete(Number(tree.id));
  }
  if (Number(directCustomTree.value?.id) === Number(tree?.id)) directCustomTree.value = tree;
  void loadCustomTreeNavigation({ reconcile: false });
}

function handleCustomTreeDetailUpdated(tree) {
  if (!tree?.id) return;
  customTreeDetailCache.set(Number(tree.id), tree);
  customTreeDetailErrors.delete(Number(tree.id));
  reconcileProductDirectoryScope({ replace: true });
}

function handleCustomTreeDetailInvalidated(treeId) {
  const normalizedId = Number(treeId) || null;
  if (!normalizedId) return;
  customTreeDetailCache.delete(normalizedId);
  customTreeDetailErrors.delete(normalizedId);
  if (Number(directCustomTree.value?.id) === normalizedId) directCustomTree.value = null;
}

function handleCustomTreeDeleted(treeId) {
  customTreeOptions.value = customTreeOptions.value
    .filter((tree) => Number(tree.id) !== Number(treeId));
  if (Number(directCustomTree.value?.id) === Number(treeId)) directCustomTree.value = null;
  delete customTreeUiState.expanded?.[treeId];
  delete customTreeUiState.selected?.[treeId];
  delete customTreeUiState.viewports?.[treeId];
  customTreeDetailCache.delete(Number(treeId));
  customTreeDetailErrors.delete(Number(treeId));
  customTreeDetailLoadingIds.delete(Number(treeId));
  customDirectoryNodeId.value = null;
  changeMindMapProductSource(REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE, { updateHistory: false });
  updateRequirementViewUrl(activeView.value || "product", { replace: true });
  void loadCustomTreeNavigation({ reconcile: false });
}

function handleCustomTreeUnavailable(treeId) {
  customTreeDetailCache.delete(Number(treeId));
  if (
    mindMapProductSource.value !== REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
    || Number(customTreeId.value) !== Number(treeId)
  ) return;
  void loadCustomTreeNavigation();
}

function handleRequirementViewPopState(event) {
  requirementMindMapNavigationEpoch += 1;
  const navigation = parseRequirementDirectoryNavigation(window.location.search);
  const historyView = event?.state?.devManagementRequirementView;
  const nextView = isStandardRequirementView(navigation.view)
    ? navigation.view
    : isStandardRequirementView(historyView) ? historyView : defaultRequirementView();
  productSeriesReturnScope = !detailOnly
    && nextView === "self-made"
    ? createProductDirectoryScope(event?.state?.devManagementRequirementSharedDirectoryScope)
    : null;
  activeView.value = nextView;
  if (nextView === "product") mindMapContent.value = readRequirementMindMapContent(window.location.search);
  selectedRequirementScope.value = null;
  mindMapProductSource.value = navigation.source;
  customTreeId.value = navigation.source === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
    ? navigation.treeId
    : null;
  customDirectoryNodeId.value = navigation.nodeId;
  Object.assign(archiveDirectoryScope, {
    domain: navigation.domain,
    categoryA: navigation.categoryA,
    categoryB: navigation.categoryB,
    levelFour: navigation.levelFour || "",
    productId: navigation.productId,
  });
  if (navigation.source === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE) {
    void reconcileCustomTreeNavigation({ replace: true });
  } else {
    reconcileProductDirectoryScope({ replace: navigation.needsNormalization });
  }
}

async function retryProductCatalog() {
  try {
    await requirementCatalog.reload();
  } catch (error) {
    notify(toErrorMessage(error, "产品档案加载失败"));
  }
}

function formatCatalogTime(value) {
  if (!value) return "尚未生成快照";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}



function requirementStage(item) {
  return String(item?.stage || "");
}

function planningFieldMissing(label) {
  if (selectedMallPending.value && !mallApprovalValidationRequested.value) return false;
  return detailMissingPlanningFields.value.includes(label);
}

function planningFieldsFor(item) {
  return missingRequirementPlanningFields(item, {
    requirementTypes: requirementTypeOptions,
    priorities: priorityOptions.slice(1),
  });
}

function canBatchSetRequirementStage(item) {
  if (!canManageRequirement(item) || !canReviewRequirements.value) return false;
  if (item?.stageControlled) return false;
  const stage = requirementStage(item);
  const validStages = new Set([
    requirementWorkflow.pendingReviewStage,
    ...(requirementWorkflow.manuallyTransitionableStages || []),
  ].filter(Boolean));
  if (!validStages.has(stage)) return false;
  if (
    stage === requirementWorkflow.pendingReviewStage
    && (
      item?.originApp === "maijie-mall"
      || planningFieldsFor(item).length > 0
      || requirementBatchStageValue.value === requirementWorkflow.discussionStage
    )
  ) return false;
  return true;
}

function canSelectRequirementForBatch(item) {
  return Boolean(item) && canEditRequirement(item);
}

function clearRequirementBatchFeedback() {
  requirementBatchError.value = "";
  requirementBatchMessage.value = "";
}

function enterRequirementBatchMode() {
  if (!canUseRequirementBatchOperations.value || requirementBatchSaving.value) return;
  requirementBatchMode.value = true;
  requirementBatchPriorityValue.value = "";
  requirementBatchStageValue.value = "";
  selectedRequirementBatchIds.value = new Set();
  requirementBatchConfirmation.value = null;
  clearRequirementBatchFeedback();
}

function exitRequirementBatchMode() {
  if (requirementBatchSaving.value) return;
  requirementBatchMode.value = false;
  requirementBatchPriorityValue.value = "";
  requirementBatchStageValue.value = "";
  selectedRequirementBatchIds.value = new Set();
  requirementBatchConfirmation.value = null;
  clearRequirementBatchFeedback();
}

function toggleRequirementBatchMode() {
  if (requirementBatchMode.value) exitRequirementBatchMode();
  else enterRequirementBatchMode();
}

function setRequirementBatchSelected(item, selected) {
  if (!requirementBatchMode.value || !canSelectRequirementForBatch(item)) return;
  selectedRequirementBatchIds.value = toggleRequirementBatchSelection(
    selectedRequirementBatchIds.value,
    item.id,
    selected,
  );
  clearRequirementBatchFeedback();
}

function handleRequirementBatchCheckbox(item, event) {
  setRequirementBatchSelected(item, Boolean(event?.target?.checked));
}

function toggleAllVisibleRequirementBatchItems() {
  if (requirementBatchSaving.value) return;
  selectedRequirementBatchIds.value = allVisibleRequirementsSelected.value
    ? new Set()
    : new Set(requirementBatchSelectableItems.value.map((item) => Number(item.id)));
  clearRequirementBatchFeedback();
}

function requestRequirementBatchUpdate() {
  if (requirementBatchApplyDisabled.value) return;
  clearRequirementBatchFeedback();
  try {
    const stage = canUseRequirementBatchStage.value
      ? requirementBatchStageValue.value
      : "";
    requirementBatchConfirmation.value = buildRequirementBatchConfirmation({
      selectedIds: selectedRequirementBatchItems.value.map((item) => item.id),
      priority: requirementBatchPriorityValue.value,
      stage,
      stageRequirementIds: selectedRequirementBatchStageItems.value.map((item) => item.id),
      skippedIds: stage
        ? skippedRequirementBatchStageItems.value.map((item) => item.id)
        : [],
    });
  } catch (error) {
    requirementBatchError.value = toErrorMessage(error, "无法准备批量操作");
  }
}

function cancelRequirementBatchUpdate() {
  if (requirementBatchSaving.value) return;
  requirementBatchConfirmation.value = null;
}

async function applyRequirementBatchUpdate() {
  const confirmation = requirementBatchConfirmation.value;
  if (!confirmation || requirementBatchSaving.value) return;
  requirementBatchSaving.value = true;
  clearRequirementBatchFeedback();
  try {
    const items = await bulkUpdateRequirements(confirmation.payload);
    items.forEach((item) => replaceRequirementInState(item.id, item));
    requirementBatchMessage.value = requirementBatchSuccessMessage(confirmation);
    selectedRequirementBatchIds.value = pruneRequirementBatchSelection(
      requirementBatchSelectionAfterSuccess(confirmation),
      requirementBatchVisibleItems.value.map((item) => item.id),
    );
    const nextTargets = requirementBatchTargetsAfterSuccess(confirmation, {
      priority: requirementBatchPriorityValue.value,
      stage: requirementBatchStageValue.value,
    });
    requirementBatchPriorityValue.value = nextTargets.priority;
    requirementBatchStageValue.value = nextTargets.stage;
    requirementBatchConfirmation.value = null;
    notify(requirementBatchMessage.value);
  } catch (error) {
    requirementBatchError.value = toErrorMessage(error, "批量更新硬件需求失败");
  } finally {
    requirementBatchSaving.value = false;
  }
}

function clearPendingPlanningTransition() {
  pendingPlanningDialogOpen.value = false;
  pendingPlanningTransition.value = null;
  detailFormError.value = "";
}

function requestPendingPlanningCompletion(item, targetStage, trigger, missingFields = planningFieldsFor(item)) {
  pendingPlanningTransition.value = {
    requirementId: item.id,
    targetStage,
    trigger: trigger || null,
    missingFields,
  };
  pendingPlanningDialogOpen.value = true;
}

function cancelPendingPlanningCompletion() {
  clearPendingPlanningTransition();
}

async function openPendingPlanningEditor() {
  const pending = pendingPlanningTransition.value;
  if (!pending) return;
  const item = requirements.value.find(
    (requirement) => String(requirement.id) === String(pending.requirementId),
  );
  pendingPlanningDialogOpen.value = false;
  if (!item) {
    clearPendingPlanningTransition();
    notify("该硬件需求已不存在，请刷新后重试");
    return;
  }
  openDetail(item, { currentTarget: pending.trigger });
  startDetailEdit({ preservePlanningTransition: true });
  detailDraft.stage = pending.targetStage;
  detailFormError.value = pendingRequirementFieldsMessage(
    pending.targetStage,
    planningFieldsFor(detailDraft),
  );
  await nextTick();
  await nextTick();
  document.querySelector(".product-detail-drawer [aria-invalid='true']")?.focus?.();
}

function recoverPendingPlanningTransition(item, targetStage, error, trigger = null) {
  const missingFields = planningFieldsFor(item);
  requestPendingPlanningCompletion(
    item,
    targetStage,
    trigger,
    missingFields.length ? missingFields : missingRequirementPlanningFieldsFromError(error),
  );
}

function isRequirementTerminal(item) {
  return requirementStage(item) === "已完成";
}

function requirementLaneKey(item, view = activeView.value) {
  if (view === "priority") return item?.priority || "";
  if (view === "month") return isUnplannedDevelopmentPeriod(item?.targetMonth) ? UNPLANNED_DEVELOPMENT_PERIOD : item.targetMonth;
  if (view === "stage") return requirementStage(item);
  if (view === "type") {
    return requirementTypeOptions.includes(item?.requirementType)
      ? item.requirementType
      : REQUIREMENT_OTHER_TYPE_LANE;
  }
  return "";
}

function requirementLanePending(item) {
  return pendingRequirementLaneIds.value.has(String(item?.id));
}

function canDragRequirementCard(item) {
  return !requirementBatchMode.value && !requirementLanePending(item) && canDragRequirementForView({
    view: activeView.value,
    finePointer: finePointerDragEnabled.value,
    canEdit: canEditRequirement(item),
    canManage: canManageRequirement(item),
    canReview: canReviewRequirements.value,
    stage: requirementStage(item),
  });
}

function setRequirementLanePending(requirementId, pending) {
  const key = String(requirementId);
  const next = new Set(pendingRequirementLaneIds.value);
  if (pending) next.add(key);
  else next.delete(key);
  pendingRequirementLaneIds.value = next;
}

function replaceRequirementInState(requirementId, item) {
  if (item?.recordKind === "software") {
    handleClassifiedHardwareResult(item, item.sourceId ?? requirementId);
    return;
  }
  const key = String(requirementId);
  if (reviewedRequirementOverrides.has(key) && item.stage === requirementWorkflow.pendingReviewStage) {
    item = reviewedRequirementOverrides.get(key);
    if (!item) return;
  }
  const sourceRequirements = state.value.requirements || [];
  if (sourceRequirements.some((entry) => String(entry.id) === key)) {
    state.value.requirements = sourceRequirements.map((entry) => (
      String(entry.id) === key ? item : entry
    ));
  }
  if (String(selectedRequirement.value?.id || "") === key) {
    detailLoadEpoch += 1;
    selectedRequirement.value = item;
    if (!drawerEditing.value) Object.assign(detailDraft, createDraft(item));
  }
}

function prependRequirementInState(item) {
  const sourceRequirements = state.value.requirements || [];
  state.value.requirements = [
    item,
    ...sourceRequirements.filter((entry) => String(entry.id) !== String(item.id)),
  ];
}

function handleClassifiedHardwareResult(item, sourceId) {
  if (item?.recordKind !== "software") return false;
  reviewedRequirementOverrides.set(String(sourceId), null);
  requirements.value = requirements.value.filter((entry) => String(entry.id) !== String(sourceId));
  const wasOpen = String(selectedRequirement.value?.id) === String(sourceId);
  if (wasOpen) closeDetail({ restoreFocus: false, emitClose: false });
  publishRequirementProductChange({ sourceKind: "hardware", sourceId, kind: "software", id: item.id, item, converted: true });
  if (wasOpen) nextTick(() => openDetail(item));
  notify("需求已按产品档案关联归为软件需求");
  return true;
}

function syncFinePointerDrag(event) {
  finePointerDragEnabled.value = Boolean(event?.matches ?? finePointerMediaQuery?.matches);
}

function setupFinePointerDrag() {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
  finePointerMediaQuery = window.matchMedia(REQUIREMENT_FINE_POINTER_QUERY);
  syncFinePointerDrag(finePointerMediaQuery);
  if (typeof finePointerMediaQuery.addEventListener === "function") {
    finePointerMediaQuery.addEventListener("change", syncFinePointerDrag);
  } else {
    finePointerMediaQuery.addListener?.(syncFinePointerDrag);
  }
}

function teardownFinePointerDrag() {
  if (typeof finePointerMediaQuery?.removeEventListener === "function") {
    finePointerMediaQuery.removeEventListener("change", syncFinePointerDrag);
  } else {
    finePointerMediaQuery?.removeListener?.(syncFinePointerDrag);
  }
  finePointerMediaQuery = null;
}

function stopMonthBoardAutoScroll() {
  monthAutoScrollDelta = 0;
  if (monthAutoScrollFrame !== null && typeof window !== "undefined") {
    window.cancelAnimationFrame(monthAutoScrollFrame);
  }
  monthAutoScrollFrame = null;
}

function runMonthBoardAutoScroll() {
  const board = requirementMonthLayout.value?.getHorizontalScrollElement() || dimensionBoard.value;
  if (!board || !monthAutoScrollDelta || typeof window === "undefined") {
    monthAutoScrollFrame = null;
    return;
  }
  const previousLeft = board.scrollLeft;
  board.scrollLeft = Math.max(0, Math.min(
    board.scrollWidth - board.clientWidth,
    previousLeft + monthAutoScrollDelta,
  ));
  if (board.scrollLeft === previousLeft) {
    stopMonthBoardAutoScroll();
    return;
  }
  monthAutoScrollFrame = window.requestAnimationFrame(runMonthBoardAutoScroll);
}

function updateMonthBoardAutoScroll(clientX) {
  if (activeView.value !== "month" || !dimensionBoard.value) {
    stopMonthBoardAutoScroll();
    return;
  }
  const nextDelta = horizontalEdgeScrollDelta(
    clientX,
    monthBoardScrollableBounds(clientX),
  );
  if (nextDelta === monthAutoScrollDelta) return;
  stopMonthBoardAutoScroll();
  monthAutoScrollDelta = nextDelta;
  if (monthAutoScrollDelta && typeof window !== "undefined") {
    monthAutoScrollFrame = window.requestAnimationFrame(runMonthBoardAutoScroll);
  }
}

function monthBoardScrollableBounds(clientX) {
  const scrollElement = requirementMonthLayout.value?.getHorizontalScrollElement();
  if (scrollElement) {
    const bounds = scrollElement.getBoundingClientRect();
    return clientX < bounds.left || clientX > bounds.right ? null : bounds;
  }
  const bounds = dimensionBoard.value.getBoundingClientRect();
  const fixedLane = dimensionBoard.value.querySelector(".is-unplanned-month");
  if (!fixedLane) return bounds;
  const left = fixedLane.getBoundingClientRect().right;
  return clientX <= left ? null : { left, right: bounds.right };
}

watch([activeView, () => props.active], stopMonthBoardAutoScroll);

function clearRequirementDragState() {
  draggedRequirementId.value = "";
  draggedRequirementOriginLane.value = "";
  activeRequirementDropLane.value = "";
  draggedRequirementSnapshot = null;
  draggedRequirementTrigger = null;
  stopMonthBoardAutoScroll();
}

function suppressRequirementClick(requirementId) {
  suppressRequirementClickId = String(requirementId || "");
  if (suppressRequirementClickTimer !== null && typeof window !== "undefined") {
    window.clearTimeout(suppressRequirementClickTimer);
  }
  if (typeof window !== "undefined") {
    suppressRequirementClickTimer = window.setTimeout(() => {
      suppressRequirementClickId = "";
      suppressRequirementClickTimer = null;
    }, 150);
  }
}

function openRequirementCard(item, event) {
  if (suppressRequirementClickId === String(item?.id)) {
    event?.preventDefault?.();
    suppressRequirementClickId = "";
    return;
  }
  if (requirementBatchMode.value) {
    setRequirementBatchSelected(
      item,
      !selectedRequirementBatchIds.value.has(Number(item?.id)),
    );
    return;
  }
  openDetail(item, event);
}

function startRequirementDrag(item, event) {
  if (!canDragRequirementCard(item)) {
    event.preventDefault();
    return;
  }
  draggedRequirementId.value = String(item.id);
  draggedRequirementOriginLane.value = requirementLaneKey(item);
  draggedRequirementSnapshot = { ...item };
  draggedRequirementTrigger = event.currentTarget || null;
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", String(item.id));
  }
}

function requirementLaneAcceptsDrop(laneKey) {
  if (
    activeView.value === "stage"
    && draggedRequirementSnapshot?.originApp === "maijie-mall"
    && draggedRequirementSnapshot?.stage === requirementWorkflow.pendingReviewStage
    && laneKey !== requirementWorkflow.unscheduledStage
  ) return false;
  return Boolean(
    draggedRequirementId.value
    && (
      activeView.value !== "month"
      || isSelectableDevelopmentPeriod(laneKey, currentRequirementPeriod.value)
    )
    && canDropRequirementInLane(
      activeView.value,
      draggedRequirementOriginLane.value,
      laneKey,
    )
    && requirementLaneMutation(activeView.value, laneKey, requirementWorkflow),
  );
}

function dragRequirementOverLane(laneKey, event) {
  if (!requirementLaneAcceptsDrop(laneKey)) {
    if (activeRequirementDropLane.value === laneKey) activeRequirementDropLane.value = "";
    stopMonthBoardAutoScroll();
    return;
  }
  event.preventDefault();
  if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
  activeRequirementDropLane.value = laneKey;
  updateMonthBoardAutoScroll(event.clientX);
}

function leaveRequirementLane(laneKey, event) {
  if (event.currentTarget?.contains(event.relatedTarget)) return;
  if (activeRequirementDropLane.value === laneKey) activeRequirementDropLane.value = "";
  stopMonthBoardAutoScroll();
}

function endRequirementDrag() {
  if (draggedRequirementId.value) suppressRequirementClick(draggedRequirementId.value);
  clearRequirementDragState();
}

async function dropRequirementInLane(laneKey, event) {
  if (!requirementLaneAcceptsDrop(laneKey)) return;
  event.preventDefault();
  const requirementId = draggedRequirementId.value;
  const view = activeView.value;
  const original = draggedRequirementSnapshot
    || requirements.value.find((item) => String(item.id) === requirementId);
  const trigger = draggedRequirementTrigger;
  const mutation = requirementLaneMutation(view, laneKey, requirementWorkflow);
  suppressRequirementClick(requirementId);
  clearRequirementDragState();
  if (!original || !mutation || requirementLanePending(original)) return;

  if (
    mutation.kind === "stage"
    && original.originApp === "maijie-mall"
    && requirementStage(original) === requirementWorkflow.pendingReviewStage
  ) {
    openDetail(original, { currentTarget: trigger });
    startMallApproval();
    return;
  }

  if (
    mutation.kind === "stage"
    && requirementStage(original) === requirementWorkflow.pendingReviewStage
  ) {
    const missingFields = planningFieldsFor(original);
    if (missingFields.length) {
      requestPendingPlanningCompletion(original, mutation.value, trigger, missingFields);
      return;
    }
  }

  setRequirementLanePending(requirementId, true);
  replaceRequirementInState(requirementId, { ...original, [mutation.field]: mutation.value });
  try {
    let item;
    if (mutation.kind === "priority") {
      item = await updateRequirementPriority(requirementId, mutation.value);
    } else if (mutation.kind === "month") {
      item = await updateRequirementMonth(requirementId, mutation.value);
    } else if (mutation.kind === "type") {
      item = await updateRequirementType(requirementId, mutation.value);
    } else {
      item = await transitionRequirement(requirementId, { stage: mutation.value });
    }
    replaceRequirementInState(requirementId, item);
    expandRequirementLaneItemSection(view, laneKey, item);
  } catch (error) {
    replaceRequirementInState(requirementId, original);
    if (
      mutation.kind === "stage"
      && error?.code === REQUIREMENT_PENDING_FIELDS_ERROR_CODE
    ) {
      recoverPendingPlanningTransition(original, mutation.value, error, trigger);
    } else {
      notify(toErrorMessage(error, "硬件需求分栏更新失败，已恢复原状态"));
    }
  } finally {
    setRequirementLanePending(requirementId, false);
  }
}

function requirementCreator(item) {
  return resolveRequirementCreatorDisplay(
    item,
    employeeById(item?.createdByUserId),
  );
}

function requirementProjects(item) {
  if (!item) return [];
  const explicitProjects = Array.isArray(item.projects) ? item.projects : [];
  if (explicitProjects.length) return explicitProjects;

  return state.value.projects
    .filter((project) => (project.requirementIds || []).some((id) => String(id) === String(item.id)))
    .map((project) => ({
      id: project.id,
      projectNo: project.projectNo || project.id,
      name: project.name,
      projectType: project.projectType || project.type,
      status: project.status,
      owner: project.owner,
      relationType: "承接",
    }));
}

function toggleProductNode(key) {
  if (!key) return;
  const next = new Set(manualExpandedProductNodeIds.value);
  if (next.has(key)) next.delete(key);
  else next.add(key);
  manualExpandedProductNodeIds.value = next;
}

function resetMindMapOverview() {
  restoreArchiveScopeExpansion();
  nextTick(() => mindMapCanvas.value?.fitView?.());
}

function archiveRequirementNodeIds(item) {
  const domain = String(item?.productDomain || "").trim();
  const categoryA = String(item?.productCategoryA || "").trim();
  const categoryB = String(item?.productCategoryB || "").trim();
  if (!domain) return [];
  const ids = [requirementMindMapBranchKey("domain", [domain])];
  if (item.productScopeLevel === "productDomain" || !categoryA) return ids;
  ids.push(requirementMindMapBranchKey("category-a", [domain, categoryA]));
  if (item.productScopeLevel === "categoryA" || !categoryB) return ids;
  ids.push(requirementMindMapBranchKey("category-b", [domain, categoryA, categoryB]));
  if (item.levelFour) ids.push(requirementMindMapBranchKey("level-four", [domain, categoryA, categoryB, item.levelFour]));
  if (
    item.productScopeLevel === "product"
    && Number(item.productArchiveId)
    && String(item.product || "").trim()
  ) {
    ids.push(requirementMindMapBranchKey("product", [
      domain,
      categoryA,
      categoryB,
      `${Number(item.productArchiveId)}:${String(item.product).trim()}`,
    ]));
  }
  return ids.filter(Boolean);
}

function requirementScopeFromItem(item) {
  if (item?.productSource === "custom") {
    return {
      id: `custom:${Number(item.customScopeNodeId)}`,
      productSource: "custom",
      productScopeLevel: item.productScopeLevel,
      customTreeId: Number(item.customTreeId),
      customScopeNodeId: Number(item.customScopeNodeId),
      productPath: item.productPath || [],
      product: item.product || "",
      productKingdeeCode: item.productKingdeeCode || "",
    };
  }
  const nodeIds = archiveRequirementNodeIds(item);
  return {
    id: nodeIds.at(-1) || "",
    productSource: "archive",
    productScopeLevel: item?.productScopeLevel,
    productArchiveId: item?.productArchiveId,
    productDomain: item?.productDomain || "",
    productCategoryA: item?.productCategoryA || "",
    productCategoryB: item?.productCategoryB || "",
    levelFour: item?.levelFour || "",
    product: item?.product || "",
    productKingdeeCode: item?.productKingdeeCode || "",
  };
}

function requirementMindMapNavigationNotice(result) {
  if (result === "navigation-error") {
    return "硬件需求已保存，但目标产品树加载失败，请在思维导图中重试";
  }
  if (result === "navigation-timeout") {
    return "硬件需求已保存，但画布定位超时，请在思维导图中手动查看";
  }
  if (result === "hidden") return "硬件需求已移动，但当前筛选下不可见";
  return "";
}

function requirementMindMapNavigationCurrent(epoch, source, treeId = null) {
  if (
    epoch !== requirementMindMapNavigationEpoch
    || !props.active
    || activeView.value !== "product"
    || mindMapProductSource.value !== source
  ) return false;
  if (source === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE) {
    return Number(customTreeId.value) === Number(treeId) && customDirectoryNodeId.value === null;
  }
  return !archiveDirectoryScope.domain
    && !archiveDirectoryScope.categoryA
    && !archiveDirectoryScope.categoryB
    && archiveDirectoryScope.productId === null;
}

function requirementRevealNavigationResult(result) {
  if (result === "timeout") return "navigation-timeout";
  return result ? "revealed" : "hidden";
}

async function syncRequirementMindMapAfterScopeChange(item, epoch) {
  if (
    epoch !== requirementMindMapNavigationEpoch
    || !props.active
    || activeView.value !== "product"
  ) return "cancelled";
  requirementDetailReturnRequirementId.value = String(item.id);
  const nextScope = requirementScopeFromItem(item);
  clearCustomRequirementSelection();

  if (item.productSource === "custom") {
    const treeId = Number(item.customTreeId) || null;
    const nodeId = Number(item.customScopeNodeId) || null;
    mindMapProductSource.value = REQUIREMENT_MIND_MAP_CUSTOM_SOURCE;
    customTreeId.value = treeId;
    customDirectoryNodeId.value = null;
    Object.assign(archiveDirectoryScope, {
      domain: "", categoryA: "", categoryB: "", levelFour: "", productId: null,
    });
    const expanded = (item.productPath || [])
      .map((entry) => Number(entry?.id))
      .filter((id) => Number.isInteger(id) && id > 0)
      .map((id) => `custom:${id}`);
    customTreeUiState.expanded ||= {};
    customTreeUiState.selected ||= {};
    customTreeUiState.expanded[treeId] = [...new Set([
      ...(customTreeUiState.expanded[treeId] || []),
      ...expanded,
    ])];
    customTreeUiState.selected[treeId] = `custom:${nodeId}`;
    selectedRequirementScope.value = nextScope;
    updateRequirementViewUrl("product", { replace: true });
    const tree = await loadCustomTreeDetail(treeId);
    if (!requirementMindMapNavigationCurrent(
      epoch,
      REQUIREMENT_MIND_MAP_CUSTOM_SOURCE,
      treeId,
    )) return "cancelled";
    if (!tree || !customProductTreeMatchesType(tree, CUSTOM_PRODUCT_TREE_TYPE_HARDWARE)) {
      directCustomTree.value = null;
      return "navigation-error";
    }
    directCustomTree.value = tree;
    await nextTick();
    if (!requirementMindMapNavigationCurrent(
      epoch,
      REQUIREMENT_MIND_MAP_CUSTOM_SOURCE,
      treeId,
    )) return "cancelled";
    const revealed = await customTreeWorkspace.value?.revealRequirement?.(item.id);
    return requirementRevealNavigationResult(revealed);
  }

  mindMapProductSource.value = REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE;
  customTreeId.value = null;
  customDirectoryNodeId.value = null;
  Object.assign(archiveDirectoryScope, {
    domain: "", categoryA: "", categoryB: "", levelFour: "", productId: null,
  });
  selectedRequirementScope.value = nextScope;
  updateRequirementViewUrl("product", { replace: true });
  await nextTick();
  manualExpandedProductNodeIds.value = new Set([
    ...manualExpandedProductNodeIds.value,
    ...archiveRequirementNodeIds(item),
  ]);
  await nextTick();
  if (!requirementMindMapNavigationCurrent(
    epoch,
    REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE,
  )) return "cancelled";
  const revealed = await mindMapCanvas.value?.revealRequirement?.(item.id);
  return requirementRevealNavigationResult(revealed);
}

function scheduleRequirementMindMapAfterScopeChange(item) {
  const epoch = ++requirementMindMapNavigationEpoch;
  if (!props.active || activeView.value !== "product") return;

  let timeoutId = null;
  const timeout = new Promise((resolve) => {
    timeoutId = window.setTimeout(
      () => resolve("navigation-timeout"),
      REQUIREMENT_MIND_MAP_NAVIGATION_TIMEOUT_MS,
    );
  });
  void Promise.race([
    syncRequirementMindMapAfterScopeChange(item, epoch).catch(() => "navigation-error"),
    timeout,
  ]).then((result) => {
    if (timeoutId !== null) window.clearTimeout(timeoutId);
    if (
      epoch !== requirementMindMapNavigationEpoch
      || !props.active
      || activeView.value !== "product"
    ) return;
    if (result === "navigation-timeout") requirementMindMapNavigationEpoch += 1;
    const message = requirementMindMapNavigationNotice(result);
    if (message) notify(message);
  });
}

function focusRequirementMindMapCard(requirementId) {
  if (!requirementId || activeView.value !== "product") return false;
  return mindMapProductSource.value === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
    ? customTreeWorkspace.value?.focusRequirement?.(requirementId) ?? false
    : mindMapCanvas.value?.focusRequirement?.(requirementId) ?? false;
}

function openDetail(item, event = null) {
  if (rejectDialogOpen.value) {
    if (saving.value) return;
    closeRejectDialog({ restoreFocus: false });
  }
  if (item?.recordKind === "software" || item?.isReadOnlySoftwareRequirement) {
    softwareDetailTrigger = event?.currentTarget || document.activeElement;
    softwareDetailState.value = { softwareDefects: [{ ...item, isReadOnlySoftwareRequirement: false }], projects: state.value.projects };
    softwareDetailId.value = item.id;
    return;
  }
  const loadEpoch = ++detailLoadEpoch;
  requirementDetailTrigger.value = event?.currentTarget || null;
  requirementDetailReturnRequirementId.value = "";
  selectedRequirement.value = item;
  detailDrawerOpen.value = true;
  drawerEditing.value = false;
  mallApprovalValidationRequested.value = false;
  deleteConfirmOpen.value = false;
  pendingProjectUnlinkIds.value = [];
  Object.assign(detailDraft, createDraft(item));
  getRequirement(item.id).then((detail) => {
    if (selectedRequirement.value?.id !== item.id || loadEpoch !== detailLoadEpoch) return;
    if (drawerEditing.value && selectedMallPending.value
      && detail.stage !== requirementWorkflow.pendingReviewStage) {
      applyLatestMallRequirement(detail);
      return;
    }
    const preserveDraft = detailEditDirty.value;
    replaceRequirementInState(item.id, detail);
    selectedRequirement.value = detail;
    if (!drawerEditing.value || !preserveDraft) {
      Object.assign(detailDraft, createDraft(detail));
      if (drawerEditing.value) detailEditSnapshot.value = serializeDetailDraft(detailDraft);
    }
  }).catch((error) => {
    notify(toErrorMessage(error, "硬件需求详情加载失败"));
  });
}

function openRequirementDetail(target) {
  const candidate = target && typeof target === "object" ? target : { id: target };
  if (candidate.id === undefined || candidate.id === null || String(candidate.id).trim() === "") return;
  const local = requirements.value.find((item) => String(item.id) === String(candidate.id));
  openDetail(local || candidate);
}

function closeDetail(options = {}) {
  detailLoadEpoch += 1;
  detailCloseFocusTarget = requirementDetailTrigger.value;
  detailCloseReturnRequirementId = requirementDetailReturnRequirementId.value;
  detailCloseRestoreFocus = options?.restoreFocus !== false;
  detailCloseEmit = detailOnly && options?.emitClose !== false;
  detailDrawerOpen.value = false;
  closeRejectDialog({ restoreFocus: false });
  drawerEditing.value = false;
  mallApprovalValidationRequested.value = false;
  deleteConfirmOpen.value = false;
  directProcessOpen.value = false;
  directProcessTargetStage.value = "";
  directProcessError.value = "";
  pendingProjectUnlinkIds.value = [];
  resetDetailProductEditor();
  detailEditSnapshot.value = "";
  editExitDialogOpen.value = false;
  pendingEditExit = null;
  clearPendingPlanningTransition();
  finishCloseConvertProject();
}

function finishCloseDetail() {
  if (detailDrawerOpen.value) return;
  selectedRequirement.value = null;
  const focusTarget = detailCloseFocusTarget;
  const returnRequirementId = detailCloseReturnRequirementId;
  const restoreFocus = detailCloseRestoreFocus;
  const shouldEmit = detailCloseEmit;
  detailCloseFocusTarget = null;
  detailCloseReturnRequirementId = "";
  detailCloseRestoreFocus = true;
  detailCloseEmit = false;
  requirementDetailTrigger.value = null;
  requirementDetailReturnRequirementId.value = "";
  if (restoreFocus) nextTick(() => {
    if (focusTarget?.isConnected) focusTarget.focus?.();
    else if (focusRequirementMindMapCard(returnRequirementId)) return;
    else document.querySelector('.product-view-tabs [aria-selected="true"]')?.focus?.();
  });
  if (shouldEmit) emit("close-detail");
}

function resetSharedDetail() {
  closeDetail({ restoreFocus: false, emitClose: false });
}

function openSharedRequirement(requirementId) {
  if (!detailOnly || !requirementId) return;
  if (String(selectedRequirement.value?.id || "") === String(requirementId)) {
    detailDrawerOpen.value = true;
    return;
  }
  const requirement = requirements.value.find((item) => String(item.id) === String(requirementId));
  if (requirement) openDetail(requirement);
}

watch(
  [() => props.detailRequirementId, () => state.value.requirements],
  ([requirementId]) => {
    if (!detailOnly) return;
    if (!requirementId) {
      resetSharedDetail();
      return;
    }
    openSharedRequirement(requirementId);
  },
  { immediate: true },
);

function editExitCopy(mode, options = {}) {
  if (mode === "cancel") {
    return {
      title: "保存后退出编辑？",
      message: "当前硬件需求有未保存的修改。保存后退出编辑，或不保存并撤销本次修改。",
    };
  }
  if (mode === "close") {
    return {
      title: "关闭前保存硬件需求？",
      message: "当前硬件需求有未保存的修改。保存后关闭硬件需求详情，或不保存并直接关闭。",
    };
  }
  return {
    title: options.title || "离开前保存硬件需求？",
    message: options.message || "当前硬件需求有未保存的修改。保存后离开硬件需求，或不保存并直接离开。",
  };
}

function completeEditExit(mode, action) {
  if (mode === "cancel") {
    cancelDetailEdit();
    return;
  }
  closeDetail({ restoreFocus: mode !== "leave" });
  if (mode === "leave" && typeof action === "function") action();
}

function requestEditExit(mode, action = null, options = {}) {
  if (saving.value || editExitDialogOpen.value) return false;
  if (!detailEditDirty.value) {
    completeEditExit(mode, action);
    return true;
  }
  const copy = editExitCopy(mode, options);
  pendingEditExit = { mode, action };
  editExitDialogTitle.value = copy.title;
  editExitDialogMessage.value = copy.message;
  editExitDialogOpen.value = true;
  return true;
}

function requestCloseDetail() {
  if (rejectDialogOpen.value) return;
  requestEditExit("close");
}

function handleDetailBackdropClick() {
  if (drawerEditing.value || deleteConfirmOpen.value || rejectDialogOpen.value) return;
  requestCloseDetail();
}

function requestCancelDetailEdit() {
  requestEditExit("cancel");
}

function continueDetailEditing() {
  editExitDialogOpen.value = false;
  pendingEditExit = null;
}

function discardDetailChanges() {
  const pending = pendingEditExit;
  editExitDialogOpen.value = false;
  pendingEditExit = null;
  if (pending) completeEditExit(pending.mode, pending.action);
}

async function saveDetailAndContinue() {
  const pending = pendingEditExit;
  editExitDialogOpen.value = false;
  pendingEditExit = null;
  if (!pending || !await saveDetail()) return;
  if (pending.mode === "close") closeDetail();
  if (pending.mode === "leave") {
    closeDetail({ restoreFocus: false });
    if (typeof pending.action === "function") pending.action();
  }
}

function requestLeave(action, options = {}) {
  if (softwareDetailId.value) return softwareDetailRef.value?.requestLeave?.(() => { softwareDetailId.value = ""; action?.(); }, options) ?? false;
  if (rejectDialogOpen.value) {
    if (saving.value) return false;
    closeRejectDialog();
  }
  if (pendingPlanningDialogOpen.value) {
    cancelPendingPlanningCompletion();
    if (typeof action === "function") nextTick(action);
    return true;
  }
  if (conversionProjectDialogRef.value?.hasPendingChanges?.()) {
    return conversionProjectDialogRef.value.requestLeave?.(action) ?? false;
  }
  if (newRequirementDirty.value) {
    pendingNewRequirementLeaveAction = action;
    closeNewRequirement();
    return true;
  }
  if (convertProjectDirty.value) {
    pendingConvertProjectLeaveAction = action;
    closeConvertProject();
    return true;
  }
  if (customTreeWorkspace.value?.hasPendingChanges?.()) {
    return customTreeWorkspace.value.requestLeave?.(action) ?? false;
  }
  return requestEditExit("leave", action, options);
}

function startDetailEdit({ preservePlanningTransition = false } = {}) {
  if (!canEditRequirement(selectedRequirement.value) || selectedMallPending.value) return;
  if (!preservePlanningTransition) clearPendingPlanningTransition();
  detailFormError.value = "";
  mallApprovalValidationRequested.value = false;
  Object.assign(detailDraft, createDraft(selectedRequirement.value));
  deleteConfirmOpen.value = false;
  pendingProjectUnlinkIds.value = [];
  detailEditSnapshot.value = serializeDetailDraft(detailDraft);
  drawerEditing.value = true;
  initializeDetailProductEditor();
}

function revealDetailMonth() {
  cancelDetailMonthReveal?.();
  const section = detailScheduleSection.value;
  const body = section?.closest(".product-drawer-body");
  if (!body) return;
  const bounds = section.getBoundingClientRect();
  const viewport = body.getBoundingClientRect();
  const start = body.scrollTop;
  const inset = parseFloat(getComputedStyle(body).paddingTop) || 0;
  const target = Math.max(0, Math.min(
    body.scrollHeight - body.clientHeight,
    start + bounds.top - viewport.top - inset,
  ));
  const durationToken = getComputedStyle(section).getPropertyValue("--dev-management-motion-drawer-duration").trim();
  // Production CSS may shorten 220ms to .22s; animation frames use milliseconds.
  const duration = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ? 0 : parseFloat(durationToken) * (durationToken.endsWith("ms") ? 1 : 1000);
  const openMonth = () => { void detailMonthSelect.value?.openMenu?.(); };
  if (!duration || Math.abs(target - start) < 1) {
    body.scrollTop = target;
    openMonth();
    return;
  }

  // Move only the form scroller; focusing early would jump straight to the field.
  let frame;
  const started = performance.now();
  const cancel = () => {
    window.cancelAnimationFrame(frame);
    for (const type of ["pointerdown", "wheel", "keydown"]) {
      document.removeEventListener(type, cancel, true);
    }
    if (cancelDetailMonthReveal === cancel) cancelDetailMonthReveal = null;
  };
  cancelDetailMonthReveal = cancel;
  for (const type of ["pointerdown", "wheel", "keydown"]) {
    document.addEventListener(type, cancel, { capture: true, passive: true });
  }
  const step = (now) => {
    const progress = Math.min(1, (now - started) / duration);
    const eased = 1 - (1 - progress) ** 3;
    body.scrollTop = start + (target - start) * eased;
    if (progress < 1) frame = window.requestAnimationFrame(step);
    else {
      cancel();
      openMonth();
    }
  };
  frame = window.requestAnimationFrame(step);
}

watch([
  detailDrawerOpen, drawerEditing, () => selectedRequirement.value?.id,
  () => props.active, commentDraftIdentity, saving,
], () => cancelDetailMonthReveal?.(), { flush: "sync" });

function startMallPendingEdit({ focusMonth = false } = {}) {
  if (!canEditSelectedMall.value || saving.value) return;
  const requirementId = String(selectedRequirement.value.id);
  const identity = commentDraftIdentity.value;
  clearPendingPlanningTransition();
  detailFormError.value = "";
  mallApprovalValidationRequested.value = false;
  Object.assign(detailDraft, createDraft(selectedRequirement.value));
  detailEditSnapshot.value = serializeDetailDraft(detailDraft);
  drawerEditing.value = true;
  initializeDetailProductEditor();
  nextTick(() => {
    if (!props.active || !detailDrawerOpen.value || !drawerEditing.value
      || String(selectedRequirement.value?.id) !== requirementId || commentDraftIdentity.value !== identity) return;
    if (focusMonth) revealDetailMonth();
    else detailTitleInput.value?.focus?.();
  });
}

function startMallApproval() {
  if (!canReviewSelectedMall.value || saving.value) return;
  startMallPendingEdit({ focusMonth: true });
}

function applyLatestMallRequirement(detail, message = "硬件需求阶段已变化，详情已刷新") {
  replaceRequirementInState(detail.id, detail);
  selectedRequirement.value = detail;
  Object.assign(detailDraft, createDraft(detail));
  detailEditSnapshot.value = "";
  detailFormError.value = "";
  mallApprovalValidationRequested.value = false;
  pendingProjectUnlinkIds.value = [];
  drawerEditing.value = false;
  resetDetailProductEditor();
  clearPendingPlanningTransition();
  notify(message);
}

function requestMallRejection(event) {
  if (drawerEditing.value && detailEditDirty.value) {
    mallApprovalValidationRequested.value = false;
    detailFormError.value = "请先保存或取消当前修改后再驳回";
    return;
  }
  openRejectDialog(event);
}

function openRejectDialog(event) {
  if (!canReviewSelectedMall.value || saving.value) return;
  rejectTrigger = event?.currentTarget || null;
  rejectReason.value = "";
  rejectError.value = "";
  rejectDialogOpen.value = true;
  nextTick(() => rejectReasonInput.value?.focus());
}

function closeRejectDialog({ restoreFocus = true } = {}) {
  if (saving.value || !rejectDialogOpen.value) return;
  rejectDialogOpen.value = false;
  rejectReason.value = "";
  rejectError.value = "";
  const trigger = rejectTrigger;
  rejectTrigger = null;
  if (restoreFocus && trigger?.isConnected) nextTick(() => trigger.focus());
}

function fillRejectQuickReply() {
  if (!rejectDialogOpen.value || saving.value) return;
  rejectReason.value = duplicateRequirementRejectionReason;
  rejectError.value = "";
  nextTick(() => rejectReasonInput.value?.focus());
}

function handleRejectDialogKeydown(event) {
  if (event.key === "Escape" && !saving.value) {
    event.preventDefault();
    event.stopPropagation();
    closeRejectDialog();
  }
  if (event.key !== "Tab") return;
  const elements = [...event.currentTarget.querySelectorAll("textarea:not([disabled]), button:not([disabled])")];
  const first = elements[0];
  const last = elements.at(-1);
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last?.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first?.focus();
  }
}

async function submitMallRejection() {
  const reason = rejectReason.value.trim();
  if (!canReviewSelectedMall.value || saving.value) return;
  if (!reason) {
    rejectError.value = "请填写驳回原因";
    rejectReasonInput.value?.focus();
    return;
  }
  rejectError.value = "";
  saving.value = true;
  const id = selectedRequirement.value.id;
  try {
    const item = await reviewMallRequirement(id, { decision: "reject", reason });
    saving.value = false;
    reviewedRequirementOverrides.set(String(id), null);
    selectedRequirement.value = item;
    Object.assign(detailDraft, createDraft(item));
    requirements.value = requirements.value.filter((entry) => String(entry.id) !== String(id));
    closeDetail();
    notify("硬件需求已驳回");
  } catch (error) {
    rejectError.value = toErrorMessage(error, "硬件需求驳回失败");
  } finally {
    saving.value = false;
  }
}

function projectPendingUnlink(projectId) {
  return pendingProjectUnlinkIds.value.some((id) => String(id) === String(projectId));
}

function toggleProjectUnlink(projectId) {
  const project = selectedRequirementProjects.value.find((item) => String(item.id) === String(projectId));
  if (!canUnlinkRequirementProject(project) || saving.value) return;
  if (projectPendingUnlink(projectId)) {
    pendingProjectUnlinkIds.value = pendingProjectUnlinkIds.value
      .filter((id) => String(id) !== String(projectId));
    return;
  }
  pendingProjectUnlinkIds.value = [...pendingProjectUnlinkIds.value, projectId];
}

async function applyPendingProjectUnlinks(requirementId) {
  const removedIds = [];
  const failedIds = [];
  let firstError = null;

  for (const projectId of pendingProjectUnlinkIds.value) {
    try {
      updateProjectState(await unlinkProjectRequirement(projectId, requirementId));
      removedIds.push(projectId);
    } catch (error) {
      failedIds.push(projectId);
      firstError ||= error;
    }
  }
  pendingProjectUnlinkIds.value = failedIds;
  return { removedIds, firstError };
}

async function approveMallRequirement({ approvalMode = "schedule" } = {}) {
  const title = detailDraft.title.trim();
  if (!selectedRequirement.value || !canReviewSelectedMall.value || saving.value || directProcessSaving.value) return false;
  if (!(drawerEditing.value && detailTargetsSoftware.value)
    && !requirementWorkflow.approvalModes?.includes(approvalMode)) {
    detailFormError.value = "当前服务尚未支持分开审核与排期，请在配套后端发布后重试";
    if (!drawerEditing.value) notify(detailFormError.value);
    return false;
  }
  const schedule = approvalMode === "schedule";
  mallApprovalValidationRequested.value = schedule;
  if (!title) {
    detailFormError.value = "请先填写硬件需求名称";
    if (!drawerEditing.value) notify(detailFormError.value);
    return false;
  }
  detailFormError.value = "";
  if (!isRequirementScopeComplete(detailDraft)) {
    detailFormError.value = "请选择完整且有效的产品归属";
    if (!drawerEditing.value) notify(detailFormError.value);
    return false;
  }
  if (schedule && detailMissingPlanningFields.value.length) {
    detailFormError.value = pendingRequirementFieldsMessage(
      requirementWorkflow.scheduledStage,
      detailMissingPlanningFields.value,
    );
    return false;
  }
  if (schedule && !editableDevelopmentPeriodOptions.value.some((option) => option.value === detailDraft.targetMonth)) {
    detailFormError.value = "请选择执行月份";
    return false;
  }
  if (drawerEditing.value && detailTargetsSoftware.value) return saveDetail({ approveReview: true });
  const productScopeChanged = detailProductScopeChanged.value;
  saving.value = true;
  try {
    const item = await reviewMallRequirement(selectedRequirement.value.id, {
      decision: "approve",
      approvalMode,
      ...(drawerEditing.value ? { ...detailDraft, title } : {}),
    });
    if (handleClassifiedHardwareResult(item, item.sourceId ?? selectedRequirement.value.id)) return true;
    reviewedRequirementOverrides.set(String(item.id), item);
    replaceRequirementInState(item.id, item);
    selectedRequirement.value = item;
    Object.assign(detailDraft, createDraft(item));
    detailEditSnapshot.value = serializeDetailDraft(detailDraft);
    pendingProjectUnlinkIds.value = [];
    mallApprovalValidationRequested.value = false;
    drawerEditing.value = false;
    resetDetailProductEditor();
    if (productScopeChanged) scheduleRequirementMindMapAfterScopeChange(item);
    notify(schedule ? "硬件需求已通过并加入排期" : "硬件需求已通过，进入未排期");
    await nextTick();
    scheduleRequirementButton.value?.focus({ preventScroll: true });
    return true;
  } catch (error) {
    if (error?.code === "MALL_REQUIREMENT_ALREADY_REVIEWED") {
      try {
        const latest = await getRequirement(selectedRequirement.value.id);
        applyLatestMallRequirement(latest);
        return false;
      } catch {
        // Preserve the review conflict below when the refresh also fails.
      }
    }
    detailFormError.value = toErrorMessage(error, "硬件需求通过失败");
    if (!drawerEditing.value) notify(detailFormError.value);
    return false;
  } finally {
    saving.value = false;
  }
}

async function saveDetailProductTransfer(item, transfer, { approveReview = false } = {}) {
  pendingDetailProductTransfer = {
    item,
    transfer,
    snapshot: serializeDetailDraft(detailDraft),
    confirmStageReset: detailProductStageResetConfirmed.value,
    approveReview,
  };
  try {
    const result = await changeRequirementProduct("hardware", item.id, {
      ...transfer.payload,
      expectedUpdatedAt: item.updatedAt,
      confirmStageReset: pendingDetailProductTransfer.confirmStageReset,
      ...(approveReview ? { approveReview: true } : {}),
    });
    handleProductChanged({ ...result, sourceKind: "hardware", sourceId: item.id });
    return true;
  } catch (error) {
    replaceRequirementInState(item.id, item);
    selectedRequirement.value = item;
    detailEditSnapshot.value = serializeDetailDraft(createDraft(item));
    detailFormError.value = `需求内容已保存，但${approveReview ? '审核通过及' : ''}产品归属更改失败：${toErrorMessage(error, "请重试")}`;
    return false;
  }
}

async function saveDetail({ approveReview = false } = {}) {
  const title = detailDraft.title.trim();
  if (!selectedRequirement.value || !canEditRequirement(selectedRequirement.value)) return false;
  if (!title) {
    detailFormError.value = "请先填写硬件需求名称";
    return false;
  }
  detailFormError.value = "";
  const productTransfer = detailProductTransfer.value;
  if (detailTargetsSoftware.value && (!canManageSelectedRequirement.value || !productTransfer)) {
    detailFormError.value = "请选择有效的软件产品域、目录或产品";
    return false;
  }
  if (detailMallSoftwareReviewRequired.value && !approveReview) {
    detailFormError.value = selectedMallPending.value
      ? "请点击“确认通过并转软件”，审核通过后才能转为软件需求"
      : "该商城需求已驳回，请重新提交并审核通过后再转为软件需求";
    return false;
  }
  if (detailProductStageResetRequired.value && !detailProductStageResetConfirmed.value && !approveReview) {
    detailFormError.value = "请确认转为软件需求后将阶段改为未排期";
    return false;
  }
  if (!isRequirementScopeComplete(detailDraft)) {
    detailFormError.value = "请选择完整且有效的产品归属";
    return false;
  }
  const savingMallPending = selectedMallPending.value;
  if (!savingMallPending && detailMissingPlanningFields.value.length) {
    detailFormError.value = pendingRequirementFieldsMessage(
      detailDraft.stage,
      detailMissingPlanningFields.value,
    );
    return false;
  }
  const pendingStage = requirementWorkflow.pendingReviewStage;
  if (
    !savingMallPending
    && canManageSelectedRequirement.value
    && (selectedRequirement.value.stage !== pendingStage || detailPlanningTransitionRequired.value)
    && !editableDevelopmentPeriodOptions.value.some((option) => option.value === detailDraft.targetMonth)
  ) {
    detailFormError.value = "请选择执行月份";
    return false;
  }
  if (saving.value) return false;
  const productScopeChanged = detailProductScopeChanged.value;
  saving.value = true;
  try {
    if (productTransfer && pendingDetailProductTransfer
      && String(pendingDetailProductTransfer.item.id) === String(selectedRequirement.value.id)
      && pendingProjectUnlinkIds.value.length === 0
      && pendingDetailProductTransfer.approveReview === approveReview
      && pendingDetailProductTransfer.snapshot === serializeDetailDraft(detailDraft)) {
      return await saveDetailProductTransfer(pendingDetailProductTransfer.item, pendingDetailProductTransfer.transfer, { approveReview });
    }
    const save = canManageSelectedRequirement.value ? updateRequirement : updateOwnRequirement;
    const requestedStage = detailDraft.stage;
    const stageChanged = !savingMallPending
      && canManageSelectedRequirement.value
      && requestedStage !== selectedRequirement.value.stage;
    const values = {
      ...detailDraft,
      title,
      description: sanitizeRequirementRichText(detailDraft.description, sanitizeRichHtml),
      expectedOutcome: sanitizeRequirementRichText(detailDraft.expectedOutcome, sanitizeRichHtml),
    };
    let item = await save(selectedRequirement.value.id, productTransfer
      ? withRequirementProductScope(values, createDraft(selectedRequirement.value))
      : values);
    if (stageChanged) {
      try {
        item = await transitionRequirement(item.id, { stage: requestedStage });
        if (handleClassifiedHardwareResult(item, item.sourceId ?? selectedRequirement.value.id)) return true;
      } catch (error) {
        replaceRequirementInState(item.id, item);
        selectedRequirement.value = item;
        const savedDraft = createDraft(item);
        Object.assign(detailDraft, productTransfer
          ? withRequirementProductScope(savedDraft, detailDraft) : savedDraft, { stage: requestedStage });
        detailEditSnapshot.value = serializeDetailDraft(savedDraft);
        if (productScopeChanged && !productTransfer) scheduleRequirementMindMapAfterScopeChange(item);
        if (error?.code === REQUIREMENT_PENDING_FIELDS_ERROR_CODE) {
          const missingFields = planningFieldsFor(detailDraft);
          detailFormError.value = pendingRequirementFieldsMessage(
            requestedStage,
            missingFields.length ? missingFields : missingRequirementPlanningFieldsFromError(error),
          );
          return false;
        }
        const message = toErrorMessage(error, "硬件需求信息已保存，但阶段更新失败");
        notify(message);
        detailFormError.value = message;
        return false;
      }
    }
    const { removedIds, firstError } = canManageSelectedRequirement.value
      ? await applyPendingProjectUnlinks(item.id)
      : { removedIds: [], firstError: null };
    if (removedIds.length) {
      try {
        item = await getRequirement(item.id);
      } catch {
        const removed = new Set(removedIds.map(String));
        item = {
          ...item,
          projects: (item.projects || []).filter((project) => !removed.has(String(project.id))),
        };
      }
    }
    if (productTransfer) {
      if (firstError) {
        replaceRequirementInState(item.id, item);
        selectedRequirement.value = item;
        detailEditSnapshot.value = serializeDetailDraft(createDraft(item));
        detailFormError.value = toErrorMessage(firstError, "需求内容已保存，请先重试取消项目关联，再更改产品归属");
        return false;
      }
      return await saveDetailProductTransfer(item, productTransfer, { approveReview });
    }
    replaceRequirementInState(item.id, item);
    selectedRequirement.value = item;
    Object.assign(detailDraft, createDraft(item));
    detailEditSnapshot.value = serializeDetailDraft(detailDraft);
    if (productScopeChanged) scheduleRequirementMindMapAfterScopeChange(item);
    if (firstError) {
      notify(toErrorMessage(firstError, "硬件需求已保存，但部分项目取消关联失败"));
      return false;
    }
    pendingProjectUnlinkIds.value = [];
    clearPendingPlanningTransition();
    mallApprovalValidationRequested.value = false;
    drawerEditing.value = false;
    resetDetailProductEditor();
    const stillMallPending = item.originApp === "maijie-mall"
      && item.stage === requirementWorkflow.pendingReviewStage;
    notify(savingMallPending && stillMallPending
      ? "需求修改已保存，仍为待审核"
      : "硬件需求信息已更新");
    return true;
  } catch (error) {
    detailFormError.value = toErrorMessage(error, "硬件需求保存失败");
    return false;
  } finally {
    saving.value = false;
  }
}

function cancelDetailEdit() {
  if (selectedRequirement.value) {
    Object.assign(detailDraft, createDraft(selectedRequirement.value));
  }
  pendingProjectUnlinkIds.value = [];
  detailEditSnapshot.value = "";
  mallApprovalValidationRequested.value = false;
  drawerEditing.value = false;
  resetDetailProductEditor();
  clearPendingPlanningTransition();
}

async function confirmDelete() {
  if (!selectedRequirement.value || !canManageSelectedRequirement.value) return;
  if (selectedRequirementAttachmentBusy.value) {
    notify("该硬件需求仍有附件正在上传，请先取消或等待上传完成");
    return;
  }
  if (saving.value) return;
  const deletedTitle = selectedRequirement.value.title;
  saving.value = true;
  try {
    await deleteRequirement(selectedRequirement.value.id);
    requirements.value = requirements.value.filter((item) => item.id !== selectedRequirement.value.id);
    closeDetail();
    notify(`${deletedTitle} 已删除`);
  } catch (error) {
    notify(toErrorMessage(error, "硬件需求删除失败"));
  } finally {
    saving.value = false;
  }
}

async function markScheduled() {
  if (!canScheduleSelectedRequirement.value || drawerEditing.value) return;
  if (!requirementWorkflow.scheduledStage) {
    notify("硬件需求工作流配置不可用，请重试");
    return;
  }
  if (selectedRequirement.value?.originApp === "maijie-mall" && planningFieldsFor(selectedRequirement.value).length) {
    requestPendingPlanningCompletion(selectedRequirement.value, requirementWorkflow.scheduledStage, scheduleRequirementButton.value);
    return;
  }
  await updateSelected({ stage: requirementWorkflow.scheduledStage });
}

async function joinDiscussion() {
  if (!canDiscussSelectedRequirement.value || drawerEditing.value) return;
  const item = await updateSelected(
    { stage: requirementWorkflow.discussionStage },
    { successMessage: "需求已进入待讨论" },
  );
  if (item?.stage === requirementWorkflow.discussionStage
    && String(selectedRequirement.value?.id) === String(item.id)) {
    await nextTick();
    scheduleRequirementButton.value?.focus({ preventScroll: true });
  }
}

function openDirectProcess() {
  if (
    !selectedRequirement.value
    || !canDirectProcessSelectedRequirement.value
    || saving.value
    || directProcessSaving.value
  ) return;
  directProcessTargetStage.value = "";
  directProcessError.value = "";
  directProcessOpen.value = true;
}

function closeDirectProcess() {
  if (directProcessSaving.value) return;
  directProcessOpen.value = false;
  directProcessTargetStage.value = "";
  directProcessError.value = "";
}

async function submitDirectProcess() {
  const requirement = selectedRequirement.value;
  const targetStage = directProcessTargetStage.value;
  if (
    !requirement
    || !canDirectProcessSelectedRequirement.value
    || !targetStage
    || targetStage === requirement.stage
    || directProcessSaving.value
  ) return;
  directProcessSaving.value = true;
  directProcessError.value = "";
  try {
    const item = await directProcessRequirement(requirement.id, targetStage);
    if (handleClassifiedHardwareResult(item, requirement.id)) return;
    reviewedRequirementOverrides.delete(String(item.id));
    replaceRequirementInState(item.id, item);
    if (String(selectedRequirement.value?.id) === String(item.id)) {
      selectedRequirement.value = item;
      Object.assign(detailDraft, createDraft(item));
    }
    directProcessOpen.value = false;
    directProcessTargetStage.value = "";
    if (item.stage === requirementWorkflow.rejectedStage) {
      requirements.value = requirements.value.filter((entry) => String(entry.id) !== String(item.id));
      closeDetail();
    }
    notify(`硬件需求阶段已直接处理为${item.stage}`);
  } catch (error) {
    directProcessError.value = toErrorMessage(error, "硬件需求直接处理失败");
  } finally {
    directProcessSaving.value = false;
  }
}

async function openConvertProject() {
  const requirement = selectedRequirement.value;
  if (!requirement || !canConvertSelectedRequirement.value || saving.value || convertProjectLoading.value) return;
  convertProjectSearch.value = "";
  pinnedConvertProjectId.value = "";
  selectedConvertProjectId.value = "";
  convertProjectSnapshot.value = dialogDraftSnapshot({ projectId: "" });
  pendingConvertProjectLeaveAction = null;
  convertProjectItems.value = [];
  convertProjectOpen.value = true;
  convertProjectLoading.value = true;
  void requirementCatalog.load().catch(() => {});
  try {
    const projects = await listProjects({}, { details: false });
    convertProjectItems.value = Array.isArray(projects) ? projects : [];
    if (filteredConvertProjectItems.value.length) {
      selectedConvertProjectId.value = String(filteredConvertProjectItems.value[0].id);
    }
  } catch (error) {
    convertProjectItems.value = [];
    notify(toErrorMessage(error, "可关联项目加载失败"));
  } finally {
    convertProjectLoading.value = false;
    if (convertProjectOpen.value) {
      convertProjectSnapshot.value = dialogDraftSnapshot({ projectId: selectedConvertProjectId.value });
    }
  }
}

function selectConvertProject(project) {
  if (saving.value || !project?.id) return;
  selectedConvertProjectId.value = String(project.id);
}

function finishCloseConvertProject() {
  const leaveAction = pendingConvertProjectLeaveAction;
  convertProjectOpen.value = false;
  convertProjectExitConfirmOpen.value = false;
  convertProjectLoading.value = false;
  convertProjectSearch.value = "";
  pinnedConvertProjectId.value = "";
  selectedConvertProjectId.value = "";
  convertProjectSnapshot.value = "";
  pendingConvertProjectLeaveAction = null;
  if (typeof leaveAction === "function") leaveAction();
}

function closeConvertProject() {
  if (saving.value || convertProjectExitConfirmOpen.value || createProjectOpen.value) return;
  if (convertProjectDirty.value) convertProjectExitConfirmOpen.value = true;
  else finishCloseConvertProject();
}

function discardConvertProject() {
  finishCloseConvertProject();
}

function continueConvertProject() {
  convertProjectExitConfirmOpen.value = false;
  pendingConvertProjectLeaveAction = null;
}

async function saveConvertProjectFromExit() {
  convertProjectExitConfirmOpen.value = false;
  await submitConvertProject();
}

function openProjectCreation() {
  if (!selectedRequirement.value || !canCreateProjects.value || saving.value) return;
  createProjectOpen.value = true;
}

function updateProjectState(project) {
  const index = state.value.projects.findIndex((entry) => String(entry.id) === String(project.id));
  if (index >= 0) state.value.projects[index] = project;
  else state.value.projects.unshift(project);
  emit("project-saved", project);
}

function handleConvertProjectCreated(project) {
  updateProjectState(project);
  convertProjectItems.value = [
    project,
    ...convertProjectItems.value.filter((item) => String(item.id) !== String(project.id)),
  ];
  pinnedConvertProjectId.value = String(project.id);
  selectedConvertProjectId.value = String(project.id);
  convertProjectSearch.value = "";
  createProjectOpen.value = false;
  notify("项目已创建，请确认关联当前硬件需求");
}

async function submitConvertProject() {
  const requirement = selectedRequirement.value;
  if (!requirement || (!canConvertRequirements.value && !canManageSelectedRequirement.value) || saving.value || convertProjectLoading.value) return;
  const projectId = Number(selectedConvertProjectId.value);
  if (!Number.isInteger(projectId) || projectId < 1) {
    notify("请选择要关联的项目");
    return;
  }
  saving.value = true;
  try {
    const project = await convertRequirement(requirement.id, {
      transferMode: "existing",
      existingProjectId: projectId,
    });
    updateProjectState(project);
    let next;
    try {
      next = { ...await getRequirement(requirement.id), projectId: project.id };
    } catch {
      const projectLink = {
        id: project.id,
        projectNo: project.projectNo || project.id,
        name: project.name,
        projectType: project.projectType || project.type,
        status: project.status,
        owner: project.owner,
        relationType: "承接",
        isManual: true,
        isInherited: false,
        isConversion: true,
      };
      next = {
        ...requirement,
        stage: requirementWorkflow.developingStage,
        projectId: project.id,
        projects: [
          projectLink,
          ...(requirement.projects || []).filter((item) => String(item.id) !== String(project.id)),
        ],
      };
    }
    replaceRequirementInState(requirement.id, next);
    selectedRequirement.value = next;
    finishCloseConvertProject();
    notify(`硬件需求已关联到项目：${project.name}`);
  } catch (error) {
    notify(toErrorMessage(error, "硬件需求转项目失败"));
  } finally {
    saving.value = false;
  }
}

async function updateSelected(values, { successMessage = "" } = {}) {
  const requirement = selectedRequirement.value;
  if (!requirement || saving.value || directProcessSaving.value) return null;
  saving.value = true;
  try {
    const item = values.stage
      ? await transitionRequirement(requirement.id, values)
      : await updateRequirement(requirement.id, values);
    if (handleClassifiedHardwareResult(item, requirement.id)) return item;
    if (reviewedRequirementOverrides.has(String(item.id))) {
      reviewedRequirementOverrides.set(String(item.id), item);
    }
    replaceRequirementInState(item.id, item);
    notify(successMessage || `硬件需求阶段已更新为${item.stage}`);
    return item;
  } catch (error) {
    notify(toErrorMessage(error, "硬件需求状态更新失败"));
    return null;
  } finally {
    saving.value = false;
  }
}

function openNewRequirementDialog({ productScope = null, product = null, event = null } = {}) {
  if (!canCreateRequirements.value) return;
  const productLocked = isRequirementScopeComplete(productScope);
  const { productSnapshot = null, ...draftProductScope } = productScope || {};
  const currentEmployee = employeeSelection(props.session?.userId);
  Object.assign(newDraft, createDraft({
    id: "",
    title: "",
    customer: "",
    product: "",
    ownerUserId: currentEmployee.userId,
    owner: currentEmployee.name,
    submitDate: todayDateString(),
    ...draftProductScope,
  }));
  newRequirementTrigger.value = event?.currentTarget || document.activeElement || null;
  newRequirementProductLocked.value = productLocked;
  newRequirementLockedScopeId.value = productLocked ? String(productScope?.id || "") : "";
  newRequirementLockedProductSnapshot.value = productLocked
    && ["product", "customProduct"].includes(draftProductScope.productScopeLevel)
    ? productSnapshot
    : null;
  newRequirementProductPathIds.value = productLocked
    ? [...new Set([
      ...expandedProductNodeIds.value,
      product?.key,
    ].filter(Boolean))]
    : [];
  newRequirementSnapshot.value = dialogDraftSnapshot(newDraft);
  pendingNewRequirementLeaveAction = null;
  newRequirementOpen.value = true;
  nextTick(() => newRequirementNameInput.value?.focus?.());
}

function handleRequirementMindMapContextAction(payload = {}) {
  if (payload.actionId !== "create-requirement" || !payload.scope) return;
  openNewRequirementDialog({
    productScope: payload.scope,
    product: { key: payload.scope.id },
    event: { currentTarget: payload.trigger || null },
  });
}

function openNewRequirement(event = null) {
  const scope = selectedRequirementScope.value;
  if (!isRequirementScopeComplete(scope)) {
    openNewRequirementDialog({ event });
    return;
  }
  openNewRequirementDialog({
    productScope: {
      productScopeLevel: scope.productScopeLevel,
      productSource: scope.productSource || "archive",
      productArchiveId: scope.productArchiveId,
      customTreeId: scope.customTreeId,
      customScopeNodeId: scope.customScopeNodeId,
      productPath: scope.productPath || [],
      productDomain: scope.productDomain,
      productCategoryA: scope.productCategoryA,
      productCategoryB: scope.productCategoryB,
      levelFour: scope.levelFour || "",
      product: scope.product,
      productKingdeeCode: scope.productKingdeeCode,
      productSnapshot: scope.productSnapshot || null,
    },
    product: { key: scope.id },
    event,
  });
}

function closeNewRequirement(options = {}) {
  if (saving.value || newRequirementExitConfirmOpen.value) return;
  if (newRequirementDirty.value) {
    newRequirementExitConfirmOpen.value = true;
    return;
  }
  finishCloseNewRequirement(options);
}

function finishCloseNewRequirement(options = {}) {
  const focusTarget = newRequirementTrigger.value;
  const leaveAction = pendingNewRequirementLeaveAction;
  const restoreFocus = options?.restoreFocus !== false;
  newRequirementOpen.value = false;
  newRequirementProductLocked.value = false;
  newRequirementLockedProductSnapshot.value = null;
  newRequirementLockedScopeId.value = "";
  newRequirementProductPathIds.value = [];
  newRequirementSnapshot.value = "";
  newRequirementExitConfirmOpen.value = false;
  newRequirementTrigger.value = null;
  pendingNewRequirementLeaveAction = null;
  if (restoreFocus && typeof leaveAction !== "function" && focusTarget?.isConnected) nextTick(() => focusTarget.focus?.());
  if (typeof leaveAction === "function") leaveAction();
}

function discardNewRequirement() {
  finishCloseNewRequirement();
}

function continueNewRequirement() {
  newRequirementExitConfirmOpen.value = false;
  pendingNewRequirementLeaveAction = null;
}

async function createRequirementFromExit() {
  newRequirementExitConfirmOpen.value = false;
  await createRequirementItem();
}

async function createRequirementItem() {
  if (!canCreateRequirements.value) return;
  const errors = requirementCreateErrors(newDraft, {
    typeOptions: requirementTypeOptions, currentPeriod: currentRequirementPeriod.value, kind: newRequirementCreatesSoftware.value ? "software" : "hardware",
  });
  if (Object.keys(errors).length) {
    notify(Object.values(errors)[0]);
    return;
  }
  const title = newDraft.title.trim();
  if (
    !newRequirementProductLocked.value
    && !productSelectionReady(newDraft)
  ) return;
  if (saving.value) return;
  saving.value = true;
  try {
    const item = await createRequirement({
      ...newDraft,
      title,
      description: sanitizeRequirementRichText(newDraft.description, sanitizeRichHtml),
      expectedOutcome: sanitizeRequirementRichText(newDraft.expectedOutcome, sanitizeRichHtml),
    });
    if (item.recordKind === "software" || item.isSoftwareDefect) {
      const leaveAction = pendingNewRequirementLeaveAction;
      newRequirementOpen.value = false;
      newRequirementProductLocked.value = false;
      newRequirementLockedProductSnapshot.value = null;
      newRequirementLockedScopeId.value = "";
      newRequirementProductPathIds.value = [];
      newRequirementSnapshot.value = "";
      newRequirementExitConfirmOpen.value = false;
      newRequirementTrigger.value = null;
      pendingNewRequirementLeaveAction = null;
      publishRequirementProductChange({ kind: "software", id: item.id, item });
      await refreshReadOnlySoftwareRequirements();
      notify("新软件需求已创建");
      if (typeof leaveAction === "function") leaveAction();
      return;
    }
    const leaveAction = pendingNewRequirementLeaveAction;
    prependRequirementInState(item);
    const productLocked = newRequirementProductLocked.value;
    const productPathIds = [...newRequirementProductPathIds.value];
    newRequirementOpen.value = false;
    newRequirementProductLocked.value = false;
    newRequirementLockedProductSnapshot.value = null;
    newRequirementLockedScopeId.value = "";
    newRequirementProductPathIds.value = [];
    newRequirementSnapshot.value = "";
    newRequirementExitConfirmOpen.value = false;
    newRequirementTrigger.value = null;
    pendingNewRequirementLeaveAction = null;
    const createdInCustomTree = item.productSource === "custom";
    if (createdInCustomTree) {
      changeRequirementView("product", { updateHistory: false });
      changeMindMapProductSource(REQUIREMENT_MIND_MAP_CUSTOM_SOURCE, {
        updateHistory: false,
        treeId: item.customTreeId,
      });
      updateRequirementViewUrl("product", { replace: true });
      void nextTick(() => customTreeWorkspace.value?.reload?.());
    } else {
      changeRequirementView("product", { updateHistory: false });
      changeMindMapProductSource(REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE, { updateHistory: false });
      updateRequirementViewUrl("product", { replace: true });
    }
    if (productLocked && !createdInCustomTree) {
      filters.search = "";
      resetRequirementStageFilter();
      manualExpandedProductNodeIds.value = new Set([
        ...manualExpandedProductNodeIds.value,
        ...productPathIds,
      ]);
    } else {
      resetFilters(false);
    }
    openDetail(item);
    notify("新硬件需求已创建");
    if (typeof leaveAction === "function") leaveAction();
  } catch (error) {
    notify(toErrorMessage(error, "硬件需求创建失败"));
  } finally {
    saving.value = false;
  }
}

function handleBoardEscape(event) {
  if (softwareDetailId.value) return;
  if (event.key !== "Escape" || event.defaultPrevented || rejectDialogOpen.value || pendingPlanningDialogOpen.value || editExitDialogOpen.value || newRequirementExitConfirmOpen.value || convertProjectExitConfirmOpen.value || createProjectOpen.value) return;
  if (convertProjectOpen.value) closeConvertProject();
  else if (newRequirementOpen.value) closeNewRequirement();
  else if (selectedRequirement.value) requestCloseDetail();
  else return;
  event.preventDefault();
  event.stopImmediatePropagation();
}

async function loadData({ background = false } = {}) {
  const dataRevision = requirementDataRevision();
  currentRequirementPeriod.value = currentDevelopmentPeriod();
  const initialLoad = !background && !initialLoadComplete.value;
  const execute = async () => {
    if (background) refreshing.value = true;
    else loading.value = true;
    try {
      void loadEmployees().catch((error) => {
        notify(`组织目录加载失败：${toErrorMessage(error)}`);
      });
      const [requirementsResult, metadataResult, catalogResult] = await Promise.allSettled([
        listRequirements(),
        loadMetadata(),
        requirementCatalog.load(),
      ]);
      if (dataRevision !== requirementDataRevision()) return;
      if (requirementsResult.status === "fulfilled") {
        requirements.value = requirementsResult.value
          .map((item) => item.stage === requirementWorkflow.pendingReviewStage && reviewedRequirementOverrides.has(String(item.id))
            ? reviewedRequirementOverrides.get(String(item.id)) : item)
          .filter(Boolean);
      } else {
        if (!background) requirements.value = [];
        notify(`硬件需求数据加载失败：${toErrorMessage(requirementsResult.reason)}`);
      }
      if (metadataResult.status === "rejected") {
        notify(`硬件需求选项加载失败：${toErrorMessage(metadataResult.reason)}`);
      }
      if (catalogResult.status === "rejected") {
        notify(`产品目录加载失败：${toErrorMessage(catalogResult.reason)}`);
      }
      offlineMode.value = [requirementsResult, metadataResult, catalogResult]
        .some((result) => result.status === "rejected");
      if (!isStandardRequirementView(activeView.value)) {
        changeRequirementView(defaultRequirementView(), { updateHistory: false });
      }
      if (!visibleRequirementStageOptions.value.includes(filters.stage)) {
        filters.stage = visibleRequirementStageOptions.value[0] || "";
      }
      if (mindMapProductSource.value === REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE) {
        reconcileProductDirectoryScope({ replace: true });
      }
      return !offlineMode.value;
    } finally {
      loading.value = false;
      refreshing.value = false;
      if (initialLoad) initialLoadComplete.value = true;
    }
  };

  return execute();
}

async function refreshRequirementsOnly() {
  const dataRevision = requirementDataRevision();
  refreshing.value = true;
  requirementRefreshError.value = "";
  try {
    const items = (await listRequirements())
      .map((item) => item.stage === requirementWorkflow.pendingReviewStage && reviewedRequirementOverrides.has(String(item.id))
        ? reviewedRequirementOverrides.get(String(item.id)) : item)
      .filter(Boolean);
    if (dataRevision !== requirementDataRevision()) return false;
    requirements.value = items;
    const selectedId = selectedRequirement.value?.id;
    const detailIsCurrent = () => dataRevision === requirementDataRevision()
      && String(selectedRequirement.value?.id) === String(selectedId);
    const listItem = selectedId
      ? items.find((item) => String(item.id) === String(selectedId))
      : null;
    if (selectedId && drawerEditing.value && selectedMallPending.value) {
      if (!listItem) {
        closeDetail({ restoreFocus: false });
        notify("硬件需求阶段或可见范围已变化，详情已关闭");
      } else if (listItem.stage !== requirementWorkflow.pendingReviewStage) {
        try {
          const detail = await getRequirement(selectedId);
          if (!detailIsCurrent()) return false;
          applyLatestMallRequirement(detail);
        } catch {
          if (!detailIsCurrent()) return false;
          applyLatestMallRequirement({ ...selectedRequirement.value, ...listItem });
        }
      }
    } else if (selectedId && !drawerEditing.value) {
      if (!listItem) {
        closeDetail({ restoreFocus: false });
      } else {
        try {
          const detail = await getRequirement(selectedId);
          if (!detailIsCurrent() || drawerEditing.value) return false;
          replaceRequirementInState(selectedId, detail);
        } catch {
          if (!detailIsCurrent() || drawerEditing.value) return false;
          selectedRequirement.value = { ...selectedRequirement.value, ...listItem };
          Object.assign(detailDraft, createDraft(selectedRequirement.value));
        }
      }
    }
    return true;
  } catch (error) {
    requirementRefreshError.value = `硬件需求后台刷新失败：${toErrorMessage(error)}`;
    return false;
  } finally {
    refreshing.value = false;
  }
}

function mergeRequirementAttachment(requirementId, attachment) {
  const requirement = requirements.value.find((item) => String(item.id) === String(requirementId));
  if (requirement) requirement.attachments = appendAttachment(requirement.attachments, attachment);
  if (String(selectedRequirement.value?.id) === String(requirementId)) {
    selectedRequirement.value.attachments = appendAttachment(selectedRequirement.value.attachments, attachment);
  }
}

function enqueueRequirementAttachmentFiles(files) {
  const requirement = selectedRequirement.value;
  if (!requirement?.id || !canMaintainRequirementAttachments(requirement) || selectedRequirementAttachmentBusy.value || saving.value) return;
  const acceptedFiles = acceptedAttachmentFiles(files, notify);
  if (!acceptedFiles.length) return;
  attachmentUploadQueue.enqueueMany(acceptedFiles, {
    entityType: "requirement",
    entityId: requirement.id,
    targetLabel: requirement.title || requirement.requirementNo || String(requirement.id),
  });
  notify(acceptedFiles.length === 1
    ? "硬件需求附件已加入上传队列"
    : `${acceptedFiles.length} 个硬件需求附件已加入上传队列`);
}

function uploadRequirementAttachment(event) {
  const files = Array.from(event.target.files || []).slice(0, 1);
  event.target.value = "";
  enqueueRequirementAttachmentFiles(files);
}

function handleRequirementAttachmentPaste(event) {
  const requirement = selectedRequirement.value;
  if (
    !props.active
    || !detailDrawerOpen.value
    || !drawerEditing.value
    || selectedMallPending.value
    || !requirement?.id
    || !canMaintainRequirementAttachments(requirement)
    || isTextEditingTarget(event.target)
  ) return;
  const files = clipboardAttachmentFiles(event.clipboardData);
  if (!files.length) return;

  event.preventDefault();
  if (saving.value || selectedRequirementAttachmentBusy.value) {
    notify("附件正在上传，请完成后再粘贴");
    return;
  }
  enqueueRequirementAttachmentFiles(files);
}

async function unlinkRequirementAttachment(attachment) {
  const requirement = selectedRequirement.value;
  if (
    !attachment?.id
    || !requirement?.id
    || !canMaintainRequirementAttachments(requirement)
    || saving.value
    || selectedRequirementAttachmentBusy.value
  ) return;

  saving.value = true;
  try {
    await unlinkAttachmentApi(attachment.id, "requirement", requirement.id);
    const attachments = (requirement.attachments || [])
      .filter((item) => String(item.id) !== String(attachment.id));
    replaceRequirementInState(requirement.id, { ...requirement, attachments });

    notify("附件已解除关联");
  } catch (error) {
    notify(toErrorMessage(error, "附件解除关联失败"));
  } finally {
    saving.value = false;
  }
}

function priorityClass(priority) {
  return priority ? `is-${String(priority).toLowerCase()}` : "";
}

function formatDate(value) {
  return String(value || "").replace(/-/g, ".");
}

defineExpose({
  hasPendingChanges: () => Boolean(
    softwareDetailRef.value?.hasPendingChanges?.()
    ||
    pendingPlanningDialogOpen.value
    || rejectDialogOpen.value
    || detailEditDirty.value
    || newRequirementDirty.value
    || convertProjectDirty.value
    || conversionProjectDialogRef.value?.hasPendingChanges?.()
    || customTreeWorkspace.value?.hasPendingChanges?.()
  ),
  requestLeave,
  openRequirementDetail,
  openCustomProductTree,
  openProductCatalog,
});

watch(canManageRequirements, (canManage, previousValue) => {
  if (!detailOnly && customTreeNavigationLoaded.value && canManage !== previousValue) {
    void loadCustomTreeNavigation();
  }
});

watch(() => props.active, (active) => {
  if (!active) {
    requirementMindMapNavigationEpoch += 1;
    if (pendingPlanningDialogOpen.value) cancelPendingPlanningCompletion();
  }
  if (active && customTreeNavigationLoaded.value && !detailOnly) {
    void loadCustomTreeNavigation({ reconcile: false });
  }
});

watch(() => props.createdCustomTree, (tree) => {
  if (!detailOnly && tree?.id) handleCustomTreeUpdated(tree);
}, { immediate: true });

watch(
  () => [mindMapProductSource.value, Number(customTreeId.value) || null],
  ([source, treeId]) => {
    if (detailOnly) return;
    if (source === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE && treeId) {
      void ensureSelectedCustomTreeDetail();
    }
  },
  { immediate: true },
);

watch(archiveDirectoryTree, () => {
  if (!detailOnly && mindMapProductSource.value === REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE) {
    reconcileProductDirectoryScope({ replace: true });
  }
});

watch(
  () => [selectedCustomDirectoryTree.value, selectedCustomDirectoryRequirementSignature.value],
  () => {
    if (
      !detailOnly
      &&
      mindMapProductSource.value === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE
      && selectedCustomDirectoryTree.value
    ) reconcileProductDirectoryScope({ replace: true });
  },
);

useRequirementPagePolling(
  () => !detailOnly && props.active,
  {
    initialRefresh: async () => {
      const [loaded] = await Promise.all([
        loadData(),
        loadCustomTreeNavigation(),
      ]);
      return loaded;
    },
    refresh: async () => {
      const [result] = await Promise.all([refreshRequirementsOnly(), shouldLoadReadOnlySoftwareRequirements.value ? refreshReadOnlySoftwareRequirements() : null]);
      return result;
    },
  },
);
onMounted(() => {
  window.addEventListener("popstate", handleRequirementViewPopState);
  window.addEventListener("keydown", handleBoardEscape);
  setupFinePointerDrag();

  if (
    !detailOnly
    && activeView.value === "self-made"
    && !initialProductSeriesReturnScope
    && initialRequirementNavigation.source === REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE
    && !initialRequirementNavigation.domain
  ) {
    applyProductSeriesDirectoryDefault();
    if (productInitialLoaded.value) updateRequirementViewUrl(activeView.value, { replace: true });
  }
  if (detailOnly) {
    loading.value = false;
    Promise.allSettled([loadEmployees(), requirementCatalog.load(), loadMetadata()]);
  }
});

onBeforeUnmount(() => {
  cancelDetailMonthReveal?.();
  requirementMindMapNavigationEpoch += 1;
  readOnlySoftwareRequirementsEpoch += 1;
  window.removeEventListener("popstate", handleRequirementViewPopState);
  window.removeEventListener("keydown", handleBoardEscape);
  teardownFinePointerDrag();

  stopMonthBoardAutoScroll();
  if (suppressRequirementClickTimer !== null) window.clearTimeout(suppressRequirementClickTimer);
});
</script>

<template>
  <div class="product-requirements-board" :class="{ 'product-requirements-board--detail-only': detailOnly }" :aria-busy="loading || refreshing || mindMapCatalogLoading || selfMadeCatalogLoading || requirementBatchSaving">
    <span v-if="refreshing" class="sr-only" role="status" aria-live="polite">硬件需求数据更新中</span>
    <div v-if="!detailOnly && requirementRefreshError && !loading" class="pd-requirement-refresh-error" role="alert">
      <span>{{ requirementRefreshError }}</span>
      <button type="button" class="pd-text-button" :disabled="refreshing" @click="refreshRequirementsOnly">重试</button>
    </div>
    <div v-if="!detailOnly && offlineMode && !loading" class="pd-api-state offline">
      <span>服务端暂不可用，请重试</span>
      <button type="button" class="pd-text-button" @click="loadData">重试</button>
    </div>
    <div v-if="shouldLoadReadOnlySoftwareRequirements && readOnlySoftwareRequirementsError" class="pd-requirement-refresh-error" role="alert">
      <span>档案软件需求加载失败：{{ readOnlySoftwareRequirementsError }}</span>
      <button type="button" class="pd-text-button" :disabled="readOnlySoftwareRequirementsLoading" @click="refreshReadOnlySoftwareRequirements">重试</button>
    </div>
    <section v-if="!detailOnly" class="product-requirements-panel" :inert="Boolean(softwareDetailId) || undefined">
      <div class="product-panel-head">
        <div>
          <div class="product-panel-title-row">
            <h2>硬件需求</h2>
            <span v-if="!initialLoading && requirementBadgeCount !== null" class="product-count-badge">{{ requirementBadgeCount }}</span>
          </div>
        </div>
        <RequirementTreeSettings  :settings="treeSettings" :state="treePreference.state" kind="requirement"
          @change="treePreference.update" @retry="treePreference.retry"
          :active="props.active && !selectedRequirement" />
      </div>

      <RequirementMindMapLoadingPlaceholder
        v-if="initialLoading"
        class="mind-map"
        canvas
        label="正在加载硬件需求思维导图..."
      />

      <div v-if="!initialLoading" class="product-toolbar">
        <div class="product-view-tabs" role="tablist" aria-label="硬件需求展示方式">
          <button
            v-for="view in displayRequirementViews"
            :key="view.id"
            type="button"
            role="tab"
            :aria-selected="activeView === view.id"
            :class="{ active: activeView === view.id }"
            @click="changeRequirementView(view.id)"
          >
            {{ view.label }}
          </button>
        </div>

        <div class="product-toolbar-actions">
          <button
            v-if="canUseRequirementBatchOperations"
            type="button"
            class="product-button product-button--quiet product-requirement-batch-toggle"
            :class="{ 'is-active': requirementBatchMode }"
            :aria-pressed="requirementBatchMode"
            :disabled="saving || requirementBatchSaving"
            @click="toggleRequirementBatchMode"
          >
            <ListChecks :size="16" aria-hidden="true" />
            {{ requirementBatchMode ? "退出批量操作" : "批量操作" }}
          </button>
          <button
            v-if="canCreateRequirements"
            type="button"
            class="product-button product-button--primary"
            aria-haspopup="dialog"
            :disabled="saving"
            :title="selectedRequirementScopeReady ? `在${requirementScopePath(selectedRequirementScope)}新增硬件需求` : '新增硬件需求并选择产品归属'"
            @click="openNewRequirement"
          >
            <Plus :size="16" />
            新增硬件需求
          </button>
        </div>
      </div>

      <section
        v-if="!initialLoading && requirementBatchMode"
        class="product-requirement-batch-toolbar"
        aria-label="硬件需求批量操作"
        :aria-busy="requirementBatchSaving"
      >
        <div
          class="product-requirement-batch-actions"
          :class="{ 'has-stage-control': canUseRequirementBatchStage }"
          role="group"
          aria-label="批量设置硬件需求"
        >
          <div class="product-requirement-batch-controls">
            <strong>{{ selectedRequirementBatchIds.size }} 条已选择</strong>
            <button
              type="button"
              class="product-button product-button--quiet"
              :disabled="requirementBatchSaving || Boolean(requirementBatchConfirmation) || !requirementBatchSelectableItems.length"
              @click="toggleAllVisibleRequirementBatchItems"
            >
              {{ allVisibleRequirementsSelected ? "取消全选" : `全选当前结果（${requirementBatchSelectableItems.length}）` }}
            </button>
          </div>
          <ProductFilterSelect
            v-model="requirementBatchPriorityValue"
            class="product-requirement-batch-field"
            :options="requirementBatchPriorityOptions"
            label="硬件需求优先级"
            :searchable="false"
            :clearable="false"
            :disabled="requirementBatchSaving || Boolean(requirementBatchConfirmation)"
            clear-value=""
            placeholder="请选择硬件需求优先级"
            aria-label="批量设置硬件需求优先级"
            control-height="34px"
            menu-width="220px"
            teleport-menu
            @change="clearRequirementBatchFeedback"
          />
          <ProductFilterSelect
            v-if="canUseRequirementBatchStage"
            v-model="requirementBatchStageValue"
            class="product-requirement-batch-field"
            :options="requirementBatchStageOptions"
            label="硬件需求阶段"
            :searchable="false"
            :clearable="false"
            :disabled="requirementBatchSaving || Boolean(requirementBatchConfirmation)"
            clear-value=""
            placeholder="请选择硬件需求阶段"
            aria-label="批量设置硬件需求阶段"
            control-height="34px"
            menu-width="220px"
            teleport-menu
            @change="clearRequirementBatchFeedback"
          />
          <button
            type="button"
            class="product-button product-button--primary product-requirement-batch-apply"
            data-ai-action="requirement.bulk-update.apply"
            aria-haspopup="dialog"
            :disabled="requirementBatchApplyDisabled"
            @click="requestRequirementBatchUpdate"
          >
            <Check :size="15" aria-hidden="true" />
            {{ requirementBatchSaving ? "设置中" : "确认设置" }}
          </button>
        </div>
        <p
          v-if="canUseRequirementBatchStage && requirementBatchStageSelectionMessage"
          class="product-requirement-batch-operation-hint"
          :class="{ 'is-warning': skippedRequirementBatchStageItems.length > 0 }"
        >
          {{ requirementBatchStageSelectionMessage }}
        </p>
        <p v-if="requirementBatchError" class="product-requirement-batch-feedback is-error" role="alert">
          {{ requirementBatchError }}
        </p>
        <p v-else-if="requirementBatchMessage" class="product-requirement-batch-feedback" role="status">
          {{ requirementBatchMessage }}
        </p>
      </section>

      <div v-if="!initialLoading" class="product-view-toolbar">
        <div class="product-view-filter-group">
          <RequirementProductDirectoryFilter
            :items="productDirectoryPickerItems"
            v-bind="requirementFilterCountProps"
            :counts="requirementDirectoryCountValues"
            :selected-key="productDirectorySelectedKey"
            :loading="customTreeNavigationLoading"
            :error="customTreeNavigationError"
            @select="selectProductDirectoryFilter"
            @expand-tree="loadCustomTreeDetail"
            @retry-tree="retryProductDirectoryTree"
            @retry-roots="loadCustomTreeNavigation"
          />
          <ProductFilterSelect
            v-model="requirementTypeFilterValue"
            :multiple="true"
            placeholder="全部类型"
            :teleport-menu="true"
            class="product-requirement-type-filter"
            :options="countedRequirementTypeOptions" v-bind="requirementFilterCountProps"
            clear-value=""
            label="硬件需求类型"
            aria-label="按硬件需求类型筛选"
            search-placeholder="搜索硬件需求类型"
          />
          <ProductFilterSelect v-model="requirementStageFilterValue" :multiple="true" :teleport-menu="true" placeholder="全部阶段" class="product-stage-filter" :options="countedRequirementStageOptions" v-bind="requirementFilterCountProps" :clear-value="visibleRequirementStageOptions[0]" label="硬件需求阶段" aria-label="按硬件需求阶段筛选" search-placeholder="搜索硬件需求阶段" />
        </div>

        <div class="product-search-tools" :class="{ 'has-content-filter': mindMapContentEnabled }">
          <ProductFilterSelect
            v-if="mindMapContentEnabled"
            :model-value="mindMapContent"
            :options="countedContentOptions" v-bind="requirementFilterCountProps"
            :searchable="false"
            :clearable="false"
            teleport-menu
            class="product-mind-map-content-filter"
            aria-label="按思维导图内容筛选"
            data-ai-action="requirement.mind-map.filter-content"
            @change="changeMindMapContent"
          />
          <ProductFilterSelect
            v-if="showLaneGrouping"
            v-model="groupingStrategy"
            :options="groupingOptions"
            :searchable="false"
            :clearable="false"
            :disabled="requirementBatchSaving || Boolean(requirementBatchConfirmation) || Boolean(draggedRequirementId)"
            teleport-menu
            class="product-lane-grouping-select"
            aria-label="选择硬件需求分组策略"
          />
          <label class="product-search-field">
            <Search :size="15" aria-hidden="true" />
            <input v-model="filters.search" type="search" aria-label="搜索硬件需求" :aria-description="requirementFilterCountProps.resultCount == null ? '数量加载中' : `${requirementFilterCountProps.resultCount} ${requirementFilterCountProps.countUnit}`" :placeholder="mindMapContentEnabled ? '搜索硬件需求、产品、留言或人员' : '搜索硬件需求、产品路径、金蝶编码或创建人'" /><FilterCountBadge  :count="requirementFilterCountProps.resultCount" :unit="requirementFilterCountProps.countUnit" :loading="requirementFilterCountProps.countsLoading" :error="requirementFilterCountProps.countsError" />
          </label>
        </div>
      </div>

      <div v-if="!initialLoading && activeView === 'self-made' && !productInitialLoaded && productError" class="product-empty-state" role="alert">
        <CircleAlert :size="24" />
        <strong>产品目录加载失败</strong>
        <span>{{ productError }}</span>
        <button type="button" class="product-button product-button--quiet" :disabled="productLoading" @click="retryProductCatalog">重试</button>
      </div>

      <div v-else-if="!initialLoading && !groupingActive && !filteredRequirements.length && !['product', 'type', 'self-made', 'month'].includes(activeView)" class="product-empty-state">
        <CircleAlert :size="24" />
        <strong>没有匹配的硬件需求</strong>
        <span>调整筛选条件后再试。</span>
        <button type="button" class="product-button product-button--quiet" @click="resetFilters">重置筛选</button>
      </div>

      <RequirementMindMapLoadingPlaceholder
        v-else-if="!initialLoading && mindMapCatalogLoading"
        class="mind-map"
        canvas
        label="正在加载硬件需求思维导图..."
      />

      <RequirementMindMapLoadingPlaceholder
        v-else-if="!initialLoading && selfMadeCatalogLoading"
        class="mind-map"
        :label="'正在加载产品目录...'"
      />

      <div v-else-if="!initialLoading && activeView === 'self-made' && !groupedRequirements.length" class="product-empty-state">
        <CircleAlert :size="24" />
        <strong>没有匹配的硬件需求</strong>

          <span>调整筛选条件后再试。</span>
          <button type="button" class="product-button product-button--quiet" @click="resetFilters">重置筛选</button>

      </div>

      <div v-else-if="!initialLoading && activeView === 'product'" class="product-mind-map-workspace mind-map">
        <RequirementMindMapCanvas
          v-if="mindMapProductSource === 'archive'"
          :show-requirement-owner="false"
          ref="mindMapCanvas"
          class="product-mind-map-content"
          :active="props.active && activeView === 'product'"
          :draft-identity="commentDraftIdentity"
          :tree="searchedProductTree"
          :read-only-software-requirements="readOnlySoftwareRequirementsForMindMap"
          :software-requirement-count-loading="linkedSoftwareCountPending"
          :software-requirement-count-error="linkedSoftwareCountUnavailable"
          :initial-viewport="archiveMindMapViewport"
          :initial-layout-ready="(productInitialLoaded || Boolean(productError)) && (treePreference.state.loaded || Boolean(treePreference.state.error))"
          :expanded-ids="expandedProductNodeIds"
          :selected-node-id="selectedRequirementScope?.id || ''"
          :can-create-requirements="canCreateRequirements"
          :loading="productRefreshing"
          :error="productError"
          :catalog-updated-at="formatCatalogTime(productCatalogMeta.fetchedAt)"
          :catalog-refresh-error="productCatalogStatusError"
          :search-query="filters.search"
          :filter-signature="mindMapFilterSignature"
          :preserve-catalog="true"
          :prune-after-filter="treePreference.state.loaded && treeSettings.pruneAfterFilter"
          :expand-after-filter="treePreference.state.loaded && treeSettings.expandAfterFilter"
          :filter-state="treeFilterState"
          :content-mode="mindMapContentEnabled ? mindMapContent : ''"
          :pending-review-stage="requirementWorkflow.pendingReviewStage"
          :navigation-signature="productDirectorySelectedKey"
          :batch-mode="requirementBatchMode"
          :selected-requirement-ids="selectedRequirementBatchIdValues"
          :disabled-requirement-ids="disabledRequirementBatchIdValues"
          @toggle="toggleProductNode"
          @expand-nodes="(ids) => { manualExpandedProductNodeIds = new Set([...manualExpandedProductNodeIds, ...ids]); }"
          @select-scope="selectRequirementScope"
          @context-action="handleRequirementMindMapContextAction"
          @open-requirement="openDetail"
          @toggle-requirement-selection="setRequirementBatchSelected"
          @retry="retryProductCatalog"
          @reset-overview="resetMindMapOverview"
          @viewport-change="rememberArchiveMindMapViewport"
        />

        <CustomProductTreesWorkspace
          v-else-if="customTreeId"
          ref="customTreeWorkspace"
          class="product-mind-map-content"
          :active="props.active && activeView === 'product'"
          :draft-identity="commentDraftIdentity"
          :tree-id="customTreeId"
          :requirements="customMindMapRequirements"
          :initial-layout-ready="treePreference.state.loaded || Boolean(treePreference.state.error)"
          :can-manage="canManageRequirements"
          :can-create-requirements="canCreateRequirements"
          :search-query="filters.search"
          :filter-signature="mindMapFilterSignature"
          :prune-empty="mindMapDimensionFiltersActive"
          :preserve-catalog="true"
          :prune-after-filter="treePreference.state.loaded && treeSettings.pruneAfterFilter"
          :expand-after-filter="treePreference.state.loaded && treeSettings.expandAfterFilter"
          :filter-state="treeFilterState"
          :content-mode="mindMapContentEnabled ? mindMapContent : ''"
          :pending-review-stage="requirementWorkflow.pendingReviewStage"
          :scope-node-id="customDirectoryNodeId"
          :ui-state="customTreeUiState"
          :batch-mode="requirementBatchMode"
          :selected-requirement-ids="selectedRequirementBatchIdValues"
          :disabled-requirement-ids="disabledRequirementBatchIdValues"
          @select-scope="selectRequirementScope"
          @create-requirement="openNewRequirementDialog"
          @open-requirement="openDetail"
          @toggle-requirement-selection="setRequirementBatchSelected"
          @notify="notify"
          @tree-updated="handleCustomTreeUpdated"
          @tree-detail-updated="handleCustomTreeDetailUpdated"
          @tree-detail-invalidated="handleCustomTreeDetailInvalidated"
          @tree-deleted="handleCustomTreeDeleted"
          @tree-unavailable="handleCustomTreeUnavailable"
        />
        <div v-else class="product-custom-tree-pending" :class="{ 'is-error': customTreeNavigationError }" :role="customTreeNavigationError ? 'alert' : 'status'">
          {{ customTreeNavigationError || "正在载入可访问的产品目录树..." }}
        </div>

      </div>

      <div
        v-else-if="!initialLoading"
        ref="dimensionBoard"
        class="product-requirement-list dimension-board"
        :class="{ 'has-fixed-month': activeView === 'month' }"
        :role="['month', 'stage', 'self-made'].includes(activeView) ? 'region' : undefined"
        :aria-label="activeView === 'month' ? ('硬件需求执行月份看板') : activeView === 'stage' ? '硬件需求阶段分栏，可左右滚动' : activeView === 'self-made' ? '产品系列分栏，可左右滚动' : undefined"
        :tabindex="['month', 'stage', 'self-made'].includes(activeView) ? 0 : undefined"
      >
        <RequirementMonthLayout
          ref="requirementMonthLayout"
          :groups="renderedRequirementGroups"
          :fixed-unplanned="activeView === 'month'"
          scroll-label="硬件需求执行月份分栏，可左右滚动"
          :style="laneGridStyle"
          :class="[
            `is-${activeView}-columns`,
            {
              'month-board': false,
              'has-other-type-lane': hasOtherRequirementTypeLane,
            },
          ]"
        >
          <template #lane="{ group }">
          <section
            class="lane"
            :class="{
              'drop-active': activeRequirementDropLane === group.key,
              'is-historical-month': activeView === 'month' && group.historical,
              'is-unplanned-month': activeView === 'month' && group.unplanned,
            }"
            :data-lane-key="group.key"
            @dragover="dragRequirementOverLane(group.key, $event)"
            @dragleave="leaveRequirementLane(group.key, $event)"
            @drop="dropRequirementInLane(group.key, $event)"
          >
            <div class="lane-head">
              <strong>{{ group.label }}</strong>
              <span>{{ requirementLaneDimensionLabel }} · {{ group.items.length }} 条硬件需求</span>
            </div>
            <div class="lane-list" :class="{ 'uses-grouping': groupingActive }">
              <div v-if="!group.sections.length" class="product-group-empty">暂无硬件需求</div>
              <section
                v-for="section in group.sections"
                :key="section.key"
                class="requirement-lane-group-section"
                :class="{ 'is-collapsible': section.collapsible, 'is-plain': !section.collapsible }"
              >
                <button
                  v-if="section.collapsible"
                  type="button"
                  class="requirement-lane-group-toggle"
                  :aria-expanded="String(requirementLaneSectionExpanded(group.key, section.key))"
                  :aria-controls="requirementLaneSectionPanelId(group.key, section.key)"
                  @click="toggleRequirementLaneSection(group.key, section.key)"
                >
                  <ChevronRight :size="15" aria-hidden="true" />
                  <strong :title="section.label">{{ section.label }}</strong>
                  <span>{{ section.items.length }} 条</span>
                </button>
                <div
                  v-show="!section.collapsible || requirementLaneSectionExpanded(group.key, section.key)"
                  :id="section.collapsible ? requirementLaneSectionPanelId(group.key, section.key) : undefined"
                  class="requirement-lane-group-items"
                  :role="section.collapsible ? 'region' : undefined"
                  :aria-label="section.collapsible ? `${group.label} · ${section.label}` : undefined"
                >
                  <article
                    v-for="item in section.items"
                    :key="item.id"
                    class="mini-requirement"
                    :class="[
                      `priority-${String(item.priority || '').toLowerCase()}`,
                      {
                        active: selectedRequirement?.id === item.id,
                        'is-draggable': canDragRequirementCard(item),
                        'is-dragging': draggedRequirementId === String(item.id),
                        'is-pending': requirementLanePending(item),
                        'is-batch-mode': requirementBatchMode,
                        'is-batch-selected': selectedRequirementBatchIds.has(Number(item.id)),
                      },
                    ]"
                    :data-requirement-id="item.id"
                    :data-lane-pending="requirementLanePending(item) ? 'true' : 'false'"
                    :draggable="canDragRequirementCard(item)"
                    :aria-busy="requirementLanePending(item)"
                    @dragstart="startRequirementDrag(item, $event)"
                    @dragend="endRequirementDrag"
                  >
                    <label
                      v-if="requirementBatchMode"
                      class="mini-requirement-selection"
                      :class="{ 'is-disabled': !canSelectRequirementForBatch(item) }"
                      :title="canSelectRequirementForBatch(item) ? `选择硬件需求：${item.title}` : '当前批量操作不能修改该硬件需求'"
                    >
                      <input
                        type="checkbox"
                        :checked="selectedRequirementBatchIds.has(Number(item.id))"
                        :disabled="!canSelectRequirementForBatch(item)"
                        :aria-label="`选择硬件需求：${item.title}`"
                        @change="handleRequirementBatchCheckbox(item, $event)"
                      />
                    </label>
                    <button
                      type="button"
                      class="mini-requirement-action"
                      :disabled="requirementLanePending(item) || (requirementBatchMode && !canSelectRequirementForBatch(item))"
                      :aria-pressed="requirementBatchMode ? selectedRequirementBatchIds.has(Number(item.id)) : undefined"
                      :aria-label="requirementBatchMode ? `${selectedRequirementBatchIds.has(Number(item.id)) ? '取消选择' : '选择'}硬件需求：${item.title}` : `查看硬件需求：${item.title}`"
                      @click="openRequirementCard(item, $event)"
                    >
                      <strong>{{ item.title }}</strong>
                      <p v-if="requirementCardDescription(item)" class="mini-requirement-description">{{ requirementCardDescription(item) }}</p>
                      <span class="mini-requirement-product">
                        <b>关联产品：</b>
                        <span>{{ requirementCardProduct(item, catalogProducts) }}</span>
                      </span>
                      <span class="tags">
                        <span class="product-mini-tag" :class="priorityClass(item.priority)" :data-requirement-priority="item.priority || ''">{{ item.priority }}</span>
                        <span class="product-status-tag" :class="requirementStageToneClass(requirementStage(item))" :data-requirement-stage="requirementStage(item)">{{ requirementStage(item) }}</span>
                      </span>
                    </button>
                  </article>
                  <div v-if="!section.items.length" class="product-group-empty">暂无硬件需求</div>
                </div>
              </section>
            </div>
          </section>
          </template>
        </RequirementMonthLayout>
      </div>
    </section>

    <DevManagementDetailDrawer
      :open="detailDrawerOpen && Boolean(selectedRequirement)"
      aria-label="硬件需求详情"
      :suspended="rejectDialogOpen || editExitDialogOpen || pendingPlanningDialogOpen"
      :restore-focus="false"
      :z-index="100"
      @close="handleDetailBackdropClick"
      @after-leave="finishCloseDetail"
    >
        <aside v-if="selectedRequirement" class="product-detail-drawer" tabindex="-1" data-dev-management-layer-panel @paste="handleRequirementAttachmentPaste">
        <header class="product-drawer-head">
          <div class="product-drawer-title-wrap">
            <h2 v-if="drawerEditing && selectedMallPending">
              <span class="product-mall-pending-desktop-only">编辑待审核硬件需求</span>

            </h2>
            <h2 v-else>{{ drawerEditing ? "编辑硬件需求" : "硬件需求详情" }}</h2>
          </div>
          <button type="button" class="product-icon-button" title="关闭详情" aria-label="关闭详情" @click="requestCloseDetail">
            <X :size="18" />
          </button>
        </header>

        <div v-if="drawerEditing" class="product-drawer-body product-form-body">
          <p v-if="detailPlanningError" id="requirement-planning-error" class="pd-requirement-form-error" role="alert">
            {{ detailPlanningError }}
          </p>
          <p v-if="selectedMallPending" class="product-mall-pending-edit-note product-mall-pending-desktop-only">
            标 * 项仅在通过并排期或转软件时必填；仅通过进入未排期，保存修改仍为待审核。
          </p>
          <section class="product-edit-card">
            <header class="product-edit-card-head"><h3>基础信息</h3></header>
            <div class="product-form-grid">
              <label class="product-form-field product-form-field--wide">
                <span>硬件需求名称 <em>*</em></span>
                <input ref="detailTitleInput" v-model="detailDraft.title" type="text" />
              </label>
              <div class="product-form-field">
                <span>硬件需求类型 <em v-if="detailPlanningTransitionRequired">*</em></span>
                <ProductFilterSelect v-model="detailDraft.requirementType" :options="requirementTypeOptions" :searchable="false" :clearable="false" :disabled="saving || !requirementTypeOptions.length" placeholder="请选择硬件需求类型" :aria-label="detailPlanningTransitionRequired ? '选择硬件需求类型（必填）' : '选择硬件需求类型'" :aria-invalid="planningFieldMissing('硬件需求类型')" :aria-describedby="planningFieldMissing('硬件需求类型') ? 'requirement-planning-error' : ''" control-height="35px" teleport-menu />
              </div>
              <div class="product-form-field">
                <span>优先级 <em v-if="detailPlanningTransitionRequired">*</em></span>
                <ProductFilterSelect v-model="detailDraft.priority" :options="priorityOptions.slice(1)" :searchable="false" :clearable="false" :disabled="saving || priorityOptions.length < 2" :clear-value="defaults.requirement.priority || ''" :placeholder="selectedMallPending ? '未选择' : '全部'" :aria-label="detailPlanningTransitionRequired ? '选择硬件需求优先级（必填）' : '选择硬件需求优先级'" :aria-invalid="planningFieldMissing('优先级')" :aria-describedby="planningFieldMissing('优先级') ? 'requirement-planning-error' : ''" control-height="35px" teleport-menu />
              </div>
              <div v-if="canManageSelectedRequirement && !selectedMallPending" class="product-form-field product-form-field--wide">
                <span>硬件需求阶段</span>
                <ProductFilterSelect v-model="detailDraft.stage" :options="stageOptions" :searchable="false" :clearable="false" :disabled="saving || detailStageControlled || !stageOptions.length" :clear-value="defaults.requirement.stage || ''" :aria-label="detailStageControlled ? '硬件需求阶段，由正式承接项目同步' : '选择硬件需求阶段'" control-height="35px" teleport-menu />
              </div>
            </div>
          </section>

          <section class="product-edit-card">
            <header class="product-edit-card-head"><h3>硬件需求内容</h3></header>
            <div class="product-edit-content-fields">
              <div class="product-form-field product-form-field--wide"><span>硬件需求描述</span><RequirementRichTextEditor v-model="detailDraft.description" aria-label="硬件需求描述" placeholder="请输入硬件需求描述" :disabled="saving" /></div>
              <div class="product-form-field product-form-field--wide"><span>预期结果</span><RequirementRichTextEditor v-model="detailDraft.expectedOutcome" aria-label="预期结果" placeholder="请输入预期结果" :disabled="saving" /></div>
            </div>
          </section>

          <section v-if="canManageSelectedRequirement" ref="detailScheduleSection" class="product-edit-card">
            <header class="product-edit-card-head"><h3>执行安排</h3></header>
            <div class="product-form-grid">
              <div class="product-form-field" :class="{ 'product-form-field--wide': true }">
                <span>执行月份 <em v-if="detailMonthRequired">*</em></span>
                <ProductFilterSelect ref="detailMonthSelect" v-model="detailDraft.targetMonth" :options="editableDevelopmentPeriodOptions" :searchable="false" :clearable="!detailMonthRequired" :clear-value="UNPLANNED_DEVELOPMENT_PERIOD" :disabled="saving" placeholder="请选择执行月份" :aria-label="detailMonthRequired ? '选择执行月份（必填）' : '选择执行月份'" :aria-invalid="planningFieldMissing('执行月份')" :aria-describedby="planningFieldMissing('执行月份') ? 'requirement-planning-error' : ''" control-height="35px" teleport-menu />
              </div>

            </div>
          </section>

          <section v-if="!selectedMallPending && canMaintainRequirementAttachments(selectedRequirement)" class="product-edit-card product-edit-attachments">
            <header class="product-edit-card-head">
              <h3>附件</h3>
              <small>{{ selectedRequirement.attachments?.length || 0 }} 个</small>
            </header>
            <div v-if="selectedRequirement.attachments?.length" class="product-attachment-list">
              <div v-for="attachment in selectedRequirement.attachments" :key="attachment.id" class="product-attachment-row">
                <ProductAttachmentLink :attachment="attachment" />
                <button
                  type="button"
                  class="product-icon-button product-icon-button--danger"
                  title="解除附件关联"
                  :aria-label="`解除附件关联：${attachment.name || attachment.originalName}`"
                  :disabled="saving || selectedRequirementAttachmentBusy"
                  @click="unlinkRequirementAttachment(attachment)"
                >
                  <X :size="13" />
                </button>
              </div>
            </div>
            <div v-else class="product-attachment-empty">暂无附件</div>
            <ProductAttachmentPicker
              id="requirement-edit-attachments"
              dropzone
              paste-hint
              :disabled="saving || selectedRequirementAttachmentBusy"
              @change="uploadRequirementAttachment"
            />
          </section>

          <section class="product-edit-card" aria-labelledby="requirement-detail-product-edit-heading">
            <header class="product-edit-card-head">
              <h3 id="requirement-detail-product-edit-heading">
                产品归属
                <em class="product-required-mark" aria-hidden="true">*</em>
                <span class="sr-only">（必填）</span>
              </h3>
            </header>
            <div  class="product-source-form">
              <p class="product-edit-projects-hint">当前归属：{{ requirementScopePath(selectedRequirement) || '历史快照缺失' }}</p>
              <RequirementProductOwnershipPicker
                :key="selectedRequirement.id"
                :initial-scope="detailDirectoryScope(selectedRequirement)"
                :initial-requirement="selectedRequirement"
                :model-value="detailDirectoryScope(detailDraft)"
                :current-label="requirementScopePath(detailDraft) || '历史快照缺失'"
                :selected-product="detailSelectedProduct"
                :product-type="canManageSelectedRequirement ? '' : CUSTOM_PRODUCT_TREE_TYPE_HARDWARE"
                :disabled="saving"
                @change="changeDetailProductOwnership"
              />
              <div v-if="detailMallSoftwareReviewRequired" class="product-transfer-review-notice" role="status" aria-labelledby="requirement-software-review-heading">
                <CircleAlert :size="16" aria-hidden="true" />
                <div>
                  <strong id="requirement-software-review-heading">审核通过后转为软件需求</strong>
                  <p id="requirement-software-review-action">
                    <template v-if="canReviewSelectedMall">点击“确认通过并转软件”，完成审核并进入软件需求的“未排期”阶段。普通保存暂不可用。</template>
                    <template v-else-if="selectedMallPending">当前需求须审核通过后才能转为软件需求，请由具有审核权限的人员处理。普通保存暂不可用。</template>
                    <template v-else>当前需求已驳回，请重新提交并审核通过后再转为软件需求。普通保存暂不可用。</template>
                  </p>
                  <p class="product-transfer-review-note">编号、内容、附件及关联保留；关联范围不匹配时无法转换。</p>
                </div>
              </div>
              <p v-else-if="detailTargetsSoftware" class="product-edit-projects-hint" role="status">
                保存后将转为软件需求，并保留编号、内容、附件及关联；关联范围不匹配时无法更改。
              </p>
              <label v-if="detailProductStageResetRequired && !detailMallSoftwareReviewRequired" class="product-form-field">
                <span><input v-model="detailProductStageResetConfirmed" type="checkbox" :disabled="saving" />确认转为软件需求后将“{{ selectedRequirement.stage }}”改为“未排期”；此勾选仅用于“保存”，不代表审核通过。</span>
              </label>
            </div>
          </section>

          <section v-if="!selectedMallPending && selectedRequirementProjects.length" class="product-edit-card product-edit-projects">
            <div class="product-edit-projects-head">
              <h3>关联项目</h3>
              <small>{{ selectedRequirementProjects.length }} 个</small>
            </div>
            <div class="product-edit-project-list">
              <article
                v-for="project in selectedRequirementProjects"
                :key="project.id"
                :class="{ 'is-pending-unlink': projectPendingUnlink(project.id) }"
              >
                <div>
                  <RequirementProjectLink :project="project" :enabled="true" :disabled="saving"
                    @open-project="emit('open-project', $event)"><strong>{{ project.name || "未命名项目" }}</strong></RequirementProjectLink>
                  <span>{{ project.projectNo || project.id }} · {{ project.status || "未指定状态" }}</span>
                  <span class="product-relation-sources"><em v-for="label in requirementRelationLabels(project)" :key="label">{{ label }}</em></span>
                </div>
                <button
                  v-if="canUnlinkRequirementProject(project)"
                  type="button"
                  class="product-button product-button--danger-quiet product-project-unlink-button"
                  :disabled="saving"
                  @click="toggleProjectUnlink(project.id)"
                >
                  <X :size="14" />{{ projectPendingUnlink(project.id) ? "撤销" : "取消关联" }}
                </button>
              </article>
            </div>
            <p v-if="pendingProjectUnlinkIds.length" class="product-edit-projects-hint">
              已标记 {{ pendingProjectUnlinkIds.length }} 个项目，点击保存后取消关联。
            </p>
          </section>
        </div>

        <div v-else class="product-drawer-body product-detail-body">
          <div class="product-detail-title-block">
            <span class="product-priority-mark" :class="priorityClass(selectedRequirement.priority)" :data-requirement-priority="selectedRequirement.priority || ''">{{ selectedRequirement.priority }}</span>
            <h3>{{ selectedRequirement.title }}</h3>
            <span class="product-detail-id">{{ selectedRequirement.id }}</span>
          </div>
          <section class="product-detail-card" data-detail-section="basic" aria-labelledby="requirement-detail-basic-heading">
            <header class="product-detail-card-head"><h3 id="requirement-detail-basic-heading">基础信息</h3></header>
            <div class="product-detail-grid product-detail-basic-grid">
              <div><span>硬件需求类型</span><strong>{{ selectedRequirement.requirementType || "未指定类型" }}</strong></div>
              <div><span>硬件需求阶段</span><strong class="product-status-tag" :class="requirementStageToneClass(requirementStage(selectedRequirement))" :data-requirement-stage="requirementStage(selectedRequirement)">{{ requirementStage(selectedRequirement) || "未指定阶段" }}</strong></div>
              <div><span>提交日期</span><strong>{{ formatDate(selectedRequirement.submitDate) }}</strong></div>
              <div><span>创建人</span><strong>{{ requirementCreator(selectedRequirement) }}</strong></div>
            </div>
          </section>

          <section class="product-detail-card" data-detail-section="content" aria-labelledby="requirement-detail-content-heading">
            <header class="product-detail-card-head"><h3 id="requirement-detail-content-heading">硬件需求内容</h3></header>
            <div class="product-detail-content-list">
              <div class="product-detail-content-item">
                <span>硬件需求描述</span>
                <RequirementRichTextContent :content="selectedRequirement.description" empty-text="暂无硬件需求描述" />
              </div>
              <div class="product-detail-content-item">
                <span>预期结果</span>
                <RequirementRichTextContent :content="selectedRequirement.expectedOutcome" empty-text="暂无预期结果" />
              </div>
            </div>
          </section>

          <section class="product-detail-card" data-detail-section="product" aria-labelledby="requirement-detail-product-heading">
            <header class="product-detail-card-head"><h3 id="requirement-detail-product-heading">产品归属</h3></header>
            <div class="product-detail-grid">
              <div><span>归属层级</span><strong>{{ requirementScopeLabel(selectedRequirement.productScopeLevel) }}</strong></div>
              <div><span>产品来源</span><strong>{{ selectedRequirement.productSource === "custom" ? "自定义产品树" : "产品档案" }}</strong></div>
              <div class="product-detail-grid-wide"><span>归属路径</span><strong>{{ requirementScopePath(selectedRequirement) || "历史快照缺失" }}</strong></div>
            </div>
            <div v-if="selectedRequirementProductPreview" class="product-detail-product-preview" aria-label="具体产品">
              <span class="product-detail-product-label">具体产品</span>
              <article
                class="product-detail-product-row"
                :class="{
                  'is-historical': selectedRequirementProductPreview.isHistorical,
                  'is-inactive': selectedRequirementProductPreview.isActive === false,
                }"
              >
                <ProductCatalogCardSummary :product="selectedRequirementProductPreview" />
                <span class="product-detail-product-state">{{ selectedRequirementProductStatus }}</span>
                <span class="product-detail-product-code" :title="selectedRequirementProductPreview.kingdeeCode || '未编码'">
                  {{ selectedRequirementProductPreview.kingdeeCode || "未编码" }}
                </span>
              </article>
            </div>
          </section>

          <section class="product-detail-card" data-detail-section="schedule" aria-labelledby="requirement-detail-schedule-heading">
            <header class="product-detail-card-head"><h3 id="requirement-detail-schedule-heading">执行安排</h3></header>
            <div class="product-detail-grid">
              <div :class="{ 'product-detail-grid-wide': true }"><span>执行月份</span><strong>{{ formatDevelopmentPeriod(selectedRequirement.targetMonth) || "未设置月份" }}</strong></div>

            </div>
          </section>

          <section class="product-detail-card product-linked-project-section" data-detail-section="projects" aria-labelledby="requirement-detail-projects-heading">
            <header class="product-detail-card-head">
              <h3 id="requirement-detail-projects-heading">关联项目</h3>
              <small>{{ selectedRequirementProjects.length }} 个</small>
            </header>
            <div v-if="selectedRequirementProjects.length" class="product-linked-project-list">
              <article v-for="project in selectedRequirementProjects" :key="project.id">
                <RequirementProjectLink :project="project" :enabled="true" :disabled="saving"
                  @open-project="emit('open-project', $event)">
                  <div class="product-linked-project-head"><strong>{{ project.name || "未命名项目" }}</strong><span>{{ project.status || "未指定状态" }}</span></div>
                  <div class="product-linked-project-meta"><span>{{ project.projectNo || project.id }}</span><span>{{ project.projectType || project.type || "未指定类型" }}</span><span>{{ project.owner || "未指定负责人" }}</span><span v-for="label in requirementRelationLabels(project)" :key="label">{{ label }}</span></div>
                </RequirementProjectLink>
              </article>
            </div>
            <div v-else class="product-linked-project-empty">该硬件需求当前未关联项目</div>
          </section>

          <section class="product-detail-card product-detail-attachments" data-detail-section="attachments" aria-labelledby="requirement-detail-attachments-heading">
            <header class="product-detail-card-head">
              <h3 id="requirement-detail-attachments-heading">附件</h3>
              <small>{{ selectedRequirement.attachments?.length || 0 }} 个</small>
            </header>
            <div v-if="selectedRequirement.attachments?.length" class="product-attachment-list"><div v-for="attachment in selectedRequirement.attachments" :key="attachment.id" class="product-attachment-row"><ProductAttachmentLink :attachment="attachment" /></div></div>
            <div v-else class="product-attachment-empty">暂无附件</div>
          </section>

          <div v-if="!selectedMallPending" class="product-detail-callout">
            <CheckCircle2 :size="17" />
            <span>硬件需求信息已完成基础收集，可进入评审和排期流程。</span>
          </div>
        </div>

        <footer class="product-drawer-foot">
          <template v-if="deleteConfirmOpen && canManageSelectedRequirement">
            <div class="product-drawer-actions">
              <span class="product-delete-hint">确认删除这条硬件需求？</span>
              <button type="button" class="product-button product-button--quiet" @click="deleteConfirmOpen = false">取消</button>
              <button type="button" class="product-button product-button--danger" :disabled="selectedRequirementAttachmentBusy" @click="confirmDelete">确认删除</button>
            </div>
          </template>
          <template v-else-if="drawerEditing">
            <div v-if="selectedMallPending" class="product-drawer-actions product-drawer-actions--edit product-mall-pending-desktop-actions">
              <button v-if="canReviewSelectedMall" type="button" class="product-button product-button--danger-quiet" :disabled="saving" data-ai-action="requirement.mall-pending.reject" @click="requestMallRejection">驳回</button>
              <button type="button" class="product-button product-button--quiet" :disabled="saving" @click="requestCancelDetailEdit">取消</button>
              <button v-if="canEditSelectedMall" type="button" class="product-button product-button--quiet" :disabled="saving || detailMallSoftwareReviewRequired" :aria-describedby="detailMallSoftwareReviewRequired ? 'requirement-software-review-action' : undefined" data-ai-action="requirement.mall-pending.save" @click="saveDetail"><Check :size="15" />{{ saving ? "保存中" : "保存" }}</button>
              <button v-if="canReviewSelectedMall && !detailTargetsSoftware" type="button" class="product-button product-button--quiet" :disabled="saving" data-ai-action="requirement.mall-pending.approve-only" @click="approveMallRequirement({ approvalMode: 'approveOnly' })">仅通过</button>
              <button v-if="canReviewSelectedMall" type="button" class="product-button product-button--primary" :class="{ 'product-button--transfer-approval': detailTargetsSoftware }" :disabled="saving" :aria-describedby="detailMallSoftwareReviewRequired ? 'requirement-software-review-action' : undefined" data-ai-action="requirement.mall-pending.approve" @click="approveMallRequirement">{{ detailTargetsSoftware ? '确认通过并转软件' : '确认通过并排期' }}</button>
            </div>
            <div v-else class="product-drawer-actions product-drawer-actions--edit">
              <button type="button" class="product-button product-button--quiet" :disabled="saving" @click="requestCancelDetailEdit">取消</button>
              <button type="button" class="product-button product-button--primary" :disabled="saving || (detailMallSoftwareReviewRequired)" :aria-describedby="detailMallSoftwareReviewRequired ? 'requirement-software-review-action' : undefined" @click="saveDetail"><Check :size="15" />{{ saving ? "提交中" : "保存" }}</button>
            </div>
          </template>
          <template v-else>
            <div v-if="selectedMallPending" class="product-drawer-actions">
              <button v-if="canReviewSelectedMall" type="button" class="product-button product-button--danger-quiet" :disabled="saving" data-ai-action="requirement.mall-pending.reject" @click="requestMallRejection">驳回</button>
              <button v-if="canEditSelectedMall" type="button" class="product-button product-button--quiet product-mall-pending-desktop-only" :disabled="saving" data-ai-action="requirement.mall-pending.edit" @click="startMallPendingEdit"><Pencil :size="15" />修改</button>
              <button v-if="canReviewSelectedMall" type="button" class="product-button product-button--primary" :disabled="saving" data-ai-action="requirement.mall-pending.approve.open" @click="startMallApproval">通过并排期</button>
              <button v-if="canReviewSelectedMall" type="button" class="product-button product-button--quiet" :disabled="saving" data-ai-action="requirement.mall-pending.approve-only" @click="approveMallRequirement({ approvalMode: 'approveOnly' })">仅通过</button>
              <button v-if="canDirectProcessSelectedRequirement" type="button" class="product-button product-button--quiet" :disabled="saving || directProcessSaving" data-ai-action="requirement.direct-process.open" @click="openDirectProcess"><ArrowRightLeft :size="15" aria-hidden="true" />直接处理</button>
            </div>
            <div v-else class="product-drawer-actions">
              <button v-if="canManageSelectedRequirement" type="button" class="product-button product-button--danger-quiet" title="删除硬件需求" :disabled="saving || directProcessSaving || selectedRequirementAttachmentBusy" @click="deleteConfirmOpen = true"><Trash2 :size="15" />删除</button>
              <button v-if="canEditRequirement(selectedRequirement)" type="button" class="product-button product-button--quiet" :disabled="saving || directProcessSaving" @click="startDetailEdit"><Pencil :size="15" />编辑</button>
              <button v-if="canDiscussSelectedRequirement" type="button" class="product-button product-button--quiet product-discussion-button" :disabled="saving || directProcessSaving" :aria-busy="saving" data-ai-action="requirement.discussion.join" @click="joinDiscussion">加入讨论</button>
              <button v-if="canScheduleSelectedRequirement" ref="scheduleRequirementButton" type="button" class="product-button product-button--quiet" :disabled="saving || directProcessSaving" @click="markScheduled"><Clock3 :size="15" />加入排期</button>
              <button v-if="canConvertSelectedRequirement" type="button" class="product-button product-button--primary" :disabled="saving || directProcessSaving" @click="openConvertProject">转项目<ArrowRight :size="15" /></button>
              <button v-if="canDirectProcessSelectedRequirement" type="button" class="product-button product-button--quiet" :disabled="saving || directProcessSaving" data-ai-action="requirement.direct-process.open" @click="openDirectProcess"><ArrowRightLeft :size="15" aria-hidden="true" />直接处理</button>
            </div>
          </template>
        </footer>
        </aside>
    </DevManagementDetailDrawer>

    <Teleport to="body">
      <DevManagementLayerTransition kind="dialog">
        <div v-if="rejectDialogOpen" class="product-modal-layer product-review-layer">
        <section class="product-new-modal product-reject-modal" role="dialog" aria-modal="true" aria-labelledby="requirement-reject-title" :aria-busy="saving" data-dev-management-layer-panel @keydown="handleRejectDialogKeydown">
          <header class="product-modal-head">
            <h2 id="requirement-reject-title">驳回硬件需求</h2>
            <button type="button" class="product-icon-button" title="关闭弹窗" aria-label="关闭驳回弹窗" :disabled="saving" @click="closeRejectDialog()"><X :size="18" /></button>
          </header>
          <div class="product-modal-body product-form-body">
            <div v-if="previousRejectionReason" class="product-form-field product-reject-previous">
              <span>上次驳回原因</span>
              <p>{{ previousRejectionReason }}</p>
            </div>
            <label class="product-form-field" for="requirement-reject-reason">
              <span>驳回原因 <em>*</em></span>
              <textarea id="requirement-reject-reason" ref="rejectReasonInput" v-model="rejectReason" rows="4" maxlength="1000" required :disabled="saving" :aria-invalid="Boolean(rejectError)" :aria-describedby="rejectError ? 'requirement-reject-error' : undefined" @input="rejectError = ''" />
            </label>
            <p v-if="rejectError" id="requirement-reject-error" class="pd-requirement-form-error" role="alert">{{ rejectError }}</p>
          </div>
          <footer class="product-modal-foot">
            <button type="button" class="product-button product-button--quiet product-reject-quick-reply" :disabled="saving" @click="fillRejectQuickReply"><MessageSquareReply :size="15" aria-hidden="true" />快速回复</button>
            <button type="button" class="product-button product-button--quiet" :disabled="saving" @click="closeRejectDialog()">取消</button>
            <button type="button" class="product-button product-button--danger" :disabled="saving" @click="submitMallRejection">{{ saving ? "提交中" : "确认驳回" }}</button>
          </footer>
        </section>
        </div>
      </DevManagementLayerTransition>
    </Teleport>

    <DevManagementLayerTransition kind="dialog">
      <div v-if="newRequirementOpen && canCreateRequirements" class="product-modal-layer">
      <section class="product-new-modal" role="dialog" aria-modal="true" :aria-label="newRequirementCreatesSoftware ? '新增软件需求' : '新增硬件需求'" data-dev-management-layer-panel>
        <header class="product-modal-head">
          <div><h2>{{ newRequirementCreatesSoftware ? '新增软件需求' : '新增硬件需求' }}</h2></div>
          <button type="button" class="product-icon-button" title="关闭弹窗" aria-label="关闭弹窗" @click="closeNewRequirement"><X :size="18" /></button>
        </header>
        <div class="product-modal-body product-form-body">
          <RequirementCreateFields ref="newRequirementNameInput" :draft="newDraft" :kind="newRequirementCreatesSoftware ? 'software' : 'hardware'" :type-options="requirementTypeOptions" :priority-options="priorityOptions.slice(1)" :month-options="selectableDevelopmentPeriodOptions" :disabled="saving" :wide-schedule="true">
          </RequirementCreateFields>

          <section class="product-edit-card">
            <header class="product-edit-card-head">
              <h3>
                产品归属
                <em class="product-required-mark" aria-hidden="true">*</em>
                <span class="sr-only">（必填）</span>
              </h3>
              <span v-if="newRequirementProductLocked" class="product-locked-badge"><Lock :size="13" />已锁定</span>
            </header>
            <div v-if="newDraft.productSource !== 'custom' && productError" class="pd-api-state offline" role="alert">
              <span>产品档案加载失败：{{ productError }}</span>
              <button type="button" class="pd-text-button" :disabled="productLoading" @click="retryProductCatalog">{{ productLoading ? "重试中" : "重试" }}</button>
            </div>
            <p v-if="newRequirementCreatesSoftware" class="product-edit-projects-hint" role="status">该档案范围已被软件产品关联，创建的记录归为软件需求，保留原档案归属并可在此打开软件详情。</p>
            <div v-if="newRequirementProductLocked" class="product-locked-scope" role="group" :aria-label="`已锁定的${newRequirementCreatesSoftware ? '软件' : '硬件'}需求产品归属`">
              <div><span>产品来源</span><strong>{{ newDraft.productSource === "custom" ? "自定义产品树" : "产品档案" }}</strong></div>
              <div><span>归属层级</span><strong>{{ requirementScopeLabel(newDraft.productScopeLevel) }}</strong></div>
              <div class="product-locked-scope-path"><span>归属路径</span><strong>{{ requirementScopePath(newDraft) }}</strong></div>
              <section v-if="newRequirementLockedProductPreview" class="product-locked-product-preview" aria-labelledby="new-requirement-locked-product-label">
                <span id="new-requirement-locked-product-label" class="product-locked-product-label">锁定产品</span>
                <article
                  class="product-locked-product-card"
                  :class="{
                    'is-historical': newRequirementLockedProductPreview.isHistorical,
                    'is-inactive': newRequirementLockedProductPreview.isActive === false,
                  }"
                >
                  <ProductCatalogCardSummary :product="newRequirementLockedProductPreview" />
                  <span class="product-locked-product-state">{{ newRequirementLockedProductStatus }}</span>
                  <span class="product-locked-product-code" :title="newRequirementLockedProductPreview.kingdeeCode || '未编码'">
                    {{ newRequirementLockedProductPreview.kingdeeCode || "未编码" }}
                  </span>
                </article>
              </section>
            </div>
            <div v-else class="product-source-form">
              <div class="product-source-switch" role="group" aria-label="选择产品来源">
                <button type="button" :class="{ active: newDraft.productSource !== 'custom' }" :aria-pressed="newDraft.productSource !== 'custom'" :disabled="saving" @click="changeNewRequirementProductSource('archive')">产品档案</button>
                <button type="button" :class="{ active: newDraft.productSource === 'custom' }" :aria-pressed="newDraft.productSource === 'custom'" :disabled="saving" @click="changeNewRequirementProductSource('custom')">自定义产品树</button>
              </div>
              <div v-if="newDraft.productSource !== 'custom'" class="product-form-grid">
                <div class="product-form-field">
                <span>产品域</span>
                <ProductFilterSelect :model-value="newDraft.productDomain" :options="productDomainOptions" :disabled="saving || productLoading || Boolean(productError)" placeholder="待补充" search-placeholder="搜索产品域" aria-label="选择产品域" control-height="35px" teleport-menu @change="changeNewRequirementProductScope('domain', $event)" />
                </div>
                <div class="product-form-field">
                <span>二级分类</span>
                <ProductFilterSelect :model-value="productCategoryAPathValue(newDraft)" :options="newProductCategoryAOptions" :disabled="saving || productLoading || Boolean(productError)" placeholder="待补充" search-placeholder="搜索产品域或二级分类" aria-label="选择二级分类" control-height="35px" menu-width="360px" teleport-menu @change="changeNewRequirementProductScope('categoryA', $event)" />
                </div>
                <div class="product-form-field">
                <span>产品分类</span>
                <ProductFilterSelect :model-value="productCategoryBPathValue(newDraft)" :options="newProductCategoryBOptions" :disabled="saving || productLoading || Boolean(productError)" placeholder="待补充" search-placeholder="搜索完整分类路径" aria-label="选择产品分类" control-height="35px" menu-width="420px" teleport-menu @change="changeNewRequirementProductScope('categoryB', $event)" />
                </div>
                <div v-if="newDraft.productCategoryB && fourthOptions(newDraft).length > 1" class="product-form-field">
                  <span>四级分类</span>
                  <ProductFilterSelect :model-value="newDraft.levelFour || ''" :options="fourthOptions(newDraft)" :disabled="saving" aria-label="选择四级分类" placeholder="整个三级分类" @change="changeNewRequirementProductScope('levelFour', $event)" />
                </div>
                <RequirementProductCardPicker
                  v-if="newDraft.productDomain && newDraft.productCategoryA && newDraft.productCategoryB"
                  :model-value="newDraft.productArchiveId || ''"
                  :products="newProductChoices"
                  :category-path="newProductCategoryPath"
                  :disabled="saving"
                  @change="changeNewRequirementProduct"
                />
              </div>
              <div v-else class="product-form-grid">
                <div class="product-form-field product-form-field--wide">
                  <span>自定义产品树</span>
                  <ProductFilterSelect :model-value="newDraft.customTreeId ? String(newDraft.customTreeId) : ''" :options="customTreeSelectOptions" clear-value="" :disabled="saving || customTreeChoiceLoading" placeholder="请选择产品树" search-placeholder="搜索产品树" aria-label="选择自定义产品树" control-height="35px" teleport-menu @change="changeNewRequirementCustomTree" />
                </div>
                <div v-if="newDraft.customTreeId" class="product-form-field product-form-field--wide">
                  <span>归属节点</span>
                  <ProductFilterSelect :model-value="newDraft.customScopeNodeId ? String(newDraft.customScopeNodeId) : ''" :options="customNodeSelectOptions" clear-value="" :disabled="saving || customTreeChoiceLoading" placeholder="请选择产品域、目录或产品" search-placeholder="搜索节点或完整路径" aria-label="选择自定义产品归属节点" control-height="35px" menu-width="460px" teleport-menu @change="changeNewRequirementCustomNode" />
                </div>
                <div v-if="customTreeChoiceError" class="pd-api-state offline product-form-field--wide" role="alert">
                  <span>{{ customTreeChoiceError }}</span>
                  <button type="button" class="pd-text-button" :disabled="customTreeChoiceLoading" @click="newDraft.customTreeId ? changeNewRequirementCustomTree(newDraft.customTreeId) : loadCustomTreeChoices()">{{ customTreeChoiceLoading ? "重试中" : "重试" }}</button>
                </div>
              </div>
            </div>
          </section>
        </div>
        <footer class="product-modal-foot"><button type="button" class="product-button product-button--quiet" @click="closeNewRequirement">取消</button><button type="button" class="product-button product-button--primary" :disabled="saving || !newRequirementValid" @click="createRequirementItem"><Plus :size="15" />创建{{ newRequirementCreatesSoftware ? '软件' : '硬件' }}需求</button></footer>
      </section>
      </div>
    </DevManagementLayerTransition>

    <DevManagementLayerTransition kind="dialog">
      <div v-if="convertProjectOpen && canConvertRequirements" class="product-modal-layer product-convert-layer">
      <section class="product-new-modal product-convert-modal" role="dialog" aria-modal="true" aria-label="硬件需求转项目" :aria-busy="convertProjectLoading || saving" data-dev-management-layer-panel>
        <header class="product-modal-head">
          <div><h2>硬件需求转项目</h2></div>
          <div class="product-convert-head-actions">
            <button v-if="canCreateProjects" type="button" class="product-button product-button--primary" :disabled="convertProjectLoading || saving" @click="openProjectCreation"><Plus :size="15" />创建项目</button>
            <button type="button" class="product-icon-button" title="关闭弹窗" aria-label="关闭弹窗" :disabled="saving" @click="closeConvertProject"><X :size="18" /></button>
          </div>
        </header>
        <div class="product-modal-body">
          <section class="product-convert-section">
            <h3>关联现有项目</h3>
            <label class="product-convert-search">
              <Search :size="15" />
              <input v-model="convertProjectSearch" type="search" placeholder="搜索项目编号、名称、客户或产品" :disabled="convertProjectLoading || saving" />
            </label>
            <div class="product-convert-panel">
              <div v-if="convertProjectLoading" class="product-convert-empty">正在加载现有项目...</div>
              <div v-else-if="!convertProjectItems.length" class="product-convert-empty">暂无可关联项目，可先创建项目。</div>
              <div v-else-if="!filteredConvertProjectItems.length" class="product-convert-empty">没有匹配的项目。</div>
              <div v-else class="product-choice-list">
                <ProjectConversionCandidateCard
                  v-for="project in filteredConvertProjectItems"
                  :key="project.id"
                  :project="project"
                  :selected-project-id="selectedConvertProjectId"
                  radio-name="hardware-convert-project"
                  :disabled="saving"
                  @select="selectConvertProject"
                />
              </div>
            </div>
          </section>
        </div>
        <footer class="product-modal-foot">
          <button type="button" class="product-button product-button--quiet" :disabled="saving" @click="closeConvertProject">取消</button>
          <button type="button" class="product-button product-button--primary" :disabled="saving || convertProjectLoading || !selectedConvertProjectId" @click="submitConvertProject"><Check :size="15" />确认转项目</button>
        </footer>
      </section>
      </div>
    </DevManagementLayerTransition>

    <ProjectCreateDialog
      ref="conversionProjectDialogRef"
      :open="createProjectOpen"
      :session="session"
      :initial-product="conversionInitialProduct"
      @close="createProjectOpen = false"
      @created="handleConvertProjectCreated"
      @error="notify"
    />

    <RequirementDirectProcessDialog
      v-model:target-stage="directProcessTargetStage"
      :open="directProcessOpen"
      entity-label="硬件需求"
      :current-stage="selectedRequirement?.stage || ''"
      :stage-options="directProcessStageOptions"
      :busy="directProcessSaving"
      :error-message="directProcessError"
      action-prefix="requirement.direct-process"
      @cancel="closeDirectProcess"
      @confirm="submitDirectProcess"
    />

    <UnsavedChangesDialog
      :open="Boolean(requirementBatchConfirmation)"
      :title="requirementBatchConfirmation?.title || ''"
      :message="requirementBatchConfirmation?.message || ''"
      :error-message="requirementBatchError"
      cancel-text="取消"
      :confirm-text="requirementBatchConfirmation?.confirmText || '确认应用'"
      confirm-tone="primary"
      appearance="dev-management"
      :busy="requirementBatchSaving"
      :restore-focus="active"
      :fallback-focus-selector="requirementBatchConfirmationFocusSelector"
      :z-index="2300"
      @cancel="cancelRequirementBatchUpdate"
      @confirm="applyRequirementBatchUpdate"
    />

    <UnsavedChangesDialog
      :open="pendingPlanningDialogOpen"
      title="硬件需求信息尚未完整"
      :message="pendingPlanningDialogMessage"
      cancel-text="暂不处理"
      confirm-text="去补充"
      confirm-tone="primary"
      :restore-focus="active"
      :z-index="2300"
      @cancel="cancelPendingPlanningCompletion"
      @confirm="openPendingPlanningEditor"
    />

    <UnsavedChangesDialog
      :open="editExitDialogOpen"
      :title="editExitDialogTitle"
      :message="editExitDialogMessage"
      cancel-text="继续编辑"
      discard-text="不保存"
      confirm-text="保存"
      confirm-tone="primary"
      :busy="saving"
      :z-index="2300"
      @cancel="continueDetailEditing"
      @discard="discardDetailChanges"
      @confirm="saveDetailAndContinue"
    />

    <UnsavedChangesDialog
      :open="newRequirementExitConfirmOpen"
      :title="`创建${newRequirementCreatesSoftware ? '软件' : '硬件'}需求？`"
      :message="`新增${newRequirementCreatesSoftware ? '软件' : '硬件'}需求表单中有未提交的内容。可以创建需求、放弃草稿或继续填写。`"
      cancel-text="继续填写"
      discard-text="放弃创建"
      :confirm-text="`创建${newRequirementCreatesSoftware ? '软件' : '硬件'}需求`"
      confirm-tone="primary"
      :confirm-disabled="!newRequirementValid"
      :busy="saving"
      :z-index="2300"
      @cancel="continueNewRequirement"
      @discard="discardNewRequirement"
      @confirm="createRequirementFromExit"
    />

    <UnsavedChangesDialog
      :open="convertProjectExitConfirmOpen"
      title="保存硬件需求关联？"
      message="关联项目已经改变。确认后关联当前项目，或不保存并关闭。"
      cancel-text="继续选择"
      discard-text="不保存"
      confirm-text="确认关联"
      confirm-tone="primary"
      :confirm-disabled="!selectedConvertProjectId"
      :busy="saving || convertProjectLoading"
      :z-index="2300"
      @cancel="continueConvertProject"
      @discard="discardConvertProject"
      @confirm="saveConvertProjectFromExit"
    />

    <SoftwareArchiveDetail v-if="softwareDetailId" ref="softwareDetailRef" detail-only
      :active="props.active" :session="session" :detail-software-defect-id="softwareDetailId"
      :shared-state="softwareDetailState" :shared-notify="notify"
      @close-detail="closeSoftwareArchiveDetail"
      @product-changed="closeSoftwareArchiveDetail"
      @open-project="emit('open-project', $event)"
      @project-saved="(project) => emit('project-saved', project)" />
  </div>
</template>

<style scoped>
.product-requirements-board {
  display: flex;
  min-width: 0;
  min-height: 0;
  height: 100%;
  flex-direction: column;
  overflow: hidden;
  padding: 16px 18px 18px;
  color: #172238;
}
.pd-requirement-refresh-error { display: flex; flex: 0 0 auto; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid #fed7d7; background: #fff5f5; padding: 8px 14px; color: #a22937; font-size: 12px; line-height: 18px; }

.product-requirements-board--detail-only {
  width: 0;
  height: 0;
  overflow: visible;
  padding: 0;
}

.product-requirements-panel {
  display: flex;
  min-height: 0;
  flex: 1 1 auto;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid #d8e0ea;
  border-radius: 8px;
  background: #ffffff;
  box-shadow: 0 5px 18px rgb(15 23 42 / 4%);
}

.product-panel-head {
  display: grid;
  grid-template-columns: 1fr auto;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  flex: 0 0 auto;
  border-bottom: 1px solid #d8e0ea;
  padding: 14px 14px 10px;
}

.product-panel-title-row { display: flex; align-items: center; gap: 8px; }
.product-panel-head h2 {
  color: var(--pd-page-title-color);
  font-family: var(--pd-title-font-family);
  font-size: var(--pd-page-title-size);
  font-weight: var(--pd-page-title-weight);
  line-height: var(--pd-page-title-line-height);
  letter-spacing: 0;
}
.product-count-badge { min-width: 25px; border-radius: 999px; background: #eff6ff; padding: 1px 7px; color: #2563eb; font-size: 11px; font-weight: 800; line-height: 18px; text-align: center; }
.product-panel-head h2,
.product-drawer-head h2,
.product-modal-head h2 {
  margin: 0;
  font-weight: 800;
}
.product-drawer-head h2, .product-modal-head h2 { color: #0f172a; }
.product-panel-head p { margin: 0; color: #64748b; font-size: 12px; line-height: 18px; }

.product-button,
.product-icon-button,
.product-view-tabs button {
  appearance: none;
  border: 0;
  cursor: pointer;
}

.product-button { display: inline-flex; min-height: 34px; align-items: center; justify-content: center; gap: 6px; border: 1px solid #dbe5ef; border-radius: 6px; padding: 0 12px; color: #475569; background: #ffffff; font-size: 12px; font-weight: 750; white-space: nowrap; transition: border-color .15s ease, background .15s ease, color .15s ease, box-shadow .15s ease; }
.product-button:hover { border-color: #93c5fd; background: #f8fbff; color: #1d4ed8; }
.product-button--primary { border-color: #2563eb; background: #2563eb; color: #ffffff; box-shadow: 0 3px 8px rgb(37 99 235 / 18%); }
.product-button--primary:hover { border-color: #1d4ed8; background: #1d4ed8; color: #ffffff; }
.product-button--quiet { background: #f8fafc; }
.product-button--danger { border-color: #fecaca; background: #dc2626; color: #ffffff; }
.product-button--danger:hover { border-color: #b91c1c; background: #b91c1c; color: #ffffff; }
.product-button--danger-quiet { border-color: #fecaca; background: #fef2f2; color: #dc2626; }
.product-button--danger-quiet:hover { border-color: #fca5a5; background: #fee2e2; color: #b91c1c; }
.product-button:disabled { cursor: not-allowed; opacity: .58; }
.product-requirement-batch-toggle.is-active { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }

.product-toolbar { display: flex; flex: 0 0 auto; flex-wrap: wrap; align-items: center; gap: 8px; border-bottom: 1px solid #d8e0ea; background: #f8fafc; padding: 12px 14px; }
.product-search-field { display: flex; width: 280px; min-width: 200px; height: 34px; flex: 1 1 280px; align-items: center; gap: 7px; border: 1px solid #cfd8e3; border-radius: 7px; margin-left: auto; background: #ffffff; padding: 0 10px; color: #94a3b8; }
.product-search-field:focus-within { border-color: #60a5fa; box-shadow: 0 0 0 3px rgb(96 165 250 / 13%); }
.product-search-field > svg { flex: 0 0 auto; }
.product-search-field input { min-width: 0; width: 100%; border: 0; outline: 0; background: transparent; color: #334155; font-size: 13px; }
.product-search-field input::placeholder { color: #94a3b8; }
.product-search-tools { display: flex; width: 280px; min-width: 240px; height: 34px; flex: 1 1 280px; align-items: center; gap: 8px; margin-left: auto; }
.product-search-tools > .product-search-field { width: auto; min-width: 0; flex: 1 1 auto; margin-left: 0; }
.product-search-tools.has-content-filter { --mind-map-content-filter-width: 144px; --mind-map-search-min-width: 140px; min-width: calc(var(--mind-map-content-filter-width) + var(--mind-map-search-min-width) + 8px); }
.product-mind-map-content-filter { width: var(--mind-map-content-filter-width); flex: 0 0 var(--mind-map-content-filter-width); }
.product-toolbar-actions { display: flex; flex-shrink: 0; align-items: center; gap: 8px; margin-left: auto; }
.product-requirement-batch-toolbar { display: grid; flex: 0 0 auto; gap: 8px; border-bottom: 1px solid #bfdbfe; background: #eff6ff; padding: 10px 14px; }
.product-requirement-batch-controls { display: flex; min-width: max-content; flex-wrap: nowrap; align-items: center; gap: 8px; }
.product-requirement-batch-controls > strong { min-width: 82px; color: #1e3a8a; font-size: 12px; font-variant-numeric: tabular-nums; line-height: 18px; }
.product-requirement-batch-actions { display: grid; min-width: 0; grid-template-columns: max-content minmax(180px, 280px) minmax(0, 1fr) max-content; align-items: center; gap: 8px; }
.product-requirement-batch-actions.has-stage-control { grid-template-columns: max-content repeat(2, minmax(180px, 1fr)) minmax(0, 2fr) max-content; }
.product-requirement-batch-field { width: 100%; min-width: 0; }
.product-requirement-batch-apply { width: auto; justify-self: end; white-space: nowrap; }
.product-requirement-batch-operation-hint { margin: 0; color: #64748b; font-size: 12px; line-height: 18px; }
.product-requirement-batch-operation-hint.is-warning { color: #b45309; }
.product-requirement-batch-feedback { margin: 0; color: #1d4ed8; font-size: 12px; line-height: 18px; }
.product-requirement-batch-feedback.is-error { color: #b91c1c; }
.product-view-toolbar { display: flex; min-height: 48px; flex: 0 0 auto; flex-wrap: wrap; align-items: center; gap: 8px; border-bottom: 1px solid #d8e0ea; background: #ffffff; padding: 12px 14px; }
.product-view-tabs { display: flex; min-width: 0; flex-wrap: wrap; align-items: center; gap: 8px; }
.product-view-tabs button { min-height: 32px; border: 1px solid #cfd8e3; border-radius: 7px; background: #f8fafc; padding: 0 12px; color: #425064; font-size: 13px; white-space: nowrap; }
.product-view-tabs button:hover { border-color: #8aabff; background: #eef4ff; color: #1f57c9; }
.product-view-tabs button.active { border-color: #246bfe; background: #246bfe; color: #ffffff; }
.product-view-filter-group { display: grid; min-width: min(100%, 700px); flex: 1 1 720px; grid-template-columns: minmax(280px, 1.45fr) repeat(2, minmax(160px, 1fr)); align-items: center; gap: 8px; }
.product-requirement-type-filter,
.product-stage-filter { width: 100%; min-width: 0; }

.mind-map {
  min-height: 0;
  flex: 1 1 auto;
}
.product-mind-map-workspace { position: relative; display: flex; min-width: 0; flex-direction: column; overflow: hidden; background: #ffffff; }
.product-mind-map-content { min-height: 0; flex: 1 1 auto; }
.product-custom-tree-pending { display: grid; min-height: 320px; flex: 1 1 auto; place-items: center; background-color: var(--pd-canvas-surface-color); background-image: var(--pd-canvas-grid-image); background-size: 20px 20px; padding: 80px 20px 20px; color: var(--pd-canvas-muted-text-color); font-size: 11px; text-align: center; }
.product-custom-tree-pending.is-error { color: var(--pd-canvas-error-text-color); }

.product-requirement-list { background: #fbfdff; }
.dimension-board { --requirement-month-lane-width: 190px; --requirement-board-padding: 14px; --requirement-board-gap: 10px; min-width: 0; min-height: 0; flex: 1 1 auto; overflow: auto; overscroll-behavior: contain; background: #ffffff; padding: var(--requirement-board-padding); }
.dimension-board.has-fixed-month { overflow-x: hidden; }
.dimension-board-track { display: grid; min-width: 100%; min-height: 100%; grid-auto-flow: column; align-items: stretch; gap: var(--requirement-board-gap); }
.dimension-board-track.is-priority-columns { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.dimension-board-track.is-month-columns { grid-template-columns: repeat(12, minmax(190px, 1fr)); }
.dimension-board-track.is-stage-columns { grid-template-columns: repeat(var(--stage-lane-count, 1), minmax(220px, 1fr)); }
.dimension-board-track.is-self-made-columns { grid-template-columns: repeat(var(--self-made-lane-count, 1), minmax(220px, 1fr)); }
.dimension-board-track.is-type-columns { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.dimension-board-track.is-type-columns.has-other-type-lane { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.dimension-board-track.month-board { display: flex; width: max-content; flex-wrap: nowrap; align-items: stretch; }
.dimension-board-track.month-board .lane { flex: 0 0 var(--requirement-month-lane-width); min-width: var(--requirement-month-lane-width); }
.dimension-board-track.month-board .is-unplanned-month { position: sticky; left: var(--requirement-board-padding); z-index: 3; }
.lane { display: grid; grid-template-rows: auto minmax(min-content, 1fr); min-width: 0; border: 1px solid #d8e0ea; border-radius: 8px; background: #f8fafc; }
.lane.drop-active { border-color: #246bfe; background: #f7f9ff; box-shadow: inset 0 0 0 2px rgb(36 107 254 / 12%); }
.lane-head { min-height: 57px; padding: 10px; border-bottom: 1px solid #d8e0ea; border-radius: 8px 8px 0 0; background: #ffffff; }
.lane-head strong { display: block; color: #334155; font-size: 13px; }
.lane-head span { display: block; margin-top: 4px; color: #64748b; font-size: 12px; }
.lane-list { display: grid; align-content: start; gap: 8px; min-height: 150px; padding: 10px; }
.requirement-lane-group-section.is-plain,
.requirement-lane-group-section.is-plain > .requirement-lane-group-items { display: contents; }
.requirement-lane-group-section.is-collapsible { min-width: 0; overflow: hidden; border: 1px solid #dbe5ef; border-radius: 6px; background: #ffffff; }
.requirement-lane-group-toggle { appearance: none; display: grid; width: 100%; min-height: 38px; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: 7px; border: 0; background: #ffffff; padding: 7px 9px; color: #475569; cursor: pointer; text-align: left; }
.requirement-lane-group-toggle:hover { background: #f8fbff; color: #1d4ed8; }
.requirement-lane-group-toggle:focus-visible { outline: 2px solid #60a5fa; outline-offset: -2px; }
.requirement-lane-group-toggle > svg { transition: transform .15s ease; }
.requirement-lane-group-toggle[aria-expanded="true"] > svg { transform: rotate(90deg); }
.requirement-lane-group-toggle strong { min-width: 0; overflow: hidden; color: inherit; font-size: 12px; font-weight: 750; line-height: 18px; text-overflow: ellipsis; white-space: nowrap; }
.requirement-lane-group-toggle span { color: #64748b; font-size: 11px; line-height: 18px; white-space: nowrap; }
.requirement-lane-group-items { display: grid; gap: 8px; border-top: 1px solid #e5edf6; background: #f8fafc; padding: 8px; }
.requirement-lane-group-items > .product-group-empty { padding-block: 18px; }
.product-group-empty { padding: 30px 13px; color: #cbd5e1; font-size: 11px; text-align: center; }
.mini-requirement { position: relative; width: 100%; min-width: 0; overflow: hidden; border: 1px solid #d8e4ff; border-left: 4px solid #246bfe; border-radius: 6px; background: #f7f9ff; padding: 0; color: inherit; text-align: left; box-shadow: none; }
.mini-requirement:hover, .mini-requirement.active { border-color: #9eb8ff; background: #eef4ff; }
.mini-requirement.is-batch-selected { border-color: #60a5fa; background: #eff6ff; box-shadow: 0 0 0 2px rgb(37 99 235 / 13%); }
.mini-requirement.is-draggable { cursor: grab; }
.mini-requirement.is-dragging { border-color: #246bfe; background: #eaf1ff; cursor: grabbing; box-shadow: 0 0 0 2px rgb(36 107 254 / 16%); }
.mini-requirement.is-pending { border-color: #93a9d8; background: #f1f5ff; cursor: wait; }
.mini-requirement.priority-p0 { border-left-color: #e64b7a; }
.mini-requirement.priority-p1 { border-left-color: #c77816; }
.mini-requirement.priority-p2 { border-left-color: #246bfe; }
.mini-requirement.priority-p3 { border-left-color: #687386; }
.mini-requirement.priority-p0:hover, .mini-requirement.priority-p0.active { border-left-color: #c7255d; }
.mini-requirement.priority-p1:hover, .mini-requirement.priority-p1.active { border-left-color: #a95f0c; }
.mini-requirement.priority-p2:hover, .mini-requirement.priority-p2.active { border-left-color: #174ed9; }
.mini-requirement.priority-p3:hover, .mini-requirement.priority-p3.active { border-left-color: #4c5969; }
.mini-requirement-action { display: block; width: 100%; min-width: 0; border: 0; background: transparent; padding: 8px 10px 8px 12px; color: inherit; text-align: left; cursor: pointer; }
.mini-requirement.is-batch-mode .mini-requirement-action { padding-left: 39px; }
.mini-requirement-action:hover { background: rgb(239 246 255 / 62%); }
.mini-requirement-action:focus-visible { outline: 2px solid #2563eb; outline-offset: -2px; }
.mini-requirement-action:disabled { cursor: not-allowed; opacity: .62; }
.mini-requirement-selection { position: absolute; z-index: 2; top: 3px; left: 3px; display: inline-flex; width: 30px; height: 30px; align-items: center; justify-content: center; background: transparent; cursor: pointer; }
.mini-requirement-selection.is-disabled { cursor: not-allowed; opacity: .55; }
.mini-requirement-selection input { width: 18px; height: 18px; margin: 0; accent-color: #246bfe; cursor: inherit; }
.mini-requirement strong { display: block; overflow: hidden; margin: 0; color: #334155; text-overflow: ellipsis; white-space: normal; font-size: 12px; font-weight: 700; line-height: 17px; }
.mini-requirement-description { margin: 5px 0 0; overflow-wrap: anywhere; color: #64748b; font-size: 12px; line-height: 18px; white-space: pre-wrap; }
.mini-requirement-product { display: grid; min-width: 0; grid-template-columns: max-content minmax(0, 1fr); column-gap: 5px; margin-top: 6px; color: #475569; font-size: 11px; line-height: 16px; }
.mini-requirement-product b { color: #7c8797; font-weight: 600; }
.mini-requirement-product span { min-width: 0; overflow-wrap: anywhere; white-space: normal; }
.mini-requirement .tags { display: flex; align-items: center; gap: 5px; margin-top: 6px; }
.product-mini-tag { display: inline-flex; min-height: 20px; align-items: center; border-radius: 999px; padding: 0 7px; font-size: 11px; font-weight: 700; line-height: 1; }
.product-mini-tag.is-p0 { background: var(--pd-requirement-priority-background, #fce7ef); color: var(--pd-requirement-priority-text, #c7255d); }
.product-mini-tag.is-p1 { background: var(--pd-requirement-priority-background, #fff0dc); color: var(--pd-requirement-priority-text, #a95f0c); }
.product-mini-tag.is-p2 { background: var(--pd-requirement-priority-background, #e9f0ff); color: var(--pd-requirement-priority-text, #1f57c9); }
.product-mini-tag.is-p3 { background: var(--pd-requirement-priority-background, #eef2f6); color: var(--pd-requirement-priority-text, #4c5969); }
.mini-requirement .product-status-tag { height: 20px; border-radius: 999px; padding: 0 7px; font-size: 11px; }
.product-mindmap-requirement { cursor: pointer; }
.product-mindmap-requirement:hover, .product-mindmap-requirement.active { border-color: #9eb8ff; background: #eef4ff; }
.product-requirement-group + .product-requirement-group { border-top: 8px solid #eef3f9; }
.product-requirement-row { display: flex; min-height: 72px; align-items: center; gap: 13px; border-bottom: 1px solid #e8eef5; background: #ffffff; padding: 10px 20px; cursor: pointer; transition: background .14s ease, box-shadow .14s ease; }
.product-requirement-row:hover, .product-requirement-row.active { background: #f4f8ff; box-shadow: inset 3px 0 #2563eb; }
.product-priority-mark { display: inline-flex; width: 30px; height: 22px; flex-shrink: 0; align-items: center; justify-content: center; border-radius: 4px; font-size: 10px; font-weight: 850; line-height: 1; }
.product-priority-mark.is-p0 { background: var(--pd-requirement-priority-background, #fef2f2); color: var(--pd-requirement-priority-text, #dc2626); }
.product-priority-mark.is-p1 { background: var(--pd-requirement-priority-background, #fff7ed); color: var(--pd-requirement-priority-text, #ea580c); }
.product-priority-mark.is-p2 { background: var(--pd-requirement-priority-background, #e9f0ff); color: var(--pd-requirement-priority-text, #1f57c9); }
.product-priority-mark.is-p3 { background: var(--pd-requirement-priority-background, #f1f5f9); color: var(--pd-requirement-priority-text, #64748b); }
.product-requirement-main { min-width: 0; flex: 1; }
.product-requirement-title-line { display: flex; min-width: 0; align-items: center; gap: 8px; }
.product-requirement-title-line strong { overflow: hidden; color: #1e293b; font-size: 13px; font-weight: 750; line-height: 20px; text-overflow: ellipsis; white-space: nowrap; }
.product-status-tag { display: inline-flex; height: 21px; flex-shrink: 0; align-items: center; border: 1px solid transparent; border-radius: 4px; padding: 0 6px; font-size: 10px; font-weight: 750; line-height: 1; white-space: nowrap; }
.product-status-tag.is-review { border-color: var(--pd-requirement-stage-border, #fde68a); background: var(--pd-requirement-stage-background, #fffbeb); color: var(--pd-requirement-stage-text, #b45309); }
.product-status-tag.is-scheduled { border-color: var(--pd-requirement-stage-border, #bfdbfe); background: var(--pd-requirement-stage-background, #eff6ff); color: var(--pd-requirement-stage-text, #2563eb); }
.product-status-tag.is-progress { border-color: var(--pd-requirement-stage-border, #bbf7d0); background: var(--pd-requirement-stage-background, #f0fdf4); color: var(--pd-requirement-stage-text, #15803d); }
.product-status-tag.is-cleared { border-color: var(--pd-requirement-stage-border, #cbd5e1); background: var(--pd-requirement-stage-background, #f8fafc); color: var(--pd-requirement-stage-text, #64748b); }
.product-status-tag.is-paused { border-color: var(--pd-requirement-stage-border, #fecaca); background: var(--pd-requirement-stage-background, #fef2f2); color: var(--pd-requirement-stage-text, #b91c1c); }
.product-status-tag.is-done { border-color: var(--pd-requirement-stage-border, #bbf7d0); background: var(--pd-requirement-stage-background, #f0fdf4); color: var(--pd-requirement-stage-text, #15803d); }
.product-requirement-meta { display: flex; min-width: 0; flex-wrap: wrap; gap: 0 12px; margin-top: 4px; color: #94a3b8; font-size: 10px; font-weight: 600; line-height: 16px; }
.product-requirement-meta span + span { position: relative; }
.product-requirement-meta span + span::before { content: ""; position: absolute; left: -7px; top: 5px; width: 2px; height: 2px; border-radius: 50%; background: #cbd5e1; }
.product-requirement-side { display: flex; flex-shrink: 0; align-items: center; gap: 18px; }
.product-owner { display: inline-flex; align-items: center; gap: 5px; color: #475569; font-size: 11px; font-weight: 650; white-space: nowrap; }
.product-month { min-width: 30px; color: #64748b; font-size: 11px; font-weight: 700; text-align: right; }
.product-row-arrow { color: #cbd5e1; }
.product-requirement-row:hover .product-row-arrow, .product-requirement-row.active .product-row-arrow { color: #2563eb; }
.product-empty-state { display: flex; min-height: 0; flex: 1 1 auto; flex-direction: column; align-items: center; justify-content: center; gap: 6px; color: #94a3b8; }
.product-empty-state svg { margin-bottom: 5px; color: #cbd5e1; }
.product-empty-state strong { color: #475569; font-size: 14px; }
.product-empty-state span { font-size: 12px; }
.product-empty-state .product-button { margin-top: 10px; }

.product-modal-layer { position: fixed; inset: 0; z-index: 100; background: rgb(15 23 42 / 28%); }
.product-detail-drawer { display: flex; width: calc(var(--platform-layout-width, 100vw) * 0.5); max-width: var(--platform-layout-width, 100vw); height: 100dvh; flex-direction: column; background: #ffffff; box-shadow: -14px 0 40px rgb(15 23 42 / 16%); }
.product-drawer-head { display: flex; min-height: 68px; flex-shrink: 0; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid #e2e8f0; padding: 14px 20px; }
.product-drawer-title-wrap { display: flex; min-width: 0; align-items: center; gap: 9px; }
.product-drawer-head h2 { font-size: 16px; line-height: 22px; }
.product-icon-button { display: inline-flex; width: 32px; height: 32px; flex-shrink: 0; align-items: center; justify-content: center; border: 1px solid transparent; border-radius: 6px; background: transparent; color: #64748b; }
.product-icon-button:hover { border-color: #dbe5ef; background: #f8fafc; color: #0f172a; }
.product-drawer-body, .product-modal-body { min-height: 0; flex: 1; overflow-y: auto; padding: 22px 20px; }
/* Keep absolutely positioned hidden labels and controls inside the content scroller. */
.product-drawer-body { position: relative; }
.product-detail-body { display: flex; flex-direction: column; gap: 12px; background: #f4f7fa; }
.product-detail-title-block { padding: 2px 0 7px; }
.product-detail-title-block h3 { margin: 11px 0 6px; color: #0f172a; font-size: 20px; font-weight: 800; line-height: 28px; }
.product-detail-id { color: #94a3b8; font-size: 11px; font-weight: 650; }
.product-detail-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 15px 18px; }
.product-detail-basic-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.product-detail-grid div { min-width: 0; }
.product-detail-grid span, .product-detail-content-item > span { display: block; color: #94a3b8; font-size: 11px; font-weight: 650; line-height: 16px; }
.product-detail-grid strong { display: block; overflow: hidden; margin-top: 3px; color: #334155; font-size: 13px; font-weight: 750; line-height: 20px; text-overflow: ellipsis; white-space: nowrap; }
.product-detail-grid strong.product-status-tag { display: inline-flex; width: fit-content; overflow: visible; margin-top: 4px; line-height: 1; text-overflow: clip; }
.product-detail-grid-wide { grid-column: 1 / -1; }
.product-detail-grid .product-detail-grid-wide strong { white-space: normal; overflow-wrap: anywhere; }
.product-detail-product-preview { border-top: 1px solid #eef2f7; padding-top: 12px; }
.product-detail-product-label { display: block; margin-bottom: 8px; color: #94a3b8; font-size: 11px; font-weight: 650; line-height: 16px; }
.product-detail-product-row { display: grid; width: min(420px, 100%); min-height: 68px; grid-template-columns: minmax(0, 1fr) 68px; grid-template-rows: minmax(0, 1fr) 24px; overflow: hidden; color: #253044; }
.product-detail-product-row > :deep(.product-catalog-card-summary) { grid-column: 1; grid-row: 1 / 3; padding: 6px 9px 6px 0; }
.product-detail-product-state, .product-detail-product-code { display: flex; min-width: 0; grid-column: 2; align-items: center; justify-content: center; overflow: hidden; border-left: 1px solid #e3e6eb; padding: 3px; text-align: center; text-overflow: ellipsis; white-space: nowrap; }
.product-detail-product-state { grid-row: 1; border-bottom: 1px solid #e3e6eb; background: #f7f7f8; color: #43536a; font-size: 9px; font-weight: 700; }
.product-detail-product-code { grid-row: 2; background: #fff; color: #002fa7; font-size: 9px; font-weight: 750; }
.product-detail-product-row.is-inactive .product-detail-product-state { color: #8f2632; }
.product-detail-content-list { display: grid; }
.product-detail-content-item { min-width: 0; padding: 1px 0 13px; }
.product-detail-content-item + .product-detail-content-item { border-top: 1px solid #eef2f7; padding-top: 13px; }
.product-detail-content-item:last-child { padding-bottom: 0; }
.product-detail-content-item p { margin: 8px 0 0; overflow-wrap: anywhere; color: #475569; font-size: 13px; line-height: 22px; white-space: pre-wrap; }
.product-linked-project-list { display: grid; }
.product-linked-project-list article { display: grid; gap: 7px; border-bottom: 1px solid #eef2f7; padding: 10px 0; }
.product-linked-project-list article:first-child { padding-top: 0; }
.product-linked-project-list article:last-child { border-bottom: 0; padding-bottom: 0; }
.product-linked-project-head { display: flex; min-width: 0; align-items: center; justify-content: space-between; gap: 10px; }
.product-linked-project-head strong { min-width: 0; overflow: hidden; color: #334155; font-size: 13px; font-weight: 750; text-overflow: ellipsis; white-space: nowrap; }
.product-linked-project-head span { flex-shrink: 0; border-radius: 4px; background: #eff6ff; padding: 2px 6px; color: #2563eb; font-size: 10px; font-weight: 750; }
.product-linked-project-meta { display: flex; min-width: 0; flex-wrap: wrap; gap: 5px 10px; color: #64748b; font-size: 11px; }
.product-linked-project-meta span { overflow: hidden; max-width: 100%; text-overflow: ellipsis; white-space: nowrap; }
.product-linked-project-empty { color: #94a3b8; font-size: 12px; }
.product-attachment-list { display: flex; flex-direction: column; gap: 6px; margin-top: 8px; margin-bottom: 10px; }
.product-attachment-row { display: flex; min-width: 0; align-items: center; gap: 6px; border: 1px solid #e1e8f0; border-radius: 6px; background: #f8fafc; padding: 7px 9px; }
.product-attachment-row a { min-width: 0; overflow: hidden; flex: 1; color: #2563eb; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.product-attachment-empty { margin-top: 8px; color: #94a3b8; font-size: 12px; }
.product-detail-card .product-attachment-list { gap: 0; margin: 0; }
.product-detail-card .product-attachment-row { border: 0; border-bottom: 1px solid #eef2f7; border-radius: 0; background: transparent; padding: 9px 0; }
.product-detail-card .product-attachment-row:first-child { padding-top: 0; }
.product-detail-card .product-attachment-row:last-child { border-bottom: 0; padding-bottom: 0; }
.product-detail-card .product-attachment-empty { margin: 0; }
.product-icon-button--danger { color: #dc2626; }
.product-icon-button--danger:hover { border-color: #fecaca; background: #fef2f2; color: #b91c1c; }
.product-detail-callout { display: flex; align-items: flex-start; gap: 8px; border: 1px solid #dbeafe; border-radius: 6px; background: #eff6ff; padding: 11px 12px; color: #2563eb; font-size: 11px; font-weight: 650; line-height: 18px; }
.product-drawer-foot, .product-modal-foot { display: flex; min-height: 66px; flex-shrink: 0; align-items: center; justify-content: space-between; gap: 10px; border-top: 1px solid #e2e8f0; background: #fbfdff; padding: 12px 20px; }
.product-drawer-foot { justify-content: center; }
.product-drawer-actions { display: flex; align-items: center; justify-content: center; gap: 7px; }
.product-drawer-actions--edit .product-button { width: 88px; }
.product-drawer-actions--edit .product-button--transfer-approval { width: auto; flex: 0 0 auto; }
.product-mall-pending-edit-note { margin: 0; border: 1px solid #bfdbfe; border-radius: 6px; background: #eff6ff; padding: 8px 11px; color: #1d4ed8; font-size: 11px; font-weight: 650; line-height: 18px; }
.product-delete-hint { color: #b91c1c; font-size: 12px; font-weight: 700; }

.product-form-body { display: flex; flex-direction: column; gap: 12px; background: #f4f7fa; }
.pd-requirement-form-error { margin: 0; border: 1px solid #fecaca; border-radius: 6px; background: #fef2f2; padding: 9px 11px; color: #a22937; font-size: 11px; font-weight: 650; line-height: 18px; overflow-wrap: anywhere; }
.product-source-form { display: grid; gap: 13px; }
.product-source-switch { display: inline-grid; width: fit-content; grid-template-columns: repeat(2, minmax(112px, 1fr)); border: 1px solid #cfd8e3; border-radius: 6px; background: #f8fafc; padding: 2px; }
.product-source-switch button { min-height: 31px; border: 0; border-radius: 4px; background: transparent; padding: 0 11px; color: #64748b; font-size: 11px; font-weight: 750; cursor: pointer; }
.product-source-switch button.active { background: #ffffff; color: #002fa7; box-shadow: 0 1px 3px rgb(15 23 42 / 12%); }
.product-source-switch button:focus-visible { outline: 2px solid #002fa7; outline-offset: 1px; }
.product-source-switch button:disabled { cursor: not-allowed; opacity: .58; }
.product-edit-card, .product-detail-card { display: grid; gap: 13px; border: 1px solid #dbe5ef; border-radius: 8px; background: #ffffff; padding: 14px; box-shadow: 0 1px 2px rgb(15 23 42 / 4%); }
.product-edit-card-head, .product-detail-card-head { display: flex; min-height: 24px; align-items: center; justify-content: space-between; gap: 10px; border-bottom: 1px solid #eef2f7; padding-bottom: 9px; }
.product-edit-card-head h3, .product-detail-card-head h3, .product-edit-projects-head h3 { margin: 0; color: #334155; font-size: 13px; font-weight: 800; line-height: 20px; }
.product-edit-card-head small, .product-detail-card-head small { color: #94a3b8; font-size: 11px; }
.product-edit-attachments .product-attachment-list { margin: 0; }
.product-edit-attachments .product-attachment-empty { margin: 0; }
.product-locked-badge { display: inline-flex; min-height: 24px; flex: 0 0 auto; align-items: center; gap: 5px; border: 1px solid #cdd7f1; border-radius: 4px; background: #f2f5ff; padding: 0 7px; color: #002fa7; font-size: 10px; font-weight: 750; }
.product-locked-scope { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 18px; }
.product-locked-scope > div { min-width: 0; }
.product-locked-scope span { display: block; color: #94a3b8; font-size: 10px; font-weight: 650; line-height: 15px; }
.product-locked-scope strong { display: block; overflow: hidden; margin-top: 3px; color: #334155; font-size: 12px; font-weight: 750; line-height: 18px; text-overflow: ellipsis; white-space: nowrap; }
.product-locked-scope-path { grid-column: 1 / -1; }
.product-locked-scope .product-locked-scope-path strong { white-space: normal; overflow-wrap: anywhere; }
.product-locked-product-preview { display: grid; min-width: 0; grid-column: 1 / -1; gap: 8px; border-top: 1px solid #eef2f7; padding-top: 10px; }
.product-locked-product-label { color: #94a3b8; font-size: 10px; font-weight: 650; line-height: 15px; }
.product-locked-product-card { display: grid; width: min(420px, 100%); min-height: 72px; grid-template-columns: minmax(0, 1fr) 68px; grid-template-rows: minmax(0, 1fr) 24px; overflow: hidden; border: 1px solid #cfd4dc; border-radius: 4px; background: #fff; color: #253044; }
.product-locked-product-card.is-historical { border-style: dashed; }
.product-locked-product-card > :deep(.product-catalog-card-summary) { grid-column: 1; grid-row: 1 / 3; padding: 7px 9px; }
.product-locked-product-state, .product-locked-product-code { display: flex; min-width: 0; grid-column: 2; align-items: center; justify-content: center; overflow: hidden; border-left: 1px solid #e3e6eb; padding: 3px; text-align: center; text-overflow: ellipsis; white-space: nowrap; }
.product-locked-product-state { grid-row: 1; border-bottom: 1px solid #e3e6eb; background: #f7f7f8; color: #43536a; font-size: 9px; font-weight: 700; }
.product-locked-product-code { grid-row: 2; background: #fff; color: #002fa7; font-size: 9px; font-weight: 750; }
.product-locked-product-card.is-inactive .product-locked-product-state { color: #8f2632; }
.product-form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 15px 12px; }
.product-form-field { display: flex; min-width: 0; flex-direction: column; gap: 6px; }
.product-form-field--wide { width: 100%; }
.product-edit-card .product-form-field--wide { grid-column: 1 / -1; }
.product-form-field > span { color: #475569; font-size: 11px; font-weight: 750; line-height: 16px; }
.product-form-field em, .product-required-mark { color: #dc2626; font-style: normal; }
.product-form-field input, .product-form-field select, .product-form-field textarea { width: 100%; border: 1px solid #dbe5ef; border-radius: 6px; outline: 0; background: #ffffff; padding: 8px 10px; color: #334155; font-size: 12px; font-weight: 600; }
.product-form-field input, .product-form-field select { height: 35px; }
.product-form-field select { cursor: pointer; }
.product-form-field textarea { min-height: 76px; resize: vertical; line-height: 19px; }
.product-edit-content-fields { display: grid; gap: 14px; }
.product-edit-projects { gap: 9px; }
.product-edit-projects-head { display: flex; align-items: center; justify-content: space-between; color: #475569; font-size: 11px; font-weight: 750; }
.product-edit-projects-head small { color: #94a3b8; font-size: 11px; }
.product-edit-project-list { display: grid; border-top: 1px solid #eef2f7; }
.product-edit-project-list article { display: flex; min-width: 0; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid #eef2f7; padding: 10px 2px; transition: background .15s ease, opacity .15s ease, box-shadow .15s ease; }
.product-edit-project-list article.is-pending-unlink { background: #fef2f2; opacity: .72; box-shadow: inset 3px 0 #fca5a5; }
.product-edit-project-list article > div { display: grid; min-width: 0; gap: 3px; }
.product-edit-project-list strong, .product-edit-project-list span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.product-edit-project-list strong { color: #334155; font-size: 12px; }
.product-edit-project-list span { color: #94a3b8; font-size: 10px; }
.product-edit-project-list .product-relation-sources { display: flex; flex-wrap: wrap; gap: 4px; overflow: visible; white-space: normal; }
.product-relation-sources em { border: 1px solid #cbd5e1; border-radius: 4px; background: #f8fafc; padding: 1px 5px; color: #526174; font-size: 9px; font-style: normal; font-weight: 750; }
.product-project-unlink-button { min-width: 82px; flex-shrink: 0; }
.product-edit-projects-hint { margin: 0; color: #b45309; font-size: 11px; line-height: 17px; }
.product-transfer-review-notice { display: flex; min-width: 0; align-items: flex-start; gap: 8px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: 8px; background: var(--mj-primary-soft, #eff6ff); padding: 10px 12px; color: var(--mj-text-body, #475569); }
.product-transfer-review-notice > svg { flex: 0 0 auto; margin-top: 2px; color: var(--mj-primary, #2563eb); }
.product-transfer-review-notice > div { display: grid; min-width: 0; gap: 4px; overflow-wrap: anywhere; }
.product-transfer-review-notice strong { color: var(--mj-text, #0f172a); font-size: 13px; line-height: 20px; }
.product-transfer-review-notice p { margin: 0; font-size: 12px; line-height: 19px; }
.product-transfer-review-notice .product-transfer-review-note { color: var(--mj-text-muted, #64748b); }
.product-form-field input:focus, .product-form-field select:focus, .product-form-field textarea:focus { border-color: #60a5fa; box-shadow: 0 0 0 3px rgb(96 165 250 / 13%); }
.product-form-field input::placeholder, .product-form-field textarea::placeholder { color: #cbd5e1; }

.product-modal-layer { display: flex; align-items: center; justify-content: center; overflow-y: auto; padding: 68px 16px 24px; }
.product-new-modal { display: flex; width: min(680px, calc(var(--platform-layout-width, 100vw) - 32px)); max-height: calc(100dvh - 92px); flex-direction: column; overflow: hidden; border: 1px solid #dbe5ef; border-radius: 8px; background: #ffffff; box-shadow: 0 22px 60px rgb(15 23 42 / 22%); }
.product-convert-layer { z-index: 120; }
.product-review-layer { z-index: 130; }
.product-reject-modal { width: min(460px, calc(var(--platform-layout-width, 100vw) - 32px)); }
.product-reject-quick-reply { margin-right: auto; }
.product-reject-previous { border-left: 2px solid #cbd5df; padding-left: 10px; }
.product-reject-previous p { margin: 0; color: #334155; font-size: 12px; font-weight: 500; line-height: 19px; white-space: pre-wrap; overflow-wrap: anywhere; }
.product-convert-modal { width: min(760px, calc(var(--platform-layout-width, 100vw) - 32px)); }
.product-modal-head { display: flex; min-height: 76px; flex-shrink: 0; align-items: center; justify-content: space-between; border-bottom: 1px solid #e2e8f0; padding: 16px 20px; }
.product-modal-head h2 { margin-top: 3px; font-size: 18px; line-height: 24px; }
.product-modal-body { display: flex; flex-direction: column; gap: 17px; }
.product-convert-head-actions { display: flex; flex-shrink: 0; align-items: center; gap: 8px; }
.product-convert-section { display: grid; min-height: 0; gap: 12px; }
.product-convert-section h3 { margin: 0; color: #334155; font-size: 13px; font-weight: 800; line-height: 20px; }
.product-convert-search { display: flex; width: 100%; height: 36px; align-items: center; gap: 8px; border: 1px solid #cfd8e3; border-radius: 6px; background: #ffffff; padding: 0 10px; color: #94a3b8; }
.product-convert-search:focus-within { border-color: #60a5fa; box-shadow: 0 0 0 3px rgb(96 165 250 / 13%); }
.product-convert-search input { min-width: 0; width: 100%; border: 0; outline: 0; background: transparent; color: #334155; font-size: 12px; }
.product-convert-search input::placeholder { color: #94a3b8; }
.product-convert-search:has(input:disabled) { background: #f8fafc; opacity: .7; }
.product-choice-list { display: grid; gap: 8px; max-height: min(380px, 48dvh); overflow-y: auto; padding-right: 2px; }
.product-convert-empty { border: 1px dashed #cbd5e1; border-radius: 6px; background: #f8fafc; padding: 24px 14px; color: #94a3b8; font-size: 12px; text-align: center; }
.product-modal-foot { justify-content: flex-end; }
.product-drawer-actions { min-width: 0; flex-wrap: wrap; }
.product-form-body > .pd-requirement-form-error { position: sticky; top: 0; z-index: 2; flex-shrink: 0; }
@media (prefers-reduced-motion: reduce) {
  .requirement-lane-group-toggle > svg { transition: none; }
}
</style>
