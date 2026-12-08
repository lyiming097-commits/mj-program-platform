<script setup>
import WarehouseTime from '@/components/common/WarehouseTime.vue';
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';
defineProps({ rows: { type: Array, default: () => [] }, loading: Boolean, failed: Boolean,
  canRetry: Boolean, retryDisabled: Boolean, retryReason: String });
const emit = defineEmits(['retry']);
</script>

<template>
  <section class="wm-drawer-section wm-procurement-status" aria-label="同步状态">
    <div class="wm-procurement-status-heading">
      <h3>同步状态</h3>
      <WarehouseDisabledHint v-if="canRetry" :disabled="retryDisabled" :reason="retryReason">
        <button type="button" class="wm-secondary-button" :disabled="retryDisabled" @click="emit('retry')">重试同步</button>
      </WarehouseDisabledHint>
    </div>
    <article v-for="row in rows" :key="row.id" class="wm-procurement-status-row">
      <div class="wm-procurement-status-title"><strong>{{ row.companyName }}</strong><span>{{ row.enabled ? '已启用' : '已停用' }}</span></div>
      <p class="wm-procurement-ledger">采购账套：{{ row.ledgerName }}</p>
      <dl class="wm-procurement-facts">
        <div><dt>来源已同步</dt><dd>{{ row.sourceCounts?.ready || 0 }}</dd></div>
        <div><dt>来源阻断</dt><dd>{{ row.sourceCounts?.blocked || 0 }}</dd></div>
        <div><dt>回执待发送</dt><dd>{{ row.feedbackCounts?.pending || 0 }}</dd></div>
        <div><dt>回执失败</dt><dd>{{ row.feedbackCounts?.blocked || 0 }}</dd></div>
      </dl>
      <p class="wm-procurement-last">最近来源同步：<WarehouseTime :value="row.lastSuccessfulAt || ''" /></p>
      <p v-if="row.productionLastSuccessfulAt" class="wm-procurement-last">最近生产来源同步：<WarehouseTime :value="row.productionLastSuccessfulAt" /></p>
      <details v-if="row.error || row.issues?.length || row.feedbackIssues?.length" class="wm-procurement-issues">
        <summary>查看异常明细（{{ (row.issues?.length || 0) + (row.feedbackIssues?.length || 0) + (row.error ? 1 : 0) }}）</summary>
        <p v-if="row.error">{{ row.error }}</p>
        <ul v-if="row.issues?.length"><li v-for="issue in row.issues" :key="issue.orderId">{{ issue.number || issue.orderId }}：{{ issue.reason }}</li></ul>
        <ul v-if="row.feedbackIssues?.length"><li v-for="issue in row.feedbackIssues" :key="`${issue.kind}:${issue.key}`">回传 {{ issue.key }}：{{ issue.reason }}</li></ul>
      </details>
    </article>
    <p v-if="!loading && !failed && !rows.length" class="wm-procurement-status-empty">尚未配置采购对接。</p>
  </section>
</template>

<style scoped>
.wm-procurement-status {margin:0;padding:14px;}
.wm-procurement-status-heading,.wm-procurement-status-title {display:flex;align-items:center;justify-content:space-between;gap:7px;}
.wm-procurement-status-heading h3 {margin:0;}
.wm-procurement-status-row {min-width:0;margin-top:14px;padding-top:14px;border-top:1px solid var(--mj-border);overflow-wrap:anywhere;}
.wm-procurement-status-title strong {min-width:0;}
.wm-procurement-status-title span,.wm-procurement-last,.wm-procurement-ledger,.wm-procurement-status-empty {color:var(--mj-muted);font-size:12px;}
.wm-procurement-status-title span {flex-shrink:0;}
.wm-procurement-ledger,.wm-procurement-last {margin:7px 0;}
.wm-procurement-facts {display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:7px;margin:14px 0;}
.wm-procurement-facts dt {color:var(--mj-muted);font-size:12px;}
.wm-procurement-facts dd {margin:3px 0 0;font-size:16px;font-weight:600;font-variant-numeric:tabular-nums;}
.wm-procurement-issues {margin-top:7px;font-size:13px;line-height:1.6;}
.wm-procurement-issues summary {padding:7px 0;color:var(--mj-warning,#b45309);cursor:pointer;}
.wm-procurement-issues ul {padding-left:20px;}
</style>
