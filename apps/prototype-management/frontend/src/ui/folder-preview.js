import { captureVisibleScene } from './annotation-scene-capture.js';
import { installElementPicker } from './preview-element-picker.js';
import { deferSrcdocFrame } from './preview-srcdoc.js';
import { parse as parseHtml } from 'parse5';
import { transformFolderScript } from './folder-script.js';
import { deferFolderFonts } from './folder-fonts.js';
import { installFolderFonts } from './folder-font-runtime.js';
import { encodeFolderPage, decodeFolderPage } from './folder-page-cache.js';
export { transformFolderScript } from './folder-script.js';
import valueParser from 'postcss-value-parser';
import moduleShim from 'es-module-shims?raw';
import { storageRuntime } from 'virtual:prototype-preview-runtime';
import { installFolderRuntime } from './folder-preview-runtime.js';
import { installPreviewPublicData } from './preview-public-data.js';
import { decodeHtml, previewPolicyFor } from '../prototypePreview.js';

export const FOLDER_ROOT = 'https://prototype.invalid';
const attr = value => String(value).replaceAll('&', '&amp;').replaceAll('"', '&quot;').replaceAll('<', '&lt;');
const script = value => String(value).replace(/<\/script/gi, '<\\/script');
const mimeFor = path => /\.(?:m?js)$/i.test(path) ? 'text/javascript' : /\.css$/i.test(path) ? 'text/css' : /\.json$/i.test(path) ? 'application/json' : null;

export function createFolderPreview({ manifest, read, authorize = async () => {}, signal, onNotice = () => {}, onProgress = () => {}, readTimeoutMs = 30000, readConcurrency = 6, cacheBytes = true, deferFonts = true, cacheGet = async () => null, cachePut = async () => {}, yieldToUI = async () => {}, buildCandidate = false, applicationOrigin }) {
  const files = new Map(manifest.files.map(f => [f.path, f])), inlineStore = new Map();
  const builtSingleHtml = buildCandidate && manifest.output_format === 'single_html';
  const urls = new Set(), blobsByUrl = new Map(), byteCache = new Map(), assetCache = new Map(), pending = new Map();
  let cachedBytes = 0, assetBytes = 0, disposed = false, activeReads = 0, readCount = 0, loadedBytes = 0;
  const readQueue = [], assetDependencies = new Map(), blobDependencies = new Map(), blobPaths = new Map();
  const check = () => { signal?.throwIfAborted(); if (disposed) throw new DOMException('预览已关闭', 'AbortError'); };
  const resolve = (value, base) => new URL(String(value), base || FOLDER_ROOT + '/');
  function pathOf(target) {
    const url = resolve(target);
    if (url.origin !== FOLDER_ROOT) throw new Error('原型资源不在当前文件夹内');
    try { return decodeURIComponent(url.pathname.slice(1)).normalize('NFC'); } catch { throw new Error('原型资源路径编码无效'); }
  }
  function stopQueuedReads() {
    for (const task of readQueue.splice(0)) task.reject(new DOMException('预览已关闭', 'AbortError'));
  }
  signal?.addEventListener('abort', stopQueuedReads, { once: true });
  async function readFile(file) {
    check();
    const release = await new Promise((resolve, reject) => {
      const start = () => {
        activeReads++;
        resolve(() => { activeReads--; readQueue.shift()?.start(); });
      };
      if (activeReads < readConcurrency) start(); else readQueue.push({ start, reject });
    });
    const request = new AbortController();
    const abort = () => request.abort();
    signal?.addEventListener('abort', abort, { once: true });
    let timer;
    try {
      check();
      return await Promise.race([
        read(file, request.signal),
        new Promise((_, reject) => { timer = setTimeout(() => { reject(Object.assign(new Error('原型资源读取超时：' + file.path + '，请重新加载'), { name: 'TimeoutError' })); request.abort(); }, readTimeoutMs); }),
      ]);
    } finally { clearTimeout(timer); signal?.removeEventListener('abort', abort); release(); }
  }
  async function bytes(target) {
    check(); const path = pathOf(target), file = files.get(path);
    if (!file) throw new Error('缺少原型资源：' + path);
    // The content endpoint authorizes every fresh read. Only cached bytes need
    // a separate current-permission check before they can be reused.
    const cached = byteCache.get(path);
    if (cached) { await authorize(signal); check(); return cached; }
    if (pending.has(path)) return pending.get(path);
    const job = (async () => {
      const blob = await readFile(file); check();
      if (blob.size !== file.size) throw new Error('原型资源读取不完整：' + path);
      readCount++; loadedBytes += blob.size; onProgress({ phase: 'reading', count: readCount, loaded: loadedBytes, total: 0 });
      if (cacheBytes && blob.size <= 32 * 1048576) {
        while (cachedBytes + blob.size > 64 * 1048576 && byteCache.size) {
          const key = byteCache.keys().next().value; cachedBytes -= byteCache.get(key).size; byteCache.delete(key);
        }
        byteCache.set(path, blob); cachedBytes += blob.size;
      }
      return blob;
    })().finally(() => pending.delete(path)); pending.set(path, job); return job;
  }
  function blobUrl(blob) { check(); if (assetBytes + blob.size > 512 * 1048576 || urls.size >= 10000) throw new Error('当前预览资源超过内存上限，请重新加载或简化原型'); assetBytes += blob.size; const value = URL.createObjectURL(blob); urls.add(value); blobsByUrl.set(value,blob); return value; }
  const cacheKey = (kind, file) => JSON.stringify([kind, file.id, file.path, file.size, file.sha256 || '']);
  const fatal = error => error.fatal || ['AbortError', 'TimeoutError', 'IntegrityError'].includes(error.name) || [401, 403].includes(Number(error.status || error.code)) || Number(error.status || error.code) >= 500;
  async function scriptCode(code, file) {
    const key = cacheKey('script', file), cached = await cacheGet(key);
    if (cached) return cached.text();
    await yieldToUI(); check();
    const output = transformFolderScript(typeof code === 'string' ? code : await code.text());
    await cachePut(key, new Blob([output], { type: 'text/javascript' })); return output;
  }
  async function rewriteCss(text, base, chain = new Set()) {
    const file = files.get(pathOf(base)), key = file && /\.css$/i.test(file.path) && cacheKey('css', file);
    const cached = key && await cacheGet(key);
    await yieldToUI(); check();
    const parsed = cached ? valueParser('') : valueParser(deferFonts ? deferFolderFonts(text, base, FOLDER_ROOT) : text), nodes = [];
    if (cached) parsed.nodes = JSON.parse(await cached.text());
    else if (key && /\.css$/i.test(file.path)) await cachePut(key, new Blob([JSON.stringify(parsed.nodes)], { type: 'application/json' }));
    parsed.walk(node => { if (node.type === 'function' && node.value.toLowerCase() === 'url') nodes.push(node); });
    for (const node of nodes) {
      const raw = valueParser.stringify(node.nodes).trim().replace(/^(['"])(.*)\1$/, '$2');
      if (!raw || /^(?:data:|blob:|#)/i.test(raw)) continue;
      try { const target = resolve(raw, base); if (target.origin === FOLDER_ROOT) node.nodes = [{ type: 'string', quote: '"', value: await asset(target.href, chain) }]; }
      catch (error) { if (fatal(error)) throw error; onNotice(error.message); }
    }
    let result = parsed.toString();
    const matches = [...result.matchAll(/@import\s+(["'])([^"']+)\1/g)];
    for (const m of matches) { const target = resolve(m[2], base); if (target.origin === FOLDER_ROOT) result = result.replace(m[0], '@import url("' + await asset(target.href, chain) + '")'); }
    return result;
  }
  async function asset(target, chain = new Set()) {
    check(); const resolved = resolve(target), path = pathOf(resolved), key = path;
    if (chain.has(path)) return 'data:text/css,';
    const caller = [...chain].at(-1);
    if (caller) {
      const reaches = (from, seen = new Set()) => {
        if (from === caller) return true;
        if (seen.has(from)) return false;
        seen.add(from); return [...(assetDependencies.get(from) || [])].some(next => reaches(next, seen));
      };
      // Parallel stylesheet preparation must not deadlock on circular @imports.
      if (reaches(path)) return 'data:text/css,';
      if (!assetDependencies.has(caller)) assetDependencies.set(caller, new Set());
      assetDependencies.get(caller).add(path);
    }
    if (assetCache.has(key)) { await authorize(signal); return (await assetCache.get(key)) + resolved.hash; }
    const next = new Set(chain); next.add(path);
    const work = (async () => { const resourceUrl = FOLDER_ROOT + '/' + encodeURI(path); const blob = await bytes(resourceUrl); let content = blob, type = mimeFor(path) || files.get(path).type;
    if (/\.css$/i.test(path)) content = new Blob([await rewriteCss(await blob.text(), resourceUrl, next)], { type });
    else if (/\.(?:m?js)$/i.test(path)) content = new Blob([await scriptCode(blob, files.get(path))], { type });
    else if (blob.type !== type) content = blob.slice(0, blob.size, type);
    const value = blobUrl(content); blobPaths.set(value, path); return value; })(); assetCache.set(key, work); try { return (await work) + resolved.hash; } catch (error) { assetCache.delete(key); throw error; }
  }
  async function document(target, channel, depth = 0, viewport) {
    check(); if(!Number.isSafeInteger(depth) || depth < 0 || depth > 5) throw new Error('原型嵌套页面不能超过 5 层'); let url = resolve(target || manifest.entry_path, FOLDER_ROOT + '/'), path = pathOf(url);
    if (viewport?.page) {
      path = pathOf(viewport.page);
      if (!files.has(path) || !/\.html?$/i.test(path)) throw new Error('保存的原型页面已不可用');
    } else if (!files.has(path)) {
      if (/\.[^/]+$/.test(path.split('/').at(-1))) throw new Error('原型页面不存在：' + path);
      path = manifest.entry_path;
    }
    const viewportConfig = viewport?.track
      ? { track: true, page: '/' + path.split('/').map(encodeURIComponent).join('/'), scroll: viewport.scroll }
      : undefined;
    const sourceBlob = await bytes(FOLDER_ROOT + '/' + encodeURI(path));
    const pageKey = cacheKey(builtSingleHtml ? 'page-single-html' : deferFonts ? 'page-fonts' : 'page', files.get(path));
    const cachedPage = await cacheGet(pageKey);
    if (cachedPage) {
      check();
      const page = await decodeFolderPage(cachedPage, (blob, dependencies, resourcePath) => {
        const value = blobUrl(blob); blobDependencies.set(value, dependencies);
        if (resourcePath) { assetCache.set(resourcePath, Promise.resolve(value)); blobPaths.set(value, resourcePath); }
        return value;
      });
      check(); onProgress({ phase: 'parsing', count: readCount, loaded: loadedBytes, total: 0 });
      return finishDocument(page, url, baseForPage(path, page.base), channel, depth, viewportConfig);
    }
    const source = decodeHtml(await sourceBlob.arrayBuffer());
    const treeKey = cacheKey('html', files.get(path)), cachedTree = await cacheGet(treeKey);
    await yieldToUI(); check();
    const tree = cachedTree ? JSON.parse(await cachedTree.text()) : parseHtml(source, { sourceCodeLocationInfo: true });
    if (!cachedTree) await cachePut(treeKey, new Blob([JSON.stringify(tree, (key, value) => key === 'parentNode' ? undefined : value)], { type: 'application/json' }));
    let base = new URL('/' + encodeURI(path), FOLDER_ROOT);
    function findBase(n) { if(n.tagName==='base'){ const value=n.attrs?.find(a=>a.name==='href')?.value; if(value){ const candidate=resolve(value,base); if(candidate.origin===FOLDER_ROOT)base=candidate; } } for(const child of n.childNodes||[])findBase(child); } findBase(tree);
    const edits = [], jobs = [], modules = [], inlineModules = new Map();
    const imports = { imports: {}, scopes: {} }; let inlineIndex = 0, redirect = null;
    function walk(node) {
      const loc = node.sourceCodeLocation, attributes = Object.fromEntries((node.attrs || []).map(a => [a.name, a.value]));
      const srcdoc = deferSrcdocFrame(node, edits);
      if (loc && (node.tagName === 'base' || node.tagName === 'meta' && /^(content-security-policy|refresh)$/i.test(attributes['http-equiv'] || ''))) {
        if (/^refresh$/i.test(attributes['http-equiv'] || '')) { const m = attributes.content?.match(/^[\d.]+\s*;\s*url\s*=\s*["']?(.+?)["']?$/i); if (m) redirect = resolve(m[1], base).href; }
        edits.push([loc.startOffset, loc.endOffset, '']); return;
      }
      const content = node.childNodes?.filter(n => n.nodeName === '#text').map(n => n.value).join('') || '';
      if (node.tagName === 'script' && loc) {
        if (builtSingleHtml && (attributes.type === 'module' || attributes.type === 'importmap')) return;
        if (/^importmap(?:-shim)?$/.test(attributes.type || '')) {
          const map = JSON.parse(content);
          for (const [key,value] of Object.entries(map.imports || {})) imports.imports[key] = resolve(value, base).href;
          for (const [scope, values] of Object.entries(map.scopes || {})) imports.scopes[resolve(scope, base).href] = Object.fromEntries(Object.entries(values).map(([k,v]) => [k, resolve(v, base).href]));
          edits.push([loc.startOffset, loc.endOffset, '']); return;
        }
        if (attributes.type === 'module') {
          const moduleUrl = attributes.src ? resolve(attributes.src, base).href : resolve('__inline_' + (++inlineIndex) + '.js', base).href;
          if (!attributes.src) inlineModules.set(moduleUrl, transformFolderScript(content));
          modules.push(moduleUrl); edits.push([loc.startOffset, loc.endOffset, '']); return;
        }
        if (!attributes.src && (!attributes.type || /javascript|ecmascript/.test(attributes.type))) {
          edits.push([loc.startTag.endOffset, loc.endTag?.startOffset ?? loc.endOffset, script(transformFolderScript(content))]);
        }
      }
      if (node.tagName === 'style' && loc) jobs.push(rewriteCss(content, base).then(css => edits.push([loc.startTag.endOffset, loc.endTag.startOffset, css])));
      for (const a of node.attrs || []) {
        const position = loc?.attrs?.[a.name]; if (!position) continue;
        if (srcdoc && (a.name === 'src' || a.name === 'srcdoc')) continue;
        if (/^on/.test(a.name)) { edits.push([position.startOffset, position.endOffset, a.name + '="' + attr(transformFolderScript(a.value)) + '"']); continue; }
        if (a.name === 'style') { jobs.push(rewriteCss(a.value, base).then(css => edits.push([position.startOffset, position.endOffset, 'style="' + attr(css) + '"']))); continue; }
        if (!builtSingleHtml && (a.name === 'integrity' || a.name === 'crossorigin' || a.name === 'rel' && /(?:modulepreload|preload|prefetch)/.test(a.value))) { edits.push([position.startOffset, position.endOffset, '']); continue; }
        if (a.name === 'href' && ['a','area'].includes(node.tagName)) { edits.push([position.startOffset, position.endOffset, 'href="#" data-folder-href="' + attr(resolve(a.value, base).href) + '"']); continue; }
        if (a.name === 'srcset' && !builtSingleHtml) {
          jobs.push((async () => {
            const values = [];
            for (const part of a.value.split(',')) { const [value, ...rest] = part.trim().split(/\s+/); if (value) values.push((await asset(resolve(value, base).href)) + ' ' + rest.join(' ')); }
            edits.push([position.startOffset, position.endOffset, 'srcset="' + attr(values.join(', ')) + '"']);
          })()); continue;
        }
        if (!['src','href','poster','data'].includes(a.name) || a.name === 'href' && node.tagName !== 'link' || /^(?:data:|blob:|#)/i.test(a.value)) continue;
        const target = resolve(a.value, base);
        if (target.origin !== FOLDER_ROOT) continue;
        if (node.tagName === 'iframe') { edits.push([position.startOffset, position.endOffset, 'src="about:blank" data-folder-document="' + attr(target.href) + '" sandbox="allow-scripts allow-modals allow-forms"']); continue; }
        jobs.push(asset(target.href).then(value => {
          edits.push([position.startOffset, position.endOffset, a.name + '="' + attr(value) + '" data-folder-' + a.name + '="' + attr(target.href) + '"']);
        }).catch(error => {
          if (fatal(error)) throw error;
          edits.push([position.startOffset, position.endOffset, a.name + '="data:,"']); onNotice(error.message);
        }));
      }
      for (const child of node.childNodes || []) walk(child);
      if (node.content) walk(node.content);
    }
    walk(tree); await Promise.all(jobs); check();
    onProgress({ phase: 'parsing', count: readCount, loaded: loadedBytes, total: 0 });
    let html = source;
    for (const [start,end,text] of edits.sort((a,b) => b[0] - a[0])) html = html.slice(0,start) + text + html.slice(end);
    const page = { html, imports, modules, redirect, inlineModules: [...inlineModules], base: base.href };
    // Snapshot preparation is optional background work. It must not delay first
    // paint, and a closed/changed identity cannot publish the completed result.
    void (async () => {
      const resources = await collect(html); check();
      const snapshot = await encodeFolderPage(page, resources, blobPaths); check();
      if (snapshot) await cachePut(pageKey, snapshot);
    })().catch(error => { if (error.name !== 'AbortError') console.debug('Folder page cache unavailable:', error.message); });
    return finishDocument(page, url, base, channel, depth, viewportConfig);
  }
  function baseForPage(path, saved) { return new URL(saved || '/' + encodeURI(path), FOLDER_ROOT); }
  function finishDocument(page, url, base, channel, depth, viewport) {
    let html = page.html;
    const { imports, modules, redirect } = page;
    const inlineModules = new Map(page.inlineModules);
    const publicData = builtSingleHtml && depth === 0;
    const bootstrap = `(${installFolderRuntime.toString()})(${JSON.stringify({channel,page:url.href,base:base.href,depth,root:FOLDER_ROOT,files:[...files.keys()],deferFonts,viewport,builtSingleHtml})}, ${installFolderFonts.toString()}, (config)=>(${installElementPicker.toString()})(config,${captureVisibleScene.toString()}), ${publicData ? installPreviewPublicData.toString() : 'null'});`;
    const policy = builtSingleHtml && applicationOrigin ? previewPolicyFor(page.html, applicationOrigin)
      : "default-src 'none';script-src 'unsafe-inline' 'unsafe-eval' blob: data:;style-src 'unsafe-inline' blob: data:;img-src blob: data:;font-src blob: data:;media-src blob: data:;connect-src blob: data:;worker-src blob: data:;frame-src blob: data:;object-src 'none';base-uri 'none';form-action 'none'";
    const prefix = '<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="' + attr(policy) + '"><script>' + script(storageRuntime) + '</script><script>' + script(bootstrap) + '</script>' + (builtSingleHtml ? '' : '<script>' + script(moduleShim) + '</script>');
    const loaded = redirect ? '__folderLocation.replace(' + JSON.stringify(redirect) + ');' : 'await window.__folderLoaded();';
    const run = builtSingleHtml ? `addEventListener('DOMContentLoaded',async()=>{try{${loaded}}catch(e){window.__folderFailed(e);}});`
      : `importShim.addImportMap(${JSON.stringify(imports)});(async()=>{for(const url of ${JSON.stringify(modules)})await importShim(url);${loaded}})().catch(e=>window.__folderFailed(e));`;
    // Insert runtime inside the real head before original parser-blocking scripts.
    const head = html.match(/<head\b[^>]*>/i);
    html = head ? html.slice(0,head.index + head[0].length) + prefix + html.slice(head.index + head[0].length) : prefix + html;
    html += '<script>' + script(run) + '</script>';
    for(const [key,value] of inlineModules) inlineStore.set(key,value);
    return { html, url: url.href, inlineModules };
  }
  async function collect(value) {
    const entries = [], seen = new Set();
    async function visit(key) {
      key = key.split('#')[0]; if (seen.has(key) || !blobsByUrl.has(key)) return;
      seen.add(key); const blob = blobsByUrl.get(key);
      let dependencies = blobDependencies.get(key);
      if (!dependencies) {
        dependencies = blob.type === 'text/css' ? (await blob.text()).match(/blob:[^"'()\s<>]+/g) || [] : [];
        blobDependencies.set(key, dependencies);
      }
      for (const child of dependencies) await visit(child);
      entries.push({ key, blob, dependencies });
    }
    for (const key of String(value).match(/blob:[^"'()\s<>]+/g) || []) await visit(key);
    return entries;
  }
  async function pack(value) {
    return Promise.all((await collect(value)).map(async ({ key, blob }) => ({ key, mime: blob.type, bytes: await blob.arrayBuffer() })));
  }
  return { document, asset, pack, async read(target, module, inlineModules) {
    check(); const key = resolve(target).href;
    if (inlineStore.has(key)) { await authorize(signal); check(); return { bytes: new TextEncoder().encode(inlineStore.get(key)).buffer, mime: 'text/javascript' }; }
    const blob = await bytes(target), path = pathOf(target);
    if (module && /\.(?:m?js)$/i.test(path)) return { bytes: new TextEncoder().encode(await scriptCode(blob, files.get(path))).buffer, mime: 'text/javascript' };
    return { bytes: await blob.arrayBuffer(), mime: mimeFor(path) || files.get(path).type };
  }, dispose() { disposed = true; signal?.removeEventListener('abort', stopQueuedReads); stopQueuedReads(); urls.forEach(URL.revokeObjectURL); urls.clear(); blobsByUrl.clear(); byteCache.clear(); assetCache.clear(); assetDependencies.clear(); blobDependencies.clear(); blobPaths.clear(); inlineStore.clear(); } };
}
