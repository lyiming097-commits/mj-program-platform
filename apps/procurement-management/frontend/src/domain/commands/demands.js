import { moneyText } from '../money.js';
import {
  BUYERS,
  canDemand,
  canPurchase,
  canReview,
  today,
  roleName,
} from "../constants.js";
import { reviewStatus, sourceSignature } from "../selectors.js";
import { resolveProductSeries } from "../product-series.js";
import { stockDemandRows } from '../stock-selectors.js';
import {
  requireValue,
  validDate,
  receipt,
  log,
  taskFor,
  validateProducts,
} from "../command-helpers.js";

import { businessSettings,demandTargetDate } from '../business-settings.js';

export function saveDemand(state, payload) {
  const settings=businessSettings(state);
  requireValue(
    canDemand(state.context.role),
    "当前角色不能新增或修改需求。",
  );
  requireValue(payload.name?.trim(), "请填写需求名称。", "name");
  requireValue(payload.requester?.trim(), "请填写归属/申请人。", "requester");
  requireValue(validDate(payload.due), "请选择要求交期。", "due");
  const remarkOnly = payload.kind === 'purchase' && payload.detailMode === 'remark';
  if (remarkOnly) requireValue(payload.detailRemark?.trim(), '请填写采购明细备注。', 'detailRemark');
  else validateProducts(payload.products);
  const existing = payload.id ? taskFor(state, payload.id) : null;
  if (payload.kind === 'purchase') {
    requireValue(payload.department?.trim(), '请填写需求部门。', 'department');
    requireValue(payload.demandType?.trim(), '请选择需求类型。', 'demandType');
    requireValue(settings.orderTypes.includes(payload.materialType), '请选择采购物料类型。', 'materialType');
    requireValue(!payload.requestedBuyer || BUYERS.includes(payload.requestedBuyer), '请选择采购员。', 'requestedBuyer');
  }
  if (payload.kind === 'stock') {
    requireValue(payload.note?.trim(), '请填写备库原因或生产要求。', 'note');
    if (payload.relatedOrderId) taskFor(state, payload.relatedOrderId);
    const pending = stockDemandRows(state).filter(r => r.taskId !== payload.id && ['待审批','退回修改','待接单','待安排'].includes(r.status));
    requireValue(payload.duplicateConfirmed || !payload.products.some(p => pending.some(r => r.code === p.code && r.unit === p.unit)), '同物品已有待落实的备库申请，请先核对并勾选确认。', 'duplicateConfirmed');
    payload.products.forEach((p,index) => {
      requireValue(p.code?.trim() && p.unit?.trim(), '请补齐物品编码与单位。', `products.${index}.name`);
      requireValue(Number.isSafeInteger(Number(p.quantity)) && Number(p.quantity) <= 1e8, '备库数量须为大于零的整数。', `products.${index}.quantity`);
      requireValue(p.due >= today(), '要求入库日期须为今天或之后。', `products.${index}.due`);
      requireValue(!p.supply || ['buy','make'].includes(p.supply), '请选择外购或自制生产。', `products.${index}.supply`);
      requireValue(!p.stockCategory || ['成品','半成品','物料'].includes(p.stockCategory), '请选择物品类别。', `products.${index}.stockCategory`);
    });
  }
  requireValue(!existing?.receivedAt, "已接收任务的来源单不能修改。");
  if (existing && payload.expectedSignature) requireValue(payload.expectedSignature === sourceSignature(existing), "来源单已变更，请重新打开修改。");
  if (existing && reviewStatus(existing) === "returned") {
    requireValue(['admin','supervisor','purchaser'].includes(state.context.role), "需要采购应用权限才能修改退回任务。");
    requireValue(payload.correctionNote?.trim(), "请填写修改说明。", "correctionNote");
  }
  const id = existing?.id || receipt(state, "MJ-NQ");
  const patch = {
    name: payload.name.trim(),
    customer: payload.customer || "内部需求",
    requester: payload.requester,
    sales: payload.requester,
    department: payload.department || "内部部门",
    demandType: payload.demandType || "库存补充",
    sourceType:
      payload.kind === "stock"
        ? "备库需求"
        : payload.kind === "purchase"
          ? "采购需求单"
          : existing?.sourceType || "内部需求单",
    source: {...existing?.source, ...(payload.kind === 'purchase' ? {purchaseRequest:{materialType:payload.materialType,intendedSupplier:payload.intendedSupplier||'',requestedBuyer:payload.requestedBuyer||'',detailMode:payload.detailMode||'table',detailRemark:payload.detailRemark||'',template:payload.template||'standard'}} : {})},
    note: payload.note || "",
    relatedOrderId:payload.relatedOrderId || '',
    due: payload.due,
    products: (remarkOnly ? [] : payload.products).map((p, i) => ({
      ...p,
      id: p.id || `${id}-P${i + 1}`,
      quantity: Number(p.quantity),
      price: moneyText(p.price||'0'),
      ...(payload.kind === 'stock' ? {stockCategory:p.stockCategory || '成品', supply:p.supply || 'buy', category:p.supply === 'make' ? '自制' : '外购'} : {}),
    })),
  };
  const task = existing || {
    id,
    accountId: state.context.account,
    date: today(),
    stage: "review",
    receivedAt: "",
    activity: [],
    documents: [],
    splitActions: {},
  };
  Object.assign(task, patch, {
    review: { status: "pending", note: "来源需求已更新，等待审批。" },
  });
  task.businessSettings ||= structuredClone(settings);
  task.targetInfo=demandTargetDate({...task,sourceNo:task.source?.number||task.id},task.businessSettings);
  if(payload.kind==='purchase')task.source.purchaseRequest.templateSnapshot ||= structuredClone(settings.templates.find(template=>template.id===payload.template)||settings.templates[0]);
  if (existing) {
    for (const change of task.sourceChanges || []) if(change.status === "pending") Object.assign(change, {status:"resubmitted",responseNote:payload.correctionNote,respondedAt:new Date().toISOString()});
    task.reviewHistory ||= [];
    task.reviewHistory.unshift({action:"修改后重新提交",by:roleName(state.context.role),note:payload.correctionNote||"来源需求已更新",time:new Date().toISOString()});
  }
  if (!existing) state.tasks.unshift(task);
  log(
    task,
    state,
    existing
      ? "修改来源需求，需重新进行接单审批。"
      : "新增需求，等待接单审批。",
  );
  if (payload.kind === "stock" && !existing)
    state.stockDemands.unshift({
      id: receipt(state, "BK"),
      taskId: id,
      accountId: task.accountId,
      source: payload.relatedOrderId ? "task-extra" : payload.source || "manual",
      name: task.name,
      status: "待审批",
      createdAt: today(),
    });
  return { taskId: id };
}
export function taskAction(state, kind, p) {
  const task = taskFor(state, p.taskId),
    status = reviewStatus(task);
  if (kind === "requestSourceChange") {
    requireValue(canPurchase(state.context.role) && status === "approved", "仅待接收任务可以申请退回修改。");
    requireValue(p.expectedSignature === sourceSignature(task), "来源单已变更，请重新打开核对。");
    requireValue(p.note?.trim(), "请填写问题说明 / 修改要求。", "note");
    task.sourceChanges ||= [];
    task.sourceChanges.unshift({id:receipt(state,"SOURCE-CHANGE"),status:"pending",reason:p.note.trim(),sourceSnapshot:sourceSignature(task),createdAt:new Date().toISOString()});
    task.review = {...task.review,status:"returned",returnOrigin:"procurement",note:p.note.trim()};
    task.reviewHistory ||= [];
    task.reviewHistory.unshift({action:'采购退回来源申请修改',by:roleName(state.context.role),note:p.note.trim(),time:new Date().toISOString()});
    log(task,state,`采购申请来源单修改：${p.note}`);
    return {taskId:task.id};
  }
  if (kind === "review") {
    requireValue(canReview(state.context.role), "需要采购应用权限才能进行接单审批。");
    requireValue(
      !task.receivedAt && status === "pending",
      "请先修改并重新提交退回的来源需求，或检查任务是否已审批。",
    );
    if (p.expectedSignature)
      requireValue(
        p.expectedSignature === sourceSignature(task),
        "来源单已变更，请重新打开审批核对。",
      );
    if (p.decision === "return") {
      requireValue(p.note?.trim(), "请填写退回原因。", "note");
      task.review = { status: "returned", note: p.note.trim(), returnOrigin:'supervisor' };
    } else {
      requireValue(p.decision === "approve", "请选择审批处理结果。");
      validateProducts(task.products);
      const bySeries = new Map();
      const assignments = task.products.map((product, index) => {
        const purchaser =
          p.assignments?.find((a) => a.productId === product.id)?.purchaser ||
          resolveProductSeries(product).owner;
        requireValue(
          BUYERS.includes(purchaser),
          "请为该产品选择采购负责人。",
          `assignments.${index}`,
        );
        const match = resolveProductSeries(product);
        if (match.series) {
          requireValue(
            !bySeries.has(match.series) || bySeries.get(match.series) === purchaser,
            "同一产品系列请指定同一采购负责人。",
            `assignments.${index}`,
          );
          bySeries.set(match.series, purchaser);
        }
        return { productId: product.id, purchaser, series:match.series, matchSource:match.source };
      });
      task.products.forEach((product) => {
        product.purchaser = assignments.find(
          (a) => a.productId === product.id,
        ).purchaser;
      });
      task.review = {
        status: "approved",
        signature: sourceSignature(task),
        assignments,
        note: p.note || "",
      };
    }
    Object.assign(task.review,{at:new Date().toISOString(),by:roleName(state.context.role)});
    log(
      task,
      state,
      p.decision === "return"
        ? `接单审批退回：${p.note}`
        : "接单审批通过，已确认产品采购分工。",
    );
    task.reviewHistory ||= [];
    task.reviewHistory.unshift({action:p.decision==='return'?'主管退回修改':'接单审批通过',by:roleName(state.context.role),note:p.note||'',assignments:task.review.assignments||[],time:new Date().toISOString()});
  } else if (kind === "receive") {
    requireValue(canPurchase(state.context.role), "当前角色不能接收任务。");
    requireValue(status === "approved", "接单审批通过后才能接收任务。");
    if(p.expectedSignature) requireValue(p.expectedSignature === sourceSignature(task), "来源单已变更，请重新打开接收窗口核对。");
    requireValue(task.products.every(product => task.review.assignments?.some(a=>a.productId===product.id && BUYERS.includes(a.purchaser))), "产品采购分工不完整，请重新进行接单审批。");
    requireValue(
      validDate(p.confirmedDate),
      "请选择有效的采购确认交期。",
      "confirmedDate",
    );
    validateProducts(task.products);
    Object.assign(task, {
      confirmedDate: p.confirmedDate,
      receivedAt: new Date().toISOString(),
      stage: "purchase",
      receiveNote: p.note || "",
    });
    task.review.status = "received";
    task.receivedBy=roleName(state.context.role);
    task.nodeDates={...task.nodeDates,pending:task.receivedAt.slice(0,10)};
    task.products.forEach(product => {product.stepIndex=Math.max(Number(product.stepIndex||product.step)||0,1);});
    log(task, state, `接收任务，采购确认交期：${p.confirmedDate}。`);
  }
  return { taskId: task.id };
}
