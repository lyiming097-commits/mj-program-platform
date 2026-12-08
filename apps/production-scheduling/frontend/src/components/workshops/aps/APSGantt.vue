<script setup>
import {computed,ref,watch,nextTick,onMounted,onBeforeUnmount} from 'vue';
import {PlatformDetailDrawer} from '@platform-ui';
import {Factory,X,LockKeyhole,TriangleAlert,Flag,Link2,ArrowLeft,ChevronLeft,ChevronRight} from '@lucide/vue';
import {apiPost} from '../../../api.js';
import WorkbenchPagination from '../../procurement/WorkbenchPagination.vue';
import ProcurementLoadingState from '../../common/ProcurementLoadingState.vue';
import ProcurementFilterControl from '../../procurement/ProcurementFilterControl.vue';
import APSGanttInspector from './APSGanttInspector.vue';
import APSGanttDay from './APSGanttDay.vue';
import APSGanttControls from './APSGanttControls.vue';
import {shops,hours,execution,today,weekdays} from './aps-domain.js';
import {calendarWeeks,changedDates,durationDays} from './calendar-domain.js';
const props=defineProps({context:Object,result:Object,loading:Boolean,error:String,plan:Object,planLoading:Boolean,editBlocked:String,moveSaving:Boolean,moveError:String,calendar:Object,filters:Object,searchText:String,busy:Boolean,suspended:Boolean,pool:Object,poolLoading:Boolean,poolError:String,poolSort:String,capacity:Object,capacityLoading:Boolean,capacityError:String});
const emit=defineEmits(['action']);
const canvas=ref(null),calendarBody=ref(null),poolOpen=ref(true),selectedId=ref(null),snapshot=ref(null),drawer=ref(''),selectedDay=ref(null),dragging=ref(null),target=ref(null),dragMessage=ref(''),hover=ref(null);
const dayDate=ref(''),dayPage=ref(1),daySize=ref(20),dayResult=ref({items:[]}),dayLoading=ref(false),dayError=ref(''),dayBody=ref(null),fromDay=ref(false);
const dragPointer=ref(null);
const dragMetrics={threshold:6,scrollEdge:40,scrollStep:14};
let pointerDrag=null,suppressDragClick=false,scrollFrame=0;
let daySerial=0,opener,dayOpener,dayScroll=0,disposed=false,lastFocus='';
const weeks=computed(()=>calendarWeeks(props.filters.start,props.filters.end,props.result.items,props.result.days,props.result.focusedTaskId));
const previewMap=computed(()=>new Map((props.result.days||[]).map(x=>[x.date,x])));
const candidates=computed(()=>[...(props.result.items||[]),...(props.pool?.items||[]),...(dayResult.value.items||[]),...(props.result.focusedTask?[props.result.focusedTask]:[])]);
const selected=computed(()=>candidates.value.find(x=>x.id===selectedId.value)||snapshot.value);
const readOnly=computed(()=>!!props.plan&&props.plan.status!=='draft');
const related=computed(()=>new Set(selected.value?.dependencies?.map(x=>x.id)||[]));
const capacityMap=computed(()=>new Map((props.capacity?.items||[]).filter(x=>x.workshop===props.filters.workshop).map(x=>[x.date,x])));
const selectionScope=computed(()=>JSON.stringify({...props.filters,page:undefined,pageSize:undefined,focusTaskId:undefined}));
watch(selectionScope,()=>{selectedId.value=null;snapshot.value=null;selectedDay.value=null;drawer.value='';dayDate.value='';dayResult.value={items:[]};hover.value=null;dragEnd();});
watch(capacityMap,map=>{if(selectedDay.value&&map.has(selectedDay.value.date))selectedDay.value=map.get(selectedDay.value.date);});
watch(()=>props.result.focusedTaskId,async id=>{
 if(!id)return;
 const focusKey=JSON.stringify([props.filters.workshop,props.filters.start,props.filters.end,id]);if(lastFocus===focusKey)return;lastFocus=focusKey;
 await nextTick();const task=candidates.value.find(x=>x.id===id);if(!task)return;
 if(task.workshop!==props.filters.workshop||(task.start&&task.end&&(task.end<props.filters.start||task.start>props.filters.end))){emit('action','locate',task);return;}
 select(task);
 await nextTick();calendarBody.value?.querySelector('[data-task-id="'+id+'"]')?.scrollIntoView({block:'nearest'});
},{immediate:true});
watch(()=>props.result.accessDenied,denied=>{if(denied){selectedId.value=null;snapshot.value=null;selectedDay.value=null;drawer.value='';dayDate.value='';dayResult.value={items:[]};hover.value=null;}});
watch(()=>[props.loading,props.error,props.busy,props.suspended,props.planLoading,props.editBlocked,props.plan?.version,props.result],()=>dragEnd());
watch(candidates,values=>{const current=values.find(x=>x.id===selectedId.value);if(current)snapshot.value=current;});
const dayKey=computed(()=>dayDate.value?JSON.stringify([selectionScope.value,dayDate.value,dayPage.value,daySize.value,props.plan?.version]):'');
watch(dayKey,()=>{daySerial++;dayLoading.value=false;dayResult.value={items:[]};dayError.value='';if(dayKey.value)void loadDay();});
watch(()=>props.result,()=>{if(dayDate.value&&!props.loading)void loadDay();});
async function loadDay(){
 if(!dayDate.value)return;
 const serial=++daySerial,key=dayKey.value,version=props.plan?.version||null;
 dayLoading.value=true;dayError.value='';
 try{
  const response=await apiPost('/api/production-scheduling/workshops/aps/gantt/query',{
   ...props.filters,start:dayDate.value,end:dayDate.value,page:dayPage.value,pageSize:daySize.value,focusTaskId:null,includePool:false,group:'',sort:'calendar',
  });
  if(disposed||serial!==daySerial||key!==dayKey.value)return;
  if(response.planVersion!==version)throw new Error('方案版本已变化，请刷新甘特排程；当前草案已保留。');
  dayResult.value=response;
 }catch(error){if(!disposed&&serial===daySerial&&key===dayKey.value){dayError.value=error?.message||'读取当天任务失败，请重试。';dayResult.value={items:[]};if([401,403].includes(error?.status)){snapshot.value=null;selectedId.value=null;}}}
 finally{if(serial===daySerial)dayLoading.value=false;}
}
function changeDayPage(value){dayPage.value=value.page;daySize.value=Number(value.pageSize||daySize.value);nextTick(()=>{if(dayBody.value)dayBody.value.scrollTop=0;});}
function select(task,event,inDay=false){
 if(inDay){dayScroll=dayBody.value?.scrollTop||0;dayOpener=event?.currentTarget;}
 else if(!drawer.value)opener=event?.currentTarget;
 fromDay.value=inDay;selectedDay.value=null;selectedId.value=task.id;snapshot.value=task;drawer.value='task';hover.value=null;
 if(inDay)nextTick(()=>document.querySelector('.aps-calendar-back')?.focus());
}
function closeDrawer(){if(props.suspended||props.busy)return;drawer.value='';fromDay.value=false;hover.value=null;nextTick(()=>opener?.isConnected&&opener.focus({preventScroll:true}));}
async function backToDay(){drawer.value='day';fromDay.value=false;await nextTick();if(dayBody.value)dayBody.value.scrollTop=dayScroll;dayOpener?.isConnected&&dayOpener.focus({preventScroll:true});}
function action(...args){hover.value=null;emit('action',...args);}
function inspectDay(date,event){opener=event.currentTarget;fromDay.value=false;selectedDay.value={...capacityMap.value.get(date),workshop:props.filters.workshop,date};drawer.value='capacity';hover.value=null;}
function inspectTasks(date,event){opener=event.currentTarget;fromDay.value=false;dayPage.value=1;dayDate.value=date;drawer.value='day';hover.value=null;nextTick(()=>{if(dayBody.value)dayBody.value.scrollTop=0;});}
function canDrag(task){return !props.loading&&!props.error&&!props.busy&&!props.suspended&&!props.planLoading&&!props.editBlocked&&!props.result.accessDenied&&!readOnly.value&&task.canSchedule&&task.executionState==='pending'&&!task.locked;}
function dragHint(task){return readOnly.value?'已发布方案只读，不能拖动排期。':task.scheduleBlockedReason||(task.locked?'任务已锁定。':canDrag(task)?'拖动中部整体移动，拖动两端调整工期；松开后保存到草案，也可点击查看任务属性。':props.editBlocked||'当前暂不能拖动排期，可点击查看任务属性。');}
function rangeError(dates){
 if(dates.start>dates.end)return '结束日期不能早于开始日期，任务最短为一天。';
 if(props.plan&&(dates.start<props.plan.start||dates.end>props.plan.end))return '调整日期超出当前方案范围，请通过日期表单核对。';
 return '';
}
function previewMove(date){
 if(!dragging.value)return;
 if(!date){target.value=null;dragMessage.value='移到目标日期后松开，Esc 取消拖动。';return;}
 const dates=changedDates(dragging.value.task,dragging.value.source,date,dragging.value.mode);
 target.value={date,...dates,error:rangeError(dates)};
 dragMessage.value=target.value.error||('调整至 '+dates.start+' 至 '+dates.end+'，共 '+durationDays(dates.start,dates.end)+' 天，松开后保存到草案；Esc 取消。');
}
// Bars overlay multiple day cells. Resolve dates by the shared seven-column
// geometry rather than elementFromPoint, which would hit the bar or its handle.
function pointerDate(event,task=dragging.value?.task){
 const body=calendarBody.value,box=body?.getBoundingClientRect();
 const heading=body?.querySelector('.aps-calendar-weekdays')?.getBoundingClientRect();
 if(!box||event.clientX<box.left||event.clientX>=box.right||event.clientY<(heading?.bottom??box.top)||event.clientY>=box.bottom)return null;
 for(const week of body.querySelectorAll('.aps-calendar-week')){
  const rect=week.getBoundingClientRect();
  if(event.clientY<rect.top||event.clientY>=rect.bottom||event.clientX<rect.left||event.clientX>=rect.right)continue;
  const column=Math.floor((event.clientX-rect.left)/rect.width*7);
  const day=week.querySelectorAll('.aps-calendar-day,.aps-calendar-blank')[column];
  return day?.dataset.workshop===task?.workshop?day.dataset.date:null;
 }
 return null;
}
// Calendar cards use pointer capture; the pool keeps its existing native drag flow.
function pointerStart(event,task,mode='move'){
 if(event.button!==0||!event.isPrimary||!['mouse','pen'].includes(event.pointerType)||!canDrag(task))return;
 const source=mode==='move'?pointerDate(event,task):task[mode];if(!source)return;
 dragEnd();pointerDrag={task,source,mode,element:event.currentTarget,id:event.pointerId,x:event.clientX,y:event.clientY,active:false};
 window.addEventListener('pointermove',pointerMove,{capture:true,passive:false});
 window.addEventListener('pointerup',pointerFinish,true);window.addEventListener('pointercancel',pointerCancel,true);
 window.addEventListener('keydown',dragKey,true);window.addEventListener('blur',pointerCancel);
}
function pointerMove(event){
 const gesture=pointerDrag;if(!gesture||gesture.id!==event.pointerId)return;
 if(!canDrag(gesture.task)){pointerCancel();return;}
 if(!gesture.active){
  if(Math.hypot(event.clientX-gesture.x,event.clientY-gesture.y)<dragMetrics.threshold)return;
  gesture.active=true;dragging.value={task:gesture.task,source:gesture.source,mode:gesture.mode};hover.value=null;
  gesture.element.setPointerCapture(event.pointerId);
  scrollFrame=requestAnimationFrame(scrollDrag);
 }
 event.preventDefault();dragPointer.value={x:event.clientX,y:event.clientY};previewMove(pointerDate(event));
}
function scrollDrag(){
 scrollFrame=0;
 if(!pointerDrag?.active||!dragPointer.value)return;
 const body=calendarBody.value,rect=body.getBoundingClientRect(),point=dragPointer.value;
 if(point.x>=rect.left&&point.x<rect.right&&point.y>=rect.top&&point.y<rect.bottom){
  const offset=point.y>rect.bottom-dragMetrics.scrollEdge?dragMetrics.scrollStep:point.y<rect.top+dragMetrics.scrollEdge?-dragMetrics.scrollStep:0;
  const before=body.scrollTop;body.scrollTop+=offset;
  if(body.scrollTop!==before)previewMove(pointerDate({clientX:point.x,clientY:point.y}));
 }
 scrollFrame=requestAnimationFrame(scrollDrag);
}
function pointerFinish(event){
 const gesture=pointerDrag;if(!gesture||gesture.id!==event.pointerId)return;
 const move=dragging.value,date=gesture.active?pointerDate(event):null;
 if(gesture.active){event.preventDefault();suppressDragClick=true;}
 dragEnd();if(move&&date&&date!==gesture.source)commitMove(move,date);
}
function pointerCancel(event){if(event?.pointerId!=null&&pointerDrag?.id!==event.pointerId)return;if(pointerDrag?.active)suppressDragClick=true;dragEnd();}
function dragKey(event){if(event.key==='Escape'&&pointerDrag){event.preventDefault();event.stopPropagation();pointerCancel();}}
function preventDragClick(event){if(suppressDragClick&&event.detail>0){suppressDragClick=false;event.preventDefault();event.stopPropagation();}}
function dragStart(event,task,date){if(!canDrag(task)){event.preventDefault();return;}dragging.value={task,source:date||task.start};hover.value=null;event.dataTransfer.effectAllowed='move';event.dataTransfer.setData('text/plain',task.id);}
function dragOver(event,date=pointerDate(event)){
 if(!dragging.value)return;
 if(props.filters.workshop!==dragging.value.task.workshop){target.value=null;dragMessage.value='只能在任务原车间内调整日期。';return;}
 if(date){event.preventDefault();event.dataTransfer.dropEffect='move';}previewMove(date);
}
function dragEnd(){
 const gesture=pointerDrag;pointerDrag=null;
 if(gesture?.active)suppressDragClick=true;
 window.removeEventListener('pointermove',pointerMove,true);window.removeEventListener('pointerup',pointerFinish,true);window.removeEventListener('pointercancel',pointerCancel,true);
 window.removeEventListener('keydown',dragKey,true);window.removeEventListener('blur',pointerCancel);
 if(gesture?.element.hasPointerCapture(gesture.id))gesture.element.releasePointerCapture(gesture.id);
 cancelAnimationFrame(scrollFrame);scrollFrame=0;
 dragging.value=null;target.value=null;dragMessage.value='';dragPointer.value=null;
}
function commitMove(move,date){
 if(props.filters.workshop!==move.task.workshop||!canDrag(move.task))return;
 const dates=changedDates(move.task,move.source,date,move.mode);
 if(rangeError(dates)||dates.start===move.task.start&&dates.end===move.task.end)return;
 emit('action','move',{...move.task,...dates});
}
function drop(event,date=pointerDate(event)){
 event.preventDefault();const move=dragging.value;dragEnd();if(move&&date)commitMove(move,date);
}
function shortNumber(task){const number=task.sheetRefs?.[0]?.number||task.taskNumber;return number?(number.length>12?number.slice(0,3)+'…'+number.slice(-6):number):'任务 '+task.id.slice(0,8);}
function description(task){return [task.name,...(task.sheetRefs?.flatMap(x=>[x.number,x.productionNumber])||[]),task.taskNumber,task.orderNumber,task.quantity+' '+task.unit,'计划'+(task.start||'未排')+'至'+(task.end||'未排'),execution[task.executionState],task.locked?'已锁定':'','产品交期 '+(task.due||'未设置'),'预计齐料日 '+(task.materialReadyDate||'未明确'),...task.risks||[]].filter(Boolean).join('；');}
function showHover(task,event){if(dragging.value)return;const r=event.currentTarget.getBoundingClientRect();hover.value={task,left:Math.max(8,Math.min(r.left,innerWidth-336)),top:Math.max(8,Math.min(r.bottom+8,innerHeight-310))};}
function hideHover(event){if(document.activeElement!==event.currentTarget)hover.value=null;}
function barStyle(segment){return {gridColumn:(segment.from+1)+' / '+(segment.to+2),gridRow:segment.lane+1};}
function previewSegment(week){
 if(!target.value||target.value.start>target.value.end)return null;
 const from=week.dates.findIndex(date=>date&&date>=target.value.start&&date<=target.value.end);
 if(from<0)return null;
 const to=week.dates.findLastIndex(date=>date&&date>=target.value.start&&date<=target.value.end);
 return {from,to,lane:week.segments.find(segment=>segment.task.id===dragging.value?.task.id)?.lane??0};
}
function editDates(task){hover.value=null;emit('action','schedule',task);}
const compact=value=>Number(value||0).toLocaleString('zh-CN',{maximumFractionDigits:1});
const drawerTitle=computed(()=>drawer.value==='day'?dayDate.value+' 当天任务':drawer.value==='capacity'?'车间日产能':'任务属性');
const isAdjacent=date=>props.calendar.view==='month'&&date.slice(0,7)!==props.calendar.anchor.slice(0,7);
onMounted(()=>{calendarBody.value?.addEventListener('scroll',hideTooltip,{passive:true});});
function hideTooltip(){hover.value=null;if(pointerDrag?.active&&dragPointer.value)previewMove(pointerDate({clientX:dragPointer.value.x,clientY:dragPointer.value.y}));}
onBeforeUnmount(()=>{disposed=true;daySerial++;dragEnd();calendarBody.value?.removeEventListener('scroll',hideTooltip);});
</script>
<template>
 <section ref="canvas" class="aps-panel aps-gantt-panel aps-gantt-enhanced aps-calendar-panel" :class="{'is-dragging-task':!!dragging}" @keydown.esc="hover=null" @pointerdown.capture="suppressDragClick=false" @click.capture="preventDragClick">
  <APSGanttControls :automatic-enabled="context?.scheduling?.automaticEnabled===true" :filters="filters" :search-text="searchText" :calendar="calendar" :plan="plan" :plan-loading="planLoading" :edit-blocked="editBlocked" :move-saving="moveSaving" :loading="loading" :busy="busy" :pool-open="poolOpen" @action="action" @toggle-pool="poolOpen=!poolOpen"><template #context><slot name="context"/></template></APSGanttControls>
  <div v-if="result.focusMissing||error||capacityError||moveError" class="aps-gantt-feedback" aria-live="polite">
   <p v-if="moveError" role="alert">保存排程失败。{{moveError}}</p>
   <p v-if="error" role="alert">{{error}} <button type="button" class="pm-link" @click="action('retry-timeline')">重试周历</button></p>
   <p v-if="result.focusMissing" role="status">该任务已不可见或不符合当前条件，请返回任务列表刷新。</p>
   <p v-if="capacityError" role="alert">{{capacityError}} <button type="button" class="pm-link" @click="action('retry-capacity')">重试产能</button></p>
  </div>
  <p v-if="dragMessage" class="pm-sr-only" role="status">{{dragMessage}}</p>
  <div v-if="dragPointer&&dragging" class="aps-gantt-drag-card" :class="{'is-invalid':target?.error}" :style="{'--drag-x':dragPointer.x+'px','--drag-y':dragPointer.y+'px'}" aria-hidden="true"><strong>{{shortNumber(dragging.task)}}</strong><span>{{dragging.task.name}}</span><small>原 {{dragging.task.start||'未排'}} 至 {{dragging.task.end||'未排'}}</small><small>{{target?target.start+' 至 '+target.end+(target.error?'':' · '+durationDays(target.start,target.end)+' 天'):'移到目标日期后松开'}}</small><small>{{target?.error||'松开后保存到草案 · Esc 取消'}}</small></div>
  <div class="aps-calendar-layout" :class="{'has-pool':poolOpen}">
   <div class="aps-calendar-main">
    <div ref="calendarBody" class="aps-calendar-body" tabindex="0" aria-label="车间排程周历" :aria-busy="loading">
    <div class="aps-calendar-weekdays" aria-hidden="true"><span v-for="day in weekdays" :key="day">{{day}}</span></div>
     <div class="aps-calendar-grid" :class="{'is-week':calendar.view==='week'}">
      <div v-for="week in weeks" :key="week.key" class="aps-calendar-week" :data-week-start="week.key" @dragover="dragOver" @drop="drop">
       <div class="aps-calendar-week-days">
       <template v-for="(date,index) in week.dates" :key="date||'blank'+index">
       <section v-if="date" class="aps-calendar-day" :class="{'is-today':date===today(),'is-adjacent':isAdjacent(date),'is-nonworking':capacityMap.get(date)?.confirmed&&!capacityMap.get(date).isWorkingDay,'is-drop-target':target?.date===date,'is-invalid-target':target?.date===date&&target.error}" :data-workshop="filters.workshop" :data-date="date" :data-visible-tasks="week.visible[date]" :aria-label="date+' '+shops[filters.workshop]+' 排程'">
        <header class="aps-calendar-day-heading"><button type="button" class="aps-calendar-date" :class="{'is-today':date===today()}" :aria-label="date+' 查看当天全部任务'" :disabled="loading||!!error" @click="inspectTasks(date,$event)">{{Number(date.slice(8))}}<small v-if="date.slice(8)==='01'">{{Number(date.slice(5,7))}}月</small></button><span class="aps-calendar-day-count" :aria-label="'完整任务数 '+(previewMap.get(date)?.total??'待读取')">{{previewMap.get(date)?.total??'—'}}条</span></header>
        <button type="button" class="aps-day-load" :class="{'is-overloaded':capacityMap.get(date)?.confirmed&&capacityMap.get(date)?.overloaded,'is-unknown':capacityMap.get(date)?.unknown||!capacityMap.get(date)?.confirmed}" :disabled="!capacityMap.has(date)||capacityLoading||!!capacityError" :aria-label="`${shops[filters.workshop]} ${date} 日产能详情`" @click="inspectDay(date,$event)"><template v-if="capacityMap.has(date)"><span>{{!capacityMap.get(date).confirmed?'产能未配置':compact(capacityMap.get(date).used)+'/'+compact(capacityMap.get(date).available)+'h'}}</span><TriangleAlert v-if="capacityMap.get(date).unknown" :size="10" aria-label="有未计量任务"/><span v-if="capacityMap.get(date).calendarSource==='override'" title="每日覆盖" aria-label="每日覆盖">·</span><Link2 v-if="capacityMap.get(date).hasTransfer" :size="10" aria-label="含借调"/></template><template v-else>产能 —</template></button>
        <button v-if="week.hidden[date]>0" type="button" class="pm-link aps-calendar-more" @click="inspectTasks(date,$event)">查看当天全部 {{previewMap.get(date).total}} 条</button>
        <span v-else-if="previewMap.get(date)?.total===0" class="aps-calendar-empty">暂无任务</span>
       </section>
       <div v-else class="aps-calendar-blank" aria-hidden="true"/>
       </template>
       </div>
       <div class="aps-calendar-week-events">
        <div v-for="segment in week.segments" :key="segment.task.id" class="aps-calendar-event" :style="barStyle(segment)">
         <button type="button" :data-task-id="segment.task.id" :data-segment-start="segment.start" :data-segment-end="segment.end" class="aps-calendar-task" :class="{'is-draggable':canDrag(segment.task),'is-drag-source':dragging?.task.id===segment.task.id,'is-running':segment.task.executionState==='running','is-done':segment.task.executionState==='done','is-selected':selectedId===segment.task.id,'is-related':related.has(segment.task.id)}" :draggable="false" :title="dragHint(segment.task)" :aria-pressed="selectedId===segment.task.id" :aria-label="description(segment.task)+'，查看任务属性'" :aria-describedby="hover?.task.id===segment.task.id?'aps-gantt-task-tooltip':undefined" @pointerdown="pointerStart($event,segment.task)" @dragstart.prevent @click="select(segment.task,$event)" @mouseenter="showHover(segment.task,$event)" @mouseleave="hideHover" @focus="showHover(segment.task,$event)" @blur="hover=null">
          <span class="aps-calendar-task-title"><ChevronLeft v-if="!segment.startsHere" :size="10" aria-label="从前日延续"/><strong>{{shortNumber(segment.task)}}</strong><ChevronRight v-if="!segment.endsHere" :size="10" aria-label="延续至后日"/></span><span class="aps-calendar-task-name">{{segment.task.name}}</span><span class="aps-calendar-task-status">{{execution[segment.task.executionState]}}<Flag v-if="segment.task.priority>0" :size="10" :aria-label="segment.task.priority===2?'紧急':'优先'"/><LockKeyhole v-if="segment.task.locked" :size="10" aria-label="已锁定"/><TriangleAlert v-if="segment.task.risks?.length" :size="10" aria-label="存在风险"/></span>
         </button>
         <button v-if="segment.startsHere&&canDrag(segment.task)" type="button" class="aps-calendar-resize is-start" :aria-label="'调整 '+shortNumber(segment.task)+' 开始日期'" title="拖动调整开始日期；点击填写日期" @pointerdown.stop="pointerStart($event,segment.task,'start')" @click="editDates(segment.task)" @dragstart.prevent><span aria-hidden="true"/></button>
         <button v-if="segment.endsHere&&canDrag(segment.task)" type="button" class="aps-calendar-resize is-end" :aria-label="'调整 '+shortNumber(segment.task)+' 结束日期'" title="拖动调整结束日期；点击填写日期" @pointerdown.stop="pointerStart($event,segment.task,'end')" @click="editDates(segment.task)" @dragstart.prevent><span aria-hidden="true"/></button>
        </div>
        <div v-if="previewSegment(week)" class="aps-gantt-drop-preview" :class="{'is-invalid':target.error}" :style="barStyle(previewSegment(week))" aria-hidden="true">{{target.start.slice(5)}} — {{target.end.slice(5)}}</div>
       </div>
      </div>
     </div>
    </div>
    <ProcurementLoadingState v-if="loading&&!result.days" class="aps-calendar-loading" label="正在加载周历…" variant="panel"/>
   </div>
   <aside v-if="poolOpen" class="aps-pool" aria-label="待排任务池">
    <header class="aps-pane-head"><h2>待排任务 <span class="aps-tag aps-tag-amber">{{pool?.total||0}}</span></h2><button type="button" class="pm-icon-button" aria-label="收起待排任务池" @click="poolOpen=false"><X :size="15"/></button></header>
    <label class="aps-pool-sort"><span class="pm-sr-only">待排任务排序</span><ProcurementFilterControl :model-value="poolSort" :options="[{value:'priority_due',label:'优先级、交期'},{value:'due',label:'交期优先'}]" :clearable="false" aria-label="待排任务排序" @update:model-value="action('pool-sort',$event)"/></label>
    <div class="aps-pool-list" :aria-busy="poolLoading">
     <button v-for="task in pool?.items||[]" :key="task.id" :data-task-id="task.id" class="aps-pool-task" :class="{'is-selected':selectedId===task.id,'is-related':related.has(task.id)}" :aria-pressed="selectedId===task.id" :aria-label="description(task)+'，查看任务属性'" :draggable="canDrag(task)" @dragstart="dragStart($event,task)" @dragend="dragEnd" @click="select(task,$event)" @mouseenter="showHover(task,$event)" @mouseleave="hideHover" @focus="showHover(task,$event)" @blur="hover=null">
      <span class="aps-pool-identity"><strong>{{shortNumber(task)}}</strong><Flag v-if="task.priority>0" :size="12" :aria-label="task.priority===2?'紧急':'优先'"/><LockKeyhole v-if="task.locked" :size="12" aria-label="已锁定"/><TriangleAlert v-if="task.risks?.length" :size="12" aria-label="存在风险"/></span><span class="aps-pool-name">{{task.name}}</span><span class="aps-pool-foot"><span>交期 {{task.due||'未设置'}}</span><span>{{hours(task.remainingHours)}}{{task.remainingHours==null?'':'人时'}}</span></span>
     </button>
     <p v-if="poolLoading" class="aps-empty" role="status">正在加载待排任务…</p>
     <p v-if="poolError" class="aps-empty" role="alert">{{poolError}} <button type="button" class="pm-link" @click="action('retry-pool')">重试待排池</button></p>
     <p v-else-if="!poolLoading&&!pool?.items?.length" class="aps-empty">当前条件下暂无待排任务。</p>
     <button v-if="pool?.page<pool?.totalPages" type="button" class="pm-button aps-full-button" :disabled="poolLoading" @click="action('more-pool')">继续加载（已显示{{pool.items.length}}／{{pool.total}}）</button>
     <button type="button" class="pm-link aps-pool-more" @click="action('navigate-view','tasks')">查看完整任务列表</button>
    </div>
   </aside>
  </div>
  <span v-if="capacityLoading" class="pm-sr-only" role="status">正在读取产能，周历仍可查看…</span>
  <footer class="aps-gantt-footer"><div class="aps-legend"><span><i class="is-planned"/>未开工</span><span><i class="is-running"/>生产中</span><span><i class="is-done"/>已完成</span><span><LockKeyhole :size="12"/>锁定</span><span><Flag :size="12"/>优先／紧急</span><span><TriangleAlert :size="12"/>风险</span><span>人时：总占用／可用</span></div><span class="aps-calendar-total">时间窗内 {{result.total??'—'}} 条任务 · 跨日去重</span></footer>
  <div v-if="hover&&!drawer&&!suspended" id="aps-gantt-task-tooltip" role="tooltip" class="aps-gantt-task-tooltip" :style="{left:hover.left+'px',top:hover.top+'px'}"><strong>{{hover.task.name}}</strong><p v-for="link in hover.task.sheetRefs||[]" :key="link.lineId">{{link.number}} · {{link.productionNumber}}</p><p v-if="!hover.task.sheetRefs?.length">历史执行任务：{{hover.task.taskNumber||hover.task.id}}</p><p>订单 {{hover.task.orderNumber}} · {{hover.task.quantity}} {{hover.task.unit}}</p><p>计划 {{hover.task.start||'未排'}} 至 {{hover.task.end||'未排'}} · {{execution[hover.task.executionState]}}</p><p>产品交期 {{hover.task.due||'未设置'}} · 预计齐料 {{hover.task.materialReadyDate||'未明确'}}</p><p v-for="risk in hover.task.risks" :key="risk" class="aps-risk">{{risk}}</p><p v-for="item in hover.task.dependencies||[]" :key="item.id">{{item.relation==='predecessor'?'前道':'后道'}} · {{item.workshopName}} · {{item.name}}</p></div>
  <PlatformDetailDrawer :open="!!drawer" :suspended="suspended||busy" labelled-by="aps-gantt-inspector-title" @close="closeDrawer">
   <header class="pm-drawer-header"><span class="pm-drawer-icon"><Factory :size="21"/></span><div><h2 id="aps-gantt-inspector-title">{{drawerTitle}}</h2><p>{{shops[filters.workshop]}}</p></div><button type="button" class="pm-icon-button" aria-label="关闭排程详情" :disabled="suspended||busy" @click="closeDrawer"><X :size="19"/></button></header>
   <div v-show="drawer==='day'" ref="dayBody" class="pm-drawer-body aps-calendar-day-list" :aria-busy="dayLoading">
    <ProcurementLoadingState v-if="dayLoading" label="正在加载当天任务…" variant="panel"/><p v-if="dayError" role="alert">{{dayError}} <button type="button" class="pm-link" @click="loadDay">重试当天任务</button></p>
    <p v-if="!dayLoading&&!dayError&&!dayResult.items?.length" class="aps-empty">当天暂无符合条件的任务。</p>
    <ol class="aps-day-tasks"><li v-for="task in dayResult.items||[]" :key="task.id"><button type="button" class="aps-day-task" :data-day-task-id="task.id" @click="select(task,$event,true)"><span class="aps-pool-identity"><strong>{{task.sheetRefs?.map(x=>x.number).join('、')||task.taskNumber||task.id}}</strong><LockKeyhole v-if="task.locked" :size="14" aria-label="已锁定"/></span><strong>{{task.name}}</strong><span>{{task.quantity}} {{task.unit}} · {{execution[task.executionState]}} · {{hours(task.remainingHours)}}{{task.remainingHours==null?'':' 人时'}}</span><span>计划 {{task.start}} 至 {{task.end}} · 交期 {{task.due||'未设置'}}</span><span v-if="task.risks?.length" class="aps-risk">{{task.risks.join('；')}}</span></button></li></ol>
   </div>
   <div v-if="drawer==='task'||drawer==='capacity'" class="pm-drawer-body aps-gantt-inspector-body"><button v-if="fromDay" type="button" class="pm-link aps-calendar-back" @click="backToDay"><ArrowLeft :size="14"/>返回 {{dayDate}} 当天任务</button><APSGanttInspector v-if="drawer==='task'" :task="selected" :read-only="readOnly" :busy="busy||planLoading||!!editBlocked" @action="action"/><APSGanttDay v-else :day="selectedDay" :name="shops[filters.workshop]"/></div>
   <WorkbenchPagination v-if="drawer==='day'" :result="dayResult" :loading="dayLoading" unit="条当天任务" @change="changeDayPage"/>
   <footer class="pm-drawer-footer"><button type="button" class="pm-button" :disabled="suspended||busy" @click="closeDrawer">关闭</button></footer>
  </PlatformDetailDrawer>
 </section>
</template>
