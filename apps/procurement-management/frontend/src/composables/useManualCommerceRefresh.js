import { onScopeDispose, ref, watch } from 'vue';

const SYNCING = '正在同步商务订单';
const BACKGROUND = '商务订单仍在后台同步，完成后会自动刷新。';
const RETRYING = '商务同步暂未完成，后台正在重试。';
const STATUS_PENDING = '暂时无法读取商务同步进度，稍后继续检查。';
const UNAVAILABLE = '商务订单同步暂不可用，采购侧已有数据仍可查看。';

function pause(delay, signal) {
  return new Promise(resolve => {
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', cancel);
      resolve();
    }, delay);
    function cancel() {
      clearTimeout(timer);
      resolve();
    }
    signal.addEventListener('abort', cancel, { once: true });
  });
}

export function useManualCommerceRefresh({ scope, supported, request, status, readCurrent }) {
  const waiting = ref(false);
  const message = ref('');
  let current = null;

  function reset() {
    current?.abort();
    current = null;
    waiting.value = false;
    message.value = '';
  }
  watch(scope, reset, { flush: 'sync' });
  onScopeDispose(reset);

  async function start() {
    if (waiting.value) return;
    reset();
    const controller = new AbortController();
    current = controller;
    const { signal } = controller;
    const isCurrent = () => current === controller && !signal.aborted;
    let foregroundTimer, deadline;

    waiting.value = true;
    try {
      if (!supported()) {
        message.value = '当前后端尚未启用商务订单主动同步。';
        await readCurrent(isCurrent);
        return;
      }
      message.value = SYNCING;
      foregroundTimer = setTimeout(() => {
        if (!isCurrent()) return;
        waiting.value = false;
        if (message.value === SYNCING) message.value = BACKGROUND;
        void readCurrent(isCurrent);
      }, 20_000);
      deadline = setTimeout(() => {
        if (!isCurrent()) return;
        message.value = '商务订单同步尚未确认完成，可稍后刷新查看。';
        controller.abort();
      }, 120_000);

      const queued = await request({ signal });
      const generation = queued?.item?.generation;
      if (typeof generation !== 'string' || !/^[1-9]\d*$/.test(generation)) throw new Error('同步请求响应不完整');
      while (isCurrent()) {
        const result = await status(generation, { signal }).catch(error => {
          if (error.status >= 400 && error.status < 500) throw error;
          return null;
        });
        if (!isCurrent()) return;
        const phase = result?.item?.status;
        if (phase === 'completed') {
          clearTimeout(foregroundTimer);
          clearTimeout(deadline);
          await readCurrent(isCurrent);
          if (isCurrent()) message.value = '';
          return;
        }
        if (phase === 'unavailable') message.value = UNAVAILABLE;
        else if (phase === 'retrying') message.value = RETRYING;
        else if (!result) message.value = STATUS_PENDING;
        else message.value = waiting.value ? SYNCING : BACKGROUND;
        await pause(waiting.value ? 1_000 : 5_000, signal);
      }
    } catch {
      if (isCurrent()) {
        message.value = '商务订单同步请求未能确认，可再次刷新重试。';
        await readCurrent(isCurrent);
      }
    } finally {
      clearTimeout(foregroundTimer);
      clearTimeout(deadline);
      if (current === controller) {
        current = null;
        waiting.value = false;
      }
    }
  }

  return { start, waiting, message };
}
