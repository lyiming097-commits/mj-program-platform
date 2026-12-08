<script setup>
import PreviewDeviceStage from './PreviewDeviceStage.vue';
import PreviewDeviceSettings from './PreviewDeviceSettings.vue';
import { usePreviewDevice } from '../composables/preview-device.js';
import PreviewSidebarDivider from './PreviewSidebarDivider.vue';
import { LOGIN_SESSION_CHANGE_EVENT } from "@/session";
import { onMounted, onBeforeUnmount } from 'vue';
import PreviewRegionPicker from './PreviewRegionPicker.vue';
import PreviewElementMarkers from './PreviewElementMarkers.vue';
import PreviewLoadingIndicator from './PreviewLoadingIndicator.vue';
import { captureVisibleScene } from '../ui/annotation-scene-capture.js';
import { useElementPickerBridge } from '../composables/element-picker-bridge.js';
const FolderPreviewFrame = defineAsyncComponent(() => import('./FolderPreviewFrame.vue'));
import { apiGet } from '@/api';
import { attachmentTasks, abortError, trackDownload } from "@/ui/attachment-tasks.js";
import { nextTick, computed, defineAsyncComponent, ref, watch, useId } from "vue";
import { ArrowLeft, Download, FileQuestion, PanelRightClose, PanelRightOpen, RotateCcw, X, ZoomIn, ZoomOut } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { fetchPreviewFile, evictPreviewFile, readPreviewResponse } from "@/preview-cache";
import { readPreviewPublicData } from '@/ui/folder-api.js';
import { createPreviewPublicDataHost } from '@/ui/preview-public-data.js';
import { loadLoginSession, previewCacheIdentity } from "@/session";
import { useModalFocus } from "@/composables/useModalFocus";
import { buildPreviewDocument, createPreviewChannel, decodeHtml } from "@/prototypePreview";
import {
  attachmentContentType,
  attachmentExtension,
  attachmentPreviewKind,
  attachmentSize,
  decodeAttachmentText,
  formatAttachmentSize,
  preferredPreviewMime,
  previewLimitMessage,
  SHEET_COLUMN_LIMIT,
  SHEET_ROW_LIMIT,
} from "@/attachmentPreview";

import { usePreviewSplit } from '@/composables/preview-split.js';
import { PREVIEW_PAGE_HOST, usePreviewPage } from '../ui/preview-page.js';
const props = defineProps({ fixedViewport:Object, embedded:Boolean, locating:Boolean, candidateVisible:Boolean, monochrome:Boolean, selection: Object, unavailable: String, previewActive: { type: Boolean, default: true }, panelId: String, page: Boolean, workspace: Boolean, editing: Boolean, nested: Boolean, escapeHandler: Function, file: Object, returnFocus: Object, suspended: Boolean, controlsBlocked: Boolean });
const PrototypePdfPreview = defineAsyncComponent(() => import("./PrototypePdfPreview.vue"));
const emit = defineEmits(["close","selected","selection-escape","selection-dismiss","selection-edit","location-dismiss","device-change","device-settings-open","ready","load-start","load-error"]);
const open = computed(() => Boolean(props.file));
const titleId = useId(), backButton = ref(null), classifiedPage = ref(false);

const pageMode = computed(() => !props.nested && (props.page || props.workspace || classifiedPage.value || props.file?.kind === 'prototype' || props.file?.meta?.kind === 'prototype'));
const modalOpen = computed(() => open.value && !props.embedded && !pageMode.value);
const pageOpen = computed(() => open.value && !props.embedded && pageMode.value);

function focusBeforePreview() { if(props.locating)return; ([...(headerActions.value?.querySelectorAll('button:not(:disabled)') || [])].at(-1) || backButton.value)?.focus(); }
const headerActions = ref(null), footerActions = ref(null);
const actions = computed(() => props.workspace && !collapsed.value ? footerActions.value : headerActions.value);
const { body: splitBody, sidebar, collapsed, width: sidebarWidth, minimum, maximum, dragging, start: resizeStart, move: resizeMove, end: resizeEnd, key: resizeKey, toggle: toggleSidebar } = usePreviewSplit(() => props.controlsBlocked || props.suspended || !props.previewActive);
function escapePreview() { if (!props.suspended) { if (props.escapeHandler) props.escapeHandler(); else close(); } }
function focusAfterPreview() { if(props.locating)return; if(props.monochrome && (elementMarkers.value?.focus() || folderFrame.value?.focusMarkers()))return; (sidebar.value?.getClientRects().length && [...sidebar.value.querySelectorAll('button:not(:disabled),input:not(:disabled),textarea:not(:disabled),[tabindex="0"]')].find(el=>el.getClientRects().length&&!el.closest('[inert]')) || actions.value?.querySelector('button:not(:disabled)') || reloadButton.value)?.focus(); }
defineExpose({ready:()=>displayReady.value,sourceSignature:()=>resolvedFile.value?.sourceSignature??resolvedFile.value?.source_signature,captureScene,expandSidebar: () => { collapsed.value = false; }, selectionMode, locate, clearLocation, locationGeometry, selectionKind:()=>kind.value, selectionFocus, wouldNavigate });
const panel = ref(null), frame = ref(null), reloadButton = ref(null), closeButton = ref(null);
const source = ref(""), original = ref(null), loading = ref(false), rendering = ref(false), error = ref("");
const notice = ref("");
const frameNotice = ref("");
const objectUrl = ref(""), textContent = ref(""), documentHtml = ref(""), worksheets = ref([]);
const activeSheetIndex = ref(0), imageScale = ref(1), downloadBusy = ref(false);
const channel = ref("");
const resolvedFile = ref(null);
const displayReady = ref(false);
const deviceIdentity = ref(previewCacheIdentity(loadLoginSession()));
const {settings:deviceSettings,update:updateDeviceSettings} = usePreviewDevice(() => deviceIdentity.value);
const deviceMetrics = ref(null), devicePopover = ref(null), deviceOpen = ref(false);
const deviceBlocked = computed(() => props.controlsBlocked || props.suspended || props.locating || !props.previewActive || !!props.selection?.selected?.value || !!props.selection?.uncertain?.value);
function setDeviceSettings(value) { if (deviceBlocked.value) return; clearLocation(); emit('device-change'); updateDeviceSettings(value); }
function setDeviceOpen(value) { deviceOpen.value=value; emit('device-settings-open',value); }
watch([() => props.file?.id, () => props.previewActive, () => props.locating], () => devicePopover.value?.close());

let previewOperation = null;
const taskOwner = {};
function cancelPreviewOperation() { ++sequence; loadController?.abort(); window.clearTimeout(renderTimer); window.clearTimeout(probeTimer); revokeObjectUrl(); source.value = ""; original.value = null; textContent.value = ""; documentHtml.value = ""; worksheets.value = []; loading.value = rendering.value = false; error.value = "预览已取消，可重新加载"; previewOperation?.release(); previewOperation = null; }
function previewReady() { const wasReady = displayReady.value; displayReady.value = true; if (!wasReady) emit('ready'); previewOperation?.release(); previewOperation = null; }
// Loading feedback stays in the preview; the operation still cancels on identity changes.
function folderProgress() {
  displayReady.value = false; rendering.value = true;
}
const previewLoading = computed(() => !error.value && !props.unavailable &&
  (loading.value || rendering.value || (!displayReady.value && !frameNotice.value)));

let sequence = 0, disposed = false, renderTimer, probeTimer;
let initializedBoot = "", documentRevision = -1, frameLoaded = false;
const retiredBoots = new Set();
const publicData = createPreviewPublicDataHost(readPreviewPublicData);
const usesPublicDataRuntime = computed(() => !props.embedded && !props.file?.localFolder
  && resolvedFile.value?.output_format === 'single_html');
const publicDataAvailable = computed(() => usesPublicDataRuntime.value && resolvedFile.value.public_data === true
  && props.file?.project_scope !== 'deleted');
let loadController = null, downloadController = null;
const downloadUrls = new Set();

const kind = computed(() => attachmentPreviewKind(resolvedFile.value || props.file || {}));
const name = computed(() => resolvedFile.value?.name || props.file?.name || "未命名附件");
const size = computed(() => attachmentSize(resolvedFile.value || props.file));
const subtitle = computed(() => {
  const parts = [formatAttachmentSize(size.value)];
  const contentType = attachmentContentType(resolvedFile.value || props.file);
  if (contentType) parts.push(contentType);
  return parts.join(" · ");
});
const activeSheet = computed(() => worksheets.value[activeSheetIndex.value] || null);


const elementMarkers=ref(null),contentRoot=ref(null),folderFrame=ref(null),pdfFrame=ref(null),regionPicker=ref(null);
const pickMode=ref(false),pickLocked=ref(false),pickMarkers=ref([]);
function selectionMode(enabled,locked,markers=[]){const entering=enabled&&!pickMode.value;pickMode.value=enabled;pickLocked.value=locked;pickMarkers.value=markers;bridge.sync();folderFrame.value?.selectionMode(enabled,locked,markers);if(entering){frame.value?.focus();folderFrame.value?.focus();}}
const bridge=useElementPickerBridge({state:()=>({target:frame.value?.contentWindow,element:frame.value,channel:channel.value,boot:initializedBoot,revision:documentRevision,file:props.file}),mode:()=>({enabled:pickMode.value&&!deviceOpen.value&&!props.suspended&&props.previewActive&&!props.locating,locked:pickLocked.value,markers:pickMarkers.value,externalMarkers:props.monochrome&&!props.suspended&&props.previewActive&&!props.locating}),emit:(name,value)=>{if(!props.locating&&!props.suspended&&props.previewActive)emit(name,value);}});
watch([()=>props.monochrome,()=>props.suspended,()=>props.previewActive,()=>props.locating,deviceOpen],()=>{bridge.sync();folderFrame.value?.selectionMode(pickMode.value&&!deviceOpen.value&&!props.suspended&&props.previewActive&&!props.locating,pickLocked.value,pickMarkers.value);});
function htmlSurface(){return frame.value;}
async function selectionFocus(id){
  const current=sequence;
  // Mode synchronization returns through postMessage after the panel resumes.
  // Wait briefly for the current host badge before restoring keyboard focus.
  await nextTick();
  for(let attempt=0;props.monochrome&&id&&attempt<12;attempt++){
    if(current!==sequence||props.suspended||!props.previewActive)return;
    if(elementMarkers.value?.focus(id)||folderFrame.value?.focusMarker(id))return;
    await new Promise(resolve=>setTimeout(resolve,16));
  }
  if(current!==sequence||props.suspended||!props.previewActive)return;
  frame.value?.focus();if(id)bridge.focusMarker(id);folderFrame.value?.focus(id);regionPicker.value?.focus?.(id);
}
function regionSurface(){return kind.value==='pdf'?pdfFrame.value?.surface():contentRoot.value?.querySelector(({image:'.prototype-preview-image-stage img',video:'video',text:'.prototype-preview-text',docx:'.prototype-preview-document',spreadsheet:'.prototype-preview-table-wrap table'})[kind.value]);}
function regionContext(){const surface=regionSurface();return {attachmentId:props.file.id,format:kind.value,...(kind.value==='pdf'?{pageNumber:pdfFrame.value?.pageNumber}:{}),...(kind.value==='video'?{time:surface?.currentTime||0}:{}),...(kind.value==='spreadsheet'?{sheet:activeSheet.value?.name||'',sheetIndex:activeSheetIndex.value}:{} )};}
function wouldNavigate(anchor){if(kind.value==='folder')return folderFrame.value?.wouldNavigate(anchor);if(kind.value==='html')return bridge.wouldNavigate(anchor);const c=regionContext();return ['pageNumber','sheetIndex','time'].some(k=>anchor[k]!==undefined&&anchor[k]!==c[k]);}
async function captureScene(anchor,{signal}={}){
 signal?.throwIfAborted();
 if(!displayReady.value)throw new Error('原型尚未就绪，请稍后重试。');
 if(kind.value==='html')return bridge.capture(anchor,{signal});
 if(kind.value==='folder')return folderFrame.value?.captureScene(anchor,{signal});
 const surface=regionSurface();
 if(['image','pdf','video'].includes(kind.value)){
  const b=surface?.getBoundingClientRect(),clip=contentRoot.value.getBoundingClientRect();
  if(!b?.width||!b.height)throw new Error('当前画面尚未就绪，请补充截图。');
  const x=Math.max(b.left,clip.left,0),y=Math.max(b.top,clip.top,0),right=Math.min(b.right,clip.right,innerWidth),bottom=Math.min(b.bottom,clip.bottom,innerHeight);
  const r=anchor.rect,left=Math.max(x,b.left+r.x*b.width),top=Math.max(y,b.top+r.y*b.height),endX=Math.min(right,b.left+(r.x+r.width)*b.width),endY=Math.min(bottom,b.top+(r.y+r.height)*b.height);
  if(endX<=left||endY<=top)throw new Error('标记不在当前可见画面内，请重新选择。');
  const canvas=document.createElement('canvas');canvas.width=Math.round(right-x);canvas.height=Math.round(bottom-y);
  if(canvas.width*canvas.height>16*1024*1024)throw new Error('画面过大，请补充截图。');
  const width=surface.naturalWidth||surface.videoWidth||surface.width,height=surface.naturalHeight||surface.videoHeight||surface.height;
  if(!width||!height||surface.mediaKeys)throw new Error('当前画面无法安全捕获，请补充截图。');
  try{
   canvas.getContext('2d').drawImage(surface,(x-b.left)*width/b.width,(y-b.top)*height/b.height,(right-x)*width/b.width,(bottom-y)*height/b.height,0,0,canvas.width,canvas.height);
   const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));signal?.throwIfAborted();
   if(!blob?.size)throw new Error();
   return {image:new File([blob],'标注画面.png',{type:'image/png'}),context:{viewport:{width:canvas.width,height:canvas.height},rect:{x:(left-x)/(right-x),y:(top-y)/(bottom-y),width:(endX-left)/(right-x),height:(endY-top)/(bottom-y)}}};
  }catch(e){if(signal?.aborted)throw e;throw new Error('当前画面无法安全捕获，请补充截图。');}
 }
 const result=await captureVisibleScene({root:surface});signal?.throwIfAborted();
 return {...result,context:{viewport:result.viewport,rect:anchor.rect,scroll:result.scroll}};
}
function locationGeometry(){return kind.value==='html'?bridge.locationGeometry():kind.value==='folder'?folderFrame.value?.locationGeometry():regionPicker.value?.locationGeometry();}
function clearLocation() {
  bridge.clearLocation();
  folderFrame.value?.clearLocation();
  regionPicker.value?.clearLocation();
}
async function locate(anchor,options={}){
 const {signal}=options;
 signal?.throwIfAborted();
 if(!displayReady.value)throw new Error('原型尚未就绪，请稍后重试。');
 if(anchor.attachmentId!==props.file.id)throw new Error('请先打开提议对应的原附件。');
 if(kind.value==='html')return bridge.locate(anchor,options);
 if(kind.value==='folder')return folderFrame.value?.locate(anchor,options);
 if(kind.value!==anchor.format)throw new Error('原附件格式已变化。');
 if(options.currentOnly&&wouldNavigate(anchor))throw new Error('需要在独立定位视图中恢复页面。');
 if(!options.currentOnly&&kind.value==='pdf')await pdfFrame.value?.goToPage(anchor.pageNumber);
 if(kind.value==='spreadsheet'){if(!worksheets.value[anchor.sheetIndex]||worksheets.value[anchor.sheetIndex].name!==anchor.sheet)throw new Error('原工作表已不存在。');if(!options.currentOnly){activeSheetIndex.value=anchor.sheetIndex;await nextTick();}}
 if(!options.currentOnly&&kind.value==='video'){
  const video=regionSurface();if(!Number.isFinite(anchor.time)||anchor.time<0||!Number.isFinite(video.duration)||anchor.time>video.duration)throw new Error('原视频时间点已不可用。');
  video.pause();if(Math.abs(video.currentTime-anchor.time)>.01)await new Promise((resolve,reject)=>{const cleanup=()=>{clearTimeout(timer);video.removeEventListener('seeked',done);signal?.removeEventListener('abort',abort);},done=()=>{cleanup();resolve();},abort=()=>{cleanup();reject(signal.reason||new DOMException('定位已取消','AbortError'));},timer=setTimeout(()=>{cleanup();reject(new Error('视频定位超时，请重新定位。'));},8000);video.addEventListener('seeked',done,{once:true});signal?.addEventListener('abort',abort,{once:true});video.currentTime=anchor.time;});
 }

 signal?.throwIfAborted();await nextTick();if(!regionPicker.value)throw new Error('区域定位尚未就绪。');return regionPicker.value.locate(anchor,options);
}

function close() { if (!props.suspended && !props.controlsBlocked) emit("close"); }
useModalFocus(modalOpen, panel, { initialFocus: closeButton, returnFocus: computed(() => props.returnFocus), onEscape: escapePreview });
usePreviewPage(pageOpen, panel, { initialFocus: backButton, returnFocus: computed(() => props.returnFocus), onEscape: escapePreview, suspended: () => props.suspended });
watch(() => props.file?.id, () => { classifiedPage.value = false; }, { flush: 'sync' });
watch(resolvedFile, file => { if (file?.kind === 'prototype') classifiedPage.value = true; }, { flush: 'sync' });

function revokeObjectUrl() {
  if (objectUrl.value) URL.revokeObjectURL(objectUrl.value);
  objectUrl.value = "";
}
watch(error, value => { if (value) emit('load-error', value); });

function resetPreview() {
  publicData.reset();
  bridge.reset();
  displayReady.value = false;
  previewOperation?.release(); previewOperation = null;
  attachmentTasks.releaseOwner(taskOwner);
  revokeObjectUrl();
  source.value = ""; original.value = null; error.value = ""; loading.value = false; rendering.value = false;
  notice.value = "";
  frameNotice.value = ""; initializedBoot = ""; documentRevision = -1; frameLoaded = false; retiredBoots.clear();
  textContent.value = ""; documentHtml.value = ""; worksheets.value = []; activeSheetIndex.value = 0; imageScale.value = 1;
  resolvedFile.value = null;
  window.clearTimeout(renderTimer); window.clearTimeout(probeTimer);
}

async function fetchBlob(file, signal, force = false) {
  const { meta, blob } = await fetchPreviewFile(file, { signal, force });
  signal?.throwIfAborted();
  resolvedFile.value = { ...file, ...meta, output_format: meta === file ? undefined : meta.output_format,
    public_data: meta !== file && meta.public_data === true };
  return blob;
}

function normalizeText(value, file) {
  if (attachmentContentType(file) === "application/json" || file.name.toLowerCase().endsWith(".json")) {
    try { return JSON.stringify(JSON.parse(value), null, 2); } catch { return value; }
  }
  return value;
}

async function renderDocx(blob) {
  const [{ default: mammoth }, { default: DOMPurify }] = await Promise.all([import("mammoth"), import("dompurify")]);
  const result = await mammoth.convertToHtml(
    { arrayBuffer: await blob.arrayBuffer() },
    { convertImage: mammoth.images.imgElement(async (image) => ({ src: `data:${image.contentType};base64,${await image.read("base64")}` })) },
  );
  return DOMPurify.sanitize(result.value, {
    USE_PROFILES: { html: true },
    FORBID_TAGS: ["form", "input", "button", "script", "style"],
    FORBID_ATTR: ["style"],
  });
}

async function renderSpreadsheet(blob, file) {
  let sheets;
  if (attachmentExtension(file) === "csv" || attachmentContentType(file) === "text/csv") {
    const { default: Papa } = await import("papaparse");
    const parsed = Papa.parse(decodeAttachmentText(await blob.arrayBuffer()), { skipEmptyLines: false });
    sheets = [{ sheet: "CSV", data: parsed.data }];
  } else if (attachmentExtension(file) === "xls" || attachmentContentType(file) === "application/vnd.ms-excel") {
    const module = await import("xlsx");
    const XLSX = module.default || module;
    const workbook = XLSX.read(await blob.arrayBuffer(), { type: "array", cellDates: true });
    sheets = workbook.SheetNames.map((sheetName) => ({
      sheet: sheetName,
      data: XLSX.utils.sheet_to_json(workbook.Sheets[sheetName], { header: 1, raw: true, defval: "" }),
    }));
  } else {
    const { default: readExcelFile } = await import("read-excel-file/browser");
    sheets = await readExcelFile(blob);
  }
  return sheets.map((sheet) => {
    const rows = sheet.data || [];
    const truncated = rows.length > SHEET_ROW_LIMIT || rows.some((row) => row.length > SHEET_COLUMN_LIMIT);
    return {
      name: sheet.sheet || "工作表",
      rows: rows.slice(0, SHEET_ROW_LIMIT).map((row) => row.slice(0, SHEET_COLUMN_LIMIT).map((cell) => cell instanceof Date ? cell.toLocaleDateString("zh-CN") : cell)),
      truncated,
    };
  });
}

async function load(force = false) {
  const file = props.file, current = ++sequence;
  loadController?.abort(); downloadController?.abort(); downloadBusy.value = false;
  resetPreview();
  if (!file) return;
  emit('load-start');
  previewOperation = attachmentTasks.registerOperation({ owner: taskOwner, cancel: cancelPreviewOperation });
  const limitMessage = previewLimitMessage(kind.value, size.value);
  if (kind.value === "unsupported" || limitMessage) {
    error.value = limitMessage || "该文件暂不支持在线预览，请下载原文件查看";
    previewOperation?.release(); previewOperation = null;
    return;
  }
  loading.value = true;
  loadController = new AbortController();
  const isCurrent = () => !disposed && current === sequence;
  try {
    if (kind.value === 'folder') {
      if (file.localFolder) resolvedFile.value = file;
      else {
        const address = file.downloadUrl.replace(/content\/.*$/, '') + (file.project_scope === 'deleted' ? '?project_scope=deleted' : '');
        resolvedFile.value = { ...file, ...await apiGet(address) };
      }
      if (!isCurrent()) return;
      loading.value = false; rendering.value = true; return;
    }
    const blob = await fetchBlob(file, loadController.signal, force);
    if (!isCurrent()) return;
    original.value = blob;
    const metadata = { ...resolvedFile.value, contentType: resolvedFile.value?.contentType || blob.type, size: blob.size };
    resolvedFile.value = metadata;
    const previewKind = attachmentPreviewKind(metadata);
    const actualLimit = previewLimitMessage(previewKind, blob.size);
    if (actualLimit) { error.value = actualLimit; return; }
    if (previewKind === "html") {
      const html = decodeHtml(await blob.arrayBuffer());
      if (!isCurrent()) return;
      if (!html.trim()) throw new Error("文件内容为空，无法预览");
      const runtime = await import('virtual:prototype-preview-runtime');
      if (!isCurrent()) return;
      channel.value = createPreviewChannel();
      source.value = buildPreviewDocument(html, channel.value, { ...runtime, publicData: usesPublicDataRuntime.value });
      startFrameRender();
    } else if (previewKind === "text") {
      const content = normalizeText(decodeAttachmentText(await blob.arrayBuffer()), metadata);
      if (isCurrent()) textContent.value = content;
    } else if (previewKind === "docx") {
      const html = await renderDocx(blob);
      if (isCurrent()) documentHtml.value = html;
    } else if (previewKind === "spreadsheet") {
      const sheets = await renderSpreadsheet(blob, metadata);
      if (isCurrent()) worksheets.value = sheets;
    } else if (["image", "video"].includes(previewKind)) {
      const mime = preferredPreviewMime(previewKind, metadata);
      const displayBlob = mime && blob.type !== mime ? blob.slice(0, blob.size, mime) : blob;
      objectUrl.value = URL.createObjectURL(displayBlob);
    } else if (previewKind !== "pdf") error.value = "该文件暂不支持在线预览，请下载原文件查看";
    if (isCurrent()) {
      if (!error.value && ["text", "docx", "spreadsheet"].includes(previewKind)) { loading.value = false; await nextTick(); await Promise.all([...(panel.value?.querySelectorAll(".prototype-preview-document img") || [])].map(image => image.decode())); if (isCurrent()) previewReady(); }
    }
  } catch (reason) {
    if (!disposed && current === sequence) {
      previewOperation?.release(); previewOperation = null;
      if (reason?.name !== 'AbortError') evictPreviewFile(file);
      error.value = reason.message || "附件预览失败，请重试";
    }
  } finally {
    if (!disposed && current === sequence) loading.value = false;
  }
}

async function download() {
  if (!props.file || props.file.localFolder || props.suspended || props.controlsBlocked || downloadBusy.value) return;
  const file = props.file, current = sequence;
  downloadBusy.value = true;
  downloadController = new AbortController();
  try {
    await trackDownload(file, ({ signal, onProgress }) => readPreviewResponse(file.downloadUrl, signal, "no-store", onProgress), blob => {
      if (disposed || current !== sequence || props.suspended) throw abortError();
    const url = URL.createObjectURL(blob);
    downloadUrls.add(url);
    const link = document.createElement("a");
    link.href = url; link.download = file.name + (kind.value === 'folder' ? '.zip' : ''); document.body.appendChild(link); link.click(); link.remove();
    window.setTimeout(() => { URL.revokeObjectURL(url); downloadUrls.delete(url); }, 1000);
    }, { signal: downloadController.signal, taskContext: { owner: taskOwner } });
  } catch (reason) {
    if (!disposed && current === sequence && reason.name !== "AbortError") notice.value = reason.message || "附件下载失败，请重试";
  } finally { if (!disposed && current === sequence) downloadBusy.value = false; }
}

function startFrameRender() {
  rendering.value = true;
  window.clearTimeout(renderTimer);
  const current = sequence, boot = initializedBoot, revision = documentRevision;
  renderTimer = window.setTimeout(() => {
    if (disposed || current !== sequence || boot !== initializedBoot || revision !== documentRevision || !rendering.value) return;
    rendering.value = false;
    frameNotice.value = '原型页面加载较慢，可继续等待或重新加载。';
  }, 20000);
}

function probeFrame() {
  window.clearTimeout(probeTimer);
  const current = sequence, target = frame.value?.contentWindow, expectedChannel = channel.value, boot = initializedBoot, revision = documentRevision;
  if (!open.value || !source.value || !target) return;
  let attempts = 0;
  const isCurrent = () => !disposed && current === sequence && target === frame.value?.contentWindow && expectedChannel === channel.value && boot === initializedBoot && revision === documentRevision;
  const probe = () => {
    if (!isCurrent()) return;
    target.postMessage({ type: 'prototype-preview-probe', channel: expectedChannel, bootId: boot, documentRevision: revision }, '*');
    probeTimer = window.setTimeout(() => {
      if (!isCurrent()) return;
      rendering.value = false;
      frameNotice.value = '暂未收到原型页面响应，可继续等待或重新加载。';
      // A probe sent during document replacement can be lost. Retry without
      // reloading the document or discarding the prototype's current state.
      if (++attempts < 3) probe();
    }, 4000);
  };
  probe();
}

function handleMessage(event) {
  const file = props.file, requestSequence = sequence, requestRevision = documentRevision, requestBoot = initializedBoot;
  const publicDataActive = () => props.previewActive && !props.suspended && !props.locating && !props.candidateVisible;
  if (publicData.handle(event, {
    target: frame.value?.contentWindow, channel: channel.value, bootId: initializedBoot, revision: documentRevision,
    file, enabled: publicDataAvailable.value && publicDataActive(),
    current: () => !disposed && sequence === requestSequence && documentRevision === requestRevision
      && initializedBoot === requestBoot && file === props.file && publicDataActive(),
  })) return;
  if (!open.value || event.source !== frame.value?.contentWindow || event.origin !== "null"
    || event.data?.type !== "prototype-preview" || event.data?.channel !== channel.value) return;
  const data = event.data;
  if (data.action === 'ready') {
    if (!/^[a-f0-9]{32}$/.test(data.bootId || '') || data.bootId === initializedBoot || retiredBoots.has(data.bootId)) return;
    if (initializedBoot) retiredBoots.add(initializedBoot);
    publicData.reset();
    initializedBoot = data.bootId;
    documentRevision = 0; frameLoaded = false;
    window.clearTimeout(probeTimer); frameNotice.value = '';
    startFrameRender();
    frame.value.contentWindow.postMessage({ type: 'prototype-preview-init', channel: channel.value, bootId: initializedBoot, html: source.value }, '*');
    return;
  }
  if (data.bootId !== initializedBoot || !Number.isSafeInteger(data.documentRevision) || data.documentRevision < 0) return;
  if (data.action === 'rebuilding') {
    if (data.documentRevision <= documentRevision) return;
    bridge.reset(); publicData.reset(); documentRevision = data.documentRevision; frameLoaded = false;
    window.clearTimeout(probeTimer); frameNotice.value = '';
    startFrameRender(); probeFrame();
    return;
  }
  if (data.documentRevision !== documentRevision) return;
  if (data.action === 'alive' || data.action === 'loaded') {
    window.clearTimeout(probeTimer); frameNotice.value = '';
    if (data.action === 'loaded' && !frameLoaded) {
      frameLoaded = true; previewReady(); rendering.value = false; window.clearTimeout(renderTimer);
    }
  }
  else if (data.action === 'navigating') { publicData.reset(); probeFrame(); }
  else if (event.data.action === "resource-error") notice.value = "部分资源未能加载，可能缺少配套文件或依赖不可用。可重新加载或下载查看。";
  else if (event.data.action === "script-error") notice.value = "原型中的部分脚本执行失败，可能影响交互。可重新加载或下载查看。";
  else if (event.data.action === "policy-error") notice.value = event.data.detail === 'form-action'
    ? '原型的真实表单发送已被阻止，可使用原型内的本地保存操作。'
    : '原型引用的部分资源或浏览器能力受预览隔离限制，可能影响内容或交互。可重新加载或下载查看。';
  else if (event.data.action === "navigation-error") notice.value = '原型尝试重定向至其他页面，已保留当前预览；请检查原型是否包含完整的页面与资源。';
  else if (!props.suspended && !props.locating && props.previewActive && event.data.action === "close") escapePreview();
  else if (!props.suspended && !props.locating && props.previewActive && event.data.action === "focus-forward") focusAfterPreview();
  else if (!props.suspended && !props.locating && props.previewActive && event.data.action === "focus-back") focusBeforePreview();
}

function changeImageScale(delta) { imageScale.value = Math.min(3, Math.max(0.25, Number((imageScale.value + delta).toFixed(2)))); }
function handleNativePreviewError() { evictPreviewFile(props.file); error.value = "浏览器无法读取该附件内容，请下载原文件查看"; }
function handlePdfError(message) { evictPreviewFile(props.file); error.value = message || "PDF 预览失败，请重试或下载原文件查看"; }

function reload() { if (!props.controlsBlocked && !props.suspended) return load(true); }
function invalidateActivePreview() {
  ++sequence; loadController?.abort(); downloadController?.abort(); resetPreview();
  if (props.file) emit('close');
}
watch(() => props.file, () => load(), { immediate: true });
watch([() => props.previewActive, () => props.suspended, () => props.locating, () => props.candidateVisible],
  ([active, suspended, locating, candidate]) => { if (!active || suspended || locating || candidate) publicData.reset(); });
let previewIdentity = previewCacheIdentity(loadLoginSession());
function handlePreviewIdentityChange() {
  const next = previewCacheIdentity(loadLoginSession());
  if (next !== previewIdentity) { previewIdentity = next; deviceIdentity.value = next; invalidateActivePreview(); }
}


onMounted(() => { window.addEventListener("message", handleMessage); window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handlePreviewIdentityChange); });
onBeforeUnmount(() => {
  disposed = true; ++sequence; loadController?.abort(); downloadController?.abort(); resetPreview();
  window.removeEventListener("message", handleMessage);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handlePreviewIdentityChange);
  downloadUrls.forEach(url => URL.revokeObjectURL(url)); downloadUrls.clear();
});
</script>

<template>
  <Teleport :disabled="embedded" :to="pageMode ? PREVIEW_PAGE_HOST : 'body'">
    <div v-if="open" class="prototype-preview-backdrop" :class="{ 'prototype-preview-page': pageMode, 'is-embedded': embedded }" :style="nested ? { zIndex: 'var(--mj-layer-dialog-menu, 180)' } : undefined" v-backdrop-dismiss="pageMode ? undefined : close" :inert="suspended ? true : undefined" :aria-hidden="suspended ? 'true' : undefined">
      <section ref="panel" class="prototype-preview-dialog" :class="{ 'preview-split-dialog': workspace, 'sidebar-collapsed': collapsed }" :style="{ '--preview-sidebar-width': `${sidebarWidth}px` }" :role="embedded ? 'region' : pageMode ? 'main' : 'dialog'" :aria-modal="embedded || pageMode ? undefined : 'true'" :aria-label="embedded || pageMode ? `原型预览：${name}` : undefined" :aria-labelledby="embedded || pageMode ? undefined : titleId" tabindex="-1" @click.stop>
        <header v-if="!embedded" class="prototype-preview-header">
          <div class="prototype-preview-heading">
            <button v-if="pageMode" ref="backButton" type="button" class="prototype-button prototype-preview-back" :disabled="controlsBlocked || suspended" @click="close"><ArrowLeft :size="16" aria-hidden="true"/>返回</button>
            <template v-else><h2 :id="titleId">原型预览</h2><span :title="name">{{ name }}</span><small>{{ subtitle }}</small></template>
          </div>
          <slot name="navigation"/>
          <div class="prototype-preview-actions" ref="headerActions">
            <slot name="mode-control"/>
            <PreviewDeviceSettings v-if="previewActive && ['html','folder'].includes(kind)" ref="devicePopover" :model-value="deviceSettings" :metrics="deviceMetrics" :disabled="deviceBlocked" @update:model-value="setDeviceSettings" @open-change="setDeviceOpen"/>
            <slot name="marker-controls" :ready="displayReady && !loading && !error && !unavailable" :kind="kind"/>
            <template v-if="!workspace">
            <slot name="before-reload" :ready="displayReady && !loading && !error"/>
            <button ref="reloadButton" type="button" class="prototype-button" :disabled="loading || (rendering && kind !== 'folder') || controlsBlocked" @click="reload"><RotateCcw :size="16" />重新加载</button>
            <button v-if="!file?.localFolder" type="button" class="prototype-button" :disabled="downloadBusy || controlsBlocked" @click="download"><Download :size="16" />{{ downloadBusy ? '下载中…' : '下载原文件' }}</button>
            </template>
            <button v-if="workspace && previewActive" type="button" class="icon-button prototype-icon-button" data-preview-location-preserve :aria-label="collapsed ? (editing ? '展开编辑侧栏' : '展开提议侧栏') : (editing ? '收起编辑侧栏' : '收起提议侧栏')" :aria-expanded="!collapsed" :disabled="controlsBlocked" @click="toggleSidebar"><PanelRightOpen v-if="collapsed" :size="18"/><PanelRightClose v-else :size="18"/></button>
            <button v-if="!pageMode" ref="closeButton" type="button" class="prototype-icon-button" aria-label="关闭原型预览" :disabled="controlsBlocked" @click="close"><X :size="20" /></button>
          </div>
        </header>
        <div v-show="previewActive" :id="panelId ? `${panelId}-preview` : undefined" :role="panelId ? 'tabpanel' : undefined" :aria-labelledby="panelId ? `${panelId}-tab-preview` : undefined" :inert="!previewActive || undefined" ref="splitBody" class="prototype-preview-workspace" :class="{ 'is-split': workspace, 'is-collapsed': collapsed, 'is-dragging': dragging, 'is-editing': editing }">
        <div class="prototype-preview-column">
        <slot v-if="!workspace" name="proposal-status"/>
        <slot v-if="workspace" name="annotation-overlay"/>
        <p v-if="notice || frameNotice" class="prototype-preview-notice" role="status">{{ notice || frameNotice }}</p>
        <slot name="build-controls"/>
        <slot name="candidate" :focus="focusAfterPreview"/>
        <slot v-if="locating" name="location-view"/><div v-show="!locating && !candidateVisible" :inert="locating || candidateVisible || undefined" ref="contentRoot" class="prototype-preview-content" :class="{'is-monochrome':monochrome}" :aria-busy="previewLoading">
          <PreviewLoadingIndicator v-if="previewLoading" :page="pageMode" />
          <div v-if="error || unavailable" class="prototype-preview-error" role="alert"><FileQuestion :size="28" /><p>{{ unavailable || error }}</p><div class="prototype-preview-error-actions"><button type="button" class="prototype-button" @click="reload">重试预览</button><button v-if="!file?.localFolder" type="button" class="prototype-button" :disabled="downloadBusy" @click="download">{{ downloadBusy ? '下载中…' : '下载原文件' }}</button></div></div>
          <template v-if="!error && !unavailable && kind === 'image' && objectUrl">
            <div class="prototype-preview-image-tools"><button type="button" aria-label="缩小" title="缩小" @click="changeImageScale(-0.25)"><ZoomOut :size="16" /></button><span>{{ Math.round(imageScale * 100) }}%</span><button type="button" aria-label="放大" title="放大" @click="changeImageScale(0.25)"><ZoomIn :size="16" /></button><button type="button" aria-label="恢复原始比例" title="恢复原始比例" @click="imageScale = 1"><RotateCcw :size="15" /></button></div>
            <div class="prototype-preview-image-stage"><img :src="objectUrl" :alt="name" :style="{ transform: `scale(${imageScale})` }" @load="previewReady" @error="handleNativePreviewError" /></div>
          </template>
          <div v-if="!error && !unavailable && kind === 'video' && objectUrl" class="prototype-preview-video"><video :src="objectUrl" controls @loadeddata="previewReady" @error="handleNativePreviewError" :aria-label="name" style="max-width: 100%; max-height: 100%" /></div>
          <PrototypePdfPreview ref="pdfFrame" v-if="!error && !unavailable && kind === 'pdf' && original" :blob="original" :name="name" @ready="previewReady" @error="handlePdfError" />
          <div v-if="!error && !unavailable && kind === 'text'" class="prototype-preview-text-layer"><pre class="prototype-preview-text">{{ textContent }}</pre></div>
          <div v-if="!error && !unavailable && kind === 'docx'" class="prototype-preview-document-layer"><article class="prototype-preview-document" v-html="documentHtml" /></div>
          <div v-if="!error && !unavailable && kind === 'spreadsheet'" class="prototype-preview-workbook">
            <nav v-if="worksheets.length" class="prototype-preview-sheets" aria-label="工作表"><button v-for="(sheet, index) in worksheets" :key="`${sheet.name}-${index}`" type="button" :class="{ active: activeSheetIndex === index }" :aria-current="activeSheetIndex === index ? 'true' : undefined" @click="activeSheetIndex = index">{{ sheet.name }}</button></nav>
            <div v-if="activeSheet" class="prototype-preview-table-wrap"><table :aria-label="`附件表格：${name}`"><tbody><tr v-for="(row, rowIndex) in activeSheet.rows" :key="rowIndex"><th scope="row">{{ rowIndex + 1 }}</th><td v-for="(cell, cellIndex) in row" :key="cellIndex">{{ cell }}</td></tr></tbody></table><div v-if="!activeSheet.rows.length" class="prototype-preview-sheet-empty">当前工作表没有内容</div></div>
            <div v-else class="prototype-preview-sheet-empty">工作簿中没有可显示的工作表</div>
            <p v-if="activeSheet?.truncated" class="prototype-preview-truncated">在线预览仅显示前 {{ SHEET_ROW_LIMIT }} 行、{{ SHEET_COLUMN_LIMIT }} 列，完整内容请下载查看。</p>
          </div>
          <PreviewDeviceStage v-if="['html','folder'].includes(kind)" :settings="deviceSettings" :fixed-viewport="fixedViewport" @metrics="deviceMetrics=$event">
          <FolderPreviewFrame ref="folderFrame" :monochrome="monochrome" :selection-enabled="pickMode && !deviceOpen && !suspended && previewActive" :selection-locked="pickLocked" :selection-markers="pickMarkers" @selected="emit('selected',$event)" @selection-escape="!locating && emit('selection-escape')" @selection-dismiss="emit('selection-dismiss')" @selection-edit="emit('selection-edit',$event)" @location-dismiss="emit('location-dismiss',$event)" v-if="!error && !unavailable && !loading && kind === 'folder' && resolvedFile" :key="sequence" :file="resolvedFile" :suspended="suspended || (controlsBlocked && !selection?.selected.value) || !previewActive" @progress="folderProgress" @ready="rendering = false; previewReady()" @error="rendering = false; error = $event.message" @notice="frameNotice = $event" @escape="!locating && escapePreview()" @focus="focusAfterPreview"/>
          <iframe v-if="!error && !unavailable && source" :key="channel" ref="frame" :src="`/prototype-management/preview.html?__prototype_channel=${channel}`" :title="`原型预览：${name}`" sandbox="allow-scripts allow-modals allow-downloads allow-forms" @load="probeFrame" credentialless referrerpolicy="no-referrer" tabindex="0" />
          </PreviewDeviceStage>
          <PreviewElementMarkers v-if="monochrome && source && displayReady && previewActive && !suspended && !locating && !error && !unavailable" ref="elementMarkers" :positions="bridge.positions.value" :surface="htmlSurface" :locked="pickLocked" @activate="bridge.activateMarker" @dismiss="emit('selection-dismiss')"/>
          <PreviewRegionPicker :monochrome="monochrome" v-if="(workspace || embedded) && !locating && previewActive && !suspended && !['html','folder'].includes(kind) && displayReady" ref="regionPicker" :enabled="pickMode" :locked="pickLocked" :surface="regionSurface" :context="regionContext" :markers="pickMarkers" @selected="emit('selected',$event)" @escape="emit('selection-escape')" @marker-edit="emit('selection-edit',$event)"/>
        </div>
        </div>
        <PreviewSidebarDivider v-show="workspace && !collapsed" class="prototype-preview-divider" :width="sidebarWidth" :minimum="minimum" :maximum="maximum" :controls="`${titleId}-sidebar`" :label="editing ? '调整编辑对话区域宽度' : '调整提议侧栏宽度'" :disabled="controlsBlocked||suspended||!previewActive" :dragging="dragging" @start="resizeStart" @move="resizeMove" @end="resizeEnd" @resize-key="resizeKey"/>
        <aside v-show="workspace && !collapsed" :id="`${titleId}-sidebar`" ref="sidebar" class="prototype-preview-sidebar" :aria-label="editing ? '项目编辑侧栏' : '原型提议侧栏'" data-preview-sidebar><slot name="sidebar" :visible="workspace && !collapsed && previewActive"/></aside>
        <footer v-if="workspace" v-show="!collapsed && !editing" :inert="editing || undefined" class="prototype-preview-footer" aria-label="原型预览操作">
          <div class="prototype-preview-status"><slot name="proposal-status"/></div>
          <div ref="footerActions" class="prototype-preview-composer-slot"><slot name="composer" :ready="displayReady && !loading && !error" :reload="reload" :download="download" :download-allowed="!file?.localFolder" :blocked="controlsBlocked || loading || downloadBusy">          <div ref="footerActions" class="prototype-preview-actions">
            <slot name="before-reload" :ready="displayReady && !loading && !error"/>
            <button ref="reloadButton" type="button" class="prototype-button" :disabled="loading || (rendering && kind !== 'folder') || controlsBlocked" @click="reload"><RotateCcw :size="16" />重新加载</button>
            <button v-if="!file?.localFolder" type="button" class="prototype-button" :disabled="downloadBusy || controlsBlocked" @click="download"><Download :size="16" />{{ downloadBusy ? '下载中…' : '下载原文件' }}</button>
          </div></slot></div>
        </footer>
        </div>
        <slot name="panels"/>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.prototype-preview-backdrop.is-embedded{position:relative;inset:auto;padding:0;background:transparent;display:flex;flex:1;min-height:0;width:100%;height:100%;z-index:auto}.is-embedded>.prototype-preview-dialog{width:100%;height:100%;max-height:none;max-width:none;border:0;border-radius:0;box-shadow:none}.is-embedded .prototype-preview-actions{display:none}

.prototype-preview-backdrop.prototype-preview-page { padding:0; background:var(--mj-surface); z-index:auto; }
.prototype-preview-page > .prototype-preview-dialog { border:0; border-radius:0; box-shadow:none; }
.prototype-preview-page .prototype-preview-heading { align-items:center; }
.prototype-preview-page .prototype-preview-header {
  --preview-header-height:46px;
  --preview-header-control-height:32px;
  /* Inherit compact metrics through slotted controls as well as local buttons. */
  --mj-control-height:var(--preview-header-control-height);
  --mj-field-height:var(--preview-header-control-height);
  box-sizing:border-box;
  height:var(--preview-header-height);
  min-height:var(--preview-header-height);
  padding:6px 12px;
}
.prototype-preview-page .prototype-preview-heading { gap:6px; }
.prototype-preview-page .prototype-preview-actions { gap:4px; }
.prototype-preview-page .prototype-preview-header .prototype-button,
.prototype-preview-page .prototype-preview-header .prototype-icon-button,
.prototype-preview-page .prototype-preview-header .icon-button { min-height:var(--preview-header-control-height); height:var(--preview-header-control-height); }
.prototype-preview-page .prototype-preview-header .prototype-preview-back { min-height:var(--preview-header-control-height); padding:4px 9px; }
.prototype-preview-page .prototype-preview-header .prototype-icon-button,
.prototype-preview-page .prototype-preview-header .icon-button { width:var(--preview-header-control-height); }
.prototype-preview-back { display:inline-flex; flex-shrink:0; align-items:center; gap:6px; }

.prototype-preview-backdrop { --prototype-preview-inset: 16px; position: fixed; inset: 0; z-index: var(--mj-layer-dialog); display: flex; align-items: center; justify-content: center; padding: var(--prototype-preview-inset); background: rgb(15 23 42 / 40%); }
.prototype-preview-dialog { display: flex; width: 100%; height: 100%; min-width: 0; flex-direction: column; overflow: hidden; border: 1px solid var(--mj-border); border-radius: var(--mj-dialog-radius); background: var(--mj-surface); box-shadow: 0 20px 60px rgb(15 23 42 / 20%); }
.prototype-preview-header { display: flex; flex-shrink: 0; align-items: center; justify-content: space-between; gap: var(--mj-space); border-bottom: 1px solid var(--mj-border); padding: 12px 16px; }
.prototype-preview-heading { display: flex; min-width: 0; align-items: baseline; gap: 8px; }
.prototype-preview-heading h2 { flex-shrink: 0; margin: 0; font-size: 16px; font-weight: 600; color: var(--mj-text); }
.prototype-preview-heading span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; color: var(--mj-muted); font-size: 13px; }
.prototype-preview-heading small { flex-shrink: 0; color: var(--mj-muted); font-size: 11px; }
.prototype-preview-actions { display: flex; flex-shrink: 0; align-items: center; gap: 8px; }
.prototype-preview-content { position: relative; min-height: 0; flex: 1; overflow: auto; background: #f1f5f9; }
.prototype-preview-notice { flex-shrink: 0; margin: 0; border-bottom: 1px solid var(--mj-border); padding: 8px 16px; background: #fffbeb; color: #92400e; font-size: 12px; }
.prototype-preview-content > iframe { display: block; width: 100%; height: 100%; border: 0; background: white; }
.prototype-preview-error { position: absolute; inset: 0; z-index: 2; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--mj-space); background: var(--mj-surface); color: var(--mj-muted); }
.prototype-preview-error { color: var(--mj-danger); text-align: center; }
.prototype-preview-error p { margin: 0; }
.prototype-preview-error-actions { display: flex; gap: 8px; }
.prototype-preview-image-tools { position: sticky; top: 0; z-index: 1; display: flex; height: 48px; align-items: center; justify-content: center; gap: 6px; border-bottom: 1px solid var(--mj-border); background: rgb(255 255 255 / 94%); }
.prototype-preview-image-tools button { display: inline-flex; width: 30px; height: 30px; align-items: center; justify-content: center; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); background: var(--mj-surface); color: var(--mj-body); cursor: pointer; }
.prototype-preview-image-tools span { width: 50px; color: var(--mj-body); font-size: 11px; text-align: center; }
.prototype-preview-image-stage { display: flex; min-width: 100%; min-height: calc(100% - 48px); align-items: center; justify-content: center; overflow: auto; padding: 24px; }
.prototype-preview-image-stage img { display: block; max-width: 100%; max-height: calc(100dvh - 150px); transform-origin: center; transition: transform 120ms ease; }
.prototype-preview-text { min-height: 100%; margin: 0; background: white; padding: 22px 24px; color: #1e293b; font: 12px/1.75 ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; tab-size: 2; white-space: pre-wrap; word-break: break-word; }
.prototype-preview-document { width: min(820px, calc(100% - 32px)); min-height: calc(100% - 32px); margin: 16px auto; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); background: white; padding: 36px 44px; color: #1e293b; font-size: 13px; line-height: 1.75; box-shadow: 0 1px 2px rgb(15 23 42 / 5%); }
.prototype-preview-document :deep(img) { max-width: 100%; height: auto; }
.prototype-preview-document :deep(table) { display: block; max-width: 100%; overflow: auto; border-collapse: collapse; }
.prototype-preview-document :deep(td), .prototype-preview-document :deep(th) { border: 1px solid #cbd5e1; padding: 5px 8px; }
.prototype-preview-workbook { display: flex; height: 100%; min-height: 0; flex-direction: column; background: white; }
.prototype-preview-sheets { display: flex; min-height: 42px; flex: 0 0 auto; gap: 4px; overflow-x: auto; border-bottom: 1px solid var(--mj-border); background: #f8fafc; padding: 7px 10px 0; }
.prototype-preview-sheets button { height: 34px; flex: 0 0 auto; border: 1px solid transparent; border-bottom: 0; border-radius: 6px 6px 0 0; background: transparent; padding: 0 12px; color: var(--mj-muted); font-size: 12px; cursor: pointer; }
.prototype-preview-sheets button.active { border-color: var(--mj-border); background: white; color: var(--mj-primary); font-weight: 700; }
.prototype-preview-table-wrap { min-height: 0; flex: 1; overflow: auto; }
.prototype-preview-table-wrap table { border-collapse: separate; border-spacing: 0; color: var(--mj-body); font-size: 11px; white-space: nowrap; }
.prototype-preview-table-wrap th, .prototype-preview-table-wrap td { min-width: 96px; max-width: 320px; overflow: hidden; border-right: 1px solid #e5edf6; border-bottom: 1px solid #e5edf6; padding: 6px 8px; text-align: left; text-overflow: ellipsis; }
.prototype-preview-table-wrap th { position: sticky; left: 0; z-index: 1; min-width: 46px; width: 46px; background: #f8fafc; color: var(--mj-muted); text-align: center; }
.prototype-preview-sheet-empty { padding: 48px; color: var(--mj-muted); text-align: center; }
.prototype-preview-truncated { flex: 0 0 auto; margin: 0; border-top: 1px solid #bfdbfe; background: #eff6ff; padding: 8px 14px; color: #1d4ed8; font-size: 11px; }

.prototype-preview-workspace { display:flex; flex:1; min-height:0; min-width:0; }
.prototype-preview-column { display:flex; flex:1; flex-direction:column; min-height:0; min-width:0; overflow:hidden; }
.prototype-preview-workspace.is-split { display:grid; grid-template-columns:minmax(0,1fr) var(--preview-sidebar-width); grid-template-rows:minmax(0,1fr) auto; }
.is-split > .prototype-preview-column { grid-column:1; grid-row:1 / 3; }
.is-split.is-editing > .prototype-preview-sidebar { grid-row:1 / 3; }
.prototype-preview-sidebar { grid-column:2; grid-row:1; min-width:0; min-height:0; overflow:hidden; background:var(--mj-surface); }
.prototype-preview-composer-slot{min-width:0}.prototype-preview-footer { grid-column:2; grid-row:2; display:flex; flex-direction:column; min-width:0; background:var(--mj-surface); }
.prototype-preview-footer > .prototype-preview-actions { flex-wrap:wrap; padding:10px 12px; gap:8px; }
.prototype-preview-status { max-height:150px; overflow:auto; }
.is-split.is-collapsed { grid-template-columns:minmax(0,1fr); grid-template-rows:minmax(0,1fr); }
.is-split.is-collapsed > .prototype-preview-column { grid-row:1; }
.is-dragging { cursor:col-resize; user-select:none; }
.is-dragging :deep(iframe) { pointer-events:none; }
.preview-split-dialog:not(.sidebar-collapsed) :deep(.attachment-task-panel) { right:calc(var(--preview-sidebar-width) + 44px); bottom:32px; width:min(320px,calc(var(--prototype-desktop-width) - var(--preview-sidebar-width) - 80px)); }
.preview-split-dialog.sidebar-collapsed :deep(.attachment-task-panel) { bottom:32px; }

/* Filters belong to presentation layers, outside the evidence-capture roots. */
.is-monochrome :deep(.preview-device-viewport > iframe),.is-monochrome .prototype-preview-image-stage,.is-monochrome .prototype-preview-video,.is-monochrome .prototype-preview-text-layer,.is-monochrome .prototype-preview-document-layer,.is-monochrome .prototype-preview-table-wrap,.is-monochrome :deep(.pdf-page){filter:grayscale(1)}
.prototype-preview-video,.prototype-preview-text-layer{height:100%;min-height:100%}.prototype-preview-document-layer{display:flow-root;min-height:100%}
</style>
