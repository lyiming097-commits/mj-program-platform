<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { loginSessionIdentityKey } from "@platform-ui";
import { PresalesSelect as PlatformSelect } from "@/presalesSelects";
import { taskApi, taskError, TASK_PRIORITIES, TASK_URGENCY_LEVELS, taskUrgencyLevel, taskUrgencyRank, supportsTaskUrgency } from "@/presalesTasksApi";
import { presentNumber, projectDate } from "@/presalesProjectDetail";
import PresalesTaskDrawer from "@/components/PresalesTaskDrawer.vue";
import PresalesProjectTag from "@/components/PresalesProjectTag.vue";
import { tableScrollEvents, tableClick } from '@/presalesTableScroll';
import { interactionPending } from "@/useQuietRefresh";
import { loginSessionPrincipalKey } from "@/features/dingTalkSessionRecovery";
import { pushPresalesLocation } from '@/presalesLocation';

const props = defineProps({ project: { type: Object, required: true }, session: { type: Object, default: null }, active: Boolean, suspended: Boolean, pageDetails: Boolean, platformView:Boolean, selectedNodeId:[Number,String] });
const emit = defineEmits(["dirty-change", "busy-change", "count-change", "location-change", "show-project", "open-task"]);
const identity = computed(() => props.platformView ? loginSessionPrincipalKey(props.session) : loginSessionIdentityKey(props.session));
const rows = ref(null), loading = ref(false), error = ref(""), options = ref(null);
const drawer = ref(null), drawerOpen = ref(false), taskId = ref(null), summaryView = ref(false);
const dirty = ref(false), drawerBusy = ref(false), reminding = ref(""), tip = ref(null);
const status = ref(""), priority = ref(""), urgencyLevel = ref(""), legacyUrgency = ref(""), sort = ref("priority"), view = ref("list"), page = ref(1);
const nodeFilter=ref("");
const nodeOptions=computed(()=>[{value:"",label:"全部任务"},{value:"__none__",label:"未关联节点"},...(options.value?.nodes || []).map(n=>({value:String(n.id),label:n.title}))]);
const pageSize = 20, priorityOrder = { critical: 0, urgent: 1, normal: 2, low: 3 };
const statuses = [["not_started", "未开始"], ["in_progress", "进行中"], ["pending_review", "待审核"], ["completed", "已完成"], ["paused", "已暂停"], ["cancelled", "已取消"]];
const priorities = TASK_PRIORITIES;
const sortOptions = [{ value: "priority", label: props.platformView ? "按紧急程度排序" : "按优先级排序" }, { value: "planned", label: "按计划结束排序" }, { value: "created", label: "按创建时间排序" }];
const statusOptions = computed(()=>[{ value: "", label: "全部状态" }, ...statuses.map(([value, label]) => ({ value, label })),...(props.platformView?[{value:'rejected',label:'已打回'}]:[])]);
const displayStatus = row => props.platformView && row.status==='in_progress' && row.reviewStatus==='rejected' ? 'rejected' : row.status;
const boardColumns=computed(()=>props.platformView ? [...statuses.filter(([key])=>!['paused','cancelled'].includes(key)),['rejected','已打回'],...statuses.filter(([key])=>['paused','cancelled'].includes(key) && (rows.value || []).some(row=>row.status===key))] : statuses);
const priorityOptions = [{ value: "", label: "全部优先级" }, ...priorities.map(([value, label]) => ({ value, label }))];
const urgencyOptions = [{value:"",label:"全部紧急程度"}, ...TASK_URGENCY_LEVELS.map(([value,label])=>({value,label}))];
function selectUrgency(value) { priority.value=""; legacyUrgency.value=""; urgencyLevel.value=value; }
const filtered = computed(() => [...(props.platformView && urgencyLevel.value && !supportsTaskUrgency(options.value) ? [] : rows.value || [])].filter(row => (!status.value || displayStatus(row) === status.value) && (!priority.value || row.priority === priority.value) && (!legacyUrgency.value || row.urgency === legacyUrgency.value) && (!urgencyLevel.value || taskUrgencyLevel(row)===urgencyLevel.value)).sort((a, b) => {
  if (sort.value === "priority") return (props.platformView ? taskUrgencyRank(a)-taskUrgencyRank(b) : (priorityOrder[a.priority] ?? 4) - (priorityOrder[b.priority] ?? 4)) || Number(b.id) - Number(a.id);
  if (sort.value === "planned") return (a.plannedEndDate || "9999").localeCompare(b.plannedEndDate || "9999") || Number(b.id) - Number(a.id);
  return String(b.createdAt || "").localeCompare(String(a.createdAt || "")) || Number(b.id) - Number(a.id);
}));
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize)));
const displayed = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize));
const busy = computed(() => drawerBusy.value || Boolean(reminding.value));
let sequence = 0, disposed = false, pollTimer, tipTimer, commitTimer, inFlight=false;
let reloadPending = false;
const reminderRequests = new Map();
let restoring=false;
function restoreFilters() {
  restoring=true;
  const query = new URLSearchParams(window.location.search);
  nodeFilter.value=query.get("projectTaskNodeId") || "";
  status.value = statusOptions.value.some(({value}) => value === query.get("projectTaskStatus")) ? query.get("projectTaskStatus") : "";
  priority.value = priorities.some(([value]) => value === query.get("projectTaskPriority")) ? query.get("projectTaskPriority") : "";
  urgencyLevel.value = TASK_URGENCY_LEVELS.some(([v])=>v===query.get("projectTaskUrgencyLevel")) ? query.get("projectTaskUrgencyLevel") : "";
  legacyUrgency.value = query.get("projectTaskUrgency") || "";
  sort.value = sortOptions.some(item => item.value === query.get("projectTaskSort")) ? query.get("projectTaskSort") : "priority";
  view.value = query.get("projectTaskView") === "board" ? "board" : "list";
  page.value = props.platformView ? Math.max(1,Math.trunc(Number(query.get('projectTaskPage')))||1) : 1;
  restoring=false;
}
restoreFilters();
function writeFilters(){
  const url = new URL(window.location.href);
  for (const [key, value] of Object.entries({ NodeId:nodeFilter.value, Status: status.value, Priority: priority.value, ...(props.platformView ? {UrgencyLevel:urgencyLevel.value,Urgency:legacyUrgency.value} : {}), Sort: sort.value === "priority" ? "" : sort.value, View: view.value === "list" ? "" : view.value, ...(props.platformView ? {Page:page.value===1?'':page.value} : {}) })) {
    if (value) url.searchParams.set("projectTask" + key, value);
    else url.searchParams.delete("projectTask" + key);
  }
  if(url.href!==window.location.href) {
    if(props.platformView) pushPresalesLocation(url);
    else window.history.replaceState(window.history.state, "", url);
  }
  emit("location-change");
}
watch([status, priority, urgencyLevel, legacyUrgency, sort, view], () => {if(restoring)return;restoring=true;page.value=1;restoring=false;writeFilters();},{flush:'sync'});
watch(page,()=>{if(props.platformView && !restoring)writeFilters();},{flush:'sync'});
watch(dirty, value => emit("dirty-change", value));
watch(busy, value => emit("busy-change", value));
watch([dirty, busy], ([isDirty, isBusy]) => { if (reloadPending && !isDirty && !isBusy) { reloadPending = false; void load(); } });
function taskChanged() { reloadPending = true; if (!dirty.value && !busy.value) { reloadPending = false; void load(); } }
async function load({silent=false}={}) {
  if (!props.active || disposed || dirty.value || busy.value || (silent && (inFlight || document.hidden || interactionPending()))) return;
  inFlight=true;
  const seq = ++sequence, who = identity.value, projectId = props.project.id;
  loading.value = props.platformView ? !rows.value : true; error.value = "";
  try {
    if(props.platformView && !options.value) options.value=await taskApi.options({projectId});
    const nodeParams=props.platformView && nodeFilter.value ? {nodeId:nodeFilter.value} : {};
    if(nodeFilter.value && !options.value?.supportedFilters?.includes("nodeId"))throw new Error("节点任务筛选未接入");
    const first = await taskApi.list({ projectId, ...nodeParams, page: 1, pageSize: 100 });
    if (!Array.isArray(first.items) || !Number.isFinite(Number(first.total))) throw new Error("任务列表返回不完整，请重试。");
    const all = [...first.items], size = Number(first.pageSize) || 100;
    for (let nextPage = 2; nextPage <= Math.ceil(Number(first.total) / size); nextPage++) {
      if (disposed || seq !== sequence || who !== identity.value || !props.active) return;
      const next = await taskApi.list({ projectId, ...nodeParams, page: nextPage, pageSize: size });
      if (!Array.isArray(next.items)) throw new Error("任务列表返回不完整，请重试。");
      all.push(...next.items);
    }
    if (disposed || seq !== sequence || who !== identity.value || !props.active) return;
    function commit(){
      if(disposed||seq!==sequence||who!==identity.value||!props.active)return;
      if(props.platformView&&(dirty.value||busy.value||interactionPending())){clearTimeout(commitTimer);commitTimer=setTimeout(commit,200);return;}
      const next=all.filter(row=>String(row.projectId)===String(projectId));
      if(JSON.stringify(next)!==JSON.stringify(rows.value))rows.value=next;
      page.value=Math.min(page.value,pages.value);emit("count-change",rows.value.length);
    }
    commit();
  } catch (reason) {
    if (seq === sequence && who === identity.value && !disposed) { if(!props.platformView || [401,403].includes(Number(reason.status))){rows.value = null; emit("count-change", null);} error.value = taskError(reason); }
  } finally { if (seq === sequence) {loading.value = false;inFlight=false;} }
}
async function openTask(id = null) {
  if (busy.value || dirty.value) return;
  if (id && props.pageDetails) { emit("open-task", { id }); return; }
  const seq = sequence, who = identity.value;
  try {
    const result = options.value || await taskApi.options({ projectId: props.project.id });
    if (seq !== sequence || who !== identity.value || disposed || !props.active) return;
    options.value = result;
    taskId.value = id;
    summaryView.value = rows.value?.some(row => row.id === id && row.status === "in_progress") || false;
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
function reset() { nodeFilter.value=""; status.value = priority.value = urgencyLevel.value = legacyUrgency.value = ""; sort.value = "priority"; }
function period(start, end) { return [projectDate(start), projectDate(end)].filter(Boolean).join(" ~ "); }
function discard() { drawer.value?.discard(); drawerOpen.value = false; dirty.value = false; }
watch(() => [props.active, props.project.id, identity.value], ([active, id, who], previous) => {
  sequence++; loading.value = false;
  if (!previous || id !== previous[1] || who !== previous[2]) { rows.value = options.value = null; error.value = ""; tip.value = null; reminding.value = ""; reminderRequests.clear(); reloadPending = false; discard(); }
  if (active) void load();
  else if (!dirty.value && !busy.value) drawerOpen.value = false;
}, { immediate: true });
function popFilters(){const before=nodeFilter.value;restoreFilters();if(before!==nodeFilter.value)void load();}
window.addEventListener("popstate", popFilters);
function visible(){if(!document.hidden&&props.active)void load({silent:true});}
document.addEventListener("visibilitychange",visible);
pollTimer = window.setInterval(() => { if (!document.hidden) void load({silent:true}); }, 30000);
onBeforeUnmount(() => { disposed = true; sequence++; clearTimeout(commitTimer);document.removeEventListener("visibilitychange",visible);window.clearInterval(pollTimer); window.clearTimeout(tipTimer); window.removeEventListener("popstate", popFilters); });
function filterNode(id){if(busy.value||dirty.value)return;nodeFilter.value=String(id || '');}
watch(nodeFilter,()=>{if(restoring)return;page.value=1;writeFilters();void load();});
defineExpose({ discard, create: () => openTask(), reload: load, filterNode });
</script>

<template>
  <section class="as-project-view-card" aria-labelledby="as-project-task-title" :aria-busy="loading">
    <header class="as-project-view-card-head">
      <h2 id="as-project-task-title">任务管理<template v-if="rows">（{{ rows.length }}）</template></h2>
      <div class="as-project-task-filters">
        <PlatformSelect v-if="platformView" v-model="nodeFilter" :options="nodeOptions" aria-label="按关联节点筛选任务" :disabled="busy || dirty || !options?.supportedFilters?.includes('nodeId')" />
        <PlatformSelect v-model="sort" :options="sortOptions" aria-label="项目任务排序" :disabled="busy || dirty" />
        <PlatformSelect v-model="status" :options="statusOptions" aria-label="项目任务状态" :disabled="busy || dirty" />
        <PlatformSelect v-if="!platformView" v-model="priority" :options="priorityOptions" aria-label="项目任务优先级" :disabled="busy || dirty" />
        <PlatformSelect v-if="platformView" :model-value="urgencyLevel" @update:model-value="selectUrgency" :options="urgencyOptions" aria-label="项目任务紧急程度" :disabled="busy || dirty || !supportsTaskUrgency(options)" />
        <button type="button" class="as-button as-button--secondary" :disabled="busy || dirty" @click="reset">重置</button>
      </div>
    </header>
    <div class="as-project-task-view-switch" role="group" aria-label="项目任务视图">
      <button v-for="[value,label] in [['board','看板视图'],['list','列表视图']]" :key="value" type="button" :aria-pressed="view===value" :disabled="busy || dirty" @click="view=value">{{ label }}</button>
    </div>
    <p v-if="platformView && (priority || legacyUrgency)" class="as-query-legacy-filter" role="status">历史条件：<span v-if="priority">优先级 {{ priorities.find(([v])=>v===priority)?.[1] || priority }} <button type="button" class="as-task-text-button" @click="priority=''">清除旧优先级条件</button></span><span v-if="legacyUrgency">独立紧急程度 {{ legacyUrgency }} <button type="button" class="as-task-text-button" @click="legacyUrgency=''">清除旧紧急程度条件</button></span></p>
    <p v-if="platformView && options && !supportsTaskUrgency(options)" class="as-task-note">三档紧急程度筛选未接入。<template v-if="urgencyLevel">当前条件：{{ urgencyLevel }} <button type="button" class="as-task-text-button" @click="urgencyLevel=''">清除紧急程度条件</button></template></p>
    <p v-if="error" class="as-project-view-error" role="alert">{{ error }} <button type="button" class="as-task-text-button" @click="load">重试</button></p>
    <p v-if="loading && !rows" class="as-project-view-loading" role="status">正在读取项目任务…</p>
    <div v-if="view==='list'" class="as-project-view-table" tabindex="0" role="region" aria-label="项目任务表格，可横向滚动" v-on="platformView?tableScrollEvents:{}" @click.capture="platformView && tableClick($event)">
      <table aria-label="项目任务列表"><thead><tr><th scope="col">任务名称</th><th scope="col">负责人</th><th scope="col">{{ platformView ? '紧急程度' : '优先级' }}</th><th scope="col">状态</th><th scope="col">计划起止</th><th scope="col">实际起止</th><th scope="col">工时</th><th scope="col">操作</th></tr></thead>
        <tbody><tr v-for="row in displayed" :key="row.id">
          <th scope="row"><button type="button" class="as-task-text-button" :disabled="busy || dirty" @click="openTask(row.id)">{{ row.title }}</button></th>
          <td>{{ row.assigneeName || '未分派' }}</td><td><PresalesProjectTag :kind="platformView ? 'urgency' : 'priority'" :value="platformView ? taskUrgencyLevel(row) : row.priority" :label="platformView ? taskUrgencyLevel(row) : row.priorityLabel || ''" /></td><td><PresalesProjectTag kind="status" :value="displayStatus(row)" :label="displayStatus(row)==='rejected'?'已打回':row.statusLabel || ''" /></td>
          <td>{{ period(row.plannedStartDate,row.plannedEndDate) }}</td><td>{{ period(row.actualStartAt,row.actualEndAt) }}</td><td>{{ presentNumber(row.actualHours) }}<template v-if="presentNumber(row.actualHours)"> h</template></td>
          <td class="as-project-task-actions"><button type="button" class="as-task-text-button" :disabled="busy || dirty" :aria-label="'查看任务 '+row.title" @click="openTask(row.id)">查看</button><button v-if="row.assigneeUserId && row.abilities?.canTransition!==false && !['completed','cancelled'].includes(row.status)" type="button" class="as-task-text-button" :disabled="busy || dirty" :aria-label="'催办任务 '+row.title" @click="remind(row)">催办</button></td>
        </tr><tr v-if="!displayed.length"><td colspan="8" class="as-project-view-blank"></td></tr></tbody>
      </table>
    </div>
    <div v-else class="as-project-task-board" :class="{'as-platform-task-board':platformView}" aria-label="项目任务看板" :role="platformView?'region':undefined" :tabindex="platformView?0:undefined" v-on="platformView?tableScrollEvents:{}" @click.capture="platformView && tableClick($event)">
      <section v-for="[value,label] in boardColumns" :key="value" :aria-label="label+'任务'"><h3>{{ label }} <span>{{ filtered.filter(row=>displayStatus(row)===value).length }}</span></h3>
        <template v-for="row in filtered.filter(row=>displayStatus(row)===value)" :key="row.id">
          <article v-if="platformView" class="as-platform-task-card" :data-state="value"><button type="button" class="as-task-text-button" :disabled="busy || dirty" @click="openTask(row.id)"><strong>{{ row.title }}</strong></button><p class="as-platform-task-description">{{ row.description || '未填写需求描述' }}</p><div class="as-platform-task-tags"><PresalesProjectTag kind="urgency" :value="taskUrgencyLevel(row)" :label="taskUrgencyLevel(row)" /><PresalesProjectTag kind="status" :value="value" :label="label" /></div><p>负责人：{{ row.assigneeName || '未分派' }}</p><p>计划：{{ period(row.plannedStartDate,row.plannedEndDate) || '未安排' }}</p><p>实际：{{ period(row.actualStartAt,row.actualEndAt) || '未记录' }} · {{ presentNumber(row.actualHours) || '0' }} h</p><div class="as-project-task-actions"><button type="button" class="as-task-text-button" :disabled="busy || dirty" @click="openTask(row.id)">查看</button><button v-if="row.assigneeUserId && row.abilities?.canTransition!==false && !['completed','cancelled'].includes(row.status)" type="button" class="as-task-text-button" :disabled="busy || dirty" @click="remind(row)">催办</button></div></article>
          <button v-else type="button" class="as-project-task-board-card" :disabled="busy || dirty" @click="openTask(row.id)"><strong>{{ row.title }}</strong><span>{{ row.assigneeName }}</span><small>{{ period(row.plannedStartDate,row.plannedEndDate) }}</small></button>
        </template><p v-if="platformView && !filtered.some(row=>displayStatus(row)===value)" class="as-task-note">无</p>
      </section>
    </div>
    <nav v-if="view==='list' && pages>1" class="as-project-task-pagination" aria-label="项目任务分页"><span>共 {{ filtered.length }} 项 · 第 {{ page }} / {{ pages }} 页</span><button type="button" class="as-button as-button--secondary" :disabled="page<=1 || busy || dirty" @click="page--">上一页</button><button type="button" class="as-button as-button--secondary" :disabled="page>=pages || busy || dirty" @click="page++">下一页</button></nav>
    <PresalesTaskDrawer :platform-view="platformView" :page-after-create="pageDetails" @created="drawerOpen=false;emit('open-task',{id:$event})" ref="drawer" :open="drawerOpen" :task-id="taskId" :default-project-id="project.id" :default-node-id="selectedNodeId" :summary-view="summaryView" :options="options" :session="session" :suspended="suspended" :reminder-busy="Boolean(reminding)" @close="drawerOpen=false" @dirty-change="dirty=$event" @busy-change="drawerBusy=$event" @changed="taskChanged" @remind="remind" @open-project="emit('show-project')" />
    <Teleport to="body"><div v-if="active && tip" class="as-project-task-reminder-tip" role="status" aria-atomic="true">{{ tip }}</div></Teleport>
  </section>
</template>
