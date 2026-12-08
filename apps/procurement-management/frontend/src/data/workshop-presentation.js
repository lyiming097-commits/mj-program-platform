export const quantity=value=>value===null||value===undefined?'—':String(value).replace(/(\.\d*?[1-9])0+$|\.0+$/, '$1');
export const dateTime=value=>/^\d{4}-\d{2}-\d{2}$/.test(value||'')?value:value?new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}).format(new Date(value)):'未记录';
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
