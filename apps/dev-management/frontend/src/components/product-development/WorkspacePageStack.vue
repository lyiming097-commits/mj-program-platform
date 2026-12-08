<script setup>
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, shallowReactive, watch } from "vue";
import { APP_CAPABILITIES, hasAppCapability } from "@/access";
import DevManagementLoadingState from "@/components/DevManagementLoadingState.vue";
import {
  startProductCatalogPolling,
  stopProductCatalogPolling,
} from "@/data/useSharedProductCatalog";

const props = defineProps({
  currentPage: { type: String, required: true },
  session: { type: Object, default: null },
  createdCustomTree: { type: Object, default: null },
});
const emit = defineEmits(["open-requirement", "open-project", "main-access-change", "product-changed", "reload"]);
const canAccessBusiness = computed(() => hasAppCapability(props.session, APP_CAPABILITIES.BUSINESS_ACCESS));

const active = ref(true);
const requirementsBoardRef = ref(null);
const softwareDefectsBoardRef = ref(null);
const scheduleBoardRef = ref(null);
const projectsBoardRef = ref(null);
const tasksBoardRef = ref(null);
const versionsBoardRef = ref(null);
const templatesBoardRef = ref(null);
const pageComponents = shallowReactive({});
const pageErrors = ref({});
const pageActionError = ref("");
const visibleError = computed(() => pageErrors.value[props.currentPage] || pageActionError.value);
const pendingPages = new Map();
const pageLoaders = {
  requirements: () => import("@/components/product-development/RequirementsBoard.vue"),
  "software-defects": () => import("@/components/product-development/SoftwareDefectsBoard.vue"),
  schedule: () => import("@/components/product-development/ScheduleBoard.vue"),
  projects: () => import("@/components/product-development/ProjectsBoard.vue"),
  tasks: () => import("@/components/product-development/TasksBoard.vue"),
  versions: () => import("@/components/product-development/VersionsBoard.vue"),
  templates: () => import("@/components/product-development/ProjectTemplatesBoard.vue"),
};
let disposed = false;
let navigationRevision = 0;
const pageActionRevisions = new Map();
const pageLoading = computed(() => !pageComponents[props.currentPage] && !pageErrors.value[props.currentPage]);

async function loadPage(page) {
  if (disposed || !pageLoaders[page] || (page !== "versions" && !canAccessBusiness.value)) return false;
  if (pageComponents[page]) return true;
  if (pendingPages.has(page)) return pendingPages.get(page);
  pageErrors.value = { ...pageErrors.value, [page]: "" };
  const pending = pageLoaders[page]().then(module => {
    if (disposed) return false;
    pageComponents[page] = module.default;
    return true;
  }).catch(() => {
    // Browsers cache failed module imports. Recover through the shell's
    // guarded reload rather than repeat an import that can no longer retry.
    if (!disposed) pageErrors.value = { ...pageErrors.value, [page]: "页面资源加载失败，请重新加载页面" };
    return false;
  }).finally(() => pendingPages.delete(page));
  pendingPages.set(page, pending);
  return pending;
}

// Explicit detail/directory entries can target a board not visited yet. Wait
// for its first mount, and discard the command if navigation has moved on.
async function callPageEditor(page, method, ...args) {
  const revision = navigationRevision;
  const actionRevision = (pageActionRevisions.get(page) || 0) + 1;
  pageActionRevisions.set(page, actionRevision);
  if (!await loadPage(page)) {
    if (!disposed && active.value && revision === navigationRevision) pageActionError.value = "页面资源加载失败，请重新加载页面";
    return false;
  }
  await nextTick();
  if (disposed || !active.value || revision !== navigationRevision || pageActionRevisions.get(page) !== actionRevision) return false;
  return pageEditor(page)?.[method]?.(...args);
}

watch(() => [props.currentPage, canAccessBusiness.value], ([page]) => {
  navigationRevision += 1;
  pageActionError.value = "";
  if (active.value) void loadPage(page);
}, { immediate: true, flush: "sync" });

function isPageActive(page) {
  return active.value && props.currentPage === page;
}

function pageEditor(page) {
  if (page === "requirements") return requirementsBoardRef.value;
  if (page === "software-defects") return softwareDefectsBoardRef.value;
  if (page === "schedule") return scheduleBoardRef.value;
  if (page === "projects") return projectsBoardRef.value;
  if (page === "tasks") return tasksBoardRef.value;
  if (page === "versions") return versionsBoardRef.value;
  if (page === "templates") return templatesBoardRef.value;
  return null;
}

function openLinkedProject(project) {
  if (!active.value || !canAccessBusiness.value) return;
  // Always close through the current editor, including embedded requirement
  // details, so pending edits are guarded and late detail reads are invalidated.
  pageEditor(props.currentPage)?.requestLeave?.(() => emit("open-project", project), {
    title: "查看项目前保存需求？",
    message: "当前需求有未保存的修改。保存后查看项目，或不保存并直接离开。",
  });
}

onActivated(() => {
  active.value = true;
  void loadPage(props.currentPage);
  if (props.currentPage !== "software-defects") void startProductCatalogPolling();
});

onDeactivated(() => {
  active.value = false;
  navigationRevision += 1;
  stopProductCatalogPolling();
});

onMounted(() => {
  if (props.currentPage !== "software-defects") void startProductCatalogPolling();
});

watch(() => props.currentPage, (page) => {
  if (!active.value) return;
  if (page === "software-defects") stopProductCatalogPolling();
  else void startProductCatalogPolling();
});

onBeforeUnmount(() => {
  disposed = true;
  navigationRevision += 1;
  stopProductCatalogPolling();
});

defineExpose({
  hasPendingChanges: (page) => Boolean(pageEditor(page)?.hasPendingChanges?.()),
  openProjectDetail: (target) => callPageEditor("projects", "openProjectDetail", target),
  openExternalTask: (taskId, options) => callPageEditor("tasks", "openExternalTask", taskId, options),
  openRequirementDetail: (target) => callPageEditor("requirements", "openRequirementDetail", target),
  openSoftwareDefectDetail: (target) => callPageEditor("software-defects", "openSoftwareDefectDetail", target),
  openCustomProductTree: (treeId) => callPageEditor("requirements", "openCustomProductTree", treeId),
  openSoftwareCustomProductTree: (treeId) => callPageEditor("software-defects", "openCustomProductTree", treeId),
  openProductCatalog: () => callPageEditor("requirements", "openProductCatalog"),
  requestLeave: (page, action, options = {}) => (
    pageEditor(page)?.requestLeave?.(action, options) ?? false
  ),
});
</script>

<template>
  <div class="app-workspace-page-stack" :aria-busy="pageLoading || undefined">
    <div v-if="visibleError" class="pd-api-state offline" role="alert">
      {{ visibleError }}
      <button type="button" class="pd-text-button" @click="emit('reload')">重新加载页面</button>
    </div>
    <DevManagementLoadingState :active="pageLoading" label="正在加载页面..." />
    <div v-if="canAccessBusiness" v-show="currentPage === 'requirements'" class="app-workspace-page">
      <component :is="pageComponents.requirements" v-if="pageComponents.requirements" ref="requirementsBoardRef" :active="isPageActive('requirements')" :session="session" :created-custom-tree="createdCustomTree" @product-changed="emit('product-changed', $event)" @open-project="openLinkedProject" />
    </div>
    <div v-if="canAccessBusiness" v-show="currentPage === 'software-defects'" class="app-workspace-page">
      <component :is="pageComponents['software-defects']" v-if="pageComponents['software-defects']" ref="softwareDefectsBoardRef" :active="isPageActive('software-defects')" :session="session" :created-custom-tree="createdCustomTree" @product-changed="emit('product-changed', $event)" @open-project="openLinkedProject" />
    </div>
    <div v-if="canAccessBusiness" v-show="currentPage === 'schedule'" class="app-workspace-page">
      <component :is="pageComponents.schedule" v-if="pageComponents.schedule" ref="scheduleBoardRef" :active="isPageActive('schedule')" :session="session" @product-changed="emit('product-changed', $event)" @open-project="emit('open-project', $event)" />
    </div>
    <div v-if="canAccessBusiness" v-show="currentPage === 'projects'" class="app-workspace-page">
      <component :is="pageComponents.projects" v-if="pageComponents.projects" ref="projectsBoardRef" :active="isPageActive('projects')" :session="session" />
    </div>
    <div v-if="canAccessBusiness" v-show="currentPage === 'tasks'" class="app-workspace-page">
      <component :is="pageComponents.tasks" v-if="pageComponents.tasks" ref="tasksBoardRef" :active="isPageActive('tasks')" :session="session" />
    </div>
    <div v-show="currentPage === 'versions'" class="app-workspace-page">
      <component :is="pageComponents.versions" v-if="pageComponents.versions"
        ref="versionsBoardRef"
        :active="isPageActive('versions')"
        :session="session"
        @open-requirement="emit('open-requirement', $event)"
        @main-access-change="emit('main-access-change', $event)"
      />
    </div>
    <div v-if="canAccessBusiness" v-show="currentPage === 'templates'" class="app-workspace-page">
      <component :is="pageComponents.templates" v-if="pageComponents.templates" ref="templatesBoardRef" :active="isPageActive('templates')" :session="session" />
    </div>
  </div>
</template>
