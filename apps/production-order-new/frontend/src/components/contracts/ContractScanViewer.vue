<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ChevronLeft, ChevronRight, Download, FileImage, FileText, Minus, Paperclip, Plus, X } from "@lucide/vue";

const props = defineProps({
  open: Boolean,
  order: { type: Object, default: null },
  files: { type: Array, default: null },
  initialFile: { type: String, default: "" },
  title: { type: String, default: "合同扫描件" },
  emptyTitle: { type: String, default: "暂无附件" },
  emptyDescription: { type: String, default: "该记录还没有上传可查看的附件。" },
});
const emit = defineEmits(["close"]);

const layerRef = ref(null);
const page = ref(0);
const scale = ref(1);
const opener = ref(null);
const pan = { active: false, pointerId: null, startX: 0, startY: 0, startLeft: 0, startTop: 0 };
const titleId = `contract-scan-title-${Math.random().toString(36).slice(2, 9)}`;

const focusableSelector = [
  "button:not([disabled]):not([tabindex='-1'])",
  "a[href]:not([tabindex='-1'])",
  "[tabindex]:not([tabindex='-1'])",
].join(",");

function asList(value) {
  if (Array.isArray(value)) return value;
  if (value && typeof value === "object") return [value];
  if (String(value || "").trim()) return [value];
  return [];
}

function attachmentValue(item, index) {
  if (item && typeof item === "object" && !Array.isArray(item)) {
    const url = String(item.url || item.downloadUrl || item.fileUrl || item.path || item.href || "").trim();
    const name = String(item.name || item.fileName || item.filename || item.title || "").trim();
    return { id: String(item.id || item.attachmentId || `${name || url}-${index}`), name: name || url || `合同附件${index + 1}`, url };
  }
  const value = String(item || "").trim();
  return { id: `${value}-${index}`, name: value, url: /^(https?:\/\/|\/|data:|\.\.?\/)/i.test(value) ? value : "" };
}

const normalizedFiles = computed(() => {
  const order = props.order || {};
  const sources = props.files !== null
    ? props.files
    : [
        ...(asList(order.contract?.signedFiles)),
        ...(asList(order.contract?.attachments)),
        ...(asList(order.attachments)),
        ...(asList(order.extra?.contractScans)),
        ...(asList(order.extra?.contract_scans)),
        ...(asList(order.taskFiles)),
      ];
  const seen = new Set();
  return asList(sources).map(attachmentValue).filter((file) => {
    const key = `${file.name}\u0000${file.url}`;
    if (!file.name || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
});

const currentFile = computed(() => normalizedFiles.value[page.value] || null);
const hasPages = computed(() => normalizedFiles.value.length > 0);
const canPrevious = computed(() => page.value > 0);
const canNext = computed(() => page.value < normalizedFiles.value.length - 1);
const orderLabel = computed(() => {
  const order = props.order || {};
  return [order.orderNo, order.customer || order.customerName, order.title].filter(Boolean).join(" · ");
});

function extension(file) {
  return String(file?.name || file?.url || "").split("?")[0].split("#")[0].split(".").pop()?.toLowerCase() || "";
}
function fileKind(file) {
  const ext = extension(file);
  if (ext === "pdf") return "PDF";
  if (["png", "jpg", "jpeg", "gif", "webp", "bmp", "svg"].includes(ext)) return "图片";
  return "附件";
}
function isImage(file) { return Boolean(file?.url) && ["png", "jpg", "jpeg", "gif", "webp", "bmp", "svg"].includes(extension(file)); }
function isPdf(file) { return Boolean(file?.url) && extension(file) === "pdf"; }
function isPreviewable(file) { return isImage(file) || isPdf(file); }
function setPage(value) {
  if (!normalizedFiles.value.length) { page.value = 0; return; }
  page.value = Math.min(Math.max(Number(value) || 0, 0), normalizedFiles.value.length - 1);
}
function previous() { if (canPrevious.value) setPage(page.value - 1); }
function next() { if (canNext.value) setPage(page.value + 1); }
function zoom(delta) { scale.value = Math.min(2, Math.max(0.6, Number((scale.value + delta).toFixed(2)))); }
function resetZoom() { scale.value = 1; }
function close() { emit("close"); }
function startPan(event) {
  if (!hasPages.value || event.button !== 0) return;
  const viewport = event.currentTarget;
  pan.active = true;
  pan.pointerId = event.pointerId;
  pan.startX = event.clientX;
  pan.startY = event.clientY;
  pan.startLeft = viewport.scrollLeft;
  pan.startTop = viewport.scrollTop;
  viewport.setPointerCapture?.(event.pointerId);
  viewport.classList.add("is-panning");
}
function movePan(event) {
  if (!pan.active || event.pointerId !== pan.pointerId) return;
  const viewport = event.currentTarget;
  viewport.scrollLeft = pan.startLeft - (event.clientX - pan.startX);
  viewport.scrollTop = pan.startTop - (event.clientY - pan.startY);
}
function stopPan(event) {
  if (!pan.active || (event.pointerId !== undefined && event.pointerId !== pan.pointerId)) return;
  event.currentTarget?.releasePointerCapture?.(pan.pointerId);
  event.currentTarget?.classList.remove("is-panning");
  pan.active = false;
  pan.pointerId = null;
}

function focusableElements() {
  return Array.from(layerRef.value?.querySelectorAll(focusableSelector) || []).filter((element) => element.getClientRects().length > 0);
}
function focusInitial() {
  const target = layerRef.value?.querySelector("[data-scan-close]") || focusableElements()[0] || layerRef.value;
  target?.focus?.({ preventScroll: true });
}
function rememberOpener() {
  const active = document.activeElement;
  opener.value = active instanceof HTMLElement && !layerRef.value?.contains(active) ? active : null;
}
function restoreOpener() {
  const target = opener.value;
  opener.value = null;
  if (!target || !target.isConnected || target.hasAttribute("disabled")) return;
  nextTick(() => target.focus({ preventScroll: true }));
}
function handleKeydown(event) {
  if (!props.open) return;
  if (event.key === "Escape") { event.preventDefault(); close(); return; }
  if (event.key === "ArrowLeft") { event.preventDefault(); previous(); return; }
  if (event.key === "ArrowRight") { event.preventDefault(); next(); return; }
  if (event.key !== "Tab") return;
  const elements = focusableElements();
  if (!elements.length) { event.preventDefault(); layerRef.value?.focus?.({ preventScroll: true }); return; }
  const first = elements[0];
  const last = elements[elements.length - 1];
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
}
function download(file) {
  if (!file?.url) return;
  const link = document.createElement("a");
  link.href = file.url;
  link.download = file.name;
  link.rel = "noopener";
  link.target = "_blank";
  document.body.appendChild(link);
  link.click();
  link.remove();
}

watch(() => props.open, (open, wasOpen) => {
  if (open && !wasOpen) {
    const requested = props.initialFile ? normalizedFiles.value.findIndex((file) => file.name === props.initialFile || file.url === props.initialFile) : -1;
    page.value = requested >= 0 ? requested : 0;
    scale.value = 1;
    nextTick(() => { rememberOpener(); focusInitial(); });
  } else if (!open && wasOpen) restoreOpener();
});
watch(normalizedFiles, () => { if (page.value >= normalizedFiles.value.length) setPage(normalizedFiles.value.length - 1); });
onMounted(() => { window.addEventListener("keydown", handleKeydown); if (props.open) { rememberOpener(); nextTick(focusInitial); } });
onBeforeUnmount(() => { window.removeEventListener("keydown", handleKeydown); restoreOpener(); });
</script>

<template>
  <Teleport to="body">
    <div v-if="open" ref="layerRef" class="contract-scan-layer" role="dialog" aria-modal="true" :aria-labelledby="titleId" tabindex="-1" v-backdrop-dismiss="close">
      <section class="contract-scan-dialog" @mousedown.stop>
        <header class="contract-scan-header">
          <div class="contract-scan-heading"><FileText /><div><h2 :id="titleId">{{ title }}</h2><span>{{ orderLabel || "未选择记录" }}</span></div></div>
          <button class="icon-button" type="button" data-scan-close :title="`关闭${title}`" :aria-label="`关闭${title}`" @click="close"><X /></button>
        </header>
        <div class="contract-scan-body">
          <div v-if="!hasPages" class="contract-scan-empty"><Paperclip /><strong>{{ emptyTitle }}</strong><span>{{ emptyDescription }}</span></div>
          <template v-else>
            <div class="contract-scan-meta"><span>第 {{ page + 1 }} / {{ normalizedFiles.length }} 页</span><span>{{ currentFile?.name }}</span><span>{{ fileKind(currentFile) }}</span></div>
            <div class="contract-scan-viewport" @pointerdown="startPan" @pointermove="movePan" @pointerup="stopPan" @pointercancel="stopPan" @lostpointercapture="stopPan">
              <div class="contract-scan-page" :style="{ transform: `scale(${scale})` }">
                <img v-if="isImage(currentFile)" :src="currentFile.url" :alt="currentFile.name" />
                <object v-else-if="isPdf(currentFile)" class="contract-scan-pdf" :data="currentFile.url" type="application/pdf" :aria-label="`${currentFile.name} PDF预览`">
                  <div class="contract-scan-file-placeholder">
                    <FileText />
                    <strong>{{ currentFile.name }}</strong>
                    <span>当前浏览器不支持内嵌 PDF 预览，请打开或下载附件。</span>
                    <a :href="currentFile.url" target="_blank" rel="noopener noreferrer">打开附件</a>
                  </div>
                </object>
                <div v-else class="contract-scan-file-placeholder"><FileImage /><strong>{{ currentFile.name }}</strong><span>该附件已登记，但当前没有可直接预览的文件地址。</span><a v-if="currentFile.url" :href="currentFile.url" target="_blank" rel="noopener noreferrer">打开附件</a></div>
              </div>
            </div>
          </template>
        </div>
        <footer class="contract-scan-footer">
          <div class="contract-scan-toolbar"><button class="secondary-button" type="button" :disabled="!canPrevious" @click="previous"><ChevronLeft />上一页</button><span aria-live="polite">{{ hasPages ? `第 ${page + 1} / ${normalizedFiles.length} 页` : "第 0 / 0 页" }}</span><button class="secondary-button" type="button" :disabled="!canNext" @click="next">下一页<ChevronRight /></button></div>
          <div class="contract-scan-toolbar"><button class="icon-button" type="button" title="缩小" aria-label="缩小" :disabled="!hasPages" @click="zoom(-0.1)"><Minus /></button><button class="scan-zoom-value" type="button" title="重置缩放" :disabled="!hasPages" @click="resetZoom">{{ Math.round(scale * 100) }}%</button><button class="icon-button" type="button" title="放大" aria-label="放大" :disabled="!hasPages" @click="zoom(0.1)"><Plus /></button><button class="secondary-button" type="button" :disabled="!currentFile?.url" @click="download(currentFile)"><Download />下载附件</button></div>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.contract-scan-layer { position: fixed; inset: 0; z-index: 1450; display: flex; align-items: center; justify-content: center; background: rgb(15 23 42 / 55%); padding: 14px; }
.contract-scan-dialog { display: flex; width: min(1120px, 100%); height: min(92dvh, 860px); min-height: 0; flex-direction: column; overflow: hidden; border: 1px solid #cbd5e1; border-radius: 8px; background: #f1f5f9; box-shadow: 0 24px 70px rgb(15 23 42 / 30%); }
.contract-scan-header, .contract-scan-footer { display: flex; align-items: center; justify-content: space-between; gap: 12px; border-color: #dbe3ee; background: #fff; padding: 10px 14px; }
.contract-scan-header { min-height: 58px; border-bottom: 1px solid #dbe3ee; }
.contract-scan-footer { min-height: 58px; border-top: 1px solid #dbe3ee; }
.contract-scan-heading, .contract-scan-toolbar { display: flex; align-items: center; gap: 8px; }
.contract-scan-heading { min-width: 0; color: #2563eb; }
.contract-scan-heading h2 { margin: 0; color: #0f172a; font-size: 15px; line-height: 1.25; }
.contract-scan-heading span { display: block; max-width: 560px; overflow: hidden; color: #64748b; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.contract-scan-body { display: flex; min-height: 0; flex: 1; flex-direction: column; gap: 9px; padding: 12px; }
.contract-scan-meta { display: flex; min-height: 31px; align-items: center; justify-content: space-between; gap: 10px; color: #64748b; font-size: 11px; }
.contract-scan-meta span:nth-child(2) { min-width: 0; overflow: hidden; flex: 1; text-overflow: ellipsis; white-space: nowrap; text-align: center; }
.contract-scan-meta span:last-child { border: 1px solid #bfdbfe; border-radius: 4px; background: #eff6ff; color: #1d4ed8; padding: 3px 7px; font-weight: 700; }
.contract-scan-viewport { display: flex; min-height: 0; flex: 1; align-items: flex-start; justify-content: center; overflow: auto; border: 1px solid #dbe3ee; background: #e2e8f0; padding: 20px; cursor: grab; touch-action: none; }
.contract-scan-viewport.is-panning { cursor: grabbing; user-select: none; }
.contract-scan-page { display: flex; width: min(860px, 100%); min-height: 540px; align-items: center; justify-content: center; transform-origin: top center; border: 1px solid #cbd5e1; background: #fff; box-shadow: 0 10px 28px rgb(15 23 42 / 15%); transition: transform 120ms ease; }
.contract-scan-page img { display: block; max-width: 100%; height: auto; object-fit: contain; }
.contract-scan-page .contract-scan-pdf { display: block; width: 100%; height: 680px; border: 0; background: #fff; }
.contract-scan-file-placeholder, .contract-scan-empty { display: grid; justify-items: center; gap: 9px; max-width: 440px; padding: 48px 24px; color: #64748b; text-align: center; }
.contract-scan-file-placeholder > svg, .contract-scan-empty > svg { width: 28px; height: 28px; color: #2563eb; }
.contract-scan-file-placeholder strong, .contract-scan-empty strong { color: #334155; font-size: 14px; overflow-wrap: anywhere; }
.contract-scan-file-placeholder a { color: #1d4ed8; font-size: 12px; font-weight: 700; }
.contract-scan-empty { margin: auto; }
.contract-scan-empty span, .contract-scan-file-placeholder span { font-size: 12px; line-height: 1.6; }
.contract-scan-toolbar > span { min-width: 86px; color: #64748b; font-size: 11px; text-align: center; }
.scan-zoom-value { min-width: 54px; height: 30px; border: 1px solid #dbe3ee; border-radius: 5px; background: #f8fafc; color: #475569; font-size: 11px; }
@media (max-width: 720px) { .contract-scan-layer { align-items: stretch; padding: 0; }.contract-scan-dialog { width: 100%; height: 100%; border: 0; border-radius: 0; }.contract-scan-header, .contract-scan-footer { align-items: flex-start; flex-wrap: wrap; }.contract-scan-heading span { max-width: 72vw; }.contract-scan-body { padding: 8px; }.contract-scan-viewport { padding: 8px; }.contract-scan-page { min-height: 360px; }.contract-scan-footer { justify-content: center; }.contract-scan-toolbar { flex-wrap: wrap; justify-content: center; } }
</style>
