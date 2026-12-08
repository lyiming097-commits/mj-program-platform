<script setup>
import { formatDecimal as quantity } from '../../domain/stock-quantity.js';
import { sumMoney } from '../../domain/money.js';
import { computed, onScopeDispose, ref, watch } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import FormField from './FormField.vue';
import DataTable from './DataTable.vue';
import { peopleOptions, supplierOptions } from '../../data/server/options.js';
import { money } from '../../domain/constants.js';
import { contractAmount } from '../../domain/contracts.js';
import { supplierSupplyGateway } from '../../data/supplier-supply-gateway.js';

const props = defineProps({ draft: Object, errors: Object, state: Object });
const emit = defineEmits(['supply-checked']);
const outsourcing = computed(() => props.draft.contractKind === 'outsourcing');
const orderName = computed(() => outsourcing.value ? '委外单' : '采购单');
const supplierName = computed(() => outsourcing.value ? '加工商' : '供应商');
const feature = computed(() => outsourcing.value ? 'separateOutsourceDocumentEditing' : 'separatePurchaseDocumentEditing');
const columns = computed(() => [
  { key: 'material', label: '物料 / 编码', width: 240 },
  { key: 'model', label: '规格型号', width: 150 },
  { key: 'quantity', label: '数量', width: 100 },
  { key: 'price', label: outsourcing.value ? '含税加工单价' : '含税单价', width: 140, required: true },
  { key: 'due', label: '计划到货日期', width: 170, required: true },
  { key: 'note', label: '物料备注', width: 220 },
]);
const total = computed(() => sumMoney(props.draft.orderLines.map(row => contractAmount(row.quantity, row.price))));
const fieldError = (index, key) => props.errors[`orderLines.${index}.${key}`];
const supply = ref(null), supplyLoading = ref(false), supplyFailure = ref('');
let request = 0, controller;
const identity = () => JSON.stringify([props.draft.contractKind, props.draft.ledgerId, props.draft.orderLines.map(row => [row.id, row.itemId, row.unit])]);
const missing = computed(() => !supply.value || !props.draft.supplier ? [] : props.draft.orderLines.filter(row =>
  !row.itemId || !supply.value.items?.some(item => item.key === row.id && item.candidates.some(candidate => candidate.supplierProfileId === props.draft.supplier))));
const supplyError = computed(() => missing.value.length ? `所选${supplierName.value}未建立以下物料的有效${outsourcing.value?'加工':'供货'}关系：${missing.value.map(row => `${row.code} ${row.name}`.trim()).join('、')}。请维护${outsourcing.value?'加工':'供货'}关系或选择可提供全部物料的${supplierName.value}。` : '');
async function reloadSupply() {
  const ticket = ++request, key = identity();
  controller?.abort(); controller = new AbortController();
  supply.value = null; supplyFailure.value = '';
  if (!props.state.server) return;
  supplyLoading.value = true;
  try {
    const result = await supplierSupplyGateway.resolve({ledgerId: props.draft.ledgerId, kind: outsourcing.value ? 'outsource' : 'purchase',
      items: props.draft.orderLines.map(row => ({key: row.id, itemId: row.itemId || null, unit: row.unit}))}, {signal: controller.signal});
    if (ticket === request && key === identity()) { supply.value = result; emit('supply-checked'); }
  } catch (cause) {
    if (ticket === request) supplyFailure.value = cause.message || '供货关系读取失败，请重试。';
  } finally { if (ticket === request) supplyLoading.value = false; }
}
async function validateSupply() {
  if (!props.state.server) return;
  await reloadSupply();
  const message = supplyFailure.value || supplyError.value || (!supply.value ? '供货关系尚未完成核验，请重试。' : '');
  if (message) throw Object.assign(new Error(message), {fields: {supplier: message}});
}
watch(identity, reloadSupply, {immediate: true});
onScopeDispose(() => { request++; controller?.abort(); });
defineExpose({validateSupply});
</script>

<template>
  <div class="pm-dialog-body pm-contract-editor-body"><div class="pm-contract-form-pane">
    <p v-if="!state.server?.access?.features?.[feature]" class="pm-inline-info" role="status">{{orderName}}独立编辑需配套后端发布后才能保存。</p>
    <section class="pm-form-section">
      <h3>{{orderName}}信息 · {{ draft.number }}</h3>
      <div class="pm-form-grid">
        <FormField :label="supplierName" required :error="errors.supplier || supplyError" data-field="supplier" v-slot="a"><PlatformSearchSelect v-validation-field="{key:'supplier',value:draft.supplier}" v-model="draft.supplier" :options="supplierOptions(state,true)" :aria-label="`${orderName}${supplierName}`" :menu-z-index="180" :invalid="Boolean(a.invalid)" :aria-describedby="a.describedby" /></FormField>
        <FormField label="采购负责人" required :error="errors.buyer" data-field="buyer" v-slot="a"><PlatformSearchSelect v-validation-field="{key:'buyer',value:draft.buyer}" v-model="draft.buyer" :options="peopleOptions(state,true)" :aria-label="`${orderName}负责人`" :menu-z-index="180" :invalid="Boolean(a.invalid)" :aria-describedby="a.describedby" /></FormField>
      </div>
      <p v-if="supplyLoading" class="pm-muted" role="status">正在核验{{supplierName}}与全部物料的{{outsourcing?'加工':'供货'}}关系…</p>
      <p v-else-if="supplyFailure" class="pm-inline-error" role="alert">{{supplyFailure}} <button type="button" class="pm-button" @click="reloadSupply">重新核验供货关系</button></p>
      <p v-else-if="supplyError || errors.supplier"><button type="button" class="pm-button" @click="reloadSupply">重新核验供货关系</button></p>
      <p v-else-if="supply && draft.supplier" class="pm-muted" role="status">所选{{supplierName}}可{{outsourcing?'加工':'提供'}}全部 {{draft.orderLines.length}} 项物料；保存时将再次核验。</p>
    </section>
    <section class="pm-form-section pm-contract-line-editor">
      <div class="pm-section-heading"><h3>{{outsourcing?'加工物料明细':'采购物料明细'}}</h3><strong>{{ money(total) }}</strong></div>
      <p class="pm-muted">物料、来源和数量按制单结果保留；调整数量或增删物料，请撤销后重新制单。</p>
      <DataTable :columns="columns" :rows="draft.orderLines" :label="`${orderName}明细编辑表`" class="pm-contract-line-table" simple-empty>
        <template #header="{column}">{{ column.label }}<span v-if="column.required" class="pm-required" aria-hidden="true"> *</span></template>
        <template #cell="{row,column}">
          <div v-if="column.key==='material'" class="pm-contract-cell-fields"><strong>{{row.name}}</strong><small class="pm-muted">{{row.code}}</small></div>
          <template v-else-if="column.key==='model'">{{row.model||'未注明'}}</template>
          <span v-else-if="column.key==='quantity'" :title="`${row.quantity} ${row.unit}`">{{quantity(row.quantity)}} {{row.unit}}</span>
          <FormField v-else :label="`${row.name} ${column.label}`" :error="fieldError(draft.orderLines.indexOf(row),column.key)" :data-field="`orderLines.${draft.orderLines.indexOf(row)}.${column.key}`" v-slot="a">
            <input :data-money="column.key==='price'" inputmode="decimal" v-validation-field="{key:`orderLines.${draft.orderLines.indexOf(row)}.${column.key}`,value:row[column.key]}" v-model="row[column.key]" :aria-label="`${row.code} ${column.label}`" :type="column.key==='price'?'text':column.key==='due'?'date':'text'" :step="column.key==='price'?'0.000001':undefined" :min="column.key==='price'?'0':undefined" :aria-invalid="a.invalid" :aria-describedby="a.describedby" />
          </FormField>
        </template>
      </DataTable>
    </section>
    <section class="pm-form-section"><FormField :label="`${orderName}备注`" :error="errors.note"><textarea v-model="draft.note" rows="3" :aria-label="`${orderName}备注`" /></FormField></section>
    <p class="pm-inline-info">保存{{orderName}}后，已有合同版本将失效，需要重新制作并审批；历史合同版本仍保留。</p>
  </div></div>
</template>
