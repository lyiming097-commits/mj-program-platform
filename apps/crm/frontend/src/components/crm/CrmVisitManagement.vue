<script setup>
import { regionOptions, matchesRegion, useRegionDirectory } from './region-directory.js';
useRegionDirectory();
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { ref, computed, nextTick, onBeforeUnmount, onMounted, reactive, watch } from 'vue';
import VChart from 'vue-echarts';
import { use } from 'echarts/core';
import { LineChart as ELineChart } from 'echarts/charts';
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import {
  Search, X, ChevronLeft, ChevronRight, CalendarDays, Plus, Pencil,
  Trash2, RotateCcw, Navigation, Camera, Check, Building, Users, Save, ChevronDown,
} from '@lucide/vue';
import {
  salespeople, customers, visitPurposes,
  customerContacts,
} from './mock-data.js';
import CrmCustomerManagement from './CrmVisitLocalCustomerManagement.vue';
import CrmVisitTable from './CrmVisitLocalVisitTable.vue';
import CrmVisitDetailDrawer from './CrmVisitLocalVisitDetailDrawer.vue';
import { keepKeyboardHighlightVisible, resetKeyboardMenuScroll } from './keyboard-scroll.js';
import { loadCrmEmployeeDirectory, loadCrmState, saveCustomerContacts } from './crm-api.js';
import { LOGIN_SESSION_CHANGE_EVENT, loadLoginSession } from '@/session';
import { GLOBAL_FILTER_DISMISS_EVENT } from '@/router-lite';
import {
  visitList,
  deletedVisitIds as deletedIds,
  setVisits,
  addVisit as handleAdd,
  updateVisit as handleUpdate,
  deleteVisit as handleDelete,
  restoreVisit as handleRestore,
} from './visit-state.js';

use([ELineChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer]);

const props = defineProps({ subPage: String });

const session = ref(loadLoginSession() || {});
const customerList = ref([]);
const customerDetailTarget = ref(null);
const customerCreateRequest = ref(null);
const crmLoading = ref(false);
const crmError = ref('');
const crmEmployees = ref([]);
const crmDirectoryLoading = ref(false);

const cloneContact = (ct) => ({
  id: ct.id,
  name: ct.name || '',
  phone: ct.phone || '',
  wechat: ct.wechat || '',
  position: ct.position || '',
});

const visitContactStore = ref(new Map(
  Array.from(customerContacts.entries()).map(([customerId, list]) => [customerId, list.map(cloneContact)])
));

async function loadCrmData() {
  crmLoading.value = true;
  crmError.value = '';
  try {
    const state = await loadCrmState();
    customerList.value = [...state.customers];
    visitContactStore.value = new Map(
      Array.from(customerContacts.entries()).map(([customerId, list]) => [customerId, list.map(cloneContact)])
    );
    setVisits(state.visits);
  } catch (error) {
    crmError.value = error?.message || 'CRM 数据加载失败';
  } finally {
    crmLoading.value = false;
  }
}

onMounted(loadCrmData);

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
  } catch (error) {
    crmError.value = error?.message || 'CRM 人员目录加载失败';
  } finally {
    crmDirectoryLoading.value = false;
  }
}

onMounted(loadCrmDirectory);

const activeSalespeople = computed(() => (crmEmployees.value.length ? crmEmployees.value : salespeople));

function findEmployeeByName(name) {
  const normalizedName = String(name || '').trim();
  if (!normalizedName) return null;
  return activeSalespeople.value.find(employee => employee.name === normalizedName || employee.rawName === normalizedName) || null;
}

function findCurrentEmployee() {
  const userId = String(session.value?.userId || '').trim();
  if (!userId) return null;
  return activeSalespeople.value.find(employee => employee.userId === userId || employee.id === userId) || null;
}

function employeeDepartmentsByName(name) {
  const employee = findEmployeeByName(name);
  if (!employee) return [];
  return employee.departments?.length ? employee.departments : [{ id: employee.group, name: employee.group }];
}

function primaryDepartmentNameForVisitor(name) {
  return employeeDepartmentsByName(name)[0]?.name || findEmployeeByName(name)?.group || '';
}

function currentSessionEmployeeFallback() {
  const userId = String(session.value?.userId || '').trim();
  const name = String(session.value?.name || session.value?.nick || userId).trim();
  if (!userId && !name) return null;
  return {
    id: userId || name,
    userId,
    name: name || userId,
    rawName: name || userId,
    group: '',
    departments: [],
    avatarUrl: session.value?.avatarUrl || session.value?.avatar || session.value?.avatar_url || '',
  };
}

const registerVisitorEmployee = computed(() => findCurrentEmployee() || currentSessionEmployeeFallback());
const registerVisitorName = computed(() => String(registerVisitorEmployee.value?.name || '').trim());
const registerVisitorDepartment = computed(() => {
  const employee = registerVisitorEmployee.value;
  if (!employee) return '';
  return employee.departments?.[0]?.name || employee.group || '';
});

function storedContactRows(customerId) {
  return customerId ? (visitContactStore.value.get(customerId) || []) : [];
}

function writeStoredContacts(customerId, rows) {
  if (!customerId) return;
  const next = new Map(visitContactStore.value);
  next.set(customerId, rows.map(cloneContact));
  visitContactStore.value = next;
  customerContacts.set(customerId, rows.map(cloneContact));
}

function mergeContactsIntoStore(customerId, contacts = []) {
  if (!customerId || !Array.isArray(contacts) || contacts.length === 0) return;
  const byId = new Map(storedContactRows(customerId).map(ct => [ct.id, cloneContact(ct)]));
  contacts.forEach(ct => byId.set(ct.id, cloneContact(ct)));
  writeStoredContacts(customerId, [...byId.values()]);
}

function contactCustomerIdByName(name) {
  const trimmed = (name || '').trim();
  if (!trimmed) return '';
  const customer = customerList.value.find(c => c.name === trimmed);
  return customer?.id || `draft-${trimmed}`;
}

function visitContactCustomerId(visit) {
  if (!visit) return '';
  return visit.customerId || contactCustomerIdByName(visit.customerName);
}

function createContactEditor(options = {}) {
  return reactive({
    customerId: '',
    selectedIds: [],
    singleSelect: Boolean(options.singleSelect),
    editingId: null,
    form: { name: '', phone: '', wechat: '', position: '' },
    newContact: null,
    confirmDeleteId: null,
  });
}

const regContactEditor = createContactEditor({ singleSelect: true });
const listContactEditor = createContactEditor();
const ovContactEditor = createContactEditor();

function resetContactDrafts(editor) {
  editor.editingId = null;
  editor.confirmDeleteId = null;
  editor.newContact = null;
  Object.assign(editor.form, { name: '', phone: '', wechat: '', position: '' });
}

function initContactEditor(editor, customerId, selectedContacts = null) {
  editor.customerId = customerId || '';
  mergeContactsIntoStore(editor.customerId, selectedContacts || []);
  const rows = storedContactRows(editor.customerId);
  const selectedIds = Array.isArray(selectedContacts)
    ? selectedContacts.map(ct => ct.id)
    : rows.map(ct => ct.id);
  editor.selectedIds = editor.singleSelect ? selectedIds.slice(0, 1) : selectedIds;
  resetContactDrafts(editor);
}

function resetContactEditor(editor) {
  editor.customerId = '';
  editor.selectedIds = [];
  resetContactDrafts(editor);
}

function editorContactRows(editor) {
  return storedContactRows(editor.customerId);
}

function editorSelectedCount(editor) {
  const validIds = new Set(editorContactRows(editor).map(ct => ct.id));
  return editor.selectedIds.filter(id => validIds.has(id)).length;
}

function isContactSelected(editor, id) {
  return editor.selectedIds.includes(id);
}

function toggleContactSelection(editor, id) {
  if (editor.singleSelect) {
    editor.selectedIds = isContactSelected(editor, id) ? [] : [id];
    return;
  }
  editor.selectedIds = isContactSelected(editor, id)
    ? editor.selectedIds.filter(item => item !== id)
    : [...editor.selectedIds, id];
}

function shouldIgnoreContactRowSelection(event) {
  return Boolean(event.target?.closest?.('button,input,textarea,select,[data-contact-action]'));
}

function registerContactCellClass(id) {
  return isContactSelected(regContactEditor, id) ? 'bg-blue-50' : 'bg-white group-hover:bg-blue-50';
}

function toggleRegisterContactRowSelection(event, id) {
  if (regContactEditor.editingId === id || shouldIgnoreContactRowSelection(event)) return;
  const container = event.currentTarget.closest?.('.visit-contact-scroll');
  if (container?.dataset.dragged === 'true') {
    container.dataset.dragged = 'false';
    return;
  }
  toggleContactSelection(regContactEditor, id);
}

function startContactEditFor(editor, ct) {
  editor.editingId = ct.id;
  editor.confirmDeleteId = null;
  editor.newContact = null;
  Object.assign(editor.form, cloneContact(ct));
}

function cancelContactEditFor(editor) {
  editor.editingId = null;
  editor.confirmDeleteId = null;
}

async function persistEditorContacts(editor) {
  if (!editor.customerId) return [];
  return saveCustomerContacts(editor.customerId, editorContactRows(editor));
}

async function saveContactEditFor(editor) {
  if (!editor.customerId || !editor.editingId) return;
  const rows = editorContactRows(editor).map(ct => (
    ct.id === editor.editingId ? cloneContact({ ...ct, ...editor.form, id: ct.id }) : ct
  ));
  writeStoredContacts(editor.customerId, rows);
  await persistEditorContacts(editor);
  resetContactDrafts(editor);
}

function startNewContactFor(editor) {
  if (!editor.customerId || editor.editingId || editor.newContact) return;
  editor.newContact = { name: '', phone: '', wechat: '', position: '' };
}

async function saveNewContactFor(editor) {
  if (!editor.customerId || !editor.newContact?.name?.trim()) return;
  const contact = cloneContact({
    ...editor.newContact,
    id: `visit-ct-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    name: editor.newContact.name.trim(),
    phone: editor.newContact.phone?.trim() || '',
    wechat: editor.newContact.wechat?.trim() || '',
    position: editor.newContact.position?.trim() || '',
  });
  writeStoredContacts(editor.customerId, [...editorContactRows(editor), contact]);
  editor.selectedIds = editor.singleSelect ? [contact.id] : [...editor.selectedIds, contact.id];
  await persistEditorContacts(editor);
  editor.newContact = null;
}

async function deleteContactFor(editor, id) {
  if (!editor.customerId) return;
  writeStoredContacts(editor.customerId, editorContactRows(editor).filter(ct => ct.id !== id));
  editor.selectedIds = editor.selectedIds.filter(item => item !== id);
  await persistEditorContacts(editor);
  resetContactDrafts(editor);
}

function snapshotSelectedContacts(editor) {
  const selected = new Set(editor.selectedIds);
  return editorContactRows(editor).filter(ct => selected.has(ct.id)).map(cloneContact);
}

function selectedContactsForVisit(visit) {
  if (!visit) return [];
  if (Array.isArray(visit.contacts)) return visit.contacts.map(cloneContact);
  return storedContactRows(visitContactCustomerId(visit)).map(cloneContact);
}

// ===== OVERVIEW =====
const now = new Date();
const ovYear = ref(now.getFullYear());
const ovMonth = ref(now.getMonth()); // 0-indexed

const weekdayLabels = ['一', '二', '三', '四', '五', '六', '日'];

const selectedPerson = ref(null);
const rankSearch = ref('');
const selectedGroups = ref([]);

function changeOvMonth(delta) {
  let m = ovMonth.value + delta;
  let y = ovYear.value;
  if (m < 0) { m = 11; y--; }
  if (m > 11) { m = 0; y++; }
  ovYear.value = y; ovMonth.value = m;
}

const rankings = computed(() => activeSalespeople.value.map(sp => {
  const total = visitList.value.filter(v => {
    const d = new Date(v.startTime.replace(' ', 'T'));
    return v.visitor === sp.name && d.getFullYear() === ovYear.value && d.getMonth() === ovMonth.value;
  }).length;
  return { ...sp, total };
}).sort((a, b) => b.total - a.total));

const filteredRankings = computed(() => {
  return rankings.value.filter(sp => {
    const matchName = !rankSearch.value.trim() || sp.name.includes(rankSearch.value.trim());
    const matchGroup = selectedGroups.value.length === 0 || employeeDepartmentsByName(sp.name).some(department => selectedGroups.value.includes(department.name));
    return matchName && matchGroup;
  });
});

const personMonthVisits = computed(() =>
  visitList.value.filter(v => {
    const d = new Date(v.startTime.replace(' ', 'T'));
    return v.visitor === selectedPerson.value?.name && d.getFullYear() === ovYear.value && d.getMonth() === ovMonth.value;
  })
);

const visitsByDay = computed(() => {
  const map = new Map();
  personMonthVisits.value.forEach(v => {
    const day = parseInt(v.startTime.slice(8, 10));
    if (!map.has(day)) map.set(day, []);
    map.get(day).push(v);
  });
  return map;
});

const totalVisitsInMonth = computed(() => personMonthVisits.value.length);
const visitDays = computed(() => new Set(personMonthVisits.value.map(v => parseInt(v.startTime.slice(8, 10)))).size);

// Calendar grid computation
const calendarWeeks = computed(() => {
  const daysInMonth = new Date(ovYear.value, ovMonth.value + 1, 0).getDate();
  const firstDow = new Date(ovYear.value, ovMonth.value, 1).getDay();
  const startOffset = firstDow === 0 ? 6 : firstDow - 1;
  const totalCells = Math.ceil((startOffset + daysInMonth) / 7) * 7;
  const weeks = [];
  for (let i = 0; i < totalCells; i += 7) {
    const week = [];
    for (let j = 0; j < 7; j++) {
      const idx = i + j - startOffset;
      week.push(idx >= 0 && idx < daysInMonth ? idx + 1 : null);
    }
    weeks.push(week);
  }
  return weeks;
});

// Day drawer
const drawerDay = ref(null);
const detailVisit = ref(null);
const ovEditing = ref(false);
const ovEditPurpose = ref('');
const ovEditSummary = ref('');
const ovEditResult = ref('');
const ovConfirmAction = ref(null);

function openDayDrawer(day) {
  const items = [...(visitsByDay.value.get(day) || [])].sort((a, b) => a.startTime.localeCompare(b.startTime));
  drawerDay.value = { day, items };
}

function openVisitDetail(v) {
  detailVisit.value = v;
  ovEditing.value = false;
  ovConfirmAction.value = null;
  initContactEditor(ovContactEditor, visitContactCustomerId(v), Array.isArray(v.contacts) ? v.contacts : null);
}

function closeVisitDetail() {
  detailVisit.value = null;
  ovEditing.value = false;
  ovConfirmAction.value = null;
  resetContactEditor(ovContactEditor);
}

function startOvEdit() {
  ovEditPurpose.value = detailVisit.value.purpose;
  ovEditSummary.value = detailVisit.value.summary || '';
  ovEditResult.value = detailVisit.value.result || '';
  ovConfirmAction.value = null;
  initContactEditor(ovContactEditor, visitContactCustomerId(detailVisit.value), Array.isArray(detailVisit.value.contacts) ? detailVisit.value.contacts : null);
  ovEditing.value = true;
}

function saveOvEdit() {
  const updates = {
    purpose: ovEditPurpose.value,
    summary: ovEditSummary.value,
    result: ovEditResult.value,
    contacts: snapshotSelectedContacts(ovContactEditor),
  };
  handleUpdate(detailVisit.value.id, updates);
  detailVisit.value = { ...detailVisit.value, ...updates };
  ovEditing.value = false;
}

function cancelOvEdit() {
  ovEditing.value = false;
  initContactEditor(ovContactEditor, visitContactCustomerId(detailVisit.value), Array.isArray(detailVisit.value.contacts) ? detailVisit.value.contacts : null);
}

// Tooltip state
const tooltip = ref({ visible: false, x: 0, y: 0, day: 0, items: [] });
function showTooltip(e, day, items) {
  if (!items.length) return;
  tooltip.value = { visible: true, x: e.clientX, y: e.clientY - 8, day, items };
}
function hideTooltip() { tooltip.value = { ...tooltip.value, visible: false }; }

function selectRankPerson(sp) {
  selectedPerson.value = activeSalespeople.value.find(s => s.id === sp.id || s.userId === sp.userId) || sp;
  if (rankSearch.value.trim()) {
    rankSearch.value = '';
  }
}

function activeVisitIndex(items, index) {
  return items.slice(0, index + 1).filter(v => !deletedIds.has(v.id)).length;
}

// ===== VISIT LIST =====
const listSearchCustomer = ref('');
const listSearchVisitor = ref('');
const listFilterYear = ref(String(now.getFullYear()));
const listFilterMonth = ref('');
const listFilterDay = ref('');
const listFilterDept = ref('');
const listFilterProvince = ref('');
const listFilterCity = ref('');
const listFilterEmptyResult = ref(false);
const customerOptionSearch = ref('');
const visitorOptionSearch = ref('');
const provinceOptionSearch = ref('');
const cityOptionSearch = ref('');
const customerSearchInput = ref(null);
const visitorSearchInput = ref(null);
const provinceSearchInput = ref(null);
const citySearchInput = ref(null);
const listDetail = ref(null);
const listEditing = ref(false);
const listEditPurpose = ref('');
const listEditSummary = ref('');
const listEditResult = ref('');
const listConfirmAction = ref(null);
const listPage = ref(1);
const listPageSize = 20;
const listDragged = ref(false);

const showRegister = ref(false);
const regCustomer = ref('');
const regCustomerSearch = ref('');
const regCustomerFocused = ref(false);
const regCustomerSearchInput = ref(null);
const regPurpose = ref('');
const regPurposeOpen = ref(false);
const regRemark = ref('');
const regSubmitting = ref(false);
const regSuccess = ref(false);
const regSubmitError = ref('');

const availableYears = computed(() => [...new Set(visitList.value.map(v => v.startTime.slice(0, 4)))].sort());
const listDaysInMonth = computed(() => listFilterYear.value && listFilterMonth.value ? new Date(Number(listFilterYear.value), Number(listFilterMonth.value), 0).getDate() : 31);
const allDepts = computed(() => [...new Set(activeSalespeople.value.flatMap(employee => (
  employee.departments?.length ? employee.departments.map(department => department.name) : [employee.group]
)).filter(Boolean))]);
const allCustomerNames = computed(() => [...new Set(visitList.value.map(v => v.customerName))]);
const allVisitorNames = computed(() => [...new Set(activeSalespeople.value.map(s => s.name))]);
function getVisitCustomer(visit) {
  return customerList.value.find(c => c.id === visit.customerId || c.name === visit.customerName);
}

function openCustomerDetailFromVisit(visit) {
  const customer = getVisitCustomer(visit);
  customerDetailTarget.value = {
    id: customer?.id || visit.customerId || '',
    name: customer?.name || visit.customerName || '',
    at: Date.now(),
  };
}

const allVisitProvinces = computed(() => regionOptions().map(row => row.value));
const allVisitCities = computed(() => listFilterProvince.value ? regionOptions('city', listFilterProvince.value).map(row => row.value) : []);

const yearFilterOptions = computed(() => availableYears.value.map(y => ({ value: y, label: y })));
const monthFilterOptions = computed(() => Array.from({ length: 12 }, (_, i) => ({ value: String(i + 1), label: String(i + 1) })));
const dayFilterOptions = computed(() => Array.from({ length: listDaysInMonth.value }, (_, i) => ({ value: String(i + 1), label: String(i + 1) })));
const customerFilterOptions = computed(() => allCustomerNames.value.map(name => ({ value: name, label: name })));
const visitorFilterOptions = computed(() => activeSalespeople.value
  .filter(sp => !listFilterDept.value || employeeDepartmentsByName(sp.name).some(department => department.name === listFilterDept.value))
  .map(sp => ({ value: sp.name, label: sp.name })));
const deptFilterOptions = computed(() => allDepts.value.map(dept => ({ value: dept, label: dept })));
const provinceFilterOptions = computed(() => regionOptions());
const cityFilterOptions = computed(() => listFilterProvince.value ? regionOptions('city', listFilterProvince.value) : []);
const filteredCustomerFilterOptions = computed(() => {
  const q = customerOptionSearch.value.trim().toLowerCase();
  return customerFilterOptions.value.filter(option => !q || option.label.toLowerCase().includes(q));
});
const filteredVisitorFilterOptions = computed(() => {
  const q = visitorOptionSearch.value.trim().toLowerCase();
  return visitorFilterOptions.value.filter(option => !q || option.label.toLowerCase().includes(q));
});
const filteredProvinceFilterOptions = computed(() => {
  const q = provinceOptionSearch.value.trim().toLowerCase();
  return provinceFilterOptions.value.filter(option => !q || matchesRegion(q, option.value));
});
const filteredCityFilterOptions = computed(() => {
  const q = cityOptionSearch.value.trim().toLowerCase();
  return cityFilterOptions.value.filter(option => !q || matchesRegion(q, option.value, 'city', listFilterProvince.value));
});
const openHeaderFilter = ref('');
const headerActiveIndex = reactive({ customer: 0, visitor: 0, province: 0, city: 0 });
const registerActiveIndex = reactive({ visitor: 0, customer: 0 });

function headerOptionsFor(key) {
  if (key === 'customer') return filteredCustomerFilterOptions.value;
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
      visitor: visitorSearchInput.value,
      province: provinceSearchInput.value,
      city: citySearchInput.value,
    };
    const input = inputMap[key];
    input?.focus();
    input?.select?.();
  });
}

function toggleHeaderFilter(key, disabled = false) {
  if (disabled) return;
  if (openHeaderFilter.value !== key) {
    if (key === 'customer') customerOptionSearch.value = '';
    if (key === 'visitor') visitorOptionSearch.value = '';
    if (key === 'province') provinceOptionSearch.value = '';
    if (key === 'city') cityOptionSearch.value = '';
  }
  openHeaderFilter.value = openHeaderFilter.value === key ? '' : key;
  if (openHeaderFilter.value === key && ['customer', 'visitor', 'province', 'city'].includes(key)) {
    resetHeaderActiveIndex(key);
    focusHeaderSearch(key);
  }
}

function setHeaderFilter(key, value) {
  if (key === 'year') listFilterYear.value = value;
  if (key === 'month') listFilterMonth.value = value;
  if (key === 'day') listFilterDay.value = value;
  if (key === 'customer') listSearchCustomer.value = value;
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
  if (key === 'city') listFilterCity.value = value;
  if (key === 'city') cityOptionSearch.value = '';
  openHeaderFilter.value = '';
  listPage.value = 1;
}

function clearHeaderFilter(key) {
  setHeaderFilter(key, '');
  if (key === 'year') {
    listFilterMonth.value = '';
    listFilterDay.value = '';
  }
  if (key === 'month') {
    listFilterDay.value = '';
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
  if (!event.target?.closest?.('[data-reg-customer-picker]')) {
    closeRegisterCustomerPicker();
  }
  if (!event.target?.closest?.('[data-reg-purpose-picker]')) {
    regPurposeOpen.value = false;
  }
}

function handleGlobalFilterDismiss() {
  openHeaderFilter.value = '';
  closeRegisterCustomerPicker();
  regPurposeOpen.value = false;
}

function syncRegisterVisitorFromSession() {
  return registerVisitorName.value;
}

function handleLoginSessionChange(event) {
  session.value = event?.detail?.session || loadLoginSession() || {};
  syncRegisterVisitorFromSession();
}

onMounted(() => {
  document.addEventListener('mousedown', closeHeaderFilterOnOutside);
  window.addEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleLoginSessionChange);
});

onBeforeUnmount(() => {
  document.removeEventListener('mousedown', closeHeaderFilterOnOutside);
  window.removeEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleLoginSessionChange);
});

watch(customerOptionSearch, () => resetHeaderActiveIndex('customer'));
watch(visitorOptionSearch, () => resetHeaderActiveIndex('visitor'));
watch(provinceOptionSearch, () => resetHeaderActiveIndex('province'));
watch(cityOptionSearch, () => resetHeaderActiveIndex('city'));
watch(filteredCustomerFilterOptions, () => clampHeaderActiveIndex('customer'));
watch(filteredVisitorFilterOptions, () => clampHeaderActiveIndex('visitor'));
watch(filteredProvinceFilterOptions, () => clampHeaderActiveIndex('province'));
watch(filteredCityFilterOptions, () => clampHeaderActiveIndex('city'));

const filteredVisitList = computed(() => {
  return visitList.value.filter(v => {
    const matchCustomer = !listSearchCustomer.value.trim() || v.customerName.includes(listSearchCustomer.value.trim());
    const matchVisitor = !listSearchVisitor.value.trim() || v.visitor.includes(listSearchVisitor.value.trim());
    const matchYear = !listFilterYear.value || v.startTime.startsWith(listFilterYear.value);
    const matchMonth = !listFilterMonth.value || v.startTime.slice(5, 7) === listFilterMonth.value.padStart(2, '0');
    const matchDay = !listFilterDay.value || v.startTime.slice(8, 10) === listFilterDay.value.padStart(2, '0');
    const matchDept = !listFilterDept.value || employeeDepartmentsByName(v.visitor).some(department => department.name === listFilterDept.value);
    const customer = getVisitCustomer(v);
    const matchProvince = !listFilterProvince.value || customer?.province === listFilterProvince.value;
    const matchCity = !listFilterCity.value || customer?.city === listFilterCity.value;
    const matchEmpty = !listFilterEmptyResult.value || !v.result || v.result.trim() === '';
    return matchCustomer && matchVisitor && matchYear && matchMonth && matchDay && matchDept && matchProvince && matchCity && matchEmpty;
  });
});

function resetListFilters() {
  listSearchCustomer.value = '';
  listSearchVisitor.value = '';
  listFilterYear.value = String(now.getFullYear());
  listFilterMonth.value = '';
  listFilterDay.value = '';
  listFilterDept.value = '';
  listFilterProvince.value = '';
  listFilterCity.value = '';
  listFilterEmptyResult.value = false;
  listPage.value = 1;
}

const activeFilterCount = computed(() => [
  listFilterYear.value !== String(now.getFullYear()) ? listFilterYear.value : '',
  listFilterMonth.value,
  listFilterDay.value,
  listFilterDept.value,
  listFilterProvince.value,
  listFilterCity.value,
  listSearchCustomer.value,
  listSearchVisitor.value,
  listFilterEmptyResult.value ? 'empty' : '',
].filter(Boolean).length);

const totalListPages = computed(() => Math.max(1, Math.ceil(filteredVisitList.value.length / listPageSize)));
const pagedVisitList = computed(() => filteredVisitList.value.slice((listPage.value - 1) * listPageSize, listPage.value * listPageSize));
const listPageNumbers = computed(() => {
  const total = totalListPages.value;
  const page = listPage.value;
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  if (page <= 4) return [1, 2, 3, 4, 5, '...', total];
  if (page >= total - 3) return [1, '...', total - 4, total - 3, total - 2, total - 1, total];
  return [1, '...', page - 1, page, page + 1, '...', total];
});

watch([listSearchCustomer, listSearchVisitor, listFilterYear, listFilterMonth, listFilterDay, listFilterDept, listFilterProvince, listFilterCity, listFilterEmptyResult], () => {
  listPage.value = 1;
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

watch(activeSalespeople, people => {
  if (!selectedPerson.value && people.length) {
    selectedPerson.value = findCurrentEmployee() || people[0];
  } else if (selectedPerson.value && !people.some(person => person.name === selectedPerson.value.name)) {
    selectedPerson.value = findCurrentEmployee() || people[0] || null;
  }
  if (!listFilterDept.value || !allDepts.value.includes(listFilterDept.value)) {
    listFilterDept.value = '';
  }
}, { immediate: true });


function handleListMouseDown(event) {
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

function startVisitContactDrag(event) {
  if (event.target?.closest?.('button,input,textarea,select')) return;
  const el = event.currentTarget;
  el.dataset.isDown = 'true';
  el.dataset.startX = String(event.pageX);
  el.dataset.scrollLeft = String(el.scrollLeft);
}

function moveVisitContactDrag(event) {
  const el = event.currentTarget;
  if (el.dataset.isDown !== 'true') return;
  const startX = Number(el.dataset.startX || 0);
  const scrollLeft = Number(el.dataset.scrollLeft || 0);
  const walk = (event.pageX - startX) * 1.2;
  if (Math.abs(walk) > 5) {
    el.dataset.dragged = 'true';
  }
  el.scrollLeft = scrollLeft - walk;
}

function endVisitContactDrag(event) {
  event.currentTarget.dataset.isDown = 'false';
}

function openListRow(event, visit) {
  const container = event.currentTarget.closest('.visit-list-scroll');
  if (container?.dataset.dragged === 'true' || listDragged.value) {
    if (container) container.dataset.dragged = 'false';
    listDragged.value = false;
    return;
  }
  openListDetail(visit);
}

function openListDetail(v) {
  listDetail.value = v;
  listEditing.value = false;
  listConfirmAction.value = null;
  initContactEditor(listContactEditor, visitContactCustomerId(v), Array.isArray(v.contacts) ? v.contacts : null);
}

function closeListDetail() {
  listDetail.value = null;
  listEditing.value = false;
  listConfirmAction.value = null;
  resetContactEditor(listContactEditor);
}

function startListEdit() {
  listEditPurpose.value = listDetail.value.purpose;
  listEditSummary.value = listDetail.value.summary || '';
  listEditResult.value = listDetail.value.result || '';
  listConfirmAction.value = null;
  initContactEditor(listContactEditor, visitContactCustomerId(listDetail.value), Array.isArray(listDetail.value.contacts) ? listDetail.value.contacts : null);
  listEditing.value = true;
}

function saveListEdit() {
  const updates = {
    purpose: listEditPurpose.value,
    summary: listEditSummary.value,
    result: listEditResult.value,
    contacts: snapshotSelectedContacts(listContactEditor),
  };
  handleUpdate(listDetail.value.id, updates);
  listDetail.value = { ...listDetail.value, ...updates };
  listEditing.value = false;
}

function cancelListEdit() {
  listEditing.value = false;
  initContactEditor(listContactEditor, visitContactCustomerId(listDetail.value), Array.isArray(listDetail.value.contacts) ? listDetail.value.contacts : null);
}

async function handleListDetailUpdate({ id, updates, onSaved }) {
  try {
    const saved = await handleUpdate(id, updates);
    if (listDetail.value?.id === id) {
      listDetail.value = saved;
    }
    onSaved?.(saved);
  } catch (error) {
    window.alert(error?.message || '拜访记录保存失败');
  }
}

async function handleDetailDelete(id) {
  try {
    await handleDelete(id);
  } catch (error) {
    window.alert(error?.message || '拜访记录删除失败');
  }
}

async function handleDetailRestore(id) {
  try {
    await handleRestore(id);
  } catch (error) {
    window.alert(error?.message || '拜访记录恢复失败');
  }
}

// Register form
const customerSuggestions = computed(() => {
  if (!regCustomerFocused.value) return [];
  const q = regCustomerSearch.value.trim();
  return customerList.value.filter(c => !q || [
    c.name,
    c.owner,
    c.province,
    c.city,
  ].some(value => String(value || '').includes(q))).slice(0, 10);
});

const canSubmit = computed(() => regCustomer.value.trim() && registerVisitorName.value && regPurpose.value.trim() && !regSubmitting.value);

function registerCustomerOwnerLabel(customer) {
  return customer?.owner || '未分配业务员';
}

function registerCustomerAreaLabel(customer) {
  const area = [customer?.province, customer?.city].filter(Boolean).join(' / ');
  return area || '未设置省市';
}

function selectRegisterCustomer(customer) {
  if (!customer) return;
  regCustomer.value = customer.name;
  regCustomerSearch.value = '';
  regCustomerFocused.value = false;
}

function openRegisterCustomerPicker() {
  regCustomerFocused.value = true;
  nextTick(() => regCustomerSearchInput.value?.focus?.());
}

function toggleRegisterCustomerPicker() {
  if (regCustomerFocused.value) {
    closeRegisterCustomerPicker();
    return;
  }
  openRegisterCustomerPicker();
}

function closeRegisterCustomerPicker() {
  regCustomerFocused.value = false;
  regCustomerSearch.value = '';
  registerActiveIndex.customer = 0;
}

function clearRegisterCustomer() {
  regCustomer.value = '';
  regCustomerSearch.value = '';
  regCustomerFocused.value = true;
  nextTick(() => regCustomerSearchInput.value?.focus?.());
}

function registerOptionsFor(key) {
  return key === 'customer' ? customerSuggestions.value : [];
}

function clampRegisterActiveIndex(key) {
  const options = registerOptionsFor(key);
  registerActiveIndex[key] = options.length
    ? Math.min(Math.max(registerActiveIndex[key] || 0, 0), options.length - 1)
    : 0;
}

function onRegisterSearchKeydown(event, key) {
  if (!['ArrowDown', 'ArrowUp', 'Enter'].includes(event.key)) return;
  const options = registerOptionsFor(key);
  if (!options.length) return;
  clampRegisterActiveIndex(key);
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    registerActiveIndex[key] = Math.min(options.length - 1, (registerActiveIndex[key] || 0) + 1);
    keepKeyboardHighlightVisible(event, registerActiveIndex[key], {
      rootSelector: '[data-keyboard-menu]',
      scrollSelector: '[data-keyboard-scroll]',
      optionSelector: '[data-keyboard-option]',
      stickyHeaderSelector: null,
    });
    return;
  }
  if (event.key === 'ArrowUp') {
    event.preventDefault();
    registerActiveIndex[key] = Math.max(0, (registerActiveIndex[key] || 0) - 1);
    keepKeyboardHighlightVisible(event, registerActiveIndex[key], {
      rootSelector: '[data-keyboard-menu]',
      scrollSelector: '[data-keyboard-scroll]',
      optionSelector: '[data-keyboard-option]',
      stickyHeaderSelector: null,
    });
    return;
  }
  event.preventDefault();
  const option = options[registerActiveIndex[key] || 0];
  if (key === 'customer') selectRegisterCustomer(option);
}

watch(regCustomerSearch, () => {
  registerActiveIndex.customer = 0;
  resetKeyboardMenuScroll({ rootSelector: '[data-keyboard-menu]' });
});
watch(customerSuggestions, () => clampRegisterActiveIndex('customer'));

watch(regCustomer, value => {
  const customerId = contactCustomerIdByName(value);
  if (customerId) {
    initContactEditor(regContactEditor, customerId, []);
  } else {
    resetContactEditor(regContactEditor);
  }
});

function resetRegForm() {
  regCustomer.value = '';
  regCustomerSearch.value = '';
  regPurpose.value = '';
  regPurposeOpen.value = false;
  regRemark.value = '';
  regSubmitting.value = false;
  regSuccess.value = false;
  regSubmitError.value = '';
  resetContactEditor(regContactEditor);
}

function openNewCustomerModal() {
  regCustomerFocused.value = false;
  customerCreateRequest.value = {
    at: Date.now(),
    name: regCustomerSearch.value.trim(),
  };
}

function handleCustomerCreated(customer) {
  if (!customer?.id && !customer?.name) return;
  customerList.value = [customer, ...customerList.value.filter(item => item.id !== customer.id)];
  regCustomer.value = customer.name;
  regCustomerSearch.value = '';
  initContactEditor(regContactEditor, customer.id || contactCustomerIdByName(customer.name), []);
}

async function handleRegSubmit() {
  if (regSubmitting.value) return;
  if (!canSubmit.value) {
    regSubmitError.value = '请选择客户和拜访目的后再提交';
    return;
  }
  regSubmitting.value = true;
  regSubmitError.value = '';
  const visitorName = syncRegisterVisitorFromSession();
  const cust = customerList.value.find(c => c.name === regCustomer.value.trim());
  const fmt = (d) => `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')} ${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`;
  const n = new Date();
  const newVisit = {
    visitor: visitorName,
    customerId: cust?.id || `c-new-${Date.now()}`,
    customerName: regCustomer.value.trim(),
    address: cust?.address || '',
    startTime: fmt(n),
    endTime: null,
    status: '未开始',
    purpose: regPurpose.value.trim(),
    summary: regRemark.value.trim(),
    result: '',
    feedback: '',
    images: [],
    location: { lat: 39.9, lng: 116.4 },
    contacts: snapshotSelectedContacts(regContactEditor),
  };
  try {
    await handleAdd(newVisit);
    listPage.value = 1;
    regSubmitting.value = false;
    regSuccess.value = true;
    setTimeout(() => { showRegister.value = false; resetRegForm(); }, 800);
  } catch (error) {
    regSubmitError.value = error?.message || '登记失败，请稍后重试';
    regSubmitting.value = false;
  }
}

function getVisitorDept(visitorName) {
  return primaryDepartmentNameForVisitor(visitorName) || '-';
}

// ===== STATS =====
const statsYear = ref(now.getFullYear());
const statsYears = computed(() => [...new Set(visitList.value.map(v => v.startTime.slice(0, 4)))].sort());
const visibleDepts = ref(new Set());
const showCompany = ref(true);
const highlightedDept = ref(null);
let deptHighlightTimer = null;
let deptLongPressed = false;

const groupYear = ref(now.getFullYear());
const selectedGroup = ref('');
const groupMembers = computed(() => activeSalespeople.value
  .filter(s => employeeDepartmentsByName(s.name).some(department => department.name === selectedGroup.value))
  .map(s => s.name));
const visiblePersons = ref(new Set());
const showGroupAll = ref(true);
const highlightedPerson = ref(null);
let personHighlightTimer = null;
let personLongPressed = false;

watch(selectedGroup, () => {
  visiblePersons.value = new Set(groupMembers.value);
  showGroupAll.value = true;
});

watch(allDepts, depts => {
  if (!selectedGroup.value || !depts.includes(selectedGroup.value)) {
    selectedGroup.value = depts[0] || '';
  }
  visibleDepts.value = new Set([...visibleDepts.value].filter(dept => depts.includes(dept)));
  if (!visibleDepts.value.size) {
    visibleDepts.value = new Set(depts);
  }
}, { immediate: true });

function toggleDept(dept) {
  const next = new Set(visibleDepts.value);
  if (next.has(dept)) next.delete(dept); else next.add(dept);
  visibleDepts.value = next;
}
function togglePerson(name) {
  const next = new Set(visiblePersons.value);
  if (next.has(name)) next.delete(name); else next.add(name);
  visiblePersons.value = next;
}

function startDeptPress(dept) {
  deptLongPressed = false;
  clearTimeout(deptHighlightTimer);
  deptHighlightTimer = setTimeout(() => {
    deptLongPressed = true;
    if (!visibleDepts.value.has(dept)) {
      visibleDepts.value = new Set([...visibleDepts.value, dept]);
    }
    highlightedDept.value = dept;
  }, 400);
}

function endDeptPress() {
  clearTimeout(deptHighlightTimer);
  highlightedDept.value = null;
}

function handleDeptClick(dept) {
  if (deptLongPressed) {
    deptLongPressed = false;
    return;
  }
  toggleDept(dept);
}

function startPersonPress(name) {
  personLongPressed = false;
  clearTimeout(personHighlightTimer);
  personHighlightTimer = setTimeout(() => {
    personLongPressed = true;
    if (!visiblePersons.value.has(name)) {
      visiblePersons.value = new Set([...visiblePersons.value, name]);
    }
    highlightedPerson.value = name;
  }, 400);
}

function endPersonPress() {
  clearTimeout(personHighlightTimer);
  highlightedPerson.value = null;
}

function handlePersonClick(name) {
  if (personLongPressed) {
    personLongPressed = false;
    return;
  }
  togglePerson(name);
}

const companyMonthlyData = computed(() => departmentMonthlyData.value);
const departmentMonthlyData = computed(() => Array.from({ length: 12 }, (_, i) => {
  const prefix = `${statsYear.value}-${String(i + 1).padStart(2, '0')}`;
  const monthVisits = visitList.value.filter(v => !deletedIds.has(v.id) && v.startTime.startsWith(prefix));
  const row = { month: `${i + 1}月`, '全公司': monthVisits.length };
  for (const dept of allDepts.value) {
    row[dept] = monthVisits.filter(v => employeeDepartmentsByName(v.visitor).some(department => department.name === dept)).length;
  }
  return row;
}));
const groupMonthlyData = computed(() => {
  const activeVisits = visitList.value.filter(v => !deletedIds.has(v.id));
  return Array.from({ length: 12 }, (_, i) => {
    const prefix = `${groupYear.value}-${String(i + 1).padStart(2, '0')}`;
    const monthVisits = activeVisits.filter(v => v.startTime.startsWith(prefix));
    const row = { month: `${i + 1}月`, '全小组': monthVisits.filter(v => groupMembers.value.includes(v.visitor)).length };
    for (const name of groupMembers.value) {
      row[name] = monthVisits.filter(v => v.visitor === name).length;
    }
    return row;
  });
});

const deptColors = {
  '华东销售一组': '#3b82f6', '华东销售二组': '#6366f1',
  '华南销售一组': '#10b981', '华南销售二组': '#14b8a6',
  '华北销售组': '#f59e0b', '西南销售组': '#ef4444', '西北销售组': '#8b5cf6',
};
const personColors = ['#3b82f6', '#ef4444', '#10b981', '#f59e0b', '#8b5cf6', '#ec4899', '#14b8a6', '#f97316', '#6366f1', '#84cc16'];

const companyChartOption = computed(() => {
  const series = [];
  if (showCompany.value) {
    series.push({
      name: '全公司',
      type: 'line',
      smooth: false,
      data: companyMonthlyData.value.map(d => d['全公司']),
      lineStyle: { width: 2.5, color: '#1e293b', opacity: highlightedDept.value ? 0.15 : 1 },
      itemStyle: { color: '#1e293b', opacity: highlightedDept.value ? 0.15 : 1 },
      emphasis: { focus: 'series' },
    });
  }
  for (const dept of allDepts.value.filter(d => visibleDepts.value.has(d))) {
    const isHighlighted = highlightedDept.value === dept;
    const isDimmed = highlightedDept.value && highlightedDept.value !== dept;
    series.push({
      name: dept,
      type: 'line',
      smooth: false,
      data: departmentMonthlyData.value.map(d => d[dept] || 0),
      lineStyle: { width: isHighlighted ? 3 : 2, color: deptColors[dept] || '#6b7280', opacity: isDimmed ? 0.15 : 1 },
      itemStyle: { color: deptColors[dept] || '#6b7280', opacity: isDimmed ? 0.15 : 1 },
      symbolSize: isHighlighted ? 10 : 6,
      emphasis: { focus: 'series' },
    });
  }
  return {
    tooltip: { trigger: 'axis', confine: true },
	    legend: { show: true, bottom: 0, type: 'scroll', textStyle: { fontSize: 12 } },
	    grid: { left: 8, right: 16, top: 8, bottom: 54, containLabel: true },
	    xAxis: { type: 'category', data: departmentMonthlyData.value.map(d => d.month), axisLabel: { fontSize: 12 }, axisLine: { lineStyle: { color: '#9ca3af' } } },
	    yAxis: { type: 'value', axisLabel: { fontSize: 12 }, axisLine: { lineStyle: { color: '#9ca3af' } } },
    series,
  };
});

const groupChartOption = computed(() => {
  const series = [];
  if (showGroupAll.value) {
    series.push({
      name: '全小组',
      type: 'line',
      smooth: false,
      data: groupMonthlyData.value.map(d => d['全小组']),
      lineStyle: { width: 2.5, color: '#1e293b', opacity: highlightedPerson.value ? 0.15 : 1 },
      itemStyle: { color: '#1e293b', opacity: highlightedPerson.value ? 0.15 : 1 },
      emphasis: { focus: 'series' },
    });
  }
  groupMembers.value.filter(n => visiblePersons.value.has(n)).forEach((name, idx) => {
    const isHighlighted = highlightedPerson.value === name;
    const isDimmed = highlightedPerson.value && highlightedPerson.value !== name;
    series.push({
      name,
      type: 'line',
      smooth: false,
      data: groupMonthlyData.value.map(d => d[name] || 0),
      lineStyle: { width: isHighlighted ? 3 : 2, color: personColors[idx % personColors.length], opacity: isDimmed ? 0.15 : 1 },
      itemStyle: { color: personColors[idx % personColors.length], opacity: isDimmed ? 0.15 : 1 },
      symbolSize: isHighlighted ? 10 : 6,
      emphasis: { focus: 'series' },
    });
  });
  return {
    tooltip: { trigger: 'axis', confine: true },
	    legend: { show: true, bottom: 0, type: 'scroll', textStyle: { fontSize: 12 } },
	    grid: { left: 8, right: 16, top: 8, bottom: 54, containLabel: true },
	    xAxis: { type: 'category', data: groupMonthlyData.value.map(d => d.month), axisLabel: { fontSize: 12 }, axisLine: { lineStyle: { color: '#9ca3af' } } },
	    yAxis: { type: 'value', axisLabel: { fontSize: 12 }, axisLine: { lineStyle: { color: '#9ca3af' } } },
    series,
  };
});

const totalYearVisits = computed(() => visitList.value.filter(v => !deletedIds.has(v.id) && v.startTime.startsWith(String(statsYear.value))).length);
const groupTotalYearVisits = computed(() => visitList.value.filter(v => !deletedIds.has(v.id) && v.startTime.startsWith(String(groupYear.value)) && groupMembers.value.includes(v.visitor)).length);

// Initialize visiblePersons when component mounts
visiblePersons.value = new Set(groupMembers.value);
</script>

<template>
  <!-- ===== Visit List ===== -->
  <div v-if="subPage === 'crm-visit-list'" class="relative flex h-full min-h-0 flex-1 flex-col overflow-hidden">
    <CrmVisitTable
      :visits="visitList"
      :customers="customerList"
      :salespeople="activeSalespeople"
      :deleted-ids="deletedIds"
      :page-size="listPageSize"
      @row-click="openListDetail"
    >
      <template #actions>
        <button class="flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm text-white transition-colors hover:bg-blue-700" @click="showRegister = true; resetRegForm()">
          <Plus class="h-4 w-4" /> 登记拜访
        </button>
      </template>
    </CrmVisitTable>

    <CrmVisitDetailDrawer
      :visit="listDetail"
      :customers="customerList"
      :salespeople="activeSalespeople"
      :deleted-ids="deletedIds"
      :visit-purposes="visitPurposes"
      @close="closeListDetail"
      @update="handleListDetailUpdate"
      @delete="handleDetailDelete"
      @restore="handleDetailRestore"
      @open-customer="openCustomerDetailFromVisit"
    />

    <!-- List detail drawer -->
    <Teleport to="body">
      <template v-if="false && listDetail">
        <div class="fixed inset-0 z-40 bg-black/20" v-backdrop-dismiss="closeListDetail" />
        <div class="crm-drawer-slide-in fixed right-0 top-0 z-50 flex h-full w-[50vw] max-w-[90vw] flex-col bg-white shadow-xl">
          <div class="flex shrink-0 items-center justify-between border-b border-gray-100 px-5 py-4">
            <div class="flex items-center gap-2">
              <h3 class="text-gray-900">{{ listDetail.customerName }} - 拜访详情</h3>
              <span v-if="deletedIds.has(listDetail.id)" class="rounded-full bg-red-100 px-2 py-0.5 text-xs text-red-600">已删除</span>
            </div>
            <button class="rounded-full p-1 text-gray-400 transition-colors hover:bg-gray-100" @click="closeListDetail">
              <X class="h-5 w-5" />
            </button>
          </div>
          <div class="flex-1 space-y-4 overflow-y-auto p-5">
            <div><p class="text-xs text-gray-400">拜访时间</p><p class="mt-0.5 text-sm text-gray-800">{{ listDetail.startTime }}</p></div>
            <div><p class="text-xs text-gray-400">拜访人员</p><p class="mt-0.5 text-sm text-gray-800">{{ listDetail.visitor }}</p></div>
            <div>
              <p class="text-xs text-gray-400">客户名称</p>
              <button class="mt-0.5 text-left text-sm font-medium text-blue-600 transition-colors hover:text-blue-700 hover:underline" @click="openCustomerDetailFromVisit(listDetail)">
                {{ listDetail.customerName }}
              </button>
            </div>
            <div>
              <div class="mb-1.5 flex items-center justify-between">
                <p class="text-xs text-gray-400">客户联系人</p>
                <span v-if="listEditing" class="text-[11px] text-gray-400">已选 {{ editorSelectedCount(listContactEditor) }} 人</span>
              </div>
              <div v-if="listEditing" class="visit-contact-scroll cursor-grab overflow-auto rounded-lg border border-gray-200 bg-white active:cursor-grabbing" style="scrollbar-width:none" @mousedown="startVisitContactDrag" @mousemove="moveVisitContactDrag" @mouseup="endVisitContactDrag" @mouseleave="endVisitContactDrag">
                <table class="w-full min-w-[650px] table-fixed border-separate border-spacing-0 text-xs">
                  <colgroup>
                    <col style="width:56px;min-width:56px" />
                    <col style="width:118px;min-width:118px" />
                    <col style="width:128px;min-width:128px" />
                    <col style="width:128px;min-width:128px" />
                    <col style="width:96px;min-width:96px" />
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
                    <tr v-for="ct in editorContactRows(listContactEditor)" :key="ct.id" class="group hover:bg-blue-50">
                      <td class="sticky left-0 z-10 border-b border-r border-gray-200 bg-white px-2 py-2 text-center shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                        <button class="inline-flex h-4 w-4 items-center justify-center rounded border transition-colors" :class="isContactSelected(listContactEditor, ct.id) ? 'border-blue-500 bg-blue-500 text-white' : 'border-gray-300 bg-white text-transparent'" @click="toggleContactSelection(listContactEditor, ct.id)">
                          <Check class="h-3 w-3" />
                        </button>
                      </td>
                      <td class="sticky left-[56px] z-10 border-b border-r border-gray-200 bg-white px-2 py-2 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                        <input v-if="listContactEditor.editingId === ct.id" v-model="listContactEditor.form.name" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="姓名" />
                        <span v-else class="font-medium text-gray-800">{{ ct.name || '-' }}</span>
                      </td>
                      <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                        <input v-if="listContactEditor.editingId === ct.id" v-model="listContactEditor.form.phone" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="手机号" />
                        <span v-else class="text-gray-600">{{ ct.phone || '-' }}</span>
                      </td>
                      <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                        <input v-if="listContactEditor.editingId === ct.id" v-model="listContactEditor.form.wechat" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="微信" />
                        <span v-else class="text-gray-600">{{ ct.wechat || '-' }}</span>
                      </td>
                      <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                        <input v-if="listContactEditor.editingId === ct.id" v-model="listContactEditor.form.position" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="职位" />
                        <span v-else class="text-gray-600">{{ ct.position || '-' }}</span>
                      </td>
                      <td class="sticky right-0 z-10 border-b border-l border-gray-200 bg-white px-2 py-2 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                        <div v-if="listContactEditor.editingId === ct.id" class="flex justify-center gap-1">
                          <template v-if="listContactEditor.confirmDeleteId === ct.id">
                            <button class="rounded bg-red-50 p-1 text-red-600 hover:bg-red-100" title="确认删除" @click="deleteContactFor(listContactEditor, ct.id)"><Check class="h-3.5 w-3.5" /></button>
                            <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="listContactEditor.confirmDeleteId = null"><X class="h-3.5 w-3.5" /></button>
                          </template>
                          <template v-else>
                            <button class="rounded bg-green-50 p-1 text-green-600 hover:bg-green-100" title="保存" @click="saveContactEditFor(listContactEditor)"><Check class="h-3.5 w-3.5" /></button>
                            <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="cancelContactEditFor(listContactEditor)"><X class="h-3.5 w-3.5" /></button>
                            <button class="rounded p-1 text-red-500 hover:bg-red-50" title="删除" @click="listContactEditor.confirmDeleteId = ct.id"><Trash2 class="h-3.5 w-3.5" /></button>
                          </template>
                        </div>
                        <button v-else-if="!listContactEditor.newContact" class="mx-auto flex rounded bg-blue-50 p-1 text-blue-600 hover:bg-blue-100" title="编辑" @click="startContactEditFor(listContactEditor, ct)">
                          <Pencil class="h-3.5 w-3.5" />
                        </button>
                      </td>
                    </tr>
                    <tr v-if="listContactEditor.newContact" class="bg-blue-50">
                      <td class="sticky left-0 z-10 border-b border-r border-blue-100 bg-blue-50 px-2 py-2 text-center text-blue-500 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)]"><Check class="mx-auto h-3.5 w-3.5" /></td>
                      <td class="sticky left-[56px] z-10 border-b border-r border-blue-100 bg-blue-50 px-2 py-2 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)]"><input v-model="listContactEditor.newContact.name" autofocus class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="姓名" /></td>
                      <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="listContactEditor.newContact.phone" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="手机号" /></td>
                      <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="listContactEditor.newContact.wechat" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="微信" /></td>
                      <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="listContactEditor.newContact.position" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="职位" /></td>
                      <td class="sticky right-0 z-10 border-b border-l border-blue-100 bg-blue-50 px-2 py-2 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)]">
                        <div class="flex justify-center gap-1">
                          <button class="rounded bg-green-50 p-1 text-green-600 hover:bg-green-100" title="保存" @click="saveNewContactFor(listContactEditor)"><Check class="h-3.5 w-3.5" /></button>
                          <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="listContactEditor.newContact = null"><X class="h-3.5 w-3.5" /></button>
                        </div>
                      </td>
                    </tr>
                    <tr v-else-if="!listContactEditor.editingId" class="cursor-pointer border-t border-dashed border-gray-200 hover:bg-blue-50/40" @click="startNewContactFor(listContactEditor)">
                      <td colspan="6" class="px-3 py-2 text-center text-xs font-medium text-blue-600">
                        <span class="inline-flex items-center gap-1.5"><Plus class="h-3.5 w-3.5" /> 新增联系人</span>
                      </td>
                    </tr>
                    <tr v-if="!editorContactRows(listContactEditor).length && !listContactEditor.newContact">
                      <td colspan="6" class="px-3 py-5 text-center text-xs text-gray-400">暂无联系人，可新增</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div v-else class="overflow-hidden rounded-lg border border-gray-100">
                <table class="w-full table-fixed text-xs">
                  <thead class="bg-gray-50 text-gray-500">
                    <tr>
                      <th class="border-b border-r border-gray-100 px-2 py-2 text-left font-medium">联系人</th>
                      <th class="border-b border-r border-gray-100 px-2 py-2 text-left font-medium">手机</th>
                      <th class="border-b border-gray-100 px-2 py-2 text-left font-medium">职位</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="ct in selectedContactsForVisit(listDetail)" :key="ct.id" class="border-b border-gray-50 last:border-0">
                      <td class="border-r border-gray-50 px-2 py-2 text-gray-800">{{ ct.name || '-' }}</td>
                      <td class="border-r border-gray-50 px-2 py-2 text-gray-600">{{ ct.phone || '-' }}</td>
                      <td class="px-2 py-2 text-gray-600">{{ ct.position || '-' }}</td>
                    </tr>
                    <tr v-if="!selectedContactsForVisit(listDetail).length">
                      <td colspan="3" class="px-3 py-4 text-center text-xs text-gray-400">未选择联系人</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
            <div>
              <p class="text-xs text-gray-400">拜访目的</p>
              <CrmSearchableSelect v-if="listEditing" v-model="listEditPurpose" :options="visitPurposes" class="mt-0.5" :clearable="false" search-placeholder="搜索拜访目的" aria-label="拜访目的" />
              <p v-else class="mt-0.5 text-sm text-gray-800">{{ listDetail.purpose }}</p>
            </div>
            <div>
              <p class="text-xs text-gray-400">备注</p>
              <textarea v-if="listEditing" v-model="listEditSummary" class="mt-0.5 min-h-[80px] w-full resize-none rounded-2xl border border-gray-200 bg-gray-50 px-4 py-2 text-sm outline-none" placeholder="输入备注" />
              <p v-else class="mt-0.5 text-sm text-gray-800">{{ listDetail.summary || '-' }}</p>
            </div>
            <div>
              <p class="text-xs text-gray-400">当前定位</p>
              <div class="mt-0.5 flex items-center gap-2 text-sm text-gray-600">
                <Navigation class="h-4 w-4 text-blue-600" /> {{ listDetail.address }}
              </div>
            </div>
            <div>
              <p class="text-xs text-gray-400">签到凭证</p>
              <div class="mt-0.5 flex items-center justify-center gap-2 rounded-xl border border-dashed border-gray-300 p-6 text-sm text-gray-400">
                <Camera class="h-5 w-5" /> 暂无图片
              </div>
            </div>
            <div>
              <p class="text-xs text-gray-400">拜访结果</p>
              <textarea v-if="listEditing" v-model="listEditResult" class="mt-0.5 min-h-[80px] w-full resize-none rounded-2xl border border-gray-200 bg-gray-50 px-4 py-2 text-sm outline-none" placeholder="填写拜访结果" />
              <p v-else class="mt-0.5 whitespace-pre-wrap text-sm text-gray-800">{{ listDetail.result || '-' }}</p>
            </div>
          </div>
          <div v-if="!listEditing && listConfirmAction" class="mx-5 mb-3 space-y-3 rounded-xl border border-gray-200 bg-gray-50 p-4">
            <p class="text-sm text-gray-700">{{ listConfirmAction === 'delete' ? '确定要删除此拜访记录吗？删除后可恢复。' : '确定要恢复此拜访记录吗？' }}</p>
            <div class="flex gap-2">
              <button class="rounded-full px-4 py-1.5 text-sm text-white" :class="listConfirmAction === 'delete' ? 'bg-red-600 hover:bg-red-700' : 'bg-green-600 hover:bg-green-700'"
                @click="listConfirmAction === 'delete' ? handleDelete(listDetail.id) : handleRestore(listDetail.id); listConfirmAction = null">
                确定{{ listConfirmAction === 'delete' ? '删除' : '恢复' }}
              </button>
              <button class="rounded-full bg-gray-200 px-4 py-1.5 text-sm text-gray-600 hover:bg-gray-300" @click="listConfirmAction = null">取消</button>
            </div>
          </div>
          <div class="flex items-center justify-center gap-2 border-t border-gray-100 px-5 py-3">
            <template v-if="listEditing">
              <button class="flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1.5 text-sm text-blue-600 transition-colors hover:bg-blue-100" @click="saveListEdit">
                <Save class="h-3.5 w-3.5" /> 保存
              </button>
              <button class="flex items-center gap-1.5 rounded-full bg-gray-100 px-3 py-1.5 text-sm text-gray-600 transition-colors hover:bg-gray-200" @click="cancelListEdit">
                <X class="h-3.5 w-3.5" /> 取消
              </button>
            </template>
            <template v-else>
              <button v-if="!deletedIds.has(listDetail.id)" class="flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1.5 text-sm text-blue-600 transition-colors hover:bg-blue-100" @click="startListEdit">
                <Pencil class="h-3.5 w-3.5" /> 编辑
              </button>
              <button class="flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm transition-colors" :class="deletedIds.has(listDetail.id) ? 'bg-green-50 text-green-600 hover:bg-green-100' : 'bg-red-50 text-red-600 hover:bg-red-100'" @click="listConfirmAction = deletedIds.has(listDetail.id) ? 'restore' : 'delete'">
                <RotateCcw v-if="deletedIds.has(listDetail.id)" class="h-3.5 w-3.5" />
                <Trash2 v-else class="h-3.5 w-3.5" />
                {{ deletedIds.has(listDetail.id) ? '恢复' : '删除' }}
              </button>
            </template>
          </div>
        </div>
      </template>
    </Teleport>

    <!-- Register drawer -->
    <Teleport to="body">
      <template v-if="showRegister">
        <div class="fixed inset-0 z-40 bg-black/20" v-backdrop-dismiss="() => { !regSubmitting && (showRegister = false, resetRegForm()) }" />
        <div class="crm-drawer-slide-in fixed right-0 top-0 z-50 flex h-full w-[50vw] max-w-[90vw] flex-col bg-white shadow-xl">
          <div class="flex shrink-0 items-center justify-between border-b border-gray-100 px-5 py-4">
            <h3 class="text-gray-900">登记拜访</h3>
            <button class="rounded-md p-1 text-gray-400 transition-colors hover:bg-gray-100" @click="!regSubmitting && (showRegister = false, resetRegForm())">
              <X class="h-5 w-5" />
            </button>
          </div>
          <div class="flex-1 space-y-4 overflow-y-auto p-5">
            <div v-if="regSuccess" class="flex flex-col items-center justify-center py-16 space-y-3">
              <div class="flex h-14 w-14 items-center justify-center rounded-md bg-green-100">
                <Check class="h-7 w-7 text-green-600" />
              </div>
              <p class="text-sm text-gray-700">登记成功</p>
            </div>
            <template v-else>
              <div><p class="text-xs text-gray-400">拜访时间</p><p class="mt-0.5 text-sm text-gray-800">{{ new Date().toLocaleString('zh-CN') }}</p></div>
              <div class="grid grid-cols-2 gap-3">
                <div class="flex min-h-[50px] items-center justify-between gap-3 rounded-md border border-gray-200 bg-gray-50 px-3 py-2.5">
                  <div class="flex items-center gap-2 text-gray-500">
                    <Users class="h-4 w-4" />
                    <span class="text-xs font-medium">拜访人员</span>
                  </div>
                  <div class="min-w-0 max-w-[7.5rem] truncate text-right text-[15px] font-semibold text-gray-800" :title="registerVisitorName || '-'">
                    {{ registerVisitorName || '-' }}
                  </div>
                </div>
                <div class="flex min-h-[50px] items-center justify-between gap-3 rounded-md border border-gray-200 bg-gray-50 px-3 py-2.5">
                  <div class="flex items-center gap-2 text-gray-500">
                    <Building class="h-4 w-4" />
                    <span class="text-xs font-medium">所属部门</span>
                  </div>
                  <div class="min-w-0 max-w-[8rem] truncate text-right text-[15px] font-semibold text-gray-800" :title="registerVisitorDepartment || '-'">
                    {{ registerVisitorDepartment || '-' }}
                  </div>
                </div>
              </div>
              <!-- Customer -->
              <div>
                <p class="text-xs text-gray-400 mb-0.5">客户名称 *</p>
                <div class="relative" data-reg-customer-picker @mousedown.stop @click.stop>
                  <button
                    type="button"
                    class="crm-filter-trigger h-10 w-full gap-2 px-3 text-sm"
                    style="justify-content:flex-start;text-align:left;text-align-last:left"
                    :class="{ 'is-active': regCustomer, 'is-open': regCustomerFocused }"
                    @click="toggleRegisterCustomerPicker"
                  >
                    <span class="crm-filter-value flex-1 text-left" :class="regCustomer ? '' : 'text-slate-400'">{{ regCustomer || '搜索选择客户' }}</span>
                    <span v-if="regCustomer" class="crm-filter-clear" @click.stop="clearRegisterCustomer">x</span>
                  </button>
		                  <div v-if="regCustomerFocused" data-keyboard-menu class="crm-filter-menu z-[80] max-h-[252px] w-full min-w-[260px] overscroll-contain" @wheel.stop>
                    <div class="crm-filter-search-wrap">
                      <input
                        ref="regCustomerSearchInput"
                        v-model.trim="regCustomerSearch"
                        class="crm-filter-search"
                        placeholder="搜索客户"
                        @click.stop
                        @mousedown.stop
                        @keydown="onRegisterSearchKeydown($event, 'customer')"
                      />
                    </div>
                    <div data-keyboard-scroll class="max-h-[178px] overflow-y-auto" style="scrollbar-width:none">
                      <button
                        v-for="(c, index) in customerSuggestions"
                        :key="c.id"
                        data-keyboard-option
                        type="button"
                        class="crm-filter-option items-start justify-start py-2"
                        :class="{ 'is-selected': registerActiveIndex.customer === index }"
                        @mousedown.prevent
                        @click="selectRegisterCustomer(c)"
                      >
                        <Check v-if="regCustomer === c.name" class="mr-1 mt-0.5 h-3.5 w-3.5 shrink-0" />
                        <span v-else class="mr-1 mt-0.5 h-3.5 w-3.5 shrink-0"></span>
                        <span class="min-w-0 flex-1 text-left">
                          <span class="block truncate text-xs font-semibold leading-4">{{ c.name }}</span>
                          <span class="mt-0.5 flex min-w-0 items-center gap-1.5 text-[11px] font-medium leading-4 opacity-70">
                            <span class="max-w-[7rem] truncate">{{ registerCustomerOwnerLabel(c) }}</span>
                            <span class="h-3 w-px shrink-0 bg-current opacity-30"></span>
                            <span class="min-w-0 truncate">{{ registerCustomerAreaLabel(c) }}</span>
                          </span>
                        </span>
                      </button>
                      <div v-if="!customerSuggestions.length" class="crm-filter-empty">无匹配客户</div>
                    </div>
                    <button
                      type="button"
                      class="mt-1 flex w-full shrink-0 items-center justify-center gap-1.5 rounded-[5px] border-t border-gray-100 px-4 py-2 text-xs font-semibold text-blue-600 transition-colors hover:bg-blue-50"
                      @mousedown.prevent
                      @click="openNewCustomerModal"
                    >
                      <Plus class="h-3.5 w-3.5" />新增客户
                    </button>
                  </div>
                </div>
              </div>
              <!-- Contacts -->
              <div>
                <div class="mb-1.5 flex items-center justify-between">
                  <p class="text-xs text-gray-400">客户联系人</p>
                  <span class="text-[11px] text-gray-400">{{ regContactEditor.customerId ? `已选 ${editorSelectedCount(regContactEditor)} 人` : '请先选择客户' }}</span>
                </div>
                <div class="visit-contact-scroll cursor-grab overflow-auto rounded-md border border-gray-200 bg-white active:cursor-grabbing" style="scrollbar-width:none" @mousedown="startVisitContactDrag" @mousemove="moveVisitContactDrag" @mouseup="endVisitContactDrag" @mouseleave="endVisitContactDrag">
                  <table class="w-full min-w-[650px] table-fixed border-separate border-spacing-0 text-xs">
                    <colgroup>
                      <col style="width:56px;min-width:56px" />
                      <col style="width:118px;min-width:118px" />
                      <col style="width:128px;min-width:128px" />
                      <col style="width:128px;min-width:128px" />
                      <col style="width:96px;min-width:96px" />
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
                        v-for="ct in editorContactRows(regContactEditor)"
                        :key="ct.id"
                        class="group cursor-pointer hover:bg-blue-50"
                        :class="{ 'bg-blue-50': isContactSelected(regContactEditor, ct.id) }"
                        @click="toggleRegisterContactRowSelection($event, ct.id)"
                      >
                        <td class="sticky left-0 z-10 border-b border-r border-gray-200 px-2 py-2 text-center shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors" :class="registerContactCellClass(ct.id)">
                          <button class="inline-flex h-4 w-4 items-center justify-center rounded border transition-colors" :class="isContactSelected(regContactEditor, ct.id) ? 'border-blue-500 bg-blue-500 text-white' : 'border-gray-300 bg-white text-transparent'" @click="toggleContactSelection(regContactEditor, ct.id)">
                            <Check class="h-3 w-3" />
                          </button>
                        </td>
                        <td class="sticky left-[56px] z-10 border-b border-r border-gray-200 px-2 py-2 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors" :class="registerContactCellClass(ct.id)">
                          <input v-if="regContactEditor.editingId === ct.id" v-model="regContactEditor.form.name" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="姓名" />
                          <span v-else class="font-medium text-gray-800">{{ ct.name || '-' }}</span>
                        </td>
                        <td class="border-b border-r border-gray-200 px-2 py-2 transition-colors" :class="registerContactCellClass(ct.id)">
                          <input v-if="regContactEditor.editingId === ct.id" v-model="regContactEditor.form.phone" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="手机号" />
                          <span v-else class="text-gray-600">{{ ct.phone || '-' }}</span>
                        </td>
                        <td class="border-b border-r border-gray-200 px-2 py-2 transition-colors" :class="registerContactCellClass(ct.id)">
                          <input v-if="regContactEditor.editingId === ct.id" v-model="regContactEditor.form.wechat" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="微信" />
                          <span v-else class="text-gray-600">{{ ct.wechat || '-' }}</span>
                        </td>
                        <td class="border-b border-r border-gray-200 px-2 py-2 transition-colors" :class="registerContactCellClass(ct.id)">
                          <input v-if="regContactEditor.editingId === ct.id" v-model="regContactEditor.form.position" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="职位" />
                          <span v-else class="text-gray-600">{{ ct.position || '-' }}</span>
                        </td>
                        <td class="sticky right-0 z-10 border-b border-l border-gray-200 px-2 py-2 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors" :class="registerContactCellClass(ct.id)" data-contact-action>
                          <div v-if="regContactEditor.editingId === ct.id" class="flex justify-center gap-1">
                            <template v-if="regContactEditor.confirmDeleteId === ct.id">
                              <button class="rounded bg-red-50 p-1 text-red-600 hover:bg-red-100" title="确认删除" @click="deleteContactFor(regContactEditor, ct.id)"><Check class="h-3.5 w-3.5" /></button>
                              <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="regContactEditor.confirmDeleteId = null"><X class="h-3.5 w-3.5" /></button>
                            </template>
                            <template v-else>
                              <button class="rounded bg-green-50 p-1 text-green-600 hover:bg-green-100" title="保存" @click="saveContactEditFor(regContactEditor)"><Check class="h-3.5 w-3.5" /></button>
                              <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="cancelContactEditFor(regContactEditor)"><X class="h-3.5 w-3.5" /></button>
                              <button class="rounded p-1 text-red-500 hover:bg-red-50" title="删除" @click="regContactEditor.confirmDeleteId = ct.id"><Trash2 class="h-3.5 w-3.5" /></button>
                            </template>
                          </div>
                          <button v-else-if="!regContactEditor.newContact" class="mx-auto flex rounded bg-blue-50 p-1 text-blue-600 hover:bg-blue-100" title="编辑" @click="startContactEditFor(regContactEditor, ct)">
                            <Pencil class="h-3.5 w-3.5" />
                          </button>
                        </td>
                      </tr>
                      <tr v-if="regContactEditor.newContact" class="bg-blue-50">
                        <td class="sticky left-0 z-10 border-b border-r border-blue-100 bg-blue-50 px-2 py-2 text-center text-blue-500 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)]"><Check class="mx-auto h-3.5 w-3.5" /></td>
                        <td class="sticky left-[56px] z-10 border-b border-r border-blue-100 bg-blue-50 px-2 py-2 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)]"><input v-model="regContactEditor.newContact.name" autofocus class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="姓名" /></td>
                        <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="regContactEditor.newContact.phone" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="手机号" /></td>
                        <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="regContactEditor.newContact.wechat" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="微信" /></td>
                        <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="regContactEditor.newContact.position" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="职位" /></td>
                        <td class="sticky right-0 z-10 border-b border-l border-blue-100 bg-blue-50 px-2 py-2 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)]">
                          <div class="flex justify-center gap-1">
                            <button class="rounded bg-green-50 p-1 text-green-600 hover:bg-green-100" title="保存" @click="saveNewContactFor(regContactEditor)"><Check class="h-3.5 w-3.5" /></button>
                            <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="regContactEditor.newContact = null"><X class="h-3.5 w-3.5" /></button>
                          </div>
                        </td>
                      </tr>
                      <tr v-else-if="regContactEditor.customerId && !regContactEditor.editingId" class="cursor-pointer border-t border-dashed border-gray-200 hover:bg-blue-50/40" @click="startNewContactFor(regContactEditor)">
                        <td colspan="6" class="px-3 py-2 text-center text-xs font-medium text-blue-600">
                          <span class="inline-flex items-center gap-1.5"><Plus class="h-3.5 w-3.5" /> 新增联系人</span>
                        </td>
                      </tr>
                      <tr v-if="!regContactEditor.customerId">
                        <td colspan="6" class="px-3 py-5 text-center text-xs text-gray-400">选择客户后显示联系人</td>
                      </tr>
                      <tr v-else-if="!editorContactRows(regContactEditor).length && !regContactEditor.newContact">
                        <td colspan="6" class="px-3 py-5 text-center text-xs text-gray-400">暂无联系人，可新增</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
              <!-- Purpose -->
              <div>
                <p class="text-xs text-gray-400 mb-0.5">拜访目的 *</p>
                <div class="relative" data-reg-purpose-picker>
                  <button
                    type="button"
                    class="flex w-full items-center justify-between rounded-md border border-gray-200 bg-gray-50 px-4 py-2 text-left text-sm outline-none transition-colors"
                    :class="regPurposeOpen ? 'border-blue-400 ring-2 ring-blue-50' : 'hover:border-gray-300'"
                    @click="regPurposeOpen = !regPurposeOpen"
                  >
                    <span :class="regPurpose ? 'text-gray-800' : 'text-gray-400'">{{ regPurpose || '请选择拜访目的' }}</span>
                    <ChevronDown class="h-4 w-4 text-gray-400 transition-transform" :class="regPurposeOpen ? 'rotate-180' : ''" />
                  </button>
                  <div v-if="regPurposeOpen" class="absolute left-0 right-0 top-full z-[80] mt-1 overflow-hidden rounded-md border border-gray-200 bg-white shadow-lg">
                    <button
                      v-for="p in visitPurposes"
                      :key="p"
                      type="button"
                      class="flex w-full items-center justify-between px-4 py-2 text-left text-sm transition-colors hover:bg-blue-50"
                      :class="regPurpose === p ? 'bg-blue-50 text-blue-700' : 'text-gray-800'"
                      @click="regPurpose = p; regPurposeOpen = false"
                    >
                      <span>{{ p }}</span>
                      <Check v-if="regPurpose === p" class="h-3.5 w-3.5 text-blue-600" />
                    </button>
                  </div>
                </div>
              </div>
              <!-- Remark -->
              <div>
                <p class="text-xs text-gray-400 mb-0.5">备注</p>
                <textarea v-model="regRemark" class="min-h-[80px] w-full resize-none rounded-md border border-gray-200 bg-gray-50 px-4 py-2 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-50" placeholder="输入备注（选填）" />
              </div>
              <!-- Location -->
              <div>
                <p class="text-xs text-gray-400">当前定位</p>
                <div class="mt-0.5 flex items-center gap-2 text-sm text-gray-600">
                  <Navigation class="h-4 w-4 text-blue-600" /> 暂无定位
                </div>
              </div>
              <!-- Photo -->
              <div>
                <p class="text-xs text-gray-400">签到凭证</p>
                <div class="mt-0.5 flex cursor-pointer items-center justify-center gap-2 rounded-md border border-dashed border-gray-300 p-6 text-sm text-gray-400 transition-colors hover:border-blue-400">
                  <Camera class="h-5 w-5" /> 点击上传图片
                </div>
              </div>
              <p v-if="regSubmitError" class="rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600">{{ regSubmitError }}</p>
              <button
                :disabled="!canSubmit"
                class="w-full rounded-md py-2 text-sm transition-colors"
                :class="canSubmit ? 'bg-blue-600 text-white hover:bg-blue-700' : 'cursor-not-allowed bg-gray-200 text-gray-400'"
                @click="handleRegSubmit"
              >{{ regSubmitting ? '提交中...' : '提交' }}</button>
            </template>
          </div>
        </div>
      </template>
    </Teleport>

  </div>

  <!-- ===== Stats ===== -->
  <div v-else-if="subPage === 'crm-visit-stats'" class="h-full min-h-0 space-y-5 overflow-y-auto pb-4" style="scrollbar-width:none">
    <div class="flex min-h-[660px] flex-col gap-3">
      <div class="flex min-h-0 flex-1 gap-3">
        <div class="flex w-72 shrink-0 flex-col overflow-hidden rounded-lg border border-gray-200 bg-white">
          <div class="grid grid-cols-[28px_1.2fr_0.8fr_32px] items-center border-b border-gray-100 px-3 py-2 text-xs text-gray-400">
            <span>#</span><span>小组</span><span>姓名</span><span class="text-right">次数</span>
          </div>
          <div class="space-y-1.5 border-b border-gray-100 px-2.5 py-2">
            <div class="flex flex-wrap gap-1">
              <button
                v-for="g in allDepts"
                :key="g"
                class="rounded-md px-1.5 py-0.5 text-xs transition-colors"
                :class="selectedGroups.includes(g) ? 'bg-blue-600 text-white' : 'bg-gray-100 text-gray-500 hover:bg-gray-200'"
                @click="selectedGroups.includes(g) ? selectedGroups.splice(selectedGroups.indexOf(g), 1) : selectedGroups.push(g)"
              >{{ g }}</button>
              <button v-if="selectedGroups.length > 0" class="px-1.5 py-0.5 text-xs text-gray-400 hover:text-gray-600" @click="selectedGroups.length = 0">清除</button>
            </div>
            <div class="flex items-center gap-2 rounded-md border border-gray-200 bg-gray-50 px-2 py-1 focus-within:border-blue-400 focus-within:ring-1 focus-within:ring-blue-100">
              <Search class="h-3.5 w-3.5 shrink-0 text-gray-400" />
              <input v-model.trim="rankSearch" placeholder="搜索姓名..." class="flex-1 bg-transparent text-xs outline-none placeholder:text-gray-300" />
            </div>
          </div>
          <div class="flex-1 divide-y divide-gray-100 overflow-y-auto" style="scrollbar-width:none">
            <button
              v-for="sp in filteredRankings"
              :key="sp.id"
              class="grid w-full grid-cols-[28px_1.2fr_0.8fr_32px] items-center px-3 py-2 text-left transition-colors hover:bg-blue-50"
              :class="sp.id === selectedPerson?.id ? 'bg-blue-50' : ''"
	              @click="selectRankPerson(sp)"
            >
              <span class="flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-xs"
                :class="rankings.findIndex(r => r.id === sp.id) < 3 ? 'bg-blue-600 text-white' : 'bg-gray-200 text-gray-500'">
                {{ rankings.findIndex(r => r.id === sp.id) + 1 }}
              </span>
              <span class="truncate text-xs text-gray-400">{{ sp.group }}</span>
              <span class="truncate text-sm" :class="sp.id === selectedPerson?.id ? 'text-blue-600' : 'text-gray-800'">{{ sp.name }}</span>
              <span class="text-right text-sm text-gray-700">{{ sp.total }}</span>
            </button>
          </div>
        </div>

        <div class="relative flex-1 overflow-y-auto rounded-lg border border-gray-200 bg-white" style="scrollbar-width:none">
          <div class="flex items-center gap-2 border-b border-gray-100 px-3 py-1.5">
            <CalendarDays class="h-4 w-4 text-gray-400" />
            <button class="rounded p-1 hover:bg-gray-100" @click="changeOvMonth(-1)"><ChevronLeft class="h-4 w-4 text-gray-500" /></button>
            <span class="min-w-[90px] text-center text-sm text-gray-800">{{ ovYear }}年{{ ovMonth + 1 }}月</span>
            <button class="rounded p-1 hover:bg-gray-100" @click="changeOvMonth(1)"><ChevronRight class="h-4 w-4 text-gray-500" /></button>
            <button class="ml-1 text-xs text-blue-600 hover:text-blue-700" @click="ovYear = now.getFullYear(); ovMonth = now.getMonth()">本月</button>
            <div class="ml-auto flex items-center gap-2 text-xs text-gray-400">
              <span>拜访 <span class="text-blue-600">{{ totalVisitsInMonth }}</span> 次</span>
              <span>覆盖 <span class="text-blue-600">{{ visitDays }}</span> 天</span>
            </div>
          </div>
          <div
            v-if="tooltip.visible && tooltip.items.length"
            class="pointer-events-none fixed z-50 -translate-x-1/2 -translate-y-full space-y-2 rounded-lg border border-gray-200 bg-white px-4 py-3 text-sm text-gray-700 shadow-lg"
            :style="{ left: tooltip.x + 'px', top: tooltip.y + 'px', minWidth: '200px' }"
          >
            <div class="text-xs text-gray-400">{{ ovYear }}.{{ String(ovMonth+1).padStart(2,'0') }}.{{ String(tooltip.day).padStart(2,'0') }} 共{{ tooltip.items.length }}次拜访</div>
	            <div v-for="(v, i) in tooltip.items" :key="i" class="border-t border-gray-100 pt-1.5 first:border-0 first:pt-0">
	              <div class="text-xs text-gray-500">
	                <span class="mr-1 inline-block h-1.5 w-1.5 rounded-full bg-blue-500 align-middle" />
	                {{ v.startTime.slice(11) }} · {{ v.purpose }}
	              </div>
	              <div class="text-gray-900">{{ v.customerName }}</div>
	              <div class="text-xs text-gray-400">{{ v.address }}</div>
	            </div>
	            <div class="absolute left-1/2 top-full h-0 w-0 -translate-x-1/2 border-l-[6px] border-r-[6px] border-t-[6px] border-transparent border-t-white drop-shadow-sm" />
	          </div>
          <div class="grid grid-cols-7 border-b border-gray-100">
            <div v-for="w in weekdayLabels" :key="w" class="py-2 text-center text-xs text-gray-400">周{{ w }}</div>
          </div>
          <div v-for="(week, wi) in calendarWeeks" :key="wi" class="grid grid-cols-7 border-b border-gray-100 last:border-b-0">
            <div
              v-for="(day, di) in week"
              :key="di"
              class="flex min-h-[68px] flex-col border-r border-gray-100 transition-colors last:border-r-0"
              :class="day && (visitsByDay.get(day)?.length ?? 0) > 0 ? 'cursor-pointer bg-blue-100 hover:bg-blue-200/70' : ''"
              @mousemove="day && visitsByDay.get(day)?.length ? showTooltip($event, day, visitsByDay.get(day)) : null"
              @mouseleave="hideTooltip"
              @click="day && visitsByDay.get(day)?.length ? (hideTooltip(), openDayDrawer(day)) : null"
            >
              <template v-if="day !== null">
                <div class="flex items-center justify-between px-2 pt-1.5">
                  <span class="flex h-6 w-6 items-center justify-center rounded-full text-sm"
                    :class="day === now.getDate() && ovMonth === now.getMonth() && ovYear === now.getFullYear() ? 'bg-blue-600 text-white' : 'text-gray-700'">
                    {{ day }}
                  </span>
                </div>
                <div class="flex flex-1 items-center justify-center">
                  <span v-if="visitsByDay.get(day)?.filter(v => !deletedIds.has(v.id)).length" class="text-sm text-blue-600">
                    {{ visitsByDay.get(day).filter(v => !deletedIds.has(v.id)).length }}
                  </span>
                  <span v-else class="text-[10px] text-gray-300">-</span>
                </div>
              </template>
              <div v-else class="min-h-[68px] bg-gray-50/40" />
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Company-wide chart -->
    <div class="flex h-[560px] flex-col rounded-lg border border-gray-200 bg-white p-4">
      <div class="mb-3 flex items-center justify-between">
        <div class="flex items-center gap-3">
          <CrmSearchableSelect v-model="statsYear" :options="statsYears.map(y => ({ value: Number(y), label: `${y}年` }))" class="w-28" :clearable="false" search-placeholder="搜索年份" aria-label="统计年份" />
          <div class="text-sm text-gray-500">共<span class="text-blue-600">{{ totalYearVisits }}</span>次</div>
        </div>
        <div class="flex flex-wrap gap-2">
          <button
            class="rounded-full border px-2.5 py-1 text-xs transition-all"
            :class="showCompany ? 'border-transparent bg-gray-800 text-white' : 'border-gray-200 bg-gray-50 text-gray-400'"
            @click="showCompany = !showCompany"
          >全公司</button>
	          <button
	            v-for="dept in allDepts"
	            :key="dept"
	            class="rounded-full border px-2.5 py-1 text-xs transition-all"
	            :class="visibleDepts.has(dept) ? 'border-transparent text-white' : 'border-gray-200 bg-gray-50 text-gray-400'"
	            :style="{
	              ...(visibleDepts.has(dept) ? { backgroundColor: deptColors[dept] || '#6b7280' } : {}),
	              ...(highlightedDept && highlightedDept !== dept ? { opacity: 0.35, filter: 'grayscale(0.6)' } : {}),
	              ...(highlightedDept === dept ? { transform: 'scale(1.1)', boxShadow: '0 0 8px rgba(59,130,246,0.5)' } : {}),
	            }"
	            @pointerdown="startDeptPress(dept)"
	            @pointerup="endDeptPress"
	            @pointerleave="endDeptPress"
	            @click="handleDeptClick(dept)"
	          >{{ dept }}</button>
        </div>
      </div>
      <div class="flex-1 min-h-0">
        <v-chart :option="companyChartOption" autoresize style="width:100%;height:100%" />
      </div>
    </div>

    <!-- Group chart -->
    <div class="flex h-[560px] flex-col rounded-lg border border-gray-200 bg-white p-4">
      <div class="mb-3 flex items-center justify-between">
        <div class="flex items-center gap-3">
          <CrmSearchableSelect v-model="groupYear" :options="statsYears.map(y => ({ value: Number(y), label: `${y}年` }))" class="w-28" :clearable="false" search-placeholder="搜索年份" aria-label="小组统计年份" />
          <CrmSearchableSelect v-model="selectedGroup" :options="allDepts" class="w-36" :clearable="false" search-placeholder="搜索小组" aria-label="统计小组" />
          <div class="text-sm text-gray-500">共<span class="text-blue-600">{{ groupTotalYearVisits }}</span>次</div>
        </div>
        <div class="flex flex-wrap gap-2">
          <button
            class="rounded-full border px-2.5 py-1 text-xs transition-all"
            :class="showGroupAll ? 'border-transparent bg-gray-800 text-white' : 'border-gray-200 bg-gray-50 text-gray-400'"
            @click="showGroupAll = !showGroupAll"
          >全小组</button>
	          <button
	            v-for="(name, idx) in groupMembers"
	            :key="name"
	            class="rounded-full border px-2.5 py-1 text-xs transition-all"
	            :class="visiblePersons.has(name) ? 'border-transparent text-white' : 'border-gray-200 bg-gray-50 text-gray-400'"
	            :style="{
	              ...(visiblePersons.has(name) ? { backgroundColor: personColors[idx % personColors.length] } : {}),
	              ...(highlightedPerson && highlightedPerson !== name ? { opacity: 0.35, filter: 'grayscale(0.6)' } : {}),
	              ...(highlightedPerson === name ? { transform: 'scale(1.1)', boxShadow: '0 0 8px rgba(59,130,246,0.5)' } : {}),
	            }"
	            @pointerdown="startPersonPress(name)"
	            @pointerup="endPersonPress"
	            @pointerleave="endPersonPress"
	            @click="handlePersonClick(name)"
	          >{{ name }}</button>
        </div>
      </div>
      <div class="flex-1 min-h-0">
        <v-chart :option="groupChartOption" autoresize style="width:100%;height:100%" />
      </div>
    </div>
  </div>

  <!-- Day detail drawer -->
  <Teleport to="body">
    <template v-if="drawerDay">
      <div class="fixed inset-0 z-40 bg-black/20" v-backdrop-dismiss="() => { drawerDay = null }" />
      <div class="crm-drawer-slide-in fixed right-0 top-0 z-50 flex h-full w-[50vw] max-w-[90vw] flex-col bg-white shadow-xl">
        <div class="flex shrink-0 items-center justify-between border-b border-gray-100 px-5 py-4">
          <div>
            <h3 class="text-gray-900">{{ selectedPerson?.name || '-' }} · {{ ovYear }}.{{ String(ovMonth+1).padStart(2,'0') }}.{{ String(drawerDay.day).padStart(2,'0') }}</h3>
            <p class="mt-0.5 text-xs text-gray-400">当日拜访路径 · 共{{ drawerDay.items.length }}次</p>
          </div>
          <button class="rounded-full p-1 text-gray-400 transition-colors hover:bg-gray-100" @click="drawerDay = null">
            <X class="h-5 w-5" />
          </button>
        </div>
        <div class="flex-1 overflow-y-auto p-5" style="scrollbar-width:none">
          <div class="relative pl-8">
            <div class="absolute bottom-2 left-[11px] top-2 w-0.5 bg-blue-200" />
            <div v-for="(v, i) in drawerDay.items" :key="v.id" class="relative pb-6 last:pb-0">
              <div v-if="deletedIds.has(v.id)" class="absolute left-[-21px] top-2.5 z-10 ml-1 h-3 w-3 rounded-full bg-gray-300" />
              <div v-else class="absolute left-[-21px] top-1 z-10 flex h-5 w-5 items-center justify-center rounded-full bg-blue-600 text-[10px] text-white">{{ activeVisitIndex(drawerDay.items, i) }}</div>
              <div
                class="cursor-pointer space-y-2 rounded-xl border p-4 transition-colors"
                :class="deletedIds.has(v.id) ? 'border-gray-100 bg-gray-50/60 opacity-60' : 'border-gray-100 bg-gray-50 hover:border-blue-200 hover:bg-blue-50/30'"
                @click.stop="openVisitDetail(v)"
              >
                <div class="flex items-center justify-between">
                  <span class="text-sm text-gray-900">{{ v.customerName }}</span>
                  <span v-if="deletedIds.has(v.id)" class="rounded-full bg-red-100 px-2 py-0.5 text-[10px] text-red-600">删除</span>
                </div>
                <div class="flex items-center gap-1.5 text-xs text-gray-500">
                  <CalendarDays class="h-3 w-3" />
                  <span>{{ v.startTime.slice(11) }}</span>
                  <span v-if="v.endTime" class="text-gray-300">→</span>
                  <span v-if="v.endTime">{{ v.endTime.slice(11) }}</span>
                </div>
                <div class="flex items-center gap-1.5 text-xs text-gray-500">
                  <Navigation class="h-3 w-3 text-blue-500" />
                  <span class="min-w-0 flex-1"><span class="crm-scroll-x" style="--crm-scroll-width: 19rem" :title="v.address"><span class="crm-scroll-x__inner">{{ v.address }}</span></span></span>
                </div>
                <div class="text-xs text-gray-500"><span class="text-gray-400">目的：</span>{{ v.purpose }}</div>
                <div v-if="v.summary" class="rounded-lg border border-gray-100 bg-white p-2 text-xs text-gray-500">
                  <span class="text-gray-400">备注：</span><span class="crm-scroll-lines inline-block align-top" style="--crm-scroll-lines-height: 3.6em" :title="v.summary"><span class="crm-scroll-lines__inner">{{ v.summary }}</span></span>
                </div>
                <div class="flex items-center gap-1.5 text-xs text-gray-300">
                  <Camera class="h-3 w-3" /><span>暂无凭证</span>
                </div>
              </div>
              <div v-if="i < drawerDay.items.length - 1" class="flex items-center gap-2 py-2 pl-1">
                <div class="flex items-center gap-1 text-[10px] text-gray-300">
                  <span>{{ v.endTime?.slice(11) || v.startTime.slice(11) }}</span>
                  <span>→</span>
                  <span>{{ drawerDay.items[i + 1].startTime.slice(11) }}</span>
                  <span class="ml-1">移动中</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </template>
  </Teleport>

  <!-- Visit detail sub-drawer -->
  <Teleport to="body">
    <template v-if="detailVisit">
      <div class="fixed inset-0 z-40 bg-black/20" v-backdrop-dismiss="closeVisitDetail" />
      <div class="crm-drawer-slide-in fixed right-0 top-0 z-50 flex h-full w-[50vw] max-w-[90vw] flex-col bg-white shadow-xl">
        <div class="flex shrink-0 items-center justify-between border-b border-gray-100 px-5 py-4">
          <div class="flex items-center gap-2">
            <h3 class="text-gray-900">{{ detailVisit.customerName }} - 拜访详情</h3>
            <span v-if="deletedIds.has(detailVisit.id)" class="rounded-full bg-red-100 px-2 py-0.5 text-xs text-red-600">已删除</span>
          </div>
          <button class="rounded-full p-1 text-gray-400 transition-colors hover:bg-gray-100" @click="closeVisitDetail">
            <X class="h-5 w-5" />
          </button>
        </div>
        <div class="flex-1 space-y-4 overflow-y-auto p-5">
          <div><p class="text-xs text-gray-400">拜访时间</p><p class="mt-0.5 text-sm text-gray-800">{{ detailVisit.startTime }}</p></div>
          <div><p class="text-xs text-gray-400">拜访人员</p><p class="mt-0.5 text-sm text-gray-800">{{ detailVisit.visitor }}</p></div>
          <div>
            <p class="text-xs text-gray-400">客户名称</p>
            <button class="mt-0.5 text-left text-sm font-medium text-blue-600 transition-colors hover:text-blue-700 hover:underline" @click="openCustomerDetailFromVisit(detailVisit)">
              {{ detailVisit.customerName }}
            </button>
          </div>
          <div>
            <div class="mb-1.5 flex items-center justify-between">
              <p class="text-xs text-gray-400">客户联系人</p>
              <span v-if="ovEditing" class="text-[11px] text-gray-400">已选 {{ editorSelectedCount(ovContactEditor) }} 人</span>
            </div>
            <div v-if="ovEditing" class="visit-contact-scroll cursor-grab overflow-auto rounded-lg border border-gray-200 bg-white active:cursor-grabbing" style="scrollbar-width:none" @mousedown="startVisitContactDrag" @mousemove="moveVisitContactDrag" @mouseup="endVisitContactDrag" @mouseleave="endVisitContactDrag">
              <table class="w-full min-w-[650px] table-fixed border-separate border-spacing-0 text-xs">
                <colgroup>
                  <col style="width:56px;min-width:56px" />
                  <col style="width:118px;min-width:118px" />
                  <col style="width:128px;min-width:128px" />
                  <col style="width:128px;min-width:128px" />
                  <col style="width:96px;min-width:96px" />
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
                  <tr v-for="ct in editorContactRows(ovContactEditor)" :key="ct.id" class="group hover:bg-blue-50">
                    <td class="sticky left-0 z-10 border-b border-r border-gray-200 bg-white px-2 py-2 text-center shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                      <button class="inline-flex h-4 w-4 items-center justify-center rounded border transition-colors" :class="isContactSelected(ovContactEditor, ct.id) ? 'border-blue-500 bg-blue-500 text-white' : 'border-gray-300 bg-white text-transparent'" @click="toggleContactSelection(ovContactEditor, ct.id)">
                        <Check class="h-3 w-3" />
                      </button>
                    </td>
                    <td class="sticky left-[56px] z-10 border-b border-r border-gray-200 bg-white px-2 py-2 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                      <input v-if="ovContactEditor.editingId === ct.id" v-model="ovContactEditor.form.name" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="姓名" />
                      <span v-else class="font-medium text-gray-800">{{ ct.name || '-' }}</span>
                    </td>
                    <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                      <input v-if="ovContactEditor.editingId === ct.id" v-model="ovContactEditor.form.phone" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="手机号" />
                      <span v-else class="text-gray-600">{{ ct.phone || '-' }}</span>
                    </td>
                    <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                      <input v-if="ovContactEditor.editingId === ct.id" v-model="ovContactEditor.form.wechat" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="微信" />
                      <span v-else class="text-gray-600">{{ ct.wechat || '-' }}</span>
                    </td>
                    <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                      <input v-if="ovContactEditor.editingId === ct.id" v-model="ovContactEditor.form.position" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="职位" />
                      <span v-else class="text-gray-600">{{ ct.position || '-' }}</span>
                    </td>
                    <td class="sticky right-0 z-10 border-b border-l border-gray-200 bg-white px-2 py-2 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                      <div v-if="ovContactEditor.editingId === ct.id" class="flex justify-center gap-1">
                        <template v-if="ovContactEditor.confirmDeleteId === ct.id">
                          <button class="rounded bg-red-50 p-1 text-red-600 hover:bg-red-100" title="确认删除" @click="deleteContactFor(ovContactEditor, ct.id)"><Check class="h-3.5 w-3.5" /></button>
                          <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="ovContactEditor.confirmDeleteId = null"><X class="h-3.5 w-3.5" /></button>
                        </template>
                        <template v-else>
                          <button class="rounded bg-green-50 p-1 text-green-600 hover:bg-green-100" title="保存" @click="saveContactEditFor(ovContactEditor)"><Check class="h-3.5 w-3.5" /></button>
                          <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="cancelContactEditFor(ovContactEditor)"><X class="h-3.5 w-3.5" /></button>
                          <button class="rounded p-1 text-red-500 hover:bg-red-50" title="删除" @click="ovContactEditor.confirmDeleteId = ct.id"><Trash2 class="h-3.5 w-3.5" /></button>
                        </template>
                      </div>
                      <button v-else-if="!ovContactEditor.newContact" class="mx-auto flex rounded bg-blue-50 p-1 text-blue-600 hover:bg-blue-100" title="编辑" @click="startContactEditFor(ovContactEditor, ct)">
                        <Pencil class="h-3.5 w-3.5" />
                      </button>
                    </td>
                  </tr>
                  <tr v-if="ovContactEditor.newContact" class="bg-blue-50">
                    <td class="sticky left-0 z-10 border-b border-r border-blue-100 bg-blue-50 px-2 py-2 text-center text-blue-500 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)]"><Check class="mx-auto h-3.5 w-3.5" /></td>
                    <td class="sticky left-[56px] z-10 border-b border-r border-blue-100 bg-blue-50 px-2 py-2 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)]"><input v-model="ovContactEditor.newContact.name" autofocus class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="姓名" /></td>
                    <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="ovContactEditor.newContact.phone" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="手机号" /></td>
                    <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="ovContactEditor.newContact.wechat" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="微信" /></td>
                    <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="ovContactEditor.newContact.position" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="职位" /></td>
                    <td class="sticky right-0 z-10 border-b border-l border-blue-100 bg-blue-50 px-2 py-2 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)]">
                      <div class="flex justify-center gap-1">
                        <button class="rounded bg-green-50 p-1 text-green-600 hover:bg-green-100" title="保存" @click="saveNewContactFor(ovContactEditor)"><Check class="h-3.5 w-3.5" /></button>
                        <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="ovContactEditor.newContact = null"><X class="h-3.5 w-3.5" /></button>
                      </div>
                    </td>
                  </tr>
                  <tr v-else-if="!ovContactEditor.editingId" class="cursor-pointer border-t border-dashed border-gray-200 hover:bg-blue-50/40" @click="startNewContactFor(ovContactEditor)">
                    <td colspan="6" class="px-3 py-2 text-center text-xs font-medium text-blue-600">
                      <span class="inline-flex items-center gap-1.5"><Plus class="h-3.5 w-3.5" /> 新增联系人</span>
                    </td>
                  </tr>
                  <tr v-if="!editorContactRows(ovContactEditor).length && !ovContactEditor.newContact">
                    <td colspan="6" class="px-3 py-5 text-center text-xs text-gray-400">暂无联系人，可新增</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div v-else class="overflow-hidden rounded-lg border border-gray-100">
              <table class="w-full table-fixed text-xs">
                <thead class="bg-gray-50 text-gray-500">
                  <tr>
                    <th class="border-b border-r border-gray-100 px-2 py-2 text-left font-medium">联系人</th>
                    <th class="border-b border-r border-gray-100 px-2 py-2 text-left font-medium">手机</th>
                    <th class="border-b border-gray-100 px-2 py-2 text-left font-medium">职位</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="ct in selectedContactsForVisit(detailVisit)" :key="ct.id" class="border-b border-gray-50 last:border-0">
                    <td class="border-r border-gray-50 px-2 py-2 text-gray-800">{{ ct.name || '-' }}</td>
                    <td class="border-r border-gray-50 px-2 py-2 text-gray-600">{{ ct.phone || '-' }}</td>
                    <td class="px-2 py-2 text-gray-600">{{ ct.position || '-' }}</td>
                  </tr>
                  <tr v-if="!selectedContactsForVisit(detailVisit).length">
                    <td colspan="3" class="px-3 py-4 text-center text-xs text-gray-400">未选择联系人</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
          <div>
            <p class="text-xs text-gray-400">拜访目的</p>
            <CrmSearchableSelect v-if="ovEditing" v-model="ovEditPurpose" :options="visitPurposes" class="mt-0.5" :clearable="false" search-placeholder="搜索拜访目的" aria-label="拜访目的" />
            <p v-else class="mt-0.5 text-sm text-gray-800">{{ detailVisit.purpose }}</p>
          </div>
          <div>
            <p class="text-xs text-gray-400">备注</p>
            <textarea v-if="ovEditing" v-model="ovEditSummary" class="mt-0.5 min-h-[80px] w-full resize-none rounded-2xl border border-gray-200 bg-gray-50 px-4 py-2 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-50" placeholder="输入备注" />
            <p v-else class="mt-0.5 text-sm text-gray-800">{{ detailVisit.summary || '-' }}</p>
          </div>
          <div>
            <p class="text-xs text-gray-400">当前定位</p>
            <div class="mt-0.5 flex items-center gap-2 text-sm text-gray-600">
              <Navigation class="h-4 w-4 text-blue-600" /> {{ detailVisit.address }}
            </div>
          </div>
          <div>
            <p class="text-xs text-gray-400">签到凭证</p>
            <div class="mt-0.5 flex items-center justify-center gap-2 rounded-xl border border-dashed border-gray-300 p-6 text-sm text-gray-400">
              <Camera class="h-5 w-5" /> 暂无图片
            </div>
          </div>
          <div>
            <p class="text-xs text-gray-400">拜访结果</p>
            <textarea v-if="ovEditing" v-model="ovEditResult" class="mt-0.5 min-h-[80px] w-full resize-none rounded-2xl border border-gray-200 bg-gray-50 px-4 py-2 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-50" placeholder="填写拜访结果" />
            <p v-else class="mt-0.5 whitespace-pre-wrap text-sm text-gray-800">{{ detailVisit.result || '-' }}</p>
          </div>
        </div>
        <div v-if="!ovEditing && ovConfirmAction" class="mx-5 mb-3 space-y-3 rounded-xl border border-gray-200 bg-gray-50 p-4">
          <p class="text-sm text-gray-700">{{ ovConfirmAction === 'delete' ? '确定要删除此拜访记录吗？删除后可在详情中恢复。' : '确定要恢复此拜访记录吗？' }}</p>
          <div class="flex items-center gap-2">
            <button
              class="rounded-full px-4 py-1.5 text-sm text-white transition-colors"
              :class="ovConfirmAction === 'delete' ? 'bg-red-600 hover:bg-red-700' : 'bg-green-600 hover:bg-green-700'"
              @click="ovConfirmAction === 'delete' ? handleDelete(detailVisit.id) : handleRestore(detailVisit.id); ovConfirmAction = null; detailVisit = { ...detailVisit }"
            >确定{{ ovConfirmAction === 'delete' ? '删除' : '恢复' }}</button>
            <button class="rounded-full bg-gray-200 px-4 py-1.5 text-sm text-gray-600 transition-colors hover:bg-gray-300" @click="ovConfirmAction = null">取消</button>
          </div>
        </div>
        <div class="flex items-center justify-center gap-2 border-t border-gray-100 px-5 py-3">
          <template v-if="ovEditing">
            <button class="flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1.5 text-sm text-blue-600 transition-colors hover:bg-blue-100" @click="saveOvEdit">
              <Save class="h-3.5 w-3.5" /> 保存
            </button>
            <button class="flex items-center gap-1.5 rounded-full bg-gray-100 px-3 py-1.5 text-sm text-gray-600 transition-colors hover:bg-gray-200" @click="cancelOvEdit">
              <X class="h-3.5 w-3.5" /> 取消
            </button>
          </template>
          <template v-else>
            <button v-if="!deletedIds.has(detailVisit.id)" class="flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1.5 text-sm text-blue-600 transition-colors hover:bg-blue-100" @click="startOvEdit">
              <Pencil class="h-3.5 w-3.5" /> 编辑
            </button>
            <button
              class="flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm transition-colors"
              :class="deletedIds.has(detailVisit.id) ? 'bg-green-50 text-green-600 hover:bg-green-100' : 'bg-red-50 text-red-600 hover:bg-red-100'"
              @click="ovConfirmAction = deletedIds.has(detailVisit.id) ? 'restore' : 'delete'"
            >
              <RotateCcw v-if="deletedIds.has(detailVisit.id)" class="h-3.5 w-3.5" />
              <Trash2 v-else class="h-3.5 w-3.5" />
              {{ deletedIds.has(detailVisit.id) ? '恢复' : '删除' }}
            </button>
          </template>
        </div>
      </div>
    </template>
	  </Teleport>

  <CrmCustomerManagement
    drawer-only
    sub-page="crm-customer-list"
    :detail-target="customerDetailTarget"
    :create-request="customerCreateRequest"
    :external-customers="customerList"
    @customer-created="handleCustomerCreated"
  />
	</template>
