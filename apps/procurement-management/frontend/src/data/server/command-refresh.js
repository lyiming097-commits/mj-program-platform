import { projectTasks } from './tasks.js';
import { projectPurchases } from './purchases.js';
import { projectInventory } from './inventory.js';

const taskCommands = new Set([
  'saveNodeRecord', 'saveExecutionOperation', 'saveAssemblyCompletionInbound', 'saveAssemblyWage',
  'saveFlowExpense', 'archiveTask',
  'confirmExpenseRegistration', 'reopenExpenseRegistration', 'confirmNoExternalPurchase',
]);
const purchaseCommands = new Set([
  'savePurchaseOrder', 'savePurchaseContract', 'savePurchase', 'saveAndGeneratePurchase', 'generatePurchase', 'submitPurchase',
  'approvePurchase', 'orderPurchase', 'followPurchase', 'returnPurchase', 'updateReturn',
]);
const settlementCommands = new Set([
  'createPaymentRequest', 'transitionPaymentRequest', 'registerPayment', 'createInvoice',
  'allocateInvoice', 'reviewInvoice', 'createExpense', 'allocateExpense',
]);
const older = (row, current) => /^\d+$/.test(String(row?.version)) && /^\d+$/.test(String(current?.version))
  && BigInt(row.version) < BigInt(current.version);
const merge = (rows, updates) => {
  const result = new Map(rows.map(row => [row.id, row]));
  updates.forEach(row => { if (!older(row, result.get(row.id))) result.set(row.id, row); });
  return [...result.values()];
};

async function readTask(get, id) {
  const task = (await get(`tasks/${id}`)).item;
  if (!task || task.id !== id || !Array.isArray(task.products)) throw new Error('任务读取结果不完整，请刷新核对。');
  return task;
}

async function readAll(ids, read) {
  const unique = [...new Set(ids)], rows = new Array(unique.length);
  let index = 0;
  const worker = async () => {
    while (index < unique.length) {
      const current = index++;
      rows[current] = await read(unique[current]);
    }
  };
  await Promise.all(Array.from({ length: Math.min(4, unique.length) }, worker));
  return rows;
}

/** A write refreshes its records. Catalogs, settings and other tasks stay loaded. */
export async function loadCommandRefresh(get, state, kind, payload, result) {
  if (kind === 'saveDemand') {
    const ids = [...new Set(result.taskIds || [result.taskId])].filter(Boolean);
    if (!ids.length) return null;
    const tasks = await readAll(ids, id => readTask(get, id));
    return { tasks, executionChanged: true, sourcesChanged: true };
  }
  if (kind === 'stockSettings' && result.policy?.id) return { tasks: [], policies: [result.policy] };
  if (kind === 'dispatchPurchases') {
    if (!Array.isArray(result.purchaseOrderIds) || !result.purchaseOrderIds.length) throw new Error('下推结果不完整，请刷新核对。');
    // Publication changes the selected orders, not task progress or stock facts.
    // Read those orders so partial publication and warehouse acknowledgements
    // remain authoritative, without reloading the workbench or BOM previews.
    const purchases = await readAll(result.purchaseOrderIds, async id => {
      const order = (await get(`purchases/${id}`)).item;
      if (!order || order.id !== id || !Array.isArray(order.lines)) throw new Error('采购单读取结果不完整，请刷新核对。');
      return order;
    });
    return { tasks: [], purchases };
  }
  if(kind==='saveDirectPurchase'){
    const purchase=(await get(`purchases/${result.purchaseId}`)).item;
    return {tasks:[await readTask(get,payload.taskId)],purchases:[purchase],executionChanged:true};
  }
  if (taskCommands.has(kind)) return { tasks: [await readTask(get, payload.taskId)] };
  if (purchaseCommands.has(kind)) {
    const previous = state.purchases.find(row => row.id === payload.purchaseId)?.server || payload.server;
    const id = result.purchase?.id || previous?.id;
    if (!id) return null;
    const order = result.purchase || (await get(`purchases/${id}`)).item;
    if (!order || order.id !== id || !Array.isArray(order.lines)) throw new Error('采购单读取结果不完整，请刷新核对。');
    const ids = [...new Set([...(previous?.allocations || []), ...(order.allocations || [])].map(row => row.taskId).filter(Boolean))];
    const tasks = await readAll(ids, id => readTask(get, id));
    return { tasks, purchases: [order], executionChanged: true };
  }
  // Settlement lists have their own gateway; the active detail reloads after its
  // complete form (including allocations and attachments) has been submitted.
  if (settlementCommands.has(kind)) {
    const ids = payload.taskId ? [payload.taskId] : state.server.purchases
      .filter(order => order.id === payload.purchaseOrderId)
      .flatMap(order => order.allocations.map(row => row.taskId)).filter(Boolean);
    return { tasks: await readAll(ids, id => readTask(get, id)) };
  }
  if (['saveUrge', 'completeUrge'].includes(kind)) return { tasks: [], remindersChanged: true };
  return null;
}

export async function loadTaskRefresh(get, state, taskId, options = {}, list) {
  const [task,purchases,production]=await Promise.all([
    readTask(get,taskId),
    options.purchases?list('purchases',{taskId}):[],
    options.production?list('production-tasks',{taskId}):[],
  ]);
  return {tasks:[task],purchases,...(options.production?{production}:{}),executionChanged:true};
}

/** Apply to the latest state, preserving concurrent preview/catalog responses. */
export function applyCommandRefresh(state, data) {
  const tasks = data.tasks || [], purchases = data.purchases || [];
  const server = { ...state.server,
    tasks: merge(state.server.tasks, tasks),
    demands: merge(state.server.demands, tasks.flatMap(task => task.sources || [])),
    purchases: purchases.length ? merge(state.server.purchases, purchases) : state.server.purchases,
    policies: data.policies ? merge(state.server.policies, data.policies) : state.server.policies,
    production: data.production ? merge(state.server.production, data.production) : state.server.production,
  };
  if (data.remindersChanged) server.reminderRevision = (server.reminderRevision || 0) + 1;
  if (data.executionChanged) {
    server.taskRevisions = { ...server.taskRevisions };
    tasks.forEach(task => { server.taskRevisions[task.id] = (server.taskRevisions[task.id] || 0) + 1; });
  }
  if (data.sourcesChanged) {
    server.previewStates = { ...server.previewStates };
    server.previewErrors = { ...server.previewErrors };
    tasks.flatMap(task => task.products).forEach(product => {
      delete server.previewStates[product.id]; delete server.previewErrors[product.id];
    });
  }
  const ids = new Set(tasks.map(task => task.id));
  const projected = new Map(projectTasks({ ...server, tasks: server.tasks.filter(task => ids.has(task.id)) }).map(task => [task.id, task]));
  const documents = task => data.production ? server.production.filter(order => order.taskId === task.id).map(order => ({
    id: order.id, type: 'production', status: order.status,
    lines: order.lines.map(line => ({ ...line, code: line.itemCode, name: line.itemName,
      stored: line.qualifiedQuantity, completedQty: line.completedQuantity })),
  })) : task.documents;
  const nextTasks = state.tasks.map(task => projected.has(task.id) ? { ...projected.get(task.id), documents: documents(task) } : task);
  const existing = new Set(state.tasks.map(task => task.id));
  projected.forEach(task => { if (!existing.has(task.id)) nextTasks.push({...task,documents:documents(task)}); });
  return { ...state, server, tasks: nextTasks,
    stockDemands: data.sourcesChanged ? nextTasks.filter(task => task.sourceType === '备库需求')
      .map(task => ({ id: task.server.demand.id, taskId: task.id, accountId: task.accountId, status: task.server.demand.status })) : state.stockDemands,
    inventory: data.policies ? projectInventory(server, state.context.account) : state.inventory,
    purchases: purchases.length ? projectPurchases(server) : state.purchases };
}
