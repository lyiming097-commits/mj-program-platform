<script setup>
import HistoryDrawer from './CrmHistoryDrawer_web.vue';
defineOptions({ inheritAttrs: false });
</script>

<template>
  <HistoryDrawer v-bind="$attrs" />
</template>
