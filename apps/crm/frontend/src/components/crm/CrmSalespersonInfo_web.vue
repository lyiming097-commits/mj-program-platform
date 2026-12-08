<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, useId, watch } from 'vue';
import { Building2, RefreshCw, Users } from '@lucide/vue';
import { GLOBAL_FILTER_DISMISS_EVENT } from '@/router-lite';
import { loadCrmSalespersonInfo, loadCustomers } from './crm-api_web.js';
import { CRM_SALES_GRADE_BADGES, normalizeSalesGrade } from './sales-grades.js';
import { loadRegionDirectory, regionDirectory, regionRows } from './region-directory.js';

const CrmCustomerManagement = defineAsyncComponent(() => import('./CrmCustomerManagement_web.vue'));

const customerPageSize = 20;
const MISSING_PROVINCE_LABEL = '未填写省份';
const MISSING_CITY_LABEL = '未填写城市';
const loading = ref(false);
const error = ref('');
const departments = ref([]);
const employees = ref([]);
const stats = ref([]);
const salesOrgSettings = ref([]);
const salesOrgPeople = ref([]);
const salesOrgSettingsConfigured = ref(false);
const activeProvinceCustomerList = ref(null);
const customerListLoading = ref(false);
const customerListError = ref('');
const provinceCustomers = ref([]);
const provinceCustomerTotal = ref(0);
const provinceCustomerSummary = ref({ wonAmount: 0, oppCount: 0, oppAmount: 0, wonThisYear: 0 });
const provinceCustomerPage = ref(1);
const provinceCustomerSort = ref({ key: '', direction: '' });
const provinceCustomerFilters = ref({ name: '', city: '' });
const provinceCustomerFilterSearch = ref({ name: '', city: '' });
const provinceCustomerDropdowns = ref({ name: false, city: false });
const provinceCustomerFilterActiveIndex = ref({ name: 0, city: 0 });
const provinceCustomerFilterRefs = {};
const customerDetailTarget = ref(null);
const customerDetailDrawerOpen = ref(false);
const customerDetailComponentRef = ref(null);
const rootRef = ref(null);
const plannedProvincePopover = shallowRef(null);
const plannedProvincePopoverRef = ref(null);
const plannedProvincePopoverId = useId();
const plannedProvincePopoverPosition = ref({ left: '0px', top: '0px' });
let plannedProvinceTrigger = null;
let plannedProvinceCloseTimer = null;
const plannedProvinceCityRows = computed(() => {
  const province = plannedProvincePopover.value?.province;
  if (!province) return [];
  const selected = new Map(province.cities.map(city => [city.name, city]));
  const cities = regionRows('city', province.name).map(city => {
    const assigned = selected.get(city.name);
    selected.delete(city.name);
    return {
      name: city.name,
      covered: province.full || Boolean(assigned),
      full: province.full || Boolean(assigned?.full),
      districts: assigned?.districts || '',
    };
  });
  // Keep saved assignments visible even while the directory is unavailable or has changed.
  return [...cities, ...[...selected.values()].map(city => ({ ...city, covered: true }))];
});
const plannedProvinceDirectoryReady = computed(() => regionRows('province', plannedProvincePopover.value?.province.name).length > 0);

watch([plannedProvinceCityRows, () => regionDirectory.loading, () => regionDirectory.error], positionPlannedProvincePopover, { flush: 'post' });

defineExpose({
  hasPendingChanges: () => Boolean(customerDetailComponentRef.value?.hasPendingChanges?.()),
});
const provinceTooltip = ref({
  visible: false,
  province: null,
  x: 0,
  y: 0,
});
const PROVINCE_BADGE_SELECTOR = '[data-salesperson-province-badge]';
const CRM_ORG_MEMBER_LEVELS = ['组长', '副组长', '组员'];
const CRM_ORG_DEFAULT_MEMBER_LEVEL = '组员';
const CRM_ORG_OTHER_DEPARTMENT_ID = 'crm-dept-other';
const CRM_ORG_MEMBER_LEVEL_ORDER = {
  组长: 0,
  副组长: 1,
  组员: 2,
};

function normalizeDepartment(item) {
  const id = String(item?.deptId ?? item?.id ?? '').trim();
  const name = String(item?.name || id).trim();
  const sortOrder = Number(item?.sortOrder);
  const memberLevel = normalizeCrmOrgMemberLevel(item?.memberLevel || item?.member_level || '');
  const memberLevelOrder = Number(item?.memberLevelOrder ?? item?.member_level_order);
  const memberOrder = Number(item?.memberOrder ?? item?.member_order);
  const managerUserId = String(item?.managerUserId || item?.manager_user_id || '').trim();
  return id || name ? {
    id,
    name,
    managerUserId,
    sortOrder: Number.isFinite(sortOrder) ? sortOrder : 0,
    memberLevel,
    memberLevelOrder: Number.isFinite(memberLevelOrder) ? memberLevelOrder : (CRM_ORG_MEMBER_LEVEL_ORDER[memberLevel] ?? 99),
    memberOrder: Number.isFinite(memberOrder) ? memberOrder : 0,
    regionName: String(item?.regionName || item?.region_name || '').trim(),
    custom: Boolean(item?.custom),
  } : null;
}

function normalizeEmployee(item) {
  const userId = String(item?.userId || '').trim();
  const departments = Array.isArray(item?.departments) ? item.departments : [];
  return {
    userId,
    name: String(item?.rawName || item?.name || userId).trim(),
    displayName: String(item?.name || item?.rawName || userId).trim(),
    departments: departments.map(normalizeDepartment).filter(Boolean),
  };
}

function normalizeSalesOrgPerson(item) {
  const userId = String(item?.userId ?? item?.id ?? '').trim();
  if (!userId) return null;
  return {
    userId,
    name: String(item?.rawName || item?.name || userId).trim(),
  };
}

function normalizeCity(item) {
  return {
    city: String(item?.city || '').trim() || MISSING_CITY_LABEL,
    count: Number(item?.count || 0),
  };
}

function normalizeProvince(item) {
  return {
    province: String(item?.province || '').trim() || MISSING_PROVINCE_LABEL,
    count: Number(item?.count || 0),
    cities: (Array.isArray(item?.cities) ? item.cities : []).map(normalizeCity).filter(city => city.count > 0),
  };
}

function normalizeStat(item) {
  return {
    departmentId: String(item?.departmentId || '').trim(),
    ownerUserId: String(item?.ownerUserId || '').trim(),
    total: Number(item?.total || 0),
    plannedProvinces: Array.isArray(item?.plannedProvinces)
      ? item.plannedProvinces.map(province => String(province || '').trim()).filter(Boolean)
      : [],
    provinces: (Array.isArray(item?.provinces) ? item.provinces : []).map(normalizeProvince).filter(province => province.count > 0),
  };
}

const orderedDepartments = computed(() => [...departments.value].sort((left, right) => (
  Number(left.sortOrder || 0) - Number(right.sortOrder || 0)
  || left.name.localeCompare(right.name, 'zh-Hans-CN')
)));

const employeesByDepartmentId = computed(() => {
  const map = new Map();
  employees.value.forEach(employee => {
    employee.departments.forEach(department => {
      if (!department.id) return;
      if (!map.has(department.id)) map.set(department.id, []);
      map.get(department.id).push(employee);
    });
  });
  return map;
});

const peopleByUserId = computed(() => {
  const map = new Map();
  salesOrgPeople.value.forEach(person => {
    if (person.userId) map.set(person.userId, person);
  });
  employees.value.forEach(employee => {
    if (employee.userId) map.set(employee.userId, employee);
  });
  return map;
});

const statsByOwnerUserId = computed(() => {
  const rows = new Map();
  const provinceMaps = new Map();
  const plannedRegionMaps = new Map();
  stats.value.forEach(item => {
    const ownerUserId = String(item?.ownerUserId || '').trim();
    if (!ownerUserId) return;
    if (!rows.has(ownerUserId)) {
      rows.set(ownerUserId, {
        departmentId: '',
        ownerUserId,
        total: 0,
        plannedProvinces: [],
        provinces: [],
      });
      provinceMaps.set(ownerUserId, new Map());
      plannedRegionMaps.set(ownerUserId, new Set());
    }
    const row = rows.get(ownerUserId);
    row.total += Number(item?.total || 0);
    (Array.isArray(item?.plannedProvinces) ? item.plannedProvinces : []).forEach(province => {
      const normalizedProvince = String(province || '').trim();
      if (normalizedProvince) plannedRegionMaps.get(ownerUserId).add(normalizedProvince);
    });
    (Array.isArray(item?.provinces) ? item.provinces : []).forEach(province => {
      const provinceName = String(province?.province || '').trim() || MISSING_PROVINCE_LABEL;
      const provinceMap = provinceMaps.get(ownerUserId);
      if (!provinceMap.has(provinceName)) {
        provinceMap.set(provinceName, {
          province: provinceName,
          count: 0,
          cityMap: new Map(),
        });
      }
      const provinceRow = provinceMap.get(provinceName);
      provinceRow.count += Number(province?.count || 0);
      (Array.isArray(province?.cities) ? province.cities : []).forEach(city => {
        const cityName = String(city?.city || '').trim() || MISSING_CITY_LABEL;
        provinceRow.cityMap.set(cityName, (provinceRow.cityMap.get(cityName) || 0) + Number(city?.count || 0));
      });
    });
  });
  rows.forEach((row, ownerUserId) => {
    row.plannedProvinces = [...(plannedRegionMaps.get(ownerUserId) || [])];
    row.provinces = [...(provinceMaps.get(ownerUserId)?.values() || [])]
      .map(province => ({
        province: province.province,
        count: province.count,
        cities: [...province.cityMap.entries()]
          .map(([city, count]) => ({ city, count }))
          .sort((left, right) => right.count - left.count || left.city.localeCompare(right.city, 'zh-Hans-CN')),
      }))
      .filter(province => province.count > 0)
      .sort((left, right) => right.count - left.count || left.province.localeCompare(right.province, 'zh-Hans-CN'));
  });
  return rows;
});

const provinceCustomerTotalPages = computed(() => Math.max(1, Math.ceil(provinceCustomerTotal.value / customerPageSize)));
const provinceCustomerCityOptions = computed(() => tooltipCities(activeProvinceCustomerList.value?.province).map(item => ({
  value: item.city || MISSING_CITY_LABEL,
  label: item.city || MISSING_CITY_LABEL,
})));

const salespersonDisplayRegions = computed(() => {
  if (!salesOrgSettingsConfigured.value) return [];
  let departmentIndex = 0;
  return salesOrgSettings.value.map((region, regionIndex) => {
    const displayDepartments = (Array.isArray(region?.departments) ? region.departments : []).map((configuredDepartment, configuredDepartmentIndex) => {
      const department = orderedDepartments.value[departmentIndex] || {
        id: String(configuredDepartment?.id || ''),
        name: String(configuredDepartment?.name || `CRM部门${configuredDepartmentIndex + 1}`),
        sortOrder: departmentIndex,
      };
      departmentIndex += 1;
      const memberLevels = configuredDepartment?.memberLevels && typeof configuredDepartment.memberLevels === 'object'
        ? configuredDepartment.memberLevels
        : {};
      const memberMentors = configuredDepartment?.memberMentors && typeof configuredDepartment.memberMentors === 'object'
        ? configuredDepartment.memberMentors
        : {};
      const memberPlannedRegions = configuredDepartment?.memberTerritorySummaries || (configuredDepartment?.memberPlannedRegions && typeof configuredDepartment.memberPlannedRegions === 'object'
        ? configuredDepartment.memberPlannedRegions
        : {});
      const members = [...(employeesByDepartmentId.value.get(department.id) || [])]
        .map(employee => {
          const departmentMeta = employeeDepartmentMeta(employee, department.id);
          const level = normalizeCrmOrgMemberLevel(memberLevels[employee.userId] || departmentMeta?.memberLevel);
          const mentorUserId = String(memberMentors[employee.userId] || '').trim();
          const plannedRegions = groupPlannedProvinces(Array.isArray(memberPlannedRegions[employee.userId])
            ? memberPlannedRegions[employee.userId]
            : []);
          return {
            employee,
            level,
            salesGrade: normalizeSalesGrade(configuredDepartment?.memberSalesGrades?.[employee.userId]),
            mentor: peopleByUserId.value.get(mentorUserId) || null,
            plannedRegions,
            stat: employeeStatFor(employee),
            memberOrder: Number(departmentMeta?.memberOrder || 0),
          };
        })
        .sort((left, right) => (
          (CRM_ORG_MEMBER_LEVEL_ORDER[left.level] ?? 99) - (CRM_ORG_MEMBER_LEVEL_ORDER[right.level] ?? 99)
          || left.memberOrder - right.memberOrder
          || employeeLabel(left.employee).localeCompare(employeeLabel(right.employee), 'zh-Hans-CN')
        ));
      const isOtherDepartment = String(configuredDepartment?.id || '') === CRM_ORG_OTHER_DEPARTMENT_ID;
      // Historical members live in the organisation's departed-members view.
      // Filter after resolving each department so the following IDs stay aligned.
      if (isOtherDepartment && !members.length) return null;
      return {
        key: `${region?.id || regionIndex}:${configuredDepartment?.id || configuredDepartmentIndex}`,
        department: isOtherDepartment ? { ...department, name: '其他在职成员' } : department,
        members,
      };
    }).filter(Boolean);
    const supervisorUserId = String(region?.supervisorUserId || '').trim();
    return {
      key: String(region?.id || `region-${regionIndex}`),
      name: String(region?.name || `大区${regionIndex + 1}`),
      supervisor: peopleByUserId.value.get(supervisorUserId) || null,
      supervisorUserId,
      departments: displayDepartments,
    };
  }).filter(region => region.departments.length);
});

const salespersonDisplayGroups = computed(() => (
  salespersonDisplayRegions.value.flatMap(region => region.departments)
));

const salespersonDisplaySummary = computed(() => {
  const employeeIds = new Set();
  let departmentCount = 0;
  salespersonDisplayRegions.value.forEach(region => {
    departmentCount += region.departments.length;
    region.departments.forEach(group => {
      group.members.forEach(row => {
        if (row.employee?.userId) employeeIds.add(row.employee.userId);
      });
    });
  });
  return {
    departmentCount,
    employeeCount: employeeIds.size,
    customerCount: [...employeeIds].reduce((total, userId) => (
      total + Number(statsByOwnerUserId.value.get(userId)?.total || 0)
    ), 0),
  };
});

function employeeLabel(employee) {
  return employee?.name || employee?.displayName || employee?.userId || '';
}

function employeeDepartmentMeta(employee, departmentId = '') {
  const normalizedDepartmentId = String(departmentId || '').trim();
  const rows = Array.isArray(employee?.departments) ? employee.departments : [];
  return rows.find(department => String(department?.id || '').trim() === normalizedDepartmentId) || rows[0] || null;
}

function normalizeCrmOrgMemberLevel(level) {
  const value = String(level || '').trim();
  return CRM_ORG_MEMBER_LEVELS.includes(value) ? value : CRM_ORG_DEFAULT_MEMBER_LEVEL;
}

function employeeStatFor(employee) {
  const ownerUserId = String(employee?.userId || '').trim();
  return statsByOwnerUserId.value.get(ownerUserId) || {
    departmentId: '',
    ownerUserId,
    total: 0,
    plannedProvinces: [],
    provinces: [],
  };
}

function applyCrmSalespersonInfoPayload(data = {}) {
  departments.value = (Array.isArray(data.departments) ? data.departments : []).map(normalizeDepartment).filter(Boolean);
  employees.value = (Array.isArray(data.employees) ? data.employees : []).map(normalizeEmployee).filter(employee => employee.userId && employee.name);
  stats.value = (Array.isArray(data.stats) ? data.stats : []).map(normalizeStat).filter(item => item.departmentId && item.ownerUserId);
  salesOrgSettings.value = Array.isArray(data.salesOrgSettings) ? data.salesOrgSettings : [];
  salesOrgPeople.value = (Array.isArray(data.salesOrgPeople) ? data.salesOrgPeople : [])
    .map(normalizeSalesOrgPerson)
    .filter(Boolean);
  salesOrgSettingsConfigured.value = Boolean(data.salesOrgSettingsConfigured);
}

function tooltipCities(province) {
  return (Array.isArray(province?.cities) ? province.cities : []).filter(city => city.count > 0);
}

function groupPlannedProvinces(summaries) {
  // The existing API supplies authoritative directory paths with a coverage suffix.
  // Group only for display; do not widen or rewrite the saved coverage.
  const provinces = new Map();
  for (const summary of summaries) {
    const [path] = String(summary || '').trim().split(' · ');
    const [name, cityName, ...districts] = path.split(/\s*\/\s*/).filter(Boolean);
    if (!name) continue;
    if (!provinces.has(name)) provinces.set(name, { name, full: false, cities: new Map() });
    const province = provinces.get(name);
    if (!cityName) {
      province.full = !name.startsWith('区域已失效');
      continue;
    }
    if (!province.cities.has(cityName)) province.cities.set(cityName, { name: cityName, full: false, districts: new Set() });
    const city = province.cities.get(cityName);
    if (!districts.length) city.full = true;
    else city.districts.add(districts.join(' / '));
  }
  return [...provinces.values()].map(province => ({
    name: province.name,
    full: province.full,
    label: province.full ? `${province.name}（全）` : province.cities.size ? `${province.name}（${province.cities.size}）` : province.name,
    cities: [...province.cities.values()].map(city => ({ ...city, districts: [...city.districts].join('、') })),
  }));
}

function closePlannedProvincePopover() {
  cancelPlannedProvinceClose();
  plannedProvincePopover.value = null;
  plannedProvinceTrigger = null;
}

function cancelPlannedProvinceClose() {
  window.clearTimeout(plannedProvinceCloseTimer);
  plannedProvinceCloseTimer = null;
}

function schedulePlannedProvinceClose() {
  cancelPlannedProvinceClose();
  // Allow the pointer to cross the small gap into a scrollable province list.
  plannedProvinceCloseTimer = window.setTimeout(() => closePlannedProvincePopover(), 120);
}

async function showPlannedProvincePopover(event, employee, province) {
  cancelPlannedProvinceClose();
  const trigger = event.currentTarget;
  if (plannedProvinceTrigger === trigger) return;
  hideProvinceTooltip();
  plannedProvinceTrigger = trigger;
  plannedProvincePopover.value = { employeeName: employeeLabel(employee), province };
  await nextTick();
  if (plannedProvinceTrigger === trigger) positionPlannedProvincePopover();
}

function positionPlannedProvincePopover() {
  const panel = plannedProvincePopoverRef.value;
  if (!panel || !plannedProvinceTrigger) return;
  const anchor = plannedProvinceTrigger.getBoundingClientRect();
  const bounds = panel.getBoundingClientRect();
  const edge = 10;
  const below = anchor.bottom + 6;
  const top = below + bounds.height <= window.innerHeight - edge ? below : anchor.top - bounds.height - 6;
  plannedProvincePopoverPosition.value = {
    left: `${Math.max(edge, Math.min(anchor.left, window.innerWidth - bounds.width - edge))}px`,
    top: `${Math.max(edge, Math.min(top, window.innerHeight - bounds.height - edge))}px`,
  };
}

function dismissPlannedProvinceOnEscape(event) {
  if (event.key !== 'Escape' || !plannedProvincePopover.value) return;
  event.preventDefault();
  event.stopPropagation();
  closePlannedProvincePopover();
}

function dismissPlannedProvinceOutside(event) {
  if (!plannedProvincePopover.value || plannedProvinceTrigger?.contains(event.target) || plannedProvincePopoverRef.value?.contains(event.target)) return;
  closePlannedProvincePopover();
}

function dismissPlannedProvinceOnScroll(event) {
  if (!plannedProvincePopoverRef.value?.contains(event.target)) closePlannedProvincePopover();
}

function dismissPlannedProvinceOnResize() {
  closePlannedProvincePopover();
}

function dismissPlannedProvinceOnFocusOut(event) {
  if (!plannedProvincePopoverRef.value?.contains(event.relatedTarget) && !plannedProvinceTrigger?.contains(event.relatedTarget)) closePlannedProvincePopover();
}


function moneyWan(amount, digits = 1) {
  return `¥${((Number(amount) || 0) / 10000).toFixed(digits)}万`;
}

function enrichedCustomer(customer) {
  const wonAmount = Number(customer?.historicalRevenue || 0);
  const wonThisYear = Number(customer?.thisYearRevenue || 0);
  return {
    ...customer,
    owner: customer?.owner || '',
    department: customer?.department || '',
    oppCount: Number(customer?.opportunityCount || 0),
    oppAmount: Number(customer?.currentRevenue || 0),
    wonAmount,
    wonThisYear,
    lastActivity: customer?.lastVisitDate || customer?.lastFollowTime || '',
  };
}

function normalizeCustomerListSummary(summary = {}) {
  return {
    wonAmount: Number(summary?.wonAmount || 0),
    oppCount: Number(summary?.oppCount || 0),
    oppAmount: Number(summary?.oppAmount || 0),
    wonThisYear: Number(summary?.wonThisYear || 0),
  };
}

function pageNumbers(total, page) {
  if (total <= 7) return Array.from({ length: total }, (_, index) => index + 1);
  if (page <= 4) return [1, 2, 3, 4, 5, '...', total];
  if (page >= total - 3) return [1, '...', total - 4, total - 3, total - 2, total - 1, total];
  return [1, '...', page - 1, page, page + 1, '...', total];
}

const customerSortableColumns = {
  wonAmount: true,
  oppCount: true,
  oppAmount: true,
  wonThisYear: true,
  lastActivity: true,
};

function customerSortHeaderClass(key) {
  return [
    'inline-flex items-center justify-center gap-1',
    provinceCustomerSort.value.key === key ? 'text-blue-600' : 'text-gray-500',
  ];
}

function setCustomerSort(key, direction) {
  if (!customerSortableColumns[key]) return;
  if (provinceCustomerSort.value.key === key && provinceCustomerSort.value.direction === direction) {
    provinceCustomerSort.value = { key: '', direction: '' };
  } else {
    provinceCustomerSort.value = { key, direction };
  }
  loadProvinceCustomerPage(1);
}

function provinceCustomerFilterDisplay(value, options, fallback) {
  const text = String(value || '').trim();
  if (!text) return fallback;
  return options.find(option => option.value === text)?.label || text;
}

function provinceCustomerFilterOptionsFor(key) {
  if (key === 'city') return provinceCustomerCityOptions.value;
  return [];
}

function filteredProvinceCustomerOptions(key, options = provinceCustomerFilterOptionsFor(key)) {
  const q = String(provinceCustomerFilterSearch.value[key] || '').trim().toLowerCase();
  if (!q) return options;
  return options.filter(option => String(option.label || '').toLowerCase().includes(q));
}

function setProvinceCustomerFilterRef(key, el) {
  if (el) {
    provinceCustomerFilterRefs[key] = el;
  } else {
    delete provinceCustomerFilterRefs[key];
  }
}

function closeProvinceCustomerFilter(key) {
  provinceCustomerDropdowns.value[key] = false;
  provinceCustomerFilterSearch.value[key] = '';
  provinceCustomerFilterActiveIndex.value[key] = 0;
}

function closeProvinceCustomerFilters() {
  Object.keys(provinceCustomerDropdowns.value).forEach(closeProvinceCustomerFilter);
}

function toggleProvinceCustomerFilter(key) {
  const next = !provinceCustomerDropdowns.value[key];
  closeProvinceCustomerFilters();
  provinceCustomerDropdowns.value[key] = next;
  provinceCustomerFilterActiveIndex.value[key] = 0;
  provinceCustomerFilterSearch.value[key] = next ? String(provinceCustomerFilters.value[key] || '') : '';
  if (next) {
    nextTick(() => {
      const input = provinceCustomerFilterRefs[key]?.querySelector?.('.crm-filter-search');
      input?.focus();
      input?.select?.();
    });
  }
}

function setProvinceCustomerFilterValue(key, value) {
  provinceCustomerFilters.value = {
    ...provinceCustomerFilters.value,
    [key]: String(value || '').trim(),
  };
  closeProvinceCustomerFilter(key);
  loadProvinceCustomerPage(1);
}

function applyProvinceCustomerTextFilter(key) {
  setProvinceCustomerFilterValue(key, provinceCustomerFilterSearch.value[key]);
}

function clearProvinceCustomerFilter(key) {
  setProvinceCustomerFilterValue(key, '');
}

function onProvinceCustomerFilterKeydown(event, key) {
  if (!['ArrowDown', 'ArrowUp', 'Enter'].includes(event.key)) return;
  if (key === 'name') {
    if (event.key === 'Enter') {
      event.preventDefault();
      applyProvinceCustomerTextFilter(key);
    }
    return;
  }
  const options = filteredProvinceCustomerOptions(key);
  if (!options.length) return;
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    provinceCustomerFilterActiveIndex.value[key] = Math.min(options.length - 1, (provinceCustomerFilterActiveIndex.value[key] || 0) + 1);
    return;
  }
  if (event.key === 'ArrowUp') {
    event.preventDefault();
    provinceCustomerFilterActiveIndex.value[key] = Math.max(0, (provinceCustomerFilterActiveIndex.value[key] || 0) - 1);
    return;
  }
  event.preventDefault();
  setProvinceCustomerFilterValue(key, options[provinceCustomerFilterActiveIndex.value[key] || 0]?.value || '');
}

function resetProvinceCustomerFilters() {
  provinceCustomerFilters.value = { name: '', city: '' };
  provinceCustomerFilterSearch.value = { name: '', city: '' };
  provinceCustomerDropdowns.value = { name: false, city: false };
  provinceCustomerFilterActiveIndex.value = { name: 0, city: 0 };
}

function provinceCustomerDrawerTitle() {
  const active = activeProvinceCustomerList.value;
  if (!active) return '客户';
  return `${employeeLabel(active.employee) || '-'} 的 ${active.province?.province || '-'} 客户`;
}

function provinceCustomerFilterParams(page = provinceCustomerPage.value) {
  const active = activeProvinceCustomerList.value;
  if (!active) return {};
  const provinceName = String(active.province?.province || '').trim();
  const filters = provinceCustomerFilters.value;
  const cityName = String(filters.city || '').trim();
  const departmentId = /^\d+$/.test(String(active.department?.id || '')) ? active.department.id : undefined;
  return {
    page,
    pageSize: customerPageSize,
    includeMeta: 0,
    departmentId,
    department: departmentId ? undefined : undefined,
    ownerUserId: active.employee?.userId || undefined,
    province: provinceName && provinceName !== MISSING_PROVINCE_LABEL ? provinceName : undefined,
    provinceMissing: provinceName === MISSING_PROVINCE_LABEL ? 1 : undefined,
    name: filters.name || undefined,
    city: cityName && cityName !== MISSING_CITY_LABEL ? cityName : undefined,
    cityMissing: cityName === MISSING_CITY_LABEL ? 1 : undefined,
    sortKey: provinceCustomerSort.value.key || undefined,
    sortDirection: provinceCustomerSort.value.direction || undefined,
  };
}

async function loadProvinceCustomerPage(page = provinceCustomerPage.value) {
  if (!activeProvinceCustomerList.value) return;
  const nextPage = Math.max(1, Math.min(Number(page) || 1, provinceCustomerTotalPages.value || 1));
  customerListLoading.value = true;
  customerListError.value = '';
  try {
    const data = await loadCustomers(provinceCustomerFilterParams(nextPage));
    provinceCustomerPage.value = Number(data.page || nextPage);
    provinceCustomers.value = (Array.isArray(data.customers) ? data.customers : []).map(enrichedCustomer);
    provinceCustomerTotal.value = Number(data.total || 0);
    provinceCustomerSummary.value = normalizeCustomerListSummary(data.summary || {});
  } catch (err) {
    provinceCustomers.value = [];
    provinceCustomerTotal.value = 0;
    provinceCustomerSummary.value = normalizeCustomerListSummary();
    customerListError.value = err?.message || '客户列表加载失败';
  } finally {
    customerListLoading.value = false;
  }
}

function openProvinceCustomerList(department, employee, province) {
  hideProvinceTooltip();
  activeProvinceCustomerList.value = { department, employee, province };
  provinceCustomers.value = [];
  provinceCustomerTotal.value = 0;
  provinceCustomerSummary.value = normalizeCustomerListSummary();
  provinceCustomerPage.value = 1;
  provinceCustomerSort.value = { key: '', direction: '' };
  resetProvinceCustomerFilters();
  customerListError.value = '';
  customerDetailTarget.value = null;
  customerDetailDrawerOpen.value = false;
  loadProvinceCustomerPage(1);
}

function closeProvinceCustomerDrawer() {
  activeProvinceCustomerList.value = null;
  provinceCustomers.value = [];
  provinceCustomerTotal.value = 0;
  customerListError.value = '';
  resetProvinceCustomerFilters();
  customerDetailTarget.value = null;
  customerDetailDrawerOpen.value = false;
}

function openCustomerDetail(customer) {
  if (!customer?.id && !customer?.name) return;
  customerDetailTarget.value = {
    id: customer.id || '',
    name: customer.name || '',
    province: customer.province || '',
    city: customer.city || '',
    address: customer.address || '',
  };
  customerDetailDrawerOpen.value = true;
}

function handleCustomerDetailClose() {
  customerDetailTarget.value = null;
  customerDetailDrawerOpen.value = false;
}

function startTableDrag(event) {
  if (event.button !== 0 || event.target.closest?.('button,input,select,textarea,.crm-filter-menu')) return;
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

function clearTitleAttributes(root, target = null) {
  if (!root) return;
  const nodes = new Set([root, ...Array.from(root.querySelectorAll?.('[title]') || [])]);
  let node = target;
  const boundary = rootRef.value;
  while (node && node !== document.body) {
    nodes.add(node);
    if (node === root || node === boundary) break;
    node = node.parentElement;
  }
  nodes.forEach(node => {
    node.removeAttribute?.('title');
  });
}

function clearNativeTitleTooltip(event) {
  clearTitleAttributes(event?.currentTarget, event?.target);
}

function clearProvinceBadgeNativeTitle(event) {
  const badge = event?.target?.closest?.(PROVINCE_BADGE_SELECTOR);
  if (!badge || !rootRef.value?.contains?.(badge)) return;
  clearTitleAttributes(badge, event.target);
}

function moveProvinceTooltip(event, province = provinceTooltip.value.province) {
  clearNativeTitleTooltip(event);
  if (!province) return;
  const cities = tooltipCities(province);
  const width = 220;
  const height = Math.min(420, 46 + Math.max(cities.length, 1) * 24);
  const gap = 14;
  const edge = 10;
  let x = event.clientX + gap;
  let y = event.clientY + gap;
  if (typeof window !== 'undefined') {
    if (x + width > window.innerWidth - edge) {
      x = event.clientX - width - gap;
    }
    if (y + height > window.innerHeight - edge) {
      y = event.clientY - height - gap;
    }
  }
  provinceTooltip.value = {
    visible: true,
    province,
    x: Math.max(edge, x),
    y: Math.max(edge, y),
  };
}

function showProvinceTooltip(event, province) {
  clearNativeTitleTooltip(event);
  moveProvinceTooltip(event, province);
}

function hideProvinceTooltip() {
  provinceTooltip.value = {
    visible: false,
    province: null,
    x: 0,
    y: 0,
  };
}

function handleGlobalFilterDismiss() {
  closeProvinceCustomerFilters();
  closePlannedProvincePopover();
}

function handleMainTableScroll() {
  hideProvinceTooltip();
  closePlannedProvincePopover();
}

async function loadData() {
  closePlannedProvincePopover();
  loadRegionDirectory().catch(() => {});
  loading.value = true;
  error.value = '';
  try {
    applyCrmSalespersonInfoPayload(await loadCrmSalespersonInfo());
  } catch (err) {
    error.value = err?.message || '业务员信息加载失败';
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  window.addEventListener('pointerover', clearProvinceBadgeNativeTitle, true);
  window.addEventListener('mouseover', clearProvinceBadgeNativeTitle, true);
  window.addEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  document.addEventListener('pointerdown', dismissPlannedProvinceOutside);
  document.addEventListener('focusin', dismissPlannedProvinceOutside);
  document.addEventListener('keydown', dismissPlannedProvinceOnEscape);
  window.addEventListener('scroll', dismissPlannedProvinceOnScroll, true);
  window.addEventListener('resize', dismissPlannedProvinceOnResize);
  loadData();
});

onBeforeUnmount(() => {
  cancelPlannedProvinceClose();
  window.removeEventListener('pointerover', clearProvinceBadgeNativeTitle, true);
  window.removeEventListener('mouseover', clearProvinceBadgeNativeTitle, true);
  window.removeEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  document.removeEventListener('pointerdown', dismissPlannedProvinceOutside);
  document.removeEventListener('focusin', dismissPlannedProvinceOutside);
  document.removeEventListener('keydown', dismissPlannedProvinceOnEscape);
  window.removeEventListener('scroll', dismissPlannedProvinceOnScroll, true);
  window.removeEventListener('resize', dismissPlannedProvinceOnResize);
});
</script>

<template>
  <div ref="rootRef" class="flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
    <div class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 bg-slate-50/70 px-4 py-3">
      <div class="flex min-w-0 items-center gap-3">
        <div class="flex h-9 w-9 items-center justify-center rounded-md bg-blue-600 text-white">
          <Users class="h-5 w-5" />
        </div>
        <div class="truncate text-sm font-semibold text-slate-900">业务员信息</div>
      </div>

      <div class="flex shrink-0 items-center gap-2">
        <div class="rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-500">
          部门 {{ salespersonDisplaySummary.departmentCount }} · 业务员 {{ salespersonDisplaySummary.employeeCount }} · 客户 {{ salespersonDisplaySummary.customerCount }}
        </div>
        <button
          type="button"
          class="inline-flex h-9 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm font-medium text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
          :disabled="loading"
          @click="loadData"
        >
          <RefreshCw class="h-4 w-4" :class="{ 'animate-spin': loading }" />
          刷新
        </button>
      </div>
    </div>

    <div v-if="loading" class="flex min-h-0 flex-1 items-center justify-center text-sm text-slate-400">
      正在加载业务员信息...
    </div>

    <div v-else-if="error" class="flex min-h-0 flex-1 items-center justify-center text-sm text-red-500">
      {{ error }}
    </div>

    <div v-else-if="!salespersonDisplayGroups.length" class="flex min-h-0 flex-1 items-center justify-center">
      <div class="px-10 py-8 text-center">
        <Building2 class="mx-auto h-8 w-8 text-slate-300" />
        <div class="mt-3 text-sm font-medium text-slate-600">暂无销售组织</div>
        <div class="mt-1 text-xs text-slate-400">请先在设置的销售组织管理中完成配置。</div>
      </div>
    </div>

    <div v-else class="crm-data-scroll min-h-0 flex-1 overflow-auto bg-white" @scroll="handleMainTableScroll">
      <table aria-label="业务员信息" class="w-full min-w-[1180px] table-fixed border-collapse text-sm">
            <colgroup>
              <col style="width:210px" />
              <col style="width:190px" />
              <col style="width:140px" />
              <col style="width:300px" />
              <col />
            </colgroup>
            <thead class="sticky top-0 z-20 bg-slate-50">
              <tr class="text-center text-base font-semibold text-red-700">
                <th class="border border-slate-200 px-4 py-3">部门</th>
                <th class="border border-slate-200 px-4 py-3">姓名</th>
                <th class="border border-slate-200 px-4 py-3">级别</th>
                <th class="border border-slate-200 px-4 py-3">规划地区</th>
                <th class="border border-slate-200 px-4 py-3">实际客户地图</th>
              </tr>
            </thead>
            <tbody>
              <template v-for="group in salespersonDisplayGroups" :key="group.key">
                <tr v-if="!group.members.length">
                  <td class="border border-slate-200 bg-white px-4 py-6 text-center text-slate-700">
                    <div class="font-medium">{{ group.department.name }}</div>
                    <div class="mt-1 text-xs text-slate-400">0人</div>
                  </td>
                  <td colspan="4" class="border border-slate-200 px-4 py-6 text-slate-400">该部门暂无可用业务员</td>
                </tr>

                <tr
                  v-for="(row, memberIndex) in group.members"
                  :key="`${group.department.id}-${row.employee.userId}`"
                  class="bg-white text-slate-700 transition-colors hover:bg-blue-50/30"
                >
                  <td
                    v-if="memberIndex === 0"
                    class="border border-slate-200 bg-white px-4 py-4 text-center align-middle text-slate-700"
                    :rowspan="group.members.length"
                  >
                    <div class="font-medium">{{ group.department.name }}</div>
                    <div class="mt-1 text-xs text-slate-500">({{ group.members.length }}人)</div>
                  </td>
                  <td class="border border-slate-200 px-4 py-3 text-center align-middle">
                    <div class="font-medium text-slate-800">{{ employeeLabel(row.employee) }}</div>
                    <div class="mt-1 text-xs text-slate-400">客户 {{ row.stat.total }}</div>
                  </td>
                  <td class="border border-slate-200 px-3 py-3 text-center align-middle">
                    <span v-if="row.salesGrade" class="inline-flex h-7 items-center justify-center whitespace-nowrap rounded-md border px-2.5 text-xs font-semibold" :class="CRM_SALES_GRADE_BADGES[row.salesGrade]">{{ row.salesGrade }}</span>
                    <span v-else class="text-slate-400">—</span>
                  </td>
                  <td class="border border-slate-200 px-3 py-3 align-middle">
                    <div class="flex min-w-0 flex-wrap items-center gap-2">
                      <button
                        v-for="province in row.plannedRegions"
                        :key="`${row.employee.userId}-planned-${province.name}`"
                        type="button"
                        data-planned-province-badge
                        :aria-label="`查看${employeeLabel(row.employee)}的${province.label}规划地区`"
                        :aria-describedby="plannedProvincePopover?.province === province ? plannedProvincePopoverId : undefined"
                        class="inline-flex h-7 max-w-[180px] items-center rounded-sm border border-blue-600 bg-blue-600 px-2 text-xs font-medium text-white transition-colors hover:bg-blue-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600"
                        @mouseenter="showPlannedProvincePopover($event, row.employee, province)"
                        @mouseleave="schedulePlannedProvinceClose"
                        @focus="showPlannedProvincePopover($event, row.employee, province)"
                        @blur="dismissPlannedProvinceOnFocusOut"
                      >
                        <span class="truncate">{{ province.label }}</span>
                      </button>
                      <span v-if="!row.plannedRegions.length" class="text-xs text-slate-400">暂无规划地区</span>
                    </div>
                  </td>
                  <td class="border border-slate-200 px-3 py-3 align-middle">
                    <div class="flex min-w-0 flex-wrap items-center gap-2">
                      <button
                        v-for="province in row.stat.provinces"
                        :key="`${row.employee.userId}-actual-${province.province}`"
                        type="button"
                        data-salesperson-province-badge
                        class="inline-flex h-7 max-w-[180px] items-center rounded-sm border border-blue-200 bg-blue-50 px-2 text-xs font-medium text-blue-700 transition-colors hover:border-blue-400 hover:bg-blue-100"
                        title=""
                        @mouseenter="showProvinceTooltip($event, province)"
                        @mousemove="moveProvinceTooltip($event)"
                        @mouseleave="hideProvinceTooltip"
                        @click.stop="openProvinceCustomerList(group.department, row.employee, province)"
                      >
                        <span class="truncate" title="">{{ province.province }} ({{ province.count }})</span>
                      </button>
                      <span v-if="!row.stat.provinces.length" class="text-xs text-slate-400">暂无负责客户</span>
                    </div>
                  </td>
                </tr>
              </template>
            </tbody>
      </table>
    </div>
  </div>

  <Teleport to="body">
    <div
      v-if="plannedProvincePopover"
      :id="plannedProvincePopoverId"
      ref="plannedProvincePopoverRef"
      role="tooltip"
      :aria-label="`${plannedProvincePopover.employeeName}的${plannedProvincePopover.province.name}规划地区`"
      class="fixed z-[70] flex max-h-[min(360px,calc(100vh-20px))] w-[280px] max-w-[calc(100vw-20px)] flex-col overflow-hidden rounded-md border border-blue-200 bg-blue-50 text-left text-xs text-slate-600 shadow-lg"
      :style="plannedProvincePopoverPosition"
      @mouseenter="cancelPlannedProvinceClose"
      @mouseleave="schedulePlannedProvinceClose"
    >
      <div class="flex shrink-0 items-center justify-between gap-3 border-b border-blue-200 bg-blue-100/60 px-3 py-2">
        <span class="font-semibold text-slate-800">{{ plannedProvincePopover.province.name }}</span>
      </div>
      <div class="min-h-0 overflow-y-auto px-3 py-2">
        <div v-if="!plannedProvinceDirectoryReady" class="py-1 text-slate-500" role="status">
          {{ regionDirectory.loading ? '正在加载省市目录…' : regionDirectory.error ? '省市目录加载失败，请刷新后重试' : '后台目录暂无该省市区信息' }}
        </div>
        <ul v-if="plannedProvinceCityRows.length" class="space-y-2">
          <li v-for="city in plannedProvinceCityRows" :key="city.name">
            <div class="flex items-center justify-between gap-3">
              <span :class="city.covered ? 'text-slate-800' : 'text-slate-400 line-through'">{{ city.name }}</span>
              <span class="shrink-0" :class="city.covered ? 'text-blue-600' : 'text-slate-400'">{{ city.covered ? (city.full ? '全市' : '部分区域') : '未分配' }}</span>
            </div>
            <div v-if="city.covered && !city.full" class="mt-1 leading-5 text-slate-500">{{ city.districts }}</div>
          </li>
        </ul>
        <div v-else-if="plannedProvinceDirectoryReady" class="text-slate-400">后台目录暂无市区信息</div>
      </div>
    </div>
  </Teleport>

  <Teleport to="body">
    <div
      v-if="activeProvinceCustomerList"
      class="fixed inset-0 z-[80] flex justify-end bg-black/25"
      v-backdrop-dismiss="closeProvinceCustomerDrawer"
    >
      <div class="relative flex h-full w-[min(1180px,calc(100vw-72px))] min-w-[920px] flex-col bg-slate-100 shadow-2xl" @click.stop>
        <div class="flex min-h-0 flex-1 flex-col gap-2 p-3">
          <div class="flex shrink-0 items-center justify-between gap-3 px-1">
            <div class="min-w-0 truncate text-lg font-semibold text-slate-900">
              {{ provinceCustomerDrawerTitle() }}
            </div>
            <div class="shrink-0 text-xs text-slate-500">
              共 <span class="font-semibold text-slate-700">{{ provinceCustomerTotal }}</span> 条
            </div>
          </div>
          <div class="customer-list-panel flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
            <div
              class="crm-data-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing"
              style="scrollbar-width:none"
              @mousedown="startTableDrag"
              @mousemove="moveTableDrag"
              @mouseup="endTableDrag"
              @mouseleave="endTableDrag"
            >
              <table class="visit-grid-table customer-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm">
                <colgroup>
                  <col style="width:48px;min-width:48px" />
                  <col style="width:220px;min-width:220px" />
                  <col style="width:190px;min-width:190px" />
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
                    <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">部门</th>
                    <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">业务员</th>
                    <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">
                      <span :class="customerSortHeaderClass('wonAmount')">
                        历史成交
                        <span class="inline-flex flex-col leading-none">
                          <button type="button" class="-mb-0.5 text-[10px]" :class="provinceCustomerSort.key === 'wonAmount' && provinceCustomerSort.direction === 'asc' ? 'text-blue-600' : 'text-gray-300 hover:text-gray-500'" @click.stop="setCustomerSort('wonAmount', 'asc')">▲</button>
                          <button type="button" class="-mt-0.5 text-[10px]" :class="provinceCustomerSort.key === 'wonAmount' && provinceCustomerSort.direction === 'desc' ? 'text-blue-600' : 'text-gray-300 hover:text-gray-500'" @click.stop="setCustomerSort('wonAmount', 'desc')">▼</button>
                        </span>
                      </span>
                    </th>
                    <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">
                      <span :class="customerSortHeaderClass('oppCount')">
                        商机数
                        <span class="inline-flex flex-col leading-none">
                          <button type="button" class="-mb-0.5 text-[10px]" :class="provinceCustomerSort.key === 'oppCount' && provinceCustomerSort.direction === 'asc' ? 'text-blue-600' : 'text-gray-300 hover:text-gray-500'" @click.stop="setCustomerSort('oppCount', 'asc')">▲</button>
                          <button type="button" class="-mt-0.5 text-[10px]" :class="provinceCustomerSort.key === 'oppCount' && provinceCustomerSort.direction === 'desc' ? 'text-blue-600' : 'text-gray-300 hover:text-gray-500'" @click.stop="setCustomerSort('oppCount', 'desc')">▼</button>
                        </span>
                      </span>
                    </th>
                    <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">
                      <span :class="customerSortHeaderClass('oppAmount')">
                        商机金额
                        <span class="inline-flex flex-col leading-none">
                          <button type="button" class="-mb-0.5 text-[10px]" :class="provinceCustomerSort.key === 'oppAmount' && provinceCustomerSort.direction === 'asc' ? 'text-blue-600' : 'text-gray-300 hover:text-gray-500'" @click.stop="setCustomerSort('oppAmount', 'asc')">▲</button>
                          <button type="button" class="-mt-0.5 text-[10px]" :class="provinceCustomerSort.key === 'oppAmount' && provinceCustomerSort.direction === 'desc' ? 'text-blue-600' : 'text-gray-300 hover:text-gray-500'" @click.stop="setCustomerSort('oppAmount', 'desc')">▼</button>
                        </span>
                      </span>
                    </th>
                    <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">
                      <span :class="customerSortHeaderClass('wonThisYear')">
                        今年成交
                        <span class="inline-flex flex-col leading-none">
                          <button type="button" class="-mb-0.5 text-[10px]" :class="provinceCustomerSort.key === 'wonThisYear' && provinceCustomerSort.direction === 'asc' ? 'text-blue-600' : 'text-gray-300 hover:text-gray-500'" @click.stop="setCustomerSort('wonThisYear', 'asc')">▲</button>
                          <button type="button" class="-mt-0.5 text-[10px]" :class="provinceCustomerSort.key === 'wonThisYear' && provinceCustomerSort.direction === 'desc' ? 'text-blue-600' : 'text-gray-300 hover:text-gray-500'" @click.stop="setCustomerSort('wonThisYear', 'desc')">▼</button>
                        </span>
                      </span>
                    </th>
                    <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">
                      <span :class="customerSortHeaderClass('lastActivity')">
                        最近拜访时间
                        <span class="inline-flex flex-col leading-none">
                          <button type="button" class="-mb-0.5 text-[10px]" :class="provinceCustomerSort.key === 'lastActivity' && provinceCustomerSort.direction === 'asc' ? 'text-blue-600' : 'text-gray-300 hover:text-gray-500'" @click.stop="setCustomerSort('lastActivity', 'asc')">▲</button>
                          <button type="button" class="-mt-0.5 text-[10px]" :class="provinceCustomerSort.key === 'lastActivity' && provinceCustomerSort.direction === 'desc' ? 'text-blue-600' : 'text-gray-300 hover:text-gray-500'" @click.stop="setCustomerSort('lastActivity', 'desc')">▼</button>
                        </span>
                      </span>
                    </th>
                  </tr>
                  <tr class="border-b border-gray-100 bg-white text-center text-xs text-gray-500">
                    <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-white px-1 py-1 text-center shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px"></th>
                    <th class="sticky left-[48px] z-40 border-b border-r border-gray-100 bg-white px-2.5 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:220px;min-width:220px;max-width:220px">
                      <div :ref="el => setProvinceCustomerFilterRef('name', el)" class="relative">
                        <button
                          type="button"
                          class="crm-filter-trigger h-6 w-full px-2 text-xs"
                          :class="{ 'is-active': provinceCustomerFilters.name, 'is-open': provinceCustomerDropdowns.name }"
                          @click="toggleProvinceCustomerFilter('name')"
                        >
                          <span class="crm-filter-value">{{ provinceCustomerFilters.name || '客户' }}</span>
                          <span v-if="provinceCustomerFilters.name" class="crm-filter-clear" @click.stop="clearProvinceCustomerFilter('name')">×</span>
                        </button>
                        <div v-if="provinceCustomerDropdowns.name" class="crm-filter-menu w-[240px]">
                          <div class="crm-filter-search-wrap">
                            <input
                              v-model.trim="provinceCustomerFilterSearch.name"
                              class="crm-filter-search"
                              placeholder="搜索客户"
                              @click.stop
                              @mousedown.stop
                              @keydown="onProvinceCustomerFilterKeydown($event, 'name')"
                            />
                          </div>
                          <button type="button" class="crm-filter-option justify-start" @click="applyProvinceCustomerTextFilter('name')">
                            <span class="truncate">筛选：{{ provinceCustomerFilterSearch.name || '全部客户' }}</span>
                          </button>
                        </div>
                      </div>
                    </th>
                    <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                      <div class="flex items-center justify-center gap-1">
                        <button
                          type="button"
                          disabled
                          class="crm-filter-trigger h-6 w-[88px] px-2 text-xs"
                          style="border-color:#d1d5db;background:#f3f4f6;color:#4b5563"
                        >
                          <span class="crm-filter-value">{{ activeProvinceCustomerList.province?.province || '省' }}</span>
                        </button>
                        <div :ref="el => setProvinceCustomerFilterRef('city', el)" class="relative">
                          <button
                            type="button"
                            class="crm-filter-trigger h-6 w-[88px] px-2 text-xs"
                            :class="{ 'is-active': provinceCustomerFilters.city, 'is-open': provinceCustomerDropdowns.city }"
                            @click="toggleProvinceCustomerFilter('city')"
                          >
                            <span class="crm-filter-value">{{ provinceCustomerFilterDisplay(provinceCustomerFilters.city, provinceCustomerCityOptions, '市') }}</span>
                            <span v-if="provinceCustomerFilters.city" class="crm-filter-clear" @click.stop="clearProvinceCustomerFilter('city')">×</span>
                          </button>
                          <div v-if="provinceCustomerDropdowns.city" class="crm-filter-menu w-[150px]">
                            <div class="crm-filter-search-wrap">
                              <input
                                v-model.trim="provinceCustomerFilterSearch.city"
                                class="crm-filter-search"
                                placeholder="搜索城市"
                                @click.stop
                                @mousedown.stop
                                @keydown="onProvinceCustomerFilterKeydown($event, 'city')"
                              />
                            </div>
                            <button
                              v-for="(option, index) in filteredProvinceCustomerOptions('city')"
                              :key="option.value"
                              type="button"
                              class="crm-filter-option justify-start"
                              :class="{ 'is-selected': provinceCustomerFilterActiveIndex.city === index }"
                              @click="setProvinceCustomerFilterValue('city', option.value)"
                            >
                              <span class="truncate">{{ option.label }}</span>
                            </button>
                            <div v-if="!filteredProvinceCustomerOptions('city').length" class="crm-filter-empty">无匹配城市</div>
                          </div>
                        </div>
                      </div>
                    </th>
                    <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                      <button
                        type="button"
                        disabled
                        class="crm-filter-trigger h-6 w-full px-2 text-xs"
                        style="border-color:#d1d5db;background:#f3f4f6;color:#4b5563"
                      >
                        <span class="crm-filter-value">{{ activeProvinceCustomerList.department?.name || '' }}</span>
                      </button>
                    </th>
                    <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                      <button
                        type="button"
                        disabled
                        class="crm-filter-trigger h-6 w-full px-2 text-xs"
                        style="border-color:#d1d5db;background:#f3f4f6;color:#4b5563"
                      >
                        <span class="crm-filter-value">{{ employeeLabel(activeProvinceCustomerList.employee) }}</span>
                      </button>
                    </th>
                    <th class="border-b border-gray-100 bg-white px-2.5 py-1 text-center text-[11px] font-semibold text-green-600">合计 {{ moneyWan(provinceCustomerSummary.wonAmount) }}</th>
                    <th class="border-b border-gray-100 bg-white px-2.5 py-1 text-center text-[11px] font-semibold text-gray-600">合计 {{ provinceCustomerSummary.oppCount }}</th>
                    <th class="border-b border-gray-100 bg-white px-2.5 py-1 text-center text-[11px] font-semibold text-gray-700">合计 {{ moneyWan(provinceCustomerSummary.oppAmount) }}</th>
                    <th class="border-b border-gray-100 bg-white px-2.5 py-1 text-center text-[11px] font-semibold text-blue-600">合计 {{ moneyWan(provinceCustomerSummary.wonThisYear) }}</th>
                    <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-if="customerListLoading && !provinceCustomers.length">
                    <td colspan="10" class="py-16 text-center text-gray-300">正在加载客户列表...</td>
                  </tr>
                  <tr v-else-if="customerListError">
                    <td colspan="10" class="py-16 text-center text-red-400">{{ customerListError }}</td>
                  </tr>
                  <tr v-else-if="!provinceCustomers.length">
                    <td colspan="10" class="py-16 text-center text-gray-300">暂无数据</td>
                  </tr>
                  <template v-else>
                    <tr
                      v-for="(row, index) in provinceCustomers"
                      :key="row.id || `${row.name}-${index}`"
                      class="customer-list-row group cursor-pointer border-t border-gray-50 transition-colors hover:bg-blue-50/40"
                      @click="event => rowClicked(event, () => openCustomerDetail(row))"
                    >
                      <td class="sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-2 text-center text-[11px] font-semibold text-slate-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:48px;min-width:48px;max-width:48px">{{ (provinceCustomerPage - 1) * customerPageSize + index + 1 }}</td>
                      <td class="sticky left-[48px] z-20 border-r border-gray-50 bg-white px-3 py-2 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:220px;min-width:220px;max-width:220px">
                        <div class="crm-line-clamp-3 text-[13px] font-semibold leading-5 text-blue-700" :title="row.name">{{ row.name }}</div>
                      </td>
                      <td class="whitespace-nowrap px-2.5 py-2 text-gray-600"><div class="crm-scroll-x" style="--crm-scroll-width: 9rem" :title="`${row.province || ''} ${row.city || ''}`"><span class="crm-scroll-x__inner">{{ row.province }} {{ row.city }}</span></div></td>
                      <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-600"><div class="crm-scroll-x mx-auto" style="--crm-scroll-width: 8rem" :title="row.department"><span class="crm-scroll-x__inner">{{ row.department }}</span></div></td>
                      <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-600">{{ row.owner }}</td>
                      <td class="whitespace-nowrap px-3 py-2 text-right font-medium tabular-nums" :class="row.wonAmount > 0 ? 'text-green-600' : 'text-gray-600'">{{ moneyWan(row.wonAmount) }}</td>
                      <td class="whitespace-nowrap px-3 py-2 text-right font-medium tabular-nums text-gray-600">{{ row.oppCount }}</td>
                      <td class="whitespace-nowrap px-3 py-2 text-right font-medium tabular-nums text-gray-600">{{ moneyWan(row.oppAmount) }}</td>
                      <td class="whitespace-nowrap px-3 py-2 text-right font-medium tabular-nums" :class="row.wonThisYear > 0 ? 'text-blue-600' : 'text-gray-600'">{{ moneyWan(row.wonThisYear) }}</td>
                      <td class="whitespace-nowrap px-2.5 py-2 text-center text-gray-500"><div class="crm-scroll-x" style="--crm-scroll-width: 9rem" :title="row.lastActivity || '-'"><span class="crm-scroll-x__inner">{{ row.lastActivity || '-' }}</span></div></td>
                    </tr>
                  </template>
                </tbody>
              </table>
            </div>

            <div class="relative flex shrink-0 items-center justify-center rounded-b-xl border-t border-gray-100 bg-white px-4 py-2">
              <div class="absolute left-4 hidden text-xs text-gray-500 sm:block">共 <span class="font-medium text-gray-700">{{ provinceCustomerTotal }}</span> 条 · 每页 {{ customerPageSize }} 条</div>
              <div class="flex items-center gap-1 rounded-md border border-gray-100 bg-gray-50 p-0.5">
                <button class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="provinceCustomerPage <= 1 || customerListLoading" @click="loadProvinceCustomerPage(provinceCustomerPage - 1)">上一页</button>
                <template v-for="(page, index) in pageNumbers(provinceCustomerTotalPages, provinceCustomerPage)" :key="`${page}-${index}`">
                  <span v-if="page === '...'" class="px-1.5 py-1 text-xs text-gray-400">...</span>
                  <button v-else class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all" :class="page === provinceCustomerPage ? 'bg-white text-blue-600 shadow-sm ring-1 ring-gray-200/50' : 'text-gray-600 hover:bg-white hover:text-blue-600'" :disabled="customerListLoading" @click="loadProvinceCustomerPage(page)">{{ page }}</button>
                </template>
                <button class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="provinceCustomerPage >= provinceCustomerTotalPages || customerListLoading" @click="loadProvinceCustomerPage(provinceCustomerPage + 1)">下一页</button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </Teleport>

  <Teleport to="body">
    <div
      v-if="provinceTooltip.visible"
      class="pointer-events-none fixed z-[1000] w-[220px] rounded-md border border-slate-200 bg-white text-left text-xs text-slate-600 shadow-lg"
      :style="{ left: `${provinceTooltip.x}px`, top: `${provinceTooltip.y}px` }"
    >
      <div class="flex items-center justify-between gap-3 border-b border-slate-100 px-3 py-2">
        <span class="truncate font-semibold text-slate-800">{{ provinceTooltip.province?.province || '-' }}</span>
        <span class="shrink-0 font-semibold text-blue-700">{{ provinceTooltip.province?.count || 0 }}</span>
      </div>
      <div class="max-h-[360px] overflow-hidden px-3 py-2">
        <div v-if="tooltipCities(provinceTooltip.province).length" class="space-y-1">
          <div v-for="city in tooltipCities(provinceTooltip.province)" :key="city.city" class="flex items-center justify-between gap-4">
            <span class="min-w-0 truncate">{{ city.city }}</span>
            <span class="shrink-0 font-semibold text-slate-900">{{ city.count }}</span>
          </div>
        </div>
        <div v-else class="text-slate-400">暂无城市数据</div>
      </div>
    </div>
  </Teleport>

  <CrmCustomerManagement
    ref="customerDetailComponentRef"
    v-if="customerDetailDrawerOpen"
    drawer-only
    :detail-target="customerDetailTarget"
    @detail-target-consumed="customerDetailTarget = null"
    @close="handleCustomerDetailClose"
  />
</template>
