<script setup>
import { computed } from 'vue'

const props = defineProps({
  modelValue: { type: [Number, String], default: null },
  templates: { type: Array, default: () => [] },
  businessType: { type: String, default: '' },
  loading: Boolean,
  disabled: Boolean,
  showBusinessType: { type: Boolean, default: true },
})
const emit = defineEmits(['update:modelValue', 'change'])
const groups = computed(() => [
  { scope: 'company', label: '公司模板' },
  { scope: 'personal', label: '我的模板' },
].map(group => ({
  ...group,
  items: props.templates.filter(item => item.scope === group.scope
    && (!props.businessType || item.business_type === props.businessType)),
})).filter(group => group.items.length))
</script>

<template>
  <el-select
    :model-value="modelValue"
    filterable
    clearable
    :loading="loading"
    :disabled="disabled"
    class="solution-template-select"
    placeholder="选择公司模板或我的模板"
    no-data-text="当前业务类型暂无可用模板"
    @update:model-value="emit('update:modelValue', $event)"
    @change="emit('change', $event)"
  >
    <el-option-group v-for="group in groups" :key="group.scope" :label="group.label">
      <el-option v-for="template in group.items" :key="template.id" :label="template.name" :value="template.id">
        <div class="solution-template-option">
          <span>{{ template.name }}</span>
          <small><template v-if="showBusinessType">{{ template.business_type_label }} · </template>{{ template.item_count }} 种产品</small>
        </div>
      </el-option>
    </el-option-group>
  </el-select>
</template>

<style scoped>
.solution-template-select { width: 100%; }
.solution-template-option { display: flex; min-width: 0; align-items: center; justify-content: space-between; gap: 12px; }
.solution-template-option span { overflow: hidden; color: #0f172a; font-weight: 650; text-overflow: ellipsis; white-space: nowrap; }
.solution-template-option small { flex: 0 0 auto; color: #64748b; font-size: 11px; }
</style>
