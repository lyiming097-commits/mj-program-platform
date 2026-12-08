// Serialized into the sandbox. Keep every dependency inside this function:
// it must not close over host globals, imports or build-generated helpers.
export function installPreviewRuntime({ channel, vendors, fragmentRefreshes }, installPicker, installPublicData) {
  const bootstrap = window.__mjPrototypePreviewBootstrap;
  if (bootstrap?.channel !== channel || bootstrap.installed) return;
  bootstrap.installed = true;
  const bootId = bootstrap.bootId;
  const listen = window.addEventListener.bind(window);
  let documentRevision = 0, loaded = false, initialRefreshes = true;
  const send = (action, detail = '') => parent.postMessage({ type: 'prototype-preview', channel, bootId, documentRevision, action, detail: String(detail).slice(0, 300) }, '*');
  const bootUrl = location.href.split('#')[0];
  const hostOrigin = new URL(bootUrl).origin;
  const publicData = installPublicData?.({ channel, bootId, revision: () => documentRevision, hostOrigin });
  if (publicData) {
    window.fetch = publicData.fetch;
    window.XMLHttpRequest = publicData.createXHR(publicData.fetch);
  }
  function onLoaded() {
    if (loaded || document.readyState === 'loading' || !document.documentElement) return;
    loaded = true;
    send('loaded');
    if (!initialRefreshes) return;
    initialRefreshes = false;
    const revision = documentRevision;
    for (const item of fragmentRefreshes) {
      if (item.blocked) send('navigation-error', '原型包含页面重定向，已保留当前预览');
      else setTimeout(() => { if (revision === documentRevision) location.hash = item.hash; }, item.delay);
    }
  }
  function onMessage(event) {
    publicData?.receive(event);
    if (event.source === parent && event.origin === hostOrigin && event.data?.type === 'prototype-preview-probe'
      && event.data.channel === channel && event.data.bootId === bootId && event.data.documentRevision === documentRevision) send('alive');
  }
  function onError(event) {
    if (event.target instanceof Element) send('resource-error', event.target.getAttribute('src') || event.target.getAttribute('href') || event.target.tagName);
    else if (event.error == null && /^(?:ResizeObserver loop limit exceeded|ResizeObserver loop completed with undelivered notifications\.?)$/.test(event.message || '')) return;
    else send('script-error', event.message);
  }
  const onRejection = event => send('script-error', event.reason?.message || event.reason);
  const onPolicy = event => send('policy-error', event.effectiveDirective);
  const onPageHide = () => { publicData?.reset(); send('navigating'); };
  function bindDocumentEvents() {
    installPicker?.({channel,bootId,hostOrigin,revision:()=>documentRevision,onFocus:backwards=>send(backwards?'focus-back':'focus-forward'),onEscape:()=>send('close'),navigateRoute:route=>{if(!route||route.startsWith('#'))location.hash=route;}});
    for (const [type, listener, capture] of [
      ['DOMContentLoaded', onLoaded, false], ['message', onMessage, false], ['error', onError, true],
      ['unhandledrejection', onRejection, false], ['securitypolicyviolation', onPolicy, false],
      ['pagehide', onPageHide, false], ['keydown', onKeydown, false],
    ]) {
      // document.open erases window listeners as well as document listeners.
      // Native addEventListener deduplicates stable references, retaining the
      // original listener order for normal streaming writes.
      listen(type, listener, capture);
    }
    onLoaded();
  }
  for (const method of ['open', 'write', 'writeln', 'close']) {
    const descriptor = Object.getOwnPropertyDescriptor(Document.prototype, method);
    const native = descriptor.value;
    Object.defineProperty(Document.prototype, method, { ...descriptor, value: function (...args) {
      if (this !== document) return Reflect.apply(native, this, args);
      const root = document.documentElement;
      let completed = false;
      try { const result = Reflect.apply(native, this, args); completed = true; return result; }
      finally {
        // Root replacement identifies a real reset, not parser-inserted writes
        // or the window.open overload. An open empty stream can reset again.
        if ((root && root !== document.documentElement)
          || (completed && method === 'open' && args.length < 3 && !root && !document.documentElement)) {
          publicData?.reset();
          documentRevision++;
          loaded = false; initialRefreshes = false;
          send('rebuilding');
        }
        bindDocumentEvents();
      }
    } });
  }
  bindDocumentEvents();

  // Opaque documents can update fragments but not path/query history entries.
  // Preserve the stable bootstrap query and map local history routes to fragments.
  for (const method of ['pushState', 'replaceState']) {
    const original = history[method].bind(history);
    history[method] = function (state, title, url) {
      if (arguments.length < 3 || url == null) return original(state, title, url);
      const target = new URL(String(url), location.href), base = new URL(bootUrl);
      if (target.origin !== hostOrigin) throw new DOMException('Cross-origin preview history is blocked', 'SecurityError');
      // Keep the bootstrap reachable after path/query history changes and reload.
      if (target.pathname !== base.pathname || target.search !== base.search) {
        return original(state, title, bootUrl + '#' + target.pathname + target.search + target.hash);
      }
      return original(state, title, bootUrl + target.hash);
    };
  }

  // Native parser-loaded data URLs retain defer/async/onload semantics. Apply
  // the same mapping before dynamic scripts start a request, including SRI reset.
  function vendorUrl(value) {
    value = String(value).trim();
    let url;
    try { url = new URL(String(value).startsWith('//') ? 'https:' + value : value, location.href); } catch { return; }
    if (url.protocol !== 'https:') return;
    const path = url.hostname + url.pathname;
    if (/^(unpkg\.com\/|cdn\.jsdelivr\.net\/npm\/)lucide@0\.468\.0\/dist\/umd\/lucide(?:\.min)?\.js$/.test(path)) return vendors.lucide;
    if (/^(unpkg\.com\/|cdn\.jsdelivr\.net\/npm\/)xlsx@0\.18\.5\/dist\/xlsx\.full(?:\.min)?\.js$/.test(path)) return vendors.xlsx;
  }
  const srcDescriptor = Object.getOwnPropertyDescriptor(HTMLScriptElement.prototype, 'src');
  Object.defineProperty(HTMLScriptElement.prototype, 'src', {
    ...srcDescriptor,
    set(value) {
      const local = vendorUrl(value);
      if (local) this.removeAttribute('integrity');
      srcDescriptor.set.call(this, local || value);
    },
  });
  const setAttribute = Element.prototype.setAttribute;
  Element.prototype.setAttribute = function (name, value) {
    if (this instanceof HTMLScriptElement && String(name).toLowerCase() === 'src') {
      const local = vendorUrl(value);
      if (local) { this.removeAttribute('integrity'); value = local; }
    }
    return setAttribute.call(this, name, value);
  };
  function prepare(node) {
    if (!(node instanceof Element)) return;
    const scripts = node instanceof HTMLScriptElement ? [node] : node.querySelectorAll('script[src]');
    for (const script of scripts) {
      const value = script.getAttribute('src'), local = vendorUrl(value);
      if (local) setAttribute.call(script, 'src', local);
      if (local || Object.values(vendors).includes(value)) script.removeAttribute('integrity');
    }
  }
  for (const method of ['appendChild', 'insertBefore', 'replaceChild']) {
    const original = Node.prototype[method];
    Node.prototype[method] = function (node, ...args) { prepare(node); return original.call(this, node, ...args); };
  }
  for (const method of ['append', 'prepend', 'replaceChildren']) {
    const original = Element.prototype[method];
    Element.prototype[method] = function (...nodes) { nodes.forEach(prepare); return original.apply(this, nodes); };
  }
  function onKeydown(event) {
    if (event.defaultPrevented) return;
    if (event.key === 'Escape') { event.preventDefault(); event.stopImmediatePropagation(); send('close'); }
    if (event.key !== 'Tab') return;
    const items = [...document.querySelectorAll('button:not(:disabled), a[href], input:not(:disabled):not([type="hidden"]), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]')]
      .filter(item => item.getClientRects().length && !item.closest('[inert]'));
    if (!items.length || (event.shiftKey ? document.activeElement === items[0] : document.activeElement === items.at(-1))) {
      event.preventDefault(); send(event.shiftKey ? 'focus-back' : 'focus-forward');
    }
  }
}
