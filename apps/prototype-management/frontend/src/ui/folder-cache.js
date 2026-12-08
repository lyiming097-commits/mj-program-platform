import { previewBlobCache } from '../preview-blob-cache.js';

export function folderCacheNamespace(file, manifest) {
  if (file?.localFolder) return { signal: new AbortController().signal, get: () => null, put() {}, clear() {} };
  // Identity is maintained by the existing auth store. Never accept it from the iframe.
  const source = file?.downloadUrl || file?.previewUrl || 'school-source';
  return previewBlobCache.namespace(JSON.stringify([
    'folder-compiler-v5', source, file?.id || 'local', manifest.id || 'local',
    file?.project_scope || file?.readOptions?.projectScope || 'normal', manifest.entry_path,
  ]));
}
