<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import {
  Download,
  FileQuestion,
  RotateCcw,
  X,
  ZoomIn,
  ZoomOut,
} from "@lucide/vue";

import { fetchAttachmentPreview } from "@/api/dev-management";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import DevManagementLoadingState from "@/components/DevManagementLoadingState.vue";
import { API_BASE_URL } from "@/config";
import {
  attachmentContentType,
  attachmentDownloadUrl,
  attachmentExtension,
  attachmentFile,
  attachmentName,
  attachmentPreviewKind,
  attachmentPreviewUrl,
  attachmentSize,
  downloadAttachmentFile,
  formatAttachmentSize,
  preferredPreviewMime,
  previewLimitMessage,
  SHEET_COLUMN_LIMIT,
  SHEET_ROW_LIMIT,
} from "./attachment-preview";

const props = defineProps({
  open: { type: Boolean, default: false },
  attachment: { type: [Object, Blob], default: null },
});
const emit = defineEmits(["close", "error"]);

const dialogRef = ref(null);
const loading = ref(false);
const errorMessage = ref("");
const objectUrl = ref("");
const nativeSourceUrl = ref("");
const textContent = ref("");
const htmlContent = ref("");
const documentHtml = ref("");
const worksheets = ref([]);
const activeSheetIndex = ref(0);
const imageScale = ref(1);
let loadGeneration = 0;
let previousBodyOverflow = "";
let bodyLocked = false;
let previousFocus = null;

const name = computed(() => attachmentName(props.attachment));
const size = computed(() => attachmentSize(props.attachment));
const kind = computed(() => attachmentPreviewKind(props.attachment));
const downloadUrl = computed(() => attachmentDownloadUrl(props.attachment));
const canDownload = computed(() => Boolean(downloadUrl.value || attachmentFile(props.attachment)));
const activeSheet = computed(() => worksheets.value[activeSheetIndex.value] || null);
const subtitle = computed(() => {
  const parts = [formatAttachmentSize(size.value)];
  const contentType = attachmentContentType(props.attachment);
  if (contentType) parts.push(contentType);
  return parts.join(" · ");
});
const nativeSource = computed(() => nativeSourceUrl.value || objectUrl.value);

function revokeObjectUrl() {
  if (objectUrl.value) URL.revokeObjectURL(objectUrl.value);
  objectUrl.value = "";
  nativeSourceUrl.value = "";
}

function resetPreview() {
  revokeObjectUrl();
  loading.value = false;
  errorMessage.value = "";
  textContent.value = "";
  htmlContent.value = "";
  documentHtml.value = "";
  worksheets.value = [];
  activeSheetIndex.value = 0;
  imageScale.value = 1;
}

async function resolveBlob() {
  const localFile = attachmentFile(props.attachment);
  if (localFile) return localFile;
  const url = attachmentPreviewUrl(props.attachment);
  if (!url) throw new Error("附件地址不存在");
  const response = await fetchAttachmentPreview(url);
  return response.blob();
}

function normalizeText(value) {
  if (attachmentContentType(props.attachment) === "application/json" || name.value.toLowerCase().endsWith(".json")) {
    try {
      return JSON.stringify(JSON.parse(value), null, 2);
    } catch {
      return value;
    }
  }
  return value;
}

async function renderDocx(blob) {
  const [{ default: mammoth }, { default: DOMPurify }] = await Promise.all([
    import("mammoth"),
    import("dompurify"),
  ]);
  const result = await mammoth.convertToHtml(
    { arrayBuffer: await blob.arrayBuffer() },
    {
      convertImage: mammoth.images.imgElement(async (image) => ({
        src: `data:${image.contentType};base64,${await image.read("base64")}`,
      })),
    },
  );
  return DOMPurify.sanitize(result.value, {
    USE_PROFILES: { html: true },
    FORBID_TAGS: ["form", "input", "button", "script", "style"],
    FORBID_ATTR: ["style"],
  });
}

async function renderSpreadsheet(blob) {
  let sheets;
  if (attachmentExtension(props.attachment) === "csv") {
    const { default: Papa } = await import("papaparse");
    const parsed = Papa.parse(await blob.text(), { skipEmptyLines: false });
    sheets = [{ sheet: "CSV", data: parsed.data }];
  } else {
    const { default: readExcelFile } = await import("read-excel-file/browser");
    sheets = await readExcelFile(blob);
  }

  return sheets.map((sheet) => {
    const rows = sheet.data || [];
    const truncated = rows.length > SHEET_ROW_LIMIT
      || rows.some((row) => row.length > SHEET_COLUMN_LIMIT);
    return {
      name: sheet.sheet || "工作表",
      rows: rows.slice(0, SHEET_ROW_LIMIT).map((row) => row.slice(0, SHEET_COLUMN_LIMIT).map((cell) => (
        cell instanceof Date ? cell.toLocaleDateString("zh-CN") : cell
      ))),
      truncated,
    };
  });
}

async function loadPreview() {
  const generation = ++loadGeneration;
  resetPreview();
  if (!props.open || !props.attachment) return;

  const localFile = attachmentFile(props.attachment);
  const limitMessage = previewLimitMessage(kind.value, size.value);
  if (kind.value === "unsupported" || limitMessage) {
    errorMessage.value = limitMessage;
    return;
  }

  if (["image", "pdf", "audio", "video", "html"].includes(kind.value) && !localFile) {
    nativeSourceUrl.value = attachmentPreviewUrl(props.attachment);
    if (!nativeSourceUrl.value) errorMessage.value = "附件地址不存在";
    return;
  }

  loading.value = true;
  try {
    const blob = await resolveBlob();
    if (generation !== loadGeneration || !props.open) return;
    if (kind.value === "text") {
      const content = normalizeText(await blob.text());
      if (generation !== loadGeneration || !props.open) return;
      textContent.value = content;
    } else if (kind.value === "html") {
      const content = await blob.text();
      if (generation !== loadGeneration || !props.open) return;
      htmlContent.value = content;
    } else if (kind.value === "docx") {
      const html = await renderDocx(blob);
      if (generation !== loadGeneration || !props.open) return;
      documentHtml.value = html;
    } else if (kind.value === "spreadsheet") {
      const sheets = await renderSpreadsheet(blob);
      if (generation !== loadGeneration || !props.open) return;
      worksheets.value = sheets;
    } else {
      const mime = preferredPreviewMime(kind.value, props.attachment);
      const displayBlob = mime && blob.type !== mime ? blob.slice(0, blob.size, mime) : blob;
      if (generation !== loadGeneration || !props.open) return;
      objectUrl.value = URL.createObjectURL(displayBlob);
    }
  } catch (error) {
    if (generation !== loadGeneration || !props.open) return;
    errorMessage.value = String(error?.message || "附件内容读取失败");
    emit("error", `附件预览失败：${errorMessage.value}`);
  } finally {
    if (generation === loadGeneration) loading.value = false;
  }
}

function close() {
  emit("close");
}

function handleAfterLeave() {
  if (props.open || typeof document === "undefined") return;
  if (bodyLocked) {
    document.body.style.overflow = previousBodyOverflow;
    bodyLocked = false;
  }
  const focusTarget = previousFocus;
  previousFocus = null;
  if (focusTarget?.isConnected) nextTick(() => focusTarget.focus?.({ preventScroll: true }));
}

function downloadAttachment() {
  try {
    downloadAttachmentFile(props.attachment, API_BASE_URL);
  } catch (error) {
    emit("error", `附件下载失败：${String(error?.message || "请求失败")}`);
  }
}

function handleKeydown(event) {
  if (!props.open || event.key !== "Escape" || event.defaultPrevented) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  close();
}

function changeImageScale(delta) {
  imageScale.value = Math.min(3, Math.max(0.25, Number((imageScale.value + delta).toFixed(2))));
}

function handleNativePreviewError() {
  if (errorMessage.value) return;
  errorMessage.value = "浏览器无法读取该附件内容";
  emit("error", `附件预览失败：${errorMessage.value}`);
}

watch([() => props.open, () => props.attachment], ([open]) => {
  if (typeof document !== "undefined") {
    if (open && !bodyLocked) {
      previousFocus = document.activeElement;
      previousBodyOverflow = document.body.style.overflow;
      document.body.style.overflow = "hidden";
      bodyLocked = true;
      nextTick(() => dialogRef.value?.focus());
    }
  }
  loadPreview();
}, { immediate: true });

if (typeof document !== "undefined") document.addEventListener("keydown", handleKeydown, true);

onBeforeUnmount(() => {
  loadGeneration += 1;
  revokeObjectUrl();
  if (typeof document !== "undefined") {
    document.removeEventListener("keydown", handleKeydown, true);
    if (bodyLocked) document.body.style.overflow = previousBodyOverflow;
    previousFocus = null;
  }
});
</script>

<template>
  <Teleport to="body">
    <DevManagementLayerTransition kind="dialog" @after-leave="handleAfterLeave">
      <div v-if="open" class="attachment-preview-layer" v-backdrop-dismiss="close">
      <section ref="dialogRef" class="attachment-preview-modal" role="dialog" aria-modal="true" :aria-label="`预览附件：${name}`" tabindex="-1" data-dev-management-layer-panel>
        <header class="attachment-preview-head">
          <div class="attachment-preview-title">
            <strong :title="name">{{ name }}</strong>
            <span>{{ subtitle }}</span>
          </div>
          <div class="attachment-preview-actions">
            <button
              v-if="canDownload"
              type="button"
              title="下载附件"
              aria-label="下载附件"
              @click="downloadAttachment"
            ><Download :size="17" /></button>
            <button type="button" title="关闭预览" aria-label="关闭预览" @click="close"><X :size="18" /></button>
          </div>
        </header>

        <div class="attachment-preview-body">
          <DevManagementLoadingState v-if="loading" active label="正在加载附件..." />

          <div v-else-if="kind === 'unsupported' || errorMessage" class="attachment-preview-state attachment-preview-state--empty">
            <FileQuestion :size="34" />
            <strong>{{ errorMessage || "该文件暂不支持在线预览" }}</strong>
            <span>可以下载原文件后使用本地应用查看</span>
            <button v-if="canDownload" type="button" class="attachment-preview-download" @click="downloadAttachment"><Download :size="15" />下载附件</button>
          </div>

          <template v-else-if="kind === 'image' && nativeSource">
            <div class="attachment-preview-image-tools">
              <button type="button" title="缩小" aria-label="缩小" @click="changeImageScale(-0.25)"><ZoomOut :size="16" /></button>
              <span>{{ Math.round(imageScale * 100) }}%</span>
              <button type="button" title="放大" aria-label="放大" @click="changeImageScale(0.25)"><ZoomIn :size="16" /></button>
              <button type="button" title="恢复原始比例" aria-label="恢复原始比例" @click="imageScale = 1"><RotateCcw :size="15" /></button>
            </div>
            <div class="attachment-preview-image-stage"><img :src="nativeSource" :alt="name" :style="{ transform: `scale(${imageScale})` }" @error="handleNativePreviewError" /></div>
          </template>

          <iframe v-else-if="kind === 'pdf' && nativeSource" class="attachment-preview-frame" :src="nativeSource" :title="name" />
          <iframe
            v-else-if="kind === 'html' && (nativeSource || htmlContent)"
            class="attachment-preview-frame"
            :src="nativeSource || undefined"
            :srcdoc="nativeSource ? undefined : htmlContent"
            :title="name"
            sandbox="allow-scripts"
            referrerpolicy="no-referrer"
          />
          <div v-else-if="kind === 'video' && nativeSource" class="attachment-preview-media"><video :src="nativeSource" controls preload="metadata" @error="handleNativePreviewError" /></div>
          <div v-else-if="kind === 'audio' && nativeSource" class="attachment-preview-media attachment-preview-media--audio"><audio :src="nativeSource" controls preload="metadata" @error="handleNativePreviewError" /></div>
          <pre v-else-if="kind === 'text'" class="attachment-preview-text">{{ textContent }}</pre>
          <article v-else-if="kind === 'docx'" class="attachment-preview-document" v-html="documentHtml" />

          <div v-else-if="kind === 'spreadsheet'" class="attachment-preview-workbook">
            <nav v-if="worksheets.length > 1" class="attachment-preview-sheets" aria-label="工作表">
              <button
                v-for="(sheet, index) in worksheets"
                :key="`${sheet.name}-${index}`"
                type="button"
                :class="{ active: activeSheetIndex === index }"
                @click="activeSheetIndex = index"
              >{{ sheet.name }}</button>
            </nav>
            <div v-if="activeSheet" class="attachment-preview-table-wrap">
              <table>
                <tbody>
                  <tr v-for="(row, rowIndex) in activeSheet.rows" :key="rowIndex">
                    <th>{{ rowIndex + 1 }}</th>
                    <td v-for="(cell, cellIndex) in row" :key="cellIndex">{{ cell }}</td>
                  </tr>
                </tbody>
              </table>
              <div v-if="!activeSheet.rows.length" class="attachment-preview-sheet-empty">当前工作表没有内容</div>
            </div>
            <div v-else class="attachment-preview-state attachment-preview-state--empty"><FileQuestion :size="34" /><strong>工作簿中没有可显示的工作表</strong></div>
            <p v-if="activeSheet?.truncated" class="attachment-preview-truncated">在线预览仅显示前 {{ SHEET_ROW_LIMIT }} 行、{{ SHEET_COLUMN_LIMIT }} 列，完整内容请下载查看。</p>
          </div>
        </div>
      </section>
      </div>
    </DevManagementLayerTransition>
  </Teleport>
</template>

<style scoped>
.attachment-preview-layer { position: fixed; inset: 0; z-index: 2200; display: flex; align-items: center; justify-content: center; background: rgb(15 23 42 / 40%); padding: 18px; }
.attachment-preview-modal { display: flex; width: min(1120px, calc(var(--platform-layout-width, 100vw) - 36px)); height: min(780px, calc(100dvh - 36px)); min-height: 320px; flex-direction: column; overflow: hidden; border: 1px solid #dbe3ee; border-radius: 10px; outline: none; background: #fff; box-shadow: 0 22px 52px rgb(15 23 42 / 22%); }
.attachment-preview-head { display: flex; min-height: 64px; flex: 0 0 auto; align-items: center; justify-content: space-between; gap: 16px; border-bottom: 1px solid #e2e8f0; padding: 10px 14px 10px 18px; }
.attachment-preview-title { display: grid; min-width: 0; gap: 3px; }
.attachment-preview-title strong { overflow: hidden; color: #0f172a; font-size: 15px; text-overflow: ellipsis; white-space: nowrap; }
.attachment-preview-title span { overflow: hidden; color: #64748b; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.attachment-preview-actions { display: flex; flex: 0 0 auto; align-items: center; gap: 7px; }
.attachment-preview-actions button,
.attachment-preview-image-tools button { display: inline-flex; width: 34px; height: 34px; align-items: center; justify-content: center; border: 1px solid #dbe3ee; border-radius: 7px; background: #fff; color: #475569; cursor: pointer; }
.attachment-preview-actions button:hover,
.attachment-preview-image-tools button:hover { border-color: #93c5fd; background: #eff6ff; color: #2563eb; }
.attachment-preview-body { position: relative; min-height: 0; flex: 1; overflow: auto; background: #f1f5f9; }
.attachment-preview-state { display: flex; height: 100%; min-height: 260px; align-items: center; justify-content: center; gap: 10px; color: #64748b; font-size: 13px; }
.attachment-preview-state--empty { flex-direction: column; padding: 24px; color: #64748b; text-align: center; }
.attachment-preview-state--empty svg { color: #94a3b8; }
.attachment-preview-state--empty strong { color: #334155; font-size: 14px; }
.attachment-preview-download { display: inline-flex; height: 36px; align-items: center; gap: 7px; margin-top: 7px; border: 0; border-radius: 7px; background: #2563eb; padding: 0 14px; color: #fff; font-size: 12px; font-weight: 700; cursor: pointer; }
.attachment-preview-frame { width: 100%; height: 100%; min-height: 520px; border: 0; background: #fff; }
.attachment-preview-image-tools { position: sticky; top: 0; z-index: 1; display: flex; height: 48px; align-items: center; justify-content: center; gap: 6px; border-bottom: 1px solid #e2e8f0; background: rgb(255 255 255 / 94%); }
.attachment-preview-image-tools button { width: 30px; height: 30px; }
.attachment-preview-image-tools span { width: 50px; color: #475569; font-size: 11px; text-align: center; }
.attachment-preview-image-stage { display: flex; min-width: 100%; min-height: calc(100% - 48px); align-items: center; justify-content: center; overflow: auto; padding: 24px; }
.attachment-preview-image-stage img { display: block; max-width: 100%; max-height: calc(100dvh - 150px); transform-origin: center; transition: transform 120ms ease; }
.attachment-preview-media { display: flex; height: 100%; min-height: 300px; align-items: center; justify-content: center; background: #0f172a; padding: 20px; }
.attachment-preview-media video { width: min(100%, 960px); max-height: 100%; }
.attachment-preview-media--audio { background: #f8fafc; }
.attachment-preview-media audio { width: min(620px, 100%); }
.attachment-preview-text { min-height: 100%; margin: 0; background: #fff; padding: 22px 24px; color: #1e293b; font: 12px/1.75 ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; tab-size: 2; white-space: pre-wrap; word-break: break-word; }
.attachment-preview-document { width: min(820px, calc(100% - 32px)); min-height: calc(100% - 32px); margin: 16px auto; border: 1px solid #e2e8f0; border-radius: 6px; background: #fff; padding: 36px 44px; color: #1e293b; font-size: 13px; line-height: 1.75; box-shadow: 0 1px 2px rgb(15 23 42 / 5%); }
.attachment-preview-document :deep(img) { max-width: 100%; height: auto; }
.attachment-preview-document :deep(table) { display: block; max-width: 100%; overflow: auto; border-collapse: collapse; }
.attachment-preview-document :deep(td),
.attachment-preview-document :deep(th) { border: 1px solid #cbd5e1; padding: 5px 8px; }
.attachment-preview-workbook { display: flex; height: 100%; min-height: 0; flex-direction: column; background: #fff; }
.attachment-preview-sheets { display: flex; min-height: 42px; flex: 0 0 auto; gap: 4px; overflow-x: auto; border-bottom: 1px solid #dbe3ee; background: #f8fafc; padding: 7px 10px 0; }
.attachment-preview-sheets button { height: 34px; flex: 0 0 auto; border: 1px solid transparent; border-bottom: 0; border-radius: 6px 6px 0 0; background: transparent; padding: 0 12px; color: #64748b; font-size: 12px; cursor: pointer; }
.attachment-preview-sheets button.active { border-color: #dbe3ee; background: #fff; color: #2563eb; font-weight: 700; }
.attachment-preview-table-wrap { min-height: 0; flex: 1; overflow: auto; }
.attachment-preview-table-wrap table { border-collapse: separate; border-spacing: 0; color: #334155; font-size: 11px; white-space: nowrap; }
.attachment-preview-table-wrap th,
.attachment-preview-table-wrap td { min-width: 96px; max-width: 320px; overflow: hidden; border-right: 1px solid #e5edf6; border-bottom: 1px solid #e5edf6; padding: 6px 8px; text-align: left; text-overflow: ellipsis; }
.attachment-preview-table-wrap th { position: sticky; left: 0; z-index: 1; min-width: 46px; width: 46px; background: #f8fafc; color: #64748b; text-align: center; }
.attachment-preview-sheet-empty { padding: 48px; color: #94a3b8; text-align: center; }
.attachment-preview-truncated { flex: 0 0 auto; margin: 0; border-top: 1px solid #bfdbfe; background: #eff6ff; padding: 8px 14px; color: #1d4ed8; font-size: 11px; }
</style>
