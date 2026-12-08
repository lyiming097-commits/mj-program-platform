<script setup>
import {computed,nextTick,onBeforeUnmount,ref,watch} from 'vue';
import {PlatformDetailDrawer} from '@platform-ui';
import {X,ListChecks} from '@lucide/vue';
import {apiGet,apiPost,apiPut} from '../api.js';
import Filter from '../components/procurement/ProcurementFilterControl.vue';
import Pagination from '../components/procurement/WorkbenchPagination.vue';
import Loading from '../components/common/ProcurementLoadingState.vue';
import BusinessDialog from '../components/procurement/BusinessDialog.vue';
import {useProcurementToast} from '../composables/useProcurementToast.js';
import {workshopLabels} from '../data/workshop-gateway.js';
const props=defineProps({state:Object,search:String,suspended:Boolean,requestLeave:Function});
const emit=defineEmits(['navigate','dirty-change','busy-change']);
const params=computed(()=>new URLSearchParams(props.search));
const filters=computed(()=>({q:params.value.get('pdQ')||'',workshop:params.value.get('pdWorkshop')||'',enabled:params.value.get('pdEnabled')||'',page:Math.max(1,Number(params.value.get('pdPage'))||1),pageSize:[20,50,100].includes(Number(params.value.get('pdPageSize')))?Number(params.value.get('pdPageSize')):20}));
const workshops=Object.entries(workshopLabels).map(([value,label])=>({value,label}));
const states=[{value:'true',label:'启用'},{value:'false',label:'已停用'}];
const result=ref(null),loading=ref(false),error=ref(''),searchInput=ref(''),draft=ref(null),baseline=ref(''),busy=ref(false),detailLoading=ref(false),formError=ref(''),pending=ref(null),disableConfirm=ref(false),nameInput=ref(null);
const dirty=computed(()=>!!pending.value||!!draft.value&&JSON.stringify(draft.value)!==baseline.value);
const toast=useProcurementToast();let listSequence=0,detailSequence=0,disposed=false,timer;
watch(dirty,v=>emit('dirty-change',v),{flush:'sync'});
watch(()=>busy.value||detailLoading.value,v=>emit('busy-change',v),{flush:'sync'});
function route(patch){const next=new URLSearchParams(props.search);for(const[key,value]of Object.entries(patch)){if(value===null||value==='')next.delete(key);else next.set(key,String(value));}emit('navigate',location.pathname+(next.size?'?'+next:'')+location.hash);}
function filter(key,value){route({[key]:value,pdPage:null});}
function search(value){searchInput.value=value;clearTimeout(timer);timer=setTimeout(()=>filter('pdQ',value),300);}
function message(e){return [404,502].includes(e.status)?'工序目录接口尚未就绪，请更新生产排程后端。':e.message||'读取失败，请重试';}
async function reload(){const serial=++listSequence;loading.value=true;result.value=null;error.value='';try{const data=await apiGet('/api/production-scheduling/settings/process-definitions',filters.value);if(serial===listSequence&&!disposed)result.value=data;}catch(e){if(serial===listSequence&&!disposed){result.value=null;error.value=message(e);if([401,403].includes(e.status))discard();}}finally{if(serial===listSequence)loading.value=false;}}
function discard(){detailSequence++;draft.value=null;formError.value='';pending.value=null;disableConfirm.value=false;}
defineExpose({discard});
function reread(){guarded(()=>loadRecord(params.value.get('pdRecord')));}
function guarded(action){props.requestLeave?props.requestLeave(action):action();}
function close(){if(busy.value||detailLoading.value)return;guarded(()=>{discard();route({pdRecord:null});});}
function openRecord(code){guarded(()=>route({pdRecord:code}));}
async function loadRecord(code){const serial=++detailSequence;draft.value=null;pending.value=null;formError.value='';if(!code)return;
 detailLoading.value=true;
 try{const value=code==='new'?{name:'',workshopCode:'',enabled:true}:(await apiGet('/api/production-scheduling/settings/process-definitions/'+encodeURIComponent(code))).item;
  if(serial!==detailSequence||disposed)return;draft.value={...value};baseline.value=JSON.stringify(draft.value);await nextTick();nameInput.value?.focus();
 }catch(e){if(serial===detailSequence&&!disposed){formError.value=message(e);if([401,403].includes(e.status)){result.value=null;discard();}}}finally{if(serial===detailSequence)detailLoading.value=false;}}
async function submit(confirmed=false){if(busy.value||!draft.value)return;
 if(draft.value.code&&!draft.value.enabled&&JSON.parse(baseline.value).enabled&&!confirmed){disableConfirm.value=true;return;}
 disableConfirm.value=false;busy.value=true;formError.value='';
 try{const value=draft.value;pending.value||={operationId:crypto.randomUUID(),name:value.name,enabled:value.enabled,...(value.code?{expectedVersion:Number(value.version)}:{workshopCode:value.workshopCode})};
  if(value.code)await apiPut('/api/production-scheduling/settings/process-definitions/'+value.code,pending.value);else await apiPost('/api/production-scheduling/settings/process-definitions',pending.value);
  pending.value=null;baseline.value=JSON.stringify(draft.value);discard();busy.value=false;route({pdRecord:null});toast.success('工序已保存');await reload();
 }catch(e){formError.value=message(e);if(e.status>=400&&e.status<500&&![408,429].includes(e.status))pending.value=null;if([401,403].includes(e.status)){error.value=formError.value;result.value=null;discard();}}finally{busy.value=false;}}
watch(()=>JSON.stringify([props.state?.context?.userId,props.state?.context?.account,filters.value]),()=>{searchInput.value=filters.value.q;void reload();},{immediate:true});
watch(()=>JSON.stringify([props.state?.context?.userId,params.value.get('pdRecord')]),()=>{void loadRecord(params.value.get('pdRecord'));},{immediate:true});
onBeforeUnmount(()=>{disposed=true;listSequence++;detailSequence++;clearTimeout(timer);emit('dirty-change',false);emit('busy-change',false);});
</script>
<template>
 <section class="ps-settings ps-workspace-card ps-process-definitions" aria-label="工序目录">
  <header class="ps-settings-toolbar"><h1 class="pm-sr-only">工序目录</h1><p class="pm-muted ps-process-description">工序按所属车间维护，具体物料的人时在物料工艺工时中配置。</p><button class="pm-button pm-primary" :disabled="busy||detailLoading" @click="openRecord('new')">新增工序</button><button class="pm-button" :disabled="loading" @click="reload">刷新</button></header>
  <p v-if="error" role="alert" class="pm-inline-warning">{{error}} <button class="pm-link" @click="reload">重试</button></p>
  <div class="ps-settings-scroll ps-process-table" :class="{'is-loading':loading&&!result}" :aria-busy="loading" tabindex="0" aria-label="工序目录列表">
   <table class="pm-table" aria-label="自定义工序目录"><thead><tr><th scope="col">工序名称</th><th scope="col">所属车间</th><th scope="col">启停状态</th><th scope="col">操作</th></tr><tr class="ps-process-filters"><th><Filter type="search" inline :model-value="searchInput" aria-label="搜索工序名称" placeholder="搜索工序名称" size="compact" @update:model-value="search"/></th><th><Filter :model-value="filters.workshop" :options="workshops" aria-label="工序所属车间筛选" size="compact" @update:model-value="filter('pdWorkshop',$event)"/></th><th><Filter :model-value="filters.enabled" :options="states" aria-label="工序启停筛选" size="compact" @update:model-value="filter('pdEnabled',$event)"/></th><th></th></tr></thead>
   <tbody v-if="loading&&!result"></tbody>
   <tbody v-else-if="!result?.items?.length"><tr><td colspan="4" class="ps-empty">{{error?'工序目录暂不可用':'暂无符合条件的工序，请新增实际使用的工序。'}}</td></tr></tbody>
   <tbody v-else><tr v-for="row in result.items" :key="row.code"><td><button class="pm-link" @click="openRecord(row.code)">{{row.name}}</button></td><td>{{row.workshopName}}</td><td><span class="ws-badge">{{row.enabled?'启用':'已停用'}}</span></td><td><button class="pm-link" :aria-label="'编辑工序 '+row.workshopName+' '+row.name" @click="openRecord(row.code)">编辑</button></td></tr></tbody></table>
   <Loading v-if="loading&&!result" label="正在读取工序目录…"/>
  </div>
  <Pagination v-if="result" :result="result" :loading="loading" unit="道工序" @change="route({pdPage:$event.page,pdPageSize:$event.pageSize||filters.pageSize})"/>
  <PlatformDetailDrawer :open="!!params.get('pdRecord')" labelled-by="ps-process-definition-title" :suspended="suspended||busy||disableConfirm" @close="close">
   <header class="pm-drawer-header"><div class="ps-process-title"><ListChecks :size="20"/><h2 id="ps-process-definition-title">{{params.get('pdRecord')==='new'?'新增工序':'工序详情'}}</h2></div><button class="pm-icon-button" aria-label="关闭工序详情" :disabled="busy||detailLoading" @click="close"><X :size="20"/></button></header>
   <div class="pm-drawer-body"><Loading v-if="detailLoading" label="正在读取工序…"/>
    <form v-else-if="draft" id="ps-process-definition-form" @submit.prevent="submit()"><fieldset :disabled="busy||!!pending" class="ps-settings-fields pm-info-section"><legend>工序信息</legend>
     <p v-if="draft.code" class="pm-muted">工序编码 {{draft.code}} · 版本 {{draft.version}}</p>
     <label class="pm-field"><span class="ps-process-field-label">工序名称 <span aria-hidden="true">*</span></span><input ref="nameInput" v-model="draft.name" required maxlength="100" autocomplete="off"/></label>
     <label class="pm-field"><span class="ps-process-field-label">所属车间 <span aria-hidden="true">*</span></span><Filter v-model="draft.workshopCode" :options="workshops" :disabled="!!draft.code" :clearable="false" size="control" aria-label="工序所属车间" required/></label>
     <p class="pm-muted">所属车间创建后固定；需要调整时，请新增工序并停用原工序。</p>
     <label><input v-model="draft.enabled" type="checkbox"/>启用工序</label>
     <p v-if="draft.code" class="pm-muted">停用后不能用于新配置或新执行准备，已下达任务保留原工序。</p>
     <p v-if="pending" role="status">上次提交结果尚未确认，请重试原操作。</p>
    </fieldset></form>
   </div>
   <p v-if="formError" class="ps-fixed-error" role="alert">{{formError}} <button class="pm-link" :disabled="busy" @click="reread">重新读取</button></p>
   <footer class="pm-drawer-footer"><button class="pm-button" :disabled="busy||detailLoading" @click="close">取消</button><button class="pm-button pm-primary" type="submit" form="ps-process-definition-form" :disabled="busy||detailLoading||!draft||!draft.name.trim()||!draft.workshopCode">{{busy?'正在保存…':'保存'}}</button></footer>
  </PlatformDetailDrawer>
  <BusinessDialog :open="disableConfirm" title="确认停用工序" :busy="busy" @close="disableConfirm=false"><div class="pm-dialog-body">停用后，引用此工序的物料路线需重新维护才能用于新执行准备。已下达任务和冻结路线继续保留。</div><footer class="pm-dialog-footer"><button class="pm-button" @click="disableConfirm=false">继续编辑</button><button class="pm-button pm-primary" @click="submit(true)">确认停用</button></footer></BusinessDialog>
 </section>
</template>
<style scoped>
.ps-process-table.is-loading{display:flex;flex-direction:column}.ps-process-table.is-loading table{flex:none}.ps-process-field-label{display:inline-flex;align-items:center;gap:var(--mj-space-1,4px)}.ps-process-field-label>span{color:var(--mj-danger)}.ps-process-description{flex:1;margin:0}.ps-process-definitions{min-height:0}.ps-process-table table{width:100%;table-layout:fixed}.ps-process-table th:first-child{width:40%}.ps-process-table th:last-child{width:100px}.ps-process-table td{overflow-wrap:anywhere}.ps-process-filters th{padding:4px;--mj-filter-height:30px}.ps-process-filters .pm-filter-control{width:100%;min-width:0}.ps-process-title{display:flex;align-items:center;gap:var(--mj-space-2,8px)}.ps-process-title svg{color:var(--mj-primary)}fieldset{min-width:0}legend{font-weight:600}label input[type="checkbox"]{margin-right:var(--mj-space-2,8px)}
</style>
