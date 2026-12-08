<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import {
  CalendarDays,
  Check,
  CheckCircle2,
  ClipboardList,
  Link2,
  Loader2,
  Paperclip,
  Pencil,
  Plus,
  ReceiptText,
  RefreshCw,
  Save,
  Target,
  Trash2,
  Upload,
  WalletCards,
  X,
} from '@lucide/vue';
import {
  createCrmPaymentRecord,
  createCrmInvoiceApplication,
  issueCrmInvoiceApplication,
  loadCompanyEntities,
  loadCrmContracts,
  loadCrmInvoiceApplications,
  loadCrmPaymentRecords,
  loadCustomer,
  loadCustomers,
  saveCustomer,
  updateCrmInvoiceApplication,
  updateCrmPaymentRecord,
  uploadCrmInvoiceApplicationAttachment,
  uploadCrmPaymentRecordAttachment,
} from './crm-api_web.js';
import CrmContractList from './CrmContractList_web.vue';
import CrmSearchableSelect from './CrmSearchableSelect.vue';
import { readWorkspaceUrlPage, readWorkspaceUrlParam, replaceWorkspaceUrlParams } from '@/utils/workspaceUrlState';
import { useDialogFocus } from '@/composables/useDialogFocus';

const props = defineProps({
  crmPermission: { type: Object, default: () => ({}) },
  drawerOnly: { type: Boolean, default: false },
  financeKind: {
    type: String,
    default: 'invoice',
    validator: value => ['payment', 'invoice'].includes(value),
  },
});
const emit = defineEmits(["closed", "finance-request", "saved"]);

const isPayment = props.financeKind === 'payment';
const financeNoun = isPayment ? '收款' : '开票';
const stages = isPayment ? ['已收款'] : ['申请开票', '已开票'];
const stageDisplayNames = isPayment ? stages : ['待开票', '已开票'];
const completedStage = isPayment ? stages[0] : stages[1];
const financeViews = [
  { key: 'pending', label: isPayment ? '待收款' : '待开票', icon: WalletCards },
  { key: 'completed', label: isPayment ? '已收款' : '已开票', icon: CheckCircle2 },
  { key: 'ledger', label: `${financeNoun}流水`, icon: ClipboardList },
];
const recordTypes = isPayment
  ? ['银行转账', '现金', '承兑汇票', '支付宝/微信']
  : ['增值税专用发票', '增值税普通发票', '电子发票'];
const loadFinanceRecords = isPayment ? loadCrmPaymentRecords : loadCrmInvoiceApplications;
const createFinanceRecord = isPayment ? createCrmPaymentRecord : createCrmInvoiceApplication;
const updateFinanceRecord = isPayment ? updateCrmPaymentRecord : updateCrmInvoiceApplication;
const businessFields = [
  { key: 'fullName', label: '客户全称' },
  { key: 'taxNumber', label: '税号' },
  { key: 'bankName', label: '开户行' },
  { key: 'bankAccount', label: '账号' },
  { key: 'address', label: '地址', multiline: true },
  { key: 'phone', label: '电话' },
];
const companyDisplayFields = [
  { key: 'companyName', label: '公司名称' },
  { key: 'taxNumber', label: '税号' },
  { key: 'bankName', label: '开户行' },
  { key: 'bankAccount', label: '账号' },
  { key: 'address', label: '地址', multiline: true },
  { key: 'phone', label: '电话' },
];

const applications = ref([]);
const contracts = ref([]);
const companyEntities = ref([]);
const loading = ref(false);
const saving = ref(false);
const deleting = ref(false);
const uploading = ref(false);
const loadError = ref('');
const drawerError = ref('');
const activeView = ref('pending');
const invoiceListPage = ref(1);
const contractDetailRef = ref(null);
const invoiceListFilters = reactive({
  customer: '',
  company: '',
  invoice: '',
});
const drawerOpen = ref(false);
const selectedApplication = ref(null);
const detailEditing = ref(false);
const discardConfirmOpen = ref(false);
const deleteConfirmOpen = ref(false);
const issueDialogOpen = ref(false);
const issueInvoiceNumber = ref('');
const issueFile = ref(null);
const issueSubmitting = ref(false);
const issueError = ref('');
const issueFileInput = ref(null);
const issueDragActive = ref(false);
const issueDialogRef = ref(null);
const drawerDialogRef = ref(null);
const discardDialogRef = ref(null);
const deleteDialogRef = ref(null);
const pendingDiscardAction = ref('');
const originalForm = ref(null);
const customerRows = ref([]);
const customerFocused = ref(false);
const customerSearch = ref('');
const customerLoading = ref(false);
const customerActiveIndex = ref(0);
const customerBusinessInfoEditing = ref(false);
const customerBusinessInfoSaving = ref(false);
const customerBusinessInfoError = ref('');
const attachmentInput = ref(null);
const attachmentDragActive = ref(false);
const contractPickerOpen = ref(false);
const contractPickerSelectedIds = ref([]);
const contractPickerTriggerRef = ref(null);
const contractPickerDialogRef = ref(null);
let customerSearchTimer = null;
let customerRequestSequence = 0;
let invoiceListDragState = null;
let attachmentDragDepth = 0;
let issueDragDepth = 0;
let workspaceMounted = false;
let restoringWorkspaceState = false;

const { handleKeydown: handleFinanceDrawerKeydown } = useDialogFocus(drawerDialogRef, {
  open: drawerOpen,
  initialSelector: '[data-dialog-close]',
  fallbackFocusSelector: () => props.drawerOnly
    ? `#order-${props.financeKind}-ledger-title`
    : `#${props.financeKind}-view-tab-${activeView.value}`,
  onEscape: requestClose,
  lockScroll: true,
});
const { handleKeydown: handleDiscardDialogKeydown } = useDialogFocus(discardDialogRef, {
  open: discardConfirmOpen,
  initialSelector: '[data-discard-cancel]',
  onEscape: closeDiscardConfirm,
});
const { handleKeydown: handleDeleteDialogKeydown } = useDialogFocus(deleteDialogRef, {
  open: deleteConfirmOpen,
  initialSelector: '[data-delete-cancel]',
  fallbackFocusSelector: () => `#${props.financeKind}-delete-trigger`,
  onEscape: closeDeleteConfirm,
});
const { handleKeydown: handleContractPickerDialogKeydown } = useDialogFocus(contractPickerDialogRef, {
  open: contractPickerOpen,
  initialSelector: '[data-contract-picker-option]:not(:disabled)',
  fallbackFocusSelector: () => `#${props.financeKind}-contract-picker-trigger`,
  onEscape: closeContractPicker,
});
const { handleKeydown: handleIssueDialogKeydown } = useDialogFocus(issueDialogRef, {
  open: issueDialogOpen,
  initialSelector: '[data-issue-dialog-close]',
  fallbackFocusSelector: '#invoice-issue-dialog-trigger',
  onEscape: closeIssueDialog,
});

const emptyBusinessInfo = () => Object.fromEntries(businessFields.map(field => [field.key, '']));
const emptyForm = () => ({
  customerId: '',
  customerName: '',
  customerBusinessInfo: emptyBusinessInfo(),
  companyEntityId: '',
  companyName: '',
  contractItems: [],
  nonContractAmount: '',
  recordType: recordTypes[0],
  note: '',
  directComplete: isPayment,
  referenceNumber: '',
  recordDate: isPayment ? today() : '',
  attachment: null,
});
const form = reactive(emptyForm());
const customerBusinessInfoDraft = ref(emptyBusinessInfo());

function clone(value) {
  if (!value || typeof value !== 'object') return value;
  try { return structuredClone(value); } catch { return JSON.parse(JSON.stringify(value)); }
}

const formChanged = computed(() => Boolean(
  drawerOpen.value
  && originalForm.value
  && (
    JSON.stringify(form) !== JSON.stringify(originalForm.value)
    || (customerBusinessInfoEditing.value
      && JSON.stringify(customerBusinessInfoDraft.value) !== JSON.stringify(form.customerBusinessInfo))
  ),
));
const isEditing = computed(() => !selectedApplication.value || detailEditing.value);
const canCreate = computed(() => Boolean(props.crmPermission?.canAccessCrm ?? true));
const visibleApplications = computed(() => applications.value.filter(item => {
  const customer = invoiceListFilters.customer.trim().toLowerCase();
  const company = invoiceListFilters.company.trim().toLowerCase();
  const invoice = invoiceListFilters.invoice.trim().toLowerCase();
  if (customer && ![item.customerName, item.customerFullName]
    .some(value => String(value || '').toLowerCase().includes(customer))) return false;
  if (company && !String(item.companyName || '').toLowerCase().includes(company)) return false;
  if (invoice && ![
    isPayment ? item.paymentNumber : item.invoiceNumber,
    isPayment ? item.paymentDate : item.invoiceDate,
    formatTime(item.createdAt),
  ]
    .some(value => String(value || '').toLowerCase().includes(invoice))) return false;
  return true;
}));
const activeApplications = computed(() => applications.value.filter(item => String(item.status || '') !== '已作废'));
const invoiceListActiveFilterCount = computed(() => Object.values(invoiceListFilters).filter(value => String(value || '').trim()).length);
const customerSuggestions = computed(() => customerRows.value.slice(0, 40));
const companySelectOptions = computed(() => companyEntities.value
  .map(entity => ({
    value: String(entity?.id || ''),
    label: String(entity?.companyName || '').trim(),
    searchText: [entity?.taxNumber, entity?.category].filter(Boolean).join(' '),
  }))
  .filter(option => option.value && option.label));
const selectedCustomer = computed(() => form.customerId
  ? { id: form.customerId, name: form.customerName, fullName: form.customerBusinessInfo.fullName }
  : null);
const selectedCompanyEntity = computed(() => companyEntities.value.find(item => String(item.id) === String(form.companyEntityId)) || null);
const companySelectValue = computed(() => {
  if (form.companyEntityId) return String(form.companyEntityId);
  const match = companyEntities.value.find(item => String(item.companyName || '').trim() === String(form.companyName || '').trim());
  return match ? String(match.id) : '';
});
const drawerStageIndex = computed(() => (isPayment ? 0 : (form.directComplete ? 1 : 0)));
const drawerTitle = computed(() => form.customerName || (selectedApplication.value ? `${financeNoun}详情` : `新增${financeNoun}`));
const drawerDialogLabel = computed(() => {
  const action = selectedApplication.value ? `${financeNoun}详情` : `新增${financeNoun}`;
  return form.customerName ? `${form.customerName} · ${action}` : action;
});
const drawerSubtitle = computed(() => {
  if (isPayment) {
    if (!selectedApplication.value) return '新增收款登记';
    return form.referenceNumber ? `收款记录 · ${form.referenceNumber}` : '收款详情';
  }
  if (form.directComplete) return form.referenceNumber ? `${financeNoun}登记 · ${form.referenceNumber}` : stageDisplayNames[1];
  return selectedApplication.value ? stageDisplayNames[0] : `新增${financeNoun}登记`;
});
function contractDateValue(contract) {
  return String(contract?.signingDate || contract?.contractSigningDate || contract?.createdAt || '').trim();
}
const customerContracts = computed(() => contracts.value
  .filter(item => String(item.customerId || '') === String(form.customerId || ''))
  .sort((left, right) => contractDateValue(right).localeCompare(contractDateValue(left), 'zh-CN')));
const contractPickerSelectedIdSet = computed(() => new Set(contractPickerSelectedIds.value));
const formTotal = computed(() => form.contractItems.reduce((sum, item) => sum + moneyNumber(item.amount), 0) + moneyNumber(form.nonContractAmount));

function moneyNumber(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : 0;
}
function money(value) {
  return `¥${moneyNumber(value).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
function text(value) { return String(value ?? '').trim() || '-'; }
function contractDateLabel(contract) {
  const value = contractDateValue(contract);
  if (!value) return '未填写日期';
  return /^\d{4}-\d{2}-\d{2}/.test(value) ? value.slice(0, 10) : value;
}
function stageLabelLines(stage) { return String(stage || '').match(/.{1,2}/g) || []; }
function today() {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}
function businessInfoFromCustomer(customer) {
  return {
    // The customer's display name and invoicing legal name are separate CRM
    // fields. Do not use the display name as a fallback for the legal name.
    fullName: String(customer?.fullName || '').trim(),
    taxNumber: String(customer?.taxNumber || '').trim(),
    bankName: String(customer?.bankName || '').trim(),
    bankAccount: String(customer?.bankAccount || '').trim(),
    address: String(customer?.businessAddress || '').trim(),
    phone: String(customer?.businessPhone || '').trim(),
  };
}
function displayCustomer(customer) {
  return String(customer?.shortName || customer?.name || customer?.customerName || '').trim();
}
function legacyContractFinanceTotals(contract) {
  let completed = 0;
  let pending = 0;
  const legacyRecords = contract?.contractDetails?.finance?.[isPayment ? 'payments' : 'invoices']
    || contract?.details?.finance?.[isPayment ? 'payments' : 'invoices']
    || [];
  legacyRecords.forEach(record => {
    if (['已作废', '作废', 'void', 'cancelled', 'canceled'].includes(String(record?.status || '').trim())) return;
    const amount = moneyNumber(record?.amount);
    const status = String(record?.status || '').trim();
    if (isPayment) {
      if (['已完成', '已收款', '商务确认', 'confirmed', 'completed'].includes(status)) completed += amount;
      else pending += amount;
      return;
    }
    if (['申请开票', '待财务开票', '待商务交接', 'pending'].includes(status)) pending += amount;
    else completed += amount;
  });
  return { completed, pending };
}
function contractFinanceTotals(contract, excludeId = '') {
  const totals = legacyContractFinanceTotals(contract);
  applications.value.forEach(item => {
    if (String(item.id) === String(excludeId) || String(item.status) === '已作废') return;
    const line = (item.contractItems || item.contracts || []).find(row => String(row.contractId) === String(contract?.id));
    if (!line) return;
    if (String(item.status) === completedStage) totals.completed += moneyNumber(line.amount);
    else totals.pending += moneyNumber(line.amount);
  });
  return totals;
}
function summaryFromTotals(contract, totals) {
  const total = moneyNumber(contract?.contractAmount);
  const history = moneyNumber(totals?.completed);
  const pending = moneyNumber(totals?.pending);
  const outstanding = Math.max(0, total - history);
  return {
    total,
    history,
    pending,
    outstanding,
    remaining: Math.max(0, total - history - pending),
    ratio: total > 0 ? Math.min(100, Math.max(0, history / total * 100)) : 0,
    fullyCompleted: total > 0 && outstanding < 0.005,
  };
}
function contractSummary(contract, excludeId = selectedApplication.value?.id || '') {
  return summaryFromTotals(contract, contractFinanceTotals(contract, excludeId));
}
function contractFinanceStatus(summary) {
  if (summary.fullyCompleted) return isPayment ? '已收完' : '已开完';
  if (summary.history > 0) return isPayment ? '部分收款' : '部分开票';
  if (!isPayment && summary.pending > 0) return '申请中';
  return isPayment ? '待收款' : '待开票';
}
const financeContractRows = computed(() => {
  const totalsByContract = new Map();
  const latestByContract = new Map();
  activeApplications.value.forEach(record => {
    const completed = String(record.status || '') === completedStage;
    const recordTime = String(
      (isPayment ? record.paymentDate : record.invoiceDate)
      || record.updatedAt
      || record.createdAt
      || '',
    );
    (record.contractItems || record.contracts || []).forEach(line => {
      const contractId = String(line?.contractId || '').trim();
      if (!contractId) return;
      const totals = totalsByContract.get(contractId) || { completed: 0, pending: 0 };
      totals[completed ? 'completed' : 'pending'] += moneyNumber(line.amount);
      totalsByContract.set(contractId, totals);
      const latest = latestByContract.get(contractId);
      if (!latest || recordTime.localeCompare(latest.time) > 0) latestByContract.set(contractId, { time: recordTime, record });
    });
  });
  return contracts.value.map(contract => {
    const contractId = String(contract.id || '');
    const legacy = legacyContractFinanceTotals(contract);
    const current = totalsByContract.get(contractId) || { completed: 0, pending: 0 };
    const summary = summaryFromTotals(contract, {
      completed: legacy.completed + current.completed,
      pending: legacy.pending + current.pending,
    });
    const latest = latestByContract.get(contractId);
    return {
      ...contract,
      ...summary,
      financeStatus: contractFinanceStatus(summary),
      latestRecordAt: latest?.time || '',
      latestRecord: latest?.record || null,
      canRegister: summary.remaining >= 0.005,
    };
  });
});
const pendingContracts = computed(() => financeContractRows.value.filter(contract => !contract.fullyCompleted));
const completedContracts = computed(() => financeContractRows.value.filter(contract => contract.fullyCompleted));
const visibleContractRows = computed(() => {
  const source = activeView.value === 'completed' ? completedContracts.value : pendingContracts.value;
  const customer = invoiceListFilters.customer.trim().toLowerCase();
  const company = invoiceListFilters.company.trim().toLowerCase();
  const contractKeyword = invoiceListFilters.invoice.trim().toLowerCase();
  return source.filter(item => {
    if (customer && ![item.customerName, item.customerFullName]
      .some(value => String(value || '').toLowerCase().includes(customer))) return false;
    if (company && ![item.signingCompany, item.sellerName]
      .some(value => String(value || '').toLowerCase().includes(company))) return false;
    if (contractKeyword && ![item.contractNo, item.name, item.opportunityName]
      .some(value => String(value || '').toLowerCase().includes(contractKeyword))) return false;
    return true;
  });
});
const visibleRows = computed(() => activeView.value === 'ledger' ? visibleApplications.value : visibleContractRows.value);
const viewCounts = computed(() => ({
  pending: pendingContracts.value.length,
  completed: completedContracts.value.length,
  ledger: applications.value.length,
}));
const activeViewTitle = computed(() => financeViews.find(view => view.key === activeView.value)?.label || financeNoun);
const activeViewDescription = computed(() => {
  if (activeView.value === 'ledger') return `每一笔${financeNoun}独立留痕，可打开查看、编辑和处理附件`;
  if (activeView.value === 'completed') return `合同金额已全部${isPayment ? '收回' : '开票'}的合同，可打开查看合同详情`;
  return isPayment
    ? '包含未收款和部分收款合同，可从操作列登记本次收款'
    : '包含未开票、申请中和部分开票合同，可从操作列登记本次开票';
});
const invoiceListTotalPages = computed(() => Math.max(1, Math.ceil(visibleRows.value.length / 20)));
const invoiceListSafePage = computed(() => Math.min(invoiceListPage.value, invoiceListTotalPages.value));
const invoiceListPaged = computed(() => visibleRows.value.slice((invoiceListSafePage.value - 1) * 20, invoiceListSafePage.value * 20));
function contractCompletedRatio(contract) {
  const summary = contractSummary(contract);
  if (summary.total <= 0) return '0.00%';
  return `${Math.max(0, (summary.history / summary.total) * 100).toFixed(2)}%`;
}
function lineAllowedAmount(line) {
  return moneyNumber(line?.remainingAmount);
}
function normalizeLine(line) {
  const contract = contracts.value.find(item => String(item.id) === String(line?.contractId));
  const summary = contractSummary(contract);
  const amount = line?.amount ?? '';
  return {
    contractId: String(line?.contractId || ''),
    contractName: String(line?.contractName || contract?.name || ''),
    contractNo: String(line?.contractNo || contract?.contractNo || ''),
    contractAmount: moneyNumber(line?.contractAmount ?? summary.total),
    historicalCompletedAmount: moneyNumber(
      line?.historicalCompletedAmount
      ?? line?.historicalReceivedAmount
      ?? line?.historicalInvoicedAmount
      ?? summary.history,
    ),
    pendingAmount: moneyNumber(line?.pendingAmount ?? summary.pending),
    remainingAmount: moneyNumber(line?.remainingAmount ?? summary.remaining),
    amount,
  };
}

async function loadRows() {
  loading.value = true;
  loadError.value = '';
  try {
    const [financeData, entityData, contractData] = await Promise.all([
      loadAllFinanceRecords(),
      loadCompanyEntities(),
      loadAllContracts(),
    ]);
    applications.value = Array.isArray(financeData?.items) ? financeData.items : [];
    companyEntities.value = Array.isArray(entityData) ? entityData : [];
    contracts.value = contractData;
    return true;
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : `${financeNoun}管理加载失败`;
    return false;
  } finally {
    loading.value = false;
  }
}
async function loadAllFinanceRecords() {
  const first = await loadFinanceRecords({ page: 1, pageSize: 100 });
  const rows = [...(first.items || [])];
  const pages = Math.min(Number(first.totalPages || 1), 1000);
  for (let page = 2; page <= pages; page += 1) {
    const response = await loadFinanceRecords({ page, pageSize: 100 });
    rows.push(...(response.items || []));
  }
  return { items: rows, total: rows.length };
}
async function loadAllContracts() {
  const first = await loadCrmContracts({ page: 1, pageSize: 100 });
  const rows = [...(first.items || [])];
  const pages = Math.min(Number(first.totalPages || 1), 1000);
  for (let page = 2; page <= pages; page += 1) {
    const response = await loadCrmContracts({ page, pageSize: 100 });
    rows.push(...(response.items || []));
  }
  return rows;
}

async function searchCustomers() {
  const sequence = ++customerRequestSequence;
  customerLoading.value = true;
  try {
    const data = await loadCustomers({ reference: 1, q: customerSearch.value.trim(), limit: 40, includeMeta: 0 });
    if (sequence !== customerRequestSequence) return;
    customerRows.value = Array.isArray(data.customers) ? data.customers.filter(item => !item.deleted) : [];
  } catch (error) {
    if (sequence === customerRequestSequence) drawerError.value = error instanceof Error ? error.message : '客户搜索失败';
  } finally {
    if (sequence === customerRequestSequence) customerLoading.value = false;
  }
}
function openCustomerPicker() {
  if (!isEditing.value) return;
  customerFocused.value = true;
  customerSearch.value = '';
  customerActiveIndex.value = 0;
  customerRows.value = [];
  searchCustomers();
}
function updateCustomerSearch(value) {
  customerFocused.value = true;
  customerSearch.value = value;
  customerActiveIndex.value = 0;
  window.clearTimeout(customerSearchTimer);
  customerSearchTimer = window.setTimeout(searchCustomers, 180);
}
function closeCustomerPicker() {
  customerFocused.value = false;
  customerSearch.value = '';
  customerActiveIndex.value = 0;
}
function syncCustomerBusinessInfoDraft() {
  customerBusinessInfoDraft.value = clone(form.customerBusinessInfo) || emptyBusinessInfo();
}
function beginCustomerBusinessInfoEdit() {
  if (!isEditing.value || !form.customerId) return;
  customerBusinessInfoError.value = '';
  syncCustomerBusinessInfoDraft();
  customerBusinessInfoEditing.value = true;
}
function updateCustomerBusinessInfoDraft(key, value) {
  if (!customerBusinessInfoEditing.value) return;
  customerBusinessInfoDraft.value[key] = String(value ?? '');
}
function cancelCustomerBusinessInfoEdit() {
  syncCustomerBusinessInfoDraft();
  customerBusinessInfoEditing.value = false;
  customerBusinessInfoError.value = '';
}
async function saveCustomerBusinessInfo() {
  if (!customerBusinessInfoEditing.value || customerBusinessInfoSaving.value) return false;
  const customerId = String(form.customerId || '').trim();
  if (!customerId) return false;
  customerBusinessInfoSaving.value = true;
  customerBusinessInfoError.value = '';
  try {
    const current = await loadCustomer(customerId);
    if (!current?.id) throw new Error('客户不存在或已被删除');
    const info = Object.assign(emptyBusinessInfo(), clone(customerBusinessInfoDraft.value));
    const saved = await saveCustomer({
      ...current,
      id: customerId,
      isNew: false,
      businessInfoOnly: true,
      fullName: info.fullName,
      taxNumber: info.taxNumber,
      bankName: info.bankName,
      bankAccount: info.bankAccount,
      businessAddress: info.address,
      businessPhone: info.phone,
    });
    if (!saved?.id) throw new Error('客户工商信息保存失败');
    form.customerBusinessInfo = businessInfoFromCustomer(saved);
    customerRows.value = customerRows.value.map(row => String(row.id) === customerId ? { ...row, ...saved } : row);
    customerBusinessInfoDraft.value = clone(form.customerBusinessInfo);
    customerBusinessInfoEditing.value = false;
    drawerError.value = '';
    return true;
  } catch (error) {
    customerBusinessInfoError.value = error instanceof Error ? error.message : '客户工商信息保存失败';
    return false;
  } finally {
    customerBusinessInfoSaving.value = false;
  }
}
function onCustomerBlur() {
  window.setTimeout(() => {
    if (!document.activeElement?.closest('[data-customer-picker]')) closeCustomerPicker();
  }, 0);
}
function onCustomerKeydown(event) {
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault();
    if (!customerFocused.value) openCustomerPicker();
    const total = customerSuggestions.value.length;
    if (!total) return;
    customerActiveIndex.value = (customerActiveIndex.value + (event.key === 'ArrowDown' ? 1 : -1) + total) % total;
  } else if (event.key === 'Enter') {
    event.preventDefault();
    selectCustomer(customerSuggestions.value[customerActiveIndex.value]);
  } else if (event.key === 'Escape') {
    event.preventDefault();
    closeCustomerPicker();
  }
}
function selectCustomer(customer) {
  if (!isEditing.value || !customer?.id) return;
  form.customerId = String(customer.id);
  form.customerName = displayCustomer(customer);
  form.customerBusinessInfo = businessInfoFromCustomer(customer);
  syncCustomerBusinessInfoDraft();
  customerBusinessInfoEditing.value = false;
  customerBusinessInfoError.value = '';
  form.contractItems = [];
  form.nonContractAmount = '';
  drawerError.value = '';
  closeCustomerPicker();
}
function clearCustomer() {
  if (!isEditing.value) return;
  form.customerId = '';
  form.customerName = '';
  form.customerBusinessInfo = emptyBusinessInfo();
  syncCustomerBusinessInfoDraft();
  customerBusinessInfoEditing.value = false;
  customerBusinessInfoError.value = '';
  form.contractItems = [];
  form.nonContractAmount = '';
  closeCustomerPicker();
}
function selectDrawerStage(index) {
  if (isPayment || !isEditing.value) return;
  form.directComplete = Number(index) === 1;
  drawerError.value = '';
}
function chooseCompanyValue(value) {
  if (!isEditing.value) return;
  const entity = companyEntities.value.find(item => String(item.id) === String(value));
  if (!entity) return;
  form.companyEntityId = String(entity.id);
  form.companyName = String(entity.companyName || '').trim();
}
function removeContractLine(index) {
  if (!isEditing.value) return;
  form.contractItems.splice(index, 1);
}
function openContractPicker() {
  if (!isEditing.value) return;
  if (!form.customerId) {
    drawerError.value = '请先选择客户';
    return;
  }
  contractPickerSelectedIds.value = form.contractItems.map(line => String(line.contractId || '')).filter(Boolean);
  contractPickerOpen.value = true;
  drawerError.value = '';
}
function closeContractPicker() {
  contractPickerOpen.value = false;
  contractPickerSelectedIds.value = [];
}
function toggleContractPickerSelection(contract) {
  if (!contract?.id) return;
  const contractId = String(contract.id);
  const index = contractPickerSelectedIds.value.indexOf(contractId);
  if (index >= 0) {
    contractPickerSelectedIds.value.splice(index, 1);
    return;
  }
  const summary = contractSummary(contract);
  if (summary.remaining <= 0) return;
  contractPickerSelectedIds.value.push(contractId);
}
function confirmContractBinding() {
  const selectedIds = new Set(contractPickerSelectedIds.value);
  const existingLines = new Map(form.contractItems.map(line => [String(line.contractId || ''), line]));
  const nextLines = customerContracts.value
    .filter(contract => selectedIds.has(String(contract.id)))
    .map(contract => existingLines.get(String(contract.id)) || normalizeLine({ contractId: contract.id, amount: '' }));
  contractPickerSelectedIds.value.forEach(contractId => {
    if (!nextLines.some(line => String(line.contractId) === contractId) && existingLines.has(contractId)) {
      nextLines.push(existingLines.get(contractId));
    }
  });
  form.contractItems = nextLines;
  drawerError.value = '';
  closeContractPicker();
}
function resetFormFromApplication(item) {
  const application = item || {};
  const info = application.customerBusinessInfo || {};
  Object.assign(form, emptyForm(), {
    customerId: String(application.customerId || ''),
    customerName: String(application.customerName || application.customerShortName || ''),
    customerBusinessInfo: Object.assign(emptyBusinessInfo(), info),
    companyEntityId: String(application.companyEntityId || ''),
    companyName: String(application.companyName || ''),
    contractItems: (application.contractItems || application.contracts || []).map(normalizeLine),
    nonContractAmount: application.nonContractAmount ?? '',
    recordType: (isPayment ? application.paymentMethod : application.invoiceType) || recordTypes[0],
    note: application.note || '',
    directComplete: isPayment || String(application.status || '') === completedStage,
    referenceNumber: (isPayment ? application.paymentNumber : application.invoiceNumber) || '',
    recordDate: (isPayment ? application.paymentDate : application.invoiceDate) || (isPayment && !item ? today() : ''),
    attachment: application.attachment || null,
  });
  syncCustomerBusinessInfoDraft();
  customerBusinessInfoEditing.value = false;
  customerBusinessInfoError.value = '';
}
function openCreate(contract = null) {
  if (!canCreate.value) return;
  selectedApplication.value = null;
  detailEditing.value = true;
  resetFormFromApplication(null);
  if (contract?.id) {
    form.customerId = String(contract.customerId || '');
    form.customerName = String(contract.customerName || contract.customerShortName || contract.customerFullName || '');
    form.customerBusinessInfo = Object.assign(emptyBusinessInfo(), clone(contract.customerBusinessInfo || {}));
    if (!form.customerBusinessInfo.fullName) {
      form.customerBusinessInfo.fullName = String(contract.customerFullName || '').trim();
    }
    form.contractItems = [normalizeLine({ contractId: contract.id, amount: '' })];
    const companyEntityId = String(contract.companyEntityId || '').trim();
    const signingCompany = String(contract.sellerName || contract.signingCompany || '').trim();
    const company = companyEntities.value.find(item => (
      (companyEntityId && String(item.id || '') === companyEntityId)
      || String(item.companyName || '').trim() === signingCompany
    ));
    if (company) {
      form.companyEntityId = String(company.id || '');
      form.companyName = String(company.companyName || '');
    } else if (companyEntityId) {
      form.companyEntityId = companyEntityId;
      form.companyName = signingCompany;
    }
    syncCustomerBusinessInfoDraft();
  }
  originalForm.value = clone(form);
  drawerError.value = '';
  deleteConfirmOpen.value = false;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
  drawerOpen.value = true;
}

async function prepareFinanceDrawer() {
  const loaded = await loadRows();
  if (!loaded) throw new Error(loadError.value || `${financeNoun}页面加载失败`);
}

async function openCreateForContract(contract) {
  if (!canCreate.value) throw new Error(`当前账号无登记${financeNoun}权限`);
  const requestedId = String(contract?.id || contract?.contractId || '').trim();
  if (!requestedId) throw new Error('当前订单缺少订单标识');
  await prepareFinanceDrawer();
  const loadedContract = contracts.value.find(item => (
    String(item?.id || item?.contractId || '') === requestedId
  ));
  const target = { ...(loadedContract || {}), ...(contract || {}), id: requestedId };
  if (contractSummary(target).remaining < 0.005) {
    throw new Error(`当前订单暂无可${isPayment ? '收款' : '开票'}余额`);
  }
  openCreate(target);
  return true;
}

async function openDetailForRecord(record) {
  const requestedId = String(record?.id || record?.applicationId || record?.recordId || '').trim();
  if (!requestedId) throw new Error(`${financeNoun}记录缺少标识`);
  await prepareFinanceDrawer();
  const loadedRecord = applications.value.find(item => (
    String(item?.id || item?.applicationId || item?.recordId || '') === requestedId
  ));
  openDetail(loadedRecord || record);
  return true;
}
function openDetail(item) {
  selectedApplication.value = item;
  detailEditing.value = false;
  resetFormFromApplication(item);
  originalForm.value = clone(form);
  drawerError.value = '';
  deleteConfirmOpen.value = false;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
  drawerOpen.value = true;
}
function startEdit() {
  if (!selectedApplication.value?.canEdit) return;
  detailEditing.value = true;
  originalForm.value = clone(form);
  drawerError.value = '';
  deleteConfirmOpen.value = false;
  discardConfirmOpen.value = false;
}
function cancelEdit() {
  if (!selectedApplication.value) {
    if (formChanged.value) {
      pendingDiscardAction.value = 'close';
      discardConfirmOpen.value = true;
      return;
    }
    closeDrawer();
    return;
  }
  if (formChanged.value) {
    pendingDiscardAction.value = 'cancel-edit';
    discardConfirmOpen.value = true;
    return;
  }
  resetFormFromApplication(selectedApplication.value);
  originalForm.value = clone(form);
  detailEditing.value = false;
  drawerError.value = '';
}
function requestClose() {
  if (formChanged.value) { pendingDiscardAction.value = 'close'; discardConfirmOpen.value = true; return; }
  closeDrawer();
}
function closeDiscardConfirm() {
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
}
function closeDeleteConfirm() {
  if (deleting.value) return;
  deleteConfirmOpen.value = false;
}
function closeDrawer() {
  const wasOpen = drawerOpen.value;
  contractPickerOpen.value = false;
  contractPickerSelectedIds.value = [];
  closeIssueDialog();
  drawerOpen.value = false;
  selectedApplication.value = null;
  detailEditing.value = false;
  originalForm.value = null;
  pendingDiscardAction.value = '';
  discardConfirmOpen.value = false;
  deleteConfirmOpen.value = false;
  drawerError.value = '';
  customerBusinessInfoEditing.value = false;
  customerBusinessInfoSaving.value = false;
  customerBusinessInfoError.value = '';
  customerBusinessInfoDraft.value = emptyBusinessInfo();
  attachmentDragDepth = 0;
  attachmentDragActive.value = false;
  closeCustomerPicker();
  if (wasOpen) emit('closed');
}
function discardAndClose() {
  const action = pendingDiscardAction.value;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
  if (action === 'cancel-edit' && selectedApplication.value && detailEditing.value) {
    resetFormFromApplication(selectedApplication.value);
    originalForm.value = clone(form);
    detailEditing.value = false;
    drawerError.value = '';
    return;
  }
  closeDrawer();
}
function customerHasAllBusinessInfo() {
  return businessFields.every(field => String(form.customerBusinessInfo[field.key] || '').trim());
}
function validate() {
  if (!form.customerId) return '请选择客户';
  if (!form.customerBusinessInfo.fullName) return '请补全客户全称';
  if (!form.companyEntityId) return '请选择我司主体';
  if (!form.contractItems.length && moneyNumber(form.nonContractAmount) <= 0) return `请输入合同${financeNoun}金额或非合同${financeNoun}金额`;
  for (const line of form.contractItems) {
    if (!line.contractId) return '请选择合同';
    const contract = customerContracts.value.find(item => String(item.id) === String(line.contractId));
    const current = moneyNumber(line.amount);
    if (current <= 0) return `请输入合同「${line.contractName || contract?.name || ''}」的${financeNoun}金额`;
    if (current > lineAllowedAmount(line) + 0.005) {
      return `合同「${line.contractName || contract?.name || ''}」可${isPayment ? '收' : '开票'}余额不足`;
    }
  }
  if (formTotal.value <= 0) return `${financeNoun}金额必须大于0`;
  if (!isPayment && !selectedApplication.value && form.directComplete) {
    const attachmentError = invoiceFileError(form.attachment);
    if (attachmentError) return attachmentError;
  }
  const duplicate = !isPayment && applications.value.find(item => {
    if (String(item.id) === String(selectedApplication.value?.id) || String(item.status) !== stages[0]) return false;
    if (String(item.customerId) !== String(form.customerId)) return false;
    const left = (item.contractItems || []).map(line => `${line.contractId}:${Number(line.amount || 0).toFixed(2)}`).sort().join('|');
    const right = form.contractItems.map(line => `${line.contractId}:${Number(line.amount || 0).toFixed(2)}`).sort().join('|');
    return left === right && Number(item.nonContractAmount || 0).toFixed(2) === Number(form.nonContractAmount || 0).toFixed(2);
  });
  if (duplicate) return `该客户已有相同金额的待确认${financeNoun}记录，请先处理原记录`;
  return '';
}
function payload() {
  const result = {
    customerId: form.customerId,
    customerName: form.customerName,
    customerBusinessInfo: clone(form.customerBusinessInfo),
    companyEntityId: form.companyEntityId,
    companyName: form.companyName,
    contractItems: form.contractItems.map(line => ({ ...line, amount: Number(Number(line.amount || 0).toFixed(2)) })),
    nonContractAmount: Number(Number(form.nonContractAmount || 0).toFixed(2)),
    totalAmount: Number(formTotal.value.toFixed(2)),
    note: String(form.note || '').trim(),
    status: isPayment ? completedStage : (selectedApplication.value?.status || stages[0]),
  };
  if (isPayment) {
    result.paymentMethod = form.recordType;
    result.directReceive = true;
    result.paymentNumber = String(form.referenceNumber || '').trim();
    result.paymentDate = form.recordDate || today();
  } else {
    result.invoiceType = form.recordType;
    result.directIssue = false;
    result.invoiceNumber = String(form.referenceNumber || '').trim();
    result.invoiceDate = form.recordDate || '';
  }
  return result;
}
async function save() {
  if (!isEditing.value || saving.value) return;
  if (customerBusinessInfoEditing.value && !await saveCustomerBusinessInfo()) return;
  const error = validate();
  if (error) { drawerError.value = error; return; }
  saving.value = true;
  drawerError.value = '';
  try {
    const creating = !selectedApplication.value;
    const directInvoice = !isPayment && creating && form.directComplete;
    const paymentAttachment = isPayment && creating && form.attachment instanceof File ? form.attachment : null;
    let saved = selectedApplication.value
      ? await updateFinanceRecord(selectedApplication.value.id, payload())
      : await createFinanceRecord(payload());
    if (!saved) throw new Error(`${financeNoun}记录保存失败`);
    if (directInvoice) {
      const pendingApplication = saved;
      try {
        saved = await issueCrmInvoiceApplication(saved.id, {
          file: form.attachment,
          invoiceNumber: form.referenceNumber,
        });
        if (!saved) throw new Error('开票登记失败');
      } catch (error) {
        const index = applications.value.findIndex(item => String(item.id) === String(pendingApplication.id));
        if (index >= 0) applications.value.splice(index, 1, pendingApplication);
        else applications.value.unshift(pendingApplication);
        selectedApplication.value = pendingApplication;
        resetFormFromApplication(pendingApplication);
        originalForm.value = clone(form);
        detailEditing.value = false;
        drawerError.value = `开票申请已保存为待开票；${error instanceof Error ? error.message : '直接开票失败，请点击“去开票”重试'}`;
        emit('saved', pendingApplication);
        return;
      }
    }
    if (paymentAttachment) {
      try {
        const attachment = await uploadCrmPaymentRecordAttachment(saved.id, paymentAttachment);
        saved = { ...saved, attachment };
      } catch (error) {
        const index = applications.value.findIndex(item => String(item.id) === String(saved.id));
        if (index >= 0) applications.value.splice(index, 1, saved);
        else applications.value.unshift(saved);
        selectedApplication.value = saved;
        resetFormFromApplication(saved);
        originalForm.value = clone(form);
        detailEditing.value = true;
        drawerError.value = `收款记录已保存；${error instanceof Error ? error.message : '附件上传失败，请重新选择附件'}`;
        emit('saved', saved);
        return;
      }
    }
    const index = applications.value.findIndex(item => String(item.id) === String(saved.id));
    if (index >= 0) applications.value.splice(index, 1, saved); else applications.value.unshift(saved);
    emit('saved', saved);
    closeDrawer();
  } catch (error) {
    drawerError.value = error instanceof Error ? error.message : `${financeNoun}记录保存失败`;
  } finally { saving.value = false; }
}
async function uploadAttachment(applicationId, file = null) {
  if (!isEditing.value) return;
  const selectedFile = file || attachmentInput.value?.files?.[0];
  if (!selectedFile || uploading.value) return;
  uploading.value = true;
  try {
    const attachment = isPayment
      ? await uploadCrmPaymentRecordAttachment(applicationId, selectedFile)
      : await uploadCrmInvoiceApplicationAttachment(applicationId, selectedFile);
    const item = applications.value.find(row => String(row.id) === String(applicationId));
    if (item) item.attachment = attachment;
    form.attachment = attachment;
    if (originalForm.value) originalForm.value.attachment = clone(attachment);
  } catch (error) {
    drawerError.value = error instanceof Error ? error.message : `${financeNoun}附件上传失败`;
  } finally {
    uploading.value = false;
    if (attachmentInput.value) attachmentInput.value.value = '';
  }
}
function formatAttachmentSize(value) {
  const bytes = Number(value || 0);
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
function invoiceFileError(file) {
  if (!file) return '请选择要上传的开票附件';
  const extension = String(file.name || '').toLowerCase().match(/\.[^.]+$/)?.[0] || '';
  if (!['.pdf', '.png', '.jpg', '.jpeg'].includes(extension)) return '开票附件仅支持 PDF、PNG、JPG、JPEG 格式';
  if (Number(file.size || 0) <= 0) return '开票附件内容为空';
  if (Number(file.size || 0) > 10 * 1024 * 1024) return '开票附件不能超过10MB';
  return '';
}
function financeAttachmentFileError(file) {
  if (!file) return `请选择要上传的${financeNoun}附件`;
  const extension = String(file.name || '').toLowerCase().match(/\.[^.]+$/)?.[0] || '';
  if (!['.pdf', '.png', '.jpg', '.jpeg'].includes(extension)) return `${financeNoun}附件仅支持 PDF、PNG、JPG、JPEG 格式`;
  if (Number(file.size || 0) <= 0) return `${financeNoun}附件内容为空`;
  if (Number(file.size || 0) > 10 * 1024 * 1024) return `${financeNoun}附件不能超过10MB`;
  return '';
}
async function selectFinanceAttachment(file) {
  if (!isEditing.value || !file) return;
  const error = financeAttachmentFileError(file);
  if (error) {
    drawerError.value = error;
    return;
  }
  drawerError.value = '';
  if (selectedApplication.value?.id) {
    await uploadAttachment(selectedApplication.value.id, file);
    return;
  }
  form.attachment = file;
}
function onAttachmentInput(event) {
  const file = event.currentTarget.files?.[0] || null;
  event.currentTarget.value = '';
  selectFinanceAttachment(file);
}
function onAttachmentDragEnter() {
  if (!isEditing.value) return;
  attachmentDragDepth += 1;
  attachmentDragActive.value = true;
}
function onAttachmentDragLeave() {
  attachmentDragDepth = Math.max(0, attachmentDragDepth - 1);
  if (!attachmentDragDepth) attachmentDragActive.value = false;
}
function onAttachmentDrop(event) {
  attachmentDragDepth = 0;
  attachmentDragActive.value = false;
  selectFinanceAttachment(event.dataTransfer?.files?.[0] || null);
}
function triggerAttachment() {
  if (!isEditing.value) return;
  attachmentInput.value?.click();
}
function setDirectInvoice(value) {
  form.directComplete = Boolean(value);
  if (!form.directComplete) {
    form.referenceNumber = '';
    form.recordDate = '';
    form.attachment = null;
    attachmentDragDepth = 0;
    attachmentDragActive.value = false;
    if (attachmentInput.value) attachmentInput.value.value = '';
  }
  drawerError.value = '';
}
function openIssueDialog() {
  if (isPayment || !selectedApplication.value?.canEdit || selectedApplication.value.status !== stages[0]) return;
  issueInvoiceNumber.value = '';
  issueFile.value = null;
  issueError.value = '';
  issueDragDepth = 0;
  issueDragActive.value = false;
  issueDialogOpen.value = true;
}
function closeIssueDialog() {
  if (issueSubmitting.value) return;
  issueDialogOpen.value = false;
  issueInvoiceNumber.value = '';
  issueFile.value = null;
  issueError.value = '';
  issueDragDepth = 0;
  issueDragActive.value = false;
  if (issueFileInput.value) issueFileInput.value.value = '';
}
function selectIssueFile(file) {
  const error = invoiceFileError(file);
  if (error) {
    issueError.value = error;
    return;
  }
  issueFile.value = file;
  issueError.value = '';
}
function onIssueFileInput(event) {
  selectIssueFile(event.currentTarget.files?.[0] || null);
  event.currentTarget.value = '';
}
function onIssueDragEnter() {
  issueDragDepth += 1;
  issueDragActive.value = true;
}
function onIssueDragLeave() {
  issueDragDepth = Math.max(0, issueDragDepth - 1);
  if (!issueDragDepth) issueDragActive.value = false;
}
function onIssueDrop(event) {
  issueDragDepth = 0;
  issueDragActive.value = false;
  selectIssueFile(event.dataTransfer?.files?.[0] || null);
}
async function confirmIssueInvoice() {
  if (issueSubmitting.value || !selectedApplication.value?.id) return;
  const error = invoiceFileError(issueFile.value);
  if (error) {
    issueError.value = error;
    return;
  }
  issueSubmitting.value = true;
  issueError.value = '';
  try {
    const saved = await issueCrmInvoiceApplication(selectedApplication.value.id, {
      file: issueFile.value,
      invoiceNumber: issueInvoiceNumber.value,
    });
    if (!saved) throw new Error('开票登记失败');
    const index = applications.value.findIndex(item => String(item.id) === String(saved.id));
    if (index >= 0) applications.value.splice(index, 1, saved);
    selectedApplication.value = saved;
    resetFormFromApplication(saved);
    originalForm.value = clone(form);
    activeView.value = 'ledger';
    emit('saved', saved);
    issueSubmitting.value = false;
    closeIssueDialog();
  } catch (error) {
    issueError.value = error instanceof Error ? error.message : '开票登记失败';
  } finally {
    issueSubmitting.value = false;
  }
}
async function removeApplication() {
  if (!selectedApplication.value || deleting.value) return;
  deleting.value = true;
  drawerError.value = '';
  try {
    const saved = await updateFinanceRecord(selectedApplication.value.id, { status: '已作废' });
    applications.value = applications.value.map(item => String(item.id) === String(saved?.id || selectedApplication.value.id) ? (saved || { ...item, status: '已作废' }) : item);
    emit('saved', saved || { ...selectedApplication.value, status: '已作废' });
    closeDrawer();
  } catch (error) { drawerError.value = error instanceof Error ? error.message : '申请作废失败'; }
  finally { deleting.value = false; }
}
function formatTime(value) {
  if (!value) return '-';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString('zh-CN');
}
function rowNumbers(total, page) {
  if (total <= 7) return Array.from({ length: total }, (_, index) => index + 1);
  if (page <= 4) return [1, 2, 3, 4, 5, '...', total];
  if (page >= total - 3) return [1, '...', total - 4, total - 3, total - 2, total - 1, total];
  return [1, '...', page - 1, page, page + 1, '...', total];
}
function clearInvoiceListFilter(key) {
  invoiceListFilters[key] = '';
}
function resetInvoiceListFilters() {
  Object.keys(invoiceListFilters).forEach(key => { invoiceListFilters[key] = ''; });
}
function invoiceListDragStart(event) {
  if (event.target?.closest?.('button,input,textarea,select')) return;
  const container = event.currentTarget;
  invoiceListDragState = {
    container,
    startX: event.clientX,
    scrollLeft: container.scrollLeft,
  };
  container.dataset.dragged = 'false';
}
function invoiceListDragMove(event) {
  if (!invoiceListDragState || invoiceListDragState.container !== event.currentTarget) return;
  const delta = event.clientX - invoiceListDragState.startX;
  if (Math.abs(delta) > 4) event.currentTarget.dataset.dragged = 'true';
  event.currentTarget.scrollLeft = invoiceListDragState.scrollLeft - delta;
  if (event.currentTarget.dataset.dragged === 'true') event.preventDefault();
}
function invoiceListDragEnd(event) {
  if (!invoiceListDragState || invoiceListDragState.container !== event.currentTarget) return;
  const container = event.currentTarget;
  invoiceListDragState = null;
  window.setTimeout(() => { container.dataset.dragged = 'false'; }, 80);
}
function openInvoiceListRow(event, item) {
  if (event.currentTarget.closest('.crm-invoice-list-scroll')?.dataset.dragged === 'true') return;
  openDetail(item);
}
async function openFinanceContractRow(event, contract) {
  if (event.currentTarget.closest('.crm-invoice-list-scroll')?.dataset.dragged === 'true') return;
  await contractDetailRef.value?.openContract?.(contract, event.currentTarget || null);
}
function openFinanceRowFromKeyboard(event, item, kind = 'record') {
  if (kind === 'contract' && event.target !== event.currentTarget) return;
  if (!['Enter', ' '].includes(event.key)) return;
  event.preventDefault();
  if (kind === 'contract') openFinanceContractRow(event, item);
  else openInvoiceListRow(event, item);
}
function statusClass(status) {
  if ([completedStage, '已收完', '已开完'].includes(status)) return 'border-emerald-200 bg-emerald-50 text-emerald-700';
  if (['部分收款', '部分开票'].includes(status)) return 'border-blue-200 bg-blue-50 text-blue-700';
  return 'border-amber-200 bg-amber-50 text-amber-700';
}
function handleFinanceViewTabKeydown(event, currentKey) {
  const currentIndex = financeViews.findIndex(view => view.key === currentKey);
  if (currentIndex < 0) return;
  let nextIndex = currentIndex;
  if (event.key === 'ArrowRight') nextIndex = (currentIndex + 1) % financeViews.length;
  else if (event.key === 'ArrowLeft') nextIndex = (currentIndex - 1 + financeViews.length) % financeViews.length;
  else if (event.key === 'Home') nextIndex = 0;
  else if (event.key === 'End') nextIndex = financeViews.length - 1;
  else return;
  event.preventDefault();
  const nextKey = financeViews[nextIndex].key;
  activeView.value = nextKey;
  nextTick(() => document.getElementById(`${props.financeKind}-view-tab-${nextKey}`)?.focus({ preventScroll: true }));
}
function financeRegisterTitle(contract) {
  const target = contract?.name || contract?.contractNo || '合同';
  if (!canCreate.value) return `暂无登记${financeNoun}权限`;
  if (moneyNumber(contract?.remaining) < 0.005) return `该合同暂无可${isPayment ? '收款' : '开票'}余额`;
  return `登记${financeNoun}：${target}`;
}
function hasPendingChanges() {
  return Boolean(formChanged.value || contractDetailRef.value?.hasPendingChanges?.());
}
defineExpose({
  loadRows,
  hasPendingChanges,
  openCreate: openCreateForContract,
  openDetail: openDetailForRecord,
});

function syncFinanceStateToUrl() {
  const prefix = props.financeKind;
  replaceWorkspaceUrlParams({
    [`${prefix}-view`]: activeView.value === 'pending' ? '' : activeView.value,
    [`${prefix}-customer`]: invoiceListFilters.customer,
    [`${prefix}-company`]: invoiceListFilters.company,
    [`${prefix}-contract`]: invoiceListFilters.invoice,
    [`${prefix}-page`]: invoiceListPage.value > 1 ? invoiceListPage.value : '',
    [`${prefix}-q`]: '',
  });
}

function restoreFinanceStateFromUrl() {
  restoringWorkspaceState = true;
  const prefix = props.financeKind;
  const requestedView = readWorkspaceUrlParam(`${prefix}-view`);
  activeView.value = financeViews.some(view => view.key === requestedView) ? requestedView : 'pending';
  invoiceListFilters.customer = readWorkspaceUrlParam(`${prefix}-customer`);
  invoiceListFilters.company = readWorkspaceUrlParam(`${prefix}-company`);
  invoiceListFilters.invoice = readWorkspaceUrlParam(`${prefix}-contract`)
    || readWorkspaceUrlParam(`${prefix}-q`);
  invoiceListPage.value = readWorkspaceUrlPage(`${prefix}-page`);
  restoringWorkspaceState = false;
}

function handleFinancePopstate() {
  if (workspaceMounted) restoreFinanceStateFromUrl();
}

watch(
  () => [activeView.value, ...Object.values(invoiceListFilters)],
  () => {
    if (props.drawerOnly || restoringWorkspaceState) return;
    invoiceListPage.value = 1;
    syncFinanceStateToUrl();
  },
  { flush: 'sync' },
);
watch(invoiceListPage, () => {
  if (!props.drawerOnly && !restoringWorkspaceState) syncFinanceStateToUrl();
}, { flush: 'sync' });
if (!props.drawerOnly) restoreFinanceStateFromUrl();
onMounted(() => {
  if (props.drawerOnly) return;
  workspaceMounted = true;
  window.addEventListener('popstate', handleFinancePopstate);
  syncFinanceStateToUrl();
  loadRows();
});
onBeforeUnmount(() => {
  workspaceMounted = false;
  window.removeEventListener('popstate', handleFinancePopstate);
  window.clearTimeout(customerSearchTimer);
  customerRequestSequence += 1;
  invoiceListDragState = null;
});
</script>

<template>
  <div v-if="!props.drawerOnly" class="flex h-full min-h-0 flex-col">
    <nav class="flex h-12 shrink-0 items-stretch justify-between gap-4 border-b border-slate-200 bg-white px-3 sm:px-4" :aria-label="`${financeNoun}管理视图`">
      <div class="flex min-w-0 items-stretch gap-1" role="tablist" :aria-label="`${financeNoun}管理视图`">
        <button
          v-for="view in financeViews"
          :id="`${props.financeKind}-view-tab-${view.key}`"
          :key="view.key"
          type="button"
          role="tab"
          class="relative inline-flex min-w-[128px] shrink-0 items-center justify-center gap-2 px-3 text-sm font-semibold transition-colors after:absolute after:inset-x-3 after:bottom-0 after:h-0.5 after:rounded-t"
          :class="view.key === activeView ? 'text-blue-700 after:bg-[#002FA7]' : 'text-slate-500 after:bg-transparent hover:bg-slate-50 hover:text-slate-800'"
          :aria-selected="view.key === activeView"
          :aria-controls="`${props.financeKind}-view-panel`"
          :tabindex="view.key === activeView ? 0 : -1"
          @click="activeView = view.key"
          @keydown="handleFinanceViewTabKeydown($event, view.key)"
        >
          <component :is="view.icon" class="h-4 w-4" />
          <span>{{ view.label }}</span>
          <span class="inline-flex min-w-6 items-center justify-center rounded px-1.5 py-0.5 text-xs tabular-nums" :class="view.key === activeView ? 'bg-blue-50 text-blue-700' : 'bg-slate-100 text-slate-500'">{{ viewCounts[view.key] }}</span>
        </button>
      </div>
    </nav>

    <div :id="`${props.financeKind}-view-panel`" role="tabpanel" :aria-labelledby="`${props.financeKind}-view-tab-${activeView}`" class="min-h-0 flex-1 p-3 sm:p-4">
      <div class="customer-list-panel flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div v-if="loadError" class="mx-3 mt-2 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600">{{ loadError }}</div>
        <div class="customer-list-toolbar flex items-center justify-between gap-3 border-b border-slate-200 px-3 py-2">
          <div class="min-w-0">
            <div class="text-sm font-semibold text-slate-800">{{ activeViewTitle }}</div>
            <p class="mt-0.5 truncate text-xs text-slate-500">{{ activeViewDescription }}</p>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            <button v-if="invoiceListActiveFilterCount" type="button" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:border-amber-500 hover:bg-amber-600" @click="resetInvoiceListFilters">
              <X class="h-4 w-4" /> 重置
            </button>
            <button type="button" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 text-sm font-semibold text-slate-700 shadow-sm transition-colors hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:opacity-60" :disabled="loading" @click="loadRows">
              <RefreshCw class="h-4 w-4" :class="loading ? 'animate-spin' : ''" /> {{ loading ? '加载中' : '刷新' }}
            </button>
            <button
              type="button"
              :data-ai-action="`${props.financeKind}.record.create-global`"
              data-ai-location="toolbar"
              class="flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-blue-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:bg-slate-300"
              :aria-label="`登记${financeNoun}`"
              aria-haspopup="dialog"
              :title="canCreate ? `登记${financeNoun}` : `暂无登记${financeNoun}权限`"
              :disabled="!canCreate"
              @click="openCreate(null)"
            >
              <Plus class="h-4 w-4" aria-hidden="true" />登记{{ financeNoun }}
            </button>
          </div>
        </div>

        <div class="crm-invoice-list-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing" style="scrollbar-width:none" @mousedown="invoiceListDragStart" @mousemove="invoiceListDragMove" @mouseup="invoiceListDragEnd" @mouseleave="invoiceListDragEnd">
          <table v-if="activeView !== 'ledger'" class="w-full min-w-[1908px] select-none border-separate border-spacing-0 text-sm">
            <caption class="sr-only">{{ activeView === 'completed' ? (isPayment ? '已收款列表' : '已开票列表') : (isPayment ? '待收款列表' : '待开票列表') }}</caption>
            <colgroup><col class="w-14" /><col class="w-64" /><col class="w-52" /><col class="w-44" /><col class="w-28" /><col class="w-52" /><col class="w-36" /><col v-if="!isPayment" class="w-36" /><col class="w-36" /><col class="w-36" /><col class="w-28" /><col class="w-28" /><col class="w-44" /><col class="w-28" /><col class="w-28" /><col class="w-32" /></colgroup>
            <thead class="sticky top-0 z-20 bg-slate-50 text-xs text-slate-600">
              <tr>
                <th v-for="label in ['序号','项目名称','客户名称','合同编号','签订日期','我司主体','合同金额']" :key="label" scope="col" class="border-b border-r border-slate-200 px-3 py-3 text-center font-semibold">{{ label }}</th>
                <th v-if="!isPayment" scope="col" class="border-b border-r border-slate-200 px-3 py-3 text-center font-semibold">申请中金额</th>
                <th v-for="label in [`已${financeNoun}金额`,`未${financeNoun}金额`,`已${financeNoun}比例`,'状态',`最近${financeNoun}`,'业务员','商务']" :key="label" scope="col" class="border-b border-r border-slate-200 px-3 py-3 text-center font-semibold">{{ label }}</th>
                <th :data-ai-column="`${props.financeKind}-operation`" scope="col" class="sticky right-0 z-30 w-32 min-w-32 border-b border-l border-slate-200 bg-slate-50 px-3 py-3 text-center font-semibold shadow-[-6px_0_10px_-8px_rgba(15,23,42,0.45)]">操作</th>
              </tr>
              <tr class="bg-white">
                <th class="border-b border-r border-slate-100 px-2 py-1"></th>
                <th class="border-b border-r border-slate-100 px-2 py-1"></th>
                <th class="border-b border-r border-slate-100 px-2 py-1">
                  <div class="relative" @mousedown.stop @click.stop><input v-model.trim="invoiceListFilters.customer" class="h-6 w-full rounded-md border bg-white px-2 pr-6 text-xs font-medium text-slate-700 outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" :class="invoiceListFilters.customer ? 'border-blue-300 bg-blue-50/60' : 'border-slate-200'" aria-label="搜索客户名称" @keydown.stop /><button v-if="invoiceListFilters.customer" type="button" class="absolute right-1 top-1/2 flex h-4 w-4 -translate-y-1/2 items-center justify-center rounded text-slate-400 hover:bg-slate-100" aria-label="清除客户名称筛选" @click.stop="clearInvoiceListFilter('customer')"><X class="h-3 w-3" /></button></div>
                </th>
                <th class="border-b border-r border-slate-100 px-2 py-1">
                  <div class="relative" @mousedown.stop @click.stop><input v-model.trim="invoiceListFilters.invoice" class="h-6 w-full rounded-md border bg-white px-2 pr-6 text-xs font-medium text-slate-700 outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" :class="invoiceListFilters.invoice ? 'border-blue-300 bg-blue-50/60' : 'border-slate-200'" aria-label="搜索项目名称或合同编号" @keydown.stop /><button v-if="invoiceListFilters.invoice" type="button" class="absolute right-1 top-1/2 flex h-4 w-4 -translate-y-1/2 items-center justify-center rounded text-slate-400 hover:bg-slate-100" aria-label="清除项目名称或合同编号筛选" @click.stop="clearInvoiceListFilter('invoice')"><X class="h-3 w-3" /></button></div>
                </th>
                <th class="border-b border-r border-slate-100 px-2 py-1"></th>
                <th class="border-b border-r border-slate-100 px-2 py-1">
                  <div class="relative" @mousedown.stop @click.stop><input v-model.trim="invoiceListFilters.company" class="h-6 w-full rounded-md border bg-white px-2 pr-6 text-xs font-medium text-slate-700 outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" :class="invoiceListFilters.company ? 'border-blue-300 bg-blue-50/60' : 'border-slate-200'" aria-label="搜索我司主体" @keydown.stop /><button v-if="invoiceListFilters.company" type="button" class="absolute right-1 top-1/2 flex h-4 w-4 -translate-y-1/2 items-center justify-center rounded text-slate-400 hover:bg-slate-100" aria-label="清除我司主体筛选" @click.stop="clearInvoiceListFilter('company')"><X class="h-3 w-3" /></button></div>
                </th>
                <th v-for="index in (isPayment ? 8 : 9)" :key="index" class="border-b border-r border-slate-100 px-2 py-1"></th>
                <th class="sticky right-0 z-30 w-32 min-w-32 border-b border-l border-slate-200 bg-white px-2 py-1 shadow-[-6px_0_10px_-8px_rgba(15,23,42,0.45)]"></th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="loading"><td :colspan="isPayment ? 15 : 16" class="px-4 py-16 text-center text-sm text-slate-400"><span class="inline-flex items-center gap-2"><Loader2 class="h-4 w-4 animate-spin" />正在加载{{ financeNoun }}合同...</span></td></tr>
              <tr v-else-if="!invoiceListPaged.length"><td :colspan="isPayment ? 15 : 16" class="px-4 py-16 text-center text-sm text-slate-400">{{ activeView === 'completed' ? `暂无已${isPayment ? '收完' : '开完'}合同` : `暂无待${financeNoun}合同` }}</td></tr>
              <tr v-for="(item, index) in invoiceListPaged" v-else :key="item.id" class="group cursor-pointer odd:bg-white even:bg-slate-50/50 hover:bg-blue-50/60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-blue-500" tabindex="0" :aria-label="`查看合同详情：${item.name || item.contractNo || ''}`" :data-ai-action="`${props.financeKind}.contract.open`" @click="openFinanceContractRow($event, item)" @keydown="openFinanceRowFromKeyboard($event, item, 'contract')">
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-500">{{ (invoiceListSafePage - 1) * 20 + index + 1 }}</td>
                <td class="max-w-64 border-b border-r border-slate-100 px-3 py-3 font-semibold text-blue-700" :title="item.name || item.opportunityName">{{ text(item.name || item.opportunityName) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-700" :title="item.customerName || item.customerFullName">{{ text(item.customerName || item.customerFullName) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 font-mono text-slate-700">{{ text(item.contractNo) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ contractDateLabel(item) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-700" :title="item.sellerName || item.signingCompany">{{ text(item.sellerName || item.signingCompany) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-slate-700">{{ money(item.total) }}</td>
                <td v-if="!isPayment" class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-amber-700">{{ money(item.pending) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-blue-700">{{ money(item.history) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-amber-700">{{ money(item.outstanding) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-slate-700">{{ item.ratio.toFixed(2) }}%</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center"><span class="inline-flex rounded border px-2 py-0.5 text-xs font-semibold" :class="statusClass(item.financeStatus)">{{ item.financeStatus }}</span></td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-xs text-slate-500">{{ formatTime(item.latestRecordAt) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(item.owner) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(item.businessUserName) }}</td>
                <td :data-ai-column="`${props.financeKind}-operation`" class="sticky right-0 z-10 w-32 min-w-32 border-b border-l border-slate-200 bg-inherit px-2 py-2 text-center shadow-[-6px_0_10px_-8px_rgba(15,23,42,0.45)] group-hover:bg-blue-50">
                  <button
                    type="button"
                    :data-ai-action="`${props.financeKind}.record.create`"
                    :data-contract-id="String(item.id || '')"
                    class="inline-flex h-8 items-center gap-1.5 whitespace-nowrap rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-400"
                    :aria-label="`登记${financeNoun}：${item.name || item.contractNo || '合同'}`"
                    :title="financeRegisterTitle(item)"
                    :disabled="!canCreate || !item.canRegister"
                    @click.stop="openCreate(item)"
                  ><Plus class="h-3.5 w-3.5" />登记{{ financeNoun }}</button>
                </td>
              </tr>
            </tbody>
          </table>

          <table v-else class="visit-grid-table customer-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm" style="min-width:73rem">
            <caption class="sr-only">{{ financeNoun }}流水列表</caption>
            <colgroup><col style="width:48px;min-width:48px" /><col style="width:220px;min-width:220px" /><col style="width:220px;min-width:220px" /><col style="width:90px;min-width:90px" /><col style="width:140px;min-width:140px" /><col style="width:150px;min-width:150px" /><col style="width:180px;min-width:180px" /><col style="width:120px;min-width:120px" /></colgroup>
            <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
              <tr class="border-b border-gray-100 bg-gray-50 text-center text-xs uppercase tracking-wide text-gray-500">
                <th class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 py-1.5 text-center font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px">序号</th>
                <th class="sticky left-[48px] z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:220px;min-width:220px;max-width:220px">客户名称</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">我司主体</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">合同数</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">非合同金额</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">本次{{ financeNoun }}金额</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">{{ isPayment ? '凭证号 / 登记时间' : '发票号 / 申请时间' }}</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">状态</th>
              </tr>
              <tr class="border-b border-gray-100 bg-white text-center text-xs text-gray-500">
                <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-white px-1 py-1 text-center shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px"></th>
                <th class="sticky left-[48px] z-40 border-b border-r border-gray-100 bg-white px-2.5 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:220px;min-width:220px;max-width:220px"><div class="relative" @mousedown.stop @click.stop><input v-model.trim="invoiceListFilters.customer" class="h-6 w-full rounded-md border bg-white px-2 pr-6 text-xs font-medium text-slate-700 outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" :class="invoiceListFilters.customer ? 'border-blue-300 bg-blue-50/60' : 'border-gray-200'" aria-label="搜索客户名称" @keydown.stop /><button v-if="invoiceListFilters.customer" type="button" class="absolute right-1 top-1/2 flex h-4 w-4 -translate-y-1/2 items-center justify-center rounded text-slate-400 hover:bg-white hover:text-slate-600" aria-label="清除客户名称筛选" @click.stop="clearInvoiceListFilter('customer')"><X class="h-3 w-3" /></button></div></th>
                <th class="border-b border-gray-100 bg-white px-2.5 py-1"><div class="relative" @mousedown.stop @click.stop><input v-model.trim="invoiceListFilters.company" class="h-6 w-full rounded-md border bg-white px-2 pr-6 text-xs font-medium text-slate-700 outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" :class="invoiceListFilters.company ? 'border-blue-300 bg-blue-50/60' : 'border-gray-200'" aria-label="搜索我司主体" @keydown.stop /><button v-if="invoiceListFilters.company" type="button" class="absolute right-1 top-1/2 flex h-4 w-4 -translate-y-1/2 items-center justify-center rounded text-slate-400 hover:bg-white hover:text-slate-600" aria-label="清除我司主体筛选" @click.stop="clearInvoiceListFilter('company')"><X class="h-3 w-3" /></button></div></th>
                <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th><th class="border-b border-gray-100 bg-white px-2.5 py-1"></th><th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
                <th class="border-b border-gray-100 bg-white px-2.5 py-1"><div class="relative" @mousedown.stop @click.stop><input v-model.trim="invoiceListFilters.invoice" class="h-6 w-full rounded-md border bg-white px-2 pr-6 text-xs font-medium text-slate-700 outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" :class="invoiceListFilters.invoice ? 'border-blue-300 bg-blue-50/60' : 'border-gray-200'" :aria-label="isPayment ? '搜索收款凭证号或登记时间' : '搜索发票号或申请时间'" @keydown.stop /><button v-if="invoiceListFilters.invoice" type="button" class="absolute right-1 top-1/2 flex h-4 w-4 -translate-y-1/2 items-center justify-center rounded text-slate-400 hover:bg-white hover:text-slate-600" :aria-label="isPayment ? '清除收款凭证号或登记时间筛选' : '清除发票号或申请时间筛选'" @click.stop="clearInvoiceListFilter('invoice')"><X class="h-3 w-3" /></button></div></th>
                <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="loading"><td colspan="8" class="px-4 py-16 text-center text-sm text-slate-400"><span class="inline-flex items-center gap-2"><Loader2 class="h-4 w-4 animate-spin" />正在加载{{ financeNoun }}流水...</span></td></tr>
              <tr v-else-if="!invoiceListPaged.length"><td colspan="8" class="px-4 py-16 text-center text-sm text-slate-400">暂无{{ financeNoun }}流水</td></tr>
              <tr v-for="(item, index) in invoiceListPaged" v-else :key="item.id" class="customer-list-row group cursor-pointer border-t border-gray-50 transition-colors hover:bg-blue-50/40 focus-visible:outline focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-blue-500" tabindex="0" :aria-label="`查看${financeNoun}流水 ${item.customerName || item.customerFullName || ''}`" :data-ai-action="`${props.financeKind}.record.open`" @click="openInvoiceListRow($event, item)" @keydown="openFinanceRowFromKeyboard($event, item)">
                <td class="sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-2 text-center text-[11px] font-semibold text-slate-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:48px;min-width:48px;max-width:48px">{{ (invoiceListSafePage - 1) * 20 + index + 1 }}</td>
                <td class="sticky left-[48px] z-20 border-r border-gray-50 bg-white px-3 py-2 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:220px;min-width:220px;max-width:220px"><div class="crm-line-clamp-3 break-words text-[13px] font-semibold leading-5 text-blue-700" :title="item.customerName || item.customerFullName">{{ text(item.customerName || item.customerFullName) }}</div></td>
                <td class="px-2.5 py-2 text-gray-600"><div class="crm-line-clamp-3 break-words" :title="item.companyName">{{ text(item.companyName) }}</div></td>
                <td class="whitespace-normal break-words px-2.5 py-2 text-center tabular-nums text-gray-600">{{ (item.contractItems || item.contracts || []).length }}</td>
                <td class="whitespace-normal break-all px-3 py-2 text-right font-medium tabular-nums text-gray-600">{{ money(item.nonContractAmount) }}</td>
                <td class="whitespace-normal break-all px-3 py-2 text-right font-medium tabular-nums text-blue-600">{{ money(item.totalAmount) }}</td>
                <td class="whitespace-normal break-words px-2.5 py-2 text-center text-gray-600">{{ item.status === completedStage ? text(isPayment ? item.paymentNumber : item.invoiceNumber) : formatTime(item.createdAt) }}</td>
                <td class="whitespace-normal break-words px-2.5 py-2 text-center"><span class="inline-flex min-h-6 max-w-full items-center justify-center whitespace-normal break-words rounded border px-2.5 py-0.5 text-xs font-semibold leading-4" :class="statusClass(item.status)">{{ stageDisplayNames[stages.indexOf(item.status)] || item.status }}</span></td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="relative flex shrink-0 items-center justify-center rounded-b-xl border-t border-gray-100 bg-white px-4 py-2">
          <div class="absolute left-4 hidden text-xs text-gray-500 sm:block">共 <span class="font-medium text-gray-700">{{ visibleRows.length }}</span> 条 · 每页 20 条</div>
          <div class="flex items-center gap-1 rounded-md border border-gray-100 bg-gray-50 p-0.5">
            <button type="button" class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="invoiceListSafePage <= 1" @click="invoiceListPage = Math.max(1, invoiceListPage - 1)">上一页</button>
            <template v-for="(page, index) in rowNumbers(invoiceListTotalPages, invoiceListSafePage)" :key="`${page}-${index}`">
              <span v-if="page === '...'" class="px-1.5 py-1 text-xs text-slate-400">...</span>
              <button v-else type="button" class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all" :class="page === invoiceListSafePage ? 'bg-white text-blue-600 shadow-sm ring-1 ring-slate-200/50' : 'text-slate-600 hover:bg-white hover:text-blue-600'" @click="invoiceListPage = page">{{ page }}</button>
            </template>
            <button type="button" class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="invoiceListSafePage >= invoiceListTotalPages" @click="invoiceListPage = Math.min(invoiceListTotalPages, invoiceListPage + 1)">下一页</button>
          </div>
        </div>
      </div>
    </div>
  </div>

  <CrmContractList
    v-if="!props.drawerOnly"
    ref="contractDetailRef"
    :crm-permission="crmPermission"
    drawer-only
    @finance-request="emit('finance-request', $event)"
  />

  <Teleport to="body">
    <div v-if="drawerOpen" class="fixed inset-0 z-[2147483640] flex items-stretch justify-end overflow-clip">
      <div class="absolute inset-0 bg-slate-950/35" aria-hidden="true" v-backdrop-dismiss="requestClose" />
      <aside ref="drawerDialogRef" class="crm-drawer-slide-in relative grid h-full min-h-0 max-h-full w-full max-w-[1180px] grid-rows-[auto_minmax(0,1fr)_auto] self-stretch overflow-clip overscroll-contain border-l border-slate-200 bg-[#f8fafc] shadow-2xl outline-none" :inert="contractPickerOpen || issueDialogOpen || discardConfirmOpen || deleteConfirmOpen" role="dialog" aria-modal="true" :aria-label="drawerDialogLabel" tabindex="-1" @keydown="handleFinanceDrawerKeydown">
        <header class="z-10 flex shrink-0 items-center justify-between gap-4 border-b border-gray-100 bg-white px-6 py-5 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
          <div class="flex min-w-0 items-center gap-3"><div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-blue-100/50 bg-blue-50 shadow-sm"><Target class="h-5 w-5 text-blue-600" /></div><div class="min-w-0"><h2 :id="`${props.financeKind}-drawer-title`" class="line-clamp-1 text-[16px] font-bold leading-tight text-gray-900" :title="drawerTitle">{{ drawerTitle }}</h2><p class="mt-1 truncate text-xs font-medium text-gray-400">{{ drawerSubtitle }}<span v-if="formTotal > 0"> · {{ money(formTotal) }}</span></p></div></div>
          <div class="flex shrink-0 items-center gap-3">
            <label v-if="selectedApplication && !isPayment" class="flex items-center gap-2 text-xs font-semibold text-slate-600">
              <span class="hidden sm:inline">开票状态</span>
              <span class="inline-flex h-9 w-24 items-center rounded-md border px-2.5 text-sm font-semibold sm:w-28" :class="statusClass(stages[drawerStageIndex])">{{ stageDisplayNames[drawerStageIndex] }}</span>
            </label>
            <button type="button" data-dialog-close class="rounded-full p-2 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700" aria-label="关闭" title="关闭" @click="requestClose"><X class="h-5 w-5" /></button>
          </div>
        </header>
        <div data-ai-component="finance-drawer-scroll-body" class="min-h-0 min-w-0 overflow-y-auto overscroll-contain p-6" style="scrollbar-width:none">
          <form class="space-y-5" @submit.prevent="save">
            <section class="invoice-party-grid grid gap-x-8 gap-y-4 rounded-lg border border-gray-200 bg-white p-5 shadow-sm md:grid-cols-2 md:items-stretch">
            <div class="flex items-center gap-2 md:col-span-2">
              <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
              <h4 class="text-[13px] font-semibold text-gray-900">{{ financeNoun }}主体</h4>
            </div>
            <section class="rounded-lg border border-slate-200 bg-white p-4"><div class="mb-3 flex items-center justify-between"><h3 class="text-sm font-bold text-slate-800">{{ financeNoun }}客户</h3><span class="text-xs text-slate-400">客户与工商信息</span></div>
              <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">选择客户
              <div class="relative" data-customer-picker="true"><input :value="customerFocused ? customerSearch : form.customerName" :readonly="!isEditing" class="h-10 w-full rounded-md border border-slate-300 px-3 pr-9 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'bg-white' : 'bg-slate-50'" :placeholder="isEditing ? '点击搜索客户' : '已保存客户'" @focus="openCustomerPicker" @input="updateCustomerSearch($event.target.value)" @blur="onCustomerBlur" @keydown="onCustomerKeydown" /><button v-if="form.customerId && isEditing" type="button" class="absolute right-2 top-2.5 text-slate-400 hover:text-slate-700" aria-label="清除客户" @mousedown.prevent @click="clearCustomer"><X class="h-4 w-4" /></button><div v-if="customerFocused && isEditing" class="absolute left-0 right-0 top-full z-[150] mt-1 max-h-64 overflow-y-auto rounded-lg border border-slate-200 bg-white shadow-xl"><button v-for="(customer, index) in customerSuggestions" :key="customer.id" type="button" class="grid w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-4 px-3 py-2.5 text-left text-sm hover:bg-blue-50" :class="customerActiveIndex === index ? 'bg-blue-50' : ''" @mousedown.prevent="selectCustomer(customer)"><span class="min-w-0"><span class="block truncate font-medium text-slate-800">{{ displayCustomer(customer) || '-' }}</span><span v-if="customer.fullName && customer.fullName !== displayCustomer(customer)" class="mt-0.5 block truncate text-xs text-slate-400">工商全称：{{ customer.fullName }}</span></span><span class="max-w-[96px] truncate text-right text-xs text-slate-500" :title="customer.owner || '未分配'">{{ customer.owner || '未分配' }}</span></button><div v-if="customerLoading" class="px-3 py-3 text-center text-xs text-slate-400">搜索中...</div><div v-else-if="!customerSuggestions.length" class="px-3 py-3 text-center text-xs text-slate-400">无匹配客户</div></div></div>
              </label>
              <div class="invoice-business-panel mt-3 rounded-md border border-slate-100 bg-slate-50/70 p-3">
                <div class="mb-2 flex items-center justify-between gap-2">
                  <p class="text-[11px] font-semibold text-slate-500">客户工商信息</p>
                  <div v-if="isEditing && form.customerId" class="flex items-center gap-1.5">
                    <button v-if="!customerBusinessInfoEditing" type="button" class="inline-flex h-7 items-center gap-1 rounded-md border border-blue-200 bg-white px-2 text-[11px] font-semibold text-blue-700 hover:bg-blue-50" @click="beginCustomerBusinessInfoEdit"><Pencil class="h-3 w-3" />编辑</button>
                    <template v-else>
                      <button type="button" class="h-7 rounded-md border border-slate-200 bg-white px-2 text-[11px] font-semibold text-slate-600 hover:bg-slate-50" @click="cancelCustomerBusinessInfoEdit">取消</button>
                      <button type="button" class="inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2 text-[11px] font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300" :disabled="customerBusinessInfoSaving" @click="saveCustomerBusinessInfo"><Loader2 v-if="customerBusinessInfoSaving" class="h-3 w-3 animate-spin" /><Check v-else class="h-3 w-3" />{{ customerBusinessInfoSaving ? '保存中' : '保存' }}</button>
                    </template>
                  </div>
                </div>
                <div class="grid grid-cols-1 gap-2 md:grid-cols-2">
                  <label v-for="field in businessFields" :key="field.key" class="min-w-0">
                    <span class="mb-1 block text-[11px] text-slate-400">{{ field.label }}</span>
                    <textarea v-if="isEditing && customerBusinessInfoEditing && field.multiline" :value="customerBusinessInfoDraft[field.key]" rows="2" class="min-h-9 w-full resize-y rounded-md border border-slate-300 bg-white px-2.5 py-2 text-xs font-medium text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" @input="updateCustomerBusinessInfoDraft(field.key, $event.target.value)" />
                    <input v-else-if="isEditing && customerBusinessInfoEditing" :value="customerBusinessInfoDraft[field.key]" class="h-9 w-full rounded-md border border-slate-300 bg-white px-2.5 text-xs font-medium text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" @input="updateCustomerBusinessInfoDraft(field.key, $event.target.value)" />
                    <span v-else class="block min-h-9 truncate rounded-md border border-slate-200 bg-slate-100/70 px-2.5 py-2 text-xs font-medium text-slate-700" :title="form.customerBusinessInfo[field.key] || '-'">{{ form.customerBusinessInfo[field.key] || '-' }}</span>
                  </label>
                </div>
                <p v-if="customerBusinessInfoError" class="mt-2 text-[11px] font-medium text-red-600" role="alert">{{ customerBusinessInfoError }}</p>
              </div>
            </section>
            <section class="invoice-party-column min-w-0 border-b border-gray-100 py-2 md:flex md:h-full md:flex-col"><div class="mb-3 flex items-center justify-between"><h3 class="text-sm font-bold text-slate-800">我方主体</h3><span class="text-xs text-slate-400">从 CRM 主体中选择</span></div><label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">选择我方主体<CrmSearchableSelect v-if="isEditing" :model-value="companySelectValue" :options="companySelectOptions" :disabled="loading" :clearable="false" placeholder="请选择我司主体" search-placeholder="搜索我司主体" empty-text="无匹配我司主体" aria-label="我方主体" @change="chooseCompanyValue" /><div v-else class="flex h-9 items-center rounded-md border border-gray-200 bg-slate-50 px-2.5 text-sm font-semibold text-gray-800"><span class="min-w-0 truncate" :title="form.companyName || '-'">{{ form.companyName || '-' }}</span></div></label><div class="invoice-business-panel mt-3 flex-1 rounded-md border border-slate-100 bg-slate-50/70 p-3"><p class="mb-2 text-[11px] font-semibold text-slate-500">我方主体工商信息</p><div class="grid grid-cols-1 gap-2 md:grid-cols-2"><label v-for="field in companyDisplayFields" :key="field.key" class="min-w-0"><span class="mb-1 block text-[11px] text-slate-400">{{ field.label }}</span><span class="block min-h-9 truncate rounded-md border border-slate-200 bg-slate-100/70 px-2.5 py-2 text-xs font-medium text-slate-700" :title="selectedCompanyEntity?.[field.key] || '-'">{{ selectedCompanyEntity?.[field.key] || '-' }}</span></label></div></div></section>
            </section>
            <section class="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
              <div class="flex items-start justify-between gap-4 border-b border-gray-100 px-5 py-4">
                <div class="flex min-w-0 items-start gap-2">
                  <div class="mt-0.5 h-3.5 w-1 shrink-0 rounded-sm bg-blue-600" />
                  <div class="min-w-0">
                    <h4 class="text-[13px] font-semibold text-gray-900">合同{{ financeNoun }}明细</h4>
                    <p class="mt-1 text-xs text-gray-400">填写无合同金额，或绑定合同后分别填写{{ financeNoun }}金额</p>
                  </div>
                </div>
                <button
                  v-if="isEditing"
                  ref="contractPickerTriggerRef"
                  :id="`${props.financeKind}-contract-picker-trigger`"
                  type="button"
                  :data-ai-action="`${props.financeKind}.contract.bind.open`"
                  class="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-md border border-blue-200 bg-white px-3 text-xs font-semibold text-blue-700 transition-colors hover:bg-blue-50 disabled:cursor-not-allowed disabled:border-slate-200 disabled:bg-slate-100 disabled:text-slate-400"
                  :disabled="!form.customerId"
                  :title="form.customerId ? '选择该客户的合同' : '请先选择客户'"
                  aria-haspopup="dialog"
                  :aria-expanded="contractPickerOpen"
                  @click="openContractPicker"
                ><Link2 class="h-4 w-4" />绑定合同<span v-if="form.contractItems.length" class="rounded bg-blue-50 px-1.5 py-0.5 text-[11px] tabular-nums">{{ form.contractItems.length }}</span></button>
              </div>
              <div class="flex min-w-0 flex-col bg-white">
                <div class="shrink-0 border-b border-blue-100 bg-blue-50/60 px-4 py-3">
                  <label class="grid items-center gap-3 md:grid-cols-[minmax(0,1fr)_220px]">
                    <span class="min-w-0">
                      <span class="block text-xs font-bold text-slate-800">无合同{{ financeNoun }}</span>
                      <span class="mt-1 block text-[11px] text-slate-500">不关联具体合同的{{ financeNoun }}金额</span>
                    </span>
                    <input v-model="form.nonContractAmount" :readonly="!isEditing" type="number" min="0" step="0.01" class="h-9 w-full rounded-md border px-3 text-right text-sm font-semibold tabular-nums text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'border-blue-200 bg-white' : 'border-slate-200 bg-slate-100'" :aria-label="`无合同${financeNoun}金额`" placeholder="0.00" />
                  </label>
                </div>

                <div class="flex h-10 shrink-0 items-center justify-between border-b border-slate-200 px-4">
                  <span class="text-xs font-bold text-slate-700">已绑定合同</span>
                  <span class="text-xs tabular-nums text-slate-400">{{ form.contractItems.length }} 份</span>
                </div>
                <div v-if="!form.contractItems.length" class="flex min-h-24 items-center justify-center px-4 text-center text-xs text-slate-400">点击右上角“绑定合同”选择需要{{ financeNoun }}的合同</div>
                <div v-else class="max-h-[360px] overflow-y-auto">
                  <div v-for="(line, index) in form.contractItems" :key="`${line.contractId}-${index}`" class="border-b border-slate-100 px-4 py-3 last:border-b-0">
                    <div class="grid gap-3 md:grid-cols-[minmax(0,1.6fr)_0.7fr_0.7fr_0.9fr_auto] md:items-end">
                      <div class="min-w-0">
                        <div class="text-[11px] font-semibold text-slate-400">合同</div>
                        <div class="mt-1 truncate text-xs font-bold text-slate-800" :title="line.contractName || line.contractNo || '-'">{{ line.contractName || '未命名项目' }}</div>
                        <div class="mt-0.5 truncate text-[11px] text-slate-400" :title="line.contractNo || '无合同编号'">{{ line.contractNo || '无合同编号' }}</div>
                      </div>
                      <div>
                        <div class="text-[11px] text-slate-400">合同总额</div>
                        <div class="mt-1 text-right text-xs font-semibold tabular-nums text-slate-600">{{ money(line.contractAmount) }}</div>
                      </div>
                      <div>
                        <div class="text-[11px] text-slate-400">历史已{{ financeNoun }}</div>
                        <div class="mt-1 text-right text-xs font-semibold tabular-nums text-slate-600">{{ money(line.historicalCompletedAmount) }}</div>
                      </div>
                      <label class="min-w-0">
                        <span class="block text-[11px] font-semibold text-slate-500">本次{{ financeNoun }}金额</span>
                        <input v-model="line.amount" :readonly="!isEditing" type="number" min="0" step="0.01" class="mt-1 h-9 w-full rounded-md border px-2 text-right text-sm font-semibold tabular-nums text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" :aria-label="`${line.contractName || line.contractNo || '合同'}本次${financeNoun}金额`" placeholder="0.00" />
                      </label>
                      <button v-if="isEditing" type="button" class="inline-flex h-9 w-9 items-center justify-center rounded-md border border-red-200 bg-white text-red-600 hover:bg-red-50" :aria-label="`移除合同${line.contractName || line.contractNo || ''}`" @click="removeContractLine(index)"><Trash2 class="h-4 w-4" /></button>
                    </div>
                    <div class="mt-2 flex items-center justify-between gap-3 text-[11px]">
                      <span class="text-slate-500">可{{ isPayment ? '收' : '开票' }}余额 {{ money(line.remainingAmount) }}<span v-if="moneyNumber(line.pendingAmount) > 0" class="ml-2">待{{ financeNoun }}占用 {{ money(line.pendingAmount) }}</span></span>
                      <span v-if="moneyNumber(line.amount) > lineAllowedAmount(line)" class="font-semibold text-red-600">超过可{{ isPayment ? '收' : '开票' }}余额</span>
                    </div>
                  </div>
                </div>
                <div class="flex h-12 shrink-0 items-center justify-between border-t border-slate-200 bg-slate-50/70 px-4">
                  <span class="text-sm font-semibold text-slate-700">本次{{ financeNoun }}合计</span>
                  <span class="text-lg font-bold tabular-nums text-blue-700">{{ money(formTotal) }}</span>
                </div>
              </div>
            </section>
            <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="mb-5 flex items-center gap-2">
                <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
                <h4 class="text-[13px] font-semibold text-gray-900">{{ financeNoun }}信息</h4>
              </div>
              <div class="grid gap-x-8 gap-y-3 md:grid-cols-1">
                <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">{{ isPayment ? '收款方式' : '发票类型' }}
                  <select v-model="form.recordType" :disabled="!isEditing" class="h-10 rounded-md border border-slate-300 bg-white px-3 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:cursor-default disabled:bg-slate-50 disabled:text-slate-700 disabled:opacity-100">
                    <option v-for="type in recordTypes" :key="type" :value="type">{{ type }}</option>
                  </select>
                </label>
              </div>
              <label class="mt-3 flex flex-col gap-1.5 text-xs font-semibold text-slate-600">说明
                <textarea v-model.trim="form.note" :readonly="!isEditing" rows="3" class="resize-y rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-normal leading-6 text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 read-only:cursor-default read-only:bg-slate-50" :placeholder="`填写${financeNoun}说明`" />
              </label>
              <fieldset v-if="!isPayment && !selectedApplication" class="mt-4 border-t border-slate-100 pt-4">
                <legend class="mb-2 text-xs font-semibold text-slate-600">是否直接开票</legend>
                <div class="inline-flex rounded-md border border-slate-200 bg-slate-100 p-1">
                  <label class="cursor-pointer">
                    <input class="sr-only" type="radio" name="direct-invoice" :checked="!form.directComplete" @change="setDirectInvoice(false)" />
                    <span class="flex h-8 min-w-16 items-center justify-center rounded px-4 text-xs font-semibold transition-colors" :class="!form.directComplete ? 'bg-white text-slate-800 shadow-sm' : 'text-slate-500 hover:text-slate-700'">否</span>
                  </label>
                  <label class="cursor-pointer">
                    <input class="sr-only" type="radio" name="direct-invoice" :checked="form.directComplete" @change="setDirectInvoice(true)" />
                    <span class="flex h-8 min-w-16 items-center justify-center rounded px-4 text-xs font-semibold transition-colors" :class="form.directComplete ? 'bg-blue-600 text-white shadow-sm' : 'text-slate-500 hover:text-slate-700'">是</span>
                  </label>
                </div>
              </fieldset>
              <div v-if="isPayment || form.directComplete" class="mt-3 grid gap-3" :class="isPayment || selectedApplication ? 'md:grid-cols-2' : 'md:grid-cols-1'">
                <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">{{ isPayment ? '收款凭证号（选填）' : '发票号（选填）' }}
                  <input v-model.trim="form.referenceNumber" :readonly="!isEditing" class="h-10 rounded-md border border-slate-300 bg-white px-3 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 read-only:cursor-default read-only:bg-slate-50" />
                </label>
                <label v-if="isPayment || selectedApplication" class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">{{ financeNoun }}日期
                  <span class="relative"><CalendarDays class="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" /><input v-model="form.recordDate" :readonly="!isEditing" type="date" class="h-10 w-full rounded-md border border-slate-300 bg-white pl-9 pr-3 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 read-only:cursor-default read-only:bg-slate-50" /></span>
                </label>
              </div>
            </section>
            <div v-if="drawerError" class="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm leading-5 text-red-600" role="alert">{{ drawerError }}</div>
            <section v-if="selectedApplication" class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="mb-5 flex items-center gap-2">
                <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
                <h4 class="text-[13px] font-semibold text-gray-900">记录信息</h4>
              </div>
              <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div class="rounded-md border border-gray-100 bg-gray-50 px-3 py-2">
                  <p class="mb-1 text-xs font-medium text-gray-400">当前状态</p>
                  <span class="inline-flex min-h-6 items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold leading-4" :class="statusClass(selectedApplication.status)">{{ stageDisplayNames[stages.indexOf(selectedApplication.status)] || selectedApplication.status }}</span>
                </div>
                <div class="rounded-md border border-gray-100 bg-gray-50 px-3 py-2">
                  <p class="mb-1 text-xs font-medium text-gray-400">创建时间</p>
                  <p class="truncate text-sm font-semibold text-gray-800" :title="formatTime(selectedApplication.createdAt)">{{ formatTime(selectedApplication.createdAt) }}</p>
                </div>
                <div class="rounded-md border border-gray-100 bg-gray-50 px-3 py-2">
                  <p class="mb-1 text-xs font-medium text-gray-400">更新时间</p>
                  <p class="truncate text-sm font-semibold text-gray-800" :title="formatTime(selectedApplication.updatedAt)">{{ formatTime(selectedApplication.updatedAt) }}</p>
                </div>
              </div>
            </section>
            <section v-if="isPayment || selectedApplication?.status === completedStage || (!selectedApplication && form.directComplete)" class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="mb-5 flex items-center justify-between gap-3">
                <div class="flex items-center gap-2">
                  <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
                  <h4 class="text-[13px] font-semibold text-gray-900">{{ isPayment ? '收款附件（选填）' : '上传开票' }}</h4>
                </div>
                <span v-if="form.attachment?.name" class="text-xs font-medium text-emerald-600">已上传</span>
              </div>
              <input ref="attachmentInput" type="file" class="sr-only" accept=".pdf,.png,.jpg,.jpeg" :disabled="!isEditing || uploading" @change="onAttachmentInput" />
              <div
                v-if="isEditing"
                class="overflow-hidden rounded-md border-2 border-dashed transition-colors"
                :class="attachmentDragActive ? 'border-blue-400 bg-blue-50 ring-2 ring-blue-100' : 'border-slate-300 bg-slate-50/50 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100'"
                @dragenter.prevent="onAttachmentDragEnter"
                @dragover.prevent
                @dragleave.prevent="onAttachmentDragLeave"
                @drop.prevent="onAttachmentDrop"
              >
                <button type="button" class="flex min-h-24 w-full flex-col items-center justify-center gap-1.5 px-3 py-3 text-slate-500 transition-colors hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:opacity-60" :disabled="uploading" @click="triggerAttachment">
                  <Loader2 v-if="uploading" class="h-5 w-5 animate-spin" />
                  <Upload v-else class="h-5 w-5" />
                  <span class="text-xs font-semibold">{{ uploading ? '上传中...' : `选择${financeNoun}附件` }}</span>
                  <span class="text-[11px] font-medium text-slate-400">PDF、PNG、JPG，最大10MB</span>
                </button>
              </div>
              <div v-if="form.attachment?.name" class="mt-3 flex min-h-11 items-center gap-2 rounded-md border border-gray-100 bg-gray-50 px-3 py-2">
                <Paperclip class="h-4 w-4 shrink-0 text-slate-400" />
                <span class="min-w-0 flex-1 truncate text-xs font-semibold text-slate-700" :title="form.attachment.name">{{ form.attachment.name }}</span>
                <span class="shrink-0 text-[11px] text-slate-400">{{ formatAttachmentSize(form.attachment.size) }}</span>
                <span v-if="form.attachment.uploadedBy" class="hidden shrink-0 text-[11px] text-slate-400 sm:inline">{{ form.attachment.uploadedBy }}</span>
                <span v-if="form.attachment.uploadedAt" class="hidden shrink-0 text-[11px] text-slate-400 md:inline">{{ formatTime(form.attachment.uploadedAt) }}</span>
              </div>
              <div v-else-if="!isEditing" class="flex min-h-20 items-center justify-center rounded-md border border-dashed border-gray-200 bg-gray-50 text-xs font-medium text-gray-400">暂无{{ financeNoun }}附件</div>
            </section>
          </form>
        </div>
        <footer data-ai-component="finance-drawer-footer" class="relative z-20 flex items-center justify-center border-t border-gray-100 bg-white px-6 py-4 shadow-[0_-4px_20px_-8px_rgba(0,0,0,0.05)]">
          <div class="flex flex-wrap items-center justify-center gap-2">
            <button v-if="selectedApplication && selectedApplication.status === stages[0] && !isEditing && selectedApplication.canEdit" :id="`${props.financeKind}-delete-trigger`" type="button" class="inline-flex h-9 items-center gap-1.5 rounded-lg border border-red-100 bg-white px-5 py-1.5 text-[13px] font-bold text-red-500 transition-all hover:bg-red-50" aria-haspopup="dialog" :aria-expanded="deleteConfirmOpen" @click="deleteConfirmOpen = true"><Trash2 class="h-3.5 w-3.5" />作废</button>
            <template v-if="isEditing">
              <button type="button" class="h-9 rounded-lg bg-gray-100 px-5 py-1.5 text-[13px] font-bold text-gray-600 transition-all hover:bg-gray-200" @click="cancelEdit">取消</button>
              <button type="button" :data-ai-action="`${props.financeKind}.record.save`" class="inline-flex h-9 items-center gap-1.5 rounded-lg bg-blue-600 px-6 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300 disabled:shadow-none" :disabled="saving" @click="save"><Loader2 v-if="saving" class="h-3.5 w-3.5 animate-spin" /><Save v-else class="h-3.5 w-3.5" />{{ saving ? '保存中...' : (selectedApplication ? '保存' : (isPayment ? '保存收款' : (form.directComplete ? '保存并开票' : '保存开票申请'))) }}</button>
            </template>
            <template v-else-if="selectedApplication?.canEdit">
              <button type="button" class="inline-flex h-9 items-center gap-1.5 rounded-lg bg-blue-600 px-6 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700" @click="startEdit"><Pencil class="h-3.5 w-3.5" />编辑</button>
              <button v-if="!isPayment && selectedApplication.status === stages[0]" id="invoice-issue-dialog-trigger" type="button" data-ai-action="invoice.record.issue.open" class="inline-flex h-9 items-center gap-1.5 rounded-lg bg-emerald-600 px-6 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-emerald-700" @click="openIssueDialog"><ReceiptText class="h-3.5 w-3.5" />去开票</button>
            </template>
          </div>
        </footer>
      </aside>
      <div v-if="deleteConfirmOpen" class="fixed inset-0 z-[2147483647] flex justify-end">
        <div class="flex h-full w-full max-w-[1180px] items-end px-5 pb-16">
          <section ref="deleteDialogRef" class="w-full rounded-md border border-red-200 bg-white p-4 shadow-xl outline-none" role="alertdialog" aria-modal="true" :aria-labelledby="`${props.financeKind}-delete-dialog-title`" :aria-describedby="`${props.financeKind}-delete-dialog-description`" tabindex="-1" @keydown="handleDeleteDialogKeydown">
            <h3 :id="`${props.financeKind}-delete-dialog-title`" class="text-sm font-semibold text-slate-800">确认作废这条{{ financeNoun }}记录？</h3>
            <p :id="`${props.financeKind}-delete-dialog-description`" class="mt-1 text-xs leading-5 text-slate-500">作废后不会计入合同历史{{ financeNoun }}金额。</p>
            <div class="mt-3 flex justify-end gap-2">
              <button type="button" data-delete-cancel class="h-8 rounded-md border border-slate-200 px-3 text-xs font-medium text-slate-600" :disabled="deleting" @click="closeDeleteConfirm">取消</button>
              <button type="button" class="h-8 rounded-md bg-red-600 px-3 text-xs font-medium text-white disabled:opacity-60" :disabled="deleting" @click="removeApplication">{{ deleting ? '作废中...' : '确认作废' }}</button>
            </div>
          </section>
        </div>
      </div>
      <div v-if="contractPickerOpen" class="fixed inset-0 z-[2147483646] flex items-center justify-center bg-slate-950/45 p-4" v-backdrop-dismiss="closeContractPicker">
        <section ref="contractPickerDialogRef" tabindex="-1" role="dialog" aria-modal="true" :aria-labelledby="`${props.financeKind}-contract-picker-title`" :aria-describedby="`${props.financeKind}-contract-picker-description`" class="flex max-h-[min(720px,calc(100vh-32px))] flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-2xl outline-none" :class="isPayment ? 'w-[min(860px,calc(100vw-32px))]' : 'w-[min(1080px,calc(100vw-32px))]'" @keydown="handleContractPickerDialogKeydown">
          <header class="flex shrink-0 items-start justify-between gap-4 border-b border-slate-200 px-5 py-4">
            <div class="min-w-0">
              <h3 :id="`${props.financeKind}-contract-picker-title`" class="text-base font-bold text-slate-900">绑定合同</h3>
              <p :id="`${props.financeKind}-contract-picker-description`" class="mt-1 truncate text-xs text-slate-500" :title="form.customerName">{{ form.customerName }} · 按签订日期从新到旧排列</p>
            </div>
            <button type="button" class="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="关闭绑定合同弹窗" @click="closeContractPicker"><X class="h-5 w-5" /></button>
          </header>
          <div v-if="!customerContracts.length" class="flex min-h-48 flex-1 items-center justify-center px-6 text-center text-sm text-slate-400">该客户暂无可绑定合同</div>
          <div v-else class="min-h-0 flex-1 overflow-auto">
            <div :class="isPayment ? 'min-w-[760px]' : 'min-w-[1000px]'">
              <div class="sticky top-0 z-10 grid items-center gap-3 border-b border-slate-200 bg-slate-50 px-4 py-2.5 text-xs font-bold text-slate-600" :class="isPayment ? 'grid-cols-[40px_minmax(0,1.5fr)_minmax(120px,0.8fr)_110px_130px_130px]' : 'grid-cols-[40px_minmax(0,1.5fr)_minmax(120px,0.8fr)_110px_125px_125px_90px_130px]'">
                <span class="text-center">选择</span><span>合同名称</span><span>合同编号</span><span class="text-center">签订日期</span><span class="text-right">合同金额</span><span v-if="!isPayment" class="text-right">已开金额</span><span v-if="!isPayment" class="text-right">已开比例</span><span class="text-right">可{{ isPayment ? '收' : '开票' }}余额</span>
              </div>
              <button
                v-for="contract in customerContracts"
                :key="contract.id"
                type="button"
                data-contract-picker-option
                class="grid w-full items-center gap-3 border-b border-slate-100 px-4 py-3 text-left transition-colors last:border-b-0 disabled:cursor-not-allowed"
                :class="[
                  isPayment ? 'grid-cols-[40px_minmax(0,1.5fr)_minmax(120px,0.8fr)_110px_130px_130px]' : 'grid-cols-[40px_minmax(0,1.5fr)_minmax(120px,0.8fr)_110px_125px_125px_90px_130px]',
                  contractPickerSelectedIdSet.has(String(contract.id))
                    ? 'bg-blue-50 text-blue-800'
                    : contractSummary(contract).remaining > 0
                      ? 'bg-white text-slate-700 hover:bg-slate-50'
                      : 'bg-slate-50 text-slate-400 opacity-70',
                ]"
                :disabled="!contractPickerSelectedIdSet.has(String(contract.id)) && contractSummary(contract).remaining <= 0"
                :aria-pressed="contractPickerSelectedIdSet.has(String(contract.id))"
                @click="toggleContractPickerSelection(contract)"
              >
                <span class="mx-auto inline-flex h-5 w-5 items-center justify-center rounded border" :class="contractPickerSelectedIdSet.has(String(contract.id)) ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 bg-white text-transparent'"><Check class="h-3.5 w-3.5" /></span>
                <span class="min-w-0"><span class="block truncate text-xs font-bold" :title="contract.name || '未命名项目'">{{ contract.name || '未命名项目' }}</span><span v-if="contractSummary(contract).remaining <= 0" class="mt-0.5 block text-[11px]">暂无可{{ isPayment ? '收' : '开票' }}余额</span></span>
                <span class="truncate text-xs" :title="contract.contractNo || '无合同编号'">{{ contract.contractNo || '无合同编号' }}</span>
                <span class="text-center text-xs tabular-nums">{{ contractDateLabel(contract) }}</span>
                <span class="text-right text-xs font-semibold tabular-nums">{{ money(contract.contractAmount) }}</span>
                <span v-if="!isPayment" class="text-right text-xs font-semibold tabular-nums">{{ money(contractSummary(contract).history) }}</span>
                <span v-if="!isPayment" class="text-right text-xs font-semibold tabular-nums">{{ contractCompletedRatio(contract) }}</span>
                <span class="text-right text-xs font-semibold tabular-nums">{{ money(contractSummary(contract).remaining) }}</span>
              </button>
            </div>
          </div>
          <footer class="flex shrink-0 items-center justify-between gap-4 border-t border-slate-200 bg-slate-50 px-5 py-3">
            <span class="text-xs text-slate-500">已选择 <strong class="font-bold tabular-nums text-slate-800">{{ contractPickerSelectedIds.length }}</strong> 份合同</span>
            <div class="flex items-center gap-2">
              <button type="button" class="h-9 rounded-md border border-slate-200 bg-white px-4 text-sm font-semibold text-slate-600 hover:bg-slate-50" @click="closeContractPicker">取消</button>
              <button type="button" :data-ai-action="`${props.financeKind}.contract.bind.confirm`" class="inline-flex h-9 items-center gap-1.5 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700" @click="confirmContractBinding"><Link2 class="h-4 w-4" />确认绑定</button>
            </div>
          </footer>
        </section>
      </div>
      <div v-if="issueDialogOpen" class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/55 p-4" v-backdrop-dismiss="closeIssueDialog">
        <section ref="issueDialogRef" tabindex="-1" role="dialog" aria-modal="true" aria-labelledby="invoice-issue-dialog-title" aria-describedby="invoice-issue-dialog-description" class="w-[min(560px,calc(100vw-32px))] overflow-hidden rounded-lg border border-slate-200 bg-white shadow-2xl outline-none" @keydown="handleIssueDialogKeydown">
          <header class="flex items-start justify-between gap-4 border-b border-slate-200 px-5 py-4">
            <div class="min-w-0">
              <h3 id="invoice-issue-dialog-title" class="text-base font-bold text-slate-900">开票登记</h3>
              <p id="invoice-issue-dialog-description" class="mt-1 truncate text-xs text-slate-500" :title="selectedApplication?.customerName">{{ selectedApplication?.customerName || '-' }} · {{ money(selectedApplication?.totalAmount) }}</p>
            </div>
            <button type="button" data-issue-dialog-close class="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:opacity-50" aria-label="关闭开票登记弹窗" :disabled="issueSubmitting" @click="closeIssueDialog"><X class="h-5 w-5" /></button>
          </header>
          <div class="space-y-4 px-5 py-5">
            <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">发票号（选填）
              <input v-model.trim="issueInvoiceNumber" maxlength="128" class="h-10 rounded-md border border-slate-300 bg-white px-3 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="可暂不填写" />
            </label>
            <div>
              <div class="mb-1.5 flex items-center gap-1 text-xs font-semibold text-slate-600">开票附件<span class="text-red-500">*</span></div>
              <input ref="issueFileInput" type="file" class="sr-only" accept=".pdf,.png,.jpg,.jpeg" @change="onIssueFileInput" />
              <div class="overflow-hidden rounded-md border-2 border-dashed transition-colors" :class="issueDragActive ? 'border-blue-400 bg-blue-50 ring-2 ring-blue-100' : 'border-slate-300 bg-slate-50/50 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100'" @dragenter.prevent="onIssueDragEnter" @dragover.prevent @dragleave.prevent="onIssueDragLeave" @drop.prevent="onIssueDrop">
                <button type="button" class="flex min-h-28 w-full flex-col items-center justify-center gap-1.5 px-3 py-3 text-slate-500 transition-colors hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:opacity-60" :disabled="issueSubmitting" @click="issueFileInput?.click()">
                  <Upload class="h-5 w-5" />
                  <span class="text-xs font-semibold">{{ issueFile ? '重新选择开票文件' : '选择开票文件' }}</span>
                  <span class="text-[11px] font-medium text-slate-400">PDF、PNG、JPG，最大10MB</span>
                </button>
              </div>
              <div v-if="issueFile" class="mt-3 flex min-h-11 items-center gap-2 rounded-md border border-gray-100 bg-gray-50 px-3 py-2">
                <Paperclip class="h-4 w-4 shrink-0 text-slate-400" />
                <span class="min-w-0 flex-1 truncate text-xs font-semibold text-slate-700" :title="issueFile.name">{{ issueFile.name }}</span>
                <span class="shrink-0 text-[11px] text-slate-400">{{ formatAttachmentSize(issueFile.size) }}</span>
              </div>
            </div>
            <div v-if="issueError" class="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm leading-5 text-red-600" role="alert">{{ issueError }}</div>
          </div>
          <footer class="flex items-center justify-end gap-2 border-t border-slate-200 bg-slate-50 px-5 py-3">
            <button type="button" class="h-9 rounded-md border border-slate-200 bg-white px-4 text-sm font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50" :disabled="issueSubmitting" @click="closeIssueDialog">取消</button>
            <button type="button" data-ai-action="invoice.record.issue.confirm" class="inline-flex h-9 items-center gap-1.5 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300" :disabled="issueSubmitting" @click="confirmIssueInvoice"><Loader2 v-if="issueSubmitting" class="h-4 w-4 animate-spin" /><ReceiptText v-else class="h-4 w-4" />{{ issueSubmitting ? '登记中...' : '确认开票' }}</button>
          </footer>
        </section>
      </div>
      <div v-if="discardConfirmOpen" class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/55 p-4"><section ref="discardDialogRef" class="w-[min(420px,calc(100vw-32px))] rounded-lg border border-slate-200 bg-white p-5 shadow-2xl outline-none" role="alertdialog" aria-modal="true" :aria-labelledby="`discard-${props.financeKind}-title`" tabindex="-1" @keydown="handleDiscardDialogKeydown"><h3 :id="`discard-${props.financeKind}-title`" class="text-sm font-bold text-slate-900">是否放弃修改</h3><p class="mt-2 text-xs leading-5 text-slate-500">当前{{ financeNoun }}记录还有未保存内容，离开后本次修改不会保留。</p><div class="mt-5 flex justify-end gap-2"><button type="button" data-discard-cancel class="h-9 rounded-md border border-slate-200 px-3 text-sm font-medium text-slate-600 hover:bg-slate-50" @click="closeDiscardConfirm">继续编辑</button><button type="button" class="h-9 rounded-md bg-red-600 px-4 text-sm font-semibold text-white hover:bg-red-700" @click="discardAndClose">确认放弃</button></div></section></div>
    </div>
  </Teleport>
</template>

<style scoped>
.invoice-party-grid > section {
  border: 0;
  border-bottom: 1px solid #f1f5f9;
  border-radius: 0;
  background: transparent;
  padding: 0.5rem 0;
  box-shadow: none;
}

.invoice-party-grid > section > div:first-child {
  margin-bottom: 0.75rem;
}

.invoice-party-grid > section > div:first-child h3 {
  color: #6b7280;
  font-size: 0.75rem;
  font-weight: 600;
}

.invoice-party-grid > section > div:first-child > span {
  display: none;
}

.invoice-party-grid > section label {
  color: #6b7280;
}

.invoice-party-grid input:not([type='checkbox']),
.invoice-party-grid textarea {
  border-color: #e5e7eb;
  border-radius: 0.375rem;
  background: #fff;
  color: #1f2937;
  font-size: 0.875rem;
}

.invoice-party-grid input:not([type='checkbox']) {
  height: 2.25rem;
}

.invoice-party-grid textarea {
  min-height: 2.25rem;
}

.invoice-party-grid .invoice-business-panel {
  margin-top: 0.75rem;
  border: 1px solid #f1f5f9;
  border-radius: 0.375rem;
  background: rgba(248, 250, 252, 0.7);
  padding: 0.75rem;
}
</style>
