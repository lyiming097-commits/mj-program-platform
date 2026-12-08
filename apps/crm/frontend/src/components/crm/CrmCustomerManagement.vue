<script setup>
import { matchesRegion, regionOptions, useRegionDirectory, regionDirectory } from './region-directory.js';
useRegionDirectory();
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import VChart from 'vue-echarts';
import { use, registerMap } from 'echarts/core';
import { MapChart } from 'echarts/charts';
import { TooltipComponent, VisualMapComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import {
  Building,
  Calendar,
  Check,
  ChevronDown,
  ChevronLeft,
  DollarSign,
  FileText,
  Navigation,
  Pencil,
  Phone,
  Save,
  Search,
  Trash2,
  TrendingUp,
  UserPlus,
  Users,
  X,
  XCircle,
} from '@lucide/vue';
import {
  cities,
  customers,
  customerContacts,
  departments,
  opportunities,
  opportunityStages,
  owners,
  provinces,
  salespeople,
} from './mock-data.js';
import CrmOpportunityFunnel from './CrmCustomerLocalOpportunityFunnel.vue';
import CrmVisitTable from './CrmCustomerLocalVisitTable.vue';
import CrmVisitDetailDrawer from './CrmCustomerLocalVisitDetailDrawer.vue';
import { keepKeyboardHighlightVisible, resetKeyboardMenuScroll } from './keyboard-scroll.js';
import { loadCrmEmployeeDirectory, loadCrmState, saveCustomer, saveCustomerContacts } from './crm-api.js';
import { loadLoginSession } from '@/session';
import { GLOBAL_FILTER_DISMISS_EVENT } from '@/router-lite';
import {
  visitList,
  deletedVisitIds,
  setVisits,
  updateVisit,
  deleteVisit,
  restoreVisit,
} from './visit-state.js';
import chinaGeoJson from './data/china.json';

use([MapChart, TooltipComponent, VisualMapComponent, CanvasRenderer]);

const props = defineProps({
  subPage: String,
  detailTarget: {
    type: Object,
    default: null,
  },
  drawerOnly: {
    type: Boolean,
    default: false,
  },
  externalCustomers: {
    type: Array,
    default: null,
  },
  createRequest: {
    type: Object,
    default: null,
  },
});
const emit = defineEmits(['detail-target-consumed', 'customer-created']);

const channelLevels = ['全部', 'A类客户', 'B类客户', 'C类客户', '未定级'];
const pageSize = 20;
const session = ref(loadLoginSession() || {});

const emptyCustomerForm = () => ({
  name: '',
  level: '',
  province: '',
  city: '',
  address: '',
  remark: '',
  owner: '',
  department: '',
  participants: [],
  contact: '',
  phone: '',
  wechat: '',
  position: '',
});

const filterDept = ref('');
const filterOwner = ref('');
const filterName = ref('');
const listProvince = ref('');
const listCity = ref('');
const filterLevel = ref('');
const listSearch = ref('');
const listPage = ref(1);

const customerRecords = ref([...(Array.isArray(props.externalCustomers) ? props.externalCustomers : [])]);
const crmLoading = ref(false);
const crmError = ref('');
const customerSaveError = ref('');
const crmEmployees = ref([]);
const crmDirectoryLoading = ref(false);
const selectedCustomer = ref(null);
const isCreatingCustomer = ref(false);
const externalCreateActive = ref(false);
const drawerTab = ref('basic');
const editing = ref(false);
const closeConfirmOpen = ref(false);
const customerEditSnapshot = ref(null);
const form = reactive({});
const newContact = ref(null);
const editingContactId = ref(null);
const contactForm = reactive({ name: '', phone: '', wechat: '', position: '' });
const confirmDeleteId = ref(null);
const visitDetail = ref(null);

const vFilterYear = ref(String(new Date().getFullYear()));
const vFilterMonth = ref('all');
const vFilterDay = ref('all');
const vFilterDept = ref('all');
const vVisitorSearch = ref('');

const mapLevel = ref('全部');
const mapDept = ref('');
const mapOwner = ref('');
const mapMetric = ref('客户数量');
const selectedProvince = ref(null);
const selectedCity = ref(null);
const mapLoaded = ref(false);
const mapError = ref(false);
const drawerCustomerFromMap = ref(null);
const mapPage = ref(1);
const draftCustomerId = ref('');
const minMapScale = 125;
const maxMapScale = 720;
const mapScale = ref(minMapScale);
const mapCenter = reactive({ x: 50, y: 50 });
const mapViewportRef = ref(null);
const mapViewportSize = reactive({ width: 1600, height: 760 });
const mapDrag = reactive({
  pending: false,
  active: false,
  moved: false,
  startX: 0,
  startY: 0,
  originX: 50,
  originY: 50,
  width: 1,
  height: 1,
  timer: null,
});
const mapMetricOptions = ['客户数量', '商机金额', '成交金额'];

function updateMapViewportSize(el = mapViewportRef.value) {
  const rect = el?.getBoundingClientRect?.();
  if (!rect) return;
  mapViewportSize.width = Math.max(1, rect.width);
  mapViewportSize.height = Math.max(1, rect.height);
}

const dropdowns = reactive({});
const filterSearchTerms = reactive({});
const filterActiveIndex = reactive({});
const filterRefs = {};
const customerFilterSearchInput = ref(null);
const ownerFilterSearchInput = ref(null);
const mapOwnerFilterSearchInput = ref(null);
const provinceFilterSearchInput = ref(null);
const cityFilterSearchInput = ref(null);
const formOwnerSearchInput = ref(null);
const formProvinceSearchInput = ref(null);
const formCitySearchInput = ref(null);
const participantPickerRef = ref(null);
const participantSearchInput = ref(null);
const participantSearch = ref('');
const participantPickerOpen = ref(false);
const participantActiveIndex = ref(0);

function normalizeLevel(level) {
  if (!level) return '';
  return level === 'S' || level === 'A' ? 'A类客户' : level === 'B' ? 'B类客户' : level === 'C' ? 'C类客户' : '未定级';
}

function toMapName(full) {
  return String(full || '').replace(/(省|市|自治区|特别行政区|壮族|回族|维吾尔)/g, '').trim();
}

function moneyWan(amount, digits = 1) {
  return `¥${((amount || 0) / 10000).toFixed(digits)}万`;
}

function levelClass(level) {
  const lv = normalizeLevel(level);
  if (lv === 'A类客户') return 'bg-red-50 text-red-600';
  if (lv === 'B类客户') return 'bg-orange-50 text-orange-600';
  return 'bg-gray-100 text-gray-600';
}

const levelBubbleColors = {
  'A类客户': 'bg-red-50 text-red-600 border-red-200',
  'B类客户': 'bg-orange-50 text-orange-600 border-orange-200',
  'C类客户': 'bg-gray-50 text-gray-600 border-gray-200',
};

function customerParticipants(c) {
  if (Array.isArray(c.participants) && c.participants.length) return c.participants;
  if (!c.owner) return [];
  if (crmEmployees.value.length) return [c.owner];
  const base = c.owner;
  const idNum = Number(c.id?.replace(/\D/g, '') || 0);
  return [...new Set([
    base,
    owners[(idNum + 1) % owners.length],
    owners[(idNum + 3) % owners.length],
  ].filter(Boolean))].slice(0, 3);
}

function normalizeCrmEmployee(item) {
  const userId = String(item.userId || '').trim();
  const departments = Array.isArray(item.departments) ? item.departments : [];
  return {
    userId,
    name: item.rawName || item.name || userId,
    displayName: item.name || item.rawName || userId,
    avatarUrl: item.avatarUrl || '',
    departments: departments.map(department => ({
      id: String(department.deptId ?? department.id ?? '').trim(),
      name: department.name || String(department.deptId ?? department.id ?? '').trim(),
    })).filter(department => department.id || department.name),
  };
}

async function loadCrmDirectory() {
  crmDirectoryLoading.value = true;
  try {
    const data = await loadCrmEmployeeDirectory();
    crmEmployees.value = (data.items || []).map(normalizeCrmEmployee).filter(employee => employee.userId && employee.name);
  } catch (error) {
    crmError.value = error?.message || 'CRM 人员目录加载失败';
  } finally {
    crmDirectoryLoading.value = false;
  }
}

function employeeLabel(employee) {
  if (!employee) return '';
  return employee.name || employee.displayName || employee.userId || '';
}

function findEmployeeByName(name) {
  const normalizedName = String(name || '').trim();
  if (!normalizedName) return null;
  return crmEmployees.value.find(employee => employee.name === normalizedName || employee.displayName === normalizedName) || null;
}

function findCurrentEmployee() {
  const userId = String(session.value?.userId || '').trim();
  if (!userId) return null;
  return crmEmployees.value.find(employee => employee.userId === userId) || null;
}

function employeeDepartmentsByName(name) {
  return findEmployeeByName(name)?.departments || [];
}

function customerDepartmentNames(customer) {
  if (!customer) return [];
  const departments = Array.isArray(customer.departments) ? customer.departments : [];
  const names = departments
    .map(department => String(department?.name || department?.department || department || '').trim())
    .filter(Boolean);
  if (names.length) return [...new Set(names)];
  const ownerDepartments = employeeDepartmentsByName(customer.owner);
  if (ownerDepartments.length) return [...new Set(ownerDepartments.map(department => department.name).filter(Boolean))];
  return String(customer.department || '').trim() ? [String(customer.department || '').trim()] : [];
}

function customerDepartmentLabel(customer) {
  const names = customerDepartmentNames(customer);
  return names.length ? names.join(' / ') : '';
}

function formDepartmentLabel() {
  const names = employeeDepartmentsByName(form.owner).map(department => department.name).filter(Boolean);
  if (names.length) return [...new Set(names)].join(' / ');
  return String(form.department || '').trim();
}

function normalizeParticipantNames(names = []) {
  const validNames = new Set(participantOptions.value);
  return [...new Set((Array.isArray(names) ? names : []).filter(name => validNames.has(name)))];
}

function setOwner(employee) {
  const nextOwner = employeeLabel(employee);
  form.owner = nextOwner;
  form.department = (employee?.departments || []).map(department => department.name).filter(Boolean).join(' / ');
}

const participantOptions = computed(() => crmEmployees.value.map(employee => employee.name).filter(Boolean));

const participantSuggestions = computed(() => {
  const q = participantSearch.value.trim().toLowerCase();
  const selected = new Set(form.participants || []);
  return crmEmployees.value
    .filter(employee => !selected.has(employee.name))
    .filter(employee => !q || employee.name.toLowerCase().includes(q) || employee.userId.toLowerCase().includes(q));
});

const participantKeyboardOptions = computed(() => {
  return participantSuggestions.value.map(employee => ({ value: employee.name, isNew: false }));
});

const editCityOptions = computed(() => cities[form.province] || []);
const ownerEmployeeOptions = computed(() => crmEmployees.value);
const selectedOwnerDepartments = computed(() => employeeDepartmentsByName(form.owner));
const formOwnerOptions = computed(() => ownerEmployeeOptions.value.map(employee => ({ value: employee.name, label: employee.name })));
const formProvinceOptions = computed(() => regionOptions());
const formCityOptions = computed(() => editCityOptions.value.map(value => ({ value, label: value })));
const isCustomerInfoComplete = computed(() => {
  const requiredValues = [
    form.name,
    form.level,
    form.province,
    form.city,
    form.address,
    form.remark,
  ];
  return requiredValues.every(value => String(value || '').trim());
});

function enrichedCustomer(c) {
  const custOpps = opportunities.filter(o => o.customerId === c.id);
  const wonAmount = custOpps.filter(o => o.stage === '已签合同').reduce((sum, o) => sum + Number(o.ourAmount ?? o.amount ?? 0), 0);
  const year = String(new Date().getFullYear());
  const wonThisYear = custOpps
    .filter(o => o.stage === '已签合同' && o.expectedCloseDate?.startsWith(year))
    .reduce((sum, o) => sum + Number(o.ourAmount ?? o.amount ?? 0), 0);
  return {
    ...c,
    owner: c.owner || '',
    department: customerDepartmentLabel(c),
    departments: Array.isArray(c.departments) ? c.departments : [],
    participants: normalizeParticipantNames(customerParticipants(c)),
    oppCount: custOpps.length,
    oppAmount: custOpps.reduce((sum, o) => sum + Number(o.ourAmount ?? o.amount ?? 0), 0),
    wonAmount,
    wonThisYear,
    lastActivity: c.lastVisitDate || c.lastFollowTime,
  };
}

async function loadCrmData() {
  if (Array.isArray(props.externalCustomers)) return;
  crmLoading.value = true;
  crmError.value = '';
  try {
    const state = await loadCrmState();
    customerRecords.value = [...state.customers];
    setVisits(state.visits);
  } catch (error) {
    crmError.value = error?.message || 'CRM 数据加载失败';
  } finally {
    crmLoading.value = false;
  }
}

onMounted(loadCrmData);
onMounted(loadCrmDirectory);

const enrichedCustomers = computed(() => customerRecords.value.map(enrichedCustomer));

const independentFilteredCustomers = computed(() => {
  const name = filterName.value.trim().toLowerCase();
  return enrichedCustomers.value.filter(r => {
    if (filterDept.value && !customerDepartmentNames(r).includes(filterDept.value)) return false;
    if (filterOwner.value && r.owner !== filterOwner.value) return false;
    if (listProvince.value && r.province !== listProvince.value) return false;
    if (listCity.value && r.city !== listCity.value) return false;
    if (filterLevel.value && normalizeLevel(r.level) !== filterLevel.value) return false;
    if (name && !r.name.toLowerCase().includes(name)) return false;
    return true;
  });
});

const listFilteredCustomers = computed(() => {
  const search = listSearch.value.trim().toLowerCase();
  if (!search) return independentFilteredCustomers.value;
  return independentFilteredCustomers.value.filter(r =>
    r.name.toLowerCase().includes(search) ||
    r.owner.toLowerCase().includes(search) ||
    String(r.name || '').toLowerCase().includes(search),
  );
});

function customerTableSummary(rows) {
  return rows.reduce((summary, row) => {
    summary.wonAmount += row.wonAmount || 0;
    summary.oppCount += row.oppCount || 0;
    summary.oppAmount += row.oppAmount || 0;
    summary.wonThisYear += row.wonThisYear || 0;
    return summary;
  }, { wonAmount: 0, oppCount: 0, oppAmount: 0, wonThisYear: 0 });
}

const listTableSummary = computed(() => customerTableSummary(listFilteredCustomers.value));
const pagedCustomers = computed(() => paginate(listFilteredCustomers.value, listPage.value, pageSize));
const listTotalPages = computed(() => Math.max(1, Math.ceil(listFilteredCustomers.value.length / pageSize)));

watch(
  () => props.externalCustomers,
  value => {
    if (Array.isArray(value)) {
      customerRecords.value = [...value];
    }
  },
);

watch([filterDept, filterOwner, listProvince, listCity, filterLevel, filterName, listSearch], () => {
  listPage.value = 1;
});

function openDetailTarget(target) {
  if (!target?.id && !target?.name) return;
  const customer = enrichedCustomers.value.find(c =>
    (target.id && c.id === target.id) ||
    (target.name && c.name === target.name)
  );
  if (!customer) return false;
  openDetail(customer);
  return true;
}

watch(
  () => props.detailTarget,
  target => {
    if (target && openDetailTarget(target)) {
      emit('detail-target-consumed');
    }
  },
  { immediate: true },
);

watch(
  () => props.createRequest,
  request => {
    if (!request?.at) return;
    createCustomerFromExternalRequest(request);
  },
);

watch(() => form.province, province => {
  if (!editing.value || !regionDirectory.revision) return;
  if (province === selectedCustomer.value?.province && form.city === selectedCustomer.value?.city) return;
  const options = cities[province] || [];
  if (!options.includes(form.city)) {
    form.city = '';
  }
});

watch(() => form.owner, owner => {
  if (!editing.value) return;
  dropdowns.formDepartment = false;
  filterSearchTerms.formDepartment = '';
  const ownerDepartments = employeeDepartmentsByName(owner);
  form.department = ownerDepartments.map(department => department.name).filter(Boolean).join(' / ');
});

watch(crmEmployees, () => {
  if (!isCreatingCustomer.value || !editing.value || form.owner) return;
  const currentEmployee = findCurrentEmployee();
  if (currentEmployee) {
    setOwner(currentEmployee);
  }
});

function resetCustomerFilters() {
  filterDept.value = '';
  filterOwner.value = '';
  listProvince.value = '';
  listCity.value = '';
  filterLevel.value = '';
  filterName.value = '';
  listSearch.value = '';
}

function resetMapTableFilters() {
  filterDept.value = '';
  filterOwner.value = '';
  listProvince.value = '';
  listCity.value = '';
  filterLevel.value = '';
  filterName.value = '';
  listSearch.value = '';
}

function createCustomer() {
  const id = `customer-new-${Date.now()}`;
  const currentEmployee = findCurrentEmployee();
  const defaultOwner = currentEmployee ? employeeLabel(currentEmployee) : '';
  const defaultDepartment = currentEmployee?.departments?.[0]?.name || '';
  draftCustomerId.value = id;
  isCreatingCustomer.value = true;
  selectedCustomer.value = {
    id,
    name: '',
    type: '',
    industry: '教育',
    province: '',
    city: '',
    address: '',
    contact: '',
    phone: '',
    level: '',
    remark: '',
    followStatus: '',
    lastFollowTime: '',
    lastVisitDate: '',
    historicalRevenue: 0,
    currentRevenue: 0,
    thisYearRevenue: 0,
    opportunityCount: 0,
    owner: defaultOwner,
    department: defaultDepartment,
    participants: [],
    location: { lat: 39.9, lng: 116.4 },
    oppCount: 0,
    oppAmount: 0,
    wonAmount: 0,
    wonThisYear: 0,
    lastActivity: '',
  };
  customerContacts.set(id, []);
  Object.assign(form, {
    ...emptyCustomerForm(),
    owner: defaultOwner,
    department: defaultDepartment,
    participants: [],
  });
  drawerTab.value = 'basic';
  editing.value = true;
  newContact.value = null;
  editingContactId.value = null;
  confirmDeleteId.value = null;
  visitDetail.value = null;
  closeParticipantPicker();
  setCustomerEditSnapshot();
}

function createCustomerFromExternalRequest(request = {}) {
  createCustomer();
  externalCreateActive.value = true;
  const draftName = String(request.name || '').trim();
  if (draftName) {
    form.name = draftName;
  }
}

function normalizeComparableValue(value) {
  if (Array.isArray(value)) return [...value].map(item => String(item || '').trim()).filter(Boolean).sort();
  return String(value || '').trim();
}

function currentCustomerEditSnapshot() {
  return JSON.stringify({
    name: normalizeComparableValue(form.name),
    level: normalizeComparableValue(form.level),
    province: normalizeComparableValue(form.province),
    city: normalizeComparableValue(form.city),
    address: normalizeComparableValue(form.address),
    remark: normalizeComparableValue(form.remark),
    owner: normalizeComparableValue(form.owner),
    participants: normalizeComparableValue(form.participants),
  });
}

function setCustomerEditSnapshot() {
  customerEditSnapshot.value = currentCustomerEditSnapshot();
}

function hasPendingCustomerChanges() {
  if (!selectedCustomer.value) return false;
  if (editing.value && currentCustomerEditSnapshot() !== customerEditSnapshot.value) return true;
  if (newContact.value && [newContact.value.name, newContact.value.phone, newContact.value.wechat, newContact.value.position].some(value => String(value || '').trim())) return true;
  if (editingContactId.value) return true;
  return false;
}

function openDetail(customer) {
  isCreatingCustomer.value = false;
  draftCustomerId.value = '';
  selectedCustomer.value = enrichedCustomer(customer);
  drawerTab.value = 'basic';
  editing.value = false;
  newContact.value = null;
  editingContactId.value = null;
  confirmDeleteId.value = null;
  visitDetail.value = null;
}

function closeDetail() {
  if (isCreatingCustomer.value && draftCustomerId.value) {
    customerContacts.delete(draftCustomerId.value);
  }
  isCreatingCustomer.value = false;
  externalCreateActive.value = false;
  closeConfirmOpen.value = false;
  customerEditSnapshot.value = null;
  draftCustomerId.value = '';
  editing.value = false;
  newContact.value = null;
  editingContactId.value = null;
  confirmDeleteId.value = null;
  drawerTab.value = 'basic';
  visitDetail.value = null;
  selectedCustomer.value = null;
  drawerCustomerFromMap.value = null;
  customerSaveError.value = '';
}

function setDrawerTab(tab) {
  if (isCreatingCustomer.value && tab !== 'basic') return;
  drawerTab.value = tab;
  closeParticipantPicker();
  if (tab !== 'basic') {
    editing.value = false;
    editingContactId.value = null;
    newContact.value = null;
  }
}

function startEdit() {
  const c = selectedCustomer.value;
  if (!c) return;
  Object.assign(form, {
    name: c.name,
    level: normalizeLevel(c.level),
    province: c.province || '',
    city: c.city || '',
    address: c.address,
    remark: c.remark || '',
    owner: c.owner,
    department: customerDepartmentLabel(c),
    participants: customerParticipants(c),
    contact: c.contact,
    phone: c.phone,
    wechat: c.phone?.replace(/^1(\d{2})\d{4}(\d{4})$/, 'wx_$1***$2') || '',
    position: ['总经理', '采购经理', '销售总监', '教务主任', '校长', '副校长'][Math.abs(c.id.charCodeAt(3) || 0) % 6],
  });
  closeParticipantPicker();
  customerSaveError.value = '';
  editing.value = true;
  setCustomerEditSnapshot();
}

function cancelEdit() {
  if (isCreatingCustomer.value) {
    requestCloseDetail();
    return;
  }
  editing.value = false;
  customerEditSnapshot.value = null;
}

function requestCloseDetail() {
  if (hasPendingCustomerChanges()) {
    closeConfirmOpen.value = true;
    return;
  }
  closeDetail();
}

function confirmCloseDetail() {
  closeDetail();
}

function cancelCloseDetail() {
  closeConfirmOpen.value = false;
}

async function saveEdit() {
  if (!selectedCustomer.value) return;
  customerSaveError.value = '';
  const name = String(form.name || '').trim();
  if (!isCustomerInfoComplete.value) {
    customerSaveError.value = '请填写完整客户信息';
    return;
  }
  const ownerEmployee = findEmployeeByName(form.owner);
  if (!ownerEmployee) {
    customerSaveError.value = '请选择业务员';
    return;
  }
  const rawLevel = form.level === 'A类客户' ? 'A' : form.level === 'B类客户' ? 'B' : form.level === 'C类客户' ? 'C' : form.level;
  const base = selectedCustomer.value;
  const updates = {
    name: name || base.name,
    level: rawLevel,
    owner: ownerEmployee.name,
    participants: normalizeParticipantNames(form.participants),
    province: form.province,
    city: form.city,
    address: String(form.address || '').trim(),
    remark: String(form.remark || '').trim(),
  };

  if (isCreatingCustomer.value && draftCustomerId.value === base.id) {
    const customer = {
      ...base,
      ...updates,
      isNew: true,
      contact: '',
      phone: '',
      location: base.location || { lat: 39.9, lng: 116.4 },
    };
    try {
      const saved = await saveCustomer(customer);
      customerRecords.value = [saved, ...customerRecords.value.filter(c => c.id !== saved.id)];
      selectedCustomer.value = enrichedCustomer(saved);
      isCreatingCustomer.value = false;
      customerEditSnapshot.value = null;
      draftCustomerId.value = '';
      if (externalCreateActive.value) {
        externalCreateActive.value = false;
        emit('customer-created', saved);
        closeDetail();
        return;
      }
    } catch (error) {
      customerSaveError.value = error?.message || '客户保存失败';
      return;
    }
  } else {
    try {
      const saved = await saveCustomer({ ...base, ...updates });
      const nextRecords = customerRecords.value.map(c => (c.id === saved.id ? saved : c));
      const updated = nextRecords.find(c => c.id === saved.id) || saved;
      customerRecords.value = nextRecords;
      selectedCustomer.value = enrichedCustomer(updated);
    } catch (error) {
      customerSaveError.value = error?.message || '客户保存失败';
      return;
    }
  }
  editing.value = false;
  customerEditSnapshot.value = null;
}

function toggleParticipant(name) {
  if (!participantOptions.value.includes(name)) return;
  if (!Array.isArray(form.participants)) form.participants = [];
  if (form.participants.includes(name)) {
    form.participants = form.participants.filter(p => p !== name);
  } else {
    form.participants = [...form.participants, name];
  }
}

function addParticipant(name) {
  if (!name) return;
  if (!participantOptions.value.includes(name)) return;
  if (!Array.isArray(form.participants)) form.participants = [];
  if (!form.participants.includes(name)) {
    form.participants = [...form.participants, name];
  }
  participantSearch.value = '';
  participantPickerOpen.value = true;
  participantActiveIndex.value = 0;
  nextTick(() => {
    participantSearchInput.value?.focus?.();
    resetKeyboardMenuScroll({ rootSelector: '[data-keyboard-menu]' });
  });
}

function removeParticipant(name) {
  if (!Array.isArray(form.participants)) return;
  form.participants = form.participants.filter(p => p !== name);
  if (document.activeElement === participantSearchInput.value) {
    participantPickerOpen.value = true;
  }
}

function clampParticipantActiveIndex() {
  const options = participantKeyboardOptions.value;
  participantActiveIndex.value = options.length
    ? Math.min(Math.max(participantActiveIndex.value || 0, 0), options.length - 1)
    : 0;
}

function onParticipantSearchKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault();
    closeParticipantPicker();
    participantSearchInput.value?.blur?.();
    return;
  }
  if (!['ArrowDown', 'ArrowUp', 'Enter'].includes(event.key)) return;
  participantPickerOpen.value = true;
  const options = participantKeyboardOptions.value;
  if (!options.length) return;
  clampParticipantActiveIndex();
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    participantActiveIndex.value = Math.min(options.length - 1, participantActiveIndex.value + 1);
    keepKeyboardHighlightVisible(event, participantActiveIndex.value, {
      rootSelector: '[data-keyboard-menu]',
      optionSelector: '[data-keyboard-option]',
      stickyHeaderSelector: null,
    });
    return;
  }
  if (event.key === 'ArrowUp') {
    event.preventDefault();
    participantActiveIndex.value = Math.max(0, participantActiveIndex.value - 1);
    keepKeyboardHighlightVisible(event, participantActiveIndex.value, {
      rootSelector: '[data-keyboard-menu]',
      optionSelector: '[data-keyboard-option]',
      stickyHeaderSelector: null,
    });
    return;
  }
  event.preventDefault();
  addParticipant(options[participantActiveIndex.value || 0].value);
}

watch(participantSearch, () => {
  participantActiveIndex.value = 0;
  resetKeyboardMenuScroll({ rootSelector: '[data-keyboard-menu]' });
});
watch(participantKeyboardOptions, () => clampParticipantActiveIndex());

function getContacts(customerId) {
  return customerContacts.get(customerId) || [];
}

function startContactEdit(ct) {
  editingContactId.value = ct.id;
  Object.assign(contactForm, { name: ct.name, phone: ct.phone, wechat: ct.wechat, position: ct.position });
}

function cancelContactEdit() {
  editingContactId.value = null;
}

async function persistSelectedCustomerContacts(customerId) {
  if (!customerId) return [];
  try {
    customerSaveError.value = '';
    return await saveCustomerContacts(customerId, getContacts(customerId));
  } catch (error) {
    customerSaveError.value = error?.message || '联系人保存失败';
    try {
      return await loadCustomerContacts(customerId);
    } catch {
      return [];
    }
  }
}

async function saveContactEdit() {
  const customerId = selectedCustomer.value?.id;
  if (customerId && editingContactId.value) {
    const contacts = getContacts(customerId).map(ct => (
      ct.id === editingContactId.value
        ? {
          ...ct,
          name: contactForm.name.trim(),
          phone: contactForm.phone.trim(),
          wechat: contactForm.wechat.trim(),
          position: contactForm.position.trim(),
        }
        : ct
    ));
    customerContacts.set(customerId, contacts);
    await persistSelectedCustomerContacts(customerId);
  }
  editingContactId.value = null;
  confirmDeleteId.value = null;
}

async function saveNewContact() {
  const customerId = selectedCustomer.value?.id;
  const ct = newContact.value;
  if (customerId && ct && [ct.name, ct.phone, ct.wechat, ct.position].some(value => String(value || '').trim())) {
    customerContacts.set(customerId, [
      ...getContacts(customerId),
      {
        id: `${customerId}-ct-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        name: String(ct.name || '').trim(),
        phone: String(ct.phone || '').trim(),
        wechat: String(ct.wechat || '').trim(),
        position: String(ct.position || '').trim(),
      },
    ]);
    await persistSelectedCustomerContacts(customerId);
  }
  newContact.value = null;
}

async function confirmDeleteContact() {
  const customerId = selectedCustomer.value?.id;
  if (customerId && confirmDeleteId.value) {
    customerContacts.set(customerId, getContacts(customerId).filter(ct => ct.id !== confirmDeleteId.value));
    await persistSelectedCustomerContacts(customerId);
  }
  confirmDeleteId.value = null;
  editingContactId.value = null;
}

async function handleVisitDetailUpdate({ id, updates, onSaved }) {
  try {
    const saved = await updateVisit(id, updates);
    if (visitDetail.value?.id === id) {
      visitDetail.value = saved;
    }
    onSaved?.(saved);
  } catch (error) {
    window.alert(error?.message || '拜访记录保存失败');
  }
}

const customerVisits = computed(() => {
  if (!selectedCustomer.value) return [];
  return visitList.value
    .filter(v => v.customerId === selectedCustomer.value.id || v.customerName === selectedCustomer.value.name)
    .sort((a, b) => b.startTime.localeCompare(a.startTime));
});

const visitYears = computed(() => [...new Set(customerVisits.value.map(v => v.startTime.slice(0, 4)))].sort());
const daysInVisitMonth = computed(() => vFilterMonth.value !== 'all' ? new Date(Number(vFilterYear.value), Number(vFilterMonth.value), 0).getDate() : 31);
const salesGroups = computed(() => [...new Set(salespeople.map(s => s.group))]);
const activeVisitFilterCount = computed(() => [
  vFilterYear.value !== String(new Date().getFullYear()) ? vFilterYear.value : '',
  vFilterMonth.value !== 'all' ? vFilterMonth.value : '',
  vFilterDay.value !== 'all' ? vFilterDay.value : '',
  vFilterDept.value !== 'all' ? vFilterDept.value : '',
  vVisitorSearch.value,
].filter(Boolean).length);

watch(visitYears, years => {
  if (years.length && !years.includes(vFilterYear.value)) {
    vFilterYear.value = years[years.length - 1];
  }
});

const filteredCustomerVisits = computed(() => {
  return customerVisits.value.filter(v => {
    const matchVisitor = !vVisitorSearch.value.trim() || v.visitor.includes(vVisitorSearch.value.trim());
    const matchYear = v.startTime.startsWith(vFilterYear.value);
    const matchMonth = vFilterMonth.value === 'all' || v.startTime.slice(5, 7) === vFilterMonth.value.padStart(2, '0');
    const matchDay = vFilterDay.value === 'all' || v.startTime.slice(8, 10) === vFilterDay.value.padStart(2, '0');
    const matchDept = vFilterDept.value === 'all' || (() => {
      const sp = salespeople.find(s => s.name === v.visitor);
      return sp ? sp.group === vFilterDept.value : false;
    })();
    return matchVisitor && matchYear && matchMonth && matchDay && matchDept;
  });
});

function resetVisitFilters() {
  vFilterYear.value = String(new Date().getFullYear());
  vFilterMonth.value = 'all';
  vFilterDay.value = 'all';
  vFilterDept.value = 'all';
  vVisitorSearch.value = '';
}

const wonOpportunities = computed(() => {
  if (!selectedCustomer.value) return [];
  return opportunities.filter(o => o.customerId === selectedCustomer.value.id && o.stage === '已签合同');
});

const totalWonAmount = computed(() => wonOpportunities.value.reduce((sum, o) => sum + Number(o.ourAmount ?? o.amount ?? 0), 0));

function getVisitorDept(visitorName) {
  const sp = salespeople.find(s => s.name === visitorName);
  return sp ? sp.group : '-';
}

function stageTagClass(stage) {
  return {
    '线索池': 'bg-slate-100 text-slate-600',
    '在跟线索': 'bg-gray-100 text-gray-600',
    '确认商机': 'bg-blue-50 text-blue-600',
    '方案渗透': 'bg-indigo-50 text-indigo-600',
    '标前准备': 'bg-purple-50 text-purple-600',
    '挂网投标': 'bg-lime-50 text-lime-700',
    '中标待签': 'bg-cyan-50 text-cyan-600',
    '待审合同': 'bg-amber-50 text-amber-700',
    '已签合同': 'bg-emerald-50 text-emerald-600',
    '失败/放弃': 'bg-red-50 text-red-500',
  }[stage] || 'bg-gray-100 text-gray-600';
}

function formatMapMetric(value, metric = mapMetric.value) {
  if (metric === '客户数量') return `${value || 0} 家`;
  return `¥${((value || 0) / 10000).toFixed(0)} 万`;
}

function paginate(items, page, size) {
  return items.slice((page - 1) * size, page * size);
}

function pageNumbers(total, page) {
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  if (page <= 4) return [1, 2, 3, 4, 5, '...', total];
  if (page >= total - 3) return [1, '...', total - 4, total - 3, total - 2, total - 1, total];
  return [1, '...', page - 1, page, page + 1, '...', total];
}

const mapData = computed(() => {
  const provinceMap = new Map();
  const newEntry = () => ({
    customerCount: 0,
    opportunityAmount: 0,
    dealAmount: 0,
    byLevel: {
      A: { count: 0, amount: 0 },
      B: { count: 0, amount: 0 },
      C: { count: 0, amount: 0 },
      '未分类': { count: 0, amount: 0 },
    },
  });

  customerRecords.value.filter(c => {
    const levelMatched = mapLevel.value === '全部' || normalizeLevel(c.level) === mapLevel.value;
    const deptMatched = !mapDept.value || c.department === mapDept.value;
    const ownerMatched = !mapOwner.value || c.owner === mapOwner.value;
    return levelMatched && deptMatched && ownerMatched;
  }).forEach(c => {
    const region = regionDirectory.items.find(row => String(row.code) === String(c.provinceCode));
    const province = region && chinaGeoJson.features.find(f => String(f.properties.id) === String(region.code))?.properties.name;
    if (!province) return;
    if (!provinceMap.has(province)) provinceMap.set(province, newEntry());
    const entry = provinceMap.get(province);
    const opps = opportunities.filter(o => o.customerId === c.id);
    const amount = opps.reduce((sum, o) => sum + Number(o.ourAmount ?? o.amount ?? 0), 0);
    const dealAmount = opps.filter(o => o.stage === '已签合同').reduce((sum, o) => sum + Number(o.ourAmount ?? o.amount ?? 0), 0);
    entry.customerCount += 1;
    entry.opportunityAmount += amount;
    entry.dealAmount += dealAmount;
    const lvKey = c.level === 'S' || c.level === 'A' ? 'A' : c.level === 'B' ? 'B' : c.level === 'C' ? 'C' : '未分类';
    entry.byLevel[lvKey].count += 1;
    entry.byLevel[lvKey].amount += amount;
  });

  return Array.from(provinceMap.entries()).map(([name, data]) => ({
    name,
    value: mapMetric.value === '客户数量' ? data.customerCount : mapMetric.value === '成交金额' ? data.dealAmount : data.opportunityAmount,
    customerCount: data.customerCount,
    opportunityAmount: data.opportunityAmount,
    dealAmount: data.dealAmount,
    byLevel: data.byLevel,
  }));
});

const mapValueRange = computed(() => {
  const values = mapData.value.map(item => item.value).filter(value => Number.isFinite(value));
  if (!values.length) return { min: 0, max: 1 };
  const min = Math.min(...values);
  const max = Math.max(...values);
  return { min, max: max > min ? max : min + 1 };
});

const fallbackMapData = computed(() => provinces.map(name => {
  const mapRegionName = toMapName(name);
  const found = mapData.value.find(item => item.name === mapRegionName);
  return { name: mapRegionName, value: found?.value || 0, customerCount: found?.customerCount || 0 };
}));

const mapOption = computed(() => {
  if (!mapLoaded.value) return {};
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item',
      backgroundColor: 'rgba(255,255,255,0.95)',
      borderColor: '#e5e7eb',
      textStyle: { color: '#374151' },
      formatter: params => {
        if (!params.data || (!params.value && params.value !== 0)) return params.name;
        const data = params.data;
        const bl = data.byLevel || { A: { count: 0, amount: 0 }, B: { count: 0, amount: 0 }, C: { count: 0, amount: 0 }, '未分类': { count: 0, amount: 0 } };
        const row = (label, dot, stat) => `
          <div style="display:flex;align-items:center;gap:6px;line-height:1.6;">
            <span style="display:inline-block;width:8px;height:8px;border-radius:9999px;background:${dot};"></span>
            <span style="min-width:48px;color:#6b7280;">${label}</span>
            <span style="color:#111827;">${stat.count} 家</span>
            <span style="color:#9ca3af;">·</span>
            <span style="color:#111827;">¥${(stat.amount / 10000).toFixed(0)} 万</span>
          </div>`;
        return `
          <div style="padding:2px 4px;min-width:200px;">
            <div style="font-weight:600;margin-bottom:4px;">${params.name}</div>
            <div style="color:#6b7280;font-size:12px;margin-bottom:4px;">热力值：${mapMetric.value} · ${formatMapMetric(params.value, mapMetric.value)}</div>
            <div style="color:#6b7280;font-size:12px;margin-bottom:6px;">合计：${data.customerCount || 0} 家 · 商机 ${formatMapMetric(data.opportunityAmount, '商机金额')} · 成交 ${formatMapMetric(data.dealAmount, '成交金额')}</div>
            ${row('A类', '#ef4444', bl.A)}
            ${row('B类', '#f97316', bl.B)}
            ${row('C类', '#9ca3af', bl.C)}
            ${row('未分类', '#d1d5db', bl['未分类'])}
          </div>`;
      },
    },
    visualMap: {
      show: true,
      left: 18,
      bottom: 18,
      itemWidth: 16,
      itemHeight: 90,
      min: mapValueRange.value.min,
      max: mapValueRange.value.max,
      text: [formatMapMetric(mapValueRange.value.max, mapMetric.value), formatMapMetric(mapValueRange.value.min, mapMetric.value)],
      textStyle: { color: '#64748b', fontSize: 11 },
      calculable: false,
      inRange: { color: ['#cce6d8', '#8ec9a7', '#4ba574', '#288753', '#165733'] },
    },
    series: [{
      name: '渠道地图',
      type: 'map',
      map: 'china-custom',
      roam: false,
      selectedMode: false,
      layoutCenter: [`${mapCenter.x}%`, `${mapCenter.y}%`],
      layoutSize: `${mapScale.value}%`,
      itemStyle: { borderColor: '#7a9e8a', borderWidth: 1 },
      emphasis: {
        itemStyle: { areaColor: '#d4af37', borderColor: '#FFFFFF', borderWidth: 1 },
        label: { show: true, color: '#1f2937' },
      },
      label: { show: true, color: '#333', fontSize: 10 },
      data: mapData.value,
    }],
  };
});

const normalizedProvinceKey = computed(() => {
  const feature = chinaGeoJson.features.find(f => f.properties.name === selectedProvince.value);
  return regionDirectory.items.find(row => String(row.code) === String(feature?.properties.id))?.name || null;
});

const rawCitiesList = computed(() => normalizedProvinceKey.value ? (cities[normalizedProvinceKey.value] || []) : []);

function matchesChannelTableFilters(c, { includeSelectedCity = true } = {}) {
  const name = filterName.value.trim().toLowerCase();
  const search = listSearch.value.trim().toLowerCase();
  if (!normalizedProvinceKey.value || c.province !== normalizedProvinceKey.value) return false;
  if (includeSelectedCity && selectedCity.value && selectedCity.value !== '全省' && c.city !== selectedCity.value) return false;
  if (filterDept.value && !customerDepartmentNames(c).includes(filterDept.value)) return false;
  if (filterOwner.value && c.owner !== filterOwner.value) return false;
  if (listProvince.value && c.province !== listProvince.value) return false;
  if (listCity.value && c.city !== listCity.value) return false;
  if (filterLevel.value && normalizeLevel(c.level) !== filterLevel.value) return false;
  if (name && !c.name.toLowerCase().includes(name)) return false;
  if (search && !(
    c.name.toLowerCase().includes(search) ||
    c.owner.toLowerCase().includes(search) ||
    String(c.name || '').toLowerCase().includes(search)
  )) return false;
  return true;
}

const tableRows = computed(() => {
  if (!normalizedProvinceKey.value) return [];
  return enrichedCustomers.value.filter(c => matchesChannelTableFilters(c));
});

const provinceScopedRows = computed(() => {
  if (!normalizedProvinceKey.value) return [];
  return enrichedCustomers.value.filter(c => matchesChannelTableFilters(c, { includeSelectedCity: false }));
});

const provinceCustomerCount = computed(() => provinceScopedRows.value.length);

const cityCustomerCounts = computed(() => {
  const map = new Map();
  provinceScopedRows.value.forEach(c => {
    map.set(c.city, (map.get(c.city) || 0) + 1);
  });
  return map;
});

function cityCustomerCount(city) {
  return cityCustomerCounts.value.get(city) || 0;
}

const citiesList = computed(() => rawCitiesList.value
  .map((city, index) => ({ city, index, count: cityCustomerCount(city) }))
  .sort((a, b) => b.count - a.count || a.index - b.index)
  .map(item => item.city));

const mapSearchRows = computed(() => tableRows.value);
const mapTableSummary = computed(() => customerTableSummary(mapSearchRows.value));
const mapPagedRows = computed(() => paginate(mapSearchRows.value, mapPage.value, pageSize));
const mapTotalPages = computed(() => Math.max(1, Math.ceil(mapSearchRows.value.length / pageSize)));

watch([selectedProvince, selectedCity, filterDept, filterOwner, listProvince, listCity, filterLevel, filterName, listSearch], () => {
  mapPage.value = 1;
});

function syncMapFiltersToTableFilters() {
  filterLevel.value = mapLevel.value === '全部' ? '' : mapLevel.value;
  filterDept.value = mapDept.value;
  filterOwner.value = mapOwner.value;
}

function selectProvince(name) {
  syncMapFiltersToTableFilters();
  selectedProvince.value = name;
  selectedCity.value = '全省';
}

function clampMapCenter(value, axis = 'x') {
  const viewportWidth = mapViewportSize.width || mapDrag.width || 1;
  const viewportHeight = mapViewportSize.height || mapDrag.height || 1;
  const scale = mapScale.value / 100;
  const visualWidth = viewportWidth * scale * 0.58;
  const visualHeight = viewportHeight * scale * 0.82;
  const visualSize = axis === 'x' ? visualWidth : visualHeight;
  const viewportSize = axis === 'x' ? viewportWidth : viewportHeight;
  const minVisible = Math.min(viewportSize * 0.2, 180);
  const limitPx = Math.max(0, (visualSize + viewportSize) / 2 - minVisible);
  const limitPct = (limitPx / viewportSize) * 100;
  return Math.max(50 - limitPct, Math.min(50 + limitPct, value));
}

function handleMapWheel(event) {
  event.preventDefault();
  updateMapViewportSize(event.currentTarget);
  const factor = event.deltaY < 0 ? 1.18 : 1 / 1.18;
  const next = mapScale.value * factor;
  mapScale.value = Math.max(minMapScale, Math.min(maxMapScale, next));
  mapCenter.x = clampMapCenter(mapCenter.x, 'x');
  mapCenter.y = clampMapCenter(mapCenter.y, 'y');
}

function startMapDrag(event) {
  if (event.button !== 0 || event.target.closest?.('button,input,select,textarea,.crm-filter-menu')) return;
  mapDrag.pending = true;
  mapDrag.active = false;
  mapDrag.moved = false;
  mapDrag.startX = event.clientX;
  mapDrag.startY = event.clientY;
  mapDrag.originX = mapCenter.x;
  mapDrag.originY = mapCenter.y;
  updateMapViewportSize(event.currentTarget);
  mapDrag.width = mapViewportSize.width;
  mapDrag.height = mapViewportSize.height;
  window.clearTimeout(mapDrag.timer);
  mapDrag.timer = window.setTimeout(() => {
    mapDrag.active = true;
  }, 140);
}

function moveMapDrag(event) {
  if (!mapDrag.pending && !mapDrag.active) return;
  const dx = event.clientX - mapDrag.startX;
  const dy = event.clientY - mapDrag.startY;
  if (!mapDrag.active && Math.hypot(dx, dy) > 8) {
    window.clearTimeout(mapDrag.timer);
    mapDrag.active = true;
  }
  if (!mapDrag.active) return;
  event.preventDefault();
  mapDrag.moved = Math.abs(dx) > 2 || Math.abs(dy) > 2;
  mapCenter.x = clampMapCenter(mapDrag.originX + (dx / mapDrag.width) * 100, 'x');
  mapCenter.y = clampMapCenter(mapDrag.originY + (dy / mapDrag.height) * 100, 'y');
}

function endMapDrag() {
  window.clearTimeout(mapDrag.timer);
  mapDrag.pending = false;
  mapDrag.active = false;
  if (mapDrag.moved) {
    window.setTimeout(() => {
      mapDrag.moved = false;
    }, 160);
  }
}

function handleMapClick(params) {
  if (mapDrag.moved) return;
  if (params?.name) selectProvince(params.name);
}

function backToMap() {
  selectedProvince.value = null;
  selectedCity.value = null;
}

function openMapCustomer(row) {
  const found = customerRecords.value.find(c => c.id === row.id);
  if (found) {
    drawerCustomerFromMap.value = enrichedCustomer(found);
    openDetail(found);
  }
}

function setFilterRef(key, el) {
  if (el) filterRefs[key] = el;
}

function closeFilter(key) {
  dropdowns[key] = false;
  filterSearchTerms[key] = '';
  filterActiveIndex[key] = 0;
}

function closeAllFilters() {
  Object.keys(dropdowns).forEach(key => closeFilter(key));
}

function closeParticipantPicker() {
  participantPickerOpen.value = false;
  participantSearch.value = '';
  participantActiveIndex.value = 0;
}

function toggleFilter(key, disabled = false) {
  if (disabled) return;
  const next = !dropdowns[key];
  closeAllFilters();
  dropdowns[key] = next;
  filterActiveIndex[key] = 0;
  if (!next) closeFilter(key);
  if (next) {
    nextTick(() => {
      const input = filterRefs[key]?.querySelector?.('.crm-filter-search') || ((key === 'customer' || key === 'mapCustomer')
        ? customerFilterSearchInput.value
        : (key === 'owner' || key === 'mapTableOwner')
          ? ownerFilterSearchInput.value
          : key === 'formOwner'
            ? formOwnerSearchInput.value
            : key === 'formProvince'
              ? formProvinceSearchInput.value
              : key === 'formCity'
                ? formCitySearchInput.value
                : key === 'mapOwner'
                  ? mapOwnerFilterSearchInput.value
                  : (key === 'geoProvince' || key === 'mapGeoProvince')
                    ? provinceFilterSearchInput.value
                    : cityFilterSearchInput.value);
      input?.focus();
      input?.select?.();
    });
  }
}

function filterSearchPlaceholder(key) {
  if (key.includes('Customer') || key === 'customer') return '搜索客户';
  if (key.includes('Owner') || key === 'owner') return '搜索业务员';
  if (key.includes('Dept') || key === 'dept' || key === 'formDepartment') return '搜索部门';
  if (key.includes('Province')) return '搜索省份';
  if (key.includes('City')) return '搜索城市';
  if (key.includes('Type') || key === 'type') return '搜索类别';
  if (key.includes('Level') || key === 'level') return '搜索等级';
  return '搜索';
}

function setFilterValue(key, value) {
  if (key === 'dept' || key === 'mapTableDept') filterDept.value = value;
  if (key === 'owner' || key === 'mapTableOwner') filterOwner.value = value;
  if (key === 'mapDept') mapDept.value = value;
  if (key === 'mapOwner') mapOwner.value = value;
  if (key === 'formOwner') form.owner = value;
  if (key === 'formDepartment') form.department = value;
  if (key === 'formProvince') {
    form.province = value;
    if (form.city && !formCityOptions.value.some(option => option.value === form.city)) {
      form.city = '';
    }
  }
  if (key === 'formCity') form.city = value;
  if (key === 'customer' || key === 'mapCustomer') filterName.value = value;
  if (key === 'geoProvince' || key === 'mapGeoProvince') {
    listProvince.value = value;
    if (listCity.value && !listCityOptions.value.some(option => option.value === listCity.value)) {
      listCity.value = '';
    }
  }
  if (key === 'geoCity' || key === 'mapGeoCity') listCity.value = value;
  if (key === 'level' || key === 'mapLevel') filterLevel.value = value;
  if (key === 'vYear') vFilterYear.value = value;
}

function selectFilter(key, option) {
  setFilterValue(key, option.value);
  if ((key === 'geoProvince' || key === 'mapGeoProvince') && option.value) {
    dropdowns[key] = false;
    filterSearchTerms[key] = '';
    const cityKey = key === 'mapGeoProvince' ? 'mapGeoCity' : 'geoCity';
    dropdowns[cityKey] = true;
    filterSearchTerms[cityKey] = '';
    filterActiveIndex[cityKey] = 0;
    nextTick(() => {
      cityFilterSearchInput.value?.focus();
      cityFilterSearchInput.value?.select?.();
    });
    return;
  }
  if (key === 'formProvince' && option.value) {
    dropdowns[key] = false;
    filterSearchTerms[key] = '';
    if (formCityOptions.value.length) {
      dropdowns.formCity = true;
      filterSearchTerms.formCity = '';
      filterActiveIndex.formCity = 0;
      nextTick(() => {
        formCitySearchInput.value?.focus();
        formCitySearchInput.value?.select?.();
      });
      return;
    }
  }
  dropdowns[key] = false;
  filterSearchTerms[key] = '';
  filterActiveIndex[key] = 0;
}

function clearFilter(key, emptyValue = '') {
  setFilterValue(key, emptyValue);
  dropdowns[key] = false;
  filterSearchTerms[key] = '';
  filterActiveIndex[key] = 0;
}

function hasFilterValue(value) {
  return Boolean(value && value !== 'all');
}

function filteredFilterOptions(key, options) {
  const q = (filterSearchTerms[key] || '').trim().toLowerCase();
  if (!q) return options;
  if (/province/i.test(key)) return options.filter(option => matchesRegion(q, option.value));
  if (/city/i.test(key)) return options.filter(option => matchesRegion(q, option.value, 'city'));
  return options.filter(option => option.label.toLowerCase().includes(q));
}

function filterOptionsFor(key) {
  const optionMap = {
    mapDept: mapDeptOptions.value,
    mapOwner: mapOwnerOptions.value,
    mapCustomer: customerNameOptions.value,
    mapLevel: levelOptions.value,
    mapTableDept: deptOptions.value,
    mapTableOwner: ownerOptions.value,
    mapGeoProvince: listProvinceOptions.value,
    mapGeoCity: listCityOptions.value,
    customer: customerNameOptions.value,
    geoProvince: listProvinceOptions.value,
    geoCity: listCityOptions.value,
    dept: deptOptions.value,
    owner: ownerOptions.value,
    level: levelOptions.value,
    formOwner: formOwnerOptions.value,
    formProvince: formProvinceOptions.value,
    formCity: formCityOptions.value,
  };
  return filteredFilterOptions(key, optionMap[key] || []);
}

function resetFilterActiveIndex(key) {
  filterActiveIndex[key] = 0;
  resetKeyboardMenuScroll();
}

function clampFilterActiveIndex(key) {
  const options = filterOptionsFor(key);
  filterActiveIndex[key] = options.length
    ? Math.min(Math.max(filterActiveIndex[key] || 0, 0), options.length - 1)
    : 0;
}

function onFilterSearchKeydown(event, key) {
  if (!['ArrowDown', 'ArrowUp', 'Enter'].includes(event.key)) return;
  const options = filterOptionsFor(key);
  if (!options.length) return;
  clampFilterActiveIndex(key);
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    filterActiveIndex[key] = Math.min(options.length - 1, (filterActiveIndex[key] || 0) + 1);
    keepKeyboardHighlightVisible(event, filterActiveIndex[key]);
    return;
  }
  if (event.key === 'ArrowUp') {
    event.preventDefault();
    filterActiveIndex[key] = Math.max(0, (filterActiveIndex[key] || 0) - 1);
    keepKeyboardHighlightVisible(event, filterActiveIndex[key]);
    return;
  }
  event.preventDefault();
  selectFilter(key, options[filterActiveIndex[key] || 0]);
}

function filterDisplay(value, options, label) {
  if (!hasFilterValue(value)) return label;
  return options.find(o => o.value === value)?.label || label;
}

function onDocumentMouseDown(event) {
  const inside = Object.values(filterRefs).some(el => el?.contains(event.target));
  if (!inside) closeAllFilters();
  if (participantPickerRef.value && !participantPickerRef.value.contains(event.target)) {
    closeParticipantPicker();
  }
}

function handleGlobalFilterDismiss() {
  closeAllFilters();
  closeParticipantPicker();
}

function loadChinaMap() {
  try {
    const geoJson = JSON.parse(JSON.stringify(chinaGeoJson));
    if (geoJson.features) {
      geoJson.features = geoJson.features.filter(feature => feature?.properties?.name !== '南海诸岛');
    }
    registerMap('china-custom', geoJson);
    mapLoaded.value = true;
  } catch (error) {
    mapError.value = true;
  }
}

onMounted(() => {
  document.addEventListener('mousedown', onDocumentMouseDown);
  window.addEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  loadChinaMap();
  nextTick(() => updateMapViewportSize());
});

onBeforeUnmount(() => {
  document.removeEventListener('mousedown', onDocumentMouseDown);
  window.removeEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  window.clearTimeout(mapDrag.timer);
});

function startTableDrag(event) {
  const el = event.currentTarget;
  el.dataset.isDown = 'true';
  el.dataset.dragged = 'false';
  el.dataset.startX = String(event.pageX);
  el.dataset.scrollLeft = String(el.scrollLeft);
}

function moveTableDrag(event) {
  const el = event.currentTarget;
  if (el.dataset.isDown !== 'true') return;
  const walk = (event.pageX - Number(el.dataset.startX || 0)) * 1.2;
  if (Math.abs(walk) > 5) el.dataset.dragged = 'true';
  el.scrollLeft = Number(el.dataset.scrollLeft || 0) - walk;
}

function endTableDrag(event) {
  event.currentTarget.dataset.isDown = 'false';
}

function rowClicked(event, handler) {
  const container = event.currentTarget.closest('.crm-data-scroll');
  if (container?.dataset.dragged === 'true') return;
  handler();
}

const deptOptions = computed(() => [...new Set(enrichedCustomers.value
  .flatMap(customerDepartmentNames)
  .filter(Boolean))]
  .map(value => ({ value, label: value })));
const ownerOptions = computed(() => [...new Set(enrichedCustomers.value
  .filter(c => !filterDept.value || customerDepartmentNames(c).includes(filterDept.value))
  .map(c => c.owner)
  .filter(Boolean))]
  .map(value => ({ value, label: value })));
const customerNameOptions = computed(() => [...new Set(enrichedCustomers.value.map(c => c.name).filter(Boolean))]
  .map(value => ({ value, label: value })));
const mapDeptOptions = computed(() => deptOptions.value);
const mapOwnerOptions = computed(() => [...new Set(enrichedCustomers.value
  .filter(c => !mapDept.value || c.department === mapDept.value)
  .map(c => c.owner)
  .filter(Boolean))]
  .map(value => ({ value, label: value })));
const listProvinceOptions = computed(() => regionOptions());
const listCityOptions = computed(() => listProvince.value ? regionOptions('city', listProvince.value) : []);
const levelOptions = computed(() => ['A类客户', 'B类客户', 'C类客户', '未定级'].map(value => ({ value, label: value })));
const yearOptions = computed(() => (visitYears.value.length ? visitYears.value : [String(new Date().getFullYear())]).map(y => ({ value: y, label: `${y}年` })));
const monthOptions = computed(() => [{ value: 'all', label: '全部' }, ...Array.from({ length: 12 }, (_, i) => ({ value: String(i + 1), label: `${i + 1}月` }))]);
const dayOptions = computed(() => [{ value: 'all', label: '全部' }, ...Array.from({ length: daysInVisitMonth.value }, (_, i) => ({ value: String(i + 1), label: `${i + 1}日` }))]);
const groupOptions = computed(() => [{ value: 'all', label: '全部' }, ...salesGroups.value.map(d => ({ value: d, label: d }))]);
const visitorOptions = computed(() => [{ value: '', label: '全部' }, ...[...new Set(salespeople.map(s => s.name))].map(n => ({ value: n, label: n }))]);

watch(() => filterSearchTerms.mapOwner, () => resetFilterActiveIndex('mapOwner'));
watch(() => filterSearchTerms.mapDept, () => resetFilterActiveIndex('mapDept'));
watch(() => filterSearchTerms.mapCustomer, () => resetFilterActiveIndex('mapCustomer'));
watch(() => filterSearchTerms.mapLevel, () => resetFilterActiveIndex('mapLevel'));
watch(() => filterSearchTerms.mapTableDept, () => resetFilterActiveIndex('mapTableDept'));
watch(() => filterSearchTerms.mapTableOwner, () => resetFilterActiveIndex('mapTableOwner'));
watch(() => filterSearchTerms.mapGeoProvince, () => resetFilterActiveIndex('mapGeoProvince'));
watch(() => filterSearchTerms.mapGeoCity, () => resetFilterActiveIndex('mapGeoCity'));
watch(() => filterSearchTerms.customer, () => resetFilterActiveIndex('customer'));
watch(() => filterSearchTerms.geoProvince, () => resetFilterActiveIndex('geoProvince'));
watch(() => filterSearchTerms.geoCity, () => resetFilterActiveIndex('geoCity'));
watch(() => filterSearchTerms.dept, () => resetFilterActiveIndex('dept'));
watch(() => filterSearchTerms.owner, () => resetFilterActiveIndex('owner'));
watch(() => filterSearchTerms.level, () => resetFilterActiveIndex('level'));
watch(() => filterSearchTerms.formOwner, () => resetFilterActiveIndex('formOwner'));
watch(() => filterSearchTerms.formDepartment, () => resetFilterActiveIndex('formDepartment'));
watch(() => filterSearchTerms.formProvince, () => resetFilterActiveIndex('formProvince'));
watch(() => filterSearchTerms.formCity, () => resetFilterActiveIndex('formCity'));
watch(mapOwnerOptions, () => clampFilterActiveIndex('mapOwner'));
watch(customerNameOptions, () => {
  clampFilterActiveIndex('mapCustomer');
  clampFilterActiveIndex('customer');
});
watch(ownerOptions, () => {
  clampFilterActiveIndex('mapTableOwner');
  clampFilterActiveIndex('owner');
});
watch(deptOptions, () => {
  clampFilterActiveIndex('mapDept');
  clampFilterActiveIndex('mapTableDept');
  clampFilterActiveIndex('dept');
  if (filterDept.value && !deptOptions.value.some(option => option.value === filterDept.value)) {
    filterDept.value = '';
  }
  if (mapDept.value && !deptOptions.value.some(option => option.value === mapDept.value)) {
    mapDept.value = '';
  }
});
watch(formOwnerOptions, () => clampFilterActiveIndex('formOwner'));
watch(formProvinceOptions, () => clampFilterActiveIndex('formProvince'));
watch(formCityOptions, () => clampFilterActiveIndex('formCity'));
watch(levelOptions, () => {
  clampFilterActiveIndex('mapLevel');
  clampFilterActiveIndex('level');
});
watch(listProvinceOptions, () => {
  clampFilterActiveIndex('mapGeoProvince');
  clampFilterActiveIndex('geoProvince');
});
watch(listCityOptions, () => {
  clampFilterActiveIndex('mapGeoCity');
  clampFilterActiveIndex('geoCity');
});

watch(filterDept, () => {
  if (filterOwner.value && !ownerOptions.value.some(option => option.value === filterOwner.value)) {
    filterOwner.value = '';
  }
});

watch(mapDept, () => {
  if (mapOwner.value && !mapOwnerOptions.value.some(option => option.value === mapOwner.value)) {
    mapOwner.value = '';
  }
});
</script>

<template>
  <div v-if="!drawerOnly" class="flex h-full min-h-0 flex-col">
    <template v-if="subPage === 'crm-customer-map'">
      <div class="flex h-full min-h-0 select-none flex-col overflow-hidden rounded-lg border border-gray-200 bg-[#f3f6f4] shadow-sm">
        <div class="relative h-full min-h-0 overflow-hidden bg-[#f3f6f4]">
          <div
            ref="mapViewportRef"
            class="absolute inset-0 z-0 flex flex-col transition-opacity"
            :class="[
              selectedProvince ? 'pointer-events-none opacity-0' : 'opacity-100',
              mapDrag.active ? 'cursor-grabbing' : 'cursor-grab',
            ]"
            @wheel="handleMapWheel"
            @mousedown="startMapDrag"
            @mousemove="moveMapDrag"
            @mouseup="endMapDrag"
            @mouseleave="endMapDrag"
          >
            <div class="pointer-events-none absolute right-4 top-4 z-20 flex flex-col items-end gap-1.5">
              <div class="pointer-events-auto flex items-center gap-1.5 rounded-md border border-gray-200 bg-white/90 p-1.5 shadow-sm backdrop-blur">
                <button
                  v-for="level in channelLevels"
                  :key="level"
                  class="rounded-md border px-3 py-1 text-xs font-medium transition-none"
                  :class="mapLevel === level ? 'border-[#2d8459] bg-[#2d8459] text-white' : 'border-gray-200 bg-white text-gray-600 hover:bg-gray-50'"
                  @click="mapLevel = level"
                >
                  {{ level.replace('客户', '') }}
                </button>
              </div>
              <div class="pointer-events-auto relative z-30 grid w-[220px] grid-cols-2 gap-1.5 rounded-md border border-gray-200 bg-white/90 p-1.5 shadow-sm backdrop-blur">
                <div :ref="el => setFilterRef('mapDept', el)" class="relative">
                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': mapDept, 'is-open': dropdowns.mapDept }" @click="toggleFilter('mapDept')">
                    <span class="crm-filter-value">{{ filterDisplay(mapDept, mapDeptOptions, '部门') }}</span>
                    <span v-if="mapDept" class="crm-filter-clear" @click.stop="clearFilter('mapDept')">×</span>
                  </button>
                  <div v-if="dropdowns.mapDept" class="crm-filter-menu w-[140px]">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="filterSearchTerms.mapDept" class="crm-filter-search" :placeholder="filterSearchPlaceholder('mapDept')" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapDept')" />
                    </div>
                    <button v-for="(option, index) in filteredFilterOptions('mapDept', mapDeptOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.mapDept === index }" @click="selectFilter('mapDept', option)">
                      <span class="truncate">{{ option.label }}</span>
                    </button>
                    <div v-if="!filteredFilterOptions('mapDept', mapDeptOptions).length" class="crm-filter-empty">无匹配部门</div>
                  </div>
                </div>
                <div :ref="el => setFilterRef('mapOwner', el)" class="relative">
                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': mapOwner, 'is-open': dropdowns.mapOwner }" @click="toggleFilter('mapOwner')">
                    <span class="crm-filter-value">{{ filterDisplay(mapOwner, mapOwnerOptions, '业务员') }}</span>
                    <span v-if="mapOwner" class="crm-filter-clear" @click.stop="clearFilter('mapOwner')">×</span>
                  </button>
                  <div v-if="dropdowns.mapOwner" class="crm-filter-menu w-[140px]" style="left:auto;right:0">
                    <div class="crm-filter-search-wrap">
                      <input ref="mapOwnerFilterSearchInput" v-model.trim="filterSearchTerms.mapOwner" class="crm-filter-search" placeholder="搜索业务员" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapOwner')" />
                    </div>
                    <button v-for="(option, index) in filteredFilterOptions('mapOwner', mapOwnerOptions)" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': filterActiveIndex.mapOwner === index }" @click="selectFilter('mapOwner', option)">
                      {{ option.label }}
                    </button>
                    <div v-if="!filteredFilterOptions('mapOwner', mapOwnerOptions).length" class="crm-filter-empty">无匹配人员</div>
                  </div>
                </div>
              </div>
              <div class="pointer-events-auto relative z-10 flex items-center gap-1.5 rounded-md border border-gray-200 bg-white/90 p-1.5 shadow-sm backdrop-blur">
                <button
                  v-for="metric in mapMetricOptions"
                  :key="metric"
                  class="rounded-md border px-3 py-1 text-xs font-medium transition-none"
                  :class="mapMetric === metric ? 'border-[#2d8459] bg-[#2d8459] text-white' : 'border-gray-200 bg-white text-gray-600 hover:bg-gray-50'"
                  @click="mapMetric = metric"
                >
                  {{ metric }}
                </button>
              </div>
            </div>

            <div v-if="!mapLoaded" class="flex flex-1 items-center justify-center text-gray-500">
              {{ mapError ? '地图数据加载失败' : '地图数据加载中...' }}
            </div>
            <v-chart
              v-else
              :option="mapOption"
              style="height:100%;width:100%"
              autoresize
              @click="handleMapClick"
            />

            <div v-if="mapError" class="absolute bottom-4 left-4 z-20 max-w-md rounded-md border border-gray-200 bg-white/95 p-3 shadow-sm">
              <div class="mb-2 text-xs text-gray-500">地图加载失败时可从省份列表进入下钻</div>
              <div class="flex flex-wrap gap-1.5">
                <button
                  v-for="item in fallbackMapData.filter(item => item.customerCount > 0)"
                  :key="item.name"
                  class="rounded-full border border-gray-200 bg-white px-2.5 py-1 text-xs text-gray-600 hover:border-[#2d8459] hover:text-[#2d8459]"
                  @click="selectProvince(item.name)"
                >
                  {{ item.name }} · {{ item.customerCount }}
                </button>
              </div>
            </div>
          </div>

          <div class="absolute inset-0 z-10 flex bg-[#f3f6f4] transition-opacity" :class="selectedProvince ? 'opacity-100' : 'pointer-events-none opacity-0'">
            <div class="flex w-64 shrink-0 flex-col overflow-y-auto border-r border-gray-200 bg-[#f8faf9] p-5 shadow-[inset_-4px_0_12px_rgba(0,0,0,0.02)]">
              <button class="mb-8 flex w-fit items-center gap-1.5 rounded-full px-4 py-2 text-sm text-gray-500 transition-all hover:bg-[#2d8459]/10 hover:text-[#2d8459]" @click="backToMap">
                <ChevronLeft class="h-4 w-4" /> 返回全国视图
              </button>

              <div class="relative pl-1">
                <button
                  class="relative z-10 flex w-full items-center justify-between gap-3 rounded-lg border px-4 py-2.5 text-left text-sm font-medium shadow-sm transition-none"
                  :class="selectedCity === '全省' ? 'border-[#2d8459] bg-[#2d8459] text-white' : 'border-gray-200 bg-white text-gray-700 hover:border-[#2d8459] hover:text-[#2d8459]'"
                  @click="selectedCity = '全省'"
                >
                  <span class="min-w-0 truncate">{{ selectedProvince }}（全省）</span>
                  <span
                    class="shrink-0 rounded-md px-2 py-0.5 text-xs font-semibold tabular-nums"
                    :class="selectedCity === '全省' ? 'bg-white/20 text-white' : 'bg-[#edf5f1] text-[#2d8459]'"
                  >
                    {{ provinceCustomerCount }}
                  </span>
                </button>

                <div class="relative ml-5 mt-2 pb-4">
                  <div class="absolute bottom-4 left-0 top-0 w-px bg-gray-200" />
                  <div class="space-y-1.5 pt-3">
                    <div v-for="city in citiesList" :key="city" class="group relative flex items-center">
                      <div class="absolute left-0 h-px w-6 transition-colors" :class="selectedCity === city ? 'bg-[#2d8459]' : 'bg-gray-200 group-hover:bg-gray-300'" />
                      <button
                        class="ml-6 flex w-full items-center justify-between gap-3 rounded-md border px-3.5 py-2 text-left text-xs transition-none"
                        :class="selectedCity === city ? 'border-[#2d8459] bg-[#eaf3ef] font-semibold text-[#2d8459] shadow-sm' : 'border-transparent bg-white text-gray-600 hover:border-gray-200 hover:bg-gray-50 hover:text-gray-900'"
                        @click="selectedCity = city"
                      >
                        <span class="min-w-0 truncate">{{ city }}</span>
                        <span
                          class="shrink-0 rounded-[5px] px-1.5 py-0.5 text-[11px] font-semibold tabular-nums"
                          :class="selectedCity === city ? 'bg-white text-[#2d8459]' : 'bg-gray-100 text-gray-500 group-hover:bg-white'"
                        >
                          {{ cityCustomerCount(city) }}
                        </span>
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <div class="flex flex-1 flex-col overflow-hidden bg-white">
              <div class="flex min-h-0 flex-1 flex-col bg-gray-50/50 p-3">
                <div class="flex h-full min-h-0 flex-col rounded-lg border border-gray-200 bg-white shadow-sm">
                  <div class="flex items-center justify-between gap-3 border-b border-gray-100 px-3 py-2">
                    <div class="min-w-0 flex-1"></div>
                    <div class="flex shrink-0 items-center gap-2">
                      <button v-if="filterDept || filterOwner || listProvince || listCity || filterLevel || filterName || listSearch" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:border-amber-500 hover:bg-amber-600" @click="resetMapTableFilters">
                        <X class="h-4 w-4" /> 重置
                      </button>
                      <button class="flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm text-white transition-colors hover:bg-blue-700" @click="createCustomer">
                        <UserPlus class="h-4 w-4" /> 新增客户
                      </button>
                    </div>
                  </div>
                  <div class="crm-data-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing" style="scrollbar-width:none" @mousedown="startTableDrag" @mousemove="moveTableDrag" @mouseup="endTableDrag" @mouseleave="endTableDrag">
                    <table class="visit-grid-table customer-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm">
                      <colgroup>
                        <col style="width:48px;min-width:48px" />
                        <col style="width:220px;min-width:220px" />
                        <col style="width:190px;min-width:190px" />
                        <col style="width:100px;min-width:100px" />
                        <col style="width:130px;min-width:130px" />
                        <col style="width:110px;min-width:110px" />
                        <col style="width:120px;min-width:120px" />
                        <col style="width:86px;min-width:86px" />
                        <col style="width:120px;min-width:120px" />
                        <col style="width:120px;min-width:120px" />
                        <col style="width:150px;min-width:150px" />
                      </colgroup>
                      <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
                        <tr class="border-b border-gray-100 bg-gray-50 text-center text-xs uppercase tracking-wide text-gray-500">
                          <th class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 py-1.5 text-center font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px">序号</th>
                          <th class="sticky left-[48px] z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:220px;min-width:220px;max-width:220px">客户名称</th>
                          <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">地理位置</th>
                          <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">等级</th>
                          <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">部门</th>
                          <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">业务员</th>
                          <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">历史成交</th>
                          <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">商机数</th>
                          <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">商机金额</th>
                          <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">今年成交</th>
                          <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">最近拜访时间</th>
                        </tr>
                        <tr class="border-b border-gray-100 bg-white text-center text-xs text-gray-500">
                          <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-white px-1 py-1 text-center shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px"></th>
                          <th class="sticky left-[48px] z-40 border-b border-r border-gray-100 bg-white px-2.5 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:220px;min-width:220px;max-width:220px">
                            <div :ref="el => setFilterRef('mapCustomer', el)" class="relative">
                              <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': filterName, 'is-open': dropdowns.mapCustomer }" @click="toggleFilter('mapCustomer')">
                                <span class="crm-filter-value">{{ filterDisplay(filterName, customerNameOptions, '') }}</span>
                                <span v-if="filterName" class="crm-filter-clear" @click.stop="clearFilter('mapCustomer')">×</span>
                              </button>
                              <div v-if="dropdowns.mapCustomer" class="crm-filter-menu w-[240px]">
                                <div class="crm-filter-search-wrap">
                                  <input ref="customerFilterSearchInput" v-model.trim="filterSearchTerms.mapCustomer" class="crm-filter-search" placeholder="搜索客户" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapCustomer')" />
                                </div>
                                <button v-for="(option, index) in filteredFilterOptions('mapCustomer', customerNameOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.mapCustomer === index }" @click="selectFilter('mapCustomer', option)">
                                  <span class="truncate">{{ option.label }}</span>
                                </button>
                                <div v-if="!filteredFilterOptions('mapCustomer', customerNameOptions).length" class="crm-filter-empty">无匹配客户</div>
                              </div>
                            </div>
                          </th>
                          <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                            <div class="flex items-center justify-center gap-1">
                              <div :ref="el => setFilterRef('mapGeoProvince', el)" class="relative">
                                <button type="button" class="crm-filter-trigger h-6 w-[88px] px-2 text-xs" :class="{ 'is-active': listProvince, 'is-open': dropdowns.mapGeoProvince }" @click="toggleFilter('mapGeoProvince')">
                                  <span class="crm-filter-value">{{ filterDisplay(listProvince, listProvinceOptions, '省') }}</span>
                                  <span v-if="listProvince" class="crm-filter-clear" @click.stop="clearFilter('mapGeoProvince')">×</span>
                                </button>
                                <div v-if="dropdowns.mapGeoProvince" class="crm-filter-menu w-[150px]">
                                  <div class="crm-filter-search-wrap">
                                    <input ref="provinceFilterSearchInput" v-model.trim="filterSearchTerms.mapGeoProvince" class="crm-filter-search" placeholder="搜索省份" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapGeoProvince')" />
                                  </div>
                                  <button v-for="(option, index) in filteredFilterOptions('mapGeoProvince', listProvinceOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.mapGeoProvince === index }" @click="selectFilter('mapGeoProvince', option)">
                                    <span class="truncate">{{ option.label }}</span>
                                  </button>
                                  <div v-if="!filteredFilterOptions('mapGeoProvince', listProvinceOptions).length" class="crm-filter-empty">无匹配省份</div>
                                </div>
                              </div>
                              <div :ref="el => setFilterRef('mapGeoCity', el)" class="relative">
                                <button type="button" :disabled="!listProvince" class="crm-filter-trigger h-6 w-[88px] px-2 text-xs" :class="{ 'is-active': listCity, 'is-open': dropdowns.mapGeoCity }" @click="toggleFilter('mapGeoCity', !listProvince)">
                                  <span class="crm-filter-value">{{ filterDisplay(listCity, listCityOptions, '市') }}</span>
                                  <span v-if="listCity" class="crm-filter-clear" @click.stop="clearFilter('mapGeoCity')">×</span>
                                </button>
                                <div v-if="dropdowns.mapGeoCity" class="crm-filter-menu w-[150px]">
                                  <div class="crm-filter-search-wrap">
                                    <input ref="cityFilterSearchInput" v-model.trim="filterSearchTerms.mapGeoCity" class="crm-filter-search" placeholder="搜索城市" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapGeoCity')" />
                                  </div>
                                  <button v-for="(option, index) in filteredFilterOptions('mapGeoCity', listCityOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.mapGeoCity === index }" @click="selectFilter('mapGeoCity', option)">
                                    <span class="truncate">{{ option.label }}</span>
                                  </button>
                                  <div v-if="!filteredFilterOptions('mapGeoCity', listCityOptions).length" class="crm-filter-empty">无匹配城市</div>
                                </div>
                              </div>
                            </div>
                          </th>
                          <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                            <div :ref="el => setFilterRef('mapLevel', el)" class="relative">
                              <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': filterLevel, 'is-open': dropdowns.mapLevel }" @click="toggleFilter('mapLevel')">
                                <span class="crm-filter-value">{{ filterDisplay(filterLevel, levelOptions, '') }}</span>
                                <span v-if="filterLevel" class="crm-filter-clear" @click.stop="clearFilter('mapLevel')">×</span>
                              </button>
                              <div v-if="dropdowns.mapLevel" class="crm-filter-menu w-[112px]">
                                <div class="crm-filter-search-wrap">
                                  <input v-model.trim="filterSearchTerms.mapLevel" class="crm-filter-search" :placeholder="filterSearchPlaceholder('mapLevel')" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapLevel')" />
                                </div>
                                <button v-for="(option, index) in filteredFilterOptions('mapLevel', levelOptions)" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': filterActiveIndex.mapLevel === index }" @click="selectFilter('mapLevel', option)">
                                  {{ option.label }}
                                </button>
                                <div v-if="!filteredFilterOptions('mapLevel', levelOptions).length" class="crm-filter-empty">无匹配等级</div>
                              </div>
                            </div>
                          </th>
                          <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                            <div :ref="el => setFilterRef('mapTableDept', el)" class="relative">
                              <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': filterDept, 'is-open': dropdowns.mapTableDept }" @click="toggleFilter('mapTableDept')">
                                <span class="crm-filter-value">{{ filterDisplay(filterDept, deptOptions, '') }}</span>
                                <span v-if="filterDept" class="crm-filter-clear" @click.stop="clearFilter('mapTableDept')">×</span>
                              </button>
                              <div v-if="dropdowns.mapTableDept" class="crm-filter-menu w-[150px]">
                                <div class="crm-filter-search-wrap">
                                  <input v-model.trim="filterSearchTerms.mapTableDept" class="crm-filter-search" :placeholder="filterSearchPlaceholder('mapTableDept')" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapTableDept')" />
                                </div>
                                <button v-for="(option, index) in filteredFilterOptions('mapTableDept', deptOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.mapTableDept === index }" @click="selectFilter('mapTableDept', option)">
                                  <span class="truncate">{{ option.label }}</span>
                                </button>
                                <div v-if="!filteredFilterOptions('mapTableDept', deptOptions).length" class="crm-filter-empty">无匹配部门</div>
                              </div>
                            </div>
                          </th>
                          <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                            <div :ref="el => setFilterRef('mapTableOwner', el)" class="relative">
                              <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': filterOwner, 'is-open': dropdowns.mapTableOwner }" @click="toggleFilter('mapTableOwner')">
                                <span class="crm-filter-value">{{ filterDisplay(filterOwner, ownerOptions, '') }}</span>
                                <span v-if="filterOwner" class="crm-filter-clear" @click.stop="clearFilter('mapTableOwner')">×</span>
                              </button>
                              <div v-if="dropdowns.mapTableOwner" class="crm-filter-menu w-[132px]">
                                <div class="crm-filter-search-wrap">
                                  <input ref="ownerFilterSearchInput" v-model.trim="filterSearchTerms.mapTableOwner" class="crm-filter-search" placeholder="搜索业务员" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapTableOwner')" />
                                </div>
                                <button v-for="(option, index) in filteredFilterOptions('mapTableOwner', ownerOptions)" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': filterActiveIndex.mapTableOwner === index }" @click="selectFilter('mapTableOwner', option)">
                                  {{ option.label }}
                                </button>
                                <div v-if="!filteredFilterOptions('mapTableOwner', ownerOptions).length" class="crm-filter-empty">无匹配人员</div>
                              </div>
                            </div>
                          </th>
                          <th class="border-b border-gray-100 bg-white px-2.5 py-1 text-center text-[11px] font-semibold text-green-600">{{ moneyWan(mapTableSummary.wonAmount) }}</th>
                          <th class="border-b border-gray-100 bg-white px-2.5 py-1 text-center text-[11px] font-semibold text-gray-600">{{ mapTableSummary.oppCount }}</th>
                          <th class="border-b border-gray-100 bg-white px-2.5 py-1 text-center text-[11px] font-semibold text-gray-700">{{ moneyWan(mapTableSummary.oppAmount) }}</th>
                          <th class="border-b border-gray-100 bg-white px-2.5 py-1 text-center text-[11px] font-semibold text-blue-600">{{ moneyWan(mapTableSummary.wonThisYear) }}</th>
                          <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-if="!mapPagedRows.length">
                          <td colspan="11" class="py-16 text-center text-gray-300">暂无数据</td>
                        </tr>
                        <tr
                          v-for="(r, i) in mapPagedRows"
                          :key="r.id"
                          class="group cursor-pointer border-t border-gray-50 transition-colors hover:bg-blue-50/40"
                          @click="event => rowClicked(event, () => openMapCustomer(r))"
                        >
                          <td class="sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-2 text-center text-gray-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:48px;min-width:48px;max-width:48px">{{ (mapPage - 1) * pageSize + i + 1 }}</td>
                          <td class="sticky left-[48px] z-20 border-r border-gray-50 bg-white px-2.5 py-2 text-blue-600 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:220px;min-width:220px;max-width:220px"><div class="crm-line-clamp-3" :title="r.name">{{ r.name }}</div></td>
                          <td class="whitespace-nowrap px-2.5 py-2 text-gray-600"><div class="crm-scroll-x" style="--crm-scroll-width: 9rem" :title="`${r.province} ${r.city}`"><span class="crm-scroll-x__inner">{{ r.province }} {{ r.city }}</span></div></td>
                          <td class="whitespace-nowrap px-2.5 py-2 text-center"><span class="rounded-full px-2.5 py-1 text-xs" :class="levelClass(r.level)">{{ normalizeLevel(r.level) }}</span></td>
                          <td class="whitespace-nowrap px-2.5 py-2 text-gray-600"><div class="crm-scroll-x" style="--crm-scroll-width: 8rem" :title="customerDepartmentLabel(r)"><span class="crm-scroll-x__inner">{{ customerDepartmentLabel(r) }}</span></div></td>
                          <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-600">{{ r.owner }}</td>
                          <td class="whitespace-nowrap px-2.5 py-2 text-center" :class="r.wonAmount > 0 ? 'text-green-600' : 'text-gray-600'">{{ moneyWan(r.wonAmount) }}</td>
                          <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-600">{{ r.oppCount }}</td>
                          <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-600">{{ moneyWan(r.oppAmount) }}</td>
                          <td class="whitespace-nowrap px-2.5 py-2 text-center" :class="r.wonThisYear > 0 ? 'text-blue-600' : 'text-gray-600'">{{ moneyWan(r.wonThisYear) }}</td>
                          <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-500"><div class="crm-scroll-x" style="--crm-scroll-width: 9rem" :title="r.lastActivity || '-'"><span class="crm-scroll-x__inner">{{ r.lastActivity || '-' }}</span></div></td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <div class="relative flex shrink-0 items-center justify-center rounded-b-xl border-t border-gray-100 bg-white px-4 py-2">
                    <div class="absolute left-4 hidden text-xs text-gray-500 sm:block">共 <span class="font-medium text-gray-700">{{ mapSearchRows.length }}</span> 条 · 每页 {{ pageSize }} 条</div>
                    <div class="flex items-center gap-1 rounded-md border border-gray-100 bg-gray-50 p-0.5">
                      <button class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="mapPage <= 1" @click="mapPage = Math.max(1, mapPage - 1)">上一页</button>
                      <template v-for="(p, i) in pageNumbers(mapTotalPages, mapPage)" :key="`${p}-${i}`">
                        <span v-if="p === '...'" class="px-1.5 py-1 text-xs text-gray-400">...</span>
                        <button v-else class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all" :class="p === mapPage ? 'bg-white text-blue-600 shadow-sm ring-1 ring-gray-200/50' : 'text-gray-600 hover:bg-white hover:text-blue-600'" @click="mapPage = p">{{ p }}</button>
                      </template>
                      <button class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="mapPage >= mapTotalPages" @click="mapPage = Math.min(mapTotalPages, mapPage + 1)">下一页</button>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </template>

    <template v-else>
      <div class="relative flex min-h-0 flex-1 flex-col">
        <div class="flex h-full min-h-0 flex-col rounded-lg border border-gray-200 bg-white shadow-sm">
          <div class="flex items-center justify-between gap-3 border-b border-gray-100 px-3 py-2">
            <div class="min-w-0 flex-1"></div>
            <div class="flex shrink-0 items-center gap-2">
              <button v-if="filterDept || filterOwner || listProvince || listCity || filterLevel || filterName || listSearch" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:border-amber-500 hover:bg-amber-600" @click="resetCustomerFilters">
                <X class="h-4 w-4" /> 重置
              </button>
              <button class="flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm text-white transition-colors hover:bg-blue-700" @click="createCustomer">
                <UserPlus class="h-4 w-4" /> 新增客户
              </button>
            </div>
          </div>

          <div class="crm-data-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing" style="scrollbar-width:none" @mousedown="startTableDrag" @mousemove="moveTableDrag" @mouseup="endTableDrag" @mouseleave="endTableDrag">
            <table class="visit-grid-table customer-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm">
              <colgroup>
                <col style="width:48px;min-width:48px" />
                <col style="width:220px;min-width:220px" />
                <col style="width:190px;min-width:190px" />
                <col style="width:100px;min-width:100px" />
                <col style="width:130px;min-width:130px" />
                <col style="width:110px;min-width:110px" />
                <col style="width:120px;min-width:120px" />
                <col style="width:86px;min-width:86px" />
                <col style="width:120px;min-width:120px" />
                <col style="width:120px;min-width:120px" />
                <col style="width:150px;min-width:150px" />
              </colgroup>
              <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
                <tr class="border-b border-gray-100 bg-gray-50 text-center text-xs uppercase tracking-wide text-gray-500">
                  <th class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 py-1.5 text-center font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px">序号</th>
                  <th class="sticky left-[48px] z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:220px;min-width:220px;max-width:220px">客户名称</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">地理位置</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">等级</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">部门</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">业务员</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">历史成交</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">商机数</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">商机金额</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">今年成交</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">最近拜访时间</th>
                </tr>
                <tr class="border-b border-gray-100 bg-white text-center text-xs text-gray-500">
                  <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-white px-1 py-1 text-center shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px"></th>
                  <th class="sticky left-[48px] z-40 border-b border-r border-gray-100 bg-white px-2.5 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:220px;min-width:220px;max-width:220px">
                    <div :ref="el => setFilterRef('customer', el)" class="relative">
                      <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': filterName, 'is-open': dropdowns.customer }" @click="toggleFilter('customer')">
                        <span class="crm-filter-value">{{ filterDisplay(filterName, customerNameOptions, '') }}</span>
                        <span v-if="filterName" class="crm-filter-clear" @click.stop="clearFilter('customer')">×</span>
                      </button>
                      <div v-if="dropdowns.customer" class="crm-filter-menu w-[240px]">
                        <div class="crm-filter-search-wrap">
                          <input ref="customerFilterSearchInput" v-model.trim="filterSearchTerms.customer" class="crm-filter-search" placeholder="搜索客户" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'customer')" />
                        </div>
                        <button v-for="(option, index) in filteredFilterOptions('customer', customerNameOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.customer === index }" @click="selectFilter('customer', option)">
                          <span class="truncate">{{ option.label }}</span>
                        </button>
                        <div v-if="!filteredFilterOptions('customer', customerNameOptions).length" class="crm-filter-empty">无匹配客户</div>
                      </div>
                    </div>
                  </th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                    <div class="flex items-center justify-center gap-1">
                      <div :ref="el => setFilterRef('geoProvince', el)" class="relative">
                        <button type="button" class="crm-filter-trigger h-6 w-[88px] px-2 text-xs" :class="{ 'is-active': listProvince, 'is-open': dropdowns.geoProvince }" @click="toggleFilter('geoProvince')">
                          <span class="crm-filter-value">{{ filterDisplay(listProvince, listProvinceOptions, '省') }}</span>
                          <span v-if="listProvince" class="crm-filter-clear" @click.stop="clearFilter('geoProvince')">×</span>
                        </button>
                        <div v-if="dropdowns.geoProvince" class="crm-filter-menu w-[150px]">
                          <div class="crm-filter-search-wrap">
                            <input ref="provinceFilterSearchInput" v-model.trim="filterSearchTerms.geoProvince" class="crm-filter-search" placeholder="搜索省份" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'geoProvince')" />
                          </div>
                          <button v-for="(option, index) in filteredFilterOptions('geoProvince', listProvinceOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.geoProvince === index }" @click="selectFilter('geoProvince', option)">
                            <span class="truncate">{{ option.label }}</span>
                          </button>
                          <div v-if="!filteredFilterOptions('geoProvince', listProvinceOptions).length" class="crm-filter-empty">无匹配省份</div>
                        </div>
                      </div>
                      <div :ref="el => setFilterRef('geoCity', el)" class="relative">
                        <button type="button" :disabled="!listProvince" class="crm-filter-trigger h-6 w-[88px] px-2 text-xs" :class="{ 'is-active': listCity, 'is-open': dropdowns.geoCity }" @click="toggleFilter('geoCity')">
                          <span class="crm-filter-value">{{ filterDisplay(listCity, listCityOptions, '市') }}</span>
                          <span v-if="listCity" class="crm-filter-clear" @click.stop="clearFilter('geoCity')">×</span>
                        </button>
                        <div v-if="dropdowns.geoCity" class="crm-filter-menu w-[150px]">
                          <div class="crm-filter-search-wrap">
                            <input ref="cityFilterSearchInput" v-model.trim="filterSearchTerms.geoCity" class="crm-filter-search" placeholder="搜索城市" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'geoCity')" />
                          </div>
                          <button v-for="(option, index) in filteredFilterOptions('geoCity', listCityOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.geoCity === index }" @click="selectFilter('geoCity', option)">
                            <span class="truncate">{{ option.label }}</span>
                          </button>
                          <div v-if="!filteredFilterOptions('geoCity', listCityOptions).length" class="crm-filter-empty">无匹配城市</div>
                        </div>
                      </div>
                    </div>
                  </th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                    <div :ref="el => setFilterRef('level', el)" class="relative">
                      <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': filterLevel, 'is-open': dropdowns.level }" @click="toggleFilter('level')">
                        <span class="crm-filter-value">{{ filterDisplay(filterLevel, levelOptions, '') }}</span>
                        <span v-if="filterLevel" class="crm-filter-clear" @click.stop="clearFilter('level')">×</span>
                      </button>
                      <div v-if="dropdowns.level" class="crm-filter-menu w-[112px]">
                        <div class="crm-filter-search-wrap">
                          <input v-model.trim="filterSearchTerms.level" class="crm-filter-search" :placeholder="filterSearchPlaceholder('level')" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'level')" />
                        </div>
                        <button v-for="(option, index) in filteredFilterOptions('level', levelOptions)" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': filterActiveIndex.level === index }" @click="selectFilter('level', option)">
                          {{ option.label }}
                        </button>
                        <div v-if="!filteredFilterOptions('level', levelOptions).length" class="crm-filter-empty">无匹配等级</div>
                      </div>
                    </div>
                  </th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                    <div :ref="el => setFilterRef('dept', el)" class="relative">
                      <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': filterDept, 'is-open': dropdowns.dept }" @click="toggleFilter('dept')">
                        <span class="crm-filter-value">{{ filterDisplay(filterDept, deptOptions, '') }}</span>
                        <span v-if="filterDept" class="crm-filter-clear" @click.stop="clearFilter('dept')">×</span>
                      </button>
                      <div v-if="dropdowns.dept" class="crm-filter-menu w-[150px]">
                        <div class="crm-filter-search-wrap">
                          <input v-model.trim="filterSearchTerms.dept" class="crm-filter-search" :placeholder="filterSearchPlaceholder('dept')" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'dept')" />
                        </div>
                        <button v-for="(option, index) in filteredFilterOptions('dept', deptOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.dept === index }" @click="selectFilter('dept', option)">
                          <span class="truncate">{{ option.label }}</span>
                        </button>
                        <div v-if="!filteredFilterOptions('dept', deptOptions).length" class="crm-filter-empty">无匹配部门</div>
                      </div>
                    </div>
                  </th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                    <div :ref="el => setFilterRef('owner', el)" class="relative">
                      <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': filterOwner, 'is-open': dropdowns.owner }" @click="toggleFilter('owner')">
                        <span class="crm-filter-value">{{ filterDisplay(filterOwner, ownerOptions, '') }}</span>
                        <span v-if="filterOwner" class="crm-filter-clear" @click.stop="clearFilter('owner')">×</span>
                      </button>
                      <div v-if="dropdowns.owner" class="crm-filter-menu w-[132px]">
                        <div class="crm-filter-search-wrap">
                          <input ref="ownerFilterSearchInput" v-model.trim="filterSearchTerms.owner" class="crm-filter-search" placeholder="搜索业务员" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'owner')" />
                        </div>
                        <button v-for="(option, index) in filteredFilterOptions('owner', ownerOptions)" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': filterActiveIndex.owner === index }" @click="selectFilter('owner', option)">
                          {{ option.label }}
                        </button>
                        <div v-if="!filteredFilterOptions('owner', ownerOptions).length" class="crm-filter-empty">无匹配人员</div>
                      </div>
                    </div>
                  </th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1 text-center text-[11px] font-semibold text-green-600">{{ moneyWan(listTableSummary.wonAmount) }}</th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1 text-center text-[11px] font-semibold text-gray-600">{{ listTableSummary.oppCount }}</th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1 text-center text-[11px] font-semibold text-gray-700">{{ moneyWan(listTableSummary.oppAmount) }}</th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1 text-center text-[11px] font-semibold text-blue-600">{{ moneyWan(listTableSummary.wonThisYear) }}</th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="!pagedCustomers.length">
                  <td colspan="11" class="py-16 text-center text-gray-300">暂无数据</td>
                </tr>
                <tr
                  v-for="(r, i) in pagedCustomers"
                  :key="r.id"
                  class="group cursor-pointer border-t border-gray-50 transition-colors hover:bg-blue-50/40"
                  @click="event => rowClicked(event, () => openDetail(r))"
                >
                  <td class="sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-2 text-center text-gray-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:48px;min-width:48px;max-width:48px">{{ (listPage - 1) * pageSize + i + 1 }}</td>
                  <td class="sticky left-[48px] z-20 border-r border-gray-50 bg-white px-2.5 py-2 text-blue-600 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:220px;min-width:220px;max-width:220px"><div class="crm-line-clamp-3" :title="r.name">{{ r.name }}</div></td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-gray-600"><div class="crm-scroll-x" style="--crm-scroll-width: 9rem" :title="`${r.province} ${r.city}`"><span class="crm-scroll-x__inner">{{ r.province }} {{ r.city }}</span></div></td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-center"><span class="rounded-full px-2.5 py-1 text-xs" :class="levelClass(r.level)">{{ normalizeLevel(r.level) }}</span></td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-gray-600"><div class="crm-scroll-x" style="--crm-scroll-width: 8rem" :title="customerDepartmentLabel(r)"><span class="crm-scroll-x__inner">{{ customerDepartmentLabel(r) }}</span></div></td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-600">{{ r.owner }}</td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-center" :class="r.wonAmount > 0 ? 'text-green-600' : 'text-gray-600'">{{ moneyWan(r.wonAmount) }}</td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-600">{{ r.oppCount }}</td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-600">{{ moneyWan(r.oppAmount) }}</td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-center" :class="r.wonThisYear > 0 ? 'text-blue-600' : 'text-gray-600'">{{ moneyWan(r.wonThisYear) }}</td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-500"><div class="crm-scroll-x" style="--crm-scroll-width: 9rem" :title="r.lastActivity || '-'"><span class="crm-scroll-x__inner">{{ r.lastActivity || '-' }}</span></div></td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="relative flex shrink-0 items-center justify-center rounded-b-xl border-t border-gray-100 bg-white px-4 py-2">
            <div class="absolute left-4 hidden text-xs text-gray-500 sm:block">共 <span class="font-medium text-gray-700">{{ listFilteredCustomers.length }}</span> 条 · 每页 {{ pageSize }} 条</div>
            <div class="flex items-center gap-1 rounded-md border border-gray-100 bg-gray-50 p-0.5">
              <button class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="listPage <= 1" @click="listPage = Math.max(1, listPage - 1)">上一页</button>
              <template v-for="(p, i) in pageNumbers(listTotalPages, listPage)" :key="`${p}-${i}`">
                <span v-if="p === '...'" class="px-1.5 py-1 text-xs text-gray-400">...</span>
                <button v-else class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all" :class="p === listPage ? 'bg-white text-blue-600 shadow-sm ring-1 ring-gray-200/50' : 'text-gray-600 hover:bg-white hover:text-blue-600'" @click="listPage = p">{{ p }}</button>
              </template>
              <button class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="listPage >= listTotalPages" @click="listPage = Math.min(listTotalPages, listPage + 1)">下一页</button>
            </div>
          </div>
        </div>
      </div>
    </template>
  </div>

  <Teleport to="body">
    <div v-if="selectedCustomer" class="fixed inset-0 flex justify-end" :class="drawerOnly ? 'z-[100]' : 'z-50'">
      <div class="absolute inset-0 bg-black/30" v-backdrop-dismiss="requestCloseDetail" />
      <div class="crm-drawer-slide-in relative flex h-full w-full max-w-[50vw] flex-col bg-white shadow-xl" @click.stop>
        <div class="z-10 flex shrink-0 items-center justify-between border-b border-gray-200 px-5 py-4">
          <div class="flex items-center gap-3">
            <div class="flex h-9 w-9 items-center justify-center rounded-md border border-gray-200 bg-gray-50">
              <Building class="h-4.5 w-4.5 text-gray-700" />
            </div>
            <div>
              <h3 class="text-sm font-semibold text-gray-900">{{ selectedCustomer.name || '新增客户' }}</h3>
              <div v-if="!isCreatingCustomer" class="mt-1 flex flex-wrap items-center gap-1.5">
                <span class="rounded-md border px-2 py-0.5 text-xs" :class="levelBubbleColors[normalizeLevel(selectedCustomer.level)] || 'bg-gray-50 text-gray-600 border-gray-200'">{{ normalizeLevel(selectedCustomer.level) }}</span>
              </div>
            </div>
          </div>
          <button class="rounded-md p-1.5 transition-colors hover:bg-gray-100" @click="requestCloseDetail">
            <X class="h-4.5 w-4.5 text-gray-400" />
          </button>
        </div>

        <div class="z-10 shrink-0 border-b border-gray-200 bg-white px-5 pb-1">
          <div class="flex items-center gap-1 bg-white">
            <button
              v-for="tab in [
                { key: 'basic', label: '基础信息', icon: FileText },
                { key: 'visits', label: '拜访记录', icon: Calendar },
                { key: 'opportunities', label: '商机详情', icon: TrendingUp },
                { key: 'deals', label: '历史成交', icon: DollarSign },
              ]"
              :key="tab.key"
              class="flex h-9 w-[116px] shrink-0 items-center justify-center gap-1.5 rounded-md text-xs transition-all"
              :class="[
                drawerTab === tab.key ? 'border border-blue-200 bg-blue-50 text-blue-700' : 'text-gray-500 hover:bg-gray-50 hover:text-gray-700',
                isCreatingCustomer && tab.key !== 'basic' ? 'pointer-events-none opacity-40' : '',
              ]"
              @click="setDrawerTab(tab.key)"
            >
              <component :is="tab.icon" class="h-3.5 w-3.5" />{{ tab.label }}
            </button>
          </div>
        </div>

        <div class="flex flex-1 flex-col gap-4 bg-[#F6F7F9] px-6 pb-6 pt-3" :class="drawerTab === 'visits' || drawerTab === 'opportunities' ? 'overflow-hidden' : 'overflow-y-auto'" style="scrollbar-width:none">
          <template v-if="drawerTab === 'basic'">
            <div class="rounded-lg border border-gray-200 bg-white p-4 shadow-sm">
              <div class="grid grid-cols-2 gap-3">
                <div class="flex min-h-[50px] items-center justify-between gap-4 rounded-md border border-gray-200 bg-gray-50 px-4 py-2.5">
                  <div class="flex items-center gap-2 text-gray-500">
                    <Users class="h-4 w-4" />
                    <span class="text-xs font-medium">业务员</span>
                  </div>
                  <div v-if="editing" :ref="el => setFilterRef('formOwner', el)" class="relative w-36">
                    <button type="button" class="crm-filter-trigger h-8 w-full px-3 text-sm" :class="{ 'is-active': form.owner, 'is-open': dropdowns.formOwner }" @click="toggleFilter('formOwner')">
                      <span class="crm-filter-value">{{ filterDisplay(form.owner, formOwnerOptions, '请选择') }}</span>
                      <ChevronDown class="h-3.5 w-3.5 shrink-0 text-gray-400" />
                    </button>
                    <div v-if="dropdowns.formOwner" class="crm-filter-menu w-44">
                      <div class="crm-filter-search-wrap">
                        <input ref="formOwnerSearchInput" v-model.trim="filterSearchTerms.formOwner" class="crm-filter-search" placeholder="搜索业务员" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'formOwner')" />
                      </div>
                      <button
                        v-for="(option, index) in filteredFilterOptions('formOwner', formOwnerOptions)"
                        :key="option.value"
                        type="button"
                        class="crm-filter-option justify-start"
                        :class="{ 'is-selected': filterActiveIndex.formOwner === index }"
                        @click="selectFilter('formOwner', option)"
                      >
                        <span class="truncate">{{ option.label }}</span>
                      </button>
                      <div v-if="!filteredFilterOptions('formOwner', formOwnerOptions).length" class="crm-filter-empty">无匹配人员</div>
                    </div>
                  </div>
                  <div v-else class="min-w-0 max-w-[13rem] truncate text-right text-[15px] font-semibold text-gray-800" :title="selectedCustomer.owner || '-'">{{ selectedCustomer.owner || '-' }}</div>
                </div>
                <div class="flex min-h-[50px] items-center justify-between gap-4 rounded-md border border-gray-200 bg-gray-50 px-4 py-2.5">
                  <div class="flex items-center gap-2 text-gray-500">
                    <Building class="h-4 w-4" />
                    <span class="text-xs font-medium">所属部门</span>
                  </div>
                  <div class="min-w-0 max-w-[15rem] truncate text-right text-[15px] font-semibold text-gray-800" :title="(editing ? formDepartmentLabel() : customerDepartmentLabel(selectedCustomer)) || '-'">{{ (editing ? formDepartmentLabel() : customerDepartmentLabel(selectedCustomer)) || '-' }}</div>
                </div>
                <div class="col-span-2 rounded-md border border-gray-200 bg-gray-50 px-4 py-2.5">
                  <div class="mb-2 flex items-center gap-2 text-gray-500">
                    <Users class="h-4 w-4" />
                    <span class="text-xs font-medium">参与人员</span>
                  </div>
                  <div v-if="editing" ref="participantPickerRef" data-participant-picker class="relative">
                    <div class="flex min-h-[34px] flex-wrap items-center gap-1.5 rounded-md border border-gray-200 bg-white px-2 py-1.5 shadow-sm">
                      <span
                        v-for="name in form.participants || []"
                        :key="name"
                        class="inline-flex items-center gap-1 rounded-md border border-blue-100 bg-blue-50 px-2 py-0.5 text-xs font-medium text-blue-700"
                      >
                        {{ name }}
                        <button type="button" class="rounded-sm px-0.5 text-blue-400 hover:bg-blue-100 hover:text-blue-700" @click.stop="removeParticipant(name)">×</button>
                      </span>
                      <input
                        ref="participantSearchInput"
                        v-model.trim="participantSearch"
                        class="h-6 min-w-[8rem] flex-1 bg-transparent px-1 text-xs text-gray-700 outline-none"
                        placeholder="搜索或选择人员"
                        @focus="participantPickerOpen = true"
                        @keydown="onParticipantSearchKeydown"
                      />
                    </div>
                    <div v-if="participantPickerOpen" data-keyboard-menu class="crm-filter-menu z-[120] max-h-[276px] w-full min-w-[260px] overscroll-contain" @wheel.stop>
                      <button
                        v-for="(employee, index) in participantSuggestions"
                        :key="employee.userId"
                        data-keyboard-option
                        type="button"
                        class="crm-filter-option justify-start"
                        :class="{ 'is-selected': participantActiveIndex === index }"
                        @mousedown.prevent
                        @click="addParticipant(employee.name)"
                      >
                        <span class="min-w-0 flex-1 truncate text-left">{{ employee.name }}</span>
                        <span
                          class="ml-2 shrink-0 truncate text-[11px] font-medium"
                          :class="participantActiveIndex === index ? 'text-blue-100' : 'text-slate-400'"
                        >
                          {{ employee.departments.map(department => department.name).join(' / ') || '未分配部门' }}
                        </span>
                      </button>
                      <div v-if="!participantSuggestions.length" class="crm-filter-empty">无可选人员</div>
                    </div>
                  </div>
                  <div v-else class="flex min-h-[1.75rem] flex-wrap items-center gap-1.5">
                    <span
                      v-for="name in customerParticipants(selectedCustomer)"
                      :key="name"
                      class="rounded-md border border-blue-100 bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700"
                    >
                      {{ name }}
                    </span>
                    <span v-if="!customerParticipants(selectedCustomer).length" class="text-sm text-gray-400">-</span>
                  </div>
                </div>
              </div>
            </div>

            <div class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="mb-5 flex items-center gap-2">
                <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
                <h4 class="text-[13px] font-semibold text-gray-900">客户信息</h4>
              </div>
              <div class="grid grid-cols-2 gap-x-8 gap-y-3">
                <div class="border-b border-gray-50 py-2">
                  <p class="mb-0.5 text-xs text-gray-400">客户名称 <span class="text-red-500">*</span></p>
                  <input v-if="editing" v-model="form.name" class="w-full rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
                  <p v-else class="text-sm text-gray-800">{{ selectedCustomer.name }}</p>
                </div>
                <div class="border-b border-gray-50 py-2">
                  <p class="mb-0.5 text-xs text-gray-400">客户级别 <span class="text-red-500">*</span></p>
                  <div v-if="editing" class="mt-1 flex flex-wrap gap-1.5">
                    <label v-for="opt in ['A类客户', 'B类客户', 'C类客户']" :key="opt" class="inline-flex cursor-pointer items-center rounded-md border px-2.5 py-1 text-xs transition-all" :class="form.level === opt ? `${levelBubbleColors[opt]} ring-1 ring-current ring-offset-1` : 'border-gray-200 bg-white text-gray-500 hover:border-gray-300'">
                      <input v-model="form.level" type="radio" :value="opt" class="sr-only" />{{ opt }}
                    </label>
                  </div>
                  <span v-else class="inline-flex items-center rounded-md border px-2.5 py-1 text-xs" :class="levelBubbleColors[normalizeLevel(selectedCustomer.level)]">{{ normalizeLevel(selectedCustomer.level) }}</span>
                </div>
                <div class="border-b border-gray-50 py-2">
                  <p class="mb-0.5 text-xs text-gray-400">客户地址 <span class="text-red-500">*</span></p>
                  <div v-if="editing" class="grid grid-cols-2 gap-2">
                    <div :ref="el => setFilterRef('formProvince', el)" class="relative">
                      <button type="button" class="crm-filter-trigger h-8 w-full px-3 text-sm" :class="{ 'is-active': form.province, 'is-open': dropdowns.formProvince }" @click="toggleFilter('formProvince')">
                        <span class="crm-filter-value">{{ filterDisplay(form.province, formProvinceOptions, '请选择省份') }}</span>
                        <ChevronDown class="h-3.5 w-3.5 shrink-0 text-gray-400" />
                      </button>
                      <div v-if="dropdowns.formProvince" class="crm-filter-menu z-[120] w-40">
                        <div class="crm-filter-search-wrap">
                          <input ref="formProvinceSearchInput" v-model.trim="filterSearchTerms.formProvince" class="crm-filter-search" placeholder="搜索省份" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'formProvince')" />
                        </div>
                        <button
                          v-for="(option, index) in filteredFilterOptions('formProvince', formProvinceOptions)"
                          :key="option.value"
                          type="button"
                          class="crm-filter-option justify-start"
                          :class="{ 'is-selected': filterActiveIndex.formProvince === index }"
                          @click="selectFilter('formProvince', option)"
                        >
                          <span class="truncate">{{ option.label }}</span>
                        </button>
                        <div v-if="!filteredFilterOptions('formProvince', formProvinceOptions).length" class="crm-filter-empty">无匹配省份</div>
                      </div>
                    </div>
                    <div :ref="el => setFilterRef('formCity', el)" class="relative">
                      <button type="button" :disabled="!form.province" class="crm-filter-trigger h-8 w-full px-3 text-sm" :class="{ 'is-active': form.city, 'is-open': dropdowns.formCity }" @click="toggleFilter('formCity', !form.province)">
                        <span class="crm-filter-value">{{ filterDisplay(form.city, formCityOptions, '请选择城市') }}</span>
                        <ChevronDown class="h-3.5 w-3.5 shrink-0 text-gray-400" />
                      </button>
                      <div v-if="dropdowns.formCity" class="crm-filter-menu z-[120] w-40">
                        <div class="crm-filter-search-wrap">
                          <input ref="formCitySearchInput" v-model.trim="filterSearchTerms.formCity" class="crm-filter-search" placeholder="搜索城市" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'formCity')" />
                        </div>
                        <button
                          v-for="(option, index) in filteredFilterOptions('formCity', formCityOptions)"
                          :key="option.value"
                          type="button"
                          class="crm-filter-option justify-start"
                          :class="{ 'is-selected': filterActiveIndex.formCity === index }"
                          @click="selectFilter('formCity', option)"
                        >
                          <span class="truncate">{{ option.label }}</span>
                        </button>
                        <div v-if="!filteredFilterOptions('formCity', formCityOptions).length" class="crm-filter-empty">无匹配城市</div>
                      </div>
                    </div>
                  </div>
                  <p v-else class="text-sm text-gray-800">{{ selectedCustomer.province }} {{ selectedCustomer.city }}</p>
                </div>
                <div class="border-b border-gray-50 py-2">
                  <p class="mb-0.5 text-xs text-gray-400">详细地址 <span class="text-red-500">*</span></p>
                  <input v-if="editing" v-model="form.address" class="w-full rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
                  <p v-else class="text-sm text-gray-800">{{ selectedCustomer.address }}</p>
                </div>
              </div>
              <div class="mt-4 border-t border-gray-50 pt-4">
                <p class="mb-0.5 text-xs text-gray-400">备注 <span class="text-red-500">*</span></p>
                <textarea v-if="editing" v-model="form.remark" rows="2" class="w-full resize-none rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
                <p v-else class="text-sm text-gray-800">{{ selectedCustomer.remark || '暂无备注' }}</p>
              </div>
            </div>

            <div class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="mb-4 flex items-center gap-2">
                <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
                <h4 class="text-[13px] font-semibold text-gray-900">联系人</h4>
              </div>
              <div class="crm-data-scroll cursor-grab overflow-auto rounded-lg border border-gray-200 active:cursor-grabbing" style="scrollbar-width:none" @mousedown="startTableDrag" @mousemove="moveTableDrag" @mouseup="endTableDrag" @mouseleave="endTableDrag">
                <table class="w-full min-w-[820px] table-fixed border-separate border-spacing-0 select-none text-sm">
                  <colgroup>
                    <col style="width:160px;min-width:160px" />
                    <col style="width:180px;min-width:180px" />
                    <col style="width:180px;min-width:180px" />
                    <col style="width:140px;min-width:140px" />
                    <col style="width:160px;min-width:160px" />
                  </colgroup>
                  <thead>
                    <tr class="bg-gray-50 text-xs text-gray-500">
                      <th class="sticky left-0 z-40 border-b border-r border-gray-200 bg-gray-50 px-4 py-3 text-left font-medium shadow-[4px_0_12px_-5px_rgba(15,23,42,0.14)]">联系人姓名</th>
                      <th class="border-b border-r border-gray-200 bg-gray-50 px-4 py-3 text-left font-medium">手机</th>
                      <th class="border-b border-r border-gray-200 bg-gray-50 px-4 py-3 text-left font-medium">微信</th>
                      <th class="border-b border-r border-gray-200 bg-gray-50 px-4 py-3 text-left font-medium">职位</th>
                      <th class="sticky right-0 z-40 border-b border-l border-gray-200 bg-gray-50 px-4 py-3 text-center font-medium shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.14)]">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="ct in getContacts(selectedCustomer.id)" :key="ct.id" class="group text-gray-800 transition-colors hover:bg-blue-50/30">
                      <td class="sticky left-0 z-30 border-b border-r border-gray-200 bg-white px-4 py-2.5 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                        <input v-if="editingContactId === ct.id" v-model="contactForm.name" placeholder="姓名" class="w-full rounded-md border border-blue-200 bg-white px-2.5 py-1.5 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                        <span v-else class="font-medium"><span class="crm-scroll-x" style="--crm-scroll-width: 7rem" :title="ct.name"><span class="crm-scroll-x__inner">{{ ct.name }}</span></span></span>
                      </td>
                      <td class="border-b border-r border-gray-200 bg-white px-4 py-2.5 transition-colors group-hover:bg-blue-50">
                        <input v-if="editingContactId === ct.id" v-model="contactForm.phone" placeholder="手机号" class="w-full rounded-md border border-blue-200 bg-white px-2.5 py-1.5 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                        <span v-else class="flex items-center gap-1.5 text-gray-600"><Phone class="h-3.5 w-3.5 text-gray-400" />{{ ct.phone }}</span>
                      </td>
                      <td class="border-b border-r border-gray-200 bg-white px-4 py-2.5 transition-colors group-hover:bg-blue-50">
                        <input v-if="editingContactId === ct.id" v-model="contactForm.wechat" placeholder="微信号" class="w-full rounded-md border border-blue-200 bg-white px-2.5 py-1.5 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                        <span v-else class="text-gray-600"><span class="crm-scroll-x" style="--crm-scroll-width: 8rem" :title="ct.wechat"><span class="crm-scroll-x__inner">{{ ct.wechat }}</span></span></span>
                      </td>
                      <td class="border-b border-r border-gray-200 bg-white px-4 py-2.5 transition-colors group-hover:bg-blue-50">
                        <input v-if="editingContactId === ct.id" v-model="contactForm.position" placeholder="职位" class="w-full rounded-md border border-blue-200 bg-white px-2.5 py-1.5 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                        <span v-else class="inline-flex items-center rounded-md bg-gray-50 px-2 py-0.5 text-xs text-gray-600"><span class="crm-scroll-x" style="--crm-scroll-width: 7rem" :title="ct.position"><span class="crm-scroll-x__inner">{{ ct.position }}</span></span></span>
                      </td>
                      <td class="sticky right-0 z-30 border-b border-l border-gray-200 bg-white px-3 py-2.5 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                        <template v-if="editingContactId === ct.id">
                          <div v-if="confirmDeleteId === ct.id" class="flex items-center gap-1">
                            <span class="mr-1 whitespace-nowrap text-xs text-red-500">确认删除?</span>
                            <button class="shrink-0 rounded-md bg-red-50 p-1.5 text-red-600 transition-colors hover:bg-red-100" title="确认删除" @click="confirmDeleteContact"><Check class="h-3.5 w-3.5" /></button>
                            <button class="shrink-0 rounded-md bg-gray-100 p-1.5 text-gray-500 transition-colors hover:bg-gray-200" title="取消" @click="confirmDeleteId = null"><X class="h-3.5 w-3.5" /></button>
                          </div>
                          <div v-else class="flex items-center justify-center gap-1.5">
                            <button class="shrink-0 rounded-md bg-green-50 p-1.5 text-green-600 transition-colors hover:bg-green-100" title="确认" @click="saveContactEdit"><Check class="h-3.5 w-3.5" /></button>
                            <button class="shrink-0 rounded-md bg-gray-100 p-1.5 text-gray-500 transition-colors hover:bg-gray-200" title="取消" @click="cancelContactEdit"><X class="h-3.5 w-3.5" /></button>
                            <button class="shrink-0 rounded-md p-1.5 text-red-500 transition-colors hover:bg-red-50 hover:text-red-600" title="删除" @click="confirmDeleteId = ct.id"><Trash2 class="h-3.5 w-3.5" /></button>
                          </div>
                        </template>
                        <button v-else-if="!editingContactId && !newContact" class="mx-auto flex shrink-0 rounded-md bg-blue-50/50 p-1.5 text-blue-600 transition-colors hover:bg-blue-100" title="编辑" @click="startContactEdit(ct)">
                          <Pencil class="h-3.5 w-3.5" />
                        </button>
                      </td>
                    </tr>
                    <tr v-if="newContact" class="border-t border-blue-100 bg-blue-50/40 text-gray-800">
                      <td class="sticky left-0 z-30 border-b border-r border-blue-100 bg-blue-50 px-4 py-2.5 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)]"><input v-model="newContact.name" autofocus placeholder="姓名" class="w-full rounded-md border border-blue-200 bg-white px-2.5 py-1.5 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" /></td>
                      <td class="border-b border-r border-blue-100 bg-blue-50 px-4 py-2.5"><input v-model="newContact.phone" placeholder="手机号" class="w-full rounded-md border border-blue-200 bg-white px-2.5 py-1.5 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" /></td>
                      <td class="border-b border-r border-blue-100 bg-blue-50 px-4 py-2.5"><input v-model="newContact.wechat" placeholder="微信号" class="w-full rounded-md border border-blue-200 bg-white px-2.5 py-1.5 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" /></td>
                      <td class="border-b border-r border-blue-100 bg-blue-50 px-4 py-2.5"><input v-model="newContact.position" placeholder="职位" class="w-full rounded-md border border-blue-200 bg-white px-2.5 py-1.5 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" /></td>
                      <td class="sticky right-0 z-30 border-b border-l border-blue-100 bg-blue-50 px-3 py-2.5 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)]">
                        <div class="flex items-center justify-center gap-1.5">
                          <button class="shrink-0 rounded-md bg-green-50 p-1.5 text-green-600 transition-colors hover:bg-green-100" title="确认" @click="saveNewContact"><Check class="h-3.5 w-3.5" /></button>
                          <button class="shrink-0 rounded-md bg-gray-100 p-1.5 text-gray-500 transition-colors hover:bg-gray-200" title="取消" @click="newContact = null"><X class="h-3.5 w-3.5" /></button>
                        </div>
                      </td>
                    </tr>
                    <tr v-else-if="!editingContactId" class="group cursor-pointer border-t border-dashed border-gray-200 transition-colors hover:bg-blue-50/40" @click="newContact = { name: '', phone: '', wechat: '', position: '' }">
                      <td colspan="5" class="px-4 py-3">
                        <div class="flex items-center justify-center gap-2 text-gray-400 transition-colors group-hover:text-blue-600">
                          <div class="rounded-md bg-gray-100 p-1 transition-colors group-hover:bg-blue-100">
                            <UserPlus class="h-3.5 w-3.5" />
                          </div>
                          <span class="text-sm font-medium">添加新联系人</span>
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </template>

          <template v-else-if="drawerTab === 'visits'">
            <div class="relative flex min-h-0 flex-1 flex-col">
              <CrmVisitTable
                :visits="visitList"
                :customers="customerRecords"
                :salespeople="salespeople"
                :deleted-ids="deletedVisitIds"
                :page-size="pageSize"
                :fixed-customer-id="selectedCustomer.id"
                :fixed-customer-name="selectedCustomer.name"
                hide-customer-column
                :show-toolbar="false"
                @row-click="visit => visitDetail = visit"
              />
            </div>
          </template>

          <template v-else-if="drawerTab === 'opportunities'">
            <div class="-mx-2 relative flex min-h-0 flex-1 flex-col">
              <CrmOpportunityFunnel sub-page="crm-opportunity-overview" :customer-id="selectedCustomer.id" />
            </div>
          </template>

          <template v-else-if="drawerTab === 'deals'">
            <div class="space-y-4">
              <div v-if="!wonOpportunities.length" class="rounded-lg border border-gray-200 bg-white p-10 text-center shadow-sm">
                <DollarSign class="mx-auto mb-3 h-10 w-10 text-gray-200" />
                <p class="text-sm text-gray-400">暂无成交记录</p>
              </div>
              <template v-else>
                <div class="flex items-center gap-6 rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
                  <div class="flex h-12 w-12 items-center justify-center rounded-md bg-green-50">
                    <DollarSign class="h-6 w-6 text-green-600" />
                  </div>
                  <div>
                    <p class="text-xs text-gray-400">累计成交金额</p>
                    <p class="text-xl text-green-600">{{ moneyWan(totalWonAmount) }}</p>
                  </div>
                  <div class="ml-auto text-right">
                    <p class="text-xs text-gray-400">成交笔数</p>
                    <p class="text-xl text-gray-800">{{ wonOpportunities.length }}</p>
                  </div>
                </div>
                <div class="crm-data-scroll cursor-grab overflow-auto rounded-lg border border-gray-200 bg-white shadow-sm active:cursor-grabbing" style="scrollbar-width:none" @mousedown="startTableDrag" @mousemove="moveTableDrag" @mouseup="endTableDrag" @mouseleave="endTableDrag">
                  <table class="w-full select-none text-sm">
                    <thead class="bg-gray-50/80">
                      <tr class="border-b border-gray-100 text-xs text-gray-500">
                        <th class="px-4 py-3 text-left font-medium">商机名称</th>
                        <th class="px-4 py-3 text-left font-medium">成交金额</th>
                        <th class="px-4 py-3 text-left font-medium">成交日期</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="o in wonOpportunities" :key="o.id" class="border-b border-gray-50 text-gray-800 transition-colors last:border-0 hover:bg-green-50/30">
                        <td class="whitespace-nowrap px-4 py-2.5"><div class="crm-scroll-x" style="--crm-scroll-width: 16rem" :title="o.name"><span class="crm-scroll-x__inner">{{ o.name }}</span></div></td>
                        <td class="px-4 py-2.5 text-green-600">{{ moneyWan(o.ourAmount ?? o.amount) }}</td>
                        <td class="px-4 py-2.5 text-xs text-gray-500">{{ o.expectedCloseDate?.slice(0, 10) || '-' }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </template>
            </div>
          </template>
        </div>

        <div v-if="customerSaveError" class="shrink-0 border-t border-red-100 bg-red-50 px-5 py-2 text-center text-xs font-medium text-red-600">
          {{ customerSaveError }}
        </div>
        <div v-if="drawerTab === 'basic'" class="flex shrink-0 justify-center border-t border-gray-200 bg-white px-5 py-3">
          <button v-if="!editing" class="flex items-center gap-1.5 rounded-md border border-blue-200 px-6 py-2 text-sm text-blue-600 transition-colors hover:bg-blue-50 hover:text-blue-700" @click="startEdit">
            <Pencil class="h-3.5 w-3.5" />编辑
          </button>
          <div v-else class="flex gap-3">
            <button class="flex items-center gap-1.5 rounded-md bg-blue-600 px-6 py-2 text-sm text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300" :disabled="!isCustomerInfoComplete" @click="saveEdit">
              <Save class="h-4 w-4" />保存
            </button>
            <button class="flex items-center gap-1.5 rounded-md bg-gray-100 px-6 py-2 text-sm text-gray-600 transition-colors hover:bg-gray-200" @click="cancelEdit">
              <XCircle class="h-4 w-4" />取消
            </button>
          </div>
        </div>
      </div>

      <div v-if="closeConfirmOpen" class="absolute inset-0 z-[120] flex items-center justify-center bg-black/20" v-backdrop-dismiss="cancelCloseDetail">
        <div class="w-[320px] rounded-lg border border-gray-200 bg-white p-5 shadow-xl" @click.stop>
          <div class="text-sm font-semibold text-gray-900">是否放弃修改</div>
          <p class="mt-2 text-xs leading-5 text-gray-500">当前客户信息存在未保存的修改，关闭后这些内容不会保留。</p>
          <div class="mt-5 flex justify-end gap-2">
            <button class="rounded-md bg-blue-600 px-4 py-1.5 text-sm text-white hover:bg-blue-700" @click="cancelCloseDetail">继续编辑</button>
            <button class="rounded-md bg-red-600 px-4 py-1.5 text-sm text-white hover:bg-red-700" @click="confirmCloseDetail">确认放弃</button>
          </div>
        </div>
      </div>
    </div>
  </Teleport>

  <CrmVisitDetailDrawer
    :visit="visitDetail"
    :customers="customerRecords"
    :salespeople="salespeople"
    :deleted-ids="deletedVisitIds"
    @close="visitDetail = null"
    @update="handleVisitDetailUpdate"
    @delete="deleteVisit"
    @restore="restoreVisit"
  />

  <Teleport to="body">
    <template v-if="false && visitDetail">
      <div class="fixed inset-0 z-[60] bg-black/20" v-backdrop-dismiss="() => { visitDetail = null }" />
      <div class="crm-drawer-slide-in fixed right-0 top-0 z-[70] flex h-full w-[420px] max-w-[90vw] flex-col bg-white shadow-xl">
        <div class="flex shrink-0 items-center justify-between border-b border-gray-100 px-5 py-4">
          <h3 class="text-sm text-gray-900">拜访详情</h3>
          <button class="rounded-full p-1.5 transition-colors hover:bg-gray-100" @click="visitDetail = null">
            <X class="h-4.5 w-4.5 text-gray-400" />
          </button>
        </div>
        <div class="flex-1 space-y-4 overflow-y-auto p-5" style="scrollbar-width:none">
          <div><label class="mb-1 block text-sm text-gray-600">拜访时间</label><div class="text-sm text-gray-800">{{ visitDetail.startTime }}</div></div>
          <div><label class="mb-1 block text-sm text-gray-600">客户名称</label><div class="text-sm text-gray-800">{{ visitDetail.customerName }}</div></div>
          <div><label class="mb-1 block text-sm text-gray-600">拜访人员</label><div class="text-sm text-gray-800">{{ visitDetail.visitor }}</div></div>
          <div><label class="mb-1 block text-sm text-gray-600">拜访目的</label><div class="text-sm text-gray-800">{{ visitDetail.purpose }}</div></div>
          <div>
            <label class="mb-1 block text-sm text-gray-600">当前定位</label>
            <div class="flex items-center gap-2 text-sm text-gray-600"><Navigation class="h-4 w-4 text-blue-600" /> {{ visitDetail.address }}</div>
          </div>
          <div><label class="mb-1 block text-sm text-gray-600">备注</label><div class="text-sm text-gray-800">{{ visitDetail.summary || '-' }}</div></div>
          <div v-if="visitDetail.feedback"><label class="mb-1 block text-sm text-gray-600">反馈</label><div class="text-sm text-gray-800">{{ visitDetail.feedback }}</div></div>
        </div>
      </div>
    </template>
  </Teleport>
</template>
