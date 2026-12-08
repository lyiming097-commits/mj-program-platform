<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import {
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
import HelpProcessActionDialog from "@/components/help/HelpProcessActionDialog.vue";
import HelpTransferDialog from "@/components/help/HelpTransferDialog.vue";
import {
  HELP_CANCELLED_STATE,
  formatDateTime,
  normalizeHelpItem,
  normalizeHelpProcessRecord,
  richTextToPlainText,
  sanitizeRichHtml,
} from "@/lib/help";
import { useRichTextImagePreview } from "@/lib/rich-text-image-preview";

const props = defineProps({
  item: { type: Object, required: true },
  disabled: { type: Boolean, default: false },
  editing: { type: Boolean, default: false },
});

const emit = defineEmits(["action-open-change", "dirty-change", "item-updated", "saving-change"]);

const PAGE_SIZE = 20;
const ACTION_META = {
  transferred: { label: "转交", tone: "secondary", icon: ArrowRightLeft, transfer: true },
  accepted: { label: "接受求助", tone: "primary", icon: ClipboardCheck, immediate: true },
  progress: { label: "登记进展", fieldLabel: "帮助进展", submitLabel: "保存记录", tone: "secondary", icon: MessageSquarePlus },
  resolution_submitted: { label: "提交解决", fieldLabel: "解决说明", submitLabel: "提交解决", quickInputs: ["已解决"], tone: "primary", icon: CheckCircle2 },
  returned: { label: "退回继续帮助", fieldLabel: "退回原因", submitLabel: "确认退回", tone: "secondary", icon: CornerDownLeft },
  resolution_confirmed: { label: "确认解决", fieldLabel: "确认说明", submitLabel: "确认解决", quickInputs: ["确认已解决"], tone: "primary", icon: CheckCircle2 },
  cancel_requested: { label: "申请取消", fieldLabel: "取消原因", submitLabel: "提交申请", tone: "danger", icon: ShieldX },
  cancel_approved: { label: "同意取消", fieldLabel: "确认意见", submitLabel: "同意取消", tone: "danger", icon: ThumbsUp },
  cancel_rejected: { label: "拒绝取消", fieldLabel: "拒绝原因", submitLabel: "拒绝取消", tone: "secondary", icon: ThumbsDown },
  cancelled_by_requester: { label: "取消求助", fieldLabel: "取消原因", submitLabel: "确认取消", tone: "danger", icon: ShieldX },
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
const contentError = ref("");
const transferDirty = ref(false);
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
  && !["cancelled", "resolved"].includes(props.item?.workflowState || props.item?.workflowStage)
));
const activeMeta = computed(() => ACTION_META[activeAction.value] || null);
const dirty = computed(() => Boolean(
  activeAction.value
  && (
    activeAction.value === "transferred"
      ? transferDirty.value
      : sanitizeRichHtml(contentHtml.value)
  )
));
const canLoadMore = computed(() => page.value < totalPages.value);
const recordGroups = computed(() => records.value.reduce((groups, record) => {
  const stage = record.action === "cancel_requested"
    ? { value: "cancel_pending", label: "取消待确认" }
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

function actionButtonClass(action) {
  const tone = ACTION_META[action]?.tone;
  if (tone === "danger") return "border-red-200 bg-white text-red-600 hover:bg-red-50";
  if (tone === "primary") return "border-blue-600 bg-blue-600 text-white shadow-sm hover:border-blue-700 hover:bg-blue-700";
  return "border-slate-200 bg-white text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700";
}

function recordActionClass(action) {
  if (action === "progress") return "text-gray-500";
  if (["cancel_requested", "cancel_approved", "cancelled_by_requester"].includes(action)) return "text-red-600";
  if (action === "cancel_rejected") return "text-amber-600";
  if (["resolution_submitted", "resolution_confirmed"].includes(action)) return "text-emerald-600";
  return "text-blue-600";
}

function stageBadgeClass(stage) {
  if (stage === "cancelled") return "border-red-200 bg-red-50 text-red-700";
  if (stage === "cancel_pending") return "border-amber-200 bg-amber-50 text-amber-700";
  if (["resolution_pending", "resolved"].includes(stage)) return "border-emerald-200 bg-emerald-50 text-emerald-700";
  if (stage === "helping") return "border-blue-200 bg-blue-50 text-blue-700";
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
    const data = await apiGet(`/api/help/items/${props.item.id}/process-records`, {
      page: requestedPage,
      pageSize: PAGE_SIZE,
    });
    if (disposed || sequence !== loadSequence) return;
    const nextRows = (Array.isArray(data?.items) ? data.items : [])
      .map(normalizeHelpProcessRecord)
      .filter((record) => record.id);
    records.value = append ? [...records.value, ...nextRows] : nextRows;
    page.value = Number(data?.page || requestedPage);
    totalPages.value = Math.max(1, Number(data?.totalPages || 1));
    total.value = Math.max(0, Number(data?.total || records.value.length));
  } catch (error) {
    if (disposed || sequence !== loadSequence) return;
    if (!append) records.value = [];
    errorMessage.value = error instanceof Error ? error.message : "帮助过程加载失败";
  } finally {
    if (!disposed && sequence === loadSequence) {
      loading.value = false;
      loadingMore.value = false;
    }
  }
}

function openAction(action) {
  if (!availableActions.value.includes(action) || saving.value) return;
  if (ACTION_META[action]?.immediate) {
    submitAction(action);
    return;
  }
  activeAction.value = action;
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
  contentHtml.value = "";
  contentError.value = "";
  transferDirty.value = false;
  actionError.value = "";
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
  const safeHtml = meta.immediate ? "" : sanitizeRichHtml(contentHtml.value);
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
    const data = await apiPost(`/api/help/items/${props.item.id}/process-records`, {
      action,
      contentHtml: safeHtml,
      expectedWorkflowStage: props.item.workflowStage,
      expectedCancelRequestId: props.item.pendingCancelRequest?.id || undefined,
    });
    if (disposed) return;
    const nextItem = normalizeHelpItem(data?.item || {});
    if (!nextItem.id) throw new Error("求助操作结果格式错误");
    activeAction.value = "";
    contentHtml.value = "";
    emit("dirty-change", false);
    emit("item-updated", nextItem);
    successMessage.value = meta.immediate ? "求助已接受" : "帮助记录已保存";
    await loadRecords();
  } catch (error) {
    if (disposed) return;
    actionError.value = error instanceof Error ? error.message : "帮助操作失败";
  } finally {
    if (!disposed) {
      saving.value = false;
      emit("saving-change", false);
    }
  }
}

async function submitTransfer({ helperUserId, orgRevision } = {}) {
  if (activeAction.value !== "transferred" || saving.value) return;
  saving.value = true;
  emit("saving-change", true);
  actionError.value = "";
  successMessage.value = "";
  try {
    const data = await apiPost(`/api/help/items/${props.item.id}/process-records`, {
      action: "transferred",
      helperUserId,
      orgRevision,
      expectedWorkflowStage: props.item.workflowStage,
      expectedHelperUserId: props.item.helperUserId,
    });
    if (disposed) return;
    const nextItem = normalizeHelpItem(data?.item || {});
    if (!nextItem.id) throw new Error("求助转交结果格式错误");
    activeAction.value = "";
    transferDirty.value = false;
    emit("dirty-change", false);
    emit("item-updated", nextItem);
    successMessage.value = `求助已转交给${nextItem.helperName}`;
    await loadRecords();
  } catch (error) {
    if (disposed) return;
    const changedItem = normalizeHelpItem(error?.data?.item || {});
    if (changedItem.id) emit("item-updated", changedItem);
    actionError.value = error instanceof Error ? error.message : "求助转交失败";
  } finally {
    if (!disposed) {
      saving.value = false;
      emit("saving-change", false);
    }
  }
}

watch(dirty, (value) => emit("dirty-change", value), { immediate: true });
watch(() => Boolean(activeMeta.value), (open) => emit("action-open-change", open));
watch(() => props.item?.id, () => loadRecords(), { immediate: true });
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
  <section class="rounded-lg border border-gray-200 bg-white shadow-sm" aria-labelledby="help-status-title">
    <div class="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
      <div class="flex min-w-0 flex-col items-start gap-2.5">
        <div class="flex shrink-0 items-center gap-2">
          <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
          <ClipboardList class="h-3.5 w-3.5 text-gray-400" aria-hidden="true" />
          <h3 id="help-status-title" class="text-[13px] font-semibold text-gray-900">求助状态</h3>
        </div>
        <div class="flex min-h-8 min-w-0 flex-wrap items-center gap-2 pl-3">
          <span class="inline-flex min-h-8 items-center rounded-md border px-3 py-1 text-base font-bold leading-6 shadow-sm" :class="item.workflowState === HELP_CANCELLED_STATE.value ? 'border-red-200 bg-red-50 text-red-700' : 'border-blue-200 bg-blue-50 text-blue-700'">{{ item.workflowStateLabel || "-" }}</span>
          <span v-if="item.hasPendingCancelRequest" class="inline-flex h-6 items-center rounded-md border border-amber-100 bg-amber-50 px-2 text-xs font-semibold text-amber-700">取消申请待确认</span>
        </div>
      </div>
      <div v-if="workflowActions.length" class="flex shrink-0 flex-wrap items-center justify-end gap-2" aria-label="可用求助操作">
        <button
          v-for="action in workflowActions"
          :key="action"
          type="button"
          class="inline-flex h-9 items-center justify-center gap-1.5 rounded-md border px-3 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50"
          :class="actionButtonClass(action)"
          :disabled="saving || Boolean(activeAction && activeAction !== action)"
          :data-ai-action="`help.workflow.${action}`"
          @click="openAction(action)"
        >
          <component :is="ACTION_META[action].icon" class="h-3.5 w-3.5" />
          {{ ACTION_META[action].label }}
        </button>
      </div>
    </div>

    <dl class="grid grid-cols-1 gap-x-8 gap-y-2 border-t border-gray-100 px-5 py-3 sm:grid-cols-2">
      <div class="min-w-0" :class="editing ? '' : 'flex items-center gap-2'">
        <div v-if="editing" class="mb-2 flex items-center gap-1.5 text-xs text-gray-400"><UserRound class="h-3.5 w-3.5" aria-hidden="true" />帮助负责人 <span class="text-red-500">*</span></div>
        <div v-if="editing" id="help-helper-editor" class="min-w-0" />
        <template v-else>
        <dt class="flex shrink-0 items-center gap-1.5 text-xs text-gray-400"><UserRound class="h-3.5 w-3.5" aria-hidden="true" />帮助负责人</dt>
        <dd class="truncate text-sm font-semibold text-gray-800" :title="item.helperName || '-'">{{ item.helperName || "-" }}</dd>
        </template>
      </div>
      <div class="flex min-w-0 items-center gap-2">
        <dt class="flex shrink-0 items-center gap-1.5 text-xs text-gray-400"><UserRound class="h-3.5 w-3.5" aria-hidden="true" />求助人</dt>
        <dd class="truncate text-sm font-semibold text-gray-800" :title="item.requesterName || '-'">{{ item.requesterName || "-" }}</dd>
      </div>
      <div v-if="editing" class="min-w-0 border-t border-gray-50 pt-3 sm:col-span-2">
        <div class="mb-2 flex items-center gap-1.5 text-xs text-gray-400"><UsersRound class="h-3.5 w-3.5" aria-hidden="true" />协助人</div>
        <div id="help-collaborators-editor" class="min-w-0" />
      </div>
      <div v-else class="flex min-w-0 items-start gap-2 border-t border-gray-50 pt-3 sm:col-span-2">
        <dt class="flex h-6 shrink-0 items-center gap-1.5 text-xs text-gray-400"><UsersRound class="h-3.5 w-3.5" aria-hidden="true" />协助人</dt>
        <dd v-if="item.collaboratorUsers?.length" class="flex min-w-0 flex-wrap items-center gap-1.5">
          <span
            v-for="collaborator in item.collaboratorUsers"
            :key="collaborator.userId"
            class="inline-flex min-h-6 max-w-full items-center rounded-md border border-blue-100 bg-blue-50 px-2 text-xs font-semibold text-blue-700"
            :title="collaborator.name"
          >
            <span class="truncate">{{ collaborator.name }}</span>
          </span>
        </dd>
        <dd v-else class="flex h-6 items-center text-sm font-semibold text-gray-400">-</dd>
      </div>
    </dl>

    <div v-if="item.pendingCancelRequest" class="border-t border-red-100 bg-red-50 px-5 py-3 text-xs leading-5 text-red-700" role="status">
      <div class="font-semibold">取消申请待求助人确认</div>
      <div class="mt-0.5 text-red-600">{{ item.pendingCancelRequest.requestedByName || "帮助负责人" }} · {{ formatDateTime(item.pendingCancelRequest.requestedAt) }} · {{ item.pendingCancelRequest.reasonText }}</div>
    </div>
  </section>

  <section class="rounded-lg border border-gray-200 bg-white shadow-sm" aria-labelledby="help-process-title">
    <div class="flex items-center justify-between gap-3 px-5 py-4">
      <div class="flex min-w-0 items-center gap-2">
        <div class="h-3.5 w-1 shrink-0 rounded-sm bg-blue-600" />
        <h3 id="help-process-title" class="text-[13px] font-semibold text-gray-900">帮助过程</h3>
        <span v-if="total" class="text-xs text-gray-400">{{ total }} 条</span>
      </div>
      <button
        v-if="canRegisterProcess"
        type="button"
        class="inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-md border px-3 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50"
        :class="actionButtonClass('progress')"
        data-ai-action="help.process.open"
        :disabled="saving || Boolean(activeAction)"
        @click="openAction('progress')"
      >
        <MessageSquarePlus class="h-3.5 w-3.5" aria-hidden="true" />
        登记进展
      </button>
    </div>

    <div v-if="successMessage" class="border-t border-emerald-100 bg-emerald-50 px-5 py-2 text-center text-xs font-medium text-emerald-700" role="status">{{ successMessage }}</div>
    <div v-if="errorMessage" class="border-t border-red-100 bg-red-50 px-5 py-2 text-center text-xs font-medium text-red-700" role="alert">{{ errorMessage }}</div>

    <div v-if="loading" class="flex min-h-28 items-center justify-center gap-2 border-t border-gray-100 text-sm text-gray-400" role="status"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载帮助过程...</div>
    <div v-else-if="!records.length" class="border-t border-gray-100 py-10 text-center text-sm text-gray-400">暂无帮助过程</div>
    <div v-else ref="processContentRootRef" class="border-t border-gray-100" @click="handleImageClick" @keydown="handleImageKeydown">
      <table class="w-full table-fixed border-collapse" aria-label="按状态分组的帮助过程">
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
                <div v-if="record.contentHtml" class="help-rich-content mt-3 break-words text-sm font-medium leading-6 text-gray-700" v-html="sanitizeRichHtml(record.contentHtml)" />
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

  <HelpProcessActionDialog
    ref="editorRef"
    :open="Boolean(activeMeta && !activeMeta.transfer)"
    :title="activeMeta?.label || '登记帮助'"
    :field-label="activeMeta?.fieldLabel || '帮助说明'"
    :submit-label="activeMeta?.submitLabel || '提交'"
    :quick-inputs="activeMeta?.quickInputs || []"
    :tone="activeMeta?.tone || 'primary'"
    :model-value="contentHtml"
    :busy="saving"
    :error="contentError || actionError"
    @update:model-value="updateContent"
    @cancel="cancelAction"
    @submit="submitAction()"
  />

  <HelpTransferDialog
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
