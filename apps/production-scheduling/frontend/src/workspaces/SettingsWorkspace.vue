<script setup>
import SchedulingIntegrationState from '../components/common/SchedulingIntegrationState.vue';
import {computed,ref,watch,onBeforeUnmount} from 'vue';
import {apiGet,apiPost} from '../api.js';
import Loading from '../components/common/ProcurementLoadingState.vue';
import Pagination from '../components/procurement/WorkbenchPagination.vue';
import AdminPermissionSettings from '../components/AdminPermissionSettings.vue';
import WorkshopCommandDialog from '../components/workshops/WorkshopCommandDialog.vue';
import ProcessRoutesWorkspace from './ProcessRoutesWorkspace.vue';
import {workshopForm,workshopInput} from '../data/workshop-forms.js';
import {useProcurementToast} from '../composables/useProcurementToast.js';
import {useFilterDesktop} from '../composables/useTableFilterDefinitions.js';

const props=defineProps({state:Object,search:String,suspended:Boolean,requestLeave:Function,showProcessRoutes:Boolean});
const emit=defineEmits(['navigate','dirty-change','busy-change','reload-bootstrap']);
const desktop=useFilterDesktop();
const labels={process:'工艺工时',workshops:'车间参数',permissions:'应用权限'};
const tabs=computed(()=>props.showProcessRoutes?labels:{workshops:labels.workshops,permissions:labels.permissions});
const params=computed(()=>new URLSearchParams(props.search));
// Keep the mounted mobile default stable if the viewport changes with a draft open.
const defaultTab=props.showProcessRoutes?'process':'workshops';
const tab=computed(()=>Object.hasOwn(labels,params.value.get('tab'))?params.value.get('tab'):defaultTab);
const page=ref(1),pageSize=ref(20),result=ref(null);
const loading=ref(false),busy=ref(false),error=ref(''),rows=ref([]),people=ref([]),configForm=ref(null);
const configDirty=ref(false),permissionDirty=ref(false),processDirty=ref(false),permissions=ref(null),processRoutes=ref(null);
const dirty=computed(()=>configDirty.value||permissionDirty.value||processDirty.value);
const toast=useProcurementToast();
let generation=0;

watch(dirty,value=>emit('dirty-change',value),{flush:'sync'});
watch(busy,value=>emit('busy-change',value),{flush:'sync'});
function select(id){
 const next=new URLSearchParams(props.search);
 next.set('tab',id);
 next.delete('item');
 const go=()=>emit('navigate','/production-scheduling/settings/?'+next);
 props.requestLeave?props.requestLeave(go):go();
}
async function reload(){
 const serial=++generation;
 rows.value=[];
 result.value=null;
 error.value='';
 loading.value=false;
 if(tab.value!=='workshops')return;
 loading.value=true;
 try{
  const [data,directory]=await Promise.all([
   apiGet('/api/production-scheduling/workshops/configurations',{page:page.value,pageSize:pageSize.value}),
   apiGet('/api/production-scheduling/access/people'),
  ]);
  if(serial===generation){rows.value=data.items||[];result.value=data;people.value=directory.employees;}
 }catch(e){
  if(serial===generation)error.value=e.message;
 }finally{
  if(serial===generation)loading.value=false;
 }
}
watch([tab,()=>props.state.context.account],()=>{page.value=1;void reload();},{immediate:true});
function changePage(value){page.value=Number(value.page);pageSize.value=Number(value.pageSize||pageSize.value);void reload();}
function close(){
 if(busy.value)return;
 const action=()=>{configForm.value=null;error.value='';};
 props.requestLeave?props.requestLeave(action):action();
}
function discard(){configForm.value=null;configDirty.value=false;permissionDirty.value=false;processDirty.value=false;permissions.value?.discard?.();processRoutes.value?.discard?.();}
defineExpose({discard});
function edit(row){configForm.value=workshopForm('configuration',{configuration:row},{configuration:row,people:people.value,userId:props.state.context.userId,prototypeLayout:true});}
async function saveConfig(value){
 busy.value=true;
 error.value='';
 try{
  await apiPost('/api/production-scheduling/'+configForm.value.path,workshopInput(configForm.value,value,[]));
  configForm.value=null;
  configDirty.value=false;
  toast.success('车间参数已保存');
  await reload();
 }catch(e){error.value=e.message;}
 finally{busy.value=false;}
}
onBeforeUnmount(()=>{generation++;emit('dirty-change',false);emit('busy-change',false);});
</script>

<template>
 <section class="ps-settings ps-workspace-card" aria-label="生产排程设置">
  <nav class="ps-settings-tabs" aria-label="设置分类"><button v-for="(label,id) in tabs" :key="id" class="pm-button" :class="{'pm-primary':tab===id}" :aria-current="tab===id?'page':undefined" @click="select(id)">{{label}}</button><template v-if="desktop"><SchedulingIntegrationState/><button v-if="tab==='workshops'" class="pm-button" :disabled="loading" @click="reload">刷新</button></template></nav>
  <ProcessRoutesWorkspace v-if="tab==='process'" ref="processRoutes" class="ps-settings-embedded" :state="state" :search="search" :suspended="suspended" :request-leave="requestLeave" @dirty-change="processDirty=$event" @busy-change="busy=$event"/>
  <template v-else-if="tab==='permissions'"><p class="pm-inline-info">试用期间仅 Auth 白名单的当前有效身份可以进入。应用管理员授权不扩大白名单范围。</p><AdminPermissionSettings ref="permissions" @dirty-change="permissionDirty=$event" @busy-change="busy=$event"/></template>
  <template v-else>
   <h1 v-if="desktop" class="pm-sr-only">车间参数</h1><header v-else class="ps-settings-toolbar"><h1>车间参数</h1><button class="pm-button" :disabled="loading" @click="reload">刷新</button></header>
   <p class="pm-inline-info">此处为统一的办理及任务分工参数。实体车间共享人数、工时和日历请到“部门资源”单独确认。</p>
   <p v-if="error&&!configForm" class="pm-inline-warning" role="alert">{{error}} <button class="pm-link" @click="reload">重试</button></p>
   <Loading v-if="loading"/>
   <div v-else class="ps-settings-scroll"><p v-if="!rows.length" class="ps-empty">基础车间尚未就绪，请完成生产排程数据库升级后重试。</p><table v-else :class="desktop?'pm-table':'aps-table'" aria-label="设置记录"><thead><tr><th>名称</th><th>编码／单位</th><th>状态</th><th>操作</th></tr></thead><tbody><tr v-for="row in rows" :key="row.id"><td>{{row.name}}</td><td>{{row.code}} {{row.unit}}</td><td>{{row.enabled===false?'已停用':`${row.staff} 人 · 每日 ${row.dailyHours} 小时`}}</td><td><button class="pm-link" @click="edit(row)">编辑</button></td></tr></tbody></table></div>
   <Pagination v-if="result" :result="result" :loading="loading" @change="changePage"/>
  </template>
  <WorkshopCommandDialog v-if="configForm" :form="configForm" :people="people" :busy="busy" :suspended="suspended" :error="error" @dirty-change="configDirty=$event" @close="close" @submit="saveConfig"/>
 </section>
</template>

<style scoped>
.ps-settings-embedded{padding:0;}
</style>
