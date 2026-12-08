<script setup>
import { executionModeLabel } from '../../domain/direct-purchase.js';
import { computed } from 'vue';
import DataTable from './DataTable.vue';
import TaskReceiptProducts from './TaskReceiptProducts.vue';
import { reviewStatus } from '../../domain/selectors.js';
import { formatDecimal } from '../../domain/stock-quantity.js';
const props = defineProps({ task: Object, state: Object, detail: Object, nodeId: String });
const direct = computed(() => props.task.executionMode === 'direct_purchase');
const metadata = computed(() => [['需求类型',executionModeLabel(props.task.executionMode)],['任务来源', props.task.sourceType], ['来源单号', props.task.source?.number || props.task.number], ...(direct.value ? [['办理方式','辅料直接采购']] : [['客户', props.task.customer]]), ['业务员 / 需求人', props.task.source?.sales || props.task.requester], ['制单人', props.task.source?.maker || props.task.requester], [direct.value?'期望到货日期':'要求交期', props.task.due], [direct.value?'最早确认到货日期':'最早产品确认交期', props.task.confirmedDate || '未确认']]);
const columns = computed(() => [['executionLabel','办理类型',120],['code',direct.value?'物料编码':'产品代码',150],['name',direct.value?'辅料名称':'产品名称',210],['model','规格型号',180],['category','物料属性',110],['quantity','数量',100],['due',direct.value?'期望到货日期':'纳期',125],['requirement',direct.value?'备注':'定制内容',300]].map(([key,label,width]) => ({key,label,width})));
const products = computed(() => props.task.products.map(row => {
  const quantity = formatDecimal(row.quantity, '');
  return {...row,executionLabel:row.executionMode==='direct_purchase'?'直接采购':'产品执行',quantity:quantity ? `${quantity} ${row.unit || ''}`.trim() : '—'};
}));
const reviews = computed(() => props.detail?.taskFlow?.intakeReviews || []);
const status = computed(() => reviewStatus(props.task));
</script>
<template>
  <section class="pm-info-section" aria-label="来源任务单信息">
    <div class="pm-section-heading">
      <h3>来源任务单信息</h3>
    </div>
    <dl class="pm-fields-grid pm-intake-source-fields"><div v-for="[label,value] in metadata" :key="label"><dt>{{label}}</dt><dd>{{value || '未注明'}}</dd></div></dl>
    <DataTable :columns="columns" :rows="products" label="任务产品明细"/>
    <TaskReceiptProducts v-if="nodeId === 'pending'" :task="task" :state="state" />
    <p v-if="nodeId === 'pending' && status === 'pending'" class="pm-muted">接单审批通过后，有采购应用权限的人员可接收待办理的产品。</p>
  </section>
  <details v-if="reviews.length" class="pm-info-section" aria-label="审批历史记录" open>
    <summary>审批历史记录（{{reviews.length}}）</summary>
    <ol class="pm-activity"><li v-for="row in reviews" :key="row.id"><strong>第 {{row.roundNo}} 轮 · {{({pending:'待审批',approved:'已通过',returned:'已退回',invalidated:'已失效'})[row.status] || row.status}}</strong><p>{{row.reason || '无审批备注'}}</p><small>{{row.reviewerName || row.reviewerUserId || row.createdByUserId}} · {{row.reviewedAt || row.createdAt}}</small></li></ol>
  </details>
</template>
