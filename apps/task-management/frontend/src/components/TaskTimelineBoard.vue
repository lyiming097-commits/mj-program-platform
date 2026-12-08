<script setup>
import { computed, inject, nextTick, onBeforeUnmount, ref, shallowReactive, watch } from "vue";
import { Building2, Check, Plus, RotateCcw, UserRound } from "@lucide/vue";
import TaskCalendarNavigator from "./TaskCalendarNavigator.vue";
import TaskSourceLink from "./TaskSourceLink.vue";
import TaskCardDrawer from "./TaskCardDrawer.vue";
import TaskCardActionButton from "./TaskCardActionButton.vue";
import TaskCardProgressButton from "./TaskCardProgressButton.vue";
import TaskUnreadBadge from "./TaskUnreadBadge.vue";
import TaskNodeDateRange from "./TaskNodeDateRange.vue";
import InlineAssigneePicker from "./InlineAssigneePicker.vue";
import { taskHoverHint as vTaskHoverHint } from "@/taskHoverHint";
import TaskPoolScrollArea from "./TaskPoolScrollArea.vue";
import { taskNodeDateFields } from "../taskNodeDates.js";
import { canRegisterTaskFromCard, taskCardActions, taskCardDrawerActions, taskCardPrimaryActions, taskCardAssignmentKey, taskCardViewerKey } from "../taskNodePresentation.js";
import { createTaskSourceResolver, taskNodeSourceLabel, taskSourceResolverKey } from "../taskSource.js";
import { personalBoardStages } from "../taskPersonalBoard.js";
import { taskDetailSummary } from "../taskDetailSummary.js";
import { taskDeadlineBadge } from "../taskDeadlineBadge.js";
import { taskProcessReadStateKey } from "../taskProcessReadState.js";
import { taskAcceptanceHighlightKey } from "../taskAcceptanceHighlight.js";
import { TREE_LAYOUT } from "../treeLayout.js";
import { normalizeTaskWorkflowState } from "../taskWorkflow.js";

const props = defineProps({
  tasks: { type: Array, default: () => [] }, calendar: { type: Object, default: null },
  selectedTaskId: { type: String, default: "" }, today: { type: String, required: true },
  group: { type: String, default: "active" }, canCreate: Boolean, busy: Boolean,
  draft: { type: Object, default: () => ({}) }, pending: { type: Array, default: () => [] },
  showWorkflowState: { type: Boolean, default: true }, showAssignee: { type: Boolean, default: true },
  showPlanningHorizon: { type: Boolean, default: true }, showSource: { type: Boolean, default: true },
  showEstimatedCompletionDate: { type: Boolean, default: true },
  hideEmptyStages: { type: Array, default: () => [] },
  columns: { type: Array, default: null },
  hiddenStages: { type: Array, default: () => ["archived"] },
  hideStageCounts: { type: Array, default: () => [] },
  embedded: Boolean, searchNodeId: String, overlayScrollbars: Boolean,
});
const emit = defineEmits(["open-task", "complete", "task-accept", "create", "draft-input", "draft-save", "draft-cancel",
  "browse", "day", "week", "today", "person", "all", "incoming", "archived", "long", "memo", "update:group", "drag-start", "reschedule", "personal-task-filter-change", "task-context-menu", "stage-count-change"]);
const root = ref(null);
const cardViewer = inject(taskCardViewerKey, null);
const assignmentController = inject(taskCardAssignmentKey, null);
const assignmentEditor = computed(() => assignmentController?.editor.value);
const isAssigning = task => assignmentEditor.value?.nodeId === (task.sourceId || task.id);
const cardAnchors = shallowReactive(new Map());
const cardKey = task => String(task.sourceId || task.id || task.taskId);
const cardAnchorRefs = new Map();
function cardAnchorRef(task) {
  const key = cardKey(task);
  if (!cardAnchorRefs.has(key)) cardAnchorRefs.set(key, element => {
    if (element) cardAnchors.set(key, element);
    else { cardAnchors.delete(key); cardAnchorRefs.delete(key); }
  });
  return cardAnchorRefs.get(key);
}
const titleInput = ref(null);
const processReads = inject(taskProcessReadStateKey, null);
const acceptanceHighlights = inject(taskAcceptanceHighlightKey, null);
const sourceResolver = inject(taskSourceResolverKey, null);
const fallbackSourceResolver = createTaskSourceResolver();
const drag = ref(null);
const dropTarget = ref(null);
const calendarStyle = {
  '--calendar-row-height': `${TREE_LAYOUT.timelineCalendarRowHeight}px`,
  '--calendar-header-height': `${TREE_LAYOUT.timelineCalendarHeaderHeight}px`,
  '--calendar-weekdays-height': `${TREE_LAYOUT.timelineCalendarWeekdaysHeight}px`,
  '--calendar-memo-height': `${TREE_LAYOUT.timelineCalendarMemoHeight}px`,
  '--calendar-filters-height': `${TREE_LAYOUT.timelineCalendarFiltersHeight}px`,
};
let pointerStart = null;
let suppressClickUntil = 0;
const stages = computed(() => (props.columns || personalBoardStages(props.tasks, props.today))
  .filter(stage => !props.hiddenStages.includes(stage.value)
    && (stage.tasks.length || !props.hideEmptyStages.includes(stage.value))));
watch(() => stages.value.length, count => emit("stage-count-change", count), { immediate: true });
const stageGridStyle = computed(() => ({ '--task-board-stage-count': Math.max(1, stages.value.length) }));
const showsCount = stage => !props.hideStageCounts.includes(stage.value);
const stageLabel = stage => showsCount(stage) ? `${stage.label}，${stage.tasks.length}项任务` : stage.label;
const grouped = computed(() => !props.calendar?.timelinePersonalTaskFilters && props.calendar?.timelineIncomingSelected);
const heading = computed(() => {
  if (props.calendar?.timelineWeekSelected) {
    const roots = props.calendar.children || [];
    return `${dayLabel(roots[0]?.timelineDate)} 至 ${dayLabel(roots.at(-1)?.timelineDate)}`;
  }
  return props.calendar?.children?.[0]?.title || "工作计划";
});
const cards = computed(() => new Map(stages.value.flatMap((stage) => stage.tasks.map((task) => {
  const summary = task.personalWorkReadOnly ? null : processReads?.get(task) || task.processReadState;
  return [task.taskId, { summary: taskDetailSummary(task), unread: summary?.eligible ? summary.unreadCount : 0,
    dates: taskNodeDateFields(task, props.today), primaryActions: taskCardPrimaryActions(task, cardViewer?.value),
    source: taskNodeSourceLabel(task, sourceResolver?.value || fallbackSourceResolver),
    deadline: props.showEstimatedCompletionDate ? taskDeadlineBadge(task.estimatedCompletionDate, stage.value,
      props.today) : null }];
}))));
const draftStage = computed(() => props.draft.createContext?.timelineDate > props.today ? "not_started" : "processing");
watch(() => props.draft.nodeId, async (id) => {
  if (id) { await nextTick(); titleInput.value?.[0]?.focus(); }
});
function dayLabel(value) {
  return value ? `${Number(value.slice(5, 7))}月${Number(value.slice(8, 10))}日` : "";
}
function canEdit(task) { return task.canEditTask === true && task.canEdit !== false && !task.isProjectionContext; }
function hasCardDrawer(task) {
  return taskCardDrawerActions(task, cardViewer?.value).length > 0;
}
function workflowAction(task, stage) {
  if (stage === "archived") stage = normalizeTaskWorkflowState(task, undefined, props.today);
  const action = ["completed", "terminated"].includes(stage) ? "restarted" : "completed";
  return task.availableProcessActions?.includes(action) ? action : "";
}
function requestCardAction({ action, trigger }, task) {
  if (props.busy || drag.value || props.draft.nodeId || (action === "progress" ? !canRegisterTaskFromCard(task)
    : !taskCardActions(task).some(item => item.action === action))) return;
  emit(action === "accepted" ? "task-accept" : "complete", { action, nodeId: task.sourceId || task.id,
    taskId: task.taskId || task.entityId || task.id, node: task, trigger });
}
function openTask(task) {
  if (Date.now() < suppressClickUntil || props.busy) return;
  emit("open-task", task);
}
function openTaskContextMenu(event, task) {
  if (!props.embedded || props.busy) return;
  event.preventDefault();
  event.stopPropagation();
  emit("task-context-menu", { id: task.sourceId || task.id, node: task, childCount: 0,
    clientX: event.clientX, clientY: event.clientY, trigger: event.currentTarget, surface: "node" });
}
function startDrag(event, task) {
  const canArrange = task.timelineDailyArrangements === true && task.timelineMoveEnabled === true;
  if (event.button !== 0 || props.busy || !canArrange || event.target.closest('[data-no-drag]')) return;
  // Memo tasks retain their independent tree and cannot enter the dated tree.
  if (!task.timelineProjection || !task.timelineDate) return;
  pointerStart = { task, x: event.clientX, y: event.clientY, pointerId: event.pointerId };
  window.addEventListener("pointermove", moveDrag, { passive: false });
  window.addEventListener("pointerup", finishDrag);
  window.addEventListener("pointercancel", cancelDrag);
  window.addEventListener("blur", cancelDrag);
  window.addEventListener("keydown", cancelDragKey);
}
function moveDrag(event) {
  if (!pointerStart || event.pointerId !== pointerStart.pointerId) return;
  if (!drag.value && Math.hypot(event.clientX - pointerStart.x, event.clientY - pointerStart.y) < 6) return;
  event.preventDefault();
  if (!drag.value) {
    drag.value = pointerStart.task;
    emit("drag-start", { date: pointerStart.task.timelineDate || props.today });
  }
  const day = document.elementFromPoint(event.clientX, event.clientY)?.closest('[data-timeline-date]');
  dropTarget.value = day && root.value?.contains(day) ? { date: day.dataset.timelineDate, state: "valid" } : null;
}
function finishDrag(event) {
  if (!pointerStart || event.pointerId !== pointerStart.pointerId) return;
  if (drag.value) {
    moveDrag(event);
    suppressClickUntil = Date.now() + 350;
    if (dropTarget.value) emit("reschedule", { sourceId: drag.value.sourceId || drag.value.id, date: dropTarget.value.date });
  }
  cancelDrag();
}
function cancelDragKey(event) { if (event.key === "Escape") cancelDrag(); }
function cancelDrag() {
  if (drag.value) suppressClickUntil = Date.now() + 350;
  pointerStart = null; drag.value = null; dropTarget.value = null;
  window.removeEventListener("pointermove", moveDrag);
  window.removeEventListener("pointerup", finishDrag);
  window.removeEventListener("pointercancel", cancelDrag);
  window.removeEventListener("blur", cancelDrag);
  window.removeEventListener("keydown", cancelDragKey);
}
watch([() => props.calendar?.timelineSelectionId, () => props.busy], cancelDrag);
onBeforeUnmount(cancelDrag);
</script>

<template>
  <div ref="root" class="task-personal-board" data-ai-surface="task.timeline.board" :class="{ 'is-dragging': drag, 'is-embedded': embedded }">
    <aside v-if="!embedded" class="task-board-calendar" :style="calendarStyle" aria-label="工作计划日期">
      <TaskCalendarNavigator v-if="calendar" :source="calendar" :drag-active="Boolean(drag)" :drop-target="dropTarget"
        @browse="emit('browse', $event)" @day="emit('day', $event)" @week="emit('week', $event)"
        @person="emit('person', $event)"
        @personal-task-filter-change="emit('personal-task-filter-change', $event)"
        @today="emit('today')" @all="emit('all', $event)" @incoming="emit('incoming')"
        @archived="emit('archived')" @long="emit('long')" @memo="emit('memo')" />
    </aside>
    <div class="task-board-content">
      <header class="task-board-heading">
        <slot name="heading">
        <slot name="filters"><h2>{{ heading }}</h2></slot>
        <div v-if="grouped" class="task-board-groups" role="group" aria-label="任务归档范围">
          <button v-for="item in [{ value: 'active', label: '进行中' }, { value: 'archived', label: '已归档' }]"
            :key="item.value" type="button" :aria-pressed="group === item.value" :disabled="busy || Boolean(draft.nodeId)"
            @click="emit('update:group', item.value)">{{ item.label }}</button>
        </div>
        <span class="task-board-total" aria-live="polite">{{ tasks.length }} 项任务</span>
        <button v-if="canCreate" type="button" class="mvp-button" :disabled="busy || Boolean(draft.nodeId)"
          data-ai-action="task.timeline.create" @click="emit('create')"><Plus :size="15" />新增任务</button>
        </slot>
      </header>
      <div class="task-board-stages" data-ai-section="task.timeline.stages"
        :style="stageGridStyle">
        <p v-if="!stages.length && hiddenStages.length" class="task-board-empty" role="status">请在右上角勾选要显示的任务阶段</p>
        <section v-for="stage in stages" :key="stage.value" class="task-board-stage" :data-stage="stage.value"
          :class="`is-${stage.cardTone}`" :aria-label="stageLabel(stage)">
          <header class="task-board-stage-heading">
            <span class="task-board-stage-dot" aria-hidden="true" />
            <h3>{{ stage.label }}</h3><span v-if="showsCount(stage)" class="task-board-count">{{ stage.tasks.length }}</span></header>
          <component :is="overlayScrollbars ? TaskPoolScrollArea : 'div'"
            :class="overlayScrollbars ? 'task-board-scroll-area' : 'task-board-cards'"
            v-bind="overlayScrollbars ? { viewportClass: 'task-board-cards', viewportLabel: `${stage.label}任务`,
              scrollbarLabel: `滚动${stage.label}任务`, mapGestures: true } : {}">
            <form v-if="draft.mode === 'create' && stage.value === draftStage" class="task-board-create"
              @submit.prevent="emit('draft-save')">
              <input ref="titleInput" :value="draft.value" aria-label="新任务标题" autocomplete="off"
                @input="emit('draft-input', $event.target.value)" @keydown.esc.stop.prevent="emit('draft-cancel')" />
              <p v-if="draft.error" role="alert">{{ draft.error }}</p>
              <div><button type="button" @click="emit('draft-cancel')">取消</button><button type="submit">保存</button></div>
            </form>
            <template v-for="item in pending" :key="item.nodeId">
              <div v-if="stage.value === (item.createContext?.timelineDate > today ? 'not_started' : 'processing')"
                class="task-board-pending" role="status">{{ item.value }}<small>{{ item.error || '保存中…' }}</small></div>
            </template>
            <template v-for="task in stage.tasks" :key="columns ? task.id : task.taskId">
            <slot name="card" :task="task">
            <article :ref="cardAnchorRef(task)" class="task-board-card" :tabindex="hasCardDrawer(task) || canRegisterTaskFromCard(task) ? 0 : undefined"
              :data-node-id="embedded ? task.id : undefined" @contextmenu="openTaskContextMenu($event, task)"
              :data-task-id="task.taskId" :class="{ 'is-selected': selectedTaskId === task.taskId, 'is-completed': normalizeTaskWorkflowState(task, undefined, today) === 'completed',
                'is-terminated': normalizeTaskWorkflowState(task, undefined, today) === 'terminated',
                'is-drag-source': drag?.taskId === task.taskId, 'is-search-current': searchNodeId === task.id,
                'is-acceptance-highlighted': acceptanceHighlights?.isHighlighted(task) }"
              :data-acceptance-highlighted="acceptanceHighlights?.isHighlighted(task) ? 'true' : undefined" @pointerdown="startDrag($event, task)">
              <div class="task-board-card-heading">
                <button v-if="workflowAction(task, stage.value)" type="button" data-no-drag class="task-board-check"
                  :class="{ 'is-restart': workflowAction(task, stage.value) === 'restarted' }" :disabled="busy"
                  :aria-label="`${workflowAction(task, stage.value) === 'restarted' ? '重启任务' : '完成'}：${task.title}`"
                  @click="emit('complete', { nodeId: task.id, node: task, action: workflowAction(task, stage.value) })">
                  <RotateCcw v-if="normalizeTaskWorkflowState(task, undefined, today) === 'terminated'" :size="13" /><Check v-else :size="13" />
                </button>
                <button type="button" class="task-board-open" :disabled="busy" :aria-label="`打开任务：${task.title}`"
                  @click="openTask(task)">{{ task.title }}</button>
                <TaskUnreadBadge v-if="cards.get(task.taskId)?.unread" class="task-board-unread"
                  :count="cards.get(task.taskId).unread" />
                <TaskCardProgressButton v-if="canRegisterTaskFromCard(task)" :title="task.title" :disabled="busy"
                  :suppressed="Boolean(drag || draft.nodeId)"
                  @click="requestCardAction({ action: 'progress', trigger: $event.currentTarget }, task)" />
              </div>
              <div v-if="isAssigning(task)" class="task-board-meta" data-no-drag>
                <InlineAssigneePicker :options="assignmentEditor.options" current-label="待分配"
                  :saving="assignmentEditor.saving" :error="assignmentEditor.error" stable-menu-height
                  @select="assignmentController.select" @cancel="assignmentController.cancel" />
              </div>
              <button type="button" class="task-board-body" :disabled="busy" :aria-label="`查看任务详情：${task.title}`" @click="openTask(task)">
                <p v-if="cards.get(task.taskId)?.summary" class="task-board-summary">
                  <span v-if="cards.get(task.taskId).summary.hasImage" class="task-board-image">图片 </span>{{ cards.get(task.taskId).summary.text }}
                </p>
                <div v-if="showAssignee && !isAssigning(task)" class="task-board-meta">
                  <span class="task-board-owner" v-task-hover-hint="`负责人：${task.person || task.assigneeDepartmentName || task.assigneeUserName || '未分配'}`"><Building2 v-if="task.assigneeDepartmentId" :size="11" aria-hidden="true" /><UserRound v-else :size="11" aria-hidden="true" />{{ task.person || task.assigneeDepartmentName || task.assigneeUserName || '未分配' }}</span>
                </div>
                <div v-if="showPlanningHorizon || showEstimatedCompletionDate" class="task-board-date">
                  <span class="task-board-plan-period" :class="{ 'has-dates': showEstimatedCompletionDate }">
                  <span v-if="showPlanningHorizon" class="mind-task-planning-horizon" :class="{ 'is-long': task.planningHorizon === 'long' }"
                    v-task-hover-hint="`任务周期：${task.planningHorizon === 'long' ? '长期' : '短期'}`">{{ task.planningHorizon === 'long' ? '长期' : '短期' }}</span>
                  <TaskNodeDateRange v-if="showEstimatedCompletionDate" :fields="cards.get(task.taskId).dates" />
                  <span v-if="cards.get(task.taskId)?.deadline" class="task-board-deadline"
                    :class="`is-${cards.get(task.taskId).deadline.tone}`" :aria-label="cards.get(task.taskId).deadline.description">
                    {{ cards.get(task.taskId).deadline.label }}</span>
                  </span>
                </div>
              </button>
              <div v-if="(showSource && cards.get(task.taskId)?.source) || cards.get(task.taskId)?.primaryActions.length" class="task-board-source">
                <TaskSourceLink v-if="showSource && cards.get(task.taskId)?.source" :node="task" :label="cards.get(task.taskId).source" />
                <span v-if="cards.get(task.taskId)?.primaryActions.length" class="mind-task-primary-actions">
                  <TaskCardActionButton v-for="item in cards.get(task.taskId).primaryActions" :key="item.action" :item="item"
                    :node="task" primary :disabled="busy || Boolean(draft.nodeId)" :suppressed="Boolean(drag || draft.nodeId)"
                    @action="requestCardAction($event, task)" />
                </span>
              </div>
              <TaskCardDrawer v-if="hasCardDrawer(task)" :node="task" :anchor="cardAnchors.get(cardKey(task))"
                floating :selected="selectedTaskId === task.taskId" :dragging="Boolean(drag)"
                :busy="busy || Boolean(draft.nodeId)" :suppressed="isAssigning(task)"
                @action="requestCardAction($event, task)" />
            </article>
            </slot>
            </template>
            <p v-if="!stage.tasks.length && !(draft.nodeId && stage.value === draftStage)" class="task-board-empty">暂无任务</p>
          </component>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.task-personal-board { display: grid; grid-template-columns: 376px minmax(0, 1fr); flex: 1; width: 100%; min-width: 0; min-height: 0; overflow: hidden; background: var(--task-surface-soft); }
.task-personal-board.is-embedded { grid-template-columns: minmax(0, 1fr); background: var(--task-surface); }
.is-embedded .task-board-heading { min-height: 54px; padding: 10px 12px; }
.is-embedded .task-board-stages { grid-template-columns: repeat(var(--task-board-stage-count, 5), var(--task-board-column-width, minmax(164px, 1fr))); gap: var(--task-board-column-gap, 8px); padding: 0 var(--task-board-padding, 12px) var(--task-board-padding, 12px); }
.is-embedded .task-board-stage-heading { padding: 10px 8px; }
.is-embedded .task-board-cards { padding: 6px; overscroll-behavior: contain; }
.is-embedded .task-board-card { --task-board-card-inset: 8px; }
.is-embedded .task-board-open { font-size: 13px; }
.task-board-card.is-search-current { --task-card-focus-outline: 2px solid var(--task-primary); --task-card-focus-offset: 1px; outline: var(--task-card-focus-outline); outline-offset: var(--task-card-focus-offset); }
.task-board-source { display: flex; align-items: center; gap: 6px; min-width: 0; margin-top: 6px; padding-top: 5px; border-top: 1px solid var(--task-border); color: var(--task-muted); font-size: 11px; }
.task-board-source :deep(.task-source-link) { display: block; flex: 0 1 auto; min-width: 0; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; text-align: left; }
.task-board-calendar { padding: 14px 12px; border-right: 1px solid var(--task-border); background: var(--task-surface); overflow: auto; }
.task-board-content { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.task-board-heading { display: flex; align-items: center; gap: 12px; min-height: 60px; padding: 12px 16px; flex-wrap: wrap; }
.task-board-heading h2 { margin: 0; font-size: 15px; font-weight: 600; }
.task-board-heading > button { display: inline-flex; align-items: center; justify-content: center; flex: none; gap: 6px; height: 30px; padding: 0 10px; border: 1px solid var(--task-control-border); border-radius: 6px; background: var(--task-surface); color: var(--task-body); font-size: 12px; white-space: nowrap; cursor: pointer; }
.task-board-heading > button:hover { border-color: var(--task-primary); color: var(--task-primary); background: var(--task-primary-soft); }
.task-board-total { margin-left: auto; font-size: 12px; color: var(--task-muted); }
.task-board-groups { display: flex; border: 1px solid var(--task-border); border-radius: 6px; overflow: hidden; }
.task-board-groups button { border: 0; padding: 5px 12px; background: var(--task-surface); font-size: 12px; color: var(--task-muted); cursor: pointer; }
.task-board-groups button[aria-pressed="true"] { background: var(--task-primary-soft); color: var(--task-primary); }
.task-board-stages { display: grid; grid-template-columns: repeat(var(--task-board-stage-count, 5), minmax(216px, 1fr)); flex: 1; min-height: 0; overflow: auto; gap: 12px; padding: 0 16px 16px; }
.task-board-stage { --stage-color: var(--task-muted); min-height: 0; display: flex; flex-direction: column; border: 1px solid var(--task-border); border-radius: 8px; background: var(--task-surface-soft); }
.task-board-stage.is-unassigned { --stage-color: var(--task-tree-task-unassigned-text); }
.task-board-stage.is-acceptance { --stage-color: var(--task-tree-task-acceptance-accent); }
.task-board-stage.is-pending { --stage-color: var(--task-tree-task-pending-accent); }
.task-board-stage.is-processing { --stage-color: var(--task-tree-task-accent); }
.task-board-stage.is-completion { --stage-color: var(--task-tree-task-completion-accent); }
.task-board-stage.is-abandon { --stage-color: var(--task-tree-task-abandon-accent); }
.task-board-stage.is-intervention { --stage-color: var(--task-tree-task-intervention-accent); }
.task-board-stage.is-completed { --stage-color: var(--task-tree-task-completed-accent); }
.task-board-stage.is-terminated { --stage-color: var(--task-tree-task-terminated-accent); }
.task-board-stage-heading { display: flex; align-items: center; gap: 7px; padding: 12px; border-bottom: 1px solid var(--task-border); }
.task-board-stage-heading h3 { font-size: 13px; font-weight: 600; margin: 0; }
.task-board-stage-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--stage-color); }
.task-board-count { margin-left: auto; border-radius: 12px; padding: 1px 7px; background: var(--task-surface); border: 1px solid var(--task-border); color: var(--task-muted); font-size: 11px; }
.task-board-cards { padding: 9px; overflow-y: auto; min-height: 0; display: flex; flex-direction: column; gap: 8px; }
.task-board-scroll-area { --pool-scroll-content-padding: 9px; --pool-scroll-content-gap: 8px; }
.is-embedded .task-board-scroll-area { --pool-scroll-content-padding: 6px; }
.task-board-card, .task-board-create, .task-board-pending { padding: 10px; flex: none; background: var(--task-surface); border: 1px solid var(--task-border); border-radius: 6px; }
.task-board-card { --task-board-card-inset: 10px; --task-card-outline-color: var(--task-border); --task-card-outline-shadow: 0 0 transparent; --task-card-inset-border-shadow: inset 0 0 0 var(--task-card-border-inset, 0px) var(--task-card-outline-color); --task-card-focus-outline: none; --task-card-focus-offset: 0px; position: relative; padding: var(--task-board-card-inset) var(--task-board-card-inset) calc(var(--task-board-card-inset) - 2px); border-color: var(--task-card-outline-color); background: var(--task-surface); box-shadow: var(--task-card-inset-border-shadow), var(--task-card-outline-shadow); user-select: none; touch-action: pan-y; }
.task-board-card:hover { --task-card-outline-color: color-mix(in srgb, var(--task-primary) 40%, var(--task-border)); border-color: var(--task-card-outline-color); }
.task-board-card.is-selected { --task-card-outline-color: var(--task-primary); --task-card-outline-shadow: 0 0 0 1px var(--task-primary); border-color: var(--task-card-outline-color); box-shadow: var(--task-card-inset-border-shadow), var(--task-card-outline-shadow); }
@media (max-width: 760px), (hover: none), (pointer: coarse) {
  .task-board-card.is-acceptance-highlighted { --task-card-focus-outline: 2px solid var(--task-primary); --task-card-focus-offset: 3px; outline: var(--task-card-focus-outline); outline-offset: var(--task-card-focus-offset); }
}
.task-board-card.is-drag-source { opacity: .5; }
.task-personal-board.is-dragging { cursor: grabbing; user-select: none; }
.task-board-card-heading { display: flex; gap: 7px; align-items: flex-start; }
.task-board-open, .task-board-body { border: 0; padding: 0; background: transparent; color: inherit; text-align: left; cursor: pointer; min-width: 0; width: 100%; }
.task-board-open { font-size: 14px; font-weight: 600; overflow-wrap: anywhere; line-height: 1.5; }
.task-board-card.is-completed .task-board-open,
.task-board-card.is-terminated .task-board-open { color: var(--task-muted); text-decoration: line-through; }
.task-board-check { display: flex; align-items: center; justify-content: center; width: 18px; height: 18px; flex: 0 0 18px; border-radius: 50%; border: 1px solid var(--task-border); background: transparent; color: var(--task-muted); margin-top: 2px; padding: 0; cursor: pointer; }
.task-board-check:hover { border-color: var(--task-primary); color: var(--task-primary); }
.task-board-check.is-restart { color: #d97706; border-color: #d97706; }
.task-board-summary { color: #64748b; font-size: 12px; line-height: 1.5; margin: 4px 0 0; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
.task-board-image { color: var(--task-primary); }
.task-board-meta, .task-board-date { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; color: var(--task-muted); font-size: 11px; line-height: 1.6; margin-top: 7px; }
.task-board-owner { display: inline-flex; align-items: center; justify-content: flex-end; margin-left: auto; gap: 3px; overflow-wrap: anywhere; text-align: right; }
.task-board-owner > svg { flex: none; }
.task-board-plan-period { display: inline-flex; align-items: center; gap: 4px; margin-left: auto; white-space: nowrap; }
.task-board-horizon { border: 1px solid #d7dee8; border-radius: 4px; background: #f8fafc; padding: 0 4px; color: #64748b; font-size: 10px; line-height: 16px; }
.task-board-horizon.is-long { border-color: #a5dce3; background: #ecfeff; color: #0e7490; }
.task-board-deadline { border-radius: 10px; padding: 0 5px; font-size: 10px; }
.task-board-deadline.is-upcoming { color: #15803d; background: #f0fdf4; }
.task-board-deadline.is-warning { color: #b45309; background: #fffbeb; }
.task-board-deadline.is-overdue { color: #dc2626; background: #fef2f2; }
.task-board-empty { font-size: 12px; color: var(--task-muted); text-align: center; padding: 18px 0; }
.task-board-create input { width: 100%; min-width: 0; border: 1px solid var(--task-border); border-radius: 4px; padding: 6px; font-size: 13px; }
.task-board-create div { display: flex; justify-content: flex-end; gap: 12px; margin-top: 6px; }
.task-board-create div button { background: none; border: 0; color: var(--task-primary); font-size: 12px; cursor: pointer; }
.task-board-create p { font-size: 12px; color: #dc2626; }
.task-board-pending { font-size: 13px; overflow-wrap: anywhere; }
.task-board-pending small { display: block; margin-top: 4px; color: var(--task-muted); }
button:disabled { cursor: default; opacity: .55; }
button:focus-visible, input:focus-visible { outline: 2px solid var(--task-primary); outline-offset: 2px; }
</style>
