<template>
  <section class="auxiliary-fees-panel" aria-label="辅助费用">
    <header class="auxiliary-fees-head">
      <button type="button" class="auxiliary-fees-toggle" :aria-expanded="!collapsed" @click="collapsed = !collapsed">
        <ChevronDown v-if="collapsed" :size="16" /><ChevronUp v-else :size="16" />
        <strong>辅助费用</strong>
        <span class="auxiliary-fees-count">{{ fees.items.length }} 项</span>
      </button>
      <div class="auxiliary-fees-actions">
        <span class="auxiliary-fees-total">合计 <b>¥{{ formatMoney(total) }}</b></span>
        <el-button v-if="!readonly" plain type="primary" data-ai-action="solution.auxiliary-fees.add" @click="addFee">
          <Plus :size="14" />添加费用
        </el-button>
      </div>
    </header>
    <div v-show="!collapsed" class="auxiliary-fees-body">
      <p class="auxiliary-fees-hint">选择费用名称并填写金额，所有费用相加计入辅助费用。</p>
      <div v-if="saveStatus" class="auxiliary-fees-save-status" :class="{ 'has-error': saveError }" role="status" aria-live="polite">
        <span>{{ saveStatus }}</span>
        <el-button v-if="saveError && !readonly" link type="primary" @click="emit(saveConflict ? 'reload' : 'retry')">{{ saveConflict ? '重新读取' : '重试保存' }}</el-button>
      </div>
      <div v-if="fees.items.length" class="auxiliary-fees-table-wrap">
        <table class="auxiliary-fees-table" aria-label="辅助费用明细">
          <thead><tr><th scope="col">费用名称</th><th scope="col">金额（元）</th><th v-if="!readonly" scope="col">操作</th></tr></thead>
          <tbody>
            <tr v-for="(row, index) in fees.items" :key="row.id">
              <td>
                <span v-if="readonly">{{ row.name || '其它' }}</span>
                <div v-else class="auxiliary-fees-name">
                  <el-select v-if="row.key !== 'other'" :model-value="row.key" :aria-label="`第${index + 1}项费用名称`" @update:model-value="chooseFeeName(row.id, $event)">
                    <el-option v-for="option in definitions" :key="option.key" :label="option.label" :value="option.key" />
                    <el-option label="其它" value="other" />
                  </el-select>
                  <div v-else class="auxiliary-fees-custom-name">
                    <el-input :ref="input => setCustomNameInput(row.id, input)" :model-value="row.name" maxlength="100" placeholder="填写费用名称" :aria-label="`第${index + 1}项自定义费用名称`" :aria-invalid="!row.name.trim()" :aria-describedby="!row.name.trim() ? `fee-error-${row.id}` : undefined" @update:model-value="patchFee(row.id, { name: $event })">
                      <template #suffix>
                        <el-dropdown trigger="click" @command="chooseFeeName(row.id, $event)">
                          <button type="button" class="auxiliary-fees-name-menu" :aria-label="`选择第${index + 1}项费用类型`"><ChevronDown :size="14" /></button>
                          <template #dropdown>
                            <el-dropdown-menu>
                              <el-dropdown-item v-for="option in definitions" :key="option.key" :command="option.key">{{ option.label }}</el-dropdown-item>
                              <el-dropdown-item command="other">其它</el-dropdown-item>
                            </el-dropdown-menu>
                          </template>
                        </el-dropdown>
                      </template>
                    </el-input>
                    <small v-if="!row.name.trim()" :id="`fee-error-${row.id}`" role="status">请填写费用名称</small>
                  </div>
                </div>
              </td>
              <td class="auxiliary-fees-amount">
                <span v-if="readonly">{{ formatMoney(row.amount) }}</span>
                <el-input-number v-else :model-value="row.amount" :min="0" :precision="2" :controls="false" placeholder="填写金额" :aria-label="`第${index + 1}项费用金额`" @update:model-value="patchFee(row.id, { amount: $event })" />
              </td>
              <td v-if="!readonly" class="auxiliary-fees-operation">
                <el-button type="danger" link :aria-label="`删除第${index + 1}项费用`" @click="removeFee(row.id)"><Trash2 :size="14" />删除</el-button>
              </td>
            </tr>
          </tbody>
          <tfoot><tr><th scope="row">辅助费用合计</th><td class="auxiliary-fees-amount">¥{{ formatMoney(total) }}</td><td v-if="!readonly"></td></tr></tfoot>
        </table>
      </div>
      <p v-else class="auxiliary-fees-empty">{{ readonly ? '暂无辅助费用' : '暂无辅助费用，点击“添加费用”填写。' }}</p>
    </div>
  </section>
</template>

<script setup>
import { computed, nextTick, ref } from 'vue'
import { ChevronDown, ChevronUp, Plus, Trash2 } from '@lucide/vue'
import { AUXILIARY_FEE_DEFINITIONS, auxiliaryFeeTotal, normalizeAuxiliaryFees, toManualAuxiliaryFees } from '../../utils/auxiliaryFees'

const props = defineProps({
  modelValue: { type: Object, default: () => ({}) },
  items: { type: Array, default: () => [] },
  roomCounts: { type: Object, default: () => ({}) },
  productBusiness: Boolean,
  finalTotal: { type: Number, default: 0 },
  readonly: Boolean,
  compact: Boolean,
  saveStatus: { type: String, default: '' },
  saveError: Boolean,
  saveConflict: Boolean,
})
const emit = defineEmits(['update:modelValue', 'retry', 'reload'])
const collapsed = ref(true)
const definitions = AUXILIARY_FEE_DEFINITIONS
const customNameInputs = new Map()
const fees = computed(() => toManualAuxiliaryFees(props.modelValue, props.items, row => (
  (Number(row.quantity) || 0) * (props.productBusiness ? 1 : Number(props.roomCounts[row.classroom_type]) || 1)
)))
const total = computed(() => auxiliaryFeeTotal(fees.value))

function publish(items) {
  if (!props.readonly) emit('update:modelValue', normalizeAuxiliaryFees({ mode: 'manual', items }))
}
function addFee() {
  if (props.readonly) return
  collapsed.value = false
  publish([...fees.value.items, { id: crypto.randomUUID(), key: 'freight', amount: null }])
}
function patchFee(id, patch) {
  publish(fees.value.items.map(row => row.id === id ? { ...row, ...patch, ...(patch.key === 'other' && row.key !== 'other' ? { name: '' } : {}) } : row))
}
function setCustomNameInput(id, input) {
  if (input) customNameInputs.set(id, input)
  else customNameInputs.delete(id)
}
async function chooseFeeName(id, key) {
  patchFee(id, { key })
  if (key === 'other') {
    await nextTick()
    customNameInputs.get(id)?.focus()
  }
}
function removeFee(id) {
  publish(fees.value.items.filter(row => row.id !== id))
}
function formatMoney(value) {
  return Number(value || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}
</script>

<style scoped>
.auxiliary-fees-panel {
  --fee-space: 12px;
  --fee-name-width: 160px;
  --fee-amount-width: 200px;
  --fee-operation-width: 88px;
  margin-top: 10px;
  overflow: hidden;
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  background: var(--el-bg-color, #fff);
  color: var(--el-text-color-regular);
  font-size: var(--el-font-size-base);
}
.auxiliary-fees-head, .auxiliary-fees-actions, .auxiliary-fees-toggle { display: flex; align-items: center; gap: var(--fee-space); min-width: 0; }
.auxiliary-fees-head { justify-content: space-between; padding: var(--fee-space); background: var(--el-fill-color-light); }
.auxiliary-fees-toggle { border: 0; background: transparent; padding: 0; color: var(--el-text-color-primary); }
.auxiliary-fees-toggle strong { font-size: var(--el-font-size-base); }
.auxiliary-fees-count, .auxiliary-fees-hint, .auxiliary-fees-empty { color: var(--el-text-color-secondary); font-size: var(--el-font-size-small); }
.auxiliary-fees-total { white-space: nowrap; }
.auxiliary-fees-total b { color: var(--el-color-primary); font-variant-numeric: tabular-nums; margin-left: 6px; }
.auxiliary-fees-actions :deep(.el-button) { gap: 6px; }
.auxiliary-fees-body { padding: var(--fee-space); }
.auxiliary-fees-hint { margin: 0 0 var(--fee-space); }
.auxiliary-fees-save-status { display: flex; align-items: center; flex-wrap: wrap; gap: var(--fee-space); color: var(--el-text-color-secondary); font-size: var(--el-font-size-small); margin-bottom: var(--fee-space); }
.auxiliary-fees-save-status.has-error { color: var(--el-color-danger); }
.auxiliary-fees-table-wrap { overflow-x: auto; }
.auxiliary-fees-table { width: 100%; border-collapse: collapse; table-layout: fixed; }
.auxiliary-fees-table th, .auxiliary-fees-table td { padding: 8px var(--fee-space); border-bottom: 1px solid var(--el-border-color-light); text-align: left; }
.auxiliary-fees-table thead { background: var(--el-fill-color-light); }
.auxiliary-fees-table th { font-weight: 600; }
.auxiliary-fees-table th:nth-child(2) { width: var(--fee-amount-width); }
.auxiliary-fees-table th:nth-child(3) { width: var(--fee-operation-width); text-align: center; }
.auxiliary-fees-name { width: var(--fee-name-width); max-width: 100%; }
.auxiliary-fees-name :deep(.el-select) { width: 100%; }
.auxiliary-fees-custom-name { min-width: 0; }
.auxiliary-fees-name-menu { display: flex; align-items: center; border: 0; padding: 0; background: transparent; color: var(--el-text-color-placeholder); cursor: pointer; }
.auxiliary-fees-name-menu:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: 2px; }
.auxiliary-fees-custom-name small { display: block; color: var(--el-color-danger); margin-top: 4px; font-size: var(--el-font-size-small); }
.auxiliary-fees-amount { font-variant-numeric: tabular-nums; }
.auxiliary-fees-amount :deep(.el-input-number) { width: 100%; }
.auxiliary-fees-amount :deep(.el-input__inner) { text-align: right; }
.auxiliary-fees-operation { text-align: center !important; }
.auxiliary-fees-operation :deep(.el-button) { gap: 4px; }
.auxiliary-fees-table tfoot { background: var(--el-fill-color-light); color: var(--el-text-color-primary); }
.auxiliary-fees-table tfoot td { color: var(--el-color-primary); font-weight: 600; }
.auxiliary-fees-empty { text-align: center; padding: var(--fee-space); margin: 0; }
@media (min-width: 768px) and (max-width: 1180px) {
  .auxiliary-fees-panel { --fee-name-width: 130px; --fee-amount-width: 170px; }
}
</style>
