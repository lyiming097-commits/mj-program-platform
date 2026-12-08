<script setup>
defineProps({ rows: { type: Array, default: () => [] } });
const timeFormat = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hour12: false,
});
function recordTime(value) {
  if (!value) return '时间未记录';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '时间未记录' : timeFormat.format(date).replaceAll('/', '-');
}
</script>
<template>
  <details class="pm-info-section pm-task-node-activity" aria-label="节点操作记录">
    <summary>节点操作记录 <span class="pm-muted">（{{rows.length}}）</span></summary>
    <ol v-if="rows.length" class="pm-activity">
      <li v-for="row in rows" :key="row.id">
        <strong>{{row.text}}</strong>
        <p v-if="row.result">{{row.result}}</p>
        <small v-if="row.documentNumber">关联单据：{{row.documentNumber}}</small>
        <small>{{row.by}} · {{row.timeLabel}}：<time :datetime="row.time || undefined">{{recordTime(row.time)}}</time><span v-if="row.source==='仓储'"> · 仓储回传</span></small>
      </li>
    </ol>
    <p v-else class="pm-muted">当前节点暂无操作记录</p>
  </details>
</template>
