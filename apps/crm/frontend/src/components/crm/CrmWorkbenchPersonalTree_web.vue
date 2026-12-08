<script setup>
import { ChevronDown } from '@lucide/vue';
import { computed, ref, useId, watch } from 'vue';

const props = defineProps({
  rows: { type: Array, default: () => [] },
  previousRows: { type: Array, default: () => [] },
  previousPeriod: { type: String, default: '' },
  yearSeries: { type: Array, default: () => [] },
  compare: Boolean,
  kind: { type: String, default: 'amount' },
  channelShareLabel: { type: String, default: '占上级' },
  expanded: { type: Array, default: () => [] },
  depth: { type: Number, default: 0 },
});
const emit = defineEmits(['update:expanded']);
const level = ref(null);
const groupId = useId();
const decimal = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 });
const rows = computed(() => {
  const prior = new Map(props.previousRows.map(row => [row.id, row]));
  const merged = props.rows.map(row => {
    const previous = prior.get(row.id);
    prior.delete(row.id);
    return { ...row, previous };
  });
  if (props.compare) {
    merged.push(...[...prior.values()].map(previous => ({
      id: previous.id, name: previous.name, amount: 0, count: 0, share: 0, children: [], previous,
    })));
  }
  if (props.yearSeries.length) {
    const byId = new Map(merged.map(row => [row.id, row]));
    for (const entry of props.yearSeries) {
      for (const historical of entry.rows) {
        if (!byId.has(historical.id)) {
          const row = { id: historical.id, name: historical.name, amount: 0, share: 0, children: [] };
          byId.set(row.id, row);
          merged.push(row);
        }
        const row = byId.get(historical.id);
        (row.historical ||= {})[entry.year] = historical;
      }
    }
  }
  return merged;
});
const channels = computed(() => props.kind === 'channels');
const expenses = computed(() => props.kind === 'expenses');
const emptyLabel = computed(() => channels.value ? '暂无客户分类' : '本期暂无已签产品记录');
const maxAmount = computed(() => Math.max(1,
  rows.value.reduce((sum, row) => sum + Math.abs(row.amount ?? 0), 0),
  props.compare ? rows.value.reduce((sum, row) => sum + Math.abs(row.previous?.amount ?? 0), 0) : 0,
  ...props.yearSeries.map(entry => entry.rows.reduce((sum, row) => sum + Math.abs(row.amount ?? 0), 0)),
));
const showBars = computed(() => !props.expanded[props.depth]);
const indentation = computed(() => (channels.value || expenses.value ? props.depth * 12 : Math.min(4, props.depth) * 11) + 'px');
const canCompareAmounts = computed(() => rows.value.every(row => row.amount != null && row.amount >= 0 && !row.missingAmountCount &&
  (!props.compare || !row.previous || (row.previous.amount != null && row.previous.amount >= 0 && !row.previous.missingAmountCount))));
const hasChildren = row => Boolean(row.children?.length || (props.compare && row.previous?.children?.length)
  || props.yearSeries.some(entry => row.historical?.[entry.year]?.children?.length));
const nodeId = row => groupId + '-' + encodeURIComponent(row.id);

watch([rows, () => props.expanded], () => {
  const expanded = props.expanded[props.depth];
  if (expanded && !rows.value.some(row => row.id === expanded && hasChildren(row))) {
    emit('update:expanded', props.expanded.slice(0, props.depth));
  }
}, { immediate: true });

function toggle(row, force) {
  const next = props.expanded.slice(0, props.depth);
  if (force ?? props.expanded[props.depth] !== row.id) next.push(row.id);
  emit('update:expanded', next);
}

function keyboard(event, row) {
  const tree = level.value.closest('[data-tree-root]');
  const buttons = Array.from(tree.querySelectorAll('button[data-tree-node]'));
  if (event.key === 'ArrowRight') {
    event.preventDefault();
    toggle(row, true);
  } else if (event.key === 'ArrowLeft') {
    event.preventDefault();
    if (props.expanded[props.depth] === row.id || expenses.value) toggle(row, false);
    else if (props.depth) buttons.find(button => button.dataset.treeNode === props.expanded[props.depth - 1])?.focus({ preventScroll: true });
  } else if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
    event.preventDefault();
    const index = buttons.indexOf(event.currentTarget);
    const next = index + (event.key === 'ArrowDown' ? 1 : -1);
    buttons[Math.max(0, Math.min(buttons.length - 1, next))]?.focus({ preventScroll: true });
  }
}

function formatAmount(value) {
  if (value == null) return '';
  if (Math.abs(value) >= 10000) return decimal.format(value / 10000) + '万';
  return decimal.format(value) + '元';
}

function amountTitle(row) {
  return [row?.amount == null ? '' : decimal.format(row.amount) + '元', row?.missingAmountCount ? '金额待完善，显示已知小计' : '']
    .filter(Boolean).join(' · ');
}

function percent(value) {
  return value == null ? '' : value.toFixed(1) + '%';
}

function channelQuantity(row) {
  return [row.count, row.newCount].map(value => value == null ? '' : Number(value).toLocaleString('zh-CN')).join(' / ');
}

function width(row, previous = false) {
  if (channels.value || expenses.value) return Math.min(100, Math.max(0, (previous ? row.previous?.share : row.share) ?? 0)) + '%';
  if (!canCompareAmounts.value) return '0%';
  const value = previous ? row.previous?.amount : row.amount;
  return Math.abs(value ?? 0) / maxAmount.value * 100 + '%';
}
</script>

<template>
  <div ref="level" class="tree-level" :class="{ 'is-child': depth, 'is-channel': channels, 'is-expense': expenses }"
    :data-tree-root="!depth ? '' : undefined" role="group" :aria-label="channels ? '客户分类' : '分类明细'">
    <div v-if="!depth && (rows.length || expenses)" class="tree-grid tree-head">
      <span>{{ channels ? '分类' : expenses ? '费用分类' : '产品分类' }}</span><span>{{ channels ? '数量分布' : '金额分布' }}</span>
      <span>{{ channels ? '当前 / 本期新增' : '金额' }}</span><span v-if="expenses">笔数</span><span>{{ channels ? channelShareLabel : expenses ? '占同级' : '占上级' }}</span>
    </div>
    <div v-for="row in rows" :key="row.id" class="tree-branch">
      <component :is="hasChildren(row) ? 'button' : 'div'"
        class="tree-grid tree-row" :class="{ 'is-open': expanded[depth] === row.id }"
        :type="hasChildren(row) ? 'button' : undefined"
        :data-tree-node="row.id"
        :aria-expanded="hasChildren(row) ? expanded[depth] === row.id : undefined"
        :aria-controls="expanded[depth] === row.id ? nodeId(row) : undefined"
        :aria-label="hasChildren(row) ? (expanded[depth] === row.id ? '收起' : '展开') + row.name : undefined"
        @click="hasChildren(row) && toggle(row)" @keydown="hasChildren(row) && keyboard($event, row)">
        <span class="tree-name" :style="{ paddingInlineStart: indentation }">
          <span :title="[row.name, row.model || row.previous?.model, row.brand || row.previous?.brand].filter(Boolean).join(' · ')">{{ row.name }}</span>
          <ChevronDown v-if="hasChildren(row)" :size="13" aria-hidden="true" />
        </span>
        <span class="tree-bars" aria-hidden="true">
          <template v-if="showBars">
            <span class="tree-track"><i :style="{ width: width(row) }"></i></span>
            <span v-if="compare && !expenses" class="tree-track is-previous"><i :style="{ width: width(row, true) }"></i></span>
          </template>
        </span>
        <span class="tree-number" v-if="channels" :title="`当前负责 ${row.count} 家 / 本期新增 ${row.newCount} 家`">{{ channelQuantity(row) }}</span>
        <span class="tree-number" v-else :class="{ 'is-negative': row.amount < 0 }">
          <strong :title="amountTitle(row)">{{ formatAmount(row.amount) }}{{ row.missingAmountCount ? '*' : '' }}</strong>
          <small v-if="compare && !expenses" :title="[previousPeriod, amountTitle(row.previous)].filter(Boolean).join(' · ')" :class="{ 'is-negative': row.previous?.amount < 0 }">{{ formatAmount(row.previous ? row.previous.amount : 0) }}{{ row.previous?.missingAmountCount ? '*' : '' }}</small>
        </span>
        <span v-if="expenses" class="tree-number">{{ row.count == null ? '' : row.count + '笔' }}</span>
        <span class="tree-share">{{ showBars ? percent(row.share) : '' }}</span>
      </component>
      <div v-for="entry in yearSeries" :key="entry.year" class="tree-grid tree-row tree-year" :style="{ '--year-color': entry.color }">
        <span class="tree-name" :style="{ paddingInlineStart: indentation }">{{ entry.year }}年</span>
        <span class="tree-bars" aria-hidden="true"><span v-if="showBars" class="tree-track"><i :style="{ width: `${Math.abs(row.historical?.[entry.year]?.amount ?? 0) / maxAmount * 100}%` }" /></span></span>
        <span class="tree-number" :title="amountTitle(row.historical?.[entry.year])">{{ formatAmount(row.historical?.[entry.year] ? row.historical[entry.year].amount : 0) }}{{ row.historical?.[entry.year]?.missingAmountCount ? '*' : '' }}</span>
        <span class="tree-share">{{ showBars ? percent(row.historical?.[entry.year]?.share ?? 0) : '' }}</span>
      </div>
      <div v-if="expenses && compare" class="tree-grid tree-row tree-previous">
        <span class="tree-name" :style="{ paddingInlineStart: indentation }">{{ previousPeriod }}</span>
        <span class="tree-bars" aria-hidden="true">
          <span v-if="showBars" class="tree-track is-previous"><i :style="{ width: width(row, true) }"></i></span>
        </span>
        <span class="tree-number" :class="{ 'is-negative': row.previous?.amount < 0 }">{{ formatAmount(row.previous ? row.previous.amount : 0) }}</span>
        <span class="tree-number">{{ row.previous ? (row.previous.count == null ? '' : row.previous.count + '笔') : '0笔' }}</span>
        <span class="tree-share">{{ showBars ? percent(row.previous?.share) : '' }}</span>
      </div>
      <div v-if="expanded[depth] === row.id && hasChildren(row)" :id="nodeId(row)" class="tree-open">
        <CrmWorkbenchPersonalTree_web :rows="row.children" :previous-rows="row.previous?.children"
          :year-series="yearSeries.map(entry => ({ ...entry, rows: row.historical?.[entry.year]?.children || [] }))"
          :compare="compare" :previous-period="previousPeriod" :kind="kind" :expanded="expanded" :depth="depth + 1"
          @update:expanded="emit('update:expanded', $event)" />
        <div class="tree-grid tree-total">
          <span>下级合计</span><span></span>
          <strong class="tree-number">{{ channels ? channelQuantity(row) : formatAmount(row.amount) }}</strong>
          <span v-if="expenses" class="tree-number">{{ row.count == null ? '' : row.count + '笔' }}</span>
          <span v-else class="tree-share">{{ channels ? (row.count ? '100.0%' : '0.0%') : (row.share == null ? '' : row.amount > 0 ? '100.0%' : '0.0%') }}</span>
        </div>
      </div>
    </div>
    <p v-if="!depth && !rows.length && !expenses" class="tree-empty">{{ emptyLabel }}</p>
  </div>
</template>

<style scoped>
.tree-level { font-size: 12px; }
.tree-grid { display: grid; grid-template-columns: var(--personal-tree-columns, minmax(128px, 1.1fr) minmax(70px, 1.4fr) 82px 53px); align-items: center; gap: var(--personal-tree-gap, 6px); padding: 5px; }
.tree-level.is-channel { --personal-tree-columns: minmax(148px, 1.3fr) minmax(48px, 1fr) 102px 52px; }
.tree-level.is-expense { --personal-tree-columns: minmax(72px, 1.2fr) minmax(25px, 2fr) minmax(56px, max-content) 36px 41px; --personal-tree-gap: 4px; }
.is-channel .tree-grid { padding: 4px 6px; }
.is-expense .tree-grid { padding-block: 3px; }
.tree-head { position: sticky; top: 0; z-index: 1; min-height: 27px; font-size: 11px; color: #64748b; background: #f6f8fb; }
.tree-row { width: 100%; min-height: 29px; text-align: left; border: 0; color: #334155; background: transparent; font-size: 11px; line-height: 1.4; }
.is-channel .tree-row { min-height: 28px; font-size: 12px; }
.is-expense .tree-row { min-height: 23px; }
button.tree-row { cursor: pointer; }
button.tree-row:hover { background: #eef8f4; }
.tree-row.is-open, .is-channel button.tree-row:hover { background: #eff6ff; }
.tree-row.is-open { color: #184b9b; }
.is-channel .tree-row.is-open { color: #1d4ed8; box-shadow: inset 2px 0 #2563eb; }
.is-channel.is-child .tree-row.is-open { color: #087f5b; box-shadow: inset 2px 0 #14966d; background: #edf9f2; }
.tree-name, .tree-bars { display: flex; align-items: center; min-width: 0; gap: 4px; }
.tree-name > span { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tree-name svg { flex: none; rotate: -90deg; color: #2563eb; }
.is-open .tree-name svg { rotate: 0deg; }
.tree-bars { align-items: stretch; flex-direction: column; }
.tree-track { height: 7px; border-radius: 3px; background: #e8edf3; overflow: hidden; }
.tree-track i { display: block; height: 100%; border-radius: inherit; background: #2563eb; }
.is-child .tree-track i { background: #0d8170; }
.is-channel.is-child .tree-track i { background: #15966e; }
.tree-track.is-previous i { background: #b68b34; }
.tree-head > :nth-last-child(-n+2), .tree-number, .tree-share { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.tree-number small { display: block; margin-top: 2px; color: #927126; font-size: 10px; }
.tree-number strong { font-weight: 600; }
.is-negative, .tree-number small.is-negative { color: #dc2626; }
.tree-previous { color: #64748b; font-size: 11px; }
.tree-year { min-height: 22px; padding-block: 2px; color: var(--year-color); font-size: 10px; }
.tree-year .tree-track i { background: var(--year-color); }
.tree-year .tree-share { color: inherit; }
.tree-share { color: #2563eb; }
.is-child .tree-share { color: #087f5b; }
.is-expense .tree-share { color: #64748b; }
.tree-open { margin-inline-start: 5px; margin-bottom: 3px; border-inline-start: 2px solid #2563eb; }
.is-channel .tree-open { margin: 0; border-inline-start: 1px solid #d7eade; }
.tree-total { min-height: 26px; background: #f8fafc; color: #64748b; font-size: 10px; }
.is-channel .tree-total { background: #f9fcfa; font-size: 11px; }
.is-channel .tree-total > :first-child { padding-inline-start: 12px; }
.tree-empty { padding: 12px 0; color: #94a3b8; text-align: center; }
</style>
