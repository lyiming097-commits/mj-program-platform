import { REVIEW_LABELS, STAGES } from "./constants.js";
import { seriesHints } from "./product-series.js";

export function sourceSignature(task, version = 4) {
  if(task.server)return task.server.sourceSignature;
  const format = version === true ? 1 : version === false ? 4 : version;
  return JSON.stringify([
    task.name,
    task.customer,
    task.due,
    task.source,
    task.requester,
    task.department,
    task.demandType,
    task.note,
    ...(format>=4?[task.relatedOrderId||'']:[]),
    task.products.map((p) => [
      p.id,
      p.code,
      p.name,
      p.model,
      p.quantity,
      p.unit,
      p.price,
      p.due,
      p.custom,
      p.requirement,
      ...(format >= 2 ? format === 2
        ? [p.productSeries || p.series || "", p.seriesId || p.productSeriesId || "", p.libraryProductId || ""]
        : [seriesHints(p).explicit, seriesHints(p).seriesId, seriesHints(p).productId, p.specification || "", p.type || "", p.category || "", p.stockCategory || "", p.supply || ""] : []),
    ]),
  ]);
}
export function reviewStatus(task) {
  if (task.receivedAt) return "received";
  if (
    task.review?.status === "approved" &&
    task.review.signature === sourceSignature(task)
  )
    return "approved";
  return task.review?.status === "returned" ? "returned" : "pending";
}
export function taskStage(task) {
  if (!task.receivedAt)
    return reviewStatus(task) === "approved" ? "pending" : "review";
  return task.stage || "purchase";
}
export function taskStatus(task) {
  if (!task) return "未关联";
  if (task.cancelled) return "已撤销";
  if (task.server?.status === "partially_received") return "部分接收";
  if (!task.receivedAt) return REVIEW_LABELS[reviewStatus(task)];
  if(task.executionMode==='direct_purchase'&&task.stage!=='completed')return '执行中';
  return task.stage === "completed"
    ? "已完成"
    : `${STAGES.find(([id]) => id === taskStage(task))?.[1] || "备料"}中`;
}
export function scopedTasks(state) {
  return state.tasks.filter(
    (task) =>
      !task.cancelled &&
      (state.context.account === "all" ||
        task.accountId === state.context.account),
  );
}
