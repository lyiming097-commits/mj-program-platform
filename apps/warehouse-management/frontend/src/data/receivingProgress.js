import { quantityText, quantityUnits, sumQuantities } from "../utils/quantities.js";

export function productionLineProgress(state, task, line) {
  if (line.progress) {
    const progress = line.progress;
    return Object.fromEntries(["planned", "received", "pending", "registered", "remaining"].map(key => [
      key, quantityText(quantityUnits(progress[key] ?? (key === "planned" ? line.quantity : "0"))),
    ]));
  }
  const records = (state.inbound || []).filter(row => row.productionTaskId === task.id);
  const quantities = posted => records.filter(row => Boolean(row.stockPosted) === posted)
    .flatMap(row => row.items || []).filter(row => row.productionLineId === line.id).map(row => row.quantity || "0");
  const received = sumQuantities([line.historicalReceived || "0", ...quantities(true)]);
  const pending = sumQuantities(quantities(false));
  const remaining = quantityUnits(line.quantity) - quantityUnits(received) - quantityUnits(pending);
  return {planned: String(line.quantity), received, pending, registered: sumQuantities([...quantities(true), ...quantities(false)]), remaining: quantityText(remaining > 0n ? remaining : 0n)};
}

export function productionReceiptStatus(state, task) {
  const progress = (task.lines || []).map(line => productionLineProgress(state, task, line));
  if (progress.length && progress.every(row => quantityUnits(row.received) >= quantityUnits(row.planned))) return "已完成";
  if (progress.some(row => quantityUnits(row.pending) > 0n)) return "待完成入库";
  if (progress.some(row => quantityUnits(row.received) > 0n)) return "部分入库";
  return "待入库";
}
