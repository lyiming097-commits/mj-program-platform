// One coordinator per login context. Source failures are isolated; no local
// content/state is changed optimistically and expired grants are never extended.
export const externalSyncKey = Symbol('task.external-sync');
const SYNC_CHANNEL = 'mj-task-external-sync';
const LOCK_TTL_MS = 45_000;
const COMPLETION_COOLDOWN_MS = 20_000;

function coordinationStorageKey(key) {
  return `mj-task-external-sync:${key || 'anonymous'}`;
}

function createCoordination(key, onRemoteRefresh) {
  if (typeof window === 'undefined') return { acquire: () => true, release: () => {}, dispose: () => {} };
  const storageKey = coordinationStorageKey(key);
  const owner = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  const channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel(SYNC_CHANNEL) : null;
  const onMessage = event => {
    const message = event.data;
    if (message?.type === 'completed' && message.key === storageKey && message.owner !== owner) onRemoteRefresh(message);
  };
  channel?.addEventListener('message', onMessage);
  function acquire(force = false) {
    try {
      const current = JSON.parse(window.localStorage.getItem(storageKey) || 'null');
      if (current?.owner && current.owner !== owner && Number(current.expiresAt) > Date.now()) return false;
      if (!force && Number(current?.completedAt) + COMPLETION_COOLDOWN_MS > Date.now()) return false;
      window.localStorage.setItem(storageKey, JSON.stringify({ owner, expiresAt: Date.now() + LOCK_TTL_MS }));
    } catch { return true; }
    return true;
  }
  function release(message = {}) {
    try {
      const current = JSON.parse(window.localStorage.getItem(storageKey) || 'null');
      if (current?.owner === owner) {
        window.localStorage.setItem(storageKey, JSON.stringify({ completedAt: Date.now() }));
      }
    } catch {}
    channel?.postMessage({ type: 'completed', key: storageKey, owner, ...message });
  }
  function dispose() {
    channel?.removeEventListener('message', onMessage);
    channel?.close();
  }
  return { acquire, release, dispose };
}

export function createExternalTaskSync({ api, onRefresh = () => {}, onState = () => {}, now = Date.now,
  coordinationKey = '' }) {
  let disposed = false, running = false, previousSources = '', refreshDeadline = Infinity;
  const unwrap = value => value?.data ? { ...value, ...value.data } : value;
  const coordination = createCoordination(coordinationKey, message => {
    if (disposed || message.needsRefresh !== true) return;
    refreshDeadline = Math.min(refreshDeadline, Number(message.refreshDeadline) || Infinity);
    onRefresh();
  });
  async function run({ force = false } = {}) {
    if (disposed || running) return;
    if (!coordination.acquire(force)) return;
    running = true;
    let ownsLock = true;
    try {
      const sources = unwrap(await api.getExternalSources()).sources;
      if (disposed) return;
      if (!Array.isArray(sources)) throw new Error('外部来源返回格式错误');
      const sourceKey = sources.map(source => source.appId).sort().join(',');
      let needsRefresh = sourceKey !== previousSources || now() >= refreshDeadline;
      let nextDeadline = Infinity;
      function receipt(page) {
        // Old servers have no invalidation receipt: preserve their refresh behavior.
        if (page.refreshRequired !== false) needsRefresh = true;
        const expires = page.accessExpiresAt ? Date.parse(page.accessExpiresAt) : NaN;
        if (Number.isFinite(expires)) nextDeadline = Math.min(nextDeadline, expires - 30_000);
      }
      const results = await Promise.allSettled(sources.map(async source => {
        if (!/^[a-z][a-z0-9-]{0,49}$/.test(source.appId)) throw new Error('外部来源标识无效');
        let more = true, pages = 0;
        while (more && !disposed) {
          if (++pages > 1000) throw new Error('来源任务分页过多，请联系管理员');
          const page = unwrap(await api.syncExternalSource(source.appId));
          if (typeof page?.hasMore !== 'boolean') throw new Error('来源同步分页无效');
          receipt(page);
          more = page.hasMore;
        }
        let after = '0';
        const seen = new Set();
        do {
          if (disposed) return;
          if (seen.has(after)) throw new Error('来源授权分页无效');
          seen.add(after);
          const page = unwrap(await api.renewExternalSource(source.appId, after));
          if (typeof page?.hasMore !== 'boolean') throw new Error('来源授权分页无效');
          receipt(page);
          after = page.hasMore ? page.nextAfter : null;
          if (page.hasMore && (typeof after !== 'string' || !/^\d+$/.test(after))) throw new Error('来源授权分页无效');
        } while (after);
      }));
      if (disposed) return;
      onState(results.flatMap((result, index) => result.status === 'rejected'
        ? [{ appId: sources[index].appId, name: sources[index].name || sources[index].appId,
          message: result.reason?.message || '暂时无法同步' }] : []));
      // Failure can revoke access after earlier pages succeeded. Renewed server
      // leases must not indefinitely postpone refreshing the lease shown in UI.
      if (results.some(result => result.status === 'rejected')) needsRefresh = true;
      if (needsRefresh) { onRefresh(); refreshDeadline = nextDeadline; }
      previousSources = sourceKey;
      coordination.release({ needsRefresh, refreshDeadline: nextDeadline, sourceKey });
      ownsLock = false;
    } catch (reason) {
      if (!disposed) onState([{ appId: '', name: '外部任务', message: reason?.message || '暂时无法读取来源' }]);
    } finally {
      if (ownsLock) coordination.release();
      running = false;
    }
  }
  return { run, dispose: () => { disposed = true; coordination.dispose(); } };
}

export function externalTaskActions(task, now = Date.now()) {
  const source = task?.external;
  if (task?.recordOrigin !== 'external' || !source || !(Date.parse(source.accessExpiresAt) > now)) return [];
  return ['complete', 'terminate', 'reopen'].filter(action => source.capabilities?.actions?.includes(action));
}

export function externalTaskEditableFields(task, now = Date.now()) {
  const source = task?.external;
  if (task?.recordOrigin !== 'external' || !source || !(Date.parse(source.accessExpiresAt) > now)) return [];
  return ['title', 'assignee', 'startDate', 'dueDate'].filter(field => source.capabilities?.editableFields?.includes(field));
}
