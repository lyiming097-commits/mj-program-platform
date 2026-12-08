import { createFolderPreview } from './folder-preview.js';
import { decodeFolderBatch } from './folder-batch.js';
import { createFolderCallbacks } from './folder-worker-rpc.js';

let engine, controller, progressTimer, latestProgress;
const errorData = error => ({ name: error.name, message: error.message, status: error.status || error.code, fatal: !!error.fatal });
const callbacks = createFolderCallbacks(value => postMessage(value));
const callback = (method, args) => callbacks.call(method, args);
const prefetched = new Map();
async function read(file) {
  const result = await callback('read', [file]);
  for (const [key, value] of result.derived) prefetched.set(key, value);
  return result.blob;
}
function cacheGet(key) {
  if (prefetched.has(key)) { const value = prefetched.get(key); prefetched.delete(key); return Promise.resolve(value); }
  return callback('cacheGet', [key]);
}
function flushProgress() {
  clearTimeout(progressTimer); progressTimer = null;
  if (latestProgress) { postMessage({ type: 'progress', value: latestProgress }); latestProgress = null; }
}
function progress(value) { latestProgress = value; if (!progressTimer) progressTimer = setTimeout(flushProgress, 16); }
self.onmessage = async ({ data }) => {
  if (data.type === 'callback-batch-result') { callbacks.receive(data.items); return; }
  if (data.type !== 'call') return;
  try {
    let value;
    if (data.method === 'init') {
      controller = new AbortController();
      engine = createFolderPreview({ manifest: data.args[0], signal: controller.signal, readConcurrency: 80, cacheBytes: false, ...data.args[1],
        read, authorize: () => callback('authorize', []),
        cacheGet, cachePut: (key, blob) => callback('cachePut', [key, blob]),
        onNotice: value => postMessage({ type: 'notice', value }), onProgress: progress,
      });
      value = true;
    } else if (data.method === 'decodeBatch') value = await decodeFolderBatch(...data.args);
    else if (data.method === 'dispose') { controller?.abort(); engine?.dispose(); callbacks.dispose(); clearTimeout(progressTimer); value = true; }
    else if (['document', 'asset', 'pack', 'read'].includes(data.method)) value = await engine[data.method](...data.args);
    else throw new Error('未知原型解析操作');
    if (data.method === 'document') prefetched.clear();
    flushProgress();
    const transfers = data.method === 'pack' ? value.map(entry => entry.bytes) : value?.bytes ? [value.bytes] : [];
    postMessage({ type: 'result', id: data.id, value }, transfers);
  } catch (error) { postMessage({ type: 'result', id: data.id, error: errorData(error) }); }
};
postMessage({ type: 'ready' });
