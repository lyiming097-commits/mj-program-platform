import { isDirectPurchase } from './direct-purchase.js';
import { executionNodes, ratioPercent } from './execution.js';
import { productReceived } from './intake.js';
import { reviewStatus } from './task-status.js';

// Task fulfilment and purchase-order processing are different flows. Keep
// persisted operation keys at this boundary; never turn assembly into BOM or
// shipment into archive merely to find a purchase-order node.
export const TASK_FLOW = [
  ['intake_approval', '接单审批'], ['pending', '任务接收'], ['purchase', '备料'],
  ['assembly', '装配'], ['quality', '检验'], ['warehouse', '入库'],
  ['shipping', '出库'], ['expense', '辅费登记'], ['invoice', '发票'],
  ['payment', '付款'], ['archive', '归档'],
];
export const taskFlowDefinitions=()=>TASK_FLOW;
const aliases = { direct_purchase: 'quality', contract: 'purchase', request: 'pending', review: 'intake_approval', bom: 'purchase', quote: 'purchase', order: 'purchase', placed: 'purchase', approval: 'purchase', arrival: 'quality', inspection: 'quality', purchase_invoice: 'invoice', purchase_payment: 'payment' };
export function taskFlowNodeId(value) { return aliases[value] || value; }
export function defaultTaskFlowNode(nodes = []) {
  const visible = TASK_FLOW.map(([id])=>nodes.find(node=>node.id===id)).filter(node => node && node.display !== false);
  return visible.find(node => !node.skipped && node.status !== 'skipped' && Number(node.percent || 0) < 100)?.id || visible.at(-1)?.id || 'summary';
}
const completedDate=value=>value?new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date(value)):'';

const operationNodes = { pending: ['request'], purchase: ['bom', 'contract', 'approval'], quality: ['inspection'], warehouse: ['warehouse'], invoice: ['invoice'], payment: ['payment'], expense: ['expense'], archive: ['archive'] };
export function taskFlowOperationNodes(detail, id) {
  return (operationNodes[id] || []).map(key => detail?.nodes?.find(node => node.id === key)).filter(Boolean);
}
export function taskFlowProducts(task, productId) { return (task.products || []).filter(product => !productId || product.id === productId); }
export function taskFlowProgress(nodes) {
  const applicable = nodes.filter(node => !node.skipped && node.status !== 'skipped' && node.status !== '已跳过');
  return Math.round(applicable.reduce((sum, node) => sum + Number(node.percent || 0), 0) / Math.max(1, applicable.length));
}

export function taskFlowNodes(state, task, detail, { showKitLabel = false, productId = '' } = {}) {
  const execution = executionNodes(state, task);
  const product=task.products?.find(row=>row.id===productId);
  const route=product?{executionMode:product.executionMode||task.executionMode}:task;
  return taskFlowDefinitions(route).map(([id, label]) => {
    let original = detail?.taskFlow?.nodes?.find(node => node.id === id) || execution.find(node => node.id === id) || {};
    const line=detail?.taskFlow?.products?.find(row=>row.id===productId);
    if(line?.nodePercents?.[id]!=null){
      const percent=Number(line.nodePercents[id]);
      const skipped=isDirectPurchase(route)&&['purchase','assembly'].includes(id)||id==='assembly'&&line.assemblyRequirement?.skipped;
      original={...original,percent,skipped,status:skipped?'skipped':percent>=100?'completed':percent>0?'processing':'pending'};
    }
    const percent = Number(original.percent || 0);
    const skipped = original.skipped || original.status === 'skipped' || isDirectPurchase(route)&&['purchase','assembly'].includes(id);
    const status = ({skipped:'已跳过',completed:'已完成',processing:'处理中',pending:'待处理',not_reached:'未到节点'})[original.status] || original.status || '待回传';
    const kitLabel = showKitLabel && id === 'purchase' && original.materialProgressPercent != null;
    const plannedKit = kitLabel && original.plannedKitPercent != null;
    return { ...original, id, label, percent, status, skipped, date:skipped?'':completedDate(original.date), informational: false, state: skipped ? 'skipped' : percent === 100 ? 'done' : percent > 0 || status === '处理中' ? 'current' : 'pending',
      axisStatusNote: plannedKit ? `备料进度 ${original.materialProgressPercent}%，计划齐套 ${percent}%${original.actualKitPercent != null ? `，实际齐套 ${original.actualKitPercent}%` : ''}` : kitLabel ? `备料进度 ${original.materialProgressPercent}%，产品齐套 ${percent}%` : '',
      axisStatusLabel: skipped ? id==='purchase'?'无需备料':'无需装配' : plannedKit ? `计划齐套 ${percent}%` : kitLabel ? `齐套 ${percent}%` : id==='intake_approval'?(percent===100?'审批通过':'待接单审批'):percent===100?`${label}完成 100%`:`${label} ${percent}%` };
  }).filter(node => node.display !== false && !(node.id === 'intake_approval' && task.receivedAt && !task.server?.reviews?.length && task.stage !== 'pool'));
}

export function taskPreparationRows(state, task, detail, productId) {
  return taskFlowProducts(task, productId).filter(product=>!isDirectPurchase(product)).flatMap(product => {
    const flowProduct = detail?.taskFlow?.products?.find(row => row.id === product.id) || {};
    const ratio = Number(flowProduct.preparationPercent || 0) / 100;
    const row = {
      id: product.id, product, received:productReceived(task,product), name: product.name, code: product.code, brand: product.brand || '未注明', unit: product.unit, quantity: product.quantity,
      custom: product.custom ? '定制' : '标准',
      drawing: flowProduct.drawing ? '已出图' : '未出图',
      bom: flowProduct.bom ? '已完成' : '未完成',
      materialProgressPercent: flowProduct.materialProgressPercent ?? null,
      kitPercent: flowProduct.preparationPercent ?? 0,
      plannedKitPercent: flowProduct.plannedKitPercent ?? flowProduct.preparationPercent ?? 0,
      assemblyRequirement: flowProduct.assemblyRequirement,
      purchaseFacts: flowProduct.purchaseFacts || {}, assemblyPercent: flowProduct.assemblyPercent || 0, actions: flowProduct.actions || {}, supply: flowProduct.supply || product.supply, remainingQuantity: flowProduct.remainingQuantity,
      status: !productReceived(task,product) ? '待接收' : ratio >= 1 ? '备料完成 100%' : ratio > 0 ? `备料 ${ratioPercent(ratio)}%` : '待备料回传',
    };
    const targets = flowProduct.executionTargets || [];
    return targets.length ? targets.map(item => ({
      ...row, ...item, id: `${product.id}:${item.key}`, product, splitKey: item.key,
      drawing: item.drawing ? '已出图' : '未出图', bom: item.bom ? '已完成' : '未完成',
      kitPercent: item.preparationPercent ?? 0,
      plannedKitPercent: item.plannedKitPercent ?? item.preparationPercent ?? 0,
      status: row.received ? `备料 ${item.preparationPercent || 0}%` : '待接收',
    })) : [row];
  });
}

export function taskWorkshopRows(task, productId) {
  return taskFlowProducts(task, productId).filter(product=>!isDirectPurchase(product)).flatMap(product => {
    const facts = task.server?.products?.find(row => row.id === product.id)?.workshopFacts;
    return (facts?.tasks || []).filter(row => row.assemblyLineId || row.workshopCode === 'assembly').map(row => ({
      ...row, product: product.name, workshop: row.workshopCode === 'assembly' ? '装配车间' : row.workshopCode,
      statusLabel: ({ pending: '待生产', queued: '待生产', running: '生产中', completed: '已完工', done: '已完工', handed_off: '已交接', paused: '已暂停', cancelled: '已取消' })[row.status] || row.status,
    }));
  });
}
