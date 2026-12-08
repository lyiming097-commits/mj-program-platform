import { decimal, scaled } from '../data/server/decimals.js';
import { partsStockPlan } from './parts-stock.js';
import { formatDecimal } from './stock-quantity.js';

const scale = 1000000n;
const maxQuantity = 10n ** 22n - 1n;

function sumByUnit(parts, valueFor, { uniqueItems = false } = {}) {
  const totals = new Map();
  const values = new Map();
  for (const part of parts) {
    const identity = part.itemId || part.id;
    const key = uniqueItems ? JSON.stringify([identity, part.unit]) : part.id;
    const value = formatDecimal(valueFor(part), '');
    // A usable reading can supply the same item's missing duplicate reading.
    if (!values.has(key) || value) values.set(key, [part.unit, value]);
  }
  for (const [unit, value] of values.values()) {
    const subtotal = totals.get(unit);
    if (!value || subtotal === null) totals.set(unit, null);
    else {
      try {
        totals.set(unit, (subtotal || 0n) + scaled(value));
      } catch {
        totals.set(unit, null);
      }
    }
  }
  return [...totals].map(([unit, value]) =>
    [value === null ? '待核对' : formatDecimal(decimal(value)), unit].filter(Boolean).join(' '));
}

export function summarizeComponentMaterials(group, draftParts, currentPlan, inventoryFor, canSelect) {
  const selected = group.eligible.filter(part => part.selected);
  const materials = selected.length ? selected : group.eligible;
  const preview = !selected.length && materials.length > 0;
  let plan = currentPlan;
  if (preview) {
    const inGroup = new Set(materials);
    plan = partsStockPlan(draftParts.map(part => ({
      ...part, selected: inGroup.has(part) || (part.selected && canSelect(part)),
    })));
  }
  return {
    inventory: sumByUnit(group.matching, inventoryFor, { uniqueItems: true }),
    stock: sumByUnit(materials, part => inventoryFor(part) == null ? null : plan.get(part.id)?.stock),
    purchase: sumByUnit(materials, part => inventoryFor(part) == null ? null : plan.get(part.id)?.purchase),
    reserve: sumByUnit(group.matching, part => part.reserveQuantity),
    preview,
  };
}

export function commonComponentPurchasers(parts, registrant, options) {
  if (!parts.length) return [];
  return options.filter(option => parts.every(part =>
    (part.allowedPurchaserUserIds?.length ? part.allowedPurchaserUserIds : [registrant]).includes(option.value)));
}

export function componentReserveQuantities({ count, linesById, componentLineId, parts }) {
  const quantity = scaled(count);
  if (quantity > maxQuantity) throw new Error('额外备库套数超过数量上限。');
  return parts.map(part => {
    let numerator = quantity;
    let denominator = 1n;
    let line = linesById.get(part.id);
    const visited = new Set();
    while (line && line.id !== componentLineId && !visited.has(line.id)) {
      const usage = formatDecimal(line.bomUnitUsage, '');
      if (!usage) throw new Error(`${part.name} 缺少 BOM 单套用量，请刷新核对。`);
      const units = scaled(usage);
      if (units === 0n) throw new Error(`${part.name} 的 BOM 单套用量无效，请刷新核对。`);
      numerator *= units;
      denominator *= scale;
      visited.add(line.id);
      line = linesById.get(line.parentLineId);
    }
    if (line?.id !== componentLineId) throw new Error(`${part.name} 的 BOM 层级已变化，请刷新核对。`);
    // Round up only after the entire path is multiplied, as for BOM demand.
    const result = (numerator + denominator - 1n) / denominator;
    if (result > maxQuantity) throw new Error(`${part.name} 换算后的额外备库数量超过上限。`);
    return decimal(result);
  });
}
