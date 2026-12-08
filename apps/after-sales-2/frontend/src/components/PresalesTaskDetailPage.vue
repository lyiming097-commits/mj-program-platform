<script setup>
import { loginSessionPrincipalKey } from "@/features/dingTalkSessionRecovery";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { taskApi, taskError } from "@/presalesTasksApi";
import PresalesTaskDrawer from "@/components/PresalesTaskDrawer.vue";

const props=defineProps({collaboration:Boolean,taskId:{type:[String,Number],required:true},session:Object,suspended:Boolean,initialTab:{type:String,default:"info"},backLabel:{type:String,default:"返回任务中心"}});
const emit=defineEmits(["back","changed","dirty-change","busy-change","open-project","tab-change"]);
const drawer=ref(null),options=ref(null),error=ref("");
const identity=computed(()=>loginSessionPrincipalKey(props.session));
let sequence=0,disposed=false;
async function loadOptions(){
  const seq=++sequence,who=identity.value;error.value="";
  try{const result=await taskApi.options();if(!disposed&&seq===sequence&&who===identity.value)options.value=result;}
  catch(reason){if(!disposed&&seq===sequence)error.value=taskError(reason);}
}
watch(identity,()=>{options.value=null;void loadOptions();},{immediate:true});
onBeforeUnmount(()=>{disposed=true;sequence++;});
defineExpose({discard:()=>drawer.value?.discard(),isDirty:()=>drawer.value?.isDirty()});
</script>

<template>
  <div class="as-page as-task-detail-page">
    <p v-if="error" role="alert" class="as-project-view-error">{{ error }} <button type="button" class="as-task-text-button" @click="loadOptions">重新读取任务选项</button></p>
    <PresalesTaskDrawer :platform-view="collaboration" :collaboration="collaboration" ref="drawer" :key="String(taskId)" open page-view :back-label="backLabel" :task-id="taskId" :initial-tab="initialTab" :options="options" :session="session" :suspended="suspended" @close="emit('back')" @changed="emit('changed',$event)" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)" @open-project="emit('open-project',$event)" @tab-change="emit('tab-change',$event)" />
  </div>
</template>
