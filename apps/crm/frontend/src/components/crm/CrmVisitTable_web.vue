<script setup>
import { visitPeopleLabel, expandVisitParticipants, visitMatchesDepartment, visitPersonDepartments } from './visit-counting_web.js';
import { filterEmployeeOptions, visitEmployeeSearchDirectory } from './employee-search.js';
import { regionOptions, matchesRegion, useRegionDirectory } from './region-directory.js';
useRegionDirectory();
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { RotateCcw, Trash2, X } from '@lucide/vue';
import { keepKeyboardHighlightVisible, resetKeyboardMenuScroll } from './keyboard-scroll_web.js';
import { createDepartmentOrderMap, departmentOrderValue, sortDepartmentNamesByOrder, sortDepartmentsByOrder } from './department-order_web.js';
import { GLOBAL_FILTER_DISMISS_EVENT } from '@/router-lite';

const props = defineProps({
  visits: {
    type: Array,
    default: () => [],
  },
  customers: {
    type: Array,
    default: () => [],
  },
  salespeople: {
    type: Array,
    default: () => [],
  },
  departmentOrder: {
    type: Array,
    default: () => [],
  },
  deletedIds: {
    type: Object,
    default: () => new Set(),
  },
  pageSize: {
    type: Number,
    default: 20,
  },
  fixedCustomerId: {
    type: String,
    default: '',
  },
  fixedCustomerName: {
    type: String,
    default: '',
  },
  hideCustomerColumn: {
    type: Boolean,
    default: false,
  },
  showToolbar: {
    type: Boolean,
    default: true,
  },
});

const visitorSearchDirectory = computed(() => visitEmployeeSearchDirectory(props.visits, props.salespeople));

const emit = defineEmits(['row-click']);

const now = new Date();
const defaultYear = String(now.getFullYear());
const listSearchCustomer = ref('');
const listSearchVisitor = ref('');
const listFilterYear = ref(defaultYear);
const listFilterMonth = ref('');
const listFilterDay = ref('');
const listFilterDept = ref('');
const listFilterProvince = ref('');
const listFilterCity = ref('');
const listFilterEmptyResult = ref(false);
const yearOptionSearch = ref('');
const monthOptionSearch = ref('');
const dayOptionSearch = ref('');
const customerOptionSearch = ref('');
const deptOptionSearch = ref('');
const visitorOptionSearch = ref('');
const provinceOptionSearch = ref('');
const cityOptionSearch = ref('');
const customerSearchInput = ref(null);
const visitorSearchInput = ref(null);
const provinceSearchInput = ref(null);
const citySearchInput = ref(null);
const openHeaderFilter = ref('');
const headerActiveIndex = reactive({ year: 0, month: 0, day: 0, customer: 0, dept: 0, visitor: 0, province: 0, city: 0 });
const listPage = ref(1);
const listDragged = ref(false);
const recycleMode = ref(false);
const recycleButtonClass = computed(() => [
  'flex h-8 shrink-0 items-center gap-1.5 rounded-md border px-3 text-sm font-semibold transition-all disabled:cursor-not-allowed disabled:opacity-60',
  recycleMode.value
    ? 'border-red-300 bg-red-50 text-red-700 shadow-[0_0_0_3px_rgba(248,113,113,0.18),0_8px_22px_rgba(248,113,113,0.22)] ring-1 ring-red-200'
    : 'border-slate-300 bg-white text-slate-700 shadow-sm hover:border-slate-400 hover:bg-slate-50',
]);

const fixedCustomerLabel = computed(() => props.fixedCustomerName || '');
const hasFixedCustomer = computed(() => Boolean(props.fixedCustomerId || props.fixedCustomerName));
const departmentOrderMap = computed(() => createDepartmentOrderMap(props.departmentOrder));

function isDeleted(id) {
  return props.deletedIds?.has?.(id) || false;
}

function getVisitCustomer(visit) {
  return props.customers.find(c => c.id === visit.customerId || c.name === visit.customerName);
}

function visitProvince(visit) {
  return String(visit?.province || getVisitCustomer(visit)?.province || '').trim();
}

function visitCity(visit) {
  return String(visit?.city || getVisitCustomer(visit)?.city || '').trim();
}

function getVisitor(name) {
  const normalizedName = String(name || '').trim();
  if (!normalizedName) return null;
  return props.salespeople.find(s => s.name === normalizedName || s.rawName === normalizedName) || null;
}

function salespersonName(person) {
  return String(person?.name || person?.rawName || '').trim();
}

function visitorDepartments(name) {
  const visitor = getVisitor(name);
  if (!visitor) return [];
  return sortDepartmentsByOrder(visitPersonDepartments(visitor), departmentOrderMap.value);
}

function visitorDepartmentOrderValue(name) {
  const departmentNames = sortDepartmentNamesByOrder([...new Set([
    ...visitorDepartments(name).map(department => department.name),
    ...expandVisitParticipants(baseVisitList.value, props.salespeople)
      .filter(visit => String(visit.visitor || '').trim() === String(name || '').trim())
      .flatMap(visit => visit.departments.map(department => department.name)),
  ].filter(Boolean))], departmentOrderMap.value);
  if (!departmentNames.length) return 10_000_000;
  return departmentOrderValue({ name: departmentNames[0] }, departmentOrderMap.value);
}

function sortVisitorNamesByDepartmentOrder(names = []) {
  return [...new Set((Array.isArray(names) ? names : []).map(name => String(name || '').trim()).filter(Boolean))]
    .sort((a, b) => {
      const orderDiff = visitorDepartmentOrderValue(a) - visitorDepartmentOrderValue(b);
      if (orderDiff !== 0) return orderDiff;
      return a.localeCompare(b, 'zh-Hans-CN');
    });
}

function visitMatchesDept(visit, dept) {
  return visitMatchesDepartment(visit, dept, props.salespeople, listSearchVisitor.value);
}

function getVisitDept(visit) {
  return [...new Set(expandVisitParticipants([visit], props.salespeople)
    .flatMap(person => person.departments.map(department => department.name)))].join(' / ') || '-';
}

const baseVisitList = computed(() => {
  const rows = props.visits.filter(visit => recycleMode.value === isDeleted(visit.id));
  if (!hasFixedCustomer.value) return rows;
  return rows.filter(v =>
    (props.fixedCustomerId && v.customerId === props.fixedCustomerId) ||
    (props.fixedCustomerName && v.customerName === props.fixedCustomerName)
  );
});

const availableYears = computed(() => {
  const years = [...new Set(baseVisitList.value.map(v => v.startTime?.slice(0, 4)).filter(Boolean))].sort();
  return years.length ? years : [defaultYear];
});
const listDaysInMonth = computed(() => listFilterYear.value && listFilterMonth.value ? new Date(Number(listFilterYear.value), Number(listFilterMonth.value), 0).getDate() : 31);
const visitorNamesInData = computed(() => new Set(expandVisitParticipants(baseVisitList.value, props.salespeople).map(v => v.visitor).filter(Boolean)));
const activeSalespeopleInData = computed(() => props.salespeople.filter(sp => visitorNamesInData.value.has(sp.name)));
const allVisitorNames = computed(() => {
  const names = new Set();
  props.salespeople.forEach(person => {
    const name = salespersonName(person);
    if (name) names.add(name);
  });
  expandVisitParticipants(baseVisitList.value, props.salespeople).forEach(visit => {
    const name = String(visit.visitor || '').trim();
    if (name) names.add(name);
  });
  return sortVisitorNamesByDepartmentOrder([...names]);
});
const savedVisitDepts = computed(() => expandVisitParticipants(baseVisitList.value, props.salespeople).flatMap(person => person.departments.map(department => department.name)));
const allDepts = computed(() => sortDepartmentNamesByOrder([...new Set([
  ...activeSalespeopleInData.value.flatMap(sp => visitorDepartments(sp.name).map(department => department.name)),
  ...savedVisitDepts.value,
].filter(Boolean))], departmentOrderMap.value));
const allCustomerNames = computed(() => [...new Set(baseVisitList.value.map(v => v.customerName).filter(Boolean))]);
const allVisitProvinces = computed(() => regionOptions().map(row => row.value));
const allVisitCities = computed(() => listFilterProvince.value ? regionOptions('city', listFilterProvince.value).map(row => row.value) : []);

const yearFilterOptions = computed(() => availableYears.value.map(y => ({ value: y, label: y })));
const monthFilterOptions = computed(() => Array.from({ length: 12 }, (_, i) => ({ value: String(i + 1), label: String(i + 1) })));
const dayFilterOptions = computed(() => Array.from({ length: listDaysInMonth.value }, (_, i) => ({ value: String(i + 1), label: String(i + 1) })));
const customerFilterOptions = computed(() => allCustomerNames.value.map(name => ({ value: name, label: name })));
const visitorFilterOptions = computed(() => {
  const names = listFilterDept.value
    ? allVisitorNames.value.filter(name => (
      visitorDepartments(name).some(department => department.name === listFilterDept.value)
      || baseVisitList.value.some(visit => visitMatchesDepartment(visit, listFilterDept.value, props.salespeople, name))
    ))
    : allVisitorNames.value;
  return sortVisitorNamesByDepartmentOrder(names).map(name => ({ value: name, label: name }));
});
const deptFilterOptions = computed(() => allDepts.value.map(dept => ({ value: dept, label: dept })));
const provinceFilterOptions = computed(() => regionOptions());
const cityFilterOptions = computed(() => listFilterProvince.value ? regionOptions('city', listFilterProvince.value) : []);

const filteredYearFilterOptions = computed(() => {
  const q = yearOptionSearch.value.trim().toLowerCase();
  return yearFilterOptions.value.filter(option => !q || option.label.toLowerCase().includes(q));
});
const filteredMonthFilterOptions = computed(() => {
  const q = monthOptionSearch.value.trim().toLowerCase();
  return monthFilterOptions.value.filter(option => !q || option.label.toLowerCase().includes(q));
});
const filteredDayFilterOptions = computed(() => {
  const q = dayOptionSearch.value.trim().toLowerCase();
  return dayFilterOptions.value.filter(option => !q || option.label.toLowerCase().includes(q));
});
const filteredCustomerFilterOptions = computed(() => {
  const q = customerOptionSearch.value.trim().toLowerCase();
  return customerFilterOptions.value.filter(option => !q || option.label.toLowerCase().includes(q));
});
const filteredDeptFilterOptions = computed(() => {
  const q = deptOptionSearch.value.trim().toLowerCase();
  return deptFilterOptions.value.filter(option => !q || option.label.toLowerCase().includes(q));
});
const filteredVisitorFilterOptions = computed(() => {
  const q = visitorOptionSearch.value.trim().toLowerCase();
  return filterEmployeeOptions(visitorFilterOptions.value, q, visitorSearchDirectory.value);
});
const filteredProvinceFilterOptions = computed(() => {
  const q = provinceOptionSearch.value.trim().toLowerCase();
  return provinceFilterOptions.value.filter(option => !q || matchesRegion(q, option.value));
});
const filteredCityFilterOptions = computed(() => {
  const q = cityOptionSearch.value.trim().toLowerCase();
  return cityFilterOptions.value.filter(option => !q || matchesRegion(q, option.value, 'city', listFilterProvince.value));
});

function headerOptionsFor(key) {
  if (key === 'year') return filteredYearFilterOptions.value;
  if (key === 'month') return filteredMonthFilterOptions.value;
  if (key === 'day') return filteredDayFilterOptions.value;
  if (key === 'customer') return filteredCustomerFilterOptions.value;
  if (key === 'dept') return filteredDeptFilterOptions.value;
  if (key === 'visitor') return filteredVisitorFilterOptions.value;
  if (key === 'province') return filteredProvinceFilterOptions.value;
  if (key === 'city') return filteredCityFilterOptions.value;
  return [];
}

function clampHeaderActiveIndex(key) {
  const options = headerOptionsFor(key);
  headerActiveIndex[key] = options.length
    ? Math.min(Math.max(headerActiveIndex[key] || 0, 0), options.length - 1)
    : 0;
}

function resetHeaderActiveIndex(key) {
  headerActiveIndex[key] = 0;
  resetKeyboardMenuScroll();
}

function filterContainerInput(key) {
  return document.querySelector(`[data-visit-filter-key="${key}"] .crm-filter-search`);
}

function onHeaderSearchKeydown(event, key) {
  if (!['ArrowDown', 'ArrowUp', 'Enter'].includes(event.key)) return;
  const options = headerOptionsFor(key);
  if (!options.length) return;
  clampHeaderActiveIndex(key);
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    headerActiveIndex[key] = Math.min(options.length - 1, (headerActiveIndex[key] || 0) + 1);
    keepKeyboardHighlightVisible(event, headerActiveIndex[key]);
    return;
  }
  if (event.key === 'ArrowUp') {
    event.preventDefault();
    headerActiveIndex[key] = Math.max(0, (headerActiveIndex[key] || 0) - 1);
    keepKeyboardHighlightVisible(event, headerActiveIndex[key]);
    return;
  }
  event.preventDefault();
  setHeaderFilter(key, options[headerActiveIndex[key] || 0].value);
}

function headerFilterLabel(value, options, fallback = '') {
  return options.find(option => option.value === value)?.label || fallback;
}

function focusHeaderSearch(key) {
  nextTick(() => {
    const inputMap = {
      customer: customerSearchInput.value,
      dept: filterContainerInput('dept'),
      visitor: visitorSearchInput.value,
      province: provinceSearchInput.value,
      city: citySearchInput.value,
      year: filterContainerInput('year'),
      month: filterContainerInput('month'),
      day: filterContainerInput('day'),
    };
    const input = inputMap[key];
    input?.focus();
    input?.select?.();
  });
}

function toggleHeaderFilter(key, disabled = false) {
  if (disabled || (key === 'customer' && hasFixedCustomer.value)) return;
  if (openHeaderFilter.value !== key) {
    if (key === 'year') yearOptionSearch.value = '';
    if (key === 'month') monthOptionSearch.value = '';
    if (key === 'day') dayOptionSearch.value = '';
    if (key === 'customer') customerOptionSearch.value = '';
    if (key === 'dept') deptOptionSearch.value = '';
    if (key === 'visitor') visitorOptionSearch.value = '';
    if (key === 'province') provinceOptionSearch.value = '';
    if (key === 'city') cityOptionSearch.value = '';
  }
  openHeaderFilter.value = openHeaderFilter.value === key ? '' : key;
  if (openHeaderFilter.value === key && ['year', 'month', 'day', 'customer', 'dept', 'visitor', 'province', 'city'].includes(key)) {
    resetHeaderActiveIndex(key);
    focusHeaderSearch(key);
  }
}

function setHeaderFilter(key, value) {
  if (key === 'year') listFilterYear.value = value;
  if (key === 'month') listFilterMonth.value = value;
  if (key === 'day') listFilterDay.value = value;
  if (key === 'customer' && !hasFixedCustomer.value) listSearchCustomer.value = value;
  if (key === 'visitor') listSearchVisitor.value = value;
  if (key === 'dept') listFilterDept.value = value;
  if (key === 'province') {
    listFilterProvince.value = value;
    listFilterCity.value = '';
    provinceOptionSearch.value = '';
    if (value) {
      openHeaderFilter.value = 'city';
      cityOptionSearch.value = '';
      resetHeaderActiveIndex('city');
      focusHeaderSearch('city');
    } else {
      openHeaderFilter.value = '';
    }
    listPage.value = 1;
    return;
  }
  if (key === 'city') {
    listFilterCity.value = value;
    cityOptionSearch.value = '';
  }
  openHeaderFilter.value = '';
  listPage.value = 1;
}

function clearHeaderFilter(key) {
  if (key === 'customer' && hasFixedCustomer.value) return;
  setHeaderFilter(key, '');
  if (key === 'year') {
    yearOptionSearch.value = '';
    listFilterMonth.value = '';
    listFilterDay.value = '';
  }
  if (key === 'month') {
    monthOptionSearch.value = '';
    listFilterDay.value = '';
  }
  if (key === 'day') {
    dayOptionSearch.value = '';
  }
  if (key === 'province') {
    listFilterCity.value = '';
    provinceOptionSearch.value = '';
    cityOptionSearch.value = '';
  }
  if (key === 'city') {
    cityOptionSearch.value = '';
  }
}

function closeHeaderFilterOnOutside(event) {
  if (!event.target?.closest?.('[data-visit-filter]')) {
    openHeaderFilter.value = '';
  }
}

function handleGlobalFilterDismiss() {
  openHeaderFilter.value = '';
}

function toggleRecycleMode() {
  recycleMode.value = !recycleMode.value;
  openHeaderFilter.value = '';
  listPage.value = 1;
}

const filteredVisitList = computed(() => {
  return baseVisitList.value.filter(v => {
    const matchCustomer = hasFixedCustomer.value || !listSearchCustomer.value.trim() || v.customerName.includes(listSearchCustomer.value.trim());
    const matchVisitor = !listSearchVisitor.value.trim() || visitPeopleLabel(v).includes(listSearchVisitor.value.trim());
    const matchYear = !listFilterYear.value || v.startTime.startsWith(listFilterYear.value);
    const matchMonth = !listFilterMonth.value || v.startTime.slice(5, 7) === listFilterMonth.value.padStart(2, '0');
    const matchDay = !listFilterDay.value || v.startTime.slice(8, 10) === listFilterDay.value.padStart(2, '0');
    const matchDept = visitMatchesDept(v, listFilterDept.value);
    const matchProvince = !listFilterProvince.value || visitProvince(v) === listFilterProvince.value;
    const matchCity = !listFilterCity.value || visitCity(v) === listFilterCity.value;
    const matchEmpty = !listFilterEmptyResult.value || !v.result || v.result.trim() === '';
    return matchCustomer && matchVisitor && matchYear && matchMonth && matchDay && matchDept && matchProvince && matchCity && matchEmpty;
  });
});

function resetListFilters() {
  listSearchCustomer.value = '';
  listSearchVisitor.value = '';
  listFilterYear.value = defaultYear;
  listFilterMonth.value = '';
  listFilterDay.value = '';
  listFilterDept.value = '';
  listFilterProvince.value = '';
  listFilterCity.value = '';
  listFilterEmptyResult.value = false;
  listPage.value = 1;
}

const activeFilterCount = computed(() => [
  listFilterYear.value !== defaultYear ? listFilterYear.value : '',
  listFilterMonth.value,
  listFilterDay.value,
  listFilterDept.value,
  listFilterProvince.value,
  listFilterCity.value,
  hasFixedCustomer.value ? '' : listSearchCustomer.value,
  listSearchVisitor.value,
  listFilterEmptyResult.value ? 'empty' : '',
].filter(Boolean).length);

const totalListPages = computed(() => Math.max(1, Math.ceil(filteredVisitList.value.length / props.pageSize)));
const pagedVisitList = computed(() => filteredVisitList.value.slice((listPage.value - 1) * props.pageSize, listPage.value * props.pageSize));
const listPageNumbers = computed(() => {
  const total = totalListPages.value;
  const page = listPage.value;
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  if (page <= 4) return [1, 2, 3, 4, 5, '...', total];
  if (page >= total - 3) return [1, '...', total - 4, total - 3, total - 2, total - 1, total];
  return [1, '...', page - 1, page, page + 1, '...', total];
});

watch([listSearchCustomer, listSearchVisitor, listFilterYear, listFilterMonth, listFilterDay, listFilterDept, listFilterProvince, listFilterCity, listFilterEmptyResult, recycleMode], () => {
  listPage.value = 1;
});
watch(totalListPages, total => {
  if (listPage.value > total) listPage.value = total;
});
watch(listFilterYear, value => {
  if (!value) {
    listFilterMonth.value = '';
    listFilterDay.value = '';
  }
});
watch(listFilterMonth, value => {
  if (!value) {
    listFilterDay.value = '';
  } else if (Number(listFilterDay.value) > listDaysInMonth.value) {
    listFilterDay.value = '';
  }
});
watch(listFilterProvince, value => {
  if (!value || !allVisitCities.value.includes(listFilterCity.value)) {
    listFilterCity.value = '';
  }
});
watch(listFilterDept, () => {
  if (listSearchVisitor.value && !visitorFilterOptions.value.some(option => option.value === listSearchVisitor.value)) {
    listSearchVisitor.value = '';
  }
});
watch(yearOptionSearch, () => resetHeaderActiveIndex('year'));
watch(monthOptionSearch, () => resetHeaderActiveIndex('month'));
watch(dayOptionSearch, () => resetHeaderActiveIndex('day'));
watch(customerOptionSearch, () => resetHeaderActiveIndex('customer'));
watch(deptOptionSearch, () => resetHeaderActiveIndex('dept'));
watch(visitorOptionSearch, () => resetHeaderActiveIndex('visitor'));
watch(provinceOptionSearch, () => resetHeaderActiveIndex('province'));
watch(cityOptionSearch, () => resetHeaderActiveIndex('city'));
watch(filteredCustomerFilterOptions, () => clampHeaderActiveIndex('customer'));
watch(filteredYearFilterOptions, () => clampHeaderActiveIndex('year'));
watch(filteredMonthFilterOptions, () => clampHeaderActiveIndex('month'));
watch(filteredDayFilterOptions, () => clampHeaderActiveIndex('day'));
watch(filteredDeptFilterOptions, () => clampHeaderActiveIndex('dept'));
watch(filteredVisitorFilterOptions, () => clampHeaderActiveIndex('visitor'));
watch(filteredProvinceFilterOptions, () => clampHeaderActiveIndex('province'));
watch(filteredCityFilterOptions, () => clampHeaderActiveIndex('city'));
watch(() => [props.fixedCustomerId, props.fixedCustomerName], () => {
  listSearchCustomer.value = '';
  listPage.value = 1;
});

onMounted(() => {
  document.addEventListener('mousedown', closeHeaderFilterOnOutside);
  window.addEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
});

onBeforeUnmount(() => {
  document.removeEventListener('mousedown', closeHeaderFilterOnOutside);
  window.removeEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
});

function handleListMouseDown(event) {
  if (event.target?.closest?.('button,input,textarea,select')) return;
  const el = event.currentTarget;
  el.dataset.isDown = 'true';
  el.dataset.dragged = 'false';
  el.dataset.startX = String(event.pageX);
  el.dataset.scrollLeft = String(el.scrollLeft);
  listDragged.value = false;
}

function handleListMouseLeave(event) {
  event.currentTarget.dataset.isDown = 'false';
  if (event.currentTarget.dataset.dragged === 'true') {
    window.setTimeout(() => {
      event.currentTarget.dataset.dragged = 'false';
      listDragged.value = false;
    }, 80);
  }
}

function handleListMouseUp(event) {
  event.currentTarget.dataset.isDown = 'false';
  if (event.currentTarget.dataset.dragged === 'true') {
    window.setTimeout(() => {
      event.currentTarget.dataset.dragged = 'false';
      listDragged.value = false;
    }, 80);
  }
}

function handleListMouseMove(event) {
  const el = event.currentTarget;
  if (el.dataset.isDown !== 'true') return;
  const startX = Number(el.dataset.startX || 0);
  const scrollLeft = Number(el.dataset.scrollLeft || 0);
  const walk = (event.pageX - startX) * 1.2;
  if (Math.abs(walk) > 5) {
    el.dataset.dragged = 'true';
    listDragged.value = true;
  }
  el.scrollLeft = scrollLeft - walk;
}

function openRow(event, visit) {
  const container = event.currentTarget.closest('.visit-list-scroll');
  if (container?.dataset.dragged === 'true' || listDragged.value) {
    if (container) container.dataset.dragged = 'false';
    listDragged.value = false;
    return;
  }
  emit('row-click', visit);
}
</script>

<template>
  <div class="visit-list-panel flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
    <div v-if="showToolbar" class="visit-list-toolbar flex items-center justify-between gap-3 border-b border-slate-200 px-3 py-2">
      <div class="min-w-0 flex-1"></div>
      <div class="flex shrink-0 items-center gap-2">
        <button :class="recycleButtonClass" @click="toggleRecycleMode">
          <Trash2 class="h-4 w-4" /> {{ recycleMode ? '回收站已选中' : '回收站' }}
        </button>
        <button v-if="activeFilterCount > 0" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:border-amber-500 hover:bg-amber-600" @click="resetListFilters">
          <X class="h-4 w-4" /> 重置
        </button>
        <slot name="actions" :active-filter-count="activeFilterCount" :reset="resetListFilters">
          <span class="hidden"></span>
        </slot>
      </div>
    </div>
    <div v-else class="visit-list-toolbar flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-3 py-2">
      <div class="text-xs text-gray-500">共 <span class="font-medium text-gray-700">{{ filteredVisitList.length }}</span> 条</div>
      <div class="flex shrink-0 items-center gap-2">
        <button :class="recycleButtonClass" @click="toggleRecycleMode">
          <Trash2 class="h-4 w-4" /> {{ recycleMode ? '回收站已选中' : '回收站' }}
        </button>
        <button v-if="activeFilterCount > 0" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:border-amber-500 hover:bg-amber-600" @click="resetListFilters">
          <X class="h-4 w-4" /> 重置
        </button>
      </div>
    </div>

    <div
      class="visit-list-scroll relative min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing"
      style="scrollbar-width:none"
      @mousedown="handleListMouseDown"
      @mouseleave="handleListMouseLeave"
      @mouseup="handleListMouseUp"
      @mousemove="handleListMouseMove"
    >
      <table class="visit-grid-table visit-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm">
        <colgroup>
          <col style="width:48px;min-width:48px" />
          <col style="width:172px;min-width:172px" />
          <col v-if="!hideCustomerColumn" style="width:190px;min-width:190px" />
          <col style="width:110px;min-width:110px" />
          <col style="width:96px;min-width:96px" />
          <col style="width:220px;min-width:220px" />
          <col style="width:100px;min-width:100px" />
          <col style="width:240px;min-width:240px" />
          <col style="width:240px;min-width:240px" />
        </colgroup>
        <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
          <tr class="border-b border-gray-100 bg-gray-50 text-center text-xs uppercase tracking-wide text-gray-500">
            <th class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 py-1.5 text-center font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px">序号</th>
            <th class="sticky left-[48px] z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:172px;min-width:172px;max-width:172px">日期</th>
            <th v-if="!hideCustomerColumn" class="sticky left-[220px] z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:190px;min-width:190px;max-width:190px">客户名称</th>
            <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold" style="width:110px;min-width:110px">部门</th>
            <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold" style="width:96px;min-width:96px">拜访人</th>
            <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold" style="width:220px;min-width:220px">定位</th>
            <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold" style="width:100px;min-width:100px">拜访目的</th>
            <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold" style="width:240px;min-width:240px">备注</th>
            <th class="whitespace-nowrap border-b border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold" style="width:240px;min-width:240px">拜访结果</th>
          </tr>
          <tr class="border-b border-gray-100 bg-white text-center text-xs text-gray-500">
            <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-white px-1 py-1 text-center shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px"></th>
            <th class="sticky left-[48px] z-40 border-b border-r border-gray-100 bg-white px-2.5 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:172px;min-width:172px;max-width:172px">
              <div class="flex items-center justify-center gap-1">
                <div data-visit-filter data-visit-filter-key="year" class="relative" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-6 w-[54px] text-xs" :class="{ 'is-active': listFilterYear, 'is-open': openHeaderFilter === 'year' }" @click="toggleHeaderFilter('year')">
                    <span class="crm-filter-value">{{ headerFilterLabel(listFilterYear, yearFilterOptions, '年') }}</span>
                    <span v-if="listFilterYear" class="crm-filter-clear" @click.stop="clearHeaderFilter('year')">x</span>
                  </button>
                  <div v-if="openHeaderFilter === 'year'" class="crm-filter-menu w-[72px]">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="yearOptionSearch" class="crm-filter-search" placeholder="搜索年份" @click.stop @mousedown.stop @keydown="onHeaderSearchKeydown($event, 'year')" />
                    </div>
                    <button v-for="(option, index) in filteredYearFilterOptions" :key="option.value || 'year-empty'" type="button" class="crm-filter-option" :class="{ 'is-selected': headerActiveIndex.year === index }" @click="setHeaderFilter('year', option.value)">
                      {{ option.label }}
                    </button>
                    <div v-if="!filteredYearFilterOptions.length" class="crm-filter-empty">无匹配年份</div>
                  </div>
                </div>
                <div data-visit-filter data-visit-filter-key="month" class="relative" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-6 w-[38px] text-xs" :disabled="!listFilterYear" :class="{ 'is-active': listFilterMonth, 'is-open': openHeaderFilter === 'month' }" @click="toggleHeaderFilter('month', !listFilterYear)">
                    <span class="crm-filter-value">{{ headerFilterLabel(listFilterMonth, monthFilterOptions, '月') }}</span>
                    <span v-if="listFilterMonth" class="crm-filter-clear" @click.stop="clearHeaderFilter('month')">x</span>
                  </button>
                  <div v-if="openHeaderFilter === 'month'" class="crm-filter-menu w-[54px]">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="monthOptionSearch" class="crm-filter-search" placeholder="搜索月份" @click.stop @mousedown.stop @keydown="onHeaderSearchKeydown($event, 'month')" />
                    </div>
                    <button v-for="(option, index) in filteredMonthFilterOptions" :key="option.value || 'month-empty'" type="button" class="crm-filter-option" :class="{ 'is-selected': headerActiveIndex.month === index }" @click="setHeaderFilter('month', option.value)">
                      {{ option.label }}
                    </button>
                    <div v-if="!filteredMonthFilterOptions.length" class="crm-filter-empty">无匹配月份</div>
                  </div>
                </div>
                <div data-visit-filter data-visit-filter-key="day" class="relative" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-6 w-[38px] text-xs" :disabled="!listFilterMonth" :class="{ 'is-active': listFilterDay, 'is-open': openHeaderFilter === 'day' }" @click="toggleHeaderFilter('day', !listFilterMonth)">
                    <span class="crm-filter-value">{{ headerFilterLabel(listFilterDay, dayFilterOptions, '日') }}</span>
                    <span v-if="listFilterDay" class="crm-filter-clear" @click.stop="clearHeaderFilter('day')">x</span>
                  </button>
                  <div v-if="openHeaderFilter === 'day'" class="crm-filter-menu w-[54px]">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="dayOptionSearch" class="crm-filter-search" placeholder="搜索日期" @click.stop @mousedown.stop @keydown="onHeaderSearchKeydown($event, 'day')" />
                    </div>
                    <button v-for="(option, index) in filteredDayFilterOptions" :key="option.value || 'day-empty'" type="button" class="crm-filter-option" :class="{ 'is-selected': headerActiveIndex.day === index }" @click="setHeaderFilter('day', option.value)">
                      {{ option.label }}
                    </button>
                    <div v-if="!filteredDayFilterOptions.length" class="crm-filter-empty">无匹配日期</div>
                  </div>
                </div>
              </div>
            </th>
            <th v-if="!hideCustomerColumn" class="sticky left-[220px] z-40 border-b border-r border-gray-100 bg-white px-2.5 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:190px;min-width:190px;max-width:190px">
              <div data-visit-filter data-visit-filter-key="customer" class="relative" @mousedown.stop @click.stop>
                <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :disabled="hasFixedCustomer" :class="{ 'is-active': hasFixedCustomer || listSearchCustomer, 'is-open': openHeaderFilter === 'customer' }" @click="toggleHeaderFilter('customer')">
                  <span class="crm-filter-value">{{ hasFixedCustomer ? fixedCustomerLabel : headerFilterLabel(listSearchCustomer, customerFilterOptions) }}</span>
                  <span v-if="listSearchCustomer && !hasFixedCustomer" class="crm-filter-clear" @click.stop="clearHeaderFilter('customer')">x</span>
                </button>
                <div v-if="openHeaderFilter === 'customer'" class="crm-filter-menu w-[240px]">
                  <div class="crm-filter-search-wrap">
                    <input ref="customerSearchInput" v-model.trim="customerOptionSearch" class="crm-filter-search" placeholder="搜索客户" @click.stop @mousedown.stop @keydown="onHeaderSearchKeydown($event, 'customer')" />
                  </div>
                  <button v-for="(option, index) in filteredCustomerFilterOptions" :key="option.value || 'customer-empty'" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': headerActiveIndex.customer === index }" @click="setHeaderFilter('customer', option.value)">
                    <span class="truncate">{{ option.label }}</span>
                  </button>
                  <div v-if="!filteredCustomerFilterOptions.length" class="crm-filter-empty">无匹配客户</div>
                </div>
              </div>
            </th>
            <th class="border-b border-gray-100 bg-white px-2.5 py-1">
              <div data-visit-filter data-visit-filter-key="dept" class="relative" @mousedown.stop @click.stop>
                <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': listFilterDept, 'is-open': openHeaderFilter === 'dept' }" @click="toggleHeaderFilter('dept')">
                  <span class="crm-filter-value">{{ headerFilterLabel(listFilterDept, deptFilterOptions) }}</span>
                  <span v-if="listFilterDept" class="crm-filter-clear" @click.stop="clearHeaderFilter('dept')">x</span>
                </button>
                <div v-if="openHeaderFilter === 'dept'" class="crm-filter-menu w-[150px]">
                  <div class="crm-filter-search-wrap">
                    <input v-model.trim="deptOptionSearch" class="crm-filter-search" placeholder="搜索部门" @click.stop @mousedown.stop @keydown="onHeaderSearchKeydown($event, 'dept')" />
                  </div>
                  <button v-for="(option, index) in filteredDeptFilterOptions" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': headerActiveIndex.dept === index }" @click="setHeaderFilter('dept', option.value)">
                    <span class="truncate">{{ option.label }}</span>
                  </button>
                  <div v-if="!filteredDeptFilterOptions.length" class="crm-filter-empty">无匹配部门</div>
                </div>
              </div>
            </th>
            <th class="border-b border-gray-100 bg-white px-2.5 py-1">
              <div data-visit-filter data-visit-filter-key="visitor" class="relative" @mousedown.stop @click.stop>
                <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': listSearchVisitor, 'is-open': openHeaderFilter === 'visitor' }" @click="toggleHeaderFilter('visitor')">
                  <span class="crm-filter-value">{{ headerFilterLabel(listSearchVisitor, visitorFilterOptions) }}</span>
                  <span v-if="listSearchVisitor" class="crm-filter-clear" @click.stop="clearHeaderFilter('visitor')">x</span>
                </button>
                <div v-if="openHeaderFilter === 'visitor'" class="crm-filter-menu w-[132px]">
                  <div class="crm-filter-search-wrap">
                    <input ref="visitorSearchInput" v-model.trim="visitorOptionSearch" class="crm-filter-search" placeholder="搜索拜访人" @click.stop @mousedown.stop @keydown="onHeaderSearchKeydown($event, 'visitor')" />
                  </div>
                  <button v-for="(option, index) in filteredVisitorFilterOptions" :key="option.value || 'visitor-empty'" type="button" class="crm-filter-option" :class="{ 'is-selected': headerActiveIndex.visitor === index }" @click="setHeaderFilter('visitor', option.value)">
                    {{ option.label }}
                  </button>
                  <div v-if="!filteredVisitorFilterOptions.length" class="crm-filter-empty">无匹配人员</div>
                </div>
              </div>
            </th>
            <th class="border-b border-gray-100 bg-white px-2.5 py-1">
              <div class="flex items-center justify-center gap-1">
                <div data-visit-filter class="relative" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-6 w-[94px] px-2 text-xs" :class="{ 'is-active': listFilterProvince, 'is-open': openHeaderFilter === 'province' }" @click="toggleHeaderFilter('province')">
                    <span class="crm-filter-value">{{ headerFilterLabel(listFilterProvince, provinceFilterOptions, '省') }}</span>
                    <span v-if="listFilterProvince" class="crm-filter-clear" @click.stop="clearHeaderFilter('province')">x</span>
                  </button>
                  <div v-if="openHeaderFilter === 'province'" class="crm-filter-menu w-[150px]">
                    <div class="crm-filter-search-wrap">
                      <input ref="provinceSearchInput" v-model.trim="provinceOptionSearch" class="crm-filter-search" placeholder="搜索省份" @click.stop @mousedown.stop @keydown="onHeaderSearchKeydown($event, 'province')" />
                    </div>
                    <button v-for="(option, index) in filteredProvinceFilterOptions" :key="option.value || 'province-empty'" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': headerActiveIndex.province === index }" @click="setHeaderFilter('province', option.value)">
                      {{ option.label }}
                    </button>
                    <div v-if="!filteredProvinceFilterOptions.length" class="crm-filter-empty">无匹配省份</div>
                  </div>
                </div>
                <div data-visit-filter class="relative" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-6 w-[94px] px-2 text-xs" :disabled="!listFilterProvince" :class="{ 'is-active': listFilterCity, 'is-open': openHeaderFilter === 'city' }" @click="toggleHeaderFilter('city', !listFilterProvince)">
                    <span class="crm-filter-value">{{ headerFilterLabel(listFilterCity, cityFilterOptions, '市') }}</span>
                    <span v-if="listFilterCity" class="crm-filter-clear" @click.stop="clearHeaderFilter('city')">x</span>
                  </button>
                  <div v-if="openHeaderFilter === 'city'" class="crm-filter-menu w-[150px]">
                    <div class="crm-filter-search-wrap">
                      <input ref="citySearchInput" v-model.trim="cityOptionSearch" class="crm-filter-search" placeholder="搜索城市" @click.stop @mousedown.stop @keydown="onHeaderSearchKeydown($event, 'city')" />
                    </div>
                    <button v-for="(option, index) in filteredCityFilterOptions" :key="option.value || 'city-empty'" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': headerActiveIndex.city === index }" @click="setHeaderFilter('city', option.value)">
                      {{ option.label }}
                    </button>
                    <div v-if="!filteredCityFilterOptions.length" class="crm-filter-empty">无匹配城市</div>
                  </div>
                </div>
              </div>
            </th>
            <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
            <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
            <th class="border-b border-gray-100 bg-white px-2.5 py-1">
              <button
                type="button"
                class="crm-filter-trigger h-6 w-full px-2 text-xs"
                :class="{ 'is-active': listFilterEmptyResult }"
                @click="listFilterEmptyResult = !listFilterEmptyResult"
              >
                <span class="crm-filter-value">查看未填写结果</span>
                <span v-if="listFilterEmptyResult" class="crm-filter-clear" @click.stop="listFilterEmptyResult = false">x</span>
              </button>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="!pagedVisitList.length">
            <td :colspan="hideCustomerColumn ? 8 : 9" class="py-16 text-center text-gray-300">{{ recycleMode ? '回收站暂无拜访记录' : '暂无数据' }}</td>
          </tr>
          <tr
            v-for="(v, idx) in pagedVisitList"
            :key="v.id"
            class="visit-list-row group cursor-pointer border-t border-gray-50 transition-colors hover:bg-blue-50/40"
            :class="isDeleted(v.id) ? 'opacity-50 line-through' : ''"
            @click="openRow($event, v)"
          >
            <td class="sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-2 text-center text-gray-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:48px;min-width:48px;max-width:48px">
              <div class="flex items-center justify-center gap-1">
                <span>{{ (listPage - 1) * pageSize + idx + 1 }}</span>
                <span v-if="isDeleted(v.id)" class="inline-block rounded-full bg-red-100 px-1.5 py-0.5 text-[10px] text-red-600">删</span>
              </div>
            </td>
            <td class="sticky left-[48px] z-20 whitespace-nowrap border-r border-gray-50 bg-white px-2.5 py-2 text-center text-gray-600 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:172px;min-width:172px;max-width:172px">{{ v.startTime }}</td>
            <td v-if="!hideCustomerColumn" class="sticky left-[220px] z-20 border-r border-gray-50 bg-white px-2.5 py-2 text-gray-600 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:190px;min-width:190px;max-width:190px"><div class="crm-line-clamp-3" :title="v.customerName">{{ v.customerName }}</div></td>
            <td class="whitespace-nowrap px-2.5 py-2 text-gray-600"><div class="crm-scroll-x" style="--crm-scroll-width: 6.5rem" :title="getVisitDept(v)"><span class="crm-scroll-x__inner">{{ getVisitDept(v) }}</span></div></td>
            <td class="whitespace-nowrap px-2.5 py-2 text-gray-600">{{ visitPeopleLabel(v) }}</td>
            <td class="whitespace-nowrap px-2.5 py-2 text-gray-600"><div class="crm-scroll-x" style="--crm-scroll-width: 13rem" :title="v.address"><span class="crm-scroll-x__inner">{{ v.address }}</span></div></td>
            <td class="whitespace-nowrap px-2.5 py-2 text-gray-600">{{ v.purpose }}</td>
            <td class="px-2.5 py-2 text-gray-600">
              <div class="crm-line-clamp-3" :title="v.summary || '无'">{{ v.summary || '-' }}</div>
            </td>
            <td class="px-2.5 py-2 text-gray-600">
              <div class="crm-line-clamp-3" :title="v.result || '无'">{{ v.result || '-' }}</div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="relative flex shrink-0 items-center justify-center rounded-b-xl border-t border-gray-100 bg-white px-4 py-2">
      <div class="absolute left-4 hidden text-xs text-gray-500 sm:block">
        共 <span class="font-medium text-gray-700">{{ filteredVisitList.length }}</span> 条 · 每页 {{ pageSize }} 条
      </div>
      <div class="flex items-center gap-1 rounded-md border border-gray-100 bg-gray-50 p-0.5">
        <button class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 hover:shadow-sm disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-transparent disabled:hover:shadow-none" :disabled="listPage <= 1" @click="listPage = Math.max(1, listPage - 1)">上一页</button>
        <template v-for="(p, i) in listPageNumbers" :key="`${p}-${i}`">
          <span v-if="p === '...'" class="px-1.5 py-1 text-xs text-gray-400">...</span>
          <button v-else class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all" :class="p === listPage ? 'bg-white text-blue-600 shadow-sm ring-1 ring-gray-200/50' : 'text-gray-600 hover:bg-white hover:text-blue-600 hover:shadow-sm'" @click="listPage = p">{{ p }}</button>
        </template>
        <button class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 hover:shadow-sm disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-transparent disabled:hover:shadow-none" :disabled="listPage >= totalListPages" @click="listPage = Math.min(totalListPages, listPage + 1)">下一页</button>
      </div>
    </div>
  </div>
</template>
