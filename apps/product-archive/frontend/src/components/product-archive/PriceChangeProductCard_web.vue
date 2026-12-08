<script setup>
import { computed } from 'vue';
import { Package, Trash2 } from '@lucide/vue';
import { useProductArchiveWorkspaceContext } from './ProductArchiveWorkspaceContext_web';
import { flowChanges, samePriceValue } from './priceChangeFlow.js';
import { PRICE_CHANGE_PRICE_GROUPS } from './priceChangePriceFields.js';
import { formatProductGrossMarginRate } from './productPriceCalculation.js';
import { calculatePriceChangeAutoPrices } from './priceChangePriceCalculation.js';
import ValueField from './PriceChangeValueField_web.vue';

const props = defineProps({
  item: { type: Object, required: true },
  editable: Boolean,
  busy: Boolean,
  invalidInputs: { type: Set, default: () => new Set() },
});
const emit = defineEmits(['field-change', 'remove', 'recheck']);
const context = useProductArchiveWorkspaceContext();
const visible = key => context.productFieldVisible(`priceInfo.${key}`, props.item.productDomain);
const groups = computed(() => PRICE_CHANGE_PRICE_GROUPS.map(group => ({
  ...group, fields: group.fields.filter(field => (field.permissionKeys || [field.key]).every(visible)),
})).filter(group => group.fields.length));
const summaryKeys = ['bomPrice', 'a1Approved', 'grossMarginRate'];
const summaryFields = computed(() => summaryKeys.map(key => groups.value.flatMap(group => group.fields).find(field => field.key === key)).filter(Boolean));
const priceRows = computed(() => groups.value.filter(group => !['bom', 'documents'].includes(group.key)).map(group => ({
  key: group.key, label: group.label,
  factor: group.fields.find(field => field.key.endsWith('Factor')),
  automatic: group.fields.find(field => field.automatic),
})).filter(row => row.factor || row.automatic));
const priceColumns = computed(() => [
  { key: 'factor', label: '系数' }, { key: 'automatic', label: '计算价' },
].filter(column => priceRows.value.some(row => row[column.key])));
const documentFields = computed(() => groups.value.find(group => group.key === 'documents')?.fields || []);
const product = computed(() => ({ ...props.item, id: props.item.productId }));
const imageVisible = computed(() => context.productFieldVisible('imageData', props.item.productDomain));
const imageSrc = computed(() => imageVisible.value ? context.productListImageSrc(product.value) : '');
const name = computed(() => props.item.name || '产品');
const original = computed(() => props.item.sourceChanged ? props.item.current || {} : props.item.before || {});
const originalAuto = computed(() => calculatePriceChangeAutoPrices(original.value, visible, { productDomain: props.item.productDomain }));
const afterAuto = computed(() => calculatePriceChangeAutoPrices(props.item.after, visible, { productDomain: props.item.productDomain }));
const changeCount = computed(() => Object.keys(flowChanges(props.item)).length);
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
  const numeric = Number(raw);
  return Number.isFinite(numeric) ? numeric.toLocaleString('zh-CN', { maximumFractionDigits: 2 }) : '—';
}
function changed(field) {
  if (field.type === 'percent') return value(field, 'before') !== value(field, 'after');
  return !samePriceValue(field.key, value(field, 'before'), value(field, 'after'));
}
const invalid = field => props.invalidInputs.has(`${props.item.productId}:${field.key}`);
const fieldProps = field => ({ field, name: name.value, value: props.item.after[field.key], before: display(field, 'before'),
  after: display(field, 'after'), editable: canEdit(field), busy: props.busy, changed: changed(field), invalid: invalid(field), sourceChanged: props.item.sourceChanged });
</script>

<template>
  <article class="price-product-card" :aria-label="`${name}价格变更`" :data-product-id="item.productId">
    <div class="price-product-layout">
      <aside class="price-product-identity">
        <div v-if="imageVisible" class="price-product-image" :style="{ backgroundColor: item.imageTone || undefined }">
          <img v-if="imageSrc" :src="imageSrc" alt="" loading="lazy" decoding="async" @error="context.handleProductListImageError(product)" />
          <Package v-else :size="28" aria-hidden="true" />
        </div>
        <h4>{{ name }}</h4>
        <dl>
          <template v-if="context.productFieldVisible('model', item.productDomain)"><dt>型号</dt><dd>{{ item.model || '—' }}</dd></template>
          <dt>产品域</dt><dd>{{ item.productDomain || '—' }}</dd>
          <template v-if="context.productFieldVisible('kingdeeCode', item.productDomain) && item.kingdeeCode"><dt>金蝶代码</dt><dd>{{ item.kingdeeCode }}</dd></template>
        </dl>
        <span v-if="changeCount" class="price-product-changes">{{ changeCount }} 项变更</span>
        <button v-if="editable" type="button" class="price-product-remove" :aria-label="`移除${name}`" :disabled="busy" @click="emit('remove')"><Trash2 :size="14" />移除</button>
      </aside>

      <div class="price-product-content">
        <div v-if="item.sourceChanged" role="alert" class="price-product-conflict"><span>正式内容已变化</span><button v-if="editable" type="button" :disabled="busy" @click="emit('recheck')">确认已核对最新内容</button></div>
        <div v-if="summaryFields.length" class="price-product-summary" :data-count="summaryFields.length" :style="{ '--summary-count': summaryFields.length }">
          <ValueField v-for="field in summaryFields" :key="field.key" v-bind="fieldProps(field)" show-label @change="emit('field-change', $event)" />
        </div>
        <section v-if="priceRows.length" class="price-product-prices" :aria-label="`${name}各级价格`" :style="{ '--price-value-columns': priceColumns.length }">
          <div class="price-product-price-head" aria-hidden="true"><span>价格层级</span><span v-for="column in priceColumns" :key="column.key">{{ column.label }}</span></div>
          <div v-for="row in priceRows" :key="row.key" class="price-product-price-row">
            <span class="price-product-tier">{{ row.label }}</span>
            <template v-for="column in priceColumns" :key="column.key">
              <ValueField v-if="row[column.key]" v-bind="fieldProps(row[column.key])" @change="emit('field-change', $event)" />
              <span v-else aria-hidden="true"></span>
            </template>
          </div>
        </section>
        <div v-if="documentFields.length" class="price-product-documents">
          <ValueField v-for="field in documentFields" :key="field.key" v-bind="fieldProps(field)" show-label @change="emit('field-change', $event)" />
        </div>
      </div>
    </div>
  </article>
</template>

<style scoped>
.price-product-card {
  --card-surface: var(--mj-surface, #fff); --card-soft: var(--mj-surface-muted, #f8fafc);
  --card-line: var(--mj-border, #e2e8f0); --card-text: var(--mj-text, #0f172a);
  --card-muted: var(--mj-text-muted, #64748b); --card-primary: var(--mj-primary, #2563eb);
  --card-primary-soft: #eff6ff; --card-primary-line: #bfdbfe; --card-danger: var(--mj-danger, #dc2626);
  --card-warning: #92400e; --card-warning-soft: #fffbeb; --card-gap: 12px; --card-pad: 16px;
  --card-identity-width: 148px; --card-control-height: 34px; --card-radius: 8px;
  container-type: inline-size; min-width: 0; border: 1px solid var(--card-line); border-radius: var(--card-radius);
  background: var(--card-surface); color: var(--card-text); font-size: 13px; line-height: 1.5;
}
.price-product-layout { display: grid; grid-template-columns: var(--card-identity-width) minmax(0, 1fr); min-width: 0; }
.price-product-identity { display: flex; flex-direction: column; align-items: stretch; align-self: start; min-width: 0; gap: var(--card-gap); padding: var(--card-pad); }
.price-product-image { display: flex; align-items: center; justify-content: center; width: 100%; aspect-ratio: 1; overflow: hidden; border: 1px solid var(--card-line); border-radius: 6px; background: var(--card-soft); color: var(--card-muted); }
.price-product-image img { display: block; width: 100%; height: 100%; object-fit: contain; background: white; }
.price-product-identity h4 { margin: 0; font-size: 14px; line-height: 1.5; font-weight: 600; overflow-wrap: anywhere; }
.price-product-identity dl { display: grid; margin: 0; gap: 2px; }
.price-product-identity dt { font-size: 12px; color: var(--card-muted); }
.price-product-identity dd { margin: 0 0 6px; overflow-wrap: anywhere; font-size: 12px; }
.price-product-changes { align-self: flex-start; padding: 2px 5px; border-radius: 4px; background: var(--card-primary-soft); color: var(--card-primary); font-size: 12px; }
.price-product-remove { display: inline-flex; align-items: center; justify-content: flex-start; gap: 4px; min-height: var(--card-control-height); border-radius: 6px; color: var(--card-danger); font-size: 12px; }
.price-product-remove:hover { text-decoration: underline; }
.price-product-content { min-width: 0; padding: var(--card-pad); border-left: 1px solid var(--card-line); }
.price-product-summary { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--card-gap); padding-bottom: var(--card-gap); }
.price-product-summary[data-count="1"] { grid-template-columns: minmax(0, 1fr); }
.price-product-prices { min-width: 0; }
.price-product-price-head, .price-product-price-row { display: grid; grid-template-columns: minmax(56px, .8fr) repeat(var(--price-value-columns, 2), minmax(0, 1fr)); align-items: start; column-gap: var(--card-gap); }
.price-product-price-head { padding: 7px 0; border-top: 1px solid var(--card-line); border-bottom: 1px solid var(--card-line); font-size: 12px; color: var(--card-muted); }
.price-product-price-head > span:not(:first-child) { text-align: right; }
.price-product-price-row { padding: 5px 0; border-bottom: 1px solid var(--card-line); }
.price-product-price-row:last-child { border-bottom: 0; }
.price-product-tier { display: flex; align-items: center; min-height: var(--card-control-height); font-weight: 500; }
.price-product-documents { display: grid; gap: var(--card-gap); margin-top: var(--card-gap); padding-top: var(--card-gap); border-top: 1px solid var(--card-line); }
.price-product-conflict { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: var(--card-gap); padding: 8px; border-radius: 6px; background: var(--card-warning-soft); color: var(--card-warning); font-size: 12px; }
.price-product-conflict button { min-height: 28px; padding: 3px 7px; border: 1px solid currentColor; border-radius: 6px; background: var(--card-surface); color: inherit; font: inherit; }
.price-product-card button:disabled { cursor: not-allowed; opacity: .6; }
.price-product-card button:focus-visible { outline: 2px solid var(--card-primary); outline-offset: 2px; }
@container (min-width: 780px) {
  .price-product-summary { grid-template-columns: repeat(var(--summary-count), minmax(0, 1fr)); }
}
@container (min-width: 620px) {
  .price-product-summary[data-count="3"] { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .price-product-documents { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@container (max-width: 619px) {
  .price-product-layout { --card-identity-width: 108px; --card-pad: 12px; --card-gap: 10px; }
  .price-product-identity h4 { font-size: 13px; }
}
</style>
