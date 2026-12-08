import { onScopeDispose, watch } from "vue";

export function createActiveRefreshController(isActive, refresh) {
  let attempted = false;
  let inFlight = null;
  let queued = false;
  let stopped = false;

  async function drain() {
    let result = false;
    do {
      queued = false;
      if (stopped || !isActive()) break;
      const initial = !attempted;
      attempted = true;
      result = await refresh({ initial });
    } while (queued && !stopped && isActive());
    return result;
  }

  function request() {
    if (stopped || !isActive()) return Promise.resolve(false);
    if (inFlight) {
      queued = true;
      return inFlight;
    }
    inFlight = drain().finally(() => {
      inFlight = null;
      if (queued && !stopped && isActive()) {
        queued = false;
        void request().catch(() => {});
      }
    });
    return inFlight;
  }

  function stop() {
    stopped = true;
    queued = false;
  }

  return { request, stop };
}

export function useActivePageRefresh(activeSource, refresh) {
  const controller = createActiveRefreshController(
    () => Boolean(activeSource()),
    refresh,
  );
  const stopWatch = watch(
    activeSource,
    (active, previous) => {
      if (active && !previous) void controller.request().catch(() => {});
    },
    { immediate: true },
  );

  let disposed = false;
  function stop() {
    if (disposed) return;
    disposed = true;
    stopWatch();
    controller.stop();
  }
  onScopeDispose(stop);

  return { refresh: controller.request, stop };
}
