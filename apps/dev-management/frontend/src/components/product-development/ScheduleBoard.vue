<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from "vue";
import { CheckCircle2, Plus } from "@lucide/vue";

import {
  convertRequirement,
  convertSoftwareDefect,
  getRequirement,
  getSoftwareDefect,
  linkProjectRequirements,
  linkProjectSoftwareDefects,
  listScheduleProjects,
  listRequirements,
  listSoftwareDefects,
  toErrorMessage,
} from "@/api/dev-management";
import DevManagementLoadingState from "@/components/DevManagementLoadingState.vue";
import { countFacet, optionsWithCounts } from "./filter-counts.js";
import ProductFilterSelect from "@/components/product-development/ProductFilterSelect.vue";
import ScheduleProductGroup from "@/components/product-development/ScheduleProductGroup.vue";
import ScheduleRecordCard from "./ScheduleRecordCard.vue";
import { buildScheduleProductRows, scheduleProductIdentity, SCHEDULE_PRODUCT_ROW_SORT_OPTIONS } from "./schedule-product-groups";
import { projectProducts } from "./project-products.js";
import { scheduleProjectCreationContext } from "./schedule-project-creation.js";
import {
  createScheduleResource,
  scheduleDetailSnapshot,
  scheduleProjectSummary,
  scheduleResourceState,
} from "./schedule-loading";
import {
  buildScheduleDevelopmentPeriodOptions,
} from "@/components/product-development/requirement-development-period";
import ProjectCreateDialog from "@/components/product-development/ProjectCreateDialog.vue";
import ProjectsBoard from "@/components/product-development/ProjectsBoard.vue";
import RequirementsBoard from "@/components/product-development/RequirementsBoard.vue";
import SoftwareDefectsBoard from "@/components/product-development/SoftwareDefectsBoard.vue";
import { APP_CAPABILITIES, hasAppCapability } from "@/access";
import { useDevManagementNotifications } from "@/data/useDevManagementNotifications";
import { useDevManagementReferenceData } from "@/data/useDevManagementReferenceData";
import { useSharedProductCatalog } from "@/data/useSharedProductCatalog";
import { subscribeRequirementProductChange, withCustomProductLocation } from "@/data/requirement-change-events.js";
import { subscribeProjectChange } from "@/data/project-change-events.js";

const props = defineProps({
  active: { type: Boolean, default: true },
  session: { type: Object, default: null },
});
const emit = defineEmits(["product-changed", "open-project"]);

const state = ref({ requirements: [], softwareDefects: [], projects: [] });
const detailState = ref({ requirements: [], softwareDefects: [], projects: [] });
const { notify } = useDevManagementNotifications();
const { loadMetadata, metadata, options, workflows } = useDevManagementReferenceData();
const priorityOptions = options.priorityOptions;
const projectWorkflow = workflows.project;
const resourceStates = reactive({
  hardware: scheduleResourceState(), software: scheduleResourceState(), projects: scheduleResourceState(),
});
const activeResource = computed(() => resourceStates[workItemType.value]);
const requirementInitialLoading = computed(() => !activeResource.value.loaded && activeResource.value.loading);
const projectListAvailable = computed(() => resourceStates.projects.loaded || state.value.projects.length > 0);
const projectInitialLoading = computed(() => !projectListAvailable.value && resourceStates.projects.loading);
const loading = computed(() => activeResource.value.loading || resourceStates.projects.loading);
const refreshing = computed(() => (activeResource.value.loaded && activeResource.value.loading)
  || (resourceStates.projects.loaded && resourceStates.projects.loading));
const saving = ref(false);
const projectCreationSaving = ref(false);
const busy = computed(() => saving.value || projectCreationSaving.value);
const projectCreationContext = ref(null);
const workItemType = ref("hardware");

const filters = reactive({ priority: "", month: "" });
const scheduleDirectoryFilter = ref("全部");
const projectDirectoryFilter = ref("全部");
// Intentionally page-local and shared by both types; never persist sort or editor drafts in the URL.
const productRowSort = ref("product-name");
const selectedIdsByType = reactive({ hardware: [], software: [] });
const selectedProjectId = ref("");
const detailRequirementId = ref("");
const detailSoftwareDefectId = ref("");
const detailProjectId = ref("");
const projectListHeadingRef = ref(null);
const requirementDetailsRef = ref(null);
const softwareDefectDetailsRef = ref(null);
const projectDetailsRef = ref(null);
const projectCreateDialogRef = ref(null);
const newProjectOpen = ref(false);
const scheduleBoardRef = ref(null);
const requirementListHeadingRef = ref(null);

const productCatalog = useSharedProductCatalog();
const catalogError = computed(() => productCatalog.error.value);

let detailReturnTarget = null;
let focusReturnFrame = null;
let disposed = false;
const detailSeeds = { hardware: null, software: null };
const canManageProjects = computed(() => hasAppCapability(props.session, APP_CAPABILITIES.PROJECT_EDIT));

const typeLabels = {
  hardware: { item: "硬件需求", source: "requirements" },
  software: { item: "软件需求", source: "softwareDefects" },
};
const activeTypeLabel = computed(() => typeLabels[workItemType.value]);
const activeItems = computed(() => state.value[activeTypeLabel.value.source] || []);
const activeWorkflow = computed(() => workItemType.value === "software"
  ? workflows.softwareDefect
  : workflows.requirement);
const activeSelection = computed(() => selectedIdsByType[workItemType.value]);
const requirementSelectionDisabled = computed(() => busy.value || !activeResource.value.loaded || Boolean(activeResource.value.error));
const insertionDisabled = computed(() => !activeResource.value.loaded || !resourceStates.projects.loaded
  || Boolean(activeResource.value.error || resourceStates.projects.error) || loading.value);
const filtersByType = { hardware: null, software: null };

const isActive = () => props.active && !disposed;
const resources = {
  projects: createScheduleResource({
    state: resourceStates.projects, isActive, fetch: () => listScheduleProjects(),
    commit: (items) => { state.value.projects = items.map(scheduleProjectSummary); },
  }),
};
for (const type of ["hardware", "software"]) {
  resources[type] = createScheduleResource({
    state: resourceStates[type], isActive,
    fetch: async ({ isCurrent }) => {
      const workflow = type === "software" ? workflows.softwareDefect : workflows.requirement;
      await loadMetadata({ force: Boolean(metadata.value && !workflow.scheduledStage) });
      if (!workflow.scheduledStage) throw new Error("排期阶段配置不可用，请重试");
      if (!isCurrent()) return [];
      return (type === "software" ? listSoftwareDefects : listRequirements)({ stage: workflow.scheduledStage });
    },
    commit: (items) => {
      state.value[typeLabels[type].source] = items;
      if (type === workItemType.value) normalizeActiveFilters();
    },
  });
}

onBeforeUnmount(subscribeProjectChange((project) => replaceProject(project)));
onBeforeUnmount(subscribeRequirementProductChange((event) => {
  resources.hardware.invalidate(); resources.software.invalidate(); resources.projects.invalidate();
  if (event.classificationChanged) {
    if (props.active) void refreshData();
    return;
  }
  if (event.catalogProduct) {
    for (const container of [state.value, detailState.value]) {
      for (const key of ["projects", "requirements", "softwareDefects"]) {
        container[key] = (container[key] || []).map((item) => withCustomProductLocation(item, event.catalogProduct));
      }
    }
    if (props.active) void refreshData();
    return;
  }
  for (const container of [state.value, detailState.value]) {
    if (event.converted) {
      const source = event.sourceKind === "hardware" ? "requirements" : "softwareDefects";
      container[source] = container[source].filter((item) => String(item.id) !== String(event.sourceId));
    }
    const target = event.kind === "hardware" ? "requirements" : "softwareDefects";
    container[target] = [event.item, ...container[target].filter((item) => String(item.id) !== String(event.id))];
  }
  selectedIdsByType[event.sourceKind] = selectedIdsByType[event.sourceKind].filter((id) => String(id) !== String(event.sourceId));
  if (props.active) void refreshData();
}));

function handleProductChanged(event) {
  detailRequirementId.value = ""; detailSoftwareDefectId.value = "";
  emit("product-changed", event);
}

function normalizeActiveFilters() {
  if (!priorityOptions.includes(filters.priority)) filters.priority = priorityOptions[0] || "全部优先级";
  if (!monthOptions.value.some((option) => option.value === filters.month)) filters.month = "全部月份";
}

const scheduledBaseRequirements = computed(() => activeItems.value.filter((item) => (
  Boolean(activeWorkflow.value.scheduledStage)
  && item.stage === activeWorkflow.value.scheduledStage
)));
const monthOptions = computed(() => buildScheduleDevelopmentPeriodOptions(
  scheduledBaseRequirements.value,
));

function priorityRank(priority) {
  const index = priorityOptions.slice(1).indexOf(priority);
  return index < 0 ? priorityOptions.length : index;
}

function directoryValue(level, ...parts) {
  return JSON.stringify([level, ...parts]);
}

function directoryParts(value) {
  try {
    const parts = JSON.parse(String(value || ""));
    return Array.isArray(parts) ? parts : [];
  } catch {
    return [];
  }
}

function directoryFilterOptions(items, { customOnly = false } = {}) {
  const tree = new Map();
  const customNodes = new Map();
  items.forEach((item) => {
    if (item.productSource === "custom") {
      const treeId = Number(item.customTreeId) || 0;
      (item.productPath || []).forEach((node, index, path) => {
        const key = `${treeId}:${Number(node?.id) || 0}`;
        if (!node?.id || customNodes.has(key)) return;
        customNodes.set(key, {
          treeId,
          nodeId: Number(node.id),
          label: `自定义产品树 #${treeId} / ${path.slice(0, index + 1).map((entry) => entry?.name).filter(Boolean).join(" / ")}`,
          keywords: path.slice(0, index + 1).map((entry) => entry?.name).filter(Boolean).join(" "),
        });
      });
      return;
    }
    const domain = item.productDomain || "历史产品域";
    const categoryA = item.productCategoryA || "历史二级分类";
    const categoryB = item.productCategoryB || "历史产品分类";
    const product = item.product || "历史产品";
    const productKey = `${Number(item.productArchiveId) || 0}:${product}`;
    if (!tree.has(domain)) tree.set(domain, new Map());
    if (!tree.get(domain).has(categoryA)) tree.get(domain).set(categoryA, new Map());
    if (!tree.get(domain).get(categoryA).has(categoryB)) tree.get(domain).get(categoryA).set(categoryB, new Map());
    tree.get(domain).get(categoryA).get(categoryB).set(productKey, {
      name: product,
      productArchiveId: Number(item.productArchiveId) || null,
      kingdeeCode: item.productKingdeeCode || "",
    });
  });

  const options = [
    { value: "全部", label: "全部业务产品" },
    ...(!customOnly ? [{ value: directoryValue("source", "archive"), label: "产品档案" }] : []),
    { value: directoryValue("source", "custom"), label: "自定义产品树" },
  ];
  [...tree.entries()]
    .sort(([left], [right]) => left.localeCompare(right, "zh-CN"))
    .forEach(([domain, categoriesA]) => {
      options.push({
        value: directoryValue("archive", "domain", domain),
        label: `产品档案 / ${domain}`,
        keywords: `产品域 ${domain}`,
      });
      [...categoriesA.entries()]
        .sort(([left], [right]) => left.localeCompare(right, "zh-CN"))
        .forEach(([categoryA, categoriesB]) => {
          options.push({
            value: directoryValue("archive", "categoryA", domain, categoryA),
            label: `产品档案 / ${domain} / ${categoryA}`,
            keywords: `二级分类 ${domain} ${categoryA}`,
          });
          [...categoriesB.entries()]
            .sort(([left], [right]) => left.localeCompare(right, "zh-CN"))
            .forEach(([categoryB, products]) => {
              options.push({
                value: directoryValue("archive", "categoryB", domain, categoryA, categoryB),
                label: `产品档案 / ${domain} / ${categoryA} / ${categoryB}`,
                keywords: `产品分类 ${domain} ${categoryA} ${categoryB}`,
              });
              [...products.values()]
                .sort((left, right) => left.name.localeCompare(right.name, "zh-CN") || Number(left.productArchiveId) - Number(right.productArchiveId))
                .forEach((product) => options.push({
                  value: directoryValue("archive", "product", domain, categoryA, categoryB, product.productArchiveId),
                  label: `产品档案 / ${domain} / ${categoryA} / ${categoryB} / ${product.name}`,
                  keywords: `产品 ${domain} ${categoryA} ${categoryB} ${product.name} ${product.kingdeeCode}`,
                }));
            });
        });
    });
  [...customNodes.values()]
    .sort((left, right) => left.label.localeCompare(right.label, "zh-CN"))
    .forEach((node) => options.push({
      value: directoryValue("custom", node.treeId, node.nodeId),
      label: node.label,
      keywords: `自定义产品树 ${node.keywords}`,
    }));
  return options;
}

function matchesDirectory(item, value) {
  if (value === "全部") return true;
  if (Array.isArray(item.products)) return projectProducts(item).some((product) => matchesDirectory(product, value));
  const parts = directoryParts(value);
  if (parts[0] === "source") {
    return (item.productSource === "custom" ? "custom" : "archive") === parts[1];
  }
  if (parts[0] === "custom") {
    const [, treeId, nodeId] = parts;
    return item.productSource === "custom"
      && Number(item.customTreeId) === Number(treeId)
      && (item.productPath || []).some((entry) => Number(entry?.id) === Number(nodeId));
  }
  const [, level, domain = "", categoryA = "", categoryB = "", productArchiveId = null] = parts;
  if (parts[0] !== "archive" || item.productSource === "custom") return false;
  const itemDomain = item.productDomain || "历史产品域";
  const itemCategoryA = item.productCategoryA || "历史二级分类";
  const itemCategoryB = item.productCategoryB || "历史产品分类";
  if (level === "domain") return itemDomain === domain;
  if (level === "categoryA") {
    return itemDomain === domain && itemCategoryA === categoryA;
  }
  if (level === "categoryB") {
    return itemDomain === domain && itemCategoryA === categoryA && itemCategoryB === categoryB;
  }
  if (level === "product") {
    return itemDomain === domain
      && itemCategoryA === categoryA
      && itemCategoryB === categoryB
      && Number(item.productArchiveId) === Number(productArchiveId);
  }
  return true;
}

function itemProductPath(item) {
  const path = item.productSource === "custom"
    ? (item.productPath || []).map((entry) => entry?.name).filter(Boolean)
    : [item.productDomain, item.productCategoryA, item.productCategoryB, item.product].filter(Boolean);
  return `${item.productSource === "custom" ? "自定义产品树" : "产品档案"} · ${path.join(" / ") || "未指定产品"}`;
}

function scheduleItemMatches(item, omit = "") {
    const priorityMatched = filters.priority === "全部优先级" || item.priority === filters.priority;
    const monthMatched = filters.month === "全部月份" || item.targetMonth === filters.month;
    return (omit === "directory" || matchesDirectory(item, scheduleDirectoryFilter.value)) && (omit === "priority" || priorityMatched) && (omit === "month" || monthMatched);
}
const scheduledRequirements = computed(() => scheduledBaseRequirements.value
  .filter(item => scheduleItemMatches(item))
  .sort((left, right) => (
    priorityRank(left.priority) - priorityRank(right.priority)
    || String(left.targetMonth || "").localeCompare(String(right.targetMonth || ""))
  )));

function scheduleDirectoryValues(item) {
  if (Array.isArray(item.products)) return [...new Set(projectProducts(item).flatMap(scheduleDirectoryValues))];
  if (item.productSource === "custom") return [directoryValue("source", "custom"), ...(item.productPath || []).map(node => directoryValue("custom", Number(item.customTreeId), Number(node.id)))];
  const domain = item.productDomain || "历史产品域", a = item.productCategoryA || "历史二级分类", b = item.productCategoryB || "历史产品分类";
  return [directoryValue("source", "archive"), directoryValue("archive", "domain", domain), directoryValue("archive", "categoryA", domain, a), directoryValue("archive", "categoryB", domain, a, b), directoryValue("archive", "product", domain, a, b, Number(item.productArchiveId) || null)];
}
const scheduleFacetCounts = computed(() => ({
  directory: countFacet(scheduledBaseRequirements.value, scheduleItemMatches, scheduleDirectoryValues, "directory"),
  priority: countFacet(scheduledBaseRequirements.value, scheduleItemMatches, item => item.priority, "priority"),
  month: countFacet(scheduledBaseRequirements.value, scheduleItemMatches, item => item.targetMonth, "month"),
}));

const countedSchedulePriorityOptions = computed(() => optionsWithCounts(priorityOptions, activeResource.value.loaded ? scheduleFacetCounts.value.priority : null, "全部优先级"));
const countedScheduleMonthOptions = computed(() => optionsWithCounts(monthOptions.value, activeResource.value.loaded ? scheduleFacetCounts.value.month : null, "全部月份"));
const scheduleCountProps = computed(() => ({ showCounts: true, countUnit: "条需求", resultCount: activeResource.value.loaded ? scheduledRequirements.value.length : null, countsLoading: activeResource.value.loading, countsError: Boolean(activeResource.value.error) }));



function projectRequirementIds(project, type = workItemType.value) {
  return type === "software" ? (project.softwareDefectIds || []) : (project.requirementIds || []);
}

const projectDirectoryItems = computed(() => [...new Map(state.value.projects.map((project) => [String(project.id), project])).values()].filter((project) => (
  projectRequirementIds(project).length > 0
  || (projectRequirementIds(project, "hardware").length === 0
    && projectRequirementIds(project, "software").length === 0)
)));
const projects = computed(() => projectDirectoryItems.value.filter((project) => (
  matchesDirectory(project, scheduleDirectoryFilter.value)
)));

const productRows = computed(() => buildScheduleProductRows(
  activeResource.value.loaded ? scheduledRequirements.value : [],
  projectListAvailable.value ? projects.value : [],
  {
    catalogProducts: productCatalog.allItems.value,
    catalogLoaded: productCatalog.loaded.value,
    includeProduct: (product) => matchesDirectory(product, scheduleDirectoryFilter.value),
    sortBy: productRowSort.value,
    priorities: priorityOptions.slice(1),
  },
));

const productCreationContexts = computed(() => new Map(productRows.value.map((group) => [
  group.key, scheduleProjectCreationContext({ ...group, items: group.requirements }, activeSelection.value, workItemType.value),
])));
const productCreationHintId = (group) => `schedule-project-create-hint-${encodeURIComponent(group.key)}`;
const unifiedDirectoryOptions = computed(() => directoryFilterOptions([
  ...scheduledBaseRequirements.value, ...projectDirectoryItems.value.flatMap(projectProducts),
]));
const unifiedCountsReady = computed(() => activeResource.value.loaded && resourceStates.projects.loaded);
const unifiedDirectoryCounts = computed(() => {
  const requirements = scheduleFacetCounts.value.directory;
  const projects = countFacet(projectDirectoryItems.value, () => true, scheduleDirectoryValues);
  const values = Object.fromEntries([...new Set([...Object.keys(requirements.values), ...Object.keys(projects.values)])]
    .map((key) => [key, (requirements.values[key] || 0) + (projects.values[key] || 0)]));
  return { total: requirements.total + projects.total, values, requirements, projects };
});
const directoryCountDescription = (requirements, projects) => `${requirements} 条${activeTypeLabel.value.item}、${projects} 个项目（项目去重）`;
const countedUnifiedDirectoryOptions = computed(() => optionsWithCounts(unifiedDirectoryOptions.value,
  unifiedCountsReady.value ? unifiedDirectoryCounts.value : null, "全部").map((option) => ({
  ...option,
  countDescription: option.count == null ? "" : directoryCountDescription(
    option.value === "全部" ? unifiedDirectoryCounts.value.requirements.total : unifiedDirectoryCounts.value.requirements.values[option.value] || 0,
    option.value === "全部" ? unifiedDirectoryCounts.value.projects.total : unifiedDirectoryCounts.value.projects.values[option.value] || 0,
  ),
})));
const unifiedDirectoryCountProps = computed(() => ({
  showCounts: true, countUnit: "条记录",
  resultCount: unifiedCountsReady.value ? scheduledRequirements.value.length + projects.value.length : null,
  resultDescription: unifiedCountsReady.value ? directoryCountDescription(scheduledRequirements.value.length, projects.value.length) : "",
  countsLoading: loading.value,
  countsError: Boolean(activeResource.value.error || resourceStates.projects.error),
}));

async function loadProductPreviews() {
  try { await productCatalog.load(); } catch { /* Records retain their product snapshots. */ }
}

watch(() => props.active, active => {
  if (active) void loadProductPreviews();
}, { immediate: true });

function rememberDetailTrigger(item, kind, event) {
  detailReturnTarget = { id: String(item.id), kind, type: workItemType.value, key: event?.currentTarget?.dataset.scheduleProductKey || scheduleProductIdentity(item, kind).key, element: event?.currentTarget };
}

function restoreDetailTrigger() {
  const target = detailReturnTarget;
  detailReturnTarget = null;
  if (!target) return;
  void nextTick(() => {
    if (focusReturnFrame !== null) window.cancelAnimationFrame(focusReturnFrame);
    focusReturnFrame = window.requestAnimationFrame(() => {
      focusReturnFrame = null;
      if (!props.active || detailProjectId.value || detailRequirementId.value || detailSoftwareDefectId.value || target.type !== workItemType.value) return;
      const root = scheduleBoardRef.value;
      const isVisible = (element) => element?.isConnected && element.getClientRects().length > 0;
      const record = [...(root?.querySelectorAll("[data-schedule-record-id]") || [])]
        .find((element) => element.dataset.scheduleRecordId === target.id && element.dataset.scheduleRecordType === target.kind
          && (element.dataset.scheduleProductKey === target.key));
      if (isVisible(target.element)) target.element.focus();
      else if (isVisible(record)) record.focus();
      else {
        const group = [...(root?.querySelectorAll("[data-schedule-group-key]") || [])]
          .find((element) => element.dataset.scheduleGroupKey === target.key);
        const productCard = group?.querySelector(".pd-schedule-product-card");
        if (isVisible(productCard)) productCard.focus();
        else (target.kind === "project" ? projectListHeadingRef.value : requirementListHeadingRef.value)?.focus();
      }
    });
  });
}
watch(detailRequirementId, (value, previous) => { if (!value && previous) restoreDetailTrigger(); });
watch(detailSoftwareDefectId, (value, previous) => { if (!value && previous) restoreDetailTrigger(); });
watch(detailProjectId, (value, previous) => { if (!value && previous) restoreDetailTrigger(); });

function pendingEditor() {
  return [requirementDetailsRef.value, softwareDefectDetailsRef.value, projectDetailsRef.value, projectCreateDialogRef.value]
    .find((editor) => editor?.hasPendingChanges?.());
}

function openRequirementProject(project, editor) {
  if (busy.value || !props.active) return;
  editor?.requestLeave?.(() => {
    detailReturnTarget = null;
    detailRequirementId.value = "";
    detailSoftwareDefectId.value = "";
    emit("open-project", project);
  }, {
    title: "查看项目前保存需求？",
    message: "当前需求有未保存的修改。保存后查看项目，或不保存并直接离开。",
  });
}

function switchWorkItemType(type) {
  if (!typeLabels[type] || type === workItemType.value || busy.value) return;
  const apply = () => {
    filtersByType[workItemType.value] = { ...filters };
    detailReturnTarget = null;
    detailRequirementId.value = "";
    detailSoftwareDefectId.value = "";
    detailProjectId.value = "";
    selectedProjectId.value = "";
    newProjectOpen.value = false;
    workItemType.value = type;
    scheduleDirectoryFilter.value = "全部";
    projectDirectoryFilter.value = "全部";
    const previous = filtersByType[type] || filters;
    filters.priority = priorityOptions.includes(previous.priority) ? previous.priority : priorityOptions[0] || "";
    filters.month = monthOptions.value.some((option) => option.value === previous.month) ? previous.month : "全部月份";
    nextTick(() => scheduleBoardRef.value?.querySelector(`[data-ai-action="schedule.type.${type}"]`)?.focus());
    void loadData();
  };
  // Requirement drawers handle clean exits too, including their in-flight save guard.
  const editor = requirementDetailsRef.value || softwareDefectDetailsRef.value || pendingEditor();
  if (editor) editor.requestLeave?.(apply);
  else apply();
}

const selectedRequirements = computed(() => {
  const selectedIds = new Set(activeSelection.value.map(String));
  return activeItems.value.filter((item) => selectedIds.has(String(item.id)));
});




function sameId(left, right) {
  return String(left) === String(right);
}

function isRequirementSelected(requirementId) {
  return activeSelection.value.some((id) => sameId(id, requirementId));
}

function toggleRequirementSelection(item) {
  if (!canManageProjects.value || requirementSelectionDisabled.value) return;
  if (isRequirementSelected(item.id)) {
    selectedIdsByType[workItemType.value] = activeSelection.value.filter((id) => !sameId(id, item.id));
    return;
  }
  selectedIdsByType[workItemType.value] = [...activeSelection.value, String(item.id)];
}

function openRequirementDetails(item, event) {
  if (!item?.id) return;
  const kind = workItemType.value === "software" ? "softwareDefect" : "requirement";
  rememberDetailTrigger(item, kind, event);
  const source = activeTypeLabel.value.source;
  detailState.value[source] = [scheduleDetailSnapshot(item)];
  detailSeeds[workItemType.value] = detailState.value[source][0];
  if (workItemType.value === "software") detailSoftwareDefectId.value = item.id;
  else detailRequirementId.value = item.id;
}

function closeRequirementDetails(type) {
  if (type === "software") detailSoftwareDefectId.value = "";
  else detailRequirementId.value = "";
}

function openProjectDetails(project, event) {
  if (!project?.id) return;
  rememberDetailTrigger(project, "project", event);
  selectedProjectId.value = project.id;
  detailState.value.projects = [scheduleDetailSnapshot(project)];
  detailProjectId.value = project.id;
}

function closeProjectDetails() {
  detailProjectId.value = "";
}

function handleProjectDeleted(projectId) {
  resources.projects.invalidate();
  state.value.projects = state.value.projects.filter((project) => !sameId(project.id, projectId));
  if (sameId(selectedProjectId.value, projectId)) selectedProjectId.value = "";
  if (sameId(detailProjectId.value, projectId)) {
    detailProjectId.value = "";
    nextTick(() => {
      if (!detailProjectId.value && props.active) projectListHeadingRef.value?.focus();
    });
  }
  void refreshData().catch((error) => notify(toErrorMessage(error, "项目删除后排期刷新失败，请重试")));
}

function replaceProject(project) {
  resources.projects.invalidate();
  project = scheduleProjectSummary(project);
  const index = state.value.projects.findIndex((item) => sameId(item.id, project.id));
  if (index >= 0) state.value.projects[index] = project;
  else state.value.projects.unshift(project);
  // A successful write is visible before the first list read finishes. Fetch
  // the complete list again because that obsolete read was just invalidated.
  if (!resourceStates.projects.loaded) void resources.projects.load();
}

function handleRequirementProjectSaved(project) {
  replaceProject(project);
}

function replaceItem(item, source) {
  const type = source === "softwareDefects" ? "software" : "hardware";
  resources[type].invalidate();
  const index = state.value[source].findIndex((entry) => sameId(entry.id, item.id));
  if (item.stage !== (type === "software" ? workflows.softwareDefect : workflows.requirement).scheduledStage) {
    if (index >= 0) state.value[source].splice(index, 1);
  } else if (index >= 0) state.value[source][index] = item;
  else state.value[source].unshift(item);
}

for (const type of ["hardware", "software"]) {
  const source = typeLabels[type].source;
  watch(() => detailState.value[source].map((item) => item), (items, previous) => {
    items.filter((item) => item !== detailSeeds[type]).forEach((item) => replaceItem(item, source));
    if (!items.length && previous?.length) {
      resources[type].invalidate();
      const removed = new Set(previous.map((item) => String(item.id)));
      state.value[source] = state.value[source].filter((item) => !removed.has(String(item.id)));
    }
  });
}

async function attachRequirement(requirement, projectId, type) {
  const project = state.value.projects.find((item) => sameId(item.id, projectId));
  if (!project) throw new Error("目标项目不存在");

  const previousProjects = state.value.projects.filter((entry) => (
    !sameId(entry.id, project.id)
    && projectRequirementIds(entry, type).some((id) => sameId(id, requirement.id))
  ));
  const convert = type === "software" ? convertSoftwareDefect : convertRequirement;
  const getItem = type === "software" ? getSoftwareDefect : getRequirement;
  const link = type === "software" ? linkProjectSoftwareDefects : linkProjectRequirements;
  replaceProject(await convert(requirement.id, {
    transferMode: "existing",
    existingProjectId: Number(project.id),
  }));
  for (const previousProject of previousProjects) {
    replaceProject(await link(
      previousProject.id,
      projectRequirementIds(previousProject, type).filter((id) => !sameId(id, requirement.id)),
    ));
  }
  const updated = await getItem(requirement.id);
  const key = typeLabels[type].source;
  replaceItem(updated, key);
}

async function refreshData(type = workItemType.value) {
  await Promise.all([resources[type].load(), resources.projects.load()]);
  if (resourceStates[type].error || resourceStates.projects.error) {
    throw resourceStates[type].error || resourceStates.projects.error;
  }
}

async function attachSelectedToProject(project) {
  if (!canManageProjects.value || busy.value || insertionDisabled.value) return;
  return attachRequirementsToProject(project, [...selectedRequirements.value], workItemType.value);
}

async function attachRequirementsToProject(project, requirements, type) {
  const itemLabel = typeLabels[type].item;
  if (!requirements.length) {
    notify(`请先选择${activeTypeLabel.value.item}`);
    return;
  }

  const succeededIds = [];
  const failedIds = [];
  let firstError = null;
  saving.value = true;
  for (const requirement of requirements) {
    try {
      await attachRequirement(requirement, project.id, type);
      succeededIds.push(String(requirement.id));
    } catch (error) {
      failedIds.push(String(requirement.id));
      firstError ||= error;
      try {
        await refreshData(type);
      } catch {
        // The final refresh below reports the current server state when possible.
      }
    }
  }

  selectedIdsByType[type] = selectedIdsByType[type]
    .filter((id) => !succeededIds.includes(String(id)));
  try {
    await refreshData(type);
  } catch (error) {
    firstError ||= error;
  } finally {
    selectedProjectId.value = project.id;
    saving.value = false;
  }

  if (failedIds.length) {
    const summary = succeededIds.length
      ? `已关联 ${succeededIds.length} 条${itemLabel}，${failedIds.length} 条关联失败`
      : `${failedIds.length} 条${itemLabel}关联失败`;
    notify(`${summary}：${toErrorMessage(firstError, "请稍后重试")}`);
    return;
  }
  if (firstError) {
    notify(`${itemLabel}已关联，但数据刷新失败：${toErrorMessage(firstError)}`);
    return;
  }
  notify(`已将 ${succeededIds.length} 条${itemLabel}关联到项目`);
}

function openProjectCreation() {
  if (!canManageProjects.value || busy.value || newProjectOpen.value) return;
  projectCreationContext.value = null;
  newProjectOpen.value = true;
}

function openProductProjectCreation(group) {
  if (!canManageProjects.value || busy.value || newProjectOpen.value
    || requirementSelectionDisabled.value) return;
  const context = productCreationContexts.value.get(group.key);
  if (!context || context.disabledReason) return;
  projectCreationContext.value = context;
  newProjectOpen.value = true;
}

async function handleProjectCreated(project) {
  const context = projectCreationContext.value;
  const existingIndex = state.value.projects.findIndex((item) => sameId(item.id, project.id));
  if (existingIndex >= 0) state.value.projects.splice(existingIndex, 1);
  replaceProject(project);
  projectDirectoryFilter.value = "全部";
  newProjectOpen.value = false;
  projectCreationContext.value = null;
  if (context) {
    await attachRequirementsToProject(project, context.requirements, context.type);
    // A failed refresh must not hide a project that the server has already created.
    if (!state.value.projects.some((item) => sameId(item.id, project.id))) replaceProject(project);
    await nextTick();
    if (props.active && !disposed) {
      const card = [...(scheduleBoardRef.value?.querySelectorAll('[data-schedule-record-type="project"]') || [])]
        .find((element) => sameId(element.dataset.scheduleRecordId, project.id) && element.getClientRects().length);
      (card || projectListHeadingRef.value)?.focus({ preventScroll: true });
    }
    return;
  }
  notify("项目已创建");
}

function projectStatusClass(status) {
  if (status === projectWorkflow.pausedStatus) return "pd-stage-tag--danger";
  if ((projectWorkflow.warningStatuses || []).includes(status)) return "pd-stage-tag--warn";
  return "pd-stage-tag--blue";
}

async function loadData() {
  const type = workItemType.value;
  const results = await Promise.all([resources[type].load(), resources.projects.load()]);
  return results.every(Boolean);
}

for (const type of ["hardware", "software"]) {
  const source = typeLabels[type].source;
  const workflow = type === "software" ? workflows.softwareDefect : workflows.requirement;
  watch(() => state.value[source].filter((item) => workflow.scheduledStage && item.stage === workflow.scheduledStage), (requirements) => {
    const scheduledIds = new Set(requirements.map((item) => String(item.id)));
    selectedIdsByType[type] = selectedIdsByType[type].filter((id) => scheduledIds.has(String(id)));
  });
}

defineExpose({
  hasPendingChanges: () => Boolean(busy.value || pendingEditor()),
  requestLeave: (action, options = {}) => busy.value || (pendingEditor()?.requestLeave?.(action, options) ?? false),
});

watch(() => props.active, (active) => {
  if (active) void loadData();
  else Object.values(resources).forEach((resource) => resource.invalidate());
}, { immediate: true });
onBeforeUnmount(() => {
  disposed = true;
  Object.values(resources).forEach((resource) => resource.invalidate());

  if (focusReturnFrame !== null) window.cancelAnimationFrame(focusReturnFrame);
});
</script>

<template>
  <div ref="scheduleBoardRef" class="pd-schedule-board" :aria-busy="loading || refreshing">
    <div class="pd-schedule-surface">
      <header class="pd-schedule-page-head">
        <h2>排期计划</h2>
        <div class="pd-schedule-type-switch" role="group" aria-label="排期需求类型">
          <button type="button" class="pd-quiet-button" :class="{ active: workItemType === 'hardware' }" :aria-pressed="workItemType === 'hardware'" :disabled="busy" data-ai-action="schedule.type.hardware" @click="switchWorkItemType('hardware')">硬件</button>
          <button type="button" class="pd-quiet-button" :class="{ active: workItemType === 'software' }" :aria-pressed="workItemType === 'software'" :disabled="busy" data-ai-action="schedule.type.software" @click="switchWorkItemType('software')">软件</button>
        </div>
      </header>
      <span v-if="refreshing" class="sr-only" role="status" aria-live="polite">排期数据更新中</span>

        <div class="pd-schedule-desktop-toolbar">
          <div class="pd-schedule-unified-filters">
            <ProductFilterSelect v-model="scheduleDirectoryFilter" class="pd-directory-filter" :options="countedUnifiedDirectoryOptions" v-bind="unifiedDirectoryCountProps" clear-value="全部" aria-label="排期产品来源和路径筛选" search-placeholder="搜索产品来源或路径" menu-width="460px" teleport-menu />
            <ProductFilterSelect v-model="filters.priority" class="pd-schedule-select pd-schedule-select--priority" :options="countedSchedulePriorityOptions" v-bind="scheduleCountProps" label="需求优先级" clear-value="全部优先级" :aria-label="`排期${activeTypeLabel.item}优先级筛选`" search-placeholder="搜索优先级" teleport-menu />
            <ProductFilterSelect v-model="filters.month" class="pd-schedule-select pd-schedule-select--month" :options="countedScheduleMonthOptions" v-bind="scheduleCountProps" label="需求执行月份" clear-value="全部月份" :aria-label="`排期${activeTypeLabel.item}月份筛选`" search-placeholder="搜索月份" teleport-menu align-right />
            <ProductFilterSelect v-model="productRowSort" class="pd-schedule-select pd-schedule-select--sort" :options="SCHEDULE_PRODUCT_ROW_SORT_OPTIONS" :searchable="false" :clearable="false" label="排序" aria-label="排期产品行排序方式" teleport-menu align-right />
          </div>
          <span v-if="canManageProjects && activeSelection.length" class="pd-selected-count">已选 {{ activeSelection.length }} 条</span>
          <button v-if="canManageProjects" type="button" class="pd-primary-button" :disabled="busy || projectInitialLoading" @click="openProjectCreation"><Plus :size="15" />新建项目</button>
          <p>{{ canManageProjects ? `勾选${activeTypeLabel.item}后，可跨产品批量插入现有项目` : `查看参与项目中已进入排期的${activeTypeLabel.item}` }}</p>
        </div>
        <div v-if="activeResource.error || resourceStates.projects.error || catalogError" class="pd-schedule-resource-messages">
          <div v-if="activeResource.error" class="pd-api-state offline"><span role="alert">{{ activeTypeLabel.item }}排期数据加载失败：{{ toErrorMessage(activeResource.error) }}</span><button type="button" class="pd-text-button" :disabled="activeResource.loading || busy" data-ai-action="schedule.requirements.retry" @click="resources[workItemType].load()">重试</button></div>
          <div v-if="resourceStates.projects.error" class="pd-api-state offline"><span role="alert">项目列表加载失败：{{ toErrorMessage(resourceStates.projects.error) }}</span><button type="button" class="pd-text-button" :disabled="resourceStates.projects.loading || busy" data-ai-action="schedule.projects.retry" @click="resources.projects.load()">重试</button></div>
          <div v-if="catalogError" class="pd-api-state"><span>产品档案加载失败，当前使用已有产品信息</span><button type="button" class="pd-text-button" :disabled="productCatalog.loading.value" @click="loadProductPreviews">重试</button></div>
        </div>
        <div class="pd-schedule-table-scroll" role="region" aria-label="按产品排列的排期计划，可左右滚动" tabindex="0">
          <table class="pd-schedule-table" aria-label="产品需求项目排期">
            <colgroup><col class="pd-schedule-product-col" /><col /><col /></colgroup>
            <thead><tr>
              <th scope="col"><span class="pd-schedule-col-label">产品列</span></th>
              <th scope="col" :aria-busy="activeResource.loading"><span class="pd-schedule-col-label">需求列</span><h2 ref="requirementListHeadingRef" tabindex="-1">排期中的{{ activeTypeLabel.item }}</h2><DevManagementLoadingState :active="requirementInitialLoading" compact :label="`正在加载排期${activeTypeLabel.item}...`" /></th>
              <th scope="col" :aria-busy="resourceStates.projects.loading"><span class="pd-schedule-col-label">项目列</span><h2 ref="projectListHeadingRef" tabindex="-1">当前项目列表</h2><DevManagementLoadingState :active="projectInitialLoading" compact label="正在加载项目列表..." /></th>
            </tr></thead>
            <tbody>
              <tr v-for="group in productRows" :key="`${workItemType}:${group.key}`" :data-schedule-product-row="group.key">
                <th scope="row" class="pd-schedule-product-cell" :data-schedule-group-key="group.key" data-schedule-column="product">
                  <ScheduleProductGroup :group="group" :actions-visible="canManageProjects && Boolean(productCreationContexts.get(group.key))">
                    <template #actions>
                      <small v-if="productCreationContexts.get(group.key)?.disabledReason" :id="productCreationHintId(group)" class="pd-product-creation-hint">{{ productCreationContexts.get(group.key).disabledReason }}</small>
                      <button type="button" class="pd-primary-button" :aria-label="`新建项目：${group.product?.name || group.name}`"
                        :aria-describedby="productCreationContexts.get(group.key)?.disabledReason ? productCreationHintId(group) : undefined"
                        :disabled="busy || requirementSelectionDisabled || Boolean(productCreationContexts.get(group.key)?.disabledReason)"
                        data-ai-action="schedule.requirements.product.create-project" @click="openProductProjectCreation(group)"><Plus :size="15" />新建项目</button>
                    </template>
                  </ScheduleProductGroup>
                </th>
                <td :data-schedule-group-key="group.key" data-schedule-column="requirements" :aria-busy="activeResource.loading">
                  <div class="pd-schedule-row-items">
                    <ScheduleRecordCard v-for="item in group.requirements" :key="item.id" :item="item" :product-key="group.key"
                      :work-item-type="workItemType" :requirement-label="activeTypeLabel.item" :product-path="itemProductPath(item)"
                      :selected="isRequirementSelected(item.id)" :manageable="canManageProjects" :selection-disabled="requirementSelectionDisabled"
                      @open="openRequirementDetails(item, $event)" @select="toggleRequirementSelection(item)" />
                  </div>
                </td>
                <td :data-schedule-group-key="group.key" data-schedule-column="projects" :aria-busy="resourceStates.projects.loading">
                  <div class="pd-schedule-row-items">
                    <ScheduleRecordCard v-for="project in group.projects" :key="project.id" kind="project" :item="project" :product-key="group.key"
                      :work-item-type="workItemType" :requirement-label="activeTypeLabel.item" :selected="selectedProjectId === project.id" :manageable="canManageProjects"
                      :status-class="projectStatusClass(project.status)" :insertion-disabled="busy || insertionDisabled || !activeSelection.length"
                      @open="openProjectDetails(project, $event)" @insert="attachSelectedToProject(project)" />
                  </div>
                </td>
              </tr>
              <tr v-if="unifiedCountsReady && !loading && !activeResource.error && !resourceStates.projects.error && !productRows.length"><td colspan="3"><div class="pd-empty-block"><CheckCircle2 :size="24" /><strong>没有匹配的需求或项目</strong><span>请调整筛选条件。</span></div></td></tr>
            </tbody>
          </table>
        </div>

    </div>

    <RequirementsBoard
      v-if="detailRequirementId"
      ref="requirementDetailsRef"
      :detail-only="true"
      :detail-requirement-id="detailRequirementId"
      :shared-state="detailState"
      :shared-notify="notify"
      :session="session"
      @close-detail="closeRequirementDetails('hardware')"
      @product-changed="handleProductChanged"
      @project-saved="handleRequirementProjectSaved"
      @open-project="openRequirementProject($event, requirementDetailsRef)"
    />

    <SoftwareDefectsBoard
      v-if="detailSoftwareDefectId"
      ref="softwareDefectDetailsRef"
      :detail-only="true"
      :detail-software-defect-id="detailSoftwareDefectId"
      :shared-state="detailState"
      :shared-notify="notify"
      :session="session"
      @close-detail="closeRequirementDetails('software')"
      @product-changed="handleProductChanged"
      @project-saved="handleRequirementProjectSaved"
      @open-project="openRequirementProject($event, softwareDefectDetailsRef)"
    />

    <ProjectsBoard
      v-if="detailProjectId"
      ref="projectDetailsRef"
      :detail-only="true"
      :detail-project-id="detailProjectId"
      :shared-state="detailState"
      :shared-notify="notify"
      :session="session"
      @close-detail="closeProjectDetails"
      @project-deleted="handleProjectDeleted"
      @project-saved="replaceProject"
    />

    <ProjectCreateDialog
      ref="projectCreateDialogRef"
      :open="newProjectOpen"
      :session="session"
      :initial-project-name="projectCreationContext?.initialProjectName || ''"
      :initial-project-type="projectCreationContext?.initialProjectType || ''"
      :initial-product="projectCreationContext?.initialProduct || null"
      @busy-change="projectCreationSaving = $event"
      @close="newProjectOpen = false"
      @created="handleProjectCreated"
      @error="notify"
    />

  </div>
</template>

<style scoped>
.pd-schedule-board { --schedule-column-min-height: 620px; display: flex; flex-direction: column; gap: 10px; min-width: 0; height: 100%; overflow: auto; padding: 16px 18px 18px; color: #0f172a; container-name: pd-schedule-board; container-type: inline-size; }
.pd-schedule-surface { display: contents; }
.pd-schedule-page-head { display: contents; }
.pd-schedule-page-head h2 { display: none; }
.pd-schedule-type-switch { --schedule-switch-accent: #246bfe; --schedule-switch-surface: #eef4ff; display: flex; flex-shrink: 0; gap: 8px; }
.pd-schedule-type-switch button { min-width: 64px; }
.pd-schedule-type-switch button.active { border-color: var(--schedule-switch-accent); background: var(--schedule-switch-surface); color: var(--schedule-switch-accent); }
.pd-schedule-type-switch button:focus-visible { outline: 2px solid var(--schedule-switch-accent); outline-offset: 2px; }
.pd-schedule-type-switch button:disabled { cursor: not-allowed; opacity: .6; }
.pd-schedule-toolbar h2 {
  margin: 3px 0 0;
  color: var(--pd-page-title-color);
  font-family: var(--pd-title-font-family);
  font-size: var(--pd-page-title-size);
  font-weight: var(--pd-page-title-weight);
  line-height: var(--pd-page-title-line-height);
  letter-spacing: 0;
}
.pd-schedule-toolbar p { margin: 5px 0 0; color: #64748b; font-size: 13px; line-height: 20px; }
.pd-schedule-title-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.pd-selected-count { display: inline-flex; min-height: 22px; align-items: center; border-radius: 999px; background: #eaf1ff; padding: 0 8px; color: #1f57c9; font-size: 11px; font-weight: 750; }
.pd-product-creation-hint { min-width: 0; color: #718096; font-size: 12px; line-height: 18px; overflow-wrap: anywhere; }
.pd-primary-button, .pd-quiet-button, .pd-icon-button { display: inline-flex; align-items: center; justify-content: center; gap: 6px; border: 1px solid #dbe5ef; border-radius: 6px; background: #fff; color: #475569; cursor: pointer; font-size: 12px; font-weight: 750; white-space: nowrap; }
.pd-primary-button { min-height: 34px; border-color: #2563eb; background: #2563eb; padding: 0 12px; color: #fff; box-shadow: 0 3px 8px rgb(37 99 235 / 18%); }
.pd-primary-button:hover { border-color: #1d4ed8; background: #1d4ed8; }
.pd-quiet-button { min-height: 34px; background: #f8fafc; padding: 0 12px; }
.pd-schedule-grid { display: grid; flex: 1; grid-template-columns: minmax(0, 1fr); gap: 14px; min-width: 0; min-height: 0; }
.pd-schedule-column { position: relative; z-index: 1; display: grid; grid-template-rows: auto minmax(0, 1fr); min-width: 0; min-height: var(--schedule-column-min-height); overflow: visible; border: 1px solid #d8e0ea; border-radius: 8px; background: #fff; container-name: pd-schedule-column; container-type: inline-size; }
.pd-schedule-sticky { position: sticky; top: 0; z-index: 30; background: #fff; border-radius: 8px 8px 0 0; }
.pd-schedule-toolbar { display: flex; min-height: 65px; align-items: flex-start; justify-content: space-between; gap: 16px; border-bottom: 1px solid #e8eef5; padding: 14px; }
.pd-schedule-filters { display: grid; align-items: center; gap: 8px; border-bottom: 1px solid #eef2f7; padding: 12px 14px; }
.pd-schedule-filters--requirements { grid-template-columns: minmax(0, 1fr) 116px 116px; }
.pd-schedule-filters--projects { grid-template-columns: minmax(0, 1fr); }
.pd-directory-filter, .pd-schedule-select { width: 100%; min-width: 0; }
.pd-schedule-list { display: grid; align-content: start; gap: 10px; min-height: 0; overflow: auto; padding: 12px; }
.pd-primary-button:disabled { border-color: #a9c2ff; background: #9dbbff; box-shadow: none; cursor: not-allowed; }
.pd-empty-block { display: flex; min-height: 210px; flex-direction: column; align-items: center; justify-content: center; gap: 6px; color: #94a3b8; }.pd-empty-block svg { color: #cbd5e1; margin-bottom: 4px; }.pd-empty-block strong { color: #64748b; font-size: 13px; }.pd-empty-block span { font-size: 11px; }
@container pd-schedule-column (max-width: 590px) {
  .pd-schedule-filters--requirements { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .pd-schedule-filters--requirements .pd-directory-filter { grid-column: 1 / -1; }
}
.pd-schedule-board {
    --schedule-product-column-width: 220px;
    --schedule-table-min-width: 980px;
    --schedule-panel-border: #d8e0ea;
    --schedule-cell-inset: 12px;
    --schedule-row-block-inset: 6px;
    --schedule-card-gap: 8px;
    --schedule-filter-gap: 8px;
    --schedule-directory-min-width: 200px;
    --schedule-priority-width: 220px;
    --schedule-month-width: 280px;
    --schedule-sort-width: 176px;
    --schedule-filters-inline-width: calc(var(--schedule-directory-min-width) + var(--schedule-priority-width) + var(--schedule-month-width) + var(--schedule-sort-width) + 3 * var(--schedule-filter-gap));
    overflow: hidden;
  }
.pd-schedule-surface { display: flex; min-width: 0; min-height: 0; flex: 1; flex-direction: column; overflow: hidden; border: 1px solid var(--schedule-panel-border); border-radius: 8px; background: #fff; }
.pd-schedule-page-head { display: flex; min-width: 0; flex-shrink: 0; align-items: center; gap: 16px; border-bottom: 1px solid var(--schedule-panel-border); background: #fff; padding: 14px; }
.pd-schedule-page-head h2 { display: block; margin: 0; color: var(--pd-page-title-color); font-family: var(--pd-title-font-family); font-size: var(--pd-page-title-size); font-weight: var(--pd-page-title-weight); line-height: var(--pd-page-title-line-height); }
.pd-schedule-desktop-toolbar { display: flex; min-width: 0; flex-shrink: 0; flex-wrap: wrap; align-items: center; gap: var(--schedule-filter-gap); padding: 12px 14px; border-bottom: 1px solid var(--schedule-panel-border); container: pd-schedule-toolbar / inline-size; }
.pd-schedule-unified-filters { display: flex; min-width: 0; flex: 1 1 var(--schedule-filters-inline-width); flex-wrap: wrap; gap: var(--schedule-filter-gap); }
.pd-schedule-unified-filters .pd-directory-filter { min-width: var(--schedule-directory-min-width); flex: 1 1 var(--schedule-directory-min-width); }
.pd-schedule-select--priority { width: var(--schedule-priority-width); flex: 0 0 var(--schedule-priority-width); }
.pd-schedule-select--month { width: var(--schedule-month-width); flex: 0 0 var(--schedule-month-width); }
.pd-schedule-select--sort { width: var(--schedule-sort-width); flex: 0 0 var(--schedule-sort-width); }
.pd-schedule-desktop-toolbar > p { flex-basis: 100%; margin: 0; color: #64748b; font-size: 12px; line-height: 18px; }
.pd-schedule-resource-messages { flex-shrink: 0; padding-inline: 14px; }
.pd-schedule-table-scroll { min-width: 0; min-height: 0; flex: 1; overflow: auto; }
.pd-schedule-table-scroll:focus-visible { outline: 2px solid #2563eb; outline-offset: -2px; }
.pd-schedule-table { width: 100%; min-width: var(--schedule-table-min-width); table-layout: fixed; border-collapse: separate; border-spacing: 0; text-align: left; }
.pd-schedule-product-col { width: var(--schedule-product-column-width); }
.pd-schedule-table th, .pd-schedule-table td { padding: var(--schedule-cell-inset); border-bottom: 1px solid var(--schedule-panel-border); vertical-align: top; }
.pd-schedule-table tbody th, .pd-schedule-table tbody td { padding-block: var(--schedule-row-block-inset); }
.pd-schedule-table th + th, .pd-schedule-table td { border-left: 1px solid var(--schedule-panel-border); }
.pd-schedule-table td[colspan] { border-left: 0; }
.pd-schedule-table thead th { position: sticky; top: 0; z-index: 10; background: #f8fafc; font-weight: 600; }
.pd-schedule-col-label { display: block; color: #334155; font-size: 13px; line-height: 20px; }
.pd-schedule-table thead h2 { margin: 3px 0 0; color: #64748b; font-size: 12px; font-weight: 400; line-height: 18px; }
.pd-schedule-table .pd-schedule-product-cell { vertical-align: middle; font-weight: 400; }
.pd-schedule-row-items { display: grid; min-width: 0; align-content: start; gap: var(--schedule-card-gap); container-name: pd-schedule-column; container-type: inline-size; }
/* 200 + 220 + 280 + 176 + three 8px gaps: wrap based on toolbar space, not viewport. */
@container pd-schedule-toolbar (width < 900px) {
  .pd-schedule-unified-filters .pd-directory-filter { flex-basis: 100%; }
}
</style>
