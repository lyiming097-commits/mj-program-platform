<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { PlatformSelect, loginSessionIdentityKey } from "@platform-ui";
import { taskApi, taskError } from "@/presalesTasksApi";
import { presentNumber, projectDate } from "@/presalesProjectDetail";
import PresalesTaskDrawer from "@/components/PresalesTaskDrawer.vue";
import PresalesProjectTag from "@/components/PresalesProjectTag.vue";

const props = defineProps({ project: { type: Object, required: true }, session: { type: Object, default: null }, active: Boolean, suspended: Boolean });
const emit = defineEmits(["dirty-change", "busy-change", "count-change", "location-change", "show-project"]);
const identity = computed(() => loginSessionIdentityKey(props.session));
const rows = ref(null), loading = ref(false), error = ref(""), options = ref(null);
const drawer = ref(null), drawerOpen = ref(false), taskId = ref(null), summaryView = ref(false);
const dirty = ref(false), drawerBusy = ref(false), reminding = ref(""), tip = ref(null);
const status = ref(""), priority = ref(""), sort = ref("priority"), view = ref("list"), page = ref(1);
const pageSize = 20, priorityOrder = { high: 0, medium: 1, low: 2 };
const statuses = [["not_started", "未开始"], ["in_progress", "进行中"], ["pending_review", "待审核"], ["completed", "已完成"], ["rejected", "已打回"]];
const priorities = [["high", "高"], ["medium", "中"], ["low", "低"]];
const priorityGroups = { critical: "high", urgent: "high", normal: "medium" };
const sortOptions = [{ value: "priority", label: "按优先级排序" }, { value: "planned", label: "按计划时间" }, { value: "hours", label: "按工时" }];
const statusOptions = [{ value: "", label: "全部状态" }, ...statuses.map(([value, label]) => ({ value, label }))];
const priorityOptions = [{ value: "", label: "全部优先级" }, ...priorities.map(([value, label]) => ({ value, label }))];
function taskPriority(value) { return priorityGroups[value] || value; }
function priorityLabel(row) { return priorities.find(([value]) => value === taskPriority(row.priority))?.[1] || row.priorityLabel || ""; }
function taskStatus(row) { return row.status === "in_progress" && row.reviewStatus === "rejected" ? "rejected" : row.status; }
function statusLabel(row) { return statuses.find(([value]) => value === taskStatus(row))?.[1] || row.statusLabel || ""; }
function sortHours(row) { return row.actualHours == null || row.actualHours === "" || !Number.isFinite(Number(row.actualHours)) ? -Infinity : Number(row.actualHours); }
const filtered = computed(() => [...(rows.value || [])].filter(row => (!status.value || taskStatus(row) === status.value) && (!priority.value || taskPriority(row.priority) === priority.value)).sort((a, b) => {
  if (sort.value === "priority") return (priorityOrder[taskPriority(a.priority)] ?? 3) - (priorityOrder[taskPriority(b.priority)] ?? 3) || Number(b.id) - Number(a.id);
  if (sort.value === "planned") return (a.plannedStartDate || a.plannedEndDate || "9999").localeCompare(b.plannedStartDate || b.plannedEndDate || "9999") || Number(b.id) - Number(a.id);
  return sortHours(b) - sortHours(a) || Number(b.id) - Number(a.id);
}));
const boardColumns = computed(() => [...statuses,
  ...[["paused", "已暂停"], ["cancelled", "已取消"]].filter(([value]) => filtered.value.some(row => taskStatus(row) === value)),
].map(([value, label]) => ({ value, label, items: filtered.value.filter(row => taskStatus(row) === value) })));
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize)));
const displayed = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize));
const busy = computed(() => drawerBusy.value || Boolean(reminding.value));
let sequence = 0, disposed = false, pollTimer, tipTimer;
let reloadPending = false;
const reminderRequests = new Map();
function restoreFilters() {
  const query = new URLSearchParams(window.location.search);
  status.value = statuses.some(([value]) => value === query.get("projectTaskStatus")) ? query.get("projectTaskStatus") : "";
  const requestedPriority = taskPriority(query.get("projectTaskPriority"));
  priority.value = priorities.some(([value]) => value === requestedPriority) ? requestedPriority : "";
  sort.value = sortOptions.some(item => item.value === query.get("projectTaskSort")) ? query.get("projectTaskSort") : "priority";
  view.value = query.get("projectTaskView") === "board" ? "board" : "list";
}
restoreFilters();
watch([status, priority, sort, view], () => {
  page.value = 1;
  const url = new URL(window.location.href);
  for (const [key, value] of Object.entries({ Status: status.value, Priority: priority.value, Sort: sort.value === "priority" ? "" : sort.value, View: view.value === "list" ? "" : view.value })) {
    if (value) url.searchParams.set("projectTask" + key, value);
    else url.searchParams.delete("projectTask" + key);
  }
  window.history.replaceState(window.history.state, "", url);
  emit("location-change");
});
watch(dirty, value => emit("dirty-change", value));
watch(busy, value => emit("busy-change", value));
watch([dirty, busy], ([isDirty, isBusy]) => { if (reloadPending && !isDirty && !isBusy) { reloadPending = false; void load(); } });
function taskChanged() { reloadPending = true; if (!dirty.value && !busy.value) { reloadPending = false; void load(); } }
async function load() {
  if (!props.active || disposed || dirty.value || busy.value) return;
  const seq = ++sequence, who = identity.value, projectId = props.project.id;
  loading.value = true; error.value = "";
  try {
    const first = await taskApi.list({ projectId, page: 1, pageSize: 100 });
    if (!Array.isArray(first.items) || !Number.isFinite(Number(first.total))) throw new Error("任务列表返回不完整，请重试。");
    const all = [...first.items], size = Number(first.pageSize) || 100;
    for (let nextPage = 2; nextPage <= Math.ceil(Number(first.total) / size); nextPage++) {
      if (disposed || seq !== sequence || who !== identity.value || !props.active) return;
      const next = await taskApi.list({ projectId, page: nextPage, pageSize: size });
      if (!Array.isArray(next.items)) throw new Error("任务列表返回不完整，请重试。");
      all.push(...next.items);
    }
    if (disposed || seq !== sequence || who !== identity.value || !props.active) return;
    rows.value = all.filter(row => String(row.projectId) === String(projectId));
    page.value = Math.min(page.value, pages.value);
    emit("count-change", rows.value.length);
  } catch (reason) {
    if (seq === sequence && who === identity.value && !disposed) { rows.value = null; emit("count-change", null); error.value = taskError(reason); }
  } finally { if (seq === sequence) loading.value = false; }
}
async function openTask(id = null, summary = false) {
  if (busy.value || dirty.value) return;
  const seq = sequence, who = identity.value;
  try {
    const result = options.value || await taskApi.options({ projectId: props.project.id });
    if (seq !== sequence || who !== identity.value || disposed || !props.active) return;
    options.value = result;
    taskId.value = id;
    summaryView.value = Boolean(id && (summary || rows.value?.some(row => String(row.id) === String(id) && row.status === "in_progress")));
    drawerOpen.value = true;
  } catch (reason) { if (who === identity.value && !disposed) error.value = taskError(reason); }
}
async function remind(row) {
  if (!row?.assigneeUserId || row.abilities?.canTransition === false || ["completed", "cancelled"].includes(row.status) || busy.value) return;
  const who = identity.value, key = `mj-presales-reminder:${who}:${row.id}`;
  let messageRequestId = reminderRequests.get(key);
  try { messageRequestId ||= sessionStorage.getItem(key); } catch { /* storage is optional */ }
  messageRequestId ||= crypto.randomUUID();
  reminderRequests.set(key, messageRequestId);
  try { sessionStorage.setItem(key, messageRequestId); } catch { /* retries remain available */ }
  reminding.value = String(row.id);
  try {
    const result = await taskApi.remind(row.id, { messageRequestId, expectedRevision: row.revision });
    if (who !== identity.value || disposed) return;
    reminderRequests.delete(key);
    try { sessionStorage.removeItem(key); } catch { /* storage is optional */ }
    tip.value = `已向负责人 ${result.recipientName || row.assigneeName || ""}${result.notificationStatus === "accepted" ? "发送" : "提交"}催办提醒。`;
  } catch (reason) {
    if (who === identity.value && !disposed) {
      if (reason.code === "REVISION_CONFLICT") { reminderRequests.delete(key); try { sessionStorage.removeItem(key); } catch { /* storage is optional */ } }
      error.value = reason.message || "催办发送失败，请重试。";
    }
  }
  finally { if (who === identity.value) reminding.value = ""; }
  window.clearTimeout(tipTimer); tipTimer = window.setTimeout(() => { tip.value = null; }, 2000);
}
function reset() { status.value = priority.value = ""; sort.value = "priority"; }
function period(start, end) { return [projectDate(start), projectDate(end)].filter(Boolean).join(" ~ "); }
function discard() { drawer.value?.discard(); drawerOpen.value = false; dirty.value = false; }
watch(() => [props.active, props.project.id, identity.value], ([active, id, who], previous) => {
  sequence++; loading.value = false;
  if (!previous || id !== previous[1] || who !== previous[2]) { rows.value = options.value = null; error.value = ""; tip.value = null; reminding.value = ""; reminderRequests.clear(); reloadPending = false; discard(); }
  if (active) void load();
  else if (!dirty.value && !busy.value) drawerOpen.value = false;
}, { immediate: true });
window.addEventListener("popstate", restoreFilters);
pollTimer = window.setInterval(() => { if (!document.hidden) void load(); }, 30000);
onBeforeUnmount(() => { disposed = true; sequence++; window.clearInterval(pollTimer); window.clearTimeout(tipTimer); window.removeEventListener("popstate", restoreFilters); });
defineExpose({ discard, create: () => openTask(), reload: load });
</script>

<template>
  <section class="as-project-view-card" aria-labelledby="as-project-task-title" :aria-busy="loading">
    <header class="as-project-view-card-head">
      <h2 id="as-project-task-title">任务管理</h2>
      <div class="as-project-task-filters">
        <PlatformSelect v-model="sort" :options="sortOptions" aria-label="项目任务排序" :disabled="busy || dirty" />
        <PlatformSelect v-model="status" :options="statusOptions" aria-label="项目任务状态" :disabled="busy || dirty" />
        <PlatformSelect v-model="priority" :options="priorityOptions" aria-label="项目任务优先级" :disabled="busy || dirty" />
        <button type="button" class="as-button as-button--secondary" :disabled="busy || dirty" @click="reset">重置</button>
      </div>
    </header>
    <div class="as-project-task-view-switch" role="group" aria-label="项目任务视图">
      <button v-for="[value,label] in [['board','看板视图'],['list','列表视图']]" :key="value" type="button" :aria-pressed="view===value" :disabled="busy || dirty" @click="view=value">{{ label }}</button>
    </div>
    <p v-if="error" class="as-project-view-error" role="alert">{{ error }} <button type="button" class="as-task-text-button" @click="load">重试</button></p>
    <p v-if="loading && !rows" class="as-project-view-loading" role="status">正在读取项目任务…</p>
    <div v-if="view==='list'" class="as-project-view-table" tabindex="0" role="region" aria-label="项目任务表格，可横向滚动">
      <table aria-label="项目任务列表"><thead><tr><th scope="col">任务名称</th><th scope="col">负责人</th><th scope="col">优先级</th><th scope="col">状态</th><th scope="col">计划起止</th><th scope="col">实际起止</th><th scope="col">工时</th><th scope="col">操作</th></tr></thead>
        <tbody><tr v-for="row in displayed" :key="row.id">
          <th scope="row"><button type="button" class="as-task-text-button as-project-task-name" aria-haspopup="dialog" :disabled="busy || dirty" @click="openTask(row.id, true)">{{ row.title }}</button></th>
          <td>{{ row.assigneeName }}</td><td><PresalesProjectTag kind="priority" :value="row.priority" :label="priorityLabel(row)" /></td><td><PresalesProjectTag kind="status" :value="taskStatus(row)" :label="statusLabel(row)" /></td>
          <td>{{ period(row.plannedStartDate,row.plannedEndDate) }}</td><td>{{ period(row.actualStartAt,row.actualEndAt) }}</td><td>{{ presentNumber(row.actualHours) }}<template v-if="presentNumber(row.actualHours)"> h</template></td>
          <td class="as-project-task-actions"><button type="button" class="as-task-text-button" :disabled="busy || dirty" :aria-label="'查看任务 '+row.title" @click="openTask(row.id)">查看</button><button v-if="row.assigneeUserId && row.abilities?.canTransition!==false && !['completed','cancelled'].includes(row.status)" type="button" class="as-task-text-button" :disabled="busy || dirty" :aria-label="'催办任务 '+row.title" @click="remind(row)">催办</button></td>
        </tr><tr v-if="!displayed.length"><td colspan="8" class="as-project-view-blank"></td></tr></tbody>
      </table>
    </div>
    <div v-else class="as-project-task-board" aria-label="项目任务看板">
      <section v-for="column in boardColumns" :key="column.value" :aria-label="column.label+'任务'"><h3>{{ column.label }} <span>{{ column.items.length }}</span></h3><button v-for="row in column.items" :key="row.id" type="button" class="as-project-task-board-card" aria-haspopup="dialog" :disabled="busy || dirty" @click="openTask(row.id, true)"><strong>{{ row.title }}</strong><span>{{ row.assigneeName }}</span><small>{{ period(row.plannedStartDate,row.plannedEndDate) }}</small></button></section>
    </div>
    <nav v-if="view==='list' && pages>1" class="as-project-task-pagination" aria-label="项目任务分页"><span>共 {{ filtered.length }} 项 · 第 {{ page }} / {{ pages }} 页</span><button type="button" class="as-button as-button--secondary" :disabled="page<=1 || busy || dirty" @click="page--">上一页</button><button type="button" class="as-button as-button--secondary" :disabled="page>=pages || busy || dirty" @click="page++">下一页</button></nav>
    <PresalesTaskDrawer ref="drawer" :open="drawerOpen" :task-id="taskId" :default-project-id="project.id" :summary-view="summaryView" blank-missing-values :options="options" :session="session" :suspended="suspended" :reminder-busy="Boolean(reminding)" @close="drawerOpen=false" @dirty-change="dirty=$event" @busy-change="drawerBusy=$event" @changed="taskChanged" @remind="remind" @open-project="emit('show-project')" />
    <Teleport to="body"><div v-if="active && tip" class="as-project-task-reminder-tip" role="status" aria-atomic="true">{{ tip }}</div></Teleport>
  </section>
</template>
