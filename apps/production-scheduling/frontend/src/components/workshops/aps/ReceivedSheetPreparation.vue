<script setup>
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue';
import BusinessDialog from '../../procurement/BusinessDialog.vue';
import WorkshopIssueRoutes from '../WorkshopIssueRoutes.vue';
import {apiGet,apiPost} from '../../../api.js';
import '../../../styles/workshop-issue-dialog.css';
const props=defineProps({line:Object,suspended:Boolean,requestLeave:Function});
const emit=defineEmits(['close','saved','dirty-change','busy-change']);
const context=ref(null),loading=ref(false),busy=ref(false),error=ref(''),draft=ref(null),baseline=ref(''),pendingCommand=ref(null);
const operationId=crypto.randomUUID();let generation=0;
const dirty=computed(()=>!!pendingCommand.value||!!draft.value&&JSON.stringify(draft.value)!==baseline.value);
const source=computed(()=>({routes:context.value?[{...context.value.route,lineId:props.line.id,itemName:context.value.item.name}]:[],processes:context.value?.processes||[]}));
const steps=computed(()=>draft.value?.routes[0].steps||[]);
const stepLabel=(step,index)=>`${index+1}. ${context.value.processes.find(p=>p.code===step.processCode)?.name||'请选择工序'}`;
watch(dirty,v=>emit('dirty-change',v),{flush:'sync'});
watch(()=>busy.value||loading.value,v=>emit('busy-change',v),{flush:'sync'});
onBeforeUnmount(()=>{generation++;emit('dirty-change',false);emit('busy-change',false);});
function discard(){if(draft.value)draft.value=JSON.parse(baseline.value);pendingCommand.value=null;}
defineExpose({discard});
function close(){if(busy.value||loading.value)return;const action=()=>emit('close');if(props.requestLeave)props.requestLeave(action,{dirty:dirty.value,discard});else if(!dirty.value||window.confirm('放弃未保存的工艺配置？'))action();}
async function load(){const current=++generation;loading.value=true;error.value='';try{
 const next=(await apiGet(`/api/production-scheduling/received-task-sheets/lines/${props.line.id}/prepare`)).item;
 if(current!==generation)return;context.value=next;
 draft.value={deferConfiguration:!next.preparationPending&&!next.route.steps.length,routes:[{lineId:props.line.id,steps:next.route.steps.map(s=>({processCode:s.processCode}))}],groupId:'',
  materials:next.materials.map(m=>({runLineId:m.runLineId,routePosition:next.route.steps.length===1?0:''}))};baseline.value=JSON.stringify(draft.value);
 }catch(e){if(current===generation)error.value=e.message;}finally{if(current===generation)loading.value=false;}}
async function submit(){if(busy.value||loading.value)return;busy.value=true;error.value='';try{
 pendingCommand.value ||= JSON.parse(JSON.stringify({operationId,expectedVersion:context.value.version,routeSignature:context.value.routeSignature,
  ...(draft.value.deferConfiguration?{deferConfiguration:true}:{}),
  steps:draft.value.deferConfiguration?[]:steps.value,materials:draft.value.deferConfiguration?[]:draft.value.materials.map(m=>({...m,routePosition:Number(m.routePosition)})),groupId:draft.value.groupId||null}));
 await apiPost(`/api/production-scheduling/received-task-sheets/lines/${props.line.id}/prepare`,pendingCommand.value);
 pendingCommand.value=null;baseline.value=JSON.stringify(draft.value);emit('saved');
 }catch(e){error.value=e.message||'配置失败，已保留填写内容。';if(e.status>=400&&e.status<500&&![408,429].includes(e.status))pendingCommand.value=null;}finally{busy.value=false;}}
onMounted(load);
</script>
<template>
 <BusinessDialog open wide panel-class="ws-issue-dialog" title="配置工艺与用料" :subtitle="`${line.productionNumber} · ${line.itemName}`" :busy="busy||loading" :suspended="suspended" @close="close">
  <form class="ws-command-form" @submit.prevent="submit">
   <div class="pm-dialog-body ws-form-body">
    <p v-if="loading" role="status">正在读取冻结来源…</p>
    <template v-if="context&&draft">
     <p class="pm-muted">数量 {{context.quantity}} {{context.item.unit}}。生成后进入待排池，可人工安排日期。</p>
     <p v-if="pendingCommand&&!busy" role="status">上次提交结果尚未确认，请重试原操作；也可关闭后重新读取来单状态。</p>
     <fieldset :disabled="busy||!!pendingCommand">
      <label v-if="!context.preparationPending" class="ws-defer-option"><input v-model="draft.deferConfiguration" type="checkbox"/>暂不配置工艺和耗料工序，先生成待排任务</label>
      <p v-if="draft.deferConfiguration" class="pm-inline-warning" role="status">按来单车间生成任务，工时显示未计量；冻结用料保留，耗料归属待补齐。补齐前不能领料、报工或交接。</p>
      <p v-else-if="context.preparationPending" class="pm-inline-warning" role="status">补齐后替换原待配置任务；同车间仅有一个新任务时沿用已生效日期，已有草案需重新核对。</p>
      <WorkshopIssueRoutes v-if="!draft.deferConfiguration" :source="source" :draft="draft" compact/>
      <label v-if="!draft.deferConfiguration&&(line.kind==='assembly'||steps.some(s=>context.processes.find(p=>p.code===s.processCode)?.workshopCode==='assembly'))" class="pm-field">装配小组<select v-model="draft.groupId" required aria-label="装配小组"><option value="">请选择</option><option v-for="group in context.groups" :key="group.id" :value="group.id">{{group.name}}</option></select></label>
      <section class="pm-info-section"><div class="ws-issue-section-heading"><h3>冻结用料与耗用工序</h3></div>
      <div class="pm-table-region" tabindex="0" aria-label="用料分配"><table class="pm-table"><thead><tr><th>物料与来源</th><th>需求数量</th><th>耗用工序</th></tr></thead><tbody>
       <tr v-for="(material,index) in context.materials" :key="material.runLineId"><td>{{material.item.name}}<small>{{material.item.code}} · {{material.sourcePath}}</small></td><td>{{material.quantity}} {{material.item.unit}}</td><td><span v-if="draft.deferConfiguration" class="pm-muted">待补齐</span><select v-else v-model="draft.materials[index].routePosition" :aria-label="material.item.name+'耗用工序'" required><option value="">请选择</option><option v-for="(step,pos) in steps" :key="pos" :value="pos">{{stepLabel(step,pos)}}</option></select></td></tr>
      </tbody></table></div><p v-if="!context.materials.length" class="pm-muted">此明细没有冻结用料。</p></section>
     </fieldset>
    </template>
    <p v-if="error" role="alert" class="pm-inline-warning">{{error}} <button v-if="!context" type="button" class="pm-link" @click="load">重试</button></p>
   </div>
   <footer class="pm-dialog-footer"><button type="button" class="pm-button" :disabled="busy||loading" @click="close">取消</button><button type="submit" class="pm-button pm-primary" :disabled="busy||loading||!context||!draft?.deferConfiguration&&!steps.length">{{busy?'正在保存…':context?.preparationPending?'保存工艺并更新执行任务':'生成执行任务'}}</button></footer>
  </form>
 </BusinessDialog>
</template>
<style scoped>fieldset{border:0;padding:0;min-width:0;display:grid;gap:12px;}small{display:block;color:var(--mj-muted);}select{max-width:100%;}table{width:100%;min-width:600px;}.ws-defer-option{display:flex;align-items:center;gap:8px;}</style>
