<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { Download, Printer, RotateCcw } from '@lucide/vue';
import { loginSessionIdentityKey } from "@platform-ui";
import { PresalesSelect as PlatformSelect } from "@/presalesSelects";
import { apiGet } from '@/api';
import { presentNumber } from '@/presalesProjectDetail';
import { shanghaiDate } from '@/presalesTasksApi';
import { tableScrollEvents, tableClick, downloadCsv } from '@/presalesTableScroll';
import ListPagination from '@/components/ListPagination.vue';

const props=defineProps({session:Object,active:Boolean,refreshKey:Number});
const emit=defineEmits(['open-project']);
const currentYear=Number(shanghaiDate().slice(0,4));
const year=ref(currentYear),search=ref(''),appliedSearch=ref(''),page=ref(1),pageSize=ref(20);
const projects=ref(null),report=ref(null),loading=ref(false),projectError=ref(''),reportError=ref(''),unavailable=ref(false);
const identity=computed(()=>loginSessionIdentityKey(props.session));
const years=computed(()=>Array.from({length:7},(_,i)=>({value:String(currentYear-3+i),label:`${currentYear-3+i} 年`})));
const roles=['空间设计','建模','渲染','视频','施工图','强弱电图纸','视觉设计'];
const monthlyHeaders=['月份','项目数','项目金额（万元）','任务数','已完成','完成率','工时（h）'];
const monthlyRows=computed(()=>report.value?[...report.value.items,{...report.value.summary,month:'合计'}]:[]);
const metrics=computed(()=>[
  ['关联项目',projects.value?.summary?.count,'个'],
  ['项目总面积',presentNumber(projects.value?.summary?.totalArea),'㎡'],
  ['设计总面积',presentNumber(projects.value?.summary?.designArea),'㎡'],
  ['绩效面积','未接入','计分㎡'],
]);
let sequence=0,disposed=false,timer,restoring=false;
function restore(){
  restoring=true;const q=new URLSearchParams(location.search),y=Number(q.get('outputYear'));
  year.value=Number.isInteger(y)&&y>=currentYear-3&&y<=currentYear+3?y:currentYear;
  search.value=appliedSearch.value=q.get('outputSearch')||'';
  page.value=Math.max(1,Math.min(100000,Number(q.get('outputPage'))||1));
  pageSize.value=[20,50,100].includes(Number(q.get('outputPageSize')))?Number(q.get('outputPageSize')):20;restoring=false;
}
function writeUrl(){
  const url=new URL(location.href);
  for(const [key,value] of Object.entries({outputYear:year.value===currentYear?'':year.value,outputSearch:appliedSearch.value,outputPage:page.value===1?'':page.value,outputPageSize:pageSize.value===20?'':pageSize.value})){
    if(value)url.searchParams.set(key,String(value));else url.searchParams.delete(key);
  }
  history.replaceState(history.state,'',url);
}
restore();
async function load(){
  if(!props.active||disposed)return;
  const seq=++sequence,who=identity.value,selectedYear=year.value;
  loading.value=true;projectError.value=reportError.value='';projects.value=report.value=null;unavailable.value=false;
  const results=await Promise.allSettled([
    apiGet('/api/after-sales-2/presales/project-query',{groupBy:'all',nameSearch:appliedSearch.value,startedFrom:`${selectedYear}-01-01`,startedTo:`${selectedYear}-12-31`,page:page.value,pageSize:pageSize.value}),
    apiGet('/api/after-sales-2/presales/reports/monthly',{year:selectedYear}),
  ]);
  if(disposed||seq!==sequence||who!==identity.value||!props.active)return;
  const [projectResult,reportResult]=results;
  if(projectResult.status==='fulfilled'){
    const value=projectResult.value;
    if(Array.isArray(value.items)&&value.summary){projects.value=value;page.value=value.page||1;}
    else projectError.value='项目面积明细返回不完整，请重试。';
  }else projectError.value=projectResult.reason.message||'项目面积明细读取失败';
  if(reportResult.status==='fulfilled'){
    const value=reportResult.value;
    if(value.year===selectedYear&&Array.isArray(value.items)&&value.items.length===12&&value.summary&&value.hoursDateBasis==='workDate'&&value.taskDateBasis==='plannedStartDate')report.value=value;
    else {unavailable.value=true;reportError.value='年度月报尚未接入。';}
  }else{
    unavailable.value=Number(reportResult.reason.status)===404;
    reportError.value=unavailable.value?'年度月报尚未接入。':reportResult.reason.message||'年度月报读取失败';
  }
  loading.value=false;writeUrl();
  schedulePoll();
}
function schedulePoll(){clearTimeout(timer);if(!props.active||disposed)return;timer=setTimeout(()=>{if(document.hidden||loading.value)schedulePoll();else void load();},projects.value?.crmSyncing||report.value?.crmSyncing?4000:30000);}
function refreshVisible(){if(props.active&&!document.hidden&&!loading.value)void load();}
function query(){appliedSearch.value=search.value.trim();page.value=1;writeUrl();void load();}
function changePage(value){page.value=value;writeUrl();void load();}
function monthlyCells(row){return [row.month==='合计'?'合计':`${year.value} 年 ${row.month} 月`,row.projectCount,presentNumber(row.projectAmount,10000)||'未填写',row.taskCount,row.completedCount,`${row.completionRate}%`,row.actualHours];}
function exportMonthly(){if(report.value)downloadCsv(`${year.value}年度月报.csv`,monthlyHeaders,monthlyRows.value.map(monthlyCells));}
function exportAreas(){if(!projects.value)return;downloadCsv(`${year.value}项目面积明细-第${page.value}页.csv`,['项目名称','项目总面积（㎡）','设计面积（㎡）','难度','难度系数','最终设计阶段','设计阶段系数','项目结果','项目结果系数','绩效面积','核算状态'],projects.value.items.map(p=>[p.name,p.totalArea,p.designArea,'','','','','','','','核算未接入']));}
function printReport(){
  const target=window.open('','_blank','width=1100,height=800');if(!target)return;
  target.document.title=`${year.value} 年度项目报表`;
  const style=target.document.createElement('style');style.textContent='body{font:13px sans-serif;color:#0f172a;padding:24px}table{width:100%;border-collapse:collapse}th,td{border:1px solid #cbd5e1;padding:10px;text-align:right}th:first-child{text-align:left}@page{size:A4 landscape;margin:12mm}';target.document.head.append(style);
  const heading=target.document.createElement('h1');heading.textContent=`${year.value} 年度月度项目报表`;target.document.body.append(heading);
  const table=document.querySelector('table[aria-label="年度月度项目报表"]');if(table)target.document.body.append(table.cloneNode(true));
  const note=target.document.createElement('p');note.textContent='项目按启动日期，任务按计划开始日期，工时按实际工作日期归集。项目金额单位：万元；工时单位：小时。';target.document.body.append(note);target.document.close();target.focus();target.print();
}
watch(year,()=>{if(!restoring){page.value=1;writeUrl();void load();}},{flush:"sync"});
watch(pageSize,()=>{if(!restoring){page.value=1;writeUrl();void load();}},{flush:"sync"});
watch(()=>[props.active,props.refreshKey,identity.value],()=>{sequence++;clearTimeout(timer);loading.value=false;projects.value=report.value=null;if(props.active)void load();},{immediate:true});
function popstate(){if(props.active){restore();void load();}}
window.addEventListener('popstate',popstate);window.addEventListener('focus',refreshVisible);document.addEventListener('visibilitychange',refreshVisible);
onBeforeUnmount(()=>{disposed=true;sequence++;clearTimeout(timer);window.removeEventListener('popstate',popstate);window.removeEventListener('focus',refreshVisible);document.removeEventListener('visibilitychange',refreshVisible);});
</script>

<template>
  <div class="as-page as-output-page" :aria-busy="loading">
    <header class="as-output-heading"><div><h1>产值分析</h1><p>年度项目报表 · 设计面积与岗位计分</p></div><div class="as-output-actions"><button type="button" class="as-button as-button--secondary" :disabled="loading" @click="load"><RotateCcw />刷新</button><button type="button" class="as-button as-button--secondary" :disabled="!report || loading" @click="printReport"><Printer />打印报表</button><button type="button" class="as-button as-button--secondary" :disabled="!report || loading" @click="exportMonthly"><Download />导出年度月报</button></div></header>
    <form class="as-output-filters" @submit.prevent="query"><label><span>报表年份</span><PlatformSelect :model-value="String(year)" :options="years" aria-label="产值报表年份" @update:model-value="year=Number($event)" /></label><label><span>项目名称</span><input v-model="search" type="search" aria-label="搜索面积计分项目" maxlength="200" placeholder="输入项目名称关键词"></label><button type="submit" class="as-button as-button--primary" :disabled="loading">查询项目</button></form>
    <dl class="as-output-metrics"><div v-for="[label,value,unit] in metrics" :key="label"><dt>{{ label }}</dt><dd>{{ value===null || value===undefined || value==='' ? '—' : value }}<small>{{ unit }}</small></dd><span v-if="label==='绩效面积'">核算规则未接入</span></div></dl>
    <p class="as-output-note">项目面积来自已填写的项目资料。难度、阶段、结果系数及岗位计分尚未接入，暂不计算绩效面积。</p>
    <p v-if="projects && !Object.hasOwn(projects.summary,'knownTotalAreaCount')" class="as-output-note" role="status">面积汇总尚未接入；下方项目明细可查看已填写面积。</p>
    <section class="as-panel as-output-section" aria-labelledby="as-output-month-title"><header class="as-output-section-head"><div><h2 id="as-output-month-title">{{ year }} 年度月度项目报表</h2><p>项目按启动日期、任务按计划开始日期、工时按实际工作日期归集；完成率按任务当前状态计算。</p></div><span>项目金额单位：万元</span></header>
      <p v-if="loading" role="status" class="as-output-empty">正在读取年度月报…</p>
      <p v-else-if="reportError" :role="unavailable?'status':'alert'" class="as-output-empty">{{ reportError }} <button type="button" class="as-task-text-button" @click="load">重新读取</button></p>
      <template v-else-if="report"><p v-if="report.crmSyncError" role="alert" class="as-project-view-error">{{ report.crmSyncError }}；仅汇总当前仍有权查看的项目。</p><div class="as-output-table" tabindex="0" role="region" aria-label="年度月报，可横向滚动" v-on="tableScrollEvents" @click.capture="tableClick"><table aria-label="年度月度项目报表"><thead><tr><th v-for="label in monthlyHeaders" :key="label" scope="col">{{ label }}</th></tr></thead><tbody><tr v-for="row in monthlyRows" :key="row.month" :class="{'is-total':row.month==='合计'}"><th scope="row">{{ monthlyCells(row)[0] }}</th><td v-for="(value,index) in monthlyCells(row).slice(1)" :key="index">{{ value }}</td></tr></tbody></table></div><p class="as-output-note">另有 {{ report.unplannedCount }} 项未排期任务不计入月度任务数，其本期有效工时仍按工作日期计入。月报沿用经营统计的项目范围；下方明细沿用项目管理的项目范围。</p></template>
    </section>
    <section class="as-panel as-output-section" aria-labelledby="as-output-area-title"><header class="as-output-section-head"><div><h2 id="as-output-area-title">项目面积计分明细</h2><p>{{ year }} 年启动的项目 · 向右滚动查看各岗位计分 · 计分面积与金额分别统计</p></div><button type="button" class="as-button as-button--secondary" :disabled="!projects || loading" @click="exportAreas">导出本页面积明细</button></header>
      <p v-if="projectError" role="alert" class="as-project-view-error">{{ projectError }} <button type="button" class="as-task-text-button" @click="load">重试</button></p>
      <p v-if="projects?.crmSyncError" role="alert" class="as-project-view-error">{{ projects.crmSyncError }}</p>
      <p v-if="loading" class="as-output-empty" role="status">正在读取项目面积…</p>
      <template v-else-if="projects"><div class="as-output-table as-output-area-table" tabindex="0" role="region" aria-label="岗位计分面积明细，可横向滚动" v-on="tableScrollEvents" @click.capture="tableClick"><table aria-label="项目面积计分明细"><thead><tr><th scope="col">项目名称</th><th scope="col">项目总面积（㎡）</th><th scope="col">设计面积（㎡）</th><th scope="col">难度</th><th scope="col">难度系数</th><th scope="col">最终设计阶段</th><th scope="col">设计阶段系数</th><th scope="col">项目结果</th><th scope="col">项目结果系数</th><th scope="col">绩效面积</th><template v-for="role in roles" :key="role"><th scope="col">{{ role }}</th><th scope="col">岗位计分面积 · {{ role }}</th></template></tr></thead><tbody><tr v-for="project in projects.items" :key="project.id"><th scope="row"><button type="button" class="as-task-text-button" @click="emit('open-project',project.id)">{{ project.name }}</button></th><td>{{ presentNumber(project.totalArea) || '—' }}</td><td>{{ presentNumber(project.designArea) || '—' }}</td><td v-for="n in 7" :key="n" class="as-output-unavailable">未接入</td><template v-for="role in roles" :key="role"><td class="as-output-unavailable">未接入</td><td class="as-output-unavailable">未接入</td></template></tr><tr v-if="!projects.items.length"><td colspan="24" class="as-output-empty">本年度暂无符合条件的项目</td></tr></tbody></table></div><ListPagination :page="page" :page-size="pageSize" :total="projects.total" :total-pages="projects.totalPages" :loading="loading" label="面积计分项目分页" @change="changePage" @update:page-size="pageSize=$event" /></template>
    </section>
    <section class="as-panel as-output-section" aria-labelledby="as-output-person-title"><header class="as-output-section-head"><div><h2 id="as-output-person-title">个人岗位计分汇总</h2><p>按核算岗位和有效人员归集计分面积</p></div></header><p class="as-output-empty" role="status">岗位权重、人员分配与核算确认记录尚未接入。现有任务和工时可在“人员工作量”中查看。</p></section>
  </div>
</template>

<style scoped>
.as-output-page { display:grid;gap:16px;min-width:0; }
.as-output-heading,.as-output-actions,.as-output-section-head { display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap; }
.as-output-heading h1 { margin:0;font-size:24px; }.as-output-heading p,.as-output-section-head p { margin:8px 0 0;font-size:13px;color:var(--as-muted);line-height:1.6; }
.as-output-filters { display:flex;align-items:end;gap:14px;flex-wrap:wrap;border:1px solid var(--as-border);border-radius:8px;background:var(--as-panel);padding:16px; }
.as-output-filters label { display:grid;gap:8px;font-size:12px;color:var(--as-muted);min-width:150px; }.as-output-filters input { height:36px;border:1px solid var(--as-border);border-radius:6px;padding:8px 10px;background:var(--as-panel);color:var(--as-text); }
.as-output-metrics { display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:0; }.as-output-metrics>div { border:1px solid var(--as-border);border-radius:8px;padding:18px;background:var(--as-panel); }.as-output-metrics dt,.as-output-metrics span { font-size:12px;color:var(--as-muted); }.as-output-metrics dd { margin:12px 0 6px;font-size:26px;font-weight:650; font-variant-numeric:tabular-nums; }.as-output-metrics small { margin-left:6px;font-size:12px;font-weight:400;color:var(--as-muted); }
.as-output-note { margin:0;color:var(--as-muted);font-size:12px;line-height:1.7; }.as-output-section { min-width:0;overflow:hidden; }.as-output-section-head { padding:18px; }.as-output-section-head h2 { margin:0;border-left:3px solid var(--as-primary);padding-left:10px;font-size:16px; }.as-output-section-head>span { font-size:12px;color:var(--as-muted); }.as-output-section>.as-output-note { padding:14px 18px; }
.as-output-table { max-width:100%;overflow:auto;scrollbar-width:thin; }.as-output-table table { border-collapse:collapse;width:100%;min-width:760px;font-size:13px;text-align:right;font-variant-numeric:tabular-nums; }.as-output-table th,.as-output-table td { padding:13px 16px;border-bottom:1px solid var(--as-border);white-space:nowrap; }.as-output-table thead th { background:var(--as-soft);color:var(--as-muted);font-weight:500; }.as-output-table th:first-child { text-align:left; }.as-output-table tbody th { font-weight:400; }.as-output-table .is-total { background:var(--as-soft);font-weight:650; }.as-output-area-table table { min-width:3000px; }.as-output-area-table th:first-child { position:sticky;left:0;z-index:1;width:240px;min-width:240px;max-width:300px;background:var(--as-panel);white-space:normal;overflow-wrap:anywhere;box-shadow:2px 0 3px rgb(15 23 42 / 4%); }.as-output-area-table thead th:first-child { background:var(--as-soft); }.as-output-area-table :is(td,th):not(:first-child) { min-width:112px; }.as-output-unavailable { color:var(--as-muted);font-size:12px; }.as-output-empty { padding:28px 18px;color:var(--as-muted);font-size:13px;text-align:center;line-height:1.7; }
@media (max-width:1180px) { .as-output-metrics { grid-template-columns:repeat(2,minmax(0,1fr)); } }
@media print { .as-output-actions,.as-output-filters,button { display:none!important; }.as-output-table { overflow:visible; }.as-output-area-table { overflow:hidden; }.as-output-page { color:#000; } }
</style>
