import FolderWorker from './folder-preview.worker.js?worker';
import { createFolderReader } from './folder-reader.js';
import { folderCacheNamespace } from './folder-cache.js';

export const FOLDER_ROOT = 'https://prototype.invalid';
const aborted = () => new DOMException('原型预览已关闭', 'AbortError');
const serialized = error => ({ name: error.name, message: error.message, status: error.status || error.code, fatal: !!error.fatal });

export async function createFolderPreview(options) {
  const { manifest, signal, onNotice = () => {}, onProgress = () => {} } = options;
  const capabilities = { deferFonts: typeof FontFace === 'function' && !!document.fonts,
    buildCandidate: options.file.buildArtifact === true, applicationOrigin: window.location.origin };
  const cache = options.cache || folderCacheNamespace(options.file, manifest);
  let worker, sequence = 0, disposed = false, reader, startupTimer;
  const calls = new Map();
  function rpc(method, ...args) {
    if (disposed || signal?.aborted) return Promise.reject(aborted());
    return new Promise((resolve, reject) => {
      const id = ++sequence; calls.set(id, { resolve, reject }); worker.postMessage({ type: 'call', id, method, args });
    });
  }
  function stopWorker(error = aborted()) {
    worker?.terminate();
    for (const task of calls.values()) task.reject(error);
    calls.clear(); clearTimeout(startupTimer);
  }
  try {
    signal?.throwIfAborted();
    worker = new FolderWorker();
    let abortStartup;
    await new Promise((resolve, reject) => {
      startupTimer = setTimeout(() => reject(new Error('后台解析启动超时')), 8000);
      worker.onerror = error => { error.preventDefault(); reject(new Error('浏览器未能启动后台解析')); };
      worker.onmessage = event => { if (event.data?.type === 'ready') { clearTimeout(startupTimer); resolve(); } };
      abortStartup = () => reject(aborted());
      signal?.addEventListener('abort', abortStartup, { once: true });
    }).finally(() => { clearTimeout(startupTimer); signal?.removeEventListener('abort', abortStartup); });
  } catch (error) {
    stopWorker(); signal?.throwIfAborted();
    const [{ createFolderPreview: fallback }, { decodeFolderBatch }] = await Promise.all([import('./folder-preview.js'), import('./folder-batch.js')]);
    reader = createFolderReader({ ...options, signal, cache, decodeBatch: decodeFolderBatch });
    const engine = fallback({ ...options, signal: reader.signal, read: reader.read, authorize: reader.authorize, readConcurrency: 80, cacheBytes: false, ...capabilities,
      cacheGet: key => cache.get(key), cachePut: (key, blob) => cache.put(key, blob), yieldToUI: () => new Promise(resolve => setTimeout(resolve, 0)),
    });
    return { ...engine, dispose() { reader.dispose(); engine.dispose(); } };
  }
  reader = createFolderReader({ ...options, signal, cache, decodeBatch: (blob, files) => rpc('decodeBatch', blob, files) });
  const handlers = {
    read: async file => {
      const blob = await reader.read(file);
      const kind = /\.(?:m?js)$/i.test(file.path) ? 'script' : /\.css$/i.test(file.path) ? 'css' : /\.html?$/i.test(file.path) ? 'html' : null;
      const key = kind && JSON.stringify([kind, file.id, file.path, file.size, file.sha256 || '']);
      return { blob, derived: key ? [[key, cache.get(key)]] : [] };
    }, authorize: () => reader.authorize(),
    cacheGet: key => cache.get(key), cachePut: (key, blob) => cache.put(key, blob),
  };
  worker.onmessage = async ({ data }) => {
    if (disposed || reader.signal.aborted) return;
    if (data.type === 'result') {
      const task = calls.get(data.id); if (!task) return; calls.delete(data.id);
      if (data.error) task.reject(Object.assign(new Error(data.error.message), data.error)); else task.resolve(data.value);
    } else if (data.type === 'callback-batch') {
      const items = await Promise.all(data.items.map(async item => {
        try {
          if (disposed || reader.signal.aborted) throw aborted();
          if (!Object.hasOwn(handlers, item.method)) throw new Error('未知原型读取操作');
          return { id: item.id, value: await handlers[item.method](...item.args) };
        } catch (error) { return { id: item.id, error: serialized(error) }; }
      }));
      if (!disposed && !reader.signal.aborted) worker.postMessage({ type: 'callback-batch-result', items });
    } else if (data.type === 'notice') onNotice(data.value);
    else if (data.type === 'progress') onProgress(data.value);
  };
  worker.onerror = event => { event.preventDefault(); stopWorker(new Error('原型后台解析失败，请重新加载')); reader.dispose(); };
  const dispose = () => {
    if (disposed) return;
    disposed = true; reader.dispose(); stopWorker(); signal?.removeEventListener('abort', dispose); reader.signal.removeEventListener('abort', dispose);
  };
  signal?.addEventListener('abort', dispose, { once: true });
  reader.signal.addEventListener('abort', dispose, { once: true });
  if (signal?.aborted || reader.signal.aborted) { dispose(); throw aborted(); }
  await rpc('init', manifest, capabilities);
  return {
    document: (...args) => rpc('document', ...args), asset: (...args) => rpc('asset', ...args),
    pack: (...args) => rpc('pack', ...args), read: (...args) => rpc('read', ...args), dispose,
  };
}
