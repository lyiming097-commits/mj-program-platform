import { category } from './common.js';
import { warehouseScaled, warehouseDecimal } from './warehouse-decimals.js';

function shortage(target, projected) {
  const text = String(projected), negative = text.startsWith('-');
  const projectedUnits = warehouseScaled(negative ? text.slice(1) : text) * (negative ? -1n : 1n);
  const units = warehouseScaled(target) - projectedUnits;
  return Number(warehouseDecimal(units > 0n ? units : 0n));
}

export function projectGlobalInventory(data, account = 'all') {
  return data.warehouseSummary.map(row => {
    const policy = account === 'all' ? null : data.policies.find(value => value.itemId === row.itemId && value.ledgerId === account);
    const available = Number(row.freeQuantity), safety = row.safetyQuantity == null ? null : Number(row.safetyQuantity);
    const target = policy?.targetQuantity == null ? safety : Number(policy.targetQuantity);
    const targetExact = policy?.targetQuantity ?? row.safetyQuantity;
    const effectiveTargetExact = safety == null ? null : warehouseScaled(row.safetyQuantity) > warehouseScaled(targetExact) ? row.safetyQuantity : targetExact;
    const effectiveTarget = effectiveTargetExact == null ? null : Number(effectiveTargetExact);
    const projected = Number(policy?.projectedQuantity ?? available);
    const gap = safety == null ? null : shortage(row.safetyQuantity, policy?.projectedQuantity ?? row.freeQuantity);
    const low = safety != null && warehouseScaled(row.freeQuantity) < warehouseScaled(row.safetyQuantity), risk = Boolean(policy) && gap > 0;
    const high = Boolean(policy) && effectiveTarget != null && warehouseScaled(effectiveTargetExact) > 0n && warehouseScaled(row.freeQuantity) > warehouseScaled(effectiveTargetExact);
    return { id: `warehouse:${row.materialId}`, itemId: row.itemId, accountId: account, globalStock: true,
      code: row.code, name: row.name, model: row.model, unit: row.unit, category: category(data.items.find(item => item.id === row.itemId)?.kind || 'material'),
      onHand: Number(row.qualifiedOnHand), qualified: Number(row.qualifiedOnHand), occupied: Number(row.reservedQuantity),
      pending: Number(row.pendingInspectionQuantity), available, planned: Number(row.plannedQuantity), stock: {},
      safety, target: account === 'all' ? null : target, effectiveTarget: account === 'all' ? null : effectiveTarget, hasTarget: policy?.targetQuantity != null,
      cycle: account === 'all' ? null : Number(policy?.replenishmentDays || 0), daily: account === 'all' ? null : Number(policy?.dailyConsumption || 0), supply: policy?.defaultSupply || 'buy',
      inTransit: account === 'all' ? null : Number(policy?.purchaseIncoming || 0), productionIncoming: account === 'all' ? null : Number(policy?.productionIncoming || 0),
      incoming: account === 'all' ? null : Number(policy?.purchaseIncoming || 0) + Number(policy?.productionIncoming || 0),
      projected: account === 'all' ? null : projected, gap: account === 'all' ? null : gap, suggested: account === 'all' || effectiveTarget == null ? null : shortage(effectiveTargetExact, policy?.projectedQuantity ?? row.freeQuantity),
      parameters: `${row.safetyQuantity ?? '未读取'} / ${account === 'all' ? '—' : policy?.targetQuantity ?? '待设置'}`,
      cycleUse: account === 'all' ? '—' : `${Number(policy?.replenishmentDays || 0)} 天 / ${Number(policy?.dailyConsumption || 0)}`,
      planningBlockedReason: row.planningBlockedReason || '',
      low, risk, high, daysLeft: null, status: row.planningBlockedReason ? '历史计划待核对' : !row.itemId ? '采购物料未匹配' : row.status !== '启用' ? '仓储物料已停用' : safety == null ? '仓储安全库存未读取' : low ? '低于安全线' : risk ? '周期内有缺口' : high ? '库存偏高' : '库存正常',
      warehouseExact: { qualified: row.qualifiedOnHand, onHand: row.qualifiedOnHand, occupied: row.reservedQuantity, planned: row.plannedQuantity, pending: row.pendingInspectionQuantity, available: row.freeQuantity, safety: row.safetyQuantity },
      warehouseAsOf: data.warehouseSummaryAsOf || '', positions: row.positions, server: policy || null,
    };
  });
}
