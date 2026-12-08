import { onScopeDispose, ref, toValue, watch } from "vue";

export const LOADING_DELAY = 200;
export const LONG_WAIT_DELAY = 8000;

// Each active request owns its timers so stale requests cannot reveal old feedback.
export function useProcurementLoadingFeedback(active, requestKey = () => "", clock = globalThis) {
  const visible = ref(false);
  const longWait = ref(false);
  let sequence = 0;
  let revealTimer;
  let explanationTimer;

  function clear() {
    sequence += 1;
    clock.clearTimeout(revealTimer);
    clock.clearTimeout(explanationTimer);
    revealTimer = undefined;
    explanationTimer = undefined;
    visible.value = false;
    longWait.value = false;
  }

  const stop = watch(
    () => [Boolean(toValue(active)), toValue(requestKey)],
    ([pending]) => {
      clear();
      if (!pending) return;
      const current = sequence;
      revealTimer = clock.setTimeout(() => {
        if (current === sequence) visible.value = true;
      }, LOADING_DELAY);
      explanationTimer = clock.setTimeout(() => {
        if (current === sequence) longWait.value = true;
      }, LONG_WAIT_DELAY);
    },
    { immediate: true, flush: "sync" },
  );

  onScopeDispose(() => {
    stop();
    clear();
  });

  return { visible, longWait };
}
