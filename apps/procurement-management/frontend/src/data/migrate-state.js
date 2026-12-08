import { contractDefaults } from "../domain/contracts.js";
import { sourceSignature } from "../domain/selectors.js";
import { resolveProductSeries } from "../domain/product-series.js";

import { prototypeTasks, prototypeBoms, prototypeUrges } from "./prototype-data.js";

import { sourcingTasks,sourcingBoms,materialInventory } from './sourcing-data.js';

export function migrateState(source) {
  const state = structuredClone(source);
  const previousVersion = state.version;
  const legacy = previousVersion < 3;
  if (previousVersion < 5) {
    const originals = prototypeTasks();
    for (const original of originals) {
      const task = state.tasks.find(t => t.id === original.id);
      if (!task) { state.tasks.push(original); continue; }
      // Enrich only absent source/feedback fields; never reset user edits or approvals.
      for (const key of ['prototypeStage','prototypeRevision','closeout','executionSchedule','nodeDeadlines','nodeDates']) task[key] ??= structuredClone(original[key]);
      for (const product of task.products) {
        const sourceProduct = original.products.find(p => p.id === product.id);
        if (!sourceProduct) continue;
        for (const key of ['execution','progressSnapshot','bom','ownProduct']) product[key] ??= structuredClone(sourceProduct[key]);
      }
    }
    for (const [key,lines] of Object.entries(prototypeBoms(originals))) state.boms[key] ??= lines;
  }
  for (const original of sourcingTasks()) {
    const existing=state.tasks.find(task=>task.id===original.id);
    if(!existing){state.tasks.push(original);continue;}
    if(existing.sourcingOnly){
      if(existing.technicalReview==null&&original.technicalReview)existing.technicalReview=structuredClone(original.technicalReview);
      if(!existing.productionFeedback?.length&&original.productionFeedback.length)existing.productionFeedback=structuredClone(original.productionFeedback);
      const seen=new Set(existing.activity.map(r=>`${r.time}|${r.by}|${r.text}`));
      for(const record of original.activity)if(!seen.has(`${record.time}|${record.by}|${record.text}`))existing.activity.push(record);
    }
  }
  state.materialInventory ??= structuredClone(materialInventory);
  for (const [code,lines] of Object.entries(sourcingBoms())) state.boms[code] ??= lines;
  const originalProducts=new Map(prototypeTasks().flatMap(task=>task.products.map(product=>[task.id+'|'+product.id,product])));
  for (const task of state.tasks) {
    for(const product of task.products){const original=originalProducts.get(task.id+'|'+product.id);if(original){product.customDetails??=structuredClone(original.customDetails||{});product.purchaseIdentity??=structuredClone(original.purchaseIdentity||{});if(product.execution)product.execution.shipments??=structuredClone(original.execution?.shipments||[]);}}
    // Remove only the prototype's explanatory seed record, keeping business history.
    task.activity = task.activity.filter((entry) => !(entry.by === "系统演示" && entry.text === "用于演示同一收款单位存在多条未收完款订单。"));
    task.sourceChanges ||= [];
    task.reviewHistory ||= [];
    task.workflow ||= { activeNodes: [], archiveReady: task.stage === 'completed' };
    task.workflow.activeNodes ||= [];
    if (task.stage === 'completed' && task.workflow.archiveReady == null) task.workflow.archiveReady = true;
    // Preserve the validity of old approvals only if their old signature was valid.
    const approved = task.review?.status === "approved" && task.review.signature === sourceSignature(task, previousVersion);
    if (legacy && approved && !task.review.assignments?.length) {
      task.review.assignments = task.products.map((p) => ({productId:p.id,purchaser:p.purchaser||resolveProductSeries(p).owner,series:resolveProductSeries(p).series}));
    }
    if (previousVersion < 4 && approved) task.review.signature = sourceSignature(task);
    for (const d of task.documents) d.status ||= "草稿待确认";
  }
  state.purchases = state.purchases.map((p) => {
    const next = contractDefaults({ ...p, number:p.number||p.id });
    next.history ||= [];
    next.returns ||= [];
    next.attachments ||= [];
    // An old inspection string is a feedback snapshot, not permission to return all arrivals.
    if (next.abnormalQty == null) next.abnormalQty = /异常|损坏|不合格/.test(p.inspection||"") ? Math.min(Number((p.inspection||"").match(/\d+(?:\.\d+)?/)?.[0]||0),p.received||0) : 0;
    return next;
  });
  state.stockDemands = (state.stockDemands || []).map((d) => ({
    ...d,
    source: d.source || (state.tasks.find((task) => task.id === d.taskId)?.relatedOrderId ? "task-extra" : "manual"),
  }));
  for(const task of state.tasks)task.urges ??= prototypeUrges().filter(ticket=>ticket.orderId===task.id);
  state.context.procurementRole ??= 'manager';
  state.modules ??= {};
  state.modules.procurement ??= {data:null,storage:{},ui:{}};
  state.modules.workshop ??= {data:null,storage:{},ui:{}};
  state.version = 6;
  return state;
}
