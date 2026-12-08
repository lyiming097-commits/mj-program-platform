import { today } from './constants.js';

const dateOnly=value=>/^\d{4}-\d{2}-\d{2}/.test(value||'')?value.slice(0,10):'';
const diff=(a,b)=>Math.round((Date.parse(b)-Date.parse(a))/86400000);
const addDays=(date,days)=>new Date(Date.parse(date)+days*86400000).toISOString().slice(0,10);
const standardDays=[1,4,3,1,1,2,1,2,2,1];
const sourceId=id=>({invoice:'purchase_invoice',payment:'purchase_payment'})[id]||id;
const deadline=(task,node)=>dateOnly(task.nodeDeadlines?.[node.id]||task.executionSchedule?.[node.id]?.deadline||task.due);
export const shortAxisDate=value=>/^\d{4}-\d{2}-\d{2}$/.test(value||'')?`${Number(value.slice(5,7))}/${Number(value.slice(8,10))}`:'--';

/** Matches the original pushed window and the independently inferred axis deadline. */
export function executionSchedule(task,node,index,nodes) {
 const original=task.executionSchedule?.[node.id]||{},end=deadline(task,node),previous=nodes[index-1];
 const plannedStart=previous?deadline(task,previous):dateOnly(original.start||task.receivedAt||task.date);
 const pushed=previous?(previous.date&&previous.date>plannedStart?previous.date:!previous.date&&plannedStart<today()?today():plannedStart):plannedStart;
 const start=pushed>plannedStart?pushed:plannedStart;
 const delta=end?diff(end,node.date||today()):null;
 const manual=task.stagePlanDates?.[sourceId(node.id)],due=task.shipDate||task.due;
 const plan=manual|| (due?addDays(due,-standardDays.slice(index+1).reduce((sum,days)=>sum+days,0)):'');
 const offset=plan?diff(plan,node.date||today()):0,sourceText=manual?'':'（按订单交期和标准处理天数倒推）';
 const axisTimingLabel=!plan?'未设计划':offset>0?`超时${offset}天`:node.date&&offset<0?`提前${Math.abs(offset)}天`:'未超时';
 const axisTimingClass=!plan?'pool':offset>0?'urgent':node.date||node.state==='current'?'ok':'pool';
 const axisTimingNote=!plan?'等待相关部门设定计划完成日':node.date?
  `${offset>0?'超时':'未超时'}，计划完成时间 ${plan}，实际完成时间 ${node.date}，${offset>0?`超时 ${offset} 天。`:offset<0?`提前 ${Math.abs(offset)} 天。`:'按计划完成。'}${sourceText}`:
  `${offset>0?'超时':'未超时'}，计划完成时间 ${plan}，实际完成时间未填写${offset>0?`，当前已超时 ${offset} 天。`:node.state==='current'?'，当前仍在计划内。':'。'}${sourceText}`;
 return {plannedStart:start,deadline:end,deltaDays:delta,timingLabel:delta==null?'未设计划':delta>0?`超时${delta}天`:delta<0?`剩余${Math.abs(delta)}天`:'今日到期',timingClass:delta>0?'urgent':'ok',axisStatusLabel:node.percent===100?`${node.label}完成 100%`:`${node.label} ${node.percent}%`,axisTimingLabel,axisTimingClass,axisTimingNote};
}
