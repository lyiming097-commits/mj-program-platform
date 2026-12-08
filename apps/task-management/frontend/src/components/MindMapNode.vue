<script setup>
import { computed, inject, nextTick, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import TaskCardDrawer from "./TaskCardDrawer.vue";
import TaskCardActionButton from "./TaskCardActionButton.vue";
import { taskPermissionsMatchMode } from "@/taskAdministratorMode";
import { taskHoverHint as vTaskHoverHint } from "@/taskHoverHint";
import TaskCardProgressButton from "./TaskCardProgressButton.vue";
import TaskUnreadBadge from "./TaskUnreadBadge.vue";
import TaskSourceLink from "./TaskSourceLink.vue";
import TaskReferenceCorner from "./TaskReferenceCorner.vue";
import TaskApprovalToggle from "./TaskApprovalToggle.vue";
import { Archive, Building2, Check, ClipboardCheck, ClipboardX, Clock3, GitBranch, Inbox, List, LoaderCircle, Play, ShieldUser, UserRound, X } from "@lucide/vue";
import TaskNodeDateRange from "./TaskNodeDateRange.vue";

import InlineAssigneePicker from "@/components/InlineAssigneePicker.vue";
import ExampleDetailEditPicker from "@/components/examples/ExampleDetailEditPicker.vue";
import { KIND_LABELS } from "@/taskData";
import { taskNodeActualCompletionDate, taskNodeDateFields } from "@/taskNodeDates";
import { normalizeTaskWorkflowState, taskWorkflowDisplayLabel, taskWorkflowCardMeta, taskWorkflowStateMeta, taskWorkflowTodayDateOnly } from "@/taskWorkflow";
import { taskDetailSummary } from "@/taskDetailSummary";
import { taskDeadlineBadge } from "@/taskDeadlineBadge";
import { taskProcessReadStateKey } from "@/taskProcessReadState";
import { taskAcceptanceHighlightKey } from "@/taskAcceptanceHighlight";
import { createTaskSourceResolver, taskNodeSourceLabel, taskSourceDisplayLabel, taskSourceResolverKey } from "@/taskSource";
import { canRegisterTaskFromCard, taskCardActions, taskCardDrawerActions, taskCardPrimaryActions, isLabelNode, isUnassignedTask, visualNodeKind, taskCardAssignmentKey, taskCardViewerKey } from "@/taskNodePresentation";
import { isTodoTimelineStructureNode, isTodoTimelineTimeNode } from "@/taskTodoTimelineFocus";
import TaskCalendarNavigator from "@/components/TaskCalendarNavigator.vue";
import TaskPersonalTaskFilters from "@/components/TaskPersonalTaskFilters.vue";
import { PERSONAL_TASK_HORIZONS } from "@/taskPersonalTaskFilters";
import {
  TREE_LAYOUT,
  treeNodeMaxHeight,
  treeNodeMinHeight,
  treeNodeMinWidth,
  timelineDayPickerOutlet,
} from "@/treeLayout";

defineOptions({ name: "MindMapNode" });

const ADAPTIVE_NODE_WIDTH_BUFFER = 4;
const TASK_STAGE_ICONS = Object.freeze({
  unassigned: UserRound,
  pending_acceptance: Inbox,
  not_started: Clock3,
  processing: Play,
  completion_confirmation: ClipboardCheck,
  termination_confirmation: ClipboardX,
  leader_intervention: ShieldUser,
  completed: Check,
  terminated: X,
  archived: Archive,
});

const props = defineProps({
  layoutNode: { type: Object, required: true },
  flowLayout: { type: Boolean, default: false },
  variant: { type: String, default: "tree" },
  compactCard: { type: Boolean, default: false },
  contextMenuEnabled: { type: Boolean, default: true },
  selectedId: { type: String, default: "" },
  multiSelected: { type: Boolean, default: false },
  dragEnabled: { type: Boolean, default: false },
  externalReferenceEnabled: { type: Boolean, default: false },
  dragging: { type: Boolean, default: false },
  cutPending: { type: Boolean, default: false },
  dropState: { type: String, default: "" },
  dropSide: { type: String, default: "" },
  calendarDragActive: { type: Boolean, default: false },
  calendarDrop: { type: Object, default: null },
  suppressSelect: { type: Boolean, default: false },
  suppressRename: { type: Boolean, default: false },
  directMetadataEdit: { type: Boolean, default: false },
  detailFocusId: { type: String, default: "" },
  searchState: { type: String, default: "" },
  searchCurrent: { type: Boolean, default: false },
  workflowColorMuted: { type: Boolean, default: false },
  showTaskWorkflowState: { type: Boolean, default: true },
  showTaskPlanningHorizon: { type: Boolean, default: true },
  showTaskSource: { type: Boolean, default: true },
  suppressWorkflowLabel: { type: Boolean, default: false },
  showTaskAssignee: { type: Boolean, default: true },
  showTaskEstimatedCompletionDate: { type: Boolean, default: true },
  today: { type: String, default: () => taskWorkflowTodayDateOnly() },
  branchContextMenuEnabled: { type: Boolean, default: true },
  nodeRename: { type: Object, default: () => ({}) },
  inlineMetaEditor: { type: Object, default: () => ({}) },
  assigneeOptions: { type: Array, default: () => [] },
  renameMetaOpen: { type: Boolean, default: false },
  nativeDateEditorOpen: { type: Boolean, default: false },
  renameMetaSaving: { type: Boolean, default: false },
  viewportKey: { type: String, default: "" },
  workflowSaving: { type: Boolean, default: false },
  viewModeBusy: { type: Boolean, default: false },
});

const emit = defineEmits([
  "select",
  "toggle",
  "view-mode-change",
  "drag-start",
  "context-menu",
  "node-resize",
  "node-rename-start",
  "node-rename-input",
  "node-rename-save",
  "node-rename-cancel",
  "node-assignee-mention-select",
  "node-meta-edit",
  "task-complete",
  "task-accept",
  "reminder-action",
  "daily-work-direction-change",
  "timeline-month-change",
  "timeline-week-change",
  "timeline-day-change",
  "timeline-calendar-browse",
  "timeline-person-change",
  "timeline-memo",
  "timeline-all",
  "personal-task-group-change",
  "personal-task-filter-change",
  "timeline-incoming",
  "timeline-archived",
  "timeline-today",
]);

const source = computed(() => props.layoutNode.source);
const acceptanceHighlights = inject(taskAcceptanceHighlightKey, null);
const acceptanceHighlighted = computed(() => Boolean(acceptanceHighlights?.isHighlighted(source.value)));
// Lists keep their column width while sharing the tree node's visual treatment.
// Neither list nor pool cards need the tree's adaptive width measurement.
const fixedWidthCard = computed(() => ["pool", "list", "detail"].includes(props.variant));
const sourceResolver = inject(taskSourceResolverKey, null);
const fallbackSourceResolver = createTaskSourceResolver();
const taskSourceName = computed(() => props.showTaskSource ? taskNodeSourceLabel(
  source.value, sourceResolver?.value || fallbackSourceResolver,
) : "");
const processReads = inject(taskProcessReadStateKey, null);
const unreadProcessCount = computed(() => {
  if (!isTask.value || source.value.quickCreate || source.value.detailsRedacted || source.value.canViewDetails === false) return 0;
  const task = source.value.task || source.value;
  if (task.personalWorkReadOnly) return 0;
  const summary = processReads?.get(task) || task.processReadState;
  return summary?.eligible ? summary.unreadCount : 0;
});
const branchMenuAvailable = computed(() => props.branchContextMenuEnabled
  && !isTodoTimelineTimeNode(source.value)
  && !(source.value.timelineProjection && source.value.fixedRoot));
const renameInput = ref(null);
const renameError = ref(null);
const assigneeMentionPicker = ref(null);
const nodeWidthProbe = ref(null);
const flowWidth = ref(null);
const assigneeMention = ref({ open: false, start: -1, end: -1, query: "" });
const assigneeMentionListboxId = ref("");
const assigneeMentionActiveId = ref("");
const renameMeasuredLines = ref(0);
let observedNode = null;
let nodeResizeObserver = null;
let renameComposing = false;
let pendingRenameBlurInput = null;
const fixedRoot = computed(() => source.value.fixedRoot === true);
const organizationNode = computed(() => fixedRoot.value
  && ["company", "department"].includes(source.value.treeScope));
const editableRoot = computed(() => (
  fixedRoot.value && source.value.canRenameRoot === true && Boolean(source.value.renameViewId)
));
const textRoot = computed(() => editableRoot.value || (fixedRoot.value && source.value.textRoot === true));
const virtualInlineRenameAllowed = computed(() => source.value.canInlineRename === true);
// Calendar groups can be selected without becoming editable or draggable.
// Other virtual groups retain their existing structural behavior.
const selectableId = computed(() => (
  fixedRoot.value || isTodoTimelineStructureNode(source.value)
    ? source.value.id
    : (source.value.virtual && !virtualInlineRenameAllowed.value
      && !(props.flowLayout && source.value.personalSummary && source.value.kind === "task")) || source.value.kind === "map"
    ? ""
    : source.value.sourceId || source.value.id
));
const quickCreating = computed(() => (
  source.value.quickCreate === true
  && props.nodeRename?.mode === "create"
  && props.nodeRename?.nodeId === selectableId.value
));
const selected = computed(() => Boolean(selectableId.value) && (
  props.multiSelected || props.selectedId === selectableId.value
) && !source.value.timelineUnavailable);
const detailFocused = computed(() => Boolean(selectableId.value) && props.detailFocusId === selectableId.value);
const canDrag = computed(() => (
  props.dragEnabled
  && !source.value.optimisticPending
  && !source.value.quickCreate
  && Boolean(selectableId.value)
  && (!fixedRoot.value || source.value.canMoveDepartment === true)
  && (source.value.kind !== "map" || source.value.canMoveDepartment === true)
  && (
    // 时间图任务是任务在当天标签下的可整理投影；它不改变真实树节点，
    // 所以单独开放拖动能力，后续由画布只接受同一天的标签目标。
    source.value.canMoveDepartment === true
    || source.value.timelineMoveEnabled === true
    || (props.externalReferenceEnabled && source.value.kind === "task"
      && (props.variant === "list" || (!source.value.virtual && !source.value.legacyNode)) && !source.value.isProjectionContext
      && source.value.canViewDetails !== false)
    || (
      !source.value.virtual
      // Recipient-visible tasks can be inspected but are not movable.  Keep
      // the affordance in sync with the server-provided capability so a drag
      // never starts only to fail after pointerup.
      && source.value.canMove !== false
    )
  )
));
const ownerLabel = computed(() => (
  source.value.isProjectionContext ? "只读" : source.value.assigneeDepartmentName || source.value.person || source.value.owner || "待分配"
));
const ownerType = computed(() => (source.value.assigneeDepartmentId || source.value.ownerType === "department" ? "department" : "employee"));
const estimatedCompletionDateValue = computed(() => (
  String(source.value.estimatedCompletionDate || source.value.estimated_completion_date || "").trim()
));
const dateFields = computed(() => taskNodeDateFields(source.value, props.today));
const dateLabel = computed(() => dateFields.value.map((field) => field.label).join("~"));
const isCategory = computed(() => isLabelNode(source.value));
const isTask = computed(() => source.value.kind === "task" && !isCategory.value);
const detailSummary = computed(() => (
  isTask.value && !quickCreating.value && props.variant !== "detail" ? taskDetailSummary(source.value) : ""
));
const isCategoryLike = computed(() => isCategory.value || textRoot.value);
const quickCreatingTextNode = computed(() => quickCreating.value && isCategoryLike.value && !isTask.value);
const occurrenceBadge = computed(() => (
  isTask.value && !quickCreating.value && source.value.isReference === true
));
const workflowStateMeta = computed(() => taskWorkflowStateMeta(normalizeTaskWorkflowState(source.value, undefined, props.today)));
const workflowDisplayMeta = computed(() => taskWorkflowCardMeta(source.value, props.today));
const workflowStateLabel = computed(() => taskWorkflowDisplayLabel(source.value, props.today));
const actualCompletionDate = computed(() => props.showTaskWorkflowState
  ? taskNodeActualCompletionDate(source.value, props.today) : null);
const planningHorizonLabel = computed(() => source.value.planningHorizon === "long" ? "长期" : "短期");
const completionConfirmationRequired = computed(() => source.value.completionConfirmationRequired === true);
const taskInformationVisible = computed(() => (
  (props.showTaskWorkflowState && !props.suppressWorkflowLabel)
  || Boolean(actualCompletionDate.value)
  || props.showTaskPlanningHorizon
  || props.showTaskAssignee
  || props.showTaskEstimatedCompletionDate
  || Boolean(taskSourceName.value)
  || cardPrimaryActions.value.length > 0
));
const titleOnlyTask = computed(() => isTask.value && !taskInformationVisible.value);
const deadlineBadge = computed(() => !isTask.value || quickCreating.value || !props.showTaskEstimatedCompletionDate
  ? null : taskDeadlineBadge(estimatedCompletionDateValue.value, workflowStateMeta.value.value, props.today));
const minimumHeight = computed(() => (
  titleOnlyTask.value
    ? TREE_LAYOUT.categoryHeight
    : treeNodeMinHeight(source.value, props.layoutNode.isRoot, { compactTasks: titleOnlyTask.value })
));
const maximumHeight = computed(() => treeNodeMaxHeight(source.value, props.layoutNode.isRoot));
const minimumContentWidth = computed(() => (
  titleOnlyTask.value
    ? TREE_LAYOUT.textNodeMinWidth
    : treeNodeMinWidth(source.value, props.layoutNode.isRoot, { compactTasks: titleOnlyTask.value })
));
const minimumWidth = computed(() => minimumContentWidth.value);
const sizeAdaptive = computed(() => source.value.textDocumentNode || isTask.value || (isCategory.value && !fixedRoot.value));
const renameKind = computed(() => (editableRoot.value ? "view-root" : isCategory.value || isTask.value ? source.value.kind : ""));
const renameEntityId = computed(() => String(editableRoot.value ? source.value.renameViewId : source.value.entityId ?? "").trim());
const canRename = computed(() => (
  quickCreating.value
  || editableRoot.value
  || (Boolean(renameKind.value)
    && Boolean(renameEntityId.value)
    && Boolean(selectableId.value)
    && !fixedRoot.value
    && (!source.value.virtual || virtualInlineRenameAllowed.value)
    && !source.value.isProjectionContext
    && (isCategory.value ? source.value.canManage === true : source.value.canEdit !== false))
));
const canEditTaskMetadata = computed(() => (
  isTask.value
  && canRename.value
  && !quickCreating.value
));
const canTogglePlanningHorizon = computed(() => (
  canEditTaskMetadata.value
  && source.value.canEditTask === true
  // Pool/reminder cards have no inline metadata write contract. Ordinary
  // nodes and the view-list surface share the existing metadata event path.
  && props.variant !== "pool"
  && (!fixedWidthCard.value || props.directMetadataEdit || props.variant === "detail")
));
const canToggleCompletionConfirmation = computed(() => (
  canTogglePlanningHorizon.value
  && source.value.canEditCompletionConfirmation === true
  && !(source.value.workflowStage === "pending_confirmation" && source.value.pendingAction === "complete")
));
const completionConfirmationReadOnlyReason = computed(() => source.value.workflowStage === "pending_confirmation" && source.value.pendingAction === "complete"
  ? "完成待确认期间不能修改" : source.value.canEditCompletionConfirmation !== true ? "仅任务发起方可以修改" : "");
const planningHorizonToggleDisabled = computed(() => Boolean(
  props.suppressSelect || props.workflowSaving || (props.variant !== "detail" && props.nodeRename?.nodeId)
  || props.nodeRename?.saving || props.renameMetaSaving || props.inlineMetaEditor?.open
));
const renaming = computed(() => (
  canRename.value
  && props.nodeRename?.kind === renameKind.value
  && props.nodeRename?.nodeId === selectableId.value
));
// Keep the draft for failure recovery, but present a submitted new node as a
// normal card while its server identity is being created.
const creatingPending = computed(() => source.value.quickCreatePending === true
  || (quickCreating.value && props.nodeRename?.saving));
const renameEditorVisible = computed(() => renaming.value && !creatingPending.value);
const cardAnchor = shallowRef(null);
const cardAssignmentController = inject(taskCardAssignmentKey, null);
const cardAssignment = computed(() => {
  const editor = cardAssignmentController?.editor.value;
  return editor?.nodeId === selectableId.value ? editor : null;
});
const canRegisterTask = computed(() => isTask.value && canRegisterTaskFromCard(source.value));
const cardViewer = inject(taskCardViewerKey, null);
const cardPrimaryActions = computed(() => isTask.value ? taskCardPrimaryActions(source.value, cardViewer?.value) : []);
const canShowCardDrawer = computed(() => isTask.value && taskCardDrawerActions(source.value, cardViewer?.value).length > 0);
const nativeDateEditing = computed(() => props.inlineMetaEditor?.open
  && ["startDate", "estimatedCompletionDate"].includes(props.inlineMetaEditor.field));
// The native calendar does not compete with the card's floating layer. Keep
// its actions in place while editing dates; owner/title menus still suppress it.
const cardDrawerSuppressed = computed(() => Boolean(cardAssignment.value || props.nodeRename?.nodeId
  || (props.inlineMetaEditor?.open && !nativeDateEditing.value)
  || (props.renameMetaOpen && !nativeDateEditing.value && !props.nativeDateEditorOpen)));
const cardDrawerBusy = computed(() => Boolean(props.workflowSaving || props.dragging || props.renameMetaSaving
  || props.viewModeBusy || cardDrawerSuppressed.value || props.inlineMetaEditor?.open || props.renameMetaOpen));
const assigneeMentionOpen = computed(() => (
  renaming.value
  && isTask.value
  && source.value.canTransferTask !== false
  && taskPermissionsMatchMode(source.value)
  && assigneeMention.value.open
  && !props.nodeRename?.saving
  && !props.renameMetaSaving
));
const assigneeEditing = computed(() => (
  props.showTaskAssignee
  &&
  canEditTaskMetadata.value
  && isTask.value
  && props.inlineMetaEditor?.open === true
  && props.inlineMetaEditor?.source !== "titleMention"
  && props.inlineMetaEditor?.field === "assignee"
  && String(props.inlineMetaEditor?.taskId || "") === renameEntityId.value
));
const renameFieldLabel = computed(() => source.value.textDocumentNode ? "节点文字" : (isCategoryLike.value ? "标签名称" : "任务标题"));
const renameAiField = computed(() => (
  editableRoot.value ? "task.tree.root.name" : isCategory.value ? "task.tree.category.name" : "task.tree.task.title"
));
const taskRenameLineCount = computed(() => {
  if (renameMeasuredLines.value) return renameMeasuredLines.value;
  if (titleOnlyTask.value || detailSummary.value) return 1;
  return props.layoutNode.height >= minimumHeight.value + 9 ? 3 : 2;
});
const categoryRenameLineCount = computed(() => renameMeasuredLines.value || 1);
const renameEditorStyle = computed(() => (
  isCategoryLike.value
    ? {
      "--mind-node-editor-text-height": `${categoryRenameLineCount.value * 18}px`,
    }
    : undefined
));
const positionStyle = computed(() => ({
  left: `${props.layoutNode.x}px`,
  top: `${props.layoutNode.y}px`,
  width: `${props.layoutNode.width}px`,
  height: `${props.layoutNode.height}px`,
  ...(props.flowLayout ? {
    position: "relative", left: "auto", top: "auto",
    width: fixedWidthCard.value ? "100%" : `${flowWidth.value ?? props.layoutNode.width}px`, maxWidth: "100%", height: "auto",
  } : {}),
  "--mind-node-min-height": props.variant === "pool" ? "0px" : `${minimumHeight.value}px`,
  "--mind-node-max-height": `${maximumHeight.value}px`,
  ...(source.value.timelineDayOptions || source.value.timelineNavigationTitle ? {
    "--calendar-padding": `${TREE_LAYOUT.timelineCalendarPadding}px`,
    "--calendar-header-height": `${TREE_LAYOUT.timelineCalendarHeaderHeight}px`,
    "--calendar-weekdays-height": `${TREE_LAYOUT.timelineCalendarWeekdaysHeight}px`,
    "--calendar-row-height": `${TREE_LAYOUT.timelineCalendarRowHeight}px`,
    "--calendar-memo-height": `${TREE_LAYOUT.timelineCalendarMemoHeight}px`,
    "--calendar-filters-height": `${TREE_LAYOUT.timelineCalendarFiltersHeight}px`,
    "--mind-day-header-height": `${TREE_LAYOUT.timelineDayHeaderHeight}px`,
    "--mind-day-row-height": `${TREE_LAYOUT.timelineDayRowHeight}px`,
    "--mind-day-row-gap": `${TREE_LAYOUT.timelineDayRowGap}px`,
    "--mind-day-padding": `${TREE_LAYOUT.timelineDayPadding}px`,
    ...(source.value.timelineDayOptions ? {
      "--mind-day-outlet": `${timelineDayPickerOutlet(source.value)}px`,
    } : {}),
  } : {}),
}));
const nodeClasses = computed(() => [
  `kind-${visualNodeKind(source.value)}`,
  textRoot.value ? "kind-category" : "",
  `scope-${source.value.treeScope || "unknown"}`,
  isTask.value ? `workflow-card-${workflowDisplayMeta.value.cardTone || "pending"}` : "",
  {
    selected: selected.value,
    "is-detail-focus": detailFocused.value,
    virtual: source.value.virtual,
    "is-root": props.layoutNode.isRoot,
    "is-fixed-root": fixedRoot.value,
    "is-minimal-root": source.value.minimalRoot === true,
    "is-timeline-unavailable": source.value.timelineUnavailable === true,
    "is-text-root": textRoot.value,
    "can-drag": canDrag.value,
    "is-drag-source": props.dragging,
    "is-cut-pending": props.cutPending,
    "is-drop-valid": props.dropState === "valid",
    "is-drop-invalid": props.dropState === "invalid",
    "is-inline-meta-editing": assigneeEditing.value,
    "is-title-only-task": titleOnlyTask.value,
    "has-detail-summary": Boolean(detailSummary.value),
    "is-workflow-color-muted": props.workflowColorMuted && isTask.value,
    "has-search-query": Boolean(props.searchState),
    "is-search-match": props.searchState === "match",
    "is-search-muted": props.searchState === "muted",
    "is-search-current": props.searchCurrent,
  },
]);
const renameErrorId = computed(() => (
  props.nodeRename?.error ? "task-tree-node-name-error" : undefined
));
const nodeLabel = computed(() => {
  if (source.value.timelineSelectionRoot) return `${source.value.title}，当前内容根节点`;
  if (fixedRoot.value) {
    if (textRoot.value) return `${source.value.title}，${source.value.textDocumentNode ? '根节点' : '根标签'}，${props.layoutNode.childCount} 个下级节点`;
    const capability = source.value.canCreateCategory || source.value.canCreateTask
      ? "可新增内容"
      : "投影只读";
    return `${source.value.title}固定根，${props.layoutNode.childCount} 个一级节点，${capability}${source.value.subtitle ? `，${source.value.subtitle}` : ""}`;
  }
  if (props.layoutNode.isRoot) {
    return `${source.value.title}，${props.layoutNode.childCount} 个一级节点`;
  }
  if (source.value.virtual) {
    return `${source.value.title}，${KIND_LABELS[source.value.kind] || "分组"}，${source.value.meta || `${props.layoutNode.childCount} 项`}`;
  }
  if (isCategory.value) {
    return [
      source.value.title,
      source.value.textDocumentNode ? "文本节点" : "标签",
      `${props.layoutNode.childCount} 个下级节点`,
      props.cutPending ? "已剪切，等待粘贴" : "",
    ].filter(Boolean).join("，");
  }
  return [
    source.value.title,
    KIND_LABELS[source.value.kind] || "任务",
    detailSummary.value ? `${detailSummary.value.hasImage ? "图片，" : ""}${detailSummary.value.text}` : "",
    occurrenceBadge.value ? "引用任务" : "",
    props.showTaskWorkflowState && !props.suppressWorkflowLabel ? workflowStateLabel.value : "",
    props.workflowColorMuted ? source.value.workflowFilterContext ? "为显示下级任务保留的父节点" : "阶段颜色已关闭" : "",
    props.showTaskAssignee ? ownerLabel.value : "",
    props.showTaskEstimatedCompletionDate ? dateLabel.value : "",
    deadlineBadge.value?.description || "",
    unreadProcessCount.value ? `${unreadProcessCount.value} 条未读处理记录` : "",
    props.cutPending ? "已剪切，等待粘贴" : "",
  ].filter(Boolean).join("，");
});

function selectNode(event) {
  if (!selectableId.value || props.suppressSelect || source.value.timelineUnavailable || source.value.optimisticPending) {
    event?.preventDefault();
    return;
  }
  emit("select", selectableId.value, source.value, {
    additive: Boolean(event?.ctrlKey || event?.metaKey),
  });
}

function nodeSurfaceControl(event) {
  const control = event.target?.closest?.(
    "button, input, textarea, select, a[href], label, summary, [contenteditable]:not([contenteditable='false']), [role='button'], [role='link'], [role='textbox'], [role='combobox'], [tabindex]",
  );
  return control && control !== event.currentTarget && event.currentTarget?.contains(control);
}

function preserveNodeRenameFocus(event) {
  if (!renameEditorVisible.value || event.button !== 0 || nodeSurfaceControl(event)) return;
  // Keep the existing native editor and its selection/undo/IME session when
  // clicking the same node's padding or other noninteractive content.
  event.preventDefault();
  event.stopPropagation();
  const input = renameInput.value;
  if (input && document.activeElement !== input && !props.nodeRename?.saving && !props.renameMetaSaving) {
    input.focus({ preventScroll: true });
  }
}

function beginNodeRename(event) {
  if (!canRename.value || props.suppressRename || creatingPending.value || nodeSurfaceControl(event)) return;
  event.preventDefault();
  event.stopPropagation();
  emit("node-rename-start", {
    kind: renameKind.value,
    entityId: renameEntityId.value,
    nodeId: selectableId.value,
    node: source.value,
  });
}

function updateNodeRename(event) {
  const input = event.currentTarget;
  emit("node-rename-input", event.target.value);
  scheduleNodeMeasurement(true);
  if (!renameComposing && !event.isComposing) syncAssigneeMention(input);
}

function closeAssigneeMention() {
  assigneeMention.value = { open: false, start: -1, end: -1, query: "" };
  assigneeMentionListboxId.value = "";
  assigneeMentionActiveId.value = "";
}

function mentionAtCaret(input) {
  if (!input || input.selectionStart !== input.selectionEnd) return null;
  const value = String(input.value || "");
  const cursor = Number(input.selectionStart);
  if (!Number.isFinite(cursor) || cursor <= 0) return null;
  const start = value.lastIndexOf("@", cursor - 1);
  if (start < 0) return null;
  const query = value.slice(start + 1, cursor);
  if (/[\s@]/.test(query)) return null;
  let end = cursor;
  while (end < value.length && !/[\s@]/.test(value[end])) end += 1;
  return { open: true, start, end, query };
}

function syncAssigneeMention(input = renameInput.value) {
  if (
    !renaming.value
    || !isTask.value
    || renameComposing
    || props.nodeRename?.saving
    || props.renameMetaSaving
  ) {
    closeAssigneeMention();
    return;
  }
  const nextMention = mentionAtCaret(input);
  if (!nextMention) {
    closeAssigneeMention();
    return;
  }
  assigneeMention.value = nextMention;
  nextTick(() => assigneeMentionPicker.value?.updateMenuPosition?.());
}

function updateAssigneeMentionActive(payload = {}) {
  assigneeMentionListboxId.value = String(payload.listboxId || "");
  assigneeMentionActiveId.value = String(payload.activeId || "");
}

function cancelAssigneeMention(options = {}) {
  closeAssigneeMention();
  if (options?.restoreFocus === false) return;
  nextTick(() => renameInput.value?.focus?.({ preventScroll: true }));
}

function commitAssigneeMention(assignmentValue) {
  if (!assigneeMentionOpen.value) return;
  const mention = assigneeMention.value;
  const originalContent = String(renameInput.value?.value ?? props.nodeRename?.value ?? "");
  let removalStart = mention.start;
  if (
    removalStart > 0
    && /[ \t]/.test(originalContent[removalStart - 1])
    && (mention.end >= originalContent.length || /\s/.test(originalContent[mention.end]))
  ) removalStart -= 1;
  const content = `${originalContent.slice(0, removalStart)}${originalContent.slice(mention.end)}`;
  closeAssigneeMention();
  emit("node-assignee-mention-select", {
    assignmentValue,
    content,
    originalContent,
    entityId: renameEntityId.value,
    nodeId: selectableId.value,
    node: source.value,
  });
}

function handleNodeRenameSelectionChange(event) {
  if (!renameComposing && !event.isComposing) syncAssigneeMention(event.currentTarget);
}

function syncNodeRenameLineCount(input = renameInput.value) {
  if ((!isTask.value && !isCategoryLike.value) || !input) return;
  // Task titles edit inside their existing heading. The original text keeps
  // its space; long drafts scroll until saved, without moving other fields.
  if (isTask.value) { reportNodeMetrics(); return; }
  const previousHeight = input.style.height;
  const previousMinHeight = input.style.minHeight;
  const previousMaxHeight = input.style.maxHeight;
  const previousFlexBasis = input.style.flexBasis;
  const previousFlexShrink = input.style.flexShrink;
  const previousWidth = input.style.width;
  if (quickCreatingTextNode.value) {
    const borderInlineWidth = observedNode
      ? Math.max(0, observedNode.offsetWidth - observedNode.clientWidth)
      : 0;
    input.style.width = `${Math.max(1, preferredAdaptiveNodeWidth() - borderInlineWidth)}px`;
    input.style.flexShrink = "0";
  }
  input.style.height = "0px";
  input.style.minHeight = "0px";
  input.style.maxHeight = "none";
  if (isTask.value) input.style.flexBasis = "0px";
  const styles = window.getComputedStyle(input);
  const lineHeight = Number.parseFloat(styles.lineHeight) || 18;
  const paddingTop = Number.parseFloat(styles.paddingTop) || 0;
  const paddingBottom = Number.parseFloat(styles.paddingBottom) || 0;
  const contentHeight = quickCreatingTextNode.value && !String(input.value || "")
    ? lineHeight
    : Math.max(lineHeight, input.scrollHeight - paddingTop - paddingBottom);
  input.style.height = previousHeight;
  input.style.minHeight = previousMinHeight;
  input.style.maxHeight = previousMaxHeight;
  input.style.flexBasis = previousFlexBasis;
  input.style.flexShrink = previousFlexShrink;
  input.style.width = previousWidth;
  const minimumLines = isTask.value && !titleOnlyTask.value && !detailSummary.value ? 2 : 1;
  const maximumLines = isTask.value ? (detailSummary.value ? 16 : 17) : 10;
  const nextLines = Math.min(
    maximumLines,
    Math.max(minimumLines, Math.ceil(contentHeight / lineHeight)),
  );
  renameMeasuredLines.value = nextLines;
  if (observedNode) {
    observedNode.style.setProperty("--mind-node-editor-text-height", `${nextLines * lineHeight}px`);
    reportNodeMetrics();
  }
}

let measurementRequest = null;
let measureEditor = false;
function scheduleNodeMeasurement(editor = false) {
  measureEditor ||= editor;
  if (measurementRequest !== null) return;
  // Input, post watchers and ResizeObserver may report the same change.
  // Measure once after Vue has patched the editor, at the next paint boundary.
  measurementRequest = requestAnimationFrame(() => {
    measurementRequest = null;
    const resizeEditor = measureEditor;
    measureEditor = false;
    if (resizeEditor && renameEditorVisible.value && renameInput.value?.isConnected) syncNodeRenameLineCount();
    else reportNodeMetrics();
  });
}

function requestNodeRenameSave(reason = "submit") {
  if (
    props.nodeRename?.saving
    || props.renameMetaOpen
    || props.renameMetaSaving
    || assigneeMentionOpen.value
  ) return;
  emit("node-rename-save", { reason });
}

function saveNodeRename(event) {
  event?.preventDefault?.();
  if (event?.type === "submit" && document.activeElement !== renameInput.value) return;
  requestNodeRenameSave();
}

function cancelNodeRename({ restoreFocus = false } = {}) {
  if (props.nodeRename?.saving) return;
  emit("node-rename-cancel", { restoreFocus });
}

function nodeRenameShortcutReason(event) {
  if (
    !["Tab", "Enter"].includes(event.key)
    || event.repeat
    || renameComposing
    || event.isComposing
    || event.keyCode === 229
    || event.altKey
    || event.ctrlKey
    || event.metaKey
    || event.shiftKey
  ) return "";
  return event.key === "Tab" ? "tab" : "enter";
}

function handleNodeRenameKeydown(event) {
  event.stopPropagation();
  if (renameComposing || event.isComposing || event.keyCode === 229) return;
  if (props.variant === "detail" && event.key === "Enter" && event.shiftKey) return;
  if (
    assigneeMentionOpen.value
    && assigneeMentionPicker.value?.handleExternalKeydown?.(event)
  ) return;
  if (event.key === "Escape") {
    event.preventDefault();
    cancelNodeRename({ restoreFocus: true });
    return;
  }
  const shortcutReason = nodeRenameShortcutReason(event);
  if (shortcutReason) {
    event.preventDefault();
    requestNodeRenameSave(shortcutReason);
    return;
  }
  if (
    ["Tab", "Enter"].includes(event.key)
    && event.repeat
    && !event.altKey
    && !event.ctrlKey
    && !event.metaKey
    && !event.shiftKey
  ) {
    event.preventDefault();
    return;
  }
  if (
    event.key === "Enter"
    && !renameComposing
    && !event.isComposing
    && event.keyCode !== 229
  ) {
    event.preventDefault();
    saveNodeRename();
  }
}

function commitNodeRenameBlur(input) {
  if (!input?.isConnected || !renaming.value || props.nodeRename?.saving || props.renameMetaOpen || props.renameMetaSaving) return;
  // Ordinary labels may be empty, including newly created labels. Business
  // task titles and fixed/root names keep their required-value validation.
  if (source.value.textDocumentNode || props.nodeRename?.allowEmpty
    || (quickCreating.value && props.nodeRename?.kind === "category" && !props.nodeRename?.manualArchive)
    || String(props.nodeRename?.value ?? "").trim()) requestNodeRenameSave("blur");
  else cancelNodeRename();
}

async function handleNodeRenameBlur(event) {
  const input = event.currentTarget;
  // Keyboard/programmatic focus can blur the title before the date's focus
  // event reaches the workspace and its metadata flag is rendered back down.
  if (event.relatedTarget?.matches?.(".mind-node-native-date-input")
    && input?.closest(".mind-node")?.contains(event.relatedTarget)) return;
  await nextTick();
  if (!input?.isConnected || !renaming.value || props.nodeRename?.saving || props.renameMetaSaving) return;
  // Metadata editing temporarily moves focus outside the title textarea. Keep
  // the inline editor alive until the owner/date popover restores focus.
  if (props.renameMetaOpen) return;
  if (renameComposing) {
    pendingRenameBlurInput = input;
    return;
  }
  commitNodeRenameBlur(input);
}

function handleNodeRenameCompositionStart() {
  renameComposing = true;
  pendingRenameBlurInput = null;
}

async function handleNodeRenameCompositionEnd(event) {
  renameComposing = false;
  updateNodeRename(event);
  const input = pendingRenameBlurInput;
  pendingRenameBlurInput = null;
  if (!input) return;
  await nextTick();
  if (props.renameMetaOpen || props.renameMetaSaving) return;
  if (document.activeElement !== input) commitNodeRenameBlur(input);
}

function handleNodePointerDown(event) {
  if (source.value.optimisticPending) { event.preventDefault(); event.stopPropagation(); return; }
  if (fixedRoot.value && source.value.canMoveDepartment !== true) {
    if (event.button === 0) event.stopPropagation();
    return;
  }
  if (!selectableId.value || event.button !== 0) return;
  // Every selectable card owns its primary-button gesture. This keeps a
  // read-only card clickable instead of letting the canvas turn it into a pan.
  event.stopPropagation();
  if (!canDrag.value) {
    // A read-only node has no drag session to suppress native text selection.
    // Keep keyboard focus while preventing a held pointer from selecting the map.
    if (event.cancelable) event.preventDefault();
    event.currentTarget?.focus?.({ preventScroll: true });
    return;
  }
  emit("drag-start", event, props.layoutNode);
}

function beginNodeMetaEdit(event, field) {
  if (field === "assignee" && !taskPermissionsMatchMode(source.value)) return;
  if (field === "assignee" && !renaming.value && isUnassignedTask(source.value)
    && source.value.canTransferTask === true && !source.value.cardActionsSuppressed) {
    event.preventDefault();
    event.stopPropagation();
    requestCardAction({ action: "transfer", trigger: event.currentTarget });
    return;
  }
  if (
    !canEditTaskMetadata.value
    || props.renameMetaSaving
  ) return;
  event.preventDefault();
  event.stopPropagation();
  const rect = event.currentTarget?.getBoundingClientRect?.();
  emit("node-meta-edit", {
    field,
    entityId: renameEntityId.value,
    nodeId: selectableId.value,
    node: source.value,
    trigger: event.currentTarget,
    anchor: rect
      ? { left: rect.left, top: rect.top, right: rect.right, bottom: rect.bottom, width: rect.width, height: rect.height }
      : null,
  });
}

function togglePlanningHorizon(event) {
  if (!canTogglePlanningHorizon.value || planningHorizonToggleDisabled.value) return;
  emit("node-meta-edit", {
    field: "planningHorizon",
    phase: "commit",
    value: source.value.planningHorizon === "long" ? "short" : "long",
    entityId: renameEntityId.value,
    nodeId: selectableId.value,
    node: source.value,
    trigger: event.currentTarget,
  });
}

function toggleCompletionConfirmation(event) {
  if (!canToggleCompletionConfirmation.value || planningHorizonToggleDisabled.value) return;
  emit("node-meta-edit", {
    field: "completionConfirmationRequired",
    phase: "commit",
    value: !completionConfirmationRequired.value,
    entityId: renameEntityId.value,
    nodeId: selectableId.value,
    node: source.value,
    trigger: event.currentTarget,
  });
}

function inlineAssigneePayload(phase, value = "") {
  return {
    field: "assignee",
    phase,
    value,
    entityId: renameEntityId.value,
    nodeId: selectableId.value,
    node: source.value,
  };
}

function commitInlineAssignee(value) {
  if (cardAssignment.value) return cardAssignmentController.select(value);
  emit("node-meta-edit", inlineAssigneePayload("commit", value));
}

function cancelInlineAssignee(options = {}) {
  if (cardAssignment.value) return cardAssignmentController.cancel(options);
  emit("node-meta-edit", {
    ...inlineAssigneePayload("cancel"),
    restoreFocus: options?.restoreFocus !== false,
  });
}

function nativeDateEditPayload(event, phase, value = undefined) {
  const trigger = event.currentTarget;
  const rect = trigger?.getBoundingClientRect?.();
  return {
    field: trigger?.dataset.dateField === "startDate" ? "startDate" : "estimatedCompletionDate",
    phase,
    value,
    entityId: renameEntityId.value,
    nodeId: selectableId.value,
    node: source.value,
    trigger,
    anchor: rect
      ? { left: rect.left, top: rect.top, right: rect.right, bottom: rect.bottom, width: rect.width, height: rect.height }
      : null,
  };
}

function beginNativeDateEdit(event) {
  if (
    !canEditTaskMetadata.value
    || props.renameMetaSaving
  ) return;
  emit("node-meta-edit", nativeDateEditPayload(event, "open"));
}

function commitNativeDateEdit(event) {
  emit("node-meta-edit", nativeDateEditPayload(event, "commit", event.currentTarget.value));
}

function blurNativeDateEdit(event) {
  emit("node-meta-edit", nativeDateEditPayload(event, "blur"));
}

function openContextMenu(event, surface = "node") {
  if (!props.contextMenuEnabled || source.value.timelineUnavailable || creatingPending.value) return;
  const trigger = event.currentTarget;
  const rect = trigger?.getBoundingClientRect?.();
  const keyboardRequest = !Number.isFinite(event.clientX)
    || !Number.isFinite(event.clientY)
    || (event.detail === 0 && event.clientX === 0 && event.clientY === 0);
  emit("context-menu", {
    id: selectableId.value || source.value.id,
    node: source.value,
    childCount: props.layoutNode.childCount,
    expanded: props.layoutNode.expanded,
    clientX: keyboardRequest && rect ? rect.left + Math.min(rect.width, 28) : event.clientX,
    clientY: keyboardRequest && rect ? rect.top + Math.min(rect.height, 28) : event.clientY,
    keyboardRequest,
    surface,
    trigger,
  });
}

function openBranchContextMenu(event) {
  if (!branchMenuAvailable.value) return;
  openContextMenu(event, "branch");
}

function handleCollapsePointerDown(event) {
  if (event.button === 0) event.stopPropagation();
}

function handleContextMenuKeydown(event) {
  if (event.key !== "ContextMenu" && !(event.shiftKey && event.key === "F10")) return;
  event.preventDefault();
  event.stopPropagation();
  openContextMenu(event);
}

function handleTaskCardKeydown(event) {
  if (event.target !== event.currentTarget) return;
  if (props.variant === "detail" && ["Enter", "F2"].includes(event.key)) {
    beginNodeRename(event);
    return;
  }
  if (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10")) {
    handleContextMenuKeydown(event);
    return;
  }
  if (!["Enter", " "].includes(event.key)) return;
  // A selected card uses the canvas's existing Enter shortcut to create a
  // sibling. Only consume Enter when keyboard focus first selects the card.
  if (event.key === "Enter" && selected.value) return;
  event.preventDefault();
  event.stopPropagation();
  selectNode(event);
}

function requestCardAction({ action, trigger }) {
  if (cardDrawerBusy.value || (action === "progress" ? !canRegisterTaskFromCard(source.value)
    : !taskCardActions(source.value).some(item => item.action === action))) return;
  emit(action === "accepted" ? "task-accept" : "task-complete", {
    action,
    nodeId: selectableId.value,
    taskId: renameEntityId.value,
    node: source.value,
    trigger,
  });
}

function reportNodeMetrics(entry = null) {
  if (!observedNode || fixedWidthCard.value) return;
  const borderBoxSize = Array.isArray(entry?.borderBoxSize)
    ? entry.borderBoxSize[0]
    : entry?.borderBoxSize;
  const measuredHeight = Math.min(
    maximumHeight.value,
    borderBoxSize?.blockSize || observedNode.offsetHeight,
  );
  if (!Number.isFinite(measuredHeight) || measuredHeight <= 0) return;
  const borderInlineWidth = Math.max(0, observedNode.offsetWidth - observedNode.clientWidth);
  const retainReadOnlyWidth = renaming.value && !quickCreating.value;
  const preferredWidth = sizeAdaptive.value && !retainReadOnlyWidth
    ? preferredAdaptiveNodeWidth(borderInlineWidth)
    : props.layoutNode.width;
  const measuredWidth = Math.min(
    TREE_LAYOUT.maxNodeWidth,
    Math.max(minimumWidth.value, Math.ceil(preferredWidth)),
  );
  if (props.flowLayout) flowWidth.value = measuredWidth;
  const errorBottom = renaming.value && renameError.value
    ? renameError.value.offsetTop + renameError.value.offsetHeight
    : measuredHeight;
  emit("node-resize", {
    id: props.layoutNode.id,
    width: measuredWidth,
    defaultWidth: props.layoutNode.defaultWidth,
    minimumWidth: minimumWidth.value,
    height: Math.max(minimumHeight.value, Math.ceil(measuredHeight)),
    minimumHeight: minimumHeight.value,
    afterHeight: Math.max(0, Math.ceil(errorBottom - measuredHeight)),
    renaming: renameEditorVisible.value,
  });
}

function preferredAdaptiveNodeWidth(borderInlineWidth = null) {
  const borderWidth = borderInlineWidth === null
    ? Math.max(0, (observedNode?.offsetWidth || 0) - (observedNode?.clientWidth || 0))
    : borderInlineWidth;
  return Math.min(
    TREE_LAYOUT.maxNodeWidth,
    Math.max(
      minimumContentWidth.value,
      Math.ceil(
        (nodeWidthProbe.value?.scrollWidth || minimumContentWidth.value)
        + borderWidth
        + ADAPTIVE_NODE_WIDTH_BUFFER,
      ),
    ),
  );
}

function observeNode(element) {
  cardAnchor.value = element;
  if (observedNode === element) return;
  nodeResizeObserver?.disconnect();
  observedNode = element;
  if (!element) return;

  if (!fixedWidthCard.value && (isCategoryLike.value || isTask.value) && typeof ResizeObserver !== "undefined") {
    nodeResizeObserver ||= new ResizeObserver((entries) => {
      const entry = entries.find((item) => item.target === observedNode);
      reportNodeMetrics(entry);
    });
    nodeResizeObserver.observe(element);
  }
  nextTick(reportNodeMetrics);
}

function focusAndSelectRenameInput() {
  const input = renameInput.value;
  if (!input || props.nodeRename?.saving) return;
  input.focus({ preventScroll: true });
  if (source.value.textDocumentNode && props.nodeRename?.selection === "end") {
    input.setSelectionRange(input.value.length, input.value.length);
  } else input.select();
  // Keep the whole value selected while opening the editor, but show the
  // final visible lines so long titles start at their most recent content.
  input.scrollTop = input.scrollHeight;
  requestAnimationFrame(() => {
    if (renameInput.value === input && input.isConnected && !props.nodeRename?.saving) {
      input.scrollTop = input.scrollHeight;
    }
  });
}

watch(renameEditorVisible, async (active) => {
  if (!active) {
    closeAssigneeMention();
    renameMeasuredLines.value = 0;
    renameComposing = false;
    pendingRenameBlurInput = null;
    return;
  }
  await nextTick();
  scheduleNodeMeasurement(true);
  focusAndSelectRenameInput();
  const initialInput = props.nodeRename?.initialInput;
  if (typeof initialInput === "string" && renameInput.value) {
    // A native edit (rather than assigning textarea.value) makes Ctrl+Z
    // restore the original selected text, including the first typed letter.
    const input = renameInput.value;
    if (!document.execCommand("insertText", false, initialInput)) {
      input.setRangeText(initialInput, 0, input.value.length, "end");
      emit("node-rename-input", input.value);
    }
    scheduleNodeMeasurement(true);
  }
}, { immediate: true, flush: "post" });

watch(
  () => (renaming.value ? Number(props.nodeRename?.selectAllRequest || 0) : 0),
  async (request, previousRequest) => {
    if (!request || request === previousRequest) return;
    await nextTick();
    focusAndSelectRenameInput();
  },
  { flush: "post" },
);

watch(
  () => (renaming.value
    ? [props.nodeRename?.value, props.nodeRename?.saving, props.nodeRename?.error]
    : null),
  (renameState) => {
    if (!renameState) return;
    scheduleNodeMeasurement(true);
  },
  { flush: "post" },
);

watch(
  [
    () => source.value.title,
    () => detailSummary.value?.text,
    () => detailSummary.value?.hasImage,
    () => renaming.value ? props.nodeRename?.value : "",
    workflowStateLabel,
    () => actualCompletionDate.value?.label,
    planningHorizonLabel,
    ownerLabel,
    taskSourceName,
    cardPrimaryActions,
    canShowCardDrawer,
    dateLabel,
    () => deadlineBadge.value?.label,
    () => props.showTaskWorkflowState,
    () => props.showTaskPlanningHorizon,
    () => props.showTaskSource,
    () => props.suppressWorkflowLabel,
    () => props.showTaskAssignee,
    () => props.showTaskEstimatedCompletionDate,
  ],
  () => scheduleNodeMeasurement(),
  { flush: "post" },
);

onBeforeUnmount(() => {
  if (measurementRequest !== null) cancelAnimationFrame(measurementRequest);
  nodeResizeObserver?.disconnect();
  observedNode = null;
  renameComposing = false;
  pendingRenameBlurInput = null;
  closeAssigneeMention();
});
</script>

<template>
  <div
    class="mind-node-position"
    :class="{ 'is-pool-node': variant === 'pool', 'is-detail-node': variant === 'detail', 'is-compact-card': compactCard, 'has-process-unread': Boolean(unreadProcessCount), 'is-flow-layout': flowLayout, 'kind-category': isCategory, 'is-selected': selected, 'is-renaming': renameEditorVisible, 'is-drag-source': dragging, 'is-cut-pending': cutPending, 'is-detail-focus': detailFocused, 'has-linked-locations': Boolean(occurrenceBadge), 'has-deadline-badge': Boolean(deadlineBadge), 'is-acceptance-highlighted': acceptanceHighlighted }"
    :style="positionStyle"
    :data-cut-state="cutPending ? 'pending' : undefined"
    :data-is-reference="occurrenceBadge ? 'true' : undefined"
    :data-deadline-state="deadlineBadge?.tone"
    :data-search-state="searchState || undefined"
    :data-search-current="searchCurrent ? 'true' : undefined"
    :data-acceptance-highlighted="acceptanceHighlighted ? 'true' : undefined"
    :data-branch-side="layoutNode.side || undefined"
    :data-view-mode="source.taskViewMode || undefined"
    :data-plan-horizon="source.timelineSelectionRoot && source.timelinePlanHorizon && source.taskViewMode !== 'list' ? 'true' : undefined"
  >
    <div
      v-if="sizeAdaptive && !fixedWidthCard"
      ref="nodeWidthProbe"
      class="mind-node-width-probe"
      :class="isTask ? 'is-task' : 'is-category'"
      aria-hidden="true"
    >
      <span class="mind-node-width-probe-title">
        <span v-if="isTask" class="mind-node-width-probe-completion" />
        <strong>{{ renaming ? nodeRename.value : source.title }}</strong>
      </span>
      <span v-if="isTask" class="mind-node-width-probe-meta">
        <TaskApprovalToggle v-if="showTaskPlanningHorizon" :required="completionConfirmationRequired" />
        <span v-if="showTaskPlanningHorizon" class="mind-task-width-probe-chip">{{ planningHorizonLabel }}</span>
        <span v-if="showTaskWorkflowState && !suppressWorkflowLabel" class="mind-task-width-probe-chip">{{ workflowStateLabel }}</span>
        <span v-if="actualCompletionDate" class="mind-task-completed-date">{{ actualCompletionDate.label }}</span>
        <span v-if="showTaskAssignee" class="mind-node-width-probe-owner"><i />{{ ownerLabel }}</span>
        <span v-if="showTaskEstimatedCompletionDate" class="mind-node-width-probe-dates">{{ dateLabel }}</span>
        <span v-if="deadlineBadge" class="mind-node-width-probe-deadline">{{ deadlineBadge.label }}</span>
      </span>
      <span v-if="isTask && (taskSourceName || cardPrimaryActions.length)" class="mind-node-width-probe-meta">
        <span v-if="taskSourceName">来源：{{ taskSourceDisplayLabel(taskSourceName) }}</span>
        <span v-for="item in cardPrimaryActions" :key="item.action" class="mind-node-width-probe-action">{{ item.label }}</span>
      </span>
    </div>

    <TaskUnreadBadge v-if="unreadProcessCount && variant !== 'pool'" class="mind-node-unread-badge"
      :count="unreadProcessCount" data-testid="task-process-unread-badge" />

    <form
      v-if="renameEditorVisible && !isTask"
      :ref="observeNode"
      class="mind-node mind-node-rename"
      :class="[nodeClasses, { 'is-saving': nodeRename.saving, 'has-error': nodeRename.error }]"
      :style="renameEditorStyle"
      :data-node-id="selectableId"
      :data-node-kind="renameKind"
      :data-task-group="source.timelineTaskGroup || undefined"
      :data-entity-id="renameEntityId || undefined"
      :data-quick-create="source.quickCreate ? 'true' : undefined"
      :data-projection-root-id="source.projectionRootId || undefined"
      :data-tree-namespace="source.treeNamespaceKey || undefined"
      :aria-label="deadlineBadge ? `${renameFieldLabel}编辑，${deadlineBadge.description}` : `${renameFieldLabel}编辑`"
      :aria-busy="nodeRename.saving ? 'true' : undefined"
      autocomplete="off"
      novalidate
      @submit.prevent="saveNodeRename"
      @pointerdown.capture="preserveNodeRenameFocus"
      @pointerdown.stop
      @click.stop
      @dblclick.stop
      @contextmenu.stop.prevent
    >
      <label class="sr-only" for="task-tree-node-name">{{ renameFieldLabel }}</label>
      <textarea
        id="task-tree-node-name"
        ref="renameInput"
        class="mind-node-rename-input"
        :data-ai-field="renameAiField"
        data-node-editor="name"
        :data-node-kind="renameKind"
        :data-entity-id="renameEntityId || undefined"
        :data-quick-create="quickCreating ? 'true' : undefined"
        name="taskTreeNodeName"
        :rows="isTask ? taskRenameLineCount : categoryRenameLineCount"
        autocomplete="off"
        :aria-label="renameFieldLabel"
        :aria-describedby="renameErrorId"
        :aria-invalid="nodeRename.error ? 'true' : undefined"
        :aria-busy="nodeRename.saving ? 'true' : undefined"
        :aria-autocomplete="assigneeMentionOpen ? 'list' : undefined"
        :aria-expanded="assigneeMentionOpen ? 'true' : undefined"
        :aria-controls="assigneeMentionOpen ? assigneeMentionListboxId || undefined : undefined"
        :aria-activedescendant="assigneeMentionOpen ? assigneeMentionActiveId || undefined : undefined"
        :readonly="nodeRename.saving || renameMetaSaving"
        :value="nodeRename.value"
        @input="updateNodeRename"
        @select="handleNodeRenameSelectionChange"
        @compositionstart="handleNodeRenameCompositionStart"
        @compositionend="handleNodeRenameCompositionEnd"
        @keydown="handleNodeRenameKeydown"
        @blur="handleNodeRenameBlur"
      ></textarea>
    </form>

    <div
      v-else-if="selectableId && isTask"
      :ref="observeNode"
      class="mind-node mind-node-task-composite"
      :class="[nodeClasses, { 'is-task-title-editing': renameEditorVisible, 'has-error': renameEditorVisible && nodeRename.error, 'has-acceptance-drawer': canShowCardDrawer }]"
      role="group"
      :tabindex="source.optimisticPending ? -1 : 0"
      :aria-label="selected ? `${nodeLabel}，已选中` : nodeLabel"
      :aria-current="detailFocused ? 'location' : undefined"
      :aria-grabbed="canDrag ? dragging : undefined"
      :aria-haspopup="creatingPending || !contextMenuEnabled ? undefined : 'menu'"
      :aria-busy="creatingPending || (renameEditorVisible && nodeRename.saving) ? 'true' : undefined"
      :data-entity-id="renameEntityId || undefined"
      :data-quick-create="source.quickCreate ? 'true' : undefined"
      :data-node-id="selectableId"
      :data-projection-root-id="source.projectionRootId || undefined"
      :data-tree-namespace="source.treeNamespaceKey || undefined"
      :data-detail-focus="detailFocused ? 'true' : undefined"
      :data-drag-enabled="canDrag ? 'true' : undefined"
      :data-workflow-color="workflowColorMuted ? 'muted' : 'active'"
      :data-task-group="source.timelineTaskGroup || undefined"
      @pointerdown.capture="preserveNodeRenameFocus"
      @pointerdown="renameEditorVisible ? $event.stopPropagation() : handleNodePointerDown($event)"
      @click.stop="!renameEditorVisible && selectNode($event)"
      @dblclick="!renameEditorVisible && beginNodeRename($event)"
      @contextmenu.stop.prevent="!renameEditorVisible && openContextMenu($event)"
      @keydown="handleTaskCardKeydown"
    >
      <TaskReferenceCorner v-if="occurrenceBadge && variant !== 'pool'" />
      <div class="mind-node-content">
        <div class="mind-node-heading">
          <span
            class="mind-task-stage-indicator"
            :class="{ 'is-unassigned': workflowDisplayMeta.value === 'unassigned' }"
            role="img"
            :aria-label="workflowStateLabel"
            :data-workflow-state="workflowDisplayMeta.value"
            v-task-hover-hint="workflowStateLabel"
          >
            <component :is="TASK_STAGE_ICONS[workflowDisplayMeta.value]" :size="12" :stroke-width="2" aria-hidden="true" />
          </span>
          <div class="mind-node-title-slot" :class="{ 'is-editing': renameEditorVisible }">
            <strong class="mind-node-title" :aria-hidden="renameEditorVisible ? 'true' : undefined">{{ quickCreating && renameEditorVisible ? nodeRename.value || '\u200b' : source.title }}</strong>
            <textarea
              v-if="renameEditorVisible"
              :id="variant === 'detail' ? 'task-detail-title' : 'task-tree-node-name'"
              ref="renameInput"
              class="mind-node-rename-input mind-node-task-title-input"
              :data-ai-field="renameAiField"
              data-node-editor="name"
              :data-node-kind="renameKind"
              :data-entity-id="renameEntityId || undefined"
              :data-quick-create="quickCreating ? 'true' : undefined"
              name="taskTreeNodeName"
              :rows="taskRenameLineCount"
              autocomplete="off"
              :aria-label="renameFieldLabel"
              :aria-describedby="renameErrorId"
              :aria-invalid="nodeRename.error ? 'true' : undefined"
              :aria-busy="nodeRename.saving ? 'true' : undefined"
              :aria-autocomplete="assigneeMentionOpen ? 'list' : undefined"
              :aria-expanded="assigneeMentionOpen ? 'true' : undefined"
              :aria-controls="assigneeMentionOpen ? assigneeMentionListboxId || undefined : undefined"
              :aria-activedescendant="assigneeMentionOpen ? assigneeMentionActiveId || undefined : undefined"
              :readonly="nodeRename.saving || renameMetaSaving"
              :value="nodeRename.value"
              @pointerdown.stop @click.stop @dblclick.stop @contextmenu.stop.prevent
              @input="updateNodeRename"
              @select="handleNodeRenameSelectionChange"
              @compositionstart="handleNodeRenameCompositionStart"
              @compositionend="handleNodeRenameCompositionEnd"
              @keydown="handleNodeRenameKeydown"
              @blur="handleNodeRenameBlur"
            ></textarea>
          </div>
          <TaskUnreadBadge v-if="unreadProcessCount && variant === 'pool'" class="mind-node-unread-badge"
            :count="unreadProcessCount" data-testid="task-process-unread-badge" />
          <TaskCardProgressButton v-if="canRegisterTask" :title="source.title" :disabled="cardDrawerBusy"
            :suppressed="cardDrawerSuppressed || dragging"
            @click="requestCardAction({ action: 'progress', trigger: $event.currentTarget })" />
        </div>
        <InlineAssigneePicker
          v-if="assigneeMentionOpen"
          ref="assigneeMentionPicker"
          :options="assigneeOptions"
          :current-value="inlineMetaEditor.originalAssignmentValue || inlineMetaEditor.assignmentValue || ''"
          :external-query="assigneeMention.query"
          :anchor-element="renameInput"
          :saving="renameMetaSaving"
          :max-visible-options="5"
          :menu-width="148"
          menu-only
          aria-label="分配负责人"
          @active-change="updateAssigneeMentionActive"
          @select="commitAssigneeMention"
          @cancel="cancelAssigneeMention"
        />
        <p v-if="source.dailyWorkReasons?.length" class="mind-node-detail-summary" data-ai-field="task.daily-work.reasons">
          {{ source.dailyWorkReasons.join(' · ') }}
        </p>
        <p v-if="detailSummary" class="mind-node-detail-summary">
          <span v-if="detailSummary.hasImage" class="mind-node-summary-image">图片</span>
          <span v-if="detailSummary.text" class="mind-node-summary-text">{{ detailSummary.text }}</span>
        </p>
        <div v-if="taskInformationVisible" class="mind-node-details">
          <div v-if="showTaskAssignee || showTaskEstimatedCompletionDate || showTaskPlanningHorizon || (showTaskWorkflowState && !suppressWorkflowLabel) || actualCompletionDate" class="mind-node-meta-row">
            <template v-if="showTaskPlanningHorizon">
              <TaskApprovalToggle :required="completionConfirmationRequired" :editable="canToggleCompletionConfirmation"
                :disabled="planningHorizonToggleDisabled" :read-only-reason="completionConfirmationReadOnlyReason"
                data-node-meta="completion-confirmation"
                :data-ai-action="canToggleCompletionConfirmation ? 'task.tree.task.completion-confirmation.toggle' : undefined"
                @toggle="toggleCompletionConfirmation" />
              <button v-if="canTogglePlanningHorizon" type="button"
                class="mind-task-planning-horizon mind-task-planning-toggle"
                :class="{ 'is-long': source.planningHorizon === 'long' }"
                data-node-meta="planning-horizon" data-ai-action="task.tree.task.planning-horizon.toggle"
                :aria-label="`切换任务周期，当前${planningHorizonLabel}，点击改为${source.planningHorizon === 'long' ? '短期' : '长期'}`"
                v-task-hover-hint="`切换为${source.planningHorizon === 'long' ? '短期' : '长期'}`"
                :disabled="planningHorizonToggleDisabled"
                @pointerdown.stop.prevent @keydown.stop @dblclick.stop.prevent
                @click.stop.prevent="togglePlanningHorizon">{{ planningHorizonLabel }}</button>
              <span v-else class="mind-task-planning-horizon" :class="{ 'is-long': source.planningHorizon === 'long' }"
                data-node-meta="planning-horizon" v-task-hover-hint="`任务周期：${planningHorizonLabel}`"
                :aria-label="`任务周期：${planningHorizonLabel}`">{{ planningHorizonLabel }}</span>
            </template>
            <span v-if="showTaskWorkflowState && !suppressWorkflowLabel" class="mind-task-workflow-state"
              :class="`is-${workflowDisplayMeta.tone}`" :title="workflowStateLabel"
              data-node-meta="workflow-state">{{ workflowStateLabel }}</span>
            <span v-if="actualCompletionDate" class="mind-task-completed-date" data-node-meta="actual-completion-date"
              :title="actualCompletionDate.title" :aria-label="actualCompletionDate.title">{{ actualCompletionDate.label }}</span>
            <div v-if="showTaskAssignee || cardAssignment" class="mind-node-owner-slot" :data-owner-label="ownerLabel">
          <template v-if="cardAssignment || (source.canTransferTask !== false && canEditTaskMetadata && (renameEditorVisible || directMetadataEdit || !fixedWidthCard))">
            <div
              v-if="cardAssignment || (showTaskAssignee && assigneeEditing)"
              class="mind-node-detail mind-node-assignee-editor"
              data-node-meta="owner"
              data-inline-assignee-editor
            >
              <Building2 v-if="ownerType === 'department'" :size="11" aria-hidden="true" />
              <UserRound v-else :size="11" aria-hidden="true" />
              <InlineAssigneePicker
                :options="cardAssignment ? cardAssignment.options : assigneeOptions"
                :current-value="cardAssignment ? '' : inlineMetaEditor.originalAssignmentValue || inlineMetaEditor.assignmentValue || ''"
                :current-label="ownerLabel"
                :saving="cardAssignment ? cardAssignment.saving : renameMetaSaving"
                :error="cardAssignment ? cardAssignment.error : inlineMetaEditor.error || ''"
                :input-id="variant === 'detail' ? 'task-detail-inline-assignee' : 'task-inline-meta-assignee'"
                :max-visible-options="5"
                :menu-width="148"
                stable-menu-height
                @select="commitInlineAssignee"
                @cancel="cancelInlineAssignee"
              />
            </div>
            <button
              v-else-if="showTaskAssignee"
              type="button"
              class="mind-node-detail mind-node-meta-trigger"
              data-node-meta="owner"
              data-ai-action="task.tree.task.assignee.edit"
              :aria-label="`修改分配对象，当前${ownerLabel}`"
              v-task-hover-hint="`负责人：${ownerLabel}，点击修改`"
              :disabled="nodeRename.saving || renameMetaSaving"
              @pointerdown.stop.prevent
              @click.stop="beginNodeMetaEdit($event, 'assignee')"
            >
              <Building2 v-if="ownerType === 'department'" :size="11" aria-hidden="true" />
              <UserRound v-else :size="11" aria-hidden="true" /><span class="mind-node-owner-label">{{ ownerLabel }}</span>
            </button>
          </template>
          <template v-else>
            <span v-if="showTaskAssignee" class="mind-node-detail" data-node-meta="owner" v-task-hover-hint="`负责人：${ownerLabel}`">
              <Building2 v-if="ownerType === 'department'" :size="11" aria-hidden="true" />
              <UserRound v-else :size="11" aria-hidden="true" /><span class="mind-node-owner-label">{{ ownerLabel }}</span>
            </span>
          </template>
            </div>
            <span v-if="showTaskEstimatedCompletionDate" class="mind-node-plan-period">
              <TaskNodeDateRange :fields="dateFields" :editable="(directMetadataEdit || !fixedWidthCard) && canEditTaskMetadata"
                :disabled="nodeRename.saving || renameMetaSaving"
                @open="beginNativeDateEdit" @commit="commitNativeDateEdit" @blur="blurNativeDateEdit" />
              <span v-if="deadlineBadge" class="mind-node-deadline-badge" :class="`is-${deadlineBadge.tone}`"
                aria-hidden="true">{{ deadlineBadge.label }}</span>
            </span>
          </div>
          <div v-if="taskSourceName || cardPrimaryActions.length" class="mind-node-source-row">
            <TaskSourceLink v-if="taskSourceName" class="mind-node-source" :node="source" :label="taskSourceName" />
            <span v-if="cardPrimaryActions.length" class="mind-task-primary-actions">
              <TaskCardActionButton v-for="item in cardPrimaryActions" :key="item.action" :item="item" :node="source" primary
                :disabled="cardDrawerBusy" :suppressed="cardDrawerSuppressed || dragging" @action="requestCardAction" />
            </span>
          </div>
        </div>
        <div v-if="source.dailyWorkActions?.length" class="mind-daily-work-actions" role="group" aria-label="提醒处理"
          @pointerdown.stop @dblclick.stop @contextmenu.stop.prevent @keydown.stop>
          <button v-for="action in source.dailyWorkActions" :key="`${action.id}:${action.action}`" type="button"
            :aria-label="`${action.reason}，${action.label}`" :title="action.reason"
            :disabled="workflowSaving || suppressSelect"
            @click.stop="emit('reminder-action', action, $event.currentTarget)">{{ action.label }}</button>
        </div>
        <div v-if="$slots.footer" class="mind-node-footer">
          <slot name="footer" :source-name="taskSourceName" />
        </div>
      </div>
      <TaskCardDrawer v-if="canShowCardDrawer" :node="source" :anchor="cardAnchor"
        :floating="flowLayout || variant !== 'tree'" :selected="selected" :dragging="dragging"
        :suppressed="cardDrawerSuppressed" :busy="cardDrawerBusy" @action="requestCardAction" />
    </div>

    <div
      v-else-if="source.timelineCalendar"
      class="mind-node mind-timeline-calendar mind-timeline-days task-calendar-node"
      :class="nodeClasses"
      :data-node-id="selectableId"
      :aria-label="source.timelineNavigationTitle + '日期导航'"
      tabindex="-1"
      @pointerdown="(event) => { if (event.button === 0) event.stopPropagation(); }"
      @contextmenu.stop.prevent
    >
      <TaskCalendarNavigator :source="source" :viewport-key="viewportKey" :show-personal-task-filters="false"
        :show-plan-horizon="false"
        :drag-active="calendarDragActive" :drop-target="calendarDrop"
        @browse="emit('timeline-calendar-browse', $event)"
        @person="emit('timeline-person-change', $event)"
        @day="!suppressSelect && emit('timeline-day-change', $event)"
        @week="!suppressSelect && emit('timeline-week-change', $event)"
        @memo="!suppressSelect && emit('timeline-memo')"
        @all="!suppressSelect && emit('timeline-all', $event)"
        @all-menu="!suppressSelect && emit('timeline-all')"
        @personal-task-filter-change="!suppressSelect && emit('personal-task-filter-change', $event)"
        @incoming="!suppressSelect && emit('timeline-incoming')"
        @incoming-menu="!suppressSelect && emit('timeline-incoming')"
        @archived="!suppressSelect && emit('timeline-archived')"
        @today="emit('timeline-today')"
        @day-menu="(_event, day) => !suppressSelect && emit('timeline-day-change', { date: day.date })"
        @memo-menu="!suppressSelect && emit('timeline-memo')"
      />
    </div>

    <div v-else-if="source.dailyWorkSelector" :ref="observeNode"
      class="mind-node mind-personal-task-group mind-daily-work-selector" :class="nodeClasses"
      :data-node-id="selectableId" data-fixed-root="true" data-ai-surface="task.daily-work.selector"
      role="group" :aria-label="source.title" tabindex="0"
      @pointerdown="handleNodePointerDown" @click.stop="selectNode" @contextmenu.stop.prevent
      @keydown="handleTaskCardKeydown">
      <strong class="mind-personal-task-title mind-node-title">{{ source.title }}</strong>
      <div class="mind-personal-task-switch mind-daily-work-directions" role="group" aria-label="提醒方向"
        @pointerdown.stop @click.stop @dblclick.stop @contextmenu.stop.prevent @keydown.stop>
        <button v-for="option in source.dailyWorkDirections" :key="option.value" type="button"
          :data-work-pool-target="option.value === 'pool' ? 'personal' : undefined"
          :aria-pressed="source.dailyWorkDirection === option.value"
          :aria-label="`${option.label}，${option.count}${option.unit || '项提醒'}`" :title="`${option.label}：${option.count}${option.unit || '项提醒'}`"
          :disabled="suppressSelect || source.dailyWorkBusy"
          @click="emit('daily-work-direction-change', option.value, source)">
          <span>{{ option.label }}</span>
          <span class="mind-personal-task-count" aria-hidden="true">{{ option.count > 999 ? '999+' : option.count }}</span>
        </button>
      </div>
    </div>

    <div
      v-else-if="source.timelineSelectionRoot && source.timelinePlanHorizon"
      :ref="observeNode"
      class="mind-node mind-personal-task-group mind-plan-root"
      :class="nodeClasses"
      :data-node-id="selectableId"
      data-timeline-selection-root="true"
      data-fixed-root="true"
      :data-root-writable="source.canCreateCategory || source.canCreateTask ? 'true' : 'false'"
      role="group" :aria-label="nodeLabel" tabindex="0"
      @pointerdown="handleNodePointerDown" @click.stop="selectNode"
      @contextmenu.stop.prevent="openContextMenu" @keydown="handleTaskCardKeydown"
    >
      <strong class="mind-personal-task-title mind-node-title">{{ source.title }}</strong>
      <div v-if="source.taskViewMode !== 'list'" class="mind-personal-task-switch mind-plan-horizon" role="group" aria-label="全部任务周期"
        @pointerdown.stop @click.stop @dblclick.stop @contextmenu.stop.prevent @keydown.stop>
        <button v-for="option in PERSONAL_TASK_HORIZONS" :key="option.value" type="button"
          :aria-pressed="source.timelinePlanHorizon === option.value"
          :aria-label="`${option.label}，${source.timelinePlanHorizonCounts?.[option.value] ?? 0}项任务`"
          :title="`${option.label}：${source.timelinePlanHorizonCounts?.[option.value] ?? 0}项任务`"
          @click="!suppressSelect && emit('personal-task-filter-change', { horizon: option.value })">
          <span>{{ option.label }}</span>
          <span class="mind-personal-task-count" aria-hidden="true">{{ (source.timelinePlanHorizonCounts?.[option.value] ?? 0) > 999 ? '999+' : source.timelinePlanHorizonCounts?.[option.value] ?? 0 }}</span>
        </button>
      </div>
    </div>

    <div
      v-else-if="source.personalTaskFilters"
      :ref="observeNode"
      class="mind-node mind-personal-task-filter-root"
      :class="nodeClasses"
      :data-node-id="selectableId"
      data-timeline-selection-root="true"
      data-fixed-root="true"
      :data-root-writable="source.canCreateCategory || source.canCreateTask ? 'true' : 'false'"
      role="group" :aria-label="nodeLabel" tabindex="0"
      @pointerdown="handleNodePointerDown" @click.stop="selectNode"
      @contextmenu.stop.prevent="openContextMenu" @keydown="handleTaskCardKeydown"
    >
      <strong class="mind-personal-task-title mind-node-title">{{ source.title }}</strong>
      <TaskPersonalTaskFilters :filters="source.personalTaskFilters"
        @change="!suppressSelect && emit('personal-task-filter-change', $event)" />
    </div>

    <div
      v-else-if="source.timelineTaskGroupSwitch"
      :ref="observeNode"
      class="mind-node mind-personal-task-group"
      :class="nodeClasses"
      :data-node-id="selectableId"
      data-timeline-selection-root="true"
      :data-task-group="source.timelineTaskGroup"
      data-fixed-root="true"
      :data-root-writable="source.canCreateCategory || source.canCreateTask ? 'true' : 'false'"
      @contextmenu.stop.prevent="openContextMenu"
    >
      <button type="button" class="mind-personal-task-title" :aria-pressed="selected"
        @click.stop="selectNode" @keydown="handleContextMenuKeydown">
        <strong class="mind-node-title">{{ source.title }}</strong>
      </button>
      <div class="mind-personal-task-switch" role="group" :aria-label="`${source.title}状态`"
        @pointerdown.stop @click.stop @dblclick.stop @contextmenu.stop.prevent @keydown.stop>
        <button v-for="option in source.timelineTaskGroupOptions" :key="option.value"
          type="button" :aria-pressed="source.timelineTaskGroup === option.value"
          :aria-label="`${option.label}，${option.count}项任务`"
          :data-personal-task-group="option.value"
          @click="!suppressSelect && emit('personal-task-group-change', option.value)">
          <span>{{ option.label }}</span>
          <span class="mind-personal-task-count" aria-hidden="true">{{ option.count > 999 ? '999+' : option.count }}</span>
        </button>
      </div>
    </div>

    <button
      v-else-if="selectableId"
      :ref="observeNode"
      type="button"
      class="mind-node"
      :class="nodeClasses"
      :aria-label="nodeLabel"
      :disabled="source.timelineUnavailable"
      :aria-disabled="source.timelineUnavailable ? 'true' : undefined"
      :aria-pressed="selected"
      :aria-current="detailFocused ? 'location' : undefined"
      :aria-grabbed="canDrag ? dragging : undefined"
      :aria-haspopup="!creatingPending && (!fixedRoot || source.canCreateCategory || source.canCreateTask) ? 'menu' : undefined"
      :aria-busy="creatingPending ? 'true' : undefined"
      :data-quick-create="source.quickCreate ? 'true' : undefined"
      :data-node-id="selectableId"
      :data-timeline-selection-root="source.timelineSelectionRoot ? 'true' : undefined"
      :data-task-group="source.timelineTaskGroup || undefined"
      :data-task-group-root="source.timelineTaskGroupRoot ? 'true' : undefined"
      :data-projection-root-id="source.projectionRootId || undefined"
      :data-tree-namespace="source.treeNamespaceKey || undefined"
      :data-fixed-root="fixedRoot ? 'true' : undefined"
      :data-root-editable="editableRoot ? 'true' : undefined"
      :data-root-writable="fixedRoot ? (source.canCreateCategory || source.canCreateTask ? 'true' : 'false') : undefined"
      :data-detail-focus="detailFocused ? 'true' : undefined"
      :data-drag-enabled="canDrag ? 'true' : undefined"
      @pointerdown="handleNodePointerDown"
      @click.stop="selectNode"
      @dblclick="beginNodeRename"
      @contextmenu.stop.prevent="openContextMenu"
      @keydown="handleContextMenuKeydown"
    >
      <span v-if="layoutNode.isRoot && !textRoot" class="mind-root-copy">
        <strong :class="{ 'mind-organization-title': organizationNode }" :title="source.title">
          <Building2 v-if="organizationNode" class="mind-organization-icon" aria-hidden="true" />
          <span>{{ source.title }}</span>
        </strong>
        <small v-if="source.dailyWorkStatus" role="status">{{ source.dailyWorkStatus }}</small>
        <small v-else-if="source.subtitle">{{ source.subtitle }}</small>
        <small v-else-if="!source.minimalRoot && !organizationNode" :title="source.meta || undefined">{{ fixedRoot && source.meta ? `${source.meta} · ${layoutNode.childCount} 项` : `${layoutNode.childCount} 个一级节点` }}</small>
      </span>

      <span v-else-if="isCategoryLike" class="mind-node-content mind-category-content">
        <strong class="mind-node-title" :title="source.title">{{ source.title }}</strong>
        <small v-if="source.dailyWorkStatus" class="mind-daily-work-status" role="status">{{ source.dailyWorkStatus }}</small>
      </span>

      <span v-else class="mind-node-content">
        <span class="mind-node-heading">
          <Building2 v-if="organizationNode" class="mind-organization-icon" aria-hidden="true" />
          <strong class="mind-node-title" :title="source.title">{{ source.title }}</strong>
        </span>
        <span class="mind-node-details">
          <span class="mind-node-detail">{{ source.meta || `${layoutNode.childCount} 项` }}</span>
        </span>
      </span>

    </button>

    <div
      v-else
      :ref="observeNode"
      class="mind-node"
      :class="nodeClasses"
      role="group"
      :tabindex="source.optimisticPending ? -1 : 0"
      :aria-label="nodeLabel"
      :aria-haspopup="!fixedRoot || source.canCreateCategory || source.canCreateTask ? 'menu' : undefined"
      :data-node-id="source.id"
      :data-projection-root-id="source.projectionRootId || undefined"
      :data-tree-namespace="source.treeNamespaceKey || undefined"
      :data-fixed-root="fixedRoot ? 'true' : undefined"
      :data-root-editable="editableRoot ? 'true' : undefined"
      :data-root-writable="fixedRoot ? (source.canCreateCategory || source.canCreateTask ? 'true' : 'false') : undefined"
      :data-detail-focus="detailFocused ? 'true' : undefined"
      @contextmenu.stop.prevent="openContextMenu"
      @keydown="handleContextMenuKeydown"
    >
      <TaskReferenceCorner v-if="occurrenceBadge && variant !== 'pool'" />
      <span v-if="layoutNode.isRoot && !textRoot" class="mind-root-copy">
        <strong :class="{ 'mind-organization-title': organizationNode }" :title="source.title">
          <Building2 v-if="organizationNode" class="mind-organization-icon" aria-hidden="true" />
          <span>{{ source.title }}</span>
        </strong>
        <small v-if="source.subtitle">{{ source.subtitle }}</small>
        <small v-else-if="!source.minimalRoot && !organizationNode" :title="source.meta || undefined">{{ fixedRoot && source.meta ? `${source.meta} · ${layoutNode.childCount} 项` : `${layoutNode.childCount} 个一级节点` }}</small>
      </span>
      <span v-else-if="isCategoryLike" class="mind-node-content mind-category-content">
        <strong class="mind-node-title" :title="source.title">{{ source.title }}</strong>
      </span>
      <span v-else class="mind-node-content">
        <span class="mind-node-heading">
          <Building2 v-if="organizationNode" class="mind-organization-icon" aria-hidden="true" />
          <strong class="mind-node-title" :title="source.title">{{ source.title }}</strong>
        </span>
        <span class="mind-node-details">
          <span class="mind-node-detail">{{ source.meta || `${layoutNode.childCount} 项` }}</span>
        </span>
      </span>
    </div>

    <span
      v-if="creatingPending || (renaming && nodeRename.saving)"
      class="mind-node-rename-status"
      role="status"
    >{{ source.quickCreateError ? '保存失败，请在上方重试' : '保存中' }}</span>

    <p
      v-if="renaming && nodeRename.error"
      ref="renameError"
      id="task-tree-node-name-error"
      class="mind-node-rename-error"
      role="alert"
    >{{ nodeRename.error }}</p>

    <p
      v-if="assigneeEditing && inlineMetaEditor.error"
      id="task-tree-assignee-error"
      class="mind-node-inline-meta-error"
      role="alert"
    >{{ inlineMetaEditor.error }}</p>

    <div v-if="dropSide && source.textDocumentNode && source.textRoot" class="mind-root-drop-zones" aria-hidden="true">
      <span v-for="side in ['left', 'right']" :key="side" :data-root-drop-side="side"
        :class="{ 'is-active': dropSide === side, 'is-invalid': dropState === 'invalid' }">{{ side === 'left' ? '向左展开' : '向右展开' }}</span>
    </div>

    <button v-if="source.taskViewMode" type="button" class="mind-view-mode-button"
      :title="source.taskViewMode === 'list' ? '切换为脑图' : '切换为列表'"
      :aria-label="`${source.title}：${source.taskViewMode === 'list' ? '切换为脑图' : '切换为列表'}`"
      :aria-pressed="source.taskViewMode === 'list'" :disabled="viewModeBusy"
      data-ai-action="task.root.view-mode"
      @pointerdown.stop @dblclick.stop @contextmenu.stop.prevent @keydown.stop
      @click.stop="emit('view-mode-change', source.id)">
      <GitBranch v-if="source.taskViewMode === 'list'" :size="16" aria-hidden="true" />
      <List v-else :size="16" aria-hidden="true" />
    </button>

    <button
      v-if="layoutNode.childCount && source.collapsible !== false"
      type="button"
      class="mind-collapse-button"
      :class="{ collapsed: !layoutNode.expanded }"
      :aria-label="layoutNode.expanded ? `收起${source.title}` : `展开${source.title}`"
      :aria-expanded="layoutNode.expanded"
      :aria-description="source.summaryCount != null ? `${source.summaryCount}项任务` : source.textDocumentNode ? `${layoutNode.childCount} 个下级节点` : `下级未完成任务 ${layoutNode.unfinishedTaskCount} 项`"
      :disabled="source.timelineUnavailable"
      :aria-disabled="source.timelineUnavailable ? 'true' : undefined"
      :aria-haspopup="branchMenuAvailable ? 'menu' : undefined"
      data-ai-action="task.node.branch.toggle"
      @pointerdown="handleCollapsePointerDown"
      @contextmenu.stop.prevent="openBranchContextMenu"
      @click.stop="!source.timelineUnavailable && emit('toggle', source.id)"
    >
      <span aria-hidden="true">{{ source.summaryCount ?? (source.textDocumentNode ? layoutNode.childCount : layoutNode.unfinishedTaskCount) }}</span>
    </button>
  </div>
</template>

<style scoped>
.mind-task-planning-toggle { appearance: none; cursor: pointer; }
.mind-task-planning-toggle:hover:not(:disabled) { border-color: currentColor; }
.mind-task-planning-toggle:disabled { cursor: default; }
.mind-node-position {
  --mind-node-owner-editor-width: calc(6em + 14px);
  --mind-node-meta-row-gap: 4px;
  --mind-node-meta-row-height: 17px;
}
.mind-node-position[data-view-mode] { --view-toggle-size: 28px; --view-toggle-inset: 16px; --view-toggle-plan-top: 6px; }
.mind-node-position[data-view-mode] > .mind-node { padding-right: calc(var(--view-toggle-size) + var(--view-toggle-inset)); }
.mind-node-position[data-view-mode][data-plan-horizon] > .mind-node { padding-right: var(--task-group-control-inset); }
.mind-node-position[data-view-mode][data-plan-horizon] .mind-personal-task-title { padding-right: calc(var(--view-toggle-size) + var(--view-toggle-inset) - var(--task-group-control-inset)); }
.mind-node-position[data-view-mode][data-plan-horizon] > .mind-view-mode-button { top: var(--view-toggle-plan-top); transform: none; }
.mind-view-mode-button { position: absolute; right: var(--view-toggle-inset); top: 50%; transform: translateY(-50%); width: var(--view-toggle-size); height: var(--view-toggle-size); display: grid; place-items: center; border: 1px solid var(--task-border); border-radius: 5px; padding: 0; background: var(--task-surface); color: var(--task-muted); cursor: pointer; }
.mind-view-mode-button:hover, .mind-view-mode-button[aria-pressed="true"] { color: var(--task-primary); border-color: var(--task-primary); background: var(--task-primary-soft); }
.mind-view-mode-button:focus-visible { outline: 2px solid var(--task-primary); outline-offset: 2px; }
.mind-view-mode-button:disabled { cursor: default; opacity: .55; }
.mind-view-mode-button { z-index: 2; pointer-events: auto; }
.mind-daily-work-selector > .mind-personal-task-title { text-align: center; }
.mind-daily-work-directions.mind-personal-task-switch { align-self: stretch; flex-direction: column; }
.mind-daily-work-directions.mind-personal-task-switch > button { justify-content: space-between; min-height: 28px; font-size: 12px; }
.mind-daily-work-directions > button:disabled { cursor: default; opacity: .55; }
.mind-daily-work-status { display: block; color: var(--task-muted); font-weight: normal; font-size: 11px; }
.mind-daily-work-actions { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 6px; }
.mind-daily-work-actions button { border: 1px solid var(--task-border); border-radius: 4px; background: var(--task-surface, #fff); color: var(--task-primary); padding: 3px 6px; font: inherit; font-size: 11px; cursor: pointer; }
.mind-daily-work-actions button:hover { background: var(--task-primary-soft); }
.mind-daily-work-actions button:focus-visible { outline: 2px solid var(--task-primary); outline-offset: 2px; }
.mind-node-position.is-flow-layout > .mind-node { height: auto; }
.mind-node-position.is-flow-layout > .mind-node-width-probe { max-width: 100%; overflow: hidden; }
.mind-node-position.is-detail-node > .mind-node.kind-task {
  --detail-node-title-size: 14px;
  --detail-node-title-line-height: 22px;
  --detail-node-title-lines: 3;
  --mind-node-title-lines: var(--detail-node-title-lines);
  --mind-task-padding-top: 14px;
  --mind-task-padding-right: var(--mind-task-padding-top);
  --mind-task-padding-bottom: 10px;
  --mind-task-padding-left: 14px;
  --mind-task-content-gap: 12px;
  --mind-node-meta-row-gap: 6px;
  --mind-node-meta-row-height: 20px;
  --task-approval-size: 24px;
  --task-approval-icon-size: 15px;
}
.is-detail-node .mind-node.kind-task { min-width: 0; }
.is-detail-node .mind-node.kind-task .mind-node-content { max-height: none; }
.is-detail-node .mind-node-title-slot {
  font-size: var(--detail-node-title-size);
  font-weight: 400;
  line-height: var(--detail-node-title-line-height);
}
.is-detail-node .mind-node.kind-task:not(.mind-node-rename) .mind-node-title {
  display: -webkit-box;
  overflow: hidden;
  max-height: calc(var(--detail-node-title-lines) * var(--detail-node-title-line-height));
  -webkit-box-orient: vertical;
  -webkit-line-clamp: var(--detail-node-title-lines);
  font: inherit;
  min-height: var(--detail-node-title-line-height);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.is-detail-node .mind-node-details { font-size: 13px; }
.is-detail-node .mind-node-source-row { flex-wrap: wrap; }
.is-detail-node :is(.mind-task-workflow-state, .mind-task-planning-horizon) {
  height: var(--task-approval-size);
  padding: 0 7px;
  font-size: 12px;
  line-height: 22px;
}
.mind-node-title-slot {
  position: relative;
  display: flex;
  flex: 1;
  min-width: 0;
  align-self: stretch;
  font-size: 13px;
  font-weight: 700;
  line-height: 18px;
}
.mind-node-title-slot.is-editing > .mind-node-title { visibility: hidden; }
.mind-node.kind-task .mind-node-task-title-input {
  position: absolute;
  inset: 0;
  display: block;
  width: 100%;
  height: 100%;
  min-height: 0;
  max-height: 100%;
  border: 0;
  border-radius: 0;
  outline: none;
  padding: 0;
  background: transparent;
  color: var(--task-text);
  font: inherit;
  text-align: left;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  overflow-x: hidden;
  overflow-y: auto;
  resize: none;
  box-shadow: none;
}
.mind-node.is-task-title-editing.has-error { --task-card-outline-color: var(--task-danger); border-color: var(--task-danger); }
.mind-node-position.is-pool-node {
  --pool-node-padding: 10px;
  --pool-node-gap: 8px;
  --pool-node-title-lines: 2;
  --pool-node-title-height: 20px;
  --pool-node-title-size: 13px;
  --pool-node-meta-size: 11px;
  --pool-node-footer-size: 12px;
  --pool-node-radius: 8px;
}
.mind-node-position.is-pool-node.is-compact-card {
  --pool-node-padding: 8px;
  --pool-node-gap: 6px;
  --pool-node-meta-size: 10px;
}
.is-pool-node > .mind-node.kind-task {
  --mind-node-title-lines: var(--pool-node-title-lines);
  --mind-task-content-gap: var(--pool-node-gap);
  --mind-task-padding-top: var(--pool-node-padding);
  --mind-task-padding-right: var(--mind-task-padding-top);
  --mind-task-padding-bottom: calc(var(--pool-node-padding) - 2px);
  --mind-task-padding-left: var(--pool-node-padding);
  --mind-task-meta-offset-x: 0px;
  --mind-task-meta-offset-y: 0px;
  border-radius: var(--pool-node-radius);
}
.is-pool-node > .mind-node.kind-task:not(.is-drag-source) { box-shadow: var(--task-card-inset-border-shadow); }
.is-pool-node .mind-node.kind-task .mind-node-title {
  min-height: var(--pool-node-title-height);
  font-size: var(--pool-node-title-size);
  font-weight: 600;
  line-height: var(--pool-node-title-height);
}
.is-pool-node .mind-node-title-slot {
  font-size: var(--pool-node-title-size);
  font-weight: 600;
  line-height: var(--pool-node-title-height);
}
.is-pool-node .mind-task-stage-indicator { margin-top: 1px; }
.is-pool-node .mind-node-heading > .mind-node-unread-badge { position: static; flex: none; align-self: flex-start; }
.is-pool-node .mind-node.kind-task .mind-node-details {
  justify-content: flex-start;
  flex-wrap: wrap;
  margin-top: 0;
  font-size: var(--pool-node-meta-size);
}
.mind-node.kind-task .mind-node-details {
  justify-content: flex-start;
  flex-wrap: wrap;
  gap: var(--mind-node-meta-row-gap);
  transform: none;
}
.mind-node-meta-row {
  display: flex;
  flex-wrap: wrap;
  flex: 0 0 100%;
  min-width: 0;
  align-items: center;
  justify-content: flex-start;
  gap: var(--mind-node-meta-row-gap);
  min-height: var(--mind-node-meta-row-height);
  white-space: nowrap;
}
.mind-node-owner-slot {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  flex: 0 1 auto;
  margin-left: auto;
  min-width: var(--mind-node-owner-editor-width);
  max-width: 100%;
  height: 16px;
  justify-content: flex-end;
}
.mind-node-owner-slot::before {
  /* Keep a long displayed name's width while the six-character editor is open. */
  content: attr(data-owner-label);
  grid-area: 1 / 1;
  min-width: 0;
  height: 16px;
  padding-left: 14px;
  visibility: hidden;
  overflow: hidden;
  white-space: nowrap;
  pointer-events: none;
}
.mind-node-owner-slot > [data-node-meta="owner"] { grid-area: 1 / 1; justify-self: end; }
.mind-node.kind-task .mind-node-details [data-node-meta="owner"] {
  box-sizing: border-box;
  width: auto;
  height: 16px;
  min-width: 0;
  max-width: 100%;
  flex: 0 0 auto;
  justify-content: flex-end;
  text-align: right;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mind-node-source-row { display: flex; flex: 0 0 100%; min-width: 0; align-items: center; justify-content: flex-start; gap: var(--mind-node-meta-row-gap); min-height: var(--mind-node-meta-row-height); }
.mind-task-completed-date { flex: none; font-variant-numeric: tabular-nums; white-space: nowrap; }
.mind-node-plan-period { display: inline-flex; flex: none; align-items: center; gap: var(--mind-node-meta-row-gap); white-space: nowrap; }
[data-node-meta="owner"] > svg { flex: none; }
.mind-node-owner-label { flex: 0 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; text-align: right; }
.mind-node.kind-task .mind-node-details .mind-node-assignee-editor { width: var(--mind-node-owner-editor-width); justify-content: flex-start; text-align: left; }
.mind-node-meta-row :deep(.task-inline-assignee-input) { font: inherit; line-height: 16px; text-align: left; }
.mind-node-width-probe-meta .mind-node-width-probe-owner { min-width: var(--mind-node-owner-editor-width); justify-content: flex-end; overflow: hidden; }
.mind-node-width-probe-meta { gap: var(--mind-node-meta-row-gap); }
.mind-node-width-probe-dates { font-variant-numeric: tabular-nums; }
.mind-node-width-probe-action { padding: 0 8px; border: 1px solid transparent; font-size: 12px; line-height: 20px; }
.is-pool-node .mind-node.kind-task .mind-node-detail-summary { margin-top: 0; color: var(--task-muted); }
.mind-node-footer {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: flex-end;
  min-width: 0;
  gap: 6px;
  padding-top: var(--pool-node-gap, var(--mind-task-content-gap));
  border-top: 1px solid var(--task-border);
  color: var(--task-muted);
  font-size: var(--pool-node-footer-size, 12px);
  line-height: 16px;
}
.mind-node-source-row > :deep(.mind-node-source) {
  flex: 0 1 auto;
  margin-left: 0;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-align: left;
}
.is-compact-card .mind-node-footer { padding-top: 0; border-top: 0; }
/* Hovering the drawer must win over a neighboring selected card as well. */
.mind-node-position:has(> .has-acceptance-drawer) { isolation: isolate; }
.mind-node-position:has(> .has-acceptance-drawer:is(:hover, :focus-within)) { z-index: 8; }
/* Touch surfaces retain their existing, quiet acceptance outline. */
@media (max-width: 760px), (hover: none), (pointer: coarse) {
  .mind-node-position.is-acceptance-highlighted > .mind-node.kind-task { outline: 2px solid var(--task-primary); outline-offset: 3px; }
}
.mind-node-position[data-branch-side="left"] > .mind-collapse-button {
  right: auto;
  left: 0;
  transform: translate(-50%, -50%);
}
.mind-root-drop-zones {
  position: absolute;
  inset: 0;
  display: grid;
  grid-template-columns: 1fr 1fr;
  overflow: hidden;
  border: 1px solid var(--task-primary);
  border-radius: var(--task-radius);
  background: var(--task-surface);
  pointer-events: none;
}
.mind-root-drop-zones span {
  display: grid;
  place-items: center;
  color: var(--task-muted);
  font-size: 12px;
}
.mind-root-drop-zones span + span { border-left: 1px dashed var(--task-border); }
.mind-root-drop-zones .is-active { color: var(--task-primary); background: var(--task-primary-soft); font-weight: 600; }
.mind-root-drop-zones .is-active.is-invalid { color: var(--task-danger); }
</style>
