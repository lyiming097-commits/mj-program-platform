<script setup>
import { PresalesSelect } from '@/presalesSelects';
import { PROJECT_IMPORTANCE_LEVELS, PROJECT_AMOUNT_LEVELS } from '@/presalesProjectInfo';

defineProps({values: {type: Object, required: true}, disabled: Boolean, supported: Boolean, menuZIndex: Number});
defineEmits(['change']);
const fields = [
  {key: 'projectImportanceLevel', label: '重要等级', options: PROJECT_IMPORTANCE_LEVELS},
  {key: 'projectAmountLevel', label: '金额等级', options: PROJECT_AMOUNT_LEVELS},
];
</script>

<template>
  <div class="as-project-level-fields" role="group" aria-label="项目等级">
    <div v-for="field in fields" :key="field.key" class="as-field">
      <span>{{ field.label }}</span>
      <PresalesSelect :model-value="values[field.key]" :options="[{value:'',label:'未填写'},...field.options]" :aria-label="field.label" :aria-describedby="`as-${field.key}-help`" :disabled="disabled || !supported" :menu-z-index="menuZIndex" size="form" @update:model-value="$emit('change',field.key,$event)" />
      <small :id="`as-${field.key}-help`">{{ !supported ? '未接入' : field.options.find(option=>option.value===values[field.key])?.description || (field.key==='projectAmountLevel' ? '小：不足50万；中：50万至不足150万；大：150万及以上' : '按项目情况手动选择，可留空') }}</small>
    </div>
  </div>
</template>

<style scoped>
.as-project-level-fields { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); align-items:start; gap:8px; min-width:0; }
.as-project-level-fields .as-field { min-width:0; }
.as-project-level-fields .as-field > span { display:block; font-size:12px; font-weight:400; color:var(--as-muted); margin:0 0 8px; }
.as-project-level-fields small { display:block; margin-top:6px; color:var(--as-muted); font-size:12px; line-height:1.5; overflow-wrap:anywhere; }
</style>
