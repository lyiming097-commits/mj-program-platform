import { computed, onBeforeUnmount, reactive, toValue, watch } from 'vue';
import { createSettlementV3Gateway } from '../data/settlement-v3-gateway.js';
import { canUseBusiness, canApprove, canUseFinance } from '../domain/access.js';

// Form dependencies only: this context never loads a ledger list or changes navigation.
export function useSettlementContext({ state, account, scope = '', writable = true, autoLoad = true }) {
  const gateway = createSettlementV3Gateway();
  const identity = computed(() => {
    const value = toValue(state), access = value.server?.access;
    return JSON.stringify([value.context?.userId, access?.actorUserId, access?.orgRevision,
      access?.permissionsVersion, access?.roles, value.context?.account, toValue(account), toValue(scope)]);
  });
  const supported = computed(() => toValue(state).server?.access?.features?.settlementV3 === true);
  const purchaser = computed(() => toValue(writable) && canUseBusiness(toValue(state)));
  const finance = computed(() => toValue(writable) && canUseFinance(toValue(state)));
  const supervisor = computed(() => toValue(writable) && canApprove(toValue(state)));
  const metadata = reactive({ people: [], accounts: [], error: '', loading: false });
  let sequence = 0, disposed = false, pending;
  async function loadMetadata() {
    if (!supported.value) return;
    const key = identity.value;
    if (pending?.key === key) return pending.promise;
    const serial = ++sequence;
    metadata.loading = true; metadata.error = '';
    const promise = (async () => {
      const result = await Promise.allSettled([gateway.people(), gateway.get('accounts', { ledgerId: toValue(account) === 'all' ? '' : toValue(account) })]);
      if (disposed || serial !== sequence || key !== identity.value) return;
      if (result[0].status === 'fulfilled') metadata.people = result[0].value.employees || [];
      if (result[1].status === 'fulfilled') metadata.accounts = result[1].value.items || [];
      metadata.error = result.filter(row => row.status === 'rejected').map(row => row.reason?.message || '办理目录读取失败').join('；');
      metadata.loading = false; pending = null;
    })();
    pending = { key, promise }; return promise;
  }
  watch(() => [identity.value, supported.value], () => {
    sequence++; pending = null;
    Object.assign(metadata, { people: [], accounts: [], error: '', loading: false });
    if (autoLoad) void loadMetadata();
  }, { immediate: true });
  onBeforeUnmount(() => { disposed = true; sequence++; });
  return { gateway, identity, supported, purchaser, finance, supervisor, metadata, loadMetadata };
}
