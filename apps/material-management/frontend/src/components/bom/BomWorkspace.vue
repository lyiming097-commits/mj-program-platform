<script setup>
import {computed, nextTick, onBeforeUnmount, onMounted, provide, reactive, ref, watch} from 'vue';
import {X} from '@lucide/vue';
import {PlatformDetailDrawer} from '@platform-ui';
import {apiGet} from '@/api';
import {PRODUCT_ARCHIVE_WORKSPACE_CONTEXT_KEY} from './ProductArchiveWorkspaceContext_web';
import {createOriginalBomContext} from './originalContext';
import BaseBomPage from './ProductArchiveBaseBomPage_web.vue';
import BomSettings from './BomSettings.vue';
import BomDialogs from './BomDialogs.vue';
import BomProductPanel from './BomProductPanel.vue';
import ActionConfirmDialog from '../materials/ActionConfirmDialog.vue';
import './original.css';

const props=defineProps({permissions:Object,page:String,suspended:Boolean});
const emit=defineEmits(['dirty-change','busy-change']);
const baseBomView=ref(new URLSearchParams(location.search).get('view') || 'structures');
if(!['structures','materials','combinations'].includes(baseBomView.value))baseBomView.value='structures';
const bomManagementSettingsView=ref('baseBomMaintenance');
const activeModule=computed(()=>props.page==='settings'?'systemSettings':'baseBom');
const systemSettingsView=ref('bomManagement');
const products=ref([]), productCategoryRows=ref([]), productListLoading=ref(false), error=ref('');
const baseBomMaterialChange=ref(null),pendingBaseBomMaterialDetail=ref(null),baseDirty=ref(false),archiveSaving=ref(false),pageKey=ref(0);
const busySources=reactive({}),dirtySources=reactive({});
const selectedProduct=ref(null),overlayProduct=ref(null),productOpen=ref(false),productLoading=ref(false);
const action=ref(null),confirmBusy=ref(false),confirmError=ref('');
let context, sequence=0, productRequest=0;
const canManageBaseBomManagement=computed(()=>props.permissions?.canMaintain===true);
const productFieldPermissions=reactive({canManage:props.permissions?.canManage===true});
watch(()=>props.permissions?.canManage,v=>productFieldPermissions.canManage=v===true);
function notify(message){if(/^(物料|标准BOM|BOM组合|BOM权限|BOM分组)已(保存|新增|删除|恢复)$/.test(message)){error.value='';return;}error.value=String(message||'');}
function getProduct(id){return products.value.find(p=>String(p.id)===String(id));}
function mergeProduct(row){
 const id=String(row.id),i=products.value.findIndex(p=>p.id===id),previous=i<0?{}:products.value[i];
 const item={...previous,...row,id,bomRows:row.bomRows?context.normalizeBaseBomMaterials(row.bomRows):(previous.bomRows||[]),bomCombinationRows:row.bomCombinationRows?context.normalizeBomCombinations(row.bomCombinationRows):(previous.bomCombinationRows||[])};
 if(i<0)products.value.push(item);else products.value[i]=item;
 if(String(overlayProduct.value?.id)===id)overlayProduct.value=item;
 if(String(selectedProduct.value?.id)===id)selectedProduct.value=item;
 return item;
}
async function loadProductDirectory(){
 productListLoading.value=true;
 try{const rows=[];let page=1,pages=1;do{const data=await apiGet(`/api/material-management/products/?pageSize=200&page=${page}`);rows.push(...data.items);pages=data.totalPages||1;page++;}while(page<=pages);for(const row of rows)mergeProduct(row);}
 catch(e){error.value=e.message;}finally{productListLoading.value=false;}
}
async function loadProductDetail(id){const data=await apiGet(`/api/material-management/products/${id}/`);return mergeProduct(data.item);}
function askConfirm(options){if(confirmBusy.value)return;action.value=options;confirmError.value='';}
async function confirmAction(){if(confirmBusy.value||!action.value)return;confirmBusy.value=true;try{await action.value.action?.();action.value=null;}catch(e){confirmError.value=e.message;}finally{confirmBusy.value=false;}}
function requestNavigationWithDiscard(fn){if(busy.value)return;if(dirty.value)askConfirm({title:'是否放弃修改',message:'尚未保存的修改将丢失。',confirmText:'确认放弃',cancelText:'继续编辑',action:()=>{discard();fn();}});else fn();}
function selectView(id){requestNavigationWithDiscard(()=>{baseBomView.value=id;const q=new URLSearchParams(location.search);q.set('view',id);history.replaceState(history.state,'',`${location.pathname}?${q}`);});}
function setBaseBomDraftDirty(value){baseDirty.value=Boolean(value);}
function reportState(key, state){dirtySources[key]=!!state.dirty;busySources[key]=!!state.busy;}
function discard(){baseDirty.value=false;for(const key of Object.keys(dirtySources))dirtySources[key]=false;context.discardBaseBomMaintenanceSettingsChanges?.();context.discardBomGroupSettingsChanges?.();context.closeProductBomCombination();pageKey.value++;}
function openProductBomMaterialDetail(material){requestNavigationWithDiscard(()=>{productOpen.value=false;pendingBaseBomMaterialDetail.value={requestId:++sequence,material:{...material,id:Number(material.materialId||material.id)}};});}
async function openProduct(product){
 const request=++productRequest;
 overlayProduct.value=null;productOpen.value=true;productLoading.value=true;error.value='';
 try{const data=await apiGet(`/api/material-management/products/${product.id||product.productId}/`);if(request===productRequest)overlayProduct.value=mergeProduct(data.item);}
 catch(e){if(request===productRequest)error.value=e.message;}
 finally{if(request===productRequest)productLoading.value=false;}
}
function closeProduct(){productRequest++;productOpen.value=false;productLoading.value=false;}
function applyBaseBomMaterialChange(item){baseBomMaterialChange.value={requestId:++sequence,item,material:item};}
function floatingLayerBinding(id){return {id,bringToFront:()=>id==='baseBomDetail'?80:120,release:()=>{}};}
const adapters={canManageBaseBomManagement,baseBomView,products,productCategoryRows,productListLoading,getProduct,notify,
 openOverlayProductDrawerFromBaseBom:openProduct,openOverlayProductDrawerBomTab:openProduct,openProductDrawerBomTab:openProduct,
 loadProductDetail,selectedProduct,overlayProduct,snapshotForm:value=>JSON.stringify(value),archiveSaving,
 currentProductBomCombinationGroupOptions:computed(()=>context.productBomCombinationGroupOptions(selectedProduct.value?.bomCombinationRows||[])),
 overlayProductBomCombinationGroupOptions:computed(()=>context.productBomCombinationGroupOptions(overlayProduct.value?.bomCombinationRows||[])),
 overlayProductBomCombinationGroupId:ref(''),selectedProductBomCombinationGroupId:ref(''),
 ensureProductBomCombinationEditMode:(_action,product,combination,options={})=>!!product && (combination?context.productBomCombinationCanEdit(combination):context.productBomCombinationGroupCanCreate(options.groupId||context.productBomCombinationForm.bomGroupId)||context.productBomConfiguredGroups.value.length>0),
 openProductBomBind:()=>selectView('structures'),openProductBomImport:()=>selectView('structures'),openProductBomCreate:()=>selectView('materials'),
 saveProductBomQuantity:()=>selectView('structures'),requestUnbindProductBom:()=>selectView('structures'),
 askConfirm,archiveEndpoint:part=>'/api/material-management'+part,
 applyProductBomBindingResponse:response=>response.product?mergeProduct(response.product):null,
 formatApiError:reason=>reason?.message||String(reason),openProductBomMaterialDetail,pendingBaseBomMaterialDetail,setBaseBomDraftDirty,
 requestNavigationWithDiscard,applyBaseBomMaterialChange,formatShortDateTime:value=>value?new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}):'-',
 productFieldPermissions,floatingLayerBinding,baseBomMaterialChange,activeModule,systemSettingsView,bomManagementSettingsView,
 productDrawerTitle:product=>[product?.name,product?.model].filter(Boolean).join(' · '),reportState};
context=createOriginalBomContext(adapters);
context.reportState=reportState;
context.canAccessBaseBomManagement=computed(()=>props.permissions?.canView===true);
const dirty=computed(()=>baseDirty.value||Object.values(dirtySources).some(Boolean)||context.baseBomMaintenanceDirty.value||context.bomGroupDirty.value||context.productBomCombinationDirty.value);
const busy=computed(()=>archiveSaving.value||confirmBusy.value||Object.values(busySources).some(Boolean)||context.baseBomMaintenanceSettingsSaving.value||context.bomGroupSettingsSaving.value||context.productBomCombinationSaving.value);
watch(dirty,v=>emit('dirty-change',v),{flush:'sync'});watch(busy,v=>emit('busy-change',v),{flush:'sync'});
provide(PRODUCT_ARCHIVE_WORKSPACE_CONTEXT_KEY,context);
watch(()=>props.page,()=>{error.value='';if(props.page==='settings'){context.loadBaseBomMaintenanceSettings();context.loadBomGroupSettings();if(props.permissions?.canManage)context.loadProductPermissionDirectory();}},{immediate:true});
watch(()=>context.baseBomMaintenanceSourcePicker.query,()=>context.expandBaseBomMaintenanceDepartmentPickerDefaults?.());
watch(()=>context.bomGroupSourcePicker.query,()=>context.expandBomGroupDepartmentPickerDefaults?.());
onMounted(()=>{loadProductDirectory();context.loadBaseBomMaintenanceSettings();context.loadBomGroupSettings();const materialId=new URLSearchParams(location.search).get("materialId");if(materialId)nextTick(()=>openProductBomMaterialDetail({id:materialId}));});
onBeforeUnmount(()=>{productRequest++;context.cleanupTableLongDrag?.();emit('dirty-change',false);emit('busy-change',false);});
defineExpose({discard});
</script>

<template>
<section class="bom-migrated flex h-full min-h-0 min-w-0 flex-col overflow-hidden bg-white" :inert="suspended||action||undefined" aria-label="BOM管理">
  <nav class="flex h-[48px] shrink-0 items-center gap-1 border-b border-slate-100 bg-white px-3" :aria-label="page==='settings'?'BOM设置':'BOM视图'">
    <template v-if="page!=='settings'"><button v-for="tab in [{id:'structures',label:'产品BOM'},{id:'materials',label:'物料档案'},{id:'combinations',label:'物料组合'}]" :key="tab.id" type="button" class="h-8 rounded-md px-3 text-sm font-semibold" :class="baseBomView===tab.id?'bg-slate-900 text-white':'text-slate-500 hover:bg-slate-100'" :aria-current="baseBomView===tab.id?'page':undefined" :disabled="busy" @click="selectView(tab.id)">{{tab.label}}</button></template>
    <template v-else><button v-for="tab in [{id:'baseBomMaintenance',label:'BOM权限'},{id:'bomGroups',label:'BOM分组设置'}]" :key="tab.id" type="button" class="h-8 rounded-md px-3 text-sm font-semibold" :class="bomManagementSettingsView===tab.id?'bg-slate-900 text-white':'text-slate-500 hover:bg-slate-100'" :disabled="busy" @click="requestNavigationWithDiscard(()=>bomManagementSettingsView=tab.id)">{{tab.label}}</button></template>
  </nav>
  <div v-if="error" class="flex shrink-0 items-center justify-between border-b border-red-100 bg-red-50 px-3 py-2 text-sm text-red-700" role="alert">{{error}}<button aria-label="关闭错误提示" @click="error=''"><X :size="16"/></button></div>
  <template v-if="page==='settings'"><BomSettings v-if="permissions.canManage" :inert="context.baseBomMaintenanceSettingsSaving.value || context.bomGroupSettingsSaving.value || undefined"/><p v-else class="p-4 text-sm text-slate-500">当前账号没有BOM设置权限。</p><BaseBomPage :key="'drawer-'+pageKey" drawer-only/></template>
  <BaseBomPage v-else :key="pageKey"/>
  <BomDialogs/>
  <PlatformDetailDrawer :open="productOpen" labelled-by="bom-related-product-title" :suspended="!!action || context.productBomCombinationOpen.value" @close="closeProduct">
    <section class="bom-migrated bom-related-product flex h-full min-h-0 flex-col">
    <header class="flex shrink-0 items-center justify-between border-b border-slate-200 bg-white p-4"><strong id="bom-related-product-title">关联产品 · {{overlayProduct?.name||(productLoading?'正在加载':'加载失败')}}</strong><button aria-label="关闭关联产品" @click="closeProduct"><X :size="18"/></button></header>
    <p v-if="!productLoading && !overlayProduct && error" class="p-4 text-sm text-red-700" role="alert">{{error}}</p>
    <p v-if="productLoading" role="status">正在加载产品…</p>
    <div v-else-if="overlayProduct" class="h-full overflow-auto bg-[#F6F7F9] p-4"><BomProductPanel/></div>
    </section>
  </PlatformDetailDrawer>
</section>
<ActionConfirmDialog :open="!!action" :title="action?.title||'确认操作'" :message="action?.message||''" :busy="confirmBusy" :error="confirmError" :confirm-label="action?.confirmText||'确认'" :cancel-label="action?.cancelText||'取消'" @cancel="action=null" @confirm="confirmAction"/>
</template>

<style>
.platform-detail-drawer-root:has(.bom-related-product) { z-index: 100; }
.platform-detail-drawer-root:has(.bom-related-product) .platform-detail-drawer-panel { width: min(92vw, 1180px); }
</style>
