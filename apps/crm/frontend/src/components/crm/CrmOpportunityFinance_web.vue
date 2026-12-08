<script setup>
import { computed } from 'vue';
import { ChevronDown } from '@lucide/vue';
import { mallOpportunityQuotationAmount } from './mall-opportunity-amounts_web.js';

const props = defineProps({
  metrics: { type: Object, default: null },
  stageConfig: { type: Object, default: null },
  boardAmount: [Number, String],
  projectTotal: [Number, String],
});
const emit = defineEmits(['edit']);
const amountFormatter = new Intl.NumberFormat('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const number = value => value === null || value === undefined || value === '' ? null
  : typeof value === 'boolean' || !Number.isFinite(Number(value)) ? null : Number(value);
const format = (value, percentage = false) => value === null ? '—' : `${amountFormatter.format(value)}${percentage ? '%' : ''}`;
const quotedAmount = computed(() => props.stageConfig ? mallOpportunityQuotationAmount(props.metrics) : number(props.metrics?.expectedOrderTotal ?? props.metrics?.salespersonQuoteTotal));
const contractAmount = computed(() => props.stageConfig?.lead ? number(props.boardAmount) : quotedAmount.value);
const label = computed(() => props.stageConfig?.amount || '合同金额');
const showAmountDetails = computed(() => !props.stageConfig || !props.stageConfig.lead && quotedAmount.value > 0);
const showCommission = computed(() => !props.stageConfig || !props.stageConfig.lead && quotedAmount.value > 0);
const amountRows = computed(() => [
  { key: 'ownProductAmount', label: '自有产品金额' },
  { key: 'cooperativeProductAmount', label: '合作产品金额' },
  { key: 'grossProfit', label: '毛利润', profit: true },
  { key: 'grossMarginRate', label: '毛利率', profit: true, percentage: true },
].map(row => ({ ...row, value: number(props.metrics?.[row.key]) })));
// These additional financial sources have not been connected to CRM yet.
// Keep them empty; quote gross profit is not sales-company profit or commission.
const companyRows = computed(() => [
  { key: 'auxiliaryFeeTotal', label: '辅助费用', value: number(props.metrics?.auxiliaryFeeTotal) },
  { key: 'cooperationFee', label: '合作费用', value: null },
  { key: 'companyGrossProfit', label: '销售公司毛利润', value: null },
  { key: 'companyGrossMarginRate', label: '销售公司毛利率', value: null },
]);
const commissionRows = [
  { key: 'salesCommission', label: '销售额提成' },
  { key: 'ownProductCommission', label: '自有产品提成' },
  { key: 'netProfitCommission', label: '净利润提成（估算）' },
];
function valueClass(row) {
  if (row.value === null) return 'text-slate-400';
  if (row.profit) return row.value < 0 ? 'text-red-600' : 'text-emerald-600';
  return 'text-slate-700';
}
</script>

<template>
  <section aria-label="商机财务信息" class="min-w-0 space-y-1 text-[12px]">
    <div v-if="!showAmountDetails" class="flex min-h-7 items-center justify-between gap-2" :aria-label="label">
      <span class="font-medium text-gray-500">{{ label }}</span>
      <strong data-finance-field="contractAmount" class="min-w-0 break-all text-right font-mono text-[17px] font-extrabold text-blue-600 tabular-nums">{{ contractAmount === null ? '' : format(contractAmount) }}</strong>
    </div>
    <details v-else class="group/amount min-w-0" data-finance-details="amount" @dblclick.stop>
      <summary :aria-label="`${label}明细`" title="展开或收起金额明细"
        class="flex min-h-7 cursor-pointer list-none items-center justify-between gap-2 rounded text-gray-500 outline-none hover:bg-blue-50/70 focus-visible:ring-2 focus-visible:ring-blue-400 [&::-webkit-details-marker]:hidden"
        @pointerdown.stop @pointerup.stop @mousedown.stop @mouseup.stop @click.stop @keydown.stop>
        <span class="inline-flex shrink-0 items-center gap-1 font-medium">{{ label }}<ChevronDown aria-hidden="true" class="h-3.5 w-3.5 text-gray-400 transition-transform group-open/amount:rotate-180" /></span>
        <strong data-finance-field="contractAmount" class="min-w-0 break-all text-right font-mono text-[17px] font-extrabold text-blue-600 tabular-nums">{{ format(contractAmount) }}</strong>
      </summary>
      <dl class="mt-1 space-y-1 pb-1" aria-label="金额明细">
        <div v-if="stageConfig?.total" data-finance-field="projectTotalAmount" class="flex min-h-5 items-start justify-between gap-2">
          <dt class="shrink-0 font-medium text-gray-400">项目总金额</dt>
          <dd><button type="button" class="font-mono font-semibold text-blue-700 hover:underline" title="填写项目总金额" @pointerdown.stop @click.stop="emit('edit', $event)">
            {{ Number(projectTotal) > 0 ? format(number(projectTotal)) : '待填写' }}
          </button></dd>
        </div>
        <div v-for="row in amountRows" :key="row.key" :data-finance-field="row.key" class="flex min-h-5 items-start justify-between gap-2">
          <dt class="shrink-0 font-medium text-gray-400">{{ row.label }}</dt>
          <dd class="min-w-0 break-all text-right font-mono text-[13px] font-bold tabular-nums" :class="valueClass(row)">{{ format(row.value, row.percentage) }}</dd>
        </div>
      </dl>
      <dl aria-label="费用与销售公司利润" class="space-y-1 pb-1">
        <div v-for="row in companyRows" :key="row.key" :data-finance-field="row.key" class="flex min-h-5 items-start justify-between gap-2">
          <dt class="shrink-0 font-medium text-gray-400">{{ row.label }}</dt>
          <dd class="min-w-0 break-all text-right font-mono text-[13px] font-bold tabular-nums" :class="valueClass(row)"
            :aria-label="row.value === null ? `${row.label}暂无数据` : undefined">{{ row.value === null ? '' : format(row.value) }}</dd>
        </div>
      </dl>
    </details>
    <div v-if="stageConfig && !stageConfig.lead && !showCommission" class="flex min-h-7 items-center justify-between gap-2 text-slate-400" aria-disabled="true" title="完成方案报价后显示">销售提成</div>
    <details v-if="showCommission" class="group/commission min-w-0" data-finance-details="commission" @dblclick.stop>
      <summary aria-label="销售提成明细" title="展开或收起销售提成"
        class="flex min-h-7 cursor-pointer list-none items-center justify-between gap-2 rounded font-medium text-gray-500 outline-none hover:bg-blue-50/70 focus-visible:ring-2 focus-visible:ring-blue-400 [&::-webkit-details-marker]:hidden"
        @pointerdown.stop @pointerup.stop @mousedown.stop @mouseup.stop @click.stop @keydown.stop>
        <span class="inline-flex items-center gap-1">销售提成<ChevronDown aria-hidden="true" class="h-3.5 w-3.5 text-gray-400 transition-transform group-open/commission:rotate-180" /></span>
        <span data-finance-field="commissionTotal" :aria-label="metrics?.specialPricing ? '特价提成待确认' : '销售提成暂无数据'">{{ metrics?.specialPricing ? '特价提成待确认' : '' }}</span>
      </summary>
      <dl class="mt-1 space-y-1 pb-1" aria-label="销售提成明细项目">
        <div v-for="row in commissionRows" :key="row.key" :data-finance-field="row.key" class="flex min-h-5 items-start justify-between gap-2">
          <dt class="shrink-0 font-medium text-gray-400">{{ row.label }}</dt>
          <dd :aria-label="`${row.label}暂无数据`" />
        </div>
      </dl>
    </details>
  </section>
</template>
