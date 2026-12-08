<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { Inbox } from "@lucide/vue";
import MindMapNode from "@/components/MindMapNode.vue";
import MindMapDragPointer from "@/components/MindMapDragPointer.vue";
import TaskPoolScrollArea from "./TaskPoolScrollArea.vue";
import { TREE_LAYOUT } from "@/treeLayout";
import { NODE_DRAG_THRESHOLD } from "@/taskTreeDrop";
import { isTaskWorkflowColorEnabled } from "@/taskTreeWorkflowFilter";
import { formatTaskSource } from "@/taskSource";
import { applicationDepartmentOrder } from "@/taskDepartmentOrder";
import { pendingPoolItems, poolReferenceSupported } from "@/taskPoolAcceptance";

const props = defineProps({ items: { type: Array, default: () => [] }, open: Boolean, loading: Boolean,
  departments: { type: Array, default: () => [] },
  embedded: Boolean, layoutNode: Object, department: Boolean,
  error: { type: String, default: "" }, busy: Boolean, pendingIds: { type: Array, default: () => [] },
  enabled: Boolean, acceptanceSupported: Boolean, independentAcceptanceSupported: Boolean,
  recipient: Object, readOnly: Boolean, storageKey: String, ownerUserId: String,
  dropState: { type: String, default: "" }, today: String,
  workflowFilterStates: Array, workflowSavingTaskId: String,
  showTaskWorkflowState: { type: Boolean, default: true },
  showTaskPlanningHorizon: { type: Boolean, default: true },
  showTaskSource: { type: Boolean, default: true },
  showTaskAssignee: { type: Boolean, default: true },
  showTaskEstimatedCompletionDate: { type: Boolean, default: true } });
const emit = defineEmits(["toggle", "refresh", "seen", "detail", "drag", "task-complete", "task-accept"]);
const trigger = ref(null), panel = ref(null);
const scrollArea = ref(null);
const panelId = `task-pool-${useId()}`;
const canDrag = computed(() => props.open && props.enabled && !props.busy && !props.readOnly);
const canDragItem = item => canDrag.value && poolReferenceSupported(props, item);
const draggingTaskId = ref("");
const locatedTaskId = ref("");
const dragPointer = ref(null);
const pending = computed(() => new Set(props.pendingIds));
function viewSource(source) {
  if (source.key === `person:${props.ownerUserId}` || source.key === "view:personal") {
    return { key: "view:personal", name: formatTaskSource(source, props.ownerUserId) };
  }
  return { ...source, name: formatTaskSource(source, props.ownerUserId) };
}
const sourceCollator = new Intl.Collator("zh-CN-u-co-pinyin", { numeric: true, sensitivity: "base" });
const departmentOrder = computed(() => applicationDepartmentOrder(props.departments));
function sourceRank(key) {
  if (key === "view:personal") return 0;
  if (key === "company") return 1;
  if (key.startsWith("department:")) return 2;
  if (key.startsWith("person:")) return 3;
  if (key.startsWith("view:")) return 4;
  return 5;
}
function compareSources(a, b) {
  return sourceRank(a.key) - sourceRank(b.key)
    || (a.key.startsWith("department:") && b.key.startsWith("department:")
      ? (departmentOrder.value.get(a.key.slice(11)) ?? Infinity) - (departmentOrder.value.get(b.key.slice(11)) ?? Infinity) : 0)
    || sourceCollator.compare(a.name, b.name) || sourceCollator.compare(a.key, b.key);
}
const items = computed(() => {
  return pendingPoolItems(props.items, props.recipient).filter(item => (item.task.recordOrigin || item.task.record_origin) !== "external"
      || !pending.value.has(String(item.task.id)))
    .map(item => ({ ...item, creationSource: item.source, source: viewSource(item.source) }));
});
const newCount = computed(() => items.value.filter((item) => item.isNew).length);
const cards = computed(() => (props.open ? items.value : []).map((item) => ({ ...item, layout: {
  id: item.node.id,
  source: { ...item.node, source: item.creationSource, canMove: canDragItem(item), personalWorkReadOnly: props.readOnly,
    cardActionsSuppressed: props.busy || !props.enabled,
    availableProcessActions: props.enabled && !props.readOnly && !props.busy ? item.task.availableProcessActions : [] },
  x: 0, y: 0, width: TREE_LAYOUT.taskWidth, height: TREE_LAYOUT.nodeHeight,
  isRoot: false, childCount: 0, expanded: false,
} })));
const groups = computed(() => {
  const result = new Map();
  for (const item of cards.value) {
    if (!result.has(item.source.key)) result.set(item.source.key, { ...item.source, items: [] });
    result.get(item.source.key).items.push(item);
  }
  return [...result.values()].sort(compareSources);
});
watch(() => props.storageKey, () => { locatedTaskId.value = ""; cancel(); });
function close() { emit("toggle", false); nextTick(() => trigger.value?.focus()); }
const embeddedStyle = computed(() => props.embedded && props.layoutNode ? {
  left: `${props.layoutNode.x}px`, top: `${props.layoutNode.y}px`,
  width: `${props.layoutNode.width}px`, height: `${props.layoutNode.height}px`,
  '--pool-width': `${props.layoutNode.width}px`,
} : { '--pool-default-width': `${TREE_LAYOUT.taskPoolBoardWidth}px` });
function containsPoint(x, y) {
  return [trigger.value, props.open && panel.value].filter(Boolean).some((element) => {
    const box = element.getBoundingClientRect();
    return x >= box.left && x <= box.right && y >= box.top && y <= box.bottom;
  });
}
let drag = null;
const clickBlocked = ref(false);
function cleanup() {
  if (draggingTaskId.value) document.body.classList.remove("task-node-dragging");
  draggingTaskId.value = "";
  window.removeEventListener("pointermove", move);
  window.removeEventListener("pointerup", finish);
  window.removeEventListener("mouseup", finishMouseDrag);
  window.removeEventListener("pointercancel", cancel);
  window.removeEventListener("keydown", key);
  window.removeEventListener("blur", cancel);
}
function start(event, item) {
  if (event.button !== 0 || drag) return;
  if (event.target?.closest?.('button, input, select, textarea, a, [contenteditable="true"]')) return;
  clickBlocked.value = false;
  if (!canDragItem(item)) return;
  drag = { x: event.clientX, y: event.clientY, pointerId: event.pointerId, pointerType: event.pointerType, item, active: false };
  event.currentTarget?.focus?.({ preventScroll: true });
  dragPointer.value?.setPosition(event.clientX, event.clientY);
  window.addEventListener("pointermove", move, { passive: false });
  window.addEventListener("pointerup", finish);
  window.addEventListener("mouseup", finishMouseDrag);
  window.addEventListener("pointercancel", cancel);
  window.addEventListener("keydown", key);
  window.addEventListener("blur", cancel);
}
function move(event) {
  if (!drag || event.pointerId !== drag.pointerId) return;
  if (event.pointerType === "mouse" && !(event.buttons & 1)) { cancel(); return; }
  dragPointer.value?.setPosition(event.clientX, event.clientY);
  if (!drag.active && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < NODE_DRAG_THRESHOLD) return;
  if (!drag.active) {
    clickBlocked.value = true;
    draggingTaskId.value = String(drag.item.task.id);
    document.body.classList.add("task-node-dragging");
    window.getSelection()?.removeAllRanges();
    emit("drag", { phase: "start", item: drag.item });
  }
  drag.active = true;
  if (event.cancelable) event.preventDefault();
  emit("drag", { phase: "move", item: drag.item, clientX: event.clientX, clientY: event.clientY });
}
function finish(event) {
  if (!drag || (event.pointerId !== undefined && event.pointerId !== drag.pointerId)) return;
  const current = drag; drag = null; cleanup();
  if (current.active) {
    if (event.cancelable) event.preventDefault();
    emit("drag", { phase: "drop", item: current.item, clientX: event.clientX, clientY: event.clientY });
  }
}
function finishMouseDrag(event) { if (event.button === 0 && drag?.pointerType === "mouse") finish(event); }
function cancel() { if (drag) emit("drag", { phase: "cancel" }); drag = null; cleanup(); }
function key(event) { if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); cancel(); } }
function escapePanel() { if (drag) cancel(); else close(); }
function resetKeyboardClick(event) { if (["Enter", " "].includes(event.key)) clickBlocked.value = false; }
watch(canDrag, (value) => { if (!value) cancel(); });
onBeforeUnmount(cancel);
async function locateTask(taskId) {
  locatedTaskId.value = String(taskId);
  await nextTick();
  const row = [...(panel.value?.querySelectorAll("[data-pool-task-id]") || [])]
    .find(element => element.dataset.poolTaskId === locatedTaskId.value);
  if (!row) { locatedTaskId.value = ""; return false; }
  row.scrollIntoView({ block: "nearest", inline: "nearest" });
  row.querySelector("[data-node-id]")?.focus({ preventScroll: true });
  return true;
}
defineExpose({ containsPoint, locateTask });
</script>

<template>
  <div class="task-pool-shell" :class="{ 'is-embedded': embedded, 'is-department': department, 'is-open': open, 'is-drop-valid': dropState === 'valid', 'is-drop-invalid': dropState === 'invalid' }"
    :style="embeddedStyle" :data-node-id="layoutNode?.id" data-ai-surface="task.pool" :data-drop-state="dropState"
    :data-work-pool-return="!department ? 'true' : undefined"
    @pointerdown.stop @keydown.stop @dblclick.stop @contextmenu.stop.prevent>
    <button v-if="!embedded" ref="trigger" type="button" class="task-pool-trigger" aria-label="任务池" :aria-expanded="open" :aria-controls="panelId"
      @click="emit('toggle', !open)"><Inbox :size="16" aria-hidden="true" /><span class="task-pool-trigger-label">任务池</span>
      <span class="task-pool-count" :class="{ 'is-new': newCount }" :aria-label="newCount ? `${newCount}项新任务` : `${items.length}项待接收`">{{ newCount || items.length }}</span>
    </button>
    <aside ref="panel" :id="panelId" class="task-pool-panel" :inert="!open" :aria-hidden="!open"
      aria-label="任务池" @keydown.esc.stop.prevent="escapePanel"
      @wheel.stop.prevent="scrollArea?.scrollByWheel($event)">
      <slot name="heading"/>
      <p v-if="!enabled" class="task-pool-message" role="status">任务池尚未启用</p>
      <p v-else-if="!independentAcceptanceSupported" class="task-pool-message" role="status">任务引用与独立接收需更新服务后启用</p>
      <p v-else-if="error" class="task-pool-message" role="alert">{{ error }} <button type="button" @click="emit('refresh')">重试</button></p>
      <p v-else-if="readOnly && !loading" class="task-pool-message" role="status">{{ department ? '当前部门任务池只读' : '代看时不可操作任务池' }}</p>
      <TaskPoolScrollArea ref="scrollArea" :reset-key="storageKey" :aria-busy="loading">
        <p v-if="loading && !items.length" class="task-pool-message" role="status">正在读取任务池…</p>
        <p v-else-if="enabled && !error && !items.length" class="task-pool-message" role="status">暂无待接收任务</p>
        <section v-for="group in groups" :key="group.key" class="task-pool-group task-pool-group-frame" :aria-label="group.name">
          <h3 class="task-pool-group-title"><span>{{ group.name }}</span><span class="task-pool-group-count">{{ group.items.length }}</span></h3>
          <ul class="task-pool-list" :aria-label="`${group.name}的任务`">
            <li v-for="item in group.items" :key="item.task.id" class="task-pool-item" :data-pool-task-id="item.task.id"
              :class="{ 'is-draggable': canDragItem(item), 'is-dragging': draggingTaskId === String(item.task.id) }"
              @pointerdown.capture="clickBlocked = false" @pointerdown="start($event, item)" @keydown.capture="resetKeyboardClick">
              <MindMapNode :layout-node="item.layout" flow-layout variant="pool" compact-card :context-menu-enabled="false" suppress-rename
                :selected-id="locatedTaskId === String(item.task.id) ? item.node.id : ''"
                :drag-enabled="canDragItem(item)" :dragging="draggingTaskId === String(item.task.id)" :suppress-select="clickBlocked"
                :today="today" :workflow-color-muted="!isTaskWorkflowColorEnabled(item.layout.source, workflowFilterStates, today)"
                :show-task-workflow-state="showTaskWorkflowState" :show-task-assignee="showTaskAssignee"
                :show-task-planning-horizon="showTaskPlanningHorizon" :show-task-source="showTaskSource"
                :show-task-estimated-completion-date="showTaskEstimatedCompletionDate"
                :workflow-saving="busy || !enabled || workflowSavingTaskId === String(item.task.id)"
                @drag-start="start($event, item)" @select="emit('detail', item.task.id)"
                @task-complete="emit('task-complete', $event)" @task-accept="emit('task-accept', $event)" />
            </li>
          </ul>
        </section>
      </TaskPoolScrollArea>
    </aside>
    <MindMapDragPointer ref="dragPointer" :active="Boolean(draggingTaskId)" />
  </div>
</template>

<style scoped>
.task-pool-shell { --pool-width: var(--pool-default-width); --pool-gap: 12px; --pool-group-gap: 6px; --pool-group-padding: 8px; --pool-group-radius: 8px; --pool-accent: var(--mvp-accent, #2563eb); --pool-accent-soft: var(--mvp-accent-soft, #eff6ff); display: flex; flex: 0 0 auto; position: relative; min-height: 0; }
.task-pool-trigger { position: absolute; right: 0; top: 50%; transform: translateY(-50%); display: flex; flex-direction: column; align-items: center; gap: 6px; padding: 10px 8px; height: auto; white-space: nowrap; border: 1px solid var(--mvp-line); border-radius: 8px 0 0 8px; color: var(--mvp-muted); background: var(--mvp-surface); z-index: 10; }
.task-pool-trigger-label { display: block; white-space: normal; overflow-wrap: anywhere; line-height: 1.4; font-size: 13px; width: 1em; flex: none; }
.is-open .task-pool-trigger { right: var(--pool-width); }
.task-pool-count { writing-mode: horizontal-tb; border-radius: 10px; padding: 1px 5px; font-size: 11px; background: var(--mvp-bg); font-variant-numeric: tabular-nums; }
.task-pool-count.is-new { background: var(--mvp-accent, #2563eb); color: white; }
.task-pool-panel { width: 0; overflow: hidden; display: flex; flex-direction: column; gap: var(--pool-gap); padding-top: var(--pool-gap); background: var(--mvp-surface); transition: width 220ms cubic-bezier(0.16, 1, 0.3, 1); }
.is-open .task-pool-panel { width: var(--pool-width); border-left: 1px solid var(--mvp-line); }
.task-pool-shell.is-embedded { position: absolute; pointer-events: auto; }
.is-embedded .task-pool-panel { width: 100%; height: 100%; border: 1px solid var(--mvp-line); border-radius: 8px; box-shadow: 0 2px 6px #0f172a0a; transition: none; padding-bottom: var(--pool-gap); }
.task-pool-panel > * { min-width: calc(var(--pool-width) - var(--pool-gap) * 2 - 1px); margin-left: var(--pool-gap); margin-right: var(--pool-gap); }
.is-embedded .task-pool-panel > * { min-width: 0; }
.task-pool-message button { border: 0; background: none; color: var(--mvp-accent, #2563eb); font-size: 12px; }
.task-pool-group-frame { flex: none; min-width: 0; padding: var(--pool-group-padding); border: 1px solid var(--mvp-line); border-radius: var(--pool-group-radius); background: var(--mvp-surface); }
.task-pool-panel :deep(.task-pool-group-title) { display: flex; align-items: center; gap: var(--pool-group-gap); margin: 0; color: var(--mvp-muted); font-size: 12px; font-weight: 500; }
.task-pool-panel :deep(.task-pool-group-title > :first-child) { min-width: 0; overflow-wrap: anywhere; }
.task-pool-panel :deep(.task-pool-group-count) { flex: none; margin-left: auto; min-width: 2ch; padding: 1px 5px; border-radius: 4px; background: var(--mvp-bg); font-size: 11px; text-align: center; font-variant-numeric: tabular-nums; }
.task-pool-list { display: grid; gap: var(--pool-group-gap); padding: 0; margin: var(--pool-group-gap) 0 0; list-style: none; }
.task-pool-item { min-width: 0; padding: 0; margin: 0; }
.task-pool-item.is-draggable { cursor: grab; user-select: none; }
.task-pool-item.is-dragging { cursor: grabbing; }
.task-pool-message { font-size: 13px; padding: 12px 0; color: var(--mvp-muted); }
.is-drop-valid .task-pool-trigger, .is-drop-valid .task-pool-panel { outline: 2px solid var(--mvp-accent, #2563eb); background: var(--mvp-accent-soft, #eff6ff); }
.is-drop-invalid .task-pool-trigger { outline: 2px solid var(--mvp-danger, #dc2626); }
button:disabled { cursor: default; opacity: .5; }
@media (prefers-reduced-motion: reduce) { .task-pool-panel { transition: none; } }
</style>
