<script setup>
import {ref,watch,onBeforeUnmount} from 'vue';
import {apiGet,apiUpload,apiFetchRaw} from '../../api.js';
const props=defineProps({task:Object,canUpload:Boolean,disabled:Boolean});
const emit=defineEmits(['busy-change']);
const rows=ref([]),error=ref(''),uploading=ref(false),fileInput=ref(null);let generation=0;
async function load(){const current=++generation;error.value='';try{const data=await apiGet('/api/production-scheduling/attachments',{objectType:'workshop_task',objectId:props.task.id,pageSize:100});if(current===generation)rows.value=[...new Map([...(props.task.attachments||[]),...data.items].map(x=>[x.id,x])).values()];}catch(e){if(current===generation)error.value=e.message;}}
watch(()=>props.task.id,()=>{rows.value=props.task.attachments||[];void load();},{immediate:true});
async function upload(e){const file=e.target.files?.[0];if(!file||uploading.value)return;uploading.value=true;emit('busy-change',true);error.value='';try{const body=new FormData();body.set('objectType','workshop_task');body.set('objectId',props.task.id);body.set('file',file);await apiUpload('/api/production-scheduling/attachments',body);await load();if(fileInput.value)fileInput.value.value='';}catch(e){error.value=e.message;}finally{uploading.value=false;emit('busy-change',false);}}
async function download(row){try{const response=await apiFetchRaw('/api/production-scheduling/attachments/'+row.id);const url=URL.createObjectURL(await response.blob());const a=document.createElement('a');a.href=url;a.download=row.filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),10000);}catch(e){error.value=e.message;}}
onBeforeUnmount(()=>{generation++;emit('busy-change',false);});
</script>
<template><div class="ps-attachments"><p v-if="!rows.length">尚无图纸或附件。</p><button v-for="row in rows" :key="row.id" class="pm-link" type="button" @click="download(row)">{{row.filename}}</button><label v-if="canUpload" class="pm-field">上传图纸或附件（每个最多 25 MB）<input ref="fileInput" type="file" aria-label="上传图纸或附件" :disabled="disabled||uploading" @change="upload"/></label><p v-if="uploading" role="status">正在上传，请稍候…</p><p v-if="error" role="alert" class="pm-inline-warning">{{error}} <button class="pm-link" @click="load">重试读取</button></p></div></template>
<style scoped>.ps-attachments{display:grid;gap:12px}.ps-attachments input{max-width:100%}</style>
