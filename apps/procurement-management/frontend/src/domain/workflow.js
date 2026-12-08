import { today } from './constants.js';

export function timeProgressTooltip(info,segment){
 if(!info.started)return '';
 if(segment==='agreed')return `约定时间\n接单完成日：${info.startDate||'未记录'}\n约定交货日：${info.shipDate||'未记录'}\n约定总天数：${info.totalDays} 天`;
 if(segment==='elapsed')return `已过时间\n起始日期：${info.startDate||'未记录'}\n当前日期：${today()}\n已过天数：${info.elapsedDays} 天\n${info.remainingDays>=0?`剩余 ${info.remainingDays} 天`:`超时 ${Math.abs(info.remainingDays)} 天`}`;
 return `当前节点\n节点名称：${info.nodeLabel}\n节点开始：${info.nodeStartDate}\n节点截止：${info.nodeEndDate}\n节点预留：${info.nodeDays} 天`;
}
