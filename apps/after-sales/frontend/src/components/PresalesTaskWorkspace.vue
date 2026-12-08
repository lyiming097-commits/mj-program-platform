<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import { Download, Plus, RotateCcw, Search } from "@lucide/vue";
import { PlatformSearchSelect, PlatformSelect, loginSessionIdentityKey } from "@platform-ui";
import { taskApi, taskError, TASK_GROUPS, TASK_PERIODS, choices, shanghaiDate } from "@/presalesTasksApi";
import "@/presales-tasks.css";
import PresalesTaskDrawer from "@/components/PresalesTaskDrawer.vue";
import ModalShell from "@/components/ModalShell.vue";

const props = defineProps({ session: { type: Object, default: null }, active: { type: Boolean, default: true }, suspended: Boolean });
const emit = defineEmits(["dirty-change", "busy-change", "open-project"]);
const drawerRef = ref(null);
const initialTab = ref("info");
const summaryView = ref(false);
const today = shanghaiDate();
const defaults = { search: "", projectId: "", status: "", priority: "", assigneeUserId: "", category: "", urgency: "",
  page: 1, pageSize: 20, period: "week", year: Number(today.slice(0,4)), month: Number(today.slice(5,7)),
  quarter: Math.ceil(Number(today.slice(5,7))/3), groupBy: "category" };
const state = reactive({ ...defaults });
const directory = ref(null);
const data = ref(null), stats = ref(null), options = ref(null), loading = ref(false), exporting = ref(false);
const error = ref(""), notice = ref(""), drawerOpen = ref(false), selectedId = ref(null), drawerBusy = ref(false);
const pendingCardAction = ref(null);
const transitioningTaskId = ref(""), remindingTaskId = ref("");
const reminderTip = ref(null);
const REMINDER_TIP_DURATION_MS = 2000;
let reminderTipTimer;
const reminderRequestIds = new Map();
const identity = computed(() => loginSessionIdentityKey(props.session));
let sequence = 0, queryTimer, pageTimer, disposed = false, restoring = false;
const rows = computed(() => data.value?.items || []);
const total = computed(() => Number(data.value?.total || 0));
const pages = computed(() => Math.max(1, Math.ceil(total.value / state.pageSize)));
const summary = computed(() => stats.value?.summary);
const metricItems = computed(() => [
  ["任务总数", summary.value?.taskCount, "项"], ["已完成", summary.value?.completedCount, "项"],
  ["进行中", summary.value?.inProgressCount, "项"], ["待审核", summary.value?.pendingReviewCount, "项"],
  ["完成率", summary.value?.completionRate, "%"],
  ["总工时", summary.value?.actualHours, "h"],
]);
const projectOptions = computed(() => (options.value?.projects || []).map(p => ({ value: String(p.id), label: p.name })));
const centerPeriods = [{value:"week",label:"本周"},{value:"month",label:"本月"},{value:"quarter",label:"本季度"},{value:"year",label:"本年"},{value:"all",label:"全部"}];
const centerGroups = [{value:"category",label:"按职能"},{value:"assignee",label:"按负责人"},{value:"project",label:"按项目"},{value:"nature",label:"按项目性质"}];
const functions = ["方案设计","概念方案","效果图方案","视觉方案","施工图","强弱电","投标配合","实施过程配合","验收竣工"];
const filterItems = computed(() => [
  {key:"category",label:"职能",all:"全部职能",values:functions.map(value=>({value,label:value}))},
  {key:"projectId",label:"项目",all:"全部项目",values:projectOptions.value},
  {key:"status",label:"状态",all:"全部状态",values:[...choices(options.value?.statuses).filter(p=>!["paused","cancelled"].includes(p.value)),{value:"rejected",label:"已打回"}]},
  {key:"assigneeUserId",label:"负责人",all:"全部人员",values:(directory.value?.items || []).map(p=>({value:p.userId,label:p.name,pinyin:p.pinyin,pinyinInitials:p.pinyinInitials}))},
]);
const periodLabel = computed(() => {
  if ((stats.value?.period || displayedQuery.value.period) === "all") return "周期：全部";
  if (!stats.value?.startDate || !stats.value?.endDateExclusive) return "周期：" + (centerPeriods.find(p=>p.value===displayedQuery.value.period)?.label || "");
  const end = new Date(stats.value.endDateExclusive + "T00:00:00Z"); end.setUTCDate(end.getUTCDate()-1);
  return "周期：" + stats.value.startDate.replaceAll("-", ".") + " ~ " + end.toISOString().slice(0,10).replaceAll("-", ".");
});
function restore() {
  restoring = true;
  const q = new URLSearchParams(window.location.search);
  Object.entries(defaults).forEach(([key, value]) => {
    const raw = q.get("task" + key[0].toUpperCase() + key.slice(1));
    state[key] = raw === null ? value : typeof value === "number" ? Number(raw) || value : raw;
  });
  state.page = Math.max(1, Math.min(100000, Math.trunc(state.page)));
  state.pageSize = [20,50,100].includes(state.pageSize) ? state.pageSize : 20;
  state.year = Math.max(1900, Math.min(9998, Math.trunc(state.year)));
  state.month = Math.max(1, Math.min(12, Math.trunc(state.month)));
  state.quarter = Math.max(1, Math.min(4, Math.trunc(state.quarter)));
  if (![...centerPeriods,...TASK_PERIODS].some(p => p.value === state.period)) state.period = defaults.period;
  if (!TASK_GROUPS.some(p => p.value === state.groupBy)) state.groupBy = defaults.groupBy;
  restoring = false;
}
function writeLocation() {
  const url = new URL(window.location.href);
  for (const [key,value] of Object.entries({ ...applied.value, page:state.page, pageSize:state.pageSize })) {
    const name = "task" + key[0].toUpperCase() + key.slice(1);
    if (String(value) === String(defaults[key])) url.searchParams.delete(name);
    else url.searchParams.set(name, String(value));
  }
  window.history.replaceState(window.history.state, "", url);
}
restore();
const applied = ref({ ...state });
const displayedQuery = ref({ ...state });
const groupLabel = computed(() => ({ category:"职能", assignee:"负责人", project:"项目", nature:"项目性质" })[stats.value?.groupBy || displayedQuery.value.groupBy] || "分组");
const statisticGroups = computed(() => (stats.value?.groups || []).filter(group => Number(group.taskCount) > 0));
function params() { return { ...(applied.value || state), page:state.page, pageSize:state.pageSize, search:(applied.value || state).search.trim() }; }
function queryTasks() {
  window.clearTimeout(queryTimer); window.clearTimeout(pageTimer);
  restoring=true; state.page = 1; restoring=false;
  applied.value = { ...state }; writeLocation(); void load();
}
function changeGroupBy(groupBy) {
  if (!TASK_GROUPS.some(item => item.value === groupBy) || groupBy === state.groupBy) return;
  state.groupBy = groupBy;
}
async function load() {
  if (!props.active || disposed) return;
  const seq = ++sequence, who = identity.value;
  loading.value = true; error.value = "";
  try {
    const query = params();
    displayedQuery.value = { ...query };
    stats.value = null;
    const result = await Promise.allSettled([taskApi.list(query), taskApi.statistics(query), taskApi.options(), directory.value ? Promise.resolve(directory.value) : taskApi.employees()]);
    if (disposed || seq !== sequence || who !== identity.value || !props.active) return;
    [data.value, stats.value, options.value, directory.value] = result.map(r => r.status === "fulfilled" ? r.value : null);
    const failed = result.find(r => r.status === "rejected");
    if (failed) error.value = taskError(failed.reason);
    if (state.page > pages.value) state.page = pages.value;
  } catch (reason) {
    if (seq !== sequence || who !== identity.value || disposed) return;
    error.value = taskError(reason); data.value = stats.value = options.value = directory.value = null;
  } finally { if (seq === sequence) loading.value = false; }
}
function scheduleQuery() {
  if (restoring) return;
  window.clearTimeout(queryTimer); window.clearTimeout(pageTimer);
  restoring = true; state.page = 1; restoring = false;
  if (!props.active) { applied.value = { ...state }; writeLocation(); return; }
  sequence++; loading.value = true; error.value = "";
  queryTimer = window.setTimeout(() => {
    applied.value = { ...state, search: applied.value.search };
    writeLocation(); void load();
  }, 120);
}
function queueLoad() {
  sequence++; loading.value = true; error.value = "";
  window.clearTimeout(pageTimer);
  pageTimer = window.setTimeout(() => { writeLocation(); void load(); }, 250);
}
watch(() => [state.projectId, state.status, state.priority, state.assigneeUserId, state.category, state.urgency,
  state.period, state.year, state.month, state.quarter, state.groupBy], (next, previous) => {
  if (!restoring && next.some((value, index) => value !== previous[index])) scheduleQuery();
}, { flush:"sync" });
watch(() => state.pageSize, () => { if (!restoring) { state.page=1; queueLoad(); } });
watch(() => state.page, () => { if (!restoring) queueLoad(); }, { flush:"sync" });
watch(() => props.active, active => {
  if (!active && queryTimer) { applied.value = { ...state, search: applied.value.search }; writeLocation(); }
  window.clearTimeout(queryTimer); window.clearTimeout(pageTimer); sequence++; loading.value = false;
  if (active) void load();
  else { closeInactiveDrawer(); clearReminderTip(); }
}, { immediate: true });
function closeInactiveDrawer() {
  if (!props.active && !drawerBusy.value && !drawerRef.value?.isDirty()) drawerOpen.value = false;
}
watch(drawerBusy, closeInactiveDrawer);
watch(() => drawerBusy.value || exporting.value || Boolean(remindingTaskId.value), value => emit("busy-change", value));
function relayDrawerBusy(value) { drawerBusy.value = value; }
watch(identity, () => {
  window.clearTimeout(queryTimer); window.clearTimeout(pageTimer);
  sequence++; data.value = stats.value = options.value = directory.value = null; error.value = notice.value = "";
  remindingTaskId.value = ""; clearReminderTip();
  drawerRef.value?.discard(); drawerOpen.value = false;
  if (props.active) void load();
});
function onPopstate() {
  if (!props.active || drawerRef.value?.isDirty()) return;
  restore(); applied.value={...state}; void load();
}
window.addEventListener("popstate", onPopstate);
function open(id = null, tab = "info") {
  summaryView.value = tab === "info" && rows.value.some(row => String(row.id) === String(id) && row.status === "in_progress");
  initialTab.value=tab; selectedId.value = id; drawerOpen.value = true; notice.value = "";
}
function taskSchedule(row) {
  if (row.plannedStartDate && row.plannedEndDate) return `${row.plannedStartDate} ~ ${row.plannedEndDate}`;
  if (row.plannedStartDate) return `从 ${row.plannedStartDate} 开始`;
  if (row.plannedEndDate) return `截止 ${row.plannedEndDate}`;
  return "未安排时间";
}
function resetFilters() {
  Object.assign(state, defaults); queryTasks();
}
function changed(message) { notice.value = message; void load(); }
function taskCardActions(row) {
  if (row.abilities?.canTransition === false) return [];
  if (row.status === "not_started") return [{ action: "start", label: "开始任务" }, { action: "cancel", label: "取消任务" }];
  if (row.status === "in_progress") return [];
  if (row.status === "paused") return [{ action: "resume", label: "继续任务" }, { action: "cancel", label: "取消任务" }];
  if (row.status === "pending_review" && row.currentReviewSubmittedBy === String(props.session?.userId || "")) {
    return [{ action: "withdraw", label: "撤回审核" }];
  }
  if (["completed", "cancelled"].includes(row.status)) return [{ action: "reopen", label: "重新打开" }];
  return [];
}
function askCardAction(row, action) {
  if (transitioningTaskId.value || !taskCardActions(row).some(item => item.action === action)) return;
  const label = taskCardActions(row).find(item => item.action === action)?.label || "更新任务";
  pendingCardAction.value = { id: row.id, title: row.title, action, label };
}
async function confirmCardAction() {
  const pending = pendingCardAction.value;
  if (!pending || transitioningTaskId.value) return;
  const who = identity.value;
  const row = rows.value.find(item => String(item.id) === String(pending.id));
  if (!row) { pendingCardAction.value = null; return; }
  transitioningTaskId.value = String(pending.id); error.value = ""; notice.value = "";
  try {
    await taskApi.transition(pending.id, { expectedRevision: row.revision, action: pending.action });
    if (who !== identity.value || disposed) return;
    pendingCardAction.value = null;
    notice.value = `${pending.title}：${pending.label}成功`;
    await load();
  } catch (reason) {
    if (who === identity.value) { pendingCardAction.value = null; error.value = taskError(reason); }
  } finally {
    if (who === identity.value) transitioningTaskId.value = "";
  }
}
function clearReminderTip() {
  window.clearTimeout(reminderTipTimer);
  reminderTip.value = null;
}
function showReminderTip(message, tone = "success") {
  clearReminderTip();
  reminderTip.value = { message, tone };
  reminderTipTimer = window.setTimeout(clearReminderTip, REMINDER_TIP_DURATION_MS);
}
async function remind(row) {
  if (remindingTaskId.value || !row?.assigneeUserId || ["completed", "cancelled"].includes(row.status)) return;
  const who = identity.value, taskId = String(row.id);
  const storageKey = `mj-presales-reminder:${who}:${taskId}`;
  let messageRequestId = reminderRequestIds.get(storageKey) || "";
  try { messageRequestId ||= sessionStorage.getItem(storageKey) || ""; } catch { /* session storage can be disabled */ }
  if (!messageRequestId) {
    messageRequestId = crypto.randomUUID();
    reminderRequestIds.set(storageKey, messageRequestId);
    try { sessionStorage.setItem(storageKey, messageRequestId); } catch { /* in-memory retry still works */ }
  }
  remindingTaskId.value = taskId; error.value = ""; notice.value = ""; clearReminderTip();
  try {
    const result = await taskApi.remind(row.id, { messageRequestId, expectedRevision: row.revision });
    if (who !== identity.value || disposed) return;
    reminderRequestIds.delete(storageKey);
    try { sessionStorage.removeItem(storageKey); } catch { /* ignore storage restrictions */ }
    const recipientName = result.recipientName || row.assigneeName || "";
    if (props.active) showReminderTip(result.notificationStatus === "accepted"
      ? `已向负责人 ${recipientName} 发送催办提醒。`
      : `已向负责人 ${recipientName} 提交催办提醒。`);
  } catch (reason) {
    if (who === identity.value && !disposed) {
      if (reason.code === "REVISION_CONFLICT") {
        reminderRequestIds.delete(storageKey);
        try { sessionStorage.removeItem(storageKey); } catch { /* ignore storage restrictions */ }
      }
      if (props.active) showReminderTip(Number(reason?.status) === 404
        ? "催办服务尚未上线，暂时无法发送提醒。"
        : reason?.message || "催办发送失败，请稍后重试。", "error");
    }
  } finally {
    if (who === identity.value) remindingTaskId.value = "";
  }
}
async function exportCsv() {
  if (exporting.value) return;
  const who = identity.value;
  exporting.value = true; error.value = "";
  try {
    const response = await taskApi.export(params());
    const blob = await response.blob();
    if (who !== identity.value || disposed) return;
    const url = URL.createObjectURL(blob), anchor = document.createElement("a");
    anchor.href = url; anchor.download = "售前任务.csv"; document.body.append(anchor); anchor.click(); anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    notice.value = "任务 CSV 已导出";
  } catch (reason) { if (who === identity.value) error.value = taskError(reason); }
  finally { exporting.value = false; }
}
// Match the starter table's drag and keyboard contract; controls keep their own gestures.
function startTableDrag(event) {
  const el = event.currentTarget;
  el.dataset.dragged = "false";
  if (event.button !== 0 || event.target.closest('button,input,textarea,select,a,[contenteditable],[role="option"]')) return;
  el.dataset.isDown = "true";
  el.dataset.startX = String(event.pageX); el.dataset.scrollLeft = String(el.scrollLeft);
}
function moveTableDrag(event) {
  const el = event.currentTarget;
  if (el.dataset.isDown !== "true") return;
  const distance = event.pageX - Number(el.dataset.startX);
  if (Math.abs(distance) <= 5) return;
  el.dataset.dragged = "true"; event.preventDefault();
  el.scrollLeft = Number(el.dataset.scrollLeft) - distance;
}
function endTableDrag(event) { event.currentTarget.dataset.isDown = "false"; }
function suppressDraggedClick(event) {
  if (event.currentTarget.dataset.dragged !== "true") return;
  event.currentTarget.dataset.dragged = "false"; event.preventDefault(); event.stopPropagation();
}
function scrollTableByKeyboard(event) {
  if (event.target !== event.currentTarget || !["ArrowLeft","ArrowRight"].includes(event.key)) return;
  event.preventDefault(); event.currentTarget.scrollLeft += event.key === "ArrowRight" ? 120 : -120;
}
const tableScrollEvents = { mousedown:startTableDrag, mousemove:moveTableDrag, mouseup:endTableDrag, mouseleave:endTableDrag, keydown:scrollTableByKeyboard };
onBeforeUnmount(() => { disposed = true; sequence++; clearReminderTip(); window.clearTimeout(queryTimer); window.clearTimeout(pageTimer); window.removeEventListener("popstate", onPopstate); });
defineExpose({ discard() { drawerRef.value?.discard(); drawerOpen.value = false; }, isDirty: () => drawerRef.value?.isDirty() });
</script>

<template>
  <div class="as-page as-task-workspace">
    <header class="as-page-head">
      <div><h1>任务中心</h1><p>按职能分类（概念方案 / 效果图 / 视觉 / 施工图 / 强弱电 / 投标 / 实施 / 验收竣工）多维统计</p></div>
      <div class="as-task-actions">
        <button class="as-button as-button--secondary" type="button" :disabled="loading || !data || exporting" @click="exportCsv"><Download />{{ exporting ? '正在导出…' : '导出任务 CSV' }}</button>
        <button class="as-button as-button--primary" type="button" :disabled="!options || loading" @click="open()"><Plus />发布任务</button>
      </div>
    </header>
    <p v-if="notice" role="status" class="as-task-success">{{ notice }}</p>
    <div v-if="error" class="as-alert as-alert--error" role="alert"><span>{{ error }}</span><button class="as-button as-button--secondary" type="button" @click="load"><RotateCcw />重试</button></div>
    <form class="as-panel as-task-filters" aria-label="任务筛选" @submit.prevent="queryTasks">
      <label class="as-task-field"><span>统计周期</span><PlatformSelect v-model="state.period" :options="centerPeriods" aria-label="统计周期" /></label>
      <label class="as-task-field"><span>分组维度</span><PlatformSelect :model-value="state.groupBy" :options="centerGroups" aria-label="分组维度" @update:model-value="changeGroupBy" /></label>
      <label class="as-task-field"><span>任务名称</span><input v-model="state.search" type="search" aria-label="任务名称" placeholder="关键词"></label>
      <label v-for="filter in filterItems" :key="filter.key" class="as-task-field"><span>{{ filter.label }}</span>
        <PlatformSearchSelect :model-value="state[filter.key]" size="filter" :aria-label="'筛选' + filter.label" :options="[{value:'',label:filter.all}, ...filter.values]" :clearable="false" :disabled="!options" @update:model-value="state[filter.key] = $event" />
      </label>
      <div class="as-task-query-actions"><button class="as-button as-button--primary" type="submit"><Search />查询</button><button class="as-button as-button--secondary" type="button" @click="resetFilters">重置</button></div>
    </form>
    <section class="as-panel as-task-statistics" aria-labelledby="as-task-statistics-title" :aria-busy="loading">
      <div class="as-panel-head"><h2 id="as-task-statistics-title">任务统计</h2><span class="as-task-period">{{ periodLabel }} · 共 {{ summary?.taskCount ?? '—' }} 项</span></div>
      <dl class="as-task-metrics"><div v-for="[label,value,unit] in metricItems" :key="label"><dt>{{ label }}</dt><dd>{{ loading ? '…' : value ?? '—' }}<small v-if="!loading && value != null">{{ unit }}</small></dd></div></dl>
      <p v-if="stats?.unplannedCount" class="as-task-note">另有 {{ stats.unplannedCount }} 项任务未设置计划开始日期，未计入本期统计。</p>
      <div class="as-task-table-scroll" tabindex="0" role="region" aria-label="任务统计表，可横向滚动" v-on="tableScrollEvents" @click.capture="suppressDraggedClick">
        <table class="as-template-table" aria-label="任务多维统计"><thead><tr><th scope="col">{{ groupLabel }}</th><th scope="col">任务数</th><th scope="col">进行中</th><th scope="col">已完成</th><th scope="col">完成率</th><th scope="col">工时（小时）</th></tr></thead>
          <tbody><tr v-for="group in loading ? [] : statisticGroups" :key="group.key"><th scope="row">{{ group.label }}</th><td>{{ group.taskCount }}</td><td>{{ group.inProgressCount }}</td><td>{{ group.completedCount }}</td><td>{{ group.completionRate }}%</td><td>{{ group.actualHours }}</td></tr>
            <tr v-if="loading || !statisticGroups.length"><td colspan="6" class="as-task-empty">{{ loading ? '正在读取统计…' : stats ? '本期暂无符合条件的任务' : '统计尚未加载' }}</td></tr></tbody>
          <tfoot v-if="!loading && summary"><tr><th scope="row">合计</th><td>{{ summary.taskCount }}</td><td>{{ summary.inProgressCount }}</td><td>{{ summary.completedCount }}</td><td>{{ summary.completionRate }}%</td><td>{{ summary.actualHours }}</td></tr></tfoot></table>
      </div>
      <p v-if="!loading && stats" class="as-task-note">按计划开始日期归属周期，工时为所选任务的累计有效工时。<template v-if="groupLabel === '项目性质'">多性质任务分别计入对应分组，合计按任务去重。</template></p>
    </section>
    <section class="as-task-list" aria-label="售前任务卡片" :aria-busy="loading">
      <p v-if="loading || !rows.length" class="as-task-cards-empty" role="status">{{ loading ? '正在读取任务…' : data ? '暂无符合条件的任务，可调整筛选或发布任务。' : '任务尚未加载' }}</p>
      <div v-else class="as-task-cards" aria-label="任务卡片列表">
        <article v-for="row in rows" :key="row.id" class="as-task-card" :data-status="row.status" :data-priority="row.priority">
          <header class="as-task-card-head">
            <div class="as-task-card-title-wrap"><button class="as-task-card-title" type="button" @click="open(row.id)">{{ row.title }}</button><small>{{ row.code }}</small></div>
            <span class="as-task-badge" :data-state="row.status">{{ row.statusLabel }}</span>
          </header>
          <p v-if="row.description" class="as-task-card-description">{{ row.description }}</p>
          <div class="as-task-card-tags" aria-label="任务标签">
            <span class="as-task-card-tag">{{ row.category }}</span>
            <span v-if="row.archiveCount" class="as-task-card-tag as-task-card-tag--attachment">{{ row.archiveCount }} 个附件</span>
            <span class="as-task-card-tag as-task-card-tag--priority" :data-priority="row.priority">优先级 {{ row.priorityLabel }}</span>
            <span v-if="row.overdueDays > 0" class="as-task-card-tag as-task-card-tag--overdue">{{ row.deadlineLabel }}</span>
          </div>
          <dl class="as-task-card-meta">
            <div><dt>项目</dt><dd :title="row.projectName">{{ row.projectName }}</dd></div>
            <div><dt>负责人</dt><dd :title="row.assigneeName">{{ row.assigneeName || '未分派' }}</dd></div>
            <div><dt>审核人</dt><dd :title="row.reviewerName">{{ row.requiresReview ? row.reviewerName || '未指定' : '无需审核' }}</dd></div>
            <div><dt>计划</dt><dd :class="{'as-task-late':row.overdueDays>0}" :title="taskSchedule(row)">{{ taskSchedule(row) }}</dd></div>
            <div class="as-task-card-hours"><dt>工时</dt><dd>{{ row.actualHours }} h</dd></div>
          </dl>
          <footer class="as-task-card-actions">
            <button class="as-button as-button--secondary" type="button" :aria-label="'查看任务：'+row.title" @click="open(row.id)">查看</button>
            <button v-if="row.status !== 'in_progress' && row.requiresReview" class="as-button as-button--secondary" type="button" :aria-label="'查看审核记录：'+row.title" @click="open(row.id,'reviews')">{{ row.status === 'pending_review' && row.reviewerUserId === session?.userId ? '去审核' : '审核记录' }}</button>
            <button v-if="row.status !== 'in_progress' && row.archiveCount" class="as-button as-button--secondary" type="button" :aria-label="'查看存档文件：'+row.title" @click="open(row.id,'files')">查看附件</button>
            <button v-for="action in taskCardActions(row)" :key="action.action" class="as-button as-button--secondary" type="button" :aria-label="action.label+'：'+row.title" :disabled="transitioningTaskId === String(row.id)" @click="askCardAction(row,action.action)">{{ transitioningTaskId === String(row.id) ? '正在处理…' : action.label }}</button>
            <button v-if="row.abilities?.canTransition !== false && !['completed','cancelled'].includes(row.status) && row.assigneeUserId" class="as-button as-button--secondary" type="button" :aria-label="'催办：'+row.title" :disabled="Boolean(remindingTaskId)" @click="remind(row)">{{ remindingTaskId === String(row.id) ? '正在催办…' : '催办' }}</button>
          </footer>
        </article>
      </div>
      <footer class="as-task-pagination"><span>共 {{ total }} 项 · 第 {{ state.page }} / {{ pages }} 页</span><PlatformSelect class="as-task-page-size" :model-value="String(state.pageSize)" :options="[20,50,100].map(n=>({value:String(n),label:n+' 条 / 页'}))" aria-label="每页任务数" @update:model-value="state.pageSize=Number($event)" /><button class="as-button as-button--secondary" type="button" :disabled="loading || state.page <= 1" @click="state.page--">上一页</button><button class="as-button as-button--secondary" type="button" :disabled="loading || state.page >= pages" @click="state.page++">下一页</button></footer>
    </section>
    <PresalesTaskDrawer :initial-tab="initialTab" :summary-view="summaryView" :reminder-busy="Boolean(remindingTaskId)" ref="drawerRef" :open="drawerOpen" :task-id="selectedId" :options="options" :session="session" :suspended="suspended" @close="drawerOpen=false" @changed="changed" @dirty-change="emit('dirty-change',$event)" @busy-change="relayDrawerBusy" @remind="remind" @open-project="emit('open-project',$event)" />
    <ModalShell :open="Boolean(pendingCardAction)" :title="pendingCardAction?.label || '更新任务状态'" :busy="Boolean(transitioningTaskId)" manage-focus @close="pendingCardAction=null">
      <p>确认对「{{ pendingCardAction?.title }}」执行{{ pendingCardAction?.label }}吗？</p>
      <template #footer><button class="as-button as-button--secondary" type="button" :disabled="Boolean(transitioningTaskId)" @click="pendingCardAction=null">取消</button><button class="as-button as-button--primary" type="button" :disabled="Boolean(transitioningTaskId)" @click="confirmCardAction">{{ transitioningTaskId ? '正在处理…' : '确认' }}</button></template>
    </ModalShell>
    <Teleport to="body">
      <div v-if="active && reminderTip" class="as-task-reminder-tip" :role="reminderTip.tone === 'error' ? 'alert' : 'status'" aria-atomic="true">{{ reminderTip.message }}</div>
    </Teleport>
  </div>
</template>

<style scoped>
.as-task-workspace { display:grid; gap:16px; }
.as-task-reminder-tip {
  --tip-edge-offset:24px;
  --tip-max-width:420px;
  position:fixed; left:50%; top:50%; transform:translate(-50%,-50%);
  z-index:var(--mj-layer-feedback,240);
  max-width:min(var(--tip-max-width),calc(100vw - 2 * var(--tip-edge-offset)));
  width:max-content; text-align:center;
  border-radius:8px; padding:12px 18px;
  background:var(--as-text); color:var(--as-panel);
  box-shadow:0 8px 24px rgb(16 24 40 / 18%);
  font-size:13px; line-height:1.5; overflow-wrap:anywhere; pointer-events:none;
}
.as-task-workspace .as-page-head, .as-task-workspace .as-panel { margin-bottom:0; }
.as-task-list { display:grid; min-width:0; align-content:start; }
.as-task-metrics dd small { margin-left:4px; color:var(--as-muted); font-size:12px; font-weight:400; }
.as-task-actions { display:flex; gap:8px; flex-shrink:0; }
.as-task-filters { display:grid; grid-template-columns:repeat(7,minmax(0,1fr)); align-items:start; gap:14px; padding:16px; }
.as-task-field { display:grid; gap:8px; min-width:0; color:var(--as-muted); font-size:12px; }
.as-task-field input { width:100%; min-width:0; height:36px; border:1px solid var(--as-border); border-radius:8px; padding:0 12px; background:var(--as-panel); color:var(--as-text); }
.as-task-query-actions { grid-column:1/-1; display:flex; gap:8px; }
.as-task-statistics tfoot { background:var(--as-soft); font-weight:650; }
.as-task-period { color:var(--as-muted); font-size:12px; }
.as-task-statistics .as-panel-head h2 { border-left:3px solid var(--as-primary); padding-left:10px; }
.as-task-statistics .as-task-table-scroll { margin:0 14px 14px; }
.as-task-statistics td { text-align:right; }
.as-task-statistics thead th:not(:first-child) { text-align:right; }
.as-task-stat-controls { display:flex; flex-wrap:wrap; align-items:center; gap:8px; padding:14px 14px 0; }
.as-task-stat-controls > :first-child { width:340px; }
.as-task-stat-controls > :not(:first-child) { width:140px; }
.as-task-metrics { display:grid; grid-template-columns:repeat(6,minmax(0,1fr)); gap:12px; margin:14px; }
.as-task-metrics > div { border:1px solid var(--as-border); border-radius:8px; background:var(--as-soft); padding:16px; }
.as-task-metrics dt { color:var(--as-muted); font-size:12px; }
.as-task-metrics dd { margin:8px 0 0; font-size:26px; font-weight:750; font-variant-numeric:tabular-nums; }
.as-task-table-scroll { max-height:360px; overflow:auto; scrollbar-width:none; }
.as-task-table-scroll::-webkit-scrollbar { display:none; }
.as-task-table-scroll table { min-width:700px; }
.as-task-table-scroll :is(th,td) { padding:12px 14px; }
.as-task-table-scroll thead th { position:sticky; top:0; z-index:1; background:var(--as-soft); }
.as-task-empty { height:110px; text-align:center; color:var(--as-muted); }
.as-task-late { color:var(--as-danger); }
.as-task-text-button { border:0; background:transparent; color:var(--as-primary); padding:4px; white-space:nowrap; font-size:12px; }
.as-task-cards { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; }
.as-task-card { display:flex; min-width:0; flex-direction:column; gap:9px; padding:12px 14px; border:1px solid var(--as-border); border-left:3px solid var(--as-primary); border-radius:8px; background:var(--as-panel); box-shadow:0 1px 2px rgb(16 24 40 / 4%); }
.as-task-card[data-status="completed"] { border-left-color:var(--as-success); }
.as-task-card[data-status="pending_review"] { border-left-color:#d97706; }
.as-task-card[data-status="paused"] { border-left-color:#64748b; }
.as-task-card[data-status="cancelled"] { border-left-color:var(--as-danger); }
.as-task-card-head { display:flex; min-width:0; align-items:flex-start; justify-content:space-between; gap:10px; }
.as-task-card-title-wrap { display:grid; min-width:0; gap:3px; }
.as-task-card-title { width:fit-content; max-width:100%; border:0; padding:0; background:transparent; color:var(--as-primary); font-size:14px; font-weight:650; line-height:1.45; text-align:left; overflow-wrap:anywhere; }
.as-task-card-title:hover { text-decoration:underline; }
.as-task-card-title-wrap small { color:var(--as-muted); font-size:11px; overflow-wrap:anywhere; }
.as-task-card-description { display:-webkit-box; margin:0; overflow:hidden; color:var(--as-muted); font-size:12px; line-height:1.5; overflow-wrap:anywhere; -webkit-box-orient:vertical; -webkit-line-clamp:2; }
.as-task-card-tags { display:flex; flex-wrap:wrap; align-items:center; gap:6px; }
.as-task-card-meta { display:flex; flex-wrap:wrap; align-items:baseline; gap:7px 16px; margin:0; color:var(--as-muted); font-size:11px; line-height:1.5; }
.as-task-card-meta > div { display:flex; min-width:0; gap:5px; }
.as-task-card-meta dt { flex:none; }
.as-task-card-meta dt::after { content:"："; }
.as-task-card-meta dd { min-width:0; margin:0; color:var(--as-text); overflow-wrap:anywhere; }
.as-task-card-meta > div:first-child dd { max-width:260px; }
.as-task-card-hours dd { font-variant-numeric:tabular-nums; }
.as-task-card-actions { display:flex; flex-wrap:wrap; gap:6px; margin-top:auto; padding-top:8px; border-top:1px dashed var(--as-border); }
.as-task-card-actions .as-button { min-height:32px; padding:5px 10px; font-size:12px; }
.as-task-cards-empty { margin:0; padding:38px 16px; border:1px dashed var(--as-border); border-radius:8px; background:var(--as-panel); color:var(--as-muted); font-size:13px; text-align:center; }
.as-task-pagination { display:flex; justify-content:flex-end; align-items:center; gap:8px; padding:4px 0; font-size:12px; }
.as-task-pagination > span { margin-right:auto; color:var(--as-muted); }
.as-task-pagination > .as-task-page-size { width:132px; flex:0 0 132px; }
.as-task-pagination > button { flex-shrink:0; white-space:nowrap; }
.as-task-pagination > span { white-space:nowrap; }
.as-task-note { margin:0 14px 12px; color:var(--as-muted); font-size:12px; }
.as-task-success { margin:0; color:var(--as-success); font-size:13px; }
@media (max-width:1200px) { .as-task-filters { grid-template-columns:repeat(3,minmax(0,1fr)); } .as-task-actions { flex-wrap:wrap; justify-content:flex-end; } }
@media (max-width:760px) { .as-task-cards { grid-template-columns:minmax(0,1fr); } }
</style>
