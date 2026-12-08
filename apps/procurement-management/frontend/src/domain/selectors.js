import { productReceived } from './intake.js';
import { isDirectPurchase } from './direct-purchase.js';
import { purchasePlanFacts } from './purchase-plan.js';
import { serverMaterialRows } from '../data/server/inventory.js';
import {
  PURCHASE_LABELS,
  REVIEW_LABELS,
  WORKFLOW_TABS,
  EXECUTION_NODES,
  round,
  today,
} from "./constants.js";
import { reviewStatus, scopedTasks, taskStage, taskStatus } from "./task-status.js";
export { sourceSignature, reviewStatus, taskStage, taskStatus, scopedTasks } from "./task-status.js";
export { inventoryRows, stockDemandRows, stockDemandProgress } from "./stock-selectors.js";
import { PROCUREMENT_NODES, productNodeRatio, productNodeState, executionProgress, productVisibility, productPurchases, executionNodes } from './execution.js';
export { executionNodes } from './execution.js';
import { contractAmount, returnAvailable, purchaseFulfillment } from "./contracts.js";

export function materialRows(state, taskId = "") {
  if(state.server)return serverMaterialRows(state,taskId);
  return scopedTasks(state)
    .filter(t=>!isDirectPurchase(t))
    .filter((t) => taskId ? t.id === taskId : t.sourcingOnly || !t.prototypeRevision)
    .flatMap((task) =>
      task.products.filter(product=>!isDirectPurchase(product)).flatMap((product) => {
        // Without a BOM, the prototype uses a direct product line marked for confirmation.
        const catalog = product.bom?.length ? product.bom : state.boms[product.code]?.length
          ? state.boms[product.code]
          : [
              {
                code: product.code,
                name: product.name,
                model: product.model,
                unit: product.unit || "件",
                baseQty: 1,
                attribute: product.supply === 'make' || product.category === "自制" ? "内产" : "外采",
                bomPending: true,
              },
            ];
        return catalog.map((line, index) => {
          const stock = state.inventory.find(
            (i) => i.code === line.code && i.unit === line.unit,
          );
          const profile = state.materialInventory?.[line.code] || line.stockProfile || {};
          const stockA = stock?.stock.mj ?? profile.stockA ?? profile.mj ?? 0,
            stockB = stock?.stock.bn ?? profile.stockB ?? profile.bn ?? 0;
          const occupied = stock?.occupied ?? profile.occupied ?? 0,
            pending = stock?.pending ?? profile.pendingInspection ?? profile.pending ?? 0;
          const currentStock = task.accountId === 'bn' ? stockB : stockA;
          const localAvailable = Math.max(
            0,
            round(currentStock - occupied - pending),
          );
          const mergedAvailable = Math.max(
            0,
            round(stockA + stockB - occupied - pending),
          );
          const available = mergedAvailable;
          const demand = round(product.quantity * line.baseQty);
          const shortage = Math.max(0, round(demand - available));
          const suggested = !line.code
            ? "异常待确认"
            : localAvailable >= demand
              ? "库存占用"
              : mergedAvailable >= demand
                ? "跨帐套调拨"
                : line.attribute === "内产"
                  ? "下发生产任务单"
                  : line.attribute === "委外"
                    ? "制作委外合同"
                    : "制作采购合同";
          const key = `${task.id}|${product.id}|${line.code}|${index}`;
          return {
            ...line,
            id: key,
            task,
            product,
            demand,
            stockA,
            stockB,
            occupied,
            pending,
            available,
            localAvailable,
            mergedAvailable,
            shortage,
            suggested,
            handling: task.splitActions?.[key] || suggested,
          };
        });
      }),
    );
}
export function kitSummary(state, task) {
  if(isDirectPurchase(task))return {rows:0,shortage:0,rate:0,label:'辅料直接采购'};
  const rows = materialRows(state, task.id),
    missingBom = state.server?task.products.filter(p=>!isDirectPurchase(p)).some(p=>!state.server.previews[p.id]||state.server.previews[p.id].missingBom):task.products.filter(p=>!isDirectPurchase(p)).some((p) => !p.bom?.length && !state.boms[p.code]?.length);
  const shortage = rows.filter((r) => r.shortage > 0).length;
  return {
    rows: rows.length,
    shortage,
    rate: rows.length
      ? Math.round((rows.filter((r) => !r.shortage).length / rows.length) * 100)
      : 0,
    label: !task.products.length ? '需求明细待确认' : missingBom
      ? "BOM待确认"
      : shortage
        ? `缺料 ${shortage} 项`
        : "已齐套",
  };
}
export function progressRows(state) {
 return scopedTasks(state).filter(task=>!task.sourcingOnly).flatMap(task=>task.products.map(product=>{
  const sample=product.progressSnapshot||{};
  const nodes=executionNodes(state,task,product);
  const visibility=productVisibility(state,task,product);
  const due=product.due||task.due||'',done=task.stage==='completed'||productNodeRatio(state,task,product,'shipping')>=1;
  const remaining=due?Math.ceil((Date.parse(due)-Date.parse(today()))/86400000):999;
  const pending=!productReceived(task,product),review=task.server?.status==='partially_received'?'approved':reviewStatus(task);
  const started=['purchase','assembly'].some(id=>productNodeRatio(state,task,product,id)>0||product.execution?.targets?.some(t=>t.actions?.some(d=>d.stepId===id&&(d.savedAt||d.done||d.actionRecords?.length))));
  const row={...sample,...product,id:`${task.id}|${product.id}`,taskId:task.id,productId:product.id,
   orderDate:task.source?.date||task.date||'',customer:task.source?.customer||task.customer,business:task.source?.maker||task.requester||'',sales:task.source?.sales||task.sales||'',docNo:task.source?.number||task.id,
   product:product.name,quantity:product.quantity,due,buyer:task.review?.assignments?.find(a=>a.productId===product.id)?.purchaser||product.purchaser||product.procurementAssignment?.purchaser||'未分配',
   production:pending?review==='returned'?(task.review?.returnOrigin==='procurement'?'待订单修改':'已退回修改'):review==='approved'?'待接收':'待接单审批':productNodeRatio(state,task,product,'assembly')>=1||done?'已完成':started?'进行中':'未开始',
   expectedDelivery:product.expectedDelivery||task.procurementTracking?.plan?.expected||'',warning:done?'正常':due&&due<today()?'已逾期':remaining<=3?'临近交期':'正常',forecast:done?'正常交付':due&&due<today()?'已延期':remaining<=3?'存在风险':'正常交付',
   custom:product.custom?'是':'否',category:product.category||'',parent:task.id,shipping:/签收/.test(visibility.shipping)?'已签收':/部分/.test(visibility.shipping)?'部分发货':/已发货/.test(visibility.shipping)?'已发货':'未发货',
   assemblyProgress:pending?'未开始':productNodeRatio(state,task,product,'assembly')>=1?'已完成':productNodeState(state,task,product,'assembly')==='current'?'进行中':'未开始',
   ...visibility,taskActivity:task.activity||[],nodes};
  // All other screenshot fields remain empty unless provided by actual source/workshop records.
  row.shipping=/签收/.test(visibility.shipping)?'已签收':/部分/.test(visibility.shipping)?'部分发货':/已发货/.test(visibility.shipping)?'已发货':'未发货';
  if(task.server?.prototypeView){
   const production=row.production,assemblyProgress=row.assemblyProgress;
   Object.assign(row,sample);
   if(task.server.receiptSummary&&!productReceived(task,product)){row.production=production;row.assemblyProgress=assemblyProgress;}
  }
  return row;
 }));
}
export function productProgressPercent(task,product,state={purchases:[],boms:{}}){return executionProgress(state,task,product);}
export function taskProgressPercent(task,state={purchases:[],boms:{}}){return executionProgress(state,task);}
export function executionAxis(nodes=[]){return nodes.map(n=>`${n.label} · ${n.status}`).join(' → ');}

export function progressRecord(state, taskId, productId) {
  return progressRows(state).find(
    (row) => row.taskId === taskId && (!productId || row.productId === productId),
  ) || null;
}
export function purchaseRows(state) {
  return state.purchases
    .filter(
      (p) =>
        state.context.account === "all" ||
        p.accountId === state.context.account,
    )
    .map((p) => ({
      ...p,
      ...purchasePlanFacts(p),
      amount: contractAmount(p.quantity, p.price),
      returnAvailable: returnAvailable(p),
      statusLabel: PURCHASE_LABELS[p.status],
      category: p.category || state.inventory.find((i) => i.code === p.code)?.category || "物料",
      task: state.tasks.find((t) => t.id === p.taskId),
    }));
}
