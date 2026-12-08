<script setup>
import { expandVisitParticipants, uniqueDailyCustomerVisits } from './visit-counting_web.js';
import { searchVisitCustomers, visitCustomerOwnerLabel, visitCustomerSummary } from './visit-customers.js';
import { regionOptions, matchesRegion, useRegionDirectory } from './region-directory.js';
useRegionDirectory();
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { ref, computed, nextTick, onBeforeUnmount, onMounted, reactive, watch } from 'vue';
import {
  Search, X, ChevronLeft, ChevronRight, CalendarDays, Plus, Pencil,
  Trash2, RotateCcw, Navigation, Camera, Check, Building, Users, Save, ChevronDown, FileText, LoaderCircle,
} from '@lucide/vue';
import {
  salespeople, customers, visitPurposes,
  customerContacts,
} from './mock-data_phone.js';
import CrmCustomerManagement from './CrmVisitLocalCustomerManagement_phone.vue';
import CrmVisitTable from './CrmVisitLocalVisitTable_phone.vue';
import CrmVisitDetailDrawer from './CrmVisitLocalVisitDetailDrawer_phone.vue';
import CrmWorkLogDrawer from './CrmWorkLogDrawer_web.vue';
import CrmSearchableMultiSelect from './CrmSearchableMultiSelect.vue';
import { keepKeyboardHighlightVisible, resetKeyboardMenuScroll } from './keyboard-scroll_phone.js';
import {
  loadCrmEmployeeDirectory,
  loadCustomer,
  loadCustomerContacts,
  loadVisits,
  loadVisitStats,
  loadWorkLogMonthSummary,
  saveCustomerContacts,
} from './crm-api_phone.js';
import { createDepartmentOrderMap, departmentOrderValue, sortDepartmentNamesByOrder, sortDepartmentsByOrder } from './department-order_phone.js';
import { captureDingTalkVisitPhoto, getDingTalkLocation } from './dingtalk-jsapi_phone.js';
import { LOGIN_SESSION_CHANGE_EVENT, loadLoginSession } from '@/session';
import { API_BASE_URL } from '@/config';
import { GLOBAL_FILTER_DISMISS_EVENT, markMobileBackHandled, MOBILE_BACK_REQUEST_EVENT } from '@/router-lite';
import {
  visitList,
  deletedVisitIds as deletedIds,
  setVisits,
  addVisit as handleAdd,
  updateVisit as handleUpdate,
  deleteVisit as handleDelete,
  restoreVisit as handleRestore,
} from './visit-state_phone.js';

const props = defineProps({
  subPage: String,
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

const session = ref(loadLoginSession() || {});
const customerList = ref([]);
const customerDetailTarget = ref(null);
const visitCustomerOpenFailure = ref(null);
const customerCreateRequest = ref(null);
const crmLoading = ref(false);
const crmError = ref('');
const crmEmployees = ref([]);
const crmDirectoryLoading = ref(false);
const crmDepartmentScope = ref([]);
const crmEnabledDepartmentOrder = ref([]);
const visitStatsList = ref([]);
const effectiveVisitStatsList = computed(() => uniqueDailyCustomerVisits(expandVisitParticipants(visitStatsList.value.filter(isVisibleVisitStat))));
const visitParticipantEmployees = ref([]);
const regAdditionalVisitorIds = ref([]);
const registerParticipantIds = computed({
  get: () => [...new Set([registerVisitorEmployee.value?.userId || registerVisitorEmployee.value?.id, ...regAdditionalVisitorIds.value].filter(Boolean))],
  set: values => { regAdditionalVisitorIds.value = values.filter(id => id !== (registerVisitorEmployee.value?.userId || registerVisitorEmployee.value?.id)); },
});
const registerParticipantOptions = computed(() => {
  const registrar = registerVisitorEmployee.value;
  const people = [registrar, ...visitParticipantEmployees.value].filter(Boolean);
  const seen = new Set();
  return people.filter(person => {
    const id = person.userId || person.id;
    if (!id || seen.has(id)) return false;
    seen.add(id);
    return true;
  }).map(person => ({ ...person, value: person.userId || person.id, label: person.name }));
});
const visitStatsEmployees = ref([]);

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
const loadingContactCustomerIds = ref(new Set());

async function loadCrmData() {
  crmLoading.value = true;
  crmError.value = '';
  try {
    const [visits, statsData] = await Promise.all([
      loadVisits(),
      loadVisitStats(),
    ]);
    setVisits(visits);
    visitStatsList.value = Array.isArray(statsData.items) ? [...statsData.items] : [];
    visitStatsEmployees.value = Array.isArray(statsData.visitStatsEmployees)
      ? statsData.visitStatsEmployees.map(normalizeCrmEmployee).filter(employee => employee.userId && employee.name)
      : [];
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
    pinyin: item.pinyin || '',
    pinyinInitials: item.pinyinInitials || '',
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
const enabledCrmDepartments = computed(() => normalizeCrmDepartments(props.enabledCrmDepartments));
const crmDepartmentOrderMap = computed(() => createDepartmentOrderMap(
  crmEnabledDepartmentOrder.value.length ? crmEnabledDepartmentOrder.value : enabledCrmDepartments.value,
));
const allEnabledCrmDepartmentNames = computed(() => sortDepartmentNamesByOrder(
  (crmEnabledDepartmentOrder.value.length ? crmEnabledDepartmentOrder.value : enabledCrmDepartments.value)
    .map(department => department.name)
    .filter(Boolean),
  crmDepartmentOrderMap.value,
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
    visitParticipantEmployees.value = (data.visitParticipantEmployees || data.crmTransferEmployees || data.items || []).map(normalizeCrmEmployee).filter(employee => employee.userId && employee.name);
    crmDepartmentScope.value = normalizeCrmDepartments(data.crmDepartments || []);
    if (Array.isArray(data.enabledCrmDepartments)) {
      crmEnabledDepartmentOrder.value = normalizeCrmDepartments(data.enabledCrmDepartments);
    }
  } catch (error) {
    crmError.value = error?.message || 'CRM 人员目录加载失败';
  } finally {
    crmDirectoryLoading.value = false;
  }
}

onMounted(loadCrmDirectory);

const activeSalespeople = computed(() => (crmEmployees.value.length ? crmEmployees.value : salespeople));
const crmEnabledSalespeople = computed(() => sortPeopleByDepartmentOrder(
  crmEmployees.value.length
    ? activeSalespeople.value.filter(employee => filterDepartmentsByCrmScope(employee.departments || [{ id: employee.group, name: employee.group }]).length)
    : activeSalespeople.value
));

function findEmployeeByName(name) {
  const normalizedName = String(name || '').trim();
  if (!normalizedName) return null;
  return crmEnabledSalespeople.value.find(employee => employee.name === normalizedName || employee.rawName === normalizedName) || null;
}

function findCurrentEmployee() {
  const userId = String(session.value?.userId || '').trim();
  if (!userId) return null;
  return crmEnabledSalespeople.value.find(employee => employee.userId === userId || employee.id === userId) || null;
}

function employeeDepartmentsByName(name) {
  const employee = findEmployeeByName(name);
  if (!employee) return [];
  return filterDepartmentsByCrmScope(employee.departments?.length ? employee.departments : [{ id: employee.group, name: employee.group }]);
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
const regDepartment = ref('');
const registerVisitorDepartments = computed(() => {
  const employee = registerVisitorEmployee.value;
  if (!employee) return [];
  const source = Array.isArray(employee.departments) && employee.departments.length
    ? employee.departments
    : (employee.group ? [{ id: employee.group, name: employee.group }] : []);
  const seen = new Set();
  return source
    .map(department => ({
      id: String(department.deptId ?? department.id ?? department.name ?? '').trim(),
      name: String(department.name ?? department.deptName ?? department.id ?? '').trim(),
    }))
    .filter(department => {
      if (!department.name || seen.has(department.name)) return false;
      seen.add(department.name);
      return true;
    });
});
const registerVisitorDepartment = computed(() => {
  const selected = String(regDepartment.value || '').trim();
  if (selected) return selected;
  return registerVisitorDepartments.value[0]?.name || '';
});
const registerVisitorDepartmentRecord = computed(() => (
  registerVisitorDepartments.value.find(department => department.name === registerVisitorDepartment.value) || null
));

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

async function ensureVisitContacts(editor, customerId, selectedContacts = null) {
  initContactEditor(editor, customerId, selectedContacts);
  if (!customerId || visitContactStore.value.has(customerId) || loadingContactCustomerIds.value.has(customerId)) return;
  loadingContactCustomerIds.value = new Set([...loadingContactCustomerIds.value, customerId]);
  try {
    const contacts = await loadCustomerContacts(customerId);
    writeStoredContacts(customerId, contacts);
    initContactEditor(editor, customerId, selectedContacts);
  } catch (error) {
    crmError.value = error?.message || '联系人加载失败';
  } finally {
    const nextIds = new Set(loadingContactCustomerIds.value);
    nextIds.delete(customerId);
    loadingContactCustomerIds.value = nextIds;
  }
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

async function persistEditorContacts(editor, options = {}) {
  if (!editor.customerId) return [];
  const contacts = Array.isArray(options.items) ? options.items : editorContactRows(editor);
  return saveCustomerContacts(editor.customerId, contacts, options);
}

async function saveContactEditFor(editor) {
  if (!editor.customerId || !editor.editingId) return;
  let updatedContact = null;
  const rows = editorContactRows(editor).map(ct => (
    ct.id === editor.editingId ? (updatedContact = cloneContact({ ...ct, ...editor.form, id: ct.id })) : ct
  ));
  writeStoredContacts(editor.customerId, rows);
  await persistEditorContacts(editor, { items: updatedContact ? [updatedContact] : [] });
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
  await persistEditorContacts(editor, { items: [contact] });
  editor.newContact = null;
}

async function deleteContactFor(editor, id) {
  if (!editor.customerId) return;
  writeStoredContacts(editor.customerId, editorContactRows(editor).filter(ct => ct.id !== id));
  editor.selectedIds = editor.selectedIds.filter(item => item !== id);
  await persistEditorContacts(editor, { items: [], deleteIds: [id] });
  resetContactDrafts(editor);
}

function selectedContactsForVisit(visit) {
  if (!visit) return [];
  if (Array.isArray(visit.contacts)) return visit.contacts.map(cloneContact);
  return storedContactRows(visitContactCustomerId(visit)).map(cloneContact);
}

function visitPhotos(visit) {
  if (!visit) return [];
  if (Array.isArray(visit.photos)) return visit.photos;
  if (Array.isArray(visit.images)) return visit.images;
  return [];
}

function visitPhotoLabel(visit) {
  const photo = visitPhotos(visit)[0];
  if (!photo) return '暂无凭证';
  if (typeof photo === 'string') return photo;
  return photo.fileName || photo.localPath || photo.mediaId || photo.url || photo.localId || photo.id || '已拍摄凭证';
}

function normalizePhotoUrl(value) {
  const raw = String(value || '').trim();
  if (!raw) return '';
  if (/^data:image\//i.test(raw) || /^blob:/i.test(raw)) return raw;
  if (raw.startsWith('/images/')) return new URL(raw, API_BASE_URL).toString();
  if (raw.startsWith('images/')) return new URL(`/${raw}`, API_BASE_URL).toString();
  if (/^https?:\/\//i.test(raw)) {
    try {
      const url = new URL(raw);
      if (url.pathname.startsWith('/images/')) {
        return new URL(url.pathname + url.search + url.hash, API_BASE_URL).toString();
      }
    } catch {
      return raw;
    }
    return raw;
  }
  return '';
}

function photoPreviewUrl(photo) {
  if (!photo) return '';
  if (typeof photo === 'string') return normalizePhotoUrl(photo);
  if (typeof photo !== 'object') return '';
  const candidates = [photo.url, photo.localUrl, photo.previewUrl, photo.thumbUrl, photo.downloadUrl, photo.localPath, photo.remoteUrl];
  for (const value of candidates) {
    const normalized = normalizePhotoUrl(value);
    if (normalized) return normalized;
  }
  return '';
}

function visitPhotoPreviewUrl(visit) {
  return photoPreviewUrl(visitPhotos(visit)[0]);
}

// ===== OVERVIEW =====
const now = new Date();
const ovYear = ref(now.getFullYear());
const ovMonth = ref(now.getMonth()); // 0-indexed

const weekdayLabels = ['一', '二', '三', '四', '五', '六', '日'];

const selectedPerson = ref(null);
const rankSearch = ref('');
const rankSearchFocused = ref(false);
const selectedGroups = ref([]);
const rankDeptPickerOpen = ref(false);
const rankDatePickerOpen = ref(false);
const rankDepartmentsInitialized = ref(false);
const statsEntryDefaultPending = ref(false);
const workLogDrawerRef = ref(null);
const workLogTarget = ref(null);
const workLogReturnFocus = ref(null);
const workLogMonthItems = ref([]);
const workLogMonthLoading = ref(false);
const workLogMonthError = ref('');
const workLogMonthDataKey = ref('');
let workLogMonthRequestSerial = 0;
const workLogInboxItems = ref([]);
const workLogInboxUnreadCount = ref(0);
const workLogInboxLoading = ref(false);
const workLogInboxError = ref('');
const workLogInboxDataKey = ref('');
const workLogInboxOpen = ref(false);
const workLogInboxPanelRef = ref(null);
const workLogInboxTriggerRef = ref(null);
let workLogInboxRequestSerial = 0;

const effectiveCrmPermission = computed(() => ({
  ...(session.value || {}),
  ...(props.crmPermission || {}),
}));
const canUseWorkLogs = computed(() => {
  const permissionData = effectiveCrmPermission.value;
  const permission = String(permissionData.permission || permissionData.crmPermission || '').trim();
  if (
    permissionData.attendanceOnly
    || permissionData.opportunityReadOnly
    || permissionData.solutionOnly
    || ['attendance', 'opportunity', 'solution'].includes(permission)
  ) {
    return false;
  }
  return Boolean(permissionData.canManageCrm || permission === 'admin' || permission === 'user');
});

function changeOvMonth(delta) {
  let m = ovMonth.value + delta;
  let y = ovYear.value;
  if (m < 0) { m = 11; y--; }
  if (m > 11) { m = 0; y++; }
  ovYear.value = y; ovMonth.value = m;
}

function isOverviewMonthVisit(visit) {
  if (deletedIds.has(visit.id)) return false;
  const d = new Date(String(visit.startTime || '').replace(' ', 'T'));
  return !Number.isNaN(d.getTime()) && d.getFullYear() === ovYear.value && d.getMonth() === ovMonth.value;
}

function departmentNamesForVisit(visit) {
  const visitDepartmentNames = (Array.isArray(visit?.departments) ? visit.departments : [])
    .map(department => String(department?.name || department?.deptName || department?.department || '').trim())
    .filter(Boolean);
  if (visitDepartmentNames.length) return [...new Set(visitDepartmentNames)];
  const names = employeeDepartmentsByName(visit.visitor).map(department => department.name).filter(Boolean);
  if (names.length) return [...new Set(names)];
  const fallbackDepartment = String(visit?.department || visit?.dept || '').trim();
  return fallbackDepartment ? [fallbackDepartment] : [];
}

function departmentNamesForPerson(person) {
  const directoryNames = employeeDepartmentsByName(person?.name).map(department => department.name).filter(Boolean);
  if (directoryNames.length) return [...new Set(directoryNames)];
  return directDepartmentNamesForPerson(person);
}

function directDepartmentNamesForPerson(person) {
  const ownNames = (Array.isArray(person?.departments) ? person.departments : [])
    .map(department => department?.name)
    .filter(Boolean);
  if (ownNames.length) return [...new Set(ownNames)];
  const fallback = String(person?.group || '').trim();
  return fallback ? [fallback] : [];
}

function personDepartmentOrderValue(personOrName) {
  const isName = typeof personOrName === 'string';
  const name = isName ? String(personOrName || '').trim() : String(personOrName?.name || personOrName?.rawName || '').trim();
  let departmentNames = isName
    ? employeeDepartmentsByName(name).map(department => department.name).filter(Boolean)
    : directDepartmentNamesForPerson(personOrName);
  if (isName && !departmentNames.length && name) {
    departmentNames = [...new Set([
      ...visitStatsList.value.filter(visit => String(visit.visitor || '').trim() === name).flatMap(departmentNamesForVisit),
      ...visitList.value.filter(visit => String(visit.visitor || '').trim() === name).flatMap(departmentNamesForVisit),
    ].filter(Boolean))];
  }
  const ordered = sortDepartmentNamesByOrder([...new Set(departmentNames)], crmDepartmentOrderMap.value);
  if (!ordered.length) return 10_000_000;
  return departmentOrderValue({ name: ordered[0] }, crmDepartmentOrderMap.value);
}

function sortPeopleByDepartmentOrder(people = []) {
  return [...(Array.isArray(people) ? people : [])].sort((a, b) => {
    const orderDiff = personDepartmentOrderValue(a) - personDepartmentOrderValue(b);
    if (orderDiff !== 0) return orderDiff;
    return String(a?.name || a?.rawName || '').localeCompare(String(b?.name || b?.rawName || ''), 'zh-Hans-CN');
  });
}

function sortPersonNamesByDepartmentOrder(names = []) {
  return [...new Set((Array.isArray(names) ? names : []).map(name => String(name || '').trim()).filter(Boolean))]
    .sort((a, b) => {
      const orderDiff = personDepartmentOrderValue(a) - personDepartmentOrderValue(b);
      if (orderDiff !== 0) return orderDiff;
      return a.localeCompare(b, 'zh-Hans-CN');
    });
}

const rankMonthLabel = computed(() => `${ovYear.value}.${String(ovMonth.value + 1).padStart(2, '0')}`);
const rankSearchActive = computed(() => rankSearchFocused.value || Boolean(rankSearch.value.trim()));
const rankMonthVisits = computed(() => effectiveVisitStatsList.value.filter(isOverviewMonthVisit));
const realMonthVisits = computed(() => visitList.value.filter(visit => (
  !visit?.statsOnly
  && visit?.canOpenDetail !== false
  && isOverviewMonthVisit(visit)
  && isVisibleVisitStat(visit)
)));
const statsPeople = computed(() => {
  const byName = new Map();
  visitStatsEmployees.value.forEach(employee => {
    const name = String(employee.name || employee.rawName || '').trim();
    if (!name || byName.has(name)) return;
    byName.set(name, employee);
  });
  visitStatsList.value.forEach((visit, index) => {
    const name = String(visit.visitor || '').trim();
    if (!name || byName.has(name)) return;
    const employee = findEmployeeByName(name);
    const departments = departmentNamesForVisit(visit).map((departmentName, departmentIndex) => ({
      id: String(visit.deptId || visit.departmentId || departmentName || `${index}-${departmentIndex}`),
      name: departmentName,
    })).filter(department => department.name);
    byName.set(name, {
      id: employee?.id || employee?.userId || name,
      userId: employee?.userId || String(visit.visitorUserId || ''),
      name,
      rawName: employee?.rawName || name,
      group: departments[0]?.name || visit.dept || visit.department || employee?.group || '',
      departments: employee?.departments?.length ? employee.departments : departments,
      avatarUrl: employee?.avatarUrl || '',
    });
  });
  return sortPeopleByDepartmentOrder([...byName.values()]);
});
const rankPeopleSource = computed(() => (
  statsPeople.value.length ? statsPeople.value : crmEnabledSalespeople.value
));
const rankAvailableDepartments = computed(() => allEnabledCrmDepartmentNames.value);
const rankAllDepartmentsSelected = computed(() => (
  rankAvailableDepartments.value.length > 0
  && selectedGroups.value.length === rankAvailableDepartments.value.length
  && rankAvailableDepartments.value.every(dept => selectedGroups.value.includes(dept))
));
const rankDepartmentButtonLabel = computed(() => {
  if (rankAllDepartmentsSelected.value) return '全部部门';
  if (!selectedGroups.value.length) return '未选部门';
  if (selectedGroups.value.length === 1) return selectedGroups.value[0];
  return `已选${selectedGroups.value.length}个`;
});

function toggleRankDeptPicker() {
  rankDatePickerOpen.value = false;
  rankDeptPickerOpen.value = !rankDeptPickerOpen.value;
}

function toggleRankDatePicker() {
  rankDeptPickerOpen.value = false;
  rankDatePickerOpen.value = !rankDatePickerOpen.value;
}

function selectRankYear(year) {
  ovYear.value = Number(year);
}

function selectRankMonth(monthIndex) {
  ovMonth.value = monthIndex;
}

function toggleRankAllDepartments() {
  if (rankAllDepartmentsSelected.value) {
    selectedGroups.value = [];
    return;
  }
  selectedGroups.value = [...rankAvailableDepartments.value];
}

function toggleRankDepartment(dept) {
  if (selectedGroups.value.includes(dept)) {
    selectedGroups.value = selectedGroups.value.filter(item => item !== dept);
    return;
  }
  selectedGroups.value = [...selectedGroups.value, dept];
}

const rankings = computed(() => rankPeopleSource.value.map(sp => {
  const matchedVisits = rankMonthVisits.value.filter(v => (
    v.visitor === sp.name
    && selectedGroups.value.length > 0
    && departmentNamesForVisit(v).some(dept => selectedGroups.value.includes(dept))
  ));
  const departments = matchedVisits.length
    ? sortDepartmentNamesByOrder([...new Set(matchedVisits.flatMap(departmentNamesForVisit))], crmDepartmentOrderMap.value)
    : sortDepartmentNamesByOrder(departmentNamesForPerson(sp), crmDepartmentOrderMap.value);
  return {
    ...sp,
    total: matchedVisits.length,
    rankingDepartments: departments,
  };
}).filter(sp => (
  selectedGroups.value.length > 0
  && departmentNamesForPerson(sp).some(dept => selectedGroups.value.includes(dept))
)).sort((a, b) => (
  b.total - a.total
  || sortDepartmentNamesByOrder(departmentNamesForPerson(a), crmDepartmentOrderMap.value).join('/').localeCompare(
    sortDepartmentNamesByOrder(departmentNamesForPerson(b), crmDepartmentOrderMap.value).join('/'),
    'zh-Hans-CN',
  )
  || a.name.localeCompare(b.name, 'zh-Hans-CN')
)));

const rankedPeople = computed(() => {
  let previousTotal = null;
  let previousRank = 0;
  return rankings.value.map((person, index) => {
    const rank = person.total === previousTotal ? previousRank : index + 1;
    previousTotal = person.total;
    previousRank = rank;
    return { ...person, rank };
  });
});

const filteredRankings = computed(() => {
  return rankedPeople.value.filter(sp => {
    const matchName = !rankSearch.value.trim() || sp.name.includes(rankSearch.value.trim());
    return matchName;
  });
});

const personMonthStatVisits = computed(() =>
  rankMonthVisits.value.filter(v => v.visitor === selectedPerson.value?.name)
);

const personMonthDetailVisits = computed(() =>
  expandVisitParticipants(realMonthVisits.value).filter(v => v.visitor === selectedPerson.value?.name)
);

const visitsByDay = computed(() => {
  const map = new Map();
  personMonthStatVisits.value.forEach(v => {
    const day = parseInt(v.startTime.slice(8, 10));
    if (!map.has(day)) map.set(day, []);
    map.get(day).push(v);
  });
  return map;
});

const detailVisitsByDay = computed(() => {
  const map = new Map();
  personMonthDetailVisits.value.forEach(v => {
    const day = parseInt(v.startTime.slice(8, 10));
    if (!map.has(day)) map.set(day, []);
    map.get(day).push(v);
  });
  return map;
});

function isVisibleVisitStat(visit) {
  return !visit?.deleted && !visit?.deletedAt && !deletedIds.has(visit?.id);
}

function visitIdentityKey(visit) {
  return String(visit?.visitId || visit?.id || '').replace(/^stat-/, '');
}

function canShowVisitDetail(visit) {
  return !visit?.statsOnly && visit?.canOpenDetail !== false;
}

function dayVisitCount(day) {
  return (visitsByDay.value.get(day) || []).filter(isVisibleVisitStat).length;
}

function dayDrawerItems(day) {
  const stats = [...(visitsByDay.value.get(day) || [])].filter(isVisibleVisitStat);
  const details = [...(detailVisitsByDay.value.get(day) || [])].filter(canShowVisitDetail);
  const detailById = new Map(details.map(item => [visitIdentityKey(item), item]));
  const usedDetailIds = new Set();
  const merged = stats.map(stat => {
    const detail = detailById.get(visitIdentityKey(stat));
    if (detail) {
      usedDetailIds.add(visitIdentityKey(detail));
      return detail;
    }
    return stat;
  });
  details.forEach(detail => {
    const key = visitIdentityKey(detail);
    if (!usedDetailIds.has(key)) merged.push(detail);
  });
  return merged.sort((a, b) => String(a.startTime || '').localeCompare(String(b.startTime || '')));
}

function workLogEmployeeUserId(person) {
  const directUserId = String(person?.userId || '').trim();
  if (directUserId) return directUserId;
  const personId = String(person?.id || '').trim();
  const personName = String(person?.name || person?.rawName || '').trim();
  const candidates = [
    ...crmEmployees.value,
    ...visitStatsEmployees.value,
    ...crmEnabledSalespeople.value,
  ];
  const matched = candidates.find(item => {
    const candidateUserId = String(item?.userId || '').trim();
    if (!candidateUserId) return false;
    const candidateId = String(item?.id || '').trim();
    const candidateName = String(item?.name || item?.rawName || '').trim();
    return (personId && (candidateId === personId || candidateUserId === personId))
      || (personName && candidateName === personName);
  });
  return String(matched?.userId || '').trim();
}

const selectedWorkLogEmployeeUserId = computed(() => workLogEmployeeUserId(selectedPerson.value));
const currentWorkLogUserId = computed(() => String(session.value?.userId || '').trim());
const workLogEmployeeOptions = computed(() => {
  const byId = new Map();
  const currentEmployee = findCurrentEmployee() || currentSessionEmployeeFallback();
  [
    ...crmEmployees.value,
    ...visitStatsEmployees.value,
    ...crmEnabledSalespeople.value,
    ...(currentEmployee ? [currentEmployee] : []),
  ].forEach(person => {
    const userId = workLogEmployeeUserId(person);
    if (!userId || byId.has(userId)) return;
    byId.set(userId, {
      ...person,
      id: userId,
      userId,
      name: String(person?.name || person?.rawName || userId).trim(),
    });
  });
  return [...byId.values()];
});

function workLogDateForDay(day) {
  if (!day) return '';
  return `${ovYear.value}-${String(ovMonth.value + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
}

function beijingDateText(date = new Date()) {
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: 'Asia/Shanghai',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).formatToParts(date);
    const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
    return `${values.year}-${values.month}-${values.day}`;
  } catch {
    const beijingDate = new Date(date.getTime() + (8 * 60 * 60 * 1000));
    return [
      beijingDate.getUTCFullYear(),
      String(beijingDate.getUTCMonth() + 1).padStart(2, '0'),
      String(beijingDate.getUTCDate()).padStart(2, '0'),
    ].join('-');
  }
}

const workLogMonthRequestKey = computed(() => {
  if (!canUseWorkLogs.value || props.subPage !== 'crm-visit-stats') return '';
  const employeeUserId = selectedWorkLogEmployeeUserId.value;
  if (!employeeUserId) return '';
  return `${employeeUserId}:${ovYear.value}-${String(ovMonth.value + 1).padStart(2, '0')}`;
});

const workLogInboxRequestKey = computed(() => {
  if (!canUseWorkLogs.value || props.subPage !== 'crm-visit-stats' || !currentWorkLogUserId.value) return '';
  return `${currentWorkLogUserId.value}:${ovYear.value}-${String(ovMonth.value + 1).padStart(2, '0')}`;
});

const workLogInboxSortedItems = computed(() => {
  if (!workLogInboxDataKey.value || workLogInboxDataKey.value !== workLogInboxRequestKey.value) return [];
  return [...workLogInboxItems.value].sort((left, right) => {
    const unreadDifference = Number(Boolean(right?.currentViewerUnread || right?.unread))
      - Number(Boolean(left?.currentViewerUnread || left?.unread));
    if (unreadDifference) return unreadDifference;
    const dateDifference = String(right?.workDate || right?.date || '')
      .localeCompare(String(left?.workDate || left?.date || ''));
    if (dateDifference) return dateDifference;
    return String(right?.updatedAt || '').localeCompare(String(left?.updatedAt || ''));
  });
});
const workLogInboxLabel = computed(() => (
  workLogInboxUnreadCount.value > 0
    ? `待我查看 ${workLogInboxUnreadCount.value}`
    : `上报给我 ${workLogInboxSortedItems.value.length}`
));

function workLogInboxIsUnread(item) {
  return Boolean(item?.currentViewerUnread || item?.unread);
}

function workLogInboxHasUnreadReply(item) {
  return Boolean(item?.currentOwnerReplyUnread || item?.ownerReplyUnread);
}

function workLogInboxItemDate(item) {
  return String(item?.workDate || item?.date || '').slice(0, 10);
}

function workLogInboxItemKey(item, index) {
  return String(item?.logId || `${item?.employeeUserId || 'employee'}:${workLogInboxItemDate(item)}:${index}`);
}

function focusableElements(container) {
  const selector = [
    'button:not([disabled])',
    'input:not([disabled])',
    'select:not([disabled])',
    'textarea:not([disabled])',
    '[href]',
    '[tabindex]:not([tabindex="-1"])',
  ].join(', ');
  return [...(container?.querySelectorAll(selector) || [])]
    .filter(element => !element.closest('[inert]') && element.getClientRects().length);
}

function constrainWorkLogInboxFocus(event) {
  if (event.key !== 'Tab') return;
  const container = workLogInboxPanelRef.value;
  const focusable = focusableElements(container);
  if (!focusable.length) {
    event.preventDefault();
    container?.focus?.({ preventScroll: true });
    return;
  }
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  const focusInside = container?.contains(document.activeElement);
  if (event.shiftKey && (document.activeElement === first || !focusInside)) {
    event.preventDefault();
    last.focus({ preventScroll: true });
  } else if (!event.shiftKey && (document.activeElement === last || !focusInside)) {
    event.preventDefault();
    first.focus({ preventScroll: true });
  }
}

const workLogSummaryByDate = computed(() => {
  if (!workLogMonthDataKey.value || workLogMonthDataKey.value !== workLogMonthRequestKey.value) return new Map();
  return new Map(workLogMonthItems.value.map(item => [String(item?.workDate || item?.date || '').slice(0, 10), item]));
});

function workLogDayKind(day) {
  const item = workLogSummaryByDate.value.get(workLogDateForDay(day));
  if (item?.submitted && (item.currentViewerUnread || item.currentOwnerReplyUnread || item.unread)) return 'unread';
  if (item?.submitted) return 'saved';
  if (item?.logId || item?.id) return 'draft';
  return 'empty';
}

function workLogDayLabel(day) {
  const kind = workLogDayKind(day);
  if (kind === 'unread') return '未读';
  if (kind === 'saved') return '已记';
  if (kind === 'draft') return '草稿';
  return '日志';
}

async function refreshWorkLogMonthSummary() {
  const requestKey = workLogMonthRequestKey.value;
  const requestSerial = ++workLogMonthRequestSerial;
  if (!requestKey) {
    workLogMonthItems.value = [];
    workLogMonthDataKey.value = '';
    workLogMonthError.value = '';
    workLogMonthLoading.value = false;
    return;
  }
  const employeeUserId = selectedWorkLogEmployeeUserId.value;
  const year = ovYear.value;
  const month = ovMonth.value + 1;
  if (workLogMonthDataKey.value !== requestKey) {
    workLogMonthItems.value = [];
    workLogMonthDataKey.value = '';
  }
  workLogMonthLoading.value = true;
  workLogMonthError.value = '';
  try {
    const data = await loadWorkLogMonthSummary({ employeeUserId, year, month });
    if (requestSerial !== workLogMonthRequestSerial || requestKey !== workLogMonthRequestKey.value) return;
    workLogMonthItems.value = Array.isArray(data.items) ? data.items : [];
    workLogMonthDataKey.value = requestKey;
  } catch (error) {
    if (requestSerial !== workLogMonthRequestSerial || requestKey !== workLogMonthRequestKey.value) return;
    workLogMonthError.value = error?.message || '工作日志状态加载失败';
  } finally {
    if (requestSerial === workLogMonthRequestSerial && requestKey === workLogMonthRequestKey.value) {
      workLogMonthLoading.value = false;
    }
  }
}

async function refreshWorkLogInbox() {
  const requestKey = workLogInboxRequestKey.value;
  const requestSerial = ++workLogInboxRequestSerial;
  if (!requestKey) {
    workLogInboxItems.value = [];
    workLogInboxUnreadCount.value = 0;
    workLogInboxLoading.value = false;
    workLogInboxError.value = '';
    workLogInboxDataKey.value = '';
    closeWorkLogInbox({ restoreFocus: false });
    return;
  }
  if (workLogInboxDataKey.value !== requestKey) workLogInboxUnreadCount.value = 0;
  workLogInboxLoading.value = true;
  workLogInboxError.value = '';
  try {
    const data = await loadWorkLogMonthSummary({
      year: ovYear.value,
      month: ovMonth.value + 1,
      reportedToMe: true,
    });
    if (requestSerial !== workLogInboxRequestSerial || requestKey !== workLogInboxRequestKey.value) return;
    workLogInboxItems.value = Array.isArray(data.items) ? data.items : [];
    workLogInboxUnreadCount.value = Math.max(0, Number(data.reportedToMeCount || 0));
    workLogInboxDataKey.value = requestKey;
  } catch (error) {
    if (requestSerial !== workLogInboxRequestSerial || requestKey !== workLogInboxRequestKey.value) return;
    workLogInboxError.value = error?.message || '上报日志加载失败';
  } finally {
    if (requestSerial === workLogInboxRequestSerial && requestKey === workLogInboxRequestKey.value) {
      workLogInboxLoading.value = false;
    }
  }
}

function rememberWorkLogTrigger(event, fallbackTrigger = null) {
  const target = event?.currentTarget;
  workLogReturnFocus.value = target instanceof HTMLElement
    ? target
    : fallbackTrigger instanceof HTMLElement
      ? fallbackTrigger
      : null;
}

function closeWorkLogInbox({ restoreFocus = true } = {}) {
  if (!workLogInboxOpen.value) return;
  workLogInboxOpen.value = false;
  if (restoreFocus) {
    nextTick(() => workLogInboxTriggerRef.value?.focus?.({ preventScroll: true }));
  }
}

function toggleWorkLogInbox() {
  if (workLogInboxOpen.value) {
    closeWorkLogInbox();
    return;
  }
  if (workLogInboxError.value && !workLogInboxSortedItems.value.length) void refreshWorkLogInbox();
  workLogInboxOpen.value = true;
  nextTick(() => {
    const firstItem = workLogInboxPanelRef.value?.querySelector?.('[data-work-log-inbox-item]');
    (firstItem || workLogInboxPanelRef.value)?.focus?.({ preventScroll: true });
  });
}

function handleWorkLogInboxKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    closeWorkLogInbox();
    return;
  }
  constrainWorkLogInboxFocus(event);
}

function handleWorkLogInboxFocusIn(event) {
  const panel = workLogInboxPanelRef.value;
  if (!workLogInboxOpen.value || !panel || panel.contains(event.target)) return;
  nextTick(() => {
    if (!workLogInboxOpen.value || workLogInboxPanelRef.value?.contains(document.activeElement)) return;
    const firstItem = workLogInboxPanelRef.value?.querySelector?.('[data-work-log-inbox-item]');
    (firstItem || workLogInboxPanelRef.value)?.focus?.({ preventScroll: true });
  });
}

function openWorkLog(person, workDate, event = null, fallbackTrigger = null) {
  if (!canUseWorkLogs.value) return;
  const employeeUserId = workLogEmployeeUserId(person);
  if (!employeeUserId || !workDate) return;
  rememberWorkLogTrigger(event, fallbackTrigger);
  closeWorkLogInbox({ restoreFocus: false });
  workLogTarget.value = {
    employeeUserId,
    employeeName: String(person?.name || person?.rawName || employeeUserId).trim(),
    workDate,
  };
}

function openSelectedPersonWorkLog(day, event = null) {
  openWorkLog(selectedPerson.value, workLogDateForDay(day), event);
}

function openCurrentUserWorkLog(event = null) {
  openWorkLog(findCurrentEmployee() || currentSessionEmployeeFallback(), beijingDateText(), event);
}

function openReportedWorkLog(target) {
  if (!target) {
    if (workLogInboxError.value) void refreshWorkLogInbox();
    return;
  }
  openWorkLog({
    userId: target.employeeUserId,
    name: target.employeeName || target.employeeUserId,
  }, workLogInboxItemDate(target), null, workLogInboxTriggerRef.value);
}

function closeWorkLog() {
  const returnFocus = workLogReturnFocus.value;
  workLogTarget.value = null;
  workLogReturnFocus.value = null;
  nextTick(() => {
    if (returnFocus?.isConnected) returnFocus.focus({ preventScroll: true });
  });
}

const workLogTargetVisits = computed(() => {
  const target = workLogTarget.value;
  if (!target) return [];
  return visitList.value.filter(visit => {
    if (!isVisibleVisitStat(visit) || !canShowVisitDetail(visit)) return false;
    if (String(visit?.startTime || '').slice(0, 10) !== target.workDate) return false;
    const visitUserId = String(visit?.visitorUserId || '').trim();
    return visitUserId
      ? visitUserId === target.employeeUserId
      : String(visit?.visitor || '').trim() === target.employeeName;
  }).sort((left, right) => String(left?.startTime || '').localeCompare(String(right?.startTime || '')));
});

function handleWorkLogStatusChange(payload = {}) {
  const employeeUserId = String(payload?.employeeUserId || '').trim();
  const workDate = String(payload?.workDate || '').slice(0, 10);
  const visibleMonth = `${ovYear.value}-${String(ovMonth.value + 1).padStart(2, '0')}`;
  if (
    (!employeeUserId || employeeUserId === selectedWorkLogEmployeeUserId.value)
    && (!workDate || workDate.startsWith(visibleMonth))
  ) {
    void refreshWorkLogMonthSummary();
  }
  if (!workDate || workDate.startsWith(visibleMonth)) void refreshWorkLogInbox();
}

const totalVisitsInMonth = computed(() => personMonthStatVisits.value.length);
const visitDays = computed(() => new Set(personMonthStatVisits.value.map(v => parseInt(v.startTime.slice(8, 10)))).size);
const selectedPersonDepartmentLabel = computed(() => {
  const departmentsForPerson = employeeDepartmentsByName(selectedPerson.value?.name);
  return departmentsForPerson.map(department => department.name).filter(Boolean).join(' / ') || selectedPerson.value?.group || '-';
});
const selectedPersonRank = computed(() => {
  if (!selectedPerson.value) return 0;
  return rankedPeople.value.find(person => person.name === selectedPerson.value.name)?.rank || 0;
});
const selectedPersonYearVisits = computed(() => (
  effectiveVisitStatsList.value.filter(v => v.visitor === selectedPerson.value?.name && v.startTime.startsWith(String(ovYear.value))).length
));
const selectedPersonMonthCustomers = computed(() => (
  new Set(personMonthDetailVisits.value.map(v => v.customerId || v.customerName).filter(Boolean)).size
));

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
const statsDetailDrawerRef = ref(null);
const ovEditing = ref(false);
const ovEditPurpose = ref('');
const ovEditSummary = ref('');
const ovEditResult = ref('');
const ovConfirmAction = ref(null);

function openDayDrawer(day) {
  const items = dayDrawerItems(day);
  const detailItems = items.filter(canShowVisitDetail);
  drawerDay.value = {
    day,
    items,
    detailItems,
    total: dayVisitCount(day),
    hiddenCount: Math.max(0, dayVisitCount(day) - detailItems.length),
  };
}

const drawerDayActiveItems = computed(() => drawerDay.value?.items?.filter(isVisibleVisitStat) || []);
const drawerDayDeletedItems = computed(() => drawerDay.value?.items?.filter(v => v?.deleted || v?.deletedAt || deletedIds.has(v.id)) || []);
const drawerDayDateLabel = computed(() => {
  if (!drawerDay.value) return '';
  return `${ovYear.value}.${String(ovMonth.value + 1).padStart(2, '0')}.${String(drawerDay.value.day).padStart(2, '0')}`;
});
const drawerDayPurposeSummary = computed(() => {
  const map = new Map();
  drawerDayActiveItems.value.forEach(visit => {
    const purpose = visit.purpose || '未填写';
    map.set(purpose, (map.get(purpose) || 0) + 1);
  });
  return Array.from(map.entries()).map(([purpose, count]) => ({ purpose, count }));
});

function openVisitDetail(v) {
  if (!canShowVisitDetail(v)) return;
  detailVisit.value = v;
  ovEditing.value = false;
  ovConfirmAction.value = null;
  ensureVisitContacts(ovContactEditor, visitContactCustomerId(v), Array.isArray(v.contacts) ? v.contacts : null);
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
  ensureVisitContacts(ovContactEditor, visitContactCustomerId(detailVisit.value), Array.isArray(detailVisit.value.contacts) ? detailVisit.value.contacts : null);
  ovEditing.value = true;
}

function saveOvEdit() {
  const updates = {
    result: ovEditResult.value,
  };
  handleUpdate(detailVisit.value.id, updates);
  detailVisit.value = { ...detailVisit.value, ...updates };
  ovEditing.value = false;
}

function cancelOvEdit() {
  ovEditing.value = false;
  ensureVisitContacts(ovContactEditor, visitContactCustomerId(detailVisit.value), Array.isArray(detailVisit.value.contacts) ? detailVisit.value.contacts : null);
}

// Tooltip state
const tooltip = ref({ visible: false, x: 0, y: 0, day: 0, items: [], total: 0, hiddenCount: 0 });
function showTooltip(e, day) {
  const total = dayVisitCount(day);
  if (!total) return;
  const detailItems = dayDrawerItems(day).filter(canShowVisitDetail);
  tooltip.value = {
    visible: true,
    x: e.clientX,
    y: e.clientY - 8,
    day,
    items: detailItems,
    total,
    hiddenCount: Math.max(0, total - detailItems.length),
  };
}
function hideTooltip() { tooltip.value = { ...tooltip.value, visible: false }; }

function selectRankPerson(sp) {
  const previousRequestKey = workLogMonthRequestKey.value;
  selectedPerson.value = resolveRankPerson(sp);
  if (rankSearch.value.trim()) {
    rankSearch.value = '';
  }
  if (previousRequestKey && previousRequestKey === workLogMonthRequestKey.value) {
    void refreshWorkLogMonthSummary();
  }
}

function normalizePersonKey(person) {
  return String(person?.userId || person?.id || person?.name || '').trim();
}

function resolveRankPerson(person) {
  const key = normalizePersonKey(person);
  if (!key) return person || null;
  const name = String(person?.name || '').trim();
  return rankPeopleSource.value.find(item => (
    normalizePersonKey(item) === key
    || (name && item.name === name)
  )) || person;
}

function selectStatsEntryDefaultPerson(people) {
  const ranked = Array.isArray(people) ? people : [];
  if (!ranked.length) {
    selectedPerson.value = null;
    return false;
  }
  const currentEmployee = findCurrentEmployee();
  const currentEmployeeKey = normalizePersonKey(currentEmployee);
  const currentName = String(currentEmployee?.name || session.value?.name || session.value?.nick || '').trim();
  const currentRankedPerson = ranked.find(person => (
    (currentEmployeeKey && normalizePersonKey(person) === currentEmployeeKey)
    || (currentName && person.name === currentName)
  )) || null;
  selectedPerson.value = resolveRankPerson(currentRankedPerson || ranked[0]);
  return true;
}

function syncSelectedPersonWithRankings(people) {
  const ranked = Array.isArray(people) ? people : [];
  if (!ranked.length) {
    selectedPerson.value = null;
    return;
  }
  const currentKey = normalizePersonKey(selectedPerson.value);
  const currentStillVisible = currentKey && ranked.some(person => normalizePersonKey(person) === currentKey);
  if (currentStillVisible) return;
  const currentEmployee = findCurrentEmployee();
  const currentEmployeeKey = normalizePersonKey(currentEmployee);
  const currentName = String(currentEmployee?.name || session.value?.name || session.value?.nick || '').trim();
  const currentEmployeeRanked = ranked.find(person => (
    (currentEmployeeKey && normalizePersonKey(person) === currentEmployeeKey)
    || (currentName && person.name === currentName)
  )) || null;
  selectedPerson.value = resolveRankPerson(currentEmployeeRanked || ranked[0]);
}

function activeVisitIndex(items, index) {
  return items.slice(0, index + 1).filter(isVisibleVisitStat).length;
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
const listDetailDrawerRef = ref(null);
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
const regSelectedCustomer = ref(null);
const regCustomerItems = ref([]);
const regCustomerError = ref('');
const regCustomerHasMore = ref(false);
let regCustomerSearchSerial = 0;
const regCustomerSearch = ref('');
const regCustomerFocused = ref(false);
const regCustomerSearchInput = ref(null);
const regCustomerLoading = ref(false);
let regCustomerSearchTimer = null;
const regDepartmentOpen = ref(false);
const regLocation = ref({ address: '', location: null, capturedAt: '' });
const regLocationLoading = ref(false);
const regLocationError = ref('');
const regPhotos = ref([]);
const regPhotoLoading = ref(false);
const regPhotoError = ref('');
const photoPreview = ref('');
const regSubmitting = ref(false);
const regSubmissionKey = ref('');
const regSuccess = ref(false);
const regSubmitError = ref('');
const regMissingFields = ref(new Set());
const regRequiredToastOpen = ref(false);
const regCloseConfirmOpen = ref(false);
const regInitialDepartment = ref('');
let regRequiredToastTimer = null;

function buildLocationDisplayAddress(locationValue) {
  const location = locationValue && typeof locationValue === 'object' ? locationValue : {};
  const raw = location.raw && typeof location.raw === 'object' ? location.raw : {};
  const explicitAddress = String(
    location.address
    || raw.address
    || raw.formattedAddress
    || raw.snippet
    || raw.name
    || ''
  ).trim();
  if (explicitAddress && explicitAddress !== '已获取当前位置') {
    return explicitAddress;
  }
  const pieces = [
    location.province,
    location.city,
    location.district,
    location.road,
    raw.province,
    raw.city,
    raw.district,
    raw.road,
  ].map(value => String(value || '').trim()).filter(Boolean);
  if (pieces.length) {
    return Array.from(new Set(pieces)).join('');
  }
  const latitude = Number(location.latitude ?? location.lat);
  const longitude = Number(location.longitude ?? location.lng);
  if (Number.isFinite(latitude) && Number.isFinite(longitude)) {
    return `经纬度 ${latitude.toFixed(6)}, ${longitude.toFixed(6)}`;
  }
  return '';
}

function ensureRegisterDepartment() {
  const departments = registerVisitorDepartments.value;
  if (!departments.length) {
    regDepartment.value = '';
    return;
  }
  if (!departments.some(department => department.name === regDepartment.value)) {
    regDepartment.value = departments[0].name;
  }
}

function registerRequiredFieldKeys() {
  return ['visitor', 'customer', 'location', 'photo'];
}

function registerFieldFilled(key) {
  if (key === 'visitor') return Boolean(registerVisitorName.value);
  if (key === 'customer') return Boolean(regSelectedCustomer.value?.id && regCustomer.value.trim());
  if (key === 'location') {
    const location = regLocation.value.location || {};
    const latitude = Number(location.latitude ?? location.lat);
    const longitude = Number(location.longitude ?? location.lng);
    return Boolean(regLocation.value.address) && Number.isFinite(latitude) && Number.isFinite(longitude);
  }
  if (key === 'photo') return Boolean(photoPreviewUrl(regPhotos.value[0]) || regPhotos.value[0]?.mediaId || regPhotos.value[0]?.localId);
  return true;
}

function missingRegisterFieldKeys() {
  return registerRequiredFieldKeys().filter(key => !registerFieldFilled(key));
}

function isRegisterRequiredMissing(key) {
  return regMissingFields.value.has(key) && !registerFieldFilled(key);
}

function refreshMissingRegisterFields() {
  if (!regMissingFields.value.size) return;
  regMissingFields.value = new Set([...regMissingFields.value].filter(key => !registerFieldFilled(key)));
}

function showRegisterRequiredToast() {
  regRequiredToastOpen.value = true;
  if (regRequiredToastTimer) window.clearTimeout(regRequiredToastTimer);
  regRequiredToastTimer = window.setTimeout(() => {
    regRequiredToastOpen.value = false;
    regRequiredToastTimer = null;
  }, 1000);
}

async function scrollToFirstMissingRegisterField(keys) {
  await nextTick();
  const first = keys.find(key => regMissingFields.value.has(key));
  if (!first) return;
  const target = document.querySelector(`[data-register-required="${first}"]`);
  target?.scrollIntoView?.({ behavior: 'smooth', block: 'center', inline: 'nearest' });
  const focusable = target?.querySelector?.('button, input, textarea');
  window.setTimeout(() => focusable?.focus?.(), 260);
}

const availableYears = computed(() => [...new Set(visitList.value.map(v => v.startTime.slice(0, 4)))].sort());
const listDaysInMonth = computed(() => listFilterYear.value && listFilterMonth.value ? new Date(Number(listFilterYear.value), Number(listFilterMonth.value), 0).getDate() : 31);
const allDepts = computed(() => sortDepartmentNamesByOrder([...new Set(crmEnabledSalespeople.value.flatMap(employee => (
  employee.departments?.length ? employee.departments.map(department => department.name) : [employee.group]
)).filter(Boolean))], crmDepartmentOrderMap.value));
const allCustomerNames = computed(() => [...new Set(visitList.value.map(v => v.customerName))]);
const allVisitorNames = computed(() => sortPersonNamesByDepartmentOrder(crmEnabledSalespeople.value.map(s => s.name)));
function getVisitCustomer(visit) {
  return customerList.value.find(c => c.id === visit.customerId || c.name === visit.customerName);
}

function getVisitDept(visit) {
  const savedDepartment = String(visit?.dept || visit?.department || '').trim();
  if (savedDepartment) return savedDepartment;
  return primaryDepartmentNameForVisitor(visit?.visitor) || '-';
}

function visitCustomerArea(visit) {
  const customer = getVisitCustomer(visit);
  return [customer?.province, customer?.city].filter(Boolean).join(' ') || '-';
}

async function openCustomerDetailFromVisit(visit) {
  if (visit?.canViewCustomer !== true || !visit.customerId) return;
  visitCustomerOpenFailure.value = null;
  try {
    const customer = await loadCustomer(visit.customerId);
    if (!customer?.id) throw new Error('客户不存在或无权查看');
    if (listDetail.value?.id !== visit.id && detailVisit.value?.id !== visit.id) return;
    customerList.value = [customer, ...customerList.value.filter(item => item.id !== customer.id)];
    // Let the embedded customer drawer receive the authorized row first.
    await nextTick();
    if (listDetail.value?.id !== visit.id && detailVisit.value?.id !== visit.id) return;
    customerDetailTarget.value = { ...customer, at: Date.now() };
  } catch (error) {
    visitCustomerOpenFailure.value = { visitId: visit.id, message: error?.message || '客户详情加载失败，请重试' };
  }
}

const allVisitProvinces = computed(() => regionOptions().map(row => row.value));
const allVisitCities = computed(() => listFilterProvince.value ? regionOptions('city', listFilterProvince.value).map(row => row.value) : []);

const yearFilterOptions = computed(() => availableYears.value.map(y => ({ value: y, label: y })));
const monthFilterOptions = computed(() => Array.from({ length: 12 }, (_, i) => ({ value: String(i + 1), label: String(i + 1) })));
const dayFilterOptions = computed(() => Array.from({ length: listDaysInMonth.value }, (_, i) => ({ value: String(i + 1), label: String(i + 1) })));
const customerFilterOptions = computed(() => allCustomerNames.value.map(name => ({ value: name, label: name })));
const visitorFilterOptions = computed(() => crmEnabledSalespeople.value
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
  if (!event.target?.closest?.('[data-stats-date-picker]')) {
    rankDatePickerOpen.value = false;
  }
  if (!event.target?.closest?.('[data-stats-dept-picker]')) {
    rankDeptPickerOpen.value = false;
  }
  if (!event.target?.closest?.('[data-reg-customer-picker]')) {
    closeRegisterCustomerPicker();
  }
  if (!event.target?.closest?.('[data-reg-department-picker]')) {
    regDepartmentOpen.value = false;
  }
}

function handleGlobalFilterDismiss() {
  closeWorkLogInbox({ restoreFocus: false });
  openHeaderFilter.value = '';
  rankDatePickerOpen.value = false;
  rankDeptPickerOpen.value = false;
  closeRegisterCustomerPicker();
  regDepartmentOpen.value = false;
}

function syncRegisterVisitorFromSession() {
  return registerVisitorName.value;
}

function handleLoginSessionChange(event) {
  session.value = event?.detail?.session || loadLoginSession() || {};
  syncRegisterVisitorFromSession();
}

function handleMobileBackRequest(event) {
  if (workLogTarget.value) {
    workLogDrawerRef.value?.requestClose?.();
    markMobileBackHandled(event);
    return;
  }
  if (workLogInboxOpen.value) {
    closeWorkLogInbox();
    markMobileBackHandled(event);
    return;
  }
  if (customerDetailTarget.value || customerCreateRequest.value) {
    customerDetailTarget.value = null;
    customerCreateRequest.value = null;
    markMobileBackHandled(event);
    return;
  }
  if (detailVisit.value) {
    closeVisitDetail();
    markMobileBackHandled(event);
    return;
  }
  if (drawerDay.value) {
    drawerDay.value = null;
    markMobileBackHandled(event);
    return;
  }
  if (listDetail.value) {
    closeListDetail();
    markMobileBackHandled(event);
    return;
  }
  if (regCloseConfirmOpen.value) {
    cancelCloseRegisterDrawer();
    markMobileBackHandled(event);
    return;
  }
  if (regDepartmentOpen.value) {
    regDepartmentOpen.value = false;
    markMobileBackHandled(event);
    return;
  }
  if (regCustomerFocused.value) {
    closeRegisterCustomerPicker();
    markMobileBackHandled(event);
    return;
  }
  if (showRegister.value) {
    closeRegisterDrawer();
    markMobileBackHandled(event);
  }
}

onMounted(() => {
  document.addEventListener('mousedown', closeHeaderFilterOnOutside);
  document.addEventListener('focusin', handleWorkLogInboxFocusIn, true);
  window.addEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleLoginSessionChange);
  window.addEventListener(MOBILE_BACK_REQUEST_EVENT, handleMobileBackRequest);
});

onBeforeUnmount(() => {
  regCustomerSearchSerial += 1;
  workLogMonthRequestSerial += 1;
  window.clearTimeout(regCustomerSearchTimer);
  document.removeEventListener('mousedown', closeHeaderFilterOnOutside);
  document.removeEventListener('focusin', handleWorkLogInboxFocusIn, true);
  window.removeEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleLoginSessionChange);
  window.removeEventListener(MOBILE_BACK_REQUEST_EVENT, handleMobileBackRequest);
  if (regRequiredToastTimer) window.clearTimeout(regRequiredToastTimer);
});

watch(customerOptionSearch, () => resetHeaderActiveIndex('customer'));
watch(visitorOptionSearch, () => resetHeaderActiveIndex('visitor'));
watch(provinceOptionSearch, () => resetHeaderActiveIndex('province'));
watch(cityOptionSearch, () => resetHeaderActiveIndex('city'));
watch(filteredCustomerFilterOptions, () => clampHeaderActiveIndex('customer'));
watch(filteredVisitorFilterOptions, () => clampHeaderActiveIndex('visitor'));
watch(filteredProvinceFilterOptions, () => clampHeaderActiveIndex('province'));
watch(filteredCityFilterOptions, () => clampHeaderActiveIndex('city'));
watch([registerVisitorDepartments, registerVisitorName], () => {
  if (showRegister.value) ensureRegisterDepartment();
});

const filteredVisitList = computed(() => {
  return visitList.value.filter(v => {
    const matchCustomer = !listSearchCustomer.value.trim() || v.customerName.includes(listSearchCustomer.value.trim());
    const matchVisitor = !listSearchVisitor.value.trim() || v.visitor.includes(listSearchVisitor.value.trim());
    const matchYear = !listFilterYear.value || v.startTime.startsWith(listFilterYear.value);
    const matchMonth = !listFilterMonth.value || v.startTime.slice(5, 7) === listFilterMonth.value.padStart(2, '0');
    const matchDay = !listFilterDay.value || v.startTime.slice(8, 10) === listFilterDay.value.padStart(2, '0');
    const matchDept = !listFilterDept.value || employeeDepartmentsByName(v.visitor).some(department => department.name === listFilterDept.value);
    const matchProvince = !listFilterProvince.value || (v.province || getVisitCustomer(v)?.province) === listFilterProvince.value;
    const matchCity = !listFilterCity.value || (v.city || getVisitCustomer(v)?.city) === listFilterCity.value;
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

watch(rankAvailableDepartments, (depts, oldDepts = []) => {
  const wasAllSelected = oldDepts.length > 0
    && selectedGroups.value.length === oldDepts.length
    && oldDepts.every(dept => selectedGroups.value.includes(dept));
  const next = selectedGroups.value.filter(dept => depts.includes(dept));
  if (next.length !== selectedGroups.value.length) {
    selectedGroups.value = next;
  }
  if ((!rankDepartmentsInitialized.value || wasAllSelected) && depts.length) {
    selectedGroups.value = [...depts];
    rankDepartmentsInitialized.value = true;
  }
  if (!depts.length) {
    selectedGroups.value = [];
    rankDeptPickerOpen.value = false;
    rankDepartmentsInitialized.value = false;
  }
}, { immediate: true });

watch(activeSalespeople, people => {
  if (!listFilterDept.value || !allDepts.value.includes(listFilterDept.value)) {
    listFilterDept.value = '';
  }
}, { immediate: true });

watch(filteredRankings, people => {
  if (statsEntryDefaultPending.value) {
    statsEntryDefaultPending.value = !selectStatsEntryDefaultPerson(people);
    return;
  }
  syncSelectedPersonWithRankings(people);
}, { immediate: true });

watch(() => props.subPage, subPage => {
  if (subPage === 'crm-visit-stats') {
    statsEntryDefaultPending.value = true;
    statsEntryDefaultPending.value = !selectStatsEntryDefaultPerson(filteredRankings.value);
  }
}, { immediate: true });

watch(workLogMonthRequestKey, () => {
  void refreshWorkLogMonthSummary();
}, { immediate: true });

watch(workLogInboxRequestKey, () => {
  void refreshWorkLogInbox();
}, { immediate: true });

watch(canUseWorkLogs, allowed => {
  if (!allowed) {
    workLogTarget.value = null;
    workLogReturnFocus.value = null;
    closeWorkLogInbox({ restoreFocus: false });
  }
});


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
  ensureVisitContacts(listContactEditor, visitContactCustomerId(v), Array.isArray(v.contacts) ? v.contacts : null);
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
  ensureVisitContacts(listContactEditor, visitContactCustomerId(listDetail.value), Array.isArray(listDetail.value.contacts) ? listDetail.value.contacts : null);
  listEditing.value = true;
}

function saveListEdit() {
  const updates = {
    result: listEditResult.value,
  };
  handleUpdate(listDetail.value.id, updates);
  listDetail.value = { ...listDetail.value, ...updates };
  listEditing.value = false;
}

function cancelListEdit() {
  listEditing.value = false;
  ensureVisitContacts(listContactEditor, visitContactCustomerId(listDetail.value), Array.isArray(listDetail.value.contacts) ? listDetail.value.contacts : null);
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

async function handleStatsDetailUpdate({ id, updates, onSaved }) {
  try {
    const saved = await handleUpdate(id, updates);
    if (detailVisit.value?.id === id) {
      detailVisit.value = saved;
    }
    if (drawerDay.value?.items?.length) {
      drawerDay.value = {
        ...drawerDay.value,
        items: drawerDay.value.items.map(visit => (
          visit.id === id ? saved : visit
        )),
      };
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
  return regCustomerItems.value;
});

const canSubmit = computed(() => (
  !regSubmitting.value
  && !regLocationLoading.value
  && !regPhotoLoading.value
));

function registerCustomerOwnerLabel(customer) {
  return visitCustomerOwnerLabel(customer);
}

function registerCustomerAreaLabel(customer) {
  const area = [customer?.province, customer?.city].filter(Boolean).join(' / ');
  return area || '未设置省市';
}

function selectRegisterCustomer(customer) {
  if (!customer?.id || !customer?.name) return;
  regSelectedCustomer.value = { ...customer };
  regCustomer.value = customer.name;
  closeRegisterCustomerPicker();
}

function openRegisterCustomerPicker() {
  regCustomerFocused.value = true;
  searchRegisterCustomers();
}

function toggleRegisterCustomerPicker() {
  if (regCustomerFocused.value) {
    closeRegisterCustomerPicker();
    return;
  }
  openRegisterCustomerPicker();
}

function closeRegisterCustomerPicker() {
  regCustomerSearchSerial += 1;
  window.clearTimeout(regCustomerSearchTimer);
  regCustomerLoading.value = false;
  regCustomerFocused.value = false;
  regCustomerSearch.value = '';
  registerActiveIndex.customer = 0;
}

function clearRegisterCustomer() {
  regSelectedCustomer.value = null;
  regCustomer.value = '';
  regCustomerSearch.value = '';
  regCustomerFocused.value = true;
  searchRegisterCustomers();
}

async function searchRegisterCustomers(append = false) {
  if (!regCustomerFocused.value) return;
  const serial = ++regCustomerSearchSerial;
  const query = regCustomerSearch.value.trim();
  const offset = append ? regCustomerItems.value.length : 0;
  regCustomerLoading.value = true;
  regCustomerError.value = '';
  if (!append) regCustomerItems.value = [];
  try {
    const data = await searchVisitCustomers(query, { limit: 20, offset });
    if (serial !== regCustomerSearchSerial || !regCustomerFocused.value || query !== regCustomerSearch.value.trim()) return;
    regCustomerItems.value = append ? [...regCustomerItems.value, ...data.items] : data.items;
    regCustomerHasMore.value = data.hasMore;
  } catch (error) {
    if (serial !== regCustomerSearchSerial || !regCustomerFocused.value) return;
    regCustomerError.value = error?.message || '客户搜索失败';
  } finally {
    if (serial === regCustomerSearchSerial) regCustomerLoading.value = false;
  }
}

function selectRegisterDepartment(department) {
  const name = String(department?.name || department?.value || '').trim();
  if (!name) return;
  regDepartment.value = name;
  regDepartmentOpen.value = false;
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
  if (event.key === 'Escape' && key === 'customer') {
    event.preventDefault();
    event.stopPropagation();
    closeRegisterCustomerPicker();
    return;
  }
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
  regCustomerSearchSerial += 1;
  regCustomerItems.value = [];
  regCustomerHasMore.value = false;
  registerActiveIndex.customer = 0;
  resetKeyboardMenuScroll({ rootSelector: '[data-keyboard-menu]' });
  window.clearTimeout(regCustomerSearchTimer);
  if (regCustomerFocused.value) regCustomerSearchTimer = window.setTimeout(() => searchRegisterCustomers(), 180);
});
watch(customerSuggestions, () => clampRegisterActiveIndex('customer'));

watch([regCustomer, regDepartment, regLocation, regPhotos, registerVisitorName], refreshMissingRegisterFields, { deep: true });

function formatLocationCapturedAt(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
}

async function refreshRegisterLocation() {
  if (regLocationLoading.value) return;
  regLocationLoading.value = true;
  regLocationError.value = '';
  try {
    const result = await getDingTalkLocation();
    const displayAddress = buildLocationDisplayAddress(result.location);
    regLocation.value = {
      address: displayAddress,
      location: result.location,
      capturedAt: new Date().toISOString(),
    };
    if (!displayAddress) {
      regLocationError.value = '已获取定位坐标，但未解析出地址，请重新获取一次';
    }
  } catch (error) {
    regLocationError.value = error?.message || '定位获取失败';
  } finally {
    regLocationLoading.value = false;
  }
}

async function captureRegisterPhoto() {
  if (regPhotoLoading.value) return;
  regPhotoLoading.value = true;
  regPhotoError.value = '';
  try {
    const photo = await captureDingTalkVisitPhoto({
      customerName: regCustomer.value.trim(),
      visitorName: registerVisitorName.value,
      address: regLocation.value.address,
    });
    regPhotos.value = [photo];
  } catch (error) {
    regPhotoError.value = error?.message || '拍照失败';
  } finally {
    regPhotoLoading.value = false;
  }
}

function resetRegForm() {
  closeRegisterCustomerPicker();
  regSelectedCustomer.value = null;
  regCustomerItems.value = [];
  regCustomerError.value = '';
  regCustomerHasMore.value = false;
  regAdditionalVisitorIds.value = [];
  regCustomer.value = '';
  regCustomerSearch.value = '';
  regDepartment.value = '';
  regDepartmentOpen.value = false;
  regInitialDepartment.value = '';
  regLocation.value = { address: '', location: null, capturedAt: '' };
  regLocationLoading.value = false;
  regLocationError.value = '';
  regPhotos.value = [];
  regPhotoLoading.value = false;
  regPhotoError.value = '';
  photoPreview.value = '';
  regSubmitting.value = false;
  regSubmissionKey.value = typeof globalThis.crypto?.randomUUID === 'function'
    ? globalThis.crypto.randomUUID()
    : `visit-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  regSuccess.value = false;
  regSubmitError.value = '';
  regMissingFields.value = new Set();
  regRequiredToastOpen.value = false;
  regCloseConfirmOpen.value = false;
}

function hasPendingRegisterChanges() {
  if (listDetailDrawerRef.value?.hasPendingChanges?.() || statsDetailDrawerRef.value?.hasPendingChanges?.()) {
    return true;
  }
  if (!showRegister.value || regSuccess.value) return false;
  if (regAdditionalVisitorIds.value.length) return true;
  if (String(regCustomer.value || '').trim()) return true;
  if (String(regCustomerSearch.value || '').trim()) return true;
  if (regPhotos.value.length > 0) return true;
  const currentDepartment = String(regDepartment.value || '').trim();
  const initialDepartment = String(regInitialDepartment.value || '').trim();
  return Boolean(currentDepartment && initialDepartment && currentDepartment !== initialDepartment);
}

function hasPendingPageChanges() {
  return hasPendingRegisterChanges() || Boolean(workLogDrawerRef.value?.hasPendingChanges?.());
}

defineExpose({
  hasPendingChanges: hasPendingPageChanges,
});

function openRegisterDrawer() {
  resetRegForm();
  ensureRegisterDepartment();
  regInitialDepartment.value = regDepartment.value;
  showRegister.value = true;
  refreshRegisterLocation();
}

function closeRegisterDrawer() {
  if (regSubmitting.value) return;
  if (hasPendingRegisterChanges()) {
    regCloseConfirmOpen.value = true;
    return;
  }
  forceCloseRegisterDrawer();
}

function forceCloseRegisterDrawer() {
  showRegister.value = false;
  resetRegForm();
}

function cancelCloseRegisterDrawer() {
  regCloseConfirmOpen.value = false;
}

function confirmCloseRegisterDrawer() {
  forceCloseRegisterDrawer();
}

function openNewCustomerModal() {
  regCustomerSearchSerial += 1;
  regCustomerFocused.value = false;
  customerCreateRequest.value = {
    at: Date.now(),
    name: regCustomerSearch.value.trim(),
  };
}

function handleCustomerCreated(customer) {
  if (!customer?.id && !customer?.name) return;
  const contacts = Array.isArray(customer.contacts) ? customer.contacts.map(cloneContact) : [];
  const nextCustomer = { ...customer };
  delete nextCustomer.contacts;
  customerList.value = [
    nextCustomer,
    ...customerList.value.filter(item => item.id !== nextCustomer.id),
  ];
  if (nextCustomer.id && contacts.length) {
    writeStoredContacts(nextCustomer.id, contacts);
  }
  selectRegisterCustomer({ ...nextCustomer, isOwnCustomer: nextCustomer.ownerUserId === session.value?.userId, isPublic: !nextCustomer.ownerUserId });
}

async function handleRegSubmit() {
  if (regSubmitting.value) return;
  regSubmitError.value = '';
  const missingKeys = missingRegisterFieldKeys();
  if (missingKeys.length) {
    regMissingFields.value = new Set(missingKeys);
    regSubmitError.value = '请选择客户，并完成定位和签到拍照后再提交';
    showRegisterRequiredToast();
    await scrollToFirstMissingRegisterField(missingKeys);
    return;
  }
  if (!canSubmit.value) {
    regSubmitError.value = '定位或拍照处理中，请稍后提交';
    return;
  }
  regSubmitting.value = true;
  const visitorName = syncRegisterVisitorFromSession();
  const cust = regSelectedCustomer.value;
  const fmt = (d) => `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')} ${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`;
  const n = new Date();
  const newVisit = {
    submissionKey: regSubmissionKey.value,
    visitor: visitorName,
    visitorUserId: registerVisitorEmployee.value?.userId || registerVisitorEmployee.value?.id || '',
    participantUserIds: registerParticipantIds.value,
    customerId: cust.id,
    customerName: regCustomer.value.trim(),
    address: regLocation.value.address,
    startTime: fmt(n),
    endTime: null,
    status: '未开始',
    result: '',
    feedback: '',
    images: [],
    photos: regPhotos.value,
    location: regLocation.value.location || {},
  };
  try {
    const saved = await handleAdd(newVisit);
    visitStatsList.value = [saved, ...visitStatsList.value.filter(row => String(row.visitId || row.id || '').replace(/^stat-/, '') !== saved.id)];
    if (saved?.photos?.length) {
      regPhotos.value = saved.photos;
    }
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
const statsYears = computed(() => [...new Set(visitStatsList.value.map(v => v.startTime.slice(0, 4)))].sort());
</script>

<template>
  <!-- ===== Visit List ===== -->
  <div v-if="subPage === 'crm-visit-list'" class="relative flex h-full min-h-0 flex-1 flex-col overflow-hidden">
    <CrmVisitTable
      :visits="visitList"
      :customers="customerList"
      :salespeople="crmEnabledSalespeople"
      :department-order="crmEnabledDepartmentOrder.length ? crmEnabledDepartmentOrder : enabledCrmDepartments"
      :deleted-ids="deletedIds"
      :page-size="listPageSize"
      @row-click="openListDetail"
    >
      <template #actions>
        <button class="crm-phone-primary-action" @click="openRegisterDrawer">
          <Plus class="h-3.5 w-3.5" /> 登记
        </button>
      </template>
    </CrmVisitTable>

    <CrmVisitDetailDrawer
      ref="listDetailDrawerRef"
      :visit="listDetail"
      :customers="customerList"
    :salespeople="crmEnabledSalespeople"
    :deleted-ids="deletedIds"
    :visit-purposes="visitPurposes"
    :suspend-back="Boolean(customerDetailTarget)"
    :customer-open-error="visitCustomerOpenFailure && visitCustomerOpenFailure.visitId === listDetail?.id ? visitCustomerOpenFailure.message : ''"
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
              <div class="mt-0.5 flex items-center justify-center gap-2 rounded-xl border border-dashed p-6 text-sm" :class="visitPhotos(listDetail).length ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-gray-300 text-gray-400'">
                <Camera class="h-5 w-5" /> {{ visitPhotoLabel(listDetail) }}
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
        <div data-crm-overlay-root class="fixed inset-0 z-40 flex items-end justify-center">
          <div data-crm-overlay-backdrop class="crm-phone-bottom-mask absolute inset-0" v-backdrop-dismiss="closeRegisterDrawer" />
          <div data-crm-overlay-content role="dialog" aria-modal="true" aria-label="登记拜访" class="crm-phone-bottom-drawer-panel relative flex flex-col bg-white shadow-2xl">
          <div class="crm-phone-bottom-grip mx-auto mt-2" />
          <div class="flex shrink-0 items-center justify-between border-b border-slate-100 px-4 py-3">
            <div>
              <h3 class="text-sm font-semibold text-slate-900">登记拜访</h3>
              <p class="mt-0.5 text-xs text-slate-500">{{ new Date().toLocaleString('zh-CN') }}</p>
            </div>
            <button aria-label="关闭登记拜访" class="rounded-full bg-slate-100 p-1.5 text-gray-400 transition-colors hover:bg-slate-200" @click="closeRegisterDrawer">
              <X class="h-5 w-5" />
            </button>
          </div>
          <div class="crm-phone-bottom-drawer-body flex-1 space-y-3 overflow-y-auto bg-slate-100 px-4 py-3">
            <div v-if="regSuccess" class="flex flex-col items-center justify-center py-16 space-y-3">
              <div class="flex h-14 w-14 items-center justify-center rounded-2xl bg-green-100">
                <Check class="h-7 w-7 text-green-600" />
              </div>
              <p class="text-sm text-gray-700">登记成功</p>
            </div>
            <template v-else>
              <section class="crm-phone-form-card">
                <div class="crm-phone-register-assignment">
                  <div class="crm-phone-register-assignment-item" data-register-required="visitor" :class="{ 'is-required-missing': isRegisterRequiredMissing('visitor') }">
                    <div class="flex items-center gap-2 text-gray-500">
                      <Users class="h-4 w-4" />
                      <span class="text-xs font-medium">拜访人员</span>
                    </div>
                    <CrmSearchableMultiSelect
                      v-model="registerParticipantIds"
                      touch
                      class="crm-phone-visit-participants"
                      :options="registerParticipantOptions"
                      :employee-directory="visitParticipantEmployees"
                      :fixed-values="[registerVisitorEmployee?.userId || registerVisitorEmployee?.id].filter(Boolean)"
                      :disabled="regSubmitting"
                      :loading="crmDirectoryLoading"
                      aria-label="拜访人员"
                      search-placeholder="搜索同行人员"
                      placeholder="选择同行人员"
                    />
                    <p class="text-xs text-slate-400">登记人固定首位，可添加同行人员</p>
                  </div>
                  <div class="crm-phone-register-assignment-item">
                    <div class="flex items-center gap-2 text-gray-500">
                      <Building class="h-4 w-4" />
                      <span class="text-xs font-medium">所属部门</span>
                    </div>
                    <div class="min-w-0 truncate text-left text-sm font-semibold text-gray-800" :title="registerVisitorDepartments.map(department => department.name).join(' / ') || '-'">
                      {{ registerVisitorDepartments.map(department => department.name).join(' / ') || '-' }}
                    </div>
                  </div>
                </div>
              </section>
              <!-- Customer -->
              <section class="crm-phone-form-card" data-register-required="customer" :class="{ 'is-required-missing': isRegisterRequiredMissing('customer') }">
                <p class="text-xs text-gray-400 mb-0.5">客户名称 *</p>
                <div class="relative" data-reg-customer-picker @mousedown.stop @click.stop>
                  <button
                    type="button"
                    class="crm-filter-trigger crm-phone-sheet-control h-10 w-full gap-2 px-3 text-sm"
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
                        placeholder="客户名称、ID、业务员或省市"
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
                        <Check v-if="regSelectedCustomer?.id === c.id" class="mr-1 mt-0.5 h-3.5 w-3.5 shrink-0" />
                        <span v-else class="mr-1 mt-0.5 h-3.5 w-3.5 shrink-0"></span>
                        <span class="min-w-0 flex-1 text-left">
                          <span class="block truncate text-xs font-semibold leading-4">{{ c.name }}</span>
                          <span class="mt-0.5 flex min-w-0 items-center gap-1.5 text-[11px] font-medium leading-4 opacity-70">
                            <span class="shrink-0">{{ registerCustomerOwnerLabel(c) }}</span>
                            <span class="h-3 w-px shrink-0 bg-current opacity-30"></span>
                            <span class="min-w-0 truncate">{{ registerCustomerAreaLabel(c) }}</span>
                          </span>
                        </span>
                      </button>
                      <div v-if="regCustomerLoading" class="crm-filter-empty">搜索中...</div>
                      <div v-else-if="regCustomerError" role="alert" class="crm-filter-empty text-red-600">{{ regCustomerError }}<button type="button" class="ml-2 text-blue-600" @click="searchRegisterCustomers()">重试</button></div>
                      <button v-else-if="regCustomerHasMore" type="button" class="crm-filter-option justify-center text-blue-600" @click="searchRegisterCustomers(true)">加载更多客户</button>
                      <div v-else-if="!customerSuggestions.length" class="crm-filter-empty">无匹配客户</div>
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
                <p v-if="regSelectedCustomer" class="mt-2 text-xs leading-5 text-slate-600" role="status">{{ visitCustomerSummary(regSelectedCustomer) }}</p>
              </section>
              <!-- Location -->
              <section class="crm-phone-form-card" data-register-required="location" :class="{ 'is-required-missing': isRegisterRequiredMissing('location') }">
                <div class="mb-1.5 flex items-center justify-between gap-3">
                  <p class="text-xs text-gray-400">当前定位 *</p>
                  <button
                    type="button"
                    class="crm-phone-inline-action"
                    :disabled="regLocationLoading"
                    @click="refreshRegisterLocation"
                  >
                    <Navigation class="h-3.5 w-3.5" />
                    {{ regLocationLoading ? '获取中' : '重新获取' }}
                  </button>
                </div>
                <div class="crm-phone-proof-box" :class="{ 'is-loading': regLocationLoading, 'is-empty': !regLocation.address }">
                  <Navigation class="h-4 w-4 text-blue-600" />
                  <div class="min-w-0 flex-1">
                    <div class="truncate text-sm font-semibold text-slate-800" :title="regLocation.address || ''">
                      {{ regLocationLoading ? '正在通过钉钉获取当前位置...' : (regLocation.address || '未获取定位') }}
                    </div>
                    <div v-if="regLocation.capturedAt" class="mt-0.5 text-[11px] text-slate-400">获取时间 {{ formatLocationCapturedAt(regLocation.capturedAt) }}</div>
                    <div v-if="regLocationError" class="mt-1 text-[11px] font-medium text-red-500">{{ regLocationError }}</div>
                  </div>
                </div>
              </section>
              <!-- Photo -->
              <section class="crm-phone-form-card" data-register-required="photo" :class="{ 'is-required-missing': isRegisterRequiredMissing('photo') }">
                <div class="mb-1.5 flex items-center justify-between gap-3">
                  <p class="text-xs text-gray-400">签到凭证 *</p>
                  <span class="text-[11px] text-slate-400">仅支持钉钉拍照</span>
                </div>
                <button
                  type="button"
                  class="crm-phone-camera-proof"
                  :class="{ 'is-ready': regPhotos.length > 0 }"
                  :disabled="regPhotoLoading"
                  @click="captureRegisterPhoto"
                >
                  <img
                    v-if="photoPreviewUrl(regPhotos[0])"
                    class="crm-phone-camera-proof__thumb"
                    :src="photoPreviewUrl(regPhotos[0])"
                    alt="签到凭证"
                    @click.stop="photoPreview = photoPreviewUrl(regPhotos[0])"
                  />
                  <Camera v-else class="h-5 w-5" />
                  <span class="min-w-0 flex-1">
                    <span class="block text-sm font-semibold">
                      {{ regPhotoLoading ? '正在打开钉钉相机...' : (regPhotos.length ? '已拍摄签到凭证' : '调用钉钉相机拍照') }}
                    </span>
                    <span class="mt-0.5 block truncate text-[11px] opacity-70">
                      {{ regPhotos.length ? '点击照片可预览，重新点击此区域可重拍' : '不可从相册选择，不可手动上传' }}
                    </span>
                  </span>
                  <Check v-if="regPhotos.length" class="h-4 w-4 text-emerald-600" />
                </button>
                <div v-if="regPhotoError" class="mt-2 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-[11px] font-medium text-red-600">
                  {{ regPhotoError }}
                </div>
              </section>
              <p v-if="regSubmitError" class="rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600">{{ regSubmitError }}</p>
            </template>
          </div>
          <div v-if="!regSuccess" class="shrink-0 border-t border-slate-100 bg-white px-4 py-3">
            <button
              :disabled="regSubmitting"
              class="crm-phone-bottom-primary-button w-full disabled:cursor-not-allowed disabled:opacity-60"
              @click="handleRegSubmit"
            >{{ regSubmitting ? '提交中...' : '提交' }}</button>
          </div>
          <div v-if="regCloseConfirmOpen" class="crm-phone-confirm-mask" v-backdrop-dismiss="cancelCloseRegisterDrawer">
            <div class="crm-phone-confirm-card" @click.stop>
              <div class="crm-phone-confirm-title">是否放弃修改</div>
              <p class="crm-phone-confirm-text">当前拜访登记存在未提交的内容，关闭后这些内容不会保留。</p>
              <div class="crm-phone-confirm-actions">
                <button class="crm-phone-confirm-button crm-phone-confirm-button-primary" @click="cancelCloseRegisterDrawer">继续编辑</button>
                <button class="crm-phone-confirm-button crm-phone-confirm-button-danger" @click="confirmCloseRegisterDrawer">确认放弃</button>
              </div>
            </div>
          </div>
          </div>
        </div>
      </template>
    </Teleport>
    <Teleport to="body">
      <div v-if="regRequiredToastOpen" class="crm-phone-required-toast">
        还有必填项未填
      </div>
    </Teleport>
    <Teleport to="body">
      <template v-if="photoPreview">
        <div class="crm-phone-photo-preview fixed inset-0 z-[90]" v-backdrop-dismiss="() => { photoPreview = '' }">
          <button class="crm-phone-photo-preview__close" type="button" @click.stop="photoPreview = ''">
            <X class="h-5 w-5" />
          </button>
          <img :src="photoPreview" alt="签到凭证预览" @click.stop />
        </div>
      </template>
    </Teleport>

  </div>

  <!-- ===== Stats ===== -->
  <div v-else-if="subPage === 'crm-visit-stats'" class="crm-phone-stats-shell">
    <section class="crm-phone-stats-card crm-phone-stats-rank-card" :class="{ 'is-searching': rankSearchActive }">
      <div class="crm-phone-stats-toolbar">
        <div class="crm-phone-stats-month-switch" data-stats-date-picker>
          <button type="button" @click="changeOvMonth(-1)"><ChevronLeft class="h-4 w-4" /></button>
          <button
            type="button"
            class="crm-phone-stats-month-current"
            :class="{ 'is-open': rankDatePickerOpen }"
            @click="toggleRankDatePicker"
          >
            {{ rankMonthLabel }}
          </button>
          <button type="button" @click="changeOvMonth(1)"><ChevronRight class="h-4 w-4" /></button>
        </div>
        <div class="crm-phone-stats-dept-filter" data-stats-dept-picker>
          <button
            type="button"
            class="crm-phone-stats-dept-trigger"
            :class="{ 'is-active': selectedGroups.length }"
            @click="toggleRankDeptPicker"
          >
            <span>{{ rankDepartmentButtonLabel }}</span>
            <ChevronDown class="h-3.5 w-3.5" :class="{ 'rotate-180': rankDeptPickerOpen }" />
          </button>
        </div>
        <div class="crm-phone-stats-search">
          <Search class="h-3.5 w-3.5 shrink-0" />
          <input
            v-model.trim="rankSearch"
            placeholder="人员搜索"
            @focus="rankSearchFocused = true"
            @blur="rankSearchFocused = false"
          />
        </div>
      </div>
      <div v-if="rankDatePickerOpen" class="crm-phone-stats-date-picker" data-stats-date-picker>
        <div class="crm-phone-stats-date-column">
          <button
            v-for="y in statsYears"
            :key="y"
            type="button"
            :class="{ 'is-active': Number(y) === ovYear }"
            @click="selectRankYear(y)"
          >{{ y }}年</button>
        </div>
        <div class="crm-phone-stats-date-column">
          <button
            v-for="m in 12"
            :key="m"
            type="button"
            :class="{ 'is-active': m - 1 === ovMonth }"
            @click="selectRankMonth(m - 1)"
          >{{ m }}月</button>
        </div>
      </div>
      <div v-if="rankDeptPickerOpen" class="crm-phone-stats-dept-picker" data-stats-dept-picker>
        <button type="button" :class="{ 'is-active': rankAllDepartmentsSelected }" @click="toggleRankAllDepartments">全部部门</button>
        <button
          v-for="g in rankAvailableDepartments"
          :key="g"
          type="button"
          :class="{ 'is-active': selectedGroups.includes(g) }"
          @click="toggleRankDepartment(g)"
        >{{ g }}</button>
        <div v-if="!rankAvailableDepartments.length" class="crm-phone-stats-dept-empty">本月暂无部门记录</div>
      </div>
      <div class="crm-phone-stats-rank-list">
        <button
          v-for="sp in filteredRankings"
          :key="sp.id"
          type="button"
          class="crm-phone-stats-rank-row"
          :class="{ 'is-selected': sp.name === selectedPerson?.name }"
          @click="selectRankPerson(sp)"
        >
          <span class="crm-phone-stats-rank-index" :class="{ 'is-top': sp.rank <= 3 }">{{ sp.rank }}</span>
          <span class="crm-phone-stats-rank-name">{{ sp.name }}</span>
          <span class="crm-phone-stats-rank-dept">{{ sp.rankingDepartments?.join(' / ') || employeeDepartmentsByName(sp.name).map(d => d.name).join(' / ') || sp.group || '-' }}</span>
          <strong>{{ sp.total }}</strong>
        </button>
        <div v-if="!filteredRankings.length" class="crm-phone-stats-empty">暂无匹配人员</div>
      </div>
    </section>

    <section class="crm-phone-stats-card crm-phone-stats-calendar-card" :class="{ 'is-rank-searching': rankSearchActive }">
      <div class="crm-phone-stats-calendar">
        <div v-for="w in weekdayLabels" :key="w" class="crm-phone-stats-weekday">周{{ w }}</div>
        <template v-for="(week, wi) in calendarWeeks" :key="wi">
          <div
            v-for="(day, di) in week"
            :key="`${wi}-${di}`"
            class="crm-phone-stats-day"
            :class="{
              'is-empty': day === null,
              'is-today': day === now.getDate() && ovMonth === now.getMonth() && ovYear === now.getFullYear(),
              'has-visits': day && dayVisitCount(day),
            }"
          >
            <button
              v-if="day !== null"
              type="button"
              class="crm-phone-stats-day-detail"
              :disabled="!dayVisitCount(day)"
              :aria-label="dayVisitCount(day) ? `${workLogDateForDay(day)}，${dayVisitCount(day)}次拜访，查看明细` : `${workLogDateForDay(day)}，暂无拜访`"
              @click="dayVisitCount(day) ? openDayDrawer(day) : null"
            >
              <span class="crm-phone-stats-day-date">{{ day }}</span>
              <strong v-if="dayVisitCount(day)" class="crm-phone-stats-day-count">{{ dayVisitCount(day) }}</strong>
            </button>
            <button
              v-if="day !== null && canUseWorkLogs"
              type="button"
              class="crm-phone-work-log-day-button"
              :class="`is-${workLogDayKind(day)}`"
              :disabled="!selectedWorkLogEmployeeUserId"
              :aria-busy="workLogMonthLoading"
              :aria-label="`${selectedPerson?.name || '当前人员'} ${workLogDateForDay(day)} ${workLogDayLabel(day)}`"
              :data-ai-action="`work-log.day.${workLogDateForDay(day)}.open`"
              @click.stop="openSelectedPersonWorkLog(day, $event)"
            >{{ workLogDayLabel(day) }}</button>
          </div>
        </template>
      </div>
      <button
        v-if="canUseWorkLogs && workLogMonthError"
        type="button"
        class="crm-phone-work-log-retry"
        @click="refreshWorkLogMonthSummary"
      >{{ workLogMonthError }}，点击重试</button>
    </section>

    <div v-if="canUseWorkLogs" class="crm-phone-work-log-quick-row">
      <button
        ref="workLogInboxTriggerRef"
        type="button"
        class="crm-phone-work-log-quick-button is-inbox"
        :class="{ 'has-unread': workLogInboxUnreadCount > 0, 'has-error': workLogInboxError && !workLogInboxSortedItems.length }"
        :aria-busy="workLogInboxLoading"
        :aria-expanded="workLogInboxOpen"
        aria-controls="crm-work-log-inbox-phone"
        aria-haspopup="dialog"
        data-work-log-inbox
        data-ai-action="work-log.inbox.toggle"
        @click="toggleWorkLogInbox"
      >
        <FileText class="h-4 w-4" aria-hidden="true" />
        {{ workLogInboxError && !workLogInboxSortedItems.length ? '上报日志重试' : workLogInboxLabel }}
      </button>
      <button
        type="button"
        class="crm-phone-work-log-quick-button"
        :disabled="!currentWorkLogUserId"
        data-ai-action="work-log.today.open"
        @click="openCurrentUserWorkLog($event)"
      >
        <FileText class="h-4 w-4" aria-hidden="true" />
        工作日志
      </button>
    </div>

  </div>

  <Teleport to="body">
    <div
      v-if="workLogInboxOpen"
      class="fixed inset-0 z-[210] flex items-end justify-center bg-slate-950/45 px-2 pt-10"
      data-crm-overlay
      data-work-log-inbox
      v-backdrop-dismiss="closeWorkLogInbox"
    >
      <section
        id="crm-work-log-inbox-phone"
        ref="workLogInboxPanelRef"
        role="dialog"
        aria-modal="true"
        aria-labelledby="crm-work-log-inbox-phone-title"
        :aria-busy="workLogInboxLoading"
        tabindex="-1"
        data-work-log-inbox
        data-testid="crm.work-log.inbox"
        class="crm-phone-work-log-inbox-sheet flex max-h-[76vh] w-full max-w-[560px] flex-col overflow-hidden border border-slate-200 bg-white shadow-2xl"
        @click.stop
        @keydown="handleWorkLogInboxKeydown"
      >
        <div class="crm-phone-day-grip mx-auto mt-2.5" aria-hidden="true" />
        <header class="flex shrink-0 items-center gap-3 border-b border-slate-200 px-4 pb-3 pt-2">
          <div class="min-w-0 flex-1">
            <h3 id="crm-work-log-inbox-phone-title" class="text-sm font-bold text-slate-900">上报给我的工作日志</h3>
            <p class="mt-0.5 text-xs text-slate-400">{{ ovYear }}年{{ ovMonth + 1 }}月 · {{ workLogInboxSortedItems.length }} 条</p>
          </div>
          <LoaderCircle v-if="workLogInboxLoading" class="h-4 w-4 shrink-0 animate-spin text-blue-600" aria-hidden="true" />
          <button type="button" class="crm-phone-day-close" aria-label="关闭上报日志列表" data-ai-action="work-log.inbox.close" @click="closeWorkLogInbox">
            <X class="h-5 w-5" aria-hidden="true" />
          </button>
        </header>

        <div class="min-h-0 flex-1 overflow-y-auto p-2 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
          <p v-if="workLogInboxLoading && !workLogInboxSortedItems.length" class="px-3 py-10 text-center text-xs text-slate-500" role="status">正在加载上报日志...</p>
          <div v-else-if="workLogInboxError && !workLogInboxSortedItems.length" class="px-3 py-8 text-center">
            <p class="text-xs text-rose-600" role="alert">{{ workLogInboxError }}</p>
            <button type="button" class="mt-3 rounded-md border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-600" data-ai-action="work-log.inbox.retry" @click="refreshWorkLogInbox">重新加载</button>
          </div>
          <p v-else-if="!workLogInboxSortedItems.length" class="px-3 py-10 text-center text-xs text-slate-400">本月暂无上报给我的工作日志</p>
          <ul v-else class="space-y-1" aria-label="本月上报日志">
            <li v-for="(item, index) in workLogInboxSortedItems" :key="workLogInboxItemKey(item, index)">
              <button
                type="button"
                class="flex min-h-[58px] w-full items-center gap-3 rounded-md px-3 py-2.5 text-left transition-colors active:bg-slate-100 focus-visible:bg-blue-50"
                :aria-label="`${item.employeeName || item.employeeUserId || '未知人员'} ${workLogInboxItemDate(item)}，${workLogInboxIsUnread(item) ? '未读' : '已读'}${workLogInboxHasUnreadReply(item) ? '，回复未读' : ''}`"
                data-work-log-inbox-item
                data-ai-action="work-log.inbox.item.open"
                @click="openReportedWorkLog(item)"
              >
                <div class="min-w-0 flex-1">
                  <p class="truncate text-sm font-bold text-slate-800">{{ item.employeeName || item.employeeUserId || '未知人员' }}</p>
                  <p class="mt-0.5 text-xs text-slate-400">{{ workLogInboxItemDate(item) || '-' }}</p>
                </div>
                <div class="flex shrink-0 flex-wrap justify-end gap-1">
                  <span class="rounded border px-1.5 py-0.5 text-[11px] font-bold" :class="workLogInboxIsUnread(item) ? 'border-amber-200 bg-amber-50 text-amber-700' : 'border-emerald-200 bg-emerald-50 text-emerald-700'">{{ workLogInboxIsUnread(item) ? '未读' : '已读' }}</span>
                  <span v-if="workLogInboxHasUnreadReply(item)" class="rounded border border-rose-200 bg-rose-50 px-1.5 py-0.5 text-[11px] font-bold text-rose-700">回复未读</span>
                </div>
              </button>
            </li>
          </ul>
        </div>
      </section>
    </div>
  </Teleport>

  <!-- Day detail drawer -->
  <Teleport to="body">
    <template v-if="drawerDay">
      <div class="crm-phone-day-mask fixed inset-0 z-40" v-backdrop-dismiss="() => { drawerDay = null }" />
      <div class="crm-phone-day-sheet fixed inset-x-0 bottom-0 z-50 flex flex-col bg-white shadow-2xl">
        <div class="crm-phone-day-grip mx-auto mt-2.5" />
        <div class="crm-phone-day-head">
          <div class="min-w-0">
            <p>拜访明细</p>
            <h3>{{ selectedPerson?.name || '全部人员' }} · {{ drawerDayDateLabel }}</h3>
          </div>
          <button type="button" class="crm-phone-day-close" @click="drawerDay = null">
            <X class="h-5 w-5" />
          </button>
        </div>

        <div class="crm-phone-day-summary">
          <div>
            <span>有效拜访</span>
            <strong>{{ drawerDay.total ?? drawerDayActiveItems.length }}</strong>
          </div>
          <div>
            <span>已删除</span>
            <strong>{{ drawerDayDeletedItems.length }}</strong>
          </div>
          <div>
            <span>客户数</span>
            <strong>{{ new Set(drawerDay.detailItems?.map(v => v.customerName) || drawerDayActiveItems.map(v => v.customerName)).size }}</strong>
          </div>
        </div>

        <div v-if="drawerDayPurposeSummary.length" class="crm-phone-day-purpose-row">
          <span v-for="item in drawerDayPurposeSummary" :key="item.purpose">{{ item.purpose }} {{ item.count }}</span>
        </div>

        <div class="crm-phone-day-body flex-1 overflow-y-auto">
          <div v-if="!drawerDay.items.length" class="crm-phone-day-empty">当日暂无拜访记录</div>
          <div v-else class="crm-phone-day-list">
            <button
              v-for="(v, i) in drawerDay.items"
              :key="v.id"
              type="button"
              class="crm-phone-list-card block w-full p-3 text-left"
              :class="{ 'is-deleted': !isVisibleVisitStat(v), 'cursor-default': !canShowVisitDetail(v) }"
              @click.stop="openVisitDetail(v)"
            >
              <div class="crm-phone-visit-card-head">
                <div class="min-w-0">
                  <div class="crm-phone-visit-card-time">{{ v.startTime || '-' }}</div>
                  <div class="crm-phone-visit-card-name">{{ canShowVisitDetail(v) ? (v.customerName || '-') : '拜访次数' }}</div>
                </div>
                <div class="crm-phone-visit-card-tags">
                  <span v-if="!isVisibleVisitStat(v)" class="is-deleted">已删</span>
                  <span v-if="canShowVisitDetail(v)">{{ v.purpose || '-' }}</span>
                  <span v-if="isVisibleVisitStat(v)">第 {{ activeVisitIndex(drawerDay.items, i) }} 次</span>
                </div>
              </div>

              <div v-if="canShowVisitDetail(v)" class="crm-phone-visit-card-meta">
                <span>{{ getVisitDept(v) }}</span>
                <strong>{{ v.visitor || '-' }}</strong>
                <em>{{ visitCustomerArea(v) }}</em>
              </div>
              <div v-else class="crm-phone-visit-card-meta">
                <span>{{ getVisitDept(v) }}</span>
                <strong>{{ v.visitor || '-' }}</strong>
                <em>当前账号仅可查看次数</em>
              </div>

              <div v-if="canShowVisitDetail(v)" class="crm-phone-card-rows">
                <div class="crm-phone-card-row">
                  <span>定位</span>
                  <strong>{{ v.address || '-' }}</strong>
                </div>
                <div class="crm-phone-card-row">
                  <span>备注</span>
                  <strong>{{ v.summary || '-' }}</strong>
                </div>
                <div class="crm-phone-card-row">
                  <span>拜访结果</span>
                  <strong :class="{ 'text-amber-600': !v.result }">{{ v.result || '未填写' }}</strong>
                </div>
              </div>
            </button>
          </div>
        </div>
      </div>
    </template>
  </Teleport>

  <CrmVisitDetailDrawer
    ref="statsDetailDrawerRef"
    :visit="detailVisit"
    :customers="customerList"
    :salespeople="crmEnabledSalespeople"
    :deleted-ids="deletedIds"
    :visit-purposes="visitPurposes"
    :suspend-back="Boolean(customerDetailTarget)"
    :customer-open-error="visitCustomerOpenFailure && visitCustomerOpenFailure.visitId === detailVisit?.id ? visitCustomerOpenFailure.message : ''"
    @close="closeVisitDetail"
    @update="handleStatsDetailUpdate"
    @delete="handleDetailDelete"
    @restore="handleDetailRestore"
    @open-customer="openCustomerDetailFromVisit"
  />

  <!-- Visit detail sub-drawer -->
  <Teleport to="body">
    <template v-if="false && detailVisit">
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
            <div class="mt-0.5 flex items-center justify-center gap-2 rounded-xl border border-dashed p-6 text-sm" :class="visitPhotos(detailVisit).length ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-gray-300 text-gray-400'">
              <Camera class="h-5 w-5" /> {{ visitPhotoLabel(detailVisit) }}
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

  <CrmWorkLogDrawer
    ref="workLogDrawerRef"
    :open="Boolean(workLogTarget)"
    :employee-user-id="workLogTarget?.employeeUserId || ''"
    :employee-name="workLogTarget?.employeeName || ''"
    :work-date="workLogTarget?.workDate || ''"
    :visits="workLogTargetVisits"
    :employee-options="workLogEmployeeOptions"
    :current-user-id="currentWorkLogUserId"
    @close="closeWorkLog"
    @saved="handleWorkLogStatusChange"
    @deleted="handleWorkLogStatusChange"
    @status-change="handleWorkLogStatusChange"
  />
	</template>

<style scoped>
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
  border: 1px solid rgba(226, 232, 240, 0.92);
  border-bottom: 0;
  box-shadow: 0 -18px 42px rgba(15, 23, 42, 0.24);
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

.crm-phone-bottom-drawer-body {
  -webkit-overflow-scrolling: touch;
  overscroll-behavior: contain;
  scrollbar-width: none;
}

.crm-phone-bottom-drawer-body::-webkit-scrollbar,
.visit-contact-scroll::-webkit-scrollbar {
  display: none;
}

.crm-phone-form-card {
  overflow: visible;
  border-radius: 8px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #ffffff;
  padding: 0.66rem;
  box-shadow:
    0 8px 18px rgba(148, 163, 184, 0.13),
    inset 0 1px 0 rgba(255, 255, 255, 0.86);
}

.crm-phone-form-row {
  display: grid;
  grid-template-columns: 5.2rem minmax(0, 1fr);
  gap: 0.45rem;
  align-items: center;
  min-height: 2.08rem;
  border-radius: 7px;
  border: 1px solid rgba(226, 232, 240, 0.86);
  background: rgb(248 250 252);
  padding: 0.42rem 0.55rem;
}

.crm-phone-form-card.is-required-missing,
.crm-phone-register-assignment-item.is-required-missing {
  border-color: #fca5a5 !important;
  background: #fff7f7 !important;
  box-shadow:
    0 0 0 2px rgba(239, 68, 68, 0.16),
    0 10px 22px rgba(239, 68, 68, 0.08) !important;
}

.crm-phone-form-card.is-required-missing input,
.crm-phone-form-card.is-required-missing textarea,
.crm-phone-form-card.is-required-missing .crm-filter-trigger,
.crm-phone-form-card.is-required-missing .crm-phone-purpose-trigger,
.crm-phone-form-card.is-required-missing .crm-phone-proof-box,
.crm-phone-form-card.is-required-missing .crm-phone-camera-proof,
.crm-phone-register-assignment-item.is-required-missing .crm-phone-register-select-trigger {
  border-color: #ef4444 !important;
  background: #fffafa !important;
}

.crm-phone-form-card.is-required-missing .crm-phone-purpose-trigger,
.crm-phone-form-card.is-required-missing .crm-phone-proof-box,
.crm-phone-form-card.is-required-missing .crm-phone-camera-proof,
.crm-phone-register-assignment-item.is-required-missing .crm-phone-register-select-trigger {
  outline: 2px solid rgba(239, 68, 68, 0.28);
  outline-offset: 2px;
}

.crm-phone-form-card.is-required-missing p:first-child,
.crm-phone-register-assignment-item.is-required-missing span {
  color: #dc2626 !important;
}

.crm-phone-required-toast {
  position: fixed;
  left: 50%;
  top: 50%;
  z-index: 220;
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

.crm-phone-register-assignment {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 0.5rem;
}

.crm-phone-register-assignment-item {
  display: grid;
  gap: 0.38rem;
  min-width: 0;
  align-content: start;
  border-radius: 7px;
  border: 1px solid rgba(226, 232, 240, 0.86);
  background: rgb(248 250 252);
  padding: 0.48rem 0.55rem;
}

.crm-phone-visit-participants :deep(.crm-searchable-multi-select__input) {
  min-height: 36px;
  min-width: 0;
  width: 100%;
  flex: 1 0 100%;
}

.crm-phone-visit-participants :deep(.crm-searchable-multi-select__remove) {
  width: 32px;
  height: 32px;
}

.crm-phone-register-select-trigger,
.crm-phone-purpose-trigger {
  display: flex;
  width: 100%;
  min-height: 2.08rem;
  align-items: center;
  justify-content: space-between;
  gap: 0.45rem;
  border-radius: 7px;
  border: 1px solid rgba(203, 213, 225, 0.95);
  background: #ffffff;
  padding: 0.42rem 0.56rem;
  color: #64748b;
  font-size: 0.82rem;
  line-height: 1rem;
  font-weight: 800;
  text-align: left;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.86);
}

.crm-phone-register-select-trigger.is-active,
.crm-phone-purpose-trigger.is-active {
  color: #1f2937;
}

.crm-phone-register-select-trigger.is-open,
.crm-phone-purpose-trigger.is-open {
  border-color: #2563eb;
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.1);
}

.crm-phone-register-select-trigger span,
.crm-phone-purpose-trigger span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-register-select-menu,
.crm-phone-purpose-menu {
  position: absolute;
  left: 0;
  right: 0;
  top: calc(100% + 0.32rem);
  z-index: 150;
  overflow: hidden;
  border-radius: 8px;
  border: 1px solid rgba(203, 213, 225, 0.95);
  background: #ffffff;
  box-shadow: 0 16px 32px rgba(15, 23, 42, 0.16);
}

.crm-phone-register-select-option,
.crm-phone-purpose-option {
  display: flex;
  width: 100%;
  min-height: 2.35rem;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  border-bottom: 1px solid #f1f5f9;
  padding: 0.55rem 0.68rem;
  color: #334155;
  font-size: 0.82rem;
  line-height: 1rem;
  font-weight: 800;
  text-align: left;
}

.crm-phone-register-select-option:last-child,
.crm-phone-purpose-option:last-child {
  border-bottom: 0;
}

.crm-phone-register-select-option.is-selected,
.crm-phone-purpose-option.is-selected {
  background: #eff6ff;
  color: #1d4ed8;
}

.crm-phone-sheet-control,
.crm-phone-sheet-textarea {
  border-radius: 8px !important;
  border: 1px solid rgba(203, 213, 225, 0.95) !important;
  background: #ffffff !important;
  box-shadow: none !important;
}

.crm-phone-sheet-control {
  min-height: 2.28rem;
  padding-top: 0.5rem;
  padding-bottom: 0.5rem;
}

.crm-phone-sheet-textarea {
  line-height: 1.45;
}

.crm-phone-inline-action {
  display: inline-flex;
  min-height: 1.75rem;
  align-items: center;
  gap: 0.25rem;
  border-radius: 7px;
  background: rgb(239 246 255);
  padding: 0.25rem 0.55rem;
  font-size: 0.72rem;
  font-weight: 700;
  color: rgb(37 99 235);
}

.crm-phone-inline-action:disabled {
  opacity: 0.62;
}

.crm-phone-proof-box {
  display: flex;
  min-height: 2.85rem;
  align-items: center;
  gap: 0.55rem;
  border-radius: 8px;
  border: 1px solid rgba(219, 234, 254, 0.95);
  background: rgba(239, 246, 255, 0.58);
  padding: 0.55rem 0.62rem;
}

.crm-phone-proof-box.is-empty {
  border-color: rgba(226, 232, 240, 0.95);
  background: rgb(248 250 252);
}

.crm-phone-proof-box.is-loading {
  opacity: 0.78;
}

.crm-phone-camera-proof {
  display: flex;
  width: 100%;
  min-height: 3.7rem;
  align-items: center;
  gap: 0.62rem;
  border-radius: 8px;
  border: 1px dashed rgba(251, 146, 60, 0.95);
  background: linear-gradient(135deg, rgba(255, 247, 237, 0.96), rgba(255, 255, 255, 0.98));
  padding: 0.65rem;
  text-align: left;
  color: rgb(194 65 12);
}

.crm-phone-camera-proof.is-ready {
  border-style: solid;
  border-color: rgba(167, 243, 208, 0.95);
  background: rgba(236, 253, 245, 0.78);
  color: rgb(4 120 87);
}

.crm-phone-camera-proof:disabled {
  opacity: 0.65;
}

.crm-phone-camera-proof__thumb {
  width: 3.1rem;
  height: 3.1rem;
  flex: 0 0 auto;
  border-radius: 7px;
  object-fit: cover;
  background: rgb(241 245 249);
}

.crm-phone-photo-preview {
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(15, 23, 42, 0.86);
  padding: 1rem;
}

.crm-phone-photo-preview img {
  max-width: 100%;
  max-height: 86vh;
  border-radius: 10px;
  object-fit: contain;
  background: #ffffff;
}

.crm-phone-photo-preview__close {
  position: absolute;
  right: 1rem;
  top: calc(env(safe-area-inset-top, 0px) + 0.8rem);
  display: flex;
  height: 2.3rem;
  width: 2.3rem;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.92);
  color: rgb(15 23 42);
}

.crm-phone-bottom-drawer-panel .crm-filter-menu {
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

.crm-phone-bottom-drawer-panel input,
.crm-phone-bottom-drawer-panel textarea,
.crm-phone-bottom-drawer-panel .crm-filter-trigger {
  font-size: 0.85rem;
}

.crm-drawer-slide-in.fixed {
  left: 0 !important;
  right: 0 !important;
  top: auto !important;
  bottom: 0 !important;
  width: 100% !important;
  max-width: 560px !important;
  height: 90vh !important;
  max-height: calc(100vh - 10px) !important;
  margin-inline: auto;
  overflow: hidden;
  border-radius: 14px 14px 0 0;
  border: 1px solid rgba(226, 232, 240, 0.92);
  border-bottom: 0;
  box-shadow: 0 -18px 42px rgba(15, 23, 42, 0.24);
}

@supports (height: 100dvh) {
  .crm-drawer-slide-in.fixed {
    height: min(90dvh, calc(100dvh - 10px)) !important;
    max-height: calc(100dvh - 10px) !important;
  }
}

.crm-drawer-slide-in input,
.crm-drawer-slide-in textarea,
.crm-drawer-slide-in select {
  min-height: 2.25rem;
  border-radius: 8px !important;
  border-color: rgba(203, 213, 225, 0.95) !important;
  background: #ffffff !important;
  font-size: 0.85rem;
  box-shadow: none !important;
}

.crm-phone-visit-contact-list {
  display: grid;
  gap: 0.55rem;
}

.crm-phone-visit-contact-card {
  overflow: hidden;
  border-radius: 8px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #ffffff;
  padding: 0.62rem;
  box-shadow: 0 5px 14px rgba(148, 163, 184, 0.1);
}

.crm-phone-visit-contact-card.is-selected {
  border-color: rgba(59, 130, 246, 0.42);
  background: #eff6ff;
}

.crm-phone-visit-contact-card.is-editing {
  background: #ffffff;
}

.crm-phone-visit-contact-name-line {
  display: grid;
  grid-template-columns: auto 3.1rem minmax(0, 1fr) auto;
  gap: 0.45rem;
  align-items: center;
}

.crm-phone-visit-contact-row {
  display: grid;
  grid-template-columns: 3.1rem minmax(0, 1fr);
  gap: 0.45rem;
  align-items: center;
  margin-top: 0.45rem;
  padding-left: 1.95rem;
}

.crm-phone-visit-contact-row--name {
  margin-top: 0;
  padding-left: 0;
}

.crm-phone-visit-contact-label {
  color: #64748b;
  font-size: 0.72rem;
  line-height: 1rem;
  font-weight: 700;
  white-space: nowrap;
}

.crm-phone-visit-contact-value {
  min-width: 0;
  overflow: hidden;
  color: #64748b;
  font-size: 0.82rem;
  line-height: 1.1rem;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-visit-contact-name {
  color: #0f172a;
  font-weight: 800;
}

.crm-phone-visit-contact-select {
  display: inline-flex;
  width: 1.25rem;
  height: 1.25rem;
  align-items: center;
  justify-content: center;
  border-radius: 5px !important;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: transparent;
}

.crm-phone-visit-contact-select.is-selected {
  border-color: #2563eb;
  background: #2563eb;
  color: #ffffff;
}

.crm-phone-visit-contact-edit {
  display: inline-flex;
  min-width: 3rem;
  height: 1.9rem;
  align-items: center;
  justify-content: center;
  border-radius: 7px !important;
  border: 1px solid #bfdbfe;
  background: #ffffff;
  color: #2563eb;
  font-size: 0.76rem;
  font-weight: 800;
}

.crm-phone-visit-contact-input {
  min-width: 0;
  width: 100%;
  min-height: 2rem !important;
  border-radius: 7px !important;
  border: 1px solid #dbe4ee !important;
  background: #f8fafc !important;
  padding: 0.4rem 0.55rem;
  color: #0f172a;
  font-size: 0.82rem;
  font-weight: 700;
  outline: none;
}

.crm-phone-visit-contact-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 0.45rem;
  margin-top: 0.62rem;
  border-top: 1px solid #edf2f7;
  padding-top: 0.58rem;
}

.crm-phone-visit-contact-primary,
.crm-phone-visit-contact-secondary,
.crm-phone-visit-contact-danger,
.crm-phone-visit-contact-plain-danger,
.crm-phone-visit-contact-add {
  display: inline-flex;
  min-height: 2rem;
  align-items: center;
  justify-content: center;
  gap: 0.3rem;
  border-radius: 7px !important;
  padding: 0.42rem 0.65rem;
  font-size: 0.78rem;
  line-height: 1rem;
  font-weight: 800;
}

.crm-phone-visit-contact-primary,
.crm-phone-visit-contact-add {
  background: #2563eb;
  color: #ffffff;
}

.crm-phone-visit-contact-secondary {
  border: 1px solid #d7e0ea;
  background: #ffffff;
  color: #475569;
}

.crm-phone-visit-contact-danger {
  background: #dc2626;
  color: #ffffff;
}

.crm-phone-visit-contact-plain-danger {
  background: #fef2f2;
  color: #dc2626;
}

.crm-phone-visit-contact-add {
  width: 100%;
  background: #eff6ff;
  color: #2563eb;
}

.crm-phone-visit-contact-empty {
  border-radius: 8px;
  border: 1px dashed #dbe4ee;
  background: #f8fafc;
  padding: 0.85rem;
  text-align: center;
  color: #94a3b8;
  font-size: 0.78rem;
  font-weight: 700;
}

.crm-phone-stats-shell {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  height: 100%;
  min-height: 0;
  overflow: hidden;
  background: #f1f5f9;
  padding: 0.55rem 0.65rem calc(0.35rem + env(safe-area-inset-bottom));
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
}

.crm-phone-stats-shell::-webkit-scrollbar {
  display: none;
}

.crm-phone-stats-card,
.crm-phone-stats-toolbar > *,
.crm-phone-stats-dept-picker {
  border-radius: 8px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #ffffff;
  box-shadow: 0 6px 14px rgba(148, 163, 184, 0.11);
}

.crm-phone-stats-card {
  position: relative;
  padding: 0.68rem;
}

.crm-phone-stats-rank-card {
  position: relative;
  z-index: 20;
  display: flex;
  min-height: 0;
  flex: 1 1 auto;
  flex-direction: column;
  padding-bottom: 0.54rem;
  transition:
    margin-bottom 180ms ease,
    box-shadow 180ms ease,
    transform 180ms ease;
}

.crm-phone-stats-rank-card.is-searching {
  z-index: 80;
  margin-bottom: calc(-7.6rem - env(safe-area-inset-bottom));
  box-shadow: 0 16px 34px rgba(15, 23, 42, 0.18);
}

.crm-phone-stats-calendar-card {
  position: relative;
  z-index: 10;
  flex: 0 0 auto;
  padding: 0.38rem 0.48rem 0.46rem;
  transition:
    opacity 180ms ease,
    transform 180ms ease;
}

.crm-phone-stats-calendar-card.is-rank-searching {
  z-index: 1;
  opacity: 0.42;
  transform: translateY(0.25rem);
  pointer-events: none;
}

.crm-phone-stats-toolbar {
  display: grid;
  grid-template-columns: minmax(6.2rem, 0.9fr) minmax(5.8rem, 0.85fr) minmax(6.6rem, 1fr);
  gap: 0.38rem;
  align-items: stretch;
}

.crm-phone-stats-search {
  display: flex;
  min-width: 0;
  min-height: 2.08rem;
  align-items: center;
  gap: 0.32rem;
  background: #f8fafc;
  padding: 0 0.5rem;
  color: #94a3b8;
}

.crm-phone-stats-search input {
  min-width: 0;
  flex: 1;
  background: transparent;
  color: #0f172a;
  font-size: 0.78rem;
  font-weight: 700;
  outline: none;
}

.crm-phone-stats-dept-filter {
  position: relative;
  min-width: 0;
}

.crm-phone-stats-dept-trigger {
  display: flex;
  min-height: 2.08rem;
  width: 100%;
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  gap: 0.25rem;
  border-radius: 8px;
  background: #f8fafc;
  padding: 0 0.5rem;
  color: #334155;
  font-size: 0.72rem;
  font-weight: 850;
}

.crm-phone-stats-dept-trigger span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-stats-dept-trigger svg {
  flex-shrink: 0;
  color: #64748b;
  transition: transform 160ms ease;
}

.crm-phone-stats-dept-trigger.is-active {
  background: #eff6ff;
  color: #1d4ed8;
}

.crm-phone-stats-dept-trigger.is-active svg {
  color: #2563eb;
}

.crm-phone-stats-date-picker,
.crm-phone-stats-dept-picker {
  position: absolute;
  left: 0.68rem;
  right: 0.68rem;
  top: calc(0.68rem + 2.08rem + 0.38rem);
  z-index: 70;
  display: flex;
  flex-wrap: wrap;
  gap: 0.38rem;
  max-height: min(16rem, 46vh);
  overflow-y: auto;
  border-top: 1px solid #eef2f7;
  border-bottom: 1px solid #e2e8f0;
  background: #ffffff;
  padding: 0.55rem 0.65rem;
  box-shadow: 0 12px 22px rgba(15, 23, 42, 0.12);
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
}

.crm-phone-stats-date-picker {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 0.42rem;
}

.crm-phone-stats-dept-picker::-webkit-scrollbar {
  display: none;
}

.crm-phone-stats-date-column {
  display: grid;
  grid-auto-rows: 1.78rem;
  align-content: start;
  max-height: min(10.8rem, 36vh);
  gap: 0.32rem;
  overflow-y: auto;
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
}

.crm-phone-stats-date-column::-webkit-scrollbar {
  display: none;
}

.crm-phone-stats-date-column button,
.crm-phone-stats-dept-picker button {
  height: 1.78rem;
  min-height: 1.78rem;
  max-width: 100%;
  border-radius: 6px;
  border: 1px solid #dbe4ee;
  background: #ffffff;
  padding: 0.28rem 0.5rem;
  color: #475569;
  font-size: 0.7rem;
  line-height: 1rem;
  font-weight: 800;
}

.crm-phone-stats-date-column button.is-active,
.crm-phone-stats-dept-picker button.is-active {
  border-color: #2563eb;
  background: #2563eb;
  color: #ffffff;
}

.crm-phone-stats-dept-empty {
  width: 100%;
  padding: 0.25rem;
  color: #94a3b8;
  font-size: 0.72rem;
  font-weight: 700;
  text-align: center;
}

.crm-phone-stats-rank-list {
  display: grid;
  grid-auto-rows: 2.42rem;
  align-content: start;
  gap: 0.4rem;
  margin-top: 0.52rem;
  min-height: 0;
  flex: 1 1 auto;
  overflow-y: auto;
  padding-right: 0.08rem;
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
}

.crm-phone-stats-rank-list::-webkit-scrollbar {
  display: none;
}

.crm-phone-stats-rank-row {
  display: grid;
  grid-template-columns: 1.65rem minmax(3.4rem, 0.8fr) minmax(0, 1.2fr) 2.2rem;
  align-items: center;
  gap: 0.45rem;
  height: 2.42rem;
  min-height: 2.42rem;
  border-radius: 7px;
  border: 1px solid #e7edf5;
  background: #ffffff;
  padding: 0.42rem 0.48rem;
  text-align: left;
}

.crm-phone-stats-rank-row.is-selected {
  border-color: rgba(37, 99, 235, 0.32);
  background: #eff6ff;
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.08);
}

.crm-phone-stats-rank-index {
  display: inline-flex;
  height: 1.45rem;
  width: 1.45rem;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  background: #e2e8f0;
  color: #64748b;
  font-size: 0.72rem;
  font-weight: 900;
}

.crm-phone-stats-rank-index.is-top {
  background: #2563eb;
  color: #ffffff;
}

.crm-phone-stats-rank-name,
.crm-phone-stats-rank-dept {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-stats-rank-name {
  color: #0f172a;
  font-size: 0.82rem;
  font-weight: 900;
}

.crm-phone-stats-rank-dept {
  color: #64748b;
  font-size: 0.68rem;
  font-weight: 700;
}

.crm-phone-stats-rank-row strong {
  color: #2563eb;
  font-size: 0.88rem;
  font-weight: 900;
  text-align: right;
}

.crm-phone-stats-empty {
  border-radius: 8px;
  border: 1px dashed #dbe4ee;
  background: #f8fafc;
  padding: 0.85rem;
  text-align: center;
  color: #94a3b8;
  font-size: 0.78rem;
  font-weight: 700;
}

.crm-phone-stats-month-switch {
  display: inline-flex;
  align-items: center;
  gap: 0.28rem;
  background: #eff6ff;
  padding: 0.18rem;
  color: #1d4ed8;
}

.crm-phone-stats-month-switch button {
  display: inline-flex;
  height: 1.75rem;
  width: 1.75rem;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  background: #ffffff;
  color: #2563eb;
}

.crm-phone-stats-month-current {
  min-width: 3.9rem;
  min-height: 1.75rem;
  border-radius: 6px;
  background: #2563eb;
  color: #ffffff;
  font-size: 0.78rem;
  font-weight: 900;
  text-align: center;
}

.crm-phone-stats-month-current.is-open {
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.16);
}

.crm-phone-stats-today {
  min-height: 1.8rem;
  border-radius: 6px;
  background: #eff6ff;
  padding: 0.32rem 0.55rem;
  color: #2563eb;
  font-size: 0.72rem;
  font-weight: 800;
}

.crm-phone-stats-calendar {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 0.18rem;
  margin-top: 0;
}

.crm-phone-stats-weekday {
  padding: 0.05rem 0 0.1rem;
  color: #94a3b8;
  font-size: 0.6rem;
  line-height: 0.85rem;
  font-weight: 800;
  text-align: center;
}

.crm-phone-stats-day {
  position: relative;
  min-height: 2.62rem;
  overflow: hidden;
  border-radius: 6px;
  border: 1px solid #e7edf5;
  background: #ffffff;
  color: #334155;
}

.crm-phone-stats-day.is-empty {
  border-color: transparent;
  background: transparent;
}

.crm-phone-stats-day.is-today {
  border-color: #2563eb;
}

.crm-phone-stats-day.has-visits {
  border-color: rgba(37, 99, 235, 0.24);
  background: #eff6ff;
  color: #1d4ed8;
  box-shadow: inset 0 0 0 1px rgba(37, 99, 235, 0.08);
}

.crm-phone-stats-day-detail {
  position: absolute;
  inset: 0;
  z-index: 1;
  width: 100%;
  border: 0;
  background: transparent;
  color: inherit;
}

.crm-phone-stats-day-detail:disabled {
  cursor: default;
}

.crm-phone-stats-day-date {
  position: absolute;
  left: 0.24rem;
  top: 0.12rem;
  font-size: 0.66rem;
  line-height: 0.85rem;
  font-weight: 800;
}

.crm-phone-stats-day-count {
  position: absolute;
  left: 0.28rem;
  bottom: 0.2rem;
  max-width: calc(100% - 2rem);
  overflow: hidden;
  font-size: 0.78rem;
  line-height: 0.95rem;
  font-weight: 900;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-work-log-day-button {
  position: absolute;
  right: 0.14rem;
  bottom: 0.14rem;
  z-index: 2;
  display: inline-flex;
  min-height: 1.18rem;
  min-width: 1.62rem;
  align-items: center;
  justify-content: center;
  border: 1px solid #dbe4ee;
  border-radius: 4px;
  background: #f8fafc;
  padding: 0 0.14rem;
  color: #64748b;
  font-size: 0.56rem;
  line-height: 1;
  font-weight: 800;
}

.crm-phone-work-log-day-button.is-saved {
  border-color: #bfdbfe;
  background: #dbeafe;
  color: #1d4ed8;
}

.crm-phone-work-log-day-button.is-unread {
  border-color: #fed7aa;
  background: #ffedd5;
  color: #c2410c;
}

.crm-phone-work-log-day-button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.crm-phone-work-log-retry {
  display: block;
  width: 100%;
  margin-top: 0.38rem;
  border-radius: 5px;
  background: #fff7ed;
  padding: 0.28rem 0.4rem;
  color: #c2410c;
  font-size: 0.64rem;
  line-height: 0.9rem;
  text-align: center;
}

.crm-phone-work-log-quick-row {
  display: flex;
  flex: 0 0 auto;
  justify-content: flex-end;
  gap: 0.45rem;
}

.crm-phone-work-log-quick-button {
  display: inline-flex;
  min-height: 2.2rem;
  align-items: center;
  justify-content: center;
  gap: 0.36rem;
  border-radius: 6px;
  background: #2563eb;
  padding: 0.42rem 0.72rem;
  color: #ffffff;
  font-size: 0.75rem;
  line-height: 1rem;
  font-weight: 800;
  box-shadow: 0 8px 18px rgba(37, 99, 235, 0.2);
}

.crm-phone-work-log-quick-button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.crm-phone-work-log-quick-button.is-inbox {
  border: 1px solid #dbe4ee;
  background: #ffffff;
  color: #475569;
  box-shadow: 0 8px 18px rgba(15, 23, 42, 0.08);
}

.crm-phone-work-log-quick-button.is-inbox.has-unread {
  border-color: #fdba74;
  background: #fff7ed;
  color: #c2410c;
}

.crm-phone-work-log-quick-button.is-inbox.has-error {
  border-color: #fda4af;
  background: #fff1f2;
  color: #be123c;
}

.crm-phone-work-log-inbox-sheet {
  border-radius: 12px 12px 0 0;
}

.crm-phone-day-mask {
  background: rgba(15, 23, 42, 0.38);
}

.crm-phone-day-sheet {
  width: 100%;
  max-width: 560px;
  height: 86vh;
  max-height: calc(100vh - 10px);
  margin-inline: auto;
  overflow: hidden;
  border-radius: 14px 14px 0 0;
  border: 1px solid rgba(226, 232, 240, 0.94);
  border-bottom: 0;
  box-shadow: 0 -18px 42px rgba(15, 23, 42, 0.24);
  animation: crmPhoneBottomSheetIn 0.2s ease-out;
}

@supports (height: 100dvh) {
  .crm-phone-day-sheet {
    height: min(86dvh, calc(100dvh - 10px));
    max-height: calc(100dvh - 10px);
  }
}

.crm-phone-day-grip {
  width: 2.15rem;
  height: 0.22rem;
  border-radius: 999px;
  background: #cbd5e1;
}

.crm-phone-day-head {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  border-bottom: 1px solid rgba(226, 232, 240, 0.88);
  background: #ffffff;
  padding: 0.72rem 0.9rem 0.68rem;
}

.crm-phone-day-head p {
  color: #64748b;
  font-size: 0.72rem;
  font-weight: 750;
  line-height: 1rem;
}

.crm-phone-day-head h3 {
  margin-top: 0.08rem;
  overflow: hidden;
  color: #0f172a;
  font-size: 1rem;
  font-weight: 900;
  line-height: 1.25;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-day-close {
  display: inline-flex;
  height: 2rem;
  width: 2rem;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background: #f1f5f9;
  color: #64748b;
}

.crm-phone-day-summary {
  display: grid;
  flex-shrink: 0;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.42rem;
  border-bottom: 1px solid rgba(226, 232, 240, 0.75);
  background: #f8fafc;
  padding: 0.58rem 0.72rem;
}

.crm-phone-day-summary > div {
  min-width: 0;
  border-radius: 7px;
  border: 1px solid rgba(226, 232, 240, 0.9);
  background: #ffffff;
  padding: 0.45rem 0.5rem;
  box-shadow: 0 4px 12px rgba(148, 163, 184, 0.1);
}

.crm-phone-day-summary span {
  display: block;
  color: #64748b;
  font-size: 0.68rem;
  font-weight: 700;
  line-height: 1rem;
}

.crm-phone-day-summary strong {
  display: block;
  color: #1d4ed8;
  font-size: 1rem;
  font-weight: 950;
  line-height: 1.18;
}

.crm-phone-day-purpose-row {
  display: flex;
  flex-shrink: 0;
  gap: 0.35rem;
  overflow-x: auto;
  border-bottom: 1px solid rgba(226, 232, 240, 0.72);
  background: #ffffff;
  padding: 0.5rem 0.72rem;
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
}

.crm-phone-day-purpose-row::-webkit-scrollbar {
  display: none;
}

.crm-phone-day-purpose-row span {
  flex: 0 0 auto;
  border-radius: 999px;
  border: 1px solid #bfdbfe;
  background: #eff6ff;
  padding: 0.22rem 0.52rem;
  color: #1d4ed8;
  font-size: 0.72rem;
  font-weight: 850;
  line-height: 1rem;
}

.crm-phone-day-body {
  background: #f1f5f9;
  padding: 0.62rem 0.62rem 0.8rem;
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
}

.crm-phone-day-body::-webkit-scrollbar {
  display: none;
}

.crm-phone-day-empty {
  display: flex;
  min-height: 9rem;
  align-items: center;
  justify-content: center;
  border-radius: 9px;
  border: 1px dashed #cbd5e1;
  background: #ffffff;
  color: #94a3b8;
  font-size: 0.82rem;
  font-weight: 800;
}

.crm-phone-day-list {
  display: grid;
  gap: 0.55rem;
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

.crm-phone-list-card.is-deleted {
  background: linear-gradient(180deg, #ffffff 0%, #fff7f7 100%);
  box-shadow: 0 4px 10px rgba(185, 28, 28, 0.07);
}

.crm-phone-visit-card-head {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 0.5rem;
  align-items: start;
  margin-bottom: 0.5rem;
}

.crm-phone-visit-card-time {
  min-width: 0;
  overflow: hidden;
  color: #0f172a;
  font-size: 0.92rem;
  line-height: 1.18rem;
  font-weight: 800;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-visit-card-name {
  margin-top: 0.2rem;
  min-width: 0;
  overflow: hidden;
  color: #334155;
  font-size: 0.78rem;
  line-height: 1.05rem;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-visit-card-tags {
  display: flex;
  max-width: 7.4rem;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 0.35rem;
}

.crm-phone-visit-card-tags span {
  display: inline-flex;
  align-items: center;
  border-radius: 3px;
  border: 1px solid rgba(15, 23, 42, 0.72);
  background: #ffffff;
  padding: 0.08rem 0.32rem;
  color: #334155;
  font-size: 0.7rem;
  line-height: 0.95rem;
  font-weight: 600;
  box-shadow: 0 3px 7px rgba(148, 163, 184, 0.14);
}

.crm-phone-visit-card-tags span.is-deleted {
  border-color: rgba(248, 113, 113, 0.55);
  background: #fee2e2;
  color: #b91c1c;
}

.crm-phone-visit-card-meta {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  gap: 0.42rem;
  align-items: center;
  border-bottom: 1px solid rgba(226, 232, 240, 0.82);
  margin-bottom: 0.58rem;
  padding-bottom: 0.52rem;
  color: #334155;
  font-size: 0.72rem;
  line-height: 1rem;
}

.crm-phone-visit-card-meta span,
.crm-phone-visit-card-meta strong,
.crm-phone-visit-card-meta em {
  display: inline-flex;
  max-width: 100%;
  overflow: hidden;
  border-radius: 3px;
  background: #f8fafc;
  padding: 0.08rem 0.34rem;
  font-style: normal;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-card-rows {
  border-top: 1px solid rgba(241, 245, 249, 0.95);
}

.crm-phone-card-row {
  display: grid;
  grid-template-columns: minmax(5.2rem, 34%) minmax(0, 1fr);
  gap: 0.42rem;
  align-items: center;
  border-bottom: 0;
  padding: 0.17rem 0;
  color: #1f2937;
  font-size: 0.72rem;
  line-height: 1rem;
}

.crm-phone-card-row:last-child {
  border-bottom: 0;
}

.crm-phone-card-row span {
  min-width: 0;
  overflow: hidden;
  color: #475569;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-card-row strong {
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

.crm-phone-bottom-primary-button {
  display: inline-flex;
  min-height: 2.55rem;
  align-items: center;
  justify-content: center;
  gap: 0.35rem;
  border-radius: 9px;
  background: #2563eb;
  padding: 0.6rem 0.9rem;
  font-size: 0.88rem;
  line-height: 1rem;
  font-weight: 700;
  color: #ffffff;
  box-shadow: 0 10px 22px rgba(37, 99, 235, 0.22);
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
