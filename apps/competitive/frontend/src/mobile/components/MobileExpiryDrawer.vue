<script setup>
import AppDrawer from "@/shared/AppDrawer.vue";
import StatusBadge from "@/shared/StatusBadge.vue";

defineProps({ open: Boolean, summary: { type: Object, default: null } });
defineEmits(["close"]);
</script>

<template>
  <AppDrawer :open="open" title="到期任务" mobile @close="$emit('close')">
    <div v-if="!summary || !summary.tasks.length" class="empty-state">未来 30 天没有到期任务</div>
    <article v-for="task in summary?.tasks || []" :key="task.id" class="mobile-task">
      <div class="mobile-task-head"><strong>{{ task.title }}</strong><StatusBadge :status="task.status" /></div>
      <p>{{ task.productName }}</p><small>{{ task.owner }} · {{ task.expires }}</small>
    </article>
  </AppDrawer>
</template>

<style scoped>
.mobile-task { border-bottom: 1px solid #dfe6ee; padding: 14px 0; }
.mobile-task-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.mobile-task-head strong { font-size: 14px; }
.mobile-task p { margin: 8px 0 3px; color: #475569; font-size: 13px; }
.mobile-task small { color: #94a3b8; font-size: 11px; }
</style>
