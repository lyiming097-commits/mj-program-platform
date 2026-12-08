<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import {computed} from 'vue';
import {quantity} from '../../data/workshop-presentation.js';
import {useFilterDesktop} from '../../composables/useTableFilterDefinitions.js';
const props=defineProps({source:Object,draft:Object,compact:Boolean,fieldPrefix:{type:String,default:''}});
const desktop=useFilterDesktop();
const processes=computed(()=>props.source.processes||[]);
function move(route,index,delta){const next=index+delta;if(next<0||next>=route.steps.length)return;[route.steps[index],route.steps[next]]=[route.steps[next],route.steps[index]];}
function original(route){return props.source.routes.find(x=>x.lineId===route.lineId);}
function reference(route,index){const step=props.source.routes.find(x=>x.lineId===route.lineId)?.steps[index];return step?.processCode===route.steps[index].processCode?step:null;}
</script>
<template>
 <section v-validation-field="{key:fieldPrefix+'routes',value:draft.routes,label:'生产明细'}" class="ws-issue-routes" aria-label="本次生产工艺路线">
  <div v-if="compact" class="ws-issue-section-heading"><h3>生产工艺</h3><span>按执行顺序确认工序</span></div>
  <p v-if="!processes.some(p=>p.enabled!==false)" class="pm-inline-warning">工序目录为空或没有启用的工序。<a class="pm-link" href="/production-scheduling/process-routes/?processTab=catalog" target="_blank" rel="noopener">维护工序目录</a></p>
  <p class="ws-issue-help">核对各生产明细依次经过的工序，再确认材料实际投入的车间任务。</p>
  <fieldset v-for="route in draft.routes" :key="route.lineId" v-validation-field="{key:fieldPrefix+`routes.${draft.routes.indexOf(route)}.steps`,value:route.steps,identity:route,label:'实际工序'}" class="ws-route-line" :aria-label="compact?original(route)?.itemName:undefined">
   <legend v-if="!compact">{{original(route)?.itemName}}</legend>
   <div class="ws-route-heading"><strong v-if="compact">{{original(route)?.itemName}}</strong><a v-if="original(route)?.itemId" class="pm-link" :href="`${desktop?'/production-scheduling/process-routes/?':'/production-scheduling/settings/?tab=process&'}item=${original(route).itemId}`" target="_blank" rel="noopener">维护此物料的工艺与工时</a></div>
   <p v-if="original(route)?.unitMismatch" class="pm-inline-warning">工艺单位与任务基本单位不一致，请先核对来源和配置，再重新打开下达窗口。</p>
   <p v-if="original(route)?.unknownProcesses.length" class="pm-inline-warning">原工艺存在无法识别的内容，请逐项确认实际工序。</p>
   <div v-if="compact" class="ws-route-columns" aria-hidden="true"><span>序号</span><span>工序</span><span>标准工时</span><span>调整顺序 / 操作</span></div>
   <div v-for="(step,index) in route.steps" :key="index" class="ws-route-step">
    <span>{{index+1}}</span>
    <div class="pm-validation-control"><select v-validation-field="{ key: fieldPrefix + ['routes',draft.routes.indexOf(route),'steps',index,'processCode'].join('.'), value: step.processCode, identity: step }" v-model="step.processCode" :aria-label="'第'+(index+1)+'道工序'" required>
     <option value="">请选择工序</option><option v-for="option in processes" :key="option.code" :value="option.code" :disabled="option.enabled===false">{{option.name}}{{option.enabled===false?'（已停用）':''}}</option>
    </select></div>
    <small>{{reference(route,index)?.unitHours?(compact?quantity(reference(route,index).unitHours):reference(route,index).unitHours)+' 小时/'+original(route).unit:'工时未维护，请在工艺与工时中补充'}}</small>
    <div class="ws-route-step-actions">
     <ProcurementDisabledHint :disabled="index===0" reason="已经是第一道工序，无需上移"><button type="button" class="pm-button pm-small" :disabled="index===0" @click="move(route,index,-1)">上移</button></ProcurementDisabledHint>
     <ProcurementDisabledHint :disabled="index===route.steps.length-1" reason="已经是最后一道工序，无需下移"><button type="button" class="pm-button pm-small" :disabled="index===route.steps.length-1" @click="move(route,index,1)">下移</button></ProcurementDisabledHint>
     <button type="button" class="pm-button pm-small" @click="route.steps.splice(index,1)">移除</button>
    </div>
   </div>
   <button type="button" class="pm-button pm-small" @click="route.steps.push({processCode:''})">增加工序</button>
  </fieldset>
 </section>
</template>
<style scoped>
.ws-route-line{border:1px solid var(--border,#e2e8f0);padding:10px;min-width:0;margin:7px 0;}
.ws-route-step{display:flex;align-items:center;gap:7px;margin-bottom:7px;}
.ws-route-step select{min-width:0;flex:1;}
.ws-route-heading,.ws-route-step-actions{display:contents;}
@media (max-width:767px) {
 .ws-route-step{flex-wrap:wrap;}
 .ws-route-step>.pm-validation-control{min-width:150px;}
 .ws-route-step>small{flex-basis:100%;}
}
</style>
