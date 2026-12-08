<script setup>
import { computed, useId } from 'vue';
import { PlatformDateField } from '@platform-ui';
import { CalendarDays, Check, Layers3 } from '@lucide/vue';
import { normalizeProjectInfo } from './order-project-info.js';

const props = defineProps({
  showProjectInfo: { type: Boolean, default: true },
  optionalFields: { type: Boolean, default: false },
  modelValue: { type: Object, default: () => ({}) }, editing: Boolean, disabled: Boolean,
  fieldErrors: { type: [Object, Array], default: () => new Set() },
});
const emit = defineEmits(['update:modelValue']);
const id = useId();
const info = computed(() => normalizeProjectInfo(props.modelValue));
const fieldIcons = {
  orderType: Layers3,
  projectTime: CalendarDays,
};
const error = key => props.fieldErrors instanceof Set ? props.fieldErrors.has(`projectInfo.${key}`) : Array.isArray(props.fieldErrors) ? props.fieldErrors.includes(`projectInfo.${key}`) : Boolean(props.fieldErrors[`projectInfo.${key}`]);
function update(key, value) {
  if (!props.editing || props.disabled) return;
  emit('update:modelValue', { ...info.value, [key]: value });
}
</script>

<template>
  <fieldset class="order-project-fields" :disabled="disabled">
    <legend>基础资料</legend>
    <div class="people-grid"><slot name="people" /></div>
    <div v-if="showProjectInfo" class="project-grid">
      <div data-field="projectInfo.orderType">
        <p class="field-label"><component :is="fieldIcons.orderType" class="field-icon" aria-hidden="true" />订单类型 <span v-if="!optionalFields">*</span></p>
        <div v-if="editing" role="radiogroup" aria-label="订单类型" :aria-required="!optionalFields || undefined" :aria-invalid="error('orderType')" class="project-choices">
          <label v-for="value in ['产品销售', '项目销售']" :key="value" class="project-choice">
            <input type="radio" :name="`${id}-type`" :checked="info.orderType === value" :value="value" @change="update('orderType', value)" />
            <span><i><Check :size="11" /></i>{{ value }}</span>
          </label>
        </div><p v-else>{{ info.orderType || '-' }}</p>
      </div>
      <div data-field="projectInfo.projectTime"><p class="field-label"><component :is="fieldIcons.projectTime" class="field-icon" aria-hidden="true" />项目时间 <span v-if="!optionalFields">*</span></p>
        <PlatformDateField v-if="editing" :id="`${id}-month`" name="projectTime" type="month" :model-value="info.projectTime" :disabled="disabled" :invalid="error('projectTime')" aria-label="项目时间" placeholder="选择项目年月" @update:model-value="update('projectTime', $event)" />
        <p v-else>{{ info.projectTime || '-' }}</p>
      </div>
    </div>
  </fieldset>
</template>

<style scoped>
.order-project-fields { margin: 0; padding: 0; border: 0; min-width: 0; }
legend { font-size: 13px; font-weight: 600; margin-bottom: 8px; color: #0f172a; }
.project-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px 18px; margin-top: 12px; }
.project-grid > * { min-width: 0; }
.people-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; }
.field-label { display: flex; min-height: 16px; align-items: center; gap: 4px; margin: 0 0 3px; font-size: 12px; color: #64748b; }
.field-icon { width: 13px; height: 13px; flex: none; color: #64748b; stroke-width: 1.8; }
.field-label > span { color: #ef4444; }
input[aria-invalid='true'], [role='radiogroup'][aria-invalid='true'] { outline: 2px solid #fecaca; border-radius: 6px; }
.project-grid p:not(.field-label) { font-size: 14px; margin: 0; color: #1e293b; }
.project-choices { display: flex; gap: 5px; min-height: 30px; align-items: center; }
.project-choice { position: relative; }
.project-choice input { position: absolute; opacity: 0; inset: 0; width: 100%; height: 100%; margin: 0; cursor: pointer; }
.project-choice > span { display: flex; align-items: center; gap: 5px; height: 26px; padding: 0 9px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 12px; color: #64748b; }
.project-choice i { display: flex; align-items: center; justify-content: center; width: 14px; height: 14px; border: 1px solid #cbd5e1; border-radius: 3px; }
.project-choice i svg { visibility: hidden; }
.project-choice input:checked + span { color: #2563eb; border-color: #3b82f6; background: #eff6ff; }
.project-choice input:checked + span i { background: #2563eb; border-color: #2563eb; color: white; }
.project-choice input:checked + span i svg { visibility: visible; }
.project-choice input:focus-visible + span { outline: 2px solid #93c5fd; outline-offset: 2px; }
.project-choice input:disabled + span { opacity: .55; }
</style>
