<script setup>
import { businessPersonName } from "@/data/business-person";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  Check,
  ListChecks,
  Search,
  X,
} from "@lucide/vue";

import {
  deleteTask as deleteTaskApi,
  getTask,
  getProject,
  listProjectCards,
  listTasks,
  toErrorMessage,
  updateTask,
  updateTaskDetail,
  updateTaskExecution,
  updateTaskTitle,
  unlinkAttachment as unlinkAttachmentApi,
} from "@/api/dev-management";
import { APP_CAPABILITIES, hasAppCapability } from "@/access";
import DevManagementLoadingState from "@/components/DevManagementLoadingState.vue";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { acceptedAttachmentFiles } from "@/components/product-development/attachment-upload";
import { appendAttachment } from "@/components/product-development/attachment-upload-queue";
import ProductAttachmentLink from "@/components/product-development/ProductAttachmentLink.vue";
import ProductAttachmentPicker from "@/components/product-development/ProductAttachmentPicker.vue";
import FilterCountBadge from "./FilterCountBadge.vue";
import ProductFilterSelect from "@/components/product-development/ProductFilterSelect.vue";
import ProjectsBoard from "@/components/product-development/ProjectsBoard.vue";
import TaskManagementTable from "@/components/product-development/TaskManagementTable.vue";
import TaskProjectGroups from "./TaskProjectGroups.vue";
import TaskDepartmentFilter from "./TaskDepartmentFilter.vue";
import { buildTaskDepartmentIndex } from "./task-departments.js";
import {
  buildTaskDepartmentOwnerOptions, preserveSelectedDepartmentOwners, resolveTaskDepartmentPeople,
} from "./task-department-owners.js";
import { groupTasksByProject } from "./task-project-groups.js";
import { countTaskFilterOptions, createTaskFilterMatcher } from "./task-filter-counts.js";
import { projectCardSummary } from "./project-loading.js";
import { createScheduleResource, scheduleResourceState, scheduleDetailSnapshot } from "./schedule-loading.js";
import { buildTaskBoardProjects, buildTaskEmployeeIndex, mergeTaskList, mergeTaskRecord } from "./task-loading.js";
import {
  isTaskCompleted, taskGroupingDate, taskStatusLabel,
  taskTimeBucket as completionTimeBucket,
} from "./task-completion.js";
import {
  sanitizeTaskDetailHtml,
  sanitizeTaskProgressHtml,
  taskDetailHtml,
  taskProgressHtml,
} from "@/components/product-development/task-detail-preview";
import {
  insertRichTextHtmlAtSelection,
  placeRichTextCaretAtEnd,
  syncRichTextEditorHtml,
} from "@/components/product-development/rich-text-editor-selection";
import { taskStatusHighlightedSurface } from "@/components/product-development/task-status-tone";
import { taskRowsForStartedStages } from "@/components/product-development/task-stage-visibility";
import { useAttachmentUploadQueue } from "@/components/product-development/useAttachmentUploadQueue";
import { useDevManagementDirectories } from "@/data/useDevManagementDirectories";
import { useDevManagementNotifications } from "@/data/useDevManagementNotifications";
import { useDevManagementReferenceData } from "@/data/useDevManagementReferenceData";
import { dialogDraftSnapshot } from "@/data/dialog-draft-state";
import { subscribeProjectChange } from "@/data/project-change-events.js";
import {
  buildTaskOwnerFilterOptions,
  createTaskOwnerFilterController,
} from "@/data/task-owner-filter";

const props = defineProps({
  active: { type: Boolean, default: true },
  session: { type: Object, default: null },
});

const state = ref({ projects: [] });
const projectCards = ref([]);
const taskRecords = ref([]);
let disposed = false;
let taskWriteRevision = 0;
const resources = reactive({
  projects: scheduleResourceState(), tasks: scheduleResourceState(),
  metadata: scheduleResourceState(), employees: scheduleResourceState(), assignment: scheduleResourceState(),
});
const { notify } = useDevManagementNotifications();
const attachmentUploadQueue = useAttachmentUploadQueue();
const { defaults, loadMetadata, options, workflows } = useDevManagementReferenceData();
const riskOptions = options.riskOptions;
const taskStatusOptions = options.taskStatusOptions;
const taskWorkflow = workflows.task;
function completed(task) { return isTaskCompleted(task, taskWorkflow); }
const {
  employees,
  departments,
  departmentsLoaded,
  employeeOptions,
  loadEmployees} = useDevManagementDirectories();
const employeeIndex = computed(() => buildTaskEmployeeIndex(employees.value, employeeOptions.value));
const assignmentDirectory = useDevManagementDirectories({ purpose: "assignment" });

function employeeSelectValue(id, name) { return assignmentDirectory.employeeSelectValue(id, name); }
function employeeOptionsFor(id, name) { return assignmentDirectory.employeeOptionsFor(id, name); }
function employeeSelection(id) { return assignmentDirectory.employeeSelection(id); }
function syncTaskBoard() {
  state.value.projects = buildTaskBoardProjects(projectCards.value, taskRecords.value);
}
const projectById = computed(() => new Map(state.value.projects.map((project) => [String(project.id), project])));
const taskById = computed(() => new Map(taskRecords.value.map((task) => [String(task.id), task])));
const isActive = () => props.active && !disposed;
const loaders = {
  projects: createScheduleResource({
    state: resources.projects, isActive, fetch: () => listProjectCards(),
    commit(projects) { projectCards.value = projects.map(projectCardSummary); syncTaskBoard(); },
  }),
  tasks: createScheduleResource({
    state: resources.tasks, isActive, fetch: () => listTasks(),
    commit(tasks) { taskRecords.value = mergeTaskList(taskRecords.value, tasks); syncTaskBoard(); },
  }),
  metadata: createScheduleResource({ state: resources.metadata, isActive, fetch: () => loadMetadata(), commit() {} }),
  employees: createScheduleResource({ state: resources.employees, isActive, fetch: () => loadEmployees({ force: true, includeDepartments: true }), commit() {} }),
  assignment: createScheduleResource({ state: resources.assignment, isActive, fetch: () => assignmentDirectory.loadEmployees({ force: true }), commit() {} }),
};
const dataReady = computed(() => resources.projects.loaded && resources.tasks.loaded);
const initialLoading = computed(() => !dataReady.value && (resources.projects.loading || resources.tasks.loading));
const loading = initialLoading;
const refreshing = computed(() => dataReady.value && (resources.projects.loading || resources.tasks.loading));
const workflowReady = computed(() => resources.metadata.loaded && Boolean(taskWorkflow.completedStatus));
const employeesReady = computed(() => resources.employees.loaded);
const resourceLabels = { projects: "项目摘要", tasks: "任务列表", metadata: "任务工作流", employees: "人员目录", assignment: "指派人员目录" };
const resourceErrors = computed(() => Object.entries(resources)
  .filter(([, resource]) => resource.error)
  .map(([key, resource]) => ({ key, message: `${resourceLabels[key]}加载失败：${toErrorMessage(resource.error)}` })));
function beginTaskWrite() {
  taskWriteRevision += 1;
  loaders.tasks.invalidate();
}
onBeforeUnmount(() => {
  disposed = true;
  Object.values(loaders).forEach((loader) => loader.invalidate());
});
const saving = ref(false);
const inlineSavingFieldKeys = reactive(new Set());

const view = ref("personal");

const ownerFilterController = createTaskOwnerFilterController(props.session?.userId);
const desktopStatusSelection = ref(null);
const filters = reactive({
  owner: ownerFilterController.initialValue,
  risk: "全部",
  search: "",
  hideOldCompleted: true,
});
const departmentSelection = ref([]);
const departmentOwnerSelection = ref([]);
const knownDepartmentOwnerLabels = new Map();
const departmentIndex = computed(() => buildTaskDepartmentIndex(departments.value));
const desktopDepartmentView = computed(() => view.value === "department");
const departmentDirectoryReady = computed(() => employeesReady.value && departmentsLoaded.value && !resources.employees.error);
function desktopTaskDepartment(task) {
  return resolveTaskDepartmentPeople(task, employeeIndex.value.byId, departmentIndex.value, departmentSelection.value, departmentOwnerSelection.value);
}
const TASK_GROUP_COLLAPSE_STORAGE_KEY = "mj-dev-management.task-group-collapse.v1";
const collapsedGroups = reactive(loadTaskGroupCollapseState());
const selectedTask = ref(null);
const selectedProject = ref(null);
const projectDetailState = ref({ projects: [], requirements: [] });
const detailProjectId = ref("");
const detailStageId = ref("");
const projectDetailRef = ref(null);
const taskSearchInputRef = ref(null);
let projectDetailTrigger = null;
const selectedTaskAttachmentBusy = computed(() => (
  attachmentUploadQueue.hasPendingForTarget("task", selectedTask.value?.id)
));
const stopAttachmentUploadSync = attachmentUploadQueue.subscribe((event) => {
  if (event.entityType === "task") mergeTaskAttachment(event.entityId, event.attachment);
});
onBeforeUnmount(stopAttachmentUploadSync);
const taskModalOpen = ref(false);
const taskModalMode = ref("detail");
const taskDraft = reactive({ name: "", detail: "", progress: "" });
const taskDraftBaseline = ref("");
const taskEditorRef = ref(null);
const taskTitleInputRef = ref(null);
const taskModalCloseButtonRef = ref(null);
const taskModalError = ref("");
const taskExitConfirmOpen = ref(false);
let taskDialogTrigger = null;
let pendingTaskLeaveAction = null;
let taskOpenRequestId = 0;
let taskEditorComposing = false;
const canManageTasks = computed(() => hasAppCapability(props.session, APP_CAPABILITIES.TASK_EDIT));
const taskDraftDirty = computed(() => (
  taskModalOpen.value
  && taskModalEditable.value
  && dialogDraftSnapshot(taskDraft) !== taskDraftBaseline.value
));
const taskModalEditable = computed(() => {
  if (taskModalMode.value === "title") return canEditTaskTitle(selectedTask.value);
  if (taskModalMode.value === "progress") return canEditTaskExecution(selectedTask.value);
  return canManageTask(selectedTask.value);
});
const taskModalText = computed(() => ({
  title: {
    title: "修改任务标题",
    field: "任务标题",
    close: "关闭任务标题编辑",
    save: "保存标题",
    confirmTitle: "保存任务标题修改？",
    confirmMessage: "当前任务标题有未保存的修改。保存后关闭，或不保存并关闭。",
  },
  progress: {
    title: "进展情况",
    field: "进展情况",
    close: "关闭进展情况",
    save: "保存进展",
    confirmTitle: "保存进展修改？",
    confirmMessage: "当前进展有未保存的修改。保存后关闭，或不保存并关闭。",
  },
  detail: {
    title: "任务详情",
    field: "任务详情",
    close: "关闭任务详情",
    save: "保存详情",
    confirmTitle: "保存任务修改？",
    confirmMessage: "当前任务详情有未保存的修改。保存后关闭，或不保存并关闭。",
  },
}[taskModalMode.value]));

function canManageTask(task) {
  if (canManageTasks.value || Boolean(task?.access?.canManage)) return true;
  const project = projectById.value.get(String(task?.projectId));
  return project?.access?.canManage === true;
}

function canEditTaskTitle(task) {
  return Boolean(task && !task.fixed && canManageTask(task));
}

function canEditTaskExecution(task) {
  return canManageTask(task);
}

function canEditTaskField(task, field) {
  if (["status", "risk"].includes(field) && !workflowReady.value) return false;
  if (field === "owner" && !resources.assignment.loaded) return false;
  return ["status", "risk"].includes(field)
    ? canEditTaskExecution(task)
    : canManageTask(task);
}

function loadTaskGroupCollapseState() {
  if (typeof window === "undefined") return {};
  try {
    const saved = JSON.parse(window.localStorage.getItem(TASK_GROUP_COLLAPSE_STORAGE_KEY) || "{}");
    if (!saved || typeof saved !== "object" || Array.isArray(saved)) return {};
    return Object.fromEntries(Object.entries(saved).map(([key, value]) => [key, Boolean(value)]));
  } catch {
    return {};
  }
}

function persistTaskGroupCollapseState() {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(TASK_GROUP_COLLAPSE_STORAGE_KEY, JSON.stringify({ ...collapsedGroups }));
  } catch {
    // Task grouping remains usable when browser storage is unavailable.
  }
}

const taskRows = computed(() => state.value.projects.flatMap(taskRowsForStartedStages));

const taskStatusValues = computed(() => taskStatusOptions.slice(1));
// Missing metadata is not an intentional empty selection. Show loaded tasks
// while status controls wait for their workflow; keep an explicit [] empty.
const selectedDesktopStatusValues = computed(() => desktopStatusSelection.value
  ?? (workflowReady.value ? taskStatusValues.value : ["全部"]));
const activeTaskFilters = computed(() => ({
  ...filters,
  status: selectedDesktopStatusValues.value,
}));

const taskFilterContext = computed(() => ({
  workflow: taskWorkflow,
  matchesOwner: (task) => desktopDepartmentView.value
    ? departmentDirectoryReady.value && Boolean(desktopTaskDepartment(task))
    : ownerFilterMatches(task, filters.owner),
  ownerId: taskOwnerUserId,
  departmentOwners: departmentOwnerOptions.value,
  departmentIndex: departmentIndex.value,
}));
const taskFilterCounts = computed(() => dataReady.value && workflowReady.value
  && (!desktopDepartmentView.value || departmentDirectoryReady.value)
  ? countTaskFilterOptions(taskRows.value, activeTaskFilters.value, taskFilterContext.value) : null);
function countedOptions(options, dimension) {
  const counts = taskFilterCounts.value?.[dimension];
  return options.map((option) => ({ ...option, count: counts ? counts.get(option.value) || 0 : null }));
}

const departmentOwnerOptions = computed(() => departmentDirectoryReady.value
  ? buildTaskDepartmentOwnerOptions(employees.value, taskRows.value, departmentIndex.value)
  : []);
watch(departmentOwnerOptions, (rows) => {
  rows.forEach((row) => knownDepartmentOwnerLabels.set(row.value, row.label));
}, { flush: "sync" });
const departmentOwnerFilterOptions = computed(() => preserveSelectedDepartmentOwners(
  departmentOwnerOptions.value, departmentOwnerSelection.value, knownDepartmentOwnerLabels,
));
function updateDepartmentSelection(selection) {
  departmentSelection.value = selection.departments;
  departmentOwnerSelection.value = selection.owners;
}

const taskOwnerFilterOptions = computed(() => (
  countedOptions(buildTaskOwnerFilterOptions(employeeOptions.value, props.session), "owners")
));
const taskStatusFilterOptions = computed(() => countedOptions([
      { value: "全部", label: "全部状态", selectAll: true },
      ...taskStatusOptions.slice(1).map((status) => ({
        value: status,
        label: taskStatusLabel(status),
        highlightedSurface: taskStatusHighlightedSurface(status),
      })),
    ], "statuses"));
const taskRiskFilterOptions = computed(() => countedOptions(riskOptions.map((risk) => ({
  value: risk === "全部风险" ? "全部" : risk,
  label: risk,
})), "risks"));
const taskRiskSelectOptions = computed(() => riskOptions.slice(1));
const taskStatusSelectOptions = computed(() => taskStatusOptions.slice(1).map((status) => ({
  value: status,
  label: taskStatusLabel(status),
  highlightedSurface: taskStatusHighlightedSurface(status),
  disabled: completed(status) && status !== taskWorkflow.completedStatus,
})));
function updateTaskStatusSelection(value) {
  desktopStatusSelection.value = Array.isArray(value) ? value : [];
}
const taskTableBindings = computed(() => ({
  completedStatus: taskWorkflow.completedStatus,
  completedStatuses: taskWorkflow.completedStatuses,
  defaultStatus: defaults.task.status || "",
  defaultRisk: defaults.task.risk || "",
  statusOptions: taskStatusSelectOptions.value,
  riskOptions: taskRiskSelectOptions.value,
  saving: saving.value,
  canManageTask,
  canEditTaskExecution,
  isFieldSaving: isInlineTaskFieldSaving,
  employeeSelectValue,
  employeeOptionsFor,
  workflowReady: workflowReady.value,
  employeesReady: resources.assignment.loaded,
}));
const taskGroupListeners = {
  "toggle-group": toggleGroup,
  "delete-task": deleteTask,
  "open-title": openTaskTitle,
  "open-detail": openTaskDetail,
  "open-project": openProjectDetail,
  "open-progress": openTaskProgress,
  "toggle-complete": toggleTask,
  "update-field": updateTaskField,
  "update-owner": updateTaskOwner,
};
function projectGroups(items, keyPrefix) {
  return groupTasksByProject(items, state.value.projects, {
    keyPrefix,
    completedStatus: taskWorkflow.completedStatus,
    completedStatuses: taskWorkflow.completedStatuses,
  });
}
const filteredTasks = computed(() => {
  return taskRows.value
    .filter(createTaskFilterMatcher(activeTaskFilters.value, taskFilterContext.value))
    .sort((left, right) => view.value === "personal"
      ? (taskGroupingDate(left, taskWorkflow) || "9999-99-99").localeCompare(taskGroupingDate(right, taskWorkflow) || "9999-99-99")
        || left.projectName.localeCompare(right.projectName, "zh-CN")
        || left.name.localeCompare(right.name, "zh-CN")
      : taskStatusRank(left.status) - taskStatusRank(right.status)
        || (left.due || "9999-99-99").localeCompare(right.due || "9999-99-99")
        || left.projectName.localeCompare(right.projectName, "zh-CN"));
});
const visibleTaskCount = computed(() => filteredTasks.value.length);
const taskResultCountProps = computed(() => ({
  resultCount: taskFilterCounts.value ? visibleTaskCount.value : null,
  countsLoading: refreshing.value || !taskFilterCounts.value && !resourceErrors.value.length,
  countsError: Boolean(resourceErrors.value.length),
}));

const personalGroups = computed(() => {
  const buckets = ["早期", "本周", "本月", "次月", "后期"];
  return buckets.map((label) => {
    const items = filteredTasks.value.filter((task) => taskTimeBucket(task) === label);
    return {
      key: "time:" + label,
      label,
      items,
      openCount: items.filter((task) => !completed(task)).length,
      theme: "pd-task-time-group-" + (buckets.indexOf(label) + 1),
      projects: projectGroups(items, "time:" + label),
    };
  });
});



const departmentGroups = computed(() => {
  const groups = new Map();
  filteredTasks.value.forEach((task) => {
    const department = desktopTaskDepartment(task);
    if (!department) return;
    const departmentKey = `department:${department.value}`;
    if (!groups.has(departmentKey)) groups.set(departmentKey, { key: departmentKey, label: department.label,
      order: department.order, meta: "部门", items: [], owners: new Map() });
    const group = groups.get(departmentKey);
    const owner = taskOwnerGroupKey(task);
    if (!group.owners.has(owner)) group.owners.set(owner, { key: `${departmentKey}|owner:${owner}`,
      label: taskOwnerName(task), meta: "负责人", items: [] });
    group.items.push(task);
    group.owners.get(owner).items.push(task);
  });
  return [...groups.values()].sort((a, b) => a.order - b.order).map((group) => ({
    ...group, openCount: group.items.filter((task) => !completed(task)).length,
    owners: [...group.owners.values()].sort((a, b) => a.label.localeCompare(b.label, "zh-CN") || a.key.localeCompare(b.key)).map((owner) => ({
      ...owner, openCount: owner.items.filter((task) => !completed(task)).length,
      projects: projectGroups(owner.items, owner.key),
    })),
  }));
});

function taskOwnerName(taskOrOwner) {
  const owner = typeof taskOrOwner === "object" ? taskOrOwner?.owner : taskOrOwner;
  return businessPersonName(taskOrOwner?.assigneeUserId, owner);
}

function taskOwnerGroupKey(task) {
  return taskOwnerUserId(task) || taskOwnerName(task);
}

function taskOwnerUserId(task) {
  const value = employeeIndex.value.selectValue(task?.assigneeUserId, task?.owner);
  return value.startsWith("snapshot:") ? "" : value;
}



function ownerFilterMatches(task, filter = "全部") {
  if (filter === "全部" || filter === "全部员工") return true;
  const ownerUserId = filter.startsWith("owner:") ? filter.slice("owner:".length) : filter;
  return taskOwnerUserId(task) === ownerUserId;
}

function setView(nextView) {
  view.value = nextView;
}

function markOwnerFilterSelected() {
  ownerFilterController.markUserSelected();
}

function toggleGroup(key) {
  collapsedGroups[key] = !isCollapsed(key);
  persistTaskGroupCollapseState();
}

function isCollapsed(key) {
  const savedState = collapsedGroups[key];
  return savedState === undefined ? true : Boolean(savedState);
}

function taskTimeBucket(task) {
  return completionTimeBucket(task, taskWorkflow);
}

function taskStatusRank(status) {
  return { 未开始: 0, 进行中: 1, 完成: 2, 提前完成: 2, 延期完成: 2, 待评审: 3, 阻塞: 4 }[status] ?? 9;
}

function taskProgressSource(task) { return task?.progressText ?? task?.progressHtml ?? ""; }

function findTask(task) {
  const project = projectById.value.get(String(task.projectId));
  return { project, current: taskById.value.get(String(task.id)) };
}

function inlineTaskFieldKey(task, field) {
  return `${task?.projectId ?? ""}:${task?.id ?? task?.taskIndex ?? ""}:${field}`;
}

function isInlineTaskFieldSaving(task, field) {
  const prefix = inlineTaskFieldKey(task, "");
  return [...inlineSavingFieldKeys].some((key) => key.startsWith(prefix));
}

function expandSavedTaskPath(task) {
  if (view.value !== "personal") {
    expandDepartmentTaskPath(task);
    return;
  }
  const timeKey = `time:${taskTimeBucket(task)}`;
  collapsedGroups[timeKey] = false;
  const [project] = projectGroups([task], timeKey);
  if (project) {
    collapsedGroups[project.key] = false;
  }
  persistTaskGroupCollapseState();
}

function expandDepartmentTaskPath(task) {
  if (view.value !== "department") return;
  const department = desktopTaskDepartment(task);
  if (!department) return;
  const departmentKey = `department:${department.value}`;
  const ownerKey = `${departmentKey}|owner:${taskOwnerGroupKey(task)}`;
  collapsedGroups[departmentKey] = false;
  collapsedGroups[ownerKey] = false;
  const [project] = projectGroups([task], ownerKey);
  if (project) collapsedGroups[project.key] = false;
  persistTaskGroupCollapseState();
}

async function updateTaskField(task, field, value, extraValues = {}) {
  const { project, current } = findTask(task);
  if (!project || !current) return;
  if (!canEditTaskField(current, field)) return;
  if (field === "name" && !String(value || "").trim()) {
    notify("请填写任务名称");
    return;
  }
  const savingKey = inlineTaskFieldKey(task, field);
  if (saving.value || isInlineTaskFieldSaving(task, field)) return;
  if (field === "status" && completed(value) && value !== taskWorkflow.completedStatus) return;
  const previous = { ...current };
  const proposed = { ...current, [field]: field === "name" ? String(value).trim() : value, ...extraValues };
  if (field === "status") {
    if (value === taskWorkflow.completedStatus) proposed.risk = defaults.task.risk;
  }
  const trigger = document.activeElement?.closest?.(`[data-task-id="${task.id}"]`) ? document.activeElement : null;
  let savedTask = null;
  inlineSavingFieldKeys.add(savingKey);
  beginTaskWrite();
  try {
    const executionValues = field === "status"
      ? { status: proposed.status, ...(proposed.status === taskWorkflow.completedStatus ? { risk: proposed.risk } : {}) }
      : { risk: proposed.risk };
    const saved = ["status", "risk"].includes(field)
      ? await updateTaskExecution(current.id, executionValues, project.stages || [])
      : await updateTask(current.id, { ...proposed, projectId: task.projectId }, project.stages || []);
    replaceTask(saved);
    savedTask = taskRows.value.find((row) => String(row.id) === String(saved.id));
    if (savedTask && (["owner", "status", "due"].includes(field) || completed(savedTask))) expandSavedTaskPath(savedTask);
    notify(field === "status"
      ? "任务状态已保存"
      : field === "risk"
        ? "任务风险已保存"
        : field === "owner"
          ? "任务负责人已保存"
          : field === "due"
            ? "任务截止日期已保存"
            : "任务标题已保存");
  } catch (error) {
    Object.assign(current, previous);
    notify(toErrorMessage(error, "任务更新失败"));
  } finally {
    inlineSavingFieldKeys.delete(savingKey);
    await nextTick();
    if (savedTask && trigger && !trigger.isConnected) {
      document.querySelector(`[data-task-id="${savedTask.id}"] .pd-task-check`)?.focus?.({ preventScroll: true });
    }
  }
}

function updateTaskOwner(task, userId) {
  const employee = employeeSelection(userId);
  updateTaskField(task, "owner", employee.name, { assigneeUserId: employee.userId });
}

function toggleTask(task) {
  const nextStatus = completed(task)
    ? taskWorkflow.activeStatus
    : taskWorkflow.completedStatus;
  if (!nextStatus) {
    notify("任务工作流配置不可用，请重试");
    return;
  }
  updateTaskField(task, "status", nextStatus);
}

function fillTaskDraft(task) {
  Object.assign(taskDraft, {
    name: task.name || "",
    progress: taskProgressHtml(taskProgressSource(task)),
    detail: task.detail || "",
  });
}

function openTaskTitle(task, trigger) {
  openTask(task, "title", trigger);
}

function openTaskDetail(task, trigger) {
  openTask(task, "detail", trigger);
}

function openTaskProgress(task, trigger) {
  openTask(task, "progress", trigger);
}

function updateTaskDetailDraft(event) {
  const editor = event.currentTarget;
  taskDraft.detail = taskEditorComposing
    ? editor.innerHTML
    : sanitizeTaskDetailHtml(editor.innerHTML, { inputFormat: "html" });
  taskModalError.value = "";
}

function updateTaskProgressDraft(event) {
  const editor = event.currentTarget;
  if (taskEditorComposing) {
    taskDraft.progress = editor.innerHTML;
    taskModalError.value = "";
    return;
  }
  const sanitized = sanitizeTaskProgressHtml(editor.innerHTML, { inputFormat: "html" });
  taskDraft.progress = sanitized;
  taskModalError.value = "";
  syncRichTextEditorHtml(editor, sanitized, { preserveSelection: true });
}

function startTaskEditorComposition() {
  taskEditorComposing = true;
}

function finishTaskEditorComposition(event) {
  taskEditorComposing = false;
  if (taskModalMode.value === "progress") updateTaskProgressDraft(event);
  else updateTaskDetailDraft(event);
}

function pasteTaskProgress(event) {
  if (!canEditTaskExecution(selectedTask.value)) return;
  event.preventDefault();
  const clipboard = event.clipboardData;
  const html = clipboard?.getData("text/html") || "";
  const source = html || clipboard?.getData("text/plain") || "";
  const sanitized = sanitizeTaskProgressHtml(source, { inputFormat: html ? "html" : "text" });
  insertRichTextHtmlAtSelection(event.currentTarget, sanitized);
  updateTaskProgressDraft(event);
}

function syncTaskEditor({ preserveSelection = false } = {}) {
  if (taskModalMode.value === "title") return;
  const editor = taskEditorRef.value;
  const html = taskModalMode.value === "progress"
    ? taskProgressHtml(taskDraft.progress)
    : taskDetailHtml(taskDraft.detail);
  syncRichTextEditorHtml(editor, html, { preserveSelection });
}

async function presentTask(current, project, mode, trigger) {
  selectedProject.value = project;
  selectedTask.value = current;
  taskModalMode.value = ["title", "progress"].includes(mode) ? mode : "detail";
  fillTaskDraft(current);
  taskDraftBaseline.value = dialogDraftSnapshot(taskDraft);
  taskModalError.value = "";
  taskDialogTrigger = trigger;
  taskModalOpen.value = true;
  await nextTick();
  syncTaskEditor();
  const initialFocus = taskModalMode.value === "title"
    ? taskTitleInputRef.value
    : taskModalEditable.value ? taskEditorRef.value : taskModalCloseButtonRef.value;
  if (initialFocus === taskEditorRef.value) placeRichTextCaretAtEnd(initialFocus);
  else {
    initialFocus?.focus?.({ preventScroll: true });
    if (initialFocus === taskTitleInputRef.value) initialFocus.select?.();
  }
}

async function openTask(task, mode = "detail", trigger = document.activeElement) {
  const { project, current } = findTask(task);
  if (!project || !current || taskModalOpen.value) return;
  if (mode === "title" && !canEditTaskTitle(current)) return;
  const requestId = ++taskOpenRequestId;
  const writeRevision = taskWriteRevision;
  await presentTask(current, project, mode, trigger);
  try {
    const detail = await getTask(current.id, project.stages || []);
    if (
      requestId !== taskOpenRequestId
      || writeRevision !== taskWriteRevision || !isActive()
      || !taskModalOpen.value
      || Number(selectedTask.value?.id) !== Number(current.id)
    ) return;
    const preserveDraft = taskDraftDirty.value;
    const hydrated = { ...detail, projectId: project.id, stageId: current.stageId, stageIndex: current.stageIndex };
    replaceTask(hydrated, { fromRead: true });
    selectedTask.value = hydrated;
    if (!preserveDraft) {
      fillTaskDraft(hydrated);
      taskDraftBaseline.value = dialogDraftSnapshot(taskDraft);
      await nextTick();
      syncTaskEditor({ preserveSelection: true });
    }
  } catch {
    // The list row remains available when optional task detail loading fails.
  }
}

async function openExternalTask(taskId, { signal } = {}) {
  const blocked = () => saving.value || inlineSavingFieldKeys.size || taskDraftDirty.value
    || Boolean(projectDetailRef.value?.hasPendingChanges?.()) || attachmentUploadQueue.hasPendingUploads.value;
  if (!isActive() || signal?.aborted) return false;
  if (blocked()) throw new Error("请先保存当前任务的修改，再打开其他任务");
  const requestId = ++taskOpenRequestId;
  const writeRevision = taskWriteRevision;
  const current = () => isActive() && !signal?.aborted && requestId === taskOpenRequestId && writeRevision === taskWriteRevision;
  // Always authorize against the real detail endpoints. A stale list entry or
  // an opaque locate ID does not grant access to the target task/project.
  const detail = await getTask(taskId);
  if (!current()) return false;
  const project = await getProject(detail.projectId);
  if (!current()) return false;
  if (blocked()) throw new Error("请先保存当前任务的修改，再打开其他任务");
  if (taskModalOpen.value) closeTask();
  if (detailProjectId.value) await closeProjectDetails({ resume: false });
  if (!isActive() || signal?.aborted) return false;
  await presentTask(detail, project, "detail", document.activeElement);
  return !signal?.aborted && isActive() && taskModalOpen.value && String(selectedTask.value?.id) === String(taskId);
}

function closeTask() {
  const trigger = taskDialogTrigger;
  const leaveAction = pendingTaskLeaveAction;
  taskOpenRequestId += 1;
  taskModalOpen.value = false;
  taskExitConfirmOpen.value = false;
  selectedTask.value = null;
  selectedProject.value = null;
  taskDraft.name = "";
  taskDraft.detail = "";
  taskDraft.progress = "";
  taskEditorComposing = false;
  taskModalError.value = "";
  taskDraftBaseline.value = "";
  taskDialogTrigger = null;
  pendingTaskLeaveAction = null;
  if (typeof leaveAction !== "function" && props.active) nextTick(() => {
    if (trigger?.isConnected && trigger.getClientRects().length) trigger.focus?.({ preventScroll: true });
    else taskSearchInputRef.value?.focus?.({ preventScroll: true });
  });
  if (typeof leaveAction === "function") leaveAction();
}

function requestCloseTask() {
  if (saving.value || taskExitConfirmOpen.value) return;
  if (taskDraftDirty.value) taskExitConfirmOpen.value = true;
  else closeTask();
}

function handleTaskBackdropClick() {
  if (taskModalEditable.value) return;
  requestCloseTask();
}

function handleTaskTitleKeydown(event) {
  if (event.key !== "Enter" || event.isComposing) return;
  event.preventDefault();
  void saveTask();
}

function discardTaskChanges() {
  closeTask();
}

function continueTaskEditing() {
  taskExitConfirmOpen.value = false;
  pendingTaskLeaveAction = null;
}

function requestLeave(action) {
  if (detailProjectId.value && projectDetailRef.value?.hasPendingChanges?.()) {
    return projectDetailRef.value.requestLeave?.(action) ?? false;
  }
  if (!taskDraftDirty.value || saving.value || taskExitConfirmOpen.value) return false;
  pendingTaskLeaveAction = action;
  requestCloseTask();
  return true;
}

async function saveTaskFromExit() {
  taskExitConfirmOpen.value = false;
  await saveTask();
}

async function saveTask() {
  if (!selectedTask.value || !selectedProject.value) return;
  if (saving.value) return;
  taskModalError.value = "";
  if (taskModalMode.value === "title") {
    if (!canEditTaskTitle(selectedTask.value)) return;
    const nextName = String(taskDraft.name || "").trim();
    if (!nextName) {
      taskModalError.value = "请填写任务标题";
      await nextTick();
      taskTitleInputRef.value?.focus?.({ preventScroll: true });
      return;
    }
    if (nextName.length > 255) {
      taskModalError.value = "任务标题不能超过 255 个字符";
      await nextTick();
      taskTitleInputRef.value?.focus?.({ preventScroll: true });
      return;
    }
    const previousName = selectedTask.value.name || "";
    selectedTask.value.name = nextName;
    saving.value = true;
    beginTaskWrite();
    try {
      const saved = await updateTaskTitle(
        selectedTask.value.id,
        nextName,
        selectedProject.value.stages || [],
      );
      replaceTask(saved);
      closeTask();
      notify("任务标题已保存");
    } catch (error) {
      selectedTask.value.name = previousName;
      taskModalError.value = toErrorMessage(error, "任务标题保存失败");
      notify(taskModalError.value);
    } finally {
      saving.value = false;
    }
    return;
  }
  if (taskModalMode.value === "progress") {
    if (!canEditTaskExecution(selectedTask.value)) return;
    const previousProgress = taskProgressSource(selectedTask.value);
    const nextProgress = sanitizeTaskProgressHtml(taskDraft.progress, { inputFormat: "html" });
    selectedTask.value.progressText = nextProgress;
    saving.value = true;
    beginTaskWrite();
    try {
      const saved = await updateTaskExecution(selectedTask.value.id, { progress: nextProgress }, selectedProject.value.stages || []);
      replaceTask(saved);
      closeTask();
      notify("任务进展已保存");
    } catch (error) {
      selectedTask.value.progressText = previousProgress;
      taskModalError.value = toErrorMessage(error, "任务进展保存失败");
      notify(taskModalError.value);
    } finally {
      saving.value = false;
    }
    return;
  }
  if (!canManageTask(selectedTask.value)) return;
  const previousDetail = selectedTask.value.detail || "";
  const nextDetail = sanitizeTaskDetailHtml(taskDraft.detail, { inputFormat: "html" }).trim();
  selectedTask.value.detail = nextDetail;
  saving.value = true;
  beginTaskWrite();
  try {
    const saved = await updateTaskDetail(
      selectedTask.value.id,
      nextDetail,
      selectedProject.value.stages || [],
    );
    replaceTask(saved);
    closeTask();
    notify("任务详情已保存");
  } catch (error) {
    selectedTask.value.detail = previousDetail;
    taskModalError.value = toErrorMessage(error, "任务详情保存失败");
    notify(taskModalError.value);
  } finally {
    saving.value = false;
  }
}

async function deleteTask(task) {
  const { project, current } = findTask(task);
  if (!project || !current || current.fixed || !canManageTask(current)) return;
  if (attachmentUploadQueue.hasPendingForTarget("task", current.id)) {
    notify("该任务仍有附件正在上传，请先取消或等待上传完成");
    return;
  }
  const savingKey = inlineTaskFieldKey(task, "delete");
  if (saving.value || inlineSavingFieldKeys.has(savingKey)) return;
  inlineSavingFieldKeys.add(savingKey);
  beginTaskWrite();
  try {
    await deleteTaskApi(current.id);
    beginTaskWrite();
    taskRecords.value = taskRecords.value.filter((item) => String(item.id) !== String(current.id));
    syncTaskBoard();
    notify("任务已删除");
  } catch (error) {
    notify(toErrorMessage(error, "任务删除失败"));
  } finally {
    inlineSavingFieldKeys.delete(savingKey);
  }
}

function mergeTaskAttachment(taskId, attachment) {
  beginTaskWrite();
  const task = taskById.value.get(String(taskId));
  if (task) {
    task.attachments = appendAttachment(task.attachments, attachment);
    task._attachmentsLoaded = true;
  }
  if (String(selectedTask.value?.id) === String(taskId)) {
    selectedTask.value.attachments = appendAttachment(selectedTask.value.attachments, attachment);
  }
  syncTaskBoard();
}

function uploadTaskAttachment(event) {
  const files = Array.from(event.target.files || []);
  event.target.value = "";
  const task = selectedTask.value;
  if (!files.length || !task?.id || !canManageTask(task) || selectedTaskAttachmentBusy.value) return;
  const validFiles = acceptedAttachmentFiles(files, notify);
  if (!validFiles.length) return;
  const taskId = task.id;
  attachmentUploadQueue.enqueueMany(validFiles, {
    entityType: "task",
    entityId: taskId,
    targetLabel: task.name || String(taskId),
  });
  notify(validFiles.length > 1 ? `${validFiles.length} 个任务附件已加入上传队列` : "任务附件已加入上传队列");
}

async function unlinkTaskAttachment(attachment) {
  const task = selectedTask.value;
  if (
    !attachment?.id
    || !task?.id
    || !canManageTask(task)
    || saving.value
    || selectedTaskAttachmentBusy.value
  ) return;

  saving.value = true;
  beginTaskWrite();
  try {
    await unlinkAttachmentApi(attachment.id, "task", task.id);
    task.attachments = (task.attachments || [])
      .filter((item) => String(item.id) !== String(attachment.id));
    replaceTask({
      ...(taskById.value.get(String(task.id)) || task),
      attachments: task.attachments,
      _attachmentsLoaded: true,
    });
    notify("附件已解除关联");
  } catch (error) {
    notify(toErrorMessage(error, "附件解除关联失败"));
  } finally {
    saving.value = false;
  }
}

function replaceTask(task, { fromRead = false } = {}) {
  if (!fromRead) beginTaskWrite();
  const index = taskRecords.value.findIndex((entry) => String(entry.id) === String(task.id));
  if (index >= 0) taskRecords.value[index] = mergeTaskRecord(taskRecords.value[index], task);
  syncTaskBoard();
}

function openProjectDetail(task, trigger) {
  if (detailProjectId.value || taskModalOpen.value) return;
  const project = projectById.value.get(String(task?.projectId));
  if (!project) return;
  projectDetailState.value = { projects: [scheduleDetailSnapshot(project)], requirements: [] };
  detailStageId.value = task.stageId ?? "";
  projectDetailTrigger = trigger;
  detailProjectId.value = project.id;
}

function handleProjectTaskSaved(task) {
  replaceTask(task);
  const row = taskRows.value.find((item) => String(item.id) === String(task.id));
  if (row && completed(row)) expandSavedTaskPath(row);
}

function handleProjectSaved(project) {
  beginTaskWrite();
  loaders.projects.invalidate();
  const index = projectCards.value.findIndex((entry) => String(entry.id) === String(project.id));
  if (index >= 0) projectCards.value[index] = projectCardSummary(project);
  const projectTasks = (project.tasks || []).map((task) => ({ ...task, projectId: project.id }));
  taskRecords.value = [
    ...taskRecords.value.filter((task) => String(task.projectId) !== String(project.id)),
    ...mergeTaskList(taskRecords.value, projectTasks),
  ];
  syncTaskBoard();
}

onBeforeUnmount(subscribeProjectChange(handleProjectSaved));

function handleProjectDeleted(projectId) {
  beginTaskWrite();
  loaders.projects.invalidate();
  projectCards.value = projectCards.value.filter((project) => String(project.id) !== String(projectId));
  taskRecords.value = taskRecords.value.filter((task) => String(task.projectId) !== String(projectId));
  syncTaskBoard();
}

async function closeProjectDetails({ resume = true } = {}) {
  const trigger = projectDetailTrigger;
  detailProjectId.value = "";
  detailStageId.value = "";
  projectDetailTrigger = null;
  projectDetailState.value = { projects: [], requirements: [] };
  if (!props.active || !resume) return;
  await nextTick();
  if (trigger?.isConnected && trigger.getClientRects().length) trigger.focus?.({ preventScroll: true });
  else taskSearchInputRef.value?.focus?.({ preventScroll: true });
  try {
    await loadData({ background: true });
  } finally {
    await nextTick();
    if (props.active && !detailProjectId.value && (!trigger?.isConnected || !trigger.getClientRects().length)) {
      taskSearchInputRef.value?.focus?.({ preventScroll: true });
    }
  }
}

function handleDialogKeydown(event) {
  if (
    event.key !== "Escape"
    || event.defaultPrevented
    || !taskModalOpen.value
    || taskExitConfirmOpen.value
  ) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  requestCloseTask();
}

onMounted(() => window.addEventListener("keydown", handleDialogKeydown));
onBeforeUnmount(() => window.removeEventListener("keydown", handleDialogKeydown));

defineExpose({
  hasPendingChanges: () => saving.value || inlineSavingFieldKeys.size || taskDraftDirty.value || Boolean(projectDetailRef.value?.hasPendingChanges?.()),
  requestLeave,
  openExternalTask,
});

async function loadData({ background = false } = {}) {
  if (!isActive()) return false;
  // Auxiliary requests own their status and never hold the task list open.
  void loaders.metadata.load();
  void loaders.employees.load();
  void loaders.assignment.load();
  const results = await Promise.all([loaders.projects.load(), loaders.tasks.load()]);
  return results.every(Boolean);
}

function retryResource(key) { return loaders[key].load(); }

watch(() => props.active, (active) => {
  if (active) void loadData();
  else Object.values(loaders).forEach((loader) => loader.invalidate());
}, { immediate: true, flush: "sync" });

watch(() => props.session?.userId, (userId) => {
  departmentSelection.value = [];
  departmentOwnerSelection.value = [];
  knownDepartmentOwnerLabels.clear();
  const nextValue = ownerFilterController.applyUser(userId);
  if (nextValue) filters.owner = nextValue;
});

watch(() => props.active, (active) => {
  if (active || !detailProjectId.value) return;
  detailProjectId.value = "";
  detailStageId.value = "";
  projectDetailTrigger = null;
  projectDetailState.value = { projects: [], requirements: [] };
});

</script>

<template>
  <div class="pd-tasks-board" :aria-busy="loading || refreshing">
    <span v-if="refreshing" class="sr-only" role="status" aria-live="polite">任务数据更新中</span>
    <div v-for="error in resourceErrors" :key="error.key" class="pd-api-state offline" role="alert">
      <span>{{ error.message }}</span>
      <button type="button" class="pd-text-button" :disabled="resources[error.key].loading"
        :data-ai-action="`task.${error.key}.retry`" @click="retryResource(error.key)">重试</button>
    </div>
    <section class="pd-tasks-surface pd-task-management-panel">
      <div class="pd-task-sticky">
        <header class="pd-task-panel-head">
          <div>
            <h2>任务管理</h2>
            <p>归集项目当前及已完成节点任务，按负责人快速查看工作内容</p>
          </div>
        </header>

        <div v-if="dataReady" class="pd-task-view-tabs" role="tablist" aria-label="任务视图切换">
          <button type="button" role="tab" :aria-selected="view === 'personal'" :class="{ active: view === 'personal' }" @click="setView('personal')">个人视图 <small>{{ visibleTaskCount }}</small></button>
          <button type="button" role="tab" :aria-selected="view === 'department'" :class="{ active: view === 'department' }" @click="setView('department')">部门视图 <small>{{ visibleTaskCount }}</small></button>
        </div>

        <div v-if="dataReady" class="pd-task-filterbar">
          <TaskDepartmentFilter v-if="desktopDepartmentView" :model-value="departmentSelection" :owner-values="departmentOwnerSelection" :owner-options="departmentOwnerFilterOptions" :counts="taskFilterCounts" :result-count="taskResultCountProps.resultCount" :counts-loading="taskResultCountProps.countsLoading" :counts-error="taskResultCountProps.countsError" class="pd-task-filter-select pd-task-owner-filter" :index="departmentIndex" :loading="resources.employees.loading" :error="resources.employees.error ? toErrorMessage(resources.employees.error) : ''" :active="active" @change="updateDepartmentSelection" @retry="retryResource('employees')" />
          <ProductFilterSelect v-else v-model="filters.owner" class="pd-task-filter-select pd-task-owner-filter" :options="taskOwnerFilterOptions" :show-counts="true" v-bind="taskResultCountProps" clear-value="全部" label="负责人" aria-label="任务员工筛选" search-placeholder="搜索员工" menu-width="260px" @change="markOwnerFilterSelected" />
          <ProductFilterSelect :model-value="selectedDesktopStatusValues" class="pd-task-filter-select" :options="taskStatusFilterOptions" :multiple="true" :clearable="false" :show-counts="true" v-bind="taskResultCountProps" :disabled="!workflowReady" clear-value="全部" label="状态" aria-label="任务状态筛选" search-placeholder="搜索任务状态" @change="updateTaskStatusSelection" />
          <ProductFilterSelect v-model="filters.risk" class="pd-task-filter-select" :options="taskRiskFilterOptions" :show-counts="true" v-bind="taskResultCountProps" :disabled="!workflowReady" clear-value="全部" label="风险" aria-label="任务风险状态筛选" search-placeholder="搜索风险状态" />
          <label class="pd-task-hide-old-completed">
            <input v-model="filters.hideOldCompleted" type="checkbox" :aria-description="taskResultCountProps.resultCount == null ? '数量加载中' : `${taskResultCountProps.resultCount} 个任务`" />
            <span>隐藏完成时间超过30天的任务</span><FilterCountBadge  :count="taskResultCountProps.resultCount" :loading="taskResultCountProps.countsLoading" :error="taskResultCountProps.countsError" />
          </label>
          <label class="pd-task-search-box">
            <Search :size="15" />
            <input ref="taskSearchInputRef" :aria-description="taskResultCountProps.resultCount == null ? '数量加载中' : `${taskResultCountProps.resultCount} 个任务`" v-model="filters.search" type="search" placeholder="搜索任务、项目、节点" /><FilterCountBadge  :count="taskResultCountProps.resultCount" :loading="taskResultCountProps.countsLoading" :error="taskResultCountProps.countsError" />
          </label>
        </div>
      </div>

      <DevManagementLoadingState :active="initialLoading" label="正在加载任务..." />
      <span v-if="dataReady && resources.metadata.loading" class="sr-only" role="status">任务工作流加载中</span>
      <DevManagementLoadingState :active="dataReady && view === 'department' && !employeesReady && resources.employees.loading" label="正在加载人员目录..." />

      <div v-if="dataReady && (view !== 'department' || departmentDirectoryReady) && !filteredTasks.length" class="pd-empty-block">
        <ListChecks :size="25" />
        <strong>没有匹配的任务</strong>
        <span>调整筛选条件后再试。</span>
      </div>

      <div v-else-if="dataReady && view === 'personal'" class="pd-task-owner-list">
        <section v-for="group in personalGroups" :key="group.key" :data-task-group-key="group.key" class="pd-task-owner-group" :class="group.theme">
          <button type="button" class="pd-task-owner-head" :aria-expanded="String(!isCollapsed(group.key))" @click="toggleGroup(group.key)">
            <span class="pd-task-owner-title"><strong>{{ group.label }}</strong><i>{{ isCollapsed(group.key) ? "展开" : "收起" }}</i><span class="pd-task-owner-summary">{{ group.items.length }} 个任务 · {{ group.openCount }} 个未完成</span></span>
          </button>
          <TaskProjectGroups v-if="!isCollapsed(group.key)" :groups="group.projects"
            :table-bindings="taskTableBindings" :is-collapsed="isCollapsed" :caption-prefix="group.label" v-on="taskGroupListeners" />

        </section>
      </div>

      <div v-else-if="dataReady && employeesReady" class="pd-task-owner-list">
        <section v-for="department in departmentGroups" :key="department.key" class="pd-task-owner-group pd-task-department-group">
          <button type="button" class="pd-task-owner-head" :aria-expanded="String(!isCollapsed(department.key))" @click="toggleGroup(department.key)">
            <span class="pd-task-owner-title"><strong>{{ department.label }}</strong><i>{{ isCollapsed(department.key) ? "展开" : "收起" }}</i><span class="pd-task-owner-summary">{{ department.meta }} · {{ department.items.length }} 个任务 · {{ department.openCount }} 个未完成</span></span>
          </button>
          <div v-if="!isCollapsed(department.key)" class="pd-task-nested-groups">
            <section v-for="owner in department.owners" :key="owner.key" class="pd-task-owner-group pd-task-owner-subgroup">
              <button type="button" class="pd-task-owner-head" :aria-expanded="String(!isCollapsed(owner.key))" @click="toggleGroup(owner.key)">
                <span class="pd-task-owner-title"><strong>{{ owner.label }}</strong><i>{{ isCollapsed(owner.key) ? "展开" : "收起" }}</i><span class="pd-task-owner-summary">{{ owner.meta }} · {{ owner.items.length }} 个任务 · {{ owner.openCount }} 个未完成</span></span>
              </button>
              <TaskProjectGroups v-if="!isCollapsed(owner.key)" :groups="owner.projects"
                :table-bindings="taskTableBindings" :is-collapsed="isCollapsed" :caption-prefix="`${department.label} ${owner.label}`" v-on="taskGroupListeners" />

            </section>
          </div>
        </section>
      </div>
    </section>

    <ProjectsBoard
      v-if="detailProjectId && active"
      ref="projectDetailRef"
      :detail-only="true"
      :detail-project-id="detailProjectId"
      :detail-stage-id="detailStageId"
      :shared-state="projectDetailState"
      :shared-notify="notify"
      :session="session"
      @close-detail="closeProjectDetails"
      @task-saved="handleProjectTaskSaved"
      @project-saved="handleProjectSaved"
      @project-deleted="handleProjectDeleted"
    />

    <Teleport to="body">
    <DevManagementLayerTransition kind="dialog">
      <div v-if="taskModalOpen" class="pd-modal-layer" v-backdrop-dismiss="handleTaskBackdropClick">
      <section class="pd-modal pd-task-modal" role="dialog" aria-modal="true" :aria-label="taskModalText.title" data-dev-management-layer-panel>
        <header class="pd-modal-head"><div><h2>{{ taskModalText.title }}</h2><p>{{ selectedProject?.name }} · {{ selectedTask?.name }}</p></div><button ref="taskModalCloseButtonRef" type="button" class="pd-icon-button" title="关闭弹窗" :aria-label="taskModalText.close" @click="requestCloseTask"><X :size="18" /></button></header>
        <div class="pd-modal-body">
          <div class="pd-form-field">
            <span>{{ taskModalText.field }}</span>
            <input v-if="taskModalMode === 'title'" ref="taskTitleInputRef" v-model="taskDraft.name" type="text" maxlength="255" required autocomplete="off" placeholder="填写任务标题" aria-label="任务标题" :aria-describedby="taskModalError ? 'pd-task-modal-error' : undefined" @input="taskModalError = ''" @keydown="handleTaskTitleKeydown" />
            <div v-if="taskModalMode === 'progress'" ref="taskEditorRef" class="pd-rich-editor pd-rich-editor--text-only" :contenteditable="canEditTaskExecution(selectedTask) ? 'true' : 'false'" role="textbox" aria-label="进展情况" aria-multiline="true" :aria-readonly="!canEditTaskExecution(selectedTask)" :aria-describedby="taskModalError ? 'pd-task-modal-error' : undefined" data-placeholder="记录当前进展或下一步计划" @compositionstart="startTaskEditorComposition" @compositionend="finishTaskEditorComposition" @paste="pasteTaskProgress" @drop.prevent @input="updateTaskProgressDraft" />
            <div v-else-if="taskModalMode === 'detail'" ref="taskEditorRef" class="pd-rich-editor" :contenteditable="canManageTask(selectedTask) ? 'true' : 'false'" role="textbox" aria-label="任务详情" aria-multiline="true" :aria-readonly="!canManageTask(selectedTask)" :aria-describedby="taskModalError ? 'pd-task-modal-error' : undefined" data-placeholder="记录执行说明、阻塞原因或验收结果" @compositionstart="startTaskEditorComposition" @compositionend="finishTaskEditorComposition" @input="updateTaskDetailDraft" />
            <small v-if="taskModalMode === 'detail'" class="pd-form-hint">支持粘贴图文内容</small>
            <small v-if="taskModalError" id="pd-task-modal-error" class="pd-form-error" role="alert">{{ taskModalError }}</small>
          </div>
          <template v-if="taskModalMode === 'detail'">
            <div class="pd-task-attachments"><div class="pd-task-attachments-head"><span>附件</span><ProductAttachmentPicker v-if="canManageTask(selectedTask)" accept="image/*,video/*,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.zip" multiple :disabled="selectedTaskAttachmentBusy" @change="uploadTaskAttachment" /></div><div v-for="attachment in selectedTask?.attachments || []" :key="attachment.id" class="pd-task-attachment-row"><ProductAttachmentLink :attachment="attachment" /><button v-if="canManageTask(selectedTask)" type="button" class="pd-icon-button pd-icon-button--danger" :title="`解除附件关联：${attachment.name || attachment.originalName || '未命名附件'}`" :aria-label="`解除附件关联：${attachment.name || attachment.originalName || '未命名附件'}`" :disabled="saving || selectedTaskAttachmentBusy" @click="unlinkTaskAttachment(attachment)"><X :size="13" /></button></div><small v-if="!selectedTask?.attachments?.length">暂无附件</small></div>
          </template>
        </div>
        <footer class="pd-modal-foot"><span v-if="!taskModalEditable" class="pd-modal-foot-hint">当前任务为只读</span><div class="pd-task-detail-actions"><button type="button" class="pd-quiet-button" @click="requestCloseTask">关闭</button><button v-if="taskModalEditable" type="button" class="pd-primary-button" :disabled="saving" :aria-busy="saving" @click="saveTask"><Check :size="15" />{{ saving ? "保存中" : taskModalText.save }}</button></div></footer>
      </section>
      </div>
    </DevManagementLayerTransition>
    </Teleport>

    <UnsavedChangesDialog
      :open="taskExitConfirmOpen"
      :title="taskModalText.confirmTitle"
      :message="taskModalText.confirmMessage"
      cancel-text="继续编辑"
      discard-text="不保存"
      confirm-text="保存"
      confirm-tone="primary"
      :busy="saving"
      :z-index="2300"
      @cancel="continueTaskEditing"
      @discard="discardTaskChanges"
      @confirm="saveTaskFromExit"
    />

  </div>
</template>

<style scoped src="./task-group-styles.css"></style>
<style scoped>
.pd-tasks-board { display: flex; min-width: 0; min-height: 0; height: 100%; flex-direction: column; overflow: hidden; padding: 16px 18px 18px; color: #1f2933; }
.pd-tasks-surface { width: 100%; min-height: 0; flex: 1 1 auto; overflow: hidden; border: 1px solid #dce3ea; border-radius: 8px; background: #fff; box-shadow: 0 10px 28px rgb(35 45 63 / 8%); }
.pd-task-management-panel { display: grid; grid-template-rows: auto minmax(0, 1fr); }
.pd-task-sticky { position: sticky; top: 0; z-index: 20; background: #fff; }
.pd-task-panel-head { display: grid; grid-template-columns: 1fr auto; align-items: start; gap: 12px; padding: 14px 14px 10px; border-bottom: 1px solid #dce3ea; }
.pd-task-panel-head h2 { margin: 0 0 4px; color: var(--pd-page-title-color); font-family: var(--pd-title-font-family); font-size: var(--pd-page-title-size); font-weight: var(--pd-page-title-weight); line-height: var(--pd-page-title-line-height); letter-spacing: 0; }
.pd-task-panel-head p { margin: 0; color: #687386; font-size: 12px; }
.pd-task-panel-actions { display: flex; align-items: center; gap: 8px; }
.pd-primary-button, .pd-quiet-button, .pd-text-button, .pd-icon-button { display: inline-flex; min-height: 33px; align-items: center; justify-content: center; gap: 6px; border: 1px solid #c7d2dc; border-radius: 6px; background: #fff; color: #425064; cursor: pointer; font-size: 12px; font-weight: 700; white-space: nowrap; }
.pd-primary-button { border-color: #246bfe; background: #246bfe; padding: 0 11px; color: #fff; box-shadow: 0 3px 8px rgb(36 107 254 / 18%); }
.pd-primary-button:hover { border-color: #174ed9; background: #174ed9; }
.pd-quiet-button { background: #f8fafc; padding: 0 10px; }
.pd-quiet-button:hover { border-color: #a9c2ff; background: #eef4ff; color: #1f57c9; }
.pd-text-button { border-color: transparent; padding: 5px 0; color: #687386; }
.pd-text-button:hover { color: #1f57c9; }
.pd-reset-action { display: none; }
.pd-icon-button { width: 32px; border-color: transparent; }
.pd-icon-button:hover { border-color: #c7d2dc; background: #f8fafc; color: #1f2933; }
.pd-task-view-tabs { display: flex; gap: 8px; overflow-x: auto; padding: 10px 14px; border-bottom: 1px solid #dce3ea; }
.pd-task-view-tabs button { padding: 7px 12px; border: 1px solid #dce3ea; border-radius: 7px; background: #fff; color: #687386; white-space: nowrap; cursor: pointer; font-size: 13px; }
.pd-task-view-tabs button:hover, .pd-task-view-tabs button.active { border-color: #246bfe; background: #eef4ff; color: #246bfe; }
.pd-task-view-tabs button.active { font-weight: 700; }
.pd-task-view-tabs small { margin-left: 6px; color: inherit; opacity: .72; font-size: 12px; }
.pd-task-filterbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 12px 14px; border-bottom: 1px solid #dce3ea; background: #f8fafc; }
.pd-task-filter-select { width: 158px; min-width: 158px; flex: 0 0 158px; }
.pd-task-owner-filter { width: 260px; min-width: 260px; flex-basis: 260px; }
.pd-task-hide-old-completed { display: inline-flex; height: 34px; align-items: center; gap: 6px; padding: 0 10px; border: 1px solid #c7d2dc; border-radius: 7px; background: #fff; color: #687386; font-size: 13px; white-space: nowrap; }
.pd-task-hide-old-completed input { width: 14px; height: 14px; margin: 0; accent-color: #246bfe; }
.pd-task-search-box { display: flex; width: 260px; min-width: 260px; height: 34px; margin-left: 0; align-items: center; gap: 6px; border: 1px solid #cfd8e3; border-radius: 7px; background: #fff; padding: 0 10px; color: #687386; }
.pd-task-search-box:focus-within { border-color: #246bfe; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.pd-task-search-box input { width: 100%; min-width: 0; border: 0; outline: 0; background: transparent; color: #1f2933; font-size: 13px; }
.pd-task-search-box input::placeholder { color: #8a98aa; }
.pd-task-owner-list { display: grid; grid-auto-rows: max-content; gap: 12px; min-height: 0; padding: 12px; overflow: auto; overscroll-behavior: contain; align-content: start; }
.pd-modal-layer { position: fixed; inset: 0; z-index: 1100; display: flex; align-items: center; justify-content: center; overflow-y: auto; background: rgb(15 23 42 / 28%); padding: 68px 16px 24px; }
.pd-modal { display: flex; width: min(680px, calc(var(--platform-layout-width, 100vw) - 32px)); max-height: calc(100dvh - 92px); flex-direction: column; overflow: hidden; border: 1px solid #dbe5ef; border-radius: 8px; background: #fff; box-shadow: 0 22px 60px rgb(15 23 42 / 22%); }
.pd-modal-head { display: flex; min-height: 76px; flex-shrink: 0; align-items: center; justify-content: space-between; border-bottom: 1px solid #e2e8f0; padding: 16px 20px; }
.pd-modal-head h2 { margin: 3px 0 0; color: #0f172a; font-size: 18px; line-height: 24px; }
.pd-modal-head p { margin: 3px 0 0; color: #64748b; font-size: 11px; overflow-wrap: anywhere; }
.pd-modal-body { display: flex; min-height: 0; flex: 1; flex-direction: column; gap: 17px; overflow-y: auto; padding: 20px; }
.pd-task-modal { width: min(760px, calc(var(--platform-layout-width, 100vw) - 32px)); }
.pd-task-detail-actions { display: inline-flex; align-items: center; gap: 8px; }
.pd-form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px 12px; margin: 17px 0; }
.pd-form-field { display: flex; min-width: 0; flex-direction: column; gap: 6px; }
.pd-form-field > span { color: #475569; font-size: 11px; font-weight: 750; }
.pd-form-field em { color: #dc2626; font-style: normal; }
.pd-form-field input, .pd-form-field textarea { width: 100%; border: 1px solid #dbe5ef; border-radius: 6px; outline: 0; background: #fff; padding: 8px 10px; color: #334155; font-size: 12px; font-weight: 600; }
.pd-form-field input { height: 35px; }
.pd-form-field textarea { resize: vertical; line-height: 19px; }
.pd-form-field input:focus, .pd-form-field textarea:focus { border-color: #246bfe; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.pd-rich-editor { min-height: 180px; max-height: 360px; overflow: auto; border: 1px solid #c7d2dc; border-radius: 6px; background: #fff; padding: 9px 10px; color: #334155; font-size: 13px; line-height: 1.6; outline: 0; }
.pd-rich-editor:empty::before { color: #a0adbc; content: attr(data-placeholder); }
.pd-rich-editor:focus { border-color: #246bfe; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.pd-rich-editor[contenteditable="false"] { background: #f8fafc; color: #64748b; cursor: default; }
.pd-rich-editor :deep(img), .pd-rich-editor :deep(video) { display: block; max-width: 100%; max-height: 180px; margin: 6px 0; border-radius: 6px; background: #f8fafc; }
.pd-rich-editor :deep(figure) { margin: 6px 0; }
.pd-rich-editor--text-only :deep(img),
.pd-rich-editor--text-only :deep(video),
.pd-rich-editor--text-only :deep(audio),
.pd-rich-editor--text-only :deep(picture),
.pd-rich-editor--text-only :deep(svg),
.pd-rich-editor--text-only :deep(canvas),
.pd-rich-editor--text-only :deep(figure) { display: none; }
.pd-form-hint { color: #8a98aa; font-size: 11px; }
.pd-form-error { color: #b42318; font-size: 11px; line-height: 17px; }
.pd-modal-foot { display: flex; min-height: 66px; flex-shrink: 0; align-items: center; justify-content: flex-end; gap: 8px; border-top: 1px solid #e2e8f0; background: #fbfdff; padding: 12px 20px; }
.pd-modal-foot-hint { margin-right: auto; color: #a0adbc; font-size: 11px; }
.pd-danger-text { border: 0; background: transparent; color: #dc2626; cursor: pointer; font-size: 11px; font-weight: 750; }
.pd-danger-text:hover { color: #b91c1c; }
.pd-task-attachments { display: grid; gap: 12px; border-top: 1px solid #e2e8f0; padding-top: 14px; }
.pd-task-attachments-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; color: #475569; font-size: 12px; font-weight: 700; }
.pd-task-attachments > small { color: #a0adbc; font-size: 11px; }
.pd-task-attachment-row { display: flex; width: 100%; min-width: 0; align-items: center; gap: 3px; border: 1px solid #e1e8f0; border-radius: 6px; background: #f8fafc; padding: 4px 5px 4px 9px; }
.pd-task-attachment-row .pd-icon-button { width: 25px; min-height: 25px; flex: 0 0 25px; }
.pd-icon-button--danger { color: #c2413e; }
.pd-icon-button--danger:hover { border-color: #f1c4c1; background: #fff5f4; color: #a52c29; }
.pd-empty-block { display: flex; min-height: 0; flex-direction: column; align-items: center; justify-content: center; gap: 6px; color: #8a98aa; }
.pd-empty-block svg { color: #c7d2dc; }
.pd-empty-block strong { color: #687386; font-size: 13px; }
.pd-empty-block span { font-size: 11px; }
</style>
