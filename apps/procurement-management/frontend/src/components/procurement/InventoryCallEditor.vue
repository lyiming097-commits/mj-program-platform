<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import LocalFileField from './LocalFileField.vue';
import FormField from './FormField.vue';
import PreparationRunRecords from './PreparationRunRecords.vue';
defineProps({draft:Object,errors:Object});
const emit=defineEmits(['remind']);
function defaultQuantity(event,draft){event.preventDefault();if(!String(draft.quantity).trim()&&draft.total>draft.requested)draft.quantity=draft.total-draft.requested;}
</script>
<template>
 <p>{{draft.productName}} · {{draft.code}}</p>
 <h4>仓库处理状态</h4><p>{{draft.handoff?.inspection}} · {{draft.handoff?.outbound}}</p>
 <dl class="pm-fields-grid"><div v-for="[label,value] in [['已收 / 送检',draft.handoff?.received],['合格入库',draft.handoff?.accepted],['不合格',draft.handoff?.rejected],['待检',draft.handoff?.quarantined]]" :key="label"><dt>{{label}}</dt><dd>{{value||0}}</dd></div></dl>
 <div class="pm-toolbar"><ProcurementDisabledHint :disabled="!draft.requested" reason="请先提交库存调用申请，再催仓库处理。"><button type="button" class="pm-button" :disabled="!draft.requested" @click="emit('remind')">催仓库处理</button></ProcurementDisabledHint><span class="pm-muted">采购知道车间已有成品时登记调用；仓库检验合格入库后才可发货。</span></div>
 <p v-if="draft.handoff?.reminders?.length" class="pm-muted">最近催办：{{draft.handoff.reminders.at(-1).by}} · {{draft.handoff.reminders.at(-1).time}}</p>
 <div class="pm-form-grid">
  <FormField label="产品数量"><input v-validation-field="{ key: [].join('.'), value: `${draft.total} ${draft.unit}` }" :value="`${draft.total} ${draft.unit}`" readonly/></FormField>
  <FormField label="已累计调用"><input v-validation-field="{ key: [].join('.'), value: `${draft.requested} ${draft.unit}` }" :value="`${draft.requested} ${draft.unit}`" readonly/></FormField>
  <FormField label="本次库存调用数量" required :error="errors.quantity"><input v-validation-field="{ key: 'quantity', value: draft.quantity }" v-model="draft.quantity" type="number" min="1" :max="draft.total-draft.requested" step="1" :placeholder="draft.total>draft.requested?`回车默认 ${draft.total-draft.requested} ${draft.unit}，或手动输入`:'当前无剩余数量'" @keydown.enter="defaultQuantity($event,draft)"/></FormField>
  <FormField label="当前剩余数量"><input v-validation-field="{ key: [].join('.'), value: `${Math.max(0,draft.total-draft.requested)} ${draft.unit}` }" :value="`${Math.max(0,draft.total-draft.requested)} ${draft.unit}`" readonly/></FormField>
  <FormField label="调用登记时间" required :error="errors.date"><input v-validation-field="{ key: 'date', value: draft.date }" v-model="draft.date" type="date"/></FormField>
  <FormField label="库存调用经办人" required :error="errors.owner"><input v-validation-field="{ key: 'owner', value: draft.owner }" v-model="draft.owner"/></FormField>
 </div>
 <label><input v-validation-field="{ key: 'done', value: draft.done }" v-model="draft.done" type="checkbox"/>库存调用完毕</label>
 <p class="pm-muted">库存调用只用于当前订单，不会反写产品库库存数据。</p>
 <FormField label="库存调用说明"><textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="3" placeholder="填写库存判断依据、库位、调用批次、异常说明等。"/></FormField>
 <PreparationRunRecords :records="draft.actionRecords"/>
 <LocalFileField v-validation-field="{ key: 'files', value: draft.files }" v-model="draft.files"/>
 <p class="pm-muted">仓库接收数量与实际出库结果只读，由仓库回传。</p>
</template>
