<script setup>
import {computed,onBeforeUnmount,ref,watch} from 'vue';
import {loginSessionIdentityKey} from '@platform-ui';
import {apiGet} from '../../api.js';
import {loadLoginSession,LOGIN_SESSION_CHANGE_EVENT} from '../../session.js';
import {quantity,dateTime} from '../../data/workshop-presentation.js';

const props=defineProps({endpoint:String,requirements:{type:Array,default:()=>[]},revision:[String,Number],embedded:Boolean});
const data=ref(null),loading=ref(false),error=ref(''),forbidden=ref(false);
let serial=0,identity=loginSessionIdentityKey(loadLoginSession());
const rows=computed(()=>forbidden.value?[]:data.value?.items||props.requirements.map(row=>({...row,companies:[],
 reservedQuantity:null,consumedQuantity:null,shortageQuantity:null})));
const stateText=computed(()=>data.value?.state==='unlinked'?'未关联仓储／用料映射待确认':'');
const number=value=>value==null?'待核对':quantity(value);
const pending=value=>typeof value==='string'&&/[1-9]/.test(value);
async function load(){
 const current=++serial;data.value=null;error.value='';forbidden.value=false;
 if(!props.endpoint){loading.value=false;return;}
 loading.value=true;
 try{
  const result=(await apiGet(props.endpoint)).item;
  if(current!==serial)return;
  if(!result||!Array.isArray(result.items))throw new Error('材料库存响应无效，请重试。');
  data.value=result;
 }catch(reason){
  if(current!==serial)return;
  forbidden.value=[401,403].includes(reason.status);
  error.value=[404,405].includes(reason.status)?'材料库存查询接口尚未就绪，请在配套后端更新后重试。':reason.message||'材料库存读取失败，请重试。';
 }finally{if(current===serial)loading.value=false;}
}
function sessionChanged(){
 const session=loadLoginSession(),next=loginSessionIdentityKey(session);
 if(next!==identity||session?.canUseSystemAdmin===false){identity=next;serial++;data.value=null;error.value='';loading.value=false;forbidden.value=true;}
}
addEventListener(LOGIN_SESSION_CHANGE_EVENT,sessionChanged);
onBeforeUnmount(()=>{serial++;removeEventListener(LOGIN_SESSION_CHANGE_EVENT,sessionChanged);});
watch(()=>[props.endpoint,props.revision],load,{immediate:true});
</script>

<template>
 <section class="material-availability" :class="{'pm-info-section':!embedded}" aria-label="材料保障" :aria-busy="loading">
  <header class="material-availability-head">
   <h3>材料保障</h3><span v-if="data?.asOf" class="pm-muted">读取于 {{dateTime(data.asOf)}}</span>
   <button class="pm-button pm-small" type="button" :disabled="loading||!endpoint" @click="load">{{loading?'正在读取…':'刷新库存'}}</button>
  </header>
  <slot name="selection" />
  <p class="pm-muted material-availability-note">库存按公司展示，供备料参考。缺口＝需求－本任务实领－本任务剩余有效预留；公共库存不计入保障。</p>
  <p v-if="loading" class="material-availability-status" role="status">正在读取材料库存，任务详情仍可查看…</p>
  <p v-if="error" class="pm-inline-warning" role="alert">{{error}} <button class="pm-link" type="button" :disabled="loading" @click="load">重试材料库存</button></p>
  <p v-if="stateText" class="pm-inline-warning" role="status">{{stateText}}</p>
  <p v-if="!rows.length&&!loading&&!error" class="pm-muted" role="status">{{data?.state==='not_required'?'此任务没有冻结耗料需求。':'暂无可核验的冻结用料，请先确认工艺与用料归属。'}}</p>
  <div v-if="rows.length" class="pm-table-region material-availability-scroll" tabindex="0" aria-label="材料保障表">
   <table class="pm-table material-availability-table">
    <colgroup><col class="material-col-name"/><col class="material-col-demand"/><col class="material-col-stock"/><col class="material-col-reserved"/><col class="material-col-actual"/><col class="material-col-gap"/></colgroup>
    <thead><tr><th scope="col">材料 / 耗用任务</th><th scope="col">材料需求</th><th scope="col">库存可用量（按公司）</th><th scope="col">本任务预留</th><th scope="col">实际领料</th><th scope="col">缺口</th></tr></thead>
    <tbody><tr v-for="row in rows" :key="row.key" :data-material-key="row.key">
     <td><strong>{{row.name}}</strong><small>{{row.code}} · {{row.unit}}</small><small v-if="row.workshopName||row.taskId">{{row.workshopName||'执行任务'}}<template v-if="row.taskId"> · {{row.taskId.slice(0,8)}}</template><template v-if="row.routePosition!=null"> · 第 {{row.routePosition+1}} 道</template></small></td>
     <td class="material-availability-number">{{number(row.requiredQuantity)}}<small>{{row.unit}}</small></td>
     <td><ul v-if="row.companies?.length" class="material-company-list" aria-label="各公司库存可用量"><li v-for="company in row.companies" :key="company.companyId"><span>{{company.companyName}}<em v-if="company.companyId===row.sourceCompanyId" class="material-company-source">任务所属</em><small v-if="!company.allocatable">停用或不可分配</small></span><span class="material-availability-number">{{number(company.availableQuantity)}} {{row.unit}}</span></li></ul><span v-else>{{loading?'读取中':row.reason||'待核对'}}</span></td>
     <td class="material-availability-number">{{number(row.reservedQuantity)}}<small v-if="pending(row.sharedReservedQuantity)" class="material-pending">另有共享预留待分配，不计入本任务</small></td>
     <td class="material-availability-number">{{number(row.consumedQuantity)}}</td>
     <td class="material-availability-number" :class="{'material-shortage':pending(row.shortageQuantity)}">{{number(row.shortageQuantity)}}<small v-if="row.reason">{{row.reason}}</small></td>
    </tr></tbody>
   </table>
  </div>
 </section>
</template>

<style scoped>
.material-availability{--material-col-name:160px;--material-col-demand:96px;--material-col-stock:300px;--material-col-reserved:150px;--material-col-actual:110px;--material-col-gap:160px;--material-company-min-width:220px;--material-cell-gap:8px;min-width:0;grid-column:1 / -1;}
.material-col-name{width:var(--material-col-name);}.material-col-demand{width:var(--material-col-demand);}.material-col-stock{width:var(--material-col-stock);}.material-col-reserved{width:var(--material-col-reserved);}.material-col-actual{width:var(--material-col-actual);}.material-col-gap{width:var(--material-col-gap);}
.material-availability-head{display:flex;align-items:center;flex-wrap:wrap;gap:var(--material-cell-gap);}.material-availability-head h3{margin:0 auto 0 0;}.material-availability-head .pm-muted{font-size:12px;}.material-availability-note{margin:12px 0;font-size:12px;line-height:1.6;}.material-availability-status{color:var(--muted);font-size:13px;}.material-availability-scroll{max-width:100%;overflow:auto;}.material-availability-table{min-width:calc(var(--material-col-name) + var(--material-col-demand) + var(--material-col-stock) + var(--material-col-reserved) + var(--material-col-actual) + var(--material-col-gap));width:100%;font-size:13px;}.material-availability-table th,.material-availability-table td{padding:var(--material-cell-gap);vertical-align:top;overflow:visible;white-space:normal;overflow-wrap:anywhere;}.material-availability-table th{white-space:nowrap;}.material-availability-table strong,.material-availability-table small{display:block;}.material-availability-table small{font-size:12px;color:var(--muted);white-space:normal;line-height:1.5;}.material-availability-table .material-availability-number{font-variant-numeric:tabular-nums;white-space:nowrap;}.material-company-list{list-style:none;padding:0;margin:0;min-width:var(--material-company-min-width);display:grid;gap:var(--material-cell-gap);}.material-company-list li{display:flex;justify-content:space-between;gap:var(--material-cell-gap);}.material-company-list li>span:first-child{flex:1;min-width:0;overflow-wrap:anywhere;}.material-company-list li>span:last-child{flex-shrink:0;}.material-company-source{display:inline-block;margin-left:4px;color:var(--primary,#2563eb);font-size:12px;font-style:normal;}.material-shortage,.material-availability-table .material-pending{color:var(--warning,#b45309);}
</style>
