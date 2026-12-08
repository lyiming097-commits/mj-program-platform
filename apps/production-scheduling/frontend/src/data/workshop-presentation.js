export const quantity=value=>value===null||value===undefined?'—':String(value).replace(/(\.\d*?[1-9])0+$|\.0+$/, '$1');
export const dateTime=value=>/^\d{4}-\d{2}-\d{2}$/.test(value||'')?value:value?new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}).format(new Date(value)):'未记录';
export const scopeOrder=['current_done','current_running','current_pending','handoff_done'];
export const scopeText={current_done:'当前生产-生产完毕',current_running:'当前生产-生产中',current_pending:'当前生产-待排产',handoff_done:'交接完毕'};
export const stateText=task=>task.readOnly?task.sourceStatus?.label||'历史记录':({pending:'齐料待生产',scheduled:'已排单',running:'生产中',done:'生产完成',handed_off:'交接完成'})[task.status];
export const scheduleText=task=>({none:'尚未填写计划',partial:'计划日期待补全',full:'确定生产时间'})[task.scheduleState]||'未记录';
export const runText=(task,scope)=>task.status==='handed_off'?'订单完成':task.status==='done'?'去交接':scope==='current_pending'?'去排单':'生产办理';
export function currentOperationIndex(task){
 const steps=task.operations||[];
 const first=steps.findIndex((_,i)=>Number(task.operationTotals?.[i]||0)<Number(task.quantity));
 return first<0?steps.length-1:first;
}
export function operationProgress(task,index){
 const required=Number(task.quantity)||0,completed=Number(task.operationTotals?.[index]||0);
 const preceding=Number(index===0?required:task.operationTotals?.[index-1]||0);
 const material=task.materialReadiness;
 const materialLimit=material?.required?Number(material.readyQuantity)||0:required;
 const available=Math.max(0,Number((Math.min(preceding,materialLimit)-completed).toFixed(6)));
 const done=required>0&&completed>=required;
 const materialBlocked=Boolean(material?.required&&materialLimit<=completed&&!done);
 const status=task.status==='handed_off'?'已移交':done?'已完成':materialBlocked?'待领料':completed>0?'部分完成':available>0?'进行中':'待前道';
 return {completed,available,done,status,materialBlocked,percent:required>0?Math.max(0,Math.min(100,Math.round(completed/required*100))):0};
}
export function reportProblem(task,index){
 const progress=operationProgress(task,index);
 if(progress.done)return '本工序已完成';
 if(progress.materialBlocked)return '材料不足，暂不能报工：'+(task.materialReadiness.reasons?.join('；')||'本任务尚无可用实领量');
 return progress.available>0?'':'前道尚无可交付数量';
}
export function timeRange(mode,value){
 if(!value)return {completedFrom:null,completedTo:null};
 const date=new Date(`${value.length===4?value+'-01-01':value.length===7?value+'-01':value}T00:00:00+08:00`);
 let from=value,to=value;
 if(mode==='year'){from=`${value}-01-01`;to=`${value}-12-31`;}
 if(mode==='month'){from=`${value}-01`;to=`${value}-${new Date(Number(value.slice(0,4)),Number(value.slice(5,7)),0).getDate()}`;}
 if(mode==='week'){const day=new Date(date.getTime()+8*3600000).getUTCDay();date.setUTCDate(date.getUTCDate()-(day+6)%7);from=new Date(date.getTime()+8*3600000).toISOString().slice(0,10);date.setUTCDate(date.getUTCDate()+6);to=new Date(date.getTime()+8*3600000).toISOString().slice(0,10);}
 return {completedFrom:from,completedTo:to};
}
