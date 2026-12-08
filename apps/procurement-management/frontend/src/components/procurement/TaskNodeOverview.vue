<script setup>
import StatusBadge from './StatusBadge.vue';

defineProps({
  node: { type: Object, required: true },
  summary: { type: Object, default: () => ({}) },
});

const labels = {
  completed: '已完成',
  processing: '处理中',
  pending: '待处理',
  not_reached: '未到节点',
  blocked: '受阻',
};

function display(value) {
  if (value === null || value === undefined || value === '') return '待回传';
  if (Array.isArray(value)) return value.length ? value.map(display).join('、') : '暂无记录';
  if (typeof value === 'object') return value.name || value.label || JSON.stringify(value);
  return String(value);
}
</script>

<template>
  <section class="pm-info-section pm-node-overview" aria-label="节点概览">
    <div class="pm-section-heading">
      <div>
        <h3>{{ node.label }}</h3>
        <p class="pm-muted">{{ node.role }} · {{ node.requirement }}</p>
      </div>
      <StatusBadge :value="labels[node.status] || node.status" />
    </div>
    <p v-if="!node.capabilities?.canView" class="pm-inline-warning" role="alert">当前角色无权查看该节点。</p>
    <dl v-else class="pm-fields-grid">
      <div data-overview-field="purchase-order"><dt>采购单编号</dt><dd>{{ display(summary.purchaseOrderNumber) }}</dd></div>
      <div><dt>节点负责人</dt><dd>{{ display(node.owner) }}</dd></div>
      <div><dt>当前阶段</dt><dd>{{ display(summary.currentStage) }}</dd></div>
      <div><dt>完成进度</dt><dd>{{ Number(node.percent || 0) }}%</dd></div>
      <div data-overview-field="permission"><dt>权限</dt><dd>{{ node.capabilities?.canEdit ? '当前角色可编辑' : '仅可查看' }}</dd></div>
      <div v-for="field in node.fields || []" :key="field.key">
        <dt>{{ field.label }}</dt>
        <dd>{{ display(field.value) }}</dd>
      </div>
    </dl>
  </section>
</template>
