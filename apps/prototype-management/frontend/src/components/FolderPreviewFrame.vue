<script setup>
import PreviewElementMarkers from './PreviewElementMarkers.vue';
import { useElementPickerBridge } from '../composables/element-picker-bridge.js';
import { onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue';
import { createFolderPreview, FOLDER_ROOT } from '../ui/folder-preview-client.js';
import { createPreviewChannel } from '../prototypePreview.js';
import { folderManifest, folderResource, folderAuthorize, folderBatch, readPreviewPublicData } from '../ui/folder-api.js';
import { createPreviewPublicDataHost } from '../ui/preview-public-data.js';
import { LOGIN_SESSION_CHANGE_EVENT, loadLoginSession, previewCacheIdentity } from '../session.js';
const props = defineProps({
  file: Object, suspended: Boolean, monochrome: Boolean, selectionEnabled: Boolean, selectionLocked: Boolean, selectionMarkers: Array,
  trackViewport: Boolean, initialViewport: Object,
});
const emit = defineEmits(['ready','error','notice','escape','focus','progress','selected','selection-escape','selection-dismiss','selection-edit','location-dismiss']);
const frame = ref(null), channel = ref(''), generation = ref(0), loading = ref(true), failure = ref('');
const compiled = shallowRef(null), elementMarkers=ref(null);
function htmlSurface(){return frame.value;}
let watchdog;
let controller, engine, bootId = '', ticket = 0, history = [], index = -1;
let documentTicket = 0, lastViewport = null, restoreEntry = '';
let publicDataAvailable = false, publicDataIdentity = '';
const publicData = createPreviewPublicDataHost(readPreviewPublicData);
function samePublicDataIdentity() { return publicDataIdentity === previewCacheIdentity(loadLoginSession()); }
function resetPublicDataOnIdentityChange() { if (!samePublicDataIdentity()) publicData.reset(); }
const mode=()=>({enabled:props.selectionEnabled&&!props.suspended,locked:props.selectionLocked,externalMarkers:props.monochrome&&!props.suspended,markers:props.selectionMarkers||[]});
const bridge=useElementPickerBridge({state:()=>({target:frame.value?.contentWindow,element:frame.value,channel:channel.value,boot:bootId,revision:0,file:props.file,folder:true}),mode,emit,navigate:(anchor,{signal}={})=>show(FOLDER_ROOT+(anchor.pagePath||'')+(anchor.route||''),false,false,signal)});
watch([()=>props.monochrome,()=>props.selectionEnabled,()=>props.selectionLocked,()=>props.selectionMarkers,()=>props.suspended],()=>bridge.sync(),{deep:true});
const baseUrl = import.meta.env.BASE_URL;
function packageUrl(value) {
  if (typeof value !== 'string' || !value.startsWith('/') || value.length > 8192) return null;
  try {
    const url = new URL(value, FOLDER_ROOT);
    return url.origin === FOLDER_ROOT && !url.username && !url.password ? url : null;
  } catch { return null; }
}
function readViewport(value) {
  if (!Number.isFinite(value?.x) || !Number.isFinite(value?.y)) return null;
  const url = packageUrl(value.url);
  if (!url) return null;
  return { url: url.pathname + url.search + url.hash, page: packageUrl(value.page)?.pathname, x: value.x, y: value.y };
}
function fail(error, current = ticket) {
  if (current !== ticket || controller?.signal.aborted) return;
  lastViewport = null; restoreEntry = '';
  bridge.reset(); publicData.reset(); clearTimeout(watchdog); failure.value = error.message; loading.value = false;
  controller?.abort(); engine?.dispose(); compiled.value = null; emit('error', error);
}
function documentFailed(error, current) {
  if (current !== ticket || controller?.signal.aborted || error.name === 'AbortError') return;
  if (restoreEntry && !error.fatal && ![401, 403].includes(Number(error.status || error.code))) {
    void show(restoreEntry, true);
    return;
  }
  fail(error, current);
}
function activity() {
  clearTimeout(watchdog);
  const current = ticket;
  watchdog = setTimeout(() => documentFailed(new Error('原型加载长时间没有响应，请重新加载'), current), 45000);
}
function progress(value) {
  if (controller?.signal.aborted || !loading.value) return;
  activity(); emit('progress', value);
}

async function show(url, replace = false, historyMove = false, signal, restore = null) {
  signal?.throwIfAborted();
  const current = ++ticket;
  publicData.reset();
  restoreEntry = restore?.entry || ''; lastViewport = null;
  loading.value = true; failure.value = ''; emit('progress', { phase: 'parsing', loaded: 0, total: 0 }); activity();
  try {
    bridge.reset();
    const nextChannel = createPreviewChannel();
    const viewportOptions = props.trackViewport ? { track: true, page: restore?.page, scroll: restore?.scroll } : undefined;
    const next = await engine.document(url, nextChannel, 0, viewportOptions);
    signal?.throwIfAborted();
    if (current !== ticket || controller.signal.aborted) return;
    if (!historyMove) { if (replace && index >= 0) history[index] = next.url; else { history.splice(index + 1); history.push(next.url); index++; } }
    documentTicket = current; compiled.value = next; bootId = ''; channel.value = nextChannel; generation.value++;
  } catch (error) {
    if (signal?.aborted && current === ticket) {
      documentTicket = current; clearTimeout(watchdog); loading.value = false;
    } else documentFailed(error, current);
  }
}
async function receive(event) {
  const data = event.data;
  const publicDataTicket = documentTicket, file = props.file, target = frame.value?.contentWindow;
  if (publicData.handle(event, {
    target, channel: channel.value, bootId, revision: 0,
    file, enabled: publicDataAvailable && !props.suspended,
    current: () => publicDataTicket === ticket && file === props.file && target === frame.value?.contentWindow
      && !controller?.signal.aborted && samePublicDataIdentity(),
  })) return;
  if (event.source !== frame.value?.contentWindow || event.origin !== 'null' || data?.channel !== channel.value ||
      controller?.signal.aborted || (props.trackViewport && documentTicket !== ticket)) return;
  if (data.type === 'prototype-preview' && data.action === 'ready') {
    if (bootId || !/^[a-f0-9]{32}$/.test(data.bootId || '')) return;
    bootId = data.bootId;
    const current=ticket, document=compiled.value; let assets;
    try { assets=await engine.pack(document.html); } catch(error) { documentFailed(error, current); return; }
    if(current!==ticket || controller.signal.aborted)return;
    activity(); emit('progress', { phase: 'rendering', loaded: 0, total: 0 });
    frame.value.contentWindow.postMessage({ type: 'prototype-preview-init', channel: channel.value, bootId, html: document.html, folderAssets:assets }, '*', assets.map(a=>a.bytes)); return;
  }
  if (data.type !== 'folder-preview' || data.bootId !== bootId) return;
  const current = ticket, targetWindow = event.source;
  if (['read','asset','document'].includes(data.action)) {
    if (!Number.isSafeInteger(data.id) || typeof data.url !== 'string') return;
    try {
      let result;
      if(data.action==='document'){ const doc=await engine.document(data.url,channel.value,data.depth); result={html:doc.html,assets:await engine.pack(doc.html)}; }
      else if(data.action==='asset'){const url=await engine.asset(data.url);result={url,assets:await engine.pack(url)};}
      else result=await engine.read(data.url,data.module,compiled.value.inlineModules);
      if (current === ticket && !controller.signal.aborted) targetWindow.postMessage({ type: 'folder-response', channel: channel.value, bootId, id: data.id, ...result }, '*', result.bytes ? [result.bytes] : (result.assets || []).map(a=>a.bytes));
    } catch (error) {
      if(current===ticket && (error.fatal || [401,403].includes(Number(error.status || error.code)))) { fail(error, current);return; }
      if (current === ticket && !controller.signal.aborted) targetWindow.postMessage({ type: 'folder-response', channel: channel.value, bootId, id: data.id, error: error.message }, '*');
    }
  } else if (data.action === 'loaded') {
    restoreEntry = '';
    if (props.trackViewport) lastViewport = readViewport(data.viewport);
    clearTimeout(watchdog); loading.value = false; emit('ready');
  } else if (data.action === 'viewport') {
    if (props.trackViewport && !props.suspended && !loading.value) lastViewport = readViewport(data.viewport) || lastViewport;
  } else if (data.action === 'failed') documentFailed(new Error(data.error || '原型页面启动失败'), current);
  else if (data.action === 'error') emit('notice', data.error);
  else if (!props.suspended) {
    if (data.action === 'navigate') void show(data.url, data.replace);
    else if (data.action === 'history') { if (data.replace) history[index] = data.url; else { history.splice(index + 1); history.push(data.url); index++; } }
    else if (['back','forward','go'].includes(data.action)) { const delta = data.action === 'back' ? -1 : data.action === 'forward' ? 1 : Number(data.delta); const next = index + delta; if (next >= 0 && next < history.length) { index = next; void show(history[index], true, true); } }
    else if (data.action === 'escape') emit('escape');
    else if (data.action === 'focus') emit('focus', data.backwards);
  }
}
async function load() {
  bridge.reset(); ticket++; clearTimeout(watchdog); controller?.abort(); engine?.dispose(); window.removeEventListener('message', receive);
  publicData.reset(); publicDataAvailable = false; publicDataIdentity = previewCacheIdentity(loadLoginSession());
  controller = new AbortController(); const signal = controller.signal;
  lastViewport = null; restoreEntry = '';
  history = []; index = -1; compiled.value = null; loading.value = true; failure.value = ''; activity();
  if (!props.file) return;
  const viewport = props.trackViewport && readViewport(props.initialViewport);
  try {
    const manifest = props.file.localFolder ? { capabilities: { resource_batches: true }, entry_path: props.file.entryPath || props.file.localFolder.entryPath, files: props.file.localFolder.files.map((f,i) => ({ id: String(i), path: f.path, size: f.file.size, type: f.file.type })) } : await folderManifest(props.file, signal);
    signal.throwIfAborted();
    const file = props.file;
    publicDataAvailable = file.buildArtifact === true && manifest.output_format === 'single_html' && manifest.public_data === true;
    const readBatch = file.localFolder
      ? async files => ({ localEntries: await Promise.all(files.map(async resource => [resource.id, await file.localFolder.files[Number(resource.id)].file.arrayBuffer()])) })
      : (files, requestSignal) => folderBatch(file, files, requestSignal);
    const next = await createFolderPreview({ file, manifest, signal, onProgress: value => { if (!signal.aborted) progress(value); }, authorize: file.localFolder ? async () => {} : requestSignal => folderAuthorize(file, requestSignal), readBatch, read: (resource, requestSignal) => file.localFolder ? file.localFolder.files[Number(resource.id)].file : folderResource(file, resource.id, requestSignal), onNotice: value => { if(!signal.aborted) emit('notice', value); } });
    if (signal.aborted) { next.dispose(); return; }
    engine = next;
    window.addEventListener('message', receive);
    const entry = FOLDER_ROOT + '/' + encodeURI(manifest.entry_path);
    if (viewport) {
      await show(FOLDER_ROOT + viewport.url, false, false, signal, { entry, page: viewport.page, scroll: { x: viewport.x, y: viewport.y } });
    }
    else await show(entry);
  } catch (error) { if (!signal.aborted) fail(error); }
}
watch(() => props.file, load, { immediate: true });
watch(() => props.suspended, suspended => { if (suspended) publicData.reset(); });
onMounted(() => window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, resetPublicDataOnIdentityChange));
onBeforeUnmount(() => {
  bridge.reset(); publicData.reset(); ticket++; clearTimeout(watchdog); controller?.abort(); engine?.dispose();
  window.removeEventListener('message', receive); window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, resetPublicDataOnIdentityChange);
});
defineExpose({ focusMarker:id=>elementMarkers.value?.focus(id), focusMarkers:()=>elementMarkers.value?.focus(), reload: load, focus: id => {if(props.monochrome&&id&&elementMarkers.value?.focus(id))return;frame.value?.focus();if(id)bridge.focusMarker(id);}, selectionMode:()=>bridge.sync(), locate:bridge.locate, clearLocation:bridge.clearLocation, locationGeometry:bridge.locationGeometry, captureScene:bridge.capture, wouldNavigate:bridge.wouldNavigate, viewport: () => lastViewport && { ...lastViewport } });
</script>
<template>
  <div class="folder-preview-frame" :aria-busy="loading">
    <p v-if="failure" role="alert">{{ failure }}</p>
    <PreviewElementMarkers v-if="compiled && monochrome && !loading && !suspended" ref="elementMarkers" :positions="bridge.positions.value" :surface="htmlSurface" :locked="selectionLocked" @activate="bridge.activateMarker" @dismiss="emit('selection-dismiss')"/>
    <iframe :class="{'is-monochrome':monochrome}" v-if="compiled" :key="generation" ref="frame" :src="`${baseUrl}preview.html?__prototype_channel=${channel}`" :title="`原型文件夹：${file.name}`" sandbox="allow-scripts allow-modals allow-forms" credentialless referrerpolicy="no-referrer" />
  </div>
</template>
<style scoped>
.folder-preview-frame{position:relative;flex:1;min-width:0;min-height:0;width:100%;height:100%}.folder-preview-frame iframe{width:100%;height:100%;border:0;background:white}
.folder-preview-frame iframe.is-monochrome{filter:grayscale(1)}
</style>
