// Serialized into an opaque sandbox. No application credentials enter this function.
export function installFolderRuntime({ channel, page, base, depth = 0, root, files, deferFonts = false, viewport, builtSingleHtml = false }, installFonts, installPicker, installPublicData) {
  const bootId = window.__mjPrototypePreviewBootstrap.bootId;
  const publicData = installPublicData?.({ channel, bootId, revision: () => 0, hostOrigin: new URL(location.href).origin });
  if (publicData) {
    addEventListener('message', publicData.receive);
    addEventListener('pagehide', publicData.reset);
  }
  let current = new URL(page), sequence = 0;
  const trackViewport = depth === 0 && viewport?.track;
  let viewportFrame = 0;
  const viewportState = () => ({
    url: current.pathname + current.search + current.hash, page: viewport.page, x: window.scrollX, y: window.scrollY,
  });
  function send(action, value = {}) {
    parent.postMessage({ type: 'folder-preview', channel, bootId, action, ...value }, '*');
    if (action === 'history') scheduleViewport();
  }
  function scheduleViewport() {
    if (!trackViewport || viewportFrame) return;
    viewportFrame = requestAnimationFrame(() => {
      viewportFrame = 0;
      send('viewport', { viewport: viewportState() });
    });
  }
  if (trackViewport) addEventListener('scroll', scheduleViewport, { passive: true });
  const pending = new Map(), children = new WeakMap(), assetUrls=new Map(window.__mjPrototypePreviewBootstrap.folderAssetUrls || []);
  const picker=installPicker?.({ channel, bootId, depth, revision:()=>window.__mjPrototypePreviewBootstrap.documentRevision||0, frameRevision:frame=>children.get(frame)?.sequence, page:()=>({pagePath:current.pathname+current.search,route:current.hash}), isControlledFrame:frame=>children.has(frame), navigateFrame:(frame,path)=>childPage(frame,path,true),onFocus:backwards=>send('focus',{backwards}),onEscape:()=>send('escape'),navigateRoute:route=>{const before=current.href;current.hash=route;send('history',{url:current.href,replace:true});dispatchEvent(new HashChangeEvent('hashchange',{oldURL:before,newURL:current.href}));picker?.pageChanged();} });
  function materializeFolderAssets(entries, mapping = new Map()) {
  for (const item of entries || []) {
    if (mapping.has(item.key)) continue;
    let content = item.bytes;
    if (item.mime === 'text/css') { let text = new TextDecoder().decode(content); for (const [key,url] of mapping) text = text.replaceAll(key,url); content = text; }
    mapping.set(item.key, URL.createObjectURL(new Blob([content],{type:item.mime})));
  }
  return mapping;
}
  const nativeFetch = window.fetch.bind(window), nativeSet = Element.prototype.setAttribute, nativeRemove = Element.prototype.removeAttribute;
  function url(value) { return new URL(String(value), base); }
  function local(value) { try { return url(value).origin === root; } catch { return false; } }
  function request(action, value, signal) {
    signal?.throwIfAborted();
    return new Promise((resolve, reject) => {
      const id = ++sequence;
      const timer = setTimeout(() => { pending.delete(id); reject(new Error('原型资源读取超时')); }, 60000);
      const abort = () => { pending.delete(id); clearTimeout(timer); signal?.removeEventListener('abort', abort); send('cancel', { id }); reject(new DOMException('读取已取消', 'AbortError')); };
      pending.set(id, { resolve, reject, done: () => { clearTimeout(timer); signal?.removeEventListener('abort', abort); } });
      signal?.addEventListener('abort', abort, { once: true });
      send(action, { id, ...value });
    });
  }
  function childBoot({channel,bootId},materialize) {
    function ready(event){const data=event.data;if(event.source!==parent||data?.type!=='folder-child-init'||data.channel!==channel||data.bootId!==bootId)return;removeEventListener('message',ready);const assets=materialize(data.assets);let html=data.html;for(const [key,url]of assets)html=html.replaceAll(key,url);window.__mjPrototypePreviewBootstrap={channel,bootId,documentRevision:data.pickerRevision||0,folderAssetUrls:[...assets]};document.open();document.write(html);document.close();}
    addEventListener('message',ready);parent.postMessage({type:'folder-child-ready',channel,bootId},'*');
  }
  async function childPage(element, target, replace = false, move = false) {
    const state=children.get(element)||{sequence:0,urls:[],index:-1};children.set(element,state);
    const generation=++state.sequence;
    try{
      const parsed=url(target);if(parsed.origin!==root)throw new Error('嵌套页面不能离开当前原型文件夹');
      const response=await request('document',{url:parsed.href,depth:depth+1});if(generation!==state.sequence||!element.isConnected)return;
      if(!move){if(replace&&state.index>=0)state.urls[state.index]=parsed.href;else{state.urls.splice(state.index+1);state.urls.push(parsed.href);state.index++;}}
      nativeSet.call(element,'sandbox','allow-scripts allow-modals allow-forms');
      state.response={...response,pickerRevision:generation};
      const bootstrap='<script>('+childBoot.toString()+')('+JSON.stringify({channel,bootId})+','+materializeFolderAssets.toString()+');<'+ '/script>';
      if(picker)picker.setManagedSrcdoc(element,bootstrap);else element.srcdoc=bootstrap;
    }catch(error){send('error',{error:error.message});}
  }
  addEventListener('message', event => {
    const data = event.data;
    const child=[...document.querySelectorAll('iframe')].find(f=>f.contentWindow===event.source);
    if(child&&data?.type==='folder-child-ready'&&data.channel===channel&&data.bootId===bootId){const state=children.get(child);if(state?.response){const response=state.response;state.response=null;child.contentWindow.postMessage({...response,type:'folder-child-init',channel,bootId},'*',(response.assets||[]).map(a=>a.bytes));}return;}
    if(child&&data?.type==='folder-preview'&&data.channel===channel&&data.bootId===bootId){
      if(['read','asset','document'].includes(data.action))request(data.action,{url:data.url,module:data.module,depth:data.depth}).then(response=>child.contentWindow?.postMessage({type:'folder-response',channel,bootId,...response,id:data.id},'*')).catch(error=>child.contentWindow?.postMessage({type:'folder-response',channel,bootId,id:data.id,error:error.message},'*'));
      else if(data.action==='navigate')void childPage(child,data.url,data.replace);
      else if(data.action==='history'){const state=children.get(child);if(state){if(data.replace)state.urls[state.index]=data.url;else{state.urls.splice(state.index+1);state.urls.push(data.url);state.index++;}}}
      else if(['back','forward','go'].includes(data.action)){const state=children.get(child),delta=data.action==='back'?-1:data.action==='forward'?1:Number(data.delta),next=(state?.index??0)+delta;if(state&&next>=0&&next<state.urls.length){state.index=next;void childPage(child,state.urls[next],true,true);}}
      else if(['error','escape','focus'].includes(data.action))send(data.action,{error:data.error,backwards:data.backwards});
      return;
    }
    if (event.source !== parent || data?.type !== 'folder-response' || data.channel !== channel || data.bootId !== bootId) return;
    const task = pending.get(data.id);
    if (!task) return;
    pending.delete(data.id); task.done();
    if (data.error) task.reject(new Error(data.error)); else task.resolve(data);
  });
  async function fetchLocal(input, options = {}) {
    const target = url(input instanceof Request ? input.url : input);
    if (target.origin !== root) {
      if (/^(blob:|data:)$/.test(target.protocol)) return nativeFetch(input, options);
      if (publicData && !options.folderModule) return publicData.fetch(input, options);
      throw new Error('原型文件夹不连接外部接口，请将静态依赖放入文件夹');
    }
    const method = String(options.method || input?.method || 'GET').toUpperCase();
    if (!['GET', 'HEAD'].includes(method)) throw new Error('原型仅提供静态资源读取，不能调用业务后端');
    const data = await request('read', { url: target.href, module: !!options.folderModule }, options.signal || input?.signal);
    const response = new Response(method === 'HEAD' ? null : data.bytes, { status: data.status || 200, headers: { 'Content-Type': data.mime } });
    Object.defineProperty(response, 'url', { value: target.href });
    return response;
  }
  try { Object.defineProperty(document, 'baseURI', { get: () => base }); } catch {}
  window.fetch = fetchLocal;
  window.esmsInitOptions = { shimMode: true, fetch: (target, options) => fetchLocal(target, { ...options, folderModule: true }),
    onerror: error => send('error', { error: String(error?.message || error) }) };
  function navigate(value, replace = false) {
    const target = new URL(String(value), current);
    if (target.origin !== root) { send('error', { error: '预览不允许离开原型文件夹' }); return; }
    if (target.pathname === current.pathname && target.search === current.search && target.hash !== current.hash) {
      const before = current.href; current = target; picker?.pageChanged(); send('history', { url: current.href, replace });
      document.getElementById(decodeURIComponent(target.hash.slice(1)))?.scrollIntoView();
      dispatchEvent(new HashChangeEvent('hashchange', { oldURL: before, newURL: target.href }));
      return;
    }
    send('navigate', { url: target.href, replace });
  }
  const locationView = {};
  for (const key of ['href', 'origin', 'protocol', 'host', 'hostname', 'port', 'pathname', 'search', 'hash']) Object.defineProperty(locationView, key, {
    get: () => current[key], set: value => { if(key === 'href') { navigate(value); return; } const target = new URL(current); target[key] = value; navigate(target.href); },
  });
  Object.assign(locationView, { assign: value => navigate(value), replace: value => navigate(value, true), reload: () => send('navigate', { url: current.href, replace: true }), toString: () => current.href });
  Object.defineProperty(window, '__folderLocation', { get: () => locationView, set: value => navigate(value), configurable: true });
  window.open = value => { navigate(value); return null; };
  for (const method of ['pushState', 'replaceState']) history[method] = (state, title, value) => {
    if (value != null) { const target = new URL(String(value), current); if (target.origin !== root) throw new DOMException('跨站导航被阻止', 'SecurityError'); current = target; }
    picker?.pageChanged();send('history', { url: current.href, replace: method === 'replaceState', state });
  };
  history.back = () => send('back'); history.forward = () => send('forward'); history.go = delta => send('go', { delta });
  addEventListener('click', event => {
    const anchor = event.target.closest?.('a[href],area[href]');
    if (!anchor || event.defaultPrevented) return;
    const href = anchor.dataset.folderHref || anchor.getAttribute('href');
    if (!href || href.startsWith('javascript:')) return;
    event.preventDefault(); navigate(href);
  });
  addEventListener('submit', event => { event.preventDefault(); send('error', { error: '静态原型不能向真实服务发送表单' }); });
  class LocalXHR extends EventTarget {
    constructor() { super(); this.upload = new EventTarget(); this.readyState = 0; this.status = 0; this.responseType = ''; this.responseText = ''; this.response = null; }
    open(method, target, async = true) { if (!async) throw new Error('静态预览不支持同步 XHR'); this.method = method; this.target = url(target).href; this.readyState = 1; }
    setRequestHeader() {} getAllResponseHeaders() { return 'Content-Type: ' + (this.mime || 'application/octet-stream'); }
    getResponseHeader(name) { return name.toLowerCase() === 'content-type' ? this.mime : null; }
    fire(type) { const event = new Event(type); this.dispatchEvent(event); this['on' + type]?.(event); }
    async send() {
      this.controller = new AbortController();
      const timeout = this.timeout ? setTimeout(() => { this.controller.abort(); this.fire('timeout'); }, this.timeout) : null;
      try {
        const res = await fetchLocal(this.target, { method: this.method, signal: this.controller.signal }); this.status = res.status; this.mime = res.headers.get('Content-Type');
        if (this.responseType === 'blob') this.response = await res.blob();
        else if (this.responseType === 'arraybuffer') this.response = await res.arrayBuffer();
        else { this.responseText = await res.text(); this.response = this.responseType === 'json' ? JSON.parse(this.responseText) : this.responseText; }
        this.responseURL = this.target; this.readyState = 4; this.fire('readystatechange'); this.fire('load');
      } catch (error) { this.fire(error.name === 'AbortError' ? 'abort' : 'error'); }
      finally { clearTimeout(timeout); this.fire('loadend'); }
    }
    abort() { this.controller?.abort(); }
  }
  window.XMLHttpRequest = publicData ? publicData.createXHR(fetchLocal) : LocalXHR;
  // Resolve runtime-created DOM resources before the browser sees virtual URLs.
  const resource = async (element, attr, value, setter) => {
    nativeRemove.call(element, 'data-folder-pending-' + attr);
    if (!local(value)) {
      if (/^(data:|blob:)/.test(String(value))) setter(value);
      else if (builtSingleHtml && !(element instanceof HTMLIFrameElement)) {
        try { const target = url(value); if (target.protocol === 'https:') setter(target.href); } catch { /* Invalid native resource URL. */ }
      }
      return;
    }
    const target = url(value).href; if(element instanceof HTMLIFrameElement){void childPage(element,target);return;} element.dataset['folder' + attr[0].toUpperCase() + attr.slice(1)] = target;
    try { const result = await request('asset', { url: target }); materializeFolderAssets(result.assets,assetUrls); const resolved=assetUrls.get(result.url.split('#')[0])+(new URL(result.url).hash || ''); if (element.dataset['folder' + attr[0].toUpperCase() + attr.slice(1)] === target) setter(resolved); }
    catch (error) { send('error', { error: error.message }); element.dispatchEvent(new Event('error')); }
  };
  for (const [type, attr] of [[HTMLScriptElement,'src'],[HTMLImageElement,'src'],[HTMLVideoElement,'src'],[HTMLAudioElement,'src'],[HTMLSourceElement,'src'],[HTMLLinkElement,'href'],[HTMLIFrameElement,'src']]) {
    const descriptor = Object.getOwnPropertyDescriptor(type.prototype, attr);
    if (!descriptor?.set) continue;
    Object.defineProperty(type.prototype, attr, { ...descriptor, get() { return this.dataset['folder' + attr[0].toUpperCase() + attr.slice(1)] || descriptor.get.call(this); },
      set(value) { void resource(this, attr, value, next => descriptor.set.call(this, next)); } });
  }
  Element.prototype.setAttribute = function(name, value) {
    if ((name === 'src' || name === 'href' && this instanceof HTMLLinkElement) && local(value)) { void resource(this, name, value, next => nativeSet.call(this, name, next)); return; }
    return nativeSet.call(this, name, value);
  };
  // A MutationObserver runs after HTML insertion. By then the browser can have
  // blocked an image's original URL and queued an error, even if our later blob
  // replacement succeeds. Parse string markup inertly and defer local URLs
  // before inserting it into the live document, preserving the sandbox policy.
  const innerHtml = Object.getOwnPropertyDescriptor(Element.prototype, 'innerHTML');
  function prepareMarkup(value) {
    if (typeof value !== 'string' || !/\b(?:src|href)\s*=/i.test(value)) return value;
    const template = document.createElement('template');
    innerHtml.set.call(template, value);
    let changed = false;
    for (const element of template.content.querySelectorAll('[src],link[href]')) {
      const attr = element.hasAttribute('src') ? 'src' : 'href', target = element.getAttribute(attr);
      if (!target || !local(target)) continue;
      nativeSet.call(element, 'data-folder-' + attr, url(target).href);
      nativeSet.call(element, 'data-folder-pending-' + attr, url(target).href);
      nativeRemove.call(element, attr); changed = true;
    }
    return changed ? innerHtml.get.call(template) : value;
  }
  for (const name of ['innerHTML', 'outerHTML']) {
    const descriptor = Object.getOwnPropertyDescriptor(Element.prototype, name);
    if (descriptor?.set) Object.defineProperty(Element.prototype, name, { ...descriptor,
      set(value) { descriptor.set.call(this, prepareMarkup(value)); },
    });
  }
  const insertHtml = Element.prototype.insertAdjacentHTML;
  Element.prototype.insertAdjacentHTML = function(position, value) { return insertHtml.call(this, position, prepareMarkup(value)); };
  // Vite inserts stylesheet links before imports; these must use the same virtual filesystem.
  const observer = new MutationObserver(records => {
    for (const record of records) for (const node of record.addedNodes) if (node instanceof Element) {
      for (const element of [node, ...node.querySelectorAll('[src],link[href],[data-folder-pending-src],[data-folder-pending-href]')]) {
        if(element instanceof HTMLIFrameElement && element.dataset.folderDocument){void childPage(element,element.dataset.folderDocument);continue;}
        const attr = element.hasAttribute('data-folder-pending-src') || element.hasAttribute('src') ? 'src'
          : element.hasAttribute('data-folder-pending-href') || element.matches('link[href]') ? 'href' : null;
        const value = attr && (element.getAttribute('data-folder-pending-' + attr) || element.getAttribute(attr));
        if (attr && value && local(value)) void resource(element, attr, value, next => nativeSet.call(element, attr, next));
      }
    }
  });
  observer.observe(document, { childList: true, subtree: true });
  addEventListener('error', event => send('error', { error: event.message || '原型资源读取失败：' + (event.target?.src || event.target?.href || event.target?.tagName || '未知资源') }), true);
  addEventListener('unhandledrejection', event => send('error', { error: String(event.reason?.message || event.reason) }));
  addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.preventDefault(); send('escape'); }
    if (event.key === 'Tab') {
      const items = [...document.querySelectorAll('button,a[href],input,select,textarea,[tabindex="0"]')].filter(e => !e.disabled && e.getClientRects().length);
      if (!items.length || event.shiftKey && document.activeElement === items[0] || !event.shiftKey && document.activeElement === items.at(-1)) { event.preventDefault(); send('focus', { backwards: event.shiftKey }); }
    }
  });
  const fonts = deferFonts && installFonts ? installFonts({ request, notice: error => send('error', { error: error.message }) }) : null;
  window.__folderLoaded = async () => {
    if (fonts) await fonts.ready(true);
    // Keep the loading cover until the original fonts are ready for first paint.
    else if (document.fonts?.ready) await document.fonts.ready;
    const scroll = trackViewport && viewport.scroll;
    if (scroll) {
      // Give asynchronously rendered pages a short window to reach their saved scroll extent.
      const deadline = performance.now() + 500;
      do {
        window.scrollTo({ left: scroll.x, top: scroll.y, behavior: 'instant' });
        if (Math.abs(window.scrollX - scroll.x) < 1 && Math.abs(window.scrollY - scroll.y) < 1) break;
        await new Promise(resolve => setTimeout(resolve, 32));
      } while (performance.now() < deadline);
    }
    send('loaded', trackViewport ? { viewport: viewportState() } : {});
  };
  window.__folderFailed = error => send('failed', { error: String(error?.message || error || '原型页面启动失败') });
}
