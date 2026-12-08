<script setup>
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';

import { Plus } from '@lucide/vue';

const props = defineProps({
  label: { type: String, required: true },
  rows: { type: Array, required: true },
  canEdit: Boolean,
  
  validationPath: String,
});
const emit = defineEmits(['add', 'move', 'change']);
const enabledSelection = useListRangeSelection(() => props.rows, {
  selected: option => option.enabled,
  eligible: () => props.canEdit,
  apply: changes => {
    for (const { row, checked } of changes) row.enabled = checked;
    emit('change');
  },
  scope: () => props.canEdit,
});
</script>

<template>
  <article class="procurement-settings-card" :class="{ 'settings-dictionary': true, 'settings-dictionary-wide': label === '付款条款' }">
    <div class="procurement-settings-card-title">
      <h3>{{ label }}</h3>
      <button v-if="canEdit" type="button" :class="('procurement-button procurement-button-secondary')" :aria-label="`新增${label}`" @click="emit('add')"><Plus :size="16"/><template >新增{{ label }}</template></button>
    </div>
    <div  class="settings-dictionary-columns" aria-hidden="true"><span>名称</span><span>启用</span><span>排序</span></div>
    <div v-for="(option,index) in rows" :key="option.id" class="procurement-settings-option-row">
      <ProcurementDisabledHint :disabled="!canEdit" reason="当前账号没有修改采购设置的权限，需要应用管理员权限。"><input v-validation-field="{ key: `${validationPath}.${index}.label`, required: true, value: option.label, identity: option }" v-model="option.label" :disabled="!canEdit" :aria-label="`${label}名称`" @input="emit('change')"/></ProcurementDisabledHint>
      <label><ProcurementDisabledHint :disabled="!canEdit" reason="当前账号没有修改采购设置的权限，需要应用管理员权限。"><input v-validation-field="{ key: ['rows',index,'enabled'].join('.'), value: option.enabled, identity: option }" v-bind="enabledSelection.bind(option)" :checked="option.enabled" type="checkbox" :disabled="!canEdit"/></ProcurementDisabledHint>启用</label>
      <ProcurementDisabledHint v-if="canEdit" :disabled="index === 0" reason="该项已是第一项，不能继续上移。"><button type="button" class="procurement-settings-move" :aria-label="`上移${option.label}`" :disabled="index === 0" @click="emit('move',index,-1)">↑</button></ProcurementDisabledHint>
      <ProcurementDisabledHint v-if="canEdit" :disabled="index === rows.length - 1" reason="该项已是最后一项，不能继续下移。"><button type="button" class="procurement-settings-move" :aria-label="`下移${option.label}`" :disabled="index === rows.length - 1" @click="emit('move',index,1)">↓</button></ProcurementDisabledHint>
    </div>
  </article>
</template>
