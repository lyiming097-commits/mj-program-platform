import { onBeforeUnmount, ref, watch, toValue } from 'vue';
import { apiGet } from '../api.js';
import { API } from '../data/server/common.js';
import { onPendingItemsChanged, pendingSummary } from '../domain/pending-items.js';

export function usePendingItems({ identity, enabled, supported }) {
  const open = ref(false), category = ref('all'), search = ref(''), page = ref(1), pageSize = ref(20);
  const summary = ref(null), result = ref(null), error = ref(''), loading = ref(false);
  let generation = 0, disposed = false, flight = null, queued = false;
  const active = () => !disposed && toValue(enabled) && toValue(supported);
  async function refresh({ force = false } = {}) {
    if (!active() || (!force && document.visibilityState === 'hidden')) return;
    if (flight) { queued = true; return flight; }
    const key = toValue(identity), serial = generation, list = open.value;
    const params = { category:category.value, search:search.value, page:page.value, pageSize:pageSize.value };
    const queryKey = JSON.stringify(params);
    loading.value = true; error.value = '';
    flight = (async () => {
      try {
        const value = await apiGet(`${API}/pending-items${list ? '' : '/summary'}`, list ? params : {});
        if (disposed || serial !== generation || key !== toValue(identity)) return;
        summary.value = pendingSummary(list ? value.summary : value);
        if (list && open.value && queryKey === JSON.stringify({category:category.value,search:search.value,page:page.value,pageSize:pageSize.value})) {
          if (!Array.isArray(value.items) || !Number.isSafeInteger(value.total)) throw new Error('待办列表返回无效，请重试');
          result.value = value; page.value = value.page;
        }
      } catch (cause) {
        if (!disposed && serial === generation && key === toValue(identity)) error.value = cause.message || '待办读取失败，请重试';
      } finally {
        if (serial === generation) {
          loading.value = false; flight = null;
          if (queued) { queued = false; void refresh({ force:true }); }
        }
      }
    })();
    return flight;
  }
  watch(() => [toValue(identity), toValue(enabled), toValue(supported)], () => {
    generation++; flight = null; queued = false;
    summary.value = null; result.value = null; error.value = ''; loading.value = false;
    open.value = false; category.value = 'all'; search.value = ''; page.value = 1;
    void refresh();
  }, { immediate:true, flush:'sync' });
  watch([open, category, search, pageSize], () => { page.value = 1; if (open.value) void refresh({ force:true }); });
  function change(value) { if (value.pageSize) pageSize.value=Number(value.pageSize); else {page.value=value.page;void refresh({force:true});} }
  const resume = () => { if (document.visibilityState !== 'hidden') void refresh(); };
  const timer = setInterval(resume, 30_000);
  const unsubscribe = onPendingItemsChanged(() => { void refresh({force:true}); });
  window.addEventListener('focus', resume); document.addEventListener('visibilitychange', resume);
  onBeforeUnmount(() => { disposed=true;generation++;clearInterval(timer);unsubscribe();window.removeEventListener('focus',resume);document.removeEventListener('visibilitychange',resume); });
  return { open, category, search, page, pageSize, summary, result, error, loading, refresh, change };
}
