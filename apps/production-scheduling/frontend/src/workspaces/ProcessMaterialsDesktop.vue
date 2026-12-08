<script setup>
import {computed,ref,watch,onBeforeUnmount} from 'vue';
import {PlatformDetailDrawer} from '@platform-ui';
import {X,RefreshCw} from '@lucide/vue';
import {apiGet,apiPost,apiPut} from '../api.js';
import Filter from '../components/procurement/ProcurementFilterControl.vue';
import Pagination from '../components/procurement/WorkbenchPagination.vue';
import Loading from '../components/common/ProcurementLoadingState.vue';
import {useProcurementToast} from '../composables/useProcurementToast.js';

const props=defineProps({state:Object,search:String,suspended:Boolean,requestLeave:Function});
const emit=defineEmits(['navigate','dirty-change','busy-change']);
const toast=useProcurementToast(),params=computed(()=>new URLSearchParams(props.search));
const filters=computed(()=>({q:params.value.get('pmQ')||'',status:params.value.get('pmStatus')||'',
 source:params.value.get('pmSource')||'',availability:params.value.get('pmAvailability')||'active',
 page:Math.max(1,Number(params.value.get('pmPage'))||1),pageSize:[20,50,100].includes(Number(params.value.get('pmPageSize')))?Number(params.value.get('pmPageSize')):20}));
const statuses=[['unit','待补单位'],['route','未配置工艺'],['hours','待补工时'],['ready','已维护'],['review','需核对']].map(([value,label])=>({value,label}));
const sources=[{value:'archive',label:'产品档案'},{value:'local',label:'本地／历史配置'}];
const availability=[{value:'active',label:'启用'},{value:'inactive',label:'已停用'},{value:'all',label:'全部'}];
const result=ref(null),loading=ref(false),error=ref(''),searchInput=ref(''),sync=ref(null),syncError=ref(''),syncSubmitting=ref(false),historyOpen=ref(false);
const draft=ref(null),base=ref(''),busy=ref(false),formError=ref(''),detailLoading=ref(false);
const dirty=computed(()=>!!draft.value&&JSON.stringify(draft.value)!==base.value);
const currentRun=computed(()=>sync.value?.runs?.[0]);
const running=computed(()=>!!sync.value?.activeRunId);
let listSequence=0,detailSequence=0,syncSequence=0,disposed=false,searchTimer,pollTimer,lastCompleted=null;
watch(dirty,value=>emit('dirty-change',value),{flush:'sync'});
watch(busy,value=>emit('busy-change',value),{flush:'sync'});
const message=e=>[404,502].includes(e.status)?'自制物料同步接口尚未发布，请更新生产排程及产品档案配套后端。':e.message||'读取失败，请重试';
const date=value=>value?new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}):'尚未同步';
const statusLabel=value=>statuses.find(x=>x.value===value)?.label||value;
const runLabel=value=>({queued:'等待同步',running:'正在同步',retry:'读取失败，等待重试',failed:'同步失败',succeeded:'同步完成'})[value]||value;
function route(patch){const next=new URLSearchParams(props.search);for(const [key,value]of Object.entries(patch)){if(value===null||value==='')next.delete(key);else next.set(key,String(value));}emit('navigate',location.pathname+(next.size?'?'+next:'')+location.hash);}
function filter(key,value){route({[key]:value,pmPage:null});}
function search(value){searchInput.value=value;clearTimeout(searchTimer);searchTimer=setTimeout(()=>filter('pmQ',value),300);}
async function reload(){const serial=++listSequence;loading.value=true;error.value='';
 try{const data=await apiGet('/api/production-scheduling/settings/process-materials',filters.value);if(serial===listSequence&&!disposed)result.value=data;}
 catch(e){if(serial===listSequence&&!disposed){result.value=null;error.value=message(e);if([401,403].includes(e.status))discard();}}
 finally{if(serial===listSequence)loading.value=false;}}
async function refreshSync(){const serial=++syncSequence;clearTimeout(pollTimer);
 try{const data=(await apiGet('/api/production-scheduling/settings/process-material-sync')).item;if(serial!==syncSequence||disposed)return;
  syncError.value='';sync.value=data;
  const completed=data.runs?.find(x=>x.status==='succeeded')?.id;
  if(lastCompleted!==null&&completed&&lastCompleted!==completed)void reload();
  lastCompleted=completed||'';
 }catch(e){if(serial===syncSequence&&!disposed){syncError.value=message(e);if([401,403].includes(e.status)){sync.value=null;result.value=null;discard();}}}
 finally{if(serial===syncSequence&&!disposed)pollTimer=setTimeout(refreshSync,running.value?3000:30000);}}
async function synchronize(mode='incremental'){if(syncSubmitting.value)return;syncSubmitting.value=true;syncError.value='';
 try{await apiPost('/api/production-scheduling/settings/process-material-sync',{operationId:crypto.randomUUID(),mode});toast.success('同步请求已提交，工艺编辑可继续');await refreshSync();}
 catch(e){syncError.value=message(e);if([401,403].includes(e.status)){sync.value=null;result.value=null;discard();}}finally{syncSubmitting.value=false;}}
function open(value){draft.value=value;base.value=JSON.stringify(value);formError.value='';}
async function edit(key){const serial=++detailSequence;detailLoading.value=true;
 try{const data=(await apiGet('/api/production-scheduling/settings/process-materials/'+encodeURIComponent(key))).item;
  if(serial!==detailSequence||disposed)return;
  open({kind:!data.itemId||data.reviewReason?'unit':'process',...data,targetUnit:data.sourceUnit||data.localUnit||'',
   expectedVersion:Number(data.version),steps:(data.steps||[]).map(x=>({processCode:x.processCode,timedWorkHours:x.timedWorkHours,pieceWorkHours:x.pieceWorkHours})),
   feedingRules:structuredClone(data.feedingRules||[])});
 }catch(e){if(serial===detailSequence&&!disposed){formError.value=message(e);toast.error(formError.value);if([401,403].includes(e.status)){result.value=null;sync.value=null;discard();}}}
 finally{if(serial===detailSequence)detailLoading.value=false;}}
function discard(){detailSequence++;draft.value=null;formError.value='';historyOpen.value=false;}
defineExpose({discard});
function close(){if(busy.value)return;const action=()=>{discard();route({material:null,item:null});};props.requestLeave?props.requestLeave(action):action();}
function create(){const action=()=>open({kind:'item',code:'',name:'',unit:'',model:''});props.requestLeave?props.requestLeave(action):action();}
function reviewUnit(){const value=JSON.parse(JSON.stringify(draft.value));value.kind='unit';const action=()=>open(value);props.requestLeave?props.requestLeave(action):action();}
async function save(){if(busy.value)return;busy.value=true;formError.value='';const data=draft.value;
 try{if(data.kind==='unit'){
   await apiPut('/api/production-scheduling/settings/process-materials/'+encodeURIComponent(data.key)+'/unit',{expectedVersion:Number(data.materialVersion),unit:data.targetUnit});
   toast.success('本地工艺单位已确认');await edit(data.key);await reload();return;
  }
  if(data.kind==='item')await apiPost('/api/production-scheduling/items',{code:data.code,name:data.name,unit:data.unit,model:data.model,defaultSupply:'make'});
  else await apiPut('/api/production-scheduling/settings/process-routes/'+data.itemId,{expectedVersion:Number(data.expectedVersion),unit:data.unit,enabled:data.enabled,
   feedingRules:data.feedingRules,steps:data.steps.map(x=>({processCode:x.processCode,timedWorkHours:x.timedWorkHours?String(x.timedWorkHours):null,pieceWorkHours:x.pieceWorkHours?String(x.pieceWorkHours):null}))});
  discard();toast.success('工艺工时已保存');busy.value=false;route({material:null,item:null});await reload();
 }catch(e){formError.value=message(e);if([401,403].includes(e.status)){error.value=formError.value;result.value=null;sync.value=null;discard();}}finally{busy.value=false;}}
watch(()=>JSON.stringify(filters.value),()=>{clearTimeout(searchTimer);searchInput.value=filters.value.q;void reload();},{immediate:true});
watch(()=>params.value.get('material')||(params.value.get('item')?'item:'+params.value.get('item'):''),key=>{if(key)void edit(key);else if(draft.value?.kind!=='item')discard();},{immediate:true});
void refreshSync();
onBeforeUnmount(()=>{disposed=true;listSequence++;detailSequence++;syncSequence++;clearTimeout(searchTimer);clearTimeout(pollTimer);emit('dirty-change',false);emit('busy-change',false);});
</script>

<template>
 <section class="ps-settings ps-workspace-card ps-process-materials" aria-label="工艺工时">
  <h1 class="ps-workspace-title">工艺工时</h1>
  <header class="ps-settings-toolbar ps-material-toolbar">
   <div class="ps-material-sync" aria-live="polite">
    <span>产品档案 · 自制物料</span><span class="pm-muted">最近同步：{{date(sync?.lastSuccessAt)}}</span>
    <span v-if="currentRun" :class="{'ps-material-warning':['failed','retry'].includes(currentRun.status)}">{{runLabel(currentRun.status)}}<template v-if="running"> · 已读取 {{currentRun.readCount}} 条</template></span>
   </div>
   <button class="pm-button pm-small" :disabled="syncSubmitting||running" @click="synchronize()"><RefreshCw :size="14"/>{{syncSubmitting?'正在提交…':running?'同步进行中':'立即同步'}}</button>
   <button class="pm-link" @click="historyOpen=true">同步记录</button>
   <button class="pm-button pm-primary pm-small" @click="create">新增工艺物料</button>
   <button class="pm-button pm-small" :disabled="loading" @click="reload">刷新</button>
  </header>
  <p v-if="syncError||currentRun?.error" class="pm-inline-warning" role="alert">{{syncError||currentRun.error}} <button class="pm-link" @click="refreshSync">重新检查</button></p>
  <p v-if="error" class="pm-inline-warning" role="alert">{{error}} <button class="pm-link" @click="reload">重试</button></p>
  <div class="ps-settings-scroll ps-material-table-scroll" :aria-busy="loading" tabindex="0" aria-label="工艺物料列表，可横向滚动">
   <table class="pm-table ps-material-table" aria-label="工艺工时配置">
    <colgroup><col class="ps-material-name"/><col class="ps-material-code"/><col/><col/><col/><col/><col/><col class="ps-material-action"/></colgroup>
    <thead>
     <tr><th scope="col">名称／规格</th><th scope="col">物料编码</th><th scope="col">来源单位</th><th scope="col">本地工艺单位</th><th scope="col">维护状态</th><th scope="col">来源</th><th scope="col">启停状态</th><th scope="col">操作</th></tr>
     <tr class="ps-material-filter-row"><th colspan="2"><Filter type="search" inline :model-value="searchInput" aria-label="搜索工艺物料" placeholder="搜索名称、编码或规格" size="compact" @update:model-value="search"/></th><th></th><th></th>
      <th><Filter :model-value="filters.status" :options="statuses" aria-label="维护状态筛选" size="compact" @update:model-value="filter('pmStatus',$event)"/></th>
      <th><Filter :model-value="filters.source" :options="sources" aria-label="物料来源筛选" size="compact" @update:model-value="filter('pmSource',$event)"/></th>
      <th><Filter :model-value="filters.availability" :options="availability" :clearable="false" aria-label="启停状态筛选" size="compact" @update:model-value="filter('pmAvailability',$event)"/></th><th></th>
     </tr>
    </thead>
    <tbody v-if="loading&&!result"><tr><td colspan="8"><Loading/></td></tr></tbody>
    <tbody v-else-if="!result?.items?.length"><tr><td colspan="8" class="ps-empty">{{error?'物料清单暂不可用':'暂无符合条件的物料；首次使用请同步产品档案。'}}</td></tr></tbody>
    <tbody v-else><tr v-for="row in result.items" :key="row.key">
     <td><span class="ps-material-cell-name">{{row.name}}</span><span v-if="row.specification" class="ps-material-spec">{{row.specification}}</span></td><td>{{row.code}}</td>
     <td>{{row.sourceUnit||'未填写'}}</td><td>{{row.localUnit||'待补充'}}</td>
     <td><span class="ps-material-status" :class="['is-'+row.status]" :title="row.reviewReason">{{statusLabel(row.status)}}</span></td>
     <td>{{row.source==='archive'?'产品档案':'本地／历史配置'}}</td><td>{{row.enabled?'启用':'已停用'}}</td>
     <td><button class="pm-link" :aria-label="(row.status==='unit'?'补充单位':row.status==='review'?'核对资料':'编辑工艺工时')+' '+row.code+' '+row.name" :aria-busy="detailLoading" @click="route({material:row.key,item:null})">{{row.status==='unit'?'补充单位':row.status==='review'?'核对资料':'编辑工艺工时'}}</button></td>
    </tr></tbody>
   </table>
  </div>
  <Pagination v-if="result" :result="result" :loading="loading" unit="条物料" @change="route({pmPage:$event.page,pmPageSize:$event.pageSize||filters.pageSize})"/>

  <PlatformDetailDrawer :open="!!draft" labelled-by="ps-process-route-title" :suspended="suspended||busy" @close="close">
   <template v-if="draft">
    <header class="pm-drawer-header"><div><h2 id="ps-process-route-title">{{draft.kind==='item'?'新增工艺物料':draft.kind==='unit'?'确认工艺单位':'工艺与工时'}}</h2><p>{{draft.name||draft.itemName}} <span class="pm-muted">{{draft.code||draft.itemCode}}</span></p></div><button class="pm-icon-button" aria-label="关闭工艺工时表单" :disabled="busy" @click="close"><X :size="20"/></button></header>
    <form id="ps-process-route-form" class="pm-drawer-body" @submit.prevent="save">
     <fieldset :disabled="busy" class="ps-settings-fields"><legend class="sr-only">工艺工时设置</legend>
      <template v-if="draft.kind==='item'">
       <label class="pm-field">编码<input v-model="draft.code" required maxlength="128"/></label><label class="pm-field">名称<input v-model="draft.name" required maxlength="255"/></label><label class="pm-field">基本单位<input v-model="draft.unit" required maxlength="32"/></label><label class="pm-field">规格<input v-model="draft.model" maxlength="500"/></label>
      </template>
      <template v-else-if="draft.kind==='unit'">
       <p>来源单位：{{draft.sourceUnit||'未填写'}}；当前本地单位：{{draft.localUnit||'未填写'}}。</p>
       <p v-if="draft.reviewReason" class="pm-inline-warning">{{draft.reviewReason}}</p>
       <label class="pm-field">本地工艺单位<input v-model="draft.targetUnit" required maxlength="32" :readonly="!!draft.sourceUnit" aria-describedby="ps-process-unit-help"/></label>
       <p id="ps-process-unit-help" class="pm-muted">仅保存在生产排程，不回写产品档案。更换单位将关联该编码及单位的配置，原工艺和历史任务保留；不同单位的工时不自动复制或换算。</p>
      </template>
      <template v-else>
       <p>来源单位：{{draft.sourceUnit||'未填写'}} · 本地工艺单位：{{draft.unit}}<button v-if="draft.source==='archive'" class="pm-link" type="button" @click="reviewUnit">核对单位</button></p>
       <p class="pm-muted">每道工序至少填写一种人时才计为已维护；工时留空时保持未计量。</p>
       <div v-for="(step,i) in draft.steps" :key="i" class="ps-route-step">
        <label class="pm-field">工序<Filter v-model="step.processCode" :options="draft.processes.map(x=>({value:x.code,label:x.name+(x.enabled===false?'（已停用）':''),disabled:x.enabled===false}))" :clearable="false" :aria-label="'第'+(i+1)+'道工序'"/></label>
        <label class="pm-field">计时人时／{{draft.unit}}<input v-model="step.timedWorkHours" type="number" min="0.000001" step="0.000001"/></label>
        <label class="pm-field">计件人时／{{draft.unit}}<input v-model="step.pieceWorkHours" type="number" min="0.000001" step="0.000001"/></label><button class="pm-link" type="button" @click="draft.steps.splice(i,1)">移除工序</button>
       </div>
       <p v-if="!draft.processes.some(p=>p.enabled!==false)" class="pm-inline-warning">没有可用工序，请先<a class="pm-link" href="/production-scheduling/process-routes/?processTab=catalog" target="_blank" rel="noopener">维护工序目录</a>。</p>
       <button class="pm-button" type="button" @click="draft.steps.push({processCode:'',timedWorkHours:null,pieceWorkHours:null})">添加工序</button>
       <section aria-label="领料默认工序"><h3>领料默认工序</h3><p class="pm-muted">按材料编码、单位及实际工序位置维护。</p>
        <div v-for="(rule,i) in draft.feedingRules" :key="i" class="ps-route-step">
         <label class="pm-field">材料编码<input v-model="rule.materialCode" required maxlength="128"/></label><label class="pm-field">材料单位<input v-model="rule.materialUnit" required maxlength="32"/></label>
         <label class="pm-field">领料工序<Filter v-model="rule.routePosition" :options="draft.steps.map((s,p)=>({value:p,label:(p+1)+' · '+(draft.processes.find(x=>x.code===s.processCode)?.name||s.processCode)}))" :clearable="false" :aria-label="'第'+(i+1)+'条领料工序'"/></label><button class="pm-link" type="button" @click="draft.feedingRules.splice(i,1)">删除领料规则</button>
        </div><button class="pm-button" type="button" @click="draft.feedingRules.push({materialCode:'',materialUnit:'',routePosition:0})">增加领料规则</button>
       </section><label><input v-model="draft.enabled" type="checkbox"/>启用工艺路线</label>
      </template>
     </fieldset>
    </form>
    <p v-if="formError" class="ps-fixed-error" role="alert">{{formError}}</p>
    <footer class="pm-drawer-footer"><button class="pm-button" :disabled="busy" @click="close">取消</button><button class="pm-button pm-primary" form="ps-process-route-form" type="submit" :disabled="busy||draft.kind==='process'&&!draft.steps.length||draft.active===false">{{busy?'正在保存…':draft.kind==='unit'?'确认单位并继续维护':'保存'}}</button></footer>
   </template>
  </PlatformDetailDrawer>
  <PlatformDetailDrawer :open="historyOpen" labelled-by="ps-material-history-title" :suspended="suspended" @close="historyOpen=false">
   <header class="pm-drawer-header"><h2 id="ps-material-history-title">物料同步记录</h2><button class="pm-icon-button" aria-label="关闭同步记录" @click="historyOpen=false"><X :size="20"/></button></header>
   <div class="pm-drawer-body"><p class="pm-muted">后台每 10 分钟同步变化；立即同步不影响正在编辑的工艺。</p>
    <p v-if="!sync?.runs?.length" class="ps-empty">暂无同步记录</p>
    <article v-for="run in sync?.runs||[]" :key="run.id" class="ps-material-run"><p><strong>{{runLabel(run.status)}}</strong> · {{date(run.createdAt)}}</p><p>已读取 {{run.readCount}} 条；新增 {{run.result?.newCount||0}}，更新 {{run.result?.updatedCount||0}}，有效自制物料 {{run.result?.selfMadeCount??'—'}}。</p><p v-if="run.error" class="ps-material-warning">{{run.error}}</p></article>
    <button class="pm-button" :disabled="running||syncSubmitting" @click="synchronize('full')">重新全量核对</button>
   </div>
  </PlatformDetailDrawer>
 </section>
</template>

<style scoped>
.ps-material-toolbar{gap:8px;min-width:0}.ps-material-sync{display:flex;flex:1 1 340px;flex-wrap:wrap;gap:4px 12px;font-size:var(--mj-caption-size);min-width:0}.ps-material-toolbar .pm-button{display:inline-flex;gap:6px;align-items:center}.ps-material-warning{color:var(--mj-danger)}
.ps-material-table{width:100%;min-width:1082px;table-layout:fixed}.ps-material-name{width:240px}.ps-material-code{width:160px}.ps-material-action{width:130px}.ps-material-table col:nth-child(3){width:100px}.ps-material-table col:nth-child(4){width:120px}.ps-material-table col:nth-child(5){width:112px}.ps-material-table col:nth-child(6){width:120px}.ps-material-table col:nth-child(7){width:100px}.ps-material-table th,.ps-material-table td{overflow-wrap:anywhere;vertical-align:middle}.ps-material-table th{background:var(--mj-surface-soft);font-weight:500}.ps-material-table thead{position:sticky;top:0;z-index:var(--mj-layer-sticky,10)}.ps-material-table-scroll{border:1px solid var(--mj-border);border-radius:6px}.ps-material-filter-row th{padding:4px;--mj-filter-height:30px}.ps-material-filter-row .pm-filter-control{display:flex;width:100%;min-width:0}.ps-material-cell-name{display:block}.ps-material-spec{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;color:var(--mj-muted);font-size:var(--mj-caption-size);margin-top:3px}.ps-material-status{display:inline-flex;padding:2px 6px;border-radius:4px;background:var(--mj-surface-soft);color:var(--mj-muted);font-size:var(--mj-caption-size)}.ps-material-status.is-ready{color:var(--mj-success)}.ps-material-status.is-review,.ps-material-status.is-unit{color:var(--mj-danger)}.ps-material-run{padding:12px 0;border-bottom:1px solid var(--mj-border)}.ps-material-run p{margin:4px 0}.ps-process-materials .pm-inline-warning{margin:0}.ps-process-materials .pm-drawer-body p{overflow-wrap:anywhere}.ps-process-materials .pm-muted .pm-link{margin-left:8px}
</style>
