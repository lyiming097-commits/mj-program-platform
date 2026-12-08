import {quantityUnits} from '../utils/quantities.js';

// API availability is authoritative. The fallback supports old read-only shapes.
export function availableQuantityUnits(row) {
  if (['已封存','已锁定','待处理'].includes(row?.status)
      || row?.warehouseStatus && row.warehouseStatus !== '在用'
      || row?.materialStatus && row.materialStatus !== '启用'
      || row?.locationStatus && !['在用','预警'].includes(row.locationStatus)) return 0n;
  const free = row?.availableQuantity !== undefined && row.availableQuantity !== null
    ? quantityUnits(row.availableQuantity)
    : quantityUnits(row?.onHand || '0') - quantityUnits(row?.locked || '0') - quantityUnits(row?.businessReservedQuantity || '0');
  return free > 0n ? free : 0n;
}
