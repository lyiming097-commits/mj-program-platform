<script setup>
import { computed, ref, watch } from "vue";
import { Award, ChevronDown, Download, FileImage, FileSpreadsheet, FileText, FileVideo, History, LoaderCircle, Pencil, Presentation, RotateCcw, Trash2, X } from "@lucide/vue";
import { PlatformDetailDrawer } from "@platform-ui";

import { apiDelete, apiGet, apiPost } from "@/api";
import ConfirmDialog from "@/components/reward/ConfirmDialog.vue";
import RewardActionDialog from "@/components/reward/RewardActionDialog.vue";
import RewardHistoryDrawer from "@/components/reward/RewardHistoryDrawer.vue";
import { ACTION_META, approvalStatusTone, formatDateTime, statusTone, workflowStepPresentation } from "@/lib/reward";
import { loadRewardEmployeeDirectory } from "@/lib/reward-directory";

const props = defineProps({
  open: { type: Boolean, default: false },
  applicationId: { type: [String, Number], default: "" },
  includeDeleted: { type: Boolean, default: false },
  externalUpdate: { type: Object, default: null },
});
const emit = defineEmits(["close", "edit", "changed"]);

const application = ref(null);
const records = ref([]);
const employees = ref([]);
const orgRevision = ref("");
const loading = ref(false);
const actionBusy = ref(false);
const errorMessage = ref("");
const successMessage = ref("");
const directoryError = ref("");
const activeAction = ref(null);
const confirmMode = ref("");
const historyOpen = ref(false);
let loadSequence = 0;

const workflowSteps = computed(() => workflowStepPresentation(application.value, records.value));
const applicationActions = computed(() => (application.value?.availableActions || []).filter((row) => !row.approvalTaskId));
const suspended = computed(() => Boolean(activeAction.value || confirmMode.value || historyOpen.value));
const hasManagementActions = computed(() => Boolean(application.value?.canDelete || application.value?.canRestore || application.value?.canPurge));
const recordGroups = computed(() => records.value.reduce((groups, record) => {
  const stage = {
    value: record.toState || record.fromState || "unknown",
    label: record.toStateLabel || record.fromStateLabel || "-",
  };
  const previousGroup = groups.at(-1);
  if (previousGroup?.stage.value === stage.value) {
    previousGroup.records.push(record);
  } else {
    groups.push({ key: `${stage.value}-${record.id}`, stage, records: [record] });
  }
  return groups;
}, []));

function taskActions(taskId) {
  return (application.value?.availableActions || []).filter((row) => row.approvalTaskId === taskId);
}

function actionClass(action) {
  return ACTION_META[action.action]?.destructive || ["return_materials", "return_to_execution"].includes(action.action)
    ? "border border-slate-200 bg-white text-slate-600 hover:border-red-200 hover:bg-red-50 hover:text-red-600"
    : "bg-blue-600 text-white shadow-sm hover:bg-blue-700";
}

function recordActionClass(action) {
  if (action === "approval_rejected") return "text-red-600";
  if (["materials_returned", "execution_returned"].includes(action)) return "text-amber-600";
  if (action === "implementation_confirmed") return "text-emerald-600";
  return "text-blue-600";
}

function stageBadgeClass(stage) {
  if (stage === "completed") return "border-emerald-200 bg-emerald-50 text-emerald-700";
  if (stage === "rejected") return "border-red-200 bg-red-50 text-red-700";
  if (stage === "material_revision") return "border-amber-200 bg-amber-50 text-amber-700";
  if (["approval", "execution", "confirmation"].includes(stage)) return "border-blue-200 bg-blue-50 text-blue-700";
  return "border-slate-200 bg-white text-slate-600";
}

function attachmentExtension(attachment) {
  const name = String(attachment?.originalName || "").toLowerCase();
  const index = name.lastIndexOf(".");
  return index >= 0 ? name.slice(index) : "";
}

function isVideoAttachment(attachment) {
  return attachment?.attachmentType === "video"
    || String(attachment?.mimeType || "").startsWith("video/");
}

function attachmentIcon(attachment) {
  const extension = attachmentExtension(attachment);
  if (isVideoAttachment(attachment)) return FileVideo;
  if ([".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"].includes(extension)) return FileImage;
  if ([".xls", ".xlsx", ".csv"].includes(extension)) return FileSpreadsheet;
  if ([".ppt", ".pptx"].includes(extension)) return Presentation;
  return FileText;
}

function formatAttachmentSize(value) {
  const bytes = Number(value || 0);
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${(bytes / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

function prependProcessRecord(record) {
  if (!record?.id) return;
  records.value = [
    record,
    ...records.value.filter((item) => String(item.id) !== String(record.id)),
  ];
}

async function reconcileProcessRecords(applicationId, sequence, successLabel) {
  try {
    const processData = await apiGet(`/api/reward/applications/${applicationId}/process-records`, { pageSize: 100 });
    if (sequence !== loadSequence) return;
    records.value = processData?.items || [];
  } catch (error) {
    if (sequence !== loadSequence) return;
    const detail = error instanceof Error ? error.message : "处理记录刷新失败";
    errorMessage.value = `${successLabel}，但处理记录刷新失败：${detail}`;
  }
}

async function load() {
  if (!props.open || !props.applicationId) return;
  const sequence = ++loadSequence;
  loading.value = true;
  errorMessage.value = "";
  directoryError.value = "";
  try {
    const detail = await apiGet(`/api/reward/applications/${props.applicationId}`, props.includeDeleted ? { includeDeleted: true } : undefined);
    if (sequence !== loadSequence) return;
    application.value = detail?.item || null;
    const [processResult, directoryResult] = await Promise.allSettled([
      apiGet(`/api/reward/applications/${props.applicationId}/process-records`, { pageSize: 100 }),
      loadRewardEmployeeDirectory(),
    ]);
    if (sequence !== loadSequence) return;
    if (processResult.status === "fulfilled") records.value = processResult.value?.items || [];
    else errorMessage.value = processResult.reason instanceof Error ? processResult.reason.message : "流程记录加载失败";
    if (directoryResult.status === "fulfilled") {
      employees.value = directoryResult.value?.items || [];
      orgRevision.value = String(directoryResult.value?.orgRevision || "");
    } else {
      employees.value = [];
      directoryError.value = directoryResult.reason instanceof Error ? directoryResult.reason.message : "人员目录加载失败";
    }
  } catch (error) {
    if (sequence !== loadSequence) return;
    application.value = null;
    errorMessage.value = error instanceof Error ? error.message : "奖励申请加载失败";
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}

function applyExternalUpdate(update) {
  const item = update?.item;
  if (
    !props.open
    || update?.action !== "resubmit_materials"
    || !item?.id
    || String(item.id) !== String(props.applicationId)
  ) return;

  const sequence = ++loadSequence;
  loading.value = false;
  errorMessage.value = "";
  successMessage.value = "材料已重新提交";
  application.value = item;
  prependProcessRecord(update.record);
  activeAction.value = null;
  confirmMode.value = "";
  historyOpen.value = false;
  reconcileProcessRecords(item.id, sequence, "材料已重新提交");
}

function openAction(action) {
  if (action.action === "resubmit_materials") {
    emit("edit", application.value);
    return;
  }
  successMessage.value = "";
  errorMessage.value = "";
  activeAction.value = action;
}

async function submitAction(payload) {
  if (!application.value?.id || actionBusy.value) return;
  if (ACTION_META[payload.action]?.employeeField && directoryError.value) {
    errorMessage.value = directoryError.value;
    return;
  }
  actionBusy.value = true;
  errorMessage.value = "";
  try {
    const data = await apiPost(`/api/reward/applications/${application.value.id}/actions`, payload);
    application.value = data?.item || application.value;
    prependProcessRecord(data?.record);
    activeAction.value = null;
    successMessage.value = `${data?.record?.actionLabel || "流程操作"}已提交`;
    emit("changed", application.value);
    try {
      const processData = await apiGet(`/api/reward/applications/${application.value.id}/process-records`, { pageSize: 100 });
      records.value = processData?.items || [];
    } catch (refreshError) {
      errorMessage.value = refreshError instanceof Error
        ? `流程操作已提交，但处理记录刷新失败：${refreshError.message}`
        : "流程操作已提交，但处理记录刷新失败";
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "流程操作失败";
  } finally {
    actionBusy.value = false;
  }
}

async function confirmAdministrativeAction() {
  if (!application.value?.id || actionBusy.value) return;
  actionBusy.value = true;
  errorMessage.value = "";
  try {
    if (confirmMode.value === "delete") await apiDelete(`/api/reward/applications/${application.value.id}`);
    else if (confirmMode.value === "purge") await apiDelete(`/api/reward/applications/${application.value.id}/purge`);
    else if (confirmMode.value === "restore") await apiPost(`/api/reward/applications/${application.value.id}/restore`);
    const mode = confirmMode.value;
    confirmMode.value = "";
    emit("changed", { id: application.value.id, administrativeAction: mode });
    emit("close");
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "操作失败";
  } finally {
    actionBusy.value = false;
  }
}

watch(() => [props.open, props.applicationId], ([open]) => {
  if (!open) return;
  successMessage.value = "";
  activeAction.value = null;
  confirmMode.value = "";
  historyOpen.value = false;
  load();
}, { immediate: true });
watch(() => props.externalUpdate?.sequence, () => applyExternalUpdate(props.externalUpdate));
</script>

<template>
  <PlatformDetailDrawer :open="open" labelled-by="reward-detail-title" :suspended="suspended" @close="!actionBusy && emit('close')">
    <header class="z-10 shrink-0 border-b border-gray-100 bg-white px-5 py-4 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)] sm:px-6 sm:py-5">
      <div class="flex items-start justify-between gap-3">
        <div class="flex min-w-0 items-center gap-3"><span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-blue-100/50 bg-blue-50 shadow-sm"><Award class="h-5 w-5 text-blue-600" /></span><div class="min-w-0"><div class="flex min-w-0 items-center gap-2"><h2 id="reward-detail-title" class="line-clamp-1 text-lg font-bold leading-tight text-gray-900" :title="application?.title || '奖励审批详情'">{{ application?.title || "奖励审批详情" }}</h2><span v-if="application?.deletedAt" class="rounded-md border border-red-100 bg-red-50 px-2 py-0.5 text-[11px] font-bold text-red-600">回收站</span></div><p class="mt-1 text-xs text-gray-400">{{ application ? `申请编号 RW-${String(application.id).padStart(6, '0')}` : "正在加载" }}</p></div></div>
        <div class="flex shrink-0 items-center gap-2"><button v-if="application?.id" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-3 text-xs font-bold text-gray-600 hover:bg-gray-50 hover:text-blue-600" @click="historyOpen = true"><History class="h-3.5 w-3.5" />历史记录</button><button type="button" class="icon-button" aria-label="关闭奖励审批详情" title="关闭" :disabled="actionBusy" @click="emit('close')"><X class="h-4 w-4" /></button></div>
      </div>
    </header>

    <div class="reward-detail-drawer-scroll min-h-0 flex-1 space-y-5 overflow-y-auto bg-slate-50 p-4 sm:p-6">
      <div v-if="loading" class="flex min-h-72 items-center justify-center gap-2 rounded-lg border border-gray-200 bg-white text-sm text-gray-400 shadow-sm" role="status"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载奖励申请...</div>
      <section v-else-if="!application" class="flex min-h-72 flex-col items-center justify-center rounded-lg border border-red-200 bg-white px-6 text-center shadow-sm" role="alert"><p class="text-sm font-medium text-red-600">{{ errorMessage || "奖励申请不存在" }}</p><button type="button" class="secondary-button mt-4" @click="load"><RotateCcw class="h-4 w-4" />重试</button></section>
      <template v-else>
        <div v-if="errorMessage" class="error-banner" role="alert">{{ errorMessage }}</div>
        <div v-if="successMessage" class="success-banner" role="status">{{ successMessage }}</div>

        <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm" aria-labelledby="reward-details-heading">
          <div class="mb-4 flex items-center justify-between"><h3 id="reward-details-heading" class="text-sm font-bold text-gray-900">申请信息</h3><span class="status-badge" :class="`is-${statusTone(application.workflowState)}`">{{ application.workflowStateLabel }}</span></div>
          <dl class="grid gap-x-5 sm:grid-cols-4">
            <div class="border-b border-gray-50 py-2"><dt class="text-xs text-gray-400">申请人</dt><dd class="mt-1 break-words text-sm font-semibold text-gray-700">{{ application.creator?.name || "-" }}</dd></div>
            <div class="border-b border-gray-50 py-2"><dt class="text-xs text-gray-400">奖励对象</dt><dd class="mt-1 break-words text-sm font-semibold text-gray-700">{{ application.recipient?.name || "-" }}</dd></div>
            <div class="border-b border-gray-50 py-2"><dt class="text-xs text-gray-400">执行人</dt><dd class="mt-1 break-words text-sm font-semibold text-gray-700">{{ application.executor?.name || "-" }}</dd></div>
            <div class="border-b border-gray-50 py-2"><dt class="text-xs text-gray-400">奖励分类</dt><dd class="mt-1 break-words text-sm font-semibold text-gray-700">{{ application.category?.name || "未分类" }}</dd></div>
            <div class="border-b border-gray-50 py-2"><dt class="text-xs text-gray-400">紧迫程度</dt><dd class="mt-1 text-sm font-semibold text-gray-700">{{ application.urgencyLabel }}</dd></div>
            <div class="border-b border-gray-50 py-2"><dt class="text-xs text-gray-400">材料版本</dt><dd class="mt-1 text-sm font-semibold text-gray-700">第 {{ application.materialVersion }} 版</dd></div>
            <div class="border-b border-gray-50 py-2"><dt class="text-xs text-gray-400">审批轮次</dt><dd class="mt-1 text-sm font-semibold text-gray-700">第 {{ application.approvalRound }} 轮</dd></div>
            <div class="border-b border-gray-50 py-2"><dt class="text-xs text-gray-400">执行轮次</dt><dd class="mt-1 text-sm font-semibold text-gray-700">第 {{ application.executionRound }} 轮</dd></div>
            <div class="border-b border-gray-50 py-2 sm:col-span-2"><dt class="text-xs text-gray-400">发起时间</dt><dd class="mt-1 font-mono text-[13px] font-semibold text-gray-700">{{ formatDateTime(application.createdAt) }}</dd></div>
            <div class="border-b border-gray-50 py-2 sm:col-span-2"><dt class="text-xs text-gray-400">更新时间</dt><dd class="mt-1 font-mono text-[13px] font-semibold text-gray-700">{{ formatDateTime(application.updatedAt) }}</dd></div>
            <div class="border-b border-gray-50 py-3 sm:col-span-4"><dt class="mb-1.5 text-xs text-gray-400">奖励内容</dt><dd v-if="application.rewardContentHtml" class="rich-content break-words text-sm font-medium leading-6 text-gray-700" v-html="application.rewardContentHtml" /><dd v-else class="text-sm text-gray-400">未填写</dd></div>
            <div class="border-b border-gray-50 py-3 sm:col-span-4"><dt class="mb-1.5 text-xs text-gray-400">申请说明</dt><dd v-if="application.applicationNoteHtml" class="rich-content break-words text-sm font-medium leading-6 text-gray-700" v-html="application.applicationNoteHtml" /><dd v-else class="text-sm text-gray-400">未填写</dd></div>
            <div class="py-3 sm:col-span-4"><dt class="mb-2 text-xs text-gray-400">材料附件</dt><dd v-if="application.attachments?.length" class="space-y-2"><video v-for="attachment in application.attachments.filter(isVideoAttachment)" :key="`video-${attachment.id}`" class="max-h-[320px] w-full rounded-md bg-slate-950" controls preload="metadata" :src="attachment.contentUrl" :aria-label="`视频预览：${attachment.originalName}`" /><div class="divide-y divide-slate-100 rounded-md border border-slate-200"><div v-for="attachment in application.attachments" :key="attachment.id" class="flex min-w-0 items-center gap-2 px-3 py-2"><component :is="attachmentIcon(attachment)" class="h-4 w-4 shrink-0 text-slate-400" /><div class="min-w-0 flex-1"><p class="break-all text-xs font-semibold text-slate-700">{{ attachment.originalName }}</p><p class="mt-0.5 text-[11px] text-slate-400">{{ formatAttachmentSize(attachment.size) }} · {{ attachment.uploadedBy || "申请人" }}</p></div><a class="icon-button h-8 w-8 shrink-0" :href="`${attachment.contentUrl}?download=1`" :download="attachment.originalName" :aria-label="`下载附件：${attachment.originalName}`" title="下载"><Download class="h-3.5 w-3.5" /></a></div></div></dd><dd v-else class="text-sm text-gray-400">未上传</dd></div>
          </dl>
        </section>

        <section class="rounded-lg border border-gray-200 bg-white shadow-sm" aria-labelledby="reward-material-revisions-heading">
          <div class="border-b border-gray-100 px-5 py-4"><h3 id="reward-material-revisions-heading" class="text-sm font-bold text-gray-900">材料版本</h3><p class="mt-1 text-xs text-gray-400">保留每次提交的奖励内容、申请说明与附件</p></div>
          <div v-if="application.materialRevisions?.length" class="divide-y divide-gray-100">
            <details v-for="revision in application.materialRevisions" :key="revision.id" class="group" :open="revision.version === application.materialVersion">
              <summary class="flex cursor-pointer list-none flex-wrap items-center justify-between gap-2 px-5 py-3 outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-blue-500 sm:flex-nowrap"><span class="flex min-w-0 items-center gap-2 text-sm font-semibold text-gray-800"><ChevronDown class="h-4 w-4 shrink-0 text-gray-400 transition-transform group-open:rotate-180" aria-hidden="true" />第 {{ revision.version }} 版<span v-if="revision.version === application.materialVersion" class="text-xs font-medium text-blue-600">当前版本</span></span><span class="break-words text-xs text-gray-400 sm:text-right">{{ revision.submittedBy?.name || "-" }} · {{ formatDateTime(revision.createdAt) }}</span></summary>
              <div class="border-t border-gray-100 bg-slate-50/60 px-5 py-4">
                <div><p class="text-xs font-semibold text-slate-500">奖励内容</p><div v-if="revision.rewardContentHtml" class="rich-content compact break-words text-sm leading-6 text-gray-700" v-html="revision.rewardContentHtml" /><p v-else class="mt-1 text-sm text-gray-400">未填写</p></div>
                <div class="mt-4"><p class="text-xs font-semibold text-slate-500">申请说明</p><div v-if="revision.applicationNoteHtml" class="rich-content compact break-words text-sm leading-6 text-gray-700" v-html="revision.applicationNoteHtml" /><p v-else class="mt-1 text-sm text-gray-400">未填写</p></div>
                <div v-if="revision.attachments?.length" class="mt-3 divide-y divide-slate-100 rounded-md border border-slate-200 bg-white"><div v-for="attachment in revision.attachments" :key="attachment.id" class="flex min-w-0 items-center gap-2 px-3 py-2"><component :is="attachmentIcon(attachment)" class="h-4 w-4 shrink-0 text-slate-400" /><div class="min-w-0 flex-1"><p class="break-all text-xs font-semibold text-slate-700">{{ attachment.originalName }}</p><p class="mt-0.5 text-[11px] text-slate-400">{{ formatAttachmentSize(attachment.size) }}</p></div><a class="icon-button h-8 w-8 shrink-0" :href="`${attachment.contentUrl}?download=1`" :download="attachment.originalName" :aria-label="`下载第 ${revision.version} 版附件：${attachment.originalName}`" title="下载"><Download class="h-3.5 w-3.5" /></a></div></div>
                <p v-else class="mt-3 text-xs text-gray-400">该版本未上传附件</p>
              </div>
            </details>
          </div>
          <p v-else class="px-5 py-8 text-center text-sm text-gray-400">暂无材料版本记录</p>
        </section>

        <section class="rounded-lg border border-gray-200 bg-white shadow-sm" aria-labelledby="reward-progress-heading">
          <div class="flex flex-wrap items-center justify-between gap-3 border-b border-gray-100 px-5 py-4"><div><h3 id="reward-progress-heading" class="text-sm font-bold text-gray-900">奖励流程</h3><p class="mt-1 text-xs text-gray-400">当前：{{ application.workflowStateLabel }}</p></div><div v-if="applicationActions.length" class="flex flex-wrap justify-end gap-2" aria-label="当前流程操作"><button v-for="action in applicationActions" :key="action.action" type="button" class="inline-flex h-8 items-center rounded-md px-3 text-xs font-bold transition-colors" :class="actionClass(action)" :data-ai-action="`reward.workflow.open.${action.action}`" @click="openAction(action)"><Pencil v-if="action.action === 'resubmit_materials'" class="mr-1 h-3.5 w-3.5" />{{ ACTION_META[action.action]?.label || action.action }}</button></div></div>
          <ol class="workflow-steps px-5 py-5" aria-label="奖励审批流程"><li v-for="step in workflowSteps" :key="step.id" class="workflow-step" :class="`is-${step.status}`" :aria-current="step.isCurrent ? 'step' : undefined" :aria-label="`${step.label}：${step.statusText}`"><span class="workflow-number">{{ step.number }}</span><strong>{{ step.label }}</strong><small>{{ step.statusText }}</small></li></ol>
        </section>

        <section class="rounded-lg border border-gray-200 bg-white shadow-sm" aria-labelledby="reward-approval-heading">
          <div class="border-b border-gray-100 px-5 py-4"><h3 id="reward-approval-heading" class="text-sm font-bold text-gray-900">审批人员</h3><p class="mt-1 text-xs text-gray-400">全部审批人完成后进入奖励执行</p></div>
          <ol class="divide-y divide-gray-100"><li v-for="task in application.approvalTasks" :key="task.id" class="px-5 py-4"><div class="flex flex-wrap items-start justify-between gap-3"><div class="min-w-0"><div class="flex flex-wrap items-center gap-2"><strong class="text-sm text-gray-800">{{ task.approver?.name || "-" }}</strong><span class="status-badge" :class="`is-${approvalStatusTone(task.status)}`">{{ task.statusLabel }}</span></div><p class="mt-1 text-xs text-gray-400">{{ task.sourceLabel }}<template v-if="task.approvedMaterialVersion"> · 通过材料第 {{ task.approvedMaterialVersion }} 版</template><template v-if="task.decisionActor && task.decisionActor.userId !== task.approver?.userId"> · 由 {{ task.decisionActor.name }} 代办</template></p></div><div v-if="taskActions(task.id).length" class="flex flex-wrap justify-end gap-2" :aria-label="`${task.approver?.name || '审批人'}的审批操作`"><button v-for="action in taskActions(task.id)" :key="action.action" type="button" class="inline-flex h-8 items-center rounded-md px-3 text-xs font-bold" :class="actionClass(action)" :data-ai-action="`reward.approval.${action.action}`" @click="openAction(action)">{{ ACTION_META[action.action]?.label || action.action }}</button></div></div></li></ol>
        </section>

        <section class="rounded-lg border border-gray-200 bg-white shadow-sm" aria-labelledby="reward-process-heading">
          <div class="border-b border-gray-100 px-5 py-4"><h3 id="reward-process-heading" class="text-sm font-bold text-gray-900">处理记录</h3><p class="mt-1 text-xs text-gray-400">保留材料版本、处理人员、说明和每轮结果</p></div>
          <p v-if="!records.length" class="min-h-28 px-5 py-10 text-center text-sm text-gray-400">暂无流程记录</p>
          <div v-else class="border-t border-gray-100">
            <table class="w-full table-fixed border-collapse" aria-label="按阶段分组的奖励处理记录">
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
                    <td class="min-w-0 border-b border-gray-100 px-3 py-3 align-top sm:px-5 sm:py-4">
                      <div class="flex min-w-0 flex-wrap items-start justify-between gap-x-4 gap-y-1">
                        <span class="break-words text-xs font-semibold leading-6" :class="recordActionClass(record.action)">{{ record.actionLabel || record.action }}</span>
                        <div class="min-w-0 text-xs leading-6 text-gray-400 sm:text-right">
                          <span class="break-words">{{ record.actorName || "系统" }}<template v-if="record.data?.actingFor"> 代 {{ record.data.actingFor.name }}</template></span>
                          <span aria-hidden="true"> · </span>
                          <time class="whitespace-nowrap" :datetime="record.createdAt || undefined">{{ formatDateTime(record.createdAt) }}</time>
                        </div>
                      </div>
                      <p class="mt-1 break-words text-xs leading-5 text-gray-400">材料第 {{ record.materialVersion }} 版 · 审批第 {{ record.approvalRound }} 轮 · 执行第 {{ record.executionRound }} 轮<template v-if="record.data?.executor"> · 执行人：{{ record.data.executor.name }}</template></p>
                      <div v-if="record.contentHtml" class="rich-content compact mt-3 break-words text-sm font-medium leading-6 text-gray-700" v-html="record.contentHtml" />
                    </td>
                  </tr>
                </template>
              </tbody>
            </table>
          </div>
        </section>
      </template>
    </div>

    <footer v-if="application && hasManagementActions" class="flex shrink-0 justify-center border-t border-gray-100 bg-white px-6 py-4"><div class="flex flex-wrap items-center justify-center gap-3"><button v-if="application.canDelete" type="button" class="danger-text-button min-h-8 px-5" @click="confirmMode = 'delete'"><Trash2 class="h-3.5 w-3.5" />删除</button><button v-if="application.canPurge" type="button" class="danger-text-button min-h-8 px-5" @click="confirmMode = 'purge'"><Trash2 class="h-3.5 w-3.5" />彻底删除</button><button v-if="application.canRestore" type="button" class="primary-button min-h-8 px-7" @click="confirmMode = 'restore'"><RotateCcw class="h-3.5 w-3.5" />恢复</button></div></footer>

    <RewardActionDialog :open="Boolean(activeAction)" :action="activeAction" :application="application" :employees="employees" :org-revision="orgRevision" :busy="actionBusy" :error="errorMessage" @cancel="activeAction = null; errorMessage = ''" @submit="submitAction" />
    <RewardHistoryDrawer :open="historyOpen" :application-id="application?.id" :title="application?.title || '奖励申请'" @close="historyOpen = false" />
    <ConfirmDialog :open="Boolean(confirmMode)" :title="confirmMode === 'delete' ? '删除这条奖励申请？' : confirmMode === 'purge' ? '彻底删除这条奖励申请？' : '恢复这条奖励申请？'" :message="confirmMode === 'purge' ? '彻底删除后无法恢复，相关流程记录和附件也会被清理。' : '确认执行此管理操作。'" :confirm-text="confirmMode === 'restore' ? '确认恢复' : '确认删除'" :busy="actionBusy" :error="errorMessage" @cancel="confirmMode = ''; errorMessage = ''" @confirm="confirmAdministrativeAction" />
  </PlatformDetailDrawer>
</template>
