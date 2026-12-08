import { readResponseBlob } from './ui/attachment-tasks.js';
import { apiFetchRaw } from './api';
import { API_BASE_URL } from './config';
import { loadLoginSession, syncPreviewCacheSession } from './session';
import { previewBlobCache } from './preview-blob-cache.js';

// Explicit allowlist: disabled legacy integer prototype routes and unfamiliar
// addresses keep their original request path; they never receive a cache hit.
export function previewResource(file) {
  try {
    const url = new URL(file.downloadUrl || file.previewUrl, API_BASE_URL);
    if (url.origin !== new URL(API_BASE_URL).origin || url.username || url.password) return null;
    const source = url.pathname.match(/^\/api\/prototype-management\/(workspace|school|internal-prototypes)\/attachments\/([a-f0-9-]{36})\/content\/$/i);
    if (!source) return null;
    if ([...url.searchParams.keys()].some(key => key !== 'project_scope')) return null;
    const scope = url.searchParams.get('project_scope') || 'normal';
    if (!['normal', 'deleted'].includes(scope)) return null;
    const id = source[2], origin = source[1];
    const metadata = url.pathname.replace(/content\/$/, '');
    return { id, key: JSON.stringify([origin, id, scope]), metadata: metadata + url.search };
  } catch { return null; }
}

// Shared client's cancellation is supplied in requestOptions (fourth argument).
// Keep cancellation connected while consuming the body as well as headers.
export async function readPreviewResponse(path, signal, cache, onProgress) {
  const response = await apiFetchRaw(path, { cache }, null, { signal, timeoutMs: 60000 });
  return readResponseBlob(response, { signal, onProgress });
}

export function evictPreviewFile(file) {
  const resource = file && previewResource(file);
  if (resource) previewBlobCache.evict(resource.key);
}

export async function fetchPreviewFile(file, { signal, force = false, onProgress } = {}) {
  const session = loadLoginSession();
  syncPreviewCacheSession(session);
  const resource = previewResource(file);

  const download = (signal, progress) => readPreviewResponse(file.downloadUrl || file.previewUrl, signal, 'no-store', progress);
  if (!resource || !session?.userId) return { meta: file, blob: await download(signal, onProgress) };
  return previewBlobCache.read({
    key: resource.key, signal, force, onProgress,
    verify: async signal => {
      const data = JSON.parse(await (await readPreviewResponse(resource.metadata, signal, 'no-store')).text());
      const meta = { ...data, name: data.name || data.originalName, contentType: data.type || data.contentType };
      if (String(meta.id) !== resource.id || !Number.isSafeInteger(meta.size) || meta.size < 0) throw new Error('附件信息已变化，请重新打开预览');
      return meta;
    },
    download: (_meta, signal, progress) => download(signal, progress),
  });
}
