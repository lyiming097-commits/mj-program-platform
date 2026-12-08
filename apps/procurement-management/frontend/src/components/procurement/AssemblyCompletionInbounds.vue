<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { ref } from 'vue';
import { createWorkshopGateway } from '../../data/workshop-gateway.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

const props = defineProps({ task: Object, executions: Array, writable: Boolean });
const emit = defineEmits(['reload', 'busy-change', 'recover']);
const gateway = createWorkshopGateway(), busy = ref(''), error = ref('');
const labels = { queued: '等待下推', running: '正在下推', retry_wait: '等待重试', failed: '下推失败', succeeded: '已生成入库单' };
async function retry(row) {
  if (busy.value) return;
  busy.value = row.id; error.value = ''; emit('busy-change', true);
  try {
    await gateway.send(`tasks/${props.task.id}/assembly-completions/${row.registrationId}/retry-inbound`, { expectedVersion: Number(row.version) });
    emit('reload');
  } catch (cause) { error.value = cause.message || '重试失败，请刷新后核对。'; }
  finally { busy.value = ''; emit('busy-change', false); }
}
</script>
<template>
  <section v-if="executions.some(row=>row.completionInbounds?.length||row.pendingCompletionInbounds?.length)" class="pm-info-section" aria-label="人工装配入库单">
    <div class="pm-section-heading"><h4>人工装配入库单</h4><ProcurementDisabledHint :disabled="Boolean(busy)" reason="正在重试下推，请稍候。"><button class="pm-button pm-small" type="button" :disabled="Boolean(busy)" @click="emit('reload')">刷新入库状态</button></ProcurementDisabledHint></div>
    <template v-for="execution in executions" :key="execution.productId+execution.splitKey">
      <article v-for="row in execution.pendingCompletionInbounds||[]" :key="row.recordId" class="pm-info-section">
        <strong>{{execution.productName}} · 待补下推入库单</strong>
        <p>{{row.completedDate}} · 本批完成 {{ formatDecimal(row.quantity) }} {{execution.unit}} · {{row.workerName}}</p>
        <p class="pm-inline-warning">该批已登记装配完成，尚未生成入库单。</p>
        <button v-if="writable" class="pm-button pm-small pm-primary" type="button" @click="emit('recover',{...row,name:execution.productName,unit:execution.unit})">补下推入库单</button>
      </article>
      <article v-for="row in execution.completionInbounds||[]" :key="row.id" class="pm-info-section">
        <strong>{{row.warehouse.documentNumber||labels[row.status]||row.status}}</strong>
        <p>{{row.completedDate}} · 本次完成 {{ formatDecimal(row.quantity) }} · {{row.payload.companyName}} / {{row.payload.warehouseName}}</p>
        <p>{{labels[row.status]||row.status}}<template v-if="row.warehouse.status"> · {{row.warehouse.status}}</template> · 实际入库 {{ formatDecimal(row.warehouse.postedQuantity ?? '0') }}</p>
        <p v-if="row.warehouse.productionTaskNumber">生产完工入库 · 生产来源 {{row.warehouse.productionTaskNumber}}</p>
        <p v-if="row.error" class="pm-inline-warning" role="alert">{{row.error}}</p>
        <ProcurementDisabledHint v-if="row.status==='failed'&&writable" :disabled="Boolean(busy)" reason="正在重试下推，请稍候。"><button class="pm-button pm-small" type="button" :disabled="Boolean(busy)" @click="retry(row)">{{busy===row.id?'正在重试…':'重试下推'}}</button></ProcurementDisabledHint>
      </article>
    </template>
    <p v-if="error" class="pm-inline-warning" role="alert">{{error}}</p>
  </section>
</template>
