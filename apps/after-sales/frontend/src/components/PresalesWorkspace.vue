<script setup>
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { ChartColumn, ClipboardList, Gauge, ListChecks, UsersRound } from "@lucide/vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import ProjectWorkspace from "@/components/ProjectWorkspace.vue";
const PresalesWorkload = defineAsyncComponent(() => import("@/components/PresalesWorkload.vue"));
const PresalesTaskWorkspace = defineAsyncComponent(() => import("@/components/PresalesTaskWorkspace.vue"));
const PresalesStatistics = defineAsyncComponent(() => import("@/components/PresalesStatistics.vue"));
const PresalesOverview = defineAsyncComponent(() => import("@/components/PresalesOverview.vue"));
const PresalesProjectDetailPage = defineAsyncComponent(() => import("@/components/PresalesProjectDetailPage.vue"));
const PresalesOutputValue = defineAsyncComponent(() => import("@/components/PresalesOutputValue.vue"));

const props = defineProps({
  session: { type: Object, default: null },
  focusProjectId: { type: [String, Number], default: "" },
  focusNodeKey: { type: String, default: "" },
  focusRoundId: { type: String, default: "" },
});

const emit = defineEmits(["open-settlement", "dirty-change", "busy-change"]);
const workspaceRef = ref(null);
const taskWorkspaceRef = ref(null);
const workloadRef = ref(null);
const desktopQuery = window.matchMedia("(min-width: 841px)");
const isDesktop = shallowRef(desktopQuery.matches);
const menuItems = [
  { id: "overview", label: "经营数据统计", icon: Gauge },
  { id: "projects", label: "项目管理", icon: ClipboardList },
  { id: "tasks", label: "任务中心", icon: ListChecks },
  { id: "output", label: "产值分析", icon: ChartColumn },
  { id: "workload", label: "人员工作量", icon: UsersRound },
  { id: "statistics", label: "统计分析", icon: ChartColumn },
];
const viewIds = new Set(menuItems.map(item => item.id));
const placeholderItems = menuItems.filter(item => !["overview", "projects", "statistics", "tasks", "workload", "output"].includes(item.id));
const tabIds = Object.fromEntries(menuItems.map(item => [item.id, `as-presales-${item.id}-tab`]));
const panelIds = Object.fromEntries(menuItems.map(item => [item.id, `as-presales-${item.id}-panel`]));
const activeView = shallowRef(readView());
const overviewVisited = shallowRef(activeView.value === "overview");
const statisticsVisited = shallowRef(activeView.value === "statistics");
const tasksVisited = shallowRef(activeView.value === "tasks");
const workloadVisited = shallowRef(activeView.value === "workload");
const outputVisited = shallowRef(activeView.value === "output");
const detailProjectId = shallowRef(props.focusProjectId ? "" : readDetailProjectId());
const detailPageRef = ref(null), detailDirty = shallowRef(false), detailBusy = shallowRef(false);
let overviewScroll = 0, overviewFocus;
const workloadDirty=shallowRef(false), workloadBusy=shallowRef(false);
const statisticsRevision = shallowRef(0);
const projectDirty = shallowRef(false), taskDirty = shallowRef(false);
const projectBusy = shallowRef(false), taskBusy = shallowRef(false);
const workspaceDirty = computed(() => projectDirty.value || taskDirty.value || workloadDirty.value || detailDirty.value);
const workspaceBusy = computed(() => projectBusy.value || taskBusy.value || workloadBusy.value || detailBusy.value);
const supportsDiscard = computed(() => ["tasks", "workload"].includes(activeView.value) || (detailProjectId.value && detailDirty.value && !projectDirty.value));
const viewDiscardOpen = shallowRef(false);
let pendingView = null;
watch(workspaceDirty, value => emit("dirty-change", value));
watch(workspaceBusy, value => emit("busy-change", value));

function readView() {
  const requested = new URLSearchParams(window.location.search).get("tab") || "projects";
  if (isDesktop.value && !props.focusProjectId && readDetailProjectId() && ["overview", "projects"].includes(requested)) return "projects";
  return isDesktop.value && !props.focusProjectId && viewIds.has(requested) ? requested : "projects";
}
function readDetailProjectId() {
  const value = new URLSearchParams(window.location.search).get("overviewProjectId") || "";
  return /^[1-9][0-9]{0,18}$/.test(value) ? value : "";
}
function clearDetailLocation(url) {
  for (const key of [...url.searchParams.keys()]) if (key.startsWith("overviewProject") || key.startsWith("projectTask")) url.searchParams.delete(key);
}
async function openOverviewProject(id) {
  if (!/^[1-9][0-9]{0,18}$/.test(String(id)) || workspaceBusy.value || workspaceDirty.value) return;
  overviewScroll = window.scrollY; overviewFocus = document.activeElement;
  activeView.value = "projects";
  detailProjectId.value = String(id);
  const url = new URL(window.location.href);
  clearDetailLocation(url); url.searchParams.delete("tab"); url.searchParams.set("overviewProjectId", String(id));
  for (const key of ["projectId", "nodeKey", "roundId"]) url.searchParams.delete(key);
  window.history.pushState(window.history.state, "", url);
  await nextTick(); window.scrollTo(0, 0);
}
async function restoreOverviewFocus() {
  await nextTick(); overviewFocus?.focus({ preventScroll: true }); window.scrollTo(0, overviewScroll);
}
function closeOverviewProject() {
  detailProjectId.value = "";
  const url = new URL(window.location.href); clearDetailLocation(url); url.searchParams.delete("tab");
  window.history.replaceState(window.history.state, "", url);
  statisticsRevision.value++;
  void nextTick(() => { document.getElementById(tabIds.projects)?.focus({ preventScroll: true }); window.scrollTo(0, 0); });
}
async function openAllProjects() {
  changeView("projects");
  await nextTick();
  if (activeView.value !== "projects") return;
  document.getElementById(tabIds.projects)?.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}
function changeView(view, { writeUrl = true } = {}) {
  if (!viewIds.has(view) || workspaceBusy.value) return;
  if (workspaceDirty.value) {
    if (supportsDiscard.value && (view !== activeView.value || detailProjectId.value)) {
      pendingView = () => changeView(view, { writeUrl });
      viewDiscardOpen.value = true;
    }
    return;
  }
  activeView.value = view;
  detailProjectId.value = "";
  if (view === "overview") overviewVisited.value = true;
  if (view === "statistics") statisticsVisited.value = true;
  if (view === "tasks") tasksVisited.value = true;
  if (view === "workload") workloadVisited.value = true;
  if (view === "output") outputVisited.value = true;
  if (!writeUrl) return;
  const url = new URL(window.location.href);
  clearDetailLocation(url);
  if (view !== "projects") {
    url.searchParams.set("tab", view);
    for (const key of ["projectId", "nodeKey", "roundId"]) url.searchParams.delete(key);
  } else url.searchParams.delete("tab");
  window.history.replaceState(window.history.state, "", url);
}
async function onTabKey(event) {
  const currentIndex = menuItems.findIndex(item => item.id === activeView.value);
  const targets = {
    ArrowLeft: menuItems[(currentIndex - 1 + menuItems.length) % menuItems.length].id,
    ArrowRight: menuItems[(currentIndex + 1) % menuItems.length].id,
    Home: menuItems[0].id,
    End: menuItems.at(-1).id,
  };
  if (!targets[event.key] || workspaceBusy.value || (workspaceDirty.value && !supportsDiscard.value)) return;
  event.preventDefault();
  changeView(targets[event.key]);
  await nextTick();
  if (!viewDiscardOpen.value) document.getElementById(tabIds[activeView.value])?.focus();
}
function relayDirty(value) { projectDirty.value = value; }
function relayBusy(value) { projectBusy.value = value; }
function relayTaskDirty(value) { taskDirty.value = value; }
function relayTaskBusy(value) { taskBusy.value = value; }
function restoreView() {
  const requested = readView();
  const nextDetailId = requested === "projects" ? readDetailProjectId() : "";
  const leavingDetail = detailProjectId.value && (requested !== "projects" || nextDetailId !== detailProjectId.value);
  const apply = () => {
    const wasDetail = Boolean(detailProjectId.value);
    changeView(requested, { writeUrl: false }); detailProjectId.value = nextDetailId;
    if (wasDetail && !nextDetailId && requested === "overview") void restoreOverviewFocus();
  };
  if (((["tasks","workload"].includes(activeView.value) && requested !== activeView.value) || leavingDetail) && (workspaceDirty.value || workspaceBusy.value)) {
    const destination = window.location.href;
    const current = new URL(destination);
    current.searchParams.set("tab", activeView.value);
    window.history.replaceState(window.history.state, "", leavingDetail ? detailPageRef.value?.savedLocation() || current : current);
    if (!workspaceBusy.value && !projectDirty.value) {
      pendingView = () => { window.history.replaceState(window.history.state, "", destination); apply(); };
      viewDiscardOpen.value = true;
    }
    return;
  }
  apply();
}
function confirmViewDiscard() {
  const next = pendingView;
  pendingView = null; viewDiscardOpen.value = false;
  taskWorkspaceRef.value?.discard(); workloadRef.value?.discard(); detailPageRef.value?.discard(); taskDirty.value = workloadDirty.value = detailDirty.value = false;
  next?.();
}
function updateDesktop() { isDesktop.value = desktopQuery.matches; }
watch(() => [props.focusProjectId, props.focusNodeKey, props.focusRoundId], () => {
  if (props.focusProjectId) changeView("projects");
});
onMounted(() => {
  if (detailProjectId.value && isDesktop.value) {
    const url = new URL(window.location.href); url.searchParams.delete("tab");
    window.history.replaceState(window.history.state, "", url);
  }
  window.addEventListener("popstate", restoreView);
  desktopQuery.addEventListener("change", updateDesktop);
});
onBeforeUnmount(() => {
  window.removeEventListener("popstate", restoreView);
  desktopQuery.removeEventListener("change", updateDesktop);
});
defineExpose({ discard: () => { workspaceRef.value?.discard(); taskWorkspaceRef.value?.discard(); workloadRef.value?.discard(); detailPageRef.value?.discard(); projectDirty.value = taskDirty.value = workloadDirty.value = detailDirty.value = false; viewDiscardOpen.value = false; pendingView = null; } });
</script>

<template>
  <div class="as-presales-workspace" :class="{ 'is-statistics': isDesktop && (detailProjectId || ['overview', 'statistics', 'tasks', 'workload', 'output'].includes(activeView)) }">
    <nav v-if="isDesktop" class="as-project-detail-tabs as-mall-tabbar as-presales-view-tabs" role="tablist" aria-label="售前服务视图" @keydown="onTabKey">
      <button v-for="item in menuItems" :id="tabIds[item.id]" :key="item.id" type="button" role="tab" :aria-controls="panelIds[item.id]" :aria-selected="activeView === item.id" :tabindex="activeView === item.id ? 0 : -1" :class="{ active: activeView === item.id }" :disabled="workspaceBusy || (workspaceDirty && !supportsDiscard)" @click="changeView(item.id)"><component :is="item.icon" />{{ item.label }}</button>
    </nav>
    <section v-if="overviewVisited" v-show="isDesktop && activeView === 'overview'" :id="panelIds.overview" role="tabpanel" :aria-labelledby="tabIds.overview">
      <PresalesOverview :session="session" :active="isDesktop && activeView === 'overview'" :refresh-key="statisticsRevision" @open-project="openOverviewProject" @open-projects="openAllProjects" />
    </section>
    <section v-show="!isDesktop || activeView === 'projects'" :id="panelIds.projects" :role="isDesktop ? 'tabpanel' : undefined" :aria-labelledby="isDesktop ? tabIds.projects : undefined">
      <ProjectWorkspace
        v-show="!isDesktop || !detailProjectId"
        ref="workspaceRef"
        service-type="presales"
        :active="!isDesktop || (activeView === 'projects' && !detailProjectId)"
        :session="props.session"
        :focus-project-id="props.focusProjectId"
        :focus-node-key="props.focusNodeKey"
        :focus-round-id="props.focusRoundId"
        @open-settlement="emit('open-settlement', $event)"
        @dirty-change="relayDirty"
        @busy-change="relayBusy"
        @project-detail-closed="statisticsRevision++"
      />
      <PresalesProjectDetailPage v-if="detailProjectId" v-show="isDesktop" :key="detailProjectId" ref="detailPageRef" :project-id="detailProjectId" :session="session" :active="isDesktop && activeView==='projects'" :refresh-key="statisticsRevision" :suspended="viewDiscardOpen" @back="closeOverviewProject" @updated="statisticsRevision++" @dirty-change="detailDirty=$event" @busy-change="detailBusy=$event" />
    </section>
    <section v-if="tasksVisited" v-show="isDesktop && activeView === 'tasks'" :id="panelIds.tasks" role="tabpanel" :aria-labelledby="tabIds.tasks">
      <PresalesTaskWorkspace ref="taskWorkspaceRef" :session="session" :active="isDesktop && activeView === 'tasks'" :suspended="viewDiscardOpen" @dirty-change="relayTaskDirty" @busy-change="relayTaskBusy" @open-project="workspaceRef?.openProject($event)" />
    </section>
    <section v-if="outputVisited && isDesktop" v-show="activeView === 'output'" :id="panelIds.output" role="tabpanel" :aria-labelledby="tabIds.output">
      <PresalesOutputValue :session="session" :active="activeView === 'output'" :refresh-key="statisticsRevision" :suspended="viewDiscardOpen" @open-project="workspaceRef?.openProject($event)" />
    </section>
    <section v-if="workloadVisited" v-show="isDesktop && activeView === 'workload'" :id="panelIds.workload" role="tabpanel" :aria-labelledby="tabIds.workload">
      <PresalesWorkload ref="workloadRef" :session="session" :active="isDesktop && activeView === 'workload'" :suspended="viewDiscardOpen" @dirty-change="workloadDirty=$event" @busy-change="workloadBusy=$event" />
    </section>
    <section v-for="item in placeholderItems" v-show="isDesktop && activeView === item.id" :id="panelIds[item.id]" :key="item.id" class="as-presales-placeholder" role="tabpanel" :aria-labelledby="tabIds[item.id]">
      <component :is="item.icon" aria-hidden="true" />
      <h2>{{ item.label }}</h2>
      <p>暂无可展示内容</p>
    </section>
    <section v-if="statisticsVisited && isDesktop" v-show="activeView === 'statistics'" :id="panelIds.statistics" role="tabpanel" :aria-labelledby="tabIds.statistics">
      <PresalesStatistics :session="session" :active="activeView === 'statistics'" :refresh-key="statisticsRevision" @open-project="workspaceRef?.openProject($event)" />
    </section>
    <UnsavedChangesDialog :open="viewDiscardOpen" :layer="3300" @cancel="viewDiscardOpen=false;pendingView=null" @confirm="confirmViewDiscard" />
  </div>
</template>

<style scoped>
.as-presales-view-tabs { margin: 18px 18px 0; }
.as-presales-placeholder { display: grid; align-content: center; justify-items: center; color: #64748b; text-align: center; }
.as-presales-placeholder > svg { width: 32px; height: 32px; margin-bottom: 14px; color: #94a3b8; }
.as-presales-placeholder h2 { margin: 0; color: #334155; font-size: 18px; line-height: 1.4; }
.as-presales-placeholder p { margin: 8px 0 0; font-size: 13px; }
@media (min-width: 841px) {
  .as-presales-workspace { display: flex; height: auto; min-height: calc(100dvh - var(--platform-shell-top-inset, 0px)); min-width: 0; flex-direction: column; }
  .as-presales-workspace.is-statistics { height: auto; min-height: calc(100dvh - var(--platform-shell-top-inset, 0px)); }
  .as-presales-view-tabs { flex-shrink: 0; }
  .as-presales-workspace > section { min-width: 0; min-height: 0; flex: 1; }
  #as-presales-projects-panel :deep(.as-project-page) { height: auto; }
  #as-presales-overview-panel, #as-presales-statistics-panel, #as-presales-tasks-panel, #as-presales-workload-panel, #as-presales-output-panel { flex: 0 0 auto; }
}
@media (max-width: 1180px) {
  .as-presales-view-tabs { margin-right: 12px; margin-left: 12px; }
}
</style>
