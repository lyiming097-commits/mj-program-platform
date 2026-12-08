<script setup>
import { computed } from 'vue'
import { LayoutTemplate, Pencil } from '@lucide/vue'
import TemplateVariantSelect from './TemplateVariantSelect.vue'
import { templateEquipmentChoices, templateForEquipmentChoice } from '../../utils/templateVariants'

const props = defineProps({ template: { type: Object, required: true }, variants: { type: Array, default: () => [] }, showBudget: Boolean })
const emit = defineEmits(['edit', 'keep-open', 'leave', 'select-variant'])
const scenarios = computed(() => String(props.template.usage_scenarios || '').split(/\r?\n/).map(line => line.trim()).filter(Boolean))
const equipment = computed(() => String(props.template.main_equipment || '').split(/\r?\n/).map(line => line.trim()).filter(Boolean))
const equipmentRows = computed(() => Math.ceil(equipment.value.length / 2))
const variantEquipment = computed(() => props.variants.length > 1 ? templateEquipmentChoices(props.variants) : [])
const versionOptions = computed(() => props.variants.map(variant => ({ value: variant.id, label: variant.name })))
const budgetFormatter = new Intl.NumberFormat('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const budgetLabel = computed(() => {
  const value = props.template.total_budget_price
  return value != null && value !== '' && Number.isFinite(Number(value)) ? `¥${budgetFormatter.format(Number(value))}` : '—'
})
function selectEquipment(row, value) {
  const id = templateForEquipmentChoice(row, value, props.template.id)
  if (id) emit('select-variant', id)
}
</script>

<template>
  <article class="preview-card" aria-label="模板简介" @mouseenter="emit('keep-open')" @mouseleave="emit('leave')" @focusin="emit('keep-open')" @focusout="emit('leave')">
    <header class="preview-header">
      <div class="preview-identity">
        <span class="preview-symbol" aria-hidden="true"><LayoutTemplate :size="20" :stroke-width="1.7" /></span>
        <div class="preview-title">
          <div class="preview-title-line">
            <h2>{{ variants.length > 1 ? template.variant_group_name || template.name : template.name }}</h2>
            <span v-if="showBudget" class="preview-budget" aria-label="总预算价"><span>总预算价</span><strong>{{ budgetLabel }}</strong></span>
          </div>
          <p v-if="template.category_name || template.business_type_label" class="preview-meta">
            <span v-if="template.category_name">{{ template.category_name }}</span>
            <span v-if="template.business_type_label">{{ template.business_type_label }}</span>
          </p>
        </div>
      </div>
      <button v-if="template.can_edit" type="button" class="preview-edit" @click="emit('edit', template)">
        <Pencil :size="14" />编辑简介
      </button>
    </header>
    <div v-if="variants.length > 1" class="preview-versions">
      <div class="version-picker"><span>当前版本</span><TemplateVariantSelect version :model-value="template.id" :options="versionOptions" aria-label="切换模板版本" @update:model-value="emit('select-variant', Number($event))" /></div>
      <span>切换差异设备时，会同步切换整套模板</span>
    </div>
    <div class="preview-columns" :class="{ 'has-variants': variants.length > 1 }">
      <section class="scenario-section">
        <h3>适用场景</h3>
        <ul v-if="scenarios.length" class="scenario-list">
          <li v-for="(line, index) in scenarios" :key="index">{{ line }}</li>
        </ul>
        <p v-else class="preview-empty">尚未填写适用场景</p>
      </section>
      <section class="equipment-section" aria-label="主要设备">
        <ol v-if="variants.length > 1 && variantEquipment.length" class="equipment-list" :style="{ '--equipment-rows': Math.ceil(variantEquipment.length / 2) }">
          <li v-for="(row, index) in variantEquipment" :key="row.key">
            <span aria-hidden="true">{{ String(index + 1).padStart(2, '0') }}</span>
            <TemplateVariantSelect v-if="row.options.length > 1" class="equipment-choice" :model-value="row.values[template.id]" :options="row.options.map(option => ({ value: option.text, label: option.label }))" :aria-label="`切换第${index + 1}项设备`" @update:model-value="selectEquipment(row, $event)" />
            <strong v-else>{{ row.values[template.id] }}</strong>
          </li>
        </ol>
        <ol v-else-if="equipment.length" class="equipment-list" :style="{ '--equipment-rows': equipmentRows }">
          <li v-for="(line, index) in equipment" :key="index">
            <span aria-hidden="true">{{ String(index + 1).padStart(2, '0') }}</span><strong>{{ line }}</strong>
          </li>
        </ol>
        <p v-else class="preview-empty">尚未填写设备</p>
      </section>
    </div>
  </article>
</template>

<style scoped>
.preview-card { color: #0f172a; padding: 22px 24px 24px; }
.preview-header { display: flex; align-items: center; justify-content: space-between; gap: 18px; padding-bottom: 18px; border-bottom: 1px solid #e8eef6; }
.preview-identity { display: flex; align-items: center; gap: 12px; min-width: 0; }
.preview-symbol { display: grid; flex: 0 0 40px; place-items: center; height: 40px; border-radius: 10px; background: #eff6ff; color: #2563eb; }
.preview-title { min-width: 0; }
.preview-header h2 { margin: 0; font-size: 18px; line-height: 1.45; font-weight: 700; overflow-wrap: anywhere; }
.preview-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; margin: 4px 0 0; color: #64748b; font-size: 11px; line-height: 1.5; overflow-wrap: anywhere; }
.preview-meta span + span { display: inline-flex; align-items: center; gap: 10px; }
.preview-meta span + span::before { content: ''; width: 3px; height: 3px; flex-shrink: 0; border-radius: 50%; background: #cbd5e1; }
.preview-edit { display: inline-flex; flex-shrink: 0; align-items: center; gap: 6px; min-height: 34px; border: 1px solid #dbeafe; background: #f5f9ff; color: #2563eb; border-radius: 8px; padding: 7px 11px; font-size: 12px; font-weight: 500; cursor: pointer; transition: background 160ms ease, border-color 160ms ease, transform 160ms ease; }
.preview-edit:hover { background: #eff6ff; border-color: #93c5fd; transform: translateY(-1px); }
.preview-edit:active { transform: translateY(0); }
.preview-edit:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.preview-columns { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr); gap: 20px; padding-top: 20px; max-height: min(400px, 56vh); overflow-y: auto; overscroll-behavior: contain; scrollbar-width: none; }
.preview-columns::-webkit-scrollbar { display: none; }
.preview-columns section { min-width: 0; }
.scenario-section { padding-right: 18px; border-right: 1px solid #e8eef6; }
.preview-columns h3 { margin: 0 0 15px; color: #475569; font-size: 12px; line-height: 1.6; font-weight: 600; }
.scenario-list { display: grid; gap: 13px; list-style: disc; margin: 0; padding: 0 0 0 15px; color: #334155; font-size: 13px; line-height: 1.8; }
.scenario-list li { padding-left: 2px; overflow-wrap: anywhere; }
.scenario-list li::marker { color: #2563eb; font-size: 11px; }
.equipment-list { display: grid; grid-auto-flow: column; align-content: start; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: repeat(var(--equipment-rows), auto); gap: 12px 10px; list-style: none; margin: 0; padding: 0; }
.equipment-list li { display: flex; align-items: baseline; gap: 8px; min-width: 0; font-size: 12px; line-height: 1.65; }
.equipment-list li > span { color: #94a3b8; font-size: 11px; font-variant-numeric: tabular-nums; flex-shrink: 0; }
.equipment-list strong { min-width: 0; color: #475569; font-weight: 500; overflow-wrap: anywhere; }
.preview-empty { margin: 0; color: #94a3b8; font-size: 12px; line-height: 1.7; }
.preview-versions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 16px; padding-top: 14px; color: #64748b; font-size: 12px; }
.version-picker { display: flex; align-items: center; gap: 10px; min-width: 0; max-width: 100%; }
.version-picker > span { flex-shrink: 0; }
@media (min-width: 761px) {
  .preview-identity, .preview-title { flex: 1; }
  .preview-title-line { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 16px; }
  .preview-title-line h2 { min-width: 0; }
  .preview-budget { display: inline-flex; flex: 0 0 auto; align-items: baseline; gap: 6px; color: #64748b; font-size: 12px; white-space: nowrap; }
  .preview-budget strong { color: #2563eb; font-size: 18px; font-weight: 600; font-variant-numeric: tabular-nums; }
  .preview-columns.has-variants { grid-template-columns: minmax(0, 1fr) minmax(0, 1.3fr); }
}
@media (max-width: 600px) {
  .preview-card { padding: 18px; }
  .preview-header { gap: 12px; }
  .preview-symbol { flex-basis: 34px; height: 34px; border-radius: 8px; }
  .preview-header h2 { font-size: 16px; }
  .preview-columns { grid-template-columns: 1fr; gap: 18px; }
  .scenario-section { padding: 0 0 18px; border-right: 0; border-bottom: 1px solid #e8eef6; }
}
@media (max-width: 420px) {
  .preview-identity { gap: 8px; }
  .preview-edit { padding: 7px 8px; }
  .equipment-list { grid-auto-flow: row; grid-template-columns: minmax(0, 1fr); grid-template-rows: none; }
}
@media (prefers-reduced-motion: reduce) {
  .preview-edit { transition: none; }
  .preview-edit:hover { transform: none; }
}
</style>
