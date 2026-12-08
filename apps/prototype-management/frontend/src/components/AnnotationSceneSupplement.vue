<script setup>
import {onBeforeUnmount,shallowRef,watch} from 'vue';
import CaptureCanvasDialog from './CaptureCanvasDialog.vue';
const props=defineProps({file:Object});const emit=defineEmits(['complete','error']);
const request=shallowRef(null);let generation=0;
watch(()=>props.file,async file=>{
 const current=++generation;request.value=null;if(!file)return;
 let bitmap;
 try{
  if(file.size>12*1024*1024)throw new Error('截图不能超过 12 MB。');
  bitmap=await createImageBitmap(file);if(current!==generation)return;
  if(bitmap.width*bitmap.height>16*1024*1024)throw new Error('截图尺寸过大，请缩小后重试。');
  const canvas=document.createElement('canvas');canvas.width=bitmap.width;canvas.height=bitmap.height;canvas.getContext('2d').drawImage(bitmap,0,0);
  request.value={kind:'select',mode:'screenshot',canvas,title:'确认标记位置',confirmText:'确认标记区域',help:'请在补充截图上框选原标记区域，确认后用于历史定位。'};
 }catch(e){if(current===generation)emit('error',e.message||'截图读取失败。');}finally{bitmap?.close();}
},{immediate:true});
function finish(region){const canvas=request.value?.canvas;request.value=null;emit('complete',region&&canvas?{image:props.file,rect:{x:region.x/canvas.width,y:region.y/canvas.height,width:region.width/canvas.width,height:region.height/canvas.height}}:null);}
onBeforeUnmount(()=>generation++);
</script>
<template><CaptureCanvasDialog v-if="request" :request="request" @complete="finish"/></template>
