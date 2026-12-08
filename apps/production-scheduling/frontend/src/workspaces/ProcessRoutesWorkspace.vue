<script setup>
import SchedulingIntegrationState from '../components/common/SchedulingIntegrationState.vue';
import {computed,ref,watch,onBeforeUnmount} from 'vue';
import {apiGet,apiPost,apiPut} from '../api.js';
import {PlatformDetailDrawer} from '@platform-ui';
import {X} from '@lucide/vue';
import Filter from '../components/procurement/ProcurementFilterControl.vue';
import Loading from '../components/common/ProcurementLoadingState.vue';
import Pagination from '../components/procurement/WorkbenchPagination.vue';
import {useProcurementToast} from '../composables/useProcurementToast.js';
import {useFilterDesktop} from '../composables/useTableFilterDefinitions.js';
import ProcessMaterialsDesktop from './ProcessMaterialsDesktop.vue';
import ProcessDefinitionsDesktop from './ProcessDefinitionsDesktop.vue';

const props=defineProps({state:Object,search:String,suspended:Boolean,requestLeave:Function});
const emit=defineEmits(['dirty-change','busy-change','navigate']);
const desktopWorkspace=ref(null);
const params=computed(()=>new URLSearchParams(props.search));
const desktop=useFilterDesktop();
const processTab=computed(()=>params.value.get('processTab')==='catalog'?'catalog':'materials');
function selectProcessTab(value){const next=new URLSearchParams(props.search);next.set('processTab',value);next.delete('pdRecord');next.delete('material');next.delete('item');const go=()=>emit('navigate',location.pathname+'?'+next);props.requestLeave?props.requestLeave(go):go();}
const page=ref(1),pageSize=ref(20),result=ref(null);
const loading=ref(false),busy=ref(false),error=ref(''),rows=ref([]),draft=ref(null),base=ref('');
const dirty=computed(()=>!!draft.value&&JSON.stringify(draft.value)!==base.value);
const toast=useProcurementToast();
let generation=0,recordGeneration=0;

watch(dirty,value=>emit('dirty-change',value),{flush:'sync'});
watch(busy,value=>emit('busy-change',value),{flush:'sync'});

async function reload(){
 const serial=++generation;
 rows.value=[];
 result.value=null;
 error.value='';
 loading.value=true;
 try{
  const data=await apiGet('/api/production-scheduling/settings/process-routes',{page:page.value,pageSize:pageSize.value});
  if(serial===generation){rows.value=data.items||[];result.value=data;return true;}
 }catch(e){
  if(serial===generation)error.value=e.message;
 }finally{
  if(serial===generation)loading.value=false;
 }
}

watch([()=>props.state?.context?.account,()=>params.value.get('item')],async([,itemId])=>{
 if(desktop.value)return;
 page.value=1;
 const serial=++recordGeneration;
 const current=await reload();
 if(current&&itemId&&serial===recordGeneration)void edit({id:itemId});
},{immediate:true});

function changePage(value){
 page.value=Number(value.page);
 pageSize.value=Number(value.pageSize||pageSize.value);
 void reload();
}

function open(value){
 recordGeneration++;
 draft.value=value;
 base.value=JSON.stringify(value);
 error.value='';
}

function close(){
 if(busy.value)return;
 const action=()=>{draft.value=null;error.value='';};
 props.requestLeave?props.requestLeave(action):action();
}

function discard(){recordGeneration++;draft.value=null;}
defineExpose({discard:()=>{desktopWorkspace.value?.discard();discard();}});

async function edit(row){
 const serial=++recordGeneration;
 try{
  const data=(await apiGet('/api/production-scheduling/settings/process-routes/'+row.id)).item;
  if(serial!==recordGeneration)return;
  open({kind:'process',...data,feedingRules:structuredClone(data.feedingRules||[]),expectedVersion:Number(data.version),steps:(data.steps||[]).map(step=>({
   processCode:step.processCode,
   timedWorkHours:step.timedWorkHours,
   pieceWorkHours:step.pieceWorkHours,
  }))});
 }catch(e){if(serial===recordGeneration)toast.error(e.message);}
}

async function save(){
 if(busy.value)return;
 busy.value=true;
 error.value='';
 try{
  const data=draft.value;
  if(data.kind==='item'){
   await apiPost('/api/production-scheduling/items',{code:data.code,name:data.name,unit:data.unit,model:data.model,defaultSupply:'make'});
  }else{
   await apiPut('/api/production-scheduling/settings/process-routes/'+data.itemId,{
    expectedVersion:Number(data.expectedVersion),
    unit:data.unit,
    enabled:data.enabled,
    feedingRules:data.feedingRules,
    steps:data.steps.map(step=>({
     processCode:step.processCode,
     timedWorkHours:step.timedWorkHours?String(step.timedWorkHours):null,
     pieceWorkHours:step.pieceWorkHours?String(step.pieceWorkHours):null,
    })),
   });
  }
  draft.value=null;
  toast.success('工艺工时已保存');
  await reload();
 }catch(e){
  error.value=e.message;
 }finally{
  busy.value=false;
 }
}

onBeforeUnmount(()=>{
 generation++;
 recordGeneration++;
 emit('dirty-change',false);
 emit('busy-change',false);
});
</script>

<template>
 <div v-if="desktop" class="ps-process-workspace">
  <nav class="ps-settings-tabs" aria-label="工艺工时分类"><button class="pm-button" :class="{'pm-primary':processTab==='materials'}" :aria-current="processTab==='materials'?'page':undefined" @click="selectProcessTab('materials')">物料工艺工时</button><button class="pm-button" :class="{'pm-primary':processTab==='catalog'}" :aria-current="processTab==='catalog'?'page':undefined" @click="selectProcessTab('catalog')">工序目录</button></nav>
  <component :is="processTab==='catalog'?ProcessDefinitionsDesktop:ProcessMaterialsDesktop" ref="desktopWorkspace" :state="state" :search="search" :suspended="suspended" :request-leave="requestLeave" @navigate="(...args)=>emit('navigate',...args)" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)"/>
 </div>
 <section v-else class="ps-settings ps-process-routes ps-workspace-card" aria-label="工艺工时">
  <header class="ps-settings-toolbar">
   <h1 class="ps-workspace-title">工艺工时</h1><SchedulingIntegrationState class="ps-desktop-only"/>
   <button class="pm-button pm-primary" @click="open({kind:'item',code:'',name:'',unit:'',model:''})">新增工艺物料</button>
   <button class="pm-button" :disabled="loading" @click="reload">刷新</button>
  </header>
  <p v-if="error&&!draft" class="pm-inline-warning" role="alert">{{error}} <button class="pm-link" @click="reload">重试</button></p>
  <Loading v-if="loading"/>
  <div v-else class="ps-settings-scroll">
   <p v-if="!rows.length" class="ps-empty">暂无工艺物料，请先新增需要排程的物料。</p>
   <table v-else :class="desktop?'pm-table':'aps-table'" aria-label="工艺工时配置">
    <thead><tr><th>名称</th><th>编码／单位</th><th>状态</th><th>操作</th></tr></thead>
    <tbody>
     <tr v-for="row in rows" :key="row.id">
      <td>{{row.name}}</td><td>{{row.code}} {{row.unit}}</td><td>{{row.enabled===false?'已停用':'启用'}}</td>
      <td><button class="pm-link" @click="edit(row)">编辑工艺工时</button></td>
     </tr>
    </tbody>
   </table>
  </div>
  <Pagination v-if="result" :result="result" :loading="loading" @change="changePage"/>

  <PlatformDetailDrawer :open="!!draft" labelled-by="ps-process-route-title" :suspended="suspended||busy" @close="close">
   <template v-if="draft">
    <header class="pm-drawer-header">
     <div><h2 id="ps-process-route-title">{{draft.kind==='item'?'新增工艺物料':'工艺与工时'}}</h2><p>{{draft.itemName||draft.name}}</p></div>
     <button class="pm-icon-button" aria-label="关闭工艺工时表单" :disabled="busy" @click="close"><X :size="20"/></button>
    </header>
    <form id="ps-process-route-form" class="pm-drawer-body" @submit.prevent="save">
     <fieldset :disabled="busy" class="ps-settings-fields"><legend class="sr-only">工艺工时设置</legend>
      <template v-if="draft.kind!=='process'">
       <label class="pm-field">编码<input v-model="draft.code" required maxlength="64"/></label>
       <label class="pm-field">名称<input v-model="draft.name" required maxlength="255"/></label>
       <label class="pm-field">基本单位<input v-model="draft.unit" required maxlength="32"/></label>
       <label class="pm-field">规格<input v-model="draft.model" maxlength="500"/></label>
      </template>
      <template v-else>
       <p>基本单位：{{draft.unit}}。留空工时视为未计量，自动排程会跳过该任务。</p>
       <div v-for="(step,i) in draft.steps" :key="i" class="ps-route-step">
        <label class="pm-field">工序<Filter v-model="step.processCode" :options="draft.processes.map(x=>({value:x.code,label:x.name+(x.enabled===false?'（已停用）':''),disabled:x.enabled===false}))" :clearable="false" :aria-label="'第'+(i+1)+'道工序'"/></label>
        <label class="pm-field">计时人时／件<input v-model="step.timedWorkHours" type="number" min="0.000001" step="0.000001"/></label>
        <label class="pm-field">计件人时／件<input v-model="step.pieceWorkHours" type="number" min="0.000001" step="0.000001"/></label>
        <button class="pm-link" type="button" @click="draft.steps.splice(i,1)">移除工序</button>
       </div>
       <p v-if="!draft.processes.some(p=>p.enabled!==false)" class="pm-inline-warning">没有可用工序，请先<a class="pm-link" href="/production-scheduling/process-routes/?processTab=catalog" target="_blank" rel="noopener">维护工序目录</a>。</p>
       <button class="pm-button" type="button" @click="draft.steps.push({processCode:'',timedWorkHours:null,pieceWorkHours:null})">添加工序</button>
       <section aria-label="领料默认工序"><h3>领料默认工序</h3><p class="pm-muted">按材料编码和单位确认实际工序序号，重复车间分别维护。</p>
        <div v-for="(rule,index) in draft.feedingRules" :key="index" class="ps-route-step">
         <label class="pm-field">材料编码<input v-model="rule.materialCode" maxlength="128" required/></label>
         <label class="pm-field">材料单位<input v-model="rule.materialUnit" maxlength="32" required/></label>
         <label class="pm-field">领料工序<Filter v-model="rule.routePosition" :options="draft.steps.map((s,i)=>({value:i,label:(i+1)+' · '+(draft.processes.find(p=>p.code===s.processCode)?.name||s.processCode)}))" :clearable="false" aria-label="领料默认工序"/></label>
         <button type="button" class="pm-link" @click="draft.feedingRules.splice(index,1)">删除领料规则</button>
        </div><button type="button" class="pm-button" @click="draft.feedingRules.push({materialCode:'',materialUnit:'',routePosition:0})">增加领料规则</button>
       </section>
      </template>
      <label v-if="draft.kind!=='item'"><input v-model="draft.enabled" type="checkbox"/>启用</label>
     </fieldset>
    </form>
    <p v-if="error" class="ps-fixed-error" role="alert">{{error}}</p>
    <footer class="pm-drawer-footer"><button class="pm-button" :disabled="busy" @click="close">取消</button><button class="pm-button pm-primary" form="ps-process-route-form" type="submit" :disabled="busy||draft.kind==='process'&&!draft.steps.length">{{busy?'正在保存…':'保存'}}</button></footer>
   </template>
  </PlatformDetailDrawer>
 </section>
</template>

<style scoped>
.ps-process-workspace{display:flex;flex-direction:column;gap:var(--mj-space-2,8px);min-height:0;height:100%}.ps-process-workspace>.ps-settings{flex:1;min-height:0}.ps-process-workspace>.ps-settings-tabs{flex:none;}
</style>
