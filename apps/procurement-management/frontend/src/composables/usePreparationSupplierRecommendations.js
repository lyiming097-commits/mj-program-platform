import { onScopeDispose, ref, shallowReactive } from 'vue';
import { supplierSupplyGateway } from '../data/supplier-supply-gateway.js';
import { createSupplierRecommendations, recommendationMessage, supplierPriceLabel } from '../domain/supplier-recommendations.js';

export function usePreparationSupplierRecommendations(props, form, draft) {
  const options = ref(null), error = ref('');
  const controller = createSupplierRecommendations();
  let generation = 0;
  const results = shallowReactive(new Map());
  function reset() { generation++; options.value=null; error.value=''; results.clear(); }
  async function load() {
    const ticket=++generation, current=form.value, target=draft.value;
    error.value='';
    if (!current || current.type !== 'finished' || current.registrationId) return;
    if (current.type === 'finished' && (props.detail.taskFlow.preparations || []).some(row => row.taskProductId === current.row.product.id && row.splitKey === (current.row.splitKey || '') && row.executionRefs?.some(ref => ref.type === 'purchase'))) return;
    const parts=current.type === 'finished' ? [target] : target.parts.filter(part => !part.purchaseId && !part.locked && ['purchase','outsource'].includes(part.action));
    parts.forEach(part => controller.track(part));
    const groups=['purchase','outsource'].map(kind => ({kind,parts:parts.filter(part => (part.action === 'outsource' ? 'outsource' : 'purchase') === kind)})).filter(group => group.parts.length);
    try {
      await Promise.all(groups.map(async group => {
        const response=await supplierSupplyGateway.resolve({ledgerId:props.task.accountId,kind:group.kind,items:group.parts.map((part,index) => ({key:String(index),
          ...(part.itemId ? {itemId:part.itemId} : {itemCode:part.code || current.row.code,unit:part.unit || current.row.unit})}))});
        if(ticket !== generation || form.value !== current || draft.value !== target) return;
        options.value=response.suppliers;
        response.items.forEach((result,index) => {const part=group.parts[index];results.set(part,result);controller.apply(part,result);});
      }));
    } catch(cause) { if(ticket === generation) error.value=cause.message || '供货关系读取失败，可手动选择供应商'; }
  }
  function select(target,value) { controller.select(target,value,results.get(target)); }
  onScopeDispose(reset);
  return {options,error,reset,load,select,priceChanged:controller.priceChanged,
    message(target=draft.value) {return recommendationMessage(results.get(target));},
    hint(target) { const candidate=results.get(target)?.candidates.find(row => row.supplierProfileId === target.supplierProfileId); return candidate?.unitPrice != null ? {supplierName:candidate.name,unitPrice:candidate.unitPrice,priceSource:candidate.priceSource,priceLabel:supplierPriceLabel(candidate)} : null; } };
}
