<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import {
  Download,
  Loader2,
  Paperclip,
  Pencil,
  Plus,
  ReceiptText,
  RefreshCw,
  Save,
  Trash2,
  Upload,
  X,
} from '@lucide/vue';
import {
  createCrmExpenseRecord,
  deleteCrmExpenseAttachment,
  deleteCrmExpenseRecord,
  loadCompanyEntities,
  loadCrmContracts,
  loadCrmEmployeeDirectory,
  loadCrmExpenseRecord,
  loadCrmExpenseRecords,
  loadCustomers,
  updateCrmExpenseRecord,
  uploadCrmExpenseAttachments,
} from './crm-api_web.js';
import CrmDateField from './CrmDateField.vue';
import CrmSearchableSelect from './CrmSearchableSelect.vue';
import CrmTableSearchField from './CrmTableSearchField.vue';
import TableFilterMenu from '@/components/examples/TableFilterMenu.vue';
import { readWorkspaceUrlPage, readWorkspaceUrlParam, replaceWorkspaceUrlParams } from '@/utils/workspaceUrlState';
import { useDialogFocus } from '@/composables/useDialogFocus';

const props = defineProps({
  crmPermission: { type: Object, default: () => ({}) },
  drawerOnly: { type: Boolean, default: false },
});
const emit = defineEmits(['closed', 'saved']);

const stages = ['全部', '待分摊', '分摊中', '已归集'];
const expenseTypes = ['差旅费', '招待费', '运输费', '材料费', '服务费', '办公费', '其他'];
const allocationLevels = [
  { value: 'salesperson', label: '业务员' },
  { value: 'customer', label: '客户' },
  { value: 'contract', label: '合同' },
];

const expenses = ref([]);
const employees = ref([]);
const customers = ref([]);
const contracts = ref([]);
const companyEntities = ref([]);
const defaultCompanyEntityId = ref('');
const loading = ref(false);
const referenceLoading = ref(false);
const referenceError = ref('');
const customerSearchLoading = ref(false);
const contractSearchLoading = ref(false);
const customerSearchError = ref('');
const contractSearchError = ref('');
const saving = ref(false);
const deleting = ref(false);
const loadError = ref('');
const drawerError = ref('');
const activeStage = ref(0);
const page = ref(1);
const query = ref('');
const listFilters = reactive({
  name: '',
  expenseType: '',
  expenseDate: '',
  companyName: '',
  totalAmount: '',
  allocatedAmount: '',
  remainingAmount: '',
  status: '',
  createdByName: '',
  updatedAt: '',
});
const orderContextNo = ref('');
const crmCustomerContextId = ref('');
const resolvedContextContract = ref(null);
const drawerOpen = ref(false);
const selectedExpense = ref(null);
const detailEditing = ref(false);
const originalForm = ref(null);
const discardConfirmOpen = ref(false);
const deleteConfirmOpen = ref(false);
const pendingDiscardAction = ref('');
const attachmentInput = ref(null);
const attachmentDragActive = ref(false);
const pendingFiles = ref([]);
const removedAttachmentIds = ref([]);
const drawerDialogRef = ref(null);
const attachmentSelectButtonRef = ref(null);
const attachmentDeleteTarget = ref(null);
const attachmentDeleteDialogRef = ref(null);
const attachmentDeleteCancelButtonRef = ref(null);
const attachmentDeleteConfirmButtonRef = ref(null);
const recordDeleteDialogRef = ref(null);
const recordDeleteCancelButtonRef = ref(null);
const recordDeleteConfirmButtonRef = ref(null);
const discardDialogRef = ref(null);
const stageTabRefs = ref([]);
let listDragState = null;
let attachmentDragDepth = 0;
let attachmentDeleteTrigger = null;
let recordDeleteTrigger = null;
let workspaceMounted = false;
let restoringWorkspaceState = false;
let referencesLoaded = false;
let customerSearchTimer = 0;
let contractSearchTimer = 0;
let referenceLoadPromise = null;
let customerSearchSequence = 0;
let contractSearchSequence = 0;
let listRequestSequence = 0;
let drawerOpenSequence = 0;
const referenceAvailability = reactive({
  employees: false,
  customers: false,
  contracts: false,
  companies: false,
});

const REFERENCE_PAGE_SIZE = 50;
const MAX_ALLOCATION_ROWS = 200;
const MAX_MONEY = 99999999999999.99;
const MAX_ATTACHMENT_COUNT = 30;
const MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024;
const MAX_ATTACHMENT_TOTAL_SIZE = 100 * 1024 * 1024;
const listFilterUrlKeys = Object.freeze({
  name: 'expense-name',
  expenseType: 'expense-type',
  expenseDate: 'expense-date',
  companyName: 'expense-company',
  totalAmount: 'expense-total',
  allocatedAmount: 'expense-allocated',
  remainingAmount: 'expense-remaining',
  status: 'expense-status',
  createdByName: 'expense-registrar',
  updatedAt: 'expense-updated',
});

const { handleKeydown: handleExpenseDrawerKeydown } = useDialogFocus(drawerDialogRef, {
  open: drawerOpen,
  initialSelector: '[data-dialog-close]',
  fallbackFocusSelector: () => props.drawerOnly ? '#order-expense-ledger-title' : '#expense-list-title',
  onEscape: () => requestClose('close'),
  lockScroll: true,
});

const { handleKeydown: handleDiscardConfirmKeydown } = useDialogFocus(discardDialogRef, {
  open: discardConfirmOpen,
  initialSelector: '[data-discard-continue]',
  fallbackFocusSelector: '[data-dialog-close]',
  onEscape: cancelDiscardConfirm,
});

function today() {
  const date = new Date();
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

function clone(value) {
  if (!value || typeof value !== 'object') return value;
  try { return structuredClone(value); } catch { return JSON.parse(JSON.stringify(value)); }
}

function moneyNumber(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : 0;
}

function roundedMoney(value) {
  return Math.round((moneyNumber(value) + Number.EPSILON) * 100) / 100;
}

function money(value) {
  return `¥${moneyNumber(value).toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function text(value) {
  return String(value ?? '').trim() || '-';
}

function formatTime(value) {
  if (!value) return '-';
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return String(value);
  return date.toLocaleString('zh-CN', { hour12: false });
}

function formatSize(value) {
  const size = Number(value || 0);
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

function emptyAllocation() {
  return {
    id: `draft-${Date.now()}-${Math.random().toString(16).slice(2)}`,
    targetLevel: 'salesperson',
    targetId: '',
    amount: '',
  };
}

function emptyForm() {
  return {
    name: '',
    expenseType: '其他',
    expenseDate: today(),
    companyEntityId: '',
    totalAmount: '',
    note: '',
    allocations: [],
    attachments: [],
  };
}

const form = reactive(emptyForm());
const isEditing = computed(() => !selectedExpense.value || detailEditing.value);
const canCreate = computed(() => Boolean(props.crmPermission?.canAccessCrm ?? true));
const allocatedAmount = computed(() => roundedMoney(
  form.allocations.reduce((sum, row) => sum + moneyNumber(row.amount), 0),
));
const remainingAmount = computed(() => Math.max(0, roundedMoney(moneyNumber(form.totalAmount) - allocatedAmount.value)));
const allocationOverAmount = computed(() => Math.max(0, roundedMoney(allocatedAmount.value - moneyNumber(form.totalAmount))));
function coreFormValue(value) {
  if (!value) return null;
  return {
    name: value.name,
    expenseType: value.expenseType,
    expenseDate: value.expenseDate,
    companyEntityId: value.companyEntityId,
    totalAmount: value.totalAmount,
    note: value.note,
    allocations: value.allocations,
  };
}

const coreFormChanged = computed(() => Boolean(
  drawerOpen.value
  && originalForm.value
  && JSON.stringify(coreFormValue(form)) !== JSON.stringify(coreFormValue(originalForm.value))
));
const formChanged = computed(() => Boolean(
  drawerOpen.value
  && originalForm.value
  && (
    coreFormChanged.value
    || pendingFiles.value.length
    || removedAttachmentIds.value.length
  ),
));

function includesFilter(value, filterValue) {
  const keyword = String(filterValue || '').trim().toLowerCase();
  return !keyword || String(value ?? '').toLowerCase().includes(keyword);
}

function includesMoneyFilter(value, filterValue) {
  const keyword = String(filterValue || '').trim().toLowerCase();
  if (!keyword) return true;
  const numericValue = Number(value);
  return String(value ?? '').toLowerCase().includes(keyword)
    || (Number.isFinite(numericValue) && numericValue.toFixed(2).includes(keyword));
}

const filteredExpenses = computed(() => {
  const keyword = query.value.trim().toLowerCase();
  const status = stages[activeStage.value];
  return expenses.value.filter((item) => {
    if (status !== '全部' && String(item.status || '') !== status) return false;
    if (!includesFilter(item.name, listFilters.name)) return false;
    if (listFilters.expenseType && String(item.expenseType || '') !== listFilters.expenseType) return false;
    if (!includesFilter(item.expenseDate, listFilters.expenseDate)) return false;
    if (!includesFilter(item.companyName, listFilters.companyName)) return false;
    if (!includesMoneyFilter(item.totalAmount, listFilters.totalAmount)) return false;
    if (!includesMoneyFilter(item.allocatedAmount, listFilters.allocatedAmount)) return false;
    if (!includesMoneyFilter(item.remainingAmount, listFilters.remainingAmount)) return false;
    if (listFilters.status && String(item.status || '') !== listFilters.status) return false;
    if (!includesFilter(item.createdByName, listFilters.createdByName)) return false;
    if (!includesFilter(formatTime(item.updatedAt), listFilters.updatedAt)) return false;
    if (!keyword) return true;
    return [
      item.name,
      item.expenseType,
      item.companyName,
      item.createdByName,
      item.note,
      ...(item.allocations || []).flatMap((row) => [
        row.salespersonName,
        row.customerName,
        row.contractNo,
        row.projectName,
      ]),
    ].some(value => String(value || '').toLowerCase().includes(keyword));
  });
});
const totalPages = computed(() => Math.max(1, Math.ceil(filteredExpenses.value.length / 20)));
const safePage = computed(() => Math.min(page.value, totalPages.value));
const pagedExpenses = computed(() => filteredExpenses.value.slice((safePage.value - 1) * 20, safePage.value * 20));
const stageCounts = computed(() => stages.map(stage => (
  stage === '全部' ? expenses.value.length : expenses.value.filter(item => item.status === stage).length
)));
const listFiltersActive = computed(() => Boolean(
  query.value.trim() || Object.values(listFilters).some(value => String(value || '').trim()),
));

const employeeOptions = computed(() => employees.value.map(employee => ({
  value: String(employee.userId || employee.id || ''),
  label: String(employee.name || employee.userName || employee.userId || employee.id || ''),
  searchText: [employee.name, employee.userId, ...(employee.departments || []).map(item => item.name)].join(' '),
})).filter(option => option.value && option.label));
const customerOptions = computed(() => customers.value.map(customer => ({
  value: String(customer.id || customer.customerId || ''),
  label: String(customer.shortName || customer.name || customer.customerName || ''),
  searchText: [customer.fullName, customer.owner, customer.province, customer.city].join(' '),
})).filter(option => option.value && option.label));
const contractOptions = computed(() => contracts.value.map(contract => ({
  value: String(contract.id || contract.contractId || ''),
  label: `${String(contract.name || contract.projectName || '未命名项目')} · ${String(contract.contractNo || '无合同编号')}`,
  searchText: [contract.customerName, contract.owner, contract.contractNo, contract.name, contract.projectName].join(' '),
})).filter(option => option.value));
const companyOptions = computed(() => companyEntities.value.map(entity => ({
  value: entity.id,
  label: String(entity.companyName || entity.name || ''),
  searchText: [entity.companyName, entity.taxNumber].join(' '),
})).filter(option => option.value !== '' && option.label));
const typeOptions = computed(() => expenseTypes.map(value => ({ value, label: value })));
const statusFilterOptions = computed(() => stages.slice(1).map(value => ({ value, label: value })));

function syncExpenseStateToUrl() {
  if (props.drawerOnly) return;
  const params = {
    'expense-stage': activeStage.value ? stages[activeStage.value] : '',
    'expense-q': query.value,
    'expense-page': page.value > 1 ? page.value : '',
    'expense-order': '',
    'expense-order-no': orderContextNo.value,
    'expense-crm-customer': crmCustomerContextId.value,
    orderNo: '',
    crmCustomerId: '',
    customerId: '',
  };
  Object.entries(listFilterUrlKeys).forEach(([key, urlKey]) => {
    params[urlKey] = listFilters[key];
  });
  replaceWorkspaceUrlParams(params);
}

function restoreExpenseStateFromUrl() {
  if (props.drawerOnly) return;
  restoringWorkspaceState = true;
  const requestedStage = readWorkspaceUrlParam('expense-stage');
  const stageIndex = stages.indexOf(requestedStage);
  activeStage.value = stageIndex >= 0 ? stageIndex : 0;
  orderContextNo.value = String(
    readWorkspaceUrlParam('expense-order')
    || readWorkspaceUrlParam('orderNo')
    || readWorkspaceUrlParam('expense-order-no'),
  ).trim();
  crmCustomerContextId.value = String(
    readWorkspaceUrlParam('expense-crm-customer')
    || readWorkspaceUrlParam('crmCustomerId')
    || readWorkspaceUrlParam('customerId'),
  ).trim();
  query.value = readWorkspaceUrlParam('expense-q');
  Object.entries(listFilterUrlKeys).forEach(([key, urlKey]) => {
    listFilters[key] = readWorkspaceUrlParam(urlKey);
  });
  page.value = readWorkspaceUrlPage('expense-page');
  restoringWorkspaceState = false;
}

function handleExpensePopstate() {
  if (!props.drawerOnly && workspaceMounted) {
    resolvedContextContract.value = null;
    restoreExpenseStateFromUrl();
    loadRows();
  }
}

watch([activeStage, query, listFilters], () => {
  if (restoringWorkspaceState) return;
  page.value = 1;
  syncExpenseStateToUrl();
}, { deep: true, flush: 'sync' });
watch(page, () => { if (!restoringWorkspaceState) syncExpenseStateToUrl(); }, { flush: 'sync' });

function statusClass(status) {
  if (status === '已归集') return 'border-emerald-200 bg-emerald-50 text-emerald-700';
  if (status === '分摊中') return 'border-blue-200 bg-blue-50 text-blue-700';
  return 'border-amber-200 bg-amber-50 text-amber-700';
}

function setStageTabRef(index, element) {
  if (element) stageTabRefs.value[index] = element;
}

function selectStage(index, { focus = false } = {}) {
  const nextIndex = (index + stages.length) % stages.length;
  activeStage.value = nextIndex;
  if (focus) nextTick(() => stageTabRefs.value[nextIndex]?.focus({ preventScroll: true }));
}

function handleStageTabKeydown(event, index) {
  let nextIndex = null;
  if (event.key === 'ArrowRight') nextIndex = index + 1;
  else if (event.key === 'ArrowLeft') nextIndex = index - 1;
  else if (event.key === 'Home') nextIndex = 0;
  else if (event.key === 'End') nextIndex = stages.length - 1;
  if (nextIndex === null) return;
  event.preventDefault();
  selectStage(nextIndex, { focus: true });
}

function clearListFilter(key) {
  if (Object.hasOwn(listFilters, key)) listFilters[key] = '';
}

function resetListFilters() {
  restoringWorkspaceState = true;
  query.value = '';
  Object.keys(listFilters).forEach((key) => {
    listFilters[key] = '';
  });
  page.value = 1;
  restoringWorkspaceState = false;
  syncExpenseStateToUrl();
}

function mergeReferenceRows(current, incoming, identity) {
  const merged = [...current];
  const positions = new Map(merged.map((item, index) => [String(identity(item) || ''), index]));
  for (const item of incoming || []) {
    const key = String(identity(item) || '');
    if (!key) continue;
    const index = positions.get(key);
    if (index === undefined) {
      positions.set(key, merged.length);
      merged.push(item);
    } else {
      const informativeValues = Object.fromEntries(Object.entries(item || {}).filter(([, value]) => (
        value !== null
        && value !== undefined
        && (typeof value !== 'string' || value.trim() !== '')
      )));
      merged[index] = { ...merged[index], ...informativeValues };
    }
  }
  return merged;
}

function rememberContract(contract) {
  if (!contract) return;
  contracts.value = mergeReferenceRows(contracts.value, [contract], item => item?.id || item?.contractId);
}

function rememberCompanyReference(source) {
  const id = String(source?.companyEntityId || source?.company_entity_id || '').trim();
  const companyName = String(
    source?.companyName
    || source?.sellerName
    || source?.signingCompany
    || '',
  ).trim();
  if (!id || !companyName) return;
  companyEntities.value = mergeReferenceRows(companyEntities.value, [{ id, companyName }], item => item?.id);
}

function rememberAllocationReferences(item) {
  for (const row of item?.allocations || []) {
    if (row.targetLevel === 'salesperson' && (row.salespersonUserId || row.targetId)) {
      employees.value = mergeReferenceRows(employees.value, [{
        id: row.salespersonUserId || row.targetId,
        userId: row.salespersonUserId || row.targetId,
        name: row.salespersonName || row.targetId,
      }], entry => entry?.userId || entry?.id);
    } else if (row.targetLevel === 'customer' && (row.customerId || row.targetId)) {
      customers.value = mergeReferenceRows(customers.value, [{
        id: row.customerId || row.targetId,
        customerId: row.customerId || row.targetId,
        name: row.customerName || row.targetId,
        shortName: row.customerName || row.targetId,
        owner: row.salespersonName || '',
      }], entry => entry?.id || entry?.customerId);
    } else if (row.targetLevel === 'contract' && (row.contractId || row.targetId)) {
      rememberContract({
        id: row.contractId || row.targetId,
        contractId: row.contractId || row.targetId,
        contractNo: row.contractNo || '',
        name: row.projectName || row.contractNo || row.targetId,
        projectName: row.projectName || '',
        customerName: row.customerName || '',
        owner: row.salespersonName || '',
      });
    }
  }
}

function applyForm(item = null) {
  const next = emptyForm();
  if (item) {
    Object.assign(next, {
      name: item.name || '',
      expenseType: item.expenseType || '其他',
      expenseDate: item.expenseDate || '',
      companyEntityId: item.companyEntityId || '',
      totalAmount: item.totalAmount ?? '',
      note: item.note || '',
      allocations: (item.allocations || []).map(row => ({
        id: row.id || row.allocationId || `row-${Math.random().toString(16).slice(2)}`,
        targetLevel: row.targetLevel || 'salesperson',
        targetId: row.targetId || (
          row.targetLevel === 'salesperson'
            ? row.salespersonUserId
            : row.targetLevel === 'customer'
              ? row.customerId
              : row.contractId
        ) || '',
        amount: row.amount ?? '',
      })),
      attachments: clone(item.attachments || []),
    });
  }
  rememberCompanyReference(item);
  rememberAllocationReferences(item);
  Object.assign(form, next);
  pendingFiles.value = [];
  removedAttachmentIds.value = [];
  originalForm.value = clone(form);
}

async function loadContractOptions(query = '') {
  const result = await loadCrmContracts({ q: String(query || '').trim(), page: 1, pageSize: REFERENCE_PAGE_SIZE });
  return result.items;
}

async function loadCustomerOptions(query = '') {
  const result = await loadCustomers({
    reference: 1,
    q: String(query || '').trim(),
    limit: REFERENCE_PAGE_SIZE,
    includeMeta: 0,
  });
  return result.customers;
}

async function resolveOrderContextContract() {
  if (!orderContextNo.value) return null;
  const cached = resolvedContextContract.value;
  if (cached && [cached.id, cached.contractId, cached.contractNo, cached.orderNo]
    .some(value => String(value || '').trim() === orderContextNo.value)) return cached;

  const candidates = await loadContractOptions(orderContextNo.value);
  const exact = candidates.find(item => [item?.id, item?.contractId, item?.contractNo, item?.orderNo]
    .some(value => String(value || '').trim() === orderContextNo.value));
  if (!exact) throw new Error(`未找到订单 ${orderContextNo.value} 对应的合同`);
  resolvedContextContract.value = exact;
  rememberContract(exact);
  return exact;
}

function queueCustomerSearch(query) {
  window.clearTimeout(customerSearchTimer);
  const keyword = String(query || '').trim();
  const sequence = ++customerSearchSequence;
  customerSearchLoading.value = true;
  customerSearchError.value = '';
  customerSearchTimer = window.setTimeout(() => searchCustomers(keyword, sequence), keyword ? 220 : 0);
}

async function searchCustomers(query, sequence) {
  try {
    const rows = await loadCustomerOptions(query);
    if (sequence === customerSearchSequence) {
      customers.value = mergeReferenceRows(customers.value, rows, item => item?.id || item?.customerId);
      referenceAvailability.customers = true;
    }
  } catch (error) {
    if (sequence === customerSearchSequence) customerSearchError.value = error?.message || '客户搜索失败';
  } finally {
    if (sequence === customerSearchSequence) customerSearchLoading.value = false;
  }
}

function queueContractSearch(query) {
  window.clearTimeout(contractSearchTimer);
  const keyword = String(query || '').trim();
  const sequence = ++contractSearchSequence;
  contractSearchLoading.value = true;
  contractSearchError.value = '';
  contractSearchTimer = window.setTimeout(() => searchContracts(keyword, sequence), keyword ? 220 : 0);
}

async function searchContracts(query, sequence) {
  try {
    const rows = await loadContractOptions(query);
    if (sequence === contractSearchSequence) {
      contracts.value = mergeReferenceRows(contracts.value, rows, item => item?.id || item?.contractId);
      referenceAvailability.contracts = true;
    }
  } catch (error) {
    if (sequence === contractSearchSequence) contractSearchError.value = error?.message || '合同搜索失败';
  } finally {
    if (sequence === contractSearchSequence) contractSearchLoading.value = false;
  }
}

async function loadReferences(force = false) {
  if (referenceLoadPromise) return referenceLoadPromise;
  if (referencesLoaded && !force) return true;
  referenceLoadPromise = (async () => {
    referenceLoading.value = true;
    referenceError.value = '';
    let companyListEmpty = false;
    try {
      const definitions = [
        { key: 'employees', label: '业务员', load: () => loadCrmEmployeeDirectory(), apply: value => { employees.value = mergeReferenceRows(employees.value, Array.isArray(value?.items) ? value.items : [], item => item?.userId || item?.id); } },
        { key: 'customers', label: '客户', load: () => loadCustomerOptions(), apply: value => { customers.value = mergeReferenceRows(customers.value, value, item => item?.id || item?.customerId); } },
        { key: 'contracts', label: '合同', load: () => loadContractOptions(), apply: value => { contracts.value = mergeReferenceRows(contracts.value, value, item => item?.id || item?.contractId); } },
        { key: 'companies', label: '我司主体', load: () => loadCompanyEntities(), apply: (value) => {
          const rows = Array.isArray(value) ? value : [];
          companyListEmpty = rows.length === 0;
          companyEntities.value = mergeReferenceRows(companyEntities.value, rows, item => item?.id);
          defaultCompanyEntityId.value = rows.length === 1 ? String(rows[0]?.id || '') : '';
        } },
      ];
      const results = await Promise.allSettled(definitions.map(item => item.load()));
      const failures = [];
      results.forEach((result, index) => {
        const definition = definitions[index];
        if (result.status === 'fulfilled') {
          try {
            definition.apply(result.value);
            referenceAvailability[definition.key] = true;
          } catch {
            failures.push(definition.label);
          }
        } else {
          failures.push(definition.label);
        }
      });
      referencesLoaded = Object.values(referenceAvailability).every(Boolean);
      if (failures.length) {
        referenceError.value = `部分选项加载失败：${failures.join('、')}。已加载的选项仍可使用。`;
      } else if (companyListEmpty) {
        referenceError.value = 'CRM 尚未配置可用的我司主体，请先在 CRM 中维护。';
      }
      return referencesLoaded;
    } finally {
      referenceLoading.value = false;
    }
  })();
  try {
    return await referenceLoadPromise;
  } finally {
    referenceLoadPromise = null;
  }
}

async function loadRows() {
  const requestSequence = ++listRequestSequence;
  loading.value = true;
  loadError.value = '';
  try {
    const contextContract = await resolveOrderContextContract();
    if (requestSequence !== listRequestSequence) return true;
    const contextContractId = String(contextContract?.id || contextContract?.contractId || '').trim();
    const first = await loadCrmExpenseRecords({
      page: 1,
      pageSize: 100,
      contractId: contextContractId,
      orderNo: orderContextNo.value,
      customerId: crmCustomerContextId.value,
    });
    const rows = [...first.items];
    for (let current = 2; current <= first.totalPages; current += 1) {
      if (requestSequence !== listRequestSequence) return true;
      const result = await loadCrmExpenseRecords({
        page: current,
        pageSize: 100,
        contractId: contextContractId,
        orderNo: orderContextNo.value,
        customerId: crmCustomerContextId.value,
      });
      rows.push(...result.items);
    }
    if (requestSequence !== listRequestSequence) return true;
    expenses.value = rows;
    return true;
  } catch (error) {
    if (requestSequence !== listRequestSequence) return true;
    loadError.value = error?.message || '费用记录加载失败';
    return false;
  } finally {
    if (requestSequence === listRequestSequence) loading.value = false;
  }
}

function applyContractPrefill(contract, { onlyEmpty = false } = {}) {
  const contractId = String(contract?.id || contract?.contractId || '').trim();
  if (!contractId) return;
  rememberContract(contract);
  if (!onlyEmpty || !form.allocations.length) {
    form.allocations = [{
      ...emptyAllocation(),
      targetLevel: 'contract',
      targetId: contractId,
      amount: '',
    }];
  }

  const companyEntityId = String(contract?.companyEntityId || '').trim();
  const signingCompany = String(contract?.sellerName || contract?.signingCompany || '').trim();
  rememberCompanyReference({ ...contract, companyEntityId, companyName: signingCompany });
  const company = companyEntities.value.find(item => (
    (companyEntityId && String(item?.id || '') === companyEntityId)
    || (signingCompany && String(item?.companyName || item?.name || '').trim() === signingCompany)
  ));
  if (!onlyEmpty || !form.companyEntityId) {
    if (company) form.companyEntityId = String(company.id || '');
    else if (companyEntityId) form.companyEntityId = companyEntityId;
  }
}

async function openCreate(contract = null, { referencesReady = false } = {}) {
  if (!canCreate.value) return false;
  const openSequence = ++drawerOpenSequence;
  selectedExpense.value = null;
  detailEditing.value = true;
  drawerError.value = '';
  deleteConfirmOpen.value = false;
  applyForm();
  drawerOpen.value = true;
  if (!referencesReady) await loadReferences();
  if (openSequence !== drawerOpenSequence || !drawerOpen.value || selectedExpense.value) return false;
  const contextualContract = contract || resolvedContextContract.value || (orderContextNo.value
    ? contracts.value.find(item => [item?.id, item?.contractId, item?.contractNo, item?.orderNo]
      .some(value => String(value || '').trim() === orderContextNo.value))
    : null);
  const allocationsWereEmpty = !form.allocations.length;
  const companyWasEmpty = !form.companyEntityId;
  if (contextualContract) applyContractPrefill(contextualContract, { onlyEmpty: true });
  if (!form.companyEntityId && defaultCompanyEntityId.value) {
    form.companyEntityId = defaultCompanyEntityId.value;
  }
  if (originalForm.value) {
    if (allocationsWereEmpty && contextualContract) originalForm.value.allocations = clone(form.allocations);
    if (companyWasEmpty) originalForm.value.companyEntityId = form.companyEntityId;
  }
  return true;
}

function clearOrderContext() {
  if (!orderContextNo.value && !crmCustomerContextId.value) return;
  orderContextNo.value = '';
  crmCustomerContextId.value = '';
  resolvedContextContract.value = null;
  page.value = 1;
  syncExpenseStateToUrl();
  loadRows();
}

async function showExpenseDetail(item, { referencesReady = false } = {}) {
  drawerOpenSequence += 1;
  selectedExpense.value = item;
  detailEditing.value = false;
  drawerError.value = '';
  deleteConfirmOpen.value = false;
  applyForm(item);
  drawerOpen.value = true;
  if (!referencesReady) await loadReferences();
  return true;
}

async function openDetail(event, item) {
  if (event.currentTarget.closest('.crm-expense-list-scroll')?.dataset.dragged === 'true') return false;
  return showExpenseDetail(item);
}

async function prepareExpenseDrawer() {
  if (!props.drawerOnly) {
    const loaded = await loadRows();
    if (!loaded) throw new Error(loadError.value || '费用页面加载失败');
  }
  await loadReferences();
}

async function openCreateForContract(contract) {
  if (!canCreate.value) throw new Error('当前账号无登记费用权限');
  const requestedId = String(contract?.id || contract?.contractId || '').trim();
  if (!requestedId) throw new Error('当前订单缺少订单标识');
  await prepareExpenseDrawer();
  rememberContract(contract);
  const loadedContract = contracts.value.find(item => (
    String(item?.id || item?.contractId || '') === requestedId
  ));
  return openCreate(
    { ...(loadedContract || {}), ...(contract || {}), id: requestedId },
    { referencesReady: true },
  );
}

async function openDetailForRecord(record) {
  const requestedId = String(record?.id || record?.expenseId || '').trim();
  if (!requestedId) throw new Error('费用记录缺少标识');
  const [loadedRecord] = await Promise.all([
    loadCrmExpenseRecord(requestedId),
    prepareExpenseDrawer(),
  ]);
  if (!loadedRecord) throw new Error('费用记录不存在或已删除');
  return showExpenseDetail(loadedRecord, { referencesReady: true });
}

function startEdit() {
  if (!selectedExpense.value?.canEdit) return;
  detailEditing.value = true;
  originalForm.value = clone(form);
}

function closeDrawer() {
  drawerOpenSequence += 1;
  const wasOpen = drawerOpen.value;
  drawerOpen.value = false;
  selectedExpense.value = null;
  detailEditing.value = false;
  originalForm.value = null;
  discardConfirmOpen.value = false;
  deleteConfirmOpen.value = false;
  pendingDiscardAction.value = '';
  drawerError.value = '';
  attachmentDeleteTarget.value = null;
  attachmentDeleteTrigger = null;
  recordDeleteTrigger = null;
  attachmentDragDepth = 0;
  attachmentDragActive.value = false;
  if (wasOpen) emit('closed');
}

function requestClose(action = 'close') {
  if (saving.value || deleting.value || attachmentDeleteTarget.value || deleteConfirmOpen.value) return;
  if (formChanged.value) {
    pendingDiscardAction.value = action;
    discardConfirmOpen.value = true;
    return;
  }
  if (action === 'cancel' && selectedExpense.value) {
    applyForm(selectedExpense.value);
    detailEditing.value = false;
    return;
  }
  closeDrawer();
}

function cancelDiscardConfirm() {
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
}

function discardChanges() {
  const action = pendingDiscardAction.value;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = '';
  if (action === 'cancel' && selectedExpense.value) {
    applyForm(selectedExpense.value);
    detailEditing.value = false;
  } else {
    closeDrawer();
  }
}

function addAllocation() {
  if (form.allocations.length >= MAX_ALLOCATION_ROWS) {
    drawerError.value = `单笔费用最多添加${MAX_ALLOCATION_ROWS}条分摊`;
    return;
  }
  form.allocations.push(emptyAllocation());
}

function removeAllocation(index) {
  form.allocations.splice(index, 1);
}

function changeAllocationLevel(row) {
  row.targetId = '';
}

function targetOptions(row) {
  if (row.targetLevel === 'customer') return customerOptions.value;
  if (row.targetLevel === 'contract') return contractOptions.value;
  return employeeOptions.value;
}

function targetEmptyText(row) {
  if (row.targetLevel === 'customer') return customerSearchError.value || '无匹配客户';
  if (row.targetLevel === 'contract') return contractSearchError.value || '无匹配合同';
  return referenceAvailability.employees ? '无匹配业务员' : '业务员选项加载失败，请重试';
}

function targetLabel(row) {
  return targetOptions(row).find(option => String(option.value) === String(row.targetId))?.label || '-';
}

function allocationMeta(row) {
  if (row.targetLevel === 'customer') {
    const customer = customers.value.find(item => String(item.id || item.customerId) === String(row.targetId));
    return customer ? `归属业务员：${customer.owner || '未配置'}` : '';
  }
  if (row.targetLevel === 'contract') {
    const contract = contracts.value.find(item => String(item.id || item.contractId) === String(row.targetId));
    return contract ? `${contract.customerName || '未关联客户'} · ${contract.owner || '未配置业务员'}` : '';
  }
  return '';
}

function visibleAttachments() {
  const removed = new Set(removedAttachmentIds.value);
  return form.attachments.filter(item => !removed.has(String(item.id || '')));
}

function validateFiles(fileList) {
  const files = Array.from(fileList || []);
  const allowed = new Set(['bmp', 'csv', 'doc', 'docx', 'gif', 'jpeg', 'jpg', 'pdf', 'png', 'ppt', 'pptx', 'rar', 'rtf', 'txt', 'webp', 'xls', 'xlsx', 'zip']);
  for (const file of files) {
    const suffix = String(file.name || '').split('.').pop().toLowerCase();
    if (!allowed.has(suffix)) throw new Error(`附件「${file.name}」的文件类型不支持`);
    if (Number(file.size || 0) <= 0) throw new Error(`附件「${file.name}」内容为空`);
    if (Number(file.size || 0) > MAX_ATTACHMENT_SIZE) throw new Error(`附件「${file.name}」不能超过10MB`);
  }
  const existingKeys = new Set(pendingFiles.value.map(file => `${file.name}:${file.size}:${file.lastModified}`));
  const uniqueFiles = files.filter((file) => {
    const key = `${file.name}:${file.size}:${file.lastModified}`;
    if (existingKeys.has(key)) return false;
    existingKeys.add(key);
    return true;
  });
  const nextCount = visibleAttachments().length + pendingFiles.value.length + uniqueFiles.length;
  if (nextCount > MAX_ATTACHMENT_COUNT) throw new Error(`单笔费用最多保留${MAX_ATTACHMENT_COUNT}个附件`);
  const nextSize = [...visibleAttachments(), ...pendingFiles.value, ...uniqueFiles]
    .reduce((sum, file) => sum + Number(file?.size || 0), 0);
  if (nextSize > MAX_ATTACHMENT_TOTAL_SIZE) throw new Error('单笔费用附件总大小不能超过100MB');
  return uniqueFiles;
}

function addPendingFiles(fileList) {
  drawerError.value = '';
  try {
    const files = validateFiles(fileList);
    pendingFiles.value.push(...files);
  } catch (error) {
    drawerError.value = error?.message || '附件选择失败';
  }
  if (attachmentInput.value) attachmentInput.value.value = '';
}

function markExistingAttachmentRemoved(attachment) {
  const id = String(attachment?.id || '');
  if (id && !removedAttachmentIds.value.includes(id)) removedAttachmentIds.value.push(id);
}

function requestRemoveExistingAttachment(attachment, event) {
  if (!isEditing.value || saving.value || deleting.value || !attachment?.id || attachmentDeleteTarget.value) return;
  attachmentDeleteTrigger = event?.currentTarget || document.activeElement;
  attachmentDeleteTarget.value = { kind: 'existing', item: clone(attachment) };
  nextTick(() => attachmentDeleteCancelButtonRef.value?.focus({ preventScroll: true }));
}

function requestRemovePendingFile(file, index, event) {
  if (!isEditing.value || saving.value || deleting.value || !file || attachmentDeleteTarget.value) return;
  attachmentDeleteTrigger = event?.currentTarget || document.activeElement;
  attachmentDeleteTarget.value = { kind: 'pending', item: file, index };
  nextTick(() => attachmentDeleteCancelButtonRef.value?.focus({ preventScroll: true }));
}

function cancelAttachmentDelete() {
  const focusTarget = attachmentDeleteTrigger;
  attachmentDeleteTarget.value = null;
  attachmentDeleteTrigger = null;
  nextTick(() => {
    if (focusTarget?.isConnected) focusTarget.focus({ preventScroll: true });
    else attachmentSelectButtonRef.value?.focus({ preventScroll: true });
  });
}

function confirmAttachmentDelete() {
  const target = attachmentDeleteTarget.value;
  if (!target?.item) return;
  attachmentDeleteTarget.value = null;
  attachmentDeleteTrigger = null;
  if (target.kind === 'pending') {
    const currentIndex = pendingFiles.value.indexOf(target.item);
    const fallbackIndex = Number(target.index);
    const removeIndex = currentIndex >= 0 ? currentIndex : fallbackIndex;
    if (removeIndex >= 0 && removeIndex < pendingFiles.value.length) pendingFiles.value.splice(removeIndex, 1);
  } else {
    markExistingAttachmentRemoved(target.item);
  }
  nextTick(() => attachmentSelectButtonRef.value?.focus({ preventScroll: true }));
}

function handleAttachmentDeleteKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopImmediatePropagation();
    cancelAttachmentDelete();
    return;
  }
  if (event.key !== 'Tab') return;
  const first = attachmentDeleteCancelButtonRef.value;
  const last = attachmentDeleteConfirmButtonRef.value;
  const focusInside = attachmentDeleteDialogRef.value?.contains(document.activeElement);
  if (event.shiftKey && (document.activeElement === first || !focusInside)) {
    event.preventDefault();
    last?.focus({ preventScroll: true });
  } else if (!event.shiftKey && (document.activeElement === last || !focusInside)) {
    event.preventDefault();
    first?.focus({ preventScroll: true });
  }
}

function requestExpenseDelete(event) {
  if (!selectedExpense.value || deleting.value || deleteConfirmOpen.value) return;
  recordDeleteTrigger = event?.currentTarget || document.activeElement;
  deleteConfirmOpen.value = true;
  nextTick(() => recordDeleteCancelButtonRef.value?.focus({ preventScroll: true }));
}

function cancelExpenseDelete() {
  if (deleting.value) return;
  const focusTarget = recordDeleteTrigger;
  deleteConfirmOpen.value = false;
  recordDeleteTrigger = null;
  nextTick(() => {
    if (focusTarget?.isConnected) focusTarget.focus({ preventScroll: true });
  });
}

function handleExpenseDeleteKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopImmediatePropagation();
    cancelExpenseDelete();
    return;
  }
  if (event.key !== 'Tab') return;
  event.stopPropagation();
  const first = recordDeleteCancelButtonRef.value;
  const last = recordDeleteConfirmButtonRef.value;
  const focusInside = recordDeleteDialogRef.value?.contains(document.activeElement);
  if (event.shiftKey && (document.activeElement === first || !focusInside)) {
    event.preventDefault();
    last?.focus({ preventScroll: true });
  } else if (!event.shiftKey && (document.activeElement === last || !focusInside)) {
    event.preventDefault();
    first?.focus({ preventScroll: true });
  }
}

function onAttachmentDragEnter() {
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
  addPendingFiles(event.dataTransfer?.files);
}

function payload() {
  return {
    name: String(form.name || '').trim(),
    expenseType: String(form.expenseType || '').trim(),
    expenseDate: form.expenseDate,
    companyEntityId: form.companyEntityId,
    totalAmount: form.totalAmount,
    note: String(form.note || '').trim(),
    allocations: form.allocations.map(row => ({
      targetLevel: row.targetLevel,
      targetId: row.targetId,
      amount: row.amount,
    })),
    updatedAt: selectedExpense.value?.updatedAt || '',
  };
}

function validateForm() {
  if (!String(form.name || '').trim()) return { message: '请填写费用名称', selector: '[data-ai-field="expense.name"]' };
  if (!form.expenseDate) return { message: '请选择费用日期', selector: '[data-ai-field="expense.date"]' };
  if (!form.companyEntityId) return { message: '请选择我司主体', selector: '[data-ai-field="expense.company"] input' };
  if (moneyNumber(form.totalAmount) <= 0) return { message: '费用总金额必须大于0', selector: '[data-ai-field="expense.total-amount"]' };
  if (!/^\d+(\.\d{1,2})?$/.test(String(form.totalAmount))) return { message: '费用总金额最多保留两位小数', selector: '[data-ai-field="expense.total-amount"]' };
  if (moneyNumber(form.totalAmount) > MAX_MONEY) return { message: '费用总金额超出允许范围', selector: '[data-ai-field="expense.total-amount"]' };
  const seenTargets = new Set();
  for (let index = 0; index < form.allocations.length; index += 1) {
    const row = form.allocations[index];
    if (!row.targetId) return { message: `请选择第${index + 1}条分摊目标`, selector: `[data-ai-field="expense.allocation.${index}.target"] input` };
    const key = `${row.targetLevel}:${row.targetId}`;
    if (seenTargets.has(key)) return { message: '同一分摊目标不能重复', selector: `[data-ai-field="expense.allocation.${index}.target"] input` };
    seenTargets.add(key);
    if (moneyNumber(row.amount) <= 0) return { message: `第${index + 1}条分摊金额必须大于0`, selector: `[data-ai-field="expense.allocation.${index}.amount"]` };
    if (!/^\d+(\.\d{1,2})?$/.test(String(row.amount))) return { message: `第${index + 1}条分摊金额最多保留两位小数`, selector: `[data-ai-field="expense.allocation.${index}.amount"]` };
    if (moneyNumber(row.amount) > MAX_MONEY) return { message: `第${index + 1}条分摊金额超出允许范围`, selector: `[data-ai-field="expense.allocation.${index}.amount"]` };
  }
  if (allocationOverAmount.value > 0) return { message: `分摊金额合计超过费用总金额${money(allocationOverAmount.value)}`, selector: '[data-ai-field="expense.total-amount"]' };
  return null;
}

async function focusValidationTarget(selector) {
  await nextTick();
  const target = drawerDialogRef.value?.querySelector(selector);
  target?.scrollIntoView?.({ block: 'center', behavior: 'smooth' });
  target?.focus?.({ preventScroll: true });
}

function attachmentSignature(item) {
  return `${String(item?.name || '')}:${Number(item?.size || 0)}`;
}

function attachmentCount(items, signature) {
  return (items || []).filter(item => attachmentSignature(item) === signature).length;
}

async function reloadSavedExpense(savedId) {
  const refreshed = await loadCrmExpenseRecord(savedId);
  if (refreshed && !props.drawerOnly) {
    const index = expenses.value.findIndex(item => String(item?.id || '') === String(savedId || ''));
    if (index >= 0) expenses.value.splice(index, 1, refreshed);
  }
  return refreshed;
}

function commitPersistedAttachments(attachments) {
  form.attachments = clone(attachments || []);
  originalForm.value = clone(form);
  if (selectedExpense.value) selectedExpense.value = { ...selectedExpense.value, attachments: clone(form.attachments) };
}

async function persistAttachmentChanges(saved) {
  for (const attachmentId of [...removedAttachmentIds.value]) {
    try {
      await deleteCrmExpenseAttachment(saved.id, attachmentId);
      form.attachments = form.attachments.filter(item => String(item?.id || '') !== String(attachmentId));
      removedAttachmentIds.value = removedAttachmentIds.value.filter(id => String(id) !== String(attachmentId));
      commitPersistedAttachments(form.attachments);
    } catch (error) {
      const refreshed = await reloadSavedExpense(saved.id).catch(() => null);
      if (!refreshed || (refreshed.attachments || []).some(item => String(item?.id || '') === String(attachmentId))) throw error;
      removedAttachmentIds.value = removedAttachmentIds.value.filter(id => String(id) !== String(attachmentId));
      commitPersistedAttachments(refreshed.attachments);
    }
  }

  for (const file of [...pendingFiles.value]) {
    const signature = attachmentSignature(file);
    const knownCount = attachmentCount(form.attachments, signature);
    try {
      const response = await uploadCrmExpenseAttachments(saved.id, [file]);
      const uploaded = Array.isArray(response?.items) ? response.items : [];
      pendingFiles.value = pendingFiles.value.filter(item => item !== file);
      commitPersistedAttachments([...form.attachments, ...uploaded]);
    } catch (error) {
      const refreshed = await reloadSavedExpense(saved.id).catch(() => null);
      if (!refreshed || attachmentCount(refreshed.attachments, signature) <= knownCount) throw error;
      pendingFiles.value = pendingFiles.value.filter(item => item !== file);
      commitPersistedAttachments(refreshed.attachments);
    }
  }
}

async function save() {
  const validation = validateForm();
  drawerError.value = validation?.message || '';
  if (validation) {
    focusValidationTarget(validation.selector);
    return;
  }
  if (referenceLoading.value) {
    drawerError.value = '费用选项仍在加载，请稍候再保存';
    return;
  }
  saving.value = true;
  let recordPersisted = false;
  let savePhase = 'record';
  try {
    const persistCoreRecord = !selectedExpense.value || coreFormChanged.value;
    let saved = persistCoreRecord
      ? selectedExpense.value
        ? await updateCrmExpenseRecord(selectedExpense.value.id, payload())
        : await createCrmExpenseRecord(payload())
      : selectedExpense.value;
    if (!saved?.id) throw new Error('费用记录保存成功，但未返回记录标识，请刷新后重试');
    recordPersisted = true;
    selectedExpense.value = { ...saved, attachments: clone(form.attachments) };
    originalForm.value = clone(form);
    emit('saved', saved);
    savePhase = 'attachments';
    await persistAttachmentChanges(saved);
    savePhase = 'reload';
    const listReloaded = props.drawerOnly ? true : await loadRows();
    saved = !props.drawerOnly && listReloaded
      ? expenses.value.find(item => String(item.id) === String(saved.id)) || selectedExpense.value
      : selectedExpense.value;
    selectedExpense.value = saved;
    detailEditing.value = false;
    applyForm(saved);
    if (!listReloaded) drawerError.value = `费用记录已保存，但列表刷新失败：${loadError.value || '请手动刷新列表'}`;
    if (props.drawerOnly) closeDrawer();
  } catch (error) {
    drawerError.value = recordPersisted && savePhase === 'attachments'
      ? `费用记录已保存，但附件处理失败：${error?.message || '请重试保存附件'}`
      : recordPersisted
        ? `费用记录已保存，但列表刷新失败：${error?.message || '请手动刷新列表'}`
        : error?.message || '费用记录保存失败';
  } finally {
    saving.value = false;
  }
}

async function removeExpense() {
  if (!selectedExpense.value) return;
  deleting.value = true;
  drawerError.value = '';
  try {
    const removed = { ...selectedExpense.value, deleted: true };
    await deleteCrmExpenseRecord(selectedExpense.value.id);
    deleteConfirmOpen.value = false;
    emit('saved', removed);
    closeDrawer();
    if (!props.drawerOnly) await loadRows();
  } catch (error) {
    drawerError.value = error?.message || '费用记录删除失败';
  } finally {
    deleting.value = false;
  }
}

function downloadAttachment(attachment) {
  if (attachment?.url) window.open(attachment.url, '_blank', 'noopener,noreferrer');
}

function listDragStart(event) {
  if (event.button !== 0 || event.target.closest('button,input,a,[data-crm-filter-surface]')) return;
  const container = event.currentTarget;
  listDragState = { startX: event.clientX, scrollLeft: container.scrollLeft, dragged: false };
  container.dataset.dragged = 'false';
}

function listDragMove(event) {
  if (!listDragState) return;
  const delta = event.clientX - listDragState.startX;
  if (Math.abs(delta) > 4) {
    listDragState.dragged = true;
    event.currentTarget.dataset.dragged = 'true';
  }
  event.currentTarget.scrollLeft = listDragState.scrollLeft - delta;
  if (listDragState.dragged) event.preventDefault();
}

function listDragEnd(event) {
  if (!listDragState) return;
  const container = event.currentTarget;
  const dragged = listDragState.dragged;
  listDragState = null;
  window.setTimeout(() => { container.dataset.dragged = 'false'; }, 80);
  if (dragged) event.preventDefault();
}

function openExpenseRowFromKeyboard(event, item) {
  if (!['Enter', ' '].includes(event.key)) return;
  event.preventDefault();
  openDetail(event, item);
}

function hasPendingChanges() {
  return formChanged.value;
}

defineExpose({
  loadRows,
  hasPendingChanges,
  openCreate: openCreateForContract,
  openDetail: openDetailForRecord,
});
if (!props.drawerOnly) restoreExpenseStateFromUrl();
onMounted(() => {
  if (props.drawerOnly) return;
  workspaceMounted = true;
  window.addEventListener('popstate', handleExpensePopstate);
  syncExpenseStateToUrl();
  loadRows();
});
onBeforeUnmount(() => {
  window.clearTimeout(customerSearchTimer);
  window.clearTimeout(contractSearchTimer);
  customerSearchSequence += 1;
  contractSearchSequence += 1;
  listRequestSequence += 1;
  if (props.drawerOnly) return;
  workspaceMounted = false;
  window.removeEventListener('popstate', handleExpensePopstate);
});
</script>

<template>
  <div v-if="!props.drawerOnly" class="flex h-full min-h-0 flex-col">
    <nav class="flex h-12 shrink-0 items-stretch border-b border-slate-200 bg-white px-3 sm:px-4" aria-label="费用归集状态">
      <div class="flex min-w-0 items-stretch gap-1" role="tablist" aria-label="费用归集状态">
        <button
          v-for="(stage, index) in stages"
          :ref="element => setStageTabRef(index, element)"
          :id="`expense-stage-tab-${index}`"
          :key="stage"
          type="button"
          role="tab"
          class="relative inline-flex min-w-[104px] shrink-0 items-center justify-center gap-2 px-3 text-sm font-semibold transition-colors after:absolute after:inset-x-3 after:bottom-0 after:h-0.5 after:rounded-t"
          :class="index === activeStage ? 'text-blue-700 after:bg-blue-600' : 'text-slate-500 after:bg-transparent hover:bg-slate-50 hover:text-slate-800'"
          :aria-selected="index === activeStage"
          :tabindex="index === activeStage ? 0 : -1"
          aria-controls="expense-stage-panel"
          @click="selectStage(index)"
          @keydown="handleStageTabKeydown($event, index)"
        >
          <span>{{ stage }}</span>
          <span class="inline-flex min-w-6 items-center justify-center rounded-full px-1.5 py-0.5 text-xs tabular-nums" :class="index === activeStage ? 'bg-blue-50 text-blue-700' : 'bg-slate-100 text-slate-500'">{{ stageCounts[index] }}</span>
        </button>
      </div>
    </nav>

    <div id="expense-stage-panel" role="tabpanel" :aria-labelledby="`expense-stage-tab-${activeStage}`" class="min-h-0 flex-1 p-3 sm:p-4">
      <section data-ai-component="expense.list" class="flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm" aria-labelledby="expense-list-title">
        <header class="flex items-center justify-between gap-3 border-b border-slate-200 px-3 py-2">
          <div class="flex min-w-0 items-center gap-2">
            <h1 id="expense-list-title" class="shrink-0 text-sm font-semibold text-slate-800">费用列表</h1>
            <span v-if="orderContextNo" class="inline-flex min-w-0 items-center rounded-full border border-blue-200 bg-blue-50 pl-2.5 text-xs font-semibold text-blue-700">
              <span class="max-w-56 truncate py-1" :title="`订单 ${orderContextNo}`">订单 {{ orderContextNo }}</span>
              <button type="button" class="ml-1 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full hover:bg-blue-100" :aria-label="`退出订单 ${orderContextNo} 上下文`" @click="clearOrderContext"><X class="h-3.5 w-3.5" /></button>
            </span>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            <label class="relative hidden sm:block">
              <span class="sr-only">搜索费用</span>
              <input v-model.trim="query" type="search" class="h-8 w-56 rounded-md border border-slate-300 bg-white px-3 pr-8 text-sm text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" aria-label="搜索费用" placeholder="搜索费用、人员、客户或合同" />
              <button v-if="query" type="button" class="absolute right-1.5 top-1/2 flex h-5 w-5 -translate-y-1/2 items-center justify-center rounded text-slate-400 hover:bg-slate-100" aria-label="清除费用搜索" @click="query = ''"><X class="h-3.5 w-3.5" /></button>
            </label>
            <button v-if="listFiltersActive" type="button" class="flex h-8 items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 text-sm font-semibold text-slate-600 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700" data-ai-action="expense.filters.reset" @click="resetListFilters"><X class="h-4 w-4" />重置筛选</button>
            <button type="button" class="flex h-8 items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 text-sm font-semibold text-slate-700 shadow-sm hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700 disabled:opacity-60" :disabled="loading" @click="loadRows"><RefreshCw class="h-4 w-4" :class="loading ? 'animate-spin' : ''" />{{ loading ? '加载中' : '刷新' }}</button>
            <button type="button" data-ai-action="expense.record.create" class="flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60" :disabled="!canCreate" @click="openCreate()"><Plus class="h-4 w-4" />新增费用</button>
          </div>
        </header>

        <div class="crm-expense-list-scroll min-h-0 flex-1 cursor-grab overflow-auto outline-none active:cursor-grabbing focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-blue-500" tabindex="0" role="region" aria-label="费用记录表格，可横向滚动" @mousedown="listDragStart" @mousemove="listDragMove" @mouseup="listDragEnd" @mouseleave="listDragEnd">
          <table class="w-full table-fixed border-separate border-spacing-0 select-none text-sm" style="min-width:84rem" :aria-busy="loading || undefined">
            <caption class="sr-only">费用记录列表</caption>
            <colgroup>
              <col style="width:48px" /><col style="width:220px" /><col style="width:110px" /><col style="width:120px" />
              <col style="width:190px" /><col style="width:135px" /><col style="width:135px" /><col style="width:135px" />
              <col style="width:100px" /><col style="width:120px" /><col style="width:170px" />
            </colgroup>
            <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
              <tr class="expense-list-column-headings bg-gray-50 text-center text-xs text-gray-500">
                <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-gray-50 px-1 py-2 font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]">序号</th>
                <th class="sticky left-[48px] z-40 border-b border-r border-gray-100 bg-gray-50 px-3 py-2 font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]">费用名称</th>
                <th class="border-b border-r border-gray-100 px-3 py-2 font-semibold">费用类型</th>
                <th class="border-b border-r border-gray-100 px-3 py-2 font-semibold">费用日期</th>
                <th class="border-b border-r border-gray-100 px-3 py-2 font-semibold">我司主体</th>
                <th class="border-b border-r border-gray-100 px-3 py-2 font-semibold">总金额</th>
                <th class="border-b border-r border-gray-100 px-3 py-2 font-semibold">已分摊</th>
                <th class="border-b border-r border-gray-100 px-3 py-2 font-semibold">待分摊</th>
                <th class="border-b border-r border-gray-100 px-3 py-2 font-semibold">状态</th>
                <th class="border-b border-r border-gray-100 px-3 py-2 font-semibold">登记人</th>
                <th class="border-b border-gray-100 px-3 py-2 font-semibold">更新时间</th>
              </tr>
              <tr class="expense-list-filter-head text-center">
                <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-slate-50 px-1 py-1" aria-label="序号列无筛选"></th>
                <th class="sticky left-[48px] z-40 border-b border-r border-gray-100 bg-slate-50 px-2 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]"><CrmTableSearchField v-model="listFilters.name" data-ai-filter="expenseName" label="费用名称筛选" placeholder="搜索名称" @clear="clearListFilter('name')" /></th>
                <th class="border-b border-r border-gray-100 px-2 py-1"><TableFilterMenu v-model="listFilters.expenseType" data-ai-filter="expenseType" :options="typeOptions" searchable portal :portal-min-width="160" placeholder="全部" search-placeholder="搜索费用类型" aria-label="费用类型筛选" commit-on-select /></th>
                <th class="border-b border-r border-gray-100 px-2 py-1"><CrmTableSearchField v-model="listFilters.expenseDate" data-ai-filter="expenseDate" label="费用日期筛选" placeholder="YYYY-MM-DD" input-mode="numeric" @clear="clearListFilter('expenseDate')" /></th>
                <th class="border-b border-r border-gray-100 px-2 py-1"><CrmTableSearchField v-model="listFilters.companyName" data-ai-filter="companyName" label="我司主体筛选" placeholder="搜索主体" @clear="clearListFilter('companyName')" /></th>
                <th class="border-b border-r border-gray-100 px-2 py-1"><CrmTableSearchField v-model="listFilters.totalAmount" data-ai-filter="totalAmount" label="总金额筛选" placeholder="搜索金额" input-mode="decimal" @clear="clearListFilter('totalAmount')" /></th>
                <th class="border-b border-r border-gray-100 px-2 py-1"><CrmTableSearchField v-model="listFilters.allocatedAmount" data-ai-filter="allocatedAmount" label="已分摊筛选" placeholder="搜索金额" input-mode="decimal" @clear="clearListFilter('allocatedAmount')" /></th>
                <th class="border-b border-r border-gray-100 px-2 py-1"><CrmTableSearchField v-model="listFilters.remainingAmount" data-ai-filter="remainingAmount" label="待分摊筛选" placeholder="搜索金额" input-mode="decimal" @clear="clearListFilter('remainingAmount')" /></th>
                <th class="border-b border-r border-gray-100 px-2 py-1"><TableFilterMenu v-model="listFilters.status" data-ai-filter="status" :options="statusFilterOptions" searchable portal :portal-min-width="150" placeholder="全部" search-placeholder="搜索状态" aria-label="状态筛选" commit-on-select /></th>
                <th class="border-b border-r border-gray-100 px-2 py-1"><CrmTableSearchField v-model="listFilters.createdByName" data-ai-filter="createdByName" label="登记人筛选" placeholder="搜索人员" @clear="clearListFilter('createdByName')" /></th>
                <th class="border-b border-gray-100 px-2 py-1"><CrmTableSearchField v-model="listFilters.updatedAt" data-ai-filter="updatedAt" label="更新时间筛选" placeholder="搜索时间" @clear="clearListFilter('updatedAt')" /></th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="loading"><td colspan="11" class="px-4 py-16 text-center text-sm text-slate-400" role="status"><span class="inline-flex items-center gap-2"><Loader2 class="h-4 w-4 animate-spin" />正在加载费用管理...</span></td></tr>
              <tr v-else-if="loadError"><td colspan="11" class="px-4 py-16 text-center"><div class="inline-flex flex-col items-center gap-3 text-sm text-red-600" role="alert"><span>{{ loadError }}</span><button type="button" class="h-8 rounded-md bg-blue-600 px-3 font-semibold text-white hover:bg-blue-700" data-ai-action="expense.list.retry" @click.stop="loadRows">重新加载</button></div></td></tr>
              <tr v-else-if="!pagedExpenses.length"><td colspan="11" class="px-4 py-16 text-center text-sm text-slate-400">{{ listFiltersActive ? '当前筛选条件下暂无费用记录' : '暂无费用记录' }}</td></tr>
              <tr v-for="(item, index) in pagedExpenses" v-else :key="item.id" class="group cursor-pointer transition-colors hover:bg-blue-50/40 focus-visible:outline focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-blue-500" tabindex="0" :aria-label="`查看费用 ${item.name || item.expenseType || ''}`" data-ai-action="expense.record.open" @click="openDetail($event, item)" @keydown="openExpenseRowFromKeyboard($event, item)">
                <td class="sticky left-0 z-20 border-b border-r border-gray-50 bg-white px-1 py-2 text-center text-[11px] font-semibold text-slate-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] group-hover:bg-[#f9fbff]">{{ (safePage - 1) * 20 + index + 1 }}</td>
                <td class="sticky left-[48px] z-20 border-b border-r border-gray-50 bg-white px-3 py-2 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] group-hover:bg-[#f9fbff]"><div class="line-clamp-3 break-words text-[13px] font-semibold leading-5 text-blue-700" :title="item.name">{{ text(item.name) }}</div></td>
                <td class="border-b border-gray-50 px-3 py-2 text-center text-slate-600">{{ text(item.expenseType) }}</td>
                <td class="border-b border-gray-50 px-3 py-2 text-center tabular-nums text-slate-600">{{ text(item.expenseDate) }}</td>
                <td class="border-b border-gray-50 px-3 py-2 text-slate-600"><div class="line-clamp-3 break-words" :title="item.companyName">{{ text(item.companyName) }}</div></td>
                <td class="border-b border-gray-50 px-3 py-2 text-right font-semibold tabular-nums text-slate-700">{{ money(item.totalAmount) }}</td>
                <td class="border-b border-gray-50 px-3 py-2 text-right font-semibold tabular-nums text-blue-700">{{ money(item.allocatedAmount) }}</td>
                <td class="border-b border-gray-50 px-3 py-2 text-right font-semibold tabular-nums text-amber-700">{{ money(item.remainingAmount) }}</td>
                <td class="border-b border-gray-50 px-3 py-2 text-center"><span class="inline-flex min-h-6 items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold" :class="statusClass(item.status)">{{ item.status }}</span></td>
                <td class="border-b border-gray-50 px-3 py-2 text-center text-slate-600">{{ text(item.createdByName) }}</td>
                <td class="border-b border-gray-50 px-3 py-2 text-center text-xs text-slate-500">{{ formatTime(item.updatedAt) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <footer class="flex h-11 shrink-0 items-center justify-between border-t border-slate-200 bg-white px-3 text-xs text-slate-500">
          <span>共 {{ filteredExpenses.length }} 条</span>
          <div class="flex items-center gap-2"><button type="button" class="h-7 rounded-md border border-slate-200 px-2 disabled:opacity-40" :disabled="safePage <= 1" @click="page -= 1">上一页</button><span class="tabular-nums">{{ safePage }} / {{ totalPages }}</span><button type="button" class="h-7 rounded-md border border-slate-200 px-2 disabled:opacity-40" :disabled="safePage >= totalPages" @click="page += 1">下一页</button></div>
        </footer>
      </section>
    </div>
  </div>

  <Teleport to="body">
      <div v-if="drawerOpen" class="fixed inset-0 z-[2147483600] bg-slate-950/35" v-backdrop-dismiss="($event) => { requestClose('close') }">
        <aside ref="drawerDialogRef" :inert="attachmentDeleteTarget || discardConfirmOpen ? true : undefined" class="crm-expense-drawer absolute inset-y-0 right-0 flex w-[min(960px,96vw)] flex-col overflow-hidden overscroll-contain bg-slate-50 shadow-2xl outline-none" role="dialog" aria-modal="true" aria-labelledby="expense-drawer-title" tabindex="-1" @keydown="handleExpenseDrawerKeydown">
          <header :inert="deleteConfirmOpen ? true : undefined" class="flex h-[72px] shrink-0 items-center justify-between gap-4 border-b border-slate-200 bg-white px-6">
            <div class="flex min-w-0 items-center gap-3"><div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-blue-50 text-blue-600"><ReceiptText class="h-5 w-5" /></div><div class="min-w-0"><h2 id="expense-drawer-title" class="truncate text-base font-bold text-slate-900">{{ selectedExpense ? text(selectedExpense.name) : '新增费用' }}</h2><p v-if="selectedExpense" class="mt-0.5 flex items-center gap-1 text-xs text-slate-500"><span data-ai-state="expense.record.status">{{ text(selectedExpense.status) }}</span><span aria-hidden="true">·</span><span>{{ selectedExpense.expenseDate || '未填写日期' }}</span></p></div></div>
            <button type="button" data-dialog-close class="inline-flex h-9 w-9 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:cursor-not-allowed disabled:opacity-40" :aria-label="saving ? '费用保存中，暂时无法关闭' : deleting ? '费用删除中，暂时无法关闭' : '关闭费用详情'" :disabled="saving || deleting" @click="requestClose('close')"><X class="h-5 w-5" /></button>
          </header>

          <div v-if="referenceLoading || referenceError" class="mx-6 mt-3 flex shrink-0 items-center justify-between gap-3 rounded-md border px-3 py-2 text-xs" :class="referenceError ? 'border-amber-200 bg-amber-50 text-amber-800' : 'border-blue-100 bg-blue-50 text-blue-700'" :role="referenceError ? 'alert' : 'status'">
            <span class="inline-flex min-w-0 items-center gap-2"><Loader2 v-if="referenceLoading" class="h-3.5 w-3.5 shrink-0 animate-spin" /><span>{{ referenceLoading ? '正在加载费用选项...' : referenceError }}</span></span>
            <button v-if="referenceError && !referenceLoading" type="button" class="h-7 shrink-0 rounded-md border border-amber-300 bg-white px-2.5 font-semibold text-amber-800 hover:bg-amber-100" data-ai-action="expense.references.retry" @click="loadReferences(true)">重试</button>
          </div>

          <div data-ai-component="expense.drawer.body" :inert="deleteConfirmOpen ? true : undefined" class="crm-expense-drawer__body min-h-0 flex-1 overflow-y-auto overscroll-contain">
            <form class="crm-expense-form" @submit.prevent="save">
              <section class="crm-expense-section crm-expense-info-section">
                <div class="crm-expense-section-title"><div class="h-3.5 w-1 rounded-sm bg-blue-600" /><h3 class="text-[13px] font-semibold text-gray-900">费用信息</h3></div>
                <div class="crm-expense-info-grid">
                  <label class="crm-expense-field is-name">费用名称<input v-model.trim="form.name" data-ai-field="expense.name" :readonly="!isEditing" maxlength="255" class="crm-expense-form-control" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" /></label>
                  <label class="crm-expense-field">费用类型<CrmSearchableSelect v-model="form.expenseType" :options="typeOptions" :disabled="!isEditing" :clearable="false" size="large" aria-label="费用类型" /></label>
                  <label class="crm-expense-field">费用日期<CrmDateField v-model="form.expenseDate" data-ai-field="expense.date" :readonly="!isEditing" aria-label="费用日期" /></label>
                  <label class="crm-expense-field">我司主体<CrmSearchableSelect v-model="form.companyEntityId" data-ai-field="expense.company" :options="companyOptions" placeholder="请选择我司主体" :disabled="!isEditing || (referenceLoading && !referenceAvailability.companies)" :clearable="false" :loading="referenceLoading && !referenceAvailability.companies" :empty-text="referenceAvailability.companies ? '无匹配我司主体' : '我司主体加载失败，请重试'" size="large" aria-label="我司主体" /></label>
                  <label class="crm-expense-field">费用总金额（元）<input v-model="form.totalAmount" data-ai-field="expense.total-amount" :readonly="!isEditing" type="number" min="0.01" :max="MAX_MONEY" step="0.01" class="crm-expense-form-control is-money" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" placeholder="0.00" /></label>
                  <label class="crm-expense-field is-note">说明<textarea v-model.trim="form.note" :readonly="!isEditing" rows="2" class="crm-expense-form-textarea" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" placeholder="填写费用用途、票据说明等" /></label>
                </div>
              </section>

              <section class="crm-expense-section crm-expense-allocation-section">
                <div class="crm-expense-allocation-header"><div class="crm-expense-section-title"><div class="h-3.5 w-1 rounded-sm bg-blue-600" /><h3 class="text-[13px] font-semibold text-gray-900">费用分摊</h3></div><button v-if="isEditing" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-200 bg-blue-50 px-3 text-xs font-semibold text-blue-700 hover:bg-blue-100 disabled:cursor-not-allowed disabled:opacity-50" :disabled="form.allocations.length >= MAX_ALLOCATION_ROWS" @click="addAllocation"><Plus class="h-3.5 w-3.5" />添加分摊</button></div>
                <div class="crm-expense-allocation-summary"><div><p>费用总额</p><strong>{{ money(form.totalAmount) }}</strong></div><div><p>已分摊</p><strong class="text-blue-700">{{ money(allocatedAmount) }}</strong></div><div><p>待分摊</p><strong :class="allocationOverAmount ? 'text-red-600' : 'text-amber-700'">{{ allocationOverAmount ? `超出 ${money(allocationOverAmount)}` : money(remainingAmount) }}</strong></div></div>
                <div v-if="!form.allocations.length" class="crm-expense-allocation-empty">暂无分摊明细</div>
                <div v-else class="divide-y divide-slate-100">
                  <div v-for="(row, index) in form.allocations" :key="row.id" class="crm-expense-allocation-row">
                    <div v-if="isEditing" class="crm-expense-allocation-grid">
                      <label class="crm-expense-field">分摊精度<CrmSearchableSelect v-model="row.targetLevel" :options="allocationLevels" :clearable="false" size="large" :aria-label="`第${index + 1}条分摊精度`" @change="changeAllocationLevel(row)" /></label>
                      <label class="crm-expense-field">分摊目标<CrmSearchableSelect v-model="row.targetId" :data-ai-field="`expense.allocation.${index}.target`" :options="targetOptions(row)" :placeholder="`请选择${allocationLevels.find(item => item.value === row.targetLevel)?.label || '目标'}`" search-placeholder="输入名称搜索" :empty-text="targetEmptyText(row)" :remote-search="['customer', 'contract'].includes(row.targetLevel)" :loading="row.targetLevel === 'customer' ? customerSearchLoading : row.targetLevel === 'contract' ? contractSearchLoading : false" menu-width="320px" size="large" :aria-label="`第${index + 1}条分摊目标`" @search="row.targetLevel === 'customer' ? queueCustomerSearch($event) : row.targetLevel === 'contract' ? queueContractSearch($event) : undefined" /><span v-if="allocationMeta(row)" class="crm-expense-allocation-meta" :title="allocationMeta(row)">{{ allocationMeta(row) }}</span></label>
                      <label class="crm-expense-field">分摊金额（元）<input v-model="row.amount" :data-ai-field="`expense.allocation.${index}.amount`" type="number" min="0.01" :max="MAX_MONEY" step="0.01" class="crm-expense-form-control is-money" :aria-label="`第${index + 1}条分摊金额`" placeholder="0.00" /></label>
                      <button type="button" class="crm-expense-allocation-delete" :aria-label="`删除第${index + 1}条分摊`" @click="removeAllocation(index)"><Trash2 class="h-4 w-4" /></button>
                    </div>
                    <div v-else class="grid gap-3 sm:grid-cols-[90px_minmax(0,1fr)_150px] sm:items-center"><span class="inline-flex w-fit rounded-full border border-blue-100 bg-blue-50 px-2.5 py-1 text-xs font-semibold text-blue-700">{{ allocationLevels.find(item => item.value === row.targetLevel)?.label }}</span><div class="min-w-0"><p class="truncate text-sm font-semibold text-slate-800" :title="targetLabel(row)">{{ targetLabel(row) }}</p><p v-if="allocationMeta(row)" class="mt-1 truncate text-[11px] text-slate-400" :title="allocationMeta(row)">{{ allocationMeta(row) }}</p></div><p class="text-right text-sm font-bold tabular-nums text-slate-800">{{ money(row.amount) }}</p></div>
                  </div>
                </div>
              </section>

              <section data-ai-component="expense.attachment.section" class="crm-expense-section crm-expense-attachment-section">
                <div class="crm-expense-attachment-header"><div class="crm-expense-section-title"><div class="h-3.5 w-1 rounded-sm bg-blue-600" /><div><h3 class="text-[13px] font-semibold text-gray-900">费用附件</h3><p class="mt-0.5 text-[11px] text-slate-400">最多30个，单个不超过10MB</p></div></div><span class="text-xs tabular-nums text-slate-400">{{ visibleAttachments().length + pendingFiles.length }} / 30</span></div>
                <input ref="attachmentInput" type="file" class="sr-only" multiple accept=".bmp,.csv,.doc,.docx,.gif,.jpeg,.jpg,.pdf,.png,.ppt,.pptx,.rar,.rtf,.txt,.webp,.xls,.xlsx,.zip" aria-label="费用附件文件" @change="addPendingFiles($event.target.files)" />
                <div v-if="isEditing" class="overflow-hidden rounded-md border-2 border-dashed transition-colors" :class="attachmentDragActive ? 'border-blue-400 bg-blue-50 ring-2 ring-blue-100' : 'border-slate-300 bg-slate-50/50'" @dragenter.prevent="onAttachmentDragEnter" @dragover.prevent @dragleave.prevent="onAttachmentDragLeave" @drop.prevent="onAttachmentDrop"><button ref="attachmentSelectButtonRef" type="button" data-ai-action="expense.attachment.select" class="crm-expense-attachment-select" @click="attachmentInput?.click()"><Upload class="h-5 w-5" /><span class="text-xs font-semibold">选择或拖入费用附件</span></button></div>
                <div v-if="visibleAttachments().length || pendingFiles.length" class="mt-3 divide-y divide-slate-100 rounded-md border border-slate-200">
                  <div v-for="attachment in visibleAttachments()" :key="attachment.id" class="flex min-h-11 items-center gap-2 px-3 py-2"><Paperclip class="h-4 w-4 shrink-0 text-slate-400" /><span class="min-w-0 flex-1 truncate text-xs font-semibold text-slate-700" :title="attachment.name">{{ attachment.name }}</span><span class="shrink-0 text-[11px] text-slate-400">{{ formatSize(attachment.size) }}</span><button type="button" class="inline-flex h-7 w-7 items-center justify-center rounded text-blue-600 hover:bg-blue-50" :aria-label="`下载${attachment.name}`" @click="downloadAttachment(attachment)"><Download class="h-3.5 w-3.5" /></button><button v-if="isEditing" type="button" class="inline-flex h-7 w-7 items-center justify-center rounded text-red-600 hover:bg-red-50" :aria-label="`移除${attachment.name}`" aria-haspopup="dialog" data-ai-action="expense.attachment.delete.open" @click="requestRemoveExistingAttachment(attachment, $event)"><Trash2 class="h-3.5 w-3.5" /></button></div>
                  <div v-for="(file, index) in pendingFiles" :key="`${file.name}-${file.size}-${index}`" class="flex min-h-11 items-center gap-2 bg-blue-50/40 px-3 py-2"><Paperclip class="h-4 w-4 shrink-0 text-blue-500" /><span class="min-w-0 flex-1 truncate text-xs font-semibold text-slate-700" :title="file.name">{{ file.name }}</span><span class="shrink-0 rounded bg-blue-100 px-1.5 py-0.5 text-[10px] font-semibold text-blue-700">待上传</span><span class="shrink-0 text-[11px] text-slate-400">{{ formatSize(file.size) }}</span><button type="button" class="inline-flex h-7 w-7 items-center justify-center rounded text-red-600 hover:bg-red-50" :aria-label="`移除${file.name}`" aria-haspopup="dialog" data-ai-action="expense.attachment.pending-delete.open" @click="requestRemovePendingFile(file, index, $event)"><Trash2 class="h-3.5 w-3.5" /></button></div>
                </div>
                <div v-else-if="!isEditing" class="flex min-h-20 items-center justify-center rounded-md border border-dashed border-slate-200 bg-slate-50 text-xs text-slate-400">暂无费用附件</div>
              </section>

            </form>
          </div>

          <div v-if="drawerError" class="z-20 mx-6 mb-1 shrink-0 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm leading-5 text-red-600 shadow-sm" role="alert" data-ai-state="expense.save-error">{{ drawerError }}</div>

          <footer :inert="deleteConfirmOpen ? true : undefined" class="expense-drawer-footer relative z-20 flex shrink-0 items-center justify-center border-t border-gray-100 bg-white px-6 py-4 shadow-[0_-4px_20px_-8px_rgba(0,0,0,0.05)]">
            <div class="flex flex-wrap items-center justify-center gap-2">
              <button v-if="selectedExpense && !isEditing && selectedExpense.canEdit" type="button" class="inline-flex h-9 items-center gap-1.5 rounded-lg border border-red-100 bg-white px-5 text-[13px] font-bold text-red-500 hover:bg-red-50" aria-haspopup="dialog" data-ai-action="expense.record.delete.open" @click="requestExpenseDelete($event)"><Trash2 class="h-3.5 w-3.5" />删除</button>
              <template v-if="isEditing"><button type="button" class="h-9 rounded-lg bg-gray-100 px-5 text-[13px] font-bold text-gray-600 hover:bg-gray-200 disabled:cursor-not-allowed disabled:opacity-50" :disabled="saving || deleting" @click="requestClose(selectedExpense ? 'cancel' : 'close')">取消</button><button type="button" data-ai-action="expense.record.save" class="inline-flex h-9 items-center gap-1.5 rounded-lg bg-blue-600 px-6 text-[13px] font-bold text-white shadow-sm hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300" :disabled="saving || referenceLoading" @click="save"><Loader2 v-if="saving" class="h-3.5 w-3.5 animate-spin" /><Save v-else class="h-3.5 w-3.5" />{{ saving ? '保存中...' : '保存' }}</button></template>
              <button v-else-if="selectedExpense?.canEdit" type="button" class="inline-flex h-9 items-center gap-1.5 rounded-lg bg-blue-600 px-6 text-[13px] font-bold text-white shadow-sm hover:bg-blue-700" @click="startEdit"><Pencil class="h-3.5 w-3.5" />编辑</button>
            </div>
          </footer>
          <div v-if="deleteConfirmOpen" ref="recordDeleteDialogRef" class="absolute inset-x-5 bottom-16 z-30 rounded-md border border-red-200 bg-white p-4 shadow-xl" role="alertdialog" aria-modal="true" aria-labelledby="expense-record-delete-title" aria-describedby="expense-record-delete-description" tabindex="-1" @keydown="handleExpenseDeleteKeydown"><div id="expense-record-delete-title" class="text-sm font-semibold text-slate-800">确认删除这条费用记录？</div><p id="expense-record-delete-description" class="mt-1 text-xs leading-5 text-slate-500">删除后，该费用及分摊结果不会再出现在费用列表中。</p><div class="mt-3 flex justify-end gap-2"><button ref="recordDeleteCancelButtonRef" type="button" class="h-8 rounded-md border border-slate-200 px-3 text-xs font-medium text-slate-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="deleting" @click="cancelExpenseDelete">取消</button><button ref="recordDeleteConfirmButtonRef" type="button" class="h-8 rounded-md bg-red-600 px-3 text-xs font-medium text-white disabled:opacity-60" data-ai-action="expense.record.delete.confirm" :disabled="deleting" @click="removeExpense">{{ deleting ? '删除中...' : '确认删除' }}</button></div></div>
        </aside>
      </div>
      <div v-if="discardConfirmOpen" class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/55 p-4" v-backdrop-dismiss="cancelDiscardConfirm"><section ref="discardDialogRef" class="w-[min(420px,calc(100vw-32px))] rounded-lg border border-slate-200 bg-white p-5 shadow-2xl outline-none" role="alertdialog" aria-modal="true" aria-labelledby="expense-discard-title" aria-describedby="expense-discard-description" tabindex="-1" @keydown="handleDiscardConfirmKeydown"><h3 id="expense-discard-title" class="text-sm font-bold text-slate-900">是否放弃修改</h3><p id="expense-discard-description" class="mt-2 text-xs leading-5 text-slate-500">当前费用记录还有未保存内容，离开后本次修改不会保留。</p><div class="mt-5 flex justify-end gap-2"><button type="button" data-discard-continue class="h-9 rounded-md border border-slate-200 px-3 text-sm font-medium text-slate-600 hover:bg-slate-50" @click="cancelDiscardConfirm">继续编辑</button><button type="button" class="h-9 rounded-md bg-red-600 px-4 text-sm font-semibold text-white hover:bg-red-700" @click="discardChanges">确认放弃</button></div></section></div>
  </Teleport>

  <Teleport to="body">
    <div
      v-if="attachmentDeleteTarget"
      data-crm-overlay-root
      class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/40 px-4"
      v-backdrop-dismiss="cancelAttachmentDelete"
    >
      <section
        ref="attachmentDeleteDialogRef"
        data-crm-overlay-content
        class="w-full max-w-[360px] rounded-lg border border-gray-200 bg-white p-5 shadow-xl"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="expense-attachment-delete-title"
        aria-describedby="expense-attachment-delete-description expense-attachment-delete-filename"
        tabindex="-1"
        @keydown="handleAttachmentDeleteKeydown"
        @click.stop
      >
        <h3 id="expense-attachment-delete-title" class="text-sm font-semibold text-gray-900">确认删除附件？</h3>
        <p id="expense-attachment-delete-description" class="mt-2 text-xs leading-5 text-gray-500">{{ attachmentDeleteTarget.kind === 'pending' ? '确认后，此待上传附件将从本次费用登记中移除。' : '确认后，该附件将在保存费用记录时移除，需要时可重新上传。' }}</p>
        <p id="expense-attachment-delete-filename" class="mt-3 truncate rounded-md border border-gray-100 bg-gray-50 px-3 py-2 text-xs text-gray-600" :title="attachmentDeleteTarget.item?.name">{{ text(attachmentDeleteTarget.item?.name) }}</p>
        <div class="mt-5 flex justify-end gap-2">
          <button ref="attachmentDeleteCancelButtonRef" type="button" class="h-8 rounded-md border border-gray-200 bg-white px-4 text-sm text-gray-600 hover:bg-gray-50" @click="cancelAttachmentDelete">取消</button>
          <button ref="attachmentDeleteConfirmButtonRef" type="button" class="h-8 rounded-md bg-red-600 px-4 text-sm font-semibold text-white hover:bg-red-700" data-ai-action="expense.attachment.delete.confirm" @click="confirmAttachmentDelete">确认删除</button>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.crm-expense-drawer {
  --expense-control-height: 36px;
  --expense-field-label-height: 16px;
  --expense-field-label-gap: 5px;
}

.crm-expense-drawer__body {
  padding: 16px 20px 20px;
  scrollbar-color: #cbd5e1 #f1f5f9;
  scrollbar-gutter: stable;
  scrollbar-width: thin;
}

.crm-expense-drawer__body::-webkit-scrollbar {
  width: 10px;
}

.crm-expense-drawer__body::-webkit-scrollbar-track {
  background: #f1f5f9;
}

.crm-expense-drawer__body::-webkit-scrollbar-thumb {
  border: 2px solid #f1f5f9;
  border-radius: 6px;
  background: #cbd5e1;
}

.crm-expense-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.crm-expense-section {
  overflow: hidden;
  border: 1px solid #dbe3ee;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 1px 2px rgb(15 23 42 / 4%);
}

.crm-expense-info-section,
.crm-expense-attachment-section {
  padding: 16px;
}

.crm-expense-section-title {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
}

.crm-expense-info-section > .crm-expense-section-title {
  margin-bottom: 14px;
}

.crm-expense-info-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px 14px;
}

.crm-expense-field {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 5px;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
  line-height: 16px;
}

.crm-expense-field.is-name {
  grid-column: span 2;
}

.crm-expense-field.is-note {
  grid-column: 1 / -1;
}

.crm-expense-form-control {
  width: 100%;
  height: var(--expense-control-height) !important;
  border-radius: 7px !important;
  padding: 0 10px !important;
  color: #1e293b;
  font-size: 14px;
  font-weight: 400;
  outline: 0;
}

.crm-expense-form-control.is-money {
  appearance: textfield;
  font-variant-numeric: tabular-nums;
  font-weight: 600;
  text-align: right;
}

.crm-expense-form-control.is-money::-webkit-inner-spin-button,
.crm-expense-form-control.is-money::-webkit-outer-spin-button {
  margin: 0;
  appearance: none;
}

.crm-expense-form-control:focus,
.crm-expense-form-textarea:focus {
  border-color: #60a5fa;
  box-shadow: 0 0 0 2px rgb(96 165 250 / 16%);
}

.crm-expense-form-textarea {
  width: 100%;
  min-height: 58px;
  resize: vertical;
  border-radius: 7px;
  padding: 7px 10px;
  color: #1e293b;
  font-size: 14px;
  font-weight: 400;
  line-height: 20px;
  outline: 0;
}

.crm-expense-allocation-header {
  display: flex;
  min-height: 48px;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border-bottom: 1px solid #e2e8f0;
  padding: 8px 16px;
}

.crm-expense-allocation-summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  border-bottom: 1px solid #e2e8f0;
  background: #f8fafc;
  text-align: center;
}

.crm-expense-allocation-summary > div {
  display: grid;
  min-height: 52px;
  place-content: center;
  gap: 3px;
  border-right: 1px solid #e2e8f0;
}

.crm-expense-allocation-summary > div:last-child {
  border-right: 0;
}

.crm-expense-allocation-summary p {
  margin: 0;
  color: #94a3b8;
  font-size: 11px;
}

.crm-expense-allocation-summary strong {
  font-size: 14px;
  font-variant-numeric: tabular-nums;
}

.crm-expense-allocation-empty {
  display: grid;
  min-height: 64px;
  place-items: center;
  color: #94a3b8;
  font-size: 12px;
}

.crm-expense-allocation-row {
  padding: 12px 16px;
}

.crm-expense-allocation-grid {
  display: grid;
  grid-template-columns: 140px minmax(0, 1fr) 150px 36px;
  gap: 10px;
  align-items: start;
}

.crm-expense-allocation-meta {
  display: block;
  min-width: 0;
  overflow: hidden;
  color: #94a3b8;
  font-size: 11px;
  font-weight: 400;
  line-height: 14px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-expense-allocation-delete {
  display: inline-flex;
  width: 36px;
  height: var(--expense-control-height);
  align-items: center;
  justify-content: center;
  margin-top: calc(var(--expense-field-label-height) + var(--expense-field-label-gap));
  border: 1px solid #fecaca;
  border-radius: 7px;
  background: #fff;
  color: #dc2626;
}

.crm-expense-allocation-delete:hover {
  background: #fef2f2;
}

.crm-expense-attachment-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.crm-expense-attachment-select {
  display: flex;
  width: 100%;
  min-height: 72px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 10px;
  color: #64748b;
}

.crm-expense-attachment-select:hover {
  background: #eff6ff;
  color: #1d4ed8;
}

.expense-drawer-footer {
  min-height: 68px;
}

@media (max-width: 900px) {
  .crm-expense-info-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .crm-expense-field.is-name,
  .crm-expense-field.is-note {
    grid-column: 1 / -1;
  }

  .crm-expense-allocation-grid {
    grid-template-columns: 128px minmax(0, 1fr) 140px 36px;
  }
}

.crm-expense-list-scroll {
  scrollbar-color: #94a3b8 #e2e8f0;
  scrollbar-gutter: stable;
  scrollbar-width: thin;
}

.crm-expense-list-scroll::-webkit-scrollbar {
  width: 10px;
  height: 10px;
}

.crm-expense-list-scroll::-webkit-scrollbar-track {
  background: #e2e8f0;
}

.crm-expense-list-scroll::-webkit-scrollbar-thumb {
  border: 2px solid #e2e8f0;
  border-radius: 6px;
  background: #94a3b8;
}

.expense-list-column-headings th {
  height: 34px;
  background: #f8fafc;
  color: #1f2937;
  font-size: 13px;
  font-weight: 800;
  line-height: 1.25;
}

.expense-list-column-headings th:first-child,
.expense-list-column-headings th:nth-child(2) {
  background: #f8fafc;
}

.expense-list-filter-head th {
  height: 42px;
  background: #fbfdff;
}

.expense-list-filter-head th:first-child,
.expense-list-filter-head th:nth-child(2) {
  background: #fbfdff;
}

.expense-list-filter-head :deep(.order-list-filter-field),
.expense-list-filter-head :deep(.example-filter) {
  width: 100%;
  min-width: 0;
}

.expense-list-filter-head :deep(.order-list-filter-input),
.expense-list-filter-head :deep(.example-filter-trigger) {
  width: 100%;
  height: 30px;
  min-height: 30px;
  border-color: #d8e2ee;
  border-radius: 6px;
  background: linear-gradient(180deg, rgb(255 255 255 / 98%) 0%, rgb(248 250 252 / 98%) 100%);
  color: #475569;
  font-size: 12px;
  font-weight: 700;
  box-shadow: inset 0 1px 0 rgb(255 255 255 / 90%), 0 1px 2px rgb(15 23 42 / 4%);
}

.expense-list-filter-head :deep(.order-list-filter-input:hover),
.expense-list-filter-head :deep(.example-filter-trigger:hover:not(:disabled)) {
  border-color: #93c5fd;
  background: #fff;
  color: #1e40af;
  box-shadow: 0 0 0 2px rgb(147 197 253 / 16%), 0 4px 12px rgb(15 23 42 / 8%);
}
</style>
