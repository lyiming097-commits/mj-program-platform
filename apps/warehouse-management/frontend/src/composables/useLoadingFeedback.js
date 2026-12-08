import { onScopeDispose, ref, toValue, watch } from 'vue';

export const LOADING_DELAY = 200;
export const LONG_WAIT_DELAY = 8000;

// A sequence owns its timers, including when consecutive requests stay busy.
export function useLoadingFeedback(active, requestKey = () => '', clock = globalThis) {
  const visible = ref(false), longWait = ref(false);
  let sequence = 0, reveal, explain;
  function clear() {
    sequence++;
    clock.clearTimeout(reveal);
    clock.clearTimeout(explain);
    visible.value = false;
    longWait.value = false;
  }
  const stop = watch(() => [Boolean(toValue(active)), toValue(requestKey)], ([pending]) => {
    clear();
    if (!pending) return;
    const current = sequence;
    reveal = clock.setTimeout(() => { if (current === sequence) visible.value = true; }, LOADING_DELAY);
    explain = clock.setTimeout(() => { if (current === sequence) longWait.value = true; }, LONG_WAIT_DELAY);
  }, { immediate: true, flush: 'sync' });
  onScopeDispose(() => { stop(); clear(); });
  return { visible, longWait };
}
