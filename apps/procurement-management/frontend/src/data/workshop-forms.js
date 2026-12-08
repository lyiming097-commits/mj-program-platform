import { commandId, localDateTime } from './workshop-gateway.js';

// Procurement only compiles task sheets; production owns execution forms.
export function workshopForm(kind,context,{people,userId,targets,prototypeLayout=false}) {
 const {sheet,order}=context;
 const orderId=sheet?.taskId||order?.id;
 const product=orderId?targets.find(p=>p.taskId===orderId):targets[0];
 const draft={operationId:commandId(),expectedVersion:sheet?.version||product?.taskVersion,
  taskId:orderId||product?.taskId||'',notes:sheet?.notes||'',documentDate:sheet?.documentDate||(prototypeLayout?'':localDateTime().slice(0,10)),
  contractName:sheet?.contractName||product?.orderName||'',orderNumber:sheet?.orderNumber||'',taskType:sheet?.taskType||'standard',
  purposeText:sheet?.purposes.join('、')||(prototypeLayout?'发货生产':'订单生产'),leaderUserId:sheet?.leaderUserId||'',
  compilerUserId:sheet?.compilerUserId||(people.some(x=>x.userId===userId)?userId:''),
  lines:sheet?.lines.map(line=>{const p=targets.find(p=>p.targets.some(t=>t.id===line.targetId));const target=p?.targets.find(t=>t.id===line.targetId);
   return {taskProductId:p?.id,splitKey:target?.splitKey||'',quantity:line.quantity,dueDate:line.dueDate,levelPath:line.levelPath||'',arrivalDate:line.arrivalDate,productionNumber:line.productionNumber,remark:line.remark};})||[]};
 return {...context,kind,path:`assembly/sheets${sheet?'/'+sheet.id:''}`,draft};
}
export function workshopInput(form,draft,targets=[]) {
 const body=JSON.parse(JSON.stringify(draft));
 if(!form.sheet)body.expectedVersion=targets.find(p=>p.taskId===body.taskId)?.taskVersion;
 body.purposes=body.purposeText.split(/[、,，]/).map(x=>x.trim()).filter(Boolean);delete body.purposeText;
 body.lines=body.lines.map(x=>({...x,quantity:String(x.quantity),arrivalDate:x.arrivalDate||null}));
 return body;
}
