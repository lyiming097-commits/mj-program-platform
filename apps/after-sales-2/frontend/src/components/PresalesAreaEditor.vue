<script setup>
import { inject, computed, onBeforeUnmount, ref, watch } from 'vue';
import { PlatformDetailDrawer } from "@platform-ui";
import { PresalesSearchSelect as PlatformSearchSelect } from "@/presalesSelects";
import { PresalesSelect as PlatformSelect } from "@/presalesSelects";
import { loginSessionPrincipalKey } from '@/features/dingTalkSessionRecovery';
import { areaApi, areaRoles, areaText } from '@/presalesAreaPerformance';
import { taskApi } from '@/presalesTasksApi';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
const presalesTheme = inject('presalesDesktopTheme', false);
const props=defineProps({projectId:[String,Number],session:Object,suspended:Boolean});
const emit=defineEmits(['close','saved','dirty-change','busy-change']);
const item=ref(null),draft=ref(null),baseline=ref(''),loading=ref(false),saving=ref(false),error=ref(''),directoryError=ref(''),conflict=ref(false),employees=ref([]),discardOpen=ref(false);
const dirty=computed(()=>Boolean(draft.value && JSON.stringify(draft.value)!==baseline.value));
const identity=computed(()=>loginSessionPrincipalKey(props.session));
let seq=0,disposed=false;
const employeeOptions=computed(()=>employees.value.map(p=>({value:p.userId,label:p.name,pinyin:p.pinyin,pinyinInitials:p.pinyinInitials,description:(p.departments||[]).map(d=>d.name).join(' / ')})));
const states=[{value:'unconfigured',label:'未配置'},{value:'participating',label:'参与'},{value:'excluded',label:'不参与'}];
const coefficientFields=[['difficulty','难度'],['stage','最终设计阶段'],['result','项目结果']];
const rulesReady=computed(()=>item.value?.coefficientRulesVersion===1 && coefficientFields.every(([key])=>Array.isArray(item.value?.coefficientRules?.[key])&&item.value.coefficientRules[key].length));
const canSave=computed(()=>rulesReady.value&&item.value?.abilities.canWrite&&!saving.value&&!conflict.value);
function ruleOptions(key){
 const options=[{value:'',label:'请选择（待完善）'},...(item.value?.coefficientRules?.[key]||[]).map(rule=>({value:rule.name,label:rule.name}))];
 const original=item.value?.config;
 if(item.value?.historicalCoefficientFields?.includes(key)||(!rulesReady.value&&(original?.[key+'Name']||original?.[key+'Coefficient']!=null)))options.push({value:'__history__',label:`${original[key+'Name']||'未填写名称'}（${rulesReady.value?'历史配置':'已保存'}）`});
 return options;
}
function selectedRule(key){
 const name=draft.value[key+'Name'],coefficient=draft.value[key+'Coefficient'];
 if(!name&&coefficient===null)return '';
 return (item.value.coefficientRules?.[key]||[]).some(rule=>rule.name===name&&coefficient!==null&&Number(rule.coefficient)===Number(coefficient))?name:'__history__';
}
function selectRule(key,value){
 const rule=value==='__history__'?{name:item.value.config[key+'Name'],coefficient:item.value.config[key+'Coefficient']}:(item.value.coefficientRules?.[key]||[]).find(rule=>rule.name===value);
 draft.value[key+'Name']=rule?.name||'';draft.value[key+'Coefficient']=rule?.coefficient??null;
}
watch(dirty,v=>emit('dirty-change',v));watch(saving,v=>emit('busy-change',v));
async function load(){
 const n=++seq,who=identity.value;loading.value=true;error.value='';conflict.value=false;
 try {const result=await areaApi.detail(props.projectId);if(n!==seq||disposed||who!==identity.value)return;
 item.value=result.item; const c=structuredClone(result.item.config);
 for(const role of areaRoles)c.roles[role.key] ||= {state:'unconfigured',people:[]};
 for(const role of Object.values(c.roles))role.people=role.people.map(p=>({userId:p.userId,percent:p.percent}));
 draft.value=c;baseline.value=JSON.stringify(c);
 }catch(e){if(n===seq&&!disposed)error.value=Number(e.status)===404?'面积计分未接入。':e.message||'读取失败，请重试。';}finally{if(n===seq)loading.value=false;}
 try{const d=await taskApi.employees();if(n===seq&&!disposed&&who===identity.value){employees.value=d.items||[];directoryError.value='';}}catch{if(n===seq&&!disposed)directoryError.value='人员目录读取失败，已有分配保留，请重试。';}
}
watch(()=>[props.projectId,identity.value],()=>{item.value=draft.value=null;baseline.value='';void load();},{immediate:true});
function stateChanged(role){if(role.state!=='participating')role.people=[];else if(!role.people.length)role.people.push({userId:'',percent:'100'});}
function optionsFor(role,index){const values=employeeOptions.value.filter(p=>!role.people.some((x,i)=>i!==index&&x.userId===p.value));const selected=role.people[index]?.userId;if(selected&&!values.some(p=>p.value===selected)){const name=item.value.roles.flatMap(r=>r.people).find(p=>p.userId===selected)?.name||selected;values.push({value:selected,label:name+'（历史人员）'});}return values;}
function total(role){return role.people.reduce((s,p)=>s+Math.round(Number(p.percent)*10000),0)/10000;}
async function save(){
 if(!canSave.value)return;
 for(const role of Object.values(draft.value.roles))if(role.state==='participating'&&(!role.people.length||role.people.some(p=>!p.userId||!Number.isFinite(Number(p.percent))||Number(p.percent)<=0)||total(role)!==100)){error.value='参与岗位须选择人员，各人比例大于0且合计100%。';return;}
 saving.value=true;error.value='';const who=identity.value;
 const payload=JSON.parse(JSON.stringify(draft.value));
 for(const key of ['difficultyCoefficient','stageCoefficient','resultCoefficient','spatialCoefficient'])payload[key]=payload[key]===''||payload[key]===null?null:String(payload[key]);
 for(const role of Object.values(payload.roles))for(const person of role.people)person.percent=String(person.percent);
 try {await areaApi.save(props.projectId,{...payload,expectedRevision:item.value.revision,designAreaSourceVersion:item.value.designAreaSourceVersion});if(disposed||who!==identity.value)return;baseline.value=JSON.stringify(draft.value);emit('saved');emit('close');}
 catch(e){if(who===identity.value){error.value=e.message||'保存失败，输入已保留，请重试。';conflict.value=Number(e.status)===409;}}finally{if(who===identity.value)saving.value=false;}
}
function close(){if(saving.value)return;if(dirty.value)discardOpen.value=true;else emit('close');}
function discard(){seq++;draft.value=null;baseline.value='';discardOpen.value=false;emit('close');}
function beforeUnload(e){if(dirty.value||saving.value){e.preventDefault();e.returnValue='';}}
window.addEventListener('beforeunload',beforeUnload);onBeforeUnmount(()=>{disposed=true;seq++;window.removeEventListener('beforeunload',beforeUnload);emit('dirty-change',false);emit('busy-change',false);});
defineExpose({discard,isDirty:()=>dirty.value});
</script>
<template>
 <PlatformDetailDrawer open labelled-by="area-editor-title" :suspended="suspended||discardOpen" :close-on-backdrop="!saving" :close-on-escape="!saving" @close="close">
 <section class="as-area-editor" :class="{'as-presales-theme':presalesTheme}"><header class="as-accounting-head"><div><h2 id="area-editor-title">维护面积计分</h2><p>{{item?.name}}</p></div><button type="button" class="as-button as-button--secondary" :disabled="saving" @click="close">关闭</button></header>
 <p v-if="loading" role="status">正在读取计分资料…</p><p v-if="error" role="alert" class="as-accounting-error">{{error}}</p>
 <p v-if="directoryError" role="alert">{{directoryError}} <button type="button" class="as-task-text-button" :disabled="dirty||saving" @click="load">重新读取</button></p>
 <p v-if="conflict" role="status">当前输入已保留。请先核对最新资料，再重新填写；不会自动覆盖他人的修改。</p>
 <button v-if="conflict" type="button" class="as-button as-button--secondary" @click="discardOpen=true">放弃当前输入并关闭</button>
 <form v-if="draft" @submit.prevent="save"><p class="as-area-formula">绩效面积＝设计面积 × 难度系数 × 设计阶段系数 × 项目结果系数</p><p>设计面积：<strong>{{item.designArea??'未填写'}} ㎡</strong> · 仅在基本信息中维护。当前绩效面积：{{areaText(item.performanceArea)}} ㎡</p>
 <p v-if="!rulesReady" role="status">固定计分规则未接入，当前资料仅可查看。</p>
 <fieldset :disabled="!canSave"><legend>项目系数</legend><div v-for="[key,label] in coefficientFields" :key="key" class="as-area-coefficient"><label>{{label}}<PlatformSelect :model-value="selectedRule(key)" :options="ruleOptions(key)" :aria-label="label" @update:model-value="selectRule(key,$event)" /></label><label>{{label}}系数<input :value="draft[key+'Coefficient']??''" :aria-label="label+'系数'" readonly placeholder="待完善"></label><p v-if="rulesReady&&selectedRule(key)==='__history__'" class="as-accounting-note">历史配置，保持原值计算；重新选择后使用固定规则。</p></div></fieldset>
 <fieldset v-for="role in areaRoles" :key="role.key" :disabled="!canSave"><legend>{{role.label}} <span v-if="role.coefficient">× {{role.coefficient}}</span></legend>
 <label>{{role.label}}参与状态<PlatformSelect v-model="draft.roles[role.key].state" :options="states" :aria-label="role.label+'参与状态'" @update:model-value="stateChanged(draft.roles[role.key])" /></label>
 <label v-if="role.key==='spatial'">空间设计系数<input v-model="draft.spatialCoefficient" aria-label="空间设计系数" type="number" min="0" max="1000" step="0.000001" placeholder="未填写"></label>
 <template v-if="draft.roles[role.key].state==='participating'"><div v-for="(person,i) in draft.roles[role.key].people" :key="i" class="as-area-assignment"><label>人员<PlatformSearchSelect v-model="person.userId" :options="optionsFor(draft.roles[role.key],i)" :aria-label="role.label+'人员'+(i+1)" :clearable="false" placeholder="选择钉钉人员" /></label><label>比例（%）<input v-model="person.percent" type="number" min="0.0001" max="100" step="0.0001" :aria-label="role.label+'比例'+(i+1)"></label><button type="button" class="as-button as-button--secondary" :aria-label="'移除'+role.label+'人员'+(i+1)" @click="draft.roles[role.key].people.splice(i,1)">移除</button></div><p>分配合计 {{total(draft.roles[role.key])}}%（须为100%） <button type="button" class="as-task-text-button" @click="draft.roles[role.key].people.push({userId:'',percent:''})">添加人员</button></p></template>
 <p v-else>{{draft.roles[role.key].state==='excluded'?'明确不参与，岗位计分记0。':'待完善，暂不计算。'}}</p></fieldset>
 <footer class="as-area-editor-actions"><button type="button" class="as-button as-button--secondary" :disabled="saving" @click="close">取消</button><button type="submit" class="as-button as-button--primary" :disabled="!canSave">{{saving?'保存中…':'保存并生效'}}</button></footer></form></section>
 </PlatformDetailDrawer><UnsavedChangesDialog :open="discardOpen" :layer="3300" @cancel="discardOpen=false" @confirm="discard" />
</template>
