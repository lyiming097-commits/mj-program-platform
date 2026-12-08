<script setup>
import { computed } from "vue";

const props = defineProps({ status: { type: String, required: true } });
const tone = computed(() => ({
  正常: "success",
  已采纳: "success",
  待审核: "info",
  待补充: "warning",
  已过期: "danger",
  无资料: "muted",
})[props.status] || "info");
</script>

<template>
  <span class="status-badge" :class="`is-${tone}`">{{ status }}</span>
</template>

<style scoped>
.status-badge { display: inline-flex; min-height: 22px; align-items: center; border: 1px solid; border-radius: 4px; padding: 0 8px; font-size: 11px; font-weight: 700; white-space: nowrap; }
.is-success { border-color: #a7f3d0; background: #ecfdf5; color: #047857; }
.is-info { border-color: #bfdbfe; background: #eff6ff; color: #1d4ed8; }
.is-warning { border-color: #fde68a; background: #fffbeb; color: #b45309; }
.is-danger { border-color: #fecaca; background: #fef2f2; color: #b91c1c; }
.is-muted { border-color: #e2e8f0; background: #f1f5f9; color: #64748b; }
</style>
