<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { apiGet, apiPost } from '@/api';
import { serviceApi } from '@/serviceApi';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import { PresalesSelect as PlatformSelect } from '@/presalesSelects';
const props=defineProps({projectId:[Number,String],task:Object,node:Object,active:Boolean,editable:Boolean,blocked:Boolean});
const emit=defineEmits(['dirty-change','busy-change']);
const data=ref(null),files=ref([]),loading=ref(false),busy=ref(false),error=ref(''),editing=ref(false),history=ref(false);
const discardOpen=ref(false);let lastRequestContent="";
const historySource=ref('');
const itemId=ref(''),category=ref(''),name=ref(''),selected=ref([]),requestKey=ref(''),baseline=ref('');
const root=computed(()=>`/api/after-sales-2/presales/projects/${props.projectId}/deliverables`);
const signature=()=>JSON.stringify([itemId.value,category.value,name.value,selected.value,history.value,historySource.value]);
const dirty=computed(()=>editing.value && signature()!==baseline.value);
const items=computed(()=>props.node ? (data.value?.items || []).map(i=>{const versions=i.versions.filter(v=>String(v.sourceNodeId)===String(props.node.id));return {...i,versions,latest:versions.find(v=>v.state==='effective')||null};}).filter(i=>i.versions.length) : data.value?.items || []);
const canWrite=computed(()=>data.value?.supported && (props.editable && (props.task || props.node) || data.value?.abilities?.canClassifyHistory));
const itemOptions=computed(()=>[{value:'',label:'新增成果项'},...(data.value?.items || []).map(i=>({value:String(i.id),label:`${i.category} · ${i.name}`}))]);
const currentItem=computed(()=>data.value?.items?.find(i=>String(i.id)===itemId.value));
const roundId=computed(()=>props.task?.roundId || (props.node?.businessData?.schemeRounds || []).at(-1)?.roundId || '');
const historySourceOptions=computed(()=>[...new Map((data.value?.unclassified || []).map(f=>[`${f.targetType}:${f.targetId}`,{value:`${f.targetType}:${f.targetId}`,label:({presales_task:'任务',project_node:'节点',presales_project:'项目需求'})[f.targetType]+' '+f.targetId}])).values()]);
const selectable=computed(()=>!props.task&&!props.node ? (data.value?.unclassified || []).filter(f=>`${f.targetType}:${f.targetId}`===historySource.value) : history.value ? (data.value?.unclassified || []).filter(f=>files.value.some(x=>x.id===f.id)) : files.value);
let generation=0,disposed=false;
function discard(){editing.value=false;selected.value=[];error.value='';}
function start(){itemId.value=category.value=name.value='';selected.value=[];history.value=!props.editable||(!props.task&&!props.node);historySource.value='';requestKey.value=crypto.randomUUID();baseline.value=signature();editing.value=true;}
watch(historySource,()=>selected.value=[]);watch(history,()=>selected.value=[]);
watch(itemId,()=>{if(currentItem.value){category.value=currentItem.value.category;name.value=currentItem.value.name;}});
watch(dirty,v=>emit('dirty-change',v),{flush:'sync'});watch(busy,v=>emit('busy-change',v),{flush:'sync'});
async function load(){
 if(!props.active || dirty.value || busy.value)return;
 const seq=++generation;loading.value=true;error.value='';
 try{const result=await apiGet(root.value,props.task?{sourceTaskId:props.task.id}:{});
   const target=props.task?['presales_task',props.task.id]:props.node?['project_node',props.node.id]:null;
   let attachments=target ? await serviceApi.listAttachments(...target,{pageSize:100}) : {items:result.unclassified || []};
   if(target){const all=[...(attachments.items || [])],size=Number(attachments.pageSize)||100;for(let p=2;p<=Math.ceil(Number(attachments.total || 0)/size);p++){const next=await serviceApi.listAttachments(...target,{pageSize:size,page:p});all.push(...(next.items || []));}attachments={...attachments,items:all};}
   if(disposed||seq!==generation)return;data.value=result;
   files.value=(attachments?.items || []).filter(f=>!['scheme_reason','review_feedback'].includes(f.category)).map(f=>({id:f.id,name:f.originalName || f.name || f.fileName || '附件'}));
 }catch(e){if(seq===generation){error.value=Number(e.status)===404?'成果项管理未接入':e.message;data.value=null;}}
 finally{if(seq===generation)loading.value=false;}
}
async function save(){
 if(!canWrite.value||props.blocked||busy.value||!dirty.value)return;
 const payload={...(itemId.value?{itemId:Number(itemId.value),expectedRevision:currentItem.value.revision}:{}),name:name.value.trim(),category:category.value,
   ...(props.task?{sourceTaskId:props.task.id}:props.node?{sourceNodeId:props.node.id}:historySource.value.startsWith('presales_task:')?{sourceTaskId:Number(historySource.value.split(':')[1])}:historySource.value.startsWith('project_node:')?{sourceNodeId:Number(historySource.value.split(':')[1])}:{sourceProject:true}),roundId:roundId.value,attachmentIds:selected.value,requestKey:requestKey.value,...(history.value?{classifyHistory:true}:{})};
 const content=JSON.stringify({...payload,requestKey:undefined});if(lastRequestContent && lastRequestContent!==content){requestKey.value=crypto.randomUUID();payload.requestKey=requestKey.value;}lastRequestContent=content;
 busy.value=true;error.value='';const seq=generation;
 try{await apiPost(root.value,payload);if(seq!==generation||disposed)return;discard();}
 catch(e){if(seq===generation)error.value=e.message || '保存失败，填写已保留';}
 finally{if(seq===generation)busy.value=false;}
 if(!editing.value)await load();
}
watch(()=>[props.projectId,props.task?.id,props.task?.revision,props.node?.id,props.active],()=>{generation++;if(props.active&&!dirty.value&&!busy.value)void load();},{immediate:true});
onBeforeUnmount(()=>{disposed=true;generation++;emit('dirty-change',false);emit('busy-change',false);});
defineExpose({discard,reload:load});
</script>
<template>
<section class="as-project-view-card as-deliverables" aria-label="成果文件与版本" :aria-busy="loading||busy">
 <header class="as-project-view-card-head"><h2>成果文件与版本</h2><button v-if="canWrite && !editing" type="button" class="as-task-text-button" :disabled="blocked || loading" @click="start">登记成果版本</button><button v-if="!editing" type="button" class="as-task-text-button" :disabled="busy||loading||blocked" @click="load">刷新成果</button></header>
 <p class="as-task-note">按具名成果项保留版本；任务审核通过／无需审核完成、节点真实提交后生效。待审核文件仅在任务内查看。</p>
 <p v-if="error" role="alert" class="as-project-view-error">{{error}}</p>
 <form v-if="editing" class="as-deliverable-form" aria-label="登记成果版本" @submit.prevent="save">
  <label v-if="!task&&!node">历史文件来源<PlatformSelect v-model="historySource" :options="[{value:'',label:'请选择原始来源'},...historySourceOptions]" aria-label="历史文件来源" :disabled="busy||blocked" /></label>
  <label>成果项<PlatformSelect v-model="itemId" :options="itemOptions" aria-label="新增或更新成果项" :disabled="busy||blocked" /></label>
  <label>成果类别<PlatformSelect v-model="category" :options="[{value:'',label:'请选择类别'},...(data?.categories || []).map(value=>({value,label:value}))]" aria-label="成果类别" :disabled="busy||blocked||Boolean(itemId)" /></label>
  <label>成果名称<input v-model="name" aria-label="成果名称" maxlength="200" required :disabled="busy||blocked" /></label>
  <label v-if="data?.abilities?.canClassifyHistory"><input v-model="history" type="checkbox" :disabled="busy||blocked||!editable||(!task&&!node)">历史文件归类（无提交证据仅归类，不生效）</label>
  <fieldset :disabled="busy||blocked"><legend>本版本附件（可多选）</legend><label v-for="f in selectable" :key="f.id"><input v-model="selected" type="checkbox" :value="f.id">{{f.name}}</label><p v-if="!selectable.length" class="as-task-note">暂无可选文件，请先在任务／节点原附件区上传。</p></fieldset>
  <div><button type="submit" class="as-button as-button--primary" :disabled="busy||blocked||!dirty||!name.trim()||!category||!selected.length">{{busy?'正在登记…':'保存成果版本'}}</button><button type="button" class="as-button as-button--secondary" :disabled="busy||blocked" @click="dirty ? discardOpen=true : discard()">取消</button></div>
 </form>
 <div v-for="item in items" :key="item.id" class="as-deliverable-item"><strong>{{item.category}} · {{item.latest?.name || item.name}}</strong><span class="as-task-note">{{item.latest?'最新有效版本 V'+item.latest.number:'尚无有效版本'}}</span><div v-if="item.latest"><a v-for="f in item.latest.attachments" :key="f.id" :href="f.downloadUrl" target="_blank" rel="noopener">{{f.name}}</a></div><details><summary>历史版本与来源（{{item.versions.length}}）</summary><article v-for="v in item.versions" :key="v.id"><p>V{{v.number}} · {{v.name}} · {{({prepared:'待提交',submitted:'已提交／待生效',effective:'已生效',classified:'历史归类'})[v.state]}} · {{v.submittedName || '未记录人员'}} · {{v.createdAt}}</p><p class="as-task-note">来源任务 {{v.sourceTaskId || '—'}} · 节点 {{v.sourceNodeId || '—'}} · 轮次 {{v.roundId || '—'}} · {{v.evidence?.kind || '尚无生效依据'}}</p><a v-for="f in v.attachments" :key="f.id" :href="f.downloadUrl" target="_blank" rel="noopener">{{f.name}}</a></article></details></div>
 <p v-if="data && !items.length" class="as-task-note">暂无已生效成果项。</p><details v-if="data?.unclassified?.length"><summary>未分类历史文件（{{data.unclassified.length}}）</summary><a v-for="f in data.unclassified" :key="f.id" :href="f.downloadUrl" target="_blank" rel="noopener">{{f.name}}</a></details>
<UnsavedChangesDialog :open="discardOpen" @cancel="discardOpen=false" @confirm="discardOpen=false;discard()" />
</section>
</template>
<style scoped>
.as-deliverables{margin-top:16px}.as-deliverable-form{display:grid;gap:12px}.as-deliverable-form label{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.as-deliverable-form input:not([type=checkbox]){font:inherit;border:1px solid var(--as-border);padding:8px;border-radius:6px}.as-deliverable-form fieldset{border:1px solid var(--as-border);border-radius:6px}.as-deliverable-item{border-top:1px solid var(--as-border);padding:12px 0}.as-deliverable-item>span{margin-left:12px}.as-deliverables a{display:inline-block;margin:6px 12px 6px 0;color:var(--as-primary)}.as-deliverables article{padding:8px;background:var(--as-soft);margin-top:8px}.as-deliverables summary{cursor:pointer;margin:8px 0}
</style>
