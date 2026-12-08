<script setup>
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { Maximize, Minimize, RefreshCw } from '@lucide/vue';
import { LOGIN_SESSION_CHANGE_EVENT, loadLoginSession } from '@/session';
import PlatformDetailDrawer from '@platform-ui/PlatformDetailDrawer.vue';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import { apiGet } from '@/api';
import { loadCrmEmployeeDirectory, loadCustomerCompletionQueue, loadHomeContractReviews, loadProcurementAnnouncements, loadWorkLogMonthSummary, loadWorkLogReviewQueue } from './crm-api_web.js';
import { beijingDay, dailyRows, isSubmitted, monthWindow, normalizeLog } from './worklog-workbench_web.js';
import { completionDueLabel } from './customer-completion_web.js';
import { HOME_TASK_TYPES, homeLogMessages, homeTaskCreatedTime, pendingHomeLogs, reviewableHomeContracts } from './crm-home_web.js';

const WorkLogDrawer = defineAsyncComponent(() => import('./CrmWorkLogDrawer_web.vue'));
const ReviewPane = defineAsyncComponent(() => import('./CrmWorkLogReviewPane_web.vue'));
const QualityReview = defineAsyncComponent(() => import('./CrmWorkbenchLogQuality_web.vue'));
const BusinessDrawer = defineAsyncComponent(() => import('./CrmOpportunityFunnel_web.vue'));
const PersonalWorkbench = defineAsyncComponent(() => import('./CrmWorkbenchPersonal_web.vue'));
const WorkbenchApprovals = defineAsyncComponent(() => import('./CrmWorkbenchApprovals_web.vue'));
const WorkbenchContracts = defineAsyncComponent(() => import('./CrmWorkbenchContracts_web.vue'));
const WorkbenchCustomerRelations = defineAsyncComponent(() => import('./CrmWorkbenchCustomerRelations_web.vue'));
const WorkbenchActivities = defineAsyncComponent(() => import('./CrmWorkbenchActivities_web.vue'));
const WorkbenchBorrowing = defineAsyncComponent(() => import('./CrmWorkbenchBorrowing_web.vue'));
const props = defineProps({ crmPermission: { type: Object, default: () => ({}) } });
const emit = defineEmits(['navigate']);
const session = ref(loadLoginSession() || {}), today = ref(beijingDay());
const currentUserId = computed(() => String(session.value.userId || ''));
const period = computed(() => monthWindow(today.value.slice(0, 7))[0]);
const canUse = computed(() => {
  const permission = { ...session.value, ...props.crmPermission };
  return !permission.attendanceOnly && !permission.opportunityReadOnly && !permission.solutionOnly
    && (permission.canManageCrm || ['user', 'admin'].includes(permission.permission || permission.crmPermission));
});
const pageSize = 10;
const managementTypes = [
  { id: 'management:approvals', label: '审批管理' },
  { id: 'management:contracts', label: '合同管理' },
  { id: 'management:customer-relations', label: '客户往来' },
  { id: 'management:borrowing', label: '借用管理' },
  { id: 'management:activities', label: '活动管理' },
  { id: 'management:reimbursement', label: '我要报销' },
  { id: 'management:complaints', label: '我要吐槽' },
];
const selectedGroup = ref('todo'), selected = ref('all'), visibleCount = ref(pageSize);
const initialParams = new URLSearchParams(window.location.search);
const initialFilter = initialParams.get('crmHomeFilter');
const initialType = HOME_TASK_TYPES.find(item => item.id === initialFilter);
const initialManagement = managementTypes.find(item => item.id === initialFilter);
if (initialType) { selected.value = initialType.id; selectedGroup.value = initialType.group; }
else if (initialManagement) { selected.value = initialManagement.id; selectedGroup.value = 'management'; }
else if (['todo', 'approval', 'messages'].includes(initialParams.get('crmHomeGroup'))) selectedGroup.value = initialParams.get('crmHomeGroup');
const currentManagement = computed(() => managementTypes.find(item => item.id === selected.value));
const showContracts = computed(() => selected.value === 'management:contracts');
const isTodoOverview = computed(() => selectedGroup.value === 'todo' && selected.value === 'all');
const showApprovalList = computed(() => selectedGroup.value === 'approval' || selected.value === 'management:approvals');
const approvalRefreshKey = ref(0), approvalOpen = ref(false);
const cardSizes = [{ id: 'compact', label: '紧凑' }, { id: 'standard', label: '标准' }, { id: 'large', label: '宽松' }];
const todoSize = ref('compact'), todoAdaptive = ref(true);
const personalLayout = ref({ size: 'compact', adaptive: true });
const fullscreen = ref('');
let fullscreenOwner = null;
let fullscreenFocus = null, fullscreenScroll = [], restoreFullscreenFrame = 0;
const splitGap = 12;
const minimumWorkWidth = 440;
const minimumDashboardWidth = 420;
const paneRatio = ref(0.5);
const splitWidth = ref(0);
const panes = ref(null);
const dragStart = ref(null);
let splitObserver;
const splitAvailable = computed(() => Math.max(0, splitWidth.value - splitGap));
const compactSplit = computed(() => splitAvailable.value < minimumWorkWidth + minimumDashboardWidth);
const maximumWorkWidth = computed(() => splitAvailable.value - minimumDashboardWidth);
const paneWidth = computed(() => Math.max(minimumWorkWidth,
  Math.min(maximumWorkWidth.value, splitAvailable.value * paneRatio.value)));
const names = ['own', 'reviews', 'reports', 'completion', 'procurement', 'approval', 'borrowing'];
const sources = reactive(Object.fromEntries(names.map(name => [name, { data: null, loading: false, error: '', moreLoading: false, moreError: '', requestKey: '', dataKey: '' }])));
const sequence = Object.fromEntries(names.map(name => [name, 0]));
let alive = true, returnFocus = null, lastRefreshAt = 0;
let listSequence = 0;
const loadingMore = ref(false);
const focusRefreshInterval = 60_000;
const showLoading = name => sources[name].loading && (!sources[name].data || sources[name].requestKey !== sources[name].dataKey);
const employees = ref([]), actionError = ref(''), opening = ref(false);
const logTarget = ref(null), logRef = ref(null);
const reviewTarget = ref(null), reviewRef = ref(null), reviewConfirm = ref(false);
const reviewPhotoOpen = ref(false);
const qualityTarget = ref(null), qualityBusy = ref(false);
const reviewForApproval = computed(() => reviewTarget.value?.mode === 'approval');
const reviewTitle = computed(() => reviewForApproval.value
  ? ['日志审核', reviewTarget.value.employeeName, reviewTarget.value.workDate].filter(Boolean).join(' · ')
  : '上报日志');
const businessTarget = ref(null), businessRef = ref(null);
const contractsRef = ref(null), contractOpen = ref(false);
const managementDirty = ref(false), managementBusy = ref(false), managementTransition = ref(null);
watch([currentUserId, canUse], () => { contractOpen.value = false; });
const hasPendingChanges = () => managementDirty.value || Boolean(logRef.value?.hasPendingChanges?.() || reviewRef.value?.hasPendingChanges?.() || businessRef.value?.hasPendingChanges?.() || contractsRef.value?.hasPendingChanges?.());
const isBusy = () => opening.value || managementBusy.value || qualityBusy.value || Boolean(logRef.value?.isBusy?.() || reviewRef.value?.isBusy?.() || businessRef.value?.isBusy?.() || contractsRef.value?.isBusy?.());
const detailOpen = computed(() => Boolean(logTarget.value || reviewTarget.value || qualityTarget.value || businessTarget.value || contractOpen.value || approvalOpen.value));
const refreshing = computed(() => names.some(name => sources[name].loading));
const pending = computed(() => pendingHomeLogs(sources.own.data?.rows || [], today.value));
const review = computed(() => sources.reviews.data?.items || []);
const messages = computed(() => homeLogMessages(sources.own.data?.items, sources.reports.data?.items));
const messageSourcesReady = computed(() => sources.own.data && sources.reports.data && !sources.own.error && !sources.reports.error);
const messageTrackingAvailable = computed(() => messageSourcesReady.value
  && sources.own.data.commentUnreadAvailable === true && sources.reports.data.commentUnreadAvailable === true);
const taskTypes = computed(() => HOME_TASK_TYPES.map(item => ({ ...item, count: item.id === 'pending' ? sources.own.data ? pending.value.length : null
  : item.id === 'review' ? sources.reviews.data ? review.value.length : null
  : item.id === 'messages' ? messageTrackingAvailable.value ? messages.value.length : null
  : sources[item.source].data?.total ?? null })));
const todoSections = [
  { kind: 'pending', source: 'own', title: '我的待完成日志', action: '填写', empty: '本月暂无待完成日志' },
  { kind: 'review', source: 'reviews', title: '待我审核的日志', action: '审核', empty: '暂无待我审核的日志' },
  { kind: 'completion', source: 'completion', title: '客户待完善', action: '办理', empty: '暂无客户待完善事项' },
  { kind: 'procurement', source: 'procurement', title: '招采待处理', action: '办理', empty: '暂无招采待处理事项' },
];
const todoGroups = [todoSections.slice(0, 2), ...todoSections.slice(2).map(section => [section])];
const todoRows = computed(() => Object.fromEntries(todoSections.map(({ kind }) => [kind, typeRows(kind)])));
const todoCount = computed(() => {
  const counts = todoSections.map(({ kind }) => taskTypes.value.find(item => item.id === kind).count);
  return counts.every(count => count !== null) ? counts.reduce((sum, count) => sum + count, 0) : null;
});
const categories = computed(() => [
  { id: 'todo', label: '待我处理' },
  { id: 'approval', label: '待我审批' },
  { id: 'messages', label: '我的消息' },
].map(group => {
  const types = taskTypes.value.filter(item => item.group === group.id);
  return { ...group, count: types.every(item => item.count !== null) ? types.reduce((sum, item) => sum + item.count, 0) : null,
    loading: types.some(item => showLoading(item.source)) || (group.id === 'messages' && showLoading('reports')) };
}));
const currentGroup = computed(() => categories.value.find(item => item.id === (showApprovalList.value ? 'approval' : selectedGroup.value)) || categories.value[0]);
const visibleTypes = computed(() => taskTypes.value.filter(item => item.group === currentGroup.value.id));
const activeTypes = computed(() => selected.value === 'all' || showApprovalList.value && currentManagement.value
  ? visibleTypes.value : visibleTypes.value.filter(item => item.id === selected.value));
const activeNames = computed(() => [...new Set(activeTypes.value.flatMap(item => item.id === 'messages' ? ['own', 'reports'] : [item.source]))]);
const activeError = computed(() => activeNames.value.map(name => sources[name].error).filter(Boolean).join('；'));
const activeLoading = computed(() => activeNames.value.some(showLoading));
const activeRefreshing = computed(() => activeNames.value.some(name => sources[name].loading));
const moreError = computed(() => activeNames.value.map(name => sources[name].moreError).filter(Boolean).join('；'));
function typeRows(type) {
  if (type === 'completion') return (sources.completion.data?.items || []).map(row => ({ key: row.customerId, raw: row,
    name: row.customerName, createdAt: row.createdAt,
    description: `${row.ownerName || '待分配'} · 信息完整度 ${row.completeness?.percent ?? '—'}% → 目标 ${row.dueTargetPercent}% · 截止 ${completionDueLabel(row.dueAt)}`,
    status: row.status === 'overdue' ? '已逾期' : '待完善', overdue: row.status === 'overdue' }));
  if (type === 'procurement') return (sources.procurement.data?.items || []).map(row => ({ key: row.id, raw: row,
    name: row.name || row.procurement?.title || '招采情报', createdAt: row.createdAt,
    description: [row.procurement?.purchaser, row.procurement?.province, row.procurement?.city].filter(Boolean).join(' · '), status: '待处理' }));
  if (type === 'approval') return (sources.approval.data?.items || []).map(row => ({ key: row.id, raw: row,
    name: row.name, createdAt: row.createdAt, description: [row.owner, row.contractNo, row.customerName].filter(Boolean).join(' · '), status: '待商务审核' }));
  const rows = type === 'pending' ? pending.value : type === 'review' ? review.value : messages.value;
  return rows.map(row => ({ key: row.key, raw: row, name: type === 'review'
    ? `${row.workDate} ${row.employeeName}的工作日志` : `${row.workDate} 工作日志`,
    createdAt: type === 'review' ? row.submittedAt : row.createdAt,
    description: row.qualityReview ? '' : [row.employeeName, type === 'pending' ? '当天日志未提交'
      : type === 'review' ? row.reviewStatusLabel : [row.reportUnread && '新上报', row.currentViewerCommentUnread && '新评论',
        row.currentOwnerReplyUnread && '新回复'].filter(Boolean).join(' · ')].filter(Boolean).join(' · '),
    overdue: type === 'pending' && row.overdueDays > 0,
    status: type === 'pending' ? row.overdueDays ? `逾期 ${row.overdueDays} 天` : '今日待提交' : type === 'review' ? '待我审核' : '未读' }));
}
const list = computed(() => {
  const groups = activeTypes.value.map(type => typeRows(type.id).map(row => ({ ...row, kind: type.id, typeLabel: type.label, key: `${type.id}:${row.key}` })));
  // Interleave types so a large customer queue cannot hide logs or procurement tasks.
  const rows = [];
  for (let index = 0; index < Math.max(0, ...groups.map(group => group.length)); index++) {
    for (const group of groups) if (group[index]) rows.push(group[index]);
  }
  return rows;
});
const remoteNames = computed(() => activeNames.value.filter(name => ['completion', 'procurement'].includes(name)));
const total = computed(() => selected.value === 'all' || currentManagement.value ? currentGroup.value.count : activeTypes.value[0]?.count);
const visibleRows = computed(() => list.value.slice(0, visibleCount.value));
const hasMore = computed(() => visibleRows.value.length < list.value.length || remoteNames.value.some(name => sources[name].data?.hasMore));
async function loadSource(name, fetchData, requestKey = '', append = false) {
  const id = ++sequence[name], userId = currentUserId.value;
  const loadingKey = append ? 'moreLoading' : 'loading', errorKey = append ? 'moreError' : 'error';
  sources[name][loadingKey] = true; sources[name][errorKey] = '';
  if (!append) { sources[name].moreLoading = false; sources[name].moreError = ''; sources[name].requestKey = requestKey; }
  try {
    const data = await fetchData();
    if (alive && id === sequence[name] && userId === currentUserId.value) { sources[name].data = data; sources[name].dataKey = requestKey; return data; }
  } catch (error) {
    if (alive && id === sequence[name] && userId === currentUserId.value) {
      if (!append) sources[name].data = null;
      sources[name][errorKey] = error?.status === 404 ? '此项暂不可用，请稍后重试' : error?.message || '读取失败，请重试';
    }
  } finally { if (alive && id === sequence[name]) sources[name][loadingKey] = false; }
}
function loadOwn() {
  return loadSource('own', async () => {
    const userId = currentUserId.value, day = today.value, month = day.slice(0, 7), requestedPeriod = { ...period.value };
    const [directory, data] = await Promise.all([loadCrmEmployeeDirectory(),
      loadWorkLogMonthSummary({ ...requestedPeriod, employeeUserId: userId, includeSubmissionPolicy: true })]);
    const people = directory.items || [], person = people.find(item => String(item.userId) === userId);
    if (alive && userId === currentUserId.value) employees.value = people;
    const items = (data.items || []).map(row => normalizeLog(row, people));
    return { ...data, items, rows: dailyRows(items, person, [requestedPeriod], day,
      { [month]: data.logSubmissionRequired }, { [month]: data.nonWorkdays || [] }) };
  });
}
function loadReports() {
  return loadSource('reports', async () => {
    const data = await loadWorkLogMonthSummary({ ...period.value, reportedToMe: true });
    return { ...data, items: (data.items || []).map(row => normalizeLog(row)) };
  });
}
function loadReviews() {
  return loadSource('reviews', async () => {
    const data = await loadWorkLogReviewQueue({ ...period.value, pendingOnly: 1, qualityOnly: 1 });
    const qualityReview = data.qualityReviewAvailable === true;
    const items = (data.items || []).filter(row => row.canReview && row.needsReview
      && (qualityReview || row.reviewStatus === 'pending') && isSubmitted(row));
    return { items: items.map(row => ({ ...normalizeLog(row), qualityReview })) };
  });
}
function loadPagedSource(name, fetchPage, options) {
  const append = options?.append === true;
  const previous = options?.reset ? null : sources[name].data;
  const firstPage = append ? (previous?.loadedPages || 1) + 1 : 1;
  const lastPage = append ? firstPage : previous?.loadedPages || 1;
  return loadSource(name, async () => {
    const rows = append ? [...(previous?.items || [])] : [];
    let result, loadedPages = firstPage;
    // Refresh the loaded range together, so rows do not disappear while refreshing.
    for (let page = firstPage; page <= lastPage; page++) {
      result = await fetchPage(page);
      if (!Array.isArray(result?.items) || !Number.isFinite(Number(result.total)) || Number(result.total) < 0
        || (!result.items.length && Number(result.total) > (page - 1) * pageSize)) throw new Error('事项清单读取不完整，请重试');
      rows.push(...result.items); loadedPages = page;
      if (page * pageSize >= Number(result.total)) break;
    }
    const items = [...new Map(rows.map(row => [name === 'completion' ? row.customerId : row.id, row])).values()];
    return { ...result, items, loadedPages, hasMore: loadedPages * pageSize < Number(result.total) };
  }, '', append);
}
function loadCompletion(options) {
  return loadPagedSource('completion', page => loadCustomerCompletionQueue({ page, pageSize }), options);
}
function loadProcurement(options) {
  return loadPagedSource('procurement', page => loadProcurementAnnouncements({ myPending: 1, processStatus: '招采情报池',
    offset: (page - 1) * pageSize, limit: pageSize }), options);
}
function loadApprovals() {
  return loadSource('approval', async () => {
    const actorId = currentUserId.value;
    try {
      const result = await apiGet('/api/crm/workbench-approvals', { summary: 1 });
      if (String(result?.actorId ?? '') !== actorId) throw new Error('审批数量与当前登录身份不匹配');
      if (!Number.isInteger(result.pendingCount) || result.pendingCount < 0) throw new Error('审批数量读取失败');
      return { total: result.pendingCount };
    } catch (cause) {
      if (cause?.status !== 404) throw cause;
      const items = reviewableHomeContracts(await loadHomeContractReviews());
      return { items, total: items.length };
    }
  });
}
function approvalsChanged() {
  void loadApprovals();
  void loadBorrowingSummary();
}
async function refresh() {
  if (!canUse.value || !currentUserId.value || detailOpen.value || isBusy() || refreshing.value) return;
  cancelLoadMore();
  lastRefreshAt = Date.now();
  await Promise.allSettled([loadOwn(), loadReviews(), loadReports(), loadCompletion(), loadProcurement(), loadApprovals(), loadBorrowingSummary()]);
}
function loadBorrowingSummary() {
  return loadSource('borrowing', async () => {
    try {
      return await apiGet('/api/crm/workbench-borrowing/summary');
    } catch (error) {
      if (error?.status === 404) return null;
      throw error;
    }
  });
}
const borrowingReminders = computed(() => sources.borrowing.data?.reminderCount || 0);
function cancelLoadMore() {
  listSequence++; loadingMore.value = false;
  for (const name of names) {
    if (sources[name].moreLoading) { sequence[name]++; sources[name].moreLoading = false; }
    sources[name].moreError = '';
  }
}
function selectCategory(id, group = selectedGroup.value, confirmed = false) {
  if (detailOpen.value || isBusy()) return;
  if (selected.value === id && selectedGroup.value === group) return;
  if (!confirmed && hasPendingChanges()) {
    managementTransition.value = { id, group };
    return;
  }
  cancelLoadMore();
  actionError.value = '';
  selected.value = id; selectedGroup.value = group; visibleCount.value = pageSize;
  const url = new URL(window.location.href); url.searchParams.set('crmHomeFilter', id); url.searchParams.set('crmHomeGroup', group); window.history.replaceState(window.history.state, '', url);
  if (id === 'completion') void loadCompletion({ reset: true });
  if (id === 'procurement') void loadProcurement({ reset: true });
}
function confirmManagementTransition() {
  const transition = managementTransition.value;
  managementTransition.value = null;
  managementDirty.value = false;
  if (transition) selectCategory(transition.id, transition.group, true);
}
function selectGroup(id) { selectCategory('all', id); }
function selectManagement(id) { selectCategory(id, 'management'); }
function selectFeedType(id) {
  selectCategory(id, currentGroup.value.id);
}
function reloadTodo(name, append = false) {
  if (detailOpen.value || isBusy() || sources[name].loading || sources[name].moreLoading) return;
  if (append && !sources[name].data?.hasMore) return;
  if (name === 'own') return loadOwn();
  if (name === 'reviews') return loadReviews();
  return (name === 'completion' ? loadCompletion : loadProcurement)(append ? { append: true } : { reset: true });
}
function setTodoLayout(size, adaptive) {
  todoSize.value = size;
  todoAdaptive.value = adaptive;
  if (!currentUserId.value) return;
  try { localStorage.setItem(`crm-workbench-todos-layout:${currentUserId.value}`, JSON.stringify({ size, adaptive })); }
  catch { /* Keep the layout for the current visit if storage is unavailable. */ }
}
function restoreTodoLayout(userId) {
  let layout = null;
  try { if (userId) layout = JSON.parse(localStorage.getItem(`crm-workbench-todos-layout:${userId}`)); }
  catch { /* Ignore a missing or invalid preference. */ }
  todoSize.value = cardSizes.some(item => item.id === layout?.size) ? layout.size : 'compact';
  todoAdaptive.value = layout?.adaptive !== false;
}
watch(currentUserId, restoreTodoLayout, { immediate: true });
function setPaneWidth(width) {
  if (compactSplit.value) return;
  paneRatio.value = Math.max(minimumWorkWidth, Math.min(maximumWorkWidth.value, width)) / splitAvailable.value;
}
function resetDivider() { paneRatio.value = 0.5; }
watch([panes, currentUserId], ([element]) => {
  splitObserver?.disconnect();
  resetDivider();
  splitWidth.value = element?.clientWidth || 0;
  if (!element) return;
  splitObserver = new ResizeObserver(() => { splitWidth.value = element.clientWidth; });
  splitObserver.observe(element);
}, { flush: 'post' });
function moveDivider(event) {
  const start = dragStart.value;
  if (start?.pointerId !== event.pointerId) return;
  setPaneWidth(start.width + event.clientX - start.x);
}
function startDivider(event) {
  if (event.button !== 0 || !event.isPrimary || compactSplit.value) return;
  dragStart.value = { pointerId: event.pointerId, width: paneWidth.value, x: event.clientX, ratio: paneRatio.value, handle: event.currentTarget };
  event.currentTarget.focus({ preventScroll: true });
  event.currentTarget.setPointerCapture(event.pointerId);
  event.preventDefault();
}
function endDivider(cancelled = false) {
  const start = dragStart.value;
  if (!start) return;
  dragStart.value = null;
  if (cancelled) paneRatio.value = start.ratio;
  if (start.handle.hasPointerCapture(start.pointerId)) start.handle.releasePointerCapture(start.pointerId);
}
function finishDivider(event) {
  if (dragStart.value?.pointerId === event.pointerId) endDivider(event.type === 'pointercancel');
}
function dividerKey(event) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End', 'Enter'].includes(event.key)) return;
  event.preventDefault();
  if (event.key === 'Enter') resetDivider();
  else if (event.key === 'Home' || event.key === 'End') setPaneWidth(event.key === 'Home' ? minimumWorkWidth : maximumWorkWidth.value);
  else setPaneWidth(paneWidth.value + (event.key === 'ArrowRight' ? 1 : -1) * (event.shiftKey ? 64 : 16));
}
function closeFullscreen(restore = true) {
  if (fullscreenOwner && document.fullscreenElement === document.documentElement) void document.exitFullscreen().catch(() => {});
  fullscreenOwner = null;
  fullscreen.value = '';
  if (!restore) return;
  restoreFullscreenFrame = requestAnimationFrame(() => {
    restoreFullscreenFrame = requestAnimationFrame(() => {
      for (const [node, top, left] of fullscreenScroll) {
        if (node.isConnected) { node.scrollTop = top; node.scrollLeft = left; }
      }
      fullscreenFocus?.focus({ preventScroll: true });
      fullscreenScroll = [];
      fullscreenFocus = null;
    });
  });
}
function toggleFullscreen(side, event) {
  if (detailOpen.value || isBusy()) return;
  if (fullscreen.value) { closeFullscreen(); return; }
  endDivider();
  cancelAnimationFrame(restoreFullscreenFrame);
  fullscreenFocus = event.currentTarget;
  fullscreenScroll = [panes.value, ...panes.value.querySelectorAll('*')]
    .filter(node => node.scrollTop || node.scrollLeft || node.scrollHeight > node.clientHeight + 1 || node.scrollWidth > node.clientWidth + 1)
    .map(node => [node, node.scrollTop, node.scrollLeft]);
  fullscreen.value = side;
  if (!document.fullscreenEnabled || document.fullscreenElement) return;
  const request = document.documentElement.requestFullscreen();
  fullscreenOwner = request;
  request.then(() => {
    if (!fullscreen.value && document.fullscreenElement === document.documentElement) void document.exitFullscreen().catch(() => {});
  }).catch(() => { if (fullscreenOwner === request) fullscreenOwner = null; });
}
function fullscreenChanged() {
  if (fullscreenOwner && !document.fullscreenElement) closeFullscreen();
}
function fullscreenKey(event) {
  if (event.key === 'Escape' && dragStart.value) {
    event.preventDefault();
    endDivider(true);
    return;
  }
  if (event.key !== 'Escape' || !fullscreen.value || event.defaultPrevented || detailOpen.value || event.target.closest?.('dialog,[role="dialog"]')) return;
  event.preventDefault();
  closeFullscreen();
}
async function loadMore() {
  if (!hasMore.value || activeRefreshing.value || loadingMore.value || detailOpen.value) return;
  const request = ++listSequence, target = visibleCount.value + pageSize;
  loadingMore.value = true;
  try {
    // Load enough from every type before revealing the next batch; existing rows stay in order.
    const results = await Promise.all(remoteNames.value.map(async name => {
      while (sources[name].data?.hasMore && sources[name].data.items.length < target) {
        const data = await (name === 'completion' ? loadCompletion({ append: true }) : loadProcurement({ append: true }));
        if (!data || !alive || request !== listSequence) return false;
      }
      return true;
    }));
    if (alive && request === listSequence && results.every(Boolean)) visibleCount.value = target;
  } finally {
    if (request === listSequence) loadingMore.value = false;
  }
}
async function openRow(item, event) {
  if (isBusy() || detailOpen.value) return;
  returnFocus = event?.currentTarget?.tagName === 'TR' ? event.currentTarget.querySelector('button') : event?.currentTarget;
  actionError.value = '';
  if (['approval', 'procurement'].includes(item.kind)) {
    businessTarget.value = { kind: item.kind, id: item.kind === 'procurement' ? item.raw.procurement?.announcementId || item.raw.id : item.raw.id };
    return;
  }
  if (item.kind === 'review' && item.raw.qualityReview) {
    qualityTarget.value = item.raw;
    return;
  }
  if (item.kind === 'review' || item.kind === 'messages' && item.raw.reportUnread) {
    reviewTarget.value = { ...item.raw, mode: item.kind === 'review' ? 'approval' : 'report' };
    return;
  }
  if (item.kind !== 'completion') { logTarget.value = item.raw; return; }
  emit('navigate', { groupId: 'customers', tabId: 'crm-customer-completion', customerName: item.raw.customerName });
}
function openApproval(item, event) {
  if (isBusy() || businessTarget.value || !item.target?.opportunityId) return;
  actionError.value = '';
  returnFocus = event?.currentTarget;
  businessTarget.value = {
    kind: item.canReview ? 'approval' : 'approval-view',
    id: item.target.opportunityId,
  };
}
async function restoreFocus() { await nextTick(); returnFocus?.isConnected && returnFocus.focus({ preventScroll: true }); }
function closeLog() { logTarget.value = null; void restoreFocus(); void loadOwn(); void loadReports(); }
function closeReview() {
  if (isBusy()) return;
  if (reviewRef.value?.hasPendingChanges?.()) { reviewConfirm.value = true; return; }
  reviewTarget.value = null; void restoreFocus(); void loadReports();
}
function discardReview() { reviewRef.value?.discard?.(); reviewConfirm.value = false; reviewTarget.value = null; void restoreFocus(); void loadReports(); }
async function closeQualityReview() {
  qualityTarget.value = null;
  await nextTick();
  (returnFocus?.isConnected ? returnFocus : panes.value?.querySelector('button[aria-label="刷新待我审核的日志"]'))?.focus({ preventScroll: true });
}
function logChanged() { void loadOwn(); void loadReports(); void loadReviews(); }
function sessionChanged(event) { session.value = event?.detail?.session || loadLoginSession() || {}; }
function commentsRead() { void loadOwn(); void loadReports(); }
function businessClosed(open) {
  if (open) return;
  businessTarget.value = null; approvalRefreshKey.value++; void restoreFocus(); void loadApprovals(); void loadProcurement();
}
function businessError(message) { businessTarget.value = null; actionError.value = message; void restoreFocus(); }
function focusRefresh() {
  if (detailOpen.value || refreshing.value) return;
  const day = beijingDay(), changedDay = today.value !== day;
  today.value = day;
  if (!changedDay && Date.now() - lastRefreshAt >= focusRefreshInterval) void refresh();
}
watch([currentUserId, canUse, today], () => {
  cancelLoadMore();
  names.forEach(name => { sequence[name]++; Object.assign(sources[name], { data: null, error: '', loading: false, moreLoading: false, moreError: '', requestKey: '', dataKey: '' }); });
  employees.value = []; logTarget.value = null; reviewTarget.value = null; qualityTarget.value = null;
  businessTarget.value = null; reviewConfirm.value = false; opening.value = false; visibleCount.value = pageSize;
  void refresh();
}, { immediate: true });
onMounted(() => {
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, sessionChanged);
  window.addEventListener('crm-work-log-comments-read', commentsRead);
  window.addEventListener('focus', focusRefresh);
  window.addEventListener('keydown', fullscreenKey);
  window.addEventListener('blur', endDividerOnBlur);
  document.addEventListener('fullscreenchange', fullscreenChanged);
});
function endDividerOnBlur() { endDivider(); }
onBeforeUnmount(() => {
  splitObserver?.disconnect();
  endDivider();
  cancelAnimationFrame(restoreFullscreenFrame);
  closeFullscreen(false);
  alive = false; names.forEach(name => sequence[name]++);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, sessionChanged);
  window.removeEventListener('crm-work-log-comments-read', commentsRead);
  window.removeEventListener('focus', focusRefresh);
  window.removeEventListener('keydown', fullscreenKey);
  window.removeEventListener('blur', endDividerOnBlur);
  document.removeEventListener('fullscreenchange', fullscreenChanged);
});
defineExpose({ hasPendingChanges, isBusy });
</script>

<template>
  <div class="crm-home" data-testid="crm.home" tabindex="0" aria-label="CRM工作中台内容" :aria-busy="refreshing"
    :data-fullscreen="fullscreen || undefined" :data-card-size="personalLayout.size" :data-adaptive="personalLayout.adaptive">
    <p v-if="!canUse" class="home-empty">当前账号无权使用销售工作中台</p>
    <template v-else>
      <div ref="panes" class="home-columns" :data-compact-split="compactSplit || undefined" :data-resizing="Boolean(dragStart) || undefined"
        :style="{ '--home-gap': `${splitGap}px`, '--home-left-width': `${paneWidth}px` }">
        <section v-show="fullscreen !== 'dashboard'" id="crm-workbench-activities" class="home-left" aria-label="我的工作事项">
          <div class="home-layout">
            <section class="home-panel home-tasks" aria-label="工作中台事项">
              <p v-if="actionError" role="alert" class="home-error">{{ actionError }}</p>
              <div class="home-section-toolbar">
                <button type="button" class="home-icon-button" :disabled="detailOpen || isBusy()"
                  :aria-label="fullscreen ? '退出全屏，返回双窗' : '全屏显示工作事项'" @click="toggleFullscreen('tasks', $event)">
                  <Minimize v-if="fullscreen" :size="14" aria-hidden="true" /><Maximize v-else :size="14" aria-hidden="true" />
                </button>
              </div>
              <div class="home-task-layout">
                <div class="home-task-types" role="group" aria-label="工作中台事项分类">
                  <button type="button" :aria-pressed="isTodoOverview" :class="{ active: isTodoOverview }" @click="selectGroup('todo')">
                    <span>我的待办</span><span>{{ todoSections.some(section => showLoading(section.source)) ? '…' : todoCount ?? '—' }}</span>
                  </button>
                  <div class="home-management-nav" role="group" aria-label="管理分类">
                    <button v-for="item in managementTypes" :key="item.id" type="button" class="home-management-button"
                      :class="{ active: selected === item.id || item.id === 'management:approvals' && selectedGroup === 'approval' }"
                      :aria-pressed="selected === item.id || item.id === 'management:approvals' && selectedGroup === 'approval'" @click="selectManagement(item.id)">
                      <span>{{ item.label }}</span>
                      <span v-if="item.id === 'management:borrowing' && borrowingReminders" class="home-borrowing-count" :title="`借用待收回 ${borrowingReminders} 笔`">{{ borrowingReminders }}</span>
                    </button>
                  </div>
                  <button v-if="selectedGroup === 'messages'" type="button" aria-pressed="true" class="active" @click="selectGroup('messages')">
                    <span>我的消息</span><span>{{ categories[2].loading ? '…' : categories[2].count ?? '—' }}</span>
                  </button>
                </div>
                <div class="home-task-content">
                  <section v-if="isTodoOverview" class="home-todo" aria-label="我的待办" :data-size="todoSize" :data-adaptive="todoAdaptive">
                    <header class="home-todo-toolbar">
                      <h2>我的待办</h2>
                      <select :value="todoSize" aria-label="待办卡片大小" @change="setTodoLayout($event.target.value, todoAdaptive)">
                        <option v-for="size in cardSizes" :key="size.id" :value="size.id">{{ size.label }}</option>
                      </select>
                      <label><input type="checkbox" :checked="todoAdaptive" @change="setTodoLayout(todoSize, $event.target.checked)" /> 自适应</label>
                    </header>
                    <div class="home-todo-grid">
                      <section v-for="group in todoGroups" :key="group[0].kind" class="home-todo-box"
                        :class="{ 'home-todo-logs': group.length > 1 }" :aria-label="group.length > 1 ? '日志管理' : undefined">
                        <h3 v-if="group.length > 1" class="home-todo-logs-title">日志管理</h3>
                        <section v-for="section in group" :key="section.kind" class="home-todo-section"
                          :aria-label="section.title" :aria-busy="sources[section.source].loading || sources[section.source].moreLoading">
                        <header class="home-todo-box-head">
                          <h3>{{ section.title }}</h3>
                          <span>{{ sources[section.source].data ? `${sources[section.source].data.total ?? todoRows[section.kind].length} ${['pending', 'review'].includes(section.kind) ? '份' : '项'}` : '—' }}</span>
                          <span v-if="section.kind === 'pending'">{{ today.slice(0, 7) }}</span>
                          <button type="button" class="home-icon-button" :aria-label="`刷新${section.title}`" :title="`刷新${section.title}`"
                            :disabled="detailOpen || isBusy() || sources[section.source].loading || sources[section.source].moreLoading" @click="reloadTodo(section.source)">
                            <RefreshCw :size="13" aria-hidden="true" />
                          </button>
                        </header>
                        <div class="home-todo-scroll" tabindex="0" :aria-label="`${section.title}列表`">
                          <p v-if="sources[section.source].error" role="alert" class="home-todo-state home-error">{{ sources[section.source].error }}<button type="button" class="home-link" @click="reloadTodo(section.source)">重试</button></p>
                          <p v-else-if="showLoading(section.source)" role="status" class="home-todo-state">正在读取…</p>
                          <ul v-else-if="todoRows[section.kind].length" class="home-todo-list" :aria-label="section.title">
                            <li v-for="row in todoRows[section.kind]" :key="row.key">
                              <button type="button" class="home-todo-entry" :disabled="detailOpen || isBusy()" :aria-label="`${section.action} ${row.name}`"
                                @click="openRow({ ...row, kind: section.kind }, $event)">
                                <span class="home-todo-entry-line"><strong :title="row.name">{{ row.name }}</strong><span>{{ section.action }}</span></span>
                                <span class="home-todo-entry-meta"><span class="home-status" :class="{ overdue: row.overdue }">{{ row.status }}</span><span :title="row.description">{{ row.description }}</span></span>
                              </button>
                            </li>
                          </ul>
                          <p v-else-if="sources[section.source].data" class="home-todo-state">{{ section.empty }}</p>
                          <p v-if="sources[section.source].moreError" role="alert" class="home-todo-state home-error">{{ sources[section.source].moreError }}</p>
                          <footer v-if="sources[section.source].data?.hasMore" class="home-todo-more">
                            <button type="button" class="home-button" :disabled="detailOpen || sources[section.source].loading || sources[section.source].moreLoading"
                              @click="reloadTodo(section.source, true)">{{ sources[section.source].moreLoading ? '正在加载…' : sources[section.source].moreError ? '重试加载' : `加载更多（${todoRows[section.kind].length}/${sources[section.source].data.total}）` }}</button>
                          </footer>
                        </div>
                        </section>
                      </section>
                    </div>
                  </section>
                  <WorkbenchContracts v-else-if="showContracts" ref="contractsRef" :key="currentUserId"
                    :crm-permission="crmPermission" @submitted="loadApprovals" />
                  <WorkbenchCustomerRelations v-else-if="selected === 'management:customer-relations'" :key="currentUserId"
                    :actor-id="currentUserId" @detail-open-change="contractOpen = $event" />
                  <WorkbenchBorrowing v-else-if="selected === 'management:borrowing'" :key="currentUserId" :actor-id="currentUserId"
                    @dirty-change="managementDirty = $event" @busy-change="managementBusy = $event" @changed="approvalsChanged" />
                  <WorkbenchActivities v-else-if="selected === 'management:activities'" :key="currentUserId" :actor-id="currentUserId"
                    @dirty-change="managementDirty = $event" @busy-change="managementBusy = $event" />
                  <WorkbenchApprovals v-else-if="showApprovalList" :key="currentUserId" :actor-id="currentUserId" :disabled="detailOpen || isBusy()"
                    :legacy="sources.approval" :refresh-key="approvalRefreshKey" :crm-permission="crmPermission" @business="openApproval" @changed="approvalsChanged"
                    @refresh-legacy="loadApprovals" @dirty-change="managementDirty = $event" @busy-change="managementBusy = $event" @detail-open-change="approvalOpen = $event" />
                  <section v-else-if="currentManagement" :aria-label="currentManagement.label">
                    <header class="home-todo-toolbar"><h2>{{ currentManagement.label }}</h2></header>
                  </section>
                  <template v-else>
                      <div v-if="visibleTypes.length > 1" class="home-categories home-feed-types" role="group" aria-label="事项类型">
                        <button type="button" class="home-category" :aria-pressed="selected === 'all' || Boolean(currentManagement)" :class="{ selected: selected === 'all' || currentManagement }" @click="selectFeedType('all')">全部</button>
                        <button v-for="item in visibleTypes" :key="item.id" type="button" class="home-category" :aria-pressed="selected === item.id" :class="{ selected: selected === item.id }" @click="selectFeedType(item.id)">{{ item.label }}<span>{{ showLoading(item.source) ? '…' : item.count ?? '—' }}</span></button>
                      </div>
                      <p v-if="activeError" role="alert" class="home-empty home-error">{{ activeError }}<button type="button" class="home-link" @click="refresh">重试</button></p>
                      <p v-else-if="activeLoading" role="status" class="home-empty">正在读取事项…</p>
                      <template v-else>
                        <p v-if="selectedGroup === 'messages' && !messageTrackingAvailable" class="home-notice" role="status">评论未读统计暂不可用，以下仅展示接口已提供的未读回复。</p>
                        <div class="home-task-feed" aria-label="工作中台事项列表">
                          <ul class="home-task-list" aria-label="工作中台待处理事项">
                            <li v-for="(item, index) in visibleRows" :key="item.key" class="home-task-row">
                              <button type="button" class="home-task-entry" :disabled="opening || detailOpen" :aria-label="item.name" :aria-describedby="`home-task-type-${selected}-${index} home-task-meta-${selected}-${index}`" @click="openRow(item, $event)">
                                <span class="home-task-title" :title="`【${item.typeLabel}】${item.name}`"><span :id="`home-task-type-${selected}-${index}`">【{{ item.typeLabel }}】</span>{{ item.name }}</span>
                                <span :id="`home-task-meta-${selected}-${index}`" class="home-task-meta">
                                  <span class="home-status" :class="{ overdue: item.overdue }">{{ item.status }}</span>
                                  <span class="home-task-created">创建时间：{{ homeTaskCreatedTime(item.createdAt) }}</span>
                                  <span class="home-task-remark" :title="item.description || '—'">备注：{{ item.description || '—' }}</span>
                                </span>
                              </button>
                            </li>
                          </ul>
                          <p v-if="!visibleRows.length" class="home-empty">{{ selected === 'all' || currentManagement ? `暂无${currentGroup.label}事项` : selected === 'pending' ? '本月暂无待提交日志' : selected === 'completion' ? '当前权限范围内暂无待完善客户' : selected === 'procurement' ? '暂无分配给你的待处理情报' : selected === 'approval' ? '暂无需要你审核的合同' : selected === 'review' ? '本月暂无待处理的上报日志' : '当前范围暂无未读评论或回复' }}</p>
                          <footer v-else class="home-load-more">
                            <span class="home-muted" role="status">已显示 {{ visibleRows.length }} 条，共 {{ total ?? '—' }} 条</span>
                            <p v-if="moreError" role="alert" class="home-error">{{ moreError }}</p>
                            <button v-if="hasMore" type="button" class="home-button" :disabled="activeRefreshing || loadingMore || detailOpen" @click="loadMore">{{ loadingMore ? '加载中…' : moreError ? '重试加载' : '加载更多' }}</button>
                          </footer>
                        </div>
                      </template>
                  </template>
                </div>
              </div>
            </section>
          </div>
        </section>
        <div v-show="!fullscreen && !compactSplit" class="home-divider" role="separator" tabindex="0" aria-label="工作事项与个人看板分栏宽度"
          title="拖动调节分栏宽度，双击恢复初始比例" aria-orientation="vertical" aria-controls="crm-workbench-activities"
          :aria-valuemin="minimumWorkWidth" :aria-valuemax="Math.round(maximumWorkWidth)" :aria-valuenow="Math.round(paneWidth)"
          :aria-valuetext="`左栏 ${Math.round(paneWidth)} 像素，右栏 ${Math.round(splitAvailable - paneWidth)} 像素`"
          @pointerdown="startDivider" @pointermove="moveDivider" @pointerup="finishDivider" @pointercancel="finishDivider" @lostpointercapture="finishDivider"
          @keydown="dividerKey" @dblclick="resetDivider" />
        <PersonalWorkbench v-show="fullscreen !== 'tasks'" :enabled="canUse" :user-id="currentUserId" :user-name="session.name" @layout-change="personalLayout = $event">
          <template #fullscreen>
            <button type="button" class="home-icon-button" :disabled="detailOpen || isBusy()"
              :aria-label="fullscreen ? '退出全屏，返回双窗' : '全屏显示个人看板'" @click="toggleFullscreen('dashboard', $event)">
              <Minimize v-if="fullscreen" :size="14" aria-hidden="true" /><Maximize v-else :size="14" aria-hidden="true" />
            </button>
          </template>
        </PersonalWorkbench>
      </div>
    </template>
    <PlatformDetailDrawer :open="Boolean(reviewTarget)" class="home-review-drawer" labelled-by="home-review-title"
      :suspended="Boolean(logTarget) || reviewConfirm || reviewPhotoOpen" @close="closeReview">
      <div class="home-panel-head"><h2 id="home-review-title">{{ reviewTitle }}</h2>
        <button type="button" class="home-button" :disabled="isBusy()" :aria-label="reviewForApproval ? '关闭日志审核' : '关闭上报日志'" @click="closeReview">关闭</button></div>
      <ReviewPane v-if="reviewTarget" ref="reviewRef" class="home-review" :row="reviewTarget" :current-user-id="currentUserId"
        :review-enabled="reviewForApproval" @changed="commentsRead" @reviewed="loadReviews"
        @photo-preview-change="reviewPhotoOpen = $event" @open-log="row => logTarget = row" />
    </PlatformDetailDrawer>
    <QualityReview v-if="qualityTarget" :row="qualityTarget" :actor-id="currentUserId" @close="closeQualityReview"
      @busy="qualityBusy = $event" @reviewed="loadReviews" />
    <PlatformUnsavedChangesDialog :open="reviewConfirm" @cancel="reviewConfirm = false" @confirm="discardReview" />
    <PlatformUnsavedChangesDialog :open="!!managementTransition" @cancel="managementTransition = null" @confirm="confirmManagementTransition" />
    <WorkLogDrawer v-if="logTarget" ref="logRef" :open="true" :employee-user-id="logTarget.employeeUserId" :employee-name="logTarget.employeeName" :work-date="logTarget.workDate"
      :employee-options="employees" :current-user-id="currentUserId" :auto-read-reports="false" @close="closeLog" @saved="logChanged" @deleted="logChanged" @status-change="logChanged" />
    <BusinessDrawer v-if="businessTarget" ref="businessRef" :key="`${currentUserId}:${businessTarget.kind}:${businessTarget.id}`" drawer-only :crm-permission="crmPermission"
      :initial-workbench-task="businessTarget.kind === 'approval-view' ? null : businessTarget"
      :initial-opportunity-id="businessTarget.kind === 'approval-view' ? businessTarget.id : ''"
      @detail-open-change="businessClosed" @detail-open-error="businessError" @task-completed="loadApprovals" @procurement-status-updated="loadProcurement" />
  </div>
</template>

<style scoped>
.crm-home { --home-gap:12px; --home-radius:8px; --home-border:var(--mj-border,#e2e8f0); --home-text:var(--mj-text,#0f172a); --home-muted:var(--mj-muted,#64748b); --home-blue:var(--mj-primary,#2563eb); --home-soft:var(--mj-primary-soft,#eff6ff); --home-card-height:58px; --home-card-padding:8px; height:100%; min-height:0; overflow:hidden; color:var(--home-text); font-size:13px; }
.crm-home[data-card-size="standard"],.home-todo[data-size="standard"] { --home-card-height:70px; --home-card-padding:12px; }
.crm-home[data-card-size="large"],.home-todo[data-size="large"] { --home-card-height:84px; --home-card-padding:16px; }
.home-todo[data-size="compact"] { --home-card-height:58px; --home-card-padding:8px; }
.home-columns { display:grid; grid-template-columns:var(--home-left-width) var(--home-gap) minmax(0,1fr); height:100%; min-height:0; }
.home-columns[data-resizing], .home-columns[data-resizing] * { cursor:col-resize; user-select:none; }
.home-left { display:flex; flex-direction:column; min-width:0; min-height:0; gap:var(--home-gap); overflow:auto; overscroll-behavior:contain; container:crm-workbench-left / inline-size; }
.home-divider { position:relative; display:grid; place-items:center; cursor:col-resize; touch-action:none; border-radius:4px; outline:none; }
.home-divider::before { content:""; width:6px; height:46px; border:1px solid #94a3b8; border-radius:4px; background:var(--home-border); }
.home-divider::after { content:""; position:absolute; width:2px; height:20px; border-radius:2px; background:var(--home-muted); }
.home-divider:hover,.home-divider:focus-visible,[data-resizing] .home-divider { background:#dbeafe; }
.home-divider:focus-visible { box-shadow:inset 0 0 0 1px var(--home-blue); }
.home-columns[data-compact-split] { grid-template-columns:minmax(0,1fr); grid-template-rows:repeat(2,minmax(160px,1fr)); gap:var(--home-gap); overflow:auto; }
.crm-home[data-fullscreen] { position:fixed; inset:0; z-index:95; padding:var(--home-gap); background:var(--mj-surface-soft,#f8fafc); }
.crm-home[data-fullscreen] .home-columns { grid-template:minmax(0,1fr) / minmax(0,1fr); }
.home-section-toolbar { display:flex; justify-content:flex-end; align-items:center; flex:none; min-height:36px; padding:4px 8px; border-bottom:1px solid var(--home-border); }
.home-icon-button { display:grid; place-items:center; width:26px; height:26px; flex:none; border:1px solid var(--home-border); border-radius:4px; background:white; color:var(--home-muted); }
.home-icon-button:hover:not(:disabled) { color:var(--home-blue); background:var(--home-soft); }
.home-button { display:inline-flex; align-items:center; justify-content:center; gap:6px; min-height:32px; padding:0 10px; border:1px solid var(--home-border); border-radius:var(--home-radius); background:white; white-space:nowrap; font-size:12px; }.home-button:hover:not(:disabled) { background:var(--home-soft); }.home-button.is-primary { background:var(--home-blue); border-color:var(--home-blue); color:white; }.home-button.is-primary:hover:not(:disabled) { background:var(--mj-primary-hover,#1d4ed8); }
.home-categories { display:flex; flex-wrap:wrap; gap:var(--home-gap); flex-shrink:0; padding:8px 14px; border-bottom:1px solid var(--home-border); }
.home-category { display:inline-flex; align-items:center; gap:6px; min-height:30px; padding:0 8px; border-radius:6px; color:var(--home-muted); font-size:12px; }
.home-category:hover,.home-category.selected { background:var(--home-soft); color:var(--home-blue); }.home-category.selected { font-weight:600; }.home-category span { font-variant-numeric:tabular-nums; }
.home-muted { color:var(--home-muted); font-size:12px; }
.home-layout { display:grid; grid-template-columns:minmax(0,1fr); gap:var(--home-gap); flex:none; }.home-panel { min-width:0; border:1px solid var(--home-border); border-radius:var(--home-radius); background:white; overflow:hidden; }.home-tasks { display:flex; min-height:0; flex-direction:column; }.home-panel-head { display:flex; align-items:center; justify-content:space-between; gap:12px; min-height:46px; padding:8px 14px; border-bottom:1px solid var(--home-border); flex-shrink:0; }.home-panel h2 { font-size:14px; font-weight:600; }.home-tabs { display:flex; gap:6px; }.home-tabs button { min-height:30px; padding:0 10px; border-radius:6px; color:var(--home-muted); }.home-tabs button.active { background:var(--home-text); color:white; }.home-tabs button:not(.active):hover { background:var(--home-soft); color:var(--home-blue); }.home-list-heading { display:flex; align-items:center; justify-content:space-between; padding:12px 14px; }
.home-task-feed { min-width:0; }.home-task-list { --home-task-row-height:68px; --home-task-padding:12px; --home-task-gap:8px; --home-task-status-width:84px; --home-task-created-width:212px; display:flex; flex-direction:column; gap:var(--home-task-gap); margin:0; padding:var(--home-task-padding); list-style:none; }
.home-task-entry { display:flex; width:100%; min-width:0; min-height:var(--home-task-row-height); flex-direction:column; justify-content:center; gap:6px; padding:10px var(--home-task-padding); border:1px solid var(--home-border); border-radius:var(--home-radius); text-align:left; background:white; }.home-task-entry:hover:not(:disabled) { background:var(--home-soft); border-color:var(--home-blue); }.home-task-entry:active:not(:disabled) { background:var(--mj-surface-soft,#f8fafc); }
.home-task-title { display:block; width:100%; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; color:var(--home-text); font-size:var(--mj-body-size,14px); font-weight:600; line-height:20px; }
.home-task-meta { display:grid; grid-template-columns:var(--home-task-status-width) var(--home-task-created-width) minmax(0,1fr); width:100%; min-width:0; align-items:center; gap:var(--home-gap); color:var(--home-muted); font-size:var(--mj-caption-size,12px); line-height:20px; }.home-task-meta .home-status { justify-self:start; padding:0 6px; }.home-task-created { white-space:nowrap; font-variant-numeric:tabular-nums; }.home-task-remark { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.home-load-more { display:flex; flex-direction:column; align-items:center; gap:8px; padding:12px 14px; overflow-anchor:none; }.home-load-more .home-button { min-width:120px; }.home-load-more .home-error { margin:0; padding:0; }
.home-empty { padding:48px 18px; text-align:center; color:var(--home-muted); }.home-error { padding:12px 14px; color:var(--mj-danger,#dc2626); }.home-error button { margin-left:8px; }.home-notice { margin:0; padding:8px 14px; background:var(--mj-surface-soft,#f8fafc); color:var(--home-muted); font-size:12px; }.home-team-stats { display:flex; gap:20px; padding:16px; border-bottom:1px solid var(--home-border); font-size:12px; }.home-team-stats strong { margin-left:6px; font-size:18px; font-variant-numeric:tabular-nums; }
.home-review-drawer { --home-border:var(--mj-border,#e2e8f0); --home-radius:8px; --home-blue:var(--mj-primary,#2563eb); --home-soft:var(--mj-primary-soft,#eff6ff); }.home-review { flex:1; border:0; border-radius:0; }
.home-task-layout { --home-type-width:168px; display:grid; grid-template-columns:var(--home-type-width) minmax(0,1fr); min-height:220px; }
.home-task-types { display:flex; flex-direction:column; align-items:stretch; gap:4px; padding:10px 8px; border-right:1px solid var(--home-border); background:var(--mj-surface-soft,#f8fafc); }
.home-task-types button { display:flex; align-items:center; justify-content:space-between; gap:8px; min-height:36px; border-radius:6px; padding:0 10px; color:var(--home-muted); font-size:13px; text-align:left; white-space:nowrap; }
.home-task-types button:hover,.home-task-types button.active { background:var(--home-soft); color:var(--home-blue); }.home-task-types button.active { font-weight:600; }.home-task-types span:last-child { font-variant-numeric:tabular-nums; font-size:12px; }
.home-task-content { min-width:0; }
.home-layout { display:flex; flex:1; min-height:0; }
.home-tasks { width:100%; }
.home-task-layout { --home-type-width:122px; min-height:0; flex:1; }
.home-task-types { overflow:auto; padding:6px; }
.home-task-types button { padding-inline:7px; }
.home-management-nav { display:grid; gap:4px; }
.home-management-nav button { font-size:12px; font-weight:600; }
.home-borrowing-count { color:#a44b08; }
.home-task-content { min-height:0; overflow:auto; overscroll-behavior:contain; }
.home-feed-types { gap:4px; padding:4px 8px; }
.home-task-list { --home-task-row-height:var(--home-card-height); --home-task-padding:var(--home-card-padding); --home-task-gap:5px; }
.home-task-meta { grid-template-columns:auto minmax(0,1fr); gap:2px 8px; }
.home-task-remark { grid-column:1 / -1; }
.home-task-created { overflow:hidden; text-overflow:ellipsis; }
.home-todo { display:flex; flex-direction:column; height:100%; min-height:0; overflow:auto; }
.home-todo-toolbar { display:flex; align-items:center; flex:none; flex-wrap:wrap; gap:8px; min-height:36px; padding:4px 9px; border-bottom:1px solid var(--home-border); }
.home-todo-toolbar h2 { margin:0 auto 0 0; font-size:13px; }
.home-todo-toolbar select { height:26px; padding:2px 4px; border:1px solid var(--home-border); border-radius:4px; background:white; font-size:12px; }
.home-todo-toolbar label { display:flex; align-items:center; gap:4px; font-size:12px; color:var(--home-muted); }
.home-todo-toolbar input { width:13px; height:13px; margin:0; }
.home-todo-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); grid-template-rows:minmax(250px,1fr) minmax(160px,1fr); flex:1; gap:8px; min-height:0; padding:8px; overflow:auto; }
.home-todo[data-adaptive="false"] { overflow-x:auto; }
.home-todo[data-adaptive="false"] .home-todo-grid { min-width:620px; }
.home-todo-box { display:flex; flex-direction:column; min-width:0; min-height:0; border:1px solid var(--home-border); border-radius:6px; overflow:hidden; }
.home-todo-logs { grid-column:1 / -1; }
.home-todo-section { display:flex; flex:1; flex-direction:column; min-height:0; min-width:0; }
.home-todo-section + .home-todo-section { border-top:1px solid var(--home-border); }
.home-todo-logs-title,.home-todo-box-head h3 { margin:0; font-size:13px; font-weight:600; line-height:20px; }
.home-todo-logs-title { flex:none; padding:5px 8px; border-bottom:1px solid var(--home-border); background:var(--mj-surface-soft,#f8fafc); }
.home-todo-box-head { display:flex; flex:none; align-items:center; gap:8px; min-height:32px; padding:4px 8px; border-bottom:1px solid var(--home-border); background:var(--mj-surface-soft,#f8fafc); }
.home-todo-logs .home-todo-box-head { min-height:36px; padding-inline:10px; border-bottom:0; background:white; }
.home-todo-box-head > span { color:var(--home-muted); font-size:11px; white-space:nowrap; }
.home-todo-box-head > button { margin-left:auto; }
.home-todo-scroll { flex:1; min-height:0; overflow:auto; }
.home-todo-list { margin:0; padding:0 10px 8px; list-style:none; }
.home-todo-list > li + li { border-top:1px solid var(--home-border); }
.home-todo-entry { display:block; width:100%; min-height:var(--home-card-height); padding:var(--home-card-padding) 4px; text-align:left; background:white; }
.home-todo-entry:hover:not(:disabled) { background:var(--home-soft); }
.home-todo-entry-line,.home-todo-entry-meta { display:flex; align-items:baseline; min-width:0; gap:8px; }
.home-todo-entry-line strong,.home-todo-entry-meta > span { min-width:0; overflow-wrap:anywhere; }
.home-todo-entry-line strong { font-size:13px; }
.home-todo-entry-line span { flex:none; margin-left:auto; color:var(--home-blue); font-size:12px; }
.home-todo-entry-meta { flex-wrap:wrap; gap:4px 12px; margin-top:6px; color:var(--home-muted); font-size:11px; }
.home-todo-entry-meta .home-status { color:var(--home-blue); }
.home-todo-entry-meta .home-status.overdue { color:#b45309; }
.home-todo-state { margin:24px 10px; color:var(--home-muted); font-size:12px; text-align:center; }
.home-todo-state.home-error { margin:8px 10px; padding:0; color:var(--mj-danger,#dc2626); text-align:left; }
.home-todo-more { display:flex; justify-content:center; padding:5px; }
.home-todo-more .home-button { min-height:27px; padding:0 8px; color:var(--home-blue); }
button:disabled { opacity:.45; cursor:not-allowed; }button:focus-visible { outline:2px solid var(--home-blue); outline-offset:-2px; }
@container crm-workbench-left (max-width:720px) {
  .home-todo[data-adaptive="true"] .home-todo-grid { grid-template-columns:minmax(0,1fr); grid-template-rows:minmax(250px,1.3fr) repeat(2,minmax(150px,1fr)); }
}
@container crm-workbench-left (max-width:640px) {
  .home-task-layout { --home-type-width:100px; }
}
@media(prefers-reduced-motion:reduce) { .home-category { transition:none; } }
</style>
