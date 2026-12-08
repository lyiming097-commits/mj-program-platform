<script setup>
import { matchesRegion, regionDirectory, regionOptions, useRegionDirectory } from './region-directory.js';
useRegionDirectory();
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import {
  ArrowDownRight,
  ArrowUpRight,
  BarChart3,
  Building2,
  Calendar,
  Check,
  DollarSign,
  Plus,
  Pencil,
  Search,
  Star,
  Target,
  Trash2,
  User,
  X,
  XCircle,
  Zap,
} from '@lucide/vue';
import { customers, followUps, opportunities, customerContacts } from './mock-data.js';
import { keepKeyboardHighlightVisible, resetKeyboardMenuScroll } from './keyboard-scroll.js';
import { loadCrmEmployeeDirectory } from './crm-api.js';
import { loadLoginSession } from '@/session';
import { GLOBAL_FILTER_DISMISS_EVENT } from '@/router-lite';

const CrmCustomerManagement = defineAsyncComponent(() => import('./CrmOpportunityLocalCustomerManagement_phone.vue'));

const props = defineProps({
  subPage: String,
  customerId: String,
});

const stageOrder = ['线索池', '在跟线索', '确认商机', '方案渗透', '标前准备', '挂网投标', '中标待签', '待审合同', '已签合同', '失败/放弃'];
const opportunityCustomerPartnerStages = new Set(['在跟线索', '确认商机', '方案渗透', '标前准备', '挂网投标']);
const stageStyles = {
  '线索池': { bg: 'bg-[#f6f7f9]', dot: 'bg-[#94a3b8]', border: 'border-slate-200', text: 'text-slate-600' },
  '在跟线索': { bg: 'bg-[#f4f7fa]', dot: 'bg-[#60a5fa]', border: 'border-blue-100', text: 'text-blue-600' },
  '确认商机': { bg: 'bg-[#fcf8f3]', dot: 'bg-[#fbbf24]', border: 'border-amber-100', text: 'text-amber-600' },
  '方案渗透': { bg: 'bg-[#fcf6f0]', dot: 'bg-[#fb923c]', border: 'border-orange-100', text: 'text-orange-500' },
  '标前准备': { bg: 'bg-[#fdf9f3]', dot: 'bg-[#facc15]', border: 'border-yellow-100', text: 'text-yellow-600' },
  '挂网投标': { bg: 'bg-[#f7fbef]', dot: 'bg-[#84cc16]', border: 'border-lime-100', text: 'text-lime-700' },
  '中标待签': { bg: 'bg-[#f2fbf5]', dot: 'bg-[#34d399]', border: 'border-emerald-100', text: 'text-emerald-600' },
  '待审合同': { bg: 'bg-[#fff8ed]', dot: 'bg-[#f59e0b]', border: 'border-amber-100', text: 'text-amber-700' },
  '已签合同': { bg: 'bg-[#effaf6]', dot: 'bg-[#2dd4bf]', border: 'border-teal-100', text: 'text-teal-600' },
  '失败/放弃': { bg: 'bg-[#fdf4f4]', dot: 'bg-[#fb7185]', border: 'border-rose-100', text: 'text-rose-600' },
};
const stageDelta7d = {
  '线索池': 2.0,
  '在跟线索': 3.2,
  '确认商机': 5.0,
  '方案渗透': -2.1,
  '标前准备': 1.8,
  '中标待签': -4.5,
  '待审合同': 1.5,
  '已签合同': 6.3,
  '失败/放弃': -1.0,
};

const session = ref(loadLoginSession() || {});
const selectedOpp = ref(null);
const pendingStage = ref(null);
const stageReason = ref('');
const stageOverrides = reactive({});
const failStageOverrides = reactive({});
const projectType = ref('公司项目');
const orderTypeMap = reactive({});
const integratorsMap = reactive({});
const competitorsMap = reactive({});
const oppEdits = reactive({});
const extraOpps = ref([]);
const isEditing = ref(false);
const isNew = ref(false);
const draft = ref(null);
const editingIntegratorId = ref(null);
const editingCompetitorId = ref(null);
const fieldErrors = ref(new Set());
const statsOpen = ref(false);
const filterStarred = ref(false);
const starredOpps = reactive(new Set());
const selectedStatsStages = ref(new Set(['方案渗透', '标前准备', '挂网投标', '中标待签']));
const currentYear = String(new Date().getFullYear());
const yearFilter = ref(currentYear);
const provinceFilter = ref('');
const deptFilter = ref('');
const ownerFilter = ref('');
const orderTypeFilter = ref('');
const search = ref('');
const deltaDrawerStage = ref(null);
const scrollRef = ref(null);
const statsRef = ref(null);
const drawerStageRail = ref(null);
const viewProvinceSearchInput = ref(null);
const viewOwnerSearchInput = ref(null);
const oppCustomerSearchInput = ref(null);
const signingCustomerSearchInput = ref(null);
const stageColumnRefs = reactive({});
const viewFilterOpen = ref('');
const viewFilterSearch = reactive({ year: '', province: '', dept: '', owner: '', orderType: '' });
const viewFilterActiveIndex = reactive({ year: 0, province: 0, dept: 0, owner: 0, orderType: 0 });
const oppListPage = ref(1);
const oppListDragged = ref(false);
const oppListFilters = reactive({
  name: '',
  customer: '',
  stage: '',
  year: '',
  province: '',
  dept: '',
  owner: '',
  orderType: '',
});
const oppFilterOpen = ref('');
const oppFilterSearch = reactive({});
const oppFilterActiveIndex = reactive({});
const oppCustomerFocused = ref(false);
const oppCustomerSearch = ref('');
const oppCustomerActiveIndex = ref(0);
const signingCustomerFocused = ref(false);
const signingCustomerSearch = ref('');
const signingCustomerActiveIndex = ref(0);
const customerDetailTarget = ref(null);
const customerCreateRequest = ref(null);
const oppContactRows = ref([]);
const oppContactEditor = reactive({
  selectedId: '',
  editingId: null,
  form: { name: '', phone: '', wechat: '', position: '' },
  newContact: null,
  confirmDeleteId: null,
});
const integratorPicker = reactive({
  rowId: null,
  search: '',
  activeIndex: 0,
});
const crmEmployees = ref([]);
const crmDirectoryLoading = ref(false);

const defaultIntegrators = [
  { id: 'p1', name: '华东智联经销商', ability: '较强', accept: '是', vote: '是' },
  { id: 'p2', name: '中讯运营服务', ability: '一般', accept: '是', vote: '否' },
];
const defaultCompetitors = [
  { id: 'c1', vendor: '希沃 (Seewo)', detail: '已完成首轮交流，报价 ¥120 万' },
  { id: 'c2', vendor: '鸿合科技', detail: '初步接触，未报价' },
];

function normalizeCrmEmployee(item) {
  const userId = String(item.userId || item.id || '').trim();
  const name = item.rawName || item.name || userId;
  const departmentsForEmployee = (Array.isArray(item.departments) ? item.departments : [])
    .map(department => ({
      id: String(department.deptId ?? department.id ?? '').trim(),
      name: department.name || String(department.deptId ?? department.id ?? '').trim(),
    }))
    .filter(department => department.id || department.name);
  return {
    id: userId,
    userId,
    name,
    rawName: item.rawName || item.name || userId,
    group: departmentsForEmployee[0]?.name || '未分配部门',
    departments: departmentsForEmployee,
    avatarUrl: item.avatarUrl || '',
  };
}

async function loadCrmDirectory() {
  crmDirectoryLoading.value = true;
  try {
    const data = await loadCrmEmployeeDirectory();
    crmEmployees.value = (data.items || []).map(normalizeCrmEmployee).filter(employee => employee.userId && employee.name);
  } catch {
    crmEmployees.value = [];
  } finally {
    crmDirectoryLoading.value = false;
  }
}

onMounted(loadCrmDirectory);

function findEmployeeByName(name) {
  const normalizedName = String(name || '').trim();
  if (!normalizedName) return null;
  return crmEmployees.value.find(employee => employee.name === normalizedName || employee.rawName === normalizedName) || null;
}

function findCurrentEmployee() {
  const userId = String(session.value?.userId || '').trim();
  if (!userId) return null;
  return crmEmployees.value.find(employee => employee.userId === userId || employee.id === userId) || null;
}

function employeeDepartmentsByName(name) {
  const employee = findEmployeeByName(name);
  if (!employee) return [];
  return employee.departments?.length ? employee.departments : [{ id: employee.group, name: employee.group }];
}

function departmentNamesForOpportunity(opp) {
  if (!opp) return [];
  const departments = Array.isArray(opp.departments) ? opp.departments : [];
  const names = departments
    .map(department => String(department?.name || department?.dept || department || '').trim())
    .filter(Boolean);
  if (names.length) return [...new Set(names)];
  const owner = String(opp.owner || opp.rawName || '').trim();
  return [...new Set(employeeDepartmentsByName(owner).map(department => department.name).filter(Boolean))];
}

function departmentLabelForOpportunity(opp) {
  const names = departmentNamesForOpportunity(opp);
  return names.length ? names.join(' / ') : String(opp?.dept || opp?.department || '').trim();
}

function departmentLabelForOpportunityDraft() {
  if (draft.value) {
    const owner = String(draft.value.owner || '').trim();
    const names = employeeDepartmentsByName(owner).map(department => department.name).filter(Boolean);
    if (names.length) return [...new Set(names)].join(' / ');
    return String(draft.value.dept || '').trim();
  }
  return departmentLabelForOpportunity(getEffective(selectedOpp.value));
}

function primaryDepartmentNameForOwner(name) {
  return employeeDepartmentsByName(name)[0]?.name || '';
}

const cloneContact = ct => ({
  id: ct.id,
  name: ct.name || '',
  phone: ct.phone || '',
  wechat: ct.wechat || '',
  position: ct.position || '',
});

function cloneRows(rows) {
  return rows.map(row => ({ ...row }));
}

function getIntegrators(id) {
  if (!integratorsMap[id]) integratorsMap[id] = cloneRows(defaultIntegrators);
  return integratorsMap[id];
}

function getCompetitors(id) {
  if (!competitorsMap[id]) competitorsMap[id] = cloneRows(defaultCompetitors);
  return competitorsMap[id];
}

function getCustomer(opp) {
  return customers.find(c => c.id === opp?.customerId);
}

function getEffectiveCustomer(opp) {
  if (!opp) return null;
  const effective = getEffective(opp);
  return customers.find(c => (
    c.id === effective.customerId ||
    c.id === opp.customerId ||
    c.name === effective.customerName ||
    c.name === opp.customerName
  )) || null;
}

function getEffectiveSigningCustomer(opp) {
  if (!opp) return null;
  const effective = getEffective(opp);
  const signingCustomerId = effective.signingCustomerId || opp.signingCustomerId || '';
  const signingCustomerName = effective.signingCustomerName || opp.signingCustomerName || '';
  return customers.find(customer => (
    (signingCustomerId && customer.id === signingCustomerId)
    || (signingCustomerName && customer.name === signingCustomerName)
  )) || {
    id: signingCustomerId,
    name: signingCustomerName,
    province: effective.signingCustomerProvince || opp.signingCustomerProvince || '',
    city: effective.signingCustomerCity || opp.signingCustomerCity || '',
    address: effective.signingCustomerAddress || opp.signingCustomerAddress || '',
  };
}

function mergeCustomerRows(rows = []) {
  const map = new Map();
  [...customers, ...(Array.isArray(rows) ? rows : [])].forEach(customer => {
    const key = String(customer?.id || customer?.customerId || customer?.name || '').trim();
    if (!key) return;
    map.set(key, customer);
  });
  customers.splice(0, customers.length, ...map.values());
}

function openCustomerDetail(customer) {
  if (!customer?.id && !customer?.name) return;
  mergeCustomerRows([customer]);
  customerDetailTarget.value = {
    id: customer.id || '',
    name: customer.name || '',
    at: Date.now(),
  };
}

function openOpportunityCustomerDetail(opp = selectedOpp.value) {
  const customer = getEffectiveCustomer(opp);
  if (customer?.id || customer?.name) openCustomerDetail(customer);
}

function openOpportunitySigningCustomerDetail(opp = selectedOpp.value) {
  const customer = getEffectiveSigningCustomer(opp);
  if (customer?.id || customer?.name) openCustomerDetail(customer);
}

function opportunitySigningCustomerDisplayName(opp) {
  if (!opp) return '';
  const effective = getEffective(opp);
  const customer = getEffectiveSigningCustomer(opp);
  return String(
    effective.signingCustomerName
      || opp.signingCustomerName
      || customer?.name
      || effective.signingCustomerName
      || opp.signingCustomerName
      || '',
  ).trim();
}

function customerByDraft() {
  if (!draft.value) return null;
  return customers.find(c => c.id === draft.value.customerId || c.name === draft.value.customerName) || null;
}

function signingCustomerByDraft() {
  if (!draft.value) return null;
  return customers.find(customer => (
    (draft.value.signingCustomerId && customer.id === draft.value.signingCustomerId)
    || (draft.value.signingCustomerName && customer.name === draft.value.signingCustomerName)
  )) || {
    id: draft.value.signingCustomerId || '',
    name: draft.value.signingCustomerName || '',
    province: draft.value.signingCustomerProvince || '',
    city: draft.value.signingCustomerCity || '',
  };
}

function customerDisplayAddress(customer) {
  if (!customer) return '-';
  if (customer.province || customer.city) return `${customer.province || ''}${customer.province && customer.city ? '-' : ''}${customer.city || ''}`;
  return customer.address || '-';
}

function contactDisplay(contact) {
  if (!contact) return '';
  return `${contact.name || ''}${contact.position ? `（${contact.position}）` : ''}${contact.phone ? ` · ${contact.phone}` : ''}`;
}

function parseSelectedContact(text) {
  if (!text) return '';
  return String(text).split('（')[0].split(' · ')[0].trim();
}

const oppCustomerSuggestions = computed(() => {
  const term = oppCustomerSearch.value.trim().toLowerCase();
  return customers.filter(customer => {
    if (!term) return true;
    return [customer.name, customer.province, customer.city, customer.owner]
      .filter(Boolean)
      .some(value => String(value).toLowerCase().includes(term));
  }).slice(0, 40);
});
const oppCustomerCreateName = computed(() => String(oppCustomerSearch.value || draft.value?.customerName || '').trim());
const canCreateOppCustomer = computed(() => Boolean(isEditing.value && draft.value && oppCustomerFocused.value));

const signingCustomerSuggestions = computed(() => {
  const term = signingCustomerSearch.value.trim().toLowerCase();
  return customers.filter(customer => {
    if (!term) return true;
    return [customer.name, customer.province, customer.city, customer.owner]
      .filter(Boolean)
      .some(value => String(value).toLowerCase().includes(term));
  }).slice(0, 40);
});
const signingCustomerCreateName = computed(() => String(signingCustomerSearch.value || '').trim());
const canCreateSigningCustomer = computed(() => Boolean(isEditing.value && draft.value && signingCustomerFocused.value));

function closeSigningCustomerPicker() {
  signingCustomerFocused.value = false;
  signingCustomerSearch.value = '';
  signingCustomerActiveIndex.value = 0;
  signingCustomerSearchInput.value?.blur?.();
}

function closeOppCustomerPicker() {
  oppCustomerFocused.value = false;
  oppCustomerSearch.value = '';
  oppCustomerActiveIndex.value = 0;
  oppCustomerSearchInput.value?.blur?.();
}

function closeOpportunityCustomerPickers({ keep = '' } = {}) {
  if (keep !== 'customer') closeOppCustomerPicker();
  if (keep !== 'signingCustomer') closeSigningCustomerPicker();
  if (keep !== 'integrator') closeIntegratorPicker();
}

function requestCreateOppCustomer() {
  if (!canCreateOppCustomer.value) return;
  customerDetailTarget.value = null;
  customerCreateRequest.value = {
    name: oppCustomerCreateName.value,
    type: '终端用户',
    target: 'terminal',
    at: Date.now(),
  };
  closeOppCustomerPicker();
}

function requestCreateSigningCustomer() {
  if (!canCreateSigningCustomer.value) return;
  customerDetailTarget.value = null;
  customerCreateRequest.value = {
    name: signingCustomerCreateName.value,
    type: '终端用户',
    target: 'signing',
    at: Date.now(),
  };
  closeSigningCustomerPicker();
}

function handleOpportunityCustomerCreated(customer) {
  if (!customer?.id) return;
  const createTarget = customerCreateRequest.value?.target || 'terminal';
  mergeCustomerRows([customer]);
  if (createTarget === 'signing') selectSigningCustomer(customer);
  else selectOppCustomer(customer);
  customerCreateRequest.value = null;
  customerDetailTarget.value = null;
}

function resetOppContactDrafts() {
  oppContactEditor.editingId = null;
  oppContactEditor.confirmDeleteId = null;
  oppContactEditor.newContact = null;
  Object.assign(oppContactEditor.form, { name: '', phone: '', wechat: '', position: '' });
}

function loadOppContacts(customerId, selectedText = '') {
  const rows = (customerContacts.get(customerId) || []).map(cloneContact);
  oppContactRows.value = rows;
  const selectedName = parseSelectedContact(selectedText);
  const selected = rows.find(ct => ct.name === selectedName) || rows[0];
  oppContactEditor.selectedId = selected?.id || '';
  if (draft.value) draft.value.keyPerson = selected ? contactDisplay(selected) : '';
  resetOppContactDrafts();
}

function selectOppCustomer(customer) {
  if (!draft.value) return;
  draft.value = {
    ...draft.value,
    customerId: customer.id,
    customerName: customer.name,
    customerProvince: customer.province || '',
    customerCity: customer.city || '',
    customerAddress: customer.address || '',
  };
  closeOppCustomerPicker();
  loadOppContacts(customer.id, draft.value.keyPerson);
}

function openOppCustomerPicker() {
  closeOpportunityCustomerPickers({ keep: 'customer' });
  oppCustomerSearch.value = '';
  oppCustomerFocused.value = true;
  oppCustomerActiveIndex.value = 0;
  nextTick(() => oppCustomerSearchInput.value?.focus?.());
}

function onOppCustomerKeydown(event) {
  const options = oppCustomerSuggestions.value;
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    oppCustomerActiveIndex.value = Math.min(oppCustomerActiveIndex.value + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, oppCustomerActiveIndex.value);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    oppCustomerActiveIndex.value = Math.max(0, oppCustomerActiveIndex.value - 1);
    keepKeyboardHighlightVisible(event, oppCustomerActiveIndex.value);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (options[oppCustomerActiveIndex.value]) selectOppCustomer(options[oppCustomerActiveIndex.value]);
    else if (canCreateOppCustomer.value) requestCreateOppCustomer();
  } else if (event.key === 'Escape') {
    closeOppCustomerPicker();
  }
}

function openSigningCustomerPicker() {
  if (!isEditing.value || !draft.value) return;
  closeOpportunityCustomerPickers({ keep: 'signingCustomer' });
  signingCustomerSearch.value = '';
  signingCustomerFocused.value = true;
  signingCustomerActiveIndex.value = 0;
  nextTick(() => signingCustomerSearchInput.value?.focus?.());
}

function onSigningCustomerSearchInput(value) {
  signingCustomerSearch.value = value;
  signingCustomerActiveIndex.value = 0;
}

function selectSigningCustomer(customer) {
  if (!draft.value || !customer?.id) return;
  draft.value = {
    ...draft.value,
    signingCustomerId: customer.id,
    signingCustomerName: customer.name || '',
    signingCustomerProvince: customer.province || '',
    signingCustomerCity: customer.city || '',
  };
  closeSigningCustomerPicker();
}

function clearSigningCustomer() {
  if (!draft.value) return;
  draft.value = {
    ...draft.value,
    signingCustomerId: '',
    signingCustomerName: '',
    signingCustomerProvince: '',
    signingCustomerCity: '',
  };
  closeSigningCustomerPicker();
}

function onSigningCustomerKeydown(event) {
  const options = signingCustomerSuggestions.value;
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    signingCustomerActiveIndex.value = Math.min(signingCustomerActiveIndex.value + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, signingCustomerActiveIndex.value);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    signingCustomerActiveIndex.value = Math.max(0, signingCustomerActiveIndex.value - 1);
    keepKeyboardHighlightVisible(event, signingCustomerActiveIndex.value);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (options[signingCustomerActiveIndex.value]) selectSigningCustomer(options[signingCustomerActiveIndex.value]);
    else if (canCreateSigningCustomer.value) requestCreateSigningCustomer();
  } else if (event.key === 'Escape') {
    closeSigningCustomerPicker();
  }
}

function selectOppContact(id) {
  const contact = oppContactRows.value.find(ct => ct.id === id);
  oppContactEditor.selectedId = id;
  if (draft.value) draft.value.keyPerson = contact ? contactDisplay(contact) : '';
}

function writeOppContacts(rows) {
  if (!draft.value?.customerId) return;
  const cloned = rows.map(cloneContact);
  customerContacts.set(draft.value.customerId, cloned);
  oppContactRows.value = cloned;
}

function startOppContactEdit(ct) {
  oppContactEditor.editingId = ct.id;
  oppContactEditor.confirmDeleteId = null;
  oppContactEditor.newContact = null;
  Object.assign(oppContactEditor.form, cloneContact(ct));
}

function cancelOppContactEdit() {
  oppContactEditor.editingId = null;
  oppContactEditor.confirmDeleteId = null;
}

function saveOppContactEdit() {
  if (!oppContactEditor.editingId) return;
  const rows = oppContactRows.value.map(ct => (
    ct.id === oppContactEditor.editingId ? cloneContact({ ...ct, ...oppContactEditor.form, id: ct.id }) : ct
  ));
  writeOppContacts(rows);
  const selected = rows.find(ct => ct.id === oppContactEditor.selectedId);
  if (draft.value && selected) draft.value.keyPerson = contactDisplay(selected);
  resetOppContactDrafts();
}

function startNewOppContact() {
  if (!draft.value?.customerId || oppContactEditor.editingId || oppContactEditor.newContact) return;
  oppContactEditor.newContact = { name: '', phone: '', wechat: '', position: '' };
}

function saveNewOppContact() {
  if (!draft.value?.customerId || !oppContactEditor.newContact?.name?.trim()) return;
  const contact = cloneContact({
    ...oppContactEditor.newContact,
    id: `opp-ct-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    name: oppContactEditor.newContact.name.trim(),
    phone: oppContactEditor.newContact.phone?.trim() || '',
    wechat: oppContactEditor.newContact.wechat?.trim() || '',
    position: oppContactEditor.newContact.position?.trim() || '',
  });
  writeOppContacts([...oppContactRows.value, contact]);
  oppContactEditor.selectedId = contact.id;
  if (draft.value) draft.value.keyPerson = contactDisplay(contact);
  oppContactEditor.newContact = null;
}

function deleteOppContact(id) {
  const rows = oppContactRows.value.filter(ct => ct.id !== id);
  writeOppContacts(rows);
  if (oppContactEditor.selectedId === id) {
    const next = rows[0];
    oppContactEditor.selectedId = next?.id || '';
    if (draft.value) draft.value.keyPerson = next ? contactDisplay(next) : '';
  }
  resetOppContactDrafts();
}

function isDealerCustomer(customer) {
  return String(customer?.type || '').trim() === '经销商';
}

function dealerMatchesSearch(customer, term) {
  if (!term) return false;
  return [customer.name, customer.categoryLevel1, customer.province, customer.city, customer.owner]
    .filter(Boolean)
    .some(value => String(value).toLowerCase().includes(term));
}

const integratorCustomerOptions = computed(() => {
  const term = integratorPicker.search.trim().toLowerCase();
  return customers
    .filter(isDealerCustomer)
    .map((customer, index) => ({ customer, index, matched: dealerMatchesSearch(customer, term) }))
    .sort((left, right) => Number(right.matched) - Number(left.matched) || left.index - right.index)
    .map(item => item.customer);
});

function openIntegratorPicker(row) {
  integratorPicker.rowId = row.id;
  integratorPicker.search = '';
  integratorPicker.activeIndex = 0;
}

function closeIntegratorPicker() {
  integratorPicker.rowId = null;
  integratorPicker.search = '';
  integratorPicker.activeIndex = 0;
}

function selectIntegratorCustomer(oppId, rowId, customer) {
  updateIntegrator(oppId, rowId, 'name', customer.name);
  closeIntegratorPicker();
}

function onIntegratorSearchKeydown(event, oppId, rowId) {
  const options = integratorCustomerOptions.value;
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    integratorPicker.activeIndex = Math.min(integratorPicker.activeIndex + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, integratorPicker.activeIndex);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    integratorPicker.activeIndex = Math.max(0, integratorPicker.activeIndex - 1);
    keepKeyboardHighlightVisible(event, integratorPicker.activeIndex);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (options[integratorPicker.activeIndex]) selectIntegratorCustomer(oppId, rowId, options[integratorPicker.activeIndex]);
  } else if (event.key === 'Escape') {
    closeIntegratorPicker();
  }
}

function buildDraft(opp) {
  const owner = opp.owner || '';
  return {
    name: opp.name,
    probability: opp.probability,
    ourAmount: Math.round(opp.amount * 0.6),
    totalAmount: opp.amount,
    projectTime: opp.expectedCloseDate?.slice(0, 7) || '2026-01',
    owner,
    dept: opp.dept || primaryDepartmentNameForOwner(owner),
    customerId: opp.customerId || '',
    customerName: opp.customerName || '',
    customerProvince: opp.customerProvince || '',
    customerCity: opp.customerCity || '',
    customerAddress: opp.customerAddress || '',
    signingCustomerId: opp.signingCustomerId || '',
    signingCustomerName: opp.signingCustomerName || '',
    signingCustomerProvince: opp.signingCustomerProvince || '',
    signingCustomerCity: opp.signingCustomerCity || '',
    stageDesc: `已与客户多次沟通，方案进入评估阶段，预计本月内确认下一步推进计划。`,
    overview: `${opp.competitor ? `主要竞争对手：${opp.competitor}。` : ''}${opp.source ? `来源：${opp.source}。` : ''}成功率约 ${opp.probability}%，当前阶段「${opp.stage}」。`,
    purchaseNeed: '智能化设备及系统集成方案，包含主机、配件、安装与运维服务。',
    classroomCount: '12 间',
    canParticipate: '主机设备、核心配件、定制化开发与集成服务。',
    cannotParticipate: '第三方专用模块（不在我方资质范围内）；后端云服务（客户已指定供应商）。',
    keyPerson: '张总（采购负责人） · 138****8888',
    orderType: orderTypeMap[opp.id] || '产品销售',
  };
}

function getEffective(opp) {
  if (!opp) return {};
  return oppEdits[opp.id] || buildDraft(opp);
}

function effStage(opp) {
  return stageOverrides[opp.id] || opp.stage;
}

const canChangeOpportunityStage = computed(() => Boolean(selectedOpp.value) && isEditing.value);

function drawerStageValue() {
  return (isEditing.value && draft.value ? draft.value.stage : '') || effStage(selectedOpp.value);
}

function shouldShowCustomerPartnerFields(stage = drawerStageValue()) {
  return opportunityCustomerPartnerStages.has(String(stage || '').trim());
}

function stageLabelLines(stage) {
  const text = String(stage || '');
  if (!text) return [];
  if (text.includes('/')) return text.split('/').filter(Boolean);
  return text.match(/.{1,2}/g) || [text];
}

function toggleStar(event, oppId) {
  event?.stopPropagation?.();
  if (starredOpps.has(oppId)) starredOpps.delete(oppId);
  else starredOpps.add(oppId);
}

function updateDraft(key, value) {
  if (!draft.value) return;
  draft.value = { ...draft.value, [key]: value };
  if (fieldErrors.value.has(key)) {
    const next = new Set(fieldErrors.value);
    next.delete(key);
    fieldErrors.value = next;
  }
}

function startEdit() {
  if (!selectedOpp.value) return;
  draft.value = { ...getEffective(selectedOpp.value) };
  loadOppContacts(draft.value.customerId, draft.value.keyPerson);
  isEditing.value = true;
}

function cancelEdit() {
  if (isNew.value) selectedOpp.value = null;
  isEditing.value = false;
  isNew.value = false;
  draft.value = null;
  editingIntegratorId.value = null;
  editingCompetitorId.value = null;
  closeIntegratorPicker();
  closeOppCustomerPicker();
  closeSigningCustomerPicker();
  oppContactRows.value = [];
  resetOppContactDrafts();
  fieldErrors.value = new Set();
}

function saveEdit() {
  if (selectedOpp.value && draft.value) {
    oppEdits[selectedOpp.value.id] = { ...draft.value };
    orderTypeMap[selectedOpp.value.id] = draft.value.orderType;
    if (isNew.value) {
      extraOpps.value = [
        ...extraOpps.value,
        {
          ...selectedOpp.value,
          name: draft.value.name,
          owner: draft.value.owner,
          amount: draft.value.totalAmount,
          probability: draft.value.probability,
          expectedCloseDate: `${draft.value.projectTime}-01`,
          customerId: draft.value.customerId || selectedOpp.value.customerId,
          customerName: draft.value.customerName || selectedOpp.value.customerName || customers.find(c => c.id === selectedOpp.value.customerId)?.name || '',
          customerProvince: draft.value.customerProvince || selectedOpp.value.customerProvince || '',
          customerCity: draft.value.customerCity || selectedOpp.value.customerCity || '',
          customerAddress: draft.value.customerAddress || selectedOpp.value.customerAddress || '',
          signingCustomerId: draft.value.signingCustomerId || '',
          signingCustomerName: draft.value.signingCustomerName || '',
          signingCustomerProvince: draft.value.signingCustomerProvince || '',
          signingCustomerCity: draft.value.signingCustomerCity || '',
        },
      ];
    }
  }
  isEditing.value = false;
  isNew.value = false;
  draft.value = null;
  editingIntegratorId.value = null;
  editingCompetitorId.value = null;
  closeIntegratorPicker();
  closeOppCustomerPicker();
  closeSigningCustomerPicker();
  oppContactRows.value = [];
  resetOppContactDrafts();
  fieldErrors.value = new Set();
}

function validateAndSave() {
  if (!draft.value) {
    saveEdit();
    return;
  }
  const missing = new Set();
  if (!draft.value.name?.trim()) missing.add('name');
  if (draft.value.probability === undefined || draft.value.probability === null || Number.isNaN(draft.value.probability)) missing.add('probability');
  if (!draft.value.ourAmount || draft.value.ourAmount <= 0) missing.add('ourAmount');
  if (!draft.value.totalAmount || draft.value.totalAmount <= 0) missing.add('totalAmount');
  if (!draft.value.projectTime?.trim()) missing.add('projectTime');
  const ownerEmployee = findEmployeeByName(draft.value.owner);
  if (!draft.value.owner?.trim() || (crmEmployees.value.length && !ownerEmployee)) missing.add('owner');
  if (!draft.value.customerId || !draft.value.customerName?.trim()) missing.add('customerName');
  if (!draft.value.orderType) missing.add('orderType');
  if (!draft.value.purchaseNeed?.trim()) missing.add('purchaseNeed');
  if (!draft.value.classroomCount?.toString().trim()) missing.add('classroomCount');
  if (!draft.value.canParticipate?.trim()) missing.add('canParticipate');
  if (!draft.value.cannotParticipate?.trim()) missing.add('cannotParticipate');
  if (missing.size) {
    fieldErrors.value = missing;
    setTimeout(() => document.querySelector(`[data-field="${[...missing][0]}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 0);
    return;
  }
  saveEdit();
}

function startCreate() {
  const id = `new-${Date.now()}`;
  const baseCustomer = props.customerId ? customers.find(c => c.id === props.customerId) : null;
  const currentEmployee = findCurrentEmployee();
  const defaultOwner = currentEmployee?.name || '';
  const defaultDept = currentEmployee?.departments?.[0]?.name || currentEmployee?.group || '';
  selectedOpp.value = {
    id,
    name: '',
    customerId: props.customerId || '',
    customerName: baseCustomer?.name || '',
    customerProvince: baseCustomer?.province || '',
    customerCity: baseCustomer?.city || '',
    customerAddress: baseCustomer?.address || '',
    signingCustomerId: '',
    signingCustomerName: '',
    signingCustomerProvince: '',
    signingCustomerCity: '',
    stage: '在跟线索',
    owner: defaultOwner,
    dept: defaultDept,
    amount: 0,
    probability: 0,
    expectedCloseDate: '2026-01-01',
    source: '',
    competitor: '',
    remark: '',
    lastFollowTime: '',
    createdAt: new Date().toISOString(),
  };
  draft.value = {
    name: '',
    probability: 0,
    ourAmount: 0,
    totalAmount: 0,
    projectTime: '2026-01',
    owner: defaultOwner,
    dept: defaultDept,
    customerId: baseCustomer?.id || '',
    customerName: baseCustomer?.name || '',
    customerProvince: baseCustomer?.province || '',
    customerCity: baseCustomer?.city || '',
    customerAddress: baseCustomer?.address || '',
    signingCustomerId: '',
    signingCustomerName: '',
    signingCustomerProvince: '',
    signingCustomerCity: '',
    stageDesc: '',
    overview: '',
    purchaseNeed: '',
    classroomCount: '',
    canParticipate: '',
    cannotParticipate: '',
    keyPerson: '',
    orderType: '产品销售',
  };
  loadOppContacts(draft.value.customerId, draft.value.keyPerson);
  isEditing.value = true;
  isNew.value = true;
}

function deriveOpp(opp) {
  const edit = oppEdits[opp.id];
  const customer = customers.find(c => c.id === (edit?.customerId || opp.customerId));
  const num = parseInt(String(opp.id).replace(/\D/g, '') || '0', 10);
  const owner = oppEdits[opp.id]?.owner || opp.owner || '';
  return {
    year: (oppEdits[opp.id]?.projectTime || opp.expectedCloseDate || '').slice(0, 4),
    province: customer?.province || '',
    dept: departmentLabelForOpportunity(oppEdits[opp.id] || opp),
    owner,
    orderType: oppEdits[opp.id]?.orderType || orderTypeMap[opp.id] || (num % 2 === 0 ? '项目销售' : '产品销售'),
  };
}

const allOpportunities = computed(() => [...opportunities, ...extraOpps.value].filter(opp => !props.customerId || opp.customerId === props.customerId));
const selectedDealer = computed(() => {
  if (projectType.value !== '经销商项目' || !selectedOpp.value) return null;
  const dealers = customers.filter(customer => customer.categoryLevel1 === '经销商');
  if (!dealers.length) return null;
  const idx = parseInt(String(selectedOpp.value.id).replace(/\D/g, '') || '0', 10);
  return dealers[idx % dealers.length];
});

function matches(opp, skip) {
  const d = deriveOpp(opp);
  if (skip !== 'year' && yearFilter.value && d.year !== yearFilter.value) return false;
  if (skip !== 'province' && provinceFilter.value && d.province !== provinceFilter.value) return false;
  if (skip !== 'dept' && deptFilter.value && d.dept !== deptFilter.value) return false;
  if (skip !== 'owner' && ownerFilter.value && d.owner !== ownerFilter.value) return false;
  if (skip !== 'orderType' && orderTypeFilter.value && d.orderType !== orderTypeFilter.value) return false;
  return true;
}

function uniq(values) {
  return Array.from(new Set(values.filter(Boolean)));
}

const existingOpportunityOwnerNames = computed(() => uniq(allOpportunities.value.map(opp => deriveOpp(opp).owner)));
const fallbackOwnerRecords = computed(() => existingOpportunityOwnerNames.value.map(name => ({
  id: name,
  userId: name,
  name,
  rawName: name,
  group: primaryDepartmentNameForOwner(name),
  departments: [],
})));
const editableOwnerRecords = computed(() => (crmEmployees.value.length ? crmEmployees.value : fallbackOwnerRecords.value));
const ownerEditOptions = computed(() => editableOwnerRecords.value.map(employee => ({ value: employee.name, label: employee.name })));
const years = computed(() => uniq(allOpportunities.value.filter(o => matches(o, 'year')).map(o => deriveOpp(o).year)).sort().reverse());
const provinceOptions = computed(() => regionDirectory.items.map(row => row.name));
const deptOptions = computed(() => uniq(allOpportunities.value.filter(o => matches(o, 'dept')).map(o => deriveOpp(o).dept)));
const ownerOptions = computed(() => {
  const existingOwners = uniq(allOpportunities.value.filter(o => matches(o, 'owner')).map(o => deriveOpp(o).owner));
  if (!crmEmployees.value.length) return existingOwners;
  const existingSet = new Set(existingOwners);
  return crmEmployees.value.map(employee => employee.name).filter(name => !existingSet.size || existingSet.has(name));
});
const orderTypeOptions = computed(() => uniq(allOpportunities.value.filter(o => matches(o, 'orderType')).map(o => deriveOpp(o).orderType)));
const yearFilterOptions = computed(() => years.value.map(value => ({ value, label: value })));
const provinceFilterOptions = computed(() => provinceOptions.value.map(value => ({ value, label: value })));
const deptFilterOptions = computed(() => deptOptions.value.map(value => ({ value, label: value })));
const ownerFilterOptions = computed(() => ownerOptions.value.map(value => ({ value, label: value })));
const orderTypeFilterOptions = computed(() => orderTypeOptions.value.map(value => ({ value, label: value })));
const filteredViewYearOptions = computed(() => {
  const term = viewFilterSearch.year.trim().toLowerCase();
  if (!term) return yearFilterOptions.value;
  return yearFilterOptions.value.filter(option => option.label.toLowerCase().includes(term));
});
const filteredViewProvinceOptions = computed(() => {
  const term = viewFilterSearch.province.trim().toLowerCase();
  if (!term) return provinceFilterOptions.value;
  return provinceFilterOptions.value.filter(option => matchesRegion(term, option.value));
});
const filteredViewDeptOptions = computed(() => {
  const term = viewFilterSearch.dept.trim().toLowerCase();
  if (!term) return deptFilterOptions.value;
  return deptFilterOptions.value.filter(option => option.label.toLowerCase().includes(term));
});
const filteredViewOwnerOptions = computed(() => {
  const term = viewFilterSearch.owner.trim().toLowerCase();
  if (!term) return ownerFilterOptions.value;
  return ownerFilterOptions.value.filter(option => option.label.toLowerCase().includes(term));
});
const filteredViewOrderTypeOptions = computed(() => {
  const term = viewFilterSearch.orderType.trim().toLowerCase();
  if (!term) return orderTypeFilterOptions.value;
  return orderTypeFilterOptions.value.filter(option => option.label.toLowerCase().includes(term));
});

const filtered = computed(() => allOpportunities.value.filter(opp => {
  if (filterStarred.value && !starredOpps.has(opp.id)) return false;
  const effective = getEffective(opp);
  if (search.value && !effective.name.includes(search.value) && !(effective.customerName || opp.customerName).includes(search.value)) return false;
  const d = deriveOpp(opp);
  if (yearFilter.value && d.year !== yearFilter.value) return false;
  if (provinceFilter.value && d.province !== provinceFilter.value) return false;
  if (deptFilter.value && d.dept !== deptFilter.value) return false;
  if (ownerFilter.value && d.owner !== ownerFilter.value) return false;
  if (orderTypeFilter.value && d.orderType !== orderTypeFilter.value) return false;
  return true;
}));

const oppListBase = computed(() => allOpportunities.value.map(opp => {
  const effective = getEffective(opp);
  const derived = deriveOpp(opp);
  const customer = getCustomer(opp);
  return {
    opp,
    effective,
    derived,
    customer,
    stage: effStage(opp),
  };
}));

const oppListOptions = computed(() => ({
  name: uniq(oppListBase.value.map(row => row.effective.name)).map(value => ({ value, label: value })),
  customer: uniq(oppListBase.value.map(row => row.effective.customerName || row.opp.customerName)).map(value => ({ value, label: value })),
  stage: stageOrder.map(value => ({ value, label: value })),
  year: uniq(oppListBase.value.map(row => row.derived.year)).sort().reverse().map(value => ({ value, label: value })),
  province: regionOptions(),
  dept: uniq(oppListBase.value.map(row => row.derived.dept)).map(value => ({ value, label: value })),
  owner: uniq(oppListBase.value.map(row => row.derived.owner)).map(value => ({ value, label: value })),
  orderType: uniq(oppListBase.value.map(row => row.derived.orderType)).map(value => ({ value, label: value })),
}));

const oppListFiltered = computed(() => oppListBase.value.filter(row => {
  if (oppListFilters.name && row.effective.name !== oppListFilters.name) return false;
  if (oppListFilters.customer && (row.effective.customerName || row.opp.customerName) !== oppListFilters.customer) return false;
  if (oppListFilters.stage && row.stage !== oppListFilters.stage) return false;
  if (oppListFilters.year && row.derived.year !== oppListFilters.year) return false;
  if (oppListFilters.province && row.derived.province !== oppListFilters.province) return false;
  if (oppListFilters.dept && row.derived.dept !== oppListFilters.dept) return false;
  if (oppListFilters.owner && row.derived.owner !== oppListFilters.owner) return false;
  if (oppListFilters.orderType && row.derived.orderType !== oppListFilters.orderType) return false;
  return true;
}));

const oppListTotalPages = computed(() => Math.max(1, Math.ceil(oppListFiltered.value.length / 20)));
const oppListSafePage = computed(() => Math.min(oppListPage.value, oppListTotalPages.value));
const oppListPaged = computed(() => oppListFiltered.value.slice((oppListSafePage.value - 1) * 20, oppListSafePage.value * 20));
const oppListActiveFilterCount = computed(() => Object.values(oppListFilters).filter(Boolean).length);
const oppListAmountSummary = computed(() => ({
  total: oppListFiltered.value.reduce((sum, row) => sum + (row.effective.totalAmount || 0), 0),
  our: oppListFiltered.value.reduce((sum, row) => sum + (row.effective.ourAmount || 0), 0),
  weighted: oppListFiltered.value.reduce((sum, row) => sum + (row.effective.ourAmount || 0) * ((row.effective.probability || 0) / 100), 0),
}));

const grouped = computed(() => stageOrder.map(stage => ({
  stage,
  style: stageStyles[stage],
  items: filtered.value.filter(opp => effStage(opp) === stage),
})));

const statsData = computed(() => stageOrder.filter(stage => stage !== '失败/放弃').map(stage => {
  const items = filtered.value.filter(opp => effStage(opp) === stage);
  const ourAmount = items.reduce((sum, opp) => sum + getEffective(opp).ourAmount, 0);
  const weighted = items.reduce((sum, opp) => sum + getEffective(opp).ourAmount * (getEffective(opp).probability / 100), 0);
  return { stage, ourAmount, weighted };
}));

const selectedStats = computed(() => statsData.value.filter(item => selectedStatsStages.value.has(item.stage)));
const totalOurAmount = computed(() => selectedStats.value.reduce((sum, item) => sum + item.ourAmount, 0));
const totalWeighted = computed(() => selectedStats.value.reduce((sum, item) => sum + item.weighted, 0));
const activeFilterCount = computed(() => [
  yearFilter.value && yearFilter.value !== currentYear,
  provinceFilter.value,
  deptFilter.value,
  ownerFilter.value,
  orderTypeFilter.value,
].filter(Boolean).length);

watch(oppListFilters, () => {
  oppListPage.value = 1;
});

watch(() => draft.value?.owner, owner => {
  if (!draft.value) return;
  if (!crmEmployees.value.length) return;
  const departments = employeeDepartmentsByName(owner);
  if (departments.length && !departments.some(department => department.name === draft.value.dept)) {
    updateDraft('dept', departments[0].name);
  }
  if (!departments.length) {
    updateDraft('dept', '');
  }
});

watch(crmEmployees, () => {
  if (!isNew.value || !draft.value || draft.value.owner) return;
  const currentEmployee = findCurrentEmployee();
  if (!currentEmployee) return;
  updateDraft('owner', currentEmployee.name);
  updateDraft('dept', currentEmployee.departments?.[0]?.name || currentEmployee.group || '');
});

function toggleStatsStage(stage) {
  const next = new Set(selectedStatsStages.value);
  if (next.has(stage)) next.delete(stage);
  else next.add(stage);
  selectedStatsStages.value = next;
}

function clearFilters() {
  yearFilter.value = currentYear;
  provinceFilter.value = '';
  deptFilter.value = '';
  ownerFilter.value = '';
  orderTypeFilter.value = '';
  viewFilterOpen.value = '';
  Object.keys(viewFilterSearch).forEach(key => {
    viewFilterSearch[key] = '';
    viewFilterActiveIndex[key] = 0;
  });
}

function filterLabel(value, options, placeholder = '') {
  if (!value) return placeholder;
  return options.find(option => option.value === value)?.label || value;
}

function viewFilterButtonClass(key, value) {
  return { 'is-active': Boolean(value), 'is-open': viewFilterOpen.value === key };
}

function clearViewFilter(key) {
  if (key === 'year') yearFilter.value = '';
  if (key === 'province') provinceFilter.value = '';
  if (key === 'dept') deptFilter.value = '';
  if (key === 'owner') ownerFilter.value = '';
  if (key === 'orderType') orderTypeFilter.value = '';
  if (key in viewFilterSearch) viewFilterSearch[key] = '';
  if (key in viewFilterActiveIndex) viewFilterActiveIndex[key] = 0;
  viewFilterOpen.value = '';
}

function setViewFilter(key, value) {
  if (key === 'year') yearFilter.value = value;
  if (key === 'province') provinceFilter.value = value;
  if (key === 'dept') deptFilter.value = value;
  if (key === 'owner') ownerFilter.value = value;
  if (key === 'orderType') orderTypeFilter.value = value;
  if (key in viewFilterSearch) viewFilterSearch[key] = '';
  if (key in viewFilterActiveIndex) viewFilterActiveIndex[key] = 0;
  viewFilterOpen.value = '';
}

function toggleViewFilter(key) {
  const nextOpen = viewFilterOpen.value === key ? '' : key;
  viewFilterOpen.value = nextOpen;
  if (nextOpen !== key || !(key in viewFilterActiveIndex)) return;
  viewFilterSearch[key] = '';
  viewFilterActiveIndex[key] = 0;
  nextTick(() => {
    const inputMap = {
      province: viewProvinceSearchInput.value,
      owner: viewOwnerSearchInput.value,
    };
    const input = inputMap[key] || document.querySelector(`[data-view-filter-key="${key}"] .crm-filter-search`);
    input?.focus?.();
    input?.select?.();
  });
}

function viewSearchOptions(key) {
  if (key === 'year') return filteredViewYearOptions.value;
  if (key === 'province') return filteredViewProvinceOptions.value;
  if (key === 'dept') return filteredViewDeptOptions.value;
  if (key === 'owner') return filteredViewOwnerOptions.value;
  if (key === 'orderType') return filteredViewOrderTypeOptions.value;
  return [];
}

function clampViewFilterActiveIndex(key) {
  const options = viewSearchOptions(key);
  viewFilterActiveIndex[key] = options.length
    ? Math.min(Math.max(viewFilterActiveIndex[key] || 0, 0), options.length - 1)
    : 0;
}

function onViewFilterSearchKeydown(event, key) {
  const options = viewSearchOptions(key);
  clampViewFilterActiveIndex(key);
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    viewFilterActiveIndex[key] = Math.min((viewFilterActiveIndex[key] || 0) + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, viewFilterActiveIndex[key]);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    viewFilterActiveIndex[key] = Math.max((viewFilterActiveIndex[key] || 0) - 1, 0);
    keepKeyboardHighlightVisible(event, viewFilterActiveIndex[key]);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    const option = options[viewFilterActiveIndex[key] || 0];
    if (option) setViewFilter(key, option.value);
  } else if (event.key === 'Escape') {
    viewFilterOpen.value = '';
  }
}

function resetOppListFilters() {
  Object.keys(oppListFilters).forEach(key => {
    oppListFilters[key] = '';
  });
  Object.keys(oppFilterSearch).forEach(key => {
    oppFilterSearch[key] = '';
  });
  oppFilterOpen.value = '';
  oppListPage.value = 1;
}

function toggleOppFilter(key) {
  const nextOpen = oppFilterOpen.value === key ? '' : key;
  oppFilterOpen.value = nextOpen;
  oppFilterActiveIndex[key] = 0;
  if (!oppFilterSearch[key]) oppFilterSearch[key] = '';
  if (nextOpen === key) {
    oppFilterSearch[key] = '';
    nextTick(() => {
      const input = document.querySelector(`[data-opp-filter-key="${key}"] .crm-filter-search`);
      input?.focus?.();
      input?.select?.();
    });
  }
}

function clearOppFilter(key) {
  oppListFilters[key] = '';
  oppFilterSearch[key] = '';
  oppFilterActiveIndex[key] = 0;
  oppFilterOpen.value = '';
}

function filteredOppFilterOptions(key) {
  const term = String(oppFilterSearch[key] || '').trim().toLowerCase();
  const options = oppListOptions.value[key] || [];
  if (!term) return options;
  if (key === 'province') return options.filter(option => matchesRegion(term, option.value));
  return options.filter(option => String(option.label).toLowerCase().includes(term));
}

function selectOppFilter(key, option) {
  if (!option) return;
  oppListFilters[key] = option.value;
  oppFilterOpen.value = '';
  oppFilterSearch[key] = '';
  oppFilterActiveIndex[key] = 0;
}

function oppFilterDisplay(key, placeholder = '') {
  const value = oppListFilters[key];
  if (!value) return placeholder;
  return oppListOptions.value[key]?.find(option => option.value === value)?.label || value;
}

function onOppFilterKeydown(event, key) {
  const options = filteredOppFilterOptions(key);
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    oppFilterActiveIndex[key] = Math.min((oppFilterActiveIndex[key] || 0) + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, oppFilterActiveIndex[key]);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    oppFilterActiveIndex[key] = Math.max((oppFilterActiveIndex[key] || 0) - 1, 0);
    keepKeyboardHighlightVisible(event, oppFilterActiveIndex[key]);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    selectOppFilter(key, options[oppFilterActiveIndex[key] || 0]);
  } else if (event.key === 'Escape') {
    oppFilterOpen.value = '';
  }
}

function oppFilterButtonClass(key) {
  return { 'is-active': Boolean(oppListFilters[key]), 'is-open': oppFilterOpen.value === key };
}

function openOppListRow(event, row) {
  const container = event.currentTarget.closest('.crm-opp-list-scroll');
  if (container?.dataset.dragged === 'true' || oppListDragged.value) {
    if (container) container.dataset.dragged = 'false';
    oppListDragged.value = false;
    return;
  }
  selectedOpp.value = row.opp;
  isEditing.value = false;
  draft.value = null;
  isNew.value = false;
}

function oppListDragStart(event) {
  if (event.target?.closest?.('button,input,textarea,select,.crm-filter-menu')) return;
  tableDragStart(event);
  oppListDragged.value = false;
}

function oppListDragMove(event) {
  tableDragMove(event);
  if (event.currentTarget.dataset.dragged === 'true') oppListDragged.value = true;
}

function oppListDragEnd(event) {
  tableDragEnd(event);
  if (event.currentTarget.dataset.dragged === 'true') {
    window.setTimeout(() => {
      event.currentTarget.dataset.dragged = 'false';
      oppListDragged.value = false;
    }, 80);
  }
}

function formatInteger(num) {
  return Math.round(num || 0).toLocaleString();
}

function rowNumbers(total, page) {
  if (total <= 7) return Array.from({ length: total }, (_, index) => index + 1);
  if (page <= 4) return [1, 2, 3, 4, 5, '...', total];
  if (page >= total - 3) return [1, '...', total - 4, total - 3, total - 2, total - 1, total];
  return [1, '...', page - 1, page, page + 1, '...', total];
}

function isRecent(opp) {
  const source = opp.lastFollowTime || opp.createdAt || opp.expectedCloseDate;
  const time = new Date(String(source).replace(' ', 'T')).getTime();
  return Number.isFinite(time) && Date.now() - time <= 14 * 24 * 60 * 60 * 1000;
}

function changeStage(stage) {
  if (!canChangeOpportunityStage.value || !draft.value) return;
  if (stage === '失败/放弃') {
    pendingStage.value = stage;
    stageReason.value = '';
    return;
  }
  confirmStageChange(stage);
}

function confirmStageChange(stage = pendingStage.value) {
  if (!selectedOpp.value || !draft.value || !stage || (stage === '失败/放弃' && !stageReason.value.trim())) return;
  const currentStage = drawerStageValue();
  if (stage === '失败/放弃') {
    failStageOverrides[selectedOpp.value.id] = currentStage;
  }
  const nextStage = stage;
  draft.value = { ...draft.value, stage };
  pendingStage.value = null;
  stageReason.value = '';
  scrollDrawerStageIntoView(nextStage);
}

function closeStageModal() {
  pendingStage.value = null;
  stageReason.value = '';
}

function updateIntegrator(oppId, rowId, key, value) {
  integratorsMap[oppId] = getIntegrators(oppId).map(row => row.id === rowId ? { ...row, [key]: value } : row);
}

function addIntegrator(oppId) {
  const id = `p${Date.now()}`;
  integratorsMap[oppId] = [...getIntegrators(oppId), { id, name: '', ability: '较强', accept: '是', vote: '是' }];
  editingIntegratorId.value = id;
}

function deleteIntegrator(oppId, rowId) {
  integratorsMap[oppId] = getIntegrators(oppId).filter(row => row.id !== rowId);
  editingIntegratorId.value = null;
  closeIntegratorPicker();
}

function updateCompetitor(oppId, rowId, key, value) {
  competitorsMap[oppId] = getCompetitors(oppId).map(row => row.id === rowId ? { ...row, [key]: value } : row);
}

function addCompetitor(oppId) {
  const id = `c${Date.now()}`;
  competitorsMap[oppId] = [...getCompetitors(oppId), { id, vendor: '', detail: '' }];
  editingCompetitorId.value = id;
}

function deleteCompetitor(oppId, rowId) {
  competitorsMap[oppId] = getCompetitors(oppId).filter(row => row.id !== rowId);
  editingCompetitorId.value = null;
}

function tableDragStart(event) {
  const el = event.currentTarget;
  el.dataset.isDown = 'true';
  el.dataset.dragged = 'false';
  el.dataset.startX = String(event.pageX);
  el.dataset.scrollLeft = String(el.scrollLeft);
}

function tableDragMove(event) {
  const el = event.currentTarget;
  if (el.dataset.isDown !== 'true') return;
  const walk = (event.pageX - Number(el.dataset.startX || 0)) * 1.2;
  if (Math.abs(walk) > 5) el.dataset.dragged = 'true';
  if (el.dataset.dragged === 'true') {
    event.preventDefault();
    el.scrollLeft = Number(el.dataset.scrollLeft || 0) - walk;
  }
}

function tableDragEnd(event) {
  event.currentTarget.dataset.isDown = 'false';
}

function setStageColumnRef(stage, el) {
  if (el) stageColumnRefs[stage] = el;
  else delete stageColumnRefs[stage];
}

function scrollStageIntoView(stage) {
  nextTick(() => {
    const container = scrollRef.value;
    const el = stageColumnRefs[stage];
    if (!container || !el) return;
    const left = el.offsetLeft - (container.clientWidth - el.offsetWidth) / 2;
    container.scrollTo({ left: Math.max(0, left), behavior: 'smooth' });
  });
}

function scrollDrawerStageIntoView(stage) {
  nextTick(() => {
    const container = drawerStageRail.value;
    const el = container?.querySelector(`[data-stage-button="${stage}"]`);
    if (!container || !el) return;
    const left = el.offsetLeft - (container.clientWidth - el.offsetWidth) / 2;
    container.scrollTo({ left: Math.max(0, left), behavior: 'smooth' });
  });
}

function cardPointerDown(event) {
  if (event.button !== 0) return;
  const el = scrollRef.value;
  if (!el) return;
  const startX = event.clientX;
  const startScroll = el.scrollLeft;
  let moved = false;
  const onMove = ev => {
    const dx = ev.clientX - startX;
    if (Math.abs(dx) > 4) {
      moved = true;
      el.dataset.dragging = 'true';
    }
    if (moved) {
      ev.preventDefault();
      el.scrollLeft = startScroll - dx;
    }
  };
  const onUp = () => {
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', onUp, true);
    window.removeEventListener('pointercancel', onUp, true);
    if (moved) {
      const block = e => {
        e.preventDefault();
        e.stopPropagation();
        window.removeEventListener('click', block, true);
      };
      window.addEventListener('click', block, true);
      setTimeout(() => {
        window.removeEventListener('click', block, true);
        delete el.dataset.dragging;
      }, 150);
    } else {
      delete el.dataset.dragging;
    }
  };
  window.addEventListener('pointermove', onMove);
  window.addEventListener('pointerup', onUp, true);
  window.addEventListener('pointercancel', onUp, true);
}

function captureCardClick(event) {
  if (scrollRef.value?.dataset.dragging === 'true') {
    event.preventDefault();
    event.stopPropagation();
  }
}

function handleOutsideStats(event) {
  if (oppCustomerFocused.value && !event.target.closest?.('[data-opp-customer-picker]')) {
    closeOppCustomerPicker();
  }
  if (signingCustomerFocused.value && !event.target.closest?.('[data-signing-customer-picker]')) {
    closeSigningCustomerPicker();
  }
  if (statsOpen.value && statsRef.value && !statsRef.value.contains(event.target)) {
    statsOpen.value = false;
  }
  if (viewFilterOpen.value && !event.target.closest?.('.crm-view-filter')) {
    viewFilterOpen.value = '';
  }
  if (oppFilterOpen.value && !event.target.closest?.('.crm-opp-filter')) {
    oppFilterOpen.value = '';
  }
}

function handleGlobalFilterDismiss() {
  statsOpen.value = false;
  viewFilterOpen.value = '';
  oppFilterOpen.value = '';
  closeOppCustomerPicker();
  closeSigningCustomerPicker();
  closeIntegratorPicker();
}

onMounted(() => {
  document.addEventListener('mousedown', handleOutsideStats);
  window.addEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
});
onBeforeUnmount(() => {
  closeOppCustomerPicker();
  closeSigningCustomerPicker();
  document.removeEventListener('mousedown', handleOutsideStats);
  window.removeEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
});

watch(selectedOpp, opp => {
  if (opp) scrollDrawerStageIntoView(effStage(opp));
});

const deltaChanges = computed(() => {
  const stage = deltaDrawerStage.value;
  const positive = (stageDelta7d[stage] || 0) >= 0;
  const base = positive ? [
    { date: '04-28', name: '微光视界互动有限公司', text: '15.0万 -> 18.0万', diff: '+3.0万' },
    { date: '04-27', name: '智联信息', text: '20.0万 -> 21.2万', diff: '+1.2万' },
    { date: '04-26', name: '新创科技', text: '在跟线索 -> 移入', diff: '+20.0万' },
    { date: '04-25', name: '盛达集团', text: '确认商机 -> 移入', diff: '+15.0万' },
    { date: '04-24', name: '远洋集团', text: '30.0万 -> 35.0万', diff: '+5.0万' },
    { date: '04-24', name: '汇联科技', text: '已签合同 -> 移入', diff: '+8.0万' },
    { date: '04-22', name: '光辉科技', text: '方案渗透 -> 移入', diff: '+12.0万' },
    { date: '04-21', name: '明日之星网络科技', text: '12.0万 -> 15.0万', diff: '+3.0万' },
    { date: '04-21', name: '中原基建', text: '在跟线索 -> 移入', diff: '+10.0万' },
    { date: '04-20', name: '海蓝宝科技', text: '40.0万 -> 50.0万', diff: '+10.0万' },
  ] : [
    { date: '04-28', name: '鼎盛网络', text: '30.0万 -> 20.0万', diff: '-10.0万' },
    { date: '04-27', name: '北斗星辰云端平台', text: '移出 -> 失败/放弃', diff: '-15.0万' },
    { date: '04-26', name: '蓝海世纪', text: '移出 -> 标前准备', diff: '-8.0万' },
    { date: '04-25', name: '华源实业', text: '移出 -> 方案渗透', diff: '-20.0万' },
    { date: '04-25', name: '信通科技', text: '移出 -> 失败/放弃', diff: '-15.0万' },
    { date: '04-24', name: '天宇实业', text: '25.0万 -> 20.0万', diff: '-5.0万' },
    { date: '04-22', name: '光耀集团', text: '50.0万 -> 45.0万', diff: '-5.0万' },
    { date: '04-21', name: '星海信息开发有限公司', text: '22.0万 -> 10.0万', diff: '-12.0万' },
    { date: '04-20', name: '万科云端', text: '移出 -> 中标待签', diff: '-30.0万' },
  ];

  const currentYear = new Date().getFullYear();
  return base.map(item => ({
    ...item,
    date: `${currentYear}-${item.date}`,
    owner: opportunities.find(opp => opp.name === item.name)?.owner || '未知',
  }));
});

const deltaDateGroups = computed(() => {
  const groups = {};
  deltaChanges.value.forEach(item => {
    if (!groups[item.date]) groups[item.date] = { totalDiff: 0, items: [] };
    const val = parseFloat(item.diff.replace(/[^0-9.]/g, '')) * (item.diff.includes('-') ? -1 : 1);
    groups[item.date].totalDiff += Number.isFinite(val) ? val : 0;
    groups[item.date].items.push(item);
  });
  return Object.entries(groups).sort((a, b) => b[0].localeCompare(a[0])).map(([date, group]) => ({ date, ...group }));
});

watch(() => [
  viewFilterSearch.year,
  viewFilterSearch.province,
  viewFilterSearch.dept,
  viewFilterSearch.owner,
  viewFilterSearch.orderType,
], () => {
  Object.keys(viewFilterActiveIndex).forEach(key => {
    viewFilterActiveIndex[key] = 0;
  });
  resetKeyboardMenuScroll();
});

watch(() => [
  filteredViewYearOptions.value.length,
  filteredViewProvinceOptions.value.length,
  filteredViewDeptOptions.value.length,
  filteredViewOwnerOptions.value.length,
  filteredViewOrderTypeOptions.value.length,
], () => {
  Object.keys(viewFilterActiveIndex).forEach(key => clampViewFilterActiveIndex(key));
});

watch(oppFilterSearch, () => {
  Object.keys(oppFilterSearch).forEach(key => {
    oppFilterActiveIndex[key] = 0;
  });
  resetKeyboardMenuScroll();
});

watch(oppCustomerSearch, () => {
  oppCustomerActiveIndex.value = 0;
  resetKeyboardMenuScroll();
});

watch(() => integratorPicker.search, () => {
  integratorPicker.activeIndex = 0;
  resetKeyboardMenuScroll();
});
</script>

<template>
  <div class="flex h-full min-h-0 flex-col space-y-2 overflow-hidden">
    <div v-if="subPage !== 'crm-opportunity-list'" class="rounded-xl border border-gray-100 bg-white px-3 py-2 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
      <div class="flex min-w-0 items-center gap-2">
        <div class="crm-view-filter relative shrink-0" data-view-filter-key="year" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[78px] px-2 text-[13px]" :class="viewFilterButtonClass('year', yearFilter)" @click="toggleViewFilter('year')">
            <span class="crm-filter-value">{{ filterLabel(yearFilter, yearFilterOptions, '年份') }}</span>
            <span v-if="yearFilter" class="crm-filter-clear" @click.stop="clearViewFilter('year')">x</span>
          </button>
          <div v-if="viewFilterOpen === 'year'" class="crm-filter-menu w-[96px]">
            <div class="crm-filter-search-wrap">
              <input v-model.trim="viewFilterSearch.year" class="crm-filter-search" placeholder="搜索年份" @click.stop @mousedown.stop @keydown="onViewFilterSearchKeydown($event, 'year')" />
            </div>
            <button v-for="(option, index) in filteredViewYearOptions" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': viewFilterActiveIndex.year === index }" @click="setViewFilter('year', option.value)">
              {{ option.label }}
            </button>
            <div v-if="!filteredViewYearOptions.length" class="crm-filter-empty">无匹配年份</div>
          </div>
        </div>
        <div class="crm-view-filter relative shrink-0" data-view-filter-key="province" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[92px] px-2 text-[13px]" :class="viewFilterButtonClass('province', provinceFilter)" @click="toggleViewFilter('province')">
            <span class="crm-filter-value">{{ filterLabel(provinceFilter, provinceFilterOptions, '省份') }}</span>
            <span v-if="provinceFilter" class="crm-filter-clear" @click.stop="clearViewFilter('province')">x</span>
          </button>
          <div v-if="viewFilterOpen === 'province'" class="crm-filter-menu w-[150px]">
            <div class="crm-filter-search-wrap">
              <input ref="viewProvinceSearchInput" v-model.trim="viewFilterSearch.province" class="crm-filter-search" placeholder="搜索省份" @click.stop @mousedown.stop @keydown="onViewFilterSearchKeydown($event, 'province')" />
            </div>
            <button v-for="(option, index) in filteredViewProvinceOptions" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': viewFilterActiveIndex.province === index }" @click="setViewFilter('province', option.value)">
              <span class="truncate">{{ option.label }}</span>
            </button>
            <div v-if="!filteredViewProvinceOptions.length" class="crm-filter-empty">无匹配省份</div>
          </div>
        </div>
        <div class="crm-view-filter relative shrink-0" data-view-filter-key="dept" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[96px] px-2 text-[13px]" :class="viewFilterButtonClass('dept', deptFilter)" @click="toggleViewFilter('dept')">
            <span class="crm-filter-value">{{ filterLabel(deptFilter, deptFilterOptions, '部门') }}</span>
            <span v-if="deptFilter" class="crm-filter-clear" @click.stop="clearViewFilter('dept')">x</span>
          </button>
          <div v-if="viewFilterOpen === 'dept'" class="crm-filter-menu w-[150px]">
            <div class="crm-filter-search-wrap">
              <input v-model.trim="viewFilterSearch.dept" class="crm-filter-search" placeholder="搜索部门" @click.stop @mousedown.stop @keydown="onViewFilterSearchKeydown($event, 'dept')" />
            </div>
            <button v-for="(option, index) in filteredViewDeptOptions" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': viewFilterActiveIndex.dept === index }" @click="setViewFilter('dept', option.value)">
              <span class="truncate">{{ option.label }}</span>
            </button>
            <div v-if="!filteredViewDeptOptions.length" class="crm-filter-empty">无匹配部门</div>
          </div>
        </div>
        <div class="crm-view-filter relative shrink-0" data-view-filter-key="owner" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[98px] px-2 text-[13px]" :class="viewFilterButtonClass('owner', ownerFilter)" @click="toggleViewFilter('owner')">
            <span class="crm-filter-value">{{ filterLabel(ownerFilter, ownerFilterOptions, '业务员') }}</span>
            <span v-if="ownerFilter" class="crm-filter-clear" @click.stop="clearViewFilter('owner')">x</span>
          </button>
          <div v-if="viewFilterOpen === 'owner'" class="crm-filter-menu w-[132px]">
            <div class="crm-filter-search-wrap">
              <input ref="viewOwnerSearchInput" v-model.trim="viewFilterSearch.owner" class="crm-filter-search" placeholder="搜索业务员" @click.stop @mousedown.stop @keydown="onViewFilterSearchKeydown($event, 'owner')" />
            </div>
            <button v-for="(option, index) in filteredViewOwnerOptions" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': viewFilterActiveIndex.owner === index }" @click="setViewFilter('owner', option.value)">
              {{ option.label }}
            </button>
            <div v-if="!filteredViewOwnerOptions.length" class="crm-filter-empty">无匹配人员</div>
          </div>
        </div>
        <div class="crm-view-filter relative shrink-0" data-view-filter-key="orderType" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[106px] px-2 text-[13px]" :class="viewFilterButtonClass('orderType', orderTypeFilter)" @click="toggleViewFilter('orderType')">
            <span class="crm-filter-value">{{ filterLabel(orderTypeFilter, orderTypeFilterOptions, '订单类型') }}</span>
            <span v-if="orderTypeFilter" class="crm-filter-clear" @click.stop="clearViewFilter('orderType')">x</span>
          </button>
          <div v-if="viewFilterOpen === 'orderType'" class="crm-filter-menu w-[132px]">
            <div class="crm-filter-search-wrap">
              <input v-model.trim="viewFilterSearch.orderType" class="crm-filter-search" placeholder="搜索订单类型" @click.stop @mousedown.stop @keydown="onViewFilterSearchKeydown($event, 'orderType')" />
            </div>
            <button v-for="(option, index) in filteredViewOrderTypeOptions" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': viewFilterActiveIndex.orderType === index }" @click="setViewFilter('orderType', option.value)">
              {{ option.label }}
            </button>
            <div v-if="!filteredViewOrderTypeOptions.length" class="crm-filter-empty">无匹配类型</div>
          </div>
        </div>
        <button v-if="activeFilterCount" class="inline-flex h-[34px] shrink-0 items-center gap-1 rounded-md border border-transparent px-2 text-[13px] font-medium text-gray-500 transition-all hover:border-red-100 hover:bg-red-50 hover:text-red-600" @click="clearFilters">
          <X class="h-3.5 w-3.5" />清除 {{ activeFilterCount }}
        </button>

        <div class="flex h-[34px] min-w-[180px] flex-1 items-center gap-2 rounded-md border border-gray-200 bg-white px-3 transition-all focus-within:border-blue-400 focus-within:ring-[3px] focus-within:ring-blue-100/50" :class="search ? 'border-blue-200 bg-blue-50/40' : ''">
          <Search class="h-4 w-4 shrink-0" :class="search ? 'text-blue-500' : 'text-gray-400'" />
          <input v-model.trim="search" placeholder="搜索商机名称或客户..." class="flex-1 bg-transparent text-[13px] font-medium text-gray-800 outline-none placeholder:font-normal placeholder:text-gray-400" />
          <button v-if="search" class="shrink-0 text-gray-400 transition-colors hover:text-gray-600" @click="search = ''">
            <X class="h-4 w-4" />
          </button>
        </div>

        <div ref="statsRef" data-crm-filter-surface class="relative ml-auto flex shrink-0 items-center gap-2">
          <button class="inline-flex h-[34px] items-center gap-1.5 rounded-md border px-3 text-[13px] font-medium transition-all" :class="filterStarred ? 'border-yellow-200 bg-yellow-50 text-yellow-700' : 'border-gray-200 bg-white text-gray-700 hover:border-yellow-300 hover:text-yellow-600'" @click="filterStarred = !filterStarred">
            <Star class="h-4 w-4" :class="filterStarred ? 'fill-yellow-500 text-yellow-500' : ''" />仅看收藏
          </button>
          <button class="inline-flex h-[34px] items-center gap-1.5 rounded-md border px-3 text-[13px] font-medium transition-all" :class="statsOpen ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-gray-200 bg-white text-gray-700 hover:border-blue-300 hover:text-blue-600'" @click="statsOpen = !statsOpen">
            <BarChart3 class="h-4 w-4" />金额统计
          </button>
          <div v-if="statsOpen" class="absolute right-0 top-full z-[100] mt-2 w-[420px] overflow-hidden rounded-xl border border-gray-100 bg-white p-1 shadow-xl">
            <div class="flex items-center justify-between border-b border-gray-50 px-3 py-2.5">
              <span class="text-[13px] font-bold text-gray-800">金额统计 (万元)</span>
              <button class="text-gray-400 hover:text-gray-600" @click="statsOpen = false"><X class="h-3.5 w-3.5" /></button>
            </div>
            <div class="crm-data-scroll max-h-[340px] cursor-grab overflow-auto p-1 active:cursor-grabbing" style="scrollbar-width:none" @mousedown="tableDragStart" @mousemove="tableDragMove" @mouseup="tableDragEnd" @mouseleave="tableDragEnd">
              <table class="w-full select-none border-collapse text-left text-[12px]">
                <thead>
                  <tr class="border-b border-gray-100 font-medium text-gray-500">
                    <th class="w-[140px] py-2 pl-2 pr-1 font-medium">阶段</th>
                    <th class="w-[120px] px-2 py-2 text-right font-medium">我方金额</th>
                    <th class="w-[120px] px-2 py-2 text-right font-medium">我方权重金额</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in statsData" :key="item.stage" class="cursor-pointer border-b border-gray-50 transition-colors last:border-0" :class="selectedStatsStages.has(item.stage) ? 'hover:bg-blue-50/50' : 'bg-gray-50/30 opacity-40 hover:opacity-60'" @click="toggleStatsStage(item.stage)">
                    <td class="flex items-center gap-2 py-2 pl-2 pr-1">
                      <div class="flex h-3.5 w-3.5 items-center justify-center rounded border" :class="selectedStatsStages.has(item.stage) ? 'border-blue-500 bg-blue-500 text-white' : 'border-gray-300 bg-white'">
                        <Check v-if="selectedStatsStages.has(item.stage)" class="h-2.5 w-2.5" />
                      </div>
                      <span :class="selectedStatsStages.has(item.stage) ? 'font-medium text-gray-700' : 'text-gray-500'">{{ item.stage }}</span>
                    </td>
                    <td class="px-2 py-2 text-right font-mono" :class="selectedStatsStages.has(item.stage) ? 'text-gray-800' : 'text-gray-400'">{{ (item.ourAmount / 10000).toFixed(2) }}</td>
                    <td class="px-2 py-2 text-right font-mono" :class="selectedStatsStages.has(item.stage) ? 'text-gray-800' : 'text-gray-400'">{{ (item.weighted / 10000).toFixed(2) }}</td>
                  </tr>
                </tbody>
                <tfoot class="sticky bottom-0 border-t-2 border-gray-100 bg-gray-50/50">
                  <tr>
                    <td class="py-2.5 pl-2 pr-1 text-[13px] font-bold text-gray-800">合计 ({{ selectedStatsStages.size }}项)</td>
                    <td class="px-2 py-2.5 text-right font-mono text-[13px] font-bold text-blue-600">{{ (totalOurAmount / 10000).toFixed(2) }}</td>
                    <td class="px-2 py-2.5 text-right font-mono text-[13px] font-bold text-emerald-600">{{ (totalWeighted / 10000).toFixed(2) }}</td>
                  </tr>
                </tfoot>
              </table>
            </div>
          </div>
          <button class="inline-flex h-[34px] shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-[13px] font-bold text-white transition-all hover:bg-blue-700 hover:shadow-[0_4px_12px_rgba(37,99,235,0.25)]" @click="startCreate">
            <Plus class="h-4 w-4" />新增商机
          </button>
        </div>
      </div>
    </div>

    <div v-if="subPage === 'crm-opportunity-list'" class="flex h-full min-h-0 flex-col rounded-lg border border-gray-200 bg-white shadow-sm">
      <div class="flex items-center justify-between gap-3 border-b border-gray-100 px-3 py-2">
        <div class="flex min-w-0 flex-1 items-center gap-4 text-xs text-slate-500">
          <span>共 <b class="text-slate-700">{{ oppListFiltered.length }}</b> 条</span>
          <span>项目总金额 <b class="text-slate-700">¥{{ formatInteger(oppListAmountSummary.total) }}</b></span>
          <span>我方金额 <b class="text-blue-600">¥{{ formatInteger(oppListAmountSummary.our) }}</b></span>
          <span>权重金额 <b class="text-emerald-600">¥{{ formatInteger(oppListAmountSummary.weighted) }}</b></span>
        </div>
        <div class="flex shrink-0 items-center gap-2">
          <button v-if="oppListActiveFilterCount" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:border-amber-500 hover:bg-amber-600" @click="resetOppListFilters">
            <X class="h-4 w-4" /> 重置
          </button>
          <button class="flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm text-white transition-colors hover:bg-blue-700" @click="startCreate">
            <Plus class="h-4 w-4" /> 新增商机
          </button>
        </div>
      </div>

      <div class="crm-opp-list-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing" style="scrollbar-width:none" @mousedown="oppListDragStart" @mousemove="oppListDragMove" @mouseup="oppListDragEnd" @mouseleave="oppListDragEnd">
        <table class="visit-grid-table crm-opp-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm">
          <colgroup>
            <col style="width:48px;min-width:48px" />
            <col style="width:220px;min-width:220px" />
            <col style="width:180px;min-width:180px" />
            <col style="width:120px;min-width:120px" />
            <col style="width:112px;min-width:112px" />
            <col style="width:260px;min-width:260px" />
            <col style="width:120px;min-width:120px" />
            <col style="width:180px;min-width:180px" />
            <col style="width:210px;min-width:210px" />
            <col style="width:230px;min-width:230px" />
            <col style="width:140px;min-width:140px" />
            <col style="width:120px;min-width:120px" />
            <col style="width:180px;min-width:180px" />
            <col style="width:240px;min-width:240px" />
            <col style="width:180px;min-width:180px" />
            <col style="width:120px;min-width:120px" />
            <col style="width:140px;min-width:140px" />
            <col style="width:150px;min-width:150px" />
          </colgroup>
          <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
            <tr class="border-b border-gray-100 bg-gray-50 text-center text-xs uppercase tracking-wide text-gray-500">
              <th rowspan="3" class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 py-1.5 text-center font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px">序号</th>
              <th rowspan="3" class="sticky left-[48px] z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:220px;min-width:220px;max-width:220px">项目名称</th>
              <th colspan="5" class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">商机情况</th>
              <th rowspan="3" class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">甲方关键人</th>
              <th rowspan="3" class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">我们能参与的产品</th>
              <th rowspan="3" class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">不能参与产品及原因</th>
              <th rowspan="3" class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">我方金额</th>
              <th rowspan="3" class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">项目时间</th>
              <th rowspan="3" class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">竞品厂商</th>
              <th rowspan="3" class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">竞品跟进情况及价格</th>
              <th rowspan="3" class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">经销商</th>
              <th rowspan="3" class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">渠道能力</th>
              <th rowspan="3" class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">是否认可报价</th>
              <th rowspan="3" class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">是否认投我们产品</th>
            </tr>
            <tr class="border-b border-gray-100 bg-gray-50 text-center text-xs font-semibold text-gray-600">
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5">终端用户</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 text-right">项目总金额</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5">项目阶段</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5">项目采购需求内容</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5">涉及教室间数</th>
            </tr>
            <tr class="border-b border-gray-100 bg-white text-center text-xs text-gray-500">
              <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                <div class="crm-opp-filter relative" data-opp-filter-key="customer">
                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="oppFilterButtonClass('customer')" @click="toggleOppFilter('customer')">
                    <span class="crm-filter-value">{{ oppFilterDisplay('customer', '') }}</span>
                    <span v-if="oppListFilters.customer" class="crm-filter-clear" @click.stop="clearOppFilter('customer')">×</span>
                  </button>
                  <div v-if="oppFilterOpen === 'customer'" class="crm-filter-menu w-[240px]">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="oppFilterSearch.customer" class="crm-filter-search" placeholder="搜索客户" @click.stop @mousedown.stop @keydown="onOppFilterKeydown($event, 'customer')" />
                    </div>
                    <button v-for="(option, index) in filteredOppFilterOptions('customer')" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': (oppFilterActiveIndex.customer || 0) === index }" @click="selectOppFilter('customer', option)">
                      <span class="truncate">{{ option.label }}</span>
                    </button>
                    <div v-if="!filteredOppFilterOptions('customer').length" class="crm-filter-empty">无匹配客户</div>
                  </div>
                </div>
              </th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                <div class="crm-opp-filter relative" data-opp-filter-key="stage">
                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="oppFilterButtonClass('stage')" @click="toggleOppFilter('stage')">
                    <span class="crm-filter-value">{{ oppFilterDisplay('stage', '') }}</span>
                    <span v-if="oppListFilters.stage" class="crm-filter-clear" @click.stop="clearOppFilter('stage')">×</span>
                  </button>
                  <div v-if="oppFilterOpen === 'stage'" class="crm-filter-menu w-[150px]">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="oppFilterSearch.stage" class="crm-filter-search" placeholder="搜索阶段" @click.stop @mousedown.stop @keydown="onOppFilterKeydown($event, 'stage')" />
                    </div>
                    <button v-for="(option, index) in filteredOppFilterOptions('stage')" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': (oppFilterActiveIndex.stage || 0) === index }" @click="selectOppFilter('stage', option)">{{ option.label }}</button>
                    <div v-if="!filteredOppFilterOptions('stage').length" class="crm-filter-empty">无匹配阶段</div>
                  </div>
                </div>
              </th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!oppListPaged.length">
              <td colspan="18" class="px-4 py-16 text-center text-sm text-slate-400">暂无商机数据</td>
            </tr>
            <tr v-for="(row, idx) in oppListPaged" :key="row.opp.id" class="group cursor-pointer text-gray-700 transition-colors hover:bg-blue-50/40" @click="openOppListRow($event, row)">
              <td class="sticky left-0 z-20 border-r border-gray-50 bg-white px-1 py-2 text-center text-gray-500 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:48px;min-width:48px;max-width:48px">{{ (oppListSafePage - 1) * 20 + idx + 1 }}</td>
              <td class="sticky left-[48px] z-20 border-r border-gray-50 bg-white px-2.5 py-2 font-semibold text-blue-600 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:220px;min-width:220px;max-width:220px">
                <div class="relative pr-5">
                  <div class="crm-line-clamp-3" :title="row.effective.name">{{ row.effective.name }}</div>
                  <button class="absolute right-0 top-0 rounded-full p-0.5 text-gray-300 transition-colors hover:bg-gray-100 hover:text-yellow-400" @click.stop="toggleStar($event, row.opp.id)">
                    <Star class="h-3.5 w-3.5" :class="starredOpps.has(row.opp.id) ? 'fill-yellow-400 text-yellow-400' : ''" />
                  </button>
                </div>
              </td>
              <td class="px-2.5 py-2 align-middle text-gray-700"><div class="crm-line-clamp-3" :title="row.effective.customerName || row.opp.customerName">{{ row.effective.customerName || row.opp.customerName }}</div></td>
              <td class="whitespace-nowrap px-2.5 py-2 text-right align-middle font-mono font-bold text-slate-900">{{ formatInteger(row.effective.totalAmount) }}</td>
              <td class="px-2.5 py-2 text-center align-middle"><span class="inline-flex rounded-full border px-2 py-0.5 text-xs font-semibold" :class="[stageStyles[row.stage]?.border, stageStyles[row.stage]?.bg, stageStyles[row.stage]?.text]">{{ row.stage }}</span></td>
              <td class="px-2.5 py-2 text-gray-600"><div class="crm-line-clamp-3" :title="row.effective.purchaseNeed || '-'">{{ row.effective.purchaseNeed || '-' }}</div></td>
              <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-600">{{ row.effective.classroomCount || '-' }}</td>
              <td class="px-2.5 py-2 text-gray-700"><div class="crm-line-clamp-3" :title="row.effective.keyPerson || '-'">{{ row.effective.keyPerson || '-' }}</div></td>
              <td class="px-2.5 py-2 text-gray-600"><div class="crm-line-clamp-3" :title="row.effective.canParticipate || '-'">{{ row.effective.canParticipate || '-' }}</div></td>
              <td class="px-2.5 py-2 text-gray-600"><div class="crm-line-clamp-3" :title="row.effective.cannotParticipate || '-'">{{ row.effective.cannotParticipate || '-' }}</div></td>
              <td class="whitespace-nowrap px-2.5 py-2 text-right font-mono font-bold text-blue-600">¥{{ formatInteger(row.effective.ourAmount) }}</td>
              <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-600">{{ row.effective.projectTime || '-' }}</td>
              <td class="px-2.5 py-2 text-gray-800"><div class="crm-line-clamp-3" :title="getCompetitors(row.opp.id)[0]?.vendor || '-'">{{ getCompetitors(row.opp.id)[0]?.vendor || '-' }}</div></td>
              <td class="px-2.5 py-2 text-gray-600"><div class="crm-line-clamp-3" :title="getCompetitors(row.opp.id)[0]?.detail || '-'">{{ getCompetitors(row.opp.id)[0]?.detail || '-' }}</div></td>
              <td class="px-2.5 py-2 text-gray-600">
                <div class="crm-line-clamp-3" :title="getIntegrators(row.opp.id)[0]?.name || '-'">{{ getIntegrators(row.opp.id)[0]?.name || '-' }}</div>
              </td>
              <td class="px-2.5 py-2 text-center text-gray-600">{{ getIntegrators(row.opp.id)[0]?.ability || '-' }}</td>
              <td class="px-2.5 py-2 text-center">
                <span v-if="getIntegrators(row.opp.id)[0]" class="inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium ring-1" :class="getIntegrators(row.opp.id)[0].accept === '是' ? 'bg-emerald-50 text-emerald-700 ring-emerald-200' : 'bg-rose-50 text-rose-700 ring-rose-200'">{{ getIntegrators(row.opp.id)[0].accept }}</span>
              </td>
              <td class="px-2.5 py-2 text-center">
                <span v-if="getIntegrators(row.opp.id)[0]" class="inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium ring-1" :class="getIntegrators(row.opp.id)[0].vote === '是' ? 'bg-emerald-50 text-emerald-700 ring-emerald-200' : 'bg-rose-50 text-rose-700 ring-rose-200'">{{ getIntegrators(row.opp.id)[0].vote }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="relative flex shrink-0 items-center justify-center border-t border-gray-100 bg-white px-5 py-2">
        <div class="absolute left-5 text-xs text-gray-500">共 {{ oppListFiltered.length }} 条 · 每页 20 条</div>
        <div class="flex items-center gap-1 rounded-md border border-slate-100 bg-slate-50 p-0.5">
          <button class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="oppListSafePage <= 1" @click="oppListPage = Math.max(1, oppListPage - 1)">上一页</button>
          <template v-for="(p, i) in rowNumbers(oppListTotalPages, oppListSafePage)" :key="`${p}-${i}`">
            <span v-if="p === '...'" class="px-1.5 py-1 text-xs text-slate-400">...</span>
            <button v-else class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all" :class="p === oppListSafePage ? 'bg-white text-blue-600 shadow-sm ring-1 ring-slate-200/50' : 'text-slate-600 hover:bg-white hover:text-blue-600'" @click="oppListPage = p">{{ p }}</button>
          </template>
          <button class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="oppListSafePage >= oppListTotalPages" @click="oppListPage = Math.min(oppListTotalPages, oppListPage + 1)">下一页</button>
        </div>
      </div>
    </div>

    <div v-else ref="scrollRef" class="pointer-events-auto relative -mx-2 flex min-h-0 flex-1 select-none gap-4 overflow-x-auto overflow-y-hidden px-2 pt-1 pb-1 scrollbar-none active:cursor-grabbing" style="scrollbar-width:none" @click.capture="captureCardClick" @pointerdown="cardPointerDown">
      <div v-for="group in grouped" :key="group.stage" :ref="el => setStageColumnRef(group.stage, el)" class="pointer-events-auto relative z-10 flex min-h-0 min-w-[320px] flex-1 flex-col gap-3 transition-all hover:z-[40]">
        <div class="flex shrink-0 flex-col gap-1.5 rounded-xl border px-4 pb-3 pt-3 shadow-sm transition-all hover:shadow-md" :class="[group.style.border, group.style.bg]">
          <div class="flex items-center gap-2">
            <span class="whitespace-nowrap text-[15px] font-bold" :class="group.style.text">{{ group.stage }}</span>
            <span class="shrink-0 rounded-full border bg-white/70 px-2 py-0.5 text-xs font-bold shadow-sm" :class="[group.style.text, group.style.border]">{{ group.items.length }}</span>
          </div>
          <div class="mt-0.5 flex items-center justify-between gap-1.5">
            <div class="group relative ml-auto flex items-center">
              <span class="cursor-help whitespace-nowrap border-b border-dashed border-gray-400 text-sm font-bold text-gray-700">
                ¥{{ (group.items.reduce((sum, opp) => sum + getEffective(opp).ourAmount, 0) / 10000).toFixed(1) }}万
              </span>
              <div class="invisible absolute left-1/2 top-full z-[100] mt-2 w-52 origin-top -translate-x-1/2 scale-95 rounded-2xl border border-blue-100/80 bg-white p-4 text-[13px] text-gray-800 opacity-0 shadow-[0_8px_30px_rgb(0,0,0,0.12)] transition-all duration-300 group-hover:visible group-hover:scale-100 group-hover:opacity-100">
                <div class="relative z-10">
                  <div class="mb-3 flex items-center gap-1.5 border-b border-gray-100 pb-2.5 text-left font-bold text-gray-900">
                    <div class="h-1.5 w-1.5 rounded-full bg-blue-500" />
                    金额分布 (按成功率)
                  </div>
                  <div class="space-y-2">
                    <div v-for="p in [100, 80, 60, 40, 20, 0]" :key="p" class="flex items-center justify-between">
                      <span class="rounded-md bg-gray-50 px-2 py-0.5 text-[11px] font-medium text-gray-500">{{ p }}%</span>
                      <span class="text-xs font-semibold text-gray-700">¥{{ (group.items.filter(opp => getEffective(opp).probability === p).reduce((sum, opp) => sum + getEffective(opp).ourAmount, 0) / 10000).toFixed(1) }}万</span>
                    </div>
                  </div>
                  <div class="mt-3.5 border-t border-gray-100/80 pt-3">
                    <div class="flex items-center justify-between rounded-xl border border-blue-100/50 bg-blue-50/80 px-3 py-2">
                      <span class="text-[12px] font-bold text-blue-600">加权总额</span>
                      <span class="text-[13px] font-bold text-blue-700">¥{{ (group.items.reduce((sum, opp) => sum + getEffective(opp).ourAmount * getEffective(opp).probability / 100, 0) / 10000).toFixed(1) }}万</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
            <button class="inline-flex shrink-0 items-center gap-0.5 rounded-md border px-1.5 py-0.5 text-[11px] font-medium transition-colors" :class="(stageDelta7d[group.stage] || 0) >= 0 ? 'border-emerald-100 bg-emerald-50 text-emerald-600 hover:bg-emerald-100' : 'border-red-100 bg-red-50 text-red-500 hover:bg-red-100'" @click.stop="deltaDrawerStage = group.stage">
              <ArrowUpRight v-if="(stageDelta7d[group.stage] || 0) >= 0" class="h-3 w-3" />
              <ArrowDownRight v-else class="h-3 w-3" />
              {{ Math.abs(stageDelta7d[group.stage] || 0).toFixed(1) }}万
            </button>
          </div>
        </div>

        <div class="min-h-0 flex-1 space-y-3 overflow-y-auto pb-2" style="scrollbar-width:none">
          <div v-if="!group.items.length" class="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-gray-200 bg-gray-50/50 py-10 text-center text-xs text-gray-400">
            <div class="mb-1 flex h-8 w-8 items-center justify-center rounded-full bg-gray-100">
              <Zap class="h-4 w-4 text-gray-300" />
            </div>
            暂无商机
          </div>

          <div
            v-for="opp in group.items"
            :key="opp.id"
            class="group relative cursor-pointer rounded-xl border p-4 transition-all duration-300"
            :class="effStage(opp) === '失败/放弃' ? 'border-rose-100 bg-white shadow-[0_2px_8px_-4px_rgba(0,0,0,0.05)] hover:-translate-y-0.5 hover:border-rose-200 hover:shadow-[0_8px_20px_-8px_rgba(0,0,0,0.1)]' : 'border-gray-100 bg-white shadow-[0_2px_8px_-4px_rgba(0,0,0,0.05)] hover:-translate-y-0.5 hover:border-blue-200 hover:shadow-[0_8px_20px_-8px_rgba(0,0,0,0.1)]'"
            @click="selectedOpp = opp; isEditing = false; draft = null; isNew = false"
          >
            <div v-if="effStage(opp) === '失败/放弃'" class="absolute right-12 top-2 z-10 flex items-center gap-1 rounded-full border border-rose-100 bg-rose-50 px-2 py-0.5 text-rose-500">
              <XCircle class="h-3.5 w-3.5" />
              <span class="text-[10px] font-bold tracking-wider">已失败</span>
            </div>
            <div class="mb-3 pr-6">
              <button class="absolute right-4 top-4 z-10 rounded-full p-1 transition-colors hover:bg-gray-50" @click="toggleStar($event, opp.id)">
                <Star class="h-4 w-4 transition-colors" :class="starredOpps.has(opp.id) ? 'fill-yellow-400 text-yellow-400' : 'text-gray-300 hover:text-gray-400'" />
              </button>
              <h4 class="text-[14px] font-bold leading-[1.4] text-gray-900 transition-colors group-hover:text-blue-600">
                <span v-if="isRecent(opp)" class="mr-1.5 inline-flex items-center justify-center rounded-[4px] border border-orange-100/80 bg-orange-50 px-[5px] py-[2px] align-[1px] text-[10px] font-bold text-orange-500">新</span>
                {{ getEffective(opp).name }}
              </h4>
            </div>
            <div class="space-y-2">
              <div class="flex items-center justify-between">
                <span class="text-[12px] font-medium text-gray-500">我方金额</span>
                <span class="font-mono text-[18px] font-extrabold tracking-tight text-blue-600">{{ formatInteger(getEffective(opp).ourAmount) }}</span>
              </div>
              <div class="flex items-center justify-between text-[12px]">
                <span class="font-medium text-gray-400">项目总金额</span>
                <span class="font-mono font-medium tracking-tight text-gray-700">{{ formatInteger(getEffective(opp).totalAmount) }}</span>
              </div>
              <div class="flex items-center justify-between text-[12px]">
                <span class="font-medium text-gray-400">项目时间</span>
                <span class="rounded-md border border-gray-100/50 bg-gray-50/80 px-1.5 py-0.5 font-bold text-gray-800">{{ getEffective(opp).projectTime }}</span>
              </div>
              <div class="my-2 h-px w-full bg-gray-100" />
              <div class="flex items-start justify-between gap-4 text-[12px]">
                <span class="mt-[1px] shrink-0 font-medium text-gray-400">终端用户</span>
                <span class="min-w-0 text-right font-medium text-gray-700"><span class="crm-scroll-x" style="--crm-scroll-width: 10rem" :title="getEffective(opp).customerName || opp.customerName"><span class="crm-scroll-x__inner">{{ getEffective(opp).customerName || opp.customerName }}</span></span></span>
              </div>
              <div class="flex items-start justify-between gap-4 text-[12px]">
                <span class="mt-[1px] shrink-0 font-medium text-gray-400">省市区域</span>
                <span class="text-right font-medium text-gray-700">{{ customerDisplayAddress(getEffectiveCustomer(opp)) }}</span>
              </div>
              <div class="flex items-start justify-between gap-4 text-[12px]">
                <span class="mt-[1px] shrink-0 font-medium text-gray-400">经销商</span>
                <div class="flex min-w-0 flex-col gap-0.5 text-right font-medium text-gray-700">
                  <span v-for="item in getIntegrators(opp.id)" :key="item.id"><span class="crm-scroll-x" style="--crm-scroll-width: 9rem" :title="item.name || '-'"><span class="crm-scroll-x__inner">{{ item.name || '-' }}</span></span></span>
                </div>
              </div>
            </div>
            <div class="mt-3.5 flex items-center justify-between border-t border-gray-50 pt-3.5">
              <div class="flex items-center gap-1.5 rounded-lg bg-gray-50/80 px-2 py-1 text-[12px] font-semibold text-gray-600">
                <div class="flex h-5 w-5 items-center justify-center rounded-full border border-gray-100 bg-white shadow-sm">
                  <User class="h-3 w-3 text-gray-400" />
                </div>
                {{ getEffective(opp).owner }}
              </div>
              <span class="rounded-full border px-2.5 py-1 text-[11px] font-bold tracking-wide" :class="getEffective(opp).orderType === '项目销售' ? 'border-orange-100 bg-orange-50 text-orange-600' : 'border-gray-200 bg-gray-50 text-gray-600'">{{ getEffective(opp).orderType }}</span>
            </div>
          </div>
        </div>
      </div>
    </div>

    <Teleport to="body">
      <div v-if="selectedOpp" class="fixed inset-0 z-50 flex justify-end">
        <div class="absolute inset-0 bg-black/20 transition-opacity" v-backdrop-dismiss="() => { cancelEdit(); selectedOpp = null }" />
        <div class="crm-drawer-slide-in relative flex h-full w-full flex-col bg-[#f8fafc] shadow-2xl md:w-1/2">
          <div class="z-10 flex shrink-0 flex-col gap-5 border-b border-gray-100 bg-white px-6 py-5 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
            <div class="flex items-start justify-between">
              <div class="flex items-center gap-3">
                <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-blue-100/50 bg-blue-50 shadow-sm">
                  <Target class="h-5 w-5 text-blue-600" />
                </div>
                <div>
                  <h2 class="line-clamp-1 text-[16px] font-bold leading-tight text-gray-900" :title="(isEditing && draft ? draft.name : getEffective(selectedOpp).name)">{{ (isEditing && draft ? draft.name : getEffective(selectedOpp).name) || '未命名商机' }}</h2>
                </div>
              </div>
              <div class="flex shrink-0 items-center gap-1">
                <button class="rounded-full p-2 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700" @click="toggleStar($event, selectedOpp.id)">
                  <Star class="h-6 w-6 transition-colors" :class="starredOpps.has(selectedOpp.id) ? 'fill-yellow-400 text-yellow-400' : 'text-gray-300 hover:text-gray-400'" />
                </button>
                <button class="-mr-2 rounded-full p-2 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700" @click="cancelEdit(); selectedOpp = null">
                  <X class="h-5 w-5" />
                </button>
              </div>
            </div>
            <div ref="drawerStageRail" class="overflow-x-auto pt-2" style="scrollbar-width:none">
              <div class="flex w-full items-center pb-1">
                <template v-for="(stage, i) in stageOrder" :key="stage">
                  <button :data-stage-button="stage" class="flex min-w-[46px] shrink-0 cursor-pointer items-center justify-center gap-1 rounded-lg px-2 py-1.5 text-center text-[12px] font-bold leading-none transition-all" :class="stage === '失败/放弃' ? (drawerStageValue() === stage ? 'bg-rose-500 text-white shadow-[0_4px_12px_rgba(244,63,94,0.3)] ring-2 ring-rose-100 ring-offset-2' : 'border border-gray-100 bg-gray-50 text-gray-400 hover:border-rose-100 hover:bg-rose-50 hover:text-rose-500') : (drawerStageValue() === stage ? 'bg-blue-600 text-white shadow-[0_4px_12px_rgba(37,99,235,0.3)] ring-2 ring-blue-100 ring-offset-2' : stageOrder.indexOf(drawerStageValue()) >= i && drawerStageValue() !== '失败/放弃' ? 'border border-blue-100 bg-blue-50 text-blue-600 hover:bg-blue-100' : failStageOverrides[selectedOpp.id] === stage ? 'bg-gray-700 text-white shadow-[0_4px_12px_rgba(55,65,81,0.3)] ring-2 ring-gray-200 ring-offset-2' : 'border border-gray-100 bg-gray-50 text-gray-400 hover:border-blue-100 hover:bg-blue-50 hover:text-blue-500')" :disabled="!canChangeOpportunityStage" @click="changeStage(stage)">
                    <X v-if="failStageOverrides[selectedOpp.id] === stage" class="mr-0.5 h-4 w-4 text-rose-300" />
                    <span class="flex flex-col items-center justify-center leading-[1.08]">
                      <span v-for="(line, lineIndex) in stageLabelLines(stage)" :key="`${line}-${lineIndex}`">{{ line }}</span>
                    </span>
                  </button>
                  <div v-if="i < stageOrder.length - 1" class="mx-1.5 h-[2px] min-w-[8px] flex-1 rounded-full transition-colors" :class="drawerStageValue() !== '失败/放弃' && i < stageOrder.indexOf(drawerStageValue()) ? 'bg-blue-400' : failStageOverrides[selectedOpp.id] && i < stageOrder.indexOf(failStageOverrides[selectedOpp.id]) ? 'bg-gray-300' : 'bg-gray-100'" />
                </template>
              </div>
            </div>
          </div>

          <div class="flex-1 space-y-6 overflow-y-auto p-6">
            <div class="grid grid-cols-2 gap-3 rounded-2xl border border-blue-100/50 bg-blue-50/30 p-4 shadow-sm">
              <div data-field="owner" class="flex min-h-[58px] items-center justify-between gap-4 rounded-xl border bg-white px-3 py-2.5 shadow-sm" :class="fieldErrors.has('owner') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                <div class="flex items-center gap-2" :class="fieldErrors.has('owner') ? 'text-red-500' : 'text-gray-500'">
                  <User class="h-4 w-4" />
                  <span class="text-[12px] font-medium">业务员<span class="ml-0.5 text-red-500">*</span></span>
                </div>
                <CrmSearchableSelect v-if="isEditing && draft" :model-value="draft.owner" :options="ownerEditOptions" class="w-36" :invalid="fieldErrors.has('owner')" search-placeholder="搜索业务员" aria-label="业务员" @change="updateDraft('owner', $event)" />
                <div v-else class="min-w-0 max-w-[13rem] truncate text-right text-[15px] font-semibold text-gray-800" :title="getEffective(selectedOpp).owner || '-'">{{ getEffective(selectedOpp).owner || '-' }}</div>
              </div>
              <div class="flex min-h-[58px] items-center justify-between gap-4 rounded-xl border border-gray-50 bg-white px-3 py-2.5 shadow-sm">
                <div class="flex items-center gap-2 text-gray-500">
                  <Building2 class="h-4 w-4" />
                  <span class="text-[12px] font-medium">所属部门</span>
                </div>
                <div class="min-w-0 max-w-[15rem] truncate text-right text-[15px] font-semibold text-gray-800" :title="departmentLabelForOpportunityDraft() || '-'">{{ departmentLabelForOpportunityDraft() || '-' }}</div>
              </div>
              <div data-field="name" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('name') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has('name') ? 'text-red-500' : 'text-gray-500'">项目名称<span class="ml-0.5 text-red-500">*</span></p>
                <input v-if="isEditing && draft" v-model="draft.name" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-medium shadow-sm outline-none transition-shadow focus:ring-2 focus:ring-blue-100" />
                <span v-else class="mt-1 truncate text-[14px] font-bold text-gray-800">{{ getEffective(selectedOpp).name }}</span>
              </div>
              <div data-field="probability" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('probability') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has('probability') ? 'text-red-500' : 'text-gray-500'">成功率<span class="ml-0.5 text-red-500">*</span></p>
                <CrmSearchableSelect v-if="isEditing && draft" v-model="draft.probability" :options="[0, 20, 40, 60, 80, 100].map(value => ({ value, label: `${value}%` }))" :clearable="false" search-placeholder="搜索成功率" aria-label="成功率" />
                <span v-else class="mt-1 font-mono text-[18px] font-extrabold tracking-tight text-blue-600">{{ getEffective(selectedOpp).probability }}%</span>
              </div>
              <div data-field="ourAmount" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('ourAmount') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has('ourAmount') ? 'text-red-500' : 'text-gray-500'">我方金额<span class="ml-0.5 text-red-500">*</span></p>
                <div v-if="isEditing && draft" class="flex items-center gap-1">
                  <span class="text-[14px] font-bold text-blue-600">¥</span>
                  <input v-model.number="draft.ourAmount" type="number" step="0.01" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 font-mono text-[16px] font-bold text-blue-600 shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                  <span class="text-[14px] font-bold text-blue-600">元</span>
                </div>
                <p v-else class="font-mono text-[18px] font-extrabold tracking-tight text-blue-600">¥{{ Number(getEffective(selectedOpp).ourAmount || 0).toFixed(2) }}元</p>
              </div>
              <div data-field="totalAmount" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('totalAmount') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has('totalAmount') ? 'text-red-500' : 'text-gray-500'">项目总金额<span class="ml-0.5 text-red-500">*</span></p>
                <div v-if="isEditing && draft" class="flex items-center gap-1">
                  <span class="text-[14px] font-bold text-gray-900">¥</span>
                  <input v-model.number="draft.totalAmount" type="number" step="0.01" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 font-mono text-[16px] font-bold text-gray-900 shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                  <span class="text-[14px] font-bold text-gray-900">元</span>
                </div>
                <p v-else class="font-mono text-[18px] font-extrabold tracking-tight text-gray-900">¥{{ Number(getEffective(selectedOpp).totalAmount || 0).toFixed(2) }}元</p>
              </div>
              <div data-field="projectTime" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('projectTime') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has('projectTime') ? 'text-red-500' : 'text-gray-500'">项目时间<span class="ml-0.5 text-red-500">*</span></p>
                <input v-if="isEditing && draft" v-model="draft.projectTime" type="month" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-bold text-blue-600 shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                <p v-else class="mt-1 text-[14px] font-bold text-blue-600">{{ getEffective(selectedOpp).projectTime?.replace('-', '年') }}月</p>
              </div>
              <div data-field="orderType" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('orderType') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                <p class="mb-2 text-[12px] font-medium" :class="fieldErrors.has('orderType') ? 'text-red-500' : 'text-gray-500'">订单类型<span class="ml-0.5 text-red-500">*</span></p>
                <CrmSearchableSelect v-if="isEditing && draft" v-model="draft.orderType" :options="['产品销售', '项目销售']" :clearable="false" search-placeholder="搜索订单类型" aria-label="订单类型" />
                <p v-else class="mt-1 text-[13px] font-bold text-blue-600">{{ getEffective(selectedOpp).orderType }}</p>
              </div>
              <div class="col-span-2 rounded-2xl border border-blue-100/50 bg-blue-50/30 p-4 shadow-sm">
                <h4 class="mb-3 flex items-center gap-1.5 text-[13px] font-bold text-gray-900"><Target class="h-4 w-4 text-blue-500" /> 项目情况</h4>
                <div class="grid grid-cols-2 gap-3">
                  <div v-for="field in [
                    ['purchaseNeed', '项目采购需求内容'],
                    ['classroomCount', '涉及教室间数'],
                    ['canParticipate', '我方可以参与产品'],
                    ['cannotParticipate', '不能参与产品及原因'],
                  ]" :key="field[0]" :data-field="field[0]" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has(field[0]) ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                    <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has(field[0]) ? 'text-red-500' : 'text-gray-500'">{{ field[1] }}<span class="ml-0.5 text-red-500">*</span></p>
                    <textarea v-if="isEditing && draft && field[0] !== 'classroomCount'" :value="draft[field[0]]" rows="2" class="w-full resize-none rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-medium leading-relaxed text-gray-700 shadow-sm outline-none focus:ring-2 focus:ring-blue-100" @input="updateDraft(field[0], $event.target.value)" />
                    <input v-else-if="isEditing && draft" v-model="draft.classroomCount" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-medium shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                    <p v-else class="mt-1 text-[13px] font-medium leading-relaxed text-gray-700">{{ getEffective(selectedOpp)[field[0]] }}</p>
                  </div>
                </div>
              </div>
            </div>

            <div>
              <h4 class="mb-3 flex items-center gap-1.5 text-[13px] font-bold text-gray-900"><Building2 class="h-4 w-4 text-blue-500" /> 客户与伙伴</h4>
              <div class="grid grid-cols-2 gap-3 rounded-2xl border border-gray-100 bg-gray-50/50 p-4 shadow-sm">
                <div data-field="customerName" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('customerName') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-100'">
                  <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has('customerName') ? 'text-red-500' : 'text-gray-500'">终端用户<span class="ml-0.5 text-red-500">*</span></p>
                  <div v-if="isEditing && draft" class="relative" data-opp-customer-picker>
                    <input
                      ref="oppCustomerSearchInput"
                      :value="oppCustomerFocused ? oppCustomerSearch : draft.customerName"
                      class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-bold text-gray-900 shadow-sm outline-none focus:ring-2 focus:ring-blue-100"
                      placeholder="搜索选择客户"
                      @focus="openOppCustomerPicker"
                      @input="oppCustomerSearch = $event.target.value"
                      @keydown="onOppCustomerKeydown"
                    />
                    <div v-if="oppCustomerFocused" data-keyboard-menu class="absolute left-0 right-0 top-full z-[120] mt-1 flex max-h-[252px] flex-col overflow-hidden rounded-xl border border-gray-200 bg-white shadow-lg">
                      <div data-keyboard-scroll class="flex-1 overflow-y-auto" style="scrollbar-width:none">
                        <button
                          v-if="canCreateOppCustomer"
                          type="button"
                          class="flex w-full items-center gap-2 border-b border-gray-100 px-3 py-2 text-left text-sm font-medium text-blue-600 transition-colors hover:bg-blue-50"
                          @mousedown.prevent
                          @click="requestCreateOppCustomer"
                        >
                          <Plus class="h-3.5 w-3.5 shrink-0" />
                          <span class="min-w-0 truncate">{{ oppCustomerCreateName ? `新增终端用户：${oppCustomerCreateName}` : '新增终端用户' }}</span>
                        </button>
                        <button
                          v-for="(customer, index) in oppCustomerSuggestions"
                          :key="customer.id"
                          data-keyboard-option
                          type="button"
                          class="w-full px-3 py-2 text-left text-sm transition-colors"
                          :class="oppCustomerActiveIndex === index ? 'bg-blue-50' : 'hover:bg-blue-50'"
                          @mousedown.prevent
                          @click="selectOppCustomer(customer)"
                        >
                          <div class="truncate font-medium text-gray-800">{{ customer.name }}</div>
                          <div class="truncate text-xs text-gray-400">{{ customerDisplayAddress(customer) }} · {{ customer.owner || '-' }}</div>
                        </button>
                        <div v-if="!oppCustomerSuggestions.length" class="px-4 py-3 text-center text-sm text-gray-400">无匹配客户</div>
                      </div>
                    </div>
                  </div>
                  <button v-else type="button" class="block max-w-full truncate text-left text-[13px] font-bold text-blue-600 transition-colors hover:text-blue-700 hover:underline disabled:cursor-default disabled:text-gray-900 disabled:no-underline" :disabled="!getEffectiveCustomer(selectedOpp)" @click="openOpportunityCustomerDetail(selectedOpp)">{{ getEffective(selectedOpp).customerName || selectedOpp.customerName || '-' }}</button>
                </div>
                <div class="rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">终端用户省市区域</p>
                  <p class="truncate text-[13px] font-bold text-gray-900">{{ isEditing && draft ? customerDisplayAddress(customerByDraft()) : customerDisplayAddress(getEffectiveCustomer(selectedOpp)) }}</p>
                </div>
                <div data-field="signingCustomerName" class="rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">签订单位</p>
                  <div v-if="isEditing && draft" class="relative" data-signing-customer-picker @mousedown.stop @click.stop>
                    <input
                      ref="signingCustomerSearchInput"
                      :value="signingCustomerFocused ? signingCustomerSearch : draft.signingCustomerName"
                      aria-label="签订单位"
                      class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 pr-8 text-[13px] font-bold text-gray-900 shadow-sm outline-none focus:ring-2 focus:ring-blue-100"
                      placeholder="搜索选择客户"
                      @focus="openSigningCustomerPicker"
                      @input="onSigningCustomerSearchInput($event.target.value)"
                      @keydown="onSigningCustomerKeydown"
                    />
                    <button v-if="draft.signingCustomerName" type="button" class="absolute right-1 top-1 rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700" title="清空签订单位" aria-label="清空签订单位" @mousedown.prevent @click="clearSigningCustomer"><X class="h-3.5 w-3.5" /></button>
                    <div v-if="signingCustomerFocused" data-keyboard-menu class="absolute left-0 right-0 top-full z-[120] mt-1 flex max-h-[252px] flex-col overflow-hidden rounded-xl border border-gray-200 bg-white shadow-lg" @wheel.stop>
                      <div data-keyboard-scroll class="flex-1 overflow-y-auto" style="scrollbar-width:none">
                        <button
                          v-if="canCreateSigningCustomer"
                          type="button"
                          class="flex w-full items-center gap-2 border-b border-gray-100 px-3 py-2 text-left text-sm font-medium text-blue-600 transition-colors hover:bg-blue-50"
                          @mousedown.prevent
                          @click="requestCreateSigningCustomer"
                        >
                          <Plus class="h-3.5 w-3.5 shrink-0" />
                          <span class="min-w-0 truncate">{{ signingCustomerCreateName ? `新增签订单位：${signingCustomerCreateName}` : '新增签订单位' }}</span>
                        </button>
                        <button
                          v-for="(customer, index) in signingCustomerSuggestions"
                          :key="customer.id"
                          data-keyboard-option
                          type="button"
                          class="w-full px-3 py-2 text-left text-sm transition-colors"
                          :class="signingCustomerActiveIndex === index ? 'bg-blue-50' : 'hover:bg-blue-50'"
                          @mousedown.prevent
                          @click="selectSigningCustomer(customer)"
                        >
                          <div class="truncate font-medium text-gray-800">{{ customer.name }}</div>
                          <div class="truncate text-xs text-gray-400">{{ customerDisplayAddress(customer) }} · {{ customer.owner || '-' }}</div>
                        </button>
                        <div v-if="!signingCustomerSuggestions.length" class="px-4 py-3 text-center text-sm text-gray-400">无匹配客户</div>
                      </div>
                    </div>
                  </div>
                  <button v-else type="button" class="block max-w-full truncate text-left text-[13px] font-bold text-blue-600 transition-colors hover:text-blue-700 hover:underline disabled:cursor-default disabled:text-gray-900 disabled:no-underline" :disabled="!opportunitySigningCustomerDisplayName(selectedOpp)" @click="openOpportunitySigningCustomerDetail(selectedOpp)">{{ opportunitySigningCustomerDisplayName(selectedOpp) || '-' }}</button>
                </div>
                <div class="rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">签订单位省市区域</p>
                  <p class="truncate text-[13px] font-bold text-gray-900">{{ isEditing && draft ? customerDisplayAddress(signingCustomerByDraft()) : customerDisplayAddress(getEffectiveSigningCustomer(selectedOpp)) }}</p>
                </div>
                <div class="col-span-2 rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <div class="mb-1.5 flex items-center justify-between">
                    <p class="text-[12px] font-medium text-gray-500">甲方关键人</p>
                    <span v-if="isEditing" class="text-[11px] text-gray-400">{{ draft?.customerId ? '单选联系人' : '请先选择客户' }}</span>
                  </div>
                  <template v-if="isEditing && draft">
                    <div class="crm-data-scroll cursor-grab overflow-auto rounded-lg border border-gray-200 bg-white active:cursor-grabbing" style="scrollbar-width:none" @mousedown="tableDragStart" @mousemove="tableDragMove" @mouseup="tableDragEnd" @mouseleave="tableDragEnd">
                      <table class="w-full min-w-[780px] table-fixed border-separate border-spacing-0 text-xs">
                        <colgroup>
                          <col style="width:56px;min-width:56px" />
                          <col style="width:140px;min-width:140px" />
                          <col style="width:160px;min-width:160px" />
                          <col style="width:170px;min-width:170px" />
                          <col style="width:130px;min-width:130px" />
                          <col style="width:124px;min-width:124px" />
                        </colgroup>
                        <thead class="bg-gray-50 text-gray-500">
                          <tr>
                            <th class="sticky left-0 z-20 border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-center font-medium shadow-[4px_0_12px_-5px_rgba(15,23,42,0.14)]">选中</th>
                            <th class="sticky left-[56px] z-20 border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-left font-medium shadow-[4px_0_12px_-5px_rgba(15,23,42,0.14)]">联系人</th>
                            <th class="border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-left font-medium">手机</th>
                            <th class="border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-left font-medium">微信</th>
                            <th class="border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-left font-medium">职位</th>
                            <th class="sticky right-0 z-20 border-b border-l border-gray-200 bg-gray-50 px-2 py-2 text-center font-medium shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.14)]">操作</th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr v-for="ct in oppContactRows" :key="ct.id" class="group hover:bg-blue-50">
                            <td class="sticky left-0 z-10 border-b border-r border-gray-200 bg-white px-2 py-2 text-center shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                              <button type="button" class="inline-flex h-4 w-4 items-center justify-center rounded-full border transition-colors" :class="oppContactEditor.selectedId === ct.id ? 'border-blue-500 bg-blue-500 text-white' : 'border-gray-300 bg-white text-transparent'" @click="selectOppContact(ct.id)">
                                <Check class="h-3 w-3" />
                              </button>
                            </td>
                            <td class="sticky left-[56px] z-10 border-b border-r border-gray-200 bg-white px-2 py-2 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                              <input v-if="oppContactEditor.editingId === ct.id" v-model="oppContactEditor.form.name" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="姓名" />
                              <span v-else class="font-medium text-gray-800">{{ ct.name || '-' }}</span>
                            </td>
                            <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                              <input v-if="oppContactEditor.editingId === ct.id" v-model="oppContactEditor.form.phone" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="手机号" />
                              <span v-else class="text-gray-600">{{ ct.phone || '-' }}</span>
                            </td>
                            <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                              <input v-if="oppContactEditor.editingId === ct.id" v-model="oppContactEditor.form.wechat" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="微信" />
                              <span v-else class="text-gray-600">{{ ct.wechat || '-' }}</span>
                            </td>
                            <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                              <input v-if="oppContactEditor.editingId === ct.id" v-model="oppContactEditor.form.position" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="职位" />
                              <span v-else class="text-gray-600">{{ ct.position || '-' }}</span>
                            </td>
                            <td class="sticky right-0 z-10 border-b border-l border-gray-200 bg-white px-2 py-2 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                              <div v-if="oppContactEditor.editingId === ct.id" class="flex justify-center gap-1">
                                <template v-if="oppContactEditor.confirmDeleteId === ct.id">
                                  <button class="rounded bg-red-50 p-1 text-red-600 hover:bg-red-100" title="确认删除" @click="deleteOppContact(ct.id)"><Check class="h-3.5 w-3.5" /></button>
                                  <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="oppContactEditor.confirmDeleteId = null"><X class="h-3.5 w-3.5" /></button>
                                </template>
                                <template v-else>
                                  <button class="rounded bg-green-50 p-1 text-green-600 hover:bg-green-100" title="保存" @click="saveOppContactEdit"><Check class="h-3.5 w-3.5" /></button>
                                  <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="cancelOppContactEdit"><X class="h-3.5 w-3.5" /></button>
                                  <button class="rounded p-1 text-red-500 hover:bg-red-50" title="删除" @click="oppContactEditor.confirmDeleteId = ct.id"><Trash2 class="h-3.5 w-3.5" /></button>
                                </template>
                              </div>
                              <button v-else-if="!oppContactEditor.newContact" class="mx-auto flex rounded bg-blue-50 p-1 text-blue-600 hover:bg-blue-100" title="编辑" @click="startOppContactEdit(ct)">
                                <Pencil class="h-3.5 w-3.5" />
                              </button>
                            </td>
                          </tr>
                          <tr v-if="oppContactEditor.newContact" class="bg-blue-50">
                            <td class="sticky left-0 z-10 border-b border-r border-blue-100 bg-blue-50 px-2 py-2 text-center text-blue-500 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)]"><Check class="mx-auto h-3.5 w-3.5" /></td>
                            <td class="sticky left-[56px] z-10 border-b border-r border-blue-100 bg-blue-50 px-2 py-2 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)]"><input v-model="oppContactEditor.newContact.name" autofocus class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="姓名" /></td>
                            <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="oppContactEditor.newContact.phone" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="手机号" /></td>
                            <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="oppContactEditor.newContact.wechat" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="微信" /></td>
                            <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="oppContactEditor.newContact.position" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="职位" /></td>
                            <td class="sticky right-0 z-10 border-b border-l border-blue-100 bg-blue-50 px-2 py-2 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)]">
                              <div class="flex justify-center gap-1">
                                <button class="rounded bg-green-50 p-1 text-green-600 hover:bg-green-100" title="保存" @click="saveNewOppContact"><Check class="h-3.5 w-3.5" /></button>
                                <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="oppContactEditor.newContact = null"><X class="h-3.5 w-3.5" /></button>
                              </div>
                            </td>
                          </tr>
                          <tr v-else-if="draft.customerId && !oppContactEditor.editingId" class="cursor-pointer border-t border-dashed border-gray-200 hover:bg-blue-50/40" @click="startNewOppContact">
                            <td colspan="6" class="px-3 py-2 text-center text-xs font-medium text-blue-600">
                              <span class="inline-flex items-center gap-1.5"><Plus class="h-3.5 w-3.5" /> 新增联系人</span>
                            </td>
                          </tr>
                          <tr v-if="!draft.customerId">
                            <td colspan="6" class="px-3 py-5 text-center text-xs text-gray-400">选择客户后显示联系人</td>
                          </tr>
                          <tr v-else-if="!oppContactRows.length && !oppContactEditor.newContact">
                            <td colspan="6" class="px-3 py-5 text-center text-xs text-gray-400">暂无联系人，可新增</td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </template>
                  <p v-else class="truncate text-[13px] font-bold text-gray-900">{{ getEffective(selectedOpp).keyPerson || '-' }}</p>
                </div>
                <div class="col-span-2 rounded-2xl border border-gray-100 bg-white p-4 shadow-sm">
                  <div class="mb-3 flex items-center gap-2"><div class="h-3.5 w-1 rounded-full bg-blue-500" /><h4 class="text-[12px] font-semibold uppercase tracking-wide text-gray-800">经销商</h4></div>
                  <div class="crm-data-scroll cursor-grab overflow-visible rounded-xl border border-gray-100/80 active:cursor-grabbing" style="scrollbar-width:none" @mousedown="tableDragStart" @mousemove="tableDragMove" @mouseup="tableDragEnd" @mouseleave="tableDragEnd">
                    <table class="w-full select-none text-sm">
                      <thead class="bg-gray-50/80">
                        <tr class="border-b border-gray-100 text-xs text-gray-500">
                          <th class="px-3 py-2.5 text-left font-medium">名称</th>
                          <th class="px-3 py-2.5 text-left font-medium">渠道能力</th>
                          <th class="px-3 py-2.5 text-left font-medium">是否认可报价</th>
                          <th class="px-3 py-2.5 text-left font-medium">是否投我们产品</th>
                          <th class="w-24 px-3 py-2.5 text-left font-medium">操作</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-for="row in getIntegrators(selectedOpp.id)" :key="row.id" class="border-b border-gray-50 text-gray-800 transition-colors last:border-0 hover:bg-blue-50/30">
                          <td class="whitespace-nowrap px-3 py-2.5">
                            <input
                              v-if="editingIntegratorId === row.id"
                              :value="row.name"
                              class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100"
                              placeholder="请输入经销商名称"
                              @input="updateIntegrator(selectedOpp.id, row.id, 'name', $event.target.value)"
                            />
                            <span v-else class="block font-medium text-gray-800" :title="row.name">{{ row.name || '-' }}</span>
                          </td>
                          <td class="px-3 py-2.5"><CrmSearchableSelect v-if="editingIntegratorId === row.id" :model-value="row.ability" :options="['较强', '一般', '较弱']" :clearable="false" aria-label="经销商能力" @change="updateIntegrator(selectedOpp.id, row.id, 'ability', $event)" /><span v-else class="inline-flex items-center rounded-md bg-gray-50 px-2 py-0.5 text-xs text-gray-600">{{ row.ability }}</span></td>
                          <td class="px-3 py-2.5"><CrmSearchableSelect v-if="editingIntegratorId === row.id" :model-value="row.accept" :options="['是', '否']" :clearable="false" aria-label="经销商接受情况" @change="updateIntegrator(selectedOpp.id, row.id, 'accept', $event)" /><span v-else class="inline-flex items-center rounded-md px-2 py-0.5 text-xs" :class="row.accept === '是' ? 'bg-green-50 text-green-600' : 'bg-red-50 text-red-600'">{{ row.accept }}</span></td>
                          <td class="px-3 py-2.5"><CrmSearchableSelect v-if="editingIntegratorId === row.id" :model-value="row.vote" :options="['是', '否']" :clearable="false" aria-label="经销商认投情况" @change="updateIntegrator(selectedOpp.id, row.id, 'vote', $event)" /><span v-else class="inline-flex items-center rounded-md px-2 py-0.5 text-xs" :class="row.vote === '是' ? 'bg-green-50 text-green-600' : 'bg-red-50 text-red-600'">{{ row.vote }}</span></td>
                          <td class="px-3 py-2.5">
                            <div v-if="editingIntegratorId === row.id" class="flex items-center gap-1.5">
                              <button class="shrink-0 rounded-md bg-green-50 p-1.5 text-green-600 transition-colors hover:bg-green-100" @click="editingIntegratorId = null; closeIntegratorPicker()"><Check class="h-3.5 w-3.5" /></button>
                              <button class="shrink-0 rounded-md p-1.5 text-red-500 transition-colors hover:bg-red-50 hover:text-red-600" @click="deleteIntegrator(selectedOpp.id, row.id)"><Trash2 class="h-3.5 w-3.5" /></button>
                            </div>
                            <button v-else class="shrink-0 rounded-md bg-blue-50/50 p-1.5 text-blue-600 transition-colors hover:bg-blue-100" @click="editingIntegratorId = row.id"><Pencil class="h-3.5 w-3.5" /></button>
                          </td>
                        </tr>
                        <tr v-if="!editingIntegratorId" class="group cursor-pointer border-t border-dashed border-gray-200 transition-colors hover:bg-blue-50/40" @click="addIntegrator(selectedOpp.id)">
                          <td colspan="5" class="px-3 py-2.5"><div class="flex items-center justify-center gap-2 text-gray-400 transition-colors group-hover:text-blue-600"><div class="rounded-full bg-gray-100 p-1 transition-colors group-hover:bg-blue-100"><Plus class="h-3.5 w-3.5" /></div><span class="text-sm font-medium">添加经销商</span></div></td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>

                <div class="col-span-2 rounded-2xl border border-gray-100 bg-white p-4 shadow-sm">
                  <div class="mb-3 flex items-center gap-2"><div class="h-3.5 w-1 rounded-full bg-blue-500" /><h4 class="text-[12px] font-semibold uppercase tracking-wide text-gray-800">竞品情况</h4></div>
                  <div class="crm-data-scroll cursor-grab overflow-auto rounded-xl border border-gray-100/80 active:cursor-grabbing" style="scrollbar-width:none" @mousedown="tableDragStart" @mousemove="tableDragMove" @mouseup="tableDragEnd" @mouseleave="tableDragEnd">
                    <table class="w-full select-none text-sm">
                      <thead class="bg-gray-50/80">
                        <tr class="border-b border-gray-100 text-xs text-gray-500"><th class="px-3 py-2.5 text-left font-medium">竞品厂商</th><th class="px-3 py-2.5 text-left font-medium">竞品跟进情况及价格</th><th class="w-24 px-3 py-2.5 text-left font-medium">操作</th></tr>
                      </thead>
                      <tbody>
                        <tr v-for="row in getCompetitors(selectedOpp.id)" :key="row.id" class="border-b border-gray-50 text-gray-800 transition-colors last:border-0 hover:bg-blue-50/30">
                          <td class="whitespace-nowrap px-3 py-2.5"><input v-if="editingCompetitorId === row.id" :value="row.vendor" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" @input="updateCompetitor(selectedOpp.id, row.id, 'vendor', $event.target.value)" /><span v-else class="font-medium"><span class="crm-scroll-x" style="--crm-scroll-width: 10rem" :title="row.vendor"><span class="crm-scroll-x__inner">{{ row.vendor }}</span></span></span></td>
                          <td class="whitespace-nowrap px-3 py-2.5"><input v-if="editingCompetitorId === row.id" :value="row.detail" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" @input="updateCompetitor(selectedOpp.id, row.id, 'detail', $event.target.value)" /><span v-else class="text-gray-600"><span class="crm-scroll-x" style="--crm-scroll-width: 16rem" :title="row.detail"><span class="crm-scroll-x__inner">{{ row.detail }}</span></span></span></td>
                          <td class="px-3 py-2.5">
                            <div v-if="editingCompetitorId === row.id" class="flex items-center gap-1.5">
                              <button class="shrink-0 rounded-md bg-green-50 p-1.5 text-green-600 transition-colors hover:bg-green-100" @click="editingCompetitorId = null"><Check class="h-3.5 w-3.5" /></button>
                              <button class="shrink-0 rounded-md p-1.5 text-red-500 transition-colors hover:bg-red-50 hover:text-red-600" @click="deleteCompetitor(selectedOpp.id, row.id)"><Trash2 class="h-3.5 w-3.5" /></button>
                            </div>
                            <button v-else class="shrink-0 rounded-md bg-blue-50/50 p-1.5 text-blue-600 transition-colors hover:bg-blue-100" @click="editingCompetitorId = row.id"><Pencil class="h-3.5 w-3.5" /></button>
                          </td>
                        </tr>
                        <tr v-if="!editingCompetitorId" class="group cursor-pointer border-t border-dashed border-gray-200 transition-colors hover:bg-blue-50/40" @click="addCompetitor(selectedOpp.id)">
                          <td colspan="3" class="px-3 py-2.5"><div class="flex items-center justify-center gap-2 text-gray-400 transition-colors group-hover:text-blue-600"><div class="rounded-full bg-gray-100 p-1 transition-colors group-hover:bg-blue-100"><Plus class="h-3.5 w-3.5" /></div><span class="text-sm font-medium">添加竞品</span></div></td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>

                <div v-if="selectedDealer" class="rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">相关经销商</p>
                  <p class="truncate text-[13px] font-bold text-gray-900" :title="selectedDealer.name">{{ selectedDealer.name }}</p>
                </div>
              </div>
            </div>

            <div class="h-4" />
          </div>

          <div class="z-10 flex shrink-0 justify-center gap-2 border-t border-gray-100 bg-white px-4 py-2 shadow-[0_-4px_20px_-8px_rgba(0,0,0,0.05)]">
            <template v-if="isEditing">
              <button class="rounded-lg bg-blue-600 px-6 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 hover:shadow-[0_4px_12px_rgba(37,99,235,0.2)]" @click="validateAndSave">保存</button>
              <button class="rounded-lg bg-gray-100 px-6 py-1.5 text-[13px] font-bold text-gray-600 transition-all hover:bg-gray-200" @click="cancelEdit">取消</button>
            </template>
            <button v-else class="rounded-lg bg-blue-600 px-6 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 hover:shadow-[0_4px_12px_rgba(37,99,235,0.2)]" @click="startEdit">编辑</button>
          </div>
        </div>
      </div>
    </Teleport>

    <CrmCustomerManagement
      drawer-only
      sub-page="crm-customer-list"
      :detail-target="customerDetailTarget"
      :create-request="customerCreateRequest"
      :external-customers="customers"
      @customer-created="handleOpportunityCustomerCreated"
      @close="customerDetailTarget = null; customerCreateRequest = null"
    />

    <Teleport to="body">
      <div v-if="pendingStage === '失败/放弃' && selectedOpp" class="fixed inset-0 z-[60] flex items-center justify-center p-4">
        <div class="absolute inset-0 bg-black/40 backdrop-blur-sm transition-opacity" v-backdrop-dismiss="closeStageModal" />
        <div class="relative flex w-full max-w-md flex-col gap-4 rounded-2xl bg-white p-6 shadow-xl">
          <div class="flex items-center justify-between">
            <h3 class="text-lg font-bold text-gray-900">{{ pendingStage === '失败/放弃' ? '填写失败/放弃原因' : `切换阶段至「${pendingStage}」` }}</h3>
            <button class="text-gray-400 hover:text-gray-700" @click="closeStageModal"><X class="h-5 w-5" /></button>
          </div>
          <div class="text-[12px] text-gray-500">
            当前阶段：<span class="font-bold text-gray-700">{{ drawerStageValue() }}</span>
            <span class="mx-1.5 text-gray-300">→</span>
            <span class="font-bold" :class="pendingStage === '失败/放弃' ? 'text-rose-600' : 'text-blue-600'">{{ pendingStage }}</span>
          </div>
          <div>
            <label class="mb-2 block text-[13px] font-medium text-gray-700">{{ pendingStage === '失败/放弃' ? '原因说明' : '切换理由' }}</label>
            <textarea v-model="stageReason" autofocus class="h-32 w-full resize-none rounded-xl border border-gray-200 bg-gray-50 p-3 text-[13px] text-gray-800 shadow-sm outline-none transition-all focus:bg-white focus:ring-2" :class="pendingStage === '失败/放弃' ? 'focus:border-rose-400 focus:ring-rose-100' : 'focus:border-blue-400 focus:ring-blue-100'" :placeholder="pendingStage === '失败/放弃' ? '请详细描述失败或放弃的原因...' : `请填写切换到「${pendingStage}」的理由...`" />
          </div>
          <div class="mt-2 flex justify-end gap-3">
            <button class="rounded-xl border border-gray-200 bg-white px-5 py-2.5 text-[13px] font-bold text-gray-600 shadow-sm transition-colors hover:bg-gray-50" @click="closeStageModal">取消</button>
            <button class="rounded-xl px-5 py-2.5 text-[13px] font-bold text-white shadow-sm transition-all hover:-translate-y-0.5 disabled:cursor-not-allowed disabled:opacity-50" :class="pendingStage === '失败/放弃' ? 'bg-rose-500 hover:bg-rose-600 shadow-[0_4px_12px_rgba(244,63,94,0.3)]' : 'bg-blue-600 hover:bg-blue-700 shadow-[0_4px_12px_rgba(37,99,235,0.3)]'" :disabled="!stageReason.trim()" @click="confirmStageChange">
              {{ pendingStage === '失败/放弃' ? '确认放弃' : '确认切换' }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <Teleport to="body">
      <div v-if="deltaDrawerStage" class="fixed inset-0 z-[100] flex justify-end">
        <div class="absolute inset-0 bg-black/20 transition-opacity" v-backdrop-dismiss="() => { deltaDrawerStage = null }" />
        <div class="crm-drawer-slide-in relative flex h-full w-full flex-col bg-[#f8fafc] shadow-2xl md:w-1/2">
          <div class="flex shrink-0 items-center justify-between border-b border-gray-100 bg-white px-6 py-5">
            <div>
              <h3 class="flex items-center gap-2 text-lg font-bold text-gray-900">
                <Calendar class="h-5 w-5 text-blue-500" />
                「{{ deltaDrawerStage }}」阶段金额变化详情
              </h3>
              <p class="mt-1 text-sm text-gray-500">
                近7天变化总计：<span class="font-bold" :class="(stageDelta7d[deltaDrawerStage] || 0) >= 0 ? 'text-emerald-600' : 'text-red-600'">{{ (stageDelta7d[deltaDrawerStage] || 0) > 0 ? '+' : '' }}{{ (stageDelta7d[deltaDrawerStage] || 0).toFixed(1) }}万</span>
              </p>
            </div>
            <button class="rounded-full p-2 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700" @click="deltaDrawerStage = null"><X class="h-5 w-5" /></button>
          </div>
          <div class="flex-1 overflow-y-auto p-6 sm:p-8">
            <div class="relative ml-2 border-l-[2px] border-blue-100/60 pl-6">
              <div v-for="group in deltaDateGroups" :key="group.date" class="group/timeline relative pb-6 last:pb-2">
                <div class="absolute -left-[30px] top-3.5 h-3.5 w-3.5 rounded-full border-[3px] border-white shadow-[0_0_0_2px_rgba(255,255,255,1)] transition-transform duration-300 group-hover/timeline:scale-110" :class="group.totalDiff >= 0 ? 'bg-blue-500' : 'bg-slate-300'" />
                <div class="mb-3 flex flex-col justify-between gap-2 rounded-[14px] border border-slate-100 bg-white px-4 py-2.5 shadow-sm transition-all hover:border-blue-200 hover:shadow-md sm:flex-row sm:items-center">
                  <div class="flex items-center gap-2.5">
                    <div class="flex h-7 w-7 items-center justify-center rounded-full border border-blue-100/50 bg-blue-50 shadow-inner">
                      <Calendar class="h-3.5 w-3.5 text-blue-500" />
                    </div>
                    <span class="text-[14px] font-bold tracking-wide text-slate-800">{{ group.date }}</span>
                  </div>
                  <div class="flex items-center gap-1.5 rounded-full border px-3 py-1 shadow-sm" :class="group.totalDiff >= 0 ? 'border-emerald-100 bg-emerald-50/80 text-emerald-600' : 'border-rose-100 bg-rose-50/80 text-rose-600'">
                    <span class="mr-1 text-[11px] font-medium opacity-80">当日净变</span>
                    <ArrowUpRight v-if="group.totalDiff >= 0" class="h-3 w-3" />
                    <ArrowDownRight v-else class="h-3 w-3" />
                    <span class="font-mono text-[13px] font-bold">{{ group.totalDiff >= 0 ? '+' : '' }}{{ group.totalDiff.toFixed(1) }}万</span>
                  </div>
                </div>
                <div class="relative ml-2 mt-2 space-y-2">
                  <div class="absolute bottom-4 left-[7px] top-4 -z-10 w-[2px] rounded-full bg-slate-100/80" />
                  <div v-for="(item, i) in group.items" :key="i" class="group/card relative ml-[24px] flex items-center gap-4 rounded-[12px] border border-slate-100 bg-white px-4 py-2.5 shadow-[0_1px_3px_-2px_rgba(0,0,0,0.05)] transition-all duration-200 hover:border-blue-200 hover:shadow-md hover:ring-[2px] hover:ring-blue-50">
                    <div class="absolute -left-[21px] top-1/2 z-10 h-2.5 w-2.5 -translate-y-1/2 rounded-full border-[2px] border-white bg-slate-200 shadow-sm transition-all duration-300 group-hover/card:scale-125 group-hover/card:bg-blue-500" />
                    <div class="flex w-[240px] shrink-0 items-center gap-2.5">
                      <div class="h-1.5 w-1.5 shrink-0 rounded-full bg-blue-400 opacity-80" />
                      <div class="truncate text-[13px] font-bold text-slate-800" :title="item.name">{{ item.name }}</div>
                      <div class="flex shrink-0 items-center gap-1 rounded-full border border-slate-100 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                        <User class="h-3 w-3 text-blue-500" />{{ item.owner }}
                      </div>
                    </div>
                    <div class="flex min-w-0 flex-1 items-center border-l border-slate-100 pl-4">
                      <template v-if="item.text.includes('->')">
                        <div class="flex min-w-0 items-center gap-1.5">
                          <span class="max-w-[140px] truncate rounded-full border border-slate-200 bg-white px-2.5 py-0.5 text-[12px] font-medium text-slate-500">{{ item.text.split('->')[0].trim() }}</span>
                          <span class="shrink-0 text-[12px] font-bold text-slate-300">→</span>
                          <span class="max-w-[140px] truncate rounded-full border border-blue-200 bg-blue-50 px-2.5 py-0.5 text-[12px] font-bold text-blue-600">{{ item.text.split('->')[1].trim() }}</span>
                        </div>
                      </template>
                      <span v-else class="max-w-[300px] truncate rounded-full border border-slate-100 bg-slate-50 px-3 py-0.5 text-[12px] font-medium text-slate-600">{{ item.text }}</span>
                    </div>
                    <div class="w-[80px] shrink-0 text-right font-mono text-[14px] font-bold tracking-tight" :class="item.diff.startsWith('+') ? 'text-emerald-500' : 'text-rose-500'">{{ item.diff }}</div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
