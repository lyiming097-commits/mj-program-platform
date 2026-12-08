<script setup>
import { loginSessionPrincipalKey } from "@/features/dingTalkSessionRecovery";
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { apiGet, apiPatch, apiPost } from '@/api';
import { taskApi } from '@/presalesTasksApi';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
const props=defineProps({task:{type:Object,required:true},session:Object,enabled:Boolean,blocked:Boolean});
const emit=defineEmits(['dirty-change','busy-change','changed','items-change']);
const text=ref(''),saved=ref(''),draftRevision=ref(0),loading=ref(false),busy=ref(false),error=ref(''),success=ref(''),items=ref([]),total=ref(0),page=ref(1),needsReload=ref(false),discardOpen=ref(false),serverWritable=ref(false);
const identity=computed(()=>loginSessionPrincipalKey(props.session));
const dirty=computed(()=>text.value!==saved.value);
const writable=computed(()=>props.enabled&&serverWritable.value&&props.task.abilities?.canReply!==false&&!['pending_review','completed','cancelled'].includes(props.task.status));
const roleCapabilities=computed(()=>props.task.supportedTaskCapabilities?.includes('roleActionsV1'));
const canSubmit=computed(()=>roleCapabilities.value && (props.task.requiresReview?props.task.abilities?.canSubmit:props.task.abilities?.canComplete));
const canDraft=computed(()=>roleCapabilities.value && props.task.abilities?.canSaveDraft===true);
const root=computed(()=>`/api/after-sales-2/presales/tasks/${props.task.id}`);
let seq=0,disposed=false,retry;
function discard(){text.value=saved.value;discardOpen.value=false;}
async function load({more=false}={}){
 if(!props.enabled)return;
 const n=++seq,who=identity.value;loading.value=true;error.value='';
 const next=more?page.value+1:1;
 try{const results=await Promise.all([apiGet(root.value+'/comments',{page:next}),...(!more?[apiGet(root.value+'/draft')]:[])]);if(n!==seq||who!==identity.value||disposed)return;
   items.value=more?[...items.value,...results[0].items]:results[0].items;total.value=results[0].total;page.value=next;serverWritable.value=results[0].abilities.canWrite;emit('items-change',items.value);
   if(!more){text.value=saved.value=results[1].item.text;draftRevision.value=results[1].item.revision;needsReload.value=false;}
 }catch(e){if(n===seq){error.value=Number(e.status)===404?'回复与个人草稿尚未接入。':e.message;if([403,404].includes(Number(e.status))){items.value=[];text.value=saved.value='';serverWritable.value=false;emit('items-change',[]);}}}
 finally{if(n===seq)loading.value=false;}
}
function reload(){if(dirty.value)discardOpen.value=true;else void load();}
async function save(mode){
 if(busy.value||props.blocked||needsReload.value||!writable.value||loading.value)return;
 if(mode!=='draft'&&!text.value.trim()){error.value='请填写回复或成果说明';return;}
 if(mode==='draft'&&!canDraft.value)return;
 if(mode==='submit'&&!canSubmit.value){error.value='请先开始任务后再提交成果';return;}
 const content=JSON.stringify({mode,text:text.value,revision:props.task.revision,draftRevision:draftRevision.value});
 if(!retry||retry.content!==content)retry={content,key:crypto.randomUUID()};
 busy.value=true;error.value=success.value='';const who=identity.value;
 try{
   let result;
   if(mode==='draft')result=await apiPatch(root.value+'/draft',{text:text.value,expectedRevision:draftRevision.value,taskRevision:props.task.revision});
   else if(mode==='reply')result=await apiPost(root.value+'/comments',{text:text.value,requestKey:retry.key,expectedRevision:props.task.revision,draftRevision:draftRevision.value});
   else result=await taskApi.transition(props.task.id,{action:props.task.requiresReview?'submit':'complete',expectedRevision:props.task.revision,submissionText:text.value,draftRevision:draftRevision.value,submissionRequestKey:retry.key});
   if(who!==identity.value||disposed)return;
   if(mode==='draft'){draftRevision.value=result.item.revision;saved.value=text.value;success.value='个人草稿已保存，仅当前账号可见';}
   else {text.value=saved.value='';success.value=mode==='reply'?'回复已发表':'成果已提交';retry=null;await load();emit('changed',mode==='submit');}
 }catch(e){if(who===identity.value){error.value=e.message;needsReload.value=Number(e.status)===409;}}
 finally{busy.value=false;}
}
watch(dirty,v=>emit('dirty-change',v),{immediate:true});watch(busy,v=>emit('busy-change',v),{immediate:true});
watch(()=>[props.task.id,identity.value,props.enabled],()=>{seq++;items.value=[];text.value=saved.value='';serverWritable.value=false;emit('items-change',[]);if(props.enabled)void load();},{immediate:true});
watch(()=>props.task.revision,()=>{if(!dirty.value&&!busy.value)void load();});
onBeforeUnmount(()=>{disposed=true;seq++;emit('dirty-change',false);emit('busy-change',false);});defineExpose({discard});
</script>
<template>
<section class="as-task-collaboration" aria-label="回复与个人草稿" :aria-busy="loading||busy">
<h3>负责人提交产出与回复</h3>
<p v-if="!enabled" role="status" class="as-task-note">回复与个人草稿尚未接入。</p>
<template v-else><p class="as-task-note">个人草稿只保存文字。上方附件为正式任务附件，有权查看任务的人员均可访问。</p>
<p v-if="error" role="alert" class="as-task-danger-text">{{ error }}</p><p v-if="success" role="status">{{ success }}</p><p v-if="loading" role="status">正在读取回复和本人草稿…</p>
<label for="as-task-reply">进展回复 / 成果说明</label><textarea id="as-task-reply" v-model="text" maxlength="10000" rows="4" :disabled="busy||blocked||loading||!writable" />
<div class="as-task-collaboration-actions"><button type="button" class="as-button as-button--primary" :disabled="!writable||busy||blocked||loading||needsReload||!canSubmit" @click="save('submit')">保存并{{ task.requiresReview?'提交审核':'完成任务' }}</button><button type="button" class="as-button as-button--secondary" :disabled="!writable||busy||blocked||loading||needsReload" @click="save('reply')">发表回复</button><button type="button" class="as-button as-button--secondary" :disabled="!writable||busy||blocked||loading||needsReload||!dirty||!canDraft" @click="save('draft')">仅保存草稿</button><button type="button" class="as-task-text-button" :disabled="busy||blocked||loading" @click="reload">重新读取草稿</button></div>
<p v-if="!roleCapabilities" class="as-task-note">任务角色能力未接入，成果提交及草稿写入暂不可用。</p><p v-else-if="!canSubmit" class="as-task-note">{{ task.abilities?.submitDisabledReason }}</p>
<p v-if="!writable" class="as-task-note">当前任务或项目为只读状态，可查看协作动态和本人已保存草稿。</p><p v-else-if="task.status==='not_started'" class="as-task-note">请先开始任务；已填写内容可先保存为个人草稿。</p>
<p v-if="needsReload" role="status" class="as-task-note">数据已变化，输入已保留，请重新读取后核对。任务版本冲突时还需重新读取任务。</p>
<p class="as-task-note">协作动态已读取 {{ items.length }} / {{ total }} 条回复。</p><button v-if="items.length<total" type="button" class="as-task-text-button" :disabled="busy||blocked||loading" @click="load({more:true})">加载更早的回复</button>
</template>
<UnsavedChangesDialog :open="discardOpen" @cancel="discardOpen=false" @confirm="discard();load()" />
</section>
</template>
<style scoped>
.as-task-collaboration { margin-top:20px; border-top:1px solid var(--as-border); padding-top:16px; }.as-task-collaboration label{display:block;margin:12px 0 8px;}.as-task-collaboration textarea{box-sizing:border-box;width:100%;border:1px solid var(--as-border);border-radius:8px;padding:10px;background:var(--as-panel);font:inherit;color:var(--as-text);}.as-task-collaboration-actions{display:flex;flex-wrap:wrap;gap:10px;margin-top:12px;}
</style>
