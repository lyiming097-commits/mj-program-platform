<script setup>
import { projectLevelLabel } from "@/presalesProjectInfo";
import { interactionPending } from "@/useQuietRefresh";
import { loginSessionPrincipalKey } from "@/features/dingTalkSessionRecovery";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ArrowLeft, ChevronDown, Plus, RotateCcw } from "@lucide/vue";
import { apiGet } from "@/api";
import { serviceApi } from "@/serviceApi";
import { designConfirmationLabels, nodeState, personnelNames, presentNumber, presalesAccrualLabels, projectDate, projectDateTime, projectDeliveryMonth, projectStageLabels } from "@/presalesProjectDetail";
import { projectNatures, crmSalesContent, crmWorkTypes } from '@/presalesProjectNatures';
import PresalesDeliverables from "@/components/PresalesDeliverables.vue";
import PresalesProjectTag from "@/components/PresalesProjectTag.vue";
import PresalesProjectTasks from "@/components/PresalesProjectTasks.vue";
import PresalesProjectAccounting from "@/components/PresalesProjectAccounting.vue";
import PresalesProjectFlow from "@/components/PresalesProjectFlow.vue";
import PresalesProjectFees from '@/components/PresalesProjectFees.vue';
import PresalesRequirementDocuments from '@/components/PresalesRequirementDocuments.vue';
import PresalesProjectPersonnel from '@/components/PresalesProjectPersonnel.vue';
import PresalesProjectOverview from "@/components/PresalesProjectOverview.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import "@/presales-project-detail.css";
import { pushPresalesLocation } from '@/presalesLocation';

const props = defineProps({ monetary:Boolean, projectId: { type: [String, Number], required: true }, session: { type: Object, default: null }, active: Boolean, suspended: Boolean, backLabel: { type: String, default: "返回项目管理" }, refreshKey: { type: Number, default: 0 } });
const emit = defineEmits(["back", "edit-project", "dirty-change", "busy-change", "open-task"]);
const project = ref(null), crm = ref(null), loading = ref(false), error = ref(""), crmError = ref("");
const deliverablePane=ref(null),nodeDeliverablePane=ref(null),deliverableDirty=ref(false),deliverableBusy=ref(false),nodeDeliverableDirty=ref(false),nodeDeliverableBusy=ref(false);
const taskPane = ref(null), accountingPane = ref(null), taskDirty = ref(false), taskBusy = ref(false), accountingDirty=ref(false), accountingBusy=ref(false), taskCount = ref(null);
const metadataPane=ref(null),metadataDirty=ref(false),metadataBusy=ref(false),flowCollapsed=ref(false);
const personnelPane=ref(null),personnelDirty=ref(false),personnelBusy=ref(false);
const overviewPane=ref(null),overviewDirty=ref(false),overviewBusy=ref(false);
const personnelEditing=ref(false),overviewEditing=ref(false);
const editingInfo=computed(()=>personnelEditing.value || overviewEditing.value);
const dirty=computed(()=>deliverableDirty.value||nodeDeliverableDirty.value||taskDirty.value||accountingDirty.value||metadataDirty.value||overviewDirty.value||personnelDirty.value),busy=computed(()=>deliverableBusy.value||nodeDeliverableBusy.value||taskBusy.value||accountingBusy.value||metadataBusy.value||overviewBusy.value||personnelBusy.value);
const discardOpen = ref(false), tab = ref("details"), selectedKey = ref("");
const identity = computed(() => loginSessionPrincipalKey(props.session));
const tabs = [["details", "项目流程详情"], ["info", "项目信息"], ["history", "版本与留痕"]];
let commitTimer, inFlight=false;
let sequence = 0, disposed = false, timer, pendingAction, lastLocation = window.location.href;
const info = computed(() => project.value?.businessData?.projectInfo || project.value?.businessData?.projectInfoRecords?.["early-approval"] || {});
const description = computed(() => info.value.info ?? project.value?.summary ?? "");
const nodes = computed(() => [...(project.value?.nodes || [])].sort((a, b) => a.sequence - b.sequence));
const selectedNode = computed(() => nodes.value.find(node => node.nodeKey === selectedKey.value));
const enabledNodes = computed(() => nodes.value.filter(node => node.enabled !== false));
const completed = computed(() => enabledNodes.value.filter(node => node.status === "completed").length);
const progress = computed(() => enabledNodes.value.length ? Math.round(completed.value / enabledNodes.value.length * 100) : null);
const activeNodes = computed(() => nodes.value.filter(node => node.enabled !== false && ["active", "in_progress"].includes(node.status)));
const events = computed(() => [...(project.value?.events || [])].sort((a,b) => String(b.createdAt).localeCompare(String(a.createdAt))));
const currentNode = computed(() => nodes.value.find(node => node.nodeKey === project.value?.currentNodeKey));
const leads = computed(() => ({
  ...nodes.value.find(node => node.nodeKey === "early-approval")?.businessData?.projectLeads,
  ...project.value?.projectLeads,
}));
const people = computed(() => [["销售负责人", project.value?.ownerName || ""], ["设计负责人", personnelNames(leads.value.design)], ["方案负责人", personnelNames(leads.value.solution)], ["招投标负责人", ""], ["商务负责人", ""]]);
const natures = computed(() => {
  const value = project.value?.sourceCrmId ? crmWorkTypes(crm.value?.integrationWorkTypes) : info.value.nature;
  return projectNatures(value);
});
const amount = computed(() => presentNumber(project.value?.sourceCrmId ? crm.value?.amount : info.value.amount, 10000));
const canEdit = computed(() => project.value?.permissions?.canManage === true);
const canCreate = computed(() => canEdit.value && !["completed", "cancelled"].includes(project.value?.status));
const startedAt = computed(() => props.monetary ? (project.value?.supportedPresalesCapabilities?.includes('authoritativeStart') ? projectDate(project.value.presalesStartedAt) || '未记录' : '未接入') : projectDate(project.value?.actualStartDate || project.value?.createdAt));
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
    ["实际开始", props.monetary ? projectDateTime(node?.actualStartAt) || (node?.status === 'pending' ? '尚未开始' : '未记录') : projectDate(node?.actualStartAt)],
    ["实际结束", props.monetary ? projectDateTime(node?.actualEndAt) || '未记录' : projectDate(node?.actualEndAt)], ["实际工期", elapsed.value], ["管理端状态", ""]];
});
function rememberLocation() { lastLocation = window.location.href; }
function restoreLocation() {
  if (dirty.value || busy.value) return;
  const query = new URLSearchParams(window.location.search);
  const requested = { tasks: "details", workload: "info" }[query.get("overviewProjectTab")] || query.get("overviewProjectTab");
  tab.value = tabs.some(([key]) => key === requested) ? requested : "details";
  selectedKey.value = query.get("overviewProjectNode") || "";
  flowCollapsed.value = query.get('overviewProjectFlowCollapsed') === '1';
  rememberLocation();
}
restoreLocation();
function writeLocation() {
  const url = new URL(window.location.href);
  for (const [key, value] of Object.entries({ overviewProjectTab: tab.value === "details" ? "" : tab.value, overviewProjectNode: selectedKey.value, overviewProjectFlowCollapsed: flowCollapsed.value ? '1' : '' })) {
    if (value) url.searchParams.set(key, value); else url.searchParams.delete(key);
  }
  if(url.href!==window.location.href) {
    if(props.monetary) pushPresalesLocation(url);
    else window.history.replaceState(window.history.state, "", url);
  }
  rememberLocation();
}
function guard(action) {
  if (busy.value) return;
  if (dirty.value) { pendingAction = action; discardOpen.value = true; }
  else action();
}
function discard() { deliverablePane.value?.discard();nodeDeliverablePane.value?.discard();deliverableDirty.value=nodeDeliverableDirty.value=false; taskPane.value?.discard(); accountingPane.value?.discard(); metadataPane.value?.discard(); overviewPane.value?.discard(); personnelPane.value?.discard(); personnelDirty.value=false; taskDirty.value = accountingDirty.value = metadataDirty.value = overviewDirty.value = false; discardOpen.value = false; pendingAction = null; }
function confirmDiscard() { const action = pendingAction; discard(); action?.(); }
function selectTab(key) { guard(() => { tab.value = key; writeLocation(); }); }
async function tabKey(event) {
  const index = tabs.findIndex(([key]) => key === tab.value);
  const target = { ArrowLeft: (index + tabs.length - 1) % tabs.length, ArrowRight: (index + 1) % tabs.length, Home: 0, End: tabs.length - 1 }[event.key];
  if (target === undefined) return;
  event.preventDefault(); selectTab(tabs[target][0]); await nextTick();
  if (!discardOpen.value) document.getElementById(`as-project-page-${tab.value}-tab`)?.focus();
}
function selectNode(node) { guard(()=>{selectedKey.value = node.nodeKey;if(props.monetary)taskPane.value?.filterNode(node.id);writeLocation();}); }
function toggleFlow(){flowCollapsed.value=!flowCollapsed.value;writeLocation();}
function editMetadata(){guard(async()=>{tab.value='info';writeLocation();await nextTick();overviewPane.value?.focus();});}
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
  if (!props.active || disposed || dirty.value || busy.value || (silent&&(inFlight||editingInfo.value||interactionPending()||document.hidden))) return;
  inFlight=true;
  const seq = ++sequence, who = identity.value, projectAtRead = project.value;
  if (!silent) loading.value = true;
  error.value = crmError.value = "";
  try {
    const result = await serviceApi.getProject(props.projectId);
    if (seq !== sequence || who !== identity.value || disposed || !props.active) return;
    const item = result?.item || result?.project || result?.data || result;
    if (String(item?.id) !== String(props.projectId) || item?.serviceType !== "presales") throw new Error("项目详情返回不一致，请重试。");
    if (!item.sourceCrmId || item.sourceCrmId !== project.value?.sourceCrmId) crm.value = null;
    async function commit(){
      if(seq!==sequence||who!==identity.value||disposed||!props.active)return;
      if(silent && project.value!==projectAtRead)return;
      if(dirty.value||busy.value||(silent&&editingInfo.value)||interactionPending()){clearTimeout(commitTimer);commitTimer=setTimeout(()=>void commit(),200);return;}
      if(JSON.stringify(project.value)!==JSON.stringify(item))project.value=item;
      if(!nodes.value.some(node=>node.nodeKey===selectedKey.value))selectedKey.value=item.currentNodeKey||nodes.value[0]?.nodeKey||"";
      await loadCrm(item,seq,who);
    }
    await commit();
  } catch (reason) {
    if (seq === sequence && who === identity.value && !disposed) { if(!silent||[401,403,404].includes(Number(reason.status))){project.value = crm.value = null; taskCount.value = null;} error.value = reason.message || "项目详情读取失败，请重试。"; }
  } finally { if (seq === sequence) {loading.value = false;inFlight=false;} }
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
onMounted(() => {
  window.addEventListener("popstate", restoreLocation); window.addEventListener("focus", refreshVisible);
  document.addEventListener("visibilitychange", refreshVisible); timer = window.setInterval(refreshVisible, 30000);
});
onBeforeUnmount(() => { disposed = true; sequence++;clearTimeout(commitTimer);window.clearInterval(timer); window.removeEventListener("popstate", restoreLocation); window.removeEventListener("focus", refreshVisible); document.removeEventListener("visibilitychange", refreshVisible); });
defineExpose({ discard, savedLocation: () => lastLocation });
</script>

<template>
  <div class="as-page as-project-read-page" :class="{'as-platform-project-detail':monetary}" :aria-busy="loading">
    <header class="as-project-read-actions">
      <button type="button" class="as-button as-button--secondary" :disabled="busy" @click="guard(()=>emit('back'))"><ArrowLeft />{{ backLabel }}</button>
      <div><button type="button" class="as-button as-button--secondary" :disabled="loading || busy || dirty" aria-label="刷新项目详情" @click="load()"><RotateCcw />刷新</button><button v-if="canEdit" type="button" class="as-button as-button--secondary" :disabled="busy || dirty" @click="emit('edit-project', { id: project.id, nodeKey: selectedKey })">管理员编辑</button><button v-if="canCreate" type="button" class="as-button as-button--primary" :disabled="busy || dirty" @click="taskPane?.create()"><Plus />发布任务</button></div>
    </header>
    <p v-if="error" class="as-project-view-error" role="alert">{{ error }} <button type="button" class="as-task-text-button" @click="load()">重试</button></p>
    <p v-if="loading && !project" class="as-project-view-loading" role="status">正在读取项目详情…</p>
    <p v-if="monetary && crmError" class="as-project-view-error" role="alert">{{ crmError }} <button type="button" class="as-task-text-button" :disabled="busy || dirty" @click="load()">重试</button></p>
    <template v-if="project">
      <section class="as-project-view-card as-project-read-summary" aria-labelledby="as-project-read-title">
        <div class="as-project-read-title"><h1 id="as-project-read-title" tabindex="-1">{{ project.name }}</h1><PresalesProjectTag v-if="project.crmStage" kind="stage" :label="project.crmStage" /><PresalesProjectTag v-if="project.statusLabel" kind="status" :value="project.status" :label="project.statusLabel" /><div v-if="monetary" class="as-platform-project-flags"><span class="as-platform-project-level">项目等级：{{ projectLevelLabel(info) }}</span><span class="as-platform-project-urgency" :data-urgency="info.urgency">紧急程度：{{ info.urgency || '未填写' }}</span></div><PresalesProjectTag v-else-if="info.urgency" :label="info.urgency" /></div>
        <dl class="as-project-read-summary-fields"><template v-if="monetary"><div><dt>客户</dt><dd>{{ project.customer || '未填写' }}</dd></div><div><dt>服务类型</dt><dd>{{ project.serviceTypeLabel || '售前服务' }}</dd></div></template><div v-else><dt>项目编号</dt><dd>{{ project.code }}</dd></div><div><dt>当前节点</dt><dd>{{ activeNodes.length ? activeNodes.map(n=>n.name).join('、') : currentNode?.name }}</dd></div><div><dt>启动时间</dt><dd>{{ startedAt }}</dd></div><template v-if="monetary"><div><dt>CRM 阶段</dt><dd>{{ crm?.stage || project.crmStage || '未填写' }}</dd></div><div><dt>启动时间止</dt><dd>{{ projectDeliveryMonth(project) }}</dd></div></template><div v-if="!monetary"><dt>流程进度</dt><dd>{{ progress===null ? '' : progress+'%' }}</dd></div></dl>
        <progress v-if="!monetary && progress!==null" class="as-project-read-progress" :value="progress" max="100" aria-label="售前项目流程进度" />
      </section>
      <div v-if="!monetary" class="as-project-read-columns">
        <section v-if="!monetary" class="as-project-view-card" aria-labelledby="as-project-basic-title"><header class="as-project-view-card-head"><h2 id="as-project-basic-title">基本信息</h2><button v-if="monetary && canEdit" type="button" class="as-task-text-button" :disabled="busy" @click="editMetadata">编辑资料</button></header>
          <p v-if="crmError" class="as-project-view-error" role="alert">{{ crmError }} <button type="button" class="as-task-text-button" @click="load()">重试</button></p>
          <dl v-if="monetary" class="as-project-read-fields as-platform-basic-fields"><div><dt>客户 / 学校</dt><dd>{{ project.customer || '未填写' }}</dd></div><div><dt>教学楼</dt><dd>{{ info.buildingName || (project.supportedPresalesProjectInfoFields?.includes('buildingName')?'未填写':'未接入') }}</dd></div><div><dt>教室数量</dt><dd>{{ info.classroomCount==null ? (project.supportedPresalesProjectInfoFields?.includes('classroomCount')?'未填写':'未接入') : info.classroomCount+' 间' }}</dd></div><div><dt>项目总面积（㎡）</dt><dd>{{ presentNumber(info.totalArea) || '未填写' }}</dd></div><div><dt>项目金额（万元）</dt><dd>{{ crmError?'读取失败':amount || '未填写' }}</dd></div><div><dt>{{ monetary ? '项目类型' : '项目性质' }}</dt><dd>{{ crmError ? '读取失败' : natures.join('、') || '未填写' }}</dd></div></dl>
          <dl v-else class="as-project-read-fields"><div><dt>客户 / 学校</dt><dd>{{ project.customer }}</dd></div><div><dt>销售负责人</dt><dd>{{ project.ownerName }}</dd></div><div><dt>项目等级</dt><dd>{{ projectLevelLabel(info) }}</dd></div><div><dt>项目总面积（㎡）</dt><dd>{{ presentNumber(info.totalArea) }}</dd></div><div><dt>设计面积（㎡）</dt><dd>{{ presentNumber(info.designArea) }}</dd></div><div><dt>项目金额（万元）</dt><dd>{{ amount }}</dd></div><div><dt>{{ monetary ? '项目类型' : '项目性质' }}</dt><dd class="as-project-read-tags"><PresalesProjectTag v-for="nature in natures" :key="nature" :label="nature" /></dd></div><div><dt>紧急程度</dt><dd>{{ info.urgency }}</dd></div><div><dt>预计招标</dt><dd>{{ projectDate(info.expectedBidAt) }}</dd></div></dl>
        </section>
        <section v-if="!monetary" class="as-project-view-card" aria-labelledby="as-project-summary-title"><header class="as-project-view-card-head"><h2 id="as-project-summary-title">项目概况</h2></header><p class="as-project-read-description">{{ description }}</p></section>
      </div>
      <nav class="as-project-read-tabs" role="tablist" aria-label="项目详情视图" @keydown="tabKey"><button v-for="[key,label] in tabs" :id="`as-project-page-${key}-tab`" :key="key" type="button" role="tab" :aria-controls="`as-project-page-${key}-panel`" :aria-selected="tab===key" :tabindex="tab===key?0:-1" :disabled="busy" @click="selectTab(key)">{{ label }}</button></nav>
      <section v-show="tab==='details'" id="as-project-page-details-panel" role="tabpanel" aria-labelledby="as-project-page-details-tab" class="as-project-read-stack">
        <section class="as-project-view-card as-project-flow-panel" aria-labelledby="as-project-nodes-title"><header class="as-project-view-card-head"><h2 id="as-project-nodes-title">售前项目流程</h2><span>{{ completed }} / {{ enabledNodes.length }} 个节点已完成</span><button v-if="monetary" type="button" class="as-task-text-button as-platform-flow-toggle" :aria-expanded="!flowCollapsed" aria-controls="as-project-flow-content" @click="toggleFlow"><ChevronDown :class="{'is-collapsed':flowCollapsed}" />{{ flowCollapsed?'展开流程':'收起流程' }}</button></header><div v-if="monetary" class="as-platform-flow-progress"><span>完成 {{ progress ?? 0 }}%</span><progress :value="progress ?? 0" max="100" aria-label="售前项目流程进度" /><span>{{ activeNodes.map(n=>n.name).join('、') || currentNode?.name || '暂无进行中节点' }}</span></div><div id="as-project-flow-content" v-show="!monetary || !flowCollapsed"><PresalesProjectFlow :platform-view="monetary" :nodes="nodes" :selected-key="selectedKey" @select="selectNode" /></div></section>
        <PresalesProjectPersonnel v-if="monetary" ref="personnelPane" :project="project" :active="active && tab==='details'" :suspended="suspended || discardOpen || overviewDirty || overviewBusy || taskDirty || taskBusy || accountingDirty || accountingBusy || metadataBusy" @editing-change="personnelEditing=$event" @dirty-change="personnelDirty=$event" @busy-change="personnelBusy=$event" @saved="project=$event" @reload="load()" />
        <div class="as-project-process-columns">
          <PresalesProjectTasks ref="taskPane" :platform-view="monetary" page-details :selected-node-id="selectedNode?.id" :project="project" :session="session" :active="active" :suspended="suspended || discardOpen" @dirty-change="taskDirty=$event" @busy-change="taskBusy=$event" @count-change="taskCount=$event" @location-change="rememberLocation" @show-project="selectTab('details')" @open-task="emit('open-task',$event)" />
          <aside class="as-project-read-stack">
            <section class="as-project-view-card" aria-labelledby="as-project-node-detail-title"><header class="as-project-view-card-head"><h2 id="as-project-node-detail-title">{{ selectedNode?.name ? selectedNode.name+' - ' : '' }}节点详情</h2><button v-if="canEdit" type="button" class="as-task-text-button" :disabled="busy || dirty" @click="emit('edit-project',{id:project.id,nodeKey:selectedKey})">查看与办理</button></header><dl class="as-project-read-node-fields"><div v-for="[label,value] in nodeFields" :key="label"><dt>{{ label }}</dt><dd>{{ value || (monetary ? '未填写' : '') }}</dd></div></dl><p v-if="monetary" class="as-task-note">任务与节点独立办理；完成任务不会自动通过节点。</p></section>
            <PresalesDeliverables v-if="monetary && selectedNode" ref="nodeDeliverablePane" :project-id="project.id" :node="selectedNode" :active="active && tab==='details'" :editable="canCreate && selectedNode.permissions?.canEdit!==false" :blocked="suspended || busy || discardOpen" @dirty-change="nodeDeliverableDirty=$event" @busy-change="nodeDeliverableBusy=$event" />
            <section v-if="!monetary" class="as-project-view-card" aria-labelledby="as-project-people-title"><header class="as-project-view-card-head"><h2 id="as-project-people-title">项目人员配置</h2></header><dl class="as-project-read-people"><div v-for="[role,name] in people" :key="role"><span v-if="name" class="as-project-read-avatar" aria-hidden="true">{{ name.slice(0,1) }}</span><div><dt>{{ role }}</dt><dd>{{ name || (monetary ? '未分派' : '') }}</dd></div></div></dl></section>
          </aside>
        </div>
      </section>
      <section v-show="tab==='info'" id="as-project-page-info-panel" role="tabpanel" aria-labelledby="as-project-page-info-tab" class="as-project-read-stack">
        <PresalesProjectOverview v-if="monetary" ref="overviewPane" :project-types="natures" :amount="amount" :crm-error="crmError" :project="project" :active="active && tab==='info'" :suspended="suspended || discardOpen || metadataDirty || metadataBusy || taskBusy || accountingBusy || personnelDirty || personnelBusy" @editing-change="overviewEditing=$event" @dirty-change="overviewDirty=$event" @busy-change="overviewBusy=$event" @saved="project=$event" @reload="load()" />
        <PresalesDeliverables v-if="monetary" ref="deliverablePane" :editable="canEdit" :project-id="project.id" :active="active && tab==='info'" :blocked="suspended || busy || discardOpen" @dirty-change="deliverableDirty=$event" @busy-change="deliverableBusy=$event" />
        <template v-if="monetary"><PresalesProjectFees :source-crm-id="project.sourceCrmId" :identity-key="identity" embedded /><PresalesRequirementDocuments :project-id="project.id" :editable="canEdit && active && tab==='info' && !suspended && !discardOpen && !busy && !overviewDirty && !personnelDirty" @busy-change="metadataBusy=$event" /></template>
        <section v-if="!monetary" class="as-project-view-card" aria-labelledby="as-project-source-title"><header class="as-project-view-card-head"><h2 id="as-project-source-title">项目资料</h2></header><dl class="as-project-read-fields"><div><dt>项目来源</dt><dd>{{ project.sourceCrmId ? 'CRM 项目' : '本地项目' }}</dd></div><div><dt>项目地址</dt><dd>{{ project.address }}</dd></div><div><dt>创建时间</dt><dd>{{ projectDate(project.createdAt) }}</dd></div><div><dt>最近更新</dt><dd>{{ projectDate(project.updatedAt) }}</dd></div><div><dt>申请原因</dt><dd>{{ info.reason || project.businessData?.applicationReason }}</dd></div></dl><p class="as-task-note">需求文档、节点附件与项目资料编辑可通过“管理员编辑”查看和办理。</p></section>
        <section v-if="!monetary" class="as-project-view-card" aria-labelledby="as-project-dates-title"><header class="as-project-view-card-head"><h2 id="as-project-dates-title">项目各阶段时间记录</h2></header><dl class="as-project-read-stage-dates"><div v-for="label in projectStageLabels" :key="label"><dt>{{ label }}</dt><dd>{{ label==='方案渗透' ? projectDate(crm?.schemePenetrationAt) : '' }}</dd></div></dl></section>
        <PresalesProjectAccounting v-if="monetary" ref="accountingPane" :project-id="projectId" :session="session" :active="active" :suspended="suspended || discardOpen" @dirty-change="accountingDirty=$event" @busy-change="accountingBusy=$event" @changed="load({silent:true})" />
        <section v-else class="as-project-view-card" aria-labelledby="as-project-design-title"><header class="as-project-view-card-head"><h2 id="as-project-design-title">设计费确认明细</h2></header><p class="as-task-note">设计费节点比例、确认金额和归属人员未接入。</p><div class="as-project-view-table" tabindex="0" role="region" aria-label="设计费确认明细，可横向滚动"><table aria-label="设计费确认明细"><thead><tr><th scope="col">确认节点</th><th scope="col">比例</th><th scope="col">金额</th><th scope="col">确认时间</th><th scope="col">归属人</th></tr></thead><tbody><tr v-for="label in designConfirmationLabels" :key="label"><th scope="row">{{ label }}</th><td v-for="index in 4" :key="index">未接入</td></tr></tbody></table></div></section>
        <section v-if="!monetary" class="as-project-view-card" aria-labelledby="as-project-accrual-title"><header class="as-project-view-card-head"><h2 id="as-project-accrual-title">售前配合计提明细</h2></header><p class="as-task-note">金额计提规则未接入；面积计分请前往“产值分析”。</p><div class="as-project-view-table" tabindex="0" role="region" aria-label="售前配合计提明细，可横向滚动"><table aria-label="售前配合计提明细"><thead><tr><th scope="col">计提项</th><th scope="col">比例</th><th scope="col">金额</th><th scope="col">完成时间</th><th scope="col">归属人</th></tr></thead><tbody><tr v-for="label in presalesAccrualLabels" :key="label"><th scope="row">{{ label }}</th><td v-for="index in 4" :key="index">未接入</td></tr></tbody></table></div></section>
      </section>
      <section v-show="tab==='history'" id="as-project-page-history-panel" role="tabpanel" aria-labelledby="as-project-page-history-tab" class="as-project-view-card">
        <header class="as-project-view-card-head"><h2>版本与操作留痕</h2><span>共 {{ events.length }} 条记录</span></header>
        <div v-if="monetary && events.length" class="as-project-view-table as-project-history-table" role="region" aria-label="项目版本与操作记录，可横向滚动" tabindex="0"><table aria-label="项目版本与操作记录"><thead><tr><th scope="col">时间（上海）</th><th scope="col">操作人</th><th scope="col">类型</th><th scope="col">变更摘要</th></tr></thead><tbody><tr v-for="event in events" :key="event.id"><td>{{ projectDateTime(event.createdAt) || '未记录' }}</td><td>{{ event.actorName || event.authUserName || '未记录' }}</td><td>{{ event.title || event.eventType || '操作记录' }}</td><td><p>{{ event.detail || event.title }}</p><details v-if="Object.keys(event.beforeValues || {}).length || Object.keys(event.afterValues || {}).length"><summary>查看完整变更</summary><dl><div><dt>变更前</dt><dd><pre>{{ JSON.stringify(event.beforeValues || {},null,2) }}</pre></dd></div><div><dt>变更后</dt><dd><pre>{{ JSON.stringify(event.afterValues || {},null,2) }}</pre></dd></div></dl></details></td></tr></tbody></table></div>
        <ol v-if="!monetary && events.length" class="as-project-history"><li v-for="event in events" :key="event.id"><strong>{{ event.title }}</strong><span>{{ event.actorName || event.authUserName }} · {{ projectDate(event.createdAt) }}</span><p>{{ event.detail }}</p><details v-if="Object.keys(event.beforeValues || {}).length || Object.keys(event.afterValues || {}).length"><summary>查看变更内容</summary><dl><div><dt>变更前</dt><dd><pre>{{ JSON.stringify(event.beforeValues || {},null,2) }}</pre></dd></div><div><dt>变更后</dt><dd><pre>{{ JSON.stringify(event.afterValues || {},null,2) }}</pre></dd></div></dl></details></li></ol><p v-if="!events.length" class="as-task-note" role="status">暂无已记录的项目变更。</p>
      </section>
    </template>
    <UnsavedChangesDialog :open="discardOpen" :layer="3300" @cancel="discardOpen=false;pendingAction=null" @confirm="confirmDiscard" />
  </div>
</template>

<style scoped>
.as-project-process-columns { display:grid; grid-template-columns:minmax(0,1fr) 290px; gap:16px; align-items:start; min-width:0; }
.as-project-process-columns :deep(.as-project-read-node-fields),.as-project-process-columns :deep(.as-project-read-people) { grid-template-columns:repeat(2,minmax(0,1fr)); }
.as-project-history { list-style:none; padding:0; margin:0; }.as-project-history li { border-bottom:1px solid var(--as-border); padding:16px 0; }.as-project-history span { display:block; margin-top:6px; font-size:12px; color:var(--as-muted); }.as-project-history p { white-space:pre-wrap; overflow-wrap:anywhere; }.as-project-history pre { white-space:pre-wrap; overflow-wrap:anywhere; font-size:12px; }.as-project-history dl { display:grid; grid-template-columns:1fr 1fr; gap:16px; }.as-project-history dd { margin:0; }.as-project-history summary { cursor:pointer; color:var(--as-primary); font-size:13px; }
@media (min-width:841px) and (max-width:1180px) { .as-project-process-columns { grid-template-columns:minmax(0,1fr); } }
.as-project-history-table table { min-width:650px; font-size:12px; }
.as-project-history-table :is(th,td) { padding:8px 10px; vertical-align:top; line-height:1.5; }
.as-project-history-table th { font-weight:500; }
.as-project-history-table td:nth-child(-n+3) { white-space:nowrap; }
.as-project-history-table p { margin:0; overflow-wrap:anywhere; white-space:pre-wrap; }
.as-project-history-table summary { margin-top:4px; cursor:pointer; color:var(--as-primary); }
.as-project-history-table pre { white-space:pre-wrap; overflow-wrap:anywhere; font:11px/1.5 monospace; margin:4px 0; }
.as-project-history-table dl { margin:8px 0; }.as-project-history-table dd { margin:0; }
</style>
