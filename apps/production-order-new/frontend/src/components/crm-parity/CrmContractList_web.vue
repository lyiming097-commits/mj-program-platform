<script setup>
import { normalizeProjectInfo, projectInfoFromOpportunity } from '../orders/order-project-info.js';
import { DEFAULT_DELIVERY_TIME_TEXT, deliveryTimeText } from '../orders/order-delivery-info.js';
import { contractAmountError, effectiveContractAmount, hasManualContractAmount, initialOpportunityContractAmount } from './crm-contract-amount.js';
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { AlertTriangle, Archive, BriefcaseBusiness, Check, Download, Loader2, Plus, RefreshCw, RotateCcw, Save, Search, Target, Trash2, X } from '@lucide/vue';
import { PlatformSearchSelect } from '@platform-ui';
import {
  deleteCrmContract,
  loadCrmContract,
  loadCrmContracts,
  loadCrmProducts,
  loadOpportunity,
  loadOpportunities,
  updateCrmContract,
  updateCrmContractWorkflow,
} from './crm-api_web.js';
import CrmContractReviewForm from './CrmContractReviewForm_web.vue';
import CrmContractSplitProducts from './CrmContractSplitProducts_web.vue';
import CrmContractWorkflowBar from './CrmContractWorkflowBar_web.vue';
import { legacyStageState } from './order-stage-completion.js';
import CrmTableSearchField from './CrmTableSearchField.vue';
import { validateOrderSaveDraft, validateContractInfoDraft } from './crm-contract-validation.js';
import { useDialogFocus } from '@/composables/useDialogFocus';
import OrderDesignBridge from "@/components/OrderDesignBridge.vue";
import OrderProcurementBridge from '@/components/orders/OrderProcurementBridge.vue';
import SplitProcurementDateCheck from '@/components/orders/SplitProcurementDateCheck.vue';
import OrderExecutionPanel from '@/components/orders/OrderExecutionPanel.vue';
import { useProductionOrderStore } from '@/stores/useProductionOrderStore';
import { loadLoginSession } from '@/session';
import { apiGet, apiPost, apiPut } from '@/api';
import OrderBasicsPanel from '@/components/orders/OrderBasicsPanel.vue';
import OrderDetailActions from '@/components/orders/OrderDetailActions.vue';
import ModalDialog from '@/components/ui/ModalDialog.vue';
import OrderBusinessLedger from '@/components/orders/OrderBusinessLedger.vue';
import OrderWorkflowOverview from '@/components/orders/OrderWorkflowOverview.vue';
import TableFilterMenu from '@/components/examples/TableFilterMenu.vue';
import { readWorkspaceUrlPage, readWorkspaceUrlParam, replaceWorkspaceUrlParams } from '@/utils/workspaceUrlState';

const props = defineProps({
  crmPermission: { type: Object, default: () => ({}) },
  drawerOnly: { type: Boolean, default: false },
  suspended: Boolean,
});
const emit = defineEmits(["finance-request"]);
const orderStore = useProductionOrderStore();
const applicationApiReady = ref(false);
const applicationApiLoading = ref(false);
const applicationApiError = ref('');
let applicationCapabilityRequest = 0;
const stageRoles = computed(() => orderStore.state.availableRoles || []);
const stageAdmin = computed(() => {
  // Role refresh also invalidates permissions after an identity change.
  stageRoles.value;
  return Boolean(loadLoginSession()?.canManageApp || loadLoginSession()?.appPermission === 'admin');
});
const canApply = computed(() => stageAdmin.value || stageRoles.value.some(role => ['sales', 'handler', 'manager'].includes(role)));
const canEnter = computed(() => stageAdmin.value || stageRoles.value.some(role => ['handler', 'manager'].includes(role)));
const canEditEntry = computed(() => {
  if (contractLocked.value || ['completed', 'cancelled'].includes(selected.value?.orderLifecycle)) return false;
  return selected.value?.canEnterOrder ?? (canEnter.value && Boolean(selected.value?.canEdit)
    && (stageAdmin.value || stageRoles.value.includes('manager') || selected.value?.businessUserId === loadLoginSession()?.userId));
});
const isApplicationStage = computed(() => contractWorkspaceTab.value === 'application');
const canEditApplication = computed(() => selected.value?.canEditApplication === true);
const canEditOrderContracts = computed(() => Boolean(!['completed', 'cancelled'].includes(selected.value?.orderLifecycle)
  && (selected.value?.canEditOrderContracts ?? (canEnter.value && selected.value?.canEdit
    && (stageAdmin.value || stageRoles.value.includes('manager') || selected.value?.businessUserId === loadLoginSession()?.userId)))));
const canEditCurrentStage = computed(() => isApplicationStage.value ? canEditApplication.value
  : contractWorkspaceTab.value === 'agreements' ? canEditOrderContracts.value : canEditEntry.value);
function validateCurrentDraft(record) {
  if (isApplicationStage.value) return { missing: [], keys: new Set(), labels: [] };
  return contractWorkspaceTab.value === 'agreements' ? validateContractInfoDraft(record) : validateOrderSaveDraft(record);
}
async function loadApplicationCapability() {
  const request = ++applicationCapabilityRequest;
  applicationApiReady.value = false;
  applicationApiLoading.value = true;
  applicationApiError.value = '';
  try {
    const data = await apiGet('/api/production-order-new/order-applications');
    if (request !== applicationCapabilityRequest) return;
    const fullDraftReady = data.capabilities?.applicationFullDraft === true;
    applicationApiReady.value = fullDraftReady && data.canApply === true;
    if (!fullDraftReady) applicationApiError.value = '订单申请完整资料保存尚未上线，当前可预览填写，暂不能保存。';
    else if (!applicationApiReady.value) applicationApiError.value = '当前账号暂不能提交订单申请，请刷新权限后重试。';
  } catch (error) {
    if (request === applicationCapabilityRequest) applicationApiError.value = error.message || '申请保存能力读取失败，请重试';
  } finally {
    if (request === applicationCapabilityRequest) applicationApiLoading.value = false;
  }
}

const PAGE_SIZE = 20;
const rows = ref([]);
const total = ref(0);
const page = ref(1);
const totalPages = ref(1);
const loading = ref(false);
const loadError = ref('');
const workflowInProgressCounts = ref({});
const workflowOverviewLoaded = ref(false);
const workflowOverviewError = ref('');
const workflowInProgressStage = ref('');
const searchText = ref('');
const listFilters = reactive({
  projectName: '',
  buyerName: '',
  owner: '',
  businessUser: '',
  contractNo: '',
  signingDate: '',
  contractAmount: '',
  productCount: '',
  shipmentProgress: '',
  invoiceProgress: '',
  paymentProgress: '',
  expensePresence: '',
});
const drawerOpen = ref(false);
const drawerLoading = ref(false);
const drawerContentReady = ref(false);
let drawerDetailRequest = 0;
const drawerError = ref('');
const selected = ref(null);
const editForm = ref(null);
const originalForm = ref(null);
const saving = ref(false);
const contractNumberSaving = ref(false);
const attachmentSaving = ref(false);
const deleting = ref(false);
const deleteConfirmOpen = ref(false);
const deleteError = ref('');
const reviewVerifyOpen = ref(false);
const reviewVerifyError = ref('');
const stageAction = ref('');
const stageActionError = ref('');
const stageDispositionDraft = ref('');
const independentStagesReady = computed(() => selected.value?.stageWorkflow?.mode === 'independent');
function independentStage(key) {
  return independentStagesReady.value ? selected.value.stageWorkflow.stages?.[key] : null;
}
const stageConfirmation = computed(() => independentStage(contractWorkspaceTab.value));
const stageLabels = { application: '订单申请', contract: '订单确认', agreements: '合同录入', split: '拆单', design: '设计定制', procurement: '采购备料', production: '计划生产', shipping: '发货', invoice: '开票', payment: '收款', expense: '费用登记', archive: '归档' };
const stageStates = computed(() => Object.fromEntries(Object.keys(stageLabels).map(key => [
  key, independentStage(key)?.state || legacyStageState(key, selected.value || {}),
])));
const stageSummaryLoading = ref(false);
let stageSummaryRequest = 0;
const stageUnavailable = '独立阶段操作待后端上线';
const stageActionDisabled = computed(() => !independentStagesReady.value || saving.value || suspendedForStage.value
  || stageSummaryLoading.value || formChanged.value || executionBlocked.value
  || contractFormRef.value?.hasPendingContractNumberChange?.() || orderBusinessLedgerRef.value?.hasPendingChanges?.());
const stageConfirmHint = computed(() => independentStagesReady.value ? stageConfirmation.value?.completionHint || '' : stageUnavailable);
const suspendedForStage = computed(() => props.suspended || drawerLoading.value || contractNumberSaving.value || attachmentSaving.value || archiveSaving.value);
function requestStageAction(action) {
  if (stageActionDisabled.value || !selected.value?.id) return;
  if (action === 'restart_stage' ? !stageConfirmation.value?.canRestart : !stageConfirmation.value?.canConfirm) return;
  stageActionError.value = '';
  stageAction.value = action;
}
function closeStageAction() { if (!saving.value) stageAction.value = ''; }
async function confirmStageAction(action = stageAction.value, disposition = '') {
  if (!action || (action === 'record_stage_disposition' ? stageSaveDisabled.value : stageActionDisabled.value)) return;
  if (action === 'confirm_stage' && contractWorkspaceTab.value === 'split' && !splitDateCheckRef.value?.ready) return;
  const allowed = {
    restart_stage: stageConfirmation.value?.canRestart,
    confirm_stage: stageConfirmation.value?.canConfirm,
    record_stage_disposition: stageConfirmation.value?.canRecord,
  };
  if (!allowed[action]) return;
  const request = drawerDetailRequest;
  const id = selected.value?.id;
  const stage = contractWorkspaceTab.value;
  const recording = action === 'record_stage_disposition';
  saving.value = true;
  stageActionError.value = '';
  drawerError.value = '';
  try {
    const returnResolution = action === 'confirm_stage' && stage === 'split' ? splitDateCheckRef.value?.resolution : undefined;
    const saved = await updateCrmContractWorkflow(id, action, { stage, disposition, updatedAt: selected.value.updatedAt, returnResolution });
    if (!isCurrentDrawerRequest(request, id)) return;
    const result = saved?.stageWorkflow?.stages?.[stage];
    const applied = recording ? result?.disposition === disposition
      : action === 'restart_stage' ? result?.restarted === true : result?.confirmed === true;
    if (!applied) throw new Error('阶段状态未更新，请重新读取订单后重试');
    selected.value = saved;
    if (action === 'confirm_stage') {
      editForm.value = null;
      originalForm.value = null;
    }
    if (action === 'restart_stage') ensureOrderReviewEditing();
    stageAction.value = '';
    await loadRows();
  } catch (error) {
    if (isCurrentDrawerRequest(request, id)) {
      const message = error.message || '阶段操作失败，请重试';
      if (recording) drawerError.value = message;
      else stageActionError.value = message;
    }
  } finally {
    saving.value = false;
    if (!recording && !stageAction.value && isCurrentDrawerRequest(request, id)) {
      await nextTick();
      contractDrawerRef.value?.querySelector('[data-sales-order-detail-footer] button:not(:disabled)')?.focus({ preventScroll: true });
    }
  }
}

const discardConfirmOpen = ref(false);
const pendingDiscardAction = ref('');
const projectOptions = ref([]);
const projectLoading = ref(false);
const projectDetailLoading = ref(false);
const contractFormRef = ref(null);
const orderBusinessLedgerRef = ref(null);
const orderExecutionPanelRef = ref(null);
const contractDrawerRef = ref(null);
const contractDrawerBodyRef = ref(null);
const contractFieldErrors = ref(new Set());
const contractWorkspaceTab = ref('contract');
const splitProductDraft = ref([]);
const originalSplitProductDraft = ref([]);
const splitEditing = ref(false);
const splitLockConfirmOpen = ref(false);
const splitLockConfirmAction = ref('lock');
const splitDateCheckRef = ref(null);
const splitLockError = ref('');
const splitLockDialogRef = ref(null);
const splitDeleteTarget = ref(null);
const splitDeleteError = ref('');
const splitDeleteDialogRef = ref(null);
const archiveConfirmOpen = ref(false);
const archiveConfirmAction = ref('archive');
const archiveSaving = ref(false);
const archiveError = ref('');
const archiveDialogRef = ref(null);
const exportSaving = ref(false);
const executionBlocked = ref(false);
const procurementBridgeRef = ref(null);
const procurementDateTarget = ref('');
const buyerCreateOpen = ref(false);
const partyInfoOpen = ref(false);
const orderDetailViews = new Set(['application', 'agreements', 'contract', 'split', 'production', 'shipping', 'invoice', 'payment', 'expense', 'design', 'procurement', 'archive']);
let projectDetailRequest = 0;
let projectSearchTimer = 0;
let listSearchTimer = 0;
let listMounted = false;
let listRequestSequence = 0;
let workflowOverviewRequestSequence = 0;
let workflowOverviewRefreshTimer = 0;
let drawerReturnFocus = null;
let tableDragState = null;
let suppressRowClickUntil = 0;

const listFilterUrlKeys = Object.freeze({
  projectName: 'orders-project',
  buyerName: 'orders-buyer',
  owner: 'orders-owner',
  businessUser: 'orders-business',
  contractNo: 'orders-contract-no',
  signingDate: 'orders-signing-date',
  contractAmount: 'orders-contract-amount',
  productCount: 'orders-product-count',
  shipmentProgress: 'orders-shipment-progress',
  invoiceProgress: 'orders-invoice-progress',
  paymentProgress: 'orders-payment-progress',
  expensePresence: 'orders-expense-presence',
});
const progressFilterOptions = Object.freeze([
  { value: 'not_started', label: '未开始' },
  { value: 'in_progress', label: '进行中' },
  { value: 'completed', label: '已完成' },
]);
const expensePresenceFilterOptions = Object.freeze([
  { value: 'none', label: '无费用' },
  { value: 'present', label: '有费用' },
]);
const workflowStageLabels = Object.freeze({
  contract: '合同',
  split: '拆单',
  production: '生产',
  shipping: '发货',
  invoice: '开票',
  payment: '收款',
  expense: '费用',
  archive: '归档',
});
const workflowStageIds = new Set(Object.keys(workflowStageLabels));

const { handleKeydown: handleContractDrawerKeydown } = useDialogFocus(contractDrawerRef, {
  open: drawerOpen,
  initialSelector: '[data-dialog-close]',
  onEscape: () => closeDrawer(),
  lockScroll: true,
});

const { handleKeydown: handleSplitLockKeydown } = useDialogFocus(splitLockDialogRef, {
  open: splitLockConfirmOpen,
  initialSelector: '[data-split-lock-confirm-initial]',
  fallbackFocusSelector: '[data-split-lock-focus-target]',
  onEscape: closeSplitLockConfirm,
  lockScroll: true,
});

const splitDeleteConfirmOpen = computed(() => Boolean(splitDeleteTarget.value));
const splitDeleteBusy = computed(() => Boolean(splitDeleteConfirmOpen.value && saving.value));
const { handleKeydown: handleSplitDeleteKeydown } = useDialogFocus(splitDeleteDialogRef, {
  open: splitDeleteConfirmOpen,
  initialSelector: '[data-split-delete-confirm-initial]',
  fallbackFocusSelector: '[data-split-product-delete-trigger], [data-split-lock-focus-target]',
  onEscape: closeSplitProductDelete,
  lockScroll: true,
});

const { handleKeydown: handleArchiveKeydown } = useDialogFocus(archiveDialogRef, {
  open: archiveConfirmOpen,
  initialSelector: '[data-archive-confirm-initial]',
  fallbackFocusSelector: '[data-ai-action="sales-order.archive.open"], [data-ai-action="sales-order.unarchive.open"]',
  onEscape: closeArchiveConfirm,
  lockScroll: true,
});

const listFiltersActive = computed(() => Boolean(
  workflowInProgressStage.value
  || searchText.value
  || Object.values(listFilters).some(value => String(value || '').trim()),
));
const activeWorkflowStageLabel = computed(() => (
  workflowStageLabels[workflowInProgressStage.value] || ''
));
const isCreating = computed(() => drawerOpen.value && !selected.value);
const isEditing = computed(() => Boolean(editForm.value));
const workflowRecord = computed(() => editForm.value || selected.value || {});
const contractLocked = computed(() => Boolean(selected.value?.orderReviewVerified ?? selected.value?.contractLocked ?? workflowRecord.value.contractLocked));
const reviewVerificationReady = computed(() => selected.value?.capabilities?.orderReviewVerification === true);
const canVerifyOrderReview = computed(() => Boolean(selected.value && !contractLocked.value
  && (selected.value.canVerifyOrderReview ?? canEditEntry.value)));
const reviewVerificationDisabledReason = computed(() => !reviewVerificationReady.value
  ? '订单确认核验功能尚未发布，暂不能核验。' : '');
const canDeleteOrder = computed(() => Boolean(selected.value?.canEdit && canEditEntry.value && !contractLocked.value));
const splitLocked = computed(() => Boolean(workflowRecord.value.splitLocked && !independentStage('split')?.restarted));
const contractArchived = computed(() => Boolean(selected.value?.archived));
const canToggleArchive = computed(() => Boolean(
  selected.value
  && (contractArchived.value ? selected.value.canUnarchive : selected.value.canArchive),
));
const detailWorkspaceHasTopTabs = computed(() => ['shipping', 'invoice', 'payment', 'expense'].includes(contractWorkspaceTab.value));
const shipmentTotalQuantity = computed(() => Number(selected.value?.totalProductQuantity) || 0);
const shipmentShippedQuantity = computed(() => Number(selected.value?.shippedProductQuantity) || 0);
const contractAmount = computed(() => Number(selected.value?.contractAmount ?? selected.value?.ourAmount) || 0);
const invoiceCompletedAmount = computed(() => Number(selected.value?.invoiceCompletedAmount) || 0);
const paymentCompletedAmount = computed(() => Number(selected.value?.paymentCompletedAmount) || 0);
const expenseCompletedAmount = computed(() => Number(selected.value?.expenseCompletedAmount) || 0);
const splitChanged = computed(() => JSON.stringify(splitProductDraft.value) !== JSON.stringify(originalSplitProductDraft.value));
const opportunityBindingEnabled = computed(() => (
  editForm.value ? Boolean(editForm.value.bindOpportunity) : Boolean(selected.value?.opportunityId)
));
const formChanged = computed(() => {
  const contractChanged = Boolean(
    editForm.value
    && originalForm.value
    && !sameFormValue(editForm.value, originalForm.value),
  );
  return contractChanged || (splitEditing.value && splitChanged.value) || stageDispositionChanged.value;
});
const drawerProjectName = computed(() => (
  editForm.value?.name || selected.value?.name || activeProject.value?.name || (isCreating.value ? '新增订单' : '未命名项目')
));
const drawerContractSubtitle = computed(() => {
  if (isCreating.value) return '订单申请';
  if (selected.value?.orderNumber) return `${selected.value.orderNumber} · 销售订单`;
  const contractNo = String(selected.value?.orderNumber || editForm.value?.contractDetails?.contractNo || selected.value?.contractNo || '').trim();
  return contractNo ? `${contractNo} 销售订单` : (isCreating.value ? '新增销售订单' : '销售订单详情');
});
const activeProject = computed(() => {
  const opportunityId = String(editForm.value?.opportunityId || '').trim();
  const option = projectOptions.value.find(item => String(item?.id || '') === opportunityId);
  if (option) return option;
  if (opportunityId && editForm.value?.opportunityName) {
    return {
      id: opportunityId,
      name: editForm.value.opportunityName,
      customerName: editForm.value.customerName || '',
    };
  }
  if (selected.value && String(selected.value.opportunityId || '') === opportunityId) {
    return {
      id: selected.value.opportunityId,
      name: selected.value.opportunityName || selected.value.opportunity?.name || selected.value.name || '',
      customerName: selected.value.customerName || '',
    };
  }
  return null;
});
const projectSelectOptions = computed(() => {
  const options = projectOptions.value.map(projectSelectOption).filter(item => item.value);
  const currentId = String(editForm.value?.opportunityId || '').trim();
  if (currentId && !options.some(item => item.value === currentId)) {
    options.unshift(projectSelectOption({
      id: currentId,
      name: editForm.value?.opportunityName || selected.value?.opportunityName || '',
      owner: editForm.value?.owner || selected.value?.owner || '',
      customerName: editForm.value?.customerName || selected.value?.customerName || '',
    }));
  }
  return options;
});
const viewRecord = computed(() => (selected.value ? formFromItem(selected.value) : null));
const lockedContractProducts = computed(() => {
  const details = selected.value?.contractDetails || selected.value?.details || {};
  return Array.isArray(details.productLines) ? details.productLines : [];
});
const lockedContractAmountUppercase = computed(() => {
  const details = selected.value?.contractDetails || selected.value?.details || {};
  return String(details.amountUppercase || '');
});
const canManageSplit = computed(() => Boolean(
  selected.value?.id
  && (selected.value.canManageSplit ?? selected.value.canEdit) && !splitLocked.value));
const canEditLockedAttachments = computed(() => canEditOrderContracts.value && !independentStage('agreements')?.confirmed);
const canEditLockedContractNumber = computed(() => canEditOrderContracts.value && !independentStage('agreements')?.confirmed);
const canUnlockSplit = computed(() => Boolean(
  selected.value?.canUnlockSplit
  || props.crmPermission?.canUseSystemAdmin,
));
const splitHasFinalResult = computed(() => Boolean(
  lockedContractProducts.value.length
  || splitProductDraft.value.length,
));
const canLockSplit = computed(() => Boolean(
  canManageSplit.value
  && splitHasFinalResult.value
  && !splitChanged.value
  && !saving.value,
));
const splitLockDisabledReason = computed(() => {
  if (!splitHasFinalResult.value) return '请先添加合同产品或拆单产品';
  if (splitChanged.value) return '请先保存拆单修改';
  return '';
});
const splitLockBusy = computed(() => Boolean(splitLockConfirmOpen.value && saving.value));
const canRestartCurrentStage = computed(() => Boolean(stageConfirmation.value?.canRestart
  || (!independentStagesReady.value && selected.value?.canEdit && stageStates.value[contractWorkspaceTab.value] === 'completed')));
const stageDispositionChanged = computed(() => ['design', 'procurement'].includes(contractWorkspaceTab.value)
  && stageDispositionDraft.value !== (stageConfirmation.value?.disposition || ''));
const stageControlsBusy = computed(() => saving.value || deleting.value || suspendedForStage.value
  || projectDetailLoading.value || buyerCreateOpen.value || partyInfoOpen.value
  || procurementBridgeRef.value?.busy || contractFormRef.value?.hasPendingAttachmentUpload?.());
const stageSaveDisabled = computed(() => {
  if (stageControlsBusy.value || stageAction.value || reviewVerifyOpen.value) return true;
  const stage = contractWorkspaceTab.value;
  if (stage === 'procurement' && procurementBridgeRef.value?.canSave) return false;
  if (stageStates.value[stage] === 'completed') return true;
  if (['application', 'contract', 'agreements'].includes(stage)) {
    if (!isEditing.value || !(isCreating.value ? canApply.value : canEditCurrentStage.value)) return true;
    if (stage === 'application' && (!applicationApiReady.value || applicationApiLoading.value)) return true;
    return executionBlocked.value || (!isCreating.value && !formChanged.value);
  }
  if (stage === 'split') return !canManageSplit.value || !splitChanged.value;
  if (stage === 'production') return !orderExecutionPanelRef.value?.canSaveProduction;
  if (stage === 'procurement' && procurementBridgeRef.value?.canSave) return false;
  if (['design', 'procurement'].includes(stage)) return !stageConfirmation.value?.canRecord || !stageDispositionChanged.value || !stageDispositionDraft.value;
  return true;
});
const stageSaveHint = computed(() => {
  if (['shipping', 'invoice', 'payment', 'expense'].includes(contractWorkspaceTab.value)) return '业务记录在各自录入窗口保存，本页暂无待保存修改';
  if (contractWorkspaceTab.value === 'archive') return '归档暂无待保存字段';
  return stageSaveDisabled.value ? '暂无可保存的修改' : '';
});
const stageCompleteAction = computed(() => {
  if (contractWorkspaceTab.value === 'contract' && !contractLocked.value) return 'review';
  if (contractWorkspaceTab.value === 'split' && canManageSplit.value) return 'split';
  if (contractWorkspaceTab.value === 'archive' && !contractArchived.value) return 'archive';
  return 'stage';
});
const stageCompleteDisabled = computed(() => {
  if (stageControlsBusy.value || !selected.value || executionBlocked.value || stageSummaryLoading.value || stageStates.value[contractWorkspaceTab.value] === 'completed') return true;
  if (stageCompleteAction.value === 'review') return !canVerifyOrderReview.value || !reviewVerificationReady.value;
  if (stageCompleteAction.value === 'split') return !canLockSplit.value;
  if (stageCompleteAction.value === 'archive') return !canToggleArchive.value;
  return stageActionDisabled.value || !stageConfirmation.value?.canConfirm;
});
const stageCompleteHint = computed(() => {
  if (!selected.value || (formChanged.value && stageCompleteAction.value !== 'review')) return '请先保存当前阶段修改';
  if (stageStates.value[contractWorkspaceTab.value] === 'completed') return '本阶段已完成';
  if (stageCompleteAction.value === 'review') return reviewVerificationDisabledReason.value;
  if (stageCompleteAction.value === 'split') return splitLockDisabledReason.value;
  if (stageCompleteAction.value === 'archive') return '';
  return stageConfirmHint.value;
});
const stageCompleteLocator = computed(() => stageCompleteAction.value === 'review' && !canVerifyOrderReview.value
  ? 'sales-order.stage.confirm.open'
  : ({ review: 'sales-order.review.verify.open', split: 'sales-order.split.lock.open', archive: 'sales-order.archive.open', stage: 'sales-order.stage.confirm.open' }[stageCompleteAction.value]));
async function saveCurrentStage() {
  if (stageSaveDisabled.value) return;
  const stage = contractWorkspaceTab.value;
  if (['application', 'contract', 'agreements'].includes(stage)) await saveContract();
  else if (stage === 'split') await saveSplitProducts();
  else if (stage === 'production') await orderExecutionPanelRef.value?.saveProduction();
  else if (['design', 'procurement'].includes(stage)) {
    if (stage === 'procurement' && procurementBridgeRef.value?.canSave && !(await procurementBridgeRef.value.save())) return;
    if (stage === 'procurement') {
      saving.value = true;
      try { if (!(await refreshExecutionOrder())) return; }
      finally { saving.value = false; }
    }
    if (stageDispositionChanged.value && stageDispositionDraft.value) await confirmStageAction('record_stage_disposition', stageDispositionDraft.value);
  }
}
function completeCurrentStage() {
  if (stageCompleteDisabled.value) return;
  if (stageCompleteAction.value === 'review') requestReviewVerify();
  else if (stageCompleteAction.value === 'split') requestSplitLock('lock');
  else if (stageCompleteAction.value === 'archive') requestArchiveToggle('archive');
  else requestStageAction('confirm_stage');
}
const workflowEditing = computed(() => Boolean(
  formChanged.value
  || executionBlocked.value,
));
watch(() => [selected.value?.id, contractWorkspaceTab.value, stageConfirmation.value?.disposition || ''], (current, previous) => {
  if (!previous || current[0] !== previous[0] || current[1] !== previous[1] || stageDispositionDraft.value === previous[2]) stageDispositionDraft.value = current[2];
}, { immediate: true });

async function refreshExecutionOrder() {
  const id = selected.value?.id;
  if (!id) return;
  const request = drawerDetailRequest;
  try {
    const item = await loadCrmContract(id);
    if (isCurrentDrawerRequest(request, id)) {
      selected.value = item;
      splitProductDraft.value = clone(item.splitProductLines || []);
      originalSplitProductDraft.value = clone(splitProductDraft.value);
    }
    await loadRows();
    return isCurrentDrawerRequest(request, id);
  } catch (error) {
    if (isCurrentDrawerRequest(request, id)) drawerError.value = error.message || '订单已保存，汇总读取失败，请刷新';
    return false;
  }
}
function selectContractWorkspaceTab(tab) {
  if (!orderDetailViews.has(tab)) return;
  if (!drawerContentReady.value || drawerLoading.value || saving.value || deleting.value || stageAction.value || reviewVerifyOpen.value || deleteConfirmOpen.value) return;
  if (workflowEditing.value) return;
  if (!selected.value && tab !== 'contract') return;
  if (tab !== 'agreements' && contractFormRef.value?.hasPendingContractNumberChange?.()) {
    drawerError.value = '请先保存合同编号，或按 Esc 恢复原编号';
    return;
  }
  if (tab === contractWorkspaceTab.value) return;
  if (tab !== 'procurement') procurementDateTarget.value = '';
  editForm.value = null;
  originalForm.value = null;
  contractWorkspaceTab.value = tab;
  ensureOrderReviewEditing();
  syncOrderDetailStateToUrl();
}

function ensureOrderReviewEditing() {
  if (['application', 'contract', 'agreements'].includes(contractWorkspaceTab.value) && !isEditing.value
      && !stageConfirmation.value?.confirmed) startEdit();
}

function syncListRowProgress(contractId, patch) {
  rows.value = rows.value.map((row) => (
    String(row?.contractId || row?.id || '').trim() === contractId
      ? { ...row, ...patch }
      : row
  ));
}

async function refreshBusinessStageState() {
  if (!independentStagesReady.value || !selected.value) return;
  const id = selected.value.id;
  const revision = selected.value.updatedAt;
  const drawerRequest = drawerDetailRequest;
  const request = ++stageSummaryRequest;
  stageSummaryLoading.value = true;
  try {
    const item = await loadCrmContract(id);
    if (request === stageSummaryRequest && isCurrentDrawerRequest(drawerRequest, id) && selected.value.updatedAt === revision) {
      selected.value = item;
    }
  } catch (error) {
    if (request === stageSummaryRequest && isCurrentDrawerRequest(drawerRequest, id)) {
      drawerError.value = error.message || '阶段进度读取失败，请刷新';
    }
  } finally {
    if (request === stageSummaryRequest) stageSummaryLoading.value = false;
  }
}

function updateShipmentProgress(progress) {
  if (!selected.value || !progress || typeof progress !== 'object') return;
  const currentId = String(selected.value.contractId || selected.value.id || '').trim();
  if (String(progress.contractId || '').trim() !== currentId) return;
  const patch = {
    totalProductQuantity: progress.totalProductQuantity ?? selected.value.totalProductQuantity,
    shippedProductQuantity: progress.shippedProductQuantity ?? selected.value.shippedProductQuantity,
    remainingProductQuantity: progress.remainingProductQuantity ?? selected.value.remainingProductQuantity,
    shipmentCount: progress.shipmentCount ?? selected.value.shipmentCount,
    fullyShipped: progress.fullyShipped ?? selected.value.fullyShipped,
  };
  patch.shipmentProgressPercent = progressPercentage(
    progress,
    'shipmentProgressPercent',
    patch.shippedProductQuantity,
    patch.totalProductQuantity,
  );
  selected.value = { ...selected.value, ...patch };
  syncListRowProgress(currentId, patch);
  scheduleWorkflowOverviewRefresh();
  void refreshBusinessStageState();
}

function updateFinanceProgress(progress) {
  if (!selected.value || !progress || typeof progress !== 'object') return;
  const currentId = String(selected.value.contractId || selected.value.id || '').trim();
  if (String(progress.contractId || '').trim() !== currentId) return;
  const next = { ...selected.value };
  const patch = {};
  if (progress.kind === 'invoice' || Object.prototype.hasOwnProperty.call(progress, 'invoiceCompletedAmount')) {
    patch.invoiceCompletedAmount = Number(
      progress.invoiceCompletedAmount ?? progress.completedAmount,
    ) || 0;
    patch.invoicePendingAmount = Number(
      progress.invoicePendingAmount ?? progress.pendingAmount ?? next.invoicePendingAmount,
    ) || 0;
    patch.invoiceProgressPercent = progressPercentage(
      progress,
      'invoiceProgressPercent',
      patch.invoiceCompletedAmount,
      progress.contractAmount ?? next.contractAmount,
    );
  }
  if (progress.kind === 'payment' || Object.prototype.hasOwnProperty.call(progress, 'paymentCompletedAmount')) {
    patch.paymentCompletedAmount = Number(
      progress.paymentCompletedAmount ?? progress.completedAmount,
    ) || 0;
    patch.paymentProgressPercent = progressPercentage(
      progress,
      'paymentProgressPercent',
      patch.paymentCompletedAmount,
      progress.contractAmount ?? next.contractAmount,
    );
  }
  if (progress.kind === 'expense' || Object.prototype.hasOwnProperty.call(progress, 'expenseCompletedAmount')) {
    patch.expenseCompletedAmount = Number(
      progress.expenseCompletedAmount ?? progress.completedAmount,
    ) || 0;
    patch.expenseProgressPercent = progressPercentage(
      progress,
      'expenseProgressPercent',
      patch.expenseCompletedAmount,
      progress.contractAmount ?? next.contractAmount,
    );
  }
  selected.value = { ...next, ...patch };
  syncListRowProgress(currentId, patch);
  scheduleWorkflowOverviewRefresh();
  void refreshBusinessStageState();
}

function money(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return '-';
  return `¥${number.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function text(value) {
  return String(value ?? '').trim() || '-';
}

function nonNegativeNumber(value) {
  const number = Number(value);
  return Number.isFinite(number) ? Math.max(0, number) : 0;
}

function calculatedPercentage(completed, total) {
  const denominator = nonNegativeNumber(total);
  return denominator > 0 ? (nonNegativeNumber(completed) / denominator) * 100 : 0;
}

function progressPercentage(row, field, completed, total) {
  const explicit = row?.[field];
  if (explicit !== '' && explicit !== null && explicit !== undefined && Number.isFinite(Number(explicit))) {
    return nonNegativeNumber(explicit);
  }
  return calculatedPercentage(completed, total);
}

function shipmentPercentage(row) {
  return progressPercentage(
    row,
    'shipmentProgressPercent',
    row?.shippedProductQuantity,
    row?.totalProductQuantity,
  );
}

function invoicePercentage(row) {
  return progressPercentage(row, 'invoiceProgressPercent', row?.invoiceCompletedAmount, row?.contractAmount);
}

function paymentPercentage(row) {
  return progressPercentage(row, 'paymentProgressPercent', row?.paymentCompletedAmount, row?.contractAmount);
}

function expensePercentage(row) {
  return progressPercentage(row, 'expenseProgressPercent', row?.expenseCompletedAmount, row?.contractAmount);
}

function progressBarValue(value) {
  return Math.min(100, nonNegativeNumber(value));
}

function progressTone(value) {
  const percentage = nonNegativeNumber(value);
  if (percentage > 100) return 'is-over';
  if (percentage >= 100) return 'is-complete';
  if (percentage > 0) return 'is-active';
  return 'is-zero';
}

function percentageText(value) {
  return `${nonNegativeNumber(value).toLocaleString('zh-CN', { maximumFractionDigits: 1 })}%`;
}

function quantityText(value) {
  return nonNegativeNumber(value).toLocaleString('zh-CN', { maximumFractionDigits: 3 });
}

function remainingShipmentQuantity(row) {
  const explicit = row?.remainingProductQuantity;
  if (explicit !== '' && explicit !== null && explicit !== undefined && Number.isFinite(Number(explicit))) {
    return nonNegativeNumber(explicit);
  }
  return Math.max(0, nonNegativeNumber(row?.totalProductQuantity) - nonNegativeNumber(row?.shippedProductQuantity));
}

function shipmentSummary(row) {
  const shipped = quantityText(row?.shippedProductQuantity);
  const remaining = quantityText(remainingShipmentQuantity(row));
  return `已发 ${shipped} / 未发 ${remaining}（${percentageText(shipmentPercentage(row))}）`;
}

function financeSummary(row, kind) {
  const completed = kind === 'invoice' ? row?.invoiceCompletedAmount : row?.paymentCompletedAmount;
  const percentage = kind === 'invoice' ? invoicePercentage(row) : paymentPercentage(row);
  return `${money(nonNegativeNumber(completed))} / ${money(nonNegativeNumber(row?.contractAmount))}（${percentageText(percentage)}）`;
}

function expenseSummary(row) {
  return `${money(nonNegativeNumber(row?.expenseCompletedAmount))}（占合同额 ${percentageText(expensePercentage(row))}）`;
}

function clone(value) {
  if (!value || typeof value !== 'object') return value;
  try {
    return structuredClone(value);
  } catch {
    return JSON.parse(JSON.stringify(value));
  }
}

function sameFormValue(left, right) {
  if (left === right) return true;
  if (!left || !right || typeof left !== 'object' || typeof right !== 'object') return false;
  if (Array.isArray(left) !== Array.isArray(right)) return false;
  const keys = Object.keys(left);
  return keys.length === Object.keys(right).length
    && keys.every(key => Object.hasOwn(right, key) && sameFormValue(left[key], right[key]));
}

function initializedFormBaseline(baseline, before, after) {
  if (sameFormValue(baseline, before)) return clone(after);
  if (!baseline || !before || !after || [baseline, before, after].some(value => typeof value !== 'object' || Array.isArray(value))) return clone(baseline);
  const result = clone(baseline);
  for (const key of Object.keys(after)) {
    if (Object.hasOwn(before, key) && !Object.hasOwn(baseline, key)) continue;
    result[key] = initializedFormBaseline(baseline[key], before[key], after[key]);
  }
  for (const key of Object.keys(before)) {
    if (!Object.hasOwn(after, key) && sameFormValue(baseline[key], before[key])) delete result[key];
  }
  return result;
}

function formFromOpportunity(opportunity = {}) {
  const opportunityId = String(opportunity?.id || opportunity?.opportunityId || '').trim();
  const initialAmount = initialOpportunityContractAmount(opportunity);
  // Only contract business fields cross this boundary. CRM attachment IDs and
  // workflow/finance state are owned by CRM and cannot be reused by this app.
  const sourceDetails = opportunity.contractDetails || {};
  const contractDetails = Object.fromEntries([
    'buyerType', 'buyerSourceId', 'buyerName', 'buyerBusinessInfo', 'sellerBusinessInfo',
    'warrantyStatus', 'warrantyYears', 'productLines', 'payment', 'delivery', 'internal', 'sectionOverrides',
  ].filter(key => Object.hasOwn(sourceDetails, key)).map(key => [key, clone(sourceDetails[key])]));
  // CRM serializes unused delivery fields as empty strings. Apply the default
  // only when importing a new order, so clearing or editing a draft stays literal.
  const sourceDelivery = contractDetails.delivery || {};
  if (!deliveryTimeText(sourceDelivery).trim()) {
    contractDetails.delivery = { ...sourceDelivery, leadTimeText: DEFAULT_DELIVERY_TIME_TEXT };
  }
  contractDetails.projectInfo = projectInfoFromOpportunity(opportunity);
  if (initialAmount !== null) contractDetails.contractAmountOverride = initialAmount;
  return {
    id: opportunityId,
    contractId: '',
    opportunityId,
    opportunityName: opportunity?.name || '',
    name: opportunity?.name || '',
    customerId: opportunity?.customerId || '',
    customerName: opportunity?.customerName || '',
    customerFullName: opportunity?.customerFullName || '',
    customerBusinessInfo: clone(opportunity?.customerBusinessInfo || {}),
    customerProvince: opportunity?.customerProvince || '',
    customerCity: opportunity?.customerCity || '',
    dealerCustomerId: opportunity?.dealerCustomerId || '',
    dealerCustomerName: opportunity?.dealerCustomerName || '',
    dealerCustomerProvince: opportunity?.dealerCustomerProvince || '',
    dealerCustomerCity: opportunity?.dealerCustomerCity || '',
    stage: opportunity?.stage || '',
    ownerUserId: opportunity?.ownerUserId || '',
    owner: opportunity?.owner || '',
    businessUserId: opportunity?.businessUserId || '',
    businessUserName: opportunity?.businessUserName || '',
    contractLocked: false,
    contractLockedAt: '',
    contractLockedBy: '',
    contractLockedByName: '',
    splitLocked: false,
    splitLockedAt: '',
    splitLockedBy: '',
    splitLockedByName: '',
    splitProductLines: [],
    ourAmount: initialAmount ?? '',
    contractSigningDate: opportunity.contractSigningDate || opportunity.signingDate || '',
    contractAttachment: [],
    auxiliaryExpenses: clone(opportunity.auxiliaryExpenses || []),
    contractDetails,
    sellerName: opportunity.sellerName || opportunity.signingCompany || '',
    signingCompany: opportunity.signingCompany || opportunity.sellerName || '',
    companyEntityId: opportunity.companyEntityId || '',
    companyBusinessInfo: clone(opportunity.companyBusinessInfo || {}),
    contractType: opportunity.contractType || '标准合同',
    bindOpportunity: opportunityId ? true : null,
  };
}

function formFromItem(item) {
  const details = clone(item?.contractDetails || item?.details || {});
  const projectSource = { ...item, ...item?.opportunity };
  if (item?.application) {
    for (const key of ['customerId', 'customerName']) {
      if (Object.hasOwn(item, key)) projectSource[key] = item[key];
    }
  }
  details.projectInfo = details.projectInfo ? normalizeProjectInfo(details.projectInfo) : projectInfoFromOpportunity(projectSource);
  details.contractNo = String(item?.contractNo || details.contractNo || '');
  if (Object.prototype.hasOwnProperty.call(item || {}, 'buyerName')) details.buyerName = String(item?.buyerName || '');
  if (item?.companyBusinessInfo && typeof item.companyBusinessInfo === 'object') {
    details.sellerBusinessInfo = clone(item.companyBusinessInfo);
  }
  if (Array.isArray(item?.productLines)) details.productLines = clone(item.productLines);
  if (Array.isArray(item?.contractAttachment)) details.attachments = clone(item.contractAttachment);
  const contractAmount = item?.contractAmount ?? item?.ourAmount ?? '';
  return {
    id: String(item?.opportunityId || ''),
    contractId: String(item?.contractId || item?.id || ''),
    application: clone(item?.application || null),
    opportunityId: String(item?.opportunityId || ''),
    opportunityName: item?.opportunityName || item?.opportunity?.name || '',
    name: item?.name || '',
    customerId: item?.customerId || '',
    customerName: item?.customerName || '',
    customerFullName: item?.customerFullName || '',
    customerBusinessInfo: clone(item?.customerBusinessInfo || {}),
    customerProvince: item?.customerProvince || '',
    customerCity: item?.customerCity || '',
    dealerCustomerId: item?.dealerCustomerId || '',
    dealerCustomerName: item?.dealerCustomerName || '',
    dealerCustomerProvince: item?.dealerCustomerProvince || '',
    dealerCustomerCity: item?.dealerCustomerCity || '',
    stage: item?.stage || '',
    ownerUserId: item?.ownerUserId || '',
    owner: item?.owner || '',
    businessUserId: item?.businessUserId || '',
    businessUserName: item?.businessUserName || '',
    contractLocked: Boolean(item?.contractLocked),
    contractLockedAt: item?.contractLockedAt || '',
    contractLockedBy: item?.contractLockedBy || '',
    contractLockedByName: item?.contractLockedByName || '',
    splitLocked: Boolean(item?.splitLocked),
    splitLockedAt: item?.splitLockedAt || '',
    splitLockedBy: item?.splitLockedBy || '',
    splitLockedByName: item?.splitLockedByName || '',
    splitProductLines: clone(item?.splitProductLines || []),
    ourAmount: contractAmount,
    contractSigningDate: item?.signingDate || item?.contractSigningDate || '',
    contractAttachment: clone(item?.contractAttachment || []),
    contractNo: details.contractNo,
    auxiliaryExpenses: clone(item?.auxiliaryExpenses || []),
    contractDetails: details,
    sellerName: item?.sellerName || item?.signingCompany || '',
    signingCompany: item?.signingCompany || item?.sellerName || '',
    companyEntityId: item?.companyEntityId || '',
    companyBusinessInfo: clone(item?.companyBusinessInfo || {}),
    contractType: item?.contractType || '标准合同',
    bindOpportunity: Object.hasOwn(item || {}, 'bindOpportunity') ? item.bindOpportunity : Boolean(item?.opportunityId),
  };
}

function projectSelectOption(item) {
  return {
    value: String(item?.id || ''),
    label: item?.name || '未命名商机',
    description: `${item?.owner || '未指定销售'} · ${item?.customerName || '未指定终端用户'}`,
    searchText: [item?.name, item?.owner, item?.customerName].filter(Boolean).join(' '),
  };
}

function applyWorkflowOverview(counts) {
  if (!counts || typeof counts !== 'object') {
    workflowInProgressCounts.value = {};
    workflowOverviewLoaded.value = false;
    workflowOverviewError.value = '订单阶段进行中数量暂不可用';
    return false;
  }
  workflowInProgressCounts.value = counts && typeof counts === 'object' ? { ...counts } : {};
  workflowOverviewLoaded.value = true;
  workflowOverviewError.value = '';
  return true;
}

async function refreshWorkflowOverview() {
  if (props.drawerOnly) return;
  const sequence = ++workflowOverviewRequestSequence;
  try {
    const response = await loadCrmContracts({
      includeWorkflowOverview: 1,
      page: 1,
      pageSize: 1,
    });
    if (sequence === workflowOverviewRequestSequence) {
      applyWorkflowOverview(response.workflowInProgressCounts);
    }
  } catch {
    // Keep the last successful overview while the list retains its current data.
    if (!workflowOverviewLoaded.value) {
      workflowOverviewError.value = '订单阶段进行中数量暂不可用';
    }
  }
}

function scheduleWorkflowOverviewRefresh() {
  if (props.drawerOnly) return;
  window.clearTimeout(workflowOverviewRefreshTimer);
  workflowOverviewRefreshTimer = window.setTimeout(
    workflowInProgressStage.value ? loadRows : refreshWorkflowOverview,
    120,
  );
}

async function loadRows() {
  if (props.drawerOnly) return null;
  const sequence = ++listRequestSequence;
  loading.value = true;
  loadError.value = '';
  try {
    const response = await loadCrmContracts({
      q: searchText.value.trim(),
      projectName: listFilters.projectName.trim(),
      buyerName: listFilters.buyerName.trim(),
      owner: listFilters.owner.trim(),
      businessUser: listFilters.businessUser.trim(),
      contractNo: listFilters.contractNo.trim(),
      signingDate: listFilters.signingDate.trim(),
      contractAmount: listFilters.contractAmount.trim(),
      productCount: listFilters.productCount.trim(),
      shipmentProgress: listFilters.shipmentProgress,
      invoiceProgress: listFilters.invoiceProgress,
      paymentProgress: listFilters.paymentProgress,
      expensePresence: listFilters.expensePresence,
      workflowInProgressStage: workflowInProgressStage.value,
      includeWorkflowOverview: 1,
      page: page.value,
      pageSize: PAGE_SIZE,
    });
    if (sequence !== listRequestSequence) return response;
    rows.value = response.items;
    total.value = response.total;
    page.value = response.page;
    totalPages.value = response.totalPages;
    applyWorkflowOverview(response.workflowInProgressCounts);
    syncOrderListStateToUrl();
    restoreOrderDetailFromUrl();
  } catch (error) {
    if (sequence !== listRequestSequence) return null;
    rows.value = [];
    total.value = 0;
    totalPages.value = 1;
    loadError.value = error instanceof Error ? error.message : '合同清单加载失败';
  } finally {
    if (sequence === listRequestSequence) loading.value = false;
  }
}

function warmProductCatalog() {
  loadCrmProducts({
    productDomain: '自制设备',
    excludeEliminated: 1,
    page: 1,
    pageSize: 12,
  }).catch(() => {
    // Product selection keeps its normal retry and error state if warmup fails.
  });
}

async function loadProjects(query = '') {
  projectLoading.value = true;
  try {
    const response = await loadOpportunities({ view: 'list-lite', q: query, page: 1, pageSize: 100 });
    projectOptions.value = Array.isArray(response.items) ? response.items : [];
  } catch {
    projectOptions.value = [];
  } finally {
    projectLoading.value = false;
  }
}

function isCurrentDrawerRequest(request, id) {
  return request === drawerDetailRequest && drawerOpen.value && String(selected.value?.id) === String(id);
}

async function openRow(row, returnFocus = null) {
  if (!row?.id) return;
  const request = ++drawerDetailRequest;
  applicationApiError.value = '';
  ++applicationCapabilityRequest;
  applicationApiLoading.value = false;
  executionBlocked.value = false;
  drawerReturnFocus = returnFocus instanceof HTMLElement
    ? returnFocus
    : (document.activeElement instanceof HTMLElement ? document.activeElement : null);
  drawerOpen.value = true;
  drawerLoading.value = true;
  drawerContentReady.value = false;
  drawerError.value = '';
  selected.value = row;
  editForm.value = null;
  originalForm.value = null;
  deleteConfirmOpen.value = false;
  deleteError.value = '';
  reviewVerifyOpen.value = false;
  stageAction.value = ''; stageActionError.value = '';
  reviewVerifyError.value = '';
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
  contractFieldErrors.value = new Set();
  contractWorkspaceTab.value = 'contract';
  splitProductDraft.value = clone(row?.splitProductLines || []);
  originalSplitProductDraft.value = clone(splitProductDraft.value);
  splitEditing.value = false;
  splitLockConfirmOpen.value = false;
  splitLockConfirmAction.value = 'lock';
  splitLockError.value = '';
  splitDeleteTarget.value = null;
  splitDeleteError.value = '';
  archiveConfirmOpen.value = false;
  archiveConfirmAction.value = 'archive';
  archiveSaving.value = false;
  archiveError.value = '';
  try {
    const item = await loadCrmContract(row.id);
    if (!isCurrentDrawerRequest(request, row.id)) return false;
    if (!item) throw new Error('订单详情加载失败，请重试');
    selected.value = item;
    splitProductDraft.value = clone(item.splitProductLines || []);
    originalSplitProductDraft.value = clone(splitProductDraft.value);
    splitEditing.value = false;
    drawerContentReady.value = true;
  } catch (error) {
    if (isCurrentDrawerRequest(request, row.id)) drawerError.value = error instanceof Error ? error.message : '订单详情加载失败';
  } finally {
    if (isCurrentDrawerRequest(request, row.id)) {
      drawerLoading.value = false;
      if (drawerContentReady.value) ensureOrderReviewEditing();
      syncOrderDetailStateToUrl();
    }
  }
  return isCurrentDrawerRequest(request, row.id);
}

function retryOrderDetail() {
  if (drawerLoading.value || !selected.value) return;
  openRow(selected.value, drawerReturnFocus);
}

async function startCreate() {
  if (props.suspended || !canApply.value) return;
  ++drawerDetailRequest;
  drawerLoading.value = false;
  drawerContentReady.value = true;
  drawerReturnFocus = document.activeElement;
  selected.value = null;
  editForm.value = formFromOpportunity();
  originalForm.value = clone(editForm.value);
  drawerError.value = '';
  deleteConfirmOpen.value = false;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
  contractFieldErrors.value = new Set();
  contractWorkspaceTab.value = 'application';
  splitProductDraft.value = [];
  originalSplitProductDraft.value = [];
  splitEditing.value = false;
  splitLockConfirmOpen.value = false;
  splitLockConfirmAction.value = 'lock';
  splitLockError.value = '';
  splitDeleteTarget.value = null;
  splitDeleteError.value = '';
  archiveConfirmOpen.value = false;
  archiveConfirmAction.value = 'archive';
  archiveSaving.value = false;
  archiveError.value = '';
  drawerOpen.value = true;
  replaceWorkspaceUrlParams({ 'orders-open': '', 'orders-detail-view': '' });
  loadApplicationCapability();
  await loadProjects('');
}

function setOpportunityBinding(value) {
  if (!editForm.value || saving.value || props.suspended || typeof value !== 'boolean' || editForm.value.bindOpportunity === value) return;
  editForm.value.bindOpportunity = value;
  projectDetailRequest += 1;
  projectDetailLoading.value = false;
  if (!value) {
    editForm.value.opportunityId = '';
    editForm.value.opportunityName = '';
    editForm.value.id = '';
  } else {
    loadProjects('');
  }
  clearResolvedContractFieldErrors();
}

function startEdit() {
  if (!drawerContentReady.value || drawerLoading.value || !selected.value || !canEditCurrentStage.value || (contractWorkspaceTab.value !== 'agreements' && contractLocked.value) || props.suspended) return;
  editForm.value = formFromItem(selected.value);
  originalForm.value = clone(editForm.value);
  drawerError.value = '';
  deleteConfirmOpen.value = false;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
  contractFieldErrors.value = new Set();
  if (isApplicationStage.value) loadApplicationCapability();
  loadProjects('');
}

function cancelEdit() {
  if (formChanged.value) {
    pendingDiscardAction.value = isCreating.value ? 'close' : 'cancel-edit';
    discardConfirmOpen.value = true;
    return;
  }
  if (isCreating.value) {
    finishCloseDrawer();
    return;
  }
  editForm.value = null;
  originalForm.value = null;
}

function updateSplitProductDraft(rows) {
  if (!canManageSplit.value) return;
  splitProductDraft.value = clone(Array.isArray(rows) ? rows : []);
  splitEditing.value = splitChanged.value;
  drawerError.value = '';
}

function cancelSplitEdit() {
  if (!splitEditing.value) return;
  if (splitChanged.value) {
    pendingDiscardAction.value = 'cancel-split';
    discardConfirmOpen.value = true;
    return;
  }
  splitProductDraft.value = clone(originalSplitProductDraft.value);
  splitEditing.value = false;
}

function finishCloseDrawer() {
  const returnFocus = drawerReturnFocus;
  drawerReturnFocus = null;
  projectDetailRequest += 1;
  ++drawerDetailRequest;
  drawerOpen.value = false;
  drawerLoading.value = false;
  drawerContentReady.value = false;
  applicationApiError.value = '';
  ++applicationCapabilityRequest;
  applicationApiLoading.value = false;
  executionBlocked.value = false;
  reviewVerifyOpen.value = false;
  stageAction.value = ''; stageActionError.value = '';
  reviewVerifyError.value = '';
  deleteError.value = '';
  selected.value = null;
  editForm.value = null;
  originalForm.value = null;
  projectDetailLoading.value = false;
  drawerError.value = '';
  deleteConfirmOpen.value = false;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
  contractFieldErrors.value = new Set();
  splitProductDraft.value = [];
  originalSplitProductDraft.value = [];
  splitEditing.value = false;
  splitLockConfirmOpen.value = false;
  splitLockConfirmAction.value = 'lock';
  splitLockError.value = '';
  splitDeleteTarget.value = null;
  splitDeleteError.value = '';
  archiveConfirmOpen.value = false;
  archiveConfirmAction.value = 'archive';
  archiveSaving.value = false;
  archiveError.value = '';
  syncOrderDetailStateToUrl();
  nextTick(() => returnFocus?.focus?.({ preventScroll: true }));
}

function closeDrawer(force = false) {
  // DOM events from the close button/backdrop must not count as a forced close.
  const forceClose = force === true;
  if (buyerCreateOpen.value || partyInfoOpen.value || executionBlocked.value || (!forceClose && (saving.value || deleting.value || archiveSaving.value || deleteConfirmOpen.value || stageAction.value || reviewVerifyOpen.value))) return;
  if (!forceClose && hasPendingChanges()) {
    pendingDiscardAction.value = 'close';
    discardConfirmOpen.value = true;
    return;
  }
  finishCloseDrawer();
}

function discardChanges() {
  const action = pendingDiscardAction.value;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
  if (action === 'cancel-edit' && selected.value) {
    editForm.value = null;
    originalForm.value = null;
    drawerError.value = '';
    return;
  }
  if (action === 'cancel-split' && selected.value) {
    splitProductDraft.value = clone(originalSplitProductDraft.value);
    splitEditing.value = false;
    drawerError.value = '';
    return;
  }
  finishCloseDrawer();
}

function stripHiddenBusinessContacts(value) {
  const snapshot = clone(value && typeof value === 'object' ? value : {});
  ['address', 'phone', 'businessAddress', 'businessPhone'].forEach(key => delete snapshot[key]);
  return snapshot;
}

function contractProductPayload(line = {}) {
  return {
    id: line.id,
    productId: line.productId,
    kingdeeCode: String(line.kingdeeCode || ''),
    productName: String(line.productName || ''),
    specModel: String(line.specModel || ''),
    brandModel: String(line.brandModel || ''),
    customizationType: line.customizationType === 'custom' ? 'custom' : 'standard',
    unit: String(line.unit || ''),
    salePrice: line.salePrice,
    quantity: line.quantity,
    taxRate: line.taxRate,
    remark: String(line.remark || ''),
  };
}

function contractPayload(form) {
  const editableDetails = clone(contractFormRef.value?.detailsForSave?.() || form?.contractDetails || {});
  const productLines = Array.isArray(form?.productLines)
    ? form.productLines
    : Array.isArray(editableDetails.productLines) ? editableDetails.productLines : [];
  const contractAttachment = Array.isArray(form?.contractAttachment)
    ? form.contractAttachment
    : Array.isArray(editableDetails.attachments) ? editableDetails.attachments : [];
  const contractNo = String(form?.contractNo || editableDetails.contractNo || '').trim();
  const buyerName = String(form?.buyerName || editableDetails.buyerName || '').trim();
  const companyBusinessInfo = stripHiddenBusinessContacts(
    form?.companyBusinessInfo || editableDetails.sellerBusinessInfo || {},
  );
  const contractAmount = effectiveContractAmount({ ...editableDetails, productLines });
  const payment = editableDetails.payment && typeof editableDetails.payment === 'object' ? editableDetails.payment : {};
  const delivery = editableDetails.delivery && typeof editableDetails.delivery === 'object' ? editableDetails.delivery : {};
  const internal = editableDetails.internal && typeof editableDetails.internal === 'object' ? editableDetails.internal : {};
  const rawWarrantyStatus = String(editableDetails.warrantyStatus || '').trim();
  const warrantyStatus = ['有', '无'].includes(rawWarrantyStatus)
    ? rawWarrantyStatus
    : editableDetails.warrantyYears === '' || editableDetails.warrantyYears === null || editableDetails.warrantyYears === undefined
      ? '无'
      : '有';
  const details = {
    projectInfo: normalizeProjectInfo(editableDetails.projectInfo),
    buyerType: String(editableDetails.buyerType || '终端用户'),
    buyerSourceId: String(editableDetails.buyerSourceId || ''),
    buyerBusinessInfo: stripHiddenBusinessContacts(editableDetails.buyerBusinessInfo || {}),
    warrantyStatus,
    warrantyYears: warrantyStatus === '有' ? (editableDetails.warrantyYears ?? '') : '',
    ...(hasManualContractAmount(editableDetails) ? { contractAmountOverride: editableDetails.contractAmountOverride } : {}),
    amountUppercase: String(editableDetails.amountUppercase || ''),
    sectionOverrides: clone(editableDetails.sectionOverrides || {}),
    payment: {
      mode: payment.mode === 'manual' ? 'manual' : 'standard',
      advancePercent: payment.advancePercent,
      manualTerm: String(payment.manualTerm || ''),
    },
    delivery: {
      date: '',
      standardLeadDays: '',
      leadTimeText: deliveryTimeText(delivery),
      address: String(delivery.address || ''),
      packageRequirement: String(delivery.packageRequirement || ''),
      transportRequirement: String(delivery.transportRequirement || ''),
    },
    internal: {
      reviewNote: String(internal.reviewNote || ''),
      otherNote: String(internal.otherNote || ''),
    },
  };
  const opportunityId = form?.bindOpportunity ? String(form?.opportunityId || '').trim() : '';
  const useApplicationCustomer = isApplicationStage.value || Boolean(selected.value?.application);
  const customerId = useApplicationCustomer ? details.projectInfo.customerId : (form?.customerId || details.projectInfo.customerId || '');
  const customerName = useApplicationCustomer ? details.projectInfo.customerName : (form?.customerName || details.projectInfo.customerName || '');
  const sameCustomer = customerId === form?.customerId;
  return {
    opportunityId,
    bindOpportunity: form?.bindOpportunity ?? null,
    projectName: form?.name || '',
    customerId,
    customerName,
    customerBusinessInfo: stripHiddenBusinessContacts(sameCustomer ? form?.customerBusinessInfo || {} : {}),
    customerProvince: sameCustomer ? form?.customerProvince || '' : '',
    customerCity: sameCustomer ? form?.customerCity || '' : '',
    ownerUserId: form?.ownerUserId || '',
    owner: form?.owner || '',
    businessUserId: form?.businessUserId || '',
    businessUserName: form?.businessUserName || '',
    contractAmount,
    ...(contractWorkspaceTab.value === 'agreements' ? { contractNo, contractType: form?.contractType || '标准合同' } : {}),
    sellerName: form?.sellerName || form?.signingCompany || '',
    signingDate: form?.contractSigningDate || '',
    buyerName,
    companyEntityId: form?.companyEntityId || '',
    companyBusinessInfo,
    productLines: productLines.map(contractProductPayload),
    ...(contractWorkspaceTab.value === 'agreements' ? { contractAttachment: clone(contractAttachment) } : {}),
    contractDetails: details,
    auxiliaryExpenses: clone(form?.auxiliaryExpenses || []),
    updatedAt: selected.value?.updatedAt || '',
  };
}

async function saveContract() {
  if (!editForm.value || saving.value || reviewVerifyOpen.value || props.suspended || buyerCreateOpen.value || partyInfoOpen.value) return;
  if (isApplicationStage.value && (!applicationApiReady.value || applicationApiLoading.value)) return;
  if (isCreating.value ? (!isApplicationStage.value || !canApply.value) : !canEditCurrentStage.value) return;
  if (isApplicationStage.value && String(editForm.value.contractDetails?.contractAmountOverride ?? '').trim()) {
    const amountError = contractAmountError(editForm.value.contractDetails);
    if (amountError) {
      drawerError.value = amountError;
      await contractFormRef.value?.revealField?.('contractAmount');
      return;
    }
  }
  const validation = validateCurrentDraft(editForm.value);
  if (validation.missing.length) {
    await showContractValidation(validation);
    return;
  }
  saving.value = true;
  drawerError.value = '';
  try {
    const payload = contractPayload(editForm.value);
    const saved = isApplicationStage.value
      ? (await (isCreating.value
        ? apiPost('/api/production-order-new/order-applications', payload)
        : apiPut(`/api/production-order-new/order-applications/${encodeURIComponent(selected.value.id)}`, payload))).item
      : contractWorkspaceTab.value === 'agreements'
        ? await updateCrmContractWorkflow(selected.value.id, 'save_contract_info', {
          contractNo: payload.contractNo, contractType: payload.contractType,
          attachments: payload.contractAttachment, updatedAt: selected.value.updatedAt,
        })
        : await updateCrmContract(selected.value.id, payload);
    if (!saved) throw new Error('订单保存失败');
    selected.value = saved;
    splitProductDraft.value = clone(saved.splitProductLines || []);
    originalSplitProductDraft.value = clone(splitProductDraft.value);
    splitEditing.value = false;
    editForm.value = null;
    originalForm.value = null;
    ensureOrderReviewEditing();
    contractFieldErrors.value = new Set();
    syncOrderDetailStateToUrl();
    await loadRows();
  } catch (error) {
    drawerError.value = error instanceof Error ? error.message : '订单保存失败';
  } finally {
    saving.value = false;
  }
}

function closeReviewVerify() {
  if (saving.value) return;
  reviewVerifyOpen.value = false;
  reviewVerifyError.value = '';
}

async function requestReviewVerify() {
  if (contractWorkspaceTab.value !== 'contract' || !canVerifyOrderReview.value || !reviewVerificationReady.value
    || !drawerContentReady.value || drawerLoading.value || saving.value || props.suspended || executionBlocked.value
    || buyerCreateOpen.value || partyInfoOpen.value || projectDetailLoading.value) return;
  const validation = validateOrderSaveDraft(editForm.value || formFromItem(selected.value));
  if (validation.missing.length) {
    await showContractValidation(validation);
    return;
  }
  reviewVerifyError.value = '';
  reviewVerifyOpen.value = true;
}

async function verifyOrderReview() {
  if (!reviewVerifyOpen.value || !canVerifyOrderReview.value || !reviewVerificationReady.value
    || saving.value || props.suspended) return;
  saving.value = true;
  reviewVerifyError.value = '';
  drawerError.value = '';
  try {
    const saved = await updateCrmContractWorkflow(selected.value.id, 'verify_order_review',
      contractPayload(editForm.value || formFromItem(selected.value)));
    if (!saved || !(saved.orderReviewVerified ?? saved.contractLocked)) throw new Error('核验结果未确认，请重新读取订单后重试。');
    selected.value = saved;
    editForm.value = null;
    originalForm.value = null;
    contractWorkspaceTab.value = 'split';
    saving.value = false;
    reviewVerifyOpen.value = false;
    contractFieldErrors.value = new Set();
    splitProductDraft.value = clone(saved.splitProductLines || []);
    originalSplitProductDraft.value = clone(splitProductDraft.value);
    splitEditing.value = false;
    syncOrderDetailStateToUrl();
    await loadRows();
  } catch (error) {
    reviewVerifyError.value = error instanceof Error ? error.message : '核验失败，请重试';
  } finally {
    saving.value = false;
  }
}

function requestDeleteOrder() {
  if (!drawerContentReady.value || !canDeleteOrder.value || saving.value || deleting.value || props.suspended || executionBlocked.value || hasPendingChanges()) return;
  deleteError.value = '';
  deleteConfirmOpen.value = true;
}

function closeDeleteConfirm() {
  if (deleting.value) return;
  deleteConfirmOpen.value = false;
  deleteError.value = '';
}

async function persistSplitProducts(rowsToSave, force = false, { stageDraft = true } = {}) {
  if (!selected.value?.id || !canManageSplit.value || saving.value) return false;
  const nextRows = clone(Array.isArray(rowsToSave) ? rowsToSave : []);
  const hasChanges = JSON.stringify(nextRows) !== JSON.stringify(originalSplitProductDraft.value);
  if (!force && !hasChanges) return true;
  if (stageDraft) {
    splitProductDraft.value = nextRows;
    splitEditing.value = true;
  }
  saving.value = true;
  drawerError.value = '';
  try {
    const saved = await updateCrmContractWorkflow(selected.value.id, 'save_split_products', {
      splitProductLines: clone(nextRows),
      updatedAt: selected.value.updatedAt || '',
    });
    if (!saved) throw new Error('拆单产品保存失败');
    selected.value = saved;
    splitProductDraft.value = clone(saved.splitProductLines || []);
    originalSplitProductDraft.value = clone(splitProductDraft.value);
    splitEditing.value = false;
    await loadRows();
    return true;
  } catch (error) {
    drawerError.value = error instanceof Error ? error.message : '拆单产品保存失败';
    return false;
  } finally {
    saving.value = false;
  }
}

function saveSplitProducts() {
  return persistSplitProducts(splitProductDraft.value);
}

function requestSplitProductDelete(request) {
  if (!canManageSplit.value || saving.value || splitDeleteTarget.value) return;
  const index = Number(request?.index);
  if (!Number.isInteger(index) || index < 0 || !splitProductDraft.value[index]) return;
  splitDeleteError.value = '';
  splitDeleteTarget.value = {
    index,
    id: String(request?.line?.id || splitProductDraft.value[index]?.id || ''),
    productName: String(request?.line?.productName || splitProductDraft.value[index]?.productName || '未命名产品'),
  };
}

function closeSplitProductDelete() {
  if (splitDeleteBusy.value) return;
  splitDeleteTarget.value = null;
  splitDeleteError.value = '';
}

function splitProductDeleteIndex(target, rowsToSearch) {
  const rowsToCheck = Array.isArray(rowsToSearch) ? rowsToSearch : [];
  const requestedIndex = Number(target?.index);
  const targetId = String(target?.id || '');
  if (
    Number.isInteger(requestedIndex)
    && requestedIndex >= 0
    && requestedIndex < rowsToCheck.length
    && (!targetId || String(rowsToCheck[requestedIndex]?.id || '') === targetId)
  ) return requestedIndex;
  if (targetId) return rowsToCheck.findIndex(row => String(row?.id || '') === targetId);
  return -1;
}

async function confirmSplitProductDelete() {
  const target = splitDeleteTarget.value;
  if (!target || splitDeleteBusy.value) return;
  const nextRows = clone(splitProductDraft.value);
  const index = splitProductDeleteIndex(target, nextRows);
  if (index < 0) {
    splitDeleteError.value = '该拆单产品已不存在，请关闭后刷新重试';
    return;
  }
  nextRows.splice(index, 1);
  splitDeleteError.value = '';
  updateSplitProductDraft(nextRows);
  splitDeleteTarget.value = null;
  splitDeleteError.value = '';
}

function requestSplitLock(action = 'lock') {
  if (saving.value || !selected.value?.id) return;
  if (action === 'lock' && !canLockSplit.value) return;
  if (action === 'unlock' && (!splitLocked.value || !canUnlockSplit.value)) return;
  splitLockConfirmAction.value = action;
  splitLockError.value = '';
  splitLockConfirmOpen.value = true;
}

function closeSplitLockConfirm() {
  if (splitLockBusy.value) return;
  splitLockConfirmOpen.value = false;
  splitLockError.value = '';
}

function openSplitProcurementDates(sourceLineId) {
  if (saving.value) return;
  closeSplitLockConfirm();
  closeStageAction();
  selectContractWorkspaceTab('procurement');
  if (contractWorkspaceTab.value === 'procurement') procurementDateTarget.value = sourceLineId;
}

async function confirmSplitLock() {
  if (!splitLockConfirmOpen.value || splitLockBusy.value || !selected.value?.id) return;
  const unlocking = splitLockConfirmAction.value === 'unlock';
  if (unlocking && (!splitLocked.value || !canUnlockSplit.value)) return;
  if (!unlocking && !canLockSplit.value) return;
  if (!unlocking && !splitDateCheckRef.value?.ready) return;
  saving.value = true;
  drawerError.value = '';
  splitLockError.value = '';
  try {
    const saved = await updateCrmContractWorkflow(
      selected.value.id,
      unlocking ? 'unlock_split_products' : 'lock_split_products',
      { updatedAt: selected.value.updatedAt || '', returnResolution: unlocking ? undefined : splitDateCheckRef.value?.resolution },
    );
    if (!saved) throw new Error(unlocking ? '拆单结果解锁失败' : '拆单完成确认失败');
    selected.value = saved;
    splitProductDraft.value = clone(saved.splitProductLines || []);
    originalSplitProductDraft.value = clone(splitProductDraft.value);
    splitEditing.value = false;
    splitLockConfirmOpen.value = false;
    await loadRows();
  } catch (error) {
    const message = error instanceof Error
      ? error.message
      : (unlocking ? '拆单结果解锁失败' : '拆单完成确认失败');
    splitLockError.value = message;
    drawerError.value = message;
  } finally {
    saving.value = false;
  }
}

function requestArchiveToggle(action = contractArchived.value ? 'unarchive' : 'archive') {
  if (!selected.value?.id || !canToggleArchive.value || workflowEditing.value || saving.value || archiveSaving.value) return;
  if (contractFormRef.value?.hasPendingContractNumberChange?.()) {
    drawerError.value = '请先保存合同编号，或按 Esc 恢复原编号';
    return;
  }
  archiveConfirmAction.value = action === 'unarchive' ? 'unarchive' : 'archive';
  archiveError.value = '';
  drawerError.value = '';
  archiveConfirmOpen.value = true;
}

function closeArchiveConfirm() {
  if (archiveSaving.value) return;
  archiveConfirmOpen.value = false;
  archiveError.value = '';
}

async function confirmArchiveToggle() {
  if (!archiveConfirmOpen.value || archiveSaving.value || saving.value || !selected.value?.id || !canToggleArchive.value) return;
  const unarchiving = archiveConfirmAction.value === 'unarchive';
  let completed = false;
  archiveSaving.value = true;
  archiveError.value = '';
  drawerError.value = '';
  try {
    const saved = await updateCrmContractWorkflow(
      selected.value.id,
      unarchiving ? 'unarchive_contract' : 'archive_contract',
      { updatedAt: selected.value.updatedAt || '' },
    );
    if (!saved) throw new Error(unarchiving ? '取消归档失败' : '订单归档失败');
    selected.value = saved;
    await loadRows();
    completed = true;
  } catch (error) {
    const message = error instanceof Error
      ? error.message
      : (unarchiving ? '取消归档失败' : '订单归档失败');
    archiveError.value = message;
    drawerError.value = message;
  } finally {
    archiveSaving.value = false;
    if (completed) archiveConfirmOpen.value = false;
  }
}

async function saveLockedContractAttachments(attachments) {
  if (!selected.value?.id || !canEditLockedAttachments.value || saving.value || attachmentSaving.value) return;
  saving.value = true;
  attachmentSaving.value = true;
  drawerError.value = '';
  try {
    const saved = await updateCrmContractWorkflow(selected.value.id, 'save_contract_attachments', {
      attachments: clone(attachments || []),
      updatedAt: selected.value.updatedAt || '',
    });
    if (!saved) throw new Error('合同附件保存失败');
    selected.value = saved;
    await loadRows();
  } catch (error) {
    drawerError.value = error instanceof Error ? error.message : '合同附件保存失败';
  } finally {
    attachmentSaving.value = false;
    saving.value = false;
  }
}

async function saveLockedContractNumber(contractNo) {
  if (!selected.value?.id || !canEditLockedContractNumber.value || saving.value || contractNumberSaving.value) return;
  saving.value = true;
  contractNumberSaving.value = true;
  drawerError.value = '';
  try {
    const saved = await updateCrmContractWorkflow(selected.value.id, 'save_contract_number', {
      contractNo: String(contractNo || '').trim(),
      updatedAt: selected.value.updatedAt || '',
    });
    if (!saved) throw new Error('合同编号保存失败');
    selected.value = saved;
    await loadRows();
  } catch (error) {
    drawerError.value = error instanceof Error ? error.message : '合同编号保存失败';
  } finally {
    contractNumberSaving.value = false;
    saving.value = false;
  }
}

async function confirmDelete() {
  if (!deleteConfirmOpen.value || !canDeleteOrder.value || deleting.value || saving.value || props.suspended) return;
  deleting.value = true;
  deleteError.value = '';
  try {
    await deleteCrmContract(selected.value.id);
    closeDrawer(true);
    await loadRows();
  } catch (error) {
    deleteError.value = error instanceof Error ? error.message : '订单删除失败';
  } finally {
    deleting.value = false;
  }
}

async function selectProject(item) {
  if (!editForm.value || !item) return;
  editForm.value.bindOpportunity = true;
  const creating = isCreating.value;
  projectDetailLoading.value = true;
  if (!drawerError.value.startsWith('还有必填项未填：')) drawerError.value = '';
  const requestId = ++projectDetailRequest;
  try {
    const response = await loadOpportunity(item.id);
    if (requestId !== projectDetailRequest || !drawerOpen.value || !editForm.value) return;
    const opportunity = response?.item || item;
    if (creating) {
      editForm.value = formFromOpportunity(opportunity);
    } else {
      editForm.value.opportunityId = String(opportunity?.id || opportunity?.opportunityId || item.id || '').trim();
      editForm.value.opportunityName = opportunity?.name || item.name || '';
      editForm.value.id = editForm.value.opportunityId;
      editForm.value.bindOpportunity = true;
    }
    clearResolvedContractFieldErrors();
  } catch (error) {
    if (requestId !== projectDetailRequest) return;
    if (creating) editForm.value = { ...formFromOpportunity(), bindOpportunity: true };
    drawerError.value = error instanceof Error ? error.message : '商机详情加载失败';
  } finally {
    if (requestId === projectDetailRequest) projectDetailLoading.value = false;
  }
}

function handleProjectSelection(opportunityId) {
  const normalizedId = String(opportunityId || '').trim();
  if (!normalizedId) {
    projectDetailRequest += 1;
    projectDetailLoading.value = false;
    if (editForm.value) {
      editForm.value.opportunityId = '';
      editForm.value.opportunityName = '';
      editForm.value.id = '';
      editForm.value.bindOpportunity = true;
    }
    clearResolvedContractFieldErrors();
    loadProjects('');
    return;
  }
  const item = projectOptions.value.find(option => String(option?.id || '') === normalizedId);
  if (item) selectProject(item);
}

function handleProjectSearchInput(event) {
  window.clearTimeout(projectSearchTimer);
  const query = String(event?.target?.value || '').trim();
  projectSearchTimer = window.setTimeout(() => loadProjects(query), 180);
}

function updateFormField(key, value, { initialization = false } = {}) {
  if (!editForm.value) return;
  const before = initialization ? clone(editForm.value) : null;
  const nextValue = clone(value);
  editForm.value[key] = nextValue;
  if (key === 'sellerName') editForm.value.signingCompany = nextValue;
  if (key === 'ourAmount') editForm.value.contractAmount = nextValue;
  if (key === 'contractSigningDate') editForm.value.signingDate = nextValue;
  if (key === 'contractDetails' && nextValue && typeof nextValue === 'object') {
    editForm.value.contractNo = nextValue.contractNo || '';
    editForm.value.buyerName = nextValue.buyerName || '';
  }
  // Rebase only system defaults. A delayed company response must preserve
  // differences from any edits the user has already made, including nested fields.
  if (initialization && originalForm.value) {
    originalForm.value = initializedFormBaseline(originalForm.value, before, editForm.value);
  }
  clearResolvedContractFieldErrors();
}

function clearResolvedContractFieldErrors() {
  if (!contractFieldErrors.value.size || !editForm.value) return;
  const currentValidation = validateCurrentDraft(editForm.value);
  const previousErrors = contractFieldErrors.value;
  const remainingItems = currentValidation.missing.filter(item => previousErrors.has(item.key));
  const remaining = new Set(remainingItems.map(item => item.key));
  contractFieldErrors.value = remaining;
  if (drawerError.value.startsWith('还有必填项未填：')) {
    drawerError.value = remainingItems.length
      ? `还有必填项未填：${remainingItems.map(item => item.label).join('、')}`
      : '';
  }
}

async function showContractValidation(validation) {
  contractFieldErrors.value = validation.keys;
  drawerError.value = `还有必填项未填：${validation.labels.join('、')}`;
  const firstKey = validation.missing[0]?.key;
  if (!firstKey) return;
  contractWorkspaceTab.value = ['contractNo', 'contractType', 'attachments'].includes(firstKey) ? 'agreements' : 'contract';
  await nextTick();
  if (await contractFormRef.value?.revealField?.(firstKey)) return;
  const field = contractDrawerRef.value?.querySelector(`[data-field="${firstKey}"]`);
  const scroll = contractDrawerBodyRef.value;
  if (!field || !scroll) return;
  const scrollRect = scroll.getBoundingClientRect();
  const fieldRect = field.getBoundingClientRect();
  const targetTop = scroll.scrollTop + fieldRect.top - scrollRect.top - Math.max(24, (scroll.clientHeight - fieldRect.height) / 2);
  scroll.scrollTo({ top: Math.max(0, targetTop), behavior: 'smooth' });
  const horizontalScroll = field.closest('.product-detail-scroll');
  if (horizontalScroll && horizontalScroll.scrollWidth > horizontalScroll.clientWidth) {
    const horizontalRect = horizontalScroll.getBoundingClientRect();
    const targetLeft = horizontalScroll.scrollLeft
      + fieldRect.left
      - horizontalRect.left
      - Math.max(16, (horizontalScroll.clientWidth - fieldRect.width) / 2);
    horizontalScroll.scrollTo({ left: Math.max(0, targetLeft), behavior: 'smooth' });
  }
  const actionableSelector = 'input:not([disabled]),select:not([disabled]),textarea:not([disabled]),button:not([disabled]),[tabindex]:not([tabindex="-1"])';
  const focusFallbackKey = firstKey.startsWith('buyerBusinessInfo.')
    ? 'buyerName'
    : firstKey.startsWith('sellerBusinessInfo.')
      ? 'sellerName'
      : '';
  const focusRoot = field.matches(actionableSelector)
    ? field
    : field.querySelector(actionableSelector)
      || (focusFallbackKey
        ? contractDrawerRef.value?.querySelector(`[data-field="${focusFallbackKey}"]`)
        : null);
  const focusTarget = focusRoot?.matches?.(actionableSelector)
    ? focusRoot
    : focusRoot?.querySelector?.(actionableSelector);
  focusTarget?.focus?.({ preventScroll: true });
}

function submitListSearch() {
  window.clearTimeout(listSearchTimer);
  page.value = 1;
  syncOrderListStateToUrl();
  loadRows();
}

function scheduleListSearch() {
  window.clearTimeout(listSearchTimer);
  listSearchTimer = window.setTimeout(submitListSearch, 300);
}

function clearListSearch() {
  if (!searchText.value) return;
  searchText.value = '';
  submitListSearch();
}

function clearListFilter(key) {
  if (!Object.hasOwn(listFilters, key)) return;
  listFilters[key] = '';
  submitListSearch();
}

function resetListFilters() {
  window.clearTimeout(listSearchTimer);
  workflowInProgressStage.value = '';
  searchText.value = '';
  Object.keys(listFilters).forEach((key) => {
    listFilters[key] = '';
  });
  page.value = 1;
  syncOrderListStateToUrl();
  loadRows();
}

function selectWorkflowInProgressStage(stageId) {
  const nextStage = workflowStageIds.has(stageId) ? stageId : '';
  if (nextStage === workflowInProgressStage.value) return;
  window.clearTimeout(listSearchTimer);
  workflowInProgressStage.value = nextStage;
  searchText.value = '';
  Object.keys(listFilters).forEach((key) => {
    listFilters[key] = '';
  });
  page.value = 1;
  syncOrderListStateToUrl();
  loadRows();
}

function syncOrderListStateToUrl() {
  if (props.drawerOnly) return;
  replaceWorkspaceUrlParams({
    'orders-q': searchText.value,
    'orders-page': page.value > 1 ? page.value : '',
    'orders-workflow-stage': workflowInProgressStage.value,
    'orders-contract-type': '',
    'orders-seller': '',
    ...Object.fromEntries(Object.entries(listFilterUrlKeys).map(([key, urlKey]) => [urlKey, listFilters[key]])),
  });
}

function syncOrderDetailStateToUrl() {
  if (props.drawerOnly) return;
  replaceWorkspaceUrlParams({
    'orders-open': drawerOpen.value && selected.value ? selected.value.id : '',
    'orders-detail-view': drawerOpen.value && selected.value && contractWorkspaceTab.value !== 'contract'
      ? contractWorkspaceTab.value
      : '',
  });
}

function restoreOrderDetailFromUrl() {
  if (props.drawerOnly) return;
  if (drawerOpen.value) return;
  const requestedId = readWorkspaceUrlParam('orders-open');
  if (!requestedId) return;
  const requestedView = readWorkspaceUrlParam('orders-detail-view');
  const row = rows.value.find(item => String(item.id) === requestedId) || { id: requestedId };
  openRow(row).then(opened => {
    if (opened && String(selected.value?.id) === requestedId && orderDetailViews.has(requestedView)) {
      editForm.value = null;
      originalForm.value = null;
      contractWorkspaceTab.value = requestedView;
      ensureOrderReviewEditing();
      syncOrderDetailStateToUrl();
    }
  });
}

function restoreOrderListStateFromUrl({ reload = false } = {}) {
  if (props.drawerOnly) return;
  const nextSearch = readWorkspaceUrlParam('orders-q');
  const nextPage = readWorkspaceUrlPage('orders-page');
  const requestedWorkflowStage = readWorkspaceUrlParam('orders-workflow-stage');
  const nextWorkflowStage = workflowStageIds.has(requestedWorkflowStage)
    ? requestedWorkflowStage
    : '';
  const nextFilters = Object.fromEntries(
    Object.entries(listFilterUrlKeys).map(([key, urlKey]) => [key, readWorkspaceUrlParam(urlKey)]),
  );
  const changed = nextWorkflowStage !== workflowInProgressStage.value
    || nextSearch !== searchText.value
    || nextPage !== page.value
    || Object.keys(listFilterUrlKeys).some(key => nextFilters[key] !== listFilters[key]);
  searchText.value = nextSearch;
  workflowInProgressStage.value = nextWorkflowStage;
  Object.assign(listFilters, nextFilters);
  page.value = nextPage;
  if (reload && changed) loadRows();
}

function changeOrderPage(nextPage) {
  page.value = Math.max(1, Math.min(totalPages.value, nextPage));
  syncOrderListStateToUrl();
  loadRows();
}

function pageNumbers(totalPageCount, currentPage) {
  if (totalPageCount <= 7) return Array.from({ length: totalPageCount }, (_, index) => index + 1);
  const values = [1];
  if (currentPage > 4) values.push('...');
  const start = Math.max(2, currentPage - 1);
  const end = Math.min(totalPageCount - 1, currentPage + 1);
  for (let value = start; value <= end; value += 1) values.push(value);
  if (currentPage < totalPageCount - 3) values.push('...');
  values.push(totalPageCount);
  return values;
}

function handleOrderListPopstate() {
  if (props.drawerOnly) return;
  if (listMounted) restoreOrderListStateFromUrl({ reload: true });
}

function selectFormCustomer(customer) {
  if (!editForm.value || !customer) return;
  editForm.value.customerId = customer.id || customer.customerId || '';
  editForm.value.customerName = customer.shortName || customer.name || '';
  editForm.value.customerFullName = customer.fullName || customer.name || '';
  editForm.value.customerBusinessInfo = {
    fullName: customer.fullName || customer.name || '',
    taxNumber: customer.taxNumber || '',
    bankName: customer.bankName || '',
    bankAccount: customer.bankAccount || '',
  };
  editForm.value.customerProvince = customer.province || '';
  editForm.value.customerCity = customer.city || '';
}

function csvCell(value) {
  return `"${String(value ?? '').replace(/"/g, '""')}"`;
}

function exportRows() {
  if (!rows.value.length || exportSaving.value) return;
  exportSaving.value = true;
  try {
    const lines = [
      ['序号', '项目名称', '签订单位', '业务员', '商务', '订单编号', '签订日期', '合同金额', '产品数量', '发货情况', '开票金额', '收款金额', '费用金额'],
      ...rows.value.map((row, index) => [
        (page.value - 1) * PAGE_SIZE + index + 1,
        row.name,
        row.buyerName,
        row.owner,
        row.businessUserName,
        row.orderNumber || row.contractNo,
        row.signingDate,
        row.contractAmount,
        row.productCount,
        shipmentSummary(row),
        financeSummary(row, 'invoice'),
        financeSummary(row, 'payment'),
        expenseSummary(row),
      ]),
    ];
    const blob = new Blob([`\ufeff${lines.map(line => line.map(csvCell).join(',')).join('\r\n')}`], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `合同清单_${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  } finally {
    exportSaving.value = false;
  }
}

function tableDragStart(event) {
  if (event.button !== 0 || event.target?.closest?.('button,input,select,textarea,a,[role="dialog"]')) return;
  const element = event.currentTarget;
  element.dataset.isDown = 'true';
  element.dataset.dragged = 'false';
  tableDragState = {
    element,
    startX: event.clientX,
    scrollLeft: element.scrollLeft,
    moved: false,
  };
}

function tableDragMove(event) {
  if (!tableDragState) return;
  const delta = event.clientX - tableDragState.startX;
  if (Math.abs(delta) > 4 && !tableDragState.moved) {
    tableDragState.moved = true;
    tableDragState.element.dataset.dragged = 'true';
    tableDragState.element.setPointerCapture?.(event.pointerId);
  }
  if (tableDragState.moved) {
    event.preventDefault();
    tableDragState.element.scrollLeft = tableDragState.scrollLeft - delta * 1.15;
  }
}

function tableDragEnd(event) {
  if (!tableDragState) return;
  const { element, moved } = tableDragState;
  element.dataset.isDown = 'false';
  if (moved) {
    suppressRowClickUntil = Date.now() + 300;
    window.setTimeout(() => {
      if (element.dataset) element.dataset.dragged = 'false';
    }, 300);
  }
  if (element.hasPointerCapture?.(event.pointerId)) element.releasePointerCapture(event.pointerId);
  tableDragState = null;
}

function rowClick(event, row) {
  const scroll = event.currentTarget.closest('.crm-contract-table-scroll');
  if (scroll?.dataset.dragged === 'true' || Date.now() < suppressRowClickUntil) return;
  openRow(row, event.currentTarget);
}

function rowKeydown(event, row) {
  if (!['Enter', ' '].includes(event.key)) return;
  event.preventDefault();
  openRow(row, event.currentTarget);
}

function hasPendingChanges() {
  return Boolean(
    executionBlocked.value
    || saving.value || deleting.value || stageAction.value || reviewVerifyOpen.value || deleteConfirmOpen.value
    || formChanged.value
    || contractFormRef.value?.hasPendingContractNumberChange?.()
    || orderBusinessLedgerRef.value?.hasPendingChanges?.(),
  );
}

defineExpose({ hasPendingChanges, openContract: openRow });

if (!props.drawerOnly) restoreOrderListStateFromUrl();

onMounted(() => {
  if (props.drawerOnly) return;
  listMounted = true;
  window.addEventListener('popstate', handleOrderListPopstate);
  const request = loadRows();
  request.finally(warmProductCatalog);
  return request;
});

onBeforeUnmount(() => {
  listMounted = false;
  ++drawerDetailRequest;
  workflowOverviewRequestSequence += 1;
  window.removeEventListener('popstate', handleOrderListPopstate);
  projectDetailRequest += 1;
  window.clearTimeout(projectSearchTimer);
  window.clearTimeout(listSearchTimer);
  window.clearTimeout(workflowOverviewRefreshTimer);
});
</script>

<template>
  <OrderWorkflowOverview
    v-if="!props.drawerOnly"
    :counts="workflowInProgressCounts"
    :model-value="workflowInProgressStage"
    :loaded="workflowOverviewLoaded"
    :loading="loading"
    :error="workflowOverviewError || loadError"
    @update:model-value="selectWorkflowInProgressStage"
  />
  <div
    v-if="!props.drawerOnly"
    class="order-list-panel flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm"
    data-ai-component="orders.list"
  >
    <div class="order-list-toolbar shrink-0">
      <div class="order-list-title">
        <h1>{{ activeWorkflowStageLabel ? `${activeWorkflowStageLabel}进行中订单` : '订单列表' }}</h1>
        <p>共 {{ total }} 个销售订单</p>
      </div>
      <div class="order-list-actions">
        <label class="order-list-quick-search">
          <span class="sr-only">搜索订单</span>
          <Search class="h-4 w-4" aria-hidden="true" />
          <input
            v-model.trim="searchText"
            data-ai-filter="global"
            type="search"
            aria-label="搜索项目、客户或订单编号"
            placeholder="搜索项目、客户、订单编号"
            autocomplete="off"
            spellcheck="false"
            @input="scheduleListSearch"
            @keyup.enter="submitListSearch"
          />
          <button v-if="searchText" type="button" aria-label="清除订单搜索" title="清除搜索" @click="clearListSearch"><X class="h-3.5 w-3.5" aria-hidden="true" /></button>
        </label>
        <button v-if="listFiltersActive" type="button" class="order-list-reset-button" data-ai-action="orders.filters.reset" @click="resetListFilters"><X class="h-4 w-4" aria-hidden="true" />重置</button>
        <button type="button" class="order-list-icon-button" title="刷新" aria-label="刷新订单列表" :disabled="loading" @click="loadRows"><RefreshCw class="h-4 w-4" :class="loading ? 'animate-spin' : ''" aria-hidden="true" /></button>
        <button type="button" class="order-list-button" :disabled="!rows.length || exportSaving" aria-label="导出当前订单列表" @click="exportRows"><Download class="h-4 w-4" aria-hidden="true" />导出</button>
        <button v-if="canApply" type="button" data-ai-action="orders.apply" class="order-list-primary-button" aria-label="订单申请" :disabled="suspended" @click="startCreate"><Plus class="h-4 w-4" aria-hidden="true" />订单申请</button>
      </div>
    </div>

    <div v-if="loadError" class="order-list-error" role="alert"><span>{{ loadError }}</span><button type="button" @click="loadRows">重新加载</button></div>

    <div
      class="crm-contract-table-scroll order-list-table-scroll min-h-0 flex-1"
      data-ai-component="orders.list.table-scroll"
      @pointerdown="tableDragStart"
      @pointermove="tableDragMove"
      @pointerup="tableDragEnd"
      @pointercancel="tableDragEnd"
      @pointerleave="tableDragEnd"
    >
      <table class="order-list-table" :aria-busy="loading || undefined">
        <caption class="sr-only">销售订单列表，可按各字段筛选，点击订单行打开详情</caption>
        <colgroup>
          <col class="order-list-col-index" />
          <col class="order-list-col-project" />
          <col class="order-list-col-buyer" />
          <col class="order-list-col-owner" />
          <col class="order-list-col-owner" />
          <col class="order-list-col-contract-no" />
          <col class="order-list-col-date" />
          <col class="order-list-col-money" />
          <col class="order-list-col-count" />
          <col class="order-list-col-shipment-progress" />
          <col class="order-list-col-finance-progress" />
          <col class="order-list-col-finance-progress" />
          <col class="order-list-col-expense-progress" />
        </colgroup>
        <thead>
          <tr class="order-list-column-headings">
            <th scope="col" class="order-list-sticky-index">序号</th>
            <th scope="col" class="order-list-sticky-project">项目名称</th>
            <th scope="col">签订单位</th>
            <th scope="col">业务员</th>
            <th scope="col">商务</th>
            <th scope="col">订单编号</th>
            <th scope="col">签订日期</th>
            <th scope="col">合同金额</th>
            <th scope="col">产品数量</th>
            <th scope="col">发货情况</th>
            <th scope="col">开票金额</th>
            <th scope="col">收款金额</th>
            <th scope="col">费用金额</th>
          </tr>
          <tr class="order-list-filter-head">
            <th class="order-list-sticky-index" aria-label="序号列无筛选"></th>
            <th class="order-list-sticky-project">
              <CrmTableSearchField v-model="listFilters.projectName" data-ai-filter="projectName" label="项目名称筛选" placeholder="搜索项目" @input="scheduleListSearch" @submit="submitListSearch" @clear="clearListFilter('projectName')" />
            </th>
            <th><CrmTableSearchField v-model="listFilters.buyerName" data-ai-filter="buyerName" label="签订单位筛选" placeholder="搜索签订单位" @input="scheduleListSearch" @submit="submitListSearch" @clear="clearListFilter('buyerName')" /></th>
            <th><CrmTableSearchField v-model="listFilters.owner" data-ai-filter="owner" label="业务员筛选" placeholder="搜索业务员" @input="scheduleListSearch" @submit="submitListSearch" @clear="clearListFilter('owner')" /></th>
            <th><CrmTableSearchField v-model="listFilters.businessUser" data-ai-filter="businessUser" label="商务筛选" placeholder="搜索商务" @input="scheduleListSearch" @submit="submitListSearch" @clear="clearListFilter('businessUser')" /></th>
            <th><CrmTableSearchField v-model="listFilters.contractNo" data-ai-filter="contractNo" label="订单编号筛选" placeholder="搜索编号" @input="scheduleListSearch" @submit="submitListSearch" @clear="clearListFilter('contractNo')" /></th>
            <th><CrmTableSearchField v-model="listFilters.signingDate" data-ai-filter="signingDate" label="签订日期筛选" placeholder="YYYY-MM-DD" input-mode="numeric" @input="scheduleListSearch" @submit="submitListSearch" @clear="clearListFilter('signingDate')" /></th>
            <th><CrmTableSearchField v-model="listFilters.contractAmount" data-ai-filter="contractAmount" label="合同金额筛选" placeholder="精确金额" input-mode="decimal" @input="scheduleListSearch" @submit="submitListSearch" @clear="clearListFilter('contractAmount')" /></th>
            <th><CrmTableSearchField v-model="listFilters.productCount" data-ai-filter="productCount" label="产品数量筛选" placeholder="精确数量" input-mode="numeric" @input="scheduleListSearch" @submit="submitListSearch" @clear="clearListFilter('productCount')" /></th>
            <th><TableFilterMenu v-model="listFilters.shipmentProgress" data-ai-filter="shipmentProgress" :options="progressFilterOptions" searchable portal :portal-min-width="160" placeholder="全部" search-placeholder="搜索发货情况" aria-label="发货情况筛选" commit-on-select @pointerdown.stop @click.stop @change="submitListSearch" /></th>
            <th><TableFilterMenu v-model="listFilters.invoiceProgress" data-ai-filter="invoiceProgress" :options="progressFilterOptions" searchable portal :portal-min-width="160" placeholder="全部" search-placeholder="搜索开票状态" aria-label="开票金额筛选" commit-on-select @pointerdown.stop @click.stop @change="submitListSearch" /></th>
            <th><TableFilterMenu v-model="listFilters.paymentProgress" data-ai-filter="paymentProgress" :options="progressFilterOptions" searchable portal :portal-min-width="160" placeholder="全部" search-placeholder="搜索收款状态" aria-label="收款金额筛选" commit-on-select @pointerdown.stop @click.stop @change="submitListSearch" /></th>
            <th><TableFilterMenu v-model="listFilters.expensePresence" data-ai-filter="expensePresence" :options="expensePresenceFilterOptions" searchable portal :portal-min-width="150" placeholder="全部" search-placeholder="搜索费用状态" aria-label="费用金额筛选" commit-on-select @pointerdown.stop @click.stop @change="submitListSearch" /></th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="loading && !rows.length"><td colspan="13" class="order-list-empty" role="status"><Loader2 class="h-5 w-5 animate-spin" aria-hidden="true" />正在加载订单列表...</td></tr>
          <tr v-else-if="!rows.length"><td colspan="13" class="order-list-empty">{{ activeWorkflowStageLabel ? `暂无${activeWorkflowStageLabel}进行中的订单` : (listFiltersActive ? '当前筛选条件下暂无订单' : '暂无订单') }}</td></tr>
          <template v-else>
            <tr
              v-for="(row, index) in rows"
              :key="row.id"
              class="order-list-row"
              tabindex="0"
              :aria-label="`打开订单 ${row.name || row.contractNo || ''} 详情`"
              data-ai-action="orders.open"
              @click="rowClick($event, row)"
              @keydown="rowKeydown($event, row)"
            >
              <td class="order-list-sticky-index order-list-index">{{ (page - 1) * PAGE_SIZE + index + 1 }}</td>
              <td class="order-list-sticky-project" :title="text(row.name)"><strong>{{ text(row.name) }}</strong></td>
              <td :title="text(row.buyerName)">{{ text(row.buyerName) }}</td>
              <td class="order-list-center">{{ text(row.owner) }}</td>
              <td class="order-list-center">{{ text(row.businessUserName) }}</td>
              <td class="order-list-mono" :title="text(row.orderNumber || row.contractNo)">{{ text(row.orderNumber || row.contractNo) }}</td>
              <td class="order-list-center order-list-numeric">{{ text(row.signingDate) }}</td>
              <td class="order-list-right order-list-numeric">{{ money(row.contractAmount) }}</td>
              <td class="order-list-center order-list-numeric">{{ row.productCount || 0 }}</td>
              <td class="order-list-progress-cell">
                <output class="order-list-progress" :class="progressTone(shipmentPercentage(row))" :aria-label="shipmentSummary(row)" data-ai-field="orders.list.shipping-progress">
                  <span class="order-list-progress__primary">已发 {{ quantityText(row.shippedProductQuantity) }} / 未发 {{ quantityText(remainingShipmentQuantity(row)) }}</span>
                  <span class="order-list-progress__secondary">
                    <progress :value="progressBarValue(shipmentPercentage(row))" max="100" aria-hidden="true"></progress>
                    <span>{{ percentageText(shipmentPercentage(row)) }}</span>
                  </span>
                </output>
              </td>
              <td class="order-list-progress-cell">
                <output class="order-list-progress" :class="progressTone(invoicePercentage(row))" :aria-label="`开票金额 ${financeSummary(row, 'invoice')}`" data-ai-field="orders.list.invoice-progress">
                  <span class="order-list-progress__primary">{{ money(nonNegativeNumber(row.invoiceCompletedAmount)) }} / {{ money(nonNegativeNumber(row.contractAmount)) }}</span>
                  <span class="order-list-progress__secondary">
                    <progress :value="progressBarValue(invoicePercentage(row))" max="100" aria-hidden="true"></progress>
                    <span>{{ percentageText(invoicePercentage(row)) }}</span>
                  </span>
                </output>
              </td>
              <td class="order-list-progress-cell">
                <output class="order-list-progress" :class="progressTone(paymentPercentage(row))" :aria-label="`收款金额 ${financeSummary(row, 'payment')}`" data-ai-field="orders.list.payment-progress">
                  <span class="order-list-progress__primary">{{ money(nonNegativeNumber(row.paymentCompletedAmount)) }} / {{ money(nonNegativeNumber(row.contractAmount)) }}</span>
                  <span class="order-list-progress__secondary">
                    <progress :value="progressBarValue(paymentPercentage(row))" max="100" aria-hidden="true"></progress>
                    <span>{{ percentageText(paymentPercentage(row)) }}</span>
                  </span>
                </output>
              </td>
              <td class="order-list-progress-cell">
                <output class="order-list-progress order-list-progress--expense" :class="progressTone(expensePercentage(row))" :aria-label="`费用金额 ${expenseSummary(row)}`" data-ai-field="orders.list.expense-progress">
                  <span class="order-list-progress__primary">{{ money(nonNegativeNumber(row.expenseCompletedAmount)) }}</span>
                  <span class="order-list-progress__expense-ratio">占合同额 {{ percentageText(expensePercentage(row)) }}</span>
                </output>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>

    <div class="order-list-pagination shrink-0" data-ai-component="orders.list.pagination">
      <span>共 <b>{{ total }}</b> 个订单 · 每页 {{ PAGE_SIZE }} 个</span>
      <nav aria-label="订单列表分页">
        <button type="button" class="page-word" aria-label="上一页" :disabled="page <= 1 || loading" @click="changeOrderPage(page - 1)">上一页</button>
        <template v-for="(value, index) in pageNumbers(totalPages, page)" :key="`${value}-${index}`">
          <i v-if="value === '...'" aria-hidden="true">...</i>
          <button v-else type="button" class="page-number" :class="{ active: value === page }" :aria-current="value === page ? 'page' : undefined" :aria-label="`第 ${value} 页`" :disabled="loading" @click="changeOrderPage(value)">{{ value }}</button>
        </template>
        <button type="button" class="page-word" aria-label="下一页" :disabled="page >= totalPages || loading" @click="changeOrderPage(page + 1)">下一页</button>
      </nav>
    </div>
  </div>

  <Teleport to="body">
    <div v-if="drawerOpen" class="fixed inset-0 z-[320] flex justify-end">
      <div class="absolute inset-0 bg-slate-950/35" aria-hidden="true" v-backdrop-dismiss="closeDrawer" />
      <aside ref="contractDrawerRef" class="sales-order-detail-drawer crm-drawer-slide-in relative flex h-full w-full max-w-[1180px] flex-col overflow-hidden overscroll-contain border-l border-slate-200 bg-[#f8fafc] shadow-2xl outline-none" role="dialog" aria-modal="true" aria-labelledby="order-drawer-title" :inert="Boolean(stageAction) || archiveConfirmOpen || reviewVerifyOpen || deleteConfirmOpen || buyerCreateOpen || partyInfoOpen || undefined" tabindex="-1" @keydown="handleContractDrawerKeydown">
        <div class="z-10 flex shrink-0 items-start justify-between gap-4 border-b border-gray-100 bg-white px-6 py-3 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
          <div class="flex min-w-0 items-center gap-3">
            <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-blue-100/50 bg-blue-50 shadow-sm"><Target class="h-5 w-5 text-blue-600" /></div>
            <div class="min-w-0">
              <h2 id="order-drawer-title" class="line-clamp-1 text-[16px] font-bold leading-tight text-gray-900" :title="drawerProjectName">{{ drawerProjectName }}</h2>
              <p class="mt-1 text-xs font-medium text-slate-500">{{ drawerContractSubtitle }}</p>
            </div>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            <OrderDetailActions v-if="drawerContentReady && selected && canDeleteOrder" :disabled="drawerLoading || saving || deleting || suspended || executionBlocked || hasPendingChanges()" @delete="requestDeleteOrder" />
            <button type="button" data-dialog-close class="rounded-full p-2 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700 disabled:cursor-not-allowed disabled:opacity-40" aria-label="关闭订单详情" title="关闭" :disabled="saving || deleting || archiveSaving || executionBlocked" @click="closeDrawer"><X class="h-5 w-5" /></button>
          </div>
        </div>
        <div v-if="drawerContentReady && !drawerLoading && selected && !isCreating" class="shrink-0 border-b border-gray-200 bg-white px-6 py-2">
          <CrmContractWorkflowBar
            :model-value="contractWorkspaceTab"
            :stage-states="stageStates"
            :editing="workflowEditing || saving"
            :shipment-total-quantity="shipmentTotalQuantity"
            :shipment-shipped-quantity="shipmentShippedQuantity"
            :contract-amount="contractAmount"
            :invoice-amount="invoiceCompletedAmount"
            :payment-amount="paymentCompletedAmount"
            :expense-amount="expenseCompletedAmount"
            :archive-busy="archiveSaving"
            @update:model-value="selectContractWorkspaceTab"
          />
        </div>
        <div v-if="drawerError" class="z-10 mx-6 mt-4 shrink-0 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600 shadow-sm" role="alert" aria-live="assertive" data-ai-status="sales-order.validation-summary">{{ drawerError }}</div>
        <div v-if="drawerLoading" class="flex flex-1 items-center justify-center text-sm text-slate-500"><Loader2 class="mr-2 h-4 w-4 animate-spin" />加载合同详情...</div>
        <div
          v-else-if="drawerContentReady"
          ref="contractDrawerBodyRef"
          data-ai-component="sales-order-detail-stage-body"
          class="min-w-0 flex-1 overflow-y-auto overscroll-contain"
          :class="detailWorkspaceHasTopTabs ? 'px-6 pb-6' : 'p-6'"
        >
          <OrderBasicsPanel external-actions v-if="['application', 'contract'].includes(contractWorkspaceTab) && selected?.contractRegisterMode && !isEditing" :order="{ ...selected, canEnterOrder: !isApplicationStage && !contractLocked && canEditEntry }" @blocked="executionBlocked = $event" @changed="refreshExecutionOrder" />
          <template v-else-if="['application', 'contract', 'agreements'].includes(contractWorkspaceTab)">
          <div v-if="isApplicationStage && isEditing && (applicationApiLoading || applicationApiError)" class="rounded-md border border-slate-200 bg-white p-3 text-sm text-slate-600" :role="applicationApiError ? 'alert' : 'status'">
            {{ applicationApiLoading ? '正在读取申请保存权限…' : applicationApiError }}
            <button v-if="applicationApiError" type="button" class="ml-2 text-blue-600 underline" @click="loadApplicationCapability">重试</button>
          </div>
          <form v-if="isEditing" class="space-y-4" novalidate @submit.prevent="saveContract">
            <CrmContractReviewForm
              v-if="editForm"
              :key="`edit-${selected?.id || 'new'}-${editForm?.opportunityId || 'unbound'}`"
              ref="contractFormRef"
              @party-info-open-change="partyInfoOpen = $event"
              :record="editForm"
              :editing="true"
              :creating="isCreating"
              :operation-busy="saving || suspended || projectDetailLoading"
              :standalone-contract="true"
              :show-contract-stage="false"
              :workspace-section="contractWorkspaceTab === 'agreements' ? 'contract' : 'order'"
              :optional-fields="isApplicationStage"
              external-actions
              :field-errors="contractFieldErrors"
              @update-field="updateFormField"
              @select-customer="selectFormCustomer"
              @buyer-create-open-change="buyerCreateOpen = $event"
            >
              <template #opportunity-binding>
                <div class="grid border-b border-gray-50 py-2 md:col-span-2 md:grid-cols-12 md:items-end md:gap-x-5 md:gap-y-3">
                  <div data-field="bindOpportunity" class="min-w-0 md:col-span-2">
                    <p class="mb-1.5 text-xs" :class="contractFieldErrors.has('bindOpportunity') ? 'text-red-500' : 'text-slate-500'">是否绑定商机 <span v-if="!isApplicationStage" class="text-red-500" aria-hidden="true">*</span></p>
                    <div class="flex min-h-9 flex-wrap items-center gap-1.5" role="radiogroup" aria-label="是否绑定商机" :aria-required="!isApplicationStage || undefined" :aria-invalid="contractFieldErrors.has('bindOpportunity') || undefined">
                      <label v-for="value in [true, false]" :key="String(value)" class="relative inline-flex">
                        <input
                          class="peer absolute inset-0 m-0 h-full w-full cursor-pointer appearance-none opacity-0 disabled:cursor-not-allowed"
                          type="radio"
                          name="order-bind-opportunity"
                          :value="String(value)"
                          :checked="editForm.bindOpportunity === value"
                          :disabled="saving || suspended"
                          :aria-invalid="contractFieldErrors.has('bindOpportunity') || undefined"
                          :required="!isApplicationStage"
                          @change="setOpportunityBinding(value)"
                        />
                        <span class="opportunity-binding-bubble pointer-events-none inline-flex items-center justify-center gap-1.5 border bg-white text-xs font-semibold leading-[18px] text-slate-600 transition-colors peer-checked:border-blue-600 peer-checked:bg-blue-50 peer-checked:text-blue-700 peer-focus-visible:ring-2 peer-focus-visible:ring-blue-500 peer-focus-visible:ring-offset-2 peer-disabled:opacity-50" :class="contractFieldErrors.has('bindOpportunity') ? 'border-red-400 bg-red-50 ring-2 ring-red-100' : 'border-slate-200 peer-hover:border-blue-600 peer-hover:bg-slate-50'">
                          <span aria-hidden="true" class="inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-sm border" :class="editForm.bindOpportunity === value ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 bg-white'">
                            <Check class="h-3 w-3" :class="editForm.bindOpportunity === value ? 'opacity-100' : 'opacity-0'" :stroke-width="3" />
                          </span>
                          {{ value ? '是' : '否' }}
                        </span>
                      </label>
                    </div>
                  </div>
                  <div v-if="opportunityBindingEnabled" data-field="opportunityId" class="mt-3 min-w-0 md:col-span-10 md:mt-0">
                    <p class="mb-1.5 text-xs" :class="contractFieldErrors.has('opportunityId') ? 'text-red-500' : 'text-slate-500'">绑定商机 <span v-if="!isApplicationStage" class="text-red-500">*</span></p>
                    <PlatformSearchSelect
                      class="contract-project-select"
                      size="control"
                      :model-value="editForm.opportunityId"
                      :options="projectSelectOptions"
                      :loading="projectLoading"
                      :disabled="saving || suspended"
                      :required="!isApplicationStage"
                      :invalid="contractFieldErrors.has('opportunityId')"
                      placeholder="请选择绑定商机"
                      search-placeholder="输入商机名称或客户名称"
                      empty-text="没有匹配商机"
                      loading-text="正在搜索..."
                      aria-label="绑定商机"
                      @change="handleProjectSelection"
                      @input="handleProjectSearchInput"
                    >
                      <template #option="{ option }">
                        <BriefcaseBusiness class="mt-0.5 h-3.5 w-3.5 shrink-0 text-blue-500" aria-hidden="true" />
                        <span class="flex min-w-0 flex-1 flex-col gap-0.5" data-order-opportunity-option>
                          <span class="truncate text-sm font-semibold leading-5" :title="option.label">{{ option.label }}</span>
                          <span class="truncate text-[11px] font-normal leading-4 text-slate-500" :title="option.description">{{ option.description }}</span>
                        </span>
                      </template>
                    </PlatformSearchSelect>
                  </div>
                  <label data-field="name" class="mt-3 block md:col-span-12 md:mt-0">
                    <span class="mb-1.5 block text-xs" :class="contractFieldErrors.has('name') ? 'text-red-500' : 'text-slate-500'">项目名称 <span v-if="!isApplicationStage" class="text-red-500">*</span></span>
                    <input v-model="editForm.name" class="h-9 w-full rounded-md border bg-white px-2.5 text-sm text-gray-800 outline-none transition-colors focus:ring-2" :class="contractFieldErrors.has('name') ? 'border-red-400 ring-2 ring-red-100 focus:border-red-400 focus:ring-red-100' : 'border-gray-200 focus:border-blue-400 focus:ring-blue-100'" :aria-invalid="contractFieldErrors.has('name') || undefined" aria-label="项目名称" placeholder="请输入项目名称" @input="clearResolvedContractFieldErrors" />
                  </label>
                </div>
              </template>
            </CrmContractReviewForm>
            <div v-if="projectDetailLoading" class="flex min-h-40 items-center justify-center rounded-md border border-slate-200 bg-white text-sm text-slate-500"><Loader2 class="mr-2 h-4 w-4 animate-spin text-blue-600" />正在加载商机合同信息...</div>
          </form>
          <template v-else-if="selected">
            <CrmContractReviewForm
              v-if="viewRecord"
              :key="`view-${selected.id}`"
              ref="contractFormRef"
              @party-info-open-change="partyInfoOpen = $event"
              :record="viewRecord"
              :editing="false"
              :standalone-contract="true"
              :show-contract-stage="false"
              :workspace-section="contractWorkspaceTab === 'agreements' ? 'contract' : 'order'"
              :optional-fields="isApplicationStage"
              external-actions
              :attachment-editable="canEditLockedAttachments"
              :attachment-saving="attachmentSaving"
              :contract-number-editable="canEditLockedContractNumber"
              :contract-number-saving="contractNumberSaving"
              :operation-busy="saving"
              :field-errors="{}"
              @update-contract-attachments="saveLockedContractAttachments"
              @update-contract-number="saveLockedContractNumber"
            >
              <template #opportunity-binding>
                <div class="grid border-b border-gray-50 py-2 md:col-span-2 md:grid-cols-12 md:items-end md:gap-x-5 md:gap-y-3">
                  <div class="md:col-span-2">
                    <p class="mb-1.5 text-xs text-slate-500">是否绑定商机</p>
                    <strong class="flex h-9 items-center text-sm text-gray-800">{{ viewRecord.bindOpportunity === true ? '是' : viewRecord.bindOpportunity === false ? '否' : '-' }}</strong>
                  </div>
                  <div v-if="selected.opportunityId" class="mt-3 min-w-0 md:col-span-10 md:mt-0">
                    <p class="mb-1.5 text-xs text-slate-500">绑定商机</p>
                    <div class="flex min-h-9 items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-3 py-1.5">
                      <BriefcaseBusiness class="h-4 w-4 shrink-0 text-blue-600" />
                      <div class="min-w-0 flex-1"><div class="truncate text-sm font-semibold text-slate-800" :title="selected.opportunityName || selected.opportunity?.name || '-'">{{ selected.opportunityName || selected.opportunity?.name || '-' }}</div><div v-if="selected.customerName" class="mt-0.5 truncate text-xs text-slate-500">{{ selected.customerName }}</div></div>
                    </div>
                  </div>
                  <div class="mt-3 min-w-0 md:col-span-12 md:mt-0">
                    <p class="mb-1.5 text-xs text-slate-500">项目名称</p>
                    <div class="flex min-h-9 items-center rounded-md border border-slate-200 bg-slate-50 px-3 text-sm font-semibold text-slate-800" :title="selected.name || '-'">
                      <span class="truncate">{{ selected.name || '-' }}</span>
                    </div>
                  </div>
                </div>
              </template>
            </CrmContractReviewForm>
          </template>
          <OrderExecutionPanel v-if="contractWorkspaceTab === 'agreements' && selected && !formChanged" class="mt-4" :order="selected" view="contracts" :suspended="suspended" @blocked="executionBlocked = $event" @changed="refreshExecutionOrder" />
          </template>
          <template v-else-if="contractWorkspaceTab === 'split' && selected">
          <section v-if="selected.splitProcurementReturn?.needsConfirmation" aria-labelledby="split-procurement-return-title"
            class="mb-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-slate-800">
            <h3 id="split-procurement-return-title" class="font-semibold">采购退回，待重新确认拆单</h3>
            <p class="mt-1 whitespace-pre-wrap break-words">{{ selected.splitProcurementReturn.reason }}</p>
            <ul v-if="selected.splitProcurementReturn.issues.length" class="mt-1 list-disc pl-5">
              <li v-for="(issue, index) in selected.splitProcurementReturn.issues" :key="index">
                {{ issue.itemName || '整单' }}：{{ issue.message }}
              </li>
            </ul>
          </section>
          <CrmContractSplitProducts
            :model-value="splitProductDraft"
            :contract-products="lockedContractProducts"
            :amount-uppercase="lockedContractAmountUppercase"
            :editing="canManageSplit && !saving"
            :locked="splitLocked"
            @update:model-value="updateSplitProductDraft"
            @request-delete="requestSplitProductDelete"
          />
          </template>
          <OrderExecutionPanel
            v-else-if="contractWorkspaceTab === 'production' && selected"
            ref="orderExecutionPanelRef" external-actions :suspended="suspended || saving"
            :key="`${selected.id}-${contractWorkspaceTab}`" :order="selected"
            :view="contractWorkspaceTab === 'agreements' ? 'contracts' : 'production'"
            @blocked="executionBlocked = $event" @changed="refreshExecutionOrder"
          />
          <section v-else-if="['design', 'procurement', 'archive'].includes(contractWorkspaceTab) && selected" class="rounded-md border border-slate-200 bg-white p-4">
            <h3 class="text-sm font-semibold text-slate-800">{{ stageLabels[contractWorkspaceTab] }}</h3>
            <p class="mt-2 text-sm text-slate-500">{{ contractWorkspaceTab === 'archive' ? (contractArchived ? '订单已归档。' : '订单尚未归档。') : stageConfirmation?.disposition === 'not_required' ? '无需办理' : stageConfirmation?.disposition === 'handled' ? '已登记办理' : '暂无该阶段的业务记录。' }}</p>
            <div v-if="stageConfirmation?.canRecord" class="mt-3 max-w-xs">
              <PlatformSearchSelect v-model="stageDispositionDraft" :options="[{ value: 'handled', label: '已办理' }, { value: 'not_required', label: '无需办理' }]" aria-label="办理情况" placeholder="请选择办理情况" :disabled="stageControlsBusy" />
            </div>
            <OrderDesignBridge v-if="contractWorkspaceTab === 'design'" :key="selected.id" :order="selected" :suspended="suspended || saving" @blocked="executionBlocked=$event" />
            <OrderProcurementBridge v-if="contractWorkspaceTab === 'procurement'" ref="procurementBridgeRef" :key="selected.id" :order="selected" :focus-date-line="procurementDateTarget" :suspended="suspended || saving" @date-focused="procurementDateTarget = ''" @blocked="executionBlocked=$event" @changed="refreshExecutionOrder" />
          </section>
          <OrderBusinessLedger
            v-else-if="['shipping', 'invoice', 'payment', 'expense'].includes(contractWorkspaceTab) && selected"
            ref="orderBusinessLedgerRef"
            :key="`${selected.id}-${contractWorkspaceTab}`"
            :contract="selected"
            :crm-permission="crmPermission"
            :kind="contractWorkspaceTab"
            @finance-request="emit('finance-request', $event)"
            @finance-progress="updateFinanceProgress"
            @shipment-progress="updateShipmentProgress"
          />
        </div>
        <div v-else class="flex flex-1 items-center justify-center">
          <button type="button" class="secondary-button inline-flex items-center gap-2" @click="retryOrderDetail"><RefreshCw class="h-4 w-4" aria-hidden="true" />重新加载订单详情</button>
        </div>
        <div v-if="drawerContentReady && !drawerLoading && (selected || isEditing)" data-sales-order-detail-footer class="z-10 flex min-h-[61px] shrink-0 flex-wrap items-center justify-center gap-2 border-t border-gray-100 bg-white px-6 py-3 shadow-[0_-4px_20px_-8px_rgba(0,0,0,0.05)]">
          <button type="button" data-stage-save :data-ai-action="contractWorkspaceTab === 'contract' ? 'sales-order.review.save' : 'sales-order.stage.save'" class="secondary-button order-stage-action" :disabled="stageSaveDisabled" :title="stageSaveHint || undefined" @click="saveCurrentStage"><Loader2 v-if="saving || orderExecutionPanelRef?.saving" class="h-4 w-4 animate-spin" aria-hidden="true" /><Save v-else class="h-4 w-4" aria-hidden="true" />{{ saving || orderExecutionPanelRef?.saving ? '保存中...' : '保存' }}</button>
          <button :key="`complete-${contractWorkspaceTab}`" type="button" data-stage-complete :data-ai-action="stageCompleteLocator" :data-split-lock-trigger="stageCompleteAction === 'split' ? '' : undefined" :data-split-lock-focus-target="stageCompleteAction === 'split' ? '' : undefined" class="primary-button order-stage-action" :disabled="stageCompleteDisabled" :title="stageCompleteHint || undefined" :aria-describedby="stageCompleteHint ? 'order-stage-completion-hint' : undefined" @click="completeCurrentStage"><Check class="h-4 w-4" aria-hidden="true" />完成确认</button>
          <span v-if="stageCompleteHint" id="order-stage-completion-hint" class="sr-only">{{ stageCompleteHint }}</span>
          <template v-if="canRestartCurrentStage && (!isEditing || !formChanged)">
            <button type="button" class="warning-button order-stage-action" data-ai-action="sales-order.stage.restart.open" :disabled="stageActionDisabled" :title="independentStagesReady ? undefined : stageUnavailable" @click="requestStageAction('restart_stage')"><RotateCcw class="h-4 w-4" aria-hidden="true" />重启</button>
            <span v-if="!independentStagesReady" class="text-xs text-slate-500">{{ stageUnavailable }}</span>
          </template>
        </div>

      </aside>
    </div>
  </Teleport>

  <ModalDialog v-if="stageAction" :title="stageAction === 'restart_stage' ? '重启阶段' : '完成确认'" role="alertdialog" fallback-focus-selector="[data-sales-order-detail-footer] button" :busy="saving" @close="closeStageAction">
    <template v-if="stageAction === 'restart_stage'">
      <p class="text-sm leading-6 text-slate-600">您正在重启阶段【{{ stageLabels[contractWorkspaceTab] }}】，本阶段已有数据会保留。</p>
    </template>
    <p v-else class="text-sm leading-6 text-slate-600">您正在确认阶段【{{ stageLabels[contractWorkspaceTab] }}】，请核对本阶段资料与业务记录。<template v-if="contractWorkspaceTab === 'split'">采购明细须填写明确的要求交期，确认后自动下发采购。</template></p>
    <SplitProcurementDateCheck v-if="stageAction === 'confirm_stage' && contractWorkspaceTab === 'split'" ref="splitDateCheckRef" :order-id="selected.id" :busy="saving" @edit-dates="openSplitProcurementDates" />
    <p v-if="stageActionError" role="alert" class="mt-3 text-sm text-red-600">{{ stageActionError }}<button type="button" class="ml-2 underline" :disabled="saving" @click="closeStageAction(); refreshExecutionOrder()">重新读取订单</button></p>
    <template #footer>
      <div class="flex w-full items-center justify-center gap-2">
        <button type="button" autofocus class="secondary-button" :disabled="saving" @click="closeStageAction">取消</button>
        <button type="button" :class="stageAction === 'restart_stage' ? 'warning-button' : 'primary-button'" data-ai-action="sales-order.stage.action.confirm" :disabled="saving || (stageAction === 'confirm_stage' && contractWorkspaceTab === 'split' && !splitDateCheckRef?.ready)" @click="confirmStageAction()">{{ saving ? '处理中…' : stageAction === 'restart_stage' ? '确认重启' : '完成确认' }}</button>
      </div>
    </template>
  </ModalDialog>
  <ModalDialog v-if="reviewVerifyOpen" title="完成确认" role="alertdialog" fallback-focus-selector="[data-workflow-stage='split'] [role='tab']" :busy="saving" @close="closeReviewVerify">
    <p class="text-sm leading-6 text-slate-600">您正在确认阶段【订单确认】。确认后保存当前资料并进入拆单，订单确认资料将不可编辑，合同录入可单独办理。</p>
    <p class="mt-3 rounded-md bg-slate-50 px-3 py-2 text-sm text-slate-700">{{ drawerProjectName }}</p>
    <p v-if="reviewVerifyError" role="alert" class="mt-3 text-sm text-red-600">{{ reviewVerifyError }}</p>
    <template #footer>
      <button type="button" autofocus class="secondary-button" :disabled="saving" @click="closeReviewVerify">取消</button>
      <button type="button" class="primary-button" data-ai-action="sales-order.review.verify.confirm" :disabled="saving" @click="verifyOrderReview">{{ saving ? '处理中…' : '完成确认' }}</button>
    </template>
  </ModalDialog>
  <ModalDialog v-if="deleteConfirmOpen" title="确认删除订单" role="alertdialog" :busy="deleting" @close="closeDeleteConfirm">
    <p class="text-sm leading-6 text-slate-600">确定删除这条订单吗？删除后将从订单列表移除。</p>
    <p class="mt-3 rounded-md bg-slate-50 px-3 py-2 text-sm text-slate-700">{{ drawerProjectName }}</p>
    <p v-if="deleteError" role="alert" class="mt-3 text-sm text-red-600">{{ deleteError }}</p>
    <template #footer>
      <button type="button" autofocus class="secondary-button" :disabled="deleting" @click="closeDeleteConfirm">取消</button>
      <button type="button" class="danger-button" :disabled="deleting" @click="confirmDelete">{{ deleting ? '删除中…' : '确认删除' }}</button>
    </template>
  </ModalDialog>

  <Teleport to="body">
    <div
      v-if="archiveConfirmOpen"
      data-crm-overlay-root
      class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/45 p-4"
      v-backdrop-dismiss="closeArchiveConfirm"
    >
      <section
        ref="archiveDialogRef"
        data-crm-overlay-content
        class="w-[400px] max-w-[calc(100vw-32px)] rounded-md border border-slate-200 bg-white shadow-xl outline-none"
        role="alertdialog"
        aria-modal="true"
        :aria-busy="archiveSaving || undefined"
        aria-labelledby="order-archive-confirm-title"
        aria-describedby="order-archive-confirm-description order-archive-confirm-name"
        tabindex="-1"
        @keydown.stop="handleArchiveKeydown"
      >
        <div class="border-b border-slate-100 px-4 py-4">
          <div class="flex items-start gap-3">
            <span
              class="flex h-9 w-9 shrink-0 items-center justify-center rounded-full"
              :class="archiveConfirmAction === 'unarchive' ? 'bg-amber-50 text-amber-600' : 'bg-blue-50 text-blue-600'"
              aria-hidden="true"
            ><RotateCcw v-if="archiveConfirmAction === 'unarchive'" class="h-5 w-5" /><Archive v-else class="h-5 w-5" /></span>
            <div class="min-w-0 flex-1">
              <h2 id="order-archive-confirm-title" class="text-base font-semibold text-slate-900">{{ archiveConfirmAction === 'unarchive' ? '确认取消归档' : '完成确认' }}</h2>
              <p id="order-archive-confirm-description" class="mt-1 text-sm leading-6 text-slate-500">{{ archiveConfirmAction === 'unarchive' ? '取消后，订单恢复为未归档状态。' : '您正在确认阶段【归档】。确认后订单将标记为已归档。' }}</p>
              <p id="order-archive-confirm-name" class="mt-3 truncate rounded-md border border-slate-100 bg-slate-50 px-3 py-2 text-xs text-slate-600" :title="drawerProjectName">{{ drawerProjectName }}</p>
              <p v-if="archiveError" class="mt-2 text-sm font-medium text-red-600" role="alert">{{ archiveError }}</p>
            </div>
          </div>
        </div>
        <div class="flex justify-end gap-2 px-4 py-3">
          <button
            type="button"
            data-archive-confirm-initial
            class="inline-flex h-8 items-center rounded-md border border-slate-300 bg-white px-3 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
            :disabled="archiveSaving"
            @click="closeArchiveConfirm"
          >取消</button>
          <button
            type="button"
            class="inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:bg-slate-300"
            :class="archiveConfirmAction === 'unarchive' ? 'bg-amber-600 hover:bg-amber-700' : 'bg-blue-600 hover:bg-blue-700'"
            :aria-label="archiveConfirmAction === 'unarchive' ? '确认取消归档' : '完成确认'"
            :data-ai-action="archiveConfirmAction === 'unarchive' ? 'sales-order.unarchive.confirm' : 'sales-order.archive.confirm'"
            :disabled="archiveSaving"
            @click="confirmArchiveToggle"
          ><Loader2 v-if="archiveSaving" class="h-3.5 w-3.5 animate-spin" /><RotateCcw v-else-if="archiveConfirmAction === 'unarchive'" class="h-3.5 w-3.5" /><Archive v-else class="h-3.5 w-3.5" />{{ archiveSaving ? (archiveConfirmAction === 'unarchive' ? '取消中...' : '归档中...') : (archiveConfirmAction === 'unarchive' ? '确认取消归档' : '完成确认') }}</button>
        </div>
      </section>
    </div>
  </Teleport>

  <Teleport to="body">
    <div
      v-if="splitDeleteConfirmOpen"
      data-crm-overlay-root
      class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/45 p-4"
      v-backdrop-dismiss="closeSplitProductDelete"
    >
      <section
        ref="splitDeleteDialogRef"
        data-crm-overlay-content
        class="w-[380px] max-w-[calc(100vw-32px)] rounded-md border border-slate-200 bg-white shadow-xl outline-none"
        role="alertdialog"
        aria-modal="true"
        :aria-busy="splitDeleteBusy || undefined"
        aria-labelledby="split-product-delete-title"
        aria-describedby="split-product-delete-description split-product-delete-name"
        tabindex="-1"
        @keydown.stop="handleSplitDeleteKeydown"
      >
        <div class="border-b border-slate-100 px-4 py-4">
          <div class="flex items-start gap-3">
            <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-red-50 text-red-600" aria-hidden="true"><Trash2 class="h-5 w-5" /></span>
            <div class="min-w-0 flex-1">
              <h2 id="split-product-delete-title" class="text-base font-semibold text-slate-900">确认删除拆单产品</h2>
              <p id="split-product-delete-description" class="mt-1 text-sm leading-6 text-slate-500">确认后从当前拆单草稿中移除，点击底部“保存”后生效。</p>
              <p id="split-product-delete-name" class="mt-3 truncate rounded-md border border-slate-100 bg-slate-50 px-3 py-2 text-xs text-slate-600" :title="splitDeleteTarget?.productName">{{ splitDeleteTarget?.productName }}</p>
              <p v-if="splitDeleteError" class="mt-2 text-sm font-medium text-red-600" role="alert">{{ splitDeleteError }}</p>
            </div>
          </div>
        </div>
        <div class="flex justify-end gap-2 px-4 py-3">
          <button
            type="button"
            data-split-delete-confirm-initial
            class="inline-flex h-8 items-center rounded-md border border-slate-300 bg-white px-3 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
            :disabled="splitDeleteBusy"
            @click="closeSplitProductDelete"
          >取消</button>
          <button
            type="button"
            data-ai-action="sales-order.split-product.delete.confirm"
            class="inline-flex h-8 items-center gap-1.5 rounded-md bg-red-600 px-3 text-sm font-semibold text-white hover:bg-red-700 disabled:cursor-not-allowed disabled:bg-slate-300"
            :disabled="splitDeleteBusy"
            @click="confirmSplitProductDelete"
          ><Loader2 v-if="splitDeleteBusy" class="h-3.5 w-3.5 animate-spin" /><Trash2 v-else class="h-3.5 w-3.5" />{{ splitDeleteBusy ? '删除中...' : '确认删除' }}</button>
        </div>
      </section>
    </div>
  </Teleport>

  <Teleport to="body">
    <div
      v-if="splitLockConfirmOpen"
      data-crm-overlay-root
      class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/45 p-4"
      v-backdrop-dismiss="closeSplitLockConfirm"
    >
      <section
        ref="splitLockDialogRef"
        data-crm-overlay-content
        class="w-[380px] max-w-[calc(100vw-32px)] rounded-md border border-slate-200 bg-white shadow-xl outline-none"
        role="alertdialog"
        aria-modal="true"
        :aria-busy="splitLockBusy || undefined"
        aria-labelledby="split-lock-confirm-title"
        aria-describedby="split-lock-confirm-description"
        tabindex="-1"
        @keydown.stop="handleSplitLockKeydown"
      >
        <div class="border-b border-slate-100 px-4 py-4">
          <div class="flex items-start gap-3">
            <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-blue-50 text-blue-600" aria-hidden="true"><Check class="h-5 w-5" /></span>
            <div class="min-w-0">
              <h2 id="split-lock-confirm-title" class="text-base font-semibold text-slate-900">{{ splitLockConfirmAction === 'unlock' ? '确认解除拆单锁定' : '完成确认' }}</h2>
              <p id="split-lock-confirm-description" class="mt-1 text-sm leading-6 text-slate-500">{{ splitLockConfirmAction === 'unlock' ? '解锁后可以继续调整拆单产品、实际数量和备注。' : '您正在确认阶段【拆单】。采购明细须填写明确的要求交期，确认后自动下发采购。拆单产品、实际数量和备注将不可修改。' }}</p>
              <SplitProcurementDateCheck v-if="splitLockConfirmAction === 'lock'" ref="splitDateCheckRef" :order-id="selected.id" :busy="saving" @edit-dates="openSplitProcurementDates" />
              <p v-if="splitLockError" class="mt-2 text-sm font-medium text-red-600" role="alert">{{ splitLockError }}</p>
            </div>
          </div>
        </div>
        <div class="flex justify-end gap-2 px-4 py-3">
          <button
            type="button"
            data-split-lock-confirm-initial
            class="inline-flex h-8 items-center rounded-md border border-slate-300 bg-white px-3 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
            :disabled="splitLockBusy"
            @click="closeSplitLockConfirm"
          >取消</button>
          <button
            type="button"
            class="primary-button inline-flex items-center gap-1.5"
            :data-ai-action="splitLockConfirmAction === 'unlock' ? 'sales-order.split.unlock.confirm' : 'sales-order.split.lock.confirm'"
            :disabled="splitLockBusy || (splitLockConfirmAction === 'lock' && !splitDateCheckRef?.ready)"
            @click="confirmSplitLock"
          ><Loader2 v-if="splitLockBusy" class="h-3.5 w-3.5 animate-spin" /><Check v-else class="h-4 w-4" aria-hidden="true" />{{ splitLockBusy ? (splitLockConfirmAction === 'unlock' ? '解锁中...' : '确认中...') : (splitLockConfirmAction === 'unlock' ? '确认解除' : '完成确认') }}</button>
        </div>
      </section>
    </div>
  </Teleport>

  <Teleport to="body">
    <div v-if="discardConfirmOpen" data-crm-overlay-root class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/55 p-4" role="dialog" aria-modal="true" aria-labelledby="discard-contract-management-title">
      <section data-crm-overlay-content class="w-[min(420px,calc(100vw-32px))] rounded-lg border border-slate-200 bg-white p-5 shadow-2xl">
        <div class="flex items-start gap-3">
          <div class="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-amber-50 text-amber-600"><AlertTriangle class="h-5 w-5" /></div>
          <div class="min-w-0"><h3 id="discard-contract-management-title" class="text-sm font-bold text-slate-900">是否放弃修改</h3><p class="mt-1.5 text-xs leading-5 text-slate-500">当前{{ pendingDiscardAction === 'cancel-split' ? '拆单' : '合同' }}还有未保存内容，确认后这些修改将被放弃。</p></div>
        </div>
        <div class="mt-5 flex justify-end gap-2">
          <button type="button" class="h-9 rounded-md bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700" @click="discardConfirmOpen = false; pendingDiscardAction = ''">继续编辑</button>
          <button type="button" class="h-9 rounded-md bg-red-600 px-4 text-xs font-semibold text-white hover:bg-red-700" @click="discardChanges">确认放弃</button>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.order-stage-action {
  display: inline-flex;
  min-width: 128px;
  min-height: 40px;
  justify-content: center;
  align-items: center;
  gap: 0.5rem;
  font-size: 14px;
}

.opportunity-binding-bubble {
  min-height: var(--mj-choice-height, 26px);
  border-radius: var(--mj-choice-radius, 6px);
  padding: 3px var(--mj-choice-padding, 10px);
}

.sales-order-detail-drawer {
  /* Release the transform layer after entry so text uses normal rasterization. */
  animation-fill-mode: backwards;
  will-change: auto;
}

@media (prefers-reduced-motion: reduce) {
  .sales-order-detail-drawer { animation: none; }
}

.order-list-panel {
  --order-list-index-width: 48px;
  --order-list-project-width: 220px;
  color: #0f172a;
  background:
    linear-gradient(180deg, rgb(248 250 252 / 88%), rgb(255 255 255 / 96%) 3.2rem),
    #fff;
}

.order-list-toolbar {
  display: flex;
  min-height: 62px;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid #e2e8f0;
  background: linear-gradient(180deg, #fff, #f8fafc);
  padding: 10px 16px;
}

.order-list-title {
  display: flex;
  min-width: 180px;
  flex-direction: column;
  gap: 3px;
}

.order-list-title h1 {
  margin: 0;
  color: #0f172a;
  font-size: 16px;
  font-weight: 700;
  line-height: 1.25;
}

.order-list-title p {
  margin: 0;
  color: #94a3b8;
  font-size: 12px;
}

.order-list-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}

.order-list-quick-search {
  display: flex;
  width: 260px;
  height: 34px;
  align-items: center;
  gap: 7px;
  border: 1px solid #dbe3ee;
  border-radius: 7px;
  background: #fff;
  padding: 0 9px;
  color: #94a3b8;
  transition: border-color 160ms ease, box-shadow 160ms ease;
}

.order-list-quick-search:focus-within {
  border-color: #60a5fa;
  box-shadow: 0 0 0 2px rgb(59 130 246 / 13%);
}

.order-list-quick-search input {
  min-width: 0;
  flex: 1;
  border: 0;
  background: transparent;
  color: #334155;
  font-size: 13px;
  outline: 0;
}

.order-list-quick-search input::-webkit-search-cancel-button,
.order-list-quick-search input::-webkit-search-decoration {
  appearance: none;
}

.order-list-quick-search button {
  display: inline-flex;
  width: 20px;
  height: 20px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #94a3b8;
}

.order-list-quick-search button:hover {
  background: #f1f5f9;
  color: #475569;
}

.order-list-button,
.order-list-icon-button,
.order-list-primary-button,
.order-list-reset-button {
  display: inline-flex;
  height: 34px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 1px solid #dbe3ee;
  border-radius: 7px;
  background: #fff;
  padding: 0 11px;
  color: #475569;
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  transition: border-color 160ms ease, background-color 160ms ease, color 160ms ease;
}

.order-list-icon-button {
  width: 34px;
  padding: 0;
}

.order-list-button:hover:not(:disabled),
.order-list-icon-button:hover:not(:disabled) {
  border-color: #93c5fd;
  background: #eff6ff;
  color: #1d4ed8;
}

.order-list-primary-button {
  border-color: #2563eb;
  background: #2563eb;
  color: #fff;
}

.order-list-primary-button:hover:not(:disabled) {
  border-color: #1d4ed8;
  background: #1d4ed8;
}

.order-list-reset-button {
  border-color: #f59e0b;
  background: #f59e0b;
  color: #fff;
}

.order-list-reset-button:hover:not(:disabled) {
  border-color: #d97706;
  background: #d97706;
}

.order-list-button:disabled,
.order-list-icon-button:disabled,
.order-list-primary-button:disabled,
.order-list-reset-button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.order-list-error {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border-bottom: 1px solid #fecaca;
  background: #fef2f2;
  padding: 8px 16px;
  color: #b91c1c;
  font-size: 13px;
}

.order-list-error button {
  border: 0;
  background: transparent;
  color: #1d4ed8;
  font-size: 12px;
  font-weight: 700;
}

.order-list-table-scroll {
  overflow: auto;
  cursor: grab;
  background: #f8fafc;
  scrollbar-color: #94a3b8 #eef2f7;
  scrollbar-width: thin;
  touch-action: pan-y;
}

.order-list-table-scroll[data-is-down="true"] {
  cursor: grabbing;
  user-select: none;
}

.order-list-table-scroll::-webkit-scrollbar {
  width: 8px;
  height: 8px;
}

.order-list-table-scroll::-webkit-scrollbar-track {
  background: #eef2f7;
}

.order-list-table-scroll::-webkit-scrollbar-thumb {
  border: 2px solid #eef2f7;
  border-radius: 999px;
  background: #94a3b8;
}

.order-list-table-scroll::-webkit-scrollbar-thumb:hover {
  background: #64748b;
}

.order-list-table {
  min-width: 1940px;
  width: 100%;
  table-layout: fixed;
  border-collapse: separate;
  border-spacing: 0;
  border-top: 1px solid #dbe3ee;
  border-left: 1px solid #dbe3ee;
  background: #fff;
  font-size: 13px;
  user-select: none;
}

.order-list-col-index { width: 48px; }
.order-list-col-project { width: 220px; }
.order-list-col-buyer { width: 200px; }
.order-list-col-owner { width: 100px; }
.order-list-col-contract-no { width: 160px; }
.order-list-col-date { width: 120px; }
.order-list-col-money { width: 140px; }
.order-list-col-count { width: 88px; }
.order-list-col-shipment-progress { width: 180px; }
.order-list-col-finance-progress { width: 200px; }
.order-list-col-expense-progress { width: 184px; }

.order-list-table th,
.order-list-table td {
  height: 56px;
  overflow: hidden;
  border-right: 1px solid #e5edf6;
  border-bottom: 1px solid #e5edf6;
  padding: 8px 10px;
  color: #475569;
  line-height: 1.35;
  text-align: left;
  text-overflow: ellipsis;
  vertical-align: middle;
  white-space: nowrap;
}

.order-list-table thead {
  position: sticky;
  top: 0;
  z-index: 30;
  background: #fff;
  box-shadow: 0 4px 20px -8px rgb(0 0 0 / 5%);
}

.order-list-table thead th {
  overflow: visible;
  text-align: center;
}

.order-list-column-headings th {
  height: 34px;
  background: linear-gradient(180deg, #f8fafc 0%, #eef3f8 100%);
  padding-block: 6px;
  color: #1f2937;
  font-size: 13px;
  font-weight: 800;
  line-height: 1.25;
  letter-spacing: 0;
}

.order-list-filter-head th {
  height: 42px;
  background: #fbfdff;
  padding: 6px 7px;
}

.order-list-sticky-index,
.order-list-sticky-project {
  position: sticky;
}

.order-list-sticky-index {
  left: 0;
  width: var(--order-list-index-width);
  min-width: var(--order-list-index-width);
  max-width: var(--order-list-index-width);
  text-align: center !important;
}

.order-list-sticky-project {
  left: var(--order-list-index-width);
  width: var(--order-list-project-width);
  min-width: var(--order-list-project-width);
  max-width: var(--order-list-project-width);
  box-shadow: 5px 0 12px -8px rgb(15 23 42 / 30%);
}

.order-list-table thead .order-list-sticky-index,
.order-list-table thead .order-list-sticky-project {
  z-index: 42;
}

.order-list-column-headings .order-list-sticky-index,
.order-list-column-headings .order-list-sticky-project {
  background: linear-gradient(180deg, #f8fafc 0%, #eef3f8 100%);
}

.order-list-filter-head .order-list-sticky-index,
.order-list-filter-head .order-list-sticky-project {
  background: #fbfdff;
}

.order-list-filter-head :deep(.order-list-filter-field),
.order-list-filter-head :deep(.example-filter) {
  min-width: 0;
  width: 100%;
}

.order-list-filter-head :deep(.order-list-filter-input),
.order-list-filter-head :deep(.example-filter-trigger) {
  height: 30px;
  min-height: 30px;
  width: 100%;
  border-color: #d8e2ee;
  border-radius: 8px;
  background: linear-gradient(180deg, rgb(255 255 255 / 98%) 0%, rgb(248 250 252 / 98%) 100%);
  color: #475569;
  font-size: 12px;
  font-weight: 700;
  box-shadow: inset 0 1px 0 rgb(255 255 255 / 90%), 0 1px 2px rgb(15 23 42 / 4%);
}

.order-list-filter-head :deep(.order-list-filter-input:hover),
.order-list-filter-head :deep(.example-filter-trigger:hover:not(:disabled)) {
  border-color: #93c5fd;
  background: #fff;
  color: #1e40af;
  box-shadow: 0 0 0 2px rgb(147 197 253 / 16%), 0 4px 12px rgb(15 23 42 / 8%);
}

.order-list-filter-head :deep(.order-list-filter-input:focus),
.order-list-filter-head :deep(.example-filter-trigger.is-open),
.order-list-filter-head :deep(.example-filter-trigger:focus) {
  border-color: #3b82f6;
  background: #fff;
  color: #1d4ed8;
  box-shadow: 0 0 0 2px rgb(59 130 246 / 18%), 0 6px 16px rgb(37 99 235 / 10%);
}

.order-list-filter-head :deep(.order-list-filter-input.is-active),
.order-list-filter-head :deep(.example-filter-trigger.is-active) {
  border-color: #60a5fa;
  background: linear-gradient(180deg, #eff6ff 0%, #dbeafe 100%);
  color: #1d4ed8;
}

.order-list-filter-head :deep(.example-filter-trigger) {
  padding-inline: 7px;
}

.order-list-table tbody tr:nth-child(odd) td {
  background: #fff;
}

.order-list-table tbody tr:nth-child(even) td {
  background: #fbfdff;
}

.order-list-table tbody .order-list-sticky-index,
.order-list-table tbody .order-list-sticky-project {
  z-index: 20;
}

.order-list-row {
  cursor: pointer;
}

.order-list-table tbody .order-list-row:hover td,
.order-list-table tbody .order-list-row:focus-visible td {
  background: #eff6ff;
}

.order-list-table tbody .order-list-row:hover .order-list-sticky-index,
.order-list-table tbody .order-list-row:hover .order-list-sticky-project,
.order-list-table tbody .order-list-row:focus-visible .order-list-sticky-index,
.order-list-table tbody .order-list-row:focus-visible .order-list-sticky-project {
  background: #eaf3ff;
}

.order-list-row:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: -2px;
}

.order-list-row strong {
  display: -webkit-box;
  max-height: 4.35em;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
  color: #1d4ed8;
  font-size: 13px;
  font-weight: 700;
  line-height: 1.45;
  overflow-wrap: anywhere;
  white-space: normal;
  word-break: break-word;
}

.order-list-index {
  color: #94a3b8 !important;
  font-size: 11px;
  font-weight: 600;
}

.order-list-center { text-align: center !important; }
.order-list-right { text-align: right !important; }
.order-list-numeric { font-variant-numeric: tabular-nums; }
.order-list-mono { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }

.order-list-progress-cell {
  padding-block: 6px !important;
  white-space: normal !important;
}

.order-list-progress {
  --order-list-progress-color: #94a3b8;
  --order-list-progress-track: #e2e8f0;
  display: flex;
  min-width: 0;
  flex-direction: column;
  justify-content: center;
  gap: 4px;
  color: #64748b;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}

.order-list-progress.is-active {
  --order-list-progress-color: #2563eb;
  --order-list-progress-track: #dbeafe;
}

.order-list-progress.is-complete {
  --order-list-progress-color: #16a34a;
  --order-list-progress-track: #dcfce7;
}

.order-list-progress.is-over {
  --order-list-progress-color: #ea580c;
  --order-list-progress-track: #ffedd5;
}

.order-list-progress__primary {
  display: block;
  overflow: hidden;
  color: #334155;
  font-size: 12px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.order-list-progress__secondary {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 7px;
  color: var(--order-list-progress-color);
  font-size: 11px;
  font-weight: 700;
}

.order-list-progress__secondary progress {
  width: 76px;
  height: 4px;
  flex: 0 0 76px;
  overflow: hidden;
  border: 0;
  border-radius: 999px;
  appearance: none;
  background: var(--order-list-progress-track);
}

.order-list-progress__secondary progress::-webkit-progress-bar {
  border-radius: 999px;
  background: var(--order-list-progress-track);
}

.order-list-progress__secondary progress::-webkit-progress-value {
  border-radius: 999px;
  background: var(--order-list-progress-color);
}

.order-list-progress__secondary progress::-moz-progress-bar {
  border-radius: 999px;
  background: var(--order-list-progress-color);
}

.order-list-progress--expense {
  gap: 5px;
}

.order-list-progress__expense-ratio {
  display: block;
  color: var(--order-list-progress-color);
  font-size: 11px;
  font-weight: 700;
}

.order-list-empty {
  height: 260px !important;
  background: #fff !important;
  color: #94a3b8 !important;
  text-align: center !important;
}

.order-list-empty svg {
  display: inline-block;
  margin-right: 7px;
  vertical-align: middle;
}

.order-list-pagination {
  display: grid;
  min-height: 46px;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: center;
  border-top: 1px solid #f1f5f9;
  background: #fff;
  padding: 7px 16px;
  color: #64748b;
  font-size: 12px;
}

.order-list-pagination > span {
  min-width: 0;
  justify-self: start;
}

.order-list-pagination b {
  color: #334155;
  font-variant-numeric: tabular-nums;
}

.order-list-pagination nav {
  display: flex;
  grid-column: 2;
  align-items: center;
  gap: 2px;
  border: 1px solid #f1f5f9;
  border-radius: 6px;
  background: #f8fafc;
  padding: 2px;
}

.order-list-pagination button {
  display: inline-flex;
  height: 26px;
  min-width: 28px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 4px;
  background: transparent;
  padding: 0 10px;
  color: #475569;
  font-size: 12px;
  font-weight: 500;
}

.order-list-pagination button:hover:not(:disabled) {
  background: #eff6ff;
  color: #1d4ed8;
}

.order-list-pagination button.page-word { min-width: 58px; }

.order-list-pagination button.page-number {
  width: 28px;
  padding: 0;
  font-variant-numeric: tabular-nums;
}

.order-list-pagination button.page-number.active {
  background: #fff;
  color: #2563eb;
  box-shadow: 0 1px 2px rgb(15 23 42 / 8%), 0 0 0 1px rgb(226 232 240 / 70%);
}

.order-list-pagination button:disabled {
  cursor: not-allowed;
  opacity: 0.4;
}

.order-list-pagination i {
  min-width: 22px;
  color: #94a3b8;
  font-style: normal;
  text-align: center;
}

[data-ai-component="sales-order-detail-stage-body"] :deep(.sales-order-detail-secondary-tabs) {
  position: sticky;
  top: 0;
  z-index: 40;
  margin-inline: -1.5rem;
  padding-inline: 1.5rem;
  background: #fff;
}

input[aria-invalid="true"] {
  border-color: #f87171;
  box-shadow: 0 0 0 2px rgb(254 202 202 / 70%);
  outline: none;
}
</style>
