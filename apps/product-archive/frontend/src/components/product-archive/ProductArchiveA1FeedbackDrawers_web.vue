<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  Archive,
  CheckCircle2,
  ChevronRight,
  ClipboardCheck,
  Clock3,
  CornerDownLeft,
  FileText,
  History,
  Loader2,
  MessageSquarePlus,
  MessageSquareText,
  RefreshCw,
  Send,
  ShieldX,
  ThumbsDown,
  ThumbsUp,
  UserRound,
  UsersRound,
  X,
} from "@lucide/vue";
import {
  loadPlatformFeedbackLatestItems,
  PLATFORM_FEEDBACK_CREATED_EVENT,
  PlatformFeedbackDrawer,
  PlatformRichTextEditor,
  richTextToPlainText,
  sanitizeRichHtml,
} from "@platform-ui";

import { useProductArchiveApi } from '@/api';
const { apiGet, apiPost } = useProductArchiveApi();
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";
import { vFloatingLayer } from "./floatingLayerDirective";

const props = defineProps({
  open: { type: Boolean, default: false },
  product: { type: Object, default: null },
  sourceId: { type: String, default: "" },
});

const emit = defineEmits(["update:open", "count-change"]);

const context = useProductArchiveWorkspaceContext();
const APP_ID = "product-archive";
const RECORD_PAGE_SIZE = 20;
const PROCESS_PAGE_SIZE = 50;
const CREATE_LAYER_ID = "a1PriceFeedbackCreateDrawer";
const PROCESS_ACTION_LAYER_ID = "a1PriceFeedbackProcessAction";
const ACTION_META = {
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

const recordsDrawerRef = ref(null);
const records = ref([]);
const recordsTotal = ref(0);
const recordsLoading = ref(false);
const recordsLoadingMore = ref(false);
const recordsError = ref("");

const detailDrawerRef = ref(null);
const detailOpen = ref(false);
const detailSummary = ref(null);
const detailItem = ref(null);
const detailLoading = ref(false);
const detailError = ref("");
const processRecords = ref([]);
const processTotal = ref(0);
const processLoading = ref(false);
const processLoadingMore = ref(false);
const processError = ref("");
const processSaving = ref(false);
const processSubmittingAction = ref("");
const activeProcessAction = ref("");
const processContentHtml = ref("");
const processContentError = ref("");
const processActionError = ref("");
const processSuccessMessage = ref("");
const processActionDialogRef = ref(null);
const processEditorRef = ref(null);

const createOpen = ref(false);
const createLayerZIndex = ref(1000);

let recordsRequestSequence = 0;
let detailRequestSequence = 0;
let processRequestSequence = 0;
let processSubmitSequence = 0;
let processDialogTrigger = null;
let processFocusRestoreTimer = null;

const productTitle = computed(() => String(
  props.product?.shortName || props.product?.name || "当前产品",
).trim());
const productSubtitle = computed(() => [
  props.product?.kingdeeCode,
  props.product?.model,
].map(value => String(value || "").trim()).filter(Boolean).join(" · "));
const recordsHasMore = computed(() => records.value.length < recordsTotal.value);
const processHasMore = computed(() => processRecords.value.length < processTotal.value);
const safeDetailHtml = computed(() => sanitizeRichHtml(detailItem.value?.detailHtml || ""));
const safeProcessingResultHtml = computed(() => sanitizeRichHtml(detailItem.value?.processingResultHtml || ""));
const availableProcessActions = computed(() => (
  (Array.isArray(detailItem.value?.availableProcessActions) ? detailItem.value.availableProcessActions : [])
    .map(action => String(action || "").trim())
    .filter(action => ACTION_META[action])
));
const workflowActions = computed(() => availableProcessActions.value.filter(action => action !== "progress"));
const canRegisterProcess = computed(() => (
  availableProcessActions.value.includes("progress")
  && !["aborted", "archived"].includes(detailItem.value?.workflowState || detailItem.value?.workflowStage)
));
const activeProcessMeta = computed(() => ACTION_META[activeProcessAction.value] || null);
const processActionDirty = computed(() => Boolean(
  activeProcessAction.value && richContentHasValue(processContentHtml.value),
));

function formatDateTime(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "-";
  return date.toLocaleString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function formatDate(value) {
  if (!value) return "-";
  const date = new Date(`${String(value).slice(0, 10)}T00:00:00`);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleDateString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
}

function workflowBadgeClass(state) {
  if (["completed", "archived"].includes(state)) return "border-emerald-200 bg-emerald-50 text-emerald-700";
  if (state === "aborted") return "border-red-200 bg-red-50 text-red-700";
  if (state === "pending_abort") return "border-amber-200 bg-amber-50 text-amber-700";
  if (state === "processing") return "border-blue-200 bg-blue-50 text-blue-700";
  return "border-slate-200 bg-slate-50 text-slate-600";
}

function processActionClass(action) {
  if (["abort_requested", "abort_approved", "aborted_by_creator"].includes(action)) return "text-red-600";
  if (action === "abort_rejected") return "text-amber-600";
  if (["completed", "archived"].includes(action)) return "text-emerald-600";
  if (action === "progress") return "text-slate-600";
  return "text-blue-600";
}

function processActionButtonClass(action) {
  const tone = ACTION_META[action]?.tone;
  if (tone === "danger") return "border-red-200 bg-white text-red-600 hover:bg-red-50";
  if (tone === "primary") return "border-blue-600 bg-blue-600 text-white shadow-sm hover:border-blue-700 hover:bg-blue-700";
  return "border-slate-200 bg-white text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700";
}

function processSubmitButtonClass(tone) {
  if (tone === "danger") return "border-red-600 bg-red-600 text-white hover:border-red-700 hover:bg-red-700 disabled:bg-red-300";
  if (tone === "secondary") return "border-slate-600 bg-slate-600 text-white hover:border-slate-700 hover:bg-slate-700 disabled:bg-slate-300";
  return "border-blue-600 bg-blue-600 text-white hover:border-blue-700 hover:bg-blue-700 disabled:bg-blue-300";
}

function richContentHasValue(value) {
  const safeHtml = sanitizeRichHtml(value || "");
  return Boolean(richTextToPlainText(safeHtml) || safeHtml.includes("<img"));
}

function updateProcessContent(value) {
  processContentHtml.value = value;
  if (richContentHasValue(value)) processContentError.value = "";
  processActionError.value = "";
}

function applyProcessQuickInput(value) {
  if (processSaving.value) return;
  const quickText = String(value || "").trim();
  if (!quickText) return;
  const container = document.createElement("div");
  container.innerHTML = sanitizeRichHtml(processContentHtml.value);
  const lastMeaningfulElement = [...container.children].filter(element => (
    element.matches("img") || element.querySelector("img") || richTextToPlainText(element.outerHTML)
  )).at(-1);
  if (!lastMeaningfulElement || richTextToPlainText(lastMeaningfulElement.outerHTML) !== quickText) {
    const paragraph = document.createElement("p");
    paragraph.textContent = quickText;
    container.append(paragraph);
    updateProcessContent(container.innerHTML);
  }
  nextTick(() => processEditorRef.value?.focus?.());
}

function restoreProcessDialogTriggerFocus() {
  window.clearTimeout(processFocusRestoreTimer);
  const target = processDialogTrigger;
  processDialogTrigger = null;
  if (!target) return;
  processFocusRestoreTimer = window.setTimeout(() => {
    processFocusRestoreTimer = null;
    if (target.isConnected) target.focus?.({ preventScroll: true });
  }, 0);
}

function forceCloseProcessAction({ restoreFocus = true } = {}) {
  activeProcessAction.value = "";
  processContentHtml.value = "";
  processContentError.value = "";
  processActionError.value = "";
  if (restoreFocus) restoreProcessDialogTriggerFocus();
  else processDialogTrigger = null;
}

function confirmDiscardProcessDraft(action, message) {
  if (processSaving.value) return;
  if (!processActionDirty.value) {
    forceCloseProcessAction();
    action?.();
    return;
  }
  context.askConfirm({
    title: "是否放弃修改",
    message,
    cancelText: "继续编辑",
    cancelTone: "primary",
    confirmText: "确认放弃",
    tone: "danger",
    action: () => {
      forceCloseProcessAction();
      action?.();
    },
  });
}

function requestCloseProcessAction() {
  confirmDiscardProcessDraft(null, "当前处理说明尚未提交，放弃后填写的内容不会保留。");
}

function openProcessAction(action) {
  if (!availableProcessActions.value.includes(action) || processSaving.value) return;
  if (ACTION_META[action]?.immediate) {
    submitProcessAction(action);
    return;
  }
  processDialogTrigger = document.activeElement;
  activeProcessAction.value = action;
  processContentHtml.value = "";
  processContentError.value = "";
  processActionError.value = "";
  processSuccessMessage.value = "";
  nextTick(() => processEditorRef.value?.focus?.());
}

async function submitProcessAction(action = activeProcessAction.value) {
  const meta = ACTION_META[action];
  const itemId = detailItem.value?.id;
  const expectedWorkflowStage = String(detailItem.value?.workflowStage || "").trim();
  if (!meta || !itemId || processSaving.value) return;
  const contentHtml = meta.immediate ? "" : sanitizeRichHtml(processContentHtml.value);
  if (!meta.immediate && !richContentHasValue(contentHtml)) {
    processContentError.value = `请填写${meta.fieldLabel}`;
    nextTick(() => processEditorRef.value?.focus?.());
    return;
  }
  if (!expectedWorkflowStage) {
    processActionError.value = "缺少当前任务状态，请重新打开详情后重试";
    return;
  }

  const sequence = ++processSubmitSequence;
  processSaving.value = true;
  processSubmittingAction.value = action;
  processContentError.value = "";
  processActionError.value = "";
  processSuccessMessage.value = "";
  try {
    const data = await apiPost(`/api/feedback/items/${encodeURIComponent(itemId)}/process-records`, {
      action,
      contentHtml,
      expectedWorkflowStage,
      expectedAbortRequestId: detailItem.value?.pendingAbortRequest?.id || undefined,
    });
    if (sequence !== processSubmitSequence || !detailOpen.value) return;
    if (!data?.item?.id) throw new Error("任务处理结果格式错误");
    detailItem.value = data.item;
    detailSummary.value = data.item;
    forceCloseProcessAction();
    processSuccessMessage.value = meta.immediate ? "任务已接受" : "处理记录已保存";
    await Promise.all([
      loadProcessRecords(itemId),
      loadRecords(),
    ]);
  } catch (error) {
    if (sequence !== processSubmitSequence || !detailOpen.value) return;
    if (error?.data?.item?.id) {
      detailItem.value = error.data.item;
      detailSummary.value = error.data.item;
    }
    processActionError.value = context.formatApiError(error);
    if (meta.immediate || !activeProcessAction.value) processSuccessMessage.value = "";
    if (["WORKFLOW_STATE_CHANGED", "ABORT_REQUEST_CHANGED", "PROCESS_ACTION_NOT_AVAILABLE"].includes(error?.code)) {
      await Promise.all([
        loadDetailItem(itemId),
        loadProcessRecords(itemId),
        loadRecords(),
      ]);
    }
  } finally {
    if (sequence === processSubmitSequence) {
      processSaving.value = false;
      processSubmittingAction.value = "";
    }
  }
}

const PROCESS_DIALOG_FOCUSABLE_SELECTOR = [
  "button:not([disabled])",
  "a[href]",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  '[contenteditable="true"]',
  '[tabindex]:not([tabindex="-1"])',
].join(",");

function processDialogFocusableElements() {
  if (!processActionDialogRef.value) return [];
  return [...processActionDialogRef.value.querySelectorAll(PROCESS_DIALOG_FOCUSABLE_SELECTOR)]
    .filter(element => element.getClientRects().length > 0);
}

function handleProcessDialogKeydown(event) {
  if (!activeProcessMeta.value || !processActionDialogRef.value) return;
  const eventTarget = typeof Element !== "undefined" && event.target instanceof Element ? event.target : null;
  const nestedDialog = eventTarget?.closest?.('[role="dialog"][aria-modal="true"]');
  if (nestedDialog && nestedDialog !== processActionDialogRef.value) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    requestCloseProcessAction();
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = processDialogFocusableElements();
  if (!focusable.length) {
    event.preventDefault();
    processActionDialogRef.value.focus?.();
    return;
  }
  const first = focusable[0];
  const last = focusable.at(-1);
  const active = document.activeElement;
  if (event.shiftKey && (active === first || !processActionDialogRef.value.contains(active))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (active === last || !processActionDialogRef.value.contains(active))) {
    event.preventDefault();
    first.focus();
  }
}

function safeProcessHtml(value) {
  return sanitizeRichHtml(value || "");
}

function feedbackAttachmentUrl(attachment) {
  const raw = String(attachment?.contentUrl || attachment?.downloadUrl || "").trim();
  if (!raw) return "";
  try {
    const url = new URL(raw, window.location.origin);
    return ["http:", "https:"].includes(url.protocol) ? url.toString() : "";
  } catch {
    return "";
  }
}

function emitCount(value) {
  emit("count-change", {
    sourceId: props.sourceId,
    count: Math.max(0, Number(value || 0)),
  });
}

function mergeUniqueRecords(current, incoming) {
  const result = [...current];
  const ids = new Set(result.map(item => String(item?.id || "")));
  for (const item of incoming) {
    const id = String(item?.id || "");
    if (id && !ids.has(id)) {
      ids.add(id);
      result.push(item);
    }
  }
  return result;
}

async function loadRecords({ append = false } = {}) {
  if (!props.open || !props.sourceId) return;
  const sequence = ++recordsRequestSequence;
  if (append) recordsLoadingMore.value = true;
  else recordsLoading.value = true;
  recordsError.value = "";
  const offset = append ? records.value.length : 0;
  try {
    const data = await loadPlatformFeedbackLatestItems(apiGet, {
      appId: APP_ID,
      sourceId: props.sourceId,
      limit: RECORD_PAGE_SIZE,
      offset,
    });
    if (sequence !== recordsRequestSequence || !props.open) return;
    const nextRecords = (Array.isArray(data?.items) ? data.items : []).filter(item => item?.id);
    records.value = append ? mergeUniqueRecords(records.value, nextRecords) : nextRecords;
    recordsTotal.value = Math.max(records.value.length, Number(data?.total ?? records.value.length) || 0);
    emitCount(data?.openTotal);
  } catch (error) {
    if (sequence !== recordsRequestSequence || !props.open) return;
    if (!append) {
      records.value = [];
      recordsTotal.value = 0;
    }
    recordsError.value = context.formatApiError(error);
  } finally {
    if (sequence === recordsRequestSequence) {
      recordsLoading.value = false;
      recordsLoadingMore.value = false;
    }
  }
}

function resetDetail() {
  detailRequestSequence += 1;
  processRequestSequence += 1;
  processSubmitSequence += 1;
  forceCloseProcessAction({ restoreFocus: false });
  detailOpen.value = false;
  detailSummary.value = null;
  detailItem.value = null;
  detailLoading.value = false;
  detailError.value = "";
  processRecords.value = [];
  processTotal.value = 0;
  processLoading.value = false;
  processLoadingMore.value = false;
  processError.value = "";
  processSaving.value = false;
  processSubmittingAction.value = "";
  processSuccessMessage.value = "";
}

async function loadDetailItem(itemId) {
  const sequence = ++detailRequestSequence;
  detailLoading.value = true;
  detailError.value = "";
  try {
    const data = await apiGet(`/api/feedback/items/${encodeURIComponent(itemId)}`);
    if (sequence !== detailRequestSequence || !detailOpen.value) return;
    if (!data?.item?.id) throw new Error("提议详情数据格式错误");
    detailItem.value = data.item;
  } catch (error) {
    if (sequence !== detailRequestSequence || !detailOpen.value) return;
    detailItem.value = null;
    detailError.value = context.formatApiError(error);
  } finally {
    if (sequence === detailRequestSequence) detailLoading.value = false;
  }
}

async function loadProcessRecords(itemId, { append = false } = {}) {
  const sequence = ++processRequestSequence;
  if (append) processLoadingMore.value = true;
  else processLoading.value = true;
  processError.value = "";
  const nextPage = append ? Math.floor(processRecords.value.length / PROCESS_PAGE_SIZE) + 1 : 1;
  try {
    const data = await apiGet(`/api/feedback/items/${encodeURIComponent(itemId)}/process-records`, {
      page: nextPage,
      pageSize: PROCESS_PAGE_SIZE,
    });
    if (sequence !== processRequestSequence || !detailOpen.value) return;
    const nextRecords = (Array.isArray(data?.items) ? data.items : []).filter(item => item?.id);
    processRecords.value = append ? mergeUniqueRecords(processRecords.value, nextRecords) : nextRecords;
    processTotal.value = Math.max(processRecords.value.length, Number(data?.total ?? processRecords.value.length) || 0);
  } catch (error) {
    if (sequence !== processRequestSequence || !detailOpen.value) return;
    if (!append) {
      processRecords.value = [];
      processTotal.value = 0;
    }
    processError.value = context.formatApiError(error);
  } finally {
    if (sequence === processRequestSequence) {
      processLoading.value = false;
      processLoadingMore.value = false;
    }
  }
}

function openDetail(record) {
  if (!record?.id) return;
  resetDetail();
  detailSummary.value = record;
  detailOpen.value = true;
  loadDetailItem(record.id);
  loadProcessRecords(record.id);
  nextTick(() => detailDrawerRef.value?.focus?.());
}

function closeDetail() {
  confirmDiscardProcessDraft(() => {
    resetDetail();
    nextTick(() => recordsDrawerRef.value?.focus?.());
  }, "当前处理说明尚未提交，关闭详情后填写的内容不会保留。");
}

function forceCloseRecords() {
  recordsRequestSequence += 1;
  resetDetail();
  records.value = [];
  recordsTotal.value = 0;
  recordsLoading.value = false;
  recordsLoadingMore.value = false;
  recordsError.value = "";
  emit("update:open", false);
}

function closeRecords() {
  confirmDiscardProcessDraft(forceCloseRecords, "当前处理说明尚未提交，关闭提议记录后填写的内容不会保留。");
}

function acquireCreateLayer() {
  const binding = context.floatingLayerBinding?.(CREATE_LAYER_ID);
  const zIndex = Number(binding?.bringToFront?.(CREATE_LAYER_ID));
  createLayerZIndex.value = Number.isFinite(zIndex) ? zIndex : 11000;
}

function releaseCreateLayer() {
  context.floatingLayerBinding?.(CREATE_LAYER_ID)?.release?.(CREATE_LAYER_ID);
}

function openCreate() {
  acquireCreateLayer();
  createOpen.value = true;
}

function handleCreateOpenChange(value) {
  createOpen.value = Boolean(value);
  if (!createOpen.value) releaseCreateLayer();
}

function handleCreated(item) {
  window.dispatchEvent(new CustomEvent(PLATFORM_FEEDBACK_CREATED_EVENT, { detail: item }));
}

function handleGlobalCreated(event) {
  const item = event?.detail || {};
  if (item.appId !== APP_ID || item.sourceId !== props.sourceId || !props.open) return;
  loadRecords();
}

watch(() => props.open, (open) => {
  if (open) {
    loadRecords();
    nextTick(() => recordsDrawerRef.value?.focus?.());
  } else {
    recordsRequestSequence += 1;
    resetDetail();
  }
});

watch(() => props.sourceId, (sourceId, previousSourceId) => {
  if (props.open && sourceId && sourceId !== previousSourceId) {
    records.value = [];
    recordsTotal.value = 0;
    resetDetail();
    loadRecords();
  }
});

watch(activeProcessMeta, (meta, previousMeta) => {
  if (meta && !previousMeta) window.addEventListener("keydown", handleProcessDialogKeydown, true);
  if (!meta && previousMeta) window.removeEventListener("keydown", handleProcessDialogKeydown, true);
});

watch(processActionDirty, value => {
  context.setA1FeedbackProcessDraftDirty?.(value);
}, { immediate: true, flush: "sync" });

onMounted(() => {
  context.setA1FeedbackProcessDraftDiscardHandler?.(() => forceCloseProcessAction({ restoreFocus: false }));
  window.addEventListener(PLATFORM_FEEDBACK_CREATED_EVENT, handleGlobalCreated);
});
onBeforeUnmount(() => {
  recordsRequestSequence += 1;
  detailRequestSequence += 1;
  processRequestSequence += 1;
  processSubmitSequence += 1;
  window.clearTimeout(processFocusRestoreTimer);
  window.removeEventListener("keydown", handleProcessDialogKeydown, true);
  releaseCreateLayer();
  context.setA1FeedbackProcessDraftDirty?.(false);
  context.setA1FeedbackProcessDraftDiscardHandler?.(null);
  window.removeEventListener(PLATFORM_FEEDBACK_CREATED_EVENT, handleGlobalCreated);
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      v-floating-layer="context.floatingLayerBinding('a1PriceFeedbackRecordsDrawer')"
      class="fixed inset-0 flex justify-end"
      role="presentation"
    >
      <div class="absolute inset-0 bg-slate-950/25" v-backdrop-dismiss="closeRecords" />
      <section
        ref="recordsDrawerRef"
        class="crm-drawer-slide-in relative flex h-full w-[520px] max-w-[96vw] flex-col bg-white shadow-2xl outline-none"
        role="dialog"
        aria-modal="true"
        aria-labelledby="a1-feedback-records-title"
        :aria-hidden="detailOpen || createOpen ? 'true' : undefined"
        :inert="detailOpen || createOpen ? true : undefined"
        tabindex="-1"
        data-testid="a1-feedback-records-drawer"
        @click.stop
        @keydown.esc.stop.prevent="closeRecords"
      >
        <header class="flex shrink-0 items-start justify-between gap-3 border-b border-slate-200 bg-white px-5 py-4">
          <div class="flex min-w-0 items-start gap-3">
            <span class="mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-blue-50 text-blue-600">
              <MessageSquareText class="h-4.5 w-4.5" aria-hidden="true" />
            </span>
            <div class="min-w-0">
              <h2 id="a1-feedback-records-title" class="truncate text-base font-bold text-slate-900">A1价格提议记录</h2>
              <div class="mt-1 truncate text-xs font-medium text-slate-600" :title="productTitle">{{ productTitle }}</div>
              <div v-if="productSubtitle" class="mt-0.5 truncate text-[11px] text-slate-400" :title="productSubtitle">{{ productSubtitle }}</div>
            </div>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            <button
              type="button"
              class="inline-flex h-8 items-center justify-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-200"
              data-testid="a1-feedback-create"
              @click="openCreate"
            >
              <MessageSquarePlus class="h-3.5 w-3.5" aria-hidden="true" />发起
            </button>
            <button
              type="button"
              class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
              title="关闭"
              aria-label="关闭A1价格提议记录"
              @click="closeRecords"
            >
              <X class="h-4.5 w-4.5" />
            </button>
          </div>
        </header>

        <div class="min-h-0 flex-1 overflow-y-auto bg-white">
          <div v-if="recordsLoading" class="flex min-h-56 items-center justify-center gap-2 text-sm font-semibold text-slate-400" role="status">
            <Loader2 class="h-4 w-4 animate-spin text-blue-600" />正在加载提议记录...
          </div>
          <div v-else-if="recordsError" class="flex min-h-56 flex-col items-center justify-center gap-3 px-8 text-center" role="alert">
            <div class="text-sm font-semibold text-red-600">{{ recordsError }}</div>
            <button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50" @click="loadRecords()">
              <RefreshCw class="h-3.5 w-3.5" />重新加载
            </button>
          </div>
          <div v-else-if="!records.length" class="flex min-h-64 flex-col items-center justify-center px-8 text-center">
            <span class="inline-flex h-12 w-12 items-center justify-center rounded-md bg-slate-100 text-slate-300"><MessageSquareText class="h-6 w-6" /></span>
            <div class="mt-3 text-sm font-semibold text-slate-600">暂无提议记录</div>
          </div>
          <div v-else class="divide-y divide-slate-100">
            <button
              v-for="item in records"
              :key="item.id"
              type="button"
              class="group flex w-full items-start gap-3 px-5 py-4 text-left transition-colors hover:bg-blue-50/60 focus:bg-blue-50/60 focus:outline-none"
              :aria-label="`查看提议：${item.title || '未命名提议'}`"
              @click="openDetail(item)"
            >
              <span class="mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-slate-200 bg-slate-50 text-slate-500 group-hover:border-blue-200 group-hover:bg-white group-hover:text-blue-600">
                <FileText class="h-4 w-4" aria-hidden="true" />
              </span>
              <span class="min-w-0 flex-1">
                <span class="flex items-start justify-between gap-3">
                  <span class="min-w-0 flex-1 break-words text-sm font-semibold leading-5 text-slate-800">{{ item.title || '未命名提议' }}</span>
                  <span class="inline-flex shrink-0 rounded-md border px-2 py-0.5 text-[11px] font-semibold" :class="workflowBadgeClass(item.workflowState)">{{ item.workflowStateLabel || '-' }}</span>
                </span>
                <span v-if="item.detailExcerpt" class="mt-1.5 line-clamp-2 block break-words text-xs leading-5 text-slate-500">{{ item.detailExcerpt }}</span>
                <span class="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-400">
                  <span class="inline-flex min-w-0 items-center gap-1"><UserRound class="h-3 w-3 shrink-0" />发起：{{ item.creatorName || '-' }}</span>
                  <span class="inline-flex min-w-0 items-center gap-1"><UsersRound class="h-3 w-3 shrink-0" />负责：{{ item.assigneeName || '-' }}</span>
                  <span class="inline-flex items-center gap-1"><Clock3 class="h-3 w-3 shrink-0" />{{ formatDateTime(item.createdAt) }}</span>
                </span>
              </span>
              <ChevronRight class="mt-2 h-4 w-4 shrink-0 text-slate-300 transition-transform group-hover:translate-x-0.5 group-hover:text-blue-500" aria-hidden="true" />
            </button>
          </div>
        </div>

        <footer class="flex min-h-12 shrink-0 items-center justify-between gap-3 border-t border-slate-200 bg-slate-50 px-5 py-2.5">
          <span class="text-xs text-slate-500">共 {{ recordsTotal }} 条</span>
          <button
            v-if="recordsHasMore"
            type="button"
            class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:border-blue-200 hover:text-blue-700 disabled:cursor-wait disabled:opacity-60"
            :disabled="recordsLoadingMore"
            @click="loadRecords({ append: true })"
          >
            <Loader2 v-if="recordsLoadingMore" class="h-3.5 w-3.5 animate-spin" />
            <RefreshCw v-else class="h-3.5 w-3.5" />{{ recordsLoadingMore ? '加载中...' : '加载更多' }}
          </button>
        </footer>
      </section>
    </div>
  </Teleport>

  <Teleport to="body">
    <div
      v-if="detailOpen"
      v-floating-layer="context.floatingLayerBinding('a1PriceFeedbackDetailDrawer')"
      class="fixed inset-0 flex justify-end"
      role="presentation"
    >
      <div class="absolute inset-0 bg-slate-950/30" v-backdrop-dismiss="closeDetail" />
      <section
        ref="detailDrawerRef"
        class="crm-drawer-slide-in relative flex h-full w-[680px] max-w-[97vw] flex-col bg-slate-50 shadow-2xl outline-none"
        role="dialog"
        aria-modal="true"
        aria-labelledby="a1-feedback-detail-title"
        :aria-hidden="activeProcessMeta ? 'true' : undefined"
        :inert="activeProcessMeta ? true : undefined"
        tabindex="-1"
        data-testid="a1-feedback-detail-drawer"
        @click.stop
        @keydown.esc.stop.prevent="closeDetail"
      >
        <header class="flex shrink-0 items-start justify-between gap-3 border-b border-slate-200 bg-white px-6 py-4">
          <div class="flex min-w-0 items-start gap-3">
            <span class="mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-blue-50 text-blue-600"><FileText class="h-4.5 w-4.5" /></span>
            <div class="min-w-0">
              <div class="text-xs font-semibold text-slate-400">提议详情</div>
              <h2 id="a1-feedback-detail-title" class="mt-1 break-words text-base font-bold leading-6 text-slate-900">{{ detailItem?.title || detailSummary?.title || '提议详情' }}</h2>
            </div>
          </div>
          <button type="button" class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700" title="关闭" aria-label="关闭提议详情" @click="closeDetail"><X class="h-4.5 w-4.5" /></button>
        </header>

        <div class="min-h-0 flex-1 overflow-y-auto px-5 py-5 sm:px-6">
          <div v-if="detailLoading" class="flex min-h-72 items-center justify-center gap-2 text-sm font-semibold text-slate-400" role="status"><Loader2 class="h-4 w-4 animate-spin text-blue-600" />正在加载提议详情...</div>
          <div v-else-if="detailError" class="flex min-h-72 flex-col items-center justify-center gap-3 text-center" role="alert">
            <div class="text-sm font-semibold text-red-600">{{ detailError }}</div>
            <button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50" @click="loadDetailItem(detailSummary?.id)"><RefreshCw class="h-3.5 w-3.5" />重新加载</button>
          </div>
          <template v-else-if="detailItem">
            <section class="border border-slate-200 bg-white px-5 py-4 shadow-sm" aria-labelledby="a1-feedback-basic-title">
              <div class="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3">
                <div class="flex min-h-9 items-center gap-2">
                  <h3 id="a1-feedback-basic-title" class="text-sm font-semibold text-slate-900">提议内容</h3>
                  <span class="inline-flex rounded-md border px-2.5 py-1 text-xs font-semibold" :class="workflowBadgeClass(detailItem.workflowState)">{{ detailItem.workflowStateLabel || '-' }}</span>
                </div>
                <div v-if="workflowActions.length" class="flex flex-wrap items-center justify-end gap-2" aria-label="可用任务阶段操作">
                  <button
                    v-for="action in workflowActions"
                    :key="action"
                    type="button"
                    class="inline-flex h-9 items-center justify-center gap-1.5 rounded-md border px-3 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50"
                    :class="processActionButtonClass(action)"
                    :disabled="processSaving"
                    :data-process-action="action"
                    @click="openProcessAction(action)"
                  >
                    <Loader2 v-if="processSaving && processSubmittingAction === action" class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    <component :is="ACTION_META[action].icon" v-else class="h-3.5 w-3.5" aria-hidden="true" />
                    {{ ACTION_META[action].label }}
                  </button>
                </div>
              </div>
              <div v-if="processActionError && !activeProcessMeta" class="-mx-5 border-b border-red-100 bg-red-50 px-5 py-2 text-center text-xs font-medium text-red-700" role="alert">{{ processActionError }}</div>
              <div v-if="processSuccessMessage" class="-mx-5 border-b border-emerald-100 bg-emerald-50 px-5 py-2 text-center text-xs font-medium text-emerald-700" role="status">{{ processSuccessMessage }}</div>
              <dl class="grid grid-cols-1 gap-x-6 border-b border-slate-100 py-3 text-sm sm:grid-cols-2">
                <div class="min-w-0 py-1.5">
                  <dt class="text-xs text-slate-400">发起人</dt>
                  <dd class="mt-1 truncate font-semibold text-slate-700" :title="detailItem.creatorName || '-'">{{ detailItem.creatorName || '-' }}</dd>
                </div>
                <div class="min-w-0 py-1.5">
                  <dt class="text-xs text-slate-400">负责人</dt>
                  <dd class="mt-1 truncate font-semibold text-slate-700" :title="detailItem.assigneeName || '-'">{{ detailItem.assigneeName || '-' }}</dd>
                </div>
                <div class="min-w-0 py-1.5">
                  <dt class="text-xs text-slate-400">发起时间</dt>
                  <dd class="mt-1 font-medium tabular-nums text-slate-700">{{ formatDateTime(detailItem.createdAt) }}</dd>
                </div>
                <div class="min-w-0 py-1.5">
                  <dt class="text-xs text-slate-400">期望完成时间</dt>
                  <dd class="mt-1 font-medium tabular-nums text-slate-700">{{ formatDate(detailItem.expectedCompletionDate) }}</dd>
                </div>
                <div v-if="detailItem.categoryName" class="min-w-0 py-1.5 sm:col-span-2">
                  <dt class="text-xs text-slate-400">分类</dt>
                  <dd class="mt-1 font-semibold text-slate-700">{{ detailItem.categoryName }}</dd>
                </div>
              </dl>
              <div v-if="detailItem.pendingAbortRequest" class="-mx-5 border-b border-red-100 bg-red-50 px-5 py-3 text-xs leading-5 text-red-700" role="status">
                <div class="font-semibold">终止申请待发起人确认</div>
                <div class="mt-0.5 text-red-600">{{ detailItem.pendingAbortRequest.requestedByName || '负责人' }} · {{ formatDateTime(detailItem.pendingAbortRequest.requestedAt) }} · {{ detailItem.pendingAbortRequest.reasonText || '-' }}</div>
              </div>
              <div class="pt-4">
                <div class="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-500"><FileText class="h-3.5 w-3.5" />详情</div>
                <div v-if="safeDetailHtml" class="a1-feedback-rich-content break-words text-sm leading-6 text-slate-700" v-html="safeDetailHtml" />
                <div v-else class="text-sm text-slate-400">-</div>
              </div>
              <div v-if="safeProcessingResultHtml" class="mt-4 border-t border-slate-100 pt-4">
                <div class="mb-2 text-xs font-semibold text-slate-500">处理结果</div>
                <div class="a1-feedback-rich-content break-words text-sm leading-6 text-slate-700" v-html="safeProcessingResultHtml" />
              </div>
              <div v-if="detailItem.attachments?.length" class="mt-4 border-t border-slate-100 pt-4">
                <div class="mb-2 text-xs font-semibold text-slate-500">附件</div>
                <div class="flex flex-wrap gap-2">
                  <a
                    v-for="attachment in detailItem.attachments"
                    :key="attachment.id"
                    :href="feedbackAttachmentUrl(attachment)"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="inline-flex min-h-8 max-w-full items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2.5 text-xs font-semibold text-blue-700 hover:border-blue-200 hover:bg-blue-50"
                  >
                    <FileText class="h-3.5 w-3.5 shrink-0" /><span class="truncate">{{ attachment.originalName || '附件' }}</span>
                  </a>
                </div>
              </div>
            </section>

            <section class="mt-4 border border-slate-200 bg-white shadow-sm" aria-labelledby="a1-feedback-process-title">
              <header class="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-3.5">
                <div class="flex items-center gap-2">
                  <History class="h-4 w-4 text-blue-600" />
                  <h3 id="a1-feedback-process-title" class="text-sm font-semibold text-slate-900">处理过程</h3>
                  <span class="text-xs text-slate-400">{{ processTotal }} 条</span>
                </div>
                <button
                  v-if="canRegisterProcess"
                  type="button"
                  class="inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-md border px-3 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50"
                  :class="processActionButtonClass('progress')"
                  :disabled="processSaving"
                  data-process-action="progress"
                  @click="openProcessAction('progress')"
                >
                  <MessageSquarePlus class="h-3.5 w-3.5" aria-hidden="true" />登记处理
                </button>
              </header>
              <div v-if="processLoading" class="flex min-h-32 items-center justify-center gap-2 text-sm text-slate-400" role="status"><Loader2 class="h-4 w-4 animate-spin" />正在加载处理过程...</div>
              <div v-else-if="processError" class="flex min-h-32 flex-col items-center justify-center gap-3 px-5 text-center" role="alert">
                <span class="text-sm font-semibold text-red-600">{{ processError }}</span>
                <button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50" @click="loadProcessRecords(detailItem.id)"><RefreshCw class="h-3.5 w-3.5" />重新加载</button>
              </div>
              <div v-else-if="!processRecords.length" class="py-10 text-center text-sm text-slate-400">暂无处理记录</div>
              <ol v-else class="divide-y divide-slate-100">
                <li v-for="record in processRecords" :key="record.id" class="grid grid-cols-[18px_minmax(0,1fr)] gap-3 px-5 py-4">
                  <span class="mt-1.5 h-2.5 w-2.5 rounded-full border-2 border-white bg-blue-500 ring-1 ring-blue-200" aria-hidden="true" />
                  <div class="min-w-0">
                    <div class="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
                      <span class="text-xs font-semibold" :class="processActionClass(record.action)">{{ record.actionLabel || record.action || '-' }}</span>
                      <span class="inline-flex items-center gap-1 text-[11px] text-slate-400"><Clock3 class="h-3 w-3" />{{ formatDateTime(record.createdAt) }}</span>
                    </div>
                    <div class="mt-1 text-xs text-slate-500">{{ record.actorName || '系统' }} · {{ record.toStageLabel || record.fromStageLabel || '-' }}</div>
                    <div v-if="record.contentHtml" class="a1-feedback-rich-content mt-2 break-words text-sm leading-6 text-slate-700" v-html="safeProcessHtml(record.contentHtml)" />
                  </div>
                </li>
              </ol>
              <div v-if="processHasMore" class="flex justify-center border-t border-slate-100 px-5 py-3">
                <button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:border-blue-200 hover:text-blue-700 disabled:cursor-wait disabled:opacity-60" :disabled="processLoadingMore" @click="loadProcessRecords(detailItem.id, { append: true })">
                  <Loader2 v-if="processLoadingMore" class="h-3.5 w-3.5 animate-spin" /><RefreshCw v-else class="h-3.5 w-3.5" />{{ processLoadingMore ? '加载中...' : '加载更多' }}
                </button>
              </div>
            </section>
          </template>
        </div>
      </section>
    </div>
  </Teleport>

  <Teleport to="body">
    <div
      v-if="activeProcessMeta"
      v-floating-layer="context.floatingLayerBinding(PROCESS_ACTION_LAYER_ID)"
      class="fixed inset-0 flex items-center justify-center bg-slate-950/40 p-4"
      role="presentation"
      data-testid="a1-feedback-process-dialog-layer"
      v-backdrop-dismiss="requestCloseProcessAction"
    >
      <section
        ref="processActionDialogRef"
        class="flex max-h-[calc(100dvh-2rem)] w-full max-w-[560px] flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-2xl outline-none"
        role="dialog"
        aria-modal="true"
        aria-labelledby="a1-feedback-process-dialog-title"
        :aria-describedby="processContentError || processActionError ? 'a1-feedback-process-dialog-error' : undefined"
        :aria-busy="processSaving ? 'true' : undefined"
        tabindex="-1"
        data-testid="a1-feedback-process-dialog"
        @click.stop
      >
        <header class="flex shrink-0 items-start gap-3 border-b border-slate-100 px-5 py-4">
          <div class="min-w-0 flex-1">
            <h2 id="a1-feedback-process-dialog-title" class="truncate text-base font-semibold text-slate-900">{{ activeProcessMeta.label }}</h2>
            <p class="mt-1 text-xs text-slate-500">填写{{ activeProcessMeta.fieldLabel }}</p>
          </div>
          <button
            type="button"
            class="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
            :disabled="processSaving"
            title="关闭"
            aria-label="关闭处理窗口"
            @click="requestCloseProcessAction"
          >
            <X class="h-4 w-4" aria-hidden="true" />
          </button>
        </header>

        <form class="flex min-h-0 flex-1 flex-col" @submit.prevent="submitProcessAction()">
          <div class="min-h-0 flex-1 overflow-y-auto px-5 py-4">
            <label for="a1-feedback-process-editor" class="mb-2 block text-sm font-semibold text-slate-800">
              {{ activeProcessMeta.fieldLabel }} <span class="text-red-500" aria-hidden="true">*</span>
            </label>
            <PlatformRichTextEditor
              ref="processEditorRef"
              :model-value="processContentHtml"
              editor-id="a1-feedback-process-editor"
              :aria-label="activeProcessMeta.fieldLabel"
              :aria-describedby="processContentError || processActionError ? 'a1-feedback-process-dialog-error' : ''"
              :invalid="Boolean(processContentError || processActionError)"
              :disabled="processSaving"
              :compact="true"
              :show-toolbar="false"
              :show-paste-button="true"
              placeholder="请输入内容，可粘贴图片"
              @update:model-value="updateProcessContent"
            />
            <p v-if="processContentError || processActionError" id="a1-feedback-process-dialog-error" class="mt-2 break-words text-sm leading-5 text-red-600" role="alert">{{ processContentError || processActionError }}</p>
          </div>

          <footer class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-slate-100 bg-slate-50 px-5 py-3.5">
            <div v-if="activeProcessMeta.quickInputs?.length" class="flex min-w-0 flex-wrap items-center gap-2" role="group" aria-label="快捷输入">
              <span class="shrink-0 text-xs font-medium text-slate-400">快捷输入</span>
              <button
                v-for="value in activeProcessMeta.quickInputs"
                :key="value"
                type="button"
                class="inline-flex h-9 shrink-0 items-center justify-center rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-900 shadow-sm transition-colors hover:border-slate-300 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                :disabled="processSaving"
                :aria-label="`快速输入${value}`"
                @click="applyProcessQuickInput(value)"
              >
                {{ value }}
              </button>
            </div>
            <div class="ml-auto flex shrink-0 items-center gap-2">
              <button
                type="button"
                class="inline-flex h-10 items-center justify-center rounded-md border border-slate-200 bg-white px-4 text-sm font-medium text-slate-600 transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                :disabled="processSaving"
                @click="requestCloseProcessAction"
              >
                取消
              </button>
              <button
                type="submit"
                class="inline-flex h-10 min-w-[112px] items-center justify-center gap-1.5 rounded-md border px-4 text-sm font-semibold transition-colors disabled:cursor-not-allowed"
                :class="processSubmitButtonClass(activeProcessMeta.tone)"
                :disabled="processSaving"
              >
                <Loader2 v-if="processSaving" class="h-4 w-4 animate-spin" aria-hidden="true" />
                <Send v-else class="h-4 w-4" aria-hidden="true" />
                {{ processSaving ? '提交中...' : activeProcessMeta.submitLabel }}
              </button>
            </div>
          </footer>
        </form>
      </section>
    </div>
  </Teleport>

  <PlatformFeedbackDrawer
    :open="createOpen"
    :app-id="APP_ID"
    :source-id="sourceId"
    :z-index="createLayerZIndex"
    @update:open="handleCreateOpenChange"
    @created="handleCreated"
  />
</template>

<style scoped>
.a1-feedback-rich-content :deep(p) {
  margin: 0 0 0.55rem;
}

.a1-feedback-rich-content :deep(p:last-child) {
  margin-bottom: 0;
}

.a1-feedback-rich-content :deep(ul),
.a1-feedback-rich-content :deep(ol) {
  margin: 0.4rem 0;
  padding-left: 1.25rem;
}

.a1-feedback-rich-content :deep(img) {
  display: block;
  max-width: 100%;
  max-height: 420px;
  margin: 0.6rem 0;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  object-fit: contain;
}

.a1-feedback-rich-content :deep(a) {
  color: #2563eb;
  text-decoration: underline;
  text-underline-offset: 2px;
}
</style>
