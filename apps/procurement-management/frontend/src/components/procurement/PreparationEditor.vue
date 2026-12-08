<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { computed } from 'vue';
import FormField from './FormField.vue';
import WorkshopProductionEditor from './WorkshopProductionEditor.vue';
import FinishedPurchaseEditor from './FinishedPurchaseEditor.vue';
import PartPurchaseEditor from './PartPurchaseEditor.vue';
import PreparationRunRecords from './PreparationRunRecords.vue';
import LocalFileField from './LocalFileField.vue';
const props=defineProps({draft:Object,errors:Object,state:Object});
const emit=defineEmits(['action']);
const production=computed(()=>props.draft.action==='车间生产');
function linked(row){return props.state.purchases.find(p=>p.taskId===props.draft.taskId&&p.productId===props.draft.productId&&(p.splitId||'')===props.draft.splitId&&(p.contractKind==='outsourcing')===production.value&&p.code===(row?.code||props.draft.code||props.state.tasks.find(t=>t.id===props.draft.taskId)?.products.find(p=>p.id===props.draft.productId)?.code));}
function contract(row){
 if(row)row.selected=true;
 const existing=linked(row);
 if(existing)return emit('action','purchase-detail',{purchaseId:existing.id});
 const product=props.state.tasks.find(t=>t.id===props.draft.taskId)?.products.find(p=>p.id===props.draft.productId);
 const material=row?{...row,quantity:qty(row),price:row.unitPrice,unit:row.unit}:{...product,name:props.draft.itemName,quantity:props.draft.purchaseQty,price:props.draft.unitPrice,unit:props.draft.quantityUnit,supplier:props.draft.supplier,arrivalDate:props.draft.arrivalDate};
 emit('action','purchase',{contractKind:production.value?'outsourcing':'purchase',sourceAction:props.draft.action,taskId:props.draft.taskId,productId:props.draft.productId,splitId:props.draft.splitId,material:{...material,contact:props.draft.owner}});
}
const qty=p=>p.locked?p.executionQty:Math.round((p.bomQty+Number(p.reserveQty||0))*1e4)/1e4;
</script>
<template>
 <div class="pm-dialog-body">
  <FinishedPurchaseEditor v-if="draft.action==='成品采购'" :draft="draft" :errors="errors" :purchase="linked()" @contract="contract()" @action="(kind,payload)=>emit('action',kind,payload)"/>
  <PartPurchaseEditor v-else-if="!production" :draft="draft" :errors="errors" :linked="linked" :state="state" @contract="contract" @action="(kind,payload)=>emit('action',kind,payload)"/>
  <WorkshopProductionEditor v-else :draft="draft" :errors="errors" :state="state" @contract="contract" @action="(kind,payload)=>emit('action',kind,payload)"/>
  <div v-if="!production" class="pm-toolbar"><label><ProcurementDisabledHint :disabled="true" reason="该状态由实际执行及仓储回执自动计算，不能手动修改。"><input type="checkbox" :checked="draft.completion?.arrived" disabled/></ProcurementDisabledHint>到货完成</label><label><ProcurementDisabledHint :disabled="!draft.completion?.ready" :reason="draft.completion?.reason || '执行前置条件尚未完成，请先核对采购、生产及仓储回执。'"><input v-validation-field="{ key: 'done', value: draft.done }" v-model="draft.done" type="checkbox" :disabled="!draft.completion?.ready"/></ProcurementDisabledHint>{{draft.action}}完毕</label><p class="pm-muted">{{draft.completion?.ready?'已全部到货并检验合格入库，可确认采购完毕。':'等待仓库登记到货及检验结果。'}}</p></div>
  <div class="pm-form-grid"><FormField :label="production?'生产负责人':'采购经办人'" required :error="errors.owner"><input v-validation-field="{ key: 'owner', value: draft.owner }" v-model="draft.owner"/></FormField></div>
  <FormField label="备注"><textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="3"/></FormField>
  <LocalFileField v-validation-field="{ key: 'files', value: draft.files }" v-model="draft.files"/>
  <PreparationRunRecords :records="draft.actionRecords"/>
 </div>
</template>
