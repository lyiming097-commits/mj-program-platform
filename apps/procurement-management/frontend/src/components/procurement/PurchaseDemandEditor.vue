<script setup>
import { sumMoney } from '../../domain/money.js';
import { computed } from 'vue';
import { Plus, Trash2 } from '@lucide/vue';
import { PlatformSearchSelect } from '@platform-ui';
import FormField from './FormField.vue';
import { money } from "../../domain/constants.js";
import { contractAmount } from '../../domain/contracts.js';
import { businessSettings,demandTemplateColumns } from '../../domain/business-settings.js';
import { peopleOptions,supplierOptions } from '../../data/server/options.js';
const props = defineProps({draft:Object,errors:Object,state:Object});
const settings=computed(()=>businessSettings(props.state||{}));
const templates=computed(()=>[...settings.value.templates,...(props.draft.templateSnapshot&&!settings.value.templates.some(t=>t.id===props.draft.templateSnapshot.id)?[props.draft.templateSnapshot]:[])]);
const columns=computed(()=>demandTemplateColumns(props.draft.templateSnapshot?.id===props.draft.template?props.draft.templateSnapshot:templates.value.find(template=>template.id===props.draft.template)));
function addLine() {
  props.draft.products.push({id:crypto.randomUUID(),code:'',brand:'',name:'',model:'',unit:'件',price:0,quantity:1,due:props.draft.due,requirement:'',supplierContact:''});
}
</script>
<template>
  <div class="pm-dialog-body">
    <section class="pm-form-section"><h3>采购需求</h3>
      <div class="pm-form-grid">
        <FormField label="采购需求名称" required wide :error="errors.name" v-slot="a"><input v-validation-field="{ key: 'name', value: draft.name }" v-model="draft.name" :aria-invalid="a.invalid" :aria-describedby="a.describedby"/></FormField>
        <FormField label="需求提出部门" required :error="errors.department"><PlatformSearchSelect v-validation-field="{ key: 'department', value: draft.department }" v-model="draft.department" :options="state?.server?state.server.people.departments:settings.departments" aria-label="需求提出部门" :invalid="Boolean(errors.department)" :menu-z-index="180"/></FormField>
        <FormField label="需求提出人员" required :error="errors.requester" v-slot="a"><PlatformSearchSelect v-validation-field="{ key: 'requester', value: draft.requester }" v-if="state?.server" v-model="draft.requester" :options="peopleOptions(state)" aria-label="需求提出人员" :menu-z-index="180"/><input v-validation-field="{ key: 'requester', value: draft.requester }" v-else v-model="draft.requester" :aria-invalid="a.invalid" :aria-describedby="a.describedby"/></FormField>
        <FormField label="需求类型" required :error="errors.demandType"><select v-validation-field="{ key: 'demandType', value: draft.demandType }" v-model="draft.demandType"><option v-for="value in [...new Set([...settings.demandTypes, ...(draft.demandType?[draft.demandType]:[])])]" :key="value">{{value}}</option></select></FormField>
        <FormField label="采购物料类型" required :error="errors.materialType"><select v-validation-field="{ key: 'materialType', value: draft.materialType }" v-model="draft.materialType"><option v-for="value in [...new Set([...settings.orderTypes, ...(draft.materialType?[draft.materialType]:[])])]" :key="value">{{value}}</option></select></FormField>
        <FormField label="意向供应商（可选）"><PlatformSearchSelect v-validation-field="{ key: 'intendedSupplier', value: draft.intendedSupplier }" v-model="draft.intendedSupplier" :options="supplierOptions(state)" aria-label="意向供应商" placeholder="待定" :menu-z-index="180"/></FormField>
        <FormField label="采购员（可选）"><PlatformSearchSelect v-validation-field="{ key: 'requestedBuyer', value: draft.requestedBuyer }" v-model="draft.requestedBuyer" :options="peopleOptions(state,true)" aria-label="需求指定采购员" placeholder="待分配" :menu-z-index="180"/></FormField>
        <FormField label="期望到货日期" required :error="errors.due" v-slot="a"><input v-validation-field="{ key: 'due', value: draft.due }" v-model="draft.due" type="date" :aria-invalid="a.invalid" :aria-describedby="a.describedby"/></FormField>
      </div>
    </section>
    <section class="pm-form-section"><h3>采购明细</h3>
      <div class="pm-segment" role="group" aria-label="采购明细录入方式"><button type="button" :class="{active:draft.detailMode==='remark'}" @click="draft.detailMode='remark'">备注模式</button><button type="button" :class="{active:draft.detailMode==='table'}" @click="draft.detailMode='table'">表格模式</button></div>
      <FormField v-if="draft.detailMode === 'remark'" label="采购明细备注" required :error="errors.detailRemark" v-slot="a"><textarea v-validation-field="{ key: 'detailRemark', value: draft.detailRemark }" v-model="draft.detailRemark" rows="4" :aria-invalid="a.invalid" :aria-describedby="a.describedby"/></FormField>
      <template v-else>
        <div class="pm-toolbar"><FormField label="标准明细模板"><select v-validation-field="{ key: 'template', value: draft.template }" v-model="draft.template"><option v-for="template in templates" :key="template.id" :value="template.id">{{template.name}}</option></select></FormField><button type="button" class="pm-button" @click="addLine"><Plus :size="15"/>增加明细</button></div>
        <p v-if="errors.products" class="pm-field-error" role="alert">{{errors.products}}</p>
        <div class="pm-form-table-scroll"><table class="pm-table pm-edit-table" aria-label="采购需求明细表"><thead><tr><th v-for="[key,label] in columns" :key="key">{{label}}</th><th>操作</th></tr></thead><tbody>
          <tr v-for="(line,index) in draft.products" :key="line.id"><td v-for="[key,label,type] in columns" :key="key">
            <span v-if="key==='amount'">{{money(contractAmount(line.quantity,line.price))}}</span>
            <template v-else><input inputmode="decimal" :data-money="key==='price'" v-validation-field="{ key: ['products',index,key].join('.'), value: line[key], identity: line }" v-model="line[key]" :type="key==='price'?'text':(type || 'text')" :step="type==='number' ? (key==='price'?'0.000001':'0.0001') : undefined" :min="type==='number' ? 0 : undefined" :aria-label="`采购第${index+1}项${label}`" :aria-invalid="Boolean(errors[`products.${index}.${key}`])"/><small v-if="errors[`products.${index}.${key}`]" class="pm-field-error">{{errors[`products.${index}.${key}`]}}</small></template>
          </td><td><button type="button" class="pm-icon-button" :aria-label="`删除采购明细${index+1}`" @click="draft.products.splice(index,1)"><Trash2 :size="15"/></button></td></tr>
          <tr v-if="!draft.products.length"><td :colspan="columns.length+1" class="pm-muted">暂无采购明细</td></tr>
        </tbody></table></div>
        <p class="pm-form-total">采购金额合计 <strong>{{money(sumMoney(draft.products.map(p=>contractAmount(p.quantity,p.price))))}}</strong></p>
      </template>
      <FormField label="需求说明"><textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="3"/></FormField>
      <FormField v-if="draft.id" label="修改说明" required :error="errors.correctionNote" v-slot="a"><textarea v-validation-field="{ key: 'correctionNote', value: draft.correctionNote }" v-model="draft.correctionNote" rows="3" :aria-invalid="a.invalid" :aria-describedby="a.describedby"/></FormField>
    </section>
  </div>
</template>
