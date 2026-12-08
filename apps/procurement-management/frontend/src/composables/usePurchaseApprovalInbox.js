import { computed, onScopeDispose, ref, watch } from 'vue';
import { useProcurementBusiness } from './procurement-business.js';
import { urlObject } from './useWorkbenchList.js';

export function usePurchaseApprovalInbox(props, emit) {
  const business = useProcurementBusiness();
  const enabled = computed(() => props.kind === 'purchase' && Boolean(props.state.server));
  const result = ref(null), loading = ref(false), error = ref('');
  const params = computed(() => new URLSearchParams(props.search));
  const filters = computed(() => urlObject(props.search, 'approvalFilters'));
  const request = computed(() => ({ ledgerId: props.state.context.account,
    page: Math.max(1, Math.trunc(Number(params.value.get('approvalPage'))) || 1),
    pageSize: [20, 50, 100].includes(Number(params.value.get('approvalPageSize'))) ? Number(params.value.get('approvalPageSize')) : 20,
    filters: filters.value }));
  const key = computed(() => JSON.stringify(request.value));
  const scope = computed(() => `${props.identity}:${props.state.server?.access?.userId}:${props.state.context.account}:${props.state.server?.dataRevision || 0}`);
  let sequence = 0, disposed = false, timer;
  watch(scope, () => { result.value = null; error.value = ''; }, { flush: 'sync' });
  async function refresh() {
    clearTimeout(timer);
    const current = ++sequence, started = scope.value, fingerprint = key.value;
    const active = () => !disposed && current === sequence && started === scope.value && fingerprint === key.value && enabled.value;
    if (!enabled.value || !business.ready.value || !props.state.context.account) { loading.value = false; return; }
    loading.value = true; error.value = '';
    try {
      const data = await business.queryPurchaseApprovals(request.value);
      if (!active()) return;
      if (!Array.isArray(data.items) || !data.filterOptions) throw new Error('采购审批列表响应不完整，请重试。');
      result.value = data;
      if (data.page !== request.value.page) emit('list-change', { approvalPage: data.page }, true);
    } catch (reason) { if (active()) error.value = reason.message || '采购审批读取失败，请重试。'; }
    finally { if (active()) loading.value = false; }
  }
  watch([enabled, scope, key, () => business.ready.value, () => business.listRevision.value], (next, previous = []) => {
    sequence++; clearTimeout(timer);
    if (!enabled.value) { loading.value = false; return; }
    loading.value = true;
    if (next[0] === previous[0] && next[1] === previous[1] && next[2] !== previous[2]) timer = setTimeout(refresh, 150);
    else void refresh();
  }, { immediate: true });
  onScopeDispose(() => { disposed = true; sequence++; clearTimeout(timer); });
  return { enabled, result, loading, error, filters, refresh,
    change: patch => emit('list-change', { ...(patch.page ? { approvalPage: patch.page } : {}), ...(patch.pageSize ? { approvalPageSize: patch.pageSize, approvalPage: 1 } : {}) }),
    filter: ({ key, value }) => emit('list-change', { approvalFilters: JSON.stringify({ ...filters.value, [key]: value }), approvalPage: 1 }) };
}
