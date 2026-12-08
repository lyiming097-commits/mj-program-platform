<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { PlatformSearchSelect } from '@platform-ui'
import { matchesDirectorySearchKeyword } from '@platform-ui/directory-search.js'
import { listDepartmentDirectory } from './api'
import { departmentLabel, isDepartmentValue } from './department-value'
import type { DepartmentOption, DepartmentValue, FormValue } from './types'

const props = withDefaults(defineProps<{
  modelValue?: FormValue; label?: string; inputId?: string; placeholder?: string;
  required?: boolean; disabled?: boolean; invalid?: boolean; showLabel?: boolean;
}>(), { label: '部门', placeholder: '请选择或搜索部门' })
const emit = defineEmits<{ 'update:modelValue': [DepartmentValue | string] }>()
const desktop = ref(window.innerWidth > 960)
const rows = ref<DepartmentOption[]>()
let pending: Promise<DepartmentOption[]> | undefined
const selected = computed(() => isDepartmentValue(props.modelValue) ? props.modelValue.deptId : props.modelValue ? `legacy:${props.modelValue}` : '')
const labelText = computed(() => departmentLabel(props.modelValue))

async function options({ q }: { q: string }) {
  // Keep a complete, revision-consistent snapshot only for this mounted field.
  if (!rows.value) {
    pending ||= listDepartmentDirectory().then(result => result.items).finally(() => { pending = undefined })
    rows.value = await pending
  }
  return { items: rows.value.filter(row => matchesDirectorySearchKeyword(q, {
    names: row.name, ids: row.deptId, pinyin: row.pinyin, pinyinInitials: row.pinyinInitials,
  })).map(row => ({ value: row.deptId, label: row.name,
    description: [row.departmentPathText, `部门编号：${row.deptId}`].filter(Boolean).join(' · '),
  })), hasMore: false }
}
function choose(id: string) {
  if (!id) { emit('update:modelValue', ''); return }
  const row = rows.value?.find(item => item.deptId === id)
  if (row) emit('update:modelValue', { deptId: row.deptId, name: row.name, departmentPathText: row.departmentPathText })
}
function resize() { desktop.value = window.innerWidth > 960 }
onMounted(() => window.addEventListener('resize', resize))
onBeforeUnmount(() => window.removeEventListener('resize', resize))
</script>

<template>
  <div v-if="desktop" class="department-picker">
    <label v-if="showLabel" class="setting-label" :for="inputId">{{ label }}</label>
    <PlatformSearchSelect :model-value="selected" :selected-label="labelText" :fetch-options="options"
      :aria-label="label" :input-id="inputId" :placeholder="placeholder" search-placeholder="搜索部门名称、拼音或编号"
      empty-text="没有匹配的部门" loading-text="正在加载部门…" :required="required" :disabled="disabled"
      :invalid="invalid" :clear-button-label="`清除${label}`" size="field" @update:model-value="choose" />
  </div>
  <slot v-else :value="labelText" :update="(value: string) => emit('update:modelValue', value)">
    <input :id="inputId" class="setting-input" :value="labelText" :placeholder="placeholder" :readonly="disabled"
      :aria-label="label" :aria-required="required" :aria-invalid="invalid"
      @input="emit('update:modelValue', ($event.target as HTMLInputElement).value)" />
  </slot>
</template>

<style scoped>
.department-picker { min-width: 0; width: 100%; }
</style>
