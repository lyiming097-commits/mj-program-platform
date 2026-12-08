<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { formatMoney } from '../../domain/money.js';
import AttachmentUploadButton from '../procurement/AttachmentUploadButton.vue';
import { computed, nextTick, onScopeDispose, reactive, ref, watch } from 'vue';
import { loginSessionIdentityKey } from '@platform-ui/session-keepalive.js';
import { loadLoginSession, LOGIN_SESSION_CHANGE_EVENT } from '../../session.js';
import { X, Handshake } from '@lucide/vue';
import PlatformSearchSelect from '@platform-ui/PlatformSearchSelect.vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import FormField from '../procurement/FormField.vue';
import DataTable from '../procurement/DataTable.vue';
import SupplierSupplyPagination from './SupplierSupplyPagination.vue';
import { useProcurementBusiness } from '../../composables/procurement-business.js';
import { canUseBusiness } from '../../domain/access.js';
import { returnControlsGateway as gateway } from '../../data/return-controls-gateway.js';
import { supplierSupplyGateway } from '../../data/supplier-supply-gateway.js';
import { downloadBlob, agreementStatus } from '../../domain/supplier-relations.js';
import { createValidationGate } from '../../validation/validation-gate.js';
import { serverFieldErrors } from '../../domain/form-validation.js';
const props=defineProps({recordId:String,suspended:Boolean,requestLeave:Function});
const emit=defineEmits(['close','saved','dirty-change','busy-change']);const business=useProcurementBusiness();
const allowed=computed(()=>business.state.value.server?.access?.features?.supplierReturnControls===true&&business.writable?.value!==false&&canUseBusiness(business.state.value));
const row=ref(null),mode=ref(props.recordId?'view':'edit'),loading=ref(false),busy=ref(false),error=ref(''),errors=ref({}),auxError=ref('');
const gate=createValidationGate();
const form=reactive({supplierId:'',returnCategory:'mould',contactName:'',contactPhone:'',itemName:'',itemCode:'',quantityLimit:'',conditionText:'',mouldFee:'',returnAmount:'',contractDate:'',ownerUserId:'',effectiveFrom:new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date()),effectiveTo:'',openingQuantity:'0',openingBasis:'',unit:'',materialIds:[],basis:'',recalculationConfirmed:false});
const action=reactive({kind:'note',amount:'',occurredOn:form.effectiveFrom,note:''});const files=ref([]),uploadStatus=ref(''),recordId=ref(props.recordId||''),version=ref(1),snapshot=ref('');
const suppliers=ref([]),people=ref([]),selectedMaterials=ref([]),materialResult=ref({items:[],page:1,totalPages:1}),materialTerm=ref(''),materialLoading=ref(false),materialError=ref('');
const supplierOptions=computed(()=>{const map=new Map(suppliers.value.map(x=>[x.id,x]));if(row.value)map.set(row.value.supplierId,{id:row.value.supplierId,name:row.value.supplierName,code:row.value.supplierCode});return [...map.values()].map(x=>({value:x.id,label:x.name,description:x.code}));});
const peopleOptions=computed(()=>people.value.map(x=>({value:x.userId,label:x.name,searchText:[x.userId,x.pinyin,x.pinyinInitials].filter(Boolean).join(' ')})));
const selectedSupplier=computed(()=>suppliers.value.find(x=>x.id===form.supplierId));
const categories=[{value:'mould',label:'模具费'},{value:'sample',label:'打样费'},{value:'rebate',label:'采购返利'},{value:'other',label:'其他返还'}];
const plainFields=[{key:'contactName',label:'联系人'},{key:'contactPhone',label:'联系方式'},{key:'itemName',label:'物料名称／返还项目',required:true},{key:'itemCode',label:'物料代码（可后补）'},
 {key:'quantityLimit',label:'约定返还数量',decimal:true},{key:'conditionText',label:'文字条件（无数字门槛时必填）'},{key:'mouldFee',label:'模具费（元）',decimal:true},{key:'returnAmount',label:'约定返还金额（元）',decimal:true},
 {key:'contractDate',label:'合同签订时间',date:true},{key:'effectiveFrom',label:'统计起算日',date:true,required:true},{key:'effectiveTo',label:'统计截止日（可空）',date:true},
 {key:'openingQuantity',label:'历史期初数量',decimal:true,required:true},{key:'openingBasis',label:'历史期初依据'},{key:'unit',label:'累计单位'}];
const actionOptions=[{value:'note',label:'登记跟进'},{value:'eligibility',label:'人工确认文字条件达标'},{value:'partial',label:'登记部分返还'},{value:'completed',label:'登记返还完成'}];
const materialColumns=[{key:'code',label:'物料代码',width:140},{key:'name',label:'物料名称',width:220},{key:'unit',label:'单位',width:80}];
const detailColumns=[...materialColumns,{key:'orderedQuantity',label:'已下单数量',width:130},{key:'returnedQuantity',label:'有效退货数量',width:130},{key:'netQuantity',label:'累计净量',width:130}];
const draft=computed(()=>JSON.stringify(mode.value==='action'?action:form));
const dirty=computed(()=>!loading.value&&((mode.value==='edit'&&draft.value!==snapshot.value)||(mode.value==='action'&&draft.value!==snapshot.value)||files.value.length>0));
watch(dirty,v=>emit('dirty-change',v),{immediate:true,flush:'sync'});watch(busy,v=>emit('busy-change',v),{flush:'sync'});
watch(()=>form.supplierId,(value,old)=>{if(!row.value&&value!==old&&selectedSupplier.value){form.contactName=selectedSupplier.value.contactName||'';form.contactPhone=selectedSupplier.value.contactPhone||'';}});
const fileUrls=[];
let disposed=false,controller=new AbortController(),materialController,materialSequence=0,timer,command;
const session=ref(loginSessionIdentityKey(loadLoginSession()));
const sessionChanged=()=>session.value=loginSessionIdentityKey(loadLoginSession());window.addEventListener(LOGIN_SESSION_CHANGE_EVENT,sessionChanged);
const identity=computed(()=>JSON.stringify([session.value,business.state.value.context?.userId,business.state.value.context?.isProxy]));
watch(identity,()=>{disposed=true;controller.abort();materialController?.abort();emit('close');},{flush:'sync'});
watch(()=>action.kind,value=>{if(!['partial','completed'].includes(value))action.amount='';});
function setSnapshot(){snapshot.value=draft.value;errors.value={};gate.reset();}
async function load(){
 loading.value=true;error.value='';
 try{const result=await gateway.detail(recordId.value,{signal:controller.signal});if(disposed)return;row.value=result;version.value=Number(result.version);void loadChoices();mode.value='view';}
 catch(cause){if(!disposed)error.value=cause.message||'返还约定读取失败';}finally{if(!disposed){loading.value=false;setSnapshot();}}
}
async function loadChoices(){
 auxError.value='';
 const results=await Promise.allSettled([supplierSupplyGateway.suppliers({page:1,pageSize:100},{signal:controller.signal}),gateway.people({signal:controller.signal})]);
 if(disposed)return;
 if(results[0].status==='fulfilled')suppliers.value=results[0].value.items;else auxError.value='供应商目录读取失败，请重试';
 if(results[1].status==='fulfilled')people.value=results[1].value.employees;else auxError.value+=' 员工目录读取失败，请重试';
}
async function fetchSuppliers(term){const result=await supplierSupplyGateway.suppliers({q:term,page:1,pageSize:100},{signal:controller.signal});if(disposed)return [];for(const s of result.items)if(!suppliers.value.some(x=>x.id===s.id))suppliers.value.push(s);return result.items.map(x=>({value:x.id,label:x.name,description:x.code}));}
function edit(){if(!allowed.value||busy.value)return;Object.assign(form,Object.fromEntries(Object.keys(form).map(k=>[k,k==='materialIds'?(row.value.materials||[]).map(x=>x.id):k==='recalculationConfirmed'?false:row.value[k]??''])));form.openingQuantity=row.value.openingQuantity||'0';selectedMaterials.value=[...(row.value.materials||[])];mode.value='edit';setSnapshot();void loadChoices();void loadMaterials(1);}
async function loadMaterials(page=1){
 const ticket=++materialSequence;materialController?.abort();materialController=new AbortController();materialLoading.value=true;materialError.value='';
 try{const result=await supplierSupplyGateway.items({q:materialTerm.value,page,pageSize:20},{signal:materialController.signal});if(ticket===materialSequence&&!disposed)materialResult.value=result;}
 catch(cause){if(ticket===materialSequence&&!disposed)materialError.value=cause.message;}finally{if(ticket===materialSequence&&!disposed)materialLoading.value=false;}
}
watch(materialTerm,()=>{++materialSequence;clearTimeout(timer);timer=setTimeout(()=>loadMaterials(1),250);});
function selectMaterials(ids){const visible=new Set(materialResult.value.items.map(x=>x.id));selectedMaterials.value=selectedMaterials.value.filter(x=>!visible.has(x.id)||ids.includes(x.id));for(const item of materialResult.value.items)if(ids.includes(item.id)&&!selectedMaterials.value.some(x=>x.id===item.id))selectedMaterials.value.push(item);form.materialIds=selectedMaterials.value.map(x=>x.id);if(selectedMaterials.value.length)form.unit=selectedMaterials.value[0].unit;}
function removeMaterial(id){selectedMaterials.value=selectedMaterials.value.filter(x=>x.id!==id);form.materialIds=selectedMaterials.value.map(x=>x.id);}
function leave(fn){if(busy.value)return;props.requestLeave?props.requestLeave(fn):fn();}
function close(){leave(()=>emit('close'));}
function beginAction(kind='note'){if(!allowed.value||busy.value)return;action.kind=kind;action.amount='';action.note='';action.occurredOn=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date());mode.value='action';setSnapshot();}
function sameCommand(body){const signature=JSON.stringify(body);if(command?.signature!==signature)command={signature,body:{...body,operationId:crypto.randomUUID()}};return command.body;}
async function save(){
 if(busy.value||!allowed.value||!gate.validate({focus:true}))return;error.value='';errors.value={};
 const body=mode.value==='action'?{...action,amount:action.amount||'0',expectedVersion:version.value}:{...form,quantityLimit:form.quantityLimit||null,mouldFee:form.mouldFee||null,returnAmount:form.returnAmount||null,contractDate:form.contractDate||null,effectiveTo:form.effectiveTo||null,expectedVersion:version.value};
 busy.value=true;
 try{
  const result=mode.value==='action'?await gateway.followup(recordId.value,sameCommand(body)):await gateway.save(recordId.value,sameCommand(body));
  if(disposed)return;recordId.value=result.id;version.value=Number(result.version);command=null;
  // Record save and attachment upload are separate operations. A failed file can
  // be retried without creating the agreement or followup a second time.
  mode.value='view';setSnapshot();await load();await nextTick();if(!disposed)emit('saved',{id:recordId.value});
 }catch(cause){error.value=cause.message||'保存失败，请重试';errors.value=serverFieldErrors(cause);}
 finally{busy.value=false;}
}
async function upload(){
 if(busy.value||!recordId.value||!allowed.value||!files.value.length)return;busy.value=true;error.value='';
 try{while(files.value.length){const file=files.value[0];uploadStatus.value=`正在上传 ${file.name}`;await gateway.upload(recordId.value,file,version.value);files.value.shift();await load();}emit('saved');uploadStatus.value='上传完成';}
 catch(cause){error.value=`附件上传失败，未完成文件已保留：${cause.message}`;try{const r=await gateway.detail(recordId.value);if(!disposed){row.value=r;version.value=Number(r.version);}}catch{error.value+='；请重新读取约定版本后再重试';}}
 finally{busy.value=false;}
}
async function openFile(file,inline=false){
 const popup=inline?window.open('about:blank','_blank'):null;
 if(popup)popup.opener=null;
 try{const blob=await gateway.file(file.id,inline);if(disposed){popup?.close();return;}
  if(popup){const url=URL.createObjectURL(blob);fileUrls.push(url);popup.location.href=url;}
  else downloadBlob(blob,file.filename);
 }catch(cause){popup?.close();if(!disposed)error.value=cause.message;}
}
function discard(){files.value=[];mode.value='view';setSnapshot();emit('dirty-change',false);}
onScopeDispose(()=>{window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT,sessionChanged);for(const url of fileUrls)URL.revokeObjectURL(url);disposed=true;controller.abort();materialController?.abort();++materialSequence;clearTimeout(timer);emit('dirty-change',false);emit('busy-change',false);});
defineExpose({discard});
if(recordId.value)void load();else{setSnapshot();void loadChoices();void loadMaterials();}
</script>
<template>
 <PlatformDetailDrawer open :suspended="suspended||busy" labelled-by="pm-return-title" @close="close">
  <header class="pm-drawer-header" data-supplier-drawer="return-control"><span class="pm-drawer-icon"><Handshake :size="21"/></span><div><h2 id="pm-return-title">{{mode==='edit'?(recordId?'编辑返还约定':'新增返还约定'):mode==='action'?(action.kind==='close'?'关闭返还约定':'登记返还跟进'):'返还约定'}}</h2><p>全部账套共用 · {{row?.supplierName||'费用返还与采购返利'}}</p></div><ProcurementDisabledHint :disabled="busy" reason="正在保存，请稍候再关闭。"><button class="pm-icon-button" type="button" aria-label="关闭返还约定" :disabled="busy" @click="close"><X :size="18"/></button></ProcurementDisabledHint></header>
  <ProcurementDisabledHint as="div" class="pm-return-form-wrap" region :disabled="busy" reason="正在提交，请稍候再操作。">
  <form class="pm-return-form" v-form-validation="{gate,errors}" @submit.prevent="save">
   <div class="pm-drawer-body">
    <p v-if="loading" role="status">正在读取返还约定…</p>
    <p v-if="error" class="pm-error" role="alert">{{error}} <button v-if="mode==='view'" type="button" class="pm-link-button" :disabled="busy" @click="load">重新读取</button></p>
    <p v-if="auxError" class="pm-error" role="alert">{{auxError}} <button type="button" class="pm-link-button" :disabled="busy" @click="loadChoices">重试目录</button></p>
    <fieldset v-if="mode==='edit'" :disabled="busy||!allowed" class="pm-return-fieldset">
     <section class="pm-info-section"><h3>约定资料</h3><div class="pm-form-grid">
      <FormField label="供应商" required :error="errors.supplierId" v-slot="a"><span v-if="recordId">{{row?.supplierName}}</span><PlatformSearchSelect v-else v-model="form.supplierId" v-validation-field="{key:'supplierId',value:form.supplierId}" :options="supplierOptions" :fetch-options="fetchSuppliers" :selected-label="row?.supplierName" :disabled="busy" :invalid="a.invalid" :aria-describedby="a.describedby" aria-label="返还约定供应商" required/></FormField>
      <FormField label="返还分类" required><PlatformSearchSelect v-model="form.returnCategory" :options="categories" aria-label="返还分类" :clearable="false"/></FormField>
      <FormField v-for="field in plainFields" :key="field.key" :label="field.label" :required="field.required" :error="errors[field.key]" v-slot="a"><span v-if="field.key==='unit'&&selectedMaterials.length>0">{{form.unit}}（随累计物料确定）</span><input v-else v-model="form[field.key]" v-validation-field="{key:field.key,value:form[field.key]}" :type="field.date?'date':'text'" :inputmode="field.decimal?'decimal':undefined" :required="field.required" :aria-label="field.label" :aria-invalid="a.invalid" :aria-describedby="a.describedby"/></FormField>
      <FormField label="负责人" required :error="errors.ownerUserId" v-slot="a"><PlatformSearchSelect v-model="form.ownerUserId" v-validation-field="{key:'ownerUserId',value:form.ownerUserId}" :options="peopleOptions" aria-label="返还约定负责人" :invalid="a.invalid" :aria-describedby="a.describedby" required/></FormField>
      <FormField label="备注" wide :error="errors.basis"><textarea v-model="form.basis" aria-label="返还约定备注" rows="3"/></FormField>
     </div></section>
     <section class="pm-info-section"><h3>累计采购物料</h3><p class="pm-inline-info">按正式物料身份和相同单位累计；未关联时显示“待关联”。物料名称／代码可填写模具或返还项目。</p>
      <ul class="pm-return-selected"><li v-for="item in selectedMaterials" :key="item.id">{{item.code}} {{item.name}} · {{item.unit}} <button class="pm-link-button" type="button" :aria-label="`移除累计物料 ${item.code}`" @click="removeMaterial(item.id)">移除</button></li></ul>
      <label class="pm-field"><span>搜索累计采购物料</span><input v-model="materialTerm" type="search" aria-label="搜索累计采购物料" placeholder="物料代码、名称或规格"/></label>
      <p v-if="materialError" class="pm-error" role="alert">{{materialError}} <button type="button" class="pm-link-button" @click="loadMaterials">重试物料</button></p>
      <DataTable class="pm-return-material-picker" :rows="materialResult.items" :columns="materialColumns" label="累计采购物料候选" selectable :selected="form.materialIds" :loading="materialLoading" @update:selected="selectMaterials"/>
      <SupplierSupplyPagination :page="materialResult.page||1" :total-pages="materialResult.totalPages||1" :loading="materialLoading" @change="loadMaterials"/>
      <p v-if="errors.materialIds" class="pm-error" role="alert">{{errors.materialIds}}</p>
     </section>
     <label v-if="recordId" class="pm-return-confirm"><input v-model="form.recalculationConfirmed" type="checkbox"/>确认期初、期间或关联物料变更后重新计算累计，并保留修改依据</label>
    </fieldset>
    <fieldset v-else-if="mode==='action'" class="pm-return-fieldset" :disabled="busy||!allowed"><section class="pm-info-section"><h3>跟进记录</h3><p class="pm-inline-info">仅登记跟进，不生成退款、应付抵扣或资金流水。</p><div class="pm-form-grid">
     <FormField label="操作" required><span v-if="action.kind==='close'">关闭约定</span><PlatformSearchSelect v-else v-model="action.kind" :options="actionOptions.filter(x=>x.value!=='eligibility'||row?.quantityLimit==null)" aria-label="跟进操作" :clearable="false"/></FormField>
     <FormField label="发生／返还完成日期" required><input v-model="action.occurredOn" type="date" aria-label="跟进日期" required/></FormField>
     <FormField v-if="['partial','completed'].includes(action.kind)" label="本次登记返还金额（元）" :error="errors.amount"><input data-money="true" v-model="action.amount" inputmode="decimal" aria-label="本次返还金额"/></FormField>
     <FormField label="跟进说明／确认依据" wide required :error="errors.note"><textarea v-model="action.note" aria-label="跟进说明" required rows="4"/></FormField>
    </div></section></fieldset>
    <template v-else-if="row">
     <section class="pm-info-section"><h3>返还进度</h3><dl class="pm-fields-grid"><dt>当前数量</dt><dd>{{formatDecimal(row.currentQuantity,row.calculationStatus==='unlinked'?'待关联':'待核对')}} {{row.currentQuantity!=null?row.unit:''}}</dd><dt>约定返还数量</dt><dd>{{formatDecimal(row.quantityLimit,row.conditionText)}}</dd><dt>状态</dt><dd>{{agreementStatus(row.summaryStatus)}}</dd><dt>统计时间</dt><dd>{{new Date(row.statisticsAt).toLocaleString('zh-CN',{hour12:false})}}</dd><dt>已登记返还金额</dt><dd>{{ formatMoney(row.returnedAmount) }}</dd><dt>返还完成日期</dt><dd>{{row.returnCompletedAt||'—'}}</dd><dt>人工确认依据</dt><dd>{{row.achievementNote||'—'}}</dd></dl></section>
     <section class="pm-info-section"><h3>约定资料</h3><dl class="pm-fields-grid"><dt>供应商</dt><dd>{{row.supplierName}}</dd><template v-for="field in plainFields" :key="field.key"><dt>{{field.label}}</dt><dd>{{row[field.key]??'—'}}</dd></template><dt>负责人</dt><dd>{{people.find(x=>x.userId===row.ownerUserId)?.name||row.ownerUserId}}</dd><dt>备注</dt><dd>{{row.basis||'—'}}</dd></dl></section>
     <section class="pm-info-section"><h3>累计采购物料明细</h3><DataTable :rows="row.materials" :columns="detailColumns" label="累计采购物料明细" empty-text="待关联累计采购物料"><template #cell="{value,row:item,column}"><span :title="item.error||''">{{['orderedQuantity','returnedQuantity','netQuantity'].includes(column.key)?formatDecimal(value,column.key==='netQuantity'?'待核对':'—'):value??'—'}}</span></template></DataTable></section>
     <section class="pm-info-section"><h3>合同附件</h3><ul class="pm-return-files"><li v-for="file in row.attachments" :key="file.id"><span>{{file.filename}}</span><button v-if="['application/pdf','image/png','image/jpeg'].includes(file.contentType)" type="button" class="pm-link-button" @click="openFile(file,true)">查看</button><button type="button" class="pm-link-button" @click="openFile(file)">下载</button></li></ul><p v-if="!row.attachments.length" class="pm-inline-info">暂无合同附件</p>
      <template v-if="allowed&&row.status!=='closed'"><label class="pm-field"><span>添加合同附件（支持多个）</span><AttachmentUploadButton><input type="file" multiple aria-label="合同附件" :disabled="busy" @change="files=Array.from($event.target.files);$event.target.value=''"/></AttachmentUploadButton></label><ul><li v-for="(file,index) in files" :key="index">{{file.name}} <button class="pm-link-button" type="button" :disabled="busy" @click="files.splice(index,1)">移除</button></li></ul><button class="pm-button" type="button" :disabled="busy||!files.length" @click="upload">上传附件</button><p v-if="uploadStatus" role="status">{{uploadStatus}}</p></template>
     </section>
     <section class="pm-info-section"><h3>跟进记录</h3><p v-if="!row.followups.length" class="pm-inline-info">暂无跟进记录</p><article v-for="entry in row.followups" :key="entry.id" class="pm-return-history"><strong>{{entry.occurredOn}} · {{({note:'跟进',eligibility:'人工确认达标',partial:'部分返还',completed:'返还完成',close:'关闭',edit:'修改'})[entry.kind]}}</strong><span>{{entry.note}}</span><small>{{entry.createdByUserId}} · {{ formatMoney(entry.amount) }} 元</small></article></section>
    </template>
   </div>
   <footer class="pm-drawer-actions"><button class="pm-button" type="button" :disabled="busy" @click="close">关闭</button><template v-if="!loading&&allowed"><template v-if="mode==='view'&&row?.status!=='closed'"><button class="pm-button" type="button" :disabled="busy||dirty" @click="edit">编辑</button><button class="pm-button" type="button" :disabled="busy||dirty" @click="beginAction()">登记跟进</button><button class="pm-button pm-danger" type="button" :disabled="busy||dirty" @click="beginAction('close')">关闭约定</button></template><button v-else-if="mode!=='view'" class="pm-button pm-primary" type="submit" :disabled="busy">{{busy?'正在保存…':mode==='edit'?'保存返还约定':'确认登记'}}</button></template></footer>
  </form></ProcurementDisabledHint>
 </PlatformDetailDrawer>
</template>
<style scoped>
.pm-return-form-wrap{display:flex;flex:1;min-height:0;flex-direction:column}.pm-return-form{display:flex;flex:1;flex-direction:column;min-height:0}.pm-return-fieldset{border:0;padding:0;margin:0;min-width:0}.pm-return-selected{padding:0;list-style:none;display:flex;gap:8px;flex-wrap:wrap}.pm-return-selected li{padding:5px 8px;background:var(--pm-surface-muted,#f8fafc);border:1px solid var(--pm-border,#e2e8f0);border-radius:6px}.pm-return-material-picker{max-height:250px}.pm-return-confirm{display:flex;align-items:center;gap:8px;margin-top:16px;font-size:13px}.pm-return-files{padding:0;list-style:none}.pm-return-files li{display:flex;gap:12px;align-items:center;margin-bottom:8px}.pm-return-history{display:grid;gap:6px;border-bottom:1px solid var(--pm-border,#e2e8f0);padding:12px 0}.pm-return-history small{color:var(--pm-muted,#64748b)}
</style>
