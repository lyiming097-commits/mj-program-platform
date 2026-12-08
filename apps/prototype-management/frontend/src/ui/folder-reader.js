// Only this parent-side broker performs authenticated network reads.
export const BATCH_FILES = 32, BATCH_BYTES = 8 * 1048576;
const cancelled = () => new DOMException('预览已关闭或身份已变化', 'AbortError');
export function createFolderReader({ manifest, read, readBatch, authorize, signal, cache, decodeBatch }) {
  const controller = new AbortController(), pending = new Map(), queue = [];
  let active = 0, timer, authorization, disposed = false;
  let batches = !!manifest.capabilities?.resource_batches && !!readBatch;
  const check = () => { controller.signal.throwIfAborted(); if (disposed) throw cancelled(); };
  const key = file => JSON.stringify(['raw', file.id, file.path, file.size, file.sha256 || '']);
  const stop = () => {
    controller.abort(); clearTimeout(timer);
    for (const item of pending.values()) item.reject(cancelled());
    pending.clear(); queue.length = 0;
  };
  signal?.addEventListener('abort', stop, { once: true });
  cache?.signal.addEventListener('abort', stop, { once: true });
  if (signal?.aborted || cache?.signal.aborted) stop();
  function verify() {
    check();
    // Coalesce simultaneous operations only; never retain an authorization lease.
    if (!authorization) authorization = Promise.resolve().then(() => authorize(controller.signal)).catch(error => { cache?.clear(); error.fatal = true; throw error; }).finally(() => { authorization = null; });
    return authorization;
  }
  function schedule() { if (!disposed && !timer && queue.length) timer = setTimeout(() => { timer = null; pump(); }, 10); }
  function pump() {
    if (controller.signal.aborted || disposed) return;
    while (active < 2 && queue.length) {
      const group = []; let size = 0;
      while (queue.length && group.length < (batches ? BATCH_FILES : 1)) {
        const item = queue[0];
        if (group.length && size + item.file.size > BATCH_BYTES) break;
        group.push(queue.shift()); size += item.file.size;
        if (size > BATCH_BYTES) break;
      }
      active++;
      let retryLegacy = false;
      void run(group).catch(error => {
        const status = Number(error.status || error.code);
        if (error.fatal || [401, 403].includes(status) || status >= 500) {
          cache?.clear(); error.fatal = true;
        }
        if (error.name === 'LegacyBatchError') { retryLegacy = true; queue.unshift(...group); }
        else for (const item of group) {
          if (pending.get(item.file.id) === item) pending.delete(item.file.id);
          item.reject(error);
        }
      }).finally(() => {
        if (!retryLegacy) for (const item of group) if (pending.get(item.file.id) === item) pending.delete(item.file.id);
        active--; schedule();
      });
    }
  }
  async function run(group) {
    check();
    const cached = new Map(group.map(item => [item.file.id, cache?.get(key(item.file))]).filter(([, blob]) => !!blob));
    const missing = group.filter(item => !cached.has(item.file.id));
    if (cached.size) { await verify(); check(); }
    let loaded = [];
    if (missing.length && batches && missing.reduce((n, item) => n + item.file.size, 0) <= BATCH_BYTES) {
      let blob;
      try { blob = await readBatch(missing.map(item => item.file), controller.signal); }
      catch (error) {
        if (![404, 405].includes(Number(error.status || error.code))) throw error;
        batches = false; // Rolling upgrades: old BFF may not expose the new route yet.
        throw Object.assign(new Error('批量接口未启用，回退单文件读取'), { name: 'LegacyBatchError' });
      }
      if (blob) loaded = await decodeBatch(blob, missing.map(item => item.file));
    }
    if (missing.length && !loaded.length) {
      // This is inside one of two network slots. Legacy requests stay bounded too.
      for (const item of missing) {
        check(); const blob = await read(item.file, controller.signal);
        if (blob.size !== item.file.size) throw Object.assign(new Error('原型资源读取不完整：' + item.file.path), { name: 'IntegrityError' });
        loaded.push([item.file.id, blob]);
      }
    }
    check();
    const byId = new Map(loaded);
    for (const item of missing) {
      const blob = byId.get(item.file.id);
      if (!blob || blob.size !== item.file.size) throw Object.assign(new Error('原型资源批次不完整'), { name: 'IntegrityError' });
    }
    // Publish to cache only after the entire batch has passed validation.
    for (const item of missing) cache?.put(key(item.file), byId.get(item.file.id));
    for (const item of group) {
      if (pending.get(item.file.id) === item) pending.delete(item.file.id);
      item.resolve(cached.get(item.file.id) || byId.get(item.file.id));
    }
  }
  return {
    signal: controller.signal, authorize: verify,
    read(file) {
      try { check(); } catch (error) { return Promise.reject(error); }
      if (pending.has(file.id)) return pending.get(file.id).promise;
      let resolve, reject;
      const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
      const item = { file, promise, resolve, reject }; pending.set(file.id, item); queue.push(item); schedule(); return promise;
    },
    dispose() { disposed = true; stop(); signal?.removeEventListener('abort', stop); cache?.signal.removeEventListener('abort', stop); },
  };
}
