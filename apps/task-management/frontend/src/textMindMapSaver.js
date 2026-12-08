import { clone, newId } from "./textMindMap.js";

const retryable = (reason) => !reason?.status || [408, 429, 500, 502, 503, 504].includes(Number(reason.status));
const defaultRetryDelay = (attempt) => new Promise((resolve) => setTimeout(resolve, 1000 * 2 ** attempt));

// Lifecycle operations must stop starting requests after their pane is gone.
// An already-sent operation may still commit; its receipt remains authoritative.
export async function retryTextMindMapOperation({ send, payload, isActive = () => true, retryDelay = defaultRetryDelay }) {
  const request = clone(payload);
  for (let attempt = 0; ; attempt += 1) {
    if (!isActive()) return null;
    try { return await send(clone(request)); }
    catch (reason) {
      if (!isActive()) return null;
      if (attempt >= 3 || !retryable(reason)) throw reason;
      await retryDelay(attempt);
    }
  }
}

// Only one frozen request is in flight. Edits made meanwhile form the next
// snapshot; retries retain operation ID and revision, including after reload.
export function createTextMindMapSaver({ initial, send, persist, onState = () => {}, onSaved = () => {},
  debounceMs = 400, retryDelay = defaultRetryDelay, recovered }) {
  let latest = clone(recovered?.latest || initial), revision = Number(recovered?.revision ?? initial.revision);
  let saved = recovered?.saved ?? (initial.revision ? JSON.stringify(initial) : ""), pending = recovered?.pending || null;
  let running = false, stopped = false, timer, failure = null, attempt = 0, cacheFailure = "", persistChain = Promise.resolve(), activeDrain;
  const signature = () => JSON.stringify({ ...latest, revision });
  const dirty = () => Boolean(pending) || signature() !== saved;
  const state = () => ({ dirty: dirty(), saving: running, error: failure?.message || "", retryAttempt: attempt, cacheError: cacheFailure });
  const notify = () => onState(state());
  function cache() {
    const value = dirty() ? clone({ latest, revision, saved, pending }) : null;
    persistChain = persistChain.catch(() => {}).then(() => persist(value)).then(() => {
      cacheFailure = "";
    }).catch(() => { cacheFailure = "本地草稿暂时无法保存，请等云端保存完成后离开"; }).finally(notify);
    return persistChain;
  }
  async function drain({ retry = false } = {}) {
    clearTimeout(timer);
    if (stopped || running || (failure && !retry)) return !dirty();
    failure = null;
    running = true;
    notify();
    try {
      while (!stopped && dirty()) {
        if (!pending) pending = { ...clone(latest), revision, operationId: newId(), action: "save" };
        await cache();
        let response;
        for (let index = 0; ; index += 1) {
          if (stopped) return false;
          attempt = index;
          notify();
          try { response = await send(clone(pending)); break; }
          catch (reason) {
            if (index >= 3 || !retryable(reason)) throw reason;
            await retryDelay(index);
          }
        }
        if (stopped) return false;
        revision = Number(response.revision);
        const { operationId, action, ...acknowledged } = pending;
        saved = JSON.stringify({ ...acknowledged, revision });
        latest.revision = revision;
        pending = null;
        onSaved({ ...acknowledged, revision, updatedAt: response.updatedAt });
        await cache();
      }
      return !dirty();
    } catch (reason) {
      failure = reason;
      await cache();
      return false;
    } finally { running = false; attempt = 0; notify(); }
  }
  function flush(options = {}) {
    clearTimeout(timer);
    if (activeDrain) return activeDrain;
    activeDrain = drain(options).finally(() => { activeDrain = null; });
    return activeDrain;
  }
  return {
    update(value) {
      latest = { ...clone(value), revision };
      notify();
      void cache();
      clearTimeout(timer);
      if (!failure && !stopped) timer = setTimeout(() => flush(), debounceMs);
    },
    flush,
    state,
    snapshot: () => clone({ latest, revision, pending }),
    dispose() { stopped = true; clearTimeout(timer); },
    async discard() { stopped = true; clearTimeout(timer); await persistChain; await persist(null); },
  };
}
