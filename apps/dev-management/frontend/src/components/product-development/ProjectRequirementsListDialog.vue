<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from "vue";
import { sanitizeRichHtml } from "@platform-ui";
import { Check, Link2, Plus, RotateCw, Unlink, X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";

import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import DevManagementLoadingState from "@/components/DevManagementLoadingState.vue";
import {
  createProjectRequirement, getProject, getProjectRequirementManagement, linkProjectRequirements,
  linkProjectSoftwareDefects, listRequirements, listSoftwareDefects,
  unlinkProjectRequirement, unlinkProjectSoftwareDefect,
} from "@/api/dev-management";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import RequirementCreateFields from "./RequirementCreateFields.vue";
import ProjectRequirementCardContent from "./ProjectRequirementCardContent.vue";
import ProductFilterSelect from "./ProductFilterSelect.vue";
import { useDevManagementReferenceData } from "@/data/useDevManagementReferenceData";
import { publishRequirementProductChange } from "@/data/requirement-change-events.js";
import { publishProjectChange } from "@/data/project-change-events.js";
import { buildRequirementDevelopmentPeriodOptions, currentDevelopmentPeriod, developmentPeriodParts, formatDevelopmentPeriod, isSelectableRequirementDevelopmentPeriod } from "./requirement-development-period.js";
import { projectRequirementDefaultMonth, requirementCreateErrors } from "./requirement-create.js";
import { sanitizeRequirementRichText } from "./requirement-rich-text.js";
import { projectProductKey, projectProductPath, projectMatchesRequirementScope } from "./project-products.js";
import { projectRequirementLinkable, projectRequirementMatchesSearch } from "./project-requirement-links.js";

const props = defineProps({
  open: { type: Boolean, default: false },
  projectId: { type: [String, Number], default: "" },
  projectName: { type: String, default: "" },
  project: { type: Object, default: null },
  identity: { type: String, default: "" },
  canManage: { type: Boolean, default: false },
  catalogProducts: { type: Array, default: () => [] },
});
const emit = defineEmits(["close", "updated"]);

const dialogRef = ref(null);

const hardware = ref([]);
const software = ref([]);
const linkedGroups = computed(() => [
  { kind: "hardware", label: "硬件", items: hardware.value },
  { kind: "software", label: "软件", items: software.value },
].filter((group) => group.items.length));
const loading = ref(false);
const errorMessage = ref("");
const management = ref({ hardware: null, software: null });
const mode = ref("list");
const kind = ref("hardware");
const draft = reactive({});
const draftSnapshot = ref("");
const fieldsRef = ref(null);
const query = ref("");
const candidates = ref({ hardware: [], software: [] });
const selectedIds = reactive({ hardware: [], software: [] });
const candidateLoading = ref(false);
const candidateError = ref("");
const actionError = ref("");
const metadataFailed = ref(false);
const announcement = ref("");
const busy = ref(false);
const uncertain = ref(false);
const errors = ref({});
const discardOpen = ref(false);
const unlinkTarget = ref(null);
const { options, defaults, workflows, loadMetadata } = useDevManagementReferenceData();
const currentPeriod = ref(currentDevelopmentPeriod());
const monthOptions = computed(() => {
  const months = buildRequirementDevelopmentPeriodOptions(currentPeriod.value);
  // Keep a distant project start visible without bypassing the existing server window.
  if (developmentPeriodParts(draft.targetMonth) && !months.some((month) => month.value === draft.targetMonth)) {
    months.push({ value: draft.targetMonth, label: formatDevelopmentPeriod(draft.targetMonth), disabled: true });
  }
  return months;
});
const typeOptions = computed(() => kind.value === "software" ? options.softwareDefectTypeOptions : options.requirementTypeOptions);
const eligibleProducts = computed(() => management.value[kind.value]?.createProducts || []);
const productOptions = computed(() => eligibleProducts.value.map((product) => ({
  value: projectProductKey(product), label: productProductLabel(product),
})));
const manages = computed(() => props.canManage && management.value.hardware?.canManage && management.value.software?.canManage);
const managementUnavailableNotice = computed(() => {
  if (manages.value) return "";
  if ([management.value.hardware, management.value.software].some((config) => config?.canManage === false)) {
    return "项目管理权限已变更，请刷新后重试";
  }
  return "新建及新增关联暂不可用，已有需求仍可取消关联";
});
const creationNotices = computed(() => {
  if (!manages.value) return [];
  const notices = [];
  for (const targetKind of ["hardware", "software"]) {
    const reason = creationDisabledReason(targetKind);
    if (!reason) continue;
    const existing = notices.find((notice) => notice.text === reason);
    if (existing) existing.kinds.push(targetKind);
    else notices.push({ id: `create-${targetKind}-reason`, text: reason, kinds: [targetKind] });
  }
  return notices;
});
const dirty = computed(() => mode.value === "create" ? JSON.stringify(draft) !== draftSnapshot.value
  : selectedIds.hardware.length + selectedIds.software.length > 0);
const filteredCandidates = computed(() => {
  const linked = new Set((kind.value === "software" ? software.value : hardware.value).map((item) => String(item.id)));
  return candidates.value[kind.value].filter((item) => !linked.has(String(item.id))
    && projectRequirementMatchesSearch(item, query.value, []));
});
let modeTrigger = null;
let modeFocusAction = "";
let pendingLeave = null;
let candidateGeneration = 0;
let disposed = false;
let requestGeneration = 0;
let previousFocus = null;
let previousBodyOverflow = "";
let bodyLocked = false;


async function load() {
  const generation = ++requestGeneration;
  const projectId = String(props.projectId || "");
  if (!props.open || !projectId) return;
  loading.value = true;
  errorMessage.value = "";
  try {
    const [nextHardware, nextSoftware] = await Promise.all([
      getProjectRequirementManagement(projectId, "hardware"),
      getProjectRequirementManagement(projectId, "software"),
    ]);
    if (generation !== requestGeneration || !props.open || projectId !== String(props.projectId || "")) return;
    // The lightweight link endpoints omit the fields used by the shared cards.
    // Read one project snapshot only when linked cards need those fields.
    const needsDetails = [...nextHardware.items, ...nextSoftware.items].some((item) => !Object.hasOwn(item, "productScopeLevel") || !Object.hasOwn(item, "stage"));
    const details = needsDetails ? await getProject(projectId) : null;
    if (!contextCurrent(generation) || projectId !== String(props.projectId || "")) return;
    const withDetails = (items, records = []) => {
      const byId = new Map(records.map((item) => [String(item.id), item]));
      return items.map((item) => {
        const detail = byId.get(String(item.id));
        return { ...detail, ...item, description: item.description ?? item.summary ?? detail?.description ?? "" };
      });
    };
    hardware.value = withDetails(nextHardware.items, details?.requirements);
    software.value = withDetails(nextSoftware.items, details?.softwareDefects);
    management.value = { hardware: nextHardware.management, software: nextSoftware.management };
    uncertain.value = false;
  } catch (error) {
    if (generation !== requestGeneration || !props.open || projectId !== String(props.projectId || "")) return;
    errorMessage.value = String(error?.message || "功能需求加载失败");
  } finally {
    if (generation === requestGeneration) loading.value = false;
  }
}

function close() {
  if (!requestLeave(() => emit("close"))) emit("close");
}

function productProductLabel(product) {
  return projectProductPath(product) || product.product || product.customProduct?.name || "未命名产品";
}

function creationDisabledReason(targetKind) {
  if (!manages.value) return managementUnavailableNotice.value;
  const config = management.value[targetKind];
  if (config?.error) return config.error;
  return config?.createProducts?.length ? "" : `当前项目没有可用于${targetKind === "software" ? "软件" : "硬件"}需求的有效产品`;
}

function creationDescriptionId(targetKind) {
  return managementUnavailableNotice.value ? "project-requirements-management-notice"
    : creationNotices.value.find((notice) => notice.kinds.includes(targetKind))?.id;
}

function canUnlink(targetKind) {
  // The existing single-link DELETE needs project permission, not the new creation metadata.
  return props.canManage && management.value[targetKind]?.canManage !== false;
}

async function startCreate(targetKind, event) {
  if (busy.value || creationDisabledReason(targetKind)) return;
  modeTrigger = event?.currentTarget || document.activeElement;
  modeFocusAction = `project.requirements.create.${targetKind}`;
  kind.value = targetKind;
  mode.value = "create";
  actionError.value = "";
  errors.value = {};
  currentPeriod.value = currentDevelopmentPeriod();
  const config = defaults[targetKind === "software" ? "softwareDefect" : "requirement"];
  const targetMonth = projectRequirementDefaultMonth(props.project, currentPeriod.value);
  Object.assign(draft, { title: "", requirementType: "", priority: config.priority || "", targetMonth,
    description: "", expectedOutcome: "", productKey: eligibleProducts.value.length === 1 ? projectProductKey(eligibleProducts.value[0]) : "" });
  if (!isSelectableRequirementDevelopmentPeriod(targetMonth, currentPeriod.value)) {
    errors.value.targetMonth = "项目开始月份超出可选范围，请选择当前月或未来 11 个月";
  }
  draftSnapshot.value = JSON.stringify(draft);
  await nextTick();
  fieldsRef.value?.focus();
  await loadCreateMetadata();
}

async function loadCreateMetadata(force = false) {
  const generation = requestGeneration;
  try {
    await loadMetadata({ force });
    if (contextCurrent(generation) && metadataFailed.value) {
      metadataFailed.value = false;
      actionError.value = "";
    }
  } catch (error) {
    if (contextCurrent(generation) && mode.value === "create") {
      metadataFailed.value = true;
      actionError.value = String(error?.message || "需求选项加载失败");
    }
  }
}

async function loadCandidates() {
  const generation = ++candidateGeneration;
  candidateLoading.value = true;
  candidateError.value = "";
  try {
    const [nextHardware, nextSoftware] = await Promise.all([listRequirements(), listSoftwareDefects()]);
    if (generation !== candidateGeneration || !props.open || disposed) return;
    const linkedHardware = new Set(hardware.value.map((item) => String(item.id)));
    const linkedSoftware = new Set(software.value.map((item) => String(item.id)));
    candidates.value = {
      hardware: nextHardware.filter((item) => !linkedHardware.has(String(item.id)) && projectRequirementLinkable(item, workflows.requirement)),
      software: nextSoftware.filter((item) => !linkedSoftware.has(String(item.id)) && projectMatchesRequirementScope(item, props.project, { requireActive: true })),
    };
  } catch (error) {
    if (generation === candidateGeneration) candidateError.value = String(error?.message || "候选需求加载失败");
  } finally {
    if (generation === candidateGeneration) candidateLoading.value = false;
  }
}

function startLink(event) {
  if (!manages.value || busy.value) return;
  modeTrigger = event?.currentTarget || document.activeElement;
  modeFocusAction = "project.requirements.link";
  mode.value = "link";
  kind.value = "hardware";
  query.value = "";
  actionError.value = "";
  void loadCandidates();
  nextTick(() => dialogRef.value?.querySelector('input[type="search"]')?.focus());
}

function backToList() {
  mode.value = "list";
  selectedIds.hardware = [];
  selectedIds.software = [];
  draftSnapshot.value = "";
  candidateGeneration += 1;
  candidateLoading.value = false;
  actionError.value = "";
  nextTick(() => {
    const target = modeTrigger?.isConnected ? modeTrigger
      : dialogRef.value?.querySelector(`[data-ai-action="${modeFocusAction}"]`);
    target?.focus({ preventScroll: true });
  });
}

function requestLeave(action) {
  if (busy.value || unlinkTarget.value || discardOpen.value) return true;
  if (!dirty.value) return false;
  pendingLeave = action;
  discardOpen.value = true;
  return true;
}

function leaveForm() {
  if (!requestLeave(backToList)) backToList();
}

function discard() {
  const action = pendingLeave;
  pendingLeave = null;
  discardOpen.value = false;
  backToList();
  action?.();
}

function applyProject(project, item = null) {
  hardware.value = project.requirements || [];
  software.value = project.softwareDefects || [];
  emit("updated", project);
  publishProjectChange(project);
  publishRequirementProductChange({ projectRequirementsChanged: true, project, item, kind: kind.value });
}

function contextCurrent(generation) {
  return generation === requestGeneration && props.open && !disposed;
}

async function mutate(operation, { creating = false, unlinkKind = "" } = {}) {
  if (busy.value || !(unlinkKind ? canUnlink(unlinkKind) : manages.value) || uncertain.value) return false;
  const generation = requestGeneration;
  busy.value = true;
  actionError.value = "";
  try {
    const result = await operation();
    if (!contextCurrent(generation)) return false;
    const project = result.project || result;
    if (!project?.id || String(project.id) !== String(props.projectId)) throw new Error("返回项目不一致");
    applyProject(project, result.item);
    announcement.value = creating ? "需求已创建并关联当前项目" : "项目需求关联已更新";
    return true;
  } catch (error) {
    if (!contextCurrent(generation)) return false;
    uncertain.value = !error?.status || error.status >= 500;
    actionError.value = uncertain.value
      ? `${creating ? "创建" : "保存"}结果尚未确认，请先刷新核对，避免重复操作。${error?.message || ""}`
      : String(error?.message || "操作失败，请重试");
    return false;
  } finally {
    if (contextCurrent(generation)) busy.value = false;
  }
}

async function submitCreate() {
  errors.value = requirementCreateErrors(draft, { typeOptions: typeOptions.value, currentPeriod: currentPeriod.value, kind: kind.value });
  const product = eligibleProducts.value.find((row) => projectProductKey(row) === draft.productKey);
  if (!product) errors.value.productKey = "请选择当前项目的有效产品";
  if (Object.keys(errors.value).length) return;
  const success = await mutate(() => createProjectRequirement(props.projectId, kind.value, {
    ...draft, ...product, productScopeLevel: product.productSource === "custom" ? "customProduct" : "product",
    customScopeNodeId: product.customProductId,
    description: sanitizeRequirementRichText(draft.description, sanitizeRichHtml),
    expectedOutcome: sanitizeRequirementRichText(draft.expectedOutcome, sanitizeRichHtml),
  }), { creating: true });
  if (success) backToList();
}

async function submitLinks() {
  // Preserve successful halves on partial failure; only unsaved selections remain.
  for (const targetKind of ["hardware", "software"]) {
    const ids = [...selectedIds[targetKind]];
    if (!ids.length) continue;
    const api = targetKind === "software" ? linkProjectSoftwareDefects : linkProjectRequirements;
    if (!await mutate(() => api(props.projectId, ids, { mode: "append" }))) return;
    selectedIds[targetKind] = [];
  }
  backToList();
}

function askUnlink(targetKind, item, event) {
  if (busy.value || uncertain.value || !canUnlink(targetKind)) return;
  modeTrigger = event.currentTarget;
  actionError.value = "";
  unlinkTarget.value = { kind: targetKind, item };
}

async function confirmUnlink() {
  const target = unlinkTarget.value;
  if (!target) return;
  const api = target.kind === "software" ? unlinkProjectSoftwareDefect : unlinkProjectRequirement;
  if (await mutate(() => api(props.projectId, target.item.id), { unlinkKind: target.kind })) {
    unlinkTarget.value = null;
    nextTick(() => {
      const focusTarget = dialogRef.value?.querySelector('[data-ai-action="project.requirements.unlink"]:not(:disabled)')
        || dialogRef.value?.querySelector('[data-ai-action="project.requirements.link"]:not(:disabled)')
        || dialogRef.value?.querySelector('.pd-project-requirements-close');
      focusTarget?.focus({ preventScroll: true });
    });
  }
}

function beforeUnload(event) {
  if (!props.open || (!dirty.value && !busy.value)) return;
  event.preventDefault();
  event.returnValue = "";
}

defineExpose({ hasPendingChanges: () => Boolean(props.open && (dirty.value || busy.value)), requestLeave });

function focusables() {
  return [...(dialogRef.value?.querySelectorAll(
    'button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
  ) || [])].filter((element) => element.getClientRects().length);
}

function handleKeydown(event) {
  if (!props.open || event.defaultPrevented || discardOpen.value || unlinkTarget.value) return;
  // A select menu owns Esc and Tab until it closes.
  if (document.querySelector('.pd-searchable-filter-menu[role="listbox"]')) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    if (mode.value === "list") close();
    else leaveForm();
    return;
  }
  if (event.key !== "Tab") return;
  const items = focusables();
  if (!items.length) return;
  const first = items[0];
  const last = items.at(-1);
  if (event.shiftKey && (document.activeElement === first || !dialogRef.value?.contains(document.activeElement))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (document.activeElement === last || !dialogRef.value?.contains(document.activeElement))) {
    event.preventDefault();
    first.focus();
  }
}

function handleAfterEnter() {
  dialogRef.value?.querySelector("button")?.focus({ preventScroll: true });
}

function handleAfterLeave() {
  if (props.open || typeof document === "undefined") return;
  if (bodyLocked) {
    document.body.style.overflow = previousBodyOverflow;
    bodyLocked = false;
  }
  const target = previousFocus?.isConnected ? previousFocus : [...document.querySelectorAll(
    '[data-ai-action="project.requirements.open"]',
  )].find((element) => element.dataset.projectId === String(props.projectId));
  previousFocus = null;
  if (target?.isConnected) nextTick(() => target.focus?.({ preventScroll: true }));
}

watch(() => draft.productKey, () => { delete errors.value.productKey; });
watch(() => draft.targetMonth, () => {
  if (isSelectableRequirementDevelopmentPeriod(draft.targetMonth, currentPeriod.value)) delete errors.value.targetMonth;
});

watch([() => props.open, () => props.projectId, () => props.identity], ([open]) => {
  requestGeneration += 1;
  candidateGeneration += 1;
  busy.value = false;
  mode.value = "list";
  selectedIds.hardware = [];
  selectedIds.software = [];
  management.value = { hardware: null, software: null };
  draftSnapshot.value = "";
  discardOpen.value = false;
  unlinkTarget.value = null;
  actionError.value = "";
  announcement.value = "";
  uncertain.value = false;
  if (open) {
    if (typeof document !== "undefined" && !bodyLocked) {
      previousFocus = document.activeElement;
      previousBodyOverflow = document.body.style.overflow;
      document.body.style.overflow = "hidden";
      bodyLocked = true;
    }
    void load();
  } else {
    requestGeneration += 1;
    loading.value = false;
  }
}, { immediate: true });

if (typeof document !== "undefined") {
  document.addEventListener("keydown", handleKeydown, true);
  window.addEventListener("beforeunload", beforeUnload);
}

function relationLabel(item) {
  return item?.isConversion ? "正式承接" : "人工关联";

}

function priorityClass(priority) {
  const value = String(priority || "").trim().toLowerCase();
  return ["p0", "p1", "p2", "p3"].includes(value) ? `is-${value}` : "is-unset";
}




onBeforeUnmount(() => {

  disposed = true;
  candidateGeneration += 1;
  requestGeneration += 1;
  if (typeof document === "undefined") return;
  document.removeEventListener("keydown", handleKeydown, true);
  window.removeEventListener("beforeunload", beforeUnload);
  if (bodyLocked) document.body.style.overflow = previousBodyOverflow;
});
</script>

<template>
  <Teleport to="body">
    <DevManagementLayerTransition kind="dialog" @after-enter="handleAfterEnter" @after-leave="handleAfterLeave">
      <div v-if="open" class="pd-project-requirements-layer" v-backdrop-dismiss="close">
        <section
          ref="dialogRef"
          class="pd-project-requirements-dialog"
          :class="{ 'pd-project-requirements-dialog--cards': mode !== 'create' }"
          role="dialog"
          aria-modal="true"
          aria-labelledby="project-requirements-title"
          :aria-busy="loading || busy"
          data-dev-management-layer-panel
          @click.stop
        >
          <header class="pd-project-requirements-head">
            <div>
              <h2 id="project-requirements-title">{{ mode === 'create' ? `新建${kind === 'software' ? '软件' : '硬件'}需求` : mode === 'link' ? '关联其他需求' : '功能需求' }}</h2>
              <p>{{ projectName }}</p>
            </div>
            <button type="button" class="pd-project-requirements-close" :aria-label="mode === 'list' ? '关闭功能需求' : '返回功能需求列表'" :title="mode === 'list' ? '关闭' : '返回功能需求列表'" :disabled="busy" @click="mode === 'list' ? close() : leaveForm()"><X :size="18" /></button>
          </header>
          <div class="pd-project-requirements-body">
            <p v-if="announcement" role="status" class="pd-project-requirements-notice">{{ announcement }}</p>
            <div v-if="actionError && !unlinkTarget" role="alert" class="pd-project-requirements-error">
              <span>{{ actionError }}</span>
              <button v-if="uncertain" type="button" class="pd-project-requirements-retry" :disabled="loading || busy" @click="load">刷新核对</button>
              <button v-else-if="metadataFailed && mode === 'create'" type="button" class="pd-project-requirements-retry" :disabled="busy" @click="loadCreateMetadata(true)">重试选项</button>
            </div>
            <div v-if="errorMessage" class="pd-project-requirements-error" role="alert">
              <span>功能需求加载失败：{{ errorMessage }}</span>
              <button type="button" class="pd-project-requirements-retry" :disabled="loading" data-ai-action="project.requirements.retry" @click="load"><RotateCw :size="14" />重试</button>
            </div>
            <DevManagementLoadingState v-if="loading" active label="正在加载功能需求..." />
            <template v-else-if="!errorMessage && mode === 'list'">
              <div v-if="canManage" class="pd-project-requirements-toolbar">
                <div class="pd-project-requirements-actions" role="group" aria-label="管理项目功能需求">
                  <button type="button" class="pd-project-requirements-retry pd-project-requirements-primary" data-ai-action="project.requirements.link" :disabled="!manages || busy || uncertain" :aria-describedby="managementUnavailableNotice ? 'project-requirements-management-notice' : undefined" @click="startLink"><Link2 :size="14" aria-hidden="true" />关联其他需求</button>
                  <button v-for="targetKind in ['hardware', 'software']" :key="targetKind" type="button" class="pd-project-requirements-retry" :data-ai-action="`project.requirements.create.${targetKind}`" :disabled="busy || uncertain || Boolean(creationDisabledReason(targetKind))" :aria-describedby="creationDescriptionId(targetKind)" @click="startCreate(targetKind, $event)"><Plus :size="14" aria-hidden="true" />新建{{ targetKind === 'software' ? '软件' : '硬件' }}需求</button>
                  <button type="button" class="pd-project-requirements-retry pd-project-requirements-refresh" :disabled="busy" data-ai-action="project.requirements.refresh" @click="load"><RotateCw :size="14" aria-hidden="true" />刷新</button>
                </div>
                <p v-if="managementUnavailableNotice" id="project-requirements-management-notice" class="pd-project-requirements-hint" role="status">{{ managementUnavailableNotice }}</p>
                <p v-for="notice in creationNotices" :id="notice.id" :key="notice.id" class="pd-project-requirements-hint" role="status">{{ notice.text }}</p>
              </div>
              <section v-for="group in linkedGroups" :key="group.kind" class="pd-project-requirements-group" :aria-labelledby="`project-${group.kind}-requirements-title`">
                <h3 :id="`project-${group.kind}-requirements-title`">{{ group.label }}需求 <span>{{ group.items.length }}</span></h3>
                <ul>
                  <li v-for="item in group.items" :key="`${group.kind}:${item.id}`" :class="priorityClass(item.priority)" :data-requirement-priority="item.priority || ''">

                      <ProjectRequirementCardContent :requirement="item" :kind="group.kind" :catalog-products="catalogProducts" :relation-labels="[relationLabel(item)]" compact show-description>
                        <template v-if="canUnlink(group.kind)" #actions>
                          <button type="button" class="pd-project-requirements-unlink" data-ai-action="project.requirements.unlink" :disabled="busy || uncertain" :aria-label="`取消关联${group.label}需求：${item.title}`" @click="askUnlink(group.kind, item, $event)"><Unlink :size="14" aria-hidden="true" />取消关联</button>
                        </template>
                      </ProjectRequirementCardContent>

                  </li>
                </ul>
              </section>
              <p v-if="!hardware.length && !software.length" class="pd-project-requirements-none">该项目尚未关联功能需求</p>
              <span class="sr-only" role="status"><Check :size="12" aria-hidden="true" />{{ hardware.length + software.length }} 条需求</span>
            </template>
            <form v-else-if="!errorMessage && mode === 'create'" class="pd-project-requirements-form" novalidate @submit.prevent="submitCreate">
              <p class="pd-project-requirements-notice">目标项目：{{ projectName }} · 创建后阶段：{{ management[kind]?.stage === '暂停' ? '已暂停' : management[kind]?.stage }}</p>
              <label class="pd-project-requirements-product">
                <span>产品归属（必填）</span>
                <ProductFilterSelect v-model="draft.productKey" :options="productOptions" :clearable="false" :disabled="busy || eligibleProducts.length === 1" placeholder="请选择项目产品" aria-label="选择项目需求产品（必填）" :aria-invalid="Boolean(errors.productKey)" teleport-menu />
                <small v-if="errors.productKey" role="alert">{{ errors.productKey }}</small>
              </label>
              <RequirementCreateFields ref="fieldsRef" :draft="draft" :kind="kind" :type-options="typeOptions" :priority-options="options.priorityOptions.slice(1)" :month-options="monthOptions" :disabled="busy" :errors="errors" />
              <footer class="pd-project-requirements-actions">
                <button type="button" class="pd-project-requirements-retry" :disabled="busy" @click="leaveForm">返回需求列表</button>
                <button type="submit" class="pd-project-requirements-retry pd-project-requirements-primary" :disabled="busy || loading || uncertain || !manages">{{ busy ? '创建中...' : '创建并关联' }}</button>
              </footer>
            </form>
            <div v-else-if="!errorMessage && mode === 'link'" class="pd-project-requirements-form">
              <div class="pd-project-requirements-kind" role="group" aria-label="候选需求分类">
                <button v-for="targetKind in ['hardware', 'software']" :key="targetKind" type="button" class="pd-project-requirements-retry" :aria-pressed="kind === targetKind" :disabled="busy" @click="kind = targetKind">{{ targetKind === 'software' ? '软件' : '硬件' }}需求</button>
              </div>
              <label class="pd-project-requirements-product"><span>搜索需求</span><input v-model="query" type="search" aria-label="搜索可关联需求" placeholder="搜索名称、编号或产品路径" :disabled="busy" /></label>
              <p v-if="candidateError" class="pd-project-requirements-error" role="alert">{{ candidateError }}<button type="button" class="pd-project-requirements-retry" :disabled="busy || candidateLoading" @click="loadCandidates">重试</button></p>
              <DevManagementLoadingState v-else-if="candidateLoading" active label="正在加载候选需求..." />
              <fieldset v-else class="pd-project-requirements-candidates" :disabled="busy">
                <legend class="sr-only">选择{{ kind === 'software' ? '软件' : '硬件' }}需求</legend>
                <label v-for="item in filteredCandidates" :key="`${kind}:${item.id}`" :data-requirement-priority="item.priority || ''">
                  <input v-model="selectedIds[kind]" type="checkbox" :value="item.id" :aria-label="`关联${item.title}`" />
                  <ProjectRequirementCardContent  :requirement="item" :kind="kind" :catalog-products="catalogProducts" :state-label="selectedIds[kind].includes(item.id) ? '已选择关联' : '可手动关联'" :state-tone="selectedIds[kind].includes(item.id) ? 'selected' : 'available'" compact show-description />
                </label>
                <p v-if="!filteredCandidates.length" class="pd-project-requirements-none">没有可关联的需求</p>
              </fieldset>
              <footer class="pd-project-requirements-actions">
                <span role="status">已选 {{ selectedIds.hardware.length + selectedIds.software.length }} 条需求</span>
                <button type="button" class="pd-project-requirements-retry" :disabled="busy" @click="leaveForm">返回需求列表</button>
                <button type="button" class="pd-project-requirements-retry pd-project-requirements-primary" :disabled="busy || uncertain || candidateLoading || Boolean(candidateError) || !selectedIds.hardware.length && !selectedIds.software.length" @click="submitLinks">{{ busy ? '关联中...' : '确认关联' }}</button>
              </footer>
            </div>
          </div>
        </section>
      </div>
    </DevManagementLayerTransition>
  </Teleport>
  <UnsavedChangesDialog :open="discardOpen" @cancel="discardOpen = false; pendingLeave = null" @confirm="discard" />
  <UnsavedChangesDialog :open="Boolean(unlinkTarget)" title="取消关联需求" :message="`确认取消“${unlinkTarget?.item.title || ''}”与当前项目的关联？需求本身不会删除。`" cancel-text="保留关联" confirm-text="取消关联" :busy="busy" :error-message="actionError" :confirm-disabled="uncertain" @cancel="unlinkTarget = null" @confirm="confirmUnlink" />
</template>

<style scoped>
.pd-project-requirements-layer { --pd-filter-menu-z-index: 1901; position: fixed; inset: 0; z-index: 1900; display: flex; align-items: center; justify-content: center; background: rgb(15 23 42 / 42%); padding: 16px; }
.pd-project-requirements-dialog { display: flex; width: min(820px, calc(var(--platform-layout-width, 100vw) - 32px)); max-height: min(760px, calc(100dvh - 32px)); min-height: 260px; flex-direction: column; overflow: hidden; border: 1px solid #dbe3ec; border-radius: 8px; outline: none; background: #fff; box-shadow: 0 18px 48px rgb(15 23 42 / 22%); }
.pd-project-requirements-head { display: flex; min-height: 64px; flex: 0 0 auto; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid #e2e8f0; padding: 10px 14px 10px 18px; }
.pd-project-requirements-head h2 { margin: 0; color: #0f172a; font-size: 16px; line-height: 22px; }
.pd-project-requirements-head p { max-width: min(560px, calc(var(--platform-layout-width, 100vw) * 0.7)); margin: 3px 0 0; overflow: hidden; color: #64748b; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.pd-project-requirements-close { display: inline-flex; width: 36px; height: 36px; flex: 0 0 36px; align-items: center; justify-content: center; border: 1px solid #dbe3ec; border-radius: 6px; background: #fff; color: #475569; cursor: pointer; }
.pd-project-requirements-close:hover { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }
.pd-project-requirements-close:focus-visible, .pd-project-requirements-retry:focus-visible, .pd-project-requirements-unlink:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.pd-project-requirements-body { display: grid; min-height: 0; gap: 14px; overflow: auto; padding: 16px; }
.pd-project-requirements-group { min-width: 0; }
.pd-project-requirements-group h3 { display: flex; align-items: center; gap: 8px; margin: 0 0 8px; color: #1e293b; font-size: 14px; }
.pd-project-requirements-group h3 span { display: inline-grid; min-width: 22px; height: 22px; place-items: center; border-radius: 11px; background: #eff6ff; padding: 0 6px; color: #1d4ed8; font-size: 11px; font-variant-numeric: tabular-nums; }
.pd-project-requirements-group ul { display: grid; gap: 1px; margin: 0; padding: 0; list-style: none; border: 1px solid #e2e8f0; border-radius: 6px; overflow: hidden; }
.pd-project-requirements-group li { display: grid; min-width: 0; gap: 6px; border-bottom: 1px solid #edf1f5; background: #fff; padding: 10px; }
.pd-project-requirements-group li:nth-child(even) { background: #f8fafc; }
.pd-project-requirements-group li:last-child { border-bottom: 0; }
.pd-project-requirement-heading { display: flex; min-width: 0; align-items: flex-start; justify-content: space-between; gap: 10px; }
.pd-project-requirement-identity { display: flex; min-width: 0; align-items: baseline; flex-wrap: wrap; gap: 4px 10px; }
.pd-project-requirement-tools { display: flex; flex: 0 0 auto; align-items: center; gap: 8px; }
.pd-project-requirement-name { min-width: 0; color: #1e293b; font-size: 14px; font-weight: 600; line-height: 20px; overflow-wrap: anywhere; }
.pd-project-requirement-relation { border-radius: 4px; background: #eff6ff; padding: 2px 6px; color: #1d4ed8; font-size: 11px; white-space: nowrap; }
.pd-project-requirement-summary { margin: 0; color: #475569; font-size: 13px; line-height: 19px; white-space: pre-wrap; overflow-wrap: anywhere; }
.pd-project-requirement-meta { display: flex; flex-wrap: wrap; gap: 5px 16px; color: #475569; font-size: 12px; font-variant-numeric: tabular-nums; }
.pd-project-requirement-meta > span { display: inline-flex; flex-wrap: wrap; gap: 5px; }
.pd-project-requirement-meta-label { color: #64748b; }
.pd-project-requirement-priority { display: inline-flex; width: 30px; height: 22px; flex: 0 0 30px; align-items: center; justify-content: center; border-radius: 4px; font-size: 10px; font-weight: 850; line-height: 1; white-space: nowrap; }
.pd-project-requirement-priority.is-p0 { background: #fef2f2; color: #dc2626; }
.pd-project-requirement-priority.is-p1 { background: #fff7ed; color: #ea580c; }
.pd-project-requirement-priority.is-p2 { background: #e9f0ff; color: #1f57c9; }
.pd-project-requirement-priority.is-p3,
.pd-project-requirement-priority.is-unset { width: auto; min-width: 30px; flex-basis: auto; border-radius: 4px; background: #f1f5f9; padding: 0 5px; color: #64748b; font-weight: 700; }
.pd-project-requirements-none { margin: 0; border: 1px solid #e2e8f0; border-radius: 6px; background: #f8fafc; padding: 16px; color: #64748b; font-size: 12px; text-align: center; }
.pd-project-requirements-none { margin-top: -4px; border-style: dashed; }
.pd-project-requirements-error { display: flex; min-height: 42px; align-items: center; justify-content: space-between; gap: 12px; border: 1px solid #fecaca; border-radius: 6px; background: #fff7f7; padding: 8px 10px; color: #b91c1c; font-size: 12px; }
.pd-project-requirements-retry { display: inline-flex; min-height: 32px; flex: 0 0 auto; align-items: center; gap: 6px; border: 1px solid #cbd5e1; border-radius: 5px; background: #fff; padding: 0 10px; color: #334155; font: inherit; cursor: pointer; }
.pd-project-requirements-retry:hover:not(:disabled) { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }
.pd-project-requirements-retry:disabled { opacity: .55; cursor: not-allowed; }
.pd-project-requirements-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.pd-project-requirements-actions > span[role="status"] { margin-right: auto; color: #64748b; font-size: 12px; }
.pd-project-requirements-toolbar { display: grid; min-width: 0; gap: 8px; padding-bottom: 12px; border-bottom: 1px solid #e2e8f0; }
.pd-project-requirements-refresh { margin-left: auto; }
.pd-project-requirements-hint { margin: 0; color: #64748b; font-size: 12px; line-height: 18px; overflow-wrap: anywhere; }
.pd-project-requirements-unlink { display: inline-flex; min-height: 28px; flex: 0 0 auto; align-items: center; gap: 4px; border: 0; border-radius: 4px; background: transparent; padding: 4px 6px; color: #b91c1c; font: inherit; font-size: 12px; white-space: nowrap; cursor: pointer; }
.pd-project-requirements-unlink:hover:not(:disabled) { background: #fef2f2; }
.pd-project-requirements-unlink:disabled { opacity: .5; cursor: not-allowed; }
.pd-project-requirements-form { display: grid; min-width: 0; gap: 14px; }
.pd-project-requirements-notice { margin: 0; padding: 8px 10px; border-radius: 6px; background: #eff6ff; color: #1d4ed8; font-size: 12px; }
.pd-project-requirements-product { display: grid; gap: 6px; min-width: 0; color: #475569; font-size: 12px; }
.pd-project-requirements-product small { color: #b91c1c; }
.pd-project-requirements-product input { min-height: 35px; width: 100%; box-sizing: border-box; border: 1px solid #dbe3ec; border-radius: 6px; padding: 8px 10px; font: inherit; }
.pd-project-requirements-kind { display: flex; gap: 8px; }
.pd-project-requirements-kind [aria-pressed="true"] { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }
.pd-project-requirements-primary { background: #2563eb; border-color: #2563eb; color: #fff; }
.pd-project-requirements-primary:hover:not(:disabled) { background: #1d4ed8; border-color: #1d4ed8; color: #fff; }
.pd-project-requirements-candidates { display: grid; min-width: 0; max-height: 330px; overflow: auto; gap: 8px; margin: 0; padding: 0; border: 0; }
.pd-project-requirements-candidates > label { display: flex; align-items: flex-start; gap: 10px; padding: 10px; border: 1px solid #dbe3ec; border-radius: 6px; cursor: pointer; }
.pd-project-requirements-candidates > label > span:not(.pd-project-requirement-card-content) { display: grid; min-width: 0; gap: 4px; overflow-wrap: anywhere; font-size: 13px; color: #334155; }
.pd-project-requirements-candidates small { font-size: 12px; color: #64748b; }
.pd-project-requirements-candidates input { margin-top: 4px; }
.pd-project-requirements-dialog--cards {
    --pd-project-requirement-columns: minmax(0, 1fr) fit-content(12rem) fit-content(26rem) max-content max-content;
    width: min(1180px, calc(var(--platform-layout-width, 100vw) - 32px));
  }
.pd-project-requirements-dialog--cards :deep(.pd-project-requirement-card-product > span) { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pd-project-requirements-group ul { gap: 8px; border: 0; border-radius: 0; overflow: visible; }
.pd-project-requirements-group li,
  .pd-project-requirements-candidates > label { container: project-linked-requirement / inline-size; min-width: 0; border: 1px solid #e1e8f0; border-left: 4px solid var(--pd-requirement-priority-text, #94a3b8); border-radius: 7px; background: #f8fafc; padding: 10px; }
.pd-project-requirements-group li:last-child { border-bottom: 1px solid #e1e8f0; }
.pd-project-requirements-candidates > label { gap: 9px; }
.pd-project-requirements-candidates > label:has(input:checked) { border-color: #9ebcff; border-left-color: var(--pd-requirement-priority-text, #94a3b8); background: #f2f6ff; }
.pd-project-requirements-candidates > label:focus-within { outline: 2px solid #2563eb; outline-offset: -2px; }
.pd-project-requirements-candidates input { flex: 0 0 auto; margin: 3px 0 0; accent-color: #246bfe; }
.pd-project-requirements-unlink { margin-left: auto; }
</style>
