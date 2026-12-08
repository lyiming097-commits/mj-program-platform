<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, shallowRef, useTemplateRef, watch } from "vue";
import { Download, Eye, FileText, Trash2, UploadCloud } from "@lucide/vue";

import { useAttachmentUrls } from "@/composables/useAttachmentUrls";
import { attachmentKey, formatAttachmentSize, isPdfAttachment } from "@/utils/attachmentFiles";

const props = defineProps({
  readonly: { type: Boolean, default: false },
  uploadZone: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  title: { type: String, required: true },
  hint: { type: String, default: "" },
  uploadLabel: { type: String, default: "上传文件" },
  accept: { type: String, default: ".pdf,.ofd,.jpg,.jpeg,.png,.xls,.xlsx" },
  required: { type: Boolean, default: false },
  showFileDetails: Boolean,
  validateAdditions: { type: Function, default: null },
});

const emit = defineEmits(["preview", "dialog-change"]);
const files = defineModel({ type: Array, default: () => [] });
const removeTarget = shallowRef(null);
const removalDialog = useTemplateRef("removalDialog");
const fileInput = useTemplateRef("fileInput");
const pasteZone = useTemplateRef("pasteZone");
const selected = shallowRef(false);
const dragging = shallowRef(false);
const uploadMessage = shallowRef("");
const checkingFiles = shallowRef(false);
const uploadDisabled = computed(() => props.readonly || props.disabled || checkingFiles.value);
let removalFocus, removalFallback;
let disposed = false;

watch(uploadDisabled, disabled => {
  if (disabled) { selected.value = false; dragging.value = false; }
});

function handleRemovalKeydown(event) {
  if (removeTarget.value === null) return;
  if (event.key === "Escape") { event.preventDefault(); event.stopImmediatePropagation(); cancelRemove(); return; }
  if (event.key !== "Tab") return;
  const buttons = [...(removalDialog.value?.querySelectorAll("button") || [])];
  const first = buttons[0], last = buttons.at(-1), active = document.activeElement;
  if (event.shiftKey && (active === first || !removalDialog.value?.contains(active))) { event.preventDefault(); last?.focus(); }
  else if (!event.shiftKey && (active === last || !removalDialog.value?.contains(active))) { event.preventDefault(); first?.focus(); }
}
watch(removeTarget, async target => {
  emit("dialog-change", target !== null);
  if (!window.matchMedia("(min-width: 768px)").matches) return;
  if (target !== null) {
    removalFocus = document.activeElement;
    removalFallback = removalFocus?.closest(".platform-detail-drawer-panel")?.querySelector('[aria-label="关闭费用明细详情"]');
    window.addEventListener("keydown", handleRemovalKeydown, true);
    await nextTick();
    if (removeTarget.value !== null) removalDialog.value?.querySelector("button")?.focus();
  } else {
    window.removeEventListener("keydown", handleRemovalKeydown, true);
    const focusTarget = removalFocus?.isConnected ? removalFocus : removalFallback;
    removalFocus = removalFallback = null;
    await nextTick();
    if (focusTarget?.isConnected && !focusTarget.closest("[inert]")) focusTarget.focus({ preventScroll: true });
  }
});
onBeforeUnmount(() => {
  disposed = true;
  window.removeEventListener("keydown", handleRemovalKeydown, true);
  if (removeTarget.value !== null) emit("dialog-change", false);
});
const { downloadUrl, isImageAttachment, previewUrl } = useAttachmentUrls();
const imageFiles = computed(() => files.value.map((file, index) => ({ file, index })).filter(({ file }) => file.available !== false && isImageAttachment(file)));
const otherFiles = computed(() => files.value.map((file, index) => ({ file, index })).filter(({ file }) => file.available === false || !isImageAttachment(file)));

function fileSummary(file) {
  return { name: file.name, size: file.size, type: file.type || "application/octet-stream", lastModified: file.lastModified, file };
}

async function addFiles(selected) {
  if (uploadDisabled.value) return;
  const incoming = Array.from(selected || []);
  const extensions = props.accept.toLowerCase().split(",").map(value => value.trim());
  const supported = props.uploadZone ? incoming.filter(file => extensions.some(extension => file.name.toLowerCase().endsWith(extension))) : incoming;
  uploadMessage.value = supported.length !== incoming.length ? `部分文件格式不支持，${props.hint}` : "";
  const additions = supported.map(fileSummary);
  if (!additions.length) return;
  const previous = files.value;
  if (props.validateAdditions) {
    checkingFiles.value = true;
    try {
      const error = await props.validateAdditions(additions, previous);
      if (disposed || files.value !== previous) return;
      if (error) { uploadMessage.value = error; return; }
    } catch (error) {
      if (!disposed) uploadMessage.value = error instanceof Error ? error.message : "票种核对失败，请重试";
      return;
    } finally {
      checkingFiles.value = false;
    }
  }
  if (!uploadDisabled.value) files.value = [...previous, ...additions];
}

function selectUploadZone() {
  if (uploadDisabled.value) return;
  pasteZone.value?.focus();
  selected.value = true;
  uploadMessage.value = "";
}

function handlePaste(event) {
  if (!props.uploadZone || !selected.value || uploadDisabled.value) return;
  const entries = Array.from(event.clipboardData?.items || []);
  const images = entries.length
    ? entries.filter(entry => entry.kind === "file" && entry.type.startsWith("image/")).map(entry => entry.getAsFile()).filter(Boolean)
    : Array.from(event.clipboardData?.files || []).filter(file => file.type.startsWith("image/"));
  if (!images.length) { uploadMessage.value = "剪贴板中没有图片，请复制图片后重试"; return; }
  event.preventDefault();
  event.stopPropagation();
  const supported = images.filter(file => ["image/png", "image/jpeg"].includes(file.type));
  const stamp = Date.now();
  addFiles(supported.map((file, index) => new File([file], `剪贴板图片-${stamp}-${index + 1}.${file.type === "image/jpeg" ? "jpg" : "png"}`, { type: file.type })));
  if (supported.length !== images.length) uploadMessage.value = "部分图片格式不支持，请使用 PNG 或 JPG 图片";
}

function handleDrop(event) {
  dragging.value = false;
  if (uploadDisabled.value) return;
  addFiles(event.dataTransfer?.files);
}

function removeFile(index) {
  if (uploadDisabled.value) return;
  files.value = files.value.filter((_file, fileIndex) => fileIndex !== index);
}

function requestRemove(index) { if (!uploadDisabled.value) removeTarget.value = index; }
function cancelRemove() { removeTarget.value = null; }
function confirmRemove() {
  if (removeTarget.value !== null) removeFile(removeTarget.value);
  removeTarget.value = null;
}
</script>

<template>
  <section class="min-w-0 border-t border-slate-100 pt-3" :aria-label="title">
    <header v-if="!uploadZone || readonly" class="flex items-start justify-between gap-3">
      <div class="min-w-0"><h4 class="text-xs font-semibold text-slate-700">{{ title }}<span v-if="required && !readonly" class="ml-1 text-rose-500">*</span></h4><p v-if="readonly && !files.length" class="mt-1 text-xs text-slate-400">暂无附件</p><p v-if="!readonly && hint && !files.length" class="mt-1 text-xs text-slate-400">{{ hint }}</p></div>
      <template v-if="!readonly">
        <button type="button" class="expense-button-dashed h-8 min-h-8 shrink-0 px-3" :disabled="uploadDisabled" @click="fileInput?.click()"><UploadCloud class="h-3.5 w-3.5" aria-hidden="true" />{{ uploadLabel }}</button>
        <input ref="fileInput" class="hidden" type="file" :accept="accept" :disabled="uploadDisabled" multiple @change="addFiles($event.target.files); $event.target.value = ''" />
      </template>
    </header>

    <div v-else class="expense-attachment-upload" :class="{ 'is-selected': selected, 'is-dragging': dragging, 'is-disabled': uploadDisabled }"
      @click.self="selectUploadZone" @dragenter.prevent="dragging = !uploadDisabled" @dragover.prevent="dragging = !uploadDisabled" @dragleave.prevent="dragging = false" @drop.prevent.stop="handleDrop">
      <button ref="pasteZone" type="button" class="expense-attachment-paste" :aria-label="`${title}上传区域`" :aria-pressed="selected" :disabled="uploadDisabled" :aria-busy="disabled"
        @click="selectUploadZone" @focus="selected = !uploadDisabled" @blur="selected = false" @keydown.esc.stop.prevent="$event.currentTarget.blur()" @paste="handlePaste">
        <UploadCloud class="h-5 w-5 shrink-0 text-blue-600" aria-hidden="true" />
        <span class="min-w-0"><strong class="block text-xs font-semibold text-slate-700">{{ title }}<span v-if="required" class="ml-1 text-rose-500">*</span></strong>
          <span class="mt-1 block text-xs text-blue-600">{{ disabled ? '正在识别票据，请稍候' : selected ? '已选中，按 Ctrl+V 粘贴图片（Mac：⌘V）' : '拖拽文件到这里，或点击选中后按 Ctrl+V 粘贴图片' }}</span>
          <small class="mt-1 block text-xs text-slate-500">{{ hint }}</small>
        </span>
      </button>
      <div class="expense-attachment-upload-actions">
        <button type="button" class="expense-button-dashed" :disabled="uploadDisabled" @click="fileInput?.click()"><UploadCloud class="h-3.5 w-3.5" aria-hidden="true" />从本地上传</button>
        <slot name="upload-actions" />
      </div>
      <input ref="fileInput" class="hidden" type="file" :accept="accept" :disabled="uploadDisabled" multiple @change="addFiles($event.target.files); $event.target.value = ''" />
    </div>
    <p v-if="!readonly && (checkingFiles || uploadMessage)" role="status" class="mt-2 text-xs text-amber-700">{{ checkingFiles ? '正在核对票种…' : uploadMessage }}</p>

    <div v-if="imageFiles.length" class="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-4" :class="{ 'expense-attachment-thumbnails--readonly': readonly }">
      <article v-for="({ file, index: fileIndex }) in imageFiles" :key="attachmentKey(file, fileIndex)" class="group relative min-w-0">
        <button type="button" class="block aspect-[4/3] w-full overflow-hidden rounded-md border border-slate-200 bg-slate-100" :aria-label="`查看大图：${file.name}`" @click="emit('preview', file)"><img class="h-full w-full object-cover transition-transform group-hover:scale-105" :src="previewUrl(file)" :alt="file.name" /></button>
        <p class="mt-1 truncate text-[11px] text-slate-500" :title="file.name">{{ file.name }}</p>
        <div class="absolute right-1 top-1 flex gap-1 opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100"><a class="expense-icon-button h-7 w-7 bg-white/95" :href="downloadUrl(file)" :download="file.name" :aria-label="`下载：${file.name}`" @click.stop><Download class="h-3.5 w-3.5" /></a><button v-if="!readonly" type="button" class="expense-icon-button h-7 w-7 bg-white/95 text-rose-500" :disabled="disabled" :aria-label="`移除：${file.name}`" @click="requestRemove(fileIndex)"><Trash2 class="h-3.5 w-3.5" /></button></div>
      </article>
    </div>

    <ul v-if="otherFiles.length" class="mt-3 space-y-1.5">
      <li v-for="({ file, index: fileIndex }) in otherFiles" :key="attachmentKey(file, fileIndex)" class="flex min-w-0 items-center gap-2 rounded-md bg-slate-50 px-2.5 py-2">
        <FileText class="h-4 w-4 shrink-0 text-slate-400" />
        <span class="min-w-0 flex-1">
          <template v-if="isPdfAttachment(file) && file.available !== false">
            <button type="button" class="hidden w-full truncate text-left text-xs font-medium text-blue-600 underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-blue-500 md:block" :title="file.name" :aria-label="`预览 PDF：${file.name}`" @click="emit('preview', file)">{{ file.name }}</button>
            <strong class="block truncate text-xs font-medium text-slate-700 md:hidden" :title="file.name">{{ file.name }}</strong>
          </template>
          <strong v-else class="block truncate text-xs font-medium text-slate-700" :title="file.name">{{ file.name }}</strong>
          <small class="text-[11px]" :class="file.available === false ? 'text-amber-600' : 'text-slate-400'">{{ file.available === false ? (readonly ? "文件缺失" : "文件缺失，请移除后重新上传") : formatAttachmentSize(file.size) }}</small>
        </span>
        <span v-if="file.available !== false && (showFileDetails || isPdfAttachment(file))" class="shrink-0" :class="{ 'hidden md:block': !showFileDetails }">
          <button type="button" class="expense-icon-button h-7 w-7" :title="showFileDetails ? '查看文件' : '预览'" :aria-label="`${showFileDetails ? '查看文件' : '预览附件'}：${file.name}`" @click="emit('preview', file)"><Eye class="h-3.5 w-3.5" aria-hidden="true" /></button>
        </span>
        <a v-if="downloadUrl(file)" class="expense-icon-button h-7 w-7" :href="downloadUrl(file)" :download="file.name" :aria-label="`下载：${file.name}`"><Download class="h-3.5 w-3.5" /></a>
        <button v-if="!readonly" type="button" class="expense-icon-button h-7 w-7 text-rose-500" :disabled="disabled" :aria-label="`移除：${file.name}`" @click="requestRemove(fileIndex)"><Trash2 class="h-3.5 w-3.5" /></button>
      </li>
    </ul>
  </section>
  <Teleport to="body"><div v-if="removeTarget !== null" class="fixed inset-0 z-[205] flex items-center justify-center bg-slate-950/35 p-4" v-backdrop-dismiss="cancelRemove"><section ref="removalDialog" class="w-full max-w-sm rounded-lg bg-white p-5 shadow-xl" role="dialog" aria-modal="true" aria-label="确认移除附件" @click.stop><h2 class="text-base font-bold text-slate-900">移除这个附件？</h2><p class="mt-2 text-sm text-slate-500">移除后不会再随本条费用提交。</p><footer class="mt-5 flex justify-end gap-2"><button type="button" class="expense-button-secondary" @click="cancelRemove">取消</button><button type="button" class="expense-button-warning" @click="confirmRemove">确认移除</button></footer></section></div></Teleport>
</template>

<style scoped>
.expense-attachment-thumbnails--readonly { grid-template-columns: repeat(auto-fill, minmax(min(100%, 120px), 1fr)); }
.expense-attachment-upload { --upload-gap: 12px; display: flex; flex-wrap: wrap; align-items: center; gap: var(--upload-gap); border: 1px dashed var(--color-blue-300); border-radius: 8px; padding: var(--upload-gap); background: var(--color-blue-50); }
.expense-attachment-upload.is-selected, .expense-attachment-upload.is-dragging { border-color: var(--color-blue-600); outline: 2px solid var(--color-blue-500); outline-offset: 2px; }
.expense-attachment-upload.is-disabled { border-color: var(--color-slate-300); background: var(--color-slate-50); }
.expense-attachment-paste { display: flex; flex: 1 1 260px; min-width: 0; align-items: center; gap: var(--upload-gap); text-align: left; outline: none; }
.expense-attachment-paste span { overflow-wrap: anywhere; }
.expense-attachment-upload-actions { display: flex; flex-wrap: wrap; gap: var(--upload-gap); margin-left: auto; }
</style>
