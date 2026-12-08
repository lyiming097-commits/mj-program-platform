<script setup>
import { loginSessionPrincipalKey } from "@/features/dingTalkSessionRecovery";
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import PresalesProjectInfo from '@/components/PresalesProjectInfo.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import { usePresalesProjectInfo } from '@/composables/usePresalesProjectInfo';

const props = defineProps({ project: { type:Object, required:true }, session:Object, active:Boolean, suspended:Boolean });
const emit = defineEmits(['dirty-change','busy-change','saved','reload']);
const error=ref(''), conflict=ref(false), documentsBusy=ref(false), confirmReload=ref(false), saved=ref(false);
const identity=computed(()=>loginSessionPrincipalKey(props.session));
const metadata=usePresalesProjectInfo({
  project:()=>props.project, enabled:()=>props.active && !props.suspended,
  includeFacility:()=>true,
  beforeSave:async()=>{if(conflict.value) throw new Error('资料已变化，当前输入已保留，请重新读取后核对。');},
  onSaved:item=>{error.value='';saved.value=true;emit('saved',item);},
  onError:reason=>{error.value=reason.message || '资料自动保存失败，输入已保留。';if(Number(reason.status)===409)conflict.value=true;},
});
const {values,editable,errors,saving,pending,flush}=metadata;
const busy=computed(()=>saving.value || documentsBusy.value);
watch(pending,value=>emit('dirty-change',value),{immediate:true});
watch(busy,value=>emit('busy-change',value),{immediate:true});
function discard(){metadata.discard();error.value='';conflict.value=false;confirmReload.value=false;}
async function reload(){discard();await nextTick();emit('reload');}
function focus(){document.querySelector('#as-platform-project-metadata input:not(:disabled)')?.focus();}
onBeforeUnmount(()=>{emit('dirty-change',false);emit('busy-change',false);});
defineExpose({discard,focus});
</script>
<template>
  <div id="as-platform-project-metadata" class="as-platform-project-metadata">
    <div class="as-platform-save-state" role="status"><span>{{ saving?'正在保存资料…':pending?'修改尚未保存':saved?'资料已自动保存':'修改后自动保存' }}</span><button v-if="pending && !conflict" type="button" class="as-task-text-button" :disabled="busy || suspended" @click="flush().catch(()=>{})">重试保存</button></div>
    <p v-if="error" class="as-project-view-error" role="alert">{{ error }} <button type="button" class="as-task-text-button" :disabled="busy" @click="pending?confirmReload=true:reload()">重新读取资料</button></p>
    <PresalesProjectInfo platform-view :values="values" :errors="errors" :editable="editable && !busy && !conflict" :supported-fields="project.supportedPresalesProjectInfoFields || []" :project-id="project.id" :source-crm-id="project.sourceCrmId" :identity-key="identity" @change="(key,value)=>values[key]=value" @documents-busy-change="documentsBusy=$event" />
    <UnsavedChangesDialog :open="confirmReload" @cancel="confirmReload=false" @confirm="reload" />
  </div>
</template>
