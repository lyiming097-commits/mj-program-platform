<script setup>
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import {computed,ref,watch,nextTick,useId} from 'vue';
import WarehouseDetailDrawer from '@/components/common/WarehouseDetailDrawer.vue';
import {X} from '@lucide/vue';
import MovementRecordTable from './MovementRecordTable.vue';
import MovementSourceDetail from './MovementSourceDetail.vue';
import {lazyView} from '@/components/common/lazyView.js';
import PurchaseReceiptDialog from './PurchaseReceiptDialog.vue';
import ProductionReceiptDialog from './ProductionReceiptDialog.vue';
import SalesShipmentDialog from './SalesShipmentDialog.vue';
import ProductionIssueDialog from './ProductionIssueDialog.vue';
import SourceRecordWork from './SourceRecordWork.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import {useDraftTransition} from '@/composables/useDraftTransition.js';
import {usePagedWarehouseList} from '@/composables/usePagedWarehouseList.js';
import {useWarehouseToast} from '@/composables/useWarehouseToast.js';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
const props=defineProps({source:{type:Object,default:null},initialTab:{type:String,default:'detail'},kind:String,state:Object,fields:Array,suspended:Boolean,readOnly:Boolean,embedded:Boolean,active:{type:Boolean,default:true},backLabel:{type:String,default:''}});
const PurchaseReturnRecords=lazyView(()=>import('./PurchaseReturnRecords.vue'));
const emit=defineEmits(['close','work','open-record','open-source','advance','saved','busy-change','dirty-change','return','modal-change']);
const feedback=useWarehouseToast();
const titleId=`source-drawer-title-${useId()}`;
const tab=ref('detail'),dirty=ref(false),busy=ref(false),confirmOpen=ref(false),form=ref(null),body=ref(null),workTrigger=ref(null),workFooter=ref(null),formModalOpen=ref(false);
const detailTrigger=ref(null),recordsTrigger=ref(null);
const positions=new Map();
const transition=useDraftTransition({dirty,busy,confirmOpen});
const recordSort=ref('date-desc');
const recordList=usePagedWarehouseList(()=>`source-records:${props.kind}:${props.source?.sourceKey}`,'operations/movement-records',()=>({direction:props.kind,sourceType:props.source?.sourceType,sourceId:props.source?.id,sort:recordSort.value}),{enabled:()=>Boolean(props.source)&&tab.value==='records',direction:()=>props.kind});
const records=recordList.rows;
const detailFields=computed(()=>props.state?.settings?.movementListFields || props.fields || []);
const embedded=computed(()=>props.embedded);
const component=computed(()=>{
  if(props.kind==='inbound'){
    if(['purchase','outsourced'].includes(props.source?.sourceType))return PurchaseReceiptDialog;
    if(props.source?.sourceType==='production')return ProductionReceiptDialog;
  }
  if(props.kind==='outbound'){
    if(props.source?.sourceType==='sales')return SalesShipmentDialog;
    if(props.source?.sourceType==='production')return ProductionIssueDialog;
  }
  return SourceRecordWork;
});
const specializedWork=computed(()=>tab.value==='work'&&component.value!==SourceRecordWork&&!props.readOnly);
const effectiveSuspended=computed(()=>props.suspended||!props.active);
const workProps=computed(()=>({open:true,embedded:true,footerTarget:workFooter.value,record:props.source,suspended:effectiveSuspended.value||confirmOpen.value,
  ...(component.value===PurchaseReceiptDialog?{sourceKind:props.source?.sourceType}:{}),
  ...(component.value===ProductionIssueDialog?{managedNavigation:true}:{}),
}));
const detailContainerProps=computed(()=>props.embedded?{}:{open:Boolean(props.source)&&props.active,suspended:effectiveSuspended.value||confirmOpen.value||formModalOpen.value,labelledBy:titleId});
watch(()=>props.source?.sourceKey,async()=>{tab.value=props.initialTab==='work'?'detail':props.initialTab;formModalOpen.value=false;recordSort.value='date-desc';positions.clear();if(props.initialTab==='work'){await nextTick();work();}},{immediate:true});
watch(()=>formModalOpen.value||confirmOpen.value,value=>emit('modal-change',value),{immediate:true,flush:'sync'});
watch(dirty,value=>emit('dirty-change',value));watch(busy,value=>emit('busy-change',value),{flush:'sync'});
function clearDraft(){form.value?.discardPendingChanges?.();dirty.value=false;emit('dirty-change',false);}
async function showTab(value){
  const fromWork=tab.value==='work';
  if(body.value)positions.set(tab.value,body.value.scrollTop);
  clearDraft();
  formModalOpen.value=false;
  tab.value=value;
  await nextTick();
  if(body.value)body.value.scrollTop=positions.get(value)||0;
  if(!effectiveSuspended.value){
    const target=value==='records'?recordsTrigger.value:value==='work'||fromWork?workTrigger.value:detailTrigger.value;
    (target&&!target.disabled?target:detailTrigger.value)?.focus({preventScroll:true});
  }
}
function switchTab(value){if(value===tab.value||effectiveSuspended.value)return;transition.request(()=>showTab(value));}
function close(){transition.request(()=>{clearDraft();emit('close');});}
function work(){
  if (props.readOnly) { feedback.warning('全部公司仅供查看，请先选择具体公司再办理'); return; }
  if (busy.value) { feedback.info('正在处理当前来源，请稍后再试'); return; }
  if (!props.source?.canWork) { feedback.warning(props.source?.disabledReason || '当前来源不可办理'); return; }
  switchTab('work');
}
function navigate(event,value){
  if (busy.value) { feedback.info('正在处理当前来源，请稍后再打开关联记录'); return; }
  const target=document.activeElement;
  transition.request(()=>{if(dirty.value)clearDraft();emit(event,value,target);});
}
function openRecord(value){if(value?.record)navigate('open-record',value);}
async function saved(value){
  emit('saved',value);
  if(props.kind==='inbound'&&specializedWork.value&&value.ok&&!value.refreshRequired){
    // Let the command release its busy state before disposing its workspace.
    await nextTick();
    await showTab('records');
  }
}
defineExpose({requestClose:close,discardPendingChanges:()=>{transition.cancel();clearDraft();}});
</script>
<template>
  <component :is="embedded?'div':WarehouseDetailDrawer" :class="{'wm-embedded-detail-shell':embedded}" v-bind="detailContainerProps" @close="close">
    <header v-if="!embedded" class="wm-drawer-header"><div><h2 :id="titleId">{{ source?.type }} · 来源单详情</h2><p>{{ source?.number }} · {{ source?.companyName }}</p></div><WarehouseDisabledHint v-if="backLabel" :disabled="busy" :reason="'正在处理当前操作，请稍候'"><button  type="button" class="wm-secondary-button" :disabled="busy" @click="close">{{ backLabel }}</button></WarehouseDisabledHint><WarehouseDisabledHint  :disabled="busy" :reason="'正在处理当前操作，请稍候'" label="关闭来源详情"><button type="button" class="wm-icon-button" aria-label="关闭来源详情" :disabled="busy" @click="close"><X class="h-4 w-4" /></button></WarehouseDisabledHint></header>
    <div v-if="source" ref="body" class="wm-drawer-body wm-source-drawer-body">
      <nav class="wm-tabs" aria-label="来源单视图">
        <WarehouseDisabledHint :disabled="busy" :reason="'正在处理当前操作，请稍候'">
          <button ref="detailTrigger" type="button" class="wm-tab" :class="{active:tab==='detail'}" :disabled="busy" @click="switchTab('detail')">{{ source.sourceType==='purchase'?'订单详情':'单据详情' }}</button>
        </WarehouseDisabledHint>
        <WarehouseDisabledHint v-if="component!==SourceRecordWork" :disabled="readOnly||busy||!source.canWork" :reason="(readOnly||busy ? ((readOnly ? ('全部公司仅供查看，请先选择具体公司') : ('正在处理当前操作，请稍候'))) : (source.disabledReason))">
          <button ref="workTrigger" type="button" class="wm-tab" :class="{active:tab==='work'}" :disabled="readOnly||busy||!source.canWork" :title="readOnly ? '全部公司仅供查看，请选择具体公司' : (source.disabledReason || '办理当前来源')" :aria-describedby="readOnly || source.disabledReason ? 'wm-source-work-note' : undefined" @click="work()">{{ kind==='outbound'?'办理出库':'登记 / 继续收货' }}</button>
        </WarehouseDisabledHint>
        <WarehouseDisabledHint :disabled="busy" :reason="'正在处理当前操作，请稍候'">
          <button ref="recordsTrigger" type="button" class="wm-tab" :class="{active:tab==='records'}" :disabled="busy" @click="switchTab('records')">{{ kind==='inbound'?'入库':'出库' }}记录<template v-if="recordList.result.value.loaded">（{{ recordList.result.value.pagination.total }}）</template></button>
        </WarehouseDisabledHint>
        <WarehouseDisabledHint v-if="source.sourceType==='purchase'" :disabled="busy" :reason="'正在处理当前操作，请稍候'">
          <button type="button" class="wm-tab" :class="{active:tab==='returns'}" :disabled="busy" @click="switchTab('returns')">退货记录</button>
        </WarehouseDisabledHint>
      </nav>
      <p v-if="readOnly || source.disabledReason" id="wm-source-work-note" class="wm-scope-readonly" role="status">{{ readOnly ? '全部公司仅供查看，请选择具体公司办理。' : source.disabledReason }}</p>
      <div :key="tab" class="wm-drawer-tab-content" :class="{ 'wm-drawer-view-active': (specializedWork || tab==='returns') ? Boolean(form) : true }">
        <MovementSourceDetail v-if="tab==='detail'" :source="source" :kind="kind" :fields="detailFields" :read-only="readOnly" />
        <component v-else-if="specializedWork" :is="component" ref="form" :key="source.sourceKey" v-bind="workProps"
          @close="switchTab('detail')" @dirty-change="dirty=$event" @busy-change="busy=$event" @modal-change="formModalOpen=$event"
          @saved="saved" @open-record="openRecord($event?.record?$event:{kind,record:$event})" />
        <SourceRecordWork v-else-if="tab==='work'&&!readOnly" :source="source" :kind="kind" :fields="fields" :read-only="readOnly" @saved="saved" @open-record="openRecord" @advance="emit('advance',$event)" @busy-change="busy=$event" />
        <template v-else-if="tab==='records'"><MovementRecordTable :loading="recordList.result.value.loading" :request-key="recordList.result.value.ticket" :error="recordList.result.value.error" :sort="recordSort" @sort="recordSort=$event" :kind="kind" :records="records" :fields="fields" :read-only="readOnly" @open="openRecord({kind:$event.kind||kind,record:$event})" @advance="emit('advance',$event)" /><WarehousePagination :request-key="recordList.result.value.ticket" :loaded="recordList.result.value.hasResult" v-model:page="recordList.page.value" v-model:page-size="recordList.pageSize.value" :total="recordList.result.value.pagination.total" :loading="recordList.result.value.loading" :show-loading="false" :error="recordList.result.value.error" @retry="recordList.reload()" /></template>
        <PurchaseReturnRecords v-else-if="tab==='returns'" ref="form" :purchase-order-id="source.id" :suspended="effectiveSuspended" @saved="emit('saved',$event)" @dirty-change="dirty=$event" @busy-change="busy=$event" @open-record="openRecord" @open-source="navigate('open-source',$event)" />
      </div>
    </div>
    <footer class="wm-drawer-footer wm-source-footer">
      <div ref="workFooter" v-show="specializedWork" class="wm-source-work-actions" />
      <template v-if="!specializedWork"><span v-if="readOnly" class="wm-muted">全部公司仅供查看，请选择具体公司办理</span><WarehouseDisabledHint v-if="kind==='outbound'&&source?.sourceType==='production'" :disabled="readOnly||busy" :reason="(readOnly ? ('全部公司仅供查看，请先选择具体公司') : ('正在处理当前操作，请稍候'))"><button  type="button" class="wm-secondary-button" :disabled="readOnly||busy" :title="readOnly ? '全部公司仅供查看，请选择具体公司' : '生产退料'" @click="transition.request(()=>emit('return',source))">生产退料</button></WarehouseDisabledHint><WarehouseDisabledHint  :disabled="readOnly||busy||!source?.canWork" :reason="(readOnly||busy ? ((readOnly ? ('全部公司仅供查看，请先选择具体公司') : ('正在处理当前操作，请稍候'))) : (source?.disabledReason))"><button type="button" class="wm-primary-button" :disabled="readOnly||busy||!source?.canWork" :title="readOnly ? '全部公司仅供查看，请选择具体公司' : (source?.disabledReason || '办理当前来源')" :aria-describedby="readOnly || source?.disabledReason ? 'wm-source-work-note' : undefined" @click="work()">办理{{ kind==='inbound'?'入库':'出库' }}</button></WarehouseDisabledHint><WarehouseDisabledHint  :disabled="busy" :reason="'正在处理当前操作，请稍候'"><button type="button" class="wm-secondary-button" :disabled="busy" :title="busy ? '正在处理当前来源' : '关闭来源详情'" @click="close">关闭</button></WarehouseDisabledHint></template>
    </footer>
  </component>
  <UnsavedChangesDialog :open="confirmOpen" @cancel="transition.cancel" @confirm="transition.confirm" />
</template>
