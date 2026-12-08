<script setup>
defineProps({
  label: { type: String, required: true },
  value: { type: Object, required: true },
  caption: { type: String, default: '信息完善度' },
  unit: { type: String, default: '项' },
  description: { type: String, default: '不含附件' },
});
</script>

<template>
  <span class="crm-info-completeness" :aria-label="`${label}信息完善度 ${value.percent}%`" :title="`已填写 ${value.filled} / ${value.total} ${unit}，${description}`">
    {{ caption }} <strong>{{ value.percent }}%</strong>
  </span>
</template>

<style scoped>
.crm-info-completeness { display:inline-flex; flex:0 0 auto; align-items:center; gap:4px; padding:3px 8px; border-radius:6px; background:var(--mj-primary-soft, #eff6ff); color:var(--mj-primary, #2563eb); font-size:12px; line-height:18px; white-space:nowrap; }
.crm-info-completeness strong { font-weight:600; font-variant-numeric:tabular-nums; }
</style>
