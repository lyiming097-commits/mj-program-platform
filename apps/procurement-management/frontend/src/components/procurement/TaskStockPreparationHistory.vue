<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import TaskFlowFiles from './TaskFlowFiles.vue';
import { formatStockQuantity } from '../../domain/stock-quantity.js';
import '../../styles/stock-call-form.css';
defineProps({ ui: Object, task: Object });
const emit = defineEmits(['action']);
const format = value => formatDecimal(value, '0', { grouped: true });
const actionLabels = { stock: '成品入库', finished: '成品采购', parts: '零部件采购', production: '车间生产' };
</script>
<template>
    <section v-if="ui.records.length" class="pm-stock-call-card pm-stock-call-history" aria-label="历史执行登记">
      <div class="pm-stock-call-heading">
        <h3>历史执行登记 <span>（{{ ui.records.length }}）</span></h3>
        <ProcurementDisabledHint :disabled="!ui.calls" reason="尚未登记成品入库，请先保存执行登记。">
          <button class="pm-link" type="button" :disabled="!ui.calls" @click="emit('action', 'urge', { taskId: task.id, nodeId: 'warehouse', productId: ui.form.row.product.id })">催仓库处理</button>
        </ProcurementDisabledHint>
      </div>
      <details>
        <summary>查看历史记录与附件</summary>
        <ol class="pm-stock-call-records">
          <li v-for="record in ui.records" :key="record.id">
            <div class="pm-stock-call-record-heading"><strong>{{ record.action === 'stock' && record.warehouseReservationKey ? '库存备料预留' : actionLabels[record.action] || record.action }} · {{ record.action === 'stock' ? formatStockQuantity(record.quantity) : format(record.quantity) }} {{ ui.form.row.unit }}</strong><button class="pm-link" type="button" @click="ui.edit(record)">编辑执行登记</button></div>
            <p class="pm-stock-call-help">{{ record.handlerName }} · {{ record.registeredDate }}</p>
            <p v-if="record.note" class="pm-stock-call-record-note">{{ record.note }}</p>
            <div v-if="record.action === 'stock' && !record.warehouseReservationKey" class="pm-toolbar">
              <button type="button" class="pm-button pm-small" @click="emit('action', 'finishedInboundDispatch', record)">{{ record.warehouseDispatch?.status === 'failed' ? '处理下推失败' : record.warehouseDispatch ? '查看下推状态' : '补推历史登记' }}</button>
              <span v-if="record.warehouseDispatch" class="pm-muted">{{ ({queued:'等待下推',running:'正在下推',retry_wait:'等待重试核对',failed:'下推失败',succeeded:'已下推'})[record.warehouseDispatch.status] }}<template v-if="record.warehouseDispatch.warehouse?.documentNumber"> · {{ record.warehouseDispatch.warehouse.documentNumber }} · {{ record.warehouseDispatch.warehouse.status }} · 实际入库 {{ formatStockQuantity(record.warehouseDispatch.warehouse.postedQuantity) }} {{ ui.form.row.unit }}</template></span>
            </div>
            <p v-if="record.warehouseDispatch?.error" class="pm-inline-warning" role="alert">{{ record.warehouseDispatch.error }}</p>
            <TaskFlowFiles :files="record.files" />
          </li>
        </ol>
      </details>
    </section>
</template>
