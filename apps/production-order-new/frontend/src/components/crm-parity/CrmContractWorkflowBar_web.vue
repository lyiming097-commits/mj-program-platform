<script setup>
import { computed } from 'vue';
import { Check, Loader2 } from '@lucide/vue';
const props = defineProps({
  stageStates: { type: Object, default: () => ({}) },
  modelValue: { type: String, default: 'contract' },
  editing: Boolean,
  shipmentTotalQuantity: { type: [Number, String], default: 0 },
  shipmentShippedQuantity: { type: [Number, String], default: 0 },
  contractAmount: { type: [Number, String], default: 0 },
  invoiceAmount: { type: [Number, String], default: 0 },
  paymentAmount: { type: [Number, String], default: 0 },
  expenseAmount: { type: [Number, String], default: 0 },
  archiveBusy: Boolean,
});

const emit = defineEmits(['update:modelValue']);

const shipmentSummary = computed(() => {
  const total = normalizeQuantity(props.shipmentTotalQuantity);
  const shipped = Math.min(total, normalizeQuantity(props.shipmentShippedQuantity));
  return createProgressSummary({
    key: 'shipping',
    label: '发货',
    completedLabel: '已发',
    totalLabel: '未发',
    completedValue: shipped,
    totalValue: Math.max(0, Number((total - shipped).toFixed(3))),
    percentage: calculatePercentage(shipped, total),
    formatter: formatQuantity,
  });
});

const invoiceSummary = computed(() => createProgressSummary({
  key: 'invoice',
  label: '开票',
  completedLabel: '已开票',
  totalLabel: '合同总金额',
  completedValue: normalizeAmount(props.invoiceAmount),
  totalValue: normalizeAmount(props.contractAmount),
  percentage: calculatePercentage(props.invoiceAmount, props.contractAmount),
  formatter: formatAmount,
}));

const paymentSummary = computed(() => createProgressSummary({
  key: 'payment',
  label: '收款',
  completedLabel: '已收款',
  totalLabel: '合同总金额',
  completedValue: normalizeAmount(props.paymentAmount),
  totalValue: normalizeAmount(props.contractAmount),
  percentage: calculatePercentage(props.paymentAmount, props.contractAmount),
  formatter: formatAmount,
}));

const expenseSummary = computed(() => {
  const amountText = formatAmount(props.expenseAmount);
  return {
    dataField: 'orders.expense.amount-summary',
    primaryText: amountText,
    percentageText: '',
    ariaLabel: `费用金额 ${amountText}`,
  };
});

const stageStatus = { pending: '待办 · 未开始', current: '进行中', completed: '已完成' };

function stageCard(key, label, summary) {
  const state = props.stageStates[key] || 'pending';
  return { key, label, summary, state, status: stageStatus[state], disabled: props.editing };
}

const steps = computed(() => [
  stageCard('application', '订单申请'),
  stageCard('contract', '订单确认'),
  stageCard('agreements', '合同录入'),
  stageCard('split', '拆单'),
  stageCard('design', '设计定制'),
  stageCard('procurement', '采购备料'),
  stageCard('production', '计划生产'),
  stageCard('shipping', '发货', shipmentSummary.value),
  stageCard('invoice', '开票', invoiceSummary.value),
  stageCard('payment', '收款', paymentSummary.value),
  stageCard('expense', '费用登记', expenseSummary.value),
]);

const archiveStep = computed(() => ({
  ...stageCard('archive', '归档'),
  disabled: props.editing || props.archiveBusy,
}));

const stageGroups = [
  { key: 'application', label: '订单申请', steps: ['application'] },
  { key: 'entry', label: '订单确认', steps: ['contract'] },
  { key: 'contract-split', label: '订单确认后的拆单主线与独立合同录入', steps: ['agreements', 'split'], terminalBranch: true },
  { key: 'design', label: '设计定制', steps: ['design'], raisedMain: true, raisedStart: true },
  { key: 'procurement', label: '采购备料', steps: ['procurement'], raisedMain: true, designJoin: true },
  { key: 'production', label: '计划生产', steps: ['production'], raisedMain: true },
  { key: 'fulfillment', label: '发货、开票、收款、费用登记', steps: ['shipping', 'invoice', 'payment', 'expense'], raisedEnd: true },
];
const workflowGroups = computed(() => stageGroups.map(group => ({
  ...group,
  parallel: !group.terminalBranch && (group.steps?.length || 0) > 1,
  items: (group.steps || []).map(key => steps.value.find(step => step.key === key)),
})));

function selectStep(step) {
  if (step.disabled) return;
  emit('update:modelValue', step.key);
}

function normalizeQuantity(value) {
  const parsedValue = Number(value);
  return Number.isFinite(parsedValue) ? Math.max(0, parsedValue) : 0;
}

function normalizeAmount(value) {
  return normalizeQuantity(value);
}

function calculatePercentage(completedValue, totalValue) {
  const total = normalizeAmount(totalValue);
  return total > 0
    ? Math.min(100, (normalizeAmount(completedValue) / total) * 100)
    : 0;
}

function formatQuantity(value) {
  return Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 3 });
}

function formatAmount(value) {
  return `¥${normalizeAmount(value).toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatPercentage(value) {
  return `${normalizeAmount(value).toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}%`;
}

function createProgressSummary({
  key,
  label,
  completedLabel,
  totalLabel,
  completedValue,
  totalValue,
  percentage,
  formatter,
}) {
  const completedText = formatter(completedValue);
  const totalText = formatter(totalValue);
  const percentageText = `（${formatPercentage(percentage)}）`;

  return {
    dataField: `orders.${key}.progress-summary`,
    primaryText: `${completedText}/${totalText}`,
    percentageText,
    ariaLabel: `${label}进度，${completedLabel} ${completedText}，${totalLabel} ${totalText}，完成 ${formatPercentage(percentage)}`,
  };
}
</script>

<template>
  <section class="contract-workflow" aria-label="订单业务状态">
    <header class="contract-workflow__header">
      <h3 class="contract-workflow__title">订单阶段</h3>
    </header>

    <div class="contract-workflow__scroll" role="region" aria-label="订单阶段流程图" tabindex="0">
    <div class="contract-workflow__track" role="tablist" aria-label="订单业务入口">
      <div class="contract-workflow__tabs">
        <div
          v-for="(group, groupIndex) in workflowGroups"
          :key="group.key"
          class="contract-workflow__group"
          :class="{ 'contract-workflow__group--parallel': group.parallel, 'contract-workflow__group--terminal-branch': group.terminalBranch, 'contract-workflow__group--fulfillment': group.key === 'fulfillment', 'contract-workflow__group--raised': group.raisedMain, 'contract-workflow__group--raised-start': group.raisedStart, 'contract-workflow__group--raised-end': group.raisedEnd, 'contract-workflow__group--design-join': group.designJoin }"
          :style="{ '--workflow-group-column': groupIndex + 1 }"
          :data-workflow-group="group.key"
          role="group"
          :aria-label="group.label"
        >
          <div class="contract-workflow__group-items" :style="group.parallel ? { '--workflow-branch-count': group.items.length } : undefined">
            <span v-if="group.key !== 'application'" class="contract-workflow__connector" data-workflow-connector="incoming" aria-hidden="true">
              <svg v-if="group.raisedStart || group.raisedEnd || group.designJoin" viewBox="0 0 100 100" preserveAspectRatio="none" focusable="false">
                <path :d="group.raisedStart ? 'M 0 100 H 50 V 0 H 100' : 'M 0 0 H 50 V 100 H 100'" vector-effect="non-scaling-stroke" />
              </svg>
            </span>
            <template v-if="group.parallel">
              <span class="contract-workflow__branch contract-workflow__branch--fork" data-workflow-connector="fork" aria-hidden="true" />
              <span class="contract-workflow__branch contract-workflow__branch--join" data-workflow-connector="join" aria-hidden="true" />
            </template>
            <span v-if="group.terminalBranch" class="contract-workflow__review-contract-route" data-workflow-connector="review-contract" aria-hidden="true">
              <svg viewBox="0 0 100 100" preserveAspectRatio="none" focusable="false">
                <path d="M 0 100 H 50 V 0 H 100" vector-effect="non-scaling-stroke" />
              </svg>
            </span>
            <div v-if="group.pendingLabel" class="contract-workflow__placeholder" :data-workflow-stage="group.key">
              <span class="contract-workflow__label">{{ group.pendingLabel }}</span>
              <span class="contract-workflow__empty-status">暂无记录</span>
            </div>
            <div v-for="step in group.items" :key="step.key" class="contract-workflow__stage" :class="{ 'contract-workflow__stage--selected': modelValue === step.key }" :data-workflow-stage="step.key">
              <div
                class="contract-workflow__stage-content"
                :role="step.summary ? 'region' : undefined"
                :aria-label="step.summary ? `订单${step.label}进度` : undefined"
              >
                <button
                  type="button"
                  role="tab"
                  class="contract-workflow__step"
                  :class="[`contract-workflow__step--${step.state}`, { 'contract-workflow__step--selected': modelValue === step.key }]"
                  :aria-selected="modelValue === step.key"
                  :aria-disabled="step.disabled"
                  :aria-label="step.label"
                  :aria-describedby="step.status ? `order-workflow-${step.key}-status` : undefined"
                  :data-workflow-state="step.state"
                  :disabled="step.disabled"
                  @click="selectStep(step)"
                >
                  <span class="contract-workflow__step-heading">
                    <span class="contract-workflow__node" aria-hidden="true">
                      <Check v-if="step.state === 'completed'" class="h-2.5 w-2.5" :stroke-width="3" />
                      <span v-else class="h-1 w-1 rounded-full bg-current" />
                    </span>
                    <span class="contract-workflow__label">{{ step.label }}</span>
                  </span>
                  <span v-if="step.status" :id="`order-workflow-${step.key}-status`" class="contract-workflow__status sr-only">{{ step.status }}</span>
                  <output v-if="step.summary" class="contract-workflow__progress-summary" :data-ai-field="step.summary.dataField" :aria-label="step.summary.ariaLabel">
                    <span class="contract-workflow__progress-primary">{{ step.summary.primaryText }}</span>
                    <span v-if="step.summary.percentageText" class="contract-workflow__progress-percentage">{{ step.summary.percentageText }}</span>
                  </output>
                </button>
              </div>
            </div>
          </div>
        </div>
        <!-- Direct procurement bypasses design and joins its incoming line in the gap. -->
        <span class="contract-workflow__procurement-route" data-workflow-connector="split-procurement" aria-hidden="true">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" focusable="false">
            <path d="M 0 100 H 100 V 0" vector-effect="non-scaling-stroke" />
          </svg>
          <span class="contract-workflow__procurement-end" data-workflow-connector="split-procurement-end" />
        </span>
        <!-- The stock route shares the stage grid, so its ends stay attached as columns resize. -->
        <span class="contract-workflow__stock-route" data-workflow-connector="stock-shipping" aria-hidden="true">
          <span class="contract-workflow__stock-origin" data-workflow-connector="stock-origin" />
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" focusable="false">
            <path d="M 0 0 V 100 H 100 V 0" vector-effect="non-scaling-stroke" />
          </svg>
          <span class="contract-workflow__stock-label">库存直发</span>
        </span>
      </div>
      <div class="contract-workflow__group" data-workflow-group="archive" role="group" aria-label="归档">
        <div class="contract-workflow__group-items">
          <span class="contract-workflow__connector" data-workflow-connector="incoming" aria-hidden="true" />
          <div class="contract-workflow__stage" data-workflow-stage="archive">
            <button
              type="button"
              class="contract-workflow__step"
              :class="[`contract-workflow__step--${archiveStep.state}`, { 'contract-workflow__step--selected': modelValue === 'archive' }]"
              role="tab"
              :aria-selected="modelValue === 'archive'"
              :data-workflow-state="archiveStep.state"
              :aria-disabled="archiveStep.disabled"
              aria-label="归档"
              aria-describedby="order-workflow-archive-status"
              title="归档"
              data-ai-action="sales-order.archive.view"
              :disabled="archiveStep.disabled"
              @click="selectStep(archiveStep)"
            >
              <span class="contract-workflow__step-heading">
                <span class="contract-workflow__node" aria-hidden="true">
                  <Loader2 v-if="archiveBusy" class="h-2.5 w-2.5 animate-spin" :stroke-width="3" />
                  <Check v-else-if="archiveStep.state === 'completed'" class="h-2.5 w-2.5" :stroke-width="3" />
                  <span v-else class="h-1 w-1 rounded-full bg-current" />
                </span>
                <span class="contract-workflow__label">{{ archiveStep.label }}</span>
              </span>
              <span id="order-workflow-archive-status" class="contract-workflow__status sr-only" aria-live="polite">{{ archiveStep.status }}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
    </div>
  </section>
</template>

<style scoped>
.contract-workflow {
  --workflow-border: #dbe3ee;
  --workflow-muted: #94a3b8;
  --workflow-primary: #2563eb;
  --workflow-success: #16a34a;
  --workflow-surface: #fff;
  --workflow-selected: #eff6ff;
  --workflow-selected-border: #93c5fd;
  --workflow-hover: #f8fafc;
  --workflow-selected-hover: #dbeafe;
  border: 1px solid var(--workflow-border);
  border-radius: 8px;
  background: var(--workflow-surface);
  --workflow-gap: 12px;
  --workflow-branch-arm: 8px;
  --workflow-branch-gap: 8px;
  --workflow-card-height: 52px;
  --workflow-summary-height: 56px;
  --workflow-card-min-width: 96px;
  --workflow-branch-min-width: calc(var(--workflow-card-min-width) + 2 * var(--workflow-branch-arm));
  --workflow-fulfillment-min-width: 176px;
  --workflow-archive-width: 72px;
  --workflow-card-padding: 8px;
  --workflow-heading-gap: 6px;
  --workflow-label-size: 13px;
  --workflow-summary-size: 12px;
  --workflow-stock-start-column: 4;
  --workflow-stock-end-column: 7;
  --workflow-lane-offset: 40px;
  --workflow-design-lane-offset: calc(var(--workflow-lane-offset) / 2);
  --workflow-line: #cbd5e1;
  --workflow-node-size: 16px;
  padding: 8px 12px;
}

.contract-workflow__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.contract-workflow__title {
  color: #334155;
  font-size: 13px;
  font-weight: 700;
}

.contract-workflow__track {
  display: grid;
  min-width: calc(5 * var(--workflow-card-min-width) + var(--workflow-branch-min-width) + var(--workflow-fulfillment-min-width) + var(--workflow-archive-width) + 7 * var(--workflow-gap));
  grid-template-columns: minmax(0, 1fr) var(--workflow-archive-width);
  gap: var(--workflow-gap);
}

.contract-workflow__scroll {
  overflow-x: auto;
  margin-top: 4px;
  padding: 4px;
  scrollbar-width: thin;
  scrollbar-color: var(--workflow-border) transparent;
}

.contract-workflow__scroll:focus-visible {
  outline: 2px solid var(--workflow-primary);
  outline-offset: 2px;
}

.contract-workflow__tabs {
  display: grid;
  grid-row: 1;
  grid-column: 1;
  min-width: 0;
  grid-template-columns: repeat(2, minmax(var(--workflow-card-min-width), 1fr)) minmax(var(--workflow-branch-min-width), 1.15fr) repeat(3, minmax(var(--workflow-card-min-width), 1fr)) minmax(var(--workflow-fulfillment-min-width), 1.6fr);
  gap: var(--workflow-gap);
}

.contract-workflow__group {
  display: grid;
  grid-row: 1;
  grid-column: var(--workflow-group-column, auto);
  grid-template-rows: minmax(0, 1fr) var(--workflow-card-height) minmax(0, 1fr);
  min-width: 0;
}

.contract-workflow__track > .contract-workflow__group {
  grid-column: 2;
}

.contract-workflow__stock-route {
  position: relative;
  grid-row: 1;
  grid-column: var(--workflow-stock-start-column) / var(--workflow-stock-end-column);
  align-self: center;
  top: calc(var(--workflow-lane-offset) / 2);
  height: var(--workflow-lane-offset);
  margin-right: calc(-0.5 * var(--workflow-gap));
  margin-left: calc(-1 * var(--workflow-gap));
  pointer-events: none;
}

.contract-workflow__procurement-route {
  position: relative;
  grid-row: 1;
  grid-column: var(--workflow-stock-start-column);
  align-self: center;
  top: calc(-1 * var(--workflow-lane-offset) + var(--workflow-design-lane-offset) / 2);
  height: var(--workflow-design-lane-offset);
  margin-inline: calc(-1 * var(--workflow-gap));
  pointer-events: none;
}

.contract-workflow__procurement-route svg {
  position: absolute;
  inset-block: 0;
  left: calc(0.5 * var(--workflow-gap));
  width: calc(100% - var(--workflow-gap));
  height: 100%;
  overflow: visible;
  fill: none;
  stroke: var(--workflow-line);
  stroke-width: 1;
}

.contract-workflow__procurement-end {
  position: absolute;
  top: 0;
  right: 0;
  width: calc(0.5 * var(--workflow-gap));
  border-top: 1px solid var(--workflow-line);
}

.contract-workflow__stock-route svg {
  position: absolute;
  inset-block: 0;
  left: calc(0.5 * var(--workflow-gap));
  display: block;
  width: calc(100% - 0.5 * var(--workflow-gap));
  height: 100%;
  overflow: visible;
  fill: none;
  stroke: var(--workflow-line);
  stroke-width: 1;
}

.contract-workflow__stock-origin {
  position: absolute;
  top: 0;
  left: 0;
  width: calc(0.5 * var(--workflow-gap));
  border-top: 1px solid var(--workflow-line);
}

.contract-workflow__stock-label {
  position: absolute;
  bottom: 0;
  left: 50%;
  transform: translate(-50%, 50%);
  padding-inline: 6px;
  background: var(--workflow-surface);
  color: #64748b;
  font-size: var(--workflow-summary-size);
  line-height: 16px;
  white-space: nowrap;
}

.contract-workflow__group-items {
  position: relative;
  display: grid;
  grid-row: 2;
  min-width: 0;
  align-self: center;
  grid-auto-rows: 1fr;
  gap: var(--workflow-branch-gap);
}

.contract-workflow__connector {
  position: absolute;
  top: 50%;
  left: calc(-1 * var(--workflow-gap));
  width: var(--workflow-gap);
  border-top: 1px solid var(--workflow-line);
  pointer-events: none;
}

.contract-workflow__connector::after {
  position: absolute;
  top: -3px;
  right: 1px;
  width: 5px;
  height: 5px;
  border-top: 1px solid var(--workflow-line);
  border-right: 1px solid var(--workflow-line);
  transform: rotate(45deg);
  content: '';
}

.contract-workflow__group--parallel .contract-workflow__group-items {
  grid-row: 1 / -1;
  padding-inline: var(--workflow-branch-arm);
}

.contract-workflow__group--terminal-branch .contract-workflow__group-items {
  grid-row: 1 / 3;
  align-self: end;
  grid-auto-rows: var(--workflow-card-height);
}

.contract-workflow__group--terminal-branch .contract-workflow__connector {
  top: calc(100% - var(--workflow-card-height) / 2);
}

/* Contract entry ends above the split card and only receives the review branch. */
.contract-workflow__review-contract-route {
  position: absolute;
  top: calc(var(--workflow-card-height) / 2);
  left: calc(-1 * var(--workflow-gap));
  width: var(--workflow-gap);
  height: calc(var(--workflow-card-height) + var(--workflow-branch-gap));
  pointer-events: none;
}

.contract-workflow__review-contract-route svg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  overflow: visible;
  fill: none;
  stroke: var(--workflow-line);
  stroke-width: 1;
}

.contract-workflow__review-contract-route::after {
  position: absolute;
  right: 1px;
  top: -2px;
  width: 5px;
  height: 5px;
  border-top: 1px solid var(--workflow-line);
  border-right: 1px solid var(--workflow-line);
  transform: rotate(45deg);
  content: '';
}

/* Procurement/production and stock keep equal offsets from the main axis. */
.contract-workflow__group--raised .contract-workflow__group-items {
  transform: translateY(calc(-1 * var(--workflow-lane-offset)));
}

/* Design and its bypass sit equally above/below the procurement centerline. */
.contract-workflow__group--raised-start .contract-workflow__group-items {
  transform: translateY(calc(-1 * var(--workflow-lane-offset) - var(--workflow-design-lane-offset)));
}

.contract-workflow__group--raised-start .contract-workflow__connector,
.contract-workflow__group--raised-end .contract-workflow__connector {
  height: var(--workflow-lane-offset);
  border-top: 0;
}

.contract-workflow__group--raised-start .contract-workflow__connector {
  height: calc(var(--workflow-lane-offset) + var(--workflow-design-lane-offset));
}

.contract-workflow__group--design-join .contract-workflow__connector {
  top: calc(50% - var(--workflow-design-lane-offset));
  height: var(--workflow-design-lane-offset);
  border-top: 0;
}

.contract-workflow__group--raised-end .contract-workflow__connector {
  top: calc(50% - var(--workflow-lane-offset));
}

.contract-workflow__group--raised-end .contract-workflow__connector::after,
.contract-workflow__group--design-join .contract-workflow__connector::after {
  top: calc(100% - 3px);
}

.contract-workflow__connector svg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  overflow: visible;
  fill: none;
  stroke: var(--workflow-line);
  stroke-width: 1;
}

/* Equal-height branch cards keep the fork and join attached to their centers. */
.contract-workflow__branch {
  position: absolute;
  inset-block: calc((100% - (var(--workflow-branch-count) - 1) * var(--workflow-branch-gap)) / var(--workflow-branch-count) / 2);
  width: var(--workflow-branch-arm);
  pointer-events: none;
}

.contract-workflow__branch--fork {
  left: 0;
  border-left: 1px solid var(--workflow-line);
}

.contract-workflow__branch--join {
  right: 0;
  border-right: 1px solid var(--workflow-line);
}

.contract-workflow__group--parallel .contract-workflow__stage::before,
.contract-workflow__group--parallel .contract-workflow__stage::after {
  position: absolute;
  top: 50%;
  width: var(--workflow-branch-arm);
  border-top: 1px solid var(--workflow-line);
  pointer-events: none;
  content: '';
}

.contract-workflow__group--parallel .contract-workflow__stage::before {
  right: 100%;
}

.contract-workflow__group--parallel .contract-workflow__stage::after {
  left: 100%;
}

.contract-workflow__placeholder,
.contract-workflow__stage {
  position: relative;
  display: flex;
  min-width: 0;
  min-height: var(--workflow-card-height);
  flex-direction: column;
  align-items: center;
  justify-content: center;
}

.contract-workflow__placeholder {
  gap: 6px;
  border: 1px solid var(--workflow-border);
  border-radius: 8px;
  padding: var(--workflow-card-padding);
  background: var(--workflow-hover);
}

.contract-workflow__empty-status {
  color: var(--workflow-muted);
  font-size: var(--workflow-summary-size);
}

.contract-workflow__stage-content {
  display: flex;
  width: 100%;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  align-items: stretch;
}

.contract-workflow__step {
  position: relative;
  display: grid;
  width: 100%;
  min-width: 0;
  max-width: 100%;
  min-height: var(--workflow-card-height);
  flex: 1;
  place-items: center;
  align-content: center;
  gap: 4px;
  border: 1px solid var(--workflow-border);
  border-radius: 8px;
  padding: 6px var(--workflow-card-padding);
  background: var(--workflow-surface);
  color: #475569;
  cursor: pointer;
  transition: border-color 120ms ease, background-color 120ms ease, box-shadow 120ms ease;
}

.contract-workflow__step-heading {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--workflow-heading-gap);
  white-space: nowrap;
}

.contract-workflow__step:focus-visible {
  outline: 2px solid var(--workflow-primary);
  outline-offset: 2px;
}

.contract-workflow__step:not(:disabled):hover {
  border-color: var(--workflow-selected-border);
  background: var(--workflow-hover);
}

.contract-workflow__step--selected {
  border-color: var(--workflow-selected-border);
  background: var(--workflow-selected);
  box-shadow: 0 0 0 1px var(--workflow-selected);
}

.contract-workflow__step--selected:not(:disabled):hover {
  background: var(--workflow-selected-hover);
}

.contract-workflow__step:disabled {
  cursor: not-allowed;
}

.contract-workflow__group--fulfillment .contract-workflow__step {
  min-height: var(--workflow-summary-height);
}

.contract-workflow__group--fulfillment .contract-workflow__progress-summary {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 0 4px;
}

.contract-workflow__node {
  display: inline-flex;
  width: var(--workflow-node-size);
  height: var(--workflow-node-size);
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border: 1px solid #cbd5e1;
  border-radius: 50%;
  background: #fff;
  color: #fff;
  font-size: 10px;
  font-weight: 800;
}

.contract-workflow__label {
  color: #64748b;
  font-size: var(--workflow-label-size);
  font-weight: 700;
  line-height: 16px;
}

.contract-workflow__step--current .contract-workflow__node {
  border-color: var(--workflow-primary);
  color: var(--workflow-primary);
}

.contract-workflow__step--current .contract-workflow__label {
  color: #1d4ed8;
}

.contract-workflow__step--completed .contract-workflow__node {
  border-color: var(--workflow-success);
  background: var(--workflow-success);
}

.contract-workflow__step--completed .contract-workflow__label {
  color: #047857;
}

.contract-workflow__step--pending .contract-workflow__label {
  color: var(--workflow-muted);
}

.contract-workflow__step--pending .contract-workflow__node {
  color: #64748b;
}

.contract-workflow__progress-summary {
  display: grid;
  width: 100%;
  min-width: 0;
  max-width: 100%;
  margin-top: 0;
  color: #64748b;
  font-size: var(--workflow-summary-size);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  line-height: 14px;
  text-align: center;
}

.contract-workflow__progress-primary,
.contract-workflow__progress-percentage {
  display: block;
  min-width: 0;
  overflow-wrap: anywhere;
}

@media (max-width: 640px) {
  .contract-workflow {
    padding-inline: 10px;
  }

}
</style>
