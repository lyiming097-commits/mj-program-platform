<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onMounted, ref, watch } from 'vue';
import { AlertTriangle, BriefcaseBusiness, FileText, Loader2, LockKeyhole, Pencil, Plus, Save, Target, X } from '@lucide/vue';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import CrmWorkbenchContractParties from './CrmWorkbenchContractParties_web.vue';
import {
  createCrmContract,
  deleteCrmContract,
  loadCrmContracts,
  updateCrmContract,
  updateCrmContractWorkflow,
} from './crm-api_web.js';
import CrmContractReviewForm from './CrmContractReviewForm_web.vue';
import CrmContractOutput from './CrmHistoricalContractOutput_web.vue';
import CrmContractSplitProducts from './CrmContractSplitProducts_web.vue';
import CrmContractWorkflowBar from './CrmContractWorkflowBar_web.vue';
import { contractValidationTab, validateContractLockDraft, workbenchContractRiskIssues } from './crm-contract-validation.js';

const props = defineProps({
  record: { type: Object, default: () => ({}) },
  crmPermission: { type: Object, default: () => ({}) },
  initialContract: { type: Object, default: null },
  embedded: Boolean,
  createDirect: Boolean,
  readOnly: Boolean,
  submitting: Boolean,
  workbenchStatus: { type: String, default: '' },
  canManageWorkbench: Boolean,
});

const emit = defineEmits(['opportunity-updated', 'close', 'saved']);

const rows = ref([]);
const loading = ref(false);
const error = ref('');
const formOpen = ref(false);
const editTarget = ref(null);
const draft = ref(null);
const originalDraft = ref(null);
const saving = ref(false);
const deleting = ref(false);
const deleteConfirmOpen = ref(false);
const discardConfirmOpen = ref(false);
const pendingDiscardAction = ref('');
const contractFormRef = ref(null);
const contractDrawerRef = ref(null);
const outputMode = ref('');
const outputSections = ref(undefined);
const outputFormat = ref('pdf');
const outputPayload = ref(null);
const riskDialog = ref(null);
const riskIssues = computed(() => draft.value ? workbenchContractRiskIssues(draft.value, props.canManageWorkbench, boardDirect.value) : []);
const contractFieldErrors = ref(new Set());
const contractWorkspaceTab = ref('contract');
const workbenchEditing = ref(false);
const splitProductDraft = ref([]);
const originalSplitProductDraft = ref([]);
const splitEditing = ref(false);

const canEdit = computed(() => {
  if (props.readOnly) return false;
  if (editTarget.value?.canEdit === false) return false;
  if (props.initialContract) return editTarget.value?.canEdit === true;
  if (props.createDirect) return props.crmPermission.canCreateOpportunityByStage === true;
  if (props.embedded) return props.record?.canEdit === true;
  return Boolean(
    props.record?.canEdit
    || props.record?.canContractReview
    || props.crmPermission?.canManageCrm
    || props.crmPermission?.permission === 'admin'
    || props.crmPermission?.permission === 'user',
  );
});
const contractLocked = computed(() => Boolean(
  draft.value?.contractLocked
  || draft.value?.contractWorkflowStage === '拆单'
  || editTarget.value?.contractLocked
  || editTarget.value?.contractWorkflowStage === '拆单',
));
const splitChanged = computed(() => JSON.stringify(splitProductDraft.value) !== JSON.stringify(originalSplitProductDraft.value));
const formChanged = computed(() => Boolean(
  (draft.value && originalDraft.value && JSON.stringify(draft.value) !== JSON.stringify(originalDraft.value))
  || (splitEditing.value && splitChanged.value),
));
const canEditContractDetails = computed(() => canEdit.value && !contractLocked.value && editTarget.value?.canEditContractDetails !== false);
const contractEditable = computed(() => canEditContractDetails.value && (!props.embedded || workbenchEditing.value));
const boardDirect = computed(() => props.createDirect || Boolean(editTarget.value?.boardDirect));
const canManageSplit = computed(() => canEdit.value && contractLocked.value && Boolean(editTarget.value?.id));
const canEditLockedAttachments = computed(() => canEdit.value && contractLocked.value && Boolean(editTarget.value?.id));
const canUnlock = computed(() => Boolean(
  props.crmPermission?.canManageCrm
  || props.crmPermission?.permission === 'admin',
));
function hasAttachmentValue(value) {
  if (Array.isArray(value)) return value.length > 0;
  if (value && typeof value === 'object') return Object.keys(value).length > 0;
  if (typeof value !== 'string' || !value.trim()) return false;
  try {
    return hasAttachmentValue(JSON.parse(value));
  } catch {
    return true;
  }
}

const contractUploaded = computed(() => {
  const record = draft.value || editTarget.value || {};
  const details = record?.contractDetails || record?.details || {};
  return hasAttachmentValue(record?.contractAttachment) || hasAttachmentValue(details?.attachments);
});
const workflowEditing = computed(() => Boolean(
  contractEditable.value
  || splitEditing.value,
));
const lockedContractProducts = computed(() => {
  const details = draft.value?.contractDetails || editTarget.value?.contractDetails || {};
  return Array.isArray(details.productLines) ? details.productLines : [];
});
const lockedContractAmountUppercase = computed(() => {
  const details = draft.value?.contractDetails || editTarget.value?.contractDetails || {};
  return String(details.amountUppercase || '');
});
const formTitle = computed(() => {
  if (!editTarget.value) return '新增合同';
  if (props.embedded) return contractEditable.value ? '编辑合同' : '查看合同';
  return props.initialContract && !canEdit.value ? '查看合同' : '编辑合同';
});
const drawerProjectName = computed(() => draft.value?.name || props.record?.name || '未命名项目');
const drawerContractSubtitle = computed(() => {
  const contractNo = String(draft.value?.contractDetails?.contractNo || editTarget.value?.contractNo || '').trim();
  return contractNo ? `${contractNo}合同` : formTitle.value;
});
const workbenchProductTotal = computed(() => {
  const lines = draft.value?.contractDetails?.productLines || [];
  if (!lines.length || lines.some(line => line.salePrice === '' || line.quantity === '')) return '';
  const cents = lines.reduce((sum, line) => sum + Math.round(Number(line.salePrice) * Number(line.quantity) * 100), 0);
  return Number.isSafeInteger(cents) ? money(cents / 100) : '';
});
function normalizeWorkflowStage(value) {
  return String(value || '').trim() === '拆单' ? '拆单' : '合同';
}

function selectContractWorkspaceTab(tab) {
  if (tab !== 'contract' && tab !== 'split') return;
  if (workflowEditing.value) return;
  contractWorkspaceTab.value = tab;
  if (tab === 'contract') contractFormRef.value?.setWorkspaceTab?.('basic');
}

function clone(value) {
  if (!value || typeof value !== 'object') return value;
  try {
    return structuredClone(value);
  } catch {
    return JSON.parse(JSON.stringify(value));
  }
}

function text(value) {
  return String(value ?? '').trim() || '-';
}

function money(value) {
  const amount = Number(value);
  if (!Number.isFinite(amount)) return '-';
  return `¥${amount.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function emptyDraft() {
  return {
    id: String(props.record?.id || ''),
    opportunityId: String(props.record?.id || ''),
    name: props.record?.name || '',
    customerId: props.record?.customerId || '',
    customerName: props.record?.customerName || '',
    customerBusinessInfo: clone(props.record?.customerBusinessInfo || {}),
    customerProvince: props.record?.customerProvince || '',
    customerCity: props.record?.customerCity || '',
    dealerCustomerId: props.record?.dealerCustomerId || '',
    dealerCustomerName: props.record?.dealerCustomerName || '',
    dealerCustomerProvince: props.record?.dealerCustomerProvince || '',
    dealerCustomerCity: props.record?.dealerCustomerCity || '',
    stage: props.record?.stage || '',
    ownerUserId: props.record?.ownerUserId || '',
    owner: props.record?.owner || '',
    businessUserId: props.record?.businessUserId || '',
    businessUserName: props.record?.businessUserName || '',
    contractWorkflowStage: '合同',
    contractLocked: false,
    contractLockedAt: '',
    contractLockedBy: '',
    contractLockedByName: '',
    splitProductLines: [],
    ourAmount: '',
    totalAmount: props.record?.totalAmount ?? '',
    contractSigningDate: '',
    contractAttachment: [],
    auxiliaryExpenses: [],
    contractDetails: {},
    sellerName: '',
    signingCompany: '',
    contractType: '标准合同',
  };
}

function draftFromRow(row) {
  const details = clone(row?.contractDetails || row?.details || {});
  const contractAmount = row?.contractAmount ?? row?.ourAmount ?? '';
  return {
    id: String(props.record?.id || row?.opportunityId || ''),
    contractId: String(row?.id || row?.contractId || ''),
    opportunityId: String(props.record?.id || row?.opportunityId || ''),
    name: (props.embedded && (row?.name || row?.projectName)) || props.record?.name || row?.name || '',
    customerId: props.record?.customerId || row?.customerId || '',
    customerName: props.record?.customerName || row?.customerName || '',
    customerBusinessInfo: clone(props.record?.customerBusinessInfo || row?.customerBusinessInfo || {}),
    customerProvince: props.record?.customerProvince || row?.customerProvince || '',
    customerCity: props.record?.customerCity || row?.customerCity || '',
    dealerCustomerId: props.record?.dealerCustomerId || row?.dealerCustomerId || '',
    dealerCustomerName: props.record?.dealerCustomerName || row?.dealerCustomerName || '',
    dealerCustomerProvince: props.record?.dealerCustomerProvince || row?.dealerCustomerProvince || '',
    dealerCustomerCity: props.record?.dealerCustomerCity || row?.dealerCustomerCity || '',
    stage: row?.stage || props.record?.stage || '',
    ownerUserId: row?.ownerUserId || props.record?.ownerUserId || '',
    owner: row?.owner || props.record?.owner || '',
    businessUserId: row?.businessUserId || props.record?.businessUserId || '',
    businessUserName: row?.businessUserName || props.record?.businessUserName || '',
    contractWorkflowStage: row?.contractWorkflowStage === '拆单' ? '拆单' : '合同',
    contractLocked: Boolean(row?.contractLocked),
    contractLockedAt: row?.contractLockedAt || '',
    contractLockedBy: row?.contractLockedBy || '',
    contractLockedByName: row?.contractLockedByName || '',
    splitProductLines: clone(row?.splitProductLines || []),
    ourAmount: contractAmount,
    totalAmount: row?.projectTotalAmount ?? row?.totalAmount ?? props.record?.totalAmount ?? '',
    contractSigningDate: row?.signingDate || row?.contractSigningDate || '',
    contractAttachment: clone(row?.contractAttachment || []),
    auxiliaryExpenses: clone(row?.auxiliaryExpenses || []),
    contractDetails: details,
    sellerName: row?.sellerName || row?.signingCompany || '',
    signingCompany: row?.signingCompany || row?.sellerName || '',
    contractType: row?.contractType || '标准合同',
    ...(row?.boardDirect || {}),
  };
}

function updateFormField(key, value, initializing = false) {
  if (!draft.value) return;
  const updateBaseline = props.embedded && initializing && !formChanged.value;
  const nextValue = clone(value);
  draft.value[key] = nextValue;
  if (key === 'sellerName') draft.value.signingCompany = nextValue;
  if (key === 'ourAmount') draft.value.contractAmount = nextValue;
  if (key === 'contractSigningDate') draft.value.signingDate = nextValue;
  if (key === 'contractDetails' && nextValue && typeof nextValue === 'object') {
    draft.value.contractNo = nextValue.contractNo || '';
    draft.value.buyerName = nextValue.buyerName || '';
  }
  if (updateBaseline) originalDraft.value = clone(draft.value);
  clearResolvedContractFieldErrors();
}

function updateDirectField(key, value) {
  updateFormField(key, value);
  if (key === 'signingCustomerId') {
    updateFormField('contractDetails', { ...draft.value.contractDetails, buyerType: '其他', buyerSourceId: value, buyerBusinessInfo: {} });
  } else if (key === 'signingCustomerName') {
    updateFormField('contractDetails', { ...draft.value.contractDetails, buyerName: value });
  }
}

function clearResolvedContractFieldErrors() {
  if (!contractFieldErrors.value.size || !draft.value) return;
  const currentMissing = validateContractLockDraft(draft.value).keys;
  const remaining = new Set([...contractFieldErrors.value].filter(key => currentMissing.has(key)));
  contractFieldErrors.value = remaining;
  if (!remaining.size && error.value.startsWith('还有必填项未填：')) error.value = '';
}

async function showContractValidation(validation) {
  contractFieldErrors.value = validation.keys;
  error.value = `还有必填项未填：${validation.labels.join('、')}`;
  const firstKey = validation.missing[0]?.key;
  if (!firstKey) return;
  const tab = contractValidationTab(firstKey);
  contractWorkspaceTab.value = 'contract';
  await nextTick();
  contractFormRef.value?.setWorkspaceTab?.(tab);
  await nextTick();
  contractDrawerRef.value?.querySelector(`[data-field="${firstKey}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
}

function selectFormCustomer(customer) {
  if (!draft.value || !customer) return;
  draft.value.customerId = customer.id || customer.customerId || '';
  draft.value.customerName = customer.name || '';
  draft.value.customerName = customer.name || '';
  draft.value.customerBusinessInfo = {
    name: customer.name || '',
    taxNumber: customer.taxNumber || '',
    bankName: customer.bankName || '',
    bankAccount: customer.bankAccount || '',
    address: customer.businessAddress || '',
    phone: customer.businessPhone || '',
  };
  draft.value.customerProvince = customer.province || '';
  draft.value.customerCity = customer.city || '';
}

async function loadRows() {
  if (props.initialContract || props.embedded) return;
  const opportunityId = String(props.record?.id || '').trim();
  if (!opportunityId) return;
  loading.value = true;
  error.value = '';
  try {
    const response = await loadCrmContracts({ opportunityId, page: 1, pageSize: 100 });
    rows.value = response.items;
  } catch (reason) {
    rows.value = [];
    error.value = reason instanceof Error ? reason.message : '合同加载失败';
  } finally {
    loading.value = false;
  }
}

function startCreate() {
  editTarget.value = null;
  draft.value = props.embedded && !props.createDirect ? draftFromRow({
    opportunityId: props.record.id,
    contractDetails: props.record.contractDetails,
    contractSigningDate: props.record.contractSigningDate,
    contractType: props.record.contractType,
    signingCompany: props.record.signingCompany,
    auxiliaryExpenses: props.record.auxiliaryExpenses,
    ourAmount: props.record.ourAmount,
  }) : emptyDraft();
  if (props.createDirect) draft.value.contractDetails = { buyerType: '其他' };
  originalDraft.value = clone(draft.value);
  workbenchEditing.value = props.embedded;
  deleteConfirmOpen.value = false;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
  error.value = '';
  contractFieldErrors.value = new Set();
  contractWorkspaceTab.value = 'contract';
  splitProductDraft.value = [];
  originalSplitProductDraft.value = [];
  splitEditing.value = false;
  formOpen.value = true;
}

function startEdit(row) {
  editTarget.value = row;
  draft.value = draftFromRow(row);
  originalDraft.value = clone(draft.value);
  workbenchEditing.value = false;
  deleteConfirmOpen.value = false;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
  error.value = '';
  contractFieldErrors.value = new Set();
  contractWorkspaceTab.value = 'contract';
  splitProductDraft.value = clone(row?.splitProductLines || []);
  originalSplitProductDraft.value = clone(splitProductDraft.value);
  splitEditing.value = false;
  formOpen.value = true;
}

function finishCloseForm() {
  formOpen.value = false;
  editTarget.value = null;
  draft.value = null;
  originalDraft.value = null;
  workbenchEditing.value = false;
  deleteConfirmOpen.value = false;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
  contractFieldErrors.value = new Set();
  contractWorkspaceTab.value = 'contract';
  splitProductDraft.value = [];
  originalSplitProductDraft.value = [];
  splitEditing.value = false;
  if (props.initialContract || props.embedded) emit('close');
}

function closeForm() {
  if (isBusy()) return;
  if (formChanged.value) {
    pendingDiscardAction.value = 'close';
    discardConfirmOpen.value = true;
    return;
  }
  finishCloseForm();
}

function discardFormChanges() {
  const action = pendingDiscardAction.value;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
  if (action === 'cancel-contract') {
    finishContractEdit();
    return;
  }
  if (action === 'cancel-split' && editTarget.value) {
    splitProductDraft.value = clone(originalSplitProductDraft.value);
    splitEditing.value = false;
    error.value = '';
    return;
  }
  finishCloseForm();
}

function finishContractEdit() {
  draft.value = clone(originalDraft.value);
  contractFieldErrors.value = new Set();
  error.value = '';
  workbenchEditing.value = false;
}

function cancelContractEdit() {
  if (isBusy()) return;
  if (formChanged.value) {
    pendingDiscardAction.value = 'cancel-contract';
    discardConfirmOpen.value = true;
    return;
  }
  finishContractEdit();
}

function startSplitEdit() {
  if (!canManageSplit.value || splitEditing.value) return;
  splitProductDraft.value = clone(editTarget.value?.splitProductLines || []);
  originalSplitProductDraft.value = clone(splitProductDraft.value);
  error.value = '';
  splitEditing.value = true;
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

function contractPayload(form) {
  const details = clone(form?.contractDetails || {});
  return {
    opportunityId: form?.opportunityId || '',
    ...((props.initialContract || boardDirect.value) && !form?.opportunityId ? {
      contractSource: '直接新增',
      customerId: form?.customerId || '',
      customerName: form?.customerName || '',
      customerProvince: form?.customerProvince || '',
      customerCity: form?.customerCity || '',
      customerBusinessInfo: clone(form?.customerBusinessInfo || {}),
    } : {}),
    ...(boardDirect.value ? { boardDirect: {
      customerId: form?.customerId || '', signingCustomerId: form?.signingCustomerId || '',
      dealerCustomerId: form?.dealerCustomerId || '', orderType: form?.orderType || '',
    } } : {}),
    ownerUserId: form?.ownerUserId || '',
    owner: form?.owner || '',
    businessUserId: form?.businessUserId || '',
    businessUserName: form?.businessUserName || '',
    projectName: form?.name || '',
    contractAmount: form?.ourAmount,
    projectTotalAmount: form?.totalAmount,
    ourAmount: form?.ourAmount,
    totalAmount: form?.totalAmount,
    contractNo: details.contractNo || '',
    contractType: form?.contractType || '标准合同',
    sellerName: form?.sellerName || form?.signingCompany || '',
    signingDate: form?.contractSigningDate || '',
    buyerName: details.buyerName || '',
    contractDetails: details,
    auxiliaryExpenses: clone(form?.auxiliaryExpenses || []),
    updatedAt: editTarget.value?.updatedAt || '',
  };
}

function openOutput(mode) {
  if (!draft.value) return;
  const form = draft.value;
  outputPayload.value = {
    contractId: editTarget.value?.id || '',
    opportunityId: form.opportunityId,
    ...(props.createDirect && !editTarget.value?.id ? { boardDirect: true } : {}),
    ...(contractEditable.value || !editTarget.value?.id && props.createDirect ? {
      name: form.name, customerName: boardDirect.value ? form.signingCustomerName : form.customerName, dealerCustomerName: form.dealerCustomerName,
      contractSigningDate: form.contractSigningDate, signingCompany: form.sellerName || form.signingCompany,
      contractDetails: clone(form.contractDetails), auxiliaryExpenses: clone(form.auxiliaryExpenses),
    } : {}),
  };
  outputMode.value = mode;
}

function applySavedContract(item) {
  editTarget.value = item;
  draft.value = draftFromRow(item);
  originalDraft.value = clone(draft.value);
  splitProductDraft.value = clone(item?.splitProductLines || []);
  originalSplitProductDraft.value = clone(splitProductDraft.value);
  emit('saved', item);
}

async function save() {
  if (!draft.value || isBusy() || !contractEditable.value) return;
  if (!draft.value.opportunityId && !editTarget.value?.id && !boardDirect.value) {
    error.value = '当前项目无有效编号';
    return;
  }
  if (boardDirect.value && !draft.value.name.trim()) {
    error.value = '请填写项目名称';
    return;
  }
  saving.value = true;
  error.value = '';
  try {
    const item = editTarget.value
      ? await updateCrmContract(editTarget.value.id, contractPayload(draft.value))
      : await createCrmContract(contractPayload(draft.value));
    if (!item) throw new Error('合同保存失败');
    if (item.opportunity) emit('opportunity-updated', item.opportunity);
    applySavedContract(item);
    if (props.embedded) workbenchEditing.value = false;
    else await loadRows();
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '合同保存失败';
  } finally {
    saving.value = false;
  }
}

async function lockContract() {
  if (!draft.value || !editTarget.value?.id || contractLocked.value || saving.value) return;
  const validation = validateContractLockDraft(draft.value);
  if (validation.missing.length) {
    await showContractValidation(validation);
    return;
  }
  saving.value = true;
  error.value = '';
  try {
    const item = await updateCrmContractWorkflow(
      editTarget.value.id,
      'lock_contract',
      contractPayload(draft.value),
    );
    if (!item) throw new Error('合同锁单失败');
    if (item.opportunity) emit('opportunity-updated', item.opportunity);
    applySavedContract(item);
    contractFieldErrors.value = new Set();
    contractWorkspaceTab.value = 'split';
    splitEditing.value = false;
    await loadRows();
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '合同锁单失败';
  } finally {
    saving.value = false;
  }
}

async function unlockContract() {
  if (!editTarget.value?.id || !canUnlock.value || !contractLocked.value || saving.value) return;
  saving.value = true;
  error.value = '';
  try {
    const item = await updateCrmContractWorkflow(editTarget.value.id, 'unlock_contract', {
      updatedAt: editTarget.value.updatedAt || '',
    });
    if (!item) throw new Error('合同解锁失败');
    if (item.opportunity) emit('opportunity-updated', item.opportunity);
    applySavedContract(item);
    contractFieldErrors.value = new Set();
    contractWorkspaceTab.value = 'contract';
    splitEditing.value = false;
    await loadRows();
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '合同解锁失败';
  } finally {
    saving.value = false;
  }
}

async function saveSplitProducts() {
  if (!editTarget.value?.id || !canManageSplit.value || !splitEditing.value || saving.value || !splitChanged.value) return;
  saving.value = true;
  error.value = '';
  try {
    const item = await updateCrmContractWorkflow(editTarget.value.id, 'save_split_products', {
      splitProductLines: clone(splitProductDraft.value),
      updatedAt: editTarget.value.updatedAt || '',
    });
    if (!item) throw new Error('拆单产品保存失败');
    applySavedContract(item);
    splitEditing.value = false;
    await loadRows();
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '拆单产品保存失败';
  } finally {
    saving.value = false;
  }
}

async function saveLockedContractAttachments(attachments) {
  if (!editTarget.value?.id || !canEditLockedAttachments.value || saving.value) return;
  saving.value = true;
  error.value = '';
  try {
    const item = await updateCrmContractWorkflow(editTarget.value.id, 'save_contract_attachments', {
      attachments: clone(attachments || []),
      updatedAt: editTarget.value.updatedAt || '',
    });
    if (!item) throw new Error('合同附件保存失败');
    applySavedContract(item);
    await loadRows();
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '合同附件保存失败';
  } finally {
    saving.value = false;
  }
}

async function remove() {
  if (!editTarget.value || deleting.value || contractLocked.value) return;
  deleting.value = true;
  error.value = '';
  try {
    await deleteCrmContract(editTarget.value.id);
    await loadRows();
    finishCloseForm();
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '合同删除失败';
  } finally {
    deleting.value = false;
  }
}

function hasPendingChanges() {
  return formChanged.value;
}

function isBusy() {
  return saving.value || deleting.value || props.submitting || Boolean(props.embedded && contractFormRef.value?.isUploading());
}

defineExpose({ hasPendingChanges, isBusy, discardConfirmOpen });

watch(
  () => props.record?.id,
  () => {
    closeForm();
    loadRows();
  },
);

watch(() => props.initialContract, item => {
  if (props.embedded && item && item !== editTarget.value) startEdit(item);
});

onMounted(async () => {
  if (!props.initialContract) {
    if (props.createDirect || props.embedded && props.record?.id) startCreate();
    else void loadRows();
    return;
  }
  startEdit(props.initialContract);
  await nextTick();
  contractDrawerRef.value?.querySelector('[aria-label="关闭合同详情"]')?.focus({ preventScroll: true });
});
</script>

<template>
  <div v-if="!initialContract && !embedded" class="mx-auto flex min-h-full max-w-[1180px] flex-col">
    <div class="mb-3 flex items-center justify-between gap-3">
      <div><h3 class="text-[15px] font-bold text-gray-900">合同清单</h3><p class="mt-0.5 text-xs text-gray-400">当前项目可新增多份合同</p></div>
      <button v-if="canEdit && !formOpen" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700" @click="startCreate"><Plus class="h-3.5 w-3.5" />新增合同</button>
    </div>

    <div v-if="error && !formOpen" class="mb-3 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600">{{ error }}</div>
    <div class="overflow-hidden rounded-md border border-gray-200 bg-white shadow-sm">
      <div v-if="loading" class="flex min-h-[150px] items-center justify-center text-sm text-gray-400"><Loader2 class="mr-2 h-4 w-4 animate-spin text-blue-500" />正在加载合同...</div>
      <table v-else class="w-full min-w-[920px] border-separate border-spacing-0 text-sm">
        <thead class="bg-gray-50 text-xs font-semibold text-gray-500"><tr><th class="w-14 border-b border-gray-200 px-3 py-2.5 text-center">序号</th><th class="border-b border-gray-200 px-3 py-2.5 text-left">合同编号</th><th class="border-b border-gray-200 px-3 py-2.5 text-left">合同种类</th><th class="border-b border-gray-200 px-3 py-2.5 text-left">甲方（买方）</th><th class="border-b border-gray-200 px-3 py-2.5 text-left">乙方（卖方）</th><th class="border-b border-gray-200 px-3 py-2.5 text-center">日期</th><th class="border-b border-gray-200 px-3 py-2.5 text-right">合同金额</th><th class="border-b border-gray-200 px-3 py-2.5 text-center">阶段</th><th class="border-b border-gray-200 px-3 py-2.5 text-center">状态</th></tr></thead>
        <tbody><tr v-for="(row, index) in rows" :key="row.id" class="cursor-pointer hover:bg-blue-50/60" @click="startEdit(row)"><td class="border-b border-gray-100 px-3 py-3 text-center text-gray-500">{{ index + 1 }}</td><td class="border-b border-gray-100 px-3 py-3 font-mono text-gray-700">{{ text(row.contractNo) }}</td><td class="border-b border-gray-100 px-3 py-3 text-gray-700">{{ text(row.contractType) }}</td><td class="border-b border-gray-100 px-3 py-3 text-gray-700">{{ text(row.buyerName || row.customerName || row.customerName) }}</td><td class="border-b border-gray-100 px-3 py-3 text-gray-700">{{ text(row.sellerName || row.signingCompany) }}</td><td class="border-b border-gray-100 px-3 py-3 text-center text-gray-700">{{ text(row.signingDate) }}</td><td class="border-b border-gray-100 px-3 py-3 text-right tabular-nums text-gray-800">{{ money(row.contractAmount) }}</td><td class="border-b border-gray-100 px-3 py-3 text-center"><span class="inline-flex rounded-full px-2 py-0.5 text-xs font-medium" :class="normalizeWorkflowStage(row.contractWorkflowStage) === '拆单' ? 'bg-amber-50 text-amber-700' : 'bg-blue-50 text-blue-700'">{{ normalizeWorkflowStage(row.contractWorkflowStage) }}</span></td><td class="border-b border-gray-100 px-3 py-3 text-center"><span class="rounded-full bg-amber-50 px-2 py-0.5 text-xs text-amber-700">{{ row.status || '待审核' }}</span></td></tr><tr v-if="!rows.length"><td colspan="9" class="px-4 py-14 text-center text-sm text-gray-400">暂无合同，点击右上角“新增合同”创建</td></tr></tbody>
      </table>
    </div>

  </div>

  <Teleport to="body" :disabled="embedded">
    <div
      v-if="formOpen"
      :data-crm-overlay-root="embedded ? undefined : ''"
      :class="embedded ? 'min-w-0' : 'fixed inset-0 z-[500] flex justify-end'"
      :role="embedded ? 'region' : 'dialog'"
      :aria-modal="embedded ? undefined : 'true'"
      :aria-label="formTitle"
    >
      <div v-if="!embedded" class="absolute inset-0 bg-slate-950/40" v-backdrop-dismiss="closeForm" />
      <aside ref="contractDrawerRef" :data-crm-overlay-content="embedded ? undefined : ''" class="relative flex w-full min-w-0 flex-col overflow-hidden bg-[#f8fafc]"
        :class="embedded ? 'border-t border-slate-200' : 'crm-drawer-slide-in h-full max-w-[1180px] border-l border-slate-200 shadow-2xl'">
        <header v-if="embedded && draft" class="workbench-editor-header">
          <h3>合同编辑</h3>
          <span v-if="draft.contractDetails?.buyerName || draft.customerName || draft.name" class="workbench-editor-party" :title="draft.contractDetails?.buyerName || draft.customerName || draft.name">
            {{ draft.contractDetails?.buyerName || draft.customerName || draft.name }}
          </span>
          <span class="workbench-editor-state" role="status">{{ workbenchStatus || (editTarget ? '已存草稿' : '新草稿') }}</span>
          <strong class="workbench-editor-total" title="合同产品合计">{{ workbenchProductTotal || '—' }}</strong>
          <small v-if="draft.contractDetails?.contractNo">合同编号 {{ draft.contractDetails.contractNo }}</small>
          <button v-if="!createDirect" type="button" class="workbench-editor-close" aria-label="关闭合同详情" :disabled="isBusy()" @click="closeForm"><X :size="16" aria-hidden="true" /></button>
        </header>
        <div v-else class="z-10 flex shrink-0 items-start justify-between gap-4 border-b border-gray-100 bg-white px-6 py-5 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
          <div class="flex min-w-0 items-center gap-3">
            <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-blue-100/50 bg-blue-50 shadow-sm"><Target class="h-5 w-5 text-blue-600" /></div>
            <div class="min-w-0">
              <h2 class="line-clamp-1 text-[16px] font-bold leading-tight text-gray-900" :title="drawerProjectName">{{ drawerProjectName }}</h2>
              <p class="mt-1 text-xs font-medium text-gray-400">{{ drawerContractSubtitle }}</p>
            </div>
          </div>
          <div v-if="!createDirect" class="flex shrink-0 items-center gap-2">
            <button type="button" class="rounded-full p-2 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700 disabled:opacity-50" aria-label="关闭合同详情" title="关闭" :disabled="isBusy()" @click="closeForm"><X class="h-5 w-5" /></button>
          </div>
        </div>

        <div v-if="draft && !embedded" class="shrink-0 border-b border-gray-200 bg-white px-6 py-3">
          <CrmContractWorkflowBar
            :model-value="contractWorkspaceTab"
            :locked="contractLocked"
            :contract-uploaded="contractUploaded"
            :editing="workflowEditing"
            @update:model-value="selectContractWorkspaceTab"
          />
        </div>
        <div v-if="error" class="z-10 mx-6 mt-4 shrink-0 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600 shadow-sm">{{ error }}</div>
        <slot v-if="embedded && draft" name="workbench-context" :dirty="formChanged" :busy="isBusy()" />
        <div data-ai-component="crm-contract-detail-stage-body" class="min-w-0 flex-1 overflow-y-auto" :class="embedded ? 'p-2' : 'px-6 pb-6'">
          <template v-if="contractWorkspaceTab === 'contract'">
            <CrmContractReviewForm
              v-if="draft"
              ref="contractFormRef"
              :record="draft"
              :editing="contractEditable && (!embedded || !saving) && !submitting"
              :creating="!editTarget"
              :standalone-contract="true"
              :direct-contract-parties="boardDirect"
              :show-contract-stage="false"
              :attachments-disabled="Boolean(!embedded && initialContract && !draft.opportunityId)"
              :attachment-editable="canEditLockedAttachments"
              :workbench-contract="embedded"
              :show-workbench-internal="canManageWorkbench"
              :field-errors="contractFieldErrors"
              @update-field="updateFormField"
              @select-customer="selectFormCustomer"
              @update-contract-attachments="saveLockedContractAttachments"
            >
              <template #opportunity-binding>
                <CrmWorkbenchContractParties v-if="boardDirect" :record="draft" :editing="contractEditable && !saving && !submitting" @update-field="updateDirectField" />
                <div v-else-if="draft.opportunityId" class="border-b border-gray-50 py-2 md:col-span-2">
                  <div class="mb-1.5 flex items-center justify-between gap-3">
                    <p class="text-xs text-gray-400">绑定商机</p>
                    <span class="inline-flex shrink-0 items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-semibold text-slate-500"><LockKeyhole class="h-3 w-3" />已锁定</span>
                  </div>
                  <div class="flex min-h-10 items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-3 py-2">
                    <BriefcaseBusiness class="h-4 w-4 shrink-0 text-blue-600" />
                    <div class="min-w-0 flex-1">
                      <div class="truncate text-sm font-semibold text-slate-800" :title="draft.name || record.name">{{ draft.name || record.name || '-' }}</div>
                      <div v-if="draft.customerName || record.customerName" class="mt-0.5 truncate text-xs text-slate-500" :title="draft.customerName || record.customerName">{{ draft.customerName || record.customerName }}</div>
                    </div>
                    <span v-if="draft.opportunityId" class="shrink-0 font-mono text-[11px] text-slate-400">{{ draft.opportunityId }}</span>
                  </div>
                </div>
              </template>
            </CrmContractReviewForm>
          </template>
          <CrmContractSplitProducts
            v-else-if="contractWorkspaceTab === 'split' && editTarget"
            v-model="splitProductDraft"
            :contract-products="lockedContractProducts"
            :amount-uppercase="lockedContractAmountUppercase"
            :editing="splitEditing"
          />
        </div>

        <footer v-if="embedded && draft" class="workbench-editor-footer">
          <slot name="workbench-actions" :dirty="formChanged" :busy="isBusy()" :saving="saving"
            :editable="contractEditable" :can-edit="canEditContractDetails"
            :risk="() => riskDialog.showModal()" :output="openOutput" :save="save"
            :cancel="cancelContractEdit" :edit="() => { workbenchEditing = true }" />
          <p>合同预览与导出仅包含所选对外信息。内部毛利、审批记录和低价说明仅供有权限的人员在 CRM 内查看。</p>
        </footer>
        <div v-else class="z-10 flex shrink-0 flex-wrap items-center justify-center gap-2 border-t border-gray-100 bg-white px-6 py-3 shadow-[0_-4px_20px_-8px_rgba(0,0,0,0.05)]">
          <template v-if="contractWorkspaceTab === 'contract' && contractEditable">
            <button v-if="!embedded" type="button" class="inline-flex h-9 items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-5 py-1.5 text-[13px] font-bold text-gray-600 transition-all hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50" :disabled="!draft" @click="contractFormRef?.openPdfPreview?.()"><FileText class="h-3.5 w-3.5" />合同预览</button>
            <button type="button" class="h-9 rounded-lg bg-gray-100 px-5 py-1.5 text-[13px] font-bold text-gray-600 transition-all hover:bg-gray-200 disabled:opacity-50" :disabled="isBusy()" @click="embedded ? cancelContractEdit() : closeForm()">取消</button>
            <button type="button" class="inline-flex h-9 items-center gap-1.5 rounded-lg bg-blue-600 px-6 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300 disabled:shadow-none" :disabled="isBusy()" @click="save"><Loader2 v-if="saving" class="h-3.5 w-3.5 animate-spin" /><Save v-else class="h-3.5 w-3.5" />{{ saving ? '保存中...' : embedded ? '保存合同草稿' : '保存合同' }}</button>
            <button v-if="editTarget && !embedded" type="button" class="inline-flex h-9 items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-5 text-[13px] font-bold text-amber-700 transition-colors hover:bg-amber-100 disabled:cursor-not-allowed disabled:opacity-50" :disabled="saving" @click="lockContract"><Loader2 v-if="saving" class="h-3.5 w-3.5 animate-spin" /><LockKeyhole v-else class="h-3.5 w-3.5" />锁定</button>
          </template>
          <template v-else-if="!embedded && contractWorkspaceTab === 'contract' && editTarget">
            <button v-if="!embedded" type="button" class="inline-flex h-9 items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-5 py-1.5 text-[13px] font-bold text-gray-600 transition-all hover:bg-gray-50" @click="contractFormRef?.openPdfPreview?.()"><FileText class="h-3.5 w-3.5" />合同预览</button>
            <button type="button" class="h-9 rounded-lg bg-gray-100 px-5 py-1.5 text-[13px] font-bold text-gray-600 transition-all hover:bg-gray-200" @click="closeForm">关闭</button>
            <button v-if="canEdit && contractLocked && canUnlock" type="button" class="inline-flex h-9 items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-5 py-1.5 text-[13px] font-bold text-amber-700 transition-colors hover:bg-amber-100 disabled:cursor-not-allowed disabled:opacity-50" :disabled="saving" @click="unlockContract"><Loader2 v-if="saving" class="h-3.5 w-3.5 animate-spin" /><LockKeyhole v-else class="h-3.5 w-3.5" />解锁</button>
          </template>
          <template v-else-if="contractWorkspaceTab === 'split' && editTarget">
            <template v-if="splitEditing">
              <button type="button" class="h-9 rounded-lg bg-gray-100 px-5 py-1.5 text-[13px] font-bold text-gray-600 transition-all hover:bg-gray-200" :disabled="saving" @click="cancelSplitEdit">取消</button>
              <button type="button" class="inline-flex h-9 items-center gap-1.5 rounded-lg bg-blue-600 px-6 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300 disabled:shadow-none" :disabled="saving || !splitChanged" @click="saveSplitProducts"><Loader2 v-if="saving" class="h-3.5 w-3.5 animate-spin" /><Save v-else class="h-3.5 w-3.5" />{{ saving ? '保存中...' : '保存' }}</button>
            </template>
            <button v-else-if="canManageSplit" type="button" class="inline-flex h-9 items-center gap-1.5 rounded-lg bg-blue-600 px-6 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700" @click="startSplitEdit"><Pencil class="h-3.5 w-3.5" />编辑</button>
          </template>
        </div>

        <div v-if="deleteConfirmOpen" class="flex shrink-0 items-center justify-between border-t border-red-100 bg-red-50 px-5 py-2 text-xs text-red-700"><span>确定删除这份合同吗？</span><span class="flex gap-2"><button type="button" class="rounded border border-red-200 bg-white px-2 py-1" @click="deleteConfirmOpen = false">取消</button><button type="button" class="rounded bg-red-600 px-2 py-1 text-white" :disabled="deleting" @click="remove">{{ deleting ? '删除中...' : '确认删除' }}</button></span></div>
      </aside>
    </div>
  </Teleport>

  <dialog v-if="embedded" ref="riskDialog" data-crm-overlay-root
    class="workbench-contract-risk"
    aria-label="风险项校验">
    <header>
      <h3>风险项校验</h3>
      <button type="button" class="rounded border border-slate-300 px-2 py-1 text-xs" autofocus @click="riskDialog.close()">关闭</button>
    </header>
    <div class="workbench-contract-risk-body">
      <ul v-if="riskIssues.length">
        <li v-for="(issue, index) in riskIssues" :key="index">{{ issue }}</li>
      </ul>
      <p v-else>未发现需要补充的必填项或价格提醒。</p>
    </div>
  </dialog>

  <CrmContractOutput
    v-if="outputMode"
    v-model:sections="outputSections"
    v-model:format="outputFormat"
    :mode="outputMode"
    :payload="outputPayload"
    endpoint="/api/crm/workbench-contracts/output"
    @close="outputMode = ''"
  />

  <PlatformUnsavedChangesDialog v-if="embedded" :open="discardConfirmOpen"
    @cancel="discardConfirmOpen = false; pendingDiscardAction = ''" @confirm="discardFormChanges" />
  <Teleport v-else to="body">
    <div
      v-if="discardConfirmOpen"
      data-crm-overlay-root
      class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/55 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="discard-contract-title"
    >
      <section data-crm-overlay-content class="w-[min(420px,calc(100vw-32px))] rounded-lg border border-slate-200 bg-white p-5 shadow-2xl">
        <div class="flex items-start gap-3">
          <div class="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-amber-50 text-amber-600"><AlertTriangle class="h-5 w-5" /></div>
          <div class="min-w-0">
            <h3 id="discard-contract-title" class="text-sm font-bold text-slate-900">放弃未保存修改？</h3>
            <p class="mt-1.5 text-xs leading-5 text-slate-500">当前{{ pendingDiscardAction === 'cancel-split' ? '拆单' : '合同' }}还有未保存内容，确认后这些修改将被放弃。</p>
          </div>
        </div>
        <div class="mt-5 flex justify-end gap-2">
          <button type="button" class="h-9 rounded-md border border-slate-200 bg-white px-4 text-xs font-semibold text-slate-600 hover:bg-slate-50" @click="discardConfirmOpen = false; pendingDiscardAction = ''">继续编辑</button>
          <button type="button" class="h-9 rounded-md bg-red-600 px-4 text-xs font-semibold text-white hover:bg-red-700" @click="discardFormChanges">{{ pendingDiscardAction.startsWith('cancel-') ? '确认放弃' : '放弃并退出' }}</button>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.workbench-editor-header { display:flex; flex-wrap:wrap; align-items:center; gap:6px 9px; padding:7px 9px; border-bottom:1px solid #dbe4ef; background:#fff; }
.workbench-editor-header h3 { margin:0; font-size:14px; font-weight:700; }
.workbench-editor-party { max-width:100%; overflow:hidden; padding:2px 5px; border-radius:4px; color:#174aa7; background:#eaf1ff; font-weight:650; text-overflow:ellipsis; white-space:nowrap; }
.workbench-editor-state,.workbench-editor-header small,.workbench-editor-footer p { color:#52677f; font-size:11px; }
.workbench-editor-total { margin-inline-start:auto; white-space:nowrap; }
.workbench-editor-close { display:grid; place-items:center; width:26px; height:26px; border-radius:4px; color:#64748b; }
.workbench-editor-close:hover { background:#edf3f9; }
.workbench-editor-footer { display:grid; gap:5px; margin:0 8px 8px; padding:7px 9px; border:1px solid #dbe4ef; border-radius:6px; background:#fff; }
.workbench-editor-footer p { margin:0; }
.workbench-contract-risk { position:fixed; inset:0; margin:auto; padding:0; width:min(690px, calc(100vw - 22px)); max-height:88vh; overflow:auto; border:1px solid #dbe4ef; border-radius:8px; background:#fff; color:#1f2937; font-size:13px; }
.workbench-contract-risk::backdrop { background:#192c4673; }
.workbench-contract-risk header { position:sticky; top:0; display:flex; justify-content:space-between; align-items:center; padding:7px 11px; border-bottom:1px solid #dbe4ef; background:#f4f7fc; }
.workbench-contract-risk h3 { font-size:15px; font-weight:600; }
.workbench-contract-risk-body { padding:9px 11px; }
.workbench-contract-risk-body ul { display:grid; gap:4px; }
.workbench-contract-risk-body li { padding:5px 7px; border:1px solid #ebd5ca; border-radius:4px; color:#923728; background:#fff8f4; }
.workbench-contract-risk-body p { padding:1px 4px; border-radius:4px; color:#116345; background:#dcf5e9; }
[data-ai-component="crm-contract-detail-stage-body"] :deep(.sales-order-detail-secondary-tabs) {
  position: sticky;
  top: 0;
  z-index: 40;
  margin-inline: -1.5rem;
  padding-inline: 1.5rem;
  background: #fff;
}
</style>
