import { round } from './constants.js';

export function purchaseLinks(purchase) {
  return purchase.allocations?.length
    ? purchase.allocations.map(a => ({taskId:a.taskId, quantity:Number(a.quantity)}))
    : purchase.taskId ? [{taskId:purchase.taskId, quantity:Number(purchase.quantity)}] : [];
}

export function purchaseShare(purchase, taskId) {
  const allocation = purchaseLinks(purchase).find(a => a.taskId === taskId);
  if (!allocation || !purchase.quantity) return null;
  const quantity = Math.min(allocation.quantity, Number(purchase.quantity));
  const ratio = quantity / purchase.quantity;
  return {
    quantity,
    stored: round(Math.min(quantity, Number(purchase.stored || 0) * ratio)),
    received: round(Math.min(quantity, Number(purchase.received || 0) * ratio)),
  };
}
