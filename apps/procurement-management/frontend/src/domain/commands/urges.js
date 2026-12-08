import { roleName,ROLES } from '../constants.js';
import { taskFor,requireValue,validDate,log } from '../command-helpers.js';
export function saveUrge(state,payload){
 const task=taskFor(state,payload.taskId);
 requireValue(payload.to?.trim(),'请填写催办人员。','to');
 requireValue(ROLES.some(role=>role.name===payload.to.trim()),'请选择催办人员。','to');
 requireValue(payload.content?.trim()||payload.files?.length,'请填写催办内容或上传附件。','content');
 requireValue(!payload.dueDate||validDate(payload.dueDate),'请填写有效的要求办结日期。','dueDate');
 requireValue(!payload.dueDate||!task.due||payload.dueDate<=task.due,`催办办结时间不能晚于订单交货时间 ${task.due}。`,'dueDate');
 const actor=roleName(state.context.role),time=new Date().toISOString();
 const ticket={id:`URGE-${state.sequence++}`,orderId:task.id,stepId:payload.nodeId||'purchase',from:actor,to:payload.to.trim(),content:payload.content?.trim()||'见附件',files:payload.files||[],dueDate:payload.dueDate||'',createdAt:time,status:'open',completedAt:''};
 task.urges||=[];task.urges.unshift(ticket);
 log(task,state,`${actor} 向 ${ticket.to} 发起催办：${ticket.content}${ticket.files.length?`；附件：${ticket.files.map(file=>typeof file==='string'?file:file.name).join('、')}`:''}${ticket.dueDate?`；要求 ${ticket.dueDate} 前办结`:''}。`,{stepId:ticket.stepId,type:'urge',by:'系统催办'});
 return {taskId:task.id};
}
export function completeUrge(state,payload){
 const task=taskFor(state,payload.taskId),ticket=task.urges?.find(row=>row.id===payload.ticketId);
 requireValue(ticket&&ticket.status==='open','该催办已办结或不存在。');
 Object.assign(ticket,{status:'done',completedAt:new Date().toISOString(),completedNote:payload.note?.trim()||''});
 log(task,state,`${ticket.to} 已办结 ${ticket.from} 发起的催办：${ticket.content}${ticket.completedNote?`；办结说明：${ticket.completedNote}`:''}。`,{stepId:ticket.stepId,type:'urge',by:'系统催办'});
 return {taskId:task.id};
}
