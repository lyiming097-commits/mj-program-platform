<script setup>
defineProps({
  number: { type: Number, required: true },
  title: { type: String, required: true },
  description: { type: String, required: true },
  issues: { type: Array, required: true },
});
</script>

<template>
  <summary class="contract-stage-summary" :aria-label="`第${number}阶段 ${title}`">
    <span class="contract-stage-heading">
      <strong>第{{ number }}阶段 · <span>{{ title }}</span></strong>
      <span class="contract-stage-badge" :class="{ 'has-issues': issues.length }" :title="issues.join('、')">
        {{ issues.length ? `待补 ${issues.length} 项` : '已填写' }}
      </span>
      <small>{{ description }}</small>
    </span>
    <span class="contract-stage-toggle" aria-hidden="true">
      <span>展开 ▾</span><span>收起 ▴</span>
    </span>
  </summary>
</template>

<style scoped>
.contract-stage-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 7px;
  min-height: 48px;
  padding: 6px 8px;
  border-radius: 4px;
  color: #1f2b3a;
  cursor: pointer;
}
.contract-stage-summary::-webkit-details-marker { display: none; }
.contract-stage-summary:hover { background: #f5f8fc; }
.contract-stage-summary:focus-visible { outline: 2px solid #2563c9; outline-offset: -2px; }
.contract-stage-heading { display: flex; min-width: 0; flex-wrap: wrap; align-items: center; gap: 2px 6px; }
.contract-stage-heading strong { font-size: 12px; }
.contract-stage-heading small { width: 100%; color: #596c81; font-size: 11px; }
.contract-stage-toggle { color: #596c81; font-size: 11px; white-space: nowrap; }
.contract-stage-toggle > span + span, details[open] > .contract-stage-summary .contract-stage-toggle > span:first-child { display: none; }
details[open] > .contract-stage-summary .contract-stage-toggle > span + span { display: inline; }
.contract-stage-badge { border-radius: 4px; padding: 1px 4px; background: #dcf5e9; color: #116345; font-size: 10px; font-weight: 650; }
.contract-stage-badge.has-issues { background: #ffebe5; color: #923728; }
</style>
