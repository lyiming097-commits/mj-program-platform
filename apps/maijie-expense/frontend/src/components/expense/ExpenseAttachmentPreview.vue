<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { Download, FileText, RefreshCw, X } from "@lucide/vue";

import { readAttachmentBlob } from "@/utils/readAttachmentBlob";
import { useAttachmentUrls } from "@/composables/useAttachmentUrls";
import { attachmentKey, formatAttachmentSize, isPdfAttachment } from "@/utils/attachmentFiles";

const ExpensePdfPreview = defineAsyncComponent(() => import("./ExpensePdfPreview.vue"));

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: "附件预览" },
  files: { type: Array, default: () => [] },
  selectedFile: { type: Object, default: null },
});

const emit = defineEmits(["close"]);
const activeFile = shallowRef(null);
const dialogRef = ref(null);
const closeButtonRef = ref(null);
const desktopQuery = typeof window !== "undefined" ? window.matchMedia?.("(min-width: 768px)") : null;
const isDesktop = ref(desktopQuery?.matches || false);
const pdfBlob = shallowRef(null);
const pdfLoading = ref(false);
const pdfError = ref("");
const pdfPageWidth = ref(0);
const downloading = ref(false);
let loadSequence = 0;
let previousFocus = null;
let previousBodyOverflow = "";
let bodyLocked = false;
const { downloadUrl, isImageAttachment, previewUrl } = useAttachmentUrls();
const activePreviewUrl = computed(() => previewUrl(activeFile.value));
const activeIsImage = computed(() => isImageAttachment(activeFile.value) && Boolean(activePreviewUrl.value));
const activeIsPdf = computed(() => isDesktop.value && isPdfAttachment(activeFile.value) && activeFile.value?.available !== false);

watch(
  [() => props.open, () => props.selectedFile, () => props.files],
  ([open, selected, files]) => { activeFile.value = open ? selected || files[0] || null : null; },
  { immediate: true },
);

async function loadPdfFile() {
  const sequence = ++loadSequence;
  pdfBlob.value = null;
  pdfLoading.value = false;
  pdfError.value = "";
  pdfPageWidth.value = 0;
  if (!props.open || !activeIsPdf.value) return;
  const file = activeFile.value;
  pdfLoading.value = true;
  try {
    const blob = await readAttachmentBlob(file);
    if (sequence !== loadSequence || !props.open) return;
    pdfBlob.value = blob;
  } catch (error) {
    if (sequence === loadSequence && props.open) pdfError.value = error.message || "附件读取失败，请重试";
  } finally {
    if (sequence === loadSequence) pdfLoading.value = false;
  }
}

async function downloadPdf() {
  if (!pdfBlob.value || downloading.value) return;
  downloading.value = true;
  try {
    const url = URL.createObjectURL(pdfBlob.value);
    try {
      const link = document.createElement("a");
      link.href = url;
      link.download = activeFile.value.name || "票据.pdf";
      link.click();
    } finally {
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
  } finally {
    downloading.value = false;
  }
}

function handleKeydown(event) {
  if (!props.open || !isDesktop.value) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    emit("close");
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = [...(dialogRef.value?.querySelectorAll("button:not(:disabled), a[href]") || [])]
    .filter(element => element.getClientRects().length > 0);
  const first = focusable[0], last = focusable.at(-1);
  if (!first) return;
  if (event.shiftKey && (document.activeElement === first || !dialogRef.value.contains(document.activeElement))) {
    event.preventDefault(); last.focus();
  } else if (!event.shiftKey && (document.activeElement === last || !dialogRef.value.contains(document.activeElement))) {
    event.preventDefault(); first.focus();
  }
}

function releaseDialog() {
  if (!bodyLocked) return;
  window.removeEventListener("keydown", handleKeydown, true);
  document.body.style.overflow = previousBodyOverflow;
  bodyLocked = false;
  const focusTarget = previousFocus;
  previousFocus = null;
  nextTick(() => { if (focusTarget?.isConnected) focusTarget.focus?.(); });
}

watch([() => props.open, activeFile, isDesktop], loadPdfFile, { immediate: true });
watch([() => props.open, isDesktop], async ([open, desktop]) => {
  if (open && desktop && !bodyLocked) {
    previousFocus = document.activeElement;
    previousBodyOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    bodyLocked = true;
    window.addEventListener("keydown", handleKeydown, true);
    await nextTick();
    if (props.open && isDesktop.value) closeButtonRef.value?.focus();
  } else if (!open || !desktop) releaseDialog();
}, { immediate: true });

function updateDesktop(event) { isDesktop.value = event.matches; }
desktopQuery?.addEventListener("change", updateDesktop);
onBeforeUnmount(() => {
  loadSequence += 1;
  pdfBlob.value = null;
  desktopQuery?.removeEventListener("change", updateDesktop);
  releaseDialog();
});
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-[220] flex items-center justify-center bg-slate-950/55 p-4" v-backdrop-dismiss="() => emit('close')">
      <section ref="dialogRef" class="expense-attachment-preview flex max-h-[90dvh] w-full max-w-4xl flex-col overflow-hidden rounded-lg bg-white shadow-2xl" :class="{ 'expense-attachment-preview--pdf': activeIsPdf }" :style="activeIsPdf && pdfPageWidth ? { '--pdf-page-width': `${pdfPageWidth}px` } : null" role="dialog" aria-modal="true" :aria-label="title" @click.stop>
        <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-4 py-3"><div class="min-w-0"><h2 class="truncate text-sm font-bold text-slate-900">{{ title }}</h2><p v-if="activeFile" class="mt-0.5 truncate text-xs text-slate-400">{{ activeFile.name }}</p></div><div class="flex shrink-0 gap-2"><button v-if="activeIsPdf" type="button" class="expense-icon-button" :disabled="!pdfBlob || downloading" aria-label="下载当前附件" @click="downloadPdf"><Download class="h-4 w-4" /></button><a v-else-if="activeFile && downloadUrl(activeFile)" class="expense-icon-button" :href="downloadUrl(activeFile)" :download="activeFile.name" aria-label="下载当前附件"><Download class="h-4 w-4" /></a><button ref="closeButtonRef" type="button" class="expense-icon-button" aria-label="关闭附件预览" @click="emit('close')"><X class="h-4 w-4" /></button></div></header>

        <div class="expense-attachment-preview-body min-h-0 flex-1 overflow-auto bg-slate-100 p-4" :aria-busy="pdfLoading">
          <template v-if="activeIsPdf">
            <p v-if="pdfLoading" class="expense-pdf-status" role="status">正在读取 PDF…</p>
            <div v-else-if="pdfError" class="expense-pdf-status" role="alert"><strong>附件读取失败</strong><span>{{ pdfError }}</span><button type="button" class="expense-button-secondary" @click="loadPdfFile"><RefreshCw class="h-4 w-4" />重新加载</button></div>
            <ExpensePdfPreview v-else-if="pdfBlob" :blob="pdfBlob" :name="activeFile.name" @page-width="pdfPageWidth = $event" />
          </template>
          <div v-else-if="activeFile && activeIsImage" class="flex min-h-[260px] items-center justify-center"><img class="max-h-[65dvh] max-w-full object-contain" :src="activePreviewUrl" :alt="activeFile.name" /></div>
          <div v-else-if="activeFile" class="flex min-h-[260px] flex-col items-center justify-center text-center"><FileText class="h-12 w-12 text-slate-300" /><strong class="mt-3 max-w-full break-all text-sm text-slate-700">{{ activeFile.name }}</strong><span class="mt-1 text-xs" :class="activeFile.available === false ? 'text-amber-600' : 'text-slate-400'">{{ activeFile.available === false ? "文件缺失，请重新上传" : formatAttachmentSize(activeFile.size) }}</span><a v-if="downloadUrl(activeFile)" class="expense-button-primary mt-4" :href="downloadUrl(activeFile)" :download="activeFile.name"><Download class="h-4 w-4" />下载文件</a></div>
          <div v-else class="flex min-h-[260px] items-center justify-center text-sm text-slate-400">暂无附件</div>
        </div>

        <ul v-if="files.length > 1" class="flex shrink-0 gap-2 overflow-x-auto border-t border-slate-200 bg-white p-3">
          <li v-for="(file, index) in files" :key="attachmentKey(file, index)" class="shrink-0"><button type="button" class="flex h-14 w-44 items-center gap-2 rounded-md border px-2 text-left" :class="activeFile === file ? 'border-blue-500 bg-blue-50' : 'border-slate-200 hover:bg-slate-50'" @click="activeFile = file"><img v-if="isImageAttachment(file) && previewUrl(file)" class="h-10 w-10 shrink-0 rounded object-cover" :src="previewUrl(file)" :alt="file.name" /><FileText v-else class="h-8 w-8 shrink-0 text-slate-400" /><span class="min-w-0"><strong class="block truncate text-xs text-slate-700">{{ file.name }}</strong><small class="text-[11px]" :class="file.available === false ? 'text-amber-600' : 'text-slate-400'">{{ file.available === false ? "文件缺失" : formatAttachmentSize(file.size) }}</small></span></button></li>
        </ul>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
@media (min-width: 768px) {
  .expense-attachment-preview--pdf { width: min(1180px, calc(100vw - 32px), max(320px, calc(var(--pdf-page-width, 1148px) + 32px))); max-width: none; height: min(90dvh, 860px); }
  .expense-attachment-preview--pdf .expense-attachment-preview-body { display: grid; overflow: hidden; padding: 0; place-items: center; background: #111827; }
  .expense-pdf-status { display: flex; flex-direction: column; align-items: center; gap: 12px; padding: 24px; color: #e2e8f0; font-size: 13px; text-align: center; }
}
</style>
