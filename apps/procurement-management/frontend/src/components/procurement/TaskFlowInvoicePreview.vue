<script setup>
import {onBeforeUnmount,ref,watch} from 'vue';
const props=defineProps({files:Array});
const previews=ref([]);
function clear(){previews.value.forEach(row=>URL.revokeObjectURL(row.url));}
watch(()=>props.files,files=>{clear();previews.value=(files||[]).map(file=>({name:file.name,type:file.type,url:URL.createObjectURL(file)}));},{immediate:true});
onBeforeUnmount(clear);
</script>
<template>
 <details v-if="previews.length" class="pm-info-section pm-field-wide"><summary>查看发票原件，核对开票方、采购内容和金额</summary><div v-for="row in previews" :key="row.url"><a :href="row.url" target="_blank" rel="noopener">{{row.name}}</a><img v-if="row.type.startsWith('image/')" :src="row.url" :alt="row.name" style="display:block;max-width:100%;max-height:440px;object-fit:contain"/><object v-else-if="row.type==='application/pdf'" :data="row.url" type="application/pdf" :aria-label="row.name" style="width:100%;height:440px"><p>请打开原件查看 PDF。</p></object></div></details>
</template>
