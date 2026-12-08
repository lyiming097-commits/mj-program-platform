<script setup>
import { computed, onBeforeUnmount, ref, shallowRef, useId, watch } from "vue";
import MindMapNode from "./MindMapNode.vue";
import TaskReminderResponseDialog from "./TaskReminderResponseDialog.vue";
import { taskApi, normalizeTask } from "@/taskApi";
import { TREE_LAYOUT } from "@/treeLayout";
import { isTaskWorkflowColorEnabled } from "@/taskTreeWorkflowFilter";
import { createTaskProcessEditor } from "@/taskProcessEditor";
import { taskProcessAnchor } from "@/useTaskProcessAnchor";
import { createTaskReadCoordinator } from "@/taskReadCoordinator";

const props = defineProps({ enabled: Boolean, ownerUserId: String, storageKey: String, responseScopeKey: String, readOnly: Boolean, suspended: Boolean,
  compactCards: Boolean, managedRefresh: Boolean,
  search: String, revision: [String, Number], today: String, workflowFilterStates: Array,
  showTaskWorkflowState: Boolean, showTaskAssignee: Boolean, showTaskEstimatedCompletionDate: Boolean,
  showTaskPlanningHorizon: { type: Boolean, default: true }, showTaskSource: { type: Boolean, default: true },
  showHeading: { type: Boolean, default: true }, headless: Boolean, autoPage: Boolean, dailyBoard: Boolean, fallbackFocus: Object,
  additionalItems: { type: Array, default: () => [] } });
const emit = defineEmits(["detail", "count", "dirty-change", "saving-change", "responded", "state"]);
const titleId = `task-reminders-${useId()}`;
function responseEnvelope(payload) { return payload?.data && typeof payload.data === "object" ? { ...payload, ...payload.data } : payload || {}; }
const records = ref([]), loading = ref(false), saving = ref(false), error = ref("");
const loaded = ref(false);
const handledAdditional = ref(new Set());
const allRecords = computed(() => [...records.value, ...props.additionalItems
  .filter(item => !handledAdditional.value.has(item.id)).map(item => ({ ...item, task: normalizeTask(item.task) }))]);
const board = ref(null);
const initialLoading = computed(() => loading.value && !loaded.value);
const nextCursor = ref(null), now = ref(Date.now());
const responsesSupported = ref(false), responseEditor = ref(null), responseTarget = ref(null);
const section = ref(null);
const responseMode = ref("progress"), responseError = ref(""), responseDirty = ref(false), returnFocus = ref(null);
const responseStale = ref(false);
const responseAnchor = shallowRef(null);
const editor = createTaskProcessEditor(resume => responseEditor.value?.requestClose(resume) ?? false);
// The daily list changes at midnight. An open editor still belongs to the same
// user/session and original reminder, including a submission already in flight.
const responseScope = computed(() => props.responseScopeKey || props.storageKey);
let responseAttempt = null;
let generation = 0, contextGeneration = 0, disposed = false, refreshTimer, clockOffset = 0;
const reads = createTaskReadCoordinator();
const items = computed(() => allRecords.value.filter((item) => !item.dismissedAt && (!item.expiresAt || Date.parse(item.expiresAt) > now.value))
  .map((item) => {
    if (props.headless) return { ...item, canRespond: canRespond(item), canDismiss: canDismiss(item) };
    const assignee = item.task.assignees?.[0];
    const owner = item.task.assigneeDepartmentName || assignee?.userName || assignee?.name
      || item.task.assigneeUserName || item.task.assigneeUserId || "";
    const id = `task-reminder:${item.id}`;
    return { ...item, canRespond: canRespond(item), canDismiss: canDismiss(item),
      layout: { id, x: 0, y: 0, width: TREE_LAYOUT.taskWidth, height: TREE_LAYOUT.nodeHeight,
      isRoot: false, childCount: 0, expanded: false, source: { ...item.task,
        id, sourceId: id, entityId: item.task.id, taskId: item.task.id, kind: "task", title: item.task.content,
        source: item.source,
        owner: owner || "待分配", person: owner,
        ownerType: item.task.assigneeDepartmentId ? "department" : owner ? "employee" : "",
        isReference: true, canMove: false, personalWorkReadOnly: props.readOnly,
        cardActionsSuppressed: true, availableProcessActions: [] } } };
  }));
watch(() => `${items.value.length}${nextCursor.value ? '+' : ''}`, (count) => emit("count", count), { immediate: true });
watch([items, initialLoading, error, board], () => emit("state", { items: items.value, dailyBoard: board.value,
  initialLoading: initialLoading.value, error: error.value }), { immediate: true });
async function load(more = false, { fresh = false } = {}) {
  if (!props.enabled || disposed || saving.value || props.suspended) return;
  const read = ++generation;
  const owner = props.ownerUserId;
  const options = { search: props.search?.trim() || undefined,
    presentation: props.headless ? "dashboard" : undefined };
  const readPage = before => {
    const query = { ...options, before, dailyBoard: props.dailyBoard && !before ? props.today : undefined };
    const key = JSON.stringify([props.storageKey, owner, query]);
    return reads.run(key, () => taskApi.getTaskReminders(owner, query), { fresh });
  };
  loading.value = true;
  try {
    const { reminders } = responseEnvelope(await readPage(more ? nextCursor.value : undefined));
    if (read !== generation || disposed) return;
    if (!reminders || !Array.isArray(reminders.items)) throw new Error("提醒返回格式错误，请重试");
    const serverTime = Date.parse(reminders.serverNow);
    if (Number.isFinite(serverTime)) clockOffset = serverTime - Date.now();
    now.value = Date.now() + clockOffset;
    let fresh = reminders.items.map((item) => ({ ...item, task: normalizeTask(item.task) }));
    const freshBoard = reminders.dailyBoard;
    if (props.dailyBoard && freshBoard && (!Array.isArray(freshBoard.items) || typeof freshBoard.date !== "string")) {
      throw new Error("交办提醒留存返回格式错误，请重试");
    }
    let cursor = reminders.nextCursor;
    // Daily collaboration needs both directions even when an earlier page is
    // entirely self-assigned. Read remaining pages without replacing the last
    // complete result, so periodic refresh cannot make older cards blink.
    // Identity/date changes cancel the chain; the drawer keeps explicit paging.
    const cursors = new Set();
    while (props.autoPage && cursor) {
      const before = cursor;
      if (cursors.has(before)) throw new Error("提醒分页异常，请重新读取");
      cursors.add(before);
      const { reminders: page } = responseEnvelope(await readPage(before));
      if (read !== generation || disposed) return;
      if (!page || !Array.isArray(page.items)) throw new Error("提醒返回格式错误，请重试");
      fresh = [...new Map([...fresh, ...page.items.map(item => ({ ...item, task: normalizeTask(item.task) }))]
        .map(row => [row.id, row])).values()];
      cursor = page.nextCursor;
    }
    records.value = more ? [...new Map([...records.value, ...fresh].map(row => [row.id, row])).values()] : fresh;
    responsesSupported.value = reminders.capabilities?.responses === true;
    nextCursor.value = cursor;
    loaded.value = true;
    if (props.dailyBoard && !more) board.value = freshBoard ? { ...freshBoard,
      items: freshBoard.items.map(entry => ({ ...entry, task: normalizeTask(entry.task) })) } : undefined;
    error.value = props.dailyBoard && !freshBoard ? "当天留存待服务更新后启用" : "";
  } catch (reason) {
    if (read === generation && !disposed) {
      error.value = reason?.message || "任务提醒读取失败";
      if ([401, 403, 404].includes(reason?.status)) {
        records.value = []; board.value = null; nextCursor.value = null;
        responsesSupported.value = false; loaded.value = false;
      }
    }
  } finally { if (read === generation && !disposed) loading.value = false; }
}
async function dismiss(item) {
  if (!props.enabled || saving.value || props.suspended || responseTarget.value || !canDismiss(item)) return;
  const key = responseScope.value, owner = props.ownerUserId, context = contextGeneration;
  generation++; loading.value = false; saving.value = true;
  reads.clear();
  try {
    await taskApi.changeTaskReminder({ action: "dismiss", id: item.id });
    if (disposed || context !== contextGeneration || key !== responseScope.value || owner !== props.ownerUserId) return;
    const stamp = new Date(Date.now() + clockOffset).toISOString();
    records.value = records.value.map((row) => row.id === item.id ? { ...row, dismissedAt: stamp } : row);
    error.value = "";
    emit("responded", { taskId: item.task.id });
  } catch (reason) {
    if (!disposed && context === contextGeneration && key === responseScope.value && owner === props.ownerUserId) {
      invalidateRejectedReminder(item, reason);
      error.value = reason?.message || "提醒标记失败，请重试";
    }
  } finally { if (!disposed && context === contextGeneration && key === responseScope.value && owner === props.ownerUserId) saving.value = false; }
}
function isScheduled(item) { return ["deadline", "progress"].includes(item.kind); }
function canRespond(item) { return responsesSupported.value && item.canRespond === true && !props.readOnly; }
function canDismiss(item) {
  if ((item.requiresConfirmation || item.kind === "required") && !item.confirmedAt) return false;
  return !props.readOnly && (!isScheduled(item) || (responsesSupported.value && item.canDismiss === true));
}
const responseBlocked = computed(() => Boolean(responseTarget.value && (responseStale.value || !props.enabled || props.readOnly
  || !responsesSupported.value || !allRecords.value.some(item => item.id === responseTarget.value.id && canRespond(item) && !item.dismissedAt))));
function invalidateRejectedReminder(item, reason) {
  const status = Number(reason?.status);
  if (![401, 403, 404].includes(status)) return;
  generation++; loading.value = false;
  if (status === 401) {
    records.value = []; board.value = null; nextCursor.value = null;
    responsesSupported.value = false; loaded.value = false;
  } else {
    // A mutation can lose access to just one reminder or task. Preserve the
    // other cards until a fresh authorized read confirms the complete list.
    records.value = records.value.filter(row => String(row.id) !== String(item.id));
    if (board.value) board.value = { ...board.value,
      items: board.value.items.filter(entry => String(entry.task.id) !== String(item.task.id)) };
  }
  // Keep responseTarget and its draft; its missing record blocks submission.
  // The deferred read runs after the mutation's finally clears saving.
  scheduleLoad();
}
function openResponse(item, response, trigger) {
  if (disposed || !canRespond(item) || saving.value || props.suspended || responseTarget.value) return;
  if (!editor.reserve(() => openResponse(item, response, trigger))) return;
  returnFocus.value = trigger;
  responseAnchor.value = taskProcessAnchor(trigger);
  responseTarget.value = item; responseMode.value = response; responseError.value = ""; responseStale.value = false;
  responseAttempt = null;
}
function closeResponse() {
  if (saving.value) return;
  responseTarget.value = null; responseError.value = ""; responseAttempt = null; responseDirty.value = false; responseStale.value = false;
  editor.release();
}
async function respond({ response, content }) {
  const item = responseTarget.value;
  if (!item || responseBlocked.value || saving.value || props.suspended) return;
  const key = responseScope.value, owner = props.ownerUserId, context = contextGeneration;
  const fingerprint = JSON.stringify([item.id, response, content]);
  if (!responseAttempt || responseAttempt.fingerprint !== fingerprint) {
    responseAttempt = { fingerprint, requestId: crypto.randomUUID() };
  }
  generation++; loading.value = false; saving.value = true; responseError.value = "";
  reads.clear();
  try {
    let result;
    if (item.reminderContext?.kind === "department") {
      const paragraph = document.createElement("p");
      paragraph.textContent = String(content || "").trim();
      result = responseEnvelope(await taskApi.createTaskProcessRecord(item.task.id, {
        action: "progress", contentHtml: paragraph.textContent ? `<p>${paragraph.innerHTML.replace(/\n/g, "<br>")}</p>` : "",
        expectedWorkflowStage: item.task.workflowStage, reminderContext: item.reminderContext,
      }, item.writeContext));
    } else {
      result = responseEnvelope(await taskApi.changeTaskReminder({ action: "respond", id: item.id,
        response, content, requestId: responseAttempt.requestId }));
    }
    if (disposed || context !== contextGeneration || key !== responseScope.value || owner !== props.ownerUserId || responseTarget.value?.id !== item.id) return;
    const stamp = new Date(Date.now() + clockOffset).toISOString();
    records.value = records.value.map(row => row.id === item.id ? { ...row, dismissedAt: stamp } : row);
    if (item.reminderContext) handledAdditional.value = new Set([...handledAdditional.value, item.id]);
    saving.value = false;
    responseEditor.value?.clearDraft();
    closeResponse();
    emit("responded", { taskId: item.task.id, ...result });
  } catch (reason) {
    if (!disposed && context === contextGeneration && key === responseScope.value && owner === props.ownerUserId && responseTarget.value?.id === item.id) {
      invalidateRejectedReminder(item, reason);
      responseError.value = reason?.message || "回应保存失败，请重试";
      if (item.reminderContext && [401, 403, 404, 409].includes(Number(reason?.status))) {
        // A version conflict is not a completed reminder. Keep the row and
        // draft, block only this stale editor, and reload the current event.
        responseStale.value = true;
        emit("responded", { taskId: item.task.id, refreshOnly: true });
      }
    }
  } finally {
    if (!disposed && context === contextGeneration && key === responseScope.value && owner === props.ownerUserId) saving.value = false;
  }
}
watch(responseDirty, value => emit("dirty-change", value), { immediate: true });
watch(saving, value => emit("saving-change", value), { immediate: true });
function scheduleLoad() {
  window.clearTimeout(refreshTimer);
  refreshTimer = window.setTimeout(() => void load(false, { fresh: true }), 250);
}
watch(() => [props.storageKey, props.ownerUserId, props.enabled, responseScope.value], (next, previous = []) => {
  const sameResponseContext = next[2] && previous[2] && next[1] === previous[1] && next[3] === previous[3];
  generation++;
  reads.clear();
  if (!sameResponseContext) contextGeneration++;
    records.value = []; nextCursor.value = null; board.value = null;
    handledAdditional.value = new Set();
  loaded.value = false;
  loading.value = false; error.value = ""; responsesSupported.value = false;
  if (!sameResponseContext) { saving.value = false; closeResponse(); }
  void load();
}, { immediate: true });
watch(() => props.search, () => { generation++; loading.value = false; loaded.value = false; scheduleLoad(); });
watch(() => props.revision, scheduleLoad);
watch(() => props.suspended, suspended => { if (!suspended && !props.managedRefresh) scheduleLoad(); });
const timer = window.setInterval(() => {
  now.value = Date.now() + clockOffset;
  if (!props.managedRefresh && !document.hidden && !loading.value && !saving.value) void load();
}, 30_000);
function onVisibility() { if (!props.managedRefresh && !document.hidden) { now.value = Date.now() + clockOffset; void load(); } }
document.addEventListener("visibilitychange", onVisibility);
onBeforeUnmount(() => { disposed = true; generation++; emit("dirty-change", false); emit("saving-change", false); window.clearTimeout(refreshTimer); window.clearInterval(timer);
  reads.clear();
  editor.release();
  document.removeEventListener("visibilitychange", onVisibility); });
function dateTime(value) {
  const date = value ? new Date(value) : null;
  if (!date || !Number.isFinite(date.getTime())) return "";
  return new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).format(date);
}
defineExpose({ discardDraft: () => responseEditor.value?.discard() ?? true,
  requestClose: () => responseEditor.value?.requestClose() ?? true,
  reload: (options = {}) => load(false, options),
  act: ({ id, action }, target) => {
    const item = items.value.find(row => String(row.id) === String(id));
    if (!item) return;
    if (action === "dismiss") void dismiss(item);
    else if (["on_time", "progress"].includes(action)) openResponse(item, action, target);
  },
});
</script>

<template>
  <section ref="section" tabindex="-1" class="task-reminders" :class="{ 'task-reminders-controller': headless }" :aria-labelledby="showHeading && !headless ? titleId : undefined" :aria-label="showHeading && !headless ? undefined : '任务提醒'" data-ai-surface="task.reminders" :aria-busy="loading || saving">
    <template v-if="!headless">
    <h3 v-if="showHeading" :id="titleId" class="task-pool-group-title"><span>任务提醒</span><span v-if="enabled" class="task-pool-group-count">{{ items.length }}{{ nextCursor ? '+' : '' }}</span></h3>
    <p v-if="!enabled" class="task-reminder-note" role="status">任务提醒待服务更新后启用</p>
    <template v-else>
      <p v-if="error" class="task-reminder-error" role="alert">{{ error }} <button type="button" :disabled="saving || loading" @click="load()">重新读取</button></p>
      <p v-if="initialLoading && !items.length && !error" class="task-reminder-note" role="status">正在读取提醒…</p>
      <p v-else-if="!items.length && !error" :class="showHeading ? 'sr-only' : 'task-reminder-note'" role="status">{{ search?.trim() ? '没有匹配的提醒' : '暂无任务提醒' }}</p>
      <ul v-if="items.length" class="task-reminder-list" aria-label="任务提醒列表">
        <li v-for="item in items" :key="item.id" :data-reminder-id="item.id">
          <div v-if="item.reason" class="task-reminder-summary"><span class="task-reminder-reason">{{ item.reason }}</span></div>
          <MindMapNode :layout-node="item.layout" flow-layout variant="pool" :compact-card="compactCards" :context-menu-enabled="false" suppress-rename
            :drag-enabled="false" :today="today" :workflow-color-muted="!isTaskWorkflowColorEnabled(item.layout.source, workflowFilterStates, today)"
            :show-task-workflow-state="showTaskWorkflowState" :show-task-assignee="showTaskAssignee"
            :show-task-planning-horizon="showTaskPlanningHorizon" :show-task-source="showTaskSource"
            :show-task-estimated-completion-date="showTaskEstimatedCompletionDate"
            @select="emit('detail', item.task)" />
          <div class="task-reminder-meta"><time :datetime="item.createdAt">{{ dateTime(item.createdAt) }}</time></div>
          <div v-if="!readOnly" class="task-reminder-actions">
            <template v-if="canRespond(item)">
              <button type="button" :disabled="saving" @click="openResponse(item, 'progress', $event.currentTarget)">确认进度</button>
            </template>
            <button v-else-if="canDismiss(item)" type="button" :disabled="saving" @click="dismiss(item)">{{ isScheduled(item) ? '移出提醒' : '处理完毕' }}</button>
          </div>
        </li>
      </ul>
      <button v-if="nextCursor" type="button" class="task-reminder-more" :disabled="loading || saving" @click="load(true)">加载更多提醒</button>
    </template>
    </template>
    <TaskReminderResponseDialog ref="responseEditor" :open="Boolean(responseTarget)" :item="responseTarget"
      :anchor="responseAnchor"
      :response="responseMode" :busy="saving" :blocked="responseBlocked || suspended" :return-focus="returnFocus" :fallback-focus="fallbackFocus || section"
      :error="responseBlocked ? '该提醒已变化或无法回应，请关闭后重新读取。' : responseError"
      @cancel="closeResponse" @submit="respond" @dirty-change="responseDirty = $event" />
  </section>
</template>

<style scoped>
.task-reminders { --reminder-gap: var(--pool-group-gap, 6px); }
.task-reminders-controller { position: absolute; width: 0; height: 0; overflow: hidden; }
.task-reminder-summary, .task-reminder-meta, .task-reminder-actions { display: flex; align-items: center; gap: var(--reminder-gap); }
.task-reminders button { padding: 3px 6px; border: 0; border-radius: 4px; background: transparent; color: var(--mvp-accent, #2563eb); font: inherit; font-size: 12px; cursor: pointer; }
.task-reminders button:hover:not(:disabled) { background: var(--mvp-accent-soft, #eff6ff); }
.task-reminders button:disabled { opacity: .45; cursor: default; }
.task-reminder-note, .task-reminder-meta { margin: 4px 0; font-size: 12px; color: var(--mvp-muted); line-height: 1.5; }
.task-reminder-error { font-size: 12px; color: var(--mvp-danger, #dc2626); }
.task-reminder-list { display: grid; gap: var(--reminder-gap); margin: var(--reminder-gap) 0 0; padding: 0; list-style: none; }
.task-reminder-list li { min-width: 0; }
.task-reminder-summary { margin-bottom: 4px; font-size: 12px; }
.task-reminder-reason { flex: 1; color: var(--mvp-ink); overflow-wrap: anywhere; }
.task-reminder-meta { justify-content: flex-end; align-items: baseline; }
.task-reminder-meta time { flex: none; font-variant-numeric: tabular-nums; }
.task-reminder-actions { justify-content: flex-end; }
.task-reminder-more { width: 100%; }
</style>
