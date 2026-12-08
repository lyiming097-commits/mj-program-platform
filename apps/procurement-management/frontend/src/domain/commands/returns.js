import { returnAvailable } from "../contracts.js";
import { positive, requireValue, receipt } from "../command-helpers.js";
import { roleName } from "../constants.js";
import { RETURN_METHODS, returnMethod, validateReturnLogistics } from "../return-logistics.js";
export function returnAction(state,purchase,kind,p) {
  const actor=roleName(state.context.role), time=new Date().toISOString();
  if(kind==='returnPurchase') {
    requireValue(purchase.status==='ordered' && returnAvailable(purchase)>0,'当前没有可申请退货的仓库异常数量。');
    requireValue(positive(p.quantity) && Number(p.quantity)<=returnAvailable(purchase),'退货数量不能超过尚未申请的仓库异常数量。','quantity');
    requireValue(p.note?.trim(),'请填写退货原因。','note');
    purchase.returns.unshift({id:receipt(state,'TH'),quantity:Number(p.quantity),reason:p.note.trim(),status:'pending',createdAt:time,createdBy:actor,history:[]});
    return;
  }
  const item=purchase.returns.find(r=>r.id===p.returnId);
  requireValue(item,'未找到退货记录。');
  if(p.action==='cancel') {
    requireValue(p.note?.trim(),'请填写撤销原因。','note');
    requireValue(p.note.trim().length<=1000,'撤销原因不能超过 1000 字。','note');
    requireValue(item.status==='pending','货物已寄出或已处理，不能撤销。');
    Object.assign(item,{status:'cancelled',cancelReason:p.note,cancelledAt:time,cancelledBy:actor});
  } else if(p.action==='ship') {
    requireValue(['pending','shipped'].includes(item.status),'当前退货状态不能修改物流。');
    const logistics=validateReturnLogistics(p,item);
    Object.assign(item,{status:logistics.shippedAt?'shipped':item.status,logistics,tracking:logistics.trackingNumber,carrier:logistics.carrier,transportMode:logistics.transportMode,shippedAt:logistics.shippedAt});
  } else {
    requireValue(p.note?.trim(),'请填写处理说明。','note');
    requireValue(p.note.trim().length<=2000,'处理说明不能超过 2000 字。','note');
    requireValue(p.action==='complete'&&['pending','shipped'].includes(item.status),'当前退货状态不能登记处理结果。');
    requireValue(RETURN_METHODS.includes(returnMethod(p.method)),'请选择处理方式。','method');
    const isRefund=returnMethod(p.method)==='退货退款';
    if(p.close&&!isRefund)requireValue(Number(purchase.stored||0)>=Number(purchase.quantity),'补发、换货或维修后，请等待仓库确认合格入库，再关闭退货跟进。');
    const resolution={method:returnMethod(p.method),note:p.note.trim(),time,by:actor,closed:Boolean(p.close),closedAt:p.close?time:''};
    Object.assign(item,{status:p.close?'completed':item.status,resolution});
  }
  item.history.push({time,note:p.note||p.logisticsNote||'更新退货物流',by:actor,action:p.action,method:item.resolution?.method});
}
