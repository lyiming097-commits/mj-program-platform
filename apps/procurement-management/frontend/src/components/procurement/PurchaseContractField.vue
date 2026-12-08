<script setup>
import { computed, inject } from 'vue';
import { supplierRecommendationKey } from '../../composables/usePurchaseSupplierRecommendation.js';

import { PlatformSearchSelect } from '@platform-ui';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import FormField from './FormField.vue';
import { contractAmount, uppercaseMoney } from '../../domain/contracts.js';
import { supplierOptions } from '../../data/server/options.js';

const props = defineProps({ draft: Object, state: Object, errors: Object, field: Array, placeholder: String, valueTitle: String, readonly: Boolean });

const recommendation = inject(supplierRecommendationKey, null);
function selectSupplier(value) { if ((recommendation)) recommendation.select(value); else props.draft.supplier=value; }
function input() { if ((key.value === 'price')) recommendation?.priceChanged(); }
const key = computed(() => props.field[0]);
const outsourcing = computed(() => props.draft.contractKind === 'outsourcing');
const readonly = computed(() => Boolean(props.readonly || props.state.server && (
  props.draft.itemId && ['code', 'name', 'model', 'unit'].includes(key.value)
  || props.draft.server?.documentOrigin==='pre_purchase' && ['quantity','contractNumber'].includes(key.value)
  || ['number', 'contractNumber', 'buyerCompany', 'buyerBank', 'buyerAccount', 'buyerTax', 'supplierBank', 'supplierAccount', 'supplierTax'].includes(key.value)
) || outsourcing.value && ['code', 'unit', 'quantity'].includes(key.value)));
const readonlyReason = computed(() => {
  if (props.readonly) return '当前合同或物料只读，不能在此修改。';
  if (outsourcing.value && ['code', 'unit', 'quantity'].includes(key.value)) return '委外采购的编码、单位和数量来自关联生产任务，请在关联任务中维护。';
  if (key.value === 'number') return '采购单号由系统自动生成，不能手动修改。';
  if (key.value === 'contractNumber') return '首次制作合同时自动编号，后续修订保留同一合同号。';
  if (props.draft.server?.documentOrigin==='pre_purchase' && key.value==='quantity') return '数量按预采购制单来源冻结，请撤销未执行采购单后重新制单。';
  if (['code', 'name', 'model', 'unit'].includes(key.value)) return '物料基础信息沿用已关联的采购物料档案，不能在采购合同中直接修改。';
  return '该字段由所选账套或供应商档案自动带入，请在对应档案中维护。';
});
</script>

<template>
  <FormField :label="field[1]" :required="field[2]" :error="errors[key]" :wide="field[3] === 'textarea'" :data-field="key" v-slot="a">
    <span v-if="readonly && ['supplier','buyerCompany'].includes(key)">{{key==='supplier'?(draft.displaySupplier||supplierOptions(state,true).find(row=>row.value===draft.supplier)?.label||'未注明'):(draft[key]||'未注明')}}</span>
    <ProcurementDisabledHint v-else-if="key === 'supplier' && (!outsourcing || state.server)" :disabled="readonly" :reason="readonlyReason"><PlatformSearchSelect v-validation-field="{ key: 'supplier', value: draft.supplier }" :model-value="draft.supplier" @update:model-value="selectSupplier" :options="(recommendation?.options.value) || supplierOptions(state, true)" :free-value="!state.server" :disabled="readonly" aria-label="选择供应商" :menu-z-index="180" :invalid="Boolean(a.invalid)" :aria-describedby="a.describedby" /></ProcurementDisabledHint>
    <input v-validation-field="{ key: [].join('.'), value: key === 'amount' ? contractAmount(draft.quantity, draft.price) : uppercaseMoney(contractAmount(draft.quantity, draft.price)) }" v-else-if="field[3] === 'computed'" :value="key === 'amount' ? contractAmount(draft.quantity, draft.price) : uppercaseMoney(contractAmount(draft.quantity, draft.price))" readonly />
    <ProcurementDisabledHint v-else-if="field[3] === 'textarea'" :disabled="readonly" :reason="readonlyReason"><textarea v-validation-field="{ key: key, value: draft[key] }" v-model="draft[key]" :readonly="readonly" rows="3" :aria-invalid="a.invalid" :aria-describedby="a.describedby" /></ProcurementDisabledHint>
    <ProcurementDisabledHint v-else :disabled="readonly" :reason="readonlyReason"><input inputmode="decimal" :data-money="key==='price'" v-validation-field="{ key: key, value: draft[key] }" v-model="draft[key]" @input="input" :readonly="readonly" :placeholder="placeholder" :title="valueTitle" :type="key==='price'?'text':(field[3] || 'text')" :step="field[3] === 'number' ? (key === 'price' ? '0.000001' : '0.0001') : undefined" :min="field[3] === 'number' ? '0' : undefined" :aria-invalid="a.invalid" :aria-describedby="a.describedby" :tabindex="readonly ? -1 : undefined" /></ProcurementDisabledHint>
  </FormField>
</template>
