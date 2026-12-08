<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { PresalesSearchSelect as PlatformSearchSelect } from '@/presalesSelects';
import { apiPatch } from '@/api';
import { taskApi } from '@/presalesTasksApi';
import { personnelNames } from '@/presalesProjectDetail';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';

const props=defineProps({project:{type:Object,required:true},active:Boolean,suspended:Boolean});
const emit=defineEmits(['dirty-change','busy-change','editing-change','saved','reload']);
const roles={design:'设计负责人',solution:'方案负责人',tender:'招投标负责人',commercial:'商务负责人'};
const values=reactive({design:'',solution:'',tender:'',commercial:''}),baseline=ref({});
const employees=ref([]),loading=ref(false),saving=ref(false),editing=ref(false),error=ref(''),directoryError=ref(''),conflict=ref(false),saved=ref(false),discardAction=ref('');
const editButton=ref(null),form=ref(null);
let version='',generation=0,directorySequence=0,disposed=false;
const projectLeads=project=>({...project.nodes?.find(n=>n.nodeKey==='early-approval')?.businessData?.projectLeads,...project.projectLeads});
const leads=computed(()=>projectLeads(props.project));
const cards=computed(()=>[
  {key:'sales',label:'销售负责人',name:props.project.ownerName || '未分派'},
  ...Object.entries(roles).map(([key,label])=>({key,label,name:personnelNames(leads.value[key]) || '未分派'})),
]);
const supported=role=>props.project.supportedPresalesPersonnelRoles?.includes(role)===true;
const canMaintain=computed(()=>props.project.permissions?.canManage===true && !props.project.deletedAt);
const connected=computed(()=>Object.keys(roles).some(supported));
const dirty=computed(()=>Object.keys(roles).some(key=>values[key]!==baseline.value[key]));
const available=computed(()=>canMaintain.value && props.active && !props.suspended && !saving.value);
const editable=computed(()=>editing.value && available.value && !loading.value && !directoryError.value && !conflict.value);
const options=computed(()=>employees.value.map(p=>({value:String(p.userId),label:p.name,pinyin:p.pinyin,pinyinInitials:p.pinyinInitials,description:(p.departments||[]).map(d=>d.name).join(' / '),searchText:p.departmentPathText || ''})));
function restore(project=props.project){
  const source=projectLeads(project);
  for(const key of Object.keys(roles))values[key]=source[key]?.members?.[0]?.userId || source[key]?.userId || '';
  baseline.value={...values};version=project.presalesPersonnelVersion;error.value='';conflict.value=false;saved.value=false;
}
function discard(){generation++;directorySequence++;loading.value=false;editing.value=false;discardAction.value='';directoryError.value='';restore();}
async function directory(){
  const seq=generation,request=++directorySequence;loading.value=true;directoryError.value='';
  try{const response=await taskApi.employees();if(seq===generation&&request===directorySequence&&!disposed)employees.value=response.items || [];}
  catch(reason){if(seq===generation&&request===directorySequence&&!disposed)directoryError.value=reason.message || '员工目录读取失败，请重试。';}
  finally{if(seq===generation&&request===directorySequence&&!disposed)loading.value=false;}
}
async function startEditing(){
  if(!available.value)return;
  restore();editing.value=true;await directory();await nextTick();
  form.value?.querySelector('[role=combobox]:not([disabled])')?.focus({preventScroll:true});
}
async function cancelEditing(){
  if(!available.value)return;
  if(dirty.value){discardAction.value='cancel';return;}
  discard();await nextTick();editButton.value?.focus({preventScroll:true});
}
async function confirmDiscard(){
  const action=discardAction.value;discard();await nextTick();
  if(action==='reload')emit('reload');else editButton.value?.focus({preventScroll:true});
}
async function save(){
  if(!editable.value || !dirty.value)return;
  const seq=generation,id=props.project.id;error.value='';saving.value=true;
  try{
    const changed=Object.fromEntries(Object.keys(roles).filter(k=>supported(k)&&values[k]!==baseline.value[k]).map(k=>[k,values[k]]));
    const response=await apiPatch(`/api/after-sales-2/projects/${id}`,{presalesProjectPersonnel:changed,expectedPersonnelVersion:version});
    if(disposed || seq!==generation)return;
    if(String(response.item?.id)!==String(id))throw new Error('保存返回的项目不一致，请重新读取后核对。');
    restore(response.item);editing.value=false;emit('saved',response.item);await nextTick();saved.value=true;editButton.value?.focus({preventScroll:true});
  }catch(reason){if(seq===generation&&!disposed){error.value=reason.message || '保存失败，选择已保留，请重试。';conflict.value=Number(reason.status)===409;}}
  finally{if(seq===generation&&!disposed)saving.value=false;}
}
watch(()=>[props.project.id,props.project.presalesPersonnelVersion],(value,previous)=>{
  if(value[0]!==previous?.[0])discard();
  else if(!dirty.value&&!saving.value)restore();
},{immediate:true,flush:'sync'});
watch(editing,value=>emit('editing-change',value),{immediate:true,flush:'sync'});
watch(dirty,value=>{if(value)saved.value=false;emit('dirty-change',value);},{immediate:true,flush:'sync'});
watch(saving,value=>emit('busy-change',value),{immediate:true,flush:'sync'});
onBeforeUnmount(()=>{emit('editing-change',false);disposed=true;generation++;directorySequence++;});
defineExpose({discard});
</script>
<template>
<section class="as-project-view-card as-project-personnel" aria-labelledby="as-project-people-title" :aria-busy="saving">
  <header class="as-project-view-card-head">
    <h2 id="as-project-people-title">项目人员配置</h2>
    <div class="as-project-personnel-actions"><span>5个角色</span>
      <template v-if="canMaintain">
        <template v-if="editing"><button type="submit" form="as-project-personnel-form" class="as-button as-button--primary" :disabled="!editable || !dirty">{{ saving?'正在保存…':'保存人员' }}</button><button type="button" class="as-button as-button--secondary" :disabled="!available" @click="cancelEditing">取消</button></template>
        <button v-else ref="editButton" type="button" class="as-task-text-button" :disabled="!available" @click="startEditing">编辑人员</button>
      </template>
    </div>
  </header>
  <form id="as-project-personnel-form" ref="form" aria-label="项目人员配置资料" @submit.prevent="save">
    <div class="as-project-personnel-cards">
      <div v-for="card in cards" :key="card.key" class="as-project-personnel-card" :data-role="card.key">
        <span class="as-project-personnel-avatar" :class="{'is-empty':card.name==='未分派'}" aria-hidden="true">{{ card.name==='未分派'?'—':card.name.slice(0,1) }}</span>
        <div class="as-project-personnel-content">
          <template v-if="editing && card.key!=='sales'">
            <label :id="'as-personnel-'+card.key">{{ card.label }}</label>
            <PlatformSearchSelect v-model="values[card.key]" :options="options" :selected-label="values[card.key]===baseline[card.key]?personnelNames(leads[card.key]):''" :aria-label="card.label" size="form" :disabled="!editable || !supported(card.key)" :loading="loading" :placeholder="supported(card.key)?'请选择人员':'未接入'" />
            <small v-if="leads[card.key]?.members?.length>1 && values[card.key]===baseline[card.key]">{{ card.name }}</small>
          </template>
          <template v-else><strong>{{ card.name }}</strong><span>{{ card.label }}</span></template>
        </div>
      </div>
    </div>
    <p v-if="editing && !connected" class="as-task-note" role="status">人员选择尚未接入。</p>
    <p v-if="directoryError && editing" class="as-project-view-error" role="alert">{{ directoryError }} <button type="button" class="as-task-text-button" @click="directory">重试读取人员</button></p>
    <p v-if="error" class="as-project-view-error" role="alert">{{ error }} <button v-if="conflict" type="button" class="as-task-text-button" @click="discardAction='reload'">重新读取人员</button></p>
    <p v-if="saved || dirty" class="as-project-personnel-status" role="status">{{ saved?'人员已保存':'选择尚未保存' }}</p>
  </form>
  <UnsavedChangesDialog :open="Boolean(discardAction)" @cancel="discardAction=''" @confirm="confirmDiscard" />
</section>
</template>
<style scoped>
.as-project-personnel { container-type:inline-size; --personnel-card-gap:12px; --personnel-avatar-size:36px; }
.as-project-personnel-cards { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:var(--personnel-card-gap); }
.as-project-personnel-card { display:flex; gap:10px; align-items:center; min-width:0; padding:14px 12px; border:1px solid var(--as-border); border-radius:10px; background:var(--as-panel); }
.as-project-personnel-avatar { display:grid; place-items:center; flex:0 0 var(--personnel-avatar-size); width:var(--personnel-avatar-size); height:var(--personnel-avatar-size); border-radius:50%; background:var(--ps-blue-soft); color:var(--as-primary); font-size:16px; font-weight:600; }
.as-project-personnel-avatar.is-empty { color:var(--as-muted); background:var(--as-soft); }
.as-project-personnel-content { display:grid; gap:4px; flex:1; min-width:0; overflow-wrap:anywhere; }
.as-project-personnel-content strong { font-size:14px; font-weight:600; line-height:1.5; }
.as-project-personnel-content :is(span,label,small) { font-size:12px; color:var(--as-muted); line-height:1.5; }
.as-project-personnel-content label { display:block; }
.as-project-personnel-actions { display:flex; align-items:center; flex-wrap:wrap; gap:12px; }
.as-project-personnel-actions > span,.as-project-personnel-status { font-size:12px; color:var(--as-muted); }
.as-project-personnel-status { margin:12px 0 0; }
.as-project-personnel .as-project-view-error { margin:12px 0 0; }
@container (min-width:640px) { .as-project-personnel-cards { grid-template-columns:repeat(3,minmax(0,1fr)); } }
@container (min-width:960px) { .as-project-personnel-cards { grid-template-columns:repeat(5,minmax(0,1fr)); } }
</style>
