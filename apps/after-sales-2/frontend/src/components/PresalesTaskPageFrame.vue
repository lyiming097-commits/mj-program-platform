<script setup>
defineOptions({ inheritAttrs: false });
defineProps({ open: Boolean });
</script>

<template><section v-if="open" class="as-task-page-frame" aria-label="任务详情页面"><slot /></section></template>

<style scoped>
.as-task-page-frame { min-width:0; }
</style>
