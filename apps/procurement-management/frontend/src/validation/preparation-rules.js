import { partsStockPlan } from '../domain/parts-stock.js';

/** Data rules also cover selected material rows whose table group is collapsed. */
export function preparationMaterialRules(type, draft, selected, outsourcePlan = new Map()) {
  if (!['parts', 'production'].includes(type)) return [];
  const supplyPlan = type === 'parts'
    ? partsStockPlan(draft.parts.map(part => ({ ...part, selected: selected.includes(part) }))) : outsourcePlan;
  return selected.flatMap(part => {
    const index = draft.parts.indexOf(part), prefix = `parts.${index}.`;
    const fields = [{ key: `${prefix}reserveQuantity`, value: part.reserveQuantity, label: `${part.name}备库数量`, min: 0 }];
    if (type === 'parts' && part.allowedPurchaserUserIds?.length > 1) fields.push({
      key: `${prefix}purchaserUserId`, value: part.purchaserUserId, label: `${part.name}采购负责人`, required: true, choice: true,
    });
    const outsource = type === 'production' && part.sourceType === 'outsource';

    if ((type === 'parts' || outsource) && Number(supplyPlan.get(part.id)?.purchase ?? part.quantity) > 0) {

      fields.push({ key: `${prefix}requiredDate`, value: part.requiredDate, label: `${part.name}要求到货时间`, required: true });
    }
    return fields;
  });
}
