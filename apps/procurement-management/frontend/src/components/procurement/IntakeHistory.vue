<script setup>
defineProps({ history: { type: Array, default: () => [] } });
const labels = { pending: '待审批', approved: '审批通过', returned: '退回修改', invalidated: '审批已失效' };
</script>
<template>
  <details class="pm-intake-card pm-intake-history"><summary>审批记录（{{ history.length }}）</summary>
    <p v-if="!history.length" class="pm-muted">暂无审批记录</p>
    <article v-for="review in history" :key="review.id"><strong>第 {{ review.round }} 轮 · {{ labels[review.status] || review.status }}</strong><small>{{ review.by || '待审批' }} {{ review.at ? new Date(review.at).toLocaleString('zh-CN', { hour12: false }) : '' }}</small><p v-if="review.note">{{ review.note }}</p><p v-if="review.invalidationReason">失效原因：{{ review.invalidationReason }}</p><ul v-if="review.assignments.length"><li v-for="row in review.assignments" :key="row.productId">{{ row.product }} · {{ row.series }} → {{ row.purchaser }}</li></ul></article>
  </details>
</template>
