import { projectInventory } from './inventory.js';
import { applyCommandRefresh } from './command-refresh.js';

export function preparationPurchaseReference(result, runLineId) {
  return result?.executionRefs?.find(row => row.type === 'purchase'
    && (!runLineId || row.runLineId === runLineId)) || null;
}

export function olderVersion(incoming, current) {
  return /^\d+$/.test(incoming) && /^\d+$/.test(current) && BigInt(incoming) < BigInt(current);
}

export function mergePreparationDetail(current, patch) {
  if (!current?.taskFlow || current.task.id !== patch.task.id) return current;
  const previous = current.taskFlow;
  const next = patch.taskFlow;
  if (olderVersion(next.taskVersion, previous.taskVersion)) return current;
  const {productId, splitKey} = patch;
  const replaces = row => row.taskProductId === productId && (row.splitKey || '') === splitKey;
  return {...current, task:{...current.task,...patch.task}, taskFlow:{
    ...previous,
    taskVersion:next.taskVersion,
    nodes:next.nodes,
    products:previous.products.map(product => {
      if (product.id !== productId) return product;
      const updated = next.products[0];
      const targets = new Map(updated.executionTargets.map(row => [row.key,row]));
      return {...product, ...updated, executionTargets:product.executionTargets.map(row => targets.get(row.key) || row)};
    }),
    preparations:[...previous.preparations.filter(row => !replaces(row)),...next.preparations],
    materialExecutions:[...previous.materialExecutions.filter(row => !replaces(row)),...next.materialExecutions],
    warehouseReservations:[...(previous.warehouseReservations || []).filter(row =>
      row.productId !== productId || (row.splitKey || '') !== splitKey),...next.warehouseReservations],
    reservationCommands:next.reservationCommands,
  }};
}

/** Read the order needed by the next screen before refreshing its parent data. */
export async function loadPreparationPurchase(get, result, runLineId) {
  const reference = preparationPurchaseReference(result, runLineId);
  if (!reference) return null;
  const order = (await get(`purchases/${reference.id}`)).item;
  if (!order || order.id !== reference.id || !Array.isArray(order.lines)
    || reference.lineId && !order.lines.some(line => line.id === reference.lineId)) {
    throw new Error('采购单读取结果不完整，请刷新核对。');
  }
  return order;
}

async function readReferences(get, references, knownPurchases) {
  const pending = [...new Map(references.map(row => [`${row.type}:${row.id}`, row])).values()];
  const known = new Map(knownPurchases.map(order => [order.id, order]));
  const purchases = [], production = [];
  const worker = async () => {
    while (pending.length) {
      const ref = pending.shift();
      const path = ref.type === 'purchase' ? 'purchases' : 'production-tasks';
      const item = ref.type === 'purchase' && known.has(ref.id)
        ? known.get(ref.id) : (await get(`${path}/${ref.id}`)).item;
      if (!item || item.id !== ref.id) throw new Error('关联单据读取结果不完整，请刷新核对。');
      (ref.type === 'purchase' ? purchases : production).push(item);
    }
  };
  await Promise.all(Array.from({ length: Math.min(4, pending.length) }, worker));
  return { purchases, production };
}

/** Refresh only the written task and its documents; never reload the workbench. */
export async function loadPreparationRefresh(get, list, state, payload, result, knownPurchases = []) {
  const references = (result.executionRefs || []).filter(row => ['purchase', 'production'].includes(row.type));
  // Previously linked orders may now be cancelled and omitted from executionRefs.
  for (const order of state.server.purchases) {
    if (order.allocations.some(row => row.taskId === payload.taskId)) references.push({ type: 'purchase', id: order.id });
  }
  const taskRead = get(`tasks/${payload.taskId}`).then(response => {
    const task = response?.item;
    if (!task || task.id !== payload.taskId || !Array.isArray(task.products)) throw new Error('任务读取结果不完整，请刷新核对。');
    if (typeof task.ledgerId !== 'string' || !task.ledgerId.trim() || task.ledgerId.trim() === 'all') {
      throw new Error('任务账套信息不完整，请刷新核对');
    }
    return task;
  });
  const [task, documents, run, policies, stock] = await Promise.all([
    taskRead,
    readReferences(get, references, knownPurchases),
    payload.runId ? get(`bom-runs/${payload.runId}`).then(response => response.item) : null,
    // Viewing all ledgers does not change the saved task's company ownership.
    taskRead.then(task => list(`inventory/policies?ledgerId=${encodeURIComponent(task.ledgerId)}`)),
    get('inventory/warehouse-summary', {page:1,pageSize:20}).then(stock => {
      if (!Array.isArray(stock.items)) throw new Error('仓储库存响应不完整，请刷新核对。');
      return stock;
    }).catch(error => ({ error: error.message || '仓储库存刷新失败，请刷新重试。' })),
  ]);
  return { task, documents, run, policies, stock };
}

/** Apply to the latest state so concurrent catalog/preview reads are retained. */
export function applyPreparationRefresh(state, { task, documents, run, policies, stock }) {
  // The user may already have edited or submitted the newly opened contract.
  const next = applyCommandRefresh(state, { tasks: [task], ...documents });
  const currentRun = next.server.previews[run?.taskProductId];
  if (run && currentRun && (Number(currentRun.runNo) > Number(run.runNo)
    || currentRun.id === run.id && Number(currentRun.version) > Number(run.version))) run = null;
  const server = { ...next.server,
    policies: [...state.server.policies.filter(row => row.ledgerId !== task.ledgerId), ...policies],
    warehouseSummaryError: stock.error || '',
    ...(stock.items ? { warehouseCompanies: stock.companies || [], warehouseSummaryAsOf: stock.asOf } : {}),
    previews: run ? { ...state.server.previews, [run.taskProductId]: run } : state.server.previews,
    previewStates: run ? { ...state.server.previewStates, [run.taskProductId]: 'ready' } : state.server.previewStates,
    previewErrors: { ...state.server.previewErrors },
  };
  if (run) delete server.previewErrors[run.taskProductId];
  return { ...next, server, inventory: projectInventory(server, state.context.account) };
}
