import { canPurchase, roleName } from '../constants.js';
import { taskFor, requireValue, log } from '../command-helpers.js';
import { executionTargets } from '../execution.js';
import { preparationPartRows, preparationActionRule } from '../preparation.js';
import { registerWorkshopProgress } from '../workshop-production.js';

export function saveWorkshopNode(state, payload) {
  const task = taskFor(state, payload.taskId);
  requireValue((canPurchase(state.context.role)) && task.receivedAt && task.stage !== 'completed', '当前任务不能登记车间生产。');
  const product = task.products.find(product => product.id === payload.productId);
  requireValue(product, '产品明细已变化，请重新打开。');
  const source = executionTargets(state, task, product).find(target => target.id === (payload.splitId || ''));
  requireValue(source && preparationActionRule(product, source, '车间生产').canOpen, '当前产品不能登记车间生产。');
  const parts = preparationPartRows(state, task, product, source, '车间生产');
  const part = parts.find(part => part.code === payload.code), flow = part?.workshopProgress?.[payload.workshopId];
  requireValue(flow && !part.outsourced, '未找到配置的车间生产工艺。');
  requireValue(JSON.stringify(flow) === payload.expectedFlow, '生产进度已变化，请重新打开后登记。');
  const next = registerWorkshopProgress(flow, part.executionQty, payload.workshopId, Number(payload.nodeIndex), { ...payload, time: new Date().toISOString(), by: roleName(state.context.role) });
  part.workshopProgress[payload.workshopId] = next;
  const flows = Object.values(part.workshopProgress);
  part.completedQty = Math.min(...flows.map(flow => Number(flow.completedQty || 0)));
  part.productionDone = flows.every(flow => flow.done);
  part.remainingQty = Math.max(0, part.executionQty - part.completedQty);
  Object.assign(part, { demandQty: part.executionQty, demandUnit: part.unit, selected: true });
  product.execution ||= { targets: executionTargets(state, task, product) };
  const target = product.execution.targets.find(target => target.id === (payload.splitId || ''));
  let detail = target.actions.find(action => action.stepId === 'purchase' && action.action === '车间生产');
  if (!detail) { detail = { stepId: 'purchase', action: '车间生产', owner: roleName(state.context.role) }; target.actions.push(detail); }
  Object.assign(detail, { selectedParts: parts, savedAt: new Date().toISOString(), done: parts.every(part => part.productionDone || part.handoffDone || part.stockCovered) });
  log(task, state, `${product.name} · ${part.name} · ${next.records.at(-1).nodeName}：${next.records.at(-1).conclusion}，本次 ${next.records.at(-1).quantity} ${part.unit}。`, { stepId: 'purchase', type: 'workshop-node' });
  return { taskId: task.id };
}
