<script setup>
import { ref } from 'vue';
import { apiFetchRaw } from '../../api.js';
defineProps({files:Array});
const error=ref('');
async function open(file,preview){
  try{const response=await apiFetchRaw(`/api/procurement-management/attachments/${file.id}`);const url=URL.createObjectURL(await response.blob());if(preview){const popup=window.open(url,'_blank');if(popup)popup.opener=null;else throw new Error('请允许浏览器打开附件窗口');}else{const a=document.createElement('a');a.href=url;a.download=file.filename;a.click();}setTimeout(()=>URL.revokeObjectURL(url),60000);}
  catch(cause){error.value=cause.message||'附件读取失败';}
}
</script>
<template><div v-for="file in files||[]" :key="file.id" class="pm-toolbar"><span>{{file.filename}}</span><button class="pm-link" type="button" @click="open(file,true)">查看</button><button class="pm-link" type="button" @click="open(file,false)">下载</button></div><span v-if="!files?.length" class="pm-muted">未上传</span><p v-if="error" role="alert">{{error}}</p></template>
