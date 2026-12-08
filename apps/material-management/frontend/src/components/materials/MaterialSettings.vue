<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { apiGet, apiPut } from '@/api';
import { applyDictionaries } from '@/materials';
import AdminPermissionSettings from '@/components/AdminPermissionSettings.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
const props=defineProps({permissions:Object,session:Object,suspended:Boolean});
const emit=defineEmits(['dirty-change','busy-change','notify']);
const tab=ref('account'),admin=ref(null),permissionDirty=ref(false),busy=ref(false),error=ref(''),loading=ref(false),revision=ref(''),initial=ref(''),confirmOpen=ref(false);
const draft=reactive({materialCategory:'',supplyType:'',workshopProcess:''});
const fields=[{key:'materialCategory',label:'物料分类'},{key:'supplyType',label:'来源类型'},{key:'workshopProcess',label:'车间工艺'}];
const dictionaryDirty=computed(()=>initial.value && JSON.stringify(draft)!==initial.value);
const dirty=computed(()=>!!dictionaryDirty.value || permissionDirty.value);
watch(dirty,v=>emit('dirty-change',v),{flush:'sync'});watch(busy,v=>emit('busy-change',v),{flush:'sync'});
let pending;
function changeTab(id){if(busy.value)return;if(dirty.value){pending=()=>tab.value=id;confirmOpen.value=true;}else tab.value=id;}
function discard(){if(busy.value)return;Object.assign(draft,JSON.parse(initial.value || '{}'));admin.value?.discard();permissionDirty.value=false;confirmOpen.value=false;}
function confirmDiscard(){const action=pending;pending=null;discard();action?.();}
async function load(){loading.value=true;error.value='';try{const data=await apiGet('/api/material-management/settings/');revision.value=data.revision;for(const field of fields)draft[field.key]=data.dictionaries[field.key].join('\n');initial.value=JSON.stringify(draft);}catch(e){error.value=e.message;}finally{loading.value=false;}}
async function save(){if(busy.value)return;busy.value=true;error.value='';try{const dictionaries=Object.fromEntries(fields.map(f=>[f.key,draft[f.key].split('\n').map(v=>v.trim()).filter(Boolean)]));const data=await apiPut('/api/material-management/settings/',{revision:revision.value,dictionaries});revision.value=data.revision;for(const f of fields)draft[f.key]=data.dictionaries[f.key].join('\n');initial.value=JSON.stringify(draft);applyDictionaries(data.dictionaries);emit('notify','基础字典已保存');}catch(e){error.value=e.message;}finally{busy.value=false;}}
defineExpose({discard});onMounted(load);onBeforeUnmount(()=>{emit('dirty-change',false);emit('busy-change',false);});
</script>
<template>
<section class="mm-workspace" aria-labelledby="settings-heading" :inert="confirmOpen || suspended || undefined"><h1 id="settings-heading" class="sr-only">设置</h1>
<nav class="mm-tabbar" aria-label="设置视图"><button v-for="item in [{id:'account',label:'当前权限'},{id:'dictionary',label:'基础字典'},...(permissions.canManage?[{id:'permissions',label:'权限分配'}]:[])]" :key="item.id" class="mm-tab" :class="{active:tab===item.id}" :aria-current="tab===item.id?'page':undefined" @click="changeTab(item.id)">{{item.label}}</button></nav>
<div class="mm-workspace-body"><div class="mm-panel" :class="{'mm-settings-permissions':tab==='permissions'}">
<div v-if="tab==='account'" class="mm-settings-body"><h2>{{session.name || session.nick || session.userId}}</h2><p class="mm-help">{{{admin:'管理员',maintain:'维护人员',view:'查看人员'}[permissions.role] || '无权限'}}</p><table class="mm-table"><thead><tr><th>操作</th><th>当前权限</th></tr></thead><tbody><tr><td>查看和导出物料、BOM</td><td>{{permissions.canView?'允许':'不允许'}}</td></tr><tr><td>维护物料、生产确认及 BOM</td><td>{{permissions.canMaintain?'允许':'不允许'}}</td></tr><tr><td>维护基础字典和权限</td><td>{{permissions.canManage?'允许':'不允许'}}</td></tr></tbody></table><p class="mm-help">业务权限仅在物料管理内生效。代理登录按被代理人的权限判断，操作记录保留实际操作人。</p></div>
<div v-else-if="tab==='dictionary'" class="mm-settings-body"><p class="mm-help">每行一个选项。仍被物料使用的选项不能移除。</p><p v-if="loading" role="status">正在加载…</p><p v-if="error" role="alert" class="mm-error">{{error}}</p><form @submit.prevent="save"><div class="mm-field-grid"><label v-for="f in fields" :key="f.key" class="mm-field">{{f.label}}<textarea v-model="draft[f.key]" :aria-label="f.label" rows="12" :readonly="!permissions.canManage" :disabled="busy || loading" /></label></div><div v-if="permissions.canManage" class="mm-actions"><button type="button" class="mm-button" :disabled="busy || !dictionaryDirty" @click="changeTab('dictionary')">撤销修改</button><button class="mm-button is-primary" :disabled="busy || loading || !dictionaryDirty">{{busy?'保存中…':'保存字典'}}</button></div></form></div>
<div v-else class="mm-permission-container"><AdminPermissionSettings ref="admin" @dirty-change="permissionDirty=$event" @busy-change="busy=$event" @saved="emit('notify','权限已保存，下次进入按新权限生效')" /></div>
</div></div></section><UnsavedChangesDialog :open="confirmOpen" @cancel="confirmOpen=false;pending=null" @confirm="confirmDiscard" />
</template>
