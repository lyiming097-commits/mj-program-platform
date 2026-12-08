<script setup>
import { computed } from 'vue'
import { Check, Layers } from '@lucide/vue'

const props = defineProps({
  modelValue: { type: [String, Number], default: '' },
  options: { type: Array, default: () => [] },
  ariaLabel: { type: String, required: true },
  version: Boolean,
})
const emit = defineEmits(['update:modelValue'])
const selectedLabel = computed(() => props.options.find(option => option.value === props.modelValue)?.label || '')
</script>

<template>
  <el-select
    class="template-variant-select"
    :class="{ 'is-version': version }"
    :model-value="modelValue"
    :aria-label="ariaLabel"
    :title="selectedLabel"
    :fit-input-width="false"
    :empty-values="[null, undefined]"
    :show-arrow="false"
    :persistent="false"
    popper-class="template-variant-select-menu"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template v-if="version" #prefix><Layers :size="14" aria-hidden="true" /></template>
    <el-option v-for="option in options" :key="option.value" :value="option.value" :label="option.label">
      <span class="template-variant-option-label">{{ option.label }}</span>
      <Check v-if="option.value === modelValue" :size="15" class="template-variant-option-check" aria-hidden="true" />
    </el-option>
  </el-select>
</template>

<style scoped>
.template-variant-select {
  --variant-control-height: 34px;
  --variant-control-radius: 8px;
  --variant-control-font-size: 13px;
  --el-color-primary: var(--mj-primary, #2563eb);
  --el-border-color: var(--mj-border, #dbe3ef);
  --el-border-color-hover: #93c5fd;
  --el-input-text-color: var(--mj-text, #334155);
  --el-select-input-color: var(--mj-text-secondary, #64748b);
  width: 100%;
  min-width: 0;
  max-width: 100%;
}
.template-variant-select.is-version { width: 240px; }
.template-variant-select :deep(.el-select__wrapper) {
  min-height: var(--variant-control-height);
  border-radius: var(--variant-control-radius);
  padding: 7px 10px;
  font-size: var(--variant-control-font-size);
  line-height: 1.6;
  background: var(--mj-surface, #fff);
}
.template-variant-select :deep(.el-select__wrapper.is-focused) {
  background: var(--mj-primary-soft, #eff6ff);
  box-shadow: 0 0 0 1px var(--el-color-primary) inset;
}
.template-variant-select :deep(.el-select__selection) { min-height: 20px; }
.template-variant-select :deep(.el-select__input-wrapper.is-hidden) {
  inset: 0;
  z-index: auto;
}
.template-variant-select :deep(.el-select__input) { height: 100%; cursor: pointer; }
.template-variant-select :deep(.el-select__placeholder) {
  position: static;
  transform: none;
  z-index: auto;
  pointer-events: none;
  white-space: normal;
  overflow-wrap: anywhere;
  font-weight: 500;
}
.template-variant-select :deep(.el-select__caret),
.template-variant-select :deep(.el-select__prefix) { color: var(--mj-text-secondary, #64748b); }
</style>

<style>
.template-variant-select-menu.el-popper {
  --variant-menu-padding: 5px;
  --variant-option-height: 34px;
  min-width: 220px;
  max-width: min(460px, calc(100vw - 32px));
  border: 1px solid var(--mj-border, #e2e8f0);
  border-radius: 10px;
  background: var(--mj-surface, #fff);
  box-shadow: 0 8px 24px rgb(15 23 42 / 12%);
  overflow: hidden;
}
.template-variant-select-menu .el-select-dropdown__list { padding: var(--variant-menu-padding); }
.template-variant-select-menu .el-select-dropdown__item {
  display: flex;
  align-items: center;
  gap: 12px;
  height: auto;
  min-height: var(--variant-option-height);
  padding: 7px 10px;
  border-radius: 6px;
  color: var(--mj-text, #334155);
  font-size: 13px;
  font-weight: 400;
  line-height: 1.6;
  white-space: normal;
}
.template-variant-select-menu .el-select-dropdown__item.is-hovering { background: var(--mj-surface-soft, #f8fafc); }
.template-variant-select-menu .el-select-dropdown__item.is-selected {
  background: var(--mj-primary-soft, #eff6ff);
  color: var(--mj-primary, #2563eb);
  font-weight: 500;
}
.template-variant-select-menu .template-variant-option-label { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.template-variant-select-menu .template-variant-option-check { flex: 0 0 auto; }
</style>
