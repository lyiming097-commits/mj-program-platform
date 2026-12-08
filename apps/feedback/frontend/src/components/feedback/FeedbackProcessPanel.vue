<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import {
  Archive,
  ArrowRightLeft,
  CheckCircle2,
  ClipboardCheck,
  ClipboardList,
  CornerDownLeft,
  LoaderCircle,
  MessageSquarePlus,
  RotateCcw,
  ShieldX,
  ThumbsDown,
  ThumbsUp,
  UserRound,
  UsersRound,
} from "@lucide/vue";
import { PlatformImagePreviewDialog } from "@platform-ui";

import { apiGet, apiPost } from "@/api";
import FeedbackProcessActionDialog from "@/components/feedback/FeedbackProcessActionDialog.vue";
import FeedbackTransferDialog from "@/components/feedback/FeedbackTransferDialog.vue";
import FeedbackInterventionTargetField from "@/components/feedback/FeedbackInterventionTargetField.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import {
  FEEDBACK_ABORTED_STATE,
  formatDateTime,
  completionDateDay,
  normalizeFeedbackItem,
  normalizeFeedbackProcessRecord,
  richTextToPlainText,
  sanitizeRichHtml,
} from "@/lib/feedback";
import { useRichTextImagePreview } from "@/lib/rich-text-image-preview";

const props = defineProps({
  item: { type: Object, required: true },
  disabled: { type: Boolean, default: false },
  editing: { type: Boolean, default: false },
  suspended: { type: Boolean, default: false },
});

const emit = defineEmits(["action-open-change", "dirty-change", "item-updated", "saving-change"]);

const PAGE_SIZE = 20;
const ACTION_META = {
  intervention_requested: { label: "领导介入", fieldLabel: "介入说明", submitLabel: "发起介入", tone: "secondary", icon: UsersRound },
  intervention_continued: { label: "支持继续", fieldLabel: "评价", submitLabel: "支持继续", tone: "primary", icon: ThumbsUp },
  intervention_abandoned: { label: "支持放弃", fieldLabel: "评价", submitLabel: "支持放弃", tone: "danger", icon: ThumbsDown },
  transferred: { label: "转交", tone: "secondary", icon: ArrowRightLeft, transfer: true },
  accepted: { label: "接受任务", tone: "primary", icon: ClipboardCheck, immediate: true },
  progress: { label: "登记处理", fieldLabel: "处理进展", submitLabel: "保存记录", tone: "secondary", icon: MessageSquarePlus },
  completed: { label: "提交办结", fieldLabel: "办结说明", submitLabel: "提交办结", quickInputs: ["已完成"], tone: "primary", icon: CheckCircle2 },
  returned: { label: "退回处理", fieldLabel: "退回原因", submitLabel: "确认退回", tone: "secondary", icon: CornerDownLeft },
  archived: { label: "确认归档", fieldLabel: "确认说明", submitLabel: "确认归档", quickInputs: ["已确认"], tone: "primary", icon: Archive },
  abort_requested: { label: "申请终止放弃", fieldLabel: "申请原因", submitLabel: "提交申请", tone: "danger", icon: ShieldX },
  abort_approved: { label: "同意终止", fieldLabel: "确认意见", submitLabel: "同意终止", tone: "danger", icon: ThumbsUp },
  abort_rejected: { label: "拒绝终止", fieldLabel: "拒绝原因", submitLabel: "拒绝终止", tone: "secondary", icon: ThumbsDown },
  aborted_by_creator: { label: "终止放弃", fieldLabel: "终止原因", submitLabel: "确认终止", tone: "danger", icon: ShieldX },
};

const records = ref([]);
const loading = ref(false);
const loadingMore = ref(false);
const saving = ref(false);
const errorMessage = ref("");
const actionError = ref("");
const successMessage = ref("");
const activeAction = ref("");
const contentHtml = ref("");
const estimatedCompletionDate = ref("");
const acceptExpectedCompletionDate = ref("");
const contentError = ref("");
const transferDirty = ref(false);
const interventionTargetRef = ref(null);
const interventionTarget = ref({ userId: "", orgRevision: "", ready: false });
const discardInterventionOpen = ref(false);
const page = ref(1);
const totalPages = ref(1);
const total = ref(0);
const editorRef = ref(null);
let loadSequence = 0;
let disposed = false;

const {
  richTextRootRef: processContentRootRef,
  previewSource,
  handleImageClick,
  handleImageKeydown,
  closePreview,
} = useRichTextImagePreview();

const availableActions = computed(() => (
  props.disabled
    ? []
    : (Array.isArray(props.item?.availableProcessActions) ? props.item.availableProcessActions : [])
      .filter((action) => ACTION_META[action])
));
const workflowActions = computed(() => {
  const actions = availableActions.value.filter((action) => action !== "progress");
  return actions.includes("transferred")
    ? ["transferred", ...actions.filter((action) => action !== "transferred")]
    : actions;
});
const canRegisterProcess = computed(() => (
  !props.disabled
  && availableActions.value.includes("progress")
  && !["aborted", "archived"].includes(props.item?.workflowState || props.item?.workflowStage)
));
const activeMeta = computed(() => ACTION_META[activeAction.value] || null);
const dirty = computed(() => Boolean(
  activeAction.value
  && (
    activeAction.value === "transferred"
      ? transferDirty.value
      : (activeAction.value === "accepted" && estimatedCompletionDate.value) || sanitizeRichHtml(contentHtml.value) || (activeAction.value === "intervention_requested" && interventionTarget.value.userId)
  )
));
const canLoadMore = computed(() => page.value < totalPages.value);
const recordGroups = computed(() => records.value.reduce((groups, record) => {
  const stage = ["abort_requested", "intervention_abandoned"].includes(record.action)
    ? { value: "pending_abort", label: "放弃待确认" }
    : { value: record.toStage || record.fromStage || "unknown", label: record.toStageLabel || record.fromStageLabel || "-" };
  const previousGroup = groups.at(-1);
  if (previousGroup?.stage.value === stage.value) {
    previousGroup.records.push(record);
  } else {
    groups.push({
      key: `${stage.value}-${record.id}`,
      stage,
      records: [record],
    });
  }
  return groups;
}, []));
const processEntries = computed(() => records.value.map((record) => {
  // Records are newest first, so the resulting stage precedes its operation.
  // Abort confirmation is a workflow state layered over the stored stage.
  const changesStage = ["created", "abort_requested", "abort_rejected", "intervention_abandoned"].includes(record.action)
    || (record.fromStage && record.toStage && record.fromStage !== record.toStage);
  const stage = ["abort_requested", "intervention_abandoned"].includes(record.action)
    ? { value: "pending_abort", label: "放弃待确认" }
    : { value: record.toStage || record.fromStage, label: record.toStageLabel || record.fromStageLabel };
  return {
    record,
    stage: changesStage && stage.value ? stage : null,
    hasContent: Boolean(record.contentHtml || record.targetUserId),
  };
}));

function actionButtonClass(action) {
  const tone = ACTION_META[action]?.tone;
  if (tone === "danger") return "border-red-200 bg-white text-red-600 hover:bg-red-50";
  if (tone === "primary") return "border-blue-600 bg-blue-600 text-white shadow-sm hover:border-blue-700 hover:bg-blue-700";
  return "border-slate-200 bg-white text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700";
}

function recordActionClass(action) {
  if (action === "progress") return "text-gray-500";
  if (["abort_requested", "abort_approved", "aborted_by_creator"].includes(action)) return "text-red-600";
  if (action === "abort_rejected") return "text-amber-600";
  if (["completed", "archived"].includes(action)) return "text-emerald-600";
  return "text-blue-600";
}

function stageBadgeClass(stage) {
  if (stage === "aborted") return "border-red-200 bg-red-50 text-red-700";
  if (stage === "pending_abort") return "border-amber-200 bg-amber-50 text-amber-700";
  if (["completed", "archived"].includes(stage)) return "border-emerald-200 bg-emerald-50 text-emerald-700";
  if (stage === "processing") return "border-blue-200 bg-blue-50 text-blue-700";
  return "border-slate-200 bg-white text-slate-600";
}

async function loadRecords({ append = false } = {}) {
  if (!props.item?.id) return;
  const sequence = ++loadSequence;
  if (append) loadingMore.value = true;
  else loading.value = true;
  errorMessage.value = "";
  const requestedPage = append ? page.value + 1 : 1;
  try {
    const data = await apiGet(`/api/feedback/items/${props.item.id}/process-records`, {
      page: requestedPage,
      pageSize: PAGE_SIZE,
    });
    if (disposed || sequence !== loadSequence) return;
    const nextRows = (Array.isArray(data?.items) ? data.items : [])
      .map(normalizeFeedbackProcessRecord)
      .filter((record) => record.id);
    records.value = append ? [...records.value, ...nextRows] : nextRows;
    page.value = Number(data?.page || requestedPage);
    totalPages.value = Math.max(1, Number(data?.totalPages || 1));
    total.value = Math.max(0, Number(data?.total || records.value.length));
  } catch (error) {
    if (disposed || sequence !== loadSequence) return;
    if (!append) records.value = [];
    errorMessage.value = error instanceof Error ? error.message : "处理过程加载失败";
  } finally {
    if (!disposed && sequence === loadSequence) {
      loading.value = false;
      loadingMore.value = false;
    }
  }
}

function openAction(action) {
  if (!availableActions.value.includes(action) || saving.value) return;
  if (ACTION_META[action]?.immediate && !window.matchMedia("(min-width: 768px)").matches) {
    submitAction(action);
    return;
  }
  activeAction.value = action;
  estimatedCompletionDate.value = "";
  acceptExpectedCompletionDate.value = props.item.expectedCompletionDate || "";
  interventionTarget.value = { userId: "", orgRevision: "", ready: false };
  contentHtml.value = "";
  contentError.value = "";
  transferDirty.value = false;
  actionError.value = "";
  successMessage.value = "";
  if (!ACTION_META[action]?.transfer) nextTick(() => editorRef.value?.focus?.());
}

function cancelAction() {
  if (saving.value) return;
  activeAction.value = "";
  estimatedCompletionDate.value = "";
  contentHtml.value = "";
  contentError.value = "";
  transferDirty.value = false;
  actionError.value = "";
  discardInterventionOpen.value = false;
}

function requestCancelAction() {
  if (saving.value) return;
  if ((activeAction.value.startsWith("intervention_") || activeAction.value === "accepted") && dirty.value) discardInterventionOpen.value = true;
  else cancelAction();
}

function updateContent(value) {
  contentHtml.value = value;
  if (richTextToPlainText(sanitizeRichHtml(value))) {
    contentError.value = "";
  }
  actionError.value = "";
}

async function submitAction(action = activeAction.value) {
  const meta = ACTION_META[action];
  if (!meta || meta.transfer || saving.value) return;
  const acceptingWithDate = action === "accepted" && activeAction.value === "accepted";
  if (acceptingWithDate) {
    if (completionDateDay(estimatedCompletionDate.value) === null) {
      contentError.value = "请填写有效的预计完成时间";
      nextTick(() => editorRef.value?.focus?.());
      return;
    }
    // The unified preview uses the live API, which may predate this field.
    // Never allow an older server to accept silently without saving the date.
    if (!props.item.supportsEstimatedCompletionDate) {
      actionError.value = "预计完成时间功能尚未发布，当前仅可预览填写。";
      return;
    }
  }
  const safeHtml = meta.immediate ? "" : sanitizeRichHtml(contentHtml.value);
  if (action === "intervention_requested" && !interventionTarget.value.ready) {
    contentError.value = "请选择介入人员，并等待人员目录加载完成";
    return;
  }
  if (!meta.immediate && !richTextToPlainText(safeHtml) && !safeHtml.includes("<img")) {
    contentError.value = `请填写${meta.fieldLabel}`;
    nextTick(() => editorRef.value?.focus?.());
    return;
  }

  saving.value = true;
  emit("saving-change", true);
  actionError.value = "";
  successMessage.value = "";
  contentError.value = "";
  try {
    const data = await apiPost(`/api/feedback/items/${props.item.id}/process-records`, {
      action,
      contentHtml: safeHtml,
      ...(acceptingWithDate ? {
        estimatedCompletionDate: estimatedCompletionDate.value,
        expectedCompletionDate: acceptExpectedCompletionDate.value,
      } : {}),
      expectedWorkflowStage: props.item.workflowStage,
      expectedAbortRequestId: props.item.pendingAbortRequest?.id || undefined,
      expectedAssigneeUserId: props.item.assigneeUserId,
      expectedInterventionRequestId: props.item.interventionRequest?.id || undefined,
      ...(action === "intervention_requested" ? {
        interventionUserId: interventionTarget.value.userId,
        orgRevision: interventionTarget.value.orgRevision,
      } : {}),
    });
    if (disposed) return;
    const nextItem = normalizeFeedbackItem(data?.item || {});
    if (!nextItem.id) throw new Error("任务处理结果格式错误");
    activeAction.value = "";
    estimatedCompletionDate.value = "";
    contentHtml.value = "";
    emit("dirty-change", false);
    emit("item-updated", nextItem);
    successMessage.value = meta.immediate ? "任务已接受" : "处理记录已保存";
    await loadRecords();
  } catch (error) {
    if (disposed) return;
    if (action === "intervention_requested" && ["ORG_REVISION_CONFLICT", "INVALID_INTERVENTION_USER"].includes(error?.code)) {
      interventionTargetRef.value?.requireReselection();
    }
    actionError.value = error instanceof Error ? error.message : "处理操作失败";
  } finally {
    if (!disposed) {
      saving.value = false;
      emit("saving-change", false);
    }
  }
}

async function submitTransfer({ assigneeUserId, orgRevision, followAfterTransfer = false, contentHtml: transferContentHtml = "" } = {}) {
  if (activeAction.value !== "transferred" || saving.value) return;
  saving.value = true;
  emit("saving-change", true);
  actionError.value = "";
  successMessage.value = "";
  try {
    const data = await apiPost(`/api/feedback/items/${props.item.id}/process-records`, {
      action: "transferred",
      assigneeUserId,
      orgRevision,
      contentHtml: sanitizeRichHtml(transferContentHtml),
      expectedWorkflowStage: props.item.workflowStage,
      expectedAssigneeUserId: props.item.assigneeUserId,
      followAfterTransfer,
    });
    if (disposed) return;
    const rawItem = data?.item || {};
    const nextItem = {
      ...normalizeFeedbackItem(rawItem),
      isFollowed: rawItem.isFollowed === true,
      followUnread: rawItem.followUnread === true,
      followedAt: String(rawItem.followedAt || "").trim(),
      followReadAt: String(rawItem.followReadAt || "").trim(),
    };
    if (!nextItem.id) throw new Error("任务转交结果格式错误");
    activeAction.value = "";
    transferDirty.value = false;
    emit("dirty-change", false);
    emit("item-updated", nextItem);
    successMessage.value = `任务已转交给${nextItem.assigneeName}`;
    await loadRecords();
  } catch (error) {
    if (disposed) return;
    const changedItem = normalizeFeedbackItem(error?.data?.item || {});
    if (changedItem.id) emit("item-updated", changedItem);
    actionError.value = error instanceof Error ? error.message : "任务转交失败";
  } finally {
    if (!disposed) {
      saving.value = false;
      emit("saving-change", false);
    }
  }
}

watch(estimatedCompletionDate, () => { contentError.value = ""; actionError.value = ""; });
watch(dirty, (value) => emit("dirty-change", value), { immediate: true });
watch(activeAction, (action) => emit("action-open-change", Boolean(ACTION_META[action]), action));
watch(() => [props.item?.id, props.item?.updatedAt], () => {
  if (!saving.value && !activeAction.value) loadRecords();
}, { immediate: true });
watch(availableActions, (actions) => {
  if (activeAction.value && !actions.includes(activeAction.value)) cancelAction();
});

onBeforeUnmount(() => {
  disposed = true;
  loadSequence += 1;
  emit("action-open-change", false);
  emit("dirty-change", false);
  emit("saving-change", false);
});
</script>

<template>
  <section class="rounded-lg border border-gray-200 bg-white shadow-sm" aria-labelledby="feedback-task-status-title">
    <div class="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
      <div class="flex min-w-0 flex-col items-start gap-2.5">
        <div class="flex shrink-0 items-center gap-2">
          <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
          <ClipboardList class="h-3.5 w-3.5 text-gray-400" aria-hidden="true" />
          <h3 id="feedback-task-status-title" class="text-[13px] font-semibold text-gray-900">任务状态</h3>
        </div>
        <div class="flex min-h-8 min-w-0 flex-wrap items-center gap-2 pl-3">
          <span class="inline-flex min-h-8 items-center rounded-md border px-3 py-1 text-base font-bold leading-6 shadow-sm" :class="item.workflowState === FEEDBACK_ABORTED_STATE.value ? 'border-red-200 bg-red-50 text-red-700' : 'border-blue-200 bg-blue-50 text-blue-700'">{{ item.workflowStateLabel || "-" }}</span>
          <span v-if="item.hasPendingAbortRequest" class="inline-flex h-6 items-center rounded-md border border-amber-100 bg-amber-50 px-2 text-xs font-semibold text-amber-700">终止申请待确认</span>
        </div>
      </div>
      <div v-if="workflowActions.length" class="flex shrink-0 flex-wrap items-center justify-end gap-2" aria-label="可用任务阶段操作">
        <button
          v-for="action in workflowActions"
          :key="action"
          type="button"
          class="inline-flex h-9 items-center justify-center gap-1.5 rounded-md border px-3 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50"
          :class="actionButtonClass(action)"
          :disabled="saving || Boolean(activeAction && activeAction !== action)"
          @click="openAction(action)"
        >
          <component :is="ACTION_META[action].icon" class="h-3.5 w-3.5" />
          {{ ACTION_META[action].label }}
        </button>
      </div>
    </div>

    <dl class="grid grid-cols-1 gap-x-8 gap-y-2 border-t border-gray-100 px-5 py-3 sm:grid-cols-2">
      <div class="min-w-0" :class="editing ? '' : 'flex items-center gap-2'">
        <div v-if="editing" class="mb-2 flex items-center gap-1.5 text-xs text-gray-400"><UserRound class="h-3.5 w-3.5" aria-hidden="true" />负责人 <span class="text-red-500">*</span></div>
        <div v-if="editing" id="feedback-task-assignee-editor" class="min-w-0" />
        <template v-else>
        <dt class="flex shrink-0 items-center gap-1.5 text-xs text-gray-400"><UserRound class="h-3.5 w-3.5" aria-hidden="true" />负责人</dt>
        <dd class="truncate text-sm font-semibold text-gray-800" :title="item.assigneeName || '-'">{{ item.assigneeName || "-" }}</dd>
        </template>
      </div>
      <div class="flex min-w-0 items-center gap-2">
        <dt class="flex shrink-0 items-center gap-1.5 text-xs text-gray-400"><UserRound class="h-3.5 w-3.5" aria-hidden="true" />发起人</dt>
        <dd class="truncate text-sm font-semibold text-gray-800" :title="item.creatorName || '-'">{{ item.creatorName || "-" }}</dd>
      </div>
      <div v-if="editing" class="min-w-0 border-t border-gray-50 pt-3 sm:col-span-2">
        <div class="mb-2 flex items-center gap-1.5 text-xs text-gray-400"><UsersRound class="h-3.5 w-3.5" aria-hidden="true" />执行人</div>
        <div id="feedback-task-executors-editor" class="min-w-0" />
      </div>
      <div v-else class="flex min-w-0 items-start gap-2 border-t border-gray-50 pt-3 sm:col-span-2">
        <dt class="flex h-6 shrink-0 items-center gap-1.5 text-xs text-gray-400"><UsersRound class="h-3.5 w-3.5" aria-hidden="true" />执行人</dt>
        <dd v-if="item.executorUsers?.length" class="flex min-w-0 flex-wrap items-center gap-1.5">
          <span
            v-for="executor in item.executorUsers"
            :key="executor.userId"
            class="inline-flex min-h-6 max-w-full items-center rounded-md border border-blue-100 bg-blue-50 px-2 text-xs font-semibold text-blue-700"
            :title="executor.name"
          >
            <span class="truncate">{{ executor.name }}</span>
          </span>
        </dd>
        <dd v-else class="flex h-6 items-center text-sm font-semibold text-gray-400">-</dd>
      </div>
    </dl>

    <div v-if="item.pendingAbortRequest" class="border-t border-red-100 bg-red-50 px-5 py-3 text-xs leading-5 text-red-700" role="status">
      <div class="font-semibold">终止申请待发起人确认</div>
      <div class="mt-0.5 text-red-600">{{ item.pendingAbortRequest.requestedByName || "负责人" }} · {{ formatDateTime(item.pendingAbortRequest.requestedAt) }} · {{ item.pendingAbortRequest.reasonText }}</div>
    </div>
    <div v-if="item.interventionRequest" class="border-t border-blue-100 bg-blue-50 px-5 py-3 text-sm leading-6 text-blue-800" role="status">
      <div class="font-semibold">等待 {{ item.interventionName || item.interventionUserId }} 介入评价</div>
      <div class="mt-1 text-xs text-blue-600">{{ item.interventionRequest.actorName }} · {{ formatDateTime(item.interventionRequest.createdAt) }}</div>
      <div class="feedback-rich-content mt-2 break-words" v-html="sanitizeRichHtml(item.interventionRequest.contentHtml)" />
    </div>
  </section>

  <section class="rounded-lg border border-gray-200 bg-white shadow-sm" aria-labelledby="feedback-processing-title">
    <div class="flex items-center justify-between gap-3 px-5 py-4">
      <div class="flex min-w-0 items-center gap-2">
        <div class="h-3.5 w-1 shrink-0 rounded-sm bg-blue-600" />
        <h3 id="feedback-processing-title" class="text-[13px] font-semibold text-gray-900">处理过程</h3>
        <span v-if="total" class="text-xs text-gray-400">{{ total }} 条</span>
      </div>
      <button
        v-if="canRegisterProcess"
        type="button"
        class="inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-md border px-3 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50"
        :class="actionButtonClass('progress')"
        data-ai-action="feedback.process.open"
        :disabled="saving || Boolean(activeAction)"
        @click="openAction('progress')"
      >
        <MessageSquarePlus class="h-3.5 w-3.5" aria-hidden="true" />
        登记处理
      </button>
    </div>

    <div v-if="successMessage" class="border-t border-emerald-100 bg-emerald-50 px-5 py-2 text-center text-xs font-medium text-emerald-700" role="status">{{ successMessage }}</div>
    <div v-if="errorMessage" class="border-t border-red-100 bg-red-50 px-5 py-2 text-center text-xs font-medium text-red-700" role="alert">{{ errorMessage }}</div>

    <div v-if="loading" class="flex min-h-28 items-center justify-center gap-2 border-t border-gray-100 text-sm text-gray-400" role="status"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载处理过程...</div>
    <div v-else-if="!records.length" class="border-t border-gray-100 py-10 text-center text-sm text-gray-400">暂无处理过程</div>
    <div v-else ref="processContentRootRef" class="border-t border-gray-100" @click="handleImageClick" @keydown="handleImageKeydown">
      <table class="hidden w-full table-fixed border-collapse md:table" aria-label="处理过程与阶段变更">
        <colgroup>
          <col class="w-[132px]" />
          <col />
          <col class="w-[180px]" />
        </colgroup>
        <thead class="sr-only">
          <tr><th scope="col">操作</th><th scope="col">操作人及说明</th><th scope="col">时间</th></tr>
        </thead>
        <tbody>
          <template v-for="entry in processEntries" :key="entry.record.id">
            <tr v-if="entry.stage" :data-feedback-process-stage="entry.stage.value">
              <td colspan="3" class="border-b border-gray-100 bg-slate-50/70 px-5 py-2">
                <div class="flex items-center justify-center gap-3" :aria-label="`阶段：${entry.stage.label}`">
                  <span class="h-px flex-1 bg-slate-200" aria-hidden="true" />
                  <span class="inline-flex shrink-0 items-center rounded-md border px-2 py-1 text-xs font-semibold leading-5" :class="stageBadgeClass(entry.stage.value)">{{ entry.stage.label }}</span>
                  <span class="h-px flex-1 bg-slate-200" aria-hidden="true" />
                </div>
              </td>
            </tr>
            <tr :data-feedback-process-record-id="entry.record.id">
              <th :rowspan="entry.hasContent ? 2 : 1" scope="row" class="border-b border-r border-gray-100 px-3 py-4 text-center align-middle">
                <span class="text-xs font-semibold leading-6" :class="recordActionClass(entry.record.action)">{{ entry.record.actionLabel || entry.record.action }}</span>
              </th>
              <td class="px-5 pt-3 text-xs leading-6 text-gray-500" :class="entry.hasContent ? '' : 'border-b border-gray-100 pb-3'">{{ entry.record.actorName || "系统" }}</td>
              <td class="px-5 pt-3 text-right text-xs leading-6 text-gray-400" :class="entry.hasContent ? '' : 'border-b border-gray-100 pb-3'">
                <time :datetime="entry.record.createdAt">{{ formatDateTime(entry.record.createdAt) }}</time>
              </td>
            </tr>
            <tr v-if="entry.hasContent">
              <td colspan="2" class="border-b border-gray-100 px-5 pb-4 pt-2">
                <div v-if="entry.record.contentHtml" class="feedback-rich-content break-words text-sm font-medium leading-6 text-gray-700" v-html="sanitizeRichHtml(entry.record.contentHtml)" />
                <div v-if="entry.record.targetUserId" class="mt-2 text-xs text-gray-500">介入人员：{{ entry.record.targetName || entry.record.targetUserId }}</div>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
      <table class="w-full table-fixed border-collapse md:hidden" aria-label="按阶段分组的处理过程">
        <colgroup>
          <col class="w-[104px] sm:w-[132px]" />
          <col />
        </colgroup>
        <tbody>
          <template v-for="group in recordGroups" :key="group.key">
            <tr v-for="(record, recordIndex) in group.records" :key="record.id">
              <td
                v-if="recordIndex === 0"
                :rowspan="group.records.length"
                class="border-b border-r border-gray-100 bg-slate-50/70 px-2 py-4 text-center align-middle sm:px-3"
              >
                <span class="inline-flex max-w-full items-center justify-center rounded-md border px-2 py-1 text-xs font-semibold leading-5" :class="stageBadgeClass(group.stage.value)">{{ group.stage.label }}</span>
              </td>
              <td class="border-b border-gray-100 px-3 py-3 align-top sm:px-5 sm:py-4">
                <div class="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
                  <span class="text-xs font-semibold leading-6" :class="recordActionClass(record.action)">{{ record.actionLabel || record.action }}</span>
                  <div class="shrink-0 text-xs text-gray-400">{{ record.actorName || "系统" }} · {{ formatDateTime(record.createdAt) }}</div>
                </div>
                <div v-if="record.contentHtml" class="feedback-rich-content mt-3 break-words text-sm font-medium leading-6 text-gray-700" v-html="sanitizeRichHtml(record.contentHtml)" />
                <div v-if="record.targetUserId" class="mt-2 text-xs text-gray-500">介入人员：{{ record.targetName || record.targetUserId }}</div>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>

    <div v-if="canLoadMore || errorMessage" class="flex items-center justify-center border-t border-gray-100 px-5 py-3">
      <button v-if="canLoadMore" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-50" :disabled="loadingMore" @click="loadRecords({ append: true })"><LoaderCircle v-if="loadingMore" class="h-3.5 w-3.5 animate-spin" /><RotateCcw v-else class="h-3.5 w-3.5" />{{ loadingMore ? "加载中..." : "加载更多" }}</button>
      <button v-else-if="errorMessage" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50" @click="loadRecords()"><RotateCcw class="h-3.5 w-3.5" />重新加载</button>
    </div>
  </section>

  <FeedbackProcessActionDialog
    ref="editorRef"
    :open="Boolean(activeMeta && !activeMeta.transfer)"
    :title="activeMeta?.label || '处理任务'"
    :accepting="activeAction === 'accepted'"
    v-model:estimated-date="estimatedCompletionDate"
    :expected-date="acceptExpectedCompletionDate"
    :suspended="suspended || discardInterventionOpen"
    :field-label="activeMeta?.fieldLabel || '处理说明'"
    :submit-label="activeMeta?.submitLabel || '提交'"
    :quick-inputs="activeMeta?.quickInputs || []"
    :show-toolbar="activeAction.startsWith('intervention_')"
    :tone="activeMeta?.tone || 'primary'"
    :model-value="contentHtml"
    :busy="saving"
    :error="contentError || actionError"
    @update:model-value="updateContent"
    @cancel="requestCancelAction"
    @submit="submitAction()"
  >
    <template v-if="activeAction === 'intervention_requested'" #before-content>
      <FeedbackInterventionTargetField ref="interventionTargetRef" :busy="saving" @change="interventionTarget = $event" />
    </template>
  </FeedbackProcessActionDialog>

  <UnsavedChangesDialog
    :open="discardInterventionOpen"
    :layer="320"
    :message="activeAction === 'accepted' ? '预计完成时间尚未提交，放弃后本次填写不会保留。' : '介入内容尚未提交，放弃后本次填写不会保留。'"
    @cancel="discardInterventionOpen = false"
    @confirm="cancelAction"
  />

  <FeedbackTransferDialog
    :open="activeAction === 'transferred'"
    :item="item"
    :busy="saving"
    :error="actionError"
    @dirty-change="transferDirty = $event"
    @cancel="cancelAction"
    @submit="submitTransfer"
  />

  <PlatformImagePreviewDialog :open="Boolean(previewSource)" :source="previewSource" @close="closePreview" />
</template>
