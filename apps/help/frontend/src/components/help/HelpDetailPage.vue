<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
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
  Tag,
  Trash2,
  X,
  XCircle,
} from "@lucide/vue";
import { PlatformDetailDrawer, PlatformImagePreviewDialog } from "@platform-ui";

import { apiDelete, apiGet, apiPost } from "@/api";
import ConfirmDialog from "@/components/help/ConfirmDialog.vue";
import HelpFormPage from "@/components/help/HelpFormPage.vue";
import HelpHistoryDrawer from "@/components/help/HelpHistoryDrawer.vue";
import HelpProcessPanel from "@/components/help/HelpProcessPanel.vue";
import { API_BASE_URL } from "@/config";
import {
  formatDate,
  normalizeHelpItem,
  sanitizeRichHtml,
} from "@/lib/help";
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
  "workflow-changed",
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
const actionError = ref("");
const editFormRef = ref(null);
const editReady = ref(false);
const editDirty = ref(false);
const editSaving = ref(false);
const processDirty = ref(false);
const processSaving = ref(false);
const processActionOpen = ref(false);
const {
  richTextRootRef: detailRichTextRef,
  previewSource,
  handleImageClick,
  handleImageKeydown,
  closePreview,
} = useRichTextImagePreview();
let requestSequence = 0;
let deleteSequence = 0;
let disposed = false;

const safeDetailHtml = computed(() => sanitizeRichHtml(item.value?.detailHtml || ""));
const videoAttachments = computed(() => (
  (Array.isArray(item.value?.attachments) ? item.value.attachments : [])
    .filter((attachment) => (
      String(attachment?.attachmentType || "").toLowerCase() === "video"
      || String(attachment?.mimeType || "").toLowerCase().startsWith("video/")
    ))
));
const drawerTitle = computed(() => item.value?.title || (props.editing ? "编辑求助" : "求助详情"));

function attachmentUrl(attachment, download = false) {
  const raw = String(
    download
      ? attachment?.downloadUrl || attachment?.contentUrl
      : attachment?.contentUrl || attachment?.downloadUrl,
  ).trim();
  if (!raw) return "";
  try {
    const url = new URL(raw, API_BASE_URL || window.location.origin);
    if (props.includeDeleted && url.pathname.includes("/api/help/attachments/")) {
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
    const data = await apiGet(`/api/help/items/${props.itemId}`, {
      includeDeleted: props.includeDeleted ? 1 : undefined,
    });
    if (sequence !== requestSequence) return;
    item.value = normalizeHelpItem(data?.item || {});
    if (!item.value.id) throw new Error("详情数据格式错误");
  } catch (error) {
    if (sequence !== requestSequence) return;
    item.value = null;
    notFound.value = Number(error?.status || 0) === 404;
    errorMessage.value = notFound.value
      ? "这条求助不存在或已被删除"
      : error instanceof Error ? error.message : "求助详情加载失败";
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}

function closePage() {
  if (deleting.value || restoring.value || purging.value || deleteOpen.value || purgeOpen.value || editSaving.value || processSaving.value) return;
  emit("back");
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
    await apiPost(`/api/help/items/${item.value.id}/restore`);
    emit("restored", item.value);
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : "恢复失败";
  } finally {
    restoring.value = false;
  }
}

function openEdit() {
  if (!item.value?.canEdit || deleting.value || processDirty.value || processSaving.value) return;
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

function handleProcessActionOpenChange(value) {
  processActionOpen.value = Boolean(value);
}

function emitCombinedFormState() {
  emit("dirty-change", props.editing ? editDirty.value : processDirty.value);
  emit("saving-change", props.editing ? editSaving.value : processSaving.value);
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
  item.value = normalizeHelpItem({ ...(item.value || {}), ...(savedItem || {}) });
  emit("saved", item.value);
}

function handleProcessItemUpdated(updatedItem) {
  item.value = normalizeHelpItem({ ...(item.value || {}), ...(updatedItem || {}) });
  emit("workflow-changed", item.value);
}

async function confirmDelete() {
  if (!item.value?.id || !item.value.canDelete || deleting.value) return;
  const sequence = ++deleteSequence;
  deleting.value = true;
  emit("deleting-change", true);
  actionError.value = "";
  try {
    await apiDelete(`/api/help/items/${item.value.id}`);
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
    await apiDelete(`/api/help/items/${item.value.id}/purge`);
    purgeOpen.value = false;
    emit("deleted");
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : "彻底删除失败";
  } finally {
    purging.value = false;
  }
}

function handleKeydown(event) {
  if (event.defaultPrevented || props.suspended) return;
  if (event.key === "Escape" && !deleteOpen.value && !purgeOpen.value && !historyOpen.value) {
    event.preventDefault();
    closePage();
  }
}

function syncDetailDrawerBodyClass(open) {
  document.body.classList.toggle("help-detail-drawer-open", Boolean(open));
}

watch([() => props.itemId, () => props.includeDeleted], loadItem);
watch(() => props.editing, () => emitCombinedFormState());
watch(() => Boolean(props.itemId), syncDetailDrawerBodyClass, { immediate: true });
onMounted(() => {
  document.addEventListener("keydown", handleKeydown);
  loadItem();
});
onBeforeUnmount(() => {
  disposed = true;
  requestSequence += 1;
  deleteSequence += 1;
  document.removeEventListener("keydown", handleKeydown);
  syncDetailDrawerBodyClass(false);
  emit("deleting-change", false);
  emit("dirty-change", false);
  emit("saving-change", false);
});

defineExpose({ loadItem });
</script>

<template>
  <PlatformDetailDrawer
    :open="Boolean(itemId)"
    labelled-by="help-detail-title"
    :suspended="suspended || historyOpen || deleteOpen || purgeOpen || processActionOpen"
    @close="closePage"
  >
    <header class="z-10 shrink-0 border-b border-gray-100 bg-white px-6 py-5 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
      <div class="flex items-start justify-between">
        <div class="flex min-w-0 items-center gap-3">
          <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-blue-100/50 bg-blue-50 shadow-sm">
            <FileText class="h-5 w-5 text-blue-600" />
          </span>
          <div class="min-w-0">
            <div class="flex min-w-0 items-center gap-2">
              <h2 id="help-detail-title" class="line-clamp-1 text-lg font-bold leading-tight text-gray-900" :title="drawerTitle">{{ drawerTitle }}</h2>
              <span v-if="item?.deleted" class="rounded-md border border-red-100 bg-red-50 px-2 py-0.5 text-[11px] font-bold text-red-600">回收站</span>
            </div>
          </div>
        </div>
        <div class="flex shrink-0 items-center gap-1">
          <button v-if="item?.id && !editing" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-3 text-xs font-bold text-gray-600 transition-colors hover:bg-gray-50 hover:text-blue-600" @click="historyOpen = true"><History class="h-3.5 w-3.5" />历史记录</button>
          <button type="button" class="-mr-2 rounded-full p-2 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700 disabled:cursor-not-allowed disabled:opacity-50" aria-label="关闭详情" :disabled="editing && editSaving" @click="closePage"><X class="h-5 w-5" /></button>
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

      <section v-if="item && !loading && !errorMessage" class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm" aria-labelledby="help-details-title">
        <div class="mb-5 flex items-center gap-2">
          <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
          <h3 id="help-details-title" class="text-[13px] font-semibold text-gray-900">问题详情</h3>
        </div>

        <HelpFormPage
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
            <div class="mb-0.5 flex items-center gap-2 text-gray-400"><CalendarDays class="h-3.5 w-3.5" /><p class="text-xs">期望解决时间</p></div>
            <p class="font-mono text-[15px] font-semibold text-gray-800">{{ formatDate(item.expectedResolutionDate) }}</p>
          </div>
          <div class="border-b border-gray-50 py-2">
            <div class="mb-0.5 flex items-center gap-2 text-gray-400"><CheckCircle2 class="h-3.5 w-3.5" /><p class="text-xs">实际解决时间</p></div>
            <p class="font-mono text-[15px] font-semibold text-gray-800">{{ formatDate(item.actualResolutionAt) }}</p>
          </div>
          <div class="border-b border-gray-50 py-2 sm:col-span-4">
            <div class="mb-1.5 flex items-center justify-between gap-3 text-gray-400">
              <div class="flex min-w-0 items-center gap-2"><FileVideo class="h-3.5 w-3.5 shrink-0" /><p class="text-xs">视频附件</p><span class="font-normal text-[11px] text-gray-400">可选</span></div>
              <span v-if="videoAttachments.length" class="shrink-0 text-[11px] font-normal text-gray-400">{{ videoAttachments.length }} 个</span>
            </div>
            <div v-if="videoAttachments.length" class="help-detail-video-attachments">
              <div
                v-for="attachment in videoAttachments"
                :key="attachment.id || attachment.originalName"
                class="help-detail-video-item"
              >
                <video
                  v-if="attachmentUrl(attachment)"
                  class="help-detail-video-player"
                  controls
                  preload="metadata"
                  playsinline
                  :src="attachmentUrl(attachment)"
                  :aria-label="`播放视频：${attachment.originalName || '视频附件'}`"
                />
                <div class="help-detail-video-meta">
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
              class="help-rich-content break-words text-sm font-medium leading-6 text-gray-700"
              @click="handleImageClick"
              @keydown="handleImageKeydown"
              v-html="safeDetailHtml"
            />
            <p v-else class="text-sm text-gray-400">-</p>
          </div>
        </div>
      </section>

      <HelpProcessPanel
        v-if="item"
        :item="item"
        :disabled="editing || item.deleted"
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
        <button v-if="item.canEdit" type="button" class="flex items-center gap-1.5 rounded-lg bg-blue-600 px-7 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300 disabled:shadow-none" :disabled="deleting || processDirty || processSaving" :title="processDirty ? '请先保存或取消当前帮助记录' : ''" @click="openEdit"><Pencil class="h-3.5 w-3.5" />编辑</button>
      </div>
    </footer>
    <HelpHistoryDrawer :open="historyOpen" :item-id="item?.id || itemId" :title="item?.title || '求助记录'" @close="historyOpen = false" />
    <PlatformImagePreviewDialog :open="Boolean(previewSource)" :source="previewSource" @close="closePreview" />
    <ConfirmDialog :open="deleteOpen" title="删除这条求助？" :message="item ? `“${item.title}”删除后将从列表中消失。` : ''" confirm-text="确认删除" :busy="deleting" :error="actionError" @cancel="deleteOpen = false" @confirm="confirmDelete" />
    <ConfirmDialog :open="purgeOpen" title="彻底删除这条求助？" :message="item ? `“${item.title}”删除后无法恢复。` : ''" confirm-text="彻底删除" :busy="purging" :error="actionError" @cancel="purgeOpen = false" @confirm="confirmPurge" />
  </PlatformDetailDrawer>
</template>
