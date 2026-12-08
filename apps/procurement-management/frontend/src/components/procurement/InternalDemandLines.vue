<script setup>
import { ref } from 'vue';
import { defaultLineMode } from '../../domain/direct-purchase.js';
import { PlatformSearchSelect } from '@platform-ui';
import { Plus, Trash2 } from '@lucide/vue';
import { useRemoteProcurementItems } from '../../composables/useRemoteProcurementItems.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
const props=defineProps({draft:Object,errors:Object});
const choice=ref('');
const catalog=useRemoteProcurementItems(()=>[choice.value,...props.draft.products.map(row=>row.itemId)].filter(Boolean));
function addCatalog(){
 const item=catalog.cache.value.get(choice.value);
 if(!item)return;
 props.draft.products.push({...item,id:crypto.randomUUID(),itemId:item.id,code:item.code,name:item.name,
  quantity:'1',price:'',due:props.draft.due,requirement:'',supply:item.defaultSupply||'buy',
  stockCategory:({finished:'成品',semi_finished:'半成品',material:'物料'})[item.kind]||'物料',entrySource:'catalog',executionMode:defaultLineMode(item)});
 choice.value='';
}
function addManual(){props.draft.products.push({id:crypto.randomUUID(),itemId:null,entrySource:'manual',executionMode:'direct_purchase',name:'',code:'',model:'',brand:'',unit:'',quantity:'',price:'',due:props.draft.due,requirement:'',supply:'buy',stockCategory:'物料'});}
const fields=[['name','物料名称'],['model','规格型号'],['brand','品牌'],['unit','单位'],['quantity','数量','number'],['price','预估单价','number'],['due','期望到货日期','date'],['requirement','备注']];
const locked=(row,key)=>Boolean(row.itemId)&&['name','model','brand','unit'].includes(key);
</script>
<template>
 <section v-validation-field="{ key: 'products', value: draft.products, required: true, label: '至少一条需求明细' }" class="pm-form-section" aria-label="内部需求明细">
  <h3>内部需求明细</h3>
  <div class="pm-toolbar">
   <PlatformSearchSelect v-validation-field="{ key: 'choice', value: choice }" v-model="choice" :options="catalog.options.value" :fetch-options="catalog.search" :fetch-key="catalog.fetchKey.value" placeholder="搜索档案物料名称或编码" aria-label="选择需求档案" :menu-z-index="180"/>
   <ProcurementDisabledHint :disabled="!choice" reason="请先选择要加入的产品或物料档案。"><button type="button" class="pm-button" :disabled="!choice" @click="addCatalog"><Plus :size="15"/>从档案添加</button></ProcurementDisabledHint>
   <button type="button" class="pm-button" @click="addManual"><Plus :size="15"/>手动填写辅料</button>
  </div>
  <p v-if="catalog.error.value" class="pm-field-error" role="alert">{{catalog.error.value}}</p>
  <p v-if="errors.products" class="pm-field-error" role="alert">{{errors.products}}</p>
  <div class="pm-form-table-scroll">
   <table class="pm-table pm-edit-table pm-internal-demand-table" aria-label="内部需求明细表">
    <colgroup><col style="width:135px"/><col style="width:165px"/><col style="width:190px"/><col style="width:150px"/><col style="width:120px"/><col style="width:85px"/><col style="width:115px"/><col style="width:120px"/><col style="width:165px"/><col style="width:210px"/><col style="width:65px"/></colgroup>
    <thead><tr><th>办理类型</th><th>录入来源 / 编码</th><th v-for="[key,label] in fields" :key="key">{{label}}{{['name','unit','quantity','due'].includes(key)?' *':''}}</th><th>操作</th></tr></thead>
    <tbody>
     <tr v-for="(line,index) in draft.products" :key="line.id">
      <td><select v-validation-field="{ key: ['products',index,'executionMode'].join('.'), value: line.executionMode, identity: line }" v-if="line.entrySource!=='manual'" v-model="line.executionMode" :aria-label="`第${index+1}项办理类型`"><option value="product_flow">产品执行</option><option value="direct_purchase">直接采购</option></select><span v-else>直接采购<small>手填辅料</small></span></td>
      <td>{{line.entrySource==='manual'?'手动填写':'档案选择'}}<small>{{line.code||'提交后生成编码'}}</small></td>
      <td v-for="[key,label,type] in fields" :key="key"><ProcurementDisabledHint :disabled="locked(line,key)" reason="档案基础信息只读；如需替换物料，请移除此行后重新选择档案。"><input inputmode="decimal" :data-money="key==='price'" v-validation-field="{ key: ['products',index,key].join('.'), value: line[key], identity: line, required: ['name','unit','quantity','due'].includes(key) }" v-model="line[key]" :type="key==='price'?'text':(type||'text')" :readonly="locked(line,key)" :tabindex="locked(line,key)?-1:undefined" :min="type==='number'?0:undefined" :step="type==='number'?(key==='price'?'0.000001':'0.000001'):undefined" :aria-label="`明细第${index+1}项${label}`" :aria-invalid="Boolean(errors[`products.${index}.${key}`])" @input="delete errors[`products.${index}.${key}`]"/></ProcurementDisabledHint><small v-if="errors[`products.${index}.${key}`]" class="pm-field-error">{{errors[`products.${index}.${key}`]}}</small></td>
      <td><button type="button" class="pm-icon-button" :aria-label="`移除明细第${index+1}项`" @click="draft.products.splice(index,1)"><Trash2 :size="15"/></button></td>
     </tr>
     <tr v-if="!draft.products.length"><td :colspan="fields.length+3" class="pm-muted">从档案选择物料，或手动填写辅料。</td></tr>
    </tbody>
   </table>
  </div>
 </section>
</template>

<style scoped>
.pm-internal-demand-table { min-width: 1520px; table-layout: fixed; }
.pm-internal-demand-table th { white-space: nowrap; }
</style>
