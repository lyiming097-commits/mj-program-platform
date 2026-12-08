import { productionStatus } from './production-preparation.js';
import { activeProductionDispatch, productionDispatchRows, productionDispatchErrors } from './production-dispatch.js';

// Join saved orders to their exact BOM execution, never by material code alone.
export function taskProductionOrders(task, detail, productId) {
  const orders = new Map((detail.productionOrders || [])
    .filter(order => order.status !== 'cancelled').map(order => [order.id, order]));
  const products = new Map((task.products || []).map(product => [product.id, product]));
  const seen = new Set(), rows = [];
  for (const fact of detail.taskFlow?.materialExecutions || []) {
    const execution = fact.productionCompletedQuantity == null ? fact
      : { ...fact, completedQuantity: fact.productionCompletedQuantity };
    if (productId && execution.taskProductId !== productId) continue;
    const linked = (execution.productionOrderIds || []).map(id => orders.get(id)).filter(Boolean);
    if (!linked.length) continue;
    const externalDemand = linked.some(order => Boolean(order.progressSnapshot?.demandDeliveryId));
    const dispatches = productionDispatchRows(execution).filter(activeProductionDispatch);
    const claimed = new Set(dispatches.map(row => row.productionLineId));
    const pendingSource = order => {
      const sources = execution.productionSources?.filter(source => source.productionOrderId === order.id);
      const ids = sources?.length ? sources.map(source => source.productionLineId)
        : linked.length === 1 ? execution.productionLineIds || [] : [];
      return !ids.length || ids.some(id => !claimed.has(id));
    };
    const unissued = linked.filter(order => order.status === 'draft' && order.progressAuthority !== 'local'
      && pendingSource(order)
      && !order.externalRevision && !order.progressSnapshot?.demandDeliveryId && !execution.workshops?.some(row => row.productionOrderId === order.id));
    const actualWorkshops = (execution.workshops || [])
      .filter(row => row.status !== 'cancelled' && ['sheet', 'wood'].includes(row.workshopCode))
      .map(row => row.workshopCode);
    const key = JSON.stringify([linked.map(order => order.id), execution.productionLineIds || [execution.lineId]]);
    if (seen.has(key)) continue;
    seen.add(key);
    const part = {
      id: execution.lineId, taskProductId: execution.taskProductId, splitKey: execution.splitKey || '',
      sourceKey: execution.sourceKey, itemId: execution.itemId, code: execution.itemCode || '',
      name: execution.itemName || '未填写物料名称', unit: execution.unit || '', sourceType: 'make',
      quantity: execution.productionQuantity || '0', reserveQuantity: '0', execution,
    };
    rows.push({
      id: key, externalDemand, number: linked.map(order => order.number).join('、'), part,
      productName: products.get(execution.taskProductId)?.name || '',
      status: !dispatches.length && !execution.workshops?.length && execution.statuses?.includes('issued')
        ? '已下发' : productionStatus(part, execution),
      dispatchErrors: productionDispatchErrors(execution),
      workshops: [...new Set([...(execution.workshops || []).filter(row => row.status !== 'cancelled').map(row => row.workshopName),
        ...dispatches.map(row => row.workshopName)].filter(Boolean))].join('、'),
      sheetWorkshops: [...new Set([...actualWorkshops, ...dispatches.map(row => row.workshopCode).filter(code => ['sheet', 'wood'].includes(code)), ...(unissued.length ? ['sheet', 'wood'] : [])])],
      quantityKnown: execution.productionQuantity != null,
      canView: Boolean(part.code && part.taskProductId
        && (execution.productionLineIds?.length || execution.workshops?.length)),
      pendingIssues: unissued.map(order => ({ ...part, productionId: order.id, productionNumber: order.number })),
      hasIssuedProduction: dispatches.length > 0 || linked.some(order => order.status !== 'draft'),
    });
  }
  return rows;
}
