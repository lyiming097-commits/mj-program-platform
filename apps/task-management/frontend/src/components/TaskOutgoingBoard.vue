<script setup>
import { computed, nextTick, ref, useId, watch } from "vue";
import { Building2, Search, UserRound } from "@lucide/vue";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";
import TaskTimelineBoard from "./TaskTimelineBoard.vue";
import TaskPoolScrollArea from "./TaskPoolScrollArea.vue";
import MindMapNode from "./MindMapNode.vue";
import { boardPersonId, matchesOutgoingHorizon, outgoingAssigneeOptions } from "../taskOutgoingBoard.js";
import { TASK_PLANNING_HORIZONS } from "../taskPlanningHorizon.js";
import { TREE_LAYOUT, dailyWorkBoardWidth, viewTaskBoardWidth } from "../treeLayout.js";
import { TASK_VIEW_RELATIONSHIPS, viewBoardRelationship, matchesViewBoardRelationship, viewBoardPersonId, viewBoardAssigneeOptions } from "../taskViewBoard.js";
import { TASK_WORKFLOW_DISPLAY_STATES as TASK_WORKFLOW_STATES, expandTaskWorkflowDisplayStates } from "../taskWorkflow.js";
import { mindMapSearchTokens, taskMatchesMindMapSearch } from "../taskMindMapSearch.js";

const props = defineProps({
  layoutNode: { type: Object, required: true }, tasks: { type: Array, default: () => [] },
  allTasks: { type: Array, default: () => [] }, employees: { type: Array, default: () => [] },
  today: { type: String, required: true }, scopeKey: { type: String, required: true }, busy: Boolean,
  selectedTaskId: String, searchNodeId: String,
  showEstimatedCompletionDate: Boolean,
  showWorkflowState: { type: Boolean, default: true },
  showPlanningHorizon: { type: Boolean, default: true },
  showSource: { type: Boolean, default: true },
  dailyWork: Boolean,
  viewList: Boolean,
  referenceDragEnabled: Boolean,
  draggingId: String,
  suppressSelectId: String,
  currentUserId: { type: String, default: "" },
  currentUserName: { type: String, default: "" },
  viewState: { type: Object, default: null },
  inlineMetaEditor: { type: Object, default: () => ({}) },
  assigneeOptions: { type: Array, default: () => [] },
  renameMetaSaving: Boolean,
  workflowFilterStates: { type: Array, default: () => TASK_WORKFLOW_STATES.filter(stage => stage.value !== 'archived').map(stage => stage.value) },
  departments: { type: Array, default: () => [] },
  showAssignee: Boolean,
  direction: { type: String, default: "incoming" },
});
const emit = defineEmits(["open-task", "complete", "task-accept", "task-context-menu", "reminder-action", "reload-reminders", "direction-change", "node-resize", "node-meta-edit", "view-state-change", "activate", "reference-drag-start"]);
const root = ref(null), assignee = ref(""), peopleSearch = ref(""), taskSearch = ref("");
const relationship = ref("responsible");
const subject = computed(() => props.layoutNode.source.viewSubject || {
  value: props.currentUserId ? `employee:${props.currentUserId}` : "", label: props.currentUserName, group: "member",
});
// The page's stage filter owns both task visibility and the list's columns.
const hiddenStages = computed(() => props.viewList
  ? TASK_WORKFLOW_STATES.filter(stage => !expandTaskWorkflowDisplayStates(props.workflowFilterStates).includes(stage.value)
    || (relationship.value === "responsible" && stage.value === "unassigned")).map(stage => stage.value)
  : props.workflowFilterStates.includes("archived") ? [] : ["archived"]);
const boardColumnCount = ref(TASK_WORKFLOW_STATES.length - 1);
let preserveColumnViewport = false;
watch(hiddenStages, () => {
  preserveColumnViewport = true;
}, { flush: "sync" });
const incoming = computed(() => props.dailyWork && props.direction === "incoming");
const peopleLabel = computed(() => props.viewList
  ? relationship.value === "responsible" ? "发起人" : "负责人"
  : incoming.value ? "交办人" : "交办负责人");
const directionTasks = computed(() => props.dailyWork
  ? props.allTasks.filter(task => task.dailyWorkRelationship === props.direction)
  : props.viewList ? props.allTasks.filter(task => matchesViewBoardRelationship(task, relationship.value, subject.value))
    : props.allTasks);
const personOptions = (cycle, relation = relationship.value) => props.viewList
  ? viewBoardAssigneeOptions(props.allTasks.filter(task => matchesViewBoardRelationship(task, relation, subject.value)
    && matchesOutgoingHorizon(task, cycle)),
    props.today, props.employees, props.departments, { relationship: relation,
      subject: subject.value })
  : outgoingAssigneeOptions(directionTasks.value, props.today, props.employees, cycle,
    { incoming: incoming.value, reminders: props.dailyWork });
// Each mounted pane owns its filters; a fresh board starts with all cycles.
const horizon = ref("all"), instanceId = useId();
const horizons = [{ value: "all", label: "全部" }, ...TASK_PLANNING_HORIZONS];
const options = computed(() => personOptions(horizon.value));
const relationshipOptions = computed(() => props.viewList ? TASK_VIEW_RELATIONSHIPS.map(option => {
  const summary = personOptions(horizon.value, option.value)[0];
  return { ...option, count: summary.count, description: summary.description };
}) : []);
const matchesPerson = person => matchesDirectorySearchKeyword(peopleSearch.value, {
  names: [person.label, person.name].filter(Boolean), ids: person.value, pinyin: person.pinyin, pinyinInitials: person.pinyinInitials,
});
const filteredPeople = computed(() => options.value.filter(matchesPerson));
const assigneeGroups = computed(() => props.viewList
  ? [{ value: "summary", label: "" }, { value: "company", label: "公司" }, { value: "department", label: "部门" }, { value: "member", label: "成员" }]
    .map(group => ({ ...group, options: filteredPeople.value.filter(person => group.value === "summary"
      ? person.group === "summary" || person.isCurrentSubject : person.group === group.value && !person.isCurrentSubject) }))
  : [{ value: "people", label: "", options: filteredPeople.value }]);
const selectedPerson = computed(() => options.value.find(person => person.value === assignee.value));
watch([() => props.scopeKey, () => props.direction, options], ([key, direction, rows], [previousKey, previousDirection] = []) => {
  if (key !== previousKey || direction !== previousDirection) {
    peopleSearch.value = "";
    taskSearch.value = "";
    relationship.value = "responsible";
    horizon.value = "all";
    assignee.value = personOptions("all")[0]?.value || "";
    void resetColumnScroll();
  } else if (!rows.some(row => row.value === assignee.value)) {
    assignee.value = rows[0]?.value || "";
  }
}, { immediate: true });
let restoringViewState = false, viewStateRequest = 0;
watch(() => props.viewState, async state => {
  if (!props.viewList || !state) return;
  if (root.value && JSON.stringify(state) === JSON.stringify(captureViewState())) return;
  const request = ++viewStateRequest;
  restoringViewState = true;
  const scope = props.scopeKey;
  const hasSubject = state.subject === subject.value.value;
  relationship.value = hasSubject ? viewBoardRelationship(state.relationship) : "responsible";
  const hasRelationship = hasSubject && state.relationship === relationship.value;
  const nextHorizon = horizons.some(option => option.value === state.horizon) ? state.horizon : "all";
  horizon.value = nextHorizon;
  // Old personal-identity snapshots cannot become company/department filters.
  peopleSearch.value = hasRelationship && typeof state.search === "string" ? state.search : "";
  taskSearch.value = typeof state.taskSearch === "string" ? state.taskSearch : "";
  assignee.value = hasRelationship && personOptions(nextHorizon).some(option => option.value === state.assignee)
    ? state.assignee : personOptions(nextHorizon)[0]?.value || "";
  await nextTick();
  if (request !== viewStateRequest) return;
  restoringViewState = false;
  if (scope !== props.scopeKey || !root.value) return;
  const people = root.value.querySelector('.task-outgoing-people-list');
  if (people && Number.isFinite(state.peopleScroll)) people.scrollTop = state.peopleScroll;
  root.value.querySelectorAll('.task-board-stage').forEach(stage => {
    const top = state.columns?.[stage.dataset.stage];
    if (Number.isFinite(top)) stage.querySelector('.task-board-cards').scrollTop = top;
  });
  rememberViewState();
}, { immediate: true });
function captureViewState() {
  return { subject: subject.value.value, relationship: relationship.value, horizon: horizon.value, assignee: assignee.value, search: peopleSearch.value, taskSearch: taskSearch.value,
    peopleScroll: root.value.querySelector('.task-outgoing-people-list')?.scrollTop || 0,
    columns: Object.fromEntries([...root.value.querySelectorAll('.task-board-stage')].map(stage =>
      [stage.dataset.stage, stage.querySelector('.task-board-cards')?.scrollTop || 0])) };
}
function rememberViewState() {
  if (props.viewList && root.value && !restoringViewState) emit('view-state-change', captureViewState());
}
watch([relationship, horizon, assignee, peopleSearch, taskSearch], () => nextTick(rememberViewState), { flush: 'post' });
watch(taskSearch, () => { if (!restoringViewState) void resetColumnScroll(); });
async function selectRelationship(value) {
  if (props.busy) return;
  relationship.value = value;
  assignee.value = "all";
  peopleSearch.value = "";
  const people = root.value?.querySelector('.task-outgoing-people-list');
  if (people) people.scrollTop = 0;
  rememberViewState();
  await resetColumnScroll();
}
async function selectAssignee(value) {
  if (props.busy) return;
  assignee.value = value;
  await resetColumnScroll();
}
async function selectHorizon(value) {
  if (props.busy) return;
  horizon.value = value;
  await resetColumnScroll();
}
async function resetColumnScroll() {
  await nextTick();
  root.value?.querySelectorAll('.task-board-cards').forEach(column => { column.scrollTop = 0; });
}
function scrollViewList(event) {
  if (!props.viewList || event.ctrlKey) return;
  // Consume even empty columns, headers and list boundaries so the gesture
  // cannot scroll a hidden canvas ancestor or the surrounding workbench.
  event.preventDefault();
  const target = event.target;
  const scroller = target?.closest?.('.task-outgoing-people')?.querySelector('.task-outgoing-people-list')
    || target?.closest?.('.task-board-stage')?.querySelector('.task-board-cards');
  if (!scroller) return;
  const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? scroller.clientHeight : 1;
  scroller.scrollTop += event.deltaY * unit;
}
const taskSearchTokens = computed(() => props.viewList ? mindMapSearchTokens(taskSearch.value) : []);
const tasks = computed(() => assignee.value
  ? props.tasks.filter(task => (!props.dailyWork || task.dailyWorkRelationship === props.direction)
    && (!props.viewList || matchesViewBoardRelationship(task, relationship.value, subject.value))
    && (props.viewList ? assignee.value === "all" || viewBoardPersonId(task, relationship.value) === assignee.value
      : boardPersonId(task, incoming.value) === assignee.value) && matchesOutgoingHorizon(task, horizon.value)
    && (!taskSearchTokens.value.length || taskMatchesMindMapSearch(task, taskSearchTokens.value))) : []);
function taskLayout(task) {
  return { id: task.id, source: task, x: 0, y: 0, width: 0, height: 0, childCount: 0, expanded: false };
}
function resizeColumns(count) {
  if (!props.dailyWork && !props.viewList) return;
  boardColumnCount.value = count;
  const widthFor = props.viewList ? viewTaskBoardWidth : dailyWorkBoardWidth;
  const height = props.viewList ? TREE_LAYOUT.viewBoardHeight : TREE_LAYOUT.outgoingBoardHeight;
  emit("node-resize", { id: props.layoutNode.id, width: widthFor(count),
    defaultWidth: widthFor(), minimumWidth: widthFor(0),
    height, minimumHeight: height,
    preserveViewport: props.viewList && preserveColumnViewport });
  preserveColumnViewport = false;
}
const style = computed(() => ({ left: `${props.layoutNode.x}px`, top: `${props.layoutNode.y}px`,
  width: `${props.viewList ? viewTaskBoardWidth(boardColumnCount.value) : props.layoutNode.width}px`,
  height: `${props.layoutNode.height}px`,
  '--outgoing-people-width': `${TREE_LAYOUT.outgoingBoardPeopleWidth}px`,
  ...(props.dailyWork || props.viewList ? { '--task-board-column-width': `${props.viewList ? TREE_LAYOUT.viewBoardColumnWidth : TREE_LAYOUT.dailyBoardColumnWidth}px`,
    '--task-board-column-gap': `${TREE_LAYOUT.dailyBoardColumnGap}px`,
    '--task-board-padding': `${TREE_LAYOUT.dailyBoardPadding}px` } : {}) }));
watch([() => props.searchNodeId, () => props.selectedTaskId], async ([nodeId, taskId], [previousNodeId, previousTaskId]) => {
  const searchChanged = Boolean(nodeId && nodeId !== previousNodeId);
  if (!searchChanged && (!taskId || taskId === previousTaskId)) return;
  const task = props.tasks.find(task => searchChanged ? task.id === nodeId || task.viewOccurrenceIds?.includes(nodeId) : task.taskId === taskId);
  if (!task) return;
  // Clicking/right-clicking an already visible card is selection, not navigation.
  // In particular, "all" must not narrow itself to that task's assignee.
  if (props.viewList && !searchChanged && tasks.value.some(row => row.taskId === task.taskId)) return;
  // List search is only a highlight in the user's current display. Keep its
  // filters intact; explicit detail navigation and other boards still reveal.
  if (!props.viewList || !searchChanged) {
    if (props.viewList && !matchesViewBoardRelationship(task, relationship.value, subject.value)) {
      relationship.value = matchesViewBoardRelationship(task, "responsible", subject.value) ? "responsible"
        : matchesViewBoardRelationship(task, "initiated", subject.value) ? "initiated" : "other";
      assignee.value = "all";
    }
    if (!matchesOutgoingHorizon(task, horizon.value)) horizon.value = "all";
    if (props.dailyWork && props.direction !== task.dailyWorkRelationship) {
      emit("direction-change", task.dailyWorkRelationship);
      await nextTick();
    }
    if (!props.viewList || (assignee.value !== "all" && assignee.value !== viewBoardPersonId(task, relationship.value))) {
      const target = props.viewList ? viewBoardPersonId(task, relationship.value) : boardPersonId(task, incoming.value);
      assignee.value = props.viewList && target === "unassigned" ? "all" : target;
    }
    if (selectedPerson.value && !matchesPerson(selectedPerson.value)) peopleSearch.value = "";
  }
  await nextTick();
  const personRow = root.value?.querySelector('.task-outgoing-person.is-selected');
  const peopleList = personRow?.closest('.task-outgoing-people-list');
  if (personRow && peopleList && (!props.viewList || !searchChanged)) {
    const scale = root.value.getBoundingClientRect().height / root.value.offsetHeight;
    const rowRect = personRow.getBoundingClientRect(), listRect = peopleList.getBoundingClientRect();
    if (rowRect.top < listRect.top) peopleList.scrollTop -= (listRect.top - rowRect.top) / scale;
    else if (rowRect.bottom > listRect.bottom) peopleList.scrollTop += (rowRect.bottom - listRect.bottom) / scale;
  }
  const card = [...(root.value?.querySelectorAll('[data-task-id]') || [])].find(card => card.dataset.taskId === task.taskId);
  const column = card?.closest('.task-board-cards');
  if (card && column) {
    const scale = root.value.offsetHeight ? root.value.getBoundingClientRect().height / root.value.offsetHeight : 1;
    const cardRect = card.getBoundingClientRect(), columnRect = column.getBoundingClientRect();
    if (cardRect.top < columnRect.top) column.scrollTop -= (columnRect.top - cardRect.top) / scale;
    else if (cardRect.bottom > columnRect.bottom) column.scrollTop += (cardRect.bottom - columnRect.bottom) / scale;
  }
});
</script>

<template>
  <section ref="root" class="task-outgoing-board" :style="style" :data-node-id="layoutNode.id"
    :class="{ 'is-daily-work': dailyWork, 'is-view-list': viewList }"
    :data-ai-surface="viewList ? 'task.view.board' : dailyWork ? 'task.daily-work.board' : 'task.outgoing.board'"
    :aria-label="viewList ? `${layoutNode.source.title}任务列表` : dailyWork ? '交办提醒看板' : '我交办他人的任务看板'"
    @pointerdown.stop="emit('activate')" @focusin="emit('activate')" @wheel.stop="scrollViewList" @scroll.capture="rememberViewState" @keydown.stop @dblclick.stop @contextmenu.stop.prevent>
    <div class="task-outgoing-board-content">
    <aside class="task-outgoing-people" :aria-label="viewList ? '任务筛选' : '交办人员'">
      <div v-if="viewList" class="task-outgoing-relationships" role="radiogroup" aria-label="任务关系">
        <label v-for="option in relationshipOptions" :key="option.value"
          class="task-outgoing-person task-outgoing-relationship" :class="{ 'is-selected': relationship === option.value }">
          <input type="radio" :name="`view-relationship:${instanceId}`" :value="option.value"
            :aria-label="option.label" :aria-description="option.description"
            :checked="relationship === option.value" :disabled="busy" @change="selectRelationship(option.value)" />
          <span class="task-outgoing-person-name">{{ option.label }}</span>
          <span class="task-outgoing-person-count" aria-hidden="true">{{ option.count }}</span>
        </label>
      </div>
      <label class="task-outgoing-search">
        <Search :size="14" aria-hidden="true" />
        <input v-model="peopleSearch" type="search" :aria-label="`搜索${peopleLabel}`" :placeholder="viewList ? `搜索${peopleLabel}` : '搜索人员'"
          autocomplete="off" @keydown.esc.stop="peopleSearch = ''" />
      </label>
      <component :is="viewList ? TaskPoolScrollArea : 'div'"
        :class="viewList ? 'task-outgoing-people-scroll' : 'task-outgoing-people-list'"
        v-bind="viewList ? { viewportClass: 'task-outgoing-people-list', viewportRole: 'radiogroup',
          viewportLabel: peopleLabel, scrollbarLabel: `滚动${peopleLabel}`, mapGestures: true }
          : { role: 'radiogroup', 'aria-label': peopleLabel }">
        <div v-for="group in assigneeGroups" :key="group.value" class="task-outgoing-people-group"
          :role="group.label ? 'group' : undefined" :aria-label="group.label || undefined">
        <label v-for="person in group.options" :key="person.value" class="task-outgoing-person"
          :class="{ 'is-selected': assignee === person.value }" :title="person.name || person.label">
          <input type="radio" :name="`outgoing-assignee:${instanceId}`" :value="person.value"
            :checked="assignee === person.value" :disabled="busy"
            :aria-label="`${person.label}，${person.description}`" @change="selectAssignee(person.value)" />
          <Building2 v-if="viewList && ['company', 'department'].includes(person.group)" class="task-outgoing-person-icon" :size="14" aria-hidden="true" />
          <UserRound v-else-if="viewList && person.group === 'member'" class="task-outgoing-person-icon" :size="14" aria-hidden="true" />
          <span class="task-outgoing-person-name">{{ person.label }}</span>
          <span class="task-outgoing-person-count" aria-hidden="true">{{ person.count }}</span>
        </label>
        </div>
        <p v-if="!filteredPeople.length" class="task-outgoing-people-empty" role="status">
          {{ options.length ? '没有匹配的人员' : dailyWork ? '暂无待处理提醒' : '暂无交办人员' }}
        </p>
      </component>
    </aside>
    <TaskTimelineBoard embedded :tasks="tasks" :today="today" :busy="busy" :overlay-scrollbars="viewList"
      @stage-count-change="resizeColumns"
      :hidden-stages="hiddenStages"
      :hide-stage-counts="viewList ? ['completed', 'terminated'] : []"
      :hide-empty-stages="viewList ? [] : dailyWork ? ['unassigned', 'pending_acceptance', 'completion_confirmation', 'termination_confirmation', 'leader_intervention', 'completed', 'terminated'] : ['unassigned']"
      :selected-task-id="selectedTaskId" :search-node-id="searchNodeId"
      :show-workflow-state="false" :show-assignee="false"
      :show-estimated-completion-date="showEstimatedCompletionDate"
      @open-task="emit('open-task', $event)" @complete="emit('complete', $event)"
      @task-accept="emit('task-accept', $event)"
      @task-context-menu="emit('task-context-menu', $event)">
      <template #heading>
        <label v-if="viewList" class="task-outgoing-search task-outgoing-task-search">
          <Search :size="14" aria-hidden="true" />
          <input v-model="taskSearch" type="search" aria-label="搜索当前列表任务" placeholder="搜索当前列表任务"
            autocomplete="off" @keydown.esc.stop="taskSearch = ''" />
        </label>
        <template v-else>
          <h2 class="task-outgoing-person-heading">{{ selectedPerson?.label || (incoming ? '他人交办我的' : '我交办他人的') }}</h2>
          <span class="task-outgoing-total" aria-live="polite">{{ tasks.length }} 项{{ dailyWork ? '提醒' : '任务' }}</span>
        </template>
        <template v-if="dailyWork && layoutNode.source.dailyWorkStatus">
          <button v-if="layoutNode.source.dailyWorkReload" type="button" class="task-daily-board-retry"
            :disabled="busy" @click="emit('reload-reminders')">{{ layoutNode.source.dailyWorkStatus }}</button>
          <span v-else class="task-daily-board-status" role="status">{{ layoutNode.source.dailyWorkStatus }}</span>
        </template>
        <div v-if="!dailyWork" class="task-outgoing-controls">
        <div class="task-segmented task-outgoing-horizon" role="group" :aria-label="viewList ? '任务周期' : '交办任务周期'">
          <button v-for="option in horizons" :key="option.value" type="button"
            :class="{ active: horizon === option.value }" :aria-pressed="horizon === option.value"
            :disabled="busy" @click="selectHorizon(option.value)">{{ option.label }}</button>
        </div>
        </div>
      </template>
      <template #card="{ task }">
        <MindMapNode class="task-outgoing-card" :data-task-id="task.taskId" :layout-node="taskLayout(task)"
          flow-layout :variant="viewList ? 'list' : 'pool'" :compact-card="viewList" suppress-rename
          :drag-enabled="viewList && referenceDragEnabled && !busy" :external-reference-enabled="viewList"
          :dragging="draggingId === (task.sourceId || task.id)" :today="today"
          :direct-metadata-edit="viewList && !busy"
          :inline-meta-editor="inlineMetaEditor.nodeId === (task.sourceId || task.id) ? inlineMetaEditor : {}"
          :assignee-options="assigneeOptions" :rename-meta-saving="renameMetaSaving"
          :selected-id="selectedTaskId === task.taskId ? task.sourceId || task.id : ''"
          :search-current="searchNodeId === task.id || task.viewOccurrenceIds?.includes(searchNodeId)"
          :suppress-select="busy || suppressSelectId === (task.sourceId || task.id)" :workflow-saving="busy"
          :context-menu-enabled="!busy && !dailyWork" :branch-context-menu-enabled="false"
          :show-task-workflow-state="showWorkflowState" :show-task-assignee="showAssignee"
          :show-task-planning-horizon="showPlanningHorizon" :show-task-source="showSource"
          :suppress-workflow-label="viewList"
          :show-task-estimated-completion-date="showEstimatedCompletionDate"
          @select="emit('open-task', task)" @task-complete="emit('complete', $event)"
          @drag-start="(event, node) => emit('reference-drag-start', event, node)"
          @task-accept="emit('task-accept', $event)"
          @node-meta-edit="emit('node-meta-edit', { ...$event, surface: 'list' })"
          @reminder-action="(action, target) => emit('reminder-action', action, target)"
          @context-menu="emit('task-context-menu', { ...$event, ...(viewList ? { surface: 'list' } : {}) })" />
      </template>
    </TaskTimelineBoard>
    </div>
  </section>
</template>

<style scoped>
.task-outgoing-board { position: absolute; display: flex; min-width: 0; pointer-events: auto; border: 1px solid var(--task-border); border-radius: 10px; background: var(--task-surface); box-shadow: 0 2px 6px rgb(15 23 42 / 6%); overflow: hidden; }
.task-outgoing-board-content { display: flex; flex: 1; min-width: 0; min-height: 0; }
.is-view-list :deep(.task-board-stages) { overflow-x: hidden; }
.is-view-list :deep(.task-board-scroll-area) {
  --pool-scroll-content-padding: calc(var(--task-unread-badge-size) / 2 + 2px) calc(var(--task-unread-badge-size) / 2 - 2px) 6px 6px;
}
.task-outgoing-board.is-daily-work { flex-direction: column; }
.is-daily-work :deep(.task-board-heading) { flex-wrap: nowrap; }
.task-daily-board-status { flex: none; margin-left: auto; color: var(--task-muted); font-size: 12px; }
.task-daily-board-retry { margin-left: auto; border: 1px solid var(--task-border); border-radius: 6px; padding: 4px 8px; background: var(--task-surface); color: var(--task-primary); font: inherit; font-size: 12px; cursor: pointer; }
.task-daily-board-retry:focus-visible { outline: 2px solid var(--task-primary); outline-offset: 2px; }
.task-outgoing-people { flex: 0 0 var(--outgoing-people-width); min-width: 0; min-height: 0; display: flex; flex-direction: column; border-right: 1px solid var(--task-border); }
.task-outgoing-relationships { flex: none; padding: 8px 8px 4px; border-bottom: 1px solid var(--task-border); }
.task-outgoing-person.task-outgoing-relationship { min-height: 32px; font-size: 12px; }
.task-outgoing-search { display: flex; align-items: center; gap: 6px; min-width: 0; margin: 10px 8px; padding: 0 8px; height: 34px; flex: none; border: 1px solid var(--task-control-border); border-radius: 6px; color: var(--task-muted); }
.task-outgoing-search:focus-within { border-color: var(--task-primary); box-shadow: 0 0 0 2px var(--task-primary-soft); }
.task-outgoing-search svg { flex: none; }
.task-outgoing-search input { width: 100%; min-width: 0; padding: 0; border: 0; outline: none; background: transparent; color: var(--task-body); font: inherit; font-size: 12px; }
.task-outgoing-search input::placeholder { color: var(--task-muted); }
.task-outgoing-task-search { flex: 0 1 var(--task-board-column-width); margin: 0; }
.task-outgoing-people-list { overflow-y: auto; overscroll-behavior: contain; min-height: 0; flex: 1; padding: 0 8px 8px; }
.task-outgoing-people-scroll { --pool-scroll-content-padding: 0 8px 8px; --pool-scroll-content-gap: 0px; }
.task-outgoing-person { position: relative; display: flex; align-items: center; gap: 8px; min-width: 0; min-height: 36px; padding: 6px 8px; margin-bottom: 4px; border: 1px solid transparent; border-radius: 6px; color: var(--task-body); font-size: 13px; cursor: pointer; }
.task-outgoing-person input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: inherit; }
.task-outgoing-person:hover { background: var(--task-surface-soft); }
.task-outgoing-person.is-selected { background: var(--task-primary-soft); color: var(--task-primary); border-color: var(--task-primary); }
.task-outgoing-person:has(input:focus-visible) { outline: 2px solid var(--task-primary); outline-offset: -2px; }
.task-outgoing-person:has(input:disabled) { opacity: .55; cursor: default; }
.task-outgoing-person-icon { flex: none; }
.task-outgoing-person-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.task-outgoing-person-count { flex: none; padding: 0 6px; min-width: 22px; line-height: 18px; border: 1px solid var(--task-border); border-radius: 10px; background: var(--task-surface); text-align: center; color: var(--task-muted); font-size: 11px; font-variant-numeric: tabular-nums; }
.is-selected .task-outgoing-person-count { border-color: transparent; color: var(--task-primary); }
.task-outgoing-people-empty { margin: 16px 0; text-align: center; color: var(--task-muted); font-size: 12px; }
.task-outgoing-person-heading { min-width: 0; max-width: 70%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.task-outgoing-total { color: var(--task-muted); font-size: 12px; }
.task-outgoing-controls { display: flex; align-items: center; flex: none; gap: 8px; margin-left: auto; }
.task-outgoing-card { flex: none; min-width: 0; }
</style>
