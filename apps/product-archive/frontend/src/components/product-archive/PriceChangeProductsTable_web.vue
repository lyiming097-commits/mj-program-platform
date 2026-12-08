<script setup>
import { computed, useSlots } from 'vue';
import { useProductArchiveWorkspaceContext } from './ProductArchiveWorkspaceContext_web';
import { PRICE_CHANGE_PRICE_GROUPS } from './priceChangePriceFields.js';
import ProductRow from './PriceChangeProductRow_web.vue';

const props = defineProps({
  items: { type: Array, default: () => [] },
  stage: { type: String, default: 'initiation' },
  remarkStage: { type: String, default: '' },
  editable: Boolean,
  hideUnchangedPrices: Boolean,
  removable: { type: Boolean, default: true },
  recheckable: { type: Boolean, default: true },
  busy: Boolean,
  invalidInputs: { type: Set, default: () => new Set() },
  label: { type: String, default: '流程产品变更' },
  emptyText: { type: String, default: '请选择产品' },
});
const emit = defineEmits(['field-change', 'remark-change', 'remove', 'recheck']);
const context = useProductArchiveWorkspaceContext();
const slots = useSlots();
const columnDomains = computed(() => props.items.length
  ? [...new Set(props.items.map(item => item.productDomain))]
  : context.productDomainOptions.value);
function columnVisible(keys) {
  return columnDomains.value.length
    ? columnDomains.value.some(domain => keys.every(key => context.productFieldVisible(key, domain)))
    : keys.every(key => context.productGlobalFieldVisible(key));
}
const identityColumns = computed(() => [
  { key: 'model', label: '型号', width: 116 },
  { key: 'productDomain', label: '产品域', width: 76 },
  { key: 'kingdeeCode', label: '金蝶编码', width: 108 },
].filter(field => field.key === 'productDomain' || columnVisible([field.key])));
const hasApplicationInfo = computed(() => Boolean(slots['application-info']));
// Keep the established field order, with compact widths for original and proposed prices.
const metrics = { document: 220, scrollStep: 160 };
const widths = { bomPrice: [100, 120], a0Factor: [72, 96], a0Auto: [88, 112], a1Factor: [72, 96], a1Auto: [88, 112],
  a1Approved: [88, 112], grossMarginRate: [72, 96], salespersonFactor: [88, 112], salespersonAuto: [96, 128],
  dealerFactor: [88, 112], dealerAuto: [96, 128], budgetFactor: [80, 104], budgetAuto: [88, 116], marketFactor: [80, 104], marketAuto: [88, 116] };
const labels = { a0: 'A0价格', a1: 'A1价格', salesperson: '业务员价格', dealer: '经销商价', budget: '预算价格', market: '市场参考价' };
const grossMargin = PRICE_CHANGE_PRICE_GROUPS.find(group => group.key === 'a1').fields.find(field => field.key === 'grossMarginRate');
const definitions = PRICE_CHANGE_PRICE_GROUPS.flatMap(group => group.key === 'a1'
  ? [{ ...group, fields: group.fields.filter(field => field.key !== 'grossMarginRate') }, { key: 'gross-margin', fields: [grossMargin] }]
  : [group]);
const groups = computed(() => definitions.filter(group => props.stage === 'second' || group.key === 'bom' || (props.stage === 'first' && group.key === 'a0')).map(group => {
  const fields = group.fields.filter(field => columnVisible((field.permissionKeys || [field.key]).map(key => `priceInfo.${key}`)));
  const columns = fields.flatMap(field => (field.type === 'text' ? ['after'] : ['before', 'after']).map(side => ({
    key: `${field.key}.${side}`, field, side, groupKey: group.key,
    label: side === 'after' && field.type !== 'text' ? `修改后${field.label}` : field.label,
    width: field.type === 'text' ? metrics.document : (widths[field.key] || [96, 120])[side === 'after' ? 1 : 0],
  })));
  return { key: group.key, label: labels[group.key], grouped: Boolean(labels[group.key]),
    columns: columns.map((column, index) => ({ ...column, start: index === 0, end: index === columns.length - 1 })) };
}).filter(group => group.columns.length));
const columns = computed(() => groups.value.flatMap(group => group.columns));
const tableWidth = computed(() => `calc(var(--price-product-width) + var(--price-remark-width) + var(--price-operation-width) + ${[...identityColumns.value, ...columns.value].reduce((sum, column) => sum + column.width, 0)}px${hasApplicationInfo.value ? ' + var(--price-application-width)' : ''})`);
const columnCount = computed(() => columns.value.length + identityColumns.value.length + 3 + Number(hasApplicationInfo.value));
function scrollByKey(event) {
  if (event.target !== event.currentTarget || !['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  const scroller = event.currentTarget;
  if (event.key === 'Home') scroller.scrollLeft = 0;
  else if (event.key === 'End') scroller.scrollLeft = scroller.scrollWidth;
  else scroller.scrollLeft += event.key === 'ArrowLeft' ? -metrics.scrollStep : metrics.scrollStep;
}
function revealFocusedField(event) {
  const target = event.target, scroller = event.currentTarget;
  if (!target.matches('input, textarea, select, button') || target.closest('.price-change-identity-cell, .price-change-remark-cell, .price-change-operation-cell')) return;
  requestAnimationFrame(() => {
    if (!scroller.isConnected || document.activeElement !== target) return;
    const row = target.closest('tr'), identity = row?.querySelector('.price-change-identity-cell'), remark = row?.querySelector('.price-change-remark-cell');
    if (!identity || !remark) return;
    const padding = parseFloat(getComputedStyle(scroller).getPropertyValue('--price-cell-pad')) || 0;
    const left = identity.getBoundingClientRect().right + padding, right = remark.getBoundingClientRect().left - padding;
    const fieldBounds = target.closest('.price-change-direction-layout')?.getBoundingClientRect();
    const bounds = fieldBounds && fieldBounds.width <= right - left ? fieldBounds : target.getBoundingClientRect();
    if (bounds.left < left) scroller.scrollLeft -= left - bounds.left;
    else if (bounds.right > right) scroller.scrollLeft += bounds.right - right;
  });
}
</script>

<template>
  <div class="price-change-products-scroll" role="region" aria-label="流程产品变更表格滚动区域" tabindex="0" @keydown="scrollByKey" @focusin="revealFocusedField" @pointerdown="context.startTableLongDrag" @click.capture="context.captureTableLongDragClick">
    <table class="price-change-products-table" :aria-label="label" :aria-busy="busy" :style="{ width: tableWidth }">
      <colgroup>
        <col style="width: var(--price-product-width)" />
        <col v-for="column in identityColumns" :key="column.key" :style="{ width: `${column.width}px` }" />
        <col v-for="column in columns" :key="column.key" :style="{ width: `${column.width}px` }" />
        <col v-if="hasApplicationInfo" style="width: var(--price-application-width)" />
        <col style="width: var(--price-remark-width)" />
        <col style="width: var(--price-operation-width)" />
      </colgroup>
      <thead>
        <tr class="price-change-group-head">
          <th scope="col" rowspan="2" class="price-change-identity-cell">产品</th>
          <th v-for="column in identityColumns" :key="column.key" scope="col" rowspan="2" :data-column-key="column.key" class="price-change-metadata-cell">{{ column.label }}</th>
          <template v-for="group in groups" :key="group.key">
            <th v-if="group.grouped" scope="colgroup" :colspan="group.columns.length" :class="[`price-change-group-${group.key}`, 'price-change-group-start', 'price-change-group-end']">{{ group.label }}</th>
            <template v-else>
              <th v-for="column in group.columns" :key="column.key" scope="col" rowspan="2" :data-column-key="column.key" :class="[`price-change-group-${group.key}`, { 'price-change-group-start': column.start, 'price-change-group-end': column.end }]">{{ column.label }}</th>
            </template>
          </template>
          <th v-if="hasApplicationInfo" scope="col" rowspan="2" class="price-change-application-cell">申请信息</th>
          <th scope="col" rowspan="2" class="price-change-remark-cell">备注说明</th>
          <th scope="col" rowspan="2" class="price-change-operation-cell">操作</th>
        </tr>
        <tr class="price-change-field-head">
          <template v-for="group in groups.filter(row => row.grouped)" :key="group.key">
            <th v-for="column in group.columns" :key="column.key" scope="col" :data-column-key="column.key" :class="[`price-change-group-${group.key}`, { 'price-change-group-start': column.start, 'price-change-group-end': column.end }]">{{ column.label }}</th>
          </template>
        </tr>
      </thead>
      <tbody>
        <ProductRow v-for="(item, index) in items" :key="item.queueItemId || item.productId" :item="item" :index="index" :columns="columns" :identity-columns="identityColumns" :stage="stage" :remark-stage="item.remarkStage ?? remarkStage" :editable="editable && item.priceEditable !== false" :hide-unchanged-prices="hideUnchangedPrices" :removable="removable" :recheckable="recheckable && item.recheckable !== false" :busy="busy" :invalid-inputs="invalidInputs" @field-change="emit('field-change', $event)" @remark-change="emit('remark-change', $event)" @remove="emit('remove', $event)" @recheck="emit('recheck', $event)">
          <template v-if="hasApplicationInfo" #application-info><slot name="application-info" :item="item" /></template>
          <template v-if="$slots.actions" #actions><slot name="actions" :item="item" /></template>
        </ProductRow>
        <tr v-if="!items.length"><td :colspan="columnCount" class="price-change-empty"><span role="status">{{ emptyText }}</span></td></tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.price-change-products-scroll {
  --card-surface: var(--mj-surface, #fff); --card-soft: var(--mj-surface-muted, #f8fafc);
  --card-line: var(--mj-border, #e2e8f0); --card-text: var(--mj-text, #0f172a);
  --card-muted: var(--mj-text-muted, #64748b); --card-primary: var(--mj-primary, #2563eb);
  --card-primary-soft: #eff6ff; --card-primary-line: #bfdbfe; --card-danger: var(--mj-danger, #dc2626);
  --card-control-height: 32px; --card-control-inline-pad: 6px; --price-cell-pad: 6px; --price-image-size: 32px;
  --price-direction-width: 16px; --price-direction-gap: 4px;
  --price-product-width: 184px; --price-application-width: 128px; --price-remark-width: 220px; --price-operation-width: 80px;
  --price-warning: #92400e; --price-warning-soft: #fffbeb;
  --price-group-header: #e2e8f0; --price-group-subheader: #f8fafc; --price-group-body: #fbfcfe; --price-row-hover: #f1f5f9; --price-group-border: #94a3b8;
  min-width: 0; max-height: min(60dvh, 620px); overflow: auto; overscroll-behavior: contain;
  scroll-padding-inline: calc(var(--price-product-width) + var(--price-cell-pad)) calc(var(--price-remark-width) + var(--price-operation-width) + var(--price-cell-pad));
  border: 1px solid var(--card-line); border-radius: 8px; background: var(--card-surface); scrollbar-width: auto;
  color: var(--card-text); font-size: 12px; line-height: 1.5; cursor: grab;
}
.price-change-products-scroll.is-table-long-dragging { cursor: grabbing; user-select: none; }
.price-change-products-scroll:focus-visible { outline: none; }
.price-change-products-scroll:focus-visible th { box-shadow: inset 0 -2px var(--card-muted); }
.price-change-products-scroll::-webkit-scrollbar { width: 12px; height: 12px; }
.price-change-products-scroll::-webkit-scrollbar-track { background: var(--card-soft); }
.price-change-products-scroll::-webkit-scrollbar-thumb { border: 3px solid var(--card-soft); border-radius: 6px; background: #94a3b8; }
.price-change-products-table { table-layout: fixed; border-collapse: separate; border-spacing: 0; font-variant-numeric: tabular-nums; }
.price-change-products-table thead { position: sticky; top: 0; z-index: 4; }
.price-change-products-table th { padding: 6px var(--price-cell-pad); border-right: 1px solid var(--card-line); border-bottom: 1px solid var(--card-line); background: var(--price-group-header); color: #1e293b; font-weight: 600; font-size: 12px; line-height: 1.25; text-align: center; vertical-align: middle; white-space: nowrap; }
.price-change-field-head th { padding-top: 5px; padding-bottom: 5px; background: var(--price-group-subheader); color: #475569; }
.price-change-products-table :deep(td) { padding: var(--price-cell-pad); border-right: 1px solid var(--card-line); border-bottom: 1px solid var(--card-line); background: var(--price-direction-background, var(--price-group-body)); vertical-align: middle; }
.price-change-products-table :deep(tr:last-child > td) { border-bottom: 0; }
.price-change-products-table :deep(tr:hover > td) { background: var(--price-direction-background, var(--price-row-hover)); }
.price-change-products-table :deep(td[data-direction='up']) { --price-direction-background: #dcfce7; --price-direction-text: var(--mj-success, #047857); --price-direction-border: #86efac; }
.price-change-products-table :deep(td[data-direction='down']) { --price-direction-background: #fee2e2; --price-direction-text: #b91c1c; --price-direction-border: #fca5a5; }
.price-change-products-table :deep(.price-change-group-a0) { --price-group-header: #dbeafe; --price-group-subheader: #eff6ff; --price-group-body: #f8fbff; --price-group-border: #93c5fd; }
.price-change-products-table :deep(.price-change-group-a1) { --price-group-header: #d1fae5; --price-group-subheader: #ecfdf5; --price-group-body: #f5fcf8; --price-group-border: #86efac; }
.price-change-products-table :deep(.price-change-group-salesperson) { --price-group-header: #fce7f3; --price-group-subheader: #fdf2f8; --price-group-body: #fff8fc; --price-group-border: #f9a8d4; }
.price-change-products-table :deep(.price-change-group-dealer) { --price-group-header: #fef3c7; --price-group-subheader: #fffbeb; --price-group-body: #fffdf6; --price-group-border: #fbbf24; }
.price-change-products-table :deep(.price-change-group-market) { --price-group-header: #cffafe; --price-group-subheader: #ecfeff; --price-group-body: #f5fdff; --price-group-border: #67e8f9; }
.price-change-products-table :deep(.price-change-group-start) { border-left: 2px solid var(--price-group-border); }
.price-change-products-table :deep(.price-change-group-end) { border-right: 2px solid var(--price-group-border); }
.price-change-products-table :deep(.price-change-identity-cell) { position: sticky; left: 0; z-index: 2; width: var(--price-product-width); background: var(--card-surface); border-right: 1px solid #cbd5e1; }
.price-change-products-table :deep(.price-change-remark-cell) { position: sticky; right: var(--price-operation-width); z-index: 2; width: var(--price-remark-width); background: var(--card-surface); border-left: 1px solid #cbd5e1; box-shadow: -5px 0 12px -7px rgb(15 23 42 / 45%); }
.price-change-products-table :deep(.price-change-operation-cell) { position: sticky; right: 0; z-index: 2; width: var(--price-operation-width); background: var(--card-surface); border-left: 1px solid #cbd5e1; border-right: 0; }
.price-change-products-table th.price-change-identity-cell, .price-change-products-table th.price-change-remark-cell, .price-change-products-table th.price-change-operation-cell { z-index: 5; background: var(--card-soft); }
.price-change-products-table :deep(.price-change-metadata-cell) { color: var(--card-muted); font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.price-change-products-table :deep(.price-change-application-cell) { width: var(--price-application-width); }
.price-change-products-table :deep(.price-change-remark-group) { display: flex; flex-direction: column; gap: 4px; }
.price-change-products-table :deep(.price-change-remark-group.is-readonly) { flex-direction: row; align-items: baseline; gap: 8px; }
.price-change-products-table :deep(.price-change-remark-group.is-readonly .price-change-remark-label) { flex: 0 0 auto; }
.price-change-products-table :deep(.price-change-remark-group.is-readonly .price-change-remark-text) { min-width: 0; flex: 1; }
.price-change-products-table :deep(.price-change-remark-group + .price-change-remark-group) { margin-top: 8px; padding-top: 8px; border-top: 1px solid var(--card-line); }
.price-change-products-table :deep(.price-change-remark-label) { color: var(--card-muted); font-size: 12px; line-height: 1.4; font-weight: 500; }
.price-change-products-table :deep(.price-change-remark-input) { display: block; box-sizing: border-box; width: 100%; min-height: 48px; max-height: 160px; padding: 5px 6px; border: 1px solid var(--card-line); border-radius: 6px; background: var(--card-surface); color: var(--card-text); font: inherit; line-height: 1.5; resize: vertical; }
.price-change-products-table :deep(.price-change-remark-input:focus-visible) { border-color: var(--card-primary); outline: 2px solid var(--card-primary-soft); }
.price-change-products-table :deep(.price-change-remark-input:disabled) { background: var(--card-soft); cursor: not-allowed; }
.price-change-products-table :deep(.price-change-remark-text) { margin: 0; max-height: 120px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; color: var(--card-text); }
.price-change-products-table :deep(.price-change-identity) { display: flex; gap: 8px; align-items: center; min-width: 0; }
.price-change-products-table :deep(.price-change-image) { display: grid; place-items: center; width: var(--price-image-size); height: var(--price-image-size); flex: 0 0 var(--price-image-size); overflow: hidden; border: 1px solid var(--card-line); border-radius: 6px; background: var(--card-soft); color: var(--card-muted); }
.price-change-products-table :deep(.price-change-image img) { width: 100%; height: 100%; object-fit: contain; }
.price-change-products-table :deep(.price-change-product-labels) { display: flex; flex: 1; flex-direction: column; gap: 2px; min-width: 0; }
.price-change-products-table :deep(.price-change-product-labels strong) { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--card-text); font-size: 13px; font-weight: 600; }
.price-change-products-table :deep(.price-change-product-labels > span) { color: var(--card-muted); font-size: 11px; }
.price-change-products-table :deep(.price-change-row-number) { margin-right: 5px; color: var(--card-muted); font-weight: 400; }
.price-change-products-table :deep(.price-change-product-labels .price-change-count) { color: var(--card-primary); }
.price-change-products-table :deep(.price-change-original-value), .price-change-products-table :deep(.price-change-hidden-value) { display: block; min-height: var(--card-control-height); padding: 6px 0; text-align: right; color: var(--card-muted); white-space: nowrap; }
.price-change-products-table :deep(.price-value-field:not(.is-text) .price-value-display) { white-space: nowrap; }
.price-change-products-table :deep(.price-change-direction-layout) { display: grid; grid-template-columns: var(--price-direction-width) minmax(0, 1fr); column-gap: var(--price-direction-gap); align-items: start; }
.price-change-products-table :deep(.price-change-direction) { display: grid; place-items: center; min-height: var(--card-control-height); color: var(--price-direction-text); font-size: 16px; font-weight: 700; line-height: 1; }
.price-change-products-table :deep(.price-value-field input[type=number]) { background: transparent; }
.price-change-products-table :deep(td[data-direction] input), .price-change-products-table :deep(td[data-direction] .price-value-display) { background: transparent; color: var(--price-direction-text); }
.price-change-products-table :deep(td[data-direction] input:not(:focus):not([aria-invalid=true])) { border-color: var(--price-direction-border); }
.price-change-products-table :deep(.price-change-row-actions) { display: flex; flex-direction: column; align-items: center; gap: 8px; }
.price-change-products-table :deep(.price-change-remove) { display: inline-flex; align-items: center; justify-content: center; gap: 4px; min-height: var(--card-control-height); color: var(--card-danger); font-size: 12px; }
.price-change-products-table :deep(.price-change-conflict) { display: flex; flex-direction: column; gap: 6px; color: var(--price-warning); font-size: 12px; text-align: center; }
.price-change-products-table :deep(.price-change-conflict button) { padding: 4px; border: 1px solid currentColor; border-radius: 6px; background: var(--price-warning-soft); font: inherit; }
.price-change-products-table :deep(button:disabled) { opacity: .6; cursor: not-allowed; }
.price-change-products-table :deep(button:focus-visible) { outline: 2px solid var(--card-primary); outline-offset: 2px; }
.price-change-products-table .price-change-empty { padding: 32px; background: var(--card-surface); color: var(--card-muted); text-align: left; }
</style>
