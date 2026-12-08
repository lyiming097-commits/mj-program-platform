<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { computed } from 'vue';
import { taskFinishedInbounds } from '../../domain/task-finished-inbounds.js';
import PreparationSection from './PreparationSection.vue';
import StatusBadge from './StatusBadge.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

const props = defineProps({ task: Object, detail: Object, productId: String, writable: Boolean, busy: Boolean, blockedReason: String });
const emit = defineEmits(['dispatch']);
const rows = computed(() => taskFinishedInbounds(props.task, props.detail, props.productId));
const quantity = (value, unit) => value == null ? '待回传'
  : `${formatDecimal(value)} ${unit}`;
const disabledReason = row => props.busy ? '正在办理操作，请稍候再试。'
  : !row.registration.warehouseDispatch && !props.writable ? props.blockedReason || '当前身份或任务状态不可下推仓库。' : '';
</script>

<template>
  <PreparationSection v-if="rows.length" class="pm-finished-inbound-records" label="成品入库记录">
    <template #heading><h3>成品入库记录 <span class="pm-finished-inbound-count">{{ rows.length }}</span></h3></template>
    <div class="pm-finished-inbound-columns" aria-hidden="true">
      <span>产品 / 编码</span><span>入库数量</span><span>目标仓库 / 仓储单号</span><span>办理状态</span><span>登记信息</span><span>操作</span>
    </div>
    <ul class="pm-finished-inbound-list" aria-label="成品入库记录列表">
      <li v-for="row in rows" :key="row.id" class="pm-finished-inbound-row">
        <div class="pm-finished-inbound-product">
          <strong>{{ row.product.name }}</strong><small>{{ row.product.code || '编码待核对' }}</small>
          <small v-if="row.parentName">所属产品：{{ row.parentName }}</small>
        </div>
        <div class="pm-finished-inbound-quantities">
          <span>登记 {{ quantity(row.registration.quantity, row.product.unit) }}</span>
          <span>实际入库 {{ quantity(row.postedQuantity, row.product.unit) }}</span>
          <small>未入库 {{ quantity(row.remainingQuantity, row.product.unit) }}</small>
        </div>
        <div class="pm-finished-inbound-warehouse">
          <span>{{ row.warehouseName || '尚未下推仓库' }}</span>
          <small v-if="row.companyName">{{ row.companyName }}</small>
          <small>{{ row.documentNumber || '尚未生成仓储单号' }}</small>
        </div>
        <div class="pm-finished-inbound-status">
          <StatusBadge :value="row.dispatchLabel" />
          <small v-if="row.warehouseStatus">仓储：{{ row.warehouseStatus }}</small>
        </div>
        <div class="pm-finished-inbound-registration">
          <span>{{ row.registration.registeredDate || '登记日期缺失' }}</span>
          <small>{{ row.registration.handlerName || '经办人待核对' }}</small>
        </div>
        <ProcurementDisabledHint class="pm-finished-inbound-action" :disabled="Boolean(disabledReason(row))" :reason="disabledReason(row)">
          <button type="button" class="pm-button pm-small" :disabled="Boolean(disabledReason(row))" @click="emit('dispatch', { registration: row.registration, product: row.product })">{{ row.registration.warehouseDispatch?.status === 'failed' ? '处理下推失败' : row.registration.warehouseDispatch ? '查看下推状态' : '补推历史登记' }}</button>
        </ProcurementDisabledHint>
        <p v-if="row.registration.note" class="pm-finished-inbound-note">说明：{{ row.registration.note }}</p>
        <p v-if="row.registration.warehouseDispatch?.error" class="pm-finished-inbound-error pm-inline-warning" role="alert">{{ row.registration.warehouseDispatch.error }}</p>
      </li>
    </ul>
  </PreparationSection>
</template>

<style scoped>
.pm-finished-inbound-records { container-type: inline-size; container-name: finished-inbounds; }
.pm-finished-inbound-count { margin-left: 4px; color: var(--mj-muted); font-size: 12px; font-weight: 500; }
.pm-finished-inbound-columns, .pm-finished-inbound-row {
  display: grid;
  grid-template-columns: minmax(0, 1.3fr) minmax(0, 1.2fr) minmax(0, 1.3fr) minmax(0, 1fr) minmax(0, 1fr) 112px;
  align-items: center; gap: 8px; padding: 8px;
}
.pm-finished-inbound-columns { margin-top: 8px; background: var(--mj-workspace); color: var(--mj-muted); font-size: 12px; }
.pm-finished-inbound-list { margin: 0; padding: 0; list-style: none; }
.pm-finished-inbound-row { min-height: 48px; border-bottom: 1px solid var(--mj-border); font-size: 13px; }
.pm-finished-inbound-row:last-child { border-bottom: 0; }
.pm-finished-inbound-row:hover { background: var(--mj-primary-soft); }
.pm-finished-inbound-row > * { min-width: 0; overflow-wrap: anywhere; }
.pm-finished-inbound-row > div { display: flex; flex-direction: column; align-items: flex-start; gap: 3px; }
.pm-finished-inbound-row small { color: var(--mj-muted); font-size: 12px; }
.pm-finished-inbound-quantities { font-variant-numeric: tabular-nums; }
.pm-finished-inbound-action { justify-self: start; white-space: nowrap; }
.pm-finished-inbound-note, .pm-finished-inbound-error { grid-column: 1 / -1; margin: 0; }
.pm-finished-inbound-note { color: var(--mj-muted); }
@container finished-inbounds (max-width: 760px) {
  .pm-finished-inbound-columns { display: none; }
  .pm-finished-inbound-row { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); grid-template-areas: 'product status' 'quantities warehouse' 'registration action'; }
  .pm-finished-inbound-product { grid-area: product; }
  .pm-finished-inbound-status { grid-area: status; }
  .pm-finished-inbound-quantities { grid-area: quantities; }
  .pm-finished-inbound-warehouse { grid-area: warehouse; }
  .pm-finished-inbound-registration { grid-area: registration; }
  .pm-finished-inbound-action { grid-area: action; }
}
</style>
