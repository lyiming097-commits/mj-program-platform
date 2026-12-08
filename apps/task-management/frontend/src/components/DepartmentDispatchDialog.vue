<script setup>
import { computed, inject, onBeforeUnmount, onMounted, provide, ref } from "vue";
import { X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import TaskTimelineBoard from "./TaskTimelineBoard.vue";
import MindMapNode from "./MindMapNode.vue";
import { departmentDispatchGroups } from "../taskWorkHub.js";
import { taskSourceNavigationKey } from "../taskSource.js";
import { TREE_LAYOUT } from "../treeLayout.js";

const props = defineProps({ scope: { type: String, default: "department" }, departments: Array, departmentId: String, groups: Array, today: String,
  busy: Boolean, readOnly: Boolean, error: String, loading: Boolean, showDates: Boolean,
  showWorkflowState: { type: Boolean, default: true }, showAssignee: { type: Boolean, default: true },
  showPlanningHorizon: { type: Boolean, default: true }, showSource: { type: Boolean, default: true } });
const emit = defineEmits(["close", "department", "detail", "progress", "retry", "reminder-action", "task-complete", "task-accept"]);
const dialog = ref(null), direction = ref("progress");
const displayGroups = computed(() => props.scope === "personal"
  ? props.groups || []
  : departmentDispatchGroups(props.groups));
const selected = computed(() => displayGroups.value.find(group => group.id === direction.value
  || group.id.endsWith(":" + direction.value)) || displayGroups.value[0]);
const progressColumns = computed(() => props.scope === "personal"
  ? [{ value: "pending_progress", label: "待登记", cardTone: "processing", tasks: selected.value?.children || [] }]
  : selected.value?.id !== "progress" ? null : [
  { value: "pending_progress", label: "待登记", cardTone: "processing", tasks: selected.value.children.filter(task => !task.progressRecorded) },
  { value: "recorded_progress", label: "已登记", cardTone: "completed", tasks: selected.value.children.filter(task => task.progressRecorded) },
]);
const navigation = inject(taskSourceNavigationKey, null);
if (navigation) provide(taskSourceNavigationKey, { ...navigation, open(node) {
  if (props.busy) return;
  emit("close");
  return navigation.open(node);
} });
onMounted(() => dialog.value.showModal());
onBeforeUnmount(() => dialog.value?.close());
function taskLayout(task) {
  // Checkpoint replies must use the reminder-specific control below: a generic
  // progress record cannot consume the receipt or enforce its required content.
  return { id: task.id, source: { ...task,
    availableProcessActions: (task.availableProcessActions || []).filter(action => action !== "progress"),
    cardActionsSuppressed: props.busy || props.readOnly,
    personalWorkReadOnly: props.readOnly || task.personalWorkReadOnly,
    dailyWorkReasons: [], dailyWorkActions: [] },
    x: 0, y: 0, width: 0, height: 0, childCount: 0, expanded: false };
}
const progressTimeFormat = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });
function progressTime(task) {
  const date = new Date(task.progressRecordedAt);
  return Number.isFinite(date.getTime()) ? progressTimeFormat.format(date) : "";
}
</script>
<template>
  <dialog ref="dialog" class="department-dispatch" :aria-label="scope === 'personal' ? '工作计划进度登记' : '部门交办提醒'" @cancel.prevent="emit('close')"
    :style="{ '--task-board-column-width': `minmax(${TREE_LAYOUT.viewBoardColumnWidth}px, 1fr)` }"
    v-backdrop-dismiss="() => emit('close')" @keydown.stop>
    <div class="dispatch-body">
      <header><select v-if="scope === 'department'" aria-label="交办提醒部门" :value="departmentId" @change="emit('department', $event.target.value)">
        <option v-for="department in departments" :key="department.id" :value="department.id">{{ department.name }}</option>
      </select><h2>{{ scope === 'personal' ? '进度登记' : '交办提醒' }}</h2><time v-if="scope === 'personal'" class="dispatch-date" :datetime="today">{{ today }}</time><button type="button" class="mvp-icon-button" :aria-label="scope === 'personal' ? '关闭进度登记' : '关闭交办提醒'" @click="emit('close')"><X :size="16"/></button></header>
      <nav v-if="scope !== 'personal'" aria-label="交办类型"><button type="button" v-for="group in displayGroups" :key="group.id"
        :aria-pressed="selected === group" @click="direction = group.id.split(':').at(-1)">{{ group.title }} <span>{{ group.children.length }}</span></button></nav>
      <p v-if="error" role="alert">{{ error }} <button type="button" @click="emit('retry')">重试</button></p>
      <p v-else-if="loading && !selected?.children.length" role="status">{{ scope === 'personal' ? '正在读取待登记进度…' : '正在读取交办提醒…' }}</p>
      <p v-else-if="scope === 'personal' && !error && !selected?.children.length" role="status">暂无需要登记进度的任务</p>
      <TaskTimelineBoard embedded :tasks="selected?.children || []" :today="today" :busy="busy"
        :columns="progressColumns"
        :hide-empty-stages="scope === 'personal' ? ['unassigned','pending_acceptance','completion_confirmation','termination_confirmation','leader_intervention','completed','terminated'] : ['completion_confirmation','termination_confirmation','leader_intervention','completed','terminated']"
        :show-estimated-completion-date="showDates">
        <template #heading><strong>{{ selected?.title }}</strong></template>
        <template #card="{task}">
          <MindMapNode :layout-node="taskLayout(task)" flow-layout variant="pool" suppress-rename
            :drag-enabled="false" :today="today" :suppress-select="busy" :workflow-saving="busy"
            :context-menu-enabled="false" :branch-context-menu-enabled="false"
            :show-task-workflow-state="showWorkflowState" :show-task-assignee="showAssignee"
            :show-task-planning-horizon="showPlanningHorizon" :show-task-source="showSource"
            :show-task-estimated-completion-date="showDates" @select="emit('detail', task)"
            @task-complete="emit('task-complete', $event)" @task-accept="emit('task-accept', $event)">
            <template v-if="scope === 'personal' ? task.dailyWorkReasons?.length || task.dailyWorkActions?.length : task.needsResponse || task.progressRecorded" #footer>
              <div class="dispatch-card-footer" @pointerdown.stop @click.stop @keydown.stop>
                <template v-if="scope === 'personal'">
                  <span v-for="reason in task.dailyWorkReasons" :key="reason" class="dispatch-reason">{{ reason }}</span>
                  <span v-if="task.pendingProgressCount > 1" class="dispatch-reason">还有 {{ task.pendingProgressCount }} 条进度提醒待登记</span>
                  <button v-for="action in task.dailyWorkActions" :key="`${action.id}:${action.action}`" class="dispatch-progress"
                    type="button" :disabled="busy" :aria-label="`${action.reason}，${action.label}`"
                    @click="emit('reminder-action', action, $event.currentTarget)">{{ action.label }}</button>
                </template>
                <button v-else-if="task.needsResponse && !task.progressRecorded && task.canRespond"
                  class="dispatch-progress" type="button" :disabled="busy" @click="emit('progress', task)">确认进度</button>
                <span v-else-if="task.progressRecorded" class="dispatch-recorded">已登记<time v-if="progressTime(task)" :datetime="task.progressRecordedAt"> {{ progressTime(task) }}</time></span>
                <span v-else-if="task.needsResponse">待登记</span>
              </div>
            </template>
          </MindMapNode>
        </template>
      </TaskTimelineBoard>
    </div>
  </dialog>
</template>
<style scoped>
.department-dispatch{position:fixed;inset:0;margin:auto;width:min(920px,94vw);height:min(620px,82vh);max-width:94vw;max-height:82vh;padding:0;border:1px solid var(--task-border);border-radius:10px;background:var(--task-surface,white);color:var(--task-body);box-shadow:0 12px 44px #0f172a26}
.department-dispatch::backdrop{background:#0f172a40}.dispatch-body{display:flex;flex-direction:column;height:100%;min-height:0}
header,nav{display:flex;align-items:center;gap:8px;padding:10px 16px;border-bottom:1px solid var(--task-border)}
header h2{font-size:15px;margin:0}header button{margin-left:auto}select,nav button{font:inherit;font-size:13px;border:1px solid var(--task-control-border);border-radius:6px;background:var(--task-surface,white);padding:5px 9px}
nav{flex-wrap:wrap}nav button[aria-pressed=true]{background:var(--task-primary-soft);color:var(--task-primary);border-color:var(--task-primary)}
.dispatch-card-footer{display:flex;align-items:center;flex-wrap:wrap;gap:6px;width:100%;font-size:12px;color:var(--task-muted)}
.dispatch-reason{flex-basis:100%;overflow-wrap:anywhere}
.dispatch-date{font-size:12px;color:var(--task-muted);font-variant-numeric:tabular-nums}
.dispatch-card-footer .mind-node-source{margin-left:auto;max-width:100%}
.dispatch-progress{padding:2px 7px;border:1px solid var(--task-primary);border-radius:6px;background:var(--task-surface);color:var(--task-primary);font:inherit;cursor:pointer}
.dispatch-progress:disabled{opacity:.55;cursor:default}.dispatch-recorded{color:var(--task-body)}.dispatch-recorded time{margin-left:4px;font-variant-numeric:tabular-nums}
button:focus-visible,select:focus-visible{outline:2px solid var(--task-primary);outline-offset:2px}p{margin:8px 16px}
</style>
