<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import AttachmentUploadButton from './AttachmentUploadButton.vue';
import { contractAmount } from '../../domain/contracts.js';
import { formatMoney } from '../../domain/money.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { computed, ref } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';

import FormField from './FormField.vue';
import TaskFlowFiles from './TaskFlowFiles.vue';
import TaskFlowCustomization from './TaskFlowCustomization.vue';
import TaskFlowProductionMaterials from './TaskFlowProductionMaterials.vue';
import TaskFlowProductionForm from './TaskFlowProductionForm.vue';
import TaskFlowStockForm from './TaskFlowStockForm.vue';
import TaskStockReservationForm from './TaskStockReservationForm.vue';
import TaskFlowPartsForm from './TaskFlowPartsForm.vue';
import TaskFlowFinishedPurchaseForm from './TaskFlowFinishedPurchaseForm.vue';

import { partsStockPlan } from '../../domain/parts-stock.js';

const props = defineProps({ ui:Object, task:Object, state:Object, writable:Boolean, batchDisabledReason:String });
const emit = defineEmits(['action','progress']);
const partsFields = ref(null), productionFields = ref(null);
defineExpose({ reveal: key => type.value === 'production' ? productionFields.value?.reveal(key) : partsFields.value?.reveal(key) });
const type = computed(() => props.ui.form.type);
const row = computed(() => props.ui.form.row);
const d = computed(() => props.ui.draft);

const arrival = computed(() => props.ui.purchaseFacts);
const parts = computed(() => d.value.parts.filter(part => part.selected));
const columns = [['selected','选择',70],['name','零部件',220],['quantity','BOM数量',150],['reserve','备库数量',130],['suggested','建议采购数量',150],['supplier','采购单位',220],['unitPrice','单价',120],['status','状态',130]].map(([key,label,width])=>({key,label,width}));
const stockPlan = computed(() => partsStockPlan(d.value.parts));
const quantity = part => stockPlan.value.get(part.id)?.purchase || '0';
const money = value => value == null ? '—' : `¥ ${formatMoney(value)}`;
</script>
<template>
  <TaskFlowCustomization v-if="type==='custom'" :row="row"/>
  <TaskStockReservationForm v-else-if="type==='stock' && !ui.form.registrationId && !ui.finishedInbound" :ui="ui" :task="task" @action="(kind,payload)=>emit('action',kind,payload)"/>
  <TaskFlowStockForm v-else-if="(type==='stock')" :key="ui.form.registrationId || d.operationId" :ui="ui" :task="task" @action="(kind,payload)=>emit('action',kind,payload)"/>
  <TaskFlowPartsForm ref="partsFields" v-else-if="type==='parts'" :key="ui.form.registrationId || `parts:${d.productId}:${d.splitKey}`" :ui="ui" :task="task" :state="state" :batch-disabled-reason="batchDisabledReason" @action="(kind,payload)=>emit('action',kind,payload)"/>
  <TaskFlowProductionForm ref="productionFields" v-else-if="(type==='production')" :ui="ui" :task="task" :state="state" :batch-disabled-reason="batchDisabledReason" @progress="(part,drawing)=>emit('progress',part,drawing)"/>
  <TaskFlowFinishedPurchaseForm v-else-if="(type==='finished')" :ui="ui"/>
  <template v-else-if="ui.form.registrationId"><dl class="pm-fields-grid"><div><dt>已登记数量</dt><dd>{{ formatDecimal(d.quantity) }} {{row.unit}}</dd></div><div><dt>登记日期</dt><dd>{{d.date}}</dd></div></dl><p class="pm-muted">数量、价格及到货事实通过对应采购或生产记录办理。</p></template>
  <template v-else-if="type==='finished'">
    <div class="pm-toolbar"><ProcurementDisabledHint :disabled="Boolean(ui.finishedDispatchReason)" :reason="ui.finishedDispatchReason"><button class="pm-button" type="button" :disabled="Boolean(ui.finishedDispatchReason)" @click="ui.dispatch()">下推到仓库</button></ProcurementDisabledHint></div>
    <div class="pm-form-grid"><FormField label="成品名称"><input v-validation-field="{ key: ['row','name'].join('.'), value: row.name, identity: row }" :value="row.name" readonly/></FormField><FormField label="采购数量" required><input v-validation-field="{ key: ['quantity'].join('.'), value: d.quantity }" v-model="d.quantity" type="number" min="0.0001" step="0.0001" required/></FormField><FormField label="采购单位" required><PlatformSearchSelect v-validation-field="{ key: ['supplierProfileId'].join('.'), value: d.supplierProfileId }" :model-value="d.supplierProfileId" @update:model-value="ui.supply.select(d,$event)" :options="ui.suppliers" aria-label="采购单位" :menu-z-index="180" required/></FormField><FormField label="采购单价" required><input data-money="true" v-validation-field="{ key: ['unitPrice'].join('.'), value: d.unitPrice }" v-model="d.unitPrice" @input="ui.supply.priceChanged(d)" type="text" inputmode="decimal" min="0" step="0.000001" required/></FormField><FormField label="采购金额"><output>{{money(contractAmount(d.quantity,d.unitPrice))}}</output></FormField><FormField label="要求到货时间" required><input v-validation-field="{ key: ['requiredDate'].join('.'), value: d.requiredDate }" v-model="d.requiredDate" type="date" required/></FormField><FormField label="实际到货时间"><input v-validation-field="{ key: [].join('.'), value: arrival.actualDate||'' }" :value="arrival.actualDate||''" type="date" readonly/></FormField></div>
    <p v-if="ui.supply.error" class="pm-error" role="alert">{{ui.supply.error}} <button type="button" class="pm-link" @click="ui.supply.load()">重试</button></p><p v-else-if="ui.supply.message()" class="pm-muted">{{ui.supply.message()}}</p>
    <p v-if="ui.purchaseHint" class="pm-muted">提示：{{ui.purchaseHint.supplierName}} {{ ui.purchaseHint.priceLabel }} {{money(ui.purchaseHint.unitPrice)}}，可以直接修改。</p>
    <div class="pm-form-grid"><FormField v-for="[label,value] in [['采购总数',Number(arrival.orderedQuantity)||d.quantity],['已累计完成数',arrival.qualifiedQuantity],['本次到货数量',arrival.records.at(-1)?.receivedQuantity??'未回传'],['当前剩余数',Number(arrival.orderedQuantity)?arrival.remainingQuantity:d.quantity]]" :key="label" :label="label"><input v-validation-field="{ key: [].join('.'), value: `${value} ${row.unit}` }" :value="`${value} ${row.unit}`" readonly/></FormField></div>
    <section class="pm-info-section"><h4>到货记录</h4><p v-if="!arrival.records.length" class="pm-muted">暂无到货记录。</p><p v-for="record in arrival.records" :key="record.id">{{record.number}} · {{record.date||'未回传时间'}} · 到货 {{ formatDecimal(record.receivedQuantity) }} {{row.unit}} · 合格入库 {{ formatDecimal(record.qualifiedQuantity) }} {{row.unit}}</p></section>
    <p class="pm-muted">到货与检验由仓库登记，收到全部合格入库回执后可确认采购完毕。</p><button class="pm-button" type="button" @click="ui.contract()">{{ui.refs.some(item=>item.type==='purchase')?'查看采购单':'制作采购单'}}</button>
  </template>
  <TaskFlowProductionMaterials v-else-if="type==='production'" :ui="ui" :row="row" :task="task" :state="state" :writable="writable" @progress="(part,drawing)=>emit('progress',part,drawing)" @action="(kind,payload)=>emit('action',kind,payload)"/>
  <template v-if="type!=='parts' && !((['stock','finished','production'].includes(type))) && !(type==='stock' && !ui.form.registrationId) && ['stock','finished','parts','production'].includes(type)"><FormField v-if="type!=='stock'" :label="type==='production'?'生产负责人':'采购经办人'" required><PlatformSearchSelect v-validation-field="{ key: ['handlerUserId'].join('.'), value: d.handlerUserId }" v-model="d.handlerUserId" :options="ui.people" :menu-z-index="180" :aria-label="type==='production'?'生产负责人':'采购经办人'" required/></FormField><label v-if="ui.form.registrationId" class="pm-field">登记日期<input v-validation-field="{ key: ['date'].join('.'), value: d.date }" v-model="d.date" type="date" required/></label><label v-if="['finished','parts'].includes(type)"><ProcurementDisabledHint :disabled="true" reason="该状态由实际执行及仓储回执自动计算，不能手动修改。"><input type="checkbox" :checked="arrival.arrivedComplete" disabled/></ProcurementDisabledHint>到货完成</label><label v-if="ui.form.registrationId||['finished','parts'].includes(type)"><ProcurementDisabledHint :disabled="['finished','parts'].includes(type)&&!arrival.qualifiedComplete" reason="仓储尚未回传足额合格入库，不能确认采购完成。"><input v-validation-field="{ key: ['completed'].join('.'), value: d.completed }" v-model="d.completed" type="checkbox" :disabled="['finished','parts'].includes(type)&&!arrival.qualifiedComplete"/></ProcurementDisabledHint>{{({stock:'库存调用完毕',finished:'成品采购完毕',parts:'零部件采购完毕',production:'生产完毕'})[type]}}</label><FormField :label="type==='stock'?'库存调用说明':'备注'"><textarea v-validation-field="{ key: ['note'].join('.'), value: d.note }" v-model="d.note" rows="3"/></FormField><label class="pm-field">附件<AttachmentUploadButton><input type="file" aria-label="附件" multiple @change="ui.fileList=[...$event.target.files]"/></AttachmentUploadButton></label><section v-if="ui.records.length" class="pm-info-section"><h4>历史执行登记</h4><ol class="pm-activity"><li v-for="record in ui.records" :key="record.id"><strong>{{record.handlerName}} · {{record.registeredDate}} · {{ formatDecimal(record.quantity) }} {{row.unit}}</strong><p>{{record.note}}</p><TaskFlowFiles :files="record.files"/><button class="pm-link" type="button" @click="ui.edit(record)">编辑执行登记</button></li></ol></section></template>
</template>
