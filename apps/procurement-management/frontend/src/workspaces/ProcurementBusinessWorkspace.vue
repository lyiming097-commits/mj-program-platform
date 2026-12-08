<script setup>
import { computed, defineAsyncComponent, ref, watch } from 'vue';
import { useProcurementBusiness } from '../composables/procurement-business.js';
import ProcurementDisabledHint from '../components/procurement/ProcurementDisabledHint.vue';
import ProcurementLoadingState from '../components/common/ProcurementLoadingState.vue';
import ProcurementWorkspace from './ProcurementWorkspace.vue';
import { STANDALONE_WORKSPACES, standaloneWorkspace } from '../domain/workspace-navigation.js';
import { workspaceView } from '../domain/workspace-navigation.js';

import { SETTINGS_PAGES } from '../domain/settings-navigation.js';
const ProcurementSettingsWorkspace=defineAsyncComponent(()=>import('./ProcurementSettingsWorkspace.vue'));
const WorkshopSchedulingWorkspace=defineAsyncComponent(()=>import('./WorkshopSchedulingWorkspace.vue'));
const SettlementWorkspace=defineAsyncComponent(()=>import('./SettlementWorkspace.vue'));
const SupplierRelationsWorkspace=defineAsyncComponent(()=>import('./SupplierRelationsWorkspace.vue'));
const TaskSystemWorkspace=defineAsyncComponent(()=>import('./TaskSystemWorkspace.vue'));

const props=defineProps({identity:String,page:String,search:String,suspended:Boolean,requestLeave:Function,canManageApp:Boolean});
const emit=defineEmits(['navigate','dirty-change','busy-change','select-ledger','permissions-saved','permission-confirm-change','ledgers-updated','auth-required']);
const business=useProcurementBusiness();
const {state,loading,ready,warning,reload,busy,settingsLoading,settingsError,ensureBusinessSettings}=business;
function retrySettings(){void ensureBusinessSettings({force:true}).catch(()=>{});}
const childBusy=ref(false);
watch(()=>busy.value||childBusy.value,v=>emit('busy-change',v),{immediate:true,flush:'sync'});
const child=ref(null);
const taskPages=['purchaseTasks',...STANDALONE_WORKSPACES.map(item=>item.id),'bomBreakdown','inventoryMerge','technicalEvaluation','productionTask'];

const needsFull=computed(()=>{
 if(SETTINGS_PAGES.includes(props.page)||['supplierRelations','workshopScheduling','taskSystem','settlement','payment','inputInvoice','auxiliaryFees'].includes(props.page))return false;
 if(workspaceView(props.page,props.search,true)==='plan')return false;
 if(props.page==='stock'||workspaceView(props.page,props.search,true)==='stock')return false;
 if(props.page==='purchaseTasks'&&['workflow','progress'].includes(workspaceView(props.page,props.search,true)))return false;
 if(props.page==='bomBreakdown'&&new URLSearchParams(props.search).has('task'))return false;
 return true;
});
const fullResource=business.fullResource;
function loadModule(){void business.ensureFullData().catch(()=>{});}
watch([ready,needsFull,()=>state.value.context.account],()=>{if(ready.value&&needsFull.value)loadModule();},{immediate:true});
defineExpose({
  discard:()=>child.value?.discard(),
  prepareLeave:(options)=>{if(props.page==='workshopScheduling'&&!child.value?.prepareLeave)throw new Error('正在连接生产排程，请稍候。');return child.value?.prepareLeave?.(options);},
  resume:()=>child.value?.resume?.(),
  navigationGuardOptions:(...args)=>child.value?.navigationGuardOptions?.(...args),
});
</script>
<template>
  <p v-if="ready && settingsError && page!=='workshopScheduling'" class="pm-warning" role="alert">采购设置暂不可用：{{settingsError}} <ProcurementDisabledHint :disabled="settingsLoading" reason="正在读取采购设置，请稍候。"><button type="button" class="pm-button" :disabled="settingsLoading" @click="retrySettings">重试采购设置</button></ProcurementDisabledHint></p>
  <section v-if="SETTINGS_PAGES.includes(page) && !canManageApp" class="pm-workspace">
    <h1>无设置权限</h1><p role="alert">仅应用管理员可以访问设置。请联系应用管理员维护采购配置。</p>
  </section>
  <section v-else-if="state.server&&!ready && !SETTINGS_PAGES.includes(page)" class="pm-workspace">
    <h1>{{standaloneWorkspace(page)?.label || '采购任务管理'}}</h1><ProcurementLoadingState v-if="loading" variant="inline" label="正在加载采购后台…" :request-key="`${props.identity || ''}:${props.page || ''}`" />
    <template v-else><p role="alert">{{warning}}</p><button class="pm-button" type="button" @click="reload">重新加载</button><button v-if="canManageApp" class="pm-button" type="button" @click="emit('navigate','/procurement-management/settings/permissions/')">应用权限设置</button></template>
  </section>
  <section v-else-if="needsFull && fullResource.status!=='ready'" class="pm-workspace">
    <ProcurementLoadingState v-if="fullResource.status!=='error'" :variant="('page')" label="正在加载当前模块…" :request-key="page" />
    <template v-else><p role="alert">{{fullResource.error}}</p><button class="pm-button" type="button" @click="loadModule">重试模块数据</button></template>
  </section>
  <component v-else :is="taskPages.includes(page)?ProcurementWorkspace:SETTINGS_PAGES.includes(page)?ProcurementSettingsWorkspace:page==='workshopScheduling'?WorkshopSchedulingWorkspace:['settlement','payment','inputInvoice','auxiliaryFees'].includes(page)?SettlementWorkspace:page==='supplierRelations'?SupplierRelationsWorkspace:page==='taskSystem'?TaskSystemWorkspace:null" ref="child" v-bind="props" @navigate="(...args)=>emit('navigate',...args)" @dirty-change="emit('dirty-change',$event)" @busy-change="childBusy=$event" @select-ledger="(...args)=>emit('select-ledger',...args)" @permissions-saved="emit('permissions-saved')" @permission-confirm-change="emit('permission-confirm-change',$event)" @ledgers-updated="emit('ledgers-updated')" @auth-required="emit('auth-required')" />
</template>
