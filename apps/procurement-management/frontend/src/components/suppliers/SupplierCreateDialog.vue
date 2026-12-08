<script setup>
import { computed, onScopeDispose, ref, watch } from 'vue';
import BusinessDialog from '../procurement/BusinessDialog.vue';
import FormField from '../procurement/FormField.vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import PlatformSearchSelect from '@platform-ui/PlatformSearchSelect.vue';
import { supplierSupplyGateway } from '../../data/supplier-supply-gateway.js';
import { useProcurementBusiness } from '../../composables/procurement-business.js';
import { canUseBusiness } from '../../domain/access.js';
const props=defineProps({suspended:Boolean,requestLeave:Function,supplier:Object});
const emit=defineEmits(['close','saved','dirty-change','busy-change']);
const business=useProcurementBusiness();
const initial={code:'',name:'',contactName:'',contactPhone:'',taxNumber:'',address:'',cooperationStatus:''};
const form=ref({...initial}),error=ref(''),saving=ref(false),loading=ref(false),optionsError=ref(''),statuses=ref([]);
const scoped=computed(()=>business.state.value.server?.access?.features?.supplierCompanyDirectory===true);
const company=ref(props.supplier?.companySubjectId || ''), region=ref('');
const companies=ref([]), regions=ref([]);
const dirty=computed(()=>JSON.stringify(form.value)!==JSON.stringify(initial)
  || company.value !== (props.supplier?.companySubjectId || '') || Boolean(region.value));
const allowed=computed(()=>business.state.value.server?.access?.features?.supplierDirectoryActions===true&&business.writable?.value!==false&&canUseBusiness(business.state.value));
watch(dirty,value=>emit('dirty-change',value),{immediate:true,flush:'sync'});
watch(saving,value=>emit('busy-change',value),{flush:'sync'});
let command=null;
const controller=new AbortController();
async function loadOptions(){
 loading.value=true;optionsError.value='';
 try{
  const data=await supplierSupplyGateway.supplierOptions({signal:controller.signal});
  statuses.value=data.cooperationStatuses||[];
  companies.value=(data.companies||[]).map(row=>({value:row.id,label:row.name,searchText:`${row.pinyin} ${row.pinyinInitials}`}));
  regions.value=(data.regions||[]).map(row=>({value:row.prefix,label:`${row.prefix} · ${row.label}`}));
 }
 catch(cause){if(!controller.signal.aborted)optionsError.value=cause.message||'合作状态加载失败';}
 finally{loading.value=false;}
}
function close(){if(saving.value)return;const action=()=>emit('close');if(props.requestLeave)props.requestLeave(action);else action();}
async function save(){
 if(saving.value||loading.value||optionsError.value||!allowed.value)return;
 let values=Object.fromEntries(Object.entries(form.value).map(([key,value])=>[key,value.trim()]));
 if(props.supplier) {
  if(!company.value){error.value='请选择所属公司。';return;}
  values={companySubjectId:company.value,expectedVersion:Number(props.supplier.version)};
 } else if(scoped.value) {
  delete values.code;
  Object.assign(values,{companySubjectId:company.value,regionPrefix:region.value});
  if(!values.companySubjectId||!values.regionPrefix||!values.name||!values.cooperationStatus){error.value='请填写供应商名称并选择公司、地区和合作状态。';return;}
 } else if(!values.code||!values.name||!values.cooperationStatus){error.value='请填写供应商编码、名称并选择合作状态。';return;}
 const serialized=JSON.stringify(values);
 if(!command||command.serialized!==serialized)command={serialized,body:{...values,operationId:crypto.randomUUID()}};
 saving.value=true;error.value='';
 try{
  const result=props.supplier
   ? await supplierSupplyGateway.changeSupplierCompany(props.supplier.id,command.body)
   : await supplierSupplyGateway.createSupplier(command.body);
  saving.value=false;emit('dirty-change',false);emit('saved',result);
 }
 catch(cause){error.value=cause.message||'新增供应商失败，请重试。';}
 finally{saving.value=false;}
}
onScopeDispose(()=>{controller.abort();emit('dirty-change',false);emit('busy-change',false);});
loadOptions();
</script>
<template>
 <BusinessDialog open :title="supplier ? '维护供应商公司' : '新增供应商'" :subtitle="supplier?.name" :busy="saving" :suspended="suspended" @close="close">
  <form class="pm-dialog-form" @submit.prevent="save">
   <div class="pm-dialog-body">
    <p v-if="loading" class="pm-inline-info" role="status">正在读取合作状态…</p>
    <p v-if="optionsError" class="pm-error" role="alert">{{optionsError}} <button type="button" class="pm-link-button" @click="loadOptions">重试合作状态</button></p>
    <ProcurementDisabledHint region :disabled="saving||!allowed" :reason="saving?'正在保存供应商，请稍候。':'当前账号没有采购办理权限或后端尚未支持新增供应商。'" label="供应商资料">
    <fieldset class="pm-flow-preparation-fields" :disabled="saving||!allowed">
     <div class="pm-form-grid">
      <FormField v-if="scoped" label="所属公司" required><PlatformSearchSelect v-model="company" :options="companies" aria-label="所属公司" required :menu-z-index="180"/></FormField>
      <template v-if="!supplier">
      <FormField v-if="scoped" label="编码地区" required><PlatformSearchSelect v-model="region" :options="regions" aria-label="编码地区" required :menu-z-index="180"/></FormField>
      <FormField v-else label="供应商编码" required><input v-model="form.code" v-validation-field="{key:'code',value:form.code}" aria-label="供应商编码" maxlength="64" required/></FormField>
      <FormField label="供应商名称" required><input v-model="form.name" v-validation-field="{key:'name',value:form.name}" aria-label="供应商名称" maxlength="255" required/></FormField>
      <FormField label="合作状态" required><PlatformSearchSelect v-model="form.cooperationStatus" v-validation-field="{key:'cooperationStatus',value:form.cooperationStatus}" :options="statuses.map(value=>({value,label:value}))" aria-label="合作状态" required :menu-z-index="180"/></FormField>
      <FormField label="联系人"><input v-model="form.contactName" aria-label="联系人" maxlength="100"/></FormField>
      <FormField label="联系电话"><input v-model="form.contactPhone" aria-label="联系电话" maxlength="100"/></FormField>
      <FormField label="税号"><input v-model="form.taxNumber" aria-label="税号" maxlength="80"/></FormField>
      <FormField label="地址" wide><textarea v-model="form.address" aria-label="地址" maxlength="2000" rows="2"/></FormField>
      </template>
     </div>
    </fieldset>
    </ProcurementDisabledHint>
    <p v-if="error" class="pm-error" role="alert">{{error}}</p>
   </div>
   <footer class="pm-dialog-footer">
    <ProcurementDisabledHint :disabled="saving" reason="正在保存供应商，请稍候。"><button type="button" class="pm-button" :disabled="saving" @click="close">取消</button></ProcurementDisabledHint>
    <ProcurementDisabledHint :disabled="saving||loading||Boolean(optionsError)||!statuses.length||!allowed" :reason="saving?'正在保存供应商，请稍候。':!allowed?'当前账号没有采购办理权限或后端尚未支持新增供应商。':loading?'正在读取合作状态，请稍候。':'请先成功读取合作状态。'"><button type="submit" class="pm-button pm-primary" :disabled="saving||loading||Boolean(optionsError)||!statuses.length||!allowed">{{saving?'正在保存…':'保存供应商'}}</button></ProcurementDisabledHint>
   </footer>
  </form>
 </BusinessDialog>
</template>
