import { today,roleName } from './constants.js';
import { isContractCurrent } from './contracts.js';
export function configuredWorkshops(item) {
 const names=Array.isArray(item?.workshops)&&item.workshops.length?item.workshops:item?.shop&&item.shop!=='无'?[item.shop]:[];
 return names.map(name=>({'钣金':'sheet','喷塑':'sheet','木工':'wood','钣金车间':'sheet','喷塑车间':'sheet','木工车间':'wood'})[name]).filter(Boolean).slice(0,1);
}
export const isOutsourcedPart=item=>configuredWorkshops(item).length===0;
export const completedOutsourcing=p=>p?.status==='ordered'?Math.max(0,Number(p.outsourcingProgress?.completedQty??(p.warehouseDocument?.feedback?.quality==='pass'?Math.min(p.warehouseDocument.feedback.receivedQty,p.warehouseDocument.feedback.storedQty):0))||0):0;
export function outsourcingStatus(p) {
 if(!p)return '待制作委外合同';
 return ({returned:'已退回修改',pending:'待委外审批',approved:'已审批',ordered:completedOutsourcing(p)>=Number(p.quantity)?'加工完成':'已下发'})[p.status]||(isContractCurrent(p)?'合同已生成':'委外合同草稿');
}
export function outsourcingAccess(state,p) {
 return Boolean(p&&['approved','ordered'].includes(p.status)&&['admin','supervisor','purchaser'].includes(state.context.role)&&isContractCurrent(p)&&p.submittedVersion===p.generated.version&&completedOutsourcing(p)<Number(p.quantity));
}
export function nextOutsourcingNumber(state) {
 const prefix=`WWDD-${today().slice(0,7).replace('-','')}-`,used=new Set(state.purchases.map(p=>p.number));let n=1;
 while(used.has(prefix+String(n).padStart(4,'0')))n++;
 return prefix+String(n).padStart(4,'0');
}
