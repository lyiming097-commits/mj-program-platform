<script setup>
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
import { formatDecimal } from '../../domain/stock-quantity.js';
import { formatMoney } from '../../domain/money.js';
import {useFilterCandidateIdentity} from '../../composables/useFilterCandidateIdentity.js';
import {computed,onBeforeUnmount,ref,useId,watch} from 'vue';
import {PlatformSearchSelect} from '@platform-ui';
import UnsavedChangesDialog from '../UnsavedChangesDialog.vue';
import {useProcurementBusiness} from '../../composables/procurement-business.js';
import {PURCHASE_LABELS} from '../../domain/constants.js';
import {prePurchaseGateway as gateway} from '../../data/prepurchase-gateway.js';
import {supplierSupplyGateway} from '../../data/supplier-supply-gateway.js';
import {documentFilters,documentQuery} from '../../domain/prepurchase.js';
import {commonPrePurchaseSuppliers,prePurchaseSupplierTable,prePurchaseReferencePrice,prePurchaseReferencePriceDescription} from '../../domain/prepurchase-suppliers.js';
import {activeFilterKeys} from '../../domain/table-filters.js';

import {canUseBusiness,canViewAllReserves} from '../../domain/access.js';
import DataTable from './DataTable.vue';
import WorkbenchPagination from './WorkbenchPagination.vue';
import WorkbenchReadState from './WorkbenchReadState.vue';
import PrePurchaseTransferDialog from './PrePurchaseTransferDialog.vue';
import PrePurchaseMakingDrawer from './PrePurchaseMakingDrawer.vue';
import PrePurchaseSourceCheck from './PrePurchaseSourceCheck.vue';
import PrePurchaseBalanceDialog from './PrePurchaseBalanceDialog.vue';
import {sourceCheckLabel,preparationSourceUrl} from '../../domain/prepurchase-bom.js';
import BusinessDialog from './BusinessDialog.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import '../../styles/intake-dialog.css';
import '../../styles/intake-compact.css';
import '../../styles/prepurchase-review-dialog.css';
const props=defineProps({state:Object,writable:Boolean,urlSearch:String,suspended:Boolean,requestLeave:Function,toolbarTarget:Object,kind:{type:String,default:'purchase'}});
const outsourcing=computed(()=>props.kind==='outsource');
const orderName=computed(()=>outsourcing.value?'委外单':'采购单');
const supplyName=computed(()=>outsourcing.value?'可加工供应商':'可供货供应商');
const emit=defineEmits(['list-change','open','dirty-change','busy-change']);
const business=useProcurementBusiness();
const result=ref(null), loading=ref(false), error=ref(''), selected=ref(new Map()), coverage=ref(new Map()), coverageLoading=ref(false), coverageError=ref(''), selectionError=ref(''), making=ref(null), adjusting=ref(null), adjust=ref({}), busy=ref(false), discardAdjustment=ref(false);
const employees=computed(()=>(props.state.server.people?.employees||[]).map(row=>({value:row.userId,label:row.name})));
const transferring=ref(null);
const fixedPolicy=computed(()=>props.state.server?.access?.features?.fixedMaterialPurchasers===true);
const allOwners=computed(()=>canViewAllReserves(props.state));
const purchaserOptions=computed(()=>allOwners.value?[{value:'all',label:'全部负责人'},...employees.value]:employees.value.filter(row=>row.value===props.state.context.userId));
const scopeSupported=computed(()=>allOwners.value||props.state.server?.access?.features?.reserveReadScope===true);
const sourceChecksSupported=computed(()=>props.state.server?.access?.features?.prePurchaseBomReconciliation===true);
const sourceReview=ref(null);
const supplierChoices=ref(new Map()),supplierGroupId=useId();
const adjustmentDirty=computed(()=>Boolean(adjusting.value||transferring.value));
watch(adjustmentDirty,value=>emit('dirty-change',value),{flush:'sync'});
function closeAdjustment(){if(!busy.value)discardAdjustment.value=true;}
function clearAdjustment(){discardAdjustment.value=false;adjusting.value=null;}
const params=computed(()=>new URLSearchParams(props.urlSearch)),made=computed(()=>params.value.get('makingView')==='made');
const resultMode=ref(false),visibleResult=computed(()=>resultMode.value===made.value?result.value:null);
const filtersSupported=computed(()=>props.state.server?.access?.features?.prePurchaseDocumentFilters===true);
const filters=computed(()=>documentFilters(props.urlSearch));
const candidatesSupported=computed(()=>props.state.server?.access?.features?.columnFilterCandidates===true);
const tableFilters=computed(()=>({...filters.value,ledgerName:filters.value.ledgerId||filters.value.ledgerName||'',unit:filters.value.unitExact||filters.value.unit||''}));
const candidateIdentity=useFilterCandidateIdentity(()=>props.state);
const candidateScope=computed(()=>JSON.stringify([candidateIdentity.value,props.kind,made.value,request.value]));
const candidateProviders=new Map();
function documentOptions(field){
 if(!candidateProviders.has(field))candidateProviders.set(field,async({q='',page=1,pageSize=50}={})=>{
  const scope=candidateScope.value,mode=made.value;
  const result=await gateway.filterOptions({...request.value,field,optionQuery:q,optionPage:page,pageSize},mode);
  if(scope!==candidateScope.value)throw new Error('筛选范围已变化，请重新打开。');
  return result;
 });
 return candidateProviders.get(field);
}
const filteredFields=computed(()=>activeFilterKeys(filters.value).map(key=>({ledgerId:'ledgerName',unitExact:'unit'}[key]||key)));
const blockedFilters=computed(()=>!filtersSupported.value&&filteredFields.value.length>0&&Boolean(params.value.get(made.value?'madeFilters':'makingFilters')));
const request=computed(()=>{const query=documentQuery(props.urlSearch,props.state.context.account,{headerFilters:filtersSupported.value,kind:props.kind});if(!made.value&&!allOwners.value)query.purchaserUserId=props.state.context.userId;return query;});
const supported=computed(()=>scopeSupported.value&&props.state.server?.access?.features?.prePurchaseMaking===true&&(!outsourcing.value||props.state.server?.access?.features?.preOutsourceMaking===true));
const canWrite=computed(()=>props.writable&&canUseBusiness(props.state)&&supported.value);
const rows=computed(()=>(visibleResult.value?.items||[]).map(row=>made.value?row:{...row,material:`${row.itemSnapshot.itemName} · ${row.itemSnapshot.itemCode}`,unit:row.itemSnapshot.unit,model:row.itemSnapshot.model}));
const columns=computed(()=> (made.value?[['number',`${orderName.value}号`,265],['ledgerName','公司账套',160],['supplierName','供应商',180],['contractNumber','合同号',260],['status','合同 / 采购状态',130],['totalQuantity',outsourcing.value?'加工数量':'采购数量',120],['totalAmount','金额',120],['action','操作',160]]:
 [['selected','选择',65],['ledgerName','公司账套',150],['orderNumber','来源订单',200],['productName','产品',170],...(sourceChecksSupported.value?[['sourceCheck','来源核验',130]]:[]),['material','物料 / 编码',240],['supplier',supplyName.value,260],['referencePrice','含税参考价格（元）',160],['model','规格',160],['unit','单位',70],['requiredDate','需求日期',120],['registeredQuantity','登记数量',110],['orderedQuantity','已制单数量',110],['remainingQuantity','剩余数量',110],['handlerUserId','登记人',110],...(fixedPolicy.value?[['purchaserUserId','采购负责人',130]]:[]),['action','操作',100]]).map(([key,label,width])=>({key,label,width})));
const supplierTable=computed(()=>made.value?{rows:rows.value.map(source=>({...source,source})),rowSpans:{},rowClasses:{}}:prePurchaseSupplierTable(rows.value,coverage.value,columns.value));
async function supplierFilterOptions({q,page,pageSize}){
 const result=await supplierSupplyGateway.suppliers({q,page,pageSize});
 // Both document filters accept supplier names; UUIDs belong to making commands.
 return {...result,items:result.items.map(row=>({value:row.name,label:row.name,description:row.code}))};
}
const filterDefinitions=computed(()=>Object.fromEntries(columns.value.map(column=>{
 const key=column.key;
 let definition={type:'text',searchable:true};
 if(['selected','action','referencePrice','sourceCheck'].includes(key))definition={type:'none'};
 else if(['registeredQuantity','orderedQuantity','remainingQuantity','totalQuantity','totalAmount'].includes(key))definition={type:'number-range'};
 else if(key==='requiredDate')definition={type:'date-range'};
 else if(key==='ledgerName'&&candidatesSupported.value)definition={type:'select',searchable:true,fetchOptions:documentOptions('ledgerId'),fetchKey:candidateScope.value,
  selectedLabel:filters.value.ledgerId?(props.state.server.ledgers?.find(row=>row.id===filters.value.ledgerId)?.name||rows.value.find(row=>row.ledgerId===filters.value.ledgerId)?.ledgerName||'已选账套'):filters.value.ledgerName||''};
 else if(key==='unit'&&candidatesSupported.value)definition={type:'select',searchable:true,fetchOptions:documentOptions('unitExact'),fetchKey:candidateScope.value};
 else if(['supplier','supplierName'].includes(key))definition={...definition,fetchOptions:supplierFilterOptions,fetchKey:JSON.stringify([candidateIdentity.value,props.kind,made.value])};
 else if(['handlerUserId','purchaserUserId'].includes(key))definition={type:'select',searchable:true,options:key==='purchaserUserId'?purchaserOptions.value.filter(row=>row.value!=='all'):employees.value};
 else if(key==='status')definition={type:'select',options:Object.entries({...PURCHASE_LABELS,cancelled:'已撤销'}).map(([value,label])=>({value,label}))};
 return [key,{...definition,ariaLabel:`筛选${column.label}`,disabled:!filtersSupported.value||Boolean(making.value||adjusting.value||transferring.value||busy.value),disabledReason:!filtersSupported.value?'表头筛选需要配套更新后端。':'请先完成或关闭当前操作。'}];
})));
const owner=id=>props.state.server.people?.employees?.find(person=>person.userId===id)?.name||id;
let generation=0,timer,disposed=false,coverageController=null;
const selectedRows=computed(()=>[...selected.value.values()]);
function coverageFor(row){return coverage.value.get(row.id)||null;}
function candidateIds(row){return new Set((coverageFor(row)?.candidates||[]).map(candidate=>candidate.supplierProfileId));}
const activeSupplierChoices=computed(()=>(supplierChoices.value));
const commonSuppliers=computed(()=>commonPrePurchaseSuppliers(selectedRows.value,coverage.value,activeSupplierChoices.value));
const commonSupplierIds=computed(()=>new Set(commonSuppliers.value.map(candidate=>candidate.supplierProfileId)));
const makingSupplierId=computed(()=>selectedRows.value.map(row=>activeSupplierChoices.value.get(row.id)).find(Boolean)||'');
const hasSourceReview=computed(()=>(sourceChecksSupported.value)&&selectedRows.value.some(row=>row.sourceCheck?.status==='review'));
const makingAllowed=computed(()=>!made.value&&!loading.value&&canWrite.value&&selected.value.size>0&&!hasSourceReview.value&&!coverageLoading.value&&!coverageError.value&&commonSupplierIds.value.size>0&&selectedRows.value.every(row=>candidateIds(row).size>0));
function coverageText(row){
 const data=coverageFor(row);
 if(!data)return coverageLoading.value?'正在读取…':coverageError.value?'读取失败，请重试':'—';
 return data.candidates?.length?data.candidates.map(candidate=>candidate.name).join('、'):`暂无${supplyName.value}`;
}
function rowSelectable(row){
 if((sourceChecksSupported.value)&&row.sourceCheck?.status==='review')return false;
 const base=canWrite.value&&(!fixedPolicy.value||row.capabilities?.canMake===true)&&Number(row.remainingQuantity)>0&&row.status==='active';
 if(selected.value.has(row.id))return base;
 return base&&!coverageLoading.value&&!coverageError.value&&candidateIds(row).size>0;
}
function rowSelectionReason(row){
 if((sourceChecksSupported.value)&&row.sourceCheck?.status==='review')return '来源待核对，请查看差异并处理未制单余额。';
 if(fixedPolicy.value&&row.capabilities?.canMake!==true)return row.capabilities?.readOnlyReason||'当前记录只读。';
 if(!canWrite.value)return '当前账号没有采购办理权限。';
 if(Number(row.remainingQuantity)<=0||row.status!=='active')return '当前记录已无待制单余额，或已被取消。';
 if(coverageLoading.value)return '正在读取该物料的供货关系，请稍候。';
 if(coverageError.value)return '供货关系读取失败，请先重试。';
 if(!coverageFor(row))return '供货关系尚未读取，请先刷新。';
 if(!candidateIds(row).size)return '该物料暂无启用且已关联的供货关系。';
 return '当前物料可以选择。';
}
function chooseSupplier(row,candidate,event){
 selectionError.value='';
 if(!rowSelectable(row)||busy.value||making.value){event.preventDefault();return;}
 const next=new Map(supplierChoices.value);next.set(row.id,candidate.supplierProfileId);
 if(selected.value.has(row.id)&&!commonPrePurchaseSuppliers(selectedRows.value,coverage.value,next).length){
  event.preventDefault();
  selectionError.value='所选供应商不能覆盖全部已勾选物料，或与其他物料已选供应商不同；请先取消相关物料或清除其供应商选择。';return;
 }
 supplierChoices.value=next;
}
function clearSupplier(row){if(busy.value||making.value)return;const next=new Map(supplierChoices.value);next.delete(row.id);supplierChoices.value=next;selectionError.value='';}
function abortCoverage(){if(coverageController){coverageController.abort();coverageController=null;}}
function clearCoverage(){abortCoverage();coverage.value=new Map();coverageLoading.value=false;coverageError.value='';}
async function loadCoverage(rows,ticket){
 abortCoverage();
 if(made.value||!rows.length){supplierChoices.value=new Map();clearCoverage();return;}
 const controller=new AbortController();coverageController=controller;coverageLoading.value=true;coverageError.value='';
 const currentIds=new Set(rows.map(row=>row.id));
 coverage.value=new Map([...coverage.value].filter(([id])=>!currentIds.has(id)));
 const groups=new Map();
 for(const row of rows){if(!groups.has(row.ledgerId))groups.set(row.ledgerId,[]);groups.get(row.ledgerId).push(row);}
 try{
  const responses=await Promise.all([...groups].map(async([ledgerId,group])=>supplierSupplyGateway.resolve({ledgerId,kind:props.kind,items:group.map(row=>({key:row.id,...(row.itemId?{itemId:row.itemId}:{itemCode:row.itemSnapshot?.itemCode||'',unit:row.itemSnapshot?.unit||''})}))},{signal:controller.signal})));
  if(ticket!==generation||disposed||controller.signal.aborted)return;
  const next=new Map(coverage.value);
  responses.forEach(response=>(response.items||[]).forEach(item=>next.set(item.key,item)));
  coverage.value=next;
  const choices=new Map(),invalid=new Set();
  for(const [id,supplier] of supplierChoices.value){
   if(!currentIds.has(id))continue;
   if((next.get(id)?.candidates||[]).some(candidate=>candidate.supplierProfileId===supplier))choices.set(id,supplier);
   else invalid.add(id);
  }
  supplierChoices.value=choices;
  const retained=new Map([...selected.value].filter(([id])=>!invalid.has(id)&&(next.get(id)?.candidates||[]).length>0));
  if(retained.size!==selected.value.size){
   selected.value=retained;
   selectionError.value='供货关系已变化，已清除无法继续制单的物料，请重新选择。';
  }
 }catch(cause){
  if(controller.signal.aborted||ticket!==generation||disposed)return;
  const affected=new Set(rows.map(row=>row.id));
  selected.value=new Map([...selected.value].filter(([id])=>!affected.has(id)));
  coverageError.value=cause.message||'供货关系读取失败，请重试。';
 }finally{
  if(coverageController===controller){coverageController=null;if(ticket===generation&&!disposed)coverageLoading.value=false;}
 }
}
const filterKeys=new Set(['makingPurchaser','makingSearch','makingHistory','makingTask','makingOwner','makingFrom','makingTo','makingFilters','madeFilters']);
function set(patch){if(making.value||adjusting.value||transferring.value||busy.value)return;if(Object.keys(patch).some(key=>filterKeys.has(key)||key==='makingView')){selected.value=new Map();supplierChoices.value=new Map();selectionError.value='';}emit('list-change',{...patch,makingPage:1});}
function filter({key,value}){
 if(!filtersSupported.value)return;
 const next={...filters.value};
 if(candidatesSupported.value&&key==='ledgerName'){delete next.ledgerName;next.ledgerId=value;}
 else if(candidatesSupported.value&&key==='unit'){delete next.unit;next.unitExact=value;}
 else next[key]=value;
 setFilters(next);
}
function setFilters(value){set({...(value.purchaserUserId?{makingPurchaser:'all'}:{}),[made.value?'madeFilters':'makingFilters']:JSON.stringify(value),...(!made.value?{makingOwner:null,makingFrom:null,makingTo:null}:{})});}
function clearFilters(){setFilters({});}
async function refresh(){const ticket=++generation,mode=made.value;if(!supported.value||blockedFilters.value){result.value=null;clearCoverage();loading.value=false;return;}void business.ensureReferences().catch(cause=>{if(ticket===generation)error.value=cause.message;});loading.value=true;error.value='';selectionError.value='';try{const data=await gateway.list(request.value,mode);if(ticket===generation&&!disposed){resultMode.value=mode;result.value=data;if(mode)clearCoverage();else{const current=new Map((data.items||[]).map(row=>[row.id,row]));const next=new Map();for(const [id,row] of selected.value){const fresh=current.get(id);if(!fresh||Number(fresh.remainingQuantity)<=0||fresh.status!=='active'||(sourceChecksSupported.value)&&fresh.sourceCheck?.status==='review')continue;next.set(id,fresh);}selected.value=next;await loadCoverage(data.items||[],ticket);}}}catch(cause){if(ticket===generation){error.value=cause.message;result.value=null;clearCoverage();}}finally{if(ticket===generation)loading.value=false;}}
watch(()=>JSON.stringify([request.value,made.value,supported.value,blockedFilters.value,props.state.context.userId,allOwners.value]),()=>{generation++;result.value=null;selected.value=new Map();clearCoverage();clearTimeout(timer);loading.value=true;timer=setTimeout(refresh,200);},{immediate:true});
watch(()=>JSON.stringify([filters.value,made.value,request.value.q,request.value.history]),()=>{selected.value=new Map();supplierChoices.value=new Map();selectionError.value='';},{flush:'sync'});
watch([()=>props.state.context.account,()=>props.state.context.userId,()=>props.kind],()=>{generation++;abortCoverage();selected.value=new Map();supplierChoices.value=new Map();making.value=null;adjusting.value=null;transferring.value=null;sourceReview.value=null;result.value=null;clearCoverage();});
onBeforeUnmount(()=>{disposed=true;generation++;abortCoverage();clearTimeout(timer);emit('dirty-change',false);});
function selectMaterials(changes){
 selectionError.value='';
 const reject=message=>{selectionError.value=message;return false;};
 const next=new Map(selected.value);
 for(const {row,checked} of changes){
  if(checked){
   if(!rowSelectable(row))return reject(rowSelectionReason(row));
   next.set(row.id,row);
  }else next.delete(row.id);
 }
 if(!changes.some(change=>change.checked)){selected.value=next;return;}
 const rows=[...next.values()];
 if(fixedPolicy.value&&new Set(rows.map(value=>value.purchaserUserId)).size!==1)return reject('不同采购负责人的余额请分批制单。');
 if(new Set(rows.map(value=>value.ledgerId)).size!==1)return reject('一次仅允许同一公司账套，请取消跨账套选择。');
 const suppliers=commonPrePurchaseSuppliers(rows,coverage.value,activeSupplierChoices.value);
 if(!suppliers.length)return reject(`所选物料没有共同供应商，或已选供应商不同；请分批制作${orderName.value}，也可清除供应商选择后重新选择。`);
 if(suppliers.length===1){
  const choices=new Map(supplierChoices.value);
  for(const source of rows)choices.set(source.id,suppliers[0].supplierProfileId);
  supplierChoices.value=choices;
 }
 selected.value=next;
}
const selection = useListRangeSelection(() => made.value || loading.value ? [] : rows.value, {
 selected: row => selected.value.has(row.id),
 eligible: rowSelectable,
 apply: selectMaterials,
});
const selectionShortcuts = { click: (row, event) => selection.click(row.source, event, true) };
async function create(){error.value='';selectionError.value='';if(!makingAllowed.value){selectionError.value=coverageError.value||(!commonSupplierIds.value.size?`所选物料没有共同供应商，请分批制作${orderName.value}。`:`请等待供货关系读取完成后再制作${orderName.value}。`);return;}const context=props.state.context.account;busy.value=true;try{await business.ensureReferences();if(context!==props.state.context.account)return;const values=[...selected.value.values()];if(new Set(values.map(row=>row.ledgerId)).size!==1){error.value='一次仅允许同一公司账套，请取消跨账套选择。';return;}making.value=values;}catch(cause){error.value=cause.message;}finally{busy.value=false;}}
async function created(){making.value=null;selected.value=new Map();emit('dirty-change',false);set({makingView:'made'});await refresh();}
function applySourceChecks(checks){
 const byId=new Map(checks.map(check=>[check.prePurchaseId,check]));
 if(result.value)result.value={...result.value,items:result.value.items.map(row=>byId.has(row.id)?{...row,sourceCheck:byId.get(row.id)}:row)};
 selected.value=new Map([...selected.value].map(([id,row])=>[id,byId.has(id)?{...row,sourceCheck:byId.get(id)}:row]));
}
async function open(row,view,opener){if(busy.value)return;busy.value=true;error.value='';let lineId;try{const order=(await gateway.order(row.id)).item;if(!order.lines.length)throw new Error(`${orderName.value}没有有效明细。`);lineId=order.lines[0].id;}catch(cause){error.value=cause.message;}finally{busy.value=false;}if(lineId)emit('open',opener?{id:lineId,view,opener}:lineId,view);}
async function exportRows(){if(busy.value||blockedFilters.value)return;busy.value=true;try{const blob=await gateway.export(request.value,made.value),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=made.value?`已制${orderName.value}.csv`:outsourcing.value?'委外登记.csv':'预采购登记.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(cause){error.value=cause.message;}finally{busy.value=false;}}
function edit(row){adjusting.value=row;adjust.value={operationId:crypto.randomUUID(),expectedVersion:Number(row.version),taskQuantity:formatDecimal(row.taskQuantity,''),extraQuantity:formatDecimal(row.extraQuantity,''),cancel:false,note:''};}
async function saveAdjustment(){if(busy.value)return;busy.value=true;error.value='';try{await gateway.adjust(adjusting.value.id,adjust.value);selected.value.delete(adjusting.value.id);adjusting.value=null;await refresh();}catch(cause){error.value=cause.message;}finally{busy.value=false;}}
watch(busy,value=>emit('busy-change',value),{flush:'sync'});
defineExpose({refreshList:refresh,exportRows,discard:()=>{if(busy.value)return;making.value=null;transferring.value=null;clearAdjustment();emit('dirty-change',false);}});
</script>
<template>
 <section class="pm-document-making" aria-label="单据制作">
  <div class="pm-document-view-bar">
   <div class="pm-node-tabs" aria-label="单据制作视图">
    <button type="button" :aria-pressed="!made" :class="{active:!made}" @click="set({makingView:'pending'})">待制单物料</button>
    <button type="button" :aria-pressed="made" :class="{active:made}" @click="set({makingView:'made'})">已制{{orderName}}</button>
   </div>
   <p  class="pm-muted pm-document-selection-summary" :aria-hidden="!selected.size||undefined" :title="!made&&selected.size?commonSuppliers.map(row=>row.name).join('、'):undefined"><template v-if="!made&&selected.size&&commonSuppliers.length">已选物料共同供应商：{{commonSuppliers.map(row=>row.name).join('、')}}</template></p>
   <div  class="pm-document-selection-actions">
    <button type="button" class="pm-link pm-document-clear-selection" :class="{'is-placeholder':!selected.size}" :inert="!selected.size" :aria-hidden="!selected.size||undefined" @click="selection.reset();selected=new Map()">清空选择</button>
    <button type="button" class="pm-link pm-document-clear-filters" :class="{'is-placeholder':!filteredFields.length}" :inert="!filteredFields.length" :aria-hidden="!filteredFields.length||undefined" @click="clearFilters">清空表头筛选（{{filteredFields.length}}）</button>
   </div>
  </div>
  <p v-if="!supported" class="pm-inline-warning" role="status">{{!scopeSupported?'本人记录查看权限需要配套后端更新，当前暂不读取待制单和已制单记录。':outsourcing?'委外登记及单据制作需要配套后端更新；当前不读取混合结果。':'需配套更新后端后使用预采购与单据制作。'}}</p>
  <p v-if="(supported)&&!fixedPolicy" class="pm-inline-warning" role="status">后端待发布：固定物料采购分工及余额分派尚未接通，当前沿用原待制单方式。</p>
  <Teleport :to="toolbarTarget || 'body'" :disabled="(!toolbarTarget)">
  <div v-if="supported" class="pm-toolbar pm-document-toolbar" :class="{'is-made':made}">
   
   <div  class="pm-document-pending-controls" :class="{'is-placeholder':made}" :inert="made" :aria-hidden="made||undefined">
    <label>登记范围<ProcurementDisabledHint :disabled="made" reason="已制采购单不使用登记范围。"><select :value="request.history" :disabled="made" aria-label="预采购登记范围" @change="set({makingHistory:$event.target.value})"><option value="pending">尚有待制单余额</option><option value="all">全部登记历史</option></select></ProcurementDisabledHint></label>
    <label v-if="(fixedPolicy)">采购负责人<ProcurementDisabledHint :disabled="made" reason="已制采购单不使用待制单负责人范围。"><PlatformSearchSelect :model-value="request.purchaserUserId||'all'" :options="purchaserOptions" size="control" :disabled="made" :clearable="false" aria-label="待制单采购负责人范围" @update:model-value="set({makingPurchaser:$event})"/></ProcurementDisabledHint></label>
    
   </div>
   <input  type="search" :value="request.q" aria-label="搜索单据制作" :placeholder="made?'搜索采购单、合同或供应商':'搜索来源订单、产品或物料'" @input="set({makingSearch:$event.target.value})"/>
   <ProcurementDisabledHint :as="('span')" class="pm-document-refresh" :disabled="loading||busy" reason="正在加载或处理操作，请稍候。"><button type="button" class="pm-button" :disabled="loading||busy" @click="refresh">刷新</button></ProcurementDisabledHint>
   <ProcurementDisabledHint :as="('span')" class="pm-document-export" :disabled="busy||blockedFilters" :reason="blockedFilters?'当前筛选需要配套更新后端。':'正在处理操作，请稍候。'"><button type="button" class="pm-button" aria-label="导出全部匹配记录" :title="('导出全部匹配记录')" :disabled="busy||blockedFilters" @click="exportRows">{{('导出全部')}}</button></ProcurementDisabledHint>
   <div  class="pm-document-tool-slot pm-document-make-slot" :class="{'is-placeholder':made}" :inert="made" :aria-hidden="made||undefined">
    <ProcurementDisabledHint :disabled="!makingAllowed" :reason="hasSourceReview?'来源待核对，请查看差异并处理未制单余额。':coverageError||(!selected.size?'请先选择有可供货关系的待制单物料。':!commonSupplierIds.size?'所选物料没有共同供应商，请分批制作采购单。':coverageLoading?'正在读取供货关系，请稍候。':'当前账号没有采购办理权限或记录已失效。')"><button type="button" class="pm-button pm-primary" :disabled="!makingAllowed" @click="create">制作{{orderName}}（{{selected.size}}）</button></ProcurementDisabledHint>
   </div>
   
   
  </div>
  </Teleport>
  <p v-if="(!filtersSupported)" class="pm-inline-warning" role="status">表头筛选需配套更新后端后使用。{{blockedFilters?'当前筛选暂不可查询，可清空后浏览。':''}}</p>
  <p v-if="(!sourceChecksSupported)" class="pm-inline-warning" role="status">BOM 自动核验需要配套更新后端，当前沿用原制单校验。</p>
  <p v-if="selectionError" class="pm-inline-warning" role="alert">{{selectionError}}</p>
  <p v-if="coverageError&&!selectionError" class="pm-inline-warning" role="alert">供货关系读取失败：{{coverageError}} <button type="button" class="pm-link" @click="refresh">重试</button></p>
  
  <WorkbenchReadState :loading="false" :error="error" @retry="refresh"/>
  <DataTable  :columns="columns" :rows="supplierTable.rows" :row-spans="supplierTable.rowSpans" :row-classes="supplierTable.rowClasses" :loading="loading" :selection-shortcuts="made ? null : selectionShortcuts" label="单据制作列表" :freeze="made?1:2" filterable :filters="tableFilters" :filter-definitions="filterDefinitions" :filtered-fields="filteredFields" simple-empty :empty-text="made?`暂无已制${orderName}`:'暂无待制单物料'" @filter="filter">
   <template #cell="{row:{source:row,candidate},column}">
    <div v-if="column.key==='selected'" class="pm-prepurchase-selection"><ProcurementDisabledHint :disabled="!rowSelectable(row)" :reason="rowSelectionReason(row)"><input type="checkbox" :aria-label="`选择预采购 ${row.orderNumber} ${row.sourcePath}`" :checked="selected.has(row.id)" :disabled="!rowSelectable(row)" v-bind="selection.bind(row)"/></ProcurementDisabledHint></div>
    <span v-else-if="column.key==='sourceCheck'">{{sourceCheckLabel(row.sourceCheck)}} <button type="button" class="pm-link" :aria-label="`查看来源核验 ${row.orderNumber} ${row.sourcePath}`" @click="sourceReview=row">查看</button></span>
    <template v-else-if="column.key==='action'">
     <ProcurementDisabledHint v-if="made" :disabled="busy" reason="正在处理操作，请稍候。"><template v-if="(!outsourcing)"><button type="button" class="pm-link" :data-purchase-entry="`made:${row.id}`" :disabled="busy" @click="open(row,'order',$event.currentTarget)">采购单办理</button></template><template v-else><button type="button" class="pm-link" :data-purchase-entry="`made:${row.id}`" :disabled="busy" @click="open(row,'order',$event.currentTarget)">委外单办理</button><button type="button" class="pm-link" :data-purchase-entry="`made-contract:${row.id}`" :disabled="busy" @click="open(row,'contract',$event.currentTarget)">委外合同办理</button></template></ProcurementDisabledHint>
     <ProcurementDisabledHint v-else :disabled="!canWrite||row.status!=='active'||(fixedPolicy&&!row.capabilities?.canAdjust)" reason="当前账号不可办理或登记已取消。"><button type="button" class="pm-link" :disabled="!canWrite||row.status!=='active'||(fixedPolicy&&!row.capabilities?.canAdjust)" @click="edit(row)">调整 / 取消余额</button></ProcurementDisabledHint>
     <ProcurementDisabledHint v-if="!made&&fixedPolicy&&row.capabilities?.canTransfer" :disabled="busy" reason="正在处理操作，请稍候。"><button type="button" class="pm-link" :disabled="busy" @click="transferring=row">移交余额</button></ProcurementDisabledHint>
    </template>
    <span v-else-if="['handlerUserId','purchaserUserId'].includes(column.key)">{{owner(row[column.key])}}<small v-if="column.key==='purchaserUserId'&&row.capabilities?.purchaserValid===false" class="pm-form-error">人员失效，须管理员移交</small></span>
    <div v-else-if="column.key==='supplier'" class="pm-prepurchase-supplier">
     <template v-if="candidate">
      <ProcurementDisabledHint :disabled="!rowSelectable(row)||busy||Boolean(making)" :reason="busy||making?'正在制作采购单，请完成或关闭当前操作。':rowSelectionReason(row)">
       <label class="pm-prepurchase-supplier-choice" :title="candidate.name"><input type="radio" :name="`${supplierGroupId}-${row.id}`" :value="candidate.supplierProfileId" :aria-label="`选择供应商 ${row.orderNumber} ${row.sourcePath} ${candidate.name}`" :checked="supplierChoices.get(row.id)===candidate.supplierProfileId" :disabled="!rowSelectable(row)||busy||Boolean(making)" @click="chooseSupplier(row,candidate,$event)"/><span>{{candidate.name}}</span></label>
      </ProcurementDisabledHint>
      <ProcurementDisabledHint v-if="supplierChoices.get(row.id)===candidate.supplierProfileId" :disabled="busy||Boolean(making)" :reason="`正在制作${orderName}，请完成或关闭当前操作。`"><button type="button" class="pm-link" :disabled="busy||Boolean(making)" :aria-label="`清除供应商选择 ${row.orderNumber} ${row.sourcePath}`" @click="clearSupplier(row)">清除</button></ProcurementDisabledHint>
     </template>
     <span v-else>{{coverageText(row)}}</span>
    </div>
    <span v-else-if="column.key==='referencePrice'" class="pm-prepurchase-reference-price" :title="prePurchaseReferencePriceDescription(candidate)">{{prePurchaseReferencePrice(candidate)}}</span>
    <span v-else-if="column.key==='contractNumber'">{{row.contractNumber||'未制作合同'}}</span>
    <span v-else-if="column.key==='status'">{{PURCHASE_LABELS[row.status]||(row.status==='cancelled'?'已撤销':row.status)}}</span>
    <span v-else-if="column.key==='totalAmount'">{{formatMoney(row.totalAmount)}}</span>
    <span v-else-if="['registeredQuantity','orderedQuantity','remainingQuantity','totalQuantity'].includes(column.key)">{{formatDecimal(row[column.key])}}</span>
    <span v-else>{{row[column.key]}}</span>
   </template>
  </DataTable>
  
  <WorkbenchPagination :result="visibleResult" :loading="loading"  @change="emit('list-change',{makingPage:$event.page,makingSize:$event.pageSize||request.pageSize})"/>
  <BusinessDialog :open="Boolean(sourceReview)" title="来源核验详情" :subtitle="(sourceReview)?`${sourceReview.ledgerName||'—'} · ${sourceReview.orderNumber}`:undefined" :panel-class="('pm-intake-dialog pm-intake-compact-dialog pm-prepurchase-review-dialog')" :suspended="suspended" @close="sourceReview=null">
   <template  #title-extra><strong class="pm-intake-status-badge">{{sourceCheckLabel(sourceReview?.sourceCheck)}}</strong></template>
   <div class="pm-dialog-body" :class="{'pm-intake-body pm-prepurchase-review-body':true}"><PrePurchaseSourceCheck v-if="sourceReview" :row="sourceReview" :check="sourceReview.sourceCheck" :compact="true"><button v-if="canWrite&&sourceReview.status==='active'&&(!fixedPolicy||sourceReview.capabilities?.canAdjust)" type="button" class="pm-link" @click="edit(sourceReview);sourceReview=null">调整 / 取消余额</button></PrePurchaseSourceCheck></div>
   <footer class="pm-dialog-footer"><button type="button" class="pm-button" @click="sourceReview=null">关闭</button><template v-if="(sourceReview)"><a v-if="sourceReview.taskId&&sourceReview.taskProductId" class="pm-button" :href="preparationSourceUrl(sourceReview)" target="_blank" rel="noopener">打开对应产品备料</a><button v-if="canWrite&&sourceReview.status==='active'&&(!fixedPolicy||sourceReview.capabilities?.canAdjust)" type="button" class="pm-button pm-primary" @click="edit(sourceReview);sourceReview=null">调整 / 取消余额</button></template></footer>
  </BusinessDialog>
  <PrePurchaseTransferDialog v-if="transferring" :row="transferring" :state="state" :suspended="suspended" @close="transferring=null;emit('dirty-change',false)" @saved="transferring=null;emit('dirty-change',false);refresh()" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)"/>
  <PrePurchaseMakingDrawer v-if="making" :rows="making" :state="state" :supplier-coverage="coverage" :supplier-profile-id="makingSupplierId" :suspended="suspended" @close="making=null;emit('dirty-change',false)" @created="created" @source-checks="applySourceChecks" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)"/>
  <PrePurchaseBalanceDialog v-if="adjusting" :row="adjusting" :draft="adjust" :outsourcing="outsourcing" :busy="busy" :suspended="suspended||discardAdjustment" :error="error" @close="closeAdjustment" @submit="saveAdjustment"/>
  <UnsavedChangesDialog :open="discardAdjustment" @cancel="discardAdjustment=false" @confirm="clearAdjustment"/>
 </section>
</template>
<style scoped>
.pm-document-making {display:flex;flex-direction:column;min-width:0;min-height:0;height:100%;gap:var(--mj-space-2,8px);}
.pm-document-making > :deep(.pm-table-region) {flex:1;min-height:0;}
.pm-document-toolbar {flex-wrap:wrap;}
.pm-document-pending-controls, .pm-document-tool-slot {display:contents;}
.pm-document-toolbar input[type='search'] {max-width:240px;}
.pm-document-making :deep(tr.pm-prepurchase-group td) {background:var(--mj-surface,#fff);}
.pm-document-making :deep(tr.pm-prepurchase-group-alt td) {background:var(--mj-surface-muted,#f8fafc);}
.pm-prepurchase-selection {display:flex;align-items:center;justify-content:center;}
.pm-prepurchase-selection input[type='checkbox'] {width:var(--pm-checkbox-size,var(--mj-space-5,20px));height:var(--pm-checkbox-size,var(--mj-space-5,20px));margin:0;}
.pm-prepurchase-supplier {display:flex;align-items:center;gap:var(--mj-space-2,8px);white-space:normal;}
.pm-prepurchase-supplier-choice {display:flex;flex:1;align-items:center;gap:var(--mj-space-2,8px);min-width:0;cursor:pointer;}
.pm-prepurchase-supplier > button {flex:none;white-space:nowrap;}
.pm-prepurchase-supplier-choice input {flex:none;}
.pm-prepurchase-supplier-choice span {overflow-wrap:anywhere;white-space:normal;}
.pm-prepurchase-reference-price {font-variant-numeric:tabular-nums;}
.pm-document-making {--pm-document-clear-selection-width:64px;--pm-document-clear-filters-width:152px;}
.pm-document-toolbar {--pm-document-make-width:128px;--pm-document-search-width:190px;--pm-document-owner-width:144px;display:grid;grid-template-columns:max-content var(--pm-document-search-width) max-content max-content var(--pm-document-make-width);grid-template-areas:"filters search refresh export make";justify-content:end;}
.pm-document-toolbar.is-made {grid-template-columns:max-content var(--pm-document-search-width) max-content max-content;grid-template-areas:"filters search refresh export";}
.pm-document-toolbar.is-made .pm-document-make-slot {display:none;}
.pm-document-toolbar.pm-toolbar {gap:var(--mj-space-2,8px);}
.pm-document-toolbar .is-placeholder, .pm-document-selection-actions .is-placeholder {visibility:hidden;}
.pm-document-view-bar {display:flex;align-items:center;justify-content:space-between;gap:var(--mj-space-2,8px);}
.pm-document-view-bar > .pm-node-tabs {flex:none;}
.pm-document-selection-actions {display:flex;flex:none;align-items:center;gap:var(--mj-space-2,8px);}
.pm-document-pending-controls {display:flex;grid-area:filters;align-items:center;justify-content:flex-end;gap:var(--mj-space-2,8px);}
.pm-document-pending-controls > label {display:flex;align-items:center;gap:var(--mj-space-1,4px);white-space:nowrap;}
.pm-document-pending-controls > label :deep(:is(.platform-search-select,.platform-table-filter)) {flex:0 0 var(--pm-document-owner-width);width:var(--pm-document-owner-width);max-width:100%;}
.pm-document-toolbar input[type='search'] {grid-area:search;justify-self:end;min-width:0;width:var(--pm-document-search-width);}
.pm-document-refresh {grid-area:refresh;}
.pm-document-export {grid-area:export;}
.pm-document-toolbar :is(input[type='search'],select,.pm-button), .pm-document-selection-actions .pm-link {box-sizing:border-box;height:var(--mj-control-height,36px);min-height:var(--mj-control-height,36px);}
.pm-document-pending-controls :deep(.platform-picker-trigger) {min-height:0;}
.pm-document-tool-slot {display:flex;align-items:center;justify-content:center;flex:none;}
.pm-document-make-slot {grid-area:make;justify-self:end;width:var(--pm-document-make-width);}
.pm-document-make-slot :deep(.pm-disabled-hint) {width:100%;}
.pm-document-clear-selection {width:var(--pm-document-clear-selection-width);}
.pm-document-clear-filters {width:var(--pm-document-clear-filters-width);}
.pm-document-tool-slot :deep(.pm-button) {width:100%;}
.pm-document-selection-summary {flex:1;min-width:0;height:21px;min-height:21px;margin:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;}
@media (max-width:1279px) {
 /* Filters stay on the first row; search and actions keep their reading order below. */
 .pm-document-toolbar {grid-template-columns:minmax(0,1fr) max-content max-content var(--pm-document-make-width);grid-template-areas:"filters filters filters filters" "search refresh export make";}
 .pm-document-toolbar.is-made {grid-template-columns:minmax(0,1fr) max-content max-content;grid-template-areas:"filters filters filters" "search refresh export";}
 .pm-document-pending-controls {min-width:0;flex-wrap:wrap;}
}
</style>
