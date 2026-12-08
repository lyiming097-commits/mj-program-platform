<script setup>
import FormField from './FormField.vue';
import { today } from '../../domain/constants.js';
import { RETURN_TRANSPORT_MODES, FREIGHT_PAYERS } from '../../domain/return-logistics.js';
defineProps({draft:Object, errors:Object});
const fields = [
  ['carrier','物流公司','text',100], ['tracking','物流单号','text',100],
  ['shippedAt','寄出 / 交接日期','date'], ['receiver','收货人','text',80], ['phone','联系电话','tel',40],
  ['returnAddress','退货收货地址','textarea',500], ['freight','运费（元）','number'],
  ['logisticsNote','物流备注','textarea',1000],
];
</script>
<template>
  <div class="pm-form-grid">
    <FormField label="退货方式" :error="errors.transportMode" v-slot="a"><select v-validation-field="{ key: 'transportMode', value: draft.transportMode }" v-model="draft.transportMode" :aria-invalid="a.invalid" :aria-describedby="a.describedby"><option v-for="mode in RETURN_TRANSPORT_MODES" :key="mode">{{mode}}</option></select></FormField>
    <FormField v-for="[key,label,type,max] in fields" :key="key" :label="label" :error="errors[key]" :wide="type==='textarea'" v-slot="a">
      <textarea v-validation-field="{ key: key, value: draft[key] }" v-if="type==='textarea'" v-model="draft[key]" rows="2" :maxlength="max" :aria-invalid="a.invalid" :aria-describedby="a.describedby"/>
      <input v-validation-field="{ key: key, value: draft[key] }" v-else v-model="draft[key]" :type="type" :maxlength="max" :max="type==='date'?today():undefined" :min="type==='number'?0:undefined" :step="type==='number'?'0.01':undefined" :aria-invalid="a.invalid" :aria-describedby="a.describedby"/>
    </FormField>
    <FormField label="运费承担" :error="errors.freightPayer" v-slot="a"><select v-validation-field="{ key: 'freightPayer', value: draft.freightPayer }" v-model="draft.freightPayer" :aria-invalid="a.invalid" :aria-describedby="a.describedby"><option v-for="payer in FREIGHT_PAYERS" :key="payer">{{payer}}</option></select></FormField>
  </div>
</template>
