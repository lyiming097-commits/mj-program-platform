<script setup>
import { computed, inject, onBeforeUnmount, ref, useId, watch } from "vue";
import { externalSyncKey } from "@/taskExternalSync";
import { createTaskReadCoordinator } from "@/taskReadCoordinator";
import { Bell, CalendarDays, ChevronRight, CircleCheck, ClipboardList, Clock3, LayoutDashboard, ListTodo, MailCheck, Search, Send } from "@lucide/vue";
import TaskReminderGroup from "./TaskReminderGroup.vue";
import TaskDashboardCalendar from "./TaskDashboardCalendar.vue";
import TaskDashboardRow from "./TaskDashboardRow.vue";
import TaskUnreadBadge from "./TaskUnreadBadge.vue";
import { normalizeTask, normalizeWorkspace, taskApi } from "@/taskApi";
import { calendarContains, calendarDate, calendarMonthStart, shiftCalendarDate } from "@/taskCalendar";
import { buildTaskTodoTimelineProjection } from "@/taskTodoTimelineProjection";
import { formatTaskSource } from "@/taskSource";
import { reminderRequiresProgress } from "@/taskReminderProgress";
import { TASK_WORKFLOW_STATES, taskWorkflowCardMeta, taskWorkflowTodayDateOnly, taskWorkflowDisplayLabel } from "@/taskWorkflow";

const props = defineProps({
  session: { type: Object, default: () => ({}) }, suspended: Boolean,
  initialSection: { type: String, default: "todo" }, initialSearch: { type: String, default: "" },
});
const emit = defineEmits(["open-task", "navigate", "filters-change", "dirty-change", "busy-change", "toast"]);
const externalSync = inject(externalSyncKey, null);
const modules = [
  { id: "todo", label: "我的待办", icon: ListTodo },
  { id: "required", label: "必读消息", icon: MailCheck },
  { id: "initiated", label: "我发起的", icon: Send },
  { id: "handled", label: "我已处理", icon: CircleCheck },
  { id: "notifications", label: "通知我的", icon: Bell },
];
const taskFilters = [
  { id: "todo", label: "全部待办" }, { id: "report", label: "进度确认" },
  { id: "confirmation", label: "待我确认" }, { id: "due_today", label: "今日到期" },
  { id: "overdue", label: "已逾期" }, { id: "extension", label: "延期申请" },
];
const descriptions = {
  todo: "我负责的未完成任务，以及需要我审核、确认进度的事项。",
  required: "需要明确确认的通知。打开详情不会自动确认，已确认消息保留在下方。",
  initiated: "我发起的全部任务，包含未分配和已结束的任务。",
  handled: "我实际办理过的任务，按最近办理时间排列，不要求任务结束。",
  notifications: "发给我的普通通知，无需确认。",
  report: "需要我确认进度或提交阶段汇报的事项。",
  confirmation: "需要我审核的任务，打开详情办理。",
  due_today: "今天要求完成的本人任务。",
  overdue: "我负责且超过要求完成日期的任务。",
  extension: "待我审批的延期申请，打开任务详情办理。",
};
const aliases = { mine: "todo", outgoing: "initiated", unread: "notifications" };
const validSection = value => [...modules, ...taskFilters].some(item => item.id === (aliases[value] || value))
  ? (aliases[value] || value) : "todo";
const labelFor = value => [...modules, ...taskFilters].find(item => item.id === value)?.label || "我的待办";
const uid = useId(), section = ref(validSection(props.initialSection) === "report" ? "todo" : validSection(props.initialSection));
const reminderView = ref(validSection(props.initialSection) === "report" ? "report" : "");
const activeSection = computed(() => reminderView.value || section.value);
const activeModule = computed(() => modules.some(item => item.id === activeSection.value) ? activeSection.value : "todo");
const reminderState = ref({ items: [], initialLoading: true, error: "" });
const searchInput = ref(String(props.initialSearch || "").slice(0, 200));
const search = ref(searchInput.value.trim()), page = ref(1);
const dashboard = ref(null), loadedSearch = ref(""), loading = ref(false), error = ref(""), unavailable = ref(false);
const emptyDepartmentReminders = [];
const departmentReminders = computed(() => dashboard.value?.departmentReminders || emptyDepartmentReminders);
const reminderGroup = ref(null), reminderDirty = ref(false), reminderSaving = ref(false);
const reads = createTaskReadCoordinator();
let lastDashboardRead = 0;
const reminderPanel = ref(null);
const owner = computed(() => String(props.session?.userId || props.session?.id || ""));
const identity = computed(() => JSON.stringify([owner.value, props.session?.actorUserId || owner.value,
  props.session?.sessionId || "", props.session?.actorSessionId || ""]));
const today = computed(() => dashboard.value?.today || taskWorkflowTodayDateOnly());
const reminderItems = computed(() => reminderState.value.items || []);
const actionableReminders = computed(() => {
  const unique = new Map();
  for (const item of reminderItems.value) {
    if (canRegisterProgress(item)) unique.set(String(item.id), item);
  }
  return [...unique.values()].sort((a, b) =>
      Number(reminderRequiresProgress(b)) - Number(reminderRequiresProgress(a))
      || (a.task.estimatedCompletionDate || "9999").localeCompare(b.task.estimatedCompletionDate || "9999"));
});
const eventReminders = computed(() => {
  const query = search.value.toLocaleLowerCase();
  return actionableReminders.value.filter(item => !query || [item.task.id, item.task.content, item.reason,
    assigneeLabel(item.task), item.task.createdByUserName, item.task.createdByName, sourceLabel(item.source),
    ...(item.task.taskLabels || [])].some(value => String(value || "").toLocaleLowerCase().includes(query)));
});
const remindersByTask = computed(() => {
  const byTask = new Map();
  for (const item of actionableReminders.value) {
    const id = String(item.task.id);
    if (!byTask.has(id)) byTask.set(id, item);
  }
  return byTask;
});
const calendarStart = ref(calendarMonthStart(taskWorkflowTodayDateOnly().slice(0, 7))), selectedDate = ref("");
const calendarWorkspace = ref(null), calendarRequested = ref(false), calendarLoading = ref(false), calendarError = ref("");
function projectCalendarTasks(start, end) {
  const workspace = calendarWorkspace.value;
  if (!workspace) return new Map();
  const tasks = workspace.tasks.filter(task => task.isTask !== false && !task.isDeleted);
  const byId = new Map(tasks.map(task => [task.id, task]));
  const projection = buildTaskTodoTimelineProjection(tasks, today.value, {
    versions: workspace.todoTimelineVersions, dailyArrangements: true,
    masterTree: workspace.personalMasterTree, currentUserId: owner.value,
    collectionMode: "", fullTree: false, includeIncoming: false,
    calendarRange: { start, end },
  });
  return new Map(projection.years.flatMap(year => year.months.flatMap(month => month.weeks.flatMap(week =>
    week.days.map(day => [day.date, [...new Set(day.visibleTaskIds)].map(id => byId.get(id)).filter(Boolean)])))));
}
const calendarDayTasks = computed(() => projectCalendarTasks(calendarStart.value, shiftCalendarDate(calendarStart.value, 41)));
const calendarTaskCounts = computed(() => new Map([...calendarDayTasks.value].map(([date, tasks]) => [date, tasks.length])));
const scheduledTasks = computed(() => {
  if (!selectedDate.value) return [];
  // Browsing another month does not change the selected day's list. Project
  // that day separately instead of expanding the visible range across years.
  const days = calendarContains(calendarStart.value, selectedDate.value) ? calendarDayTasks.value
    : projectCalendarTasks(selectedDate.value, selectedDate.value);
  return days.get(selectedDate.value) || [];
});
const selectedDateLabel = computed(() => selectedDate.value ? new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", month: "long", day: "numeric", weekday: "long",
}).format(new Date(`${selectedDate.value}T00:00:00+08:00`)) : "当天排期");
const rows = computed(() => (dashboard.value?.items || []).map(row => {
  // Presentation follows the loaded results, including while a new filter is loading.
  const loadedSection = dashboard.value.section;
  const inTodo = taskFilters.some(item => item.id === loadedSection);
  // Server-side task search also matches metadata. It must not remove an
  // actionable reminder just because its own display text misses the query.
  const reminder = inTodo ? remindersByTask.value.get(String(row.task.id)) : null;
  return { ...row, reminder, presentation: rowPresentation(row, reminder, loadedSection) };
}));
const viewLoading = computed(() => reminderView.value ? reminderState.value.initialLoading : loading.value);
const viewError = computed(() => reminderView.value ? reminderState.value.error : error.value);
const total = computed(() => reminderView.value ? eventReminders.value.length : dashboard.value?.total);
const protectedDraft = computed(() => reminderDirty.value || reminderSaving.value);
const previousResults = computed(() => !reminderView.value && dashboard.value && (dashboard.value.section !== section.value
  || loadedSearch.value !== search.value || dashboard.value.page !== page.value));
const allWorkflowStates = TASK_WORKFLOW_STATES.map(item => item.value);
const confirmingId = ref(""), confirmationError = ref("");
const busy = computed(() => reminderSaving.value || Boolean(confirmingId.value));
let sequence = 0, calendarSequence = 0, disposed = false, searchTimer;

function envelope(payload) { return payload?.data && typeof payload.data === "object" ? { ...payload, ...payload.data } : payload || {}; }
function countFor(key) {
  if (key === "report") {
    if (!owner.value || reminderState.value.initialLoading || reminderState.value.error) return "0";
    return new Intl.NumberFormat("zh-CN").format(actionableReminders.value.length);
  }
  const value = (modules.some(item => item.id === key) ? dashboard.value?.moduleCounts : dashboard.value?.counts)?.[key];
  return Number.isSafeInteger(value) && value >= 0 ? new Intl.NumberFormat("zh-CN").format(value) : "0";
}
function dateLabel(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value || "")) return "??-??";
  return value.slice(0, 4) === today.value.slice(0, 4) ? value.slice(5) : value.slice(2);
}
function reminderDateLabel(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value || "")) return "—";
  return value.slice(0, 4) === today.value.slice(0, 4) ? value.slice(5) : value.slice(2);
}
function reminderDateRange(task) { return `${reminderDateLabel(task.startDate)}~${reminderDateLabel(task.estimatedCompletionDate)}`; }
function sourceLabel(value) { return value ? formatTaskSource(value, owner.value) : ""; }
function assigneeLabel(task) { return task.assigneeDepartmentName || task.assigneeUserName || task.assigneeUserId || "未分配"; }
function unreadCount(task) { return Math.max(0, Number(task.processReadState?.unreadCount) || 0); }
function stateMeta(task) { return taskWorkflowCardMeta(task, today.value); }
function deadlineLabel(task) {
  const date = task.estimatedCompletionDate;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date || "")) return null;
  if (["completed", "terminated"].includes(task.workflowState)) return null;
  const days = Math.round((Date.parse(`${date}T00:00:00Z`) - Date.parse(`${today.value}T00:00:00Z`)) / 86400000);
  if (!Number.isFinite(days)) return null;
  if (days < 0) return { label: `逾期 ${-days} 天`, tone: "red" };
  if (days === 0) return { label: "今天到期", tone: "amber" };
  return { label: `剩余 ${days} 天`, tone: days <= 3 ? "amber" : "slate" };
}
function reminderAction(item, action, event) {
  if (!reminderSaving.value && !props.suspended) reminderGroup.value?.act?.({ id: item.id, action }, event.currentTarget);
}
function canRegisterProgress(item) {
  return item.canRespond === true;
}
function timestampLabel(value) {
  if ((typeof value !== "string" && typeof value !== "number") || !String(value).trim()) return "";
  const stamp = new Date(value);
  return Number.isFinite(stamp.valueOf()) ? new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
    ...(new Intl.DateTimeFormat("en", { timeZone: "Asia/Shanghai", year: "numeric" }).format(stamp) !== today.value.slice(0, 4) ? { year: "numeric" } : {}),
  }).format(stamp) : "";
}
function rowPresentation(item, reminder, loadedSection) {
  const task = item.task, notice = item.notification;
  const state = taskWorkflowDisplayLabel(task, today.value);
  const source = sourceLabel(item.source);
  const summary = (...parts) => parts.filter(Boolean).join(" · ");
  const result = { kind: "待办任务", icon: ListTodo, tone: "primary", showState: true,
    summary: summary(deadlineLabel(task)?.label, source && `来源：${source}`),
    action: loadedSection === "confirmation" ? "查看办理" : "" };
  if (notice) {
    const required = notice.requiresConfirmation || notice.kind === "required";
    return { ...result, kind: required ? "必读消息" : "普通通知", icon: required ? MailCheck : Bell,
      tone: required ? "primary" : "muted", showState: true, summaryClass: "dashboard-notice-message",
      summary: summary(notice.reason, timestampLabel(notice.createdAt),
        notice.confirmedAt && `已确认 ${timestampLabel(notice.confirmedAt)}`, source && `来源：${source}`) };
  }
  if (loadedSection === "handled") return { ...result, kind: "已办理", icon: CircleCheck, showState: true,
    summaryClass: "dashboard-activity-time", summary: summary(item.handledAt && `最近办理 ${timestampLabel(item.handledAt)}`, result.summary) };
  if (loadedSection === "initiated") return { ...result, kind: "我发起的", icon: Send, showState: true };
  const extension = task.deadlineExtension;
  const canReviewExtension = extension?.pending && (extension.canApprove || extension.canReject);
  if (loadedSection === "extension" || canReviewExtension) {
    const pending = extension?.pending;
    return { ...result, kind: "延期申请", icon: Clock3, tone: "warning", showState: true,
      action: canReviewExtension ? "审批延期" : "", summaryClass: "dashboard-activity-time",
      summary: pending ? summary(`${pending.requestedByName || '申请人'}申请延期：${dateLabel(pending.originalCompletionDate)} → ${dateLabel(pending.requestedCompletionDate)}`,
        pending.reason, timestampLabel(pending.createdAt), source && `来源：${source}`) : result.summary };
  }
  if (reminder) return { ...result, kind: reminderRequiresProgress(reminder) ? "阶段汇报" : "进度确认",
    icon: reminderRequiresProgress(reminder) ? ClipboardList : Clock3,
    tone: reminderRequiresProgress(reminder) ? "primary" : "warning", showState: true,
    summary: summary(reminder.reason, source && `来源：${source}`) };
  if (loadedSection === "confirmation") return { ...result, kind: state, showState: false, icon: ClipboardList, action: "查看办理" };
  if (["due_today", "overdue"].includes(loadedSection)) return { ...result,
    kind: loadedSection === "overdue" ? "已逾期" : "今日到期", icon: Clock3, tone: "warning", showState: true };
  return result;
}
async function confirmNotification(item) {
  if (busy.value || props.suspended || !item.notification?.canConfirm || previousResults.value) return;
  const context = identity.value, id = item.notification.id;
  confirmingId.value = id; confirmationError.value = "";
  try {
    await taskApi.changeTaskReminder({ action: "confirm_read", id });
    if (disposed || context !== identity.value) return;
    await load({ fresh: true });
    void reminderGroup.value?.reload?.({ fresh: true });
  } catch (reason) {
    if (!disposed && context === identity.value) confirmationError.value = reason?.message || "确认失败，请重试。";
  } finally {
    if (!disposed && context === identity.value) confirmingId.value = "";
  }
}
async function loadCalendar() {
  if (disposed || props.suspended || !owner.value || protectedDraft.value || calendarLoading.value) return;
  const read = ++calendarSequence, context = identity.value;
  calendarLoading.value = true; calendarError.value = "";
  // A failed or unauthorized refresh must not leave old schedule data visible.
  calendarWorkspace.value = null;
  try {
    const payload = await taskApi.getWorkspace({ view: "personal_work", userId: owner.value });
    if (disposed || read !== calendarSequence || context !== identity.value || props.suspended) return;
    const workspace = normalizeWorkspace(payload, props.session);
    if (workspace.view !== "personal" || workspace.treeUserId !== owner.value) throw new Error("排期所属人员不一致，请重新读取。");
    if (!workspace.personalDailyArrangements) throw new Error("当前服务暂不支持读取每日排期，请在工作计划中查看。");
    calendarWorkspace.value = workspace;
  } catch (reason) {
    if (disposed || read !== calendarSequence || context !== identity.value || props.suspended) return;
    calendarError.value = reason?.message || "排期读取失败，请重试。";
  } finally {
    if (read === calendarSequence && context === identity.value) calendarLoading.value = false;
  }
}
function selectCalendarDate(date) {
  if (!calendarDate(date) || reminderSaving.value || props.suspended) return;
  selectedDate.value = date;
  if (!calendarContains(calendarStart.value, date)) calendarStart.value = calendarMonthStart(date.slice(0, 7));
  calendarRequested.value = true;
  if (!calendarWorkspace.value && !calendarLoading.value) void loadCalendar();
}
function browseCalendar(start) {
  if (!calendarDate(start) || reminderSaving.value || props.suspended) return;
  calendarStart.value = start;
}

async function load({ background = false, fresh = false } = {}) {
  if (disposed || props.suspended || !owner.value || (background && protectedDraft.value)) return;
  const read = ++sequence, context = identity.value;
  const requested = { section: section.value, search: search.value, page: page.value };
  loading.value = true;
  try {
    if (typeof taskApi.getDashboard !== "function") throw Object.assign(new Error("工作台服务待更新"), { status: 404 });
    const result = envelope(await reads.run(JSON.stringify([context, requested]), () => {
      lastDashboardRead = Date.now();
      return taskApi.getDashboard(requested);
    }, { fresh })).dashboard;
    if (disposed || read !== sequence || context !== identity.value || props.suspended) return;
    if (!result?.moduleCounts || result.modulesVersion !== 1) throw Object.assign(new Error("工作台五模块服务待更新"), { status: 404 });
    if (requested.section === "extension" && !Number.isSafeInteger(result.counts?.extension)) {
      throw Object.assign(new Error("延期申请服务待更新"), { status: 404 });
    }
    if (!result || !Array.isArray(result.items) || !result.counts || result.section !== requested.section
      || !Number.isSafeInteger(result.total) || !Number.isSafeInteger(result.page) || result.page < 1) {
      throw new Error("工作台返回格式错误，请重新读取");
    }
    const items = result.items.map(item => ({ ...item, task: normalizeTask(item.task) }));
    if (items.some(item => !item.task.id || (["required", "notifications"].includes(requested.section) && !item.notification?.id))) {
      throw new Error("工作台任务或消息信息不完整，请重新读取");
    }
    dashboard.value = { ...result, items };
    loadedSearch.value = requested.search;
    page.value = result.page;
    error.value = ""; unavailable.value = false;
  } catch (reason) {
    if (disposed || read !== sequence || context !== identity.value || props.suspended) return;
    const status = Number(reason?.status || reason?.statusCode || reason?.response?.status);
    if ([401, 403, 404].includes(status)) dashboard.value = null;
    unavailable.value = status === 404 || reason?.code === "INVALID_DASHBOARD_SECTION";
    if (unavailable.value) dashboard.value = null;
    error.value = unavailable.value ? (requested.section === "extension"
      ? "延期申请服务待更新，当前尚未读取到申请数据。" : "工作台五模块服务待更新，当前尚未读取到新模块数据。")
      : reason?.message || "工作台读取失败，请重试。";
  } finally {
    if (!disposed && read === sequence && context === identity.value) loading.value = false;
  }
}
function publishFilters() { emit("filters-change", { section: activeSection.value, search: search.value }); }
function selectSection(value) {
  if (activeSection.value === value || busy.value || props.suspended) return;
  confirmationError.value = "";
  if (value === "report") {
    window.clearTimeout(searchTimer);
    search.value = searchInput.value.trim().slice(0, 200);
    reminderView.value = value;
    publishFilters();
    return;
  }
  window.clearTimeout(searchTimer);
  reminderView.value = "";
  search.value = searchInput.value.trim().slice(0, 200);
  section.value = value; page.value = 1;
  publishFilters(); void load();
}
function applySearch() {
  window.clearTimeout(searchTimer);
  const value = searchInput.value.trim().slice(0, 200);
  if (reminderView.value) { search.value = value; publishFilters(); return; }
  if (search.value === value) {
    if (!dashboard.value || previousResults.value) void load();
    return;
  }
  search.value = value; page.value = 1; publishFilters(); void load();
}
function queueSearch() {
  window.clearTimeout(searchTimer);
  if (reminderView.value) { search.value = searchInput.value.trim().slice(0, 200); publishFilters(); return; }
  // Invalidate the previous response as soon as typing changes the query.
  sequence++; loading.value = false;
  searchTimer = window.setTimeout(applySearch, 350);
}
function changePage(value) {
  if (loading.value || busy.value || props.suspended || value < 1) return;
  page.value = value; void load();
}
function canOpenTask(task) {
  return Boolean(task && !busy.value && !props.suspended && task.canViewDetails !== false && !task.detailsRedacted);
}
function openTask(task) {
  if (!canOpenTask(task)) return;
  emit("open-task", task);
}
function responded() {
  void load({ fresh: true });
  if (calendarRequested.value) void loadCalendar();
}
function discardDraft() {
  if (reminderSaving.value) return false;
  const discarded = reminderGroup.value?.discardDraft?.() ?? true;
  if (discarded) reminderDirty.value = false;
  return discarded;
}
watch(reminderDirty, value => emit("dirty-change", value), { immediate: true });
watch(busy, value => emit("busy-change", value), { immediate: true });
watch(identity, () => {
  reads.clear(); lastDashboardRead = 0;
  sequence++; window.clearTimeout(searchTimer); dashboard.value = null; loadedSearch.value = "";
  error.value = ""; unavailable.value = false; loading.value = false; page.value = 1;
  reminderDirty.value = reminderSaving.value = false;
  reminderState.value = { items: [], initialLoading: true, error: "" };
  confirmingId.value = ""; confirmationError.value = "";
  calendarSequence++; calendarWorkspace.value = null; calendarLoading.value = false; calendarError.value = "";
  calendarRequested.value = false; selectedDate.value = ""; calendarStart.value = calendarMonthStart(taskWorkflowTodayDateOnly().slice(0, 7));
  void load();
}, { immediate: true });
watch(() => [props.initialSection, props.initialSearch], ([nextSection, nextSearch]) => {
  const value = validSection(nextSection), query = String(nextSearch || "").slice(0, 200).trim();
  if (value === activeSection.value && query === search.value) return;
  reminderView.value = value === "report" ? "report" : "";
  window.clearTimeout(searchTimer); section.value = value === "report" ? "todo" : value; search.value = query; searchInput.value = query;
  page.value = 1; void load();
});
watch(() => props.suspended, value => {
  sequence++; loading.value = false;
  calendarSequence++; calendarLoading.value = false;
  if (!value) {
    void load({ background: true, fresh: true });
    void reminderGroup.value?.reload?.({ fresh: true });
    if (calendarRequested.value) void loadCalendar();
  }
}, { flush: "post" });
watch(today, value => { if (!calendarRequested.value) calendarStart.value = calendarMonthStart(value.slice(0, 7)); });
function refreshWhenVisible() {
  if (!document.hidden && !loading.value && !unavailable.value && !protectedDraft.value && !props.suspended) {
    void load({ background: true });
    void reminderGroup.value?.reload?.();
    if (calendarRequested.value) void loadCalendar();
  }
}
function reload({ silent = false } = {}) {
  // While a detail drawer covers the workbench, its existing resume watcher
  // reloads the data on close without replacing the filters or mounted lists.
  if (props.suspended) return;
  if (silent && protectedDraft.value) return;
  void load({ background: silent, fresh: true });
  void reminderGroup.value?.reload?.({ fresh: true });
  if (calendarRequested.value) void loadCalendar();
}
const poll = window.setInterval(() => {
  if (document.hidden || protectedDraft.value || props.suspended) return;
  if (Date.now() - lastDashboardRead >= 60_000) refreshWhenVisible();
  else void reminderGroup.value?.reload?.();
}, 30_000);
document.addEventListener("visibilitychange", refreshWhenVisible);
onBeforeUnmount(() => {
  disposed = true; sequence++; calendarSequence++; window.clearTimeout(searchTimer); window.clearInterval(poll);
  reads.clear();
  document.removeEventListener("visibilitychange", refreshWhenVisible);
  emit("dirty-change", false); emit("busy-change", false);
});
defineExpose({ discardDraft, reload });
</script>

<template>
  <div class="task-dashboard" data-ai-surface="task.dashboard">
    <div class="dashboard-columns">
      <section ref="reminderPanel" tabindex="-1" class="dashboard-tasks dashboard-panel" aria-label="我的工作台" :aria-busy="viewLoading">
        <header class="dashboard-workbench-heading"><h2><LayoutDashboard :size="18" aria-hidden="true" />我的工作台</h2></header>
        <div v-if="externalSync?.errors.value.length" class="dashboard-error" role="alert">
          <span v-for="item in externalSync.errors.value" :key="item.appId">{{ item.name }}：{{ item.message }}</span>
          <button type="button" :disabled="busy || suspended" @click="externalSync.refresh()">重新同步</button>
        </div>
        <div class="dashboard-modules" role="group" aria-label="工作台模块">
          <button v-for="item in modules" :key="item.id" type="button" :data-dashboard-module="item.id"
            :aria-pressed="activeModule === item.id" :disabled="busy || suspended"
            :aria-label="item.id === 'required' ? `必读消息，待确认 ${countFor(item.id)} 条` : undefined"
            :class="['dashboard-module', { 'is-selected': activeModule === item.id }]" @click="selectSection(item.id)">
            <component :is="item.icon" :size="18" aria-hidden="true" />
            <span>{{ item.label }}</span><span class="dashboard-module-count" :title="item.id === 'required' ? '待确认消息数' : undefined">{{ countFor(item.id) }}</span>
          </button>
        </div>
        <TaskReminderGroup v-if="owner" ref="reminderGroup" :key="identity" :enabled="true" :suspended="suspended"
          :additional-items="departmentReminders"
          :owner-user-id="owner" :storage-key="`dashboard:${identity}`" :today="today"
          :read-only="false" :show-heading="false" :workflow-filter-states="allWorkflowStates"
          headless auto-page managed-refresh :fallback-focus="reminderPanel"
          show-task-workflow-state show-task-assignee show-task-estimated-completion-date
          @state="reminderState = $event" @detail="openTask" @dirty-change="reminderDirty = $event" @saving-change="reminderSaving = $event" @responded="responded" />
        <header class="dashboard-panel-heading dashboard-current-section">
          <div class="dashboard-panel-title"><h2 :id="`${uid}-tasks`">{{ labelFor(activeSection) }}<span v-if="total != null && !viewLoading && !viewError && !previousResults" class="dashboard-total">{{ activeModule === 'required' ? `待确认 ${countFor('required')} / 共 ${total} 条` : total }}</span></h2>
            <p>{{ descriptions[activeSection] || descriptions[activeModule] }}</p>
          </div>
        </header>
        <div class="dashboard-list-toolbar">
          <div v-if="activeModule === 'todo'" class="dashboard-quick-filters" role="group" aria-label="待办筛选">
            <button v-for="item in taskFilters" :key="item.id"
              type="button" :data-dashboard-section="item.id" :aria-pressed="activeSection === item.id" :disabled="busy || suspended"
              :class="['dashboard-quick-filter', { 'is-selected': activeSection === item.id }]" @click="selectSection(item.id)">
              {{ item.label }}<span>{{ countFor(item.id) }}</span>
            </button>
          </div>
          <form class="dashboard-search" role="search" @submit.prevent="applySearch">
            <Search :size="15" aria-hidden="true" /><input v-model="searchInput" type="search" maxlength="200"
              :aria-label="['required', 'notifications'].includes(activeModule) ? '搜索工作台消息' : '搜索工作台任务'" :placeholder="['required', 'notifications'].includes(activeModule) ? '搜索消息或任务' : '搜索任务'" :disabled="busy || suspended" @input="queueSearch" />
          </form>
        </div>
        <div v-if="confirmationError" class="dashboard-error" role="alert">{{ confirmationError }}</div>
        <div v-if="viewError" class="dashboard-error" role="alert">
          <span>{{ viewError }}<template v-if="!reminderView && dashboard"> 已保留上次读取的结果。</template></span>
          <button type="button" :disabled="viewLoading || protectedDraft || suspended" @click="reminderView ? reminderGroup?.reload() : load()">重新读取</button>
        </div>
        <p v-if="previousResults" class="dashboard-previous" role="status">{{ loading ? '正在读取新筛选，' : '' }}下方仍为「{{ labelFor(dashboard.section) }}」{{ loadedSearch ? `搜索“${loadedSearch}”` : '' }}第 {{ dashboard.page }} 页的结果。</p>
        <div v-if="!owner" class="dashboard-empty" role="status">登录后查看工作台。</div>
        <div v-else-if="viewLoading && (reminderView || !dashboard)" class="dashboard-empty" role="status">正在读取任务…</div>
        <div v-else-if="!viewError && (reminderView || dashboard) && !(reminderView ? eventReminders.length : rows.length)" class="dashboard-empty" role="status"><CircleCheck :size="30" aria-hidden="true" /><strong>{{ search ? '没有匹配的任务' : `暂无${labelFor(activeSection)}` }}</strong><span v-if="!search && reminderView">新的提醒触发后会显示在这里。</span></div>
        <div v-if="reminderView && eventReminders.length" class="dashboard-reminder-body">
          <ul v-if="eventReminders.length" class="dashboard-reminder-list task-reminder-list" aria-label="任务提醒列表">
            <TaskDashboardRow v-for="item in eventReminders" :key="item.id" :data-reminder-id="item.id" class="dashboard-reminder-card"
              :title="item.task.content" :kind="reminderRequiresProgress(item) ? '阶段汇报' : '进度确认'"
              :icon="reminderRequiresProgress(item) ? ClipboardList : item.kind === 'deadline' ? Clock3 : Bell"
              :tone="reminderRequiresProgress(item) ? 'primary' : item.kind === 'deadline' ? 'warning' : 'muted'"
              :assignee="assigneeLabel(item.task)" :dates="reminderDateRange(item.task)" :summary="item.reason"
              :date-description="`计划日期：${item.task.startDate || '未设置开始日期'}至${item.task.estimatedCompletionDate || '未设置要求完成日期'}`"
              :disabled="!canOpenTask(item.task)" @open="openTask(item.task)">
              <template #actions>
                <button v-if="canRegisterProgress(item)" type="button" class="dashboard-button dashboard-primary-button" :disabled="reminderSaving || suspended" @click="reminderAction(item, 'progress', $event)">确认进度</button>
                <button v-else-if="item.canDismiss" type="button" class="dashboard-button" :disabled="reminderSaving || suspended" @click="reminderAction(item, 'dismiss', $event)">{{ ['deadline', 'progress'].includes(item.kind) ? '移出提醒' : '处理完毕' }}</button>
              </template>
            </TaskDashboardRow>
          </ul>
        </div>
        <ul v-if="!reminderView && rows.length" class="dashboard-task-list" aria-label="工作台任务列表">
          <TaskDashboardRow v-for="item in rows" :key="item.notification?.id || item.task.id"
            :data-dashboard-task-id="item.task.id" :data-notification-id="item.notification?.id"
            :title="item.task.content" :kind="item.presentation.kind" :icon="item.presentation.icon" :tone="item.presentation.tone"
            :state-label="item.presentation.showState ? taskWorkflowDisplayLabel(item.task, today) : ''"
            :assignee="assigneeLabel(item.task)" :dates="reminderDateRange(item.task)"
            :date-description="`计划日期：${item.task.startDate || '未设置开始日期'}至${item.task.estimatedCompletionDate || '未设置要求完成日期'}`"
            :summary="item.presentation.summary" :summary-class="item.presentation.summaryClass"
            :disabled="!canOpenTask(item.task)" open-class="dashboard-task" @open="openTask(item.task)">
            <template #badges>
              <TaskUnreadBadge v-if="unreadCount(item.task)" :count="unreadCount(item.task)" :title="`${unreadCount(item.task)} 条未读处理记录`" />
              <span v-if="item.presentation.showState" :class="['dashboard-state', `is-${stateMeta(item.task).cardTone}`]">{{ taskWorkflowDisplayLabel(item.task, today) }}</span>
            </template>
            <template #actions>
              <button v-if="item.notification?.canConfirm" type="button" class="dashboard-button dashboard-primary-button dashboard-notice-confirm"
                :disabled="busy || suspended || previousResults" :aria-label="`确认已读：${item.notification.reason}`"
                @click="confirmNotification(item)">{{ confirmingId === item.notification.id ? '正在确认…' : '确认已读' }}</button>
              <span v-else-if="item.notification?.confirmedAt" class="dashboard-confirmed"><CircleCheck :size="14" aria-hidden="true" />已确认</span>
              <button v-if="item.presentation.action" type="button" class="dashboard-button dashboard-primary-button"
                :disabled="!canOpenTask(item.task) || previousResults" @click="openTask(item.task)">{{ item.presentation.action }}</button>
              <button v-if="item.reminder?.canRespond" type="button" class="dashboard-button dashboard-primary-button"
                :disabled="busy || suspended || previousResults" @click="reminderAction(item.reminder, 'progress', $event)">确认进度</button>
            </template>
          </TaskDashboardRow>
        </ul>
        <footer v-if="!reminderView && dashboard && (dashboard.page > 1 || dashboard.hasMore)" class="dashboard-pagination" aria-label="任务分页">
          <span>第 {{ dashboard.page }} 页 · 共 {{ dashboard.total }} 项</span>
          <button type="button" class="dashboard-button" :disabled="loading || protectedDraft || dashboard.page <= 1" @click="changePage(dashboard.page - 1)">上一页</button>
          <button type="button" class="dashboard-button" :disabled="loading || protectedDraft || !dashboard.hasMore" @click="changePage(dashboard.page + 1)">下一页</button>
        </footer>
      </section>

      <aside class="dashboard-calendar dashboard-panel" aria-label="任务日历">
        <header class="dashboard-panel-heading"><div class="dashboard-panel-title"><h2><CalendarDays :size="17" aria-hidden="true" />日历</h2><p>点击日期，查看当天安排的任务</p></div></header>
        <TaskDashboardCalendar :start-date="calendarStart" :selected-date="selectedDate" :today="today"
          :task-counts="calendarTaskCounts" :counts-loaded="Boolean(calendarWorkspace)" :disabled="reminderSaving || suspended"
          @browse="browseCalendar" @select="selectCalendarDate" />
        <div class="dashboard-schedule-heading"><h3>{{ selectedDateLabel }}</h3><span v-if="calendarWorkspace && selectedDate" class="dashboard-total">{{ scheduledTasks.length }} 项</span></div>
        <div class="dashboard-schedule-body" :aria-busy="calendarLoading" aria-live="polite">
          <div v-if="calendarError" class="dashboard-error" role="alert"><span>{{ calendarError }}</span><button type="button" :disabled="calendarLoading || protectedDraft || suspended" @click="loadCalendar">重新读取</button></div>
          <div v-else-if="!owner" class="dashboard-empty">登录后查看任务排期。</div>
          <div v-else-if="calendarLoading" class="dashboard-empty" role="status">正在读取排期…</div>
          <div v-else-if="!selectedDate" class="dashboard-empty"><CalendarDays :size="28" aria-hidden="true" /><strong>选择一天，查看工作安排</strong><span>展示工作计划中已安排的任务</span></div>
          <div v-else-if="calendarWorkspace && !scheduledTasks.length" class="dashboard-empty" role="status"><CalendarDays :size="28" aria-hidden="true" /><strong>当天暂无排期任务</strong><span>可在工作计划中安排任务</span></div>
          <ul v-else-if="scheduledTasks.length" class="dashboard-schedule-list" aria-label="当天排期任务">
            <li v-for="task in scheduledTasks" :key="task.id" :data-calendar-task-id="task.id">
              <button type="button" :disabled="reminderSaving || task.canViewDetails === false || task.detailsRedacted" :aria-label="`查看排期任务：${task.content}`" @click="openTask(task)">
                <span class="dashboard-schedule-title">{{ task.content }}<ChevronRight :size="14" aria-hidden="true" /></span>
                <span class="dashboard-schedule-meta"><span :class="['dashboard-state', `is-${stateMeta(task).cardTone}`]">{{ taskWorkflowDisplayLabel(task, today) }}</span><span>{{ assigneeLabel(task) }}</span><span v-if="deadlineLabel(task)" :class="['dashboard-deadline', `tone-${deadlineLabel(task).tone}`]">{{ deadlineLabel(task).label }}</span></span>
              </button>
            </li>
          </ul>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
/* The mind map needs a wide shell; this desktop page sizes to the viewport. */
:global(.task-app-shell.task-app-shell-desktop:has(.task-dashboard)) { min-width: 0; }
.task-dashboard {
  --dashboard-gap: 16px;
  --dashboard-page-inset: 16px;
  --dashboard-panel-inset: 18px;
  --dashboard-row-inset: 16px;
  --dashboard-control-height: 34px;
  --dashboard-events-max-height: clamp(180px, 34vh, 320px);
  --dashboard-radius: var(--task-radius);
  --mvp-bg: var(--task-bg);
  --mvp-surface: var(--task-surface);
  --mvp-line: var(--task-border);
  --mvp-ink: var(--task-text);
  --mvp-muted: var(--task-muted);
  --mvp-accent: var(--task-primary);
  --mvp-accent-soft: var(--task-primary-soft);
  --mvp-danger: var(--task-danger);
  display: flex; flex: 1; flex-direction: column; gap: var(--dashboard-gap);
  height: 100%; min-width: 0; min-height: 0; overflow: auto;
  padding: var(--dashboard-page-inset); background: var(--mvp-bg); color: var(--mvp-ink); font-size: 13px;
}
.dashboard-panel-heading, .dashboard-pagination, .dashboard-list-toolbar { display: flex; align-items: center; }
.dashboard-button { display: inline-flex; flex: none; align-items: center; justify-content: center; gap: 6px; min-height: var(--dashboard-control-height); padding: 5px 12px; border: 1px solid var(--mvp-line); border-radius: var(--dashboard-radius); background: var(--mvp-surface); color: var(--task-body); font: inherit; cursor: pointer; }
.dashboard-button:hover:not(:disabled) { border-color: var(--task-primary); color: var(--mvp-accent); background: var(--mvp-accent-soft); }
.task-dashboard button:disabled { cursor: default; opacity: .5; }
.task-dashboard button:focus-visible, .dashboard-search:focus-within { outline: 2px solid var(--mvp-accent); outline-offset: 2px; }
.dashboard-columns { display: grid; flex: 1; grid-template-columns: minmax(0, 1fr) clamp(300px, 34%, 440px); grid-template-rows: minmax(590px, 1fr); grid-template-areas: "tasks calendar"; gap: var(--dashboard-gap); min-height: 590px; }
.dashboard-tasks { grid-area: tasks; }
.dashboard-workbench-heading { display: none; }
.dashboard-modules { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); flex: none; border-bottom: 1px solid var(--mvp-line); padding: 0 8px; }
.dashboard-module { display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 6px; min-width: 0; min-height: 70px; padding: 12px 6px; border: 0; border-bottom: 2px solid transparent; background: transparent; color: var(--task-muted); font: inherit; font-size: 13px; cursor: pointer; }
.dashboard-module:hover:not(:disabled) { background: var(--task-surface-soft); color: var(--task-primary); }
.dashboard-module.is-selected { color: var(--task-primary); border-bottom-color: var(--task-primary); background: var(--task-primary-soft); }
.dashboard-module-count { min-width: 18px; font-size: 12px; font-variant-numeric: tabular-nums; }
.dashboard-confirmed { display: inline-flex; flex: none; align-items: center; gap: 4px; color: var(--task-muted); font-size: 12px; }
@media (max-width: 1200px) { .dashboard-module { flex-direction: column; gap: 3px; font-size: 12px; } }
.dashboard-calendar { grid-area: calendar; }
.dashboard-panel { display: flex; flex-direction: column; min-width: 0; min-height: 0; border: 1px solid var(--mvp-line); border-radius: var(--dashboard-radius); background: var(--mvp-surface); overflow: hidden; }
.dashboard-panel-heading { justify-content: space-between; gap: 10px; min-height: 70px; flex: none; padding: 12px var(--dashboard-panel-inset); border-bottom: 1px solid var(--mvp-line); }
.dashboard-events-heading { flex-direction: column; align-items: stretch; justify-content: flex-start; gap: 6px; min-height: 0; padding-top: 12px; padding-bottom: 8px; border-bottom: 0; }
.dashboard-events-heading .dashboard-panel-title { flex: none; }
.dashboard-panel-title { min-width: 0; }
.dashboard-panel-heading h2 { display: flex; align-items: center; gap: 8px; margin: 0; font-size: 16px; font-weight: 600; line-height: 24px; }
.dashboard-panel-heading h2 > svg { color: var(--task-body); }
.dashboard-panel-title p { margin: 5px 0 0; color: var(--mvp-muted); font-size: 12px; line-height: 18px; }
.dashboard-total { display: inline-flex; align-items: center; justify-content: center; min-width: 24px; height: 22px; padding: 0 7px; border-radius: 5px; background: var(--task-surface-soft); color: var(--task-muted); font-size: 12px; font-weight: 500; font-variant-numeric: tabular-nums; }
.dashboard-list-toolbar { justify-content: space-between; flex-wrap: wrap; flex: none; gap: 10px; padding: 10px var(--dashboard-panel-inset); border-bottom: 1px solid var(--mvp-line); }
.dashboard-tasks .dashboard-list-toolbar { align-items: stretch; }
.dashboard-tasks .dashboard-quick-filters { flex: 1; }
.dashboard-quick-filters { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.dashboard-quick-filter { display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-height: var(--dashboard-control-height); padding: 4px 8px; border: 1px solid transparent; border-radius: 6px; background: var(--task-surface-soft); color: var(--task-body); font: inherit; font-size: 12px; cursor: pointer; }
.dashboard-quick-filter > span { color: var(--task-muted); font-variant-numeric: tabular-nums; }
.dashboard-quick-filter:hover:not(:disabled), .dashboard-quick-filter.is-selected { border-color: var(--task-border-strong); background: var(--task-primary-soft); color: var(--task-primary); }
.dashboard-quick-filter.is-selected > span { color: inherit; }
.dashboard-search { display: flex; align-self: center; align-items: center; gap: 6px; width: min(180px, 100%); min-width: 0; height: var(--dashboard-control-height); padding: 0 10px; border: 1px solid var(--mvp-line); border-radius: var(--dashboard-radius); color: var(--mvp-muted); }
.dashboard-search input { min-width: 0; width: 100%; height: calc(var(--dashboard-control-height) - 2px); border: 0; outline: 0; background: transparent; color: var(--mvp-ink); font: inherit; font-size: 12px; }
.dashboard-task-list { flex: 1; min-height: 0; overflow: auto; overscroll-behavior: contain; list-style: none; margin: 0; padding: 0; scrollbar-width: thin; }
.dashboard-state { flex: 0 1 auto; min-width: 0; max-width: 100%; overflow: hidden; text-overflow: ellipsis; border: 1px solid var(--task-border); border-radius: 4px; padding: 1px 6px; color: var(--task-muted); background: var(--task-surface-soft); font-size: 11px; line-height: 18px; white-space: nowrap; }
.dashboard-state.is-processing { color: var(--task-tree-task-state-text); background: var(--task-tree-task-chip-surface); border-color: var(--task-tree-task-border); }
.dashboard-state.is-unassigned { color: var(--task-tree-task-unassigned-text); background: var(--task-tree-task-unassigned-chip-surface); border-color: var(--task-tree-task-unassigned-border); }
.dashboard-state.is-pending { color: var(--task-tree-task-pending-text); background: var(--task-tree-task-pending-chip-surface); border-color: var(--task-tree-task-pending-border); }
.dashboard-state.is-acceptance { color: var(--task-tree-task-acceptance-text); background: var(--task-tree-task-acceptance-chip-surface); border-color: var(--task-tree-task-acceptance-border); }
.dashboard-state.is-completion { color: var(--task-tree-task-completion-text); background: var(--task-tree-task-completion-chip-surface); border-color: var(--task-tree-task-completion-border); }
.dashboard-state.is-abandon { color: var(--task-tree-task-abandon-text); background: var(--task-tree-task-abandon-chip-surface); border-color: var(--task-tree-task-abandon-border); }
.dashboard-state.is-intervention { color: var(--task-tree-task-intervention-text); background: var(--task-tree-task-intervention-chip-surface); border-color: var(--task-tree-task-intervention-border); }
.dashboard-state.is-completed { color: var(--task-tree-task-completed-text); background: var(--task-tree-task-completed-chip-surface); border-color: var(--task-tree-task-completed-border); }
.dashboard-state.is-terminated { color: var(--task-tree-task-terminated-text); background: var(--task-tree-task-terminated-chip-surface); border-color: var(--task-tree-task-terminated-border); }
.dashboard-deadline { font-size: 12px; font-variant-numeric: tabular-nums; }
.dashboard-deadline.tone-red { color: var(--task-danger); }
.dashboard-deadline.tone-amber { color: var(--task-warning-text); }
.dashboard-empty { display: flex; flex: 1; flex-direction: column; align-items: center; justify-content: center; gap: 10px; margin: 0; padding: 36px var(--dashboard-row-inset); color: var(--mvp-muted); text-align: center; font-size: 13px; line-height: 20px; }
.dashboard-empty > svg { color: var(--task-border-strong); }
.dashboard-empty strong { color: var(--task-body); font-weight: 500; }
.dashboard-empty > span { font-size: 12px; }
.dashboard-error { display: flex; flex: none; align-items: start; justify-content: space-between; gap: 12px; padding: 12px var(--dashboard-row-inset); background: var(--task-warning-soft); color: var(--task-warning-text); line-height: 20px; }
.dashboard-error button { flex: none; border: 0; padding: 0; background: transparent; color: var(--mvp-accent); font: inherit; cursor: pointer; }
.dashboard-previous { flex: none; margin: 0; padding: 8px var(--dashboard-row-inset); color: var(--mvp-muted); background: var(--task-surface-soft); font-size: 12px; }
.dashboard-pagination { justify-content: flex-end; flex-wrap: wrap; flex: none; gap: 8px; padding: 10px var(--dashboard-row-inset); border-top: 1px solid var(--mvp-line); color: var(--mvp-muted); font-size: 12px; }
.dashboard-pagination > span { margin-right: auto; }
.dashboard-reminder-body { display: flex; flex: 1; flex-direction: column; min-height: 0; overflow: auto; overscroll-behavior: contain; scrollbar-width: thin; }
.dashboard-event-filters { display: flex; flex-wrap: wrap; gap: 6px; min-width: 0; }
.dashboard-event-filter { display: inline-flex; align-items: center; gap: 6px; min-height: var(--dashboard-control-height); padding: 4px 10px; border: 1px solid transparent; border-radius: 6px; background: transparent; color: var(--task-body); font: inherit; font-size: 12px; cursor: pointer; }
.dashboard-event-filter > span { font-variant-numeric: tabular-nums; color: var(--task-muted); }
.dashboard-event-filter:hover:not(:disabled), .dashboard-event-filter.is-selected { color: var(--task-primary); background: var(--task-primary-soft); }
.dashboard-event-filter.is-selected > span { color: inherit; }
.dashboard-reminder-list { display: grid; align-content: start; margin: 0; padding: 0; list-style: none; }
.dashboard-event-title { color: var(--task-text); font-size: 14px; line-height: 22px; overflow-wrap: anywhere; }
.dashboard-event-description { color: var(--task-muted); font-size: 12px; line-height: 18px; }
.dashboard-load-more { flex: none; width: 100%; min-height: 36px; border: 0; background: var(--task-surface-soft); color: var(--task-primary); font: inherit; font-size: 12px; cursor: pointer; }
.dashboard-schedule-heading { display: flex; flex: none; align-items: center; justify-content: space-between; gap: 8px; min-height: 48px; padding: 10px var(--dashboard-panel-inset); border-top: 1px solid var(--task-border); border-bottom: 1px solid var(--task-border); background: var(--task-surface-soft); }
.dashboard-schedule-heading h3 { margin: 0; font-size: 13px; font-weight: 600; line-height: 20px; }
.dashboard-schedule-body { display: flex; flex: 1; flex-direction: column; min-height: 150px; overflow: auto; overscroll-behavior: contain; scrollbar-width: thin; }
.dashboard-schedule-body .dashboard-empty { padding: 24px var(--dashboard-panel-inset); }
.dashboard-schedule-list { margin: 0; padding: 0; list-style: none; }
.dashboard-schedule-list li + li { border-top: 1px solid var(--task-border); }
.dashboard-schedule-list button { display: block; width: 100%; padding: 14px var(--dashboard-panel-inset); border: 0; background: transparent; color: inherit; text-align: left; font: inherit; cursor: pointer; }
.dashboard-schedule-list button:hover:not(:disabled) { background: var(--task-primary-soft); }
.dashboard-schedule-title { display: flex; align-items: start; gap: 8px; overflow-wrap: anywhere; font-size: 13px; line-height: 21px; }
.dashboard-schedule-title > svg { flex: none; margin-top: 3px; margin-left: auto; color: var(--task-muted); }
.dashboard-schedule-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-top: 8px; color: var(--task-muted); font-size: 12px; }
.dashboard-primary-button { border-color: var(--task-primary); background: var(--task-primary); color: var(--task-surface); }
.dashboard-primary-button:hover:not(:disabled) { border-color: var(--task-primary-strong); background: var(--task-primary-strong); color: var(--task-surface); }
@media (max-width: 1200px) {
  .task-dashboard { --dashboard-panel-inset: 14px; --dashboard-row-inset: 14px; --dashboard-gap: 12px; }
  .dashboard-columns { grid-template-columns: minmax(0, 1fr) 300px; }
  .dashboard-search { width: 100%; }
  .dashboard-event-filters { gap: 4px; }
  .dashboard-event-filter { padding: 4px 6px; }
}
@media (max-width: 760px) {
  .dashboard-columns { flex: none; grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(520px, 70vh) minmax(600px, auto); grid-template-areas: "tasks" "calendar"; }
}
/* Desktop workbench: one title and a compact, text-only navigation row.
   The existing small-screen presentation remains independent. */
@media (min-width: 761px) {
  .dashboard-tasks {
    --dashboard-panel-inset: 24px;
    --dashboard-row-inset: var(--dashboard-panel-inset);
    --dashboard-title-top: 22px;
    --dashboard-tabs-gap: 26px;
    --dashboard-tab-height: 32px;
    --dashboard-tab-marker-width: 20px;
    --dashboard-tab-marker-height: 3px;
  }
  .dashboard-workbench-heading { display: block; flex: none; padding: var(--dashboard-title-top) var(--dashboard-panel-inset) 12px; }
  .dashboard-workbench-heading h2 { display: flex; align-items: center; gap: 8px; margin: 0; color: var(--task-text); font-size: 16px; font-weight: 600; line-height: 24px; }
  .dashboard-workbench-heading h2 > svg { flex: none; color: var(--task-body); }
  .dashboard-current-section { display: none; }
  .dashboard-modules { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-start; gap: 0 var(--dashboard-tabs-gap); padding: 0 var(--dashboard-panel-inset) 8px; border-bottom: 0; }
  .dashboard-module { position: relative; flex: none; flex-direction: row; flex-wrap: nowrap; gap: 3px; min-height: var(--dashboard-tab-height); padding: 0 0 6px; border: 0; border-radius: 0; background: transparent; color: var(--task-muted); font-size: 14px; line-height: 22px; white-space: nowrap; }
  .dashboard-module > svg { display: none; }
  .dashboard-module:hover:not(:disabled) { background: transparent; color: var(--task-primary); }
  .dashboard-module.is-selected { background: transparent; color: var(--task-text); font-weight: 600; }
  .dashboard-module::after { content: ""; position: absolute; left: 50%; bottom: var(--dashboard-tab-marker-height); width: var(--dashboard-tab-marker-width); height: var(--dashboard-tab-marker-height); transform: translateX(-50%); border-radius: var(--dashboard-tab-marker-height); background: transparent; }
  .dashboard-module.is-selected::after { background: var(--task-primary); }
  .dashboard-module-count { min-width: 0; color: inherit; font-size: 12px; font-weight: 400; }
  .dashboard-module-count::before { content: "("; }
  .dashboard-module-count::after { content: ")"; }
  .dashboard-tasks .dashboard-list-toolbar { gap: 10px; padding-top: 8px; padding-bottom: 14px; border-bottom-color: var(--task-surface-soft); }
  .dashboard-tasks .dashboard-search { margin-left: auto; }
}
@media (min-width: 761px) and (max-width: 1200px) {
  .dashboard-tasks { --dashboard-panel-inset: 18px; --dashboard-tabs-gap: 16px; }
  .dashboard-module { font-size: 13px; }
}
</style>
