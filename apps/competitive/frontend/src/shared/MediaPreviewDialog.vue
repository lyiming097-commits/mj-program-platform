<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { Download, FileQuestion, RefreshCw, X } from "lucide-vue-next";

import { downloadProtectedMedia, fetchProtectedMedia } from "@/features/competitiveApi";
const PdfPreview = defineAsyncComponent(() => import("@/shared/PdfPreview.vue"));

const props = defineProps({
  open: { type: Boolean, default: false },
  media: { type: Object, default: null },
  mobile: { type: Boolean, default: false },
});
const emit = defineEmits(["close", "notify"]);
const dialogRef = ref(null);
const closeButtonRef = ref(null);
const loading = shallowRef(false);
const downloading = shallowRef(false);
const error = shallowRef("");
const objectUrl = shallowRef("");
const pdfBlob = shallowRef(null);
const pdfPageWidth = ref(0);
const imageAspectRatio = ref(0);
const imageDialogWidth = ref(0);
const resolvedType = shallowRef("");
let loadSequence = 0;
let previousFocus = null;
let previousBodyOverflow = "";
let bodyLocked = false;

const name = computed(() => String(props.media?.name || "图片预览"));
const sourceUrl = computed(() => String(props.media?.previewUrl || ""));
const declaredType = computed(() => String(props.media?.type || "").split(";", 1)[0].toLowerCase());
const extension = computed(() => name.value.toLowerCase().match(/\.([^.]+)$/)?.[1] || "");
const kind = computed(() => {
  const type = resolvedType.value || declaredType.value;
  if (type.startsWith("image/") || ["avif", "bmp", "gif", "jpeg", "jpg", "png", "svg", "webp"].includes(extension.value)) return "image";
  if (type === "application/pdf" || extension.value === "pdf") return "pdf";
  if (type.startsWith("video/")) return "video";
  if (type.startsWith("audio/")) return "audio";
  return "unsupported";
});
const titleId = computed(() => `media-preview-${String(props.media?.id || "current")}-title`);
const dialogStyle = computed(() => {
  if (kind.value === "pdf" && pdfPageWidth.value) return { "--pdf-page-width": `${pdfPageWidth.value}px` };
  if (kind.value === "image" && imageDialogWidth.value) return { "--image-dialog-width": `${imageDialogWidth.value}px` };
  return null;
});

function revokeObjectUrl() {
  if (objectUrl.value) URL.revokeObjectURL(objectUrl.value);
  objectUrl.value = "";
  pdfBlob.value = null;
}

async function load() {
  const sequence = ++loadSequence;
  revokeObjectUrl();
  pdfPageWidth.value = 0;
  imageAspectRatio.value = 0;
  imageDialogWidth.value = 0;
  resolvedType.value = "";
  error.value = "";
  if (!props.open || !sourceUrl.value) return;
  loading.value = true;
  try {
    const blob = await fetchProtectedMedia(sourceUrl.value);
    if (sequence !== loadSequence || !props.open) return;
    resolvedType.value = String(blob.type || "").split(";", 1)[0].toLowerCase();
    if (kind.value === "pdf") pdfBlob.value = blob;
    else objectUrl.value = URL.createObjectURL(blob);
  } catch (reason) {
    if (sequence !== loadSequence || !props.open) return;
    error.value = reason.message || "原文件读取失败";
    emit("notify", error.value);
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}

function updateImageDialogWidth() {
  if (!props.open || kind.value !== "image" || !imageAspectRatio.value || window.innerWidth < 768) return;
  const body = dialogRef.value?.querySelector(".media-preview-body.image-body");
  if (!body) return;
  const style = getComputedStyle(body);
  const horizontalPadding = parseFloat(style.paddingLeft) + parseFloat(style.paddingRight);
  const verticalPadding = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom);
  const imageHeight = Math.max(0, body.clientHeight - verticalPadding);
  const dialogBorder = Math.max(0, dialogRef.value.offsetWidth - dialogRef.value.clientWidth);
  const fittedWidth = imageHeight * imageAspectRatio.value + horizontalPadding + dialogBorder;
  imageDialogWidth.value = Math.round(Math.min(1180, window.innerWidth - 40, Math.max(320, fittedWidth)));
}

function handleImageLoad(event) {
  const image = event.currentTarget;
  if (!image?.naturalWidth || !image.naturalHeight) return;
  imageAspectRatio.value = image.naturalWidth / image.naturalHeight;
  updateImageDialogWidth();
}

function close() {
  emit("close");
}

async function download() {
  if (!sourceUrl.value || downloading.value) return;
  downloading.value = true;
  try {
    await downloadProtectedMedia(sourceUrl.value, name.value);
  } catch (reason) {
    emit("notify", reason.message || "文件下载失败");
  } finally {
    downloading.value = false;
  }
}

function handleKeydown(event) {
  if (!props.open) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    close();
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = [...(dialogRef.value?.querySelectorAll("button:not(:disabled), a[href]") || [])];
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

watch(
  [() => props.open, () => props.media],
  ([open]) => {
    if (open && !bodyLocked) {
      previousFocus = document.activeElement;
      previousBodyOverflow = document.body.style.overflow;
      document.body.style.overflow = "hidden";
      bodyLocked = true;
      nextTick(() => closeButtonRef.value?.focus());
    } else if (!open && bodyLocked) {
      loadSequence += 1;
      revokeObjectUrl();
      error.value = "";
      loading.value = false;
      document.body.style.overflow = previousBodyOverflow;
      bodyLocked = false;
      const focusTarget = previousFocus;
      previousFocus = null;
      nextTick(() => focusTarget?.isConnected && focusTarget.focus?.());
    }
    load();
  },
  { immediate: true },
);

document.addEventListener("keydown", handleKeydown, true);
window.addEventListener("resize", updateImageDialogWidth);
onBeforeUnmount(() => {
  loadSequence += 1;
  revokeObjectUrl();
  document.removeEventListener("keydown", handleKeydown, true);
  window.removeEventListener("resize", updateImageDialogWidth);
  if (bodyLocked) document.body.style.overflow = previousBodyOverflow;
});
</script>

<template>
  <Teleport to="body">
    <Transition name="media-preview">
      <div v-if="open" class="media-preview-layer" v-backdrop-dismiss="close">
        <section
          ref="dialogRef"
          class="media-preview-dialog"
          :class="{ mobile, 'media-preview-dialog--image': kind === 'image', 'media-preview-dialog--pdf': kind === 'pdf' }"
          :style="dialogStyle"
          role="dialog"
          aria-modal="true"
          :aria-labelledby="titleId"
          data-testid="media-preview-dialog"
        >
          <header>
            <div><h2 :id="titleId">{{ name }}</h2><p>文件预览</p></div>
            <div class="preview-actions">
              <button type="button" :disabled="loading || downloading" :title="downloading ? '下载中' : '下载原件'" :aria-label="downloading ? '下载中' : '下载原件'" @click="download"><Download :size="18" /></button>
              <button ref="closeButtonRef" type="button" title="关闭预览" aria-label="关闭预览" @click="close"><X :size="20" /></button>
            </div>
          </header>
          <div
            class="media-preview-body"
            :class="{ 'image-body': kind === 'image', 'pdf-body': kind === 'pdf' }"
            :aria-busy="loading"
          >
            <p v-if="loading" class="preview-status">正在读取原文件...</p>
            <div v-else-if="error" class="preview-status preview-error"><FileQuestion :size="32" /><strong>原文件读取失败</strong><span>{{ error }}</span><button type="button" @click="load"><RefreshCw :size="15" />重新加载</button></div>
            <img v-else-if="objectUrl && kind === 'image'" :src="objectUrl" :alt="name" @load="handleImageLoad" />
            <PdfPreview v-else-if="pdfBlob && kind === 'pdf'" :blob="pdfBlob" :name="name" @page-width="pdfPageWidth = $event" />
            <video v-else-if="objectUrl && kind === 'video'" :src="objectUrl" controls />
            <audio v-else-if="objectUrl && kind === 'audio'" :src="objectUrl" controls />
            <div v-else class="preview-status"><FileQuestion :size="32" /><strong>该格式暂不支持在线预览</strong><span>可使用右上角下载按钮查看原文件。</span></div>
          </div>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.media-preview-layer{position:fixed;inset:0;z-index:150;display:grid;place-items:center;background:rgba(2,6,23,.78);padding:20px}.media-preview-dialog{display:flex;width:min(1180px,calc(100vw - 40px));height:min(90vh,860px);flex-direction:column;overflow:hidden;border:1px solid rgba(255,255,255,.16);border-radius:8px;background:#fff;box-shadow:0 24px 64px rgba(2,6,23,.36)}.media-preview-dialog>header{display:flex;min-height:58px;flex:0 0 auto;align-items:center;justify-content:space-between;gap:16px;border-bottom:1px solid #e2e8f0;padding:8px 14px 8px 18px}.media-preview-dialog header>div:first-child{min-width:0}.media-preview-dialog h2,.media-preview-dialog p{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.media-preview-dialog h2{margin:0;color:#0f172a;font-size:14px}.media-preview-dialog p{margin:3px 0 0;color:#64748b;font-size:10px}.preview-actions{display:flex;flex:0 0 auto;gap:4px}.preview-actions button{display:grid;width:40px;height:40px;place-items:center;border:0;border-radius:6px;background:transparent;color:#475569}.preview-actions button:hover:not(:disabled){background:#f1f5f9;color:#0f172a}.preview-actions button:focus-visible,.preview-error button:focus-visible{outline:2px solid #3b82f6;outline-offset:2px}.preview-actions button:disabled{cursor:not-allowed;opacity:.45}.media-preview-body{display:grid;min-height:0;flex:1;overflow:auto;place-items:center;background:#111827;padding:18px}.media-preview-body.image-body{grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,1fr);overflow:hidden}.media-preview-body.image-body>img{display:block;width:100%;height:100%;min-width:0;min-height:0;object-fit:contain}.media-preview-body>iframe{width:100%;height:100%;border:0;background:#fff}.media-preview-body>video{max-width:100%;max-height:100%}.media-preview-body>audio{width:min(640px,100%)}.preview-status{display:flex;max-width:460px;align-items:center;flex-direction:column;gap:8px;margin:0;color:#cbd5e1;font-size:12px;line-height:1.6;text-align:center}.preview-status strong{color:#fff;font-size:14px}.preview-error span{color:#fecaca}.preview-error button{display:inline-flex;min-height:38px;align-items:center;gap:6px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;padding:0 13px;color:#334155;font-size:12px;font-weight:700}.media-preview-enter-active,.media-preview-leave-active{transition:opacity .16s ease}.media-preview-enter-active .media-preview-dialog,.media-preview-leave-active .media-preview-dialog{transition:transform .16s ease}.media-preview-enter-from,.media-preview-leave-to{opacity:0}.media-preview-enter-from .media-preview-dialog,.media-preview-leave-to .media-preview-dialog{transform:scale(.98)}
@media(max-width:767px){.media-preview-layer{padding:0}.media-preview-dialog.mobile{width:100vw;height:100dvh;max-height:none;border:0;border-radius:0}.media-preview-dialog>header{padding-left:14px}.media-preview-body{padding:10px}.preview-actions button{width:44px;height:44px}}
.media-preview-body.pdf-body{padding:0}
@media(min-width:768px){.media-preview-dialog--image{width:min(1180px,calc(100vw - 40px),var(--image-dialog-width,1180px))}.media-preview-dialog--pdf{width:min(1180px,calc(100vw - 40px),max(280px,calc(var(--pdf-page-width,1148px) + 34px)))}}
.media-preview-body.pdf-body{overflow:hidden}
</style>
