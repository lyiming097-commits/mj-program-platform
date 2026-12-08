<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { Clock3, History, LoaderCircle, RefreshCw, X } from "@lucide/vue";

import { normalizeTaskProcessRecord, taskApi } from "@/taskApi";
import { formatRecordTime, taskHistoryStage, taskRecordActionClass } from "@/taskRecordContent";
import TaskRecordContent from "@/components/TaskRecordContent.vue";
import TaskRecordTable from "@/components/TaskRecordTable.vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  targetKind: { type: String, default: "" },
  targetId: { type: [String, Number], default: "" },
  nodeId: { type: [String, Number], default: "" },
  title: { type: String, default: "" },
  subjectUserId: { type: String, default: "" },
  triggerElement: { type: Object, default: null },
});

const emit = defineEmits(["close", "response-context"]);

const rows = ref([]);
const imagePreviewOpen = ref(false);
const desktopQuery = typeof window === "undefined" ? null : window.matchMedia("(min-width: 769px)");
const desktopHistory = ref(desktopQuery?.matches ?? true);
const updateDesktopHistory = () => { desktopHistory.value = desktopQuery.matches; };
const loading = ref(false);
const loadingMore = ref(false);
const errorMessage = ref("");
const loadMoreError = ref("");
const currentPage = ref(0);
const historySnapshot = ref("");
const totalRows = ref(0);
const hasMore = ref(false);
const panelRef = ref(null);
const closeButtonRef = ref(null);
const instanceId = useId().replace(/:/g, "");
const drawerTitleId = `task-history-title-${instanceId}`;
let loadSequence = 0;
let disposed = false;
let previousFocus = null;

const HISTORY_PAGE_SIZE = 50;
const STRUCTURAL_ACTIONS = new Set([
  "created",
  "created_from_copy",
  "copied",
  "deleted",
  "moved",
  "node_copied",
  "node_copy_source",
  "node_moved",
  "node_removed",
]);
const LOCATION_FIELDS = [
  ["treeName", "所属视图"],
  ["categoryName", "标签"],
  ["parentTask", "上级任务"],
  ["sortOrder", "排序"],
];

const normalizedTargetKind = computed(() => {
  const kind = String(props.targetKind || "").trim().toLowerCase();
  return ["task", "category", "todo-category"].includes(kind) ? kind : "";
});
const normalizedTargetId = computed(() => String(props.targetId ?? "").trim());
const normalizedNodeId = computed(() => String(props.nodeId ?? "").trim());
const drawerTitle = computed(() => String(props.title || "").trim() || (
  normalizedTargetKind.value === "category" ? "标签记录" : "任务记录"
));
const recordGroups = computed(() => rows.value.reduce((groups, record) => {
  const stage = normalizedTargetKind.value === "task"
    ? taskHistoryStage(record)
    : { value: "label", label: "标签记录", tone: "neutral" };
  const previous = groups.at(-1);
  if (previous?.stage.value === stage.value) previous.records.push(record);
  else groups.push({ key: `${stage.value}-${record.id}`, stage, records: [record] });
  return groups;
}, []));

const FOCUSABLE_SELECTOR = [
  "button:not([disabled])",
  "a[href]",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "[tabindex]:not([tabindex=\"-1\"])",
].join(",");

function responseEnvelope(payload) {
  if (payload?.data && typeof payload.data === "object" && !Array.isArray(payload.data)) {
    return { ...payload, ...payload.data };
  }
  return payload || {};
}

function plainObject(value) {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}

function safeDisplayValue(value) {
  if (value === null || value === undefined || value === "") return "-";
  if (["string", "number", "boolean"].includes(typeof value)) return String(value);
  if (Array.isArray(value) && value.every((item) => ["string", "number", "boolean"].includes(typeof item))) {
    return value.map(String).join("、") || "-";
  }
  return "";
}

function normalizeHistoryChange(item = {}) {
  const source = plainObject(item);
  const field = String(source.field ?? source.key ?? "").trim();
  const label = String(source.label ?? source.fieldLabel ?? source.field_label ?? field).trim();
  const before = safeDisplayValue(source.before ?? source.oldValue ?? source.old_value);
  const after = safeDisplayValue(source.after ?? source.newValue ?? source.new_value);
  if (!label || (!before && !after)) return null;
  return { field, label, before: before || "-", after: after || "-" };
}

function normalizeHistoryItem(item = {}, index = 0) {
  const details = plainObject(item.details);
  const sourceChanges = Array.isArray(item.changes)
    ? item.changes
    : Array.isArray(details.changes) ? details.changes : [];
  return {
    id: String(item.id ?? item.historyId ?? item.history_id ?? `history-${index}`),
    action: String(item.action ?? "").trim(),
    actionLabel: String(
      item.actionLabel
        ?? item.action_label
        ?? item.action
        ?? "更新记录",
    ).trim() || "更新记录",
    summary: String(item.summary ?? item.description ?? item.detail ?? "").trim(),
    details,
    targetName: String(item.targetName || item.target_name || props.title || "").trim(),
    processRecord: item.processRecord ? normalizeTaskProcessRecord(item.processRecord) : null,
    changes: sourceChanges.map(normalizeHistoryChange).filter(Boolean),
    actorUserId: String(item.actorUserId ?? item.actor_user_id ?? item.userId ?? item.user_id ?? "").trim(),
    actorName: String(item.actorName ?? item.actor_name ?? item.actor ?? item.userName ?? item.user_name ?? "").trim(),
    createdAt: item.createdAt ?? item.created_at ?? "",
  };
}

function historyItems(payload) {
  const envelope = responseEnvelope(payload);
  const source = Array.isArray(envelope)
    ? envelope
    : Array.isArray(envelope.items)
      ? envelope.items
      : Array.isArray(envelope.results) ? envelope.results : [];
  return source.map(normalizeHistoryItem);
}

function responseBoolean(value, fallback = false) {
  if (typeof value === "boolean") return value;
  if (value === 1 || value === "1" || String(value).toLowerCase() === "true") return true;
  if (value === 0 || value === "0" || String(value).toLowerCase() === "false") return false;
  return fallback;
}

function summaryLines(item) {
  return String(item?.summary || "")
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

function historyTitle(item) {
  const label = item?.actionLabel;
  if (label && label !== item.action && label !== "更新记录") return label;
  return compactSummaryTitle(item) || label || "更新记录";
}

function compactSummaryTitle(item) {
  const summary = summaryLines(item)[0] || "";
  const suffix = item.targetName ? `「${item.targetName}」` : "";
  return suffix && summary.endsWith(suffix) ? summary.slice(0, -suffix.length).trim() : summary;
}

function changeLine(change) {
  return `【${change.label}】${change.before} > ${change.after}`;
}

function describeLocation(value) {
  const source = plainObject(value);
  const parts = LOCATION_FIELDS.flatMap(([field, label]) => {
    if (!Object.prototype.hasOwnProperty.call(source, field)) return [];
    const displayValue = safeDisplayValue(source[field]);
    return displayValue ? [`${label}：${displayValue}`] : [];
  });
  return parts.join("；");
}

function structuralDetailLines(item) {
  if (!STRUCTURAL_ACTIONS.has(item?.action)) return [];
  const details = plainObject(item?.details);
  const result = [];
  const before = describeLocation(details.before) || describeLocation(details.source);
  const after = describeLocation(details.after) || describeLocation(details.location);
  if (before) result.push(`【来源位置】${before}`);
  if (after) result.push(`【目标位置】${after}`);
  return result;
}

function historyDetails(item) {
  const summaryDetails = summaryLines(item).slice(1);
  const summaryHasSourceLocation = summaryDetails.some((line) => /来源位置(?:：|:|】)/.test(line));
  const summaryHasTargetLocation = summaryDetails.some((line) => /目标位置(?:：|:|】)/.test(line));
  const structuralDetails = structuralDetailLines(item).filter((line) => (
    !(summaryHasSourceLocation && line.startsWith("【来源位置】"))
    && !(summaryHasTargetLocation && line.startsWith("【目标位置】"))
  ));
  const candidates = [
    ...(desktopHistory.value && compactSummaryTitle(item) && compactSummaryTitle(item) !== historyTitle(item) ? [compactSummaryTitle(item)] : []),
    ...summaryDetails,
    ...(item?.changes || []).map(changeLine),
    ...structuralDetails,
  ];
  const process = item.processRecord;
  if (process && process.fromState !== process.toState && !item.changes.some((change) => change.field === "workflowState")) {
    candidates.push(`【任务状态】${process.fromStateLabel || process.fromState} > ${process.toStateLabel || process.toState}`);
  }
  return [...new Set(candidates.map((line) => String(line || "").trim()).filter(Boolean))];
}

function focusableElements() {
  if (!panelRef.value) return [];
  return [...panelRef.value.querySelectorAll(FOCUSABLE_SELECTOR)]
    .filter((element) => element.getClientRects().length > 0);
}

function focusCloseButton() {
  nextTick(() => closeButtonRef.value?.focus?.({ preventScroll: true }));
}

function restoreTriggerFocus() {
  const target = previousFocus;
  previousFocus = null;
  nextTick(() => {
    if (target?.isConnected && !target.closest?.("[inert]")) {
      target.focus?.({ preventScroll: true });
    }
  });
}

function requestClose() {
  if (!props.open) return;
  emit("close");
}


function handleKeydown(event) {
  if (!props.open || imagePreviewOpen.value) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    requestClose();
    return;
  }
  if (event.key !== "Tab") return;

  const focusable = focusableElements();
  if (!focusable.length) {
    event.preventDefault();
    panelRef.value?.focus?.();
    return;
  }
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  const active = document.activeElement;
  if (event.shiftKey && (active === first || !panelRef.value?.contains(active))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (active === last || !panelRef.value?.contains(active))) {
    event.preventDefault();
    first.focus();
  }
}

function resetHistoryResults() {
  rows.value = [];
  currentPage.value = 0;
  historySnapshot.value = "";
  totalRows.value = 0;
  hasMore.value = false;
  loadMoreError.value = "";
}

async function loadHistory({ append = false } = {}) {
  if (!props.open || !normalizedTargetKind.value || !normalizedTargetId.value) return;
  if (loading.value || loadingMore.value || (append && !hasMore.value)) return;
  const requestedKind = normalizedTargetKind.value;
  const requestedId = normalizedTargetId.value;
  const requestedNodeId = normalizedNodeId.value;
  const requestedPage = append ? currentPage.value + 1 : 1;
  const sequence = ++loadSequence;
  if (append) loadingMore.value = true;
  else loading.value = true;
  errorMessage.value = "";
  loadMoreError.value = "";
  try {
    const response = await taskApi.listHistory(requestedKind, requestedId, {
      nodeId: requestedNodeId || undefined,
      personalWorkUserId: props.subjectUserId || undefined,
      page: requestedPage,
      pageSize: HISTORY_PAGE_SIZE,
      includeProcess: requestedKind === "task",
      snapshot: append ? historySnapshot.value : undefined,
    });
    if (
      disposed
      || sequence !== loadSequence
      || !props.open
      || requestedKind !== normalizedTargetKind.value
      || requestedId !== normalizedTargetId.value
      || requestedNodeId !== normalizedNodeId.value
    ) return;
    emit("response-context", response);
    const envelope = responseEnvelope(response);
    const incomingRows = historyItems(response);
    if (!append) historySnapshot.value = String(envelope.snapshot || "");
    if (append) {
      const existingIds = new Set(rows.value.map((item) => item.id));
      rows.value = [...rows.value, ...incomingRows.filter((item) => !existingIds.has(item.id))];
    } else {
      rows.value = incomingRows;
    }
    const responsePage = Number(envelope.page);
    const responseTotal = Number(envelope.total);
    currentPage.value = Number.isInteger(responsePage) && responsePage > 0
      ? responsePage
      : requestedPage;
    totalRows.value = Number.isFinite(responseTotal) && responseTotal >= 0
      ? responseTotal
      : rows.value.length;
    const inferredHasMore = Number.isFinite(responseTotal)
      ? currentPage.value * HISTORY_PAGE_SIZE < totalRows.value
      : incomingRows.length >= HISTORY_PAGE_SIZE;
    hasMore.value = responseBoolean(envelope.hasMore ?? envelope.has_more, inferredHasMore);
  } catch (reason) {
    if (disposed || sequence !== loadSequence) return;
    const message = reason instanceof Error ? reason.message : "历史记录加载失败";
    if (append) loadMoreError.value = message;
    else {
      resetHistoryResults();
      errorMessage.value = message;
    }
  } finally {
    if (!disposed && sequence === loadSequence) {
      loading.value = false;
      loadingMore.value = false;
    }
  }
}

function loadMoreHistory() {
  void loadHistory({ append: true });
}

watch(
  [() => props.open, normalizedTargetKind, normalizedTargetId, normalizedNodeId, () => props.subjectUserId],
  ([open, kind, targetId, nodeId, subject], [wasOpen, previousKind, previousTargetId, previousNodeId, previousSubject] = []) => {
    if (!open) {
      loadSequence += 1;
      loading.value = false;
      loadingMore.value = false;
      errorMessage.value = "";
      resetHistoryResults();
      if (wasOpen) restoreTriggerFocus();
      return;
    }
    if (!wasOpen) previousFocus = props.triggerElement || document.activeElement;
    if (
      !wasOpen
      || kind !== previousKind
      || targetId !== previousTargetId
      || nodeId !== previousNodeId
      || subject !== previousSubject
    ) {
      loadSequence += 1;
      loading.value = false;
      loadingMore.value = false;
      resetHistoryResults();
    }
    focusCloseButton();
    void loadHistory();
  },
  { immediate: true, flush: "post" },
);

onMounted(() => {
  window.addEventListener("keydown", handleKeydown);
  desktopQuery?.addEventListener("change", updateDesktopHistory);
});

onBeforeUnmount(() => {
  desktopQuery?.removeEventListener("change", updateDesktopHistory);
  disposed = true;
  loadSequence += 1;
  window.removeEventListener("keydown", handleKeydown);
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="task-history-drawer"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="drawerTitleId"
      data-ai-surface="task.history.drawer"
    >
      <div
        class="task-history-drawer__backdrop"
        aria-hidden="true"
        v-backdrop-dismiss="requestClose"
      />
      <aside ref="panelRef" class="task-history-drawer__panel" tabindex="-1" @click.stop>
        <header class="task-history-drawer__header">
          <div class="task-history-drawer__heading">
            <span>历史记录</span>
            <h3 :id="drawerTitleId" :title="drawerTitle">{{ drawerTitle }}</h3>
          </div>
          <button
            ref="closeButtonRef"
            type="button"
            class="task-history-drawer__icon-button"
            aria-label="关闭历史记录"
            title="关闭"
            data-ai-action="task.history.close"
            @click="requestClose"
          >
            <X :size="18" aria-hidden="true" />
          </button>
        </header>

        <div class="task-history-drawer__toolbar">
          <span>历史记录<span v-if="totalRows"> · {{ totalRows }} 条</span></span>
          <button
            type="button"
            :disabled="loading || loadingMore"
            data-ai-action="task.history.refresh"
            @click="loadHistory"
          >
            <LoaderCircle v-if="loading" :size="14" class="task-history-drawer__spin" aria-hidden="true" />
            <RefreshCw v-else :size="14" aria-hidden="true" />
            刷新
          </button>
        </div>

        <div class="task-history-drawer__body" :aria-busy="loading || loadingMore ? 'true' : undefined">
          <div v-if="loading && !rows.length" class="task-history-drawer__state" role="status">
            <LoaderCircle :size="17" class="task-history-drawer__spin" aria-hidden="true" />
            正在加载历史记录
          </div>
          <div v-else-if="errorMessage" class="task-history-drawer__state is-error" role="alert">
            <span>{{ errorMessage }}</span>
            <button type="button" data-ai-action="task.history.retry" @click="loadHistory">
              <RefreshCw :size="14" aria-hidden="true" />
              重试
            </button>
          </div>
          <div v-else-if="!rows.length" class="task-history-drawer__state" role="status">
            <History :size="18" aria-hidden="true" />
            暂无历史记录
          </div>
          <div v-else class="task-history-drawer__list">
            <div v-if="desktopHistory" class="task-history-drawer__table">
              <TaskRecordTable :groups="recordGroups" caption="按阶段分组、时间倒序的历史记录">
                <template #default="{ record: item }">
                  <div class="task-record-heading">
                    <strong :class="taskRecordActionClass(item.action || item.processRecord?.action)">{{ historyTitle(item) }}</strong>
                    <span class="task-record-heading__meta">
                      <span>{{ item.actorName || item.actorUserId || "系统" }}</span><span aria-hidden="true">·</span>
                      <time :datetime="String(item.createdAt || '')">{{ formatRecordTime(item.createdAt) }}</time>
                    </span>
                  </div>
                  <div v-if="historyDetails(item).length" class="task-history-drawer__summary">
                    <p v-for="(line, index) in historyDetails(item)" :key="`${item.id}-summary-${index}`">{{ line }}</p>
                  </div>
                  <TaskRecordContent v-if="item.processRecord" :record="item.processRecord" @preview-change="imagePreviewOpen = $event" />
                </template>
              </TaskRecordTable>
            </div>
            <div v-else class="task-history-drawer__mobile-list">
            <article v-for="item in rows" :key="item.id" class="task-history-drawer__item">
              <div class="task-history-drawer__item-heading">
                <strong>{{ summaryLines(item)[0] || item.actionLabel }}</strong>
                <time :datetime="String(item.createdAt || '')">
                  <Clock3 :size="13" aria-hidden="true" />
                  {{ formatRecordTime(item.createdAt) }}
                </time>
              </div>
              <div v-if="historyDetails(item).length" class="task-history-drawer__summary">
                <p v-for="(line, index) in historyDetails(item)" :key="`${item.id}-summary-${index}`">{{ line }}</p>
              </div>
              <TaskRecordContent v-if="item.processRecord" :record="item.processRecord" @preview-change="imagePreviewOpen = $event" />
              <p class="task-history-drawer__actor">{{ item.actorName || item.actorUserId || "系统" }}</p>
            </article>
            </div>
            <div v-if="loadMoreError" class="task-history-drawer__pagination is-error" role="alert">
              <span>{{ loadMoreError }}</span>
              <button type="button" data-ai-action="task.history.load-more.retry" @click="loadMoreHistory">重试加载</button>
            </div>
            <div v-else-if="hasMore" class="task-history-drawer__pagination">
              <button
                type="button"
                :disabled="loadingMore"
                data-ai-action="task.history.load-more"
                @click="loadMoreHistory"
              >
                <LoaderCircle v-if="loadingMore" :size="14" class="task-history-drawer__spin" aria-hidden="true" />
                {{ loadingMore ? "正在加载" : "加载更多" }}
              </button>
            </div>
            <p v-else-if="totalRows" class="task-history-drawer__end" role="status">已显示全部 {{ totalRows }} 条记录</p>
          </div>
        </div>
      </aside>
    </div>
  </Teleport>
</template>

<style scoped>
.task-history-drawer {
  position: fixed;
  inset: 0;
  z-index: 180;
  display: flex;
  justify-content: flex-end;
}

.task-history-drawer__backdrop {
  position: absolute;
  inset: 0;
  background: rgb(15 23 42 / 30%);
}

.task-history-drawer__panel {
  position: relative;
  display: flex;
  width: 420px;
  max-width: calc(100vw - 32px);
  height: 100%;
  flex-direction: column;
  background: #ffffff;
  box-shadow: -18px 0 42px rgb(15 23 42 / 20%);
  outline: none;
  animation: task-history-drawer-in 220ms cubic-bezier(.16, 1, .3, 1) both;
}

.task-history-drawer__table { display: none; }
.task-history-drawer__mobile-list { display: contents; }

@media (min-width: 769px) {
  .task-history-drawer__panel { --history-drawer-width: 680px; width: var(--history-drawer-width); }
  .task-history-drawer__heading h3 { white-space: normal; overflow-wrap: anywhere; }
  .task-history-drawer__table { display: block; overflow-x: auto; border: 1px solid #e2e8f0; border-radius: 7px; }
  .task-history-drawer__mobile-list { display: none; }
}

.task-history-drawer__header,
.task-history-drawer__toolbar,
.task-history-drawer__item-heading,
.task-history-drawer__state,
.task-history-drawer__toolbar button,
.task-history-drawer__icon-button,
.task-history-drawer__item-heading time,
.task-history-drawer__state button {
  display: flex;
  align-items: center;
}

.task-history-drawer__pagination button {
  display: inline-flex;
  min-height: 32px;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 1px solid #dbe2ea;
  border-radius: 6px;
  background: #ffffff;
  padding: 0 14px;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
}

.task-history-drawer__header {
  min-height: 72px;
  flex: 0 0 auto;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid #f3f4f6;
  padding: 14px 20px;
}

.task-history-drawer__heading {
  min-width: 0;
}

.task-history-drawer__heading > span {
  display: block;
  color: #9ca3af;
  font-size: 12px;
  font-weight: 500;
  line-height: 16px;
}

.task-history-drawer__heading h3 {
  overflow: hidden;
  margin: 4px 0 0;
  color: #111827;
  font-size: 14px;
  font-weight: 600;
  line-height: 20px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-history-drawer__icon-button {
  width: 32px;
  height: 32px;
  flex: 0 0 auto;
  justify-content: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #9ca3af;
}

.task-history-drawer__icon-button:hover {
  background: #f3f4f6;
  color: #374151;
}

.task-history-drawer__toolbar {
  min-height: 52px;
  flex: 0 0 auto;
  justify-content: space-between;
  gap: 12px;
  border-bottom: 1px solid #e5e7eb;
  padding: 9px 20px;
}

.task-history-drawer__toolbar > span {
  color: #64748b;
  font-size: 12px;
  font-weight: 600;
}

.task-history-drawer__toolbar button,
.task-history-drawer__state button {
  min-height: 32px;
  justify-content: center;
  gap: 6px;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background: #ffffff;
  padding: 0 11px;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
}

.task-history-drawer__toolbar button:hover:not(:disabled),
.task-history-drawer__state button:hover:not(:disabled),
.task-history-drawer__pagination button:hover:not(:disabled) {
  border-color: #bfdbfe;
  background: #f8fafc;
  color: #2563eb;
}

.task-history-drawer__pagination button:disabled {
  cursor: progress;
  opacity: .58;
}

.task-history-drawer__toolbar button:disabled {
  cursor: progress;
  opacity: .58;
}

.task-history-drawer__body {
  min-height: 0;
  flex: 1;
  overflow-y: auto;
  background: #f6f7f9;
  padding: 20px;
  scrollbar-color: #cbd5e1 transparent;
  scrollbar-width: thin;
}

.task-history-drawer__state {
  min-height: 144px;
  justify-content: center;
  gap: 8px;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #ffffff;
  padding: 24px;
  color: #9ca3af;
  font-size: 13px;
  text-align: center;
}

.task-history-drawer__state.is-error {
  flex-direction: column;
  border-color: #fecaca;
  background: #fef2f2;
  color: #dc2626;
}

.task-history-drawer__list {
  display: grid;
  gap: 12px;
}

.task-history-drawer__pagination {
  display: flex;
  min-height: 42px;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: #64748b;
  font-size: 12px;
}

.task-history-drawer__pagination.is-error {
  flex-direction: column;
  color: #dc2626;
}

.task-history-drawer__end {
  margin: 0;
  color: #94a3b8;
  font-size: 11px;
  line-height: 20px;
  text-align: center;
}

.task-history-drawer__item {
  min-width: 0;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #ffffff;
  padding: 16px;
  box-shadow: 0 1px 3px rgb(15 23 42 / 5%);
}

.task-history-drawer__item-heading {
  min-width: 0;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.task-history-drawer__item-heading strong {
  min-width: 0;
  color: #111827;
  font-size: 14px;
  font-weight: 600;
  line-height: 20px;
  overflow-wrap: anywhere;
}

.task-history-drawer__item-heading time {
  flex: 0 0 auto;
  gap: 4px;
  color: #9ca3af;
  font-size: 11px;
  line-height: 20px;
  white-space: nowrap;
}

.task-history-drawer__summary {
  display: grid;
  gap: 4px;
  margin-top: 8px;
}

.task-history-drawer__summary p,
.task-history-drawer__actor {
  margin: 0;
  overflow-wrap: anywhere;
}

.task-history-drawer__summary p {
  color: #6b7280;
  font-size: 12px;
  line-height: 20px;
  white-space: pre-wrap;
}

.task-history-drawer__actor {
  margin-top: 9px;
  color: #64748b;
  font-size: 12px;
  line-height: 18px;
}

.task-history-drawer__spin {
  animation: task-history-spin 900ms linear infinite;
}

@keyframes task-history-drawer-in {
  from { transform: translateX(100%); }
  to { transform: translateX(0); }
}

@keyframes task-history-spin {
  to { transform: rotate(360deg); }
}
</style>
