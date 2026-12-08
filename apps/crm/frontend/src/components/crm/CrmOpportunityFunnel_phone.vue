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
  ChevronDown,
  DollarSign,
  History,
  Plus,
  Pencil,
  RotateCcw,
  Search,
  Star,
  Target,
  Trash2,
  User,
  X,
  XCircle,
  Zap,
} from '@lucide/vue';
import { customerContacts } from './mock-data_phone.js';
import { keepKeyboardHighlightVisible, resetKeyboardMenuScroll } from './keyboard-scroll_phone.js';
import {
  deleteOpportunity,
  loadDeletedOpportunities,
  loadCrmEmployeeDirectory,
  loadCrmDealers,
  loadCustomer,
  loadCustomerContacts,
  loadCustomers,
  loadOpportunity,
  loadOpportunities,
  restoreOpportunity,
  saveCustomerContacts,
  saveOpportunity,
  saveOpportunityStar,
} from './crm-api_phone.js';
import CrmHistoryDrawer from './CrmOpportunityLocalHistoryDrawer_phone.vue';
import { createDepartmentOrderMap, departmentOrderValue, sortDepartmentNamesByOrder, sortDepartmentsByOrder } from './department-order_phone.js';
import { loadLoginSession } from '@/session';
import { GLOBAL_FILTER_DISMISS_EVENT, markMobileBackHandled, MOBILE_BACK_REQUEST_EVENT } from '@/router-lite';

const CrmCustomerManagement = defineAsyncComponent(() => import('./CrmOpportunityLocalCustomerManagement_phone.vue'));

const props = defineProps({
  subPage: String,
  customerId: String,
  initialOpportunityId: {
    type: String,
    default: '',
  },
  crmDepartments: {
    type: Array,
    default: () => [],
  },
  enabledCrmDepartments: {
    type: Array,
    default: () => [],
  },
  crmPermission: {
    type: Object,
    default: () => ({}),
  },
});

const stageOrder = ['线索池', '在跟线索', '确认商机', '方案渗透', '标前准备', '挂网投标', '中标待签', '待审合同', '已签合同', '失败/放弃'];
const opportunityCustomerPartnerStages = new Set(['在跟线索', '确认商机', '方案渗透', '标前准备', '挂网投标']);
const opportunitySuccessStages = new Set(['中标待签', '待审合同', '已签合同']);
const opportunityContractAmountStages = new Set(['待审合同', '已签合同']);
const opportunityProjectRequiredStages = new Set(['挂网投标', '中标待签', '待审合同', '已签合同']);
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
const integratorFields = ['name', 'ability', 'accept', 'vote'];
const opportunityFieldLabels = {
  name: '项目名称',
  probability: '成功率',
  ourAmount: '我方金额',
  totalAmount: '项目总金额',
  projectTime: '项目时间',
  owner: '业务员',
  dept: '所属部门',
  customerName: '终端用户',
  orderType: '订单类型',
  bidTime: '投标时间',
  bidRemark: '投标备注',
  purchaseNeed: '项目采购需求内容',
  classroomCount: '涉及教室间数',
  canParticipate: '我方可以参与产品',
  cannotParticipate: '不能参与产品及原因',
};
const viewPhoneFilterFields = [
  { key: 'year', label: '年份', empty: '无匹配年份' },
  { key: 'province', label: '省份', empty: '无匹配省份' },
  { key: 'dept', label: '部门', empty: '无匹配部门' },
  { key: 'owner', label: '业务员', empty: '无匹配人员' },
  { key: 'orderType', label: '订单', empty: '无匹配类型' },
];
const oppPhoneFilterFields = [
  { key: 'customer', label: '客户', empty: '无匹配客户' },
  { key: 'stage', label: '阶段', empty: '无匹配阶段' },
  { key: 'owner', label: '业务员', empty: '无匹配人员' },
  { key: 'dept', label: '部门', empty: '无匹配部门' },
  { key: 'year', label: '年份', empty: '无匹配年份' },
];

const session = ref(loadLoginSession() || {});
const selectedOpp = ref(null);
const pendingStage = ref(null);
const stageReason = ref('');
const failStageOverrides = reactive({});
const integratorsMap = reactive({});
const competitorsMap = reactive({});
const isEditing = ref(false);
const isNew = ref(false);
function hasStandardCrmPermission(permissionData) {
  const permission = permissionData?.permission || '';
  return Boolean(permissionData?.canManageCrm || permission === 'admin' || permission === 'user');
}
const opportunityReadOnlyMode = computed(() => Boolean(
  props.crmPermission?.opportunityReadOnly
  || props.crmPermission?.permission === 'opportunity'
  || (props.crmPermission?.hasOpportunityReadOnlyPermission && !hasStandardCrmPermission(props.crmPermission))
));
const solutionOnlyMode = computed(() => Boolean(
  props.crmPermission?.solutionOnly
  || props.crmPermission?.permission === 'solution'
  || (
    props.crmPermission?.hasSolutionPermission
    && !hasStandardCrmPermission(props.crmPermission)
  )
));
function canEditOpportunityRecord(opp) {
  if (!opp) return false;
  if (opp.canEdit === true) return true;
  return !opportunityReadOnlyMode.value && opp.canEdit !== false;
}
const canEditSelectedOpportunity = computed(() => canEditOpportunityRecord(selectedOpp.value));
const canCreateOpportunity = computed(() => !opportunityReadOnlyMode.value && !solutionOnlyMode.value);
const canDeleteSelectedOpportunity = computed(() => canEditSelectedOpportunity.value && !solutionOnlyMode.value);
const canEditOpportunityCustomerData = computed(() => canEditSelectedOpportunity.value && selectedOpp.value?.canEditCustomerData !== false);
const canEditOpportunityChildren = computed(() => canEditSelectedOpportunity.value && !opportunityRecycleMode.value && (isEditing.value || isPersistedOpportunityId(selectedOpp.value.id)));
const canEditOpportunityContacts = computed(() => canEditOpportunityCustomerData.value && !opportunityRecycleMode.value && isEditing.value);
const canEditSelectedOpportunityOwner = computed(() => canEditSelectedOpportunity.value && (isNew.value || selectedOpp.value?.canEditOwner !== false));
const canEditSelectedOpportunitySolutionOwner = computed(() => canEditSelectedOpportunity.value && (isNew.value || selectedOpp.value?.canEditSolutionOwner !== false));
const showOpportunityContactsTable = computed(() => Boolean(selectedOpp.value));
const draft = ref(null);
const editingIntegratorId = ref(null);
const editingCompetitorId = ref(null);
const integratorEditing = computed(() => Boolean(editingIntegratorId.value));
const competitorEditing = computed(() => Boolean(editingCompetitorId.value));
const fieldErrors = ref(new Set());
const integratorFieldErrors = ref(new Set());
const statsOpen = ref(false);
const filterStarred = ref(false);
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
const selectedBoardStage = ref(stageOrder[0]);
const viewProvinceSearchInput = ref(null);
const viewOwnerSearchInput = ref(null);
const oppCustomerSearchInput = ref(null);
const signingCustomerSearchInput = ref(null);
const stageColumnRefs = reactive({});
const stageRenderLimits = reactive({});
const viewFilterOpen = ref('');
const viewFiltersOpen = ref(false);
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
const oppListFiltersOpen = ref(false);
const oppFilterSearch = reactive({});
const oppFilterActiveIndex = reactive({});
const oppCustomerFocused = ref(false);
const oppCustomerSearch = ref('');
const oppCustomerActiveIndex = ref(0);
const oppCustomerLoading = ref(false);
const signingCustomerFocused = ref(false);
const signingCustomerSearch = ref('');
const signingCustomerActiveIndex = ref(0);
const signingCustomerLoading = ref(false);
const dealerCustomerFocused = ref(false);
const dealerCustomerSearch = ref('');
const dealerCustomerActiveIndex = ref(0);
const dealerCustomerLoading = ref(false);
let oppCustomerSearchTimer = null;
let oppCustomerSearchSeq = 0;
let signingCustomerSearchTimer = null;
let signingCustomerSearchSeq = 0;
let dealerCustomerSearchTimer = null;
let integratorSearchTimer = null;
const oppEditFilterOpen = ref('');
const oppEditFilterSearch = reactive({ owner: '', dept: '', probability: '', orderType: '' });
const oppEditFilterActiveIndex = reactive({ owner: 0, dept: 0, probability: 0, orderType: 0 });
const oppProjectTimeYear = ref(new Date().getFullYear());
const oppParticipantPickerRef = ref(null);
const oppParticipantSearchInput = ref(null);
const oppParticipantSearch = ref('');
const oppParticipantPickerOpen = ref(false);
const oppParticipantActiveIndex = ref(0);
const oppContactRows = ref([]);
const oppContactOriginalIds = ref(new Set());
const oppContactDeleteIds = ref(new Set());
const oppContactsDirty = ref(false);
const loadingContactCustomerIds = ref(new Set());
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
  loading: false,
});
const crmEmployees = ref([]);
const solutionEmployees = ref([]);
const solutionEmployeeOptions = computed(() => solutionEmployees.value.map(employee => ({
  value: employee.userId,
  label: employee.name,
  searchText: [employee.rawName, employee.group, ...(employee.departments || []).map(department => department.name)].filter(Boolean).join(' '),
})));
const crmDirectoryLoading = ref(false);
const crmDepartmentScope = ref([]);
const crmEnabledDepartmentOrder = ref([]);
const crmEditableOwnerNames = ref([]);
const customerRows = ref([]);
const oppCustomerOptions = ref([]);
const signingCustomerOptions = ref([]);
const dealerCustomerRows = ref([]);
const opportunityRows = ref([]);
const deletedOpportunityRows = ref([]);
const opportunityIntegratorRows = ref([]);
const opportunityCompetitorRows = ref([]);
const crmLoading = ref(false);
const crmError = ref('');
const opportunityDrawerError = ref('');
const customerDetailTarget = ref(null);
const customerCreateRequest = ref(null);
const opportunityRecycleMode = ref(false);
const opportunityRecycleLoading = ref(false);
const opportunityRecycleError = ref('');
const restoringOpportunityId = ref('');
const savingOpportunity = ref(false);
const savingOpportunityChildren = ref(false);
const deletingOpportunity = ref(false);
const deleteConfirmOpen = ref(false);
const closeConfirmOpen = ref(false);
const closeConfirmMode = ref('close');
const opportunityHistoryOpen = ref(false);
const opportunityEditSnapshot = ref(null);
const opportunityRequiredToastOpen = ref(false);
let opportunityRequiredToastTimer = null;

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

async function loadCrmDirectory() {
  crmDirectoryLoading.value = true;
  try {
    const data = await loadCrmEmployeeDirectory();
    crmEmployees.value = (data.items || []).map(normalizeCrmEmployee).filter(employee => employee.userId && employee.name);
    solutionEmployees.value = (data.solutionEmployees || []).map(normalizeCrmEmployee).filter(employee => employee.userId && employee.name);
    crmDepartmentScope.value = normalizeCrmDepartments(data.crmDepartments || []);
    crmEditableOwnerNames.value = Array.isArray(data.crmEditableOwnerNames) ? data.crmEditableOwnerNames : [];
    if (Array.isArray(data.enabledCrmDepartments)) {
      crmEnabledDepartmentOrder.value = normalizeCrmDepartments(data.enabledCrmDepartments);
    }
  } catch {
    crmEmployees.value = [];
    solutionEmployees.value = [];
  } finally {
    crmDirectoryLoading.value = false;
  }
}

onMounted(loadCrmDirectory);

async function loadCrmData() {
  crmLoading.value = true;
  crmError.value = '';
  try {
    if (props.customerId) {
      const [customer, opportunitiesData] = await Promise.all([
        loadCustomer(props.customerId),
        loadOpportunities({ customerId: props.customerId }),
        loadCustomerContacts(props.customerId).catch(() => []),
      ]);
      customerRows.value = customer && !customer.deleted ? [customer] : [];
      dealerCustomerRows.value = customerRows.value.filter(isDealerCustomer);
      opportunityRows.value = Array.isArray(opportunitiesData.items) ? [...opportunitiesData.items] : [];
      opportunityIntegratorRows.value = Array.isArray(opportunitiesData.opportunityIntegrators) ? [...opportunitiesData.opportunityIntegrators] : [];
      opportunityCompetitorRows.value = Array.isArray(opportunitiesData.opportunityCompetitors) ? [...opportunitiesData.opportunityCompetitors] : [];
    } else {
      const opportunitiesData = await loadOpportunities();
      dealerCustomerRows.value = [];
      opportunityRows.value = Array.isArray(opportunitiesData.items) ? [...opportunitiesData.items] : [];
      opportunityIntegratorRows.value = Array.isArray(opportunitiesData.opportunityIntegrators) ? [...opportunitiesData.opportunityIntegrators] : [];
      opportunityCompetitorRows.value = Array.isArray(opportunitiesData.opportunityCompetitors) ? [...opportunitiesData.opportunityCompetitors] : [];
    }
  } catch (error) {
    crmError.value = error?.message || 'CRM 数据加载失败';
  } finally {
    crmLoading.value = false;
  }
}

async function refreshOpportunityRecycleBin() {
  opportunityRecycleLoading.value = true;
  opportunityRecycleError.value = '';
  try {
    const data = await loadDeletedOpportunities();
    deletedOpportunityRows.value = Array.isArray(data.items) ? data.items : [];
    const deletedIds = new Set(deletedOpportunityRows.value.map(opp => opp.id));
    opportunityIntegratorRows.value = [
      ...opportunityIntegratorRows.value.filter(row => !deletedIds.has(row.opportunityId)),
      ...(Array.isArray(data.opportunityIntegrators) ? data.opportunityIntegrators : []),
    ];
    opportunityCompetitorRows.value = [
      ...opportunityCompetitorRows.value.filter(row => !deletedIds.has(row.opportunityId)),
      ...(Array.isArray(data.opportunityCompetitors) ? data.opportunityCompetitors : []),
    ];
  } catch (error) {
    opportunityRecycleError.value = error?.message || '回收站加载失败';
  } finally {
    opportunityRecycleLoading.value = false;
  }
}

function toggleOpportunityRecycleMode() {
  if (solutionOnlyMode.value) return;
  if (restoringOpportunityId.value) return;
  if (opportunityRecycleMode.value) {
    opportunityRecycleMode.value = false;
    opportunityRecycleError.value = '';
    oppListPage.value = 1;
    resetDrawerState({ closeSelected: true });
    return;
  }
  opportunityRecycleMode.value = true;
  oppListPage.value = 1;
  resetDrawerState({ closeSelected: true });
  refreshOpportunityRecycleBin();
}

onMounted(loadCrmData);

function findEmployeeByName(name) {
  const normalizedName = String(name || '').trim();
  if (!normalizedName) return null;
  return crmEmployees.value.find(employee => employee.name === normalizedName || employee.rawName === normalizedName) || null;
}

function findDepartmentByName(name, source = crmDepartmentScope.value) {
  const normalizedName = String(name || '').trim();
  if (!normalizedName) return null;
  return (Array.isArray(source) ? source : []).find(department => department.name === normalizedName) || null;
}

function findCurrentEmployee() {
  const userId = String(session.value?.userId || '').trim();
  if (!userId) return null;
  return crmEmployees.value.find(employee => employee.userId === userId || employee.id === userId) || null;
}

function participantUserIdsForNames(names = []) {
  const values = Array.isArray(names) ? names : [];
  return [...new Set(values
    .map(name => findEmployeeByName(name)?.userId || '')
    .filter(Boolean))];
}

function employeeDepartmentsByName(name) {
  const employee = findEmployeeByName(name);
  if (!employee) return [];
  return filterDepartmentsByCrmScope(employee.departments?.length ? employee.departments : [{ id: employee.group, name: employee.group }]);
}

function primaryDepartmentNameForOwner(name) {
  return employeeDepartmentsByName(name)[0]?.name || '';
}

function departmentNamesForOpportunity(opp) {
  const directNames = (Array.isArray(opp?.departments) ? opp.departments : [])
    .map(department => String(department?.name || department?.deptName || department?.department || '').trim())
    .filter(Boolean);
  if (directNames.length) return uniq(directNames);
  const owner = String(opp?.owner || '').trim();
  const ownerNames = employeeDepartmentsByName(owner).map(department => department.name).filter(Boolean);
  if (ownerNames.length) return uniq(ownerNames);
  const fallback = String(opp?.dept || opp?.department || '').trim();
  return fallback ? [fallback] : [];
}

function departmentLabelForOpportunity(opp) {
  return departmentNamesForOpportunity(opp).join(' / ');
}

function departmentLabelForOpportunityDraft() {
  if (isEditing.value && draft.value) {
    const ownerNames = employeeDepartmentsByName(draft.value.owner).map(department => department.name).filter(Boolean);
    if (ownerNames.length) return uniq(ownerNames).join(' / ');
    return String(draft.value.dept || '').trim();
  }
  return departmentLabelForOpportunity(getEffective(selectedOpp.value));
}

function employeeDepartmentNames(employee) {
  return uniq([
    employee?.group,
    ...(Array.isArray(employee?.departments) ? employee.departments.map(department => department.name) : []),
  ].map(value => String(value || '').trim()));
}

function ownerDepartmentOrderValue(ownerName, rows = allOpportunities.value) {
  const employee = findEmployeeByName(ownerName);
  const employeeDepartmentNamesValue = employee ? employeeDepartmentNames(employee) : [];
  if (employeeDepartmentNamesValue.length) {
    const ordered = sortDepartmentNamesByOrder(employeeDepartmentNamesValue, crmDepartmentOrderMap.value);
    return departmentOrderValue({ name: ordered[0] }, crmDepartmentOrderMap.value);
  }
  const normalizedOwner = String(ownerName || '').trim();
  const rowDepartmentNames = sortDepartmentNamesByOrder([...new Set((rows || [])
    .filter(opp => String(deriveOpp(opp).owner || '').trim() === normalizedOwner)
    .flatMap(departmentNamesForOpportunity)
    .filter(Boolean))], crmDepartmentOrderMap.value);
  if (rowDepartmentNames.length) {
    return departmentOrderValue({ name: rowDepartmentNames[0] }, crmDepartmentOrderMap.value);
  }
  return 10_000_000;
}

function sortOwnerNamesByDepartmentOrder(names = [], rows = allOpportunities.value) {
  return [...new Set((Array.isArray(names) ? names : []).map(name => String(name || '').trim()).filter(Boolean))]
    .sort((a, b) => {
      const orderDiff = ownerDepartmentOrderValue(a, rows) - ownerDepartmentOrderValue(b, rows);
      if (orderDiff !== 0) return orderDiff;
      return a.localeCompare(b, 'zh-Hans-CN');
    });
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

function rowText(row, key) {
  return String(row?.[key] ?? '').trim();
}

function isPersistedOpportunityId(id) {
  return Boolean(id) && !String(id).startsWith('new-');
}

function syncSelectedOpportunity(saved) {
  if (!saved?.id) return;
  opportunityRows.value = [
    saved,
    ...opportunityRows.value.filter(opp => opp.id !== saved.id),
  ];
  selectedOpp.value = saved;
}

function syncOpportunityRow(saved) {
  if (!saved?.id) return;
  opportunityRows.value = [
    saved,
    ...opportunityRows.value.filter(opp => opp.id !== saved.id),
  ];
  if (selectedOpp.value?.id === saved.id) {
    selectedOpp.value = saved;
  }
}

function getIntegrators(id) {
  if (!id) return [];
  if (!integratorsMap[id]) {
    integratorsMap[id] = cloneRows(opportunityIntegratorRows.value.filter(row => row.opportunityId === id && String(row.name || '').trim()));
  }
  return integratorsMap[id];
}

function getCompetitors(id) {
  if (!id) return [];
  if (!competitorsMap[id]) {
    competitorsMap[id] = cloneRows(opportunityCompetitorRows.value.filter(row => row.opportunityId === id && (String(row.vendor || '').trim() || String(row.detail || '').trim())));
  }
  return competitorsMap[id];
}

function getCustomer(opp) {
  if (!opp) return null;
  const cached = customerRows.value.find(c => c.id === opp?.customerId);
  if (cached) return cached;
  return {
    id: opp.customerId || '',
    name: opp.customerName || '',
    province: opp.customerProvince || '',
    city: opp.customerCity || '',
    address: opp.customerAddress || '',
    type: opp.customerType || '',
    level: opp.customerLevel || '',
  };
}

function getEffectiveCustomer(opp) {
  if (!opp) return null;
  const effective = getEffective(opp);
  return customerRows.value.find(c => (
    c.id === effective.customerId ||
    c.id === opp.customerId ||
    c.name === effective.customerName ||
    c.name === opp.customerName
  )) || {
    id: effective.customerId || opp.customerId || '',
    name: effective.customerName || opp.customerName || '',
    province: effective.customerProvince || opp.customerProvince || '',
    city: effective.customerCity || opp.customerCity || '',
    address: effective.customerAddress || opp.customerAddress || '',
    type: effective.customerType || opp.customerType || '',
    level: effective.customerLevel || opp.customerLevel || '',
  };
}

function getEffectiveSigningCustomer(opp) {
  if (!opp) return null;
  const effective = getEffective(opp);
  const signingCustomerId = effective.signingCustomerId || opp.signingCustomerId || '';
  const signingCustomerName = effective.signingCustomerName || opp.signingCustomerName || '';
  return customerRows.value.find(customer => (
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

function opportunityCustomerDisplayName(opp) {
  if (!opp) return '';
  const effective = getEffective(opp);
  const customer = getEffectiveCustomer(opp);
  return String(
    customer?.name
      || effective.customerName
      || opp.customerName
      || '',
  ).trim();
}

function opportunitySigningCustomerDisplayName(opp) {
  if (!opp) return '';
  const effective = getEffective(opp);
  const customer = getEffectiveSigningCustomer(opp);
  return String(
    customer?.name
      || effective.signingCustomerName
      || opp.signingCustomerName
      || '',
  ).trim();
}

function opportunityCustomerSearchText(opp) {
  if (!opp) return '';
  const effective = getEffective(opp);
  return [opportunityCustomerDisplayName(opp), effective.customerName, opp.customerName]
    .filter(Boolean)
    .join(' ');
}

function mergeCustomerRows(rows = []) {
  const map = new Map();
  [...customerRows.value, ...(Array.isArray(rows) ? rows : [])].forEach(customer => {
    const key = String(customer?.id || customer?.customerId || customer?.name || '').trim();
    if (!key) return;
    map.set(key, customer);
  });
  customerRows.value = [...map.values()];
}

function openCustomerDetail(customer) {
  if (!customer?.id && !customer?.name) return;
  mergeCustomerRows([customer]);
  customerDetailTarget.value = {
    id: customer.id || '',
    name: customer.name || '',
    at: Date.now(),
  };
  if (customer.id) {
    loadCustomer(customer.id)
      .then(freshCustomer => {
        if (!freshCustomer?.id) return;
        mergeCustomerRows([freshCustomer]);
      })
      .catch(() => {});
  }
}

function openOpportunityCustomerDetail(opp = selectedOpp.value) {
  const customer = getEffectiveCustomer(opp);
  if (customer?.id || customer?.name) {
    openCustomerDetail(customer);
  }
}

function openOpportunitySigningCustomerDetail(opp = selectedOpp.value) {
  const customer = getEffectiveSigningCustomer(opp);
  if (customer?.id || customer?.name) {
    openCustomerDetail(customer);
  }
}

async function openIntegratorCustomerDetail(row) {
  const name = String(row?.name || '').trim();
  if (!name) return;
  const matched = [...dealerCustomerRows.value, ...customerRows.value].find(customer => (
    isDealerCustomer(customer) && (customer.id === row.customerId || customer.name === name)
  ));
  if (matched) {
    openCustomerDetail(matched);
    return;
  }
  const fallback = { id: row.customerId || '', name, type: '经销商', deleted: false };
  openCustomerDetail(fallback);
  try {
    const rows = await loadCrmDealers({ q: name, limit: 10, lite: 1 });
    mergeDealerCustomerRows(rows);
    const fresh = rows.find(customer => customer.name === name || (row.customerId && customer.id === row.customerId));
    if (fresh) openCustomerDetail(fresh);
  } catch {
    // Keep the fallback drawer open; the nested customer component will show any permission/load error.
  }
}

function customerByDraft() {
  if (!draft.value) return null;
  return customerRows.value.find(c => c.id === draft.value.customerId || c.name === draft.value.customerName) || {
    id: draft.value.customerId || '',
    name: draft.value.customerName || '',
    province: draft.value.customerProvince || '',
    city: draft.value.customerCity || '',
    address: draft.value.customerAddress || '',
    type: draft.value.customerType || '',
    level: draft.value.customerLevel || '',
  };
}

function signingCustomerByDraft() {
  if (!draft.value) return null;
  return customerRows.value.find(customer => (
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

function selectedOpportunityCustomerId() {
  if (draft.value?.customerId) return draft.value.customerId;
  return getEffective(selectedOpp.value).customerId || selectedOpp.value?.customerId || '';
}

function selectedOpportunityKeyPerson() {
  if (draft.value) return draft.value.keyPerson || '';
  return getEffective(selectedOpp.value).keyPerson || selectedOpp.value?.keyPerson || '';
}

function selectedOpportunityContactDisplay() {
  const selected = oppContactRows.value.find(ct => ct.id === oppContactEditor.selectedId);
  return selected ? contactDisplay(selected) : selectedOpportunityKeyPerson();
}

const displayedOpportunityContactRows = computed(() => {
  if (canEditOpportunityContacts.value) return oppContactRows.value;
  const selectedId = oppContactEditor.selectedId;
  if (selectedId) {
    const selected = oppContactRows.value.find(ct => ct.id === selectedId);
    return selected ? [selected] : [];
  }
  const selectedName = parseSelectedContact(selectedOpportunityKeyPerson());
  if (!selectedName) return [];
  const selected = oppContactRows.value.find(ct => ct.name === selectedName);
  return selected ? [selected] : [];
});

async function persistOpportunityChildren(options = {}) {
  const opp = selectedOpp.value;
  if (!canEditSelectedOpportunity.value || !opp?.id || savingOpportunityChildren.value) return null;
  trimBlankChildRows(opp.id);
  if (!validateIntegrators(opp.id)) {
    return null;
  }
  savingOpportunityChildren.value = true;
  opportunityDrawerError.value = '';
  try {
    const payload = opportunityPayloadFromOpp(opp, {
      keyPerson: options.keyPerson ?? selectedOpportunityKeyPerson(),
    });
    const data = await saveOpportunity(payload, {
      integrators: normalizeChildRows(getIntegrators(opp.id), 'integrator'),
      competitors: normalizeChildRows(getCompetitors(opp.id), 'competitor'),
    });
    const saved = data.item;
    if (!saved?.id) throw new Error('商机保存失败');
    syncSelectedOpportunity(saved);
    const savedIntegrators = Array.isArray(data.integrators) ? data.integrators : [];
    const savedCompetitors = Array.isArray(data.competitors) ? data.competitors : [];
    opportunityIntegratorRows.value = [
      ...opportunityIntegratorRows.value.filter(row => row.opportunityId !== saved.id && row.opportunityId !== opp.id),
      ...savedIntegrators,
    ];
    opportunityCompetitorRows.value = [
      ...opportunityCompetitorRows.value.filter(row => row.opportunityId !== saved.id && row.opportunityId !== opp.id),
      ...savedCompetitors,
    ];
    integratorsMap[saved.id] = cloneRows(savedIntegrators);
    competitorsMap[saved.id] = cloneRows(savedCompetitors);
    integratorFieldErrors.value = new Set();
    return data;
  } catch (error) {
    opportunityDrawerError.value = error?.message || '商机保存失败';
    return null;
  } finally {
    savingOpportunityChildren.value = false;
  }
}

const oppCustomerSuggestions = computed(() => {
  if (!oppCustomerFocused.value) return [];
  return oppCustomerOptions.value;
});
const oppCustomerCreateName = computed(() => String(oppCustomerSearch.value || draft.value?.customerName || '').trim());
const canCreateOppCustomer = computed(() => {
  return Boolean(canEditOpportunityCustomerData.value && isEditing.value && draft.value && oppCustomerFocused.value);
});
const signingCustomerSuggestions = computed(() => {
  if (!signingCustomerFocused.value) return [];
  return signingCustomerOptions.value;
});
const signingCustomerCreateName = computed(() => String(signingCustomerSearch.value || '').trim());
const canCreateSigningCustomer = computed(() => {
  return Boolean(canEditOpportunityCustomerData.value && isEditing.value && draft.value && signingCustomerFocused.value);
});
const dealerCustomerCreateName = computed(() => String(dealerCustomerSearch.value || '').trim());
const canCreateDealerCustomer = computed(() => {
  return Boolean(canEditOpportunityCustomerData.value && isEditing.value && draft.value && dealerCustomerFocused.value);
});

function requestCreateOppCustomer() {
  if (!canEditOpportunityCustomerData.value) return;
  const name = oppCustomerCreateName.value;
  customerDetailTarget.value = null;
  customerCreateRequest.value = {
    name,
    type: '终端用户',
    target: 'terminal',
    at: Date.now(),
  };
  oppCustomerFocused.value = false;
  oppCustomerSearch.value = '';
  oppCustomerActiveIndex.value = 0;
}

function handleOpportunityCustomerCreated(customer) {
  if (!customer?.id) return;
  const createTarget = customerCreateRequest.value?.target || 'terminal';
  mergeCustomerRows([customer]);
  if (createTarget === 'signing') {
    selectSigningCustomer(customer);
  } else if (createTarget === 'dealer') {
    if (isDealerCustomer(customer)) {
      mergeDealerCustomerRows([customer]);
      selectDealerCustomer(customer);
    } else {
      opportunityDrawerError.value = '新增客户的一级分类不是经销商，无法选为经销商用户';
    }
  } else {
    selectOppCustomer(customer);
  }
  customerCreateRequest.value = null;
  customerDetailTarget.value = null;
}

async function searchOppCustomers() {
  if (!oppCustomerFocused.value) return;
  const requestSeq = ++oppCustomerSearchSeq;
  oppCustomerLoading.value = true;
  oppCustomerOptions.value = [];
  try {
    const data = await loadCustomers({
      reference: 1,
      referenceScope: 'opportunity',
      q: oppCustomerSearch.value.trim(),
      limit: 40,
      includeMeta: 0,
    });
    if (!oppCustomerFocused.value || requestSeq !== oppCustomerSearchSeq) return;
    oppCustomerOptions.value = Array.isArray(data.customers) ? data.customers.filter(customer => !customer.deleted) : [];
  } catch (error) {
    if (requestSeq === oppCustomerSearchSeq) opportunityDrawerError.value = error?.message || '客户搜索失败';
  } finally {
    if (requestSeq === oppCustomerSearchSeq) oppCustomerLoading.value = false;
  }
}

function closeSigningCustomerPicker() {
  signingCustomerSearchSeq += 1;
  signingCustomerFocused.value = false;
  signingCustomerSearch.value = '';
  signingCustomerOptions.value = [];
  signingCustomerActiveIndex.value = 0;
  signingCustomerLoading.value = false;
  window.clearTimeout(signingCustomerSearchTimer);
  signingCustomerSearchInput.value?.blur?.();
}

async function searchSigningCustomers() {
  if (!signingCustomerFocused.value) return;
  const requestSeq = ++signingCustomerSearchSeq;
  signingCustomerLoading.value = true;
  signingCustomerOptions.value = [];
  try {
    const data = await loadCustomers({
      reference: 1,
      referenceScope: 'opportunity',
      q: signingCustomerSearch.value.trim(),
      limit: 40,
      includeMeta: 0,
    });
    if (!signingCustomerFocused.value || requestSeq !== signingCustomerSearchSeq) return;
    signingCustomerOptions.value = Array.isArray(data.customers) ? data.customers.filter(customer => !customer.deleted) : [];
  } catch (error) {
    if (requestSeq === signingCustomerSearchSeq) {
      opportunityDrawerError.value = error?.message || '签订单位搜索失败';
    }
  } finally {
    if (requestSeq === signingCustomerSearchSeq) {
      signingCustomerLoading.value = false;
    }
  }
}

function scheduleSigningCustomerSearch(delay = 180) {
  window.clearTimeout(signingCustomerSearchTimer);
  signingCustomerSearchTimer = window.setTimeout(searchSigningCustomers, delay);
}

function openSigningCustomerPicker() {
  if (!canEditOpportunityCustomerData.value || !isEditing.value || !draft.value) return;
  closeOpportunityDetailPickers({ keep: 'signingCustomer' });
  signingCustomerSearch.value = '';
  signingCustomerOptions.value = [];
  signingCustomerFocused.value = true;
  signingCustomerActiveIndex.value = 0;
  searchSigningCustomers();
  nextTick(() => signingCustomerSearchInput.value?.focus?.());
}

function onSigningCustomerSearchInput(value) {
  signingCustomerSearch.value = value;
  signingCustomerActiveIndex.value = 0;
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

function selectSigningCustomer(customer) {
  if (!canEditOpportunityCustomerData.value || !draft.value || !customer?.id) return;
  draft.value = {
    ...draft.value,
    signingCustomerId: customer.id,
    signingCustomerName: customer.name || '',
    signingCustomerProvince: customer.province || '',
    signingCustomerCity: customer.city || '',
  };
  mergeCustomerRows([customer]);
  closeSigningCustomerPicker();
}

function clearSigningCustomer() {
  if (!canEditOpportunityCustomerData.value || !draft.value) return;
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
    if (options[signingCustomerActiveIndex.value]) {
      selectSigningCustomer(options[signingCustomerActiveIndex.value]);
    } else if (canCreateSigningCustomer.value) {
      requestCreateSigningCustomer();
    }
  } else if (event.key === 'Escape') {
    closeSigningCustomerPicker();
  }
}

function resetOppContactDrafts() {
  oppContactEditor.editingId = null;
  oppContactEditor.confirmDeleteId = null;
  oppContactEditor.newContact = null;
  Object.assign(oppContactEditor.form, { name: '', phone: '', wechat: '', position: '' });
}

function loadOppContacts(customerId, selectedText = '', options = {}) {
  const rows = (customerContacts.get(customerId) || []).map(cloneContact);
  oppContactRows.value = rows;
  oppContactOriginalIds.value = new Set(rows.map(row => row.id).filter(Boolean));
  oppContactDeleteIds.value = new Set();
  oppContactsDirty.value = false;
  const selectedName = parseSelectedContact(selectedText);
  const selected = rows.find(ct => ct.name === selectedName) || (options.defaultFirst ? rows[0] : null);
  oppContactEditor.selectedId = selected?.id || '';
  if (draft.value) draft.value.keyPerson = selected ? contactDisplay(selected) : '';
  resetOppContactDrafts();
}

async function ensureOppContacts(customerId, selectedText = '', options = {}) {
  if (!customerId) {
    loadOppContacts('', selectedText, options);
    return [];
  }
  if (customerContacts.has(customerId) || loadingContactCustomerIds.value.has(customerId)) {
    loadOppContacts(customerId, selectedText, options);
    return oppContactRows.value;
  }
  loadingContactCustomerIds.value = new Set([...loadingContactCustomerIds.value, customerId]);
  try {
    const contacts = await loadCustomerContacts(customerId);
    customerContacts.set(customerId, contacts);
    loadOppContacts(customerId, selectedText, options);
    return contacts;
  } catch (error) {
    opportunityDrawerError.value = error?.message || '联系人加载失败';
    loadOppContacts(customerId, selectedText, options);
    return [];
  } finally {
    const nextIds = new Set(loadingContactCustomerIds.value);
    nextIds.delete(customerId);
    loadingContactCustomerIds.value = nextIds;
  }
}

function selectOppCustomer(customer) {
  if (!canEditOpportunityCustomerData.value || !draft.value) return;
  mergeCustomerRows([customer]);
  const previousCustomerId = draft.value.customerId;
  const keepKeyPerson = previousCustomerId && String(previousCustomerId) === String(customer.id) ? draft.value.keyPerson : '';
  draft.value = {
    ...draft.value,
    customerId: customer.id,
    customerName: customer.name,
    customerProvince: customer.province || '',
    customerCity: customer.city || '',
    customerAddress: customer.address || '',
    customerType: customer.categoryLevel1 || '',
    customerLevel: customer.level || '',
    keyPerson: keepKeyPerson,
  };
  oppCustomerFocused.value = false;
  oppCustomerSearch.value = '';
  oppCustomerOptions.value = [];
  oppCustomerActiveIndex.value = 0;
  ensureOppContacts(customer.id, keepKeyPerson);
}

const dealerCustomerSuggestions = computed(() => {
  if (!dealerCustomerFocused.value) return [];
  const term = dealerCustomerSearch.value.trim().toLowerCase();
  return dealerCustomerOptions.value
    .filter(customer => !term || dealerMatchesSearch(customer, term))
    .slice(0, 40);
});

function closeDealerCustomerPicker() {
  dealerCustomerFocused.value = false;
  dealerCustomerSearch.value = '';
  dealerCustomerActiveIndex.value = 0;
  dealerCustomerLoading.value = false;
  window.clearTimeout(dealerCustomerSearchTimer);
}

async function searchDealerCustomers() {
  if (!dealerCustomerFocused.value) return;
  dealerCustomerLoading.value = true;
  try {
    const rows = await loadCrmDealers({ q: dealerCustomerSearch.value.trim(), limit: 60, lite: 1 });
    mergeDealerCustomerRows(rows);
  } catch (error) {
    opportunityDrawerError.value = error?.message || '经销商搜索失败';
  } finally {
    dealerCustomerLoading.value = false;
  }
}

function scheduleDealerCustomerSearch(delay = 180) {
  window.clearTimeout(dealerCustomerSearchTimer);
  dealerCustomerSearchTimer = window.setTimeout(searchDealerCustomers, delay);
}

function openDealerCustomerPicker() {
  if (!canEditOpportunityCustomerData.value || !isEditing.value || !draft.value) return;
  closeOpportunityDetailPickers({ keep: 'dealerCustomer' });
  dealerCustomerSearch.value = '';
  dealerCustomerFocused.value = true;
  dealerCustomerActiveIndex.value = 0;
  searchDealerCustomers();
}

function onDealerCustomerSearchInput(value) {
  dealerCustomerSearch.value = value;
  dealerCustomerActiveIndex.value = 0;
  scheduleDealerCustomerSearch();
}

function requestCreateDealerCustomer() {
  if (!canCreateDealerCustomer.value) return;
  const name = dealerCustomerCreateName.value;
  customerDetailTarget.value = null;
  customerCreateRequest.value = {
    name,
    type: '经销商',
    categoryLevel1Name: '经销商',
    target: 'dealer',
    at: Date.now(),
  };
  closeDealerCustomerPicker();
}

function selectDealerCustomer(customer) {
  if (!draft.value || !isDealerCustomer(customer)) return;
  draft.value = {
    ...draft.value,
    dealerCustomerId: customer.id || '',
    dealerCustomerName: customer.name || '',
    dealerCustomerProvince: customer.province || '',
    dealerCustomerCity: customer.city || '',
  };
  mergeDealerCustomerRows([customer]);
  closeDealerCustomerPicker();
}

function clearDealerCustomer() {
  if (!draft.value) return;
  draft.value = {
    ...draft.value,
    dealerCustomerId: '',
    dealerCustomerName: '',
    dealerCustomerProvince: '',
    dealerCustomerCity: '',
  };
  closeDealerCustomerPicker();
}

function onDealerCustomerKeydown(event) {
  const options = dealerCustomerSuggestions.value;
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    dealerCustomerActiveIndex.value = Math.min(dealerCustomerActiveIndex.value + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, dealerCustomerActiveIndex.value);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    dealerCustomerActiveIndex.value = Math.max(0, dealerCustomerActiveIndex.value - 1);
    keepKeyboardHighlightVisible(event, dealerCustomerActiveIndex.value);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (options[dealerCustomerActiveIndex.value]) {
      selectDealerCustomer(options[dealerCustomerActiveIndex.value]);
    } else if (canCreateDealerCustomer.value) {
      requestCreateDealerCustomer();
    }
  } else if (event.key === 'Escape') {
    closeDealerCustomerPicker();
  }
}

function openOppCustomerPicker() {
  if (!canEditOpportunityCustomerData.value) return;
  closeOpportunityDetailPickers({ keep: 'customer' });
  oppCustomerSearch.value = '';
  oppCustomerOptions.value = [];
  oppCustomerFocused.value = true;
  oppCustomerActiveIndex.value = 0;
  searchOppCustomers();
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
    if (options[oppCustomerActiveIndex.value]) {
      selectOppCustomer(options[oppCustomerActiveIndex.value]);
    } else if (canCreateOppCustomer.value) {
      requestCreateOppCustomer();
    }
  } else if (event.key === 'Escape') {
    oppCustomerFocused.value = false;
  }
}

async function selectOppContact(id) {
  if (!canEditOpportunityContacts.value) return;
  const nextId = oppContactEditor.selectedId === id ? '' : id;
  const contact = oppContactRows.value.find(ct => ct.id === nextId);
  oppContactEditor.selectedId = nextId;
  if (draft.value) draft.value.keyPerson = contact ? contactDisplay(contact) : '';
  if (!draft.value) await saveOpportunityKeyPerson();
}

function shouldIgnoreOppContactRowSelection(event) {
  const container = event.currentTarget?.closest?.('.crm-data-scroll');
  return Boolean(
    container?.dataset.dragged === 'true'
    || event.target?.closest?.('button,input,textarea,select,[data-opp-contact-action]'),
  );
}

function selectOppContactRow(event, id) {
  if (shouldIgnoreOppContactRowSelection(event)) return;
  selectOppContact(id);
}

function writeOppContacts(rows) {
  const customerId = selectedOpportunityCustomerId();
  if (!customerId) return;
  const cloned = rows.map(cloneContact);
  customerContacts.set(customerId, cloned);
  oppContactRows.value = cloned;
  oppContactsDirty.value = true;
}

function startOppContactEdit(ct) {
  if (!canEditOpportunityContacts.value) return;
  oppContactEditor.editingId = ct.id;
  oppContactEditor.confirmDeleteId = null;
  oppContactEditor.newContact = null;
  Object.assign(oppContactEditor.form, cloneContact(ct));
}

function cancelOppContactEdit() {
  oppContactEditor.editingId = null;
  oppContactEditor.confirmDeleteId = null;
}

async function saveOppContactEdit() {
  if (!canEditOpportunityContacts.value || !oppContactEditor.editingId) return;
  const rows = oppContactRows.value.map(ct => (
    ct.id === oppContactEditor.editingId ? cloneContact({ ...ct, ...oppContactEditor.form, id: ct.id }) : ct
  ));
  writeOppContacts(rows);
  const selected = rows.find(ct => ct.id === oppContactEditor.selectedId);
  if (draft.value && selected) draft.value.keyPerson = contactDisplay(selected);
  resetOppContactDrafts();
  if (!draft.value) {
    await persistOpportunityContacts();
    await saveOpportunityKeyPerson();
  }
}

function startNewOppContact() {
  if (!canEditOpportunityContacts.value || !selectedOpportunityCustomerId() || oppContactEditor.editingId || oppContactEditor.newContact) return;
  oppContactEditor.newContact = { name: '', phone: '', wechat: '', position: '' };
}

async function saveNewOppContact() {
  if (!canEditOpportunityContacts.value || !selectedOpportunityCustomerId() || !oppContactEditor.newContact?.name?.trim()) return;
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
  if (!draft.value) {
    await persistOpportunityContacts();
    await saveOpportunityKeyPerson();
  }
}

async function deleteOppContact(id) {
  if (!canEditOpportunityContacts.value) return;
  const rows = oppContactRows.value.filter(ct => ct.id !== id);
  writeOppContacts(rows);
  if (oppContactOriginalIds.value.has(id)) {
    const nextDeleteIds = new Set(oppContactDeleteIds.value);
    nextDeleteIds.add(id);
    oppContactDeleteIds.value = nextDeleteIds;
  }
  if (oppContactEditor.selectedId === id) {
    const next = rows[0];
    oppContactEditor.selectedId = next?.id || '';
    if (draft.value) draft.value.keyPerson = next ? contactDisplay(next) : '';
  }
  resetOppContactDrafts();
  if (!draft.value) {
    await persistOpportunityContacts();
    await saveOpportunityKeyPerson();
  }
}

async function persistOpportunityContacts() {
  const customerId = selectedOpportunityCustomerId();
  if (!customerId) return [];
  try {
    const savedContacts = await saveCustomerContacts(customerId, oppContactRows.value, {
      deleteIds: [...oppContactDeleteIds.value],
    });
    customerContacts.set(customerId, savedContacts);
    oppContactRows.value = savedContacts.map(cloneContact);
    oppContactOriginalIds.value = new Set(oppContactRows.value.map(row => row.id).filter(Boolean));
    oppContactDeleteIds.value = new Set();
    oppContactsDirty.value = false;
    return savedContacts;
  } catch (error) {
    opportunityDrawerError.value = error?.message || '联系人保存失败';
    ensureOppContacts(customerId, selectedOpportunityKeyPerson());
    return [];
  }
}

async function saveOpportunityKeyPerson() {
  const selected = oppContactRows.value.find(ct => ct.id === oppContactEditor.selectedId);
  const keyPerson = selected ? contactDisplay(selected) : '';
  if (draft.value) {
    draft.value.keyPerson = keyPerson;
    return;
  }
  await persistOpportunityChildren({ keyPerson });
}

function isDealerCustomer(customer) {
  return String(customer?.categoryLevel1 || customer?.type || '').trim() === '经销商';
}

function dealerMatchesSearch(customer, term) {
  if (!term) return false;
  return [customer.name, customer.categoryLevel1, customer.province, customer.city, customer.owner]
    .filter(Boolean)
    .some(value => String(value).toLowerCase().includes(term));
}

function dealerCustomerKey(customer) {
  return String(customer?.id || customer?.customerId || customer?.name || '').trim();
}

function mergeDealerCustomerRows(rows = []) {
  const map = new Map();
  [...dealerCustomerRows.value, ...rows].forEach(customer => {
    if (!isDealerCustomer(customer)) return;
    const key = dealerCustomerKey(customer);
    if (!key) return;
    map.set(key, customer);
  });
  dealerCustomerRows.value = [...map.values()];
}

const dealerCustomerOptions = computed(() => {
  const map = new Map();
  [...dealerCustomerRows.value, ...customerRows.value.filter(isDealerCustomer)].forEach(customer => {
    if (!isDealerCustomer(customer)) return;
    const key = dealerCustomerKey(customer);
    if (!key || map.has(key)) return;
    map.set(key, customer);
  });
  return [...map.values()];
});

const integratorCustomerOptions = computed(() => {
  const term = integratorPicker.search.trim().toLowerCase();
  return dealerCustomerOptions.value
    .map((customer, index) => ({ customer, index, matched: dealerMatchesSearch(customer, term) }))
    .sort((left, right) => Number(right.matched) - Number(left.matched) || left.index - right.index)
    .map(item => item.customer);
});

function openIntegratorPicker(row) {
  closeOpportunityDetailPickers({ keep: 'integrator' });
  const nextSearch = '';
  const searchUnchanged = integratorPicker.search === nextSearch;
  integratorPicker.rowId = row.id;
  integratorPicker.search = nextSearch;
  integratorPicker.activeIndex = 0;
  if (searchUnchanged) {
    scheduleIntegratorCustomerSearch(0);
  }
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

async function searchIntegratorCustomers() {
  if (!integratorPicker.rowId) return;
  integratorPicker.loading = true;
  try {
    const rows = await loadCrmDealers({
      q: integratorPicker.search.trim(),
      limit: 60,
      lite: 1,
    });
    mergeDealerCustomerRows(rows);
  } catch (error) {
    opportunityDrawerError.value = error?.message || '经销商搜索失败';
  } finally {
    integratorPicker.loading = false;
  }
}

function scheduleIntegratorCustomerSearch(delay = 180) {
  window.clearTimeout(integratorSearchTimer);
  integratorSearchTimer = window.setTimeout(searchIntegratorCustomers, delay);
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
  const totalAmount = opp.totalAmount ?? opp.amount ?? '';
  const ourAmount = opp.ourAmount ?? totalAmount ?? '';
  const projectMonth = opp.projectTime || opp.expectedCloseDate?.slice(0, 7) || '';
  return {
    id: opp.id || '',
    name: opp.name || '',
    contractNo: opp.contractNo || '',
    orderTime: opp.orderTime || '',
    probability: opp.probability === undefined || opp.probability === null ? '' : opp.probability,
    ourAmount,
    totalAmount,
    amount: totalAmount,
    projectTime: projectMonth,
    expectedCloseDate: opp.expectedCloseDate || (projectMonth ? `${projectMonth}-01` : ''),
    owner,
    dept: departmentLabelForOpportunity(opp) || primaryDepartmentNameForOwner(owner),
    participants: Array.isArray(opp.participants) ? [...opp.participants] : [],
    solutionOwnerUserId: opp.solutionOwnerUserId || '',
    solutionOwnerName: opp.solutionOwnerName || '',
    customerId: opp.customerId || '',
    customerName: opp.customerName || '',
    customerProvince: opp.customerProvince || '',
    customerCity: opp.customerCity || '',
    customerAddress: opp.customerAddress || '',
    customerType: opp.customerType || '',
    customerLevel: opp.customerLevel || '',
    signingCustomerId: opp.signingCustomerId || '',
    signingCustomerName: opp.signingCustomerName || '',
    signingCustomerProvince: opp.signingCustomerProvince || '',
    signingCustomerCity: opp.signingCustomerCity || '',
    dealerCustomerId: opp.dealerCustomerId || '',
    dealerCustomerName: opp.dealerCustomerName || '',
    dealerCustomerProvince: opp.dealerCustomerProvince || '',
    dealerCustomerCity: opp.dealerCustomerCity || '',
    stage: opp.stage || '在跟线索',
    source: opp.source || '',
    competitor: opp.competitor || '',
    lastFollowTime: opp.lastFollowTime || '',
    starred: Boolean(opp.starred),
    stageDesc: opp.stageDesc || '',
    bidTime: opp.bidTime || '',
    bidRemark: opp.bidRemark || '',
    overview: opp.overview || '',
    purchaseNeed: opp.purchaseNeed || '',
    classroomCount: opp.classroomCount || '',
    canParticipate: opp.canParticipate || '',
    cannotParticipate: opp.cannotParticipate || '',
    keyPerson: opp.keyPerson || '',
    orderType: opp.orderType || '',
    createdAt: opp.createdAt || '',
    updatedAt: opp.updatedAt || '',
  };
}

function getEffective(opp) {
  if (!opp) return {};
  return buildDraft(opp);
}

function opportunityPayloadFromOpp(opp, overrides = {}) {
  const base = buildDraft(opp || {});
  const next = { ...base, ...overrides };
  const projectTime = String(next.projectTime || '').trim();
  const ownerEmployee = findEmployeeByName(next.owner);
  const participantNames = Array.isArray(next.participants) ? [...next.participants] : [];
  return {
    id: next.id || opp?.id || '',
    name: String(next.name || '').trim(),
    contractNo: String(next.contractNo || '').trim(),
    orderTime: String(next.orderTime || '').trim(),
    customerId: next.customerId || '',
    customerName: next.customerName || '',
    customerProvince: next.customerProvince || '',
    customerCity: next.customerCity || '',
    customerAddress: next.customerAddress || '',
    customerType: next.customerType || '',
    customerLevel: next.customerLevel || '',
    signingCustomerId: next.signingCustomerId || '',
    signingCustomerName: next.signingCustomerName || '',
    signingCustomerProvince: next.signingCustomerProvince || '',
    signingCustomerCity: next.signingCustomerCity || '',
    dealerCustomerId: next.dealerCustomerId || '',
    dealerCustomerName: next.dealerCustomerName || '',
    dealerCustomerProvince: next.dealerCustomerProvince || '',
    dealerCustomerCity: next.dealerCustomerCity || '',
    stage: next.stage || '在跟线索',
    owner: next.owner || '',
    ownerUserId: ownerEmployee?.userId || opp?.ownerUserId || '',
    participants: participantNames,
    participantUserIds: participantUserIdsForNames(participantNames),
    solutionOwnerUserId: next.solutionOwnerUserId || '',
    solutionOwnerName: next.solutionOwnerName || '',
    amount: parseAmountValue(next.totalAmount || next.amount),
    probability: next.probability === '' || next.probability === null || next.probability === undefined ? '' : Number(next.probability),
    source: next.source || '',
    competitor: next.competitor || '',
    expectedCloseDate: next.expectedCloseDate || (projectTime ? `${projectTime}-01` : ''),
    lastFollowTime: next.lastFollowTime || '',
    starred: Boolean(next.starred),
    ourAmount: parseAmountValue(next.ourAmount),
    totalAmount: parseAmountValue(next.totalAmount || next.amount),
    projectTime,
    stageDesc: next.stageDesc || '',
    bidTime: next.bidTime || '',
    bidRemark: next.bidRemark || '',
    overview: next.overview || '',
    purchaseNeed: next.purchaseNeed || '',
    classroomCount: next.classroomCount || '',
    canParticipate: next.canParticipate || '',
    cannotParticipate: next.cannotParticipate || '',
    keyPerson: next.keyPerson || '',
    orderType: next.orderType || '',
  };
}

function effStage(opp) {
  return opp?.stage || '在跟线索';
}

const canChangeOpportunityStage = computed(() => canEditSelectedOpportunity.value && isEditing.value && !opportunityRecycleMode.value);

function drawerStageValue() {
  return (isEditing.value && draft.value ? draft.value.stage : '') || effStage(selectedOpp.value);
}

function shouldShowCustomerPartnerLists(stage = drawerStageValue()) {
  // 中标后的三个阶段只保留终端用户和单一经销商用户，
  // 前期维护的联系人、经销商明细、竞品明细在这里不再展示。
  return !opportunitySuccessStages.has(String(stage || '').trim());
}

function shouldShowDealerFields(stage = drawerStageValue()) {
  return opportunitySuccessStages.has(String(stage || '').trim());
}

function opportunityOurAmountLabel(stage = drawerStageValue()) {
  return opportunityContractAmountStages.has(String(stage || '').trim()) ? '我方合同金额' : '我方金额';
}

function shouldUseDealerCustomerOnCard(opp) {
  return opportunitySuccessStages.has(String(effStage(opp) || '').trim());
}

function stageLabelLines(stage) {
  const text = String(stage || '');
  if (!text) return [];
  if (text.includes('/')) return text.split('/').filter(Boolean);
  return text.match(/.{1,2}/g) || [text];
}

function isOpportunityProjectFieldsRequired(stage) {
  return opportunityProjectRequiredStages.has(String(stage || '').trim());
}

function opportunityProjectFieldHasError(key) {
  return isOpportunityProjectFieldsRequired(drawerStageValue()) && fieldErrors.value.has(key);
}

async function toggleStar(event, oppId) {
  event?.preventDefault?.();
  event?.stopPropagation?.();
  if (!isPersistedOpportunityId(oppId)) return;
  const current = opportunityRows.value.find(opp => opp.id === oppId);
  if (!current || !canEditOpportunityRecord(current)) return;
  const nextStarred = !current.starred;
  opportunityRows.value = opportunityRows.value.map(opp => opp.id === oppId ? { ...opp, starred: nextStarred } : opp);
  if (selectedOpp.value?.id === oppId) selectedOpp.value = { ...selectedOpp.value, starred: nextStarred };
  try {
    const saved = await saveOpportunityStar(oppId, nextStarred);
    if (saved?.id) syncOpportunityRow(saved);
  } catch (error) {
    opportunityRows.value = opportunityRows.value.map(opp => opp.id === oppId ? { ...opp, starred: !nextStarred } : opp);
    if (selectedOpp.value?.id === oppId) selectedOpp.value = { ...selectedOpp.value, starred: !nextStarred };
    crmError.value = error?.message || '收藏状态保存失败';
  }
}

function isOpportunityStarAction(event) {
  return Boolean(event?.target?.closest?.('[data-opp-star-button]'));
}

function shouldIgnoreOpportunityOpen(event) {
  return isOpportunityStarAction(event);
}

function handleOpportunityStarClick(event, oppId) {
  event?.preventDefault?.();
  event?.stopPropagation?.();
  toggleStar(null, oppId);
}

function updateDraft(key, value) {
  if (!draft.value) return;
  if ((key === 'owner' || key === 'dept') && !canEditSelectedOpportunityOwner.value) return;
  draft.value = { ...draft.value, [key]: value };
  if (fieldErrors.value.has(key)) {
    const next = new Set(fieldErrors.value);
    next.delete(key);
    fieldErrors.value = next;
  }
}

function parseAmountValue(value) {
  const normalized = String(value ?? '').replace(/\s+/g, '').replace(/,/g, '').trim();
  if (!normalized) return 0;
  const parsed = Number(normalized);
  return Number.isFinite(parsed) ? parsed : 0;
}

function formatAmountInput(value) {
  const raw = String(value ?? '').replace(/\s+/g, '').replace(/,/g, '').replace(/[^\d.]/g, '');
  if (!raw) return '';
  const [integerPart, ...decimalParts] = raw.split('.');
  const groupedInteger = integerPart.replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  if (!decimalParts.length) return groupedInteger;
  return `${groupedInteger}.${decimalParts.join('').slice(0, 2)}`;
}

function updateAmountDraft(key, value) {
  updateDraft(key, formatAmountInput(value));
}

function amountInputDisplay(value) {
  return formatAmountInput(value);
}

function formatAmountDetail(value) {
  const parsed = parseAmountValue(value);
  return parsed > 0 ? `¥${parsed.toFixed(2)}元` : '-';
}

function oppEditPlaceholder(key) {
  if (key === 'owner') return '请选择业务员';
  if (key === 'dept') return draft.value?.owner ? '请选择部门' : '请先选择业务员';
  if (key === 'probability') return '请选择成功率';
  if (key === 'orderType') return '请选择订单类型';
  return '请选择';
}

function oppEditSearchPlaceholder(key) {
  if (key === 'owner') return '搜索业务员';
  if (key === 'dept') return '搜索部门';
  if (key === 'probability') return '搜索成功率';
  if (key === 'orderType') return '搜索订单类型';
  return '搜索';
}

function formatProjectTime(value) {
  const text = String(value || '').trim();
  const match = text.match(/^(\d{4})-(\d{1,2})/);
  if (!match) return text || '请选择项目时间';
  return `${match[1]}年${String(match[2]).padStart(2, '0')}月`;
}

function normalizeProjectTimeValue(year, month) {
  const normalizedYear = String(year || '').padStart(4, '0');
  const normalizedMonth = String(month || '').padStart(2, '0');
  return `${normalizedYear}-${normalizedMonth}`;
}

function currentProjectTimeYear() {
  return Number(String(draft.value?.projectTime || '').slice(0, 4)) || oppProjectTimeYear.value || new Date().getFullYear();
}

function currentProjectTimeMonth() {
  const match = String(draft.value?.projectTime || '').match(/^\d{4}-(\d{1,2})/);
  return match ? String(match[1]).padStart(2, '0') : '';
}

function selectOppProjectTime(year, month) {
  if (!draft.value) return;
  const value = normalizeProjectTimeValue(year, month);
  draft.value = { ...draft.value, projectTime: value, expectedCloseDate: `${value}-01` };
  if (fieldErrors.value.has('projectTime')) {
    const next = new Set(fieldErrors.value);
    next.delete('projectTime');
    fieldErrors.value = next;
  }
  oppProjectTimeYear.value = Number(year);
  oppEditFilterOpen.value = '';
}

function setOppProjectTimeYear(year) {
  oppProjectTimeYear.value = Number(year);
}

function handleOppProjectTimeYearChange(year) {
  const nextYear = Number(year) || new Date().getFullYear();
  const month = currentProjectTimeMonth();
  oppProjectTimeYear.value = nextYear;
  if (month) {
    selectOppProjectTime(nextYear, month);
  }
}

function handleOppProjectTimeMonthChange(month) {
  const nextMonth = String(month || '').padStart(2, '0');
  if (!nextMonth || nextMonth === '00') {
    updateDraft('projectTime', '');
    updateDraft('expectedCloseDate', '');
    return;
  }
  selectOppProjectTime(currentProjectTimeYear(), nextMonth);
}

function showOpportunityRequiredToast() {
  opportunityRequiredToastOpen.value = true;
  if (opportunityRequiredToastTimer) window.clearTimeout(opportunityRequiredToastTimer);
  opportunityRequiredToastTimer = window.setTimeout(() => {
    opportunityRequiredToastOpen.value = false;
    opportunityRequiredToastTimer = null;
  }, 1000);
}

function closeOpportunityDetailPickers({ keep = '' } = {}) {
  if (keep !== 'edit') {
    oppEditFilterOpen.value = '';
  }
  if (keep !== 'participant') {
    oppParticipantPickerOpen.value = false;
    oppParticipantSearch.value = '';
    oppParticipantActiveIndex.value = 0;
  }
  if (keep !== 'customer') {
    oppCustomerFocused.value = false;
    oppCustomerSearch.value = '';
    oppCustomerActiveIndex.value = 0;
  }
  if (keep !== 'signingCustomer') {
    closeSigningCustomerPicker();
  }
  if (keep !== 'dealerCustomer') {
    closeDealerCustomerPicker();
  }
  if (keep !== 'integrator') {
    closeIntegratorPicker();
  }
}

function oppEditValue(key) {
  if (!draft.value) return '';
  return draft.value[key];
}

function oppEditLabel(key) {
  const value = oppEditValue(key);
  if (value === '' || value === null || value === undefined) return oppEditPlaceholder(key);
  const option = (oppEditOptions.value[key] || []).find(item => String(item.value) === String(value));
  return option?.label || String(value);
}

function filteredOppEditOptions(key) {
  const term = String(oppEditFilterSearch[key] || '').trim().toLowerCase();
  const options = oppEditOptions.value[key] || [];
  if (!term) return options;
  if (key === 'province') return options.filter(option => matchesRegion(term, option.value));
  return options.filter(option => String(option.label).toLowerCase().includes(term));
}

function clampOppEditActiveIndex(key) {
  const options = filteredOppEditOptions(key);
  oppEditFilterActiveIndex[key] = options.length
    ? Math.min(Math.max(oppEditFilterActiveIndex[key] || 0, 0), options.length - 1)
    : 0;
}

function toggleOppEditFilter(key, disabled = false) {
  if (disabled) return;
  const nextOpen = oppEditFilterOpen.value === key ? '' : key;
  closeOpportunityDetailPickers({ keep: 'edit' });
  oppEditFilterOpen.value = nextOpen;
  oppEditFilterSearch[key] = '';
  oppEditFilterActiveIndex[key] = 0;
}

function selectOppEditOption(key, option) {
  if (!draft.value || !option) return;
  if ((key === 'owner' || key === 'dept') && !canEditSelectedOpportunityOwner.value) return;
  updateDraft(key, option.value);
  oppEditFilterOpen.value = '';
  oppEditFilterSearch[key] = '';
  oppEditFilterActiveIndex[key] = 0;
}

function onOppEditFilterKeydown(event, key) {
  const options = filteredOppEditOptions(key);
  clampOppEditActiveIndex(key);
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    oppEditFilterActiveIndex[key] = Math.min((oppEditFilterActiveIndex[key] || 0) + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, oppEditFilterActiveIndex[key]);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    oppEditFilterActiveIndex[key] = Math.max((oppEditFilterActiveIndex[key] || 0) - 1, 0);
    keepKeyboardHighlightVisible(event, oppEditFilterActiveIndex[key]);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    selectOppEditOption(key, options[oppEditFilterActiveIndex[key] || 0]);
  } else if (event.key === 'Escape') {
    oppEditFilterOpen.value = '';
  }
}

function clampOppParticipantActiveIndex() {
  const options = oppParticipantSuggestions.value;
  oppParticipantActiveIndex.value = options.length
    ? Math.min(Math.max(oppParticipantActiveIndex.value || 0, 0), options.length - 1)
    : 0;
}

function addOppParticipant(name) {
  if (!draft.value || !name) return;
  const existing = Array.isArray(draft.value.participants) ? draft.value.participants : [];
  if (!existing.includes(name)) {
    updateDraft('participants', [...existing, name]);
  }
  oppParticipantSearch.value = '';
  oppParticipantPickerOpen.value = true;
  oppParticipantActiveIndex.value = 0;
  nextTick(() => oppParticipantSearchInput.value?.focus?.());
}

function openOppParticipantPicker() {
  closeOpportunityDetailPickers({ keep: 'participant' });
  oppParticipantPickerOpen.value = true;
}

function removeOppParticipant(name) {
  if (!draft.value || !Array.isArray(draft.value.participants)) return;
  updateDraft('participants', draft.value.participants.filter(item => item !== name));
}

function onOppParticipantSearchKeydown(event) {
  const options = oppParticipantSuggestions.value;
  clampOppParticipantActiveIndex();
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    oppParticipantActiveIndex.value = Math.min(oppParticipantActiveIndex.value + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, oppParticipantActiveIndex.value);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    oppParticipantActiveIndex.value = Math.max(oppParticipantActiveIndex.value - 1, 0);
    keepKeyboardHighlightVisible(event, oppParticipantActiveIndex.value);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (options[oppParticipantActiveIndex.value]) addOppParticipant(options[oppParticipantActiveIndex.value].name);
  } else if (event.key === 'Escape') {
    oppParticipantPickerOpen.value = false;
    oppParticipantSearchInput.value?.blur?.();
  }
}

function resetDrawerState({ closeSelected = false } = {}) {
  isEditing.value = false;
  isNew.value = false;
  draft.value = null;
  editingIntegratorId.value = null;
  editingCompetitorId.value = null;
  deleteConfirmOpen.value = false;
  closeConfirmOpen.value = false;
  closeConfirmMode.value = 'close';
  opportunityHistoryOpen.value = false;
  opportunityEditSnapshot.value = null;
  closeIntegratorPicker();
  oppEditFilterOpen.value = '';
  Object.keys(oppEditFilterSearch).forEach(key => {
    oppEditFilterSearch[key] = '';
    oppEditFilterActiveIndex[key] = 0;
  });
  oppParticipantPickerOpen.value = false;
  oppParticipantSearch.value = '';
  oppParticipantActiveIndex.value = 0;
  oppCustomerFocused.value = false;
  oppCustomerSearch.value = '';
  closeSigningCustomerPicker();
  closeDealerCustomerPicker();
  oppContactRows.value = [];
  oppContactOriginalIds.value = new Set();
  oppContactDeleteIds.value = new Set();
  oppContactsDirty.value = false;
  resetOppContactDrafts();
  opportunityDrawerError.value = '';
  fieldErrors.value = new Set();
  integratorFieldErrors.value = new Set();
  if (closeSelected) selectedOpp.value = null;
}

function seedOpportunityChildren(oppId) {
  if (!oppId) return;
  integratorsMap[oppId] = cloneRows(opportunityIntegratorRows.value.filter(row => row.opportunityId === oppId && String(row.name || '').trim()));
  competitorsMap[oppId] = cloneRows(opportunityCompetitorRows.value.filter(row => row.opportunityId === oppId && (String(row.vendor || '').trim() || String(row.detail || '').trim())));
}

function startEdit() {
  if (!canEditSelectedOpportunity.value || !selectedOpp.value || opportunityRecycleMode.value) return;
  seedOpportunityChildren(selectedOpp.value.id);
  draft.value = { ...getEffective(selectedOpp.value) };
  oppProjectTimeYear.value = currentProjectTimeYear();
  if (!draft.value.dept) {
    draft.value.dept = primaryDepartmentNameForOwner(draft.value.owner);
  }
  ensureOppContacts(draft.value.customerId, draft.value.keyPerson);
  isEditing.value = true;
  setOpportunityEditSnapshot();
}

function discardEdit() {
  const shouldClose = isNew.value;
  const current = selectedOpp.value;
  const oppId = current?.id;
  if (!shouldClose && oppId) {
    seedOpportunityChildren(oppId);
  }
  resetDrawerState({ closeSelected: shouldClose });
  if (!shouldClose && current) {
    ensureOppContacts(getEffective(current).customerId, getEffective(current).keyPerson);
  }
}

function requestCancelEdit() {
  if (hasPendingOpportunityChanges()) {
    closeConfirmMode.value = 'cancel';
    closeConfirmOpen.value = true;
    return;
  }
  discardEdit();
}

function requestCloseOpportunityDrawer() {
  if (hasPendingOpportunityChanges()) {
    closeConfirmMode.value = 'close';
    closeConfirmOpen.value = true;
    return;
  }
  resetDrawerState({ closeSelected: true });
}

function cancelCloseOpportunity() {
  closeConfirmOpen.value = false;
}

function confirmCloseOpportunity() {
  const mode = closeConfirmMode.value;
  closeConfirmOpen.value = false;
  if (mode === 'cancel') {
    discardEdit();
    return;
  }
  resetDrawerState({ closeSelected: true });
}

function opportunitySavePayload() {
  if (!selectedOpp.value || !draft.value) return null;
  const projectTime = String(draft.value.projectTime || '').trim();
  const totalAmount = parseAmountValue(draft.value.totalAmount);
  const ourAmount = parseAmountValue(draft.value.ourAmount);
  const ownerName = canEditSelectedOpportunityOwner.value ? (draft.value.owner || '') : (selectedOpp.value.owner || '');
  const ownerEmployee = findEmployeeByName(ownerName);
  const participantNames = Array.isArray(draft.value.participants) ? [...draft.value.participants] : [];
  const canEditSolutionOwner = canEditSelectedOpportunitySolutionOwner.value;
  const solutionOwnerUserId = canEditSolutionOwner
    ? String(draft.value.solutionOwnerUserId || '').trim()
    : String(selectedOpp.value.solutionOwnerUserId || '').trim();
  const solutionEmployee = solutionEmployees.value.find(employee => employee.userId === solutionOwnerUserId);
  const solutionOwnerName = solutionOwnerUserId
    ? String(solutionEmployee?.name || (canEditSolutionOwner ? draft.value.solutionOwnerName : selectedOpp.value.solutionOwnerName) || '').trim()
    : '';
  return {
    id: isNew.value ? '' : selectedOpp.value.id,
    updatedAt: isNew.value ? '' : (selectedOpp.value.updatedAt || ''),
    name: String(draft.value.name || '').trim(),
    contractNo: String(draft.value.contractNo || '').trim(),
    orderTime: String(draft.value.orderTime || '').trim(),
    customerId: draft.value.customerId || '',
    customerName: draft.value.customerName || '',
    signingCustomerId: draft.value.signingCustomerId || '',
    signingCustomerName: draft.value.signingCustomerName || '',
    signingCustomerProvince: draft.value.signingCustomerProvince || '',
    signingCustomerCity: draft.value.signingCustomerCity || '',
    dealerCustomerId: draft.value.dealerCustomerId || '',
    dealerCustomerName: draft.value.dealerCustomerName || '',
    dealerCustomerProvince: draft.value.dealerCustomerProvince || '',
    dealerCustomerCity: draft.value.dealerCustomerCity || '',
    stage: draft.value.stage || selectedOpp.value.stage || '在跟线索',
    stageReason: draft.value.stageReason || '',
    owner: ownerName,
    ownerUserId: ownerEmployee?.userId || selectedOpp.value.ownerUserId || '',
    participants: participantNames,
    participantUserIds: participantUserIdsForNames(participantNames),
    solutionOwnerUserId,
    solutionOwnerName,
    amount: totalAmount,
    probability: draft.value.probability === '' || draft.value.probability === null || draft.value.probability === undefined ? '' : Number(draft.value.probability),
    source: draft.value.source || selectedOpp.value.source || '',
    competitor: draft.value.competitor || selectedOpp.value.competitor || '',
    expectedCloseDate: projectTime ? `${projectTime}-01` : '',
    lastFollowTime: draft.value.lastFollowTime || selectedOpp.value.lastFollowTime || '',
    starred: Boolean(selectedOpp.value.starred),
    ourAmount,
    totalAmount,
    projectTime,
    stageDesc: draft.value.stageDesc || '',
    bidTime: draft.value.bidTime || '',
    bidRemark: draft.value.bidRemark || '',
    overview: draft.value.overview || '',
    purchaseNeed: draft.value.purchaseNeed || '',
    classroomCount: draft.value.classroomCount || '',
    canParticipate: draft.value.canParticipate || '',
    cannotParticipate: draft.value.cannotParticipate || '',
    keyPerson: draft.value.keyPerson || '',
    orderType: draft.value.orderType || '',
  };
}

function isBlankIntegrator(row) {
  return integratorFields.every(key => !rowText(row, key));
}

function isBlankCompetitor(row) {
  return !rowText(row, 'vendor') && !rowText(row, 'detail');
}

function displayIntegrators(id) {
  const rows = getIntegrators(id);
  return isEditing.value
    ? rows
    : rows.filter(row => !isBlankIntegrator(row) || editingIntegratorId.value === row.id);
}

function displayCompetitors(id) {
  const rows = getCompetitors(id);
  return isEditing.value
    ? rows
    : rows.filter(row => !isBlankCompetitor(row) || editingCompetitorId.value === row.id);
}

function normalizeComparableValue(value) {
  if (Array.isArray(value)) return [...value].map(item => String(item || '').trim()).filter(Boolean).sort();
  return String(value ?? '').trim();
}

function normalizeComparableRows(rows, keys) {
  return (Array.isArray(rows) ? rows : [])
    .map(row => Object.fromEntries(keys.map(key => [key, normalizeComparableValue(row?.[key])])))
    .filter(row => Object.values(row).some(Boolean))
    .sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b), 'zh-Hans-CN'));
}

function currentOpportunityEditSnapshot() {
  const oppId = selectedOpp.value?.id || '';
  return JSON.stringify({
    draft: draft.value ? {
      name: normalizeComparableValue(draft.value.name),
      contractNo: normalizeComparableValue(draft.value.contractNo),
      orderTime: normalizeComparableValue(draft.value.orderTime),
      probability: normalizeComparableValue(draft.value.probability),
      ourAmount: normalizeComparableValue(draft.value.ourAmount),
      totalAmount: normalizeComparableValue(draft.value.totalAmount),
      projectTime: normalizeComparableValue(draft.value.projectTime),
      owner: normalizeComparableValue(draft.value.owner),
      participants: normalizeComparableValue(draft.value.participants),
      solutionOwnerUserId: normalizeComparableValue(draft.value.solutionOwnerUserId),
      solutionOwnerName: normalizeComparableValue(draft.value.solutionOwnerName),
      customerId: normalizeComparableValue(draft.value.customerId),
      customerName: normalizeComparableValue(draft.value.customerName),
      signingCustomerId: normalizeComparableValue(draft.value.signingCustomerId),
      signingCustomerName: normalizeComparableValue(draft.value.signingCustomerName),
      signingCustomerProvince: normalizeComparableValue(draft.value.signingCustomerProvince),
      signingCustomerCity: normalizeComparableValue(draft.value.signingCustomerCity),
      dealerCustomerId: normalizeComparableValue(draft.value.dealerCustomerId),
      dealerCustomerName: normalizeComparableValue(draft.value.dealerCustomerName),
      dealerCustomerProvince: normalizeComparableValue(draft.value.dealerCustomerProvince),
      dealerCustomerCity: normalizeComparableValue(draft.value.dealerCustomerCity),
      stage: normalizeComparableValue(draft.value.stage),
      stageDesc: normalizeComparableValue(draft.value.stageDesc),
      bidTime: normalizeComparableValue(draft.value.bidTime),
      bidRemark: normalizeComparableValue(draft.value.bidRemark),
      overview: normalizeComparableValue(draft.value.overview),
      purchaseNeed: normalizeComparableValue(draft.value.purchaseNeed),
      classroomCount: normalizeComparableValue(draft.value.classroomCount),
      canParticipate: normalizeComparableValue(draft.value.canParticipate),
      cannotParticipate: normalizeComparableValue(draft.value.cannotParticipate),
      keyPerson: normalizeComparableValue(draft.value.keyPerson),
      orderType: normalizeComparableValue(draft.value.orderType),
    } : null,
    integrators: normalizeComparableRows(getIntegrators(oppId), integratorFields),
    competitors: normalizeComparableRows(getCompetitors(oppId), ['vendor', 'detail']),
    contactsDirty: Boolean(oppContactsDirty.value),
    contactEditor: {
      selectedId: normalizeComparableValue(oppContactEditor.selectedId),
      editingId: normalizeComparableValue(oppContactEditor.editingId),
      newContact: oppContactEditor.newContact ? {
        name: normalizeComparableValue(oppContactEditor.newContact.name),
        phone: normalizeComparableValue(oppContactEditor.newContact.phone),
        wechat: normalizeComparableValue(oppContactEditor.newContact.wechat),
        position: normalizeComparableValue(oppContactEditor.newContact.position),
      } : null,
      form: oppContactEditor.editingId ? {
        name: normalizeComparableValue(oppContactEditor.form.name),
        phone: normalizeComparableValue(oppContactEditor.form.phone),
        wechat: normalizeComparableValue(oppContactEditor.form.wechat),
        position: normalizeComparableValue(oppContactEditor.form.position),
      } : null,
    },
  });
}

function setOpportunityEditSnapshot() {
  opportunityEditSnapshot.value = currentOpportunityEditSnapshot();
}

function hasPendingOpportunityChanges() {
  if (!selectedOpp.value) return false;
  if (isEditing.value && currentOpportunityEditSnapshot() !== opportunityEditSnapshot.value) return true;
  if (oppContactEditor.newContact && [oppContactEditor.newContact.name, oppContactEditor.newContact.phone, oppContactEditor.newContact.wechat, oppContactEditor.newContact.position].some(value => String(value || '').trim())) return true;
  if (editingIntegratorId.value || editingCompetitorId.value || oppContactEditor.editingId || oppContactsDirty.value) return true;
  return false;
}

defineExpose({
  hasPendingChanges: hasPendingOpportunityChanges,
  openOpportunityDetailById,
});

function trimBlankChildRows(oppId) {
  if (!oppId) return;
  integratorsMap[oppId] = getIntegrators(oppId).filter(row => !isBlankIntegrator(row));
  competitorsMap[oppId] = getCompetitors(oppId).filter(row => !isBlankCompetitor(row));
}

function normalizeChildRows(rows, type) {
  return cloneRows(rows)
    .map((row, index) => ({
      ...row,
      id: row.id || `${type}-${Date.now()}-${index}`,
    }))
    .filter(row => type === 'integrator'
      ? !isBlankIntegrator(row)
      : String(row.vendor || '').trim() || String(row.detail || '').trim());
}

function integratorErrorKey(rowId, key) {
  return `${rowId}:${key}`;
}

function hasIntegratorFieldError(rowId, key) {
  return integratorFieldErrors.value.has(integratorErrorKey(rowId, key));
}

function clearIntegratorFieldError(rowId, key) {
  const errorKey = integratorErrorKey(rowId, key);
  if (!integratorFieldErrors.value.has(errorKey)) return;
  const next = new Set(integratorFieldErrors.value);
  next.delete(errorKey);
  integratorFieldErrors.value = next;
}

function scrollIntegratorRowIntoView(rowId) {
  nextTick(() => {
    const target = [...document.querySelectorAll('[data-integrator-row]')]
      .find(el => el.dataset.integratorRow === String(rowId));
    target?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  });
}

function focusFirstIntegratorError(oppId, errors) {
  const [firstError] = errors;
  if (!firstError) return;
  const [rowId] = String(firstError).split(':');
  editingIntegratorId.value = rowId;
  scrollIntegratorRowIntoView(rowId);
}

function validateIntegrators() {
  integratorFieldErrors.value = new Set();
  return true;
}

function validateIntegratorRow(oppId, rowId) {
  const existingErrors = new Set(integratorFieldErrors.value);
  integratorFields.forEach(key => existingErrors.delete(integratorErrorKey(rowId, key)));
  const row = getIntegrators(oppId).find(item => item.id === rowId);
  if (row && isBlankIntegrator(row)) {
    integratorFieldErrors.value = existingErrors;
    return true;
  }
  integratorFieldErrors.value = existingErrors;
  return Boolean(row);
}

function finishIntegratorEdit(oppId, rowId) {
  const row = getIntegrators(oppId).find(item => item.id === rowId);
  if (row && isBlankIntegrator(row)) {
    deleteIntegrator(oppId, rowId);
    opportunityDrawerError.value = '';
    return;
  }
  validateIntegratorRow(oppId, rowId);
  editingIntegratorId.value = null;
  closeIntegratorPicker();
  if (!isEditing.value) persistOpportunityChildren();
}

async function saveEdit() {
  if (!canEditSelectedOpportunity.value || !selectedOpp.value || !draft.value || savingOpportunity.value) return;
  const payload = opportunitySavePayload();
  if (!payload) return;
  const tempId = selectedOpp.value.id;
  trimBlankChildRows(tempId);
  if (!validateIntegrators(tempId)) {
    return;
  }
  savingOpportunity.value = true;
  opportunityDrawerError.value = '';
  try {
    const nextIntegrators = normalizeChildRows(getIntegrators(tempId), 'integrator');
    const nextCompetitors = normalizeChildRows(getCompetitors(tempId), 'competitor');
    if (draft.value.customerId && oppContactsDirty.value && canEditOpportunityCustomerData.value) {
      const savedContacts = await saveCustomerContacts(draft.value.customerId, oppContactRows.value, {
        deleteIds: [...oppContactDeleteIds.value],
      });
      customerContacts.set(draft.value.customerId, savedContacts);
      const selectedContact = savedContacts.find(contact => contact.id === oppContactEditor.selectedId);
      if (selectedContact) payload.keyPerson = contactDisplay(selectedContact);
    }
    const data = await saveOpportunity(payload, {
      integrators: nextIntegrators,
      competitors: nextCompetitors,
    });
    const saved = data.item;
    if (!saved?.id) throw new Error('商机保存失败');
    syncSelectedOpportunity(saved);
    const savedIntegrators = Array.isArray(data.integrators) ? data.integrators : nextIntegrators.map(row => ({ ...row, opportunityId: saved.id }));
    const savedCompetitors = Array.isArray(data.competitors) ? data.competitors : nextCompetitors.map(row => ({ ...row, opportunityId: saved.id }));
    opportunityIntegratorRows.value = [
      ...opportunityIntegratorRows.value.filter(row => row.opportunityId !== saved.id && row.opportunityId !== tempId),
      ...savedIntegrators,
    ];
    opportunityCompetitorRows.value = [
      ...opportunityCompetitorRows.value.filter(row => row.opportunityId !== saved.id && row.opportunityId !== tempId),
      ...savedCompetitors,
    ];
    if (tempId !== saved.id) {
      delete integratorsMap[tempId];
      delete competitorsMap[tempId];
    }
    integratorsMap[saved.id] = cloneRows(savedIntegrators);
    competitorsMap[saved.id] = cloneRows(savedCompetitors);
    isEditing.value = false;
    isNew.value = false;
    draft.value = null;
    editingIntegratorId.value = null;
    editingCompetitorId.value = null;
    closeIntegratorPicker();
    oppEditFilterOpen.value = '';
    oppParticipantPickerOpen.value = false;
    oppParticipantSearch.value = '';
    oppCustomerFocused.value = false;
    oppCustomerSearch.value = '';
    closeSigningCustomerPicker();
    closeDealerCustomerPicker();
    oppContactRows.value = [];
    oppContactOriginalIds.value = new Set();
    oppContactDeleteIds.value = new Set();
    oppContactsDirty.value = false;
    resetOppContactDrafts();
    opportunityEditSnapshot.value = null;
    closeConfirmOpen.value = false;
    fieldErrors.value = new Set();
    integratorFieldErrors.value = new Set();
    ensureOppContacts(saved.customerId, saved.keyPerson);
  } catch (error) {
    opportunityDrawerError.value = error?.message || '商机保存失败';
  } finally {
    savingOpportunity.value = false;
  }
}

async function validateAndSave() {
  if (!canEditSelectedOpportunity.value) return;
  opportunityDrawerError.value = '';
  if (!draft.value) {
    await saveEdit();
    return;
  }
  const missing = new Set();
  if (!draft.value.name?.trim()) missing.add('name');
  if (draft.value.probability === '' || draft.value.probability === undefined || draft.value.probability === null || Number.isNaN(Number(draft.value.probability))) missing.add('probability');
  if (!parseAmountValue(draft.value.ourAmount) || parseAmountValue(draft.value.ourAmount) <= 0) missing.add('ourAmount');
  if (!parseAmountValue(draft.value.totalAmount) || parseAmountValue(draft.value.totalAmount) <= 0) missing.add('totalAmount');
  if (!draft.value.projectTime?.trim()) missing.add('projectTime');
  const ownerName = canEditSelectedOpportunityOwner.value ? draft.value.owner : selectedOpp.value?.owner;
  const ownerEmployee = findEmployeeByName(ownerName);
  if (!ownerName?.trim() || (crmEmployees.value.length && !ownerEmployee)) missing.add('owner');
  if (ownerEmployee && !employeeDepartmentsByName(ownerName).length) missing.add('owner');
  if (!draft.value.customerId || !draft.value.customerName?.trim()) missing.add('customerName');
  if (!draft.value.orderType) missing.add('orderType');
  if (isOpportunityProjectFieldsRequired(draft.value.stage)) {
    if (!draft.value.purchaseNeed?.trim()) missing.add('purchaseNeed');
    if (!draft.value.classroomCount?.toString().trim()) missing.add('classroomCount');
    if (!draft.value.canParticipate?.trim()) missing.add('canParticipate');
    if (!draft.value.cannotParticipate?.trim()) missing.add('cannotParticipate');
  }
  if (draft.value.stage === '挂网投标') {
    if (!draft.value.bidTime?.trim()) missing.add('bidTime');
  }
  if (missing.size) {
    fieldErrors.value = missing;
    opportunityDrawerError.value = '请填写完整商机信息';
    showOpportunityRequiredToast();
    await nextTick();
    document.querySelector(`.crm-phone-opp-detail-sheet [data-field="${[...missing][0]}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
    return;
  }
  trimBlankChildRows(selectedOpp.value?.id);
  if (!validateIntegrators(selectedOpp.value?.id)) {
    return;
  }
  await saveEdit();
}

function startCreate() {
  if (!canCreateOpportunity.value || opportunityRecycleMode.value) return;
  closeConfirmOpen.value = false;
  closeConfirmMode.value = 'close';
  const id = `new-${Date.now()}`;
  const baseCustomer = props.customerId ? customerRows.value.find(c => c.id === props.customerId) : null;
  const currentEmployee = findCurrentEmployee();
  const defaultOwner = currentEmployee?.name || '';
  const defaultDept = filterDepartmentsByCrmScope(currentEmployee?.departments || [{ id: currentEmployee?.group, name: currentEmployee?.group }])[0]?.name || '';
  selectedOpp.value = {
    id,
    name: '',
    contractNo: '',
    orderTime: '',
    customerId: props.customerId || '',
    customerName: baseCustomer?.name || '',
    signingCustomerId: '',
    signingCustomerName: '',
    signingCustomerProvince: '',
    signingCustomerCity: '',
    dealerCustomerId: '',
    dealerCustomerName: '',
    dealerCustomerProvince: '',
    dealerCustomerCity: '',
    stage: '在跟线索',
    owner: defaultOwner,
    dept: defaultDept,
    solutionOwnerUserId: '',
    solutionOwnerName: '',
    amount: '',
    probability: '',
    expectedCloseDate: '',
    source: '',
    competitor: '',
    remark: '',
    lastFollowTime: '',
    createdAt: new Date().toISOString(),
  };
  draft.value = {
    name: '',
    contractNo: '',
    orderTime: '',
    probability: '',
    ourAmount: '',
    totalAmount: '',
    projectTime: '',
    owner: defaultOwner,
    dept: defaultDept,
    participants: [],
    solutionOwnerUserId: '',
    solutionOwnerName: '',
    customerId: baseCustomer?.id || '',
    customerName: baseCustomer?.name || '',
    customerProvince: baseCustomer?.province || '',
    customerCity: baseCustomer?.city || '',
    customerAddress: baseCustomer?.address || '',
    customerType: baseCustomer?.categoryLevel1 || '',
    customerLevel: baseCustomer?.level || '',
    signingCustomerId: '',
    signingCustomerName: '',
    signingCustomerProvince: '',
    signingCustomerCity: '',
    dealerCustomerId: '',
    dealerCustomerName: '',
    dealerCustomerProvince: '',
    dealerCustomerCity: '',
    stage: '在跟线索',
    stageDesc: '',
    bidTime: '',
    bidRemark: '',
    overview: '',
    purchaseNeed: '',
    classroomCount: '',
    canParticipate: '',
    cannotParticipate: '',
    keyPerson: '',
    orderType: '',
  };
  oppProjectTimeYear.value = Number(String(draft.value.projectTime || '').slice(0, 4)) || new Date().getFullYear();
  integratorsMap[id] = [];
  competitorsMap[id] = [];
  ensureOppContacts(draft.value.customerId, draft.value.keyPerson);
  isEditing.value = true;
  isNew.value = true;
  setOpportunityEditSnapshot();
}

function deriveOpp(opp) {
  const effective = getEffective(opp);
  const customer = getEffectiveCustomer(opp);
  const owner = effective.owner || '';
  return {
    year: (effective.projectTime || effective.expectedCloseDate || '').slice(0, 4),
    province: effective.customerProvince || customer?.province || '',
    dept: departmentLabelForOpportunity(effective) || primaryDepartmentNameForOwner(owner),
    owner,
    orderType: effective.orderType || '产品销售',
  };
}

const allOpportunities = computed(() => opportunityRows.value.filter(opp => !props.customerId || opp.customerId === props.customerId));

function matches(opp, skip) {
  const d = deriveOpp(opp);
  if (skip !== 'year' && yearFilter.value && d.year !== yearFilter.value) return false;
  if (skip !== 'province' && provinceFilter.value && d.province !== provinceFilter.value) return false;
  if (skip !== 'dept' && deptFilter.value && !departmentNamesForOpportunity(opp).includes(deptFilter.value)) return false;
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
const crmEnabledEmployees = computed(() => crmEmployees.value.filter(employee => filterDepartmentsByCrmScope(employee.departments || []).length));
const editableOwnerRecords = computed(() => {
  const source = crmEnabledEmployees.value.length ? crmEnabledEmployees.value : fallbackOwnerRecords.value;
  const allowed = new Set(crmEditableOwnerNames.value);
  if (!allowed.size) return source;
  return source.filter(employee => allowed.has(employee.name));
});
const ownerEditOptions = computed(() => editableOwnerRecords.value.map(employee => ({ value: employee.name, label: employee.name })));
const draftDepartmentOptions = computed(() => {
  const owner = String(draft.value?.owner || '').trim();
  const departments = employeeDepartmentsByName(owner);
  if (departments.length) {
    return departments.map(department => ({ value: department.name, label: department.name }));
  }
  if (!crmEmployees.value.length && draft.value?.dept) {
    return [{ value: draft.value.dept, label: draft.value.dept }];
  }
  return [];
});
const oppProbabilityOptions = computed(() => [0, 20, 40, 60, 80, 100].map(value => ({ value, label: `${value}%` })));
const oppOrderTypeOptions = computed(() => ['产品销售', '项目销售'].map(value => ({ value, label: value })));
const oppProjectTimeYears = computed(() => {
  const current = new Date().getFullYear();
  const selected = Number(String(draft.value?.projectTime || '').slice(0, 4)) || current;
  const values = new Set([selected]);
  for (let year = current - 1; year <= current + 5; year += 1) values.add(year);
  return Array.from(values).sort((a, b) => a - b);
});
const oppProjectTimeMonths = Array.from({ length: 12 }, (_, index) => {
  const value = String(index + 1).padStart(2, '0');
  return { value, label: `${index + 1}月` };
});
const STAGE_INITIAL_RENDER_LIMIT = 20;
const STAGE_RENDER_STEP = 10;
const STAGE_LOAD_AHEAD = 5;
const STAGE_CARD_ESTIMATED_HEIGHT = 132;
const oppEditOptions = computed(() => ({
  owner: ownerEditOptions.value,
  dept: draftDepartmentOptions.value,
  probability: oppProbabilityOptions.value,
  orderType: oppOrderTypeOptions.value,
}));
const oppParticipantSuggestions = computed(() => {
  const selected = new Set(Array.isArray(draft.value?.participants) ? draft.value.participants : []);
  const query = oppParticipantSearch.value.trim().toLowerCase();
  return editableOwnerRecords.value.filter(employee => {
    if (!employee.name || selected.has(employee.name)) return false;
    if (!query) return true;
    return [
      employee.name,
      employee.rawName,
      employee.group,
      ...(Array.isArray(employee.departments) ? employee.departments.map(department => department.name) : []),
    ].filter(Boolean).some(value => String(value).toLowerCase().includes(query));
  });
});
const years = computed(() => uniq(allOpportunities.value.filter(o => matches(o, 'year')).map(o => deriveOpp(o).year)).sort().reverse());
const provinceOptions = computed(() => regionDirectory.items.map(row => row.name));
const deptOptions = computed(() => sortDepartmentNamesByOrder(uniq(allOpportunities.value.filter(o => matches(o, 'dept')).flatMap(departmentNamesForOpportunity)), crmDepartmentOrderMap.value));
const ownerOptions = computed(() => {
  const existingOwners = uniq(allOpportunities.value.filter(o => matches(o, 'owner')).map(o => deriveOpp(o).owner));
  const mappedOwners = crmEmployees.value.length ? crmEnabledEmployees.value.map(employee => employee.name) : [];
  return sortOwnerNamesByDepartmentOrder([...mappedOwners, ...existingOwners], allOpportunities.value);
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
  if (filterStarred.value && !opp.starred) return false;
  const effective = getEffective(opp);
  if (search.value && !effective.name.includes(search.value) && !opportunityCustomerSearchText(opp).includes(search.value)) return false;
  const d = deriveOpp(opp);
  if (yearFilter.value && d.year !== yearFilter.value) return false;
  if (provinceFilter.value && d.province !== provinceFilter.value) return false;
  if (deptFilter.value && !departmentNamesForOpportunity(opp).includes(deptFilter.value)) return false;
  if (ownerFilter.value && d.owner !== ownerFilter.value) return false;
  if (orderTypeFilter.value && d.orderType !== orderTypeFilter.value) return false;
  return true;
}));

const oppListSource = computed(() => opportunityRecycleMode.value ? deletedOpportunityRows.value : allOpportunities.value);
const opportunityRecycleButtonClass = computed(() => [
  'crm-phone-opp-reset-btn',
  opportunityRecycleMode.value ? 'is-recycle-active' : '',
]);

const oppListBase = computed(() => oppListSource.value.map(opp => {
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
  customer: uniq(oppListBase.value.map(row => row.effective.customerName || row.opp.customerName)).map(value => {
    const row = oppListBase.value.find(item => (item.effective.customerName || item.opp.customerName) === value);
    return { value, label: opportunityCustomerDisplayName(row?.opp) || value };
  }),
  stage: stageOrder.map(value => ({ value, label: value })),
  year: uniq(oppListBase.value.map(row => row.derived.year)).sort().reverse().map(value => ({ value, label: value })),
  province: regionOptions(),
  dept: sortDepartmentNamesByOrder(uniq(oppListBase.value.flatMap(row => departmentNamesForOpportunity(row.opp))), crmDepartmentOrderMap.value).map(value => ({ value, label: value })),
  owner: sortOwnerNamesByDepartmentOrder(oppListBase.value.map(row => row.derived.owner), oppListBase.value.map(row => row.opp)).map(value => ({ value, label: value })),
  orderType: uniq(oppListBase.value.map(row => row.derived.orderType)).map(value => ({ value, label: value })),
}));

const oppListFiltered = computed(() => oppListBase.value.filter(row => {
  if (oppListFilters.name && row.effective.name !== oppListFilters.name) return false;
  if (oppListFilters.customer && (row.effective.customerName || row.opp.customerName) !== oppListFilters.customer) return false;
  if (oppListFilters.stage && row.stage !== oppListFilters.stage) return false;
  if (oppListFilters.year && row.derived.year !== oppListFilters.year) return false;
  if (oppListFilters.province && row.derived.province !== oppListFilters.province) return false;
  if (oppListFilters.dept && !departmentNamesForOpportunity(row.opp).includes(oppListFilters.dept)) return false;
  if (oppListFilters.owner && row.derived.owner !== oppListFilters.owner) return false;
  if (oppListFilters.orderType && row.derived.orderType !== oppListFilters.orderType) return false;
  return true;
}));

const oppListTotalPages = computed(() => Math.max(1, Math.ceil(oppListFiltered.value.length / 20)));
const oppListSafePage = computed(() => Math.min(oppListPage.value, oppListTotalPages.value));
const oppListPaged = computed(() => oppListFiltered.value.slice((oppListSafePage.value - 1) * 20, oppListSafePage.value * 20));
const oppListActiveFilterCount = computed(() => Object.values(oppListFilters).filter(Boolean).length);
const grouped = computed(() => stageOrder.map(stage => {
  const items = filtered.value.filter(opp => effStage(opp) === stage);
  const limit = stageRenderLimits[stage] || STAGE_INITIAL_RENDER_LIMIT;
  return {
    stage,
    style: stageStyles[stage],
    items,
    visibleItems: items.slice(0, limit),
    visibleCount: Math.min(limit, items.length),
    hasMore: items.length > limit,
  };
}));

const statsData = computed(() => stageOrder.filter(stage => stage !== '失败/放弃').map(stage => {
  const items = filtered.value.filter(opp => effStage(opp) === stage);
  const ourAmount = items.reduce((sum, opp) => sum + getEffective(opp).ourAmount, 0);
  const weighted = items.reduce((sum, opp) => sum + getEffective(opp).ourAmount * (getEffective(opp).probability / 100), 0);
  return { stage, ourAmount, weighted };
}));

const selectedStats = computed(() => statsData.value.filter(item => selectedStatsStages.value.has(item.stage)));
const totalOurAmount = computed(() => selectedStats.value.reduce((sum, item) => sum + item.ourAmount, 0));
const totalWeighted = computed(() => selectedStats.value.reduce((sum, item) => sum + item.weighted, 0));
const boardStageCards = computed(() => grouped.value.map(group => {
  const our = group.items.reduce((sum, opp) => sum + (getEffective(opp).ourAmount || 0), 0);
  const weighted = group.items.reduce((sum, opp) => sum + (getEffective(opp).ourAmount || 0) * ((getEffective(opp).probability || 0) / 100), 0);
  return {
    ...group,
    our,
    weighted,
    previewItems: group.items.slice(0, 3),
  };
}));
const selectedBoardStageGroup = computed(() => (
  boardStageCards.value.find(group => group.stage === selectedBoardStage.value) || boardStageCards.value[0] || null
));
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

watch(filtered, () => {
  resetStageRenderLimits();
}, { immediate: true });

watch(boardStageCards, groups => {
  if (!groups.length) {
    selectedBoardStage.value = stageOrder[0];
    return;
  }
  if (!groups.some(group => group.stage === selectedBoardStage.value)) {
    selectedBoardStage.value = groups[0].stage;
  }
}, { immediate: true });

watch(() => draft.value?.owner, owner => {
  if (!draft.value) return;
  if (!crmEmployees.value.length) return;
  const departments = employeeDepartmentsByName(owner);
  updateDraft('dept', departments.map(department => department.name).filter(Boolean).join(' / '));
});

watch(crmEmployees, () => {
  if (!isNew.value || !draft.value || draft.value.owner) return;
  const currentEmployee = findCurrentEmployee();
  if (!currentEmployee) return;
  updateDraft('owner', currentEmployee.name);
  updateDraft('dept', filterDepartmentsByCrmScope(currentEmployee.departments || [{ id: currentEmployee.group, name: currentEmployee.group }])[0]?.name || '');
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
  viewFiltersOpen.value = false;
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

function viewFilterValue(key) {
  if (key === 'year') return yearFilter.value;
  if (key === 'province') return provinceFilter.value;
  if (key === 'dept') return deptFilter.value;
  if (key === 'owner') return ownerFilter.value;
  if (key === 'orderType') return orderTypeFilter.value;
  return '';
}

function viewFilterOptions(key) {
  if (key === 'year') return yearFilterOptions.value;
  if (key === 'province') return provinceFilterOptions.value;
  if (key === 'dept') return deptFilterOptions.value;
  if (key === 'owner') return ownerFilterOptions.value;
  if (key === 'orderType') return orderTypeFilterOptions.value;
  return [];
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
}

function toggleViewFiltersOpen() {
  viewFiltersOpen.value = !viewFiltersOpen.value;
  if (!viewFiltersOpen.value) viewFilterOpen.value = '';
  statsOpen.value = false;
}

function toggleStatsOpen() {
  statsOpen.value = !statsOpen.value;
  if (statsOpen.value) {
    viewFiltersOpen.value = false;
    viewFilterOpen.value = '';
  }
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
  oppListFiltersOpen.value = false;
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
  }
}

function toggleOppListFiltersOpen() {
  oppListFiltersOpen.value = !oppListFiltersOpen.value;
  if (!oppListFiltersOpen.value) oppFilterOpen.value = '';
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
  if (shouldIgnoreOpportunityOpen(event)) return;
  const container = event.currentTarget.closest('.crm-opp-list-scroll');
  if (container?.dataset.dragged === 'true' || oppListDragged.value) {
    if (container) container.dataset.dragged = 'false';
    oppListDragged.value = false;
    return;
  }
  seedOpportunityChildren(row.opp.id);
  selectedOpp.value = row.opp;
  ensureOppContacts(getEffective(row.opp).customerId, getEffective(row.opp).keyPerson);
  isEditing.value = false;
  draft.value = null;
  isNew.value = false;
  deleteConfirmOpen.value = false;
  closeConfirmOpen.value = false;
  opportunityEditSnapshot.value = null;
}

function openOpportunityFromCard(event, opp) {
  if (shouldIgnoreOpportunityOpen(event)) return;
  openOpportunity(opp);
}

function openOpportunity(opp) {
  seedOpportunityChildren(opp.id);
  selectedOpp.value = opp;
  ensureOppContacts(getEffective(opp).customerId, getEffective(opp).keyPerson);
  isEditing.value = false;
  draft.value = null;
  isNew.value = false;
  deleteConfirmOpen.value = false;
  closeConfirmOpen.value = false;
  opportunityEditSnapshot.value = null;
}

async function openOpportunityDetailById(opportunityId) {
  const id = String(opportunityId || '').trim();
  if (!id || !isPersistedOpportunityId(id)) return;
  crmError.value = '';
  try {
    const data = await loadOpportunity(id);
    const fresh = data?.item;
    if (!fresh?.id) return;
    opportunityIntegratorRows.value = [
      ...opportunityIntegratorRows.value.filter(row => row.opportunityId !== fresh.id),
      ...(Array.isArray(data.integrators) ? data.integrators : []),
    ];
    opportunityCompetitorRows.value = [
      ...opportunityCompetitorRows.value.filter(row => row.opportunityId !== fresh.id),
      ...(Array.isArray(data.competitors) ? data.competitors : []),
    ];
    syncOpportunityRow(fresh);
    openOpportunity(fresh);
  } catch (error) {
    crmError.value = error?.message || '商机详情加载失败';
  }
}

let openedInitialOpportunityId = '';
watch(() => String(props.initialOpportunityId || '').trim(), (opportunityId) => {
  if (!opportunityId || opportunityId === openedInitialOpportunityId) return;
  openedInitialOpportunityId = opportunityId;
  openOpportunityDetailById(opportunityId);
}, { immediate: true });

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

function opportunityTimestamp(opp) {
  const source = opp?.updatedAt || opp?.lastFollowTime || opp?.createdAt || opp?.expectedCloseDate || '';
  const time = new Date(String(source).replace(' ', 'T')).getTime();
  return Number.isFinite(time) ? time : 0;
}

function formatOpportunityDate(time) {
  if (!time) return '-';
  const date = new Date(time);
  if (Number.isNaN(date.getTime())) return '-';
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

function stageDeltaSign(stage) {
  return stage === '失败/放弃' ? -1 : 1;
}

function rowNumbers(total, page) {
  if (total <= 7) return Array.from({ length: total }, (_, index) => index + 1);
  if (page <= 4) return [1, 2, 3, 4, 5, '...', total];
  if (page >= total - 3) return [1, '...', total - 4, total - 3, total - 2, total - 1, total];
  return [1, '...', page - 1, page, page + 1, '...', total];
}

function isRecent(opp) {
  const time = opportunityTimestamp(opp);
  return Number.isFinite(time) && Date.now() - time <= 14 * 24 * 60 * 60 * 1000;
}

function stageRenderLimit(stage) {
  return stageRenderLimits[stage] || STAGE_INITIAL_RENDER_LIMIT;
}

function resetStageRenderLimits() {
  stageOrder.forEach(stage => {
    stageRenderLimits[stage] = STAGE_INITIAL_RENDER_LIMIT;
  });
}

function extendStageRenderLimit(stage, total) {
  const current = stageRenderLimit(stage);
  if (current >= total) return;
  stageRenderLimits[stage] = Math.min(total, current + STAGE_RENDER_STEP);
}

function maybeExtendStageByIndex(stage, index, total) {
  const current = stageRenderLimit(stage);
  if (current >= total) return;
  if (index >= Math.max(0, current - STAGE_LOAD_AHEAD)) {
    extendStageRenderLimit(stage, total);
  }
}

function handleStageListScroll(event, stage, total) {
  const el = event.currentTarget;
  if (!el) return;
  const remaining = el.scrollHeight - el.scrollTop - el.clientHeight;
  if (remaining <= STAGE_LOAD_AHEAD * STAGE_CARD_ESTIMATED_HEIGHT) {
    extendStageRenderLimit(stage, total);
  }
}

function changeStage(stage) {
  if (!canChangeOpportunityStage.value) return;
  if (stage === drawerStageValue()) return;
  if (stage === '失败/放弃') {
    pendingStage.value = stage;
    stageReason.value = '';
    return;
  }
  applyStageChange(stage);
}

async function applyStageChange(stage, reason = '') {
  if (!selectedOpp.value || !draft.value || !stage || !canChangeOpportunityStage.value) return;
  const currentStage = drawerStageValue();
  if (stage === currentStage) return;
  if (stage === '失败/放弃') {
    failStageOverrides[selectedOpp.value.id] = currentStage;
  }
  draft.value = {
    ...draft.value,
    stage,
    stageReason: String(reason || '').trim(),
    ...(stage === '失败/放弃' && !String(draft.value.failureReason || '').trim()
      ? { failureReason: String(reason || '').trim() }
      : {}),
  };
  pendingStage.value = null;
  stageReason.value = '';
  scrollDrawerStageIntoView(stage);
}

async function confirmStageChange() {
  const reason = stageReason.value.trim();
  if (!pendingStage.value || (pendingStage.value === '失败/放弃' && !reason)) return;
  await applyStageChange(pendingStage.value, reason);
}

function closeStageModal() {
  pendingStage.value = null;
  stageReason.value = '';
}

function closeOpportunityDrawer() {
  requestCloseOpportunityDrawer();
}

function handleMobileBackRequest(event) {
  if (customerDetailTarget.value) {
    return;
  }
  if (deltaDrawerStage.value) {
    deltaDrawerStage.value = null;
    markMobileBackHandled(event);
    return;
  }
  if (opportunityHistoryOpen.value) {
    opportunityHistoryOpen.value = false;
    markMobileBackHandled(event);
    return;
  }
  if (closeConfirmOpen.value) {
    cancelCloseOpportunity();
    markMobileBackHandled(event);
    return;
  }
  if (pendingStage.value) {
    closeStageModal();
    markMobileBackHandled(event);
    return;
  }
  if (integratorPicker.rowId) {
    closeIntegratorPicker();
    markMobileBackHandled(event);
    return;
  }
  if (signingCustomerFocused.value) {
    closeSigningCustomerPicker();
    markMobileBackHandled(event);
    return;
  }
  if (oppCustomerFocused.value) {
    oppCustomerFocused.value = false;
    oppCustomerSearch.value = '';
    markMobileBackHandled(event);
    return;
  }
  if (editingIntegratorId.value || editingCompetitorId.value || oppContactEditor.editingId || oppContactEditor.newContact || oppContactEditor.confirmDeleteId) {
    editingIntegratorId.value = null;
    editingCompetitorId.value = null;
    resetOppContactDrafts();
    markMobileBackHandled(event);
    return;
  }
  if (selectedOpp.value) {
    closeOpportunityDrawer();
    markMobileBackHandled(event);
    return;
  }
  if (viewFiltersOpen.value || oppListFiltersOpen.value || viewFilterOpen.value || oppFilterOpen.value) {
    viewFiltersOpen.value = false;
    oppListFiltersOpen.value = false;
    viewFilterOpen.value = '';
    oppFilterOpen.value = '';
    markMobileBackHandled(event);
    return;
  }
  if (statsOpen.value) {
    statsOpen.value = false;
    markMobileBackHandled(event);
    return;
  }
}

function updateIntegrator(oppId, rowId, key, value) {
  clearIntegratorFieldError(rowId, key);
  integratorsMap[oppId] = getIntegrators(oppId).map(row => row.id === rowId ? { ...row, [key]: value } : row);
}

function addIntegrator(oppId) {
  if (!canEditOpportunityChildren.value) return;
  if (integratorEditing.value) return;
  const id = `p${Date.now()}`;
  integratorsMap[oppId] = [...getIntegrators(oppId), { id, name: '', ability: '', accept: '', vote: '' }];
  opportunityDrawerError.value = '';
  editingIntegratorId.value = id;
}

async function deleteIntegrator(oppId, rowId) {
  if (!canEditOpportunityChildren.value) return;
  integratorsMap[oppId] = getIntegrators(oppId).filter(row => row.id !== rowId);
  const nextErrors = new Set(integratorFieldErrors.value);
  integratorFields.forEach(key => nextErrors.delete(integratorErrorKey(rowId, key)));
  integratorFieldErrors.value = nextErrors;
  editingIntegratorId.value = null;
  closeIntegratorPicker();
  if (!isEditing.value) await persistOpportunityChildren();
}

function updateCompetitor(oppId, rowId, key, value) {
  competitorsMap[oppId] = getCompetitors(oppId).map(row => row.id === rowId ? { ...row, [key]: value } : row);
}

function addCompetitor(oppId) {
  if (!canEditOpportunityChildren.value) return;
  if (competitorEditing.value) return;
  const id = `c${Date.now()}`;
  competitorsMap[oppId] = [...getCompetitors(oppId), { id, vendor: '', detail: '' }];
  editingCompetitorId.value = id;
}

async function finishCompetitorEdit() {
  editingCompetitorId.value = null;
  if (!isEditing.value) await persistOpportunityChildren();
}

async function deleteCompetitor(oppId, rowId) {
  if (!canEditOpportunityChildren.value) return;
  competitorsMap[oppId] = getCompetitors(oppId).filter(row => row.id !== rowId);
  editingCompetitorId.value = null;
  if (!isEditing.value) await persistOpportunityChildren();
}

async function confirmDeleteOpportunity() {
  const oppId = selectedOpp.value?.id;
  if (!canDeleteSelectedOpportunity.value || !isPersistedOpportunityId(oppId) || deletingOpportunity.value) return;
  deletingOpportunity.value = true;
  opportunityDrawerError.value = '';
  try {
    const data = await deleteOpportunity(oppId);
    const deleted = data?.item || selectedOpp.value;
    opportunityRows.value = opportunityRows.value.filter(opp => opp.id !== oppId);
    deletedOpportunityRows.value = [deleted, ...deletedOpportunityRows.value.filter(opp => opp.id !== oppId)];
    resetDrawerState({ closeSelected: true });
  } catch (error) {
    opportunityDrawerError.value = error?.message || '商机删除失败';
  } finally {
    deletingOpportunity.value = false;
  }
}

async function restoreDeletedOpportunity(opp) {
  const oppId = opp?.id;
  if (solutionOnlyMode.value || !canEditOpportunityRecord(opp) || !oppId || restoringOpportunityId.value) return;
  restoringOpportunityId.value = oppId;
  opportunityRecycleError.value = '';
  try {
    const data = await restoreOpportunity(oppId);
    const restored = data?.item;
    deletedOpportunityRows.value = deletedOpportunityRows.value.filter(item => item.id !== oppId);
    if (restored && !opportunityRows.value.some(item => item.id === restored.id)) {
      opportunityRows.value = [restored, ...opportunityRows.value];
    }
    const savedIntegrators = Array.isArray(data?.integrators) ? data.integrators : [];
    const savedCompetitors = Array.isArray(data?.competitors) ? data.competitors : [];
    opportunityIntegratorRows.value = [
      ...opportunityIntegratorRows.value.filter(row => row.opportunityId !== oppId),
      ...savedIntegrators,
    ];
    opportunityCompetitorRows.value = [
      ...opportunityCompetitorRows.value.filter(row => row.opportunityId !== oppId),
      ...savedCompetitors,
    ];
    integratorsMap[oppId] = cloneRows(savedIntegrators);
    competitorsMap[oppId] = cloneRows(savedCompetitors);
    if (selectedOpp.value?.id === oppId) {
      resetDrawerState({ closeSelected: true });
    }
  } catch (error) {
    opportunityRecycleError.value = error?.message || '商机恢复失败';
  } finally {
    restoringOpportunityId.value = '';
  }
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
    const top = el.offsetTop - container.offsetTop - 8;
    container.scrollTo({ top: Math.max(0, top), behavior: 'smooth' });
  });
}

function selectBoardStage(stage) {
  selectedBoardStage.value = stage;
  nextTick(() => {
    scrollRef.value?.scrollTo?.({ top: 0, behavior: 'smooth' });
  });
}

function scrollBoardStage(stage) {
  selectBoardStage(stage);
}

function openStageDelta(stage) {
  selectedBoardStage.value = stage;
  deltaDrawerStage.value = stage;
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
  if (viewFiltersOpen.value) {
    viewFiltersOpen.value = false;
    viewFilterOpen.value = '';
  }
}

function handleOutsideStats(event) {
  if (signingCustomerFocused.value && !event.target.closest?.('[data-signing-customer-picker]')) {
    closeSigningCustomerPicker();
  }
  if (event.target.closest?.('.crm-phone-opp-filter-toggle')) {
    return;
  }
  if (statsOpen.value && statsRef.value && !statsRef.value.contains(event.target)) {
    statsOpen.value = false;
  }
  if (viewFiltersOpen.value && !event.target.closest?.('.crm-phone-opp-filter-panel')) {
    viewFiltersOpen.value = false;
    viewFilterOpen.value = '';
  }
  if (oppListFiltersOpen.value && !event.target.closest?.('.crm-phone-opp-filter-panel')) {
    oppListFiltersOpen.value = false;
    oppFilterOpen.value = '';
  }
  if (viewFilterOpen.value && !event.target.closest?.('.crm-view-filter')) {
    viewFilterOpen.value = '';
  }
  if (oppFilterOpen.value && !event.target.closest?.('.crm-opp-filter')) {
    oppFilterOpen.value = '';
  }
  if (oppEditFilterOpen.value && !event.target.closest?.('.crm-opp-edit-filter')) {
    oppEditFilterOpen.value = '';
  }
  if (oppParticipantPickerOpen.value && oppParticipantPickerRef.value && !oppParticipantPickerRef.value.contains(event.target)) {
    oppParticipantPickerOpen.value = false;
    oppParticipantSearch.value = '';
    oppParticipantActiveIndex.value = 0;
  }
}

function handleGlobalFilterDismiss() {
  statsOpen.value = false;
  viewFiltersOpen.value = false;
  oppListFiltersOpen.value = false;
  viewFilterOpen.value = '';
  oppFilterOpen.value = '';
  oppEditFilterOpen.value = '';
  oppParticipantPickerOpen.value = false;
  oppParticipantSearch.value = '';
  oppParticipantActiveIndex.value = 0;
  oppCustomerFocused.value = false;
  oppCustomerSearch.value = '';
  oppCustomerActiveIndex.value = 0;
  closeSigningCustomerPicker();
  closeIntegratorPicker();
}

onMounted(() => {
  document.addEventListener('mousedown', handleOutsideStats);
  window.addEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  window.addEventListener(MOBILE_BACK_REQUEST_EVENT, handleMobileBackRequest, true);
});
onBeforeUnmount(() => {
  window.clearTimeout(oppCustomerSearchTimer);
  window.clearTimeout(signingCustomerSearchTimer);
  window.clearTimeout(integratorSearchTimer);
  if (opportunityRequiredToastTimer) window.clearTimeout(opportunityRequiredToastTimer);
  document.removeEventListener('mousedown', handleOutsideStats);
  window.removeEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  window.removeEventListener(MOBILE_BACK_REQUEST_EVENT, handleMobileBackRequest, true);
});

watch(selectedOpp, opp => {
  if (opp) scrollDrawerStageIntoView(effStage(opp));
});

const stageRecentDelta = computed(() => {
  const cutoff = Date.now() - 7 * 24 * 60 * 60 * 1000;
  return Object.fromEntries(stageOrder.map(stage => {
    const amount = allOpportunities.value
      .filter(opp => effStage(opp) === stage && opportunityTimestamp(opp) >= cutoff)
      .reduce((sum, opp) => sum + Number(getEffective(opp).ourAmount || 0), 0);
    return [stage, (amount / 10000) * stageDeltaSign(stage)];
  }));
});

const deltaChanges = computed(() => {
  const stage = deltaDrawerStage.value;
  if (!stage) return [];
  const cutoff = Date.now() - 7 * 24 * 60 * 60 * 1000;
  const sign = stageDeltaSign(stage);
  return allOpportunities.value
    .filter(opp => effStage(opp) === stage)
    .map(opp => ({ opp, time: opportunityTimestamp(opp) }))
    .filter(row => row.time >= cutoff)
    .sort((a, b) => b.time - a.time)
    .slice(0, 50)
    .map(({ opp, time }) => {
      const effective = getEffective(opp);
      const wan = (Number(effective.ourAmount || 0) / 10000) * sign;
      return {
        date: formatOpportunityDate(time),
        name: effective.name || effective.customerName || '未命名商机',
        text: `${effStage(opp)} · ${opportunityCustomerDisplayName(opp) || '-'}`,
        diff: `${wan >= 0 ? '+' : ''}${wan.toFixed(1)}万`,
        diffValue: wan,
        owner: effective.owner || '-',
      };
    });
});

const deltaDateGroups = computed(() => {
  const groups = {};
  deltaChanges.value.forEach(item => {
    if (!groups[item.date]) groups[item.date] = { totalDiff: 0, items: [] };
    const val = Number(item.diffValue || 0);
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
  window.clearTimeout(oppCustomerSearchTimer);
  oppCustomerSearchTimer = window.setTimeout(searchOppCustomers, 180);
});

watch(signingCustomerSearch, () => {
  signingCustomerActiveIndex.value = 0;
  resetKeyboardMenuScroll();
  scheduleSigningCustomerSearch();
});

watch(() => integratorPicker.search, () => {
  integratorPicker.activeIndex = 0;
  resetKeyboardMenuScroll();
  scheduleIntegratorCustomerSearch();
});
</script>

<template>
  <div class="flex h-full min-h-0 flex-col space-y-2 overflow-hidden">
    <div v-if="crmError" class="mx-2 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600">
      {{ crmError }}
    </div>
    <div v-if="subPage !== 'crm-opportunity-list'" class="crm-phone-opp-page">
      <div class="crm-phone-opp-toolbar">
        <div class="crm-phone-opp-actions">
          <div class="crm-phone-opp-search" :class="{ 'is-active': search }">
            <Search class="h-4 w-4 shrink-0" />
            <input v-model.trim="search" inputmode="search" placeholder="搜索商机或客户" />
            <button v-if="search" type="button" @click="search = ''">
              <X class="h-4 w-4" />
            </button>
          </div>
          <button type="button" class="crm-phone-opp-icon-btn" :class="{ 'is-starred': filterStarred }" @click="filterStarred = !filterStarred">
            <Star class="h-4 w-4" />
          </button>
          <div ref="statsRef" data-crm-filter-surface class="shrink-0">
            <button type="button" class="crm-phone-opp-icon-btn" :class="{ 'is-active': statsOpen }" @click="toggleStatsOpen">
              <BarChart3 class="h-4 w-4" />
            </button>
            <div v-if="statsOpen" class="crm-phone-opp-stats-popover">
              <div class="crm-phone-opp-popover-head">
                <div>
                  <span>金额统计</span>
                  <small>点击阶段参与合计</small>
                </div>
                <button type="button" @click="statsOpen = false"><X class="h-4 w-4" /></button>
              </div>
              <div class="crm-phone-opp-stats-table-head">
                <span>阶段</span>
                <span>我方金额</span>
                <span>权重金额</span>
              </div>
              <div class="crm-phone-opp-stats-list">
                <button
                  v-for="item in statsData"
                  :key="item.stage"
                  type="button"
                  class="crm-phone-opp-stats-item"
                  :class="{ 'is-muted': !selectedStatsStages.has(item.stage) }"
                  @click="toggleStatsStage(item.stage)"
                >
                  <span class="crm-phone-opp-stats-stage">
                    <span class="crm-phone-opp-check" :class="{ 'is-checked': selectedStatsStages.has(item.stage) }">
                      <Check v-if="selectedStatsStages.has(item.stage)" class="h-3 w-3" />
                    </span>
                    <span class="truncate">{{ item.stage }}</span>
                  </span>
                  <span class="crm-phone-opp-stats-amount text-blue-600">{{ (item.ourAmount / 10000).toFixed(1) }}万</span>
                  <span class="crm-phone-opp-stats-amount text-emerald-600">{{ (item.weighted / 10000).toFixed(1) }}万</span>
                </button>
              </div>
              <div class="crm-phone-opp-stats-total">
                <span>合计 {{ selectedStatsStages.size }} 项</span>
                <span><em>我方</em><b>¥{{ (totalOurAmount / 10000).toFixed(1) }}万</b></span>
                <span><em>权重</em><b class="text-emerald-600">¥{{ (totalWeighted / 10000).toFixed(1) }}万</b></span>
              </div>
            </div>
          </div>
          <button
            type="button"
            class="crm-phone-opp-filter-toggle"
            :class="{ 'is-active': viewFiltersOpen || activeFilterCount }"
            @click.stop="toggleViewFiltersOpen"
          >
            筛选
            <span v-if="activeFilterCount" class="crm-phone-opp-filter-badge">{{ activeFilterCount }}</span>
          </button>
          <button v-if="canCreateOpportunity && !opportunityRecycleMode" type="button" class="crm-phone-opp-primary-btn" @click="startCreate">
            <Plus class="h-4 w-4" />新增
          </button>
        </div>

        <div v-if="viewFiltersOpen" class="crm-phone-opp-filter-panel" @mousedown.stop @click.stop>
          <div class="crm-phone-opp-filter-grid">
            <div
              v-for="field in viewPhoneFilterFields"
              :key="field.key"
              class="crm-view-filter crm-phone-opp-filter relative"
              :data-view-filter-key="field.key"
            >
              <button type="button" class="crm-filter-trigger crm-phone-opp-filter-trigger" :class="viewFilterButtonClass(field.key, viewFilterValue(field.key))" @click="toggleViewFilter(field.key)">
                <span class="crm-filter-value">{{ filterLabel(viewFilterValue(field.key), viewFilterOptions(field.key), field.label) }}</span>
                <span v-if="viewFilterValue(field.key)" class="crm-filter-clear" @click.stop="clearViewFilter(field.key)">x</span>
              </button>
              <div v-if="viewFilterOpen === field.key" class="crm-filter-menu crm-phone-opp-menu">
                <div class="crm-filter-search-wrap">
                  <input v-model.trim="viewFilterSearch[field.key]" class="crm-filter-search" :placeholder="`搜索${field.label}`" @click.stop @mousedown.stop @keydown="onViewFilterSearchKeydown($event, field.key)" />
                </div>
                <button v-for="(option, index) in viewSearchOptions(field.key)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': viewFilterActiveIndex[field.key] === index }" @click="setViewFilter(field.key, option.value)">
                  <span class="truncate">{{ option.label }}</span>
                </button>
                <div v-if="!viewSearchOptions(field.key).length" class="crm-filter-empty">{{ field.empty }}</div>
              </div>
            </div>
          </div>
        </div>

        <div class="crm-phone-opp-stage-rail">
          <button
            v-for="group in boardStageCards"
            :key="group.stage"
            type="button"
            class="crm-phone-opp-stage-chip"
            :class="[group.style.border, group.style.bg, selectedBoardStage === group.stage ? 'is-active' : '']"
            @click="selectBoardStage(group.stage)"
          >
            <span class="crm-phone-opp-stage-chip-main">
              <span class="h-2 w-2 shrink-0 rounded-full" :class="group.style.dot" />
              <strong :class="group.style.text">{{ group.stage }}</strong>
              <b>{{ group.items.length }}</b>
            </span>
            <span class="crm-phone-opp-stage-chip-money">
              我方 ¥{{ (group.our / 10000).toFixed(1) }}万
              <em>权重 ¥{{ (group.weighted / 10000).toFixed(1) }}万</em>
            </span>
            <span
              class="crm-phone-opp-stage-chip-delta"
              :class="(stageRecentDelta[group.stage] || 0) >= 0 ? 'is-up' : 'is-down'"
              @click.stop="openStageDelta(group.stage)"
            >
              <ArrowUpRight v-if="(stageRecentDelta[group.stage] || 0) >= 0" class="h-3.5 w-3.5" />
              <ArrowDownRight v-else class="h-3.5 w-3.5" />
              {{ Math.abs(stageRecentDelta[group.stage] || 0).toFixed(1) }}万
            </span>
          </button>
        </div>
      </div>

      <div ref="scrollRef" class="crm-phone-opp-scroll" @click.capture="captureCardClick">
        <section
          v-if="selectedBoardStageGroup"
          :key="selectedBoardStageGroup.stage"
          :ref="el => setStageColumnRef(selectedBoardStageGroup.stage, el)"
          class="crm-phone-opp-stage-section"
        >
          <div v-if="!selectedBoardStageGroup.items.length" class="crm-phone-opp-empty">
            <Zap class="h-4 w-4" />
            暂无商机
          </div>

          <article
            v-for="(opp, oppIndex) in selectedBoardStageGroup.visibleItems"
            :key="opp.id"
            class="crm-phone-opp-card"
            :class="{ 'is-failed': effStage(opp) === '失败/放弃' }"
            @mouseenter="maybeExtendStageByIndex(selectedBoardStageGroup.stage, oppIndex + 1, selectedBoardStageGroup.items.length)"
            @focusin="maybeExtendStageByIndex(selectedBoardStageGroup.stage, oppIndex + 1, selectedBoardStageGroup.items.length)"
            @click="openOpportunityFromCard($event, opp)"
          >
            <div class="crm-phone-opp-card-head">
              <div class="min-w-0 flex-1">
                <h4>
                  <span class="crm-phone-opp-title-tags">
                    <span class="crm-phone-opp-card-index">{{ oppIndex + 1 }}</span>
                    <span v-if="isRecent(opp)" class="crm-phone-opp-new">新</span>
                  </span>
                  <span>{{ getEffective(opp).name || '未命名商机' }}</span>
                </h4>
                <p>{{ opportunityCustomerDisplayName(opp) || '-' }}</p>
              </div>
              <button data-opp-star-button type="button" class="crm-phone-opp-star" :class="{ 'is-starred': opp.starred }" @click.stop.prevent="handleOpportunityStarClick($event, opp.id)">
                <Star class="h-4 w-4" />
              </button>
            </div>
            <div class="crm-phone-opp-money-row">
              <div>
                <span>{{ opportunityOurAmountLabel(effStage(opp)) }}</span>
                <b class="text-blue-600">¥{{ formatInteger(getEffective(opp).ourAmount) }}</b>
              </div>
              <div>
                <span>项目总额</span>
                <b>¥{{ formatInteger(getEffective(opp).totalAmount) }}</b>
              </div>
              <div>
                <span>成功率</span>
                <b class="text-emerald-600">{{ getEffective(opp).probability || 0 }}%</b>
              </div>
            </div>
            <div class="crm-phone-opp-info-grid">
              <div><span>业务员</span><b>{{ getEffective(opp).owner || '-' }}</b></div>
              <div><span>部门</span><b>{{ deriveOpp(opp).dept || '-' }}</b></div>
              <div><span>省市</span><b>{{ customerDisplayAddress(getEffectiveCustomer(opp)) }}</b></div>
              <div><span>时间</span><b>{{ getEffective(opp).projectTime || '-' }}</b></div>
            </div>
          </article>
          <button
            v-if="selectedBoardStageGroup.hasMore"
            type="button"
            class="crm-phone-opp-reset-btn mx-auto"
            @click="extendStageRenderLimit(selectedBoardStageGroup.stage, selectedBoardStageGroup.items.length)"
          >
            加载更多 {{ selectedBoardStageGroup.items.length - selectedBoardStageGroup.visibleCount }}
          </button>
        </section>
      </div>
    </div>

    <div v-if="subPage === 'crm-opportunity-list'" class="crm-phone-opp-page">
      <div class="crm-phone-opp-toolbar">
        <div class="crm-phone-opp-list-actions">
          <button v-if="!solutionOnlyMode && !opportunityReadOnlyMode" type="button" :class="opportunityRecycleButtonClass" :disabled="opportunityRecycleLoading || restoringOpportunityId" @click="toggleOpportunityRecycleMode">
            <Trash2 v-if="!opportunityRecycleMode" class="h-4 w-4" />
            <RotateCcw v-else class="h-4 w-4" />
            {{ opportunityRecycleMode ? '退出回收站' : '回收站' }}
          </button>
          <button
            type="button"
            class="crm-phone-opp-filter-toggle"
            :class="{ 'is-active': oppListFiltersOpen || oppListActiveFilterCount }"
            @click.stop="toggleOppListFiltersOpen"
          >
            筛选
            <span v-if="oppListActiveFilterCount" class="crm-phone-opp-filter-badge">{{ oppListActiveFilterCount }}</span>
          </button>
          <button v-if="canCreateOpportunity && !opportunityRecycleMode" type="button" class="crm-phone-opp-primary-btn" @click="startCreate">
            <Plus class="h-4 w-4" />新增商机
          </button>
        </div>

        <div v-if="oppListFiltersOpen" class="crm-phone-opp-filter-panel" @mousedown.stop @click.stop>
          <div class="crm-phone-opp-filter-grid">
            <div
              v-for="field in oppPhoneFilterFields"
              :key="field.key"
              class="crm-opp-filter crm-phone-opp-filter relative"
              :data-opp-filter-key="field.key"
            >
              <button type="button" class="crm-filter-trigger crm-phone-opp-filter-trigger" :class="oppFilterButtonClass(field.key)" @click="toggleOppFilter(field.key)">
                <span class="crm-filter-value">{{ oppFilterDisplay(field.key, field.label) }}</span>
                <span v-if="oppListFilters[field.key]" class="crm-filter-clear" @click.stop="clearOppFilter(field.key)">x</span>
              </button>
              <div v-if="oppFilterOpen === field.key" class="crm-filter-menu crm-phone-opp-menu">
                <div class="crm-filter-search-wrap">
                  <input v-model.trim="oppFilterSearch[field.key]" class="crm-filter-search" :placeholder="`搜索${field.label}`" @click.stop @mousedown.stop @keydown="onOppFilterKeydown($event, field.key)" />
                </div>
                <button v-for="(option, index) in filteredOppFilterOptions(field.key)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': (oppFilterActiveIndex[field.key] || 0) === index }" @click="selectOppFilter(field.key, option)">
                  <span class="truncate">{{ option.label }}</span>
                </button>
                <div v-if="!filteredOppFilterOptions(field.key).length" class="crm-filter-empty">{{ field.empty }}</div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="crm-phone-opp-scroll crm-opp-list-scroll">
        <div v-if="opportunityRecycleError" class="mx-2 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600">
          {{ opportunityRecycleError }}
        </div>
        <div v-else-if="opportunityRecycleLoading" class="mx-2 rounded-md border border-blue-100 bg-blue-50 px-3 py-2 text-xs font-medium text-blue-600">
          回收站加载中...
        </div>
        <div v-if="!oppListPaged.length" class="crm-phone-opp-empty is-large">
          <Target class="h-5 w-5" />
          {{ opportunityRecycleMode ? '回收站暂无商机' : '暂无商机数据' }}
        </div>

        <article v-for="(row, idx) in oppListPaged" :key="row.opp.id" class="crm-phone-opp-card" @click="openOppListRow($event, row)">
          <div class="crm-phone-opp-card-head">
            <div class="min-w-0 flex-1">
              <h4>
                <span class="crm-phone-opp-title-tags">
                  <span class="crm-phone-opp-card-index">{{ (oppListSafePage - 1) * 20 + idx + 1 }}</span>
                </span>
                <span>{{ row.effective.name || '未命名商机' }}</span>
              </h4>
              <p>{{ opportunityCustomerDisplayName(row.opp) || '-' }}</p>
            </div>
            <div class="crm-phone-opp-card-side">
              <button data-opp-star-button type="button" class="crm-phone-opp-star" :class="{ 'is-starred': row.opp.starred }" @click.stop.prevent="handleOpportunityStarClick($event, row.opp.id)">
                <Star class="h-4 w-4" />
              </button>
              <span class="crm-phone-opp-stage-badge" :class="[stageStyles[row.stage]?.border, stageStyles[row.stage]?.bg, stageStyles[row.stage]?.text]">{{ row.stage }}</span>
            </div>
          </div>
          <div class="crm-phone-opp-money-row">
            <div>
              <span>总金额</span>
              <b>¥{{ formatInteger(row.effective.totalAmount) }}</b>
            </div>
            <div>
              <span>{{ opportunityOurAmountLabel(row.stage) }}</span>
              <b class="text-blue-600">¥{{ formatInteger(row.effective.ourAmount) }}</b>
            </div>
            <div>
              <span>成功率</span>
              <b class="text-emerald-600">{{ row.effective.probability || 0 }}%</b>
            </div>
          </div>
          <div class="crm-phone-opp-info-grid">
            <div><span>业务员</span><b>{{ row.derived.owner || '-' }}</b></div>
            <div><span>部门</span><b>{{ row.derived.dept || '-' }}</b></div>
            <div><span>省市</span><b>{{ customerDisplayAddress(row.customer) }}</b></div>
            <div><span>项目时间</span><b>{{ row.effective.projectTime || '-' }}</b></div>
          </div>
          <div class="crm-phone-opp-card-foot">
            <span>{{ row.effective.orderType || row.derived.orderType || '-' }}</span>
            <span>关键人：{{ row.effective.keyPerson || '-' }}</span>
          </div>
        </article>
      </div>

      <div class="crm-phone-opp-pagination">
        <span>共 {{ oppListFiltered.length }} 条</span>
        <div class="crm-phone-opp-page-switch">
          <button type="button" :disabled="oppListSafePage <= 1" @click="oppListPage = Math.max(1, oppListPage - 1)">上一页</button>
          <b>{{ oppListSafePage }} / {{ oppListTotalPages }}</b>
          <button type="button" :disabled="oppListSafePage >= oppListTotalPages" @click="oppListPage = Math.min(oppListTotalPages, oppListPage + 1)">下一页</button>
        </div>
      </div>
    </div>

    <div v-if="false && subPage !== 'crm-opportunity-list'" class="rounded-xl border border-gray-100 bg-white px-3 py-2 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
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
          <button v-if="canCreateOpportunity" class="inline-flex h-[34px] shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-[13px] font-bold text-white transition-all hover:bg-blue-700 hover:shadow-[0_4px_12px_rgba(37,99,235,0.25)]" @click="startCreate">
            <Plus class="h-4 w-4" />新增商机
          </button>
        </div>
      </div>
    </div>

    <div v-if="false && subPage === 'crm-opportunity-list'" class="flex h-full min-h-0 flex-col rounded-lg border border-gray-200 bg-white shadow-sm">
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
          <button v-if="canCreateOpportunity" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm text-white transition-colors hover:bg-blue-700" @click="startCreate">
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
              <th rowspan="3" class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">终端用户关键人</th>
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
                    <Star class="h-3.5 w-3.5" :class="row.opp.starred ? 'fill-yellow-400 text-yellow-400' : ''" />
                  </button>
                </div>
              </td>
              <td class="px-2.5 py-2 align-middle text-gray-700"><div class="crm-line-clamp-3" :title="opportunityCustomerDisplayName(row.opp)">{{ opportunityCustomerDisplayName(row.opp) }}</div></td>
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

    <div v-else-if="false" ref="scrollRef" class="pointer-events-auto relative -mx-2 flex min-h-0 flex-1 select-none gap-4 overflow-x-auto overflow-y-hidden px-2 pt-1 pb-1 scrollbar-none active:cursor-grabbing" style="scrollbar-width:none" @click.capture="captureCardClick" @pointerdown="cardPointerDown">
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
            <button class="inline-flex shrink-0 items-center gap-0.5 rounded-md border px-1.5 py-0.5 text-[11px] font-medium transition-colors" :class="(stageRecentDelta[group.stage] || 0) >= 0 ? 'border-emerald-100 bg-emerald-50 text-emerald-600 hover:bg-emerald-100' : 'border-red-100 bg-red-50 text-red-500 hover:bg-red-100'" @click.stop="deltaDrawerStage = group.stage">
              <ArrowUpRight v-if="(stageRecentDelta[group.stage] || 0) >= 0" class="h-3 w-3" />
              <ArrowDownRight v-else class="h-3 w-3" />
              {{ Math.abs(stageRecentDelta[group.stage] || 0).toFixed(1) }}万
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
            @click="openOpportunity(opp)"
          >
            <div v-if="effStage(opp) === '失败/放弃'" class="absolute right-12 top-2 z-10 flex items-center gap-1 rounded-full border border-rose-100 bg-rose-50 px-2 py-0.5 text-rose-500">
              <XCircle class="h-3.5 w-3.5" />
              <span class="text-[10px] font-bold tracking-wider">已失败</span>
            </div>
            <div class="mb-3 pr-6">
              <button class="absolute right-4 top-4 z-10 rounded-full p-1 transition-colors hover:bg-gray-50" @click="toggleStar($event, opp.id)">
                <Star class="h-4 w-4 transition-colors" :class="opp.starred ? 'fill-yellow-400 text-yellow-400' : 'text-gray-300 hover:text-gray-400'" />
              </button>
              <h4 class="text-[14px] font-bold leading-[1.4] text-gray-900 transition-colors group-hover:text-blue-600">
                <span v-if="isRecent(opp)" class="mr-1.5 inline-flex items-center justify-center rounded-[4px] border border-orange-100/80 bg-orange-50 px-[5px] py-[2px] align-[1px] text-[10px] font-bold text-orange-500">新</span>
                {{ getEffective(opp).name }}
              </h4>
            </div>
            <div class="space-y-2">
              <div class="flex items-center justify-between">
                <span class="text-[12px] font-medium text-gray-500">{{ opportunityOurAmountLabel(effStage(opp)) }}</span>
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
                <span class="min-w-0 text-right font-medium text-gray-700"><span class="crm-scroll-x" style="--crm-scroll-width: 10rem" :title="opportunityCustomerDisplayName(opp)"><span class="crm-scroll-x__inner">{{ opportunityCustomerDisplayName(opp) }}</span></span></span>
              </div>
              <div class="flex items-start justify-between gap-4 text-[12px]">
                <span class="mt-[1px] shrink-0 font-medium text-gray-400">终端用户省市区域</span>
                <span class="text-right font-medium text-gray-700">{{ customerDisplayAddress(getEffectiveCustomer(opp)) }}</span>
              </div>
              <div class="flex items-start justify-between gap-4 text-[12px]">
                <span class="mt-[1px] shrink-0 font-medium text-gray-400">{{ shouldUseDealerCustomerOnCard(opp) ? '经销商用户' : '经销商' }}</span>
                <div v-if="shouldUseDealerCustomerOnCard(opp)" class="min-w-0 text-right font-medium text-gray-700"><span class="crm-scroll-x" style="--crm-scroll-width: 9rem" :title="getEffective(opp).dealerCustomerName || '-'"><span class="crm-scroll-x__inner">{{ getEffective(opp).dealerCustomerName || '-' }}</span></span></div>
                <div v-else class="flex min-w-0 flex-col gap-0.5 text-right font-medium text-gray-700">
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
      <div v-if="selectedOpp" class="crm-phone-opp-sheet-wrap fixed inset-0 z-50 flex items-end justify-center">
        <div class="crm-phone-opp-detail-mask absolute inset-0 transition-opacity" v-backdrop-dismiss="closeOpportunityDrawer" />
        <div class="crm-drawer-slide-in crm-phone-opp-detail-sheet relative flex w-full flex-col bg-white shadow-2xl" @click.stop>
          <div class="crm-phone-bottom-grip mx-auto mt-2" />
          <div class="crm-phone-drawer-header crm-phone-opp-header">
            <div class="min-w-0 flex-1">
              <div class="crm-phone-drawer-kicker">{{ isNew ? '新增商机' : '商机详情' }}</div>
              <h2 class="crm-phone-drawer-title" :title="(isEditing && draft ? draft.name : getEffective(selectedOpp).name)">{{ (isEditing && draft ? draft.name : getEffective(selectedOpp).name) || '未命名商机' }}</h2>
              <div class="crm-phone-drawer-tags">
                <span class="crm-phone-drawer-tag-blue">{{ drawerStageValue() || '-' }}</span>
                <span class="crm-phone-drawer-tag-slate">{{ (isEditing && draft ? draft.owner : getEffective(selectedOpp).owner) || '-' }}</span>
                <span v-if="(isEditing && draft ? draft.dept : getEffective(selectedOpp).dept)" class="crm-phone-drawer-tag-slate">{{ isEditing && draft ? draft.dept : getEffective(selectedOpp).dept }}</span>
              </div>
            </div>
            <div class="crm-phone-opp-header-actions">
              <button class="crm-phone-opp-icon-button" @click="toggleStar($event, selectedOpp.id)">
                <Star class="h-5 w-5 transition-colors" :class="selectedOpp.starred ? 'fill-yellow-400 text-yellow-400' : 'text-gray-300'" />
              </button>
              <button class="crm-phone-drawer-close" @click="closeOpportunityDrawer">
                <X class="h-4.5 w-4.5 text-gray-400" />
              </button>
            </div>
          </div>
          <div class="crm-phone-opp-stage-wrap">
            <div ref="drawerStageRail" class="crm-phone-opp-stage-rail overflow-x-auto" style="scrollbar-width:none">
              <div class="flex w-full items-center pb-1">
                <template v-for="(stage, i) in stageOrder" :key="stage">
                  <button :data-stage-button="stage" class="crm-phone-opp-stage-button flex min-w-[46px] shrink-0 cursor-pointer items-center justify-center gap-1 text-center transition-all" :class="stage === '失败/放弃' ? (drawerStageValue() === stage ? 'is-danger-active' : 'is-danger') : (drawerStageValue() === stage ? 'is-active' : stageOrder.indexOf(drawerStageValue()) >= i && drawerStageValue() !== '失败/放弃' ? 'is-passed' : failStageOverrides[selectedOpp.id] === stage ? 'is-fail-override' : '')" :disabled="!canChangeOpportunityStage" @click="changeStage(stage)">
                    <X v-if="failStageOverrides[selectedOpp.id] === stage" class="mr-0.5 h-4 w-4 text-rose-300" />
                    <span class="flex flex-col items-center justify-center leading-[1.08]">
                      <span v-for="(line, lineIndex) in stageLabelLines(stage)" :key="`${line}-${lineIndex}`">{{ line }}</span>
                    </span>
                  </button>
                  <div v-if="i < stageOrder.length - 1" class="crm-phone-opp-stage-line" :class="drawerStageValue() !== '失败/放弃' && i < stageOrder.indexOf(drawerStageValue()) ? 'is-passed' : failStageOverrides[selectedOpp.id] && i < stageOrder.indexOf(failStageOverrides[selectedOpp.id]) ? 'is-fail-override' : ''" />
                </template>
              </div>
            </div>
          </div>

          <div class="crm-phone-opp-detail-body flex-1 overflow-y-auto bg-slate-100 px-4 pb-4 pt-3" style="scrollbar-width:none">
            <div class="crm-phone-opp-section-card">
              <div class="crm-phone-opp-section-title">业务归属</div>
              <div class="crm-phone-opp-assignment-grid grid grid-cols-2 gap-3">
              <div data-field="owner" class="crm-phone-opp-assignment-row flex min-h-[50px] items-center justify-between gap-4 rounded-md border border-gray-200 bg-gray-50 px-4 py-2.5" :class="{ 'is-required-missing': fieldErrors.has('owner') }">
                <div class="crm-phone-opp-assignment-label flex items-center gap-2" :class="fieldErrors.has('owner') ? 'text-red-500' : 'text-gray-500'">
                  <User class="h-4 w-4" />
                  <span class="text-[12px] font-medium">业务员<span class="ml-0.5 text-red-500">*</span></span>
                </div>
                <div v-if="isEditing && draft && canEditSelectedOpportunityOwner" class="crm-opp-edit-filter crm-phone-opp-assignment-picker crm-phone-opp-assignment-picker--left relative w-36" data-opp-edit-filter-key="owner" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-8 w-full px-3 text-[13px]" :class="{ 'is-active': draft.owner, 'is-open': oppEditFilterOpen === 'owner' }" @click="toggleOppEditFilter('owner')">
                    <span class="crm-filter-value">{{ oppEditLabel('owner') }}</span>
                    <ChevronDown class="h-3.5 w-3.5 shrink-0 text-gray-400" />
                  </button>
                  <div v-if="oppEditFilterOpen === 'owner'" class="crm-filter-menu z-[120] w-48">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="oppEditFilterSearch.owner" class="crm-filter-search" :placeholder="oppEditSearchPlaceholder('owner')" @click.stop @mousedown.stop @keydown="onOppEditFilterKeydown($event, 'owner')" />
                    </div>
                    <button v-for="(option, index) in filteredOppEditOptions('owner')" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': oppEditFilterActiveIndex.owner === index }" @click="selectOppEditOption('owner', option)">
                      <span class="truncate">{{ option.label }}</span>
                    </button>
                    <div v-if="!filteredOppEditOptions('owner').length" class="crm-filter-empty">无匹配人员</div>
                  </div>
                </div>
                <div v-else class="crm-phone-opp-assignment-value min-w-0 max-w-[13rem] truncate text-right text-[15px] font-semibold text-gray-800" :title="(isEditing && draft ? draft.owner : getEffective(selectedOpp).owner) || '-'">{{ (isEditing && draft ? draft.owner : getEffective(selectedOpp).owner) || '-' }}</div>
              </div>
              <div data-field="dept" class="crm-phone-opp-assignment-row flex min-h-[50px] items-center justify-between gap-4 rounded-md border border-gray-200 bg-gray-50 px-4 py-2.5">
                <div class="crm-phone-opp-assignment-label flex items-center gap-2 text-gray-500">
                  <Building2 class="h-4 w-4" />
                  <span class="text-[12px] font-medium">所属部门</span>
                </div>
                <div class="crm-phone-opp-assignment-value min-w-0 max-w-[15rem] truncate text-right text-[15px] font-semibold text-gray-800" :title="departmentLabelForOpportunityDraft() || '-'">{{ departmentLabelForOpportunityDraft() || '-' }}</div>
              </div>
              <div class="crm-phone-opp-participant-row col-span-2 rounded-xl border border-gray-50 bg-white p-3 shadow-sm">
                <div class="crm-phone-opp-participant-label mb-2 flex items-center gap-2 text-gray-500">
                  <User class="h-4 w-4" />
                  <span class="text-[12px] font-medium">参与人员</span>
                </div>
                <div v-if="isEditing && draft" ref="oppParticipantPickerRef" data-participant-picker class="relative" @mousedown.stop @click.stop>
                  <div class="crm-phone-opp-participant-picker flex min-h-[34px] flex-wrap items-center gap-1.5 rounded-md border border-gray-200 bg-white px-2 py-1.5 shadow-sm" @mousedown.stop @click.stop>
                    <span v-for="name in draft.participants || []" :key="name" class="crm-phone-opp-participant-chip inline-flex items-center gap-1 rounded-md border border-blue-100 bg-blue-50 px-2 py-0.5 text-xs font-medium text-blue-700">
                      {{ name }}
                      <button type="button" class="rounded-sm px-0.5 text-blue-400 hover:bg-blue-100 hover:text-blue-700" @click.stop="removeOppParticipant(name)">x</button>
                    </span>
                    <input ref="oppParticipantSearchInput" v-model.trim="oppParticipantSearch" class="h-6 min-w-[8rem] flex-1 bg-transparent px-1 text-xs text-gray-700 outline-none" placeholder="搜索或选择人员" @focus="openOppParticipantPicker" @mousedown.stop @click.stop @keydown="onOppParticipantSearchKeydown" />
                  </div>
                  <div v-if="oppParticipantPickerOpen" data-keyboard-menu class="crm-filter-menu z-[120] max-h-[276px] w-full min-w-[260px] overscroll-contain" @mousedown.stop @click.stop @wheel.stop>
                    <button v-for="(employee, index) in oppParticipantSuggestions" :key="employee.userId || employee.name" data-keyboard-option type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': oppParticipantActiveIndex === index }" @mousedown.prevent @click="addOppParticipant(employee.name)">
                      <span class="min-w-0 flex-1 truncate text-left">{{ employee.name }}</span>
                      <span class="ml-2 shrink-0 truncate text-[11px] font-medium" :class="oppParticipantActiveIndex === index ? 'text-blue-100' : 'text-slate-400'">
                        {{ employee.departments?.map(department => department.name).join(' / ') || employee.group || '未分配部门' }}
                      </span>
                    </button>
                    <div v-if="!oppParticipantSuggestions.length" class="crm-filter-empty">无可选人员</div>
                  </div>
                </div>
                <div v-else class="crm-phone-opp-participant-display flex min-h-[1.75rem] flex-wrap items-center gap-1.5">
                  <span v-for="name in getEffective(selectedOpp).participants || []" :key="name" class="crm-phone-opp-participant-chip rounded-md border border-blue-100 bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700">{{ name }}</span>
                  <span v-if="!(getEffective(selectedOpp).participants || []).length" class="text-sm text-gray-400">-</span>
                </div>
              </div>
              <div class="crm-phone-opp-participant-row col-span-2 rounded-xl border border-gray-50 bg-white p-3 shadow-sm">
                <div class="mb-2 flex items-center gap-2 text-gray-500">
                  <User class="h-4 w-4" />
                  <span class="text-[12px] font-medium">负责方案</span>
                </div>
                <CrmSearchableSelect
                  v-if="isEditing && draft && canEditSelectedOpportunitySolutionOwner"
                  :model-value="draft.solutionOwnerUserId"
                  :options="solutionEmployeeOptions"
                  size="large"
                  placeholder="请选择方案人员"
                  search-placeholder="搜索方案人员"
                  empty-text="暂无方案人员"
                  aria-label="负责方案"
                  @change="draft.solutionOwnerUserId = String($event || ''); draft.solutionOwnerName = solutionEmployees.find(employee => employee.userId === String($event || ''))?.name || ''"
                />
                <div v-else class="truncate text-[14px] font-semibold text-gray-800" :title="(isEditing && draft ? draft.solutionOwnerName : getEffective(selectedOpp).solutionOwnerName) || '-'">
                  {{ (isEditing && draft ? draft.solutionOwnerName : getEffective(selectedOpp).solutionOwnerName) || '-' }}
                </div>
              </div>
              </div>
            </div>

            <div class="crm-phone-opp-section-card">
              <div class="crm-phone-opp-section-title">商机信息</div>
              <div class="crm-phone-opp-info-grid grid grid-cols-2 gap-3">
              <div data-field="name" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('name') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has('name') ? 'text-red-500' : 'text-gray-500'">项目名称<span class="ml-0.5 text-red-500">*</span></p>
                <input v-if="isEditing && draft" v-model="draft.name" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-medium shadow-sm outline-none transition-shadow focus:ring-2 focus:ring-blue-100" />
                <span v-else class="mt-1 truncate text-[14px] font-bold text-gray-800">{{ getEffective(selectedOpp).name }}</span>
              </div>
              <div data-field="probability" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('probability') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has('probability') ? 'text-red-500' : 'text-gray-500'">成功率<span class="ml-0.5 text-red-500">*</span></p>
                <div v-if="isEditing && draft" class="crm-opp-edit-filter relative" data-opp-edit-filter-key="probability" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-9 w-full px-3 text-[13px]" :class="{ 'is-active': draft.probability !== '' && draft.probability !== undefined && draft.probability !== null, 'is-open': oppEditFilterOpen === 'probability' }" @click="toggleOppEditFilter('probability')">
                    <span class="crm-filter-value">{{ oppEditLabel('probability') }}</span>
                    <ChevronDown class="h-3.5 w-3.5 shrink-0 text-gray-400" />
                  </button>
                  <div v-if="oppEditFilterOpen === 'probability'" class="crm-filter-menu z-[120] w-32">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="oppEditFilterSearch.probability" class="crm-filter-search" :placeholder="oppEditSearchPlaceholder('probability')" @click.stop @mousedown.stop @keydown="onOppEditFilterKeydown($event, 'probability')" />
                    </div>
                    <button v-for="(option, index) in filteredOppEditOptions('probability')" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': oppEditFilterActiveIndex.probability === index }" @click="selectOppEditOption('probability', option)">{{ option.label }}</button>
                    <div v-if="!filteredOppEditOptions('probability').length" class="crm-filter-empty">无匹配成功率</div>
                  </div>
                </div>
                <span v-else class="mt-1 font-mono text-[18px] font-extrabold tracking-tight text-blue-600">{{ getEffective(selectedOpp).probability === '' || getEffective(selectedOpp).probability === undefined || getEffective(selectedOpp).probability === null ? '-' : `${getEffective(selectedOpp).probability}%` }}</span>
              </div>
              <div v-if="drawerStageValue() === '已签合同'" data-field="contractNo" class="col-span-2 rounded-xl border border-gray-50 bg-white p-3 shadow-sm">
                <p class="mb-1 text-[12px] font-medium text-gray-500">合同编号</p>
                <input v-if="isEditing && draft" v-model="draft.contractNo" maxlength="128" aria-label="合同编号" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-medium shadow-sm outline-none transition-shadow focus:ring-2 focus:ring-blue-100" />
                <p v-else class="mt-1 truncate text-[14px] font-bold text-gray-800" :title="getEffective(selectedOpp).contractNo || '-'">{{ getEffective(selectedOpp).contractNo || '-' }}</p>
              </div>
              <div v-if="drawerStageValue() === '已签合同'" data-field="orderTime" class="col-span-2 rounded-xl border border-gray-50 bg-white p-3 shadow-sm">
                <p class="mb-1 text-[12px] font-medium text-gray-500">订单时间</p>
                <input v-if="isEditing && draft" v-model="draft.orderTime" type="date" aria-label="订单时间" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-medium shadow-sm outline-none transition-shadow focus:ring-2 focus:ring-blue-100" />
                <p v-else class="mt-1 text-[14px] font-bold text-gray-800">{{ getEffective(selectedOpp).orderTime || '-' }}</p>
              </div>
              <div data-field="ourAmount" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('ourAmount') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has('ourAmount') ? 'text-red-500' : 'text-gray-500'">{{ opportunityOurAmountLabel() }}<span class="ml-0.5 text-red-500">*</span></p>
                <div v-if="isEditing && draft" class="flex items-center gap-1">
                  <span class="text-[14px] font-bold text-blue-600">¥</span>
                  <input :value="amountInputDisplay(draft.ourAmount)" type="text" inputmode="decimal" placeholder=" " class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 font-mono text-[16px] font-bold text-blue-600 shadow-sm outline-none focus:ring-2 focus:ring-blue-100" @input="updateAmountDraft('ourAmount', $event.target.value)" />
                  <span class="text-[14px] font-bold text-blue-600">元</span>
                </div>
                <p v-else class="font-mono text-[18px] font-extrabold tracking-tight text-blue-600">{{ formatAmountDetail(getEffective(selectedOpp).ourAmount) }}</p>
              </div>
              <div data-field="totalAmount" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('totalAmount') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has('totalAmount') ? 'text-red-500' : 'text-gray-500'">项目总金额<span class="ml-0.5 text-red-500">*</span></p>
                <div v-if="isEditing && draft" class="flex items-center gap-1">
                  <span class="text-[14px] font-bold text-gray-900">¥</span>
                  <input :value="amountInputDisplay(draft.totalAmount)" type="text" inputmode="decimal" placeholder=" " class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 font-mono text-[16px] font-bold text-gray-900 shadow-sm outline-none focus:ring-2 focus:ring-blue-100" @input="updateAmountDraft('totalAmount', $event.target.value)" />
                  <span class="text-[14px] font-bold text-gray-900">元</span>
                </div>
                <p v-else class="font-mono text-[18px] font-extrabold tracking-tight text-gray-900">{{ formatAmountDetail(getEffective(selectedOpp).totalAmount) }}</p>
              </div>
              <div data-field="projectTime" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('projectTime') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has('projectTime') ? 'text-red-500' : 'text-gray-500'">项目时间<span class="ml-0.5 text-red-500">*</span></p>
                <div v-if="isEditing && draft" class="grid grid-cols-2 gap-2">
                  <CrmSearchableSelect :model-value="currentProjectTimeYear()" :options="oppProjectTimeYears.map(year => ({ value: year, label: `${year}年` }))" size="large" :clearable="false" search-placeholder="搜索年份" aria-label="项目年份" @change="handleOppProjectTimeYearChange" />
                  <CrmSearchableSelect :model-value="currentProjectTimeMonth()" :options="oppProjectTimeMonths" size="large" placeholder="月份" search-placeholder="搜索月份" aria-label="项目月份" @change="handleOppProjectTimeMonthChange" />
                </div>
                <p v-else class="mt-1 text-[14px] font-bold text-blue-600">{{ getEffective(selectedOpp).projectTime ? `${getEffective(selectedOpp).projectTime.replace('-', '年')}月` : '-' }}</p>
              </div>
              <div data-field="orderType" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('orderType') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                <p class="mb-2 text-[12px] font-medium" :class="fieldErrors.has('orderType') ? 'text-red-500' : 'text-gray-500'">订单类型<span class="ml-0.5 text-red-500">*</span></p>
                <div v-if="isEditing && draft" class="crm-opp-edit-filter relative" data-opp-edit-filter-key="orderType" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-9 w-full px-3 text-[13px]" :class="{ 'is-active': draft.orderType, 'is-open': oppEditFilterOpen === 'orderType' }" @click="toggleOppEditFilter('orderType')">
                    <span class="crm-filter-value">{{ oppEditLabel('orderType') }}</span>
                    <ChevronDown class="h-3.5 w-3.5 shrink-0 text-gray-400" />
                  </button>
                  <div v-if="oppEditFilterOpen === 'orderType'" class="crm-filter-menu z-[120] w-40">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="oppEditFilterSearch.orderType" class="crm-filter-search" :placeholder="oppEditSearchPlaceholder('orderType')" @click.stop @mousedown.stop @keydown="onOppEditFilterKeydown($event, 'orderType')" />
                    </div>
                    <button v-for="(option, index) in filteredOppEditOptions('orderType')" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': oppEditFilterActiveIndex.orderType === index }" @click="selectOppEditOption('orderType', option)">{{ option.label }}</button>
                    <div v-if="!filteredOppEditOptions('orderType').length" class="crm-filter-empty">无匹配类型</div>
                  </div>
                </div>
                <p v-else class="mt-1 text-[13px] font-bold text-blue-600">{{ getEffective(selectedOpp).orderType || '-' }}</p>
              </div>
              </div>
            </div>

            <div v-if="drawerStageValue() === '挂网投标'" class="crm-phone-opp-section-card">
              <div class="crm-phone-opp-section-title">投标信息</div>
              <div class="crm-phone-opp-info-grid grid grid-cols-2 gap-3">
                <div data-field="bidTime" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('bidTime') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                  <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has('bidTime') ? 'text-red-500' : 'text-gray-500'">投标时间<span class="ml-0.5 text-red-500">*</span></p>
                  <input v-if="isEditing && draft" v-model="draft.bidTime" type="date" class="w-full rounded-md border bg-white px-2 py-1 text-[13px] font-medium text-gray-700 shadow-sm outline-none focus:ring-2" :class="fieldErrors.has('bidTime') ? 'border-red-400 ring-2 ring-red-100 focus:ring-red-100' : 'border-blue-200 focus:ring-blue-100'" />
                  <p v-else class="mt-1 text-[13px] font-bold text-gray-900">{{ getEffective(selectedOpp).bidTime || '-' }}</p>
                </div>
                <div data-field="bidRemark" class="col-span-2 rounded-xl border border-gray-50 bg-white p-3 shadow-sm">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">投标备注</p>
                  <textarea v-if="isEditing && draft" v-model="draft.bidRemark" rows="2" class="w-full resize-none rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-medium leading-relaxed text-gray-700 shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                  <p v-else class="mt-1 text-[13px] font-medium leading-relaxed text-gray-700">{{ getEffective(selectedOpp).bidRemark || '-' }}</p>
                </div>
              </div>
            </div>

            <div class="crm-phone-opp-section-card">
              <div class="crm-phone-opp-section-title">项目情况</div>
                <div class="crm-phone-opp-info-grid grid grid-cols-2 gap-3">
                  <div v-for="field in [
                    ['purchaseNeed', '项目采购需求内容'],
                    ['classroomCount', '涉及教室间数'],
                    ['canParticipate', '我方可以参与产品'],
                    ['cannotParticipate', '不能参与产品及原因'],
                  ]" :key="field[0]" :data-field="field[0]" class="rounded-xl border bg-white p-3 shadow-sm" :class="opportunityProjectFieldHasError(field[0]) ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-50'">
                    <p class="mb-1 text-[12px] font-medium" :class="opportunityProjectFieldHasError(field[0]) ? 'text-red-500' : 'text-gray-500'">{{ field[1] }}<span v-if="isOpportunityProjectFieldsRequired(drawerStageValue())" class="ml-0.5 text-red-500">*</span></p>
                    <textarea v-if="isEditing && draft && field[0] !== 'classroomCount'" :value="draft[field[0]]" rows="2" class="w-full resize-none rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-medium leading-relaxed text-gray-700 shadow-sm outline-none focus:ring-2 focus:ring-blue-100" @input="updateDraft(field[0], $event.target.value)" />
                    <input v-else-if="isEditing && draft" v-model="draft.classroomCount" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-medium shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                    <p v-else class="mt-1 text-[13px] font-medium leading-relaxed text-gray-700">{{ getEffective(selectedOpp)[field[0]] }}</p>
                  </div>
                </div>
            </div>

            <div class="crm-phone-opp-section-card">
              <div class="crm-phone-opp-section-title">客户与伙伴</div>
              <div class="crm-phone-opp-info-grid grid grid-cols-2 gap-3">
                <div data-field="customerName" class="crm-phone-opp-customer-field rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('customerName') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-100'">
                  <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has('customerName') ? 'text-red-500' : 'text-gray-500'">终端用户<span class="ml-0.5 text-red-500">*</span></p>
                  <div v-if="isEditing && draft && canEditOpportunityCustomerData" class="crm-phone-opp-customer-picker relative" data-opp-customer-picker @mousedown.stop @click.stop>
                    <input
                      ref="oppCustomerSearchInput"
                      :value="oppCustomerFocused ? oppCustomerSearch : draft.customerName"
                      class="crm-phone-opp-customer-input w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-bold text-gray-900 shadow-sm outline-none focus:ring-2 focus:ring-blue-100"
                      placeholder="搜索选择客户"
                      @focus="openOppCustomerPicker"
                      @input="oppCustomerSearch = $event.target.value"
                      @keydown="onOppCustomerKeydown"
                    />
                    <div v-if="oppCustomerFocused" data-keyboard-menu class="crm-phone-opp-customer-menu absolute left-0 right-0 top-full z-[120] mt-1 flex max-h-[252px] flex-col overflow-hidden rounded-xl border border-gray-200 bg-white shadow-lg" @wheel.stop>
                      <div data-keyboard-scroll class="flex-1 overflow-y-auto" style="scrollbar-width:none">
                        <button
                          v-if="canCreateOppCustomer"
                          type="button"
                          class="crm-phone-opp-customer-option flex w-full items-center gap-2 border-b border-gray-100 px-3 py-2 text-left text-sm font-medium text-blue-600 transition-colors hover:bg-blue-50"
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
                          class="crm-phone-opp-customer-option w-full px-3 py-2 text-left text-sm transition-colors"
                          :class="oppCustomerActiveIndex === index ? 'bg-blue-50' : 'hover:bg-blue-50'"
                          @mousedown.prevent
                          @click="selectOppCustomer(customer)"
                        >
                          <div class="truncate font-medium text-gray-800">{{ customer.name }}</div>
                          <div class="truncate text-xs text-gray-400">{{ customerDisplayAddress(customer) }} · {{ customer.owner || '-' }}</div>
                        </button>
                        <div v-if="oppCustomerLoading" class="px-4 py-3 text-center text-sm text-gray-400">搜索中...</div>
                        <div v-else-if="!oppCustomerSuggestions.length && !canCreateOppCustomer" class="px-4 py-3 text-center text-sm text-gray-400">无匹配客户</div>
                      </div>
                    </div>
                  </div>
                  <button
                    v-else
                    type="button"
                    class="block max-w-full truncate text-left text-[13px] font-bold text-blue-600 transition-colors hover:text-blue-700 hover:underline"
                    @click="openOpportunityCustomerDetail(selectedOpp)"
                  >
                    {{ opportunityCustomerDisplayName(selectedOpp) || '-' }}
                  </button>
                </div>
                <div class="rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">终端用户省市区域</p>
                  <p class="truncate text-[13px] font-bold text-gray-900">{{ isEditing && draft ? customerDisplayAddress(customerByDraft()) : customerDisplayAddress(getEffectiveCustomer(selectedOpp)) }}</p>
                </div>
                <div data-field="signingCustomerName" class="rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">签订单位</p>
                  <div v-if="isEditing && draft && canEditOpportunityCustomerData" class="crm-phone-opp-customer-picker relative" data-signing-customer-picker @mousedown.stop @click.stop>
                    <input
                      ref="signingCustomerSearchInput"
                      :value="signingCustomerFocused ? signingCustomerSearch : draft.signingCustomerName"
                      aria-label="签订单位"
                      class="crm-phone-opp-customer-input w-full rounded-md border border-blue-200 bg-white px-2 py-1 pr-8 text-[13px] font-bold text-gray-900 shadow-sm outline-none focus:ring-2 focus:ring-blue-100"
                      placeholder="搜索选择客户"
                      @focus="openSigningCustomerPicker"
                      @input="onSigningCustomerSearchInput($event.target.value)"
                      @keydown="onSigningCustomerKeydown"
                    />
                    <button v-if="draft.signingCustomerName" type="button" class="absolute right-1 top-1 rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700" title="清空签订单位" aria-label="清空签订单位" @mousedown.prevent @click="clearSigningCustomer"><X class="h-3.5 w-3.5" /></button>
                    <div v-if="signingCustomerFocused" data-keyboard-menu class="crm-phone-opp-customer-menu absolute left-0 right-0 top-full z-[120] mt-1 flex max-h-[252px] flex-col overflow-hidden rounded-xl border border-gray-200 bg-white shadow-lg" @wheel.stop>
                      <div data-keyboard-scroll class="flex-1 overflow-y-auto" style="scrollbar-width:none">
                        <button
                          v-if="canCreateSigningCustomer"
                          type="button"
                          class="crm-phone-opp-customer-option flex w-full items-center gap-2 border-b border-gray-100 px-3 py-2 text-left text-sm font-medium text-blue-600 transition-colors hover:bg-blue-50"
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
                          class="crm-phone-opp-customer-option w-full px-3 py-2 text-left text-sm transition-colors"
                          :class="signingCustomerActiveIndex === index ? 'bg-blue-50' : 'hover:bg-blue-50'"
                          @mousedown.prevent
                          @click="selectSigningCustomer(customer)"
                        >
                          <div class="truncate font-medium text-gray-800">{{ customer.name }}</div>
                          <div class="truncate text-xs text-gray-400">{{ customerDisplayAddress(customer) }} · {{ customer.owner || '-' }}</div>
                        </button>
                        <div v-if="signingCustomerLoading" class="px-4 py-3 text-center text-sm text-gray-400">搜索中...</div>
                        <div v-else-if="!signingCustomerSuggestions.length && !canCreateSigningCustomer" class="px-4 py-3 text-center text-sm text-gray-400">无匹配客户</div>
                      </div>
                    </div>
                  </div>
                  <button
                    v-else
                    type="button"
                    class="block max-w-full truncate text-left text-[13px] font-bold text-blue-600 transition-colors hover:text-blue-700 hover:underline disabled:cursor-default disabled:text-gray-900 disabled:no-underline"
                    :disabled="!opportunitySigningCustomerDisplayName(selectedOpp)"
                    @click="openOpportunitySigningCustomerDetail(selectedOpp)"
                  >
                    {{ opportunitySigningCustomerDisplayName(selectedOpp) || '-' }}
                  </button>
                </div>
                <div class="rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">签订单位省市区域</p>
                  <p class="truncate text-[13px] font-bold text-gray-900">{{ isEditing && draft ? customerDisplayAddress(signingCustomerByDraft()) : customerDisplayAddress(getEffectiveSigningCustomer(selectedOpp)) }}</p>
                </div>
                <div v-if="shouldShowDealerFields()" data-field="dealerCustomerName" class="rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">经销商用户</p>
                  <div v-if="isEditing && draft && canEditOpportunityCustomerData" class="crm-phone-opp-customer-picker relative" data-dealer-customer-picker @mousedown.stop @click.stop>
                    <input
                      :value="dealerCustomerFocused ? dealerCustomerSearch : draft.dealerCustomerName"
                      aria-label="经销商用户"
                      class="crm-phone-opp-customer-input w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-bold text-gray-900 shadow-sm outline-none focus:ring-2 focus:ring-blue-100"
                      placeholder="搜索选择经销商"
                      @focus="openDealerCustomerPicker"
                      @input="onDealerCustomerSearchInput($event.target.value)"
                      @keydown="onDealerCustomerKeydown"
                    />
                    <button v-if="draft.dealerCustomerName" type="button" class="absolute right-1 top-1 rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700" title="清空" @mousedown.prevent @click="clearDealerCustomer"><X class="h-3.5 w-3.5" /></button>
                    <div v-if="dealerCustomerFocused" data-keyboard-menu class="crm-phone-opp-customer-menu absolute left-0 right-0 top-full z-[120] mt-1 flex max-h-[252px] flex-col overflow-hidden rounded-xl border border-gray-200 bg-white shadow-lg" @wheel.stop>
                      <div data-keyboard-scroll class="flex-1 overflow-y-auto" style="scrollbar-width:none">
                        <button
                          v-if="canCreateDealerCustomer"
                          type="button"
                          class="crm-phone-opp-customer-option flex w-full items-center gap-2 border-b border-gray-100 px-3 py-2 text-left text-sm font-medium text-blue-600 transition-colors hover:bg-blue-50"
                          @mousedown.prevent
                          @click="requestCreateDealerCustomer"
                        >
                          <Plus class="h-3.5 w-3.5 shrink-0" />
                          <span class="min-w-0 truncate">{{ dealerCustomerCreateName ? `新增经销商用户：${dealerCustomerCreateName}` : '新增经销商用户' }}</span>
                        </button>
                        <button
                          v-for="(customer, index) in dealerCustomerSuggestions"
                          :key="customer.id"
                          data-keyboard-option
                          type="button"
                          class="crm-phone-opp-customer-option w-full px-3 py-2 text-left text-sm transition-colors"
                          :class="dealerCustomerActiveIndex === index ? 'bg-blue-50' : 'hover:bg-blue-50'"
                          @mousedown.prevent
                          @click="selectDealerCustomer(customer)"
                        >
                          <div class="truncate font-medium text-gray-800">{{ customer.name }}</div>
                          <div class="truncate text-xs text-gray-400">{{ customerDisplayAddress(customer) }} · {{ customer.owner || '-' }}</div>
                        </button>
                        <div v-if="dealerCustomerLoading" class="px-4 py-3 text-center text-sm text-gray-400">搜索中...</div>
                        <div v-else-if="!dealerCustomerSuggestions.length && !canCreateDealerCustomer" class="px-4 py-3 text-center text-sm text-gray-400">无匹配经销商</div>
                      </div>
                    </div>
                  </div>
                  <p v-else class="truncate text-[13px] font-bold text-gray-900">{{ getEffective(selectedOpp).dealerCustomerName || '-' }}</p>
                </div>
                <div v-if="shouldShowDealerFields()" class="rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">经销商省市区域</p>
                  <p class="truncate text-[13px] font-bold text-gray-900">{{ isEditing && draft ? customerDisplayAddress({ province: draft.dealerCustomerProvince, city: draft.dealerCustomerCity }) : customerDisplayAddress({ province: getEffective(selectedOpp).dealerCustomerProvince, city: getEffective(selectedOpp).dealerCustomerCity }) }}</p>
                </div>
                <div v-if="shouldShowCustomerPartnerLists()" class="col-span-2 rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <div class="mb-1.5 flex items-center justify-between">
                    <p class="text-[12px] font-medium text-gray-500">终端用户关键人</p>
                    <span class="text-[11px] text-gray-400">{{ canEditOpportunityContacts ? (selectedOpportunityCustomerId() ? '单选联系人' : '请先选择客户') : '只读' }}</span>
                  </div>
                  <template v-if="showOpportunityContactsTable">
                    <div class="crm-data-scroll overflow-auto rounded-lg border border-gray-200 bg-white" :class="canEditOpportunityContacts ? 'cursor-grab active:cursor-grabbing' : ''" style="scrollbar-width:none" @mousedown="tableDragStart" @mousemove="tableDragMove" @mouseup="tableDragEnd" @mouseleave="tableDragEnd">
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
                          <tr
                            v-for="ct in displayedOpportunityContactRows"
                            :key="ct.id"
                            class="group"
                            :class="[canEditOpportunityContacts ? 'cursor-pointer hover:bg-blue-50' : '', oppContactEditor.selectedId === ct.id ? 'bg-blue-50/70' : '']"
                            @click="selectOppContactRow($event, ct.id)"
                          >
                            <td class="sticky left-0 z-10 border-b border-r border-gray-200 bg-white px-2 py-2 text-center shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                              <button type="button" class="inline-flex h-4 w-4 items-center justify-center rounded-full border transition-colors" :class="oppContactEditor.selectedId === ct.id ? 'border-blue-500 bg-blue-500 text-white' : 'border-gray-300 bg-white text-transparent'" :disabled="!canEditOpportunityContacts" data-opp-contact-action @click.stop="selectOppContact(ct.id)">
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
                                  <button class="rounded bg-red-50 p-1 text-red-600 hover:bg-red-100" title="确认删除" data-opp-contact-action @click.stop="deleteOppContact(ct.id)"><Check class="h-3.5 w-3.5" /></button>
                                  <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" data-opp-contact-action @click.stop="oppContactEditor.confirmDeleteId = null"><X class="h-3.5 w-3.5" /></button>
                                </template>
                                <template v-else>
                                  <button class="rounded bg-green-50 p-1 text-green-600 hover:bg-green-100" title="保存" data-opp-contact-action @click.stop="saveOppContactEdit"><Check class="h-3.5 w-3.5" /></button>
                                  <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" data-opp-contact-action @click.stop="cancelOppContactEdit"><X class="h-3.5 w-3.5" /></button>
                                  <button class="rounded p-1 text-red-500 hover:bg-red-50" title="删除" data-opp-contact-action @click.stop="oppContactEditor.confirmDeleteId = ct.id"><Trash2 class="h-3.5 w-3.5" /></button>
                                </template>
                              </div>
                              <button v-else-if="canEditOpportunityContacts && !oppContactEditor.newContact" class="mx-auto flex rounded bg-blue-50 p-1 text-blue-600 hover:bg-blue-100" title="编辑" data-opp-contact-action @click.stop="startOppContactEdit(ct)">
                                <Pencil class="h-3.5 w-3.5" />
                              </button>
                              <span v-else class="text-xs text-gray-300">-</span>
                            </td>
                          </tr>
                          <tr v-if="canEditOpportunityContacts && oppContactEditor.newContact" class="bg-blue-50">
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
                          <tr v-else-if="canEditOpportunityContacts && selectedOpportunityCustomerId() && !oppContactEditor.editingId" class="cursor-pointer border-t border-dashed border-gray-200 hover:bg-blue-50/40" @click="startNewOppContact">
                            <td colspan="6" class="px-3 py-2 text-center text-xs font-medium text-blue-600">
                              <span class="inline-flex items-center gap-1.5"><Plus class="h-3.5 w-3.5" /> 新增联系人</span>
                            </td>
                          </tr>
                          <tr v-if="!selectedOpportunityCustomerId()">
                            <td colspan="6" class="px-3 py-5 text-center text-xs text-gray-400">选择客户后显示联系人</td>
                          </tr>
                          <tr v-else-if="!displayedOpportunityContactRows.length && !oppContactEditor.newContact">
                            <td colspan="6" class="px-3 py-5 text-center text-xs text-gray-400">{{ canEditOpportunityContacts ? '暂无联系人，可新增' : '暂无联系人' }}</td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </template>
                </div>
                <div v-if="shouldShowCustomerPartnerLists()" class="crm-phone-opp-partner-card crm-phone-opp-integrator-section col-span-2 rounded-2xl border border-gray-100 bg-white p-4 shadow-sm">
                  <div class="mb-3 flex items-center justify-between gap-3">
                    <div class="flex items-center gap-2"><div class="h-3.5 w-1 rounded-full bg-blue-500" /><h4 class="text-[12px] font-semibold uppercase tracking-wide text-gray-800">经销商</h4></div>
                  </div>
                  <div class="crm-data-scroll crm-phone-opp-mobile-table cursor-grab overflow-visible rounded-xl border border-gray-100/80 active:cursor-grabbing" style="scrollbar-width:none" @mousedown="tableDragStart" @mousemove="tableDragMove" @mouseup="tableDragEnd" @mouseleave="tableDragEnd">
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
                        <tr v-for="row in displayIntegrators(selectedOpp.id)" :key="row.id" :data-integrator-row="row.id" class="border-b border-gray-50 text-gray-800 transition-colors last:border-0 hover:bg-blue-50/30">
                          <td class="whitespace-nowrap px-3 py-2.5">
                            <input
                              v-if="canEditOpportunityChildren && editingIntegratorId === row.id"
                              :value="row.name"
                              class="w-full rounded-md border bg-white px-2 py-1 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100"
                              :class="hasIntegratorFieldError(row.id, 'name') ? 'border-red-400 ring-2 ring-red-100' : 'border-blue-200'"
                              placeholder="请输入经销商名称"
                              @input="updateIntegrator(selectedOpp.id, row.id, 'name', $event.target.value)"
                            />
                            <span v-else class="block max-w-full truncate font-medium text-gray-700" :title="row.name">{{ row.name || '-' }}</span>
                          </td>
                          <td class="px-3 py-2.5"><CrmSearchableSelect v-if="canEditOpportunityChildren && editingIntegratorId === row.id" :model-value="row.ability" :options="['较强', '一般', '较弱']" :invalid="hasIntegratorFieldError(row.id, 'ability')" aria-label="经销商能力" @change="updateIntegrator(selectedOpp.id, row.id, 'ability', $event)" /><span v-else class="inline-flex items-center rounded-md bg-gray-50 px-2 py-0.5 text-xs text-gray-600">{{ row.ability || '-' }}</span></td>
                          <td class="px-3 py-2.5"><CrmSearchableSelect v-if="canEditOpportunityChildren && editingIntegratorId === row.id" :model-value="row.accept" :options="['是', '否']" :invalid="hasIntegratorFieldError(row.id, 'accept')" aria-label="经销商接受情况" @change="updateIntegrator(selectedOpp.id, row.id, 'accept', $event)" /><span v-else class="inline-flex items-center rounded-md px-2 py-0.5 text-xs" :class="row.accept === '是' ? 'bg-green-50 text-green-600' : row.accept === '否' ? 'bg-red-50 text-red-600' : 'bg-gray-50 text-gray-500'">{{ row.accept || '-' }}</span></td>
                          <td class="px-3 py-2.5"><CrmSearchableSelect v-if="canEditOpportunityChildren && editingIntegratorId === row.id" :model-value="row.vote" :options="['是', '否']" :invalid="hasIntegratorFieldError(row.id, 'vote')" aria-label="经销商认投情况" @change="updateIntegrator(selectedOpp.id, row.id, 'vote', $event)" /><span v-else class="inline-flex items-center rounded-md px-2 py-0.5 text-xs" :class="row.vote === '是' ? 'bg-green-50 text-green-600' : row.vote === '否' ? 'bg-red-50 text-red-600' : 'bg-gray-50 text-gray-500'">{{ row.vote || '-' }}</span></td>
                          <td class="px-3 py-2.5">
                            <div v-if="canEditOpportunityChildren && editingIntegratorId === row.id" class="flex items-center gap-1.5">
                              <button class="shrink-0 rounded-md bg-green-50 p-1.5 text-green-600 transition-colors hover:bg-green-100" @click="finishIntegratorEdit(selectedOpp.id, row.id)"><Check class="h-3.5 w-3.5" /></button>
                              <button class="shrink-0 rounded-md p-1.5 text-red-500 transition-colors hover:bg-red-50 hover:text-red-600" @click="deleteIntegrator(selectedOpp.id, row.id)"><Trash2 class="h-3.5 w-3.5" /></button>
                            </div>
                            <button v-else-if="canEditOpportunityChildren && !integratorEditing" class="shrink-0 rounded-md bg-blue-50/50 p-1.5 text-blue-600 transition-colors hover:bg-blue-100" @click="editingIntegratorId = row.id"><Pencil class="h-3.5 w-3.5" /></button>
                            <span v-else class="text-xs text-gray-300">-</span>
                          </td>
                        </tr>
                        <tr v-if="canEditOpportunityChildren && !integratorEditing" class="crm-phone-opp-add-row group cursor-pointer border-t border-dashed border-gray-200 transition-colors hover:bg-blue-50/40" @click="addIntegrator(selectedOpp.id)">
                          <td colspan="5" class="px-3 py-2.5"><div class="flex items-center justify-center gap-2 text-gray-400 transition-colors group-hover:text-blue-600"><div class="rounded-full bg-gray-100 p-1 transition-colors group-hover:bg-blue-100"><Plus class="h-3.5 w-3.5" /></div><span class="text-sm font-medium">添加经销商</span></div></td>
                        </tr>
                        <tr v-else-if="!displayIntegrators(selectedOpp.id).length" class="crm-phone-opp-empty-row">
                          <td colspan="5">暂无经销商</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>

                <div v-if="shouldShowCustomerPartnerLists()" class="crm-phone-opp-partner-card crm-phone-opp-competitor-section col-span-2 rounded-2xl border border-gray-100 bg-white p-4 shadow-sm">
                  <div class="mb-3 flex items-center gap-2"><div class="h-3.5 w-1 rounded-full bg-blue-500" /><h4 class="text-[12px] font-semibold uppercase tracking-wide text-gray-800">竞品情况</h4></div>
                  <div class="crm-data-scroll crm-phone-opp-mobile-table cursor-grab overflow-auto rounded-xl border border-gray-100/80 active:cursor-grabbing" style="scrollbar-width:none" @mousedown="tableDragStart" @mousemove="tableDragMove" @mouseup="tableDragEnd" @mouseleave="tableDragEnd">
                    <table class="w-full select-none text-sm">
                      <thead class="bg-gray-50/80">
                        <tr class="border-b border-gray-100 text-xs text-gray-500"><th class="px-3 py-2.5 text-left font-medium">竞品厂商</th><th class="px-3 py-2.5 text-left font-medium">竞品跟进情况及价格</th><th class="w-24 px-3 py-2.5 text-left font-medium">操作</th></tr>
                      </thead>
                      <tbody>
                        <tr v-for="row in displayCompetitors(selectedOpp.id)" :key="row.id" class="border-b border-gray-50 text-gray-800 transition-colors last:border-0 hover:bg-blue-50/30">
                          <td class="whitespace-nowrap px-3 py-2.5"><input v-if="canEditOpportunityChildren && editingCompetitorId === row.id" :value="row.vendor" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" @input="updateCompetitor(selectedOpp.id, row.id, 'vendor', $event.target.value)" /><span v-else class="font-medium"><span class="crm-scroll-x" style="--crm-scroll-width: 10rem" :title="row.vendor"><span class="crm-scroll-x__inner">{{ row.vendor }}</span></span></span></td>
                          <td class="whitespace-nowrap px-3 py-2.5"><input v-if="canEditOpportunityChildren && editingCompetitorId === row.id" :value="row.detail" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" @input="updateCompetitor(selectedOpp.id, row.id, 'detail', $event.target.value)" /><span v-else class="text-gray-600"><span class="crm-scroll-x" style="--crm-scroll-width: 16rem" :title="row.detail"><span class="crm-scroll-x__inner">{{ row.detail }}</span></span></span></td>
                          <td class="px-3 py-2.5">
                            <div v-if="canEditOpportunityChildren && editingCompetitorId === row.id" class="flex items-center gap-1.5">
                              <button class="shrink-0 rounded-md bg-green-50 p-1.5 text-green-600 transition-colors hover:bg-green-100" @click="finishCompetitorEdit"><Check class="h-3.5 w-3.5" /></button>
                              <button class="shrink-0 rounded-md p-1.5 text-red-500 transition-colors hover:bg-red-50 hover:text-red-600" @click="deleteCompetitor(selectedOpp.id, row.id)"><Trash2 class="h-3.5 w-3.5" /></button>
                            </div>
                            <button v-else-if="canEditOpportunityChildren && !competitorEditing" class="shrink-0 rounded-md bg-blue-50/50 p-1.5 text-blue-600 transition-colors hover:bg-blue-100" @click="editingCompetitorId = row.id"><Pencil class="h-3.5 w-3.5" /></button>
                            <span v-else class="text-xs text-gray-300">-</span>
                          </td>
                        </tr>
                        <tr v-if="canEditOpportunityChildren && !competitorEditing" class="crm-phone-opp-add-row group cursor-pointer border-t border-dashed border-gray-200 transition-colors hover:bg-blue-50/40" @click="addCompetitor(selectedOpp.id)">
                          <td colspan="3" class="px-3 py-2.5"><div class="flex items-center justify-center gap-2 text-gray-400 transition-colors group-hover:text-blue-600"><div class="rounded-full bg-gray-100 p-1 transition-colors group-hover:bg-blue-100"><Plus class="h-3.5 w-3.5" /></div><span class="text-sm font-medium">添加竞品</span></div></td>
                        </tr>
                        <tr v-else-if="!displayCompetitors(selectedOpp.id).length" class="crm-phone-opp-empty-row">
                          <td colspan="3">暂无竞品情况</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>

              </div>
            </div>

            <div class="h-4" />
          </div>

          <div v-if="opportunityDrawerError" class="crm-phone-opp-drawer-error">
            {{ opportunityDrawerError }}
          </div>
          <div class="crm-phone-opp-footer z-10 flex shrink-0 justify-center gap-2 border-t border-gray-100 bg-white px-4 py-2 shadow-[0_-4px_20px_-8px_rgba(0,0,0,0.05)]">
            <template v-if="isEditing">
              <button class="crm-phone-bottom-primary-button flex-1" :disabled="savingOpportunity" @click="validateAndSave">{{ savingOpportunity ? '保存中...' : '保存' }}</button>
              <button class="crm-phone-bottom-secondary-button flex-1" :disabled="savingOpportunity" @click="requestCancelEdit">取消</button>
            </template>
            <template v-else-if="opportunityRecycleMode">
              <button v-if="isPersistedOpportunityId(selectedOpp.id)" class="crm-phone-bottom-secondary-button flex-1" @click="opportunityHistoryOpen = true">
                <span class="inline-flex items-center gap-1.5"><History class="h-3.5 w-3.5" />历史</span>
              </button>
              <button v-if="!solutionOnlyMode && canEditSelectedOpportunity" class="crm-phone-bottom-primary-button flex-1" :disabled="restoringOpportunityId === selectedOpp.id" @click="restoreDeletedOpportunity(selectedOpp)">
                <span class="inline-flex items-center gap-1.5"><RotateCcw class="h-3.5 w-3.5" />{{ restoringOpportunityId === selectedOpp.id ? '恢复中...' : '恢复' }}</span>
              </button>
            </template>
            <template v-else>
              <button v-if="isPersistedOpportunityId(selectedOpp.id)" class="crm-phone-bottom-secondary-button flex-1" @click="opportunityHistoryOpen = true">
                <span class="inline-flex items-center gap-1.5"><History class="h-3.5 w-3.5" />历史</span>
              </button>
              <button v-if="canDeleteSelectedOpportunity && deleteConfirmOpen" class="crm-phone-bottom-danger-button flex-1" :disabled="deletingOpportunity" @click="confirmDeleteOpportunity">{{ deletingOpportunity ? '删除中...' : '确认删除' }}</button>
              <button v-if="canDeleteSelectedOpportunity && deleteConfirmOpen" class="crm-phone-bottom-secondary-button flex-1" :disabled="deletingOpportunity" @click="deleteConfirmOpen = false">取消删除</button>
              <button v-else-if="canDeleteSelectedOpportunity && isPersistedOpportunityId(selectedOpp.id)" class="crm-phone-bottom-danger-button flex-1" @click="deleteConfirmOpen = true">删除</button>
              <button v-if="canEditSelectedOpportunity" class="crm-phone-bottom-primary-button flex-1" @click="startEdit">编辑</button>
            </template>
          </div>
        </div>
      </div>
    </Teleport>

    <CrmHistoryDrawer
      :open="opportunityHistoryOpen"
      module="opportunity"
      :target-id="selectedOpp?.id || ''"
      :title="selectedOpp?.name || '商机记录'"
      @close="opportunityHistoryOpen = false"
    />

    <CrmCustomerManagement
      drawer-only
      sub-page="crm-customer-list"
      :detail-target="customerDetailTarget"
      :create-request="customerCreateRequest"
      :external-customers="customerRows"
      :crm-departments="crmDepartmentScope"
      :enabled-crm-departments="crmEnabledDepartmentOrder"
      :read-only="opportunityReadOnlyMode || solutionOnlyMode"
      @customer-created="handleOpportunityCustomerCreated"
      @close="customerDetailTarget = null; customerCreateRequest = null"
    />

    <div v-if="opportunityRequiredToastOpen" class="crm-phone-required-toast">
      还有必填项未填
    </div>

    <Teleport to="body">
      <div v-if="closeConfirmOpen" class="crm-phone-confirm-mask" v-backdrop-dismiss="cancelCloseOpportunity">
        <div class="crm-phone-confirm-card" @click.stop>
          <div class="crm-phone-confirm-title">是否放弃修改</div>
          <p class="crm-phone-confirm-text">当前商机信息存在未保存的修改，关闭后这些内容不会保留。</p>
          <div class="crm-phone-confirm-actions">
            <button class="crm-phone-confirm-button crm-phone-confirm-button-primary" @click="cancelCloseOpportunity">继续编辑</button>
            <button class="crm-phone-confirm-button crm-phone-confirm-button-danger" @click="confirmCloseOpportunity">确认放弃</button>
          </div>
        </div>
      </div>
    </Teleport>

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
      <div v-if="deltaDrawerStage" class="crm-phone-opp-sheet-wrap fixed inset-0 z-[100] flex justify-end">
        <div class="absolute inset-0 bg-black/20 transition-opacity" v-backdrop-dismiss="() => { deltaDrawerStage = null }" />
        <div class="crm-drawer-slide-in relative flex h-full w-full flex-col bg-[#f8fafc] shadow-2xl md:w-1/2">
          <div class="flex shrink-0 items-center justify-between border-b border-gray-100 bg-white px-6 py-5">
            <div>
              <h3 class="flex items-center gap-2 text-lg font-bold text-gray-900">
                <Calendar class="h-5 w-5 text-blue-500" />
                「{{ deltaDrawerStage }}」阶段金额变化详情
              </h3>
              <p class="mt-1 text-sm text-gray-500">
                近7天变化总计：<span class="font-bold" :class="(stageRecentDelta[deltaDrawerStage] || 0) >= 0 ? 'text-emerald-600' : 'text-red-600'">{{ (stageRecentDelta[deltaDrawerStage] || 0) > 0 ? '+' : '' }}{{ (stageRecentDelta[deltaDrawerStage] || 0).toFixed(1) }}万</span>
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

<style scoped>
.crm-phone-opp-page {
  display: flex;
  height: 100%;
  min-height: 0;
  flex-direction: column;
  overflow: hidden;
  background: #f1f5f9;
}

.crm-phone-opp-toolbar {
  position: relative;
  z-index: 20;
  flex-shrink: 0;
  border-bottom: 1px solid rgba(203, 213, 225, 0.66);
  background: rgba(248, 250, 252, 0.98);
  padding: 0.36rem 0.5rem 0.45rem;
  box-shadow: 0 8px 22px rgba(148, 163, 184, 0.12);
}

.crm-phone-opp-actions,
.crm-phone-opp-list-actions {
  display: flex;
  align-items: center;
  gap: 0.38rem;
}

.crm-phone-opp-list-actions {
  justify-content: flex-end;
}

.crm-phone-opp-search {
  display: flex;
  min-width: 0;
  height: 2.25rem;
  flex: 1;
  align-items: center;
  gap: 0.42rem;
  border-radius: 7px;
  border: 1px solid #dbe4ee;
  background: #ffffff;
  padding: 0 0.58rem;
  color: #94a3b8;
  box-shadow: inset 0 1px 2px rgba(15, 23, 42, 0.03);
}

.crm-phone-opp-search.is-active {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #2563eb;
}

.crm-phone-opp-search input {
  min-width: 0;
  flex: 1;
  border: 0;
  background: transparent;
  color: #0f172a;
  font-size: 0.84rem;
  font-weight: 650;
  outline: none;
}

.crm-phone-opp-search input::placeholder {
  color: #94a3b8;
  font-weight: 500;
}

.crm-phone-opp-search button,
.crm-phone-opp-icon-btn,
.crm-phone-opp-star {
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.crm-phone-opp-icon-btn {
  height: 2.25rem;
  width: 2.25rem;
  flex-shrink: 0;
  border-radius: 7px;
  border: 1px solid #dbe4ee;
  background: #ffffff;
  color: #64748b;
  box-shadow: 0 4px 12px rgba(148, 163, 184, 0.1);
}

.crm-phone-opp-icon-btn.is-active {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #2563eb;
}

.crm-phone-opp-icon-btn svg {
  fill: transparent;
  stroke: currentColor;
}

.crm-phone-opp-icon-btn.is-starred {
  border-color: #fde68a;
  background: #fffbeb;
  color: #f59e0b;
}

.crm-phone-opp-icon-btn.is-starred svg {
  fill: #facc15;
  stroke: #f59e0b;
}

.crm-phone-opp-primary-btn,
.crm-phone-opp-reset-btn,
.crm-phone-opp-filter-toggle {
  display: inline-flex;
  height: 2.25rem;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  gap: 0.26rem;
  border-radius: 7px;
  padding: 0 0.62rem;
  font-size: 0.8rem;
  font-weight: 800;
}

.crm-phone-opp-primary-btn {
  background: #2563eb;
  color: #ffffff;
  box-shadow: 0 8px 18px rgba(37, 99, 235, 0.22);
}

.crm-phone-opp-reset-btn {
  border: 1px solid #fed7aa;
  background: #fff7ed;
  color: #c2410c;
}

.crm-phone-opp-filter-toggle {
  position: relative;
  border: 1px solid #dbe4ee;
  background: #ffffff;
  color: #334155;
  box-shadow: 0 4px 12px rgba(148, 163, 184, 0.1);
}

.crm-phone-opp-filter-toggle.is-active {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
}

.crm-phone-opp-filter-badge {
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
  font-weight: 800;
}

.crm-phone-opp-filter-panel {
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
  overflow: visible;
  box-shadow: 0 12px 22px rgba(15, 23, 42, 0.12);
}

.crm-phone-opp-filter-panel .crm-filter-trigger {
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
  color: rgb(71 85 105);
  font-size: 0.74rem;
  line-height: 1rem;
  font-weight: 700;
  box-shadow: 0 8px 18px rgba(148, 163, 184, 0.09);
}

.crm-phone-opp-filter-panel .crm-filter-trigger.is-active,
.crm-phone-opp-filter-panel .crm-filter-trigger.is-open {
  border-color: rgba(56, 189, 248, 0.5);
  background: rgba(240, 249, 255, 0.98);
  color: rgb(3 105 161);
}

.crm-phone-opp-filter-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.5rem;
}

.crm-phone-opp-filter-trigger {
  min-height: 2.18rem;
  width: 100%;
  align-items: center;
  justify-content: space-between;
  gap: 0.45rem;
  border-radius: 5px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.98), rgba(248, 250, 252, 0.96));
  padding: 0.46rem 0.62rem;
  color: rgb(71 85 105);
  font-size: 0.74rem;
  line-height: 1rem;
  font-weight: 700;
  box-shadow: 0 8px 18px rgba(148, 163, 184, 0.09);
}

.crm-phone-opp-filter-trigger.is-active,
.crm-phone-opp-filter-trigger.is-open {
  border-color: rgba(56, 189, 248, 0.5);
  background: rgba(240, 249, 255, 0.98);
  color: rgb(3 105 161);
}

.crm-phone-opp-menu {
  left: 0;
  z-index: 90;
  width: min(18rem, calc(100vw - 2.25rem));
  min-width: 0;
  max-width: calc(100vw - 2.25rem);
  max-height: 16rem;
  overflow-y: auto;
}

.crm-phone-opp-filter:nth-child(2n) .crm-phone-opp-menu,
.crm-phone-opp-filter[data-view-filter-key="dept"] .crm-phone-opp-menu,
.crm-phone-opp-filter[data-view-filter-key="orderType"] .crm-phone-opp-menu,
.crm-phone-opp-filter[data-opp-filter-key="stage"] .crm-phone-opp-menu,
.crm-phone-opp-filter[data-opp-filter-key="dept"] .crm-phone-opp-menu {
  right: 0;
  left: auto;
}

.crm-phone-opp-stage-rail {
  display: flex;
  gap: 0.44rem;
  margin-top: 0.45rem;
  overflow-x: auto;
  padding: 0.02rem 0.02rem 0.12rem;
  scrollbar-width: none;
}

.crm-phone-opp-stage-rail::-webkit-scrollbar,
.crm-phone-opp-scroll::-webkit-scrollbar {
  display: none;
}

.crm-phone-opp-stage-chip {
  display: inline-flex;
  min-width: min(10rem, 44vw);
  max-width: min(10.8rem, 48vw);
  flex-shrink: 0;
  flex-direction: column;
  align-items: stretch;
  gap: 0.24rem;
  border-radius: 8px;
  border-width: 1px;
  padding: 0.44rem 0.52rem;
  text-align: left;
  font-size: 0.72rem;
  font-weight: 800;
  box-shadow: 0 5px 14px rgba(148, 163, 184, 0.08);
  transition: border-color 0.16s ease, box-shadow 0.16s ease, transform 0.16s ease;
}

.crm-phone-opp-stage-chip.is-active {
  border-color: rgba(37, 99, 235, 0.62);
  box-shadow: 0 7px 18px rgba(37, 99, 235, 0.18);
  transform: translateY(-1px);
}

.crm-phone-opp-stage-chip-main {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 0.34rem;
}

.crm-phone-opp-stage-chip-main strong {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.82rem;
  font-weight: 900;
}

.crm-phone-opp-stage-chip-main b {
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.82);
  padding: 0.02rem 0.36rem;
  color: #334155;
  font-size: 0.72rem;
  font-weight: 850;
}

.crm-phone-opp-stage-chip-money {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 0.06rem;
  color: #64748b;
  font-size: 0.68rem;
  line-height: 1.12;
  font-weight: 700;
}

.crm-phone-opp-stage-chip-money em {
  color: #475569;
  font-style: normal;
}

.crm-phone-opp-stage-chip-delta {
  display: inline-flex;
  width: max-content;
  max-width: 100%;
  align-items: center;
  gap: 0.12rem;
  border-radius: 6px;
  border: 1px solid;
  padding: 0.12rem 0.34rem;
  font-size: 0.68rem;
  line-height: 1;
  font-weight: 850;
}

.crm-phone-opp-stage-chip-delta.is-up {
  border-color: #bbf7d0;
  background: rgba(240, 253, 244, 0.9);
  color: #16a34a;
}

.crm-phone-opp-stage-chip-delta.is-down {
  border-color: #fecdd3;
  background: rgba(255, 241, 242, 0.9);
  color: #e11d48;
}

.crm-phone-opp-scroll {
  min-height: 0;
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 0.55rem 0.5rem 0.75rem;
  background: #f1f5f9;
  scrollbar-width: none;
}

.crm-phone-opp-stage-section {
  margin-bottom: 0.36rem;
}

.crm-phone-opp-stage-head {
  position: sticky;
  top: 0;
  z-index: 5;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.6rem;
  margin-bottom: 0.42rem;
  border-radius: 8px;
  border-width: 1px;
  padding: 0.48rem 0.58rem;
  box-shadow: 0 6px 16px rgba(148, 163, 184, 0.1);
}

.crm-phone-opp-stage-head h3 {
  margin: 0;
  font-size: 0.9rem;
  font-weight: 850;
  line-height: 1.15;
}

.crm-phone-opp-stage-head p {
  margin-top: 0.16rem;
  color: #64748b;
  font-size: 0.72rem;
  font-weight: 650;
}

.crm-phone-opp-stage-count {
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.78);
  padding: 0.04rem 0.42rem;
  color: #334155;
  font-size: 0.72rem;
  font-weight: 850;
}

.crm-phone-opp-delta-btn {
  display: inline-flex;
  height: 1.7rem;
  flex-shrink: 0;
  align-items: center;
  gap: 0.12rem;
  border-radius: 6px;
  border: 1px solid;
  padding: 0 0.42rem;
  font-size: 0.72rem;
  font-weight: 800;
}

.crm-phone-opp-delta-btn.is-up {
  border-color: #bbf7d0;
  background: #f0fdf4;
  color: #16a34a;
}

.crm-phone-opp-delta-btn.is-down {
  border-color: #fecdd3;
  background: #fff1f2;
  color: #e11d48;
}

.crm-phone-opp-card {
  position: relative;
  margin-bottom: 0.5rem;
  overflow: hidden;
  border-radius: 8px;
  border: 1px solid rgba(226, 232, 240, 0.96);
  background: #ffffff;
  padding: 0.62rem;
  box-shadow: 0 8px 18px rgba(148, 163, 184, 0.14);
}

.crm-phone-opp-card::before {
  position: absolute;
  inset: 0 auto 0 0;
  width: 3px;
  background: linear-gradient(180deg, #60a5fa, #bfdbfe);
  content: "";
}

.crm-phone-opp-card.is-failed::before {
  background: linear-gradient(180deg, #fb7185, #fecdd3);
}

.crm-phone-opp-card-head {
  display: flex;
  align-items: flex-start;
  gap: 0.5rem;
  padding-left: 0.1rem;
}

.crm-phone-opp-card-head h4 {
  margin: 0;
  color: #1d4ed8;
  font-size: 0.98rem;
  font-weight: 850;
  line-height: 1.35;
}

.crm-phone-opp-card-head p {
  margin-top: 0.18rem;
  overflow: hidden;
  color: #475569;
  font-size: 0.76rem;
  font-weight: 650;
  line-height: 1.25;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-opp-title-tags {
  display: inline-flex;
  align-items: center;
  gap: 0.24rem;
  margin-right: 0.3rem;
  vertical-align: 0.06rem;
}

.crm-phone-opp-card-index {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  border: 1px solid #dbe4ee;
  background: #f8fafc;
  padding: 0.02rem 0.26rem;
  color: #94a3b8;
  font-size: 0.68rem;
  font-weight: 800;
  line-height: 1;
}

.crm-phone-opp-card-side {
  display: flex;
  flex-shrink: 0;
  flex-direction: column;
  align-items: flex-end;
  gap: 0.3rem;
}

.crm-phone-opp-star {
  height: 1.8rem;
  width: 1.8rem;
  border-radius: 7px;
  background: #f8fafc;
  color: #cbd5e1;
}

.crm-phone-opp-star svg {
  color: #cbd5e1;
  fill: transparent;
  stroke: currentColor;
}

.crm-phone-opp-star.is-starred {
  background: #fffbeb;
  color: #f59e0b;
}

.crm-phone-opp-star.is-starred svg {
  color: #f59e0b;
  fill: #facc15;
  stroke: #f59e0b;
}

.crm-phone-opp-new {
  display: inline-flex;
  margin-right: 0;
  transform: translateY(-1px);
  border-radius: 4px;
  border: 1px solid #fed7aa;
  background: #fff7ed;
  padding: 0.02rem 0.26rem;
  color: #ea580c;
  font-size: 0.64rem;
  font-weight: 900;
}

.crm-phone-opp-stage-badge {
  max-width: 5.8rem;
  overflow: hidden;
  border-radius: 6px;
  border-width: 1px;
  padding: 0.18rem 0.4rem;
  font-size: 0.68rem;
  font-weight: 850;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-opp-money-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.36rem;
  margin-top: 0.52rem;
}

.crm-phone-opp-money-row > div {
  min-width: 0;
  border-radius: 7px;
  background: rgba(248, 250, 252, 0.96);
  padding: 0.42rem 0.45rem;
}

.crm-phone-opp-money-row span,
.crm-phone-opp-card > .crm-phone-opp-info-grid span,
.crm-phone-opp-note span {
  display: block;
  color: #64748b;
  font-size: 0.68rem;
  font-weight: 650;
  line-height: 1.1;
}

.crm-phone-opp-money-row b {
  display: block;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #0f172a;
  font-size: 0.82rem;
  font-weight: 850;
  line-height: 1.35;
}

.crm-phone-opp-card > .crm-phone-opp-info-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.34rem 0.45rem;
  margin-top: 0.48rem;
}

.crm-phone-opp-card > .crm-phone-opp-info-grid > div {
  display: flex;
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  gap: 0.45rem;
  border-radius: 6px;
  background: #f8fafc;
  padding: 0.38rem 0.45rem;
}

.crm-phone-opp-card > .crm-phone-opp-info-grid b {
  min-width: 0;
  overflow: hidden;
  color: #334155;
  font-size: 0.74rem;
  font-weight: 800;
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-opp-note {
  margin-top: 0.48rem;
  border-radius: 7px;
  background: #f8fafc;
  padding: 0.45rem 0.5rem;
}

.crm-phone-opp-note p {
  display: -webkit-box;
  margin-top: 0.18rem;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  color: #334155;
  font-size: 0.76rem;
  font-weight: 650;
  line-height: 1.45;
}

.crm-phone-opp-card-foot {
  display: flex;
  flex-wrap: wrap;
  gap: 0.3rem;
  margin-top: 0.48rem;
  border-top: 1px solid rgba(226, 232, 240, 0.78);
  padding-top: 0.42rem;
}

.crm-phone-opp-card-foot span {
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
  border-radius: 6px;
  background: #f8fafc;
  padding: 0.18rem 0.42rem;
  color: #64748b;
  font-size: 0.7rem;
  font-weight: 750;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-opp-empty {
  display: flex;
  min-height: 4.6rem;
  align-items: center;
  justify-content: center;
  gap: 0.36rem;
  border-radius: 8px;
  border: 1px dashed #cbd5e1;
  background: rgba(255, 255, 255, 0.72);
  color: #94a3b8;
  font-size: 0.78rem;
  font-weight: 750;
}

.crm-phone-opp-empty.is-large {
  min-height: 12rem;
}

.crm-phone-opp-pagination {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  gap: 0.55rem;
  border-top: 1px solid rgba(203, 213, 225, 0.7);
  background: rgba(255, 255, 255, 0.98);
  padding: 0.5rem 0.62rem;
  box-shadow: 0 -8px 18px rgba(148, 163, 184, 0.12);
}

.crm-phone-opp-pagination > span {
  color: #64748b;
  font-size: 0.75rem;
  font-weight: 750;
}

.crm-phone-opp-page-switch {
  display: inline-flex;
  align-items: center;
  gap: 0.28rem;
  border-radius: 7px;
  background: #f1f5f9;
  padding: 0.18rem;
}

.crm-phone-opp-page-switch button {
  height: 1.85rem;
  border-radius: 6px;
  background: #ffffff;
  padding: 0 0.58rem;
  color: #475569;
  font-size: 0.74rem;
  font-weight: 800;
  box-shadow: 0 2px 6px rgba(148, 163, 184, 0.12);
}

.crm-phone-opp-page-switch button:disabled {
  color: #cbd5e1;
  box-shadow: none;
}

.crm-phone-opp-page-switch b {
  min-width: 3.35rem;
  color: #1d4ed8;
  font-size: 0.74rem;
  font-weight: 850;
  text-align: center;
}

.crm-phone-opp-stats-popover {
  position: absolute;
  left: 0;
  right: 0;
  top: 100%;
  z-index: 46;
  overflow: hidden;
  border-radius: 0;
  border: 0;
  border-top: 1px solid #eef2f7;
  border-bottom: 1px solid #dbe4ee;
  background: #ffffff;
  box-shadow: 0 14px 24px rgba(15, 23, 42, 0.13);
}

.crm-phone-opp-popover-head,
.crm-phone-opp-stats-total {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.42rem;
  padding: 0.58rem 0.7rem;
  color: #0f172a;
  font-size: 0.8rem;
  font-weight: 850;
}

.crm-phone-opp-popover-head {
  border-bottom: 1px solid #f1f5f9;
}

.crm-phone-opp-popover-head > div {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 0.12rem;
}

.crm-phone-opp-popover-head small {
  color: #94a3b8;
  font-size: 0.66rem;
  line-height: 0.9rem;
  font-weight: 600;
}

.crm-phone-opp-popover-head button {
  color: #94a3b8;
}

.crm-phone-opp-stats-table-head {
  display: grid;
  grid-template-columns: minmax(5.8rem, 1.1fr) minmax(4.5rem, 0.8fr) minmax(4.5rem, 0.8fr);
  gap: 0.42rem;
  border-bottom: 1px solid #f1f5f9;
  background: #f8fafc;
  padding: 0.38rem 0.72rem;
  color: #64748b;
  font-size: 0.68rem;
  line-height: 0.92rem;
  font-weight: 800;
}

.crm-phone-opp-stats-table-head span:nth-child(n + 2) {
  text-align: right;
}

.crm-phone-opp-stats-list {
  max-height: min(19rem, 52vh);
  overflow-y: auto;
  padding: 0.34rem 0.46rem;
}

.crm-phone-opp-stats-item {
  display: grid;
  width: 100%;
  grid-template-columns: minmax(5.8rem, 1.1fr) minmax(4.5rem, 0.8fr) minmax(4.5rem, 0.8fr);
  align-items: center;
  gap: 0.42rem;
  border-radius: 6px;
  padding: 0.52rem 0.32rem;
  color: #334155;
  font-size: 0.74rem;
  line-height: 1rem;
  font-weight: 700;
}

.crm-phone-opp-stats-item.is-muted {
  opacity: 0.42;
}

.crm-phone-opp-stats-stage {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 0.42rem;
}

.crm-phone-opp-stats-amount {
  min-width: 0;
  overflow: hidden;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
  font-size: 0.72rem;
  font-weight: 850;
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-opp-check {
  display: inline-flex;
  height: 1rem;
  width: 1rem;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
}

.crm-phone-opp-check.is-checked {
  border-color: #2563eb;
  background: #2563eb;
  color: #ffffff;
}

.crm-phone-opp-stats-total {
  display: grid;
  grid-template-columns: minmax(5.8rem, 1.1fr) minmax(4.5rem, 0.8fr) minmax(4.5rem, 0.8fr);
  border-top: 1px solid #f1f5f9;
  border-bottom: 0;
  background: #f8fafc;
  padding: 0.56rem 0.7rem;
}

.crm-phone-opp-stats-total span {
  min-width: 0;
}

.crm-phone-opp-stats-total span:nth-child(n + 2) {
  text-align: right;
}

.crm-phone-opp-stats-total em {
  display: block;
  color: #94a3b8;
  font-size: 0.62rem;
  line-height: 0.85rem;
  font-style: normal;
  font-weight: 700;
}

.crm-phone-opp-stats-total b {
  display: block;
  min-width: 0;
  overflow: hidden;
  color: #2563eb;
  font-size: 0.72rem;
  line-height: 1rem;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-opp-list-scroll {
  cursor: default !important;
  overflow-y: auto !important;
  overflow-x: hidden !important;
  padding: 0.75rem;
  background: rgb(241 245 249);
}

.crm-opp-list-scroll table,
.crm-opp-list-scroll thead,
.crm-opp-list-scroll tbody,
.crm-opp-list-scroll tr,
.crm-opp-list-scroll td {
  display: block;
  width: 100% !important;
  min-width: 0 !important;
}

.crm-opp-list-scroll colgroup,
.crm-opp-list-scroll thead {
  display: none;
}

.crm-opp-list-scroll tbody {
  display: grid;
  gap: 0.75rem;
}

.crm-opp-list-scroll tr {
  overflow: hidden;
  border-radius: 10px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #ffffff;
  box-shadow: 0 10px 26px rgba(148, 163, 184, 0.12);
}

.crm-opp-list-scroll td {
  position: static !important;
  border: 0 !important;
  background: transparent !important;
  box-shadow: none !important;
  padding: 0.45rem 0.75rem !important;
  text-align: left !important;
  font-size: 0.78rem;
}

.crm-opp-list-scroll td:first-child {
  padding-top: 0.8rem !important;
  color: rgb(100 116 139);
}

.crm-opp-list-scroll td:nth-child(2) {
  padding-bottom: 0.7rem !important;
  font-size: 0.9rem;
  font-weight: 700;
  color: rgb(37 99 235);
}

.crm-opp-list-scroll td:nth-child(n + 3) {
  display: grid;
  grid-template-columns: 6.4rem minmax(0, 1fr);
  gap: 0.55rem;
  align-items: start;
  border-top: 1px solid rgba(241, 245, 249, 0.95) !important;
}

.crm-opp-list-scroll td:nth-child(3)::before {
  content: "终端用户";
}

.crm-opp-list-scroll td:nth-child(4)::before {
  content: "项目总金额";
}

.crm-opp-list-scroll td:nth-child(5)::before {
  content: "项目阶段";
}

.crm-opp-list-scroll td:nth-child(6)::before {
  content: "采购需求";
}

.crm-opp-list-scroll td:nth-child(7)::before {
  content: "教室间数";
}

.crm-opp-list-scroll td:nth-child(8)::before {
  content: "关键人";
}

.crm-opp-list-scroll td:nth-child(9)::before {
  content: "可参与产品";
}

.crm-opp-list-scroll td:nth-child(10)::before {
  content: "无法参与";
}

.crm-opp-list-scroll td:nth-child(11)::before {
  content: "我方金额";
}

.crm-opp-list-scroll td:nth-child(12)::before {
  content: "项目时间";
}

.crm-opp-list-scroll td:nth-child(13)::before {
  content: "竞品厂商";
}

.crm-opp-list-scroll td:nth-child(14)::before {
  content: "竞品跟进";
}

.crm-opp-list-scroll td:nth-child(15)::before {
  content: "经销商";
}

.crm-opp-list-scroll td:nth-child(16)::before {
  content: "渠道能力";
}

.crm-opp-list-scroll td:nth-child(17)::before {
  content: "认可报价";
}

.crm-opp-list-scroll td:nth-child(20)::before {
  content: "认投产品";
}

.crm-opp-list-scroll td:nth-child(n + 3)::before {
  color: rgb(100 116 139);
  font-weight: 500;
}

.crm-opp-list-scroll td:nth-child(n + 3) > * {
  min-width: 0;
  text-align: left !important;
}

.crm-drawer-slide-in {
  width: 100% !important;
  max-width: 560px !important;
  height: 90vh !important;
  max-height: calc(100vh - 10px) !important;
  margin-top: auto !important;
  overflow: hidden;
  border-radius: 14px 14px 0 0;
  border: 1px solid rgba(226, 232, 240, 0.92);
  border-bottom: 0;
}

.crm-phone-opp-sheet-wrap {
  align-items: flex-end !important;
  justify-content: center !important;
}

.crm-phone-opp-detail-mask {
  background: rgba(15, 23, 42, 0.38);
}

.crm-phone-bottom-grip {
  width: 2.2rem;
  height: 0.22rem;
  border-radius: 999px;
  background: rgb(203 213 225);
}

.crm-phone-opp-detail-sheet {
  box-shadow: 0 -14px 34px rgba(15, 23, 42, 0.18);
  animation: crmPhoneOppBottomSheetIn 0.2s ease-out both !important;
}

@keyframes crmPhoneOppBottomSheetIn {
  from {
    transform: translateY(32px);
    opacity: 0.88;
  }

  to {
    transform: translateY(0);
    opacity: 1;
  }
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
  font-size: 1rem;
  line-height: 1.25rem;
  font-weight: 800;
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
  border: 1px solid transparent;
  padding: 0.08rem 0.42rem;
  font-size: 0.68rem;
  line-height: 0.95rem;
  font-weight: 700;
}

.crm-phone-drawer-tag-blue {
  border-color: #bfdbfe !important;
  background: #eff6ff;
  color: #1d4ed8;
}

.crm-phone-drawer-tag-slate {
  border-color: #e2e8f0 !important;
  background: #f8fafc;
  color: #475569;
}

.crm-phone-drawer-close,
.crm-phone-opp-icon-button {
  display: inline-flex;
  height: 2rem;
  width: 2rem;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 7px;
  background: #f1f5f9;
}

.crm-phone-opp-header-actions {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 0.42rem;
}

.crm-phone-opp-stage-wrap {
  flex-shrink: 0;
  border-bottom: 1px solid #e6edf5;
  background: #ffffff;
  padding: 0.45rem 0.65rem 0.4rem;
}

.crm-phone-opp-stage-rail {
  -webkit-overflow-scrolling: touch;
}

.crm-phone-opp-stage-rail::-webkit-scrollbar,
.crm-phone-opp-detail-body::-webkit-scrollbar {
  display: none;
}

.crm-phone-opp-stage-button {
  min-height: 2.28rem;
  border-radius: 6px;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  padding: 0.25rem 0.5rem;
  color: #64748b;
  font-size: 0.72rem;
  line-height: 0.8rem;
  font-weight: 800;
}

.crm-phone-opp-stage-button.is-active {
  border-color: #2563eb;
  background: #2563eb;
  color: #ffffff;
  box-shadow: 0 6px 14px rgba(37, 99, 235, 0.18);
}

.crm-phone-opp-stage-button.is-passed {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
}

.crm-phone-opp-stage-button.is-danger {
  border-color: #ffe4e6;
  background: #fff1f2;
  color: #e11d48;
}

.crm-phone-opp-stage-button.is-danger-active {
  border-color: #f43f5e;
  background: #f43f5e;
  color: #ffffff;
  box-shadow: 0 6px 14px rgba(244, 63, 94, 0.18);
}

.crm-phone-opp-stage-button.is-fail-override {
  border-color: #475569;
  background: #475569;
  color: #ffffff;
}

.crm-phone-opp-stage-line {
  margin-inline: 0.32rem;
  height: 2px;
  min-width: 0.5rem;
  flex: 1 0 0.5rem;
  border-radius: 999px;
  background: #e2e8f0;
}

.crm-phone-opp-stage-line.is-passed {
  background: #60a5fa;
}

.crm-phone-opp-stage-line.is-fail-override {
  background: #cbd5e1;
}

.crm-phone-opp-detail-body {
  display: grid;
  align-content: start;
  gap: 0.72rem;
  min-height: 0;
  overflow-x: hidden;
  background: #f1f5f9 !important;
  padding-left: 0.78rem !important;
  padding-right: 0.78rem !important;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior: contain;
  scrollbar-width: none;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-section-card {
  border-radius: 9px;
  border: 1px solid rgba(226, 232, 240, 0.92);
  background: #ffffff;
  padding: 0.66rem;
  box-shadow:
    0 8px 18px rgba(148, 163, 184, 0.14),
    inset 0 1px 0 rgba(255, 255, 255, 0.86);
}

.crm-phone-opp-detail-sheet .crm-phone-opp-section-title {
  display: flex;
  align-items: center;
  gap: 0.42rem;
  margin-bottom: 0.55rem;
  color: #0f172a;
  font-size: 0.82rem;
  line-height: 1.05rem;
  font-weight: 800;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-section-title::before {
  content: "";
  display: inline-block;
  height: 0.88rem;
  width: 0.2rem;
  border-radius: 999px;
  background: #2563eb;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-grid,
.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid {
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) !important;
  gap: 0.48rem !important;
  margin-top: 0 !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid > div,
.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-row,
.crm-phone-opp-detail-sheet .crm-phone-opp-participant-row {
  min-width: 0;
  border-radius: 7px !important;
  border-color: rgba(226, 232, 240, 0.9) !important;
  background: #ffffff !important;
  box-shadow: 0 3px 8px rgba(148, 163, 184, 0.08) !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid > div {
  display: block !important;
  padding: 0.52rem 0.62rem !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-grid > .col-span-2,
.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid > .col-span-2 {
  grid-column: 1 / -1 !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-row {
  display: flex !important;
  min-height: 3.32rem;
  flex-direction: column !important;
  align-items: stretch !important;
  justify-content: center !important;
  gap: 0.34rem !important;
  padding: 0.48rem 0.5rem !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-label {
  min-width: 0;
  width: 100%;
  flex: 0 0 auto;
  gap: 0.25rem !important;
  justify-content: flex-start;
  white-space: nowrap;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-label svg {
  width: 0.86rem;
  height: 0.86rem;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-label span {
  font-size: 0.7rem !important;
  line-height: 0.92rem;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-picker {
  width: 100% !important;
  flex: none;
  min-width: 0;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-value {
  width: 100% !important;
  flex: none;
  max-width: 100%;
  border-radius: 6px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #f8fafc;
  padding: 0.32rem 0.5rem;
  color: #111827 !important;
  font-size: 0.82rem !important;
  font-weight: 600 !important;
  text-align: left !important;
  box-shadow: inset 0 1px 2px rgba(148, 163, 184, 0.08);
}

.crm-phone-opp-detail-sheet .crm-phone-opp-participant-row {
  display: grid !important;
  grid-template-columns: 4.75rem minmax(0, 1fr);
  gap: 0.42rem;
  align-items: start;
  padding: 0.58rem !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-participant-label {
  min-height: 1.78rem;
  margin-bottom: 0 !important;
  padding-top: 0.32rem;
  white-space: nowrap;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-participant-picker,
.crm-phone-opp-detail-sheet .crm-phone-opp-participant-display {
  min-width: 0;
  min-height: 1.78rem;
  border-radius: 6px !important;
  border-color: rgba(226, 232, 240, 0.95) !important;
  background: #f8fafc !important;
  box-shadow: inset 0 1px 2px rgba(148, 163, 184, 0.08) !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-participant-chip {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  gap: 0.35rem;
  border-radius: 6px !important;
  border: 1px solid rgba(203, 213, 225, 0.95) !important;
  background: #ffffff !important;
  padding: 0.28rem 0.48rem !important;
  color: #111827 !important;
  font-size: 0.82rem !important;
  line-height: 1rem;
  font-weight: 600 !important;
  box-shadow: 0 2px 5px rgba(148, 163, 184, 0.1);
}

.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid > div > p:first-child {
  display: block;
  margin-bottom: 0.28rem;
  color: #64748b;
  font-size: 0.72rem;
  line-height: 0.95rem;
  font-weight: 700;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid > div > p:first-child {
  color: #64748b !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid > div > p:not(:first-child),
.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid > div > span {
  display: block;
  min-width: 0;
  overflow: visible;
  color: #0f172a;
  font-size: 0.86rem;
  line-height: 1.25rem;
  font-weight: 700;
  text-align: left;
  text-overflow: clip;
  white-space: normal;
  word-break: break-word;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid > div > button:not(.crm-filter-trigger) {
  display: block;
  width: 100%;
  min-width: 0;
  overflow: hidden;
  color: #2563eb;
  font-size: 0.86rem;
  line-height: 1.25rem;
  font-weight: 800;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-grid p,
.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid p,
.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid span,
.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-grid span {
  word-break: break-word;
}

.crm-phone-opp-detail-sheet input:not([type="radio"]):not([type="checkbox"]),
.crm-phone-opp-detail-sheet textarea,
.crm-phone-opp-detail-sheet select,
.crm-phone-opp-detail-sheet .crm-filter-trigger {
  min-height: 1.92rem !important;
  border: 1px solid #dbe4ee !important;
  border-radius: 6px !important;
  background: #ffffff !important;
  color: #334155;
  box-shadow: inset 0 1px 2px rgba(148, 163, 184, 0.08) !important;
}

.crm-phone-opp-detail-sheet input:not([type="radio"]):not([type="checkbox"]):focus,
.crm-phone-opp-detail-sheet textarea:focus,
.crm-phone-opp-detail-sheet select:focus,
.crm-phone-opp-detail-sheet .crm-filter-trigger:focus,
.crm-phone-opp-detail-sheet .crm-filter-trigger.is-open {
  border-color: #60a5fa !important;
  box-shadow: 0 0 0 2px rgba(96, 165, 250, 0.14) !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid textarea {
  min-height: 4.2rem;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-row.is-required-missing,
.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid > div.border-red-400 {
  border-color: #fca5a5 !important;
  background: #fff7f7 !important;
  box-shadow: 0 0 0 2px rgba(239, 68, 68, 0.1) !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-row.is-required-missing .crm-filter-trigger,
.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid > div.border-red-400 input,
.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid > div.border-red-400 textarea,
.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid > div.border-red-400 select,
.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid > div.border-red-400 .crm-filter-trigger {
  border-color: #ef4444 !important;
  background: #fffafa !important;
}

.crm-phone-opp-detail-sheet .crm-opp-edit-filter .crm-filter-menu {
  width: min(13.5rem, calc(100vw - 2.25rem)) !important;
  min-width: 0 !important;
  max-width: calc(100vw - 2.25rem);
  max-height: 16rem;
  overflow-y: auto;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-row .crm-filter-trigger {
  min-height: 1.82rem !important;
  height: 1.82rem !important;
  padding-inline: 0.5rem !important;
  font-size: 0.78rem !important;
}

.crm-phone-opp-detail-sheet [data-opp-edit-filter-key="owner"] .crm-filter-menu,
.crm-phone-opp-detail-sheet [data-opp-edit-filter-key="probability"] .crm-filter-menu,
.crm-phone-opp-detail-sheet [data-opp-edit-filter-key="orderType"] .crm-filter-menu {
  left: 0 !important;
  right: auto !important;
}

.crm-phone-opp-detail-sheet [data-opp-edit-filter-key="dept"] .crm-filter-menu {
  left: auto !important;
  right: 0 !important;
}

.crm-phone-opp-detail-sheet [data-keyboard-menu],
.crm-phone-opp-detail-sheet [data-opp-customer-picker] [data-keyboard-menu],
.crm-phone-opp-detail-sheet .crm-phone-opp-integrator-menu {
  width: min(18rem, calc(100vw - 2rem)) !important;
  min-width: 0 !important;
  max-width: calc(100vw - 2rem);
}

.crm-phone-opp-detail-sheet [data-opp-customer-picker] [data-keyboard-menu] {
  left: 0 !important;
  right: auto !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-customer-field {
  position: relative;
  overflow: visible !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-customer-picker {
  position: relative;
  overflow: visible;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-customer-input {
  min-height: 2.1rem !important;
  font-size: 0.84rem !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-customer-menu {
  left: 0 !important;
  right: auto !important;
  width: min(100%, calc(100vw - 2.5rem)) !important;
  max-width: calc(100vw - 2.5rem) !important;
  border-radius: 8px !important;
  border-color: rgba(203, 213, 225, 0.95) !important;
  box-shadow: 0 14px 30px rgba(15, 23, 42, 0.16) !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-customer-option {
  padding: 0.62rem 0.72rem !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-partner-card {
  padding: 0.62rem !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table {
  overflow: visible !important;
  border: 0 !important;
  border-radius: 0 !important;
  background: transparent !important;
  cursor: default !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table table,
.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table thead,
.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table tbody,
.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table tr,
.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table td {
  display: block;
  width: 100% !important;
  min-width: 0 !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table thead {
  display: none;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table tbody {
  display: grid;
  gap: 0.48rem;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table tr {
  overflow: visible;
  border: 1px solid rgba(226, 232, 240, 0.95) !important;
  border-radius: 8px;
  background: #f8fafc;
  padding: 0.52rem 0.56rem;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.9), 0 3px 8px rgba(148, 163, 184, 0.08);
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table td {
  display: grid;
  grid-template-columns: 4.85rem minmax(0, 1fr);
  align-items: center;
  gap: 0.48rem;
  border: 0 !important;
  border-bottom: 1px solid rgba(226, 232, 240, 0.72) !important;
  background: transparent !important;
  padding: 0.4rem 0 !important;
  color: #0f172a;
  font-size: 0.8rem;
  line-height: 1.15rem;
  white-space: normal !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table td:last-child {
  border-bottom: 0 !important;
  padding-bottom: 0 !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table td::before {
  color: #64748b;
  font-size: 0.72rem;
  line-height: 1rem;
  font-weight: 700;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-integrator-section .crm-phone-opp-mobile-table td:nth-child(1)::before {
  content: "名称";
}

.crm-phone-opp-detail-sheet .crm-phone-opp-integrator-section .crm-phone-opp-mobile-table td:nth-child(2)::before {
  content: "渠道能力";
}

.crm-phone-opp-detail-sheet .crm-phone-opp-integrator-section .crm-phone-opp-mobile-table td:nth-child(3)::before {
  content: "认可报价";
}

.crm-phone-opp-detail-sheet .crm-phone-opp-integrator-section .crm-phone-opp-mobile-table td:nth-child(4)::before {
  content: "投我产品";
}

.crm-phone-opp-detail-sheet .crm-phone-opp-integrator-section .crm-phone-opp-mobile-table td:nth-child(5)::before {
  content: "操作";
}

.crm-phone-opp-detail-sheet .crm-phone-opp-competitor-section .crm-phone-opp-mobile-table td:nth-child(1)::before {
  content: "竞品厂商";
}

.crm-phone-opp-detail-sheet .crm-phone-opp-competitor-section .crm-phone-opp-mobile-table td:nth-child(2)::before {
  content: "跟进情况";
}

.crm-phone-opp-detail-sheet .crm-phone-opp-competitor-section .crm-phone-opp-mobile-table td:nth-child(3)::before {
  content: "操作";
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table td > * {
  min-width: 0;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table .crm-scroll-x {
  max-width: 100%;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table .crm-scroll-x__inner {
  white-space: normal;
  word-break: break-word;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table select,
.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table input {
  width: 100%;
  min-width: 0;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table td:last-child > div,
.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table td:last-child > button {
  justify-self: start;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table .crm-phone-opp-add-row,
.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table .crm-phone-opp-empty-row {
  padding: 0 !important;
  border-style: dashed !important;
  background: #ffffff;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table .crm-phone-opp-add-row td,
.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table .crm-phone-opp-empty-row td {
  display: block !important;
  border: 0 !important;
  padding: 0.72rem !important;
  color: #94a3b8;
  font-size: 0.8rem;
  font-weight: 700;
  text-align: center !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table .crm-phone-opp-add-row td::before,
.crm-phone-opp-detail-sheet .crm-phone-opp-mobile-table .crm-phone-opp-empty-row td::before {
  content: none !important;
}

.crm-phone-opp-detail-sheet .crm-phone-opp-integrator-menu {
  left: 0 !important;
  width: min(19rem, calc(100vw - 3rem)) !important;
  max-width: calc(100vw - 3rem) !important;
  border-radius: 8px !important;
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

.crm-phone-confirm-mask {
  position: fixed;
  inset: 0;
  z-index: 180;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(15, 23, 42, 0.32);
  padding: 1rem;
}

.crm-phone-confirm-card {
  width: min(20rem, calc(100vw - 2rem));
  border-radius: 10px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #ffffff;
  padding: 1rem;
  box-shadow: 0 18px 42px rgba(15, 23, 42, 0.22);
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

.crm-phone-confirm-button-danger {
  background: #dc2626;
  color: #ffffff;
  box-shadow: 0 8px 18px rgba(220, 38, 38, 0.18);
}

.crm-phone-opp-drawer-error {
  flex-shrink: 0;
  border-top: 1px solid #fee2e2;
  background: #fff7f7;
  padding: 0.46rem 0.9rem;
  color: #dc2626;
  font-size: 0.76rem;
  line-height: 1rem;
  font-weight: 700;
  text-align: center;
}

.crm-phone-opp-footer {
  padding: 0.75rem 0.9rem calc(0.8rem + env(safe-area-inset-bottom)) !important;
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
  padding: 0.55rem 0.8rem;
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

.crm-phone-opp-integrator-menu {
  width: min(20rem, calc(100vw - 3rem)) !important;
}

@supports (height: 100dvh) {
  .crm-drawer-slide-in {
    height: min(90dvh, calc(100dvh - 10px)) !important;
    max-height: calc(100dvh - 10px) !important;
  }
}

.crm-drawer-slide-in .grid-cols-2 {
  grid-template-columns: minmax(0, 1fr) !important;
}

.crm-drawer-slide-in.crm-phone-opp-detail-sheet .crm-phone-opp-assignment-grid.grid-cols-2,
.crm-drawer-slide-in.crm-phone-opp-detail-sheet .crm-phone-opp-info-grid.grid-cols-2 {
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) !important;
}

.crm-drawer-slide-in .col-span-2 {
  grid-column: auto !important;
}

.crm-drawer-slide-in.crm-phone-opp-detail-sheet .col-span-2 {
  grid-column: 1 / -1 !important;
}

.crm-drawer-slide-in .rounded-2xl,
.crm-drawer-slide-in .rounded-xl {
  border-radius: 10px !important;
}

.crm-drawer-slide-in input,
.crm-drawer-slide-in textarea,
.crm-drawer-slide-in select {
  min-height: 2.35rem;
  border-radius: 8px !important;
  font-size: 0.85rem !important;
}

.crm-drawer-slide-in .crm-data-scroll {
  cursor: default !important;
  overflow: visible !important;
  border: 0 !important;
}

.crm-drawer-slide-in .crm-data-scroll table,
.crm-drawer-slide-in .crm-data-scroll thead,
.crm-drawer-slide-in .crm-data-scroll tbody,
.crm-drawer-slide-in .crm-data-scroll tr,
.crm-drawer-slide-in .crm-data-scroll td {
  display: block;
  width: 100% !important;
  min-width: 0 !important;
}

.crm-drawer-slide-in .crm-data-scroll colgroup,
.crm-drawer-slide-in .crm-data-scroll thead {
  display: none;
}

.crm-drawer-slide-in .crm-data-scroll tbody {
  display: grid;
  gap: 0.65rem;
}

.crm-drawer-slide-in .crm-data-scroll tr {
  overflow: visible;
  border-radius: 10px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #ffffff;
}

.crm-drawer-slide-in .crm-data-scroll td {
  position: static !important;
  border: 0 !important;
  background: transparent !important;
  box-shadow: none !important;
  padding: 0.45rem 0.65rem !important;
  text-align: left !important;
}

.crm-drawer-slide-in .crm-data-scroll td:first-child {
  padding-top: 0.75rem !important;
  font-weight: 700;
}

.crm-drawer-slide-in .crm-data-scroll td:not(:first-child):not(:last-child) {
  display: grid;
  grid-template-columns: 5.2rem minmax(0, 1fr);
  gap: 0.55rem;
  align-items: center;
  font-size: 0.8rem;
}

.crm-drawer-slide-in .crm-data-scroll td:last-child {
  padding-bottom: 0.75rem !important;
}

.fixed.inset-0.z-\[60\] > .relative,
.fixed.inset-0.z-\[60\] > .absolute + .relative {
  border-radius: 12px !important;
  max-width: min( calc(100vw - 2rem), 28rem) !important;
  padding: 1rem !important;
}
</style>
