<script setup>
import { computed, ref, useId, watch } from "vue";
import {
  ChevronDown,
  ChevronRight,
  Eye,
  Link2,
  LoaderCircle,
  Pencil,
  Search,
  Trash2,
  X,
} from "@lucide/vue";

import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { normalizeTaskTitle } from "@/taskData";
import { TASK_WORKFLOW_DISPLAY_STATES as TASK_WORKFLOW_STATES, taskWorkflowCardMeta, taskWorkflowDisplayLabel } from "@/taskWorkflow";

const FILTER_OPTIONS = Object.freeze([
  { id: "all", label: "全部" },
  { id: "unplaced", label: "未放入树" },
]);
const WORKFLOW_FILTER_OPTIONS = Object.freeze([
  { value: "all", label: "全部状态" },
  ...TASK_WORKFLOW_STATES,
]);

const props = defineProps({
  tasks: { type: [Array, Object, Map], default: () => [] },
  nodes: { type: [Array, Object, Map], default: () => [] },
  categories: { type: [Array, Object, Map], default: () => [] },
  currentTreeContext: { type: Object, default: () => ({}) },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
  actionState: { type: Object, default: () => ({}) },
  supportsTaskNodes: { type: Boolean, default: true },
  selectedTaskId: { type: [String, Number], default: "" },
  searchQuery: { type: String, default: "" },
  filter: {
    type: String,
    default: "all",
    validator: (value) => ["all", "unplaced"].includes(value),
  },
  workflowFilter: {
    type: String,
    default: "all",
  },
});

const emit = defineEmits([
  "update:searchQuery",
  "update:filter",
  "update:workflowFilter",
  "select-task",
  "edit-task",
  "add-reference",
  "request-delete-task",
  "retry",
]);

const instanceId = `task-collection-${useId().replace(/:/g, "")}`;
const titleId = `${instanceId}-title`;
const searchInputId = `${instanceId}-search`;
const localSearchQuery = ref(String(props.searchQuery || ""));
const localFilter = ref(normalizeFilter(props.filter));
const localWorkflowFilter = ref(normalizeWorkflowFilter(props.workflowFilter));
const expandedTaskIds = ref(new Set());
const pendingDelete = ref(null);

function normalizeId(value) {
  return String(value ?? "").trim();
}

function normalizeText(value) {
  return normalizeId(value).toLocaleLowerCase("zh-Hans-CN");
}

function normalizeFilter(value) {
  return FILTER_OPTIONS.some((option) => option.id === value) ? value : "all";
}

function normalizeWorkflowFilter(value) {
  return WORKFLOW_FILTER_OPTIONS.some((option) => option.value === value) ? value : "all";
}

function booleanValue(value, fallback = false) {
  if (value === undefined || value === null || value === "") return fallback;
  if (typeof value === "boolean") return value;
  const normalized = normalizeText(value);
  if (["1", "true", "yes", "on"].includes(normalized)) return true;
  if (["0", "false", "no", "off"].includes(normalized)) return false;
  return fallback;
}

function collectionValues(value) {
  if (Array.isArray(value)) return value;
  if (value instanceof Map) return [...value.values()];
  if (value && typeof value === "object") return Object.values(value);
  return [];
}

function taskIdOf(task) {
  return normalizeId(task?.id ?? task?.taskId ?? task?.task_id);
}

function nodeIdOf(node) {
  return normalizeId(node?.id ?? node?.nodeId ?? node?.node_id);
}

function nodeTaskIdOf(node) {
  return normalizeId(node?.taskId ?? node?.task_id ?? node?.task?.id);
}

function normalizeScope(value) {
  const scope = normalizeText(value);
  if (["department", "dept", "部门", "应用部门"].includes(scope)) return "department";
  if (["person", "personal", "employee", "user", "个人"].includes(scope)) return "person";
  if (["company", "公司"].includes(scope)) return "company";
  return "";
}

function treeKeyOf(value = {}) {
  const source = value || {};
  const explicitKey = normalizeId(source.treeKey ?? source.tree_key ?? source.key);
  if (explicitKey) return explicitKey;
  const scope = normalizeScope(source.treeScope ?? source.tree_scope ?? source.scope);
  if (scope === "department") {
    const departmentId = normalizeId(
      source.treeDepartmentId
        ?? source.tree_department_id
        ?? source.departmentId
        ?? source.department_id,
    );
    return departmentId ? `department:${departmentId}` : "department";
  }
  if (scope === "person") {
    const userId = normalizeId(
      source.treeUserId
        ?? source.tree_user_id
        ?? source.userId
        ?? source.user_id,
    );
    return userId ? `person:${userId}` : "person";
  }
  return scope;
}

function scopeLabel(value = {}) {
  const source = value || {};
  const scope = normalizeScope(source.treeScope ?? source.tree_scope ?? source.scope);
  if (scope === "department") {
    const name = normalizeId(
      source.treeDepartmentName
        ?? source.tree_department_name
        ?? source.departmentName
        ?? source.department_name,
    );
    return name ? `部门视图 · ${name}` : "部门视图";
  }
  if (scope === "person") {
    const name = normalizeId(
      source.treeUserName
        ?? source.tree_user_name
        ?? source.userName
        ?? source.user_name,
    );
    return name ? `个人视图 · ${name}` : "个人视图";
  }
  if (scope === "company") return "公司视图";
  return "任务树";
}

function pathTextOf(node = {}) {
  const explicitPath = normalizeId(
    node.pathText
      ?? node.path_text
      ?? node.positionPath
      ?? node.position_path,
  );
  if (explicitPath) return explicitPath;

  const path = node.pathLabels ?? node.path_labels ?? node.path;
  if (!Array.isArray(path)) return "";
  return path.map((item) => {
    if (item && typeof item === "object") {
      return normalizeId(
        item.label
          ?? item.name
          ?? item.title
          ?? item.content
          ?? item.categoryName
          ?? item.category_name,
      );
    }
    return normalizeId(item);
  }).filter(Boolean).join(" > ");
}

function flattenCategoryRecords(value, output = []) {
  collectionValues(value).forEach((category) => {
    if (!category || typeof category !== "object") return;
    output.push(category);
    flattenCategoryRecords(category.children, output);
  });
  return output;
}

function derivedPathTextOf(node, { nodesById, tasksById, categoriesById }) {
  const taskLabels = [];
  const visitedNodeIds = new Set();
  let current = node;
  while (current) {
    const currentNodeId = nodeIdOf(current);
    if (currentNodeId && visitedNodeIds.has(currentNodeId)) break;
    if (currentNodeId) visitedNodeIds.add(currentNodeId);
    const task = tasksById.get(nodeTaskIdOf(current));
    taskLabels.unshift(taskTitle(task));
    const parentNodeId = normalizeId(
      current.parentNodeId
        ?? current.parent_node_id
        ?? current.parentId
        ?? current.parent_id,
    );
    if (!parentNodeId) break;
    current = nodesById.get(parentNodeId) || null;
  }

  const categoryLabels = [];
  const visitedCategoryIds = new Set();
  let categoryId = normalizeId(node.categoryId ?? node.category_id);
  while (categoryId && !visitedCategoryIds.has(categoryId)) {
    visitedCategoryIds.add(categoryId);
    const category = categoriesById.get(categoryId);
    if (!category) break;
    categoryLabels.unshift(normalizeId(category.name ?? category.categoryName ?? category.category_name) || "未命名标签");
    categoryId = normalizeId(category.parentId ?? category.parent_id);
  }
  if (!categoryLabels.length) {
    const categoryName = normalizeId(node.categoryName ?? node.category_name);
    if (categoryName) categoryLabels.push(categoryName);
  }
  return [...categoryLabels, ...taskLabels].filter(Boolean).join(" > ");
}

function positionFromNode(node, indexes) {
  const viewLabel = scopeLabel(node);
  const pathText = pathTextOf(node) || derivedPathTextOf(node, indexes);
  const explicitLabel = normalizeId(node.positionLabel ?? node.position_label);
  return {
    node,
    nodeId: nodeIdOf(node),
    treeKey: treeKeyOf(node),
    viewLabel,
    pathText,
    label: explicitLabel || (pathText ? `${viewLabel} · ${pathText}` : viewLabel),
  };
}

function taskTitle(task) {
  return normalizeTaskTitle(normalizeId(task?.content ?? task?.title ?? task?.name)) || "未命名任务";
}

function assigneeNames(task) {
  if (task?.assigneeDepartmentName) return [task.assigneeDepartmentName];
  const directNames = task?.assigneeUserNames ?? task?.assignee_user_names;
  if (Array.isArray(directNames)) {
    const names = directNames.map(normalizeId).filter(Boolean);
    if (names.length) return names;
  }

  if (Array.isArray(task?.assignees)) {
    const names = task.assignees.map((assignee) => normalizeId(
      assignee?.userName
        ?? assignee?.user_name
        ?? assignee?.name,
    )).filter(Boolean);
    if (names.length) return names;
  }

  const singularName = normalizeId(
    task?.assigneeUserName
      ?? task?.assignee_user_name
      ?? task?.assigneeName
      ?? task?.assignee_name,
  );
  return singularName ? [singularName] : [];
}

function estimatedCompletionDateOf(task) {
  const raw = normalizeId(
    task?.estimatedCompletionDate
      ?? task?.estimated_completion_date
      ?? task?.dueDate
      ?? task?.due_date,
  );
  const match = raw.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})/);
  if (!match) return raw;
  return `${match[1]}-${String(match[2]).padStart(2, "0")}-${String(match[3]).padStart(2, "0")}`;
}

function taskLocationCount(task, visibleCount = 0) {
  const raw = task?.locationCount ?? task?.location_count;
  if (raw === undefined || raw === null || raw === "") return visibleCount;
  return Math.max(visibleCount, Math.max(0, Number(raw) || 0));
}

function taskCanEdit(task) {
  return booleanValue(
    task?.canEditTask
      ?? task?.can_edit_task
      ?? task?.canEdit
      ?? task?.can_edit,
    true,
  );
}

function taskCanViewDetails(task) {
  const projectionRole = normalizeText(task?.projectionRole ?? task?.projection_role);
  if (
    projectionRole === "context"
    || booleanValue(task?.isProjectionAncestor ?? task?.is_projection_ancestor, false)
    || booleanValue(task?.detailsRedacted ?? task?.details_redacted, false)
    || booleanValue(task?.structureOnly ?? task?.structure_only, false)
  ) return false;
  return booleanValue(task?.canViewDetails ?? task?.can_view_details, true);
}

function taskCanDelete(task) {
  return booleanValue(
    task?.canDeleteTask
      ?? task?.can_delete_task,
    false,
  );
}

function taskCanCreateNode(task) {
  const taskPermission = task?.canCreateNode ?? task?.can_create_node;
  const contextPermission = props.currentTreeContext?.canCreateNode
    ?? props.currentTreeContext?.can_create_node;
  return booleanValue(taskPermission, true) && booleanValue(contextPermission, true);
}

const normalizedTasks = computed(() => collectionValues(props.tasks)
  .filter((task) => task && typeof task === "object"));
const tasksById = computed(() => new Map(
  normalizedTasks.value.map((task) => [taskIdOf(task), task]).filter(([taskId]) => taskId),
));
const normalizedNodes = computed(() => collectionValues(props.nodes)
  .filter((node) => node && typeof node === "object")
  .filter((node) => !booleanValue(node.isDeleted ?? node.is_deleted, false)));
const nodesById = computed(() => new Map(
  normalizedNodes.value.map((node) => [nodeIdOf(node), node]).filter(([nodeId]) => nodeId),
));
const categoriesById = computed(() => new Map(
  flattenCategoryRecords(props.categories)
    .map((category) => [normalizeId(category.id ?? category.categoryId ?? category.category_id), category])
    .filter(([categoryId]) => categoryId),
));

const positionsByTaskId = computed(() => {
  const result = new Map();
  normalizedNodes.value.forEach((node) => {
    const taskId = nodeTaskIdOf(node);
    if (!taskId) return;
    if (!result.has(taskId)) result.set(taskId, []);
    result.get(taskId).push(positionFromNode(node, {
      nodesById: nodesById.value,
      tasksById: tasksById.value,
      categoriesById: categoriesById.value,
    }));
  });
  return result;
});

const taskRows = computed(() => {
  const seenTaskIds = new Set();
  return normalizedTasks.value.reduce((rows, task) => {
    if (!task || typeof task !== "object" || !taskCanViewDetails(task)) return rows;
    const id = taskIdOf(task);
    if (!id || seenTaskIds.has(id)) return rows;
    seenTaskIds.add(id);
    const positions = positionsByTaskId.value.get(id) || [];
    const locationCount = taskLocationCount(task, positions.length);
    const names = assigneeNames(task);
    const title = taskTitle(task);
    const workflowMeta = taskWorkflowCardMeta(task);
    const workflowState = workflowMeta.value;
    const workflowStateLabel = taskWorkflowDisplayLabel(task);
    rows.push({
      id,
      task,
      title,
      workflowState,
      workflowStateLabel,
      workflowTone: workflowMeta.cardTone,
      assigneeLabel: names.join("、"),
      estimatedCompletionDate: estimatedCompletionDateOf(task),
      positions,
      locationCount,
      hiddenPositionCount: Math.max(0, locationCount - positions.length),
      canEdit: taskCanEdit(task),
      canDeleteTask: taskCanDelete(task),
      searchText: normalizeText([
        id,
        title,
        workflowStateLabel,
        ...names,
        ...positions.map((position) => position.label),
      ].join(" ")),
    });
    return rows;
  }, []);
});

const unplacedCount = computed(() => taskRows.value.filter((row) => row.locationCount === 0).length);
const filteredTaskRows = computed(() => {
  const keyword = normalizeText(localSearchQuery.value);
  return taskRows.value.filter((row) => {
    if (localFilter.value === "unplaced" && row.locationCount > 0) return false;
    if (localWorkflowFilter.value !== "all" && row.workflowState !== localWorkflowFilter.value) return false;
    return !keyword || row.searchText.includes(keyword);
  });
});

const currentTreeKey = computed(() => treeKeyOf(props.currentTreeContext));
const hasCurrentTree = computed(() => Boolean(currentTreeKey.value));
const currentTreeLabel = computed(() => normalizeId(
  props.currentTreeContext?.label
    ?? props.currentTreeContext?.name
    ?? props.currentTreeContext?.viewLabel
    ?? props.currentTreeContext?.view_label,
) || (hasCurrentTree.value ? scopeLabel(props.currentTreeContext) : "未选择目标树"));
const selectedId = computed(() => normalizeId(props.selectedTaskId));
const visibleError = computed(() => normalizeId(props.error || props.actionState?.error));
const visibleStatus = computed(() => normalizeId(
  props.actionState?.message ?? props.actionState?.statusMessage ?? props.actionState?.status_message,
));
const resultSummary = computed(() => {
  const keyword = normalizeId(localSearchQuery.value);
  if (keyword) return `找到 ${filteredTaskRows.value.length} 条符合条件的任务`;
  if (localFilter.value === "unplaced") return `共 ${unplacedCount.value} 条未放入树的任务`;
  return `共 ${taskRows.value.length} 条任务`;
});

function taskDomToken(taskId) {
  return Array.from(normalizeId(taskId))
    .map((character) => character.codePointAt(0).toString(16))
    .join("-");
}

function positionPanelId(taskId) {
  return `${instanceId}-positions-${taskDomToken(taskId)}`;
}

function actionTaskId(action) {
  const capitalized = `${action.charAt(0).toUpperCase()}${action.slice(1)}`;
  const progressKey = { add: "addingTaskId", edit: "editingTaskId", delete: "deletingTaskId" }[action];
  const progressSnakeKey = { add: "adding_task_id", edit: "editing_task_id", delete: "deleting_task_id" }[action];
  return normalizeId(
    props.actionState?.[`${action}TaskId`]
      ?? props.actionState?.[progressKey]
      ?? props.actionState?.[`${action}_task_id`]
      ?? props.actionState?.[progressSnakeKey]
      ?? props.actionState?.[`pending${capitalized}TaskId`],
  );
}

function isActionBusy(row, action) {
  const directTaskId = actionTaskId(action);
  if (directTaskId) return directTaskId === row.id;
  const activeAction = normalizeText(props.actionState?.action ?? props.actionState?.type);
  const activeTaskId = normalizeId(props.actionState?.taskId ?? props.actionState?.task_id);
  return booleanValue(props.actionState?.busy, false)
    && (!activeAction || activeAction === action)
    && (!activeTaskId || activeTaskId === row.id);
}

function rowHasBusyAction(row) {
  return booleanValue(props.actionState?.busy, false)
    || ["edit", "add", "delete"].some((action) => isActionBusy(row, action));
}

function canAddReference(row) {
  return props.supportsTaskNodes && hasCurrentTree.value && taskCanCreateNode(row.task);
}

function updateSearchQuery(event) {
  const value = String(event?.target?.value ?? "");
  localSearchQuery.value = value;
  emit("update:searchQuery", value);
}

function clearSearchQuery() {
  if (!localSearchQuery.value) return;
  localSearchQuery.value = "";
  emit("update:searchQuery", "");
  document.getElementById(searchInputId)?.focus?.();
}

function setFilter(value) {
  const nextFilter = normalizeFilter(value);
  if (localFilter.value === nextFilter) return;
  localFilter.value = nextFilter;
  emit("update:filter", nextFilter);
}

function setWorkflowFilter(event) {
  const nextFilter = normalizeWorkflowFilter(event?.target?.value);
  if (localWorkflowFilter.value === nextFilter) return;
  localWorkflowFilter.value = nextFilter;
  emit("update:workflowFilter", nextFilter);
}

function togglePositions(taskId) {
  const next = new Set(expandedTaskIds.value);
  if (next.has(taskId)) next.delete(taskId);
  else next.add(taskId);
  expandedTaskIds.value = next;
}

function selectTask(row) {
  emit("select-task", { task: row.task, taskId: row.id });
}

function editTask(row) {
  emit("edit-task", { task: row.task, taskId: row.id, canEdit: row.canEdit });
}

function addReference(row) {
  if (!canAddReference(row) || rowHasBusyAction(row)) return;
  emit("add-reference", {
    task: row.task,
    taskId: row.id,
    currentTreeContext: props.currentTreeContext,
    targetTreeKey: currentTreeKey.value,
  });
}

function openDeleteConfirm(row) {
  if (!row.canDeleteTask || rowHasBusyAction(row)) return;
  pendingDelete.value = row;
}

function closeDeleteConfirm() {
  pendingDelete.value = null;
}

function confirmTaskDelete() {
  const row = pendingDelete.value;
  if (!row) return;
  pendingDelete.value = null;
  emit("request-delete-task", {
    task: row.task,
    taskId: row.id,
    positionCount: row.locationCount,
    nodeIds: row.positions.map((position) => position.nodeId).filter(Boolean),
  });
}

const deleteConfirmMessage = computed(() => {
  const count = pendingDelete.value?.locationCount || 0;
  if (!count) return "删除任务本体，若有引用则原位转为独立文本并保留下级。";
  return `涉及 ${count} 个位置。删除任务本体，全部引用原位转为独立文本并保留下级；本体下级提升到原父级。`;
});

watch(
  () => props.searchQuery,
  (value) => {
    const nextValue = String(value || "");
    if (nextValue !== localSearchQuery.value) localSearchQuery.value = nextValue;
  },
);

watch(
  () => props.filter,
  (value) => {
    const nextFilter = normalizeFilter(value);
    if (nextFilter !== localFilter.value) localFilter.value = nextFilter;
  },
);

watch(
  () => props.workflowFilter,
  (value) => {
    const nextFilter = normalizeWorkflowFilter(value);
    if (nextFilter !== localWorkflowFilter.value) localWorkflowFilter.value = nextFilter;
  },
);

watch(
  () => taskRows.value.map((row) => row.id).join("\u0000"),
  () => {
    const availableIds = new Set(taskRows.value.map((row) => row.id));
    expandedTaskIds.value = new Set(
      [...expandedTaskIds.value].filter((taskId) => availableIds.has(taskId)),
    );
    if (pendingDelete.value && !availableIds.has(pendingDelete.value.id)) {
      pendingDelete.value = null;
    }
  },
);
</script>

<template>
  <section
    class="task-collection-view"
    :aria-labelledby="titleId"
    data-ai-surface="task.collection"
  >
    <h2 :id="titleId" class="sr-only">任务合集</h2>

    <div class="task-collection-toolbar">
      <div class="task-collection-search">
        <label class="sr-only" :for="searchInputId">搜索任务</label>
        <Search :size="15" aria-hidden="true" />
        <input
          :id="searchInputId"
          :value="localSearchQuery"
          type="search"
          name="taskCollectionQuery"
          autocomplete="off"
          placeholder="搜索任务标题、状态、负责人或位置"
          data-ai-field="task.collection.search"
          @input="updateSearchQuery"
        />
        <button
          v-if="localSearchQuery"
          type="button"
          class="task-collection-clear"
          aria-label="清空任务搜索"
          title="清空搜索"
          data-ai-action="task.collection.search.clear"
          @click="clearSearchQuery"
        >
          <X :size="14" aria-hidden="true" />
        </button>
      </div>

      <div class="task-collection-filters" role="group" aria-label="任务位置筛选">
        <button
          v-for="option in FILTER_OPTIONS"
          :key="option.id"
          type="button"
          :class="{ active: localFilter === option.id }"
          :aria-pressed="localFilter === option.id"
          :data-ai-action="`task.collection.filter.${option.id}`"
          @click="setFilter(option.id)"
        >
          {{ option.label }}
          <span>{{ option.id === "all" ? taskRows.length : unplacedCount }}</span>
        </button>
      </div>

      <div class="task-collection-workflow-filter">
        <label :for="`${instanceId}-workflow-filter`">状态</label>
        <select
          :id="`${instanceId}-workflow-filter`"
          :value="localWorkflowFilter"
          name="taskCollectionWorkflowState"
          data-ai-field="task.collection.workflow-state"
          @change="setWorkflowFilter"
        >
          <option v-for="option in WORKFLOW_FILTER_OPTIONS" :key="option.value" :value="option.value">{{ option.label }}</option>
        </select>
      </div>

      <div class="task-collection-target" :title="`当前投放目标：${currentTreeLabel}`">
        <span>当前树</span>
        <strong>{{ currentTreeLabel }}</strong>
      </div>
    </div>

    <div v-if="visibleError" class="task-collection-message is-error" role="alert">
      <span>{{ visibleError }}</span>
      <button type="button" data-ai-action="task.collection.retry" @click="emit('retry')">重试</button>
    </div>
    <div v-else-if="visibleStatus" class="task-collection-message is-status" role="status">
      {{ visibleStatus }}
    </div>

    <div class="task-collection-result-summary" aria-live="polite">{{ resultSummary }}</div>

    <div class="task-collection-table-scroll">
      <table class="task-collection-table">
        <caption class="sr-only">任务合集中的去重任务及其树节点位置</caption>
        <colgroup>
          <col class="task-collection-col-title" />
          <col class="task-collection-col-status" />
          <col class="task-collection-col-assignee" />
          <col class="task-collection-col-date" />
          <col class="task-collection-col-position" />
          <col class="task-collection-col-actions" />
        </colgroup>
        <thead>
          <tr>
            <th scope="col">任务标题</th>
            <th scope="col">状态</th>
            <th scope="col">负责人</th>
            <th scope="col">要求完成日期</th>
            <th scope="col">位置</th>
            <th scope="col">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="loading">
            <td colspan="6" class="task-collection-state-cell">
              <span role="status"><LoaderCircle :size="18" class="task-collection-spin" />正在加载任务合集…</span>
            </td>
          </tr>
          <tr v-else-if="!filteredTaskRows.length">
            <td colspan="6" class="task-collection-state-cell">
              <span v-if="localSearchQuery">没有符合条件的任务</span>
              <span v-else-if="localFilter === 'unplaced'">暂无未放入树的任务</span>
              <span v-else-if="localWorkflowFilter !== 'all'">当前状态下暂无任务</span>
              <span v-else>暂无任务</span>
            </td>
          </tr>
          <template v-for="row in filteredTaskRows" v-else :key="row.id">
            <tr
              class="task-collection-row"
              :class="{ selected: selectedId === row.id }"
            >
              <td>
                <button
                  type="button"
                  class="task-collection-title-button"
                  :class="{ selected: selectedId === row.id }"
                  :aria-pressed="selectedId === row.id"
                  :title="row.title"
                  :data-ai-action="`task.collection.select.${row.id}`"
                  @click="selectTask(row)"
                >
                  {{ row.title }}
                </button>
              </td>
              <td>
                <span class="task-collection-workflow-state" :class="`is-${row.workflowTone}`" :title="row.workflowStateLabel">
                  {{ row.workflowStateLabel }}
                </span>
              </td>
              <td>
                <span v-if="row.assigneeLabel" class="task-collection-cell-text" :title="row.assigneeLabel">
                  {{ row.assigneeLabel }}
                </span>
                <span v-else class="task-collection-muted">未指定</span>
              </td>
              <td>
                <time v-if="row.estimatedCompletionDate" :datetime="row.estimatedCompletionDate">{{ row.estimatedCompletionDate }}</time>
                <span v-else class="task-collection-muted">暂无日期</span>
              </td>
              <td>
                <button
                  v-if="row.positions.length"
                  type="button"
                  class="task-collection-position-toggle"
                  :aria-expanded="expandedTaskIds.has(row.id)"
                  :aria-controls="positionPanelId(row.id)"
                  :data-ai-action="`task.collection.positions.${row.id}`"
                  @click="togglePositions(row.id)"
                >
                  <ChevronDown v-if="expandedTaskIds.has(row.id)" :size="14" aria-hidden="true" />
                  <ChevronRight v-else :size="14" aria-hidden="true" />
                  {{ row.locationCount }} 个位置
                </button>
                <span
                  v-else-if="row.locationCount"
                  class="task-collection-position-hidden"
                  :title="`${row.locationCount} 个位置，当前无可见位置明细`"
                >{{ row.locationCount }} 个位置</span>
                <span v-else class="task-collection-unplaced">未放入树</span>
              </td>
              <td>
                <div class="task-collection-actions">
                  <button
                    type="button"
                    :disabled="rowHasBusyAction(row)"
                    :data-ai-action="`task.collection.${row.canEdit ? 'edit' : 'view'}.${row.id}`"
                    @click="editTask(row)"
                  >
                    <LoaderCircle v-if="isActionBusy(row, 'edit')" :size="14" class="task-collection-spin" aria-hidden="true" />
                    <Pencil v-else-if="row.canEdit" :size="14" aria-hidden="true" />
                    <Eye v-else :size="14" aria-hidden="true" />
                    {{ isActionBusy(row, "edit") ? "打开中…" : row.canEdit ? "编辑" : "查看" }}
                  </button>
                  <button
                    type="button"
                    :disabled="!canAddReference(row) || rowHasBusyAction(row)"
                    :title="!props.supportsTaskNodes ? '服务端尚未启用多位置任务节点' : hasCurrentTree ? `添加到${currentTreeLabel}` : '请先选择目标树'"
                    :data-ai-action="`task.collection.reference.add.${row.id}`"
                    @click="addReference(row)"
                  >
                    <LoaderCircle v-if="isActionBusy(row, 'add')" :size="14" class="task-collection-spin" aria-hidden="true" />
                    <Link2 v-else :size="14" aria-hidden="true" />
                    {{ isActionBusy(row, "add") ? "添加中…" : "添加到当前树" }}
                  </button>
                  <button
                    type="button"
                    class="danger"
                    :disabled="!row.canDeleteTask || rowHasBusyAction(row)"
                    :title="row.canDeleteTask ? '删除本体，引用转为文本' : '没有删除任务权限'"
                    :data-ai-action="`task.collection.delete.${row.id}`"
                    @click="openDeleteConfirm(row)"
                  >
                    <LoaderCircle v-if="isActionBusy(row, 'delete')" :size="14" class="task-collection-spin" aria-hidden="true" />
                    <Trash2 v-else :size="14" aria-hidden="true" />
                    {{ isActionBusy(row, "delete") ? "删除中…" : "删除任务" }}
                  </button>
                </div>
              </td>
            </tr>
            <tr
              v-if="expandedTaskIds.has(row.id) && row.positions.length"
              :id="positionPanelId(row.id)"
              class="task-collection-position-row"
            >
              <td colspan="6">
                <div class="task-collection-position-heading">
                  <span>任务位置</span>
                  <small v-if="row.hiddenPositionCount">当前可见 {{ row.positions.length }} 个，共 {{ row.locationCount }} 个</small>
                </div>
                <ol>
                  <li v-for="(position, index) in row.positions" :key="position.nodeId || `${row.id}-${index}`">
                    <span class="task-collection-position-index">{{ index + 1 }}</span>
                    <div>
                      <strong>{{ position.viewLabel }}</strong>
                      <span v-if="position.pathText">{{ position.pathText }}</span>
                    </div>
                    <span v-if="position.treeKey && position.treeKey === currentTreeKey" class="task-collection-current-chip">
                      当前树
                    </span>
                  </li>
                </ol>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>

    <ConfirmDialog
      :open="Boolean(pendingDelete)"
      title="删除任务本体？"
      :message="deleteConfirmMessage"
      confirm-label="确认删除"
      tone="danger"
      @cancel="closeDeleteConfirm"
      @confirm="confirmTaskDelete"
    />
  </section>
</template>

<style scoped>
.task-collection-view {
  --collection-ink: var(--mvp-ink, #0f172a);
  --collection-muted: var(--mvp-muted, #64748b);
  --collection-line: var(--mvp-line, #dbe3ee);
  --collection-blue: var(--mvp-blue, #1d4ed8);
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  overflow: hidden;
  background: #ffffff;
  color: var(--collection-ink);
}

.task-collection-toolbar {
  display: flex;
  min-height: 48px;
  flex: 0 0 48px;
  align-items: center;
  gap: 10px;
  border-bottom: 1px solid var(--collection-line);
  padding: 7px 12px;
  background: #ffffff;
}

.task-collection-search {
  position: relative;
  display: flex;
  width: min(360px, 34vw);
  min-width: 240px;
  height: 32px;
  align-items: center;
  gap: 7px;
  border: 1px solid #d8e2ee;
  border-radius: 6px;
  background: #ffffff;
  padding: 0 8px;
  color: #94a3b8;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}

.task-collection-search:focus-within {
  border-color: #60a5fa;
  box-shadow: 0 0 0 2px rgb(96 165 250 / 16%);
}

.task-collection-search > svg {
  flex: 0 0 auto;
}

.task-collection-search input {
  width: 100%;
  min-width: 0;
  height: 30px;
  border: 0;
  outline: 0;
  background: transparent;
  padding: 0;
  color: #334155;
  font-size: 12px;
  font-weight: 500;
  line-height: 20px;
}

.task-collection-search input::placeholder {
  color: #94a3b8;
}

.task-collection-search input::-webkit-search-cancel-button {
  display: none;
}

.task-collection-clear {
  display: inline-flex;
  width: 24px;
  height: 24px;
  flex: 0 0 24px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 5px;
  background: transparent;
  padding: 0;
  color: #94a3b8;
}

.task-collection-clear:hover {
  background: #f1f5f9;
  color: #475569;
}

.task-collection-filters {
  display: inline-flex;
  height: 32px;
  align-items: center;
  gap: 2px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #f8fafc;
  padding: 2px;
}

.task-collection-filters button {
  display: inline-flex;
  height: 26px;
  align-items: center;
  gap: 6px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  padding: 0 9px;
  color: #64748b;
  font-size: 12px;
  font-weight: 600;
  line-height: 18px;
  white-space: nowrap;
}

.task-collection-filters button:hover {
  color: #334155;
}

.task-collection-filters button.active {
  background: #ffffff;
  color: var(--collection-blue);
  box-shadow: 0 1px 2px rgb(15 23 42 / 8%);
}

.task-collection-filters button span {
  min-width: 17px;
  border-radius: 4px;
  background: #e2e8f0;
  padding: 0 4px;
  color: #64748b;
  font-size: 10px;
  font-variant-numeric: tabular-nums;
  line-height: 17px;
  text-align: center;
}

.task-collection-filters button.active span {
  background: #dbeafe;
  color: #1d4ed8;
}

.task-collection-workflow-filter {
  display: flex;
  height: 32px;
  align-items: center;
  gap: 6px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #ffffff;
  padding: 0 7px 0 9px;
}

.task-collection-workflow-filter label {
  color: #94a3b8;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}

.task-collection-workflow-filter select {
  height: 26px;
  border: 0;
  outline: 0;
  background: #ffffff;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
}

.task-collection-workflow-filter:focus-within {
  border-color: #60a5fa;
  box-shadow: 0 0 0 2px rgb(96 165 250 / 16%);
}

.task-collection-target {
  display: flex;
  min-width: 0;
  max-width: 280px;
  align-items: center;
  gap: 6px;
  margin-left: auto;
  color: #94a3b8;
  font-size: 11px;
  line-height: 18px;
  white-space: nowrap;
}

.task-collection-target strong {
  min-width: 0;
  overflow: hidden;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
  text-overflow: ellipsis;
}

.task-collection-message {
  display: flex;
  min-height: 38px;
  flex: 0 0 auto;
  align-items: center;
  gap: 8px;
  border-bottom: 1px solid;
  padding: 7px 12px;
  font-size: 12px;
  font-weight: 500;
  line-height: 20px;
}

.task-collection-message span {
  min-width: 0;
  flex: 1;
}

.task-collection-message button {
  border: 0;
  border-radius: 5px;
  background: transparent;
  padding: 3px 7px;
  color: inherit;
  font-weight: 600;
}

.task-collection-message button:hover {
  background: rgb(255 255 255 / 70%);
}

.task-collection-message.is-error {
  border-color: #fecdd3;
  background: #fff1f2;
  color: #be123c;
}

.task-collection-message.is-status {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
}

.task-collection-result-summary {
  display: flex;
  min-height: 32px;
  flex: 0 0 32px;
  align-items: center;
  border-bottom: 1px solid #edf1f5;
  padding: 0 12px;
  color: #64748b;
  font-size: 11px;
  font-weight: 500;
  line-height: 18px;
}

.task-collection-table-scroll {
  min-height: 0;
  flex: 1;
  overflow: auto;
  scrollbar-color: #cbd5e1 transparent;
  scrollbar-width: thin;
}

.task-collection-table {
  width: 100%;
  min-width: 1120px;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;
  color: #475569;
  font-size: 12px;
}

.task-collection-table tbody {
  content-visibility: auto;
  contain-intrinsic-size: 0 420px;
}

.task-collection-col-title {
  width: auto;
}

.task-collection-col-status {
  width: 116px;
}

.task-collection-col-assignee {
  width: 170px;
}

.task-collection-col-date {
  width: 140px;
}

.task-collection-col-position {
  width: 135px;
}

.task-collection-col-actions {
  width: 345px;
}

.task-collection-table thead {
  position: sticky;
  top: 0;
  z-index: 2;
}

.task-collection-table th {
  height: 36px;
  border-bottom: 1px solid #e2e8f0;
  background: #f8fafc;
  padding: 0 12px;
  color: #64748b;
  font-size: 11px;
  font-weight: 600;
  line-height: 18px;
  text-align: left;
}

.task-collection-table td {
  height: 52px;
  border-bottom: 1px solid #edf1f5;
  background: #ffffff;
  padding: 8px 12px;
  vertical-align: middle;
}

.task-collection-row:hover td,
.task-collection-row.selected td {
  background: #f7fbff;
}

.task-collection-row.selected td:first-child {
  box-shadow: inset 3px 0 0 #2563eb;
}

.task-collection-title-button {
  display: -webkit-box;
  width: 100%;
  max-height: 40px;
  overflow: hidden;
  border: 0;
  border-radius: 4px;
  background: transparent;
  padding: 0;
  color: #0f172a;
  font-size: 13px;
  font-weight: 600;
  line-height: 20px;
  text-align: left;
  text-overflow: ellipsis;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
}

.task-collection-title-button:hover,
.task-collection-title-button.selected {
  color: #1d4ed8;
}

.task-collection-cell-text {
  display: block;
  overflow: hidden;
  color: #475569;
  line-height: 20px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-collection-muted {
  color: #94a3b8;
}

.task-collection-table time {
  color: #475569;
  font-variant-numeric: tabular-nums;
}

.task-collection-workflow-state {
  display: inline-flex;
  min-height: 25px;
  max-width: 100%;
  align-items: center;
  overflow: hidden;
  border: 1px solid #d7dee8;
  border-radius: 6px;
  background: #f8fafc;
  padding: 2px 8px;
  color: #64748b;
  font-size: 11px;
  font-weight: 650;
  line-height: 19px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-collection-workflow-state.is-unassigned { border-color: var(--task-tree-task-unassigned-border); background: var(--task-tree-task-unassigned-chip-surface); color: var(--task-tree-task-unassigned-text); }
.task-collection-workflow-state.is-acceptance { border-color: var(--task-tree-task-acceptance-border); background: var(--task-tree-task-acceptance-chip-surface); color: var(--task-tree-task-acceptance-text); }
.task-collection-workflow-state.is-pending { border-color: var(--task-tree-task-pending-border); background: var(--task-tree-task-pending-chip-surface); color: var(--task-tree-task-pending-text); }
.task-collection-workflow-state.is-processing { border-color: var(--task-tree-task-border); background: var(--task-tree-task-chip-surface); color: var(--task-tree-task-state-text); }
.task-collection-workflow-state.is-completion { border-color: var(--task-tree-task-completion-border); background: var(--task-tree-task-completion-chip-surface); color: var(--task-tree-task-completion-text); }
.task-collection-workflow-state.is-abandon { border-color: var(--task-tree-task-abandon-border); background: var(--task-tree-task-abandon-chip-surface); color: var(--task-tree-task-abandon-text); }
.task-collection-workflow-state.is-intervention { border-color: var(--task-tree-task-intervention-border); background: var(--task-tree-task-intervention-chip-surface); color: var(--task-tree-task-intervention-text); }
.task-collection-workflow-state.is-completed { border-color: var(--task-tree-task-completed-border); background: var(--task-tree-task-completed-chip-surface); color: var(--task-tree-task-completed-text); }
.task-collection-workflow-state.is-terminated { border-color: var(--task-tree-task-terminated-border); background: var(--task-tree-task-terminated-chip-surface); color: var(--task-tree-task-terminated-text); }

.task-collection-position-toggle {
  display: inline-flex;
  min-height: 28px;
  align-items: center;
  gap: 4px;
  border: 1px solid #dbeafe;
  border-radius: 6px;
  background: #eff6ff;
  padding: 3px 8px;
  color: #1d4ed8;
  font-size: 11px;
  font-weight: 600;
  line-height: 18px;
}

.task-collection-position-toggle:hover {
  border-color: #93c5fd;
  background: #dbeafe;
}

.task-collection-unplaced {
  display: inline-flex;
  min-height: 26px;
  align-items: center;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #f8fafc;
  padding: 2px 8px;
  color: #64748b;
  font-size: 11px;
  font-weight: 600;
  line-height: 18px;
}

.task-collection-position-hidden {
  display: inline-flex;
  min-height: 26px;
  align-items: center;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #f8fafc;
  padding: 2px 8px;
  color: #64748b;
  font-size: 11px;
  font-weight: 600;
  line-height: 18px;
}

.task-collection-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
}

.task-collection-actions button {
  display: inline-flex;
  height: 30px;
  align-items: center;
  justify-content: center;
  gap: 5px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #ffffff;
  padding: 0 9px;
  color: #475569;
  font-size: 11px;
  font-weight: 600;
  line-height: 16px;
  white-space: nowrap;
  transition: border-color 140ms ease, background-color 140ms ease, color 140ms ease;
}

.task-collection-actions button:hover:not(:disabled) {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
}

.task-collection-actions button.danger {
  border-color: #fee2e2;
  color: #dc2626;
}

.task-collection-actions button.danger:hover:not(:disabled) {
  border-color: #fecaca;
  background: #fef2f2;
  color: #b91c1c;
}

.task-collection-actions button:disabled {
  cursor: not-allowed;
  opacity: 0.48;
}

.task-collection-position-row td {
  height: auto;
  background: #f8fafc;
  padding: 0;
}

.task-collection-position-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border-bottom: 1px solid #e2e8f0;
  padding: 8px 16px 6px 28px;
  color: #64748b;
  font-size: 11px;
  font-weight: 600;
  line-height: 18px;
}

.task-collection-position-heading small {
  color: #94a3b8;
  font-size: 10px;
  font-weight: 500;
}

.task-collection-position-row ol {
  margin: 0;
  padding: 0 16px 8px 28px;
  list-style: none;
}

.task-collection-position-row li {
  display: flex;
  min-height: 40px;
  align-items: center;
  gap: 9px;
  border-bottom: 1px solid #edf1f5;
  padding: 6px 0;
}

.task-collection-position-row li:last-child {
  border-bottom: 0;
}

.task-collection-position-index {
  display: inline-flex;
  width: 22px;
  height: 22px;
  flex: 0 0 22px;
  align-items: center;
  justify-content: center;
  border-radius: 5px;
  background: #e2e8f0;
  color: #64748b;
  font-size: 10px;
  font-variant-numeric: tabular-nums;
  font-weight: 700;
}

.task-collection-position-row li > div {
  display: flex;
  min-width: 0;
  flex: 1;
  align-items: baseline;
  gap: 10px;
}

.task-collection-position-row li strong {
  flex: 0 0 auto;
  color: #334155;
  font-size: 12px;
  line-height: 18px;
}

.task-collection-position-row li div span {
  min-width: 0;
  overflow: hidden;
  color: #64748b;
  font-size: 11px;
  line-height: 18px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-collection-current-chip {
  flex: 0 0 auto;
  border: 1px solid #bfdbfe;
  border-radius: 5px;
  background: #eff6ff;
  padding: 1px 6px;
  color: #1d4ed8;
  font-size: 10px;
  font-weight: 600;
  line-height: 16px;
}

.task-collection-state-cell {
  height: 260px !important;
  color: #94a3b8;
  text-align: center;
}

.task-collection-state-cell > span {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12px;
  line-height: 20px;
}

.task-collection-spin {
  flex: 0 0 auto;
  animation: task-collection-spin 900ms linear infinite;
}

@keyframes task-collection-spin {
  to { transform: rotate(360deg); }
}

@media (prefers-reduced-motion: reduce) {
  .task-collection-spin {
    animation-duration: 1800ms;
  }
}
</style>
