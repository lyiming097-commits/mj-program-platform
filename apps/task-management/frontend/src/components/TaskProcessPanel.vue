<script setup>
import { computed, inject, onBeforeUnmount, ref, watch } from "vue";
import { LoaderCircle, RotateCcw } from "@lucide/vue";
import TaskRecordContent from "@/components/TaskRecordContent.vue";
import TaskRecordTable from "@/components/TaskRecordTable.vue";

import { normalizeTaskProcessRecord, taskApi } from "@/taskApi";
import { createTaskProcessReadState, taskProcessReadStateKey } from "@/taskProcessReadState";
import { formatRecordTime, isHumanProcessRecord, taskHistoryStage, taskRecordActionClass } from "@/taskRecordContent";

const props = defineProps({
  task: { type: Object, required: true },
  active: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  readOnly: { type: Boolean, default: false },
  subjectUserId: { type: String, default: "" },
  refreshToken: { type: [String, Number], default: 0 },
});

const emit = defineEmits(["request-action", "records-state", "response-context", "preview-change"]);

const PAGE_SIZE = 20;
const workflowRecords = ref([]);
const latestTerminalRecord = ref(null);
const serverFiltered = ref(false);
const loading = ref(false);
const loadingMore = ref(false);
const errorMessage = ref("");
const loadMoreError = ref("");
const processSnapshot = ref("");
const page = ref(1);
const totalPages = ref(1);
const workflowTotal = ref(0);
let loadSequence = 0;
let disposed = false;
let loadedKey = "";

const taskId = computed(() => String(props.task?.taskId ?? props.task?.id ?? "").trim());
const processReads = inject(taskProcessReadStateKey, null)
  || createTaskProcessReadState(() => "standalone-panel", taskApi.markTaskProcessRead);
const readState = computed(() => props.readOnly ? { eligible: false, unreadCount: 0 } : processReads.get(props.task));
const markingRead = computed(() => processReads.pending(props.task));
const readCutoff = ref(null);
const readError = ref("");

async function markAllRead() {
  if (props.readOnly || !readCutoff.value || loading.value || errorMessage.value || markingRead.value || props.disabled) return;
  const requestedId = taskId.value;
  readError.value = "";
  try {
    const response = await processReads.mark(props.task, { ...readCutoff.value });
    if (!disposed && requestedId === taskId.value && response?.processReadState?.unreadCount > 0) {
      // A newer update arrived while marking the snapshot. Show it, but leave
      // it unread until the user explicitly acknowledges this new snapshot.
      await loadRecords();
    }
  }
  catch (error) {
    if (!disposed && requestedId === taskId.value) readError.value = error?.message || "标记已读失败，请重试";
  }
}
const canRegisterProcess = computed(() => (
  !props.readOnly && Array.isArray(props.task?.availableProcessActions)
  && props.task.availableProcessActions.includes("progress")
));
const records = computed(() => (
  workflowRecords.value.filter(isHumanProcessRecord)
    .sort((left, right) => recordTimestamp(right) - recordTimestamp(left))
));
const total = computed(() => serverFiltered.value ? workflowTotal.value : records.value.length);
const canLoadMore = computed(() => page.value < totalPages.value);
const recordGroups = computed(() => records.value.reduce((groups, record) => {
  const stage = taskHistoryStage({ processRecord: record });
  const previous = groups.at(-1);
  if (previous?.stage.value === stage.value) previous.records.push(record);
  else groups.push({ key: `${stage.value}-${record.id}`, stage, records: [record] });
  return groups;
}, []));

function responseEnvelope(payload) {
  if (payload?.data && typeof payload.data === "object" && !Array.isArray(payload.data)) {
    return { ...payload, ...payload.data };
  }
  return payload || {};
}

function recordTimestamp(record) {
  const timestamp = Date.parse(String(record?.createdAt || ""));
  return Number.isNaN(timestamp) ? 0 : timestamp;
}

function mergeUniqueRecords(current, incoming) {
  const merged = new Map(current.map((record) => [record.id, record]));
  incoming.forEach((record) => merged.set(record.id, record));
  return [...merged.values()];
}

async function loadRecords({ append = false } = {}) {
  if (!props.active || !taskId.value || (append && (loading.value || loadingMore.value))) return;
  const requestedTaskId = taskId.value;
  const requestedPage = append ? page.value + 1 : 1;
  const sequence = ++loadSequence;
  if (append) loadingMore.value = true;
  else {
    loading.value = true;
    emit("records-state", {
      taskId: requestedTaskId,
      loading: true,
      error: "",
      records: [...(latestTerminalRecord.value ? [latestTerminalRecord.value] : []), ...workflowRecords.value],
    });
  }
  errorMessage.value = "";
  loadMoreError.value = "";
  try {
    const response = await taskApi.listTaskProcessRecords(requestedTaskId, {
      page: requestedPage,
      pageSize: PAGE_SIZE,
      contentOnly: true,
      personalWorkUserId: props.subjectUserId || undefined,
      snapshot: append ? processSnapshot.value : undefined,
    });
    if (disposed || sequence !== loadSequence || requestedTaskId !== taskId.value) return;
    emit("response-context", response);
    const envelope = responseEnvelope(response);
    if (!props.readOnly) processReads.observe(requestedTaskId, envelope.processReadState, Number(envelope.version || props.task.version || 0));
    if (!append) {
      processSnapshot.value = String(envelope.snapshot || "");
      const historyId = envelope.processReadState?.latestHistoryId;
      readCutoff.value = envelope.processThroughId !== undefined && historyId !== undefined
        ? { processId: String(envelope.processThroughId), historyId: String(historyId) }
        : null;
      latestTerminalRecord.value = envelope.latestTerminalRecord || null;
    }
    serverFiltered.value = envelope.contentOnly === true;
    const nextRecords = (Array.isArray(envelope.items) ? envelope.items : [])
      .map(normalizeTaskProcessRecord)
      .filter((record) => record.id);
    workflowRecords.value = append
      ? mergeUniqueRecords(workflowRecords.value, nextRecords)
      : nextRecords;
    page.value = Math.max(1, Number(envelope.page ?? requestedPage) || requestedPage);
    totalPages.value = Math.max(1, Number(envelope.totalPages ?? envelope.total_pages ?? 1) || 1);
    workflowTotal.value = Math.max(0, Number(envelope.total ?? workflowRecords.value.length) || 0);
    loadedKey = `${requestedTaskId}:${String(props.refreshToken)}`;
    emit("records-state", {
      taskId: requestedTaskId,
      loading: false,
      error: "",
      records: [...(latestTerminalRecord.value ? [latestTerminalRecord.value] : []), ...workflowRecords.value],
    });
  } catch (reason) {
    if (disposed || sequence !== loadSequence) return;
    if (!append) {
      workflowRecords.value = [];
      latestTerminalRecord.value = null;
      serverFiltered.value = false;
      page.value = 1;
      totalPages.value = 1;
      workflowTotal.value = 0;
      processSnapshot.value = "";
      readCutoff.value = null;
    }
    const message = reason instanceof Error ? reason.message : "处理记录加载失败";
    if (append) loadMoreError.value = message;
    else errorMessage.value = message;
    emit("records-state", {
      taskId: requestedTaskId,
      loading: false,
      error: errorMessage.value,
      records: [...(latestTerminalRecord.value ? [latestTerminalRecord.value] : []), ...workflowRecords.value],
    });
  } finally {
    if (!disposed && sequence === loadSequence) {
      loading.value = false;
      loadingMore.value = false;
    }
  }
}

watch(
  [taskId, () => props.active, () => props.refreshToken, () => props.subjectUserId, () => props.readOnly],
  ([nextTaskId, active, refreshToken, subjectUserId, readOnly], [previousTaskId, , , previousSubject, previousReadOnly] = []) => {
    if (nextTaskId !== previousTaskId || subjectUserId !== previousSubject || readOnly !== previousReadOnly) {
      loadSequence += 1;
      loadedKey = "";
      workflowRecords.value = [];
      latestTerminalRecord.value = null;
      serverFiltered.value = false;
      page.value = 1;
      totalPages.value = 1;
      workflowTotal.value = 0;
      readCutoff.value = null;
      readError.value = "";
      errorMessage.value = "";
      loadMoreError.value = "";
      processSnapshot.value = "";
    }
    if (!active || !nextTaskId) return;
    const key = `${nextTaskId}:${String(refreshToken)}`;
    if (loadedKey !== key) void loadRecords();
  },
  { immediate: true, flush: "post" },
);

onBeforeUnmount(() => {
  disposed = true;
  loadSequence += 1;
});

defineExpose({ reload: () => loadRecords() });
</script>

<template>
  <section class="task-process-panel" aria-labelledby="task-process-panel-title" data-ai-surface="task.detail.process">
    <header class="task-process-panel-header">
      <div>
        <span aria-hidden="true" />
        <h3 id="task-process-panel-title">处理记录</h3>
        <small v-if="total">{{ total }} 条</small>
        <small v-if="readState?.unreadCount" class="task-process-unread-count">{{ readState.unreadCount }} 条未读</small>
      </div>
      <div class="task-process-actions">
      <button v-if="readState?.eligible && !readOnly" type="button" class="task-process-mark-read"
        data-ai-action="task.process.read-all" :aria-busy="markingRead"
        :disabled="!readState.unreadCount || !readCutoff || loading || loadingMore || Boolean(errorMessage) || markingRead || disabled"
        @click="markAllRead"
      >{{ markingRead ? "标记中…" : "全部已读" }}</button>
      <button
        v-if="canRegisterProcess"
        type="button"
        class="task-process-register"
        :disabled="loading || loadingMore || disabled"
      data-ai-action="task.process.open"
      @click="emit('request-action', 'progress')"
      >登记处理</button>
      </div>
    </header>

    <p v-if="readError" class="task-process-read-error" role="alert">{{ readError }}</p>

    <div v-if="loading" class="task-process-state" role="status">
      <LoaderCircle :size="16" class="task-process-spin" aria-hidden="true" />正在加载处理记录
    </div>
    <div v-else-if="errorMessage" class="task-process-state is-error" role="alert">
      <span>{{ errorMessage }}</span>
      <button type="button" data-ai-action="task.process.retry" @click="loadRecords()"><RotateCcw :size="14" aria-hidden="true" />重试</button>
    </div>
    <p v-else-if="!records.length" class="task-process-empty" role="status">暂无处理记录</p>
    <div
      v-else
      class="task-process-table-scroll"
    >
      <TaskRecordTable :groups="recordGroups" caption="按任务状态分组的处理记录">
        <template #default="{ record }">
          <div class="task-record-heading">
            <strong :class="taskRecordActionClass(record.action)">{{ record.actionLabel || record.action }}</strong>
            <span class="task-record-heading__meta">{{ record.actorName || "系统" }} · {{ formatRecordTime(record.createdAt) }}</span>
          </div>
          <TaskRecordContent :record="record" @preview-change="emit('preview-change', $event)" />
        </template>
      </TaskRecordTable>
    </div>

    <footer v-if="canLoadMore" class="task-process-load-more">
      <span v-if="loadMoreError" class="task-process-read-error" role="alert">{{ loadMoreError }}</span>
      <button type="button" :disabled="loadingMore" data-ai-action="task.process.load-more" @click="loadRecords({ append: true })">
        <LoaderCircle v-if="loadingMore" :size="14" class="task-process-spin" aria-hidden="true" />
        <RotateCcw v-else :size="14" aria-hidden="true" />
        {{ loadingMore ? "加载中" : loadMoreError ? "重试加载" : "加载更多" }}
      </button>
    </footer>


  </section>
</template>

<style scoped>
.task-process-actions { display: flex; align-items: center; gap: 8px; }
.task-process-mark-read { padding: 5px 10px; border: 1px solid #e2e8f0; border-radius: 5px; background: #fff; color: #475569; font-size: 12px; cursor: pointer; }
.task-process-mark-read:hover:not(:disabled) { color: #2563eb; border-color: #2563eb; }
.task-process-mark-read:disabled { opacity: .5; cursor: default; }
.task-process-panel-header small.task-process-unread-count { color: #dc2626; }
.task-process-read-error { margin: 0; padding: 8px 14px; color: #dc2626; font-size: 12px; }
.task-process-panel {
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  background: #ffffff;
}

.task-process-panel-header,
.task-process-panel-header > div,
.task-process-register,
.task-process-state,
.task-process-state button,
.task-process-load-more,
.task-process-load-more button {
  display: flex;
  align-items: center;
}

.task-process-panel-header {
  min-height: 54px;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 16px;
}

.task-process-panel-header > div { min-width: 0; gap: 8px; }
.task-process-panel-header > div > span { width: 3px; height: 14px; border-radius: 2px; background: #2563eb; }
.task-process-panel-header h3 { margin: 0; color: #0f172a; font-size: 13px; font-weight: 650; line-height: 20px; }
.task-process-panel-header small { color: #94a3b8; font-size: 11px; }

.task-process-register,
.task-process-state button,
.task-process-load-more button {
  height: 32px;
  justify-content: center;
  gap: 6px;
  border: 1px solid #dbe3ee;
  border-radius: 6px;
  background: #ffffff;
  padding: 0 11px;
  color: #475569;
  font-size: 12px;
  font-weight: 650;
}

.task-process-register:hover:not(:disabled),
.task-process-state button:hover:not(:disabled),
.task-process-load-more button:hover:not(:disabled) { border-color: #bfdbfe; background: #eff6ff; color: #1d4ed8; }
.task-process-register { border-color: #2563eb; background: #2563eb; color: #ffffff; }
.task-process-register:hover:not(:disabled) { border-color: #1d4ed8; background: #1d4ed8; color: #ffffff; }
.task-process-register:disabled,
.task-process-load-more button:disabled { cursor: not-allowed; opacity: .48; }

.task-process-state {
  min-height: 116px;
  justify-content: center;
  gap: 7px;
  border-top: 1px solid #edf1f5;
  color: #64748b;
  font-size: 12px;
}

.task-process-state.is-error { flex-direction: column; color: #dc2626; }
.task-process-empty { margin: 0; border-top: 1px solid #edf1f5; padding: 42px 16px; color: #94a3b8; font-size: 12px; text-align: center; }
.task-process-spin { animation: task-process-spin 900ms linear infinite; }

.task-process-table-scroll { overflow-x: auto; border-top: 1px solid #edf1f5; }
.task-process-load-more { justify-content: center; border-top: 1px solid #edf1f5; padding: 10px 16px; }

@keyframes task-process-spin { to { transform: rotate(360deg); } }
</style>
