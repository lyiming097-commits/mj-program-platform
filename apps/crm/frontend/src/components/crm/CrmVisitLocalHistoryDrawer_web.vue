<script setup>
import CrmLocalHistoryDrawer from './CrmHistoryDrawer_web.vue';

defineOptions({ inheritAttrs: false });
</script>

<template>
  <CrmLocalHistoryDrawer v-bind="$attrs" />
</template>
