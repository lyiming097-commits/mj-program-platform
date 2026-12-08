const requestType = 'preview-public-data';
const responseType = 'preview-public-data-result';
const maxPending = 6;

export function createPreviewPublicDataHost(read) {
  const pending = new Map();

  function reset() {
    for (const controller of pending.values()) controller.abort();
    pending.clear();
  }

  function handle(event, scope) {
    const data = event.data;
    if (data?.type !== requestType) return false;
    const { target, channel, bootId, revision, file, enabled, current } = scope;
    if (!target || event.source !== target || event.origin !== 'null' || !bootId || data.channel !== channel
      || data.bootId !== bootId || data.documentRevision !== revision || !Number.isSafeInteger(data.id) || data.id < 1) return true;
    if (data.action === 'cancel') {
      pending.get(data.id)?.abort();
      pending.delete(data.id);
      return true;
    }
    if (data.action !== 'read' || pending.has(data.id) || !current()) return true;
    const respond = value => {
      if (current()) target.postMessage({ type: responseType, channel, bootId, documentRevision: revision, id: data.id, ...value }, '*');
    };
    if (!enabled) { respond({ error: '当前原型未启用公开数据读取。' }); return true; }
    let url;
    if (typeof data.url === 'string' && data.url.length <= 2048) {
      try { url = new URL(data.url); } catch { /* A malformed URL cannot be requested. */ }
    }
    if (!url || url.protocol !== 'https:' || url.username || url.password || url.origin === window.location.origin
      || !['GET', 'HEAD'].includes(data.method)) {
      respond({ error: '公开数据仅支持不含凭据的 HTTPS GET 或 HEAD 请求。' });
      return true;
    }
    if (pending.size >= maxPending) { respond({ error: '公开数据请求过多，请稍后重试。' }); return true; }
    url.hash = '';
    const controller = new AbortController();
    pending.set(data.id, controller);
    void (async () => {
      try {
        const result = await read(file, url.href, data.method, controller.signal);
        if (!controller.signal.aborted) respond({ result: { status: result.status, content_type: result.content_type, body: result.body } });
      } catch (error) {
        if (!controller.signal.aborted) respond({ error: error.message || '公开数据读取失败，请重试。' });
      } finally {
        if (pending.get(data.id) === controller) pending.delete(data.id);
      }
    })();
    return true;
  }

  return { handle, reset };
}

// Serialized into the sandbox. Only URL and method leave the opaque document.
export function installPreviewPublicData({ channel, bootId, revision, hostOrigin }) {
  const pending = new Map();
  const nativeFetch = window.fetch.bind(window);
  const send = parent.postMessage.bind(parent);
  let sequence = 0;

  function reject(id, error, cancel = false) {
    const task = pending.get(id);
    if (!task) return;
    pending.delete(id);
    task.cleanup();
    if (cancel) send({ type: 'preview-public-data', action: 'cancel', channel, bootId, documentRevision: task.revision, id }, hostOrigin);
    task.reject(error);
  }

  function receive(event) {
    const data = event.data;
    if (event.source !== parent || event.origin !== hostOrigin || data?.type !== 'preview-public-data-result'
      || data.channel !== channel || data.bootId !== bootId || data.documentRevision !== revision()) return;
    const task = pending.get(data.id);
    if (!task || data.documentRevision !== task.revision) return;
    if (data.error) { reject(data.id, new TypeError(data.error)); return; }
    const result = data.result;
    if (!Number.isInteger(result?.status) || result.status < 200 || result.status > 599
      || typeof result.content_type !== 'string' || typeof result.body !== 'string') {
      reject(data.id, new TypeError('公开数据响应格式有误。'));
      return;
    }
    try {
      const body = task.method === 'HEAD' || [204, 205, 304].includes(result.status) ? null : result.body;
      const response = new Response(body, { status: result.status, headers: { 'Content-Type': result.content_type } });
      Object.defineProperty(response, 'url', { value: task.url });
      pending.delete(data.id);
      task.cleanup();
      task.resolve(response);
    } catch (error) { reject(data.id, error); }
  }

  async function fetchPublicData(input, options = {}) {
    const request = input instanceof Request ? input : null;
    let target;
    try { target = new URL(request?.url || String(input)); } catch { throw new TypeError('公开数据需要完整的 HTTPS 地址。'); }
    if (['data:', 'blob:'].includes(target.protocol)) return nativeFetch(input, options);
    const method = String(options.method ?? request?.method ?? 'GET').toUpperCase();
    if (target.protocol !== 'https:' || target.username || target.password || target.origin === hostOrigin
      || target.href.length > 2048 || !['GET', 'HEAD'].includes(method) || options.body != null || request?.body) {
      throw new TypeError('公开数据仅支持不含凭据的 HTTPS GET 或 HEAD 请求。');
    }
    if (pending.size >= 6) throw new TypeError('公开数据请求过多，请稍后重试。');
    target.hash = '';
    const signal = options.signal ?? request?.signal;
    signal?.throwIfAborted();
    const id = ++sequence, documentRevision = revision();
    return new Promise((resolve, fail) => {
      const abort = () => reject(id, signal.reason || new DOMException('读取已取消', 'AbortError'), true);
      const timer = setTimeout(() => reject(id, new TypeError('公开数据读取超时，请重试。'), true), 20000);
      pending.set(id, { resolve, reject: fail, url: target.href, method, revision: documentRevision,
        cleanup() { clearTimeout(timer); signal?.removeEventListener('abort', abort); } });
      signal?.addEventListener('abort', abort, { once: true });
      send({ type: 'preview-public-data', action: 'read', channel, bootId, documentRevision, id, url: target.href, method }, hostOrigin);
    });
  }

  function createXHR(fetchData) {
    class PreviewXHR extends EventTarget {
      constructor() {
        super();
        this.upload = new EventTarget();
        this.readyState = this.status = this.timeout = 0;
        this.statusText = this.responseType = this.responseText = this.responseURL = this.mime = '';
        this.response = null;
      }
      fire(type) { const event = new Event(type); this.dispatchEvent(event); this['on' + type]?.(event); }
      state(value) { this.readyState = value; this.fire('readystatechange'); }
      open(method, url, async = true) {
        if (!async) throw new DOMException('静态预览不支持同步 XHR。', 'NotSupportedError');
        this.controller?.abort(); this.controller = null;
        this.url = String(url); this.method = String(method).toUpperCase();
        this.status = 0; this.mime = ''; this.responseText = ''; this.response = null;
        this.state(1);
      }
      setRequestHeader() { /* Caller headers remain inside the sandbox. */ }
      getResponseHeader(name) { return name.toLowerCase() === 'content-type' ? this.mime || null : null; }
      getAllResponseHeaders() { return this.mime ? 'Content-Type: ' + this.mime + '\r\n' : ''; }
      send(body) {
        if (this.readyState !== 1 || this.controller) throw new DOMException('请先打开一个 XHR 请求。', 'InvalidStateError');
        const controller = new AbortController();
        this.controller = controller;
        void this.read(body, controller);
      }
      async read(body, controller) {
        let timedOut = false;
        const timer = this.timeout > 0 ? setTimeout(() => { timedOut = true; controller.abort(); }, this.timeout) : null;
        let outcome = 'load';
        this.fire('loadstart');
        try {
          const res = await fetchData(this.url, { method: this.method, signal: controller.signal, body });
          if (this.controller !== controller) return;
          controller.signal.throwIfAborted();
          this.status = res.status; this.statusText = res.statusText; this.responseURL = res.url;
          this.mime = res.headers.get('Content-Type') || ''; this.state(2);
          if (this.responseType === 'blob') this.response = await res.blob();
          else if (this.responseType === 'arraybuffer') this.response = await res.arrayBuffer();
          else if (this.responseType === 'json') this.response = await res.json().catch(() => null);
          else this.response = this.responseText = await res.text();
          controller.signal.throwIfAborted();
        } catch {
          if (this.controller !== controller) return;
          this.status = 0; this.statusText = ''; this.responseURL = ''; this.mime = ''; this.response = null; this.responseText = '';
          outcome = timedOut ? 'timeout' : controller.signal.aborted ? 'abort' : 'error';
        } finally { clearTimeout(timer); }
        if (this.controller !== controller) return;
        this.controller = null; this.state(4); this.fire(outcome); this.fire('loadend');
      }
      abort() { this.controller?.abort(); }
    }
    const states = { UNSENT: 0, OPENED: 1, HEADERS_RECEIVED: 2, LOADING: 3, DONE: 4 };
    Object.assign(PreviewXHR, states);
    Object.assign(PreviewXHR.prototype, states);
    return PreviewXHR;
  }

  function reset() {
    for (const [id] of pending) reject(id, new DOMException('原型页面已变化', 'AbortError'), true);
  }

  return { fetch: fetchPublicData, createXHR, receive, reset };
}
