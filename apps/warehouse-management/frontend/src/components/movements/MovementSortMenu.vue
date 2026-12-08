<script setup>
import { computed } from 'vue';
import PlatformSelect from '@platform-ui/PlatformSelect.vue';
import MovementToolbarPopover from './MovementToolbarPopover.vue';
const props = defineProps({ modelValue: { type: String, required: true }, fields: { type: Array, required: true } });
const emit = defineEmits(['update:modelValue']);
const field = computed(() => props.modelValue.slice(0, props.modelValue.lastIndexOf('-')));
const ascending = computed(() => props.modelValue.endsWith('asc'));
const label = computed(() => `${props.fields.find(item => item.key === field.value)?.label || '登记日期'} ${ascending.value ? '↑' : '↓'}`);
</script>

<template>
  <MovementToolbarPopover label="排序设置">
    <template #trigger>{{ label }}</template>
    <label class="wm-movement-menu-section">排序字段
      <PlatformSelect :model-value="field" size="filter" aria-label="排序字段" :menu-z-index="90"
        :options="fields.map(item => ({ value: item.key, label: item.label }))"
        @update:model-value="emit('update:modelValue', $event + '-' + (ascending ? 'asc' : 'desc'))" />
    </label>
    <div class="wm-movement-menu-section">
      <button type="button" class="wm-secondary-button" aria-label="切换排序方向"
        @click="emit('update:modelValue', field + '-' + (ascending ? 'desc' : 'asc'))">{{ ascending ? '升序 ↑' : '降序 ↓' }}</button>
      <button type="button" class="wm-link-button" @click="emit('update:modelValue', 'date-desc')">恢复默认排序</button>
    </div>
  </MovementToolbarPopover>
</template>
