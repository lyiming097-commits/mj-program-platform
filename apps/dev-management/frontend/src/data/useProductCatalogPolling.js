const DEFAULT_POLL_INTERVAL_MS = 30_000;

export function createProductCatalogPoller({
  fetchMeta,
  onMeta,
  intervalMs = DEFAULT_POLL_INTERVAL_MS,
  documentRef = globalThis.document,
  setTimer = globalThis.setTimeout,
  clearTimer = globalThis.clearTimeout,
} = {}) {
  if (typeof fetchMeta !== "function") throw new TypeError("fetchMeta must be a function");
  if (typeof onMeta !== "function") throw new TypeError("onMeta must be a function");

  let running = false;
  let timer = null;
  let inFlight = null;

  function isVisible() {
    return !documentRef || documentRef.visibilityState === "visible";
  }

  function clearScheduledCheck() {
    if (timer === null) return;
    clearTimer(timer);
    timer = null;
  }

  function scheduleNextCheck() {
    clearScheduledCheck();
    if (!running || !isVisible()) return;
    timer = setTimer(() => {
      timer = null;
      void checkNow();
    }, intervalMs);
  }

  function checkNow() {
    if (!running || !isVisible()) return Promise.resolve(false);
    if (inFlight) return inFlight;

    clearScheduledCheck();
    inFlight = Promise.resolve()
      .then(() => fetchMeta())
      .then((meta) => {
        if (!running || !isVisible()) return false;
        return onMeta(meta);
      })
      .catch(() => false)
      .finally(() => {
        inFlight = null;
        scheduleNextCheck();
      });
    return inFlight;
  }

  function handleVisibilityChange() {
    if (!running) return;
    if (!isVisible()) {
      clearScheduledCheck();
      return;
    }
    void checkNow();
  }

  function start() {
    if (running) return inFlight || Promise.resolve(false);
    running = true;
    documentRef?.addEventListener?.("visibilitychange", handleVisibilityChange);
    return checkNow();
  }

  function stop() {
    if (!running) return;
    running = false;
    clearScheduledCheck();
    documentRef?.removeEventListener?.("visibilitychange", handleVisibilityChange);
  }

  return { checkNow, start, stop };
}

export { DEFAULT_POLL_INTERVAL_MS };
