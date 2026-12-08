import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { useProcurementBusiness } from './procurement-business.js';
import { useSettlementContext } from './useSettlementContext.js';
import { readSettlementLocation, settlementSourceQuery } from '../domain/settlement-v3.js';

export function useSettlementV3(props, emit) {
  const business = useProcurementBusiness(), state = business.state;
  const params = reactive(readSettlementLocation(window.location.search));
  const account = computed(() => state.value.context?.account || 'all');
  const context = useSettlementContext({ state, account });
  const { gateway, identity, supported, purchaser, finance, supervisor, metadata, loadMetadata } = context;
  const tab = computed(() => props.page === 'inputInvoice' ? 'invoices' : props.page === 'auxiliaryFees' ? 'expenses' : 'payment');
  const kind = computed(() => tab.value === 'payment' ? (['sources','requests','drafts','advances'].includes(params.section) ? params.section : 'sources') : tab.value === 'invoices' && params.section === 'missing-invoices' ? 'missing-invoices' : tab.value);
  const cache = reactive({}), saving = ref(false), actionError = ref('');
  const current = computed(() => ({ items: [], total: 0, page: params.page, pageSize: params.pageSize, totalPages: 1, summary: {}, candidates: {}, loading: false, error: '', loaded: false, ...cache[kind.value] }));
  const paymentSummary = ref({}), metricsError = ref(''), approval = reactive({ total: null, loading: false, error: '' });
  let sequence = 0, disposed = false, approvalSequence = 0, approvalPending = null;
  const parameters = (changes = {}) => Object.fromEntries(Object.entries({ ...params, ...changes, ledgerId: account.value === 'all' ? '' : account.value, record: undefined, recordType: undefined, section: undefined }).filter(([, value]) => value !== '' && value != null));
  const query = () => settlementSourceQuery(kind.value, parameters());
  // Match the existing approval button's destination, excluding table filters,
  // status and pagination. The backend restricts this queue to the acting user.
  const approvalQuery = () => parameters({ queue: 'approval', status: '', headerFilters: '{}', page: 1, pageSize: 20 });
  async function reloadApprovalCount() {
    if (disposed || !supported.value || !supervisor.value || business.ready?.value === false || tab.value !== 'payment') return;
    const requestParams = approvalQuery(), key = JSON.stringify([identity.value, requestParams]);
    if (approvalPending?.key === key) return approvalPending.promise;
    const serial = ++approvalSequence;
    approval.loading = true; approval.error = '';
    const response = gateway.page('requests', requestParams);
    const promise = (async () => {
      try {
        const result = await response;
        if (disposed || serial !== approvalSequence) return;
        if (!Number.isInteger(result.total) || result.total < 0) throw new Error('待审批数量返回无效');
        approval.total = result.total;
      } catch (error) {
        if (!disposed && serial === approvalSequence) { approval.total = null; approval.error = error.message || '待审批数量读取失败'; }
      } finally {
        if (!disposed && serial === approvalSequence) { approval.loading = false; approvalPending = null; }
      }
    })();
    approvalPending = { key, promise, response };
    return promise;
  }
  async function reload({ refreshApproval = true } = {}) {
    if (!supported.value || business.ready?.value === false) return;
    if (refreshApproval) void reloadApprovalCount();
    const serial = ++sequence, key = identity.value, target = kind.value, previous = cache[target] || {};
    cache[target] = { ...previous, loading: true, error: '' };
    metricsError.value = '';
    try {
      const requestParams = query();
      const approvalResponse = target === 'requests' && approvalPending?.key === JSON.stringify([identity.value, requestParams]) ? approvalPending.response : null;
      const result = await (approvalResponse || (target === 'advances' ? gateway.get('advances', requestParams) : gateway.page(target, requestParams)));
      if (disposed || sequence !== serial || key !== identity.value || target !== kind.value) return;
      cache[target] = { ...result, loading: false, loaded: true, error: '' };
      if (tab.value === 'payment') {
        if (target === 'sources') paymentSummary.value = result.summary || {};
        else {
          // Keep the four payment cards tied to the complete payment scope,
          // rather than changing their meaning when the records tab opens.
          try {
            const totals = await gateway.page('sources', { ledgerId: account.value === 'all' ? '' : account.value, month: params.month, page: 1, pageSize: 20 });
            if (!disposed && sequence === serial && key === identity.value && target === kind.value) paymentSummary.value = totals.summary || {};
          } catch (error) {
            if (!disposed && sequence === serial && key === identity.value && target === kind.value) metricsError.value = error.message || '付款指标读取失败';
          }
        }
      }
    } catch (error) {
      if (!disposed && sequence === serial && key === identity.value) cache[target] = { ...cache[target], loading: false, error: error.message || '当前列表读取失败，请重试' };
    }
  }
  function location(changes = {}, page = true) {
    const url = new URL(window.location.href);
    Object.entries({ ...changes, ...(page && !Object.hasOwn(changes, 'page') ? { page: 1 } : {}) }).forEach(([key, value]) => {
      params[key] = value;
      if (key==='month'&&value==='')url.searchParams.set('month','all');else if (value === '' || value == null) url.searchParams.delete(key); else url.searchParams.set(key, String(value));
    });
    emit('navigate', url.pathname + url.search);
  }
  function readUrl() { Object.assign(params, readSettlementLocation(window.location.search)); }
  watch(identity, () => { sequence++; Object.keys(cache).forEach(key => delete cache[key]); paymentSummary.value = {}; metricsError.value = ''; });
  watch(() => JSON.stringify([business.ready?.value, supported.value, supervisor.value, identity.value, tab.value, approvalQuery()]), () => {
    approvalSequence++; approvalPending = null;
    Object.assign(approval, { total: null, loading: false, error: '' });
    void reloadApprovalCount();
  }, { immediate: true });
  watch(() => JSON.stringify([business.ready?.value, supported.value, identity.value, kind.value, query()]), () => void reload({ refreshApproval: false }), { immediate: true });
  window.addEventListener('popstate', readUrl);
  onBeforeUnmount(() => { disposed = true; sequence++; approvalSequence++; window.removeEventListener('popstate', readUrl); });
  return { business, state, gateway, params, account, identity, supported, purchaser, finance, supervisor, tab, kind, current, paymentSummary, metricsError, approval, metadata, saving, actionError, query, location, reload, loadMetadata };
}
