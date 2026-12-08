import { commandId,localDateTime } from './workshop-gateway.js';

export function workshopForm(kind,context,{configuration,people,userId,targets,prototypeLayout=false}) {
 const {task,sheet,source,order}=context;
 const obj=task||sheet||source||context.configuration;
 let draft={operationId:commandId(),expectedVersion:obj?.version};
 let path='';
 if(kind==='issue'){
  path=`workshops/sources/${source.id}/issue`;
  draft.routeSignature=source.routeSignature;
  draft.routes=(source.routes||[]).map(row=>({lineId:row.lineId,steps:row.steps.map(step=>({processCode:step.processCode}))}));
 }
 if(kind==='report'){path=`workshops/tasks/${task.id}/reports`;Object.assign(draft,{operationIndex:context.index,quantity:'',occurredAt:'',workerUserId:people.some(x=>x.userId===userId)?userId:'',wageMode:task.workshopCode==='assembly'?'time':'',hours:'0',rate:'0',note:''});}
 if(kind==='handoff'){path=`workshops/tasks/${task.id}/handoffs`;Object.assign(draft,{decision:'accept',occurredAt:'',recipientUserId:'',reworkFrom:0,note:''});}
 if(kind==='configuration'){
  const config=context.configuration;path=`workshops/configurations/${config.id}`;
  for(const key of ['staff','dailyHours','continuationDays','shortProcessName','minPercent','maxPercent'])draft[key]=config[key];
  draft.workshopCode=config.code;
  draft.issueDefaults={leaderUserId:config.issueDefaults?.leaderUserId||'',groupId:config.issueDefaults?.groupId||null};
  draft.resources=config.resources.map(({id,name,staff,enabled})=>({id,name,staff,enabled}));
 }
 if(kind==='assembly'){
  path=`assembly/sheets${sheet?'/'+sheet.id:''}`;
  const orderId=sheet?.taskId||order?.id;
  const product=orderId?targets.find(p=>p.taskId===orderId):targets[0];
  Object.assign(draft,{expectedVersion:sheet?.version||product?.taskVersion,taskId:orderId||product?.taskId||'',notes:sheet?.notes||'',documentDate:sheet?.documentDate||(prototypeLayout?'':localDateTime().slice(0,10)),contractName:sheet?.contractName||product?.orderName||'',orderNumber:sheet?.orderNumber||product?.orderNumber||'',taskType:sheet?.taskType||'standard',purposeText:sheet?.purposes.join('、')||(prototypeLayout?'发货生产':'订单生产'),groupId:sheet?.groupId||configuration?.resources.find(x=>x.enabled)?.id||'',leaderUserId:sheet?.leaderUserId||'',compilerUserId:sheet?.compilerUserId||(people.some(x=>x.userId===userId)?userId:''),lines:sheet?.lines.map(line=>{const p=targets.find(p=>p.targets.some(t=>t.id===line.targetId));const target=p?.targets.find(t=>t.id===line.targetId);return {taskProductId:p?.id,splitKey:target?.splitKey||'',quantity:line.quantity,dueDate:line.dueDate,levelPath:line.levelPath||'',arrivalDate:line.arrivalDate,productionNumber:line.productionNumber,remark:line.remark};})||[]});
 }
 if(['issue','dispatch','feeding'].includes(kind))draft.feedingPlan=[];
 if(kind==='feeding')path=`workshops/tasks/${task.id}/feeding-plan`;
 if(kind==='dispatch'){path=`assembly/sheets/${sheet.id}/dispatch`;draft.routeSignature=sheet.routeSignature;}
 if(kind==='warehouse')path=`workshops/tasks/${task.id}/warehouse-requests`;
 if(kind==='receipt'){path=`workshops/warehouse-requests/${context.request.id}/receipt`;draft.expectedVersion=context.request.version;draft.receiptId='';}
 return {...context,kind,path,draft,feedingCandidates:source?.feedingCandidates||sheet?.feedingCandidates||task?.feedingCandidates||[]};
}

export function workshopInput(form,draft,targets=[]) {
 const body=JSON.parse(JSON.stringify(draft));
 if(form.kind==='report'){body.quantity=body.quantity===''?null:String(body.quantity);body.hours=String(body.hours);body.rate=String(body.rate);}
 if(['report','handoff'].includes(form.kind)){if(body.occurredAt)body.occurredAt=new Date(body.occurredAt).toISOString();else delete body.occurredAt;}
 if(form.kind==='configuration'){
  delete body.workshopCode;
  for(const key of ['dailyHours','continuationDays','minPercent','maxPercent'])body[key]=String(body[key]);
 }
 if(form.kind==='assembly'){
  if(!form.sheet)body.expectedVersion=targets.find(p=>p.taskId===body.taskId)?.taskVersion;
  body.purposes=body.purposeText.split(/[、,，]/).map(x=>x.trim()).filter(Boolean);delete body.purposeText;
  body.lines=body.lines.map(x=>({...x,quantity:String(x.quantity),arrivalDate:x.arrivalDate||null}));
 }
 return body;
}
