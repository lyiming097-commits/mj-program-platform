import { moneyInputText } from './money.js';
export const recommendationMessage = result => ({
  preferred: '供货关系推荐首选供应商，可手动选择或更换。',
  single: '当前物料仅有一家有效供货供应商，可手动选择或更换。',
  multiple: '有多家有效供应商且未设首选，请选择供应商。',
  none: '当前物料没有有效的供货关系，请手动选择供应商。',
  item_unmatched: '尚未匹配有效物料档案，请核对编码和单位后选择供应商。',
}[result?.reason] || '');

export const supplierPriceLabel = candidate => candidate?.priceSource === 'shared_reference' ? '共享含税参考价' : '账套历史采购价';

/** Keep suggestion ownership outside drafts so it is never sent as business data. */
export function createSupplierRecommendations(supplierKey = 'supplierProfileId', priceKey = 'unitPrice') {
  const states = new WeakMap();
  const state = target => {
    if (!states.has(target)) states.set(target, { manualSupplier: Boolean(target[supplierKey]), manualPrice: Number(target[priceKey] || 0) !== 0 });
    return states.get(target);
  };
  function price(target, result) {
    const meta = state(target);
    if (meta.manualPrice) return;
    const candidate = result?.candidates?.find(row => row.supplierProfileId === target[supplierKey]);
    target[priceKey] = moneyInputText(candidate?.unitPrice ?? '0');
  }
  return {
    track: state,
    apply(target, result) {
      const meta = state(target);
      if (!meta.manualSupplier) target[supplierKey] = result.recommendedSupplierProfileId || '';
      price(target, result);
    },
    select(target, value, result) {
      state(target).manualSupplier = true;
      target[supplierKey] = value;
      price(target, result);
    },
    priceChanged(target) { state(target).manualPrice = true; },
  };
}
