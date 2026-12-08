<script setup>
const props = defineProps({
  row: { type: Object, required: true }, columns: { type: Array, required: true },
  number: { type: Number, required: true }, alternate: Boolean, editing: Boolean,
  busy: Boolean, loadingEdit: Boolean, lookingUp: Boolean, saving: Boolean, draft: { type: Object, default: () => ({}) },
  fieldErrors: { type: Object, default: () => ({}) }, error: { type: String, default: '' }, conflict: Boolean,
  dirty: Boolean, editingSupported: Boolean,
})
const emit = defineEmits(['edit', 'save', 'cancel', 'reload', 'open-source', 'field', 'lookup'])
const sourceLabels = { product: '正式产品', temp: '临时产品', unmatched: '未匹配' }
const money = value => Number(value).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const quantity = value => Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 3 })
const priceColumn = key => key.endsWith('_unit_price') || key === 'unit_price'
const editable = key => props.editing && props.row.editable_fields?.includes(key)
const fieldId = key => `project-product-${props.row.id}-${key}`
const stateLabels = { pending: '审核中', draft: '草稿', rejected: '已驳回' }
</script>

<template>
  <tr class="statistics-data-row" :class="{ 'alternate-row': alternate, 'editing-row': editing }" :aria-label="`第 ${number} 行：${row.project_name}，${row.name}`">
    <td v-for="column in columns" :key="column[0]" :class="{ numeric: priceColumn(column[0]) || ['item_quantity', 'classroom_count', 'quantity', 'amount'].includes(column[0]), 'row-actions': column[0] === 'actions' }">
      <template v-if="column[0] === 'index'">{{ number }}</template>
      <template v-else-if="column[0] === 'stage'"><span class="cell-text stage-text" :title="row.stage_label">{{ row.stage_label || '未设置' }}</span></template>
      <template v-else-if="column[0] === 'project'">
        <button class="text-link cell-primary" type="button" :title="row.project_name" :aria-label="`查看项目 ${row.project_name} 的方案 ${row.solution_name}`" :disabled="busy" @click="emit('open-source', row)">{{ row.project_name }}</button>
        <small :title="row.customer_name">{{ row.customer_name || '—' }}</small>
      </template>
      <template v-else-if="column[0] === 'kingdee_code'"><span class="cell-text" :title="row.kingdee_code">{{ row.kingdee_code || '—' }}</span></template>
      <template v-else-if="column[0] === 'product'"><span class="cell-primary" :title="row.name">{{ row.name }}</span><small>{{ sourceLabels[row.source] }}{{ row.customized ? ' · 定制' : '' }}</small></template>
      <template v-else-if="column[0] === 'model'"><span class="cell-text" :title="row.model">{{ row.model || '—' }}</span><small v-if="row.configuration" :title="row.configuration">{{ row.configuration }}</small></template>
      <template v-else-if="column[0] === 'owner'"><span class="cell-text" :title="row.owner_name">{{ row.owner_name || '—' }}</span></template>
      <template v-else-if="column[0] === 'status'"><span class="status-tag" :class="{ completed: row.status === '已完成' }">{{ row.status }}</span></template>
      <template v-else-if="column[0] === 'solution'"><button class="text-link cell-text" type="button" :disabled="busy" :title="row.solution_name" @click="emit('open-source', row)">{{ row.solution_name }}</button><small>V{{ row.version_no }}{{ stateLabels[row.solution_state] ? ` · ${stateLabels[row.solution_state]}` : '' }}</small></template>
      <template v-else-if="column[0] === 'classroom'"><span class="cell-text" :title="row.classroom">{{ row.classroom || '—' }}</span></template>
      <template v-else-if="column[0] === 'unit'">{{ row.unit || '—' }}</template>
      <template v-else-if="column[0] === 'actions'">
        <div v-if="editing" class="edit-actions">
          <button v-if="row.price_lookup" type="button" class="row-button" :disabled="busy || conflict" :aria-label="`补齐第 ${number} 行参考价`" @click="emit('lookup', row)">{{ lookingUp ? '取价中…' : '补齐参考价' }}</button>
          <button type="button" class="row-button save-button" :disabled="busy || !dirty" :aria-label="`保存第 ${number} 行`" @click="emit('save', row)">{{ saving ? '保存中…' : '保存' }}</button>
          <button type="button" class="row-button" :disabled="busy" :aria-label="`取消编辑第 ${number} 行`" @click="emit('cancel')">取消</button>
        </div>
        <button v-else type="button" class="row-button" :disabled="busy || !editingSupported || !row.editable_fields?.length" :title="row.edit_block_reason || (!editingSupported ? '当前服务暂不支持行补录' : '编辑这一行')" :aria-label="`编辑第 ${number} 行`" @click="emit('edit', row)">{{ loadingEdit ? '读取中…' : '编辑' }}</button>
      </template>
      <template v-else-if="editable(column[0])">
        <textarea v-if="column[0] === 'remark'" :id="fieldId(column[0])" :value="draft[column[0]]" rows="1" maxlength="2000" :aria-label="`第 ${number} 行备注`" :disabled="busy" @input="emit('field', column[0], $event.target.value)" />
        <input v-else :id="fieldId(column[0])" :value="draft[column[0]]" type="text" inputmode="decimal" :aria-label="`第 ${number} 行${column[1]}`" :disabled="busy"
          :aria-invalid="Boolean(fieldErrors[column[0]])" :aria-describedby="fieldErrors[column[0]] ? `${fieldId(column[0])}-error` : undefined" placeholder="待补"
          @input="emit('field', column[0], $event.target.value)" @keydown.enter.prevent="emit('save', row)" />
        <small v-if="fieldErrors[column[0]]" :id="`${fieldId(column[0])}-error`" class="field-error">{{ fieldErrors[column[0]] }}</small>
      </template>
      <template v-else-if="priceColumn(column[0])">
        <span v-if="editing && row[column[0]] == null && row.reference_price_fields?.includes(column[0]) && draft[column[0]] !== '' && draft[column[0]] != null">{{ money(draft[column[0]]) }}<small>参考价 · 保存后生效</small></span>
        <span v-else-if="row[column[0]] == null" class="missing-price">待补</span>
        <span v-else :title="row.price_sources?.[column[0]]">{{ money(row[column[0]]) }}</span>
        <small v-if="row.price_sources?.[column[0]] && !['方案填写', '未填写'].includes(row.price_sources[column[0]])">{{ row.price_sources[column[0]] }}</small>
      </template>
      <template v-else-if="column[0] === 'remark'"><span class="cell-text" :title="row.remark">{{ row.remark || '—' }}</span></template>
      <template v-else-if="column[0] === 'amount'">{{ money(row.amount) }}</template>
      <template v-else><span :class="{ strong: column[0] === 'quantity' }">{{ quantity(row[column[0]]) }}</span></template>
    </td>
  </tr>
  <tr v-if="editing && error" class="row-error"><td :colspan="columns.length"><div role="alert"><span>{{ error }}</span><button v-if="conflict" type="button" class="row-button" :disabled="busy" @click="emit('reload', row)">重新读取此行</button></div></td></tr>
</template>

<style scoped>
.statistics-data-row > td { height: var(--list-row); padding: 6px 10px; border-right: 1px solid var(--list-grid); border-bottom: 1px solid var(--list-grid); background: var(--list-surface); line-height: 18px; vertical-align: middle; }
.alternate-row > td { background: var(--list-alternate); }
.statistics-data-row:hover > td, .editing-row > td { background: var(--list-blue-soft); }
.statistics-data-row > td:first-child { position: sticky; left: 0; z-index: 2; padding: 6px 4px; color: var(--list-muted); text-align: center; font-size: 12px; font-variant-numeric: tabular-nums; }
.statistics-data-row > td:nth-child(2) { position: sticky; left: var(--list-index); z-index: 2; box-shadow: 4px 0 12px -4px rgb(15 23 42 / 6%); }
.statistics-data-row > td:nth-child(3) { position: sticky; left: calc(var(--list-index) + var(--list-stage)); z-index: 2; box-shadow: 4px 0 12px -4px rgb(15 23 42 / 6%); }
.stage-text { text-align: center; }
.statistics-data-row > td.row-actions { position: sticky; right: 0; z-index: 2; text-align: center; box-shadow: -4px 0 12px -4px rgb(15 23 42 / 6%); }
.cell-text, .cell-primary, small { display: block; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cell-primary { font-weight: 600; color: var(--list-text); }
small { color: var(--list-muted); font-size: 12px; line-height: 17px; }
.numeric { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.strong { font-weight: 600; color: var(--list-text); }
.text-link { border: 0; padding: 0; color: var(--list-blue); background: transparent; cursor: pointer; font: inherit; text-align: left; }
.text-link:disabled { opacity: .5; cursor: not-allowed; }
.text-link.cell-primary { font-weight: 600; }
.text-link:hover { text-decoration: underline; }
.status-tag { display: inline-flex; min-height: 24px; align-items: center; border: 1px solid var(--el-color-primary-light-8); border-radius: 999px; padding: 0 8px; color: var(--list-blue); background: var(--list-blue-soft); font-size: 12px; font-weight: 600; white-space: nowrap; }
.status-tag.completed { color: var(--el-color-success-dark-2); border-color: var(--el-color-success-light-8); background: var(--el-color-success-light-9); }
.missing-price { display: inline-block; border-radius: 4px; padding: 1px 6px; color: var(--el-color-warning-dark-2); background: var(--el-color-warning-light-9); font-size: 12px; font-weight: 600; }
input, textarea { width: 100%; min-width: 0; min-height: 30px; padding: 4px 7px; border: 1px solid var(--list-border); border-radius: 6px; background: var(--list-surface); color: var(--list-body); font: inherit; text-align: inherit; box-sizing: border-box; }
textarea { resize: vertical; }
input[aria-invalid=true] { border-color: var(--el-color-danger); }
.field-error { color: var(--el-color-danger); white-space: normal; }
.row-button { display: inline-flex; min-height: 28px; align-items: center; justify-content: center; border: 1px solid var(--list-border); border-radius: 5px; padding: 0 8px; color: var(--list-body); background: var(--list-surface); font: inherit; font-size: 12px; cursor: pointer; white-space: nowrap; }
.row-button:hover { color: var(--list-blue); border-color: var(--el-color-primary-light-5); }
.row-button:disabled { opacity: .5; cursor: not-allowed; }
.save-button { background: var(--list-blue); border-color: var(--list-blue); color: var(--list-surface); }
.save-button:hover { color: var(--list-surface); background: var(--el-color-primary-dark-2); }
.edit-actions { display: flex; flex-wrap: wrap; justify-content: center; gap: 5px; }
.row-error > td { padding: 8px 12px; border-bottom: 1px solid var(--list-grid); background: var(--el-color-danger-light-9); }
.row-error div { position: sticky; left: 12px; display: flex; align-items: center; gap: 12px; width: fit-content; max-width: calc(100cqw - 24px); color: var(--el-color-danger); font-size: 13px; }
button:focus-visible, input:focus-visible, textarea:focus-visible { outline: 2px solid var(--list-blue); outline-offset: -2px; }
</style>
