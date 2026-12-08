// A tab-local, bounded byte pool. Folder namespaces may also retain pure compiler
// output; never tokens, object URLs, document channels or authorization results.
export const PREVIEW_CACHE_LIMIT = 300 * 1024 * 1024;
const cancelled = () => new DOMException('预览已取消或身份已变化', 'AbortError');

function abortable(promise, signal) {
  return new Promise((resolve, reject) => {
    const abort = () => reject(cancelled());
    if (signal.aborted) { reject(cancelled()); return; }
    signal.addEventListener('abort', abort, { once: true });
    Promise.resolve(promise).then(resolve, reject).finally(() => signal.removeEventListener('abort', abort));
  });
}

export function metadataFingerprint(meta) {
  return JSON.stringify([
    meta.id, meta.size, meta.type || meta.contentType || '', meta.sourceSignature || meta.source_signature || meta.checksum || meta.sha256 || '',
    meta.name || meta.originalName || '', meta.ownerType || meta.owner_type || '',
    meta.ownerId || meta.owner_id || '', meta.kind || meta.category || '',
  ]);
}

export function createPreviewBlobCache({ limit = PREVIEW_CACHE_LIMIT } = {}) {
  const entries = new Map(), flights = new Map(), activeFlights = new Set(), versions = new Map();
  let bytes = 0, identity = '', lifetime = new AbortController();
  function remove(key) {
    const entry = entries.get(key);
    if (entry) { bytes -= entry.blob.size; entries.delete(key); }
  }
  function evict(key) {
    remove(key);
    versions.set(key, (versions.get(key) || 0) + 1);
    const flight = flights.get(key);
    if (flight) { flight.retain = false; flights.delete(key); }
  }
  function clear() {
    entries.clear(); bytes = 0; versions.clear(); flights.clear();
    lifetime.abort(); lifetime = new AbortController();
    for (const flight of activeFlights) flight.controller.abort();
  }
  function setIdentity(next) {
    if (identity !== next) { clear(); identity = next; }
  }
  function retain(key, fingerprint, blob) {
    remove(key);
    if (!Number.isSafeInteger(blob.size) || blob.size < 0 || blob.size > limit) return;
    while (bytes + blob.size > limit && entries.size) remove(entries.keys().next().value);
    entries.set(key, { fingerprint, blob }); bytes += blob.size;
  }
  function subscribe(flight, signal, onProgress) {
    const subscriber = { onProgress };
    if (flight.progress) onProgress?.(flight.progress);
    flight.subscribers.add(subscriber);
    return abortable(flight.promise, signal).finally(() => {
      flight.subscribers.delete(subscriber);
      if (!flight.subscribers.size && !flight.settled) {
        flight.controller.abort();
        if (flights.get(flight.key) === flight) flights.delete(flight.key);
      }
    });
  }
  async function read({ key, verify, download, signal, force = false, onProgress }) {
    if (signal?.aborted) throw cancelled();
    if (force) evict(key);
    let version = versions.get(key) || 0;
    const epoch = lifetime.signal, operation = new AbortController();
    const abort = () => operation.abort();
    signal?.addEventListener('abort', abort, { once: true });
    epoch.addEventListener('abort', abort, { once: true });
    const check = () => {
      if (operation.signal.aborted || version !== (versions.get(key) || 0)) throw cancelled();
    };
    try {
      let meta;
      try { meta = await abortable(Promise.resolve().then(() => { check(); return verify(operation.signal); }), operation.signal); }
      catch (error) {
        // A revoked/missing attachment must also invalidate a previous good hit.
        // Cancelling one reader alone must not disturb another valid reader.
        if (!operation.signal.aborted && error?.name !== 'AbortError') {
          const flight = flights.get(key);
          evict(key); flight?.controller.abort();
        }
        throw error;
      }
      check();
      const fingerprint = metadataFingerprint(meta);
      let entry = entries.get(key), flight = flights.get(key);
      if ((entry && entry.fingerprint !== fingerprint) || (flight && flight.fingerprint !== fingerprint)) {
        evict(key); version = versions.get(key) || 0; entry = null; flight = null;
      }
      if (entry) {
        entries.delete(key); entries.set(key, entry);
        onProgress?.({ phase: "reading", loaded: entry.blob.size, total: entry.blob.size });
        return { meta, blob: entry.blob };
      }
      if (!flight) {
        flight = { key, fingerprint, controller: new AbortController(), subscribers: new Set(), retain: true, settled: false };
        const created = flight;
        activeFlights.add(created); flights.set(key, created);
        created.promise = Promise.resolve().then(() => {
          if (created.controller.signal.aborted) throw cancelled();
          return download(meta, created.controller.signal, progress => {
            created.progress = progress;
            created.subscribers.forEach(subscriber => subscriber.onProgress?.(progress));
          });
        }).then(blob => {
          if (epoch.aborted || created.controller.signal.aborted) throw cancelled();
          if (blob.size !== meta.size) throw new Error('附件内容与当前信息不一致，请重新加载');
          if (created.retain && version === (versions.get(key) || 0) && flights.get(key) === created) retain(key, fingerprint, blob);
          return blob;
        }).finally(() => {
          created.settled = true; activeFlights.delete(created);
          if (flights.get(key) === created) flights.delete(key);
        });
      }
      const blob = await subscribe(flight, operation.signal, onProgress);
      check();
      return { meta, blob };
    } finally {
      signal?.removeEventListener('abort', abort);
      epoch.removeEventListener('abort', abort);
    }
  }
  function namespace(prefix) {
    const epoch = lifetime.signal;
    const keyOf = key => JSON.stringify(['folder', prefix, key]);
    const versionKey = JSON.stringify(['folder-epoch', prefix]);
    const version = versions.get(versionKey) || 0;
    const current = () => !epoch.aborted && version === (versions.get(versionKey) || 0);
    return {
      signal: epoch,
      get(key) {
        if (!current()) throw cancelled();
        const name = keyOf(key), entry = entries.get(name);
        if (!entry) return null;
        entries.delete(name); entries.set(name, entry);
        return entry.blob;
      },
      put(key, blob) { if (current()) retain(keyOf(key), '', blob); },
      clear() {
        versions.set(versionKey, (versions.get(versionKey) || 0) + 1);
        for (const key of entries.keys()) if (key.startsWith(JSON.stringify(['folder', prefix]).slice(0, -1) + ',')) remove(key);
      },
    };
  }
  return { read, evict, clear, setIdentity, namespace, get stats() { return { bytes, entries: entries.size, downloads: activeFlights.size, limit }; } };
}

export const previewBlobCache = createPreviewBlobCache();
