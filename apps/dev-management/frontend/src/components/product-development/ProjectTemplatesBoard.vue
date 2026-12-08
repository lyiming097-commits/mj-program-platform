<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import {
  GripVertical,
  Pencil,
  Plus,
  RefreshCw,
  Trash2,
} from "@lucide/vue";

import {
  createTemplate,
  deleteTemplate,
  toErrorMessage,
  updateTemplate,
  updateTemplateMetadata,
} from "@/api/dev-management";
import { APP_CAPABILITIES, hasAppCapability } from "@/access";
import DevManagementLoadingState from "@/components/DevManagementLoadingState.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import CustomProductFormDialog from "@/components/product-development/CustomProductFormDialog.vue";
import ProductFilterSelect from "@/components/product-development/ProductFilterSelect.vue";
import ProjectTemplateSyncDialog from "@/components/product-development/ProjectTemplateSyncDialog.vue";
import {
  moveTemplateStage,
  normalizeLifecyclePeriod,
  normalizeTemplateStageOrder,
  orderedTemplateTypes,
  reorderTemplateLine,
  stagesForLifecyclePeriod,
  TEMPLATE_MATRIX_METRICS,
  templatePeriodColumnWidths,
  TEMPLATE_LIFECYCLE_PERIODS,
  templateTypeLabel,
} from "@/components/product-development/project-template-matrix";
import { dialogDraftSnapshot } from "@/data/dialog-draft-state";
import { useDevManagementNotifications } from "@/data/useDevManagementNotifications";
import { publishProjectChange } from "@/data/project-change-events.js";
import {
  setProjectTemplates,
  useDevManagementReferenceData,
} from "@/data/useDevManagementReferenceData";

const props = defineProps({
  active: { type: Boolean, default: true },
  session: { type: Object, default: null },
});

const { notify } = useDevManagementNotifications();
const {
  defaults,
  loadMetadata,
  loadProjectTemplates,
  options,
  projectTemplates,
  templates} = useDevManagementReferenceData();

const loading = ref(true);
const initialLoadComplete = ref(false);
const offlineMode = ref(false);
const savingTypes = ref(new Set());
const rowErrors = ref({});
const draggedStage = ref(null);
const stageDropTarget = ref(null);
const orderAnnouncement = ref("");
const pendingConfirmation = ref(null);

const syncTarget = ref(null);
const syncDialogRef = ref(null);
let syncTrigger = null;

function openSync(templateType, event) {
  if (!canManageTemplates.value || isRowSaving(templateType)) return;
  syncTrigger = event?.currentTarget;
  syncTarget.value = projectTemplates[templateType];
}

function closeSync({ restoreFocus = true } = {}) {
  const trigger = syncTrigger;
  const templateKey = syncTarget.value?.key;
  syncTarget.value = null;
  syncTrigger = null;
  if (restoreFocus) nextTick(() => {
    const currentTrigger = trigger?.isConnected && !trigger.disabled ? trigger
      : [...document.querySelectorAll('[data-ai-action="template.sync.open"]')].find((element) => (
        element.dataset.templateKey === String(templateKey) && !element.disabled
      ));
    if (currentTrigger) currentTrigger.focus();
    else focusTemplateEditButton(templateKey);
  });
}

function templateSynced(saved, outcome) {
  publishProjectChange(saved);
  notify(`项目已${outcome === "partial" ? "部分" : "完整"}同步：${saved.name}`);
}

function templateBatchCompleted({ syncedCount, unchangedCount }) {
  notify(`同步完成：完整同步 ${syncedCount} 个，无需同步 ${unchangedCount} 个。`);
}

const selectedNode = ref(null);
const nodeDraft = ref(null);
const nodeDraftSnapshot = ref("");
const nodeEditorError = ref("");
const nodeExitConfirmOpen = ref(false);
const draggedDetailLine = ref(null);
const detailLineDropTarget = ref(null);
let nodeTrigger = null;
let pendingNodeLeaveAction = null;

const newTypeOpen = ref(false);
const newTypeName = ref("");
const newTypeDescription = ref("");
const newTypeSnapshot = ref("");
const newTypeError = ref("");
const newTypeSaving = ref(false);
const newTypeExitConfirmOpen = ref(false);
const editingTemplateId = ref(null);
const editingTemplateType = ref("");
const editingTemplateKey = ref("");
let newTypeTrigger = null;
let pendingNewTypeLeaveAction = null;
let draftKeySequence = 0;
let initialLoadStarted = false;
let suppressedNodeClickKey = "";
let suppressedNodeClickTimer = null;

const canManageTemplates = computed(() => (
  hasAppCapability(props.session, APP_CAPABILITIES.TEMPLATE_MANAGE)
));
const initialLoading = computed(() => !initialLoadComplete.value);
const templateTypes = computed(() => orderedTemplateTypes(projectTemplates));
const lifecyclePeriods = computed(() => (
  options.lifecyclePeriodOptions.length
    ? options.lifecyclePeriodOptions
    : TEMPLATE_LIFECYCLE_PERIODS
));
const periodColumnWidths = computed(() => (
  templatePeriodColumnWidths(projectTemplates, templateTypes.value)
));
const matrixWidth = computed(() => (
  TEMPLATE_MATRIX_METRICS.workTypeWidth
  + lifecyclePeriods.value.reduce(
    (width, period) => width + (periodColumnWidths.value[period.value] || TEMPLATE_MATRIX_METRICS.periodMinWidth),
    0,
  )
));
const matrixMetricsStyle = {
  "--template-work-type-width": `${TEMPLATE_MATRIX_METRICS.workTypeWidth}px`,
  "--template-node-card-width": `${TEMPLATE_MATRIX_METRICS.nodeCardWidth}px`,
  "--template-node-card-min-height": `${TEMPLATE_MATRIX_METRICS.nodeCardMinHeight}px`,
  "--template-node-gap": `${TEMPLATE_MATRIX_METRICS.nodeGap}px`,
  "--template-period-cell-padding": `${TEMPLATE_MATRIX_METRICS.periodCellPadding}px`,
};

function nextDraftKey(prefix) {
  draftKeySequence += 1;
  return `draft-${prefix}-${Date.now().toString(36)}-${draftKeySequence}`;
}

function cloneValue(value) {
  return value == null ? value : JSON.parse(JSON.stringify(value));
}

function normalizeLine(item, kind) {
  const normalized = item && typeof item === "object" ? { ...item } : { name: String(item || "") };
  normalized.name = String(normalized.name || "");
  const keyField = kind === "task" ? "taskKey" : "outputKey";
  normalized[keyField] = String(normalized[keyField] || normalized._uiKey || nextDraftKey(kind));
  normalized._uiKey = String(
    normalized._uiKey
    || normalized.taskKey
    || normalized.outputKey
    || nextDraftKey(kind),
  );
  delete normalized.description;
  delete normalized.required;
  delete normalized.isFixed;
  delete normalized.isRequired;
  return normalized;
}

function normalizeStage(stage, index = 0) {
  const normalized = { ...(stage || {}) };
  normalized.stageKey = String(normalized.stageKey || nextDraftKey("stage"));
  normalized._uiKey = String(normalized._uiKey || normalized.stageKey);
  normalized.name = String(normalized.name || "");
  normalized.sequenceNo = Number(normalized.sequenceNo || index + 1);
  normalized.lifecyclePeriod = normalizeLifecyclePeriod(
    normalized.lifecyclePeriod,
    normalized.sequenceNo,
  );
  normalized.dueDays = Number(
    normalized.dueDays ?? normalized.estimatedDays ?? defaults.projectStage.estimatedDays ?? 0,
  );
  delete normalized.isActive;
  normalized.tasks = (Array.isArray(normalized.tasks) ? normalized.tasks : [])
    .map((item) => normalizeLine(item, "task"));
  normalized.outputs = (Array.isArray(normalized.outputs) ? normalized.outputs : [])
    .map((item) => normalizeLine(item, "output"));
  return normalized;
}

function normalizeTemplate(template) {
  if (!template || typeof template !== "object") return null;
  template.description = String(template.description || "");
  template.stages = normalizeTemplateStageOrder(
    (Array.isArray(template.stages) ? template.stages : []).map(normalizeStage),
  );
  return template;
}

function replaceSharedTemplate(saved) {
  const normalized = normalizeTemplate(saved);
  const nextTemplates = templates.value
    .filter((item) => Number(item.id) !== Number(normalized.id) && item.type !== normalized.type)
    .map(normalizeTemplate);
  nextTemplates.push(normalized);
  setProjectTemplates(nextTemplates);
}

function removeSharedTemplate(templateType) {
  setProjectTemplates(
    templates.value.filter((item) => item.type !== templateType).map(normalizeTemplate),
  );
}

function isRowSaving(templateType) {
  return savingTypes.value.has(templateType);
}

function setRowSaving(templateType, saving) {
  const next = new Set(savingTypes.value);
  if (saving) next.add(templateType);
  else next.delete(templateType);
  savingTypes.value = next;
}

function setRowError(templateType, message = "") {
  rowErrors.value = { ...rowErrors.value, [templateType]: message };
}

function periodLabel(period) {
  if (!period) return "周期待选择";
  return lifecyclePeriods.value.find((item) => item.value === period)?.label || period;
}

function periodStages(templateType, period) {
  return stagesForLifecyclePeriod(projectTemplates[templateType]?.stages || [], period);
}

function periodColumnWidth(period) {
  return periodColumnWidths.value[period] || TEMPLATE_MATRIX_METRICS.periodMinWidth;
}

function nodeCountText(stage) {
  return `${stage.tasks?.length || 0} 项任务 · ${stage.outputs?.length || 0} 项成果`;
}

function nodeSnapshotValue(stage) {
  if (!stage) return "";
  const copy = cloneValue(stage);
  delete copy._uiKey;
  copy.tasks?.forEach((item) => delete item._uiKey);
  copy.outputs?.forEach((item) => delete item._uiKey);
  return dialogDraftSnapshot(copy);
}

const nodeDirty = computed(() => Boolean(
  nodeDraft.value
  && nodeSnapshotValue(nodeDraft.value) !== nodeDraftSnapshot.value,
));
const nodeValid = computed(() => Boolean(
  nodeDraft.value?.name.trim()
  && lifecyclePeriods.value.some((period) => period.value === nodeDraft.value?.lifecyclePeriod)
  && Number.isFinite(Number(nodeDraft.value?.dueDays))
  && Number(nodeDraft.value?.dueDays) >= 0
  && nodeDraft.value.tasks.every((item) => item.name.trim())
  && nodeDraft.value.outputs.every((item) => item.name.trim()),
));
const newTypeDirty = computed(() => newTypeOpen.value && dialogDraftSnapshot({
  name: newTypeName.value,
  description: newTypeDescription.value,
}) !== newTypeSnapshot.value);
const newTypeValid = computed(() => Boolean(newTypeName.value.trim()));
const editingType = computed(() => Boolean(editingTemplateId.value));
const templateFormTitle = computed(() => editingType.value ? "修改项目模板" : "新增项目模板");
const templateFormSubmitLabel = computed(() => editingType.value ? "保存修改" : "创建模板");
const templateFormBusyLabel = computed(() => editingType.value ? "保存中" : "创建中");
const nodeDialogTitle = computed(() => {
  if (selectedNode.value?.isNew) return "新增工作节点";
  return canManageTemplates.value ? "修改工作节点" : "查看工作节点";
});
const nodeDialogContext = computed(() => {
  if (!selectedNode.value || !nodeDraft.value) return "";
  return `${templateTypeLabel(selectedNode.value.templateType)} · ${periodLabel(nodeDraft.value.lifecyclePeriod)}`;
});
const nodeDialogSuspended = computed(() => (
  nodeExitConfirmOpen.value || Boolean(pendingConfirmation.value)
));

async function persistTemplateStages(templateType, nextStages, successMessage = "") {
  if (!canManageTemplates.value || isRowSaving(templateType)) return null;
  const current = projectTemplates[templateType];
  if (!current?.id) return null;
  const previous = current;
  const optimistic = normalizeTemplate({
    ...cloneValue(current),
    stages: normalizeTemplateStageOrder(nextStages.map(normalizeStage)),
  });
  projectTemplates[templateType] = optimistic;
  setRowSaving(templateType, true);
  setRowError(templateType);
  try {
    const saved = await updateTemplate(current.id, optimistic);
    replaceSharedTemplate(saved);
    if (successMessage) notify(successMessage);
    return normalizeTemplate(saved);
  } catch (error) {
    projectTemplates[templateType] = previous;
    const message = toErrorMessage(error, "项目模板保存失败");
    setRowError(templateType, message);
    notify(message);
    return null;
  } finally {
    setRowSaving(templateType, false);
  }
}

function clearStageDrag() {
  draggedStage.value = null;
  stageDropTarget.value = null;
}

function stageIdentity(templateType, stageKey) {
  return `${templateType}:${stageKey}`;
}

function finishStageDrag(templateType, stage) {
  suppressedNodeClickKey = stageIdentity(templateType, stage.stageKey);
  if (suppressedNodeClickTimer) window.clearTimeout(suppressedNodeClickTimer);
  suppressedNodeClickTimer = window.setTimeout(() => {
    suppressedNodeClickKey = "";
    suppressedNodeClickTimer = null;
  }, 300);
  clearStageDrag();
}

function stageDragAllowed(templateType) {
  if (!canManageTemplates.value || isRowSaving(templateType)) return false;
  if (!nodeDirty.value) return true;
  nodeExitConfirmOpen.value = true;
  return false;
}

function startStageDrag(templateType, stage, event) {
  if (!stageDragAllowed(templateType)) {
    event.preventDefault();
    return;
  }
  draggedStage.value = { templateType, stageKey: stage.stageKey, name: stage.name };
  stageDropTarget.value = null;
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", `${templateType}:${stage.stageKey}`);
  }
}

function dragOverCell(templateType, period, event) {
  if (draggedStage.value?.templateType !== templateType || isRowSaving(templateType)) return;
  event.preventDefault();
  if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
  stageDropTarget.value = { templateType, period, stageKey: "", placement: "after" };
}

function dragOverStage(templateType, stage, event) {
  if (draggedStage.value?.templateType !== templateType || isRowSaving(templateType)) return;
  event.preventDefault();
  event.stopPropagation();
  if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
  const bounds = event.currentTarget.getBoundingClientRect();
  stageDropTarget.value = {
    templateType,
    period: stage.lifecyclePeriod,
    stageKey: stage.stageKey,
    placement: event.clientX < bounds.left + bounds.width / 2 ? "before" : "after",
  };
}

function isDropTarget(templateType, period, stageKey = "", placement = "") {
  const target = stageDropTarget.value;
  return target?.templateType === templateType
    && target.period === period
    && String(target.stageKey || "") === String(stageKey || "")
    && (!placement || target.placement === placement);
}

async function commitStageMove(templateType, period, targetKey = "", placement = "after") {
  const dragged = draggedStage.value;
  if (!dragged || dragged.templateType !== templateType) {
    clearStageDrag();
    return false;
  }
  const nextStages = moveTemplateStage(
    projectTemplates[templateType]?.stages || [],
    dragged.stageKey,
    period,
    targetKey,
    placement,
  );
  const moved = nextStages.find((stage) => stage.stageKey === dragged.stageKey);
  clearStageDrag();
  const saved = await persistTemplateStages(templateType, nextStages);
  if (saved && moved) {
    const savedStage = saved.stages.find((stage) => stage.stageKey === moved.stageKey);
    const savedPeriod = savedStage?.lifecyclePeriod || period;
    const position = periodStages(templateType, savedPeriod)
      .findIndex((item) => item.stageKey === moved.stageKey) + 1;
    orderAnnouncement.value = `已将节点“${moved.name || "未命名节点"}”移动到${periodLabel(savedPeriod)}第 ${position} 项`;
  }
  return Boolean(saved);
}

function dropOnCell(templateType, period, event) {
  event.preventDefault();
  void commitStageMove(templateType, period);
}

function dropOnStage(templateType, stage, event) {
  event.preventDefault();
  event.stopPropagation();
  const target = stageDropTarget.value;
  void commitStageMove(
    templateType,
    stage.lifecyclePeriod,
    stage.stageKey,
    target?.placement || "after",
  );
}

function moveControlDisabled(templateType, stage, direction) {
  if (!canManageTemplates.value || isRowSaving(templateType)) return true;
  const periods = TEMPLATE_LIFECYCLE_PERIODS.map((item) => item.value);
  const periodIndex = periods.indexOf(stage.lifecyclePeriod);
  const siblings = periodStages(templateType, stage.lifecyclePeriod);
  const siblingIndex = siblings.findIndex((item) => item.stageKey === stage.stageKey);
  if (direction === "period-previous") return periodIndex <= 0;
  if (direction === "period-next") return periodIndex >= periods.length - 1;
  if (direction === "position-previous") return siblingIndex <= 0;
  if (direction === "position-next") return siblingIndex < 0 || siblingIndex >= siblings.length - 1;
  return true;
}

function requestStageMove(templateType, stage, direction, { restoreFocus = false } = {}) {
  const action = () => void moveStageByControl(templateType, stage, direction, { restoreFocus });
  if (nodeDirty.value) {
    pendingNodeLeaveAction = action;
    nodeExitConfirmOpen.value = true;
    return;
  }
  action();
}

function focusNodeCard(templateType, stageKey) {
  nextTick(() => {
    const target = [...document.querySelectorAll("[data-template-node-card]")].find((element) => (
      element.dataset.templateType === templateType
      && element.dataset.stageKey === String(stageKey)
    ));
    target?.focus?.();
  });
}

async function moveStageByControl(templateType, stage, direction, { restoreFocus = false } = {}) {
  if (moveControlDisabled(templateType, stage, direction)) return;
  const periods = TEMPLATE_LIFECYCLE_PERIODS.map((item) => item.value);
  let targetPeriod = stage.lifecyclePeriod;
  let targetKey = "";
  let placement = "after";
  if (direction === "period-previous" || direction === "period-next") {
    const delta = direction === "period-previous" ? -1 : 1;
    targetPeriod = periods[periods.indexOf(stage.lifecyclePeriod) + delta];
  } else if (direction === "position-previous" || direction === "position-next") {
    const siblings = periodStages(templateType, stage.lifecyclePeriod);
    const index = siblings.findIndex((item) => item.stageKey === stage.stageKey);
    const target = siblings[index + (direction === "position-previous" ? -1 : 1)];
    targetKey = target.stageKey;
    placement = direction === "position-previous" ? "before" : "after";
  } else return;
  draggedStage.value = { templateType, stageKey: stage.stageKey, name: stage.name };
  const moved = await commitStageMove(templateType, targetPeriod, targetKey, placement);
  if (moved && restoreFocus) focusNodeCard(templateType, stage.stageKey);
}

function handleNodeCardKeydown(templateType, stage, event) {
  if (!canManageTemplates.value || isRowSaving(templateType)) return;
  if (event.altKey || event.shiftKey || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault();
  const moveAcrossPeriods = event.ctrlKey || event.metaKey;
  const direction = moveAcrossPeriods
    ? (event.key === "ArrowLeft" ? "period-previous" : "period-next")
    : (event.key === "ArrowLeft" ? "position-previous" : "position-next");
  requestStageMove(templateType, stage, direction, { restoreFocus: true });
}

function openNodeEditor(templateType, stage, trigger) {
  selectedNode.value = { templateType, stageKey: stage.stageKey, isNew: false };
  nodeDraft.value = normalizeStage(cloneValue(stage));
  nodeDraftSnapshot.value = nodeSnapshotValue(nodeDraft.value);
  nodeEditorError.value = "";
  nodeTrigger = trigger || null;
}

function requestOpenNode(templateType, stage, event) {
  const nodeKey = stageIdentity(templateType, stage.stageKey);
  if (suppressedNodeClickKey === nodeKey) {
    suppressedNodeClickKey = "";
    event?.preventDefault?.();
    return;
  }
  const trigger = event?.currentTarget || null;
  const action = () => openNodeEditor(templateType, stage, trigger);
  if (nodeDirty.value) {
    pendingNodeLeaveAction = action;
    nodeExitConfirmOpen.value = true;
    return;
  }
  action();
}

function addNode(templateType, event) {
  if (!canManageTemplates.value || isRowSaving(templateType)) return;
  const trigger = event?.currentTarget || null;
  const action = () => {
    const stage = normalizeStage({
      stageKey: nextDraftKey("stage"),
      name: "",
      lifecyclePeriod: "",
      dueDays: defaults.projectStage.estimatedDays ?? 14,
      tasks: [{ name: "" }],
      outputs: [],
    });
    stage.lifecyclePeriod = "";
    selectedNode.value = { templateType, stageKey: stage.stageKey, isNew: true };
    nodeDraft.value = stage;
    nodeDraftSnapshot.value = "";
    nodeEditorError.value = "";
    nodeTrigger = trigger;
  };
  if (nodeDirty.value) {
    pendingNodeLeaveAction = action;
    nodeExitConfirmOpen.value = true;
  } else action();
}

function closeNodeEditor({ restoreFocus = true } = {}) {
  const trigger = nodeTrigger;
  clearDraftLineDrag();
  selectedNode.value = null;
  nodeDraft.value = null;
  nodeDraftSnapshot.value = "";
  nodeEditorError.value = "";
  nodeExitConfirmOpen.value = false;
  pendingNodeLeaveAction = null;
  nodeTrigger = null;
  if (restoreFocus && trigger?.isConnected) nextTick(() => trigger.focus?.());
}

function focusNodeFallback(templateType) {
  nextTick(() => {
    const target = [...document.querySelectorAll("[data-template-add-node]")].find((element) => (
      element.dataset.templateType === templateType
      && !element.disabled
    ));
    target?.focus?.();
  });
}

function requestCloseNodeEditor() {
  if (!nodeDraft.value) return;
  if (nodeDirty.value) {
    pendingNodeLeaveAction = () => closeNodeEditor();
    nodeExitConfirmOpen.value = true;
    return;
  }
  closeNodeEditor();
}

function addDraftLine(kind) {
  if (!canManageTemplates.value || !nodeDraft.value) return;
  nodeDraft.value[kind].push(normalizeLine({
    name: "",
  }, kind === "tasks" ? "task" : "output"));
}

function clearDraftLineDrag() {
  draggedDetailLine.value = null;
  detailLineDropTarget.value = null;
}

function draftLineDragAllowed() {
  return Boolean(
    canManageTemplates.value
    && nodeDraft.value
    && selectedNode.value
    && !isRowSaving(selectedNode.value.templateType),
  );
}

function startDraftLineDrag(kind, line, event) {
  if (!draftLineDragAllowed() || !line?._uiKey) {
    event.preventDefault();
    return;
  }
  draggedDetailLine.value = { kind, key: String(line._uiKey) };
  detailLineDropTarget.value = null;
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", `${kind}:${line._uiKey}`);
  }
}

function dragOverDraftLine(kind, line, event) {
  const dragged = draggedDetailLine.value;
  if (!dragged || dragged.kind !== kind || dragged.key === String(line?._uiKey || "") || !draftLineDragAllowed()) return;
  event.preventDefault();
  event.stopPropagation();
  if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
  const bounds = event.currentTarget.getBoundingClientRect();
  detailLineDropTarget.value = {
    kind,
    key: String(line._uiKey),
    placement: event.clientY < bounds.top + bounds.height / 2 ? "before" : "after",
  };
}

function isDraftLineDropTarget(kind, lineKey, placement = "") {
  const target = detailLineDropTarget.value;
  return target?.kind === kind
    && target.key === String(lineKey)
    && (!placement || target.placement === placement);
}

function dropDraftLine(kind, line, event) {
  const dragged = draggedDetailLine.value;
  if (!dragged || dragged.kind !== kind || !draftLineDragAllowed()) return;
  event.preventDefault();
  event.stopPropagation();
  const placement = detailLineDropTarget.value?.kind === kind
    && detailLineDropTarget.value?.key === String(line?._uiKey || "")
    ? detailLineDropTarget.value.placement
    : "after";
  nodeDraft.value[kind] = reorderTemplateLine(
    nodeDraft.value[kind],
    dragged.key,
    line?._uiKey,
    placement,
  );
  clearDraftLineDrag();
}

function finishDraftLineDrag() {
  clearDraftLineDrag();
}

function focusDraftLineHandle(kind, lineKey) {
  nextTick(() => {
    const target = [...document.querySelectorAll("[data-template-line-handle]")].find((element) => (
      element.dataset.templateLineKind === kind
      && element.dataset.templateLineKey === String(lineKey)
    ));
    target?.focus?.();
  });
}

function handleDraftLineKeydown(kind, line, event) {
  if (!line || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  if (!["ArrowUp", "ArrowDown"].includes(event.key)) return;
  event.preventDefault();
  const lines = nodeDraft.value?.[kind] || [];
  const index = lines.findIndex((item) => item._uiKey === line._uiKey);
  const moved = moveDraftLine(kind, index, event.key === "ArrowUp" ? -1 : 1);
  if (moved) focusDraftLineHandle(kind, line._uiKey);
}

function removeDraftLine(kind, index) {
  if (!canManageTemplates.value || !nodeDraft.value) return;

  nodeDraft.value[kind].splice(index, 1);
}

function moveDraftLine(kind, index, direction) {
  if (!canManageTemplates.value || !nodeDraft.value) return false;
  const lines = nodeDraft.value[kind];
  const targetIndex = index + direction;
  if (targetIndex < 0 || targetIndex >= lines.length) return false;
  const [line] = lines.splice(index, 1);
  lines.splice(targetIndex, 0, line);
  return true;
}

async function saveNode({ afterSave = null } = {}) {
  if (!canManageTemplates.value || !selectedNode.value || !nodeDraft.value) return false;
  if (!nodeValid.value) {
    nodeEditorError.value = "请选择生命周期周期，并填写节点名称、预计天数和所有任务、成果名称。";
    return false;
  }
  const { templateType, stageKey, isNew } = selectedNode.value;
  const template = projectTemplates[templateType];
  if (!template) return false;
  const draft = normalizeStage(cloneValue(nodeDraft.value));
  const nextStages = isNew
    ? [...template.stages, draft]
    : template.stages.map((stage) => stage.stageKey === stageKey ? draft : stage);
  nodeEditorError.value = "";
  const saved = await persistTemplateStages(templateType, nextStages, isNew ? "节点已新增" : "节点修改已保存");
  if (!saved) {
    nodeEditorError.value = rowErrors.value[templateType] || "节点保存失败，请重试。";
    return false;
  }
  closeNodeEditor({ restoreFocus: !afterSave });
  if (typeof afterSave === "function") afterSave();
  return true;
}

function continueNodeEditing() {
  nodeExitConfirmOpen.value = false;
  pendingNodeLeaveAction = null;
}

function discardNodeChanges() {
  const action = pendingNodeLeaveAction;
  closeNodeEditor({ restoreFocus: !action });
  if (typeof action === "function") action();
}

async function saveNodeBeforeLeaving() {
  const action = pendingNodeLeaveAction;
  await saveNode({ afterSave: action });
}

function requestRemoveStage(templateType, stage, trigger = null) {
  if (!canManageTemplates.value || isRowSaving(templateType)) return;
  const action = () => {
    pendingConfirmation.value = {
      type: "remove-stage",
      templateType,
      stageKey: stage.stageKey,
      stageName: stage.name || "未命名节点",
      trigger,
    };
  };
  if (nodeDirty.value) {
    pendingNodeLeaveAction = action;
    nodeExitConfirmOpen.value = true;
  } else action();
}

function requestDeleteType(templateType, trigger = null) {
  if (!canManageTemplates.value || isRowSaving(templateType)) return;
  pendingConfirmation.value = {
    type: "delete-type",
    templateType,
    templateKey: projectTemplates[templateType]?.key || editingTemplateKey.value,
    trigger,
  };
}

const confirmationTitle = computed(() => (
  pendingConfirmation.value?.type === "remove-stage"
    ? "确认删除工作节点"
    : "确认删除项目模板"
));
const confirmationMessage = computed(() => {
  const action = pendingConfirmation.value;
  if (action?.type === "remove-stage") {
    return `确认删除节点“${action.stageName}”？该节点下的任务和成果也会一并删除。`;
  }
  if (action?.type === "delete-type") {
    const unsavedNotice = newTypeDirty.value ? " 当前未保存的名称和说明修改将被放弃。" : "";
    return `确认永久删除项目模板“${templateTypeLabel(action.templateType)}”及其全部节点、任务和成果定义？删除后无法恢复，已有项目的节点、任务和成果内容不受影响。${unsavedNotice}`;
  }
  return "";
});
const confirmationBusy = computed(() => Boolean(
  pendingConfirmation.value
  && isRowSaving(pendingConfirmation.value.templateType),
));

function cancelConfirmation() {
  if (confirmationBusy.value) return;
  const action = pendingConfirmation.value;
  const trigger = action?.trigger;
  pendingConfirmation.value = null;
  if (action?.type === "remove-stage") {
    if (selectedNode.value?.templateType === action.templateType && selectedNode.value?.stageKey === action.stageKey) {
      closeNodeEditor({ restoreFocus: false });
    }
    focusNodeFallback(action.templateType);
  } else if (trigger?.isConnected) {
    nextTick(() => trigger.focus?.());
  } else {
    nextTick(() => document.querySelector('[data-ai-action="template.type.create.open"]')?.focus?.());
  }
}

async function confirmPendingAction() {
  const action = pendingConfirmation.value;
  if (!action || confirmationBusy.value) return;
  if (action.type === "remove-stage") {
    const template = projectTemplates[action.templateType];
    if (!template) return;
    const saved = await persistTemplateStages(
      action.templateType,
      template.stages.filter((stage) => stage.stageKey !== action.stageKey),
      "节点已删除",
    );
    if (!saved) return;
    if (selectedNode.value?.templateType === action.templateType && selectedNode.value?.stageKey === action.stageKey) {
      closeNodeEditor({ restoreFocus: false });
    }
    pendingConfirmation.value = null;
    focusNodeFallback(action.templateType);
    return;
  }
  const template = projectTemplates[action.templateType];
  if (!template?.id) return;
  setRowSaving(action.templateType, true);
  setRowError(action.templateType);
  try {
    await deleteTemplate(template.id);
    removeSharedTemplate(action.templateType);
    if (selectedNode.value?.templateType === action.templateType) closeNodeEditor({ restoreFocus: false });
    if (editingTemplateId.value === template.id) closeNewType({ restoreFocus: false });
    pendingConfirmation.value = null;
    nextTick(() => document.querySelector('[data-ai-action="template.type.create.open"]')?.focus?.());
    notify("项目模板已删除");
  } catch (error) {
    const message = toErrorMessage(error, "项目模板删除失败");
    setRowError(action.templateType, message);
    if (editingTemplateId.value === template.id) newTypeError.value = message;
    pendingConfirmation.value = null;
    if (action.trigger?.isConnected) nextTick(() => action.trigger.focus?.());
    notify(message);
  } finally {
    setRowSaving(action.templateType, false);
  }
}

function openNewType(event) {
  editingTemplateId.value = null;
  editingTemplateType.value = "";
  editingTemplateKey.value = "";
  newTypeName.value = "";
  newTypeDescription.value = "";
  newTypeSnapshot.value = dialogDraftSnapshot({ name: "", description: "" });
  newTypeError.value = "";
  newTypeTrigger = event?.currentTarget || document.activeElement;
  newTypeOpen.value = true;
}

function openEditType(templateType, event) {
  if (!canManageTemplates.value || isRowSaving(templateType)) return;
  const template = projectTemplates[templateType];
  if (!template?.id) return;
  editingTemplateId.value = template.id;
  editingTemplateType.value = templateType;
  editingTemplateKey.value = template.key || template.templateKey || String(template.id);
  newTypeName.value = template.type || templateType;
  newTypeDescription.value = template.description || "";
  newTypeSnapshot.value = dialogDraftSnapshot({
    name: newTypeName.value,
    description: newTypeDescription.value,
  });
  newTypeError.value = "";
  newTypeTrigger = event?.currentTarget || document.activeElement;
  newTypeOpen.value = true;
}

function focusTemplateEditButton(templateKey, preferredTarget = null) {
  if (!templateKey) return;
  nextTick(() => {
    if (preferredTarget?.isConnected && !preferredTarget.disabled) {
      preferredTarget.focus?.();
      return;
    }
    const target = [...document.querySelectorAll("[data-template-edit]")].find((element) => (
      element.dataset.templateKey === String(templateKey) && !element.disabled
    ));
    target?.focus?.();
  });
}

function closeNewType({ restoreFocus = true } = {}) {
  const trigger = newTypeTrigger;
  const templateKey = editingTemplateKey.value;
  const leaveAction = pendingNewTypeLeaveAction;
  newTypeOpen.value = false;
  newTypeExitConfirmOpen.value = false;
  newTypeName.value = "";
  newTypeDescription.value = "";
  newTypeSnapshot.value = "";
  newTypeError.value = "";
  editingTemplateId.value = null;
  editingTemplateType.value = "";
  editingTemplateKey.value = "";
  newTypeTrigger = null;
  pendingNewTypeLeaveAction = null;
  if (restoreFocus && !leaveAction && templateKey) focusTemplateEditButton(templateKey, trigger);
  else if (restoreFocus && !leaveAction && trigger?.isConnected) nextTick(() => trigger.focus?.());
  if (typeof leaveAction === "function") leaveAction();
}

function requestCloseNewType() {
  if (newTypeSaving.value || newTypeExitConfirmOpen.value) return;
  if (newTypeDirty.value) newTypeExitConfirmOpen.value = true;
  else closeNewType();
}

function continueNewTypeEditing() {
  newTypeExitConfirmOpen.value = false;
  pendingNewTypeLeaveAction = null;
}

function templateNameExists(name) {
  return Object.values(projectTemplates).some((template) => (
    Number(template?.id) !== Number(editingTemplateId.value)
    && String(template?.type || "") === name
  ));
}

async function saveType() {
  if (!canManageTemplates.value || newTypeSaving.value) return false;
  const name = newTypeName.value.trim();
  if (!name) {
    newTypeError.value = "请填写模板名称。";
    return false;
  }
  if (templateNameExists(name)) {
    newTypeError.value = "该项目模板已经存在。";
    return false;
  }
  const originalType = editingTemplateType.value;
  const current = editingType.value ? projectTemplates[originalType] : null;
  if (editingType.value && (!current?.id || Number(current.id) !== Number(editingTemplateId.value))) {
    newTypeError.value = "该项目模板已发生变化，请关闭弹窗后重试。";
    return false;
  }
  newTypeSaving.value = true;
  if (originalType) setRowSaving(originalType, true);
  newTypeError.value = "";
  try {
    const description = newTypeDescription.value.trim();
    const saved = editingType.value
      ? await updateTemplateMetadata(current.id, { projectType: name, description })
      : await createTemplate({ type: name, description, stages: [] });
    const wasEditing = editingType.value;
    replaceSharedTemplate(saved);
    closeNewType();
    notify(wasEditing ? "项目模板信息已保存" : "项目模板已新增");
    return true;
  } catch (error) {
    newTypeError.value = toErrorMessage(error, editingType.value ? "项目模板修改失败" : "项目模板创建失败");
    if (originalType) setRowError(originalType, newTypeError.value);
    notify(newTypeError.value);
    return false;
  } finally {
    newTypeSaving.value = false;
    if (originalType) setRowSaving(originalType, false);
  }
}

async function saveTypeFromExit() {
  newTypeExitConfirmOpen.value = false;
  await saveType();
}

function requestLeave(action) {
  if (syncDialogRef.value?.hasPendingChanges?.()) {
    return syncDialogRef.value.requestLeave(action);
  }
  if (nodeDirty.value) {
    pendingNodeLeaveAction = action;
    nodeExitConfirmOpen.value = true;
    return true;
  }
  if (newTypeDirty.value) {
    pendingNewTypeLeaveAction = action;
    newTypeExitConfirmOpen.value = true;
    return true;
  }
  return false;
}

async function loadData() {
  clearStageDrag();
  loading.value = true;
  try {
    await Promise.all([loadMetadata(), loadProjectTemplates()]);
    Object.values(projectTemplates).forEach(normalizeTemplate);
    offlineMode.value = false;
  } catch (error) {
    offlineMode.value = true;
    notify(`模板数据加载失败：${toErrorMessage(error)}`);
  } finally {
    loading.value = false;
    initialLoadComplete.value = true;
  }
}

watch(() => props.active, (active) => {
  if (!active) {
    if (syncTarget.value && !syncDialogRef.value?.hasPendingChanges?.()) closeSync({ restoreFocus: false });
    return;
  }
  if (initialLoadStarted) return;
  initialLoadStarted = true;
  void loadData();
}, { immediate: true });

watch(canManageTemplates, (allowed) => {
  if (allowed) return;
  clearStageDrag();
  if (nodeDraft.value) closeNodeEditor({ restoreFocus: false });
  if (newTypeOpen.value) closeNewType({ restoreFocus: false });
});

defineExpose({
  hasPendingChanges: () => (
    nodeDirty.value
    || Boolean(syncDialogRef.value?.hasPendingChanges?.())
    || newTypeDirty.value
  ),
  requestLeave,
});
onBeforeUnmount(() => {

  if (suppressedNodeClickTimer) window.clearTimeout(suppressedNodeClickTimer);
  suppressedNodeClickTimer = null;
  suppressedNodeClickKey = "";
  clearStageDrag();
  clearDraftLineDrag();
});
</script>

<template>
  <div class="pd-template-workspace" :style="matrixMetricsStyle" :aria-busy="loading">
    <span v-if="loading && initialLoadComplete" class="sr-only" role="status" aria-live="polite">项目模板更新中</span>
    <span class="sr-only" role="status" aria-live="polite">{{ orderAnnouncement }}</span>

    <div v-if="offlineMode && !loading" class="pd-api-state offline" role="alert">
      <span>项目模板暂时无法读取。</span>
      <button type="button" class="pd-text-button" @click="loadData">重试</button>
    </div>

    <header class="pd-template-page-head">
      <div>
        <h2>项目模板</h2>
        <p>按生命周期周期维护各项目模板的节点、任务和成果</p>
      </div>
      <div v-if="!initialLoading" class="pd-template-page-actions">
        <button
          v-if="canManageTemplates"
          type="button"
          class="pd-primary-button"
          aria-haspopup="dialog"
          data-ai-action="template.type.create.open"
          @click="openNewType"
        >
          <Plus :size="15" aria-hidden="true" />
          新增项目模板
        </button>
      </div>
    </header>

    <DevManagementLoadingState :active="initialLoading" label="正在加载项目模板..." />

    <main v-if="!initialLoading" class="pd-template-content">
      <div v-if="templateTypes.length" class="pd-template-matrix-scroll" tabindex="0" aria-label="项目模板五周期矩阵，可横向和纵向滚动">
        <table
          class="pd-template-matrix"
          :style="{ width: `${matrixWidth}px`, minWidth: `${matrixWidth}px` }"
        >
          <caption class="sr-only">项目生命周期阶段与项目模板节点矩阵</caption>
          <colgroup>
            <col class="pd-template-work-type-column" />
            <col
              v-for="period in lifecyclePeriods"
              :key="`column:${period.value}`"
              :style="{ width: `${periodColumnWidth(period.value)}px` }"
            />
          </colgroup>
          <thead>
            <tr>
              <th scope="col" class="pd-template-work-type-heading">项目模板</th>
              <th v-for="period in lifecyclePeriods" :key="period.value" scope="col">
                <span>{{ period.label }}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="templateType in templateTypes" :key="templateType">
              <th scope="row" class="pd-template-work-type-cell">
                <div class="pd-template-work-type-title">
                  <strong>{{ templateTypeLabel(templateType) }}</strong>
                  <div class="pd-template-work-type-title-meta">
                    <span>{{ projectTemplates[templateType]?.stages?.length || 0 }} 个节点</span>
                    <span v-if="isRowSaving(templateType)" role="status">保存中</span>
                  </div>
                </div>
                <p v-if="rowErrors[templateType]" class="pd-inline-error" role="alert">{{ rowErrors[templateType] }}</p>
                <div v-if="canManageTemplates" class="pd-template-row-actions">
                  <button
                    type="button"
                    class="pd-template-row-action"
                    aria-haspopup="dialog"
                    data-template-edit
                    data-ai-action="template.metadata.edit.open"
                    :data-template-key="projectTemplates[templateType]?.key"
                    :disabled="isRowSaving(templateType)"
                    :aria-label="`修改项目模板：${templateTypeLabel(templateType)}`"
                    @click="openEditType(templateType, $event)"
                  >
                    <Pencil :size="13" aria-hidden="true" />
                    修改模板
                  </button>
                  <button

                    type="button"
                    class="pd-template-row-action"
                    aria-haspopup="dialog"
                    :aria-label="`同步项目模板：${templateTypeLabel(templateType)}`"
                    :disabled="isRowSaving(templateType)"
                    data-ai-action="template.sync.open"
                    :data-template-key="projectTemplates[templateType]?.key"
                    @click="openSync(templateType, $event)"
                  >
                    <RefreshCw :size="13" aria-hidden="true" />
                    同步模板
                  </button>
                  <button
                    type="button"
                    class="pd-template-row-action"
                    aria-haspopup="dialog"
                    data-template-add-node
                    :data-template-type="templateType"
                    :disabled="isRowSaving(templateType)"
                    :aria-label="`在${templateTypeLabel(templateType)}新增节点`"
                    @click="addNode(templateType, $event)"
                  >
                    <Plus :size="13" aria-hidden="true" />
                    新增节点
                  </button>
                </div>
              </th>

              <td
                v-for="period in lifecyclePeriods"
                :key="`${templateType}:${period.value}`"
                :class="{ 'is-drop-target': isDropTarget(templateType, period.value) }"
                @dragover="dragOverCell(templateType, period.value, $event)"
                @drop="dropOnCell(templateType, period.value, $event)"
              >
                <div class="pd-template-period-cell">
                  <div class="pd-template-node-track">
                    <div
                      v-for="stage in periodStages(templateType, period.value)"
                      :key="stage.stageKey"
                      class="pd-template-node-shell"
                      :class="{
                        'is-selected': selectedNode?.templateType === templateType && selectedNode?.stageKey === stage.stageKey,
                        'is-dragging': draggedStage?.templateType === templateType && draggedStage?.stageKey === stage.stageKey,
                        'is-drop-before': isDropTarget(templateType, period.value, stage.stageKey, 'before'),
                        'is-drop-after': isDropTarget(templateType, period.value, stage.stageKey, 'after'),
                      }"
                      :data-stage-key="stage.stageKey"
                      @dragover="dragOverStage(templateType, stage, $event)"
                      @drop="dropOnStage(templateType, stage, $event)"
                    >
                      <button
                        type="button"
                        class="pd-template-node-card"
                        :class="{ 'is-draggable': canManageTemplates && !isRowSaving(templateType) }"
                        :draggable="canManageTemplates && !isRowSaving(templateType)"
                        aria-haspopup="dialog"
                        :aria-keyshortcuts="canManageTemplates ? 'ArrowLeft ArrowRight Control+ArrowLeft Control+ArrowRight Meta+ArrowLeft Meta+ArrowRight' : undefined"
                        :aria-pressed="selectedNode?.templateType === templateType && selectedNode?.stageKey === stage.stageKey"
                        :aria-label="`查看${templateTypeLabel(templateType)}${period.label}节点：${stage.name || '未命名节点'}`"
                        data-template-node-card
                        :data-template-type="templateType"
                        :data-stage-key="stage.stageKey"
                        @dragstart.stop="startStageDrag(templateType, stage, $event)"
                        @dragend="finishStageDrag(templateType, stage)"
                        @keydown="handleNodeCardKeydown(templateType, stage, $event)"
                        @click="requestOpenNode(templateType, stage, $event)"
                      >
                        <span class="pd-template-node-number">{{ String(stage.sequenceNo).padStart(2, "0") }}</span>
                        <strong>{{ stage.name || "未命名节点" }}</strong>
                        <span>{{ stage.dueDays }} 天</span>
                        <small>{{ nodeCountText(stage) }}</small>
                      </button>
                    </div>
                    <span v-if="!canManageTemplates && !periodStages(templateType, period.value).length" class="pd-template-empty-cell">暂无节点</span>
                  </div>

                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-else class="pd-empty-block">
        <span>暂无项目模板数据</span>
        <button v-if="canManageTemplates" type="button" class="pd-primary-button" aria-haspopup="dialog" data-ai-action="template.type.create.open" @click="openNewType"><Plus :size="14" aria-hidden="true" />新增项目模板</button>
      </div>
    </main>
  </div>

  <ProjectTemplateSyncDialog
    ref="syncDialogRef"
    :open="Boolean(syncTarget)"
    :template-id="syncTarget?.id"
    :can-manage="canManageTemplates"
    @close="closeSync"
    @synced="templateSynced"
    @batch-complete="templateBatchCompleted"
    @saving-change="setRowSaving(syncTarget?.type || $event.templateType, $event.saving)"
  />

  <CustomProductFormDialog
    :open="Boolean(nodeDraft && selectedNode)"
    :title="nodeDialogTitle"
    context-label="所属模板与周期"
    :context="nodeDialogContext"
    :saving="selectedNode ? isRowSaving(selectedNode.templateType) : false"
    :suspended="nodeDialogSuspended"
    :error="nodeEditorError"
    :cancel-label="canManageTemplates ? '取消' : '关闭'"
    :show-submit="canManageTemplates"
    submit-label="保存"
    busy-label="保存中"
    :submit-disabled="!nodeValid"
    action="save"
    action-id="template.node.save"
    initial-focus-selector="[name='templateNodeName']"
    width="1080px"
    @close="requestCloseNodeEditor"
    @submit="saveNode()"
  >
    <div v-if="nodeDraft && selectedNode" class="pd-template-node-form" data-custom-product-form>
      <p v-if="!canManageTemplates" class="pd-template-readonly-note" role="note">当前账号仅可查看项目模板。</p>

      <fieldset class="custom-product-form-section pd-template-node-fields" :disabled="!canManageTemplates || isRowSaving(selectedNode.templateType)">
        <legend class="sr-only">节点信息</legend>
        <header class="custom-product-form-section-head"><h3>节点信息</h3></header>
        <div class="pd-template-node-field-grid">
          <label>
            <span>节点名称 <em>*</em></span>
            <input v-model="nodeDraft.name" name="templateNodeName" type="text" maxlength="128" required />
          </label>
          <div class="pd-template-period-field">
            <span>生命周期周期 <em>*</em></span>
            <ProductFilterSelect
              v-model="nodeDraft.lifecyclePeriod"
              :options="lifecyclePeriods"
              :searchable="false"
              :clearable="false"
              clear-value=""
              placeholder="请选择生命周期周期"
              aria-label="选择生命周期周期（必填）"
              :disabled="!canManageTemplates || isRowSaving(selectedNode.templateType)"
              control-height="38px"
              menu-width="240px"
              teleport-menu
            />
          </div>
          <label>
            <span>预计天数 <em>*</em></span>
            <span class="pd-template-days-control">
              <input v-model.number="nodeDraft.dueDays" name="templateNodeDueDays" type="number" min="0" step="1" required />
              <small>天</small>
            </span>
          </label>
        </div>
      </fieldset>

      <div class="pd-template-node-lists">
        <section class="custom-product-form-section" aria-labelledby="template-task-list-title">
          <div class="pd-template-list-head">
            <div>
              <h3 id="template-task-list-title">任务</h3>
              <span>{{ nodeDraft.tasks.length }} 项</span>
            </div>
            <button v-if="canManageTemplates" type="button" :disabled="isRowSaving(selectedNode.templateType)" @click="addDraftLine('tasks')"><Plus :size="14" aria-hidden="true" />新增任务</button>
          </div>
          <p v-if="!nodeDraft.tasks.length" class="pd-template-list-empty">当前节点未配置任务。</p>
          <ol class="pd-template-detail-list">
            <li
              v-for="(task, index) in nodeDraft.tasks"
              :key="task._uiKey"
              class="pd-template-detail-line"
              :class="{
                'is-dragging': draggedDetailLine?.kind === 'tasks' && draggedDetailLine?.key === task._uiKey,
                'is-drop-before': isDraftLineDropTarget('tasks', task._uiKey, 'before'),
                'is-drop-after': isDraftLineDropTarget('tasks', task._uiKey, 'after'),
              }"
              :aria-label="`任务：${task.name || index + 1}`"
              data-template-line-kind="tasks"
              @dragover="dragOverDraftLine('tasks', task, $event)"
              @drop="dropDraftLine('tasks', task, $event)"
            >
              <div class="pd-template-line-order">
                <span>{{ String(index + 1).padStart(2, "0") }}</span>
                <button
                  v-if="canManageTemplates"
                  type="button"
                  class="pd-template-line-drag-handle"
                  :draggable="canManageTemplates && !isRowSaving(selectedNode.templateType)"
                  :disabled="isRowSaving(selectedNode.templateType)"
                  :aria-grabbed="draggedDetailLine?.kind === 'tasks' && draggedDetailLine?.key === task._uiKey"
                  :aria-label="`调整任务顺序：${task.name || index + 1}，当前第 ${index + 1} 项`"
                  title="拖拽调整任务顺序；也可使用方向键"
                  aria-keyshortcuts="ArrowUp ArrowDown"
                  data-template-line-handle
                  data-template-line-kind="tasks"
                  :data-template-line-key="task._uiKey"
                  @dragstart.stop="startDraftLineDrag('tasks', task, $event)"
                  @dragend="finishDraftLineDrag"
                  @keydown="handleDraftLineKeydown('tasks', task, $event)"
                >
                  <GripVertical :size="15" aria-hidden="true" />
                </button>
              </div>
              <div class="pd-template-line-fields">
                <label>
                  <span>任务名称 <em>*</em></span>
                  <input v-model="task.name" :disabled="!canManageTemplates || isRowSaving(selectedNode.templateType)" type="text" maxlength="255" required />
                </label>
              </div>
              <button
                v-if="canManageTemplates"
                type="button"
                class="pd-icon-button pd-danger-icon-button"
                :disabled="isRowSaving(selectedNode.templateType)"
                :aria-label="`删除任务：${task.name || index + 1}`"
                title="删除任务"
                @click="removeDraftLine('tasks', index)"
              >
                <Trash2 :size="14" aria-hidden="true" />
              </button>
            </li>
          </ol>
        </section>

        <section class="custom-product-form-section" aria-labelledby="template-output-list-title">
          <div class="pd-template-list-head">
            <div>
              <h3 id="template-output-list-title">成果</h3>
              <span>{{ nodeDraft.outputs.length }} 项</span>
            </div>
            <button v-if="canManageTemplates" type="button" :disabled="isRowSaving(selectedNode.templateType)" @click="addDraftLine('outputs')"><Plus :size="14" aria-hidden="true" />新增成果</button>
          </div>
          <p v-if="!nodeDraft.outputs.length" class="pd-template-list-empty">当前节点未配置成果。</p>
          <ol v-else class="pd-template-detail-list">
            <li
              v-for="(output, index) in nodeDraft.outputs"
              :key="output._uiKey"
              class="pd-template-detail-line"
              :class="{
                'is-dragging': draggedDetailLine?.kind === 'outputs' && draggedDetailLine?.key === output._uiKey,
                'is-drop-before': isDraftLineDropTarget('outputs', output._uiKey, 'before'),
                'is-drop-after': isDraftLineDropTarget('outputs', output._uiKey, 'after'),
              }"
              :aria-label="`成果：${output.name || index + 1}`"
              data-template-line-kind="outputs"
              @dragover="dragOverDraftLine('outputs', output, $event)"
              @drop="dropDraftLine('outputs', output, $event)"
            >
              <div class="pd-template-line-order">
                <span>{{ String(index + 1).padStart(2, "0") }}</span>
                <button
                  v-if="canManageTemplates"
                  type="button"
                  class="pd-template-line-drag-handle"
                  :draggable="canManageTemplates && !isRowSaving(selectedNode.templateType)"
                  :disabled="isRowSaving(selectedNode.templateType)"
                  :aria-grabbed="draggedDetailLine?.kind === 'outputs' && draggedDetailLine?.key === output._uiKey"
                  :aria-label="`调整成果顺序：${output.name || index + 1}，当前第 ${index + 1} 项`"
                  title="拖拽调整成果顺序；也可使用方向键"
                  aria-keyshortcuts="ArrowUp ArrowDown"
                  data-template-line-handle
                  data-template-line-kind="outputs"
                  :data-template-line-key="output._uiKey"
                  @dragstart.stop="startDraftLineDrag('outputs', output, $event)"
                  @dragend="finishDraftLineDrag"
                  @keydown="handleDraftLineKeydown('outputs', output, $event)"
                >
                  <GripVertical :size="15" aria-hidden="true" />
                </button>
              </div>
              <div class="pd-template-line-fields">
                <label>
                  <span>成果名称 <em>*</em></span>
                  <input v-model="output.name" :disabled="!canManageTemplates || isRowSaving(selectedNode.templateType)" type="text" maxlength="255" required />
                </label>
              </div>
              <button v-if="canManageTemplates" type="button" class="pd-icon-button pd-danger-icon-button" :disabled="isRowSaving(selectedNode.templateType)" :aria-label="`删除成果：${output.name || index + 1}`" title="删除成果" @click="removeDraftLine('outputs', index)"><Trash2 :size="14" aria-hidden="true" /></button>
            </li>
          </ol>
        </section>
      </div>
    </div>

    <template #footer-start>
      <button
        v-if="canManageTemplates && selectedNode && !selectedNode.isNew && nodeDraft"
        type="button"
        class="custom-product-form-button custom-product-form-button--danger"
        :disabled="isRowSaving(selectedNode.templateType)"
        data-ai-action="template.node.delete"
        @click="requestRemoveStage(selectedNode.templateType, nodeDraft, $event.currentTarget)"
      >
        <Trash2 :size="14" aria-hidden="true" />删除节点
      </button>
    </template>
  </CustomProductFormDialog>

  <CustomProductFormDialog
    :open="newTypeOpen && canManageTemplates"
    :title="templateFormTitle"
    :saving="newTypeSaving"
    :suspended="newTypeExitConfirmOpen || pendingConfirmation?.type === 'delete-type'"
    :error="newTypeError"
    :submit-label="templateFormSubmitLabel"
    :busy-label="templateFormBusyLabel"
    :submit-disabled="!newTypeValid"
    :action="editingType ? 'save' : 'create'"
    :action-id="editingType ? 'template.metadata.save' : 'template.type.create'"
    initial-focus-selector="[name='projectTemplateName']"
    width="500px"
    @close="requestCloseNewType"
    @submit="saveType"
  >
    <div data-custom-product-form>
      <section class="custom-product-form-section">
        <header class="custom-product-form-section-head"><h3>模板信息</h3></header>
        <div class="custom-product-form-grid">
          <label class="custom-product-form-field custom-product-form-field--wide">
            <span>模板名称 <em>*</em></span>
            <input v-model="newTypeName" name="projectTemplateName" type="text" maxlength="64" required autocomplete="off" placeholder="例如：平台集成" />
          </label>
          <label class="custom-product-form-field custom-product-form-field--wide">
            <span>模板说明</span>
            <textarea v-model="newTypeDescription" name="projectTemplateDescription" rows="3" placeholder="说明该项目模板的适用范围" />
          </label>
        </div>
      </section>
    </div>

    <template #footer-start>
      <button
        v-if="editingType"
        type="button"
        class="custom-product-form-button custom-product-form-button--danger"
        :disabled="newTypeSaving || isRowSaving(editingTemplateType)"
        data-ai-action="template.delete"
        @click="requestDeleteType(editingTemplateType, $event.currentTarget)"
      >
        <Trash2 :size="14" aria-hidden="true" />删除项目模板
      </button>
    </template>
  </CustomProductFormDialog>

  <UnsavedChangesDialog
    :open="nodeExitConfirmOpen"
    title="保存节点修改？"
    message="当前节点有未保存的修改。可以保存修改、放弃修改或继续编辑。"
    cancel-text="继续编辑"
    discard-text="放弃修改"
    confirm-text="保存修改"
    confirm-tone="primary"
    :confirm-disabled="!nodeValid"
    :busy="selectedNode ? isRowSaving(selectedNode.templateType) : false"
    appearance="dev-management"
    :z-index="2300"
    @cancel="continueNodeEditing"
    @discard="discardNodeChanges"
    @confirm="saveNodeBeforeLeaving"
  />

  <UnsavedChangesDialog
    :open="newTypeExitConfirmOpen"
    :title="editingType ? '保存模板修改？' : '创建项目模板？'"
    :message="editingType ? '项目模板名称或说明有未保存的修改。可以保存修改、放弃修改或继续编辑。' : '项目模板表单中有未提交的内容。可以创建模板、放弃草稿或继续填写。'"
    :cancel-text="editingType ? '继续编辑' : '继续填写'"
    :discard-text="editingType ? '放弃修改' : '放弃创建'"
    :confirm-text="editingType ? '保存修改' : '创建模板'"
    confirm-tone="primary"
    :confirm-disabled="!newTypeValid"
    :busy="newTypeSaving"
    appearance="dev-management"
    :z-index="2300"
    @cancel="continueNewTypeEditing"
    @discard="closeNewType"
    @confirm="saveTypeFromExit"
  />

  <UnsavedChangesDialog
    :open="Boolean(pendingConfirmation) && canManageTemplates"
    :title="confirmationTitle"
    :message="confirmationMessage"
    cancel-text="暂不操作"
    confirm-text="确认删除"
    confirm-tone="danger"
    :busy="confirmationBusy"
    appearance="dev-management"
    :z-index="2300"
    @cancel="cancelConfirmation"
    @confirm="confirmPendingAction"
  />
</template>

<style scoped>
.pd-template-workspace {
  --template-accent: #246bdb;
  --template-accent-soft: #eff6ff;
  --template-border: #dbe2ea;
  --template-border-strong: #cbd5df;
  --template-border-vertical: #98a2b3;
  --template-border-horizontal: #cbd5df;
  --template-surface: #fff;
  --template-surface-muted: #f5f7fa;
  --template-surface-subtle: #f8fafc;
  --template-text: #182230;
  --template-text-muted: #667085;
  --template-text-subtle: #475467;
  --template-danger: #b42318;
  display: flex;
  min-width: 0;
  height: 100%;
  min-height: 0;
  flex-direction: column;
  overflow: hidden;
  background: var(--template-surface-muted);
  color: var(--template-text);
}

.pd-template-page-head {
  display: flex;
  min-width: 0;
  flex: 0 0 auto;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  border-bottom: 1px solid var(--template-border);
  background: var(--template-surface);
  min-height: 78px;
  padding: 16px 22px;
}

.pd-template-page-head h2,
.pd-template-page-head p,
.pd-template-list-head h3 { margin: 0; }

.pd-template-page-head h2 { font-size: 17px; font-weight: 750; letter-spacing: 0; }
.pd-template-page-head p { margin-top: 3px; color: var(--template-text-muted); font-size: 12px; line-height: 18px; }

.pd-template-page-actions { display: flex; align-items: center; justify-content: flex-end; gap: 8px; }

.pd-template-content { display: flex; min-width: 0; min-height: 0; flex: 1 1 auto; flex-direction: column; overflow: hidden; padding: 20px 22px; }
.pd-template-matrix-scroll { min-width: 0; min-height: 0; flex: 1 1 auto; overflow: auto; border: 1px solid var(--template-border); border-radius: 7px; background: var(--template-surface); outline: none; }
.pd-template-matrix-scroll:focus-visible { box-shadow: 0 0 0 3px rgb(36 107 219 / 13%); }

.pd-template-matrix { table-layout: fixed; border-collapse: separate; border-spacing: 0; background: var(--template-surface); }
.pd-template-matrix th,
.pd-template-matrix td { border-right: 2px solid var(--template-border-vertical); border-bottom: 1px solid var(--template-border-horizontal); }
.pd-template-matrix tr > :last-child { border-right: 0; }
.pd-template-matrix tbody tr:last-child > * { border-bottom: 0; }
.pd-template-matrix tbody tr:not(:last-child) > * { border-bottom: 1px solid var(--template-border-horizontal); }
.pd-template-matrix thead th { position: sticky; z-index: 4; top: 0; height: 54px; background: var(--template-surface-subtle); color: var(--template-text); font-size: 13px; font-weight: 750; text-align: left; vertical-align: middle; padding: 0 12px; }
.pd-template-matrix thead th:not(:first-child) { text-align: center; }

.pd-template-work-type-heading,
.pd-template-work-type-cell { position: sticky; z-index: 5; left: 0; width: var(--template-work-type-width); min-width: var(--template-work-type-width); max-width: var(--template-work-type-width); }
.pd-template-work-type-column { width: var(--template-work-type-width); }
.pd-template-matrix thead .pd-template-work-type-heading { z-index: 6; }
.pd-template-work-type-cell { vertical-align: top; background: var(--template-surface-subtle); padding: 14px; text-align: left; }
.pd-template-work-type-title { display: flex; min-width: 0; align-items: flex-start; gap: 8px; }
.pd-template-work-type-title strong { min-width: 0; flex: 1 1 auto; overflow-wrap: anywhere; font-size: 14px; line-height: 20px; }
.pd-template-work-type-title-meta { display: flex; flex: 0 0 auto; align-items: center; gap: 4px; margin-left: auto; color: var(--template-text-muted); font-size: 10px; font-weight: 500; white-space: nowrap; }

.pd-template-matrix td { position: relative; vertical-align: top; background: var(--template-surface); transition: background 120ms ease; }
.pd-template-matrix td.is-drop-target { background: var(--template-accent-soft); }
.pd-template-period-cell { display: flex; min-height: calc(var(--template-node-card-min-height) + var(--template-period-cell-padding) + var(--template-period-cell-padding)); flex-direction: column; gap: var(--template-node-gap); padding: var(--template-period-cell-padding); }
.pd-template-node-track { display: flex; min-width: 0; flex-wrap: nowrap; align-items: flex-start; gap: var(--template-node-gap); }

.pd-template-node-shell { position: relative; width: var(--template-node-card-width); min-width: var(--template-node-card-width); flex: 0 0 var(--template-node-card-width); box-sizing: border-box; border: 1px solid var(--template-border-strong); border-radius: 6px; background: var(--template-surface); }
.pd-template-node-shell.is-selected { border-color: var(--template-accent); box-shadow: 0 0 0 2px rgb(36 107 219 / 13%); }
.pd-template-node-shell.is-dragging { opacity: 0.5; }
.pd-template-node-shell.is-drop-before::before,
.pd-template-node-shell.is-drop-after::after { position: absolute; z-index: 2; top: -1px; bottom: -1px; width: 3px; background: var(--template-accent); content: ""; pointer-events: none; }
.pd-template-node-shell.is-drop-before::before { left: calc(var(--template-node-gap) / -2 - 2px); }
.pd-template-node-shell.is-drop-after::after { right: calc(var(--template-node-gap) / -2 - 2px); }

.pd-template-node-card { display: grid; width: 100%; min-height: var(--template-node-card-min-height); grid-template-columns: 32px minmax(0, 1fr); grid-template-rows: auto auto auto; gap: 2px 8px; border: 0; border-radius: 5px; background: transparent; color: var(--template-text); cursor: pointer; padding: 11px; text-align: left; }
.pd-template-node-card:hover { background: var(--template-surface-subtle); }
.pd-template-node-card:focus-visible { outline: 2px solid var(--template-accent); outline-offset: -2px; }
.pd-template-node-card.is-draggable { cursor: grab; }
.pd-template-node-card.is-draggable:active { cursor: grabbing; }
.pd-template-node-number { grid-row: 1 / span 3; color: var(--template-accent); font-size: 18px; font-variant-numeric: tabular-nums; font-weight: 700; line-height: 24px; }
.pd-template-node-card strong { overflow-wrap: anywhere; font-size: 13px; line-height: 19px; }
.pd-template-node-card > span:not(.pd-template-node-number),
.pd-template-node-card small { color: var(--template-text-muted); font-size: 10px; line-height: 16px; }
.pd-template-line-drag-handle,
.pd-icon-button { display: inline-grid; min-width: 30px; height: 30px; place-items: center; border: 0; border-radius: 6px; background: transparent; color: var(--template-text-muted); cursor: pointer; padding: 0; }
.pd-template-line-drag-handle { cursor: grab; }
.pd-template-line-drag-handle:hover:not(:disabled),
.pd-icon-button:hover:not(:disabled) { background: var(--template-accent-soft); color: var(--template-accent); }
.pd-template-line-drag-handle:active { cursor: grabbing; }
.pd-template-line-drag-handle:focus-visible,
.pd-icon-button:focus-visible { outline: none; box-shadow: 0 0 0 3px rgb(96 165 250 / 18%); }
.pd-template-line-drag-handle:disabled,
.pd-icon-button:disabled { cursor: not-allowed; opacity: 0.35; }
.pd-danger-icon-button { color: var(--template-danger) !important; }
.pd-danger-icon-button:hover:not(:disabled) { background: #fff1f1 !important; color: #a12c2c !important; }

.pd-template-row-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; margin-top: 12px; }
.pd-template-row-action { display: inline-flex; min-width: 0; min-height: 36px; align-items: center; justify-content: center; gap: 4px; border: 1px dashed var(--template-border-strong); border-radius: 6px; background: var(--template-surface-subtle); color: var(--template-text-subtle); cursor: pointer; font-size: 11px; font-weight: 700; padding: 0 6px; white-space: nowrap; }
.pd-template-row-action:hover:not(:disabled) { border-color: var(--template-accent); background: var(--template-accent-soft); color: var(--template-accent); }
.pd-template-row-action:focus-visible { outline: 2px solid var(--template-accent); outline-offset: 2px; }
.pd-template-row-action:disabled { cursor: not-allowed; opacity: 0.5; }
.pd-template-empty-cell { display: inline-flex; min-height: var(--template-node-card-min-height); flex: 1 1 auto; align-items: center; justify-content: center; color: var(--template-text-muted); font-size: 11px; }

.pd-template-node-form {
  --template-accent: #246bdb;
  --template-accent-soft: #eff6ff;
  --template-border: #dbe2ea;
  --template-border-strong: #cbd5df;
  --template-dialog-accent: #246bdb;
  --template-surface: #fff;
  --template-surface-subtle: #f8fafc;
  --template-text: #182230;
  --template-text-muted: #667085;
  --template-text-subtle: #475467;
  --template-danger: #b42318;
  --template-form-focus-border: var(--custom-product-form-focus-border, #60a5fa);
  --template-form-focus-ring: var(--custom-product-form-focus-ring, 0 0 0 3px rgb(96 165 250 / 13%));
  --pd-filter-focus-border: var(--template-form-focus-border);
  --pd-filter-focus-ring: var(--template-form-focus-ring);
  --pd-filter-focus-outline: rgb(96 165 250 / 35%);
  --pd-filter-highlighted-surface: var(--custom-product-form-hover-surface, #f8fbff);
  --pd-filter-selected-surface: var(--custom-product-form-selected-surface, #eff6ff);
  --pd-filter-selected-text: var(--custom-product-form-selected-text, #2563eb);
  display: grid;
  min-width: 0;
  gap: 17px;
  color: var(--template-text);
}
.pd-template-readonly-note { margin: 0; border: 1px solid var(--template-border); border-radius: 6px; background: var(--template-surface-subtle); padding: 9px 11px; color: var(--template-text-muted); font-size: 11px; font-weight: 650; line-height: 18px; }
.pd-template-node-fields { margin: 0; }
.pd-template-node-fields > legend { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); clip-path: inset(50%); white-space: nowrap; }
.pd-template-node-field-grid { display: grid; grid-template-columns: minmax(220px, 1.5fr) minmax(150px, .8fr) 130px; align-items: end; gap: 15px 12px; }
.pd-template-node-fields label,
.pd-template-period-field,
.pd-template-line-fields label { display: grid; min-width: 0; gap: 6px; }
.pd-template-node-fields label > span:first-child,
.pd-template-period-field > span:first-child,
.pd-template-line-fields label > span:first-child { color: var(--template-text-subtle); font-size: 11px; font-weight: 750; line-height: 16px; }
.pd-template-node-form em { color: var(--template-danger); font-style: normal; }

.pd-template-node-fields input,
.pd-template-line-fields input { width: 100%; min-width: 0; min-height: 38px; box-sizing: border-box; border: 1px solid var(--template-border-strong); border-radius: 5px; outline: none; background: var(--template-surface); color: var(--template-text); font: inherit; font-size: 12px; font-weight: 600; line-height: 18px; padding: 8px 10px; }
.pd-template-node-fields input:focus,
.pd-template-line-fields input:focus { border-color: var(--template-form-focus-border); box-shadow: var(--template-form-focus-ring); }
.pd-template-node-fields :disabled,
.pd-template-line-fields :disabled { background: var(--template-surface-subtle); color: var(--template-text-muted); cursor: not-allowed; }
.pd-template-node-form :deep(.pd-searchable-filter-control) { border-color: var(--template-border-strong); border-radius: 5px; background: var(--template-surface); }
.pd-template-node-form :deep(.pd-searchable-filter input) { color: var(--template-text); font-size: 12px; font-weight: 600; }
.pd-template-node-form :deep(.pd-searchable-filter input::placeholder) { color: #98a2b3; }
.pd-template-node-form :deep(.pd-searchable-filter-chevron) { color: var(--template-text-muted); }
.pd-template-node-form :deep(.pd-searchable-filter.is-disabled) { opacity: 1; }
.pd-template-node-form :deep(.pd-searchable-filter.is-disabled .pd-searchable-filter-control) { border-color: var(--template-border); background: var(--template-surface-subtle); }
.pd-template-node-form :deep(.pd-searchable-filter.is-disabled input),
.pd-template-node-form :deep(.pd-searchable-filter.is-disabled .pd-searchable-filter-chevron) { color: var(--template-text-muted); }

.pd-template-days-control { position: relative; display: block; }
.pd-template-days-control input { padding-right: 32px; }
.pd-template-days-control small { position: absolute; top: 9px; right: 10px; color: var(--template-text-muted); }

.pd-template-node-lists { display: grid; min-width: 0; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 17px; }
.pd-template-node-lists > section { min-width: 0; align-content: start; }
.pd-template-list-head { display: flex; min-height: 24px; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid #eaecf0; padding-bottom: 9px; }
.pd-template-list-head > div { display: flex; align-items: baseline; gap: 8px; }
.pd-template-list-head h3 { color: var(--template-text); font-size: 13px; font-weight: 800; line-height: 20px; }
.pd-template-list-head span { color: var(--template-text-muted); font-size: 10px; }
.pd-template-list-head > button { display: inline-flex; min-height: 36px; align-items: center; gap: 5px; border: 1px solid var(--template-border-strong); border-radius: 6px; background: var(--template-surface); color: var(--template-text-subtle); cursor: pointer; font-size: 11px; font-weight: 700; padding: 0 9px; }
.pd-template-list-head > button:hover:not(:disabled) { border-color: #93c5fd; background: #f8fbff; color: #1d4ed8; }
.pd-template-list-head > button:focus-visible { border-color: var(--template-form-focus-border); outline: none; box-shadow: var(--template-form-focus-ring); }
.pd-template-list-head > button:disabled { cursor: not-allowed; opacity: .55; }

.pd-template-detail-list { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
.pd-template-detail-list > li { position: relative; display: grid; min-width: 0; grid-template-columns: 34px minmax(0, 1fr) 32px; align-items: end; gap: 8px; border-top: 1px solid #eef2f7; padding: 10px 0 2px; }
.pd-template-detail-list > li.is-dragging { opacity: .55; }
.pd-template-detail-list > li.is-drop-before::before,
.pd-template-detail-list > li.is-drop-after::after { position: absolute; right: 0; left: 0; height: 3px; border-radius: 2px; background: var(--template-dialog-accent); content: ""; pointer-events: none; }
.pd-template-detail-list > li.is-drop-before::before { top: -2px; }
.pd-template-detail-list > li.is-drop-after::after { bottom: -2px; }
.pd-template-line-order { display: grid; justify-items: center; gap: 2px; }
.pd-template-line-order > span { color: var(--template-dialog-accent); font-size: 11px; font-variant-numeric: tabular-nums; font-weight: 700; line-height: 24px; }
.pd-template-line-fields { display: grid; min-width: 0; gap: 8px; }
.pd-template-list-empty { margin: 0; border: 1px dashed var(--template-border); border-radius: 6px; color: var(--template-text-muted); font-size: 12px; padding: 18px 10px; text-align: center; }

.pd-primary-button,
.pd-quiet-button,
.pd-danger-button { display: inline-flex; min-height: 36px; align-items: center; justify-content: center; gap: 6px; border: 1px solid transparent; border-radius: 6px; cursor: pointer; font-size: 12px; font-weight: 700; padding: 0 12px; }
.pd-primary-button { background: var(--template-accent); color: #fff; }
.pd-primary-button:hover:not(:disabled) { background: #1f5fc8; }
.pd-quiet-button { border-color: var(--template-border-strong); background: var(--template-surface); color: var(--template-text-subtle); }
.pd-quiet-button:hover:not(:disabled) { border-color: #93a4b8; background: var(--template-surface-subtle); }
.pd-danger-button { border-color: #efc7c7; background: var(--template-surface); color: var(--template-danger); }
.pd-danger-button:hover:not(:disabled) { background: #fff1f1; }
.pd-primary-button:focus-visible,
.pd-quiet-button:focus-visible,
.pd-danger-button:focus-visible { outline: 2px solid var(--template-accent); outline-offset: 2px; }
.pd-primary-button:disabled,
.pd-quiet-button:disabled,
.pd-danger-button:disabled { cursor: not-allowed; opacity: 0.5; }

.pd-inline-error { margin: 8px 0 0; color: var(--template-danger); font-size: 11px; font-weight: 600; line-height: 17px; overflow-wrap: anywhere; }
.pd-empty-block { display: grid; min-height: 240px; place-items: center; align-content: center; gap: 12px; color: var(--template-text-muted); font-size: 13px; }
.pd-template-workspace .pd-api-state.offline { margin: 0 0 12px; border: 1px solid #efc7c7; border-radius: 6px; background: #fff1f1; color: #a12c2c; }
.pd-template-workspace .pd-text-button { display: inline-flex; min-height: 30px; align-items: center; justify-content: center; border: 1px solid transparent; border-radius: 5px; background: transparent; color: #a12c2c; cursor: pointer; font: inherit; font-size: 12px; font-weight: 700; padding: 0 8px; }
.pd-template-workspace .pd-text-button:hover:not(:disabled) { border-color: #efc7c7; background: #ffe4e4; color: #8f2424; }
.pd-template-workspace .pd-text-button:focus-visible { border-color: #d77878; outline: none; box-shadow: 0 0 0 2px rgb(180 35 24 / 14%); }
.pd-template-workspace .pd-text-button:disabled { cursor: not-allowed; opacity: .55; }

:global(.custom-product-form-dialog:has(.pd-template-node-form) .custom-product-form-icon-button:focus-visible),
:global(.custom-product-form-dialog:has(.pd-template-node-form) .custom-product-form-button:focus-visible) { border-color: #60a5fa; outline: none; box-shadow: 0 0 0 3px rgb(96 165 250 / 13%); }

@media (max-width: 1050px) {
  .pd-template-node-field-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
