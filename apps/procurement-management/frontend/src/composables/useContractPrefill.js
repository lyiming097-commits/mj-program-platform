import { onScopeDispose, ref, watch } from 'vue';
import { headerMap } from '../data/server/purchases.js';
import { canPrefillContract, contractPrefillPatch, localContractPrefill } from '../domain/contract-prefill.js';

export function useContractPrefill({ props, draft, readonly, business }) {
  const loading = ref(false), notice = ref(''), userEdited = ref(false);
  const touched = new Set(), keys = [...Object.keys(headerMap), 'buyer', 'approver', 'itemRemark'];
  let generation = 0, applying = false, active = false, flight, automaticApproval;
  function apply(values, baseline) {
    applying = true;
    try {
      const patch = contractPrefillPatch(draft.value, values, headerMap, { baseline, touched });
      Object.assign(draft.value, patch);
      if ('buyerApproval' in patch) automaticApproval = patch.buyerApproval;
    }
    finally { applying = false; }
  }
  watch(() => keys.map(key => draft.value?.[key]), (values, previous) => {
    if (!active || applying || readonly.value) return;
    values.forEach((value, index) => { if (value !== previous[index]) touched.add(keys[index]); });
    userEdited.value = true;
    if (values[keys.indexOf('approver')] !== previous[keys.indexOf('approver')]) {
      if (!touched.has('buyerApproval') && (!draft.value.buyerApproval || draft.value.buyerApproval === automaticApproval)) {
        applying = true;
        try { automaticApproval = draft.value.buyerApproval = localContractPrefill(draft.value, props.state).buyerApproval; }
        finally { applying = false; }
      }
    }
  }, { flush: 'sync' });
  watch(() => draft.value?.contractLines?.map(line => line.itemRemark), () => {
    if (active && !applying && !readonly.value) userEdited.value = true;
  }, { flush: 'sync' });

  function start({ preserveEdits = false } = {}) {
    const request = ++generation;
    active = false; loading.value = false; notice.value = ''; flight = undefined;
    if (!preserveEdits) { touched.clear(); userEdited.value = false; automaticApproval = undefined; }
    if (props.form?.kind !== 'purchase' || readonly.value || !canPrefillContract(draft.value)) return;
    apply(localContractPrefill(draft.value, props.state));
    active = true;
    const current = draft.value, orderId = current.server?.id;
    if (!orderId || !business.contractPrefill) return;
    const baseline = { ...current }, version = current.expectedVersion, supplier = current.supplier;
    loading.value = true;
    flight = (async () => {
      try {
        const { item } = await business.contractPrefill(orderId);
        if (request !== generation || draft.value?.server?.id !== orderId || readonly.value
          || draft.value.expectedVersion !== version || draft.value.supplier !== supplier) return;
        if (item?.orderId !== orderId || String(item.version) !== String(version)
          || item.ledgerId !== current.server.ledgerId || item.supplierProfileId !== supplier) {
          throw new Error('采购单来源已更新，未带入过期资料。请重新打开核对。');
        }
        if (item.eligible) apply(item.values, baseline);
        notice.value = (item.notices || []).map(row => row.message).join(' ');
      } catch (cause) {
        if (request === generation) notice.value = cause.status === 404
          ? '已带入现有采购资料与模板条款，完整主档预填需配套后端上线。'
          : cause.message || '主档资料暂时无法读取，已保留当前填写内容。';
      } finally { if (request === generation) loading.value = false; }
    })();
    return flight;
  }
  async function settle() { await flight; }
  onScopeDispose(() => { generation++; active = false; });
  return { start, retry: () => start({ preserveEdits: true }), settle, loading, notice, userEdited,
    allowSchedule: () => !loading.value && (!active || userEdited.value) };
}
