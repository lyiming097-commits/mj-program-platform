<script setup>
import { useListValueRangeSelection } from '../../composables/useListRangeSelection.js';
import { computed } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import { CalendarDays, FileText, Hash, UserRound, Users } from '@lucide/vue';
import ProductionTaskSheetLines from './ProductionTaskSheetLines.vue';
const props = defineProps({draft:Object,context:Object,people:Array});
const peopleOptions = computed(() => props.people.map(row => ({value:row.userId,label:row.name,
  searchText:[row.userId,row.pinyin,row.pinyinInitials].filter(Boolean).join(' ')})));
const purposeOptions = ['发货生产','常规备库','销售预订单'];
const purposeSelection = useListValueRangeSelection(() => purposeOptions, {
  key: value => value,
  values: () => props.draft.purposes,
  setValues: values => { props.draft.purposes = values; },
  scope: () => props.draft,
});
</script>
<template>
  <section class="pm-info-section ws-document-information" aria-label="任务信息">
    <div class="ws-document-section-heading"><h3>任务信息</h3></div>
    <div class="pm-form-grid ws-document-information-grid">
      <label class="pm-field ws-document-order"><span><Hash class="ws-document-field-icon" :size="14" aria-hidden="true"/>订单编号</span><input v-validation-field="{ key: 'orderNumber', value: draft.orderNumber }" v-model="draft.orderNumber" maxlength="100" required/></label>
      <label class="pm-field ws-document-contract"><span><FileText class="ws-document-field-icon" :size="14" aria-hidden="true"/>合同名称</span><input v-validation-field="{ key: 'contractName', value: draft.contractName }" v-model="draft.contractName" maxlength="255" required/></label>
      <label class="pm-field ws-document-date"><span><CalendarDays class="ws-document-field-icon" :size="14" aria-hidden="true"/>制单日期</span><input v-validation-field="{ key: 'documentDate', value: draft.documentDate }" v-model="draft.documentDate" type="date" required/></label>
      <label class="pm-field ws-document-leader"><span><Users class="ws-document-field-icon" :size="14" aria-hidden="true"/>车间组长</span><PlatformSearchSelect v-validation-field="{ key: 'leaderUserId', value: draft.leaderUserId }" v-model="draft.leaderUserId" :options="peopleOptions" aria-label="生产任务单车间组长" required/></label>
      <label class="pm-field ws-document-compiler"><span><UserRound class="ws-document-field-icon" :size="14" aria-hidden="true"/>任务单编制</span><PlatformSearchSelect v-validation-field="{ key: 'compilerUserId', value: draft.compilerUserId }" v-model="draft.compilerUserId" :options="peopleOptions" aria-label="生产任务单编制人" required/></label>
    </div>
    <div class="ws-document-choices">
      <fieldset v-validation-field="{ key: 'taskType', value: draft.taskType, required: true, label: '任务类型' }" class="ws-choice-set"><legend>任务类型<span class="pm-required" aria-hidden="true"> *</span></legend><div><label v-for="(label,value) in {standard:'标准',custom:'定制',sample:'样品'}" :key="value" class="ws-choice"><input v-model="draft.taskType" type="radio" :value="value"/>{{label}}</label></div></fieldset>
      <fieldset v-validation-field="{ key: 'purposes', value: draft.purposes, required: true, label: '生产用途' }" class="ws-choice-set"><legend>生产用途</legend><div><label v-for="label in purposeOptions" :key="label" class="ws-choice"><input v-bind="purposeSelection.bind(label)" :checked="draft.purposes.includes(label)" type="checkbox"/>{{label}}</label></div></fieldset>
    </div>
  </section>
  <ProductionTaskSheetLines :draft="draft" :context="context"/>
  <section class="pm-info-section ws-document-note">
    <div class="ws-document-section-heading"><h3>其他说明</h3></div>
    <label class="pm-field"><span class="pm-sr-only">其他说明</span><textarea v-validation-field="{ key: 'notes', value: draft.notes }" v-model="draft.notes" aria-label="其他说明" rows="2" maxlength="10000"/></label>
  </section>
</template>
