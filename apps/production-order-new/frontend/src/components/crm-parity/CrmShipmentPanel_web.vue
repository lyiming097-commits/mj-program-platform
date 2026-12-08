<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import {
  Check,
  CheckCircle2,
  ClipboardList,
  Download,
  Loader2,
  PackageCheck,
  PackageOpen,
  Paperclip,
  Pencil,
  Plus,
  RefreshCw,
  Save,
  Search,
  Trash2,
  Truck,
  Upload,
  X,
} from '@lucide/vue';
import {
  createCrmShipment,
  deleteCrmShipmentAttachment,
  loadCompanyEntities,
  loadCrmShipmentContracts,
  loadCrmShipments,
  loadCustomer,
  loadCustomers,
  saveCustomer,
  updateCrmShipment,
  uploadCrmShipmentAttachments,
  voidCrmShipment,
} from './crm-api_web.js';
import CrmContractList from './CrmContractList_web.vue';
import CrmSearchableSelect from './CrmSearchableSelect.vue';
import { readWorkspaceUrlPage, readWorkspaceUrlParam, replaceWorkspaceUrlParams } from '@/utils/workspaceUrlState';
import { useDialogFocus } from '@/composables/useDialogFocus';
import { loadLoginSession } from '@/session';

const props = defineProps({
  crmPermission: { type: Object, default: () => ({}) },
});
const emit = defineEmits(["finance-request"]);

const views = [
  { key: 'pending', label: '待发货合同', icon: PackageOpen },
  { key: 'completed', label: '已发货合同', icon: PackageCheck },
  { key: 'ledger', label: '发货流水', icon: ClipboardList },
];
const PAGE_SIZE = 20;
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

const contracts = ref([]);
const shipments = ref([]);
const companyEntities = ref([]);
const loading = ref(false);
const saving = ref(false);
const voiding = ref(false);
const loadError = ref('');
const drawerError = ref('');
const activeView = ref('pending');
const query = ref('');
const orderContextNo = ref('');
const crmCustomerContextId = ref('');
const page = ref(1);
const drawerOpen = ref(false);
const contractDetailRef = ref(null);
const selectedShipment = ref(null);
const selectedContract = ref(null);
const isEditing = ref(false);
const originalForm = ref(null);
const discardConfirmOpen = ref(false);
const voidConfirmOpen = ref(false);
const attachmentDeleteTarget = ref(null);
const pendingCloseAction = ref('');
const drawerCloseRef = ref(null);
const drawerDialogRef = ref(null);
const discardDialogRef = ref(null);
const voidDialogRef = ref(null);
const attachmentDeleteDialogRef = ref(null);
const attachmentInput = ref(null);
const actualFreightInputRef = ref(null);
const customerRows = ref([]);
const customerFocused = ref(false);
const customerSearch = ref('');
const customerLoading = ref(false);
const customerActiveIndex = ref(0);
const customerBusinessInfoEditing = ref(false);
const customerBusinessInfoSaving = ref(false);
const customerBusinessInfoError = ref('');
const validationErrorField = ref('');
const pendingFiles = ref([]);
const removedAttachmentIds = ref([]);
const attachmentDragActive = ref(false);
let lastFocusedElement = null;
let lastFocusedContractId = '';
let tableDragState = null;
let attachmentDragDepth = 0;
let customerSearchTimer = null;
let customerRequestSequence = 0;
let workspaceMounted = false;
let restoringWorkspaceState = false;
let loadRequestSequence = 0;

const { handleKeydown: handleShipmentDrawerKeydown } = useDialogFocus(drawerDialogRef, {
  open: drawerOpen,
  initialSelector: '[data-dialog-close]',
  onEscape: () => requestClose('close'),
  lockScroll: true,
});

const { handleKeydown: handleDiscardDialogKeydown } = useDialogFocus(discardDialogRef, {
  open: discardConfirmOpen,
  initialSelector: '[data-discard-cancel]',
  onEscape: () => { discardConfirmOpen.value = false; },
});

const { handleKeydown: handleVoidDialogKeydown } = useDialogFocus(voidDialogRef, {
  open: voidConfirmOpen,
  initialSelector: '[data-void-cancel]',
  onEscape: () => { if (!voiding.value) voidConfirmOpen.value = false; },
});

const { handleKeydown: handleAttachmentDeleteDialogKeydown } = useDialogFocus(attachmentDeleteDialogRef, {
  open: computed(() => Boolean(attachmentDeleteTarget.value)),
  initialSelector: '[data-attachment-delete-cancel]',
  onEscape: () => { attachmentDeleteTarget.value = null; },
});

function today() {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

function clone(value) {
  if (!value || typeof value !== 'object') return value;
  try { return structuredClone(value); } catch { return JSON.parse(JSON.stringify(value)); }
}

function number(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function quantity(value) {
  return number(value).toLocaleString('zh-CN', { maximumFractionDigits: 3 });
}

function money(value) {
  if (value == null || String(value).trim() === '') return '-';
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return '-';
  return `¥${parsed.toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function currentRegistrarName() {
  const session = loadLoginSession() || {};
  return String(
    session.actorName
    || session.name
    || session.nick
    || session.actorUserId
    || session.userId
    || '',
  ).trim();
}

function text(value) {
  return String(value ?? '').trim() || '-';
}

function formatTime(value) {
  if (!value) return '-';
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? date.toLocaleString('zh-CN', { hour12: false }) : String(value);
}

const emptyBusinessInfo = () => Object.fromEntries(businessFields.map(field => [field.key, '']));

function emptyNonContractItem() {
  return {
    clientKey: `non-contract-${Date.now()}-${Math.random().toString(36).slice(2)}`,
    productLineId: '',
    productId: '',
    kingdeeCode: '',
    productName: '',
    specModel: '',
    brandModel: '',
    unit: '',
    selected: true,
    quantity: '',
    isNonContract: true,
  };
}

function emptyForm() {
  return {
    customerId: '',
    customerName: '',
    customerBusinessInfo: emptyBusinessInfo(),
    companyEntityId: '',
    companyName: '',
    companyBusinessInfo: {},
    contractId: '',
    shipmentDate: today(),
    logisticsCompany: '',
    trackingNo: '',
    actualFreight: '',
    registrar: '',
    deliveryAddress: '',
    note: '',
    attachments: [],
    items: [],
  };
}

const form = reactive(emptyForm());
const customerBusinessInfoDraft = ref(emptyBusinessInfo());
const formChanged = computed(() => Boolean(
  drawerOpen.value
  && isEditing.value
  && originalForm.value
  && (
    JSON.stringify(form) !== JSON.stringify(originalForm.value)
    || pendingFiles.value.length > 0
    || removedAttachmentIds.value.length > 0
  ),
));
const canCreate = computed(() => Boolean(props.crmPermission?.canAccessCrm ?? true));
const pendingContracts = computed(() => contracts.value.filter(item => !item.fullyShipped));
const completedContracts = computed(() => contracts.value.filter(item => item.fullyShipped));
const activeShipments = computed(() => shipments.value.filter(item => item.status !== '已作废'));
const viewCounts = computed(() => ({
  pending: pendingContracts.value.length,
  completed: completedContracts.value.length,
  ledger: shipments.value.length,
}));

const customerSuggestions = computed(() => customerRows.value.slice(0, 40));
const selectedCompanyEntity = computed(() => companyEntities.value.find(item => String(item.id) === String(form.companyEntityId)) || null);
const companyDisplayInfo = computed(() => {
  const info = selectedCompanyEntity.value
    ? companyInfoFromEntity(selectedCompanyEntity.value)
    : (form.companyBusinessInfo || {});
  return { ...info, companyName: String(info.companyName || form.companyName || '').trim() };
});
const companySelectValue = computed(() => {
  if (form.companyEntityId) return String(form.companyEntityId);
  const match = companyEntities.value.find(item => String(item.companyName || '').trim() === String(form.companyName || '').trim());
  return match ? String(match.id) : '';
});
const companySelectOptions = computed(() => {
  const options = companyEntities.value.map(entity => ({
    value: String(entity?.id || ''),
    label: String(entity?.companyName || '').trim(),
    searchText: [entity?.taxNumber, entity?.category].filter(Boolean).join(' '),
  })).filter(option => option.value && option.label);
  if (form.companyEntityId && !options.some(option => option.value === String(form.companyEntityId))) {
    options.push({
      value: String(form.companyEntityId),
      label: String(form.companyName || form.companyEntityId),
      searchText: '',
    });
  }
  return options;
});
const contractOptions = computed(() => contracts.value.filter(contract => (
  String(contract.id || '') === String(selectedContract.value?.id || '')
  || (form.customerId && String(contract.customerId || contract.crmCustomerId || '') === String(form.customerId))
)).map(contract => ({
  value: String(contract.id || ''),
  label: `${contract.name || '未命名项目'} · ${contract.contractNo || '无合同编号'}`,
  searchText: [contract.customerName, contract.name, contract.contractNo, contract.owner, contract.businessUserName].join(' '),
  disabled: !contract.canShip && String(contract.id) !== String(selectedContract.value?.id || ''),
})).filter(option => option.value));

const filteredContractRows = computed(() => {
  const source = activeView.value === 'completed' ? completedContracts.value : pendingContracts.value;
  const keyword = query.value.trim().toLowerCase();
  return source.filter(item => {
    if (!matchesOrderContext(item)) return false;
    if (!keyword) return true;
    return [
      item.name,
      item.customerName,
      item.contractNo,
      item.owner,
      item.businessUserName,
      ...(item.shipmentProducts || []).flatMap(product => [product.productName, product.specModel, product.kingdeeCode]),
    ].some(value => String(value || '').toLowerCase().includes(keyword));
  });
});

const filteredShipmentRows = computed(() => {
  const keyword = query.value.trim().toLowerCase();
  return shipments.value.filter(item => {
    if (!matchesOrderContext(item)) return false;
    if (!keyword) return true;
    return [
      item.projectName,
      item.customerName,
      item.contractNo,
      item.logisticsCompany,
      item.trackingNo,
      item.registrar,
      item.createdByName,
      item.createdBy,
      ...(item.items || []).flatMap(product => [product.productName, product.specModel, product.kingdeeCode]),
    ].some(value => String(value || '').toLowerCase().includes(keyword));
  });
});

const visibleRows = computed(() => activeView.value === 'ledger' ? filteredShipmentRows.value : filteredContractRows.value);
const totalPages = computed(() => Math.max(1, Math.ceil(visibleRows.value.length / PAGE_SIZE)));
const safePage = computed(() => Math.min(page.value, totalPages.value));
const pagedRows = computed(() => visibleRows.value.slice((safePage.value - 1) * PAGE_SIZE, safePage.value * PAGE_SIZE));
const selectedQuantity = computed(() => form.items.reduce((sum, row) => sum + (row.selected ? number(row.quantity) : 0), 0));
const selectedItemCount = computed(() => form.items.filter(row => row.selected && number(row.quantity) > 0).length);
const isContractShipment = computed(() => Boolean(form.contractId));

function matchesOrderContext(item) {
  const requestedOrderNo = orderContextNo.value.trim();
  const requestedCustomerId = crmCustomerContextId.value.trim();
  if (requestedOrderNo && ![item?.orderNo, item?.id, item?.contractId, item?.contractNo]
    .some(value => String(value || '').trim() === requestedOrderNo)) return false;
  if (requestedCustomerId) {
    const itemCustomerIds = [item?.crmCustomerId, item?.customerId]
      .map(value => String(value || '').trim())
      .filter(Boolean);
    if (itemCustomerIds.length && !itemCustomerIds.includes(requestedCustomerId)) return false;
  }
  return true;
}

function syncShippingStateToUrl() {
  replaceWorkspaceUrlParams({
    'shipping-view': activeView.value === 'pending' ? '' : activeView.value,
    'shipping-q': query.value,
    'shipping-page': page.value > 1 ? page.value : '',
    'shipping-order': '',
    'shipping-order-no': orderContextNo.value,
    'shipping-crm-customer': crmCustomerContextId.value,
    orderNo: '',
    crmCustomerId: '',
    customerId: '',
  });
}

function restoreShippingStateFromUrl() {
  restoringWorkspaceState = true;
  const requestedView = readWorkspaceUrlParam('shipping-view');
  const canonicalOrderNo = readWorkspaceUrlParam('shipping-order-no').trim();
  const legacyOrderNo = readWorkspaceUrlParam('shipping-order').trim();
  const genericOrderNo = readWorkspaceUrlParam('orderNo').trim();
  const shippingCustomerId = readWorkspaceUrlParam('shipping-crm-customer').trim();
  const genericCustomerId = String(
    readWorkspaceUrlParam('crmCustomerId') || readWorkspaceUrlParam('customerId'),
  ).trim();
  if (canonicalOrderNo || legacyOrderNo) {
    orderContextNo.value = canonicalOrderNo || legacyOrderNo;
    crmCustomerContextId.value = shippingCustomerId;
  } else if (genericOrderNo) {
    orderContextNo.value = genericOrderNo;
    crmCustomerContextId.value = genericCustomerId;
  } else {
    orderContextNo.value = '';
    crmCustomerContextId.value = shippingCustomerId || genericCustomerId;
  }
  activeView.value = views.some(view => view.key === requestedView) ? requestedView : 'pending';
  query.value = orderContextNo.value ? '' : readWorkspaceUrlParam('shipping-q');
  page.value = orderContextNo.value ? 1 : readWorkspaceUrlPage('shipping-page');
  restoringWorkspaceState = false;
}

function handleShippingPopstate() {
  if (!workspaceMounted) return;
  restoreShippingStateFromUrl();
  syncShippingStateToUrl();
  loadRows();
}

watch([activeView, query], () => {
  if (restoringWorkspaceState) return;
  page.value = 1;
  syncShippingStateToUrl();
}, { flush: 'sync' });
watch(page, () => { if (!restoringWorkspaceState) syncShippingStateToUrl(); }, { flush: 'sync' });

async function loadAllPages(loader, params = {}) {
  const first = await loader({ ...params, page: 1, pageSize: 100 });
  const rows = [...first.items];
  for (let current = 2; current <= first.totalPages; current += 1) {
    const result = await loader({ ...params, page: current, pageSize: 100 });
    rows.push(...result.items);
  }
  return rows;
}

async function loadRows() {
  const requestSequence = ++loadRequestSequence;
  loading.value = true;
  loadError.value = '';
  const scope = {
    ...(orderContextNo.value ? { orderNo: orderContextNo.value } : {}),
    ...(crmCustomerContextId.value ? { crmCustomerId: crmCustomerContextId.value } : {}),
  };
  try {
    const [contractRows, shipmentRows, entityRows] = await Promise.all([
      loadAllPages(loadCrmShipmentContracts, scope),
      loadAllPages(loadCrmShipments, scope),
      loadCompanyEntities(),
    ]);
    if (requestSequence !== loadRequestSequence) return;
    contracts.value = contractRows;
    shipments.value = shipmentRows;
    companyEntities.value = Array.isArray(entityRows) ? entityRows : [];
  } catch (error) {
    if (requestSequence !== loadRequestSequence) return;
    loadError.value = error?.message || '发货数据加载失败';
  } finally {
    if (requestSequence === loadRequestSequence) loading.value = false;
  }
}

function clearOrderContext() {
  if (!orderContextNo.value && !crmCustomerContextId.value) return;
  orderContextNo.value = '';
  crmCustomerContextId.value = '';
  page.value = 1;
  syncShippingStateToUrl();
  loadRows();
}

function businessInfoFromCustomer(customer) {
  return {
    fullName: String(customer?.fullName || customer?.customerFullName || '').trim(),
    taxNumber: String(customer?.taxNumber || '').trim(),
    bankName: String(customer?.bankName || '').trim(),
    bankAccount: String(customer?.bankAccount || '').trim(),
    address: String(customer?.businessAddress || customer?.address || '').trim(),
    phone: String(customer?.businessPhone || customer?.phone || '').trim(),
  };
}

function displayCustomer(customer) {
  return String(customer?.shortName || customer?.name || customer?.customerName || '').trim();
}

function customerInfoFromContract(contract) {
  const snapshot = contract?.customerBusinessInfo || contract?.crmCustomerSnapshot || {};
  return Object.assign(emptyBusinessInfo(), clone(snapshot), {
    fullName: String(snapshot.fullName || contract?.customerFullName || '').trim(),
    address: String(snapshot.address || snapshot.businessAddress || '').trim(),
    phone: String(snapshot.phone || snapshot.businessPhone || '').trim(),
  });
}

function companyInfoFromEntity(entity) {
  if (!entity) return {};
  return {
    id: String(entity.id || entity.companyEntityId || ''),
    companyName: String(entity.companyName || entity.fullName || '').trim(),
    fullName: String(entity.fullName || entity.companyName || '').trim(),
    taxNumber: String(entity.taxNumber || '').trim(),
    bankName: String(entity.bankName || '').trim(),
    bankAccount: String(entity.bankAccount || '').trim(),
    address: String(entity.address || entity.businessAddress || '').trim(),
    phone: String(entity.phone || entity.businessPhone || '').trim(),
  };
}

function contractCompanyEntity(contract) {
  const entityId = String(contract?.companyEntityId || '').trim();
  const companyName = String(contract?.sellerName || contract?.signingCompany || '').trim();
  return companyEntities.value.find(item => (
    (entityId && String(item.id || '') === entityId)
    || (companyName && String(item.companyName || '').trim() === companyName)
  )) || null;
}

function syncCustomerBusinessInfoDraft() {
  customerBusinessInfoDraft.value = clone(form.customerBusinessInfo) || emptyBusinessInfo();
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
  if (!isEditing.value || (form.contractId && form.customerId)) return;
  customerFocused.value = true;
  customerSearch.value = '';
  customerActiveIndex.value = 0;
  customerRows.value = [];
  searchCustomers();
}

function updateCustomerSearch(value) {
  if (!isEditing.value || (form.contractId && form.customerId)) return;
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
  if (!isEditing.value || (form.contractId && form.customerId) || !customer?.id) return;
  form.customerId = String(customer.id);
  form.customerName = displayCustomer(customer);
    form.customerBusinessInfo = businessInfoFromCustomer(customer);
  syncCustomerBusinessInfoDraft();
  customerBusinessInfoEditing.value = false;
  customerBusinessInfoError.value = '';
  validationErrorField.value = '';
  closeCustomerPicker();
}

function clearCustomer() {
  if (!isEditing.value || form.contractId) return;
  form.customerId = '';
  form.customerName = '';
  form.customerBusinessInfo = emptyBusinessInfo();
  syncCustomerBusinessInfoDraft();
  customerBusinessInfoEditing.value = false;
  customerBusinessInfoError.value = '';
  closeCustomerPicker();
}

function beginCustomerBusinessInfoEdit() {
  if (!isEditing.value || !form.customerId) return;
  customerBusinessInfoError.value = '';
  syncCustomerBusinessInfoDraft();
  customerBusinessInfoEditing.value = true;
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
    syncCustomerBusinessInfoDraft();
    customerBusinessInfoEditing.value = false;
    return true;
  } catch (error) {
    customerBusinessInfoError.value = error instanceof Error ? error.message : '客户工商信息保存失败';
    return false;
  } finally {
    customerBusinessInfoSaving.value = false;
  }
}

function chooseCompanyValue(value) {
  if (!isEditing.value || (form.contractId && form.companyEntityId)) return;
  const entity = companyEntities.value.find(item => String(item.id) === String(value));
  form.companyEntityId = entity ? String(entity.id || '') : '';
  form.companyName = entity ? String(entity.companyName || '').trim() : '';
  form.companyBusinessInfo = companyInfoFromEntity(entity);
  validationErrorField.value = '';
  drawerError.value = '';
}

function deliveryDefaults(contract) {
  const delivery = contract?.contractDetails?.delivery || contract?.details?.delivery || {};
  return {
    deliveryAddress: delivery.address || '',
  };
}

function shipmentQuantityForLine(shipment, lineId) {
  return number((shipment?.items || []).find(item => String(item.productLineId) === String(lineId))?.shippedQuantity);
}

function editableRemaining(product) {
  return number(product.remainingQuantity) + shipmentQuantityForLine(selectedShipment.value, product.productLineId);
}

function buildProductForm(contract, shipment = null) {
  return (contract?.shipmentProducts || []).map(product => {
    const existingQuantity = shipmentQuantityForLine(shipment, product.productLineId);
    return {
      productLineId: product.productLineId,
      productName: product.productName || '',
      kingdeeCode: product.kingdeeCode || '',
      specModel: product.specModel || '',
      brandModel: product.brandModel || '',
      unit: product.unit || '',
      contractQuantity: number(product.contractQuantity),
      shippedQuantity: number(product.shippedQuantity),
      remainingQuantity: number(product.remainingQuantity),
      selected: existingQuantity > 0,
      quantity: existingQuantity > 0 ? existingQuantity : '',
    };
  });
}

function buildNonContractProductForm(shipment = null) {
  const rows = Array.isArray(shipment?.items) ? shipment.items : [];
  if (!rows.length) return shipment ? [] : [emptyNonContractItem()];
  return rows.map((product, index) => ({
    clientKey: String(product.id || product.itemId || `non-contract-${index}`),
    productLineId: String(product.productLineId || product.splitProductLineId || product.itemId || ''),
    productId: String(product.productId || ''),
    kingdeeCode: String(product.kingdeeCode || ''),
    productName: String(product.productName || ''),
    specModel: String(product.specModel || ''),
    brandModel: String(product.brandModel || ''),
    unit: String(product.unit || ''),
    selected: true,
    quantity: product.shippedQuantity ?? product.quantity ?? '',
    isNonContract: true,
  }));
}

function assignContractParties(target, contract) {
  if (!contract) return;
  const customerId = String(contract.customerId || contract.crmCustomerId || '').trim();
  const customerName = String(contract.customerName || contract.customerShortName || contract.customerFullName || '').trim();
  const entity = contractCompanyEntity(contract);
  const companyEntityId = String(contract.companyEntityId || entity?.id || '').trim();
  const companyName = String(contract.sellerName || contract.signingCompany || entity?.companyName || '').trim();
  Object.assign(target, {
    customerId,
    customerName,
    customerBusinessInfo: customerInfoFromContract(contract),
    companyEntityId,
    companyName,
    companyBusinessInfo: Object.keys(contract.companyBusinessInfo || {}).length
      ? clone(contract.companyBusinessInfo)
      : companyInfoFromEntity(entity),
  });
}

function applyForm(shipment = null, contract = null) {
  const next = emptyForm();
  const activeContract = contract || contracts.value.find(item => String(item.id) === String(shipment?.contractId || '')) || null;
  if (!shipment && isEditing.value) next.registrar = currentRegistrarName();
  if (shipment) {
    Object.assign(next, {
      customerId: String(shipment.customerId || shipment.crmCustomerId || ''),
      customerName: String(shipment.customerName || ''),
      customerBusinessInfo: Object.assign(
        emptyBusinessInfo(),
        clone(shipment.customerBusinessInfo || {}),
        businessInfoFromCustomer(shipment.customerBusinessInfo || {}),
      ),
      companyEntityId: String(shipment.companyEntityId || ''),
      companyName: String(shipment.companyName || ''),
      companyBusinessInfo: companyInfoFromEntity(shipment.companyBusinessInfo || {}),
      contractId: shipment.contractId || '',
      shipmentDate: shipment.shipmentDate || '',
      logisticsCompany: shipment.logisticsCompany || '',
      trackingNo: shipment.trackingNo || '',
      actualFreight: shipment.actualFreight ?? '',
      registrar: shipment.registrar || shipment.createdByName || shipment.createdBy || '',
      deliveryAddress: shipment.deliveryAddress || '',
      note: shipment.note || '',
      attachments: Array.isArray(shipment.attachments) ? shipment.attachments : [],
      items: activeContract ? buildProductForm(activeContract, shipment) : buildNonContractProductForm(shipment),
    });
    if (activeContract) assignContractParties(next, activeContract);
  } else if (activeContract) {
    Object.assign(next, {
      contractId: activeContract.id,
      ...deliveryDefaults(activeContract),
      items: buildProductForm(activeContract),
    });
    assignContractParties(next, activeContract);
  } else {
    next.items = buildNonContractProductForm();
  }
  Object.assign(form, next);
  syncCustomerBusinessInfoDraft();
  customerBusinessInfoEditing.value = false;
  customerBusinessInfoError.value = '';
  validationErrorField.value = '';
  closeCustomerPicker();
  pendingFiles.value = [];
  removedAttachmentIds.value = [];
  attachmentDeleteTarget.value = null;
  attachmentDragActive.value = false;
  attachmentDragDepth = 0;
  selectedContract.value = activeContract;
  originalForm.value = clone(form);
}

async function focusDrawer() {
  await nextTick();
  drawerCloseRef.value?.focus?.();
}

function rememberFocus(contractId = '') {
  lastFocusedElement = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  lastFocusedContractId = String(contractId || '');
}

function restoreFocus() {
  let target = lastFocusedElement?.isConnected ? lastFocusedElement : null;
  if (!target && lastFocusedContractId) {
    target = [...document.querySelectorAll('[data-ai-action="shipment.record.create"][data-contract-id]')]
      .find(element => element.dataset.contractId === lastFocusedContractId) || null;
  }
  target?.focus?.({ preventScroll: true });
  lastFocusedElement = null;
  lastFocusedContractId = '';
}

async function openCreate(contract = null) {
  if (!canCreate.value) return;
  rememberFocus(contract?.id);
  selectedShipment.value = null;
  selectedContract.value = contract;
  isEditing.value = true;
  drawerError.value = '';
  voidConfirmOpen.value = false;
  applyForm(null, contract);
  drawerOpen.value = true;
  await focusDrawer();
}

async function openContractOverview(event, contract) {
  if (event?.currentTarget?.closest('.crm-shipment-table-scroll')?.dataset.dragged === 'true') return;
  await contractDetailRef.value?.openContract?.(contract, event?.currentTarget || null);
}

async function openShipmentDetail(event, shipment) {
  if (event?.currentTarget?.closest('.crm-shipment-table-scroll')?.dataset.dragged === 'true') return;
  rememberFocus();
  selectedShipment.value = shipment;
  selectedContract.value = contracts.value.find(item => String(item.id) === String(shipment.contractId)) || null;
  isEditing.value = false;
  drawerError.value = '';
  voidConfirmOpen.value = false;
  applyForm(shipment, selectedContract.value);
  drawerOpen.value = true;
  await focusDrawer();
}

function startEdit() {
  if (!selectedShipment.value?.canEdit) return;
  isEditing.value = true;
  originalForm.value = clone(form);
}

function closeImmediately() {
  drawerOpen.value = false;
  isEditing.value = false;
  selectedShipment.value = null;
  selectedContract.value = null;
  voidConfirmOpen.value = false;
  nextTick(restoreFocus);
}

async function requestClose(action = 'close') {
  if (saving.value || voiding.value) return;
  if (formChanged.value) {
    pendingCloseAction.value = action;
    discardConfirmOpen.value = true;
    await nextTick();
    discardDialogRef.value?.querySelector('[data-discard-cancel]')?.focus({ preventScroll: true });
    return;
  }
  if (action === 'cancel' && selectedShipment.value) {
    applyForm(selectedShipment.value, selectedContract.value);
    isEditing.value = false;
    return;
  }
  closeImmediately();
}

async function openVoidConfirm() {
  if (voiding.value) return;
  voidConfirmOpen.value = true;
  await nextTick();
  voidDialogRef.value?.querySelector('[data-void-cancel]')?.focus({ preventScroll: true });
}

function discardChanges() {
  const action = pendingCloseAction.value;
  discardConfirmOpen.value = false;
  pendingCloseAction.value = '';
  if (action === 'cancel' && selectedShipment.value) {
    applyForm(selectedShipment.value, selectedContract.value);
    isEditing.value = false;
  } else {
    closeImmediately();
  }
}

function selectContract(contractId) {
  if (customerBusinessInfoEditing.value) return;
  const contract = contracts.value.find(item => String(item.id) === String(contractId)) || null;
  const baseline = clone(originalForm.value);
  const retainedPendingFiles = [...pendingFiles.value];
  const retainedRemovedAttachmentIds = [...removedAttachmentIds.value];
  const retained = {
    customerId: form.customerId,
    customerName: form.customerName,
    customerBusinessInfo: clone(form.customerBusinessInfo),
    companyEntityId: form.companyEntityId,
    companyName: form.companyName,
    companyBusinessInfo: clone(form.companyBusinessInfo),
    shipmentDate: form.shipmentDate,
    logisticsCompany: form.logisticsCompany,
    trackingNo: form.trackingNo,
    actualFreight: form.actualFreight,
    registrar: form.registrar,
    deliveryAddress: form.deliveryAddress,
    note: form.note,
    attachments: clone(form.attachments),
  };
  applyForm(null, contract);
  Object.assign(form, {
    shipmentDate: retained.shipmentDate,
    logisticsCompany: retained.logisticsCompany,
    trackingNo: retained.trackingNo,
    actualFreight: retained.actualFreight,
    registrar: retained.registrar,
    note: retained.note,
  });
  if (!contract) {
    Object.assign(form, retained, { contractId: '', items: [emptyNonContractItem()] });
  }
  selectedContract.value = contract;
  pendingFiles.value = retainedPendingFiles;
  removedAttachmentIds.value = retainedRemovedAttachmentIds;
  validationErrorField.value = '';
  drawerError.value = '';
  originalForm.value = baseline;
}

function toggleProduct(row) {
  clearValidationError('contract-products');
  if (!row.selected) {
    row.quantity = '';
    return;
  }
  row.quantity = editableRemaining(row);
}

function addNonContractProduct() {
  if (!isEditing.value || form.contractId) return;
  if (form.items.length >= 100) {
    drawerError.value = '单次发货最多添加100项产品';
    return;
  }
  form.items.push(emptyNonContractItem());
  validationErrorField.value = '';
  drawerError.value = '';
  nextTick(() => {
    const field = `non-contract-product-${form.items.length - 1}-name`;
    drawerDialogRef.value?.querySelector(`[data-shipment-field="${field}"]`)?.focus?.({ preventScroll: true });
  });
}

function removeNonContractProduct(index) {
  if (!isEditing.value || form.contractId) return;
  form.items.splice(index, 1);
  validationErrorField.value = '';
  drawerError.value = '';
}

function hasFieldError(field) {
  return validationErrorField.value === field;
}

function clearValidationError(field = '') {
  if (!field || validationErrorField.value === field) {
    validationErrorField.value = '';
    drawerError.value = '';
  }
}

async function focusValidationField(field) {
  validationErrorField.value = field;
  await nextTick();
  const target = drawerDialogRef.value?.querySelector(`[data-shipment-field="${field}"]`);
  target?.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
  const focusTarget = target?.matches?.('input,select,textarea,button,[tabindex]')
    ? target
    : target?.querySelector?.('input,select,textarea,button,[tabindex]');
  focusTarget?.focus?.({ preventScroll: true });
}

function payload() {
  const common = {
    contractId: form.contractId,
    customerId: String(form.customerId || '').trim(),
    customerName: String(form.customerName || '').trim(),
    customerBusinessInfo: clone(form.customerBusinessInfo) || {},
    companyEntityId: String(form.companyEntityId || '').trim(),
    companyName: String(form.companyName || '').trim(),
    companyBusinessInfo: selectedCompanyEntity.value
      ? companyInfoFromEntity(selectedCompanyEntity.value)
      : (clone(form.companyBusinessInfo) || {}),
  };
  return {
    ...common,
    shipmentDate: form.shipmentDate,
    logisticsCompany: String(form.logisticsCompany || '').trim(),
    trackingNo: String(form.trackingNo || '').trim(),
    actualFreight: String(form.actualFreight ?? '').trim() === '' ? null : Number(form.actualFreight),
    registrar: String(form.registrar || '').trim(),
    deliveryAddress: String(form.deliveryAddress || '').trim(),
    note: String(form.note || '').trim(),
    items: form.contractId
      ? form.items.filter(row => row.selected && number(row.quantity) > 0).map(row => ({
        productLineId: row.productLineId,
        quantity: row.quantity,
      }))
      : form.items.map(row => ({
        productLineId: String(row.productLineId || '').trim(),
        productId: String(row.productId || '').trim(),
        kingdeeCode: String(row.kingdeeCode || '').trim(),
        productName: String(row.productName || '').trim(),
        specModel: String(row.specModel || '').trim(),
        brandModel: String(row.brandModel || '').trim(),
        unit: String(row.unit || '').trim(),
        quantity: row.quantity,
      })),
    updatedAt: selectedShipment.value?.updatedAt || '',
  };
}

function validateForm() {
  if (customerBusinessInfoEditing.value) return { message: '请先保存或取消客户工商信息编辑', field: 'customer' };
  if (!form.customerId) return { message: '请选择发货客户', field: 'customer' };
  if (!String(form.customerName || '').trim()) return { message: '发货客户名称不能为空', field: 'customer' };
  if (!form.companyEntityId) return { message: '请选择我方主体', field: 'company' };
  if (!String(form.companyName || '').trim()) return { message: '我方主体名称不能为空', field: 'company' };
  if (!form.shipmentDate) return { message: '请选择发货日期', field: 'shipment-date' };
  const actualFreight = String(form.actualFreight ?? '').trim();
  const actualFreightValidity = actualFreightInputRef.value?.validity;
  if (
    actualFreightValidity?.badInput
    || actualFreightValidity?.rangeUnderflow
    || actualFreightValidity?.stepMismatch
    || (
      actualFreight
      && (
        !/^\d+(\.\d{1,2})?$/.test(actualFreight)
        || !Number.isFinite(Number(actualFreight))
        || Number(actualFreight) < 0
      )
    )
  ) {
    return { message: '实际运费必须为大于等于0的有效金额，且最多保留两位小数', field: 'actual-freight' };
  }
  if (!form.contractId) {
    if (!form.items.length) return { message: '请至少新增一个无合同发货产品', field: 'non-contract-products' };
    for (let index = 0; index < form.items.length; index += 1) {
      const row = form.items[index];
      if (!String(row.productName || '').trim()) {
        return { message: `请填写第${index + 1}行产品名称`, field: `non-contract-product-${index}-name` };
      }
      const rawQuantity = String(row.quantity ?? '').trim();
      if (!/^\d+(\.\d{1,3})?$/.test(rawQuantity) || number(rawQuantity) <= 0 || number(rawQuantity) > 99999999999.999) {
        return { message: `${row.productName || `第${index + 1}行产品`}的发货数量必须大于0、最多保留三位小数且不超过99999999999.999`, field: `non-contract-product-${index}-quantity` };
      }
    }
    return null;
  }
  if (!selectedContract.value) return { message: '绑定的合同不存在或已不可用', field: 'contract' };
  const selected = form.items.filter(row => row.selected);
  if (!selected.length) return { message: '请至少选择一个发货产品', field: 'contract-products' };
  for (let index = 0; index < selected.length; index += 1) {
    const row = selected[index];
    const originalIndex = form.items.indexOf(row);
    if (number(row.quantity) <= 0) return { message: `${row.productName || '产品'}的本次发货数量必须大于0`, field: `contract-product-${originalIndex}-quantity` };
    if (!/^\d+(\.\d{1,3})?$/.test(String(row.quantity))) return { message: `${row.productName || '产品'}的发货数量最多保留三位小数`, field: `contract-product-${originalIndex}-quantity` };
    if (number(row.quantity) > editableRemaining(row)) return { message: `${row.productName || '产品'}的本次发货数量超过待发数量`, field: `contract-product-${originalIndex}-quantity` };
  }
  return null;
}

function formatSize(value) {
  const bytes = Number(value || 0);
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function attachmentId(attachment) {
  return String(attachment?.id || attachment?.attachmentId || '');
}

function visibleAttachments() {
  const removed = new Set(removedAttachmentIds.value);
  return form.attachments.filter(item => !removed.has(attachmentId(item)));
}

function validateFiles(fileList) {
  const files = Array.from(fileList || []);
  const allowed = new Set(['bmp', 'csv', 'doc', 'docx', 'gif', 'jpeg', 'jpg', 'pdf', 'png', 'ppt', 'pptx', 'rar', 'txt', 'webp', 'xls', 'xlsx', 'zip']);
  for (const file of files) {
    const suffix = String(file.name || '').split('.').pop().toLowerCase();
    if (!allowed.has(suffix)) throw new Error(`附件「${file.name}」的文件类型不支持`);
    if (Number(file.size || 0) <= 0) throw new Error(`附件「${file.name}」内容为空`);
    if (Number(file.size || 0) > 10 * 1024 * 1024) throw new Error(`附件「${file.name}」不能超过10MB`);
  }
  if (visibleAttachments().length + pendingFiles.value.length + files.length > 30) {
    throw new Error('单笔发货最多保留30个附件');
  }
  return files;
}

function addPendingFiles(fileList) {
  drawerError.value = '';
  try {
    const files = validateFiles(fileList);
    const existingKeys = new Set(pendingFiles.value.map(file => `${file.name}:${file.size}:${file.lastModified}`));
    for (const file of files) {
      const key = `${file.name}:${file.size}:${file.lastModified}`;
      if (!existingKeys.has(key)) {
        pendingFiles.value.push(file);
        existingKeys.add(key);
      }
    }
  } catch (error) {
    drawerError.value = error?.message || '附件选择失败';
  }
  if (attachmentInput.value) attachmentInput.value.value = '';
}

function requestExistingAttachmentDelete(attachment) {
  const id = attachmentId(attachment);
  if (!isEditing.value || saving.value || !id || attachmentDeleteTarget.value) return;
  attachmentDeleteTarget.value = { kind: 'existing', attachment, name: attachment?.name || '未命名附件' };
}

function requestPendingAttachmentDelete(file, index) {
  if (!isEditing.value || saving.value || !file || attachmentDeleteTarget.value) return;
  attachmentDeleteTarget.value = { kind: 'pending', file, index, name: file.name || '未命名附件' };
}

function cancelAttachmentDelete() {
  attachmentDeleteTarget.value = null;
}

function confirmAttachmentDelete() {
  const target = attachmentDeleteTarget.value;
  if (!target) return;
  if (target.kind === 'existing') {
    const id = attachmentId(target.attachment);
    if (id && !removedAttachmentIds.value.includes(id)) removedAttachmentIds.value.push(id);
  } else if (target.kind === 'pending') {
    const index = pendingFiles.value.findIndex(file => file === target.file);
    const fallbackIndex = Number(target.index);
    const removeIndex = index >= 0 ? index : fallbackIndex;
    if (removeIndex >= 0 && removeIndex < pendingFiles.value.length) pendingFiles.value.splice(removeIndex, 1);
  }
  attachmentDeleteTarget.value = null;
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

function downloadAttachment(attachment) {
  if (attachment?.url) window.open(attachment.url, '_blank', 'noopener,noreferrer');
}

async function save() {
  const validation = validateForm();
  drawerError.value = validation?.message || '';
  if (validation || saving.value) {
    if (validation?.field) await focusValidationField(validation.field);
    return;
  }
  validationErrorField.value = '';
  saving.value = true;
  try {
    let saved = selectedShipment.value
      ? await updateCrmShipment(selectedShipment.value.id, payload())
      : await createCrmShipment(payload());
    selectedShipment.value = saved;
    for (const attachmentKey of [...removedAttachmentIds.value]) {
      const attachment = form.attachments.find(item => attachmentId(item) === attachmentKey);
      if (!attachment?.legacy) await deleteCrmShipmentAttachment(saved.id, attachmentKey);
      form.attachments = form.attachments.filter(item => attachmentId(item) !== attachmentKey);
      removedAttachmentIds.value = removedAttachmentIds.value.filter(id => id !== attachmentKey);
    }
    if (pendingFiles.value.length) {
      const result = await uploadCrmShipmentAttachments(saved.id, pendingFiles.value);
      form.attachments = Array.isArray(result?.attachments) ? result.attachments : form.attachments;
      pendingFiles.value = [];
    }
    await loadRows();
    saved = shipments.value.find(item => item.id === saved?.id) || saved;
    selectedShipment.value = saved;
    selectedContract.value = contracts.value.find(item => String(item.id) === String(saved?.contractId)) || selectedContract.value;
    isEditing.value = false;
    applyForm(saved, selectedContract.value);
  } catch (error) {
    drawerError.value = error?.message || '发货记录保存失败';
  } finally {
    saving.value = false;
  }
}

async function confirmVoid() {
  if (!selectedShipment.value || voiding.value) return;
  voiding.value = true;
  drawerError.value = '';
  try {
    const saved = await voidCrmShipment(selectedShipment.value.id);
    await loadRows();
    selectedShipment.value = shipments.value.find(item => item.id === saved?.id) || saved;
    selectedContract.value = contracts.value.find(item => String(item.id) === String(saved?.contractId)) || selectedContract.value;
    applyForm(selectedShipment.value, selectedContract.value);
    voidConfirmOpen.value = false;
    isEditing.value = false;
  } catch (error) {
    drawerError.value = error?.message || '发货记录作废失败';
  } finally {
    voiding.value = false;
  }
}

function statusClass(status) {
  if (status === '已发完' || status === '有效') return 'border-emerald-200 bg-emerald-50 text-emerald-700';
  if (status === '已作废' || status === '未配置产品') return 'border-slate-200 bg-slate-100 text-slate-500';
  return 'border-amber-200 bg-amber-50 text-amber-700';
}

function productSummary(row) {
  const products = row.shipmentProducts || [];
  if (!products.length) return '未配置产品';
  const names = products.slice(0, 2).map(item => item.productName || '未命名产品');
  return products.length > 2 ? `${names.join('、')}等${products.length}项` : names.join('、');
}

function shipmentProductSummary(row) {
  const products = row.items || [];
  if (!products.length) return '-';
  const names = products.slice(0, 2).map(item => item.productName || '未命名产品');
  return products.length > 2 ? `${names.join('、')}等${products.length}项` : names.join('、');
}

function tableDragStart(event) {
  if (event.button !== 0 || event.target.closest('button,input,a,select,textarea,[data-crm-filter-surface]')) return;
  const container = event.currentTarget;
  tableDragState = { startX: event.clientX, scrollLeft: container.scrollLeft, dragged: false };
  container.dataset.dragged = 'false';
}

function tableDragMove(event) {
  if (!tableDragState) return;
  const delta = event.clientX - tableDragState.startX;
  if (Math.abs(delta) > 4) {
    tableDragState.dragged = true;
    event.currentTarget.dataset.dragged = 'true';
  }
  event.currentTarget.scrollLeft = tableDragState.scrollLeft - delta;
  if (tableDragState.dragged) event.preventDefault();
}

function tableDragEnd(event) {
  if (!tableDragState) return;
  const container = event.currentTarget;
  const dragged = tableDragState.dragged;
  tableDragState = null;
  window.setTimeout(() => { container.dataset.dragged = 'false'; }, 80);
  if (dragged) event.preventDefault();
}

function openContractRowFromKeyboard(event, contract) {
  if (event.target !== event.currentTarget) return;
  if (!['Enter', ' '].includes(event.key)) return;
  event.preventDefault();
  openContractOverview(event, contract);
}

function openShipmentRowFromKeyboard(event, shipment) {
  if (!['Enter', ' '].includes(event.key)) return;
  event.preventDefault();
  openShipmentDetail(event, shipment);
}

function hasPendingChanges() {
  return Boolean(formChanged.value || contractDetailRef.value?.hasPendingChanges?.());
}

defineExpose({ loadRows, hasPendingChanges });
restoreShippingStateFromUrl();
onMounted(() => {
  workspaceMounted = true;
  window.addEventListener('popstate', handleShippingPopstate);
  syncShippingStateToUrl();
  loadRows();
});
onBeforeUnmount(() => {
  workspaceMounted = false;
  loadRequestSequence += 1;
  customerRequestSequence += 1;
  window.clearTimeout(customerSearchTimer);
  window.removeEventListener('popstate', handleShippingPopstate);
});
</script>

<template>
  <div class="flex h-full min-h-0 flex-col">
    <nav class="flex h-12 shrink-0 items-stretch border-b border-slate-200 bg-white px-3 sm:px-4" aria-label="发货管理视图">
      <div class="flex min-w-0 items-stretch gap-1" role="tablist" aria-label="发货管理视图">
        <button
          v-for="view in views"
          :id="`shipment-view-${view.key}`"
          :key="view.key"
          type="button"
          role="tab"
          class="relative inline-flex min-w-[128px] shrink-0 items-center justify-center gap-2 px-3 text-sm font-semibold transition-colors after:absolute after:inset-x-3 after:bottom-0 after:h-0.5 after:rounded-t"
          :class="activeView === view.key ? 'text-blue-700 after:bg-[#002FA7]' : 'text-slate-500 after:bg-transparent hover:bg-slate-50 hover:text-slate-800'"
          :aria-label="view.label"
          :aria-describedby="`shipment-view-count-${view.key}`"
          :aria-selected="activeView === view.key"
          aria-controls="shipment-view-panel"
          @click="activeView = view.key"
        >
          <component :is="view.icon" class="h-4 w-4" />
          <span>{{ view.label }}</span>
          <span class="inline-flex min-w-6 items-center justify-center rounded px-1.5 py-0.5 text-xs tabular-nums" :class="activeView === view.key ? 'bg-blue-50 text-blue-700' : 'bg-slate-100 text-slate-500'" aria-hidden="true">{{ viewCounts[view.key] }}</span>
          <span :id="`shipment-view-count-${view.key}`" class="sr-only">共 {{ viewCounts[view.key] }} 条</span>
        </button>
      </div>
    </nav>

    <main id="shipment-view-panel" role="tabpanel" :aria-labelledby="`shipment-view-${activeView}`" class="min-h-0 flex-1 p-3 sm:p-4">
      <section class="flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm" :aria-labelledby="activeView === 'ledger' ? 'shipment-ledger-title' : 'shipment-contract-title'">
        <div v-if="loadError" class="mx-3 mt-2 flex items-center justify-between gap-3 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600" role="alert"><span>{{ loadError }}</span><button type="button" class="shrink-0 rounded-md border border-red-200 bg-white px-2.5 py-1 font-semibold text-red-600 hover:bg-red-50 disabled:opacity-60" :disabled="loading" @click="loadRows">重试</button></div>
        <header class="flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
          <div class="min-w-0">
            <div class="flex min-w-0 items-center gap-2">
              <h1 :id="activeView === 'ledger' ? 'shipment-ledger-title' : 'shipment-contract-title'" class="shrink-0 text-base font-semibold text-slate-900">{{ activeView === 'ledger' ? '发货流水' : activeView === 'completed' ? '已发货合同' : '待发货合同' }}</h1>
              <span v-if="orderContextNo || crmCustomerContextId" class="inline-flex min-w-0 max-w-72 items-center gap-1 rounded-md border border-blue-200 bg-blue-50 py-1 pl-2 pr-1 text-[11px] font-bold text-blue-700">
                <span v-if="orderContextNo" class="min-w-0 truncate" :title="`订单 ${orderContextNo}`">订单 {{ orderContextNo }}</span>
                <span v-else class="min-w-0 truncate" :title="`客户 ${crmCustomerContextId}`">客户 {{ crmCustomerContextId }}</span>
                <button type="button" class="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-blue-700 hover:bg-blue-100" :aria-label="orderContextNo ? `退出订单 ${orderContextNo} 上下文` : `退出客户 ${crmCustomerContextId} 上下文`" title="查看全部订单发货" @click="clearOrderContext"><X class="h-3 w-3" /></button>
              </span>
            </div>
            <p class="mt-0.5 text-xs text-slate-500">{{ activeView === 'ledger' ? '每次发货独立留痕，作废记录仍保留在流水中' : activeView === 'completed' ? '合同内全部产品数量均已发完' : '包含未发货、部分发货及尚未配置产品的合同' }}</p>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            <label class="relative hidden sm:block">
              <span class="sr-only">搜索发货数据</span>
              <Search class="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-slate-400" />
              <input v-model.trim="query" type="search" class="h-8 w-64 rounded-md border border-slate-200 pl-8 pr-8 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" aria-label="搜索发货数据" :placeholder="activeView === 'ledger' ? '搜索项目、合同、物流单号或产品' : '搜索项目、客户、合同或产品'" />
              <button v-if="query" type="button" class="absolute right-1.5 top-1/2 flex h-5 w-5 -translate-y-1/2 items-center justify-center rounded text-slate-400 hover:bg-slate-100" aria-label="清除发货搜索" @click="query = ''"><X class="h-3.5 w-3.5" /></button>
            </label>
            <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 disabled:opacity-60" aria-label="刷新发货数据" title="刷新" :disabled="loading" @click="loadRows"><RefreshCw class="h-4 w-4" :class="loading ? 'animate-spin' : ''" /></button>
            <button type="button" data-ai-action="shipment.record.create-global" data-ai-location="toolbar" aria-label="登记发货" aria-haspopup="dialog" :title="canCreate ? '登记发货' : '暂无登记发货权限'" class="inline-flex h-8 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md bg-blue-600 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-blue-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="!canCreate || loading" @click="openCreate(null)"><Plus class="h-4 w-4" aria-hidden="true" />登记发货</button>
          </div>
        </header>

        <div class="crm-shipment-table-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing" style="scrollbar-width:none" @mousedown="tableDragStart" @mousemove="tableDragMove" @mouseup="tableDragEnd" @mouseleave="tableDragEnd">
          <table v-if="activeView !== 'ledger'" class="w-full min-w-[1708px] select-none border-separate border-spacing-0 text-sm">
            <caption class="sr-only">{{ activeView === 'completed' ? '已发货合同列表' : '待发货合同列表' }}</caption>
            <colgroup><col class="w-14" /><col class="w-64" /><col class="w-52" /><col class="w-44" /><col class="w-28" /><col class="w-24" /><col class="w-28" /><col class="w-28" /><col class="w-28" /><col class="w-28" /><col class="w-28" /><col class="w-28" /><col class="w-28" /><col class="w-32" /></colgroup>
            <thead class="sticky top-0 z-20 bg-slate-50 text-xs text-slate-600"><tr>
              <th v-for="label in ['序号','项目名称','客户名称','合同编号','签订日期','产品项','合同数量','已发数量','待发数量','发货状态','最近发货','业务员','商务']" :key="label" scope="col" class="border-b border-r border-slate-200 px-3 py-3 text-center font-semibold">{{ label }}</th>
              <th data-ai-column="shipment-operation" scope="col" class="sticky right-0 z-30 w-32 min-w-32 border-b border-l border-slate-200 bg-slate-50 px-3 py-3 text-center font-semibold shadow-[-6px_0_10px_-8px_rgba(15,23,42,0.45)]">操作</th>
            </tr></thead>
            <tbody>
              <tr v-if="loading"><td colspan="14" class="px-4 py-16 text-center text-sm text-slate-400"><span class="inline-flex items-center gap-2"><Loader2 class="h-4 w-4 animate-spin" />正在加载发货合同...</span></td></tr>
              <tr v-else-if="!pagedRows.length"><td colspan="14" class="px-4 py-16 text-center text-sm text-slate-400">{{ activeView === 'completed' ? '暂无已发完合同' : '暂无待发货合同' }}</td></tr>
              <tr v-for="(row, index) in pagedRows" v-else :key="row.id" class="group cursor-pointer odd:bg-white even:bg-slate-50/50 hover:bg-blue-50/60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-blue-500" tabindex="0" :aria-label="`查看合同详情：${row.name || row.contractNo || ''}`" data-ai-action="shipment.contract.open" @click="openContractOverview($event, row)" @keydown="openContractRowFromKeyboard($event, row)">
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-500">{{ (safePage - 1) * PAGE_SIZE + index + 1 }}</td>
                <td class="max-w-64 border-b border-r border-slate-100 px-3 py-3 font-semibold text-blue-700" :title="row.name">{{ text(row.name) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-700" :title="row.customerName">{{ text(row.customerName) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 font-mono text-slate-700">{{ text(row.contractNo) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(row.signingDate) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-700" :title="productSummary(row)"><span class="line-clamp-2">{{ productSummary(row) }}</span></td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-slate-700">{{ quantity(row.totalProductQuantity) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-blue-700">{{ quantity(row.shippedProductQuantity) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-amber-700">{{ quantity(row.remainingProductQuantity) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center"><span class="inline-flex rounded border px-2 py-0.5 text-xs font-semibold" :class="statusClass(row.shipmentStatus)">{{ row.shipmentStatus }}</span></td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(row.lastShipmentDate) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(row.owner) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(row.businessUserName) }}</td>
                <td data-ai-column="shipment-operation" class="sticky right-0 z-10 w-32 min-w-32 border-b border-l border-slate-200 bg-inherit px-2 py-2 text-center shadow-[-6px_0_10px_-8px_rgba(15,23,42,0.45)] group-hover:bg-blue-50">
                  <button
                    type="button"
                    data-ai-action="shipment.record.create"
                    :data-contract-id="String(row.id || '')"
                    class="inline-flex h-8 items-center gap-1.5 whitespace-nowrap rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-400"
                    :aria-label="`登记发货：${row.name || row.contractNo || '合同'}`"
                    :title="row.canShip ? `登记发货：${row.name || row.contractNo || '合同'}` : '该合同暂无可发货产品'"
                    :disabled="!canCreate || !row.canShip"
                    @click.stop="openCreate(row)"
                  ><Plus class="h-3.5 w-3.5" />登记发货</button>
                </td>
              </tr>
            </tbody>
          </table>

          <table v-else class="w-full min-w-[1720px] select-none border-separate border-spacing-0 text-sm">
            <caption class="sr-only">发货流水列表</caption>
            <colgroup><col class="w-14" /><col class="w-28" /><col class="w-64" /><col class="w-48" /><col class="w-40" /><col class="w-64" /><col class="w-28" /><col class="w-40" /><col class="w-40" /><col class="w-32" /><col class="w-28" /><col class="w-28" /><col class="w-44" /></colgroup>
            <thead class="sticky top-0 z-20 bg-slate-50 text-xs text-slate-600"><tr>
              <th v-for="label in ['序号','发货日期','项目名称','客户名称','合同编号','发货产品','发货数量','物流公司','物流单号','实际运费','登记人','状态','更新时间']" :key="label" scope="col" class="border-b border-r border-slate-200 px-3 py-3 text-center font-semibold">{{ label }}</th>
            </tr></thead>
            <tbody>
              <tr v-if="loading"><td colspan="13" class="px-4 py-16 text-center text-sm text-slate-400"><span class="inline-flex items-center gap-2"><Loader2 class="h-4 w-4 animate-spin" />正在加载发货流水...</span></td></tr>
              <tr v-else-if="!pagedRows.length"><td colspan="13" class="px-4 py-16 text-center text-sm text-slate-400">暂无发货流水</td></tr>
              <tr v-for="(row, index) in pagedRows" v-else :key="row.id" class="group cursor-pointer odd:bg-white even:bg-slate-50/50 hover:bg-blue-50/60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-blue-500" tabindex="0" :aria-label="`查看发货流水 ${row.shipmentDate || ''} ${row.projectName || row.customerName || '无合同发货'}`" data-ai-action="shipment.record.open" @click="openShipmentDetail($event, row)" @keydown="openShipmentRowFromKeyboard($event, row)">
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-500">{{ (safePage - 1) * PAGE_SIZE + index + 1 }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-700">{{ text(row.shipmentDate) }}</td>
                <td class="max-w-64 border-b border-r border-slate-100 px-3 py-3 font-semibold text-blue-700" :title="row.projectName || (row.hasContract === false ? '无合同发货' : '')">{{ row.hasContract === false || row.isContractShipment === false ? '无合同发货' : text(row.projectName) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-700" :title="row.customerName">{{ text(row.customerName) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 font-mono text-slate-700">{{ row.hasContract === false || row.isContractShipment === false ? '无合同' : text(row.contractNo) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-700" :title="shipmentProductSummary(row)"><span class="line-clamp-2">{{ shipmentProductSummary(row) }}</span></td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-blue-700">{{ quantity(row.totalQuantity) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-600">{{ text(row.logisticsCompany) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 font-mono text-slate-600">{{ text(row.trackingNo) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-slate-700">{{ money(row.actualFreight) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(row.registrar || row.createdByName || row.createdBy) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center"><span class="inline-flex rounded border px-2 py-0.5 text-xs font-semibold" :class="statusClass(row.status)">{{ row.status }}</span></td>
                <td class="border-b border-slate-100 px-3 py-3 text-center text-xs text-slate-500">{{ formatTime(row.updatedAt) }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <footer class="flex h-11 shrink-0 items-center justify-between border-t border-slate-200 bg-white px-4 text-xs text-slate-500"><span>共 {{ visibleRows.length }} 条</span><div class="flex items-center gap-2"><button type="button" class="h-7 rounded-md border border-slate-200 px-2 disabled:opacity-40" :disabled="safePage <= 1" @click="page -= 1">上一页</button><span class="tabular-nums">{{ safePage }} / {{ totalPages }}</span><button type="button" class="h-7 rounded-md border border-slate-200 px-2 disabled:opacity-40" :disabled="safePage >= totalPages" @click="page += 1">下一页</button></div></footer>
      </section>
    </main>

    <CrmContractList
      ref="contractDetailRef"
      :crm-permission="crmPermission"
      drawer-only
      @finance-request="emit('finance-request', $event)"
    />

    <Teleport to="body">
      <div v-if="drawerOpen" class="fixed inset-0 z-[2147483600] flex items-stretch justify-end overflow-clip">
        <div class="absolute inset-0 bg-slate-950/35" aria-hidden="true" v-backdrop-dismiss="($event) => { requestClose('close') }" />
        <aside ref="drawerDialogRef" :inert="discardConfirmOpen || voidConfirmOpen || attachmentDeleteTarget ? true : undefined" class="crm-drawer-slide-in relative grid h-full min-h-0 max-h-full w-full max-w-[1180px] grid-rows-[auto_minmax(0,1fr)_auto] self-stretch overflow-clip overscroll-contain border-l border-slate-200 bg-[#f8fafc] shadow-2xl outline-none" role="dialog" aria-modal="true" aria-labelledby="shipment-drawer-title" tabindex="-1" @keydown="handleShipmentDrawerKeydown">
          <header class="z-10 flex shrink-0 items-center justify-between gap-4 border-b border-gray-100 bg-white px-6 py-5 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
            <div class="flex min-w-0 items-center gap-3"><div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-blue-100/50 bg-blue-50 shadow-sm"><Truck class="h-5 w-5 text-blue-600" /></div><div class="min-w-0"><h2 id="shipment-drawer-title" class="line-clamp-1 text-[16px] font-bold leading-tight text-gray-900">{{ form.customerName || (selectedShipment ? '发货详情' : '新增发货') }}</h2><p class="mt-1 truncate text-xs font-medium text-gray-400">{{ selectedShipment ? `${form.contractId ? (selectedShipment.contractNo || '合同发货') : '无合同发货'} · ${selectedShipment.status}` : (form.contractId ? '合同发货登记' : '新增发货登记') }}<span v-if="selectedItemCount"> · {{ selectedItemCount }}项 / {{ quantity(selectedQuantity) }}</span></p></div></div>
            <button ref="drawerCloseRef" type="button" data-dialog-close class="rounded-full p-2 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700 disabled:cursor-not-allowed disabled:opacity-40" :aria-label="saving ? '发货处理中，请稍候' : voiding ? '发货作废处理中，请稍候' : '关闭发货详情'" :disabled="saving || voiding" @click="requestClose('close')"><X class="h-5 w-5" /></button>
          </header>

          <div data-ai-component="shipment-drawer-scroll-body" class="min-h-0 min-w-0 overflow-y-auto overscroll-contain p-6" style="scrollbar-width:none">
            <form class="space-y-5" @submit.prevent="save">
              <section class="grid gap-x-8 gap-y-4 rounded-lg border border-gray-200 bg-white p-5 shadow-sm md:grid-cols-2 md:items-stretch">
                <div class="flex items-center gap-2 md:col-span-2">
                  <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
                  <h3 class="text-[13px] font-semibold text-gray-900">发货主体</h3>
                </div>

                <section class="rounded-lg border border-slate-200 bg-white p-4">
                  <div class="mb-3 flex items-center justify-between gap-3"><h4 class="text-sm font-bold text-slate-800">发货客户</h4><span class="text-xs text-slate-400">客户与工商信息</span></div>
                  <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">选择客户
                    <div class="relative" data-customer-picker="true">
                      <input
                        data-shipment-field="customer"
                        :value="customerFocused ? customerSearch : form.customerName"
                        :readonly="!isEditing || Boolean(form.contractId && form.customerId)"
                        class="h-10 w-full rounded-md border px-3 pr-9 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                        :class="[isEditing && !(form.contractId && form.customerId) ? 'bg-white' : 'bg-slate-50', hasFieldError('customer') ? 'border-red-400 ring-2 ring-red-100' : 'border-slate-300']"
                        :placeholder="isEditing && !(form.contractId && form.customerId) ? '点击搜索客户' : '已保存客户'"
                        role="combobox"
                        aria-label="选择发货客户"
                        :aria-invalid="hasFieldError('customer')"
                        aria-autocomplete="list"
                        aria-controls="shipment-customer-options"
                        :aria-expanded="customerFocused && isEditing && !(form.contractId && form.customerId)"
                        @focus="openCustomerPicker"
                        @input="updateCustomerSearch($event.target.value)"
                        @blur="onCustomerBlur"
                        @keydown="onCustomerKeydown"
                      />
                      <button v-if="form.customerId && isEditing && !form.contractId && !selectedShipment" type="button" class="absolute right-2 top-2.5 text-slate-400 hover:text-slate-700" aria-label="清除发货客户" @mousedown.prevent @click="clearCustomer"><X class="h-4 w-4" /></button>
                      <div v-if="customerFocused && isEditing && !(form.contractId && form.customerId)" id="shipment-customer-options" class="absolute left-0 right-0 top-full z-[150] mt-1 max-h-64 overflow-y-auto rounded-lg border border-slate-200 bg-white shadow-xl" role="listbox" aria-label="发货客户搜索结果">
                        <button v-for="(customer, index) in customerSuggestions" :key="customer.id" type="button" role="option" :aria-selected="customerActiveIndex === index" class="grid w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-4 px-3 py-2.5 text-left text-sm hover:bg-blue-50" :class="customerActiveIndex === index ? 'bg-blue-50' : ''" @mousedown.prevent="selectCustomer(customer)"><span class="min-w-0"><span class="block truncate font-medium text-slate-800">{{ displayCustomer(customer) || '-' }}</span><span v-if="customer.fullName && customer.fullName !== displayCustomer(customer)" class="mt-0.5 block truncate text-xs text-slate-400">工商全称：{{ customer.fullName }}</span></span><span class="max-w-[96px] truncate text-right text-xs text-slate-500" :title="customer.owner || '未分配'">{{ customer.owner || '未分配' }}</span></button>
                        <div v-if="customerLoading" class="px-3 py-3 text-center text-xs text-slate-400">搜索中...</div>
                        <div v-else-if="!customerSuggestions.length" class="px-3 py-3 text-center text-xs text-slate-400">无匹配客户</div>
                      </div>
                    </div>
                  </label>

                  <div class="mt-3 rounded-md border border-slate-100 bg-slate-50/70 p-3">
                    <div class="mb-2 flex items-center justify-between gap-2">
                      <p class="text-[11px] font-semibold text-slate-500">客户工商信息</p>
                      <div v-if="isEditing && form.customerId" class="flex items-center gap-1.5">
                        <button v-if="!customerBusinessInfoEditing" type="button" class="inline-flex h-7 items-center gap-1 rounded-md border border-blue-200 bg-white px-2 text-[11px] font-semibold text-blue-700 hover:bg-blue-50" @click="beginCustomerBusinessInfoEdit"><Pencil class="h-3 w-3" />编辑</button>
                        <template v-else>
                          <button type="button" class="h-7 rounded-md border border-slate-200 bg-white px-2 text-[11px] font-semibold text-slate-600 hover:bg-slate-50" @click="cancelCustomerBusinessInfoEdit">取消</button>
                          <button type="button" class="inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2 text-[11px] font-semibold text-white hover:bg-blue-700 disabled:bg-blue-300" :disabled="customerBusinessInfoSaving" @click="saveCustomerBusinessInfo"><Loader2 v-if="customerBusinessInfoSaving" class="h-3 w-3 animate-spin" /><Check v-else class="h-3 w-3" />{{ customerBusinessInfoSaving ? '保存中' : '保存' }}</button>
                        </template>
                      </div>
                    </div>
                    <div class="grid grid-cols-1 gap-2 md:grid-cols-2">
                      <label v-for="field in businessFields" :key="field.key" class="min-w-0"><span class="mb-1 block text-[11px] text-slate-400">{{ field.label }}</span><textarea v-if="isEditing && customerBusinessInfoEditing && field.multiline" v-model="customerBusinessInfoDraft[field.key]" rows="2" class="min-h-9 w-full resize-y rounded-md border border-slate-300 bg-white px-2.5 py-2 text-xs font-medium text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" /><input v-else-if="isEditing && customerBusinessInfoEditing" v-model="customerBusinessInfoDraft[field.key]" class="h-9 w-full rounded-md border border-slate-300 bg-white px-2.5 text-xs font-medium text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" /><span v-else class="block min-h-9 truncate rounded-md border border-slate-200 bg-slate-100/70 px-2.5 py-2 text-xs font-medium text-slate-700" :title="form.customerBusinessInfo[field.key] || '-'">{{ form.customerBusinessInfo[field.key] || '-' }}</span></label>
                    </div>
                    <p v-if="customerBusinessInfoError" class="mt-2 text-[11px] font-medium text-red-600" role="alert">{{ customerBusinessInfoError }}</p>
                  </div>
                </section>

                <section class="min-w-0 border-b border-gray-100 py-2 md:flex md:h-full md:flex-col">
                  <div class="mb-3 flex items-center justify-between gap-3"><h4 class="text-sm font-bold text-slate-800">我方主体</h4><span class="text-xs text-slate-400">从 CRM 主体中选择</span></div>
                  <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">选择我方主体
                    <div data-shipment-field="company">
                      <CrmSearchableSelect :model-value="companySelectValue" :options="companySelectOptions" :disabled="!isEditing || Boolean(form.contractId && form.companyEntityId)" :clearable="false" :invalid="hasFieldError('company')" size="large" placeholder="请选择我司主体" search-placeholder="搜索我司主体" empty-text="无匹配我司主体" aria-label="我方主体" @change="chooseCompanyValue" />
                    </div>
                  </label>
                  <div class="mt-3 flex-1 rounded-md border border-slate-100 bg-slate-50/70 p-3">
                    <p class="mb-2 text-[11px] font-semibold text-slate-500">我方主体工商信息</p>
                    <div class="grid grid-cols-1 gap-2 md:grid-cols-2"><label v-for="field in companyDisplayFields" :key="field.key" class="min-w-0"><span class="mb-1 block text-[11px] text-slate-400">{{ field.label }}</span><span class="block min-h-9 truncate rounded-md border border-slate-200 bg-slate-100/70 px-2.5 py-2 text-xs font-medium text-slate-700" :title="companyDisplayInfo[field.key] || '-'">{{ companyDisplayInfo[field.key] || '-' }}</span></label></div>
                  </div>
                </section>
              </section>

              <section class="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
                <div class="flex items-start justify-between gap-4 border-b border-gray-100 px-5 py-4">
                  <div class="flex min-w-0 items-start gap-2">
                    <div class="mt-0.5 h-3.5 w-1 shrink-0 rounded-sm bg-blue-600" />
                    <div class="min-w-0"><h3 class="text-[13px] font-semibold text-gray-900">合同发货明细</h3><p class="mt-1 text-xs text-gray-400">可以绑定一份合同；不绑定合同时直接填写本次发货产品</p></div>
                  </div>
                  <div class="shrink-0 text-right"><p class="text-[11px] text-slate-400">本次合计</p><p class="text-sm font-bold tabular-nums text-blue-700">{{ selectedItemCount }} 项 / {{ quantity(selectedQuantity) }}</p></div>
                </div>

                <div class="border-b border-blue-100 bg-blue-50/60 px-4 py-3">
                  <label class="grid items-center gap-3 md:grid-cols-[minmax(0,1fr)_360px]">
                    <span class="min-w-0"><span class="block text-xs font-bold text-slate-800">绑定合同（选填）</span><span class="mt-1 block text-[11px] text-slate-500">绑定时从合同待发产品中登记；不绑定时直接填写产品，已有记录不可切换绑定方式</span></span>
                    <div data-shipment-field="contract">
                      <CrmSearchableSelect v-model="form.contractId" :options="contractOptions" :disabled="!isEditing || Boolean(selectedShipment) || !form.customerId || customerBusinessInfoEditing" :clearable="!selectedShipment" :invalid="hasFieldError('contract')" size="large" menu-width="360px" :placeholder="form.customerId ? '不绑定合同' : '请先选择客户'" search-placeholder="输入项目、客户或合同编号" empty-text="该客户暂无可发货合同" aria-label="绑定合同（选填）" @change="selectContract" />
                    </div>
                  </label>
                </div>

                <template v-if="isContractShipment">
                  <div class="flex h-10 items-center justify-between border-b border-slate-200 px-4"><span class="text-xs font-bold text-slate-700">合同产品</span><span class="text-xs text-slate-400">勾选产品并填写本次发货数量</span></div>
                  <div data-shipment-field="contract-products" tabindex="-1" class="overflow-x-auto outline-none" :class="hasFieldError('contract-products') ? 'ring-2 ring-inset ring-red-100' : ''">
                    <table class="w-full min-w-[860px] border-separate border-spacing-0 text-sm">
                      <caption class="sr-only">合同产品发货数量</caption>
                      <thead class="bg-slate-50 text-xs text-slate-600"><tr><th scope="col" class="w-14 border-b border-r border-slate-200 px-2 py-2.5 text-center">选择</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">产品名称</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">规格型号</th><th scope="col" class="w-20 border-b border-r border-slate-200 px-3 py-2.5 text-center">单位</th><th scope="col" class="w-24 border-b border-r border-slate-200 px-3 py-2.5 text-right">合同数量</th><th scope="col" class="w-24 border-b border-r border-slate-200 px-3 py-2.5 text-right">已发数量</th><th scope="col" class="w-24 border-b border-r border-slate-200 px-3 py-2.5 text-right">待发数量</th><th scope="col" class="w-36 border-b border-slate-200 px-3 py-2.5 text-right">本次发货</th></tr></thead>
                      <tbody>
                        <tr v-if="!form.items.length"><td colspan="8" class="px-4 py-12 text-center text-sm text-slate-400">该合同尚未配置可发货产品</td></tr>
                        <tr v-for="(row, index) in form.items" v-else :key="row.productLineId || row.clientKey || index" class="odd:bg-white even:bg-slate-50/40">
                          <td class="border-b border-r border-slate-100 px-2 py-3 text-center"><input v-if="isEditing" v-model="row.selected" type="checkbox" class="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500" :disabled="editableRemaining(row) <= 0" :aria-label="`选择${row.productName || '产品'}发货`" @change="toggleProduct(row)" /><CheckCircle2 v-else-if="row.selected" class="mx-auto h-4 w-4 text-emerald-600" /><span v-else class="text-slate-300">-</span></td>
                          <td class="border-b border-r border-slate-100 px-3 py-3"><p class="font-semibold text-slate-800">{{ text(row.productName) }}</p><p v-if="row.kingdeeCode" class="mt-0.5 font-mono text-[11px] text-slate-400">{{ row.kingdeeCode }}</p></td>
                          <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-600">{{ text(row.specModel || row.brandModel) }}</td>
                          <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(row.unit) }}</td>
                          <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-slate-700">{{ quantity(row.contractQuantity) }}</td>
                          <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-blue-700">{{ quantity(row.shippedQuantity) }}</td>
                          <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-amber-700">{{ quantity(row.remainingQuantity) }}</td>
                          <td class="border-b border-slate-100 px-3 py-2 text-right"><input v-if="isEditing" v-model="row.quantity" :data-shipment-field="`contract-product-${index}-quantity`" type="number" min="0.001" :max="editableRemaining(row)" step="0.001" class="h-9 w-full rounded-md border bg-white px-3 text-right font-semibold tabular-nums text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100 disabled:text-slate-400" :class="hasFieldError(`contract-product-${index}-quantity`) ? 'border-red-400 ring-2 ring-red-100' : 'border-slate-300'" :disabled="!row.selected" :aria-label="`${row.productName || '产品'}本次发货数量`" :aria-invalid="hasFieldError(`contract-product-${index}-quantity`)" placeholder="0" @input="clearValidationError(`contract-product-${index}-quantity`)" /><span v-else class="font-bold tabular-nums text-slate-800">{{ row.selected ? quantity(row.quantity) : '-' }}</span></td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </template>

                <template v-else>
                  <div class="flex h-11 items-center justify-between border-b border-slate-200 px-4"><span class="text-xs font-bold text-slate-700">无合同发货产品</span><button v-if="isEditing" type="button" data-shipment-field="non-contract-products" data-ai-action="shipment.non-contract-product.add" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-200 bg-white px-3 text-xs font-semibold text-blue-700 hover:bg-blue-50 disabled:cursor-not-allowed disabled:border-slate-200 disabled:bg-slate-100 disabled:text-slate-400" :disabled="form.items.length >= 100" :title="form.items.length >= 100 ? '单次发货最多添加100项产品' : '新增无合同发货产品'" aria-label="新增无合同发货产品" @click="addNonContractProduct"><Plus class="h-3.5 w-3.5" />新增产品</button></div>
                  <div data-shipment-field="non-contract-products" class="overflow-x-auto" :class="hasFieldError('non-contract-products') ? 'ring-2 ring-inset ring-red-100' : ''">
                    <table class="w-full min-w-[1080px] border-separate border-spacing-0 text-sm">
                      <caption class="sr-only">无合同发货产品明细</caption>
                      <thead class="bg-slate-50 text-xs text-slate-600"><tr><th scope="col" class="min-w-44 border-b border-r border-slate-200 px-3 py-2.5 text-left">产品名称</th><th scope="col" class="w-32 border-b border-r border-slate-200 px-3 py-2.5 text-left">产品ID</th><th scope="col" class="w-32 border-b border-r border-slate-200 px-3 py-2.5 text-left">金蝶代码</th><th scope="col" class="w-36 border-b border-r border-slate-200 px-3 py-2.5 text-left">规格型号</th><th scope="col" class="w-36 border-b border-r border-slate-200 px-3 py-2.5 text-left">品牌型号</th><th scope="col" class="w-20 border-b border-r border-slate-200 px-3 py-2.5 text-center">单位</th><th scope="col" class="w-32 border-b border-r border-slate-200 px-3 py-2.5 text-right">发货数量</th><th scope="col" class="w-16 border-b border-slate-200 px-2 py-2.5 text-center">操作</th></tr></thead>
                      <tbody>
                        <tr v-if="!form.items.length"><td colspan="8" class="px-4 py-10 text-center text-sm text-slate-400">暂无无合同发货产品，点击右上角“新增产品”添加</td></tr>
                        <tr v-for="(row, index) in form.items" v-else :key="row.productLineId || row.clientKey || index" class="odd:bg-white even:bg-slate-50/40">
                          <td class="border-b border-r border-slate-100 p-2"><input v-if="isEditing" v-model.trim="row.productName" :data-shipment-field="`non-contract-product-${index}-name`" maxlength="255" class="h-9 w-full rounded-md border bg-white px-2.5 text-sm text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="hasFieldError(`non-contract-product-${index}-name`) ? 'border-red-400 ring-2 ring-red-100' : 'border-slate-300'" :aria-label="`第${index + 1}行产品名称`" :aria-invalid="hasFieldError(`non-contract-product-${index}-name`)" placeholder="必填" @input="clearValidationError(`non-contract-product-${index}-name`)" /><span v-else class="block px-1 font-semibold text-slate-800">{{ text(row.productName) }}</span></td>
                          <td class="border-b border-r border-slate-100 p-2"><input v-if="isEditing" v-model.trim="row.productId" maxlength="128" class="h-9 w-full rounded-md border border-slate-300 bg-white px-2.5 font-mono text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :aria-label="`第${index + 1}行产品ID`" placeholder="选填" /><span v-else class="block break-all px-1 font-mono text-xs text-slate-600">{{ text(row.productId) }}</span></td>
                          <td class="border-b border-r border-slate-100 p-2"><input v-if="isEditing" v-model.trim="row.kingdeeCode" maxlength="128" class="h-9 w-full rounded-md border border-slate-300 bg-white px-2.5 font-mono text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :aria-label="`第${index + 1}行金蝶代码`" placeholder="选填" /><span v-else class="block break-all px-1 font-mono text-xs text-slate-600">{{ text(row.kingdeeCode) }}</span></td>
                          <td class="border-b border-r border-slate-100 p-2"><input v-if="isEditing" v-model.trim="row.specModel" maxlength="255" class="h-9 w-full rounded-md border border-slate-300 bg-white px-2.5 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :aria-label="`第${index + 1}行规格型号`" placeholder="选填" /><span v-else class="block px-1 text-slate-600">{{ text(row.specModel) }}</span></td>
                          <td class="border-b border-r border-slate-100 p-2"><input v-if="isEditing" v-model.trim="row.brandModel" maxlength="255" class="h-9 w-full rounded-md border border-slate-300 bg-white px-2.5 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :aria-label="`第${index + 1}行品牌型号`" placeholder="选填" /><span v-else class="block px-1 text-slate-600">{{ text(row.brandModel) }}</span></td>
                          <td class="border-b border-r border-slate-100 p-2"><input v-if="isEditing" v-model.trim="row.unit" maxlength="32" class="h-9 w-full rounded-md border border-slate-300 bg-white px-2 text-center text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :aria-label="`第${index + 1}行单位`" placeholder="选填" /><span v-else class="block px-1 text-center text-slate-600">{{ text(row.unit) }}</span></td>
                          <td class="border-b border-r border-slate-100 p-2"><input v-if="isEditing" v-model="row.quantity" :data-shipment-field="`non-contract-product-${index}-quantity`" type="number" min="0.001" max="99999999999.999" step="0.001" class="h-9 w-full rounded-md border bg-white px-2.5 text-right font-semibold tabular-nums text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="hasFieldError(`non-contract-product-${index}-quantity`) ? 'border-red-400 ring-2 ring-red-100' : 'border-slate-300'" :aria-label="`第${index + 1}行发货数量`" :aria-invalid="hasFieldError(`non-contract-product-${index}-quantity`)" placeholder="必填" @input="clearValidationError(`non-contract-product-${index}-quantity`)" /><span v-else class="block px-1 text-right font-semibold tabular-nums text-slate-800">{{ quantity(row.quantity) }}</span></td>
                          <td class="border-b border-slate-100 p-2 text-center"><button v-if="isEditing" type="button" data-ai-action="shipment.non-contract-product.remove" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-red-600 hover:bg-red-50" :aria-label="`删除第${index + 1}行无合同发货产品`" @click="removeNonContractProduct(index)"><Trash2 class="h-4 w-4" /></button><span v-else class="text-slate-300">-</span></td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </template>
              </section>

              <section class="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
                <div class="mb-5 flex items-center gap-2"><div class="h-3.5 w-1 rounded-sm bg-[#002FA7]" /><h3 class="text-[13px] font-semibold text-slate-900">发货信息</h3></div>
                <div class="grid gap-4 md:grid-cols-3">
                  <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">物流公司<input v-model.trim="form.logisticsCompany" :readonly="!isEditing" maxlength="128" class="h-10 rounded-md border px-3 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" placeholder="选填" /></label>
                  <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">物流单号<input v-model.trim="form.trackingNo" :readonly="!isEditing" maxlength="128" class="h-10 rounded-md border px-3 font-mono text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" placeholder="选填" /></label>
                  <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">实际运费<input ref="actualFreightInputRef" v-model="form.actualFreight" :readonly="!isEditing" type="number" min="0" step="0.01" inputmode="decimal" data-ai-field="shipment.actual-freight" data-shipment-field="actual-freight" class="h-10 rounded-md border px-3 text-right text-sm font-normal tabular-nums text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="[isEditing ? 'bg-white' : 'bg-slate-100', hasFieldError('actual-freight') ? 'border-red-400 ring-2 ring-red-100' : (isEditing ? 'border-slate-300' : 'border-slate-200')]" :aria-invalid="hasFieldError('actual-freight')" placeholder="选填" @input="clearValidationError('actual-freight')" /></label>
                  <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">发货日期<input v-model="form.shipmentDate" data-shipment-field="shipment-date" :readonly="!isEditing" type="date" required class="h-10 rounded-md border px-3 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="[isEditing ? 'bg-white' : 'bg-slate-100', hasFieldError('shipment-date') ? 'border-red-400 ring-2 ring-red-100' : (isEditing ? 'border-slate-300' : 'border-slate-200')]" :aria-invalid="hasFieldError('shipment-date')" @input="clearValidationError('shipment-date')" /></label>
                  <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">登记人<input v-model.trim="form.registrar" :readonly="!isEditing" type="text" maxlength="128" data-ai-field="shipment.registrar" class="h-10 rounded-md border px-3 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" placeholder="选填" /></label>
                  <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600 md:col-span-3">收货地址<textarea v-model.trim="form.deliveryAddress" :readonly="!isEditing" rows="2" maxlength="2000" class="resize-y rounded-md border px-3 py-2 text-sm font-normal leading-6 text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" placeholder="选填" /></label>
                  <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600 md:col-span-3">发货说明<textarea v-model.trim="form.note" :readonly="!isEditing" rows="3" maxlength="5000" class="resize-y rounded-md border px-3 py-2 text-sm font-normal leading-6 text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" placeholder="选填" /></label>
                  <div class="border-t border-slate-100 pt-4 md:col-span-3">
                    <div class="mb-3 flex items-center justify-between gap-3"><div><p class="text-xs font-semibold text-slate-600">附件</p><p class="mt-1 text-[11px] font-normal text-slate-400">支持图片、PDF 和常用办公文件，单个最大10MB</p></div><span class="text-xs tabular-nums text-slate-400">{{ visibleAttachments().length + pendingFiles.length }} / 30</span></div>
                    <input ref="attachmentInput" type="file" class="sr-only" multiple accept=".bmp,.csv,.doc,.docx,.gif,.jpeg,.jpg,.pdf,.png,.ppt,.pptx,.rar,.txt,.webp,.xls,.xlsx,.zip" @change="addPendingFiles($event.target.files)" />
                    <div v-if="isEditing" class="overflow-hidden rounded-md border-2 border-dashed transition-colors" :class="attachmentDragActive ? 'border-blue-400 bg-blue-50 ring-2 ring-blue-100' : 'border-slate-300 bg-slate-50/50'" @dragenter.prevent="onAttachmentDragEnter" @dragover.prevent @dragleave.prevent="onAttachmentDragLeave" @drop.prevent="onAttachmentDrop"><button type="button" data-ai-action="shipment.attachment.select" class="flex min-h-20 w-full flex-col items-center justify-center gap-1.5 px-3 py-3 text-slate-500 hover:bg-blue-50 hover:text-blue-700" @click="attachmentInput?.click()"><Upload class="h-5 w-5" /><span class="text-xs font-semibold">选择或拖入发货附件</span><span class="text-[11px] text-slate-400">可一次选择多个文件</span></button></div>
                    <div v-if="visibleAttachments().length || pendingFiles.length" class="mt-3 divide-y divide-slate-100 rounded-md border border-slate-200">
                      <div v-for="attachment in visibleAttachments()" :key="attachment.id" class="flex min-h-11 items-center gap-2 px-3 py-2"><Paperclip class="h-4 w-4 shrink-0 text-slate-400" /><span class="min-w-0 flex-1 truncate text-xs font-semibold text-slate-700" :title="attachment.name">{{ attachment.name }}</span><span class="shrink-0 text-[11px] text-slate-400">{{ formatSize(attachment.size) }}</span><button type="button" class="inline-flex h-7 w-7 items-center justify-center rounded text-blue-600 hover:bg-blue-50" :aria-label="`下载${attachment.name}`" @click="downloadAttachment(attachment)"><Download class="h-3.5 w-3.5" /></button><button v-if="isEditing" type="button" class="inline-flex h-7 w-7 items-center justify-center rounded text-red-600 hover:bg-red-50" :aria-label="`移除${attachment.name}`" @click="requestExistingAttachmentDelete(attachment)"><Trash2 class="h-3.5 w-3.5" /></button></div>
                      <div v-for="(file, index) in pendingFiles" :key="`${file.name}-${file.size}-${index}`" class="flex min-h-11 items-center gap-2 bg-blue-50/40 px-3 py-2"><Paperclip class="h-4 w-4 shrink-0 text-blue-500" /><span class="min-w-0 flex-1 truncate text-xs font-semibold text-slate-700" :title="file.name">{{ file.name }}</span><span class="shrink-0 rounded bg-blue-100 px-1.5 py-0.5 text-[10px] font-semibold text-blue-700">待上传</span><span class="shrink-0 text-[11px] text-slate-400">{{ formatSize(file.size) }}</span><button type="button" class="inline-flex h-7 w-7 items-center justify-center rounded text-red-600 hover:bg-red-50" :aria-label="`移除${file.name}`" @click="requestPendingAttachmentDelete(file, index)"><Trash2 class="h-3.5 w-3.5" /></button></div>
                    </div>
                    <div v-else-if="!isEditing" class="flex min-h-16 items-center justify-center rounded-md border border-dashed border-slate-200 bg-slate-50 text-xs text-slate-400">暂无发货附件</div>
                  </div>
                </div>
              </section>
              <div v-if="drawerError" class="sticky bottom-2 z-20 mx-auto max-w-3xl rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm leading-5 text-red-600 shadow-sm" role="alert">{{ drawerError }}</div>
            </form>
          </div>

          <footer class="relative z-20 flex shrink-0 items-center justify-center border-t border-gray-100 bg-white px-6 py-4 shadow-[0_-4px_20px_-8px_rgba(0,0,0,0.05)]">
            <div class="flex flex-wrap items-center justify-center gap-2">
              <template v-if="isEditing"><button type="button" class="h-9 rounded-lg bg-slate-100 px-5 text-[13px] font-bold text-slate-600 hover:bg-slate-200 disabled:cursor-not-allowed disabled:opacity-40" :disabled="saving" @click="requestClose(selectedShipment ? 'cancel' : 'close')">取消</button><button type="button" data-ai-action="shipment.record.save" class="inline-flex h-9 items-center gap-1.5 rounded-lg bg-blue-600 px-6 text-[13px] font-bold text-white shadow-sm hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="saving" @click="save"><Loader2 v-if="saving" class="h-3.5 w-3.5 animate-spin" /><Save v-else class="h-3.5 w-3.5" />{{ saving ? '保存中...' : '保存' }}</button></template>
              <template v-else-if="selectedShipment"><button v-if="selectedShipment.canEdit" type="button" data-ai-action="shipment.record.void" class="h-9 rounded-lg border border-red-100 bg-white px-5 text-[13px] font-bold text-red-500 hover:bg-red-50" @click="openVoidConfirm">作废</button><button v-if="selectedShipment.canEdit" type="button" class="inline-flex h-9 items-center gap-1.5 rounded-lg bg-blue-600 px-6 text-[13px] font-bold text-white shadow-sm hover:bg-blue-700" @click="startEdit"><Pencil class="h-3.5 w-3.5" />编辑</button></template>
            </div>
          </footer>
        </aside>
      </div>

      <div v-if="attachmentDeleteTarget" class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/40 px-4" v-backdrop-dismiss="cancelAttachmentDelete">
        <section ref="attachmentDeleteDialogRef" class="w-full max-w-[360px] rounded-lg border border-gray-200 bg-white p-5 shadow-xl outline-none" role="alertdialog" aria-modal="true" aria-labelledby="shipment-attachment-delete-title" aria-describedby="shipment-attachment-delete-description shipment-attachment-delete-filename" tabindex="-1" @keydown.stop="handleAttachmentDeleteDialogKeydown" @click.stop>
          <h3 id="shipment-attachment-delete-title" class="text-sm font-semibold text-gray-900">确认删除附件？</h3>
          <p id="shipment-attachment-delete-description" class="mt-2 text-xs leading-5 text-gray-500">确认后，该附件将在保存发货记录时移除，需要时可重新上传。</p>
          <p id="shipment-attachment-delete-filename" class="mt-3 truncate rounded-md border border-gray-100 bg-gray-50 px-3 py-2 text-xs text-gray-600" :title="attachmentDeleteTarget.name">{{ attachmentDeleteTarget.name }}</p>
          <div class="mt-5 flex justify-end gap-2">
            <button type="button" data-attachment-delete-cancel class="h-8 rounded-md border border-gray-200 bg-white px-4 text-sm text-gray-600 hover:bg-gray-50" @click="cancelAttachmentDelete">取消</button>
            <button type="button" data-ai-action="shipment.attachment.delete.confirm" class="h-8 rounded-md bg-red-600 px-4 text-sm font-semibold text-white hover:bg-red-700" @click="confirmAttachmentDelete">确认删除</button>
          </div>
        </section>
      </div>

      <div v-if="discardConfirmOpen" ref="discardDialogRef" class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/60 p-4 outline-none" role="alertdialog" aria-modal="true" aria-labelledby="shipment-discard-title" tabindex="-1" @keydown.stop="handleDiscardDialogKeydown"><section class="w-[min(420px,calc(100vw-32px))] rounded-lg border border-slate-200 bg-white p-5 shadow-2xl"><h3 id="shipment-discard-title" class="text-sm font-bold text-slate-900">是否放弃修改</h3><p class="mt-2 text-xs leading-5 text-slate-500">当前发货记录还有未保存内容，离开后本次修改不会保留。</p><div class="mt-5 flex justify-end gap-2"><button type="button" data-discard-cancel autofocus class="h-9 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700" @click="discardConfirmOpen = false">继续编辑</button><button type="button" class="h-9 rounded-md bg-red-600 px-4 text-sm font-semibold text-white hover:bg-red-700" @click="discardChanges">确认放弃</button></div></section></div>
      <div v-if="voidConfirmOpen" ref="voidDialogRef" class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/60 p-4 outline-none" role="alertdialog" aria-modal="true" aria-labelledby="shipment-void-title" tabindex="-1" @keydown.stop="handleVoidDialogKeydown"><section class="w-[min(420px,calc(100vw-32px))] rounded-lg border border-slate-200 bg-white p-5 shadow-2xl"><h3 id="shipment-void-title" class="text-sm font-bold text-slate-900">确认作废发货记录？</h3><p class="mt-2 text-xs leading-5 text-slate-500">作废后记录仍保留在流水中，不再计入有效发货统计；绑定合同的相应数量会恢复为待发。</p><div class="mt-5 flex justify-end gap-2"><button type="button" data-void-cancel autofocus class="h-9 rounded-md border border-slate-200 px-4 text-sm font-semibold text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40" :disabled="voiding" @click="voidConfirmOpen = false">取消</button><button type="button" data-ai-action="shipment.record.void.confirm" class="h-9 rounded-md bg-red-600 px-4 text-sm font-semibold text-white hover:bg-red-700 disabled:opacity-60" :disabled="voiding" @click="confirmVoid">{{ voiding ? '作废中...' : '确认作废' }}</button></div></section></div>
    </Teleport>
  </div>
</template>
