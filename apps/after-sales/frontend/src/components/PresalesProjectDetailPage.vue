<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ArrowLeft, Plus, RotateCcw } from "@lucide/vue";
import { loginSessionIdentityKey } from "@platform-ui";
import { apiGet } from "@/api";
import { serviceApi } from "@/serviceApi";
import { designConfirmationLabels, nodeState, personnelNames, presentNumber, presalesAccrualLabels, projectDate, projectStageLabels } from "@/presalesProjectDetail";
import PresalesProjectTag from "@/components/PresalesProjectTag.vue";
import PresalesProjectTasks from "@/components/PresalesProjectTasks.vue";
import PresalesProjectEditDialog from "@/components/PresalesProjectEditDialog.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import "@/presales-project-detail.css";

const props = defineProps({ projectId: { type: [String, Number], required: true }, session: { type: Object, default: null }, active: Boolean, suspended: Boolean, refreshKey: { type: Number, default: 0 } });
const emit = defineEmits(["back", "updated", "dirty-change", "busy-change"]);
const project = ref(null), crm = ref(null), loading = ref(false), error = ref(""), crmError = ref("");
const taskPane = ref(null), taskDirty = ref(false), taskBusy = ref(false), taskCount = ref(null);
const editorOpen = ref(false), editorDirty = ref(false), editorBusy = ref(false), editor = ref(null);
const dirty = computed(() => taskDirty.value || editorDirty.value), busy = computed(() => taskBusy.value || editorBusy.value);
const discardOpen = ref(false), tab = ref("details"), selectedKey = ref("");
const identity = computed(() => loginSessionIdentityKey(props.session));
const tabs = [["details", "项目详情"], ["tasks", "任务管理"], ["workload", "工作量统计"]];
let sequence = 0, disposed = false, timer, pendingAction, lastLocation = window.location.href;
const info = computed(() => project.value?.businessData?.projectInfo || project.value?.businessData?.projectInfoRecords?.["early-approval"] || {});
const description = computed(() => info.value.info ?? project.value?.summary ?? "");
const nodes = computed(() => [...(project.value?.nodes || [])].sort((a, b) => a.sequence - b.sequence));
const selectedNode = computed(() => nodes.value.find(node => node.nodeKey === selectedKey.value));
const enabledNodes = computed(() => nodes.value.filter(node => node.enabled !== false));
const completed = computed(() => enabledNodes.value.filter(node => node.status === "completed").length);
const progress = computed(() => enabledNodes.value.length ? Math.round(completed.value / enabledNodes.value.length * 100) : null);
const currentNode = computed(() => nodes.value.find(node => node.nodeKey === project.value?.currentNodeKey));
const leads = computed(() => ({
  ...nodes.value.find(node => node.nodeKey === "early-approval")?.businessData?.projectLeads,
  ...project.value?.projectLeads,
}));
const people = computed(() => [["销售负责人", project.value?.ownerName || ""], ["设计负责人", personnelNames(leads.value.design)], ["方案负责人", personnelNames(leads.value.solution)], ["招投标负责人", personnelNames(info.value.tenderOwner)], ["商务负责人", ""]]);
const natures = computed(() => {
  const value = project.value?.sourceCrmId ? crm.value?.integrationWorkTypes : info.value.nature;
  return [...new Set((Array.isArray(value) ? value : typeof value === "string" ? [value] : []).filter(Boolean))];
});
const amount = computed(() => presentNumber(project.value?.sourceCrmId ? crm.value?.amount : info.value.amount, 10000));
const canEdit = computed(() => project.value?.permissions?.canManage === true && !project.value?.deleted && !project.value?.deletedAt);
const canCreate = computed(() => canEdit.value && !["completed", "cancelled"].includes(project.value?.status));
const startedAt = computed(() => projectDate(project.value?.actualStartDate || project.value?.createdAt));
const elapsed = computed(() => {
  const node = selectedNode.value;
  if (!node?.actualStartAt || !node.actualEndAt) return "";
  const difference = Date.parse(node.actualEndAt) - Date.parse(node.actualStartAt);
  return Number.isFinite(difference) && difference >= 0 ? `${presentNumber(difference, 86400000)} 天` : "";
});
const nodeFields = computed(() => {
  const node = selectedNode.value;
  return [["节点状态", nodeState(node)], ["阶段负责人", personnelNames(node?.businessData?.managementAssignment)],
    ["计划开始", projectDate(node?.plannedStartAt)], ["计划结束", projectDate(node?.plannedEndAt)],
    ["实际开始", projectDate(node?.actualStartAt)], ["实际结束", projectDate(node?.actualEndAt)], ["实际工期", elapsed.value], ["管理端状态", ""]];
});
function rememberLocation() { lastLocation = window.location.href; }
function restoreLocation() {
  if (dirty.value || busy.value) return;
  const query = new URLSearchParams(window.location.search);
  tab.value = tabs.some(([key]) => key === query.get("overviewProjectTab")) ? query.get("overviewProjectTab") : "details";
  selectedKey.value = query.get("overviewProjectNode") || "";
  rememberLocation();
}
restoreLocation();
function writeLocation() {
  const url = new URL(window.location.href);
  for (const [key, value] of Object.entries({ overviewProjectTab: tab.value === "details" ? "" : tab.value, overviewProjectNode: selectedKey.value })) {
    if (value) url.searchParams.set(key, value); else url.searchParams.delete(key);
  }
  window.history.replaceState(window.history.state, "", url); rememberLocation();
}
function guard(action) {
  if (busy.value) return;
  if (dirty.value) { pendingAction = action; discardOpen.value = true; }
  else action();
}
function discard() { taskPane.value?.discard(); editor.value?.discard(); taskDirty.value = editorDirty.value = false; editorOpen.value = false; discardOpen.value = false; pendingAction = null; }
function confirmDiscard() { const action = pendingAction; discard(); action?.(); }
function selectTab(key) { guard(() => { tab.value = key; writeLocation(); }); }
async function tabKey(event) {
  const index = tabs.findIndex(([key]) => key === tab.value);
  const target = { ArrowLeft: (index + tabs.length - 1) % tabs.length, ArrowRight: (index + 1) % tabs.length, Home: 0, End: tabs.length - 1 }[event.key];
  if (target === undefined) return;
  event.preventDefault(); selectTab(tabs[target][0]); await nextTick();
  if (!discardOpen.value) document.getElementById(`as-project-page-${tab.value}-tab`)?.focus();
}
function selectNode(node) { selectedKey.value = node.nodeKey; writeLocation(); }
async function loadCrm(item, seq, who) {
  if (!item.sourceCrmId) return;
  try {
    const result = await apiGet(`/api/crm/opportunities/${encodeURIComponent(item.sourceCrmId)}`);
    if (seq !== sequence || who !== identity.value || disposed || !props.active) return;
    if (String(result?.item?.id) !== String(item.sourceCrmId)) throw new Error("CRM 返回的项目关联不一致，请重试。");
    crm.value = result.item;
  } catch (reason) {
    if (seq === sequence && who === identity.value && !disposed) { crm.value = null; crmError.value = reason.message || "CRM 项目资料读取失败，请重试。"; }
  }
}
async function load({ silent = false } = {}) {
  if (!props.active || disposed || dirty.value || busy.value || editorOpen.value) return;
  const seq = ++sequence, who = identity.value;
  if (!silent) loading.value = true;
  error.value = crmError.value = "";
  try {
    const result = await serviceApi.getProject(props.projectId);
    if (seq !== sequence || who !== identity.value || disposed || !props.active) return;
    const item = result?.item || result?.project || result?.data || result;
    if (String(item?.id) !== String(props.projectId) || item?.serviceType !== "presales") throw new Error("项目详情返回不一致，请重试。");
    if (!item.sourceCrmId || item.sourceCrmId !== project.value?.sourceCrmId) crm.value = null;
    project.value = item;
    if (!nodes.value.some(node => node.nodeKey === selectedKey.value)) selectedKey.value = item.currentNodeKey || nodes.value[0]?.nodeKey || "";
    await loadCrm(item, seq, who);
  } catch (reason) {
    if (seq === sequence && who === identity.value && !disposed) { project.value = crm.value = null; taskCount.value = null; error.value = reason.message || "项目详情读取失败，请重试。"; }
  } finally { if (seq === sequence) loading.value = false; }
}
watch(dirty, value => emit("dirty-change", value));
watch(busy, value => emit("busy-change", value));
watch(project, async (value, previous) => { if (value && !previous) { await nextTick(); document.getElementById("as-project-read-title")?.focus({ preventScroll: true }); } });
watch(() => [props.projectId, identity.value, props.active, props.refreshKey], (next, previous) => {
  sequence++; loading.value = false;
  if (!previous || next[0] !== previous[0] || next[1] !== previous[1]) {
    project.value = crm.value = null; taskCount.value = null; error.value = crmError.value = ""; discard(); restoreLocation();
  }
  if (props.active) void load();
}, { immediate: true });
function refreshVisible() { if (!document.hidden) void load({ silent: true }); }
function openEditor() { if (canEdit.value && !busy.value && !dirty.value) editorOpen.value = true; }
function projectSaved(item) { project.value = item; editorOpen.value = false; editorDirty.value = false; emit("updated"); }
onMounted(() => {
  window.addEventListener("popstate", restoreLocation); window.addEventListener("focus", refreshVisible);
  document.addEventListener("visibilitychange", refreshVisible); timer = window.setInterval(refreshVisible, 30000);
});
onBeforeUnmount(() => { disposed = true; sequence++; window.clearInterval(timer); window.removeEventListener("popstate", restoreLocation); window.removeEventListener("focus", refreshVisible); document.removeEventListener("visibilitychange", refreshVisible); });
defineExpose({ discard, savedLocation: () => lastLocation });
</script>

<template>
  <div class="as-page as-project-read-page" :aria-busy="loading" :inert="editorOpen ? true : undefined">
    <header class="as-project-read-actions">
      <button type="button" class="as-button as-button--secondary" :disabled="busy" @click="guard(()=>emit('back'))"><ArrowLeft />返回项目管理</button>
      <div><button type="button" class="as-button as-button--secondary" :disabled="loading || busy || dirty" aria-label="刷新项目详情" @click="load()"><RotateCcw />刷新</button><button v-if="canEdit" type="button" class="as-button as-button--secondary" :disabled="busy || dirty" @click="openEditor">管理员编辑</button><button v-if="canCreate" type="button" class="as-button as-button--primary" :disabled="busy || dirty" @click="taskPane?.create()"><Plus />发布任务</button></div>
    </header>
    <p v-if="error" class="as-project-view-error" role="alert">{{ error }} <button type="button" class="as-task-text-button" @click="load()">重试</button></p>
    <p v-if="loading && !project" class="as-project-view-loading" role="status">正在读取项目详情…</p>
    <template v-if="project">
      <section class="as-project-view-card as-project-read-summary" aria-labelledby="as-project-read-title">
        <div class="as-project-read-title"><h1 id="as-project-read-title" tabindex="-1">{{ project.name }}</h1><PresalesProjectTag v-if="project.crmStage" kind="stage" :label="project.crmStage" /><PresalesProjectTag v-if="project.statusLabel" kind="status" :value="project.status" :label="project.statusLabel" /></div>
        <dl class="as-project-read-summary-fields"><div><dt>客户</dt><dd>{{ project.customer }}</dd></div><div><dt>服务类型</dt><dd>{{ project.serviceTypeLabel }}</dd></div><div><dt>当前节点</dt><dd>{{ currentNode?.name }}</dd></div><div><dt>启动时间</dt><dd>{{ startedAt }}</dd></div><div><dt>流程进度</dt><dd>{{ progress===null ? '' : progress+'%' }}</dd></div></dl>
        <progress v-if="progress!==null" class="as-project-read-progress" :value="progress" max="100" aria-label="售前项目流程进度" />
      </section>
      <nav class="as-project-read-tabs" role="tablist" aria-label="项目详情视图" @keydown="tabKey">
        <button v-for="[key,label] in tabs" :id="`as-project-page-${key}-tab`" :key="key" type="button" role="tab" :aria-controls="`as-project-page-${key}-panel`" :aria-selected="tab===key" :tabindex="tab===key?0:-1" :disabled="busy" @click="selectTab(key)">{{ label }}<template v-if="key==='tasks' && taskCount!==null">（{{ taskCount }}）</template></button>
      </nav>
      <section v-show="tab==='details'" id="as-project-page-details-panel" role="tabpanel" aria-labelledby="as-project-page-details-tab" class="as-project-read-columns">
        <div class="as-project-read-stack">
          <section class="as-project-view-card" aria-labelledby="as-project-basic-title"><header class="as-project-view-card-head"><h2 id="as-project-basic-title">基本信息</h2><button v-if="canEdit" type="button" class="as-button as-button--secondary" :disabled="busy || dirty" @click="openEditor">管理员编辑</button></header>
            <p v-if="crmError" class="as-project-view-error" role="alert">{{ crmError }} <button type="button" class="as-task-text-button" @click="load()">重试</button></p>
            <dl class="as-project-read-fields"><div><dt>客户 / 学校</dt><dd>{{ project.customer }}</dd></div><div><dt>教学楼</dt><dd></dd></div><div><dt>教室数量</dt><dd></dd></div><div><dt>项目面积（㎡）</dt><dd>{{ presentNumber(info.totalArea) }}</dd></div><div><dt>项目金额（万元）</dt><dd>{{ amount }}</dd></div><div><dt>项目类型</dt><dd class="as-project-read-tags"><PresalesProjectTag v-for="nature in natures" :key="nature" :label="nature" /></dd></div></dl>
          </section>
          <section class="as-project-view-card" aria-labelledby="as-project-summary-title"><header class="as-project-view-card-head"><h2 id="as-project-summary-title">项目概况</h2></header><p class="as-project-read-description">{{ description }}</p></section>
          <section class="as-project-view-card" aria-labelledby="as-project-dates-title"><header class="as-project-view-card-head"><h2 id="as-project-dates-title">项目各阶段时间记录</h2></header><dl class="as-project-read-stage-dates"><div v-for="label in projectStageLabels" :key="label"><dt>{{ label }}</dt><dd>{{ label==='方案渗透' ? projectDate(crm?.schemePenetrationAt) : '' }}</dd></div></dl></section>
          <section class="as-project-view-card" aria-labelledby="as-project-people-title"><header class="as-project-view-card-head"><h2 id="as-project-people-title">项目人员配置</h2></header><dl class="as-project-read-people"><div v-for="[role,name] in people" :key="role"><span v-if="name" class="as-project-read-avatar" aria-hidden="true">{{ name.slice(0,1) }}</span><div><dt>{{ role }}</dt><dd>{{ name }}</dd></div></div></dl></section>
        </div>
        <div class="as-project-read-stack">
          <section class="as-project-view-card" aria-labelledby="as-project-nodes-title"><header class="as-project-view-card-head"><h2 id="as-project-nodes-title">售前项目流程</h2><span v-if="nodes.length">共 {{ nodes.length }} 个节点 · 点击节点查看详情</span></header>
            <div v-if="progress!==null" class="as-project-read-node-progress"><span>完成 {{ progress }}%</span><progress :value="progress" max="100" aria-label="已完成节点比例" /><span>{{ currentNode?.name }}</span></div>
            <div class="as-project-read-nodes"><button v-for="node in nodes" :key="node.nodeKey" type="button" :data-status="node.enabled===false?'disabled':node.status" :aria-label="`${node.sequence}. ${node.name}`" :aria-pressed="selectedKey===node.nodeKey" @click="selectNode(node)"><small>{{ node.sequence }}</small><strong>{{ node.name }}</strong><span>{{ nodeState(node) }}</span></button></div>
          </section>
          <section class="as-project-view-card" aria-labelledby="as-project-node-detail-title"><header class="as-project-view-card-head"><h2 id="as-project-node-detail-title">{{ selectedNode?.name ? selectedNode.name+' - ' : '' }}节点详情</h2><span>{{ nodeState(selectedNode) }}</span></header><dl class="as-project-read-node-fields"><div v-for="[label,value] in nodeFields" :key="label"><dt>{{ label }}</dt><dd>{{ value }}</dd></div></dl></section>
        </div>
      </section>
      <section v-show="tab==='tasks'" id="as-project-page-tasks-panel" role="tabpanel" aria-labelledby="as-project-page-tasks-tab"><PresalesProjectTasks ref="taskPane" :project="project" :session="session" :active="active" :suspended="suspended || discardOpen || editorOpen" @dirty-change="taskDirty=$event" @busy-change="taskBusy=$event" @count-change="taskCount=$event" @location-change="rememberLocation" @show-project="selectTab('details')" /></section>
      <section v-show="tab==='workload'" id="as-project-page-workload-panel" role="tabpanel" aria-labelledby="as-project-page-workload-tab" class="as-project-read-stack">
        <section class="as-project-view-card" aria-labelledby="as-project-design-title"><header class="as-project-view-card-head"><h2 id="as-project-design-title">设计费确认明细</h2></header><div class="as-project-view-table" tabindex="0" role="region" aria-label="设计费确认明细，可横向滚动"><table aria-label="设计费确认明细"><thead><tr><th scope="col">确认节点</th><th scope="col">比例</th><th scope="col">金额</th><th scope="col">确认时间</th><th scope="col">归属人</th></tr></thead><tbody><tr v-for="label in designConfirmationLabels" :key="label"><th scope="row">{{ label }}</th><td></td><td></td><td></td><td></td></tr></tbody></table></div></section>
        <section class="as-project-view-card" aria-labelledby="as-project-accrual-title"><header class="as-project-view-card-head"><h2 id="as-project-accrual-title">售前配合计提明细</h2></header><div class="as-project-view-table" tabindex="0" role="region" aria-label="售前配合计提明细，可横向滚动"><table aria-label="售前配合计提明细"><thead><tr><th scope="col">计提项</th><th scope="col">比例</th><th scope="col">金额</th><th scope="col">完成时间</th><th scope="col">归属人</th></tr></thead><tbody><tr v-for="label in presalesAccrualLabels" :key="label"><th scope="row">{{ label }}</th><td></td><td></td><td></td><td></td></tr></tbody></table></div></section>
        <section class="as-project-view-card" aria-labelledby="as-project-output-title"><header class="as-project-view-card-head"><h2 id="as-project-output-title">产值口径说明</h2></header><p class="as-project-read-description"></p></section>
      </section>
    </template>
    <UnsavedChangesDialog :open="discardOpen" :layer="3300" @cancel="discardOpen=false;pendingAction=null" @confirm="confirmDiscard" />
  </div>
  <PresalesProjectEditDialog v-if="editorOpen && project" ref="editor" :project="project" :crm="crm" :suspended="suspended" @close="editorOpen=false" @updated="project=$event" @saved="projectSaved" @dirty-change="editorDirty=$event" @busy-change="editorBusy=$event" />
</template>
