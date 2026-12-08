import { configuredWorkshops } from './outsourcing.js';
import { requireValue } from './command-helpers.js';

export const workshopNames = { sheet: '钣金车间', wood: '木工车间' };
export const workshopSteps = type => type === 'sheet' ? ['下料','折弯','五金','焊接','抛光','喷塑','完成'] : type === 'wood' ? ['木作','完成'] : ['完成'];

/** Normalize the original legacy completion markers without creating execution records. */
export function workshopProgressFor(item, part, detail, product, demand) {
  const progress = {};
  for (const type of configuredWorkshops(item)) {
    const saved = type === 'sheet' && part.workshopProgress?.spray
      ? { ...(part.workshopProgress.sheet || {}), completedQty: Math.max(Number(part.workshopProgress.sheet?.completedQty || 0), Number(part.workshopProgress.spray.completedQty || 0)), done: Boolean(part.workshopProgress.sheet?.done && part.workshopProgress.spray.done), records: [...(part.workshopProgress.sheet?.records || []), ...(part.workshopProgress.spray.records || [])] }
      : part.workshopProgress?.[type] || {};
    const sourceDone = Boolean(part.productionDone || part.done || part.handoffDone || part.handoffAt || detail.done || Number(product.stepIndex || 0) > 2);
    const completedQty = Math.max(Number(saved.completedQty || 0), Number(part.completedQty || 0), sourceDone ? demand : 0);
    const done = sourceDone || Boolean(saved.done) || (demand > 0 && completedQty >= demand && completedQty < demand * 1.05);
    progress[type] = { ...structuredClone(saved), activeIndex: done ? workshopSteps(type).length - 1 : Number(saved.activeIndex || 0), done, completedQty, inspection: saved.inspection || '', note: saved.note || '', records: structuredClone(saved.records || []) };
  }
  return progress;
}
export function workshopNodeState(flow, demand, type, index) {
  const steps = workshopSteps(type);
  const completed = at => {
    const records = (flow.records || []).filter(record => Number(record.nodeIndex) === at).reduce((sum, record) => sum + Number(record.quantity || 0), 0);
    return flow.done || at === steps.length - 1 ? Math.max(records, Number(flow.completedQty || 0)) : records;
  };
  const completedQty = completed(index), capacity = index <= 0 ? demand : Math.min(demand, completed(index - 1));
  return { completedQty, capacity, remaining: Math.max(0, capacity - completedQty), orderRemaining: Math.max(0, demand - completedQty), percent: demand ? Math.min(100, Math.round(completedQty / demand * 100)) : completedQty > 0 ? 100 : 0, final: index === steps.length - 1 };
}
export function registerWorkshopProgress(flow, demand, type, index, payload) {
  const steps = workshopSteps(type);
  requireValue(Number.isInteger(index) && index >= 0 && index < steps.length, '生产节点不存在。');
  const node = workshopNodeState(flow, demand, type, index);
  const value = String(payload.quantity ?? '').trim() === '' ? node.remaining : Number(payload.quantity);
  requireValue(Number.isSafeInteger(value) && value > 0, '实际完成数量必须是大于 0 的整数。', 'quantity');
  requireValue(value <= node.remaining, `本次完成数量不能超过当前可交付剩余数 ${node.remaining}。${index > 0 ? '该数量受前道工序已完成数量限制。' : ''}`, 'quantity');
  const total = node.completedQty + value;
  requireValue(!node.final || !demand || total < demand * 1.05, '累计完成数量不能达到或超过订单数量的 105%。', 'quantity');
  const next = structuredClone(flow), ratio = demand ? total / demand : 0;
  if (node.final) Object.assign(next, { completedQty: total, note: String(payload.note || '').trim(), done: demand > 0 ? total >= demand : total > 0, activeIndex: index });
  else Object.assign(next, { done: false, activeIndex: node.capacity > 0 && total >= node.capacity ? Math.min(steps.length - 1, Math.max(Number(flow.activeIndex || 0), index + 1)) : index });
  next.records ||= [];
  next.records.push({ time: payload.time, by: payload.by, nodeIndex: index, nodeName: steps[index], quantity: value, ...(node.final ? { completedQty: total } : {}), ratio, conclusion: node.final && next.done ? '生产完成' : !node.final && total >= demand ? '节点完成' : `部分交付 ${Math.round(ratio * 100)}%`, note: String(payload.note || '').trim() });
  return next;
}
