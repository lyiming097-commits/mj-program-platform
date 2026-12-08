<script setup>
import { computed, ref, watch } from 'vue';
import { FileSpreadsheet, X } from '@lucide/vue';
import { PlatformDetailDrawer } from '@platform-ui';
import { apiPost, apiUpload } from '@/api';
import { downloadFile } from '@/materials';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
const props=defineProps({open:Boolean,suspended:Boolean});const emit=defineEmits(['close','saved','dirty-change','busy-change']);
const file=ref(null),preview=ref(null),busy=ref(false),error=ref(''),confirmOpen=ref(false);
const dirty=computed(()=>props.open && !!file.value);
watch(dirty,v=>emit('dirty-change',v),{flush:'sync'});watch(busy,v=>emit('busy-change',v),{flush:'sync'});
watch(()=>props.open,()=>{file.value=null;preview.value=null;error.value='';confirmOpen.value=false;});
function close(){if(busy.value)return;if(dirty.value)confirmOpen.value=true;else emit('close');}
function discard(){if(busy.value)return;file.value=null;confirmOpen.value=false;emit('close');}
async function template(){try{await downloadFile('/api/material-management/materials/export/?template=1','物料导入模板.xlsx');}catch(reason){error.value=reason.message;}}
async function read(){if(!file.value || busy.value)return;busy.value=true;error.value='';try{const form=new FormData();form.append('file',file.value);preview.value=await apiUpload('/api/material-management/imports/materials/preview/',form);}catch(reason){error.value=reason.message;}finally{busy.value=false;}}
async function apply(){if(!preview.value?.token || busy.value)return;busy.value=true;error.value='';try{const data=await apiPost('/api/material-management/imports/materials/apply/',{token:preview.value.token},{timeoutMs:120000});file.value=null;emit('saved',data.created);emit('close');}catch(reason){error.value=reason.message;}finally{busy.value=false;}}
defineExpose({discard});
</script>
<template><PlatformDetailDrawer :open="open" labelled-by="material-import-title" :suspended="suspended || confirmOpen" @close="close"><header class="mm-drawer-header"><span class="mm-business-icon"><FileSpreadsheet :size="21" /></span><div class="mm-grow"><h2 id="material-import-title">导入物料</h2><p>先校验表格，再确认新增</p></div><button class="mm-icon-button" aria-label="关闭物料导入" :disabled="busy" @click="close"><X :size="20" /></button></header><div class="mm-drawer-body"><section class="mm-detail-section"><h3>选择文件</h3><p class="mm-help">支持 .xlsx，每次最多 1000 行、5 MB。物料代码已存在时会提示错误，不覆盖已有资料。</p><button class="mm-text-button" :disabled="busy" @click="template">下载导入模板</button><label class="mm-field">物料 Excel 文件<input type="file" accept=".xlsx" :disabled="busy" @change="file=$event.target.files[0] || null;preview=null;error=''" /></label><button class="mm-button" :disabled="!file || busy" @click="read">{{busy?'处理中…':'校验并预览'}}</button></section><section v-if="preview" class="mm-detail-section"><h3>校验结果</h3><p role="status">共 {{preview.total}} 行，{{preview.errors.length}} 项错误</p><ul v-if="preview.errors.length" class="mm-error"><li v-for="(item,index) in preview.errors" :key="index">第 {{item.row}} 行：{{item.error}}</li></ul><p v-else class="mm-help">校验通过。点击下方“确认导入”后写入物料档案。</p><div class="mm-table-scroll"><table class="mm-table" aria-label="导入物料预览"><thead><tr><th>行号</th><th>物料代码</th><th>物料名称</th><th>单位</th></tr></thead><tbody><tr v-for="row in preview.rows" :key="row.rowNumber"><td>{{row.rowNumber}}</td><td>{{row.materialCode}}</td><td>{{row.materialName}}</td><td>{{row.unit}}</td></tr></tbody></table></div></section></div><p v-if="error" class="mm-save-error" role="alert">{{error}}</p><footer class="mm-drawer-footer"><button class="mm-button" :disabled="busy" @click="close">取消</button><button class="mm-button is-primary" :disabled="busy || !preview?.token" @click="apply">{{busy?'处理中…':'确认导入'}}</button></footer></PlatformDetailDrawer><UnsavedChangesDialog :open="confirmOpen" @cancel="confirmOpen=false" @confirm="discard" /></template>
