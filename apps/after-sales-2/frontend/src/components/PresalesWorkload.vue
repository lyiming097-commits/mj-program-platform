<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import { Clock3, RotateCcw, Search, UsersRound } from "@lucide/vue";
import { loginSessionIdentityKey } from "@platform-ui";
import { PresalesSearchSelect as PlatformSearchSelect } from "@/presalesSelects";
import { PresalesSelect as PlatformSelect } from "@/presalesSelects";
import { taskApi, taskError, shanghaiDate } from "@/presalesTasksApi";
import PresalesTaskDrawer from "@/components/PresalesTaskDrawer.vue";
import "@/presales-tasks.css";

const props=defineProps({session:{type:Object,default:null},active:Boolean,suspended:Boolean,pageDetails:Boolean});
const emit=defineEmits(["dirty-change","busy-change","open-task"]);
const today=shanghaiDate();
const defaults={period:"month",year:Number(today.slice(0,4)),month:Number(today.slice(5,7)),quarter:Math.ceil(Number(today.slice(5,7))/3),projectId:"",personSearch:"",personId:"",page:1,pageSize:20,detailPage:1};
const state=reactive({...defaults});
const data=ref(null), detail=ref(null), options=ref(null), loading=ref(false), error=ref("");
const drawer=ref(null), drawerOpen=ref(false), taskId=ref(null), dirty=ref(false), busy=ref(false);
const identity=computed(()=>loginSessionIdentityKey(props.session));
let sequence=0, disposed=false, timer, restoring=false;
const periods=[{value:"month",label:"按月"},{value:"quarter",label:"按季度"},{value:"year",label:"按年度"}];
const years=computed(()=>[...new Set([defaults.year-1,defaults.year,defaults.year+1,state.year])].sort().map(n=>({value:String(n),label:n+"年"})));
const months=Array.from({length:12},(_,i)=>({value:String(i+1),label:i+1+"月"}));
const quarters=Array.from({length:4},(_,i)=>({value:String(i+1),label:"第"+(i+1)+"季度"}));
const projectOptions=computed(()=>[{value:"",label:"全部项目"},...(options.value?.projects || []).map(p=>({value:String(p.id),label:p.name}))]);
const summary=computed(()=>data.value?.summary);
const selected=computed(()=>detail.value?.items?.[0]);
const detailPages=computed(()=>Math.max(1,Math.ceil(Math.max(detail.value?.taskTotal || 0,detail.value?.workLogTotal || 0)/state.pageSize)));
const metrics=computed(()=>[["参与人员",summary.value?.personCount],["关联项目",summary.value?.projectCount],["负责的任务",summary.value?.taskCount],["已完成任务",summary.value?.completedCount],["完成率",summary.value ? summary.value.completionRate+"%" : undefined],["本期登记工时",summary.value ? summary.value.actualHours+" h" : undefined]]);
function restore(){
  restoring=true;
  const q=new URLSearchParams(window.location.search);
  for(const [key,value] of Object.entries(defaults)){
    const raw=q.get("work"+key[0].toUpperCase()+key.slice(1));
    state[key]=raw===null ? value : typeof value==="number" ? Number(raw)||value : raw;
  }
  for(const key of ["page","detailPage"]) state[key]=Math.max(1,Math.min(100000,Math.trunc(state[key])));
  state.pageSize=[20,50,100].includes(state.pageSize) ? state.pageSize : 20;
  state.year=Math.max(1900,Math.min(9998,Math.trunc(state.year)));
  state.month=Math.max(1,Math.min(12,Math.trunc(state.month)));
  state.quarter=Math.max(1,Math.min(4,Math.trunc(state.quarter)));
  if(!periods.some(p=>p.value===state.period)) state.period="month";
  restoring=false;
}
function writeUrl(){
  const url=new URL(window.location.href);
  for(const [key,value] of Object.entries(state)){
    const name="work"+key[0].toUpperCase()+key.slice(1);
    if(String(value)===String(defaults[key])) url.searchParams.delete(name);
    else url.searchParams.set(name,String(value));
  }
  window.history.replaceState(window.history.state,"",url);
}
restore();
async function load(){
  if(!props.active || disposed) return;
  const seq=++sequence, who=identity.value;
  loading.value=true;error.value="";
  try{
    const query={...state,personId:""};
    const result=await Promise.all([taskApi.workload(query),options.value ? Promise.resolve(options.value) : taskApi.options(),state.personId ? taskApi.workload({...state,personSearch:""}) : Promise.resolve(null)]);
    if(seq!==sequence || who!==identity.value || disposed || !props.active) return;
    [data.value,options.value,detail.value]=result;
    if(state.page>data.value.totalPages) state.page=data.value.totalPages;
    if(state.detailPage>detailPages.value) state.detailPage=detailPages.value;
  }catch(reason){if(seq===sequence && who===identity.value && !disposed){error.value=taskError(reason);data.value=detail.value=null;}}
  finally{if(seq===sequence) loading.value=false;}
}
function queue(){
  sequence++;window.clearTimeout(timer);loading.value=true;error.value="";
  timer=window.setTimeout(()=>{writeUrl();void load();},250);
}
watch(()=>[state.period,state.year,state.month,state.quarter,state.projectId,state.personSearch,state.pageSize],()=>{
  if(restoring) return;
  state.page=state.detailPage=1;queue();
},{flush:"sync"});
watch(()=>[state.page,state.personId,state.detailPage],()=>{if(!restoring)queue();},{flush:"sync"});
watch(()=>props.active,value=>{sequence++;window.clearTimeout(timer);loading.value=false;if(value)void load();else if(!dirty.value && !busy.value)drawerOpen.value=false;},{immediate:true});
watch(identity,()=>{sequence++;data.value=detail.value=options.value=null;error.value="";discard();if(props.active)void load();});
watch(dirty,value=>emit("dirty-change",value));
watch(busy,value=>emit("busy-change",value));
function scrollTable(event){if(event.target!==event.currentTarget || !["ArrowLeft","ArrowRight"].includes(event.key)) return;event.preventDefault();event.currentTarget.scrollLeft+=event.key==="ArrowLeft" ? -120 : 120;}
function openTask(id){if(props.pageDetails){emit('open-task',{id});return;}taskId.value=id;drawerOpen.value=true;}
function discard(){drawer.value?.discard();drawerOpen.value=false;dirty.value=false;}
function popstate(){if(props.active && !dirty.value && !busy.value){restore();void load();}}
window.addEventListener("popstate",popstate);
onBeforeUnmount(()=>{disposed=true;sequence++;window.clearTimeout(timer);window.removeEventListener("popstate",popstate);});
defineExpose({discard,isDirty:()=>dirty.value});
</script>

<template>
  <div class="as-page as-workload-page">
    <header class="as-page-head"><div><h1>人员工作量</h1><p>任务按计划开始日期归属，工时按实际工作日期及填报人统计。</p></div><button type="button" class="as-button as-button--secondary" :disabled="loading" @click="load"><RotateCcw />刷新</button></header>
    <section class="as-workload-filters" aria-label="人员工作量筛选">
      <PlatformSelect v-model="state.period" :options="periods" aria-label="工作量统计周期" />
      <PlatformSelect :model-value="String(state.year)" :options="years" aria-label="工作量年份" @update:model-value="state.year=Number($event)" />
      <PlatformSelect v-if="state.period==='month'" :model-value="String(state.month)" :options="months" aria-label="工作量月份" @update:model-value="state.month=Number($event)" />
      <PlatformSelect v-if="state.period==='quarter'" :model-value="String(state.quarter)" :options="quarters" aria-label="工作量季度" @update:model-value="state.quarter=Number($event)" />
      <PlatformSearchSelect v-model="state.projectId" :options="projectOptions" aria-label="工作量归属项目" size="filter" :disabled="!options" :clearable="false" />
      <label class="as-search"><Search /><input v-model="state.personSearch" type="search" aria-label="搜索工作量人员" placeholder="姓名 / 人员 ID"></label>
    </section>
    <div v-if="error" role="alert" class="as-alert as-alert--error"><span>{{ error }}</span><button class="as-button as-button--secondary" type="button" @click="load">重试</button></div>
    <dl class="as-workload-metrics" :aria-busy="loading"><div v-for="[label,value] in metrics" :key="label"><dt>{{ label }}</dt><dd>{{ loading ? '…' : value ?? '—' }}</dd></div></dl>
    <p class="as-workload-note">改派任务保留原填报人的工时；已作废工时不参与汇总。{{ data?.unplannedCount ? `另有 ${data.unplannedCount} 项未排期任务未计入本期任务数，其本期工时仍计入。` : '' }}</p>
    <section class="as-panel" aria-labelledby="as-workload-people-title" :aria-busy="loading">
      <div class="as-panel-head"><div><h2 id="as-workload-people-title">人员工作量</h2><p>展示本期有负责任务或登记工时的人员。</p></div><UsersRound aria-hidden="true" /></div>
      <p v-if="loading || !data?.items?.length" class="as-workload-empty" role="status">{{ loading ? '正在读取工作量…' : data ? '本期暂无符合条件的人员工作量' : '工作量尚未加载' }}</p>
      <div v-else class="as-workload-people">
        <button v-for="person in data.items" :key="person.userId" type="button" class="as-workload-person" :class="{'is-selected':state.personId===person.userId}" :aria-pressed="state.personId===person.userId" :aria-label="'查看工作量：'+person.name" @click="state.detailPage=1;state.personId=person.userId">
          <span class="as-workload-person-name">{{ person.name }}</span><span class="as-workload-hours"><Clock3 />{{ person.actualHours }} h</span>
          <span>关联项目 <strong>{{ person.projectCount }}</strong></span><span>负责的任务 <strong>{{ person.taskCount }}</strong></span><span>已完成 <strong>{{ person.completedCount }}</strong></span><span>待审核 <strong>{{ person.pendingReviewCount }}</strong></span>
          <span class="as-workload-person-rate">完成率 <strong>{{ person.completionRate }}%</strong><progress :value="person.completionRate" max="100" :aria-label="person.name+'任务完成率'" /></span>
        </button>
      </div>
      <footer v-if="data" class="as-workload-pagination"><span>共 {{ data.total }} 人 · 第 {{ state.page }} / {{ data.totalPages }} 页</span><button class="as-button as-button--secondary" type="button" :disabled="loading || state.page<=1" @click="state.page--">上一页</button><button class="as-button as-button--secondary" type="button" :disabled="loading || state.page>=data.totalPages" @click="state.page++">下一页</button></footer>
    </section>
    <section v-if="state.personId" class="as-panel" aria-labelledby="as-workload-detail-title" :aria-busy="loading">
      <div class="as-panel-head"><div><h2 id="as-workload-detail-title">{{ selected?.name || '人员' }}的任务与工时</h2><p>负责任务 {{ detail?.taskTotal ?? '—' }} 项 · 工时明细 {{ detail?.workLogTotal ?? '—' }} 条</p></div><button type="button" class="as-task-text-button" @click="state.personId=''">收起明细</button></div>
      <p v-if="loading" class="as-workload-empty" role="status">正在读取人员明细…</p>
      <template v-else-if="detail">
        <div class="as-workload-table" @keydown="scrollTable" tabindex="0" role="region" aria-label="人员负责的任务，可横向滚动"><table class="as-template-table"><caption>本期负责的任务</caption><thead><tr><th scope="col">任务名称</th><th scope="col">归属项目</th><th scope="col">计划截止</th><th scope="col">任务进度</th><th scope="col">时间管理</th><th scope="col">任务累计工时</th></tr></thead><tbody><tr v-for="task in detail.tasks" :key="task.id"><th scope="row"><button type="button" class="as-task-text-button" @click="openTask(task.id)">{{ task.title }}</button></th><td>{{ task.projectName }}</td><td>{{ task.plannedEndDate || '未设置' }}</td><td>{{ task.statusLabel }}</td><td>{{ task.deadlineLabel }}</td><td>{{ task.actualHours }} h</td></tr><tr v-if="!detail.tasks?.length"><td colspan="6" class="as-workload-empty">本页暂无负责的任务</td></tr></tbody></table></div>
        <div class="as-workload-table" @keydown="scrollTable" tabindex="0" role="region" aria-label="人员本期工时记录，可横向滚动"><table class="as-template-table"><caption>本期工时记录</caption><thead><tr><th scope="col">工作日期</th><th scope="col">任务名称</th><th scope="col">归属项目</th><th scope="col">工时</th><th scope="col">工作说明</th></tr></thead><tbody><tr v-for="log in detail.workLogs" :key="log.id"><td>{{ log.workDate }}</td><th scope="row"><button type="button" class="as-task-text-button" @click="openTask(log.taskId)">{{ log.taskTitle }}</button></th><td>{{ log.projectName }}</td><td>{{ log.hours }} h</td><td>{{ log.note || '未填写' }}</td></tr><tr v-if="!detail.workLogs?.length"><td colspan="5" class="as-workload-empty">本页暂无工时记录</td></tr></tbody></table></div>
        <footer class="as-workload-pagination"><span>明细第 {{ state.detailPage }} / {{ detailPages }} 页</span><button type="button" class="as-button as-button--secondary" :disabled="state.detailPage<=1" @click="state.detailPage--">上一页明细</button><button type="button" class="as-button as-button--secondary" :disabled="state.detailPage>=detailPages" @click="state.detailPage++">下一页明细</button></footer>
      </template>
    </section>
    <PresalesTaskDrawer ref="drawer" :open="drawerOpen" :task-id="taskId" :session="session" :options="options" :suspended="suspended" @close="drawerOpen=false" @dirty-change="dirty=$event" @busy-change="busy=$event" @changed="load" />
  </div>
</template>

<style scoped>
.as-workload-page{display:flex;flex-direction:column;gap:16px;min-width:0;}
.as-workload-filters{display:grid;grid-template-columns:110px 110px 110px minmax(180px,1fr) minmax(180px,1fr);gap:10px;align-items:center;}
.as-workload-metrics{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));margin:0;border:1px solid var(--as-border);border-radius:8px;background:var(--as-panel);}
.as-workload-metrics>div{padding:16px;border-right:1px solid var(--as-border);}
.as-workload-metrics>div:last-child{border:0;}
.as-workload-metrics dt,.as-workload-note{color:var(--as-muted);font-size:12px;}
.as-workload-metrics dd{margin:8px 0 0;font-size:24px;font-weight:650;font-variant-numeric:tabular-nums;}
.as-workload-note{margin:0;line-height:1.6;}
.as-workload-people{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;padding:16px;}
.as-workload-person{display:grid;grid-template-columns:1fr 1fr;gap:14px;padding:16px;border:1px solid var(--as-border);border-radius:8px;background:var(--as-panel);text-align:left;color:var(--as-muted);font-size:13px;}
.as-workload-person:hover,.as-workload-person.is-selected{border-color:var(--as-primary);background:var(--as-soft);}
.as-workload-person-name{font-size:16px;font-weight:650;color:var(--as-text);overflow-wrap:anywhere;}
.as-workload-person strong{color:var(--as-text);margin-left:6px;}
.as-workload-hours{display:flex;justify-content:flex-end;align-items:center;gap:5px;color:var(--as-primary);font-variant-numeric:tabular-nums;}
.as-workload-hours svg{width:16px;height:16px;}
.as-workload-person-rate{grid-column:1/-1;}
.as-workload-person progress::-webkit-progress-bar{background:var(--as-border);border-radius:4px;}
.as-workload-person progress::-webkit-progress-value{background:var(--as-primary);border-radius:4px;}
.as-workload-person progress::-moz-progress-bar{background:var(--as-primary);}
.as-workload-person progress{appearance:none;border:0;border-radius:4px;background:var(--as-border);display:block;width:100%;height:5px;margin-top:8px;accent-color:var(--as-primary);}
.as-workload-pagination{display:flex;justify-content:flex-end;align-items:center;gap:8px;padding:12px 16px;border-top:1px solid var(--as-border);}
.as-workload-pagination>span{margin-right:auto;color:var(--as-muted);font-size:12px;}
.as-workload-table{max-width:100%;overflow:auto;}
.as-workload-table table{min-width:760px;width:100%;}
.as-workload-table caption{text-align:left;padding:16px;font-weight:650;}
.as-workload-table :is(th,td){padding:12px 14px;}
.as-workload-empty{padding:32px;text-align:center;color:var(--as-muted);font-size:13px;}
.as-task-text-button{border:0;background:transparent;color:var(--as-primary);text-align:left;padding:4px;}
@media(max-width:1180px){.as-workload-people{grid-template-columns:repeat(2,minmax(0,1fr));}.as-workload-filters{grid-template-columns:repeat(3,minmax(0,1fr));}.as-workload-metrics{grid-template-columns:repeat(3,minmax(0,1fr));}.as-workload-metrics>div:nth-child(3){border-right:0;}}
</style>
