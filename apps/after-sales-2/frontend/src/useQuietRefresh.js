import { onBeforeUnmount, ref, watch } from 'vue';

// Read one snapshot at a time. A newer filter/identity invalidates an older read;
// background updates wait until pointer gestures, selections and editors finish.
export function interactionPending() {
  return Boolean(document.querySelector('[data-is-down="true"]') || window.getSelection()?.isCollapsed === false
    || (document.activeElement?.matches('input,textarea,[contenteditable="true"]') && !document.activeElement?.closest('.money-filter-panel,.as-task-filters,.as-presales-query-filters')));
}
export function useQuietRefresh({ key, active, blocked = () => false, read, apply, fail, clear, interval = 30000 }) {
  const loading = ref(false);
  let disposed = false, epoch = 0, running = null, runningEpoch = -1, queued = false, timer, commitTimer, loaded = false, lastRead = 0;
  const current = id => !disposed && active() && id === epoch;
  function schedule() {
    clearTimeout(timer);
    if (!disposed && active() && !document.hidden) timer = setTimeout(() => void refresh(), interval);
  }
  function commit(value, id) {
    clearTimeout(commitTimer);
    if (!current(id)) return;
    if (blocked() || interactionPending() || document.hidden) {
      commitTimer = setTimeout(() => commit(value, id), 200);
      return;
    }
    apply(value); loaded = true; loading.value = false;
  }
  async function refresh() {
    if (disposed || !active() || document.hidden) return;
    clearTimeout(timer);
    if (running) { if (runningEpoch !== epoch) queued = true; return running; }
    if (blocked()) { schedule(); return; }
    const id = epoch; runningEpoch = id;
    loading.value = !loaded;
    running = (async () => {
      try {
        const value = await read();
        if (current(id)) { lastRead = Date.now(); commit(value, id); }
      } catch (reason) {
        if (current(id)) {
          if ([401, 403].includes(Number(reason?.status))) {
            // A snapshot deferred by a selection/editor must not reappear after
            // authorization has been revoked by a later background request.
            epoch++; clearTimeout(commitTimer); clear?.(); loaded = false;
          }
          fail(reason); loading.value = false;
        }
      } finally {
        running = null;
        if (queued) { queued = false; void refresh(); }
        else schedule();
      }
    })();
    return running;
  }
  watch(key, (next, previous) => {
    epoch++; clearTimeout(commitTimer);
    if (previous && next.identity !== previous.identity) { clear?.(); loaded = false; }
    if (active()) void refresh();
  }, { immediate: true, deep: true });
  const visible = () => {
    if (document.hidden) { clearTimeout(timer); return; }
    if (active() && Date.now() - lastRead > 1000) void refresh();
  };
  document.addEventListener('visibilitychange', visible);
  // Visibility handles tab switching; focus handles returning from another app.
  window.addEventListener('focus', visible);
  onBeforeUnmount(() => {
    disposed = true; epoch++; clearTimeout(timer); clearTimeout(commitTimer);
    document.removeEventListener('visibilitychange', visible); window.removeEventListener('focus', visible);
  });
  return { loading, refresh, invalidate() { epoch++; clearTimeout(commitTimer); } };
}
