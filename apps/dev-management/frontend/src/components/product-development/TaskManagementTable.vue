<script setup>
import { Check, Paperclip } from "@lucide/vue";

import ProductDatePicker from "@/components/product-development/ProductDatePicker.vue";
import ProductFilterSelect from "@/components/product-development/ProductFilterSelect.vue";
import { isTaskCompleted } from "./task-completion.js";
import { taskStatusToneClass } from "./task-status-tone.js";
import {
  taskDetailPreview,
  taskProgressPreview,
} from "@/components/product-development/task-detail-preview";

const props = defineProps({
  tasks: { type: Array, default: () => [] },
  caption: { type: String, default: "任务列表" },
  completedStatus: { type: String, default: "完成" },
  completedStatuses: { type: Array, default: undefined },
  defaultStatus: { type: String, default: "" },
  defaultRisk: { type: String, default: "" },
  statusOptions: { type: Array, default: () => [] },
  riskOptions: { type: Array, default: () => [] },
  saving: { type: Boolean, default: false },
  workflowReady: { type: Boolean, default: true },
  employeesReady: { type: Boolean, default: true },
  canManageTask: { type: Function, required: true },
  canEditTaskExecution: { type: Function, required: true },
  isFieldSaving: { type: Function, required: true },
  employeeSelectValue: { type: Function, required: true },
  employeeOptionsFor: { type: Function, required: true },
});

const emit = defineEmits([
  "delete-task",
  "open-title",
  "open-detail",
  "open-project",
  "open-progress",
  "toggle-complete",
  "update-field",
  "update-owner",
]);

const detailPreviewCache = new WeakMap();
const progressPreviewCache = new WeakMap();
let titlePointerType = "";
let detailPointerType = "";
let progressPointerType = "";

function taskDetailSummary(task) {
  if (!task || typeof task !== "object") return taskDetailPreview("");
  const source = String(task.detail || "");
  const cached = detailPreviewCache.get(task);
  if (cached?.source === source) return cached.preview;
  const preview = taskDetailPreview(source);
  detailPreviewCache.set(task, { source, preview });
  return preview;
}

function taskProgressSource(task) {
  return task?.progressText ?? task?.progressHtml ?? "";
}

function taskProgressSummary(task) {
  if (!task || typeof task !== "object") return taskProgressPreview("");
  const source = String(taskProgressSource(task));
  const cached = progressPreviewCache.get(task);
  if (cached?.source === source) return cached.preview;
  const preview = taskProgressPreview(source);
  progressPreviewCache.set(task, { source, preview });
  return preview;
}

function taskAttachmentCount(task) {
  return Array.isArray(task?.attachments) ? task.attachments.length : 0;
}

function rememberTitlePointer(event) {
  titlePointerType = String(event?.pointerType || "");
}

function openTitleFromClick(task, event) {
  const pointerType = titlePointerType;
  titlePointerType = "";
  if (event?.detail === 0 || (pointerType && pointerType !== "mouse")) {
    emit("open-title", task, event?.currentTarget);
  }
}

function openTitleFromDoubleClick(task, event) {
  titlePointerType = "";
  emit("open-title", task, event?.currentTarget);
}

function taskDetailActionLabel(task) {
  const action = props.canManageTask(task) ? "编辑" : "查看";
  const attachmentCount = taskAttachmentCount(task);
  return `${action}任务详情：${task?.name || task?.taskNo || "未命名任务"}；${taskDetailSummary(task).fullText}${attachmentCount ? `；${attachmentCount} 个附件` : ""}`;
}

function taskDetailActionTitle(task) {
  const action = props.canManageTask(task) ? "编辑" : "查看";
  const attachmentCount = taskAttachmentCount(task);
  return `${taskDetailSummary(task).fullText}${attachmentCount ? ` · ${attachmentCount} 个附件` : ""}；鼠标双击${action}`;
}

function taskProgressActionLabel(task) {
  const action = props.canEditTaskExecution(task) ? "编辑" : "查看";
  return `${action}任务进展：${task?.name || task?.taskNo || "未命名任务"}；${taskProgressSummary(task).fullText}`;
}

function taskProgressActionTitle(task) {
  const action = props.canEditTaskExecution(task) ? "编辑" : "查看";
  return `${taskProgressSummary(task).fullText}；鼠标双击${action}`;
}

function rememberDetailPointer(event) {
  detailPointerType = String(event?.pointerType || "");
}

function openDetailFromClick(task, event) {
  const pointerType = detailPointerType;
  detailPointerType = "";
  if (event?.detail === 0 || (pointerType && pointerType !== "mouse")) {
    emit("open-detail", task, event?.currentTarget);
  }
}

function openDetailFromDoubleClick(task, event) {
  detailPointerType = "";
  emit("open-detail", task, event?.currentTarget);
}

function rememberProgressPointer(event) {
  progressPointerType = String(event?.pointerType || "");
}

function openProgressFromClick(task, event) {
  const pointerType = progressPointerType;
  progressPointerType = "";
  if (event?.detail === 0 || (pointerType && pointerType !== "mouse")) {
    emit("open-progress", task, event?.currentTarget);
  }
}

function openProgressFromDoubleClick(task, event) {
  progressPointerType = "";
  emit("open-progress", task, event?.currentTarget);
}

function formatDate(value) {
  return String(value || "").replaceAll("-", ".");
}

function completed(task) { return isTaskCompleted(task, props); }
</script>

<template>
  <div v-if="tasks.length" class="pd-task-table-wrap">
    <table class="pd-task-table">
      <caption class="sr-only">{{ caption }}</caption>
      <thead>
        <tr>
          <th scope="col">任务标题</th>
          <th scope="col">任务详情</th>
          <th scope="col">进展情况</th>
          <th scope="col">负责人</th>
          <th scope="col">截止日期</th>
          <th scope="col">状态</th>
          <th scope="col">风险</th>
          <th scope="col">完成日期</th>
          <th scope="col">操作</th>
          <th scope="col">所属项目阶段</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="task in tasks"
          :key="`${task.projectId}-${task.id}`"
          :data-task-id="task.id"
          :class="{ completed: completed(task) }"
        >
          <td>
            <div class="pd-task-title-cell">
              <button
                type="button"
                class="pd-task-check"
                :class="{ done: completed(task) }"
                :disabled="saving || !workflowReady || isFieldSaving(task, 'status') || !canEditTaskExecution(task)"
                :title="completed(task) ? '标记为未完成' : '标记完成'"
                :aria-label="`${completed(task) ? '标记为未完成' : '标记完成'}：${task.name || '未命名任务'}`"
                @click="emit('toggle-complete', task)"
              >
                <Check v-if="completed(task)" :size="12" aria-hidden="true" />
              </button>
              <button
                v-if="!task.fixed && canManageTask(task)"
                type="button"
                class="pd-task-title-trigger"
                :class="{ done: completed(task) }"
                :disabled="saving"
                aria-haspopup="dialog"
                aria-keyshortcuts="Enter Space"
                :aria-label="`编辑任务标题：${task.name || '未命名任务'}`"
                :title="`${task.name || '未命名任务'}；鼠标双击编辑`"
                @pointerdown="rememberTitlePointer"
                @click="openTitleFromClick(task, $event)"
                @dblclick.prevent="openTitleFromDoubleClick(task, $event)"
              >{{ task.name || "未命名任务" }}</button>
              <strong v-else :class="{ done: completed(task) }">{{ task.name }}</strong>
              <span v-if="task.fixed" class="pd-fixed-task">固定</span>
            </div>
          </td>
          <td class="pd-task-detail-cell">
            <button
              type="button"
              class="pd-task-detail-trigger"
              aria-haspopup="dialog"
              aria-keyshortcuts="Enter Space"
              :aria-label="taskDetailActionLabel(task)"
              :title="taskDetailActionTitle(task)"
              @pointerdown="rememberDetailPointer"
              @click="openDetailFromClick(task, $event)"
              @dblclick.prevent="openDetailFromDoubleClick(task, $event)"
            >
              <span>{{ taskDetailSummary(task).text }}</span>
              <em v-if="taskAttachmentCount(task)" :aria-label="`${taskAttachmentCount(task)} 个附件`">
                <Paperclip :size="12" aria-hidden="true" />{{ taskAttachmentCount(task) }}
              </em>
            </button>
          </td>
          <td class="pd-task-detail-cell">
            <button
              type="button"
              class="pd-task-detail-trigger pd-task-progress-trigger"
              aria-haspopup="dialog"
              aria-keyshortcuts="Enter Space"
              :aria-label="taskProgressActionLabel(task)"
              :title="taskProgressActionTitle(task)"
              @pointerdown="rememberProgressPointer"
              @click="openProgressFromClick(task, $event)"
              @dblclick.prevent="openProgressFromDoubleClick(task, $event)"
            >
              <span>{{ taskProgressSummary(task).text }}</span>
            </button>
          </td>
          <td>
            <ProductFilterSelect
              :model-value="employeeSelectValue(task.assigneeUserId, task.owner)"
              class="pd-table-select-control"
              :options="employeeOptionsFor(task.assigneeUserId, task.owner)"
              :clearable="false"
              :disabled="saving || !employeesReady || isFieldSaving(task, 'owner') || !canManageTask(task)"
              clear-value=""
              placeholder="未指定"
              search-placeholder="搜索姓名、工号或部门"
              aria-label="选择任务负责人"
              control-height="30px"
              menu-width="240px"
              teleport-menu
              @change="emit('update-owner', task, $event)"
            />
          </td>
          <td>
            <ProductDatePicker
              :model-value="task.due || ''"
              class="pd-table-date-control"
              :disabled="saving || isFieldSaving(task, 'due') || !canManageTask(task)"
              aria-label="选择任务截止日期"
              control-height="30px"
              @change="emit('update-field', task, 'due', $event)"
            />
          </td>
          <td>
            <ProductFilterSelect
              :model-value="task.status || defaultStatus"
              class="pd-table-select-control pd-task-status-select pd-task-status-control"
              :class="taskStatusToneClass(task.status || defaultStatus)"
              :options="statusOptions"
              :searchable="false"
              :clearable="false"
              :disabled="saving || !workflowReady || isFieldSaving(task, 'status') || !canEditTaskExecution(task) || !statusOptions.length"
              :clear-value="defaultStatus"
              aria-label="选择任务状态"
              control-height="30px"
              menu-width="140px"
              teleport-menu
              @change="emit('update-field', task, 'status', $event)"
            />
          </td>
          <td>
            <ProductFilterSelect
              :model-value="task.risk || defaultRisk"
              class="pd-table-select-control"
              :options="riskOptions"
              :searchable="false"
              :clearable="false"
              :disabled="saving || !workflowReady || isFieldSaving(task, 'risk') || !canEditTaskExecution(task) || !riskOptions.length"
              :clear-value="defaultRisk"
              aria-label="选择任务风险"
              control-height="30px"
              menu-width="120px"
              teleport-menu
              @change="emit('update-field', task, 'risk', $event)"
            />
          </td>
          <td><span class="pd-table-value">{{ formatDate(task.completedAt) || "—" }}</span></td>
          <td>
            <span v-if="task.fixed" class="pd-task-required">必做</span>
            <button
              v-else-if="canManageTask(task)"
              type="button"
              class="pd-danger-text"
              :disabled="saving || isFieldSaving(task, 'delete')"
              :aria-label="`删除任务：${task.name || '未命名任务'}`"
              @click="emit('delete-task', task)"
            >删除</button>
          </td>
          <td class="pd-task-project-stage">
            <button
              type="button"
              class="pd-task-project-link"
              aria-haspopup="dialog"
              :aria-label="`查看项目详情：${task.projectName}，${task.stage}`"
              @click="emit('open-project', task, $event.currentTarget)"
            >
              <span class="pd-task-project-name">{{ task.projectName }}</span>
              <span class="pd-task-project-meta">{{ task.stage }} · {{ task.projectType }}</span>
            </button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <div v-else class="pd-task-group-empty">暂无任务</div>
</template>

<style scoped>
.pd-task-table-wrap { width: 100%; min-width: 0; overflow-x: auto; }
.pd-task-table { width: 100%; min-width: 1690px; border-collapse: collapse; table-layout: fixed; }
.pd-task-table th,
.pd-task-table td { border-bottom: 1px solid #dce3ea; padding: 8px; text-align: left; vertical-align: middle; }
.pd-task-table th { position: sticky; top: 0; z-index: 1; background: #f8fafc; color: #687386; font-size: 11px; font-weight: 700; white-space: nowrap; }
.pd-task-table td { color: #425064; font-size: 11px; }
.pd-task-table th:nth-child(1) { width: 16%; }
.pd-task-table th:nth-child(2) { width: 13.5%; }
.pd-task-table th:nth-child(3) { width: 13.5%; }
.pd-task-table th:nth-child(4) { width: 9%; }
.pd-task-table th:nth-child(5) { width: 10%; }
.pd-task-table th:nth-child(6) { width: 9%; }
.pd-task-table th:nth-child(7) { width: 6.5%; }
.pd-task-table th:nth-child(8) { width: 8%; }
.pd-task-table th:nth-child(9) { width: 4.5%; }
.pd-task-table th:nth-child(10) { width: 10.5%; }
.pd-task-table tr:last-child td { border-bottom: 0; }
.pd-task-table tr.completed { background: #eef1f4; }
.pd-task-title-cell { display: flex; min-width: 0; align-items: center; gap: 7px; }
.pd-task-title-cell strong { min-width: 0; flex: 1 1 auto; overflow: hidden; color: #1f2933; font-size: 12px; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
.pd-task-title-cell strong.done { text-decoration: line-through; text-decoration-thickness: 1.5px; }
.pd-task-title-trigger { display: flex; width: 100%; height: 30px; min-width: 0; flex: 1 1 auto; align-items: center; overflow: hidden; border: 1px solid #c7d2dc; border-radius: 6px; background: #fff; appearance: none; margin: 0; padding: 0 8px; color: #1f2933; cursor: pointer; font-family: inherit; font-size: 12px; font-weight: 700; line-height: normal; text-align: left; text-overflow: ellipsis; vertical-align: middle; white-space: nowrap; }
.pd-task-title-trigger:not(:disabled):hover { border-color: #a9c2ff; background: #f8fbff; color: #1f57c9; }
.pd-task-title-trigger:focus-visible { border-color: #246bfe; outline: 0; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.pd-task-title-trigger.done { text-decoration: line-through; text-decoration-thickness: 1.5px; }
.pd-task-title-trigger:disabled { cursor: not-allowed; opacity: .58; }
.pd-task-check { display: inline-flex; width: 18px; height: 18px; flex: 0 0 18px; align-items: center; justify-content: center; border: 1px solid #c6d1df; border-radius: 4px; background: #fff; color: #fff; cursor: pointer; }
.pd-task-check.done { border-color: #0f8f72; background: #0f8f72; }
.pd-task-check:disabled { cursor: not-allowed; opacity: .58; }
.pd-table-input { width: 100%; min-width: 0; height: 30px; border: 1px solid #c7d2dc; border-radius: 6px; background: #fff; padding: 0 8px; color: #334155; outline: 0; font-size: 11px; }
.pd-table-input:focus { border-color: #246bfe; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.pd-table-input:disabled { background: #f8fafc; color: #64748b; }
.pd-task-detail-cell { min-width: 0; }
.pd-task-detail-trigger { display: flex; width: 100%; height: 30px; min-width: 0; align-items: center; gap: 7px; overflow: hidden; border: 1px solid #c7d2dc; border-radius: 6px; background: #fff; appearance: none; margin: 0; padding: 0 8px; color: #687386; cursor: pointer; font-family: inherit; font-size: 11px; line-height: normal; text-align: left; vertical-align: middle; white-space: nowrap; }
.pd-task-detail-trigger:hover { border-color: #a9c2ff; background: #f8fbff; color: #1f57c9; }
.pd-task-detail-trigger:focus-visible { border-color: #246bfe; outline: 0; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.pd-task-detail-trigger > span { min-width: 0; overflow: hidden; flex: 1 1 auto; text-overflow: ellipsis; }
.pd-task-detail-trigger > em { display: inline-flex; flex: 0 0 auto; align-items: center; gap: 2px; color: #246bfe; font-size: 10px; font-style: normal; font-weight: 800; }
.pd-table-select-control,
.pd-table-date-control { width: 100%; min-width: 0; }
.pd-task-status-control { --pd-task-status-border: #cfd8e3; --pd-task-status-surface: #eef2f6; --pd-task-status-text: #566477; }
.pd-task-status-tone--active { --pd-task-status-border: #b7cafa; --pd-task-status-surface: #e9f0ff; --pd-task-status-text: #1f57c9; }
.pd-task-status-tone--done { --pd-task-status-border: #a9ddcb; --pd-task-status-surface: #e3f7ef; --pd-task-status-text: #0f8f72; }
.pd-task-status-tone--review { --pd-task-status-border: #ead19d; --pd-task-status-surface: #fff3d8; --pd-task-status-text: #a65f0b; }
.pd-task-status-tone--blocked { --pd-task-status-border: #e9b8b4; --pd-task-status-surface: #fff0ef; --pd-task-status-text: #c83f39; }
.pd-task-status-control :deep(.pd-searchable-filter-control) { border-color: var(--pd-task-status-border); background: var(--pd-task-status-surface); transition: background-color 120ms ease, border-color 120ms ease, box-shadow 120ms ease; }
.pd-task-status-control :deep(input),
.pd-task-status-control :deep(.pd-searchable-filter-chevron) { color: var(--pd-task-status-text); font-weight: 700; }
.pd-table-value { display: inline-flex; width: 100%; min-height: 30px; align-items: center; justify-content: flex-start; color: #687386; font-size: 11px; white-space: nowrap; }
.pd-fixed-task,
.pd-task-required { display: inline-flex; flex-shrink: 0; min-height: 21px; align-items: center; border-radius: 999px; padding: 0 7px; font-size: 10px; white-space: nowrap; }
.pd-fixed-task { background: #e9f0ff; color: #1f57c9; }
.pd-task-required { background: #eef2f6; color: #687386; }
.pd-danger-text { border: 0; background: transparent; color: #dc2626; cursor: pointer; font-size: 11px; font-weight: 750; }
.pd-danger-text:hover { color: #b91c1c; }
.pd-danger-text:disabled { cursor: not-allowed; opacity: .55; }
.pd-task-project-stage { min-width: 0; }
.pd-task-project-link { display: block; width: 100%; min-width: 0; border: 0; border-radius: 4px; background: transparent; padding: 2px; color: #246bfe; cursor: pointer; text-align: left; font-size: 13px; font-weight: 700; }
.pd-task-project-link:hover .pd-task-project-name { text-decoration: underline; }
.pd-task-project-link:focus-visible { outline: 2px solid #60a5fa; outline-offset: 2px; background: #eff6ff; }
.pd-task-project-link > span { display: block; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pd-task-project-meta { margin-top: 2px; color: #687386; font-size: 11px; font-weight: 400; }
.pd-task-group-empty { padding: 28px; color: #687386; text-align: center; font-size: 13px; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; }
</style>
