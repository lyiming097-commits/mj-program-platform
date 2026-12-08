<script setup>
import CrmCustomerAddressFields from './CrmCustomerAddressFields.vue';
import { customerAddressFields, customerCountryError, customerAddressLabel } from './customer-address.js';
import { matchesRegion, regionOptions, useRegionDirectory, regionDirectory } from './region-directory.js';
useRegionDirectory();
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import CrmCustomerRegistryFields from './CrmCustomerRegistryFields_web.vue';
import { customerRegistryErrors } from './customer-registry-validation_web.js';
import VChart from 'vue-echarts';
import { use, registerMap } from 'echarts/core';
import { MapChart } from 'echarts/charts';
import { TooltipComponent, VisualMapComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import {
  Building,
  Check,
  ChevronDown,
  ChevronLeft,
  DollarSign,
  History,
  Navigation,
  Pencil,
  Phone,
  RotateCcw,
  Save,
  Search,
  Trash2,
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
} from './mock-data_phone.js';
import CrmVisitTable from './CrmCustomerLocalVisitTable_phone.vue';
import CrmVisitDetailDrawer from './CrmCustomerLocalVisitDetailDrawer_phone.vue';
import CrmHistoryDrawer from './CrmCustomerLocalHistoryDrawer_phone.vue';
import { keepKeyboardHighlightVisible, resetKeyboardMenuScroll } from './keyboard-scroll_phone.js';
import { createDepartmentOrderMap, departmentOrderValue, sortDepartmentNamesByOrder, sortDepartmentsByOrder } from './department-order_phone.js';
import {
  deleteCustomer,
  loadCrmEmployeeDirectory,
  loadCustomer,
  loadCustomerCategories,
  loadCustomerContacts,
  loadCustomerNameOptions,
  loadCustomers,
  loadDeletedCustomers,
  loadOpportunities,
  loadVisits,
  restoreCustomer,
  saveCustomer,
  saveCustomerContacts,
  transferCustomers,
} from './crm-api_phone.js';
import { loadLoginSession } from '@/session';
import { GLOBAL_FILTER_DISMISS_EVENT, markMobileBackHandled, MOBILE_BACK_REQUEST_EVENT } from '@/router-lite';
import {
  visitList,
  deletedVisitIds,
  setVisits,
  updateVisit,
  deleteVisit,
  restoreVisit,
} from './visit-state_phone.js';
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
  crmDepartments: {
    type: Array,
    default: () => [],
  },
  enabledCrmDepartments: {
    type: Array,
    default: () => [],
  },
});
const emit = defineEmits(['detail-target-consumed', 'customer-created', 'close']);

const customerLevelChoices = ['A类客户', 'B类客户', 'C类客户', '未定级'];
const channelLevels = ['全部', ...customerLevelChoices];
const pageSize = 20;
const session = ref(loadLoginSession() || {});

const emptyCustomerForm = () => ({
  name: '',
  taxNumber: '',
  bankName: '',
  bankAccount: '',
  businessAddress: '',
  businessPhone: '',
  level: '未定级',
  categoryLevel1Id: '',
  categoryLevel2Id: '',
  categoryLevel1: '',
  categoryLevel2: '',
  ...customerAddressFields(),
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
const customerFiltersOpen = ref(false);

const customerRecords = ref([...(Array.isArray(props.externalCustomers) ? props.externalCustomers : [])]);
const customerListTotal = ref(Array.isArray(props.externalCustomers) ? props.externalCustomers.length : 0);
const customerListSummary = ref({ wonAmount: 0, oppCount: 0, oppAmount: 0, wonThisYear: 0 });
const customerFilterOptions = ref({ departments: [], owners: [], customers: [], provinces: [], citiesByProvince: {} });
const customerListRequestSeq = ref(0);
const customerListCacheKey = ref('');
const customerListPageCache = ref(new Map());
const customerListPrefetchingPages = ref(new Set());
const customerNameRemoteOptions = ref([]);
const customerNameReferenceRecords = ref([]);
const customerNameReferenceLoading = ref(false);
const customerNameReferenceLoaded = ref(false);
const customerNameOptionLoading = ref(false);
const customerNameOptionSeq = ref(0);
let customerNameOptionTimer = null;
const deletedCustomers = ref([]);
const crmLoading = ref(false);
const crmError = ref('');
const customerSaveError = ref('');
const customerRequiredToastOpen = ref(false);
let customerRequiredToastTimer = null;
const recycleMode = ref(false);
const recycleBinLoading = ref(false);
const recycleBinError = ref('');
const deletingCustomer = ref(false);
const customerDeleteConfirmOpen = ref(false);
const restoringCustomerId = ref('');
const crmEmployees = ref([]);
const crmTransferEmployees = ref([]);
const crmDirectoryLoading = ref(false);
const crmDepartmentScope = ref([]);
const crmEnabledDepartmentOrder = ref([]);
const crmEditableOwnerNames = ref([]);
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
const customerHistoryOpen = ref(false);
const missingCustomerFields = ref(new Set());
const customerVisitLoadingIds = ref(new Set());
const customerOpportunityLoadingIds = ref(new Set());
const customerCategoryRows = ref([]);
const customerCategoryLoading = ref(false);
const customerCategoryLoaded = ref(false);

const vFilterYear = ref(String(new Date().getFullYear()));
const vFilterMonth = ref('all');
const vFilterDay = ref('all');
const vFilterDept = ref('all');
const vVisitorSearch = ref('');

const mapLevel = ref('全部');
const mapDept = ref('');
const mapOwner = ref('');
const mapMetric = ref('客户数量');
const mapFiltersOpen = ref(false);
const selectedProvince = ref(null);
const selectedCity = ref(null);
const mapLoaded = ref(false);
const mapError = ref(false);
const drawerCustomerFromMap = ref(null);
const mapPage = ref(1);
const mapDrillClickGuardUntil = ref(0);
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
const mapTouch = reactive({
  active: false,
  mode: '',
  moved: false,
  startDistance: 0,
  startScale: minMapScale,
  startX: 0,
  startY: 0,
  originX: 50,
  originY: 50,
  width: 1,
  height: 1,
});
const mapMetricOptions = ['客户数量', '商机金额', '成交金额'];

const isCustomerMapPage = computed(() => props.subPage === 'crm-customer-map');
const isPublicCustomerPage = computed(() => props.subPage === 'crm-customer-public');
const isServerCustomerListPage = computed(() => !isCustomerMapPage.value && !recycleMode.value);
const customerListTitle = computed(() => {
  if (recycleMode.value) return '客户回收站';
  if (isPublicCustomerPage.value) return '公海客户';
  return '客户列表';
});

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
const manuallyRemovedParticipantNames = ref(new Set());
const suppressOwnerParticipantMerge = ref(false);
const bulkTransferOpen = ref(false);
const bulkTransferConfirmOpen = ref(false);
const bulkTransferSubmitting = ref(false);
const bulkTransferError = ref('');
const bulkTransferOwnerSearchInput = ref(null);
const bulkTransferDepartmentSearchInput = ref(null);
const bulkTransferTarget = reactive({
  ownerUserId: '',
  owner: '',
  department: '',
});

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

function normalizeCustomerNameForDedupe(value) {
  let text = String(value || '').trim().toLowerCase();
  if (!text) return '';
  text = text
    .replace(/[（）()【】[\]{}《》〈〉"'“”‘’.,，。;；:：、\s\-—_/\\|+·•]/g, '')
    .replace(/(有限责任公司|股份有限公司|集团有限公司|有限公司|公司)$/g, '');
  return text;
}

function levenshteinDistance(a, b) {
  if (a === b) return 0;
  if (!a) return b.length;
  if (!b) return a.length;
  const previous = Array.from({ length: b.length + 1 }, (_, index) => index);
  const current = Array.from({ length: b.length + 1 }, () => 0);
  for (let i = 1; i <= a.length; i += 1) {
    current[0] = i;
    for (let j = 1; j <= b.length; j += 1) {
      current[j] = Math.min(
        previous[j] + 1,
        current[j - 1] + 1,
        previous[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1),
      );
    }
    previous.splice(0, previous.length, ...current);
  }
  return previous[b.length];
}

function lcsLength(a, b) {
  if (!a || !b) return 0;
  const row = Array.from({ length: b.length + 1 }, () => 0);
  for (let i = 1; i <= a.length; i += 1) {
    let prev = 0;
    for (let j = 1; j <= b.length; j += 1) {
      const tmp = row[j];
      row[j] = a[i - 1] === b[j - 1] ? prev + 1 : Math.max(row[j], row[j - 1]);
      prev = tmp;
    }
  }
  return row[b.length];
}

function customerNameSimilarityScore(query, name) {
  const q = normalizeCustomerNameForDedupe(query);
  const n = normalizeCustomerNameForDedupe(name);
  if (q.length < 2 || !n) return 0;
  if (q === n) return 1000;
  const maxLen = Math.max(q.length, n.length);
  const minLen = Math.min(q.length, n.length);
  const distanceScore = Math.max(0, 1 - levenshteinDistance(q, n) / maxLen) * 300;
  const lcsScore = (lcsLength(q, n) / minLen) * 260;
  const containsScore = n.includes(q) || q.includes(n) ? 360 : 0;
  const sharedChars = [...new Set(q)].filter(char => n.includes(char)).length;
  const overlapScore = (sharedChars / Math.max(1, new Set(q).size)) * 120;
  return containsScore + distanceScore + lcsScore + overlapScore - Math.abs(q.length - n.length) * 2;
}

function buildCustomerNameDuplicateSuggestions(query, records, currentCustomerId = '') {
  const normalizedQuery = normalizeCustomerNameForDedupe(query);
  if (normalizedQuery.length < 2) return [];
  const currentId = String(currentCustomerId || '');
  return records
    .filter(customer => customer?.name && String(customer.id || '') !== currentId)
    .map(customer => {
      const normalizedName = normalizeCustomerNameForDedupe(customer.name);
      const exact = normalizedName === normalizedQuery;
      const score = customerNameSimilarityScore(query, customer.name);
      return { customer, exact, score };
    })
    .filter(item => item.exact || item.score >= 320)
    .sort((a, b) => Number(b.exact) - Number(a.exact) || b.score - a.score || String(a.customer.name).localeCompare(String(b.customer.name), 'zh-Hans-CN'))
    .slice(0, 5);
}

function levelClass(level) {
  const lv = normalizeLevel(level);
  if (lv === 'A类客户') return 'bg-red-50 text-red-600';
  if (lv === 'B类客户') return 'bg-orange-50 text-orange-600';
  return 'bg-gray-100 text-gray-600';
}

function customerCardLevelTone(level) {
  const lv = normalizeLevel(level);
  if (lv === 'A类客户') return 'is-a';
  if (lv === 'B类客户') return 'is-b';
  if (lv === 'C类客户') return 'is-c';
  return 'is-unrated';
}

const levelBubbleColors = {
  'A类客户': 'bg-red-50 text-red-600 border-red-200',
  'B类客户': 'bg-orange-50 text-orange-600 border-orange-200',
  'C类客户': 'bg-gray-50 text-gray-600 border-gray-200',
  '未定级': 'bg-gray-50 text-gray-600 border-gray-200',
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

function normalizeCrmDepartment(item) {
  const id = String(item.deptId ?? item.id ?? '').trim();
  const name = String(item.name || id).trim();
  const sortOrder = Number(item.sortOrder);
  return id || name ? { id, name, sortOrder: Number.isFinite(sortOrder) ? sortOrder : 0 } : null;
}

function normalizeCrmDepartments(items = []) {
  const seen = new Set();
  return (Array.isArray(items) ? items : [])
    .map(normalizeCrmDepartment)
    .filter(Boolean)
    .filter(department => {
      const key = department.id || department.name;
      if (!key || seen.has(key)) return false;
      seen.add(key);
      return true;
    });
}

const allowedCrmDepartmentNames = computed(() => new Set(
  (crmDepartmentScope.value.length ? crmDepartmentScope.value : normalizeCrmDepartments(props.crmDepartments))
    .map(department => department.name)
    .filter(Boolean),
));
const crmDepartmentOrderMap = computed(() => createDepartmentOrderMap(
  crmEnabledDepartmentOrder.value.length ? crmEnabledDepartmentOrder.value : normalizeCrmDepartments(props.enabledCrmDepartments),
));

function filterDepartmentsByCrmScope(departmentsForEmployee = []) {
  const allowedNames = allowedCrmDepartmentNames.value;
  if (!allowedNames.size) return [];
  return sortDepartmentsByOrder(departmentsForEmployee.filter(department => allowedNames.has(department.name)), crmDepartmentOrderMap.value);
}

function filterDepartmentsByCrmEnabledScope(departmentsForEmployee = []) {
  const enabledNames = new Set(
    (crmEnabledDepartmentOrder.value.length ? crmEnabledDepartmentOrder.value : normalizeCrmDepartments(props.enabledCrmDepartments))
      .map(department => department.name)
      .filter(Boolean),
  );
  if (!enabledNames.size) return [];
  return sortDepartmentsByOrder(departmentsForEmployee.filter(department => enabledNames.has(department.name)), crmDepartmentOrderMap.value);
}

async function loadCrmDirectory() {
  crmDirectoryLoading.value = true;
  try {
    const data = await loadCrmEmployeeDirectory();
    crmEmployees.value = (data.items || []).map(normalizeCrmEmployee).filter(employee => employee.userId && employee.name);
    crmTransferEmployees.value = (data.crmTransferEmployees || data.items || []).map(normalizeCrmEmployee).filter(employee => employee.userId && employee.name);
    crmDepartmentScope.value = normalizeCrmDepartments(data.crmDepartments || []);
    crmEditableOwnerNames.value = Array.isArray(data.crmEditableOwnerNames) ? data.crmEditableOwnerNames : [];
    if (Array.isArray(data.enabledCrmDepartments)) {
      crmEnabledDepartmentOrder.value = normalizeCrmDepartments(data.enabledCrmDepartments);
    }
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
  return crmAssignableEmployees.value.find(employee => employee.name === normalizedName || employee.displayName === normalizedName) || null;
}

function findAssignableEmployeeByUserId(userId) {
  const normalizedUserId = String(userId || '').trim();
  if (!normalizedUserId) return null;
  return crmAssignableEmployees.value.find(employee => employee.userId === normalizedUserId) || null;
}

function findDepartmentByName(name, source = crmDepartmentScope.value) {
  const normalizedName = String(name || '').trim();
  if (!normalizedName) return null;
  return (Array.isArray(source) ? source : []).find(department => department.name === normalizedName) || null;
}

function findCurrentEmployee() {
  const userId = String(session.value?.userId || '').trim();
  if (!userId) return null;
  return crmEmployees.value.find(employee => employee.userId === userId) || null;
}

function employeeDepartmentsByName(name) {
  return filterDepartmentsByCrmEnabledScope(findEmployeeByName(name)?.departments || []);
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

function ownerDepartmentOrderValue(ownerName, rows = tableCustomerRows.value) {
  const departments = employeeDepartmentsByName(ownerName);
  if (departments.length) {
    return Math.min(...departments.map(department => departmentOrderValue(department, crmDepartmentOrderMap.value)));
  }
  const normalizedOwner = String(ownerName || '').trim();
  const rowDepartmentNames = sortDepartmentNamesByOrder([...new Set((rows || [])
    .filter(row => String(row?.owner || '').trim() === normalizedOwner)
    .flatMap(customerDepartmentNames)
    .filter(Boolean))], crmDepartmentOrderMap.value);
  if (rowDepartmentNames.length) {
    return departmentOrderValue({ name: rowDepartmentNames[0] }, crmDepartmentOrderMap.value);
  }
  return 10_000_000;
}

function sortOwnerNamesByDepartmentOrder(names = [], rows = tableCustomerRows.value) {
  return [...new Set((Array.isArray(names) ? names : []).map(name => String(name || '').trim()).filter(Boolean))]
    .sort((a, b) => {
      const orderDiff = ownerDepartmentOrderValue(a, rows) - ownerDepartmentOrderValue(b, rows);
      if (orderDiff !== 0) return orderDiff;
      return a.localeCompare(b, 'zh-Hans-CN');
    });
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

function participantUserIdsForNames(names = []) {
  return normalizeParticipantNames(names)
    .map(name => findEmployeeByName(name)?.userId || '')
    .filter(Boolean);
}

function clearManualParticipantRemovals() {
  manuallyRemovedParticipantNames.value = new Set();
}

function assignCustomerForm(values) {
  suppressOwnerParticipantMerge.value = true;
  Object.assign(form, { registryProfile: null, ...values });
  nextTick(() => {
    suppressOwnerParticipantMerge.value = false;
  });
}

function rememberManualParticipantRemoval(name) {
  const normalized = String(name || '').trim();
  if (!normalized) return;
  const next = new Set(manuallyRemovedParticipantNames.value);
  next.add(normalized);
  manuallyRemovedParticipantNames.value = next;
}

function forgetManualParticipantRemoval(name) {
  const normalized = String(name || '').trim();
  if (!normalized) return;
  const next = new Set(manuallyRemovedParticipantNames.value);
  next.delete(normalized);
  manuallyRemovedParticipantNames.value = next;
}

function mergeOwnerChangeParticipants(previousOwner, nextOwner) {
  if (!editing.value || suppressOwnerParticipantMerge.value) return;
  const oldOwner = String(previousOwner || '').trim();
  const newOwner = String(nextOwner || '').trim();
  if (oldOwner === newOwner) return;
  const currentParticipants = normalizeParticipantNames(form.participants);
  if (!oldOwner && !currentParticipants.length) return;
  const removed = manuallyRemovedParticipantNames.value;
  const merged = [...currentParticipants];
  [oldOwner, newOwner].forEach(name => {
    if (!name || removed.has(name) || !participantOptions.value.includes(name) || merged.includes(name)) return;
    merged.push(name);
  });
  form.participants = normalizeParticipantNames(merged);
}

function setOwner(employee) {
  const nextOwner = employeeLabel(employee);
  form.owner = nextOwner;
  form.department = filterDepartmentsByCrmEnabledScope(employee?.departments || [])
    .map(department => department.name)
    .filter(Boolean)
    .join(' / ');
}

const crmAssignableEmployees = computed(() => {
  const seen = new Set();
  return [...crmTransferEmployees.value, ...crmEmployees.value].filter(employee => {
    const userId = String(employee?.userId || '').trim();
    if (!userId || seen.has(userId)) return false;
    seen.add(userId);
    return true;
  });
});
const crmEnabledEmployees = computed(() => crmAssignableEmployees.value.filter(employee => filterDepartmentsByCrmEnabledScope(employee.departments || []).length));
const participantOptions = computed(() => crmEnabledEmployees.value.map(employee => employee.name).filter(Boolean));

const participantSuggestions = computed(() => {
  const q = participantSearch.value.trim().toLowerCase();
  const selected = new Set(form.participants || []);
  return crmEnabledEmployees.value
    .filter(employee => !selected.has(employee.name))
    .filter(employee => !q || employee.name.toLowerCase().includes(q) || employee.userId.toLowerCase().includes(q));
});

const participantKeyboardOptions = computed(() => {
  return participantSuggestions.value.map(employee => ({ value: employee.name, isNew: false }));
});

const editCityOptions = computed(() => cities[form.province] || []);
const canEditSelectedCustomerOwner = computed(() => isCreatingCustomer.value || selectedCustomer.value?.canEditOwner !== false);
const ownerEmployeeOptions = computed(() => crmEnabledEmployees.value);
const selectedOwnerDepartments = computed(() => employeeDepartmentsByName(form.owner));
const formOwnerOptions = computed(() => ownerEmployeeOptions.value.map(employee => ({ value: employee.name, label: employee.name })));
const formDepartmentOptions = computed(() => {
  const departmentsForOwner = selectedOwnerDepartments.value.length
    ? selectedOwnerDepartments.value
    : (crmEnabledDepartmentOrder.value.length ? crmEnabledDepartmentOrder.value : crmDepartmentScope.value);
  return departmentsForOwner.map(department => ({ value: department.name, label: department.name }));
});
const bulkTransferOwnerOptions = computed(() => crmTransferEmployees.value.map(employee => ({
  value: employee.userId,
  label: employee.name,
  employee,
})));
const selectedBulkTransferEmployee = computed(() => (
  findAssignableEmployeeByUserId(bulkTransferTarget.ownerUserId)
));
const bulkTransferDepartmentOptions = computed(() => (
  filterDepartmentsByCrmEnabledScope(selectedBulkTransferEmployee.value?.departments || []).map(department => ({
    value: department.name,
    label: department.name,
  }))
));
const formProvinceOptions = computed(() => regionOptions());
const formCityOptions = computed(() => editCityOptions.value.map(value => ({ value, label: value })));
const customerCategoryLevel1Options = computed(() => customerCategoryRows.value.map(item => ({ value: item.id, label: item.name })));
const selectedCustomerCategoryLevel1 = computed(() => customerCategoryRows.value.find(item => item.id === form.categoryLevel1Id) || null);
const customerCategoryLevel2Options = computed(() => {
  const parent = selectedCustomerCategoryLevel1.value;
  if (!parent) return [];
  return parent.children.map(child => ({ value: child.id, label: child.name }));
});
const selectedCustomerCategoryLevel2 = computed(() => {
  const parent = selectedCustomerCategoryLevel1.value;
  if (!parent) return null;
  return parent.children.find(child => child.id === form.categoryLevel2Id) || null;
});

function normalizeCustomerCategoryRows(rows = []) {
  return (Array.isArray(rows) ? rows : [])
    .map((item, index) => {
      const id = String(item?.id || item?.categoryId || '').trim();
      const name = String(item?.name || '').trim();
      if (!id || !name) return null;
      return {
        id,
        name,
        sortOrder: Number(item?.sortOrder ?? index),
        children: (Array.isArray(item?.children) ? item.children : [])
          .map((child, childIndex) => {
            const childId = String(child?.id || child?.categoryId || '').trim();
            const childName = String(child?.name || '').trim();
            if (!childId || !childName) return null;
            return {
              id: childId,
              name: childName,
              parentId: id,
              sortOrder: Number(child?.sortOrder ?? childIndex),
            };
          })
          .filter(Boolean)
          .sort((a, b) => a.sortOrder - b.sortOrder),
      };
    })
    .filter(Boolean)
    .sort((a, b) => a.sortOrder - b.sortOrder);
}

function resolveCustomerCategoryIds(customer = {}) {
  const level1Id = String(customer.categoryLevel1Id || '').trim();
  const level2Id = String(customer.categoryLevel2Id || '').trim();
  const level1Name = String(customer.categoryLevel1 || '').trim();
  const level2Name = String(customer.categoryLevel2 || '').trim();
  const level1 = customerCategoryRows.value.find(item => (
    (level1Id && item.id === level1Id) || (!level1Id && level1Name && item.name === level1Name)
  ));
  const level2 = level1?.children.find(child => (
    (level2Id && child.id === level2Id) || (!level2Id && level2Name && child.name === level2Name)
  ));
  return {
    categoryLevel1Id: level1?.id || level1Id,
    categoryLevel2Id: level2?.id || level2Id,
  };
}

async function loadCustomerCategoryOptions({ force = false } = {}) {
  if (customerCategoryLoading.value || (customerCategoryLoaded.value && !force)) return;
  customerCategoryLoading.value = true;
  try {
    customerCategoryRows.value = normalizeCustomerCategoryRows(await loadCustomerCategories());
    customerCategoryLoaded.value = true;
  } catch {
    if (!customerCategoryLoaded.value) customerCategoryRows.value = [];
  } finally {
    customerCategoryLoading.value = false;
  }
}

function customerRequiredFieldKeys() {
  const keys = ['registryProfile', 'level', 'categoryLevel1Id', 'categoryLevel2Id'];
  keys.push(...(form.addressScope === 'overseas' ? ['countryCode'] : ['province', 'city']));
  return keys;
}

function customerFieldFilled(key) {
  if (key === 'registryProfile') return !Object.keys(customerRegistryErrors(form.registryProfile, selectedCustomer.value?.registryProfile, form.name, selectedCustomer.value?.name)).length;
  return Boolean(String(form[key] || '').trim());
}

function missingCustomerFieldKeys() {
  return customerRequiredFieldKeys().filter(key => !customerFieldFilled(key));
}

function isRequiredMissing(key) {
  return missingCustomerFields.value.has(key) && customerRequiredFieldKeys().includes(key) && !customerFieldFilled(key);
}

const isCustomerInfoComplete = computed(() => {
  return missingCustomerFieldKeys().length === 0;
});

function enrichedCustomer(c) {
  const wonAmount = Number(c.historicalRevenue || 0);
  const wonThisYear = Number(c.thisYearRevenue || 0);
  const departments = Array.isArray(c.departments) ? c.departments : [];
  const department = departments
    .map(department => String(department?.name || department?.deptName || department?.id || '').trim())
    .filter(Boolean)
    .join(' / ') || c.department || '';
  return {
    ...c,
    owner: c.owner || '',
    department,
    departments,
    participants: normalizeParticipantNames(customerParticipants(c)),
    oppCount: Number(c.opportunityCount || 0),
    oppAmount: Number(c.currentRevenue || 0),
    wonAmount,
    wonThisYear,
    lastActivity: c.lastVisitDate || c.lastFollowTime,
  };
}

function normalizeCustomerListSummary(summary = {}) {
  return {
    wonAmount: Number(summary.wonAmount || 0),
    oppCount: Number(summary.oppCount || 0),
    oppAmount: Number(summary.oppAmount || 0),
    wonThisYear: Number(summary.wonThisYear || 0),
  };
}

function normalizeOptionItems(items = []) {
  const seen = new Set();
  return (Array.isArray(items) ? items : [])
    .map(item => {
      const value = String(item?.value ?? item?.name ?? item ?? '').trim();
      const label = String(item?.label ?? item?.name ?? value).trim();
      return value ? { value, label: label || value } : null;
    })
    .filter(Boolean)
    .filter(item => {
      if (seen.has(item.value)) return false;
      seen.add(item.value);
      return true;
    });
}

function normalizeCustomerReferenceItems(items = []) {
  const seen = new Set();
  return (Array.isArray(items) ? items : [])
    .map(item => {
      const name = String(item?.name ?? item?.value ?? item?.label ?? item ?? '').trim();
      const id = String(item?.id ?? item?.customerId ?? item?.value ?? name).trim();
      if (!name) return null;
      return {
        id,
        name,
        owner: String(item?.owner || '').trim(),
        department: String(item?.department || '').trim(),
      };
    })
    .filter(Boolean)
    .filter(item => {
      const key = item.id || item.name;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
}

function normalizeCustomerFilterOptions(options = {}) {
  const citiesByProvince = {};
  Object.entries(options.citiesByProvince || {}).forEach(([province, rows]) => {
    citiesByProvince[province] = normalizeOptionItems(rows);
  });
  return {
    departments: normalizeOptionItems(options.departments),
    owners: normalizeOptionItems(options.owners),
    customers: normalizeOptionItems(options.customers),
    provinces: normalizeOptionItems(options.provinces),
    citiesByProvince,
  };
}

function customerListRequestParams(extra = {}) {
  return {
    page: listPage.value,
    pageSize,
    department: filterDept.value || undefined,
    owner: filterOwner.value || undefined,
    province: listProvince.value || undefined,
    city: listCity.value || undefined,
    level: filterLevel.value || undefined,
    name: filterName.value || undefined,
    q: listSearch.value || undefined,
    publicOnly: isPublicCustomerPage.value ? 1 : undefined,
    ...extra,
  };
}

function customerNameOptionRequestParams() {
  return customerListRequestParams({
    page: undefined,
    pageSize: undefined,
    name: undefined,
    includeMeta: 0,
    listCacheKey: undefined,
    optionSearch: filterSearchTerms.customer || '',
  });
}

function resetCustomerListPageCache({ keepKey = false } = {}) {
  customerListPageCache.value = new Map();
  customerListPrefetchingPages.value = new Set();
  if (!keepKey) {
    customerListCacheKey.value = '';
  }
}

function applyCustomerListData(data, { updateMeta = true } = {}) {
  customerRecords.value = [...data.customers].filter(customer => !customer.deleted);
  customerListTotal.value = Number(data.total || 0);
  customerListSummary.value = normalizeCustomerListSummary(data.summary);
  if (data.listCacheKey) {
    if (customerListCacheKey.value && data.listCacheKey !== customerListCacheKey.value) {
      resetCustomerListPageCache({ keepKey: true });
    }
    customerListCacheKey.value = data.listCacheKey;
  }
  if (updateMeta) {
    customerFilterOptions.value = normalizeCustomerFilterOptions(data.filterOptions || customerFilterOptions.value);
    crmDepartmentScope.value = normalizeCrmDepartments(data.crmDepartments || crmDepartmentScope.value);
    crmEnabledDepartmentOrder.value = normalizeCrmDepartments(data.enabledCrmDepartments || crmEnabledDepartmentOrder.value);
    crmEditableOwnerNames.value = Array.isArray(data.crmEditableOwnerNames) ? data.crmEditableOwnerNames : crmEditableOwnerNames.value;
  }
}

function storeCustomerPage(page, data) {
  const nextCache = new Map(customerListPageCache.value);
  nextCache.set(Number(page || 1), {
    customers: [...(data.customers || [])],
    total: Number(data.total || 0),
    summary: data.summary || null,
    listCacheKey: data.listCacheKey || customerListCacheKey.value,
  });
  if (nextCache.size > 8) {
    const pages = [...nextCache.keys()].sort((a, b) => a - b);
    while (pages.length > 8) {
      const removedPage = pages.shift();
      nextCache.delete(removedPage);
    }
  }
  customerListPageCache.value = nextCache;
}

function applyCustomerPageCache(page) {
  const cached = customerListPageCache.value.get(Number(page || 1));
  if (!cached) return false;
  applyCustomerListData(cached, { updateMeta: false });
  return true;
}

async function prefetchCustomerPage(page) {
  const nextPage = Number(page || 1);
  if (!customerListCacheKey.value || nextPage < 1 || nextPage > listTotalPages.value) return;
  if (customerListPageCache.value.has(nextPage) || customerListPrefetchingPages.value.has(nextPage)) return;
  customerListPrefetchingPages.value = new Set([...customerListPrefetchingPages.value, nextPage]);
  try {
    const data = await loadCustomers(customerListRequestParams({
      page: nextPage,
      includeMeta: 0,
      listCacheKey: customerListCacheKey.value,
    }));
    if (data.listCacheKey && data.listCacheKey !== customerListCacheKey.value) return;
    storeCustomerPage(nextPage, data);
  } catch {
    // Prefetch is opportunistic; the visible page will load normally if needed.
  } finally {
    const nextSet = new Set(customerListPrefetchingPages.value);
    nextSet.delete(nextPage);
    customerListPrefetchingPages.value = nextSet;
  }
}

async function loadCrmData() {
  if (Array.isArray(props.externalCustomers)) return;
  if (isCustomerMapPage.value) {
    crmLoading.value = true;
    crmError.value = '';
    try {
      const data = await loadCustomers();
      customerRecords.value = [...data.customers].filter(customer => !customer.deleted);
      customerListTotal.value = customerRecords.value.length;
      customerListSummary.value = customerTableSummary(customerRecords.value.map(enrichedCustomer));
      customerFilterOptions.value = normalizeCustomerFilterOptions(data.filterOptions || {});
      crmDepartmentScope.value = normalizeCrmDepartments(data.crmDepartments || crmDepartmentScope.value);
      crmEnabledDepartmentOrder.value = normalizeCrmDepartments(data.enabledCrmDepartments || crmEnabledDepartmentOrder.value);
      crmEditableOwnerNames.value = Array.isArray(data.crmEditableOwnerNames) ? data.crmEditableOwnerNames : crmEditableOwnerNames.value;
    } catch (error) {
      crmError.value = error?.message || 'CRM 数据加载失败';
    } finally {
      crmLoading.value = false;
    }
    return;
  }
  resetCustomerListPageCache();
  await loadCustomerPage();
}

async function loadCustomerPage(extra = {}) {
  if (Array.isArray(props.externalCustomers)) return;
  const requestedPage = Number(extra.page || listPage.value || 1);
  const shouldRefreshMeta = extra.includeMeta !== 0 && extra.includeMeta !== false && !customerListCacheKey.value;
  if (!shouldRefreshMeta && applyCustomerPageCache(requestedPage)) {
    customerListRequestSeq.value += 1;
    crmLoading.value = false;
    crmError.value = '';
    prefetchCustomerPage(requestedPage + 1);
    return;
  }
  const seq = customerListRequestSeq.value + 1;
  customerListRequestSeq.value = seq;
  crmLoading.value = true;
  crmError.value = '';
  try {
    const data = await loadCustomers(customerListRequestParams({
      includeMeta: shouldRefreshMeta ? 1 : 0,
      listCacheKey: customerListCacheKey.value || undefined,
      ...extra,
    }));
    if (seq !== customerListRequestSeq.value) return;
    applyCustomerListData(data, { updateMeta: shouldRefreshMeta || Boolean(data.filterOptions) });
    storeCustomerPage(requestedPage, data);
    prefetchCustomerPage(requestedPage + 1);
  } catch (error) {
    crmError.value = error?.message || 'CRM 数据加载失败';
  } finally {
    if (seq === customerListRequestSeq.value) {
      crmLoading.value = false;
    }
  }
}

async function loadCustomerNameReferences({ force = false } = {}) {
  if (customerNameReferenceLoading.value || (customerNameReferenceLoaded.value && !force)) return;
  customerNameReferenceLoading.value = true;
  try {
    const options = await loadCustomerNameOptions({
      scope: 'all',
      includeMeta: 0,
    });
    customerNameReferenceRecords.value = normalizeCustomerReferenceItems(options);
    customerNameReferenceLoaded.value = true;
  } catch {
    if (!customerNameReferenceRecords.value.length) {
      customerNameReferenceRecords.value = [];
    }
  } finally {
    customerNameReferenceLoading.value = false;
  }
}

onMounted(loadCrmData);
onMounted(loadCrmDirectory);
onMounted(loadCustomerNameReferences);
onMounted(() => loadCustomerCategoryOptions());

const enrichedCustomers = computed(() => customerRecords.value.map(enrichedCustomer));
const enrichedDeletedCustomers = computed(() => deletedCustomers.value.map(enrichedCustomer));
const tableCustomerRows = computed(() => recycleMode.value ? enrichedDeletedCustomers.value : enrichedCustomers.value);
const customerNameDuplicateSuggestions = computed(() => buildCustomerNameDuplicateSuggestions(
  form.name,
  customerNameReferenceRecords.value.length ? customerNameReferenceRecords.value : customerRecords.value,
  selectedCustomer.value?.id || '',
));
const hasExactCustomerNameDuplicate = computed(() => customerNameDuplicateSuggestions.value.some(item => item.exact));

async function refreshRecycleBin() {
  recycleBinLoading.value = true;
  recycleBinError.value = '';
  try {
    deletedCustomers.value = await loadDeletedCustomers();
  } catch (error) {
    recycleBinError.value = error?.message || '回收站加载失败';
  } finally {
    recycleBinLoading.value = false;
  }
}

function toggleRecycleMode() {
  if (restoringCustomerId.value || deletingCustomer.value) return;
  if (recycleMode.value) {
    recycleMode.value = false;
    recycleBinError.value = '';
    listPage.value = 1;
    closeDetail();
    if (isServerCustomerListPage.value) {
      loadCustomerPage();
    }
    return;
  }
  recycleMode.value = true;
  listPage.value = 1;
  closeDetail();
  refreshRecycleBin();
}

const independentFilteredCustomers = computed(() => {
  const name = filterName.value.trim().toLowerCase();
  if (isServerCustomerListPage.value) {
    return tableCustomerRows.value;
  }
  return tableCustomerRows.value.filter(r => {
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
  if (isServerCustomerListPage.value) {
    return independentFilteredCustomers.value;
  }
  if (!search) return independentFilteredCustomers.value;
  return independentFilteredCustomers.value.filter(r =>
    r.name.toLowerCase().includes(search) ||
    String(r.owner || '').toLowerCase().includes(search) ||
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

const listTableSummary = computed(() => (
  !isServerCustomerListPage.value
    ? customerTableSummary(listFilteredCustomers.value)
    : customerListSummary.value
));
const customerActiveFilterCount = computed(() => [
  filterDept.value,
  filterOwner.value,
  listProvince.value,
  listCity.value,
  filterLevel.value,
  filterName.value,
  listSearch.value,
].filter(Boolean).length);
const pagedCustomers = computed(() => (
  !isServerCustomerListPage.value
    ? paginate(listFilteredCustomers.value, listPage.value, pageSize)
    : listFilteredCustomers.value
));
const listTotalCount = computed(() => (
  !isServerCustomerListPage.value
    ? listFilteredCustomers.value.length
    : customerListTotal.value
));
const listTotalPages = computed(() => Math.max(1, Math.ceil(listTotalCount.value / pageSize)));
const currentBulkTransferRows = computed(() => (recycleMode.value ? [] : listFilteredCustomers.value));
const currentBulkTransferCount = computed(() => (recycleMode.value ? 0 : listTotalCount.value));
const currentBulkTransferIds = computed(() => currentBulkTransferRows.value.map(row => row.id).filter(Boolean));

async function fetchCurrentBulkTransferIds() {
  if (recycleMode.value) return [];
  if (!isServerCustomerListPage.value) return currentBulkTransferIds.value;
  const data = await loadCustomers(customerListRequestParams({
    idsOnly: 1,
    page: undefined,
    pageSize: undefined,
    includeMeta: 0,
    listCacheKey: customerListCacheKey.value || undefined,
  }));
  if (data.listCacheKey) {
    customerListCacheKey.value = data.listCacheKey;
  }
  return Array.isArray(data.ids) ? data.ids : [];
}

watch(
  () => props.externalCustomers,
  value => {
    if (Array.isArray(value)) {
      customerRecords.value = [...value].filter(customer => !customer.deleted);
      customerListTotal.value = customerRecords.value.length;
    }
  },
);

watch([filterDept, filterOwner, listProvince, listCity, filterLevel, filterName, listSearch], () => {
  const wasFirstPage = listPage.value === 1;
  listPage.value = 1;
  resetCustomerListPageCache();
  if (isServerCustomerListPage.value) {
    if (wasFirstPage) loadCustomerPage();
  }
});

watch(listPage, () => {
  if (isServerCustomerListPage.value) {
    loadCustomerPage();
  }
});

watch(customerFiltersOpen, open => {
  if (!open) closeAllFilters();
});

watch(mapFiltersOpen, open => {
  if (!open) closeAllFilters();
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

function syncCustomerRecord(customer) {
  if (!customer?.id) return;
  if (customer.deleted) {
    customerNameReferenceRecords.value = customerNameReferenceRecords.value.filter(item => item.id !== customer.id);
  } else {
    const reference = {
      id: customer.id,
      name: customer.name,
      owner: customer.owner || '',
      department: customerDepartmentLabel(customer),
      departments: Array.isArray(customer.departments) ? customer.departments : [],
    };
    const referenceIndex = customerNameReferenceRecords.value.findIndex(item => item.id === reference.id);
    if (referenceIndex >= 0) {
      const nextReferences = [...customerNameReferenceRecords.value];
      nextReferences.splice(referenceIndex, 1, reference);
      customerNameReferenceRecords.value = nextReferences;
    } else if (reference.name) {
      customerNameReferenceRecords.value = [reference, ...customerNameReferenceRecords.value];
    }
  }
  const index = customerRecords.value.findIndex(item => item.id === customer.id);
  if (customer.deleted) {
    customerRecords.value = customerRecords.value.filter(item => item.id !== customer.id);
    const deletedIndex = deletedCustomers.value.findIndex(item => item.id === customer.id);
    if (deletedIndex >= 0) {
      const nextDeleted = [...deletedCustomers.value];
      nextDeleted.splice(deletedIndex, 1, customer);
      deletedCustomers.value = nextDeleted;
    } else {
      deletedCustomers.value = [customer, ...deletedCustomers.value];
    }
    return;
  }
  if (index >= 0) {
    const nextRecords = [...customerRecords.value];
    nextRecords.splice(index, 1, customer);
    customerRecords.value = nextRecords;
  } else {
    customerRecords.value = [customer, ...customerRecords.value];
  }
  deletedCustomers.value = deletedCustomers.value.filter(item => item.id !== customer.id);
}

function replaceCustomerVisits(customerId, rows = []) {
  if (!customerId) return;
  const nextRows = Array.isArray(rows) ? rows : [];
  setVisits([
    ...visitList.value.filter(visit => visit.customerId !== customerId),
    ...nextRows,
  ]);
}

async function ensureCustomerVisits(customerId) {
  if (!customerId || customerVisitLoadingIds.value.has(customerId)) return;
  customerVisitLoadingIds.value = new Set([...customerVisitLoadingIds.value, customerId]);
  try {
    replaceCustomerVisits(customerId, await loadVisits({ customerId }));
  } catch (error) {
    if (selectedCustomer.value?.id === customerId) {
      customerSaveError.value = error?.message || '客户拜访记录加载失败';
    }
  } finally {
    const nextIds = new Set(customerVisitLoadingIds.value);
    nextIds.delete(customerId);
    customerVisitLoadingIds.value = nextIds;
  }
}

async function ensureCustomerOpportunities(customerId) {
  if (!customerId || customerOpportunityLoadingIds.value.has(customerId)) return;
  customerOpportunityLoadingIds.value = new Set([...customerOpportunityLoadingIds.value, customerId]);
  try {
    await loadOpportunities({ customerId });
  } catch (error) {
    if (selectedCustomer.value?.id === customerId) {
      customerSaveError.value = error?.message || '客户商机加载失败';
    }
  } finally {
    const nextIds = new Set(customerOpportunityLoadingIds.value);
    nextIds.delete(customerId);
    customerOpportunityLoadingIds.value = nextIds;
  }
}

function ensureCustomerTabData(tab) {
  const customerId = selectedCustomer.value?.id;
  if (!customerId) return;
  if (tab === 'visits') {
    ensureCustomerVisits(customerId);
  } else if (tab === 'deals') {
    ensureCustomerOpportunities(customerId);
  }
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

watch(() => form.owner, (owner, previousOwner) => {
  if (!editing.value) return;
  mergeOwnerChangeParticipants(previousOwner, owner);
  dropdowns.formDepartment = false;
  filterSearchTerms.formDepartment = '';
  if (!String(owner || '').trim()) {
    form.department = '';
    return;
  }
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
  closeAllFilters();
}

function resetBulkTransferState() {
  bulkTransferError.value = '';
  bulkTransferConfirmOpen.value = false;
  bulkTransferTarget.ownerUserId = '';
  bulkTransferTarget.owner = '';
  bulkTransferTarget.department = '';
  filterSearchTerms.bulkTransferOwner = '';
  filterSearchTerms.bulkTransferDepartment = '';
  filterActiveIndex.bulkTransferOwner = 0;
  filterActiveIndex.bulkTransferDepartment = 0;
  dropdowns.bulkTransferOwner = false;
  dropdowns.bulkTransferDepartment = false;
}

function openBulkTransferDialog() {
  if (recycleMode.value) return;
  customerFiltersOpen.value = false;
  resetBulkTransferState();
  bulkTransferOpen.value = true;
}

function closeBulkTransferDialog() {
  if (bulkTransferSubmitting.value) return;
  bulkTransferOpen.value = false;
  resetBulkTransferState();
}

function selectBulkTransferOwner(employee) {
  if (!employee) return;
  bulkTransferTarget.ownerUserId = employee.userId;
  bulkTransferTarget.owner = employee.name;
  bulkTransferTarget.department = filterDepartmentsByCrmEnabledScope(employee.departments || [])
    .map(department => department.name)
    .filter(Boolean)
    .join(' / ');
  filterSearchTerms.bulkTransferDepartment = '';
  filterActiveIndex.bulkTransferDepartment = 0;
  dropdowns.bulkTransferDepartment = false;
  bulkTransferError.value = '';
}

function requestBulkTransferConfirm() {
  if (!currentBulkTransferCount.value) {
    bulkTransferError.value = '当前筛选结果没有可移交客户';
    return;
  }
  if (!selectedBulkTransferEmployee.value) {
    bulkTransferError.value = '请选择接收业务员';
    return;
  }
  if (!filterDepartmentsByCrmEnabledScope(selectedBulkTransferEmployee.value.departments || []).length) {
    bulkTransferError.value = '接收业务员没有任职部门，无法移交';
    return;
  }
  bulkTransferConfirmOpen.value = true;
}

async function confirmBulkTransfer() {
  if (bulkTransferSubmitting.value) return;
  const employee = selectedBulkTransferEmployee.value;
  if (!employee) {
    bulkTransferError.value = '请选择接收业务员';
    return;
  }
  bulkTransferSubmitting.value = true;
  bulkTransferError.value = '';
  try {
    const customerIds = await fetchCurrentBulkTransferIds();
    if (!customerIds.length) {
      bulkTransferError.value = '当前筛选结果没有可移交客户';
      return;
    }
    const data = await transferCustomers({
      customerIds,
      ownerUserId: employee.userId,
      owner: employee.name,
    });
    const updatedItems = Array.isArray(data.items) ? data.items : [];
    const updatedMap = new Map(updatedItems.map(item => [item.id, item]));
    customerRecords.value = customerRecords.value.map(item => updatedMap.get(item.id) || item);
    if (selectedCustomer.value && updatedMap.has(selectedCustomer.value.id)) {
      selectedCustomer.value = enrichedCustomer(updatedMap.get(selectedCustomer.value.id));
    }
    resetCustomerListPageCache();
    bulkTransferOpen.value = false;
    resetBulkTransferState();
    if (isServerCustomerListPage.value) {
      await loadCustomerPage();
    }
  } catch (error) {
    bulkTransferError.value = error?.message || '批量移交失败';
  } finally {
    bulkTransferSubmitting.value = false;
  }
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
  if (recycleMode.value) {
    recycleMode.value = false;
    recycleBinError.value = '';
    listPage.value = 1;
  }
  loadCustomerNameReferences();
  loadCustomerCategoryOptions();
  const id = `customer-new-${Date.now()}`;
  const currentEmployee = findCurrentEmployee();
  const defaultOwner = currentEmployee ? employeeLabel(currentEmployee) : '';
  const defaultDepartment = currentEmployee?.departments?.[0]?.name || '';
  draftCustomerId.value = id;
  isCreatingCustomer.value = true;
  selectedCustomer.value = {
    id,
    name: '',
    taxNumber: '',
    bankName: '',
    bankAccount: '',
    businessAddress: '',
    businessPhone: '',
    industry: '教育',
    categoryLevel1Id: '',
    categoryLevel2Id: '',
    categoryLevel1: '',
    categoryLevel2: '',
    ...customerAddressFields(),
    address: '',
    contact: '',
    phone: '',
    level: '未定级',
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
  assignCustomerForm({
    ...emptyCustomerForm(),
    owner: defaultOwner,
    department: defaultDepartment,
    participants: [],
  });
  clearManualParticipantRemovals();
  drawerTab.value = 'basic';
  editing.value = true;
  newContact.value = null;
  editingContactId.value = null;
  confirmDeleteId.value = null;
  visitDetail.value = null;
  closeParticipantPicker();
  missingCustomerFields.value = new Set();
  setCustomerEditSnapshot();
}

function createCustomerFromExternalRequest(request = {}) {
  createCustomer();
  externalCreateActive.value = true;
  const draftName = String(request.name || '').trim();
  if (draftName) {
    form.name = draftName;
    form.registryProfile = { source: 'registry', creditNo: '', verificationStatus: 'unverified', revision: 0 };
  }
}

function normalizeComparableValue(value) {
  if (Array.isArray(value)) return [...value].map(item => String(item || '').trim()).filter(Boolean).sort();
  return String(value || '').trim();
}

function currentCustomerEditSnapshot() {
  return JSON.stringify({
    name: normalizeComparableValue(form.name),
    taxNumber: normalizeComparableValue(form.taxNumber),
    bankName: normalizeComparableValue(form.bankName),
    bankAccount: normalizeComparableValue(form.bankAccount),
    businessAddress: normalizeComparableValue(form.businessAddress),
    businessPhone: normalizeComparableValue(form.businessPhone),
    level: normalizeComparableValue(form.level),
    categoryLevel1Id: normalizeComparableValue(form.categoryLevel1Id),
    categoryLevel2Id: normalizeComparableValue(form.categoryLevel2Id),
    ...customerAddressFields(form),
    address: normalizeComparableValue(form.address),
    remark: normalizeComparableValue(form.remark),
    registryProfile: form.registryProfile || null,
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

defineExpose({
  hasPendingChanges: hasPendingCustomerChanges,
});

async function openDetail(customer) {
  const requestedId = customer?.id;
  isCreatingCustomer.value = false;
  draftCustomerId.value = '';
  selectedCustomer.value = enrichedCustomer(customer);
  drawerTab.value = 'basic';
  editing.value = false;
  missingCustomerFields.value = new Set();
  newContact.value = null;
  editingContactId.value = null;
  confirmDeleteId.value = null;
  visitDetail.value = null;
  customerHistoryOpen.value = false;
  customerSaveError.value = '';
  if (!requestedId) return;
  try {
    const [freshCustomer] = await Promise.all([
      loadCustomer(requestedId),
      loadCustomerContacts(requestedId),
    ]);
    if (selectedCustomer.value?.id !== requestedId) return;
    if (freshCustomer) {
      syncCustomerRecord(freshCustomer);
      selectedCustomer.value = enrichedCustomer(freshCustomer);
      if (drawerCustomerFromMap.value?.id === requestedId) {
        drawerCustomerFromMap.value = enrichedCustomer(freshCustomer);
      }
    }
  } catch (error) {
    if (selectedCustomer.value?.id === requestedId) {
      customerSaveError.value = error?.message || '客户详情刷新失败';
    }
  }
}

function closeDetail() {
  if (isCreatingCustomer.value && draftCustomerId.value) {
    customerContacts.delete(draftCustomerId.value);
  }
  isCreatingCustomer.value = false;
  externalCreateActive.value = false;
  closeConfirmOpen.value = false;
  customerDeleteConfirmOpen.value = false;
  customerEditSnapshot.value = null;
  draftCustomerId.value = '';
  editing.value = false;
  newContact.value = null;
  editingContactId.value = null;
  confirmDeleteId.value = null;
  drawerTab.value = 'basic';
  visitDetail.value = null;
  customerHistoryOpen.value = false;
  selectedCustomer.value = null;
  drawerCustomerFromMap.value = null;
  customerSaveError.value = '';
  missingCustomerFields.value = new Set();
  clearManualParticipantRemovals();
  emit('close');
}

function setDrawerTab(tab) {
  if (isCreatingCustomer.value && tab !== 'basic') return;
  drawerTab.value = tab;
  ensureCustomerTabData(tab);
  closeParticipantPicker();
  if (tab !== 'basic') {
    editing.value = false;
    editingContactId.value = null;
    newContact.value = null;
  }
}

function refreshMissingCustomerFields() {
  if (!missingCustomerFields.value.size) return;
  missingCustomerFields.value = new Set([...missingCustomerFields.value].filter(key => !customerFieldFilled(key)));
}

function showRequiredToast() {
  customerRequiredToastOpen.value = true;
  if (customerRequiredToastTimer) window.clearTimeout(customerRequiredToastTimer);
  customerRequiredToastTimer = window.setTimeout(() => {
    customerRequiredToastOpen.value = false;
    customerRequiredToastTimer = null;
  }, 1000);
}

async function scrollToFirstMissingCustomerField(keys) {
  await nextTick();
  const first = keys.find(key => missingCustomerFields.value.has(key));
  if (!first) return;
  const target = document.querySelector(`[data-customer-required="${first}"]`);
  target?.scrollIntoView?.({ behavior: 'smooth', block: 'center', inline: 'nearest' });
  const focusable = target?.querySelector?.('input, textarea, button');
  window.setTimeout(() => focusable?.focus?.(), 260);
}

function startEdit() {
  const c = selectedCustomer.value;
  if (!c) return;
  loadCustomerNameReferences();
  loadCustomerCategoryOptions();
  const categoryIds = resolveCustomerCategoryIds(c);
  assignCustomerForm({
    name: c.name,
    taxNumber: c.taxNumber || '',
    bankName: c.bankName || '',
    bankAccount: c.bankAccount || '',
    businessAddress: c.businessAddress || '',
    businessPhone: c.businessPhone || '',
    level: normalizeLevel(c.level),
    categoryLevel1Id: categoryIds.categoryLevel1Id,
    categoryLevel2Id: categoryIds.categoryLevel2Id,
    categoryLevel1: c.categoryLevel1 || '',
    categoryLevel2: c.categoryLevel2 || '',
    ...customerAddressFields(c),
    address: c.address,
    remark: c.remark || '',
    registryProfile: c.registryProfile ? JSON.parse(JSON.stringify(c.registryProfile)) : null,
    owner: c.owner,
    department: customerDepartmentLabel(c),
    participants: customerParticipants(c),
    contact: c.contact,
    phone: c.phone,
    wechat: c.phone?.replace(/^1(\d{2})\d{4}(\d{4})$/, 'wx_$1***$2') || '',
    position: ['总经理', '采购经理', '销售总监', '教务主任', '校长', '副校长'][Math.abs(c.id.charCodeAt(3) || 0) % 6],
  });
  clearManualParticipantRemovals();
  closeParticipantPicker();
  customerSaveError.value = '';
  missingCustomerFields.value = new Set();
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
  missingCustomerFields.value = new Set();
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

function hasOpenFilterDropdown() {
  return Object.values(dropdowns).some(Boolean);
}

function handleMobileBackRequest(event) {
  if (customerDeleteConfirmOpen.value) {
    customerDeleteConfirmOpen.value = false;
    markMobileBackHandled(event);
    return;
  }
  if (closeConfirmOpen.value) {
    cancelCloseDetail();
    markMobileBackHandled(event);
    return;
  }
  if (bulkTransferConfirmOpen.value) {
    if (!bulkTransferSubmitting.value) {
      bulkTransferConfirmOpen.value = false;
    }
    markMobileBackHandled(event);
    return;
  }
  if (bulkTransferOpen.value) {
    closeBulkTransferDialog();
    markMobileBackHandled(event);
    return;
  }
  if (participantPickerOpen.value) {
    closeParticipantPicker();
    markMobileBackHandled(event);
    return;
  }
  if (hasOpenFilterDropdown()) {
    closeAllFilters();
    markMobileBackHandled(event);
    return;
  }
  if (customerFiltersOpen.value) {
    customerFiltersOpen.value = false;
    markMobileBackHandled(event);
    return;
  }
  if (mapFiltersOpen.value) {
    mapFiltersOpen.value = false;
    markMobileBackHandled(event);
    return;
  }
  if (customerHistoryOpen.value) {
    customerHistoryOpen.value = false;
    markMobileBackHandled(event);
    return;
  }
  if (selectedCustomer.value) {
    requestCloseDetail();
    markMobileBackHandled(event);
    return;
  }
  if (selectedProvince.value) {
    backToMap();
    markMobileBackHandled(event);
  }
}

function requestDeleteCustomer() {
  if (!selectedCustomer.value || isCreatingCustomer.value || editing.value || recycleMode.value) return;
  customerSaveError.value = '';
  customerDeleteConfirmOpen.value = true;
}

async function confirmDeleteCustomer() {
  const customerId = selectedCustomer.value?.id;
  if (!customerId || deletingCustomer.value) return;
  deletingCustomer.value = true;
  customerSaveError.value = '';
  try {
    const data = await deleteCustomer(customerId);
    const deleted = data?.item || selectedCustomer.value;
    customerRecords.value = customerRecords.value.filter(customer => customer.id !== customerId);
    deletedCustomers.value = [deleted, ...deletedCustomers.value.filter(customer => customer.id !== customerId)];
    resetCustomerListPageCache();
    customerDeleteConfirmOpen.value = false;
    closeDetail();
    if (isServerCustomerListPage.value) {
      await loadCustomerPage();
    }
  } catch (error) {
    customerSaveError.value = error?.message || '客户删除失败';
  } finally {
    deletingCustomer.value = false;
  }
}

async function restoreDeletedCustomer(customer) {
  const customerId = customer?.id;
  if (!customerId || restoringCustomerId.value) return;
  restoringCustomerId.value = customerId;
  recycleBinError.value = '';
  customerSaveError.value = '';
  try {
    const restored = await restoreCustomer(customerId);
    deletedCustomers.value = deletedCustomers.value.filter(item => item.id !== customerId);
    if (restored && !customerRecords.value.some(item => item.id === restored.id)) {
      customerRecords.value = [restored, ...customerRecords.value];
    }
    if (selectedCustomer.value?.id === customerId) {
      closeDetail();
    }
    resetCustomerListPageCache();
    if (isServerCustomerListPage.value) {
      await loadCustomerPage();
    }
  } catch (error) {
    const message = error?.message || '客户恢复失败';
    recycleBinError.value = message;
    customerSaveError.value = message;
  } finally {
    restoringCustomerId.value = '';
  }
}

async function saveEdit() {
  if (!selectedCustomer.value) return;
  customerSaveError.value = '';
  const registryErrors = customerRegistryErrors(form.registryProfile, selectedCustomer.value.registryProfile, form.name, selectedCustomer.value?.name);
  if (Object.keys(registryErrors).length) {
    missingCustomerFields.value = new Set(['registryProfile']);
    customerSaveError.value = Object.values(registryErrors).join('、');
    showRequiredToast();
    await scrollToFirstMissingCustomerField(['registryProfile']);
    return;
  }
  const name = String(form.name || '').trim();
  form.name = name;
  const missingKeys = missingCustomerFieldKeys();
  if (missingKeys.length) {
    missingCustomerFields.value = new Set(missingKeys);
    customerSaveError.value = '请填写完整客户信息';
    showRequiredToast();
    await scrollToFirstMissingCustomerField(missingKeys);
    return;
  }
  const countryError = await customerCountryError(form);
  if (countryError) {
    missingCustomerFields.value = new Set(['countryCode']);
    customerSaveError.value = countryError;
    await scrollToFirstMissingCustomerField(['countryCode']);
    return;
  }
  if (hasExactCustomerNameDuplicate.value) {
    missingCustomerFields.value = new Set(['registryProfile']);
    customerSaveError.value = '客户名称已存在，请先确认是否重复添加';
    await scrollToFirstMissingCustomerField(['registryProfile']);
    return;
  }
  const base = selectedCustomer.value;
  const ownerName = canEditSelectedCustomerOwner.value ? form.owner : base.owner;
  const ownerEmployee = findEmployeeByName(ownerName);
  if (ownerName && !ownerEmployee) {
    missingCustomerFields.value = new Set(['owner']);
    customerSaveError.value = '请选择有效业务员';
    showRequiredToast();
    await scrollToFirstMissingCustomerField(['owner']);
    return;
  }
  if (ownerEmployee && !filterDepartmentsByCrmEnabledScope(ownerEmployee.departments || []).length) {
    missingCustomerFields.value = new Set(['owner']);
    customerSaveError.value = '业务员未启用CRM';
    showRequiredToast();
    await scrollToFirstMissingCustomerField(['owner']);
    return;
  }
  const rawLevel = form.level === 'A类客户' ? 'A' : form.level === 'B类客户' ? 'B' : form.level === 'C类客户' ? 'C' : form.level;
  const participantNames = normalizeParticipantNames(form.participants);
  const updates = {
    name: name || base.name,
    taxNumber: String(form.taxNumber || '').trim(),
    bankName: String(form.bankName || '').trim(),
    bankAccount: String(form.bankAccount || '').trim(),
    businessAddress: String(form.businessAddress || '').trim(),
    businessPhone: String(form.businessPhone || '').trim(),
    categoryLevel1Id: form.categoryLevel1Id,
    categoryLevel2Id: form.categoryLevel2Id,
    categoryLevel1: selectedCustomerCategoryLevel1.value?.name || form.categoryLevel1 || '',
    categoryLevel2: selectedCustomerCategoryLevel2.value?.name || form.categoryLevel2 || '',
    level: rawLevel,
    owner: ownerEmployee ? ownerName : '',
    ownerUserId: ownerEmployee ? (ownerEmployee.userId || base.ownerUserId || '') : '',
    participants: participantNames,
    participantUserIds: participantUserIdsForNames(participantNames),
    removedParticipantUserIds: participantUserIdsForNames([...manuallyRemovedParticipantNames.value]),
    ...customerAddressFields(form),
    address: String(form.address || '').trim(),
    remark: String(form.remark || '').trim(),
    registryProfile: form.registryProfile,
    registryProfileRequired: true,
  };

  if (isCreatingCustomer.value && draftCustomerId.value === base.id) {
    const customer = {
      ...base,
      ...updates,
      isNew: true,
      contact: '',
      phone: '',
      location: form.addressScope === 'overseas' ? {} : (base.location || { lat: 39.9, lng: 116.4 }),
    };
    try {
      const saved = await saveCustomer(customer);
      const draftContacts = getContacts(base.id);
      let savedContacts = [];
      if (draftContacts.length) {
        customerContacts.set(saved.id, draftContacts);
        if (saved.id !== base.id) {
          customerContacts.delete(base.id);
        }
        savedContacts = await saveCustomerContacts(saved.id, draftContacts);
      } else if (saved.id !== base.id) {
        customerContacts.delete(base.id);
      }
      customerRecords.value = [saved, ...customerRecords.value.filter(c => c.id !== saved.id)];
      selectedCustomer.value = enrichedCustomer(saved);
      resetCustomerListPageCache();
      isCreatingCustomer.value = false;
      customerEditSnapshot.value = null;
      draftCustomerId.value = '';
      if (externalCreateActive.value) {
        externalCreateActive.value = false;
        emit('customer-created', { ...saved, contacts: savedContacts });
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
      resetCustomerListPageCache();
    } catch (error) {
      customerSaveError.value = error?.message || '客户保存失败';
      return;
    }
  }
  editing.value = false;
  customerEditSnapshot.value = null;
  missingCustomerFields.value = new Set();
  clearManualParticipantRemovals();
  if (isServerCustomerListPage.value) {
    await loadCustomerPage();
  }
}

watch(() => form.categoryLevel1Id, () => {
  if (!editing.value) return;
  const selectedLevel1 = selectedCustomerCategoryLevel1.value;
  if (selectedLevel1) {
    form.categoryLevel1 = selectedLevel1.name || '';
  } else if (!form.categoryLevel1Id) {
    form.categoryLevel1 = '';
  }
  if (!form.categoryLevel1Id || !customerCategoryLevel2Options.value.some(option => option.value === form.categoryLevel2Id)) {
    if (!form.categoryLevel1Id || selectedLevel1) {
      form.categoryLevel2Id = '';
      form.categoryLevel2 = '';
    }
  }
  refreshMissingCustomerFields();
});

watch(() => form.categoryLevel2Id, () => {
  if (!editing.value) return;
  form.categoryLevel2 = selectedCustomerCategoryLevel2.value?.name || '';
  refreshMissingCustomerFields();
});

watch(
  () => customerRequiredFieldKeys().map(key => `${key}:${JSON.stringify(form[key] ?? '')}`).join('|'),
  () => refreshMissingCustomerFields()
);

function selectCustomerCategoryLevel1(value) {
  const nextValue = form.categoryLevel1Id === value ? '' : value;
  const nextCategory = customerCategoryRows.value.find(item => item.id === nextValue) || null;
  form.categoryLevel1Id = nextValue;
  form.categoryLevel1 = nextCategory?.name || '';
  form.categoryLevel2Id = '';
  form.categoryLevel2 = '';
  refreshMissingCustomerFields();
}

function selectCustomerCategoryLevel2(value) {
  if (!form.categoryLevel1Id) return;
  const nextValue = form.categoryLevel2Id === value ? '' : value;
  const nextCategory = selectedCustomerCategoryLevel1.value?.children.find(child => child.id === nextValue) || null;
  form.categoryLevel2Id = nextValue;
  form.categoryLevel2 = nextCategory?.name || '';
  refreshMissingCustomerFields();
}

function toggleParticipant(name) {
  if (!participantOptions.value.includes(name)) return;
  if (!Array.isArray(form.participants)) form.participants = [];
  if (form.participants.includes(name)) {
    rememberManualParticipantRemoval(name);
    form.participants = form.participants.filter(p => p !== name);
  } else {
    forgetManualParticipantRemoval(name);
    form.participants = [...form.participants, name];
  }
}

function addParticipant(name) {
  if (!name) return;
  if (!participantOptions.value.includes(name)) return;
  if (!Array.isArray(form.participants)) form.participants = [];
  if (!form.participants.includes(name)) {
    forgetManualParticipantRemoval(name);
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
  rememberManualParticipantRemoval(name);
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

async function persistSelectedCustomerContacts(customerId, options = {}) {
  if (!customerId) return [];
  if (isCreatingCustomer.value && customerId === draftCustomerId.value) {
    return getContacts(customerId);
  }
  const contacts = Array.isArray(options.items) ? options.items : getContacts(customerId);
  try {
    customerSaveError.value = '';
    return await saveCustomerContacts(customerId, contacts, options);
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
    let updatedContact = null;
    const contacts = getContacts(customerId).map(ct => (
      ct.id === editingContactId.value
        ? (updatedContact = {
          ...ct,
          name: contactForm.name.trim(),
          phone: contactForm.phone.trim(),
          wechat: contactForm.wechat.trim(),
          position: contactForm.position.trim(),
        })
        : ct
    ));
    customerContacts.set(customerId, contacts);
    await persistSelectedCustomerContacts(customerId, { items: updatedContact ? [updatedContact] : [] });
  }
  editingContactId.value = null;
  confirmDeleteId.value = null;
}

async function saveNewContact() {
  const customerId = selectedCustomer.value?.id;
  const ct = newContact.value;
  if (customerId && ct && [ct.name, ct.phone, ct.wechat, ct.position].some(value => String(value || '').trim())) {
    const contact = {
      id: `${customerId}-ct-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      name: String(ct.name || '').trim(),
      phone: String(ct.phone || '').trim(),
      wechat: String(ct.wechat || '').trim(),
      position: String(ct.position || '').trim(),
    };
    customerContacts.set(customerId, [
      ...getContacts(customerId),
      contact,
    ]);
    await persistSelectedCustomerContacts(customerId, { items: [contact] });
  }
  newContact.value = null;
}

async function confirmDeleteContact() {
  const customerId = selectedCustomer.value?.id;
  if (customerId && confirmDeleteId.value) {
    const deleteId = confirmDeleteId.value;
    customerContacts.set(customerId, getContacts(customerId).filter(ct => ct.id !== deleteId));
    await persistSelectedCustomerContacts(customerId, { items: [], deleteIds: [deleteId] });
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
    const name = filterName.value.trim().toLowerCase();
    const levelMatched = mapLevel.value === '全部' || normalizeLevel(c.level) === mapLevel.value;
    const deptMatched = !mapDept.value || customerDepartmentNames(c).includes(mapDept.value);
    const ownerMatched = !mapOwner.value || c.owner === mapOwner.value;
    const nameMatched = !name || String(c.name || '').toLowerCase().includes(name);
    return nameMatched && levelMatched && deptMatched && ownerMatched;
  }).forEach(c => {
    const region = regionDirectory.items.find(row => String(row.code) === String(c.provinceCode));
    const province = region && chinaGeoJson.features.find(f => String(f.properties.id) === String(region.code))?.properties.name;
    if (!province) return;
    if (!provinceMap.has(province)) provinceMap.set(province, newEntry());
    const entry = provinceMap.get(province);
    const amount = Number(c.currentRevenue || 0);
    const dealAmount = Number(c.historicalRevenue || 0);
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

const mapSummary = computed(() => mapData.value.reduce((summary, item) => {
  summary.customerCount += item.customerCount || 0;
  summary.opportunityAmount += item.opportunityAmount || 0;
  summary.dealAmount += item.dealAmount || 0;
  return summary;
}, { customerCount: 0, opportunityAmount: 0, dealAmount: 0 }));

const mapActiveFilterCount = computed(() => [
  filterName.value,
  mapDept.value,
  mapOwner.value,
  mapLevel.value !== '全部' ? mapLevel.value : '',
].filter(Boolean).length);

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
  if (!normalizedProvinceKey.value || c.province !== normalizedProvinceKey.value) return false;
  if (includeSelectedCity && selectedCity.value && selectedCity.value !== '全省' && c.city !== selectedCity.value) return false;
  if (mapDept.value && !customerDepartmentNames(c).includes(mapDept.value)) return false;
  if (mapOwner.value && c.owner !== mapOwner.value) return false;
  if (mapLevel.value !== '全部' && normalizeLevel(c.level) !== mapLevel.value) return false;
  if (name && !c.name.toLowerCase().includes(name)) return false;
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

watch([selectedProvince, selectedCity, mapDept, mapOwner, mapLevel, filterName], () => {
  mapPage.value = 1;
});

function resetMapFilters() {
  filterName.value = '';
  mapDept.value = '';
  mapOwner.value = '';
  mapLevel.value = '全部';
  closeAllFilters();
}

function selectProvince(name) {
  closeAllFilters();
  selectedProvince.value = name;
  selectedCity.value = '全省';
  mapDrillClickGuardUntil.value = Date.now() + 380;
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
  if (event.cancelable) event.preventDefault();
  updateMapViewportSize(event.currentTarget);
  const factor = event.deltaY < 0 ? 1.18 : 1 / 1.18;
  const next = mapScale.value * factor;
  mapScale.value = Math.max(minMapScale, Math.min(maxMapScale, next));
  mapCenter.x = clampMapCenter(mapCenter.x, 'x');
  mapCenter.y = clampMapCenter(mapCenter.y, 'y');
}

function startMapDrag(event) {
  if (event.button !== 0 || event.target.closest?.('button,input,select,textarea,.crm-filter-menu,.crm-phone-map-topbar,.crm-phone-map-drilldown')) return;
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
  if (event.cancelable) event.preventDefault();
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

function mapTouchDistance(touches) {
  const [a, b] = touches;
  return Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
}

function mapTouchCenter(touches) {
  if (touches.length === 1) {
    return { x: touches[0].clientX, y: touches[0].clientY };
  }
  return {
    x: (touches[0].clientX + touches[1].clientX) / 2,
    y: (touches[0].clientY + touches[1].clientY) / 2,
  };
}

function startMapTouch(event) {
  if (event.target.closest?.('button,input,select,textarea,.crm-filter-menu,.crm-phone-map-topbar,.crm-phone-map-drilldown')) return;
  updateMapViewportSize(event.currentTarget);
  const touches = Array.from(event.touches || []);
  if (!touches.length) return;
  const center = mapTouchCenter(touches);
  mapTouch.active = true;
  mapTouch.mode = touches.length > 1 ? 'pinch' : 'pan';
  mapTouch.moved = false;
  mapTouch.startDistance = touches.length > 1 ? mapTouchDistance(touches) : 0;
  mapTouch.startScale = mapScale.value;
  mapTouch.startX = center.x;
  mapTouch.startY = center.y;
  mapTouch.originX = mapCenter.x;
  mapTouch.originY = mapCenter.y;
  mapTouch.width = mapViewportSize.width;
  mapTouch.height = mapViewportSize.height;
}

function moveMapTouch(event) {
  if (!mapTouch.active) return;
  const touches = Array.from(event.touches || []);
  if (!touches.length) return;
  event.preventDefault();
  const center = mapTouchCenter(touches);
  const dx = center.x - mapTouch.startX;
  const dy = center.y - mapTouch.startY;
  if (touches.length > 1 && mapTouch.startDistance > 0) {
    const nextScale = mapTouch.startScale * (mapTouchDistance(touches) / mapTouch.startDistance);
    mapScale.value = Math.max(minMapScale, Math.min(maxMapScale, nextScale));
  }
  mapTouch.moved = Math.abs(dx) > 2 || Math.abs(dy) > 2 || touches.length > 1;
  mapCenter.x = clampMapCenter(mapTouch.originX + (dx / mapTouch.width) * 100, 'x');
  mapCenter.y = clampMapCenter(mapTouch.originY + (dy / mapTouch.height) * 100, 'y');
}

function endMapTouch() {
  mapTouch.active = false;
  if (mapTouch.moved) {
    mapDrag.moved = true;
    window.setTimeout(() => {
      mapDrag.moved = false;
      mapTouch.moved = false;
    }, 180);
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
  if (Date.now() < mapDrillClickGuardUntil.value) {
    return;
  }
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
  if (next && key === 'customer' && isServerCustomerListPage.value) {
    refreshCustomerNameOptions();
  }
  if (next) {
    nextTick(() => {
      const input = [...document.querySelectorAll('.crm-filter-menu .crm-filter-search')]
        .find(element => element.offsetParent !== null);
      input?.focus?.();
      input?.select?.();
    });
  }
}

function filterSearchPlaceholder(key) {
  if (key.includes('Customer') || key === 'customer') return '搜索客户';
  if (key.includes('Owner') || key === 'owner') return '搜索业务员';
  if (key.includes('Dept') || key === 'dept' || key === 'formDepartment' || key === 'bulkTransferDepartment') return '搜索部门';
  if (key.includes('Province')) return '搜索省份';
  if (key.includes('City')) return '搜索城市';
  if (key.includes('Level') || key === 'level') return '搜索等级';
  return '搜索';
}

function setFilterValue(key, value) {
  if (key === 'dept' || key === 'mapTableDept') filterDept.value = value;
  if (key === 'owner' || key === 'mapTableOwner') filterOwner.value = value;
  if (key === 'bulkTransferOwner') {
    const employee = findAssignableEmployeeByUserId(value);
    selectBulkTransferOwner(employee);
    return;
  }
  if (key === 'bulkTransferDepartment') bulkTransferTarget.department = value;
  if (key === 'mapDept') mapDept.value = value;
  if (key === 'mapOwner') mapOwner.value = value;
  if (key === 'mapLevel') mapLevel.value = value || '全部';
  if (key === 'formOwner') {
    const employee = findEmployeeByName(value);
    if (employee) setOwner(employee);
    else form.owner = value;
  }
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
    const cityOptions = key === 'mapGeoProvince' ? listCityOptions.value : activeCityOptions.value;
    if (listCity.value && !cityOptions.some(option => option.value === listCity.value)) {
      listCity.value = '';
    }
  }
  if (key === 'geoCity' || key === 'mapGeoCity') listCity.value = value;
  if (key === 'level') filterLevel.value = value;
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
    return;
  }
  if (key === 'formProvince' && option.value) {
    dropdowns[key] = false;
    filterSearchTerms[key] = '';
    if (formCityOptions.value.length) {
      dropdowns.formCity = true;
      filterSearchTerms.formCity = '';
      filterActiveIndex.formCity = 0;
      return;
    }
  }
  dropdowns[key] = false;
  filterSearchTerms[key] = '';
  filterActiveIndex[key] = 0;
}

async function refreshCustomerNameOptions() {
  if (isCustomerMapPage.value || recycleMode.value) return;
  const seq = customerNameOptionSeq.value + 1;
  customerNameOptionSeq.value = seq;
  customerNameOptionLoading.value = true;
  try {
    const options = await loadCustomerNameOptions(customerNameOptionRequestParams());
    if (seq === customerNameOptionSeq.value) {
      customerNameRemoteOptions.value = normalizeOptionItems(options);
      clampFilterActiveIndex('customer');
    }
  } catch {
    if (seq === customerNameOptionSeq.value) {
      customerNameRemoteOptions.value = [];
    }
  } finally {
    if (seq === customerNameOptionSeq.value) {
      customerNameOptionLoading.value = false;
    }
  }
}

function scheduleCustomerNameOptionsRefresh() {
  window.clearTimeout(customerNameOptionTimer);
  customerNameOptionTimer = window.setTimeout(() => {
    refreshCustomerNameOptions();
  }, 180);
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
  if (key === 'customer' && isServerCustomerListPage.value) {
    return options;
  }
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
    mapLevel: mapLevelOptions.value,
    mapTableDept: deptOptions.value,
    mapTableOwner: ownerOptions.value,
    mapGeoProvince: listProvinceOptions.value,
    mapGeoCity: listCityOptions.value,
    customer: activeCustomerNameOptions.value,
    geoProvince: activeProvinceOptions.value,
    geoCity: activeCityOptions.value,
    dept: activeDeptOptions.value,
    owner: activeOwnerOptions.value,
    bulkTransferOwner: bulkTransferOwnerOptions.value,
    bulkTransferDepartment: bulkTransferDepartmentOptions.value,
    level: levelOptions.value,
    formOwner: formOwnerOptions.value,
    formDepartment: formDepartmentOptions.value,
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
  customerFiltersOpen.value = false;
  mapFiltersOpen.value = false;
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
  window.addEventListener(MOBILE_BACK_REQUEST_EVENT, handleMobileBackRequest);
  loadChinaMap();
  nextTick(() => updateMapViewportSize());
});

onBeforeUnmount(() => {
  document.removeEventListener('mousedown', onDocumentMouseDown);
  window.removeEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  window.removeEventListener(MOBILE_BACK_REQUEST_EVENT, handleMobileBackRequest);
  window.clearTimeout(mapDrag.timer);
  window.clearTimeout(customerNameOptionTimer);
  if (customerRequiredToastTimer) window.clearTimeout(customerRequiredToastTimer);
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

function customerDisplayName(customer) {
  return String(customer?.name || '').trim();
}

const deptOptions = computed(() => sortDepartmentNamesByOrder([...new Set(tableCustomerRows.value
  .flatMap(customerDepartmentNames)
  .filter(Boolean))], crmDepartmentOrderMap.value)
  .map(value => ({ value, label: value })));
const serverDeptOptions = computed(() => customerFilterOptions.value.departments || []);
const ownerOptions = computed(() => sortOwnerNamesByDepartmentOrder(tableCustomerRows.value
  .filter(c => !filterDept.value || customerDepartmentNames(c).includes(filterDept.value))
  .map(c => c.owner)
  .filter(Boolean), tableCustomerRows.value)
  .map(value => ({ value, label: value })));
const serverOwnerOptions = computed(() => customerFilterOptions.value.owners || []);
const customerNameOptions = computed(() => {
  const seen = new Set();
  return tableCustomerRows.value
    .filter(customer => customer?.name && !seen.has(customer.name) && seen.add(customer.name))
    .map(customer => ({ value: customer.name, label: customerDisplayName(customer) }));
});
const serverCustomerNameOptions = computed(() => customerFilterOptions.value.customers || []);
const remoteCustomerNameOptions = computed(() => {
  const rows = customerNameRemoteOptions.value.length ? customerNameRemoteOptions.value : serverCustomerNameOptions.value;
  if (filterName.value && !rows.some(option => option.value === filterName.value)) {
    return [{ value: filterName.value, label: filterName.value }, ...rows];
  }
  return rows;
});
const mapDeptOptions = computed(() => deptOptions.value);
const mapOwnerOptions = computed(() => sortOwnerNamesByDepartmentOrder(enrichedCustomers.value
  .filter(c => !mapDept.value || customerDepartmentNames(c).includes(mapDept.value))
  .map(c => c.owner)
  .filter(Boolean), enrichedCustomers.value)
  .map(value => ({ value, label: value })));
const listProvinceOptions = computed(() => regionOptions());
const serverProvinceOptions = computed(() => regionOptions());
const listCityOptions = computed(() => listProvince.value ? regionOptions('city', listProvince.value) : []);
const serverCityOptions = computed(() => listCityOptions.value);
const activeCustomerNameOptions = computed(() => isServerCustomerListPage.value ? remoteCustomerNameOptions.value : customerNameOptions.value);
const activeDeptOptions = computed(() => isServerCustomerListPage.value ? serverDeptOptions.value : deptOptions.value);
const activeOwnerOptions = computed(() => isServerCustomerListPage.value ? serverOwnerOptions.value : ownerOptions.value);
const activeProvinceOptions = computed(() => isServerCustomerListPage.value ? serverProvinceOptions.value : listProvinceOptions.value);
const activeCityOptions = computed(() => isServerCustomerListPage.value ? serverCityOptions.value : listCityOptions.value);
const levelOptions = computed(() => customerLevelChoices.map(value => ({ value, label: value })));
const mapLevelOptions = computed(() => [{ value: '全部', label: '全部等级' }, ...levelOptions.value]);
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
watch(() => filterSearchTerms.customer, () => {
  if (dropdowns.customer && isServerCustomerListPage.value) {
    scheduleCustomerNameOptionsRefresh();
  }
});
watch(() => filterSearchTerms.geoProvince, () => resetFilterActiveIndex('geoProvince'));
watch(() => filterSearchTerms.geoCity, () => resetFilterActiveIndex('geoCity'));
watch(() => filterSearchTerms.dept, () => resetFilterActiveIndex('dept'));
watch(() => filterSearchTerms.owner, () => resetFilterActiveIndex('owner'));
watch(() => filterSearchTerms.bulkTransferOwner, () => resetFilterActiveIndex('bulkTransferOwner'));
watch(() => filterSearchTerms.bulkTransferDepartment, () => resetFilterActiveIndex('bulkTransferDepartment'));
watch(() => filterSearchTerms.level, () => resetFilterActiveIndex('level'));
watch(() => filterSearchTerms.formOwner, () => resetFilterActiveIndex('formOwner'));
watch(() => filterSearchTerms.formDepartment, () => resetFilterActiveIndex('formDepartment'));
watch(() => filterSearchTerms.formProvince, () => resetFilterActiveIndex('formProvince'));
watch(() => filterSearchTerms.formCity, () => resetFilterActiveIndex('formCity'));
watch(mapOwnerOptions, () => clampFilterActiveIndex('mapOwner'));
watch(customerNameOptions, () => clampFilterActiveIndex('mapCustomer'));
watch(activeCustomerNameOptions, () => clampFilterActiveIndex('customer'));
watch(ownerOptions, () => clampFilterActiveIndex('mapTableOwner'));
watch(activeOwnerOptions, () => clampFilterActiveIndex('owner'));
watch(bulkTransferOwnerOptions, () => clampFilterActiveIndex('bulkTransferOwner'));
watch(bulkTransferDepartmentOptions, () => clampFilterActiveIndex('bulkTransferDepartment'));
watch(deptOptions, () => {
  clampFilterActiveIndex('mapDept');
  clampFilterActiveIndex('mapTableDept');
  if (mapDept.value && !deptOptions.value.some(option => option.value === mapDept.value)) {
    mapDept.value = '';
  }
});
watch(activeDeptOptions, () => {
  clampFilterActiveIndex('dept');
  if (filterDept.value && !activeDeptOptions.value.some(option => option.value === filterDept.value)) {
    filterDept.value = '';
  }
});
watch(formOwnerOptions, () => clampFilterActiveIndex('formOwner'));
watch(formDepartmentOptions, () => clampFilterActiveIndex('formDepartment'));
watch(formProvinceOptions, () => clampFilterActiveIndex('formProvince'));
watch(formCityOptions, () => clampFilterActiveIndex('formCity'));
watch(levelOptions, () => {
  clampFilterActiveIndex('mapLevel');
  clampFilterActiveIndex('level');
});
watch(mapLevelOptions, () => clampFilterActiveIndex('mapLevel'));
watch(listProvinceOptions, () => clampFilterActiveIndex('mapGeoProvince'));
watch(activeProvinceOptions, () => clampFilterActiveIndex('geoProvince'));
watch(listCityOptions, () => clampFilterActiveIndex('mapGeoCity'));
watch(activeCityOptions, () => clampFilterActiveIndex('geoCity'));

watch(filterDept, () => {
  if (filterOwner.value && !activeOwnerOptions.value.some(option => option.value === filterOwner.value)) {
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
      <div class="flex h-full min-h-0 select-none flex-col overflow-hidden bg-slate-100">
        <div class="relative h-full min-h-0 overflow-hidden bg-slate-100">
          <div
            class="absolute inset-0 z-0 flex flex-col transition-opacity"
            :class="[
              selectedProvince ? 'pointer-events-none opacity-0' : 'opacity-100',
            ]"
          >
            <section class="crm-phone-filter-sticky crm-phone-map-topbar">
              <div class="crm-phone-map-topline">
                <button
                  type="button"
                  class="crm-phone-filter-toggle"
                  :class="{ 'is-active': mapFiltersOpen || mapActiveFilterCount }"
                  @click="mapFiltersOpen = !mapFiltersOpen"
                >
                  {{ mapFiltersOpen ? '收起' : '筛选' }}
                  <span v-if="mapActiveFilterCount" class="crm-phone-filter-badge">{{ mapActiveFilterCount }}</span>
                </button>

                <div class="crm-phone-map-summary">
                  <div>
                    <span>客户</span>
                    <strong>{{ mapSummary.customerCount }}</strong>
                  </div>
                  <div>
                    <span>商机</span>
                    <strong>{{ moneyWan(mapSummary.opportunityAmount) }}</strong>
                  </div>
                  <div>
                    <span>成交</span>
                    <strong>{{ moneyWan(mapSummary.dealAmount) }}</strong>
                  </div>
                </div>
              </div>

              <div class="crm-phone-map-metric-row">
                <button
                  v-for="metric in mapMetricOptions"
                  :key="metric"
                  type="button"
                  class="crm-phone-map-metric"
                  :class="{ 'is-active': mapMetric === metric }"
                  @click="mapMetric = metric"
                >
                  {{ metric }}
                </button>
              </div>

              <div v-if="mapFiltersOpen" class="crm-phone-filter-float">
                <div class="grid grid-cols-2 gap-2">
                  <div :ref="el => setFilterRef('mapCustomer', el)" class="relative col-span-2">
                    <button type="button" class="crm-phone-filter-trigger" :class="{ 'is-active': filterName, 'is-open': dropdowns.mapCustomer }" @click="toggleFilter('mapCustomer')">
                      <span class="crm-filter-value">{{ filterDisplay(filterName, customerNameOptions, '客户名称') }}</span>
                      <span v-if="filterName" class="crm-filter-clear" @click.stop="clearFilter('mapCustomer')">×</span>
                    </button>
                    <div v-if="dropdowns.mapCustomer" class="crm-filter-menu crm-phone-filter-menu">
                      <div class="crm-filter-search-wrap">
                        <input ref="customerFilterSearchInput" v-model.trim="filterSearchTerms.mapCustomer" class="crm-filter-search" placeholder="搜索客户" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapCustomer')" />
                      </div>
                      <button v-for="(option, index) in filteredFilterOptions('mapCustomer', customerNameOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.mapCustomer === index }" @click="selectFilter('mapCustomer', option)">
                        <span class="truncate">{{ option.label }}</span>
                      </button>
                      <div v-if="!filteredFilterOptions('mapCustomer', customerNameOptions).length" class="crm-filter-empty">无匹配客户</div>
                    </div>
                  </div>

                  <div :ref="el => setFilterRef('mapDept', el)" class="relative min-w-0">
                    <button type="button" class="crm-phone-filter-trigger" :class="{ 'is-active': mapDept, 'is-open': dropdowns.mapDept }" @click="toggleFilter('mapDept')">
                      <span class="crm-filter-value">{{ filterDisplay(mapDept, mapDeptOptions, '部门') }}</span>
                      <span v-if="mapDept" class="crm-filter-clear" @click.stop="clearFilter('mapDept')">×</span>
                    </button>
                    <div v-if="dropdowns.mapDept" class="crm-filter-menu crm-phone-filter-menu crm-phone-filter-menu--left">
                      <div class="crm-filter-search-wrap">
                        <input v-model.trim="filterSearchTerms.mapDept" class="crm-filter-search" :placeholder="filterSearchPlaceholder('mapDept')" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapDept')" />
                      </div>
                      <button v-for="(option, index) in filteredFilterOptions('mapDept', mapDeptOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.mapDept === index }" @click="selectFilter('mapDept', option)">
                        <span class="truncate">{{ option.label }}</span>
                      </button>
                      <div v-if="!filteredFilterOptions('mapDept', mapDeptOptions).length" class="crm-filter-empty">无匹配部门</div>
                    </div>
                  </div>

                  <div :ref="el => setFilterRef('mapOwner', el)" class="relative min-w-0">
                    <button type="button" class="crm-phone-filter-trigger" :class="{ 'is-active': mapOwner, 'is-open': dropdowns.mapOwner }" @click="toggleFilter('mapOwner')">
                      <span class="crm-filter-value">{{ filterDisplay(mapOwner, mapOwnerOptions, '业务员') }}</span>
                      <span v-if="mapOwner" class="crm-filter-clear" @click.stop="clearFilter('mapOwner')">×</span>
                    </button>
                    <div v-if="dropdowns.mapOwner" class="crm-filter-menu crm-phone-filter-menu crm-phone-filter-menu--right">
                      <div class="crm-filter-search-wrap">
                        <input ref="mapOwnerFilterSearchInput" v-model.trim="filterSearchTerms.mapOwner" class="crm-filter-search" placeholder="搜索业务员" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapOwner')" />
                      </div>
                      <button v-for="(option, index) in filteredFilterOptions('mapOwner', mapOwnerOptions)" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': filterActiveIndex.mapOwner === index }" @click="selectFilter('mapOwner', option)">
                        {{ option.label }}
                      </button>
                      <div v-if="!filteredFilterOptions('mapOwner', mapOwnerOptions).length" class="crm-filter-empty">无匹配人员</div>
                    </div>
                  </div>

                  <div :ref="el => setFilterRef('mapLevel', el)" class="relative min-w-0">
                    <button type="button" class="crm-phone-filter-trigger" :class="{ 'is-active': mapLevel !== '全部', 'is-open': dropdowns.mapLevel }" @click="toggleFilter('mapLevel')">
                      <span class="crm-filter-value">{{ filterDisplay(mapLevel, mapLevelOptions, '等级') }}</span>
                      <span v-if="mapLevel !== '全部'" class="crm-filter-clear" @click.stop="clearFilter('mapLevel')">×</span>
                    </button>
                    <div v-if="dropdowns.mapLevel" class="crm-filter-menu crm-phone-filter-menu crm-phone-filter-menu--right">
                      <div class="crm-filter-search-wrap">
                        <input v-model.trim="filterSearchTerms.mapLevel" class="crm-filter-search" :placeholder="filterSearchPlaceholder('mapLevel')" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapLevel')" />
                      </div>
                      <button v-for="(option, index) in filteredFilterOptions('mapLevel', mapLevelOptions)" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': filterActiveIndex.mapLevel === index }" @click="selectFilter('mapLevel', option)">
                        {{ option.label }}
                      </button>
                      <div v-if="!filteredFilterOptions('mapLevel', mapLevelOptions).length" class="crm-filter-empty">无匹配等级</div>
                    </div>
                  </div>

                  <button
                    v-if="mapActiveFilterCount"
                    type="button"
                    class="crm-phone-chip crm-phone-chip-warning col-span-2"
                    @click="resetMapFilters"
                  >
                    重置
                  </button>
                </div>
              </div>
            </section>

            <div
              ref="mapViewportRef"
              class="crm-phone-map-viewport min-h-0 flex-1"
              :class="mapDrag.active ? 'cursor-grabbing' : 'cursor-grab'"
              @wheel="handleMapWheel"
              @mousedown="startMapDrag"
              @mousemove="moveMapDrag"
              @mouseup="endMapDrag"
              @mouseleave="endMapDrag"
              @touchstart="startMapTouch"
              @touchmove="moveMapTouch"
              @touchend="endMapTouch"
              @touchcancel="endMapTouch"
            >
              <div v-if="!mapLoaded" class="flex h-full items-center justify-center text-gray-500">
                {{ mapError ? '地图数据加载失败' : '地图数据加载中...' }}
              </div>
              <v-chart
                v-else
                :option="mapOption"
                style="height:100%;width:100%"
                autoresize
                @click="handleMapClick"
              />

              <div v-if="mapError" class="crm-phone-map-fallback">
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
          </div>

          <div class="crm-phone-map-drilldown absolute inset-0 z-10 flex flex-col bg-slate-100 transition-opacity" :class="selectedProvince ? 'opacity-100' : 'pointer-events-none opacity-0'">
            <section class="crm-phone-map-drill-head">
              <div class="crm-phone-map-drill-topline">
                <div class="crm-phone-map-drill-actions">
                  <button type="button" class="crm-phone-map-back" @click="backToMap">
                    <ChevronLeft class="h-4 w-4" /> 全国地图
                  </button>
                  <button
                    type="button"
                    class="crm-phone-filter-toggle"
                    :class="{ 'is-active': mapFiltersOpen || mapActiveFilterCount }"
                    @click="mapFiltersOpen = !mapFiltersOpen"
                  >
                    {{ mapFiltersOpen ? '收起' : '筛选' }}
                    <span v-if="mapActiveFilterCount" class="crm-phone-filter-badge">{{ mapActiveFilterCount }}</span>
                  </button>
                  <button
                    v-if="mapActiveFilterCount"
                    type="button"
                    class="crm-phone-chip crm-phone-chip-warning"
                    @click="resetMapFilters"
                  >
                    重置
                  </button>
                </div>

                <div class="crm-phone-map-drill-summary">
                  <div>
                    <span>客户</span>
                    <strong>{{ mapSearchRows.length }}</strong>
                  </div>
                  <div>
                    <span>商机</span>
                    <strong>{{ moneyWan(mapTableSummary.oppAmount) }}</strong>
                  </div>
                  <div>
                    <span>成交</span>
                    <strong>{{ moneyWan(mapTableSummary.wonAmount) }}</strong>
                  </div>
                </div>
              </div>

              <div v-if="mapFiltersOpen" class="crm-phone-filter-float crm-phone-map-drill-filter-float">
                <div class="grid grid-cols-2 gap-2">
                  <div :ref="el => setFilterRef('mapCustomerDrill', el)" class="relative col-span-2">
                    <button type="button" class="crm-phone-filter-trigger" :class="{ 'is-active': filterName, 'is-open': dropdowns.mapCustomer }" @click="toggleFilter('mapCustomer')">
                      <span class="crm-filter-value">{{ filterDisplay(filterName, customerNameOptions, '客户名称') }}</span>
                      <span v-if="filterName" class="crm-filter-clear" @click.stop="clearFilter('mapCustomer')">×</span>
                    </button>
                    <div v-if="dropdowns.mapCustomer" class="crm-filter-menu crm-phone-filter-menu">
                      <div class="crm-filter-search-wrap">
                        <input v-model.trim="filterSearchTerms.mapCustomer" class="crm-filter-search" placeholder="搜索客户" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapCustomer')" />
                      </div>
                      <button v-for="(option, index) in filteredFilterOptions('mapCustomer', customerNameOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.mapCustomer === index }" @click="selectFilter('mapCustomer', option)">
                        <span class="truncate">{{ option.label }}</span>
                      </button>
                      <div v-if="!filteredFilterOptions('mapCustomer', customerNameOptions).length" class="crm-filter-empty">无匹配客户</div>
                    </div>
                  </div>

                  <div :ref="el => setFilterRef('mapDeptDrill', el)" class="relative min-w-0">
                    <button type="button" class="crm-phone-filter-trigger" :class="{ 'is-active': mapDept, 'is-open': dropdowns.mapDept }" @click="toggleFilter('mapDept')">
                      <span class="crm-filter-value">{{ filterDisplay(mapDept, mapDeptOptions, '部门') }}</span>
                      <span v-if="mapDept" class="crm-filter-clear" @click.stop="clearFilter('mapDept')">×</span>
                    </button>
                    <div v-if="dropdowns.mapDept" class="crm-filter-menu crm-phone-filter-menu crm-phone-filter-menu--left">
                      <div class="crm-filter-search-wrap">
                        <input v-model.trim="filterSearchTerms.mapDept" class="crm-filter-search" :placeholder="filterSearchPlaceholder('mapDept')" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapDept')" />
                      </div>
                      <button v-for="(option, index) in filteredFilterOptions('mapDept', mapDeptOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.mapDept === index }" @click="selectFilter('mapDept', option)">
                        <span class="truncate">{{ option.label }}</span>
                      </button>
                      <div v-if="!filteredFilterOptions('mapDept', mapDeptOptions).length" class="crm-filter-empty">无匹配部门</div>
                    </div>
                  </div>

                  <div :ref="el => setFilterRef('mapOwnerDrill', el)" class="relative min-w-0">
                    <button type="button" class="crm-phone-filter-trigger" :class="{ 'is-active': mapOwner, 'is-open': dropdowns.mapOwner }" @click="toggleFilter('mapOwner')">
                      <span class="crm-filter-value">{{ filterDisplay(mapOwner, mapOwnerOptions, '业务员') }}</span>
                      <span v-if="mapOwner" class="crm-filter-clear" @click.stop="clearFilter('mapOwner')">×</span>
                    </button>
                    <div v-if="dropdowns.mapOwner" class="crm-filter-menu crm-phone-filter-menu crm-phone-filter-menu--right">
                      <div class="crm-filter-search-wrap">
                        <input v-model.trim="filterSearchTerms.mapOwner" class="crm-filter-search" placeholder="搜索业务员" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapOwner')" />
                      </div>
                      <button v-for="(option, index) in filteredFilterOptions('mapOwner', mapOwnerOptions)" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': filterActiveIndex.mapOwner === index }" @click="selectFilter('mapOwner', option)">
                        {{ option.label }}
                      </button>
                      <div v-if="!filteredFilterOptions('mapOwner', mapOwnerOptions).length" class="crm-filter-empty">无匹配人员</div>
                    </div>
                  </div>

                  <div :ref="el => setFilterRef('mapLevelDrill', el)" class="relative min-w-0">
                    <button type="button" class="crm-phone-filter-trigger" :class="{ 'is-active': mapLevel !== '全部', 'is-open': dropdowns.mapLevel }" @click="toggleFilter('mapLevel')">
                      <span class="crm-filter-value">{{ filterDisplay(mapLevel, mapLevelOptions, '等级') }}</span>
                      <span v-if="mapLevel !== '全部'" class="crm-filter-clear" @click.stop="clearFilter('mapLevel')">×</span>
                    </button>
                    <div v-if="dropdowns.mapLevel" class="crm-filter-menu crm-phone-filter-menu crm-phone-filter-menu--right">
                      <div class="crm-filter-search-wrap">
                        <input v-model.trim="filterSearchTerms.mapLevel" class="crm-filter-search" :placeholder="filterSearchPlaceholder('mapLevel')" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'mapLevel')" />
                      </div>
                      <button v-for="(option, index) in filteredFilterOptions('mapLevel', mapLevelOptions)" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': filterActiveIndex.mapLevel === index }" @click="selectFilter('mapLevel', option)">
                        {{ option.label }}
                      </button>
                      <div v-if="!filteredFilterOptions('mapLevel', mapLevelOptions).length" class="crm-filter-empty">无匹配等级</div>
                    </div>
                  </div>
                </div>
              </div>

              <div class="crm-phone-map-city-scroll">
                <button
                  type="button"
                  class="crm-phone-map-city-chip"
                  :class="{ 'is-active': selectedCity === '全省' }"
                  @click="selectedCity = '全省'"
                >
                  <span>全省</span>
                  <strong>{{ provinceCustomerCount }}</strong>
                </button>
                <button
                  v-for="city in citiesList"
                  :key="city"
                  type="button"
                  class="crm-phone-map-city-chip"
                  :class="{ 'is-active': selectedCity === city }"
                  @click="selectedCity = city"
                >
                  <span>{{ city }}</span>
                  <strong>{{ cityCustomerCount(city) }}</strong>
                </button>
              </div>
            </section>

            <div class="crm-phone-map-card-scroll min-h-0 flex-1 overflow-y-auto">
              <div v-if="!mapPagedRows.length" class="crm-phone-panel px-4 py-12 text-center text-sm text-slate-400">
                {{ recycleMode ? '回收站暂无客户' : isPublicCustomerPage ? '暂无公海客户' : '暂无数据' }}
              </div>
              <div v-else class="space-y-3">
                <button
                  v-for="(r, i) in mapPagedRows"
                  :key="r.id"
                  type="button"
                  class="crm-phone-list-card block w-full p-3 text-left"
                  :class="{ 'is-recycle': recycleMode }"
                  @click="event => rowClicked(event, () => openMapCustomer(r))"
                >
                  <div class="crm-phone-customer-card-head">
                    <div class="crm-phone-customer-card-name">{{ customerDisplayName(r) || '客户名称' }}</div>
                    <div class="crm-phone-customer-card-location">{{ customerAddressLabel(r) }}</div>
                  </div>

                  <div class="crm-phone-customer-card-meta">
                    <div class="crm-phone-customer-card-tags">
                      <span class="crm-phone-customer-card-level-chip" :class="customerCardLevelTone(r.level)">{{ normalizeLevel(r.level) || '-' }}</span>
                      <span v-if="recycleMode" class="crm-phone-customer-card-recycle">回收站</span>
                    </div>
                    <div class="crm-phone-customer-card-owner">{{ r.owner || '-' }}　{{ customerDepartmentLabel(r) || '-' }}</div>
                  </div>

                  <div class="crm-phone-customer-card-rows">
                    <div class="crm-phone-customer-card-row">
                      <span>历史成交</span>
                      <strong>{{ moneyWan(r.wonAmount) }}</strong>
                    </div>
                    <div class="crm-phone-customer-card-row">
                      <span>当年成交</span>
                      <strong>{{ moneyWan(r.wonThisYear) }}</strong>
                    </div>
                    <div class="crm-phone-customer-card-row">
                      <span>商机情况（金额 数量）</span>
                      <strong>{{ moneyWan(r.oppAmount) }} / {{ r.oppCount }}</strong>
                    </div>
                    <div class="crm-phone-customer-card-row crm-phone-customer-card-row--plain">
                      <span>最近拜访</span>
                      <strong>{{ r.lastActivity || '-' }}</strong>
                    </div>
                  </div>
                </button>
              </div>
            </div>

            <div class="crm-phone-pagination">
              <div class="text-xs text-slate-500">第 {{ mapPage }} / {{ mapTotalPages }} 页</div>
              <div class="flex items-center gap-2">
                <button class="crm-phone-page-button" :disabled="mapPage <= 1" @click="mapPage = Math.max(1, mapPage - 1)">上一页</button>
                <button class="crm-phone-page-button" :disabled="mapPage >= mapTotalPages" @click="mapPage = Math.min(mapTotalPages, mapPage + 1)">下一页</button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </template>

    <template v-else>
      <div class="relative flex min-h-0 flex-1 flex-col">
        <div class="flex h-full min-h-0 flex-col bg-white">
          <div v-if="false" class="flex items-center justify-between gap-3 border-b border-gray-100 px-3 py-2">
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

          <div class="crm-phone-list-shell min-h-0 flex-1">
            <section class="crm-phone-filter-sticky">
              <div class="flex items-center justify-between gap-3">
                <div class="min-w-0">
                  <div class="text-xs text-slate-500">共 {{ listTotalCount }} 条</div>
                </div>
                <div class="crm-phone-filter-actions flex shrink-0 items-center gap-2">
                  <button
                    type="button"
                    class="crm-phone-filter-toggle"
                    :class="{ 'is-active': customerFiltersOpen || customerActiveFilterCount }"
                    @click="customerFiltersOpen = !customerFiltersOpen"
                  >
                    {{ customerFiltersOpen ? '收起' : '筛选' }}
                    <span v-if="customerActiveFilterCount" class="crm-phone-filter-badge">{{ customerActiveFilterCount }}</span>
                  </button>
                  <button
                    v-if="customerActiveFilterCount"
                    type="button"
                    class="crm-phone-chip crm-phone-chip-warning"
                    @click="resetCustomerFilters"
                  >
                    重置
                  </button>
                  <button
                    type="button"
                    class="crm-phone-recycle-action"
                    :class="{ 'is-active': recycleMode }"
                    :disabled="recycleBinLoading || deletingCustomer || !!restoringCustomerId"
                    @click="toggleRecycleMode"
                  >
                    {{ recycleMode ? '退出回收站' : '回收站' }}
                  </button>
                  <button
                    v-if="!recycleMode"
                    type="button"
                    class="crm-phone-secondary-action"
                    :disabled="!currentBulkTransferCount || bulkTransferSubmitting"
                    @click="openBulkTransferDialog"
                  >
                    移交
                  </button>
                  <button
                    v-if="!recycleMode"
                    type="button"
                    class="crm-phone-primary-action"
                    @click="createCustomer"
                  >
                    新增
                  </button>
                </div>
              </div>

              <div v-if="recycleMode" class="crm-phone-recycle-note mt-3">
                <RotateCcw class="h-3.5 w-3.5" />
                <span>{{ recycleBinLoading ? '回收站加载中...' : '当前显示已删除客户，打开详情后可恢复。' }}</span>
              </div>
              <div v-if="recycleBinError" class="mt-3 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600">
                {{ recycleBinError }}
              </div>

              <div v-if="customerFiltersOpen" class="crm-phone-filter-float">
                <div class="grid grid-cols-2 gap-2">
                  <div :ref="el => setFilterRef('customer', el)" class="relative col-span-2">
                    <button type="button" class="crm-phone-filter-trigger" :class="{ 'is-active': filterName, 'is-open': dropdowns.customer }" @click="toggleFilter('customer')">
                      <span class="crm-filter-value">{{ filterDisplay(filterName, activeCustomerNameOptions, '客户名称') }}</span>
                      <span v-if="filterName" class="crm-filter-clear" @click.stop="clearFilter('customer')">×</span>
                    </button>
                    <div v-if="dropdowns.customer" class="crm-filter-menu crm-phone-filter-menu">
                      <div class="crm-filter-search-wrap">
                        <input ref="customerFilterSearchInput" v-model.trim="filterSearchTerms.customer" class="crm-filter-search" placeholder="搜索客户" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'customer')" />
                      </div>
                      <div v-if="customerNameOptionLoading" class="crm-filter-empty">搜索中...</div>
                      <button v-for="(option, index) in filteredFilterOptions('customer', activeCustomerNameOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.customer === index }" @click="selectFilter('customer', option)">
                        <span class="truncate">{{ option.label }}</span>
                      </button>
                      <div v-if="!customerNameOptionLoading && !filteredFilterOptions('customer', activeCustomerNameOptions).length" class="crm-filter-empty">无匹配客户</div>
                    </div>
                  </div>

                  <div :ref="el => setFilterRef('dept', el)" class="relative min-w-0">
                    <button type="button" class="crm-phone-filter-trigger" :class="{ 'is-active': filterDept, 'is-open': dropdowns.dept }" @click="toggleFilter('dept')">
                      <span class="crm-filter-value">{{ filterDisplay(filterDept, activeDeptOptions, '部门') }}</span>
                      <span v-if="filterDept" class="crm-filter-clear" @click.stop="clearFilter('dept')">×</span>
                    </button>
                    <div v-if="dropdowns.dept" class="crm-filter-menu crm-phone-filter-menu crm-phone-filter-menu--left">
                      <div class="crm-filter-search-wrap">
                        <input v-model.trim="filterSearchTerms.dept" class="crm-filter-search" :placeholder="filterSearchPlaceholder('dept')" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'dept')" />
                      </div>
                      <button v-for="(option, index) in filteredFilterOptions('dept', activeDeptOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.dept === index }" @click="selectFilter('dept', option)">
                        <span class="truncate">{{ option.label }}</span>
                      </button>
                      <div v-if="!filteredFilterOptions('dept', activeDeptOptions).length" class="crm-filter-empty">无匹配部门</div>
                    </div>
                  </div>

                  <div :ref="el => setFilterRef('owner', el)" class="relative min-w-0">
                    <button type="button" class="crm-phone-filter-trigger" :class="{ 'is-active': filterOwner, 'is-open': dropdowns.owner }" @click="toggleFilter('owner')">
                      <span class="crm-filter-value">{{ filterDisplay(filterOwner, activeOwnerOptions, '业务员') }}</span>
                      <span v-if="filterOwner" class="crm-filter-clear" @click.stop="clearFilter('owner')">×</span>
                    </button>
                    <div v-if="dropdowns.owner" class="crm-filter-menu crm-phone-filter-menu crm-phone-filter-menu--right">
                      <div class="crm-filter-search-wrap">
                        <input ref="ownerFilterSearchInput" v-model.trim="filterSearchTerms.owner" class="crm-filter-search" placeholder="搜索业务员" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'owner')" />
                      </div>
                      <button v-for="(option, index) in filteredFilterOptions('owner', activeOwnerOptions)" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': filterActiveIndex.owner === index }" @click="selectFilter('owner', option)">
                        {{ option.label }}
                      </button>
                      <div v-if="!filteredFilterOptions('owner', activeOwnerOptions).length" class="crm-filter-empty">无匹配人员</div>
                    </div>
                  </div>

                  <div :ref="el => setFilterRef('geoProvince', el)" class="relative min-w-0">
                    <button type="button" class="crm-phone-filter-trigger" :class="{ 'is-active': listProvince, 'is-open': dropdowns.geoProvince }" @click="toggleFilter('geoProvince')">
                      <span class="crm-filter-value">{{ filterDisplay(listProvince, activeProvinceOptions, '省份') }}</span>
                      <span v-if="listProvince" class="crm-filter-clear" @click.stop="clearFilter('geoProvince')">×</span>
                    </button>
                    <div v-if="dropdowns.geoProvince" class="crm-filter-menu crm-phone-filter-menu">
                      <div class="crm-filter-search-wrap">
                        <input ref="provinceFilterSearchInput" v-model.trim="filterSearchTerms.geoProvince" class="crm-filter-search" placeholder="搜索省份" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'geoProvince')" />
                      </div>
                      <button v-for="(option, index) in filteredFilterOptions('geoProvince', activeProvinceOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.geoProvince === index }" @click="selectFilter('geoProvince', option)">
                        <span class="truncate">{{ option.label }}</span>
                      </button>
                      <div v-if="!filteredFilterOptions('geoProvince', activeProvinceOptions).length" class="crm-filter-empty">无匹配省份</div>
                    </div>
                  </div>

                  <div :ref="el => setFilterRef('geoCity', el)" class="relative min-w-0">
                    <button type="button" :disabled="!listProvince" class="crm-phone-filter-trigger" :class="{ 'is-active': listCity, 'is-open': dropdowns.geoCity }" @click="toggleFilter('geoCity', !listProvince)">
                      <span class="crm-filter-value">{{ filterDisplay(listCity, activeCityOptions, '城市') }}</span>
                      <span v-if="listCity" class="crm-filter-clear" @click.stop="clearFilter('geoCity')">×</span>
                    </button>
                    <div v-if="dropdowns.geoCity" class="crm-filter-menu crm-phone-filter-menu crm-phone-filter-menu--right">
                      <div class="crm-filter-search-wrap">
                        <input ref="cityFilterSearchInput" v-model.trim="filterSearchTerms.geoCity" class="crm-filter-search" placeholder="搜索城市" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'geoCity')" />
                      </div>
                      <button v-for="(option, index) in filteredFilterOptions('geoCity', activeCityOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.geoCity === index }" @click="selectFilter('geoCity', option)">
                        <span class="truncate">{{ option.label }}</span>
                      </button>
                      <div v-if="!filteredFilterOptions('geoCity', activeCityOptions).length" class="crm-filter-empty">无匹配城市</div>
                    </div>
                  </div>

                  <div :ref="el => setFilterRef('level', el)" class="relative min-w-0">
                    <button type="button" class="crm-phone-filter-trigger" :class="{ 'is-active': filterLevel, 'is-open': dropdowns.level }" @click="toggleFilter('level')">
                      <span class="crm-filter-value">{{ filterDisplay(filterLevel, levelOptions, '等级') }}</span>
                      <span v-if="filterLevel" class="crm-filter-clear" @click.stop="clearFilter('level')">×</span>
                    </button>
                    <div v-if="dropdowns.level" class="crm-filter-menu crm-phone-filter-menu crm-phone-filter-menu--right">
                      <div class="crm-filter-search-wrap">
                        <input v-model.trim="filterSearchTerms.level" class="crm-filter-search" :placeholder="filterSearchPlaceholder('level')" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'level')" />
                      </div>
                      <button v-for="(option, index) in filteredFilterOptions('level', levelOptions)" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': filterActiveIndex.level === index }" @click="selectFilter('level', option)">
                        {{ option.label }}
                      </button>
                      <div v-if="!filteredFilterOptions('level', levelOptions).length" class="crm-filter-empty">无匹配等级</div>
                    </div>
                  </div>

                </div>
              </div>
            </section>

            <div class="crm-phone-customer-scroll min-h-0 flex-1 overflow-y-auto">
              <div v-if="recycleMode && recycleBinLoading" class="crm-phone-panel px-4 py-12 text-center text-sm text-slate-400">
                回收站加载中...
              </div>
              <div v-else-if="!pagedCustomers.length" class="crm-phone-panel px-4 py-12 text-center text-sm text-slate-400">
                {{ recycleMode ? '回收站暂无客户' : isPublicCustomerPage ? '暂无公海客户' : '暂无数据' }}
              </div>
              <div v-else class="space-y-3">
                <button
                  v-for="(r, i) in pagedCustomers"
                  :key="r.id"
                  type="button"
                  class="crm-phone-list-card block w-full p-3 text-left"
                  :class="{ 'is-recycle': recycleMode }"
                  @click="event => rowClicked(event, () => openDetail(r))"
                >
                  <div class="crm-phone-customer-card-head">
                    <div class="crm-phone-customer-card-name">{{ customerDisplayName(r) || '客户名称' }}</div>
                    <div class="crm-phone-customer-card-location">{{ customerAddressLabel(r) }}</div>
                  </div>

                  <div class="crm-phone-customer-card-meta">
                    <div class="crm-phone-customer-card-tags">
                      <span class="crm-phone-customer-card-level-chip" :class="customerCardLevelTone(r.level)">{{ normalizeLevel(r.level) || '-' }}</span>
                      <span v-if="recycleMode" class="crm-phone-customer-card-recycle">回收站</span>
                    </div>
                    <div class="crm-phone-customer-card-owner">{{ r.owner || '-' }}　{{ customerDepartmentLabel(r) || '-' }}</div>
                  </div>

                  <div class="crm-phone-customer-card-rows">
                    <div class="crm-phone-customer-card-row">
                      <span>历史成交</span>
                      <strong>{{ moneyWan(r.wonAmount) }}</strong>
                    </div>
                    <div class="crm-phone-customer-card-row">
                      <span>当年成交</span>
                      <strong>{{ moneyWan(r.wonThisYear) }}</strong>
                    </div>
                    <div class="crm-phone-customer-card-row">
                      <span>商机情况（金额 数量）</span>
                      <strong>{{ moneyWan(r.oppAmount) }} / {{ r.oppCount }}</strong>
                    </div>
                    <div class="crm-phone-customer-card-row crm-phone-customer-card-row--plain">
                      <span>最近拜访</span>
                      <strong>{{ r.lastActivity || '-' }}</strong>
                    </div>
                  </div>
                </button>
              </div>
            </div>

            <div class="crm-phone-pagination">
              <div class="text-xs text-slate-500">第 {{ listPage }} / {{ listTotalPages }} 页</div>
              <div class="flex items-center gap-2">
                <button class="crm-phone-page-button" :disabled="listPage <= 1" @click="listPage = Math.max(1, listPage - 1)">上一页</button>
                <button class="crm-phone-page-button" :disabled="listPage >= listTotalPages" @click="listPage = Math.min(listTotalPages, listPage + 1)">下一页</button>
              </div>
            </div>
          </div>

        </div>
      </div>
    </template>
  </div>

  <Teleport to="body">
    <div v-if="bulkTransferOpen" class="crm-phone-confirm-mask crm-phone-sheet-mask" v-backdrop-dismiss="closeBulkTransferDialog">
      <div class="crm-phone-batch-sheet" @click.stop>
        <div class="crm-phone-bottom-grip mx-auto mt-2 mb-2" />
        <div class="crm-phone-batch-sheet-head">
          <div>
            <div class="crm-phone-batch-title">批量移交客户</div>
            <p class="crm-phone-batch-subtitle">当前筛选结果共 {{ currentBulkTransferCount }} 个客户</p>
          </div>
          <button class="rounded-md p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-600" :disabled="bulkTransferSubmitting" @click="closeBulkTransferDialog">
            <X class="h-4 w-4" />
          </button>
        </div>

        <div class="crm-phone-batch-sheet-body">
          <div class="crm-phone-batch-field">
            <label class="crm-phone-batch-label">接收业务员</label>
            <div :ref="el => setFilterRef('bulkTransferOwner', el)" class="relative">
              <button
                type="button"
                class="crm-phone-filter-trigger"
                :class="{ 'is-active': bulkTransferTarget.owner, 'is-open': dropdowns.bulkTransferOwner }"
                @click="toggleFilter('bulkTransferOwner')"
              >
                <span class="crm-filter-value">{{ bulkTransferTarget.owner || '请选择业务员' }}</span>
                <ChevronDown class="h-3.5 w-3.5 shrink-0 text-gray-400" />
              </button>
              <div v-if="dropdowns.bulkTransferOwner" class="crm-filter-menu crm-phone-filter-menu">
                <div class="crm-filter-search-wrap">
                  <input
                    ref="bulkTransferOwnerSearchInput"
                    v-model.trim="filterSearchTerms.bulkTransferOwner"
                    class="crm-filter-search"
                    placeholder="搜索业务员"
                    @click.stop
                    @mousedown.stop
                    @keydown="onFilterSearchKeydown($event, 'bulkTransferOwner')"
                  />
                </div>
                <button
                  v-for="(option, index) in filteredFilterOptions('bulkTransferOwner', bulkTransferOwnerOptions)"
                  :key="option.value"
                  type="button"
                  class="crm-filter-option justify-start"
                  :class="{ 'is-selected': filterActiveIndex.bulkTransferOwner === index }"
                  @click="selectFilter('bulkTransferOwner', option)"
                >
                  <span class="min-w-0 flex-1 truncate text-left">{{ option.label }}</span>
                  <span
                    class="ml-2 shrink-0 truncate text-[11px] font-medium"
                    :class="filterActiveIndex.bulkTransferOwner === index ? 'text-blue-100' : 'text-slate-400'"
                  >
                    {{ option.employee.departments.map(department => department.name).join(' / ') || '未分配部门' }}
                  </span>
                </button>
                <div v-if="!filteredFilterOptions('bulkTransferOwner', bulkTransferOwnerOptions).length" class="crm-filter-empty">无匹配人员</div>
              </div>
            </div>
          </div>

          <div class="crm-phone-batch-field">
            <label class="crm-phone-batch-label">当前 CRM 部门</label>
            <div class="crm-phone-filter-trigger is-active">
              <span class="crm-filter-value" :title="bulkTransferTarget.department || '-'">{{ bulkTransferTarget.department || '-' }}</span>
            </div>
          </div>

          <div class="crm-phone-batch-summary">
            <span>移交客户数</span>
            <strong>{{ currentBulkTransferCount }}</strong>
          </div>

          <p v-if="bulkTransferError" class="rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600">{{ bulkTransferError }}</p>
        </div>

        <div class="crm-phone-batch-sheet-actions">
          <button class="crm-phone-bottom-secondary-button flex-1" :disabled="bulkTransferSubmitting" @click="closeBulkTransferDialog">取消</button>
          <button class="crm-phone-bottom-primary-button flex-1" :disabled="bulkTransferSubmitting || !currentBulkTransferCount" @click="requestBulkTransferConfirm">下一步</button>
        </div>
      </div>
    </div>

    <div v-if="bulkTransferConfirmOpen" class="crm-phone-confirm-mask" v-backdrop-dismiss="() => { !bulkTransferSubmitting && (bulkTransferConfirmOpen = false) }">
      <div class="crm-phone-confirm-card" @click.stop>
        <div class="crm-phone-confirm-title">确认批量移交？</div>
        <p class="crm-phone-confirm-text">将当前筛选结果中的 {{ currentBulkTransferCount }} 个客户移交给 {{ bulkTransferTarget.owner }}，所属部门按接收业务员当前 CRM 部门显示。</p>
        <p class="crm-phone-confirm-text crm-phone-confirm-text-danger">此操作会直接修改后端客户负责人，请确认筛选条件无误。</p>
        <div class="crm-phone-confirm-actions">
          <button class="crm-phone-confirm-button crm-phone-confirm-button-secondary" :disabled="bulkTransferSubmitting" @click="bulkTransferConfirmOpen = false">返回修改</button>
          <button class="crm-phone-confirm-button crm-phone-confirm-button-danger" :disabled="bulkTransferSubmitting" @click="confirmBulkTransfer">
            {{ bulkTransferSubmitting ? '移交中...' : '确认移交' }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>

  <Teleport to="body">
    <div v-if="selectedCustomer" data-crm-overlay-root class="fixed inset-0 flex items-end justify-center" :class="drawerOnly ? 'z-[100]' : 'z-50'">
      <div data-crm-overlay-backdrop class="crm-phone-bottom-mask absolute inset-0" v-backdrop-dismiss="requestCloseDetail" />
      <div data-crm-overlay-content class="crm-phone-bottom-drawer-panel crm-phone-customer-detail-panel relative flex w-full flex-col bg-white shadow-2xl" @click.stop>
        <div class="crm-phone-bottom-grip mx-auto mt-2" />
        <div class="crm-phone-drawer-header">
          <div class="min-w-0 flex-1">
            <div class="crm-phone-drawer-kicker">{{ isCreatingCustomer ? '新增客户' : '客户详情' }}</div>
            <h3 class="crm-phone-drawer-title">{{ customerDisplayName(selectedCustomer) || '新增客户' }}</h3>
            <div v-if="!isCreatingCustomer" class="crm-phone-drawer-tags">
              <span :class="levelBubbleColors[normalizeLevel(selectedCustomer.level)] || 'bg-gray-50 text-gray-600 border-gray-200'">{{ normalizeLevel(selectedCustomer.level) || '-' }}</span>
            </div>
          </div>
          <button class="crm-phone-drawer-close" @click="requestCloseDetail">
            <X class="h-4.5 w-4.5 text-gray-400" />
          </button>
        </div>

        <div v-if="!isCreatingCustomer" class="z-10 shrink-0 border-b border-slate-100 bg-white px-4 py-2">
          <div class="crm-phone-bottom-tabs flex items-center gap-1 overflow-x-auto">
            <button
              v-for="tab in [
                { key: 'basic', label: '基础信息' },
                { key: 'visits', label: '拜访记录' },
                { key: 'deals', label: '历史成交' },
              ]"
              :key="tab.key"
              class="crm-phone-bottom-tab-button"
              :class="[
                drawerTab === tab.key ? 'is-active' : '',
                isCreatingCustomer && tab.key !== 'basic' ? 'pointer-events-none opacity-40' : '',
              ]"
              @click="setDrawerTab(tab.key)"
            >
              {{ tab.label }}
            </button>
          </div>
        </div>

        <div class="crm-phone-bottom-drawer-body flex flex-1 flex-col gap-3 bg-slate-100 px-4 pb-4 pt-3" :class="!isCreatingCustomer && drawerTab === 'visits' ? 'overflow-hidden' : 'overflow-y-auto'" style="scrollbar-width:none">
          <template v-if="isCreatingCustomer || drawerTab === 'basic'">
            <div class="crm-phone-detail-card">
              <div class="crm-phone-assignment-grid">
                <div class="crm-phone-assignment-row flex min-h-[50px] items-center justify-between gap-4 rounded-md border border-gray-200 bg-gray-50 px-4 py-2.5" data-customer-required="owner" :class="{ 'is-required-missing': isRequiredMissing('owner') }">
                  <div class="crm-phone-assignment-label flex items-center gap-2 text-gray-500">
                    <Users class="h-4 w-4" />
                    <span class="text-xs font-medium">业务员</span>
                  </div>
                  <div v-if="editing && canEditSelectedCustomerOwner" :ref="el => setFilterRef('formOwner', el)" class="crm-phone-assignment-picker crm-phone-assignment-picker--left relative">
                    <button type="button" class="crm-filter-trigger h-[2.35rem] w-full px-3 text-sm" :class="{ 'is-active': form.owner, 'is-open': dropdowns.formOwner }" @click="toggleFilter('formOwner')">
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
                  <div v-else class="crm-phone-assignment-value min-w-0 truncate text-right text-[15px] font-semibold text-gray-800" :title="(editing ? form.owner : selectedCustomer.owner) || '-'">{{ (editing ? form.owner : selectedCustomer.owner) || '-' }}</div>
                </div>
                <div class="crm-phone-assignment-row flex min-h-[50px] items-center justify-between gap-4 rounded-md border border-gray-200 bg-gray-50 px-4 py-2.5">
                  <div class="crm-phone-assignment-label flex items-center gap-2 text-gray-500">
                    <Building class="h-4 w-4" />
                    <span class="text-xs font-medium">所属部门</span>
                  </div>
                  <div class="crm-phone-assignment-value min-w-0 truncate text-right text-[15px] font-semibold text-gray-800" :title="(editing ? formDepartmentLabel() : customerDepartmentLabel(selectedCustomer)) || '-'">{{ (editing ? formDepartmentLabel() : customerDepartmentLabel(selectedCustomer)) || '-' }}</div>
                </div>
                <div class="crm-phone-participant-row rounded-md border border-gray-200 bg-gray-50 px-4 py-2.5">
                  <div class="crm-phone-participant-label flex items-center gap-2 text-gray-500">
                    <Users class="h-4 w-4" />
                    <span class="text-xs font-medium">参与人员</span>
                  </div>
                  <div v-if="editing" ref="participantPickerRef" data-participant-picker class="relative">
                    <div class="crm-phone-participant-picker flex min-h-[34px] flex-wrap items-center gap-1.5 rounded-md border border-gray-200 bg-white px-2 py-1.5 shadow-sm">
                      <span
                        v-for="name in form.participants || []"
                        :key="name"
                        class="crm-phone-participant-chip"
                      >
                        {{ name }}
                        <button type="button" @click.stop="removeParticipant(name)">×</button>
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
                  <div v-else class="crm-phone-participant-display flex min-h-[1.75rem] flex-wrap items-center gap-1.5">
                    <span
                      v-for="name in customerParticipants(selectedCustomer)"
                      :key="name"
                      class="crm-phone-participant-chip"
                    >
                      {{ name }}
                    </span>
                    <span v-if="!customerParticipants(selectedCustomer).length" class="text-sm text-gray-400">-</span>
                  </div>
                </div>
              </div>
            </div>

            <div class="crm-phone-detail-card">
              <div class="mb-5 flex items-center gap-2">
                <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
                <h4 class="text-[13px] font-semibold text-gray-900">客户信息</h4>
              </div>
              <CrmCustomerRegistryFields mobile class="mb-4" data-customer-required="registryProfile" :model-value="editing ? form.registryProfile : selectedCustomer.registryProfile" :saved-profile="selectedCustomer.registryProfile" :show-errors="missingCustomerFields.has('registryProfile')" :editing="editing" :customer-id="isCreatingCustomer ? '' : selectedCustomer.id" :name="editing ? form.name : selectedCustomer.name" :saved-name="selectedCustomer.name" @update:name="form.name = $event" @update:model-value="form.registryProfile = $event">
                <template #name-hints>
                    <div v-if="editing && customerNameDuplicateSuggestions.length" class="crm-phone-duplicate-hints col-span-2">
                      <div class="crm-phone-duplicate-hints__head">
                        <span>{{ hasExactCustomerNameDuplicate ? '客户名称已存在' : '相近客户，避免重复添加' }}</span>
                      </div>
                      <div
                        v-for="item in customerNameDuplicateSuggestions"
                        :key="item.customer.id"
                        class="crm-phone-duplicate-hint"
                      >
                        <span>{{ customerDisplayName(item.customer) }}</span>
                        <small>{{ item.customer.owner || '-' }} · {{ customerDepartmentLabel(item.customer) || '-' }}</small>
                        <em v-if="item.exact">重复</em>
                      </div>
                    </div>
                </template>
              </CrmCustomerRegistryFields>
              <div class="crm-phone-info-grid">
                <div class="crm-phone-info-field crm-phone-info-choice crm-phone-info-half-field" data-customer-required="level" :class="{ 'is-required-missing': isRequiredMissing('level') }">
                  <template v-if="editing">
                    <p class="mb-0.5 text-xs text-gray-400">客户级别 <span class="text-red-500">*</span></p>
                    <div class="crm-phone-edit-choice-list">
                      <label v-for="opt in customerLevelChoices" :key="opt" class="crm-phone-edit-choice" :class="{ 'is-selected': form.level === opt }">
                        <input v-model="form.level" type="radio" :value="opt" class="sr-only" />{{ opt }}
                      </label>
                    </div>
                  </template>
                  <template v-else>
                    <div class="crm-phone-info-choice-view">
                      <span class="crm-phone-info-label">客户级别 <span class="text-red-500">*</span></span>
                      <span class="crm-phone-info-value">{{ normalizeLevel(selectedCustomer.level) || '-' }}</span>
                    </div>
                  </template>
                </div>
                <div class="crm-phone-info-field crm-phone-info-choice" data-customer-required="categoryLevel1Id" :class="{ 'is-required-missing': isRequiredMissing('categoryLevel1Id') }">
                  <template v-if="editing">
                    <p class="mb-0.5 text-xs text-gray-400">客户一级分类 <span class="text-red-500">*</span></p>
                    <div class="crm-phone-edit-choice-list">
                      <button
                        v-for="option in customerCategoryLevel1Options"
                        :key="option.value"
                        type="button"
                        class="crm-phone-edit-choice"
                        :class="{ 'is-selected': form.categoryLevel1Id === option.value }"
                        @click="selectCustomerCategoryLevel1(option.value)"
                      >
                        {{ option.label }}
                      </button>
                      <span v-if="customerCategoryLoading" class="text-sm text-gray-400">加载中...</span>
                      <span v-else-if="!customerCategoryLevel1Options.length" class="text-sm text-gray-400">暂无分类</span>
                    </div>
                  </template>
                  <template v-else>
                    <div class="crm-phone-info-choice-view">
                      <span class="crm-phone-info-label">客户一级分类 <span class="text-red-500">*</span></span>
                      <span class="crm-phone-info-value">{{ selectedCustomer.categoryLevel1 || '-' }}</span>
                    </div>
                  </template>
                </div>
                <div class="crm-phone-info-field crm-phone-info-choice" data-customer-required="categoryLevel2Id" :class="{ 'is-required-missing': isRequiredMissing('categoryLevel2Id') }">
                  <template v-if="editing">
                    <p class="mb-0.5 text-xs text-gray-400">客户二级分类 <span class="text-red-500">*</span></p>
                    <div class="crm-phone-edit-choice-list">
                      <button
                        v-for="option in customerCategoryLevel2Options"
                        :key="option.value"
                        type="button"
                        class="crm-phone-edit-choice"
                        :class="{ 'is-selected': form.categoryLevel2Id === option.value }"
                        @click="selectCustomerCategoryLevel2(option.value)"
                      >
                        {{ option.label }}
                      </button>
                      <span v-if="!form.categoryLevel1Id" class="text-sm text-gray-400">请先选择一级分类</span>
                      <span v-else-if="!customerCategoryLevel2Options.length" class="text-sm text-gray-400">暂无二级分类</span>
                    </div>
                  </template>
                  <template v-else>
                    <div class="crm-phone-info-choice-view">
                      <span class="crm-phone-info-label">客户二级分类 <span class="text-red-500">*</span></span>
                      <span class="crm-phone-info-value">{{ selectedCustomer.categoryLevel2 || '-' }}</span>
                    </div>
                  </template>
                </div>
                <div class="crm-phone-info-field">
                  <CrmCustomerAddressFields phone :form="form" :customer="selectedCustomer" :editing="editing" :errors="missingCustomerFields" />
                </div>
                <div class="crm-phone-info-field">
                  <template v-if="editing">
                    <p class="mb-0.5 text-xs text-gray-400">详细地址</p>
                    <input v-model="form.address" aria-label="详细地址" class="w-full rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
                  </template>
                  <template v-else>
                    <div class="crm-phone-info-view-row">
                      <span class="crm-phone-info-label">详细地址</span>
                      <span class="crm-phone-info-value">{{ selectedCustomer.address || '-' }}</span>
                    </div>
                  </template>
                </div>
                <div class="crm-phone-info-field">
                  <template v-if="editing">
                    <p class="mb-0.5 text-xs text-gray-400">备注</p>
                    <textarea v-model="form.remark" rows="2" class="w-full resize-none rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
                  </template>
                  <template v-else>
                    <div class="crm-phone-info-view-row crm-phone-info-view-row--multiline">
                      <span class="crm-phone-info-label">备注</span>
                      <span class="crm-phone-info-value crm-phone-info-value--multiline">{{ selectedCustomer.remark || '暂无备注' }}</span>
                    </div>
                  </template>
                </div>
              </div>
            </div>

            <div class="crm-phone-detail-card">
              <div class="mb-4 flex items-center gap-2">
                <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
                <h4 class="text-[13px] font-semibold text-gray-900">联系人</h4>
              </div>
              <div class="crm-phone-contact-list">
                <div v-for="ct in getContacts(selectedCustomer.id)" :key="ct.id" class="crm-phone-contact-card" :class="{ 'is-editing': editingContactId === ct.id }">
                  <div class="crm-phone-contact-fields">
                    <div class="crm-phone-contact-name-line">
                      <div class="crm-phone-contact-pair">
                        <span class="crm-phone-info-label">姓名</span>
                        <input v-if="editingContactId === ct.id" v-model="contactForm.name" class="crm-phone-contact-input" placeholder="请输入姓名" />
                        <span v-else class="crm-phone-contact-value crm-phone-contact-name-value" :title="ct.name || '-'">{{ ct.name || '-' }}</span>
                      </div>
                      <div class="crm-phone-contact-pair">
                        <span class="crm-phone-info-label">职位</span>
                        <input v-if="editingContactId === ct.id" v-model="contactForm.position" class="crm-phone-contact-input" placeholder="请输入职位" />
                        <span v-else class="crm-phone-contact-value" :title="ct.position || '-'">{{ ct.position || '-' }}</span>
                      </div>
                      <button v-if="!editingContactId && !newContact" type="button" class="crm-phone-contact-edit-button" @click="startContactEdit(ct)">编辑</button>
                    </div>
                    <div class="crm-phone-contact-row">
                      <span class="crm-phone-info-label">手机</span>
                      <input v-if="editingContactId === ct.id" v-model="contactForm.phone" class="crm-phone-contact-input" placeholder="请输入手机号" />
                      <span v-else class="crm-phone-contact-value" :title="ct.phone || '-'">{{ ct.phone || '-' }}</span>
                    </div>
                    <div class="crm-phone-contact-row">
                      <span class="crm-phone-info-label">微信</span>
                      <input v-if="editingContactId === ct.id" v-model="contactForm.wechat" class="crm-phone-contact-input" placeholder="请输入微信号" />
                      <span v-else class="crm-phone-contact-value" :title="ct.wechat || '-'">{{ ct.wechat || '-' }}</span>
                    </div>
                  </div>

                  <div v-if="editingContactId === ct.id" class="crm-phone-contact-actions">
                    <template v-if="confirmDeleteId === ct.id">
                      <span class="mr-auto text-xs font-semibold text-red-500">确认删除?</span>
                      <button type="button" class="crm-phone-contact-danger-button" @click="confirmDeleteContact">
                        <Check class="h-3.5 w-3.5" />删除
                      </button>
                      <button type="button" class="crm-phone-contact-secondary-button" @click="confirmDeleteId = null">
                        <X class="h-3.5 w-3.5" />取消
                      </button>
                    </template>
                    <template v-else>
                      <button type="button" class="crm-phone-contact-primary-button" @click="saveContactEdit">
                        <Check class="h-3.5 w-3.5" />保存
                      </button>
                      <button type="button" class="crm-phone-contact-secondary-button" @click="cancelContactEdit">
                        <X class="h-3.5 w-3.5" />取消
                      </button>
                      <button type="button" class="crm-phone-contact-plain-danger" @click="confirmDeleteId = ct.id">
                        <Trash2 class="h-3.5 w-3.5" />删除
                      </button>
                    </template>
                  </div>
                </div>

                <div v-if="newContact" class="crm-phone-contact-card is-editing">
                  <div class="crm-phone-contact-fields">
                    <div class="crm-phone-contact-name-line">
                      <div class="crm-phone-contact-pair">
                        <span class="crm-phone-info-label">姓名</span>
                        <input v-model="newContact.name" autofocus class="crm-phone-contact-input" />
                      </div>
                      <div class="crm-phone-contact-pair">
                        <span class="crm-phone-info-label">职位</span>
                        <input v-model="newContact.position" class="crm-phone-contact-input" />
                      </div>
                    </div>
                    <div class="crm-phone-contact-row">
                      <span class="crm-phone-info-label">手机</span>
                      <input v-model="newContact.phone" class="crm-phone-contact-input" />
                    </div>
                    <div class="crm-phone-contact-row">
                      <span class="crm-phone-info-label">微信</span>
                      <input v-model="newContact.wechat" class="crm-phone-contact-input" />
                    </div>
                  </div>
                  <div class="crm-phone-contact-actions">
                    <button type="button" class="crm-phone-contact-primary-button" @click="saveNewContact">
                      <Check class="h-3.5 w-3.5" />保存
                    </button>
                    <button type="button" class="crm-phone-contact-secondary-button" @click="newContact = null">
                      <X class="h-3.5 w-3.5" />取消
                    </button>
                  </div>
                </div>

                <button v-else-if="!editingContactId" type="button" class="crm-phone-contact-add" @click="newContact = { name: '', phone: '', wechat: '', position: '' }">
                  <UserPlus class="h-3.5 w-3.5" />
                  <span>添加新联系人</span>
                </button>
              </div>
            </div>

            <div class="crm-phone-detail-card">
              <div class="mb-5 flex items-center gap-2">
                <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
                <h4 class="text-[13px] font-semibold text-gray-900">工商信息</h4>
              </div>
              <div class="crm-phone-info-grid">
                <div class="crm-phone-info-field">
                  <template v-if="editing">
                    <p class="mb-0.5 text-xs text-gray-400">税号</p>
                    <input v-model="form.taxNumber" class="w-full rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="请输入税号" />
                  </template>
                  <div v-else class="crm-phone-info-view-row"><span class="crm-phone-info-label">税号</span><span class="crm-phone-info-value" :title="selectedCustomer.taxNumber || '-'">{{ selectedCustomer.taxNumber || '-' }}</span></div>
                </div>
                <div class="crm-phone-info-field">
                  <template v-if="editing">
                    <p class="mb-0.5 text-xs text-gray-400">开户行</p>
                    <input v-model="form.bankName" class="w-full rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="请输入开户行" />
                  </template>
                  <div v-else class="crm-phone-info-view-row"><span class="crm-phone-info-label">开户行</span><span class="crm-phone-info-value" :title="selectedCustomer.bankName || '-'">{{ selectedCustomer.bankName || '-' }}</span></div>
                </div>
                <div class="crm-phone-info-field">
                  <template v-if="editing">
                    <p class="mb-0.5 text-xs text-gray-400">账号</p>
                    <input v-model="form.bankAccount" class="w-full rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="请输入银行账号" />
                  </template>
                  <div v-else class="crm-phone-info-view-row"><span class="crm-phone-info-label">账号</span><span class="crm-phone-info-value" :title="selectedCustomer.bankAccount || '-'">{{ selectedCustomer.bankAccount || '-' }}</span></div>
                </div>
                <div class="crm-phone-info-field">
                  <template v-if="editing">
                    <p class="mb-0.5 text-xs text-gray-400">地址</p>
                    <input v-model="form.businessAddress" class="w-full rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="请输入工商登记地址" />
                  </template>
                  <div v-else class="crm-phone-info-view-row"><span class="crm-phone-info-label">地址</span><span class="crm-phone-info-value" :title="selectedCustomer.businessAddress || '-'">{{ selectedCustomer.businessAddress || '-' }}</span></div>
                </div>
                <div class="crm-phone-info-field">
                  <template v-if="editing">
                    <p class="mb-0.5 text-xs text-gray-400">电话</p>
                    <input v-model="form.businessPhone" class="w-full rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="请输入工商登记电话" />
                  </template>
                  <div v-else class="crm-phone-info-view-row"><span class="crm-phone-info-label">电话</span><span class="crm-phone-info-value" :title="selectedCustomer.businessPhone || '-'">{{ selectedCustomer.businessPhone || '-' }}</span></div>
                </div>
              </div>
            </div>
          </template>

          <template v-else-if="drawerTab === 'visits'">
            <div class="crm-phone-drawer-tab-page crm-phone-visit-embed">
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

          <template v-else-if="drawerTab === 'deals'">
            <div class="crm-phone-deals-tab">
              <div v-if="!wonOpportunities.length" class="crm-phone-empty-card">
                <DollarSign class="mx-auto mb-3 h-10 w-10 text-gray-200" />
                <p class="text-sm text-gray-400">暂无成交记录</p>
              </div>
              <template v-else>
                <div class="crm-phone-deals-summary">
                  <div class="flex h-11 w-11 shrink-0 items-center justify-center rounded-md bg-green-50">
                    <DollarSign class="h-6 w-6 text-green-600" />
                  </div>
                  <div class="min-w-0 flex-1">
                    <p class="text-xs text-gray-400">累计成交金额</p>
                    <p class="truncate text-xl font-semibold text-green-600">{{ moneyWan(totalWonAmount) }}</p>
                  </div>
                  <div class="shrink-0 text-left">
                    <p class="text-xs text-gray-400">成交笔数</p>
                    <p class="text-xl font-semibold text-gray-800">{{ wonOpportunities.length }}</p>
                  </div>
                </div>
                <div class="space-y-3">
                  <div v-for="o in wonOpportunities" :key="o.id" class="crm-phone-deal-card">
                    <div class="mb-2 flex items-start justify-between gap-3">
                      <div class="min-w-0 flex-1">
                        <p class="truncate text-sm font-semibold text-slate-900" :title="o.name">{{ o.name }}</p>
                        <p class="mt-1 text-xs text-slate-500">{{ o.expectedCloseDate?.slice(0, 10) || '-' }}</p>
                      </div>
                      <span class="crm-phone-badge bg-emerald-50 text-emerald-700">已成交</span>
                    </div>
                    <div class="crm-phone-card-rows">
                      <div class="crm-phone-card-row">
                        <span>成交金额</span>
                        <strong class="text-green-600">{{ moneyWan(o.ourAmount ?? o.amount) }}</strong>
                      </div>
                      <div class="crm-phone-card-row">
                        <span>成交日期</span>
                        <strong>{{ o.expectedCloseDate?.slice(0, 10) || '-' }}</strong>
                      </div>
                    </div>
                  </div>
                </div>
              </template>
            </div>
          </template>
        </div>

        <div v-if="customerSaveError" class="shrink-0 border-t border-red-100 bg-red-50 px-5 py-2 text-center text-xs font-medium text-red-600">
          {{ customerSaveError }}
        </div>
        <div v-if="isCreatingCustomer || drawerTab === 'basic' || recycleMode" class="flex shrink-0 justify-center border-t border-slate-100 bg-white px-4 py-3">
          <div v-if="!editing && recycleMode" class="flex w-full gap-2">
            <button
              class="crm-phone-bottom-primary-button flex-1"
              :disabled="restoringCustomerId === selectedCustomer.id"
              @click="restoreDeletedCustomer(selectedCustomer)"
            >
              <RotateCcw class="h-3.5 w-3.5" />{{ restoringCustomerId === selectedCustomer.id ? '恢复中...' : '恢复客户' }}
            </button>
            <button v-if="selectedCustomer?.id" class="crm-phone-bottom-secondary-button flex-1" @click="customerHistoryOpen = true">
              <History class="h-3.5 w-3.5" />历史
            </button>
          </div>
          <div v-else-if="!editing" class="flex w-full gap-2">
            <button class="crm-phone-bottom-danger-button flex-1" :disabled="deletingCustomer" @click="requestDeleteCustomer">
              <Trash2 class="h-3.5 w-3.5" />删除
            </button>
            <button v-if="!isCreatingCustomer && selectedCustomer?.id" class="crm-phone-bottom-secondary-button flex-1" @click="customerHistoryOpen = true">
              <History class="h-3.5 w-3.5" />历史
            </button>
            <button class="crm-phone-bottom-primary-button flex-1" @click="startEdit">
              <Pencil class="h-3.5 w-3.5" />编辑
            </button>
          </div>
          <div v-else class="flex w-full gap-2">
            <button class="crm-phone-bottom-primary-button flex-1" @click="saveEdit">
              <Save class="h-4 w-4" />{{ isCreatingCustomer ? '新增客户' : '保存' }}
            </button>
            <button class="crm-phone-bottom-secondary-button flex-1" @click="cancelEdit">
              <XCircle class="h-4 w-4" />取消
            </button>
          </div>
        </div>
      </div>

      <div v-if="customerDeleteConfirmOpen" class="crm-phone-confirm-mask" v-backdrop-dismiss="() => { customerDeleteConfirmOpen = false }">
        <div class="crm-phone-confirm-card" @click.stop>
          <div class="crm-phone-confirm-title">确认删除客户？</div>
          <p class="crm-phone-confirm-text">客户将移入回收站，不再在客户管理页面显示。</p>
          <div class="crm-phone-confirm-actions">
            <button class="crm-phone-confirm-button crm-phone-confirm-button-secondary" :disabled="deletingCustomer" @click="customerDeleteConfirmOpen = false">取消</button>
            <button class="crm-phone-confirm-button crm-phone-confirm-button-danger" :disabled="deletingCustomer" @click="confirmDeleteCustomer">
              {{ deletingCustomer ? '删除中...' : '确认删除' }}
            </button>
          </div>
        </div>
      </div>

      <div v-if="closeConfirmOpen" class="crm-phone-confirm-mask" v-backdrop-dismiss="cancelCloseDetail">
        <div class="crm-phone-confirm-card" @click.stop>
          <div class="crm-phone-confirm-title">是否放弃修改</div>
          <p class="crm-phone-confirm-text">当前客户信息存在未保存的修改，关闭后这些内容不会保留。</p>
          <div class="crm-phone-confirm-actions">
            <button class="crm-phone-confirm-button crm-phone-confirm-button-primary" @click="cancelCloseDetail">继续编辑</button>
            <button class="crm-phone-confirm-button crm-phone-confirm-button-danger" @click="confirmCloseDetail">确认放弃</button>
          </div>
        </div>
      </div>

      <div v-if="customerRequiredToastOpen" class="crm-phone-required-toast">
        还有必填项未填
      </div>
    </div>
  </Teleport>

  <CrmVisitDetailDrawer
    :visit="visitDetail"
    :customers="customerRecords"
    :salespeople="salespeople"
    :deleted-ids="deletedVisitIds"
    :allow-customer-open="false"
    :stack-level="drawerOnly ? 'nested' : 'normal'"
    @close="visitDetail = null"
    @update="handleVisitDetailUpdate"
    @delete="deleteVisit"
    @restore="restoreVisit"
  />

  <CrmHistoryDrawer
    :open="customerHistoryOpen"
    module="customer"
    :target-id="selectedCustomer?.id || ''"
    :title="selectedCustomer?.name || '客户记录'"
    @close="customerHistoryOpen = false"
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

<style scoped>
.crm-phone-list-shell {
  display: flex;
  height: 100%;
  min-height: 0;
  flex-direction: column;
  position: relative;
  max-width: 100%;
  padding: 0;
  background: #f1f5f9;
  overflow: hidden;
  touch-action: pan-y;
  scrollbar-width: none;
}

.crm-phone-list-shell::-webkit-scrollbar,
.crm-phone-customer-scroll::-webkit-scrollbar {
  display: none;
}

.crm-phone-customer-scroll {
  min-height: 0;
  flex: 1 1 auto;
  overflow-x: hidden;
  overflow-y: auto;
  padding-bottom: 0.5rem;
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
}

.crm-phone-map-topbar {
  position: relative;
  z-index: 40;
  flex-shrink: 0;
  border-bottom-color: rgba(148, 163, 184, 0.2);
}

.crm-phone-map-topline {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 0.55rem;
  align-items: center;
}

.crm-phone-map-summary,
.crm-phone-map-drill-summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.35rem;
  min-width: 0;
}

.crm-phone-map-summary > div,
.crm-phone-map-drill-summary > div {
  display: grid;
  min-width: 0;
  justify-items: end;
  gap: 0.05rem;
}

.crm-phone-map-summary span,
.crm-phone-map-drill-summary span {
  color: #64748b;
  font-size: 0.62rem;
  line-height: 0.85rem;
  font-weight: 600;
  white-space: nowrap;
}

.crm-phone-map-summary strong,
.crm-phone-map-drill-summary strong {
  max-width: 100%;
  overflow: hidden;
  color: #0f172a;
  font-size: 0.72rem;
  line-height: 1rem;
  font-weight: 800;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-map-metric-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.35rem;
  margin-top: 0.42rem;
}

.crm-phone-map-metric {
  display: inline-flex;
  min-height: 1.82rem;
  align-items: center;
  justify-content: center;
  border-radius: 5px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #ffffff;
  padding: 0.28rem 0.42rem;
  color: #475569;
  font-size: 0.7rem;
  line-height: 0.95rem;
  font-weight: 700;
}

.crm-phone-map-metric.is-active {
  border-color: rgba(37, 99, 235, 0.35);
  background: #eff6ff;
  color: #1d4ed8;
  box-shadow: 0 8px 18px rgba(37, 99, 235, 0.1);
}

.crm-phone-map-viewport {
  position: relative;
  overflow: hidden;
  background: #edf3f1;
  touch-action: none;
  -webkit-user-select: none;
  user-select: none;
}

.crm-phone-map-fallback {
  position: absolute;
  left: 0.65rem;
  right: 0.65rem;
  bottom: 0.75rem;
  z-index: 20;
  border-radius: 8px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: rgba(255, 255, 255, 0.96);
  padding: 0.75rem;
  box-shadow: 0 16px 32px rgba(15, 23, 42, 0.12);
}

.crm-phone-map-drilldown {
  overflow: hidden;
}

.crm-phone-map-drill-head {
  position: relative;
  z-index: 20;
  flex-shrink: 0;
  border-bottom: 1px solid rgba(148, 163, 184, 0.22);
  background: #ffffff;
  padding: 0.42rem 0.65rem;
}

.crm-phone-map-drill-topline {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 0.5rem;
  align-items: center;
}

.crm-phone-map-drill-actions {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 0.32rem;
}

.crm-phone-map-drill-actions .crm-phone-map-back,
.crm-phone-map-drill-actions .crm-phone-filter-toggle,
.crm-phone-map-drill-actions .crm-phone-chip {
  flex: 0 0 auto;
  min-height: 2rem;
  padding: 0.38rem 0.56rem;
}

.crm-phone-map-back {
  display: inline-flex;
  min-height: 2rem;
  align-items: center;
  justify-content: center;
  gap: 0.2rem;
  border-radius: 5px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #ffffff;
  padding: 0.36rem 0.62rem;
  color: #334155;
  font-size: 0.74rem;
  line-height: 1rem;
  font-weight: 700;
}

.crm-phone-map-drill-summary {
  align-self: center;
  border-radius: 0;
  background: transparent;
  padding: 0;
}

.crm-phone-map-drill-filter-float {
  top: calc(100% - 0.02rem);
  z-index: 35;
}

.crm-phone-map-city-scroll {
  display: flex;
  gap: 0.45rem;
  margin: 0.42rem -0.65rem 0;
  overflow-x: auto;
  padding: 0 0.65rem;
  scrollbar-width: none;
}

.crm-phone-map-city-scroll::-webkit-scrollbar,
.crm-phone-map-card-scroll::-webkit-scrollbar {
  display: none;
}

.crm-phone-map-city-chip {
  display: inline-flex;
  min-height: 1.82rem;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  gap: 0.35rem;
  border-radius: 999px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #ffffff;
  padding: 0.32rem 0.72rem;
  color: #475569;
  font-size: 0.72rem;
  line-height: 1rem;
  font-weight: 700;
  box-shadow: 0 8px 18px rgba(148, 163, 184, 0.08);
}

.crm-phone-map-city-chip strong {
  display: inline-flex;
  min-width: 1.15rem;
  height: 1rem;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  background: #f1f5f9;
  padding: 0 0.28rem;
  color: #64748b;
  font-size: 0.64rem;
  line-height: 1rem;
}

.crm-phone-map-city-chip.is-active {
  border-color: rgba(37, 99, 235, 0.38);
  background: linear-gradient(135deg, #0284c7 0%, #2563eb 100%);
  color: #ffffff;
  box-shadow: 0 10px 22px rgba(37, 99, 235, 0.16);
}

.crm-phone-map-city-chip.is-active strong {
  background: rgba(255, 255, 255, 0.22);
  color: #ffffff;
}

.crm-phone-map-card-scroll {
  background: #f1f5f9;
  padding-bottom: 0.6rem;
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
}

.crm-phone-panel {
  position: relative;
  box-sizing: border-box;
  width: calc(100% - 1rem);
  margin-inline: 0.5rem;
  border-radius: 10px;
  border: 1px solid rgba(226, 232, 240, 0.9);
  background: rgba(255, 255, 255, 0.94);
  box-shadow: 0 14px 32px rgba(148, 163, 184, 0.14);
}

.crm-phone-filter-panel {
  overflow: visible;
  z-index: 30;
}

.crm-phone-filter-sticky {
  position: sticky;
  top: 0;
  z-index: 20;
  margin-bottom: 0;
  border-radius: 0;
  border-bottom: 1px solid rgba(148, 163, 184, 0.22);
  background: #ffffff;
  padding: 0.42rem 0.65rem;
  box-shadow: inset 0 -1px 0 rgba(255, 255, 255, 0.72);
  backdrop-filter: none;
}

.crm-phone-filter-float {
  position: absolute;
  left: 0;
  right: 0;
  top: 100%;
  z-index: 30;
  border-radius: 0;
  border: 0;
  border-top: 1px solid #eef2f7;
  border-bottom: 1px solid #e2e8f0;
  background: #ffffff;
  padding: 0.55rem 0.65rem;
  box-shadow: 0 12px 22px rgba(15, 23, 42, 0.12);
}

.crm-phone-filter-actions {
  max-width: 76%;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.crm-phone-filter-toggle {
  position: relative;
  display: inline-flex;
  min-height: 2rem;
  align-items: center;
  justify-content: center;
  gap: 0.32rem;
  border-radius: 5px;
  border: 1px solid rgba(203, 213, 225, 0.95);
  background: #ffffff;
  padding: 0.38rem 0.68rem;
  color: rgb(51 65 85);
  font-size: 0.72rem;
  line-height: 1rem;
  font-weight: 700;
  box-shadow: 0 8px 18px rgba(148, 163, 184, 0.1);
}

.crm-phone-filter-toggle.is-active {
  border-color: rgba(37, 99, 235, 0.25);
  background: #eff6ff;
  color: #1d4ed8;
}

.crm-phone-filter-badge {
  display: inline-flex;
  min-width: 1rem;
  height: 1rem;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  background: #2563eb;
  padding: 0 0.28rem;
  color: #ffffff;
  font-size: 0.64rem;
  line-height: 1rem;
  font-weight: 700;
}

.crm-phone-list-card {
  position: relative;
  display: block;
  overflow: visible;
  box-sizing: border-box;
  width: calc(100% - 1rem) !important;
  border-radius: 8px;
  border: 0;
  margin: 0.65rem 0.5rem 0;
  background: #ffffff;
  box-shadow:
    0 8px 18px rgba(148, 163, 184, 0.18),
    0 1px 0 rgba(255, 255, 255, 0.86) inset;
}

.crm-phone-list-card::before {
  display: none;
}

.crm-phone-list-card.is-recycle {
  background: linear-gradient(180deg, #ffffff 0%, #fff7f7 100%);
  box-shadow: 0 4px 10px rgba(185, 28, 28, 0.07);
}

.crm-phone-list-card.is-recycle::before {
  border-color: rgba(252, 165, 165, 0.5);
}

.crm-phone-customer-card-head,
.crm-phone-customer-card-meta {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 0.5rem;
  align-items: start;
}

.crm-phone-customer-card-head {
  margin-bottom: 0.5rem;
  position: relative;
  z-index: 1;
}

.crm-phone-customer-card-name {
  min-width: 0;
  overflow: hidden;
  color: #0f172a;
  font-size: 0.98rem;
  line-height: 1.24rem;
  font-weight: 800;
  letter-spacing: 0.015em;
  text-shadow: 0 1px 0 rgba(255, 255, 255, 0.45);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-customer-card-location,
.crm-phone-customer-card-owner {
  max-width: 8.5rem;
  overflow: hidden;
  color: #334155;
  font-size: 0.72rem;
  line-height: 1rem;
  font-weight: 500;
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-customer-card-meta {
  margin-bottom: 0.65rem;
  border-bottom: 1px solid rgba(226, 232, 240, 0.82);
  padding-bottom: 0.55rem;
  position: relative;
  z-index: 1;
}

.crm-phone-customer-card-tags {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  gap: 0.5rem;
  color: #334155;
  font-size: 0.72rem;
  line-height: 1rem;
}

.crm-phone-customer-card-tags span {
  display: inline-flex;
  align-items: center;
  border-radius: 3px;
  border: 1px solid rgba(15, 23, 42, 0.72);
  background: #ffffff;
  padding: 0.08rem 0.32rem;
  font-weight: 500;
  box-shadow:
    0 3px 7px rgba(148, 163, 184, 0.14);
}

.crm-phone-customer-card-level-chip {
  padding-left: 0.32rem !important;
}

.crm-phone-customer-card-level-chip.is-a {
  background: #f3e8ff;
}

.crm-phone-customer-card-level-chip.is-b {
  background: #dbeafe;
}

.crm-phone-customer-card-level-chip.is-c {
  background: #e5e7eb;
}

.crm-phone-customer-card-level-chip.is-unrated {
  background: rgba(255, 255, 255, 0.9);
}

.crm-phone-customer-card-recycle {
  background: #fee2e2 !important;
  color: #b91c1c;
  font-weight: 600 !important;
}

.crm-phone-customer-card-rows {
  display: grid;
  gap: 0.32rem;
  position: relative;
  z-index: 1;
}

.crm-phone-customer-card-row {
  display: grid;
  grid-template-columns: minmax(6rem, 39%) minmax(0, 1fr);
  gap: 0.42rem;
  align-items: center;
  color: #1f2937;
  font-size: 0.72rem;
  line-height: 1rem;
}

.crm-phone-customer-card-row > span {
  min-width: 0;
  overflow: hidden;
  color: #475569;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-customer-card-row > strong {
  display: block;
  min-height: 1.4rem;
  min-width: 0;
  overflow: hidden;
  border: 0;
  border-radius: 4px;
  background: #f8fafc;
  padding: 0.12rem 0.5rem;
  color: #111827;
  font-size: 0.72rem;
  line-height: 0.98rem;
  font-weight: 600;
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
  box-shadow:
    inset 2px 2px 5px rgba(148, 163, 184, 0.16),
    inset -2px -2px 5px rgba(255, 255, 255, 0.86);
}

.crm-phone-customer-card-row--plain > strong {
  min-height: auto;
  border: 0;
  border-radius: 0;
  background: transparent;
  padding: 0;
  color: #334155;
  font-size: 0.78rem;
  line-height: 1.15rem;
  font-weight: 600;
  box-shadow: none;
}

.crm-phone-card-rows {
  border-top: 1px solid rgba(241, 245, 249, 0.95);
}

.crm-phone-card-row {
  display: grid;
  grid-template-columns: 5.2rem minmax(0, 1fr);
  gap: 0.75rem;
  align-items: start;
  border-bottom: 1px solid rgba(241, 245, 249, 0.95);
  padding: 0.55rem 0;
  font-size: 0.8rem;
  line-height: 1.2rem;
}

.crm-phone-card-row:last-child {
  border-bottom: 0;
}

.crm-phone-card-row span {
  color: rgb(100 116 139);
}

.crm-phone-card-row strong {
  min-width: 0;
  overflow-wrap: anywhere;
  text-align: left;
  font-weight: 600;
  color: rgb(30 41 59);
}

.crm-phone-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  padding: 0.18rem 0.55rem;
  font-size: 0.68rem;
  line-height: 1rem;
  font-weight: 600;
  white-space: nowrap;
}

.crm-phone-recycle-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  border: 1px solid rgba(252, 165, 165, 0.85);
  background: rgb(254 242 242);
  padding: 0.18rem 0.55rem;
  font-size: 0.68rem;
  line-height: 1rem;
  font-weight: 700;
  color: rgb(185 28 28);
  white-space: nowrap;
}

.crm-phone-filter-trigger {
  display: flex;
  min-height: 2.18rem;
  width: 100%;
  align-items: center;
  justify-content: space-between;
  gap: 0.45rem;
  border-radius: 5px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.98), rgba(248, 250, 252, 0.96));
  padding: 0.46rem 0.62rem;
  font-size: 0.74rem;
  line-height: 1rem;
  color: rgb(71 85 105);
  box-shadow: 0 8px 18px rgba(148, 163, 184, 0.09);
}

.crm-phone-filter-trigger.is-active,
.crm-phone-filter-trigger.is-open {
  border-color: rgba(56, 189, 248, 0.5);
  background: rgba(240, 249, 255, 0.98);
  color: rgb(3 105 161);
}

.crm-phone-filter-trigger:disabled {
  opacity: 0.55;
}

.crm-phone-filter-menu {
  left: 0;
  z-index: 90;
  width: min(18rem, calc(100vw - 2.25rem));
  min-width: 0;
  max-width: calc(100vw - 2.25rem);
  max-height: 16rem;
  overflow-y: auto;
}

.crm-phone-filter-menu--left {
  left: 0;
  right: auto;
}

.crm-phone-filter-menu--right {
  left: auto;
  right: 0;
}

.crm-phone-chip {
  display: inline-flex;
  min-height: 2rem;
  align-items: center;
  justify-content: center;
  border-radius: 5px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  padding: 0.38rem 0.68rem;
  font-size: 0.72rem;
  line-height: 1rem;
  font-weight: 600;
}

.crm-phone-chip-warning {
  border-color: rgba(251, 191, 36, 0.45);
  background: rgb(255 251 235);
  color: rgb(180 83 9);
}

.crm-phone-primary-action {
  display: inline-flex;
  min-height: 2rem;
  align-items: center;
  justify-content: center;
  gap: 0.32rem;
  border-radius: 5px;
  background: linear-gradient(135deg, #0284c7 0%, #2563eb 100%);
  padding: 0.38rem 0.68rem;
  font-size: 0.72rem;
  line-height: 1rem;
  font-weight: 700;
  color: #ffffff;
  box-shadow: 0 10px 22px rgba(37, 99, 235, 0.2);
}

.crm-phone-secondary-action {
  display: inline-flex;
  min-height: 2rem;
  align-items: center;
  justify-content: center;
  gap: 0.32rem;
  border-radius: 5px;
  border: 1px solid rgba(186, 230, 253, 0.95);
  background: #f0f9ff;
  padding: 0.38rem 0.68rem;
  font-size: 0.72rem;
  line-height: 1rem;
  font-weight: 700;
  color: #0369a1;
  box-shadow: 0 8px 18px rgba(125, 211, 252, 0.14);
}

.crm-phone-secondary-action:disabled {
  opacity: 0.55;
}

.crm-phone-recycle-action {
  display: inline-flex;
  min-height: 2rem;
  align-items: center;
  justify-content: center;
  gap: 0.32rem;
  border-radius: 5px;
  border: 1px solid rgba(203, 213, 225, 0.95);
  background: #ffffff;
  padding: 0.38rem 0.68rem;
  font-size: 0.72rem;
  line-height: 1rem;
  font-weight: 700;
  color: rgb(51 65 85);
  box-shadow: 0 8px 18px rgba(148, 163, 184, 0.1);
}

.crm-phone-recycle-action.is-active {
  border-color: rgba(248, 113, 113, 0.72);
  background: rgb(254 242 242);
  color: rgb(185 28 28);
  box-shadow: 0 0 0 3px rgba(248, 113, 113, 0.16), 0 10px 22px rgba(248, 113, 113, 0.18);
}

.crm-phone-recycle-action:disabled {
  opacity: 0.65;
}

.crm-phone-recycle-note {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  border-radius: 8px;
  border: 1px solid rgba(252, 165, 165, 0.45);
  background: rgb(254 242 242);
  padding: 0.55rem 0.7rem;
  font-size: 0.75rem;
  line-height: 1.1rem;
  font-weight: 600;
  color: rgb(153 27 27);
}

.crm-phone-pagination {
  position: relative;
  bottom: auto;
  z-index: 20;
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  width: 100%;
  margin-top: 0 !important;
  border-radius: 0;
  border: 0;
  border-top: 1px solid rgba(148, 163, 184, 0.24);
  background: #ffffff;
  padding: 0.7rem 0.75rem calc(0.7rem + env(safe-area-inset-bottom));
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.72);
}

.crm-phone-page-button {
  border-radius: 999px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #ffffff;
  padding: 0.38rem 0.75rem;
  font-size: 0.75rem;
  line-height: 1rem;
  color: rgb(51 65 85);
}

.crm-phone-page-button:disabled {
  color: rgb(148 163 184);
  opacity: 0.65;
}

.crm-phone-bottom-mask {
  background: rgba(15, 23, 42, 0.38);
}

.crm-phone-bottom-drawer-panel {
  width: 100%;
  max-width: 560px;
  height: 90vh;
  max-height: calc(100vh - 10px);
  margin-inline: auto;
  overflow: hidden;
  border-radius: 14px 14px 0 0;
  border: 1px solid #e6edf5;
  border-bottom: 0;
  box-shadow: 0 -14px 34px rgba(15, 23, 42, 0.18);
  animation: crmPhoneBottomSheetIn 0.2s ease-out;
}

@supports (height: 100dvh) {
  .crm-phone-bottom-drawer-panel {
    height: min(90dvh, calc(100dvh - 10px));
    max-height: calc(100dvh - 10px);
  }
}

.crm-phone-bottom-grip {
  width: 2.2rem;
  height: 0.22rem;
  border-radius: 999px;
  background: rgb(203 213 225);
}

.crm-phone-drawer-header {
  position: relative;
  z-index: 10;
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  gap: 0.85rem;
  border-bottom: 1px solid #e6edf5;
  background: #ffffff;
  padding: 0.72rem 0.9rem 0.7rem;
}

.crm-phone-drawer-kicker {
  color: #64748b;
  font-size: 0.68rem;
  line-height: 0.95rem;
  font-weight: 700;
}

.crm-phone-drawer-title {
  margin-top: 0.12rem;
  min-width: 0;
  overflow: hidden;
  color: #0f172a;
  font-size: 0.95rem;
  line-height: 1.22rem;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-drawer-tags {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  gap: 0.35rem;
  margin-top: 0.35rem;
}

.crm-phone-drawer-tags span {
  display: inline-flex;
  align-items: center;
  border-radius: 4px;
  border-width: 1px;
  padding: 0.08rem 0.42rem;
  font-size: 0.68rem;
  line-height: 0.95rem;
  font-weight: 700;
}

.crm-phone-drawer-close {
  display: inline-flex;
  height: 2rem;
  width: 2rem;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 7px;
  background: #f1f5f9;
}

.crm-phone-bottom-drawer-body {
  min-height: 0;
  background: #f1f5f9 !important;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior: contain;
  scrollbar-width: none;
}

.crm-phone-customer-detail-panel,
.crm-phone-customer-detail-panel * {
  box-sizing: border-box;
}

.crm-phone-customer-detail-panel {
  max-width: 100vw;
}

.crm-phone-customer-detail-panel .crm-phone-bottom-drawer-body {
  overflow-x: hidden;
  padding-left: 0.78rem !important;
  padding-right: 0.78rem !important;
}

.crm-phone-bottom-drawer-body::-webkit-scrollbar,
.crm-phone-bottom-tabs::-webkit-scrollbar {
  display: none;
}

.crm-phone-bottom-tabs {
  scrollbar-width: none;
  width: 100%;
  border-radius: 0;
  border: 0;
  background: #ffffff;
  padding: 0.22rem 0;
}

.crm-phone-bottom-tab-button {
  display: inline-flex;
  min-height: 1.58rem;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 5px;
  border: 1px solid transparent;
  background: rgba(248, 250, 252, 0.96);
  padding: 0 0.72rem;
  color: rgb(71 85 105);
  font-size: 0.76rem;
  line-height: 1rem;
  font-weight: 600;
  white-space: nowrap;
}

.crm-phone-bottom-tab-button.is-active {
  border-color: transparent;
  background: linear-gradient(135deg, #0284c7 0%, #2563eb 100%);
  color: #ffffff;
  box-shadow: 0 6px 14px rgba(37, 99, 235, 0.18);
}

.crm-phone-bottom-primary-button,
.crm-phone-bottom-secondary-button,
.crm-phone-bottom-danger-button {
  display: inline-flex;
  min-height: 2.5rem;
  align-items: center;
  justify-content: center;
  gap: 0.35rem;
  border-radius: 9px;
  padding: 0.55rem 0.9rem;
  font-size: 0.85rem;
  line-height: 1rem;
  font-weight: 700;
}

.crm-phone-bottom-primary-button {
  background: #2563eb;
  color: #ffffff;
  box-shadow: 0 10px 22px rgba(37, 99, 235, 0.22);
}

.crm-phone-bottom-secondary-button {
  border: 1px solid rgba(203, 213, 225, 0.95);
  background: #ffffff;
  color: rgb(51 65 85);
}

.crm-phone-bottom-danger-button {
  border: 1px solid rgba(252, 165, 165, 0.85);
  background: rgb(254 242 242);
  color: rgb(185 28 28);
}

.crm-phone-bottom-primary-button:disabled,
.crm-phone-bottom-secondary-button:disabled,
.crm-phone-bottom-danger-button:disabled {
  opacity: 0.65;
}

.crm-phone-confirm-mask {
  position: absolute;
  inset: 0;
  z-index: 120;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(15, 23, 42, 0.28);
  padding: 1rem;
}

.crm-phone-confirm-card {
  width: min(20.5rem, calc(100vw - 2.5rem));
  border-radius: 10px;
  border: 1px solid #e6edf5;
  background: #ffffff;
  padding: 1rem;
  box-shadow: 0 20px 48px rgba(15, 23, 42, 0.18);
}

.crm-phone-sheet-mask {
  align-items: flex-end;
  padding: 0;
}

.crm-phone-batch-sheet {
  width: 100%;
  max-height: min(82vh, 42rem);
  overflow: hidden;
  border-radius: 16px 16px 0 0;
  background: #ffffff;
  box-shadow: 0 -18px 42px rgba(15, 23, 42, 0.22);
}

.crm-phone-batch-sheet-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.75rem;
  border-bottom: 1px solid #eef2f7;
  padding: 0 1rem 0.85rem;
}

.crm-phone-batch-title {
  color: #0f172a;
  font-size: 0.96rem;
  line-height: 1.3rem;
  font-weight: 700;
}

.crm-phone-batch-subtitle {
  margin-top: 0.2rem;
  color: #64748b;
  font-size: 0.74rem;
  line-height: 1rem;
}

.crm-phone-batch-sheet-body {
  display: grid;
  gap: 0.9rem;
  max-height: min(52vh, 28rem);
  overflow-y: auto;
  padding: 0.9rem 1rem 1rem;
}

.crm-phone-batch-field {
  display: grid;
  gap: 0.38rem;
}

.crm-phone-batch-label {
  color: #64748b;
  font-size: 0.74rem;
  line-height: 1rem;
  font-weight: 600;
}

.crm-phone-batch-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  padding: 0.72rem 0.82rem;
  color: #475569;
  font-size: 0.76rem;
  line-height: 1rem;
}

.crm-phone-batch-summary strong {
  color: #2563eb;
  font-size: 0.94rem;
  line-height: 1.2rem;
  font-weight: 700;
}

.crm-phone-batch-sheet-actions {
  display: flex;
  gap: 0.7rem;
  border-top: 1px solid #eef2f7;
  padding: 0.85rem 1rem calc(0.95rem + env(safe-area-inset-bottom));
}

.crm-phone-confirm-title {
  color: #0f172a;
  font-size: 0.95rem;
  line-height: 1.25rem;
  font-weight: 700;
}

.crm-phone-confirm-text {
  margin-top: 0.45rem;
  color: #64748b;
  font-size: 0.78rem;
  line-height: 1.22rem;
}

.crm-phone-confirm-text-danger {
  color: #dc2626;
}

.crm-phone-confirm-actions {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.55rem;
  margin-top: 1rem;
}

.crm-phone-confirm-button {
  display: inline-flex;
  min-height: 2.35rem;
  align-items: center;
  justify-content: center;
  border-radius: 7px;
  padding: 0.5rem 0.75rem;
  font-size: 0.82rem;
  line-height: 1rem;
  font-weight: 700;
}

.crm-phone-confirm-button-primary {
  background: #2563eb;
  color: #ffffff;
  box-shadow: 0 8px 18px rgba(37, 99, 235, 0.2);
}

.crm-phone-confirm-button-secondary {
  border: 1px solid #d7e0ea;
  background: #ffffff;
  color: #475569;
}

.crm-phone-confirm-button-danger {
  background: #dc2626;
  color: #ffffff;
  box-shadow: 0 8px 18px rgba(220, 38, 38, 0.18);
}

.crm-phone-confirm-button:disabled {
  opacity: 0.65;
}

.crm-phone-required-toast {
  position: fixed;
  left: 50%;
  top: 50%;
  z-index: 180;
  transform: translate(-50%, -50%);
  border-radius: 10px;
  background: rgba(15, 23, 42, 0.88);
  padding: 0.8rem 1.1rem;
  color: #ffffff;
  font-size: 0.95rem;
  line-height: 1.2rem;
  font-weight: 700;
  box-shadow: 0 18px 42px rgba(15, 23, 42, 0.25);
  pointer-events: none;
}

.crm-phone-detail-card,
.crm-phone-deals-summary,
.crm-phone-deal-card,
.crm-phone-empty-card {
  border-radius: 9px;
  border: 1px solid rgba(226, 232, 240, 0.92);
  background: #ffffff;
  box-shadow:
    0 8px 18px rgba(148, 163, 184, 0.14),
    inset 0 1px 0 rgba(255, 255, 255, 0.86);
}

.crm-phone-detail-card {
  padding: 0.66rem;
}

.crm-phone-detail-card .border,
.crm-phone-detail-card .border-b,
.crm-phone-detail-card .border-t,
.crm-phone-detail-card .border-l,
.crm-phone-detail-card .border-r {
  border-color: #edf2f7 !important;
}

.crm-phone-detail-card:first-child .grid > div {
  min-width: 0;
  border-radius: 7px !important;
  border-color: rgba(226, 232, 240, 0.9) !important;
  background: #ffffff !important;
}

.crm-phone-detail-card:first-child .grid > div:not(.col-span-2) {
  align-items: flex-start !important;
  flex-direction: column !important;
  gap: 0.45rem !important;
}

.crm-phone-info-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 0.46rem;
}

.crm-phone-info-field {
  grid-column: 1 / -1;
  min-width: 0;
  border-radius: 7px;
  border: 1px solid rgba(226, 232, 240, 0.88);
  background: #ffffff;
  padding: 0.46rem 0.56rem;
  box-shadow: 0 3px 8px rgba(148, 163, 184, 0.08);
}

.crm-phone-info-choice {
  padding: 0.46rem 0.56rem;
}

.crm-phone-edit-choice-list {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
  margin-top: 0.28rem;
}

.crm-phone-edit-choice {
  display: inline-flex;
  min-height: 1.75rem;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  border: 1px solid #dbe4ee;
  background: #f8fafc;
  padding: 0.3rem 0.56rem;
  color: #475569;
  font-size: 0.78rem;
  line-height: 1rem;
  font-weight: 700;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.78);
}

.crm-phone-edit-choice.is-selected {
  border-color: #2563eb;
  background: #2563eb;
  color: #ffffff;
  box-shadow: 0 8px 18px rgba(37, 99, 235, 0.22);
}

.crm-phone-duplicate-hints {
  margin-top: 0.42rem;
  border-radius: 7px;
  border: 1px solid rgba(251, 191, 36, 0.58);
  background: rgba(255, 251, 235, 0.96);
  padding: 0.42rem;
}

.crm-phone-duplicate-hints__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  margin-bottom: 0.28rem;
  color: #b45309;
  font-size: 0.68rem;
  line-height: 0.9rem;
  font-weight: 700;
}

.crm-phone-duplicate-hint {
  display: grid;
  width: 100%;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 0.12rem 0.5rem;
  align-items: center;
  border-radius: 5px;
  padding: 0.34rem 0.42rem;
  text-align: left;
}

.crm-phone-duplicate-hint:active {
  background: rgba(255, 255, 255, 0.8);
}

.crm-phone-duplicate-hint span {
  min-width: 0;
  overflow: hidden;
  color: #0f172a;
  font-size: 0.76rem;
  line-height: 1rem;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-duplicate-hint small {
  grid-column: 1 / 2;
  min-width: 0;
  overflow: hidden;
  color: #64748b;
  font-size: 0.66rem;
  line-height: 0.9rem;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-duplicate-hint em {
  grid-row: 1 / span 2;
  grid-column: 2 / 3;
  border-radius: 4px;
  background: #fee2e2;
  padding: 0.08rem 0.28rem;
  color: #dc2626;
  font-size: 0.62rem;
  line-height: 0.86rem;
  font-style: normal;
  font-weight: 700;
}

.crm-phone-info-field.is-required-missing,
.crm-phone-assignment-row.is-required-missing,
.crm-phone-participant-row.is-required-missing,
.crm-phone-create-field.is-required-missing,
.crm-phone-address-picker.is-required-missing {
  border-color: #fca5a5 !important;
  background: #fff7f7 !important;
  box-shadow: 0 0 0 2px rgba(239, 68, 68, 0.1) !important;
}

.crm-phone-info-field.is-required-missing input,
.crm-phone-info-field.is-required-missing textarea,
.crm-phone-info-field.is-required-missing .crm-filter-trigger,
.crm-phone-assignment-row.is-required-missing .crm-filter-trigger,
.crm-phone-address-picker.is-required-missing .crm-filter-trigger,
.crm-phone-create-field.is-required-missing input,
.crm-phone-create-field.is-required-missing textarea,
.crm-phone-create-field.is-required-missing .crm-filter-trigger,
.crm-phone-create-field.is-required-missing .crm-phone-create-participants {
  border-color: #ef4444 !important;
  background: #fffafa !important;
}

.crm-phone-info-field.is-required-missing .crm-phone-edit-choice-list,
.crm-phone-create-field.is-required-missing .crm-phone-create-chip-grid {
  border-radius: 9px;
  outline: 2px solid rgba(239, 68, 68, 0.3);
  outline-offset: 3px;
}

.crm-phone-address-pickers {
  display: grid !important;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) !important;
  gap: 0.4rem;
  margin-top: 0.28rem;
}

.crm-phone-address-picker {
  min-width: 0;
}

.crm-phone-bottom-drawer-body .crm-phone-address-picker .crm-filter-trigger {
  min-height: 1.92rem !important;
  height: 1.92rem !important;
  padding-inline: 0.55rem !important;
  font-size: 0.8rem !important;
}

.crm-phone-bottom-drawer-body .crm-phone-address-picker .crm-filter-menu {
  width: min(13rem, calc(100vw - 2.25rem)) !important;
  min-width: 0 !important;
  max-width: calc(100vw - 2.25rem);
}

.crm-phone-bottom-drawer-body .crm-phone-address-picker--left .crm-filter-menu {
  left: 0 !important;
  right: auto !important;
}

.crm-phone-bottom-drawer-body .crm-phone-address-picker--right .crm-filter-menu {
  left: auto !important;
  right: 0 !important;
}

.crm-phone-info-half-field {
  grid-column: auto;
}

.crm-phone-info-half-field .crm-phone-info-choice-view {
  display: grid;
  grid-template-columns: 4.15rem minmax(0, 1fr);
  gap: 0.32rem;
  align-items: center;
}

.crm-phone-info-half-field .crm-phone-info-value {
  text-align: right;
}

.crm-phone-info-view-row {
  display: grid;
  grid-template-columns: 5.55rem minmax(0, 1fr);
  gap: 0.42rem;
  align-items: center;
}

.crm-phone-info-choice-view {
  display: flex;
  min-width: 0;
  flex-direction: column;
  align-items: stretch;
  gap: 0.5rem;
}

.crm-phone-info-label {
  display: inline-flex;
  min-width: 0;
  align-items: center;
  gap: 0.15rem;
  color: #64748b;
  font-size: 0.75rem;
  line-height: 1rem;
  font-weight: 700;
  white-space: nowrap;
}

.crm-phone-info-value {
  display: block;
  min-width: 0;
  overflow: hidden;
  border-radius: 6px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #f8fafc;
  padding: 0.34rem 0.52rem;
  color: #111827;
  font-size: 0.82rem;
  line-height: 1.05rem;
  font-weight: 600;
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
  box-shadow: inset 0 1px 2px rgba(148, 163, 184, 0.08);
}

.crm-phone-info-view-row--multiline {
  align-items: start;
}

.crm-phone-info-value--multiline {
  min-height: 2.2rem;
  overflow: visible;
  white-space: normal;
  overflow-wrap: anywhere;
  text-align: left;
}

.crm-phone-assignment-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 0.46rem;
}

.crm-phone-assignment-row {
  min-width: 0;
  align-items: center !important;
  flex-direction: row !important;
  border-radius: 7px !important;
  border-color: rgba(226, 232, 240, 0.9) !important;
  background: #ffffff !important;
  gap: 0.4rem !important;
  padding: 0.46rem 0.56rem !important;
  box-shadow: 0 3px 8px rgba(148, 163, 184, 0.08);
}

.crm-phone-customer-detail-panel .crm-phone-assignment-row {
  min-height: 3.32rem;
  flex-direction: column !important;
  align-items: stretch !important;
  justify-content: center !important;
  gap: 0.34rem !important;
  padding: 0.48rem 0.5rem !important;
}

.crm-phone-assignment-label {
  min-width: 0;
  width: auto;
  flex: 0 0 auto;
  white-space: nowrap;
}

.crm-phone-customer-detail-panel .crm-phone-assignment-label {
  width: 100%;
  gap: 0.25rem !important;
  justify-content: flex-start;
}

.crm-phone-customer-detail-panel .crm-phone-assignment-label svg {
  width: 0.86rem;
  height: 0.86rem;
}

.crm-phone-customer-detail-panel .crm-phone-assignment-label span {
  font-size: 0.7rem;
  line-height: 0.92rem;
}

.crm-phone-assignment-picker {
  width: auto !important;
  flex: 1 1 0%;
  min-width: 0;
}

.crm-phone-customer-detail-panel .crm-phone-assignment-picker,
.crm-phone-customer-detail-panel .crm-phone-assignment-value {
  width: 100% !important;
  flex: none;
}

.crm-phone-assignment-value {
  flex: 1 1 0%;
  max-width: 100%;
  border-radius: 6px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #f8fafc;
  padding: 0.32rem 0.5rem;
  color: #111827 !important;
  font-size: 0.82rem !important;
  font-weight: 600 !important;
  text-align: right !important;
  box-shadow: inset 0 1px 2px rgba(148, 163, 184, 0.08);
}

.crm-phone-customer-detail-panel .crm-phone-assignment-value {
  text-align: left !important;
}

.crm-phone-bottom-drawer-body .crm-phone-assignment-row .crm-filter-trigger {
  min-height: 1.86rem !important;
  height: 1.86rem !important;
  padding-inline: 0.55rem !important;
  font-size: 0.82rem !important;
}

.crm-phone-customer-detail-panel .crm-phone-assignment-row .crm-filter-trigger {
  min-height: 1.82rem !important;
  height: 1.82rem !important;
  padding-inline: 0.5rem !important;
  font-size: 0.78rem !important;
}

.crm-phone-bottom-drawer-body .crm-phone-assignment-picker .crm-filter-menu {
  width: min(13.5rem, calc(100vw - 2.25rem)) !important;
  min-width: 0 !important;
  max-width: calc(100vw - 2.25rem);
}

.crm-phone-bottom-drawer-body .crm-phone-assignment-picker--left .crm-filter-menu {
  left: 0 !important;
  right: auto !important;
}

.crm-phone-bottom-drawer-body .crm-phone-assignment-picker--right .crm-filter-menu {
  left: auto !important;
  right: 0 !important;
}

.crm-phone-participant-row {
  display: grid;
  grid-template-columns: 4.75rem minmax(0, 1fr);
  gap: 0.42rem;
  align-items: start;
  grid-column: 1 / -1;
  min-width: 0;
  border-radius: 7px !important;
  border-color: rgba(226, 232, 240, 0.9) !important;
  background: #ffffff !important;
  box-shadow: 0 3px 8px rgba(148, 163, 184, 0.08);
}

.crm-phone-participant-label {
  min-height: 1.78rem;
  padding-top: 0.32rem;
  white-space: nowrap;
}

.crm-phone-participant-picker,
.crm-phone-participant-display {
  min-width: 0;
  min-height: 1.78rem;
  border-radius: 6px !important;
  border-color: rgba(226, 232, 240, 0.95) !important;
  background: #f8fafc !important;
  box-shadow: inset 0 1px 2px rgba(148, 163, 184, 0.08) !important;
}

.crm-phone-participant-chip {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  gap: 0.35rem;
  border-radius: 6px;
  border: 1px solid rgba(203, 213, 225, 0.95);
  background: #ffffff;
  padding: 0.28rem 0.48rem;
  color: #111827;
  font-size: 0.82rem;
  line-height: 1rem;
  font-weight: 600;
  box-shadow: 0 2px 5px rgba(148, 163, 184, 0.1);
}

.crm-phone-participant-chip button {
  display: inline-flex;
  width: 1rem;
  height: 1rem;
  align-items: center;
  justify-content: center;
  border-radius: 5px;
  color: #60a5fa;
}

.crm-phone-participant-chip button:active {
  background: #dbeafe;
  color: #1d4ed8;
}

@media (max-width: 430px) {
  .crm-phone-info-grid {
    gap: 0.55rem;
  }

  .crm-phone-info-field {
    padding: 0.58rem;
  }

  .crm-phone-info-half-field {
    padding: 0.56rem;
  }

  .crm-phone-edit-choice-list {
    gap: 0.35rem;
  }

  .crm-phone-edit-choice {
    min-height: 1.9rem;
    padding: 0.38rem 0.56rem;
    font-size: 0.72rem;
  }

  .crm-phone-address-pickers {
    gap: 0.42rem;
  }

  .crm-phone-bottom-drawer-body .crm-phone-address-picker .crm-filter-menu {
    width: min(11.5rem, calc(100vw - 1.6rem)) !important;
    max-width: calc(100vw - 1.6rem);
  }

  .crm-phone-info-half-field .crm-phone-info-choice-view {
    grid-template-columns: 3.75rem minmax(0, 1fr);
    gap: 0.35rem;
  }

  .crm-phone-info-view-row {
    grid-template-columns: 5.25rem minmax(0, 1fr);
    gap: 0.5rem;
  }

  .crm-phone-info-label {
    font-size: 0.7rem;
  }

  .crm-phone-info-value {
    padding: 0.42rem 0.55rem;
    font-size: 0.78rem;
  }

  .crm-phone-assignment-grid {
    gap: 0.5rem;
  }

  .crm-phone-assignment-row {
    gap: 0.38rem !important;
    padding: 0.52rem 0.52rem !important;
  }

  .crm-phone-customer-detail-panel .crm-phone-assignment-row {
    min-height: 3.28rem;
    gap: 0.32rem !important;
    padding: 0.46rem 0.48rem !important;
  }

  .crm-phone-assignment-label {
    gap: 0.25rem !important;
  }

  .crm-phone-assignment-label svg {
    width: 0.85rem;
    height: 0.85rem;
  }

  .crm-phone-assignment-label span {
    font-size: 0.68rem;
  }

  .crm-phone-assignment-picker {
    width: auto !important;
    flex: 1 1 0%;
  }

  .crm-phone-assignment-value {
    max-width: 100%;
    font-size: 0.78rem !important;
  }

  .crm-phone-bottom-drawer-body .crm-phone-assignment-picker .crm-filter-menu {
    width: min(11.5rem, calc(100vw - 1.6rem)) !important;
    max-width: calc(100vw - 1.6rem);
  }

  .crm-phone-customer-detail-panel .crm-phone-bottom-drawer-body {
    padding-left: 0.68rem !important;
    padding-right: 0.68rem !important;
  }

  .crm-phone-participant-row {
    grid-template-columns: 4.1rem minmax(0, 1fr);
    gap: 0.42rem;
    padding: 0.58rem !important;
  }

  .crm-phone-participant-label {
    padding-top: 0.38rem;
  }

  .crm-phone-participant-label span {
    font-size: 0.68rem;
  }

  .crm-phone-participant-chip {
    padding: 0.36rem 0.5rem;
    font-size: 0.78rem;
  }
}

.crm-phone-drawer-tab-page {
  display: flex;
  min-height: 0;
  flex: 1 1 0%;
  flex-direction: column;
  overflow: hidden;
}

.crm-phone-visit-embed > :deep(.flex),
.crm-phone-opportunity-embed > :deep(.flex) {
  min-height: 0;
  height: 100%;
  border-radius: 10px !important;
  border-color: #e6edf5 !important;
  box-shadow: 0 8px 18px rgba(148, 163, 184, 0.1) !important;
}

.crm-phone-visit-embed :deep(.crm-phone-list-shell) {
  background: #f8fafc;
  padding: 0.65rem;
}

.crm-phone-visit-embed :deep(.crm-phone-panel),
.crm-phone-visit-embed :deep(.crm-phone-list-card) {
  border-radius: 10px;
  border-color: #e6edf5;
  box-shadow: 0 6px 16px rgba(148, 163, 184, 0.09);
}

.crm-phone-opportunity-embed {
  margin-inline: -0.25rem;
}

.crm-phone-opportunity-embed :deep(> .flex) {
  padding: 0;
  background: #f8fafc;
}

.crm-phone-opportunity-embed :deep(.rounded-xl) {
  border-radius: 10px !important;
}

.crm-phone-opportunity-embed :deep(.border-gray-100),
.crm-phone-opportunity-embed :deep(.border-gray-200) {
  border-color: #e6edf5 !important;
}

.crm-phone-deals-tab {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.crm-phone-deals-summary {
  display: flex;
  align-items: center;
  gap: 0.9rem;
  padding: 0.9rem;
}

.crm-phone-deal-card {
  overflow: hidden;
  padding: 0.9rem;
}

.crm-phone-deal-card .crm-phone-card-row {
  grid-template-columns: 5rem minmax(0, 1fr);
}

.crm-phone-empty-card {
  padding: 2.5rem 1rem;
  text-align: center;
}

.crm-phone-bottom-drawer-body > .rounded-lg {
  border-radius: 10px !important;
  border-color: #e6edf5 !important;
  background: rgba(255, 255, 255, 0.98) !important;
  padding: 0.75rem !important;
  box-shadow: 0 8px 18px rgba(148, 163, 184, 0.1) !important;
}

.crm-phone-bottom-drawer-body .grid-cols-2 {
  grid-template-columns: minmax(0, 1fr) !important;
}

.crm-phone-bottom-drawer-body .col-span-2 {
  grid-column: auto !important;
}

.crm-phone-bottom-drawer-body .gap-x-8 {
  column-gap: 0.75rem !important;
}

.crm-phone-bottom-drawer-body .text-right {
  text-align: left !important;
}

.crm-phone-bottom-drawer-body .w-36,
.crm-phone-bottom-drawer-body .w-40,
.crm-phone-bottom-drawer-body .w-44,
.crm-phone-bottom-drawer-body .w-48 {
  width: 100% !important;
}

.crm-phone-bottom-drawer-body > .rounded-lg:first-child .grid > div {
  min-width: 0;
  border-radius: 9px !important;
  border-color: #e6edf5 !important;
  background: rgb(248 250 252) !important;
}

.crm-phone-bottom-drawer-body > .rounded-lg:first-child .grid > div:not(.col-span-2) {
  align-items: flex-start !important;
  flex-direction: column !important;
  gap: 0.45rem !important;
}

.crm-phone-bottom-drawer-body input,
.crm-phone-bottom-drawer-body textarea,
.crm-phone-bottom-drawer-body .crm-filter-trigger {
  min-height: 2.35rem;
  border-radius: 8px !important;
  border-color: #d7e0ea !important;
  background: #ffffff !important;
  font-size: 0.85rem;
  box-shadow: none !important;
}

.crm-phone-bottom-drawer-body textarea {
  line-height: 1.45;
}

.crm-phone-bottom-drawer-body .crm-filter-menu {
  left: 0;
  right: 0;
  z-index: 130;
  width: 100% !important;
  min-width: min(18rem, calc(100vw - 2rem));
  max-height: 17rem;
  overflow-y: auto;
  border-radius: 9px;
  box-shadow: 0 18px 38px rgba(15, 23, 42, 0.18);
}

.crm-phone-bottom-drawer-body .border-b {
  border-color: #edf2f7 !important;
}

.crm-phone-contact-list {
  display: grid;
  gap: 0.55rem;
}

.crm-phone-contact-card {
  overflow: hidden;
  border-radius: 8px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #ffffff;
  padding: 0.62rem;
  box-shadow: 0 5px 14px rgba(148, 163, 184, 0.1);
}

.crm-phone-contact-card.is-editing {
  border-color: #d7e0ea;
  background: #ffffff;
}

.crm-phone-contact-card-head {
  display: flex;
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.65rem;
}

.crm-phone-contact-fields {
  display: grid;
  gap: 0.45rem;
}

.crm-phone-contact-name-line {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 0.5rem;
  align-items: center;
}

.crm-phone-contact-name-line .crm-phone-contact-pair:nth-child(2) {
  grid-column: 1 / -1;
  grid-row: 2;
}

.crm-phone-contact-name-line .crm-phone-contact-edit-button {
  grid-column: 2;
  grid-row: 1;
}

.crm-phone-contact-pair {
  display: grid;
  grid-template-columns: 2.35rem minmax(0, 1fr);
  gap: 0.32rem;
  align-items: center;
  min-width: 0;
  border-radius: 7px;
  border: 1px solid rgba(226, 232, 240, 0.9);
  background: #f8fafc;
  padding: 0.46rem 0.56rem;
  box-shadow: inset 0 1px 2px rgba(148, 163, 184, 0.08);
}

.crm-phone-contact-row {
  display: grid;
  grid-template-columns: 3.1rem minmax(0, 1fr);
  gap: 0.42rem;
  align-items: center;
  border-radius: 7px;
  border: 1px solid rgba(226, 232, 240, 0.9);
  background: #f8fafc;
  padding: 0.46rem 0.56rem;
  box-shadow: inset 0 1px 2px rgba(148, 163, 184, 0.08);
}

.crm-phone-contact-name-value {
  font-weight: 800;
  color: #0f172a;
}

.crm-phone-contact-value {
  min-width: 0;
  overflow: hidden;
  color: #64748b;
  font-size: 0.84rem;
  line-height: 1.1rem;
  font-weight: 700;
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-bottom-drawer-body .crm-phone-contact-input {
  min-width: 0;
  width: 100%;
  min-height: 1.68rem !important;
  border-radius: 6px !important;
  border: 1px solid #dbe4ee !important;
  background: #ffffff !important;
  padding: 0.28rem 0.45rem;
  color: #111827;
  font-size: 0.82rem;
  line-height: 1.05rem;
  font-weight: 700;
  text-align: right;
  outline: none;
  box-shadow: none !important;
}

.crm-phone-bottom-drawer-body .crm-phone-contact-input:focus {
  border-color: #93c5fd !important;
  background: #ffffff !important;
  box-shadow: 0 0 0 2px rgba(147, 197, 253, 0.22) !important;
}

.crm-phone-contact-edit-button {
  display: inline-flex;
  min-width: 3rem;
  height: 2.08rem;
  align-items: center;
  justify-content: center;
  border-radius: 7px;
  border: 1px solid #bfdbfe;
  background: #ffffff;
  color: #2563eb;
  font-size: 0.78rem;
  font-weight: 800;
  line-height: 1;
}

.crm-phone-contact-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 0.5rem;
  margin-top: 0.75rem;
  border-top: 1px solid #edf2f7;
  padding-top: 0.65rem;
}

.crm-phone-contact-primary-button,
.crm-phone-contact-secondary-button,
.crm-phone-contact-danger-button,
.crm-phone-contact-plain-danger {
  display: inline-flex;
  min-height: 2rem;
  align-items: center;
  justify-content: center;
  gap: 0.28rem;
  border-radius: 8px;
  padding: 0.42rem 0.72rem;
  font-size: 0.78rem;
  line-height: 1rem;
  font-weight: 700;
}

.crm-phone-contact-primary-button {
  background: #2563eb;
  color: #ffffff;
}

.crm-phone-contact-secondary-button {
  border: 1px solid #e2e8f0;
  background: #ffffff;
  color: #334155;
}

.crm-phone-contact-danger-button {
  background: #ef4444;
  color: #ffffff;
}

.crm-phone-contact-plain-danger {
  background: #fff1f2;
  color: #e11d48;
}

.crm-phone-contact-add {
  display: flex;
  min-height: 2.6rem;
  align-items: center;
  justify-content: center;
  gap: 0.45rem;
  border-radius: 10px;
  border: 1px dashed #cbd5e1;
  background: #ffffff;
  color: #475569;
  font-size: 0.84rem;
  font-weight: 700;
}

.crm-phone-create-form {
  padding-bottom: 0.25rem;
}

.crm-phone-create-card {
  border-radius: 10px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: rgba(255, 255, 255, 0.98);
  padding: 0.85rem;
  box-shadow: 0 10px 26px rgba(148, 163, 184, 0.12);
}

.crm-phone-create-card-title {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  margin-bottom: 0.8rem;
  color: rgb(15 23 42);
  font-size: 0.85rem;
  font-weight: 700;
}

.crm-phone-create-card-title svg {
  color: rgb(37 99 235);
}

.crm-phone-create-field {
  min-width: 0;
  margin-top: 0.7rem;
}

.crm-phone-create-field:first-child {
  margin-top: 0;
}

.crm-phone-create-field > label {
  display: block;
  margin-bottom: 0.35rem;
  color: rgb(71 85 105);
  font-size: 0.75rem;
  font-weight: 600;
}

.crm-phone-create-field > label span {
  color: rgb(239 68 68);
}

.crm-phone-create-input,
.crm-phone-create-textarea {
  width: 100%;
  border-radius: 8px;
  border: 1px solid rgba(203, 213, 225, 0.95);
  background: #ffffff;
  padding: 0.58rem 0.7rem;
  color: rgb(15 23 42);
  font-size: 0.88rem;
  outline: none;
}

.crm-phone-create-input:focus,
.crm-phone-create-textarea:focus {
  border-color: rgba(59, 130, 246, 0.7);
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.12);
}

.crm-phone-create-textarea {
  min-height: 5rem;
  resize: none;
  line-height: 1.45;
}

.crm-phone-create-chip-grid {
  display: grid;
  gap: 0.5rem;
}

.crm-phone-create-chip-grid.two {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.crm-phone-create-chip-grid.three {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.crm-phone-create-choice {
  display: inline-flex;
  min-height: 2.25rem;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  border: 1px solid rgba(203, 213, 225, 0.95);
  background: rgb(248 250 252);
  padding: 0.42rem 0.45rem;
  color: rgb(71 85 105);
  font-size: 0.78rem;
  font-weight: 700;
}

.crm-phone-create-field .crm-phone-create-choice {
  margin-bottom: 0;
}

.crm-phone-create-choice.is-selected {
  border-color: rgba(37, 99, 235, 0.55);
  background: rgb(239 246 255);
  color: rgb(29 78 216);
  box-shadow: inset 0 0 0 1px rgba(37, 99, 235, 0.08);
}

.crm-phone-create-nested {
  margin-top: 0.7rem;
  border-radius: 9px;
  border: 1px solid rgba(219, 234, 254, 0.95);
  background: rgb(248 250 252);
  padding: 0.75rem;
}

.crm-phone-create-participants {
  display: flex;
  min-height: 2.5rem;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.4rem;
  border-radius: 8px;
  border: 1px solid rgba(203, 213, 225, 0.95);
  background: #ffffff;
  padding: 0.45rem 0.55rem;
}

.crm-phone-create-participants input {
  min-height: 1.8rem !important;
  border: 0 !important;
  background: transparent !important;
  padding: 0 !important;
  box-shadow: none !important;
}

.crm-phone-create-person-chip {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  border-radius: 7px;
  border: 1px solid rgba(191, 219, 254, 0.95);
  background: rgb(239 246 255);
  padding: 0.18rem 0.45rem;
  color: rgb(29 78 216);
  font-size: 0.73rem;
  font-weight: 700;
}

.crm-phone-create-person-chip button {
  color: rgb(96 165 250);
}

.crm-phone-create-form .crm-filter-menu {
  left: 0;
  right: 0;
  z-index: 140;
  width: 100% !important;
  min-width: min(18rem, calc(100vw - 2rem));
  max-height: 17rem;
  overflow-y: auto;
  border-radius: 9px;
  box-shadow: 0 18px 38px rgba(15, 23, 42, 0.18);
}

@keyframes crmPhoneBottomSheetIn {
  from {
    transform: translateY(32px);
    opacity: 0.88;
  }
  to {
    transform: translateY(0);
    opacity: 1;
  }
}
</style>
