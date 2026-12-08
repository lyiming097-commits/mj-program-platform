<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { ArrowLeft, ChevronRight, LoaderCircle, Search, X } from '@lucide/vue';
import PlatformDetailDrawer from '@platform-ui/PlatformDetailDrawer.vue';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import { LOGIN_SESSION_CHANGE_EVENT, loadLoginSession } from '@/session';
import { loadCrmEmployeeDirectory, loadWorkLogMonthSummary, loadWorkLogReviewQueue } from './crm-api_web.js';
import { employeeSearchFields, matchesEmployeeSearch } from './employee-search.js';
import { createDepartmentOrderMap, departmentOrderValue, sortDepartmentNamesByOrder } from './department-order_web.js';
import CrmInlineSearchFilter from './CrmInlineSearchFilter_web.vue';
import CrmWorkLogDateColumnFilter from './CrmWorkLogDateColumnFilter_web.vue';
import CrmWorkLogDrawer from './CrmWorkLogDrawer_web.vue';
import CrmWorkLogReviewPane from './CrmWorkLogReviewPane_web.vue';
import CrmWorkLogRows from './CrmWorkLogRows_web.vue';
import { workLogAccess } from './worklog-permissions_web.js';
import { beijingDay, dailyRows, hasFeedback, hasLog, isPendingLog, logKey, logState, monthWindow, normalizeLog, rowStats, teamSummary } from './worklog-workbench_web.js';

const props = defineProps({ crmPermission: { type: Object, default: () => ({}) }, enabledCrmDepartments: { type: Array, default: () => [] }, navigationTarget: { type: String, default: '' } });
const session = ref(loadLoginSession() || {});
const today = ref(beijingDay());
const month = ref(today.value.slice(0, 7));
const range = ref('month');
const view = ref('mine');
const employees = ref([]), directoryDepartments = ref([]), directoryLoading = ref(false), directoryError = ref('');
const ownItems = ref([]), teamItems = ref([]), teamPeople = ref([]), reportItems = ref([]);
const visibleItems = ref([]), visibleLoading = ref(false), visibleError = ref(''), visibleDataKey = ref('');
const ownLoaded = ref(false), ownLoading = ref(false), ownError = ref('');
const ownRequiredByMonth = ref({});
const ownNonWorkdaysByMonth = ref({});
const commentUnreadAvailable = ref(false);
const teamLoading = ref(false), teamError = ref(''), inboxLoading = ref(false), inboxError = ref('');
const teamDataKey = ref('');
const canReviewTeam = ref(false);
const stateFilter = ref('pending'), search = ref(''), departmentFilter = ref(''), personFilter = ref('');
const dateQuery = ref(month.value);
const inboxFilter = ref('unread'), selectedReportKey = ref('');
const workLogTarget = ref(null), workLogDrawerRef = ref(null), reviewPane = ref(null);
const confirmOpen = ref(false), rulesOpen = ref(false);
let pendingAction = null, returnFocus = null, directorySerial = 0, ownSerial = 0, teamSerial = 0, inboxSerial = 0, visibleSerial = 0;
const currentUserId = computed(() => String(session.value?.userId || '').trim());
const logAccess = computed(() => workLogAccess({ ...session.value, ...props.crmPermission }));
const canUseWorkLogs = computed(() => logAccess.value.canView);
const readOnly = computed(() => logAccess.value.readOnly);
const ownPerson = computed(() => employees.value.find(person => person.userId === currentUserId.value));
const months = computed(() => monthWindow(month.value, range.value === 'recent' ? 3 : 1));
const ownRows = computed(() => ownLoaded.value && !ownError.value ? dailyRows(ownItems.value, ownPerson.value, months.value, today.value, ownRequiredByMonth.value, ownNonWorkdaysByMonth.value) : []);
const personalStats = computed(() => rowStats(ownRows.value, today.value));
const reportUnread = computed(() => reportItems.value.filter(row => row.currentViewerUnread || row.unread).length);
const activeLogTab = computed(() => view.value === 'mine' ? stateFilter.value : view.value);
const logTabs = computed(() => readOnly.value ? [{ id: 'logs', label: '日志列表', title: '只读查看全部销售日志' }] : [
  { id: 'pending', label: '待我提交', count: ownLoaded.value ? personalStats.value.pending : '—', title: ownLoaded.value ? `待我提交 ${personalStats.value.pending} 份，其中 ${personalStats.value.overdue} 份已过日志日期` : '读取中' },
  { id: 'logs', label: '日志列表', title: '查看权限范围内的日志' },
  { id: 'feedback', label: '有回复', count: ownLoaded.value && commentUnreadAvailable.value ? personalStats.value.feedback : '—', title: commentUnreadAvailable.value ? '有未读回复或评论的日志，同一份只计一次' : '显示已有上报回复；评论未读统计暂不可用' },
  { id: 'inbox', label: '上报给我', count: inboxLoading.value || inboxError.value ? '—' : reportUnread.value, title: '待我审阅的上报日志' },
  ...(canReviewTeam.value ? [{ id: 'team', label: '团队总览' }] : []),
]);
const departmentOrder = computed(() => createDepartmentOrderMap(directoryDepartments.value.length ? directoryDepartments.value : props.enabledCrmDepartments));
const departmentNames = person => (person?.departments || []).map(item => item.name).filter(Boolean);
const departmentLabel = person => departmentNames(person).join('、') || '—';
const departmentOptions = computed(() => [{ value: '', label: '全部部门' }, ...sortDepartmentNamesByOrder([...new Set([...employees.value, ...teamPeople.value].flatMap(departmentNames))], departmentOrder.value).map(name => ({ value: name, label: name }))]);
const stateOptions = [
  { value: 'all', label: '全部状态' }, { value: 'pending', label: '未提交' },
  { value: 'submitted', label: '已提交' },
];
function rowEmployeeOptions(rows) {
  return [{ value: '', label: '全部人员' }, ...new Map(rows.map(row => {
    const person = employees.value.find(item => item.userId === row.employeeUserId) || teamPeople.value.find(item => item.userId === row.employeeUserId) || {};
    return [row.employeeUserId, { ...person, value: row.employeeUserId, userId: row.employeeUserId, name: row.employeeName,
      label: `${row.employeeName}${departmentNames(person).length ? ` · ${departmentLabel(person)}` : ''}`, displayLabel: row.employeeName }];
  })).values()];
}
const reportEmployeeOptions = computed(() => rowEmployeeOptions(reportItems.value));
const logEmployeeOptions = computed(() => rowEmployeeOptions(visibleItems.value));
const logDepartmentOptions = computed(() => [{ value: '', label: '全部部门' }, ...sortDepartmentNamesByOrder([...new Set(visibleItems.value.flatMap(departmentNames))], departmentOrder.value).map(name => ({ value: name, label: name }))]);
const logPeriods = computed(() => monthWindow(today.value.slice(0, 7), 12));
const logMonths = computed(() => logPeriods.value.filter(period => `${period.year}-${String(period.month).padStart(2, '0')}`.startsWith(dateQuery.value)));
function matchesRow(row) {
  if (dateQuery.value.trim() && !row.workDate.includes(dateQuery.value.trim())) return false;
  if (departmentFilter.value && !departmentNames(row).includes(departmentFilter.value)) return false;
  if (personFilter.value && row.employeeUserId !== personFilter.value) return false;
  const query = search.value.trim();
  if (!query) return true;
  const person = employees.value.find(item => item.userId === row.employeeUserId) || teamPeople.value.find(item => item.userId === row.employeeUserId) || {};
  return row.workDate.includes(query) || departmentLabel(row).includes(query) || matchesEmployeeSearch(query, { ...person, userId: row.employeeUserId, name: row.employeeName });
}
function matchesState(row) {
  if (stateFilter.value === 'pending') return view.value === 'logs' ? logState(row) === 'pending' : isPendingLog(row);
  if (stateFilter.value === 'feedback') return hasFeedback(row);
  return stateFilter.value === 'all' || logState(row) === stateFilter.value;
}
const pendingRows = computed(() => ownRows.value.filter(row => matchesState(row) && matchesRow(row)).sort((a, b) => {
  if (stateFilter.value === 'pending') return a.workDate.localeCompare(b.workDate);
  return b.workDate.localeCompare(a.workDate);
}));
const visibleRows = computed(() => visibleItems.value.filter(matchesRow).filter(matchesState)
  .sort((a, b) => b.workDate.localeCompare(a.workDate) || a.employeeName.localeCompare(b.employeeName, 'zh-CN')));
const summaries = computed(() => teamSummary(teamItems.value.filter(row => row.workDate <= today.value), teamPeople.value, today.value)
  .filter(person => (!departmentFilter.value || departmentNames(person).includes(departmentFilter.value))
    && (!search.value.trim() || matchesEmployeeSearch(search.value, person) || departmentLabel(person).includes(search.value.trim()))));
const teamStats = computed(() => summaries.value.reduce((sum, person) => ({ total: sum.total + person.total, submitted: sum.submitted + person.submitted, pending: sum.pending + person.pending }), { total: 0, submitted: 0, pending: 0 }));
const filteredTeamRows = computed(() => teamItems.value.filter(matchesRow).filter(matchesState).sort((a, b) => b.workDate.localeCompare(a.workDate)));
const selectedTeamPerson = computed(() => teamPeople.value.find(person => person.userId === personFilter.value));
const inboxRows = computed(() => reportItems.value.filter(matchesRow).filter(row => inboxFilter.value === 'all' || Boolean(row.currentViewerUnread || row.unread) === (inboxFilter.value === 'unread'))
  .sort((a, b) => Number(Boolean(b.currentViewerUnread || b.unread)) - Number(Boolean(a.currentViewerUnread || a.unread)) || b.workDate.localeCompare(a.workDate)));
const selectedReport = computed(() => reportItems.value.find(row => row.key === selectedReportKey.value) || null);
const nextReport = computed(() => {
  const index = inboxRows.value.findIndex(row => row.key === selectedReportKey.value);
  return inboxRows.value[index + 1] || (index < 0 ? inboxRows.value[0] : null);
});
const activeError = computed(() => view.value === 'logs' ? visibleError.value || directoryError.value : view.value === 'team' ? teamError.value : view.value === 'inbox' ? inboxError.value : ownError.value);
const activeLoading = computed(() => view.value === 'logs' ? visibleLoading.value || directoryLoading.value : view.value === 'team' ? teamLoading.value : view.value === 'inbox' ? inboxLoading.value : ownLoading.value);
const requestKey = computed(() => `${currentUserId.value}:${month.value}:${range.value}`);
const needsTeamData = computed(() => view.value === 'team');
// The directory is for selection; only the authenticated CRM scope grants access.
const visibleUserIds = computed(() => {
  const allowed = new Set((props.crmPermission.accessibleUserIds || []).map(String));
  const admin = logAccess.value.canViewAll;
  return employees.value.filter(person => person.userId !== currentUserId.value && (admin || allowed.has(person.userId))).map(person => person.userId).sort();
});
const visibleRequestKey = computed(() => `${currentUserId.value}:${readOnly.value}:${logMonths.value.map(period => `${period.year}-${period.month}`).join(',')}:${visibleUserIds.value.join(',')}`);

function normalizePerson(person) {
  return { ...person, userId: String(person.userId || person.id || ''), name: person.rawName || person.name || person.userId,
    departments: (person.departments || []).map(item => ({ ...item, id: String(item.id || item.deptId || ''), name: item.name || item.deptName || '' })), ...employeeSearchFields(person) };
}
async function loadDirectory() {
  const id = ++directorySerial;
  directoryLoading.value = true; directoryError.value = '';
  try {
    const data = await loadCrmEmployeeDirectory();
    if (id !== directorySerial) return;
    directoryDepartments.value = data.enabledCrmDepartments || [];
    const ordered = (data.items || []).map(normalizePerson).filter(person => person.userId);
    employees.value = ordered.sort((a, b) => departmentOrderValue(a.departments[0] || {}, departmentOrder.value) - departmentOrderValue(b.departments[0] || {}, departmentOrder.value) || a.name.localeCompare(b.name, 'zh-CN'));
    if (readOnly.value) { canReviewTeam.value = false; return; }
    const result = await loadWorkLogReviewQueue({ ...months.value[0], capabilitiesOnly: 1 });
    if (id !== directorySerial) return;
    canReviewTeam.value = Boolean(result.canReviewTeam);
  } catch (failure) { if (id === directorySerial) directoryError.value = failure?.message || '人员与权限读取失败，请重试'; }
  finally { if (id === directorySerial) directoryLoading.value = false; }
}
async function loadOwn() {
  const id = ++ownSerial, key = requestKey.value, employee = currentUserId.value;
  ownLoaded.value = false; ownItems.value = []; ownRequiredByMonth.value = {}; ownNonWorkdaysByMonth.value = {}; ownError.value = ''; commentUnreadAvailable.value = false;
  if (!canUseWorkLogs.value || readOnly.value || !employee || directoryLoading.value || directoryError.value) { ownLoading.value = false; return; }
  ownLoading.value = true;
  try {
    const periods = months.value;
    const results = await Promise.all(periods.map(period => loadWorkLogMonthSummary({ ...period, employeeUserId: employee, includeSubmissionPolicy: true })));
    if (id !== ownSerial || key !== requestKey.value || employee !== currentUserId.value) return;
    ownItems.value = [...new Map(results.flatMap(result => (result.items || []).map(row => ({ ...row,
      ...(typeof result.logSubmissionRequired === 'boolean' ? { logSubmissionRequired: result.logSubmissionRequired
        && row.logSubmissionRequired !== false && !(result.nonWorkdays || []).includes(row.workDate) } : {}),
    }))).map(row => [logKey(row), normalizeLog(row, employees.value)])).values()];
    ownRequiredByMonth.value = Object.fromEntries(periods.map((period, index) => [
      `${period.year}-${String(period.month).padStart(2, '0')}`, results[index].logSubmissionRequired,
    ]));
    ownNonWorkdaysByMonth.value = Object.fromEntries(periods.map((period, index) => [
      `${period.year}-${String(period.month).padStart(2, '0')}`, results[index].nonWorkdays || [],
    ]));
    commentUnreadAvailable.value = results.every(result => result.commentUnreadAvailable === true);
    ownLoaded.value = true;
  } catch (failure) { if (id === ownSerial) ownError.value = failure?.message || '日志读取失败，请重试'; }
  finally { if (id === ownSerial) ownLoading.value = false; }
}
async function loadVisibleLogs() {
  const id = ++visibleSerial, key = visibleRequestKey.value;
  visibleItems.value = []; visibleError.value = ''; visibleDataKey.value = ''; visibleLoading.value = false;
  if (!canUseWorkLogs.value || directoryLoading.value || directoryError.value || view.value !== 'logs') return;
  visibleLoading.value = true;
  try {
    const userIds = [...new Set([...(readOnly.value ? [] : [currentUserId.value]), ...visibleUserIds.value].filter(Boolean))];
    const requests = [
      ...userIds.flatMap(employeeUserId => logMonths.value.map(period => ({ ...period, employeeUserId, includeSubmissionPolicy: true }))),
      ...(readOnly.value ? [] : logMonths.value.map(period => ({ ...period, reportedToMe: true, includeSubmissionPolicy: true }))),
    ];
    const items = [];
    for (let index = 0; index < requests.length; index += 3) {
      const results = await Promise.all(requests.slice(index, index + 3).map(params => loadWorkLogMonthSummary(params)));
      if (id !== visibleSerial || key !== visibleRequestKey.value) return;
      items.push(...results.flatMap(result => (result.items || []).map(row => ({ ...row,
        ...(typeof result.logSubmissionRequired === 'boolean' ? { logSubmissionRequired: result.logSubmissionRequired
          && row.logSubmissionRequired !== false && !(result.nonWorkdays || []).includes(row.workDate) } : {}),
      }))));
    }
    const unique = new Map();
    for (const row of items) {
      const key = logKey(row), previous = unique.get(key);
      unique.set(key, normalizeLog({ ...previous, ...row,
        ...(previous?.logSubmissionRequired === false ? { logSubmissionRequired: false } : {}),
      }, employees.value));
    }
    visibleItems.value = [...unique.values()].filter(hasLog);
    visibleDataKey.value = key;
  } catch (failure) { if (id === visibleSerial) visibleError.value = failure?.message || '日志列表读取失败，请重试'; }
  finally { if (id === visibleSerial) visibleLoading.value = false; }
}
async function loadTeam() {
  const id = ++teamSerial, key = requestKey.value;
  teamError.value = ''; teamItems.value = []; teamPeople.value = []; teamDataKey.value = '';
  if (!canUseWorkLogs.value || !canReviewTeam.value) { teamLoading.value = false; return; }
  teamLoading.value = true;
  try {
    const results = await Promise.all(months.value.map(period => loadWorkLogReviewQueue({ ...period, includeSubmissionPolicy: true })));
    if (id !== teamSerial || key !== requestKey.value) return;
    if (results.some(result => !result.canReviewTeam)) { canReviewTeam.value = false; return; }
    teamPeople.value = [...new Map(results.flatMap(result => result.people || []).map(person => [person.userId, normalizePerson(person)])).values()];
    teamItems.value = [...new Map(results.flatMap(result => result.items || []).map(row => [logKey(row), normalizeLog(row, teamPeople.value)])).values()];
    teamDataKey.value = key;
  } catch (failure) { if (id === teamSerial) teamError.value = failure?.message || '团队日志读取失败，请重试'; }
  finally { if (id === teamSerial) teamLoading.value = false; }
}
async function loadInbox() {
  const id = ++inboxSerial, key = requestKey.value;
  inboxError.value = ''; reportItems.value = [];
  if (!canUseWorkLogs.value || readOnly.value) { inboxLoading.value = false; return; }
  inboxLoading.value = true;
  try {
    const results = await Promise.all(months.value.map(period => loadWorkLogMonthSummary({ ...period, reportedToMe: true })));
    if (id !== inboxSerial || key !== requestKey.value) return;
    reportItems.value = [...new Map(results.flatMap(result => result.items || []).map(row => [logKey(row), normalizeLog(row, employees.value)])).values()];
    if (!reportItems.value.some(row => row.key === selectedReportKey.value)) selectedReportKey.value = '';
  } catch (failure) { if (id === inboxSerial) inboxError.value = failure?.message || '上报日志读取失败，请重试'; }
  finally { if (id === inboxSerial) inboxLoading.value = false; }
}
function hasPendingChanges() { return Boolean(reviewPane.value?.hasPendingChanges?.() || workLogDrawerRef.value?.hasPendingChanges?.()); }
function isBusy() { return Boolean(reviewPane.value?.isBusy?.() || workLogDrawerRef.value?.isBusy?.()); }
function requestAction(action) {
  if (isBusy()) return;
  if (reviewPane.value?.hasPendingChanges?.()) { pendingAction = action; confirmOpen.value = true; return; }
  action();
}
function confirmLeave() { reviewPane.value?.discard?.(); confirmOpen.value = false; const action = pendingAction; pendingAction = null; action?.(); }
function changeView(value, state = value === 'mine' ? 'pending' : 'all') {
  requestAction(() => { if (value === 'logs') range.value = 'month'; view.value = value; search.value = ''; dateQuery.value = range.value === 'month' ? month.value : ''; departmentFilter.value = ''; personFilter.value = ''; stateFilter.value = state; selectedReportKey.value = ''; });
}
function selectPersonalState(state) {
  if (view.value !== 'mine') changeView('mine', state);
  else requestAction(() => { stateFilter.value = state; });
}
function selectLogTab(id) {
  if (id === 'pending' || id === 'feedback') selectPersonalState(id);
  else changeView(id);
}
function moveLogTabFocus(event) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  const tabs = [...event.currentTarget.querySelectorAll('[role="tab"]')];
  const index = tabs.indexOf(event.target.closest('[role="tab"]'));
  if (index < 0) return;
  event.preventDefault();
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
  tabs[next]?.focus({ preventScroll: true });
  tabs[next]?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}
function refresh() {
  requestAction(() => {
    if (view.value === 'logs') { void loadOwn(); void loadInbox(); void loadVisibleLogs(); }
    else if (view.value === 'inbox') { void loadInbox(); void reviewPane.value?.refresh?.(); }
    else if (view.value === 'team') { void loadTeam(); }
    else void loadOwn();
  });
}
function openLog(row, event) {
  requestAction(() => {
    returnFocus = event?.currentTarget?.tagName === 'TR' ? event.currentTarget.querySelector('button') : event?.currentTarget || document.activeElement;
    workLogTarget.value = { employeeUserId: row.employeeUserId, employeeName: row.employeeName, workDate: row.workDate };
  });
}
function closeLog() { workLogTarget.value = null; nextTick(() => returnFocus?.isConnected && returnFocus.focus({ preventScroll: true })); }
function logChanged() { void loadOwn(); void loadInbox(); visibleDataKey.value = ''; if (view.value === 'logs') void loadVisibleLogs(); teamDataKey.value = ''; if (needsTeamData.value && canReviewTeam.value) void loadTeam(); void reviewPane.value?.refresh?.(); }
function reportChanged(change) { const row = reportItems.value.find(item => item.key === change.key); if (row) Object.assign(row, change); }
function commentsRead() { void loadOwn(); void loadInbox(); visibleDataKey.value = ''; if (view.value === 'logs') void loadVisibleLogs(); teamDataKey.value = ''; if (needsTeamData.value && canReviewTeam.value) void loadTeam(); }
function selectReport(row) { requestAction(() => { selectedReportKey.value = row.key; }); }
function closeReport() { requestAction(() => { selectedReportKey.value = ''; }); }
function changeInboxFilter(value) { requestAction(() => { inboxFilter.value = value; }); }
function inspectPerson(person, state = 'all') { personFilter.value = person.userId; stateFilter.value = state; }
function beforeUnload(event) { if (hasPendingChanges() || isBusy()) { event.preventDefault(); event.returnValue = ''; } }
function sessionChanged(event) {
  visibleSerial++; visibleItems.value = []; visibleDataKey.value = '';
  directorySerial++; ownSerial++; teamSerial++; inboxSerial++;
  employees.value = []; ownItems.value = []; ownLoaded.value = false; reportItems.value = []; teamItems.value = []; teamPeople.value = [];
  canReviewTeam.value = false; workLogTarget.value = null; selectedReportKey.value = '';
  session.value = event?.detail?.session ?? loadLoginSession() ?? {};
}
watch(readOnly, value => { if (value) { view.value = 'logs'; stateFilter.value = 'all'; selectedReportKey.value = ''; workLogTarget.value = null; } }, { immediate: true });
watch([canUseWorkLogs, currentUserId, readOnly], ([allowed]) => { if (allowed) void loadDirectory(); }, { immediate: true });
watch(canUseWorkLogs, allowed => {
  if (allowed) return;
  visibleSerial++; visibleItems.value = []; visibleDataKey.value = '';
  directorySerial++; ownSerial++; teamSerial++; inboxSerial++;
  employees.value = []; ownItems.value = []; ownLoaded.value = false; reportItems.value = []; teamItems.value = []; teamPeople.value = [];
  canReviewTeam.value = false; selectedReportKey.value = ''; workLogTarget.value = null;
});
watch(range, value => { dateQuery.value = value === 'month' ? month.value : ''; });
watch([requestKey, canUseWorkLogs, directoryLoading], loadOwn, { immediate: true });
watch([visibleRequestKey, view, directoryLoading, canUseWorkLogs], () => {
  if (visibleDataKey.value !== visibleRequestKey.value) { visibleSerial++; visibleItems.value = []; visibleDataKey.value = ''; }
  if (view.value === 'logs' && visibleDataKey.value !== visibleRequestKey.value) void loadVisibleLogs();
});
watch([requestKey, canUseWorkLogs], loadInbox, { immediate: true });
watch([requestKey, canReviewTeam, needsTeamData], ([key, allowed, needed]) => {
  if (!allowed) { teamSerial++; teamItems.value = []; teamPeople.value = []; teamDataKey.value = ''; teamLoading.value = false; return; }
  if (teamDataKey.value !== key) { teamItems.value = []; teamPeople.value = []; }
  if (needed && teamDataKey.value !== key) void loadTeam();
});
watch(canReviewTeam, allowed => { if (!allowed && view.value === 'team') { view.value = 'mine'; stateFilter.value = 'pending'; } });
watch(today, () => { void loadOwn(); teamDataKey.value = ''; if (needsTeamData.value && canReviewTeam.value) void loadTeam(); });
const dayTimer = window.setInterval(() => { today.value = beijingDay(); }, 60000);
window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, sessionChanged);
window.addEventListener('crm-work-log-comments-read', commentsRead);
window.addEventListener('beforeunload', beforeUnload);
onBeforeUnmount(() => { directorySerial++; ownSerial++; teamSerial++; inboxSerial++; visibleSerial++; clearInterval(dayTimer); window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, sessionChanged); window.removeEventListener('crm-work-log-comments-read', commentsRead); window.removeEventListener('beforeunload', beforeUnload); });
defineExpose({ hasPendingChanges, isBusy });
</script>

<template>
  <div class="wl-workbench" data-testid="crm.work-log.page">
    <div v-if="!canUseWorkLogs" class="wl-empty">当前账号无权使用工作日志</div>
    <section v-else class="wl-panel" aria-label="工作日志">
      <Teleport :to="navigationTarget || 'body'" :disabled="!navigationTarget">
      <header class="wl-navigation" :class="{ 'border-t border-slate-100 bg-white px-3 py-2 sm:px-4': navigationTarget }">
        <div class="wl-tabs" role="tablist" aria-label="工作日志视图" @keydown="moveLogTabFocus">
          <button v-for="tab in logTabs" :id="`crm-log-view-${tab.id}`" :key="tab.id" type="button" role="tab"
            class="inline-flex h-8 shrink-0 items-center gap-2 rounded-md px-3 text-sm font-medium transition-colors"
            :class="activeLogTab === tab.id ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'"
            :aria-selected="activeLogTab === tab.id" aria-controls="crm-log-view-panel" :tabindex="activeLogTab === tab.id ? 0 : -1"
            :title="tab.title" @click="selectLogTab(tab.id)">
            <span>{{ tab.label }}</span><strong v-if="tab.count !== undefined" class="wl-tab-count">{{ tab.count }}</strong>
          </button>
        </div>
        <button type="button" class="wl-rules-trigger" :aria-expanded="rulesOpen" @click="rulesOpen = !rulesOpen">催交规则</button>
      </header>
      </Teleport>
      <div v-if="rulesOpen" class="wl-rules" role="region" aria-label="催交规则">
        <strong>提醒流程</strong><span>当天提醒本人</span><ChevronRight :size="14" /><span>次日再次提醒</span><ChevronRight :size="14" /><span>第三天告知部门组长</span><ChevronRight :size="14" /><span>第四天告知大区经理</span><small>按个人排班，休息日及不考勤、无考勤人员自愿提交，不生成未提交待办，不参与催交。自动通知待启用；按人汇总，补交后停止催交。</small>
      </div>
      <div id="crm-log-view-panel" class="wl-content wl-surface" role="tabpanel" :aria-labelledby="`crm-log-view-${activeLogTab}`">
      <p v-if="directoryError" role="alert" class="wl-error">{{ directoryError }}<button class="wl-link" type="button" @click="loadDirectory">重试</button></p>

      <template v-if="view === 'mine'">
        <div class="wl-mine-layout">
          <section class="wl-surface wl-list-surface">
            <p v-if="ownError" role="alert" class="wl-error">{{ ownError }}<button type="button" class="wl-link" @click="loadOwn">重试</button></p>
            <p v-else-if="ownLoading || directoryLoading" role="status" class="wl-empty"><LoaderCircle class="animate-spin" :size="18" />正在读取日志…</p>
            <CrmWorkLogRows v-else :rows="pendingRows" :today="today" :people-columns="stateFilter !== 'pending'" label="个人日志待办" :empty-text="stateFilter === 'feedback' && !commentUnreadAvailable ? '暂无上报回复，评论未读统计暂不可用' : '当前范围没有这类待办'" @open="openLog">
              <template #filter-date><CrmWorkLogDateColumnFilter v-model="dateQuery" :periods="months" /></template>
              <template #footer><button class="wl-link" type="button" @click="range = range === 'month' ? 'recent' : 'month'">{{ range === 'month' ? '查看近 3 个月待办' : '仅看本月' }}</button></template>
            </CrmWorkLogRows>
          </section>
        </div>
      </template>

      <template v-else-if="view === 'logs'">
        <section class="wl-surface wl-list-surface">
          <p v-if="activeError" role="alert" class="wl-error">{{ activeError }}<button type="button" class="wl-link" @click="refresh">重试</button></p>
          <p v-else-if="activeLoading" role="status" class="wl-empty">正在读取日志列表…</p>
          <CrmWorkLogRows v-else :rows="visibleRows" :today="today" :read-only="readOnly" people-columns label="日志列表" empty-text="当前筛选范围没有可查看的日志" @open="openLog">
            <template #filter-date><CrmWorkLogDateColumnFilter v-model="dateQuery" :periods="logPeriods" /></template>
            <template #filter-person><CrmInlineSearchFilter v-model="personFilter" :options="logEmployeeOptions" label="日志人员" :match-option="(query, option) => matchesEmployeeSearch(query, option)" /></template>
            <template #filter-department><CrmInlineSearchFilter v-model="departmentFilter" :options="logDepartmentOptions" label="日志部门" /></template>
            <template #filter-state><CrmInlineSearchFilter v-model="stateFilter" :options="stateOptions" label="日志状态" /></template>
          </CrmWorkLogRows>
        </section>
      </template>

      <template v-else-if="view === 'inbox'">
          <section class="wl-surface wl-list-surface">
            <p v-if="inboxError" role="alert" class="wl-error">{{ inboxError }}<button type="button" class="wl-link" @click="loadInbox">重试</button></p>
            <p v-else-if="inboxLoading" role="status" class="wl-empty">正在读取上报日志…</p>
            <CrmWorkLogRows v-else :rows="inboxRows" :today="today" people-columns report-status label="上报日志列表" empty-text="当前范围没有这类上报日志" @open="selectReport">
              <template #filter-date><CrmWorkLogDateColumnFilter v-model="dateQuery" :periods="months" /></template>
              <template #filter-person><CrmInlineSearchFilter v-model="personFilter" :options="reportEmployeeOptions" label="上报人员" :match-option="(query, option) => matchesEmployeeSearch(query, option)" /></template>
              <template #filter-department><CrmInlineSearchFilter v-model="departmentFilter" :options="departmentOptions" label="上报部门" /></template>
              <template #filter-state><CrmInlineSearchFilter :model-value="inboxFilter" :options="[{ value: 'unread', label: '待我审阅' }, { value: 'read', label: '已阅' }, { value: 'all', label: '全部上报' }]" label="上报审阅状态" @update:model-value="changeInboxFilter" /></template>
            </CrmWorkLogRows>
          </section>
      </template>

      <template v-else-if="view === 'team'">
          <div class="wl-team-totals"><span>成员<strong>{{ summaries.length }}</strong>人</span><span>应交<strong>{{ teamStats.total }}</strong>份</span><span>已交<strong class="wl-blue">{{ teamStats.submitted }}</strong>份</span><span>未交<strong class="wl-amber">{{ teamStats.pending }}</strong>份</span><span class="wl-muted wl-push">应交统计截至昨天</span></div>
          <section class="wl-surface wl-list-surface">
            <div class="wl-filters"><button v-if="personFilter" type="button" class="wl-button" @click="personFilter = ''; stateFilter = 'all'"><ArrowLeft :size="14" />全部成员</button><strong v-if="personFilter">{{ selectedTeamPerson?.name }}的日志</strong><CrmInlineSearchFilter v-else class="wl-department" v-model="departmentFilter" :options="departmentOptions" label="团队部门" /><CrmInlineSearchFilter v-if="personFilter" class="wl-state" v-model="stateFilter" :options="stateOptions" label="团队日志状态" /><label class="wl-search wl-push"><Search :size="15" /><input v-model="search" type="search" aria-label="搜索团队日志" placeholder="姓名、拼音、部门、日期" /></label></div>
            <p v-if="teamError" role="alert" class="wl-error">{{ teamError }}<button type="button" class="wl-link" @click="loadTeam">重试</button></p>
            <p v-else-if="teamLoading" role="status" class="wl-empty">正在读取团队日志…</p>
            <CrmWorkLogRows v-else-if="personFilter" :rows="filteredTeamRows" :today="today" label="团队人员日志" @open="openLog" />
            <div v-else class="wl-team-table-scroll" tabindex="0" aria-label="团队填写概况，可横向滚动">
              <table class="wl-team-table" aria-label="团队填写概况"><thead><tr><th scope="col">序号</th><th scope="col">业务员</th><th scope="col">部门</th><th scope="col">应交</th><th scope="col">已交</th><th scope="col">未交</th><th scope="col">最长未交</th><th scope="col">提交率</th><th scope="col">操作</th></tr></thead><tbody>
                <tr v-for="(person, index) in summaries" :key="person.userId" @click="inspectPerson(person)"><td>{{ index + 1 }}</td><td><strong>{{ person.name }}</strong></td><td>{{ departmentLabel(person) }}</td><td>{{ person.total }}</td><td class="wl-blue">{{ person.submitted }}</td><td><button type="button" class="wl-link wl-amber" :aria-label="`查看${person.name}未交日志`" @click.stop="inspectPerson(person, 'pending')">{{ person.pending }}</button></td><td :class="{ 'wl-amber': person.longest }">{{ person.longest ? `${person.longest} 天` : '—' }}</td><td><div class="wl-progress"><span :style="{ width: `${person.completion || 0}%` }" /></div>{{ person.completion === null ? '—' : `${person.completion}%` }}</td><td><button type="button" class="wl-link" :aria-label="`查看${person.name}日志明细`" @click.stop="inspectPerson(person)">查看</button></td></tr>
                <tr v-if="!summaries.length"><td colspan="9" class="wl-empty-cell">暂无符合条件的成员</td></tr>
              </tbody></table>
            </div>
          </section>
      </template>

      </div>
    </section>
    <PlatformDetailDrawer :open="Boolean(selectedReport)" labelled-by="work-log-report-title" :suspended="Boolean(workLogTarget) || confirmOpen" @close="closeReport">
      <header class="wl-report-heading"><h2 id="work-log-report-title">上报日志审阅</h2><button type="button" aria-label="关闭上报日志审阅" :disabled="isBusy()" @click="closeReport"><X :size="18" /></button></header>
      <CrmWorkLogReviewPane v-if="selectedReport" ref="reviewPane" class="wl-report-detail" :row="selectedReport" :current-user-id="currentUserId" :has-next="Boolean(nextReport)" @open-log="openLog" @changed="reportChanged" @next="nextReport && selectReport(nextReport)" />
    </PlatformDetailDrawer>
    <CrmWorkLogDrawer ref="workLogDrawerRef" :open="Boolean(workLogTarget)" :employee-user-id="workLogTarget?.employeeUserId || ''" :employee-name="workLogTarget?.employeeName || ''" :work-date="workLogTarget?.workDate || ''" :employee-options="employees" :current-user-id="currentUserId" :auto-read-reports="false" @close="closeLog" @saved="logChanged" @deleted="logChanged" @status-change="logChanged" />
    <PlatformUnsavedChangesDialog :open="confirmOpen" @cancel="confirmOpen = false; pendingAction = null" @confirm="confirmLeave" />
  </div>
</template>

<style scoped>
.wl-workbench { --wl-gap:12px; display:flex; height:100%; min-height:0; flex-direction:column; gap:var(--wl-gap); overflow:hidden; color:var(--mj-text,#0f172a); font-size:13px; }
.wl-panel { display:flex; flex-direction:column; flex:1; min-width:0; min-height:0; gap:var(--wl-gap); }
.wl-content { display:flex; flex-direction:column; flex:1; min-height:0; }
.wl-navigation { display:flex; align-items:center; gap:var(--wl-gap,12px); flex-shrink:0; min-width:0; }
.wl-tabs { display:flex; align-items:center; gap:8px; min-width:0; overflow-x:auto; scrollbar-width:thin; white-space:nowrap; }
.wl-tabs > button:focus-visible { outline-offset:-2px; }
.wl-tab-count { font-size:12px; font-weight:inherit; font-variant-numeric:tabular-nums; }
.wl-rules-trigger { flex-shrink:0; margin-left:auto; padding:6px 2px; font-size:12px; color:var(--mj-muted,#64748b); white-space:nowrap; }
.wl-rules-trigger:hover { color:var(--mj-primary,#2563eb); }
.wl-button { display:inline-flex; align-items:center; justify-content:center; gap:6px; min-height:32px; flex-shrink:0; padding:0 10px; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; color:var(--mj-text-secondary,#475569); background:white; font-size:12px; white-space:nowrap; }
.wl-button:hover:not(:disabled) { background:var(--mj-surface-soft,#f8fafc); }
.wl-mine-layout { display:flex; flex-direction:column; flex:1; min-width:0; min-height:0; }
.wl-surface { background:white; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; overflow:hidden; min-width:0; }.wl-list-surface { display:flex; flex-direction:column; flex:1; min-height:0; }
.wl-panel .wl-list-surface { border:0; border-radius:0; }
.wl-filters { display:flex; align-items:center; flex-wrap:wrap; gap:8px; padding:10px 12px; border-bottom:1px solid var(--mj-border,#e2e8f0); flex-shrink:0; }.wl-person { width:180px; }.wl-state { width:132px; }.wl-department { width:164px; }.wl-push { margin-left:auto; }
.wl-link { color:var(--mj-primary,#2563eb); font-size:12px; padding:4px 2px; }.wl-link:hover { text-decoration:underline; }.wl-muted { color:var(--mj-muted,#64748b); font-size:12px; }.wl-amber { color:var(--mj-warning,#b45309); }.wl-blue { color:var(--mj-primary,#2563eb); }
.wl-error { padding:12px 14px; color:var(--mj-danger,#dc2626); font-size:13px; }.wl-error button { margin-left:8px; }.wl-empty { display:flex; align-items:center; justify-content:center; gap:8px; min-height:130px; flex:1; padding:20px; font-size:13px; color:var(--mj-muted,#64748b); }
.wl-segment { display:flex; align-items:center; gap:4px; padding:10px; }.wl-segment button { height:30px; display:flex; align-items:center; gap:6px; padding:0 10px; border-radius:5px; color:var(--mj-text-secondary,#475569); font-size:12px; }.wl-segment button.active { background:var(--mj-primary-soft,#eff6ff); color:var(--mj-primary,#2563eb); }.wl-segment button:hover { background:var(--mj-surface-soft,#f8fafc); }
.wl-search { display:flex; align-items:center; gap:8px; height:32px; width:210px; border:1px solid var(--mj-border,#e2e8f0); border-radius:6px; padding:0 9px; color:var(--mj-muted,#64748b); background:white; }.wl-search input { width:100%; min-width:0; outline:none; font-size:12px; color:var(--mj-text,#0f172a); }.wl-search:focus-within { outline:2px solid var(--mj-primary-soft,#eff6ff); border-color:var(--mj-primary,#2563eb); }
.wl-team-toolbar { display:flex; align-items:center; justify-content:space-between; padding:8px 12px; }.wl-team-toolbar .wl-segment { padding:0; }.wl-team-totals { display:flex; align-items:center; flex-wrap:wrap; gap:24px; padding:14px 16px; background:white; border-bottom:1px solid var(--mj-border,#e2e8f0); }.wl-team-totals strong { margin:0 7px; font-size:21px; font-weight:600; font-variant-numeric:tabular-nums; }
.wl-team-table-scroll { min-height:0; flex:1; overflow:auto; }.wl-team-table { width:100%; min-width:850px; border-collapse:collapse; font-size:13px; }.wl-team-table th { position:sticky; top:0; height:40px; background:var(--mj-surface-soft,#f8fafc); color:var(--mj-muted,#64748b); font-size:12px; font-weight:500; }.wl-team-table th,.wl-team-table td { padding:10px; text-align:center; border-bottom:1px solid var(--mj-border,#e2e8f0); }.wl-team-table td { height:52px; }.wl-team-table tbody tr { cursor:pointer; }.wl-team-table tbody tr:hover { background:var(--mj-primary-soft,#eff6ff); }.wl-empty-cell { height:160px!important; color:var(--mj-muted,#64748b); }.wl-progress { display:inline-block; vertical-align:middle; overflow:hidden; width:48px; height:5px; margin-right:8px; border-radius:3px; background:var(--mj-border,#e2e8f0); }.wl-progress span { display:block; height:100%; background:var(--mj-primary,#2563eb); }
.wl-rules { display:flex; align-items:center; flex-wrap:wrap; gap:10px; padding:12px; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; background:white; font-size:12px; flex-shrink:0; }.wl-rules small { width:100%; color:var(--mj-muted,#64748b); font-size:12px; }
button:disabled { opacity:.45; cursor:not-allowed; }button:focus-visible { outline:2px solid var(--mj-primary,#2563eb); outline-offset:2px; }
.wl-report-heading { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:16px; flex-shrink:0; border-bottom:1px solid var(--mj-border,#e2e8f0); background:white; color:var(--mj-text,#0f172a); }
.wl-report-heading h2 { font-size:16px; font-weight:600; }.wl-report-heading button { display:flex; align-items:center; justify-content:center; width:32px; height:32px; border-radius:50%; }.wl-report-heading button:hover { background:var(--mj-surface-soft,#f8fafc); }
.wl-report-detail { flex:1; min-height:0; border:0; border-radius:0; }
</style>
