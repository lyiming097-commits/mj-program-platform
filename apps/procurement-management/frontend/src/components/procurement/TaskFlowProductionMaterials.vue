<script setup>
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
import { formatDecimal } from '../../domain/stock-quantity.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { formatStockQuantity } from '../../domain/stock-quantity.js';

import {PlatformSearchSelect} from '@platform-ui';
import FormField from './FormField.vue';
import StatusBadge from './StatusBadge.vue';
import ServerReminderActions from './ServerReminderActions.vue';
const props = defineProps({ui:Object,row:Object,task:Object,state:Object,writable:Boolean});
const emit=defineEmits(['progress','action']);
const quantity=part=>Math.round((Number(part.quantity)+Number(part.reserveQuantity))*10000)/10000;
const completed=part=>Number(part.execution?.completedQuantity||0);
const status=part=>completed(part)>=quantity(part)&&quantity(part)>0?'生产完成':part.sourceType==='outsource'?(part.execution?.statuses?.includes('ordered')?'已下发':'待制作委外合同'):(part.execution?.statuses?.length?'生产中':'待下发');
const selection = useListRangeSelection(() => props.ui.draft.parts, {
  eligible: part => !part.locked,
  scope: () => props.ui.draft,
});
</script>
<template>
 <h3>车间生产零部件清单</h3>
 <p v-if="ui.supply.error" class="pm-error" role="alert">{{ui.supply.error}} <button type="button" class="pm-link" @click="ui.supply.load()">重试</button></p>
 <article v-for="part in ui.draft.parts" :key="part.id" class="pm-info-section">
  <div class="pm-section-heading"><label><ProcurementDisabledHint :disabled="part.locked" reason="该明细已生成执行单据，不能直接修改数量或供应商。"><input v-validation-field="{ key: ['parts',ui.draft.parts.indexOf(part),'selected'].join('.'), value: part.selected, identity: part }" v-bind="selection.bind(part)" :checked="part.selected" type="checkbox" :disabled="part.locked"/></ProcurementDisabledHint>{{part.name}} · {{part.code}} · {{row.product.custom?'定制产品':'标准产品'}}</label><button class="pm-button" type="button" @click="emit('progress',part,true)">查看图纸</button></div>
  <p>BOM 用量 {{ formatDecimal(part.usage) }} {{part.unit}}/产品；{{part.sourceType==='outsource'?'加工方式：委外加工':'车间生产'}}；可用库存 {{formatStockQuantity(part.available)}} {{part.unit}}（仅供查看）</p>
  <div class="pm-form-grid">
   <FormField label="BOM数量"><input v-validation-field="{ key: [].join('.'), value: `${part.quantity} ${part.unit}` }" :value="`${part.quantity} ${part.unit}`" readonly/></FormField>
   <FormField label="备库数量"><ProcurementDisabledHint :disabled="Boolean(part.locked)" reason="该明细已下发生产或委外任务，请在关联任务中维护。"><input v-validation-field="{ key: ['parts',ui.draft.parts.indexOf(part),'reserveQuantity'].join('.'), value: part.reserveQuantity, identity: part }" v-model="part.reserveQuantity" type="number" min="0" step="0.0001" :readonly="part.locked" :tabindex="(part.locked) ? -1 : undefined"/></ProcurementDisabledHint></FormField>
   <FormField label="建议生产数量"><input v-validation-field="{ key: [].join('.'), value: `${quantity(part)} ${part.unit}` }" :value="`${quantity(part)} ${part.unit}`" readonly/></FormField>
   <FormField :label="part.sourceType==='outsource'?'加工完成数':'已登记完成数'"><input v-validation-field="{ key: [].join('.'), value: `${completed(part)} ${part.unit}` }" :value="`${completed(part)} ${part.unit}`" readonly/></FormField>
   <FormField label="剩余数量"><input v-validation-field="{ key: [].join('.'), value: `${Math.max(0,quantity(part)-completed(part))} ${part.unit}` }" :value="`${Math.max(0,quantity(part)-completed(part))} ${part.unit}`" readonly/></FormField>
   <FormField v-if="part.sourceType==='outsource'" label="采购单位"><ProcurementDisabledHint :disabled="part.locked" reason="该明细已生成执行单据，不能直接修改数量或供应商。"><PlatformSearchSelect v-validation-field="{ key: ['parts',ui.draft.parts.indexOf(part),'supplierProfileId'].join('.'), value: part.supplierProfileId, identity: part }" :model-value="part.supplierProfileId" @update:model-value="ui.supply.select(part,$event)" :options="ui.suppliers" :disabled="part.locked" :menu-z-index="180"/></ProcurementDisabledHint></FormField>
   <FormField v-if="part.sourceType==='outsource'" label="加工单价"><ProcurementDisabledHint :disabled="Boolean(part.locked)" reason="该明细已下发生产或委外任务，请在关联任务中维护。"><input data-money="true" v-validation-field="{ key: ['parts',ui.draft.parts.indexOf(part),'unitPrice'].join('.'), value: part.unitPrice, identity: part }" v-model="part.unitPrice" @input="ui.supply.priceChanged(part)" type="text" inputmode="decimal" min="0" step="0.000001" :readonly="part.locked" :tabindex="(part.locked) ? -1 : undefined"/></ProcurementDisabledHint></FormField>
  </div>
  <p v-if="ui.supply.message(part)" class="pm-muted">{{ui.supply.message(part)}}</p>
  <div class="pm-toolbar"><button class="pm-button" type="button" @click="part.sourceType==='outsource'?ui.contract(part):emit('progress',part,false)">{{part.sourceType==='outsource'?(part.purchaseId?'查看委外合同':'制作委外合同'):'查看生产进度'}}</button><StatusBadge :value="status(part)"/></div>
  <p class="pm-muted">完成过程数据记录：<span v-if="!part.execution?.records?.length">暂无完成过程记录。</span></p>
  <ol v-if="part.execution?.records?.length" class="pm-activity"><li v-for="record in part.execution.records" :key="record.id">{{record.date}} · {{ formatDecimal(record.quantity) }} {{part.unit}} · {{record.note}}</li></ol>
 </article>
 <p v-if="!ui.draft.parts.length" class="pm-muted">暂无车间生产零部件。</p>
 <p>内部生产件点击“查看生产进度”；委外合同在制作窗口下载，审批后确认下发。</p>
 <ServerReminderActions :state="state" :task-id="task.id" node-id="purchase" :writable="writable" @action="(kind,payload)=>emit('action',kind,payload)"/>
</template>
