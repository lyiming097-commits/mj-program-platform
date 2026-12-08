<script setup>
import { computed } from 'vue';
import StatusBadge from './StatusBadge.vue';
import { money } from '../../domain/constants.js';

const props = defineProps({ purchase: { type: Object, required: true }, state: Object, defaultOpen: Boolean });
defineEmits(['original']);
const contracts = computed(() => props.purchase.server?.contracts || []);
const reviews = computed(() => props.purchase.server?.reviews || []);
const reviewLabels = { pending: '待审批', approved: '审批通过', returned: '审批退回', invalidated: '已失效' };
function person(id) {
  return props.state?.server?.people?.employees?.find(employee => employee.userId === id)?.name || id || '未记录';
}
function version(id) { return contracts.value.find(contract => contract.id === id)?.versionNo; }
function time(value) { return value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '未记录'; }
</script>

<template>
  <details v-if="contracts.length || reviews.length" class="pm-contract-fold pm-contract-records" :open="defaultOpen">
    <summary>合同版本与审批记录</summary>
    <section v-if="contracts.length" class="pm-info-section">
      <h3>合同版本</h3>
      <ol class="pm-activity">
        <li v-for="contract in contracts" :key="contract.id">
          <strong>V{{ contract.versionNo }} · {{ money(contract.totalAmount) }}</strong>
          <div v-if="contract.source==='supplier_upload'" class="pm-toolbar"><button type="button" class="pm-link" @click="$emit('original',contract,false)">查看 V{{contract.versionNo}} 原件</button><button type="button" class="pm-link" @click="$emit('original',contract,true)">下载原件</button></div>
          <small>{{ time(contract.createdAt) }} · {{ person(contract.createdByUserId) }}</small>
        </li>
      </ol>
    </section>
    <section v-if="reviews.length" class="pm-info-section">
      <h3>采购审批记录</h3>
      <ol class="pm-activity">
        <li v-for="review in reviews" :key="review.id">
          <strong>第 {{ review.roundNo }} 轮<template v-if="version(review.contractId)"> · 合同 V{{ version(review.contractId) }}</template> <StatusBadge :value="reviewLabels[review.status] || review.status" /></strong>
          <small>提交：{{ person(review.submittedByUserId) }} · {{ time(review.createdAt) }}</small>
          <small>审批人：{{ person(review.approverUserId) }}<template v-if="review.reviewedAt"> · {{ time(review.reviewedAt) }}</template></small>
          <p v-if="review.reason">审批意见：{{ review.reason }}</p>
        </li>
      </ol>
    </section>
  </details>
</template>
