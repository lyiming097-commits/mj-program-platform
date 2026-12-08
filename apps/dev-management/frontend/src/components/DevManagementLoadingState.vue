<script setup>
defineProps({
  active: { type: Boolean, default: false },
  label: { type: String, default: "正在加载..." },
  compact: { type: Boolean, default: false },
});
</script>

<template>
  <div
    v-if="active"
    class="pd-loading-state"
    :class="{ 'pd-loading-state--compact': compact }"
    role="status"
    aria-live="polite"
    aria-atomic="true"
  >
    {{ label }}
  </div>
</template>

<style scoped>
.pd-loading-state {
  display: flex;
  min-height: 180px;
  flex: 1 1 auto;
  align-items: center;
  justify-content: center;
  padding: 20px;
  color: #64748b;
  font-size: 13px;
  line-height: 20px;
  text-align: center;
}

.pd-loading-state--compact {
  min-height: 80px;
  padding: 12px;
}
</style>
