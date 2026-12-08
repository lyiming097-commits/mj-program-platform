import { computed, ref, watch } from 'vue';
import { useProcurementBusiness } from './procurement-business.js';
import { useProcurementToast } from './useProcurementToast.js';
import { businessSettings } from '../domain/business-settings.js';
import { readOnlyReason } from '../domain/disabled-reasons.js';
import { createSettlementGateway } from '../data/settlement-gateway.js';

export function useSettlementWorkspace(tab, queue = ref('')) {
  const business = useProcurementBusiness();
  const feedback = useProcurementToast();
  const gateway = createSettlementGateway();
  const loading = ref(false); const saving = ref(false); const error = ref('');
  const overview = ref({ summary: {}, purchases: [] }); const purchases = ref([]); const expenses = ref([]); const invoices = ref([]); const requests = ref([]); const drafts = ref([]);
  const account = computed(() => business.state.value.context?.account || '');
  const disabledReason = computed(() => saving.value
    ? '正在保存，请稍候再操作。'
    : readOnlyReason(business.state.value));
  let generation = 0;
  async function reload() {
    const current = ++generation; loading.value = true; error.value = '';
    try {
      const ledger = account.value && account.value !== 'all' ? account.value : '';
      const result = await Promise.all([gateway.overview(ledger), gateway.purchases(ledger), gateway.expenses(ledger), gateway.invoices(ledger), gateway.requests(ledger, queue.value), gateway.drafts(ledger), business.ensureReferences?.()]);
      if (current !== generation) return;
      [overview.value, purchases.value, expenses.value, invoices.value, requests.value, drafts.value] = result;
    } catch (e) { if (current === generation) error.value = e.message || '采购结算加载失败'; }
    finally { if (current === generation) loading.value = false; }
  }
  async function run(action) {
    if (saving.value) return;
    saving.value = true; error.value = '';
    try {
      const result = await action();
      await reload();
      const message = error.value ? '已保存，列表刷新失败，请重新加载。' : '已保存至服务器';
      (error.value ? feedback.warning : feedback.success)(message);
      return result;
    } catch (e) {
      error.value = '';
      feedback.error(e.message || '保存失败');
      throw e;
    }
    finally { saving.value = false; }
  }
  watch([account, queue, () => business.ready?.value], () => { if (business.ready?.value !== false) void reload(); }, { immediate: true });
  return { state: business.state, people: computed(() => business.state.value.server?.people?.employees || []), settings: computed(() => businessSettings(business.state.value)), suppliers: computed(() => {
    const server=business.state.value.server || {};
    const ids=new Set((server.profiles || []).map(row=>row.supplierId));
    return (server.suppliers || []).filter(row=>ids.has(row.id));
  }), account, overview, purchases, expenses, invoices, requests, drafts, loading, saving, error, reload, run, gateway, queue, disabledReason, writable: computed(() => business.writable.value && !saving.value && !loading.value && !error.value) };
}
