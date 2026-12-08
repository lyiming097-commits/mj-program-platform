import { moneyInputText } from './money.js';
import { formatDecimal } from './stock-quantity.js';
import { preparationMaterialLines } from './preparation-material-lines.js';
import { productionDemand } from './production-demand.js';

/** Reconcile the current BOM with stable inventory and execution identities. */
export function buildPreparationParts(current, quantity, type, { purchases, productionOrders, executions }) {
  const firstBy = (rows, key) => { const map = new Map(); for (const row of rows) if (!map.has(row[key])) map.set(row[key], row); return map; };
  const stockByLine = firstBy(current.inventory?.rows || [], 'lineId');
  const linesById = firstBy(current.lines, 'id');
  const byLine = new Map(), bySource = new Map();
  const add = (map, key, value) => { if (!map.has(key)) map.set(key, []); map.get(key).push(value); };
  const dispositionOrder = new Map();
  current.dispositions.forEach((row, index) => {
    dispositionOrder.set(row, index); add(byLine, row.bomRunLineId, row); add(bySource, row.sourceKey, row);
  });
  const dispositionsFor = (line, source) => [...new Set([...(byLine.get(line.id) || []), ...(source ? bySource.get(source) || [] : [])])]
    .sort((a, b) => dispositionOrder.get(a) - dispositionOrder.get(b));
  const purchasesByDisposition = new Map(), purchaseOrder = new Map();
  purchases.forEach((order, index) => {
    purchaseOrder.set(order, index);
    for (const row of order.server?.lines || []) {
      if(row.dispositionId)add(purchasesByDisposition, row.dispositionId, order);
      for(const source of order.server?.allocations||[])if(source.orderLineId===row.id&&source.dispositionId)add(purchasesByDisposition,source.dispositionId,order);
    }
  });
  const productionsByDisposition = new Map();
  (current.productionDrafts || productionOrders || []).forEach((order, index) => {
    if (order.status !== 'cancelled' && !productionsByDisposition.has(order.dispositionId))
      productionsByDisposition.set(order.dispositionId, { order, index });
  });
  const preBySource = new Map(), executionByLine = new Map();
  for (const row of current.prePurchases || []) if (row.status === 'active' && !preBySource.has(row.sourceKey)) preBySource.set(row.sourceKey, row);
  for (const row of executions) if (!executionByLine.has(row.lineId)) executionByLine.set(row.lineId, row);
  const demandIndex = { linesById, stockByLine, dispositionsFor };
  return preparationMaterialLines(current.lines, type).map(line => {
    const action = type === 'parts' ? 'purchase' : line.sourceType === 'make' ? 'production' : 'outsource';
    const stock = stockByLine.get(line.id);
    const source = line.dispositionSourceKey || stock?.dispositionSourceKey;
    const dispositions = dispositionsFor(line, source).filter(item => Number(item.quantity) + Number(item.extraStockQuantity) > 0);
    const existing = dispositions.find(item => item.action === action);
    const matching = existing ? [...new Set(purchasesByDisposition.get(existing.id) || [])].filter(order =>
      !['cancelled', 'merged'].includes(order.status) && order.server?.lines?.some(item => (item.dispositionId === existing.id || order.server?.allocations?.some(source=>source.orderLineId===item.id&&source.dispositionId===existing.id)) && item.id === order.id)) : [];
    const purchase = matching.at(-1);
    const production = dispositions.map(item => productionsByDisposition.get(item.id)).filter(Boolean)
      .sort((a, b) => a.index - b.index)[0]?.order;
    const otherPurchase = action !== 'outsource' && dispositions.filter(item => item.id !== existing?.id)
      .flatMap(item => purchasesByDisposition.get(item.id) || []).filter(order => !['draft', 'returned', 'cancelled'].includes(order.status))
      .sort((a, b) => purchaseOrder.get(a) - purchaseOrder.get(b))[0];
    const prePurchase = preBySource.get(source);
    const purchaseCreated = Boolean((type === 'parts') && purchase);
    const locked = Boolean(action !== 'outsource' && prePurchase && (Number(prePurchase.orderedTaskQuantity)>0||Number(prePurchase.orderedExtraQuantity)>0) || purchaseCreated || action !== 'outsource' && purchase && !['draft', 'returned', 'cancelled'].includes(purchase.status)
      || production && (production.progressAuthority === 'local' || production.externalRevision || !['draft', 'cancelled'].includes(production.status)) || otherPurchase);
    const savedStockQuantity = type === 'parts' || action === 'outsource'
      ? stock?.reservedQuantity ?? dispositions.find(item => item.action === 'reserve')?.quantity ?? '0' : '0';
    const savedExtra = prePurchase && action==='outsource' ? existing?.extraStockQuantity || '0' : stock?.extraCommittedQuantity ?? existing?.extraStockQuantity ?? '0';
    return {
      id: line.id, itemId: line.itemId, taskProductId: current.taskProductId, splitKey: current.splitKey || '',
      sourceKey: line.sourceLevelPath, workshopProcess: line.workshopProcess || [], name: line.itemName,
      code: line.itemCode, unit: line.unit, model: line.model, sourceType: line.sourceType, action,
      freeQuantity: stock?.freeQuantity || '0', ownPlannedQuantity: stock?.ownPlannedQuantity || '0',
      savedStockQuantity, fixedStockQuantity: stock?.fixedStockQuantity || '0',
      committedQuantity: stock?.committedQuantity || '0', suggestedOutsourceQuantity: stock?.suggestedOutsourceQuantity,
      savedOutsourceExtraQuantity: savedExtra, outsourcingInputsMissing: line.outsourcingInputsMissing,
      quantity: action === 'production' ? productionDemand(line, current, quantity, demandIndex)
        : current.inventory?.demands?.[line.id] || stock?.quantity || String(Number(line.quantity) * quantity / Number(current.productQuantity)),
      usage: Number(line.quantity) / Number(current.productQuantity), available: stock?.warehouseAvailableQuantity || line.availableOwnQuantity,
      reserveQuantity: formatDecimal(action === 'outsource' ? savedExtra : existing?.extraStockQuantity, '0'),
      supplierProfileId: purchase?.server.supplierProfileId || '', unitPrice: moneyInputText(purchase?.price ?? '0'), requiredDate: prePurchase?.requiredDate || purchase?.due || '',
      selected: !purchaseCreated && (Boolean(existing) || dispositions.some(item => item.action === 'reserve') || type === 'production' && !locked),
      purchaserUserId: prePurchase?.purchaserUserId || (line.allowedPurchaserUserIds?.length === 1 ? line.allowedPurchaserUserIds[0] : ''),
      allowedPurchaserUserIds: line.allowedPurchaserUserIds || [], materialRuleVersion: line.materialRuleVersion || current.materialRuleVersion || '',
      prePurchase, locked, purchaseId: purchase?.id || '', purchaseIds: matching.map(order => order.id),
      plannedPurchaseQuantity: purchase?.server.lines?.find(item => item.dispositionId === existing?.id)?.quantity || '0',
      productionId: production?.id || '', savedProductionQuantity: existing?.quantity || '0',
      savedProductionReserveQuantity: existing?.extraStockQuantity || '0',
      execution: executionByLine.get(line.id),
    };
  });
}
