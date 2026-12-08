export const names={tasks:'任务列表',gantt:'甘特排程',resources:'部门资源',allocation:'资源调配',capacity:'产能负荷',plans:'排程方案',exceptions:'生产异常'};
export const descriptions={tasks:'统览生产任务、交期与优先级，安排计划并追踪执行风险。',gantt:'按钣金、木工、装配和电子车间联合排程，调整先进入草案，发布后生效。',resources:'统一维护实体车间人数、工作日历与每日覆盖值，全部生产任务共享同一套产能。',allocation:'按日期、人数与每日工时跨车间借调，预览双方产能影响并保留办理记录。',capacity:'按工作日核对共享产能与全部任务占用，识别超载时段和未计量任务。',plans:'管理排程草案、发布记录和历史方案，比较变更后确认发布。',exceptions:'跟踪产能、交期、工时和材料风险，记录负责人、处理过程与关闭原因。'};
export {workshopLabels as shops} from '../../../data/workshop-gateway.js';
export const priorities=[{value:0,label:'普通'},{value:1,label:'优先'},{value:2,label:'紧急'}];
export const weekdays=['周一','周二','周三','周四','周五','周六','周日'];
import {addDays} from './aps-dates.js';
export {today,addDays,daysBetween} from './aps-dates.js';
export const hours=value=>value==null?'未计量':Number(value).toLocaleString('zh-CN',{maximumFractionDigits:6});
export const execution={pending:'未开工',running:'生产中',done:'已完成'};
export const schedule={none:'未排程',partial:'日期不完整',full:'已排程'};
export const loadRate=(used,available)=>Number(available)>0?Math.round(Number(used)/Number(available)*100):Number(used)>0?null:0;
export function weekLoad(rows){const result=new Map();for(const row of rows){const d=new Date(`${row.date}T12:00:00`),offset=(d.getDay()+6)%7;const date=addDays(row.date,-offset),key=`${row.workshop}:${date}`;const x=result.get(key)||{...row,date,available:0,used:0,selected:0,unknown:0};for(const f of ['available','used','selected','unknown'])x[f]+=Number(row[f]||0);x.confirmed=x.confirmed&&row.confirmed;x.overloaded=x.confirmed&&(x.overloaded||row.overloaded||x.used>x.available);result.set(key,x);}return [...result.values()];}
