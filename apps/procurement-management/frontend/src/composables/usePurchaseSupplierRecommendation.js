import { formatMoney } from '../domain/money.js';
import { computed, onScopeDispose, ref, watch } from 'vue';
import { supplierSupplyGateway } from '../data/supplier-supply-gateway.js';
import { createSupplierRecommendations, recommendationMessage, supplierPriceLabel } from '../domain/supplier-recommendations.js';

export const supplierRecommendationKey = Symbol('procurement-supplier-recommendation');

export function usePurchaseSupplierRecommendation(props) {
  const result = ref(null), options = ref(null), loading = ref(false), error = ref('');
  const controller = createSupplierRecommendations('supplier', 'price');
  let generation = 0, timer;
  const identity = () => JSON.stringify([props.state.context.account, props.draft.contractKind, props.draft.itemId, props.draft.code, props.draft.unit]);
  const enabled = () => (props.state.server) && !props.draft.id && !props.purchase && !props.readonly;
  async function reload() {
    const ticket = ++generation;
    if (!enabled() || !props.draft.code && !props.draft.itemId || !props.state.context.account || props.state.context.account === 'all') { result.value=null; loading.value=false; return; }
    const target = props.draft, key = identity(); controller.track(target);
    loading.value=true; error.value='';
    try {
      const response = await supplierSupplyGateway.resolve({ ledgerId:props.state.context.account, kind:props.draft.contractKind === 'outsourcing' ? 'outsource' : 'purchase',
        items:[{key:'item',...(props.draft.itemId ? {itemId:props.draft.itemId} : {itemCode:props.draft.code,unit:props.draft.unit})}] });
      if (ticket !== generation || !enabled() || props.draft !== target || identity() !== key) return;
      result.value=response.items[0]; options.value=response.suppliers;
      controller.apply(target,result.value);
    } catch (cause) { if (ticket === generation) error.value=cause.message || '供应商建议加载失败，请重试或手动选择'; }
    finally { if (ticket === generation) loading.value=false; }
  }
  watch(() => [identity(), enabled()], () => { generation++; clearTimeout(timer); loading.value=false; result.value=null; options.value=null; timer=setTimeout(reload,200); }, {immediate:true});
  onScopeDispose(() => { generation++; clearTimeout(timer); });
  return { options, loading, error, reload, message:computed(() => {
    if (!enabled()) return '';
    const candidate=result.value?.candidates.find(row => row.supplierProfileId === props.draft.supplier);
    const price=candidate?.unitPrice != null ? ` ${supplierPriceLabel(candidate)} ¥ ${formatMoney(candidate.unitPrice)}，可手动修改。` : '';
    return recommendationMessage(result.value) + price;
  }),
    select(value) { controller.select(props.draft,value,result.value); }, priceChanged() { controller.priceChanged(props.draft); } };
}
