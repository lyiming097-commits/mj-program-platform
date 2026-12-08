import { onScopeDispose, watch } from "vue";

export const REQUIREMENT_POLL_INTERVAL_MS = 60_000;

export function createRequirementPagePollingController({
  isActive,
  initialRefresh,
  refresh,
  intervalMs = REQUIREMENT_POLL_INTERVAL_MS,
  documentRef = globalThis.document,
  setTimer = globalThis.setTimeout,
  clearTimer = globalThis.clearTimeout,
} = {}) {
  if (typeof isActive !== "function") throw new TypeError("isActive must be a function");
  if (typeof initialRefresh !== "function") throw new TypeError("initialRefresh must be a function");
  if (typeof refresh !== "function") throw new TypeError("refresh must be a function");

  let running = false;
  let initialized = false;
  let timer = null;
  let inFlight = null;

  function isVisible() {
    return !documentRef || documentRef.visibilityState === "visible";
  }

  function canRefresh() {
    return running && Boolean(isActive()) && isVisible();
  }

  function clearScheduledRefresh() {
    if (timer === null) return;
    clearTimer(timer);
    timer = null;
  }

  function scheduleNextRefresh() {
    clearScheduledRefresh();
    if (!canRefresh()) return;
    timer = setTimer(() => {
      timer = null;
      void request().catch(() => {});
    }, intervalMs);
  }

  function request() {
    if (!canRefresh()) return Promise.resolve(false);
    if (inFlight) return inFlight;
    clearScheduledRefresh();
    const first = !initialized;
    initialized = true;
    inFlight = Promise.resolve()
      .then(() => (first ? initialRefresh() : refresh()))
      .finally(() => {
        inFlight = null;
        scheduleNextRefresh();
      });
    return inFlight;
  }

  function handleActiveChange(active) {
    if (!running) return Promise.resolve(false);
    if (!active) {
      clearScheduledRefresh();
      return Promise.resolve(false);
    }
    return request();
  }

  function handleVisibilityChange() {
    if (!running) return;
    if (!isVisible()) {
      clearScheduledRefresh();
      return;
    }
    if (isActive()) void request().catch(() => {});
  }

  function start() {
    if (running) return;
    running = true;
    documentRef?.addEventListener?.("visibilitychange", handleVisibilityChange);
  }

  function stop() {
    if (!running) return;
    running = false;
    clearScheduledRefresh();
    documentRef?.removeEventListener?.("visibilitychange", handleVisibilityChange);
  }

  return { handleActiveChange, request, start, stop };
}

export function useRequirementPagePolling(activeSource, { initialRefresh, refresh }) {
  const controller = createRequirementPagePollingController({
    isActive: () => Boolean(activeSource()),
    initialRefresh,
    refresh,
  });
  controller.start();
  const stopWatch = watch(
    activeSource,
    (active) => { void controller.handleActiveChange(active).catch(() => {}); },
    { immediate: true },
  );

  function stop() {
    stopWatch();
    controller.stop();
  }
  onScopeDispose(stop);
  return { refresh: controller.request, stop };
}
