<script setup>
import { computed, ref } from 'vue'
import { PlatformTableFilterMenu } from '@platform-ui'

const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  options: { type: Array, default: () => [] },
  disabled: Boolean,
})
const emit = defineEmits(['update:modelValue', 'change'])
const picker = ref(null)
const values = computed(() => [...new Set(props.options.map(option => String(option.value)))])
function apply(selection) {
  if (props.disabled || (selection.length === props.modelValue.length && selection.every(value => props.modelValue.includes(value)))) return
  emit('update:modelValue', selection)
  emit('change', selection)
}
function invert() {
  const selected = new Set(props.modelValue)
  apply(values.value.filter(value => !selected.has(value)))
}
</script>

<template>
  <PlatformTableFilterMenu ref="picker" :model-value="modelValue" :options="options" :disabled="disabled"
    multiple commit-on-select aria-label="筛选阶段" placeholder="全部阶段" menu-width-class="mall-stage-filter-menu"
    @keydown.alt.a.prevent="apply([...values])" @keydown.alt.i.prevent="invert"
    @update:model-value="emit('update:modelValue', $event)" @change="emit('change', $event)" />
  <Teleport v-if="picker?.open && picker?.menuRef" :to="picker.menuRef">
    <div class="stage-filter-shortcuts" role="group" aria-label="阶段批量选择" data-picker-actions>
      <button type="button" :disabled="disabled || !values.length" aria-keyshortcuts="Alt+A" title="全选（Alt+A）" @click="apply([...values])">全选</button>
      <button type="button" :disabled="disabled || !values.length" aria-keyshortcuts="Alt+I" title="反选（Alt+I）" @click="invert">反选</button>
      <span aria-live="polite">已选 {{ modelValue.length }} / {{ values.length }}</span>
    </div>
  </Teleport>
</template>

<style scoped>
:global(.mall-stage-filter-menu) { display: flex; flex-direction: column; }
:global(.mall-stage-filter-menu > [role="listbox"]) { flex-shrink: 0; }
.stage-filter-shortcuts { order: -1; position: sticky; top: -5px; z-index: 1; display: flex; align-items: center; gap: 8px; flex-shrink: 0; margin: -5px -5px 4px; padding: 8px; border-bottom: 1px solid #e2e8f0; background: #fff; }
.stage-filter-shortcuts button { border: 0; border-radius: 6px; padding: 5px 9px; background: #eff6ff; color: #1d4ed8; font: inherit; cursor: pointer; }
.stage-filter-shortcuts button:hover { background: #dbeafe; }
.stage-filter-shortcuts button:focus-visible { outline: 2px solid #60a5fa; outline-offset: 2px; }
.stage-filter-shortcuts button:disabled { opacity: .5; cursor: not-allowed; }
.stage-filter-shortcuts span { margin-left: auto; color: #64748b; font-size: 12px; white-space: nowrap; }
</style>
