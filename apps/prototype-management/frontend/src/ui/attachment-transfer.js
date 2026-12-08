// Authentication and field error mapping stay with each application's client.
export function xhrTransfer({ url, method = 'POST', body, headers = {}, credentials = false, signal, onProgress, timeoutMs = 600000, createRequest = () => new XMLHttpRequest() }) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) { reject(new DOMException('上传已停止', 'AbortError')); return; }
    const request = createRequest();
    const abort = () => request.abort();
    let settled = false, uploaded = { loaded: 0, total: 0 };
    const progress = value => { try { onProgress?.(value); } catch { /* UI feedback must not interrupt the transfer. */ } };
    function finish(callback, value) { if (settled) return; settled = true; signal?.removeEventListener('abort', abort); callback(value); }
    request.open(method, url, true); request.withCredentials = credentials; request.timeout = timeoutMs;
    for (const [name, value] of Object.entries(headers)) request.setRequestHeader(name, value);
    request.upload.onprogress = event => { uploaded = { loaded: event.loaded, total: event.lengthComputable ? event.total : 0 }; progress({ ...uploaded, phase: uploaded.total > 0 && uploaded.loaded >= uploaded.total ? 'processing' : 'uploading' }); };
    request.upload.onload = () => progress({ ...uploaded, phase: 'processing' });
    request.onload = () => { try { finish(resolve, new Response(request.responseText || null, { status: request.status, headers: new Headers(request.getAllResponseHeaders().trim().split(/[\r\n]+/).filter(Boolean).map(line => { const index = line.indexOf(':'); return [line.slice(0, index), line.slice(index + 1).trim()]; })) })); } catch (error) { finish(reject, error); } };
    request.onerror = () => finish(reject, new Error('网络中断，请核对保存结果'));
    request.ontimeout = () => finish(reject, new Error('上传超时，请核对保存结果'));
    request.onabort = () => finish(reject, new DOMException('上传已停止', 'AbortError'));
    signal?.addEventListener('abort', abort, { once: true });
    progress({ phase: 'uploading', loaded: 0, total: 0 });
    request.send(body);
  });
}
