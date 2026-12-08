<script setup>
import { computed, provide, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { ChartColumn, ClipboardList, Gauge, ListChecks } from "@lucide/vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import ProjectWorkspace from "@/components/ProjectWorkspace.vue";
import '@/presales-platform-projects.css';
import '@/presales-theme.css';
import { presalesHistoryIndex, pushPresalesLocation } from '@/presalesLocation';
const PresalesWorkload = defineAsyncComponent(() => import("@/components/PresalesWorkload.vue"));
const PresalesTaskWorkspace = defineAsyncComponent(() => import("@/components/PresalesTaskWorkspace.vue"));
const PresalesStatistics = defineAsyncComponent(() => import("@/components/PresalesStatistics.vue"));
const PresalesOverview = defineAsyncComponent(() => import("@/components/PresalesOverview.vue"));
const PresalesMoneyOutput = defineAsyncComponent(() => import("@/components/PresalesMoneyOutput.vue"));
const PresalesOutput = defineAsyncComponent(() => import("@/components/PresalesOutput.vue"));
const PresalesProjectDetailPage = defineAsyncComponent(() => import("@/components/PresalesProjectDetailPage.vue"));
const PresalesTaskDetailPage = defineAsyncComponent(() => import("@/components/PresalesTaskDetailPage.vue"));
const props = defineProps({ monetary: Boolean, session: { type: Object, default: null }, focusProjectId: { type: [String, Number], default: "" }, focusNodeKey: { type: String, default: "" }, focusRoundId: { type: String, default: "" } });
const emit = defineEmits(["open-settlement", "dirty-change", "busy-change"]);
const workspaceRef = ref(null), taskWorkspaceRef = ref(null), workloadRef = ref(null), detailPageRef = ref(null), taskPageRef = ref(null), outputRef = ref(null);
const desktopQuery = window.matchMedia("(min-width: 841px)"), isDesktop = shallowRef(desktopQuery.matches);
provide('presalesDesktopTheme', computed(() => props.monetary && isDesktop.value));
const legacyMenuItems = [
  { id: "overview", label: "数据统计", icon: Gauge }, { id: "projects", label: "项目管理", icon: ClipboardList },
  { id: "tasks", label: "任务中心", icon: ListChecks }, { id: "output", label: "产值分析", icon: ChartColumn },
];
const menuItems = computed(() => props.monetary ? [legacyMenuItems[1], legacyMenuItems[2], legacyMenuItems[0]] : legacyMenuItems);
const viewIds = new Set([...legacyMenuItems.map(item => item.id), "statistics", "workload"]);
function route() {
  const query = new URLSearchParams(window.location.search);
  let requested = query.get("tab") || "projects";
  if (props.monetary) {
    if (query.get('moneyType') === 'person' && (!query.has('tab') || ['overview', 'output', 'statistics'].includes(requested))) requested = 'output';
    else if (requested === 'statistics') requested = 'overview';
  }
  const validId = key => /^[1-9][0-9]{0,18}$/.test(query.get(key) || "") ? query.get(key) : "";
  return { view: isDesktop.value && !props.focusProjectId && viewIds.has(requested) ? requested : "projects", project: validId("overviewProjectId"), task: validId("presalesTaskId"), taskTab: query.get("presalesTaskTab") || "info" };
}
const initial = route(), activeView = shallowRef(initial.view), detailProjectId = shallowRef(initial.project), detailTaskId = shallowRef(initial.task), taskTab = shallowRef(initial.taskTab);
const visited = ref(new Set([initial.view]));
const primaryView = computed(() => ((props.monetary ? { statistics: "overview", output: "overview", workload: "overview" } : { statistics: "overview", workload: "output" })[activeView.value] || activeView.value));
const primaryLabel = computed(() => menuItems.value.find(item => item.id === primaryView.value)?.label || "项目管理");
const detailOpen = computed(() => isDesktop.value && Boolean(detailProjectId.value || detailTaskId.value));
const statisticsActive = computed(() => isDesktop.value && ['overview','output','statistics'].includes(activeView.value) && !detailOpen.value);
const statisticsVisited = computed(() => ['overview','output','statistics'].some(view => visited.value.has(view)));
const statisticsView = computed(() => activeView.value === 'output' ? 'output' : 'overview');
const revision = shallowRef(0), viewDiscardOpen = shallowRef(false);
const outputDirty = shallowRef(false), outputBusy = shallowRef(false);
const projectDirty = shallowRef(false), taskDirty = shallowRef(false), workloadDirty = shallowRef(false), detailDirty = shallowRef(false), taskPageDirty = shallowRef(false);
const projectBusy = shallowRef(false), taskBusy = shallowRef(false), workloadBusy = shallowRef(false), detailBusy = shallowRef(false), taskPageBusy = shallowRef(false);
const workspaceDirty = computed(() => outputDirty.value || projectDirty.value || taskDirty.value || workloadDirty.value || detailDirty.value || taskPageDirty.value);
const workspaceBusy = computed(() => outputBusy.value || projectBusy.value || taskBusy.value || workloadBusy.value || detailBusy.value || taskPageBusy.value);
let pendingAction, acceptedLocation = window.location.href, acceptedState = window.history.state, revertingHistory = null;
function acceptLocation() { acceptedLocation = window.location.href; acceptedState = window.history.state; }
const returnPositions = new Map();
const statisticsPositions = new Map();
function rememberStatisticsPosition() {
  if (!props.monetary || !statisticsActive.value) return;
  statisticsPositions.set(statisticsView.value, { scroll: window.scrollY });
  window.history.replaceState({ ...window.history.state, presalesStatisticsScroll: {
    ...window.history.state?.presalesStatisticsScroll, [statisticsView.value]: window.scrollY,
  } }, '', window.location.href);
}
watch(workspaceDirty, value => { emit("dirty-change", value); if (value) acceptLocation(); });
watch(workspaceBusy, value => { emit("busy-change", value); if (value) acceptLocation(); });
function discard() {
  outputRef.value?.discard(); outputDirty.value = false;
  workspaceRef.value?.discard(); taskWorkspaceRef.value?.discard(); workloadRef.value?.discard(); detailPageRef.value?.discard(); taskPageRef.value?.discard();
  projectDirty.value = taskDirty.value = workloadDirty.value = detailDirty.value = taskPageDirty.value = false;
  viewDiscardOpen.value = false; pendingAction = null;
}
function guard(action) {
  if (workspaceBusy.value) return;
  if (workspaceDirty.value) { pendingAction = action; viewDiscardOpen.value = true; }
  else action();
}
function confirmDiscard() { const action = pendingAction; discard(); action?.(); }
function syncRoute() {
  const next = route(), oldProject = detailProjectId.value, oldTask = detailTaskId.value;
  activeView.value = next.view; visited.value.add(next.view);
  detailProjectId.value = next.project; detailTaskId.value = next.task; taskTab.value = next.taskTab;
  if (oldProject !== next.project) detailDirty.value = detailBusy.value = false;
  if (oldTask !== next.task) taskPageDirty.value = taskPageBusy.value = false;
  acceptLocation();
}
function clearTask(url) { url.searchParams.delete("presalesTaskId"); url.searchParams.delete("presalesTaskTab"); }
function clearProject(url) { for (const key of [...url.searchParams.keys()]) if (key.startsWith("overviewProject") || key.startsWith("projectTask")) url.searchParams.delete(key); }
async function navigate(url) {
  const focused = document.activeElement;
  returnPositions.set(window.location.href, { scroll: window.scrollY, focus: focused, tag: focused?.tagName, id: focused?.id, label: focused?.getAttribute('aria-label'), text: focused?.textContent?.trim() });
  rememberStatisticsPosition();
  pushPresalesLocation(url, { presalesReturn: window.location.href, presalesReturnIndex: presalesHistoryIndex() });
  syncRoute(); await nextTick(); window.scrollTo(0, 0);
  if (props.monetary && statisticsActive.value) void restorePosition();
}
function changeView(view) {
  if (!viewIds.has(view)) return;
  guard(() => {
    const url = new URL(window.location.href); clearTask(url); clearProject(url);
    url.searchParams.set("tab", view);
    if (props.monetary && ['overview', 'output'].includes(view)) url.searchParams.delete('moneyType');
    for (const key of ["projectId", "nodeKey", "roundId"]) url.searchParams.delete(key);
    void navigate(url);
  });
}
function openProject(value) {
  const {id,tab} = typeof value === "object" ? value : {id:value};
  if (!/^[1-9][0-9]{0,18}$/.test(String(id))) return;
  guard(() => { const url = new URL(window.location.href); clearTask(url); clearProject(url); url.searchParams.set("overviewProjectId", String(id)); if(tab)url.searchParams.set("overviewProjectTab",tab); void navigate(url); });
}
function openTask(value) {
  const { id, tab = "info" } = typeof value === "object" ? value : { id: value };
  if (!/^[1-9][0-9]{0,18}$/.test(String(id))) return;
  guard(() => { const url = new URL(window.location.href); url.searchParams.set("presalesTaskId", String(id)); url.searchParams.set("presalesTaskTab", tab); void navigate(url); });
}
let restoreSequence=0;
async function locateLegacySection() {
  const seq=++restoreSequence, destination=window.location.href;
  if(!props.monetary||!statisticsActive.value)return;
  const query=new URLSearchParams(window.location.search);
  const section=statisticsView.value==='output' && query.get('moneyType')==='person'?'area-person-summary':'';
  if(!section)return;
  let previousLayout='',stableSince=0;
  const cancel=()=>{if(seq===restoreSequence)restoreSequence++;};
  for(const event of ['wheel','touchstart','pointerdown','keydown'])window.addEventListener(event,cancel,{passive:true});
  try {
    for(let attempt=0;attempt<1200;attempt++){
      await nextTick();
      if(seq!==restoreSequence||destination!==window.location.href||!statisticsActive.value)return;
      const target=document.getElementById(section);
      if(target&&document.readyState==='complete'&&!document.querySelector('#presales-statistics-page [aria-busy="true"]')){
        // Charts and lazy component styles can resize an otherwise loaded page.
        // Locate only after layout settles, and stop if the user takes control.
        const layout=`${Math.round(target.getBoundingClientRect().top+window.scrollY)}:${document.documentElement.scrollHeight}`;
        if(layout!==previousLayout){previousLayout=layout;stableSince=performance.now();}
        if(performance.now()-stableSince>=300){
          target.scrollIntoView({block:'start',behavior:'instant'});
          await new Promise(resolve=>window.setTimeout(resolve,150));
          if(seq!==restoreSequence||destination!==window.location.href)return;
          if(Math.abs(target.getBoundingClientRect().top)<2||window.scrollY>=document.documentElement.scrollHeight-window.innerHeight-2)return;
        }
      }
      await new Promise(resolve=>window.setTimeout(resolve,25));
    }
  } finally {for(const event of ['wheel','touchstart','pointerdown','keydown'])window.removeEventListener(event,cancel);}
}
async function restorePosition() {
  const seq=++restoreSequence, destination=window.location.href;
  await nextTick();
  const storedScroll = window.history.state?.presalesStatisticsScroll?.[statisticsView.value];
  const saved=returnPositions.get(destination) || (props.monetary && statisticsActive.value
    ? statisticsPositions.get(statisticsView.value) || (Number.isFinite(storedScroll) ? {scroll:storedScroll} : null) : null);
  if(!saved){void locateLegacySection();return;}
  // List refreshes may replace the original button. Wait for its replacement
  // before restoring focus and scroll, so asynchronous data cannot reset position.
  for(let attempt=0;attempt<200;attempt++){
    if(seq!==restoreSequence || destination!==window.location.href)return;
    const focus=saved.focus?.isConnected ? saved.focus : saved.id ? document.getElementById(saved.id) :
      [...document.querySelectorAll(saved.tag==='BUTTON'?'button':'a')].find(el=>el.offsetParent && (saved.label ? el.getAttribute('aria-label')===saved.label : el.textContent?.trim()===saved.text));
    const panel = document.getElementById(statisticsView.value === 'output' ? 'presales-performance-section' : 'presales-overview-section');
    const layoutReady = !props.monetary || !statisticsActive.value || (panel && panel.getAttribute('aria-busy') !== 'true'
      && document.documentElement.scrollHeight - window.innerHeight >= saved.scroll - 1);
    if((layoutReady && (focus?.offsetParent || !saved.tag)) || attempt===199){focus?.focus({preventScroll:true});window.scrollTo(0,saved.scroll);return;}
    await new Promise(resolve=>window.setTimeout(resolve,25));
  }
}
function closeDetail(kind) {
  guard(() => {
    revision.value++;
    if (window.history.state?.presalesReturn) {
      const target = window.history.state.presalesReturnIndex;
      const distance = Number.isSafeInteger(target) ? target - presalesHistoryIndex() : -1;
      window.history.go(distance < 0 ? distance : -1);
    }
    else {
      const url = new URL(window.location.href); clearTask(url); if (kind === "project") clearProject(url);
      window.history.replaceState(window.history.state, "", url); syncRoute(); void restorePosition();
    }
  });
}
function restoreRoute(event) {
  if (revertingHistory) {
    const blocked = revertingHistory; revertingHistory = null;
    event?.stopImmediatePropagation();
    if (blocked.confirm) { pendingAction = () => window.history.go(blocked.delta); viewDiscardOpen.value = true; }
    return;
  }
  const destination = window.location.href, next = route();
  const leaving = next.view !== activeView.value || next.project !== detailProjectId.value || next.task !== detailTaskId.value;
  if ((leaving || (props.monetary && destination !== acceptedLocation)) && (workspaceDirty.value || workspaceBusy.value)) {
    const destinationState = window.history.state;
    const previousIndex = Number.isSafeInteger(acceptedState?.presalesIndex) ? acceptedState.presalesIndex : 0;
    const delta = presalesHistoryIndex() - previousIndex;
    event?.stopImmediatePropagation();
    if (delta) {
      // Restore the history position before asking, preserving both forward
      // navigation and the page's saved return index.
      revertingHistory = { delta, confirm: !workspaceBusy.value };
      window.history.go(-delta);
    } else {
      window.history.replaceState(acceptedState, "", acceptedLocation);
      if (!workspaceBusy.value) { pendingAction = () => { window.history.replaceState(destinationState, "", destination); window.dispatchEvent(new PopStateEvent('popstate', {state: destinationState})); }; viewDiscardOpen.value = true; }
    }
    return;
  }
  syncRoute(); void restorePosition();
}
function writeTaskTab(value) {
  taskTab.value = value;
  const url = new URL(window.location.href); url.searchParams.set("presalesTaskTab", value);
  if(url.href!==window.location.href) {
    if(props.monetary) pushPresalesLocation(url);
    else window.history.replaceState(window.history.state, "", url);
  }
  acceptLocation();
}
async function onTabKey(event) {
  const index = menuItems.value.findIndex(item => item.id === primaryView.value), count=menuItems.value.length;
  const target = { ArrowLeft: (index + count - 1) % count, ArrowRight: (index + 1) % count, Home: 0, End: count-1 }[event.key];
  if (target === undefined) return;
  event.preventDefault(); changeView(menuItems.value[target].id); await nextTick();
  if (!viewDiscardOpen.value) document.getElementById(`as-presales-${primaryView.value}-tab`)?.focus();
}
async function onSubnavKey(event) {
  const items=props.monetary ? ['overview','output'] : primaryView.value==='overview'?['overview','statistics']:['output','workload'];
  const index=items.indexOf(activeView.value), target={ArrowLeft:1-index,ArrowRight:1-index,Home:0,End:1}[event.key];
  if(target===undefined)return;
  event.preventDefault();changeView(items[target]);await nextTick();
  if(!viewDiscardOpen.value)document.getElementById(`as-presales-sub-${activeView.value}-tab`)?.focus();
}
function updateDesktop() { isDesktop.value = desktopQuery.matches; }
watch(() => props.focusProjectId, value => { if (value) changeView("projects"); });
onMounted(() => { window.addEventListener("popstate", restoreRoute, true); window.addEventListener('beforeunload', rememberStatisticsPosition); desktopQuery.addEventListener("change", updateDesktop); void restorePosition(); });
onBeforeUnmount(() => { restoreSequence++; window.removeEventListener("popstate", restoreRoute, true); window.removeEventListener('beforeunload', rememberStatisticsPosition); desktopQuery.removeEventListener("change", updateDesktop); });
defineExpose({ discard });
</script>

<template>
  <div class="as-presales-workspace" :class="{'as-presales-platform':monetary && isDesktop,'as-presales-theme':monetary && isDesktop}">
    <nav v-if="isDesktop" class="as-project-detail-tabs as-mall-tabbar as-presales-view-tabs" role="tablist" aria-label="售前服务视图" @keydown="onTabKey">
      <button v-for="item in menuItems" :id="`as-presales-${item.id}-tab`" :key="item.id" type="button" role="tab" aria-controls="as-presales-active-panel" :aria-selected="primaryView === item.id" :tabindex="primaryView === item.id ? 0 : -1" :class="{ active: primaryView === item.id }" :disabled="workspaceBusy" @click="changeView(item.id)"><component :is="item.icon" />{{ item.label }}</button>
    </nav>
    <nav v-if="!monetary && isDesktop && !detailOpen && ['overview','output'].includes(primaryView)" class="as-presales-subnav" role="tablist" :aria-label="`${primaryLabel}子视图`" @keydown="onSubnavKey">
      <template v-if="primaryView==='overview'"><button id="as-presales-sub-overview-tab" type="button" role="tab" aria-controls="as-presales-sub-overview-panel" :tabindex="activeView==='overview'?0:-1" :aria-selected="activeView==='overview'" :aria-current="activeView==='overview'?'page':undefined" @click="changeView('overview')">经营概览</button><button id="as-presales-sub-statistics-tab" type="button" role="tab" aria-controls="as-presales-sub-statistics-panel" :tabindex="activeView==='statistics'?0:-1" :aria-selected="activeView==='statistics'" :aria-current="activeView==='statistics'?'page':undefined" @click="changeView('statistics')">统计分析</button></template>
      <template v-else><button id="as-presales-sub-output-tab" type="button" role="tab" aria-controls="as-presales-sub-output-panel" :tabindex="activeView==='output'?0:-1" :aria-selected="activeView==='output'" :aria-current="activeView==='output'?'page':undefined" @click="changeView('output')">{{ monetary ? '面积计分与产值明细' : '面积计分与年度月报' }}</button><button id="as-presales-sub-workload-tab" type="button" role="tab" aria-controls="as-presales-sub-workload-panel" :tabindex="activeView==='workload'?0:-1" :aria-selected="activeView==='workload'" :aria-current="activeView==='workload'?'page':undefined" @click="changeView('workload')">人员工作量</button></template>
    </nav>
    <div id="as-presales-active-panel" :role="isDesktop?'tabpanel':undefined" :aria-labelledby="isDesktop?`as-presales-${primaryView}-tab`:undefined">
      <PresalesOverview :monetary="monetary" role="tabpanel" id="as-presales-sub-overview-panel" aria-labelledby="as-presales-sub-overview-tab" v-if="!monetary && visited.has('overview')" v-show="isDesktop && activeView==='overview' && !detailOpen" :session="session" :active="isDesktop && activeView==='overview' && !detailOpen" :refresh-key="revision" @open-project="openProject" />
      <section v-show="!isDesktop || (activeView==='projects' && !detailOpen)">
        <ProjectWorkspace ref="workspaceRef" service-type="presales" :platform-view="monetary && isDesktop" :presales-detail-page="isDesktop" :active="!isDesktop || (activeView==='projects' && !detailOpen)" :session="session" :focus-project-id="focusProjectId" :focus-node-key="focusNodeKey" :focus-round-id="focusRoundId" @open-project-page="openProject" @open-settlement="emit('open-settlement',$event)" @dirty-change="projectDirty=$event" @busy-change="projectBusy=$event" @project-detail-closed="revision++" />
      </section>
      <PresalesTaskWorkspace :platform-view="monetary && isDesktop" v-if="visited.has('tasks')" v-show="isDesktop && activeView==='tasks' && !detailOpen" ref="taskWorkspaceRef" page-details :session="session" :active="isDesktop && activeView==='tasks' && !detailOpen" :suspended="viewDiscardOpen" @dirty-change="taskDirty=$event" @busy-change="taskBusy=$event" @open-project="openProject" @open-task="openTask" />
      <div v-if="monetary && isDesktop && activeView==='workload' && !detailOpen" class="as-statistics-workload-back"><button type="button" class="as-button as-button--secondary" @click="changeView('overview')">返回数据统计</button></div>
      <PresalesWorkload id="as-presales-sub-workload-panel" :aria-labelledby="monetary?undefined:'as-presales-sub-workload-tab'" :role="monetary?undefined:'tabpanel'" aria-label="人员工作量" v-if="visited.has('workload')" v-show="isDesktop && activeView==='workload' && !detailOpen" ref="workloadRef" page-details :session="session" :active="isDesktop && activeView==='workload' && !detailOpen" :suspended="viewDiscardOpen" @dirty-change="workloadDirty=$event" @busy-change="workloadBusy=$event" @open-task="openTask" />
      <PresalesStatistics id="as-presales-sub-statistics-panel" aria-labelledby="as-presales-sub-statistics-tab" role="tabpanel" aria-label="统计分析" v-if="!monetary && visited.has('statistics') && isDesktop" v-show="activeView==='statistics' && !detailOpen" :session="session" :active="activeView==='statistics' && !detailOpen" :refresh-key="revision" @open-project="openProject" />
      <component ref="outputRef" :suspended="viewDiscardOpen" @dirty-change="outputDirty=$event" @busy-change="outputBusy=$event" :is="monetary ? PresalesMoneyOutput : PresalesOutput" role="tabpanel" id="as-presales-sub-output-panel" aria-labelledby="as-presales-sub-output-tab" v-if="!monetary && visited.has('output') && isDesktop" v-show="activeView==='output' && !detailOpen" :session="session" :active="activeView==='output' && !detailOpen" :refresh-key="revision" @open-project="openProject" />
      <section v-if="monetary && isDesktop && statisticsVisited" v-show="statisticsActive" id="presales-statistics-page" aria-labelledby="presales-statistics-title">
        <header class="as-statistics-heading"><h1 id="presales-statistics-title" class="as-statistics-title">数据统计</h1>
          <nav class="as-presales-subnav" role="tablist" aria-label="数据统计子视图" @keydown="onSubnavKey">
            <button v-for="item in [{id:'overview',label:'数据总览'},{id:'output',label:'产值统计'}]" :id="`as-presales-sub-${item.id}-tab`" :key="item.id" type="button" role="tab" :aria-controls="item.id==='overview'?'presales-overview-section':'presales-performance-section'" :aria-selected="statisticsView===item.id" :aria-current="statisticsView===item.id?'page':undefined" :tabindex="statisticsView===item.id?0:-1" :disabled="workspaceBusy" @click="changeView(item.id)">{{item.label}}</button>
          </nav>
          <button v-show="statisticsView==='overview'" type="button" class="as-button as-button--secondary" :disabled="workspaceBusy" @click="changeView('workload')">人员工作量</button>
        </header>
        <PresalesOverview v-if="visited.has('overview')" v-show="statisticsView==='overview'" id="presales-overview-section" role="tabpanel" aria-labelledby="as-presales-sub-overview-tab" monetary embedded :session="session" :active="statisticsActive && statisticsView==='overview' && !workspaceDirty && !workspaceBusy" :refresh-key="revision" @open-project="openProject" />
        <PresalesMoneyOutput v-if="visited.has('output')" v-show="statisticsView==='output'" id="presales-performance-section" role="tabpanel" aria-labelledby="as-presales-sub-output-tab" ref="outputRef" embedded :session="session" :active="statisticsActive && statisticsView==='output'" :refresh-key="revision" :suspended="viewDiscardOpen" @dirty-change="outputDirty=$event" @busy-change="outputBusy=$event" @open-project="openProject" />
      </section>
      <PresalesProjectDetailPage :monetary="monetary" v-if="detailProjectId && (isDesktop || detailDirty || detailBusy)" v-show="isDesktop && !detailTaskId" :key="detailProjectId" ref="detailPageRef" :project-id="detailProjectId" :session="session" :active="!detailTaskId" :refresh-key="revision" :suspended="viewDiscardOpen" :back-label="`返回${primaryLabel}`" @back="closeDetail('project')" @edit-project="workspaceRef?.openProject($event.id,{focusNodeKey:$event.nodeKey})" @open-task="openTask" @dirty-change="detailDirty=$event" @busy-change="detailBusy=$event" />
      <PresalesTaskDetailPage :collaboration="monetary" v-if="detailTaskId && (isDesktop || taskPageDirty || taskPageBusy)" :key="detailTaskId" ref="taskPageRef" :task-id="detailTaskId" :session="session" :suspended="viewDiscardOpen" :initial-tab="taskTab" :back-label="detailProjectId?'返回项目详情':`返回${primaryLabel}`" @back="closeDetail('task')" @changed="revision++" @tab-change="writeTaskTab" @open-project="openProject" @dirty-change="taskPageDirty=$event" @busy-change="taskPageBusy=$event" />
    </div>
    <UnsavedChangesDialog :open="viewDiscardOpen" :layer="3300" @cancel="viewDiscardOpen=false;pendingAction=null" @confirm="confirmDiscard" />
  </div>
</template>

<style scoped>
.as-presales-view-tabs { margin: 18px 18px 0; flex-shrink:0; }
.as-statistics-heading { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px; margin:18px 18px 0; }
.as-statistics-title { position:absolute; width:1px; height:1px; padding:0; overflow:hidden; clip-path:inset(50%); white-space:nowrap; }
.as-statistics-heading .as-presales-subnav { margin:0; }
.as-statistics-workload-back { margin:18px 18px 0; }
.as-presales-subnav { display:flex; gap:8px; margin:12px 18px 0; }
.as-presales-subnav button { border:1px solid var(--as-border,#e2e8f0); border-radius:6px; padding:7px 12px; background:white; color:#475569; font:inherit; font-size:12px; cursor:pointer; }
.as-presales-subnav button[aria-current] { color:#2563eb; background:#eff6ff; border-color:#bfdbfe; }
@media (min-width:841px) {
  .as-presales-workspace { display:flex; min-height:calc(100dvh - var(--platform-shell-top-inset,0px)); min-width:0; flex-direction:column; }
  #as-presales-active-panel { min-width:0; flex:1; }
  #as-presales-active-panel :deep(.as-project-page) { height:auto; }
}
@media (min-width:841px) and (max-width:1180px) {
  .as-presales-view-tabs,.as-presales-subnav,.as-statistics-heading,.as-statistics-workload-back { margin-right:12px; margin-left:12px; }
}
</style>
