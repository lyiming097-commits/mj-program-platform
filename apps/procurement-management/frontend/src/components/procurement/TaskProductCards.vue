<script setup>
import { createValidationGate } from '../../validation/validation-gate.js';
import { computed,nextTick,onBeforeUnmount,ref,watch } from 'vue';
import { PlatformSelect } from '@platform-ui';
import { productDetailColumns,productDetailRow,productFieldDraft } from '../../domain/product-details.js';
import { useProcurementToast } from '../../composables/useProcurementToast.js';
const validation = createValidationGate();
const props=defineProps({task:Object,writable:Boolean,command:Function,requestLeave:Function});
const emit=defineEmits(['action','dirty-change']);
const feedback=useProcurementToast();
const draft=ref(null),snapshot=ref(''),error=ref(''),region=ref(null);
const rows=computed(()=>props.task.products.map(productDetailRow));
const field=key=>({brand:'brand',standard:'custom',deliveryDate:'due',delivery:'delivery',remark:'remark'})[key];
const dirty=computed(()=>Boolean(draft.value)&&JSON.stringify(draft.value)!==snapshot.value);
watch(dirty,value=>emit('dirty-change',value),{flush:'sync'});
function discard(){draft.value=null;error.value='';}
defineExpose({discard});
onBeforeUnmount(()=>emit('dirty-change',false));
function guarded(action){if(props.requestLeave)props.requestLeave(action);else action();}
function edit(row,key){
 if(!props.writable){feedback.warning('当前订单明细为只读状态，不能修改产品信息。',{duration:4200});return;}
 if(!['brand','deliveryDate'].includes(key)){emit('action','productField',{taskId:props.task.id,productId:row.id,field:field(key)});return;}
 guarded(async()=>{draft.value=productFieldDraft(props.task,props.task.products.find(product=>product.id===row.id),field(key));snapshot.value=JSON.stringify(draft.value);error.value='';await nextTick();region.value?.querySelector('input,[role=combobox]')?.focus();});
}
async function save(){
  if (!validation.validate()) return;try{await props.command('saveProductField',JSON.parse(JSON.stringify(draft.value)));discard();}catch(reason){error.value=reason.message;}}
function scroll(event){if(event.target===region.value&&['ArrowLeft','ArrowRight'].includes(event.key)){event.preventDefault();region.value.scrollLeft+=event.key==='ArrowLeft'?-100:100;}}
const truncated=(value,key)=>String(value).length>(key==='delivery'?26:22)?String(value).slice(0,key==='delivery'?26:22)+'...':value;
</script>
<template>
 <p v-if="error" class="pm-inline-warning" role="alert">{{error}}</p>
 <div ref="region" class="pm-table-region" role="region" aria-label="订单明细产品" tabindex="0" @keydown="scroll">
  <table class="pm-table pm-product-summary-table" aria-label="订单明细产品"><colgroup><col v-for="column in productDetailColumns" :key="column.key" :style="{width:column.width+'px'}"/></colgroup><thead><tr><th v-for="column in productDetailColumns" :key="column.key" scope="col">{{column.label}}</th></tr></thead><tbody>
   <template v-for="row in rows" :key="row.id">
    <tr :class="{'pm-product-returned':row.returnInfo}"><td v-for="column in productDetailColumns" :key="column.key">
     <span v-if="column.key==='identity'"><strong>{{row.identity}}</strong><span v-if="row.returnInfo" class="pm-status pm-status-warning" :title="row.returnInfo.text">{{row.returnInfo.label}}</span></span>
     <div v-else-if="draft?.productId===row.id&&((column.key==='brand'&&draft.field==='brand')||(column.key==='deliveryDate'&&draft.field==='due'))" v-form-validation="{ gate: validation, identity: draft.productId }" class="pm-product-inline-edit">
      <PlatformSelect v-validation-field="{ key: 'ownProduct', value: draft.ownProduct?'own':'purchased' }" v-if="draft.field==='brand'" :model-value="draft.ownProduct?'own':'purchased'" :options="[{value:'own',label:'自有'},{value:'purchased',label:'外购'}]" @update:model-value="draft.ownProduct=$event==='own'" aria-label="品牌属性"/>
      <template v-else><input v-validation-field="{ key: 'due', value: draft.due }" v-model="draft.due" type="date" aria-label="交期"/><PlatformSelect v-validation-field="{ key: 'urgentStatus', value: draft.urgentStatus }" v-model="draft.urgentStatus" :options="['不急','急'].map(value=>({value,label:value}))" aria-label="急缓状态"/></template>
      <div class="pm-toolbar"><button type="button" class="pm-button pm-small" @click="discard">取消</button><button data-validation-submit type="button" class="pm-button pm-primary pm-small" @click="save">保存</button></div>
     </div>
     <button v-else type="button" class="pm-link pm-product-field-value" :title="({brand:'点击编辑品牌属性',standard:'双击选择标准/定制并维护定制内容',deliveryDate:'点击编辑交期和急缓状态',delivery:'双击查看完整交付说明',remark:'双击查看完整备注'})[column.key]" @click="['brand','deliveryDate'].includes(column.key)&&edit(row,column.key)" @dblclick="edit(row,column.key)" @keydown.enter.prevent="edit(row,column.key)">{{['delivery','remark'].includes(column.key)?truncated(row[column.key],column.key):row[column.key]}}</button>
    </td></tr>
   </template>
  </tbody></table>
 </div>
</template>
