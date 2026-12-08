<script setup>
import { projectLevelLabel } from "@/presalesProjectInfo";
import { interactionPending } from "@/useQuietRefresh";
import { loginSessionPrincipalKey } from "@/features/dingTalkSessionRecovery";
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import { ChevronRight, Download, Search } from "@lucide/vue";
import { loginSessionIdentityKey } from "@platform-ui";
import { PresalesDatePicker as PlatformDatePicker } from "@/presalesSelects";
import { PresalesSearchSelect as PlatformSearchSelect } from "@/presalesSelects";
import { PresalesSelect as PlatformSelect } from "@/presalesSelects";
import { apiFetchRaw, apiGet } from "@/api";
import ListPagination from "@/components/ListPagination.vue";
import { tableScrollEvents, tableClick } from "@/presalesTableScroll";
import ProjectName from "@/components/ProjectName.vue";
import { pushPresalesLocation } from '@/presalesLocation';
import { projectNatureOptions, projectNatures } from '@/presalesProjectNatures';
import { projectDeliveryMonth } from '@/presalesProjectDetail';

const props = defineProps({ session: Object, active: Boolean, refreshKey: Number, blocked: Boolean, platformView: Boolean });
const emit = defineEmits(["open", "create"]);
const endpoint = "/api/after-sales-2/presales/project-query";
const modes = [["all","全部项目"],["nature","按项目性质"],["stage","按项目阶段分"],["sales","按销售分"],["design","按设计负责人"]];
const keys = ["nameSearch","personSearch","nature","nodeKey","crmStage","crmSalesContent","crmSalesContentMatch","startedFrom","startedTo","taskStatus","projectLevel","urgency"];
const empty = () => Object.fromEntries(keys.map(key => [key, ""]));
const draft = reactive(empty()), applied = ref(empty()), mode = ref("all"), data = ref(null), options = ref(null);
const supportedFilters = ref([]);
const loading = ref(false), exporting = ref(false), error = ref(""), queryError = ref(""), pageSize = ref(20), page = ref(1), groupPage = ref(1);
const groupPages = ref({});
const groupBusy = reactive({}), groupErrors = reactive({});
const collapsedGroups = reactive(new Set());
const collapsedModes = reactive(new Set()), expandedGroups = reactive(new Set());
const canonicalGroupKey = key => key.replace(/^(nature:)?nature:(设备类项目|装修)$/,(_,prefix,value)=>(prefix||'')+'nature:'+({'设备类项目':'设备','装修':'工程'}[value]));
const collapseKey = key => `${mode.value}:${key}`;
const groupCollapsed = key => collapsedModes.has(mode.value) ? !expandedGroups.has(collapseKey(key)) : collapsedGroups.has(collapseKey(key));
const groupBodyId = key => `as-presales-query-group-${encodeURIComponent(collapseKey(key))}`;
function toggleGroup(key) {
  if (props.blocked) return;
  const value = collapseKey(key);
  const overrides = collapsedModes.has(mode.value) ? expandedGroups : collapsedGroups;
  if (overrides.has(value)) overrides.delete(value);
  else overrides.add(value);
  writeUrl(true);
}
function toggleAll(collapsed) {
  if (props.blocked || loading.value || !data.value) return;
  for (const set of [collapsedGroups, expandedGroups]) {
    for (const key of set) if (key.startsWith(mode.value + ':')) set.delete(key);
  }
  if (collapsed) collapsedModes.add(mode.value); else collapsedModes.delete(mode.value);
  writeUrl(true);
}
const identity = computed(() => props.platformView ? loginSessionPrincipalKey(props.session) : loginSessionIdentityKey(props.session));
const now = ref(Date.now());
let sequence = 0, timer = null, disposed = false, restoring = false;
const pageGroups = computed(() => mode.value === "all" ? [{key:"all",label:"项目列表",amount:data.value?.summary?.amount,...data.value}] : data.value?.groups || []);
const typeLabel = computed(() => props.platformView ? '项目类型' : '项目性质');
const natureOptions = computed(() => [{value:"",label:props.platformView ? '全部类型' : '全部性质'},...projectNatureOptions.map(value=>({value,label:value}))]);
const salesContentReady = computed(() => supportedFilters.value.includes('crmSalesContent'));
const salesContentItemReady = computed(() => salesContentReady.value && supportedFilters.value.includes('crmSalesContentMatch') && Array.isArray(options.value?.crmSalesContentItems));
const salesContentOptions = computed(() => [{value:'',label:'全部销售内容'},...['工程','家具','设备','布线','集成'].map(value=>({value,label:value}))]);
const legacySalesContent = computed(() => draft.crmSalesContent && !draft.crmSalesContentMatch ? draft.crmSalesContent : '');
const savedSalesContent = computed(() => props.platformView ? draft.crmSalesContent : legacySalesContent.value);
function selectSalesContent(value) {
  draft.crmSalesContentMatch = value ? 'item' : '';
  selectFilter('crmSalesContent', value);
}
function clearSalesContent() { draft.crmSalesContentMatch=''; draft.crmSalesContent=''; search(); }
function openName(event, id) {
  if (props.blocked || event.defaultPrevented || (props.platformView && window.getSelection()?.isCollapsed === false)) return;
  emit('open', id);
}
function openRow(event, id) {
  if (!props.platformView || props.blocked || event.defaultPrevented || event.button !== 0) return;
  if (event.target.closest('button,a,input,select,textarea,summary,[contenteditable],[role="button"]')) return;
  if (window.getSelection()?.isCollapsed === false) return;
  emit('open', id);
}
const salesContent = item => Object.hasOwn(item,'crmSalesContent') ? item.crmSalesContent || '未填写' : '未接入';
const nodeOptions = computed(() => [{value:"",label:"全部节点"},...(options.value?.nodes || [])]);
const crmOptions = computed(() => [{value:"",label:"全部阶段"},...(options.value?.crmStages || []).map(value=>({value,label:value})),{value:"__empty__",label:"无 CRM 阶段"}]);
const taskOptions = computed(() => [{value:"",label:"全部状态"},...(options.value?.taskStatuses || [])]);
const levelOptions = computed(() => [{value:"",label:"全部等级"},...(options.value?.projectLevels || []).map(value=>({value,label:value}))]);
const urgencyOptions = computed(() => [{value:"",label:"全部紧急程度"},...(options.value?.urgencies || []).map(value=>({value,label:value}))]);
const extendedFiltersReady = computed(() => ["projectLevel","urgency"].every(key=>data.value?.supportedFilters?.includes(key)));
const amount = value => value == null ? "未填写" : new Intl.NumberFormat("zh-CN",{maximumFractionDigits:2}).format(Number(value)/10000);
const names = rows => (rows || []).map(row=>row.name).join("、") || "未分派";
function params(extra={}) {
  const savedPages=props.platformView && !data.value?.supportsFlatGroups ? Object.fromEntries(Object.entries(groupPages.value).slice(-10)) : groupPages.value;
  const values={...(props.platformView?{startedAtBasis:"crmSchemePenetration"}:{}),...applied.value,groupBy:mode.value,page:page.value,pageSize:pageSize.value,groupPage:groupPage.value,...(Object.keys(groupPages.value).length ? {groupPages:JSON.stringify(savedPages)} : {}),...extra};
  if(!salesContentReady.value || (values.crmSalesContentMatch && !salesContentItemReady.value)) delete values.crmSalesContent;
  if(!salesContentItemReady.value) delete values.crmSalesContentMatch;
  return values;
}
function writeUrl(push = false) {
  const url = new URL(location.href);
  for (const key of [...keys,"groupBy","page","pageSize","groupPage","groupPages"]) url.searchParams.delete("projectQuery_"+key);
  for (const [key,value] of Object.entries({...params(),...(Object.keys(groupPages.value).length?{groupPages:JSON.stringify(groupPages.value)}:{}),crmSalesContent:applied.value.crmSalesContent,crmSalesContentMatch:applied.value.crmSalesContentMatch})) if (value && !(["page","groupPage"].includes(key)&&value===1) && !(key==="pageSize"&&value===20) && !(key==="groupBy"&&value==="all")) url.searchParams.set("projectQuery_"+key,String(value));
  for (const [name, values] of [['collapsedGroups',collapsedGroups],['collapsedModes',collapsedModes],['expandedGroups',expandedGroups]]) {
    url.searchParams.delete('projectQuery_'+name);
    if (values.size) url.searchParams.set('projectQuery_'+name,JSON.stringify([...values]));
  }
  // Old column filters must not invisibly narrow the redesigned query.
  for (const key of ["search","customerSearch","ownerSearch","designOwnerSearch","solutionOwnerSearch","stage","crmStage","province","page","pageSize"]) url.searchParams.delete(key);
  if(url.href!==location.href) {
    if(push && props.platformView) pushPresalesLocation(url);
    else history.replaceState(history.state,"",url);
  }
}
function readUrl() {
  restoring=true;
  const search = new URLSearchParams(location.search), values = empty();
  keys.forEach(key => values[key]=search.get("projectQuery_"+key)||"");
  values.nature=({'设备类项目':'设备','装修':'工程'}[values.nature]||values.nature);
  if (!search.has("projectQuery_nameSearch")) values.nameSearch=search.get("nameSearch") || search.get("search") || "";
  try {
    const parsed=JSON.parse(search.get("projectQuery_groupPages")||"{}");
    groupPages.value=parsed && typeof parsed==="object" && !Array.isArray(parsed) ? Object.fromEntries(Object.entries(parsed).filter(([key,value])=>key.length<=200 && Number.isInteger(value) && value>0).map(([key,value])=>[canonicalGroupKey(key),value]).slice(0,props.platformView?1000:10)) : {};
  } catch { groupPages.value={}; }
  for (const [name, values] of [['collapsedGroups',collapsedGroups],['collapsedModes',collapsedModes],['expandedGroups',expandedGroups]]) {
    values.clear();
    try {
      const saved=JSON.parse(search.get('projectQuery_'+name)||'[]');
      if (Array.isArray(saved)) saved.filter(key=>typeof key==='string' && key.length<=256
        && (name!=='collapsedModes' || modes.some(([mode])=>mode===key))).slice(0,1000).forEach(key=>values.add(canonicalGroupKey(key)));
    } catch { /* Invalid URL state uses the default expanded groups. */ }
  }
  Object.assign(draft,values); applied.value={...values};
  mode.value=modes.some(([value])=>value===search.get("projectQuery_groupBy"))?search.get("projectQuery_groupBy"):"all";
  page.value=Math.max(1,Number(search.get("projectQuery_page"))||1);
  groupPage.value=Math.max(1,Number(search.get("projectQuery_groupPage"))||1);
  pageSize.value=[20,50,100].includes(Number(search.get("projectQuery_pageSize")))?Number(search.get("projectQuery_pageSize")):20;
  restoring=false;
}
let inFlight=false,commitTimer;
async function load({silent=false}={}) {
  clearTimeout(timer);
  if (!props.active || props.blocked || disposed || (silent && (inFlight || document.hidden || (props.platformView && interactionPending())))) {schedule();return;}
  inFlight=true;
  const seq=++sequence, who=identity.value;
  if (!silent) loading.value=props.platformView ? !data.value : true;
  error.value="";
  try {
    const query=params(props.platformView ? {flatGroups:'1',groupPage:1} : {});
    let result=await apiGet(endpoint,query);
    if(seq!==sequence || who!==identity.value || !props.active || disposed) return;
    supportedFilters.value=result.supportedFilters || [];
    if(props.platformView && (applied.value.startedFrom || applied.value.startedTo) && !result.supportedFilters?.includes("startedAtBasis"))throw new Error("真实启动日期筛选未接入，旧日期条件已保留，请清除后查看。");
    options.value=result.options;
    if(applied.value.crmSalesContent && !query.crmSalesContent && result.supportedFilters?.includes('crmSalesContent')
      && (!applied.value.crmSalesContentMatch || salesContentItemReady.value)) {
      query.crmSalesContent=applied.value.crmSalesContent;
      if(applied.value.crmSalesContentMatch) query.crmSalesContentMatch=applied.value.crmSalesContentMatch;
      result=await apiGet(endpoint,query);
    }
    if(seq!==sequence || who!==identity.value || !props.active || disposed) return;
    if(!result.options || !Array.isArray(result.items)) throw new Error("项目查询接口尚未更新，请完成后端更新后重试。");
    if (["projectLevel","urgency"].some(key => applied.value[key] && !result.supportedFilters?.includes(key))) throw new Error("项目等级和紧急程度筛选尚未接入，请清空这两项后查询。");
    if(applied.value.crmSalesContent && (!result.supportedFilters?.includes('crmSalesContent') || (applied.value.crmSalesContentMatch && !salesContentItemReady.value))) {
      options.value=result.options;
      throw new Error('当前项目销售内容筛选未接入，请清除该条件后查询。');
    }
    if (props.platformView && mode.value !== 'all' && result.groupTotalPages > 1) {
      // Released backends paginate group headers. Read every header page while
      // retaining the normal per-group project pagination and request identity.
      const groups = new Map();
      for (const group of result.groups || []) groups.set(group.key, group);
      for (let next = 1; next <= result.groupTotalPages; next++) {
        if (next === result.groupPage) continue;
        const extra = await apiGet(endpoint, {...query, groupPage:next});
        if (seq!==sequence || who!==identity.value || !props.active || disposed) return;
        for (const group of extra.groups || []) groups.set(group.key, group);
      }
      const restored=[];
      for(const group of groups.values()) {
        const requested=groupPages.value[group.key];
        if(requested && requested!==group.page) {
          const pageResult=await apiGet(endpoint,{...query,groupKey:group.key,page:requested});
          if(seq!==sequence || who!==identity.value || !props.active || disposed)return;
          Object.assign(group,{items:pageResult.items,page:pageResult.page,total:pageResult.total,totalPages:pageResult.totalPages});
        }
        restored.push(group);
      }
      result={...result,groups:restored,groupPage:1};
    }
    function commit(){
      if(seq!==sequence||who!==identity.value||!props.active||disposed)return;
      if(props.blocked||(props.platformView&&interactionPending())){clearTimeout(commitTimer);commitTimer=setTimeout(commit,200);return;}
      now.value=Date.now();if(JSON.stringify(data.value)!==JSON.stringify(result))data.value=result;options.value=result.options;page.value=result.page;groupPage.value=result.groupPage||1;
    }
    commit();
    Object.keys(groupBusy).forEach(key=>delete groupBusy[key]);
    Object.keys(groupErrors).forEach(key=>delete groupErrors[key]);
    writeUrl();
  } catch(reason) {
    if(seq===sequence && who===identity.value) { if(!props.platformView || [401,403].includes(Number(reason.status))) data.value=null; error.value=Number(reason.status)===404 ? "项目查询接口尚未更新，暂时无法查询。" : reason.message || "项目查询失败，请重试。"; }
  } finally {
    if(seq===sequence) {
      loading.value=false; inFlight=false;
      if(props.active && !disposed) timer=setTimeout(()=>{ if(!document.hidden) void load({silent:true}); else schedule(); },data.value?.crmSyncing?1800:30000);
    }
  }
}
function schedule() { clearTimeout(timer); if(props.active && !disposed) timer=setTimeout(()=>{if(!document.hidden) void load({silent:true});else schedule();},30000); }
function search(nextMode = mode.value) {
  if (props.blocked) return;
  if(draft.startedFrom && draft.startedTo && draft.startedFrom>draft.startedTo) {queryError.value="启动时间止不得早于启动时间起";return;}
  queryError.value=""; mode.value=nextMode; applied.value=Object.fromEntries(keys.map(key=>[key,draft[key].trim()])); page.value=groupPage.value=1;groupPages.value={};writeUrl(true);void load();
}
function reset() { Object.assign(draft,empty()); search(); }
function changeMode(value) { if(props.blocked) return; search(value); }
function selectFilter(key, value) { draft[key]=value; search(); }
async function changeGroupPage(group,next) {
  if(group.key==="all") {page.value=next;writeUrl(true);void load();return;}
  const seq=sequence,who=identity.value;
  groupBusy[group.key]=true;groupErrors[group.key]="";
  try {
    const result=await apiGet(endpoint,params({groupKey:group.key,page:next}));
    if(seq===sequence && who===identity.value && !disposed && props.active) { Object.assign(group,{items:result.items,page:result.page,total:result.total,totalPages:result.totalPages}); groupPages.value={...groupPages.value,[group.key]:result.page}; writeUrl(true); }
  } catch(reason) {if(seq===sequence) groupErrors[group.key]=reason.message||"分组读取失败，请重试";}
  finally {if(seq===sequence) groupBusy[group.key]=false;}
}
function groupTitle(group) {
  if (!props.platformView) return group.label;
  return ({"未填写性质":"项目类型","未关联 CRM 阶段":"CRM阶段","未分派销售":"销售负责人","未分派设计负责人":"设计负责人"})[group.label] || group.label;
}
async function exportRows() {
  if(exporting.value || props.blocked) return;
  exporting.value=true;const who=identity.value;
  try {
    const response=await apiFetchRaw(endpoint,{},params({export:"csv",...(props.platformView?{exportProfile:"presales-desktop-v2"}:{})}));
    if(props.platformView && response.headers.get('X-Presales-Export-Profile')!=='presales-desktop-v2') throw new Error('桌面新版导出未接入，请等待后端发布。');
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
watch(identity,()=>{sequence++;data.value=null;options.value=null;supportedFilters.value=[];collapsedGroups.clear();collapsedModes.clear();expandedGroups.clear();Object.assign(draft,empty());applied.value=empty();page.value=groupPage.value=1;groupPages.value={};void load();});
watch(pageSize,()=>{if(restoring)return;page.value=groupPage.value=1;groupPages.value={};writeUrl(true);void load();},{flush:"sync"});
window.addEventListener("popstate",popstate);document.addEventListener("visibilitychange",visible);
onBeforeUnmount(()=>{disposed=true;sequence++;clearTimeout(commitTimer);clearTimeout(timer);window.removeEventListener("popstate",popstate);document.removeEventListener("visibilitychange",visible);});
</script>

<template>
  <div class="as-presales-query">
    <header class="as-presales-query-heading"><div><h2>项目管理</h2><p>全部项目 · 按{{ typeLabel }} / 阶段 / 销售 / 设计负责人筛选</p></div><div><button type="button" class="as-button as-button--secondary" :disabled="!data || loading || exporting || blocked" @click="exportRows"><Download />{{ exporting ? '正在导出…' : '导出数据' }}</button></div></header>
    <section class="as-presales-query-filters" aria-label="项目查询条件">
      <nav class="as-presales-query-modes" aria-label="项目分组方式"><button v-for="[value,label] in modes" :key="value" type="button" class="as-button" :class="mode===value?'as-button--primary':'as-button--secondary'" :aria-pressed="mode===value" :disabled="blocked" @click="changeMode(value)">{{ platformView && value==='nature' ? '按项目类型' : label }}</button></nav>
      <form @submit.prevent="search()"><div class="as-presales-query-fields">
        <label><span>搜索项目名称</span><input v-model="draft.nameSearch" type="search" aria-label="搜索项目名称" placeholder="输入项目名称关键词" maxlength="200" :disabled="blocked"></label>
        <label><span>搜索人名</span><input v-model="draft.personSearch" type="search" aria-label="搜索人名" placeholder="输入人员姓名" maxlength="200" :disabled="blocked"></label>
        <div><label>{{ typeLabel }}</label><PlatformSelect :model-value="draft.nature" @update:model-value="selectFilter('nature', $event)" :options="natureOptions" :aria-label="typeLabel" size="form" :disabled="blocked || !options" /></div>
        <div><label>流程节点</label><PlatformSearchSelect :model-value="draft.nodeKey" @update:model-value="selectFilter('nodeKey', $event)" :options="nodeOptions" aria-label="流程节点" size="form" :clearable="false" :disabled="blocked || !options" /></div>
        <div><label>CRM 阶段</label><PlatformSelect :model-value="draft.crmStage" @update:model-value="selectFilter('crmStage', $event)" :options="crmOptions" aria-label="CRM 阶段" size="form" :disabled="blocked || !options" /></div>
        <div v-if="!platformView"><label>项目销售内容</label><PlatformSelect :model-value="legacySalesContent ? '' : draft.crmSalesContent" @update:model-value="selectSalesContent" :options="salesContentOptions" :placeholder="salesContentItemReady ? '全部销售内容' : '未接入'" aria-label="项目销售内容" size="form" :disabled="blocked || !salesContentItemReady" /></div>
        <div><label>启动时间起</label><PlatformDatePicker :model-value="draft.startedFrom" @update:model-value="selectFilter('startedFrom', $event)" aria-label="启动时间起" :max="draft.startedTo" :disabled="blocked || (platformView && !supportedFilters.includes('startedAtBasis'))" /></div>
        <div><label>启动时间止</label><PlatformDatePicker :model-value="draft.startedTo" @update:model-value="selectFilter('startedTo', $event)" aria-label="启动时间止" :min="draft.startedFrom" :disabled="blocked || (platformView && !supportedFilters.includes('startedAtBasis'))" /></div>
        <div><label>任务状态</label><PlatformSelect :model-value="draft.taskStatus" @update:model-value="selectFilter('taskStatus', $event)" :options="taskOptions" aria-label="任务状态" size="form" :disabled="blocked || !options" /></div>
        <div><label>项目等级</label><PlatformSelect :model-value="draft.projectLevel" @update:model-value="selectFilter('projectLevel', $event)" :options="levelOptions" aria-label="项目等级筛选" size="form" :disabled="blocked || !extendedFiltersReady" /></div>
        <div><label>紧急程度</label><PlatformSelect :model-value="draft.urgency" @update:model-value="selectFilter('urgency', $event)" :options="urgencyOptions" aria-label="紧急程度筛选" size="form" :disabled="blocked || !extendedFiltersReady" /></div>
      <div v-if="platformView" class="as-query-inline-actions"><div class="as-presales-query-actions"><button type="submit" class="as-button as-button--primary" :disabled="loading || blocked"><Search />查询</button><button type="button" class="as-button as-button--secondary" :disabled="blocked" @click="reset">重置</button></div></div></div><p v-if="queryError" role="alert" class="as-query-error">{{ queryError }}</p><template v-if="!platformView"><div class="as-presales-query-actions"><button type="submit" class="as-button as-button--primary" :disabled="loading || blocked"><Search />查询</button><button type="button" class="as-button as-button--secondary" :disabled="blocked" @click="reset">重置</button></div></template></form>
      <p v-if="savedSalesContent" class="as-query-legacy-filter" role="status">旧筛选：销售内容{{ draft.crmSalesContentMatch==='item' ? '包含' : '完整匹配' }}“{{ savedSalesContent }}”<button type="button" class="as-button as-button--secondary" :disabled="blocked" @click="clearSalesContent">清除销售内容条件</button></p>
    </section>
    <p v-if="error" class="as-query-error" role="alert">{{ error }} <button type="button" class="as-button as-button--secondary" @click="load()">重试</button></p>
    <p v-if="data?.crmSyncError" role="alert" class="as-query-error">{{ data.crmSyncError }}；仅显示仍有权限访问的项目。</p>
    <p v-if="!platformView && data?.crmSyncing" role="status">正在后台同步 CRM 项目…</p>
    <p v-if="loading" role="status">正在查询项目…</p>
    <p v-if="platformView && data && !supportedFilters.includes('startedAtBasis')" class="as-task-note">真实启动日期筛选未接入，日期控件暂不可用。</p>
    <p v-if="!platformView && data && !salesContentItemReady" class="as-presales-query-summary" role="status">项目销售内容单项筛选未接入。</p>
    <p v-if="data && !extendedFiltersReady" class="as-presales-query-summary" role="status">项目等级、紧急程度筛选尚未接入。</p>
    <p v-if="data && !loading && !data.summary.count" role="status">没有符合条件的项目</p>
    <template v-if="data && !loading">
      <div v-if="platformView" class="as-query-result-toolbar"><p class="as-presales-query-summary" role="status">共 {{ data.summary.count }} 个项目 · 合计 {{ amount(data.summary.amount) }}{{ data.summary.amount == null ? '' : ' 万元' }}<span v-if="mode!=='all'">。多{{ platformView ? '类型' : '性质' }}或多人项目按所属分组分别展示，总项目数去重。</span></p><div><button type="button" class="as-button as-button--secondary" :disabled="blocked || !data.summary.count" @click="toggleAll(false)">全部展开</button><button type="button" class="as-button as-button--secondary" :disabled="blocked || !data.summary.count" @click="toggleAll(true)">全部折叠</button></div></div>
      <p v-else-if="mode!=='all' && data.summary.count" class="as-presales-query-summary" role="status">共 {{ data.summary.count }} 个项目 · 合计 {{ amount(data.summary.amount) }}{{ data.summary.amount == null ? '' : ' 万元' }}。多{{ platformView ? '类型' : '性质' }}或多人项目按所属分组分别展示，总项目数去重。</p>
      <section v-for="group in pageGroups" :key="group.key" class="as-presales-query-results" :class="{'is-collapsed':groupCollapsed(group.key)}" :aria-label="groupTitle(group)">
        <header><h3><button type="button" class="as-presales-query-group-toggle" :aria-expanded="!groupCollapsed(group.key)" :aria-controls="groupBodyId(group.key)" :disabled="blocked" @click="toggleGroup(group.key)"><ChevronRight aria-hidden="true" :class="{'is-open':!groupCollapsed(group.key)}" />{{ groupTitle(group) }}</button></h3><span>{{ group.total }} 个项目<span v-if="mode!=='all' || platformView"> · 合计 {{ amount(group.amount) }}{{ group.amount == null ? '' : ' 万元' }}</span></span></header>
        <div v-show="!groupCollapsed(group.key)" :id="groupBodyId(group.key)">
        <div class="as-presales-query-table" role="region" v-on="tableScrollEvents" @click.capture="tableClick" tabindex="0" :aria-label="groupTitle(group)+'项目表格'"><table><colgroup v-if="platformView"><col class="as-query-col-name"><col class="as-query-col-customer"><col class="as-query-col-nature"><col class="as-query-col-node"><col class="as-query-col-stage"><col class="as-query-col-level"><col class="as-query-col-urgency"><col class="as-query-col-date"><col span="3" class="as-query-col-person"><col class="as-query-col-amount"><col class="as-query-col-task"><col class="as-query-col-delivery"></colgroup><thead><tr><th scope="col">项目名称</th><th scope="col">客户名称</th><th scope="col">{{ typeLabel }}</th><th scope="col">当前节点</th><th scope="col">CRM 阶段</th><th v-if="!platformView" scope="col">项目销售内容</th><th scope="col">项目等级</th><th scope="col">紧急程度</th><th scope="col">启动时间</th><th scope="col">销售负责人</th><th scope="col">设计负责人</th><th scope="col">方案负责人</th><th scope="col" class="as-query-number">金额（万元）</th><th scope="col">任务</th><th v-if="platformView" scope="col">启动时间止</th><th v-if="!platformView" scope="col">操作</th></tr></thead>
        <tbody><tr v-for="item in group.items" :key="item.id" :class="{'as-query-clickable-row':platformView && !blocked}" @click="openRow($event,item.id)"><td><button type="button" class="as-presales-query-link" :disabled="blocked" @click="openName($event,item.id)"><ProjectName :name="item.name" :created-at="item.crmCreatedAt" :now="now" /></button></td><td>{{ item.customer || '未填写' }}</td><td><span v-for="nature in projectNatures(item.natures)" :key="nature" class="as-presales-query-tag">{{ nature }}</span><span v-if="!item.natures.length">未填写</span></td><td>{{ item.latestStage }}</td><td><span v-if="item.crmStage" class="as-presales-query-tag as-presales-query-stage">{{ item.crmStage }}</span><span v-else>—</span></td><td v-if="!platformView">{{ salesContent(item) }}</td><td><span class="as-presales-query-tag as-query-level">{{ projectLevelLabel(item) }}</span></td><td><span class="as-presales-query-tag as-query-urgency" :data-urgency="item.urgency">{{ item.urgency || '未填写' }}</span></td><td>{{ platformView ? (Object.prototype.hasOwnProperty.call(item,'presalesStartedAt') ? item.presalesStartedAt || '未记录' : '未接入') : item.startedAt }}</td><td>{{ item.ownerName || '未分派' }}</td><td>{{ names(item.designOwners) }}</td><td>{{ names(item.solutionOwners) }}</td><td class="as-query-number">{{ amount(item.amount) }}</td><td :aria-label="`已完成 ${item.completedTaskCount} 项，共 ${item.taskCount} 项任务`">{{ item.completedTaskCount }}/{{ item.taskCount }}</td><td v-if="platformView" class="as-query-delivery">{{ projectDeliveryMonth(item) }}</td><td v-if="!platformView"><button type="button" class="as-presales-query-link" :disabled="blocked" @click="emit('open',item.id)">查看</button></td></tr></tbody></table></div>
        <p v-if="groupErrors[group.key]" role="alert" class="as-query-error">{{ groupErrors[group.key] }} <button type="button" @click="changeGroupPage(group,group.page)">重试</button></p>
        <ListPagination :page="group.page" :page-size="pageSize" :total="group.total" :total-pages="group.totalPages" :loading="loading || groupBusy[group.key]" :label="groupTitle(group)+'分页'" @change="changeGroupPage(group,$event)" @update:page-size="pageSize=$event" />
        </div>
      </section>
      <nav v-if="!platformView && mode!=='all' && data.groupTotalPages>1" class="as-presales-query-actions" aria-label="分组分页"><button type="button" class="as-button as-button--secondary" :disabled="groupPage<=1" @click="groupPage--;groupPages={};writeUrl(true);load()">上一组</button><span>{{ groupPage }} / {{ data.groupTotalPages }}</span><button type="button" class="as-button as-button--secondary" :disabled="groupPage>=data.groupTotalPages" @click="groupPage++;groupPages={};writeUrl(true);load()">下一组</button></nav>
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
.as-presales-query-results.is-collapsed > header { margin-bottom:0; }
.as-presales-query-group-toggle { display:inline-flex; align-items:center; gap:8px; max-width:100%; min-height:32px; padding:4px 0; border:0; background:transparent; color:inherit; font:inherit; text-align:left; overflow-wrap:anywhere; cursor:pointer; }
.as-presales-query-group-toggle svg { width:16px; height:16px; flex-shrink:0; color:var(--as-muted); }
.as-presales-query-group-toggle svg.is-open { transform:rotate(90deg); }
.as-presales-query-group-toggle:focus-visible { outline:2px solid var(--as-primary); outline-offset:3px; border-radius:3px; }
.as-presales-query-group-toggle:disabled { cursor:default; }
.as-presales-query-table { overflow:auto; min-width:0; max-height:650px; }.as-presales-query-table table { width:100%; border-collapse:collapse; font-size:13px; text-align:left; }.as-presales-query-table th { background:var(--as-soft); color:var(--as-muted); position:sticky; top:0; z-index:1; font-weight:500; white-space:nowrap; }.as-presales-query-table :is(th,td) { padding:12px 10px; border-bottom:1px solid var(--as-border); min-width:90px; }.as-presales-query-table :is(th,td):first-child { min-width:260px; max-width:360px; }.as-presales-query-table td { overflow-wrap:anywhere; }.as-presales-query-table tbody tr:hover { background:#f8fbff; }
.as-presales-query-link { border:0; padding:0; background:transparent; color:var(--as-primary); text-align:left; font:inherit; cursor:pointer; }.as-presales-query-link:focus-visible { outline:2px solid var(--as-primary); outline-offset:3px; }.as-presales-query-tag { display:inline-block; padding:4px 7px; margin:2px; border-radius:6px; color:#1d4ed8; background:#eff6ff; white-space:nowrap; }.as-presales-query-stage { color:#047857; background:#ecfdf5; }.as-query-level { color:var(--as-muted); background:var(--as-soft); }.as-query-urgency[data-urgency="紧急"] { color:#b45309; background:#fffbeb; }.as-query-urgency[data-urgency="非常紧急"] { color:#b42318; background:#fef2f2; }.as-query-number { text-align:right; font-variant-numeric:tabular-nums; }.as-query-error { color:var(--as-danger); font-size:13px; }
@media (min-width:1700px) { .as-presales-query-fields {grid-template-columns:repeat(8,minmax(0,1fr));} }
</style>
