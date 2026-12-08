<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  AlignLeft,
  CalendarDays,
  CheckCircle2,
  Clock3,
  Download,
  FileQuestion,
  FileVideo,
  FileText,
  History,
  LoaderCircle,
  Pencil,
  RotateCcw,
  Save,
  Star,
  Tag,
  Trash2,
  X,
  XCircle,
} from "@lucide/vue";
import { PlatformDetailDrawer, PlatformImagePreviewDialog } from "@platform-ui";

import { apiDelete, apiGet, apiPost } from "@/api";
import ConfirmDialog from "@/components/feedback/ConfirmDialog.vue";
import FeedbackFormPage from "@/components/feedback/FeedbackFormPage.vue";
import FeedbackHistoryDrawer from "@/components/feedback/FeedbackHistoryDrawer.vue";
import FeedbackProcessPanel from "@/components/feedback/FeedbackProcessPanel.vue";
import FeedbackDeadlineExtensionPanel from "@/components/feedback/FeedbackDeadlineExtensionPanel.vue";
import { API_BASE_URL } from "@/config";
import {
  formatDate,
  formatDateTime,
  normalizeFeedbackItem,
  sanitizeRichHtml,
} from "@/lib/feedback";
import { useRichTextImagePreview } from "@/lib/rich-text-image-preview";

const props = defineProps({
  itemId: { type: [Number, String], required: true },
  editing: { type: Boolean, default: false },
  includeDeleted: { type: Boolean, default: false },
  suspended: { type: Boolean, default: false },
});

const emit = defineEmits([
  "back",
  "cancel-edit",
  "deleted",
  "restored",
  "deleting-change",
  "dirty-change",
  "edit",
  "partial-save-change",
  "saved",
  "saving-change",
  "follow-changed",
  "workflow-changed",
  "ready-change",
]);

const item = ref(null);
const loading = ref(true);
const errorMessage = ref("");
const notFound = ref(false);
const deleteOpen = ref(false);
const purgeOpen = ref(false);
const historyOpen = ref(false);
const deleting = ref(false);
const restoring = ref(false);
const purging = ref(false);
const followSaving = ref(false);
const actionError = ref("");
const editFormRef = ref(null);
const editReady = ref(false);
const editDirty = ref(false);
const editSaving = ref(false);
const processDirty = ref(false);
const processSaving = ref(false);
const processActionOpen = ref(false);
const extensionDirty = ref(false), extensionSaving = ref(false), extensionOpen = ref(false);
const desktopViewport = window.matchMedia("(min-width: 768px)").matches;
const acceptanceDialogOpen = ref(false);
const {
  richTextRootRef: detailRichTextRef,
  previewSource,
  handleImageClick,
  handleImageKeydown,
  closePreview,
} = useRichTextImagePreview();
let requestSequence = 0;
let deleteSequence = 0;
let followSequence = 0;
let disposed = false;

const safeDetailHtml = computed(() => sanitizeRichHtml(item.value?.detailHtml || ""));
const videoAttachments = computed(() => (
  (Array.isArray(item.value?.attachments) ? item.value.attachments : [])
    .filter((attachment) => (
      String(attachment?.attachmentType || "").toLowerCase() === "video"
      || String(attachment?.mimeType || "").toLowerCase().startsWith("video/")
    ))
));
const drawerTitle = computed(() => item.value?.title || (props.editing ? "编辑提议" : "提议详情"));

function normalizeFollowableFeedbackItem(value) {
  const normalized = normalizeFeedbackItem(value);
  return {
    ...normalized,
    isFollowed: value?.isFollowed === true,
    followUnread: value?.followUnread === true,
    followedAt: String(value?.followedAt || "").trim(),
    followReadAt: String(value?.followReadAt || "").trim(),
  };
}

function attachmentUrl(attachment, download = false) {
  const raw = String(
    download
      ? attachment?.downloadUrl || attachment?.contentUrl
      : attachment?.contentUrl || attachment?.downloadUrl,
  ).trim();
  if (!raw) return "";
  try {
    const url = new URL(raw, API_BASE_URL || window.location.origin);
    if (props.includeDeleted && url.pathname.includes("/api/feedback/attachments/")) {
      url.searchParams.set("includeDeleted", "1");
    }
    return ["http:", "https:"].includes(url.protocol) ? url.toString() : "";
  } catch {
    return "";
  }
}

async function loadItem() {
  const sequence = ++requestSequence;
  loading.value = true;
  errorMessage.value = "";
  actionError.value = "";
  notFound.value = false;
  try {
    const data = await apiGet(`/api/feedback/items/${props.itemId}`, {
      includeDeleted: props.includeDeleted ? 1 : undefined,
    });
    if (sequence !== requestSequence) return;
    item.value = normalizeFollowableFeedbackItem(data?.item || {});
    if (!item.value.id) throw new Error("详情数据格式错误");
  } catch (error) {
    if (sequence !== requestSequence) return;
    item.value = null;
    notFound.value = Number(error?.status || 0) === 404;
    errorMessage.value = notFound.value
      ? "这条提议不存在或已被删除"
      : error instanceof Error ? error.message : "提议详情加载失败";
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}

function closePage() {
  if (deleting.value || restoring.value || purging.value || followSaving.value || deleteOpen.value || purgeOpen.value || editSaving.value || processSaving.value || extensionSaving.value) return;
  emit("back");
}

async function toggleFollow() {
  if (!item.value?.id || item.value.deleted || followSaving.value) return;
  const sequence = ++followSequence;
  const wasFollowed = item.value.isFollowed;
  followSaving.value = true;
  emitCombinedFormState();
  actionError.value = "";
  try {
    const data = wasFollowed
      ? await apiDelete(`/api/feedback/items/${item.value.id}/follow`)
      : await apiPost(`/api/feedback/items/${item.value.id}/follow`);
    if (disposed || sequence !== followSequence) return;
    const follow = data?.follow || {};
    item.value = {
      ...item.value,
      isFollowed: follow.isFollowed === true,
      followUnread: follow.followUnread === true,
      followedAt: String(follow.followedAt || "").trim(),
      followReadAt: String(follow.followReadAt || "").trim(),
    };
    emit("follow-changed", item.value);
  } catch (error) {
    if (disposed || sequence !== followSequence) return;
    actionError.value = error instanceof Error
      ? error.message
      : wasFollowed ? "取消关注失败" : "关注失败";
  } finally {
    if (!disposed && sequence === followSequence) {
      followSaving.value = false;
      emitCombinedFormState();
    }
  }
}

function requestDelete() {
  if (!item.value?.canDelete || deleting.value) return;
  actionError.value = "";
  deleteOpen.value = true;
}

function requestPurge() {
  if (!item.value?.canPurge || purging.value) return;
  actionError.value = "";
  purgeOpen.value = true;
}

async function restoreItem() {
  if (!item.value?.canRestore || restoring.value) return;
  restoring.value = true;
  actionError.value = "";
  try {
    await apiPost(`/api/feedback/items/${item.value.id}/restore`);
    emit("restored", item.value);
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : "恢复失败";
  } finally {
    restoring.value = false;
  }
}

function openEdit() {
  if (!item.value?.canEdit || deleting.value || processDirty.value || processSaving.value || extensionDirty.value || extensionSaving.value) return;
  emit("edit", item.value.id);
}

function cancelEdit() {
  if (!editSaving.value) emit("cancel-edit");
}

function handleEmbeddedDirtyChange(value) {
  editDirty.value = Boolean(value);
  emitCombinedFormState();
}

function handleEmbeddedSavingChange(value) {
  editSaving.value = Boolean(value);
  emitCombinedFormState();
}

function handleEmbeddedPartialSaveChange(value) {
  emit("partial-save-change", Boolean(value));
}

function handleProcessDirtyChange(value) {
  processDirty.value = Boolean(value);
  emitCombinedFormState();
}

function handleProcessSavingChange(value) {
  processSaving.value = Boolean(value);
  emitCombinedFormState();
}

function handleProcessActionOpenChange(value, action) {
  processActionOpen.value = Boolean(value);
  acceptanceDialogOpen.value = Boolean(value && action === "accepted");
}

function emitCombinedFormState() {
  emit("dirty-change", props.editing ? editDirty.value : processDirty.value || extensionDirty.value);
  emit(
    "saving-change",
    followSaving.value || extensionSaving.value || (props.editing ? editSaving.value : processSaving.value),
  );
}

function handleEmbeddedReadyChange(value) {
  editReady.value = Boolean(value);
}

function submitEdit() {
  if (editSaving.value || !editReady.value) return;
  editFormRef.value?.save?.();
}

function handleEmbeddedSaved(savedItem) {
  requestSequence += 1;
  loading.value = false;
  errorMessage.value = "";
  notFound.value = false;
  editReady.value = false;
  editDirty.value = false;
  item.value = normalizeFollowableFeedbackItem({ ...(item.value || {}), ...(savedItem || {}) });
  emit("saved", item.value);
}

function handleProcessItemUpdated(updatedItem) {
  item.value = normalizeFollowableFeedbackItem({ ...(item.value || {}), ...(updatedItem || {}) });
  emit("workflow-changed", item.value);
}

async function confirmDelete() {
  if (!item.value?.id || !item.value.canDelete || deleting.value) return;
  const sequence = ++deleteSequence;
  deleting.value = true;
  emit("deleting-change", true);
  actionError.value = "";
  try {
    await apiDelete(`/api/feedback/items/${item.value.id}`);
    if (disposed || sequence !== deleteSequence) return;
    deleteOpen.value = false;
    emit("deleted");
  } catch (error) {
    if (disposed || sequence !== deleteSequence) return;
    actionError.value = error instanceof Error ? error.message : "删除失败";
  } finally {
    if (!disposed && sequence === deleteSequence) {
      deleting.value = false;
      emit("deleting-change", false);
    }
  }
}

async function confirmPurge() {
  if (!item.value?.id || !item.value.canPurge || purging.value) return;
  purging.value = true;
  actionError.value = "";
  try {
    await apiDelete(`/api/feedback/items/${item.value.id}/purge`);
    purgeOpen.value = false;
    emit("deleted");
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : "彻底删除失败";
  } finally {
    purging.value = false;
  }
}

function syncDetailDrawerBodyClass(open) {
  document.body.classList.toggle("feedback-detail-drawer-open", Boolean(open));
}

watch([() => props.itemId, () => props.includeDeleted], loadItem);
watch(() => props.editing, () => emitCombinedFormState());
watch([extensionDirty, extensionSaving], emitCombinedFormState);
watch(() => Boolean(props.itemId), syncDetailDrawerBodyClass, { immediate: true });
onMounted(async () => {
  await loadItem();
  await nextTick();
  if (!disposed) emit("ready-change", true);
});
onBeforeUnmount(() => {
  disposed = true;
  requestSequence += 1;
  deleteSequence += 1;
  followSequence += 1;
  syncDetailDrawerBodyClass(false);
  emit("deleting-change", false);
  emit("dirty-change", false);
  emit("saving-change", false);
});

const elevatedDialogOpen = computed(() => acceptanceDialogOpen.value || extensionOpen.value);
defineExpose({ loadItem, requestClose: closePage, acceptanceDialogOpen: elevatedDialogOpen });
</script>

<template>
  <PlatformDetailDrawer
    :open="Boolean(itemId)"
    labelled-by="feedback-detail-title"
    :suspended="suspended || historyOpen || deleteOpen || purgeOpen || processActionOpen || extensionOpen"
    @close="closePage"
  >
    <header class="z-10 shrink-0 border-b border-gray-100 bg-white px-6 py-5 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
      <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
        <div class="flex min-w-0 items-center gap-3">
          <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-blue-100/50 bg-blue-50 shadow-sm">
            <FileText class="h-5 w-5 text-blue-600" />
          </span>
          <div class="min-w-0">
            <div class="flex min-w-0 items-center gap-2">
              <h2 id="feedback-detail-title" class="line-clamp-1 text-lg font-bold leading-tight text-gray-900" :title="drawerTitle">{{ drawerTitle }}</h2>
              <span v-if="item?.deleted" class="rounded-md border border-red-100 bg-red-50 px-2 py-0.5 text-[11px] font-bold text-red-600">回收站</span>
            </div>
          </div>
        </div>
        <div class="flex shrink-0 items-center justify-end gap-1 sm:justify-start">
          <button
            v-if="item?.id && !item.deleted && !editing"
            type="button"
            class="inline-flex h-8 items-center gap-1.5 rounded-lg border bg-white px-3 text-xs font-bold transition-colors disabled:cursor-not-allowed disabled:opacity-60"
            :class="item.isFollowed ? 'border-amber-200 text-amber-700 hover:bg-amber-50' : 'border-gray-200 text-gray-600 hover:bg-gray-50 hover:text-blue-600'"
            :disabled="followSaving || deleting || restoring || purging || processSaving"
            :aria-pressed="item.isFollowed"
            :aria-busy="followSaving"
            @click="toggleFollow"
          >
            <LoaderCircle v-if="followSaving" class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            <Star v-else class="h-3.5 w-3.5" :class="item.isFollowed ? 'fill-current' : ''" aria-hidden="true" />
            {{ followSaving ? (item.isFollowed ? "取消中..." : "关注中...") : (item.isFollowed ? "取消关注" : "关注") }}
          </button>
          <button v-if="item?.id && !editing" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-3 text-xs font-bold text-gray-600 transition-colors hover:bg-gray-50 hover:text-blue-600" @click="historyOpen = true"><History class="h-3.5 w-3.5" />历史记录</button>
          <button type="button" class="-mr-2 rounded-full p-2 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700 disabled:cursor-not-allowed disabled:opacity-50" aria-label="关闭详情" :disabled="followSaving || (editing && editSaving)" @click="closePage"><X class="h-5 w-5" /></button>
        </div>
      </div>

    </header>

    <div class="flex-1 space-y-5 overflow-y-auto p-6 [scrollbar-width:none]">
      <div v-if="loading" class="flex min-h-72 items-center justify-center gap-2 text-sm text-gray-400" role="status"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载详情...</div>
      <section v-else-if="errorMessage" class="flex min-h-72 flex-col items-center justify-center rounded-lg border bg-white px-6 text-center shadow-sm" :class="notFound ? 'border-gray-200' : 'border-red-200'" role="alert">
        <span class="flex h-12 w-12 items-center justify-center rounded-lg bg-gray-100 text-gray-500"><FileQuestion class="h-5 w-5" /></span>
        <h3 class="mt-4 text-base font-semibold text-gray-900">{{ errorMessage }}</h3>
        <button v-if="!notFound" type="button" class="mt-4 inline-flex h-9 items-center gap-2 rounded-md border border-gray-200 bg-white px-3 text-sm font-medium text-gray-600 hover:bg-gray-50" @click="loadItem"><RotateCcw class="h-4 w-4" />重试</button>
      </section>

      <section v-if="item && !loading && !errorMessage" class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm" aria-labelledby="feedback-details-title">
        <div class="mb-5 flex items-center gap-2">
          <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
          <h3 id="feedback-details-title" class="text-[13px] font-semibold text-gray-900">问题详情</h3>
        </div>

        <FeedbackFormPage
          v-if="editing"
          ref="editFormRef"
          :item-id="itemId"
          fields-only
          :suspended="suspended"
          @dirty-change="handleEmbeddedDirtyChange"
          @partial-save-change="handleEmbeddedPartialSaveChange"
          @ready-change="handleEmbeddedReadyChange"
          @saved="handleEmbeddedSaved"
          @saving-change="handleEmbeddedSavingChange"
        />

        <div v-else class="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-4">
          <div class="border-b border-gray-50 py-2 sm:col-span-4">
            <div class="mb-0.5 flex items-center gap-2 text-gray-400"><FileText class="h-3.5 w-3.5" /><p class="text-xs">标题</p></div>
            <p class="min-w-0 break-words text-[15px] font-semibold leading-6 text-blue-600">{{ item.title || "-" }}</p>
          </div>
          <div class="border-b border-gray-50 py-2">
            <div class="mb-0.5 flex items-center gap-2 text-gray-400"><Tag class="h-3.5 w-3.5" /><p class="text-xs">分类</p></div>
            <p class="truncate text-[15px] font-semibold text-gray-800" :title="item.categoryName || '-'">{{ item.categoryName || "-" }}</p>
          </div>
          <div class="border-b border-gray-50 py-2">
            <div class="mb-0.5 flex items-center gap-2 text-gray-400"><Clock3 class="h-3.5 w-3.5" /><p class="text-xs">发起时间</p></div>
            <p class="font-mono text-[15px] font-semibold text-gray-800">{{ formatDate(item.createdAt) }}</p>
          </div>
          <div class="border-b border-gray-50 py-2">
            <div class="mb-0.5 flex items-center gap-2 text-gray-400"><CalendarDays class="h-3.5 w-3.5" /><p class="text-xs">期望完成时间</p></div>
            <p class="font-mono text-[15px] font-semibold text-gray-800">{{ formatDate(item.expectedCompletionDate) }}</p>
          </div>
          <div class="border-b border-gray-50 py-2">
            <div class="mb-0.5 flex items-center gap-2 text-gray-400"><CheckCircle2 class="h-3.5 w-3.5" /><p class="text-xs">实际完成时间</p></div>
            <p class="font-mono text-[15px] font-semibold text-gray-800">{{ formatDate(item.actualCompletionAt) }}</p>
          </div>
          <div class="hidden border-b border-gray-50 py-2 md:block">
            <div class="mb-0.5 flex items-center gap-2 text-gray-400"><CalendarDays class="h-3.5 w-3.5" /><p class="text-xs">预计完成时间</p></div>
            <p class="font-mono text-[15px] font-semibold text-gray-800" data-feedback-estimated-date>{{ formatDate(item.estimatedCompletionDate) }}</p>
          </div>
          <div class="hidden border-b border-gray-50 py-2 md:block">
            <div class="mb-0.5 flex items-center gap-2 text-gray-400"><Clock3 class="h-3.5 w-3.5" /><p class="text-xs">预计延期天数</p></div>
            <p class="text-[15px] font-semibold" :class="item.estimatedDelayDays > 0 ? 'text-amber-700' : 'text-gray-800'" data-feedback-estimated-delay>{{ item.estimatedDelayDays === null ? '-' : `${item.estimatedDelayDays} 天` }}</p>
          </div>
          <div class="hidden border-b border-gray-50 py-2 md:block md:col-span-2">
            <div class="mb-0.5 flex items-center gap-2 text-gray-400"><Clock3 class="h-3.5 w-3.5" /><p class="text-xs">接受时间</p></div>
            <p class="font-mono text-[15px] font-semibold text-gray-800">{{ formatDateTime(item.acceptedAt) }}</p>
          </div>
          <div class="border-b border-gray-50 py-2 sm:col-span-4">
            <div class="mb-1.5 flex items-center justify-between gap-3 text-gray-400">
              <div class="flex min-w-0 items-center gap-2"><FileVideo class="h-3.5 w-3.5 shrink-0" /><p class="text-xs">视频附件</p><span class="font-normal text-[11px] text-gray-400">可选</span></div>
              <span v-if="videoAttachments.length" class="shrink-0 text-[11px] font-normal text-gray-400">{{ videoAttachments.length }} 个</span>
            </div>
            <div v-if="videoAttachments.length" class="feedback-detail-video-attachments">
              <div
                v-for="attachment in videoAttachments"
                :key="attachment.id || attachment.originalName"
                class="feedback-detail-video-item"
              >
                <video
                  v-if="attachmentUrl(attachment)"
                  class="feedback-detail-video-player"
                  controls
                  preload="metadata"
                  playsinline
                  :src="attachmentUrl(attachment)"
                  :aria-label="`播放视频：${attachment.originalName || '视频附件'}`"
                />
                <div class="feedback-detail-video-meta">
                  <div class="min-w-0 flex-1">
                    <p class="truncate text-xs font-semibold text-slate-700" :title="attachment.originalName || '视频附件'">{{ attachment.originalName || "视频附件" }}</p>
                    <p class="mt-0.5 text-[11px] text-slate-400">{{ attachment.attachmentTypeLabel || "视频" }}</p>
                  </div>
                  <a
                    v-if="attachmentUrl(attachment, true)"
                    class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-semibold text-slate-600 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
                    :href="attachmentUrl(attachment, true)"
                    target="_blank"
                    rel="noopener noreferrer"
                    :download="attachment.originalName || undefined"
                    :aria-label="`下载视频：${attachment.originalName || '视频附件'}`"
                  >
                    <Download class="h-3.5 w-3.5" aria-hidden="true" />
                    下载
                  </a>
                </div>
              </div>
            </div>
            <p v-else class="text-sm text-gray-400">未上传</p>
          </div>
          <div class="border-b border-gray-50 py-2 sm:col-span-4">
            <div class="mb-1.5 flex items-center gap-2 text-gray-400"><AlignLeft class="h-3.5 w-3.5" /><p class="text-xs">详情</p></div>
            <div
              v-if="safeDetailHtml"
              ref="detailRichTextRef"
              class="feedback-rich-content break-words text-sm font-medium leading-6 text-gray-700"
              @click="handleImageClick"
              @keydown="handleImageKeydown"
              v-html="safeDetailHtml"
            />
            <p v-else class="text-sm text-gray-400">-</p>
          </div>
        </div>
      </section>

      <FeedbackDeadlineExtensionPanel v-if="desktopViewport && item && !editing && !item.deleted"
        :item="item" :disabled="processDirty || processSaving || processActionOpen"
        :suspended="suspended || historyOpen || deleteOpen || purgeOpen"
        @dirty-change="extensionDirty = $event" @saving-change="extensionSaving = $event"
        @open-change="extensionOpen = $event" @item-updated="handleProcessItemUpdated" />
      <FeedbackProcessPanel
        :suspended="suspended"
        v-if="item"
        :item="item"
        :disabled="editing || item.deleted || extensionOpen || extensionSaving"
        :editing="editing"
        @dirty-change="handleProcessDirtyChange"
        @item-updated="handleProcessItemUpdated"
        @action-open-change="handleProcessActionOpenChange"
        @saving-change="handleProcessSavingChange"
      />
    </div>

    <div v-if="actionError" class="shrink-0 border-t border-red-100 bg-red-50 px-5 py-2 text-center text-xs font-medium text-red-600" role="alert">{{ actionError }}</div>
    <footer v-if="item && (editing || item.canEdit || item.canDelete || item.canRestore || item.canPurge)" class="flex shrink-0 justify-center border-t border-gray-100 bg-white px-6 py-4">
      <div v-if="editing" class="flex items-center justify-center gap-3">
        <button type="button" class="flex items-center gap-1.5 rounded-lg bg-blue-600 px-8 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300 disabled:shadow-none" :disabled="editSaving || !editReady" @click="submitEdit"><LoaderCircle v-if="editSaving" class="h-4 w-4 animate-spin" /><Save v-else class="h-4 w-4" />{{ editSaving ? "保存中..." : "保存" }}</button>
        <button type="button" class="flex items-center gap-1.5 rounded-lg bg-gray-100 px-7 py-1.5 text-[13px] font-bold text-gray-600 transition-all hover:bg-gray-200 disabled:cursor-not-allowed disabled:opacity-60" :disabled="editSaving" @click="cancelEdit"><XCircle class="h-4 w-4" />取消</button>
      </div>
      <div v-else-if="item.deleted" class="flex items-center justify-center gap-3">
        <button v-if="item.canPurge" type="button" class="flex items-center gap-1.5 rounded-lg border border-red-100 bg-white px-5 py-1.5 text-[13px] font-bold text-red-500 transition-all hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60" :disabled="purging || restoring" @click="requestPurge"><Trash2 class="h-3.5 w-3.5" />彻底删除</button>
        <button v-if="item.canRestore" type="button" class="flex items-center gap-1.5 rounded-lg bg-blue-600 px-8 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300 disabled:shadow-none" :disabled="purging || restoring" @click="restoreItem"><LoaderCircle v-if="restoring" class="h-4 w-4 animate-spin" /><RotateCcw v-else class="h-4 w-4" />{{ restoring ? "恢复中..." : "恢复" }}</button>
      </div>
      <div v-else class="flex items-center justify-center gap-3">
        <button v-if="item.canDelete" type="button" class="flex items-center gap-1.5 rounded-lg border border-red-100 bg-white px-5 py-1.5 text-[13px] font-bold text-red-500 transition-all hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60" :disabled="deleting" @click="requestDelete"><Trash2 class="h-3.5 w-3.5" />{{ deleting ? "删除中..." : "删除" }}</button>
        <button v-if="item.canEdit" type="button" class="flex items-center gap-1.5 rounded-lg bg-blue-600 px-7 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300 disabled:shadow-none" :disabled="deleting || processDirty || processSaving" :title="processDirty ? '请先保存或取消当前处理记录' : ''" @click="openEdit"><Pencil class="h-3.5 w-3.5" />编辑</button>
      </div>
    </footer>
    <FeedbackHistoryDrawer :open="historyOpen" :item-id="item?.id || itemId" :title="item?.title || '提议记录'" @close="historyOpen = false" />
    <PlatformImagePreviewDialog :open="Boolean(previewSource)" :source="previewSource" @close="closePreview" />
    <ConfirmDialog :open="deleteOpen" title="删除这条提议？" :message="item ? `“${item.title}”删除后将从列表中消失。` : ''" confirm-text="确认删除" :busy="deleting" :error="actionError" @cancel="deleteOpen = false" @confirm="confirmDelete" />
    <ConfirmDialog :open="purgeOpen" title="彻底删除这条提议？" :message="item ? `“${item.title}”删除后无法恢复。` : ''" confirm-text="彻底删除" :busy="purging" :error="actionError" @cancel="purgeOpen = false" @confirm="confirmPurge" />
  </PlatformDetailDrawer>
</template>
