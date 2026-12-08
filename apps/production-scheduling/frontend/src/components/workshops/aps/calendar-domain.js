import {today,addDays,daysBetween} from './aps-dates.js';

const views=new Set(['week','fortnight','month','custom']);
export function validDate(value){return /^\d{4}-\d{2}-\d{2}$/.test(value||'')&&!Number.isNaN(Date.parse(value+'T12:00:00'))&&new Date(value+'T12:00:00Z').toISOString().slice(0,10)===value;}
export function monday(date){return addDays(date,-((new Date(date+'T12:00:00').getDay()+6)%7));}
export function calendarRange(view,anchor){
 if(view==='month'){
  const first=anchor.slice(0,7)+'-01',next=new Date(first+'T12:00:00');next.setMonth(next.getMonth()+1);
  const last=addDays(`${next.getFullYear()}-${String(next.getMonth()+1).padStart(2,'0')}-01`,-1);
  return {start:monday(first),end:addDays(monday(last),6)};
 }
 const start=monday(anchor);return {start,end:addDays(start,view==='fortnight'?13:6)};
}
export function calendarState(params){
 const anchor=validDate(params.get('apsCalendarDate'))?params.get('apsCalendarDate'):today();
 const chosen=params.get('apsCalendarView');
 if(views.has(chosen)&&chosen!=='custom')return {view:chosen,anchor,...calendarRange(chosen,anchor)};
 if(chosen==='custom'||params.has('apsStart')||params.has('apsEnd')||params.has('apsZoom')){
  const start=validDate(params.get('apsStart'))?params.get('apsStart'):anchor;
  const end=validDate(params.get('apsEnd'))?params.get('apsEnd'):addDays(start,params.get('apsZoom')==='day'?6:params.get('apsZoom')==='month'?29:13);
  return {view:'custom',anchor:start,start,end};
 }
 return {view:'week',anchor,...calendarRange('week',anchor)};
}
export function calendarPatch(view,anchor,range){return {apsCalendarView:view,apsCalendarDate:anchor,apsStart:view==='custom'?range.start:null,apsEnd:view==='custom'?range.end:null,apsZoom:null,apsFocus:null,apsPage:null};}
export function shiftCalendar(state,direction){
 if(state.view==='custom'){const span=daysBetween(state.start,state.end).length,start=direction?addDays(state.start,span*direction):today();return calendarPatch('custom',start,{start,end:addDays(start,span-1)});}
 let anchor=today();
 if(direction){if(state.view==='month'){const date=new Date(state.anchor.slice(0,7)+'-01T12:00:00');date.setMonth(date.getMonth()+direction);anchor=`${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-01`;}else anchor=addDays(state.anchor,direction*(state.view==='fortnight'?14:7));}
 return calendarPatch(state.view,anchor);
}
export function calendarCells(start,end){
 const result=Array((new Date(start+'T12:00:00').getDay()+6)%7).fill(null);
 result.push(...daysBetween(start,end));while(result.length%7)result.push(null);return result;
}
// Source is the date of this chip, not the task's first day. Work across DST too.
export function movedDates(task,source,target){
 if(!task.start||!task.end)return {start:target,end:target};
 const delta=Math.round((Date.parse(target+'T12:00:00Z')-Date.parse(source+'T12:00:00Z'))/86400000);
 return {start:task.start?addDays(task.start,delta):target,end:task.end?addDays(task.end,delta):target};
}

export const durationDays=(start,end)=>Math.round((Date.parse(end+'T12:00:00Z')-Date.parse(start+'T12:00:00Z'))/86400000)+1;
export function changedDates(task,source,target,mode='move'){
 if(mode==='start')return {start:target,end:task.end};
 if(mode==='end')return {start:task.start,end:target};
 return movedDates(task,source,target);
}

// The API already orders preview items by priority, due date, sequence and ID.
// Pack their full intervals, not daily preview membership: a task is continuous
// even when it drops out of one day's top five. Full counts still come from API.
export function calendarWeeks(start,end,items=[],days=[],focusedTaskId=null){
 const cells=calendarCells(start,end),counts=new Map(days.map(day=>[day.date,day.total]));
 const tasks=[...new Map(items.filter(task=>task.start&&task.end).map(task=>[task.id,task])).values()];
 if(focusedTaskId)tasks.sort((a,b)=>Number(b.id===focusedTaskId)-Number(a.id===focusedTaskId));
 const weeks=[];
 let previousLanes=new Map();
 for(let offset=0;offset<cells.length;offset+=7){
  const dates=cells.slice(offset,offset+7),first=dates.find(Boolean),last=dates.findLast(Boolean);
  const occupied=Array(5).fill(0),segments=[],lanes=new Map();
  for(const task of tasks){
   if(task.start>last||task.end<first)continue;
   const a=task.start<first?first:task.start,b=task.end>last?last:task.end;
   const from=dates.indexOf(a),to=dates.indexOf(b),mask=((1<<(to-from+1))-1)<<from;
   const preferred=previousLanes.get(task.id);
   const lane=preferred!=null&&!(occupied[preferred]&mask)?preferred:occupied.findIndex(value=>!(value&mask));
   if(lane<0)continue;
   occupied[lane]|=mask;lanes.set(task.id,lane);
   segments.push({task,start:a,end:b,from,to,lane,startsHere:a===task.start,endsHere:b===task.end});
  }
  const visible=Object.fromEntries(dates.filter(Boolean).map(date=>[date,segments.filter(segment=>segment.start<=date&&segment.end>=date).length]));
  const hidden=Object.fromEntries(dates.filter(Boolean).map(date=>[date,Math.max(0,(counts.get(date)||0)-visible[date])]));
  weeks.push({key:first,dates,segments,visible,hidden});previousLanes=lanes;
 }
 return weeks;
}
