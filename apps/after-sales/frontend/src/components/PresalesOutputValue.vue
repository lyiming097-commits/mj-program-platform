<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Download, Info, RotateCcw } from "@lucide/vue";
import { PlatformSelect, loginSessionIdentityKey } from "@platform-ui";
import { taskApi, shanghaiDate } from "@/presalesTasksApi";
import { OUTPUT_PERIODS, DESIGN_OUTPUT_NODES, PRESALES_ACCRUAL_NODES, outputPeriodRange,
  loadOutputProjects, loadOutputPeople, outputDepartments, validateOutputPage, allOutputRows, outputCsv } from "@/presalesOutputValue";
import ModalShell from "@/components/ModalShell.vue";
import ListPagination from "@/components/ListPagination.vue";

const props = defineProps({ session: { type: Object, default: null }, active: Boolean, suspended: Boolean, refreshKey: Number });
const emit = defineEmits(["open-project"]);
const period = ref("year"), today = ref(shanghaiDate());
const projectPage = ref(1), peoplePage = ref(1), projectSize = ref(20), peopleSize = ref(20);
const projects = ref(null), people = ref(null), directory = ref(null);
const projectLoading = ref(false), peopleLoading = ref(false), exporting = ref(false);
const projectError = ref(""), peopleError = ref(""), directoryError = ref(""), exportError = ref("");
const confirmation = ref(null), confirmationNode = ref("scheme"), confirmationDate = ref(today.value);
const identity = computed(() => loginSessionIdentityKey(props.session));
const range = computed(() => outputPeriodRange(period.value, today.value));
const periodLabel = computed(() => OUTPUT_PERIODS.find(row => row.value === period.value)?.label);
const dateLabel = computed(() => `${range.value.start.replaceAll("-", ".")} ~ ${range.value.end.replaceAll("-", ".")}`);
const projectRows = computed(() => projects.value?.items || []);
const peopleRows = computed(() => people.value?.items || []);
const metrics = computed(() => [
  { label: "已确认设计产值", value: "—", unit: "万元", note: "设计费及确认记录待补充", tone: "primary" },
  { label: "已计提售前产值", value: "—", unit: "万元", note: "毛利及计提记录待补充", tone: "success" },
  { label: "公司确认产值", value: "—", unit: "万元", note: "设计确认产值 + 售前计提产值", tone: "primary" },
  { label: "项目覆盖", value: projectLoading.value ? "…" : projects.value?.total ?? "—", unit: "个", note: "当前可查项目，按启动日期筛选" },
]);
let projectSequence = 0, peopleSequence = 0, directorySequence = 0, exportSequence = 0;
let disposed = false, restoring = false, syncTimer, scopeTimer;
function readLocation() {
  restoring = true;
  const query = new URLSearchParams(location.search);
  period.value = OUTPUT_PERIODS.some(row => row.value === query.get("outputPeriod")) ? query.get("outputPeriod") : "year";
  const page = key => Math.max(1, Math.min(100000, Number.parseInt(query.get(key), 10) || 1));
  projectPage.value = page("outputProjectPage"); peoplePage.value = page("outputPeoplePage");
  projectSize.value = [20, 50, 100].includes(Number(query.get("outputProjectSize"))) ? Number(query.get("outputProjectSize")) : 20;
  peopleSize.value = [20, 50, 100].includes(Number(query.get("outputPeopleSize"))) ? Number(query.get("outputPeopleSize")) : 20;
  restoring = false;
}
readLocation();
function writeLocation() {
  if (!props.active) return;
  const url = new URL(location.href);
  for (const [key, value, fallback] of [["outputPeriod", period.value, "year"], ["outputProjectPage", projectPage.value, 1],
    ["outputPeoplePage", peoplePage.value, 1], ["outputProjectSize", projectSize.value, 20], ["outputPeopleSize", peopleSize.value, 20]]) {
    if (value === fallback) url.searchParams.delete(key); else url.searchParams.set(key, String(value));
  }
  history.replaceState(history.state, "", url);
}
function message(reason, fallback) {
  if (reason?.status === 401) return "登录状态已失效，请重新登录。";
  if (reason?.status === 403) return "当前账号无权读取此数据。";
  return reason?.message || fallback;
}
function clearTimers() { window.clearTimeout(syncTimer); window.clearTimeout(scopeTimer); }
function scheduleScope(result) {
  clearTimers();
  if (result.crmSyncing) syncTimer = window.setTimeout(() => { if (props.active) void loadProjects({ silent: true }); }, 2500);
  const expires = Date.parse(result.crmScopeExpiresAt || "");
  if (Number.isFinite(expires)) scopeTimer = window.setTimeout(() => {
    projects.value = people.value = null;
    if (props.active) void refresh();
  }, Math.max(1000, Math.min(2147483647, expires - Date.now())));
}
async function loadProjects({ silent = false } = {}) {
  if (!props.active || disposed) return;
  const seq = ++projectSequence, who = identity.value;
  if (!silent) { projectLoading.value = true; projects.value = null; }
  projectError.value = "";
  try {
    const result = validateOutputPage(await loadOutputProjects(range.value, { page: projectPage.value, pageSize: projectSize.value }));
    if (seq !== projectSequence || who !== identity.value || !props.active || disposed) return;
    projects.value = result;
    restoring = true; projectPage.value = result.page; restoring = false;
    scheduleScope(result); writeLocation();
  } catch (reason) {
    if (seq === projectSequence && who === identity.value && !disposed) {
      projects.value = null; confirmation.value = null; projectError.value = message(reason, "项目读取失败，请重试。");
    }
  } finally { if (seq === projectSequence) projectLoading.value = false; }
}
async function loadPeople() {
  if (!props.active || disposed) return;
  const seq = ++peopleSequence, who = identity.value;
  peopleLoading.value = true; people.value = null; peopleError.value = "";
  try {
    const result = validateOutputPage(await loadOutputPeople(range.value, { page: peoplePage.value, pageSize: peopleSize.value }));
    if (seq !== peopleSequence || who !== identity.value || !props.active || disposed) return;
    people.value = result;
    restoring = true; peoplePage.value = result.page; restoring = false; writeLocation();
  } catch (reason) {
    if (seq === peopleSequence && who === identity.value && !disposed) {
      people.value = null; peopleError.value = message(reason, "任务人员读取失败，请重试。");
    }
  } finally { if (seq === peopleSequence) peopleLoading.value = false; }
}
async function loadDirectory() {
  if (!props.active || disposed || directory.value) return;
  const seq = ++directorySequence, who = identity.value;
  directoryError.value = "";
  try {
    const result = await taskApi.employees();
    if (seq === directorySequence && who === identity.value && props.active && !disposed) {
      if (!Array.isArray(result.items)) throw new Error("部门资料返回不完整。");
      directory.value = result;
    }
  } catch (reason) { if (seq === directorySequence && who === identity.value && !disposed) directoryError.value = message(reason, "部门资料暂不可读。"); }
}
async function refresh() {
  today.value = shanghaiDate();
  await Promise.allSettled([loadProjects(), loadPeople(), loadDirectory()]);
}
function cancelPending() {
  projectSequence++; peopleSequence++; directorySequence++; exportSequence++;
  projectLoading.value = peopleLoading.value = exporting.value = false;
  confirmation.value = null; clearTimers();
}
watch(() => [props.active, identity.value, props.refreshKey, period.value], (next, previous) => {
  if (restoring) return;
  cancelPending(); exportError.value = "";
  if (previous && next[1] !== previous[1]) { projects.value = people.value = directory.value = null; directoryError.value = ""; }
  if (previous && next[3] !== previous[3]) {
    restoring = true; projectPage.value = peoplePage.value = 1; restoring = false;
  }
  if (props.active) { writeLocation(); void refresh(); }
}, { immediate: true, flush: "sync" });
watch(() => [projectPage.value, projectSize.value], (next, previous) => {
  if (restoring || !props.active) return;
  if (next[1] !== previous[1]) { restoring = true; projectPage.value = 1; restoring = false; }
  writeLocation(); void loadProjects();
}, { flush: "sync" });
watch(() => [peoplePage.value, peopleSize.value], (next, previous) => {
  if (restoring || !props.active) return;
  if (next[1] !== previous[1]) { restoring = true; peoplePage.value = 1; restoring = false; }
  writeLocation(); void loadPeople();
}, { flush: "sync" });
function restoreHistory() { if (props.active) { cancelPending(); readLocation(); void refresh(); } }
function refreshVisible() { if (props.active && !document.hidden) void refresh(); }
function openConfirmation(row) {
  confirmationNode.value = "scheme"; confirmationDate.value = shanghaiDate(); confirmation.value = row;
}
function scrollTable(event) {
  if (event.target === event.currentTarget && ["ArrowLeft", "ArrowRight"].includes(event.key)) {
    event.preventDefault(); event.currentTarget.scrollLeft += event.key === "ArrowRight" ? 120 : -120;
  }
}
let drag = null, dragged = false;
function startDrag(event) {
  if (event.button !== 0 || event.target.closest("button, a, input, select, textarea")) return;
  drag = { x: event.clientX, left: event.currentTarget.scrollLeft }; dragged = false;
}
function moveDrag(event) {
  if (!drag || !(event.buttons & 1)) { drag = null; return; }
  const delta = event.clientX - drag.x;
  if (Math.abs(delta) > 5) { dragged = true; event.currentTarget.scrollLeft = drag.left - delta; event.preventDefault(); }
}
function endDrag() { drag = null; }
function suppressDrag(event) { if (dragged) { dragged = false; event.preventDefault(); event.stopPropagation(); } }
const tableEvents = { keydown: scrollTable, mousedown: startDrag, mousemove: moveDrag, mouseup: endDrag, mouseleave: endDrag };
async function exportRows() {
  if (exporting.value || !projects.value || !people.value) return;
  const seq = ++exportSequence, who = identity.value, key = period.value, snapshot = { ...range.value };
  const current = () => !disposed && props.active && seq === exportSequence && who === identity.value && key === period.value;
  exporting.value = true; exportError.value = "";
  try {
    const results = await Promise.allSettled([allOutputRows(loadOutputProjects, snapshot, current), allOutputRows(loadOutputPeople, snapshot, current)]);
    if (!current()) return;
    for (const result of results) if (result.status === "rejected") throw result.reason;
    const [projectItems, peopleItems] = results.map(result => result.value);
    if (!projectItems || !peopleItems) return;
    const url = URL.createObjectURL(new Blob([outputCsv(projectItems, peopleItems, directory.value, snapshot)], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a"); link.href = url; link.download = `产值分析_${snapshot.start}_${snapshot.end}.csv`;
    link.click(); window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (reason) { if (current()) exportError.value = message(reason, "导出失败，请重试。"); }
  finally { if (seq === exportSequence) exporting.value = false; }
}
onMounted(() => { window.addEventListener("popstate", restoreHistory); window.addEventListener("focus", refreshVisible); });
onBeforeUnmount(() => { disposed = true; cancelPending(); window.removeEventListener("popstate", restoreHistory); window.removeEventListener("focus", refreshVisible); });
</script>

<template>
  <div class="as-page as-output-page">
    <header class="as-page-head">
      <div><h1>产值分析</h1><p>项目设计产值确认 · 售前配合计提 · 个人绩效产值分摊</p></div>
      <div class="as-output-actions">
        <PlatformSelect v-model="period" :options="OUTPUT_PERIODS" aria-label="产值分析周期" />
        <button type="button" class="as-button as-button--secondary" :disabled="projectLoading || peopleLoading" @click="refresh"><RotateCcw />刷新</button>
        <button type="button" class="as-button as-button--secondary" :disabled="exporting || !projects || !people" @click="exportRows"><Download />{{ exporting ? '正在导出…' : '导出 CSV' }}</button>
      </div>
    </header>
    <p class="as-output-source-note" role="note"><Info aria-hidden="true" /><span>已接入项目和任务相关人员。设计费、毛利、产值确认、计提及分摊记录待补充，金额暂显示“—”。</span></p>
    <p v-if="exportError" role="alert" class="as-alert as-alert--error">{{ exportError }}</p>
    <dl class="as-output-metrics" aria-label="产值分析概览"><div v-for="metric in metrics" :key="metric.label"><dt>{{ metric.label }}</dt><dd :class="metric.tone"><strong>{{ metric.value }}</strong><span>{{ metric.unit }}</span></dd><p>{{ metric.note }}</p></div></dl>
    <p class="as-output-period">{{ periodLabel }}：{{ dateLabel }} · 产值将按确认日期归属；当前项目按启动日期筛选。</p>

    <section class="as-panel as-output-panel" aria-labelledby="as-output-design-title" :aria-busy="projectLoading">
      <header class="as-panel-head"><h2 id="as-output-design-title">项目设计产值确认明细</h2><span>设计费 × 已确认节点比例 · 单位：万元</span></header>
      <div v-if="projectError" role="alert" class="as-alert as-alert--error"><span>{{ projectError }}</span><button class="as-button as-button--secondary" type="button" @click="loadProjects">重试项目</button></div>
      <p v-if="projects?.crmSyncing || projects?.crmScopeReady === false || projects?.crmSyncError" class="as-output-inline-note" role="status">{{ projects.crmSyncError || (projects.crmSyncing ? 'CRM 项目范围正在同步，当前仅展示已可读取的项目。' : 'CRM 项目范围暂未就绪，当前仅展示已可读取的项目。') }}</p>
      <div class="as-output-table" tabindex="0" role="region" aria-label="项目设计产值确认明细，可横向滚动" v-on="tableEvents" @click.capture="suppressDrag">
        <table aria-label="项目设计产值确认明细"><thead><tr><th scope="col">项目</th><th scope="col">设计费</th><th v-for="node in DESIGN_OUTPUT_NODES" :key="node.value" scope="col">{{ node.value === 'construction' ? '施工图交付' : node.label }}{{ node.ratio }}%</th><th scope="col">已确认金额</th><th scope="col">确认率</th><th scope="col">归属人</th><th scope="col">操作</th></tr></thead>
          <tbody><tr v-for="row in projectRows" :key="row.id"><th scope="row"><button type="button" class="as-output-link" @click="emit('open-project',row.id)">{{ row.name }}</button><small v-if="row.designOwners?.length">设计负责：{{ row.designOwners.map(person => person.name).join('、') }}</small></th><td v-for="column in 8" :key="column" class="as-output-unavailable">—</td><td><button type="button" class="as-button as-button--secondary as-output-confirm" :aria-label="'确认产值节点：'+row.name" @click="openConfirmation(row)">确认节点</button></td></tr>
            <tr v-if="!projectRows.length"><td colspan="10" class="as-output-empty" role="status">{{ projectLoading ? '正在读取项目…' : projectError ? '项目数据暂不可读' : projects ? '本期暂无可读取的项目' : '项目尚未加载' }}</td></tr></tbody>
        </table>
      </div>
      <ListPagination v-if="projects" :page="projectPage" :page-size="projectSize" :total="projects.total" :total-pages="projects.totalPages" :loading="projectLoading" label="设计产值项目分页" size-label="设计产值每页项目数" @change="projectPage=$event" @update:page-size="projectSize=$event" />
    </section>

    <section class="as-panel as-output-panel" aria-labelledby="as-output-accrual-title" :aria-busy="projectLoading">
      <header class="as-panel-head"><h2 id="as-output-accrual-title">售前配合计提明细</h2><span>毛利 × 配合节点计提比例 · 单位：万元</span></header>
      <div class="as-output-table" tabindex="0" role="region" aria-label="售前配合计提明细，可横向滚动" v-on="tableEvents" @click.capture="suppressDrag">
        <table aria-label="售前配合计提明细"><thead><tr><th scope="col">项目</th><th scope="col">毛利</th><th v-for="node in PRESALES_ACCRUAL_NODES" :key="node.label" scope="col">{{ node.label }}{{ node.ratio }}%</th><th scope="col">已计提金额</th><th scope="col">归属人</th></tr></thead><tbody><tr v-for="row in projectRows" :key="row.id"><th scope="row"><button type="button" class="as-output-link" @click="emit('open-project',row.id)">{{ row.name }}</button></th><td v-for="column in 6" :key="column" class="as-output-unavailable">—</td></tr><tr v-if="!projectRows.length"><td colspan="7" class="as-output-empty">{{ projectLoading ? '正在读取项目…' : projectError ? '项目数据暂不可读' : '本期暂无可读取的项目' }}</td></tr></tbody></table>
      </div>
      <p class="as-output-inline-note">计提比例按原型展示，待维护毛利与计提记录后计算。项目列表与上方明细使用同一分页。</p>
    </section>

    <section class="as-panel as-output-panel" aria-labelledby="as-output-people-title" :aria-busy="peopleLoading">
      <header class="as-panel-head"><h2 id="as-output-people-title">个人产值分摊汇总</h2><span>设计确认产值 + 售前计提产值 · 按周期归属</span></header>
      <p class="as-output-inline-note">以下为本期有负责任务或登记工时的人员，任务按计划开始日期、工时按工作日期筛选；产值分摊及贡献节点待确认。</p>
      <div v-if="peopleError" role="alert" class="as-alert as-alert--error"><span>{{ peopleError }}</span><button type="button" class="as-button as-button--secondary" @click="loadPeople">重试人员</button></div>
      <p v-if="directoryError" class="as-output-inline-note" role="status">部门资料暂不可读。<button type="button" class="as-output-link" @click="loadDirectory">重试部门</button></p>
      <div class="as-output-table" tabindex="0" role="region" aria-label="个人产值分摊汇总，可横向滚动" v-on="tableEvents" @click.capture="suppressDrag">
        <table aria-label="个人产值分摊汇总"><thead><tr><th scope="col">人员</th><th scope="col">部门</th><th scope="col">设计确认产值</th><th scope="col">售前计提产值</th><th scope="col">绩效产值合计</th><th scope="col">产值占比</th><th scope="col">主要贡献节点</th></tr></thead><tbody><tr v-for="person in peopleRows" :key="person.userId"><th scope="row">{{ person.name }}</th><td>{{ outputDepartments(person,directory) || '—' }}</td><td v-for="column in 4" :key="column" class="as-output-unavailable" :class="{'as-output-total':column===3}">—</td><td class="as-output-contribution"><span>待确认</span><small>任务参考：关联 {{ person.projectCount }} 个项目 · 负责 {{ person.taskCount }} 项任务 · 本期工时 {{ person.actualHours }} h</small></td></tr><tr v-if="!peopleRows.length"><td colspan="7" class="as-output-empty" role="status">{{ peopleLoading ? '正在读取任务人员…' : peopleError ? '任务人员数据暂不可读' : people ? '本期暂无任务相关人员，产值分摊记录待补充' : '人员尚未加载' }}</td></tr></tbody></table>
      </div>
      <ListPagination v-if="people" :page="peoplePage" :page-size="peopleSize" :total="people.total" :total-pages="people.totalPages" :loading="peopleLoading" label="个人产值人员分页" size-label="个人产值每页人数" @change="peoplePage=$event" @update:page-size="peopleSize=$event" />
    </section>

    <ModalShell :open="Boolean(confirmation) && active" title="确认设计产值节点" mask-class="as-output-confirm-modal" manage-focus :suspended="suspended" @close="confirmation=null">
      <div class="as-output-confirm-form"><p>{{ confirmation?.name }} · 设计费 <span class="as-output-unavailable">待维护</span></p>
        <label><span>确认节点 <span class="as-output-required">*</span></span><PlatformSelect v-model="confirmationNode" :options="DESIGN_OUTPUT_NODES.map(node=>({value:node.value,label:`${node.label}（${node.ratio}% · 金额待维护）`}))" aria-label="确认产值节点" /></label>
        <label for="as-output-confirm-date"><span>确认日期</span><input id="as-output-confirm-date" v-model="confirmationDate" type="date"></label>
        <p class="as-output-inline-note" role="note">设计费及产值确认记录待补充，暂不能提交确认。流程节点完成不会自动确认产值。</p>
      </div>
      <template #footer><button type="button" class="as-button as-button--secondary" @click="confirmation=null">取消</button><button type="button" class="as-button as-button--primary" disabled>确认</button></template>
    </ModalShell>
  </div>
</template>

<style scoped>
.as-output-page { --output-gap:16px; --output-table-min-width:1080px; display:grid; gap:var(--output-gap); min-width:0; }
.as-output-page .as-page-head, .as-output-page .as-panel { margin-bottom:0; }
.as-output-actions { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
.as-output-actions > :first-child { min-width:100px; }
.as-output-source-note { display:flex; align-items:flex-start; gap:8px; margin:0; border:1px solid var(--as-border); border-radius:8px; padding:10px 14px; background:var(--as-panel); color:var(--as-muted); font-size:12px; line-height:1.6; }
.as-output-source-note svg { flex:none; width:16px; height:16px; margin-top:2px; color:var(--as-primary); }
.as-output-metrics { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; margin:0; }
.as-output-metrics > div { min-width:0; padding:16px; border:1px solid var(--as-border); border-radius:8px; background:var(--as-panel); }
.as-output-metrics dt { color:var(--as-muted); font-size:12px; }
.as-output-metrics dd { display:flex; align-items:baseline; gap:4px; margin:12px 0 6px; font-variant-numeric:tabular-nums; }
.as-output-metrics dd strong { font-size:26px; line-height:1.3; font-weight:650; }
.as-output-metrics dd span { color:var(--as-muted); font-size:12px; }
.as-output-metrics .primary { color:var(--as-primary); }
.as-output-metrics .success { color:var(--as-success); }
.as-output-metrics p, .as-output-period { margin:0; color:var(--as-muted); font-size:12px; line-height:1.5; }
.as-output-panel { min-width:0; overflow:hidden; }
.as-output-panel .as-panel-head { flex-wrap:wrap; gap:8px; }
.as-output-panel .as-panel-head h2 { border-left:3px solid var(--as-primary); padding-left:10px; font-size:14px; }
.as-output-panel .as-panel-head > span { color:var(--as-muted); font-size:12px; }
.as-output-table { min-width:0; overflow:auto; scrollbar-width:none; }
.as-output-table::-webkit-scrollbar { display:none; }
.as-output-table table { width:100%; min-width:var(--output-table-min-width); border-collapse:collapse; font-size:13px; }
.as-output-table th, .as-output-table td { border-bottom:1px solid var(--as-border); padding:14px 12px; text-align:right; font-weight:400; font-variant-numeric:tabular-nums; }
.as-output-table thead th { background:var(--as-soft); color:var(--as-muted); font-size:12px; white-space:nowrap; }
.as-output-table tr > :first-child { width:24%; min-width:200px; max-width:300px; text-align:left; }
.as-output-table tr > :nth-last-child(2), .as-output-table tr > :last-child { text-align:left; }
.as-output-table tbody tr:hover { background:var(--as-soft); }
.as-output-table small { display:block; margin-top:5px; color:var(--as-muted); font-size:12px; line-height:1.6; overflow-wrap:anywhere; }
.as-output-link { border:0; padding:0; background:transparent; color:var(--as-primary); font:inherit; text-align:left; overflow-wrap:anywhere; }
.as-output-link:hover { text-decoration:underline; }
.as-output-unavailable { color:var(--as-muted); }
.as-output-table .as-output-empty { height:104px; max-width:none; color:var(--as-muted); text-align:center; }
.as-output-table .as-output-contribution { min-width:260px; width:30%; }
.as-output-total { color:var(--as-primary); font-weight:600; }
.as-output-inline-note { margin:0; padding:12px 16px; color:var(--as-muted); font-size:12px; line-height:1.6; }
.as-output-confirm { min-height:32px; padding:5px 10px; white-space:nowrap; color:var(--as-primary); }
.as-output-confirm-form { display:grid; gap:16px; color:var(--as-text); font-size:13px; }
.as-output-confirm-form > p { margin:0; color:var(--as-muted); }
.as-output-confirm-form label { display:grid; gap:8px; }
.as-output-confirm-form input { width:100%; height:38px; padding:8px 12px; border:1px solid var(--as-border); border-radius:8px; background:var(--as-panel); color:var(--as-text); font:inherit; }
.as-output-confirm-form .as-output-inline-note { padding:0; }
.as-output-required { color:var(--as-danger); }
@media (max-width:1180px) { .as-output-metrics { grid-template-columns:repeat(2,minmax(0,1fr)); } .as-output-page .as-page-head { align-items:flex-start; flex-wrap:wrap; gap:12px; } }
</style>

<style>
.as-output-confirm-modal { --output-confirm-width:640px; z-index:var(--mj-layer-dialog,170); }
.as-output-confirm-modal .as-modal { width:min(var(--output-confirm-width),100%); }
</style>
