<script setup>
import { isMapPrimaryClick, useCustomerMapDrag } from './customer-map-drag_web.js';
import { employeeSearchFields, matchesEmployeeSearch, filterEmployeeOptions } from './employee-search.js';
import { regionDirectory, matchesRegion, regionOptions, canonicalProvinceName, isMunicipality, useRegionDirectory } from './region-directory.js';
useRegionDirectory();
import CrmCustomerBasicFields from './CrmCustomerBasicFields_web.vue';
import { countryDirectory, loadCountryDirectory } from './country-directory.js';
import CrmCustomerBusinessLock from './CrmCustomerBusinessLock_web.vue';
import CrmCollapsibleSection from './CrmCollapsibleSection_web.vue';
import CrmInfoCompleteness from './CrmInfoCompleteness_web.vue';
import { combineCompleteness, customerBasicCompleteness, customerContactsCompleteness } from './customer-completeness_web.js';
import CrmInlineFilterMenu from './CrmInlineFilterMenu_web.vue';
import CrmCustomerCityMap from './CrmCustomerCityMap_web.vue';
import CrmCustomerMapLocation from './CrmCustomerMapLocation_web.vue';
import { customerMapLocation } from './customer-map-location_web.js';
import { customerCityCode, customerInProvince, MUNICIPALITY_CODES, UNMATCHED_CITY } from './customer-city-map_web.js';
import { MAP_FLIGHT_CSS_VARS, mapFlightLayout, useCustomerMapFlight } from './customer-map-flight_web.js';
import { createMapWheelZoom, mapCameraStyle, zoomMapAt } from './customer-map-zoom_web.js';
import { countMapCategories, normalizeMapCategorySelection } from './customer-map-categories_web.js';
import { MAP_METRIC_OPTIONS, mapMetricValue, formatMapMetric } from './customer-map-metrics_web.js';
import { MAP_COOPERATION_OPTIONS, createMapVisitCounter, mapCustomerAmount } from './customer-map-list_web.js';
import { useCustomerMapPanelResize } from './use-customer-map-panel-resize_web.js';
import CrmCustomerMapResizeHandle from './CrmCustomerMapResizeHandle_web.vue';
import CrmCustomerMapEmployees from './CrmCustomerMapEmployees_web.vue';
import { useCustomerMapOpportunities } from './use-customer-map-opportunities_web.js';
import { useCustomerMapVisitShares } from './use-customer-map-visit-shares_web.js';
import { apiGet } from '@/api';
const CrmCustomerMapOpportunity = defineAsyncComponent(() => import('./CrmCustomerMapOpportunity_web.vue'));
const CrmCustomerMapCategorySettings = defineAsyncComponent(() => import('./CrmCustomerMapCategorySettings_web.vue'));
import { CRM_CUSTOMER_CATEGORY_SEED, isUnchangedCustomerCategory, customerCategoryEditOptions, isUnclassifiedCustomerCategory } from './customer-category-seed_web.js';
import { customerRegistryErrors } from './customer-registry-validation_web.js';
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { currentCustomer, currentCustomerParticipants, customerOwnerLabel, ownerFirstParticipants, mergeOwnerParticipants } from './customer-personnel_web.js';
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, reactive, ref, useId, watch } from 'vue';
import VChart from 'vue-echarts';
import { use, registerMap, color as echartsColor } from 'echarts/core';
import { MapChart } from 'echarts/charts';
import { TooltipComponent, VisualMapComponent } from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
import {
  Building,
  Calendar,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  DollarSign,
  FileText,
  GripVertical,
  History,
  Lock,
  LockOpen,
  MapPin,
  MoreHorizontal,
  Users,
  Navigation,
  Pencil,
  Phone,
  Plus,
  RotateCcw,
  Save,
  Search,
  Send,
  Settings,
  Trash2,
  TrendingUp,
  UserPlus,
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
} from './mock-data_web.js';
// Customer details are opened on demand; they are not part of the map's first paint.
const CrmOpportunityFunnel = defineAsyncComponent(() => import('./CrmOpportunityFunnel_web.vue'));
const CrmVisitTable = defineAsyncComponent(() => import('./CrmCustomerLocalVisitTable_web.vue'));
const CrmVisitDetailDrawer = defineAsyncComponent(() => import('./CrmVisitDetailDrawer_web.vue'));
const CrmHistoryDrawer = defineAsyncComponent(() => import('./CrmHistoryDrawer_web.vue'));
const CrmCustomerPortrait = defineAsyncComponent(() => import('./CrmCustomerPortrait_web.vue'));
const CrmRelationCustomerCreator = defineAsyncComponent(() => import('./CrmCustomerManagement_web.vue'));
const CrmCustomerCompanyRating = defineAsyncComponent(() => import('./CrmWorkLogCompanyRating_web.vue'));
import { keepKeyboardHighlightVisible, resetKeyboardMenuScroll } from './keyboard-scroll_web.js';
import { deleteCustomer, loadCrmEmployeeDirectory, loadCrmRegions, loadCustomer, loadCustomerCategories, loadCustomerContacts, loadCustomerNameOptions, loadCustomers, loadDeletedCustomers, loadOpportunities, loadVisitStats, loadVisits, restoreCustomer, saveCustomer, saveCustomerCategory, saveCustomerCategories, saveCustomerContacts, transferCustomers } from './crm-api_web.js';
import { createDepartmentOrderMap, departmentOrderValue, sortDepartmentNamesByOrder, sortDepartmentsByOrder } from './department-order_web.js';
import { loadLoginSession } from '@/session';
import { GLOBAL_FILTER_DISMISS_EVENT } from '@/router-lite';
import {
  visitList,
  deletedVisitIds,
  setVisits,
  updateVisit,
  deleteVisit,
  restoreVisit,
} from './visit-state_web.js';
import chinaGeoJson from './data/china-display_web.json';
import { MAP_BORDERS, MAP_CHART_INIT_OPTIONS, MAP_BASE_COLOR, MAP_HEAT_COLORS } from './customer-map-style_web.js';

use([MapChart, TooltipComponent, VisualMapComponent, SVGRenderer]);

const props = defineProps({
  readOnly: { type: Boolean, default: false },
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
const emit = defineEmits(['detail-target-consumed', 'customer-created', 'customer-saved', 'close', 'navigate']);

const pageSize = 20;
const unassignedDepartmentLabel = '未分配部门';
const session = ref(loadLoginSession() || {});
const crmMemberLevelOrder = {
  组长: 0,
  副组长: 1,
  组员: 2,
};
const defaultCrmMemberLevel = '组员';

const emptyCustomerForm = () => ({
  addressScope: 'domestic',
  countryCode: '',
  countryName: '',
  district: '',
  name: '',
  taxNumber: '',
  bankName: '',
  bankAccount: '',
  businessAddress: '',
  businessPhone: '',
  categoryLevel1Id: '',
  categoryLevel2Id: '',
  categoryLevel1: '',
  categoryLevel2: '',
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
const filterParticipant = ref('');
const filterName = ref('');
const inlineCategoryUnlocked = ref(false);
const inlineCategoryRowId = ref('');
const inlineCategoryDraft = reactive({ level1Id: '', level2Id: '' });
const inlineCategoryOriginal = reactive({ level1Id: '', level2Id: '' });
const inlineCategorySaving = ref(false);
const inlineCategoryOptionsAbove = ref(false);
const inlineCategoryNotice = ref('');
const inlineCategoryError = ref('');
const inlineCategoryDirty = computed(() => Boolean(inlineCategoryRowId.value) && (
  inlineCategoryDraft.level1Id !== inlineCategoryOriginal.level1Id
  || inlineCategoryDraft.level2Id !== inlineCategoryOriginal.level2Id
));
const filterRegistrySource = ref('');
const filterOwnershipStatus = ref(props.subPage === 'crm-customer-public' ? 'public' : '');
const ownershipStatusOptions = [
  { value: '', label: '全部' },
  { value: 'assigned', label: '已分配' },
  { value: 'public', label: '公海' },
];
function customerOwnershipStatus(customer) {
  return (typeof customer.isPublic === 'boolean' ? customer.isPublic : !customer.ownerUserId) ? 'public' : 'assigned';
}
const registrySourceOptions = [
  { value: 'manual', label: '自拟客户' },
  { value: 'registry', label: '工商客户' },
];
function customerRegistrySource(customer) {
  return customer.registrySource || customer.registryProfile?.source || '';
}
function customerRegistrySourceLabel(customer) {
  return registrySourceOptions.find(option => option.value === customerRegistrySource(customer))?.label || '未设置';
}
const listProvince = ref('');
const listCity = ref('');
const listSearch = ref('');
const listPage = ref(1);
const activeCustomerCategoryId = ref('');
const activeCustomerCategoryLevel2Id = ref('');
const customerSort = reactive({ key: '', direction: '' });

const customerRecords = ref([...(Array.isArray(props.externalCustomers) ? props.externalCustomers : [])]);
const customerListTotal = ref(Array.isArray(props.externalCustomers) ? props.externalCustomers.length : 0);
const customerListSummary = ref({ wonAmount: 0, oppCount: 0, oppAmount: 0, wonThisYear: 0 });
const customerFilterOptions = ref({ departments: [], owners: [], customers: [], provinces: [], citiesByProvince: {} });
const customerListRequestSeq = ref(0);
const customerListCacheKey = ref('');
const customerListPageCache = ref(new Map());
const customerListPrefetchingPages = ref(new Set());
const customerNameDuplicateRemoteRecords = ref([]);
const customerNameDuplicateLoading = ref(false);
const customerNameDuplicateSeq = ref(0);
let customerNameApplyTimer = null;
let customerNameDuplicateTimer = null;
const crmLoading = ref(false);
const crmError = ref('');
const customerSaveError = ref('');
const customerSaving = ref(false);
const customerFieldErrors = ref(new Set());
const crmEmployees = ref([]);
const crmTransferEmployees = ref([]);
const crmDirectoryLoading = ref(false);
const crmRegions = ref([]);
const crmDepartmentScope = ref([]);
const crmEnabledDepartmentOrder = ref([]);
const crmEditableOwnerNames = ref([]);
const selectedCustomer = ref(null);
const mapLocationCustomer = ref(null);
const mapLocationEditor = ref(null);
let mapLocationTrigger = null;
const customerDialogRef = ref(null);
let customerDetailReturnFocus = null;
watch(() => Boolean(selectedCustomer.value), async open => {
  if (open) customerDetailReturnFocus = document.activeElement;
  await nextTick();
  if (open) customerDialogRef.value?.focus({ preventScroll: true });
  else if (customerDetailReturnFocus?.isConnected) customerDetailReturnFocus.focus({ preventScroll: true });
});

function handleCustomerDetailKeydown(event) {
  if (event.defaultPrevented || nestedOpportunityOpen.value || relationCustomerCreateRequest.value
    || visitDetail.value || customerHistoryOpen.value || closeConfirmOpen.value || customerDeleteConfirmOpen.value || contactDeleteConfirmId.value) return;
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    requestCloseDetail();
  } else if (event.key === 'Tab') {
    const nodes = [...customerDialogRef.value.querySelectorAll('button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled),a[href],[tabindex="0"]')]
      .filter(node => node.getClientRects().length && !node.closest('[inert]'));
    const first = nodes[0], last = nodes.at(-1);
    if (!first) { event.preventDefault(); return; }
    if (event.shiftKey && (document.activeElement === first || document.activeElement === customerDialogRef.value)) {
      event.preventDefault(); last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault(); first.focus();
    }
  }
}
const isCreatingCustomer = ref(false);
const externalCreateActive = ref(false);
const drawerTab = ref('basic');
const editing = ref(false);
const businessLockActive = ref(false);
const resumeEditAfterBusinessLock = ref(false);
const closeConfirmOpen = ref(false);
const customerEditSnapshot = ref(null);
const customerFieldsEditSnapshot = ref('');
const nestedOpportunityComponentRef = ref(null);
const nestedOpportunityOpen = ref(false);
const relationCustomerComponentRef = ref(null);
const visitDetailComponentRef = ref(null);
const customerPortraitRef = ref(null);
const portraitContacts = ref([]);
const customerDetailLoadedId = ref('');
const customerCanEdit = computed(() => !props.readOnly && Boolean(selectedCustomer.value)
  && selectedCustomer.value.canEdit !== false
  && (isCreatingCustomer.value || customerDetailLoadedId.value === selectedCustomer.value.id));
const customerDetailTabs = computed(() => [
  { key: 'basic', label: '客户信息', icon: FileText },
  { key: 'visits', label: '拜访记录', icon: Calendar },
  { key: 'opportunities', label: '商机详情', icon: TrendingUp },
  { key: 'deals', label: '历史成交', icon: DollarSign },
].filter(tab => !props.readOnly || tab.key === 'basic'));
const relationCustomerCreateRequest = ref(null);
const customerCompanyRatingRef = ref(null);
const customerBasicSectionRef = ref(null);
const customerContactsSectionRef = ref(null);
const customerDetailBodyRef = ref(null);
const ratingProductSeries = ['智慧黑板', '教学一体机', '录播主机', '互动终端', '扩声系统', '校园管理平台'];
const form = reactive({});
const contactDraftRows = ref([]);
const deletedContactIds = ref([]);
const contactDeleteConfirmId = ref('');
const visitDetail = ref(null);
const customerHistoryOpen = ref(false);
const customerMoreOpen = ref(false);
const customerMoreRef = ref(null);
const customerMoreTriggerRef = ref(null);
const customerVisitLoadingIds = ref(new Set());
const customerOpportunityLoadingIds = ref(new Set());

const vFilterYear = ref(String(new Date().getFullYear()));
const vFilterMonth = ref('all');
const vFilterDay = ref('all');
const vFilterDept = ref('all');
const vVisitorSearch = ref('');

const mapEmployeeId = ref('');
const mapEmployeeError = ref('');
const mapMetric = ref('客户数量');
const mapOpportunityMode = computed(() => mapMetric.value === '现有商机');
const mapMetricGroupName = useId();
const mapCooperationMode = ref('current');
const mapVisitYear = new Date().getFullYear();
const mapVisitCounts = ref(new Map());
const mapVisitCounter = createMapVisitCounter(async customerId => (await loadVisitStats({ customerId })).items, (id, record) => {
  const next = new Map(mapVisitCounts.value);
  if (record) next.set(id, record);
  else next.delete(id);
  mapVisitCounts.value = next;
});
const selectedProvince = ref(null);
const selectedCity = ref(null);
const mapCustomerListOpen = ref(false);
const mapCustomerListRef = ref(null);
const hoveredMapProvince = ref('');
const lastMapProvince = ref('');
const provinceRankingRef = ref(null);
let provinceRankingScroll = 0;
const mapCategoryCollapsed = ref(false);
const mapRankingCollapsed = ref(false);
const mapProvinceListCollapsed = ref(false);
const mapRankingToggleRef = ref(null);
const mapListFoldState = () => selectedProvince.value ? mapProvinceListCollapsed : mapRankingCollapsed;
const mapListCollapsed = computed(() => mapListFoldState().value);
const mapListPanelName = computed(() => mapOpportunityMode.value ? '商机列表' : selectedProvince.value ? '省内客户列表' : '省排名');
const cityMapRef = ref(null);
const mapLoaded = ref(false);
const mapError = ref(false);
const drawerCustomerFromMap = ref(null);
const mapPage = ref(1);
const mapCategoryLevel1Id = ref('');
const mapCategoryLevel2Id = ref('');
const mapCategorySettingsOpen = ref(false);
const mapCategoryPreferences = ref(null);
const draftCustomerId = ref('');
const minMapScale = 90;
const maxMapScale = 720;
const mapScale = ref(minMapScale);
const mapCenter = reactive({ x: 50, y: 50 });
const mapViewportRef = ref(null);
const nationalMapChart = ref(null);
const mapProvinceColor = ref('#cce6d8');
const {phase:mapFlightPhase, progress:mapFlightProgress, reveal:mapCityReveal, nationalStyle:baseNationalFlightStyle,
  focusStyle:baseProvinceFlightStyle, prepare:prepareMapFlight, arrive:arriveMapFlight,
  returnToNational:returnMapFlight} = useCustomerMapFlight();
const mapPanelToggleDisabled = computed(() => !['national', 'cities'].includes(mapFlightPhase.value));
const mapPanelResizeDisabled = computed(() => mapPanelToggleDisabled.value || Boolean(selectedCustomer.value || mapLocationCustomer.value || bulkTransferOpen.value || bulkTransferConfirmOpen.value));
const {
  workspaceRef: mapWorkspaceRef, width: mapPanelWidth, categoryWidth: mapCategoryWidth,
  mapWidth: mapViewportWidth, compact: mapPanelsCompact, unavailable: mapPanelsUnavailable,
  nationalViewportWidth: mapNationalViewportWidth, categoryBounds: mapCategoryWidthBounds,
  bounds: mapPanelWidthBounds, resizing: mapPanelResizing, start: startMapPanelResize,
  move: moveMapPanelResize, end: endMapPanelResize, keydown: onMapPanelResizeKeydown, reset: resetMapPanelWidth,
} = useCustomerMapPanelResize({
  province: computed(() => Boolean(selectedProvince.value)), categoryCollapsed: mapCategoryCollapsed,
  listCollapsed: mapListCollapsed, nationalCollapsed: mapRankingCollapsed, disabled: mapPanelResizeDisabled,
  onResize: () => {
    if (!isCustomerMapPage.value) return;
    updateMapViewportSize();
    nationalMapChart.value?.resize?.();
    cityMapRef.value?.refreshLayout?.();
  },
});
const mapCityCamera = reactive({ x: 0, y: 0, scale: 1 });
const mapCityFrame = reactive({ x: 0, y: 0 });
const mapWheelZoom = createMapWheelZoom();
const mapNationalFlightStyle = computed(() => ({
  ...mapCameraStyle(baseNationalFlightStyle.value, mapCityCamera, mapFlightProgress.value),
  width: `${mapNationalViewportWidth.value}px`, right: 'auto',
}));
const mapProvinceFlightStyle = computed(() => mapCameraStyle(baseProvinceFlightStyle.value, mapCityCamera, mapFlightProgress.value, mapCityFrame));
const mapViewportSize = reactive({ width: 1600, height: 760 });
const { mapDrag, startMapDrag, endMapDrag, handleMapContextMenu } = useCustomerMapDrag({
  canStart: () => ['national', 'cities'].includes(mapFlightPhase.value),
  onStart(event) {
    updateMapViewportSize(event.currentTarget);
    return { x: selectedProvince.value ? mapCityCamera.x : mapCenter.x, y: selectedProvince.value ? mapCityCamera.y : mapCenter.y,
      width: mapViewportSize.width || 1, height: mapViewportSize.height || 1, city: Boolean(selectedProvince.value) };
  },
  onMove({ dx, dy, origin }) {
    if (origin.city) {
      mapCityCamera.x = origin.x + dx;
      mapCityCamera.y = origin.y + dy;
      return;
    }
    mapCenter.x = clampMapCenter(origin.x + dx / origin.width * 100, 'x');
    mapCenter.y = clampMapCenter(origin.y + dy / origin.height * 100, 'y');
  },
});
const categoryManagerSeed = CRM_CUSTOMER_CATEGORY_SEED;
const categoryManagerRows = ref(categoryManagerSeed.map(row => ({
  ...row,
  children: row.children.map(child => ({ ...child })),
})));
const selectedCategoryId = ref(categoryManagerRows.value[0]?.id || '');
const categoryManagerLoaded = ref(false);
const categoryManagerLoading = ref(false);
const categoryManagerSaving = ref(false);
const categoryManagerError = ref('');
const categoryDraft = reactive({ name: '', code: '', remark: '' });
const childCategoryDraft = reactive({ name: '', code: '', description: '' });
const editingCategoryId = ref('');
const editingCategoryName = ref('');
const editingChildCategoryId = ref('');
const editingChildCategoryName = ref('');
const editingChildCategoryDescription = ref('');
const categoryManagerPrimarySearch = ref('');
const categoryManagerChildSearch = ref('');
const categoryDraftInput = ref(null);
const childCategoryDraftInput = ref(null);
const draggingCategoryId = ref('');
const draggingChildCategoryId = ref('');
const pendingDeleteCategoryId = ref('');
const pendingDeleteChildCategoryId = ref('');

const isCustomerMapPage = computed(() => props.subPage === 'crm-customer-map');
const isCustomerCategoryPage = computed(() => props.subPage === 'crm-customer-category');
const isServerCustomerListPage = computed(() => !isCustomerMapPage.value && !isCustomerCategoryPage.value && !recycleMode.value);
const customerListTitle = computed(() => {
  if (recycleMode.value) return '客户回收站';
  return '客户列表';
});
const selectedCategory = computed(() => categoryManagerRows.value.find(item => item.id === selectedCategoryId.value) || categoryManagerRows.value[0] || null);
const categoryManagerSummary = computed(() => {
  const firstLevel = categoryManagerRows.value.length;
  const secondLevel = categoryManagerRows.value.reduce((sum, item) => sum + item.children.length, 0);
  return { firstLevel, secondLevel };
});
const filteredCategoryManagerRows = computed(() => {
  const q = categoryManagerPrimarySearch.value.trim().toLowerCase();
  if (!q) return categoryManagerRows.value;
  return categoryManagerRows.value.filter(item => item.name.toLowerCase().includes(q));
});
const filteredSelectedCategoryChildren = computed(() => {
  const children = selectedCategory.value?.children || [];
  const q = categoryManagerChildSearch.value.trim().toLowerCase();
  if (!q) return children;
  return children.filter(child => child.name.toLowerCase().includes(q));
});
const customerCategoryLevel1Options = computed(() => categoryManagerRows.value.map(item => ({ value: item.id, label: item.name })));
const inlineCategoryLevel2Options = computed(() => {
  const parent = categoryManagerRows.value.find(item => item.id === inlineCategoryDraft.level1Id);
  const original = tableCustomerRows.value.find(item => item.id === inlineCategoryRowId.value);
  return customerCategoryEditOptions(parent, original, false);
});
const customerCategoryFilterLevel2Options = computed(() => {
  const parent = categoryManagerRows.value.find(item => item.id === activeCustomerCategoryId.value);
  if (!parent) return [];
  return parent.children.map(child => ({ value: child.id, label: child.name }));
});
const selectedCustomerCategoryLevel1 = computed(() => categoryManagerRows.value.find(item => item.id === form.categoryLevel1Id) || null);
const showDealerCustomerInfo = computed(() => {
  const customer = editing.value ? form : selectedCustomer.value;
  const category = categoryManagerRows.value.find(item => item.id === customer?.categoryLevel1Id);
  return ['经销商', '大客户'].includes(String(category?.name || customer?.categoryLevel1 || '').trim());
});
const basicCompleteness = computed(() => customerBasicCompleteness((editing.value ? form : selectedCustomer.value) || {}));
const contactsCompleteness = computed(() => customerContactsCompleteness(editing.value ? contactDraftRows.value : portraitContacts.value));
const totalCompleteness = computed(() => {
  if (isCreatingCustomer.value || recycleMode.value || customerDetailLoadedId.value !== selectedCustomer.value?.id) return null;
  const portrait = customerPortraitRef.value?.completeness;
  const dealer = customerCompanyRatingRef.value?.completeness;
  if (!portrait || (showDealerCustomerInfo.value && !dealer)) return null;
  return combineCompleteness([
    basicCompleteness.value, contactsCompleteness.value, portrait.relations, portrait.products,
    ...(showDealerCustomerInfo.value ? [dealer] : []),
  ]);
});
const customerCategoryLevel2Options = computed(() => {
  const parent = selectedCustomerCategoryLevel1.value;
  if (!parent) return [];
  return customerCategoryEditOptions(parent, selectedCustomer.value, isCreatingCustomer.value);
});
const selectedCustomerCategoryLevel2 = computed(() => {
  const parent = selectedCustomerCategoryLevel1.value;
  if (!parent) return null;
  return parent.children.find(child => child.id === form.categoryLevel2Id) || null;
});

function resolveCustomerCategoryIds(customer = {}) {
  const level1Id = String(customer.categoryLevel1Id || '').trim();
  const level2Id = String(customer.categoryLevel2Id || '').trim();
  const level1Name = String(customer.categoryLevel1 || '').trim();
  const level2Name = String(customer.categoryLevel2 || '').trim();
  const level1 = categoryManagerRows.value.find(item => (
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

function inlineCategoryLabel(customer, level) {
  if (inlineCategoryRowId.value !== customer.id) {
    return customer[level === 1 ? 'categoryLevel1' : 'categoryLevel2'] || '-';
  }
  const options = level === 1 ? customerCategoryLevel1Options.value : inlineCategoryLevel2Options.value;
  const value = level === 1 ? inlineCategoryDraft.level1Id : inlineCategoryDraft.level2Id;
  return options.find(option => option.value === value)?.label || (level === 1 ? '选择一级分类' : '选择二级分类');
}

function remindInlineCategorySave() {
  if (inlineCategorySaving.value) {
    inlineCategoryNotice.value = '分类正在保存，请稍候';
    return;
  }
  const customer = tableCustomerRows.value.find(item => item.id === inlineCategoryRowId.value);
  inlineCategoryNotice.value = `请先保存「${customer?.name || '当前客户'}」的分类修改`;
}

function canLeaveInlineCategory() {
  if (!inlineCategoryDirty.value && !inlineCategorySaving.value) return true;
  remindInlineCategorySave();
  return false;
}

function resetInlineCategoryRow() {
  closeFilter('inlineCategoryLevel1');
  closeFilter('inlineCategoryLevel2');
  inlineCategoryRowId.value = '';
  Object.assign(inlineCategoryDraft, { level1Id: '', level2Id: '' });
  Object.assign(inlineCategoryOriginal, { level1Id: '', level2Id: '' });
  inlineCategoryError.value = '';
  inlineCategoryNotice.value = '';
}

function toggleInlineCategoryLock() {
  if (!canLeaveInlineCategory()) return;
  if (inlineCategoryUnlocked.value) {
    resetInlineCategoryRow();
    inlineCategoryUnlocked.value = false;
    return;
  }
  if (!categoryManagerLoaded.value || categoryManagerLoading.value || categoryManagerError.value) {
    inlineCategoryNotice.value = '分类目录尚未加载，请稍后重试';
    if (categoryManagerError.value || !categoryManagerLoading.value) loadCategoryManagerRows({ force: true });
    return;
  }
  inlineCategoryUnlocked.value = true;
  inlineCategoryNotice.value = '';
}

function openInlineCategory(customer, key, event) {
  if (!inlineCategoryUnlocked.value || recycleMode.value || customer.canEdit === false || inlineCategorySaving.value) return;
  const triggerBounds = event?.currentTarget?.getBoundingClientRect();
  const scrollBounds = event?.currentTarget?.closest('.crm-data-scroll')?.getBoundingClientRect();
  if (triggerBounds && scrollBounds) {
    const below = scrollBounds.bottom - triggerBounds.bottom;
    const above = triggerBounds.top - scrollBounds.top;
    inlineCategoryOptionsAbove.value = below < 220 && above > below;
  }
  if (inlineCategoryRowId.value !== customer.id) {
    if (!canLeaveInlineCategory()) return;
    closeAllFilters();
    const ids = resolveCustomerCategoryIds(customer);
    Object.assign(inlineCategoryDraft, { level1Id: ids.categoryLevel1Id, level2Id: ids.categoryLevel2Id });
    Object.assign(inlineCategoryOriginal, { level1Id: ids.categoryLevel1Id, level2Id: ids.categoryLevel2Id });
    inlineCategoryRowId.value = customer.id;
    inlineCategoryError.value = '';
    inlineCategoryNotice.value = '';
    nextTick(() => toggleFilter(key));
    return;
  }
  inlineCategoryNotice.value = '';
  toggleFilter(key);
}

async function saveInlineCategoryRow(customer) {
  if (inlineCategorySaving.value || inlineCategoryRowId.value !== customer.id || !inlineCategoryDirty.value) return;
  const selectedChild = inlineCategoryLevel2Options.value.find(option => option.value === inlineCategoryDraft.level2Id);
  if (!inlineCategoryDraft.level1Id || !selectedChild || selectedChild.label === '未分类') {
    inlineCategoryError.value = '请选择明确的一级分类和二级分类';
    return;
  }
  inlineCategorySaving.value = true;
  inlineCategoryError.value = '';
  inlineCategoryNotice.value = '';
  closeAllFilters();
  try {
    const saved = await saveCustomerCategory(customer.id, {
      categoryLevel1Id: inlineCategoryDraft.level1Id,
      categoryLevel2Id: inlineCategoryDraft.level2Id,
      updatedAt: customer.updatedAt,
    });
    syncCustomerRecord({ ...customer, ...saved });
    resetInlineCategoryRow();
    resetCustomerListPageCache();
    if (isServerCustomerListPage.value) await loadCustomerPage();
  } catch (error) {
    inlineCategoryError.value = error?.message || '分类保存失败，请重试';
  } finally {
    inlineCategorySaving.value = false;
  }
}

function requestCustomerListPage(page) {
  if (!canLeaveInlineCategory()) return;
  listPage.value = page;
}

function normalizeCategoryManagerRows(rows = []) {
  return (Array.isArray(rows) ? rows : [])
    .map((item, index) => {
      const id = String(item?.id || item?.categoryId || `cat-local-${Date.now()}-${index}`).trim();
      const name = String(item?.name || '').trim();
      if (!id || !name) return null;
      return {
        id,
        name,
        description: String(item?.description || '').trim(),
        sortOrder: Number(item?.sortOrder ?? index),
        customerCount: Number(item?.customerCount || 0),
        children: (Array.isArray(item?.children) ? item.children : [])
          .map((child, childIndex) => {
            const childId = String(child?.id || child?.categoryId || `cat-child-local-${Date.now()}-${index}-${childIndex}`).trim();
            const childName = String(child?.name || '').trim();
            if (!childId || !childName) return null;
            return {
              id: childId,
              name: childName,
              description: String(child?.description || '').trim(),
              parentId: id,
              sortOrder: Number(child?.sortOrder ?? childIndex),
              customerCount: Number(child?.customerCount || 0),
              isSystem: isUnclassifiedCustomerCategory(child),
            };
          })
          .filter(Boolean)
          .sort((a, b) => a.sortOrder - b.sortOrder),
      };
    })
    .filter(Boolean)
    .sort((a, b) => a.sortOrder - b.sortOrder);
}

function fallbackCategoryManagerRows() {
  return normalizeCategoryManagerRows(categoryManagerSeed);
}

function setCategoryManagerRows(rows = []) {
  const nextRows = normalizeCategoryManagerRows(rows);
  categoryManagerRows.value = nextRows;
  if (!nextRows.some(item => item.id === selectedCategoryId.value)) {
    selectedCategoryId.value = nextRows[0]?.id || '';
  }
}

function serializeCategoryManagerRows(rows = categoryManagerRows.value) {
  // The API persists array order; sortOrder still describes the pre-drag order.
  return rows.map(item => ({
    id: item.id,
    name: item.name,
    description: item.description,
    children: item.children.map(child => ({
      id: child.id,
      name: child.name,
      description: child.description,
    })),
  }));
}

async function loadCategoryManagerRows({ force = false } = {}) {
  if (categoryManagerLoading.value || (categoryManagerLoaded.value && !force)) return;
  categoryManagerLoading.value = true;
  categoryManagerError.value = '';
  try {
    const rows = await loadCustomerCategories();
    setCategoryManagerRows(rows);
    categoryManagerLoaded.value = true;
  } catch (error) {
    categoryManagerError.value = error?.message || '分类加载失败';
    if (!categoryManagerLoaded.value) {
      setCategoryManagerRows(fallbackCategoryManagerRows());
    }
  } finally {
    categoryManagerLoading.value = false;
  }
}

async function loadCrmRegionRows() {
  try {
    const data = await loadCrmRegions();
    crmRegions.value = Array.isArray(data.items) ? data.items : [];
  } catch {
    crmRegions.value = [];
  }
}

async function persistCategoryManagerRows(previousRows = null) {
  if (categoryManagerSaving.value) return false;
  categoryManagerSaving.value = true;
  categoryManagerError.value = '';
  try {
    const rows = await saveCustomerCategories(serializeCategoryManagerRows());
    setCategoryManagerRows(rows);
    categoryManagerLoaded.value = true;
    resetCustomerListPageCache();
    if (isCustomerMapPage.value) {
      await loadCrmData();
    } else if (!Array.isArray(props.externalCustomers)) {
      await loadCustomerPage({ includeMeta: 1 });
    }
    return true;
  } catch (error) {
    if (previousRows) {
      setCategoryManagerRows(previousRows);
    }
    categoryManagerError.value = error?.message || '分类保存失败';
    return false;
  } finally {
    categoryManagerSaving.value = false;
  }
}

function resetCategoryDraft() {
  categoryDraft.name = '';
  categoryDraft.code = '';
  categoryDraft.remark = '';
}

function resetChildCategoryDraft() {
  childCategoryDraft.name = '';
  childCategoryDraft.code = '';
  childCategoryDraft.description = '';
}

function focusCategoryDraft() {
  nextTick(() => {
    categoryDraftInput.value?.focus?.();
    categoryDraftInput.value?.select?.();
  });
}

function focusChildCategoryDraft() {
  nextTick(() => {
    childCategoryDraftInput.value?.focus?.();
    childCategoryDraftInput.value?.select?.();
  });
}

async function addPrimaryCategory() {
  const name = categoryDraft.name.trim();
  if (!name || categoryManagerSaving.value) return;
  const previousRows = serializeCategoryManagerRows();
  const id = `cat-local-${Date.now()}`;
  categoryManagerRows.value = [
    ...categoryManagerRows.value,
    {
      id,
      name,
      code: categoryDraft.code.trim(),
      remark: categoryDraft.remark.trim(),
      children: [],
    },
  ];
  selectedCategoryId.value = id;
  resetCategoryDraft();
  await persistCategoryManagerRows(previousRows);
}

function updatePrimaryCategory(categoryId, key, value) {
  categoryManagerRows.value = categoryManagerRows.value.map(item => (
    item.id === categoryId ? { ...item, [key]: value } : item
  ));
}

function startEditPrimaryCategory(item) {
  pendingDeleteCategoryId.value = '';
  editingCategoryId.value = item.id;
  editingCategoryName.value = item.name || '';
}

function cancelEditPrimaryCategory() {
  editingCategoryId.value = '';
  editingCategoryName.value = '';
}

async function saveEditPrimaryCategory(categoryId) {
  const name = editingCategoryName.value.trim();
  if (!name || categoryManagerSaving.value) return;
  const previousRows = serializeCategoryManagerRows();
  updatePrimaryCategory(categoryId, 'name', name);
  cancelEditPrimaryCategory();
  await persistCategoryManagerRows(previousRows);
}

function selectPrimaryCategory(categoryId) {
  selectedCategoryId.value = categoryId;
  cancelEditChildCategory();
  pendingDeleteChildCategoryId.value = '';
}

function moveArrayItem(rows, fromIndex, toIndex) {
  if (fromIndex < 0 || toIndex < 0 || fromIndex === toIndex) return rows;
  const nextRows = [...rows];
  const [moved] = nextRows.splice(fromIndex, 1);
  nextRows.splice(toIndex, 0, moved);
  return nextRows;
}

function onPrimaryCategoryDragStart(event, item) {
  if (editingCategoryId.value || editingChildCategoryId.value) {
    event.preventDefault();
    return;
  }
  draggingCategoryId.value = item.id;
  event.dataTransfer.effectAllowed = 'move';
  event.dataTransfer.setData('text/plain', item.id);
}

function onPrimaryCategoryDrop(targetId) {
  const sourceId = draggingCategoryId.value;
  draggingCategoryId.value = '';
  if (!sourceId || sourceId === targetId) return;
  const fromIndex = categoryManagerRows.value.findIndex(item => item.id === sourceId);
  const toIndex = categoryManagerRows.value.findIndex(item => item.id === targetId);
  const previousRows = serializeCategoryManagerRows();
  categoryManagerRows.value = moveArrayItem(categoryManagerRows.value, fromIndex, toIndex);
  persistCategoryManagerRows(previousRows);
}

function clearPrimaryCategoryDrag() {
  draggingCategoryId.value = '';
}

function requestRemovePrimaryCategory(categoryId) {
  pendingDeleteCategoryId.value = categoryId;
}

function cancelRemovePrimaryCategory() {
  pendingDeleteCategoryId.value = '';
}

async function confirmRemovePrimaryCategory(categoryId) {
  if (categoryManagerSaving.value) return;
  const previousRows = serializeCategoryManagerRows();
  const nextRows = categoryManagerRows.value.filter(item => item.id !== categoryId);
  categoryManagerRows.value = nextRows;
  if (selectedCategoryId.value === categoryId) {
    selectedCategoryId.value = nextRows[0]?.id || '';
  }
  pendingDeleteCategoryId.value = '';
  pendingDeleteChildCategoryId.value = '';
  await persistCategoryManagerRows(previousRows);
}

async function addChildCategory() {
  const parent = selectedCategory.value;
  const name = childCategoryDraft.name.trim();
  if (!parent || !name || categoryManagerSaving.value) return;
  const previousRows = serializeCategoryManagerRows();
  const child = {
    id: `cat-child-local-${Date.now()}`,
    name,
    code: childCategoryDraft.code.trim(),
    description: childCategoryDraft.description.trim(),
  };
  categoryManagerRows.value = categoryManagerRows.value.map(item => (
    item.id === parent.id ? { ...item, children: [...item.children, child] } : item
  ));
  resetChildCategoryDraft();
  await persistCategoryManagerRows(previousRows);
}

function updateChildCategory(parentId, childId, key, value) {
  categoryManagerRows.value = categoryManagerRows.value.map(item => {
    if (item.id !== parentId) return item;
    return {
      ...item,
      children: item.children.map(child => (
        child.id === childId ? { ...child, [key]: value } : child
      )),
    };
  });
}

function startEditChildCategory(child) {
  if (isUnclassifiedCustomerCategory(child)) return;
  pendingDeleteChildCategoryId.value = '';
  editingChildCategoryId.value = child.id;
  editingChildCategoryName.value = child.name || '';
  editingChildCategoryDescription.value = child.description || '';
}

function cancelEditChildCategory() {
  editingChildCategoryId.value = '';
  editingChildCategoryName.value = '';
  editingChildCategoryDescription.value = '';
}

async function saveEditChildCategory(parentId, childId) {
  const name = editingChildCategoryName.value.trim();
  if (!name || categoryManagerSaving.value) return;
  const previousRows = serializeCategoryManagerRows();
  updateChildCategory(parentId, childId, 'name', name);
  updateChildCategory(parentId, childId, 'description', editingChildCategoryDescription.value.trim());
  cancelEditChildCategory();
  await persistCategoryManagerRows(previousRows);
}

function onChildCategoryDragStart(event, child) {
  if (editingCategoryId.value || editingChildCategoryId.value) {
    event.preventDefault();
    return;
  }
  draggingChildCategoryId.value = child.id;
  event.dataTransfer.effectAllowed = 'move';
  event.dataTransfer.setData('text/plain', child.id);
}

function onChildCategoryDrop(parentId, targetChildId) {
  const sourceId = draggingChildCategoryId.value;
  draggingChildCategoryId.value = '';
  if (!sourceId || sourceId === targetChildId) return;
  const previousRows = serializeCategoryManagerRows();
  categoryManagerRows.value = categoryManagerRows.value.map(item => {
    if (item.id !== parentId) return item;
    const fromIndex = item.children.findIndex(child => child.id === sourceId);
    const toIndex = item.children.findIndex(child => child.id === targetChildId);
    return { ...item, children: moveArrayItem(item.children, fromIndex, toIndex) };
  });
  persistCategoryManagerRows(previousRows);
}

function clearChildCategoryDrag() {
  draggingChildCategoryId.value = '';
}

function requestRemoveChildCategory(childId) {
  pendingDeleteChildCategoryId.value = childId;
}

function cancelRemoveChildCategory() {
  pendingDeleteChildCategoryId.value = '';
}

async function confirmRemoveChildCategory(parentId, childId) {
  if (categoryManagerSaving.value) return;
  const previousRows = serializeCategoryManagerRows();
  categoryManagerRows.value = categoryManagerRows.value.map(item => (
    item.id === parentId ? { ...item, children: item.children.filter(child => child.id !== childId) } : item
  ));
  pendingDeleteChildCategoryId.value = '';
  await persistCategoryManagerRows(previousRows);
}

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
const recycleMode = ref(false);
const recycleBinLoading = ref(false);
const recycleBinError = ref('');
const deletedCustomers = ref([]);
const deletingCustomer = ref(false);
const customerDeleteConfirmOpen = ref(false);
const restoringCustomerId = ref('');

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

function customerParticipants(c) {
  return currentCustomerParticipants(c);
}

function normalizeCrmEmployee(item) {
  const userId = String(item.userId || '').trim();
  const departments = Array.isArray(item.departments) ? item.departments : [];
  return {
    ...employeeSearchFields(item),
    userId,
    name: item.rawName || item.name || userId,
    displayName: item.name || item.rawName || userId,
    avatarUrl: item.avatarUrl || '',
    departments: departments.map(department => {
      const memberLevel = normalizeCrmMemberLevel(department.memberLevel);
      const memberLevelOrderValue = Number(department.memberLevelOrder);
      const memberOrderValue = Number(department.memberOrder);
      return {
        id: String(department.deptId ?? department.id ?? '').trim(),
        name: department.name || String(department.deptId ?? department.id ?? '').trim(),
        memberLevel,
        memberLevelOrder: Number.isFinite(memberLevelOrderValue) ? memberLevelOrderValue : crmMemberLevelOrderValue(memberLevel),
        memberOrder: Number.isFinite(memberOrderValue) ? memberOrderValue : 10_000_000,
      };
    }).filter(department => department.id || department.name),
  };
}

function normalizeCrmMemberLevel(level) {
  const value = String(level || '').trim();
  return Object.prototype.hasOwnProperty.call(crmMemberLevelOrder, value) ? value : defaultCrmMemberLevel;
}

function crmMemberLevelOrderValue(level) {
  return crmMemberLevelOrder[normalizeCrmMemberLevel(level)] ?? 99;
}

function crmDepartmentMemberOrderValue(department) {
  const value = Number(department?.memberOrder);
  return Number.isFinite(value) ? value : 10_000_000;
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
  mapEmployeeError.value = '';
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
    mapEmployeeError.value = error?.message || 'CRM 人员目录加载失败';
    if (!isCustomerMapPage.value) crmError.value = mapEmployeeError.value;
  } finally {
    crmDirectoryLoading.value = false;
  }
}

function employeeLabel(employee) {
  if (!employee) return '';
  return employee.name || employee.displayName || employee.userId || '';
}

function compareCrmOrgSortKeys(left, right) {
  for (let index = 0; index < 3; index += 1) {
    const diff = Number(left[index] || 0) - Number(right[index] || 0);
    if (diff !== 0) return diff;
  }
  return String(left[3] || '').localeCompare(String(right[3] || ''), 'zh-Hans-CN');
}

function employeeCrmOrgSortKey(employee) {
  const departments = filterDepartmentsByCrmEnabledScope(employee?.departments || []);
  const label = employeeLabel(employee);
  if (!departments.length) return [10_000_000, 99, 10_000_000, label];
  return departments
    .map(department => [
      departmentOrderValue(department, crmDepartmentOrderMap.value),
      Number.isFinite(Number(department.memberLevelOrder)) ? Number(department.memberLevelOrder) : crmMemberLevelOrderValue(department.memberLevel),
      crmDepartmentMemberOrderValue(department),
      label,
    ])
    .sort(compareCrmOrgSortKeys)[0];
}

function sortEmployeesByCrmOrgOrder(employees = []) {
  return [...(Array.isArray(employees) ? employees : [])].sort((left, right) => (
    compareCrmOrgSortKeys(employeeCrmOrgSortKey(left), employeeCrmOrgSortKey(right))
  ));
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

function customerMatchesDepartmentFilter(customer, departmentName) {
  const normalizedDepartment = String(departmentName || '').trim();
  if (!normalizedDepartment) return true;
  const names = customerDepartmentNames(customer);
  if (normalizedDepartment === unassignedDepartmentLabel) return !names.length;
  return names.includes(normalizedDepartment);
}

function ownerCrmOrgSortKey(ownerName, rows = tableCustomerRows.value) {
  const normalizedOwner = String(ownerName || '').trim();
  const employee = findEmployeeByName(normalizedOwner);
  if (employee) {
    return employeeCrmOrgSortKey(employee);
  }
  const rowDepartmentNames = sortDepartmentNamesByOrder([...new Set((rows || [])
    .filter(row => String(row?.owner || '').trim() === normalizedOwner)
    .flatMap(customerDepartmentNames)
    .filter(Boolean))], crmDepartmentOrderMap.value);
  if (rowDepartmentNames.length) {
    return [departmentOrderValue({ name: rowDepartmentNames[0] }, crmDepartmentOrderMap.value), 99, 10_000_000, normalizedOwner];
  }
  return [10_000_000, 99, 10_000_000, normalizedOwner];
}

function sortOwnerNamesByDepartmentOrder(names = [], rows = tableCustomerRows.value) {
  return [...new Set((Array.isArray(names) ? names : []).map(name => String(name || '').trim()).filter(Boolean))]
    .sort((a, b) => {
      return compareCrmOrgSortKeys(ownerCrmOrgSortKey(a, rows), ownerCrmOrgSortKey(b, rows));
    });
}

function customerDepartmentLabel(customer) {
  const names = customerDepartmentNames(customer);
  return names.length ? names.join(' / ') : '';
}

function normalizeParticipantNames(names = []) {
  const validNames = new Set(participantOptions.value);
  return [...new Set((Array.isArray(names) ? names : []).filter(name => validNames.has(name)))];
}

function normalizeRegionProvinceName(value) {
  return canonicalProvinceName(value);
}

function isDirectMunicipalityProvince(value) {
  return isMunicipality(value);
}

function normalizeRegionCityName(value) {
  return String(value || '').trim();
}

function normalizeCrmRegion(item) {
  const name = String(item?.name || '').trim();
  if (!name) return null;
  const cities = Array.isArray(item?.cities) ? item.cities : [];
  return {
    id: String(item?.id || '').trim(),
    name,
    cities: cities
      .map(city => normalizeRegionCityName(city?.name || city))
      .filter(Boolean),
  };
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
  form.participants = ownerFirstParticipants(form.participants, form.owner);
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
  const removed = manuallyRemovedParticipantNames.value;
  forgetManualParticipantRemoval(newOwner);
  form.participants = mergeOwnerParticipants(currentParticipants, oldOwner, newOwner, removed);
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
  const employees = [...crmTransferEmployees.value, ...crmEmployees.value].filter(employee => {
    const userId = String(employee?.userId || '').trim();
    if (!userId || seen.has(userId)) return false;
    seen.add(userId);
    return true;
  });
  return sortEmployeesByCrmOrgOrder(employees);
});
const crmEnabledEmployees = computed(() => sortEmployeesByCrmOrgOrder(
  crmAssignableEmployees.value.filter(employee => filterDepartmentsByCrmEnabledScope(employee.departments || []).length),
));
const crmVisibleFilterEmployees = computed(() => sortEmployeesByCrmOrgOrder(
  crmEmployees.value.filter(employee => filterDepartmentsByCrmEnabledScope(employee.departments || []).length),
));
const participantOptions = computed(() => crmEnabledEmployees.value.map(employee => employee.name).filter(Boolean));

const participantSuggestions = computed(() => {
  const q = participantSearch.value.trim().toLowerCase();
  const selected = new Set(form.participants || []);
  return crmEnabledEmployees.value
    .filter(employee => !selected.has(employee.name))
    .filter(employee => matchesEmployeeSearch(q, employee));
});

const participantKeyboardOptions = computed(() => {
  return participantSuggestions.value.map(employee => ({ value: employee.name, isNew: false }));
});

const regionItems = computed(() => regionDirectory.items.map(normalizeCrmRegion).filter(Boolean));
const regionCitiesByProvince = computed(() => {
  const map = {};
  regionItems.value.forEach(region => {
    map[region.name] = region.cities;
  });
  return map;
});
const regionProvinceNames = computed(() => regionItems.value.map(region => region.name));
const editProvinceKey = computed(() => normalizeRegionProvinceName(form.province));
const editCityOptions = computed(() => regionCitiesByProvince.value[editProvinceKey.value] || []);
const canEditSelectedCustomerOwner = computed(() => isCreatingCustomer.value || selectedCustomer.value?.canEditOwner !== false);
const ownerEmployeeOptions = computed(() => crmEnabledEmployees.value);
const selectedOwnerDepartments = computed(() => employeeDepartmentsByName(form.owner));
const formOwnerOptions = computed(() => ownerEmployeeOptions.value.map(employee => ({ value: employee.name, label: employee.name })));
const fixedDepartmentOptions = computed(() => {
  const departments = crmDepartmentScope.value.length
    ? crmDepartmentScope.value
    : (crmEnabledDepartmentOrder.value.length ? crmEnabledDepartmentOrder.value : normalizeCrmDepartments(props.enabledCrmDepartments));
  return sortDepartmentsByOrder(departments, crmDepartmentOrderMap.value)
    .map(department => department.name)
    .filter(Boolean)
    .map(value => ({ value, label: value }))
    .concat(
      (customerFilterOptions.value.departments || []).some(option => (option.value || option.label) === unassignedDepartmentLabel)
        ? [{ value: unassignedDepartmentLabel, label: unassignedDepartmentLabel }]
        : [],
    );
});
const formDepartmentOptions = computed(() => {
  const departmentsForOwner = selectedOwnerDepartments.value.length
    ? selectedOwnerDepartments.value
    : (crmEnabledDepartmentOrder.value.length ? crmEnabledDepartmentOrder.value : crmDepartmentScope.value);
  return departmentsForOwner.map(department => ({ value: department.name, label: department.name }));
});
const bulkTransferOwnerOptions = computed(() => sortEmployeesByCrmOrgOrder(crmTransferEmployees.value).map(employee => ({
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
const customerFieldLabels = {
  countryCode: '国家',
  name: '客户名称',
  categoryLevel1Id: '客户一级分类',
  categoryLevel2Id: '客户二级分类',
  department: '所属部门',
  province: '省份',
  city: '城市',
  owner: '业务员',
};
const isCustomerInfoComplete = computed(() => {
  const requiredValues = [
    form.name,
    form.categoryLevel1Id,
    form.categoryLevel2Id,
    form.province,
    form.city,
  ];
  return requiredValues.every(value => String(value || '').trim());
});

function enrichedCustomer(c) {
  c = currentCustomer(c);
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
        departments: Array.isArray(item?.departments) ? item.departments : [],
        exact: Boolean(item?.exact),
        score: Number(item?.score || 0),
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
    participantUserId: filterParticipant.value || undefined,
    province: listProvince.value || undefined,
    city: listCity.value || undefined,
    registrySource: filterRegistrySource.value || undefined,
    categoryLevel1Id: activeCustomerCategoryId.value || undefined,
    categoryLevel2Id: activeCustomerCategoryLevel2Id.value || undefined,
    name: filterName.value || undefined,
    q: listSearch.value || undefined,
    ownershipStatus: filterOwnershipStatus.value || undefined,
    publicOnly: filterOwnershipStatus.value === 'public' ? 1 : undefined,
    sortKey: customerSort.key || undefined,
    sortDirection: customerSort.direction || undefined,
    ...extra,
  };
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
    if (seq !== customerListRequestSeq.value) return;
    crmError.value = error?.message || 'CRM 数据加载失败';
  } finally {
    if (seq === customerListRequestSeq.value) {
      crmLoading.value = false;
    }
  }
}

async function refreshCustomerNameDuplicateSuggestions({ immediate = false } = {}) {
  window.clearTimeout(customerNameDuplicateTimer);
  const run = async () => {
    const name = String(form.name || '').trim();
    const currentId = String(selectedCustomer.value?.id || '').startsWith('customer-new-')
      ? ''
      : String(selectedCustomer.value?.id || '');
    if (normalizeCustomerNameForDedupe(name).length < 2) {
      customerNameDuplicateRemoteRecords.value = [];
      customerNameDuplicateLoading.value = false;
      return;
    }
    const seq = customerNameDuplicateSeq.value + 1;
    customerNameDuplicateSeq.value = seq;
    customerNameDuplicateLoading.value = true;
    try {
      const options = await loadCustomerNameOptions({
        duplicate: 1,
        scope: 'all',
        includeMeta: 0,
        optionSearch: name,
        excludeCustomerId: currentId || undefined,
        limit: 5,
      });
      if (seq === customerNameDuplicateSeq.value) {
        customerNameDuplicateRemoteRecords.value = normalizeCustomerReferenceItems(options);
      }
    } catch {
      if (seq === customerNameDuplicateSeq.value) {
        customerNameDuplicateRemoteRecords.value = [];
      }
    } finally {
      if (seq === customerNameDuplicateSeq.value) {
        customerNameDuplicateLoading.value = false;
      }
    }
  };
  if (immediate) {
    await run();
    return;
  }
  customerNameDuplicateTimer = window.setTimeout(run, 260);
}

onMounted(loadCrmData);
onMounted(loadCrmDirectory);
onMounted(() => loadCategoryManagerRows());
onMounted(loadCrmRegionRows);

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
  if (!canLeaveInlineCategory()) return;
  if (inlineCategoryUnlocked.value) {
    resetInlineCategoryRow();
    inlineCategoryUnlocked.value = false;
  }
  if (restoringCustomerId.value) return;
  if (recycleMode.value) {
    recycleMode.value = false;
    recycleBinError.value = '';
    listPage.value = 1;
    mapPage.value = 1;
    closeDetail();
    if (isServerCustomerListPage.value) {
      loadCustomerPage();
    }
    return;
  }
  recycleMode.value = true;
  listPage.value = 1;
  mapPage.value = 1;
  closeDetail();
  refreshRecycleBin();
}

const enrichedCustomers = computed(() => customerRecords.value.map(enrichedCustomer));
const enrichedDeletedCustomers = computed(() => deletedCustomers.value.map(enrichedCustomer));
const tableCustomerRows = computed(() => recycleMode.value ? enrichedDeletedCustomers.value
  // The map only displays identity, department and counts. Enrich one customer
  // when opening its details instead of normalizing every full record on entry.
  : isCustomerMapPage.value ? customerRecords.value : enrichedCustomers.value);
const customerNameDuplicateSuggestions = computed(() => buildCustomerNameDuplicateSuggestions(
  form.name,
  customerNameDuplicateRemoteRecords.value,
  selectedCustomer.value?.id || '',
));
const hasExactCustomerNameDuplicate = computed(() => customerNameDuplicateSuggestions.value.some(item => item.exact));
const recycleButtonClass = computed(() => [
  'flex h-8 shrink-0 items-center gap-1.5 rounded-md border px-3 text-sm font-semibold transition-all disabled:cursor-not-allowed disabled:opacity-60',
  recycleMode.value
    ? 'border-red-300 bg-red-50 text-red-700 shadow-[0_0_0_3px_rgba(248,113,113,0.18),0_8px_22px_rgba(248,113,113,0.22)] ring-1 ring-red-200'
    : 'border-slate-300 bg-white text-slate-700 shadow-sm hover:border-slate-400 hover:bg-slate-50',
]);

const independentFilteredCustomers = computed(() => {
  const source = tableCustomerRows.value;
  const name = filterName.value.trim().toLowerCase();
  if (isServerCustomerListPage.value) {
    return source;
  }
  return source.filter(r => {
    if (activeCustomerCategoryId.value && r.categoryLevel1Id !== activeCustomerCategoryId.value) return false;
    if (activeCustomerCategoryLevel2Id.value && r.categoryLevel2Id !== activeCustomerCategoryLevel2Id.value) return false;
    if (filterDept.value && !customerMatchesDepartmentFilter(r, filterDept.value)) return false;
    if (filterOwner.value && r.owner !== filterOwner.value) return false;
    if (filterParticipant.value && !currentCustomer(r).participantUserIds?.includes(filterParticipant.value)) return false;
    if (listProvince.value && r.province !== listProvince.value) return false;
    if (listCity.value && r.city !== listCity.value) return false;
    if (filterRegistrySource.value && customerRegistrySource(r) !== filterRegistrySource.value) return false;
    if (filterOwnershipStatus.value && customerOwnershipStatus(r) !== filterOwnershipStatus.value) return false;
    if (name && !r.name.toLowerCase().includes(name)) return false;
    return true;
  });
});

const listFilteredCustomers = computed(() => {
  const search = listSearch.value.trim().toLowerCase();
  if (isServerCustomerListPage.value) {
    return independentFilteredCustomers.value;
  }
  const rows = !search ? independentFilteredCustomers.value : independentFilteredCustomers.value.filter(r =>
    r.name.toLowerCase().includes(search) ||
    String(r.owner || '').toLowerCase().includes(search) ||
    String(r.name || '').toLowerCase().includes(search),
  );
  return isServerCustomerListPage.value ? rows : sortCustomerRows(rows);
});

const customerSortableColumns = {
  lastActivity: { label: '最近拜访时间', type: 'date' },
};

function sortValueForCustomer(row, key) {
  if (customerSortableColumns[key]?.type === 'date') {
    const time = Date.parse(String(row?.[key] || '').replace(' ', 'T'));
    return Number.isNaN(time) ? 0 : time;
  }
  return Number(row?.[key] || 0);
}

function sortCustomerRows(rows) {
  const { key, direction } = customerSort;
  if (!key || !direction || !customerSortableColumns[key]) return rows;
  const multiplier = direction === 'desc' ? -1 : 1;
  return [...rows].sort((a, b) => {
    const diff = sortValueForCustomer(a, key) - sortValueForCustomer(b, key);
    if (diff !== 0) return diff * multiplier;
    return String(a.name || '').localeCompare(String(b.name || ''), 'zh-Hans-CN');
  });
}

function setCustomerSort(key, direction) {
  if (!canLeaveInlineCategory()) return;
  if (!customerSortableColumns[key]) return;
  if (customerSort.key === key && customerSort.direction === direction) {
    customerSort.key = '';
    customerSort.direction = '';
    return;
  }
  customerSort.key = key;
  customerSort.direction = direction;
}

function customerSortHeaderClass(key) {
  return [
    'inline-flex items-center justify-center gap-1',
    customerSort.key === key ? 'text-blue-600' : 'text-gray-500',
  ];
}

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

watch(
  () => props.externalCustomers,
  value => {
    if (Array.isArray(value)) {
      customerRecords.value = [...value].filter(customer => !customer.deleted);
      customerListTotal.value = customerRecords.value.length;
    }
  },
);

watch(recycleMode, () => {
  Object.keys(dropdowns).forEach(key => {
    dropdowns[key] = false;
  });
});

watch([filterDept, filterOwner, filterParticipant, listProvince, listCity, filterRegistrySource, filterOwnershipStatus, filterName, listSearch, activeCustomerCategoryId, activeCustomerCategoryLevel2Id], () => {
  const wasFirstPage = listPage.value === 1;
  listPage.value = 1;
  resetCustomerListPageCache();
  if (isServerCustomerListPage.value) {
    if (wasFirstPage) loadCustomerPage({
      includeMeta: filterDept.value === unassignedDepartmentLabel ? 1 : undefined,
    });
  }
});

watch(() => `${customerSort.key}:${customerSort.direction}`, () => {
  const wasFirstPage = listPage.value === 1;
  listPage.value = 1;
  mapPage.value = 1;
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

watch(isCustomerCategoryPage, active => {
  if (active) {
    loadCategoryManagerRows();
  }
}, { immediate: true });

async function openDetailTarget(target) {
  if (!target?.id && !target?.name) return false;
  let customer = enrichedCustomers.value.find(c =>
    (target.id && c.id === target.id) ||
    (target.name && c.name === target.name)
  );
  if (!customer && target.id) {
    try {
      const freshCustomer = await loadCustomer(target.id);
      if (freshCustomer?.id) {
        syncCustomerRecord(freshCustomer);
        customer = freshCustomer;
      }
    } catch {
      customer = null;
    }
  }
  if (!customer && target.name) {
    customer = {
      id: target.id || '',
      name: target.name,
      addressScope: target.addressScope || 'domestic',
      countryCode: target.countryCode || '',
      countryName: target.countryName || '',
      district: target.district || '',
      province: target.province || '',
      city: target.city || '',
      address: target.address || '',
      deleted: false,
    };
  }
  if (!customer) return false;
  await openDetail(customer);
  if (target.edit === true && selectedCustomer.value?.id === customer.id
    && customerDetailLoadedId.value === customer.id && selectedCustomer.value.canEdit === true && !customerSaveError.value) {
    // A direct edit entry must wait for the region snapshot before normalizing the saved province.
    await loadCrmRegionRows();
    if (selectedCustomer.value?.id === customer.id && customerDetailLoadedId.value === customer.id) {
      if (regionDirectory.revision) startEdit();
      else customerSaveError.value = '区域目录读取失败，请刷新后编辑客户资料';
    }
  }
  return true;
}

function syncCustomerRecord(customer) {
  if (!customer?.id) return;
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
  async target => {
    if (target && await openDetailTarget(target)) {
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
  { immediate: true },
);

function requestCreateRelationCustomer({ rowId, name }) {
  if (!customerCanEdit.value || !editing.value) return;
  relationCustomerCreateRequest.value = { rowId, name, at: Date.now() };
}

function handleRelationCustomerCreated(customer) {
  customerPortraitRef.value?.assignCreatedCustomer(relationCustomerCreateRequest.value?.rowId, customer);
  relationCustomerCreateRequest.value = null;
}

watch(() => form.province, province => {
  if (!editing.value || !regionDirectory.revision) return;
  if (province === selectedCustomer.value?.province && form.city === selectedCustomer.value?.city) return;
  const options = regionCitiesByProvince.value[normalizeRegionProvinceName(province)] || [];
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

watch(() => form.name, () => {
  if (!editing.value) return;
  refreshCustomerNameDuplicateSuggestions();
});

watch(editing, active => {
  if (!active) {
    window.clearTimeout(customerNameDuplicateTimer);
    customerNameDuplicateLoading.value = false;
    customerNameDuplicateRemoteRecords.value = [];
  }
});

watch(crmEmployees, () => {
  if (!isCreatingCustomer.value || !editing.value || form.owner) return;
  const currentEmployee = findCurrentEmployee();
  if (currentEmployee) {
    setOwner(currentEmployee);
  }
});

function resetCustomerFilters() {
  if (!canLeaveInlineCategory()) return;
  filterDept.value = '';
  filterOwner.value = '';
  filterParticipant.value = '';
  listProvince.value = '';
  listCity.value = '';
  filterRegistrySource.value = '';
  filterOwnershipStatus.value = '';
  filterName.value = '';
  filterSearchTerms.customer = '';
  window.clearTimeout(customerNameApplyTimer);
  listSearch.value = '';
  activeCustomerCategoryId.value = '';
  activeCustomerCategoryLevel2Id.value = '';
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
  if (!canLeaveInlineCategory()) return;
  if (recycleMode.value) return;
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

function createCustomer() {
  if (props.readOnly) return;
  if (!canLeaveInlineCategory()) return;
  if (recycleMode.value) return;
  customerNameDuplicateRemoteRecords.value = [];
  window.clearTimeout(customerNameDuplicateTimer);
  const id = `customer-new-${Date.now()}`;
  const currentEmployee = findCurrentEmployee();
  const defaultOwner = currentEmployee ? employeeLabel(currentEmployee) : '';
  const defaultDepartment = filterDepartmentsByCrmScope(currentEmployee?.departments || [])[0]?.name || '';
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
    type: '',
    industry: '教育',
    categoryLevel1Id: '',
    categoryLevel2Id: '',
    categoryLevel1: '',
    categoryLevel2: '',
    province: '',
    city: '',
    address: '',
    contact: '',
    phone: '',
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
    location: {},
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
  customerSaveError.value = '';
  customerFieldErrors.value = new Set();
  contactDraftRows.value = [];
  addContactDraftRow();
  deletedContactIds.value = [];
  contactDeleteConfirmId.value = '';
  visitDetail.value = null;
  customerHistoryOpen.value = false;
  customerMoreOpen.value = false;
  closeParticipantPicker();
  setCustomerEditSnapshot();
}

function createCustomerFromExternalRequest(request = {}) {
  if (props.readOnly) return;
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
    addressScope: form.addressScope || 'domestic',
    countryCode: form.countryCode || '',
    district: form.district || '',
    name: normalizeComparableValue(form.name),
    taxNumber: normalizeComparableValue(form.taxNumber),
    bankName: normalizeComparableValue(form.bankName),
    bankAccount: normalizeComparableValue(form.bankAccount),
    businessAddress: normalizeComparableValue(form.businessAddress),
    businessPhone: normalizeComparableValue(form.businessPhone),
    categoryLevel1Id: normalizeComparableValue(form.categoryLevel1Id),
    categoryLevel2Id: normalizeComparableValue(form.categoryLevel2Id),
    province: normalizeComparableValue(form.province),
    city: normalizeComparableValue(form.city),
    address: normalizeComparableValue(form.address),
    remark: normalizeComparableValue(form.remark),
    registryProfile: form.registryProfile || null,
    owner: normalizeComparableValue(form.owner),
    participants: normalizeComparableValue(form.participants),
    contacts: contactDraftRows.value,
    deletedContactIds: deletedContactIds.value,
  });
}

function currentCustomerFieldsEditSnapshot() {
  return JSON.stringify({
    addressScope: form.addressScope || 'domestic',
    countryCode: form.countryCode || '',
    district: form.district || '',
    name: normalizeComparableValue(form.name),
    taxNumber: normalizeComparableValue(form.taxNumber),
    bankName: normalizeComparableValue(form.bankName),
    bankAccount: normalizeComparableValue(form.bankAccount),
    businessAddress: normalizeComparableValue(form.businessAddress),
    businessPhone: normalizeComparableValue(form.businessPhone),
    categoryLevel1Id: normalizeComparableValue(form.categoryLevel1Id),
    categoryLevel2Id: normalizeComparableValue(form.categoryLevel2Id),
    province: normalizeComparableValue(form.province),
    city: normalizeComparableValue(form.city),
    address: normalizeComparableValue(form.address),
    remark: normalizeComparableValue(form.remark),
    registryProfile: form.registryProfile || null,
    owner: normalizeComparableValue(form.owner),
    participants: normalizeComparableValue(form.participants),
  });
}

function setCustomerEditSnapshot() {
  customerEditSnapshot.value = currentCustomerEditSnapshot();
  customerFieldsEditSnapshot.value = currentCustomerFieldsEditSnapshot();
}

function hasPendingCustomerChanges() {
  if (mapLocationEditor.value?.dirty) return true;
  if (customerPortraitRef.value?.dirty) return true;
  if (customerCompanyRatingRef.value?.dirty) return true;
  if (inlineCategoryDirty.value) return true;
  if (
    String(categoryDraft.name || '').trim()
    || String(childCategoryDraft.name || '').trim()
    || editingCategoryId.value
    || editingChildCategoryId.value
  ) return true;
  if (!selectedCustomer.value) return false;
  if (editing.value && currentCustomerEditSnapshot() !== customerEditSnapshot.value) return true;
  return false;
}

defineExpose({
  requestClose: requestCloseDetail,
  isBusy: () => customerSaving.value || businessLockActive.value || inlineCategorySaving.value || Boolean(mapLocationEditor.value?.saving || customerPortraitRef.value?.busy || customerCompanyRatingRef.value?.busy
    || nestedOpportunityComponentRef.value?.isBusy?.() || relationCustomerComponentRef.value?.isBusy?.()),
  hasPendingChanges: () => Boolean(
    customerSaving.value || businessLockActive.value || hasPendingCustomerChanges()
    || nestedOpportunityComponentRef.value?.hasPendingChanges?.()
    || relationCustomerComponentRef.value?.hasPendingChanges?.()
    || visitDetailComponentRef.value?.hasPendingChanges?.()
  ),
});

async function openDetail(customer) {
  if (!canLeaveInlineCategory()) return;
  if (businessLockActive.value) return;
  const requestedId = customer?.id;
  customerDetailLoadedId.value = '';
  isCreatingCustomer.value = false;
  draftCustomerId.value = '';
  selectedCustomer.value = enrichedCustomer(customer);
  customerContactsSectionRef.value?.collapse();
  customerPortraitRef.value?.collapseSections();
  portraitContacts.value = [];
  drawerTab.value = 'basic';
  editing.value = false;
  resumeEditAfterBusinessLock.value = false;
  contactDraftRows.value = [];
  deletedContactIds.value = [];
  contactDeleteConfirmId.value = '';
  visitDetail.value = null;
  customerHistoryOpen.value = false;
  customerMoreOpen.value = false;
  customerSaveError.value = '';
  if (!requestedId) return;
  try {
    const [freshCustomer, contacts] = await Promise.all([
      loadCustomer(requestedId),
      loadCustomerContacts(requestedId),
    ]);
    if (selectedCustomer.value?.id !== requestedId) return;
    portraitContacts.value = contacts;
    customerDetailLoadedId.value = requestedId;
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
  customerDetailLoadedId.value = '';
  relationCustomerCreateRequest.value = null;
  portraitContacts.value = [];
  if (isCreatingCustomer.value && draftCustomerId.value) {
    customerContacts.delete(draftCustomerId.value);
  }
  isCreatingCustomer.value = false;
  externalCreateActive.value = false;
  closeConfirmOpen.value = false;
  customerEditSnapshot.value = null;
  customerFieldsEditSnapshot.value = '';
  draftCustomerId.value = '';
  editing.value = false;
  resumeEditAfterBusinessLock.value = false;
  contactDraftRows.value = [];
  deletedContactIds.value = [];
  contactDeleteConfirmId.value = '';
  drawerTab.value = 'basic';
  visitDetail.value = null;
  customerHistoryOpen.value = false;
  customerMoreOpen.value = false;
  selectedCustomer.value = null;
  drawerCustomerFromMap.value = null;
  customerSaveError.value = '';
  customerFieldErrors.value = new Set();
  clearManualParticipantRemovals();
  emit('close');
}

function isCustomerFormTab(tab) {
  return tab === 'basic';
}

function isBasicSectionTab(tab) {
  return tab === 'basic';
}

function applyBusinessLock(customer) {
  syncCustomerRecord(customer);
  selectedCustomer.value = enrichedCustomer(customer);
  if (drawerCustomerFromMap.value?.id === customer.id) drawerCustomerFromMap.value = enrichedCustomer(customer);
  resetCustomerListPageCache();
  customerSaveError.value = '';
}

function refreshPortraitAfterRatingSave() {
  if (!customerPortraitRef.value?.dirty) customerPortraitRef.value?.reload?.();
}

async function prepareBusinessLockChange() {
  if (editing.value && hasPendingCustomerChanges()) {
    await saveEdit();
    if (editing.value || customerSaveError.value) {
      throw new Error(customerSaveError.value || '客户信息保存失败，请重试');
    }
    resumeEditAfterBusinessLock.value = true;
  }
  return selectedCustomer.value;
}

function setBusinessLockActive(active) {
  businessLockActive.value = active;
  if (!active && resumeEditAfterBusinessLock.value) {
    resumeEditAfterBusinessLock.value = false;
    startEdit();
  }
}

function setDrawerTab(tab) {
  if (props.readOnly && tab !== 'basic') return;
  if (customerSaving.value || businessLockActive.value || customerPortraitRef.value?.busy || customerCompanyRatingRef.value?.busy) return;
  if ((editing.value || isCreatingCustomer.value) && !isCustomerFormTab(tab)) return;
  customerSaveError.value = '';
  drawerTab.value = tab;
  ensureCustomerTabData(tab);
  closeParticipantPicker();
  nextTick(() => customerDetailBodyRef.value?.scrollTo({ top: 0 }));
  // Finish the customer draft before navigating to another detail page.
}

function revealCustomerField(field) {
  drawerTab.value = 'basic';
  if (field !== 'owner') customerBasicSectionRef.value?.expand();
  nextTick(() => customerDetailBodyRef.value?.querySelector(`[data-customer-field="${field}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }));
}

watch(editing, active => {
  if (!active) return;
  nextTick(() => {
    customerBasicSectionRef.value?.expand();
    customerContactsSectionRef.value?.expand();
    customerPortraitRef.value?.expandSections?.();
    customerCompanyRatingRef.value?.expandSections?.();
  });
});

function startEdit() {
  if (!customerCanEdit.value) return;
  if (businessLockActive.value) return;
  if (recycleMode.value) return;
  const c = selectedCustomer.value;
  if (!c || c.canEdit === false) return;
  drawerTab.value = 'basic';
  customerNameDuplicateRemoteRecords.value = [];
  window.clearTimeout(customerNameDuplicateTimer);
  const categoryIds = resolveCustomerCategoryIds(c);
  assignCustomerForm({
    name: c.name,
    addressScope: c.addressScope || 'domestic',
    countryCode: c.countryCode || '',
    countryName: c.countryName || '',
    district: c.district || '',
    taxNumber: c.taxNumber || '',
    bankName: c.bankName || '',
    bankAccount: c.bankAccount || '',
    businessAddress: c.businessAddress || '',
    businessPhone: c.businessPhone || '',
    categoryLevel1Id: categoryIds.categoryLevel1Id,
    categoryLevel2Id: categoryIds.categoryLevel2Id,
    categoryLevel1: c.categoryLevel1 || '',
    categoryLevel2: c.categoryLevel2 || '',
    province: normalizeRegionProvinceName(c.province),
    city: c.city || '',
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
  customerFieldErrors.value = new Set();
  contactDraftRows.value = getContacts(c.id).map(contact => ({ ...contact }));
  deletedContactIds.value = [];
  contactDeleteConfirmId.value = '';
  editing.value = true;
  if (!contactDraftRows.value.length) addContactDraftRow();
  setCustomerEditSnapshot();
}

function cancelEdit() {
  if (customerSaving.value) return;
  if (isCreatingCustomer.value) {
    requestCloseDetail();
    return;
  }
  customerSaveError.value = '';
  customerFieldErrors.value = new Set();
  customerPortraitRef.value?.cancel?.();
  customerCompanyRatingRef.value?.cancel?.();
  contactDraftRows.value = [];
  deletedContactIds.value = [];
  contactDeleteConfirmId.value = '';
  editing.value = false;
  customerEditSnapshot.value = null;
  customerFieldsEditSnapshot.value = '';
}

function requestCloseDetail() {
  if (nestedOpportunityOpen.value || relationCustomerCreateRequest.value || visitDetail.value || customerHistoryOpen.value) return;
  if (customerSaving.value || businessLockActive.value || customerPortraitRef.value?.busy || customerCompanyRatingRef.value?.busy) return;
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

async function saveAndCloseDetail() {
  closeConfirmOpen.value = false;
  await saveEdit();
  if (!customerSaveError.value && !editing.value && selectedCustomer.value) {
    closeDetail();
  }
}

function requestDeleteCustomer() {
  if (!customerCanEdit.value) return;
  if (businessLockActive.value) return;
  if (!selectedCustomer.value || isCreatingCustomer.value || editing.value) return;
  customerSaveError.value = '';
  customerDeleteConfirmOpen.value = true;
}

async function toggleCustomerMoreMenu() {
  customerMoreOpen.value = !customerMoreOpen.value;
  if (customerMoreOpen.value) {
    await nextTick();
    customerMoreRef.value?.querySelector('[role="menuitem"]')?.focus();
  }
}

function closeCustomerMoreMenu(restoreFocus = false) {
  customerMoreOpen.value = false;
  if (restoreFocus) nextTick(() => customerMoreTriggerRef.value?.focus());
}

function openCustomerHistoryFromMenu() {
  closeCustomerMoreMenu();
  customerHistoryOpen.value = true;
}

function deleteCustomerFromMenu() {
  closeCustomerMoreMenu();
  requestDeleteCustomer();
}

async function confirmDeleteCustomer() {
  if (!customerCanEdit.value) return;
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
  if (props.readOnly || customer?.canEdit === false) return;
  const customerId = customer?.id;
  if (!customerId || restoringCustomerId.value) return;
  restoringCustomerId.value = customerId;
  recycleBinError.value = '';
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
    recycleBinError.value = error?.message || '客户恢复失败';
  } finally {
    restoringCustomerId.value = '';
  }
}

async function saveEdit() {
  if (!customerCanEdit.value || !editing.value) return;
  if (customerSaving.value) return;
  customerSaving.value = true;
  try {
    await persistCustomerEdit();
  } finally {
    customerSaving.value = false;
  }
}

async function persistCustomerEdit() {
  if (!selectedCustomer.value) return;
  customerSaveError.value = '';
  customerFieldErrors.value = new Set();
  const customerFieldsChanged = isCreatingCustomer.value
    || currentCustomerFieldsEditSnapshot() !== customerFieldsEditSnapshot.value;
  const contactChanges = prepareContactDrafts();
  if (contactChanges.error) {
    customerSaveError.value = contactChanges.error;
    customerContactsSectionRef.value?.expand();
    customerDetailBodyRef.value?.querySelector('[data-customer-field="contacts"]')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    return;
  }
  const registryErrors = !customerFieldsChanged || selectedCustomer.value.businessInfoLocked
    ? {}
    : customerRegistryErrors(form.registryProfile, selectedCustomer.value.registryProfile, form.name, selectedCustomer.value?.name);
  if (Object.keys(registryErrors).length) {
    customerFieldErrors.value = new Set(['registryProfile']);
    customerSaveError.value = Object.values(registryErrors).join('、');
    revealCustomerField('registryProfile');
    return;
  }
  const base = selectedCustomer.value;
  const name = String(form.name || '').trim();
  form.name = name;
  const ownerName = canEditSelectedCustomerOwner.value ? form.owner : base.owner;
  const ownerEmployee = findEmployeeByName(ownerName);
  if (customerFieldsChanged) {
    const missing = new Set();
    const categoryUnchanged = !isCreatingCustomer.value && isUnchangedCustomerCategory(form, { ...base, ...resolveCustomerCategoryIds(base) });
    if (!categoryUnchanged && !String(form.categoryLevel1Id || '').trim()) missing.add('categoryLevel1Id');
    if (!categoryUnchanged && (!selectedCustomerCategoryLevel2.value || isUnclassifiedCustomerCategory(selectedCustomerCategoryLevel2.value))) missing.add('categoryLevel2Id');
    if (form.addressScope === 'overseas') {
      if (!String(form.countryCode || '').trim()) missing.add('countryCode');
    } else {
      if (!String(form.province || '').trim()) missing.add('province');
      if (!String(form.city || '').trim()) missing.add('city');
    }
    if (ownerName && !ownerEmployee) missing.add('owner');
    if (missing.size) {
      customerFieldErrors.value = missing;
      customerSaveError.value = `还有必填项未填：${[...missing].map(key => customerFieldLabels[key] || key).join('、')}`;
      revealCustomerField([...missing][0]);
      return;
    }
    if (form.addressScope === 'overseas') {
      try { await loadCountryDirectory(); } catch {
        customerSaveError.value = '国家目录尚未就绪，国外地址暂不能保存，请稍后重试';
        revealCustomerField('countryCode');
        return;
      }
      if (!countryDirectory.ready || !countryDirectory.items.some(row => row.code === form.countryCode)) {
        customerSaveError.value = countryDirectory.preview ? '当前为选择效果预览，国外地址保存将在接口发布后启用' : '请选择后台国家目录中的国家';
        revealCustomerField('countryCode');
        return;
      }
    }
    await refreshCustomerNameDuplicateSuggestions({ immediate: true });
    if (hasExactCustomerNameDuplicate.value) {
      customerFieldErrors.value = new Set(['registryProfile']);
      customerSaveError.value = '客户名称已存在，请先确认是否重复添加';
      revealCustomerField('registryProfile');
      return;
    }
    if (ownerName && !ownerEmployee) {
      customerFieldErrors.value = new Set(['owner']);
      customerSaveError.value = '请选择有效业务员';
      revealCustomerField('owner');
      return;
    }
    if (ownerEmployee && !filterDepartmentsByCrmEnabledScope(ownerEmployee.departments || []).length) {
      customerFieldErrors.value = new Set(['owner']);
      customerSaveError.value = '业务员未启用CRM';
      revealCustomerField('owner');
      return;
    }
  }
  const participantNames = normalizeParticipantNames(form.participants);
  const updates = customerFieldsChanged ? {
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
    owner: ownerEmployee ? ownerName : '',
    ownerUserId: ownerEmployee ? (ownerEmployee.userId || base.ownerUserId || '') : '',
    participants: participantNames,
    participantUserIds: participantUserIdsForNames(participantNames),
    removedParticipantUserIds: participantUserIdsForNames([...manuallyRemovedParticipantNames.value]),
    province: normalizeRegionProvinceName(form.province),
    city: form.city,
    addressScope: form.addressScope || 'domestic',
    countryCode: form.addressScope === 'overseas' ? form.countryCode : '',
    district: form.addressScope === 'overseas' ? '' : (form.district || ''),
    address: String(form.address || '').trim(),
    remark: String(form.remark || '').trim(),
    registryProfile: form.registryProfile || null,
    registryProfileRequired: true,
  } : null;

  if (isCreatingCustomer.value && draftCustomerId.value === base.id) {
    const customer = {
      ...base,
      ...updates,
      isNew: true,
      contact: '',
      phone: '',
      location: {},
    };
    try {
      const saved = await saveCustomer(customer);
      customerRecords.value = [saved, ...customerRecords.value.filter(c => c.id !== saved.id)];
      selectedCustomer.value = enrichedCustomer(saved);
      resetCustomerListPageCache();
      isCreatingCustomer.value = false;
      customerEditSnapshot.value = null;
      customerFieldsEditSnapshot.value = '';
      draftCustomerId.value = '';
    } catch (error) {
      customerSaveError.value = error?.message || '客户保存失败';
      return;
    }
  } else if (updates) {
    try {
      const saved = await saveCustomer({ ...base, ...updates });
      const nextRecords = customerRecords.value.map(c => (c.id === saved.id ? saved : c));
      const updated = nextRecords.find(c => c.id === saved.id) || saved;
      customerRecords.value = nextRecords;
      selectedCustomer.value = enrichedCustomer(updated);
      resetCustomerListPageCache();
      customerFieldsEditSnapshot.value = currentCustomerFieldsEditSnapshot();
    } catch (error) {
      customerSaveError.value = error?.message || '客户保存失败';
      return;
    }
  }
  if (contactChanges.changed) {
    try {
      await saveCustomerContacts(selectedCustomer.value.id, contactChanges.items, {
        deleteIds: contactChanges.deleteIds,
        customer: selectedCustomer.value,
      });
      portraitContacts.value = getContacts(selectedCustomer.value.id);
    } catch (error) {
      form.registryProfile = selectedCustomer.value.registryProfile ? JSON.parse(JSON.stringify(selectedCustomer.value.registryProfile)) : null;
      customerSaveError.value = error?.message || '联系人保存失败，请重试';
      return;
    }
  }
  contactDraftRows.value = getContacts(selectedCustomer.value.id).map(contact => ({ ...contact }));
  customerDetailLoadedId.value = selectedCustomer.value.id;
  deletedContactIds.value = [];
  contactDeleteConfirmId.value = '';
  clearManualParticipantRemovals();
  setCustomerEditSnapshot();

  for (const [component, label] of [
    [customerPortraitRef.value, '客户关系与合作产品'],
    [customerCompanyRatingRef.value, '经销商大客户信息'],
  ]) {
    if (!component?.dirty) continue;
    const saved = await component.save?.();
    if (saved === false) {
      customerSaveError.value = component.error || `${label}保存失败，请检查填写内容后重试`;
      drawerTab.value = 'basic';
      await nextTick();
      await component.revealError?.();
      if (!component.revealError) {
        customerDetailBodyRef.value?.querySelector(`[data-basic-section="${label === '经销商大客户信息' ? 'rating' : 'basic'}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
      return;
    }
  }
  contactDraftRows.value = [];
  deletedContactIds.value = [];
  contactDeleteConfirmId.value = '';
  editing.value = false;
  customerEditSnapshot.value = null;
  customerFieldsEditSnapshot.value = '';
  clearManualParticipantRemovals();
  emit('customer-saved', selectedCustomer.value);
  if (externalCreateActive.value) {
    externalCreateActive.value = false;
    emit('customer-created', selectedCustomer.value);
    closeDetail();
    return;
  }
  if (isServerCustomerListPage.value) {
    await loadCustomerPage();
  }
}

watch(() => form.categoryLevel1Id, () => {
  if (!editing.value) return;
  const original = selectedCustomer.value;
  if (!isCreatingCustomer.value && isUnchangedCustomerCategory(form, { ...original, ...resolveCustomerCategoryIds(original) })) return;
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
});

function selectCustomerCategoryLevel1(value) {
  const nextValue = form.categoryLevel1Id === value ? '' : value;
  const nextCategory = categoryManagerRows.value.find(item => item.id === nextValue) || null;
  form.categoryLevel1Id = nextValue;
  form.categoryLevel1 = nextCategory?.name || '';
  form.categoryLevel2Id = '';
  form.categoryLevel2 = '';
  if (nextValue) {
    customerFieldErrors.value = new Set([...customerFieldErrors.value].filter(key => key !== 'categoryLevel1Id'));
  }
}

function selectCustomerCategoryLevel2(value) {
  if (!form.categoryLevel1Id) return;
  const nextValue = form.categoryLevel2Id === value ? '' : value;
  const nextCategory = selectedCustomerCategoryLevel1.value?.children.find(child => child.id === nextValue) || null;
  form.categoryLevel2Id = nextValue;
  form.categoryLevel2 = nextCategory?.name || '';
  if (nextValue) {
    customerFieldErrors.value = new Set([...customerFieldErrors.value].filter(key => key !== 'categoryLevel2Id'));
  }
}

function toggleParticipant(name) {
  if (name === form.owner) return;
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
  if (name === form.owner) return;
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

const contactFields = ['name', 'phone', 'wechat', 'position', 'remark'];

function addContactDraftRow() {
  if (!editing.value) return;
  contactDraftRows.value.push({
    id: `ct-draft-${crypto.randomUUID()}`,
    name: '', phone: '', wechat: '', position: '', remark: '',
  });
}

function confirmRemoveContactDraft() {
  const id = contactDeleteConfirmId.value;
  if (!id) return;
  if (getContacts(selectedCustomer.value?.id).some(contact => contact.id === id)) {
    deletedContactIds.value = [...new Set([...deletedContactIds.value, id])];
  }
  contactDraftRows.value = contactDraftRows.value.filter(contact => contact.id !== id);
  contactDeleteConfirmId.value = '';
}

function prepareContactDrafts() {
  const saved = getContacts(selectedCustomer.value?.id);
  const savedIds = new Set(saved.map(contact => contact.id));
  const deleteIds = new Set(deletedContactIds.value);
  const items = [];
  for (const contact of contactDraftRows.value) {
    const row = Object.fromEntries(contactFields.map(field => [field, String(contact[field] || '').trim()]));
    if (!contactFields.some(field => row[field])) {
      if (savedIds.has(contact.id)) deleteIds.add(contact.id);
      continue;
    }
    if (!row.name) return { error: '请填写联系人姓名，或清空该行后保存' };
    items.push({ id: contact.id, ...row });
  }
  const comparable = contacts => contacts.map(contact => ({
    id: contact.id,
    ...Object.fromEntries(contactFields.map(field => [field, String(contact[field] || '').trim()])),
  }));
  return {
    items,
    deleteIds: [...deleteIds],
    changed: deleteIds.size > 0 || JSON.stringify(comparable(items)) !== JSON.stringify(comparable(saved)),
  };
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
    '采购预公告池': 'bg-slate-100 text-slate-600',
    '采购结果池': 'bg-emerald-50 text-emerald-700',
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

function paginate(items, page, size) {
  return items.slice((page - 1) * size, page * size);
}

function pageNumbers(total, page) {
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  if (page <= 4) return [1, 2, 3, 4, 5, '...', total];
  if (page >= total - 3) return [1, '...', total - 4, total - 3, total - 2, total - 1, total];
  return [1, '...', page - 1, page, page + 1, '...', total];
}

function mapRecordOwnerId(row) {
  return String(row.ownerUserId || row.currentPersonnel?.ownerUserId || '');
}
function mapEmployeeMatches(row) {
  return !mapEmployeeId.value || mapRecordOwnerId(row) === mapEmployeeId.value;
}
const nationalMapCustomerRows = computed(() => customerRecords.value.filter(mapEmployeeMatches));

function matchesMapCategorySelection(customer) {
  return Boolean(mapCategoryLevel1Id.value && mapCategoryLevel2Id.value
    && customer.categoryLevel1Id === mapCategoryLevel1Id.value && customer.categoryLevel2Id === mapCategoryLevel2Id.value);
}

const mapProvinceNamesByCode = computed(() => {
  const geometryNames = new Map(chinaGeoJson.features.map(feature => [String(feature.properties.id), feature.properties.name]));
  return new Map(regionDirectory.items.map(region => [String(region.code), geometryNames.get(String(region.code))]));
});
const selectedMapProvince = computed(() => {
  // Map labels are presentation only; identify the polygon by its authoritative code.
  const feature = chinaGeoJson.features.find(row => row.properties.name === selectedProvince.value);
  return feature ? regionDirectory.items.find(row => String(row.code) === String(feature.properties.id)) || null : null;
});
const mapEmployeeArea = computed(() => selectedProvince.value ? `${selectedProvince.value}|${selectedCity.value || ''}` : '');
function mapSelectedCityCode(province) {
  const city = selectedCity.value;
  if (!city || city === '全省') return '';
  if (city === '未匹配城市') return UNMATCHED_CITY;
  if (MUNICIPALITY_CODES.has(String(province.code))) return String(province.code);
  return String(province.cities?.find(row => row.name === city)?.code || '');
}
const mapEmployeePeople = computed(() => {
  const region = selectedMapProvince.value;
  if (!region) return crmVisibleFilterEmployees.value;
  const cityCode = mapSelectedCityCode(region);
  const matchesRegion = row => customerInProvince(row, region) && (!cityCode || customerCityCode(row, region) === cityCode);
  const owners = new Set(customerRecords.value.filter(row => !row.deleted && row.addressScope !== 'overseas' && matchesRegion(row)).map(mapRecordOwnerId));
  for (const row of availableMapOpportunities.value) {
    if (matchesRegion(row)) owners.add(mapRecordOwnerId(row));
  }
  return crmVisibleFilterEmployees.value.filter(employee => owners.has(employee.userId));
});
watch(mapEmployeeArea, () => { mapEmployeeId.value = ''; });
const mapVisitShares = useCustomerMapVisitShares(
  () => isCustomerMapPage.value && !mapOpportunityMode.value && (!selectedProvince.value || Boolean(selectedMapProvince.value)),
  () => {
    const province = selectedMapProvince.value;
    const code = province ? mapSelectedCityCode(province) : '';
    return { employeeUserId: mapEmployeeId.value || 'all', provinceCode: province?.code || '',
      cityCode: code === UNMATCHED_CITY ? 'unmatched' : code };
  },
);
const { loading: mapVisitSharesLoading, error: mapVisitSharesError, result: mapVisitSharesResult } = mapVisitShares;
const {
  stage: mapOpportunityStage, busy: mapOpportunitiesLoading, error: mapOpportunitiesError,
  detail: mapOpportunityDetail, load: loadMapOpportunities, mapRows: mapOpportunityRows,
  stageTotals: mapOpportunityStageTotals, results: mapOpportunityResults, availableRows: availableMapOpportunities,
} = useCustomerMapOpportunities({
  active: mapOpportunityMode, customers: customerRecords, province: selectedMapProvince, city: selectedCity,
  matches: mapEmployeeMatches,
  expandPanels: () => { mapCategoryCollapsed.value = false; mapListFoldState().value = false; closeAllFilters(); },
});
const mapData = computed(() => {
  const provinceMap = new Map();
  const rows = mapOpportunityMode.value ? mapOpportunityRows.value : nationalMapCustomerRows.value.filter(matchesMapCategorySelection);
  rows.forEach(c => {
    const province = mapProvinceNamesByCode.value.get(String(c.provinceCode));
    if (!province) return;
    if (!provinceMap.has(province)) provinceMap.set(province, { customerCount: 0, opportunityAmount: 0, dealAmount: 0 });
    const row = provinceMap.get(province);
    row.customerCount += 1;
    row.opportunityAmount += mapMetricValue({ opportunityAmount: c.currentRevenue }, '商机金额');
    row.dealAmount += mapMetricValue({ dealAmount: c.historicalRevenue }, '成交金额');
  });

  return Array.from(provinceMap.entries()).map(([name, totals]) => ({
    name,
    ...totals,
    value: mapMetricValue(totals, mapMetric.value),
  }));
});

const mapValueRange = computed(() => {
  const values = mapData.value.map(item => item.value).filter(value => Number.isFinite(value) && value > 0);
  if (!values.length) return { min: 0, max: 1 };
  const min = Math.min(...values);
  const max = Math.max(...values);
  return { min, max: max > min ? max : min + 1 };
});

watch(mapData, () => {
  if (!selectedProvince.value) return;
  const row = mapData.value.find(item => item.name === selectedProvince.value);
  const { min, max } = mapValueRange.value;
  mapProvinceColor.value = row?.value > 0
    ? echartsColor.lerp(Math.max(0, Math.min(1, (row.value - min) / (max - min))), MAP_HEAT_COLORS) : MAP_BASE_COLOR;
});

const provinceRankings = computed(() => {
  const totals = new Map(mapData.value.map(row => [row.name, row]));
  return regionDirectory.items.map((province, index) => ({
    code: String(province.code), name: province.name,
    mapName: mapProvinceNamesByCode.value.get(String(province.code)) || '',
    count: totals.get(mapProvinceNamesByCode.value.get(String(province.code)))?.customerCount || 0,
    value: totals.get(mapProvinceNamesByCode.value.get(String(province.code)))?.value || 0, index,
  })).sort((a, b) => b.value - a.value || a.index - b.index);
});
function highlightMapProvince(name = '') {
  if (selectedProvince.value) return;
  hoveredMapProvince.value = name;
  nationalMapChart.value?.dispatchAction?.({ type: 'downplay', seriesIndex: 0 });
  if (name) nationalMapChart.value?.dispatchAction?.({ type: 'highlight', seriesIndex: 0, name });
}
function handleProvinceHover(params) {
  if (!selectedProvince.value) hoveredMapProvince.value = params?.name || '';
}

const mapOption = computed(() => {
  if (!mapLoaded.value) return {};
  return {
    backgroundColor: 'transparent',
    animation: false,
    tooltip: {
      trigger: 'item',
      backgroundColor: 'rgba(255,255,255,0.95)',
      borderColor: '#e5e7eb',
      textStyle: { color: '#374151' },
      formatter: params => {
        if (!params.data || (!params.value && params.value !== 0)) return params.name;
        const data = params.data;
        if (mapOpportunityMode.value) return `<strong>${params.name}</strong><br/>商机数量：${data.customerCount} 条<br/>商机金额：${formatMapMetric(data.opportunityAmount, '现有商机')}`;
        return `
          <div style="padding:2px 4px;min-width:200px;">
            <div style="font-weight:600;margin-bottom:4px;">${params.name}</div>
            <div style="color:#6b7280;font-size:12px;">客户数量：${formatMapMetric(data.customerCount, '客户数量')}</div>
            <div style="color:#6b7280;font-size:12px;">商机金额：${formatMapMetric(data.opportunityAmount, '商机金额')}</div>
            <div style="color:#6b7280;font-size:12px;">成交金额：${formatMapMetric(data.dealAmount, '成交金额')}</div>
          </div>`;
      },
    },
    visualMap: {
      show: false,
      seriesIndex: selectedProvince.value ? [] : [0],
      left: 18,
      bottom: 18,
      itemWidth: 16,
      itemHeight: 90,
      min: mapValueRange.value.min,
      max: mapValueRange.value.max,
      text: [formatMapMetric(mapValueRange.value.max, mapMetric.value), formatMapMetric(mapValueRange.value.min, mapMetric.value)],
      textStyle: { color: '#64748b', fontSize: 11 },
      calculable: false,
      inRange: { color: MAP_HEAT_COLORS },
    },
    series: [{
      name: '渠道地图',
      type: 'map',
      map: 'china-custom',
      roam: false,
      selectedMode: false,
      layoutCenter: [`${mapCenter.x}%`, `${mapCenter.y}%`],
      layoutSize: `${mapScale.value}%`,
      itemStyle: { areaColor: MAP_BASE_COLOR, ...MAP_BORDERS.province },
      emphasis: {
        itemStyle: { areaColor: '#d4af37', ...MAP_BORDERS.emphasis },
        label: { show: true, color: '#1f2937' },
      },
      label: { show: true, color: '#333', fontSize: 10 },
      data: mapData.value.map(row => ({ ...row, visualMap: row.value !== 0, itemStyle: row.value === 0 ? { areaColor: MAP_BASE_COLOR, color: MAP_BASE_COLOR }
        : selectedProvince.value && row.name === selectedProvince.value ? { areaColor: mapProvinceColor.value } : undefined })),
    }],
  };
});

const normalizedProvinceKey = computed(() => selectedMapProvince.value?.name || null);

const cityMapCustomerRows = computed(() => mapOpportunityMode.value ? mapOpportunityRows.value : mapCustomerListOpen.value
  ? tableCustomerRows.value.filter(c => matchesChannelTableFilters(c, { includeSelectedCity: false }))
  : nationalMapCustomerRows.value.filter(matchesMapCategorySelection));

function matchesChannelTableFilters(c, { includeSelectedCity = true, includeCategories = true } = {}) {
  const name = filterName.value.trim().toLowerCase();
  const search = listSearch.value.trim().toLowerCase();
  const province = selectedMapProvince.value;
  if (!customerInProvince(c, province)) return false;
  if (includeSelectedCity && selectedCity.value && selectedCity.value !== '全省') {
    if (customerCityCode(c, province) !== mapSelectedCityCode(province)) return false;
  }
  if (includeCategories && !matchesMapCategorySelection(c)) return false;
  if (!mapEmployeeMatches(c)) return false;
  if (name && !c.name.toLowerCase().includes(name)) return false;
  if (search && !(
    c.name.toLowerCase().includes(search) ||
    String(c.owner || '').toLowerCase().includes(search) ||
    String(c.name || '').toLowerCase().includes(search)
  )) return false;
  return true;
}

const mapCompanyCategories = computed(() => categoryManagerLoaded.value ? categoryManagerRows.value : []);
const mapSelectedCategory = computed(() => mapCompanyCategories.value.find(row => row.id === mapCategoryLevel1Id.value));
const mapHiddenCategoryIds = computed(() => new Set(mapCategoryPreferences.value?.disabledIds || []));
const mapCategoryCatalog = computed(() => mapCompanyCategories.value.map(parent => ({
  ...parent, children: parent.children.filter(child => !mapHiddenCategoryIds.value.has(child.id)),
})));
const mapHiddenVisitShares = computed(() => {
  const stats = mapVisitShares.record(mapCategoryLevel1Id.value);
  const hidden = stats?.children.filter(row => mapHiddenCategoryIds.value.has(row.id)) || [];
  return [
    { name: '已隐藏分类', count: hidden.reduce((sum, row) => sum + row.count, 0),
      percent: hidden.reduce((sum, row) => sum + Math.round(row.percent * 10), 0) / 10 },
    { name: '未分类', ...stats?.unclassified },
  ].filter(row => row.count > 0);
});
onMounted(async () => {
  if (!isCustomerMapPage.value) return;
  try {
    const result = await apiGet('/api/crm/customer-map-category-preferences');
    if (Array.isArray(result.disabledIds)) mapCategoryPreferences.value ??= result;
  } catch {
    // The settings dialog can retry or report an older production API.
  }
});
function setMapCategorySelection(level1Id = '', level2Id = '') {
  const selection = normalizeMapCategorySelection(mapCategoryCatalog.value, level1Id, level2Id);
  mapCategoryLevel1Id.value = selection.level1Id;
  mapCategoryLevel2Id.value = selection.level2Id;
}
watch(mapCategoryCatalog, () => setMapCategorySelection(mapCategoryLevel1Id.value, mapCategoryLevel2Id.value), { immediate: true });
const mapCategoryOptions = computed(() => countMapCategories(mapCategoryCatalog.value,
  tableCustomerRows.value.filter(c => matchesChannelTableFilters(c, { includeCategories: false }))));
const nationalMapCategoryOptions = computed(() => countMapCategories(mapCategoryCatalog.value, nationalMapCustomerRows.value));
const sidebarMapCategoryOptions = computed(() => selectedProvince.value ? mapCategoryOptions.value : nationalMapCategoryOptions.value);
const nationalMapSubcategoryOptions = computed(() => sidebarMapCategoryOptions.value.find(row => row.id === mapCategoryLevel1Id.value)?.children || []);
const mapSubcategoryGroupName = useId();
function selectMapSubcategory(id) {
  closeAllFilters();
  setMapCategorySelection(mapCategoryLevel1Id.value, id);
}
function nationalMapCategoryCount(row) {
  return !crmLoading.value && !crmError.value ? row.count.toLocaleString('zh-CN') : '—';
}
function nationalMapCategoryLabel(row) {
  return `${row.name}，${nationalMapCategoryCount(row)} 家`;
}
const nationalCategoryPickers = computed(() => [
  { key: 'nationalCategory1', label: '一级分类', value: mapCategoryLevel1Id.value, rows: sidebarMapCategoryOptions.value },
].map(picker => {
  const options = picker.rows.map(row => ({
    value: row.id, label: nationalMapCategoryLabel(row), displayLabel: row.name, trailingText: nationalMapCategoryCount(row),
  }));
  return { ...picker, options,
    selectedOption: options.find(option => option.value === picker.value),
    disabled: categoryManagerLoading.value || !picker.rows.length,
    placeholder: categoryManagerLoading.value ? '加载中…' : `暂无${picker.label}`,
  };
}));
function isNationalCategoryFilter(key) {
  return key === 'nationalCategory1';
}
function dismissNationalCategory(key, restoreFocus = false) {
  closeFilter(key);
  if (restoreFocus) nextTick(() => filterRefs[key]?.querySelector('button')?.focus({ preventScroll: true }));
}
function onNationalCategoryFocusOut(event, key) {
  if (!event.currentTarget.contains(event.relatedTarget)) dismissNationalCategory(key);
}
function onNationalCategoryKeydown(event, key) {
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    dismissNationalCategory(key, true);
    return;
  }
  if (event.key === 'Tab') {
    dismissNationalCategory(key);
    return;
  }
  if (event.key === 'Home' || event.key === 'End') {
    event.preventDefault();
    filterActiveIndex[key] = event.key === 'Home' ? 0 : Math.max(0, filterOptionsFor(key).length - 1);
    keepKeyboardHighlightVisible(event, filterActiveIndex[key]);
    return;
  }
  onFilterSearchKeydown(event, key);
}
watch(nationalCategoryPickers, pickers => {
  for (const picker of pickers) {
    if (picker.disabled) closeFilter(picker.key);
    else clampFilterActiveIndex(picker.key);
  }
});
watch(() => filterSearchTerms.nationalCategory1, () => resetFilterActiveIndex('nationalCategory1'));
const mapCustomersLoading = computed(() => recycleMode.value ? recycleBinLoading.value : crmLoading.value);
const mapCustomersError = computed(() => recycleMode.value ? recycleBinError.value : crmError.value);
const mapCategoryCountsReady = computed(() => !mapCustomersLoading.value && !mapCustomersError.value);
const tableRows = computed(() => {
  if (!normalizedProvinceKey.value) return [];
  return sortCustomerRows(tableCustomerRows.value.filter(c => matchesChannelTableFilters(c)));
});

const provinceScopedRows = computed(() => {
  if (!normalizedProvinceKey.value) return [];
  return tableCustomerRows.value.filter(c => matchesChannelTableFilters(c, { includeSelectedCity: false }));
});

const provinceCustomerCount = computed(() => provinceScopedRows.value.length);

const mapSearchRows = computed(() => tableRows.value);
const mapTableSummary = computed(() => customerTableSummary(mapSearchRows.value));
const mapPagedRows = computed(() => paginate(mapSearchRows.value, mapPage.value, pageSize));
watch(() => isCustomerMapPage.value && mapCustomerListOpen.value && !mapOpportunityMode.value ? mapPagedRows.value.map(row => String(row.id)) : [], ids => {
  mapVisitCounter.show(ids);
});
function mapCustomerCooperationAmount(row) {
  return formatMapMetric(mapCustomerAmount(row, mapCooperationMode.value), '商机金额');
}
function mapCustomerVisitCount(customerId) {
  const counts = mapVisitCounts.value.get(String(customerId));
  if (counts?.status !== 'ready') return '—';
  return `${counts.years[String(mapVisitYear)] || 0} / ${counts.total}`;
}
const mapTotalPages = computed(() => Math.max(1, Math.ceil(mapSearchRows.value.length / pageSize)));
const currentBulkTransferRows = computed(() => (
  recycleMode.value ? [] :
  isCustomerMapPage.value && selectedProvince.value ? mapSearchRows.value : listFilteredCustomers.value
));
const currentBulkTransferCount = computed(() => (
  recycleMode.value ? 0 :
  isCustomerMapPage.value && selectedProvince.value ? mapSearchRows.value.length : listTotalCount.value
));
const currentBulkTransferIds = computed(() => currentBulkTransferRows.value.map(row => row.id).filter(Boolean));

async function fetchCurrentBulkTransferIds() {
  if (recycleMode.value) return [];
  if (isCustomerMapPage.value && selectedProvince.value) {
    return currentBulkTransferIds.value;
  }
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

watch([selectedProvince, selectedCity, mapEmployeeId, filterName, listSearch, mapCategoryLevel1Id, mapCategoryLevel2Id], () => {
  mapPage.value = 1;
});

function selectProvince(name) {
  if (recycleMode.value || (selectedProvince.value && mapFlightPhase.value !== 'national')) return;
  mapWheelZoom.reset();
  provinceRankingScroll = provinceRankingRef.value?.scrollTop || 0;
  lastMapProvince.value = name;
  hoveredMapProvince.value = '';
  prepareMapFlight();
  const chart = nationalMapChart.value;
  chart?.dispatchAction?.({type:'hideTip'});
  chart?.dispatchAction?.({type:'downplay'});
  syncMapProvinceColor(name);
  selectedProvince.value = name;
  openMapCustomerList();
}

function syncMapProvinceColor(name = selectedProvince.value) {
  // Capture the heat color before switching the national layer to its base color.
  if (!name || selectedProvince.value) return;
  const chart = nationalMapChart.value;
  const series = chart?.getOption?.()?.series?.[0];
  const index = series?.data?.findIndex(row => row.name === name) ?? -1;
  const row = series?.data?.[index];
  const color = Number(row?.value) > 0 && Number.isFinite(Number(row.value))
    ? chart?.chart?.getVisual?.({seriesIndex:0,dataIndex:index}, 'color') : MAP_BASE_COLOR;
  mapProvinceColor.value = typeof color === 'string' ? color : MAP_BASE_COLOR;
}

function handleCityMapLayout(payload) {
  if (String(selectedMapProvince.value?.code) !== payload.code || mapFlightPhase.value === 'returning') return;
  const points = payload.bounds.map(point => nationalMapChart.value?.convertToPixel?.({seriesIndex:0},point));
  const valid = points.every(point => Array.isArray(point) && point.every(Number.isFinite));
  const source = valid ? {x:Math.min(points[0][0],points[1][0]),y:Math.min(points[0][1],points[1][1]),
    width:Math.abs(points[1][0]-points[0][0]),height:Math.abs(points[1][1]-points[0][1])} : null;
  const viewport = mapViewportRef.value?.getBoundingClientRect();
  if (!viewport || !payload.pixels || !source) { arriveMapFlight(null); return; }
  const frame = {x:payload.frame.x-viewport.x,y:payload.frame.y-viewport.y};
  Object.assign(mapCityFrame, frame);
  const target = {...payload.pixels,x:payload.pixels.x+frame.x,y:payload.pixels.y+frame.y};
  arriveMapFlight(mapFlightLayout(source,target,frame));
}

let nationalProjectionSize = '';
function handleNationalMapRendered() {
  syncMapProvinceColor();
  // Only a resized national chart needs to re-align the flight projection.
  const chart = nationalMapChart.value;
  const size = `${chart?.getWidth?.()}:${chart?.getHeight?.()}`;
  if (size === nationalProjectionSize) return;
  nationalProjectionSize = size;
  cityMapRef.value?.refreshLayout();
}

function openMapCustomerList(city = null) {
  mapProvinceListCollapsed.value = false;
  if (!mapCustomerListOpen.value) {
    filterName.value = '';
    listSearch.value = '';
  }
  selectedCity.value = city?.name && city.name !== selectedCity.value ? city.name : '全省';
  mapCustomerListOpen.value = true;
  closeAllFilters();
}

function closeMapCustomerList(restoreFocus = false) {
  mapCustomerListOpen.value = false;
  if (recycleMode.value) toggleRecycleMode();
  closeAllFilters();
  nextTick(() => {
    const list = provinceRankingRef.value;
    if (list) list.scrollTop = provinceRankingScroll;
    if (restoreFocus) {
      const target = mapRankingCollapsed.value ? mapRankingToggleRef.value : list?.querySelector('[data-return-province="true"]');
      target?.focus({ preventScroll: true });
    }
  });
}

function toggleMapPanel(panel) {
  if (mapPanelResizeDisabled.value) return;
  closeAllFilters();
  highlightMapProvince();
  const collapsed = panel === 'category' ? mapCategoryCollapsed : mapListFoldState();
  collapsed.value = !collapsed.value;
}

function handleMapPanelEscape(event) {
  if (event.key !== 'Escape' || event.defaultPrevented || !isCustomerMapPage.value
    || selectedCustomer.value || mapLocationCustomer.value || bulkTransferOpen.value || bulkTransferConfirmOpen.value) return;
  event.preventDefault();
  if (Object.values(dropdowns).some(Boolean)) closeAllFilters();
  // The sidebar is permanent. Escape dismisses a filter, never the panel.
}

function clampMapCenter(value, axis = 'x') {
  const viewportWidth = mapViewportSize.width || 1;
  const viewportHeight = mapViewportSize.height || 1;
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
  if (mapDrag.active || !['national', 'cities'].includes(mapFlightPhase.value)) return;
  updateMapViewportSize(event.currentTarget);
  const rect = event.currentTarget.getBoundingClientRect();
  const anchor = { x: event.clientX - rect.left, y: event.clientY - rect.top };
  if (selectedProvince.value) {
    const next = mapWheelZoom.next(event, mapCityCamera.scale, 0.5, 4, rect.height);
    Object.assign(mapCityCamera, zoomMapAt(mapCityCamera, anchor, next / mapCityCamera.scale), { scale: next });
  } else {
    const current = mapScale.value / minMapScale;
    const next = mapWheelZoom.next(event, current, 1, maxMapScale / minMapScale, rect.height);
    Object.assign(mapCenter, zoomMapAt(mapCenter, { x: anchor.x / rect.width * 100, y: anchor.y / rect.height * 100 }, next / current));
    mapScale.value = next * minMapScale;
  }
  nationalMapChart.value?.dispatchAction?.({ type: 'hideTip' });
}

function handleMapClick(params) {
  if (mapDrag.active || !isMapPrimaryClick(params)) return;
  if (params?.name) selectProvince(params.name);
}

function handleMapDoubleClick(event) {
  if (event.button !== 0 || event.defaultPrevented || mapDrag.active || mapFlightPhase.value !== 'cities'
    || !selectedProvince.value || selectedCustomer.value || bulkTransferOpen.value || bulkTransferConfirmOpen.value) return;
  if (event.target?.closest?.('button,input,select,textarea,a,[role="button"],[contenteditable="true"],[data-map-control],nav,.crm-city-map-tooltip')) return;
  if (cityMapRef.value?.isBlankAt(event.clientX, event.clientY)) backToMap();
}

function backToMap() {
  const restoreFocus = mapCustomerListRef.value?.contains(document.activeElement)
    || mapViewportRef.value?.contains(document.activeElement)
    || document.activeElement?.matches('.crm-map-back');
  endMapDrag();
  mapWheelZoom.reset();
  returnMapFlight(() => {
    if (mapCustomerListOpen.value) closeMapCustomerList(restoreFocus);
    Object.assign(mapCityCamera, { x: 0, y: 0, scale: 1 });
    selectedProvince.value = null;
    selectedCity.value = null;
  });
}

function openMapCustomer(row) {
  const source = recycleMode.value ? deletedCustomers.value : customerRecords.value;
  const found = source.find(c => c.id === row.id);
  if (found) {
    drawerCustomerFromMap.value = enrichedCustomer(found);
    openDetail(found);
  }
}

function openMapLocation(customer, event) {
  if (props.readOnly || customer.canEdit !== true || customer.addressScope === 'overseas') return;
  mapLocationTrigger = event.currentTarget;
  mapLocationCustomer.value = customer;
}

function closeMapLocation() {
  mapLocationCustomer.value = null;
  const trigger = mapLocationTrigger;
  mapLocationTrigger = null;
  if (trigger?.isConnected) nextTick(() => trigger.focus({ preventScroll: true }));
}

function mapLocationSaved(customer) {
  syncCustomerRecord(customer);
  resetCustomerListPageCache();
  emit('customer-saved', customer);
}

function setFilterRef(key, el) {
  if (el) filterRefs[key] = el;
}

function closeFilter(key) {
  dropdowns[key] = false;
  if (key !== 'customer') {
    filterSearchTerms[key] = '';
  }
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
  if (next && isNationalCategoryFilter(key)) {
    const picker = nationalCategoryPickers.value.find(picker => picker.key === key);
    filterActiveIndex[key] = Math.max(0, picker.options.findIndex(option => option.value === picker.value));
  }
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
                : key === 'bulkTransferOwner'
                    ? bulkTransferOwnerSearchInput.value
                    : key === 'bulkTransferDepartment'
                      ? bulkTransferDepartmentSearchInput.value
                  : (key === 'geoProvince' || key === 'mapGeoProvince')
                    ? provinceFilterSearchInput.value
                    : cityFilterSearchInput.value);
      input?.focus();
      input?.select?.();
      if (isNationalCategoryFilter(key)) {
        const picker = nationalCategoryPickers.value.find(picker => picker.key === key);
        filterActiveIndex[key] = Math.max(0, picker.options.findIndex(option => option.value === picker.value));
        keepKeyboardHighlightVisible({ target: input }, filterActiveIndex[key]);
      }
    });
  }
}

function applyCustomerNameSearchNow(value = filterSearchTerms.customer || '') {
  window.clearTimeout(customerNameApplyTimer);
  filterName.value = String(value || '').trim();
}

function scheduleCustomerNameSearchApply() {
  window.clearTimeout(customerNameApplyTimer);
  customerNameApplyTimer = window.setTimeout(() => {
    filterName.value = String(filterSearchTerms.customer || '').trim();
  }, 260);
}

function onCustomerNameSearchInput() {
  dropdowns.customer = false;
  scheduleCustomerNameSearchApply();
}

function onCustomerNameSearchKeydown(event) {
  if (event.key === 'Escape') {
    dropdowns.customer = false;
    return;
  }
  if (event.key !== 'Enter') return;
  event.preventDefault();
  applyCustomerNameSearchNow();
}

function filterSearchPlaceholder(key) {
  if (key === 'participant') return '搜索参与人员';
  if (key === 'registrySource') return '搜索客户类型';
  if (key.includes('Customer') || key === 'customer') return '搜索客户';
  if (key.includes('Owner') || key === 'owner') return '搜索业务员';
  if (key.includes('Dept') || key === 'dept' || key === 'formDepartment' || key === 'bulkTransferDepartment') return '搜索部门';
  if (key.includes('Province')) return '搜索省份';
  if (key.includes('City')) return '搜索城市';
  if (key.includes('Category')) return '搜索分类';
  if (key.includes('Type') || key === 'type') return '搜索类别';
  return '搜索';
}

function setFilterValue(key, value) {
  if (key === 'inlineCategoryLevel1') {
    if (inlineCategoryDraft.level1Id !== value) {
      inlineCategoryDraft.level1Id = value;
      inlineCategoryDraft.level2Id = '';
    }
    inlineCategoryError.value = '';
  }
  if (key === 'inlineCategoryLevel2') {
    inlineCategoryDraft.level2Id = value;
    inlineCategoryError.value = '';
  }
  if (key === 'registrySource') filterRegistrySource.value = value;
  if (key === 'ownershipStatus') filterOwnershipStatus.value = value;
  if (key === 'participant') filterParticipant.value = value;
  if (key === 'dept' || key === 'mapTableDept') filterDept.value = value;
  if (key === 'owner' || key === 'mapTableOwner') filterOwner.value = value;
  if (key === 'bulkTransferOwner') {
    const employee = findAssignableEmployeeByUserId(value);
    selectBulkTransferOwner(employee);
  }
  if (key === 'bulkTransferDepartment') bulkTransferTarget.department = value;
  if (key === 'formOwner') {
    const employee = findEmployeeByName(value);
    if (employee) setOwner(employee);
    else form.owner = value;
  }
  if (key === 'formDepartment') form.department = value;
  if (key === 'formProvince') {
    form.province = normalizeRegionProvinceName(value);
    if (form.city && !formCityOptions.value.some(option => option.value === form.city)) {
      form.city = '';
    }
  }
  if (key === 'formCity') form.city = value;
  if (key === 'customer' || key === 'mapCustomer') {
    filterName.value = value;
    if (key === 'customer') {
      filterSearchTerms.customer = value;
      window.clearTimeout(customerNameApplyTimer);
    }
  }
  if (key === 'geoProvince' || key === 'mapGeoProvince') {
    listProvince.value = value;
    const cityOptions = key === 'mapGeoProvince' ? listCityOptions.value : activeCityOptions.value;
    if (isDirectMunicipalityProvince(value)) {
      listCity.value = '';
      dropdowns.geoCity = false;
      dropdowns.mapGeoCity = false;
    } else if (listCity.value && !cityOptions.some(option => option.value === listCity.value)) {
      listCity.value = '';
    }
  }
  if (key === 'geoCity' || key === 'mapGeoCity') listCity.value = value;
  if (key === 'categoryLevel1' || key === 'mapCategoryLevel1') {
    activeCustomerCategoryId.value = value;
    if (!value || !customerCategoryFilterLevel2Options.value.some(option => option.value === activeCustomerCategoryLevel2Id.value)) {
      activeCustomerCategoryLevel2Id.value = '';
      dropdowns.categoryLevel2 = false;
      dropdowns.mapCategoryLevel2 = false;
    }
  }
  if (key === 'categoryLevel2' || key === 'mapCategoryLevel2') activeCustomerCategoryLevel2Id.value = value;
  if (key === 'vYear') vFilterYear.value = value;
}

function selectFilter(key, option) {
  if (inlineCategoryDirty.value && !key.startsWith('inlineCategory')) {
    remindInlineCategorySave();
    return;
  }
  if (isNationalCategoryFilter(key)) {
    setMapCategorySelection(option.value);
    dismissNationalCategory(key, true);
    return;
  }
  setFilterValue(key, option.value);
  if (key === 'inlineCategoryLevel1') {
    closeFilter(key);
    if (inlineCategoryLevel2Options.value.length) toggleFilter('inlineCategoryLevel2');
    return;
  }
  const linkedOwnerKey = {
    dept: 'owner',
    mapTableDept: 'mapTableOwner',
  }[key];
  if (linkedOwnerKey && option.value) {
    closeFilter(key);
    toggleFilter(linkedOwnerKey);
    return;
  }
  if ((key === 'geoProvince' || key === 'mapGeoProvince') && option.value) {
    dropdowns[key] = false;
    filterSearchTerms[key] = '';
    const cityKey = key === 'mapGeoProvince' ? 'mapGeoCity' : 'geoCity';
    const cityOptions = key === 'mapGeoProvince' ? listCityOptions.value : activeCityOptions.value;
    if (!cityOptions.length) {
      dropdowns[cityKey] = false;
      return;
    }
    dropdowns[cityKey] = true;
    filterSearchTerms[cityKey] = '';
    filterActiveIndex[cityKey] = 0;
    nextTick(() => {
      cityFilterSearchInput.value?.focus();
      cityFilterSearchInput.value?.select?.();
    });
    return;
  }
  if ((key === 'categoryLevel1' || key === 'mapCategoryLevel1') && option.value) {
    closeFilter(key);
    const level2Key = key === 'mapCategoryLevel1' ? 'mapCategoryLevel2' : 'categoryLevel2';
    if (customerCategoryFilterLevel2Options.value.length) {
      toggleFilter(level2Key);
      return;
    }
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
  if (key !== 'customer') {
    filterSearchTerms[key] = '';
  }
  filterActiveIndex[key] = 0;
}

function clearFilter(key, emptyValue = '') {
  if (inlineCategoryDirty.value && !key.startsWith('inlineCategory')) {
    remindInlineCategorySave();
    return;
  }
  setFilterValue(key, emptyValue);
  dropdowns[key] = false;
  filterSearchTerms[key] = '';
  filterActiveIndex[key] = 0;
  if (key === 'customer') {
    window.clearTimeout(customerNameApplyTimer);
  }
}

function hasFilterValue(value) {
  return Boolean(value && value !== 'all');
}

function filteredFilterOptions(key, options) {
  const q = (filterSearchTerms[key] || '').trim().toLowerCase();
  if (!q) return options;
  if (/owner|participant/i.test(key)) return filterEmployeeOptions(options, q, key === 'participant' ? crmEmployees.value : crmAssignableEmployees.value);
  if (/province/i.test(key)) return options.filter(option => matchesRegion(q, option.value));
  if (/city/i.test(key)) return options.filter(option => matchesRegion(q, option.value, 'city'));
  return options.filter(option => option.label.toLowerCase().includes(q));
}

function filterOptionsFor(key) {
  if (isNationalCategoryFilter(key)) {
    return filteredFilterOptions(key, nationalCategoryPickers.value.find(picker => picker.key === key)?.options || []);
  }
  const optionMap = {
    mapCustomer: customerNameOptions.value,
    mapCategoryLevel1: customerCategoryLevel1Options.value,
    mapCategoryLevel2: customerCategoryFilterLevel2Options.value,
    mapTableDept: deptOptions.value,
    mapTableOwner: ownerOptions.value,
    mapGeoProvince: listProvinceOptions.value,
    mapGeoCity: listCityOptions.value,
    geoProvince: activeProvinceOptions.value,
    geoCity: activeCityOptions.value,
    dept: activeDeptOptions.value,
    owner: activeOwnerOptions.value,
    participant: participantFilterOptions.value,
    registrySource: registrySourceOptions,
    ownershipStatus: ownershipStatusOptions,
    inlineCategoryLevel1: customerCategoryLevel1Options.value,
    inlineCategoryLevel2: inlineCategoryLevel2Options.value,
    categoryLevel1: customerCategoryLevel1Options.value,
    categoryLevel2: customerCategoryFilterLevel2Options.value,
    formOwner: formOwnerOptions.value,
    formDepartment: formDepartmentOptions.value,
    bulkTransferOwner: bulkTransferOwnerOptions.value,
    bulkTransferDepartment: bulkTransferDepartmentOptions.value,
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
  if (['participant', 'registrySource', 'ownershipStatus', 'inlineCategoryLevel1', 'inlineCategoryLevel2'].includes(key) && event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    closeFilter(key);
    nextTick(() => filterRefs[key]?.querySelector('button')?.focus());
    return;
  }
  if (key === 'ownershipStatus' && ['Home', 'End'].includes(event.key)) {
    event.preventDefault();
    filterActiveIndex[key] = event.key === 'Home' ? 0 : Math.max(0, filterOptionsFor(key).length - 1);
    keepKeyboardHighlightVisible(event, filterActiveIndex[key]);
    return;
  }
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
  if (customerMoreOpen.value && !customerMoreRef.value?.contains(event.target)) closeCustomerMoreMenu();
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
  window.addEventListener('keydown', handleMapPanelEscape);
  window.addEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  loadChinaMap();
  nextTick(() => updateMapViewportSize());
});

onBeforeUnmount(() => {
  mapVisitCounter.dispose();
  document.removeEventListener('mousedown', onDocumentMouseDown);
  window.removeEventListener('keydown', handleMapPanelEscape);
  window.removeEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  window.clearTimeout(customerNameApplyTimer);
  window.clearTimeout(customerNameDuplicateTimer);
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

const deptOptions = computed(() => fixedDepartmentOptions.value);
const serverDeptOptions = computed(() => fixedDepartmentOptions.value);
const fixedOwnerOptions = computed(() => crmVisibleFilterEmployees.value
  .filter(employee => !filterDept.value
    || filterDept.value === unassignedDepartmentLabel
    || filterDepartmentsByCrmEnabledScope(employee.departments || []).some(department => department.name === filterDept.value))
  .map(employee => ({ value: employee.name, label: employee.name })));
const unassignedOwnerOptions = computed(() => sortOwnerNamesByDepartmentOrder(
  [...new Set([
    ...(customerFilterOptions.value.owners || []).map(option => option.value || option.label),
    ...tableCustomerRows.value
      .filter(customer => customerMatchesDepartmentFilter(customer, unassignedDepartmentLabel))
      .map(customer => customer.owner),
  ].filter(Boolean))],
  tableCustomerRows.value,
).map(value => ({ value, label: value })));
const ownerOptions = computed(() => (filterDept.value === unassignedDepartmentLabel ? unassignedOwnerOptions.value : fixedOwnerOptions.value));
const serverOwnerOptions = computed(() => ownerOptions.value);
const customerNameOptions = computed(() => {
  const seen = new Set();
  return tableCustomerRows.value
    .filter(customer => customer?.name && !seen.has(customer.name) && seen.add(customer.name))
    .map(customer => ({ value: customer.name, label: customerDisplayName(customer) }));
});
const listProvinceOptions = computed(() => regionOptions());
const serverProvinceOptions = computed(() => regionOptions());
const listCityOptions = computed(() => listProvince.value ? regionOptions('city', listProvince.value) : []);
const serverCityOptions = computed(() => listCityOptions.value);
const activeDeptOptions = computed(() => isServerCustomerListPage.value ? serverDeptOptions.value : deptOptions.value);
const activeOwnerOptions = computed(() => isServerCustomerListPage.value ? serverOwnerOptions.value : ownerOptions.value);
const participantFilterOptions = computed(() => crmVisibleFilterEmployees.value
  .map(employee => ({ value: employee.userId, label: employee.name })));
watch(() => filterSearchTerms.participant, () => resetFilterActiveIndex('participant'));
watch(() => filterSearchTerms.registrySource, () => resetFilterActiveIndex('registrySource'));
watch(() => filterSearchTerms.ownershipStatus, () => resetFilterActiveIndex('ownershipStatus'));
watch(() => filterSearchTerms.inlineCategoryLevel1, () => resetFilterActiveIndex('inlineCategoryLevel1'));
watch(() => filterSearchTerms.inlineCategoryLevel2, () => resetFilterActiveIndex('inlineCategoryLevel2'));
watch(participantFilterOptions, () => clampFilterActiveIndex('participant'));
const activeProvinceOptions = computed(() => isServerCustomerListPage.value ? serverProvinceOptions.value : listProvinceOptions.value);
const activeCityOptions = computed(() => isServerCustomerListPage.value ? serverCityOptions.value : listCityOptions.value);
const yearOptions = computed(() => (visitYears.value.length ? visitYears.value : [String(new Date().getFullYear())]).map(y => ({ value: y, label: `${y}年` })));
const monthOptions = computed(() => [{ value: 'all', label: '全部' }, ...Array.from({ length: 12 }, (_, i) => ({ value: String(i + 1), label: `${i + 1}月` }))]);
const dayOptions = computed(() => [{ value: 'all', label: '全部' }, ...Array.from({ length: daysInVisitMonth.value }, (_, i) => ({ value: String(i + 1), label: `${i + 1}日` }))]);
const groupOptions = computed(() => [{ value: 'all', label: '全部' }, ...salesGroups.value.map(d => ({ value: d, label: d }))]);
const visitorOptions = computed(() => [{ value: '', label: '全部' }, ...[...new Set(salespeople.map(s => s.name))].map(n => ({ value: n, label: n }))]);

watch(() => filterSearchTerms.mapCustomer, () => resetFilterActiveIndex('mapCustomer'));
watch(() => filterSearchTerms.mapCategoryLevel1, () => resetFilterActiveIndex('mapCategoryLevel1'));
watch(() => filterSearchTerms.mapCategoryLevel2, () => resetFilterActiveIndex('mapCategoryLevel2'));
watch(() => filterSearchTerms.mapTableDept, () => resetFilterActiveIndex('mapTableDept'));
watch(() => filterSearchTerms.mapTableOwner, () => resetFilterActiveIndex('mapTableOwner'));
watch(() => filterSearchTerms.mapGeoProvince, () => resetFilterActiveIndex('mapGeoProvince'));
watch(() => filterSearchTerms.mapGeoCity, () => resetFilterActiveIndex('mapGeoCity'));
watch(() => filterSearchTerms.geoProvince, () => resetFilterActiveIndex('geoProvince'));
watch(() => filterSearchTerms.geoCity, () => resetFilterActiveIndex('geoCity'));
watch(() => filterSearchTerms.dept, () => resetFilterActiveIndex('dept'));
watch(() => filterSearchTerms.owner, () => resetFilterActiveIndex('owner'));
watch(() => filterSearchTerms.categoryLevel1, () => resetFilterActiveIndex('categoryLevel1'));
watch(() => filterSearchTerms.categoryLevel2, () => resetFilterActiveIndex('categoryLevel2'));
watch(() => filterSearchTerms.formOwner, () => resetFilterActiveIndex('formOwner'));
watch(() => filterSearchTerms.formDepartment, () => resetFilterActiveIndex('formDepartment'));
watch(() => filterSearchTerms.bulkTransferOwner, () => resetFilterActiveIndex('bulkTransferOwner'));
watch(() => filterSearchTerms.bulkTransferDepartment, () => resetFilterActiveIndex('bulkTransferDepartment'));
watch(() => filterSearchTerms.formProvince, () => resetFilterActiveIndex('formProvince'));
watch(() => filterSearchTerms.formCity, () => resetFilterActiveIndex('formCity'));
watch(customerNameOptions, () => clampFilterActiveIndex('mapCustomer'));
watch(ownerOptions, () => clampFilterActiveIndex('mapTableOwner'));
watch(activeOwnerOptions, () => {
  clampFilterActiveIndex('owner');
});
watch(deptOptions, () => {
  clampFilterActiveIndex('mapTableDept');
});
watch(activeDeptOptions, () => {
  clampFilterActiveIndex('dept');
  if (filterDept.value && !activeDeptOptions.value.some(option => option.value === filterDept.value)) {
    filterDept.value = '';
  }
});
watch(formOwnerOptions, () => clampFilterActiveIndex('formOwner'));
watch(formDepartmentOptions, () => clampFilterActiveIndex('formDepartment'));
watch(bulkTransferOwnerOptions, () => clampFilterActiveIndex('bulkTransferOwner'));
watch(bulkTransferDepartmentOptions, () => clampFilterActiveIndex('bulkTransferDepartment'));
watch(formProvinceOptions, () => clampFilterActiveIndex('formProvince'));
watch(formCityOptions, () => clampFilterActiveIndex('formCity'));
watch(customerCategoryLevel1Options, () => {
  clampFilterActiveIndex('mapCategoryLevel1');
  clampFilterActiveIndex('categoryLevel1');
  if (activeCustomerCategoryId.value && !customerCategoryLevel1Options.value.some(option => option.value === activeCustomerCategoryId.value)) {
    activeCustomerCategoryId.value = '';
    activeCustomerCategoryLevel2Id.value = '';
  }
});
watch(customerCategoryFilterLevel2Options, () => {
  clampFilterActiveIndex('mapCategoryLevel2');
  clampFilterActiveIndex('categoryLevel2');
  if (activeCustomerCategoryLevel2Id.value && !customerCategoryFilterLevel2Options.value.some(option => option.value === activeCustomerCategoryLevel2Id.value)) {
    activeCustomerCategoryLevel2Id.value = '';
  }
});
watch(listProvinceOptions, () => clampFilterActiveIndex('mapGeoProvince'));
watch(activeProvinceOptions, () => clampFilterActiveIndex('geoProvince'));
watch(listCityOptions, () => clampFilterActiveIndex('mapGeoCity'));
watch(activeCityOptions, () => clampFilterActiveIndex('geoCity'));

watch(filterDept, () => {
  if (filterOwner.value && !activeOwnerOptions.value.some(option => option.value === filterOwner.value)) {
    filterOwner.value = '';
  }
});

</script>

<template>
  <div v-if="!drawerOnly" class="flex h-full min-h-0 flex-col">
    <template v-if="subPage === 'crm-customer-map'">
      <div class="flex h-full min-h-0 select-none flex-col overflow-hidden rounded-lg border border-gray-200 shadow-sm" :style="{ backgroundColor: MAP_BASE_COLOR }">
        <div ref="mapWorkspaceRef" class="crm-map-workspace relative min-h-0 flex-1 overflow-hidden"
          :class="{ 'has-customer-panel': mapCustomerListOpen, 'is-returning': mapFlightPhase === 'returning', 'is-category-collapsed': mapCategoryCollapsed, 'is-ranking-collapsed': mapListCollapsed, 'is-panel-resizing': mapPanelResizing, 'is-narrow-map': mapViewportWidth < 366, 'is-narrow-list': mapPanelWidth < 511 }"
          :style="{ ...MAP_FLIGHT_CSS_VARS, '--crm-map-panel-width': `${mapPanelWidth}px`, '--crm-map-category-width': `${mapCategoryWidth}px`, backgroundColor: MAP_BASE_COLOR }">
          <div
            ref="mapViewportRef"
            data-crm-layer-boundary
            class="crm-map-viewport absolute inset-0 z-0 flex min-w-0 flex-col overflow-hidden"
            :class="mapDrag.active ? 'cursor-grabbing' : 'cursor-default'"
            @wheel="handleMapWheel"
            @mousedown="startMapDrag"
            @dblclick="handleMapDoubleClick"
            @contextmenu="handleMapContextMenu"
          >

            <div class="crm-national-flight-layer absolute inset-0" :style="mapNationalFlightStyle" :class="{'pointer-events-none':selectedProvince}" :inert="selectedProvince ? true : undefined">
            <div v-if="!mapLoaded" class="flex h-full items-center justify-center text-gray-500">
              {{ mapError ? '地图数据加载失败' : '地图数据加载中...' }}
            </div>
            <v-chart
              v-else
              ref="nationalMapChart"
              :option="mapOption"
              :init-options="MAP_CHART_INIT_OPTIONS"
              style="height:100%;width:100%"
              autoresize
              @click="handleMapClick"
              @rendered="handleNationalMapRendered"
              @mouseover="handleProvinceHover" @mouseout="handleProvinceHover()"
            />
            </div>
            <CrmCustomerCityMap
              ref="cityMapRef" :list-open="mapCustomerListOpen" :selected-city="selectedCity || ''"
              v-if="selectedMapProvince" :province="selectedMapProvince" :customers="cityMapCustomerRows"
              :metric="mapMetric" :allow-location-edits="!readOnly && !recycleMode"
              :phase="mapFlightPhase" :reveal="mapCityReveal" :focus-style="mapProvinceFlightStyle" :province-color="mapProvinceColor" :dragging="mapDrag.active" @layout="handleCityMapLayout"
              :loading="mapOpportunityMode ? mapOpportunitiesLoading : crmLoading" @back="backToMap"
              @city="openMapCustomerList" @all="openMapCustomerList()" @customer="openMapCustomer" @opportunity="mapOpportunityDetail = $event"
            />
            <div v-else-if="selectedProvince" class="absolute inset-0 z-10 flex flex-col items-center justify-center gap-3 text-sm text-gray-500" role="status">
              {{ regionDirectory.error || '正在加载区域目录…' }}
              <button v-if="regionDirectory.error" type="button" class="text-blue-600 underline" @click="loadCrmRegions().catch(() => {})">重新加载区域</button>
            </div>

            <div v-if="mapError" role="status" class="absolute bottom-4 left-4 rounded-md border border-slate-200 bg-white p-3 text-xs text-slate-500">地图加载失败，可使用右侧省份列表查看客户。</div>
          </div>
          <!-- Keep fixed map controls outside the chart's promoted tooltip layer. -->
          <fieldset data-map-control data-crm-layer-boundary aria-label="客户地图统计指标"
            class="crm-map-metrics absolute top-3 z-30 m-0 flex gap-1 rounded-lg border border-slate-200 bg-white p-1 shadow-sm"
            :disabled="mapPanelToggleDisabled" :inert="selectedCustomer || bulkTransferOpen || bulkTransferConfirmOpen ? true : undefined"
            @wheel.stop @mousedown.stop>
            <label v-for="metric in MAP_METRIC_OPTIONS" :key="metric"
              class="relative flex h-8 cursor-pointer items-center rounded-md px-2.5 text-xs font-medium focus-within:outline focus-within:outline-2 focus-within:outline-blue-600"
              :class="mapMetric === metric ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-50'">
              <input v-model="mapMetric" type="radio" class="sr-only" :name="mapMetricGroupName" :value="metric" />
              {{ metric }}
            </label>
          </fieldset>
            <button v-if="selectedProvince" type="button" data-map-control data-crm-layer-boundary aria-label="返回全国地图" title="返回全国地图"
              :disabled="mapFlightPhase === 'returning'"
              :inert="selectedCustomer || bulkTransferOpen || bulkTransferConfirmOpen ? true : undefined"
              class="crm-map-back absolute left-3 top-3 z-30 flex h-8 items-center justify-center gap-1 whitespace-nowrap rounded-md border border-slate-200 bg-white px-2 text-xs text-slate-600 shadow-sm hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-600 disabled:opacity-50"
              @wheel.stop @mousedown.stop @click.stop="backToMap">
              <ChevronLeft class="h-5 w-5" aria-hidden="true" />
              <span>返回全国地图</span>
            </button>
          <aside data-crm-layer-boundary :aria-label="mapOpportunityMode ? '商机阶段筛选' : '客户地图分类'"
            class="crm-map-category-panel absolute bottom-0 top-0 z-30 flex min-h-0 flex-col border-l border-slate-200 bg-white"
            :inert="selectedCustomer || bulkTransferOpen || bulkTransferConfirmOpen ? true : undefined">
            <CrmCustomerMapResizeHandle v-if="!mapPanelsCompact && !mapCategoryCollapsed" label="调整分类栏宽度" controls="crm-map-category-content"
              :width="mapCategoryWidth" :bounds="mapCategoryWidthBounds" :disabled="mapPanelsUnavailable" :active="mapPanelResizing === 'category'"
              @start="startMapPanelResize($event, 'category')" @move="moveMapPanelResize" @end="endMapPanelResize"
              @keydown="onMapPanelResizeKeydown($event, 'category')" @reset="resetMapPanelWidth('category')" />
            <button type="button" class="crm-map-panel-toggle" :class="{ 'is-collapsed': mapCategoryCollapsed }"
              :aria-label="mapCategoryCollapsed ? '展开分类' : '收起分类'" :aria-expanded="!mapCategoryCollapsed" aria-controls="crm-map-category-content"
              :title="mapCategoryCollapsed ? '展开分类' : '收起分类'" :disabled="mapPanelResizeDisabled"
              @wheel.stop @mousedown.stop @click.stop="toggleMapPanel('category')">
              <ChevronLeft v-if="mapCategoryCollapsed" class="h-4 w-4 shrink-0" aria-hidden="true" />
              <ChevronRight v-else class="h-4 w-4 shrink-0" aria-hidden="true" />
              <span v-if="mapCategoryCollapsed" class="crm-map-panel-rail-label" aria-hidden="true"><span v-for="character in mapOpportunityMode ? '商机阶段' : '分类'" :key="character">{{ character }}</span></span>
            </button>
            <div id="crm-map-category-content" v-show="!mapCategoryCollapsed" class="flex h-full min-h-0 flex-col">
            <CrmCustomerMapEmployees v-model="mapEmployeeId" :people="mapEmployeePeople" :area="mapEmployeeArea"
              :loading="crmDirectoryLoading" :error="mapEmployeeError" @open-search="closeAllFilters" @retry="loadCrmDirectory" />
            <section v-if="mapOpportunityMode" class="flex min-h-0 flex-1 flex-col">
              <h2 class="crm-channel-heading">商机阶段</h2>
              <nav class="overflow-auto" aria-label="商机阶段" :aria-busy="mapOpportunitiesLoading">
                <label v-for="stage in mapOpportunityStageTotals" :key="stage.name" class="crm-channel-stage-option"
                  :class="{ 'is-selected': stage.name === mapOpportunityStage }">
                  <input type="checkbox" :aria-label="stage.name" :checked="stage.name === mapOpportunityStage"
                    @change="$event.currentTarget.checked = true; mapOpportunityStage = stage.name" />
                  <span>{{ stage.name }}</span>
                  <span class="text-[11px] tabular-nums text-slate-500">{{ mapOpportunitiesLoading || mapOpportunitiesError ? '—' : stage.count + ' 条' }}</span>
                  <span class="crm-channel-money" :title="formatMapMetric(stage.cents / 100, mapMetric)">{{ mapOpportunitiesLoading || mapOpportunitiesError ? '—' : formatMapMetric(stage.cents / 100, mapMetric, true) }}</span>
                </label>
              </nav>
            </section>
            <template v-else>
            <div class="crm-map-controls relative z-40 flex shrink-0 flex-col gap-2 border-b border-slate-200 bg-white p-3" @wheel.stop @mousedown.stop>
              <div class="relative z-40 min-w-0" @mousedown.stop @wheel.stop>
                <div v-for="picker in nationalCategoryPickers" :key="picker.key" :ref="el => setFilterRef(picker.key, el)"
                  class="relative min-w-0" @focusout="onNationalCategoryFocusOut($event, picker.key)">
                  <button type="button" role="combobox" :aria-label="`客户地图${picker.label}`" aria-required="true"
                    :aria-expanded="Boolean(dropdowns[picker.key])" :aria-controls="`${picker.key}-options`" aria-haspopup="listbox"
                    class="crm-filter-trigger crm-map-category-trigger min-h-8 w-full px-2 text-xs"
                    :class="{ 'is-active': picker.value, 'is-open': dropdowns[picker.key] }" :disabled="picker.disabled"
                    :title="filterDisplay(picker.value, picker.options, picker.placeholder)"
                    @click="toggleFilter(picker.key, picker.disabled)"
                    @keydown.down.prevent="toggleFilter(picker.key, picker.disabled)"
                    @keydown.up.prevent="toggleFilter(picker.key, picker.disabled)">
                    <span class="crm-filter-value">{{ picker.selectedOption?.displayLabel || picker.placeholder }}</span>
                    <span v-if="picker.selectedOption" class="crm-visit-share-percent" :title="mapVisitShares.description(picker.value)">{{ mapVisitShares.label(picker.value) }}</span>
                    <span v-if="picker.selectedOption" class="crm-map-category-count">{{ picker.selectedOption.trailingText }}</span>
                  </button>
                  <CrmInlineFilterMenu v-if="dropdowns[picker.key]" :menu-id="`${picker.key}-options`"
                    :label="`客户地图${picker.label}选项`" :search-label="`搜索客户地图${picker.label}`"
                    :placeholder="`搜索${picker.label}`" v-model:query="filterSearchTerms[picker.key]"
                    :options="filterOptionsFor(picker.key)" :active-index="filterActiveIndex[picker.key] || 0"
                    :selected-value="picker.value" empty-text="无匹配分类" highlight-on-hover
                    @keydown="onNationalCategoryKeydown($event, picker.key)"
                    @highlight="filterActiveIndex[picker.key] = $event" @select="selectFilter(picker.key, $event)">
                    <template #option-trailing="{ option }">
                      <span class="crm-visit-share-percent" :title="mapVisitShares.description(option.value)">{{ mapVisitShares.label(option.value) }}</span>
                      <span class="crm-filter-option-trailing crm-map-category-count">{{ option.trailingText }}</span>
                    </template>
                    <template #footer>
                      <div v-if="mapVisitSharesError" class="crm-visit-share-summary" role="alert">
                        {{ mapVisitSharesError }} <button type="button" class="text-blue-700 underline" @click="mapVisitShares.load">重新读取</button>
                      </div>
                      <p v-else class="crm-visit-share-summary" role="status">
                        {{ mapVisitSharesLoading ? '拜访占比读取中…' : mapVisitSharesResult ? `${mapVisitSharesResult.area} · 历史累计 ${mapVisitSharesResult.total} 人次` : '—' }}
                      </p>
                    </template>
                  </CrmInlineFilterMenu>
                </div>
              </div>
              <div v-if="categoryManagerError" role="alert" class="rounded-md border border-red-100 bg-red-50 p-2 text-xs text-red-700" @mousedown.stop @wheel.stop>
                {{ categoryManagerError }}
                <button type="button" class="text-blue-700 underline" :disabled="categoryManagerLoading" @click="loadCategoryManagerRows({ force: true })">重新加载分类</button>
              </div>
            </div>
            <fieldset class="crm-map-subcategories m-0 min-h-0 min-w-0 flex-1 overflow-y-auto border-0 p-0" :disabled="categoryManagerLoading" :aria-busy="categoryManagerLoading" @wheel.stop @mousedown.stop @click="closeAllFilters">
              <legend class="sr-only">客户地图二级分类</legend>
              <label v-for="row in nationalMapSubcategoryOptions" :key="row.id"
                class="relative flex min-h-10 w-full cursor-pointer items-center gap-2 border-b border-l-2 border-b-slate-100 px-3 py-2 text-sm focus-within:outline focus-within:outline-2 focus-within:-outline-offset-2 focus-within:outline-blue-600"
                :class="mapCategoryLevel2Id === row.id ? 'border-l-blue-600 bg-blue-50 font-semibold text-blue-700' : 'border-l-transparent text-slate-600 hover:bg-slate-50'"
                :title="nationalMapCategoryLabel(row)">
                <input type="radio" class="sr-only" :name="mapSubcategoryGroupName" :value="row.id" :checked="mapCategoryLevel2Id === row.id" required
                  :aria-label="`${row.name}，${mapCategoryCountsReady ? row.count.toLocaleString('zh-CN') + ' 家' : '数量待加载'}`"
                  @change="selectMapSubcategory(row.id)" />
                <span class="min-w-0 flex-1 truncate">{{ row.name }}</span>
                <span class="crm-visit-share-percent" :title="mapVisitShares.description(mapCategoryLevel1Id, row.id)">{{ mapVisitShares.label(mapCategoryLevel1Id, row.id) }}</span>
                <span class="shrink-0 text-xs tabular-nums" :class="mapCategoryLevel2Id === row.id ? 'text-blue-600' : 'text-slate-400'" aria-hidden="true">{{ mapCategoryCountsReady ? row.count.toLocaleString('zh-CN') : '—' }}</span>
              </label>
              <div v-for="row in mapHiddenVisitShares" :key="row.name"
                class="flex items-center justify-between border-b border-slate-100 py-1.5 pl-8 pr-8 text-xs text-slate-500"
                :title="`${row.count} 人次，占当前分类 ${row.percent}%`">
                <span>{{ row.name }}</span>
                <span class="crm-visit-share-percent">{{ row.percent }}%</span>
              </div>
              <p v-if="!nationalMapSubcategoryOptions.length && !categoryManagerError" role="status" class="px-3 py-6 text-center text-xs text-slate-500">
                {{ categoryManagerLoading ? '分类加载中…' : mapCategoryLevel1Id ? '该一级分类暂无二级分类' : '暂无可选分类' }}
              </p>
            </fieldset>
            <footer v-if="mapSelectedCategory" class="flex shrink-0 items-center gap-2 border-t border-slate-200 px-2 py-1.5 text-xs text-slate-600">
              <div v-if="mapSelectedCategory.id === 'cat-school' && mapVisitSharesResult" class="flex min-w-0 flex-1 items-center gap-1"
                title="历史线下拜访过的学校数 / 当前范围学校总数，同一学校只计一所">
                <span>线下覆盖</span>
                <span class="tabular-nums">{{ mapVisitShares.record(mapCategoryLevel1Id)?.visitedCustomers ?? '—' }} / {{ mapVisitShares.record(mapCategoryLevel1Id)?.customerCount ?? '—' }}</span>
              </div>
              <button type="button" class="ml-auto inline-flex h-7 items-center gap-1 rounded border border-slate-200 bg-white px-2 font-medium hover:bg-slate-50"
                :aria-label="`${mapSelectedCategory.name}分类设置`" :title="`${mapSelectedCategory.name}分类设置`" @click="mapCategorySettingsOpen = true">
                <Settings :size="15" aria-hidden="true" /> 设置
              </button>
            </footer>
            </template>
            </div>
          </aside>

          <aside ref="mapCustomerListRef" data-crm-layer-boundary :aria-label="mapOpportunityMode ? '商机列表' : selectedProvince ? `${normalizedProvinceKey} · ${selectedCity === '全省' ? '全部客户' : selectedCity}` : '客户地图筛选与列表'"
            :style="{ '--crm-map-value-width': mapMetric === '客户数量' ? '72px' : '104px' }"
            class="crm-map-customer-panel absolute bottom-0 right-0 top-0 z-30 flex min-h-0 flex-col border-l border-slate-200 bg-white"
            :inert="selectedCustomer || bulkTransferOpen || bulkTransferConfirmOpen ? true : undefined">
            <CrmCustomerMapResizeHandle v-if="!mapPanelsCompact && !mapListCollapsed" label="调整右侧列表宽度" controls="crm-map-list-content"
              :width="mapPanelWidth" :bounds="mapPanelWidthBounds" :disabled="mapPanelsUnavailable" :active="mapPanelResizing === 'list'"
              @start="startMapPanelResize($event, 'list')" @move="moveMapPanelResize" @end="endMapPanelResize"
              @keydown="onMapPanelResizeKeydown($event, 'list')" @reset="resetMapPanelWidth('list')" />
            <button ref="mapRankingToggleRef" type="button" class="crm-map-panel-toggle" :class="{ 'is-collapsed': mapListCollapsed }"
              :aria-label="`${mapListCollapsed ? '展开' : '收起'}${mapListPanelName}`" :aria-expanded="!mapListCollapsed" aria-controls="crm-map-list-content"
              :title="`${mapListCollapsed ? '展开' : '收起'}${mapListPanelName}`" :disabled="mapPanelResizeDisabled"
              @wheel.stop @mousedown.stop @click.stop="toggleMapPanel('ranking')">
              <ChevronLeft v-if="mapListCollapsed" class="h-4 w-4 shrink-0" aria-hidden="true" />
              <ChevronRight v-else class="h-4 w-4 shrink-0" aria-hidden="true" />
              <span v-if="mapListCollapsed" class="crm-map-panel-rail-label" aria-hidden="true"><span v-for="character in mapListPanelName" :key="character">{{ character }}</span></span>
            </button>
            <div id="crm-map-list-content" v-show="!mapListCollapsed" class="flex h-full min-h-0 flex-col">
            <div v-if="mapCustomersError || regionDirectory.error" role="alert" class="flex shrink-0 items-center gap-2 border-b border-red-100 bg-red-50 px-3 py-2 text-xs text-red-700">
              {{ mapCustomersError || regionDirectory.error }}
              <button type="button" class="shrink-0 text-blue-700 underline" :disabled="mapCustomersLoading" @click="mapCustomersError ? loadCrmData() : loadCrmRegions().catch(() => {})">重新加载{{ mapCustomersError ? '客户' : '区域' }}</button>
            </div>
            <section v-if="mapOpportunityMode" class="flex min-h-0 flex-1 flex-col" aria-label="阶段商机列表" :aria-busy="mapOpportunitiesLoading">
              <header class="crm-channel-heading">
                <h2>{{ mapOpportunityStage }}</h2>
                <span v-if="!mapOpportunitiesLoading && !mapOpportunitiesError" class="text-[11px] tabular-nums text-slate-500">{{ mapOpportunityResults.length }} 条</span>
                <button v-if="selectedCity && selectedCity !== '全省'" type="button" class="ml-auto text-xs text-blue-700"
                  aria-label="查看全省商机" title="查看全省商机" @click="selectedCity = '全省'">{{ selectedCity }} ×</button>
              </header>
              <div v-if="mapOpportunitiesError" role="alert" class="px-3 py-2.5 text-xs text-slate-500">
                {{ mapOpportunitiesError }}
                <button type="button" class="ml-2 text-blue-700" @click="loadMapOpportunities">重试</button>
              </div>
              <ul v-else-if="mapOpportunityResults.length" class="min-h-0 overflow-auto">
                <li v-for="row in mapOpportunityResults" :key="row.id">
                  <button type="button" class="crm-channel-opportunity-row" :title="row.name" @click="mapOpportunityDetail = row">
                    <span class="grid min-w-0 gap-0.5">
                      <strong class="truncate text-[13px] font-semibold">{{ row.name }}</strong>
                      <small class="truncate text-xs text-slate-500">{{ [[...new Set([row.province, row.city].filter(Boolean))].join(' '), row.owner].filter(Boolean).join(' · ') }}</small>
                    </span>
                    <span class="crm-channel-money">{{ formatMapMetric(row.currentRevenue, mapMetric, true) }}</span>
                  </button>
                </li>
              </ul>
              <p v-else role="status" class="px-3 py-2.5 text-xs text-slate-500">{{ mapOpportunitiesLoading ? '商机加载中…' : '当前筛选范围内暂无该阶段商机' }}</p>
            </section>
            <template v-else-if="!selectedProvince">
              <div class="crm-map-ranking-columns grid shrink-0 gap-2 border-b border-slate-100 bg-slate-50 px-4 py-2 text-xs text-slate-500" aria-hidden="true">
                <span>序号</span><span>省份</span><span class="text-right">{{ mapMetric }}</span>
              </div>
              <nav ref="provinceRankingRef" :aria-label="`省份${mapMetric}排行`" class="crm-map-province-ranking min-h-0 flex-1 overflow-y-auto py-1">
                <button v-for="(province, index) in provinceRankings" :key="province.code" type="button"
                  class="crm-map-province-row grid w-full items-center gap-2 px-4 py-2 text-left text-sm focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-blue-600"
                  :class="hoveredMapProvince === province.mapName ? 'bg-blue-50 text-blue-700' : 'text-slate-700 hover:bg-slate-50'"
                  :data-province="province.mapName" :data-return-province="lastMapProvince === province.mapName"
                  :aria-label="province.name + '，' + (mapCategoryCountsReady && !categoryManagerLoading && !categoryManagerError ? mapMetric === '客户数量' ? province.count + '家' : formatMapMetric(province.value, mapMetric) : '数据待加载')"
                  @mouseenter="highlightMapProvince(province.mapName)" @mouseleave="highlightMapProvince()"
                  @focus="highlightMapProvince(province.mapName)" @blur="highlightMapProvince()" @click="selectProvince(province.mapName)">
                  <span class="text-xs tabular-nums" :class="index < 3 && province.value ? 'font-semibold text-blue-600' : 'text-slate-400'">{{ index + 1 }}</span>
                  <span class="truncate" :title="province.name">{{ province.name }}</span>
                  <span class="truncate text-right font-semibold tabular-nums" :class="!province.value ? 'text-slate-400' : ''" :title="formatMapMetric(province.value, mapMetric)">{{ mapCategoryCountsReady && !categoryManagerLoading && !categoryManagerError ? formatMapMetric(province.value, mapMetric, true) : '—' }}</span>
                </button>
                <div v-if="!provinceRankings.length" role="status" class="p-6 text-center text-sm text-slate-500">{{ regionDirectory.error || '区域目录加载中…' }}</div>
              </nav>
            </template>
            <div v-else class="crm-map-customer-list flex min-h-0 flex-1 flex-col">
              <header class="crm-map-customer-header flex min-h-14 shrink-0 flex-wrap items-center gap-1 border-b border-slate-100 px-3 py-2">
                <h2 class="min-w-0 flex-1">
                  <button type="button" class="flex max-w-full items-center gap-2 rounded px-1 py-1 text-left font-semibold text-slate-800 hover:bg-slate-50"
                    :aria-label="`${normalizedProvinceKey}全部客户，${provinceCustomerCount}家`" :aria-pressed="selectedCity === '全省'" @click="selectedCity = '全省'">
                    <span class="truncate text-base" :title="normalizedProvinceKey">{{ normalizedProvinceKey }}</span>
                    <span class="shrink-0 text-sm tabular-nums text-blue-600">{{ provinceCustomerCount }}</span>
                  </button>
                </h2>
                <fieldset class="crm-map-customer-amounts" aria-label="客户金额筛选">
                  <label v-for="option in MAP_COOPERATION_OPTIONS" :key="option.value" class="crm-map-customer-amount"
                    :class="{ 'is-selected': mapCooperationMode === option.value }" :title="option.value === 'historical' ? '往年成交金额' : option.label">
                    <input v-model="mapCooperationMode" type="radio" :name="`${mapMetricGroupName}-amount`" :value="option.value" />
                    <span>{{ option.label }}</span>
                  </label>
                </fieldset>
                <button v-if="!recycleMode" type="button" class="h-8 shrink-0 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700" @click="createCustomer">新增</button>
              </header>
              <div class="shrink-0 border-b border-slate-200 px-3 py-2" @wheel.stop @mousedown.stop>
                <input v-model.trim="filterName" type="search" aria-label="搜索省内客户" placeholder="搜索客户" class="h-8 min-w-0 w-full rounded-md border border-slate-200 bg-white px-2 text-xs outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
              </div>
              <div class="crm-data-scroll min-h-0 flex-1 overflow-auto" :aria-busy="mapCustomersLoading || categoryManagerLoading">
                    <table aria-label="省内客户列表" class="crm-map-customer-table visit-grid-table customer-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm">
                      <colgroup>
                        <col class="crm-map-customer-number-column" />
                        <col class="crm-map-customer-name-column" />
                        <col class="crm-map-customer-owner-column" />
                        <col class="crm-map-customer-amount-column" />
                        <col class="crm-map-customer-visits-column" />
                      </colgroup>
                      <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
                        <tr class="border-b border-gray-100 bg-gray-50 text-center text-xs uppercase tracking-wide text-gray-500">
                          <th scope="col" class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-1 py-1.5 font-semibold">序号</th>
                          <th scope="col" class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-1.5 py-1.5 font-semibold">客户名称</th>
                          <th scope="col" class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-1.5 py-1.5 font-semibold">业务员</th>
                          <th scope="col" class="border-b border-gray-100 bg-gray-50 px-1.5 py-1.5 font-semibold">{{ MAP_COOPERATION_OPTIONS.find(option => option.value === mapCooperationMode).label }}金额</th>
                          <th scope="col" class="border-b border-gray-100 bg-gray-50 px-1.5 py-1.5 font-semibold">
                            <span class="block whitespace-nowrap">拜访次数</span>
                            <span class="block whitespace-nowrap font-normal" title="今年拜访次数 / 历年累计拜访次数（包含今年）">今年/累计</span>
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-if="!mapPagedRows.length">
                          <td colspan="5" class="py-16 text-center text-gray-500" role="status">{{ mapCustomersLoading || categoryManagerLoading ? '客户数据加载中…' : mapCustomersError || categoryManagerError ? '数据暂不可用，请重试' : '当前分类及筛选条件下暂无客户' }}</td>
                        </tr>
                        <tr
                          v-for="(r, i) in mapPagedRows"
                          :key="r.id"
                          class="customer-list-row group cursor-pointer border-t border-gray-50 transition-colors hover:bg-blue-50/40"
                          @click="event => rowClicked(event, () => openMapCustomer(r))"
                        >
                          <td class="px-1 py-2 text-center text-xs font-medium tabular-nums text-slate-400">{{ (mapPage - 1) * pageSize + i + 1 }}</td>
                          <td class="px-1.5 py-2">
                            <div class="crm-map-location-cell">
                            <button type="button" class="crm-line-clamp-3 rounded text-left text-[13px] font-semibold leading-5 text-blue-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-600" :title="customerDisplayName(r)" @click.stop="openMapCustomer(r)">{{ customerDisplayName(r) }}</button>
                            <template v-if="!r.deleted && r.addressScope !== 'overseas'">
                              <button v-if="!readOnly && r.canEdit === true" type="button" class="crm-map-location-action" :class="{ 'is-missing': !customerMapLocation(r) }"
                                :aria-label="`设置${r.name}的地图位置`" :title="customerMapLocation(r) ? '编辑地图位置' : '待定位 · 按名称或地址查找'"
                                @click.stop="openMapLocation(r, $event)"><MapPin :size="14" aria-hidden="true" /><span v-if="!customerMapLocation(r)">待定位</span><span v-else-if="customerMapLocation(r).source === 'public-address'">参考点</span></button>
                              <span v-else-if="!customerMapLocation(r)" class="crm-map-location-status">待定位</span>
                              <span v-else-if="customerMapLocation(r).source === 'public-address'" class="crm-map-location-status">参考点</span>
                            </template>
                            </div>
                          </td>
                          <td class="whitespace-nowrap px-1.5 py-2 text-center text-gray-600">{{ customerOwnerLabel(r) }}</td>
                          <td class="whitespace-nowrap px-1.5 py-2 text-right font-medium tabular-nums text-slate-700" :title="mapCustomerCooperationAmount(r)">{{ mapCustomerCooperationAmount(r) }}</td>
                          <td class="px-1.5 py-2 text-center tabular-nums text-slate-600" :aria-busy="!mapVisitCounts.get(String(r.id)) || ['loading', 'queued'].includes(mapVisitCounts.get(String(r.id))?.status)">
                            <button v-if="mapVisitCounts.get(String(r.id))?.status === 'error'" type="button" class="rounded px-2 py-1 text-xs text-blue-600 hover:bg-blue-50" :aria-label="`重新加载${r.name}的拜访次数`" :title="mapVisitCounts.get(String(r.id)).message" @click.stop="mapVisitCounter.retry(String(r.id))">重试</button>
                            <span v-else :aria-label="`${r.name}今年/累计拜访次数`">{{ mapCustomerVisitCount(r.id) }}</span>
                          </td>
                        </tr>
                      </tbody>
                    </table>
              </div>
              <footer class="flex h-11 shrink-0 items-center justify-between gap-1 border-t border-slate-200 px-3 text-xs text-slate-500">
                <span>共 {{ mapSearchRows.length }} 条</span>
                <div class="flex items-center gap-2">
                  <button type="button" class="rounded px-1.5 py-1 text-slate-600 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40" :disabled="mapPage <= 1" @click="mapPage--">上一页</button>
                  <span class="tabular-nums">{{ mapPage }} / {{ mapTotalPages }}</span>
                  <button type="button" class="rounded px-1.5 py-1 text-slate-600 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40" :disabled="mapPage >= mapTotalPages" @click="mapPage++">下一页</button>
                </div>
              </footer>
            </div>
            </div>
          </aside>
        </div>
      </div>
      <CrmCustomerMapLocation v-if="mapLocationCustomer" ref="mapLocationEditor" :customer="mapLocationCustomer"
        :validate-location="cityMapRef?.locationError" @close="closeMapLocation" @saved="mapLocationSaved" />
      <CrmCustomerMapCategorySettings v-if="mapCategorySettingsOpen && mapSelectedCategory" :category="mapSelectedCategory"
        :account-name="session.name || session.userName || ''" :can-manage="Boolean(session.canManageCrm || session.permission === 'admin')"
        @close="mapCategorySettingsOpen = false" @saved="mapCategoryPreferences = $event"
        @manage="mapCategorySettingsOpen = false; emit('navigate', { groupId: 'customers', tabId: 'crm-customer-category' })" />
    </template>

    <template v-else-if="subPage === 'crm-customer-category'">
      <div class="flex h-full min-h-0 flex-col rounded-lg border border-slate-200 bg-white shadow-sm">
        <div class="flex shrink-0 items-center justify-between border-b border-slate-200 bg-white px-4 py-3">
          <div class="min-w-0">
            <div class="text-[15px] font-bold text-slate-900">分类管理</div>
            <div class="mt-1 text-xs text-slate-500">维护客户一级分类与对应二级分类，支持新增、编辑、删除与排序。</div>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            <button type="button" class="flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="categoryManagerLoading || categoryManagerSaving" @click="loadCategoryManagerRows({ force: true })">
              <RotateCcw class="h-3.5 w-3.5" /> 刷新
            </button>
            <button type="button" class="flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="categoryManagerLoading || categoryManagerSaving" @click="focusCategoryDraft">
              <Plus class="h-3.5 w-3.5" /> 新增一级分类
            </button>
          </div>
        </div>

        <div v-if="categoryManagerError" class="mx-4 mt-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-600">{{ categoryManagerError }}</div>

        <div class="grid min-h-0 flex-1 grid-cols-[280px_minmax(0,1fr)] gap-4 bg-slate-100/70 p-4">
          <div class="flex min-h-0 flex-col overflow-hidden rounded-md border border-slate-200 bg-white shadow-sm">
            <div class="border-b border-slate-200 px-3 py-3">
              <div class="mb-3 text-sm font-semibold text-slate-900">一级分类</div>
              <div class="relative">
                <Search class="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                <input v-model.trim="categoryManagerPrimarySearch" class="h-8 w-full rounded-md border border-slate-200 bg-white pl-8 pr-2 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="搜索一级分类" />
              </div>
            </div>

            <div class="crm-data-scroll min-h-0 flex-1 overflow-auto px-2 py-2" style="scrollbar-width:none">
              <div
                v-for="item in filteredCategoryManagerRows"
                :key="item.id"
                class="group mb-1 grid min-h-[42px] grid-cols-[22px_minmax(0,1fr)_auto] items-center gap-1 rounded-md px-2 py-1.5 transition-colors"
                :class="[
                  selectedCategory?.id === item.id ? 'bg-blue-50 text-blue-700' : 'text-slate-700 hover:bg-slate-50',
                  draggingCategoryId === item.id ? 'opacity-45' : '',
                ]"
                :draggable="!categoryManagerLoading && !categoryManagerSaving && !editingCategoryId && !editingChildCategoryId"
                @dragstart="onPrimaryCategoryDragStart($event, item)"
                @dragend="clearPrimaryCategoryDrag"
                @dragover.prevent
                @drop.prevent="onPrimaryCategoryDrop(item.id)"
              >
                <div class="flex h-7 cursor-grab items-center justify-center text-slate-300 active:cursor-grabbing">
                  <GripVertical class="h-3.5 w-3.5" />
                </div>
                <div class="min-w-0">
                  <input v-if="editingCategoryId === item.id" v-model.trim="editingCategoryName" class="h-8 w-full rounded-md border border-blue-300 bg-white px-2 text-sm font-semibold text-slate-900 outline-none ring-2 ring-blue-100 disabled:bg-slate-100" :disabled="categoryManagerSaving" @keydown.enter="saveEditPrimaryCategory(item.id)" @keydown.esc="cancelEditPrimaryCategory" />
                  <button v-else type="button" class="flex w-full min-w-0 items-center justify-between gap-2 text-left" @click="selectPrimaryCategory(item.id)">
                    <span class="truncate text-sm font-semibold">{{ item.name }}</span>
                    <span class="shrink-0 text-xs tabular-nums" :class="selectedCategory?.id === item.id ? 'text-blue-600' : 'text-slate-400'">{{ item.children.length }}</span>
                  </button>
                </div>
                <div v-if="editingCategoryId === item.id" class="flex items-center justify-end gap-1">
                  <button type="button" class="flex h-7 w-7 items-center justify-center rounded-md bg-blue-600 text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="categoryManagerSaving" @click="saveEditPrimaryCategory(item.id)">
                    <Check class="h-3.5 w-3.5" />
                  </button>
                  <button type="button" class="flex h-7 w-7 items-center justify-center rounded-md bg-orange-500 text-white hover:bg-orange-600" @click="cancelEditPrimaryCategory">
                    <X class="h-3.5 w-3.5" />
                  </button>
                </div>
                <div v-else-if="pendingDeleteCategoryId === item.id" class="flex items-center justify-end gap-1">
                  <button type="button" class="flex h-7 w-7 items-center justify-center rounded-md bg-red-600 text-white hover:bg-red-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="categoryManagerSaving" @click="confirmRemovePrimaryCategory(item.id)">
                    <Check class="h-3.5 w-3.5" />
                  </button>
                  <button type="button" class="flex h-7 w-7 items-center justify-center rounded-md bg-orange-500 text-white hover:bg-orange-600" @click="cancelRemovePrimaryCategory">
                    <X class="h-3.5 w-3.5" />
                  </button>
                </div>
                <div v-else class="hidden items-center justify-end gap-1 group-hover:flex">
                  <button type="button" class="flex h-7 w-7 items-center justify-center rounded-md text-blue-600 hover:bg-blue-100 disabled:cursor-not-allowed disabled:text-slate-300" :disabled="categoryManagerLoading || categoryManagerSaving" @click="startEditPrimaryCategory(item)">
                    <Pencil class="h-3.5 w-3.5" />
                  </button>
                  <button type="button" class="flex h-7 w-7 items-center justify-center rounded-md text-red-500 hover:bg-red-50 disabled:cursor-not-allowed disabled:text-slate-300" :disabled="categoryManagerLoading || categoryManagerSaving" @click="requestRemovePrimaryCategory(item.id)">
                    <Trash2 class="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
              <div v-if="!filteredCategoryManagerRows.length" class="py-16 text-center text-sm text-slate-400">{{ categoryManagerLoading ? '正在加载分类...' : '暂无匹配分类' }}</div>
            </div>

            <div class="shrink-0 border-t border-slate-200 bg-white px-3 py-3">
              <div class="mb-3 text-xs text-slate-500">共 {{ categoryManagerSummary.firstLevel }} 个一级分类</div>
              <div class="flex gap-2">
                <input ref="categoryDraftInput" v-model.trim="categoryDraft.name" class="h-8 min-w-0 flex-1 rounded-md border border-slate-200 bg-white px-2 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100" :disabled="categoryManagerLoading || categoryManagerSaving" placeholder="新增一级分类" @keydown.enter="addPrimaryCategory" />
                <button type="button" class="flex h-8 shrink-0 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="categoryManagerLoading || categoryManagerSaving || !categoryDraft.name.trim()" @click="addPrimaryCategory">
                  <Plus class="h-4 w-4" /> 新增
                </button>
              </div>
            </div>
          </div>

          <div class="flex min-h-0 flex-col overflow-hidden rounded-md border border-slate-200 bg-white shadow-sm">
            <div class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
              <div class="min-w-0 text-sm font-semibold text-slate-900">
                <span v-if="selectedCategory" class="inline-flex items-center gap-1.5"><span class="rounded-md bg-blue-50 px-2 py-0.5 text-blue-700">{{ selectedCategory.name }}</span> 下的二级分类</span>
                <span v-else>二级分类</span>
              </div>
              <div class="flex shrink-0 items-center gap-2">
                <div class="relative w-56">
                  <Search class="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                  <input v-model.trim="categoryManagerChildSearch" class="h-8 w-full rounded-md border border-slate-200 bg-white pl-8 pr-2 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="搜索二级分类" />
                </div>
                <input ref="childCategoryDraftInput" v-model.trim="childCategoryDraft.name" class="h-8 w-44 rounded-md border border-slate-200 bg-white px-2 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100" :disabled="categoryManagerLoading || categoryManagerSaving || !selectedCategory" placeholder="新增二级分类" @keydown.enter="addChildCategory" />
                <button type="button" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="categoryManagerLoading || categoryManagerSaving || !selectedCategory" @click="childCategoryDraft.name.trim() ? addChildCategory() : focusChildCategoryDraft()">
                  <Plus class="h-3.5 w-3.5" /> 新增二级分类
                </button>
              </div>
            </div>

            <div v-if="selectedCategory" class="crm-data-scroll min-h-0 flex-1 overflow-auto p-4" style="scrollbar-width:none">
              <table class="w-full table-fixed border-separate border-spacing-0 text-sm">
                <colgroup>
                  <col style="width:44px" />
                  <col />
                  <col style="width:34%" />
                  <col style="width:120px" />
                  <col style="width:132px" />
                </colgroup>
                <thead>
                  <tr class="text-xs font-semibold text-slate-500">
                    <th class="border-y border-l border-slate-200 bg-slate-50 px-3 py-2 text-left rounded-l-md"></th>
                    <th class="border-y border-slate-200 bg-slate-50 px-3 py-2 text-left">分类名称</th>
                    <th class="border-y border-slate-200 bg-slate-50 px-3 py-2 text-left">描述</th>
                    <th class="border-y border-slate-200 bg-slate-50 px-3 py-2 text-center">客户数量</th>
                    <th class="border-y border-r border-slate-200 bg-slate-50 px-3 py-2 text-right rounded-r-md">操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="child in filteredSelectedCategoryChildren"
                    :key="child.id"
                    class="group transition-colors hover:bg-blue-50/30"
                    :class="draggingChildCategoryId === child.id ? 'opacity-45' : ''"
                    :draggable="!categoryManagerLoading && !categoryManagerSaving && !editingCategoryId && !editingChildCategoryId"
                    @dragstart="onChildCategoryDragStart($event, child)"
                    @dragend="clearChildCategoryDrag"
                    @dragover.prevent
                    @drop.prevent="onChildCategoryDrop(selectedCategory.id, child.id)"
                  >
                    <td class="border-b border-slate-200 px-3 py-2 text-slate-300">
                      <div class="flex h-8 cursor-grab items-center justify-center active:cursor-grabbing">
                        <GripVertical class="h-4 w-4" />
                      </div>
                    </td>
                    <td class="border-b border-slate-200 px-3 py-2">
                      <input v-if="editingChildCategoryId === child.id" v-model.trim="editingChildCategoryName" class="h-8 w-full rounded-md border border-blue-300 bg-white px-2 text-sm font-semibold text-slate-900 outline-none ring-2 ring-blue-100 disabled:bg-slate-100" :disabled="categoryManagerSaving" @keydown.enter="saveEditChildCategory(selectedCategory.id, child.id)" @keydown.esc="cancelEditChildCategory" />
                      <span v-else class="font-semibold text-slate-900">{{ child.name }}</span>
                    </td>
                    <td class="border-b border-slate-200 px-3 py-2 text-slate-500">
                      <input v-if="editingChildCategoryId === child.id" v-model="editingChildCategoryDescription" aria-label="分类描述" class="h-8 w-full rounded-md border border-blue-300 bg-white px-2 text-sm text-slate-900 outline-none ring-2 ring-blue-100" :disabled="categoryManagerSaving" maxlength="255" @keydown.enter="saveEditChildCategory(selectedCategory.id, child.id)" @keydown.esc="cancelEditChildCategory" />
                      <span v-else>{{ child.isSystem ? '历史客户待整理' : child.description || '-' }}</span>
                    </td>
                    <td class="border-b border-slate-200 px-3 py-2 text-center font-medium tabular-nums text-slate-700">{{ child.customerCount || 0 }}</td>
                    <td class="border-b border-slate-200 px-3 py-2">
                      <span v-if="child.isSystem" class="block text-right text-xs text-slate-400">系统内置</span>
                      <div v-else-if="editingChildCategoryId === child.id" class="flex items-center justify-end gap-2">
                        <button type="button" class="text-xs font-semibold text-blue-600 hover:text-blue-700 disabled:cursor-not-allowed disabled:text-slate-300" :disabled="categoryManagerSaving" @click="saveEditChildCategory(selectedCategory.id, child.id)">保存</button>
                        <button type="button" class="text-xs font-semibold text-orange-500 hover:text-orange-600" @click="cancelEditChildCategory">取消</button>
                      </div>
                      <div v-else-if="pendingDeleteChildCategoryId === child.id" class="flex items-center justify-end gap-2">
                        <button type="button" class="text-xs font-semibold text-red-600 hover:text-red-700 disabled:cursor-not-allowed disabled:text-slate-300" :disabled="categoryManagerSaving" @click="confirmRemoveChildCategory(selectedCategory.id, child.id)">确认</button>
                        <button type="button" class="text-xs font-semibold text-orange-500 hover:text-orange-600" @click="cancelRemoveChildCategory">取消</button>
                      </div>
                      <div v-else class="flex items-center justify-end gap-3">
                        <button type="button" class="text-xs font-semibold text-blue-600 hover:text-blue-700 disabled:cursor-not-allowed disabled:text-slate-300" :disabled="categoryManagerLoading || categoryManagerSaving" @click="startEditChildCategory(child)">编辑</button>
                        <button type="button" class="text-xs font-semibold text-blue-600 hover:text-blue-700 disabled:cursor-not-allowed disabled:text-slate-300" :disabled="categoryManagerLoading || categoryManagerSaving" @click="requestRemoveChildCategory(child.id)">删除</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>

              <div v-if="!filteredSelectedCategoryChildren.length" class="mt-3 flex min-h-[220px] flex-col items-center justify-center rounded-md border border-slate-200 bg-white text-center">
                <div class="mb-3 flex h-14 w-14 items-center justify-center rounded-md bg-blue-50 text-blue-300">
                  <FileText class="h-8 w-8" />
                </div>
                <div class="text-sm font-semibold text-slate-900">暂无二级分类</div>
                <div class="mt-1 text-xs text-slate-400">点击“新增二级分类”添加第一个分类</div>
              </div>
            </div>
            <div v-else class="flex flex-1 items-center justify-center text-sm text-slate-400">请先新增或选择一级分类</div>
          </div>
        </div>
      </div>
    </template>

    <template v-else>
      <div class="relative flex min-h-0 flex-1 flex-col">
        <div class="customer-list-panel flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
          <div class="customer-list-toolbar flex items-center justify-end gap-3 border-b border-slate-200 px-3 py-2">
            <div v-if="!recycleMode" class="mr-auto flex min-w-0 items-center gap-2">
              <span class="text-sm font-semibold text-slate-700">客户列表</span>
              <span v-if="inlineCategoryNotice" role="status" class="truncate text-xs font-medium text-amber-600" :title="inlineCategoryNotice">{{ inlineCategoryNotice }}</span>
              <span v-else-if="inlineCategoryError" role="alert" class="truncate text-xs font-medium text-red-600" :title="inlineCategoryError">{{ inlineCategoryError }}</span>
            </div>
            <div v-else class="mr-auto text-sm font-semibold text-slate-700">客户回收站</div>
            <div class="flex shrink-0 items-center gap-2">
              <button v-if="filterDept || filterOwner || filterParticipant || listProvince || listCity || filterRegistrySource || filterOwnershipStatus || filterName || listSearch || activeCustomerCategoryId || activeCustomerCategoryLevel2Id" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:border-amber-500 hover:bg-amber-600" @click="resetCustomerFilters">
                <X class="h-4 w-4" /> 重置
              </button>
              <button v-if="!recycleMode" type="button" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border px-3 text-sm font-semibold transition-colors"
                :class="inlineCategoryUnlocked ? 'border-blue-300 bg-blue-50 text-blue-700 hover:bg-blue-100' : 'border-slate-300 bg-white text-slate-700 hover:border-blue-300 hover:text-blue-700'"
                :aria-pressed="inlineCategoryUnlocked" :title="inlineCategoryUnlocked ? '锁定客户分类编辑' : '解锁客户分类编辑'" @click="toggleInlineCategoryLock">
                <LockOpen v-if="inlineCategoryUnlocked" class="h-4 w-4" />
                <Lock v-else class="h-4 w-4" />
                {{ inlineCategoryUnlocked ? '分类编辑已解锁' : '编辑分类' }}
              </button>
              <button v-if="!recycleMode" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 text-sm font-semibold text-slate-700 shadow-sm transition-colors hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:opacity-50" :disabled="!listTotalCount" @click="openBulkTransferDialog">
                <Send class="h-4 w-4" /> 批量移交
              </button>
              <button :class="recycleButtonClass" @click="toggleRecycleMode">
                <Trash2 class="h-4 w-4" /> {{ recycleMode ? '回收站已选中' : '回收站' }}
              </button>
              <button v-if="!recycleMode" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm text-white transition-colors hover:bg-blue-700" @click="createCustomer">
                <UserPlus class="h-4 w-4" /> 新增客户
              </button>
            </div>
          </div>

          <div class="crm-data-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing" style="scrollbar-width:none" @mousedown="startTableDrag" @mousemove="moveTableDrag" @mouseup="endTableDrag" @mouseleave="endTableDrag">
            <table class="visit-grid-table customer-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm">
              <colgroup>
                <col style="width:48px;min-width:48px" />
                <col style="width:220px;min-width:220px" />
                <col style="width:116px;min-width:116px" />
                <col style="width:110px;min-width:110px" />
                <col style="width:190px;min-width:190px" />
                <col style="width:130px;min-width:130px" />
                <col style="width:130px;min-width:130px" />
                <col style="width:130px;min-width:130px" />
                <col style="width:110px;min-width:110px" />
                <col style="width:180px;min-width:180px" />
                <col style="width:150px;min-width:150px" />
                <col v-if="!recycleMode" style="width:88px;min-width:88px" />
              </colgroup>
              <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
                <tr class="border-b border-gray-100 bg-gray-50 text-center text-xs uppercase tracking-wide text-gray-500">
                  <th class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 py-1.5 text-center font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px">序号</th>
                  <th class="sticky left-[48px] z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:220px;min-width:220px;max-width:220px">客户名称</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">客户类型</th>
                  <th scope="col" class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">归属状态</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">地理位置</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">一级分类</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">二级分类</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">部门</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">业务员</th>
                  <th scope="col" class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">参与人员</th>
                  <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">
                    <span :class="customerSortHeaderClass('lastActivity')">
                      最近拜访时间
                      <span class="inline-flex flex-col leading-none">
                        <button type="button" class="-mb-0.5 text-[10px]" :class="customerSort.key === 'lastActivity' && customerSort.direction === 'asc' ? 'text-blue-600' : 'text-gray-300 hover:text-gray-500'" @click.stop="setCustomerSort('lastActivity', 'asc')">▲</button>
                        <button type="button" class="-mt-0.5 text-[10px]" :class="customerSort.key === 'lastActivity' && customerSort.direction === 'desc' ? 'text-blue-600' : 'text-gray-300 hover:text-gray-500'" @click.stop="setCustomerSort('lastActivity', 'desc')">▼</button>
                      </span>
                    </span>
                  </th>
                  <th v-if="!recycleMode" class="sticky right-0 z-40 whitespace-nowrap border-b border-l border-gray-100 bg-gray-50 px-2 py-1.5 font-semibold shadow-[-4px_0_12px_-4px_rgba(0,0,0,0.05)]">保存</th>
                </tr>
                <tr class="border-b border-gray-100 bg-white text-center text-xs text-gray-500">
                  <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-white px-1 py-1 text-center shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px"></th>
                  <th class="sticky left-[48px] z-40 border-b border-r border-gray-100 bg-white px-2.5 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:220px;min-width:220px;max-width:220px">
                    <div :ref="el => setFilterRef('customer', el)" class="relative">
                      <div class="relative">
                        <Search class="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-gray-300" />
                        <input
                          ref="customerFilterSearchInput"
                          v-model.trim="filterSearchTerms.customer"
                          :disabled="inlineCategoryDirty"
                          class="h-6 w-full rounded border border-gray-200 bg-white py-0 pl-7 pr-6 text-xs text-gray-700 outline-none transition-colors placeholder:text-gray-300 focus:border-blue-400 focus:ring-1 focus:ring-blue-100"
                          placeholder="搜索客户"
                          @focus="dropdowns.customer = false"
                          @click.stop
                          @mousedown.stop
                          @input="onCustomerNameSearchInput"
                          @keydown="onCustomerNameSearchKeydown"
                        />
                        <button v-if="filterSearchTerms.customer || filterName" type="button" class="absolute right-1 top-1/2 flex h-4 w-4 -translate-y-1/2 items-center justify-center rounded text-gray-300 hover:bg-gray-100 hover:text-gray-500" @click.stop="clearFilter('customer')">×</button>
                      </div>
                    </div>
                  </th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                    <div :ref="el => setFilterRef('registrySource', el)" class="relative">
                      <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" aria-label="筛选客户类型" :aria-expanded="Boolean(dropdowns.registrySource)" :class="{ 'is-active': filterRegistrySource, 'is-open': dropdowns.registrySource }" @click="toggleFilter('registrySource')">
                        <span class="crm-filter-value">{{ filterDisplay(filterRegistrySource, registrySourceOptions, '全部') }}</span>
                        <span v-if="filterRegistrySource" class="crm-filter-clear" @click.stop="clearFilter('registrySource')">×</span>
                      </button>
                      <CrmInlineFilterMenu v-if="dropdowns.registrySource" menu-id="customer-registry-source-options" label="客户类型" search-label="搜索客户类型" placeholder="搜索客户类型"
                        v-model:query="filterSearchTerms.registrySource" :options="filteredFilterOptions('registrySource', registrySourceOptions)" :active-index="filterActiveIndex.registrySource || 0" :selected-value="filterRegistrySource"
                        @keydown="onFilterSearchKeydown($event, 'registrySource')" @select="selectFilter('registrySource', $event)" />
                    </div>
                  </th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                    <div :ref="el => setFilterRef('ownershipStatus', el)" class="relative">
                      <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" aria-label="筛选归属状态" :aria-expanded="Boolean(dropdowns.ownershipStatus)" :class="{ 'is-active': filterOwnershipStatus, 'is-open': dropdowns.ownershipStatus }" @click="toggleFilter('ownershipStatus')">
                        <span class="crm-filter-value">{{ filterDisplay(filterOwnershipStatus, ownershipStatusOptions, '全部') }}</span>
                      </button>
                      <CrmInlineFilterMenu v-if="dropdowns.ownershipStatus" menu-id="customer-ownership-status-options" label="归属状态" search-label="搜索归属状态" placeholder="搜索归属状态"
                        v-model:query="filterSearchTerms.ownershipStatus" :options="filteredFilterOptions('ownershipStatus', ownershipStatusOptions)" :active-index="filterActiveIndex.ownershipStatus || 0" :selected-value="filterOwnershipStatus"
                        @keydown="onFilterSearchKeydown($event, 'ownershipStatus')" @select="selectFilter('ownershipStatus', $event)" />
                    </div>
                  </th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                    <div class="flex items-center justify-center gap-1">
                      <div :ref="el => setFilterRef('geoProvince', el)" class="relative">
                        <button type="button" class="crm-filter-trigger h-6 w-[88px] px-2 text-xs" :class="{ 'is-active': listProvince, 'is-open': dropdowns.geoProvince }" @click="toggleFilter('geoProvince')">
                          <span class="crm-filter-value">{{ filterDisplay(listProvince, activeProvinceOptions, '省') }}</span>
                          <span v-if="listProvince" class="crm-filter-clear" @click.stop="clearFilter('geoProvince')">×</span>
                        </button>
                        <div v-if="dropdowns.geoProvince" class="crm-filter-menu w-[150px]">
                          <div class="crm-filter-search-wrap">
                            <input ref="provinceFilterSearchInput" v-model.trim="filterSearchTerms.geoProvince" class="crm-filter-search" placeholder="搜索省份" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'geoProvince')" />
                          </div>
                          <button v-for="(option, index) in filteredFilterOptions('geoProvince', activeProvinceOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.geoProvince === index }" @click="selectFilter('geoProvince', option)">
                            <span class="truncate">{{ option.label }}</span>
                          </button>
                          <div v-if="!filteredFilterOptions('geoProvince', activeProvinceOptions).length" class="crm-filter-empty">无匹配省份</div>
                        </div>
                      </div>
                      <div :ref="el => setFilterRef('geoCity', el)" class="relative">
                        <button type="button" :disabled="!listProvince || !activeCityOptions.length" class="crm-filter-trigger h-6 w-[88px] px-2 text-xs" :class="{ 'is-active': listCity, 'is-open': dropdowns.geoCity }" @click="toggleFilter('geoCity')">
                          <span class="crm-filter-value">{{ filterDisplay(listCity, activeCityOptions, '市') }}</span>
                          <span v-if="listCity" class="crm-filter-clear" @click.stop="clearFilter('geoCity')">×</span>
                        </button>
                        <div v-if="dropdowns.geoCity" class="crm-filter-menu w-[150px]">
                          <div class="crm-filter-search-wrap">
                            <input ref="cityFilterSearchInput" v-model.trim="filterSearchTerms.geoCity" class="crm-filter-search" placeholder="搜索城市" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'geoCity')" />
                          </div>
                          <button v-for="(option, index) in filteredFilterOptions('geoCity', activeCityOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.geoCity === index }" @click="selectFilter('geoCity', option)">
                            <span class="truncate">{{ option.label }}</span>
                          </button>
                          <div v-if="!filteredFilterOptions('geoCity', activeCityOptions).length" class="crm-filter-empty">无匹配城市</div>
                        </div>
                      </div>
                    </div>
                  </th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                    <div :ref="el => setFilterRef('categoryLevel1', el)" class="relative">
                      <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': activeCustomerCategoryId, 'is-open': dropdowns.categoryLevel1 }" @click="toggleFilter('categoryLevel1')">
                        <span class="crm-filter-value">{{ filterDisplay(activeCustomerCategoryId, customerCategoryLevel1Options, '') }}</span>
                        <span v-if="activeCustomerCategoryId" class="crm-filter-clear" @click.stop="clearFilter('categoryLevel1')">×</span>
                      </button>
                      <div v-if="dropdowns.categoryLevel1" class="crm-filter-menu w-[150px]">
                        <div class="crm-filter-search-wrap">
                          <input v-model.trim="filterSearchTerms.categoryLevel1" class="crm-filter-search" placeholder="搜索一级分类" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'categoryLevel1')" />
                        </div>
                        <button v-for="(option, index) in filteredFilterOptions('categoryLevel1', customerCategoryLevel1Options)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.categoryLevel1 === index }" @click="selectFilter('categoryLevel1', option)">
                          <span class="truncate">{{ option.label }}</span>
                        </button>
                        <div v-if="!filteredFilterOptions('categoryLevel1', customerCategoryLevel1Options).length" class="crm-filter-empty">无匹配一级分类</div>
                      </div>
                    </div>
                  </th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                    <div :ref="el => setFilterRef('categoryLevel2', el)" class="relative">
                      <button type="button" :disabled="!activeCustomerCategoryId || !customerCategoryFilterLevel2Options.length" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': activeCustomerCategoryLevel2Id, 'is-open': dropdowns.categoryLevel2 }" @click="toggleFilter('categoryLevel2', !activeCustomerCategoryId || !customerCategoryFilterLevel2Options.length)">
                        <span class="crm-filter-value">{{ filterDisplay(activeCustomerCategoryLevel2Id, customerCategoryFilterLevel2Options, '') }}</span>
                        <span v-if="activeCustomerCategoryLevel2Id" class="crm-filter-clear" @click.stop="clearFilter('categoryLevel2')">×</span>
                      </button>
                      <div v-if="dropdowns.categoryLevel2" class="crm-filter-menu w-[150px]">
                        <div class="crm-filter-search-wrap">
                          <input v-model.trim="filterSearchTerms.categoryLevel2" class="crm-filter-search" placeholder="搜索二级分类" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'categoryLevel2')" />
                        </div>
                        <button v-for="(option, index) in filteredFilterOptions('categoryLevel2', customerCategoryFilterLevel2Options)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.categoryLevel2 === index }" @click="selectFilter('categoryLevel2', option)">
                          <span class="truncate">{{ option.label }}</span>
                        </button>
                        <div v-if="!filteredFilterOptions('categoryLevel2', customerCategoryFilterLevel2Options).length" class="crm-filter-empty">无匹配二级分类</div>
                      </div>
                    </div>
                  </th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                    <div :ref="el => setFilterRef('dept', el)" class="relative">
                      <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': filterDept, 'is-open': dropdowns.dept }" @click="toggleFilter('dept')">
                        <span class="crm-filter-value">{{ filterDisplay(filterDept, activeDeptOptions, '') }}</span>
                        <span v-if="filterDept" class="crm-filter-clear" @click.stop="clearFilter('dept')">×</span>
                      </button>
                      <div v-if="dropdowns.dept" class="crm-filter-menu w-[150px]">
                        <div class="crm-filter-search-wrap">
                          <input v-model.trim="filterSearchTerms.dept" class="crm-filter-search" :placeholder="filterSearchPlaceholder('dept')" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'dept')" />
                        </div>
                        <button v-for="(option, index) in filteredFilterOptions('dept', activeDeptOptions)" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': filterActiveIndex.dept === index }" @click="selectFilter('dept', option)">
                          <span class="truncate">{{ option.label }}</span>
                        </button>
                        <div v-if="!filteredFilterOptions('dept', activeDeptOptions).length" class="crm-filter-empty">无匹配部门</div>
                      </div>
                    </div>
                  </th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                    <div :ref="el => setFilterRef('owner', el)" class="relative">
                      <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': filterOwner, 'is-open': dropdowns.owner }" @click="toggleFilter('owner')">
                        <span class="crm-filter-value">{{ filterDisplay(filterOwner, activeOwnerOptions, '') }}</span>
                        <span v-if="filterOwner" class="crm-filter-clear" @click.stop="clearFilter('owner')">×</span>
                      </button>
                      <div v-if="dropdowns.owner" class="crm-filter-menu w-[132px]">
                        <div class="crm-filter-search-wrap">
                          <input ref="ownerFilterSearchInput" v-model.trim="filterSearchTerms.owner" class="crm-filter-search" placeholder="搜索业务员" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'owner')" />
                        </div>
                        <button v-for="(option, index) in filteredFilterOptions('owner', activeOwnerOptions)" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': filterActiveIndex.owner === index }" @click="selectFilter('owner', option)">
                          {{ option.label }}
                        </button>
                        <div v-if="!filteredFilterOptions('owner', activeOwnerOptions).length" class="crm-filter-empty">无匹配人员</div>
                      </div>
                    </div>
                  </th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                    <div :ref="el => setFilterRef('participant', el)" class="relative">
                      <button type="button" aria-label="筛选参与人员" :aria-expanded="Boolean(dropdowns.participant)" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': filterParticipant, 'is-open': dropdowns.participant }" @click="toggleFilter('participant')">
                        <span class="crm-filter-value">{{ filterDisplay(filterParticipant, participantFilterOptions, '') }}</span>
                        <span v-if="filterParticipant" class="crm-filter-clear" @click.stop="clearFilter('participant')">×</span>
                      </button>
                      <div v-if="dropdowns.participant" class="crm-filter-menu w-[132px]">
                        <div class="crm-filter-search-wrap">
                          <input v-model.trim="filterSearchTerms.participant" aria-label="搜索参与人员" class="crm-filter-search" placeholder="搜索参与人员" @click.stop @mousedown.stop @keydown="onFilterSearchKeydown($event, 'participant')" />
                        </div>
                        <button v-for="(option, index) in filteredFilterOptions('participant', participantFilterOptions)" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': filterActiveIndex.participant === index }" @click="selectFilter('participant', option)">{{ option.label }}</button>
                        <div v-if="!filteredFilterOptions('participant', participantFilterOptions).length" class="crm-filter-empty">无匹配人员</div>
                      </div>
                    </div>
                  </th>
                  <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
                  <th v-if="!recycleMode" class="sticky right-0 z-40 border-b border-l border-gray-100 bg-white px-2 py-1 shadow-[-4px_0_12px_-4px_rgba(0,0,0,0.05)]"></th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="!pagedCustomers.length">
                  <td :colspan="recycleMode ? 11 : 12" class="py-16 text-center text-gray-300">{{ recycleMode ? '回收站暂无客户' : crmLoading ? '客户加载中...' : '暂无数据' }}</td>
                </tr>
                <tr
                  v-for="(r, i) in pagedCustomers"
                  :key="r.id"
                  class="customer-list-row group cursor-pointer border-t border-gray-50 transition-colors hover:bg-blue-50/40"
                  @click="event => rowClicked(event, () => openDetail(r))"
                >
                  <td class="sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-2 text-center text-[11px] font-semibold text-slate-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:48px;min-width:48px;max-width:48px">{{ (listPage - 1) * pageSize + i + 1 }}</td>
                  <td class="sticky left-[48px] z-20 border-r border-gray-50 bg-white px-3 py-2 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:220px;min-width:220px;max-width:220px">
                    <div class="crm-line-clamp-3 text-[13px] font-semibold leading-5 text-blue-700" :title="customerDisplayName(r)">{{ customerDisplayName(r) }}</div>
                  </td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-600">{{ customerRegistrySourceLabel(r) }}</td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-600">{{ customerOwnershipStatus(r) === 'public' ? '公海' : '已分配' }}</td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-gray-600"><div class="crm-scroll-x" style="--crm-scroll-width: 9rem" :title="r.addressScope === 'overseas' ? `国外 / ${r.countryName || ''}` : `${r.province} ${r.city} ${r.district || ''}`"><span class="crm-scroll-x__inner">{{ r.addressScope === 'overseas' ? `国外 / ${r.countryName || ''}` : `${r.province} ${r.city} ${r.district || ''}` }}</span></div></td>
                  <td class="relative whitespace-nowrap px-2.5 py-2 text-center text-gray-600" :class="{ 'z-50': inlineCategoryRowId === r.id && dropdowns.inlineCategoryLevel1 }">
                    <div v-if="inlineCategoryUnlocked && r.canEdit !== false" :ref="el => inlineCategoryRowId === r.id && setFilterRef('inlineCategoryLevel1', el)" class="relative" @click.stop @mousedown.stop>
                      <button type="button" class="crm-filter-trigger h-7 w-full px-2 text-xs" :class="{ 'is-active': inlineCategoryRowId === r.id, 'is-open': inlineCategoryRowId === r.id && dropdowns.inlineCategoryLevel1 }"
                        :aria-label="`编辑${customerDisplayName(r)}的一级分类`" :aria-expanded="inlineCategoryRowId === r.id && Boolean(dropdowns.inlineCategoryLevel1)" @click="openInlineCategory(r, 'inlineCategoryLevel1', $event)">
                        <span class="crm-filter-value">{{ inlineCategoryLabel(r, 1) }}</span><ChevronDown class="h-3.5 w-3.5 shrink-0 text-gray-400" />
                      </button>
                      <CrmInlineFilterMenu v-if="inlineCategoryRowId === r.id && dropdowns.inlineCategoryLevel1" class="crm-inline-category-editor" :class="{ 'is-options-above': inlineCategoryOptionsAbove }" menu-id="inline-category-level1-options" label="一级分类" search-label="搜索一级分类" placeholder="搜索一级分类"
                        v-model:query="filterSearchTerms.inlineCategoryLevel1" :options="filteredFilterOptions('inlineCategoryLevel1', customerCategoryLevel1Options)" :active-index="filterActiveIndex.inlineCategoryLevel1 || 0" :selected-value="inlineCategoryDraft.level1Id"
                        @keydown="onFilterSearchKeydown($event, 'inlineCategoryLevel1')" @select="selectFilter('inlineCategoryLevel1', $event)" />
                    </div>
                    <span v-else>{{ r.categoryLevel1 || '-' }}</span>
                  </td>
                  <td class="relative whitespace-nowrap px-2.5 py-2 text-center text-gray-600" :class="{ 'z-50': inlineCategoryRowId === r.id && dropdowns.inlineCategoryLevel2 }">
                    <div v-if="inlineCategoryUnlocked && r.canEdit !== false" :ref="el => inlineCategoryRowId === r.id && setFilterRef('inlineCategoryLevel2', el)" class="relative" @click.stop @mousedown.stop>
                      <button type="button" class="crm-filter-trigger h-7 w-full px-2 text-xs" :class="{ 'is-active': inlineCategoryRowId === r.id, 'is-open': inlineCategoryRowId === r.id && dropdowns.inlineCategoryLevel2 }"
                        :aria-label="`编辑${customerDisplayName(r)}的二级分类`" :aria-expanded="inlineCategoryRowId === r.id && Boolean(dropdowns.inlineCategoryLevel2)" @click="openInlineCategory(r, 'inlineCategoryLevel2', $event)">
                        <span class="crm-filter-value">{{ inlineCategoryLabel(r, 2) }}</span><ChevronDown class="h-3.5 w-3.5 shrink-0 text-gray-400" />
                      </button>
                      <CrmInlineFilterMenu v-if="inlineCategoryRowId === r.id && dropdowns.inlineCategoryLevel2" class="crm-inline-category-editor" :class="{ 'is-options-above': inlineCategoryOptionsAbove }" menu-id="inline-category-level2-options" label="二级分类" search-label="搜索二级分类" placeholder="搜索二级分类"
                        v-model:query="filterSearchTerms.inlineCategoryLevel2" :options="filteredFilterOptions('inlineCategoryLevel2', inlineCategoryLevel2Options)" :active-index="filterActiveIndex.inlineCategoryLevel2 || 0" :selected-value="inlineCategoryDraft.level2Id"
                        @keydown="onFilterSearchKeydown($event, 'inlineCategoryLevel2')" @select="selectFilter('inlineCategoryLevel2', $event)" />
                    </div>
                    <span v-else>{{ r.categoryLevel2 || '-' }}</span>
                  </td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-600"><div class="crm-scroll-x mx-auto" style="--crm-scroll-width: 8rem" :title="customerDepartmentLabel(r)"><span class="crm-scroll-x__inner">{{ customerDepartmentLabel(r) }}</span></div></td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-600">{{ customerOwnerLabel(r) }}</td>
                  <td class="px-2.5 py-2 text-center text-gray-600"><div class="crm-line-clamp-3 leading-5" :title="customerParticipants(r).join('、')">{{ customerParticipants(r).join('、') || '-' }}</div></td>
                  <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-500"><div class="crm-scroll-x" style="--crm-scroll-width: 9rem" :title="r.lastActivity || '-'"><span class="crm-scroll-x__inner">{{ r.lastActivity || '-' }}</span></div></td>
                  <td v-if="!recycleMode" class="sticky right-0 z-20 border-l border-gray-100 bg-white px-2 py-2 text-center shadow-[-4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" @click.stop @mousedown.stop>
                    <button type="button" class="h-7 rounded px-2 text-xs font-semibold transition-colors disabled:cursor-not-allowed"
                      :class="inlineCategoryUnlocked && inlineCategoryRowId === r.id && inlineCategoryDirty ? 'bg-blue-600 text-white hover:bg-blue-700' : 'bg-gray-100 text-gray-400'"
                      :disabled="!inlineCategoryUnlocked || inlineCategoryRowId !== r.id || !inlineCategoryDirty || inlineCategorySaving || r.canEdit === false"
                      :aria-label="`保存${customerDisplayName(r)}的分类`" @click="saveInlineCategoryRow(r)">{{ inlineCategorySaving && inlineCategoryRowId === r.id ? '保存中' : '保存' }}</button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="relative flex shrink-0 items-center justify-center rounded-b-xl border-t border-gray-100 bg-white px-4 py-2">
            <div class="absolute left-4 hidden text-xs text-gray-500 sm:block">共 <span class="font-medium text-gray-700">{{ listTotalCount }}</span> 条 · 每页 {{ pageSize }} 条</div>
            <div class="flex items-center gap-1 rounded-md border border-gray-100 bg-gray-50 p-0.5">
              <button class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="listPage <= 1" @click="requestCustomerListPage(Math.max(1, listPage - 1))">上一页</button>
              <template v-for="(p, i) in pageNumbers(listTotalPages, listPage)" :key="`${p}-${i}`">
                <span v-if="p === '...'" class="px-1.5 py-1 text-xs text-gray-400">...</span>
                <button v-else class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all" :class="p === listPage ? 'bg-white text-blue-600 shadow-sm ring-1 ring-gray-200/50' : 'text-gray-600 hover:bg-white hover:text-blue-600'" @click="requestCustomerListPage(p)">{{ p }}</button>
              </template>
              <button class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="listPage >= listTotalPages" @click="requestCustomerListPage(Math.min(listTotalPages, listPage + 1))">下一页</button>
            </div>
          </div>
        </div>
      </div>
    </template>
  </div>

  <CrmCustomerMapOpportunity v-if="isCustomerMapPage && mapOpportunityDetail" :opportunity="mapOpportunityDetail" @close="mapOpportunityDetail = null" />

  <Teleport to="body">
    <div v-if="bulkTransferOpen" class="fixed inset-0 z-[70] flex items-center justify-center bg-black/35 px-4" v-backdrop-dismiss="closeBulkTransferDialog">
      <div class="w-full max-w-[440px] rounded-lg border border-gray-200 bg-white shadow-xl" @click.stop>
        <div class="flex items-center justify-between border-b border-gray-100 px-5 py-4">
          <div>
            <h3 class="text-sm font-semibold text-gray-900">批量移交客户</h3>
            <p class="mt-1 text-xs text-gray-500">当前筛选结果共 {{ currentBulkTransferCount }} 个客户</p>
          </div>
          <button class="rounded-md p-1.5 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-600" @click="closeBulkTransferDialog">
            <X class="h-4.5 w-4.5" />
          </button>
        </div>

        <div class="space-y-4 px-5 py-4">
          <div>
            <label class="mb-1.5 block text-xs font-medium text-gray-500">接收业务员</label>
            <div :ref="el => setFilterRef('bulkTransferOwner', el)" class="relative">
              <button
                type="button"
                class="crm-filter-trigger h-9 w-full px-3 text-sm"
                :class="{ 'is-active': bulkTransferTarget.owner, 'is-open': dropdowns.bulkTransferOwner }"
                @click="toggleFilter('bulkTransferOwner')"
              >
                <span class="crm-filter-value">{{ bulkTransferTarget.owner || '请选择业务员' }}</span>
                <ChevronDown class="h-3.5 w-3.5 shrink-0 text-gray-400" />
              </button>
              <div v-if="dropdowns.bulkTransferOwner" class="crm-filter-menu z-[90] w-full">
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

          <div class="rounded-md border border-gray-200 bg-gray-50 px-3 py-2.5">
            <div class="flex items-center justify-between gap-3 text-xs">
              <span class="shrink-0 text-gray-500">当前 CRM 部门</span>
              <span class="min-w-0 truncate text-right font-semibold text-gray-700" :title="bulkTransferTarget.department || '-'">{{ bulkTransferTarget.department || '-' }}</span>
            </div>
          </div>

          <div class="rounded-md border border-gray-200 bg-gray-50 px-3 py-2.5">
            <div class="flex items-center justify-between gap-3 text-xs">
              <span class="text-gray-500">移交客户数</span>
              <span class="font-semibold text-blue-600">{{ currentBulkTransferCount }}</span>
            </div>
          </div>

          <p v-if="bulkTransferError" class="rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600">{{ bulkTransferError }}</p>
        </div>

        <div class="flex justify-end gap-2 border-t border-gray-100 px-5 py-3">
          <button class="rounded-md border border-gray-200 bg-white px-4 py-2 text-sm font-medium text-gray-600 hover:bg-gray-50" :disabled="bulkTransferSubmitting" @click="closeBulkTransferDialog">取消</button>
          <button class="rounded-md bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60" :disabled="bulkTransferSubmitting || !currentBulkTransferCount" @click="requestBulkTransferConfirm">下一步</button>
        </div>
      </div>

      <div v-if="bulkTransferConfirmOpen" class="absolute inset-0 z-[80] flex items-center justify-center bg-black/25 px-4" v-backdrop-dismiss="() => { bulkTransferConfirmOpen = false }">
        <div class="w-full max-w-[380px] rounded-lg border border-gray-200 bg-white p-5 shadow-xl" @click.stop>
          <h4 class="text-sm font-semibold text-gray-900">确认批量移交？</h4>
          <p class="mt-2 text-xs leading-5 text-gray-500">
            将当前筛选结果中的 {{ currentBulkTransferCount }} 个客户移交给 {{ bulkTransferTarget.owner }}，所属部门按接收业务员当前 CRM 部门显示。
          </p>
          <p class="mt-2 text-xs leading-5 text-red-500">此操作会直接修改后端客户负责人，请确认筛选条件无误。</p>
          <div class="mt-5 flex justify-end gap-2">
            <button class="rounded-md border border-gray-200 bg-white px-4 py-2 text-sm font-medium text-gray-600 hover:bg-gray-50" :disabled="bulkTransferSubmitting" @click="bulkTransferConfirmOpen = false">返回修改</button>
            <button class="rounded-md bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-60" :disabled="bulkTransferSubmitting" @click="confirmBulkTransfer">
              {{ bulkTransferSubmitting ? '移交中...' : '确认移交' }}
            </button>
          </div>
        </div>
      </div>
    </div>
  </Teleport>

  <Teleport to="body">
    <div v-if="selectedCustomer" class="fixed inset-0 flex justify-end" :class="drawerOnly ? 'z-[100]' : 'z-50'" :inert="businessLockActive || customerSaving ? true : undefined" :aria-busy="customerSaving">
      <div class="absolute inset-0 bg-black/30" v-backdrop-dismiss="requestCloseDetail" />
      <div ref="customerDialogRef" role="dialog" aria-modal="true" :aria-label="`客户详情：${customerDisplayName(selectedCustomer) || '新增客户'}`" tabindex="-1" :inert="nestedOpportunityOpen || relationCustomerCreateRequest || visitDetail || customerHistoryOpen ? true : undefined" class="crm-drawer-slide-in relative flex h-full w-full max-w-[50vw] flex-col bg-white shadow-xl" @click.stop @keydown="handleCustomerDetailKeydown">
        <div class="z-20 flex shrink-0 items-center justify-between border-b border-gray-200 px-5 py-4">
          <div class="flex min-w-0 items-center gap-3 pr-2">
            <div class="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-gray-200 bg-gray-50">
              <Building class="h-4.5 w-4.5 text-gray-700" />
            </div>
            <div class="min-w-0">
              <h3 class="truncate text-sm font-semibold text-gray-900" :title="customerDisplayName(selectedCustomer) || '新增客户'">{{ customerDisplayName(selectedCustomer) || '新增客户' }}</h3>
            </div>
            <CrmInfoCompleteness v-if="totalCompleteness" label="客户" caption="客户完善度" :value="totalCompleteness" description="按已填写项数合计，不含附件；联系人3人×4项，客户关系2条×6项" />
          </div>
          <div class="flex shrink-0 items-center gap-2">
            <div v-if="!isCreatingCustomer && !recycleMode && !editing && !customerPortraitRef?.editing && !customerCompanyRatingRef?.editable" ref="customerMoreRef" class="relative">
              <button ref="customerMoreTriggerRef" type="button" aria-haspopup="menu" :aria-expanded="customerMoreOpen" aria-controls="customer-more-menu" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2.5 text-xs font-medium text-slate-600 hover:bg-slate-100" @click="toggleCustomerMoreMenu">
                <MoreHorizontal class="h-4 w-4" aria-hidden="true" />更多
              </button>
              <div v-if="customerMoreOpen" id="customer-more-menu" role="menu" aria-label="客户更多操作" class="absolute right-0 top-full z-30 mt-1 w-36 rounded-md border border-slate-200 bg-white p-1 shadow-lg" @keydown.esc.stop.prevent="closeCustomerMoreMenu(true)">
                <button type="button" role="menuitem" class="flex h-9 w-full items-center gap-2 rounded px-2.5 text-left text-xs text-slate-700 hover:bg-slate-50" @click="openCustomerHistoryFromMenu"><History class="h-4 w-4" aria-hidden="true" />历史记录</button>
                <button v-if="customerCanEdit" type="button" role="menuitem" class="flex h-9 w-full items-center gap-2 rounded px-2.5 text-left text-xs text-red-600 hover:bg-red-50" @click="deleteCustomerFromMenu"><Trash2 class="h-4 w-4" aria-hidden="true" />删除</button>
              </div>
            </div>
            <button type="button" aria-label="关闭客户详情" class="rounded-md p-1.5 transition-colors hover:bg-gray-100 disabled:cursor-not-allowed disabled:opacity-50" :disabled="customerSaving" @click="requestCloseDetail">
              <X class="h-4.5 w-4.5 text-gray-400" />
            </button>
          </div>
        </div>

        <div class="z-10 shrink-0 border-b border-slate-200 bg-white px-5 py-2">
          <div class="flex items-center gap-2 overflow-x-auto" role="group" aria-label="客户详情页面">
            <button
              v-for="tab in customerDetailTabs"
              :key="tab.key"
              type="button"
              class="inline-flex h-8 shrink-0 items-center gap-2 rounded-md px-3 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40"
              :class="drawerTab === tab.key || (tab.key === 'basic' && isBasicSectionTab(drawerTab)) ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'"
              :aria-pressed="drawerTab === tab.key || (tab.key === 'basic' && isBasicSectionTab(drawerTab))"
              :disabled="(editing || isCreatingCustomer) && !isCustomerFormTab(tab.key)"
              :title="editing && !isCustomerFormTab(tab.key) ? '请先保存或取消客户信息编辑' : undefined"
              @focus="$event.currentTarget.scrollIntoView({ block: 'nearest', inline: 'nearest' })"
              @click="setDrawerTab(tab.key)"
            >
              <component :is="tab.icon" class="h-3.5 w-3.5" />{{ tab.label }}
            </button>
          </div>
        </div>

        <div ref="customerDetailBodyRef" class="customer-detail-body flex flex-1 flex-col bg-[#F6F7F9] px-6 pb-6 pt-3" :class="drawerTab === 'visits' || drawerTab === 'opportunities' ? 'overflow-hidden' : 'overflow-y-auto'" style="scrollbar-width:none">
          <div v-show="isBasicSectionTab(drawerTab)" data-basic-section="basic" class="flex shrink-0 flex-col">
            <section aria-label="业务归属" class="rounded-lg border border-slate-200 bg-white p-4">
              <div class="grid grid-cols-[minmax(0,1fr)_minmax(0,2fr)] gap-3">
                <div data-customer-field="owner" class="min-w-0 border-b px-2 py-2.5" :class="customerFieldErrors.has('owner') ? 'border-red-300 text-red-600' : 'border-slate-100'">
                  <div class="mb-2 flex items-center gap-2" :class="customerFieldErrors.has('owner') ? 'text-red-500' : 'text-slate-500'">
                    <Users class="h-4 w-4" />
                    <span class="text-xs font-medium">业务员</span>
                  </div>
                  <div v-if="editing && canEditSelectedCustomerOwner" :ref="el => setFilterRef('formOwner', el)" class="relative min-w-0 w-full">
                    <button v-if="form.owner" type="button" aria-label="清空业务员" class="crm-filter-clear absolute right-6 top-1/2 z-10 -translate-y-1/2" @click.stop="clearFilter('formOwner')">×</button>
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
                  <div v-else class="min-h-[34px] min-w-0 truncate text-[15px] font-semibold leading-[34px] text-gray-800" :title="customerOwnerLabel(selectedCustomer)">{{ customerOwnerLabel(selectedCustomer) }}</div>
                </div>
                <div class="min-w-0 border-b border-slate-100 px-2 py-2.5">
                  <div class="mb-2 flex items-center gap-2 text-slate-500">
                    <Users class="h-4 w-4" />
                    <span class="text-xs font-medium">参与人员</span>
                  </div>
                  <div v-if="editing" ref="participantPickerRef" data-participant-picker class="relative">
                    <div class="flex min-h-[34px] flex-wrap items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2 py-1.5">
                      <span
                        v-for="name in form.participants || []"
                        :key="name"
                        class="inline-flex items-center gap-1 rounded-md border border-blue-100 bg-blue-50 px-2 py-0.5 text-xs font-medium text-blue-700"
                      >
                        {{ name }}
                        <button v-if="name !== form.owner" type="button" :aria-label="'移除参与人员' + name" class="rounded-sm px-0.5 text-blue-400 hover:bg-blue-100 hover:text-blue-700" @click.stop="removeParticipant(name)">×</button>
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
                  <div v-else class="flex min-h-[34px] flex-wrap items-center gap-1.5">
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
            </section>

            <CrmCollapsibleSection ref="customerBasicSectionRef" title="基础信息" :item-count="7" heading-level="4" marker class="rounded-lg border border-slate-200 bg-white p-5">
              <template #actions>
                <span v-if="!editing" data-testid="customer-type-badge" class="rounded-full border px-2.5 py-1 text-xs font-medium" :class="selectedCustomer.registryProfile?.source === 'manual' ? 'border-orange-200 bg-orange-50 text-orange-700' : selectedCustomer.registryProfile?.source === 'registry' ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-slate-200 bg-slate-50 text-slate-600'">{{ customerRegistrySourceLabel(selectedCustomer) }}</span>
                <CrmCustomerBusinessLock v-if="!isCreatingCustomer" :customer="selectedCustomer" :editing="editing" :creating="isCreatingCustomer" :saving="customerSaving" :prepare-change="prepareBusinessLockChange" @active="setBusinessLockActive" @updated="applyBusinessLock" />
              </template>
              <CrmCustomerBasicFields
                :selected-customer="selectedCustomer" :form="form" :editing="editing" :is-creating-customer="isCreatingCustomer"
                :customer-field-errors="customerFieldErrors" :name-hints-visible="customerNameDuplicateSuggestions.length > 0"
                :customer-category-level1-options="customerCategoryLevel1Options" :customer-category-level2-options="customerCategoryLevel2Options"
                @category-level1="selectCustomerCategoryLevel1" @category-level2="selectCustomerCategoryLevel2"
              >
                <template #name-hints>
                    <div v-if="editing && customerNameDuplicateSuggestions.length" class="customer-duplicate-hints col-span-2 min-w-0 rounded-md border border-amber-200 bg-amber-50/90 p-2">
                      <div class="mb-1 flex items-center justify-between text-[11px] text-amber-700">
                        <span>{{ hasExactCustomerNameDuplicate ? '客户名称已存在' : '相近客户，避免重复添加' }}</span>
                      </div>
                      <div class="space-y-1">
                        <div
                          v-for="item in customerNameDuplicateSuggestions"
                          :key="item.customer.id"
                          class="flex w-full items-center justify-between gap-2 rounded px-2 py-1 text-left text-xs"
                        >
                          <span class="min-w-0 flex-1 truncate text-gray-800">{{ customerDisplayName(item.customer) }}</span>
                          <span class="shrink-0 text-gray-400">{{ item.customer.owner || '-' }} · {{ customerDepartmentLabel(item.customer) || '-' }}</span>
                          <span v-if="item.exact" class="shrink-0 rounded bg-red-100 px-1.5 py-0.5 text-[10px] text-red-600">重复</span>
                        </div>
                      </div>
                    </div>
                </template>
              </CrmCustomerBasicFields>
              <CrmCollapsibleSection ref="customerContactsSectionRef" data-customer-field="contacts" title="联系人" :icon="Users" :item-count="editing ? contactDraftRows.length : getContacts(selectedCustomer.id).length" item-unit="条" :default-expanded="false" inline-count framed class="customer-contact-section">
              <template #actions><CrmInfoCompleteness label="联系人" :value="contactsCompleteness" description="3人×4项：姓名、联系方式（手机或微信任填一项）、职位、备注；逐项计数，最多100%" /></template>
              <div class="crm-data-scroll cursor-grab overflow-auto rounded-lg border border-slate-200 active:cursor-grabbing" style="scrollbar-width:none" @mousedown="startTableDrag" @mousemove="moveTableDrag" @mouseup="endTableDrag" @mouseleave="endTableDrag">
                <table aria-label="联系人" class="w-full table-fixed border-separate border-spacing-0 select-none text-sm" :class="editing ? 'min-w-[960px]' : 'min-w-[840px]'">
                  <colgroup>
                    <col style="width:160px;min-width:160px" />
                    <col style="width:180px;min-width:180px" />
                    <col style="width:180px;min-width:180px" />
                    <col style="width:140px;min-width:140px" />
                    <col style="width:180px;min-width:180px" />
                    <col v-if="editing" style="width:120px;min-width:120px" />
                  </colgroup>
                  <thead>
                    <tr class="bg-gray-50 text-xs text-gray-500">
                      <th class="sticky left-0 z-40 border-b border-r border-gray-200 bg-gray-50 px-4 py-3 text-left font-medium shadow-[4px_0_12px_-5px_rgba(15,23,42,0.14)]">联系人姓名</th>
                      <th class="border-b border-r border-gray-200 bg-gray-50 px-4 py-3 text-left font-medium">手机</th>
                      <th class="border-b border-r border-gray-200 bg-gray-50 px-4 py-3 text-left font-medium">微信</th>
                      <th class="border-b border-r border-gray-200 bg-gray-50 px-4 py-3 text-left font-medium">职位</th>
                      <th class="border-b border-r border-gray-200 bg-gray-50 px-4 py-3 text-left font-medium">备注</th>
                      <th v-if="editing" class="sticky right-0 z-40 border-b border-l border-gray-200 bg-gray-50 px-4 py-3 text-center font-medium shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.14)]">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="ct in editing ? contactDraftRows : getContacts(selectedCustomer.id)" :key="ct.id" class="group text-gray-800 transition-colors hover:bg-blue-50/30">
                      <td class="sticky left-0 z-30 border-b border-r border-gray-200 bg-white px-4 py-2.5 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                        <input v-if="editing" v-model="ct.name" :aria-label="`联系人姓名 ${ct.id}`" placeholder="姓名" maxlength="128" class="w-full rounded-md border border-blue-200 bg-white px-2.5 py-1.5 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                        <span v-else class="font-medium"><span class="crm-scroll-x" style="--crm-scroll-width: 7rem" :title="ct.name"><span class="crm-scroll-x__inner">{{ ct.name }}</span></span></span>
                      </td>
                      <td class="border-b border-r border-gray-200 bg-white px-4 py-2.5 transition-colors group-hover:bg-blue-50">
                        <input v-if="editing" v-model="ct.phone" :aria-label="`联系人手机 ${ct.id}`" placeholder="手机号" maxlength="64" class="w-full rounded-md border border-blue-200 bg-white px-2.5 py-1.5 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                        <span v-else class="flex items-center gap-1.5 text-gray-600"><Phone class="h-3.5 w-3.5 text-gray-400" />{{ ct.phone }}</span>
                      </td>
                      <td class="border-b border-r border-gray-200 bg-white px-4 py-2.5 transition-colors group-hover:bg-blue-50">
                        <input v-if="editing" v-model="ct.wechat" :aria-label="`联系人微信 ${ct.id}`" placeholder="微信号" maxlength="128" class="w-full rounded-md border border-blue-200 bg-white px-2.5 py-1.5 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                        <span v-else class="text-gray-600"><span class="crm-scroll-x" style="--crm-scroll-width: 8rem" :title="ct.wechat"><span class="crm-scroll-x__inner">{{ ct.wechat }}</span></span></span>
                      </td>
                      <td class="border-b border-r border-gray-200 bg-white px-4 py-2.5 transition-colors group-hover:bg-blue-50">
                        <input v-if="editing" v-model="ct.position" :aria-label="`联系人职位 ${ct.id}`" placeholder="职位" maxlength="128" class="w-full rounded-md border border-blue-200 bg-white px-2.5 py-1.5 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                        <span v-else class="inline-flex items-center rounded-md bg-gray-50 px-2 py-0.5 text-xs text-gray-600"><span class="crm-scroll-x" style="--crm-scroll-width: 7rem" :title="ct.position"><span class="crm-scroll-x__inner">{{ ct.position }}</span></span></span>
                      </td>
                      <td class="border-b border-r border-gray-200 bg-white px-4 py-2.5 transition-colors group-hover:bg-blue-50">
                        <input v-if="editing" v-model="ct.remark" :aria-label="`联系人备注 ${ct.id}`" maxlength="255" placeholder="备注" class="w-full rounded-md border border-blue-200 bg-white px-2.5 py-1.5 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" />
                        <span v-else class="block truncate text-gray-600" :title="ct.remark || ''">{{ ct.remark || '-' }}</span>
                      </td>
                      <td v-if="editing" class="sticky right-0 z-30 border-b border-l border-gray-200 bg-white px-3 py-2.5 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                        <div v-if="contactDeleteConfirmId === ct.id" class="flex items-center justify-center gap-2 text-xs">
                          <button type="button" class="whitespace-nowrap font-medium text-red-600 hover:text-red-700" @click="confirmRemoveContactDraft">确认删除</button>
                          <button type="button" class="font-medium text-slate-500 hover:text-slate-700" @click="contactDeleteConfirmId = ''">取消</button>
                        </div>
                        <button v-else type="button" :aria-label="`删除联系人 ${ct.name || '空白行'}`" class="mx-auto flex h-7 w-7 items-center justify-center rounded-md text-red-500 hover:bg-red-50" @click="contactDeleteConfirmId = ct.id"><Trash2 class="h-3.5 w-3.5" /></button>
                      </td>
                    </tr>
                    <tr v-if="editing">
                      <td colspan="6" class="p-0">
                        <button type="button" class="flex min-h-10 w-full items-center justify-center gap-2 bg-slate-50 text-sm font-medium text-blue-600 transition-colors hover:bg-blue-50 active:bg-blue-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-blue-600" aria-label="新增联系人" @click="addContactDraftRow"><Plus class="h-3.5 w-3.5" aria-hidden="true" />新增</button>
                      </td>
                    </tr>
                    <tr v-else-if="!getContacts(selectedCustomer.id).length"><td colspan="5" class="px-4 py-5 text-center text-sm text-slate-400">暂无联系人</td></tr>
                  </tbody>
                </table>
              </div>
              </CrmCollapsibleSection>
              <CrmCustomerPortrait
                v-if="!isCreatingCustomer && !recycleMode"
                ref="customerPortraitRef"
                show-completeness
                :customer-id="selectedCustomer.id"
                :active="true"
                :contacts="portraitContacts"
                :edit-mode="editing"
                @create-customer="requestCreateRelationCustomer"
              />
            </CrmCollapsibleSection>
          </div>

          <div v-if="!isCreatingCustomer && !recycleMode" v-show="isBasicSectionTab(drawerTab) && showDealerCustomerInfo" data-basic-section="rating" class="shrink-0">
            <CrmCustomerCompanyRating
              ref="customerCompanyRatingRef"
              show-completeness
              :customer-id="String(selectedCustomer.id)"
              customer-mode
              :customer-edit-mode="editing"
              :products="ratingProductSeries"
              @saved="refreshPortraitAfterRatingSave"
            />
          </div>

          <template v-if="drawerTab === 'visits'">
            <div class="relative flex min-h-0 flex-1 flex-col">
              <CrmVisitTable
                :visits="visitList"
                :customers="customerRecords"
                :salespeople="salespeople"
                :department-order="crmEnabledDepartmentOrder"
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
              <CrmOpportunityFunnel ref="nestedOpportunityComponentRef" sub-page="crm-opportunity-overview" :customer-id="selectedCustomer.id" @detail-open-change="nestedOpportunityOpen = $event" />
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
        <div v-if="customerCanEdit && (recycleMode || isBasicSectionTab(drawerTab) || editing)" class="flex shrink-0 justify-center border-t border-gray-200 bg-white px-5 py-3">
          <div v-if="recycleMode" class="flex items-center justify-center gap-3">
            <button v-if="selectedCustomer?.id" class="flex items-center gap-1.5 rounded-md border border-gray-200 px-5 py-2 text-sm text-gray-600 transition-colors hover:bg-gray-50 hover:text-gray-800" @click="customerHistoryOpen = true">
              <History class="h-3.5 w-3.5" />历史记录
            </button>
            <button class="flex items-center gap-1.5 rounded-md bg-blue-600 px-8 py-2 text-sm text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300" :disabled="restoringCustomerId === selectedCustomer.id" @click="restoreDeletedCustomer(selectedCustomer)">
              <RotateCcw class="h-4 w-4" />{{ restoringCustomerId === selectedCustomer.id ? '恢复中...' : '恢复' }}
            </button>
          </div>
          <div v-else-if="!editing" class="flex items-center justify-center gap-3">
            <button class="flex items-center gap-1.5 rounded-md border border-blue-200 px-6 py-2 text-sm text-blue-600 transition-colors hover:bg-blue-50 hover:text-blue-700" @click="startEdit">
              <Pencil class="h-3.5 w-3.5" />编辑
            </button>
          </div>
          <div v-else class="flex justify-center gap-3">
            <button class="flex items-center gap-1.5 rounded-md bg-blue-600 px-6 py-2 text-sm text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50" :disabled="customerSaving" @click="saveEdit">
              <Save class="h-4 w-4" />{{ customerSaving ? '保存中...' : '保存' }}
            </button>
            <button class="flex items-center gap-1.5 rounded-md bg-gray-100 px-6 py-2 text-sm text-gray-600 transition-colors hover:bg-gray-200 disabled:cursor-not-allowed disabled:opacity-50" :disabled="customerSaving" @click="cancelEdit">
              <XCircle class="h-4 w-4" />取消
            </button>
          </div>
        </div>
      </div>

      <div v-if="customerDeleteConfirmOpen" class="absolute inset-0 z-[120] flex items-center justify-center bg-black/20" v-backdrop-dismiss="() => { customerDeleteConfirmOpen = false }">
        <div class="w-[340px] rounded-lg border border-gray-200 bg-white p-5 shadow-xl" @click.stop>
          <div class="text-sm font-semibold text-gray-900">确认删除客户？</div>
          <p class="mt-2 text-xs leading-5 text-gray-500">客户将移入回收站，不再在客户管理页面显示。</p>
          <div class="mt-5 flex justify-end gap-2">
            <button class="rounded-md border border-gray-200 bg-white px-4 py-1.5 text-sm text-gray-600 hover:bg-gray-50" :disabled="deletingCustomer" @click="customerDeleteConfirmOpen = false">取消</button>
            <button class="rounded-md bg-red-600 px-4 py-1.5 text-sm text-white hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-60" :disabled="deletingCustomer" @click="confirmDeleteCustomer">
              {{ deletingCustomer ? '删除中...' : '确认删除' }}
            </button>
          </div>
        </div>
      </div>

      <div v-if="closeConfirmOpen" class="absolute inset-0 z-[120] flex items-center justify-center bg-black/20" v-backdrop-dismiss="cancelCloseDetail">
        <div class="w-[400px] rounded-lg border border-gray-200 bg-white p-5 shadow-xl" @click.stop>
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

  <CrmRelationCustomerCreator
    v-if="relationCustomerCreateRequest"
    ref="relationCustomerComponentRef"
    drawer-only
    sub-page="crm-customer-list"
    :create-request="relationCustomerCreateRequest"
    :external-customers="customerRecords"
    @customer-created="handleRelationCustomerCreated"
    @close="relationCustomerCreateRequest = null"
  />

  <CrmVisitDetailDrawer
    v-if="visitDetail"
    ref="visitDetailComponentRef"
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
    v-if="customerHistoryOpen"
    :open="customerHistoryOpen"
    module="customer"
    :target-id="selectedCustomer?.id || ''"
    :title="selectedCustomer?.name || '客户记录'"
    @close="customerHistoryOpen = false"
  />

</template>

<style>
.crm-channel-heading { display:flex; flex:none; align-items:center; gap:8px; min-height:38px; overflow-x:auto; padding:6px 12px; border-bottom:1px solid #e2e8f0; background:#f8fafc; color:#334155; font-size:13px; font-weight:600; white-space:nowrap; }
.crm-channel-stage-option, .crm-channel-opportunity-row { display:grid; grid-template-columns:minmax(0,1fr) auto; align-items:center; gap:8px; width:100%; padding:8px 12px; border-bottom:1px solid #f1f5f9; color:#334155; text-align:left; }
.crm-channel-stage-option { grid-template-columns:15px minmax(max-content,1fr) max-content max-content; gap:6px; min-width:max-content; min-height:36px; padding:6px 8px; font-size:13px; white-space:nowrap; cursor:pointer; }
.crm-channel-stage-option input { appearance:auto; width:15px; height:15px; margin:0; accent-color:#2563eb; cursor:pointer; }
.crm-channel-stage-option:hover, .crm-channel-opportunity-row:hover { background:#f8fafc; }
.crm-channel-stage-option.is-selected { box-shadow:inset 2px 0 #2563eb; background:#eff6ff; color:#1d4ed8; font-weight:600; }
.crm-channel-stage-option:focus-within, .crm-channel-opportunity-row:focus-visible { outline:2px solid #2563eb; outline-offset:-2px; }
.crm-channel-money { font-size:12px; font-variant-numeric:tabular-nums; white-space:nowrap; }
.crm-map-category-panel:has(.crm-map-employee-candidates) { z-index:60; }
#crm-map-category-content > .crm-map-controls:not(.crm-map-employee-filter) { gap:6px; padding:6px 8px; }
.crm-visit-share-percent { flex:none; color:#0f766e; font-size:11px; font-weight:600; white-space:nowrap; font-variant-numeric:tabular-nums; }
.crm-visit-share-summary { padding:6px 8px; border:1px solid #e2e8f0; border-top:0; border-radius:0 0 4px 4px; background:white; color:#64748b; font-size:11px; }
.customer-detail-body { --customer-card-gap: 8px; gap: var(--customer-card-gap); }
.customer-detail-body > [data-basic-section="basic"] { gap: var(--customer-card-gap); }
.customer-detail-body .customer-contact-section { margin-top: var(--customer-card-gap); }
.customer-detail-body [data-basic-section] .customer-portrait { border-top: 0; padding-top: 0; }
.customer-list-panel .customer-list-table .crm-filter-menu.crm-inline-filter-menu {
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  overflow: visible;
}
.customer-list-panel .customer-list-table .crm-inline-filter-menu .crm-filter-search {
  border-color: #60a5fa;
  border-radius: 6px;
}
.customer-list-panel .customer-list-table .crm-inline-filter-options > .crm-filter-option {
  border-radius: 0;
}
.customer-list-panel .crm-inline-category-editor .crm-inline-filter-options {
  max-height: 210px;
  overflow-y: auto;
}
.customer-list-panel .crm-inline-category-editor.is-options-above .crm-inline-filter-options {
  position: absolute;
  right: 0;
  bottom: calc(100% + 5px);
  left: 0;
}
/* Camera transforms can bring geography outside the original chart rectangle
   back into view. Only the outer map viewport should crop these vector layers. */
.crm-national-flight-layer .echarts > div:first-child,
.crm-national-flight-layer .echarts > div:first-child > svg,
.crm-city-flight-layer .echarts > div:first-child,
.crm-city-flight-layer .echarts > div:first-child > svg { overflow: visible !important; }
/* Reserve only the visible panels or their compact reopen rails. */
.crm-map-workspace { --crm-map-panel-width: 300px; --crm-map-category-width: clamp(200px, 18vw, 300px); --crm-map-rail-width: 32px; --crm-map-list-space: var(--crm-map-panel-width); --crm-map-category-space: var(--crm-map-category-width); }
.crm-map-workspace.is-category-collapsed { --crm-map-category-space: var(--crm-map-rail-width); }
.crm-map-workspace.is-ranking-collapsed { --crm-map-list-space: var(--crm-map-rail-width); }
.crm-map-workspace .crm-map-viewport { right: calc(var(--crm-map-list-space) + var(--crm-map-category-space)); }
.crm-map-metrics { right: calc(var(--crm-map-list-space) + var(--crm-map-category-space) + 12px); }
.crm-map-metrics:disabled label { cursor: default; opacity: .6; }
.crm-map-ranking-columns, .crm-map-province-row { grid-template-columns: 32px minmax(0, 1fr) var(--crm-map-value-width, 72px); }
.crm-map-category-panel { right: var(--crm-map-list-space); width: var(--crm-map-category-space); }
.crm-map-customer-panel { width: var(--crm-map-list-space); }
.is-panel-resizing,.is-panel-resizing * { cursor:col-resize !important; user-select:none !important; }
.crm-map-panel-toggle { position: absolute; z-index: 50; top: calc(50% - 24px); left: -12px; display: flex; width: 24px; height: 48px; align-items: center; justify-content: center; border: 1px solid #e2e8f0; border-radius: 6px; background: #fff; color: #64748b; box-shadow: 0 1px 3px rgb(15 23 42 / .08); }
.crm-map-panel-toggle:hover { background: #f8fafc; color: #2563eb; }
.crm-map-panel-toggle:focus-visible { outline: 2px solid #2563eb; outline-offset: -2px; }
.crm-map-panel-toggle:disabled { cursor: default; opacity: .5; }
.crm-map-panel-toggle.is-collapsed { inset: 0; width: 100%; height: 100%; flex-direction: column; gap: 10px; border: 0; border-radius: 0; box-shadow: none; }
.crm-map-panel-rail-label { display: flex; flex-direction: column; gap: 2px; font-size: 12px; line-height: 16px; }
.crm-map-controls .crm-filter-trigger { display: flex; height: 100%; border: 1px solid #e2e8f0; border-radius: 6px; }
.crm-map-controls .crm-filter-value { white-space: nowrap; line-height: 1.5; }
.crm-map-controls .crm-map-category-trigger { gap: 8px; }
.crm-map-category-trigger .crm-filter-value { flex: 1; text-align: left; text-align-last: left; }
.crm-map-category-count { flex-shrink: 0; margin-left: auto; text-align: right; font-variant-numeric: tabular-nums; }
.crm-map-province-row + .crm-map-province-row { border-top: 1px solid #f1f5f9; }
.crm-map-subcategories, .crm-map-province-ranking, .crm-map-customer-list .crm-data-scroll { scrollbar-width: thin !important; }
.crm-map-customer-list .crm-data-scroll > .crm-map-customer-table { min-width: 510px; }
.crm-map-customer-table .crm-map-customer-number-column { width: 32px; }
.crm-map-customer-table .crm-map-customer-owner-column { width: 66px; }
.crm-map-customer-table .crm-map-customer-amount-column { width: 126px; }
.crm-map-customer-table .crm-map-customer-visits-column { width: 108px; }
.crm-map-customer-amounts { display:flex; flex-wrap:wrap; align-items:center; gap:4px; min-width:0; margin:0; padding:0; border:0; }
.crm-map-customer-amount { display:flex; align-items:center; gap:4px; padding:4px 6px; border:1px solid #e2e8f0; border-radius:5px; white-space:nowrap; color:#475569; font-size:11px; cursor:pointer; }
.crm-map-customer-amount input { width:12px; height:12px; margin:0; accent-color:#2563eb; }
.crm-map-customer-amount.is-selected { background:#eff6ff; border-color:#bfdbfe; color:#1d4ed8; }
.crm-map-location-cell { display:flex; align-items:center; }
.crm-map-location-cell > button:first-child { min-width:0; }
.crm-map-location-action { display:inline-flex; flex:none; align-items:center; gap:2px; margin-left:3px; padding:1px 4px; border-radius:4px; color:var(--mj-danger,#b91c1c); white-space:nowrap; }
.crm-map-location-action:hover { background:#fef2f2; }
.crm-map-location-action.is-missing,.crm-map-location-status { color:#8b561b; font-size:11px; white-space:nowrap; }
.crm-map-location-status { margin-left:4px; }
.crm-map-customer-table td { overflow-wrap: anywhere; font-size: 12px; }
.crm-map-customer-table td:last-child { white-space: normal; }
@media (min-width: 1101px) {
  .crm-map-workspace.is-narrow-map .crm-map-back { top:55px; }
  .crm-map-workspace .crm-map-ranking-columns, .crm-map-workspace .crm-map-province-row { grid-template-columns: 24px minmax(0, 1fr) var(--crm-map-value-width, 54px); padding-inline: 12px; gap: 6px; }
  .crm-map-workspace.is-narrow-list .crm-map-customer-list .crm-data-scroll > .crm-map-customer-table { min-width: 0; }
  .crm-map-workspace.is-narrow-list .crm-map-customer-owner-column { width: 56px; }
  .crm-map-workspace.is-narrow-list .crm-map-customer-amount-column { width: 112px; }
  .crm-map-workspace.is-narrow-list .crm-map-customer-visits-column { width: 64px; }
  .crm-map-workspace.is-narrow-list .crm-map-location-cell { flex-wrap: wrap; }
}
@media (max-width: 1100px) {
  .crm-map-workspace { --crm-map-panel-width: 280px; }
  .crm-map-workspace.has-customer-panel .crm-map-metrics { top: 56px; }
}
</style>
