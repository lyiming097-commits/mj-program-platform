<script setup>
import { computed, nextTick, ref, useId, watch } from "vue";
import {
  CalendarDays,
  FilePlus,
  FileText,
  FolderKanban,
  Paperclip,
  Save,
  Trash2,
  UserPlus,
  Users,
  X,
} from "@lucide/vue";
import { PlatformDetailDrawer } from "@platform-ui";

import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { canContainKind } from "@/taskData";
import { formatDateOnly } from "@/taskApi";

const props = defineProps({
  open: { type: Boolean, default: false },
  node: { type: Object, default: null },
  people: { type: Array, default: () => [] },
  departments: { type: Array, default: () => [] },
  currentParentId: { type: String, default: "" },
  parentOptions: { type: Array, default: () => [] },
});

const emit = defineEmits(["update:open", "save", "request-delete"]);

const statusOptions = [
  { value: "todo", label: "未开始" },
  { value: "doing", label: "进行中" },
  { value: "risk", label: "有风险" },
  { value: "blocked", label: "受阻" },
  { value: "done", label: "已完成" },
];
const priorityOptions = [
  { value: "low", label: "低" },
  { value: "normal", label: "普通" },
  { value: "high", label: "高" },
  { value: "urgent", label: "紧急" },
];
const kindOptions = [
  { value: "category", label: "标签标签" },
  { value: "project", label: "项目" },
  { value: "task", label: "任务" },
];
const kindLabels = {
  map: "主题",
  category: "标签标签",
  project: "项目",
  task: "任务",
  group: "分组",
  view: "视图",
};
const planTypeOptions = [
  { value: "short", label: "短期项目/任务" },
  { value: "long", label: "长期项目/任务" },
  { value: "recurring", label: "周期性任务" },
];
const closeResultOptions = [
  { value: "", label: "打开" },
  { value: "completed", label: "完成" },
  { value: "suspended", label: "挂起" },
  { value: "abandoned", label: "放弃" },
  { value: "rejected", label: "驳回" },
];
const months = Array.from({ length: 12 }, (_, index) => index + 1);

const draft = ref(null);
const baselineFingerprint = ref("");
const discardConfirmOpen = ref(false);
const assigneeCandidate = ref("");
const recordContent = ref("");
const pendingFiles = ref([]);
const processError = ref("");
const fileInputRef = ref(null);
const parentCandidate = ref("");
const baselineParentId = ref("");

const instanceId = useId().replace(/:/g, "");
const idPrefix = `task-detail-${instanceId}`;
const drawerTitleId = `${idPrefix}-title`;
const peopleListId = `${idPrefix}-people`;
const departmentListId = `${idPrefix}-departments`;

const kindLabel = computed(() => kindLabels[draft.value?.kind] || "任务");

const normalizedPeople = computed(() => normalizeChoices(props.people));
const normalizedDepartments = computed(() => normalizeChoices(props.departments));
const availableParentOptions = computed(() => {
  if (!draft.value || draft.value.kind === "map") return [];
  const options = props.parentOptions.filter((option) => canContainKind(option.kind, draft.value.kind));
  const currentOption = props.parentOptions.find((option) => option.id === parentCandidate.value);
  if (currentOption && !options.some((option) => option.id === currentOption.id)) {
    return [currentOption, ...options];
  }
  return options;
});
const parentSelectionError = computed(() => {
  if (!draft.value || draft.value.kind === "map") return "";
  if (!parentCandidate.value) return "请选择一个上级节点。";
  const option = props.parentOptions.find((item) => item.id === parentCandidate.value);
  return !option || !canContainKind(option.kind, draft.value.kind)
    ? "当前节点性质不能放在该上级下，请重新选择。"
    : "";
});
const parentHelpText = computed(() => {
  if (!draft.value || draft.value.kind === "map") return "";
  const selected = props.parentOptions.find((option) => option.id === parentCandidate.value);
  if (!selected) return "请选择一个上级节点。";
  return parentSelectionError.value
    ? "当前节点性质不能放在该上级下，请重新选择。"
    : parentCandidate.value !== baselineParentId.value
      ? `保存后将移动到：${selected.path || selected.title}`
      : `当前位置：${selected.path || selected.title}`;
});

const isDirty = computed(() => {
  if (!draft.value) return false;
  return fingerprint(draft.value) !== baselineFingerprint.value
    || parentCandidate.value !== baselineParentId.value
    || Boolean(recordContent.value.trim())
    || pendingFiles.value.length > 0;
});

function clone(value) {
  if (value === null || value === undefined) return value;
  if (typeof structuredClone === "function") {
    try {
      return structuredClone(value);
    } catch {
      // Vue proxies are not structured-cloneable; the data model is JSON-shaped.
    }
  }
  return JSON.parse(JSON.stringify(value));
}

function fingerprint(value) {
  try {
    return JSON.stringify(value);
  } catch {
    return "";
  }
}

function clampInteger(value, minimum, maximum, fallback) {
  const number = Number.parseInt(value, 10);
  if (!Number.isFinite(number)) return fallback;
  return Math.min(maximum, Math.max(minimum, number));
}

function normalizeMonths(value) {
  const source = Array.isArray(value)
    ? value
    : String(value || "").split(/[,\s，、/]+/);
  return [...new Set(source
    .map((month) => Number.parseInt(month, 10))
    .filter((month) => month >= 1 && month <= 12))]
    .sort((left, right) => left - right);
}

function normalizeAssignees(value) {
  return [...new Set((Array.isArray(value) ? value : [])
    .map((name) => String(name || "").trim())
    .filter(Boolean))];
}

function normalizeAttachments(value) {
  return (Array.isArray(value) ? value : []).map((attachment) => {
    if (typeof attachment === "string") {
      return { id: makeId("attachment"), name: attachment, type: "", size: 0 };
    }
    return {
      ...clone(attachment || {}),
      id: attachment?.id || makeId("attachment"),
      name: String(attachment?.name || "未命名附件"),
      type: String(attachment?.type || ""),
      size: Number(attachment?.size || 0),
    };
  });
}

function normalizeRecords(value) {
  return (Array.isArray(value) ? value : []).map((record) => {
    if (typeof record === "string") {
      return {
        id: makeId("record"),
        content: record,
        createdAt: new Date().toISOString(),
        attachments: [],
      };
    }
    return {
      ...clone(record || {}),
      id: record?.id || makeId("record"),
      content: String(record?.content || record?.text || ""),
      createdAt: record?.createdAt || new Date().toISOString(),
      attachments: normalizeAttachments(record?.attachments),
    };
  });
}

function normalizeNode(node) {
  const source = clone(node || {});
  return {
    ...source,
    title: String(source.title || ""),
    note: String(source.note || ""),
    kind: kindLabels[source.kind] ? source.kind : "task",
    status: statusOptions.some((option) => option.value === source.status) ? source.status : "todo",
    priority: priorityOptions.some((option) => option.value === source.priority) ? source.priority : "normal",
    progress: clampInteger(source.progress, 0, 100, 0),
    start: String(source.start || ""),
    due: String(source.due || ""),
    planType: planTypeOptions.some((option) => option.value === source.planType) ? source.planType : "short",
    plannedMonths: normalizeMonths(source.plannedMonths),
    durationWeeks: clampInteger(source.durationWeeks, 1, 260, 1),
    owner: String(source.owner || ""),
    department: String(source.department || ""),
    person: String(source.person || ""),
    earlyStart: Boolean(source.earlyStart),
    closeResult: closeResultOptions.some((option) => option.value === source.closeResult) ? source.closeResult : "",
    assignees: normalizeAssignees(source.assignees),
    processRecords: normalizeRecords(source.processRecords),
  };
}

function normalizeChoices(items) {
  const values = (Array.isArray(items) ? items : [])
    .map((item) => {
      if (typeof item === "string" || typeof item === "number") return String(item).trim();
      return String(
        item?.name
          ?? item?.label
          ?? item?.displayName
          ?? item?.display_name
          ?? item?.value
          ?? "",
      ).trim();
    })
    .filter(Boolean);
  return [...new Set(values)];
}

function makeId(prefix) {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
}

function loadDraft(node) {
  draft.value = node ? normalizeNode(node) : null;
  baselineFingerprint.value = draft.value ? fingerprint(draft.value) : "";
  parentCandidate.value = draft.value?.kind === "map" ? "" : (props.currentParentId || "");
  baselineParentId.value = parentCandidate.value;
  assigneeCandidate.value = "";
  clearRecordComposer();
}

function clearRecordComposer() {
  recordContent.value = "";
  pendingFiles.value = [];
  processError.value = "";
  nextTick(() => {
    if (fileInputRef.value) fileInputRef.value.value = "";
  });
}

function requestClose() {
  if (discardConfirmOpen.value) return;
  if (isDirty.value) {
    discardConfirmOpen.value = true;
    return;
  }
  emit("update:open", false);
}

function cancelDiscard() {
  discardConfirmOpen.value = false;
}

function discardAndClose() {
  discardConfirmOpen.value = false;
  loadDraft(props.node);
  emit("update:open", false);
}

function saveDraft() {
  if (!draft.value || parentSelectionError.value) return;
  const savedNode = clone(draft.value);
  baselineFingerprint.value = fingerprint(savedNode);
  baselineParentId.value = parentCandidate.value;
  emit("save", { node: savedNode, parentId: parentCandidate.value });
}

function requestDelete() {
  if (!props.node) return;
  emit("request-delete", props.node);
}

function toggleMonth(month, checked) {
  if (!draft.value) return;
  const selected = new Set(normalizeMonths(draft.value.plannedMonths));
  if (checked) selected.add(month);
  else selected.delete(month);
  draft.value.plannedMonths = [...selected].sort((left, right) => left - right);
}

function handleStatusChange(event) {
  if (!draft.value) return;
  const status = String(event.currentTarget.value || "todo");
  draft.value.status = status;
  if (status === "done") draft.value.progress = 100;
}

function handleProgressInput(event) {
  if (!draft.value) return;
  const progress = clampInteger(event.currentTarget.value, 0, 100, 0);
  draft.value.progress = progress;
  if (progress >= 100) draft.value.status = "done";
  else if (draft.value.status === "done") draft.value.status = "doing";
}

function addAssignee() {
  if (!draft.value) return;
  const name = assigneeCandidate.value.trim();
  if (!name) return;
  if (!draft.value.assignees.includes(name)) draft.value.assignees.push(name);
  assigneeCandidate.value = "";
}

function removeAssignee(index) {
  draft.value?.assignees.splice(index, 1);
}

function handleFiles(event) {
  pendingFiles.value = Array.from(event.target.files || []);
  if (pendingFiles.value.length) processError.value = "";
}

function addProcessRecord() {
  if (!draft.value) return;
  const content = recordContent.value.trim();
  if (!content && !pendingFiles.value.length) {
    processError.value = "请填写执行记录或选择附件。";
    return;
  }

  const attachments = pendingFiles.value.map((file) => ({
    id: makeId("attachment"),
    name: file.name,
    type: file.type,
    size: file.size,
  }));
  draft.value.processRecords.unshift({
    id: makeId("record"),
    content,
    createdAt: new Date().toISOString(),
    attachments,
  });
  clearRecordComposer();
}

function removeProcessRecord(index) {
  draft.value?.processRecords.splice(index, 1);
}

function formatRecordDate(value) {
  return formatDateOnly(value, "未记录日期");
}

function formatFileSize(value) {
  const bytes = Number(value || 0);
  if (!bytes) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

watch(
  [() => props.open, () => props.node],
  ([open, node], [wasOpen, previousNode] = []) => {
    if (open && (!wasOpen || node !== previousNode)) {
      loadDraft(node);
      return;
    }
    if (!open) {
      discardConfirmOpen.value = false;
      loadDraft(node);
    }
  },
  { immediate: true },
);
</script>

<template>
  <PlatformDetailDrawer
    :open="Boolean(open && draft)"
    :labelled-by="drawerTitleId"
    :suspended="discardConfirmOpen"
    @close="requestClose"
  >
    <form v-if="draft" class="task-detail-shell" @submit.prevent="saveDraft">
      <header class="task-detail-header">
        <div class="task-detail-heading">
          <span class="task-detail-heading__icon" aria-hidden="true">
            <FolderKanban :size="20" />
          </span>
          <div class="task-detail-heading__copy">
            <h2 :id="drawerTitleId" :title="draft.title || '任务详情'">
              {{ draft.title || "任务详情" }}
            </h2>
            <span class="kind-badge">{{ kindLabel }}</span>
          </div>
        </div>
        <button
          type="button"
          class="icon-button"
          aria-label="关闭任务详情"
          title="关闭"
          @click="requestClose"
        >
          <X :size="20" />
        </button>
      </header>

      <div class="task-detail-body">
        <section class="detail-section" :aria-labelledby="`${idPrefix}-basic-heading`">
          <div class="section-heading">
            <FileText :size="17" aria-hidden="true" />
            <h3 :id="`${idPrefix}-basic-heading`">基本信息</h3>
          </div>

          <div class="field-grid">
            <div class="form-field form-field--wide">
              <label :for="`${idPrefix}-title-input`">名称</label>
              <input
                :id="`${idPrefix}-title-input`"
                v-model.trim="draft.title"
                name="title"
                type="text"
                autocomplete="off"
                required
              />
            </div>

            <div class="form-field form-field--wide">
              <label :for="`${idPrefix}-note-input`">说明</label>
              <textarea
                :id="`${idPrefix}-note-input`"
                v-model="draft.note"
                name="note"
                rows="3"
                placeholder="记录目标、验收标准或关键上下文"
              />
            </div>

            <div class="form-field">
              <label :for="`${idPrefix}-kind-input`">节点性质</label>
              <select
                :id="`${idPrefix}-kind-input`"
                v-model="draft.kind"
                name="kind"
                :disabled="draft.kind === 'map'"
              >
                <option v-if="!kindOptions.some((option) => option.value === draft.kind)" :value="draft.kind">
                  {{ kindLabel }}
                </option>
                <option v-for="option in kindOptions" :key="option.value" :value="option.value">
                  {{ option.label }}
                </option>
              </select>
            </div>

            <div v-if="draft.kind !== 'map'" class="form-field form-field--wide">
              <label :for="`${idPrefix}-parent-input`">上级节点</label>
              <select
                :id="`${idPrefix}-parent-input`"
                v-model="parentCandidate"
                name="parentId"
                :aria-invalid="Boolean(parentSelectionError)"
                :aria-describedby="`${idPrefix}-parent-help`"
              >
                <option v-if="!availableParentOptions.length" value="">暂无可选上级节点</option>
                <option
                  v-for="option in availableParentOptions"
                  :key="option.id"
                  :value="option.id"
                >
                  {{ option.title }}（{{ kindLabels[option.kind] || "节点" }}） · {{ option.path || option.title }}
                </option>
              </select>
              <p
                :id="`${idPrefix}-parent-help`"
                class="field-hint"
                :class="{ 'field-hint--error': parentSelectionError }"
              >
                {{ parentSelectionError || parentHelpText }}
              </p>
            </div>

            <div class="form-field">
              <label :for="`${idPrefix}-status-input`">当前状态</label>
              <select
                :id="`${idPrefix}-status-input`"
                :value="draft.status"
                name="status"
                @change="handleStatusChange"
              >
                <option v-for="option in statusOptions" :key="option.value" :value="option.value">
                  {{ option.label }}
                </option>
              </select>
            </div>

            <div class="form-field">
              <label :for="`${idPrefix}-priority-input`">优先级</label>
              <select :id="`${idPrefix}-priority-input`" v-model="draft.priority" name="priority">
                <option v-for="option in priorityOptions" :key="option.value" :value="option.value">
                  {{ option.label }}
                </option>
              </select>
            </div>

            <div class="form-field form-field--wide">
              <div class="range-label">
                <label :for="`${idPrefix}-progress-input`">进度</label>
                <output :for="`${idPrefix}-progress-input`">{{ draft.progress }}%</output>
              </div>
              <input
                :id="`${idPrefix}-progress-input`"
                :value="draft.progress"
                name="progress"
                type="range"
                min="0"
                max="100"
                step="5"
                @input="handleProgressInput"
              />
            </div>

            <div class="form-field">
              <label :for="`${idPrefix}-due-input`">
                <CalendarDays :size="14" aria-hidden="true" />
                预计完成日期
              </label>
              <input :id="`${idPrefix}-due-input`" v-model="draft.due" name="due" type="date" />
            </div>

            <div class="form-field">
              <label :for="`${idPrefix}-start-input`">
                <CalendarDays :size="14" aria-hidden="true" />
                开始执行时间
              </label>
              <input :id="`${idPrefix}-start-input`" v-model="draft.start" name="start" type="date" />
            </div>

            <div class="form-field">
              <label :for="`${idPrefix}-plan-type-input`">计划类型</label>
              <select :id="`${idPrefix}-plan-type-input`" v-model="draft.planType" name="planType">
                <option v-for="option in planTypeOptions" :key="option.value" :value="option.value">
                  {{ option.label }}
                </option>
              </select>
            </div>

            <div class="form-field">
              <label :for="`${idPrefix}-duration-input`">预计总周数</label>
              <input
                :id="`${idPrefix}-duration-input`"
                v-model.number="draft.durationWeeks"
                name="durationWeeks"
                type="number"
                min="1"
                max="260"
                step="1"
              />
            </div>

            <fieldset class="month-fieldset form-field--wide">
              <legend>计划实施月份</legend>
              <div class="month-grid">
                <label v-for="month in months" :key="month" class="month-option">
                  <input
                    type="checkbox"
                    :name="`plannedMonth-${month}`"
                    :checked="draft.plannedMonths.includes(month)"
                    @change="toggleMonth(month, $event.target.checked)"
                  />
                  <span>{{ month }}月</span>
                </label>
              </div>
            </fieldset>

            <div class="form-field">
              <label :for="`${idPrefix}-owner-input`">负责人</label>
              <input
                :id="`${idPrefix}-owner-input`"
                v-model.trim="draft.owner"
                name="owner"
                type="text"
                autocomplete="off"
                :list="peopleListId"
                placeholder="输入或选择负责人"
              />
            </div>

            <div class="form-field">
              <label :for="`${idPrefix}-department-input`">部门</label>
              <input
                :id="`${idPrefix}-department-input`"
                v-model.trim="draft.department"
                name="department"
                type="text"
                autocomplete="off"
                :list="departmentListId"
                placeholder="输入或选择部门"
              />
            </div>

            <div class="form-field">
              <label :for="`${idPrefix}-person-input`">执行人</label>
              <input
                :id="`${idPrefix}-person-input`"
                v-model.trim="draft.person"
                name="person"
                type="text"
                autocomplete="off"
                :list="peopleListId"
                placeholder="输入或选择执行人"
              />
            </div>

            <label class="checkbox-field">
              <input v-model="draft.earlyStart" name="earlyStart" type="checkbox" />
              <span>确认提前执行并加入个人本周任务池</span>
            </label>
          </div>
        </section>

        <section class="detail-section" :aria-labelledby="`${idPrefix}-assignment-heading`">
          <div class="section-heading">
            <Users :size="17" aria-hidden="true" />
            <h3 :id="`${idPrefix}-assignment-heading`">任务指派</h3>
            <span class="section-count">{{ draft.assignees.length }} 人</span>
          </div>

          <div class="assignee-composer">
            <div class="form-field">
              <label :for="`${idPrefix}-assignee-input`">新指派人员</label>
              <input
                :id="`${idPrefix}-assignee-input`"
                v-model="assigneeCandidate"
                type="text"
                autocomplete="off"
                :list="peopleListId"
                placeholder="输入或选择姓名"
                @keydown.enter.prevent="addAssignee"
              />
            </div>
            <button type="button" class="secondary-button" @click="addAssignee">
              <UserPlus :size="16" aria-hidden="true" />
              添加人员
            </button>
          </div>

          <p v-if="!draft.assignees.length" class="empty-state" role="status">暂无指派人员</p>
          <ul v-else class="assignee-list" aria-label="已指派人员">
            <li v-for="(name, index) in draft.assignees" :key="`${name}-${index}`">
              <span class="avatar" aria-hidden="true">{{ name.slice(0, 1) }}</span>
              <span class="assignee-name">{{ name }}</span>
              <button
                type="button"
                class="icon-button icon-button--small"
                :aria-label="`移除指派人员 ${name}`"
                :title="`移除 ${name}`"
                @click="removeAssignee(index)"
              >
                <X :size="16" />
              </button>
            </li>
          </ul>
        </section>

        <section class="detail-section" :aria-labelledby="`${idPrefix}-process-heading`">
          <div class="section-heading">
            <FilePlus :size="17" aria-hidden="true" />
            <h3 :id="`${idPrefix}-process-heading`">执行过程</h3>
          </div>

          <div class="form-field close-result-field">
            <label :for="`${idPrefix}-close-result-input`">结束处理</label>
            <select
              :id="`${idPrefix}-close-result-input`"
              v-model="draft.closeResult"
              name="closeResult"
            >
              <option v-for="option in closeResultOptions" :key="option.value" :value="option.value">
                {{ option.label }}
              </option>
            </select>
          </div>

          <div class="record-composer">
            <div class="form-field">
              <label :for="`${idPrefix}-record-input`">执行记录</label>
              <textarea
                :id="`${idPrefix}-record-input`"
                v-model="recordContent"
                rows="3"
                placeholder="记录执行过程、沟通结论、变更原因或验收情况"
                :aria-describedby="processError ? `${idPrefix}-process-error` : undefined"
                @input="processError = ''"
              />
            </div>

            <div class="form-field">
              <label :for="`${idPrefix}-file-input`">上传附件</label>
              <input
                :id="`${idPrefix}-file-input`"
                ref="fileInputRef"
                type="file"
                multiple
                @change="handleFiles"
              />
              <ul v-if="pendingFiles.length" class="pending-files" aria-label="待添加附件">
                <li v-for="file in pendingFiles" :key="`${file.name}-${file.lastModified}`">
                  <Paperclip :size="14" aria-hidden="true" />
                  <span>{{ file.name }}</span>
                </li>
              </ul>
            </div>

            <p v-if="processError" :id="`${idPrefix}-process-error`" class="field-error" role="alert">
              {{ processError }}
            </p>

            <div class="record-composer__actions">
              <button type="button" class="primary-button primary-button--compact" @click="addProcessRecord">
                <FilePlus :size="16" aria-hidden="true" />
                添加记录
              </button>
            </div>
          </div>

          <p v-if="!draft.processRecords.length" class="empty-state" role="status">暂无执行过程记录。</p>
          <ol v-else class="record-list" aria-label="执行过程记录">
            <li v-for="(record, index) in draft.processRecords" :key="record.id || index" class="record-item">
              <div class="record-item__header">
                <time :datetime="record.createdAt">{{ formatRecordDate(record.createdAt) }}</time>
                <button
                  type="button"
                  class="icon-button icon-button--small icon-button--danger"
                  :aria-label="`删除 ${formatRecordDate(record.createdAt)} 的执行记录`"
                  title="删除执行记录"
                  @click="removeProcessRecord(index)"
                >
                  <Trash2 :size="15" />
                </button>
              </div>
              <p v-if="record.content" class="record-item__content">{{ record.content }}</p>
              <ul v-if="record.attachments?.length" class="attachment-list" aria-label="附件">
                <li v-for="attachment in record.attachments" :key="attachment.id || attachment.name">
                  <Paperclip :size="14" aria-hidden="true" />
                  <a
                    v-if="attachment.dataUrl"
                    :href="attachment.dataUrl"
                    :download="attachment.name"
                  >{{ attachment.name }}</a>
                  <span v-else>{{ attachment.name }}</span>
                  <small v-if="formatFileSize(attachment.size)">{{ formatFileSize(attachment.size) }}</small>
                </li>
              </ul>
            </li>
          </ol>
        </section>

        <datalist :id="peopleListId">
          <option v-for="person in normalizedPeople" :key="person" :value="person" />
        </datalist>
        <datalist :id="departmentListId">
          <option v-for="department in normalizedDepartments" :key="department" :value="department" />
        </datalist>
      </div>

      <footer class="task-detail-footer">
        <button
          type="button"
          class="danger-button"
          data-ai-action="task.delete.request"
          @click="requestDelete"
        >
          <Trash2 :size="16" aria-hidden="true" />
          删除
        </button>
        <div class="task-detail-footer__primary-actions">
          <button type="button" class="secondary-button" @click="requestClose">
            <X :size="16" aria-hidden="true" />
            取消
          </button>
          <button type="submit" class="primary-button" data-ai-action="task.save" :disabled="Boolean(parentSelectionError)">
            <Save :size="16" aria-hidden="true" />
            保存
          </button>
        </div>
      </footer>
    </form>

    <ConfirmDialog
      :open="discardConfirmOpen"
      title="放弃未保存的修改？"
      message="关闭后，本次对任务详情的修改不会保留。"
      confirm-label="放弃修改"
      cancel-label="继续编辑"
      tone="warning"
      @cancel="cancelDiscard"
      @confirm="discardAndClose"
    />
  </PlatformDetailDrawer>
</template>

<style scoped>
.task-detail-shell {
  --detail-accent: #2563eb;
  --detail-accent-hover: #1d4ed8;
  --detail-border: #dbe3ed;
  --detail-border-soft: #edf1f5;
  --detail-muted: #64748b;
  --detail-text: #0f172a;
  display: flex;
  min-height: 0;
  height: 100%;
  flex-direction: column;
  color: var(--detail-text);
  font-family: inherit;
}

.task-detail-header,
.task-detail-footer {
  position: relative;
  z-index: 2;
  flex: 0 0 auto;
  background: #ffffff;
}

.task-detail-header {
  display: flex;
  min-height: 72px;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid var(--detail-border-soft);
  padding: 14px 20px;
  box-shadow: 0 6px 18px -16px rgb(15 23 42 / 45%);
}

.task-detail-heading {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 12px;
}

.task-detail-heading__icon {
  display: inline-flex;
  width: 40px;
  height: 40px;
  flex: 0 0 40px;
  align-items: center;
  justify-content: center;
  border: 1px solid #bfdbfe;
  border-radius: 8px;
  background: #eff6ff;
  color: var(--detail-accent);
}

.task-detail-heading__copy {
  min-width: 0;
}

.task-detail-heading h2 {
  max-width: min(430px, calc(100vw - 130px));
  margin: 0;
  overflow: hidden;
  color: var(--detail-text);
  font-size: 17px;
  font-weight: 750;
  line-height: 1.35;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.kind-badge {
  display: inline-flex;
  align-items: center;
  min-height: 21px;
  margin-top: 4px;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  padding: 1px 7px;
  background: #f8fafc;
  color: #475569;
  font-size: 11px;
  font-weight: 700;
}

.task-detail-body {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  background: #f7f7f8;
  scrollbar-gutter: stable;
}

.detail-section {
  padding: 22px 24px 26px;
  border-bottom: 1px solid var(--detail-border);
  background: #ffffff;
}

.detail-section + .detail-section {
  margin-top: 8px;
  border-top: 1px solid var(--detail-border);
}

.section-heading {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 18px;
  color: var(--detail-accent);
}

.section-heading::before {
  width: 3px;
  height: 17px;
  border-radius: 2px;
  background: var(--detail-accent);
  content: "";
}

.section-heading h3 {
  margin: 0;
  color: #1e293b;
  font-size: 14px;
  font-weight: 750;
  line-height: 1.4;
}

.section-count {
  margin-left: auto;
  color: #94a3b8;
  font-size: 12px;
  font-weight: 650;
}

.field-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px 18px;
}

.form-field {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 7px;
}

.form-field--wide {
  grid-column: 1 / -1;
}

.form-field > label,
.range-label label,
.month-fieldset legend {
  display: flex;
  align-items: center;
  gap: 5px;
  color: #475569;
  font-size: 12px;
  font-weight: 700;
  line-height: 1.4;
}

.form-field input:not([type="range"]):not([type="file"]),
.form-field select,
.form-field textarea {
  width: 100%;
  min-width: 0;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  background: #ffffff;
  color: #1e293b;
  font-size: 14px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}

.form-field input:not([type="range"]):not([type="file"]),
.form-field select {
  height: 38px;
  padding: 0 10px;
}

.form-field textarea {
  min-height: 82px;
  resize: vertical;
  padding: 9px 10px;
  line-height: 1.55;
}

.form-field input::placeholder,
.form-field textarea::placeholder {
  color: #94a3b8;
}

.form-field input:focus,
.form-field select:focus,
.form-field textarea:focus {
  border-color: #60a5fa;
  outline: none;
  box-shadow: 0 0 0 3px rgb(37 99 235 / 12%);
}

.range-label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.range-label output {
  min-width: 44px;
  color: var(--detail-accent);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  font-weight: 750;
  text-align: right;
}

input[type="range"] {
  width: 100%;
  height: 24px;
  margin: 0;
  accent-color: var(--detail-accent);
}

.month-fieldset {
  min-width: 0;
  margin: 0;
  border: 0;
  padding: 0;
}

.month-fieldset legend {
  margin-bottom: 8px;
  padding: 0;
}

.month-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 6px;
}

.month-option {
  position: relative;
  display: block;
  cursor: pointer;
}

.month-option input {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  opacity: 0;
}

.month-option span {
  display: flex;
  min-height: 34px;
  align-items: center;
  justify-content: center;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  background: #ffffff;
  color: #475569;
  font-size: 12px;
  font-weight: 650;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}

.month-option input:checked + span {
  border-color: #93c5fd;
  background: #eff6ff;
  color: #1d4ed8;
}

.month-option input:focus-visible + span {
  outline: 2px solid var(--detail-accent);
  outline-offset: 2px;
}

.checkbox-field {
  display: flex;
  min-height: 38px;
  align-items: center;
  gap: 9px;
  align-self: end;
  border: 1px solid #dbe3ed;
  border-radius: 6px;
  padding: 8px 10px;
  background: #f8fafc;
  color: #334155;
  font-size: 12px;
  font-weight: 650;
  line-height: 1.4;
  cursor: pointer;
}

.checkbox-field input {
  width: 16px;
  height: 16px;
  flex: 0 0 auto;
  margin: 0;
  accent-color: var(--detail-accent);
}

.assignee-composer {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: end;
  gap: 10px;
}

.assignee-list,
.record-list,
.attachment-list,
.pending-files {
  margin: 0;
  padding: 0;
  list-style: none;
}

.assignee-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  margin-top: 14px;
}

.assignee-list li {
  display: flex;
  min-width: 0;
  min-height: 42px;
  align-items: center;
  gap: 9px;
  border: 1px solid var(--detail-border);
  border-radius: 6px;
  padding: 5px 6px 5px 8px;
  background: #f8fafc;
}

.avatar {
  display: inline-flex;
  width: 28px;
  height: 28px;
  flex: 0 0 28px;
  align-items: center;
  justify-content: center;
  border: 1px solid #bfdbfe;
  border-radius: 50%;
  background: #eff6ff;
  color: #1d4ed8;
  font-size: 12px;
  font-weight: 750;
}

.assignee-name {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: #334155;
  font-size: 13px;
  font-weight: 650;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.close-result-field {
  max-width: 240px;
  margin-bottom: 14px;
}

.record-composer {
  border: 1px solid var(--detail-border);
  border-radius: 8px;
  padding: 14px;
  background: #f8fafc;
}

.record-composer > * + * {
  margin-top: 12px;
}

.form-field input[type="file"] {
  width: 100%;
  min-height: 40px;
  border: 1px dashed #94a3b8;
  border-radius: 6px;
  padding: 5px;
  background: #ffffff;
  color: #475569;
  font-size: 12px;
}

.form-field input[type="file"]::file-selector-button {
  min-height: 28px;
  margin-right: 9px;
  border: 0;
  border-radius: 5px;
  padding: 5px 10px;
  background: #e2e8f0;
  color: #334155;
  font-weight: 700;
  cursor: pointer;
}

.pending-files {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.pending-files li {
  display: inline-flex;
  min-width: 0;
  max-width: 100%;
  align-items: center;
  gap: 5px;
  border-radius: 5px;
  padding: 4px 7px;
  background: #e2e8f0;
  color: #475569;
  font-size: 11px;
}

.pending-files span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.field-error {
  margin: 0;
  color: #b91c1c;
  font-size: 12px;
  font-weight: 650;
}

.field-hint {
  margin: -1px 0 0;
  color: var(--detail-muted);
  font-size: 11px;
  line-height: 1.45;
}

.field-hint--error {
  color: #b91c1c;
  font-weight: 650;
}

.record-composer__actions {
  display: flex;
  justify-content: flex-end;
}

.record-list {
  display: grid;
  gap: 9px;
  margin-top: 14px;
}

.record-item {
  border: 1px solid var(--detail-border);
  border-radius: 8px;
  padding: 12px 13px;
  background: #ffffff;
}

.record-item__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.record-item__header time {
  color: #64748b;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  font-weight: 650;
}

.record-item__content {
  margin: 8px 0 0;
  color: #334155;
  font-size: 13px;
  line-height: 1.65;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.attachment-list {
  display: grid;
  gap: 5px;
  margin-top: 9px;
}

.attachment-list li {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 6px;
  min-width: 0;
  border-radius: 5px;
  padding: 6px 8px;
  background: #f1f5f9;
  color: #475569;
  font-size: 12px;
}

.attachment-list a,
.attachment-list span {
  min-width: 0;
  overflow: hidden;
  color: inherit;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.attachment-list a:hover {
  color: var(--detail-accent);
}

.attachment-list small {
  color: #94a3b8;
  font-size: 10px;
}

.empty-state {
  margin: 14px 0 0;
  border: 1px dashed #cbd5e1;
  border-radius: 6px;
  padding: 14px;
  color: #94a3b8;
  font-size: 12px;
  text-align: center;
}

.task-detail-footer {
  display: flex;
  min-height: 66px;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border-top: 1px solid var(--detail-border);
  padding: 12px 20px;
  box-shadow: 0 -7px 20px -18px rgb(15 23 42 / 55%);
}

.task-detail-footer__primary-actions {
  display: flex;
  align-items: center;
  gap: 9px;
}

.icon-button,
.primary-button,
.secondary-button,
.danger-button {
  display: inline-flex;
  min-height: 40px;
  align-items: center;
  justify-content: center;
  gap: 7px;
  border: 1px solid transparent;
  border-radius: 6px;
  font-size: 13px;
  font-weight: 700;
  line-height: 1.2;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}

.icon-button:focus-visible,
.primary-button:focus-visible,
.secondary-button:focus-visible,
.danger-button:focus-visible {
  outline: 2px solid var(--detail-accent);
  outline-offset: 2px;
}

.icon-button {
  width: 40px;
  flex: 0 0 40px;
  padding: 0;
  background: transparent;
  color: #64748b;
}

.icon-button:hover {
  background: #f1f5f9;
  color: #1e293b;
}

.icon-button--small {
  width: 34px;
  min-height: 34px;
  flex-basis: 34px;
}

.icon-button--danger:hover {
  background: #fef2f2;
  color: #dc2626;
}

.primary-button,
.secondary-button,
.danger-button {
  padding: 9px 15px;
}

.primary-button {
  border-color: var(--detail-accent);
  background: var(--detail-accent);
  color: #ffffff;
}

.primary-button:hover {
  border-color: var(--detail-accent-hover);
  background: var(--detail-accent-hover);
}

.primary-button:disabled {
  border-color: #cbd5e1;
  background: #cbd5e1;
  color: #64748b;
  cursor: not-allowed;
}

.primary-button--compact {
  min-height: 36px;
  padding: 7px 12px;
}

.secondary-button {
  border-color: #cbd5e1;
  background: #ffffff;
  color: #334155;
}

.secondary-button:hover {
  background: #f1f5f9;
}

.danger-button {
  border-color: #fecaca;
  background: #ffffff;
  color: #dc2626;
}

.danger-button:hover {
  background: #fef2f2;
}

@media (max-width: 640px) {
  .task-detail-header {
    min-height: 64px;
    padding: 11px 14px;
  }

  .task-detail-heading__icon {
    width: 36px;
    height: 36px;
    flex-basis: 36px;
  }

  .task-detail-heading h2 {
    max-width: calc(100vw - 125px);
    font-size: 15px;
  }

  .detail-section {
    padding: 18px 14px 22px;
  }

  .field-grid,
  .assignee-list {
    grid-template-columns: minmax(0, 1fr);
  }

  .form-field--wide {
    grid-column: auto;
  }

  .month-fieldset {
    grid-column: 1;
  }

  .month-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }

  .assignee-composer {
    grid-template-columns: minmax(0, 1fr);
  }

  .assignee-composer .secondary-button {
    justify-self: end;
  }

  .task-detail-footer {
    padding: 10px 12px;
  }

  .primary-button,
  .secondary-button,
  .danger-button {
    padding-inline: 12px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .icon-button,
  .primary-button,
  .secondary-button,
  .danger-button,
  .form-field input,
  .form-field select,
  .form-field textarea,
  .month-option span {
    transition: none;
  }
}
</style>
