import { canDemand, roleName } from "./constants.js";
import {
  ProcurementError,
  requireValue,
  nonnegative,
  taskFor,
  log,
} from "./command-helpers.js";
import { saveDemand, taskAction } from "./commands/demands.js";
import { splitBom } from "./commands/bom.js";
import {
  savePurchase,
  purchaseAction,
  syncPurchaseDocuments,
} from "./commands/purchases.js";
import { savePurchasePlan } from "./commands/purchase-plan.js";
import { dispatchPurchases } from './commands/warehouse-dispatch.js';
import { toggleTechnical } from './commands/technical.js';
import { completeOutsourcing } from './commands/outsourcing.js';
import { reviseContractQuantity } from './commands/quantity-revision.js';
import { saveUrge,completeUrge } from './commands/urges.js';
import { saveNodeRecord } from './commands/node-chat.js';
import { saveWorkshopNode } from './commands/workshop-production.js';
import { saveProductField } from './commands/product-details.js';
import { inventoryRows } from './stock-selectors.js';
import { configureProductLibrary } from './product-series.js';
import { saveInventoryCall,remindInventoryWarehouse,savePreparation } from './commands/preparation.js';
export { ProcurementError } from "./command-helpers.js";

/** Every business write is atomic, including validation and linked-document updates. */
export function executeCommand(current, kind, payload = {}) {
  const state = structuredClone(current);
  configureProductLibrary(state.modules?.procurement?.data?.appSettings?.productLibrary);
  requireValue(
    state.context.account !== "all",
    "全部账套汇总仅可查看，请先选择一个写入账套。",
  );
  let result;
  if (kind === "saveProductField") result=saveProductField(state,payload);
  else if (kind === "saveWorkshopNode") result=saveWorkshopNode(state,payload);
  else if (kind === "saveNodeRecord") result=saveNodeRecord(state,payload);
  else if (kind === "reviseContractQuantity") result=reviseContractQuantity(state,payload);
  else if (kind === "completeOutsourcing") result=completeOutsourcing(state,payload);
  else if (kind === "toggleTechnical") result=toggleTechnical(state,payload);
  else if (kind === "dispatchPurchases") result=dispatchPurchases(state,payload);
  else if (kind === "saveUrge") result=saveUrge(state,payload);
  else if (kind === "completeUrge") result=completeUrge(state,payload);
  else if (kind === "saveInventoryCall") result=saveInventoryCall(state,payload);
  else if (kind === "remindInventoryWarehouse") result=remindInventoryWarehouse(state,payload);
  else if (kind === "savePreparation") result=savePreparation(state,payload);
  else if (kind === "saveDemand") result = saveDemand(state, payload);
  else if (["review", "receive", "requestSourceChange"].includes(kind))
    result = taskAction(state, kind, payload);
  else if (kind === "splitBom") result = splitBom(state, payload);
  else if (kind === "saveAndGeneratePurchase") {
    const saved = savePurchase(state, payload);
    result = purchaseAction(state, "generatePurchase", { purchaseId: saved.purchaseId });
  }
  else if (kind === "savePurchasePlan") result = savePurchasePlan(state, payload);
  else if (kind === "savePurchase") result = savePurchase(state, payload);
  else if (
    [
      "generatePurchase",
      "linkPurchase",
      "submitPurchase",
      "approvePurchase",
      "orderPurchase",
      "followPurchase",
      "returnPurchase",
      "updateReturn",
    ].includes(kind)
  )
    result = purchaseAction(state, kind, payload);
  else if (kind === "stockSettings") {
    requireValue(
      ["admin", "supervisor", "purchaser"].includes(state.context.role),
      "当前角色不能配置库存参数。",
    );
    let item = state.inventory.find((i) => i.id === payload.id);
    if(!item){const computed=inventoryRows(state).find(row=>row.id===payload.id);if(computed){item={id:computed.id,code:computed.code,name:computed.name,category:computed.category,unit:computed.unit,stock:{mj:0,bn:0},occupied:0,safety:0,target:0,cycle:0,daily:0};state.inventory.push(item);}}
    requireValue(item, "未找到物品。");
    for (const key of ["safety", "target", "cycle", "daily"])
      requireValue(nonnegative(payload[key]), "请输入非负数。", key);
    requireValue(
      Number(payload.target) >= Number(payload.safety),
      "目标库存不能低于安全库存。",
      "target",
    );
    Object.assign(
      item,
      Object.fromEntries(
        ["safety", "target", "cycle", "daily"].map((key) => [
          key,
          Number(payload[key]),
        ]),
      ),
    );
    requireValue(!payload.supply || ['buy','make'].includes(payload.supply),'请选择默认供应方式。','supply');
    item.hasTarget = true;
    item.supply = payload.supply || item.supply || 'buy';
  } else if (kind === "cancelStock") {
    requireValue(
      canDemand(state.context.role),
      "当前角色不能撤销备库需求。",
    );
    const demand = state.stockDemands.find((d) => d.id === payload.id);
    requireValue(
      demand && demand.accountId === state.context.account,
      "未找到当前账套备库需求。",
    );
    const task = taskFor(state, demand.taskId);
    requireValue(
      !task.receivedAt && !task.cancelled,
      "已接收或已撤销的备库需求不能撤销。",
    );
    requireValue(payload.note?.trim(), "请填写撤销原因。", "note");
    demand.status = "已撤销";
    Object.assign(demand,{cancelReason:payload.note.trim(),cancelledAt:new Date().toISOString(),cancelledBy:roleName(state.context.role)});
    task.cancelled = true;
    log(task, state, `撤销备库需求：${payload.note}`);
  } else throw new ProcurementError("未知业务操作。");
  syncPurchaseDocuments(state);
  return { state, result: result || {} };
}
