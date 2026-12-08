<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { PresalesDatePicker as PlatformDatePicker } from "@/presalesSelects";
import { PresalesSelect as PlatformSelect } from "@/presalesSelects";
import { serviceApi } from '@/serviceApi';
import { presalesAreaErrors, presalesCountError, PROJECT_LEVEL_FIELDS, projectLevelParts, projectLevelLabel, projectLevelPayload, PRESALES_PROJECT_URGENCIES } from '@/presalesProjectInfo';
import PresalesProjectLevelFields from '@/components/PresalesProjectLevelFields.vue';
import { presentNumber, projectDate } from '@/presalesProjectDetail';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';

const props=defineProps({project:{type:Object,required:true},active:Boolean,suspended:Boolean,amount:String,crmError:String,projectTypes:{type:Array,default:()=>[]}});
const emit=defineEmits(['dirty-change','busy-change','editing-change','saved','reload']);
const values=reactive({totalArea:'',designArea:'',classroomCount:'',spaceCount:'',buildingName:'',projectLevel:'',projectImportanceLevel:'',projectAmountLevel:'',urgency:'',expectedBidAt:''});
const baseline=ref(''),saving=ref(false),editing=ref(false),error=ref(''),conflict=ref(false),discardAction=ref(''),saved=ref(false);
const form=ref(null),editButton=ref(null),moreOpen=ref(false);
let version='',generation=0,disposed=false;
const projectInfo=item=>item.businessData?.projectInfo || item.businessData?.projectInfoRecords?.['early-approval'] || {};
const info=computed(()=>projectInfo(props.project));
const description=computed(()=>info.value.info ?? props.project.summary ?? '');
const supports=key=>props.project.supportedPresalesProjectInfoFields?.includes(key)===true;
const levelsSupported=computed(()=>PROJECT_LEVEL_FIELDS.every(supports));
const canMaintain=computed(()=>props.project.permissions?.canManage===true && !props.project.deletedAt);
const available=computed(()=>canMaintain.value && props.active && !props.suspended && !saving.value);
const editable=computed(()=>editing.value && available.value && !conflict.value);
const basicFields=computed(()=>[
  {key:'sourceCrmId',label:'CRM关联编号',readonly:true},
  {key:'buildingName',label:'教学楼',supported:supports('buildingName'),inputmode:'text',maxlength:255},
  {key:'classroomCount',label:'教室数量',unit:'间',supported:supports('classroomCount'),inputmode:'numeric'},
  {key:'amount',label:'项目金额',unit:'万元',readonly:true},
  {key:'type',label:'项目类型',readonly:true},
  {key:'totalArea',label:'项目总面积',unit:'㎡',supported:true,inputmode:'decimal'},
  {key:'designArea',label:'设计面积',unit:'㎡',supported:true,inputmode:'decimal'},
  {key:'spaceCount',label:'空间数量',unit:'个',supported:supports('spaceCount'),inputmode:'numeric'},
]);
const fieldLabel=field=>field.unit ? `${field.label}（${field.unit}）` : field.label;
function display(field){
  if(field.key==='sourceCrmId')return props.project.sourceCrmId || '未关联CRM';
  if(field.key==='amount')return props.crmError ? '读取失败' : props.amount || '未填写';
  if(field.key==='type')return props.crmError ? '读取失败' : props.projectTypes.join('、') || '未填写';
  if(!field.supported)return '未接入';
  if(['totalArea','designArea'].includes(field.key))return presentNumber(info.value[field.key]) || '未填写';
  const value=info.value[field.key];
  return value==null || value==='' ? '未填写' : value;
}
const signature=()=>JSON.stringify(values);
const dirty=computed(()=>signature()!==baseline.value);
const errors=computed(()=>({...presalesAreaErrors(values),
  classroomCount:supports('classroomCount')?presalesCountError(values.classroomCount,'教室数量'):'',
  spaceCount:supports('spaceCount')?presalesCountError(values.spaceCount,'空间数量'):'',
  buildingName:supports('buildingName') && values.buildingName.length>255?'教学楼名称最多255字':''}));
function restore(item=props.project){
  const source=projectInfo(item);
  Object.assign(values,Object.fromEntries(Object.keys(values).map(key=>[key,source[key]==null?'':String(source[key])])));
  Object.assign(values,projectLevelParts(source));
  baseline.value=signature();version=item.draftVersion;
  error.value='';conflict.value=false;discardAction.value='';saved.value=false;
}
watch(()=>[props.project.id,props.project.draftVersion,props.project.businessData?.projectInfo],(next,previous)=>{
  if(next[0]!==previous?.[0]){generation++;editing.value=false;restore();}
  else if(!dirty.value && !saving.value)restore();
},{immediate:true,deep:true,flush:'sync'});
watch(editing,value=>emit('editing-change',value),{immediate:true,flush:'sync'});
watch(dirty,value=>emit('dirty-change',value),{immediate:true,flush:'sync'});
watch(saving,value=>emit('busy-change',value),{immediate:true,flush:'sync'});
function discard(){generation++;editing.value=false;restore();}
async function startEditing(){
  if(!available.value)return;
  restore();editing.value=true;
  await nextTick();form.value?.querySelector('input:not(:disabled)')?.focus({preventScroll:true});
}
async function cancelEditing(){
  if(!available.value)return;
  if(dirty.value){discardAction.value='cancel';return;}
  discard();await nextTick();editButton.value?.focus({preventScroll:true});
}
async function confirmDiscard(){
  const action=discardAction.value;
  discard();await nextTick();
  if(action==='reload')emit('reload');
  else editButton.value?.focus({preventScroll:true});
}
async function save(){
  if(!editable.value || !dirty.value)return;
  const invalid=Object.values(errors.value).find(Boolean);
  if(invalid){error.value=invalid;return;}
  const seq=generation,id=props.project.id;
  saving.value=true;error.value='';
  try{
    const response=await serviceApi.updatePresalesProjectInfo(id,{
      totalArea:values.totalArea.trim() || null,designArea:values.designArea.trim() || null,...projectLevelPayload(values,levelsSupported.value),urgency:values.urgency,expectedBidAt:values.expectedBidAt || null,
      ...(supports('buildingName')?{buildingName:values.buildingName.trim()}:{}),
      ...Object.fromEntries(['classroomCount','spaceCount'].filter(supports).map(key=>[key,values[key].trim()===''?null:Number(values[key].trim())])),
    },version);
    if(disposed || seq!==generation || props.project.id!==id)return;
    const item=response.item || response;
    if(String(item.id)!==String(id))throw new Error('保存返回的项目不一致，请重新读取后核对。');
    restore(item);editing.value=false;emit('saved',item);
    // Keep the parent busy until it has adopted the returned project version.
    await nextTick();
    if(!disposed && seq===generation){saved.value=true;editButton.value?.focus({preventScroll:true});}
  }catch(reason){
    if(!disposed && seq===generation){error.value=reason.message || '保存失败，填写已保留，请重试。';conflict.value=Number(reason.status)===409;}
  }finally{if(!disposed && seq===generation)saving.value=false;}
}
onBeforeUnmount(()=>{emit('editing-change',false);disposed=true;generation++;});
function focus(){document.getElementById('as-project-basic-title')?.focus();}
defineExpose({discard,focus});
</script>

<template>
  <section class="as-project-view-card as-project-overview" aria-labelledby="as-project-basic-title" :aria-busy="saving">
    <header class="as-project-view-card-head">
      <h2 id="as-project-basic-title" tabindex="-1">基本信息</h2>
      <div v-if="canMaintain" class="as-project-overview-actions">
        <template v-if="editing"><button type="submit" form="as-project-basic-form" class="as-button as-button--primary" :disabled="!editable || !dirty">{{ saving?'正在保存…':'保存资料' }}</button><button type="button" class="as-button as-button--secondary" :disabled="!available" @click="cancelEditing">取消</button></template>
        <button v-else ref="editButton" type="button" class="as-task-text-button" :disabled="!available" @click="startEditing">编辑资料</button>
      </div>
    </header>
    <p v-if="project.sourceCrmId" class="as-task-note">CRM提供客户、销售负责人、金额和项目类型；教学楼、数量、面积及等级由售前维护。</p>
    <p class="as-project-overview-description-label">项目概况</p><p class="as-project-read-description">{{ description }}</p>
    <form v-if="editing && canMaintain" id="as-project-basic-form" ref="form" class="as-project-overview-fields as-project-overview-form" aria-label="基本信息资料" @submit.prevent="save">
      <div v-for="field in basicFields" :key="field.key" class="as-field" :class="{'as-project-overview-amount':field.key==='amount'}">
        <template v-if="!field.readonly"><label :for="'as-project-basic-'+field.key">{{ fieldLabel(field) }}</label><input :id="'as-project-basic-'+field.key" v-model="values[field.key]" :aria-label="field.label" :inputmode="field.inputmode" :maxlength="field.maxlength" :placeholder="field.supported?'未填写':'未接入'" :disabled="!editable || !field.supported" :aria-invalid="Boolean(errors[field.key])" :aria-describedby="errors[field.key]?'as-overview-'+field.key+'-error':undefined"><small v-if="errors[field.key]" :id="'as-overview-'+field.key+'-error'" role="alert">{{ errors[field.key] }}</small></template>
        <template v-else><span>{{ fieldLabel(field) }}</span><strong>{{ display(field) }}</strong></template>
      </div>
      <details class="as-project-overview-more" :open="moreOpen" @toggle="moreOpen=$event.target.open"><summary>更多资料</summary><div class="as-project-overview-more-fields">
        <PresalesProjectLevelFields :values="values" :disabled="!editable" :supported="levelsSupported" @change="(key,value)=>values[key]=value" />
        <div class="as-field"><label>紧急程度</label><PlatformSelect v-model="values.urgency" :options="[{value:'',label:'未填写'},...PRESALES_PROJECT_URGENCIES.map(value=>({value,label:value}))]" aria-label="紧急程度" size="form" :disabled="!editable" /></div>
        <div class="as-field"><label>预计招标时间</label><PlatformDatePicker v-model="values.expectedBidAt" aria-label="预计招标时间" :disabled="!editable" /></div>
      </div></details>
    </form>
    <template v-else>
      <dl class="as-project-overview-fields as-project-overview-values"><div v-for="field in basicFields" :key="field.key" :class="{'as-project-overview-amount':field.key==='amount'}"><dt>{{ fieldLabel(field) }}</dt><dd>{{ display(field) }}</dd></div></dl>
      <details class="as-project-overview-more" :open="moreOpen" @toggle="moreOpen=$event.target.open"><summary>更多资料</summary><dl class="as-project-overview-more-fields as-project-overview-values"><div><dt>项目等级</dt><dd>{{ projectLevelLabel(info) }}</dd></div><div><dt>紧急程度</dt><dd>{{ info.urgency || '未填写' }}</dd></div><div><dt>预计招标时间</dt><dd>{{ projectDate(info.expectedBidAt) || '未填写' }}</dd></div></dl></details>
    </template>
    <p class="as-project-overview-status" role="status">{{ saving?'正在保存资料…':dirty?'修改尚未保存':saved?'资料已保存':'' }}</p>
    <p v-if="error" class="as-project-view-error" role="alert">{{ error }} <button v-if="conflict" type="button" class="as-task-text-button" :disabled="!available" @click="discardAction='reload'">重新读取资料</button></p>
    <UnsavedChangesDialog :open="Boolean(discardAction)" @cancel="discardAction=''" @confirm="confirmDiscard" />
  </section>
</template>

<style scoped>
.as-project-overview { --overview-field-label-size:12px; --overview-field-label-gap:8px; --overview-columns:4; --overview-field-gap:16px; }
.as-project-overview-fields { display:grid; grid-template-columns:repeat(var(--overview-columns),minmax(0,1fr)); align-items:start; gap:var(--overview-field-gap); padding-top:16px; border-top:1px solid var(--as-border); margin:12px 0; }
.as-project-overview-form input { width:100%; min-width:0; height:36px; padding:8px 10px; border:1px solid var(--as-border); border-radius:8px; background:var(--as-panel); color:var(--as-text); font:inherit; font-variant-numeric:tabular-nums; }
.as-project-overview-form input:disabled { background:var(--as-soft); color:var(--as-muted); }
.as-project-overview-form input:focus-visible { outline:2px solid var(--as-primary); outline-offset:1px; }
.as-project-overview-form small { color:var(--as-danger); }
.as-project-overview-actions { display:flex; flex-wrap:wrap; align-items:center; gap:8px; }
.as-project-overview-status { margin:8px 0 0; font-size:12px; color:var(--as-muted); }
.as-project-overview-status:empty { display:none; }
.as-project-overview-values { min-width:0; }
.as-project-overview-values div { min-width:0; }
.as-project-overview-values dt,.as-project-overview-form .as-field > :is(label,span) { display:block; font-size:var(--overview-field-label-size); line-height:1.5; font-weight:400; color:var(--as-muted); margin:0 0 var(--overview-field-label-gap); }
.as-project-overview-values dd { display:flex; align-items:center; min-height:36px; margin:0; font-size:14px; line-height:1.5; font-variant-numeric:tabular-nums; overflow-wrap:anywhere; }
.as-project-overview-description-label { margin:0 0 6px; font-size:12px; color:var(--as-muted); }
.as-project-overview-form strong { display:flex; align-items:center; min-height:36px; font-size:14px; font-weight:500; font-variant-numeric:tabular-nums; overflow-wrap:anywhere; }
.as-project-overview-more { grid-column:1/-1; font-size:12px; }
.as-project-overview-more summary { cursor:pointer; color:var(--as-primary); }
.as-project-overview-more-fields { display:grid; grid-template-columns:repeat(var(--overview-columns),minmax(0,1fr)); gap:var(--overview-field-gap); padding-top:12px; margin:0; }
.as-project-overview-form .as-field { display:grid; align-content:start; gap:0; min-width:0; }
.as-project-overview-form .as-field > small { margin-top:4px; }
.as-project-overview-form input { box-sizing:border-box; }
@media (max-width:1180px) { .as-project-overview { --overview-columns:2; --overview-field-gap:12px; } }
</style>
