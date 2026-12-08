<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import { Download, Plus, Search } from "@lucide/vue";
import { PlatformDatePicker, PlatformSearchSelect, PlatformSelect, loginSessionIdentityKey } from "@platform-ui";
import { apiFetchRaw, apiGet } from "@/api";
import ListPagination from "@/components/ListPagination.vue";
import ProjectName from "@/components/ProjectName.vue";

const props = defineProps({ session: Object, active: Boolean, refreshKey: Number, blocked: Boolean });
const emit = defineEmits(["open", "create"]);
const endpoint = "/api/after-sales/presales/project-query";
const modes = [["all","全部项目"],["nature","按项目性质"],["stage","按项目阶段分"],["sales","按销售分"],["design","按设计负责人"]];
const keys = ["nameSearch","personSearch","nature","nodeKey","crmStage","startedFrom","startedTo","taskStatus"];
const empty = () => Object.fromEntries(keys.map(key => [key, ""]));
const draft = reactive(empty()), applied = ref(empty()), mode = ref("all"), data = ref(null), options = ref(null);
const loading = ref(false), exporting = ref(false), error = ref(""), queryError = ref(""), pageSize = ref(20), page = ref(1), groupPage = ref(1);
const groupPages = ref({});
const groupBusy = reactive({}), groupErrors = reactive({});
const identity = computed(() => loginSessionIdentityKey(props.session));
const now = ref(Date.now());
let sequence = 0, timer = null, disposed = false;
const pageGroups = computed(() => mode.value === "all" ? [{key:"all",label:"项目列表",...data.value}] : data.value?.groups || []);
const natureOptions = computed(() => [{value:"",label:"全部性质"},...(options.value?.natures || []).map(value=>({value,label:value}))]);
const nodeOptions = computed(() => [{value:"",label:"全部节点"},...(options.value?.nodes || [])]);
const crmOptions = computed(() => [{value:"",label:"全部阶段"},...(options.value?.crmStages || []).map(value=>({value,label:value})),{value:"__empty__",label:"无 CRM 阶段"}]);
const taskOptions = computed(() => [{value:"",label:"全部状态"},...(options.value?.taskStatuses || [])]);
const amount = value => value == null ? "未填写" : new Intl.NumberFormat("zh-CN",{maximumFractionDigits:2}).format(Number(value)/10000);
const names = rows => (rows || []).map(row=>row.name).join("、") || "未分派";
function params(extra={}) { return {...applied.value,groupBy:mode.value,page:page.value,pageSize:pageSize.value,groupPage:groupPage.value,...(Object.keys(groupPages.value).length ? {groupPages:JSON.stringify(groupPages.value)} : {}),...extra}; }
function writeUrl() {
  const url = new URL(location.href);
  for (const key of [...keys,"groupBy","page","pageSize","groupPage","groupPages"]) url.searchParams.delete("projectQuery_"+key);
  for (const [key,value] of Object.entries(params())) if (value && !(["page","groupPage"].includes(key)&&value===1) && !(key==="pageSize"&&value===20) && !(key==="groupBy"&&value==="all")) url.searchParams.set("projectQuery_"+key,String(value));
  // Old column filters must not invisibly narrow the redesigned query.
  for (const key of ["search","customerSearch","ownerSearch","designOwnerSearch","solutionOwnerSearch","stage","crmStage","province","page","pageSize"]) url.searchParams.delete(key);
  history.replaceState(history.state,"",url);
}
function readUrl() {
  const search = new URLSearchParams(location.search), values = empty();
  keys.forEach(key => values[key]=search.get("projectQuery_"+key)||"");
  if (!search.has("projectQuery_nameSearch")) values.nameSearch=search.get("nameSearch") || search.get("search") || "";
  try {
    const parsed=JSON.parse(search.get("projectQuery_groupPages")||"{}");
    groupPages.value=parsed && typeof parsed==="object" && !Array.isArray(parsed) ? Object.fromEntries(Object.entries(parsed).filter(([key,value])=>key.length<=200 && Number.isInteger(value) && value>0).slice(0,10)) : {};
  } catch { groupPages.value={}; }
  Object.assign(draft,values); applied.value={...values};
  mode.value=modes.some(([value])=>value===search.get("projectQuery_groupBy"))?search.get("projectQuery_groupBy"):"all";
  page.value=Math.max(1,Number(search.get("projectQuery_page"))||1);
  groupPage.value=Math.max(1,Number(search.get("projectQuery_groupPage"))||1);
  pageSize.value=[20,50,100].includes(Number(search.get("projectQuery_pageSize")))?Number(search.get("projectQuery_pageSize")):20;
}
async function load({silent=false}={}) {
  clearTimeout(timer);
  if (!props.active || props.blocked || disposed) return;
  const seq=++sequence, who=identity.value;
  if (!silent) loading.value=true;
  error.value="";
  try {
    const result=await apiGet(endpoint,params());
    if(seq!==sequence || who!==identity.value || !props.active || disposed) return;
    if(!result.options || !Array.isArray(result.items)) throw new Error("项目查询接口尚未更新，请完成后端更新后重试。");
    now.value=Date.now(); data.value=result; options.value=result.options; page.value=result.page; groupPage.value=result.groupPage||1;
    Object.keys(groupBusy).forEach(key=>delete groupBusy[key]);
    Object.keys(groupErrors).forEach(key=>delete groupErrors[key]);
    writeUrl();
  } catch(reason) {
    if(seq===sequence && who===identity.value) { data.value=null; error.value=Number(reason.status)===404 ? "项目查询接口尚未更新，暂时无法查询。" : reason.message || "项目查询失败，请重试。"; }
  } finally {
    if(seq===sequence) {
      loading.value=false;
      if(props.active && !disposed) timer=setTimeout(()=>{ if(!document.hidden) void load({silent:true}); else schedule(); },data.value?.crmSyncing?1800:30000);
    }
  }
}
function schedule() { clearTimeout(timer); if(props.active && !disposed) timer=setTimeout(()=>{if(!document.hidden) void load({silent:true});else schedule();},30000); }
function search(nextMode = mode.value) {
  if (props.blocked) return;
  if(draft.startedFrom && draft.startedTo && draft.startedFrom>draft.startedTo) {queryError.value="启动时间止不得早于启动时间起";return;}
  queryError.value=""; mode.value=nextMode; applied.value=Object.fromEntries(keys.map(key=>[key,draft[key].trim()])); page.value=groupPage.value=1;groupPages.value={};writeUrl();void load();
}
function reset() { Object.assign(draft,empty()); search(); }
function changeMode(value) { if(props.blocked) return; search(value); }
function selectFilter(key, value) { draft[key]=value; search(); }
async function changeGroupPage(group,next) {
  if(group.key==="all") {page.value=next;writeUrl();void load();return;}
  const seq=sequence,who=identity.value;
  groupBusy[group.key]=true;groupErrors[group.key]="";
  try {
    const result=await apiGet(endpoint,params({groupKey:group.key,page:next}));
    if(seq===sequence && who===identity.value && !disposed && props.active) { Object.assign(group,{items:result.items,page:result.page,total:result.total,totalPages:result.totalPages}); groupPages.value={...groupPages.value,[group.key]:result.page}; writeUrl(); }
  } catch(reason) {if(seq===sequence) groupErrors[group.key]=reason.message||"分组读取失败，请重试";}
  finally {if(seq===sequence) groupBusy[group.key]=false;}
}
async function exportRows() {
  if(exporting.value || props.blocked) return;
  exporting.value=true;const who=identity.value;
  try {
    const response=await apiFetchRaw(endpoint,{},params({export:"csv"}));
    const blob=await response.blob();if(who!==identity.value || disposed)return;
    const url=URL.createObjectURL(blob), link=document.createElement("a");link.href=url;link.download="售前项目.csv";link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  } catch(reason) {error.value=reason.message||"导出失败，请重试";}
  finally {exporting.value=false;}
}
function popstate() {readUrl();void load();}
function visible() {if(!document.hidden && props.active) void load({silent:true});}
readUrl();
watch(()=>[props.active,props.refreshKey,props.blocked],()=>{
  if(props.active && !props.blocked) void load();
  else {sequence++;loading.value=false;clearTimeout(timer);}
},{immediate:true});
watch(identity,()=>{sequence++;data.value=null;options.value=null;Object.assign(draft,empty());applied.value=empty();page.value=groupPage.value=1;groupPages.value={};void load();});
watch(pageSize,()=>{page.value=groupPage.value=1;groupPages.value={};writeUrl();void load();});
window.addEventListener("popstate",popstate);document.addEventListener("visibilitychange",visible);
onBeforeUnmount(()=>{disposed=true;sequence++;clearTimeout(timer);window.removeEventListener("popstate",popstate);document.removeEventListener("visibilitychange",visible);});
</script>

<template>
  <div class="as-presales-query">
    <header class="as-presales-query-heading"><div><h2>项目管理</h2><p>全部项目 · 按项目性质 / 阶段 / 销售 / 设计负责人筛选</p></div><div><button type="button" class="as-button as-button--secondary" :disabled="!data || loading || exporting || blocked" @click="exportRows"><Download />{{ exporting ? '正在导出…' : '导出数据' }}</button><button type="button" class="as-button as-button--primary" :disabled="blocked" @click="emit('create')"><Plus />新建项目</button></div></header>
    <section class="as-presales-query-filters" aria-label="项目查询条件">
      <nav class="as-presales-query-modes" aria-label="项目分组方式"><button v-for="[value,label] in modes" :key="value" type="button" class="as-button" :class="mode===value?'as-button--primary':'as-button--secondary'" :aria-pressed="mode===value" :disabled="blocked" @click="changeMode(value)">{{ label }}</button></nav>
      <form @submit.prevent="search()"><div class="as-presales-query-fields">
        <label><span>搜索项目名称</span><input v-model="draft.nameSearch" type="search" aria-label="搜索项目名称" placeholder="输入项目名称关键词" maxlength="200" :disabled="blocked"></label>
        <label><span>搜索人名</span><input v-model="draft.personSearch" type="search" aria-label="搜索人名" placeholder="输入人员姓名" maxlength="200" :disabled="blocked"></label>
        <div><label>项目性质</label><PlatformSelect :model-value="draft.nature" @update:model-value="selectFilter('nature', $event)" :options="natureOptions" aria-label="项目性质" size="form" :disabled="blocked || !options" /></div>
        <div><label>流程节点</label><PlatformSearchSelect :model-value="draft.nodeKey" @update:model-value="selectFilter('nodeKey', $event)" :options="nodeOptions" aria-label="流程节点" size="form" :disabled="blocked || !options" /></div>
        <div><label>CRM 阶段</label><PlatformSelect :model-value="draft.crmStage" @update:model-value="selectFilter('crmStage', $event)" :options="crmOptions" aria-label="CRM 阶段" size="form" :disabled="blocked || !options" /></div>
        <div><label>启动时间起</label><PlatformDatePicker :model-value="draft.startedFrom" @update:model-value="selectFilter('startedFrom', $event)" aria-label="启动时间起" :max="draft.startedTo" :disabled="blocked" /></div>
        <div><label>启动时间止</label><PlatformDatePicker :model-value="draft.startedTo" @update:model-value="selectFilter('startedTo', $event)" aria-label="启动时间止" :min="draft.startedFrom" :disabled="blocked" /></div>
        <div><label>任务状态</label><PlatformSelect :model-value="draft.taskStatus" @update:model-value="selectFilter('taskStatus', $event)" :options="taskOptions" aria-label="任务状态" size="form" :disabled="blocked || !options" /></div>
      </div><p v-if="queryError" role="alert" class="as-query-error">{{ queryError }}</p><div class="as-presales-query-actions"><button type="submit" class="as-button as-button--primary" :disabled="loading || blocked"><Search />查询</button><button type="button" class="as-button as-button--secondary" :disabled="blocked" @click="reset">重置</button></div></form>
    </section>
    <p v-if="error" class="as-query-error" role="alert">{{ error }} <button type="button" class="as-button as-button--secondary" @click="load()">重试</button></p>
    <p v-if="data?.crmSyncError" role="alert" class="as-query-error">{{ data.crmSyncError }}；仅显示仍有权限访问的项目。</p>
    <p v-if="data?.crmSyncing" role="status">正在后台同步 CRM 项目…</p>
    <p v-if="loading" role="status">正在查询项目…</p>
    <p v-if="data && !loading && !data.summary.count" role="status">没有符合条件的项目</p>
    <template v-if="data && !loading">
      <p v-if="mode!=='all' && data.summary.count" class="as-presales-query-summary" role="status">共 {{ data.summary.count }} 个项目 · 合计 {{ amount(data.summary.amount) }}{{ data.summary.amount == null ? '' : ' 万元' }}。多性质或多人项目按所属分组分别展示，总项目数去重。</p>
      <section v-for="group in pageGroups" :key="group.key" class="as-presales-query-results" :aria-label="group.label">
        <header><h3>{{ group.label }}</h3><span>{{ group.total }} 个项目<span v-if="mode!=='all'"> · 合计 {{ amount(group.amount) }}{{ group.amount == null ? '' : ' 万元' }}</span></span></header>
        <div class="as-presales-query-table" tabindex="0" :aria-label="group.label+'项目表格'"><table><thead><tr><th>项目名称</th><th>客户名称</th><th>项目性质</th><th>当前节点</th><th>CRM 阶段</th><th>启动时间</th><th>销售负责人</th><th>设计负责人</th><th>方案负责人</th><th>金额（万元）</th><th>任务</th><th>操作</th></tr></thead>
        <tbody><tr v-for="item in group.items" :key="item.id"><td><button type="button" class="as-presales-query-link" :disabled="blocked" @click="emit('open',item.id)"><ProjectName :name="item.name" :created-at="item.crmCreatedAt" :now="now" /></button></td><td>{{ item.customer || '未填写' }}</td><td><span v-for="nature in item.natures" :key="nature" class="as-presales-query-tag">{{ nature }}</span><span v-if="!item.natures.length">未填写</span></td><td>{{ item.latestStage }}</td><td><span v-if="item.crmStage" class="as-presales-query-tag as-presales-query-stage">{{ item.crmStage }}</span><span v-else>—</span></td><td>{{ item.startedAt }}</td><td>{{ item.ownerName || '未分派' }}</td><td>{{ names(item.designOwners) }}</td><td>{{ names(item.solutionOwners) }}</td><td class="as-query-number">{{ amount(item.amount) }}</td><td :aria-label="`已完成 ${item.completedTaskCount} 项，共 ${item.taskCount} 项任务`">{{ item.completedTaskCount }}/{{ item.taskCount }}</td><td><button type="button" class="as-presales-query-link" :disabled="blocked" @click="emit('open',item.id)">查看</button></td></tr></tbody></table></div>
        <p v-if="groupErrors[group.key]" role="alert" class="as-query-error">{{ groupErrors[group.key] }} <button type="button" @click="changeGroupPage(group,group.page)">重试</button></p>
        <ListPagination :page="group.page" :page-size="pageSize" :total="group.total" :total-pages="group.totalPages" :loading="loading || groupBusy[group.key]" :label="group.label+'分页'" @change="changeGroupPage(group,$event)" @update:page-size="pageSize=$event" />
      </section>
      <nav v-if="mode!=='all' && data.groupTotalPages>1" class="as-presales-query-actions" aria-label="分组分页"><button type="button" class="as-button as-button--secondary" :disabled="groupPage<=1" @click="groupPage--;groupPages={};writeUrl();load()">上一组</button><span>{{ groupPage }} / {{ data.groupTotalPages }}</span><button type="button" class="as-button as-button--secondary" :disabled="groupPage>=data.groupTotalPages" @click="groupPage++;groupPages={};writeUrl();load()">下一组</button></nav>
    </template>
  </div>
</template>

<style scoped>
.as-presales-query { --query-gap:16px; display:flex; flex-direction:column; gap:var(--query-gap); min-width:0; color:var(--as-text); }
.as-presales-query-heading,.as-presales-query-heading > div:last-child,.as-presales-query-results > header { display:flex; align-items:center; justify-content:space-between; gap:12px; }
.as-presales-query-heading h2 { margin:0; font-size:24px; }.as-presales-query-heading p { margin:8px 0 0; color:var(--as-muted); font-size:13px; }
.as-presales-query-filters,.as-presales-query-results { padding:20px; border:1px solid var(--as-border); border-radius:12px; background:var(--as-panel); box-shadow:0 1px 2px rgb(15 23 42 / 4%); min-width:0; }
.as-presales-query-modes { display:flex; flex-wrap:wrap; gap:8px; margin-bottom:20px; }
.as-presales-query-fields { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:16px 12px; }
.as-presales-query-fields > :is(label,div) { min-width:0; display:flex; flex-direction:column; gap:8px; font-size:12px; color:var(--as-muted); }
.as-presales-query-fields input { min-width:0; width:100%; height:36px; border:1px solid var(--as-border); border-radius:8px; padding:8px 10px; color:var(--as-text); background:var(--as-panel); font-size:14px; }
.as-presales-query-fields input:focus-visible { outline:2px solid var(--as-primary); outline-offset:1px; }
.as-presales-query-actions { display:flex; align-items:center; gap:8px; margin-top:16px; }
.as-presales-query-results > header { margin-bottom:16px; }.as-presales-query-results h3 { margin:0; border-left:3px solid var(--as-primary); padding-left:9px; font-size:16px; }.as-presales-query-results header > span,.as-presales-query-summary { color:var(--as-muted); font-size:12px; }
.as-presales-query-table { overflow:auto; min-width:0; max-height:650px; }.as-presales-query-table table { width:100%; border-collapse:collapse; font-size:13px; text-align:left; }.as-presales-query-table th { background:var(--as-soft); color:var(--as-muted); position:sticky; top:0; z-index:1; font-weight:500; white-space:nowrap; }.as-presales-query-table :is(th,td) { padding:12px 10px; border-bottom:1px solid var(--as-border); min-width:90px; }.as-presales-query-table :is(th,td):first-child { min-width:260px; max-width:360px; }.as-presales-query-table td { overflow-wrap:anywhere; }.as-presales-query-table tbody tr:hover { background:#f8fbff; }
.as-presales-query-link { border:0; padding:0; background:transparent; color:var(--as-primary); text-align:left; font:inherit; cursor:pointer; }.as-presales-query-link:focus-visible { outline:2px solid var(--as-primary); outline-offset:3px; }.as-presales-query-tag { display:inline-block; padding:4px 7px; margin:2px; border-radius:6px; color:#1d4ed8; background:#eff6ff; white-space:nowrap; }.as-presales-query-stage { color:#047857; background:#ecfdf5; }.as-query-number { text-align:right; font-variant-numeric:tabular-nums; }.as-query-error { color:var(--as-danger); font-size:13px; }
@media (min-width:1700px) { .as-presales-query-fields {grid-template-columns:repeat(8,minmax(0,1fr));} }
</style>
