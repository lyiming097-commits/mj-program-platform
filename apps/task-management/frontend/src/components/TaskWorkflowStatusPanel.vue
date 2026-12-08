<script setup>
import { computed, inject, nextTick, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { richTextToPlainText, sanitizeRichHtml } from "@platform-ui";
import { ShieldCheck } from "@lucide/vue";

import TaskProcessActionDialog from "@/components/TaskProcessActionDialog.vue";
import TaskInterventionTargetField from "@/components/TaskInterventionTargetField.vue";
import { formatDateOnly, normalizeTask, taskApi as defaultTaskApi } from "@/taskApi";
import { taskAdministratorApiKey } from "@/taskAdministratorMode";
import { createTaskProcessEditor, taskProcessDraftScopeKey } from "@/taskProcessEditor";
import { taskProcessAnchor } from "@/useTaskProcessAnchor";
import {
  TASK_INTERVENTION_DECISIONS,
  TASK_INTERVENTION_REPLY,
  taskWorkflowActionColor,
  taskWorkflowActionMeta,
  taskWorkflowActionRequiresDialog,
  taskAcceptanceSupported,
  taskDeadlineWorkflowSupported,
  taskCompletionDateDay,
  taskCompletionDelayDays,
  taskAllowedProcessActions,
} from "@/taskWorkflow";

const props = defineProps({
  task: { type: Object, required: true },
  revision: { type: [String, Number], default: "" },
  orgRevision: { type: [String, Number], default: "" },
  disabled: { type: Boolean, default: false },
  suspended: { type: Boolean, default: false },
  actionsTarget: { type: String, default: "" },
  canDirectTerminate: { type: Boolean, default: false },
  canRequestTerminate: { type: Boolean, default: false },
  controllerOnly: { type: Boolean, default: false },
  beforeAction: { type: Function, default: null },
});

const emit = defineEmits([
  "action-open-change",
  "item-updated",
  "record-created",
  "saving-change",
  "waiting-change",
  "dirty-change",
  "toast",
]);

const taskApi = inject(taskAdministratorApiKey, defaultTaskApi);
const draftScope = inject(taskProcessDraftScopeKey, null);
const saving = ref(false);
const waiting = ref(false);
const activeAction = ref("");
const contentHtml = ref("");
const actionError = ref("");
const actionDialogRef = ref(null);
const actionReturnFocus = shallowRef(null);
const actionAnchor = shallowRef(null);
const editor = createTaskProcessEditor(requestClose);
const completionDate = ref("");
const completionDateError = ref("");
const actionNeedsReview = ref(false);
const interventionTargetRef = ref(null);
const interventionTarget = ref({ userId: "", orgRevision: "", ready: false });
const initialInterventionTarget = shallowRef(null);
let disposed = false, generation = 0, actionContext = null, attempt = null, savedDraft = null;

const taskIdValue = () => String(props.task?.taskId ?? props.task?.id ?? "");
const deadlineSupported = computed(() => taskDeadlineWorkflowSupported(props.task));
const hasDeadlineDates = computed(() => deadlineSupported.value || Boolean(props.task.promisedCompletionDate));
const requiredDate = computed(() => props.task.requiredCompletionDate || props.task.estimatedCompletionDate || "");
const extensionRequest = computed(() => props.task.deadlineExtension?.pending || null);
const interventionRequest = computed(() => props.task.leaderIntervention?.pending || null);
const requiresDate = computed(() => ["accepted", "extension_requested"].includes(activeAction.value));
const actionPermissionBlocked = computed(() => Boolean(activeAction.value && !allowsAction(activeAction.value)));
const actionBlocked = computed(() => actionPermissionBlocked.value || actionNeedsReview.value);
const conflictCodes = new Set(["TASK_VERSION_CONFLICT", "REVISION_CONFLICT", "ORG_REVISION_CONFLICT",
  "WORKFLOW_STATE_CHANGED", "WORKFLOW_SUBMISSION_STALE", "ABANDON_REQUEST_CHANGED", "EXTENSION_STALE", "EXTENSION_DEADLINE_CHANGED", "INTERVENTION_STALE", "PROCESS_ACTION_FORBIDDEN"]);

const allAvailableActions = computed(() => (
  taskAllowedProcessActions(props.task)
    .filter((action) => taskWorkflowActionMeta(action)
      && (action !== "accepted" || props.task.independentAcceptanceSupported === true)
      && (!["accepted", "withdrawn", "extension_withdrawn", "extension_requested", "extension_approved", "extension_rejected", "intervention_requested", "intervention_continued", "intervention_abandoned"].includes(action)
        || deadlineSupported.value))
));
const roleAvailableActions = computed(() => allAvailableActions.value.filter((action) => {
  // New services resolve initiator/recipient and department permissions. Do
  // not override that authority with the old source-view management heuristic.
  if (taskAcceptanceSupported(props.task)) return true;
  if (action === "abort_requested") {
    return props.canRequestTerminate && !props.canDirectTerminate;
  }
  if (["aborted_by_creator", "abort_approved", "abort_rejected"].includes(action)) {
    return props.canDirectTerminate;
  }
  return true;
}));
const interventionDecisions = computed(() => TASK_INTERVENTION_DECISIONS.filter(action => roleAvailableActions.value.includes(action)));
const isInterventionReply = computed(() => activeAction.value === TASK_INTERVENTION_REPLY);
const replyChoices = computed(() => isInterventionReply.value ? TASK_INTERVENTION_DECISIONS.map(action => ({
  action, label: taskWorkflowActionMeta(action).submitLabel, tone: taskWorkflowActionColor(action),
  disabled: !interventionDecisions.value.includes(action),
})) : []);
const availableActions = computed(() => [
  ...roleAvailableActions.value.filter(action => action !== "progress" && !TASK_INTERVENTION_DECISIONS.includes(action)),
  ...(interventionDecisions.value.length ? [TASK_INTERVENTION_REPLY] : []),
]);
function allowsAction(action) {
  return action === TASK_INTERVENTION_REPLY ? interventionDecisions.value.length > 0 : roleAvailableActions.value.includes(action);
}
const activeMeta = computed(() => taskWorkflowActionMeta(activeAction.value));
const actionDirty = computed(() => Boolean(activeAction.value) && (
  Boolean(sanitizeRichHtml(contentHtml.value || ""))
  || completionDate.value !== String(actionContext?.initialDate || "")
  || Boolean(interventionTarget.value.userId)
));
const resolvedActionsTarget = computed(() => props.actionsTarget || "body");
const pendingRequest = computed(() => (
  props.task?.pendingAbandonRequest
    ?? props.task?.pendingAbortRequest
    ?? null
));
function responseEnvelope(payload) {
  if (payload?.data && typeof payload.data === "object" && !Array.isArray(payload.data)) {
    return { ...payload, ...payload.data };
  }
  return payload || {};
}

function actionRequestId(action, task = props.task) {
  if (action === TASK_INTERVENTION_REPLY || TASK_INTERVENTION_DECISIONS.includes(action)) {
    return task.leaderIntervention?.pending?.id;
  }
  if (["extension_approved", "extension_rejected", "extension_withdrawn"].includes(action)) {
    return task.deadlineExtension?.pending?.id;
  }
  if (["abort_approved", "abort_rejected"].includes(action)) {
    return task.pendingAbandonRequest?.id || task.pendingAbortRequest?.id;
  }
  if (action === "withdrawn") return task.withdrawal?.id;
  return null;
}

function needsActionDetails(action) {
  // Workspace/pool summaries deliberately omit request metadata. Resolve it
  // before opening a request-bound form (or submitting an immediate withdrawal).
  return actionRequestId(action) !== null && !actionRequestId(action);
}

function openAction(action, trigger = null) {
  const meta = taskWorkflowActionMeta(action);
  if (disposed || !meta || !allowsAction(action) || props.disabled || props.suspended || saving.value || waiting.value || activeAction.value === action) return false;
  const target = trigger || document.activeElement;
  const retry = () => openAction(action, target);
  if (activeAction.value) {
    if (requestClose(() => nextTick(retry))) nextTick(retry);
    return true;
  }
  if (!editor.reserve(props.controllerOnly ? null : retry)) return false;
  const taskId = String(props.task?.taskId ?? props.task?.id ?? "");
  actionAnchor.value = taskProcessAnchor(target);
  actionReturnFocus.value = () => !disposed && taskId === String(props.task?.taskId ?? props.task?.id ?? "")
    && allowsAction(action) ? target : null;
  actionError.value = "";
  contentHtml.value = "";
  if (props.beforeAction || needsActionDetails(action)) {
    void prepareAction(action);
    return true;
  }
  return startAction(action);
}

function startAction(action, task = props.task, envelope = {}) {
  const deadline = task.requiredCompletionDate || task.estimatedCompletionDate || "";
  const initialDate = action === "accepted" ? deadline
    : action === "extension_requested" ? task.promisedCompletionDate || deadline : "";
  completionDate.value = initialDate;
  completionDateError.value = "";
  actionContext = { version: task.version, revision: envelope.revision ?? props.revision,
    orgRevision: envelope.orgRevision ?? props.orgRevision, stage: task.workflowStage, initialDate,
    extensionId: task.deadlineExtension?.pending?.id, interventionId: task.leaderIntervention?.pending?.id,
    abandonId: task.pendingAbandonRequest?.id || task.pendingAbortRequest?.id, submissionId: task.withdrawal?.id };
  actionNeedsReview.value = false;
  attempt = null;
  if (!taskWorkflowActionRequiresDialog(action, props.task)) {
    void submitAction(action).finally(editor.release);
    return true;
  }
  if (draftScope && (actionAnchor.value || action === TASK_INTERVENTION_REPLY)) {
    const fields = draftScope.forCurrentView();
    let requestId;
    if (action === TASK_INTERVENTION_REPLY || TASK_INTERVENTION_DECISIONS.includes(action)) requestId = actionContext.interventionId;
    else if (["extension_approved", "extension_rejected"].includes(action)) requestId = actionContext.extensionId;
    else if (["abort_approved", "abort_rejected"].includes(action)) requestId = actionContext.abandonId;
    const key = JSON.stringify([taskIdValue(), action, requestId]);
    savedDraft = { fields, key };
    const draft = fields.get(key);
    if (draft) {
      contentHtml.value = draft.content;
      completionDate.value = draft.date;
      initialInterventionTarget.value = draft.interventionTarget;
      attempt = draft.attempt;
      actionNeedsReview.value = draft.needsReview || draft.version !== actionContext.version;
      actionError.value = actionNeedsReview.value ? "任务已更新，填写内容已保留，请先重新核对任务" : "";
    }
  }
  interventionTarget.value = { ...initialInterventionTarget.value, ready: false };
  activeAction.value = action;
  return true;
}

async function prepareAction(action) {
  const taskId = String(props.task?.taskId ?? props.task?.id ?? "");
  const stage = props.task.workflowStage;
  const sequence = generation;
  waiting.value = true;
  emit("waiting-change", true);
  try {
    if (props.beforeAction && !await props.beforeAction()) return;
    await nextTick();
    if (disposed || sequence !== generation || taskId !== taskIdValue()) return;
    let task = props.task, envelope = {};
    if (needsActionDetails(action)) {
      envelope = responseEnvelope(await taskApi.getTask(taskId));
      if (disposed || sequence !== generation || taskId !== taskIdValue()) return;
      task = normalizeTask(envelope.item ?? envelope.task ?? {});
      if (task.id !== taskId) throw new Error("任务读取结果格式错误");
      if (Number(task.version) < Number(props.task.version)) {
        throw new Error("任务在读取期间再次更新，请重新选择操作");
      }
      emit("item-updated", { task, response: envelope, fromSnapshot: true });
      await nextTick();
      if (disposed || sequence !== generation || taskId !== taskIdValue()) return;
      if (Number(task.version) < Number(props.task.version) || !actionRequestId(action, task)) {
        throw new Error("任务申请已变化，请重新选择操作");
      }
    }
    if (props.disabled || props.suspended || props.task.workflowStage !== stage || !allowsAction(action)) {
      throw new Error("任务状态或权限已变化，本次操作未执行，请核对后重试");
    }
    startAction(action, task, envelope);
  } catch (reason) {
    if (!disposed && sequence === generation && taskId === taskIdValue()) {
      actionError.value = reason?.message || "准备任务操作失败，请重试";
      emit("toast", { message: actionError.value, tone: "error" });
    }
  } finally {
    if (!disposed && sequence === generation) {
      waiting.value = false;
      if (!activeAction.value && !saving.value) editor.release();
      emit("waiting-change", false);
    }
  }
}

function closeAction() {
  if (saving.value || waiting.value) return;
  if (savedDraft) {
    const { fields, key } = savedDraft;
    if (actionDirty.value || attempt) {
      fields.set(key, { content: contentHtml.value, date: completionDate.value, interventionTarget: interventionTarget.value,
        version: actionContext?.version, needsReview: actionNeedsReview.value, attempt });
    } else fields.delete(key);
  }
  resetActionDraft();
}

function resetActionDraft() {
  activeAction.value = "";
  contentHtml.value = "";
  actionError.value = "";
  completionDate.value = "";
  completionDateError.value = "";
  interventionTarget.value = { userId: "", orgRevision: "", ready: false };
  initialInterventionTarget.value = null;
  savedDraft = null;
  actionContext = null; attempt = null;
  actionNeedsReview.value = false;
  if (!saving.value) editor.release();
}

async function reviewActionContext() {
  if (!activeAction.value || saving.value || waiting.value || props.disabled || props.suspended) return;
  const taskId = taskIdValue(), sequence = generation;
  const currentRequest = () => !disposed && sequence === generation && taskId === taskIdValue();
  waiting.value = true;
  emit("waiting-change", true);
  try {
    const envelope = responseEnvelope(await taskApi.getTask(taskId));
    if (!currentRequest()) return;
    const task = normalizeTask(envelope.item ?? envelope.task ?? {});
    if (task.id !== taskId) throw new Error("任务读取结果格式错误");
    if (Number(task.version) < Number(props.task.version)) {
      actionNeedsReview.value = true;
      actionError.value = "任务在核对期间再次更新，填写内容已保留，请重新核对";
      return;
    }
    emit("item-updated", { task, response: envelope, fromSnapshot: true });
    await nextTick();
    if (!currentRequest()) return;
    if (Number(task.version) < Number(props.task.version)) {
      actionNeedsReview.value = true;
      actionError.value = "任务在核对期间再次更新，填写内容已保留，请重新核对";
      return;
    }
    const action = activeAction.value;
    const requestUnchanged = task.workflowStage === actionContext?.stage
      && (!["abort_approved", "abort_rejected"].includes(action)
        || String(task.pendingAbandonRequest?.id || task.pendingAbortRequest?.id || "") === String(actionContext?.abandonId || ""))
      && (action !== "withdrawn" || String(task.withdrawal?.id || "") === String(actionContext?.submissionId || ""))
      && (!["extension_approved", "extension_rejected", "extension_withdrawn"].includes(action)
        || String(task.deadlineExtension?.pending?.id || "") === String(actionContext?.extensionId || ""))
      && (!(action === TASK_INTERVENTION_REPLY || TASK_INTERVENTION_DECISIONS.includes(action))
        || String(task.leaderIntervention?.pending?.id || "") === String(actionContext?.interventionId || ""));
    if (!requestUnchanged || !allowsAction(action)) {
      actionNeedsReview.value = true;
      actionError.value = "任务阶段、申请或权限已变化，填写内容已保留，请关闭后重新选择操作";
      return;
    }
    actionContext = { ...actionContext, version: task.version,
      revision: envelope.revision ?? props.revision, orgRevision: envelope.orgRevision ?? props.orgRevision,
      extensionId: task.deadlineExtension?.pending?.id,
      interventionId: task.leaderIntervention?.pending?.id };
    attempt = null;
    actionNeedsReview.value = false;
    actionError.value = "已读取最新任务，请核对日期和申请内容后再次提交";
  } catch (reason) {
    if (!currentRequest()) return;
    if (reason?.code === "TASK_NOT_FOUND") {
      forgetDraft();
      resetActionDraft();
      emit("item-updated", { response: { unavailableTaskIds: [taskId] } });
      emit("toast", { message: "任务已不存在或你已无权查看", tone: "error" });
    } else actionError.value = reason?.message || "读取任务失败，填写内容已保留，请重试";
  } finally {
    if (currentRequest()) { waiting.value = false; emit("waiting-change", false); }
  }
}

function updateContent(value) {
  contentHtml.value = value;
  if (!actionNeedsReview.value) actionError.value = "";
}

async function submitAction(action = activeAction.value) {
  if (action === TASK_INTERVENTION_REPLY
    || (isInterventionReply.value && !interventionDecisions.value.includes(action))) return;
  const meta = taskWorkflowActionMeta(action);
  const taskId = String(props.task?.taskId ?? props.task?.id ?? "").trim();
  if (!meta || !taskId || props.disabled || props.suspended || saving.value || (activeAction.value && actionBlocked.value)) return;
  if (!roleAvailableActions.value.includes(action)) {
    actionError.value = "任务状态或权限已变化，请刷新后重试";
    return;
  }

  const opensDialog = taskWorkflowActionRequiresDialog(action, props.task);
  const requestsExtensionOnAcceptance = action === "accepted"
    && taskCompletionDelayDays(completionDate.value, requiredDate.value) > 0;
  // Keep a hidden extension draft for date toggles, but never submit it as a
  // normal acceptance note when the final date does not request an extension.
  const includesContent = opensDialog && (action !== "accepted" || requestsExtensionOnAcceptance);
  const safeHtml = includesContent ? sanitizeRichHtml(contentHtml.value || "") : "";
  // The shared plain-text helper represents images as "[图片]"; an extension
  // explanation needs written content, with images allowed as supporting detail.
  const validationHtml = requestsExtensionOnAcceptance ? safeHtml.replace(/<img\b[^>]*>/gi, "") : safeHtml;
  const hasContent = Boolean(richTextToPlainText(validationHtml).trim());
  if ((meta.contentRequired || requestsExtensionOnAcceptance) && !hasContent) {
    actionError.value = `请填写${requestsExtensionOnAcceptance ? "延期申请" : meta.fieldLabel}的文字内容，图片可作为补充`;
    actionDialogRef.value?.focus?.();
    return;
  }
  if (["accepted", "extension_requested"].includes(action) && taskCompletionDateDay(completionDate.value) === null) {
    completionDateError.value = "请填写有效的预计完成日期";
    actionDialogRef.value?.focusCompletionDate?.();
    return;
  }
  if (["accepted", "extension_requested"].includes(action)) {
    const proposed = taskCompletionDateDay(completionDate.value);
    const start = taskCompletionDateDay(props.task.startDate);
    const required = taskCompletionDateDay(requiredDate.value);
    if (start !== null && proposed < start) completionDateError.value = "预计完成日期不能早于开始日期";
    else if (action === "extension_requested" && required !== null && proposed <= required) {
      completionDateError.value = "延期日期必须晚于要求完成日期";
    }
    if (completionDateError.value) { actionDialogRef.value?.focusCompletionDate?.(); return; }
  }
  if (action === "intervention_requested" && !interventionTarget.value.ready) {
    actionError.value = "请选择介入人员，并等待人员目录加载完成";
    return;
  }
  const sequence = generation;
  const currentRequest = () => !disposed && sequence === generation && taskId === taskIdValue();

  saving.value = true;
  emit("saving-change", true);
  actionError.value = "";
  try {
    const payload = {
      action,
      contentHtml: safeHtml,
      expectedWorkflowStage: actionContext?.stage ?? props.task.workflowStage,
    };
    if (["abort_approved", "abort_rejected"].includes(action)) {
      payload.expectedAbandonRequestId = actionContext?.abandonId || undefined;
    }
    if (action === "accepted") payload.expectedCompletionDate = completionDate.value;
    if (action === "extension_requested") payload.requestedCompletionDate = completionDate.value;
    if (["extension_approved", "extension_rejected", "extension_withdrawn"].includes(action)) payload.expectedExtensionId = actionContext?.extensionId;
    if (action === "withdrawn") payload.expectedSubmissionId = actionContext?.submissionId;
    if (action === "intervention_requested") payload.interventionUserId = interventionTarget.value.userId;
    if (TASK_INTERVENTION_DECISIONS.includes(action)) payload.expectedInterventionId = actionContext?.interventionId;
    const context = {
      revision: actionContext?.revision ?? props.revision,
      orgRevision: action === "intervention_requested" ? interventionTarget.value.orgRevision : actionContext?.orgRevision ?? props.orgRevision,
      version: actionContext?.version ?? props.task.version,
    };
    const fingerprint = JSON.stringify({ taskId, payload, context });
    if (!attempt || attempt.fingerprint !== fingerprint) attempt = { fingerprint, operationId: crypto.randomUUID() };
    const response = await taskApi.createTaskProcessRecord(taskId, { ...payload, operationId: attempt.operationId }, context);
    if (!currentRequest()) return;
    const envelope = responseEnvelope(response);
    const unavailable = Array.isArray(envelope.unavailableTaskIds)
      && envelope.unavailableTaskIds.some(id => String(id) === taskId);
    const updatedTask = unavailable ? null : normalizeTask(envelope.item ?? envelope.task ?? {});
    if (!unavailable && updatedTask.id !== taskId) throw new Error("任务处理结果格式错误");
    forgetDraft();
    resetActionDraft();
    emit("item-updated", unavailable ? { response: envelope } : { task: updatedTask, response: envelope });
    if (!unavailable && envelope.record) emit("record-created", envelope.record);
    const successMessage = (
      action === "completed" && updatedTask?.workflowStage === "completed"
        ? "任务已完成"
        : meta.successLabel || "任务状态已更新"
    );
    emit("toast", { message: successMessage, tone: "success" });
  } catch (reason) {
    if (!currentRequest()) return;
    const conflictEnvelope = responseEnvelope(reason?.data);
    if (reason?.code === "TASK_NOT_FOUND") {
      forgetDraft();
      resetActionDraft();
      emit("item-updated", { response: { ...conflictEnvelope, unavailableTaskIds: [taskId] } });
      emit("toast", { message: "任务已不存在或你已无权查看，请刷新后重新核对", tone: "error" });
      return;
    }
    const conflictTask = normalizeTask(conflictEnvelope.item ?? conflictEnvelope.task ?? {});
    if (conflictTask.id === taskId) emit("item-updated", { task: conflictTask, response: conflictEnvelope });
    if (opensDialog && conflictCodes.has(reason?.code)) actionNeedsReview.value = true;
    if (action === "intervention_requested" && ["ORG_REVISION_CONFLICT", "INVALID_INTERVENTION_USER"].includes(reason?.code)) {
      interventionTargetRef.value?.requireReselection?.();
    }
    const message = reason instanceof Error ? reason.message : "任务处理失败，请重试";
    actionError.value = message;
    if (!opensDialog) emit("toast", { message, tone: "error" });
  } finally {
    if (currentRequest()) {
      saving.value = false;
      if (!activeAction.value) editor.release();
      emit("saving-change", false);
    }
  }
}

watch(() => Boolean(activeMeta.value), (open) => emit("action-open-change", open), { immediate: true });
watch(actionDirty, (dirty) => emit("dirty-change", dirty && !savedDraft), { immediate: true });
watch(taskIdValue, () => {
  ++generation;
  saving.value = false; waiting.value = false;
  emit("saving-change", false); emit("waiting-change", false);
  resetActionDraft();
}, { flush: "sync" });
watch(roleAvailableActions, () => {
  if (activeAction.value && !allowsAction(activeAction.value) && !saving.value) {
    actionError.value = "任务状态或权限已变化，已保留填写内容，请关闭后重新核对任务";
  }
});
// Polling replaces task snapshots without changing their concurrency tokens.
// Watch the scalar tokens separately so an equivalent object is not an edit.
watch([
  () => props.task.version,
  () => props.task.workflowStage,
  () => extensionRequest.value?.id,
  () => interventionRequest.value?.id,
  () => props.task.withdrawal?.id,
  () => pendingRequest.value?.id,
  () => saving.value,
  () => waiting.value,
], ([version, stage, extensionId, interventionId, submissionId, abandonId]) => {
  // A later summary with the same version is not evidence that an application
  // vanished. Only a full metadata object can confirm that change.
  const changed = actionContext && (version !== actionContext.version || stage !== actionContext.stage
    || (props.task.deadlineExtension && extensionId !== actionContext.extensionId)
    || (props.task.leaderIntervention && interventionId !== actionContext.interventionId)
    || (props.task.withdrawal && submissionId !== actionContext.submissionId)
    || (pendingRequest.value && abandonId !== actionContext.abandonId));
  if (changed && activeAction.value && !saving.value && !waiting.value) {
    const alreadyNeedsReview = actionNeedsReview.value;
    actionNeedsReview.value = true;
    if (!alreadyNeedsReview || !actionError.value) {
      actionError.value = "任务已更新，填写内容已保留，请先重新核对任务";
    }
  }
});
watch(completionDate, () => {
  completionDateError.value = "";
  if (!actionNeedsReview.value) actionError.value = "";
});

onBeforeUnmount(() => {
  disposed = true;
  editor.release();
  emit("action-open-change", false);
  emit("saving-change", false);
  emit("waiting-change", false);
  emit("dirty-change", false);
});

function discardDraft() {
  if (saving.value || waiting.value) return false;
  forgetDraft();
  resetActionDraft();
  emit("dirty-change", false);
  return true;
}

function forgetDraft() {
  if (savedDraft) savedDraft.fields.delete(savedDraft.key);
}

function requestClose(resume) {
  if (saving.value || waiting.value || props.suspended) return false;
  if (!activeAction.value) return true;
  return actionDialogRef.value?.requestClose?.(resume) ?? false;
}

defineExpose({ openAction, discardDraft, requestClose });
</script>

<template>
  <div
    class="task-workflow-inline"
    :class="{ 'has-visible-content': !controllerOnly && ((!actionsTarget && availableActions.length) || pendingRequest || hasDeadlineDates || extensionRequest || interventionRequest || (actionError && !activeMeta)) }"
    role="group"
    aria-label="任务状态操作"
    data-ai-surface="task.workflow.status"
  >
    <Teleport v-if="!controllerOnly" :to="resolvedActionsTarget" :disabled="!actionsTarget" defer>
      <div v-if="availableActions.length" class="task-workflow-actions" aria-label="可用任务阶段操作">
        <button
          v-for="action in availableActions"
          :key="action"
          type="button"
          class="task-workflow-action"
          :class="`is-action-${taskWorkflowActionColor(action)}`"
          :disabled="saving || waiting || disabled || Boolean(activeAction && activeAction !== action)"
          :aria-busy="waiting || saving || undefined"
          :aria-haspopup="taskWorkflowActionRequiresDialog(action, task) ? 'dialog' : undefined"
          :data-ai-action="`task.workflow.${action}`"
          :data-task-administrator-action="task.taskAdministratorMode === true ? action : undefined"
          @click="openAction(action, $event.currentTarget)"
        ><ShieldCheck v-if="task.taskAdministratorMode === true" :size="12" aria-label="管理员操作" />{{ taskWorkflowActionMeta(action).label }}</button>
      </div>
    </Teleport>

    <div v-if="!controllerOnly && pendingRequest" class="task-workflow-pending" role="status">
      <strong>终止申请待确认</strong>
      <span>
        {{ pendingRequest.requestedByName || "负责人" }}
        <template v-if="pendingRequest.requestedAt"> · {{ formatDateOnly(pendingRequest.requestedAt) }}</template>
        <template v-if="pendingRequest.reasonText"> · {{ pendingRequest.reasonText }}</template>
      </span>
    </div>

    <dl v-if="!controllerOnly && hasDeadlineDates" class="task-workflow-dates" aria-label="任务完成日期">
      <div><dt>要求完成</dt><dd>{{ requiredDate || "未设置" }}</dd></div>
      <div><dt>负责人预计</dt><dd>{{ task.promisedCompletionDate || "未填写" }}</dd></div>
    </dl>
    <div v-if="!controllerOnly && extensionRequest" class="task-workflow-pending is-extension" role="status">
      <strong>延期申请待发起人审批</strong>
      <span>{{ extensionRequest.requestedByName || "申请人" }} · {{ extensionRequest.requestedCompletionDate || "未填写日期" }}</span>
      <span v-if="extensionRequest.reason">{{ extensionRequest.reason }}</span>
    </div>
    <div v-if="!controllerOnly && interventionRequest" class="task-workflow-pending is-intervention" role="status">
      <strong>等待 {{ interventionRequest.interventionName || "指定人员" }} 介入</strong>
      <span>{{ interventionRequest.requestedByName || "申请人" }}<template v-if="interventionRequest.createdAt"> · {{ formatDateOnly(interventionRequest.createdAt) }}</template></span>
      <span v-if="interventionRequest.reason">{{ interventionRequest.reason }}</span>
    </div>

    <p v-if="!controllerOnly && actionError && !activeMeta" class="task-workflow-message is-error" role="alert">{{ actionError }}</p>

    <TaskProcessActionDialog
      ref="actionDialogRef"
      :open="Boolean(activeMeta)"
      :task="task"
      :title="activeMeta?.label || '处理任务'"
      :field-label="activeMeta?.fieldLabel || '处理说明'"
      :submit-label="activeMeta?.submitLabel || '提交'"
      :show-cancel="activeAction !== 'progress'"
      :submit-choices="replyChoices"
      :administrator-action="task.taskAdministratorMode === true"
      :tone="activeMeta?.tone || 'primary'"
      :model-value="contentHtml"
      :acceptance-only="activeAction === 'accepted'"
      :requires-completion-date="requiresDate"
      :expected-completion-date="completionDate"
      :required-completion-date="requiredDate"
      :completion-date-error="completionDateError"
      :date-introduction="activeAction === 'accepted' ? '' : '填写新的预计完成日期，提交发起人审批'"
      :late-date-hint="activeAction === 'accepted' ? '接收任务的同时提交延期申请，等待发起人审批。' : '审批通过后更新要求完成日期。'"
      :content-required="activeMeta?.contentRequired === true"
      :show-toolbar="activeAction.startsWith('intervention_') && !isInterventionReply"
      :submit-disabled="actionBlocked || disabled"
      :can-review="actionNeedsReview"
      :dirty="actionDirty"
      :preserve-draft="Boolean(savedDraft)"
      :suspended="suspended"
      :return-focus="actionReturnFocus"
      :anchor="actionAnchor"
      :busy="saving || waiting"
      :error="actionPermissionBlocked ? '任务状态、申请或权限已变化，填写内容已保留，请关闭后重新选择可用操作' : actionError"
      @update:model-value="updateContent"
      @update:expected-completion-date="completionDate = $event"
      @cancel="closeAction"
      @submit="submitAction($event)"
      @review="reviewActionContext"
    >
      <template v-if="activeAction === 'intervention_requested'" #before-content>
        <TaskInterventionTargetField ref="interventionTargetRef" :initial-target="initialInterventionTarget" :busy="saving || disabled || suspended"
          @change="interventionTarget = $event" />
      </template>
      <template v-else-if="['extension_approved', 'extension_rejected'].includes(activeAction) && extensionRequest" #before-content>
        <p class="task-workflow-dialog-context">申请预计完成日期：{{ extensionRequest.requestedCompletionDate }}</p>
      </template>
    </TaskProcessActionDialog>
  </div>
</template>

<style scoped>
.task-workflow-inline,
.task-workflow-actions {
  display: flex;
}

.task-workflow-inline {
  min-width: 0;
  flex-direction: column;
  gap: 8px;
}

.task-workflow-inline.has-visible-content { margin-bottom: 12px; }

.task-workflow-actions {
  min-width: 0;
  align-items: center;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
}

.task-workflow-action {
  gap: 4px;
  --task-workflow-action-color: var(--task-action-default);
  display: inline-flex;
  height: 36px;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--task-workflow-action-color);
  border-radius: 6px;
  background: var(--task-workflow-action-color);
  padding: 0 12px;
  color: #ffffff;
  font-size: 12px;
  font-weight: 600;
  line-height: 18px;
  transition: border-color 150ms ease, background-color 150ms ease, color 150ms ease;
  white-space: nowrap;
}

.task-workflow-action.is-action-completion { --task-workflow-action-color: var(--task-action-completion); }
.task-workflow-action.is-action-positive { --task-workflow-action-color: var(--task-action-positive); }
.task-workflow-action.is-action-transfer { --task-workflow-action-color: var(--task-action-transfer); }
.task-workflow-action.is-action-extension { --task-workflow-action-color: var(--task-action-extension); }
.task-workflow-action.is-action-danger { --task-workflow-action-color: var(--task-action-danger); }
.task-workflow-action.is-action-intervention { --task-workflow-action-color: var(--task-action-intervention); }
.task-workflow-action:hover:not(:disabled) { background: color-mix(in srgb, var(--task-workflow-action-color) 88%, #000); }
.task-workflow-action:focus-visible { outline: 2px solid var(--task-workflow-action-color); outline-offset: 2px; }
.task-workflow-action:disabled { cursor: not-allowed; opacity: .48; }

.task-workflow-message {
  margin: 0;
  border: 1px solid;
  border-radius: 6px;
  padding: 8px 12px;
  font-size: 12px;
  line-height: 18px;
  text-align: center;
}

.task-workflow-message.is-error { border-color: #fee2e2; background: #fef2f2; color: #dc2626; }

.task-workflow-pending {
  display: grid;
  gap: 2px;
  border: 1px solid #fee2e2;
  border-radius: 6px;
  background: #fef2f2;
  padding: 9px 12px;
  color: #b91c1c;
  font-size: 12px;
  line-height: 18px;
}

.task-workflow-pending strong { font-weight: 600; }
.task-workflow-pending span { color: #dc2626; overflow-wrap: anywhere; }
.task-workflow-dates { display: flex; flex-wrap: wrap; gap: 12px 24px; margin: 0; font-size: 12px; }
.task-workflow-dates > div { display: flex; align-items: baseline; gap: 8px; }
.task-workflow-dates dt { color: var(--task-muted); }
.task-workflow-dates dd { margin: 0; color: var(--task-body); font-variant-numeric: tabular-nums; }
.task-workflow-pending.is-extension { border-color: var(--task-border); background: var(--task-surface-soft); color: var(--task-body); }
.task-workflow-pending.is-intervention { border-color: var(--task-primary-soft); background: var(--task-primary-soft); color: var(--task-primary); }
.task-workflow-pending.is-extension span,.task-workflow-pending.is-intervention span { color: inherit; }
.task-workflow-dialog-context { margin: 0 0 16px; color: var(--task-body); font-size: 13px; }
</style>
