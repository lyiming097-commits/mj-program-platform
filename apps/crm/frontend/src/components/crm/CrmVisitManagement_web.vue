<script setup>
import { employeeSearchFields, matchesEmployeeSearch, filterEmployeeOptions } from './employee-search.js';
import { expandVisitParticipants, groupDailyCustomerVisits, uniqueDailyCustomerVisits, visitPersonDepartments, visitPersonMatches } from './visit-counting_web.js';
import { excludedVisitSummaryUserIds } from './attendance-groups_web.js';
import { logState } from './worklog-workbench_web.js';
import { attendanceClockSpanText } from './attendance-clock-span_web.js';
import { attendanceCheckinCity, firstOnDutyCheckin } from './calendar-checkin-city_web.js';
import { calendarYearWeek, currentMonthCalendarWeek, monthCalendarMonths, monthCalendarWeeks, monthVisitRange, weeklyVisitTarget } from './month-calendar_web.js';
import { regionDirectory, regionOptions, matchesRegion, useRegionDirectory } from './region-directory.js';
useRegionDirectory();
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { ref, computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, reactive, watch } from 'vue';
import VChart from 'vue-echarts';
import { use } from 'echarts/core';
import { LineChart as ELineChart, PieChart } from 'echarts/charts';
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import {
  Search, X, ChevronLeft, ChevronRight, CalendarDays, Plus, Pencil,
  Trash2, RotateCcw, Navigation, Camera, Check, Save, ChevronDown,
  Info, Clock3, MessageSquare,
} from '@lucide/vue';
import {
  salespeople, customers, visitPurposes,
  customerContacts,
} from './mock-data_web.js';
import CrmVisitTable from './CrmVisitLocalVisitTable_web.vue';
import CrmVisitDetailDrawer from './CrmVisitDetailDrawer_web.vue';
import CrmWorkLogDrawer from './CrmWorkLogDrawer_web.vue';
import CrmVisitWeekCommentButton from './CrmVisitWeekCommentButton_web.vue';
import CrmVisitQualityPanel from './CrmVisitQualityPanel_web.vue';
import CrmWorkLogCommentHistory from './CrmWorkLogCommentHistory_web.vue';
import CrmLogCommentDialog from './CrmLogCommentDialog_web.vue';
import { loadVisitWeekSummary } from './visit-week-comments_web.js';
import { workLogAccess } from './worklog-permissions_web.js';
import { keepKeyboardHighlightVisible, resetKeyboardMenuScroll } from './keyboard-scroll_web.js';
import { createAttendanceGroupTemplate, deleteAttendanceGroupTemplate, loadAttendanceGroupSettings, loadAttendanceGroupTemplates, loadCrmEmployeeDirectory, loadCustomer, loadCustomerContacts, loadUserTodayVisitAttendanceSyncStatus, loadVisitAttendance, loadVisitAttendanceAbnormal, loadVisitAttendanceAbnormalSummary, loadVisitNonWorkdays, loadVisits, loadVisitStats, loadWorkLogMonthSummary, saveAttendanceGroupSettings, saveCustomerContacts, saveVisitAttendanceAbnormalRemark, setDefaultAttendanceGroupTemplate, syncUserTodayVisitAttendance, updateAttendanceGroupTemplate } from './crm-api_web.js';
import { createDepartmentOrderMap, departmentOrderValue, sortDepartmentNamesByOrder, sortDepartmentsByOrder } from './department-order_web.js';
import { loadVisitNonWorkdaysBatch, loadVisitSalesProgress, loadWorkLogCommentCalendar } from './crm-api_web.js';
import { API_BASE_URL } from '@/config';
import { LOGIN_SESSION_CHANGE_EVENT, loadLoginSession } from '@/session';
import { GLOBAL_FILTER_DISMISS_EVENT } from '@/router-lite';
import {
  visitList,
  deletedVisitIds as deletedIds,
  setVisits,
  updateVisit as handleUpdate,
  deleteVisit as handleDelete,
  restoreVisit as handleRestore,
} from './visit-state_web.js';

const CrmCustomerManagement = defineAsyncComponent(() => import('./CrmCustomerManagement_web.vue'));
const CrmAttendanceSettings = defineAsyncComponent(() => import('./CrmAttendanceSettings_web.vue'));
const attendanceManagementRef = ref(null);
const visitQualityRef = ref(null);
const visitCalendarLayout = ref(null);
const visitRankingPanel = ref(null);
const visitRankingWidth = ref(null);
let visitPanelDrag = null;

function setVisitRankingWidth(width) {
  if (!visitCalendarLayout.value) return;
  const maximum = Math.max(240, visitCalendarLayout.value.clientWidth - 330);
  visitRankingWidth.value = Math.round(Math.max(240, Math.min(maximum, width)));
}
function startVisitPanelDrag(event) {
  if (event.button !== 0 || !visitRankingPanel.value) return;
  visitPanelDrag = { pointerId: event.pointerId, x: event.clientX, width: visitRankingPanel.value.getBoundingClientRect().width };
  event.currentTarget.focus({ preventScroll: true });
  event.currentTarget.setPointerCapture(event.pointerId);
}
function moveVisitPanelDrag(event) {
  if (visitPanelDrag?.pointerId !== event.pointerId) return;
  setVisitRankingWidth(visitPanelDrag.width + event.clientX - visitPanelDrag.x);
}
function endVisitPanelDrag(event) {
  if (visitPanelDrag?.pointerId !== event.pointerId) return;
  if (event.type === 'pointerup') moveVisitPanelDrag(event);
  visitPanelDrag = null;
}
function visitPanelResizeKeys(event) {
  if (event.key === 'Home') {
    event.preventDefault();
    visitRankingWidth.value = null;
  } else if (['ArrowLeft', 'ArrowRight'].includes(event.key)) {
    event.preventDefault();
    setVisitRankingWidth(visitRankingPanel.value.getBoundingClientRect().width + (event.key === 'ArrowRight' ? 20 : -20));
  }
}
// The weekly explanation records remain available, but this ranking entry is hidden.
const showRankingWeekComments = false;
const CrmVisitWeekComments = defineAsyncComponent(() => import('./CrmVisitWeekComments_web.vue'));
const weekCommentsRef = ref(null);
const weekCommentTarget = ref(null);
const weekCommentSummaries = ref({});
const weekCommentsLoading = ref(false), weekCommentsError = ref('');
let weekSummarySerial = 0;

use([ELineChart, PieChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer]);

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
const customerDetailComponentRef = ref(null);
const visitCustomerOpenFailure = ref(null);
const crmLoading = ref(false);
const crmError = ref('');
const crmEmployees = ref([]);
const crmDirectoryLoading = ref(false);
const crmDepartmentScope = ref([]);
const crmEnabledDepartmentOrder = ref([]);
const visitStatsList = ref([]);
const effectiveVisitStatsList = computed(() => uniqueDailyCustomerVisits(expandVisitParticipants(visitStatsList.value.filter(isVisibleVisitStat), visitDepartmentEmployees.value)
  .filter(visit => !isExcludedVisitSummaryPerson({ userId: visit.visitorUserId || visit.visitorId }))));
const visitStatsEmployees = ref([]);
const visitDepartmentEmployees = computed(() => [...new Map(
  [...visitStatsEmployees.value, ...crmEmployees.value].map(person => [person.userId || person.id, person]),
).values()]);
const visitStatsScope = ref('');
const visitStatsLoading = ref(false);
const visitStatsError = ref('');
const fullVisitListLoaded = ref(false);
const calendarDayDetailRows = ref([]);
const calendarDayDetailCache = new Map();
const calendarDayDetailInFlight = new Map();
let fullVisitListPromise = null;
let visitStatsLoadRequestKey = '';
const visitStatsInFlight = new Map();
const attendanceOnlyMode = computed(() => props.crmPermission?.permission === 'attendance' || Boolean(props.crmPermission?.attendanceOnly));
const canEditVisitRecords = computed(() => !attendanceOnlyMode.value);
const canEditAttendanceSettings = computed(() => Boolean(props.crmPermission?.canManageCrm));
const effectiveCrmPermission = computed(() => ({
  ...(session.value || {}),
  ...(props.crmPermission || {}),
}));
const canUseWorkLogs = computed(() => workLogAccess(effectiveCrmPermission.value).canView);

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
let todayAttendanceSyncTicker = null;
const todayAttendanceSyncStatus = ref('');
const todayAttendanceSyncTriggeredAt = ref('');
const todayAttendanceSyncCooldownSeconds = ref(60);
const todayAttendanceSyncNow = ref(Date.now());
const userTodayAttendanceSyncPromises = new Map();
const userTodayAttendancePollTimers = new Set();
let userTodayAttendanceSyncRequestKey = '';

const todayAttendanceSyncElapsedSeconds = computed(() => {
  const triggeredAt = Date.parse(todayAttendanceSyncTriggeredAt.value || '');
  if (!Number.isFinite(triggeredAt)) return 0;
  return Math.max(0, Math.floor((todayAttendanceSyncNow.value - triggeredAt) / 1000));
});

const todayAttendanceSyncRemainingSeconds = computed(() => (
  Math.max(0, todayAttendanceSyncCooldownSeconds.value - todayAttendanceSyncElapsedSeconds.value)
));

const todayAttendanceSyncDisplayText = computed(() => {
  if (!todayAttendanceSyncTriggeredAt.value) return '上次同步--';
  return `上次同步${formatSyncClock(todayAttendanceSyncTriggeredAt.value)}`;
});

function calendarVisitStatsParams() {
  if (visitYearMode.value) return { year: currentVisitYear.value };
  return {
    year: String(ovYear.value),
    month: String(ovMonth.value + 1),
    calendarMonths: calendarVisibleMonths.value,
  };
}

function visitStatsScopeKey(params = {}) {
  if (params.calendarMonths) return `calendar:${params.year}-${params.month}:${params.calendarMonths.join(',')}`;
  const year = String(params.year || '').trim();
  const month = String(params.month || '').trim();
  if (year && month) return `month:${year}-${month.padStart(2, '0')}`;
  return year ? `year:${year}` : 'all';
}

async function loadVisitStatsData(params = {}) {
  const scopeKey = visitStatsScopeKey(params);
  visitStatsLoadRequestKey = scopeKey;
  visitStatsLoading.value = true;
  visitStatsError.value = '';
  if (!visitStatsInFlight.has(scopeKey)) {
    visitStatsInFlight.set(
      scopeKey,
      (params.calendarMonths
        ? Promise.all(params.calendarMonths.map(monthValue => {
          const [year, month] = monthValue.split('-');
          return loadVisitStats({ year, month });
        })).then(results => ({
          items: results.flatMap(result => result.items || []),
          visitStatsEmployees: results[params.calendarMonths.indexOf(`${params.year}-${String(params.month).padStart(2, '0')}`)]?.visitStatsEmployees || [],
        }))
        : loadVisitStats(params)).finally(() => {
        visitStatsInFlight.delete(scopeKey);
      }),
    );
  }
  try {
    const statsData = await visitStatsInFlight.get(scopeKey);
    if (visitStatsLoadRequestKey !== scopeKey) return;
    visitStatsList.value = Array.isArray(statsData.items) ? [...statsData.items] : [];
    visitStatsEmployees.value = Array.isArray(statsData.visitStatsEmployees)
      ? statsData.visitStatsEmployees.map(normalizeCrmEmployee).filter(employee => employee.userId && employee.name)
      : [];
    visitStatsScope.value = scopeKey;
  } catch (error) {
    if (visitStatsLoadRequestKey === scopeKey) visitStatsError.value = error?.message || '拜访统计加载失败';
    throw error;
  } finally {
    if (visitStatsLoadRequestKey === scopeKey) visitStatsLoading.value = false;
  }
}

async function loadCrmData() {
  crmLoading.value = true;
  crmError.value = '';
  try {
    const statsParams = props.subPage === 'crm-visit-calendar' || props.subPage === 'crm-visit-stats'
      ? calendarVisitStatsParams()
      : {};
    await loadVisitStatsData(statsParams);
  } catch (error) {
    crmError.value = error?.message || 'CRM 数据加载失败';
  } finally {
    crmLoading.value = false;
  }
}

onMounted(loadCrmData);

async function ensureFullVisitListLoaded() {
  if (fullVisitListLoaded.value) return;
  if (fullVisitListPromise) {
    await fullVisitListPromise;
    return;
  }
  try {
    fullVisitListPromise = loadVisits();
    const visits = await fullVisitListPromise;
    setVisits(visits);
    fullVisitListLoaded.value = true;
  } catch (error) {
    crmError.value = error?.message || '拜访记录加载失败';
  } finally {
    fullVisitListPromise = null;
  }
}

function clearCalendarNonWorkdaysCacheForUser(visitorUserId) {
  const userKey = String(visitorUserId || '').trim();
  if (!userKey) return;
  [...calendarNonWorkdaysCache.keys()].forEach(key => {
    if (key.startsWith(`${userKey}:`)) calendarNonWorkdaysCache.delete(key);
  });
  [...calendarNonWorkdaysInFlight.keys()].forEach(key => {
    if (key.startsWith(`${userKey}:`)) calendarNonWorkdaysInFlight.delete(key);
  });
  [calendarCityAttendanceCache, calendarCityAttendanceInFlight].forEach(cache => {
    // This path follows today's DingTalk sync; historical city records stay cached.
    [...cache.keys()].forEach(key => { if (key.startsWith(`${userKey}:${beijingDateText()}:`)) cache.delete(key); });
  });
  [...rankingWorkdays.keys()].forEach(key => {
    if (key.startsWith(`${userKey}:`)) rankingWorkdays.delete(key);
  });
  queueRankingWorkdaysLoad();
}

async function refreshSelectedPersonAttendanceAfterSync(visitorUserId) {
  const selectedUserId = String(selectedPerson.value?.userId || selectedPerson.value?.id || '').trim();
  if (String(visitorUserId || '').trim() !== selectedUserId) return;
  clearCalendarNonWorkdaysCacheForUser(visitorUserId);
  queueCalendarNonWorkdaysLoad();
  const context = workLogTarget.value;
  if (context?.employeeUserId === selectedUserId && context.workDate === calendarToday.value) {
    const key = dayDetailCacheKey(context.employeeUserId, context.workDate);
    if (drawerDay.value?.key === key) await loadDrawerAttendance({ ...context, key });
  }
}

function clearUserTodayAttendancePollTimers() {
  userTodayAttendancePollTimers.forEach(timer => window.clearTimeout(timer));
  userTodayAttendancePollTimers.clear();
}

function scheduleSelectedPersonAttendanceStatusPoll(visitorUserId, requestKey, attempt = 1) {
  const userId = String(visitorUserId || '').trim();
  if (!userId) return;
  const timer = window.setTimeout(() => {
    userTodayAttendancePollTimers.delete(timer);
    pollSelectedPersonAttendanceSyncStatus(userId, requestKey, attempt);
  }, Math.min(6000, 1200 + attempt * 800));
  userTodayAttendancePollTimers.add(timer);
}

async function pollSelectedPersonAttendanceSyncStatus(visitorUserId, requestKey, attempt = 1) {
  const userId = String(visitorUserId || '').trim();
  if (!userId || userTodayAttendanceSyncRequestKey !== requestKey) return;
  try {
    const data = await loadUserTodayVisitAttendanceSyncStatus(userId);
    if (userTodayAttendanceSyncRequestKey !== requestKey) return;
    applyTodayAttendanceSyncState(data || {});
    const status = String(data?.status || '').trim();
    if (['synced', 'throttled', 'failed'].includes(status)) {
      await refreshSelectedPersonAttendanceAfterSync(userId);
      return;
    }
    if (['queued', 'running'].includes(status) && attempt < 8) {
      scheduleSelectedPersonAttendanceStatusPoll(userId, requestKey, attempt + 1);
    }
  } catch {
    if (userTodayAttendanceSyncRequestKey === requestKey) {
      todayAttendanceSyncStatus.value = 'failed';
    }
  }
}

function formatSyncClock(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '--';
  return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
}

function applyTodayAttendanceSyncState(data = {}) {
  todayAttendanceSyncStatus.value = String(data.status || '').trim();
  const triggeredAt = String(data.triggeredAt || '').trim();
  if (triggeredAt) {
    todayAttendanceSyncTriggeredAt.value = triggeredAt;
    todayAttendanceSyncNow.value = Date.now();
  }
  if (!triggeredAt && data.status === 'idle' && !todayAttendanceSyncTriggeredAt.value) {
    todayAttendanceSyncStatus.value = 'idle';
  }
  const cooldownSeconds = Number(data.cooldownSeconds);
  if (Number.isFinite(cooldownSeconds) && cooldownSeconds > 0) {
    todayAttendanceSyncCooldownSeconds.value = Math.max(60, Math.floor(cooldownSeconds));
  }
}

async function runSelectedUserTodayAttendanceSync(visitorUserId) {
  const userId = String(visitorUserId || '').trim();
  if (!userId || !canViewSelectedPersonAttendance()) return;
  const requestKey = `${userId}:${new Date().toISOString().slice(0, 10)}`;
  userTodayAttendanceSyncRequestKey = requestKey;
  if (userTodayAttendanceSyncPromises.has(userId)) {
    await userTodayAttendanceSyncPromises.get(userId);
    return;
  }
  todayAttendanceSyncStatus.value = 'running';
  const promise = syncUserTodayVisitAttendance(userId)
    .then(async data => {
      if (userTodayAttendanceSyncRequestKey !== requestKey) return;
      applyTodayAttendanceSyncState(data || {});
      if (['synced', 'throttled'].includes(data?.status)) {
        await refreshSelectedPersonAttendanceAfterSync(userId);
      } else if (['queued', 'running'].includes(data?.status)) {
        scheduleSelectedPersonAttendanceStatusPoll(userId, requestKey);
      }
    })
    .catch(() => {
      if (userTodayAttendanceSyncRequestKey !== requestKey) return;
      todayAttendanceSyncStatus.value = 'failed';
    })
    .finally(() => {
      userTodayAttendanceSyncPromises.delete(userId);
    });
  userTodayAttendanceSyncPromises.set(userId, promise);
  await promise;
}

async function loadSelectedUserTodayAttendanceSyncStatus(visitorUserId) {
  const userId = String(visitorUserId || '').trim();
  if (!userId || !canViewSelectedPersonAttendance()) return;
  const requestKey = `${userId}:status`;
  userTodayAttendanceSyncRequestKey = requestKey;
  todayAttendanceSyncStatus.value = 'loading';
  try {
    const data = await loadUserTodayVisitAttendanceSyncStatus(userId);
    if (userTodayAttendanceSyncRequestKey !== requestKey) return;
    applyTodayAttendanceSyncState(data || {});
    const status = String(data?.status || '').trim();
    if (['queued', 'running'].includes(status)) {
      scheduleSelectedPersonAttendanceStatusPoll(userId, requestKey);
    }
  } catch {
    if (userTodayAttendanceSyncRequestKey === requestKey) {
      todayAttendanceSyncStatus.value = 'failed';
    }
  }
}

onMounted(() => {
  todayAttendanceSyncTicker = window.setInterval(() => {
    todayAttendanceSyncNow.value = Date.now();
    const selectedUserId = String(selectedPerson.value?.userId || selectedPerson.value?.id || '').trim();
    if (todayAttendanceSyncStatus.value === 'running' && todayAttendanceSyncRemainingSeconds.value <= 0
      && !userTodayAttendanceSyncPromises.has(selectedUserId)) {
      todayAttendanceSyncStatus.value = '';
    }
  }, 1000);
});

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
    ...employeeSearchFields(item),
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

function isUnassignedDepartmentNames(departmentNames = []) {
  const normalizedDepartments = [...new Set((Array.isArray(departmentNames) ? departmentNames : [])
    .map(dept => String(dept || '').trim())
    .filter(Boolean))];
  return !normalizedDepartments.some(dept => rankNormalDepartmentSet.value.has(dept));
}

async function loadCrmDirectory() {
  crmDirectoryLoading.value = true;
  try {
    const data = await loadCrmEmployeeDirectory();
    crmEmployees.value = (data.items || []).map(normalizeCrmEmployee).filter(employee => employee.userId && employee.name);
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

const activeSalespeople = computed(() => (
  crmEmployees.value.length ? crmEmployees.value : salespeople
));
const crmEnabledSalespeople = computed(() => sortPeopleByDepartmentOrder(
  crmEmployees.value.length
    ? activeSalespeople.value.filter(employee => filterDepartmentsByCrmScope(employee.departments || [{ id: employee.group, name: employee.group }]).length)
    : activeSalespeople.value
));
const visitRecordSalespeople = computed(() => {
  const byName = new Map();
  crmEnabledSalespeople.value.forEach(employee => {
    const name = String(employee.name || employee.rawName || '').trim();
    if (!name || byName.has(name)) return;
    byName.set(name, employee);
  });
  visitList.value.forEach(visit => {
    const name = String(visit.visitor || '').trim();
    if (!name || byName.has(name)) return;
    const userId = String(visit.visitorUserId || visit.visitorId || name).trim();
    const visitDepartments = Array.isArray(visit.departments) ? visit.departments : [];
    const departments = visitDepartments
      .map((department, index) => ({
        id: String(department?.deptId ?? department?.id ?? visit.deptId ?? visit.departmentId ?? index).trim(),
        name: String(department?.name ?? department?.deptName ?? department?.department ?? '').trim(),
      }))
      .filter(department => department.name);
    const fallbackDepartmentName = String(visit.dept || visit.department || '').trim();
    byName.set(name, {
      ...employeeSearchFields(visit.visitorSearch || {}),
      id: userId || name,
      userId,
      name,
      rawName: name,
      group: departments[0]?.name || fallbackDepartmentName || '未分配部门',
      departments: departments.length ? departments : (fallbackDepartmentName ? [{ id: fallbackDepartmentName, name: fallbackDepartmentName }] : []),
      avatarUrl: '',
    });
  });
  return [...byName.values()];
});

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

function employeeDepartmentsByName(name) {
  const employee = findEmployeeByName(name);
  if (!employee) return [];
  return filterDepartmentsByCrmScope(employee.departments?.length ? employee.departments : [{ id: employee.group, name: employee.group }]);
}

function primaryDepartmentNameForVisitor(name) {
  return employeeDepartmentsByName(name)[0]?.name || findEmployeeByName(name)?.group || '';
}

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

function shouldIgnoreContactRowSelection(event) {
  return Boolean(event.target?.closest?.('button,input,textarea,select,[data-contact-action]'));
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
const calendarToday = computed(() => beijingDateText(new Date(todayAttendanceSyncNow.value)));
const now = new Date(`${calendarToday.value}T12:00:00`);
const ovYear = ref(now.getFullYear());
const ovMonth = ref(now.getMonth()); // 0-indexed
const visitYearMode = ref(false);
const currentVisitYear = computed(() => calendarToday.value.slice(0, 4));
const visitYearReady = computed(() => visitStatsScope.value === `year:${currentVisitYear.value}` && !visitStatsLoading.value && !visitStatsError.value);
const currentMonthSelected = computed(() => !visitYearMode.value && calendarMonthValue() === calendarToday.value.slice(0, 7));

const weekdayLabels = ['一', '二', '三', '四', '五', '六', '日'];
const dingtalkRestDays = ref(new Set());
const attendanceAbnormalDays = ref(new Set());
const attendanceAbnormalInfoByDate = ref(new Map());
const calendarAttendanceBubbles = ref(new Map());
const calendarLeaveBubbles = ref(new Map());
const dingtalkRestDaysLoading = ref(false);
const dingtalkRestDaysError = ref('');
let dingtalkRestDaysRequestKey = '';
let dingtalkRestDaysLoadQueued = false;
let dingtalkRestDaysPrefetchTimer = null;
const calendarNonWorkdaysCache = new Map();
const calendarNonWorkdaysInFlight = new Map();
const rankingWorkdays = reactive(new Map());
let rankingWorkdayQueue = [], rankingWorkdayRequests = 0, rankingWorkdaysDisposed = false;
let rankingWorkdayRetryTimer = null;

const selectedPerson = ref(null);
let rankPersonSelectionIsManual = false;
const workLogDrawerRef = ref(null);
const workLogTarget = ref(null);
const workLogReturnFocus = ref(null);
const workLogMonthItems = ref([]);
const workLogMonthLoading = ref(false);
const workLogMonthError = ref('');
const workLogMonthDataKey = ref('');
let workLogMonthRequestSerial = 0;
const rankSearch = ref('');
const rankSearchFocused = ref(false);
const calendarSelectedWeek = ref(currentMonthCalendarWeek(ovYear.value, ovMonth.value, now));
const calendarWeekCells = computed(() => monthCalendarWeeks(ovYear.value, ovMonth.value));
const calendarWeeks = computed(() => calendarWeekCells.value.map(week => week.map(cell => cell.date)));
const calendarWeekDetails = computed(() => calendarWeekCells.value.map(week => {
  const { year, week: number } = calendarYearWeek(week[0].date);
  const started = week.find(cell => cell.inMonth).date <= calendarToday.value;
  return {
    label: `第${number}周`,
    title: started ? `${year}年第${number}周 · ${week[0].date} 至 ${week[6].date}` : '该周尚未开始',
    started,
    current: week.some(cell => isTodayCalendarDay(cell.date)),
  };
}));
const calendarVisibleMonths = computed(() => monthCalendarMonths(ovYear.value, ovMonth.value));
const UNASSIGNED_DEPARTMENT_LABEL = '未分配部门';
const selectedGroups = ref([]);
const rankDeptPickerOpen = ref(false);
const rankDatePickerOpen = ref(false);
const rankDepartmentsInitialized = ref(false);
const attendanceSettingsRows = ref([]);
const attendanceTargetsMonth = ref(''), attendanceTargetsError = ref('');
const excludedVisitSummaryUsers = computed(() => excludedVisitSummaryUserIds(attendanceSettingsRows.value));

function isExcludedVisitSummaryPerson(person) {
  if (!['crm-visit-calendar', 'crm-visit-stats', 'crm-visit-view'].includes(props.subPage)) return false;
  return excludedVisitSummaryUsers.value.has(String(person?.userId || person?.id || '').trim());
}

const attendanceRequiredVisitCountByUserId = computed(() => {
  const result = new Map();
  attendanceSettingsRows.value.forEach(row => {
    const userId = String(row?.userId || '').trim();
    if (!userId) return;
    const value = Math.max(0, Number.parseInt(row.requiredVisitCount, 10) || 0);
    result.set(userId, Math.max(Number(result.get(userId) || 0), value));
  });
  return result;
});

const noAttendanceUserIds = computed(() => {
  const byUser = new Map();
  attendanceSettingsRows.value.forEach(row => {
    const userId = String(row?.userId || '').trim();
    if (!userId) return;
    byUser.set(userId, (byUser.get(userId) ?? true) && row.noAttendance === true);
  });
  return new Set([...byUser].filter(([, exempt]) => exempt).map(([userId]) => userId));
});

function isNoAttendancePerson(person) {
  return noAttendanceUserIds.value.has(String(person?.userId || person?.id || '').trim());
}

function requiredVisitCountForPerson(person) {
  const userId = String(person?.userId || person?.id || '').trim();
  if (!userId) return 0;
  return Number(attendanceRequiredVisitCountByUserId.value.get(userId) || 0);
}

function visitTargetStatus(total, target) {
  if (target == null) return 'pending';
  const visitCount = Number(total || 0);
  const requiredCount = Number(target);
  if (visitCount > requiredCount) return 'exceeded';
  return visitCount >= requiredCount ? 'complete' : 'incomplete';
}

function visitTargetStatusText(status) {
  if (status === 'exceeded') return '超额完成';
  if (status === 'complete') return '已完成';
  if (status === 'incomplete') return '未完成';
  return '';
}

function visitTargetStatusClass(status) {
  if (status === 'complete' || status === 'exceeded') return 'border-emerald-600 bg-emerald-600 text-white';
  if (status === 'incomplete') return 'border-amber-400 bg-transparent';
  return 'invisible';
}

function changeOvMonth(delta) {
  let m = ovMonth.value + delta;
  let y = ovYear.value;
  if (m < 0) { m = 11; y--; }
  if (m > 11) { m = 0; y++; }
  ovYear.value = y; ovMonth.value = m;
  queueCalendarNonWorkdaysLoad();
}

function toggleVisitYear() {
  visitYearMode.value = !visitYearMode.value;
  rankDatePickerOpen.value = false;
  rankDeptPickerOpen.value = false;
  hideTooltip();
  if (!visitYearMode.value) queueCalendarNonWorkdaysLoad();
}

async function showCurrentVisitPeriod(week) {
  const [year, month] = calendarToday.value.split('-').map(Number);
  visitYearMode.value = false;
  ovYear.value = year;
  ovMonth.value = month - 1;
  rankDatePickerOpen.value = false;
  rankDeptPickerOpen.value = false;
  await nextTick();
  selectCalendarWeek(week ? calendarWeekDetails.value.findIndex(row => row.current) + 1 : 0);
  queueCalendarNonWorkdaysLoad();
}

function isOverviewMonthVisit(visit) {
  if (deletedIds.has(visit.id)) return false;
  const value = String(visit.startTime || '').trim();
  return value.startsWith(`${ovYear.value}-${String(ovMonth.value + 1).padStart(2, '0')}`);
}

function departmentNamesForVisit(visit) {
  return visitPersonDepartments(visit, visitDepartmentEmployees.value).map(department => department.name);
}

function visitBelongsToDepartment(visit, departmentName) {
  return departmentNamesForVisit(visit).includes(departmentName);
}

function departmentNamesForPerson(person) {
  return visitPersonDepartments(person, visitDepartmentEmployees.value).map(department => department.name);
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

function rankDepartmentDisplayText(person) {
  const names = departmentNamesForPerson(person).filter(name => name !== UNASSIGNED_DEPARTMENT_LABEL);
  return [...new Set(names)].join(' / ') || '-';
}

const rankMonthLabel = computed(() => `${ovYear.value}.${String(ovMonth.value + 1).padStart(2, '0')}`);
const rankMonthVisits = computed(() => effectiveVisitStatsList.value.filter(visit => isOverviewMonthVisit(visit) && visitDateValue(visit) <= calendarToday.value));
const rankPeriod = computed(() => monthVisitRange(ovYear.value, ovMonth.value, calendarSelectedWeek.value));
const weekCommentPeriod = computed(() => {
  if (!showRankingWeekComments || visitYearMode.value) return null;
  const cells = calendarWeekCells.value[calendarSelectedWeek.value - 1];
  if (!cells || !calendarWeekDetails.value[calendarSelectedWeek.value - 1]?.started
    || !['crm-visit-calendar', 'crm-visit-stats'].includes(props.subPage)) return null;
  return { month: calendarMonthValue(), weekStart: cells[0].date };
});
async function reloadWeekCommentSummaries() {
  const serial = ++weekSummarySerial;
  const period = weekCommentPeriod.value;
  weekCommentsError.value = '';
  weekCommentsLoading.value = Boolean(period);
  if (!period) { weekCommentSummaries.value = {}; return; }
  try {
    const data = await loadVisitWeekSummary(period);
    if (serial !== weekSummarySerial) return;
    weekCommentSummaries.value = Object.fromEntries((data.items || []).map(item => [item.employeeUserId, item]));
  } catch (error) {
    if (serial === weekSummarySerial) weekCommentsError.value = error.message || '周说明读取失败，点击重试';
  } finally { if (serial === weekSummarySerial) weekCommentsLoading.value = false; }
}
watch([weekCommentPeriod, () => session.value.userId], () => {
  weekCommentSummaries.value = {};
  weekCommentTarget.value = null;
  reloadWeekCommentSummaries();
}, { immediate: true });
function openWeekComments(person) {
  if (!weekCommentPeriod.value) return;
  weekCommentTarget.value = { ...weekCommentPeriod.value, employeeUserId: String(person.userId || person.id),
    name: person.name, weekLabel: calendarWeekDetails.value[calendarSelectedWeek.value - 1].label,
    start: rankPeriod.value.start, end: rankPeriod.value.end, total: person.total,
    requiredVisitCount: person.noAttendance ? 0 : person.requiredVisitCount };
}
let weekSummaryTicker;
function refreshVisibleWeekSummary() {
  if (document.visibilityState === 'visible' && weekCommentPeriod.value && !weekCommentsLoading.value) reloadWeekCommentSummaries();
}
onMounted(() => {
  if (!showRankingWeekComments) return;
  weekSummaryTicker = window.setInterval(refreshVisibleWeekSummary, 60000);
  window.addEventListener('focus', refreshVisibleWeekSummary);
});
onBeforeUnmount(() => {
  weekSummarySerial += 1;
  window.clearInterval(weekSummaryTicker);
  window.removeEventListener('focus', refreshVisibleWeekSummary);
});
const rankPeriodVisits = computed(() => {
  if (visitYearMode.value) {
    if (!visitYearReady.value) return [];
    return effectiveVisitStatsList.value.filter(visit => {
      const date = visitDateValue(visit);
      return date.startsWith(`${currentVisitYear.value}-`) && date <= calendarToday.value;
    });
  }
  if (!calendarSelectedWeek.value) return rankMonthVisits.value;
  return rankMonthVisits.value.filter(visit => {
    const date = String(visit.startTime || '').slice(0, 10);
    return date >= rankPeriod.value.start && date <= rankPeriod.value.end;
  });
});
const realCalendarVisits = computed(() => visitList.value.filter(visit => (
  !visit?.statsOnly
  && visit?.canOpenDetail !== false
  && isVisibleVisitStat(visit)
)));
const statsPeople = computed(() => {
  const byName = new Map();
  visitStatsEmployees.value.forEach(employee => {
    const name = String(employee.name || employee.rawName || '').trim();
    if (!name || byName.has(name)) return;
    byName.set(name, employee);
  });
  visitStatsList.value.forEach(visit => {
    const name = String(visit.visitor || '').trim();
    if (!name || byName.has(name)) return;
    const employee = findEmployeeByName(name);
    const departments = departmentNamesForVisit(visit).map((departmentName, index) => ({
      id: String(visit.deptId || visit.departmentId || departmentName || index),
      name: departmentName,
    })).filter(department => department.name);
    const displayDepartments = departments.length
      ? departments
      : [{ id: UNASSIGNED_DEPARTMENT_LABEL, name: UNASSIGNED_DEPARTMENT_LABEL }];
    byName.set(name, {
      ...employeeSearchFields(employee || visit.visitorSearch || {}),
      id: employee?.id || employee?.userId || name,
      userId: employee?.userId || String(visit.visitorUserId || ''),
      name,
      rawName: employee?.rawName || name,
      group: displayDepartments[0]?.name || visit.dept || visit.department || employee?.group || '',
      departments: employee?.departments?.length ? employee.departments : displayDepartments,
      avatarUrl: employee?.avatarUrl || '',
    });
  });
  return sortPeopleByDepartmentOrder([...byName.values()].filter(person => !isExcludedVisitSummaryPerson(person)));
});
const rankAvailableDepartments = computed(() => {
  const names = [...new Set([
    ...allEnabledCrmDepartmentNames.value,
    ...visitStatsList.value.flatMap(visit => departmentNamesForVisit(visit)),
  ].map(name => String(name || '').trim()).filter(Boolean))];
  const normalDepartments = names.filter(name => name !== UNASSIGNED_DEPARTMENT_LABEL);
  return [...normalDepartments, UNASSIGNED_DEPARTMENT_LABEL];
});
const rankNormalDepartments = computed(() => (
  rankAvailableDepartments.value.filter(dept => dept !== UNASSIGNED_DEPARTMENT_LABEL)
));
const rankHasUnassignedDepartment = computed(() => (
  rankAvailableDepartments.value.includes(UNASSIGNED_DEPARTMENT_LABEL)
));
const rankUnassignedSelected = computed(() => selectedGroups.value.includes(UNASSIGNED_DEPARTMENT_LABEL));
const rankSelectedNormalDepartments = computed(() => (
  selectedGroups.value.filter(dept => dept !== UNASSIGNED_DEPARTMENT_LABEL)
));
const rankNormalDepartmentSet = computed(() => new Set(rankNormalDepartments.value));
const rankPeopleSource = computed(() => {
  const byKey = new Map();
  const sourceEmployees = visitStatsEmployees.value.length ? visitStatsEmployees.value : crmEnabledSalespeople.value;
  sourceEmployees.forEach(employee => {
    const key = String(employee.userId || employee.id || employee.name || '').trim();
    if (!key) return;
    byKey.set(key, employee);
  });
  statsPeople.value.forEach(person => {
    const key = String(person.userId || person.id || person.name || '').trim();
    if (!key || byKey.has(key)) return;
    if (!isUnassignedDepartmentNames(departmentNamesForPerson(person))) return;
    byKey.set(key, person);
  });
  return sortPeopleByDepartmentOrder([...byKey.values()].filter(person => !isExcludedVisitSummaryPerson(person)));
});
const rankAllDepartmentsSelected = computed(() => (
  rankNormalDepartments.value.length > 0
  && !rankUnassignedSelected.value
  && rankSelectedNormalDepartments.value.length === rankNormalDepartments.value.length
  && rankNormalDepartments.value.every(dept => selectedGroups.value.includes(dept))
));
const rankDepartmentButtonLabel = computed(() => {
  if (rankUnassignedSelected.value) return UNASSIGNED_DEPARTMENT_LABEL;
  if (rankAllDepartmentsSelected.value) return '全部部门';
  if (!selectedGroups.value.length) return '未选部门';
  if (rankSelectedNormalDepartments.value.length === 1) return rankSelectedNormalDepartments.value[0];
  return `已选${rankSelectedNormalDepartments.value.length}个`;
});

function toggleRankDeptPicker() {
  rankDatePickerOpen.value = false;
  rankDeptPickerOpen.value = !rankDeptPickerOpen.value;
  if (rankDeptPickerOpen.value) nextTick(() => document.querySelector('[data-month-ranking-filters] [role="menuitemcheckbox"]')?.focus());
}

function onRankDepartmentKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    rankDeptPickerOpen.value = false;
    nextTick(() => document.getElementById('crm-month-rank-department')?.focus());
    return;
  }
  const options = [...event.currentTarget.querySelectorAll('[role="menuitemcheckbox"]')];
  if (!options.length || !['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  const current = options.indexOf(document.activeElement);
  const index = event.key === 'Home' ? 0 : event.key === 'End' ? options.length - 1
    : (current + (event.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length;
  options[index]?.focus();
}

function toggleRankDatePicker() {
  rankDeptPickerOpen.value = false;
  rankDatePickerOpen.value = !rankDatePickerOpen.value;
}

function selectRankYear(year) {
  ovYear.value = Number(year);
  queueCalendarNonWorkdaysLoad();
}

function selectRankMonth(monthIndex) {
  ovMonth.value = monthIndex;
  queueCalendarNonWorkdaysLoad();
}

function calendarMonthValue() {
  return `${ovYear.value}-${String(ovMonth.value + 1).padStart(2, '0')}`;
}

function calendarDateValue(day) {
  if (typeof day === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(day)) return day;
  return `${calendarMonthValue()}-${String(day).padStart(2, '0')}`;
}

function isTodayCalendarDay(day) {
  return calendarDateValue(day) === calendarToday.value;
}

function isFutureCalendarDay(day) {
  return calendarDateValue(day) > calendarToday.value;
}

function isDingtalkRestDay(day) {
  return dingtalkRestDays.value.has(calendarDateValue(day));
}

function isCalendarNonWorkday(day) {
  return isDingtalkRestDay(day);
}

function isAttendanceAbnormalDay(day) {
  if (calendarDateValue(day).startsWith(calendarMonthValue()) && isNoAttendancePerson(selectedPerson.value)) return false;
  return attendanceAbnormalDays.value.has(calendarDateValue(day));
}

function calendarAbnormalInfo(day) {
  return attendanceAbnormalInfoByDate.value.get(calendarDateValue(day)) || null;
}

function isEffectiveAttendanceAbnormalDay(day) {
  if (!isAttendanceAbnormalDay(day)) return false;
  const info = calendarAbnormalInfo(day);
  return info?.effectiveAbnormal !== false && info?.reviewStatus !== 'confirmed_normal';
}

function isConfirmedNormalAttendanceAbnormalDay(day) {
  if (!isAttendanceAbnormalDay(day)) return false;
  const info = calendarAbnormalInfo(day);
  return info?.reviewStatus === 'confirmed_normal' || info?.effectiveAbnormal === false;
}

function calendarAbnormalRemark(day) {
  return String(calendarAbnormalInfo(day)?.remark || '').trim();
}

function calendarAttendanceBubble(day) {
  return calendarAttendanceBubbles.value.get(calendarDateValue(day)) || null;
}

function calendarLeaveBubble(day) {
  return calendarLeaveBubbles.value.get(calendarDateValue(day)) || null;
}

function calendarAttendanceBubbleClass(item) {
  const type = String(item?.type || '').trim().toLowerCase();
  if (type === 'outside') return 'border-blue-200 bg-blue-50 text-blue-700';
  return 'border-emerald-200 bg-emerald-50 text-emerald-700';
}

function calendarAttendanceBubbleText(item) {
  return attendanceClockSpanText(item);
}

function calendarAttendanceBubbleTitle(item) {
  if (!item) return '';
  const label = String(item.typeLabel || (item.type === 'outside' ? '外勤' : '公司')).trim();
  const text = calendarAttendanceBubbleText(item);
  return `${label}${text}，${item.startTime || '--'}-${item.endTime || '--'}`;
}

function calendarLeaveBubbleText(item) {
  if (!item) return '';
  const hours = Number(item.hours);
  const hoursLabel = Number.isFinite(hours)
    ? hours.toFixed(1)
    : String(item.hoursLabel || '0.0').trim();
  return `${hoursLabel}h`;
}

function calendarLeaveBubbleTitle(item) {
  if (!item) return '';
  return `请假${calendarLeaveBubbleText(item)}`;
}

function calendarBubbleLegendItems() {
  return [
    { label: '当天拜访1次', example: '少', className: 'border-amber-300 bg-amber-50 text-amber-600' },
    { label: '当天拜访不少于4次', example: '勤', className: 'border-emerald-300 bg-emerald-50 text-emerald-600' },
    { label: '考勤异常', example: '异', className: 'border-rose-300 bg-rose-50 text-rose-600' },
    { label: '系统异常，已确认非异常', example: '异', className: 'border-gray-300 bg-gray-50 text-gray-500' },
  ];
}

function isSelectedCalendarDay(day) {
  return Boolean(drawerDay.value) && drawerDay.value.dateText === calendarDateValue(day);
}

function calendarCellClass(day) {
  if (!day) return '';
  if (isFutureCalendarDay(day)) return 'cursor-not-allowed';
  if (canViewSelectedPersonAttendance() && isEffectiveAttendanceAbnormalDay(day) && isSelectedCalendarDay(day)) return 'cursor-pointer bg-red-100 hover:bg-red-100';
  if (canViewSelectedPersonAttendance() && isEffectiveAttendanceAbnormalDay(day)) return 'cursor-pointer bg-red-50 hover:bg-red-100';
  if (isSelectedCalendarDay(day)) return 'cursor-pointer bg-blue-50 hover:bg-blue-50';
  return 'cursor-pointer hover:bg-slate-50';
}

function calendarDateBadgeClass(day) {
  if (isTodayCalendarDay(day)) return 'w-5 rounded-full border-transparent bg-[var(--mj-primary,#2563eb)] p-0 text-white';
  if (!calendarDateValue(day).startsWith(calendarMonthValue())) return 'rounded-md border-transparent px-1 text-slate-400';
  return 'rounded-md border-transparent px-1 text-gray-700';
}

function resetCalendarAttendanceState() {
  dingtalkRestDays.value = new Set();
  attendanceAbnormalDays.value = new Set();
  attendanceAbnormalInfoByDate.value = new Map();
  calendarAttendanceBubbles.value = new Map();
  calendarLeaveBubbles.value = new Map();
  dingtalkRestDaysLoading.value = false;
  dingtalkRestDaysError.value = '';
}

function clearCalendarNonWorkdaysCache() {
  calendarNonWorkdaysCache.clear();
  calendarNonWorkdaysInFlight.clear();
  calendarCityAttendanceCache.clear();
  calendarCityAttendanceInFlight.clear();
  rankingWorkdays.clear();
  queueRankingWorkdaysLoad();
}

async function loadCalendarNonWorkdays() {
  const visitorUserId = String(selectedPerson.value?.userId || selectedPerson.value?.id || '').trim();
  const month = calendarMonthValue();
  const requestKey = `${visitorUserId}:${month}`;
  dingtalkRestDaysRequestKey = requestKey;
  dingtalkRestDaysError.value = '';
  if (!visitorUserId || !canViewSelectedPersonAttendance()) {
    resetCalendarAttendanceState();
    return;
  }
  resetCalendarAttendanceState();
  dingtalkRestDaysLoading.value = true;
  try {
    const results = await Promise.all(calendarVisibleMonths.value.map(value => fetchCalendarNonWorkdaysData(visitorUserId, value)));
    if (dingtalkRestDaysRequestKey !== requestKey) return;
    const data = Object.fromEntries(['items', 'abnormalItems', 'attendanceItems', 'leaveItems'].map(key => [key, results.flatMap(result => result[key] || [])]));
    data.error = results.map(result => result.error).filter(Boolean).join('；');
    applyCalendarNonWorkdaysData(data);
    scheduleCalendarNonWorkdaysPrefetch(visitorUserId, month);
  } catch (error) {
    if (dingtalkRestDaysRequestKey !== requestKey) return;
    resetCalendarAttendanceState();
    dingtalkRestDaysError.value = error?.message || '钉钉休息日加载失败';
  } finally {
    if (dingtalkRestDaysRequestKey === requestKey) {
      dingtalkRestDaysLoading.value = false;
    }
  }
}

function applyCalendarNonWorkdaysData(data = {}) {
  dingtalkRestDays.value = new Set((data.items || []).map(item => String(item || '').trim()).filter(Boolean));
  const abnormalItems = (data.abnormalItems || [])
    .map(item => {
      if (typeof item === 'string') {
        const date = String(item || '').trim();
        return date ? { date, remark: '' } : null;
      }
      const date = String(item?.date || '').trim();
      if (!date) return null;
      return {
        date,
        remark: String(item?.remark || '').trim(),
        reviewStatus: String(item?.reviewStatus || '').trim(),
        systemIsAbnormal: item?.systemIsAbnormal !== false,
        effectiveAbnormal: item?.effectiveAbnormal !== false,
      };
    })
    .filter(Boolean);
  attendanceAbnormalDays.value = new Set(abnormalItems.map(item => item.date));
  attendanceAbnormalInfoByDate.value = new Map(abnormalItems.map(item => [item.date, item]));
  calendarAttendanceBubbles.value = new Map((data.attendanceItems || []).map(item => [String(item.date || '').trim(), item]).filter(([date]) => date));
  calendarLeaveBubbles.value = new Map((data.leaveItems || []).map(item => [String(item.date || '').trim(), item]).filter(([date]) => date));
  dingtalkRestDaysError.value = data.error || '';
}

function cacheCalendarNonWorkdaysData(visitorUserId, month, data) {
  const key = `${visitorUserId}:${month}`;
  calendarNonWorkdaysCache.set(key, data);
  rankingWorkdays.set(key, { items: data.items || [] });
  if (calendarNonWorkdaysCache.size > 36) {
    calendarNonWorkdaysCache.delete(calendarNonWorkdaysCache.keys().next().value);
  }
}

async function fetchCalendarNonWorkdaysData(visitorUserId, month) {
  const key = `${visitorUserId}:${month}`;
  if (calendarNonWorkdaysCache.has(key)) return calendarNonWorkdaysCache.get(key);
  if (calendarNonWorkdaysInFlight.has(key)) return calendarNonWorkdaysInFlight.get(key);
  const request = loadVisitNonWorkdays({ visitorUserId, month })
    .then(data => {
      if (!data.error && calendarNonWorkdaysInFlight.get(key) === request) cacheCalendarNonWorkdaysData(visitorUserId, month, data);
      return data;
    })
    .finally(() => {
      if (calendarNonWorkdaysInFlight.get(key) === request) calendarNonWorkdaysInFlight.delete(key);
    });
  calendarNonWorkdaysInFlight.set(key, request);
  return request;
}

function shiftCalendarMonth(month, delta) {
  const [yearText, monthText] = String(month || '').split('-');
  const date = new Date(Number(yearText), Number(monthText || 1) - 1 + delta, 1);
  if (Number.isNaN(date.getTime())) return '';
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`;
}

function scheduleCalendarNonWorkdaysPrefetch(visitorUserId, month) {
  window.clearTimeout(dingtalkRestDaysPrefetchTimer);
  if (!canViewSelectedPersonAttendance()) return;
  dingtalkRestDaysPrefetchTimer = window.setTimeout(() => {
    [shiftCalendarMonth(month, -1), shiftCalendarMonth(month, 1)]
      .filter(Boolean)
      .forEach(nextMonth => {
        fetchCalendarNonWorkdaysData(visitorUserId, nextMonth).catch(() => {});
      });
  }, 250);
}

function queueCalendarNonWorkdaysLoad() {
  if (visitYearMode.value || dingtalkRestDaysLoadQueued) return;
  dingtalkRestDaysLoadQueued = true;
  nextTick(() => {
    dingtalkRestDaysLoadQueued = false;
    if (!visitYearMode.value) loadCalendarNonWorkdays();
  });
}

function toggleRankAllDepartments() {
  if (rankAllDepartmentsSelected.value) {
    selectedGroups.value = [];
    return;
  }
  selectedGroups.value = [...rankNormalDepartments.value];
}

function toggleRankDepartment(dept) {
  if (dept === UNASSIGNED_DEPARTMENT_LABEL) {
    selectedGroups.value = rankUnassignedSelected.value ? [] : [UNASSIGNED_DEPARTMENT_LABEL];
    return;
  }
  if (selectedGroups.value.includes(dept)) {
    selectedGroups.value = selectedGroups.value.filter(item => item !== dept && item !== UNASSIGNED_DEPARTMENT_LABEL);
    return;
  }
  selectedGroups.value = [
    ...selectedGroups.value.filter(item => item !== UNASSIGNED_DEPARTMENT_LABEL),
    dept,
  ];
}

function rankMatchesSelectedDepartments(departments = []) {
  const normalizedDepartments = [...new Set((Array.isArray(departments) ? departments : [])
    .map(dept => String(dept || '').trim())
    .filter(Boolean))];
  if (!selectedGroups.value.length) return false;
  if (rankUnassignedSelected.value) {
    return isUnassignedDepartmentNames(normalizedDepartments);
  }
  return normalizedDepartments.some(dept => selectedGroups.value.includes(dept));
}

const rankings = computed(() => rankPeopleSource.value.map(sp => {
  // Filter people by their current department below; every visit of that person counts.
  const matchedVisits = rankPeriodVisits.value.filter(visit => visitPersonMatches(visit, sp));
  const total = matchedVisits.length;
  if (visitYearMode.value) return {
    ...sp, total, noAttendance: false, targetTitle: `${currentVisitYear.value}年全年实际拜访次数`, visitTargetStatus: 'pending',
  };
  const monthlyRequiredVisitCount = requiredVisitCountForPerson(sp);
  const workdays = rankingWorkdays.get(`${sp.userId || sp.id}:${calendarMonthValue()}`);
  const completedBeforeWeek = rankMonthVisits.value.filter(visit => (
    visitPersonMatches(visit, sp)
    && visitDateValue(visit) < rankPeriod.value.start
  )).length;
  const monthStarted = rankPeriod.value.dates[0] <= calendarToday.value;
  const targetReady = monthStarted && attendanceTargetsMonth.value === calendarMonthValue() && !visitStatsLoading.value && !visitStatsError.value;
  const progress = targetReady && calendarSelectedWeek.value && workdays?.items
    ? weeklyVisitTarget(monthlyRequiredVisitCount, completedBeforeWeek, rankPeriod.value.dates, workdays.items, rankPeriod.value.start, rankPeriod.value.end) : null;
  const requiredVisitCount = !targetReady ? null : !calendarSelectedWeek.value || monthlyRequiredVisitCount === 0
    ? monthlyRequiredVisitCount : progress?.target ?? null;
  return {
    ...sp,
    total,
    requiredVisitCount,
    monthlyRequiredVisitCount,
    targetTitle: progress ? (progress.remainingDays ? `${rankPeriod.value.start} 至 ${rankPeriod.value.end}：（月目标 ${monthlyRequiredVisitCount} − 周前已完成 ${completedBeforeWeek}）÷ 剩余有效天数 ${progress.remainingDays} × 本周有效天数 ${progress.weekDays}，最后向上取整` : '本月剩余日期没有有效考勤日，本周目标为 0')
      : !monthStarted ? '该月尚未开始'
      : !targetReady ? attendanceTargetsError.value || visitStatsError.value || (visitStatsLoading.value ? '正在加载拜访记录' : '正在加载月度要求')
      : requiredVisitCount == null ? workdays?.error || '正在加载休息日' : '整月拜访要求',
    noAttendance: isNoAttendancePerson(sp),
    visitTargetStatus: isNoAttendancePerson(sp) ? 'none' : visitTargetStatus(total, requiredVisitCount),
  };
}).filter(sp => (
  selectedGroups.value.length > 0
  && rankMatchesSelectedDepartments(departmentNamesForPerson(sp))
)).sort((a, b) => (
  Number(a.noAttendance) - Number(b.noAttendance)
  || b.total - a.total
  || sortDepartmentNamesByOrder(departmentNamesForPerson(a), crmDepartmentOrderMap.value).join('/').localeCompare(
    sortDepartmentNamesByOrder(departmentNamesForPerson(b), crmDepartmentOrderMap.value).join('/'),
    'zh-Hans-CN',
  )
  || a.name.localeCompare(b.name, 'zh-Hans-CN')
)));

const rankedPeople = computed(() => {
  let previousRankKey = '';
  let previousRank = 0;
  return rankings.value.map((person, index) => {
    const rankKey = `${person.noAttendance ? 'no-attendance' : 'attendance'}:${person.total}`;
    const rank = rankKey === previousRankKey ? previousRank : index + 1;
    previousRankKey = rankKey;
    previousRank = rank;
    return { ...person, rank };
  });
});

const filteredRankings = computed(() => {
  return rankedPeople.value.filter(sp => {
    const matchName = matchesEmployeeSearch(rankSearch.value, sp);
    return matchName;
  });
});

const rankingTotals = computed(() => ({
  people: filteredRankings.value.filter(person => !person.noAttendance).length,
  visits: filteredRankings.value.reduce((total, person) => total + person.total, 0),
}));

const rankingWorkdayPeople = computed(() => !visitYearMode.value && calendarSelectedWeek.value && attendanceTargetsMonth.value === calendarMonthValue()
  ? filteredRankings.value.filter(person => !person.noAttendance && person.monthlyRequiredVisitCount > 0) : []);
const rankingWorkdayFailures = computed(() => rankingWorkdayPeople.value.map(person => ({
  name: person.name, state: rankingWorkdays.get(`${person.userId || person.id}:${calendarMonthValue()}`),
})).filter(item => item.state?.error));
const rankingWorkdayError = computed(() => rankingWorkdayFailures.value.length > 0);
const rankingWorkdayErrorDetail = computed(() => rankingWorkdayFailures.value.map(item => `${item.name}：${item.state.error}`).join('；'));
const rankingWorkdayErrorText = computed(() => {
  const names = rankingWorkdayFailures.value.map(item => item.name);
  return `${names.slice(0, 3).join('、')}${names.length > 3 ? `等${names.length}人` : ''}排班加载失败，重试`;
});
function scheduleRankingWorkdayRetry() {
  window.clearTimeout(rankingWorkdayRetryTimer);
  if (rankingWorkdaysDisposed || rankingWorkdayRequests) return;
  const dates = rankingWorkdayFailures.value.map(item => item.state.retryAt).filter(Boolean);
  if (dates.length) rankingWorkdayRetryTimer = window.setTimeout(queueRankingWorkdaysLoad, Math.max(50, Math.min(...dates) - Date.now()));
}
function queueRankingWorkdaysLoad() {
  const month = calendarMonthValue();
  // The ranking only needs schedules, not every person's punches and leave.
  rankingWorkdayQueue = rankingWorkdayPeople.value.map(person => ({ userId: String(person.userId || person.id), month }))
    .filter(({ userId }) => {
      const state = rankingWorkdays.get(`${userId}:${month}`);
      return !state || (state.error && state.retryAt && state.retryAt <= Date.now());
    });
  pumpRankingWorkdays();
  scheduleRankingWorkdayRetry();
}
function pumpRankingWorkdays() {
  if (rankingWorkdaysDisposed || rankingWorkdayRequests || !rankingWorkdayQueue.length) return;
  const month = rankingWorkdayQueue[0].month;
  const batch = rankingWorkdayQueue.splice(0, 100).filter(item => item.month === month).map(item => {
    const key = `${item.userId}:${month}`, previous = rankingWorkdays.get(key);
    if (previous && (!previous.error || !previous.retryAt || previous.retryAt > Date.now())) return null;
    rankingWorkdays.set(key, { loading: true, attempts: (previous?.attempts || 0) + 1 });
    return { ...item, key, state: rankingWorkdays.get(key) };
  }).filter(Boolean);
  if (!batch.length) return;
  rankingWorkdayRequests++;
  const fail = (item, message, retryable = true) => {
    rankingWorkdays.set(item.key, { error: message, attempts: item.state.attempts,
      retryAt: retryable && item.state.attempts < 3 ? Date.now() + 1500 * item.state.attempts : 0 });
  };
  loadVisitNonWorkdaysBatch({ visitorUserIds: batch.map(item => item.userId), month }).then(data => {
    for (const item of batch) {
      if (rankingWorkdaysDisposed || rankingWorkdays.get(item.key) !== item.state) continue;
      const error = data.errors?.[item.userId], days = data.itemsByUser[item.userId];
      if (error || !Array.isArray(days)) fail(item, error || '排班返回不完整，请重试');
      else rankingWorkdays.set(item.key, { items: days });
    }
  }).catch(error => {
    for (const item of batch) {
      if (!rankingWorkdaysDisposed && rankingWorkdays.get(item.key) === item.state) {
        fail(item, error?.message || '休息日加载失败', ![400, 401, 403].includes(Number(error?.status)));
      }
    }
  }).finally(() => {
    rankingWorkdayRequests--;
    pumpRankingWorkdays();
    scheduleRankingWorkdayRetry();
  });
}
function retryRankingTargets() {
  if (attendanceTargetsError.value) void loadAttendanceSettingsTargetData();
  for (const [key, value] of rankingWorkdays) if (value.error) rankingWorkdays.delete(key);
  queueRankingWorkdaysLoad();
}
watch(() => `${calendarMonthValue()}:${rankingWorkdayPeople.value.map(person => person.userId || person.id).join(',')}`,
  queueRankingWorkdaysLoad);

const abnormalYear = ref(now.getFullYear());
const abnormalMonth = ref(now.getMonth());
const abnormalSearch = ref('');
const abnormalSelectedPerson = ref(null);
const abnormalDates = ref([]);
const abnormalSelectedDate = ref('');
const abnormalLoading = ref(false);
const abnormalError = ref('');
const abnormalAttendanceRows = ref([]);
const abnormalLeaveRows = ref([]);
const abnormalDetailLoading = ref(false);
const abnormalDetailError = ref('');
const abnormalRemarkDraft = ref('');
const abnormalRemarkSnapshot = ref('');
const abnormalReviewStatusDraft = ref('pending');
const abnormalReviewStatusSnapshot = ref('pending');
const abnormalRemarkSaving = ref(false);
const abnormalSavedMessage = ref('');
const abnormalHistoryOpen = ref(false);
const abnormalClickTip = reactive({
  visible: false,
  text: '',
  x: 0,
  y: 0,
  key: 0,
});
const abnormalClickTipStyle = computed(() => {
  const width = 160;
  const margin = 12;
  const viewportWidth = typeof window === 'undefined' ? 0 : window.innerWidth;
  const rawX = Number(abnormalClickTip.x || 0);
  let x = rawX;
  if (viewportWidth > 0) {
    const half = width / 2;
    x = viewportWidth <= width + margin * 2
      ? viewportWidth / 2
      : Math.min(Math.max(rawX, half + margin), viewportWidth - half - margin);
  }
  return {
    left: `${x}px`,
    top: `${abnormalClickTip.y}px`,
  };
});
const abnormalCounts = ref({});
const abnormalCountsLoading = ref(false);
let abnormalRequestKey = '';
let abnormalDetailRequestKey = '';
let abnormalCountsRequestKey = '';
let abnormalClickTipTimer = null;
const abnormalCountsCache = new Map();

const abnormalPeople = computed(() => crmEnabledSalespeople.value);
const abnormalDepartmentPeople = computed(() => abnormalPeople.value.filter(person => (
  selectedGroups.value.length > 0
  && rankMatchesSelectedDepartments(departmentNamesForPerson(person))
)));
const filteredAbnormalPeople = computed(() => {
  const keyword = abnormalSearch.value.trim();
  return abnormalDepartmentPeople.value.filter(person => matchesEmployeeSearch(keyword, person));
});
const abnormalSelectedPersonKey = computed(() => normalizePersonKey(abnormalSelectedPerson.value));
const abnormalRemarkDirty = computed(() => abnormalRemarkDraft.value !== abnormalRemarkSnapshot.value);
const abnormalReviewRemarkReady = computed(() => (
  Boolean(String(abnormalRemarkDraft.value || '').trim()) && !abnormalRemarkDirty.value
));
const abnormalSelectedDateItem = computed(() =>
  abnormalDates.value.find(item => item.date === abnormalSelectedDate.value) || null
);
const abnormalDayRecordCount = computed(() => abnormalAttendanceRows.value.length + abnormalLeaveRows.value.length);
const abnormalCanReview = computed(() => Boolean(abnormalSelectedDateItem.value?.canReview));
const abnormalCanRemark = computed(() => Boolean(abnormalSelectedDateItem.value?.canRemark));
const abnormalRemarkLocked = computed(() => Boolean(abnormalSelectedDateItem.value?.remarkLocked));
const abnormalHistoryRows = computed(() => Array.isArray(abnormalSelectedDateItem.value?.history) ? abnormalSelectedDateItem.value.history : []);
const abnormalReviewConfirmed = computed(() => (
  ['confirmed_abnormal', 'confirmed_normal'].includes(String(abnormalSelectedDateItem.value?.reviewStatus || ''))
));
const abnormalReviewedByText = computed(() => (
  abnormalReviewConfirmed.value
    ? (String(abnormalSelectedDateItem.value?.reviewedByName || abnormalSelectedDateItem.value?.reviewedBy || '').trim() || '-')
    : '-'
));
const abnormalReviewedAtText = computed(() => (
  abnormalReviewConfirmed.value
    ? (abnormalHistoryTimeText(abnormalSelectedDateItem.value?.reviewedAt) || '-')
    : '-'
));
const abnormalCurrentReviewStatusText = computed(() => (
  abnormalReviewConfirmed.value
    ? abnormalReviewStatusLabel(abnormalSelectedDateItem.value?.reviewStatus)
    : '-'
));
const abnormalDepartmentButtonLabel = computed(() => {
  if (rankAllDepartmentsSelected.value) return '全部部门';
  if (!rankSelectedNormalDepartments.value.length) return '未选部门';
  if (rankSelectedNormalDepartments.value.length === 1) return rankSelectedNormalDepartments.value[0];
  return `已选${rankSelectedNormalDepartments.value.length}个`;
});
const abnormalReviewStatusOptions = [
  { value: 'confirmed_abnormal', label: '异常' },
  { value: 'confirmed_normal', label: '非异常' },
];

function abnormalMonthValue() {
  return `${abnormalYear.value}-${String(abnormalMonth.value + 1).padStart(2, '0')}`;
}

function abnormalDateLabel(dateText) {
  const text = String(dateText || '').trim();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return text || '-';
  return `${Number(text.slice(5, 7))}月${Number(text.slice(8, 10))}日`;
}

function abnormalDateWeekday(dateText) {
  const date = new Date(`${dateText}T00:00:00`);
  if (Number.isNaN(date.getTime())) return '';
  return `周${weekdayLabels[date.getDay() === 0 ? 6 : date.getDay() - 1]}`;
}

function abnormalReviewStatusLabel(status) {
  return abnormalReviewStatusOptions.find(item => item.value === status)?.label || '待确认';
}

function abnormalReviewStatusClass(status) {
  if (status === 'confirmed_abnormal') return 'border-rose-200 bg-rose-50 text-rose-700';
  if (status === 'confirmed_normal') return 'border-gray-200 bg-gray-50 text-gray-500';
  return 'border-orange-200 bg-orange-50 text-orange-700';
}

function isAbnormalReviewButtonDisabled(status) {
  return (
    !abnormalSelectedDate.value
    || !abnormalCanReview.value
    || abnormalRemarkSaving.value
    || (abnormalReviewRemarkReady.value && abnormalSelectedDateItem.value?.reviewStatus === status)
  );
}

function abnormalReviewButtonClass(status) {
  if (!abnormalReviewRemarkReady.value) return 'border-gray-200 bg-gray-200 text-gray-400 hover:border-gray-300 hover:bg-gray-300';
  if (status === 'confirmed_abnormal') return 'border-rose-600 bg-rose-600 text-white hover:border-rose-700 hover:bg-rose-700';
  return 'border-emerald-600 bg-emerald-600 text-white hover:border-emerald-700 hover:bg-emerald-700';
}

function abnormalDateStageLabel(item) {
  if (['confirmed_abnormal', 'confirmed_normal'].includes(String(item?.reviewStatus || ''))) {
    return abnormalReviewStatusLabel(item?.reviewStatus);
  }
  if (!String(item?.remark || '').trim()) return '待备注';
  return abnormalReviewStatusLabel(item?.reviewStatus);
}

function abnormalDateStageClass(item) {
  if (['confirmed_abnormal', 'confirmed_normal'].includes(String(item?.reviewStatus || ''))) {
    return abnormalReviewStatusClass(item?.reviewStatus);
  }
  if (!String(item?.remark || '').trim()) return 'border-gray-200 bg-gray-50 text-gray-500';
  return abnormalReviewStatusClass(item?.reviewStatus);
}

function showAbnormalClickTip(text, event) {
  const fallbackX = window.innerWidth / 2;
  const fallbackY = window.innerHeight / 2;
  abnormalClickTip.text = text;
  abnormalClickTip.x = Number(event?.clientX || fallbackX);
  abnormalClickTip.y = Number(event?.clientY || fallbackY);
  abnormalClickTip.key += 1;
  abnormalClickTip.visible = true;
  window.clearTimeout(abnormalClickTipTimer);
  abnormalClickTipTimer = window.setTimeout(() => {
    abnormalClickTip.visible = false;
  }, 1200);
}

function abnormalHistoryTimeText(value) {
  const text = String(value || '').trim();
  if (!text) return '';
  const date = new Date(text);
  if (Number.isNaN(date.getTime())) return text.replace('T', ' ').slice(0, 16);
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  const hour = String(date.getHours()).padStart(2, '0');
  const minute = String(date.getMinutes()).padStart(2, '0');
  return `${month}-${day} ${hour}:${minute}`;
}

function abnormalHistoryTitle(history) {
  const type = String(history?.changeType || '').trim();
  if (type === 'status' || type === 'both') {
    const before = String(abnormalReviewStatusLabel(history?.beforeStatus) || history?.beforeStatusLabel || '').trim();
    const after = String(abnormalReviewStatusLabel(history?.afterStatus) || history?.afterStatusLabel || '').trim();
    return `异常状态：${before || '-'} -> ${after || '-'}`;
  }
  return '异常说明已更新';
}

function abnormalHistoryDetails(history) {
  const type = String(history?.changeType || '').trim();
  const details = [];
  if (type === 'remark' || type === 'both') {
    const before = String(history?.beforeRemark || '').trim();
    const after = String(history?.afterRemark || '').trim();
    details.push(`原说明：${before || '空'}`);
    details.push(`新说明：${after || '空'}`);
  }
  return details;
}

function changeAbnormalMonth(delta) {
  let month = abnormalMonth.value + delta;
  let year = abnormalYear.value;
  if (month < 0) { month = 11; year -= 1; }
  if (month > 11) { month = 0; year += 1; }
  abnormalYear.value = year;
  abnormalMonth.value = month;
}

function selectAbnormalPerson(person) {
  abnormalSelectedPerson.value = resolveAbnormalPerson(person);
  abnormalSelectedDate.value = '';
  abnormalRemarkDraft.value = '';
  abnormalRemarkSnapshot.value = '';
  abnormalReviewStatusDraft.value = 'pending';
  abnormalReviewStatusSnapshot.value = 'pending';
  abnormalSavedMessage.value = '';
  abnormalHistoryOpen.value = false;
}

function syncAbnormalSelectedPerson() {
  if (!abnormalDepartmentPeople.value.length) {
    abnormalSelectedPerson.value = null;
    return;
  }
  const currentKey = normalizePersonKey(abnormalSelectedPerson.value);
  if (currentKey && abnormalDepartmentPeople.value.some(person => normalizePersonKey(person) === currentKey)) return;
  const currentEmployee = findCurrentEmployee();
  const currentEmployeeKey = normalizePersonKey(currentEmployee);
  abnormalSelectedPerson.value = resolveAbnormalPerson(
    abnormalDepartmentPeople.value.find(person => currentEmployeeKey && normalizePersonKey(person) === currentEmployeeKey)
    || abnormalDepartmentPeople.value[0],
  );
}

function resolveAbnormalPerson(person) {
  const key = normalizePersonKey(person);
  if (!key) return person || null;
  const name = String(person?.name || '').trim();
  return abnormalDepartmentPeople.value.find(item => (
    normalizePersonKey(item) === key
    || (name && item.name === name)
  )) || person;
}

function abnormalCountForPerson(person) {
  const key = normalizePersonKey(person);
  if (!key) return 0;
  const value = abnormalCounts.value[key];
  if (value && typeof value === 'object') return Number(value.system || 0);
  return Number.isFinite(Number(value)) ? Number(value) : 0;
}

function abnormalPendingCountForPerson(person) {
  const key = normalizePersonKey(person);
  if (!key) return 0;
  const value = abnormalCounts.value[key];
  return value && typeof value === 'object' ? Number(value.pending || 0) : 0;
}

function abnormalConfirmedCountForPerson(person) {
  const key = normalizePersonKey(person);
  if (!key) return 0;
  const value = abnormalCounts.value[key];
  return value && typeof value === 'object' ? Number(value.confirmed || 0) : 0;
}

async function loadAbnormalCountsData() {
  const people = abnormalDepartmentPeople.value;
  const month = abnormalMonthValue();
  const requestKey = `${month}:${people.map(normalizePersonKey).join('|')}`;
  abnormalCountsRequestKey = requestKey;
  if (!people.length) {
    abnormalCounts.value = {};
    abnormalCountsLoading.value = false;
    return;
  }
  if (abnormalCountsCache.has(requestKey)) {
    abnormalCounts.value = abnormalCountsCache.get(requestKey);
    abnormalCountsLoading.value = false;
    return;
  }
  abnormalCountsLoading.value = true;
  try {
    const userIds = people.map(normalizePersonKey).filter(Boolean);
    const data = await loadVisitAttendanceAbnormalSummary({
      month,
      userIds: userIds.join(','),
    });
    if (abnormalCountsRequestKey !== requestKey) return;
    const nextCounts = {};
    (Array.isArray(data.items) ? data.items : []).forEach(item => {
      const userId = String(item?.userId || '').trim();
      if (!userId) return;
      nextCounts[userId] = {
        system: Number(item.systemCount ?? item.count ?? 0),
        pending: Number(item.pendingCount || 0),
        confirmed: Number(item.confirmedAbnormalCount || 0),
      };
    });
    abnormalCountsCache.set(requestKey, nextCounts);
    if (abnormalCountsCache.size > 20) {
      abnormalCountsCache.delete(abnormalCountsCache.keys().next().value);
    }
    abnormalCounts.value = nextCounts;
  } catch {
    if (abnormalCountsRequestKey !== requestKey) return;
    abnormalCounts.value = {};
  } finally {
    if (abnormalCountsRequestKey === requestKey) abnormalCountsLoading.value = false;
  }
}

async function loadAbnormalDatesData() {
  const visitorUserId = abnormalSelectedPersonKey.value;
  if (!visitorUserId) {
    abnormalDates.value = [];
    abnormalSelectedDate.value = '';
    return;
  }
  const requestKey = `${visitorUserId}:${abnormalMonthValue()}`;
  abnormalRequestKey = requestKey;
  abnormalLoading.value = true;
  abnormalError.value = '';
  abnormalSavedMessage.value = '';
  try {
    const data = await loadVisitAttendanceAbnormal({
      visitorUserId,
      month: abnormalMonthValue(),
    });
    if (abnormalRequestKey !== requestKey) return;
    abnormalDates.value = Array.isArray(data.items) ? data.items : [];
    const selectedUserId = String(selectedPerson.value?.userId || selectedPerson.value?.id || '').trim();
    if (visitorUserId === selectedUserId && abnormalMonthValue() === calendarMonthValue()) {
      const nextInfo = new Map(attendanceAbnormalInfoByDate.value);
      abnormalDates.value.forEach(item => {
        const date = String(item?.date || '').trim();
        if (date) nextInfo.set(date, { ...(nextInfo.get(date) || { date }), remark: String(item?.remark || '').trim() });
      });
      attendanceAbnormalInfoByDate.value = nextInfo;
    }
    const pending = abnormalDates.value.filter(item => String(item?.reviewStatus || 'pending') === 'pending').length;
    const confirmed = abnormalDates.value.filter(item => String(item?.reviewStatus || '') === 'confirmed_abnormal').length;
    abnormalCounts.value = { ...abnormalCounts.value, [visitorUserId]: { system: abnormalDates.value.length, pending, confirmed } };
    if (!abnormalDates.value.some(item => item.date === abnormalSelectedDate.value)) {
      abnormalSelectedDate.value = abnormalDates.value[0]?.date || '';
    }
  } catch (error) {
    if (abnormalRequestKey !== requestKey) return;
    abnormalDates.value = [];
    abnormalSelectedDate.value = '';
    abnormalError.value = error?.message || '异常日期加载失败';
  } finally {
    if (abnormalRequestKey === requestKey) abnormalLoading.value = false;
  }
}

function selectAbnormalDate(item) {
  abnormalSelectedDate.value = String(item?.date || '').trim();
  abnormalRemarkDraft.value = String(item?.remark || '');
  abnormalRemarkSnapshot.value = abnormalRemarkDraft.value;
  abnormalReviewStatusDraft.value = String(item?.reviewStatus || 'pending');
  abnormalReviewStatusSnapshot.value = abnormalReviewStatusDraft.value;
  abnormalSavedMessage.value = '';
}

async function loadAbnormalDayDetails() {
  const visitorUserId = abnormalSelectedPersonKey.value;
  const date = String(abnormalSelectedDate.value || '').trim();
  const matched = abnormalDates.value.find(item => item.date === date);
  abnormalRemarkDraft.value = String(matched?.remark || '');
  abnormalRemarkSnapshot.value = abnormalRemarkDraft.value;
  abnormalReviewStatusDraft.value = String(matched?.reviewStatus || 'pending');
  abnormalReviewStatusSnapshot.value = abnormalReviewStatusDraft.value;
  abnormalSavedMessage.value = '';
  if (!visitorUserId || !date) {
    abnormalAttendanceRows.value = [];
    abnormalLeaveRows.value = [];
    return;
  }
  const requestKey = `${visitorUserId}:${date}`;
  abnormalDetailRequestKey = requestKey;
  abnormalDetailLoading.value = true;
  abnormalDetailError.value = '';
  try {
    const data = await loadVisitAttendance({ visitorUserId, date });
    if (abnormalDetailRequestKey !== requestKey) return;
    abnormalAttendanceRows.value = data.items || [];
    abnormalLeaveRows.value = data.leaves || [];
  } catch (error) {
    if (abnormalDetailRequestKey !== requestKey) return;
    abnormalAttendanceRows.value = [];
    abnormalLeaveRows.value = [];
    abnormalDetailError.value = error?.message || '打卡记录加载失败';
  } finally {
    if (abnormalDetailRequestKey === requestKey) abnormalDetailLoading.value = false;
  }
}

async function saveAbnormalRemark() {
  const visitorUserId = abnormalSelectedPersonKey.value;
  const date = String(abnormalSelectedDate.value || '').trim();
  if (!visitorUserId || !date) return;
  abnormalRemarkSaving.value = true;
  abnormalSavedMessage.value = '';
  abnormalDetailError.value = '';
  try {
    const data = await saveVisitAttendanceAbnormalRemark({
      action: 'remark',
      visitorUserId,
      date,
      remark: abnormalRemarkDraft.value,
    });
    const savedRemark = String(data?.item?.remark ?? abnormalRemarkDraft.value);
    abnormalRemarkDraft.value = savedRemark;
    abnormalRemarkSnapshot.value = savedRemark;
    abnormalDates.value = abnormalDates.value.map(item => (
      item.date === date ? { ...item, ...(data?.item || {}), remark: savedRemark, updatedAt: data?.item?.updatedAt || item.updatedAt || '' } : item
    ));
    clearCalendarNonWorkdaysCacheForUser(visitorUserId);
    const selectedUserId = String(selectedPerson.value?.userId || selectedPerson.value?.id || '').trim();
    if (visitorUserId === selectedUserId && date.startsWith(`${calendarMonthValue()}-`)) {
      attendanceAbnormalInfoByDate.value = new Map([
        ...attendanceAbnormalInfoByDate.value,
        [date, { ...(attendanceAbnormalInfoByDate.value.get(date) || { date }), remark: savedRemark, reviewStatus: abnormalReviewStatusDraft.value }],
      ]);
    }
    abnormalSavedMessage.value = '说明已保存';
  } catch (error) {
    abnormalDetailError.value = error?.message || '异常说明保存失败';
  } finally {
    abnormalRemarkSaving.value = false;
  }
}

async function saveAbnormalReview(status = abnormalReviewStatusDraft.value, event = null) {
  const visitorUserId = abnormalSelectedPersonKey.value;
  const date = String(abnormalSelectedDate.value || '').trim();
  if (!visitorUserId || !date) return;
  const nextStatus = String(status || '').trim();
  if (!['confirmed_abnormal', 'confirmed_normal'].includes(nextStatus)) return;
  if (!abnormalReviewRemarkReady.value) {
    showAbnormalClickTip('异常说明未填写，无法确认', event);
    return;
  }
  abnormalReviewStatusDraft.value = nextStatus;
  abnormalRemarkSaving.value = true;
  abnormalSavedMessage.value = '';
  abnormalDetailError.value = '';
  try {
    const data = await saveVisitAttendanceAbnormalRemark({
      action: 'review',
      visitorUserId,
      date,
      reviewStatus: nextStatus,
    });
    const savedReviewStatus = String(data?.item?.reviewStatus || nextStatus);
    abnormalReviewStatusDraft.value = savedReviewStatus;
    abnormalReviewStatusSnapshot.value = savedReviewStatus;
    abnormalDates.value = abnormalDates.value.map(item => (
      item.date === date ? { ...item, ...(data?.item || {}), reviewStatus: savedReviewStatus, updatedAt: data?.item?.updatedAt || item.updatedAt || '' } : item
    ));
    abnormalCountsCache.clear();
    clearCalendarNonWorkdaysCacheForUser(visitorUserId);
    const selectedUserId = String(selectedPerson.value?.userId || selectedPerson.value?.id || '').trim();
    if (visitorUserId === selectedUserId && date.startsWith(`${calendarMonthValue()}-`)) {
      attendanceAbnormalInfoByDate.value = new Map([
        ...attendanceAbnormalInfoByDate.value,
        [date, { ...(attendanceAbnormalInfoByDate.value.get(date) || { date }), reviewStatus: savedReviewStatus }],
      ]);
    }
    abnormalSavedMessage.value = '状态已保存';
    await loadAbnormalCountsData();
    await loadAbnormalDatesData();
  } catch (error) {
    abnormalDetailError.value = error?.message || '异常状态保存失败';
  } finally {
    abnormalRemarkSaving.value = false;
  }
}

const personMonthStatVisits = computed(() =>
  rankMonthVisits.value.filter(v => selectedPerson.value && visitPersonMatches(v, selectedPerson.value))
);

const personCalendarDetailVisits = computed(() =>
  expandVisitParticipants([
    ...realCalendarVisits.value,
    ...calendarDayDetailRows.value,
  ], visitDepartmentEmployees.value).filter(v => selectedPerson.value && visitPersonMatches(v, selectedPerson.value))
);

const visitsByDay = computed(() => {
  const map = new Map();
  effectiveVisitStatsList.value.filter(v => selectedPerson.value && visitPersonMatches(v, selectedPerson.value)).forEach(v => {
    const day = v.startTime.slice(0, 10);
    if (!map.has(day)) map.set(day, []);
    map.get(day).push(v);
  });
  return map;
});

const detailVisitsByDay = computed(() => {
  const map = new Map();
  personCalendarDetailVisits.value.forEach(v => {
    const day = v.startTime.slice(0, 10);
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
  return !visit?.statsOnly && visit?.canOpenDetail !== false && !deletedIds.has(visit?.id);
}

function dayVisitCount(day) {
  return (visitsByDay.value.get(calendarDateValue(day)) || []).filter(isVisibleVisitStat).length;
}

const calendarFirstCheckins = ref(new Map());
const calendarCityAttendanceCache = new Map();
const calendarCityAttendanceInFlight = new Map();
let calendarCityRequestSerial = 0;

async function loadCalendarCityAttendance(visitorUserId, date, stamp) {
  const key = `${visitorUserId}:${date}:${stamp}`;
  const cached = calendarCityAttendanceCache.get(key);
  if (cached && Date.now() - cached.loadedAt < 5 * 60 * 1000) return cached.record;
  if (calendarCityAttendanceInFlight.has(key)) return calendarCityAttendanceInFlight.get(key);
  const request = loadVisitAttendance({ visitorUserId, date }).then(data => {
    const record = firstOnDutyCheckin(data.items);
    if (calendarCityAttendanceInFlight.get(key) === request) {
      calendarCityAttendanceCache.set(key, { record, loadedAt: Date.now() });
      if (calendarCityAttendanceCache.size > 90) calendarCityAttendanceCache.delete(calendarCityAttendanceCache.keys().next().value);
    }
    return record;
  }).finally(() => {
    if (calendarCityAttendanceInFlight.get(key) === request) calendarCityAttendanceInFlight.delete(key);
  });
  calendarCityAttendanceInFlight.set(key, request);
  return request;
}

function calendarDayIsCompany(day) {
  return calendarFirstCheckins.value.get(calendarDateValue(day))?.record?.attendanceType === 'office';
}

function calendarDayCity(day) {
  if (calendarDayIsCompany(day)) return '公司';
  return attendanceCheckinCity(calendarFirstCheckins.value.get(calendarDateValue(day))?.record, regionDirectory.items);
}

function calendarDayCityTitle(day) {
  const result = calendarFirstCheckins.value.get(calendarDateValue(day));
  if (!canViewSelectedPersonAttendance()) return '无权查看打卡位置';
  if (result?.error) return '打卡城市加载失败，可刷新重试';
  if (result?.record) return `当天首次上班卡 ${result.record.time} · ${calendarDayIsCompany(day) ? '公司' : result.record.outsideAddress || '城市未记录'}`;
  return calendarAttendanceBubble(day) && !result ? '上班卡城市加载中…' : '当天无上班卡城市';
}

watch(() => ({ userId: String(selectedPerson.value?.userId || selectedPerson.value?.id || '').trim(),
  allowed: canViewSelectedPersonAttendance(), items: calendarAttendanceBubbles.value, page: props.subPage,
  loading: dingtalkRestDaysLoading.value, scope: dingtalkRestDaysRequestKey }), async ({ userId, allowed, items, page, loading, scope }) => {
  const serial = ++calendarCityRequestSerial;
  calendarFirstCheckins.value = new Map();
  if (!userId || !allowed || loading || scope !== `${userId}:${calendarMonthValue()}`
    || !['crm-visit-calendar', 'crm-visit-stats'].includes(page)) return;
  const queue = [...items.entries()].filter(([date]) => !isFutureCalendarDay(date));
  async function worker() {
    while (queue.length && serial === calendarCityRequestSerial) {
      const [date, summary] = queue.shift();
      let result;
      try { result = { record: await loadCalendarCityAttendance(userId, date, `${summary.startTime}:${summary.endTime}`) }; }
      catch { result = { error: true }; }
      if (serial === calendarCityRequestSerial) calendarFirstCheckins.value = new Map([...calendarFirstCheckins.value, [date, result]]);
    }
  }
  await Promise.all(Array.from({ length: Math.min(3, queue.length) }, worker));
}, { immediate: true });
onBeforeUnmount(() => { calendarCityRequestSerial += 1; });

function calendarDayMarks(day) {
  if (!day) return [];
  const marks = [];
  const count = dayVisitCount(day);
  if (canViewSelectedPersonAttendance() && isAttendanceAbnormalDay(day)) {
    const confirmedNormal = isConfirmedNormalAttendanceAbnormalDay(day);
    marks.push({
      key: 'abnormal',
      text: '异',
      className: confirmedNormal
        ? 'border-gray-300 bg-gray-50 text-gray-500'
        : 'border-rose-300 bg-rose-50 text-rose-600',
      title: confirmedNormal
        ? '系统异常，已确认非异常'
        : '异常：过去工作日无拜访且公司打卡/请假不足8小时',
    });
  }
  if (count >= 4) {
    marks.push({ key: 'frequent', text: '勤', className: 'border-emerald-300 bg-emerald-50 text-emerald-600', title: '勤：当天拜访次数大于等于4次' });
  } else if (count === 1) {
    marks.push({ key: 'few', text: '少', className: 'border-amber-300 bg-amber-50 text-amber-600', title: '少：当天拜访次数为1次' });
  }
  return marks;
}

function dayDrawerItems(day) {
  const stats = [...(visitsByDay.value.get(calendarDateValue(day)) || [])].filter(isVisibleVisitStat);
  const details = [...(detailVisitsByDay.value.get(calendarDateValue(day)) || [])].filter(canShowVisitDetail);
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
  const matches = new Set();
  for (const candidate of candidates) {
    const userId = String(candidate?.userId || '').trim();
    if (!userId) continue;
    const candidateId = String(candidate?.id || '').trim();
    if (personId && (candidateId === personId || userId === personId)) return userId;
    const candidateName = String(candidate?.name || candidate?.rawName || '').trim();
    if (personName && candidateName === personName) matches.add(userId);
  }
  return matches.size === 1 ? [...matches][0] : '';
}

const selectedWorkLogEmployeeUserId = computed(() => workLogEmployeeUserId(selectedPerson.value));
const currentWorkLogUserId = computed(() => String(session.value?.userId || '').trim());
const commentHistoryOpen = ref(false);
const commentHistoryDate = ref('');
const commentHistoryRequest = ref(0);
const commentHistoryReturnedId = ref('');
const calendarCommentDays = ref({});
const calendarCommentError = ref('');
const salesProgressDays = ref({});
const salesProgressError = ref('');
const salesProgressDate = ref('');
const calendarCommentMonth = computed(() => `${ovYear.value}-${String(ovMonth.value + 1).padStart(2, '0')}`);
const calendarCommentsEnabled = computed(() => props.subPage === 'crm-visit-calendar' && canUseWorkLogs.value
  && !visitYearMode.value && Boolean(selectedWorkLogEmployeeUserId.value));
let calendarCommentSerial = 0;
let salesProgressSerial = 0;
async function loadCalendarSalesProgress(preserve = false) {
  const id = ++salesProgressSerial;
  if (!preserve) salesProgressDays.value = {};
  salesProgressError.value = '';
  if (!calendarCommentsEnabled.value) return;
  try {
    const data = await loadVisitSalesProgress({ employeeUserId: selectedWorkLogEmployeeUserId.value, month: calendarCommentMonth.value });
    if (id === salesProgressSerial) salesProgressDays.value = data.days || {};
  } catch (error) {
    if (id !== salesProgressSerial) return;
    if ([401, 403, 404].includes(error?.status)) salesProgressDays.value = {};
    salesProgressError.value = error?.status === 404 ? '当前服务暂未提供销售进展' : error?.message || '销售进展读取失败';
  }
}
function salesProgressLabel(row) {
  if (row.unit !== '万') return `${row.label} ${row.count}${row.unit}`;
  if (row.amount == null) return `${row.label} ${row.count}项 · 金额待补`;
  const amount = (Number(row.amount) / 10000).toLocaleString('zh-CN', { maximumFractionDigits: 2 });
  return `${row.label} ${amount}万${row.unknownAmounts ? ` · ${row.unknownAmounts}项待补` : ''}`;
}
async function loadCalendarComments(preserve = false) {
  const id = ++calendarCommentSerial;
  if (!preserve) calendarCommentDays.value = {};
  calendarCommentError.value = '';
  if (!calendarCommentsEnabled.value) return;
  try {
    const data = await loadWorkLogCommentCalendar({ employeeUserId: selectedWorkLogEmployeeUserId.value, month: calendarCommentMonth.value });
    if (id === calendarCommentSerial) calendarCommentDays.value = data.days || {};
  } catch (error) {
    if (id !== calendarCommentSerial) return;
    if ([401, 403, 404].includes(error?.status)) calendarCommentDays.value = {};
    calendarCommentError.value = error?.status === 404 ? '当前服务暂未提供评论数量' : error?.message || '评论数量读取失败';
  }
}
watch([calendarCommentsEnabled, selectedWorkLogEmployeeUserId, calendarCommentMonth, currentWorkLogUserId], () => {
  commentHistoryOpen.value = false;
  salesProgressDate.value = '';
  void loadCalendarComments();
  void loadCalendarSalesProgress();
}, { immediate: true });
function openCommentHistory(day = '') {
  if (!calendarCommentsEnabled.value) return;
  commentHistoryDate.value = day;
  commentHistoryReturnedId.value = '';
  commentHistoryRequest.value += 1;
  commentHistoryOpen.value = true;
}
function locateCalendarComment(comment) {
  if (!calendarCommentsEnabled.value || comment.employeeUserId !== selectedWorkLogEmployeeUserId.value) return;
  commentHistoryOpen.value = false;
  openWorkLog(selectedPerson.value, comment.workDate, null, null, 'log', comment);
}
function returnToCalendarComments() {
  commentHistoryReturnedId.value = workLogTarget.value?.commentTarget?.id || '';
  closeWorkLog();
  commentHistoryOpen.value = true;
  void loadCalendarComments(true);
}
function handleCalendarCommentRead(event) {
  if (event.detail?.employeeUserId === selectedWorkLogEmployeeUserId.value) void loadCalendarComments(true);
}
onMounted(() => window.addEventListener('crm-work-log-comments-read', handleCalendarCommentRead));
onBeforeUnmount(() => {
  calendarCommentSerial += 1;
  salesProgressSerial += 1;
  window.removeEventListener('crm-work-log-comments-read', handleCalendarCommentRead);
});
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
  return calendarDateValue(day);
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
  if (!canUseWorkLogs.value || !['crm-visit-calendar', 'crm-visit-stats'].includes(props.subPage)) return '';
  const employeeUserId = selectedWorkLogEmployeeUserId.value;
  if (!employeeUserId) return '';
  return `${employeeUserId}:${ovYear.value}-${String(ovMonth.value + 1).padStart(2, '0')}`;
});

const workLogSummaryByDate = computed(() => {
  if (!workLogMonthDataKey.value || workLogMonthDataKey.value !== workLogMonthRequestKey.value) return new Map();
  return new Map(workLogMonthItems.value.map(item => [String(item?.workDate || item?.date || '').slice(0, 10), item]));
});

function workLogDayKind(day) {
  const item = workLogSummaryByDate.value.get(workLogDateForDay(day));
  return logState(item);
}

function workLogDayButtonClass(day) {
  const kind = workLogDayKind(day);
  if (kind === 'submitted') return 'border-blue-200 bg-blue-50 text-blue-700 hover:bg-blue-100';
  return 'border-slate-200 bg-white text-slate-500 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700';
}

function calendarVisitCountVisible(day) {
  return !isFutureCalendarDay(day) && (!isCalendarNonWorkday(day) || dayVisitCount(day) > 0);
}

function calendarLogVisible(day) {
  if (isFutureCalendarDay(day) || !canUseWorkLogs.value) return false;
  if (!isCalendarNonWorkday(day)) return true;
  const item = workLogSummaryByDate.value.get(workLogDateForDay(day));
  return Boolean(item?.logId || item?.id || item?.submitted);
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
  const months = [...calendarVisibleMonths.value];
  if (workLogMonthDataKey.value !== requestKey) {
    workLogMonthItems.value = [];
    workLogMonthDataKey.value = '';
  }
  workLogMonthLoading.value = true;
  workLogMonthError.value = '';
  try {
    const results = await Promise.all(months.map(value => {
      const [year, month] = value.split('-').map(Number);
      return loadWorkLogMonthSummary({ employeeUserId, year, month });
    }));
    if (requestSerial !== workLogMonthRequestSerial || requestKey !== workLogMonthRequestKey.value) return;
    workLogMonthItems.value = results.flatMap(result => result.items || []);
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

function rememberWorkLogTrigger(event, fallbackTrigger = null) {
  const trigger = event?.currentTarget;
  const target = trigger instanceof HTMLElement && !trigger.matches('button, a[href], input, [tabindex]')
    ? trigger.querySelector('button') || trigger
    : trigger;
  workLogReturnFocus.value = target instanceof HTMLElement
    ? target
    : fallbackTrigger instanceof HTMLElement
      ? fallbackTrigger
      : null;
}

function openWorkLog(person, workDate, event = null, fallbackTrigger = null, initialRecordTab = 'log', commentTarget = null) {
  if (!canUseWorkLogs.value && initialRecordTab !== 'attendance') return;
  const employeeUserId = workLogEmployeeUserId(person);
  if (!employeeUserId || !workDate || workDate > calendarToday.value) return;
  rememberWorkLogTrigger(event, fallbackTrigger);
  workLogTarget.value = {
    employeeUserId,
    employeeName: String(person?.name || person?.rawName || employeeUserId).trim(),
    workDate,
    initialRecordTab,
    commentTarget,
  };
}

function closeWorkLog() {
  const returnFocus = workLogReturnFocus.value;
  workLogTarget.value = null;
  closeDayDrawer();
  workLogReturnFocus.value = null;
  nextTick(() => {
    if (returnFocus?.isConnected) returnFocus.focus({ preventScroll: true });
  });
}

const workLogTargetVisits = computed(() => {
  const target = workLogTarget.value;
  if (!target) return [];
  const byId = new Map();
  [...visitList.value, ...calendarDayDetailRows.value].forEach(visit => {
    if (!isVisibleVisitStat(visit) || !canShowVisitDetail(visit)) return;
    if (String(visit?.startTime || '').slice(0, 10) !== target.workDate) return;
    const visitUserId = String(visit?.visitorUserId || '').trim();
    const belongsToTarget = visitUserId
      ? visitUserId === target.employeeUserId
      : String(visit?.visitor || '').trim() === target.employeeName;
    if (!belongsToTarget) return;
    const key = visitIdentityKey(visit) || `${visit?.startTime || ''}:${visit?.customerName || ''}`;
    byId.set(key, visit);
  });
  return [...byId.values()].sort((left, right) => String(left?.startTime || '').localeCompare(String(right?.startTime || '')));
});

function handleWorkLogStatusChange(payload = {}) {
  const employeeUserId = String(payload?.employeeUserId || '').trim();
  const workDate = String(payload?.workDate || '').slice(0, 10);
  if (
    (!employeeUserId || employeeUserId === selectedWorkLogEmployeeUserId.value)
    && (!workDate || calendarVisibleMonths.value.includes(workDate.slice(0, 7)))
  ) {
    void refreshWorkLogMonthSummary();
    void loadCalendarComments(true);
    void loadCalendarSalesProgress(true);
  }
}

function dayDetailCacheKey(visitorUserId, dateText) {
  return `${String(visitorUserId || '').trim()}:${String(dateText || '').trim()}`;
}

function mergeCalendarDayDetails(items = []) {
  const byId = new Map(calendarDayDetailRows.value.map(item => [visitIdentityKey(item), item]));
  (Array.isArray(items) ? items : []).forEach(item => {
    const key = visitIdentityKey(item);
    if (key) byId.set(key, item);
  });
  calendarDayDetailRows.value = [...byId.values()];
}

function applyDrawerDayDetails(context, details = []) {
  if (drawerDay.value?.key !== context.key) return;
  const byId = new Map([...drawerDay.value.items, ...details].filter(item => visitMatchesDayContext(item, context))
    .map(item => [visitIdentityKey(item), item]));
  const items = [...byId.values()].filter(isVisibleVisitStat);
  const detailItems = items.filter(canShowVisitDetail);
  const total = Math.max(drawerDay.value.total, uniqueDailyCustomerVisits(items).length);
  drawerDay.value = {
    ...drawerDay.value,
    items,
    detailItems,
    total,
    hiddenCount: Math.max(0, total - uniqueDailyCustomerVisits(detailItems).length),
    detailsLoading: false,
    detailsError: '',
  };
}

async function fetchVisitDetailsForDay(day, context = null) {
  const visitorUserId = context?.employeeUserId || String(selectedPerson.value?.userId || selectedPerson.value?.id || '').trim();
  const dateText = context?.workDate || drawerDateValue(day);
  const key = dayDetailCacheKey(visitorUserId, dateText);
  if (!visitorUserId || !day) return [];
  if (calendarDayDetailCache.has(key)) return calendarDayDetailCache.get(key);
  if (calendarDayDetailInFlight.has(key)) return calendarDayDetailInFlight.get(key);
  const [year, month, dayText] = dateText.split('-');
  const request = loadVisits({
    visitorUserId,
    year,
    month,
    day: dayText,
    page: 1,
    pageSize: 200,
    includeMeta: 0,
  }).then(data => {
    const items = Array.isArray(data?.items) ? data.items : Array.isArray(data?.visits) ? data.visits : [];
    calendarDayDetailCache.set(key, items);
    if (calendarDayDetailCache.size > 80) {
      calendarDayDetailCache.delete(calendarDayDetailCache.keys().next().value);
    }
    mergeCalendarDayDetails(items);
    return items;
  }).finally(() => {
    calendarDayDetailInFlight.delete(key);
  });
  calendarDayDetailInFlight.set(key, request);
  return request;
}

const totalVisitsInMonth = computed(() => personMonthStatVisits.value.length);
const visitDays = computed(() => new Set(personMonthStatVisits.value.map(v => parseInt(v.startTime.slice(8, 10)))).size);

function selectCalendarWeek(week) {
  if (week && !calendarWeekDetails.value[week - 1]?.started) return;
  hideTooltip();
  calendarSelectedWeek.value = week;
}

// Day drawer
const drawerDay = ref(null);
const drawerDayVisitGroups = computed(() => groupDailyCustomerVisits(drawerDay.value?.detailItems || []));
const detailVisit = ref(null);
const statsDetailDrawerRef = ref(null);
const ovEditing = ref(false);
const ovEditPurpose = ref('');
const ovEditSummary = ref('');
const ovEditResult = ref('');
const ovConfirmAction = ref(null);
const drawerAttendance = ref([]);
const drawerLeaves = ref([]);
const drawerAttendanceLoading = ref(false);
const drawerAttendanceError = ref('');
const attendancePhotoPreviewUrl = ref('');
const photoPreviewTitle = ref('考勤图片');
const attendancePhotoDialogRef = ref(null);
let dayRecordRequestSerial = 0;
let drawerAttendanceRequestSerial = 0;

watch(attendancePhotoPreviewUrl, (url) => {
  if (url) nextTick(() => attendancePhotoDialogRef.value?.focus({ preventScroll: true }));
});

function drawerDateValue(day) {
  return calendarDateValue(day);
}

function canViewSelectedPersonAttendance() {
  return Boolean(props.crmPermission?.canViewAllVisits || props.crmPermission?.hasAttendancePermission);
}

async function loadDrawerAttendance(context) {
  const requestSerial = ++drawerAttendanceRequestSerial;
  const visitorUserId = context.employeeUserId;
  if (!visitorUserId || !context.workDate || !canViewSelectedPersonAttendance()) {
    drawerAttendance.value = [];
    drawerLeaves.value = [];
    drawerAttendanceLoading.value = false;
    drawerAttendanceError.value = '';
    return;
  }
  drawerAttendanceLoading.value = true;
  drawerAttendanceError.value = '';
  try {
    const data = await loadVisitAttendance({
      visitorUserId,
      date: context.workDate,
    });
    if (drawerAttendanceRequestSerial !== requestSerial || drawerDay.value?.key !== context.key) return;
    drawerAttendance.value = data.items || [];
    drawerLeaves.value = data.leaves || [];
  } catch (error) {
    if (drawerAttendanceRequestSerial !== requestSerial || drawerDay.value?.key !== context.key) return;
    drawerAttendance.value = [];
    drawerLeaves.value = [];
    drawerAttendanceError.value = error?.message || '考勤情况加载失败';
  } finally {
    if (drawerAttendanceRequestSerial === requestSerial) drawerAttendanceLoading.value = false;
  }
}

function visitMatchesDayContext(visit, context) {
  if (String(visit?.startTime || '').slice(0, 10) !== context.workDate) return false;
  const visitorUserId = String(visit?.visitorUserId || '').trim();
  return visitorUserId ? visitorUserId === context.employeeUserId : visit?.visitor === context.employeeName;
}

function handleRecordTabChange(tab) {
  if (tab !== 'attendance' || !workLogTarget.value) return;
  const context = { ...workLogTarget.value };
  context.key = dayDetailCacheKey(context.employeeUserId, context.workDate);
  if (drawerDay.value?.key === context.key) return;
  closeDayDrawer();
  const requestSerial = ++dayRecordRequestSerial;
  const day = context.workDate;
  const selectedDay = context.employeeUserId === selectedWorkLogEmployeeUserId.value
    && context.workDate === drawerDateValue(day);
  const items = selectedDay ? dayDrawerItems(day)
    : [...visitList.value, ...calendarDayDetailRows.value].filter(item => visitMatchesDayContext(item, context) && isVisibleVisitStat(item));
  const detailItems = items.filter(canShowVisitDetail);
  const total = selectedDay ? dayVisitCount(day) : uniqueDailyCustomerVisits(items).length;
  drawerDay.value = {
    key: context.key,
    employeeName: context.employeeName,
    day,
    items,
    detailItems,
    total,
    hiddenCount: Math.max(0, total - uniqueDailyCustomerVisits(detailItems).length),
    dateText: context.workDate,
    detailsLoading: true,
    detailsError: '',
  };
  void loadDrawerAttendance(context);
  fetchVisitDetailsForDay(day, context)
      .then(details => {
        if (dayRecordRequestSerial === requestSerial) applyDrawerDayDetails(context, details);
      })
      .catch(error => {
        if (dayRecordRequestSerial !== requestSerial || drawerDay.value?.key !== context.key) return;
        drawerDay.value = {
          ...drawerDay.value,
          detailsLoading: false,
          detailsError: error?.message || '拜访明细加载失败',
        };
      });
}

function openDayDrawer(day, event = null) {
  if (!day || isFutureCalendarDay(day)) return;
  openWorkLog(selectedPerson.value, drawerDateValue(day), event, null, canUseWorkLogs.value ? 'log' : 'attendance');
}

function closeDayDrawer() {
  dayRecordRequestSerial += 1;
  drawerAttendanceRequestSerial += 1;
  drawerDay.value = null;
  drawerAttendance.value = [];
  drawerLeaves.value = [];
  drawerAttendanceLoading.value = false;
  drawerAttendanceError.value = '';
  attendancePhotoPreviewUrl.value = '';
}

function openVisitDetail(v) {
  if (v?.statsOnly || v?.canOpenDetail === false) return;
  detailVisit.value = v;
  ovEditing.value = false;
  ovConfirmAction.value = null;
  if (!attendanceOnlyMode.value) {
    ensureVisitContacts(ovContactEditor, visitContactCustomerId(v), Array.isArray(v.contacts) ? v.contacts : null);
  }
}

function closeVisitDetail() {
  detailVisit.value = null;
  ovEditing.value = false;
  ovConfirmAction.value = null;
  resetContactEditor(ovContactEditor);
}

function startOvEdit() {
  if (!canEditVisitRecords.value) return;
  ovEditPurpose.value = detailVisit.value.purpose;
  ovEditSummary.value = detailVisit.value.summary || '';
  ovEditResult.value = detailVisit.value.result || '';
  ovConfirmAction.value = null;
  ensureVisitContacts(ovContactEditor, visitContactCustomerId(detailVisit.value), Array.isArray(detailVisit.value.contacts) ? detailVisit.value.contacts : null);
  ovEditing.value = true;
}

function saveOvEdit() {
  if (!canEditVisitRecords.value) return;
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
  ensureVisitContacts(ovContactEditor, visitContactCustomerId(detailVisit.value), Array.isArray(detailVisit.value.contacts) ? detailVisit.value.contacts : null);
}

// Tooltip state
const TOOLTIP_PREVIEW_LIMIT = 8;
const TOOLTIP_WIDTH = 360;
const TOOLTIP_MARGIN = 12;
const TOOLTIP_OFFSET = 12;
const TOOLTIP_HEADER_HEIGHT = 62;
const TOOLTIP_ROW_HEIGHT = 34;
const TOOLTIP_FOOTER_HEIGHT = 32;
const TOOLTIP_ABNORMAL_HEIGHT = 78;
const tooltip = ref({ visible: false, x: 0, y: 0, width: TOOLTIP_WIDTH, day: 0, items: [], total: 0, hiddenCount: 0, loading: false, error: '', abnormal: false, abnormalRemark: '', abnormalConfirmedNormal: false });

function tooltipViewportWidth() {
  const viewportWidth = window.innerWidth || TOOLTIP_WIDTH + TOOLTIP_MARGIN * 2;
  return Math.min(TOOLTIP_WIDTH, Math.max(160, viewportWidth - TOOLTIP_MARGIN * 2));
}

function tooltipPreviewLimit() {
  const viewportHeight = window.innerHeight || 600;
  const maxHeight = Math.max(120, viewportHeight - TOOLTIP_MARGIN * 2);
  const rowSpace = maxHeight - TOOLTIP_HEADER_HEIGHT - TOOLTIP_ABNORMAL_HEIGHT - TOOLTIP_FOOTER_HEIGHT;
  return Math.max(1, Math.min(TOOLTIP_PREVIEW_LIMIT, Math.floor(rowSpace / TOOLTIP_ROW_HEIGHT)));
}

function tooltipEstimatedHeight(rowCount, hiddenCount, hasAbnormal = false) {
  return TOOLTIP_HEADER_HEIGHT
    + (hasAbnormal ? TOOLTIP_ABNORMAL_HEIGHT : 0)
    + rowCount * TOOLTIP_ROW_HEIGHT
    + (hiddenCount ? TOOLTIP_FOOTER_HEIGHT : 0);
}

function clampTooltipPosition(clientX, clientY, rowCount, hiddenCount, hasAbnormal = false) {
  const viewportWidth = window.innerWidth || TOOLTIP_WIDTH + TOOLTIP_MARGIN * 2;
  const viewportHeight = window.innerHeight || 600;
  const width = tooltipViewportWidth();
  const height = Math.min(
    tooltipEstimatedHeight(rowCount, hiddenCount, hasAbnormal),
    Math.max(120, viewportHeight - TOOLTIP_MARGIN * 2),
  );
  const maxX = Math.max(TOOLTIP_MARGIN, viewportWidth - width - TOOLTIP_MARGIN);
  const maxY = Math.max(TOOLTIP_MARGIN, viewportHeight - height - TOOLTIP_MARGIN);
  return {
    x: Math.min(Math.max(clientX + TOOLTIP_OFFSET, TOOLTIP_MARGIN), maxX),
    y: Math.min(Math.max(clientY + TOOLTIP_OFFSET, TOOLTIP_MARGIN), maxY),
    width,
  };
}

function showTooltip(e, day) {
  const total = dayVisitCount(day);
  const abnormal = canViewSelectedPersonAttendance() && isAttendanceAbnormalDay(day);
  if (!total && !abnormal) return;
  const abnormalRemark = abnormal ? calendarAbnormalRemark(day) : '';
  const abnormalConfirmedNormal = abnormal && isConfirmedNormalAttendanceAbnormalDay(day);
  const detailItems = uniqueDailyCustomerVisits(dayDrawerItems(day).filter(canShowVisitDetail));
  const items = detailItems.slice(0, tooltipPreviewLimit());
  const hiddenCount = Math.max(0, total - items.length);
  const position = clampTooltipPosition(e.clientX, e.clientY, items.length, hiddenCount, abnormal);
  const needsDetails = items.length < total;
  tooltip.value = {
    visible: true,
    x: position.x,
    y: position.y,
    width: position.width,
    day,
    items,
    total,
    hiddenCount,
    loading: needsDetails,
    error: '',
    abnormal,
    abnormalRemark,
    abnormalConfirmedNormal,
  };
  if (needsDetails) {
    fetchVisitDetailsForDay(day)
      .then(() => {
        if (!tooltip.value.visible || tooltip.value.day !== day) return;
        const nextItems = uniqueDailyCustomerVisits(dayDrawerItems(day).filter(canShowVisitDetail)).slice(0, tooltipPreviewLimit());
	        tooltip.value = {
	          ...tooltip.value,
	          items: nextItems,
	          hiddenCount: Math.max(0, total - nextItems.length),
	          loading: false,
	          error: '',
	          abnormal,
	          abnormalRemark,
	          abnormalConfirmedNormal,
	        };
      })
      .catch(error => {
        if (!tooltip.value.visible || tooltip.value.day !== day) return;
        tooltip.value = {
          ...tooltip.value,
          loading: false,
          error: error?.message || '拜访明细加载失败',
        };
      });
  }
}

function visitTimeText(visit) {
  const text = String(visit?.startTime || '').trim();
  return text.length >= 16 ? text.slice(11, 16) : '';
}
function hideTooltip() { tooltip.value = { ...tooltip.value, visible: false }; }

function shouldShowCalendarTooltip(day) {
  if (!day || isFutureCalendarDay(day)) return false;
  return Boolean(dayVisitCount(day) || (canViewSelectedPersonAttendance() && isAttendanceAbnormalDay(day)));
}

function attendanceTagClass(label) {
  const normalized = String(label || '').trim().toLowerCase();
  if (normalized === 'late' || normalized === '迟到') return 'bg-amber-50 text-amber-700 border-amber-200';
  if (normalized === 'early' || normalized === '早退') return 'bg-rose-50 text-rose-700 border-rose-200';
  if (normalized === 'normal' || normalized === '正常') return 'bg-emerald-50 text-emerald-700 border-emerald-200';
  return 'bg-slate-100 text-slate-600 border-slate-200';
}

function attendanceLabelText(label) {
  const normalized = String(label || '').trim().toLowerCase();
  if (normalized === 'normal') return '正常';
  if (normalized === 'late') return '迟到';
  if (normalized === 'early') return '早退';
  return label || '-';
}

function attendanceClockText(value) {
  const text = String(value || '').trim();
  if (!text) return '-';
  return text.length >= 5 ? text.slice(0, 5) : text;
}

function attendanceTypeText(record) {
  if (record?.isCorrection) return record?.sourceTypeLabel || '补卡';
  return record?.attendanceTypeLabel || '-';
}

function attendanceTypeClass(record) {
  if (record?.isCorrection) return 'bg-orange-50 text-orange-700';
  return 'bg-violet-50 text-violet-700';
}

function shouldShowOutsideAttendanceFields(record) {
  const type = String(record?.attendanceType || record?.attendanceTypeLabel || '').trim();
  return type === 'outside'
    || type === '外勤';
}

function attendancePhotoUrl(record) {
  return normalizePhotoUrl(record?.outsidePhotoUrl);
}

function openAttendancePhotoPreview(record) {
  const url = attendancePhotoUrl(record);
  if (!url) return;
  photoPreviewTitle.value = '考勤图片';
  attendancePhotoPreviewUrl.value = url;
}

function openVisitPhotoPreview(visit) {
  const url = visitPhotoUrl(visit);
  if (!url) return;
  photoPreviewTitle.value = '拜访图片';
  attendancePhotoPreviewUrl.value = url;
}

function leaveTimeText(record) {
  if (!record) return '-';
  const startDate = String(record.startDate || '').trim();
  const endDate = String(record.endDate || '').trim();
  const startClock = String(record.startClock || '').trim();
  const endClock = String(record.endClock || '').trim();
  if (startDate && endDate && startDate !== endDate) {
    return `${record.startTime || '-'} 至 ${record.endTime || '-'}`;
  }
  if (startClock || endClock) return `${startClock || '-'} - ${endClock || '-'}`;
  return `${record.startTime || '-'} 至 ${record.endTime || '-'}`;
}

function leaveDurationText(record) {
  return String(record?.durationLabel || '').trim();
}

function selectRankPerson(sp) {
  rankPersonSelectionIsManual = true;
  selectedPerson.value = resolveRankPerson(sp);
  if (rankSearch.value.trim()) {
    rankSearch.value = '';
  }
  queueCalendarNonWorkdaysLoad();
  const userId = String(selectedPerson.value?.userId || selectedPerson.value?.id || '').trim();
  if (userId && !visitYearMode.value) {
    nextTick(() => runSelectedUserTodayAttendanceSync(userId));
  }
}

function normalizePersonKey(person) {
  return String(person?.userId || person?.id || person?.name || '').trim();
}

function resolveRankPerson(person) {
  const key = normalizePersonKey(person);
  if (!key) return person || null;
  const match = rankPeopleSource.value.find(item => normalizePersonKey(item) === key);
  if (match || person.userId || person.id) return match || person;
  const matches = rankPeopleSource.value.filter(item => item.name === person.name);
  return matches.length === 1 ? matches[0] : person;
}

function syncSelectedPersonWithRankings(people) {
  const ranked = Array.isArray(people) ? people : [];
  if (!ranked.length) {
    selectedPerson.value = null;
    return;
  }
  const currentKey = normalizePersonKey(selectedPerson.value);
  const currentStillVisible = currentKey && ranked.some(person => normalizePersonKey(person) === currentKey);
  if (rankPersonSelectionIsManual && currentStillVisible) return;
  rankPersonSelectionIsManual = false;
  const currentEmployee = findCurrentEmployee() || currentSessionEmployeeFallback();
  const currentEmployeeKey = String(session.value?.userId || '').trim();
  const currentName = String(currentEmployee?.name || session.value?.name || session.value?.nick || '').trim();
  const currentEmployeeRanked = ranked.find(person => (
    (currentEmployeeKey && normalizePersonKey(person) === currentEmployeeKey)
    || (!currentEmployeeKey && currentName && person.name === currentName)
  )) || null;
  const nextPerson = currentEmployeeRanked || ranked[0];
  if (normalizePersonKey(nextPerson) === currentKey) return;
  selectedPerson.value = resolveRankPerson(nextPerson);
  queueCalendarNonWorkdaysLoad();
}

function visitPhotos(visit) {
  if (!visit) return [];
  if (Array.isArray(visit.photos)) return visit.photos;
  if (Array.isArray(visit.images)) return visit.images;
  if (Array.isArray(visit.photoUrls)) return visit.photoUrls;
  if (visit.photo) return [visit.photo];
  if (visit.photoUrl) return [visit.photoUrl];
  return [];
}

function visitPhotoLabel(visit) {
  const photo = visitPhotos(visit)[0];
  if (!photo) return '暂无凭证';
  if (typeof photo === 'string') return photo.split('/').pop() || photo;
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

function visitPhotoUrl(visit) {
  const photo = visitPhotos(visit)[0];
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
const visitRecordTableRef = ref(null);

const availableYears = computed(() => [...new Set(visitList.value.map(v => v.startTime.slice(0, 4)))].sort());
const listDaysInMonth = computed(() => listFilterYear.value && listFilterMonth.value ? new Date(Number(listFilterYear.value), Number(listFilterMonth.value), 0).getDate() : 31);
const allDepts = computed(() => sortDepartmentNamesByOrder([...new Set(crmEnabledSalespeople.value.flatMap(employee => (
  employee.departments?.length ? employee.departments.map(department => department.name) : [employee.group]
)).filter(Boolean))], crmDepartmentOrderMap.value));
const statsDepts = computed(() => {
  if (allEnabledCrmDepartmentNames.value.length) return allEnabledCrmDepartmentNames.value;
  const seen = new Set();
  visitStatsList.value.forEach(visit => departmentNamesForVisit(visit).forEach(dept => seen.add(dept)));
  return sortDepartmentNamesByOrder([...seen], crmDepartmentOrderMap.value);
});
const allCustomerNames = computed(() => [...new Set(visitList.value.map(v => v.customerName))]);
const allVisitorNames = computed(() => sortPersonNamesByDepartmentOrder(crmEnabledSalespeople.value.map(s => s.name)));
function getVisitCustomer(visit) {
  return customerList.value.find(c => c.id === visit.customerId || c.name === visit.customerName);
}

async function openCustomerDetailFromVisit(visit) {
  if (attendanceOnlyMode.value || visit?.canViewCustomer !== true || !visit.customerId) return;
  visitCustomerOpenFailure.value = null;
  try {
    const customer = await loadCustomer(visit.customerId);
    if (!customer?.id) throw new Error('客户不存在或无权查看');
    if (listDetail.value?.id !== visit.id && detailVisit.value?.id !== visit.id) return;
    customerList.value = [customer, ...customerList.value.filter(item => item.id !== customer.id)];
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
  return filterEmployeeOptions(visitorFilterOptions.value, q, crmEnabledSalespeople.value);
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
  if (!event.target?.closest?.('[data-attendance-settings-filter]')) {
    attendanceSettingsFilterOpen.value = '';
  }
  if (!event.target?.closest?.('[data-stats-date-picker]')) {
    rankDatePickerOpen.value = false;
  }
  if (!event.target?.closest?.('[data-stats-dept-picker]')) {
    rankDeptPickerOpen.value = false;
  }
}

function handleGlobalFilterDismiss() {
  openHeaderFilter.value = '';
  attendanceSettingsFilterOpen.value = '';
  rankDatePickerOpen.value = false;
  rankDeptPickerOpen.value = false;
}

function handleLoginSessionChange(event) {
  session.value = event?.detail?.session || loadLoginSession() || {};
}

onMounted(() => {
  document.addEventListener('mousedown', closeHeaderFilterOnOutside);
  window.addEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleLoginSessionChange);
});

onBeforeUnmount(() => {
  rankingWorkdaysDisposed = true;
  rankingWorkdayQueue = [];
  window.clearTimeout(rankingWorkdayRetryTimer);
  document.removeEventListener('mousedown', closeHeaderFilterOnOutside);
  window.removeEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleLoginSessionChange);
  window.clearInterval(todayAttendanceSyncTicker);
  clearUserTodayAttendancePollTimers();
  window.clearTimeout(dingtalkRestDaysPrefetchTimer);
  window.clearTimeout(attendanceSettingsSaveTimer);
  window.clearTimeout(abnormalClickTipTimer);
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
  const normalDepts = depts.filter(dept => dept !== UNASSIGNED_DEPARTMENT_LABEL);
  const oldNormalDepts = oldDepts.filter(dept => dept !== UNASSIGNED_DEPARTMENT_LABEL);
  const wasAllSelected = oldDepts.length > 0
    && oldNormalDepts.length > 0
    && !selectedGroups.value.includes(UNASSIGNED_DEPARTMENT_LABEL)
    && selectedGroups.value.filter(dept => dept !== UNASSIGNED_DEPARTMENT_LABEL).length === oldNormalDepts.length
    && oldNormalDepts.every(dept => selectedGroups.value.includes(dept));
  const next = selectedGroups.value.filter(dept => depts.includes(dept));
  const normalizedNext = next.includes(UNASSIGNED_DEPARTMENT_LABEL)
    ? [UNASSIGNED_DEPARTMENT_LABEL]
    : next.filter(dept => dept !== UNASSIGNED_DEPARTMENT_LABEL);
  if (
    normalizedNext.length !== selectedGroups.value.length
    || normalizedNext.some((dept, index) => dept !== selectedGroups.value[index])
  ) {
    selectedGroups.value = normalizedNext;
  }
  if ((!rankDepartmentsInitialized.value || wasAllSelected) && normalDepts.length) {
    selectedGroups.value = [...normalDepts];
    rankDepartmentsInitialized.value = true;
  }
  if (!normalDepts.length && !depts.includes(UNASSIGNED_DEPARTMENT_LABEL)) {
    selectedGroups.value = [];
    rankDeptPickerOpen.value = false;
    rankDepartmentsInitialized.value = false;
  }
}, { immediate: true });

watch([
  filteredRankings,
  () => String(session.value?.userId || '').trim(),
  () => session.value?.name || session.value?.nick || '',
  () => props.subPage,
], ([people, userId, , subPage], [, previousUserId, , previousSubPage] = []) => {
  if (userId !== previousUserId || subPage !== previousSubPage) {
    rankPersonSelectionIsManual = false;
  }
  syncSelectedPersonWithRankings(people);
}, { immediate: true });

watch([() => props.subPage, abnormalDepartmentPeople], () => {
  if (props.subPage !== 'crm-visit-abnormal') return;
  syncAbnormalSelectedPerson();
}, { immediate: true });

watch([
  () => props.subPage,
  () => abnormalMonthValue(),
  () => abnormalDepartmentPeople.value.map(normalizePersonKey).join('|'),
], () => {
  if (props.subPage !== 'crm-visit-abnormal') return;
  loadAbnormalCountsData();
}, { immediate: true });

watch([
  () => props.subPage,
  abnormalSelectedPersonKey,
  () => abnormalMonthValue(),
], () => {
  if (props.subPage !== 'crm-visit-abnormal') return;
  loadAbnormalDatesData();
}, { immediate: true });

watch(abnormalSelectedDate, () => {
  if (props.subPage !== 'crm-visit-abnormal') return;
  loadAbnormalDayDetails();
});

watch(() => selectedPerson.value?.userId || selectedPerson.value?.id || '', userId => {
  todayAttendanceSyncTriggeredAt.value = '';
  todayAttendanceSyncStatus.value = '';
  userTodayAttendanceSyncRequestKey = '';
  clearUserTodayAttendancePollTimers();
  if (userId) {
    loadSelectedUserTodayAttendanceSyncStatus(userId);
  }
}, { immediate: true });

watch([
  () => selectedPerson.value?.userId || selectedPerson.value?.id || '',
  () => calendarMonthValue(),
], () => {
  hideTooltip();
  queueCalendarNonWorkdaysLoad();
}, { immediate: true });

watch(workLogMonthRequestKey, () => {
  void refreshWorkLogMonthSummary();
}, { immediate: true });

watch(activeSalespeople, () => {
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
  if (attendanceOnlyMode.value) return;
  ensureVisitContacts(listContactEditor, visitContactCustomerId(v), Array.isArray(v.contacts) ? v.contacts : null);
}

function closeListDetail() {
  listDetail.value = null;
  listEditing.value = false;
  listConfirmAction.value = null;
  resetContactEditor(listContactEditor);
}

function startListEdit() {
  if (!canEditVisitRecords.value) return;
  listEditPurpose.value = listDetail.value.purpose;
  listEditSummary.value = listDetail.value.summary || '';
  listEditResult.value = listDetail.value.result || '';
  listConfirmAction.value = null;
  ensureVisitContacts(listContactEditor, visitContactCustomerId(listDetail.value), Array.isArray(listDetail.value.contacts) ? listDetail.value.contacts : null);
  listEditing.value = true;
}

function saveListEdit() {
  if (!canEditVisitRecords.value) return;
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
  ensureVisitContacts(listContactEditor, visitContactCustomerId(listDetail.value), Array.isArray(listDetail.value.contacts) ? listDetail.value.contacts : null);
}

async function handleListDetailUpdate({ id, updates, onSaved }) {
  if (!canEditVisitRecords.value) return;
  try {
    const saved = await handleUpdate(id, updates);
    if (listDetail.value?.id === id) {
      listDetail.value = saved;
    }
    visitRecordTableRef.value?.refresh?.();
    onSaved?.(saved);
  } catch (error) {
    window.alert(error?.message || '拜访记录保存失败');
  }
}

async function handleListDelete(id) {
  try {
    await handleDelete(id);
    closeListDetail();
    visitRecordTableRef.value?.refresh?.();
  } catch (error) {
    window.alert(error?.message || '拜访记录删除失败');
  }
}

async function handleListRestore(id) {
  try {
    const saved = await handleRestore(id);
    if (saved && listDetail.value?.id === id) {
      listDetail.value = saved;
    }
    visitRecordTableRef.value?.refresh?.();
  } catch (error) {
    window.alert(error?.message || '拜访记录恢复失败');
  }
}

async function handleStatsDetailUpdate({ id, updates, onSaved }) {
  if (!canEditVisitRecords.value) return;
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

async function handleStatsDetailDelete(id) {
  try {
    await handleDelete(id);
  } catch (error) {
    window.alert(error?.message || '拜访记录删除失败');
  }
}

async function handleStatsDetailRestore(id) {
  try {
    await handleRestore(id);
  } catch (error) {
    window.alert(error?.message || '拜访记录恢复失败');
  }
}

function getVisitorDept(visitorName) {
  return primaryDepartmentNameForVisitor(visitorName) || '-';
}

// ===== STATS =====
const statsYear = ref(now.getFullYear());
const statsYears = computed(() => [...new Set(visitStatsList.value.map(v => v.startTime.slice(0, 4)))].sort());
const visibleDepts = ref(new Set());
const showCompany = ref(true);
const highlightedDept = ref(null);
let deptHighlightTimer = null;
let deptLongPressed = false;

const visitViewMode = ref('stats');
const visitViewModeOptions = [
  { value: 'stats', label: '统计视图' },
  { value: 'company', label: '公司视图' },
  { value: 'group', label: '小组视图' },
];
const visitStatsPeriod = ref('day');
const visitStatsPeriodOptions = [
  { value: 'year', label: '当年' },
  { value: 'month', label: '当月' },
  { value: 'week', label: '当周' },
  { value: 'day', label: '当天' },
];
const groupYear = ref(now.getFullYear());
const selectedGroup = ref('');
const groupMembers = computed(() => {
  const names = new Set();
  effectiveVisitStatsList.value
    .filter(visit => visitBelongsToDepartment(visit, selectedGroup.value))
    .forEach(visit => {
      const name = String(visit.visitor || '').trim();
      if (name) names.add(name);
    });
  rankPeopleSource.value
    .filter(person => departmentNamesForPerson(person).includes(selectedGroup.value))
    .forEach(person => {
      const name = String(person.name || '').trim();
      if (name) names.add(name);
    });
  return sortPersonNamesByDepartmentOrder([...names]);
});
const visiblePersons = ref(new Set());
const showGroupAll = ref(true);
const highlightedPerson = ref(null);
let personHighlightTimer = null;
let personLongPressed = false;

const attendanceSettingsSnapshot = ref('');
const attendanceSettingsTemplate = ref(null);
const attendanceSettingsTemplateSnapshot = ref('');
const attendanceSettingsDepartments = ref([]);
const attendanceSettingsGroups = ref([]);
const attendanceSettingsDeptFilter = ref('');
const attendanceSettingsPersonFilter = ref('');
const attendanceSettingsFilterOpen = ref('');
const attendanceSettingsDeptSearch = ref('');
const attendanceSettingsPersonSearch = ref('');
const attendanceSettingsDeptSearchInput = ref(null);
const attendanceSettingsPersonSearchInput = ref(null);
const attendanceSettingsFilterActiveIndex = reactive({ dept: 0, person: 0 });
const attendanceSettingsLoading = ref(false);
const attendanceSettingsSaving = ref(false);
const attendanceSettingsEditing = ref(false);
const attendanceSettingsTemplateModalOpen = ref(false);
const attendanceBaseTemplates = ref([]);
const attendanceBaseTemplatesLoading = ref(false);
const attendanceBaseTemplateSaving = ref(false);
const attendanceBaseTemplateError = ref('');
const attendanceBaseTemplateSavedMessage = ref('');
const attendanceBaseTemplateSelectedId = ref('');
const attendanceBaseTemplateDraft = ref(null);
const attendanceBaseTemplateDraftSnapshot = ref('');
const attendanceBaseTemplateDialog = ref(null);
const attendanceBaseTemplateCloseButton = ref(null);
const attendanceBaseTemplateNameInput = ref(null);
const attendanceBaseTemplateDiscardConfirmOpen = ref(false);
const attendanceBaseTemplateDiscardDialog = ref(null);
const attendanceBaseTemplateDiscardCancelButton = ref(null);
const attendanceBaseTemplateDeleteConfirmOpen = ref(false);
const attendanceBaseTemplateDeleteDialog = ref(null);
const attendanceBaseTemplateDeleteCancelButton = ref(null);
let attendanceBaseTemplateDialogTrigger = null;
let attendanceBaseTemplateDiscardTrigger = null;
let attendanceBaseTemplateDeleteTrigger = null;
let attendanceBaseTemplatePendingAction = null;
const attendanceSettingsTemplateMode = ref(false);
const attendanceSettingsCloseConfirmOpen = ref(false);
const attendanceSettingsError = ref('');
const attendanceSettingsSavedMessage = ref('');
let attendanceSettingsSaveTimer = null;
const attendanceSettingsYear = ref(now.getFullYear());
const attendanceSettingsMonths = ref([]);
const attendanceSettingsDrawerOpen = ref(false);
const attendanceSettingsActiveMonth = ref(null);

const attendanceSettingsYearOptions = computed(() => {
  const currentYear = new Date().getFullYear();
  const years = new Set([currentYear - 1, currentYear, currentYear + 1, Number(attendanceSettingsYear.value)]);
  statsYears.value.forEach(year => years.add(Number(year)));
  return [...years].filter(Boolean).sort((left, right) => right - left);
});

const attendanceSettingsMonthCards = computed(() => {
  const byMonth = new Map((attendanceSettingsMonths.value || []).map(item => [Number(item.month), item]));
  return Array.from({ length: 12 }, (_, index) => {
    const month = index + 1;
    const source = byMonth.get(month) || {};
    const minRequired = Number(source.minRequiredVisitCount || 0);
    const maxRequired = Number(source.maxRequiredVisitCount || 0);
    return {
      month,
      configured: Boolean(source.configured),
      configuredCount: Number(source.configuredCount || 0),
      unrequiredCount: Number(source.unrequiredCount || 0),
      achievedCount: Number(source.achievedCount || 0),
      underachievedCount: Number(source.underachievedCount || 0),
      minRequiredVisitCount: minRequired,
      maxRequiredVisitCount: maxRequired,
      targetLabel: minRequired === maxRequired ? String(minRequired) : `${minRequired}-${maxRequired}`,
      updatedAt: source.updatedAt || '',
    };
  });
});

const attendanceSettingsActiveMonthLabel = computed(() => {
  if (attendanceSettingsTemplateMode.value) return '考勤设置';
  const month = Number(attendanceSettingsActiveMonth.value || 0);
  return month ? `${attendanceSettingsYear.value}年${month}月` : `${attendanceSettingsYear.value}年`;
});

function isCurrentAttendanceSettingsMonth(month) {
  const today = new Date();
  return Number(attendanceSettingsYear.value) === today.getFullYear()
    && Number(month) === today.getMonth() + 1;
}

function normalizeAttendanceClock(value) {
  const raw = String(value || '').trim().slice(0, 5);
  return /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(raw) ? raw : '';
}

function normalizeAttendanceRanges(value) {
  const source = Array.isArray(value)
    ? value
    : String(value || '')
      .split(/[;；,，\n]+/)
      .map(item => {
        const parts = String(item || '').trim().split(/\s*(?:-|~|至|到)\s*/);
        return { start: parts[0] || '', end: parts[1] || '' };
      });
  const ranges = source
    .map(item => ({
      start: normalizeAttendanceClock(item?.start || item?.startTime || item?.from),
      end: normalizeAttendanceClock(item?.end || item?.endTime || item?.to),
    }))
    .filter(item => item.start || item.end);
  if (!ranges.length) return [];
  return ranges.map(item => ({
    start: item.start,
    end: item.end,
  }));
}

function serializeAttendanceRanges(ranges = []) {
  return (Array.isArray(ranges) ? ranges : [])
    .map(item => ({
      start: normalizeAttendanceClock(item?.start),
      end: normalizeAttendanceClock(item?.end),
    }))
    .filter(item => item.start && item.end)
    .map(item => `${item.start}-${item.end}`)
    .join(';');
}

function hasInvalidTimeRanges(row, key) {
  const ranges = Array.isArray(row?.[key]) ? row[key] : [];
  return ranges.some(item => Boolean(item.start || item.end) && !(normalizeAttendanceClock(item.start) && normalizeAttendanceClock(item.end)));
}

function hasInvalidAttendanceSettingsRanges(row) {
  return hasInvalidTimeRanges(row, 'attendanceRanges') || hasInvalidTimeRanges(row, 'nonAttendanceRanges');
}

function normalizeAttendanceSettingsRow(row = {}) {
  const attendanceRanges = normalizeAttendanceRanges(row.attendanceRanges || row.attendanceTime);
  const nonAttendanceRanges = normalizeAttendanceRanges(row.nonAttendanceRanges || row.nonAttendanceTime);
  return {
    ...employeeSearchFields(row),
    id: String(row.id || `${row.departmentId || row.deptId || ''}:${row.userId || row.employeeId || ''}`),
    departmentId: String(row.departmentId || row.deptId || ''),
    department: String(row.department || row.dept || ''),
    userId: String(row.userId || row.employeeId || ''),
    businessperson: String(row.businessperson || row.salesperson || row.name || ''),
    isDepartmentManager: Boolean(row.isDepartmentManager),
    attendanceEnabled: row.attendanceEnabled !== false,
    noAttendance: row.noAttendance === true || row.isBuiltinGroup === true,
    excludeFromVisitStats: row.excludeFromVisitStats === true,
    attendanceRanges,
    attendanceTime: serializeAttendanceRanges(attendanceRanges),
    nonAttendanceRanges,
    nonAttendanceTime: serializeAttendanceRanges(nonAttendanceRanges),
    requiredVisitCount: Math.max(0, Number.parseInt(row.requiredVisitCount, 10) || 0),
    attendanceGroupId: String(row.attendanceGroupId || ''),
    attendanceGroupName: String(row.attendanceGroupName || ''),
    hasPersonalTemplate: Boolean(row.hasPersonalTemplate),
    templateAttendanceTime: String(row.templateAttendanceTime || ''),
    templateNonAttendanceTime: String(row.templateNonAttendanceTime || ''),
    templateRequiredVisitCount: Math.max(0, Number.parseInt(row.templateRequiredVisitCount, 10) || 0),
  };
}

function normalizeAttendanceSettingsTemplate(row = {}) {
  const attendanceRanges = normalizeAttendanceRanges(row.attendanceRanges || row.attendanceTime);
  const nonAttendanceRanges = normalizeAttendanceRanges(row.nonAttendanceRanges || row.nonAttendanceTime);
  return {
    id: 'attendance-default-template',
    isTemplate: true,
    department: '分组',
    businessperson: '新增成员默认',
    attendanceRanges,
    attendanceTime: serializeAttendanceRanges(attendanceRanges),
    nonAttendanceRanges,
    nonAttendanceTime: serializeAttendanceRanges(nonAttendanceRanges),
    requiredVisitCount: Math.max(0, Number.parseInt(row.requiredVisitCount, 10) || 0),
  };
}

function attendanceSettingsTemplatePayload(row = attendanceSettingsTemplate.value) {
  const source = row || normalizeAttendanceSettingsTemplate();
  return {
    attendanceTime: serializeAttendanceRanges(source.attendanceRanges),
    nonAttendanceTime: serializeAttendanceRanges(source.nonAttendanceRanges),
    requiredVisitCount: Math.max(0, Number.parseInt(source.requiredVisitCount, 10) || 0),
  };
}

function normalizeAttendanceBaseTemplate(row = {}) {
  const attendanceRanges = normalizeAttendanceRanges(row.attendanceTimeRanges || row.attendanceRanges || row.attendanceTime);
  const nonAttendanceRanges = normalizeAttendanceRanges(row.nonAttendanceTimeRanges || row.nonAttendanceRanges || row.nonAttendanceTime);
  return {
    id: String(row.id || ''),
    name: String(row.name || '').trim(),
    isDefault: Boolean(row.isDefault),
    isBuiltin: Boolean(row.isBuiltin),
    attendanceRanges,
    attendanceTime: serializeAttendanceRanges(attendanceRanges),
    nonAttendanceRanges,
    nonAttendanceTime: serializeAttendanceRanges(nonAttendanceRanges),
    requiredVisitCount: Math.max(0, Number.parseInt(row.requiredVisitCount, 10) || 0),
    createdAt: String(row.createdAt || ''),
    updatedAt: String(row.updatedAt || ''),
  };
}

function attendanceBaseTemplatePayload(row = attendanceBaseTemplateDraft.value) {
  const source = row || normalizeAttendanceBaseTemplate();
  const attendanceTimeRanges = normalizeAttendanceRanges(source.attendanceRanges);
  const nonAttendanceTimeRanges = normalizeAttendanceRanges(source.nonAttendanceRanges);
  return {
    name: String(source.name || '').trim(),
    attendanceTimeRanges,
    nonAttendanceTimeRanges,
    attendanceTime: serializeAttendanceRanges(attendanceTimeRanges),
    nonAttendanceTime: serializeAttendanceRanges(nonAttendanceTimeRanges),
    requiredVisitCount: Math.max(0, Number.parseInt(source.requiredVisitCount, 10) || 0),
  };
}

function attendanceBaseTemplateSignature(row = attendanceBaseTemplateDraft.value) {
  return JSON.stringify(attendanceBaseTemplatePayload(row));
}

const attendanceBaseTemplateDirty = computed(() => (
  Boolean(attendanceBaseTemplateDraftSnapshot.value)
  && attendanceBaseTemplateSignature() !== attendanceBaseTemplateDraftSnapshot.value
));

watch(attendanceBaseTemplateDirty, dirty => {
  if (dirty) attendanceBaseTemplateSavedMessage.value = '';
});

const selectedAttendanceBaseTemplate = computed(() => (
  attendanceBaseTemplates.value.find(item => item.id === attendanceBaseTemplateSelectedId.value) || null
));
const attendanceBaseTemplateReadonly = computed(() => Boolean(attendanceBaseTemplateDraft.value?.isBuiltin));

function attendanceBaseTemplateTimeSummary(template) {
  const ranges = normalizeAttendanceRanges(template?.attendanceRanges || template?.attendanceTime);
  return ranges.length
    ? ranges.map(item => `${item.start}-${item.end}`).join('，')
    : '无考勤时段';
}

function attendanceSettingsPayload(rows = attendanceSettingsRows.value) {
  return rows.map(row => {
    const identity = {
      departmentId: row.departmentId,
      userId: row.userId,
      attendanceEnabled: true,
    };
    if (attendanceSettingsTemplateMode.value) {
      return {
        ...identity,
        attendanceGroupId: String(row.attendanceGroupId || ''),
      };
    }
    return {
      ...identity,
      attendanceTime: serializeAttendanceRanges(row.attendanceRanges),
      nonAttendanceTime: serializeAttendanceRanges(row.nonAttendanceRanges),
      requiredVisitCount: Math.max(0, Number.parseInt(row.requiredVisitCount, 10) || 0),
    };
  });
}

function attendanceSettingsSignature(rows = attendanceSettingsRows.value) {
  return JSON.stringify(attendanceSettingsPayload(rows));
}

const attendanceSettingsDirty = computed(() => (
  Boolean(attendanceSettingsSnapshot.value)
  && attendanceSettingsSignature() !== attendanceSettingsSnapshot.value
));

const attendanceSettingsTemplateDirty = computed(() => (
  Boolean(attendanceSettingsTemplateSnapshot.value)
  && JSON.stringify(attendanceSettingsTemplatePayload()) !== attendanceSettingsTemplateSnapshot.value
));

const attendanceSettingsColumnCount = computed(() => {
  if (attendanceSettingsTemplateMode.value) return 6;
  return attendanceSettingsEditing.value ? 5 : 4;
});
const attendanceSettingsTableMinWidth = computed(() => {
  if (attendanceSettingsTemplateMode.value) return '1280px';
  return attendanceSettingsEditing.value ? '1180px' : '900px';
});

function setAttendanceSettingsGroups(items = []) {
  attendanceSettingsGroups.value = (Array.isArray(items) ? items : []).map(normalizeAttendanceBaseTemplate);
}

function attendanceSettingsGroupForRow(row) {
  const groupId = String(row?.attendanceGroupId || '');
  if (!groupId) return null;
  return attendanceSettingsGroups.value.find(group => group.id === groupId) || null;
}

function attendanceSettingsGroupName(row) {
  return attendanceSettingsGroupForRow(row)?.name || row?.attendanceGroupName || '未选择分组';
}

function attendanceSettingsDisplayRanges(row, key) {
  if (attendanceSettingsTemplateMode.value) {
    const group = attendanceSettingsGroupForRow(row);
    if (group) return key === 'nonAttendanceRanges' ? group.nonAttendanceRanges : group.attendanceRanges;
  }
  return Array.isArray(row?.[key]) ? row[key] : [];
}

function attendanceSettingsDisplayRequiredVisitCount(row) {
  if (attendanceSettingsTemplateMode.value) {
    const group = attendanceSettingsGroupForRow(row);
    if (group) return group.requiredVisitCount;
  }
  return Math.max(0, Number.parseInt(row?.requiredVisitCount, 10) || 0);
}

function updateAttendanceSettingsGroup(row, groupId) {
  if (!canEditAttendanceSettings.value || !attendanceSettingsTemplateMode.value) return;
  const normalizedId = String(groupId || '');
  const group = attendanceSettingsGroups.value.find(item => item.id === normalizedId) || null;
  row.attendanceGroupId = normalizedId;
  row.attendanceGroupName = group?.name || '';
  attendanceSettingsSavedMessage.value = '';
}

const attendanceSettingsDeptOptions = computed(() => {
  const source = attendanceSettingsDepartments.value.length
    ? attendanceSettingsDepartments.value
    : enabledCrmDepartments.value;
  return normalizeCrmDepartments(source);
});

const attendanceSettingsPersonOptions = computed(() => (
  [...new Set(attendanceSettingsRows.value
    .filter(row => !attendanceSettingsDeptFilter.value || row.departmentId === attendanceSettingsDeptFilter.value)
    .map(row => row.businessperson)
    .filter(Boolean))]
    .sort((left, right) => left.localeCompare(right, 'zh-Hans-CN'))
));

const attendanceSettingsDeptFilterOptions = computed(() => (
  attendanceSettingsDeptOptions.value.map(department => ({
    value: department.id,
    label: department.name,
  })).filter(option => option.value || option.label)
));

const attendanceSettingsPersonFilterOptions = computed(() => (
  attendanceSettingsPersonOptions.value.map(name => ({
    value: name,
    label: name,
  }))
));

const filteredAttendanceSettingsDeptFilterOptions = computed(() => {
  const q = attendanceSettingsDeptSearch.value.trim().toLowerCase();
  return attendanceSettingsDeptFilterOptions.value.filter(option => (
    !q
    || option.label.toLowerCase().includes(q)
    || option.value.toLowerCase().includes(q)
  ));
});

const filteredAttendanceSettingsPersonFilterOptions = computed(() => {
  const q = attendanceSettingsPersonSearch.value.trim().toLowerCase();
  return filterEmployeeOptions(attendanceSettingsPersonFilterOptions.value, q, attendanceSettingsRows.value);
});

const filteredAttendanceSettingsRows = computed(() => (
  attendanceSettingsRows.value.filter(row => (
    !attendanceSettingsDeptFilter.value || row.departmentId === attendanceSettingsDeptFilter.value
  )).filter(row => (
    !attendanceSettingsPersonFilter.value || row.businessperson === attendanceSettingsPersonFilter.value
  ))
));

const groupedAttendanceSettingsRows = computed(() => {
  const groups = [];
  const byDepartment = new Map();
  filteredAttendanceSettingsRows.value.forEach(row => {
    const key = row.departmentId || row.department || 'unknown';
    if (!byDepartment.has(key)) {
      const group = {
        departmentId: row.departmentId,
        department: row.department || '-',
        rows: [],
      };
      byDepartment.set(key, group);
      groups.push(group);
    }
    byDepartment.get(key).rows.push(row);
  });
  return groups;
});

function attendanceSettingsOptionsFor(key) {
  if (key === 'dept') return filteredAttendanceSettingsDeptFilterOptions.value;
  if (key === 'person') return filteredAttendanceSettingsPersonFilterOptions.value;
  return [];
}

function clampAttendanceSettingsFilterActiveIndex(key) {
  const options = attendanceSettingsOptionsFor(key);
  attendanceSettingsFilterActiveIndex[key] = options.length
    ? Math.min(Math.max(attendanceSettingsFilterActiveIndex[key] || 0, 0), options.length - 1)
    : 0;
}

function resetAttendanceSettingsFilterActiveIndex(key) {
  attendanceSettingsFilterActiveIndex[key] = 0;
  resetKeyboardMenuScroll();
}

function attendanceSettingsFilterLabel(value, options, fallback) {
  return options.find(option => option.value === value)?.label || fallback;
}

function focusAttendanceSettingsFilterSearch(key) {
  nextTick(() => {
    const input = key === 'dept'
      ? attendanceSettingsDeptSearchInput.value
      : attendanceSettingsPersonSearchInput.value;
    input?.focus?.();
    input?.select?.();
  });
}

function toggleAttendanceSettingsFilter(key) {
  if (attendanceSettingsFilterOpen.value !== key) {
    if (key === 'dept') attendanceSettingsDeptSearch.value = '';
    if (key === 'person') attendanceSettingsPersonSearch.value = '';
  }
  attendanceSettingsFilterOpen.value = attendanceSettingsFilterOpen.value === key ? '' : key;
  if (attendanceSettingsFilterOpen.value === key) {
    resetAttendanceSettingsFilterActiveIndex(key);
    focusAttendanceSettingsFilterSearch(key);
  }
}

function setAttendanceSettingsFilter(key, value) {
  if (key === 'dept') {
    attendanceSettingsDeptFilter.value = value;
    attendanceSettingsDeptSearch.value = '';
  }
  if (key === 'person') {
    attendanceSettingsPersonFilter.value = value;
    attendanceSettingsPersonSearch.value = '';
  }
  attendanceSettingsFilterOpen.value = '';
}

function clearAttendanceSettingsFilter(key) {
  setAttendanceSettingsFilter(key, '');
}

function onAttendanceSettingsFilterSearchKeydown(event, key) {
  if (!['ArrowDown', 'ArrowUp', 'Enter'].includes(event.key)) return;
  const options = attendanceSettingsOptionsFor(key);
  if (!options.length) return;
  clampAttendanceSettingsFilterActiveIndex(key);
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    attendanceSettingsFilterActiveIndex[key] = Math.min(
      options.length - 1,
      (attendanceSettingsFilterActiveIndex[key] || 0) + 1,
    );
    keepKeyboardHighlightVisible(event, attendanceSettingsFilterActiveIndex[key]);
    return;
  }
  if (event.key === 'ArrowUp') {
    event.preventDefault();
    attendanceSettingsFilterActiveIndex[key] = Math.max(
      0,
      (attendanceSettingsFilterActiveIndex[key] || 0) - 1,
    );
    keepKeyboardHighlightVisible(event, attendanceSettingsFilterActiveIndex[key]);
    return;
  }
  event.preventDefault();
  setAttendanceSettingsFilter(key, options[attendanceSettingsFilterActiveIndex[key] || 0].value);
}

async function loadAttendanceSettingsOverview() {
  attendanceSettingsLoading.value = true;
  attendanceSettingsError.value = '';
  attendanceSettingsSavedMessage.value = '';
  try {
    const data = await loadAttendanceGroupSettings({ year: attendanceSettingsYear.value });
    attendanceSettingsMonths.value = Array.isArray(data.months) ? data.months : [];
    attendanceSettingsTemplate.value = normalizeAttendanceSettingsTemplate(data.template || {});
    attendanceSettingsDepartments.value = normalizeCrmDepartments(data.departments || []);
    setAttendanceSettingsGroups(data.attendanceGroups || []);
    attendanceSettingsTemplateSnapshot.value = JSON.stringify(attendanceSettingsTemplatePayload());
  } catch (error) {
    attendanceSettingsError.value = error?.message || '考勤组设置概览加载失败';
  } finally {
    attendanceSettingsLoading.value = false;
  }
}

let attendanceTargetRequest = 0;
async function loadAttendanceSettingsTargetData(year = ovYear.value, month = ovMonth.value + 1) {
  const sequence = ++attendanceTargetRequest;
  attendanceTargetsMonth.value = ''; attendanceTargetsError.value = '';
  try {
    const data = await loadAttendanceGroupSettings({ year, month });
    if (sequence !== attendanceTargetRequest) return;
    attendanceSettingsRows.value = (data.items || []).map(normalizeAttendanceSettingsRow);
    attendanceSettingsTemplate.value = normalizeAttendanceSettingsTemplate(data.template || attendanceSettingsTemplate.value || {});
    setAttendanceSettingsGroups(data.attendanceGroups || attendanceSettingsGroups.value);
    attendanceSettingsTemplateSnapshot.value = JSON.stringify(attendanceSettingsTemplatePayload());
    attendanceTargetsMonth.value = `${year}-${String(month).padStart(2, '0')}`;
  } catch (error) {
    if (sequence === attendanceTargetRequest) {
      attendanceSettingsRows.value = [];
      attendanceTargetsError.value = error?.message || '拜访要求加载失败';
    }
  }
}

async function loadAttendanceSettingsData(month = attendanceSettingsActiveMonth.value || new Date().getMonth() + 1) {
  const normalizedMonth = Math.max(1, Math.min(12, Number(month || 1)));
  attendanceSettingsActiveMonth.value = normalizedMonth;
  attendanceSettingsTemplateMode.value = false;
  attendanceSettingsDrawerOpen.value = true;
  attendanceSettingsCloseConfirmOpen.value = false;
  attendanceSettingsLoading.value = true;
  attendanceSettingsError.value = '';
  attendanceSettingsSavedMessage.value = '';
  try {
    const data = await loadAttendanceGroupSettings({ year: attendanceSettingsYear.value, month: normalizedMonth });
    attendanceSettingsRows.value = (data.items || []).map(normalizeAttendanceSettingsRow);
    attendanceSettingsTemplate.value = normalizeAttendanceSettingsTemplate(data.template || attendanceSettingsTemplate.value || {});
    attendanceSettingsDepartments.value = normalizeCrmDepartments(data.departments || attendanceSettingsDepartments.value);
    setAttendanceSettingsGroups(data.attendanceGroups || attendanceSettingsGroups.value);
    attendanceSettingsSnapshot.value = attendanceSettingsSignature();
    attendanceSettingsTemplateSnapshot.value = JSON.stringify(attendanceSettingsTemplatePayload());
    attendanceSettingsEditing.value = false;
    attendanceSettingsDeptFilter.value = '';
    attendanceSettingsPersonFilter.value = '';
  } catch (error) {
    attendanceSettingsError.value = error?.message || '考勤组设置加载失败';
  } finally {
    attendanceSettingsLoading.value = false;
  }
}

async function loadAttendanceSettingsTemplateData() {
  attendanceSettingsActiveMonth.value = null;
  attendanceSettingsTemplateMode.value = true;
  attendanceSettingsDrawerOpen.value = true;
  attendanceSettingsCloseConfirmOpen.value = false;
  attendanceSettingsLoading.value = true;
  attendanceSettingsError.value = '';
  attendanceSettingsSavedMessage.value = '';
  try {
    const data = await loadAttendanceGroupSettings({ year: attendanceSettingsYear.value, templateOnly: 1 });
    attendanceSettingsRows.value = (data.items || []).map(normalizeAttendanceSettingsRow);
    attendanceSettingsTemplate.value = normalizeAttendanceSettingsTemplate(data.template || attendanceSettingsTemplate.value || {});
    attendanceSettingsDepartments.value = normalizeCrmDepartments(data.departments || attendanceSettingsDepartments.value);
    setAttendanceSettingsGroups(data.attendanceGroups || attendanceSettingsGroups.value);
    attendanceSettingsSnapshot.value = attendanceSettingsSignature();
    attendanceSettingsTemplateSnapshot.value = JSON.stringify(attendanceSettingsTemplatePayload());
    attendanceSettingsEditing.value = true;
    attendanceSettingsDeptFilter.value = '';
    attendanceSettingsPersonFilter.value = '';
  } catch (error) {
    attendanceSettingsError.value = error?.message || '考勤设置加载失败';
  } finally {
    attendanceSettingsLoading.value = false;
  }
}

function closeAttendanceSettingsDrawer() {
  if (attendanceSettingsDirty.value) {
    attendanceSettingsCloseConfirmOpen.value = true;
    return;
  }
  forceCloseAttendanceSettingsDrawer();
}

function forceCloseAttendanceSettingsDrawer() {
  if (attendanceSettingsTemplateModalOpen.value) {
    forceCloseAttendanceSettingsBaseTemplateModal();
  }
  attendanceSettingsCloseConfirmOpen.value = false;
  attendanceSettingsDrawerOpen.value = false;
  attendanceSettingsTemplateMode.value = false;
  attendanceSettingsEditing.value = false;
  attendanceSettingsError.value = '';
  attendanceSettingsSavedMessage.value = '';
}

function cancelAttendanceSettingsCloseConfirm() {
  attendanceSettingsCloseConfirmOpen.value = false;
}

function discardAttendanceSettingsAndClose() {
  forceCloseAttendanceSettingsDrawer();
}

async function saveAndCloseAttendanceSettingsDrawer() {
  if (attendanceSettingsSaving.value) return;
  await saveAttendanceSettingsData();
  if (!attendanceSettingsError.value && !attendanceSettingsDirty.value) {
    forceCloseAttendanceSettingsDrawer();
  }
}

const attendanceBaseTemplateFocusableSelector = [
  'button:not([disabled])',
  'input:not([disabled])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[href]',
  '[tabindex]:not([tabindex="-1"])',
].join(', ');

function attendanceBaseTemplateFocusableElements(container) {
  return [...(container?.querySelectorAll(attendanceBaseTemplateFocusableSelector) || [])]
    .filter(element => !element.closest('[inert]') && element.getClientRects().length);
}

function constrainAttendanceBaseTemplateDialogFocus(event, container) {
  if (event.key !== 'Tab') return;
  const focusable = attendanceBaseTemplateFocusableElements(container);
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

function focusAttendanceBaseTemplateDialog() {
  nextTick(() => {
    if (!attendanceSettingsTemplateModalOpen.value) return;
    const target = attendanceBaseTemplateNameInput.value
      || attendanceBaseTemplateCloseButton.value
      || attendanceBaseTemplateDialog.value;
    target?.focus?.({ preventScroll: true });
  });
}

function handleAttendanceBaseTemplateDialogKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    requestCloseAttendanceSettingsBaseTemplateModal();
    return;
  }
  constrainAttendanceBaseTemplateDialogFocus(event, attendanceBaseTemplateDialog.value);
}

function handleAttendanceBaseTemplateDiscardKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    cancelAttendanceBaseTemplateDiscard();
    return;
  }
  constrainAttendanceBaseTemplateDialogFocus(event, attendanceBaseTemplateDiscardDialog.value);
}

function handleAttendanceBaseTemplateDeleteKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    cancelAttendanceBaseTemplateDelete();
    return;
  }
  constrainAttendanceBaseTemplateDialogFocus(event, attendanceBaseTemplateDeleteDialog.value);
}

function setAttendanceBaseTemplateDraft(template) {
  const normalized = normalizeAttendanceBaseTemplate(template || {});
  attendanceBaseTemplateSelectedId.value = normalized.id;
  attendanceBaseTemplateDraft.value = normalized;
  attendanceBaseTemplateDraftSnapshot.value = attendanceBaseTemplateSignature(normalized);
  attendanceBaseTemplateError.value = '';
  attendanceBaseTemplateSavedMessage.value = '';
}

function syncAttendanceBaseTemplateCollection(data = {}, preferredId = '') {
  attendanceBaseTemplates.value = (Array.isArray(data.items) ? data.items : []).map(normalizeAttendanceBaseTemplate);
  setAttendanceSettingsGroups(attendanceBaseTemplates.value);
  setAttendanceSettingsGroups(attendanceBaseTemplates.value);
  const nextId = String(preferredId || data.defaultTemplateId || '').trim();
  const selected = attendanceBaseTemplates.value.find(item => item.id === nextId)
    || attendanceBaseTemplates.value.find(item => item.isDefault)
    || attendanceBaseTemplates.value[0]
    || null;
  if (selected) {
    setAttendanceBaseTemplateDraft(selected);
  } else {
    startNewAttendanceBaseTemplate();
  }
  const defaultTemplate = attendanceBaseTemplates.value.find(item => item.isDefault)
    || attendanceBaseTemplates.value.find(item => item.id === String(data.defaultTemplateId || ''));
  if (defaultTemplate) {
    attendanceSettingsTemplate.value = normalizeAttendanceSettingsTemplate(defaultTemplate);
    attendanceSettingsTemplateSnapshot.value = JSON.stringify(attendanceSettingsTemplatePayload());
  }
}

function startNewAttendanceBaseTemplate() {
  const source = attendanceBaseTemplates.value.find(item => item.isDefault)
    || attendanceSettingsTemplate.value
    || normalizeAttendanceSettingsTemplate();
  const draft = normalizeAttendanceBaseTemplate({
    ...source,
    id: '',
    name: '',
    isDefault: false,
    isBuiltin: false,
  });
  attendanceBaseTemplateSelectedId.value = '';
  attendanceBaseTemplateDraft.value = draft;
  attendanceBaseTemplateDraftSnapshot.value = attendanceBaseTemplateSignature(draft);
  attendanceBaseTemplateError.value = '';
  attendanceBaseTemplateSavedMessage.value = '';
  nextTick(() => {
    attendanceBaseTemplateNameInput.value?.focus?.();
    attendanceBaseTemplateNameInput.value?.select?.();
  });
}

function forceCloseAttendanceSettingsBaseTemplateModal({ restoreFocus = true } = {}) {
  const trigger = attendanceBaseTemplateDialogTrigger;
  attendanceSettingsTemplateModalOpen.value = false;
  attendanceBaseTemplateDiscardConfirmOpen.value = false;
  attendanceBaseTemplateDeleteConfirmOpen.value = false;
  attendanceBaseTemplateError.value = '';
  attendanceBaseTemplateSavedMessage.value = '';
  attendanceBaseTemplateSelectedId.value = '';
  attendanceBaseTemplateDraft.value = null;
  attendanceBaseTemplateDraftSnapshot.value = '';
  attendanceBaseTemplatePendingAction = null;
  attendanceBaseTemplateDialogTrigger = null;
  attendanceBaseTemplateDiscardTrigger = null;
  attendanceBaseTemplateDeleteTrigger = null;
  if (restoreFocus) {
    nextTick(() => {
      if (trigger?.isConnected) trigger.focus({ preventScroll: true });
    });
  }
}

function requestAttendanceBaseTemplateAction(action) {
  if (attendanceBaseTemplateSaving.value) return;
  if (attendanceBaseTemplateDirty.value) {
    attendanceBaseTemplatePendingAction = action;
    attendanceBaseTemplateDiscardTrigger = document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
    attendanceBaseTemplateDiscardConfirmOpen.value = true;
    nextTick(() => attendanceBaseTemplateDiscardCancelButton.value?.focus?.({ preventScroll: true }));
    return;
  }
  action();
}

function requestCloseAttendanceSettingsBaseTemplateModal() {
  requestAttendanceBaseTemplateAction(forceCloseAttendanceSettingsBaseTemplateModal);
}

function requestSelectAttendanceBaseTemplate(template) {
  if (!template || template.id === attendanceBaseTemplateSelectedId.value) return;
  requestAttendanceBaseTemplateAction(() => setAttendanceBaseTemplateDraft(template));
}

function requestNewAttendanceBaseTemplate() {
  if (!attendanceBaseTemplateDraft.value?.id) return;
  requestAttendanceBaseTemplateAction(startNewAttendanceBaseTemplate);
}

function cancelAttendanceBaseTemplateDiscard() {
  const trigger = attendanceBaseTemplateDiscardTrigger;
  attendanceBaseTemplateDiscardConfirmOpen.value = false;
  attendanceBaseTemplatePendingAction = null;
  attendanceBaseTemplateDiscardTrigger = null;
  nextTick(() => {
    if (trigger?.isConnected) trigger.focus({ preventScroll: true });
    else focusAttendanceBaseTemplateDialog();
  });
}

function confirmAttendanceBaseTemplateDiscard() {
  const pendingAction = attendanceBaseTemplatePendingAction;
  attendanceBaseTemplateDiscardConfirmOpen.value = false;
  attendanceBaseTemplatePendingAction = null;
  attendanceBaseTemplateDiscardTrigger = null;
  pendingAction?.();
  focusAttendanceBaseTemplateDialog();
}

async function openAttendanceSettingsBaseTemplateModal(event) {
  if (attendanceBaseTemplatesLoading.value) return;
  attendanceBaseTemplateDialogTrigger = event?.currentTarget instanceof HTMLElement
    ? event.currentTarget
    : document.activeElement;
  attendanceSettingsTemplateModalOpen.value = true;
  nextTick(() => attendanceBaseTemplateDialog.value?.focus?.({ preventScroll: true }));
  attendanceSettingsSavedMessage.value = '';
  attendanceBaseTemplateError.value = '';
  attendanceBaseTemplateSavedMessage.value = '';
  attendanceBaseTemplatesLoading.value = true;
  try {
    const data = await loadAttendanceGroupTemplates();
    syncAttendanceBaseTemplateCollection(data, attendanceBaseTemplateSelectedId.value);
  } catch (error) {
    attendanceBaseTemplateError.value = error?.message || '考勤分组加载失败';
  } finally {
    attendanceBaseTemplatesLoading.value = false;
    focusAttendanceBaseTemplateDialog();
  }
}

async function saveAttendanceBaseTemplateDraft() {
  if (!canEditAttendanceSettings.value || !attendanceBaseTemplateDraft.value || attendanceBaseTemplateSaving.value || attendanceBaseTemplateReadonly.value) return;
  const payload = attendanceBaseTemplatePayload();
  if (!payload.name) {
    attendanceBaseTemplateError.value = '请填写分组名称';
    nextTick(() => attendanceBaseTemplateNameInput.value?.focus?.());
    return;
  }
  if (hasInvalidAttendanceSettingsRanges(attendanceBaseTemplateDraft.value)) {
    attendanceBaseTemplateError.value = '考勤时间段/非考勤时间段需填写开始和结束时间';
    return;
  }
  attendanceBaseTemplateSaving.value = true;
  attendanceBaseTemplateError.value = '';
  try {
    const draftId = attendanceBaseTemplateDraft.value.id;
    const data = draftId
      ? await updateAttendanceGroupTemplate(draftId, payload)
      : await createAttendanceGroupTemplate(payload);
    const createdId = String(data.item?.id || '').trim();
    syncAttendanceBaseTemplateCollection(data, draftId || createdId);
    attendanceSettingsSavedMessage.value = '考勤分组已保存';
    attendanceBaseTemplateSavedMessage.value = '分组已保存';
  } catch (error) {
    attendanceBaseTemplateError.value = error?.message || '考勤分组保存失败';
  } finally {
    attendanceBaseTemplateSaving.value = false;
  }
}

async function markAttendanceBaseTemplateAsDefault() {
  const template = selectedAttendanceBaseTemplate.value;
  if (!template || template.isDefault || attendanceBaseTemplateDirty.value || attendanceBaseTemplateSaving.value) return;
  attendanceBaseTemplateSaving.value = true;
  attendanceBaseTemplateError.value = '';
  try {
    const data = await setDefaultAttendanceGroupTemplate(template.id);
    syncAttendanceBaseTemplateCollection(data, template.id);
    attendanceSettingsSavedMessage.value = '默认分组已更新';
    attendanceBaseTemplateSavedMessage.value = '已设为默认分组';
  } catch (error) {
    attendanceBaseTemplateError.value = error?.message || '默认分组设置失败';
  } finally {
    attendanceBaseTemplateSaving.value = false;
  }
}

function requestDeleteAttendanceBaseTemplate(event) {
  const template = selectedAttendanceBaseTemplate.value;
  if (!template || template.isBuiltin || template.isDefault || attendanceBaseTemplates.value.length <= 1 || attendanceBaseTemplateDirty.value) return;
  attendanceBaseTemplateDeleteTrigger = event?.currentTarget instanceof HTMLElement
    ? event.currentTarget
    : document.activeElement;
  attendanceBaseTemplateDeleteConfirmOpen.value = true;
  nextTick(() => attendanceBaseTemplateDeleteCancelButton.value?.focus?.({ preventScroll: true }));
}

function cancelAttendanceBaseTemplateDelete() {
  const trigger = attendanceBaseTemplateDeleteTrigger;
  attendanceBaseTemplateDeleteConfirmOpen.value = false;
  attendanceBaseTemplateDeleteTrigger = null;
  nextTick(() => {
    if (trigger?.isConnected) trigger.focus({ preventScroll: true });
    else focusAttendanceBaseTemplateDialog();
  });
}

async function confirmDeleteAttendanceBaseTemplate() {
  const template = selectedAttendanceBaseTemplate.value;
  if (!template || template.isBuiltin || template.isDefault || attendanceBaseTemplateSaving.value) return;
  attendanceBaseTemplateSaving.value = true;
  attendanceBaseTemplateError.value = '';
  try {
    const data = await deleteAttendanceGroupTemplate(template.id);
    attendanceBaseTemplateDeleteConfirmOpen.value = false;
    attendanceBaseTemplateDeleteTrigger = null;
    syncAttendanceBaseTemplateCollection(data);
    attendanceSettingsSavedMessage.value = '考勤分组已删除';
    attendanceBaseTemplateSavedMessage.value = '分组已删除';
    focusAttendanceBaseTemplateDialog();
  } catch (error) {
    attendanceBaseTemplateDeleteConfirmOpen.value = false;
    attendanceBaseTemplateDeleteTrigger = null;
    attendanceBaseTemplateError.value = error?.message || '考勤分组删除失败';
    focusAttendanceBaseTemplateDialog();
  } finally {
    attendanceBaseTemplateSaving.value = false;
  }
}

function applyAttendanceSettingsTemplateToRows() {
  if (!canEditAttendanceSettings.value || !attendanceSettingsTemplate.value) return;
  const templatePayload = attendanceSettingsTemplatePayload();
  attendanceSettingsRows.value = attendanceSettingsRows.value.map(row => {
    const hasPersonalTemplate = Boolean(row.hasPersonalTemplate);
    const personalRequiredVisitCount = Number.parseInt(row.templateRequiredVisitCount, 10);
    const rowTemplate = {
      attendanceTime: hasPersonalTemplate ? row.templateAttendanceTime : templatePayload.attendanceTime,
      nonAttendanceTime: hasPersonalTemplate ? row.templateNonAttendanceTime : templatePayload.nonAttendanceTime,
      requiredVisitCount: hasPersonalTemplate && Number.isFinite(personalRequiredVisitCount)
        ? personalRequiredVisitCount
        : templatePayload.requiredVisitCount,
    };
    return normalizeAttendanceSettingsRow({
      ...row,
      attendanceRanges: normalizeAttendanceRanges(rowTemplate.attendanceTime),
      attendanceTime: rowTemplate.attendanceTime,
      nonAttendanceRanges: normalizeAttendanceRanges(rowTemplate.nonAttendanceTime),
      nonAttendanceTime: rowTemplate.nonAttendanceTime,
      requiredVisitCount: rowTemplate.requiredVisitCount,
    });
  });
  attendanceSettingsSavedMessage.value = '';
  attendanceSettingsEditing.value = true;
}

function normalizeRequiredVisitCount(row) {
  if (!canEditAttendanceSettings.value) return;
  row.requiredVisitCount = Math.max(0, Number.parseInt(row.requiredVisitCount, 10) || 0);
  attendanceSettingsSavedMessage.value = '';
}

function updateAttendanceRange(row, index, key, value) {
  if (!canEditAttendanceSettings.value) return;
  const ranges = Array.isArray(row.attendanceRanges) ? row.attendanceRanges : [];
  if (!ranges[index]) ranges[index] = { start: '', end: '' };
  ranges[index][key] = String(value || '').slice(0, 5);
  row.attendanceRanges = ranges;
  row.attendanceTime = serializeAttendanceRanges(ranges);
  attendanceSettingsSavedMessage.value = '';
}

function addAttendanceRange(row) {
  if (!canEditAttendanceSettings.value) return;
  const ranges = Array.isArray(row.attendanceRanges) ? row.attendanceRanges : [];
  row.attendanceRanges = [...ranges, { start: '', end: '' }];
  row.attendanceTime = serializeAttendanceRanges(row.attendanceRanges);
  attendanceSettingsSavedMessage.value = '';
}

function removeAttendanceRange(row, index) {
  if (!canEditAttendanceSettings.value) return;
  const ranges = Array.isArray(row.attendanceRanges) ? [...row.attendanceRanges] : [];
  ranges.splice(index, 1);
  row.attendanceRanges = ranges;
  row.attendanceTime = serializeAttendanceRanges(row.attendanceRanges);
  attendanceSettingsSavedMessage.value = '';
}

function updateNonAttendanceRange(row, index, key, value) {
  if (!canEditAttendanceSettings.value) return;
  const ranges = Array.isArray(row.nonAttendanceRanges) ? row.nonAttendanceRanges : [];
  if (!ranges[index]) ranges[index] = { start: '', end: '' };
  ranges[index][key] = String(value || '').slice(0, 5);
  row.nonAttendanceRanges = ranges;
  row.nonAttendanceTime = serializeAttendanceRanges(ranges);
  attendanceSettingsSavedMessage.value = '';
}

function addNonAttendanceRange(row) {
  if (!canEditAttendanceSettings.value) return;
  const ranges = Array.isArray(row.nonAttendanceRanges) ? row.nonAttendanceRanges : [];
  row.nonAttendanceRanges = [...ranges, { start: '', end: '' }];
  row.nonAttendanceTime = serializeAttendanceRanges(row.nonAttendanceRanges);
  attendanceSettingsSavedMessage.value = '';
}

function removeNonAttendanceRange(row, index) {
  if (!canEditAttendanceSettings.value) return;
  const ranges = Array.isArray(row.nonAttendanceRanges) ? [...row.nonAttendanceRanges] : [];
  ranges.splice(index, 1);
  row.nonAttendanceRanges = ranges;
  row.nonAttendanceTime = serializeAttendanceRanges(row.nonAttendanceRanges);
  attendanceSettingsSavedMessage.value = '';
}

function updateRequiredVisitCount(row, value) {
  if (!canEditAttendanceSettings.value) return;
  row.requiredVisitCount = Math.max(0, Number.parseInt(value, 10) || 0);
  attendanceSettingsSavedMessage.value = '';
}

function scheduleAttendanceSettingsSave() {
  if (!canEditAttendanceSettings.value) return;
  if (!attendanceSettingsRows.value.length) return;
  window.clearTimeout(attendanceSettingsSaveTimer);
  attendanceSettingsSaveTimer = window.setTimeout(() => {
    saveAttendanceSettingsData();
  }, 500);
}

async function saveAttendanceSettingsData() {
  window.clearTimeout(attendanceSettingsSaveTimer);
  if (!canEditAttendanceSettings.value) {
    attendanceSettingsEditing.value = false;
    attendanceSettingsTemplateModalOpen.value = false;
    attendanceSettingsError.value = '';
    attendanceSettingsSavedMessage.value = '';
    return;
  }
  if (!attendanceSettingsDirty.value && attendanceSettingsSnapshot.value) {
    attendanceSettingsEditing.value = false;
    attendanceSettingsSavedMessage.value = '';
    attendanceSettingsError.value = '';
    return;
  }
  if (!attendanceSettingsTemplateMode.value && (hasInvalidAttendanceSettingsRanges(attendanceSettingsTemplate.value) || attendanceSettingsRows.value.some(hasInvalidAttendanceSettingsRanges))) {
    attendanceSettingsError.value = '考勤时间段/非考勤时间段需填写开始和结束时间';
    return;
  }
  attendanceSettingsSaving.value = true;
  attendanceSettingsError.value = '';
  attendanceSettingsSavedMessage.value = '';
  try {
    const options = attendanceSettingsTemplateMode.value
      ? { year: attendanceSettingsYear.value, templateOnly: true }
      : { year: attendanceSettingsYear.value, month: Number(attendanceSettingsActiveMonth.value || 0) };
    const data = await saveAttendanceGroupSettings(attendanceSettingsPayload(), null, options);
    attendanceSettingsRows.value = (data.items || []).map(normalizeAttendanceSettingsRow);
    attendanceSettingsTemplate.value = normalizeAttendanceSettingsTemplate(data.template || attendanceSettingsTemplatePayload());
    attendanceSettingsDepartments.value = normalizeCrmDepartments(data.departments || attendanceSettingsDepartments.value);
    setAttendanceSettingsGroups(data.attendanceGroups || attendanceSettingsGroups.value);
    attendanceSettingsSnapshot.value = attendanceSettingsSignature();
    attendanceSettingsTemplateSnapshot.value = JSON.stringify(attendanceSettingsTemplatePayload());
    const savedMessage = attendanceSettingsTemplateMode.value ? '考勤设置已保存' : '已保存';
    attendanceSettingsEditing.value = attendanceSettingsTemplateMode.value;
    attendanceSettingsTemplateModalOpen.value = false;
    await loadAttendanceSettingsOverview();
    attendanceSettingsSavedMessage.value = savedMessage;
    if (props.subPage === 'crm-visit-calendar' || props.subPage === 'crm-visit-stats') {
      await loadAttendanceSettingsTargetData();
    }
  } catch (error) {
    attendanceSettingsError.value = error?.message || '考勤组设置保存失败';
  } finally {
    attendanceSettingsSaving.value = false;
  }
}

function cancelAttendanceSettingsEdit() {
  window.clearTimeout(attendanceSettingsSaveTimer);
  if (attendanceSettingsTemplateSnapshot.value) {
    try {
      attendanceSettingsTemplate.value = normalizeAttendanceSettingsTemplate(JSON.parse(attendanceSettingsTemplateSnapshot.value));
    } catch {
      attendanceSettingsTemplate.value = normalizeAttendanceSettingsTemplate(attendanceSettingsTemplate.value || {});
    }
  }
  if (attendanceSettingsSnapshot.value) {
    try {
      const snapshotRows = JSON.parse(attendanceSettingsSnapshot.value);
      const snapshotByKey = new Map((Array.isArray(snapshotRows) ? snapshotRows : []).map(row => [
        `${row.departmentId}:${row.userId}`,
        row,
      ]));
      attendanceSettingsRows.value = attendanceSettingsRows.value.map(row => {
        const snapshot = snapshotByKey.get(`${row.departmentId}:${row.userId}`);
        if (!snapshot) return normalizeAttendanceSettingsRow(row);
        return normalizeAttendanceSettingsRow({
          ...row,
          attendanceTime: snapshot.attendanceTime,
          nonAttendanceTime: snapshot.nonAttendanceTime,
          requiredVisitCount: snapshot.requiredVisitCount,
          attendanceGroupId: snapshot.attendanceGroupId,
          attendanceGroupName: attendanceSettingsGroups.value.find(group => group.id === String(snapshot.attendanceGroupId || ''))?.name || '',
        });
      });
    } catch {
      attendanceSettingsRows.value = attendanceSettingsRows.value.map(normalizeAttendanceSettingsRow);
    }
  }
  attendanceSettingsEditing.value = false;
  attendanceSettingsTemplateModalOpen.value = false;
  attendanceSettingsError.value = '';
  attendanceSettingsSavedMessage.value = '';
}

watch(selectedGroup, () => {
  visiblePersons.value = new Set(groupMembers.value);
  showGroupAll.value = false;
});

watch(groupMembers, members => {
  const validMembers = new Set(members);
  const nextVisible = [...visiblePersons.value].filter(name => validMembers.has(name));
  if (!nextVisible.length && members.length) {
    visiblePersons.value = new Set(members);
    showGroupAll.value = false;
    return;
  }
  if (nextVisible.length !== visiblePersons.value.size) {
    visiblePersons.value = new Set(nextVisible);
  }
}, { immediate: true });

watch(statsDepts, depts => {
  if (!selectedGroup.value || !depts.includes(selectedGroup.value)) {
    selectedGroup.value = depts[0] || '';
  }
  visibleDepts.value = new Set([...visibleDepts.value].filter(dept => depts.includes(dept)));
  if (!visibleDepts.value.size) {
    visibleDepts.value = new Set(depts);
  }
}, { immediate: true });

watch(() => props.subPage, subPage => {
  if (subPage === 'crm-visit-calendar' || subPage === 'crm-visit-stats') {
    loadAttendanceSettingsTargetData();
    const params = calendarVisitStatsParams();
    if (visitStatsScope.value !== visitStatsScopeKey(params)) {
      loadVisitStatsData(params).catch(error => {
        crmError.value = error?.message || '拜访统计加载失败';
      });
    }
  } else if (subPage === 'crm-visit-view') {
    visitYearMode.value = false;
    loadAttendanceSettingsTargetData(now.getFullYear(), now.getMonth() + 1);
    if (visitStatsScope.value !== 'all') {
      loadVisitStatsData().catch(error => {
        crmError.value = error?.message || '拜访统计加载失败';
      });
    }
  } else visitYearMode.value = false;
}, { immediate: true });

watch(attendanceSettingsYear, () => {
  if (props.subPage === 'crm-visit-attendance-settings') {
    attendanceSettingsDrawerOpen.value = false;
    attendanceSettingsEditing.value = false;
    attendanceSettingsCloseConfirmOpen.value = false;
    loadAttendanceSettingsOverview();
  }
});

watch([() => ovYear.value, () => ovMonth.value], () => {
  calendarSelectedWeek.value = currentMonthCalendarWeek(ovYear.value, ovMonth.value, new Date(`${calendarToday.value}T12:00:00`));
  if (props.subPage === 'crm-visit-calendar' || props.subPage === 'crm-visit-stats') {
    loadAttendanceSettingsTargetData();
  }
});

watch(() => props.subPage, subPage => {
  if (subPage === 'crm-visit-calendar' || subPage === 'crm-visit-stats') {
    calendarSelectedWeek.value = currentMonthCalendarWeek(ovYear.value, ovMonth.value, new Date(`${calendarToday.value}T12:00:00`));
  }
});

watch(
  () => visitStatsScopeKey(calendarVisitStatsParams()),
  () => {
    if (!(props.subPage === 'crm-visit-calendar' || props.subPage === 'crm-visit-stats')) return;
    loadVisitStatsData(calendarVisitStatsParams()).catch(error => {
      crmError.value = error?.message || '拜访统计加载失败';
    });
  },
);

watch(attendanceSettingsDeptOptions, departments => {
  if (
    attendanceSettingsDeptFilter.value
    && !departments.some(department => department.id === attendanceSettingsDeptFilter.value)
  ) {
    attendanceSettingsDeptFilter.value = '';
  }
});

watch(attendanceSettingsPersonOptions, names => {
  if (attendanceSettingsPersonFilter.value && !names.includes(attendanceSettingsPersonFilter.value)) {
    attendanceSettingsPersonFilter.value = '';
  }
});

watch(attendanceSettingsDeptSearch, () => resetAttendanceSettingsFilterActiveIndex('dept'));
watch(attendanceSettingsPersonSearch, () => resetAttendanceSettingsFilterActiveIndex('person'));
watch(filteredAttendanceSettingsDeptFilterOptions, () => clampAttendanceSettingsFilterActiveIndex('dept'));
watch(filteredAttendanceSettingsPersonFilterOptions, () => clampAttendanceSettingsFilterActiveIndex('person'));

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
  const monthVisits = effectiveVisitStatsList.value.filter(v => v.startTime.startsWith(prefix));
  const row = { month: `${i + 1}月`, '全公司': monthVisits.length };
  for (const dept of statsDepts.value) {
    row[dept] = monthVisits.filter(v => visitBelongsToDepartment(v, dept)).length;
  }
  return row;
}));
const groupMonthlyData = computed(() => {
  const activeVisits = effectiveVisitStatsList.value;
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
const deptPalette = ['#2563eb', '#16a34a', '#dc2626', '#9333ea', '#ea580c', '#0891b2', '#4f46e5', '#be123c', '#65a30d', '#c026d3', '#0d9488', '#ca8a04'];
const personColors = ['#3b82f6', '#ef4444', '#10b981', '#f59e0b', '#8b5cf6', '#ec4899', '#14b8a6', '#f97316', '#6366f1', '#84cc16'];
const deptColorMap = computed(() => {
  const map = {};
  statsDepts.value.forEach((dept, index) => {
    map[dept] = deptColors[dept] || deptPalette[index % deptPalette.length];
  });
  return map;
});

function dateValue(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

function shortMonthDayValue(date) {
  return `${date.getMonth() + 1}月${date.getDate()}日`;
}

function visitDateValue(visit) {
  return String(visit?.startTime || visit?.date || '').slice(0, 10);
}

function isAssignedVisitStat(visit) {
  return !isUnassignedDepartmentNames(departmentNamesForVisit(visit));
}

function visitStatsPeriodRange(period = visitStatsPeriod.value) {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  if (period === 'year') {
    return {
      start: `${today.getFullYear()}-01-01`,
      end: `${today.getFullYear()}-12-31`,
      label: `${today.getFullYear()}年`,
    };
  }
  if (period === 'month') {
    const lastDay = new Date(today.getFullYear(), today.getMonth() + 1, 0);
    return {
      start: dateValue(new Date(today.getFullYear(), today.getMonth(), 1)),
      end: dateValue(lastDay),
      label: `${today.getFullYear()}年${today.getMonth() + 1}月`,
    };
  }
  if (period === 'week') {
    const dayIndex = today.getDay() === 0 ? 6 : today.getDay() - 1;
    const startDate = new Date(today);
    startDate.setDate(today.getDate() - dayIndex);
    const endDate = new Date(startDate);
    endDate.setDate(startDate.getDate() + 6);
    return {
      start: dateValue(startDate),
      end: dateValue(endDate),
      label: `${shortMonthDayValue(startDate)} 至 ${shortMonthDayValue(endDate)}`,
    };
  }
  return {
    start: dateValue(today),
    end: dateValue(today),
    label: dateValue(today),
  };
}

const visitStatsPeriodRangeInfo = computed(() => visitStatsPeriodRange());
const visitStatsOrganizationPeople = computed(() => (
  rankPeopleSource.value.filter(person => !isUnassignedDepartmentNames(departmentNamesForPerson(person)))
));
const visitStatsOrganizationPeopleByKey = computed(() => {
  const map = new Map();
  visitStatsOrganizationPeople.value.forEach(person => {
    const key = normalizePersonKey(person);
    if (key) map.set(key, person);
    const name = String(person?.name || '').trim();
    if (name && !map.has(name)) map.set(name, person);
  });
  return map;
});
const visitStatsPeriodVisits = computed(() => {
  const { start, end } = visitStatsPeriodRangeInfo.value;
  return effectiveVisitStatsList.value.filter(visit => {
    if (!isVisibleVisitStat(visit)) return false;
    if (!isAssignedVisitStat(visit)) return false;
    const date = visitDateValue(visit);
    return date >= start && date <= end;
  });
});
const visitStatsPersonRows = computed(() => {
  const byKey = new Map();
  visitStatsPeriodVisits.value.forEach(visit => {
    const userKey = String(visit.visitorUserId || visit.visitorId || '').trim();
    const name = String(visit.visitor || '').trim();
    const person = (userKey && visitStatsOrganizationPeopleByKey.value.get(userKey))
      || (name && visitStatsOrganizationPeopleByKey.value.get(name))
      || null;
    const key = normalizePersonKey(person) || userKey || name;
    if (!key) return;
    if (!byKey.has(key)) {
      byKey.set(key, {
        key,
        person,
        name: person?.name || name || '-',
        departments: person ? departmentNamesForPerson(person) : departmentNamesForVisit(visit),
        total: 0,
      });
    }
    byKey.get(key).total += 1;
  });
  return [...byKey.values()].sort((a, b) => (
    b.total - a.total
    || personDepartmentOrderValue(a.person || a.name) - personDepartmentOrderValue(b.person || b.name)
    || a.name.localeCompare(b.name, 'zh-Hans-CN')
  )).map((row, index) => ({ ...row, rank: index + 1 }));
});
const visitStatsParticipantKeys = computed(() => new Set(visitStatsPersonRows.value.map(row => row.key)));
const visitStatsMissingPeople = computed(() => (
  visitStatsOrganizationPeople.value
    .filter(person => !visitStatsParticipantKeys.value.has(normalizePersonKey(person)))
    .map((person, index) => ({
      ...person,
      rank: index + 1,
      departments: departmentNamesForPerson(person),
    }))
));
const visitStatsMissingGroups = computed(() => {
  const byDepartment = new Map();
  visitStatsMissingPeople.value.forEach(person => {
    const departments = sortDepartmentNamesByOrder(person.departments, crmDepartmentOrderMap.value);
    const department = departments[0] || '-';
    if (!byDepartment.has(department)) {
      byDepartment.set(department, {
        department,
        people: [],
      });
    }
    byDepartment.get(department).people.push(person);
  });
  return sortDepartmentNamesByOrder([...byDepartment.keys()], crmDepartmentOrderMap.value)
    .map(department => ({
      department,
      people: byDepartment.get(department).people.sort((a, b) => (
        String(a.name || '').localeCompare(String(b.name || ''), 'zh-Hans-CN')
      )),
    }));
});
const visitStatsParticipantCount = computed(() => visitStatsPersonRows.value.length);
const visitStatsOrganizationCount = computed(() => visitStatsOrganizationPeople.value.length);
const visitStatsMissingCount = computed(() => Math.max(0, visitStatsOrganizationCount.value - visitStatsParticipantCount.value));
const visitStatsParticipationRate = computed(() => {
  if (!visitStatsOrganizationCount.value) return 0;
  return Math.round((visitStatsParticipantCount.value / visitStatsOrganizationCount.value) * 1000) / 10;
});
const visitStatsPieOption = computed(() => ({
  color: ['#2563eb', '#cbd5e1'],
  tooltip: {
    trigger: 'item',
    confine: true,
    formatter: '{b}<br/>{c}人 ({d}%)',
  },
  legend: {
    bottom: 0,
    itemWidth: 10,
    itemHeight: 10,
    textStyle: { fontSize: 12, color: '#64748b' },
  },
  series: [{
    name: '参与情况',
    type: 'pie',
    radius: ['52%', '72%'],
    center: ['50%', '45%'],
    avoidLabelOverlap: true,
    label: {
      position: 'inside',
      formatter: '{c}人',
      color: '#111827',
      fontSize: 18,
      fontWeight: 700,
    },
    labelLine: { show: false },
    data: [
      { name: '已参与', value: visitStatsParticipantCount.value },
      { name: '未参与', value: visitStatsMissingCount.value },
    ],
  }],
}));

const companyChartOption = computed(() => {
  const series = [];
  if (showCompany.value) {
    series.push({
      name: '全公司',
      type: 'line',
      smooth: false,
      data: companyMonthlyData.value.map(d => d['全公司']),
      lineStyle: { width: 2.5, color: '#2563eb', opacity: highlightedDept.value ? 0.15 : 1 },
      itemStyle: { color: '#2563eb', opacity: highlightedDept.value ? 0.15 : 1 },
      emphasis: { focus: 'series' },
    });
  }
  for (const dept of statsDepts.value.filter(d => visibleDepts.value.has(d))) {
    const isHighlighted = highlightedDept.value === dept;
    const isDimmed = highlightedDept.value && highlightedDept.value !== dept;
    series.push({
      name: dept,
      type: 'line',
      smooth: false,
      data: departmentMonthlyData.value.map(d => d[dept] || 0),
      lineStyle: { width: isHighlighted ? 3 : 2, color: deptColorMap.value[dept], opacity: isDimmed ? 0.15 : 1 },
      itemStyle: { color: deptColorMap.value[dept], opacity: isDimmed ? 0.15 : 1 },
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

const totalYearVisits = computed(() => effectiveVisitStatsList.value.filter(v => v.startTime.startsWith(String(statsYear.value))).length);
const groupTotalYearVisits = computed(() => effectiveVisitStatsList.value.filter(v => (
  !v.deleted
  && !v.deletedAt
  && v.startTime.startsWith(String(groupYear.value))
  && visitBelongsToDepartment(v, selectedGroup.value)
)).length);

function contactEditorHasPendingChanges(editor) {
  if (!editor) return false;
  if (editor.editingId) {
    const original = storedContactRows(editor.customerId).find(contact => contact.id === editor.editingId);
    const fields = ['name', 'phone', 'wechat', 'position'];
    if (fields.some(field => String(editor.form?.[field] || '').trim() !== String(original?.[field] || '').trim())) {
      return true;
    }
  }
  return Boolean(editor.newContact && [editor.newContact.name, editor.newContact.phone, editor.newContact.wechat, editor.newContact.position]
    .some(value => String(value || '').trim()));
}

function hasPendingVisitChanges() {
  const attendanceSettingsHasPendingChanges = Boolean(
    attendanceSettingsDrawerOpen.value
    && (
      attendanceSettingsDirty.value
      || attendanceSettingsTemplateDirty.value
      || (attendanceSettingsTemplateModalOpen.value && attendanceBaseTemplateDirty.value)
    )
  );
  return Boolean(
    attendanceSettingsHasPendingChanges
    || Boolean(attendanceManagementRef.value?.hasPendingChanges?.())
    || Boolean(visitQualityRef.value?.hasPendingChanges?.())
    || abnormalRemarkDirty.value
    || abnormalReviewStatusDraft.value !== abnormalReviewStatusSnapshot.value
    || contactEditorHasPendingChanges(listContactEditor)
    || contactEditorHasPendingChanges(ovContactEditor)
    || Boolean(listDetailDrawerRef.value?.hasPendingChanges?.())
    || Boolean(statsDetailDrawerRef.value?.hasPendingChanges?.())
    || Boolean(workLogDrawerRef.value?.hasPendingChanges?.())
    || Boolean(weekCommentsRef.value?.hasPendingChanges?.())
    || Boolean(customerDetailComponentRef.value?.hasPendingChanges?.())
  );
}

defineExpose({
  hasPendingChanges: hasPendingVisitChanges,
  isBusy: () => Boolean(attendanceManagementRef.value?.isBusy?.() || visitQualityRef.value?.isBusy?.() || workLogDrawerRef.value?.isBusy?.() || weekCommentsRef.value?.isBusy?.() || customerDetailComponentRef.value?.isBusy?.()),
});
</script>

<template>
  <!-- ===== Visit List ===== -->
  <div v-if="subPage === 'crm-visit-list'" class="relative flex h-full min-h-0 flex-1 flex-col overflow-hidden">
    <CrmVisitTable
      ref="visitRecordTableRef"
      :visits="visitList"
      :customers="customerList"
      :salespeople="visitRecordSalespeople"
      :department-order="crmEnabledDepartmentOrder.length ? crmEnabledDepartmentOrder : enabledCrmDepartments"
      :deleted-ids="deletedIds"
      :page-size="listPageSize"
      remote
      :loader="loadVisits"
      @row-click="openListDetail"
    />

    <CrmVisitDetailDrawer
      ref="listDetailDrawerRef"
      :visit="listDetail"
      :customers="customerList"
      :salespeople="visitRecordSalespeople"
      :deleted-ids="deletedIds"
      :visit-purposes="visitPurposes"
      :allow-customer-open="!attendanceOnlyMode"
      :customer-open-error="visitCustomerOpenFailure && visitCustomerOpenFailure.visitId === listDetail?.id ? visitCustomerOpenFailure.message : ''"
      :readonly="!canEditVisitRecords"
      @close="closeListDetail"
      @update="handleListDetailUpdate"
      @delete="handleListDelete"
      @restore="handleListRestore"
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

  </div>

  <!-- ===== Stats: calendar ===== -->
  <div v-else-if="subPage === 'crm-visit-calendar' || subPage === 'crm-visit-stats'" class="relative h-full min-h-0 overflow-hidden">
    <div class="flex h-full min-h-0 flex-col gap-3">
      <div ref="visitCalendarLayout" class="visit-calendar-layout flex min-h-0 flex-1" :style="visitRankingWidth === null ? undefined : { '--visit-ranking-width': `${visitRankingWidth}px` }">
        <div id="visit-calendar-ranking" ref="visitRankingPanel" class="month-ranking-panel flex shrink-0 flex-col overflow-hidden rounded-lg border border-gray-200 bg-white"
          :class="{ 'has-week-comments': showRankingWeekComments && !visitYearMode }" :aria-label="visitYearMode ? `${currentVisitYear}年全年拜访人员排行` : '本月拜访人员排行'">
          <CrmVisitQualityPanel ref="visitQualityRef" :enabled="canUseWorkLogs"
            :admin="Boolean(crmPermission.canManageCrm || session.canManageCrm)" :user-id="session.userId || ''"
            :employee-id="String(selectedPerson?.userId || selectedPerson?.id || '')"
            :period="visitYearMode ? { start: `${currentVisitYear}-01-01`, end: calendarToday } : rankPeriod"
            :people="filteredRankings" @select="selectRankPerson">
          <template #filters>
          <div class="month-ranking-filters relative flex shrink-0 flex-col gap-2 border-b border-gray-100 bg-white p-3" data-month-ranking-filters>
            <div class="month-ranking-top-row">
              <div class="flex items-center gap-1 rounded-lg border border-gray-200 bg-gray-50 px-1.5 py-1" data-stats-date-picker>
                <button type="button" aria-label="上一个月" :disabled="visitYearMode" class="rounded p-1 hover:bg-white" @click="changeOvMonth(-1)"><ChevronLeft class="h-4 w-4 text-gray-500" /></button>
                <button
                  type="button"
                  :disabled="visitYearMode"
                  class="min-w-0 flex-1 rounded-md px-1.5 py-1 text-center text-xs font-semibold text-gray-800 transition-colors hover:bg-white"
                  :class="rankDatePickerOpen ? 'bg-white text-blue-600 shadow-sm ring-1 ring-blue-100' : ''"
                  @click="toggleRankDatePicker"
                >{{ visitYearMode ? `${currentVisitYear}年全年` : rankMonthLabel }}</button>
                <button type="button" aria-label="下一个月" :disabled="visitYearMode" class="rounded p-1 hover:bg-white" @click="changeOvMonth(1)"><ChevronRight class="h-4 w-4 text-gray-500" /></button>
              </div>
              <div class="relative min-w-0" data-stats-dept-picker>
                <button id="crm-month-rank-department" type="button" class="month-ranking-department" aria-label="部门筛选" aria-haspopup="menu" :aria-expanded="rankDeptPickerOpen" aria-controls="crm-month-rank-department-menu" :title="rankDepartmentButtonLabel" @click="toggleRankDeptPicker" @keydown.down.prevent="rankDeptPickerOpen || toggleRankDeptPicker()">
                  <span>{{ rankAllDepartmentsSelected ? '全部' : rankDepartmentButtonLabel }}</span><ChevronDown :size="12" aria-hidden="true" />
                </button>
                <div v-if="rankDeptPickerOpen" id="crm-month-rank-department-menu" role="menu" aria-label="部门筛选选项" class="month-ranking-department-menu" @keydown="onRankDepartmentKeydown">
                  <button type="button" role="menuitemcheckbox" :aria-checked="rankAllDepartmentsSelected" :class="{ 'is-selected': rankAllDepartmentsSelected }" @click="toggleRankAllDepartments"><span>全部部门</span><Check v-if="rankAllDepartmentsSelected" :size="14" aria-hidden="true" /></button>
                  <button v-for="department in rankNormalDepartments" :key="department" type="button" role="menuitemcheckbox" :aria-checked="selectedGroups.includes(department)" :class="{ 'is-selected': selectedGroups.includes(department) }" @click="toggleRankDepartment(department)"><span>{{ department }}</span><Check v-if="selectedGroups.includes(department)" :size="14" aria-hidden="true" /></button>
                  <button v-if="rankHasUnassignedDepartment" type="button" role="menuitemcheckbox" :aria-checked="rankUnassignedSelected" :class="{ 'is-selected': rankUnassignedSelected }" @click="toggleRankDepartment(UNASSIGNED_DEPARTMENT_LABEL)"><span>{{ UNASSIGNED_DEPARTMENT_LABEL }}</span><Check v-if="rankUnassignedSelected" :size="14" aria-hidden="true" /></button>
                </div>
              </div>
            </div>
            <div class="month-ranking-search">
              <input v-model.trim="rankSearch" type="search" placeholder="搜索姓名、拼音或人员 ID" aria-label="姓名搜索" title="搜索姓名、拼音或人员ID" @focus="rankSearchFocused = true" @blur="rankSearchFocused = false" />
              <button v-if="rankSearch" type="button" aria-label="清除姓名搜索" @click="rankSearch = ''"><X :size="12" aria-hidden="true" /></button>
            </div>
            <div v-if="rankDatePickerOpen" class="absolute left-3 top-[54px] z-30 grid w-[220px] grid-cols-2 overflow-hidden rounded-xl border border-gray-200 bg-white p-1 shadow-xl" data-stats-date-picker>
              <div class="max-h-[240px] overflow-y-auto border-r border-gray-100 p-1" style="scrollbar-width:none">
                <button
                  v-for="y in statsYears"
                  :key="y"
                  type="button"
                  class="block w-full rounded-lg px-2.5 py-1.5 text-left text-xs font-medium transition-colors"
                  :class="Number(y) === ovYear ? 'bg-blue-600 text-white' : 'text-gray-600 hover:bg-gray-50'"
                  @click="selectRankYear(y)"
                >{{ y }}年</button>
              </div>
              <div class="max-h-[240px] overflow-y-auto p-1" style="scrollbar-width:none">
                <button
                  v-for="m in 12"
                  :key="m"
                  type="button"
                  class="block w-full rounded-lg px-2.5 py-1.5 text-left text-xs font-medium transition-colors"
                  :class="m - 1 === ovMonth ? 'bg-blue-600 text-white' : 'text-gray-600 hover:bg-gray-50'"
                  @click="selectRankMonth(m - 1)"
                >{{ m }}月</button>
              </div>
            </div>
          </div>
          </template>
          <div role="status" aria-label="拜访合计" class="month-ranking-columns shrink-0 border-b border-gray-100 bg-gray-50/70 px-2 py-2 text-center text-xs text-gray-400">
            <span>#</span><span class="whitespace-nowrap tabular-nums">姓名({{ rankingTotals.people }}人)</span><span>部门</span>
            <span class="whitespace-nowrap tabular-nums" :title="visitYearMode ? `${currentVisitYear}年全年实际拜访次数` : calendarSelectedWeek ? `${rankPeriod.start} 至 ${rankPeriod.end}的本周实际拜访次数` : '当前筛选范围的整月实际拜访次数'">
              {{ visitYearMode ? '全年次数' : '次数' }}(共{{ visitYearMode && !visitYearReady ? '—' : rankingTotals.visits }})
            </span><span aria-label="完成情况"></span><span v-if="showRankingWeekComments && !visitYearMode">说明</span>
          </div>
          <button v-if="!visitYearMode && (rankingWorkdayError || attendanceTargetsError)" type="button" aria-label="拜访目标加载失败，重试" :title="attendanceTargetsError || rankingWorkdayErrorDetail" class="shrink-0 px-2 py-1 text-xs text-rose-600 hover:bg-rose-50" @click="retryRankingTargets">{{ attendanceTargetsError ? '拜访要求加载失败，重试' : rankingWorkdayErrorText }}</button>
          <div class="flex-1 divide-y divide-gray-100 overflow-y-auto" style="scrollbar-width:none">
            <div
              v-for="sp in filteredRankings"
              :key="sp.id"
              class="month-ranking-row flex items-center px-2 py-2 transition-colors hover:bg-blue-50"
              :class="sp.id === selectedPerson?.id ? 'bg-blue-50' : ''"
            >
            <button
              type="button"
              :aria-label="`查看${sp.name}的${visitYearMode ? '全年' : '本月'}拜访`"
              class="month-ranking-person"
			              @click="selectRankPerson(sp)"
            >
              <span
                :title="`第${sp.rank}名`"
                class="flex h-5 w-5 shrink-0 items-center justify-center text-xs tabular-nums text-gray-500"
              >
                {{ sp.rank }}
              </span>
              <span class="truncate text-sm" :class="sp.id === selectedPerson?.id ? 'text-blue-600' : 'text-gray-800'">{{ sp.name }}</span>
              <span class="truncate text-xs text-gray-400">{{ rankDepartmentDisplayText(sp) }}</span>
              <span class="flex items-center justify-center text-sm text-gray-700">
                <span v-if="visitYearMode" class="visit-year-count tabular-nums" :title="sp.targetTitle">{{ visitYearReady ? sp.total : '—' }} 次</span>
                <span v-else-if="!sp.noAttendance" class="month-ranking-count tabular-nums" :title="sp.targetTitle"><span class="month-ranking-count-value">{{ sp.total }}</span><span> / </span><span class="month-ranking-count-value">{{ sp.requiredVisitCount ?? '—' }}</span></span>
                <span v-else-if="calendarSelectedWeek" class="tabular-nums">{{ sp.total }} 次</span>
              </span>
              <span class="flex items-center justify-center">
                <span
                  v-if="sp.noAttendance"
                  role="img"
                  aria-label="无考勤"
                  title="无考勤"
                  class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-slate-500 text-[11px] leading-none text-white"
                >无</span>
                <span
                  v-else-if="visitTargetStatusText(sp.visitTargetStatus)"
                  role="img"
                  :data-visit-target-status="sp.visitTargetStatus"
                  :aria-label="visitTargetStatusText(sp.visitTargetStatus)"
                  :title="visitTargetStatusText(sp.visitTargetStatus)"
                  class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border-2"
                  :class="visitTargetStatusClass(sp.visitTargetStatus)"
                >
                  <Check v-if="sp.visitTargetStatus === 'exceeded'" class="h-3 w-3" :stroke-width="3" aria-hidden="true" />
                </span>
              </span>
            </button>
            <CrmVisitWeekCommentButton v-if="showRankingWeekComments && !visitYearMode" class="month-ranking-week-comment" :name="sp.name" :summary="weekCommentSummaries[sp.userId || sp.id]" :loading="weekCommentsLoading" :error="weekCommentsError"
              :disabled-reason="weekCommentPeriod ? '' : '请先选择已经开始的具体周次'" @open="openWeekComments(sp)" />
            </div>
            <div v-if="!filteredRankings.length" class="px-4 py-10 text-center text-sm text-gray-400">暂无匹配人员</div>
          </div>
          </CrmVisitQualityPanel>
        </div>

        <div class="visit-calendar-divider" role="separator" tabindex="0" aria-orientation="vertical" aria-controls="visit-calendar-ranking"
          aria-label="调整拜访排行宽度" title="左右拖动调整宽度，双击恢复"
          @pointerdown.prevent="startVisitPanelDrag" @pointermove="moveVisitPanelDrag" @pointerup="endVisitPanelDrag"
          @pointercancel="endVisitPanelDrag" @lostpointercapture="endVisitPanelDrag" @keydown="visitPanelResizeKeys" @dblclick="visitRankingWidth = null" />
        <div class="relative flex min-w-0 flex-1 flex-col overflow-hidden rounded-lg border border-gray-200 bg-white">
          <div class="flex shrink-0 flex-wrap items-center gap-2 border-b border-gray-100 px-3 py-1.5">
            <CalendarDays class="h-4 w-4 text-gray-400" />
            <span class="text-sm font-medium text-gray-800">{{ selectedPerson?.name || '-' }} · {{ visitYearMode ? `${currentVisitYear}年全年` : `${ovYear}年${ovMonth + 1}月` }}</span>
            <div class="visit-calendar-shortcuts" role="group" aria-label="拜访时间快捷选择">
              <button type="button" :aria-pressed="visitYearMode" :title="visitYearMode ? '恢复月份查看' : `查看${currentVisitYear}年全年拜访`" @click="toggleVisitYear">本年</button>
              <button type="button" aria-label="回到本周" :aria-pressed="currentMonthSelected && Boolean(calendarWeekDetails[calendarSelectedWeek - 1]?.current)" @click="showCurrentVisitPeriod(true)">本周</button>
              <button type="button" aria-label="回到本月" :aria-pressed="currentMonthSelected && calendarSelectedWeek === 0" @click="showCurrentVisitPeriod(false)">本月</button>
            </div>
            <button v-if="!visitYearMode" type="button" class="visit-comment-history-button" :disabled="!calendarCommentsEnabled"
              @click="openCommentHistory()"><MessageSquare :size="14" aria-hidden="true" />查看所有评论</button>
            <button v-if="calendarCommentError" type="button" class="visit-comment-history-button"
              :title="calendarCommentError" aria-label="重试加载评论数量" @click="loadCalendarComments()"><RotateCcw :size="14" aria-hidden="true" /></button>
            <button v-if="salesProgressError" type="button" class="text-xs font-medium text-rose-600 hover:text-rose-700"
              :title="salesProgressError" @click="loadCalendarSalesProgress()">销售进展加载失败，重试</button>
            <span v-if="visitStatsLoading" class="text-xs text-slate-400" role="status">拜访统计加载中...</span>
            <button v-else-if="visitStatsError" type="button" class="text-xs font-medium text-rose-600 hover:text-rose-700" @click="loadCrmData">拜访统计加载失败，重试</button>
            <button v-if="dingtalkRestDaysError" type="button" class="text-xs font-medium text-rose-600 hover:text-rose-700" @click="clearCalendarNonWorkdaysCache(); queueCalendarNonWorkdaysLoad()">考勤标记加载失败，重试</button>
            <span v-if="canUseWorkLogs && workLogMonthLoading" class="text-xs text-slate-400" role="status">日志状态加载中...</span>
            <button v-else-if="canUseWorkLogs && workLogMonthError" type="button" class="text-xs font-medium text-rose-600 hover:text-rose-700" @click="refreshWorkLogMonthSummary">
              日志状态加载失败，重试
            </button>
            <div class="ml-auto flex items-center gap-2">
              <div v-if="canViewSelectedPersonAttendance()" class="flex h-7 items-center rounded-md border border-slate-200 bg-white px-2 text-xs text-slate-500">
                <span class="whitespace-nowrap">{{ todayAttendanceSyncDisplayText }}</span>
              </div>
              <button
                v-if="canViewSelectedPersonAttendance()"
                type="button"
                class="flex h-7 w-7 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-400 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-50"
                :disabled="todayAttendanceSyncStatus === 'running' || todayAttendanceSyncStatus === 'queued' || todayAttendanceSyncStatus === 'loading'"
                title="同步当前人员今日考勤"
                @click="runSelectedUserTodayAttendanceSync(selectedPerson?.userId || selectedPerson?.id)"
              >
                <RotateCcw class="h-3.5 w-3.5" />
              </button>
            </div>
            <div v-if="canViewSelectedPersonAttendance()" class="group relative flex items-center">
              <button
                type="button"
                class="flex h-7 w-7 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-400 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-600"
                title="气泡说明"
              >
                <Info class="h-4 w-4" />
              </button>
              <div class="pointer-events-none invisible absolute right-0 top-full z-50 mt-2 w-[260px] rounded-lg border border-slate-200 bg-white p-3 text-xs text-slate-600 opacity-0 shadow-xl transition-all group-hover:visible group-hover:opacity-100">
                <div class="mb-2 font-semibold text-slate-900">气泡颜色说明</div>
                <div class="space-y-1.5">
                  <div
                    v-for="item in calendarBubbleLegendItems()"
                    :key="item.label"
                    class="flex items-center justify-between gap-3"
                  >
                    <span class="text-slate-500">{{ item.label }}</span>
                    <span
                      class="inline-flex min-w-[48px] justify-center rounded-md border px-1.5 py-0.5 text-[11px] font-semibold leading-4"
                      :class="item.className"
                    >
                      {{ item.example }}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </div>
	          <div
	            v-if="tooltip.visible && (tooltip.total || tooltip.abnormal)"
	            class="pointer-events-none fixed z-50 overflow-hidden rounded-lg border border-slate-200 bg-white text-sm text-slate-700 shadow-xl"
	            :style="{ left: tooltip.x + 'px', top: tooltip.y + 'px', width: tooltip.width + 'px' }"
	          >
	            <div class="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-3 py-2">
	              <div class="text-xs font-semibold text-slate-900">{{ calendarDateValue(tooltip.day).replaceAll('-', '.') }}</div>
	              <div class="text-xs text-slate-500">共 <span class="font-semibold text-blue-600">{{ tooltip.total }}</span> 次</div>
	            </div>
	            <div
	              v-if="tooltip.abnormal"
	              class="border-b border-slate-200 bg-white px-3 py-2.5"
	            >
	              <div class="mb-1 text-xs font-semibold text-rose-600">
	                异常说明：
	              </div>
	              <div class="whitespace-pre-line break-words text-xs leading-5 text-slate-700">
	                {{ tooltip.abnormalRemark || '-' }}
	              </div>
	            </div>
	            <div v-if="tooltip.items.length" class="grid grid-cols-[72px_minmax(0,1fr)] border-b border-slate-200 bg-white text-xs font-semibold text-slate-500">
	              <div class="border-r border-slate-200 px-3 py-1.5">时间</div>
	              <div class="px-3 py-1.5">公司</div>
            </div>
            <div v-if="tooltip.items.length" class="overflow-hidden">
              <div v-for="(v, i) in tooltip.items" :key="i" class="grid h-[34px] grid-cols-[72px_minmax(0,1fr)] border-b border-slate-100 last:border-b-0">
                <div class="flex items-center border-r border-slate-100 px-3 text-xs font-semibold text-blue-600">{{ visitTimeText(v) || '-' }}</div>
                <div class="flex min-w-0 items-center px-3">
                  <span class="truncate font-medium text-slate-900" :title="v.customerName || '-'">{{ v.customerName || '-' }}</span>
                </div>
              </div>
              <div v-if="tooltip.hiddenCount" class="border-t border-slate-100 py-2 text-xs text-slate-500">
                另有 {{ tooltip.hiddenCount }} 次，点击日期查看完整明细
              </div>
            </div>
            <div v-else class="px-3 py-3 text-xs text-slate-500">
              <span v-if="tooltip.loading">拜访明细加载中...</span>
              <span v-else-if="tooltip.error" class="text-rose-500">{{ tooltip.error }}</span>
              <span v-else>当日拜访 {{ tooltip.total }} 次</span>
            </div>
          </div>
          <div class="month-calendar-body" :class="{ 'visit-calendar-year-disabled': visitYearMode }" :inert="visitYearMode" :aria-disabled="visitYearMode">
          <div class="month-calendar-range" role="group" aria-label="日历查看范围" :style="{ gridTemplateRows: `var(--month-calendar-heading-height) repeat(${calendarWeeks.length}, minmax(0, 1fr))` }">
            <div class="month-calendar-week-label"><button type="button" :aria-pressed="calendarSelectedWeek === 0" @click="selectCalendarWeek(0)">本月</button></div>
            <div v-for="(week, index) in calendarWeekDetails" :key="index" class="month-calendar-week-label">
              <button type="button" :aria-label="week.label" :disabled="!week.started" :aria-description="!week.started ? '该周尚未开始' : undefined" :aria-pressed="calendarSelectedWeek === index + 1" :aria-current="week.current ? 'date' : undefined" :title="week.title" @click="selectCalendarWeek(index + 1)">{{ week.label }}<span v-if="!week.started" class="block text-[10px]">未开始</span></button>
            </div>
          </div>
          <div class="month-calendar-days">
          <div class="month-calendar-heading grid shrink-0 grid-cols-7 border-b border-gray-200">
            <div v-for="w in weekdayLabels" :key="w" class="flex items-center justify-center text-xs text-gray-400">周{{ w }}</div>
          </div>
          <div class="grid min-h-0 flex-1" aria-label="拜访月历" :style="{ gridTemplateRows: `repeat(${calendarWeeks.length}, minmax(0, 1fr))` }">
          <div v-for="(week, wi) in calendarWeeks" :key="wi" class="month-calendar-week grid min-h-0 grid-cols-7 border-b border-gray-200 last:border-b-0" :data-calendar-week="wi + 1" :data-calendar-week-selected="calendarSelectedWeek === wi + 1 || undefined">
            <div v-for="(day, di) in week" :key="di" class="relative min-h-0 min-w-0">
            <button
              type="button"
              class="relative flex h-full w-full min-h-0 flex-col border-gray-200 p-0 text-left transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-blue-700 disabled:cursor-default"
              :class="[calendarCellClass(day), di < week.length - 1 && 'border-r']"
              :disabled="!selectedPerson || isFutureCalendarDay(day)"
              :title="isFutureCalendarDay(day) ? '该日期尚未发生' : undefined"
              :aria-current="isTodayCalendarDay(day) ? 'date' : undefined"
              :data-calendar-date="calendarWeekCells[wi][di].date"
              :data-calendar-non-workday="isCalendarNonWorkday(day) || undefined"
              :data-calendar-outside-month="!calendarWeekCells[wi][di].inMonth || undefined"
              :aria-label="`${selectedPerson?.name || '当前人员'} ${calendarDateValue(day)} ${canUseWorkLogs ? '日志' : '考勤记录'}，拜访${dayVisitCount(day)}次${!calendarWeekCells[wi][di].inMonth ? '，相邻月份日期' : ''}${isFutureCalendarDay(day) ? '，该日期尚未发生' : ''}`"
	              @mousemove="shouldShowCalendarTooltip(day) ? showTooltip($event, day) : null"
              @mouseleave="hideTooltip"
              @click="day ? (hideTooltip(), openDayDrawer(day, $event)) : null"
            >
              <template v-if="day">
                <span class="flex w-full min-w-0 flex-wrap items-center gap-0.5 px-1 pt-1.5">
                  <span
                    class="flex h-5 min-w-5 shrink-0 items-center justify-center border text-xs font-medium"
                    :class="calendarDateBadgeClass(day)"
                  >
                    {{ calendarWeekCells[wi][di].day }}
                  </span>
                  <span
                    v-if="isCalendarNonWorkday(day)"
                    class="shrink-0 text-[10px] font-semibold text-slate-500"
                  >
                    休
                  </span>
                  <span
                    v-for="mark in calendarDayMarks(day)"
                    :key="mark.key"
                    class="flex h-5 min-w-5 shrink-0 items-center justify-center rounded-full border px-0.5 text-[10px] font-bold shadow-sm"
                    :class="mark.className"
                    :title="mark.title"
                  >
                    {{ mark.text }}
                  </span>
                  <span
                    v-if="canViewSelectedPersonAttendance() && (calendarLeaveBubble(day) || calendarAttendanceBubble(day))"
                    class="ml-auto min-w-12 shrink-0 whitespace-nowrap rounded-md border px-1.5 py-0.5 text-center text-[10px] font-semibold leading-4 shadow-sm"
                    :class="calendarLeaveBubble(day)
                      ? 'border-amber-200 bg-amber-50 text-amber-700'
                      : calendarAttendanceBubbleClass(calendarAttendanceBubble(day))"
                    :title="calendarLeaveBubble(day)
                      ? calendarLeaveBubbleTitle(calendarLeaveBubble(day))
                      : calendarAttendanceBubbleTitle(calendarAttendanceBubble(day))"
                  >
                    {{ calendarLeaveBubble(day)
                      ? calendarLeaveBubbleText(calendarLeaveBubble(day))
                      : calendarAttendanceBubbleText(calendarAttendanceBubble(day)) }}
                  </span>
                </span>
                <span
                  v-if="calendarVisitCountVisible(day) || calendarLogVisible(day)"
                  role="group"
                  :aria-label="`${calendarDateValue(day)} 当日记录`"
                  class="pointer-events-none absolute bottom-[5%] right-1 top-[65%] z-[2] grid w-[calc(100%-0.5rem)] max-w-48 overflow-hidden rounded-md border border-blue-200"
                  :class="canUseWorkLogs ? 'grid-cols-[minmax(0,1.2fr)_minmax(1.5rem,1fr)_minmax(1.5rem,.8fr)]' : 'grid-cols-2'"
                >
                  <span
                    data-calendar-city
                    class="pointer-events-auto flex min-h-0 min-w-0 items-center justify-center text-[11px] font-semibold leading-none"
                    :class="calendarDayIsCompany(day) ? 'bg-emerald-50 text-emerald-700' : 'bg-white text-slate-600'"
                    :title="calendarDayCityTitle(day)"
                  >
                    <span class="truncate">{{ calendarDayCity(day) || '—' }}</span>
                  </span>
                  <span
                    data-calendar-visit-count
                    :aria-label="`拜访${dayVisitCount(day)}次`"
                    class="flex min-h-0 min-w-0 items-center justify-center whitespace-nowrap border-l border-blue-200 bg-white px-0.5 text-[11px] font-semibold leading-none text-slate-600"
                  >
                    {{ dayVisitCount(day) }}
                  </span>
                  <span
                    v-if="canUseWorkLogs"
                    data-calendar-log-label
                    class="flex min-h-0 min-w-0 items-center justify-center whitespace-nowrap border-l px-0.5 text-[11px] font-semibold leading-none"
                    :class="workLogDayButtonClass(day)"
                  >
                    日志
                  </span>
                </span>
              </template>
            </button>
            <div v-if="day && salesProgressDays[calendarDateValue(day)]?.length" class="visit-calendar-progress"
              :class="{ 'has-comments': Boolean(calendarCommentDays[calendarDateValue(day)]) }">
              <div class="visit-calendar-progress-viewport" role="region" :aria-label="`${calendarDateValue(day)} 销售进展`" tabindex="0">
                <button v-for="row in salesProgressDays[calendarDateValue(day)]" :key="row.kind" class="visit-calendar-progress-line"
                  :class="`is-${row.kind}`" type="button" tabindex="-1" :title="salesProgressLabel(row)"
                  @click="hideTooltip(); salesProgressDate = calendarDateValue(day)">{{ salesProgressLabel(row) }}</button>
              </div>
              <button type="button" class="visit-calendar-progress-view" :aria-label="`查看${calendarDateValue(day)}销售进展`"
                @click="hideTooltip(); salesProgressDate = calendarDateValue(day)">查看</button>
            </div>
            <button v-if="day && calendarCommentDays[calendarDateValue(day)]" type="button" class="visit-calendar-comments"
              :class="{ 'has-unread': calendarCommentDays[calendarDateValue(day)].unread }"
              :aria-label="`${calendarDateValue(day)} 评论 ${calendarCommentDays[calendarDateValue(day)].total} 条`"
              @click="hideTooltip(); openCommentHistory(calendarDateValue(day))">
              <MessageSquare :size="11" aria-hidden="true" />{{ calendarCommentDays[calendarDateValue(day)].total }}
              <span v-if="calendarCommentDays[calendarDateValue(day)].unread" class="visit-comment-unread-dot" aria-label="有未读评论" />
            </button>
            </div>
          </div>
          </div>
          </div>
          </div>
        </div>
      </div>
    </div>

  </div>

  <!-- ===== Attendance abnormal management ===== -->
  <div v-else-if="subPage === 'crm-visit-abnormal'" class="h-full min-h-0 overflow-hidden">
    <div class="grid h-full min-h-0 grid-cols-[340px_260px_minmax(0,1fr)] gap-3">
      <section class="flex min-h-0 flex-col overflow-hidden rounded-lg border border-gray-200 bg-white">
        <div class="relative shrink-0 border-b border-gray-100 p-3">
          <div class="mb-2 grid grid-cols-2 gap-2">
            <div class="flex items-center gap-1 rounded-lg border border-gray-200 bg-gray-50 px-1.5 py-1">
              <button type="button" class="rounded p-1 hover:bg-white" @click="changeAbnormalMonth(-1)">
                <ChevronLeft class="h-4 w-4 text-gray-500" />
              </button>
              <div class="min-w-0 flex-1 text-center text-xs font-semibold text-gray-800">{{ abnormalYear }}年{{ abnormalMonth + 1 }}月</div>
              <button type="button" class="rounded p-1 hover:bg-white" @click="changeAbnormalMonth(1)">
                <ChevronRight class="h-4 w-4 text-gray-500" />
              </button>
            </div>
            <div class="relative" data-stats-dept-picker>
              <button
                type="button"
                class="flex h-full w-full items-center justify-between gap-2 rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 text-xs font-semibold text-gray-700 transition-colors hover:border-blue-200 hover:bg-blue-50"
                :class="rankSelectedNormalDepartments.length ? 'border-blue-100 bg-blue-50 text-blue-700' : ''"
                @click="toggleRankDeptPicker"
              >
                <span class="truncate">{{ abnormalDepartmentButtonLabel }}</span>
                <ChevronDown class="h-3.5 w-3.5 shrink-0 transition-transform" :class="{ 'rotate-180': rankDeptPickerOpen }" />
              </button>
              <div v-if="rankDeptPickerOpen" class="absolute left-0 right-0 top-full z-30 mt-1 max-h-[280px] overflow-y-auto rounded-lg border border-gray-200 bg-white p-1.5 shadow-xl" data-stats-dept-picker style="scrollbar-width:none">
                <button type="button" class="block w-full rounded-md px-3 py-1.5 text-left text-xs font-semibold transition-colors" :class="rankAllDepartmentsSelected ? 'bg-blue-600 text-white' : 'text-gray-600 hover:bg-gray-50'" @click="toggleRankAllDepartments">全部部门</button>
                <button
                  v-for="g in rankNormalDepartments"
                  :key="g"
                  type="button"
                  class="mt-1 block w-full rounded-md px-3 py-1.5 text-left text-xs font-medium transition-colors"
                  :class="selectedGroups.includes(g) ? 'bg-blue-50 text-blue-700 ring-1 ring-blue-100' : 'text-gray-600 hover:bg-gray-50'"
                  @click="toggleRankDepartment(g)"
                >{{ g }}</button>
                <div v-if="!rankNormalDepartments.length" class="px-3 py-4 text-center text-xs text-gray-400">暂无部门</div>
              </div>
            </div>
          </div>
          <div class="flex items-center gap-2 rounded-lg border border-gray-200 bg-gray-50 px-2.5 py-2 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100/60">
            <Search class="h-3.5 w-3.5 shrink-0 text-gray-400" />
            <input
              v-model.trim="abnormalSearch"
              placeholder="搜索人员"
              class="flex-1 bg-transparent text-xs outline-none placeholder:text-gray-300"
            />
            <button v-if="abnormalSearch" type="button" class="rounded p-0.5 text-gray-400 hover:bg-white hover:text-gray-600" @click="abnormalSearch = ''">
              <X class="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
        <div class="grid grid-cols-[minmax(0,0.85fr)_minmax(0,0.75fr)_52px_52px_52px] items-center border-b border-gray-100 bg-gray-50/70 px-3 py-2 text-xs text-gray-400">
          <span>姓名</span>
          <span>小组</span>
          <span class="text-center">系统</span>
          <span class="text-center">待确认</span>
          <span class="text-center">异常</span>
        </div>
        <div class="min-h-0 flex-1 divide-y divide-gray-100 overflow-y-auto" style="scrollbar-width:none">
          <button
            v-for="person in filteredAbnormalPeople"
            :key="normalizePersonKey(person)"
            type="button"
            class="grid w-full grid-cols-[minmax(0,0.85fr)_minmax(0,0.75fr)_52px_52px_52px] items-center px-3 py-2 text-left transition-colors hover:bg-blue-50"
            :class="normalizePersonKey(person) === abnormalSelectedPersonKey ? 'bg-blue-50' : ''"
            @click="selectAbnormalPerson(person)"
          >
            <span class="truncate text-sm font-medium" :class="normalizePersonKey(person) === abnormalSelectedPersonKey ? 'text-blue-600' : 'text-gray-800'">{{ person.name }}</span>
            <span class="truncate text-xs text-gray-400">{{ rankDepartmentDisplayText(person) }}</span>
            <span class="text-center text-sm font-semibold" :class="abnormalCountForPerson(person) ? 'text-gray-900' : 'text-gray-400'">
              {{ abnormalCounts[normalizePersonKey(person)] == null && abnormalCountsLoading ? '...' : abnormalCountForPerson(person) }}
            </span>
            <span class="text-center text-sm font-semibold" :class="abnormalPendingCountForPerson(person) ? 'text-gray-900' : 'text-gray-400'">
              {{ abnormalCounts[normalizePersonKey(person)] == null && abnormalCountsLoading ? '...' : abnormalPendingCountForPerson(person) }}
            </span>
            <span class="text-center text-sm font-semibold" :class="abnormalConfirmedCountForPerson(person) ? 'text-rose-600' : 'text-gray-400'">
              {{ abnormalCounts[normalizePersonKey(person)] == null && abnormalCountsLoading ? '...' : abnormalConfirmedCountForPerson(person) }}
            </span>
          </button>
          <div v-if="!filteredAbnormalPeople.length" class="px-4 py-10 text-center text-sm text-gray-400">暂无匹配人员</div>
        </div>
      </section>

      <section class="flex min-h-0 flex-col overflow-hidden rounded-lg border border-gray-200 bg-white">
        <div class="shrink-0 border-b border-gray-100 p-3">
          <div class="flex items-center justify-between text-xs">
            <span class="font-medium text-gray-700">{{ abnormalSelectedPerson?.name || '-' }}</span>
            <span class="text-gray-400">系统异常 {{ abnormalDates.length }} 天</span>
          </div>
        </div>
        <div class="min-h-0 flex-1 overflow-y-auto p-2" style="scrollbar-width:none">
          <div v-if="abnormalLoading" class="rounded-lg border border-slate-200 bg-slate-50 px-4 py-8 text-center text-sm text-slate-400">异常日期加载中...</div>
          <div v-else-if="abnormalError" class="rounded-lg border border-rose-200 bg-rose-50 px-4 py-8 text-center text-sm text-rose-600">{{ abnormalError }}</div>
          <div v-else-if="abnormalDates.length" class="space-y-1.5">
            <button
              v-for="item in abnormalDates"
              :key="item.date"
              type="button"
              class="flex w-full items-center justify-between gap-2 rounded-md border px-3 py-2 text-left transition-colors"
              :class="item.date === abnormalSelectedDate ? 'border-rose-200 bg-rose-50 text-rose-700' : 'border-gray-100 bg-white text-gray-700 hover:border-blue-200 hover:bg-blue-50'"
              @click="selectAbnormalDate(item)"
            >
              <span class="min-w-0">
                <span class="block text-sm font-semibold">{{ abnormalDateLabel(item.date) }}</span>
                <span class="block text-xs text-gray-400">{{ abnormalDateWeekday(item.date) }}</span>
              </span>
              <span class="shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-medium" :class="abnormalDateStageClass(item)">
                {{ abnormalDateStageLabel(item) }}
              </span>
            </button>
          </div>
          <div v-else class="rounded-lg border border-slate-200 bg-slate-50 px-4 py-8 text-center text-sm text-slate-400">本月暂无系统异常日期</div>
        </div>
      </section>

      <section class="flex min-h-0 flex-col overflow-hidden rounded-lg border border-gray-200 bg-white">
        <div class="flex shrink-0 items-center justify-between border-b border-gray-100 px-4 py-3">
          <div class="min-w-0">
            <div class="truncate text-sm font-semibold text-gray-900">
              {{ abnormalSelectedPerson?.name || '-' }} · {{ abnormalSelectedDate ? abnormalDateLabel(abnormalSelectedDate) : '-' }}
            </div>
            <div class="mt-0.5 text-xs text-gray-400">
              {{ abnormalSelectedDate ? abnormalDateWeekday(abnormalSelectedDate) : '请选择异常日期' }} · 记录 {{ abnormalDayRecordCount }} 条
            </div>
          </div>
          <button
            type="button"
            class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-gray-200 bg-white px-3 text-xs font-semibold text-gray-600 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:bg-gray-100 disabled:text-gray-300"
            :disabled="!abnormalSelectedDate"
            @click="abnormalHistoryOpen = true"
          >
            <Clock3 class="h-3.5 w-3.5" />
            操作历史
          </button>
        </div>
        <div class="min-h-0 flex-1 overflow-y-auto p-4" style="scrollbar-width:none">
          <div v-if="abnormalDetailLoading" class="rounded-lg border border-slate-200 bg-slate-50 px-4 py-8 text-center text-sm text-slate-400">打卡记录加载中...</div>
          <div v-else-if="abnormalDetailError" class="rounded-lg border border-rose-200 bg-rose-50 px-4 py-8 text-center text-sm text-rose-600">{{ abnormalDetailError }}</div>
          <template v-else>
            <section v-if="abnormalLeaveRows.length" class="mb-4 space-y-2">
              <div class="flex items-center justify-between">
                <h4 class="text-sm font-semibold text-slate-800">请假</h4>
                <span class="text-xs text-slate-400">{{ abnormalLeaveRows.length }} 条</span>
              </div>
              <div class="space-y-2">
                <div
                  v-for="record in abnormalLeaveRows"
                  :key="record.id"
                  class="flex flex-wrap items-center gap-2 rounded-full border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800"
                >
                  <span class="rounded-full bg-amber-500 px-2 py-0.5 font-semibold text-white">请假</span>
                  <span class="font-medium">{{ leaveTimeText(record) }}</span>
                  <span v-if="leaveDurationText(record)" class="text-amber-600">{{ leaveDurationText(record) }}</span>
                </div>
              </div>
            </section>

            <section class="space-y-2">
              <div class="flex items-center justify-between">
                <h4 class="text-sm font-semibold text-slate-800">打卡</h4>
                <span class="text-xs text-slate-400">{{ abnormalAttendanceRows.length }} 条</span>
              </div>
              <div v-if="abnormalAttendanceRows.length" class="space-y-3">
                <div
                  v-for="record in abnormalAttendanceRows"
                  :key="record.id"
                  class="grid gap-4 rounded-lg border border-slate-200 bg-white p-4 shadow-sm"
                  :class="shouldShowOutsideAttendanceFields(record) ? 'grid-cols-[minmax(0,1fr)_116px]' : 'grid-cols-1'"
                >
                  <div class="min-w-0">
                    <div class="flex flex-wrap items-center gap-2">
                      <span class="rounded-full bg-sky-50 px-2.5 py-1 text-xs font-medium text-sky-700">{{ attendanceClockText(record.time) }}</span>
                      <span class="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700">{{ record.checkTypeLabel || '-' }}</span>
                      <span class="rounded-full px-2.5 py-1 text-xs font-medium" :class="attendanceTypeClass(record)">{{ attendanceTypeText(record) }}</span>
                      <span class="rounded-full border px-2.5 py-1 text-xs font-medium" :class="attendanceTagClass(record.label)">{{ attendanceLabelText(record.label) }}</span>
                    </div>
                    <div v-if="shouldShowOutsideAttendanceFields(record)" class="mt-2 space-y-2 text-sm text-slate-700">
                      <div class="grid grid-cols-[76px_minmax(0,1fr)] gap-3">
                        <div class="text-slate-400">外勤备注</div>
                        <div class="min-w-0 truncate" :title="record.outsideRemark || '-'">{{ record.outsideRemark || '-' }}</div>
                      </div>
                      <div class="grid grid-cols-[76px_minmax(0,1fr)] gap-3">
                        <div class="text-slate-400">外勤地址</div>
                        <div class="min-w-0 truncate" :title="record.outsideAddress || '-'">{{ record.outsideAddress || '-' }}</div>
                      </div>
                    </div>
                  </div>
                  <button
                    v-if="shouldShowOutsideAttendanceFields(record) && attendancePhotoUrl(record)"
                    type="button"
                    class="flex h-[96px] w-[116px] shrink-0 self-start overflow-hidden rounded-md border border-slate-200 bg-slate-50 transition-colors hover:border-blue-300 hover:bg-blue-50"
                    title="查看考勤图片"
                    @click.stop="openAttendancePhotoPreview(record)"
                  >
                    <img :src="attendancePhotoUrl(record)" alt="考勤图片" class="h-full w-full object-cover" />
                  </button>
                  <div v-else-if="shouldShowOutsideAttendanceFields(record)" class="flex h-[96px] w-[116px] shrink-0 self-start items-center justify-center rounded-md border border-dashed border-slate-200 bg-slate-50 text-xs text-slate-300">
                    暂无图片
                  </div>
                </div>
              </div>
              <div v-else class="rounded-lg border border-slate-200 bg-slate-50 px-4 py-6 text-center text-sm text-slate-400">当日暂无打卡记录</div>
            </section>
          </template>
        </div>
        <div class="grid shrink-0 grid-cols-[3fr_2fr] gap-4 border-t border-gray-100 bg-gray-50 px-4 py-3">
          <section class="min-w-0">
            <div class="mb-2 flex items-center justify-between">
              <span class="text-xs font-semibold text-gray-600">异常说明</span>
              <span v-if="abnormalSavedMessage" class="text-xs text-emerald-600">{{ abnormalSavedMessage }}</span>
            </div>
            <div v-if="abnormalSelectedDate && !abnormalCanRemark" class="mb-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-700">
              {{ abnormalRemarkLocked ? '异常说明已锁定，无法修改' : '当前无权修改该人员异常说明' }}
            </div>
            <textarea
              v-model="abnormalRemarkDraft"
              rows="3"
              :disabled="!abnormalSelectedDate || !abnormalCanRemark"
              class="block w-full resize-none rounded-md border border-gray-200 bg-white px-3 py-2 text-sm text-gray-700 outline-none transition-colors placeholder:text-gray-300 focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-gray-100"
              placeholder="填写异常说明"
            />
            <div class="mt-2 flex justify-end">
              <button
                type="button"
                class="inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-600 bg-blue-600 px-3 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:border-gray-200 disabled:bg-gray-200 disabled:text-gray-400"
                :disabled="!abnormalSelectedDate || !abnormalCanRemark || abnormalRemarkSaving || !abnormalRemarkDirty"
                @click="saveAbnormalRemark"
              >
                <Save class="h-3.5 w-3.5" />
                {{ abnormalRemarkSaving ? '保存中' : '保存说明' }}
              </button>
            </div>
          </section>
          <section class="flex min-w-0 flex-col border-l border-gray-200 pl-4">
            <div class="mb-2 flex items-center justify-between">
              <span class="text-xs font-semibold text-gray-600">异常状态</span>
            </div>
            <div class="space-y-1 rounded-md border border-gray-200 bg-white px-3 py-2 text-xs text-gray-500">
              <div class="flex items-center gap-2">
                <span>当前状态：</span>
                <span
                  v-if="abnormalReviewConfirmed"
                  class="inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold"
                  :class="abnormalReviewStatusClass(abnormalSelectedDateItem?.reviewStatus)"
                >
                  {{ abnormalCurrentReviewStatusText }}
                </span>
                <span v-else class="font-medium text-gray-700">{{ abnormalCurrentReviewStatusText }}</span>
              </div>
              <div>最后确认人：<span class="font-medium text-gray-700">{{ abnormalReviewedByText }}</span></div>
              <div>确认时间：<span class="font-medium text-gray-700">{{ abnormalReviewedAtText }}</span></div>
            </div>
            <div v-if="abnormalSelectedDate && !abnormalCanReview" class="mt-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-700">
              当前无权修改该人员异常状态
            </div>
            <div class="mt-auto grid w-full max-w-[220px] grid-cols-2 gap-2 pt-2">
              <button
                v-for="option in abnormalReviewStatusOptions"
                :key="option.value"
                type="button"
                class="h-8 rounded-md border px-3 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:border-gray-200 disabled:bg-gray-200 disabled:text-gray-400"
                :class="abnormalReviewButtonClass(option.value)"
                :disabled="isAbnormalReviewButtonDisabled(option.value)"
                @click="saveAbnormalReview(option.value, $event)"
              >
                {{ option.value === 'confirmed_abnormal' ? '确认异常' : '确认非异常' }}
              </button>
            </div>
          </section>
        </div>
      </section>
    </div>
  </div>

  <!-- ===== Visit view ===== -->
  <div v-else-if="subPage === 'crm-visit-view'" class="h-full min-h-0 overflow-hidden">
    <div class="flex h-full min-h-0 flex-col rounded-lg border border-gray-200 bg-white p-4">
      <div class="mb-3 flex shrink-0 items-center justify-between border-b border-gray-100 pb-3">
        <div class="inline-flex rounded-md border border-gray-200 bg-gray-50 p-0.5">
          <button
            v-for="option in visitViewModeOptions"
            :key="option.value"
            type="button"
            class="h-7 rounded px-3 text-xs font-semibold transition-colors"
            :class="visitViewMode === option.value ? 'bg-slate-900 text-white shadow-sm' : 'text-slate-500 hover:bg-white hover:text-slate-800'"
            @click="visitViewMode = option.value"
          >
            {{ option.label }}
          </button>
        </div>
      </div>

      <div v-if="visitViewMode === 'stats'" class="grid min-h-0 flex-1 grid-cols-[360px_minmax(420px,0.9fr)_minmax(320px,0.75fr)] gap-3">
        <section class="flex min-h-0 flex-col rounded-lg border border-gray-200 bg-white">
          <div class="shrink-0 border-b border-gray-100 p-3">
            <div class="flex items-center justify-between gap-3">
              <div class="min-w-0">
                <h3 class="text-sm font-semibold text-gray-900">参与占比</h3>
                <p class="mt-0.5 text-xs text-gray-400">{{ visitStatsPeriodRangeInfo.label }}</p>
              </div>
              <div class="inline-flex shrink-0 rounded-md border border-gray-200 bg-gray-50 p-0.5">
                <button
                  v-for="option in visitStatsPeriodOptions"
                  :key="option.value"
                  type="button"
                  class="h-7 rounded px-2.5 text-xs font-semibold transition-colors"
                  :class="visitStatsPeriod === option.value ? 'bg-blue-600 text-white shadow-sm' : 'text-slate-500 hover:bg-white hover:text-slate-800'"
                  @click="visitStatsPeriod = option.value"
                >
                  {{ option.label }}
                </button>
              </div>
            </div>
          </div>
          <div class="grid shrink-0 grid-cols-3 border-b border-gray-100 bg-slate-50/70 text-center">
            <div class="border-r border-gray-100 px-2 py-3">
              <div class="text-lg font-semibold text-blue-600">{{ visitStatsParticipantCount }}</div>
              <div class="mt-0.5 text-xs text-gray-400">参与人数</div>
            </div>
            <div class="border-r border-gray-100 px-2 py-3">
              <div class="text-lg font-semibold text-gray-900">{{ visitStatsOrganizationCount }}</div>
              <div class="mt-0.5 text-xs text-gray-400">组织人数</div>
            </div>
            <div class="px-2 py-3">
              <div class="text-lg font-semibold text-emerald-600">{{ visitStatsParticipationRate }}%</div>
              <div class="mt-0.5 text-xs text-gray-400">参与率</div>
            </div>
          </div>
          <div class="min-h-0 flex-1">
            <v-chart :option="visitStatsPieOption" autoresize style="width:100%;height:100%" />
          </div>
        </section>

        <section class="flex min-h-0 flex-col rounded-lg border border-gray-200 bg-white">
          <div class="flex shrink-0 items-center justify-between border-b border-gray-100 px-3 py-3">
            <div>
              <h3 class="text-sm font-semibold text-gray-900">拜访总数统计</h3>
            </div>
            <div class="text-xs font-medium text-gray-400">共 {{ visitStatsParticipantCount }} 人</div>
          </div>
          <div class="grid shrink-0 grid-cols-[15%_1fr_1fr_1fr] border-b border-gray-100 bg-gray-50/70 px-3 py-2 text-xs text-gray-400">
            <span class="text-center">#</span><span class="text-center">姓名</span><span class="text-center">小组</span><span class="text-center">次数</span>
          </div>
          <div class="min-h-0 flex-1 divide-y divide-gray-100 overflow-y-auto" style="scrollbar-width:none">
            <div
              v-for="row in visitStatsPersonRows"
              :key="row.key"
              class="grid grid-cols-[15%_1fr_1fr_1fr] items-center px-3 py-2"
            >
              <span class="flex justify-center">
                <span class="flex h-5 w-5 items-center justify-center rounded-full bg-gray-100 text-xs text-gray-500">{{ row.rank }}</span>
              </span>
              <span class="truncate text-center text-sm font-medium text-gray-800">{{ row.name }}</span>
              <span class="truncate text-center text-xs text-gray-400">{{ sortDepartmentNamesByOrder(row.departments, crmDepartmentOrderMap).join(' / ') || '-' }}</span>
              <span class="text-center text-sm font-semibold text-blue-600">{{ row.total }}</span>
            </div>
            <div v-if="!visitStatsPersonRows.length" class="px-4 py-10 text-center text-sm text-gray-400">当前周期暂无拜访记录</div>
          </div>
        </section>

        <section class="flex min-h-0 flex-col rounded-lg border border-gray-200 bg-white">
          <div class="flex shrink-0 items-center justify-between border-b border-gray-100 px-3 py-3">
            <div>
              <h3 class="text-sm font-semibold text-gray-900">未参与拜访人清单</h3>
            </div>
            <div class="text-xs font-medium text-gray-400">共 {{ visitStatsMissingPeople.length }} 人</div>
          </div>
          <div class="grid shrink-0 grid-cols-[34%_66%] border-b border-gray-100 bg-gray-50/80 text-xs font-semibold text-gray-400">
            <span class="border-r border-gray-100 py-2 text-center">小组</span>
            <span class="py-2 text-center">姓名</span>
          </div>
          <div class="min-h-0 flex-1 overflow-y-auto" style="scrollbar-width:none">
            <div
              v-for="group in visitStatsMissingGroups"
              :key="group.department"
              class="group grid grid-cols-[34%_66%] border-b border-slate-300 transition-colors last:border-b-0 hover:bg-blue-50"
            >
              <div
                class="flex min-w-0 items-center justify-center border-r border-gray-100 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50"
              >
                <div class="flex min-w-0 items-center justify-center gap-1 text-center text-sm font-medium text-gray-700 group-hover:text-blue-700">
                  <span class="truncate">{{ group.department }}</span>
                  <span class="shrink-0 text-xs font-medium text-gray-400 group-hover:text-blue-500">({{ group.people.length }}人)</span>
                </div>
              </div>
              <div class="min-w-0 divide-y divide-gray-100">
                <div
                  v-for="person in group.people"
                  :key="normalizePersonKey(person)"
                  class="truncate px-3 py-2 text-center text-sm font-medium text-gray-700 transition-colors group-hover:bg-blue-50 group-hover:text-blue-700"
                >
                  {{ person.name }}
                </div>
              </div>
            </div>
            <div v-if="!visitStatsMissingGroups.length" class="px-4 py-10 text-center text-sm text-gray-400">当前周期全部人员已参与拜访</div>
          </div>
        </section>
      </div>

      <div v-else-if="visitViewMode === 'company'" class="flex min-h-0 flex-1 flex-col">
        <div class="mb-3 flex items-center justify-between">
          <div class="flex items-center gap-3">
            <CrmSearchableSelect v-model="statsYear" :options="statsYears.map(y => ({ value: Number(y), label: `${y}年` }))" class="w-28" :clearable="false" search-placeholder="搜索年份" aria-label="统计年份" />
            <div class="text-sm text-gray-500">共<span class="text-blue-600">{{ totalYearVisits }}</span>次</div>
          </div>
          <div class="flex flex-wrap gap-2">
            <button
              class="rounded-full border px-2.5 py-1 text-xs transition-all"
              :class="showCompany ? 'border-transparent bg-blue-600 text-white' : 'border-gray-200 bg-gray-50 text-gray-400'"
              @click="showCompany = !showCompany"
            >全公司</button>
            <button
              v-for="dept in statsDepts"
              :key="dept"
              class="rounded-full border px-2.5 py-1 text-xs transition-all"
              :class="visibleDepts.has(dept) ? 'border-transparent text-white' : 'border-gray-200 bg-gray-50 text-gray-400'"
              :style="{
                ...(visibleDepts.has(dept) ? { backgroundColor: deptColorMap[dept] } : {}),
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
        <div class="min-h-0 flex-1">
          <v-chart :option="companyChartOption" autoresize style="width:100%;height:100%" />
        </div>
      </div>

      <div v-else class="flex min-h-0 flex-1 flex-col">
        <div class="flex items-center gap-3">
          <CrmSearchableSelect v-model="groupYear" :options="statsYears.map(y => ({ value: Number(y), label: `${y}年` }))" class="w-28" :clearable="false" search-placeholder="搜索年份" aria-label="小组统计年份" />
          <CrmSearchableSelect v-model="selectedGroup" :options="statsDepts" class="w-36" :clearable="false" search-placeholder="搜索小组" aria-label="统计小组" />
          <div class="text-sm text-gray-500">共<span class="text-blue-600">{{ groupTotalYearVisits }}</span>次</div>
        </div>
        <div class="mb-3 flex items-center justify-between">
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
        <div class="min-h-0 flex-1">
          <v-chart :option="groupChartOption" autoresize style="width:100%;height:100%" />
        </div>
      </div>
    </div>
  </div>

  <!-- ===== Attendance group settings ===== -->
  <CrmAttendanceSettings v-else-if="subPage === 'crm-visit-attendance-settings'" ref="attendanceManagementRef" />

  <CrmVisitWeekComments v-if="weekCommentTarget" ref="weekCommentsRef" :key="`${session.userId}:${weekCommentTarget.employeeUserId}:${weekCommentTarget.month}:${weekCommentTarget.weekStart}`"
    :target="weekCommentTarget" @close="weekCommentTarget = null" @updated="reloadWeekCommentSummaries" />

  <CrmWorkLogCommentHistory v-if="calendarCommentsEnabled" :open="commentHistoryOpen"
    :employee-id="selectedWorkLogEmployeeUserId" :employee-name="selectedPerson?.name" :today="calendarToday"
    :month="calendarCommentMonth" :work-date="commentHistoryDate" :request-key="commentHistoryRequest" :returned-id="commentHistoryReturnedId"
    @close="commentHistoryOpen = false" @locate="locateCalendarComment" />

  <CrmLogCommentDialog v-if="salesProgressDate" :title="`${selectedPerson?.name || '当前人员'} · ${salesProgressDate} 销售进展`"
    @close="salesProgressDate = ''">
    <section v-for="row in salesProgressDays[salesProgressDate] || []" :key="row.kind" class="visit-progress-detail">
      <h3>{{ salesProgressLabel(row) }}</h3>
      <table>
        <thead><tr><th scope="col">名称</th><th scope="col">客户</th><th scope="col">金额</th><th scope="col">来源</th></tr></thead>
        <tbody><tr v-for="item in row.items" :key="item.id"><td>{{ item.name }}</td><td>{{ item.customerName || '—' }}</td>
          <td>{{ item.amount == null ? '—' : Number(item.amount).toLocaleString('zh-CN', { maximumFractionDigits: 2 }) }}</td>
          <td>{{ item.source }}</td></tr></tbody>
      </table>
    </section>
  </CrmLogCommentDialog>

  <CrmWorkLogDrawer
    ref="workLogDrawerRef"
    :open="Boolean(workLogTarget)"
    :employee-user-id="workLogTarget?.employeeUserId || ''"
    :employee-name="workLogTarget?.employeeName || ''"
    :work-date="workLogTarget?.workDate || ''"
    :visits="workLogTargetVisits"
    :employee-options="workLogEmployeeOptions"
    :current-user-id="currentWorkLogUserId"
    record-tabs
    :initial-record-tab="workLogTarget?.initialRecordTab || 'log'"
    :log-enabled="canUseWorkLogs"
    :comment-target="workLogTarget?.commentTarget"
    :auto-read-reports="!workLogTarget?.commentTarget"
    :suspended="Boolean(detailVisit || attendancePhotoPreviewUrl || customerDetailTarget)"
    @record-tab-change="handleRecordTabChange"
    @close="closeWorkLog"
    @return-to-comments="returnToCalendarComments"
    @saved="handleWorkLogStatusChange"
    @deleted="handleWorkLogStatusChange"
    @status-change="handleWorkLogStatusChange"
  >
    <template #attendance-records>
      <template v-if="drawerDay">
        <p class="mb-4 text-xs text-slate-500">当日拜访 · 共{{ drawerDay.total }}次有效拜访<span v-if="drawerDay.detailItems.length"> · {{ drawerDay.detailItems.length }}次打卡</span></p>
          <div class="space-y-5">
            <section v-if="canViewSelectedPersonAttendance() && drawerLeaves.length" class="space-y-2">
              <div class="flex items-center justify-between">
                <h4 class="text-sm font-semibold text-slate-800">请假</h4>
                <span class="text-xs text-slate-400">{{ drawerLeaves.length }} 条</span>
              </div>
              <div class="space-y-2">
                <div
                  v-for="record in drawerLeaves"
                  :key="record.id"
                  class="flex flex-wrap items-center gap-2 rounded-full border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800"
                >
                  <span class="rounded-full bg-amber-500 px-2 py-0.5 font-semibold text-white">请假</span>
                  <span class="font-medium">{{ leaveTimeText(record) }}</span>
                  <span v-if="leaveDurationText(record)" class="text-amber-600">{{ leaveDurationText(record) }}</span>
                </div>
              </div>
            </section>

            <section v-if="canViewSelectedPersonAttendance()" class="space-y-2">
              <div class="flex items-center justify-between">
                <h4 class="text-sm font-semibold text-slate-800">打卡</h4>
                <span class="text-xs text-slate-400">{{ drawerAttendance.length }} 条</span>
              </div>
              <div v-if="drawerAttendanceLoading" class="rounded-lg border border-slate-200 bg-slate-50 px-4 py-5 text-center text-sm text-slate-400">考勤情况加载中...</div>
              <div v-else-if="drawerAttendanceError" class="rounded-lg border border-rose-200 bg-rose-50 px-4 py-5 text-center text-sm text-rose-600">{{ drawerAttendanceError }}</div>
              <template v-else>
                <div v-if="drawerAttendance.length" class="space-y-3">
	                  <div
	                    v-for="record in drawerAttendance"
	                    :key="record.id"
	                    class="grid gap-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
	                    :class="shouldShowOutsideAttendanceFields(record) ? 'grid-cols-[minmax(0,1fr)_116px]' : 'grid-cols-1'"
	                  >
	                    <div class="min-w-0">
	                      <div class="flex flex-wrap items-center gap-2">
		                        <span class="rounded-full bg-sky-50 px-2.5 py-1 text-xs font-medium text-sky-700">{{ attendanceClockText(record.time) }}</span>
	                        <span class="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700">{{ record.checkTypeLabel || '-' }}</span>
	                        <span class="rounded-full px-2.5 py-1 text-xs font-medium" :class="attendanceTypeClass(record)">{{ attendanceTypeText(record) }}</span>
	                        <span class="rounded-full border px-2.5 py-1 text-xs font-medium" :class="attendanceTagClass(record.label)">{{ attendanceLabelText(record.label) }}</span>
	                      </div>
	                      <div v-if="shouldShowOutsideAttendanceFields(record)" class="mt-2 space-y-3 text-sm text-slate-700">
	                        <div class="grid grid-cols-[96px_minmax(0,1fr)] gap-3">
	                          <div class="text-slate-400">外勤备注</div>
	                          <div class="min-w-0 truncate" :title="record.outsideRemark || '-'">{{ record.outsideRemark || '-' }}</div>
	                        </div>
	                        <div class="grid grid-cols-[96px_minmax(0,1fr)] gap-3">
	                          <div class="text-slate-400">外勤地址</div>
	                          <div class="min-w-0 truncate" :title="record.outsideAddress || '-'">{{ record.outsideAddress || '-' }}</div>
	                        </div>
	                      </div>
	                    </div>
	                    <button
	                      v-if="shouldShowOutsideAttendanceFields(record) && attendancePhotoUrl(record)"
	                      type="button"
	                      class="flex h-[96px] w-[116px] shrink-0 self-start overflow-hidden rounded-md border border-slate-200 bg-slate-50 transition-colors hover:border-blue-300 hover:bg-blue-50"
	                      title="查看考勤图片"
	                      @click.stop="openAttendancePhotoPreview(record)"
	                    >
	                      <img :src="attendancePhotoUrl(record)" alt="考勤图片" class="h-full w-full object-cover" />
	                    </button>
	                    <div v-else-if="shouldShowOutsideAttendanceFields(record)" class="flex h-[96px] w-[116px] shrink-0 self-start items-center justify-center rounded-md border border-dashed border-slate-200 bg-slate-50 text-xs text-slate-300">
	                      暂无图片
	                    </div>
	                  </div>
                </div>
                <div v-else class="rounded-lg border border-slate-200 bg-slate-50 px-4 py-5 text-center text-sm text-slate-400">当日暂无打卡记录</div>
              </template>
            </section>

	            <section class="space-y-2">
	              <div class="flex items-center justify-between">
	                <h4 class="text-sm font-semibold text-slate-800">拜访记录</h4>
	                <span class="text-xs text-slate-400">{{ drawerDay.total }} 次</span>
	              </div>
              <div v-if="!drawerDay.total && !drawerDay.detailsLoading && !drawerDay.detailsError" class="rounded-lg border border-slate-200 bg-slate-50 px-4 py-5 text-center text-sm text-slate-400">当日暂无拜访记录</div>
	              <div v-else class="space-y-3">
                  <div v-if="drawerDay.detailsLoading" class="rounded-lg border border-slate-200 bg-slate-50 px-4 py-4 text-center text-sm text-slate-400">拜访明细加载中...</div>
                  <div v-else-if="drawerDay.detailsError" class="rounded-lg border border-rose-200 bg-rose-50 px-4 py-4 text-center text-sm text-rose-600">{{ drawerDay.detailsError }}</div>
	                <article v-for="group in drawerDayVisitGroups" :key="group.key" class="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm" :aria-label="`${group.items[0].customerName || '客户'} · ${group.items.length}次打卡，计1次拜访`">
                    <header class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
                      <strong class="min-w-0 break-words text-sm text-slate-800">{{ group.items[0].customerName || '未命名客户' }}</strong>
                      <span class="text-xs font-semibold text-blue-700">{{ group.items.length }}次打卡，计1次拜访</span>
                    </header>
	                <div
	                  v-for="v in group.items"
	                  :key="v.id"
	                  class="grid grid-cols-[minmax(0,1fr)_116px] gap-4 border-b border-slate-100 bg-white p-4 transition-colors last:border-b-0 hover:bg-blue-50/20"
	                  role="button"
	                  tabindex="0"
	                  :aria-label="`查看${v.customerName || '客户'}的拜访记录`"
	                  @click.stop="openVisitDetail(v)"
	                  @keydown.enter.self.prevent="openVisitDetail(v)"
	                  @keydown.space.self.prevent="openVisitDetail(v)"
	                >
	                  <div class="min-w-0 space-y-3">
	                    <div class="flex flex-wrap items-center gap-2">
	                      <span class="rounded-full bg-sky-50 px-2.5 py-1 text-xs font-medium text-sky-700">{{ visitTimeText(v) || '-' }}</span>
	                      <span v-if="v.endTime" class="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700">{{ v.endTime.slice(11) }}</span>
	                    </div>
	                    <div class="grid grid-cols-[64px_minmax(0,1fr)] gap-3 text-sm text-slate-700">
	                      <div class="text-slate-400">公司</div>
	                      <div class="min-w-0 truncate" :title="v.customerName || '-'">{{ v.customerName || '-' }}</div>
	                    </div>
	                    <div class="grid grid-cols-[64px_minmax(0,1fr)] gap-3 text-sm text-slate-700">
	                      <div class="text-slate-400">地址</div>
	                      <div class="min-w-0 truncate" :title="v.address || '-'">{{ v.address || '-' }}</div>
	                    </div>
	                    <div class="grid grid-cols-[64px_minmax(0,1fr)] gap-3 text-sm text-slate-700">
	                      <div class="text-slate-400">目的</div>
	                      <div class="min-w-0 truncate" :title="v.purpose || '-'">{{ v.purpose || '-' }}</div>
	                    </div>
	                    <div class="grid grid-cols-[64px_minmax(0,1fr)] gap-3 text-sm text-slate-700">
	                      <div class="text-slate-400">备注</div>
	                      <div class="min-w-0 truncate" :title="v.summary || '-'">{{ v.summary || '-' }}</div>
	                    </div>
	                  </div>
	                  <button
	                    v-if="visitPhotoUrl(v)"
	                    type="button"
	                    class="flex h-[96px] w-[116px] shrink-0 self-start items-center justify-center overflow-hidden rounded-md border border-slate-200 bg-slate-50 transition-colors hover:border-blue-300 hover:bg-blue-50"
	                    title="查看拜访图片"
	                    @click.stop="openVisitPhotoPreview(v)"
	                  >
	                    <img
	                      :src="visitPhotoUrl(v)"
	                      :alt="visitPhotoLabel(v)"
	                      class="h-full w-full object-cover"
	                    />
	                  </button>
	                  <div
	                    v-else
	                    class="flex h-[96px] w-[116px] shrink-0 self-start items-center justify-center rounded-md border border-dashed border-slate-200 bg-slate-50 text-xs text-gray-300"
	                    @click.stop
	                  >
	                    <div class="flex flex-col items-center gap-1">
	                      <Camera class="h-4 w-4" />
	                      <span>暂无凭证</span>
	                    </div>
	                  </div>
	                </div>
	                </article>
	                <div
	                  v-if="drawerDay.hiddenCount"
	                  class="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
	                >
	                  <div class="flex items-center justify-between gap-3">
	                    <div class="min-w-0">
	                      <div class="text-sm font-semibold text-slate-900">拜访次数</div>
	                      <div class="mt-1 text-xs text-slate-400">{{ drawerDay.employeeName || '-' }} · {{ drawerDay.dateText }}</div>
	                    </div>
	                    <div class="rounded-full bg-blue-50 px-3 py-1 text-sm font-semibold text-blue-700">{{ drawerDay.hiddenCount }} 次</div>
	                  </div>
	                </div>
	              </div>
	            </section>
          </div>
      </template>
    </template>
  </CrmWorkLogDrawer>

  <Teleport to="body">
    <div v-if="attendancePhotoPreviewUrl" class="fixed inset-0 z-[90] flex items-center justify-center bg-black/70 p-8" v-backdrop-dismiss="() => { attendancePhotoPreviewUrl = '' }">
      <div ref="attendancePhotoDialogRef" role="dialog" aria-modal="true" :aria-label="photoPreviewTitle" tabindex="-1" class="max-h-full max-w-full rounded-xl bg-white p-3 shadow-2xl" @click.stop @keydown.esc.stop.prevent="attendancePhotoPreviewUrl = ''" @keydown.tab.prevent="attendancePhotoDialogRef?.querySelector('button')?.focus()">
        <div class="mb-2 flex items-center justify-between gap-4">
	          <p class="text-sm font-medium text-gray-700">{{ photoPreviewTitle }}</p>
          <button type="button" aria-label="关闭图片预览" class="rounded-full p-1 text-gray-400 hover:bg-gray-100" @click="attendancePhotoPreviewUrl = ''">
            <X class="h-5 w-5" />
          </button>
        </div>
        <img :src="attendancePhotoPreviewUrl" alt="考勤图片预览" class="max-h-[80vh] max-w-[80vw] rounded-lg object-contain" />
      </div>
    </div>
  </Teleport>

  <CrmVisitDetailDrawer
    ref="statsDetailDrawerRef"
    :embedded-modal="Boolean(workLogTarget)"
    :visit="detailVisit"
    :customers="customerList"
    :salespeople="crmEnabledSalespeople"
    :deleted-ids="deletedIds"
    :visit-purposes="visitPurposes"
    :suspend-back="Boolean(customerDetailTarget)"
    :allow-customer-open="!attendanceOnlyMode"
    :customer-open-error="visitCustomerOpenFailure && visitCustomerOpenFailure.visitId === detailVisit?.id ? visitCustomerOpenFailure.message : ''"
    :readonly="!canEditVisitRecords"
    @close="closeVisitDetail"
    @update="handleStatsDetailUpdate"
    @delete="handleStatsDetailDelete"
    @restore="handleStatsDetailRestore"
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

  <Teleport to="body">
    <div
      v-if="abnormalClickTip.visible"
      :key="abnormalClickTip.key"
      class="abnormal-click-tip pointer-events-none fixed z-[220] rounded-md border border-rose-200 bg-white px-3 py-1.5 text-xs font-semibold text-rose-600 shadow-lg"
      :style="abnormalClickTipStyle"
    >
      {{ abnormalClickTip.text }}
    </div>
  </Teleport>

  <Teleport to="body">
    <div v-if="subPage === 'crm-visit-abnormal' && abnormalHistoryOpen" class="fixed inset-0 z-[180] flex justify-end">
      <div class="absolute inset-0 bg-black/30" v-backdrop-dismiss="() => { abnormalHistoryOpen = false }" />
      <aside class="relative flex h-full w-[420px] max-w-[92vw] flex-col bg-white shadow-2xl">
        <div class="flex shrink-0 items-center justify-between border-b border-gray-100 px-5 py-4">
          <div class="min-w-0">
            <div class="text-xs font-medium text-gray-400">操作历史</div>
            <h3 class="mt-1 truncate text-sm font-semibold text-gray-900">
              {{ abnormalSelectedPerson?.name || '-' }} · {{ abnormalSelectedDate ? abnormalDateLabel(abnormalSelectedDate) : '-' }}
            </h3>
          </div>
          <button class="rounded-md p-1.5 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700" @click="abnormalHistoryOpen = false">
            <X class="h-4.5 w-4.5" />
          </button>
        </div>
        <div class="flex-1 overflow-y-auto bg-[#F6F7F9] p-5">
          <div v-if="!abnormalSelectedDate" class="rounded-lg border border-gray-200 bg-white px-4 py-10 text-center text-sm text-gray-400">
            请选择异常日期
          </div>
          <div v-else-if="!abnormalHistoryRows.length" class="rounded-lg border border-gray-200 bg-white px-4 py-10 text-center text-sm text-gray-400">
            暂无历史记录
          </div>
          <div v-else class="space-y-3">
            <div v-for="history in abnormalHistoryRows" :key="history.id" class="rounded-lg border border-gray-200 bg-white p-4 shadow-sm">
              <div class="flex items-start justify-between gap-3">
                <div class="min-w-0 flex-1">
                  <p class="text-sm font-semibold leading-6 text-gray-900">{{ abnormalHistoryTitle(history) }}</p>
                  <div v-if="abnormalHistoryDetails(history).length" class="mt-2 space-y-1">
                    <p v-for="(line, index) in abnormalHistoryDetails(history)" :key="index" class="text-xs font-normal leading-5 text-gray-500">{{ line }}</p>
                  </div>
                  <p class="mt-2 text-xs text-gray-500">
                    {{ history.actorName || history.actorUserId || '-' }}
                  </p>
                </div>
                <div class="flex shrink-0 items-center gap-1 text-xs text-gray-400">
                  <Clock3 class="h-3.5 w-3.5" />{{ abnormalHistoryTimeText(history.createdAt) }}
                </div>
              </div>
            </div>
          </div>
        </div>
      </aside>
    </div>
  </Teleport>

  <CrmCustomerManagement
    v-if="customerDetailTarget"
    ref="customerDetailComponentRef"
    drawer-only
    sub-page="crm-customer-list"
    :detail-target="customerDetailTarget"
    :external-customers="customerList"
    :crm-departments="crmDepartmentScope"
    :enabled-crm-departments="enabledCrmDepartments"
    @close="customerDetailTarget = null"
    @customer-saved="customerList = customerList.map(customer => customer.id === $event.id ? $event : customer)"
  />
	</template>

<style scoped>
.month-ranking-panel {
  --rank-filter-height:30px;
  --rank-person-columns:22px minmax(68px,1fr) minmax(56px,.8fr) minmax(76px,1fr) 22px;
  width:clamp(240px,var(--visit-ranking-width,clamp(280px,23%,440px)),max(240px,calc(100% - 330px)));
}
.visit-calendar-divider { position:relative; flex:0 0 10px; cursor:col-resize; touch-action:none; outline-offset:-2px; }
.visit-calendar-divider::before { content:''; position:absolute; inset:0 4px; background:var(--mj-border,#cbd5e1); }
.visit-calendar-divider::after { content:'⋮'; position:absolute; top:50%; left:50%; width:12px; height:36px; display:grid; place-items:center; transform:translate(-50%,-50%); border:1px solid var(--mj-border,#cbd5e1); border-radius:4px; background:white; color:var(--mj-primary,#2563eb); }
.visit-calendar-divider:is(:hover,:focus-visible,:active)::before { background:var(--mj-primary,#2563eb); }
.month-ranking-columns { display:grid; grid-template-columns:var(--rank-person-columns); align-items:center; }
.month-ranking-panel.has-week-comments .month-ranking-columns { grid-template-columns:var(--rank-person-columns) 54px; }
.month-ranking-person { display:grid; grid-template-columns:var(--rank-person-columns); align-items:center; flex:1; min-width:0; text-align:center; border-radius:4px; }
.month-ranking-person:focus-visible { outline:2px solid var(--mj-primary,#2563eb); outline-offset:2px; }
.month-ranking-week-comment { flex-shrink:0; margin-left:6px; }
.month-ranking-count { display:inline-flex; align-items:center; gap:4px; white-space:nowrap; }
.month-ranking-count-value { min-width:2ch; text-align:right; }
.visit-year-count { color:var(--mj-primary-hover,#1d4ed8); font-weight:600; }
.visit-calendar-shortcuts { display:flex; flex:none; align-items:center; gap:1px; padding:2px; border:1px solid var(--mj-border,#e2e8f0); border-radius:5px; background:var(--mj-surface-soft,#f8fafc); }
.visit-calendar-shortcuts button { flex:none; min-height:26px; padding:3px 7px; border-radius:3px; color:var(--mj-primary,#2563eb); font-size:12px; font-weight:600; }
.visit-calendar-shortcuts button:hover { background:var(--mj-primary-soft,#eff6ff); }
.visit-calendar-shortcuts button[aria-pressed="true"] { background:var(--mj-primary,#2563eb); color:white; }
.visit-calendar-shortcuts button:focus-visible { outline:2px solid var(--mj-primary,#2563eb); outline-offset:2px; }
.month-ranking-top-row { display:grid; grid-template-columns:minmax(0,1fr) 40%; align-items:center; gap:8px; --rank-filter-height:36px; }
.month-ranking-top-row > [data-stats-date-picker] { min-width:0; height:var(--rank-filter-height); }
.month-ranking-top-row > [data-stats-date-picker] button:disabled { background:var(--mj-workspace,#f1f5f9); color:var(--mj-text-muted,#94a3b8); cursor:not-allowed; }
.month-ranking-top-row > [data-stats-date-picker] button:disabled svg { color:var(--mj-text-muted,#94a3b8); }
.month-ranking-search { position:relative; min-width:0; }
.month-ranking-search input { width:100%; min-width:0; height:var(--rank-filter-height); border:1px solid var(--mj-border,#e2e8f0); border-radius:6px; padding:0 22px 0 7px; background:var(--mj-surface,#fff); color:var(--mj-text,#0f172a); font-size:12px; outline:none; }
.month-ranking-search input::placeholder { color:var(--mj-text-muted,#94a3b8); }
.month-ranking-search input::-webkit-search-cancel-button { display:none; }
.month-ranking-search button { position:absolute; right:3px; top:3px; display:grid; width:24px; height:24px; place-items:center; color:var(--mj-text-secondary,#64748b); border-radius:4px; }
.month-ranking-search button:hover { background:var(--mj-primary-soft,#eff6ff); }
.month-ranking-department { display:flex; align-items:center; justify-content:space-between; gap:4px; width:100%; height:var(--rank-filter-height); border:1px solid var(--mj-border,#e2e8f0); border-radius:6px; padding:0 6px; background:var(--mj-surface,#fff); color:var(--mj-text-secondary,#475569); font-size:12px; }
.month-ranking-department span { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.month-ranking-department svg { flex-shrink:0; }
.month-ranking-search input:focus,.month-ranking-department[aria-expanded="true"] { border-color:var(--mj-primary,#2563eb); box-shadow:0 0 0 2px rgb(37 99 235 / 12%); }
.month-ranking-department-menu { position:absolute; right:0; top:calc(100% + 4px); z-index:var(--mj-layer-menu,90); width:196px; max-width:calc(100vw - 32px); max-height:280px; overflow:auto; padding:4px; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; background:var(--mj-surface,#fff); box-shadow:0 10px 24px rgb(15 23 42 / 12%); }
.month-ranking-department-menu button { display:flex; align-items:center; justify-content:space-between; gap:8px; width:100%; min-height:32px; border-radius:5px; padding:5px 8px; color:var(--mj-text-secondary,#475569); font-size:12px; text-align:left; }
.month-ranking-department-menu button:hover,.month-ranking-department-menu button:focus-visible,.month-ranking-department-menu .is-selected { background:var(--mj-primary-soft,#eff6ff); color:var(--mj-primary,#2563eb); }
.month-ranking-department-menu button:focus-visible,.month-ranking-department:focus-visible,.month-calendar-range button:focus-visible { outline:2px solid var(--mj-primary,#2563eb); outline-offset:-2px; }
.month-calendar-body { --month-calendar-heading-height:33px; --month-calendar-week-width:68px; --month-calendar-day-min-width:112px; display:flex; flex:1; min-height:0; min-width:0; overflow-x:auto; }
.visit-comment-history-button { display:inline-flex; min-height:28px; align-items:center; gap:5px; border:1px solid #cbd5e1; border-radius:4px; padding:3px 8px; background:#fff; color:#2563eb; font-size:12px; white-space:nowrap; }
.visit-comment-history-button:hover:not(:disabled),.visit-calendar-comments:hover { background:#eff6ff; }
.visit-comment-history-button:disabled { opacity:.5; }
.visit-calendar-comments { position:absolute; top:27px; right:4px; display:inline-flex; min-height:20px; align-items:center; gap:3px; border:1px solid #cbd5e1; border-radius:4px; padding:1px 4px; background:#fff; color:#64748b; font-size:11px; white-space:nowrap; }
.visit-calendar-comments.has-unread { border-color:#93c5fd; background:#eff6ff; color:#1d4ed8; font-weight:600; }
.visit-comment-unread-dot { width:5px; height:5px; border-radius:50%; background:#dc2626; }
.visit-calendar-progress { position:absolute; top:27px; left:5px; right:4px; bottom:35%; display:flex; min-height:0; gap:4px; overflow:hidden; align-items:center; color:#334155; font-size:11px; }
.visit-calendar-progress.has-comments { right:44px; }
.visit-calendar-progress-viewport { flex:1; min-width:0; max-height:100%; overflow:auto hidden; overflow-y:auto; scrollbar-width:thin; overscroll-behavior:contain; }
.visit-calendar-progress-line { display:block; max-width:100%; overflow:hidden; text-overflow:ellipsis; line-height:17px; white-space:nowrap; text-align:left; }
.visit-calendar-progress-line.is-won,.visit-calendar-progress-line.is-contract { color:#15803d; font-weight:700; }
.visit-calendar-progress-line:hover,.visit-calendar-progress-view:hover { text-decoration:underline; }
.visit-calendar-progress-view { flex:none; color:#2563eb; font-weight:600; }
.visit-progress-detail { margin-bottom:14px; font-size:12px; }
.visit-progress-detail h3 { margin-bottom:6px; color:#1e3a8a; font-size:14px; font-weight:600; }
.visit-progress-detail table { width:100%; border-collapse:collapse; }
.visit-progress-detail th,.visit-progress-detail td { padding:5px 6px; border-bottom:1px solid #e2e8f0; text-align:left; overflow-wrap:anywhere; }
.visit-calendar-year-disabled { filter:grayscale(1); opacity:.38; background:var(--mj-workspace,#f1f5f9); user-select:none; }
.month-calendar-range { display:grid; flex:0 0 var(--month-calendar-week-width); min-height:0; border-right:1px solid var(--mj-border,#e2e8f0); background:var(--mj-surface-soft,#f8fafc); }
.month-calendar-week-label { display:flex; min-height:0; align-items:center; justify-content:center; padding:0 4px; border-bottom:1px solid var(--mj-border,#e2e8f0); }
.month-calendar-week-label:last-child { border-bottom:0; }
.month-calendar-range button { min-height:28px; width:100%; padding:3px 4px; border:1px solid transparent; border-radius:6px; color:var(--mj-text-secondary,#64748b); background:transparent; font-size:12px; font-weight:500; white-space:nowrap; font-variant-numeric:tabular-nums; }
.month-calendar-range button:hover:not(:disabled) { background:var(--mj-primary-soft,#eff6ff); color:var(--mj-primary,#2563eb); }
.month-calendar-range button:disabled { color:var(--mj-text-muted,#94a3b8); cursor:not-allowed; }
.month-calendar-range button[aria-pressed="true"] { color:var(--mj-primary,#2563eb); background:var(--mj-primary-soft,#eff6ff); border-color:#bfdbfe; }
.month-calendar-range button[aria-current="date"] { color:white; background:var(--mj-primary,#2563eb); border-color:var(--mj-primary,#2563eb); }
.month-calendar-range button[aria-current="date"]:hover { background:var(--mj-primary-hover,#1d4ed8); }
.month-calendar-range button[aria-current="date"]:focus-visible { outline-color:white; }
.month-calendar-days { display:flex; flex:1; min-width:calc(7 * var(--month-calendar-day-min-width)); min-height:0; flex-direction:column; }
.month-calendar-heading { height:var(--month-calendar-heading-height); }
.month-calendar-week { position:relative; }
.month-calendar-week [data-calendar-non-workday] { background:var(--mj-workspace,#f1f5f9); }
.month-calendar-week [data-calendar-outside-month] { --month-calendar-muted-opacity:0.18; background:var(--mj-surface-soft,#f8fafc); }
.month-calendar-week [data-calendar-outside-month] > span { opacity:var(--month-calendar-muted-opacity); filter:grayscale(1); }
.month-calendar-week [data-calendar-outside-month][aria-current="date"] > span:first-child { opacity:1; filter:none; }
.month-calendar-week [data-calendar-outside-month]:is(:hover, :focus-within) > span { opacity:1; filter:none; }
.abnormal-click-tip {
  animation: abnormal-click-tip-float 1.2s ease-out forwards;
  display: -webkit-box;
  width: 160px;
  max-width: calc(100vw - 24px);
  overflow: hidden;
  line-height: 1.45;
  text-align: center;
  transform: translate(-50%, -110%);
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

@keyframes abnormal-click-tip-float {
  0% {
    opacity: 0;
    transform: translate(-50%, -80%);
  }
  15% {
    opacity: 1;
    transform: translate(-50%, -125%);
  }
  100% {
    opacity: 0;
    transform: translate(-50%, -190%);
  }
}
</style>
