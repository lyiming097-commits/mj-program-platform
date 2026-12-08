<script setup>
import { computed } from 'vue';
import PlatformTableFilterMenu from '@platform-ui/PlatformTableFilterMenu.vue';
import { expenseBearerLabel } from '@/utils/accountingDepartment';
const props = defineProps({ people: { type: Array, default: () => [] }, editing: Boolean, disabled: Boolean, showErrors: Boolean, fieldKey: { type: String, required: true } });
const model = defineModel({ type: Object, required: true });
const missingBearer = computed(() => props.showErrors && !model.value.bearerIds?.length);
const bearerOptions = computed(() => [...props.people.map(person => ({ ...person, label: expenseBearerLabel({ name: person.label }, person) })), ...(model.value.bearers || [])
  .filter(person => model.value.bearerIds?.includes(person.id) && !props.people.some(row => row.value === person.id))
  .map(person => ({ value: person.id, label: expenseBearerLabel(person), description: '历史人员' }))]);
const bearerNames = computed(() => (model.value.bearerIds || []).map(id => bearerOptions.value.find(row => row.value === id)?.label || '').filter(Boolean).join('、'));
</script>
<template>
  <div class="grid grid-cols-2 gap-4">
    <div class="expense-field col-span-2"><label :for="`${fieldKey}-name`">项目名称 <i>*</i></label><input :id="`${fieldKey}-name`" v-model="model.name" class="expense-input" required maxlength="255" :disabled="disabled" /></div>
    <div class="expense-field"><label :for="`${fieldKey}-bearer`">费用承担人 <i>*</i></label><PlatformTableFilterMenu :input-id="`${fieldKey}-bearer`" v-model="model.bearerIds" :options="bearerOptions" :disabled="disabled" :invalid="missingBearer" :aria-describedby="missingBearer ? `${fieldKey}-bearer-error` : `${fieldKey}-bearer-names`" aria-label="费用承担人" placeholder="选择费用承担人（可多选）" search-placeholder="搜索姓名、人员编号或拼音" mode="search" size="field" multiple searchable required :clearable="false" /><small :id="`${fieldKey}-bearer-names`" class="text-slate-600">{{ bearerNames || '可选择多位员工' }}</small><small v-if="missingBearer" :id="`${fieldKey}-bearer-error`" class="text-rose-600">请选择费用承担人</small></div>
    <div class="expense-field"><label :for="`${fieldKey}-year`">年份 <i>*</i></label><input :id="`${fieldKey}-year`" v-model.number="model.year" class="expense-input" type="number" min="1900" max="9999" required :disabled="disabled" /></div>
    <template v-if="editing">
      <div class="expense-field"><label :for="`${fieldKey}-converter`">转换人员 <i>*</i></label><PlatformTableFilterMenu :input-id="`${fieldKey}-converter`" v-model="model.converterId" :selected-label="people.find(row => row.value === model.converterId)?.label || model.converterName || ''" :options="people" :disabled="disabled" aria-label="转换人员" placeholder="选择转换人员" search-placeholder="搜索姓名、人员编号或拼音" mode="search" size="field" searchable commit-on-select required :clearable="false" /></div>
      <div class="expense-field"><label :for="`${fieldKey}-converted-at`">转换时间 <i>*</i></label><input :id="`${fieldKey}-converted-at`" v-model="model.convertedAtLocal" class="expense-input" type="datetime-local" required :disabled="disabled" /></div>
    </template>
  </div>
</template>
