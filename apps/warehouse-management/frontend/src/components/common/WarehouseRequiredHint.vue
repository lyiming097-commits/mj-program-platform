<script setup>
defineProps({ visible: Boolean });
</script>

<template>
  <p v-if="visible" class="wm-required-hint">标有 <span aria-hidden="true">*</span> 的为必填项</p>
</template>

<style scoped>
.wm-required-hint { margin: 0 0 7px; color: var(--mj-muted); font-size: 12px; }
.wm-required-hint span { color: var(--mj-danger, #dc2626); font-weight: 600; }
</style>
