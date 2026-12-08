<script setup>
import { computed } from 'vue';
import { Package, Trash2 } from '@lucide/vue';
import { useProductArchiveWorkspaceContext } from './ProductArchiveWorkspaceContext_web';
import { flowChanges, samePriceValue } from './priceChangeFlow.js';
import { formatProductGrossMarginRate } from './productPriceCalculation.js';
import { calculatePriceChangeAutoPrices } from './priceChangePriceCalculation.js';
import ValueField from './PriceChangeValueField_web.vue';

const props = defineProps({
  item: { type: Object, required: true },
  columns: { type: Array, required: true },
  identityColumns: { type: Array, default: () => [] },
  stage: { type: String, default: 'initiation' },
  remarkStage: { type: String, default: '' },
  index: Number,
  editable: Boolean,
  hideUnchangedPrices: Boolean,
  removable: { type: Boolean, default: true },
  recheckable: { type: Boolean, default: true },
  busy: Boolean,
  invalidInputs: { type: Set, default: () => new Set() },
});
const emit = defineEmits(['field-change', 'remark-change', 'remove', 'recheck']);
const context = useProductArchiveWorkspaceContext();
const visible = key => context.productFieldVisible(`priceInfo.${key}`, props.item.productDomain);
const fieldVisible = field => (field.permissionKeys || [field.key]).every(visible);
const product = computed(() => ({ ...props.item, id: props.item.productId }));
const imageVisible = computed(() => context.productFieldVisible('imageData', props.item.productDomain));
const imageSrc = computed(() => imageVisible.value ? context.productListImageSrc(product.value) : '');
const name = computed(() => props.item.name || '产品');
const original = computed(() => props.item.sourceChanged ? props.item.current || {} : props.item.before || {});
const originalAuto = computed(() => calculatePriceChangeAutoPrices(original.value, visible, { productDomain: props.item.productDomain }));
const afterAuto = computed(() => calculatePriceChangeAutoPrices(props.item.after, visible, { productDomain: props.item.productDomain }));
const changeCount = computed(() => Object.keys(flowChanges(props.item)).length);
const remarks = computed(() => [
  { key: 'remark', stage: 'initiation', label: '价格申请' },
  ...(['first', 'second', 'published'].includes(props.stage) ? [{ key: 'a0Remark', stage: 'first', label: '价格审核' }] : []),
]);
function changeRemark(remark, value) {
  if (props.busy || props.remarkStage !== remark.stage) return;
  emit('remark-change', { item: props.item, key: remark.key, value });
}
function changeField(field, change) {
  const value = props.hideUnchangedPrices && field.type === 'number' && change.value === '' && !change.invalid
    ? original.value[field.key] ?? '' : change.value;
  emit('field-change', { item: props.item, change: { ...change, value } });
}
function canEdit(field) {
  return props.editable && !field.readOnly && props.item.editableKeys?.includes(field.key)
    && context.productFieldEditable(`priceInfo.${field.key}`, props.item.productDomain);
}
function value(field, side) {
  const prices = side === 'before' ? original.value : props.item.after;
  if (field.automatic) return (side === 'before' ? originalAuto.value : afterAuto.value)[field.key];
  if (field.key === 'grossMarginRate') return formatProductGrossMarginRate(prices);
  return prices[field.key];
}
function display(field, side) {
  const raw = value(field, side);
  if (raw == null || raw === '') return '—';
  if (field.type !== 'number') return String(raw);
  const number = Number(raw);
  return Number.isFinite(number) ? number.toLocaleString('zh-CN', { maximumFractionDigits: 2 }) : '—';
}
function changed(field) {
  return field.type === 'percent' ? value(field, 'before') !== value(field, 'after')
    : !samePriceValue(field.key, value(field, 'before'), value(field, 'after'));
}
const invalid = field => props.invalidInputs.has(`${props.item.productId}:${field.key}`);
function changeDirection({ field, side }) {
  if (side !== 'after' || field.type === 'text' || !fieldVisible(field) || invalid(field)) return;
  const previous = value(field, 'before');
  const proposed = value(field, 'after');
  if (previous == null || previous === '' || proposed == null || proposed === '') return;
  const toNumber = field.type === 'percent' ? Number.parseFloat : Number;
  const before = toNumber(previous);
  const after = toNumber(proposed);
  if (Number.isFinite(before) && Number.isFinite(after) && before !== after) return after > before ? 'up' : 'down';
}
const directions = computed(() => Object.fromEntries(props.columns.map(column => [column.key, changeDirection(column)])));
const fieldProps = field => ({
  field, name: name.value, value: props.item.after[field.key], before: display(field, 'before'), after: display(field, 'after'),
  hideUnchanged: props.hideUnchangedPrices && field.type !== 'text',
  editable: canEdit(field), busy: props.busy, changed: changed(field), invalid: invalid(field), sourceChanged: props.item.sourceChanged,
});
</script>

<template>
  <tr class="price-change-product-row" :aria-label="`${name}价格变更`" :data-product-id="item.productId" :data-queue-item-id="item.queueItemId">
    <td class="price-change-identity-cell">
      <div class="price-change-identity">
        <div v-if="imageVisible" class="price-change-image" :style="{ backgroundColor: item.imageTone || undefined }">
          <img v-if="imageSrc" :src="imageSrc" alt="" loading="lazy" decoding="async" @error="context.handleProductListImageError(product)" />
          <Package v-else :size="20" aria-hidden="true" />
        </div>
        <div class="price-change-product-labels">
          <strong :title="name"><span class="price-change-row-number">{{ index + 1 }}.</span>{{ name }}</strong>
          <span v-if="changeCount" class="price-change-count">{{ changeCount }} 项变更</span>
        </div>
      </div>
    </td>
    <td v-for="column in identityColumns" :key="column.key" class="price-change-metadata-cell" :data-column-key="column.key" :title="column.key === 'productDomain' || context.productFieldVisible(column.key, item.productDomain) ? item[column.key] || undefined : undefined">
      {{ column.key === 'productDomain' || context.productFieldVisible(column.key, item.productDomain) ? item[column.key] || '—' : '—' }}
    </td>
    <td v-for="column in columns" :key="column.key" :data-column-key="column.key" :data-direction="directions[column.key]" :class="[
      `price-change-group-${column.groupKey}`, { 'price-change-group-start': column.start, 'price-change-group-end': column.end,
        'price-change-before-cell': column.side === 'before', 'price-change-document-cell': column.field.type === 'text' },
    ]">
      <template v-if="fieldVisible(column.field)">
        <span v-if="column.side === 'before'" class="price-change-original-value" :aria-label="`${name}${item.sourceChanged ? '最新正式' : '原'}${column.field.label}`">{{ display(column.field, 'before') }}</span>
        <div v-else :class="{ 'price-change-direction-layout': column.field.type !== 'text' }">
          <span v-if="column.field.type !== 'text'" class="price-change-direction">
            <span v-if="directions[column.key]" role="img" :aria-label="directions[column.key] === 'up' ? '上升' : '下降'">{{ directions[column.key] === 'up' ? '↑' : '↓' }}</span>
          </span>
          <ValueField :key="`${column.key}:${column.field.type === 'number' ? item.inputResetVersion || 0 : 0}`" v-bind="fieldProps(column.field)" :show-before="column.field.type === 'text'" @change="changeField(column.field, $event)" />
        </div>
      </template>
      <span v-else class="price-change-hidden-value">—</span>
    </td>
    <td v-if="$slots['application-info']" class="price-change-application-cell"><slot name="application-info" /></td>
    <td class="price-change-remark-cell">
      <div v-for="remark in remarks" :key="remark.key" class="price-change-remark-group" :class="{ 'is-readonly': remarkStage !== remark.stage }">
        <span class="price-change-remark-label">{{ remark.label }}</span>
        <textarea v-if="remarkStage === remark.stage" class="price-change-remark-input" :aria-label="`${name}${remark.label}备注`" :value="item[remark.key] || ''" rows="2" maxlength="2000" :disabled="busy" @input="changeRemark(remark, $event.target.value)" />
        <p v-else class="price-change-remark-text" :aria-label="`${name}${remark.label}备注`">{{ item[remark.key] || '—' }}</p>
      </div>
    </td>
    <td class="price-change-operation-cell">
      <div class="price-change-row-actions">
        <div v-if="item.sourceChanged" role="alert" class="price-change-conflict">
          <span>正式内容已变化</span>
          <button v-if="editable && recheckable" type="button" :disabled="busy" @click="emit('recheck', item)">确认已核对最新内容</button>
        </div>
        <slot name="actions">
          <button v-if="editable && removable" type="button" class="price-change-remove" :aria-label="`移除${name}`" :disabled="busy" @click="emit('remove', item)"><Trash2 :size="14" aria-hidden="true" />移除</button>
          <span v-else-if="!item.sourceChanged" class="price-change-hidden-value">—</span>
        </slot>
      </div>
    </td>
  </tr>
</template>
